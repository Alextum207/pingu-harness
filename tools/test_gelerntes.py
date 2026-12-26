"""Selbsttest: python tools/test_gelerntes.py"""
import tempfile
from pathlib import Path

from gelerntes import MARKE, lies, uebernimm


def e(text, staerke="regel", kontext="tools"):
    return f"- 2026-01-01 | kontext: {kontext} | projekt: x | stärke: {staerke}\n  Erkenntnis: {text}\n  Ziel: ledger\n"


gut, bug = e("A hilft → 5/12 auf 11/12 (n=12)"), e("B bricht ab → reproduzierbar in 2 Projekten")
offen = [e("C → n=3"), e("D → n=12", "hinweis"), e("E ohne Beleg, n=20"), e("F → reproduzierbar, anna@beispiel.de"),
         e("G → reproduzierbar, DE89 3704 0044 0532 0130 00")]
with tempfile.TemporaryDirectory() as t:
    d = Path(t) / "learnings"
    d.mkdir()
    (d / "ledger.md").write_text(f"# Ledger\n{MARKE}\n" + bug.replace("  Ziel: ledger\n", ""), encoding="utf-8")
    (d / "inbox.md").write_text(f"# Inbox\n{MARKE}\n" + "".join([gut, bug, *offen]), encoding="utf-8")
    n, weg, rest = uebernimm(Path(t))
    assert (n, weg, len(rest)) == (2, 0, 5), (n, weg, rest)
    kopf, ledger = lies(d / "ledger.md")
    assert kopf.startswith("# Ledger") and len(ledger) == 2 and "Ziel:" not in "".join(ledger)      # Doppeltes nur einmal
    assert len(lies(d / "inbox.md")[1]) == 5
    assert uebernimm(Path(t))[0] == 0 and len(lies(d / "ledger.md")[1]) == 2                        # zweiter Lauf ändert nichts
    antworten = iter(["j", "n", "", "n", "n"])
    n, weg, rest = uebernimm(Path(t), lambda _g, _e: next(antworten))
    assert (n, weg, len(rest)) == (1, 3, 1) and "E ohne" in rest[0][1] and len(lies(d / "ledger.md")[1]) == 3
print("gelerntes: ok")
