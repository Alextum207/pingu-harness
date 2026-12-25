"""Tests für das Laden des synthetischen ERP. Kein Modell, nur erfundene Daten, alles in temporären Ordnern.

    uv run python test_datenbasis.py
"""
import os
import sqlite3
import sys
import tempfile
from contextlib import closing
from pathlib import Path

TMP = tempfile.TemporaryDirectory(ignore_cleanup_errors=True)
ORDNER = Path(TMP.name)
# dlt schreibt sonst unter ~/.dlt; .anonymous_id landet auch ohne Telemetrie im Benutzerordner
os.environ["DLT_DATA_DIR"] = str(ORDNER / "dlt_daten")
os.environ["HOME"] = os.environ["USERPROFILE"] = str(ORDNER / "heim")
(ORDNER / "heim").mkdir()

from laden import LeereQuelle, lade_erp  # noqa: E402  (laden schaltet die Telemetrie vor dem dlt-Import ab)

import duckdb  # noqa: E402
from dlt.common.runtime import anon_tracker  # noqa: E402

sys.dont_write_bytecode = True
sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "test-finance-agent"))
import erp  # noqa: E402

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
    lade_erp(db, ziel)
    assert zeilen(ziel) == quelle(db), (zeilen(ziel), quelle(db))
    for t in ("events", "positionen", "buchungen"):          # eine der beiden wieder weg: Version wird geschlossen
        aendern(db, f"DELETE FROM {t} WHERE rowid = (SELECT MAX(rowid) FROM {t})")
    lade_erp(db, ziel)
    assert zeilen(ziel, nur_aktive=True) == quelle(db), (zeilen(ziel, True), quelle(db))


def test_leere_oder_fehlende_quelle():
    db, ziel = neu("leer")
    lade_erp(db, ziel)
    for t in TABELLEN:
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


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8")
    assert os.environ["RUNTIME__DLTHUB_TELEMETRY"] == "false"
    for name, test in list(globals().items()):
        if name.startswith("test_"):
            test()
            print(f"ok  {name}")
    assert anon_tracker._ANON_TRACKER_ENDPOINT is None, "Telemetrie ist an"
    TMP.cleanup()
    print("Alle Tests grün.")
