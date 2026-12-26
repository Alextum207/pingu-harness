# Plan F: Data Engineering

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Daten aus ERP, Mails und Agenten-Traces landen in einer lokalen Datenbasis, die wiederholbar lädt, Fehler aussortiert, Verlauf behält und zeigt, woher jeder Wert stammt.

**Architecture:** Drei Schichten in einer DuckDB-Datei: `roh` (wie geliefert, mit Verlauf), `geprueft` (typisiert, Fehlerhaftes in Quarantäne), `produkt` (fertige Tabellen für Agenten und Auswertung). dlt übernimmt inkrementelles Laden, Schemavertrag und Historie; die Schichten danach sind SQL-Dateien. Alles ab `geprueft` lässt sich jederzeit neu erzeugen.

**Tech Stack:** Python 3.13, dlt 1.34 (Apache-2.0), DuckDB 2.0 (MIT), SQL

**Spec:** `docs/superpowers/specs/2026-12-25-ai-engineering-harness-design.md`

## Global Constraints
- Nur erfundene Daten. Personen nur als Pseudonym; keine Tabelle liefert Zahlen pro Person.
- Mailtexte werden nicht gespeichert, nur das pseudonymisierte Ergebnis von `to_ocel`.
- dlt-Telemetrie aus: `RUNTIME__DLTHUB_TELEMETRY=false`, im Code gesetzt.
- Datenbankdatei unter `~/.agent-harness/datenbasis.duckdb`, nicht in OneDrive; Pfad als Parameter.
- Ein Schreiber. Leser öffnen `read_only=True`.
- Vor dem Code die Doku von dlt (`/dlt-hub/dlt`) und DuckDB über context7 lesen.
- Installation der Pakete erst nach Zustimmung des Nutzers.
- Branch `feat/datenbasis`; Commit-Nachrichten enden mit `Co-Authored-By: Claude Opus 5.6 <noreply@anthropic.com>`.

## Review Focus
1. Quelle ist leer oder nicht erreichbar: Der letzte gute Stand bleibt, der Lauf meldet einen Fehler.
2. Derselbe Lauf zweimal: keine doppelten Zeilen, keine neue Historie.
3. Mail kommt verspätet an: vorhandene IDs ändern sich nicht.
4. Rechnungsbetrag wird im ERP nachträglich geändert: alter und neuer Wert sind mit Zeitraum abrufbar.
5. Quelle liefert eine neue Spalte oder Text statt Zahl: Laden stoppt mit Namen der Spalte, statt still etwas zu ändern.

---

### Task 1: Zwei gefundene Datenfehler beheben

**Befund (2026-12-26, mit erfundenen Daten nachgestellt):**
- `company-brain/ingest.py`: Fehlt der Quellordner, löscht der Lauf alle Dokumente der Quelle (3 von 3 weg). Ein nicht verbundenes Netzlaufwerk leert so das Company Brain.
- `packages/mail-connector/mail_ocel.py`: Event-IDs sind durchnummeriert. Eine später eingetroffene, ältere Mail macht aus `mail-2` die `mail-3`; beim Nachladen entstehen falsche Zuordnungen.

**Files:**
- Modify: `company-brain/ingest.py`, `company-brain/test_ingest.py`, `packages/mail-connector/mail_ocel.py`, `packages/mail-connector/test_mail_ocel.py`

**Interfaces:**
- Produces: `ingest(src, name, brain=BRAIN, convert=None, max_loeschanteil: float = 0.5) -> dict`; CLI-Schalter `--loeschen-erlaubt`; Event-ID `mail-<hash>` aus Salz und Message-ID

- [ ] **Step 1: Tests ergänzen**
  - `ingest` mit fehlendem Ordner → `FileNotFoundError`, alle Dokumente noch da
  - vorhandener, aber leerer Ordner → `RuntimeError`, alle Dokumente noch da
  - eine von drei Dateien gelöscht → genau dieses Dokument entfernt
  - zwei von drei gelöscht → `RuntimeError`; mit `max_loeschanteil=1.0` werden beide entfernt
  - Mails A und C, danach A, B, C (B liegt zeitlich dazwischen) → IDs von A und C unverändert
  - Mail ohne Message-ID bekommt bei zwei Läufen dieselbe ID; zwei gleiche Message-IDs ergeben ein Event
- [ ] **Step 2:** Beide Testdateien → FAIL
- [ ] **Step 3: Umsetzen.** Die Löschprüfung läuft vor dem ersten `unlink`. Dokumente werden erst als `.tmp` geschrieben, dann mit `os.replace` ersetzt. Ohne Message-ID geht der Hash über Datum, Absender und Betreff.
- [ ] **Step 4:** `company-brain/test_ingest.py`, `packages/mail-connector/test_mail_ocel.py` und `test-rag-agent/test_search.py` grün (parallel starten)
- [ ] **Step 5: Commit** `fix: Brain überlebt fehlende Quelle, Mail-IDs bleiben stabil`

### Task 2: ERP laden, mit Vertrag und Verlauf

**Files:**
- Create: `packages/datenbasis/{pyproject.toml,uv.lock,laden.py,test_datenbasis.py}`
- Modify: `AGENTS.md` (Struktur)

**Interfaces:**
- Produces: `lade_erp(erp_db: Path, ziel: Path) -> dict[str, int]` (Tabelle → gelieferte Zeilen); Schema `roh` mit `erp_kreditoren, erp_rechnungen, erp_positionen, erp_korrekturen, erp_buchungen, erp_events`; Fehlerklasse `LeereQuelle(RuntimeError)`

- [ ] **Step 1: Test schreiben** mit `erp.build(<temp>, seed=7)` aus dem Finance-Agenten:

| Test | Erwartung |
|---|---|
| erster Lauf | 120 Rechnungen, 8 Kreditoren |
| zweiter Lauf, unverändert | weiterhin 120 Zeilen insgesamt |
| Betrag von `RE-2026-0001` geändert | 2 Versionen, genau eine mit `_dlt_valid_to IS NULL` |
| Rechnung in der Quelle gelöscht | alte Version geschlossen, Verlauf noch da |
| Tabelle `rechnungen` leer | `LeereQuelle`, Bestand unverändert |
| neue Spalte `waehrung` | Abbruch, Meldung enthält `waehrung` |
| Betrag als Text `"abc"` | Abbruch, Meldung enthält `betrag` |

- [ ] **Step 2:** `cd packages/datenbasis && uv run python test_datenbasis.py` → FAIL `ModuleNotFoundError: laden`
- [ ] **Step 3: Umsetzen.** `write_disposition={"disposition": "merge", "strategy": "scd2"}`; `schema_contract={"tables": "evolve", "columns": "freeze", "data_type": "freeze"}`; Spalten mit Typ je Tabelle fest angegeben, damit SQLite-Werte nicht erraten werden. ERP read-only öffnen. Zeilen aller Tabellen zählen, bevor die erste geladen wird.
- [ ] **Step 4:** Tests grün
- [ ] **Step 5: Commit** `datenbasis: ERP mit Schemavertrag und Verlauf laden`

### Task 3: Mails und Traces dazu, Fehlerhaftes in Quarantäne

**Files:**
- Modify: `laden.py`, `test_datenbasis.py`
- Create: `packages/datenbasis/sql/10_geprueft.sql`, `packages/datenbasis/pruefen.py`

**Interfaces:**
- Consumes: `to_ocel` (als Dict übergeben)
- Produces: `lade_ocel(ocel: dict, ziel: Path) -> int`; `lade_traces(ordner: list[Path], ziel: Path) -> int`; `pruefe(ziel: Path) -> dict[str, int]` (Regel → Zahl der Verstöße); Tabelle `geprueft.quarantaene(tabelle, schluessel, regel, geladen_am)`

- [ ] **Step 1: Tests ergänzen**
  - OCEL zweimal laden → gleiche Zeilenzahl
  - Traces mit Leerzeile und halber letzter Zeile laden → gültige Spans da, defekte gezählt; Schlüssel ist `span_id`
  - Regeln, je Verstoß ein Testfall: Betrag nicht größer 0; Kreditor der Rechnung unbekannt; Datum in der Zukunft; Rechnungsnummer nicht im Format `RE-JJJJ-NNNN`; Summe der Positionen × 1,19 weicht über 0,02 € ab und keine Korrektur liegt vor
  - Fehlerhafte Zeilen stehen in `quarantaene` und nicht in `geprueft.rechnungen`; die übrigen bleiben nutzbar
  - Zeile wird in der Quelle korrigiert → beim nächsten Lauf aus der Quarantäne verschwunden
- [ ] **Step 2:** Test → FAIL `ImportError: lade_ocel`
- [ ] **Step 3: Umsetzen.** `geprueft` wird je Lauf in einer Transaktion vollständig neu gebaut. Überschreitet der Anteil in Quarantäne 5 %, endet der Lauf mit Exit 1 und der alte Stand von `geprueft` bleibt.
- [ ] **Step 4:** Tests grün
- [ ] **Step 5: Commit** `datenbasis: Mails und Traces, Prüfregeln mit Quarantäne`

### Task 4: Datenprodukte mit Herkunft

**Files:**
- Create: `packages/datenbasis/sql/20_produkt.sql`, `packages/datenbasis/lauf.py`
- Modify: `test_datenbasis.py`

**Interfaces:**
- Consumes: alles aus Task 2 und 3
- Produces: `lauf(erp_db, ocel, trace_ordner, ziel) -> dict`; Tabelle `produkt.laeufe(lauf_id, start, ende, status, zeilen, code_version)`; Produkte:

| Tabelle | Inhalt | Für wen |
|---|---|---|
| `produkt.rechnung_verlauf` | je Rechnung alle Ereignisse aus ERP und Mails in Zeitfolge | Prozessanalyse, Finance-Agent |
| `produkt.agent_tag` | je Agent, Tag und `run.kind`: Läufe, Kosten, Fehler, p95 | Auswertung über lange Zeit |
| `produkt.eval_kandidaten` | Läufe mit Fehlern, ohne Inhalte | Lernschleife (Plan D) |

- [ ] **Step 1: Tests ergänzen**
  - Rechnung mit Mail zeigt ERP- und Mail-Ereignisse in richtiger Reihenfolge
  - Summe `agent_tag.kosten_usd` gleich Summe `cost.usd` der Traces; fehlende Kosten bleiben `NULL`
  - jede Produktzeile trägt `lauf_id` und Quelle (`erp`, `mail`, `trace`)
  - Schemata `geprueft` und `produkt` löschen, `lauf` erneut → inhaltlich gleiche Tabellen (ohne `lauf_id`)
  - Fehler mitten im Aufbau → vorheriger Stand bleibt lesbar, `laeufe.status = 'fehler'`
  - letzter erfolgreicher Lauf älter als 24 Stunden → `lauf.py --frische` endet mit Exit 1
  - keine Produktspalte enthält ein Personen-Pseudonym
- [ ] **Step 2:** Test → FAIL `ModuleNotFoundError: lauf`
- [ ] **Step 3: Umsetzen.** `code_version` ist der Git-Commit. SQL-Dateien laufen in Namensreihenfolge. `# ponytail: ein Skript statt Orchestrierer; Dagster, sobald mehr als fünf Schritte voneinander abhängen oder Teile einzeln nachgeladen werden`
- [ ] **Step 4:** Tests grün; echter Lauf auf dem Test-ERP und den vorhandenen Traces, Zeilenzahlen und Dauer in den PR
- [ ] **Step 5: Commit** `datenbasis: Datenprodukte mit Herkunft und Frischeprüfung`

### Task 5: In den Skill

**Files:**
- Create: `setup-entwurf/build-agent/references/data-engineering.md` (höchstens 80 Zeilen)
- Modify: `SKILL.md` (Checklistenpunkt 4), `references/sources.md`, `learnings/inbox.md`, `README.md`, `AGENTS.md`

- [ ] **Step 1: Referenz schreiben:**
  1. Fragen vor dem Bauen: Wem gehören die Daten, wie oft ändern sie sich, was heißt gelöscht, wie alt dürfen sie sein?
  2. Drei Schichten, roh nie von Hand ändern, der Rest ist neu erzeugbar.
  3. Stabile Schlüssel aus dem Inhalt, nie aus der Reihenfolge.
  4. Leere Quelle ist ein Fehler, keine Löschung.
  5. Schemavertrag am Eingang, Quarantäne statt Abbruch bei Einzelfehlern.
  6. Verlauf bei Beträgen und Stammdaten.
  7. Unstrukturiert: Docling für Dokumente, Herkunft am Abschnitt, neu einbetten nur bei geändertem Hash.
  8. Datensätze fürs Training: Lizenz, Dubletten, Teilung nach Gruppe (Verweis auf `model-choice.md`, falls vorhanden).
  9. Werkzeugleiter: DuckDB und SQL → dlt bei echten Quellen → dbt ab rund zehn abhängigen SQL-Modellen → Dagster bei vielen abhängigen Läufen → Postgres bei mehreren Schreibern.
- [ ] **Step 2:** Inbox-Einträge mit Beleg aus Task 1
- [ ] **Step 3: Commit** `skill: Referenz Data Engineering`

## Bewusst nicht dabei
Kafka und Streaming (keine Echtzeitanforderung), Spark (Datenmenge passt in den Arbeitsspeicher), Airflow und Dagster (ein Ablauf), Great Expectations und Soda (fünf SQL-Regeln genügen), Vektordatenbank (die vorhandene Suche besteht ihre Tests), Live-Postfach (Issue #14; die stabilen IDs aus Task 1 sind die Voraussetzung dafür).
