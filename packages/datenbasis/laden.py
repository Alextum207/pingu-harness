"""Synthetisches ERP, Mails (OCEL) und Agenten-Traces → DuckDB, Schema `roh`, über dlt.

    lade_erp(Path("erp.db"), Path("basis.duckdb"))        # Schemavertrag und Verlauf (SCD2)
    lade_ocel(to_ocel(...), Path("basis.duckdb"))         # Mails, ohne Personen
    lade_traces([Path("traces")], Path("basis.duckdb"))   # nur feste Spalten, keine Inhalte

Solange eine Ladung offen ist, steht die Quelle in `meta.offen` (pruefen.py baut dann nichts).
Ein Schreiber (wird nicht erzwungen: nie zwei Läufe gleichzeitig); Leser öffnen die Datei mit `duckdb.connect(..., read_only=True)`.
"""
import os
import shutil
import sqlite3
from contextlib import closing
from datetime import datetime
from pathlib import Path

os.environ["RUNTIME__DLTHUB_TELEMETRY"] = "false"     # vor dem dlt-Import: keine Telemetrie

import dlt  # noqa: E402
import duckdb  # noqa: E402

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
# Spalte in roh.spans → (Typ, Attribut im Span). Alles andere (tool.args, Antworten) wird nicht geladen.
SPAN_FELDER = {s: ("text", None) for s in ("trace_id", "span_id", "parent_id", "name", "status")} | {
    "start": ("timestamp", None), "end": ("timestamp", None),
    "operation": ("text", "gen_ai.operation.name"), "agent": ("text", "gen_ai.agent.name"),
    "case_id": ("text", "case.id"), "run_kind": ("text", "run.kind"), "tool": ("text", "gen_ai.tool.name"),
    "tool_status": ("text", "tool.status"), "error_type": ("text", "error.type"),
    "model": ("text", "gen_ai.request.model"), "tokens_in": ("bigint", "gen_ai.usage.input_tokens"),
    "tokens_out": ("bigint", "gen_ai.usage.output_tokens"), "cost_usd": ("double", "cost.usd"),
    "latency_ms": ("bigint", "latency.ms"),
}
TYPEN = {"text": str, "timestamp": datetime.fromisoformat, "bigint": int, "double": float}


class LeereQuelle(RuntimeError):
    """Quelle nicht lesbar oder leer. Der Bestand bleibt unverändert."""


def _lies_erp(erp_db: Path) -> dict[str, list[dict]]:
    """Alle Tabellen aus einem Lesestand. Erst zählen und Spalten prüfen, dann lesen."""
    # ponytail: ganzes ERP im Speicher; in Blöcken lesen, wenn die Quelle nicht mehr hineinpasst
    try:
        with closing(sqlite3.connect(f"{erp_db.resolve().as_uri()}?mode=ro", uri=True)) as con:
            con.row_factory = sqlite3.Row
            con.execute("BEGIN")
            leer = [t for t in SPALTEN if t != "korrekturen"       # Korrekturen darf es auch keine geben
                    and not con.execute(f"SELECT COUNT(*) FROM {t}").fetchone()[0]]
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


def _meta(ziel: Path, sql: str, werte: list) -> None:
    with duckdb.connect(str(ziel)) as con:
        con.execute("CREATE SCHEMA IF NOT EXISTS meta; "
                    "CREATE TABLE IF NOT EXISTS meta.offen (quelle TEXT PRIMARY KEY); "
                    "CREATE TABLE IF NOT EXISTS meta.defekte_zeilen (geladen_am TIMESTAMPTZ, anzahl BIGINT)")
        con.execute(sql, werte)


def _lade(ziel: Path, quelle: str, ressourcen: list) -> None:
    """Eine Pipeline je Quelle. Die Markierung verschwindet nur, wenn alle Ladeschritte gelungen sind."""
    ziel = Path(ziel).resolve()
    ziel.parent.mkdir(parents=True, exist_ok=True)
    _meta(ziel, "INSERT OR IGNORE INTO meta.offen VALUES (?)", [quelle])
    pipeline = dlt.pipeline(
        pipeline_name=quelle,
        pipelines_dir=str(ziel.with_name(f"{ziel.name}.pipeline")),     # Zustand neben der Datenbank, nicht ~/.dlt
        destination=dlt.destinations.duckdb(str(ziel)),
        dataset_name="roh",
    )
    pipeline.abort_packages()       # Reste eines abgebrochenen Laufs; die Quelle wird neu gelesen
    pipeline.run(ressourcen)
    # abgeschlossene Pakete löschen, sonst wächst der Ordner mit jedem Lauf
    shutil.rmtree(Path(pipeline.working_dir) / "load" / "loaded", ignore_errors=True)
    _meta(ziel, "DELETE FROM meta.offen WHERE quelle = ?", [quelle])


def lade_erp(erp_db: Path, ziel: Path) -> dict[str, int]:
    """Lädt den vollen ERP-Stand nach `ziel` und gibt je Tabelle die gelieferten Zeilen zurück."""
    daten = _lies_erp(Path(erp_db))
    ressourcen = [
        dlt.resource(
            daten[t] or iter([dlt.mark.materialize_table_schema()]),    # leer: alte Versionen schließen
            name=f"erp_{t}",
            columns={s: {"data_type": typ} for s, typ in (spalten | {NUMMER: "bigint"}).items()},
            write_disposition={"disposition": "merge", "strategy": "scd2"},
            schema_contract={"tables": "evolve", "columns": "freeze", "data_type": "freeze"},
        )
        for t, spalten in SPALTEN.items()
    ]
    _lade(ziel, "erp", ressourcen)  # ein Lauf für alle: Vertragsbruch beim Normalisieren → nichts wird geladen
    return {f"erp_{t}": len(zeilen) for t, zeilen in daten.items()}


def lade_ocel(ocel: dict, ziel: Path) -> int:
    """Mail-Events (Merge auf die Event-ID, Beziehungen werden ersetzt). Personen und Absender bleiben draußen."""
    if not ocel.get("events"):
        raise LeereQuelle("OCEL ohne Events. Nichts geladen.")
    typ = {o["id"]: o["type"] for o in ocel["objects"]}
    events = [{"id": e["id"], "typ": e["type"], "zeit": datetime.fromisoformat(e["time"]),
               "bezuege": [{"objekt": b["objectId"], "qualifier": b["qualifier"], "typ": typ.get(b["objectId"])}
                           for b in e["relationships"]
                           if b["qualifier"] != "Absender" and typ.get(b["objectId"]) != "Person"]}
              for e in ocel["events"]]
    _lade(ziel, "mail", [dlt.resource(
        events, name="mail_events", primary_key="id", write_disposition="merge",
        columns={"id": {"data_type": "text"}, "typ": {"data_type": "text"}, "zeit": {"data_type": "timestamp"}})])
    return len(events)


def _span(roh) -> dict | None:
    """Feste Spalten eines Spans; None, wenn die Zeile zwar JSON, aber kein Span ist."""
    try:
        attribute = roh.get("attributes") or {}
        zeile = {}
        for spalte, (art, attribut) in SPAN_FELDER.items():
            wert = attribute.get(attribut) if attribut else roh.get(spalte)
            zeile[spalte] = None if wert is None else TYPEN[art](wert)
            if art == "bigint" and wert is not None and abs(zeile[spalte]) >= 2**63:     # passt in keine Spalte
                return None
    except (AttributeError, TypeError, ValueError, OverflowError):
        return None
    pflicht = ("trace_id", "span_id", "name", "start", "end", "status")
    return zeile if all(zeile[s] is not None for s in pflicht) else None


def lade_traces(ordner: list[Path], ziel: Path) -> int:
    """Spans aus allen Ordnern, Upsert auf span_id (alte Spans bleiben). Gibt die Zahl geladener Spans zurück."""
    from agent_guardrails.tracing import lies_spans     # erst hier: zieht LangChain mit (Sekunden)

    spans, defekt = {}, 0
    for o in map(Path, ordner):
        if not o.is_dir():
            raise LeereQuelle(f"Kein Trace-Ordner: {o}. Nichts geladen.")
        gelesen, kaputt = lies_spans(o)
        defekt += kaputt
        for roh in gelesen:
            if zeile := _span(roh):
                spans[zeile["span_id"]] = zeile
            else:
                defekt += 1
    if not spans:
        raise LeereQuelle(f"Kein Span in {', '.join(map(str, ordner))} ({defekt} defekte Zeilen). Nichts geladen.")
    _lade(ziel, "trace", [dlt.resource(
        list(spans.values()), name="spans", primary_key="span_id", write_disposition="merge",
        columns={s: {"data_type": art} for s, (art, _) in SPAN_FELDER.items()})])
    _meta(Path(ziel), "INSERT INTO meta.defekte_zeilen VALUES (now(), ?)", [defekt])
    return len(spans)
