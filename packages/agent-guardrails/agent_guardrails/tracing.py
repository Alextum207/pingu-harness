"""Traces pro Model- und Tool-Aufruf (OpenTelemetry) und Export als Event-Log (Issue #3).

Warum OpenTelemetry statt LangSmith: anbieterneutral, in der EU selbst betreibbar (Collector, Jaeger, Langfuse
nehmen OTLP an), keine Daten an einen US-SaaS. Attribute folgen den GenAI-Konventionen (gen_ai.*).
Jeder Span trägt run.kind: "eval", wenn RUN_KIND=eval gesetzt ist (Fehlerinjektion verzerrt Fehlerraten), sonst "betrieb".

    tracer = setup_tracing(ROOT / "traces", retention_days=30)
    middleware=[TracingMiddleware(agent_id, price_usd_per_mtok, policy), ...]
    with run_span(tracer, agent_id, case_id): agent.invoke(...)
    uv run python -m agent_guardrails.tracing <traces-ordner> <ausgabe.csv>   → Event-Log
"""
import csv
import datetime as dt
import json
import os
import sys
import time
import warnings
from contextlib import contextmanager
from pathlib import Path
from urllib.parse import urlsplit

from langchain.agents.middleware import AgentMiddleware
from langchain.messages import ToolMessage
from langgraph.config import get_config
from langgraph.errors import GraphBubbleUp
from opentelemetry import trace
from opentelemetry.sdk.trace import ReadableSpan, TracerProvider
from opentelemetry.sdk.trace.export import BatchSpanProcessor, SimpleSpanProcessor, SpanExporter, SpanExportResult
from opentelemetry.trace import Status, StatusCode

from . import Policy, _text, cost_usd, load_policy
from .lernen import maskiere


def _iso(ns: int) -> str:
    return dt.datetime.fromtimestamp(ns / 1e9, dt.timezone.utc).isoformat(timespec="milliseconds")


def _run_kind() -> str:
    return "eval" if os.environ.get("RUN_KIND") == "eval" else "betrieb"


def _provider(model: str) -> str | None:
    if model.startswith("claude"):
        return "anthropic"
    return model.split(":", 1)[0] if ":" in model else None


# Ausnahmetexte können Inhalte tragen. OTel hängt sie sonst als Span-Event und Status-Text an, per OTLP ginge das raus.
_NUR_TYP = {"record_exception": False, "set_status_on_exception": False}


def _fail(span, e: Exception) -> None:
    span.set_attribute("error.type", type(e).__name__)
    span.set_status(Status(StatusCode.ERROR, type(e).__name__))


class JsonlSpanExporter(SpanExporter):
    """Eine Datei pro Tag. Für Betrieb zusätzlich OTLP an einen Collector in der EU (setup_tracing)."""

    def __init__(self, folder: Path):
        self.folder = Path(folder)
        self.folder.mkdir(parents=True, exist_ok=True)

    def export(self, spans) -> SpanExportResult:
        with (self.folder / f"{dt.date.today()}.jsonl").open("a", encoding="utf-8") as f:
            for s in spans:
                f.write(json.dumps({
                    "trace_id": f"{s.context.trace_id:032x}", "span_id": f"{s.context.span_id:016x}",
                    "parent_id": f"{s.parent.span_id:016x}" if s.parent else None, "name": s.name,
                    "start": _iso(s.start_time), "end": _iso(s.end_time), "status": s.status.status_code.name,
                    "attributes": dict(s.attributes or {}),
                }, ensure_ascii=False) + "\n")
        return SpanExportResult.SUCCESS


def prune(folder: Path, retention_days: int) -> int:
    """Aufbewahrung nach log_retention_days aus config.md."""
    cutoff, n = dt.date.today() - dt.timedelta(days=retention_days), 0
    for f in Path(folder).glob("*.jsonl"):
        try:
            old = dt.date.fromisoformat(f.stem) < cutoff
        except ValueError:
            continue
        if old:
            f.unlink()
            n += 1
    return n


OTLP_TIMEOUT_S = 2          # je Export im Hintergrund
OTLP_ENDE_MS = 400          # Wartezeit beim Beenden; darüber fehlen die letzten Spans nur im Empfänger, nicht in der JSONL


NUR_JSONL = {"tool.args"}     # Freitext (z. B. memory_merken(inhalt=...)): bleibt lokal, geht nicht per OTLP raus


class _OtlpProzessor(BatchSpanProcessor):
    def on_end(self, span):
        # Kopie ohne NUR_JSONL; das Original behält alles für die JSONL-Datei
        super().on_end(ReadableSpan(
            name=span.name, context=span.context, parent=span.parent, resource=span.resource,
            attributes={k: v for k, v in (span.attributes or {}).items() if k not in NUR_JSONL},
            events=span.events, links=span.links, kind=span.kind, status=span.status,
            start_time=span.start_time, end_time=span.end_time, instrumentation_scope=span.instrumentation_scope))

    def shutdown(self):
        # Das öffentliche shutdown() wartet bis zu 30 s und kennt kein Argument (opentelemetry-sdk 1.45.2).
        # Privates Attribut: bricht es bei einem Update, schlägt Selbsttest 13 an.
        self._batch_processor.shutdown(timeout_millis=OTLP_ENDE_MS)


def _otlp_prozessor() -> BatchSpanProcessor | None:
    try:
        import requests
        from opentelemetry.exporter.otlp.proto.http.trace_exporter import OTLPSpanExporter
    except ImportError:
        warnings.warn("OTEL_EXPORTER_OTLP_TRACES_ENDPOINT gesetzt, aber das Extra fehlt (agent-guardrails[otlp]). "
                      "Traces bleiben nur in der JSONL-Datei.")
        return None
    session = None
    if urlsplit(os.environ["OTEL_EXPORTER_OTLP_TRACES_ENDPOINT"]).hostname in ("127.0.0.1", "localhost", "::1"):
        session = requests.Session()
        session.trust_env = False      # lokaler Empfänger nie über HTTP_PROXY
    # Endpunkt und Header liest der Exporter selbst aus OTEL_EXPORTER_OTLP_TRACES_*
    return _OtlpProzessor(OTLPSpanExporter(timeout=OTLP_TIMEOUT_S, session=session), schedule_delay_millis=1000)


def setup_tracing(folder: Path, retention_days: int = 30) -> trace.Tracer:
    """JSONL immer; zusätzlich OTLP (z. B. tools/monitor.py), wenn OTEL_EXPORTER_OTLP_TRACES_ENDPOINT gesetzt ist."""
    prune(folder, retention_days)
    provider = trace.get_tracer_provider()
    if not isinstance(provider, TracerProvider):     # nur einmal pro Prozess setzen
        provider = TracerProvider()
        provider.add_span_processor(SimpleSpanProcessor(JsonlSpanExporter(folder)))
        if os.environ.get("OTEL_EXPORTER_OTLP_TRACES_ENDPOINT") and (otlp := _otlp_prozessor()):
            provider.add_span_processor(otlp)
        trace.set_tracer_provider(provider)
    return trace.get_tracer("agent-harness")


def _case_id() -> str:
    try:
        return str(get_config()["configurable"]["thread_id"])
    except Exception:
        return "unbekannt"


@contextmanager
def run_span(tracer: trace.Tracer, agent_id: str, case_id: str):
    """Ein Trace pro Lauf. case.id steht zusätzlich an jedem Span, damit der Export nicht von Parent-Ketten abhängt."""
    with tracer.start_as_current_span(f"invoke_agent {agent_id}", **_NUR_TYP) as span:
        span.set_attributes({"gen_ai.operation.name": "invoke_agent", "gen_ai.agent.name": agent_id, "case.id": case_id,
                             "run.kind": _run_kind()})
        try:
            yield span
        except Exception as e:
            _fail(span, e)
            raise
        span.set_status(Status(StatusCode.OK))


class TracingMiddleware(AgentMiddleware):
    def __init__(self, agent_id: str, price_usd_per_mtok: dict, policy: Policy | None = None):
        super().__init__()
        self.agent_id, self.price = agent_id, price_usd_per_mtok
        self.policy = policy or load_policy()
        self.tracer = trace.get_tracer("agent-harness")

    def wrap_model_call(self, request, handler):
        model = getattr(request.model, "model", None) or getattr(request.model, "model_name", "?")
        with self.tracer.start_as_current_span(f"chat {model}", **_NUR_TYP) as span:
            span.set_attributes({"gen_ai.operation.name": "chat", "gen_ai.request.model": str(model),
                                 "gen_ai.agent.name": self.agent_id, "case.id": _case_id(), "run.kind": _run_kind()})
            t0 = time.perf_counter()
            try:
                response = handler(request)
            except Exception as e:
                _fail(span, e)
                raise
            msgs = getattr(response, "result", None) or [response]
            u = getattr(msgs[-1], "usage_metadata", None) or {}
            meta = getattr(msgs[-1], "response_metadata", None) or {}
            calls = [c["name"] for c in getattr(msgs[-1], "tool_calls", None) or []]
            span.set_attributes({"gen_ai.usage.input_tokens": u.get("input_tokens", 0),
                                 "gen_ai.usage.output_tokens": u.get("output_tokens", 0),
                                 "latency.ms": round((time.perf_counter() - t0) * 1000),
                                 "gen_ai.response.tool_calls": ",".join(calls)})
            local = getattr(request.model, "_llm_type", None) == "chat-ollama"
            answered = meta.get("model_name") or meta.get("model")
            if answered:
                span.set_attribute("gen_ai.response.model", str(answered))
            # lokal immer "ollama": der Tag in "qwen2:7b" ist kein Anbieter
            if provider := "ollama" if local else _provider(str(answered or model)):
                span.set_attribute("gen_ai.provider.name", provider)
            details = u.get("input_token_details") or {}
            for key, attr in (("cache_read", "cache_read"), ("cache_creation", "cache_write")):
                if details.get(key) is not None:
                    span.set_attribute(f"gen_ai.usage.{attr}.input_tokens", details[key])
            # ohne gemeldete Kosten und ohne Preis oder Verbrauch: unbekannt, nicht 0. Preis 0/0 heißt nur lokal "kostet nichts".
            price = self.price or {}
            priced = {"input", "output"} <= price.keys() and (local or price["input"] or price["output"])
            if meta.get("cost_usd") is not None or (u and priced):
                span.set_attribute("cost.usd", round(cost_usd(msgs[-1], self.price), 8))
            span.set_status(Status(StatusCode.OK))
            return response

    def wrap_tool_call(self, request, handler):
        name = request.tool_call["name"]
        with self.tracer.start_as_current_span(f"execute_tool {name}", **_NUR_TYP) as span:
            span.set_attributes({"gen_ai.operation.name": "execute_tool", "gen_ai.tool.name": name,
                                 "gen_ai.agent.name": self.agent_id, "case.id": _case_id(), "run.kind": _run_kind(),
                                 "tool.args": json.dumps(maskiere(request.tool_call["args"], self.policy), ensure_ascii=False)[:500]})
            t0 = time.perf_counter()
            try:
                result = handler(request)
            except GraphBubbleUp:       # Pause für eine Freigabe, kein Fehler
                raise
            except Exception as e:
                _fail(span, e)
                raise
            msg = result if isinstance(result, ToolMessage) else next(
                (m for m in (getattr(result, "update", None) or {}).get("messages", []) if isinstance(m, ToolMessage)), None)
            status, error_type = "ok", None
            if msg is not None:
                try:
                    body = json.loads(_text(msg.content))
                    status, error_type = body.get("status", "ok"), body.get("error_type")
                except (ValueError, AttributeError):
                    status = "error" if msg.status == "error" else "ok"
            if status != "ok":          # aus dem JSON des Tools: wie error.type maskieren und kappen
                status = self.policy.mask(str(status))[:100]
            span.set_attributes({"tool.status": status, "latency.ms": round((time.perf_counter() - t0) * 1000)})
            if status != "ok" and error_type:
                span.set_attribute("error.type", self.policy.mask(str(error_type))[:100])
            span.set_status(Status(StatusCode.OK) if status == "ok" else Status(StatusCode.ERROR, status))
            return result


EVENTLOG_COLUMNS = ["case:concept:name", "concept:name", "time:timestamp", "time:start", "org:resource",
                    "status", "tokens_in", "tokens_out", "cost_usd", "trace_id"]


def lies_spans(ordner: Path) -> tuple[list[dict], int]:
    """Alle Spans aus <ordner>/*.jsonl und die Zahl defekter Zeilen (z. B. Schreibabbruch). Leerzeilen zählen nicht.
    Bytes, nicht Text: ein abgeschnittener Umlaut verdirbt nur seine Zeile, und U+2028 im Inhalt trennt keine."""
    spans, defekt = [], 0
    for f in sorted(Path(ordner).glob("*.jsonl")):
        for line in f.read_bytes().splitlines():
            if not line.strip():
                continue
            try:
                spans.append(json.loads(line.decode("utf-8")))
            except ValueError:          # JSONDecodeError und UnicodeDecodeError
                defekt += 1
    return spans, defekt


def export_eventlog(folder: Path, out: Path) -> int:
    """Spans → Event-Log (CSV, XES-Spaltennamen). Lädt in pm4py (read_csv + format_dataframe) und Celonis.
    Case = Lauf, Aktivität = Agent-Lauf / Modell / Tool, Zeitstempel = Ende des Spans."""
    rows = []
    spans, defekt = lies_spans(folder)
    print(f"Defekte Zeilen übersprungen: {defekt}")
    for s in spans:
        a = s["attributes"]
        op = a.get("gen_ai.operation.name")
        activity = {"invoke_agent": "Agent-Lauf",
                    "chat": "Modell entscheidet",
                    "execute_tool": f"Tool {a.get('gen_ai.tool.name')}"}.get(op, s["name"])
        rows.append({"case:concept:name": a.get("case.id", s["trace_id"]), "concept:name": activity,
                     "time:timestamp": s["end"], "time:start": s["start"], "org:resource": a.get("gen_ai.agent.name"),
                     "status": a.get("tool.status", s["status"].lower()),
                     "tokens_in": a.get("gen_ai.usage.input_tokens", ""), "tokens_out": a.get("gen_ai.usage.output_tokens", ""),
                     "cost_usd": a.get("cost.usd", ""), "trace_id": s["trace_id"]})
    rows.sort(key=lambda r: (r["case:concept:name"], r["time:timestamp"]))
    with Path(out).open("w", encoding="utf-8", newline="") as f:
        w = csv.DictWriter(f, fieldnames=EVENTLOG_COLUMNS)
        w.writeheader()
        w.writerows(rows)
    return len(rows)


if __name__ == "__main__":
    if len(sys.argv) != 3:
        sys.exit("python -m agent_guardrails.tracing <traces-ordner> <ausgabe.csv>")
    print(f"{export_eventlog(Path(sys.argv[1]), Path(sys.argv[2]))} Events geschrieben")
