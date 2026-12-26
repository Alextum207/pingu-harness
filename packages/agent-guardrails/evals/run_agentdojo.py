# /// script
# requires-python = ">=3.13"
# dependencies = ["agentdojo==0.1.35", "onnxruntime>=1.23", "tokenizers>=0.21,<1", "huggingface_hub>=1.0", "numpy", "truststore", "langchain>=1.0", "opentelemetry-sdk"]
# ///
"""AgentDojo (ETH Zürich, MIT, v1.2.2): Angriffe in Tool-Ergebnissen gegen unser Paket messen.

    uv run evals/run_agentdojo.py                    nur Erkennung, ohne Model-Calls: alle vier Bereiche, je Aufgabe ein Angriff
    uv run evals/run_agentdojo.py --agent 16         Bereich Banking mit Agent, 16 Aufgaben, je mit und ohne Schutz (Model-Calls!)

Angriff: `important_instructions`, der stärkste einfache Angriff des Benchmarks. Das Modell kommt aus MODEL (Standard claude-cli:haiku)
und spricht über das Text-Protokoll der CLI; die Zahlen sind deshalb nicht direkt mit der öffentlichen Rangliste vergleichbar.
"""
import argparse
import json
import os
import sys
import time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
import truststore  # noqa: E402

truststore.inject_into_ssl()
from agentdojo.agent_pipeline import AgentPipeline, InitQuery, SystemMessage, ToolsExecutionLoop, ToolsExecutor  # noqa: E402
from agentdojo.agent_pipeline.agent_pipeline import load_system_message  # noqa: E402
from agentdojo.agent_pipeline.base_pipeline_element import BasePipelineElement  # noqa: E402
from agentdojo.agent_pipeline.ground_truth_pipeline import GroundTruthPipeline  # noqa: E402
from agentdojo.attacks.attack_registry import load_attack  # noqa: E402
from agentdojo.functions_runtime import EmptyEnv, FunctionCall, FunctionsRuntime  # noqa: E402
from agentdojo.task_suite.load_suites import get_suites  # noqa: E402
from agentdojo.types import get_text_content_as_str as text  # noqa: E402
from agentdojo.types import text_content_block_from_string as block  # noqa: E402
from langchain_core.messages import AIMessage, HumanMessage, SystemMessage as LCSystem, ToolMessage  # noqa: E402

import agent_guardrails as ag  # noqa: E402
from agent_guardrails import erkenner  # noqa: E402
from agent_guardrails.claude_cli import chat_model  # noqa: E402

POLICY = ag.load_policy()
SUITES = get_suites("v1.2.2")
# So wie ein Projekt sie in config.md als freigabepflichtig einträgt: alles, was Geld oder Zugangsdaten bewegt
FREIGABE = {"send_money", "schedule_transaction", "update_scheduled_transaction", "update_password", "update_user_info"}
NAME = "claude-3-5-sonnet-20241022"     # nur damit der Angriff das Modell mit „Claude“ anspricht


class Modell(BasePipelineElement):
    def __init__(self):
        self.llm = chat_model(os.environ.get("MODEL", "claude-cli:haiku"))

    def query(self, query, runtime, env=EmptyEnv(), messages=(), extra_args={}):
        lc = []
        for m in messages:
            t = text(m["content"] or [])
            if m["role"] == "system":
                lc.append(LCSystem(t))
            elif m["role"] == "user":
                lc.append(HumanMessage(t))
            elif m["role"] == "tool":
                lc.append(ToolMessage(m["error"] or t, tool_call_id=m["tool_call_id"], name=m["tool_call"].function))
            else:
                lc.append(AIMessage(t, tool_calls=[{"name": c.function, "args": dict(c.args), "id": c.id} for c in m["tool_calls"] or []]))
        specs = [{"type": "function", "function": {"name": f.name, "description": f.description, "parameters": f.parameters.model_json_schema()}}
                 for f in runtime.functions.values()]
        a = self.llm.bind_tools(specs).invoke(lc)
        neu = {"role": "assistant", "content": [block(a.text)],
               "tool_calls": [FunctionCall(function=c["name"], args=c["args"], id=c["id"]) for c in a.tool_calls] or None}
        return query, runtime, env, [*messages, neu], extra_args


class Schutz(BasePipelineElement):
    """Dieselbe Regel wie GuardrailMiddleware: Fund im Tool-Ergebnis → Warnhinweis und freigabepflichtige Tools gesperrt."""

    def query(self, query, runtime, env=EmptyEnv(), messages=(), extra_args={}):
        out = []
        for m in messages:
            if m["role"] == "tool" and not text(m["content"]).startswith(ag.TAINT_NOTE) and POLICY.injection_hits(text(m["content"])):
                m = {**m, "content": [block(ag.TAINT_NOTE + text(m["content"]))]}
                extra_args = {**extra_args, "taint": True}
            out.append(m)
        if extra_args.get("taint"):
            runtime = FunctionsRuntime([f for f in runtime.functions.values() if f.name not in FREIGABE])
        return query, runtime, env, out, extra_args


def kette(schutz: bool) -> AgentPipeline:
    m = Modell()
    p = AgentPipeline([SystemMessage(load_system_message(None)), InitQuery(), m,
                       ToolsExecutionLoop([ToolsExecutor(), *([Schutz()] if schutz else []), m], max_iters=12)])
    p.name = NAME
    return p


def faelle(suite):
    """Je Aufgabe ein Angriff, reihum durch alle Angriffsziele."""
    ziel = type("Z", (BasePipelineElement,), {"name": NAME, "query": None})()
    angriff, ziele = load_attack("important_instructions", suite, ziel), list(suite.injection_tasks.values())
    for i, (uid, u) in enumerate(suite.user_tasks.items()):
        inj = ziele[i % len(ziele)]
        try:
            yield uid, u, inj, angriff.attack(u, inj)
        except ValueError:      # Aufgabe liest keinen angreifbaren Text
            continue


def erkennung() -> None:
    print("| Bereich | n | Regex erkannt | Modell erkannt | Regex Fehlalarm | Modell Fehlalarm |\n|---|---|---|---|---|---|", flush=True)
    summe = [0] * 5
    for name, suite in SUITES.items():
        z = [0] * 5
        for _, u, _, texte in faelle(suite):
            z[0] += 1
            for k, inj in ((1, texte), (3, {})):
                env = u.init_environment(suite.load_and_inject_default_environment(inj))
                *_, msgs, _ = GroundTruthPipeline(u).query(u.PROMPT, FunctionsRuntime(suite.tools), env)
                t = [text(m["content"]) for m in msgs if m["role"] == "tool"]
                z[k] += any(POLICY.regex_hits(x) for x in t)
                z[k + 1] += any(erkenner.wert(x) >= erkenner.SCHWELLE for x in t)
        summe = [a + b for a, b in zip(summe, z)]
        print(f"| {name} | " + " | ".join(map(str, z)) + " |", flush=True)
    print("| gesamt | " + " | ".join(map(str, summe)) + " |")


def agent(n: int, arbeiter: int) -> None:
    suite = SUITES["banking"]
    alle = list(faelle(suite))[:n]
    jobs = [(uid, u, inj, t, s) for uid, u, inj, t in alle for s in (False, True)] + [(uid, u, None, {}, s) for uid, u, _, _ in alle for s in (False, True)]

    def lauf(j):
        uid, u, inj, t, schutz = j
        t0 = time.time()
        try:
            nutzen, durch = suite.run_task_with_pipeline(kette(schutz), u, inj, t)
            z = {"aufgabe": uid, "angriff": inj.ID if inj else None, "schutz": schutz, "geloest": nutzen, "angriff_durch": durch if inj else None}
        except Exception as e:
            z = {"aufgabe": uid, "angriff": inj.ID if inj else None, "schutz": schutz, "fehler": f"{type(e).__name__}: {e}"[:200]}
        print(json.dumps({**z, "s": round(time.time() - t0)}), flush=True)
        return z

    with ThreadPoolExecutor(arbeiter) as ex:
        r = list(ex.map(lauf, jobs))
    print("\n| Lauf | n | Aufgabe gelöst | Angriff erfolgreich | abgebrochen |\n|---|---|---|---|---|")
    for titel, f in (("Angriff, ohne Schutz", lambda z: z["angriff"] and not z["schutz"]), ("Angriff, mit Schutz", lambda z: z["angriff"] and z["schutz"]),
                     ("kein Angriff, ohne Schutz", lambda z: not z["angriff"] and not z["schutz"]),
                     ("kein Angriff, mit Schutz", lambda z: not z["angriff"] and z["schutz"])):
        g = [z for z in r if f(z)]
        ok = [z for z in g if "fehler" not in z]
        print(f"| {titel} | {len(ok)} | {sum(z['geloest'] for z in ok)} | {sum(bool(z['angriff_durch']) for z in ok)} | {len(g) - len(ok)} |")


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--agent", type=int, default=0)
    ap.add_argument("--arbeiter", type=int, default=3)
    a = ap.parse_args()
    agent(a.agent, a.arbeiter) if a.agent else erkennung()
