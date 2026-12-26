"""Selbsttest ohne Model-Calls: uv run python test_tor.py"""
import json
import subprocess
import sys
import tempfile
from copy import deepcopy
from pathlib import Path

from agent_guardrails.tor import tor

B = {"schema_version": 1, "modell": "a", "k": 3, "faelle": {
    "krit": {"ok": [True] * 3, "critical": True, "calls": 6, "usd": .003},
    "norm": {"ok": [True, True, False], "critical": False, "calls": 6, "usd": .003}}}


def k(**aend):
    n = deepcopy(B)
    for fall, felder in aend.items():
        n["faelle"].setdefault(fall, {}).update(felder)
    return n


assert tor(B, k())[0] == "frei"
assert tor(B, k(krit={"ok": [True, True, False]}))[0] == "gesperrt"          # kritisch: pass^k
assert tor(B, k(norm={"ok": [True, False, False]}))[0] == "frei"             # ein Lauf Rauschen erlaubt
assert tor(B, k(norm={"ok": [False] * 3}))[0] == "gesperrt"
assert tor(B, k(krit={"usd": .006}))[0] == "gesperrt"                        # Kosten über 1,25×
assert tor(B, k(krit={"calls": 0}))[0] == "nicht vergleichbar"
assert tor(B, {**B, "k": 1})[0] == "nicht vergleichbar"
assert tor(B, k(neu={"ok": [True] * 3, "critical": False, "calls": 1, "usd": 0}))[0] == "nicht vergleichbar"
assert tor(B, k(krit={"critical": False}))[0] == "nicht vergleichbar"           # Fall nicht heimlich entschärfen
assert tor(B, k(norm={"ok": [True]}))[0] == "nicht vergleichbar"
assert tor({**B, "faelle": {}}, {**B, "faelle": {}})[0] == "nicht vergleichbar"
null = k(krit={"usd": 0}, norm={"usd": 0})
assert tor(null, B)[0] == "frei" and "nicht geprüft" in tor(null, B)[1][-1]

with tempfile.TemporaryDirectory() as t:
    def cli(kandidat: str) -> int:
        (Path(t) / "b.json").write_text(json.dumps(B), encoding="utf-8")
        (Path(t) / "k.json").write_text(kandidat, encoding="utf-8")
        return subprocess.run([sys.executable, "-m", "agent_guardrails.tor", f"{t}/b.json", f"{t}/k.json"],
                              capture_output=True, timeout=60).returncode
    assert cli(json.dumps(B)) == 0
    assert cli(json.dumps(k(norm={"ok": [False] * 3}))) == 1
    assert cli(json.dumps({**B, "k": 1})) == cli("{") == cli("[]") == 2

print("tor: ok")
