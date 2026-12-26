"""Ein Lauf: ERP, Mails und Traces laden, dann `geprueft` und `produkt` in EINER Transaktion bauen.

    uv run python lauf.py --erp erp.db --ocel mails.jsonocel --traces <ordner> [...] [--ziel basis.duckdb]
    uv run python lauf.py --frische [--ziel basis.duckdb]     # Exit 1: kein erfolgreicher Lauf in 24 Stunden

Jeder Lauf steht in `produkt.laeufe` (ok oder fehler). Bei Fehlern bleiben `geprueft` und `produkt` wie vorher.
Nur ein Schreiber, nicht erzwungen: nie zwei lauf.py gleichzeitig auf dasselbe Ziel. `pruefen.py` allein baut nur
`geprueft` neu, `produkt` bleibt vom letzten Lauf. `case_id` aus den Traces muss eine zufällige Lauf-ID sein, nie
Nutzername oder E-Mail-Adresse (landet ungeprüft in `produkt.eval_kandidaten`).
"""
# ponytail: ein Skript statt Orchestrierer; Dagster, sobald mehr als fünf Schritte voneinander abhängen oder Teile
# einzeln nachgeladen werden
import argparse
import json
import subprocess
import sys
import uuid
from datetime import UTC, datetime
from pathlib import Path

import duckdb

from pruefen import SQL, baue_geprueft

ZIEL = Path.home() / ".agent-harness" / "datenbasis.duckdb"
LAEUFE = ('CREATE SCHEMA IF NOT EXISTS produkt; CREATE TABLE IF NOT EXISTS produkt.laeufe '
          '(lauf_id TEXT, "start" TIMESTAMPTZ, ende TIMESTAMPTZ, status TEXT, zeilen JSON, code_version TEXT)')


def _code_version() -> str:
    try:
        return subprocess.run(["git", "rev-parse", "HEAD"], cwd=SQL.parent, capture_output=True, text=True,
                              check=True).stdout.strip()
    except (OSError, subprocess.CalledProcessError):
        return "unbekannt"


def _protokoll(con: duckdb.DuckDBPyConnection, lauf_id: str, start: datetime, status: str, zeilen: dict) -> None:
    con.execute(LAEUFE)
    con.execute("INSERT INTO produkt.laeufe VALUES (?, ?, ?, ?, ?, ?)",
                [lauf_id, start, datetime.now(UTC), status, json.dumps(zeilen), _code_version()])


def lauf(erp_db: Path, ocel: dict | Path, trace_ordner: list[Path], ziel: Path) -> dict:
    from laden import lade_erp, lade_ocel, lade_traces     # erst hier: dlt kostet Sekunden, --frische braucht es nicht

    ziel = Path(ziel).resolve()
    lauf_id, start, zeilen = uuid.uuid4().hex, datetime.now(UTC), {}
    try:
        if isinstance(ocel, Path):     # Datei erst hier lesen: auch ihr Fehler gehört ins Protokoll
            ocel = json.loads(ocel.read_text(encoding="utf-8"))
        zeilen |= lade_erp(erp_db, ziel)
        zeilen["mail_events"] = lade_ocel(ocel, ziel)
        zeilen["spans"] = lade_traces(trace_ordner, ziel)
        with duckdb.connect(str(ziel)) as con:
            con.begin()     # ohne COMMIT verwirft das Schließen der Verbindung alles
            verstoesse = baue_geprueft(con)
            con.execute("SET VARIABLE lauf_id = ?", [lauf_id])
            for datei in sorted(SQL.glob("[2-9]*.sql")):
                con.execute(datei.read_text(encoding="utf-8"))
            for (tabelle,) in con.execute("SELECT table_name FROM duckdb_tables() WHERE schema_name = 'produkt' "
                                          "AND table_name <> 'laeufe' ORDER BY 1").fetchall():
                zeilen[f"produkt.{tabelle}"] = con.execute(f"SELECT COUNT(*) FROM produkt.{tabelle}").fetchone()[0]
            defekt = con.execute("SELECT anzahl FROM meta.defekte_zeilen ORDER BY geladen_am DESC LIMIT 1").fetchone()[0]
            _protokoll(con, lauf_id, start, "ok", zeilen)
            con.commit()
    except Exception as fehler:
        try:
            ziel.parent.mkdir(parents=True, exist_ok=True)
            with duckdb.connect(str(ziel)) as con:     # neue Verbindung: außerhalb der verworfenen Transaktion
                _protokoll(con, lauf_id, start, "fehler", zeilen)
        except Exception as zweiter:                   # die Ursache bleibt die gemeldete Ausnahme
            fehler.add_note(f"Fehlerprotokoll nicht geschrieben: {zweiter}")
        raise
    return {"lauf_id": lauf_id, "status": "ok", "zeilen": zeilen, "verstoesse": verstoesse, "defekte_zeilen": defekt}


def ist_frisch(ziel: Path) -> bool:
    with duckdb.connect(str(ziel), read_only=True) as con:
        return con.execute("SELECT COUNT(*) > 0 FROM produkt.laeufe "
                           "WHERE status = 'ok' AND ende > now() - INTERVAL 24 HOUR").fetchone()[0]


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--erp", type=Path)
    ap.add_argument("--ocel", type=Path, help="OCEL-2.0-JSON aus dem Mail-Konnektor")
    ap.add_argument("--traces", type=Path, nargs="+")
    ap.add_argument("--ziel", type=Path, default=ZIEL)
    ap.add_argument("--frische", action="store_true", help="nur prüfen, ob der letzte Erfolg jünger als 24 h ist")
    a = ap.parse_args()
    if not a.frische and not (a.erp and a.ocel and a.traces):
        ap.error("--erp, --ocel und --traces sind nötig (oder --frische)")
    try:
        if a.frische:
            if not ist_frisch(a.ziel):
                sys.exit(f"Veraltet: kein erfolgreicher Lauf in den letzten 24 Stunden ({a.ziel})")
            print("Frisch.")
        else:
            print(json.dumps(lauf(a.erp, a.ocel, a.traces, a.ziel), ensure_ascii=False))
    except Exception as fehler:
        # DuckDB-Text bei Sperre (Windows, Linux); die Meldung des Betriebssystems ist lokalisiert
        if a.frische and any(t in str(fehler) for t in ("already open", "set lock")):
            sys.exit(f"Datei gesperrt, vermutlich läuft gerade ein Lauf; Frische nicht prüfbar ({a.ziel})")
        sys.exit(f"{type(fehler).__name__}: {fehler}")


if __name__ == "__main__":
    main()
