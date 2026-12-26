# Plan E: Überwachung und Kosten

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Im Browser sieht man, was jeder Agent gerade tut, wie oft er scheitert, wie schnell er ist und was er kostet; bei überschrittenen Grenzen gibt es einen Alarm.

**Architecture:** Die vorhandenen OpenTelemetry-Traces gehen zusätzlich an ein lokales MLflow, das Oberfläche und Diagramme liefert. Die JSONL-Dateien bleiben die Quelle; MLflow ist eine Ansicht und darf ausfallen. Alarme rechnet ein kleiner Wächter aus den JSONL-Dateien, weil MLflow Budget-Alarme nur für sein eigenes Gateway bietet.

**Tech Stack:** Python 3.13, OpenTelemetry SDK, `opentelemetry-exporter-otlp-proto-http`, MLflow 3.19.0 als separates Programm über `uvx`

**Spec:** `docs/superpowers/specs/2026-12-25-ai-engineering-harness-design.md`

## Global Constraints
- MLflow ist ein separates Programm, keine Abhängigkeit unserer Pakete. Version fest `3.19.0`.
- MLflow nur auf `127.0.0.1`, mit `MLFLOW_DISABLE_TELEMETRY=true`. Daten unter `~/.agent-harness/mlflow/`, nicht in OneDrive.
- An MLflow gehen nur die maskierten Metadaten der Traces, keine Nachrichteninhalte.
- Ausfall von MLflow darf keinen Agentenlauf stören oder spürbar bremsen.
- Maßgeblich für Kosten ist `cost.usd` aus unseren Traces. MLflow 3.19 überschreibt gemeldete Kosten mit einer eigenen Schätzung ([offener PR](https://github.com/mlflow/mlflow/pull/29165)).
- Keine Auswertung pro Person.
- Download von MLflow und Zusatzpaketen erst nach Zustimmung des Nutzers.
- Deployment ist nicht Teil dieses Plans.
- Branch `feat/ueberwachung`; Commit-Nachrichten enden mit `Co-Authored-By: Claude Opus 5.6 <noreply@anthropic.com>`.

## Versuch vom 2026-12-26
MLflow 3.19.0 lief unter Windows mit 269 vorhandenen Test-Läufen (1.633 Spans), eingespielt über `/v1/traces`:
- Läufe, Fehler, Tokens, Antwortzeit, Kosten und Tool-Fehlerquote sind im Dashboard sichtbar.
- Die Kostenschätzung lag 4,1 % über unseren `cost.usd` (236 Aufrufe mit beiden Werten). Ohne vollen Modellnamen und Anbieter zeigt MLflow gar keine Kosten, deshalb ist Task 1 Voraussetzung.
- Unter Windows gibt es keine Hintergrund-Jobs. Die automatische Bewertung durch Judges fällt damit aus; Qualität messen weiter unsere Evals.
- Das Dashboard zeigt zuerst nur die letzten sieben Tage.
- `erp_kreditor` erschien mit 40 % Fehlern. Die meisten stammen aus Ausfalltests; das zeigt, warum `run.kind` und `error.type` nötig sind.

Nicht geprüft: Live-Export aus einem laufenden Agenten, das ist Task 2.

## Review Focus
1. MLflow läuft nicht: Der Agent antwortet normal, die JSONL-Datei ist vollständig.
2. Leerzeile oder halbe Zeile im Trace: Auswertung läuft weiter und meldet die Zahl der defekten Zeilen.
3. Eval-Läufe mit absichtlich eingebauten Fehlern: lösen keinen Betriebsalarm aus.
4. Gar kein Lauf, obwohl welche erwartet sind: Alarm statt „alles grün“.
5. Unbekanntes Modell ohne Preis: Kosten gelten als unbekannt, nicht als 0 $.

---

### Task 1: Traces robust lesen und vollständig beschriften

**Befund (2026-12-26):** Eine Leerzeile in `test-finance-agent/traces/2026-12-04.jsonl` (Zeile 28) lässt `export_eventlog` mit `JSONDecodeError` abbrechen. Als Modell steht in 608 von 724 Modell-Spans nur `haiku`; damit findet kein Preisverzeichnis den Preis.

**Files:**
- Modify: `packages/agent-guardrails/agent_guardrails/tracing.py`, `agent_guardrails/claude_cli.py`, `packages/agent-guardrails/test_guardrails.py`, `test-*/evals/run_*.py`

**Interfaces:**
- Produces: `lies_spans(ordner: Path) -> tuple[list[dict], int]` (Spans und Zahl defekter Zeilen; Leerzeilen zählen nicht als defekt); neue Span-Attribute `gen_ai.response.model`, `gen_ai.provider.name`, `gen_ai.usage.cache_read.input_tokens`, `gen_ai.usage.cache_write.input_tokens`, `error.type` (aus `error_type` der Tool-Antwort oder dem Exception-Namen), `run.kind` (`"betrieb"` oder `"eval"`, aus Umgebungsvariable `RUN_KIND`, Vorgabe `betrieb`)

- [ ] **Step 1: Tests ergänzen**

```python
from agent_guardrails.tracing import export_eventlog, lies_spans
with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as d:
    zeile = json.dumps({"trace_id": "t", "span_id": "s", "parent_id": None, "name": "chat x", "start": "2026-12-04T10:00:00+00:00",
                        "end": "2026-12-04T10:00:01+00:00", "status": "OK", "attributes": {"gen_ai.operation.name": "chat"}})
    (Path(d) / "2026-12-04.jsonl").write_text(f"{zeile}\n\n{zeile}\n{{\"halb", encoding="utf-8")
    spans, defekt = lies_spans(Path(d))
    assert (len(spans), defekt) == (2, 1)
    assert export_eventlog(Path(d), Path(d) / "o.csv") == 2
```

Dazu ein Test mit einem Attrappen-Modell, dessen Antwort `response_metadata={"model_name": "claude-haiku-5-5", "cost_usd": 0.001}` trägt: Der Span hat `gen_ai.response.model == "claude-haiku-5-5"` und `gen_ai.provider.name == "anthropic"`. Ein Tool, das `fail("not_found", …)` liefert, ergibt `error.type == "not_found"`.

- [ ] **Step 2:** `cd packages/agent-guardrails && uv run python test_guardrails.py` → FAIL `ImportError: lies_spans`
- [ ] **Step 3: Umsetzen.** `export_eventlog` nutzt `lies_spans` und druckt die Zahl defekter Zeilen. Anbieter aus dem Modellnamen: `claude*` → `anthropic`, sonst Präfix vor `:`; unbekannt → Attribut weglassen. `claude_cli.py` gibt Cache-Tokens als `input_token_details` weiter (`cache_read`, `cache_creation`). Fehlen Kosten und Preis, wird `cost.usd` weggelassen statt 0 gesetzt. Alle Eval-Runner setzen `RUN_KIND=eval`.
- [ ] **Step 4:** Tests grün. `uv run python -m agent_guardrails.tracing ../../test-finance-agent/traces <temp>.csv` läuft durch.
- [ ] **Step 5: Commit** `tracing: Leerzeilen überstehen, Modell und Cache-Tokens vollständig`

### Task 2: MLflow als Oberfläche

**Files:**
- Create: `tools/monitor.py`
- Modify: `agent_guardrails/tracing.py` (`setup_tracing`), `packages/agent-guardrails/pyproject.toml` (Extra `otlp`), `test_guardrails.py`, `test-finance-agent/pyproject.toml`, `README.md`

**Interfaces:**
- Consumes: Attribute aus Task 1
- Produces: `setup_tracing` hängt zusätzlich einen `BatchSpanProcessor(OTLPSpanExporter())` an, wenn `OTEL_EXPORTER_OTLP_TRACES_ENDPOINT` gesetzt ist; `python tools/monitor.py` startet MLflow, legt fehlende Experimente je Agent an und druckt die Umgebungsvariablen

- [ ] **Step 1: Test schreiben:** Mit Endpunkt `http://127.0.0.1:9/v1/traces` (niemand hört zu) dauert ein Lauf mit Attrappen-Modell höchstens 1 s länger als ohne, und die JSONL-Datei enthält alle Spans. Ohne die Variable wird kein OTLP-Paket importiert.
- [ ] **Step 2:** Test → FAIL (kein OTLP-Prozessor)
- [ ] **Step 3: Umsetzen.** Export-Timeout 2 s, auch beim Beenden. Ist das Extra nicht installiert, Warnung statt Absturz.
- [ ] **Step 4: `monitor.py`:** startet `uvx --from mlflow==3.19.0 mlflow server --host 127.0.0.1 --port 5000 --backend-store-uri sqlite:///<Ordner>/mlflow.db`, wartet auf Antwort und gibt `OTEL_EXPORTER_OTLP_TRACES_ENDPOINT` sowie `OTEL_EXPORTER_OTLP_TRACES_HEADERS=x-mlflow-experiment-id=<id>` als PowerShell-Zeilen aus. Ist der Port belegt, Meldung und Exit 1.
- [ ] **Step 5: Echt prüfen** (nach Zustimmung zum Download): `MODEL=claude-cli:haiku uv run python evals/run_evals.py 1 iban-` mit gesetztem Endpunkt. Im Browser prüfen und als Screenshot in den PR: Lauf mit Modell- und Tool-Schritten, Tokens, Latenz, Fehler, Kosten. Weicht die Kostenanzeige um mehr als 10 % von der Summe `cost.usd` ab, das im README neben dem Startbefehl nennen.
- [ ] **Step 6: Abbruchkriterium.** Startet MLflow unter Windows nicht oder fehlen Tokens und Latenz, nicht reparieren, sondern OpenLIT über Docker nach demselben Muster testen (Apache-2.0; ClickHouse nötig). Entscheidung mit Grund im PR.
- [ ] **Step 7: Commit** `ueberwachung: Traces live in MLflow`

### Task 3: Wächter mit Alarm

**Files:**
- Create: `packages/agent-guardrails/agent_guardrails/waechter.py`, `packages/agent-guardrails/test_waechter.py`
- Modify: `test-finance-agent/config.md`

**Interfaces:**
- Consumes: `lies_spans`
- Produces: `pruefe(spans: list[dict], grenzen: dict, tag: str) -> list[str]` (leere Liste = in Ordnung); CLI `python -m agent_guardrails.waechter <projektordner> [--tag JJJJ-MM-TT]`, Exit 1 bei Alarm; `config.md`: `monitoring: {max_usd_tag: 0.5, max_fehlerquote: 0.2, max_p95_s: 60, min_laeufe: 0, bei_kosten: stoppen}`

- [ ] **Step 1: Test schreiben**

```python
from agent_guardrails.waechter import pruefe

G = {"max_usd_tag": 0.5, "max_fehlerquote": 0.2, "max_p95_s": 60, "min_laeufe": 1}


def lauf(i, usd=.01, tool="OK", sek=5, art="betrieb"):
    b = {"trace_id": f"t{i}", "start": "2026-12-26T10:00:00+00:00", "end": f"2026-12-26T10:{sek // 60:02d}:{sek % 60:02d}+00:00"}
    return [{**b, "status": "OK", "attributes": {"gen_ai.operation.name": "invoke_agent", "run.kind": art}},
            {**b, "status": "OK", "attributes": {"gen_ai.operation.name": "chat", "run.kind": art} | ({} if usd is None else {"cost.usd": usd})},
            {**b, "status": tool, "attributes": {"gen_ai.operation.name": "execute_tool", "run.kind": art}}]


def alarm(*laeufe, tag="2026-12-26"):
    return " | ".join(pruefe([s for l in laeufe for s in l], G, tag))


assert alarm(*[lauf(i) for i in range(10)]) == ""
assert "Kosten" in alarm(lauf(1, usd=.6))
assert "Fehlerquote" in alarm(*[lauf(i, tool="ERROR" if i < 5 else "OK") for i in range(10)])
assert "Antwortzeit" in alarm(*[lauf(i, sek=90) for i in range(10)])
assert "keine Läufe" in alarm(tag="2026-12-26")
assert "Kosten unbekannt" in alarm(lauf(1, usd=None))
assert "keine Läufe" in alarm(lauf(1, usd=9, tool="ERROR", art="eval"))      # Evals zählen nicht als Betrieb
```

- [ ] **Step 2:** `uv run python test_waechter.py` → FAIL `ModuleNotFoundError`
- [ ] **Step 3: Umsetzen.** Antwortzeit = Dauer des `invoke_agent`-Spans, p95 nach Rang. Bei Kostenalarm und `bei_kosten: stoppen` legt das CLI `STOP-<agent_id>` an; der vorhandene Kill-Switch hält den Agenten dann an. Aufheben nur von Hand. Defekte Zeilen sind ein eigener Hinweis.
- [ ] **Step 4:** Tests grün
- [ ] **Step 5: Ernstfall proben:** Grenze auf 0,0001 $ setzen, einen Lauf mit `RUN_KIND=betrieb` machen, Wächter starten → Alarm, `STOP-finance-recherche` liegt da, der nächste Lauf endet mit „Angehalten durch Kill-Switch“. Danach beides zurücknehmen; Ausgabe in den PR.
- [ ] **Step 6: Commit** `ueberwachung: Wächter für Kosten, Fehler und Antwortzeit`

### Task 4: Drift und Störungen

**Befund:** `deploy.md` beschreibt den Drift-Vergleich nur als Handarbeit. Einen Ablauf für Störungen gibt es nicht.

**Files:**
- Modify: `agent_guardrails/waechter.py`, `test_waechter.py`, `test-finance-agent/config.md`
- Create: `setup-entwurf/build-agent/references/incident.md` (höchstens 40 Zeilen)

**Interfaces:**
- Produces: `drift(spans: list[dict], tag: str, tage: int = 7) -> list[str]`; vergleicht den Tag mit den sieben Tagen davor: Anteil je Tool, Fehlerquote je `error.type`, Tokens pro Lauf

- [ ] **Step 1: Tests ergänzen:** gleiche Verteilung → leer; Tool-Anteil von 10 % auf 60 % → Meldung mit Tool-Namen; Tokens pro Lauf verdoppelt → Meldung; weniger als 20 Läufe im Vergleich → `zu wenig Daten`; nur `run.kind == "betrieb"` zählt
- [ ] **Step 2:** Test → FAIL `ImportError: drift`
- [ ] **Step 3: Umsetzen.** Meldung ab 20 Prozentpunkten Änderung bei Anteilen und ab 50 % bei Tokens; beide Grenzen in `config.md`.
- [ ] **Step 4: Ablauf bei Störungen schreiben:** anhalten (STOP-Datei) → Umfang aus den Traces → zurück auf die letzte gute Version → Ursache → Fall ins Golden Set → Stopp aufheben. Je Schritt ein Befehl.
- [ ] **Step 5:** Ablauf einmal mit einem absichtlich verschlechterten Prompt durchspielen, Dauer und Ausgabe in den PR
- [ ] **Step 6: Commit** `ueberwachung: Drift-Warnung und Ablauf bei Störungen`

### Task 5: In den Skill

**Files:**
- Create: `setup-entwurf/build-agent/references/monitoring.md` (höchstens 50 Zeilen)
- Modify: `SKILL.md` (Checklistenpunkt 9), `references/deploy.md` (Überwachungsteil durch Verweis ersetzen), `references/sources.md`, `learnings/inbox.md`

- [ ] **Step 1: Referenz schreiben:** vier Pflichtwerte (Kosten, Fehlerquote, p95, Zahl der Läufe); Quelle gegen Ansicht; Eval und Betrieb trennen; „keine Daten“ ist ein Alarm; jeden Alarm einmal absichtlich auslösen; Toolwahl mit Lizenz: MLflow lokal, OpenLIT mit Docker, Langfuse erst für Teams (MIT außerhalb von `ee/`, sechs Dienste)
- [ ] **Step 2:** Inbox-Einträge mit Beleg: Leerzeile bricht Export; Kurzname des Modells verhindert Preisberechnung
- [ ] **Step 3: Commit** `skill: Referenz Überwachung`

## Später
Automatischer Start des Wächters (Aufgabenplanung) und Alarm aufs Handy kommen mit dem Deployment. Bis dahin läuft er von Hand.
