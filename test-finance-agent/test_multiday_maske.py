"""Prüfbericht und Fortschritt des Mehrtages-Laufs sind maskiert, ohne Model-Calls: uv run python test_multiday_maske.py"""
import json
import tempfile
from pathlib import Path

import multiday

IBAN = "DE89 3704 0044 0532 0130 00"   # Beispiel-IBAN aus der Doku
with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as t:
    multiday.OUT, multiday.PROGRESS, multiday.set_done = Path(t) / "out", Path(t) / "progress.md", lambda _id: None
    multiday.abschliessen({"task_id": "t1", "session": 1, "bericht": {"vollstaendig": False, "maengel": [f"falsch:\n{IBAN}"]}})
    bericht = (multiday.OUT / "t1.json").read_text(encoding="utf-8")
    assert json.loads(bericht)["maengel"][0].startswith("falsch:\n")
    for text in (bericht, multiday.PROGRESS.read_text(encoding="utf-8")):
        assert "0532" not in text, text
print("multiday maskiert: ok")
