"""Tool-Argumente im Trace: auch hinter einem Zeilenumbruch maskiert. uv run python test_maske_trace.py"""
import json
import tempfile
from pathlib import Path
from types import SimpleNamespace

from langchain.messages import ToolMessage

from agent_guardrails.tracing import TracingMiddleware, setup_tracing

with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as t:
    setup_tracing(Path(t))
    mw = TracingMiddleware("test", {})
    args = {"inhalt": "Konto:\nDE89 3704 0044 0532 0130 00\n0170 1234567, bitte"}
    mw.wrap_tool_call(SimpleNamespace(tool_call={"name": "merken", "args": args, "id": "1"}),
                      lambda _r: ToolMessage("{}", tool_call_id="1", name="merken"))
    span = json.loads(next(Path(t).glob("*.jsonl")).read_text(encoding="utf-8").splitlines()[-1])
    wert = json.loads(span["attributes"]["tool.args"])["inhalt"]
    assert "0532" not in wert and "1234567" not in wert and wert.startswith("Konto:\n"), wert
print("maske im trace: ok")
