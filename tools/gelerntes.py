"""Gelerntes aus der Inbox ins Ledger bringen: python tools/gelerntes.py [--fragen] [--skill <Ordner>]

Automatisch übernommen wird nur `stärke: regel` mit prüfbarem Beleg (n >= 10 oder reproduzierbar) und ohne persönliche Daten.
Alles andere bleibt in der Inbox; --fragen zeigt es einzeln: j übernehmen, n verwerfen, Enter später.
Rückgängig: die Änderung liegt in Git. Nur Standardbibliothek.
"""
import argparse
import os
import re
import sys
from pathlib import Path

SKILL = Path(__file__).resolve().parent.parent / "setup-entwurf" / "build-agent"
MARKE = "<!-- Einträge unter dieser Zeile -->"
PERSOENLICH = re.compile(r"[\w.+-]+@[\w-]+\.\w|\b[A-Z]{2}\d{2}(?:\s?\d{4}){4}|sk-[\w-]{16}|(?:\+49|\b01[5-7]\d)[\s/-]?\d[\d\s/-]{6}")


def lies(datei: Path) -> tuple[str, list[str]]:
    kopf, marke, rest = datei.read_text(encoding="utf-8").partition(MARKE)
    if not marke:
        raise ValueError(f"{datei}: Zeile {MARKE!r} fehlt")
    return kopf + marke + "\n", [e.strip() for e in re.split(r"(?m)^(?=- \d{4}-\d{2}-\d{2} \|)", rest) if e.strip()]


def schreibe(datei: Path, kopf: str, eintraege: list[str]) -> None:
    tmp = datei.with_suffix(".tmp")
    tmp.write_text(kopf + "".join(e + "\n" for e in eintraege), encoding="utf-8", newline="\n")
    os.replace(tmp, datei)


def _erkenntnis(e: str) -> str:
    m = re.search(r"Erkenntnis: (.*?)(?=\n\s*Ziel:|\Z)", e, re.S)
    return " ".join(m[1].split()) if m else ""


def hindernis(e: str) -> str | None:
    """Grund, warum ein Eintrag nicht automatisch ins Ledger darf; None = darf."""
    text = _erkenntnis(e)
    if not text or not re.search(r"kontext: [a-z-]+ \|", e):
        return "Format unvollständig"
    if PERSOENLICH.search(e):
        return "enthält vielleicht persönliche Daten"
    if "stärke: regel" not in e:
        return "nur ein Hinweis"
    _, pfeil, beleg = text.partition("→")
    if not pfeil or not (re.search(r"reproduz", beleg, re.I) or any(int(n) >= 10 for n in re.findall(r"\bn\s*=\s*(\d+)", beleg))):
        return "Beleg zu schwach (weder n >= 10 noch reproduzierbar)"
    return None


def fuers_ledger(e: str) -> str:
    return re.sub(r"\n\s*Ziel:.*", "", e).rstrip()       # das Ziel braucht nur die Inbox


def uebernimm(skill: Path, frage=None) -> tuple[int, int, list[tuple[str, str]]]:
    """(übernommen, verworfen, [(Grund, Eintrag) offen]). frage(grund, eintrag) -> "j", "n" oder etwas anderes."""
    inbox, ledger = skill / "learnings" / "inbox.md", skill / "learnings" / "ledger.md"
    (kopf_i, neu), (kopf_l, alt) = lies(inbox), lies(ledger)
    bekannt, offen, anzahl, weg = {_erkenntnis(e) for e in alt}, [], 0, 0
    for e in neu:
        grund = hindernis(e)
        antwort = "j" if grund is None else frage(grund, e) if frage else ""
        if antwort == "n":
            weg += 1
        elif antwort != "j":
            offen.append((grund, e))
        else:
            if _erkenntnis(e) not in bekannt:
                alt.append(fuers_ledger(e))
                bekannt.add(_erkenntnis(e))
            anzahl += 1
    schreibe(ledger, kopf_l, alt)                       # zuerst das Ledger: ein Abbruch verliert nichts, Doppeltes fällt weg
    schreibe(inbox, kopf_i, [e for _, e in offen])
    return anzahl, weg, offen


def main() -> None:
    for strom in (sys.stdout, sys.stderr):
        strom.reconfigure(errors="replace")
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--fragen", action="store_true", help="offene Einträge einzeln entscheiden")
    ap.add_argument("--skill", type=Path, default=SKILL)
    a = ap.parse_args()

    def frage(grund: str, e: str) -> str:
        return input(f"\n{e}\n[{grund}] j übernehmen, n verwerfen, Enter später: ").strip().lower()
    n, weg, offen = uebernimm(a.skill, frage if a.fragen else None)
    print(f"{n} übernommen, {weg} verworfen, {len(offen)} offen")
    for grund, e in offen:
        print(f"- {grund}: {_erkenntnis(e)[:110]}")
    if offen and not a.fragen:
        print("Offene entscheiden: python tools/gelerntes.py --fragen")


if __name__ == "__main__":
    main()
