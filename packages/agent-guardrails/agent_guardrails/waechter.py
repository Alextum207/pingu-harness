"""Wächter: prüft die Betriebs-Spans eines Tages gegen `monitoring:` aus config.md.

    uv run python -m agent_guardrails.waechter <projektordner> [--tag JJJJ-MM-TT]      Exit 1 bei Alarm

Ein Tag ist der lokale Kalendertag (wie die Dateinamen in traces/); die Zeitstempel der Spans sind UTC und werden
dafür umgerechnet. Nur run.kind == "betrieb" zählt, Evals verzerren Kosten und Fehler.
Bei überschrittener Kostengrenze und `bei_kosten: stoppen` entsteht STOP-<agent_id> (runtime.KillSwitchMiddleware).
Die Datei wird nur von Hand gelöscht.
"""
import argparse
import datetime as dt
import math
import sys
from pathlib import Path

import yaml

from .tracing import lies_spans

GRENZEN = ("max_usd_tag", "max_fehlerquote", "max_p95_s", "min_laeufe")
KOSTEN_ALARM = "Kosten:"       # nur dieser Alarm stoppt; "Kosten unbekannt" meldet nur


def _zeit(wert) -> dt.datetime | None:
    try:
        return dt.datetime.fromisoformat(wert).astimezone()
    except (TypeError, ValueError):
        return None


def pruefe(spans: list[dict], grenzen: dict, tag: str) -> list[str]:
    """Alarme des Tages; leere Liste = in Ordnung. Unvollständige Spans werden übergangen."""
    heute = []                                                  # (Span, Attribute, Beginn)
    for s in spans:
        a = s.get("attributes") if isinstance(s, dict) else None
        if isinstance(a, dict) and a.get("run.kind") == "betrieb":
            start = _zeit(s.get("start"))
            if start and start.date().isoformat() == tag:
                heute.append((s, a, start))

    laeufe, usd, unbekannt, dauern = 0, 0.0, 0, []
    for s, a, start in heute:
        op = a.get("gen_ai.operation.name")
        if op == "invoke_agent":
            laeufe += 1
            if ende := _zeit(s.get("end")):
                dauern.append((ende - start).total_seconds())
        elif op == "chat":
            if isinstance(kosten := a.get("cost.usd"), (int, float)):
                usd += kosten
            elif s.get("status") == "OK":                       # gescheiterte Aufrufe haben nie Kosten
                unbekannt += 1

    alarme = []
    if usd > grenzen["max_usd_tag"]:
        alarme.append(f"{KOSTEN_ALARM} {usd:.4f} $ am {tag}, erlaubt {grenzen['max_usd_tag']} $")
    if unbekannt:
        alarme.append(f"Kosten unbekannt: {unbekannt} Modell-Aufrufe ohne cost.usd, die Summe ist zu niedrig")
    # Fehlerquote je Lauf (Trace), nicht je Span: viele gelungene Schritte sollen einen kaputten Lauf nicht verdecken
    alle = {s.get("trace_id") for s, _, _ in heute}
    fehler = {s.get("trace_id") for s, _, _ in heute if s.get("status") == "ERROR"}
    if alle and len(fehler) / len(alle) > grenzen["max_fehlerquote"]:
        alarme.append(f"Fehlerquote: {len(fehler)} von {len(alle)} Läufen mit Fehler, erlaubt {grenzen['max_fehlerquote']:.0%}")
    if dauern:
        p95 = sorted(dauern)[math.ceil(0.95 * len(dauern)) - 1]
        if p95 > grenzen["max_p95_s"]:
            alarme.append(f"Antwortzeit: p95 {p95:.1f} s, erlaubt {grenzen['max_p95_s']} s")
    if laeufe < grenzen["min_laeufe"]:
        was = "zu wenige Läufe" if laeufe else "keine Läufe"
        alarme.append(f"{was}: {laeufe} am {tag}, erwartet mindestens {grenzen['min_laeufe']}")
    return alarme


def main(argv: list[str] | None = None) -> int:
    p = argparse.ArgumentParser(prog="python -m agent_guardrails.waechter")
    p.add_argument("projektordner", type=Path)
    p.add_argument("--tag", type=dt.date.fromisoformat, default=dt.date.today())
    args = p.parse_args(argv)
    config = args.projektordner / "config.md"
    if not config.is_file():
        sys.exit(f"{config} fehlt")
    cfg = yaml.safe_load(config.read_text(encoding="utf-8").split("---", 2)[1])
    grenzen = (cfg or {}).get("monitoring") or {}
    if fehlt := [k for k in GRENZEN if k not in grenzen]:
        sys.exit(f"{config}: unter `monitoring:` fehlt {', '.join(fehlt)}")

    spans, defekt = lies_spans(args.projektordner / "traces")
    if defekt:
        print(f"Hinweis: {defekt} defekte Zeilen in traces/ übersprungen")
    alarme = pruefe(spans, grenzen, args.tag.isoformat())
    for a in alarme:
        print(f"ALARM {a}")
    if not alarme:
        print(f"{args.tag}: in Ordnung")
    if grenzen.get("bei_kosten") == "stoppen" and any(a.startswith(KOSTEN_ALARM) for a in alarme):
        stop = args.projektordner / f"STOP-{cfg['identity']['agent_id']}"
        stop.touch()
        print(f"{stop.name} angelegt: der Agent ist angehalten, bis die Datei von Hand gelöscht wird")
    return 1 if alarme else 0


if __name__ == "__main__":
    sys.exit(main())
