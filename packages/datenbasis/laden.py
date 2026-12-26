"""Synthetisches ERP (SQLite) → DuckDB, Schema `roh`: Schemavertrag und Verlauf (SCD2) über dlt.

    lade_erp(Path("erp.db"), Path("basis.duckdb"))

Ein Schreiber; Leser öffnen die Datei mit `duckdb.connect(..., read_only=True)`.
"""
import os
import sqlite3
from contextlib import closing
from pathlib import Path

os.environ["RUNTIME__DLTHUB_TELEMETRY"] = "false"     # vor dem dlt-Import: keine Telemetrie

import dlt  # noqa: E402

# Spalten und Typen der Quelle. Jede Abweichung (neu oder fehlend) bricht den Lauf ab.
SPALTEN = {
    "kreditoren": {"nr": "text", "name": "text", "iban": "text", "ust_id": "text",
                   "zahlungsziel_tage": "bigint", "standardkonto": "text"},
    "rechnungen": {"nr": "text", "kreditor": "text", "bestellung": "text", "datum": "text", "betrag": "double",
                   "status": "text", "korrigiert": "bigint", "text": "text"},
    "positionen": {"rechnung": "text", "pos": "bigint", "bezeichnung": "text", "menge": "bigint",
                   "einzelpreis": "double", "notiz": "text"},
    "korrekturen": {"rechnung": "text", "datum": "text", "alter_betrag": "double", "neuer_betrag": "double",
                    "grund": "text"},
    "buchungen": {"beleg": "text", "konto": "text", "betrag": "double", "datum": "text", "angelegt_von": "text"},
    "events": {"case_id": "text", "activity": "text", "ts": "text", "resource": "text"},
}
# SCD2 erkennt Zeilen am Hash ihres Inhalts. Die laufende Nummer hält identische Zeilen auseinander.
NUMMER = "vorkommen"


class LeereQuelle(RuntimeError):
    """ERP nicht lesbar oder eine Tabelle leer. Der Bestand bleibt unverändert."""


def _lies_erp(erp_db: Path) -> dict[str, list[dict]]:
    """Alle Tabellen aus einem Lesestand. Erst zählen und Spalten prüfen, dann lesen."""
    # ponytail: ganzes ERP im Speicher; in Blöcken lesen, wenn die Quelle nicht mehr hineinpasst
    try:
        with closing(sqlite3.connect(f"{erp_db.resolve().as_uri()}?mode=ro", uri=True)) as con:
            con.row_factory = sqlite3.Row
            con.execute("BEGIN")
            leer = [t for t in SPALTEN if not con.execute(f"SELECT COUNT(*) FROM {t}").fetchone()[0]]
            if leer:
                raise LeereQuelle(f"Leere Tabellen im ERP {erp_db}: {', '.join(leer)}. Nichts geladen.")
            for t, spalten in SPALTEN.items():
                da = [z["name"] for z in con.execute(f"PRAGMA table_info({t})")]
                neu, fehlt = sorted(set(da) - set(spalten)), sorted(set(spalten) - set(da))
                if neu or fehlt:        # dlt allein übersieht fehlende, leere und beim ersten Lauf neue Spalten
                    raise ValueError(f"Schemavertrag verletzt, Tabelle {t}: neue Spalten {neu}, "
                                     f"fehlende Spalten {fehlt}. Nichts geladen.")
            return {t: [dict(z) for z in con.execute(
                        f"SELECT *, ROW_NUMBER() OVER (PARTITION BY {', '.join(spalten)}) AS {NUMMER} FROM {t}")]
                    for t, spalten in SPALTEN.items()}
    except sqlite3.Error as fehler:
        raise LeereQuelle(f"ERP {erp_db} nicht lesbar: {fehler}. Nichts geladen.") from fehler


def lade_erp(erp_db: Path, ziel: Path) -> dict[str, int]:
    """Lädt den vollen ERP-Stand nach `ziel` und gibt je Tabelle die gelieferten Zeilen zurück."""
    daten = _lies_erp(Path(erp_db))
    ziel = Path(ziel).resolve()
    ziel.parent.mkdir(parents=True, exist_ok=True)
    pipeline = dlt.pipeline(
        pipeline_name="erp",
        pipelines_dir=str(ziel.with_name(f"{ziel.name}.pipeline")),     # Zustand neben der Datenbank, nicht ~/.dlt
        destination=dlt.destinations.duckdb(str(ziel)),
        dataset_name="roh",
    )
    pipeline.abort_packages()       # Reste eines abgebrochenen Laufs; der Vollstand wird neu gelesen
    ressourcen = [
        dlt.resource(
            daten[t],
            name=f"erp_{t}",
            columns={s: {"data_type": typ} for s, typ in (spalten | {NUMMER: "bigint"}).items()},
            write_disposition={"disposition": "merge", "strategy": "scd2"},
            schema_contract={"tables": "evolve", "columns": "freeze", "data_type": "freeze"},
        )
        for t, spalten in SPALTEN.items()
    ]
    pipeline.run(ressourcen)        # ein Lauf für alle: Vertragsbruch beim Normalisieren → nichts wird geladen
    return {f"erp_{t}": len(zeilen) for t, zeilen in daten.items()}
