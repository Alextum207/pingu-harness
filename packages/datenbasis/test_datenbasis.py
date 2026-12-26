"""Tests für das Laden (ERP, Mails, Traces) , Prüfregeln und Datenprodukte. Kein Modell, nur erfundene Daten, alles in temporären Ordnern.

    uv run python test_datenbasis.py                 # alle, in 4 Prozessen
    uv run python test_datenbasis.py test_regeln     # einzelne
"""
import json
import os
import re
import sqlite3
import subprocess
import sys
import tempfile
from concurrent.futures import ThreadPoolExecutor
from contextlib import closing
from datetime import UTC, datetime
from pathlib import Path



def alle_tests() -> None:
    """4 Prozesse statt einem je Test (der Import von dlt kostet Sekunden), nach Laufzeit verteilt."""
    gruppen = [["test_produkte"],
               ["test_pipeline_ordner_waechst_nicht", "test_regeln"],
               ["test_vertrag_und_neustart", "test_halber_lauf", "test_mails"],
               ["test_laden_und_verlauf", "test_gleiche_zeilen", "test_traces", "test_korrekturen_leer",
                "test_leere_oder_fehlende_quelle"]]
    namen = re.findall(r"^def (test_\w+)", Path(__file__).read_text(encoding="utf-8"), re.M)
    gruppen[-1] += [n for n in namen if not any(n in g for g in gruppen)]      # neue Tests laufen auch ohne Eintrag

    def starte(gruppe: list[str]) -> subprocess.CompletedProcess:
        return subprocess.run([sys.executable, __file__, *gruppe], capture_output=True, text=True, encoding="utf-8",
                              errors="replace", env=os.environ | {"PYTHONIOENCODING": "utf-8"})

    fehler = 0
    with ThreadPoolExecutor(max_workers=4) as pool:
        for lauf in pool.map(starte, gruppen):
            print(lauf.stdout, end="")
            if lauf.returncode:
                print(lauf.stderr[-3000:])
                fehler += 1
    sys.exit(f"{fehler} Testprozesse fehlgeschlagen." if fehler else print("Alle Tests grün."))


if __name__ == "__main__" and len(sys.argv) == 1:
    sys.stdout.reconfigure(encoding="utf-8")
    alle_tests()

TMP = tempfile.TemporaryDirectory(ignore_cleanup_errors=True)
ORDNER = Path(TMP.name)
# dlt schreibt sonst unter ~/.dlt; .anonymous_id landet auch ohne Telemetrie im Benutzerordner
os.environ["DLT_DATA_DIR"] = str(ORDNER / "dlt_daten")
os.environ["HOME"] = os.environ["USERPROFILE"] = str(ORDNER / "heim")
(ORDNER / "heim").mkdir()

from laden import LeereQuelle, lade_erp, lade_ocel, lade_traces  # noqa: E402  (laden schaltet die Telemetrie vor dem dlt-Import ab)
from lauf import lauf  # noqa: E402
from pruefen import QuoteUeberschritten, Unvollstaendig, pruefe  # noqa: E402

import duckdb  # noqa: E402
from dlt.common.runtime import anon_tracker  # noqa: E402

sys.dont_write_bytecode = True
HIER = Path(__file__).resolve().parent
sys.path.insert(0, str(HIER.parents[1] / "test-finance-agent"))
sys.path.insert(0, str(HIER.parent / "mail-connector"))
import erp  # noqa: E402
from mail_ocel import to_ocel  # noqa: E402

TABELLEN = ["kreditoren", "rechnungen", "positionen", "korrekturen", "buchungen", "events"]


def aendern(db: Path, sql: str) -> None:
    with closing(sqlite3.connect(db)) as con, con:
        con.executescript(sql)


def quelle(db: Path) -> dict[str, int]:
    with closing(sqlite3.connect(db)) as con:
        return {f"erp_{t}": con.execute(f"SELECT COUNT(*) FROM {t}").fetchone()[0] for t in TABELLEN}


def lies(ziel: Path, sql: str) -> list[tuple]:
    with duckdb.connect(str(ziel), read_only=True) as con:
        return con.execute(sql).fetchall()


def zeilen(ziel: Path, nur_aktive: bool = False) -> dict[str, int]:
    wo = " WHERE _dlt_valid_to IS NULL" if nur_aktive else ""
    return {f"erp_{t}": lies(ziel, f"SELECT COUNT(*) FROM roh.erp_{t}{wo}")[0][0] for t in TABELLEN}


def bestand(ziel: Path) -> dict[str, list[tuple]]:
    return {t: lies(ziel, f"SELECT * FROM roh.erp_{t} ORDER BY ALL") for t in TABELLEN}


def neu(name: str) -> tuple[Path, Path]:
    return erp.build(ORDNER / name / "erp.db", seed=7), ORDNER / name / "basis.duckdb"


def bricht_ab(db: Path, ziel: Path, *woerter: str, art: type[Exception] = Exception) -> None:
    vorher = bestand(ziel)
    try:
        lade_erp(db, ziel)
    except art as fehler:
        for wort in woerter:
            assert wort in str(fehler), f"{wort!r} fehlt in: {fehler}"
    else:
        raise AssertionError(f"kein Abbruch ({woerter})")
    assert bestand(ziel) == vorher, f"Bestand nach Abbruch verändert ({woerter})"


def test_laden_und_verlauf():
    db, ziel = neu("verlauf")
    geliefert = lade_erp(db, ziel)
    assert geliefert == quelle(db) and geliefert["erp_rechnungen"] == 120 and geliefert["erp_kreditoren"] == 8
    assert zeilen(ziel) == quelle(db), zeilen(ziel)

    assert lade_erp(db, ziel) == quelle(db)
    assert zeilen(ziel) == quelle(db), zeilen(ziel)          # unverändert: in keiner Tabelle eine neue Version

    aendern(db, "UPDATE rechnungen SET betrag = 1.5 WHERE nr = 'RE-2026-0001'")
    lade_erp(db, ziel)
    versionen = lies(ziel, "SELECT betrag, _dlt_valid_to IS NULL FROM roh.erp_rechnungen WHERE nr = 'RE-2026-0001'")
    assert len(versionen) == 2 and [b for b, aktiv in versionen if aktiv] == [1.5], versionen

    aendern(db, "DELETE FROM rechnungen WHERE nr = 'RE-2026-0002'")
    lade_erp(db, ziel)
    weg = lies(ziel, "SELECT _dlt_valid_to IS NULL FROM roh.erp_rechnungen WHERE nr = 'RE-2026-0002'")
    assert weg == [(False,)], weg
    assert zeilen(ziel, nur_aktive=True) == quelle(db)


def test_gleiche_zeilen():
    db, ziel = neu("doppelt")
    lade_erp(db, ziel)
    for t in ("events", "positionen", "buchungen"):          # Tabellen ohne Schlüssel: identische Zeile dazu
        aendern(db, f"INSERT INTO {t} SELECT * FROM {t} WHERE rowid = (SELECT MIN(rowid) FROM {t})")
    lade_erp(db, ziel)
    assert zeilen(ziel) == quelle(db), (zeilen(ziel), quelle(db))
    for t in ("events", "positionen", "buchungen"):          # eine der beiden wieder weg: Version wird geschlossen
        aendern(db, f"DELETE FROM {t} WHERE rowid = (SELECT MAX(rowid) FROM {t})")
    lade_erp(db, ziel)
    assert zeilen(ziel, nur_aktive=True) == quelle(db), (zeilen(ziel, True), quelle(db))


def test_leere_oder_fehlende_quelle():
    db, ziel = neu("leer")
    lade_erp(db, ziel)
    for t in [t for t in TABELLEN if t != "korrekturen"]:
        erp.build(db, seed=7)
        aendern(db, f"DELETE FROM {t}")
        bricht_ab(db, ziel, t, art=LeereQuelle)
    bricht_ab(db.with_name("fehlt.db"), ziel, "fehlt.db", art=LeereQuelle)
    assert not db.with_name("fehlt.db").exists()             # read-only: nichts angelegt
    erp.build(db, seed=7)
    aendern(db, "DROP TABLE events")
    bricht_ab(db, ziel, "events", art=LeereQuelle)


def test_vertrag_und_neustart():
    db, ziel = neu("vertrag")
    lade_erp(db, ziel)
    faelle = [
        ("ALTER TABLE rechnungen ADD COLUMN waehrung TEXT DEFAULT 'EUR'", "waehrung"),
        ("ALTER TABLE events ADD COLUMN kanal TEXT", "kanal"),           # nur NULL, sähe dlt nicht
        ("ALTER TABLE rechnungen DROP COLUMN status", "status"),
        ("UPDATE rechnungen SET betrag = 'abc' WHERE nr = 'RE-2026-0003'", "betrag"),
    ]
    for i, (sql, wort) in enumerate(faelle):
        erp.build(db, seed=7)
        aendern(db, sql + "; UPDATE kreditoren SET name = 'Geändert GmbH' WHERE nr = '70001'")
        bricht_ab(db, ziel, wort)                            # auch die Kreditoren bleiben unverändert
        erp.build(db, seed=7)                                # repariert: nächster Lauf muss gelingen
        aendern(db, f"UPDATE kreditoren SET name = 'Repariert {i} GmbH' WHERE nr = '70001'")
        assert lade_erp(db, ziel) == quelle(db)
        assert lies(ziel, "SELECT name FROM roh.erp_kreditoren WHERE nr = '70001' AND _dlt_valid_to IS NULL") \
            == [(f"Repariert {i} GmbH",)]
        assert zeilen(ziel, nur_aktive=True) == quelle(db)

    db2, ziel2 = neu("erstlauf")                             # neue Spalte schon beim allerersten Lauf
    aendern(db2, "ALTER TABLE rechnungen ADD COLUMN waehrung TEXT DEFAULT 'EUR'")
    try:
        lade_erp(db2, ziel2)
    except Exception as fehler:
        assert "waehrung" in str(fehler), fehler
    else:
        raise AssertionError("erster Lauf mit neuer Spalte nicht abgebrochen")


def test_korrekturen_leer():
    db, ziel = neu("ohne_korrektur")
    aendern(db, "DELETE FROM korrekturen")
    assert lade_erp(db, ziel)["erp_korrekturen"] == 0             # erster Lauf: Tabelle existiert trotzdem
    assert zeilen(ziel, nur_aktive=True) == quelle(db), zeilen(ziel, True)
    erp.build(db, seed=7)
    lade_erp(db, ziel)
    assert zeilen(ziel, nur_aktive=True)["erp_korrekturen"] == 2
    aendern(db, "DELETE FROM korrekturen")
    lade_erp(db, ziel)
    aktiv = zeilen(ziel, nur_aktive=True)
    assert aktiv == quelle(db) and aktiv["erp_korrekturen"] == 0, aktiv
    assert all(n for t, n in aktiv.items() if t != "erp_korrekturen"), aktiv
    assert zeilen(ziel)["erp_korrekturen"] == 2                   # Verlauf bleibt


def mails(extra: str = "") -> dict:
    def mail(nr: int, von: str, betreff: str, bezug: str = "") -> bytes:
        kopf = f"Message-ID: <{nr}@t.example>\nDate: Mon, {nr:02d} Mar 2026 10:00:00 +0100\n" \
               f"From: {von}\nSubject: {betreff}\n" + (f"In-Reply-To: <{bezug}@t.example>\n" if bezug else "")
        return (kopf + "\nText.\n").encode()

    return to_ocel([mail(2, "rg@lieferant.example", "Rechnung RE-2026-0001" + extra),
                    mail(3, "buchhaltung@firma.example", "Re: Frage zu", bezug="2")],
                   "salz", "firma.example", {"RE-2026-0001": "70001", "RE-2026-0002": "70002"})


def span(i: int, **mehr) -> dict:
    return {"trace_id": "t1", "span_id": f"s{i}", "parent_id": None, "name": "chat m", "status": "OK",
            "start": "2026-03-02T10:00:00.000+00:00", "end": "2026-03-02T10:00:01.000+00:00",
            "attributes": {"gen_ai.agent.name": "pruefer", "tool.args": "GEHEIM"} | mehr}


def spurordner(name: str, *zeilen_: str) -> Path:
    ordner = ORDNER / name / "traces"
    ordner.mkdir(parents=True, exist_ok=True)
    (ordner / "2026-03-02.jsonl").write_text("\n".join(zeilen_), encoding="utf-8")
    return ordner


def lade_alles(name: str) -> tuple[Path, Path, Path]:
    db, ziel = neu(name)
    lade_erp(db, ziel)
    lade_ocel(mails(), ziel)
    ordner = spurordner(name, json.dumps(span(1)))
    lade_traces([ordner], ziel)
    return db, ziel, ordner


def test_mails():
    ziel = ORDNER / "mails" / "basis.duckdb"
    ocel = mails()
    assert any(o["type"] == "Person" for o in ocel["objects"])
    assert lade_ocel(ocel, ziel) == 2

    def stand():
        return (lies(ziel, "SELECT id, typ, zeit FROM roh.mail_events ORDER BY ALL"),
                lies(ziel, "SELECT e.id, b.objekt, b.qualifier, b.typ FROM roh.mail_events__bezuege b "
                           "JOIN roh.mail_events e ON b._dlt_parent_id = e._dlt_id ORDER BY ALL"))

    erster = stand()
    assert lade_ocel(ocel, ziel) == 2 and stand() == erster, (erster, stand())
    events, bezuege = erster
    assert len(events) == 2 and {b[2] for b in bezuege} == {"betrifft", "Kreditor", "Teil von"}, bezuege
    assert not any(str(b[1]).startswith("P-") for b in bezuege), bezuege
    lade_ocel(mails(" und RE-2026-0002"), ziel)                  # Beziehungen werden ersetzt, nicht ergänzt
    assert len(stand()[0]) == 2 and len(stand()[1]) == len(bezuege) + 4, stand()[1]
    lade_ocel(ocel, ziel)
    assert stand() == erster
    try:
        lade_ocel({"events": [], "objects": []}, ziel)
    except LeereQuelle:
        pass
    else:
        raise AssertionError("leeres OCEL geladen")


def test_traces():
    ziel = ORDNER / "spuren" / "basis.duckdb"
    ordner = spurordner("spuren", json.dumps(span(1, **{"gen_ai.usage.input_tokens": 7, "cost.usd": 0.5})), "",
                        json.dumps(span(2)), '{"kein": "span"}', "[1]", json.dumps(span(3))[:40],
                        json.dumps(span(5, **{"latency.ms": float("inf")})),
                        json.dumps(span(6, **{"gen_ai.usage.input_tokens": 2**63})))
    assert lade_traces([ordner], ziel) == 2
    assert lies(ziel, "SELECT anzahl FROM meta.defekte_zeilen") == [(5,)]
    assert lies(ziel, "SELECT span_id, agent, tokens_in, cost_usd, tool FROM roh.spans ORDER BY 1") \
        == [("s1", "pruefer", 7, 0.5, None), ("s2", "pruefer", None, None, None)]
    spalten = {z[0] for z in lies(ziel, "DESCRIBE roh.spans")}
    assert not any("args" in s for s in spalten) and "GEHEIM" not in str(lies(ziel, "SELECT * FROM roh.spans"))

    zweiter = spurordner("spuren2", json.dumps(span(2, **{"gen_ai.tool.name": "suche"})), json.dumps(span(4)))
    (ordner / "2026-03-02.jsonl").unlink()
    assert lade_traces([zweiter], ziel) == 2                     # upsert auf span_id, s1 bleibt
    assert lies(ziel, "SELECT span_id, tool FROM roh.spans ORDER BY 1") == [("s1", None), ("s2", "suche"), ("s4", None)]
    for leer in ([ordner], [ORDNER / "gibtsnicht"], [zweiter, ORDNER / "gibtsnicht"]):
        try:
            lade_traces(leer, ziel)
        except LeereQuelle:
            pass
        else:
            raise AssertionError(f"kein LeereQuelle: {leer}")


def quarantaene(ziel: Path) -> set[tuple]:
    return set(lies(ziel, "SELECT tabelle, schluessel, regel FROM geprueft.quarantaene"))


def test_regeln():
    db, ziel, _ = lade_alles("regeln")
    assert pruefe(ziel) == dict.fromkeys(["betrag", "kreditor", "datum_zukunft", "nummer", "summe"], 0)
    aendern(db, "UPDATE rechnungen SET nr = NULL WHERE nr > 'RE-2026-0113'")     # jede ohne Nummer zählt einzeln
    lade_erp(db, ziel)
    try:
        pruefe(ziel)
    except QuoteUeberschritten as fehler:
        assert "7 von 120" in str(fehler), fehler
    else:
        raise AssertionError("Rechnungen ohne Nummer zusammengezählt")
    erp.build(db, seed=7)
    r = [f"RE-2026-{i:04d}" for i in range(1, 8)]
    aendern(db, f"""
        UPDATE rechnungen SET betrag = 0 WHERE nr = '{r[0]}';
        UPDATE positionen SET einzelpreis = 0 WHERE rechnung = '{r[0]}';
        UPDATE rechnungen SET kreditor = '99999' WHERE nr = '{r[1]}';
        UPDATE rechnungen SET datum = '2099-01-01' WHERE nr = '{r[2]}';
        UPDATE rechnungen SET nr = 'R-4' WHERE nr = '{r[3]}';
        UPDATE positionen SET rechnung = 'R-4' WHERE rechnung = '{r[3]}';
        UPDATE rechnungen SET betrag = betrag + 0.05 WHERE nr = '{r[4]}';
        UPDATE rechnungen SET betrag = betrag + 0.01 WHERE nr = '{r[5]}';
        UPDATE rechnungen SET betrag = betrag + 50 WHERE nr = 'RE-2026-0042';""")   # Korrektur liegt vor
    lade_erp(db, ziel)
    anzahl = pruefe(ziel)
    assert anzahl == dict.fromkeys(anzahl, 1), anzahl
    schlecht = [r[0], r[1], r[2], "R-4", r[4]]
    assert quarantaene(ziel) == {("rechnungen", n, regel) for n, regel in
                                 zip(schlecht, ["betrag", "kreditor", "datum_zukunft", "nummer", "summe"])}
    drin = {z[0] for z in lies(ziel, "SELECT nr FROM geprueft.rechnungen")}
    assert len(drin) == 115 and not drin & set(schlecht) and {r[5], "RE-2026-0042"} <= drin

    aendern(db, f"""
        UPDATE rechnungen SET kreditor = '70001' WHERE nr = '{r[1]}';  -- in der Quelle korrigiert
        UPDATE rechnungen SET datum = 'gestern' WHERE nr = 'RE-2026-0010';
        UPDATE positionen SET menge = 0 WHERE rechnung = 'RE-2026-0011';
        UPDATE positionen SET menge = 1, einzelpreis = 100.21
         WHERE rowid = (SELECT MIN(rowid) FROM positionen WHERE rechnung = 'RE-2026-0011');
        UPDATE rechnungen SET betrag = 119.27 WHERE nr = 'RE-2026-0011';""")     # 0,0201 daneben
    lade_erp(db, ziel)
    anzahl = pruefe(ziel)
    assert (anzahl["kreditor"], anzahl["datum_zukunft"], anzahl["summe"]) == (0, 2, 2), anzahl
    assert r[1] not in {q[1] for q in quarantaene(ziel)}
    assert lies(ziel, f"SELECT COUNT(*) FROM geprueft.rechnungen WHERE nr = '{r[1]}'") == [(1,)]

    for t in ["kreditoren", "rechnungen", "positionen", "korrekturen", "buchungen", "events",
              "mail_events", "mail_bezuege", "spans"]:
        assert lies(ziel, f"SELECT COUNT(*) FROM geprueft.{t}")[0][0], t
    spalten = {z[0] for z in lies(ziel, "SELECT column_name FROM duckdb_columns() WHERE schema_name = 'geprueft'")}
    assert not spalten & {"resource", "angelegt_von"}, spalten

    # über 5 %: Abbruch, alter Stand bleibt
    def stand():
        return lies(ziel, "SELECT * FROM geprueft.rechnungen ORDER BY ALL"), quarantaene(ziel)

    vorher = stand()
    aendern(db, "UPDATE rechnungen SET kreditor = '99999' WHERE nr > 'RE-2026-0100'")
    lade_erp(db, ziel)
    try:
        pruefe(ziel)
    except QuoteUeberschritten as fehler:
        assert "kreditor" in str(fehler), fehler
    else:
        raise AssertionError("Quote nicht geprüft")
    assert stand() == vorher
    cli = subprocess.run([sys.executable, str(HIER / "pruefen.py"), str(ziel)], capture_output=True, text=True,
                         encoding="utf-8")
    assert cli.returncode == 1 and "kreditor" in cli.stderr and "Traceback" not in cli.stderr, cli.stderr


def test_halber_lauf():
    db, ziel, _ = lade_alles("halb")
    pruefe(ziel)

    def stand():
        return [lies(ziel, f"SELECT * FROM geprueft.{t} ORDER BY ALL") for t in ("kreditoren", "rechnungen")]

    vorher = stand()
    with duckdb.connect(str(ziel)) as con:                       # erzwingt einen Fehler in der Destination
        con.execute("CREATE UNIQUE INDEX zwang ON roh.erp_kreditoren (nr)")
    aendern(db, "UPDATE kreditoren SET name = 'Neu GmbH' WHERE nr = '70001'; "
                "UPDATE rechnungen SET status = 'neu' WHERE nr = 'RE-2026-0001'")
    try:
        lade_erp(db, ziel)
    except Exception as fehler:
        assert "zwang" in str(fehler) or "onstraint" in str(fehler), fehler
    else:
        raise AssertionError("Ladeschritt nicht gescheitert")
    lade_ocel(mails(), ziel)                                     # andere Quelle gelingt, Markierung bleibt
    try:
        pruefe(ziel)
    except Unvollstaendig as fehler:
        assert "erp" in str(fehler), fehler
    else:
        raise AssertionError("aus halb geladenem roh gebaut")
    assert stand() == vorher
    with duckdb.connect(str(ziel)) as con:
        con.execute("DROP INDEX roh.zwang")
    lade_erp(db, ziel)
    pruefe(ziel)
    assert lies(ziel, "SELECT name FROM geprueft.kreditoren WHERE nr = '70001'") == [("Neu GmbH",)]


def test_pipeline_ordner_waechst_nicht():
    db, ziel, ordner = lade_alles("platz")

    def lauf() -> tuple[int, int]:
        lade_erp(db, ziel)
        lade_ocel(mails(), ziel)
        lade_traces([ordner], ziel)
        dateien = [p for p in ziel.with_name(f"{ziel.name}.pipeline").rglob("*") if p.is_file()]
        return len(dateien), sum(p.stat().st_size for p in dateien)

    zwei, drei = lauf(), lauf()                                  # mit lade_alles: Lauf 2 und 3
    print(f"Pipeline-Ordner nach Lauf 2 und 3 (Dateien, Bytes): {zwei} {drei}")
    assert drei[0] == zwei[0] and drei[1] <= zwei[1] * 1.02, (zwei, drei)     # Zeitstempel im Zustand schwanken
    aendern(db, "UPDATE rechnungen SET betrag = 1.5 WHERE nr = 'RE-2026-0001'")    # Verlauf und Vertrag danach
    lade_erp(db, ziel)
    assert lies(ziel, "SELECT COUNT(*) FROM roh.erp_rechnungen WHERE nr = 'RE-2026-0001'") == [(2,)]
    aendern(db, "ALTER TABLE rechnungen ADD COLUMN waehrung TEXT")
    bricht_ab(db, ziel, "waehrung")


PRODUKTE = {"rechnung_verlauf": {"erp", "mail"}, "agent_tag": {"trace"}, "eval_kandidaten": {"trace"}}


def produkte(ziel: Path) -> dict[str, list[tuple]]:
    """Inhalt von geprueft und produkt ohne lauf_id (laeufe ist das Protokoll, kein Produkt)."""
    tabellen = lies(ziel, "SELECT schema_name, table_name FROM duckdb_tables() WHERE schema_name IN ('geprueft', "
                          "'produkt') AND table_name <> 'laeufe' ORDER BY ALL")
    return {f"{sch}.{t}": lies(ziel, f"SELECT COLUMNS(lambda c: c <> 'lauf_id') FROM {sch}.{t} ORDER BY ALL")
            for sch, t in tabellen}


def kommando(*args: str) -> subprocess.CompletedProcess:
    return subprocess.run([sys.executable, str(HIER / "lauf.py"), *args], capture_output=True, text=True,
                          encoding="utf-8", errors="replace")


def test_produkte():
    db, ziel = neu("produkte")

    def s(i: int, trace: str, ms: int, status: str = "OK", **mehr) -> str:
        return json.dumps(span(i, **mehr) | {"trace_id": trace, "status": status,
                                              "end": f"2026-03-02T10:00:{ms // 1000:02d}.{ms % 1000:03d}+00:00"})

    ordner = spurordner(
        "produkte",
        s(1, "t1", 1000, **{"cost.usd": 0.25, "run.kind": "betrieb", "case.id": "RE-2026-0001"}),
        s(2, "t1", 3000, "ERROR", **{"cost.usd": 0.5, "error.type": "Timeout", "gen_ai.tool.name": "suche"}),
        s(3, "t2", 1000, **{"cost.usd": 0.125, "run.kind": "betrieb"}),
        s(4, "t3", 2000, **{"gen_ai.agent.name": "ohnekosten"}))
    ocel = mails()
    aendern(db, "UPDATE rechnungen SET kreditor = '99999' WHERE nr = 'RE-2026-0002'")
    erg = lauf(db, ocel, [ordner], ziel)
    assert erg["status"] == "ok" and erg["defekte_zeilen"] == 0 and erg["verstoesse"]["kreditor"] == 1, erg
    assert lies(ziel, "SELECT COUNT(*) FROM geprueft.events WHERE case_id = 'RE-2026-0002'")[0][0]     # Events da,
    assert lies(ziel, "SELECT COUNT(*) FROM produkt.rechnung_verlauf WHERE rechnung = 'RE-2026-0002'") == [(0,)]
    assert erg["zeilen"]["erp_rechnungen"] == 120 and erg["zeilen"]["spans"] == 4, erg

    verlauf = lies(ziel, "SELECT zeit, aktivitaet, quelle FROM produkt.rechnung_verlauf WHERE rechnung = 'RE-2026-0001'")
    with closing(sqlite3.connect(db)) as con:
        erp_events = con.execute("SELECT activity, ts FROM events WHERE case_id = 'RE-2026-0001'").fetchall()
    soll = sorted([(datetime.fromisoformat(ts).replace(tzinfo=UTC), a, "erp") for a, ts in erp_events]
                  + [(datetime.fromisoformat(e["time"]), e["type"], "mail") for e in ocel["events"]])
    assert erp_events and sorted(verlauf) == soll, (verlauf, soll)
    zeiten = lies(ziel, "SELECT zeit FROM produkt.rechnung_verlauf WHERE rechnung = 'RE-2026-0001'")
    assert zeiten == sorted(zeiten), zeiten                          # ohne ORDER BY: in Zeitfolge abgelegt

    tage = lies(ziel, "SELECT agent, CAST(tag AS VARCHAR), run_kind, laeufe, kosten_usd, fehler, p95_ms "
                      "FROM produkt.agent_tag ORDER BY ALL")
    assert tage == [("ohnekosten", "2026-03-02", "unbekannt", 1, None, 0, 2000),
                    ("pruefer", "2026-03-02", "betrieb", 2, 0.875, 1, 2900)], tage      # p95 aus 1000 und 3000
    assert lies(ziel, "SELECT SUM(kosten_usd) FROM produkt.agent_tag") == lies(ziel, "SELECT SUM(cost_usd) FROM roh.spans")
    kandidaten = lies(ziel, "SELECT trace_id, agent, run_kind, case_id, fehler_spans, fehler_typen, tools "
                            "FROM produkt.eval_kandidaten")
    assert kandidaten == [("t1", "pruefer", "betrieb", "RE-2026-0001", 1, ["Timeout"], ["suche"])], kandidaten

    for tabelle, quellen in PRODUKTE.items():
        werte = lies(ziel, f"SELECT DISTINCT quelle, lauf_id FROM produkt.{tabelle}")
        assert {w[0] for w in werte} == quellen and {w[1] for w in werte} == {erg["lauf_id"]}, (tabelle, werte)
        inhalt = str(lies(ziel, f"SELECT * FROM produkt.{tabelle}"))
        assert not re.search(r"\bP-[0-9a-f]{10}|Bearbeiter|GEHEIM", inhalt), tabelle
    [(status, zeilen_, version)] = lies(ziel, "SELECT status, zeilen, code_version FROM produkt.laeufe")
    assert status == "ok" and json.loads(zeilen_) == erg["zeilen"] and re.fullmatch(r"[0-9a-f]{40}", version)

    # Schemata löschen, über die Kommandozeile neu bauen: gleicher Inhalt
    vorher = produkte(ziel)
    with duckdb.connect(str(ziel)) as con:
        con.execute("DROP SCHEMA geprueft CASCADE; DROP SCHEMA produkt CASCADE")
    (datei := db.with_name("ocel.json")).write_text(json.dumps(ocel), encoding="utf-8")
    argumente = ["--erp", str(db), "--ocel", str(datei), "--traces", str(ordner), "--ziel", str(ziel)]
    cli = kommando(*argumente)
    assert cli.returncode == 0, cli.stderr
    assert produkte(ziel) == vorher

    def stand():
        return produkte(ziel), lies(ziel, "SELECT DISTINCT lauf_id FROM produkt.rechnung_verlauf")

    def fehlschlaege():
        return lies(ziel, "SELECT COUNT(*) FROM produkt.laeufe WHERE status = 'fehler' AND ende IS NOT NULL")[0][0]

    # Fehler mitten im Aufbau (geprueft und rechnung_verlauf sind schon neu): alles zurück
    with duckdb.connect(str(ziel)) as con:
        con.execute("DROP TABLE produkt.agent_tag; CREATE VIEW produkt.agent_tag AS SELECT 1 AS x")
    vorher = stand()
    aendern(db, "UPDATE kreditoren SET name = 'Neu GmbH' WHERE nr = '70001'; "
                "DELETE FROM events WHERE case_id = 'RE-2026-0001'")
    try:
        lauf(db, ocel, [ordner], ziel)
    except duckdb.Error as fehler:
        assert "agent_tag" in str(fehler), fehler
    else:
        raise AssertionError("Aufbaufehler verschluckt")
    assert stand() == vorher and fehlschlaege() == 1

    # Fehler beim Laden, über die Kommandozeile: Exit 1 ohne Traceback
    aendern(db, "ALTER TABLE rechnungen ADD COLUMN waehrung TEXT")
    cli = kommando(*argumente)
    assert cli.returncode == 1 and "waehrung" in cli.stderr and "Traceback" not in cli.stderr, cli.stderr
    assert stand() == vorher and fehlschlaege() == 2

    # unlesbare OCEL-Datei: auch das steht im Protokoll
    datei.write_text("{kaputt", encoding="utf-8")
    cli = kommando(*argumente)
    assert cli.returncode == 1 and "JSONDecodeError" in cli.stderr and "Traceback" not in cli.stderr, cli.stderr
    assert stand() == vorher and fehlschlaege() == 3

    cli = kommando("--frische", "--ziel", str(ziel))
    assert cli.returncode == 0, cli.stderr
    with duckdb.connect(str(ziel)):                              # ein Lauf hält die Datei
        cli = kommando("--frische", "--ziel", str(ziel))
    assert cli.returncode == 1 and "gesperrt" in cli.stderr, cli.stderr
    with duckdb.connect(str(ziel)) as con:                       # Fehlläufe danach zählen nicht als frisch
        con.execute("UPDATE produkt.laeufe SET ende = ende - INTERVAL 25 HOUR WHERE status = 'ok'")
    assert kommando("--frische", "--ziel", str(ziel)).returncode == 1
    assert kommando("--frische", "--ziel", str(ziel.with_name("fehlt.duckdb"))).returncode == 1
    assert not ziel.with_name("fehlt.duckdb").exists()

    with duckdb.connect(str(ziel)) as con:                       # Protokoll nicht schreibbar: die Ursache bleibt
        con.execute("DROP TABLE produkt.laeufe; CREATE VIEW produkt.laeufe AS SELECT 1 AS x")
    try:
        lauf(db, ocel, [ordner], ziel)
    except ValueError as fehler:
        assert "waehrung" in str(fehler), fehler
    else:
        raise AssertionError("kein Abbruch")


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8")
    assert os.environ["RUNTIME__DLTHUB_TELEMETRY"] == "false"
    for name in sys.argv[1:]:
        globals()[name]()
        print(f"ok  {name}", flush=True)
    assert anon_tracker._ANON_TRACKER_ENDPOINT is None, "Telemetrie ist an"
    TMP.cleanup()
