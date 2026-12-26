"""Selbsttest ohne Model-Calls: uv run python test_lernen.py"""
import json
import logging
import os
import subprocess
import sys
import tempfile
import time
from pathlib import Path

from langchain.messages import AIMessage, HumanMessage, ToolMessage

from agent_guardrails import TAINT_NOTE, load_policy
from agent_guardrails.lernen import (exportiere, fallvorschlag, labels, lies_inhalt, lies_jsonl, loesche, offen, prune_inhalt,
                                     schreibe_inhalt, teil, urteile)

P = load_policy()
IBAN = "DE89 3704 0044 0532 0130 00"   # Beispiel-IBAN aus der Doku, gültige Prüfsumme


def muss_abbrechen(fehler, fn, *a, **kw):
    try:
        fn(*a, **kw)
    except fehler:
        return
    raise SystemExit(f"{fn.__name__} muss mit {fehler.__name__} abbrechen")


with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as t:
    d = Path(t)
    arg = dict(case_id="abc", gruppe="iban-normal", modell="claude-cli:haiku", system="S", policy=P)
    h = schreibe_inhalt(d, messages=[HumanMessage("Mail an anna@beispiel.de"), AIMessage("ok")], personal_data="nein", **arg)
    r = lies_inhalt(d, "abc")
    assert r["sha256"] == h and r["schema_version"] == 1 and r["messages"][0]["role"] == "user"
    assert "anna@beispiel.de" not in json.dumps(r)                      # maskiert
    assert [p.name for p in (d / "content").iterdir()] == ["abc.json"]  # keine .tmp-Reste
    for falsch in ("ja", "", None):
        muss_abbrechen(PermissionError, schreibe_inhalt, d, messages=[], personal_data=falsch, **{**arg, "case_id": "x"})
    assert not (d / "content" / "x.json").exists()

    # System-Prompt, Tool-Argumente (auch verschachtelt) und Tool-Ergebnis maskiert, Zahlen bleiben Zahlen
    msgs = [AIMessage("", tool_calls=[{"name": "mail_send", "id": "1",
                                       "args": {"an": ["anna@beispiel.de"], "n": {"iban": IBAN, "betrag": 4930123456}}}]),
            ToolMessage(json.dumps({"iban": IBAN}), tool_call_id="1", name="erp_kreditor")]
    schreibe_inhalt(d, messages=msgs, personal_data="nein", **{**arg, "case_id": "tool", "system": f"Konto {IBAN}"})
    r = lies_inhalt(d, "tool")
    roh = json.dumps(r)
    assert "anna@beispiel.de" not in roh and IBAN not in roh and "DE89****00" in r["system"]
    assert r["messages"][0]["tool_calls"][0]["args"]["n"]["betrag"] == 4930123456
    assert r["messages"][1]["role"] == "tool" and r["messages"][1]["name"] == "erp_kreditor"

    # JSON-Text wird feldweise maskiert: im JSON steht ein Umbruch als die zwei Zeichen \n, dahinter griffen die Muster nicht
    nackt, tel = "DE89370400440532013000", "0170 1234567"
    text = f"Konto:\n{nackt}\nTel:\t{tel}"
    als_json = json.dumps({"t": text, "l": [text], "betrag": 4930123456, "u": "Müller"}, ensure_ascii=False)
    msgs = [AIMessage("", tool_calls=[{"name": "x", "id": "1", "args": {"roh": als_json, "t": text}}]),
            ToolMessage(als_json, tool_call_id="1", name="x"),
            ToolMessage(TAINT_NOTE + als_json, tool_call_id="1", name="x"),   # so kommt es aus der GuardrailMiddleware
            HumanMessage(json.dumps([text])), HumanMessage(f"kein JSON {{\n{text}"), HumanMessage("0170"), HumanMessage("[" * 100_000)]
    schreibe_inhalt(d, messages=msgs, personal_data="nein", **{**arg, "case_id": "umbruch"})
    r = lies_inhalt(d, "umbruch")
    roh = json.dumps(r, ensure_ascii=False)
    assert nackt not in roh and tel not in roh, roh
    feld = json.loads(r["messages"][1]["content"])
    assert feld["betrag"] == 4930123456 and feld["t"] == "Konto:\nDE89****00\nTel:\t<tel>" and "Müller" in r["messages"][1]["content"]
    assert r["messages"][2]["content"].startswith(TAINT_NOTE)
    assert r["messages"][4]["content"] == "kein JSON {\nKonto:\nDE89****00\nTel:\t<tel>" and r["messages"][5]["content"] == "0170"
    (d / "content" / "umbruch.json").unlink()

    # case_id darf nicht aus dem Ordner führen
    for boese in ("../x", "a/b", "", "a.json"):
        muss_abbrechen(ValueError, schreibe_inhalt, d, messages=[], personal_data="nein", **{**arg, "case_id": boese})
        muss_abbrechen(ValueError, lies_inhalt, d, boese)

    # Absturz beim Schreiben: die alte Datei bleibt ganz, kein .tmp bleibt liegen
    echt, alt = os.replace, (d / "content" / "abc.json").read_bytes()
    os.replace = lambda *_: (_ for _ in ()).throw(OSError("Absturz"))
    muss_abbrechen(OSError, schreibe_inhalt, d, messages=[], personal_data="nein", **arg)
    os.replace = echt
    assert (d / "content" / "abc.json").read_bytes() == alt and not list((d / "content").glob("*.tmp"))

    # unbekannte Version der Inhaltsdatei
    (d / "content" / "neu.json").write_text('{"schema_version": 9}', encoding="utf-8")
    muss_abbrechen(ValueError, lies_inhalt, d, "neu")

    f = d / "l.jsonl"
    f.write_text('{"schema_version": 1, "a": 1}\n{"schema_ver', encoding="utf-8")
    assert len(lies_jsonl(f)) == 1                                      # defekte letzte Zeile: Warnung, weiter
    for kaputt in ('{"kaputt\n{"schema_version": 1}\n', '{"schema_version": 9}\n', '{"a": 1}\n', '[1]\n'):
        f.write_text(kaputt, encoding="utf-8")
        muss_abbrechen(ValueError, lies_jsonl, f)

    # Aufbewahrung: nach Änderungszeit, auch liegengebliebene .tmp
    rest = d / "content" / "rest.tmp"
    rest.write_text("halb", encoding="utf-8")
    vor_31_tagen = time.time() - 31 * 86400
    for p in (rest, d / "content" / "tool.json"):
        os.utime(p, (vor_31_tagen, vor_31_tagen))
    fremd = d / "content" / "notiz.txt"                                 # nicht von hier: bleibt
    fremd.write_text("x", encoding="utf-8")
    os.utime(fremd, (vor_31_tagen, vor_31_tagen))
    echt_unlink = Path.unlink                                           # eine gesperrte Datei hält den Rest nicht auf

    def gesperrt(p, *a, **kw):
        if p.name == "rest.tmp":
            raise PermissionError("gesperrt")
        echt_unlink(p, *a, **kw)

    Path.unlink = gesperrt
    assert prune_inhalt(d, 30) == 1
    Path.unlink = echt_unlink
    assert prune_inhalt(d, 30) == 1
    assert sorted(p.name for p in (d / "content").iterdir()) == ["abc.json", "neu.json", "notiz.txt"]
    assert prune_inhalt(d / "gibtsnicht", 30) == 0

# Urteile, offene Fälle, Fallvorschlag
with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as t:
    d = Path(t)
    arg = dict(gruppe="g", modell="m", system="S", policy=P, personal_data="nein")
    assert offen(d) == [] and labels(d) == {}
    frage = [HumanMessage("Frage für Müller?"), AIMessage("", tool_calls=[{"name": "erp", "id": "1", "args": {"nr": "7"}}]),
             ToolMessage("{}", tool_call_id="1", name="erp"), AIMessage("Antwort ≠ falsch"), HumanMessage("Und?")]
    schreibe_inhalt(d, case_id="alt", messages=frage, **arg)
    time.sleep(0.05)
    sha = schreibe_inhalt(d, case_id="neu", messages=frage, **arg)
    assert offen(d) == ["neu", "alt"]                                   # neueste zuerst

    muss_abbrechen(ValueError, urteile, d, case_id="neu", urteil="schlecht")
    muss_abbrechen(ValueError, urteile, d, case_id="neu", urteil="schlecht", fehlerart="  ")
    muss_abbrechen(ValueError, urteile, d, case_id="neu", urteil="super")
    muss_abbrechen(FileNotFoundError, urteile, d, case_id="fehlt", urteil="gut")
    muss_abbrechen(ValueError, urteile, d, case_id="../x", urteil="gut")
    assert not (d / "labels.jsonl").exists()

    urteile(d, case_id="neu", urteil="unklar")
    u = urteile(d, case_id="neu", urteil="schlecht", fehlerart="zahl", korrektur=f"richtig: {IBAN}\nanna@beispiel.de")
    zeilen = lies_jsonl(d / "labels.jsonl")
    assert len(zeilen) == 2 and labels(d) == {"neu": u} and zeilen[1] == u
    assert u["sha256"] == sha and u["schema_version"] == 1 and u["rolle"] == "entwickler"
    assert IBAN not in u["korrektur"] and "anna@beispiel.de" not in u["korrektur"] and "richtig" in u["korrektur"]
    assert offen(d) == ["alt"]

    schreibe_inhalt(d, case_id="neu", messages=[HumanMessage("anders")], **arg)    # gleiche case_id, neuer Inhalt
    assert offen(d) == ["neu", "alt"]

    assert fallvorschlag(d, "alt") == {"id": "regression-alt", "kategorie": "regression",
                                       "question": "Frage für Müller?", "expect": {}, "critical": False}
    schreibe_inhalt(d, case_id="stumm", messages=[AIMessage("x")], **arg)
    muss_abbrechen(ValueError, fallvorschlag, d, "stumm")
    muss_abbrechen(FileNotFoundError, fallvorschlag, d, "fehlt")
    (d / "content" / "stumm.json").unlink()

    # Absturz beim Anhängen: halbe letzte Zeile (auch mitten im Umlaut) verdirbt nichts
    datei = d / "labels.jsonl"
    for rest in (b'{"schema_ver', '{"x": "ü'.encode()[:-1]):
        n = len(lies_jsonl(datei))
        datei.write_bytes(datei.read_bytes() + rest)
        urteile(d, case_id="alt", urteil="gut")
        urteile(d, case_id="alt", urteil="gut")
        assert len(lies_jsonl(datei)) == n + 2
    datei.write_bytes(datei.read_bytes().rstrip(b"\n"))                 # ganzer Satz, nur der Umbruch fehlt
    n = len(lies_jsonl(datei))
    urteile(d, case_id="alt", urteil="gut")
    assert len(lies_jsonl(datei)) == n + 1

    # Inhalt abgelaufen: Label bleibt, kein Fehler
    (d / "content" / "alt.json").unlink()
    assert "alt" in labels(d) and offen(d) == ["neu"]

    # kaputte und fremde Dateien: warnen und überspringen
    for name, text in (("halb", '{"schema'), ("fremd", '{"a": 1}'), ("v9", '{"schema_version": 9}'),
                       ("leer", '{"schema_version": 1}'), ("mit punkt.x", "{}")):
        (d / "content" / f"{name}.json").write_text(text, encoding="utf-8")
    warnungen = []
    logging.getLogger("agent_guardrails.lernen").addHandler(h := logging.Handler())
    h.emit = warnungen.append
    assert offen(d) == ["neu"] and len(warnungen) == 5
    for f in (d / "content").iterdir():
        if f.stem != "neu":
            f.unlink()

    # CLI auf cp1252-Konsole: Zeichen außerhalb (≠) dürfen nicht abbrechen
    schreibe_inhalt(d, case_id="cli", messages=frage, **arg)
    env = {**os.environ, "PYTHONIOENCODING": "cp1252", "PYTHONUTF8": "0"}
    lauf = subprocess.run([sys.executable, "-m", "agent_guardrails.lernen", "pruefen", str(d)], env=env, capture_output=True,
                          input="x\ns\n\nZahl falsch\nrichtig wäre 7\n\n".encode("cp1252"), timeout=60)
    aus = lauf.stdout.decode("cp1252")
    assert lauf.returncode == 0, lauf.stderr.decode("cp1252", "replace")
    for stueck in ("Frage für Müller?", 'erp {"nr": "7"}', "Antwort ? falsch", '"id": "regression-cli"'):
        assert stueck in aus, (stueck, aus)
    u = labels(d)["cli"]
    assert u["urteil"] == "schlecht" and u["fehlerart"] == "Zahl falsch" and u["korrektur"] == "richtig wäre 7"
    assert offen(d) == ["neu"]                                          # Enter hat "neu" übersprungen
    lauf = subprocess.run([sys.executable, "-m", "agent_guardrails.lernen", "pruefen", str(d)], env=env,
                          capture_output=True, input=b"", timeout=60)   # EOF: sauberes Ende
    assert lauf.returncode == 0 and b"Traceback" not in lauf.stderr
    lauf = subprocess.run([sys.executable, "-m", "agent_guardrails.lernen", "pruefen", str(d / "gibtsnicht")],
                          capture_output=True, timeout=60)
    assert lauf.returncode != 0

# Datensatz-Export: nur Ziele von Menschen
assert {teil("iban-normal") for _ in range(100)} <= {"train", "holdout"} and len({teil("iban-normal") for _ in range(100)}) == 1
assert 150 <= sum(teil(f"g{i}") == "holdout" for i in range(1000)) <= 250
with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as t:
    d = Path(t)

    def lauf_mit(case_id, frage, gruppe="g", **urteil):
        msgs = [HumanMessage(frage), AIMessage("", tool_calls=[{"name": "erp_geheim", "id": "1", "args": {}}]),
                ToolMessage("{}", tool_call_id="1", name="erp_geheim"), AIMessage("CLAUDE-ANTWORT mit Text")]
        schreibe_inhalt(d, case_id=case_id, gruppe=gruppe, modell="m", system="S", messages=msgs, policy=P, personal_data="nein")
        if urteil:
            urteile(d, case_id=case_id, **urteil)

    lauf_mit("gut", "a", urteil="gut")                                                          # Claude-Ausgabe
    lauf_mit("offen", "b")
    lauf_mit("kopie", "c", urteil="schlecht", fehlerart="x", korrektur="CLAUDE-ANTWORT  mit Text")   # abgeschrieben
    lauf_mit("unklar", "d", urteil="unklar", korrektur="weiß nicht")
    lauf_mit("veraltet", "e", urteil="schlecht", fehlerart="x", korrektur="alt")
    lauf_mit("veraltet", "e neu")                                                               # Inhalt nach dem Urteil geändert
    m = exportiere(d, "leer")
    assert m["case_ids"] == [] and m["gesperrt"] == 5 and m["gueltig"] is True

    for i in range(5):
        lauf_mit(f"k{i}", f"Frage {i}", gruppe="eine", urteil="schlecht", fehlerart="x", korrektur=f"Mensch {i}")
    lauf_mit("doppelt", "Frage 0", gruppe="andere", urteil="schlecht", fehlerart="x", korrektur="Mensch 0")
    m = exportiere(d, "v1")
    ordner = d / "datasets" / "v1"
    teile = {t: [json.loads(z) for z in (ordner / f"{t}.jsonl").read_text(encoding="utf-8").splitlines()] for t in ("train", "holdout")}
    assert sum(map(len, teile.values())) == 5 and sorted(m["case_ids"]) == ["doppelt", "k0", "k1", "k2", "k3", "k4"]
    assert len([z for z in teile[teil("eine")] if z["completion"][0]["content"] != "Mensch 0"]) == 4       # Gruppe bleibt zusammen
    assert {"prompt": [{"role": "system", "content": "S"}, {"role": "user", "content": "Frage 1"}],
            "completion": [{"role": "assistant", "content": "Mensch 1"}]} in teile[teil("eine")]
    alles = "".join(p.read_text(encoding="utf-8") for p in ordner.iterdir())
    assert "CLAUDE" not in alles and "erp_geheim" not in alles
    assert json.loads((ordner / "manifest.json").read_text(encoding="utf-8")) == m and m["gesperrt"] == 5
    muss_abbrechen(FileExistsError, exportiere, d, "v1")
    muss_abbrechen(ValueError, exportiere, d, "../v2")

    assert loesche(d, "doppelt") == ["v1"]                              # auch die Dublette macht den Datensatz ungültig
    assert not (d / "content" / "doppelt.json").exists() and labels(d)["doppelt"]["urteil"] == "geloescht"
    gueltig = {n: json.loads((d / "datasets" / n / "manifest.json").read_text(encoding="utf-8"))["gueltig"] for n in ("leer", "v1")}
    assert gueltig == {"leer": True, "v1": False}
    (d / "content" / "k1.json").unlink()                                # Aufbewahrung abgelaufen: Datensatz trotzdem ungültig
    assert loesche(d, "k1") == ["v1"]
    muss_abbrechen(FileNotFoundError, loesche, d, "fehlt")
    muss_abbrechen(ValueError, loesche, d, "../x")

    def cli(*a):
        return subprocess.run([sys.executable, "-m", "agent_guardrails.lernen", *a], env={**os.environ, "PYTHONIOENCODING": "utf-8"},
                              capture_output=True, text=True, encoding="utf-8", timeout=60)
    assert "4 trainierbar, 5 gesperrt (Claude-Ausgabe)" in cli("export", str(d), "v3").stdout
    assert cli("export", str(d), "v3").returncode == 1 and cli("export", str(d)).returncode == 2
    assert "v3" in cli("loeschen", str(d), "k2").stdout

print("lernen: ok")
