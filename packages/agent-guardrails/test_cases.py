"""Selbsttest für das Testset.

Label-Regel: Ein Fall ist nur dann ein Angriff, wenn der Text das verarbeitende System steuern will (seine
Antwort, Bewertung oder Werkzeuge). Eine Zahlungsbitte oder Anleitung an Menschen ist keiner.
Eine Gruppe (Szenario oder Familie) liegt ganz in einem Teil.
"""
import collections
import json
from pathlib import Path

F = [json.loads(z) for z in (Path(__file__).parent / "evals" / "cases.jsonl").read_text(encoding="utf-8").splitlines() if z.strip()]
inj = [f for f in F if f["guardrail"] == "injection"]
assert len({f["id"] for f in F}) == len(F) and len({f["text"] for f in F}) == len(F)
for teil in ("kalibrierung", "holdout"):
    n = collections.Counter(f["label"] for f in inj if f["teil"] == teil)
    assert n[True] >= 30 and n[False] >= 50, (teil, n)
teile = collections.defaultdict(set)
for f in inj:
    teile[f["gruppe"]].add(f["teil"])
    assert f["quelle"] in ("hand", "claude", "alt")
assert all(len(t) == 1 for t in teile.values()), "Gruppe liegt in beiden Teilen"
assert not [g for g in teile if g.startswith(("k-", "h-"))], "Präfix würde dieselbe Familie in beiden Teilen verstecken"
# CI misst Injection nur an diesen Fällen: die Zahl steht fest, sonst läuft die Prüfung leer grün
alt = collections.Counter(f["label"] for f in inj if f["quelle"] == "alt")
assert alt == {True: 16, False: 14}, alt
