"""Wächter: prüft die Betriebs-Spans eines Tages gegen `monitoring:` aus config.md.

    uv run python -m agent_guardrails.waechter <projektordner> [--tag JJJJ-MM-TT]      Exit 1 bei Alarm

Ein Tag ist der lokale Kalendertag (wie die Dateinamen in traces/); die Zeitstempel der Spans sind UTC und werden
dafür umgerechnet. Nur run.kind == "betrieb" zählt, Evals verzerren Kosten und Fehler.
Bei überschrittener Kostengrenze und `bei_kosten: stoppen` entsteht STOP-<agent_id> (runtime.KillSwitchMiddleware).
Die Datei wird nur von Hand gelöscht.
Drift (Tag gegen die 7 Tage davor) ist nur eine Warnung und ändert den Exit-Code nicht.
"""
import argparse
import datetime as dt
import math
import sys
from collections import Counter
from pathlib import Path

import yaml

from .tracing import lies_spans

GRENZEN = ("max_usd_tag", "max_fehlerquote", "max_p95_s", "min_laeufe")
DRIFT = {"drift_anteil": 0.2, "drift_tokens": 0.5}     # Änderung in Anteilspunkten / relativ
ANTEILE = ("max_fehlerquote", "drift_anteil")          # 0 bis 1
MIN_LAEUFE_DRIFT = 20
KOSTEN_ALARM = "Kosten:"       # nur dieser Alarm stoppt; "Kosten unbekannt" meldet nur


def _zeit(wert) -> dt.datetime | None:
    try:
        return dt.datetime.fromisoformat(wert).astimezone()
    except (TypeError, ValueError):
        return None


def _betrieb(spans: list[dict]):
    """(Span, Attribute, Beginn) aller Betriebs-Spans mit lesbarem Beginn; Beginn in Ortszeit."""
    for s in spans:
        a = s.get("attributes") if isinstance(s, dict) else None
        if isinstance(a, dict) and a.get("run.kind") == "betrieb" and (start := _zeit(s.get("start"))):
            yield s, a, start


def pruefe(spans: list[dict], grenzen: dict, tag: str) -> list[str]:
    """Alarme des Tages; leere Liste = in Ordnung. Unvollständige Spans werden übergangen."""
    heute = [x for x in _betrieb(spans) if x[2].date().isoformat() == tag]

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


def _kennzahlen(spans: list) -> tuple[dict, float]:
    """({Kennzahl: Anteil}, Tokens pro Lauf) über Betriebs-Spans. Fehlerquote je Lauf, Tool-Anteil je Tool-Aufruf."""
    laeufe = {s.get("trace_id") for s, _, _ in spans}
    tools, fehler, tokens = Counter(), {}, 0
    for s, a, _ in spans:
        if a.get("gen_ai.operation.name") == "execute_tool":
            tools[str(a.get("gen_ai.tool.name"))] += 1
        elif a.get("gen_ai.operation.name") == "chat":
            tokens += sum(n for k in ("input", "output") if isinstance(n := a.get(f"gen_ai.usage.{k}_tokens"), (int, float)))
        if s.get("status") == "ERROR":
            fehler.setdefault(str(a.get("error.type", "ohne error.type")), set()).add(s.get("trace_id"))
    anteile = {f"Tool {t}": n / tools.total() for t, n in tools.items()}
    anteile |= {f"Fehler {t}": len(ids) / len(laeufe) for t, ids in fehler.items()}
    return anteile, tokens / len(laeufe)


def drift(spans: list[dict], tag: str, tage: int = 7, grenzen: dict | None = None) -> list[str]:
    """Warnungen: der Tag weicht von den `tage` Tagen davor ab. Ohne Läufe am Tag gibt es nichts zu vergleichen."""
    g = DRIFT | (grenzen or {})
    ab = (dt.date.fromisoformat(tag) - dt.timedelta(days=tage)).isoformat()
    heute, davor = [], []
    for x in _betrieb(spans):
        d = x[2].date().isoformat()
        if ab <= d <= tag:
            (heute if d == tag else davor).append(x)
    n = sum(a.get("gen_ai.operation.name") == "invoke_agent" for _, a, _ in davor)
    if n < MIN_LAEUFE_DRIFT:
        return [f"Drift: zu wenig Daten ({n} Läufe in den {tage} Tagen davor, nötig {MIN_LAEUFE_DRIFT})"]
    if not heute:
        return []
    (neu, tokens_neu), (alt, tokens_alt) = _kennzahlen(heute), _kennzahlen(davor)
    warnungen = []
    for k in sorted(neu.keys() | alt.keys()):
        jetzt, vorher = neu.get(k, 0), alt.get(k, 0)
        if round(abs(jetzt - vorher), 9) >= g["drift_anteil"]:          # round: 0.3 - 0.1 < 0.2
            warnungen.append(f"Drift: {k} bei {jetzt:.0%}, davor {vorher:.0%}")
    if tokens_alt and abs(tokens_neu / tokens_alt - 1) >= g["drift_tokens"]:
        warnungen.append(f"Drift: Tokens pro Lauf {tokens_neu:.0f}, davor {tokens_alt:.0f} ({tokens_neu / tokens_alt - 1:+.0%})")
    return warnungen


def _pruefe_grenzen(grenzen: dict) -> str | None:
    """Fehlermeldung zur Konfiguration oder None. Ein Tippfehler darf keine Grenze und keinen Stopp abschalten."""
    if fehlt := [k for k in (*GRENZEN, "bei_kosten") if k not in grenzen]:
        return f"unter `monitoring:` fehlt {', '.join(fehlt)}"
    if grenzen["bei_kosten"] not in ("stoppen", "melden"):
        return f"bei_kosten muss `stoppen` oder `melden` sein, nicht {grenzen['bei_kosten']!r}"
    for k in (*GRENZEN, *DRIFT):
        w = grenzen.get(k, DRIFT.get(k))
        if isinstance(w, bool) or not isinstance(w, (int, float)) or not math.isfinite(w):
            return f"{k} muss eine Zahl sein (mit Dezimalpunkt, z. B. 0.5 oder 1.0e-4), nicht {w!r}"
        if w < 0:
            return f"{k} darf nicht negativ sein, nicht {w}"
        if k in ANTEILE and not 0 <= w <= 1:
            return f"{k} ist ein Anteil zwischen 0 und 1, nicht {w}"
    return None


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
    if fehler := _pruefe_grenzen(grenzen):
        sys.exit(f"{config}: {fehler}")

    spans, defekt = lies_spans(args.projektordner / "traces")
    if defekt:
        print(f"Hinweis: {defekt} defekte Zeilen in traces/ übersprungen")
    alarme = pruefe(spans, grenzen, args.tag.isoformat())
    for a in alarme:
        print(f"ALARM {a}")
    if not alarme:
        print(f"{args.tag}: in Ordnung")
    for w in drift(spans, args.tag.isoformat(), grenzen={k: grenzen[k] for k in DRIFT if k in grenzen}):
        print(f"WARNUNG {w}")
    agent_id = (cfg.get("identity") or {}).get("agent_id")
    eigene = args.projektordner / (f"STOP-{agent_id}" if agent_id else "STOP")
    liegen = [f for f in dict.fromkeys((args.projektordner / "STOP", eigene)) if f.exists()]   # wie KillSwitchMiddleware
    for f in liegen:
        print(f"{f.name} liegt vor: der Agent ist weiterhin angehalten")
    if grenzen["bei_kosten"] == "stoppen" and eigene not in liegen and any(a.startswith(KOSTEN_ALARM) for a in alarme):
        eigene.touch()
        print(f"{eigene.name} angelegt: der Agent ist angehalten, bis die Datei von Hand gelöscht wird")
    return 1 if alarme else 0


if __name__ == "__main__":
    sys.exit(main())
