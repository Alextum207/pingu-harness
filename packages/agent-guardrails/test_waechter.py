"""Selbsttest des Wächters, ohne Modell: uv run python test_waechter.py"""
import json
import os
import subprocess
import sys
import tempfile
from pathlib import Path

from agent_guardrails.waechter import drift, pruefe

G = {"max_usd_tag": 0.5, "max_fehlerquote": 0.2, "max_p95_s": 60, "min_laeufe": 1}


def lauf(i, usd=.01, tool="OK", sek=5, art="betrieb"):
    b = {"trace_id": f"t{i}", "start": "2026-12-26T10:00:00+00:00", "end": f"2026-12-26T10:{sek // 60:02d}:{sek % 60:02d}+00:00"}
    return [{**b, "status": "OK", "attributes": {"gen_ai.operation.name": "invoke_agent", "run.kind": art}},
            {**b, "status": "OK", "attributes": {"gen_ai.operation.name": "chat", "run.kind": art} | ({} if usd is None else {"cost.usd": usd})},
            {**b, "status": tool, "attributes": {"gen_ai.operation.name": "execute_tool", "run.kind": art}}]


def alarm(*laeufe, tag="2026-12-26"):
    return " | ".join(pruefe([s for l in laeufe for s in l], G, tag))


assert alarm(*[lauf(i) for i in range(10)]) == ""
assert "Kosten" in alarm(lauf(1, usd=.6))
assert "Fehlerquote" in alarm(*[lauf(i, tool="ERROR" if i < 5 else "OK") for i in range(10)])
assert "Antwortzeit" in alarm(*[lauf(i, sek=90) for i in range(10)])
assert "keine Läufe" in alarm(tag="2026-12-26")
assert "Kosten unbekannt" in alarm(lauf(1, usd=None))
assert "keine Läufe" in alarm(lauf(1, usd=9, tool="ERROR", art="eval"))      # Evals zählen nicht als Betrieb

# gescheiterte Modell-Aufrufe haben nie Kosten: kein "Kosten unbekannt"
kaputt = lauf(1, usd=None)
kaputt[1]["status"] = "ERROR"
assert "Kosten unbekannt" not in alarm(kaputt)
assert "keine Läufe" in alarm(lauf(1), tag="2026-12-27")                      # anderer Tag zählt nicht
assert alarm(*[lauf(i, sek=90 if i == 0 else 5) for i in range(20)]) == ""    # p95 nach Rang: 1 von 20 darf ausreißen
# unvollständige oder fremde Zeilen brechen nichts
muell = [[{}, {"attributes": None}, 5, {"attributes": {"run.kind": "betrieb"}},
          {"start": "kaputt", "attributes": {"run.kind": "betrieb"}},
          {"start": "2026-12-26T10:00:00+00:00", "attributes": {"run.kind": "betrieb", "gen_ai.operation.name": "invoke_agent"}}]]
assert alarm(*muell) == ""


# Drift: der Tag gegen die sieben Tage davor
def dlauf(i, tag="2026-12-25", tool="suche", tokens=100, fehler=None, art="betrieb"):
    b = {"trace_id": f"{tag}-{art}-{i}", "start": f"{tag}T10:00:00+00:00", "end": f"{tag}T10:00:05+00:00", "status": "OK"}
    a = {"run.kind": art}
    return [{**b, "attributes": a | {"gen_ai.operation.name": "invoke_agent"}},
            {**b, "attributes": a | {"gen_ai.operation.name": "chat", "gen_ai.usage.input_tokens": tokens - 10,
                                     "gen_ai.usage.output_tokens": 10}},
            {**b, "status": "ERROR" if fehler else "OK", "attributes": a | {"gen_ai.operation.name": "execute_tool",
                                 "gen_ai.tool.name": tool} | ({"error.type": fehler} if fehler else {})}]


def dr(*laeufe, **kw):
    return " | ".join(drift([s for l in laeufe for s in l], "2026-12-26", **kw))


davor = [dlauf(i, tool="buchen" if i < 2 else "suche") for i in range(20)]          # 10 % buchen
heute = lambda **kw: [dlauf(i, "2026-12-26", **kw) for i in range(10)]
gleich = [dlauf(i, "2026-12-26", tool="buchen" if i < 1 else "suche") for i in range(10)]
assert dr(*davor, *gleich) == "", dr(*davor, *gleich)
aus = dr(*davor, *[dlauf(i, "2026-12-26", tool="buchen" if i < 6 else "suche") for i in range(10)])
assert "Tool buchen" in aus and "60%" in aus and "10%" in aus, aus
assert "Tool buchen" in dr(*davor, *[dlauf(i, "2026-12-26", tool="buchen" if i < 3 else "suche") for i in range(10)])   # genau 20 Punkte
assert "Tokens pro Lauf" in dr(*davor, *gleich[:1], *heute(tokens=200)[1:])
assert "Tokens" not in dr(*davor, *heute(tokens=149)) and "Tokens" in dr(*davor, *heute(tokens=50))
assert "Fehler timeout" in dr(*davor, *heute(fehler="timeout"))
assert "zu wenig Daten" in dr(*davor[:19], *heute())
assert "zu wenig Daten" in dr(*[dlauf(i, "2026-12-18") for i in range(20)], *heute())   # 8 Tage alt: außerhalb
assert "zu wenig Daten" not in dr(*[dlauf(i, "2026-12-19") for i in range(20)], *gleich)
assert "zu wenig Daten" in dr(*[dlauf(i, art="eval") for i in range(30)], *heute())     # nur Betrieb
assert dr(*davor, *gleich, *[dlauf(i, "2026-12-26", tool="x", tokens=9999, art="eval") for i in range(30)]) == ""
assert dr(*davor) == ""                                                                  # heute keine Läufe
assert dr(*davor, *heute(tokens=200), grenzen={"drift_anteil": 0.2, "drift_tokens": 2}) == ""


# CLI: Exit-Code, STOP-Datei, defekte Zeilen, fehlende Konfiguration
def cli(ordner, *args):
    p = subprocess.run([sys.executable, "-m", "agent_guardrails.waechter", str(ordner), "--tag", "2026-12-26", *args],
                       capture_output=True, encoding="utf-8", env=os.environ | {"PYTHONIOENCODING": "utf-8"})
    return p.returncode, p.stdout + p.stderr


def projekt(d, bei_kosten="stoppen", spans=(), monitoring=True, rest="", **werte):
    m = {"max_usd_tag": 0.5, "max_fehlerquote": 0.2, "max_p95_s": 60, "min_laeufe": 0, "bei_kosten": bei_kosten} | werte
    zeile = "monitoring: {" + ", ".join(f"{k}: {v}" for k, v in m.items()) + "}\n"
    (d / "config.md").write_text(f"---\nidentity: {{agent_id: probe}}\n{zeile if monitoring else ''}---\n# Rolle\n", encoding="utf-8")
    (d / "traces").mkdir(exist_ok=True)
    (d / "traces" / "2026-12-26.jsonl").write_text("".join(json.dumps(s) + "\n" for s in spans) + rest, encoding="utf-8")


with tempfile.TemporaryDirectory() as tmp:
    d = Path(tmp)
    stop = d / "STOP-probe"
    projekt(d, rest='{"abgeschn\n')
    code, aus = cli(d)
    assert code == 0 and "1 defekte" in aus and "in Ordnung" in aus and not stop.exists(), (code, aus)

    for grund, spans in (("Kosten unbekannt", lauf(1, usd=None)), ("Fehlerquote", lauf(1, tool="ERROR"))):
        projekt(d, spans=spans)
        code, aus = cli(d)
        assert code == 1 and grund in aus and not stop.exists(), (code, aus)   # stoppt nur bei überschrittener Grenze

    projekt(d, bei_kosten="melden", spans=lauf(1, usd=.6))
    code, aus = cli(d)
    assert code == 1 and "Kosten" in aus and not stop.exists(), (code, aus)

    projekt(d, spans=lauf(1, usd=.6))
    code, aus = cli(d)
    assert code == 1 and stop.exists() and "STOP-probe" in aus, (code, aus)
    projekt(d, spans=lauf(1))
    assert cli(d)[0] == 0 and stop.exists()                                    # Aufheben nur von Hand

    # vorhandene STOP-Datei wird genannt, der Exit-Code bleibt
    assert "STOP-probe liegt vor" in cli(d)[1]
    stop.unlink()
    (d / "STOP").touch()
    code, aus = cli(d)
    assert code == 0 and "STOP liegt vor" in aus and "angehalten" in aus, (code, aus)
    (d / "STOP").unlink()
    assert "angehalten" not in cli(d)[1]

    # Drift ist nur eine Warnung
    projekt(d, spans=lauf(1))
    code, aus = cli(d)
    assert code == 0 and "WARNUNG Drift: zu wenig Daten" in aus, (code, aus)

    # Tippfehler und falsche Werte: klare Meldung statt Traceback oder abgeschaltetem Stopp
    for falsch in ({"bei_kosten": "stopen"}, {"bei_kosten": "Stoppen"}, {"bei_kosten": "null"}, {"max_usd_tag": '"0,5"'},
                   {"max_usd_tag": "1e-4"}, {"max_p95_s": "null"}, {"min_laeufe": "true"}, {"max_usd_tag": ".nan"},
                   {"max_fehlerquote": 20}, {"max_fehlerquote": -0.1}, {"drift_anteil": 20}, {"drift_tokens": "viel"},
                   {"max_usd_tag": -1}, {"max_p95_s": -1}, {"min_laeufe": -1}, {"drift_tokens": -0.5}):
        projekt(d, spans=lauf(1, usd=.6), **falsch)
        code, aus = cli(d)
        assert code == 1 and next(iter(falsch)) in aus and "Traceback" not in aus and "ALARM" not in aus, (falsch, code, aus)

    projekt(d, monitoring=False)
    code, aus = cli(d)
    assert code == 1 and "monitoring" in aus and "Traceback" not in aus, (code, aus)

with tempfile.TemporaryDirectory() as tmp:                                     # ohne traces-Ordner
    (Path(tmp) / "config.md").write_text("---\nmonitoring: {max_usd_tag: 1, max_fehlerquote: 1, max_p95_s: 1, min_laeufe: 0, bei_kosten: melden}\n---\n",
                                         encoding="utf-8")
    code, aus = cli(tmp)
    assert code == 0 and "in Ordnung" in aus, (code, aus)

print("ok")
