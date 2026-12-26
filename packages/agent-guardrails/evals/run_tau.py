"""τ-bench (Sierra, MIT) über die Claude-CLI-Brücke statt API: Agent und gespielter Kunde laufen über MODEL.

    git clone https://github.com/sierra-research/tau2-bench && cd tau2-bench && git checkout 9daa383
    uv sync --python 3.13 && uv pip install audioop-lts langchain opentelemetry-sdk truststore
    MODEL=claude-cli:haiku .venv/Scripts/python <repo>/packages/agent-guardrails/evals/run_tau.py run --domain airline \\
        --task-split-name test --agent-llm haiku --user-llm haiku --num-trials 1 --num-tasks 20 --max-concurrency 4

Misst das Modell samt unserem Text-Protokoll für Tools, nicht unsere Guardrails. Der Kunde ist ebenfalls Haiku, in der Rangliste nicht:
Zahlen nur untereinander vergleichen.
"""
import json
import os
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
import tau2.utils.llm_utils as tau_llm  # noqa: E402
from langchain_core.messages import AIMessage, HumanMessage, SystemMessage, ToolMessage  # noqa: E402
from litellm import Choices, Message, ModelResponse, Usage  # noqa: E402
from tau2.cli import main  # noqa: E402

from agent_guardrails.claude_cli import chat_model  # noqa: E402

LLM = chat_model(os.environ.get("MODEL", "claude-cli:haiku"))


def nachricht(m: dict):
    t = m.get("content") or ""
    if not isinstance(t, str):
        t = " ".join(b.get("text", "") for b in t)
    if m["role"] == "system":
        return SystemMessage(t)
    if m["role"] == "user":
        return HumanMessage(t)
    if m["role"] == "tool":
        return ToolMessage(t, tool_call_id=m["tool_call_id"], name=m.get("name") or "")
    return AIMessage(t, tool_calls=[{"name": c["function"]["name"], "args": json.loads(c["function"]["arguments"] or "{}"), "id": c["id"]}
                                    for c in m.get("tool_calls") or []])


def completion(model=None, messages=(), tools=None, tool_choice=None, **_):
    llm = LLM.bind_tools(tools, tool_choice=tool_choice) if tools else LLM
    a = llm.invoke([nachricht(m if isinstance(m, dict) else m.model_dump()) for m in messages])
    rufe = [{"id": c["id"], "type": "function", "function": {"name": c["name"], "arguments": json.dumps(c["args"])}} for c in a.tool_calls] or None
    n = a.usage_metadata
    return ModelResponse(model=model, choices=[Choices(finish_reason="tool_calls" if rufe else "stop",
                                                       message=Message(role="assistant", content=a.text or None, tool_calls=rufe))],
                         usage=Usage(prompt_tokens=n["input_tokens"], completion_tokens=n["output_tokens"], total_tokens=n["total_tokens"]))


tau_llm.completion = completion
tau_llm.get_response_cost = lambda _: 0.0       # Abo: keine Preise je Aufruf
main()
