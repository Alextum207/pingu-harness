-- Schema `geprueft`: je Lauf vollständig neu, innerhalb der Transaktion des Aufrufers (kein BEGIN/COMMIT hier).
-- Nur aktive ERP-Zeilen. Keine Bearbeiter-Spalten (events.resource, buchungen.angelegt_von).
CREATE SCHEMA IF NOT EXISTS geprueft;

CREATE OR REPLACE TABLE geprueft.kreditoren AS
SELECT nr, name, iban, ust_id, zahlungsziel_tage, standardkonto FROM roh.erp_kreditoren WHERE _dlt_valid_to IS NULL;

CREATE OR REPLACE TABLE geprueft.positionen AS
SELECT rechnung, pos, bezeichnung, menge, einzelpreis, notiz FROM roh.erp_positionen WHERE _dlt_valid_to IS NULL;

CREATE OR REPLACE TABLE geprueft.korrekturen AS
SELECT rechnung, datum, alter_betrag, neuer_betrag, grund FROM roh.erp_korrekturen WHERE _dlt_valid_to IS NULL;

CREATE OR REPLACE TABLE geprueft.buchungen AS
SELECT beleg, konto, betrag, datum FROM roh.erp_buchungen WHERE _dlt_valid_to IS NULL;

CREATE OR REPLACE TABLE geprueft.events AS
SELECT case_id, activity, ts FROM roh.erp_events WHERE _dlt_valid_to IS NULL;

CREATE OR REPLACE TABLE geprueft.mail_events AS
SELECT id, typ, zeit FROM roh.mail_events;

CREATE OR REPLACE TABLE geprueft.mail_bezuege AS
SELECT e.id AS event_id, b.objekt, b.qualifier, b.typ
FROM roh.mail_events__bezuege b JOIN roh.mail_events e ON b._dlt_parent_id = e._dlt_id;

CREATE OR REPLACE TABLE geprueft.spans AS
SELECT * EXCLUDE (_dlt_load_id, _dlt_id) FROM roh.spans;

-- Regeln: eine Zeile je Rechnung und Verstoß
CREATE OR REPLACE TABLE geprueft.quarantaene AS
WITH r AS (SELECT * FROM roh.erp_rechnungen WHERE _dlt_valid_to IS NULL),
summen AS (SELECT rechnung, SUM(menge * einzelpreis) AS netto FROM geprueft.positionen GROUP BY rechnung),
verstoesse AS (
    SELECT nr, _dlt_load_id, 'betrag' AS regel FROM r WHERE betrag IS NULL OR betrag <= 0
    UNION ALL
    SELECT nr, _dlt_load_id, 'kreditor' FROM r
    WHERE NOT EXISTS (SELECT 1 FROM geprueft.kreditoren k WHERE k.nr = r.kreditor)
    UNION ALL
    SELECT nr, _dlt_load_id, 'datum_zukunft' FROM r
    WHERE TRY_CAST(datum AS DATE) IS NULL OR TRY_CAST(datum AS DATE) > current_date
    UNION ALL
    SELECT nr, _dlt_load_id, 'nummer' FROM r WHERE NOT coalesce(regexp_full_match(nr, 'RE-\d{4}-\d{4}'), false)
    UNION ALL
    SELECT nr, _dlt_load_id, 'summe' FROM r LEFT JOIN summen s ON s.rechnung = r.nr
    WHERE abs(coalesce(s.netto, 0) * 1.19 - r.betrag) > 0.02 + 1e-9      -- nicht runden: 0,0201 zählt
      AND NOT EXISTS (SELECT 1 FROM geprueft.korrekturen k WHERE k.rechnung = r.nr)
)
SELECT 'rechnungen' AS tabelle, nr AS schluessel, regel,
       to_timestamp(CAST(_dlt_load_id AS DOUBLE)) AS geladen_am          -- Ladezeit dieser Zeilenversion
FROM verstoesse;

CREATE OR REPLACE TABLE geprueft.rechnungen AS
SELECT nr, kreditor, bestellung, datum, betrag, status, korrigiert, text FROM roh.erp_rechnungen r
WHERE _dlt_valid_to IS NULL
  AND NOT EXISTS (SELECT 1 FROM geprueft.quarantaene q WHERE q.schluessel IS NOT DISTINCT FROM r.nr);
