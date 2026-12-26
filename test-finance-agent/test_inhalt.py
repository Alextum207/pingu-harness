"""Selbsttest ohne Model-Calls: agent.run hält den Inhalt nur mit content_capture fest. uv run python test_inhalt.py"""
import json
import os
import tempfile
from pathlib import Path
from types import SimpleNamespace

os.environ["MODEL"] = "claude-cli:haiku"   # wird nie aufgerufen
os.environ["RUN_KIND"] = "eval"

from langchain.messages import AIMessage, HumanMessage

import agent
from agent_guardrails.lernen import lies_inhalt


class Fake:
    msgs = [HumanMessage("Mail an anna@beispiel.de", id="1"), AIMessage("ok", id="2")]

    def stream(self, payload, config, stream_mode):
        yield {"model": {"messages": self.msgs}}

    def get_state(self, config):
        return SimpleNamespace(interrupts=(), values={"messages": self.msgs})


with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as t:
    agent.ROOT = Path(t)
    content = agent.ROOT / "lernen" / "content"
    for aus in (None, False, "false"):
        agent.CFG["content_capture"] = aus
        agent.run("x", agent=Fake())
        assert not content.exists(), f"content_capture={aus!r} darf nichts schreiben"

    agent.CFG["content_capture"] = True
    r = lies_inhalt(agent.ROOT / "lernen", agent.run("x", agent=Fake(), gruppe="fall-1")["run_id"])
    assert r["gruppe"] == "fall-1" and r["system"] and "anna@beispiel.de" not in json.dumps(r)
    run_id = agent.run("x", agent=Fake())["run_id"]
    assert lies_inhalt(agent.ROOT / "lernen", run_id)["gruppe"] == run_id

    agent.CFG["personal_data"] = "ja"           # Schreiben scheitert: Lauf geht weiter, Warnung
    warnungen = []
    agent.logging.getLogger().addHandler(h := agent.logging.Handler())
    h.emit = warnungen.append
    run_id = agent.run("x", agent=Fake())["run_id"]
    assert not (content / f"{run_id}.json").exists() and warnungen[0].exc_info[0] is PermissionError

print("inhalt: ok")
