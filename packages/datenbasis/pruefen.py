"""Prüfregeln: baut `geprueft` aus `roh`, fehlerhafte Rechnungen landen in `geprueft.quarantaene`.

    uv run python pruefen.py <ziel.duckdb>      # Exit 1: Ladung offen oder mehr als 5 % in Quarantäne

Setzt voraus, dass ERP, Mails und Traces geladen wurden. Bei Abbruch bleibt der alte Stand.
"""
import sys
from pathlib import Path

import duckdb

SQL = Path(__file__).resolve().parent / "sql"
REGELN = ("betrag", "kreditor", "datum_zukunft", "nummer", "summe")
GRENZE = 0.05           # Anteil der Rechnungen in Quarantäne


class Unvollstaendig(RuntimeError):
    """Eine Ladung ist nicht zu Ende gelaufen: aus halb geladenem `roh` wird nichts gebaut."""


class QuoteUeberschritten(RuntimeError):
    """Zu viele Rechnungen in Quarantäne."""


def baue_geprueft(con: duckdb.DuckDBPyConnection) -> dict[str, int]:
    """Läuft in der Transaktion des Aufrufers. Gibt je Regel die Zahl der Verstöße zurück."""
    offen = [q for (q,) in con.execute("SELECT quelle FROM meta.offen ORDER BY 1").fetchall()]
    if offen:
        raise Unvollstaendig(f"Ladung nicht abgeschlossen: {', '.join(offen)}. Erst neu laden.")
    con.execute("SET TimeZone = 'UTC'")     # Datumsregeln und Produkte rechnen in UTC
    con.execute((SQL / "10_geprueft.sql").read_text(encoding="utf-8"))
    anzahl = dict.fromkeys(REGELN, 0) | dict(con.execute(
        "SELECT regel, COUNT(*) FROM geprueft.quarantaene GROUP BY regel").fetchall())
    schlecht, alle = con.execute(       # Differenz, damit jede Rechnung ohne Nummer einzeln zählt
        "SELECT a - (SELECT COUNT(*) FROM geprueft.rechnungen), a "
        "FROM (SELECT COUNT(*) AS a FROM roh.erp_rechnungen WHERE _dlt_valid_to IS NULL)").fetchone()
    if schlecht > GRENZE * alle:
        raise QuoteUeberschritten(f"{schlecht} von {alle} Rechnungen in Quarantäne (über {GRENZE:.0%}): {anzahl}")
    return anzahl


def pruefe(ziel: Path) -> dict[str, int]:
    ziel = Path(ziel)
    if not ziel.is_file():
        raise Unvollstaendig(f"Keine Datenbank: {ziel}")
    with duckdb.connect(str(ziel)) as con:
        con.begin()
        try:
            anzahl = baue_geprueft(con)
        except Exception:
            con.rollback()
            raise
        con.commit()
    return anzahl


if __name__ == "__main__":
    if len(sys.argv) != 2:
        sys.exit("python pruefen.py <ziel.duckdb>")
    try:
        print(pruefe(Path(sys.argv[1])))
    except (RuntimeError, duckdb.Error) as fehler:
        sys.exit(str(fehler))
