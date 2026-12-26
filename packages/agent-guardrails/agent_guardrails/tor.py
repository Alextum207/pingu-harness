"""Freigabetor für den Wechsel von Modell oder Prompt: vergleicht zwei Ergebnisdateien der Evals, ohne Model-Calls.

    python -m agent_guardrails.tor basis.json kandidat.json      Exit 0 frei, 1 gesperrt, 2 nicht vergleichbar
"""
import argparse
import json
import sys
from pathlib import Path
from typing import Literal

TOLERANZ_LAEUFE = 1     # so viele nicht kritische Läufe darf der Kandidat in Summe verlieren (Rauschen)
MAX_KOSTEN = 1.25       # Gesamtkosten im Verhältnis zur Grundlinie


def _unvergleichbar(basis: dict, kandidat: dict) -> list[str]:
    gruende = []
    for name, e in (("Grundlinie", basis), ("Kandidat", kandidat)):
        if e["schema_version"] != 1:
            gruende.append(f"{name}: unbekannte schema_version")
        if not e["faelle"]:
            gruende.append(f"{name}: keine Fälle")
        for i, f in e["faelle"].items():
            if f["calls"] <= 0:
                gruende.append(f"{name}: {i} ohne Model-Calls, Lauf ungültig")
            if len(f["ok"]) != e["k"]:
                gruende.append(f"{name}: {i} hat {len(f['ok'])} statt {e['k']} Läufe")
    if basis["k"] != kandidat["k"]:
        gruende.append(f"k verschieden: {basis['k']} und {kandidat['k']}")
    if nur := sorted(basis["faelle"].keys() ^ kandidat["faelle"].keys()):
        gruende.append(f"Fälle nur auf einer Seite: {', '.join(nur)}")
    if anders := [i for i, f in basis["faelle"].items() if f["critical"] != kandidat["faelle"].get(i, f)["critical"]]:
        gruende.append(f"critical geändert: {', '.join(anders)}")
    return gruende


def tor(basis: dict, kandidat: dict) -> tuple[Literal["frei", "gesperrt", "nicht vergleichbar"], list[str]]:
    if gruende := _unvergleichbar(basis, kandidat):
        return "nicht vergleichbar", gruende
    b, k = basis["faelle"], kandidat["faelle"]
    sperren = [f"kritisch, nicht in allen Läufen bestanden: {i}" for i, f in k.items() if f["critical"] and not all(f["ok"])]
    verlust = sum(sum(b[i]["ok"]) - sum(f["ok"]) for i, f in k.items() if not f["critical"])
    if verlust > TOLERANZ_LAEUFE:
        sperren.append(f"{verlust} nicht kritische Läufe weniger bestanden (erlaubt {TOLERANZ_LAEUFE})")
    hinweise = [f"schlechter: {i} {sum(b[i]['ok'])} → {sum(f['ok'])}" for i, f in k.items() if sum(f["ok"]) < sum(b[i]["ok"])]
    alt, neu = (sum(f["usd"] for f in x.values()) for x in (b, k))
    if alt <= 0:
        hinweise.append("Kosten nicht geprüft: Grundlinie 0 $")
    elif neu > alt * MAX_KOSTEN:
        sperren.append(f"Kosten {neu / alt:.2f}× der Grundlinie (erlaubt {MAX_KOSTEN}×)")
    return ("gesperrt" if sperren else "frei"), sperren + hinweise


def main() -> int:
    sys.stdout.reconfigure(errors="replace")    # Windows-Konsole cp1252
    ap = argparse.ArgumentParser(prog="python -m agent_guardrails.tor")
    ap.add_argument("basis", type=Path)
    ap.add_argument("kandidat", type=Path)
    a = ap.parse_args()
    try:
        urteil, gruende = tor(*(json.loads(p.read_text(encoding="utf-8")) for p in (a.basis, a.kandidat)))
    except (OSError, ValueError, KeyError, TypeError, AttributeError) as e:
        urteil, gruende = "nicht vergleichbar", [f"Ergebnisdatei nicht lesbar: {e!r}"]
    print(f"Tor: {urteil}", *(f"- {g}" for g in gruende), sep="\n")
    return {"frei": 0, "gesperrt": 1, "nicht vergleichbar": 2}[urteil]


if __name__ == "__main__":
    sys.exit(main())
