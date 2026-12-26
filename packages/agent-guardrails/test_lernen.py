"""Selbsttest ohne Model-Calls: uv run python test_lernen.py"""
import json
import os
import tempfile
import time
from pathlib import Path

from langchain.messages import AIMessage, HumanMessage, ToolMessage

from agent_guardrails import TAINT_NOTE, load_policy
from agent_guardrails.lernen import lies_inhalt, lies_jsonl, prune_inhalt, schreibe_inhalt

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

print("lernen: ok")
