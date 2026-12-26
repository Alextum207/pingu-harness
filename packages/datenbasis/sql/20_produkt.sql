-- Schema `produkt`: je Lauf vollständig neu, in derselben Transaktion wie `geprueft` (lauf.py).
-- Jede Zeile trägt `quelle` und `lauf_id` (Variable aus lauf.py). Keine Inhalte, keine Personen.
CREATE SCHEMA IF NOT EXISTS produkt;

-- ERP-Zeiten ohne Zone gelten als UTC (die Sitzung steht auf UTC)
CREATE OR REPLACE TABLE produkt.rechnung_verlauf AS
WITH alle AS (
    SELECT case_id AS rechnung, TRY_CAST(ts AS TIMESTAMPTZ) AS zeit, activity AS aktivitaet, 'erp' AS quelle
    FROM geprueft.events
    UNION ALL
    SELECT b.objekt, e.zeit, e.typ, 'mail'
    FROM geprueft.mail_events e JOIN geprueft.mail_bezuege b ON b.event_id = e.id AND b.qualifier = 'betrifft'
)
SELECT rechnung, zeit, aktivitaet, quelle, getvariable('lauf_id') AS lauf_id
FROM alle WHERE rechnung IN (SELECT nr FROM geprueft.rechnungen)
ORDER BY rechnung, zeit, aktivitaet;

-- Ein Lauf = (trace_id, agent). Nur Zwischenstand für die beiden Produkte darunter.
CREATE OR REPLACE TEMP TABLE agentenlaeufe AS
SELECT trace_id, coalesce(agent, 'unbekannt') AS agent,
       CAST(min(start) AS DATE) AS tag,
       coalesce(min(run_kind), 'unbekannt') AS run_kind,
       min(case_id) AS case_id,
       date_diff('millisecond', min(start), max("end")) AS dauer_ms,
       SUM(cost_usd) AS kosten_usd,                             -- NULL, wenn kein Span Kosten hat
       COUNT(*) FILTER (status = 'ERROR') AS fehler_spans,
       list_sort(coalesce(list(DISTINCT error_type) FILTER (status = 'ERROR' AND error_type IS NOT NULL), [])) AS fehler_typen,
       list_sort(coalesce(list(DISTINCT tool) FILTER (tool IS NOT NULL), [])) AS tools
FROM geprueft.spans
GROUP BY ALL;

CREATE OR REPLACE TABLE produkt.agent_tag AS
SELECT agent, tag, run_kind, COUNT(*) AS laeufe, SUM(kosten_usd) AS kosten_usd,
       COUNT(*) FILTER (fehler_spans > 0) AS fehler, quantile_cont(dauer_ms, 0.95) AS p95_ms,
       'trace' AS quelle, getvariable('lauf_id') AS lauf_id
FROM agentenlaeufe
GROUP BY agent, tag, run_kind
ORDER BY agent, tag, run_kind;

CREATE OR REPLACE TABLE produkt.eval_kandidaten AS
SELECT trace_id, agent, tag, run_kind, case_id, fehler_spans, fehler_typen, tools,
       'trace' AS quelle, getvariable('lauf_id') AS lauf_id
FROM agentenlaeufe WHERE fehler_spans > 0
ORDER BY tag, trace_id, agent;

DROP TABLE agentenlaeufe;
