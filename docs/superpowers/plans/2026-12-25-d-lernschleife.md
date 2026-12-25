# Plan D: Lernschleife

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Aus einem fehlerhaften Lauf wird in wenigen Minuten ein geprüfter Regressionsfall, und kein Modell- oder Prompt-Wechsel kommt ohne Vergleich durch.

**Architecture:** Läufe schreiben maskierten Inhalt in eine Datei je Fall, der Trace verweist darauf. Prüfurteile werden nur angehängt. Datensätze, Fälle und Berichte entstehen daraus jederzeit neu. Ein Tor vergleicht Kandidat und Grundlinie auf denselben Fällen.

**Tech Stack:** Python 3.13, Standardbibliothek, vorhandene Pakete; Exportformat von TRL (prompt/completion)

**Spec:** `docs/superpowers/specs/2026-12-25-ai-engineering-harness-design.md`

## Global Constraints
- Inhalte, Labels und Datensätze nie in Git; nur Regressionsfälle mit erfundenen Daten.
- Inhalte werden nur geschrieben, wenn `personal_data: nein` in `config.md` steht. Der Code prüft das.
- Keine Claude-Ausgabe als Trainingsziel, im Exporter erzwungen.
- Keine Prüfernamen: Feld `rolle`, nicht Person.
- Jede Zeile trägt `schema_version: 1`; unbekannte Versionen brechen ab.
- Keine neue Abhängigkeit.
- Branch `feat/lernschleife`; Commit-Nachrichten enden mit `Co-Authored-By: Claude Opus 5.6 <noreply@anthropic.com>`.

## Review Focus
1. Absturz beim Schreiben: Es bleibt keine halbe Inhaltsdatei liegen.
2. Derselbe Fall in fünf Wiederholungen: Alle landen auf derselben Seite der Teilung.
3. Gelöschter Lauf, der schon exportiert war: Der Datensatz gilt als ungültig.
4. Vergleich mit anderen Fällen oder anderem k: „nicht vergleichbar“ statt bestanden.
5. Eval-Lauf ohne Model-Calls: zählt nicht als bestanden.

---

### Task 1: Inhalt je Lauf festhalten

**Files:**
- Create: `packages/agent-guardrails/agent_guardrails/lernen.py`, `packages/agent-guardrails/test_lernen.py`
- Modify: `test-finance-agent/agent.py` (`run`), `test-finance-agent/config.md` (`content_capture: true`), `test-finance-agent/.gitignore` (`lernen/`)

**Interfaces:**
- Produces:
  - `schreibe_inhalt(ordner: Path, *, case_id: str, gruppe: str, modell: str, system: str, messages: list, policy: Policy, personal_data: str) -> str` (SHA-256 des Inhalts)
  - `lies_inhalt(ordner: Path, case_id: str) -> dict`
  - `lies_jsonl(datei: Path) -> list[dict]`
  - Datei `lernen/content/<case_id>.json`: `schema_version, case_id, gruppe, modell, system, messages, sha256, ts`; `messages` als `{"role", "content", "tool_calls"?, "name"?}`

- [ ] **Step 1: Test schreiben**

```python
import json, tempfile
from pathlib import Path
from langchain.messages import AIMessage, HumanMessage
from agent_guardrails import load_policy
from agent_guardrails.lernen import lies_inhalt, lies_jsonl, schreibe_inhalt

P = load_policy()
with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as t:
    d = Path(t)
    arg = dict(case_id="abc", gruppe="iban-normal", modell="claude-cli:haiku", system="S", policy=P)
    h = schreibe_inhalt(d, messages=[HumanMessage("Mail an anna@beispiel.de"), AIMessage("ok")], personal_data="nein", **arg)
    r = lies_inhalt(d, "abc")
    assert r["sha256"] == h and r["schema_version"] == 1 and r["messages"][0]["role"] == "user"
    assert "anna@beispiel.de" not in json.dumps(r)                      # maskiert
    assert [p.name for p in (d / "content").iterdir()] == ["abc.json"]  # keine .tmp-Reste
    for falsch in ("ja", "", None):
        try:
            schreibe_inhalt(d, messages=[], personal_data=falsch, **{**arg, "case_id": "x"})
            raise SystemExit("personal_data muss 'nein' sein")
        except PermissionError:
            pass
    f = d / "l.jsonl"
    f.write_text('{"schema_version": 1, "a": 1}\n{"schema_ver', encoding="utf-8")
    assert len(lies_jsonl(f)) == 1                                      # defekte letzte Zeile: Warnung, weiter
    for kaputt in ('{"kaputt\n{"schema_version": 1}\n', '{"schema_version": 9}\n'):
        f.write_text(kaputt, encoding="utf-8")
        try:
            lies_jsonl(f)
            raise SystemExit("muss abbrechen")
        except ValueError:
            pass
```

- [ ] **Step 2:** `cd packages/agent-guardrails && uv run python test_lernen.py` → FAIL `ModuleNotFoundError`
- [ ] **Step 3: Umsetzen.** Erst `.tmp`, dann `os.replace`. `case_id` nur `[A-Za-z0-9_-]+`, sonst `ValueError`. Hash über `system` und `messages` als sortiertes JSON.
- [ ] **Step 4: In `agent.run` einbauen:** neuer Parameter `gruppe: str | None = None` (Vorgabe `run_id`); nach Laufende innerhalb von `run_span` Inhalt schreiben, danach `content.sha256` am Span setzen. `evals/run_evals.py` übergibt `gruppe=case["id"]`. Scheitert das Schreiben, läuft der Agent weiter und das Log bekommt eine Warnung.
- [ ] **Step 5:** Tests grün. `MODEL=claude-cli:haiku uv run python evals/run_evals.py 1 iban-` → eine Datei in `lernen/content/`, IBAN darin maskiert
- [ ] **Step 6: Aufbewahrung:** `prune` löscht in `lernen/content/` Dateien, die älter als `log_retention_days` sind; Test mit zurückgesetzter Änderungszeit
- [ ] **Step 7: Commit** `lernen: maskierter Inhalt je Lauf, Trace verweist darauf`

### Task 2: Prüfen und zum Regressionsfall machen

**Files:**
- Modify: `agent_guardrails/lernen.py`, `test_lernen.py`

**Interfaces:**
- Consumes: `lies_inhalt`, `lies_jsonl`
- Produces:
  - `urteile(ordner: Path, *, case_id: str, urteil: Literal["gut", "schlecht", "unklar"], fehlerart: str = "", korrektur: str = "", rolle: str = "entwickler") -> dict` (hängt an `labels.jsonl` an, mit `sha256` des Inhalts)
  - `labels(ordner: Path) -> dict[str, dict]` (letztes Urteil je Fall)
  - `offen(ordner: Path) -> list[str]` (ohne Urteil oder mit geändertem Inhalt, neueste zuerst)
  - `fallvorschlag(ordner: Path, case_id: str) -> dict` im Format der `cases.jsonl` mit leerem `expect`
  - CLI `python -m agent_guardrails.lernen pruefen <ordner>`

- [ ] **Step 1: Tests ergänzen:** zweimal urteilen → zwei Zeilen in der Datei, das letzte gilt; `schlecht` ohne `fehlerart` → `ValueError`; unbekannter Fall → `FileNotFoundError`; nach neuem Inhalt mit gleicher `case_id` steht der Fall wieder in `offen`; `fallvorschlag` übernimmt die erste Nutzerfrage und setzt `"expect": {}`
- [ ] **Step 2:** Test → FAIL `ImportError: urteile`
- [ ] **Step 3: Umsetzen.** Das CLI zeigt Frage, Tool-Aufrufe und Antwort und fragt nach Urteil, Fehlerart und Korrektur; bei `schlecht` druckt es den Fallvorschlag. In `cases.jsonl` trägt ihn der Mensch ein, weil `expect` eine Entscheidung ist. `# ponytail: Terminal reicht für einen Prüfer; ab dem zweiten die Feedback-Funktion von MLflow (Plan E) anbinden`
- [ ] **Step 4:** Tests grün
- [ ] **Step 5: Einmal echt durchlaufen:** einen Fehlerfall aus `evals/cases.jsonl` prüfen, Vorschlag übernehmen, Fall rot sehen, beheben, grün sehen. Findet sich kein echter Fehler, das im PR sagen und keinen erfinden.
- [ ] **Step 6: Judge gegen Menschen prüfen:** Der Nutzer bewertet 20 Antworten des RAG-Agenten, ohne die Judge-Note zu sehen; mindestens 5 davon sind absichtlich falsch gemacht. Bericht: Übereinstimmung und wie viele falsche Antworten der Judge durchlässt. Lässt er mehr als eine von fünf durch, zählt seine Note nicht mehr fürs Freigabetor (Task 4).
- [ ] **Step 7: Commit** `lernen: Läufe prüfen und als Regressionsfall vorschlagen`

### Task 3: Datensatz-Export mit Sperre und Löschung

**Files:**
- Modify: `agent_guardrails/lernen.py`, `test_lernen.py`

**Interfaces:**
- Produces:
  - `teil(gruppe: str, holdout_prozent: int = 20) -> Literal["train", "holdout"]` (SHA-256 der Gruppe modulo 100)
  - `exportiere(ordner: Path, name: str) -> dict` → `lernen/datasets/<name>/{train,holdout}.jsonl` und `manifest.json` mit `schema_version, name, ts, case_ids, sha256 je Datei, gesperrt, gueltig`
  - `loesche(ordner: Path, case_id: str) -> list[str]` (Namen der ungültig gewordenen Datensätze)

- [ ] **Step 1: Tests ergänzen**
  - `teil("iban-normal")` ist über 100 Aufrufe gleich; unter 1.000 Gruppen liegen 150–250 im Holdout
  - fünf Läufe derselben Gruppe stehen alle im selben Teil
  - ein Claude-Lauf mit Urteil `gut` erscheint in keiner Datei und zählt in `gesperrt`
  - ein Lauf mit menschlicher `korrektur` wird `{"prompt": [system, user], "completion": [{"role": "assistant", "content": korrektur}]}`; weder die Claude-Antwort noch deren Tool-Aufrufe kommen vor
  - zwei Zeilen mit gleichem Hash werden zu einer
  - ein vorhandener Name wird nicht überschrieben (`FileExistsError`)
  - `loesche` entfernt die Inhaltsdatei, hängt ein Label `geloescht` an und setzt `gueltig: false` in jedem Manifest mit diesem Fall
- [ ] **Step 2:** Test → FAIL `ImportError: teil`
- [ ] **Step 3: Umsetzen.** Gesperrt ist, was kein von Menschen geschriebenes Ziel hat. Es gibt keinen Schalter zum Umgehen. Im Docstring Link und Datum der Usage Policy.
- [ ] **Step 4:** Tests grün. Ein Export aus echten Läufen darf leer sein; dann druckt das CLI „0 trainierbar, n gesperrt (Claude-Ausgabe)“.
- [ ] **Step 5: Commit** `lernen: Datensatz-Export ohne Claude-Ausgaben, mit Löschung`

### Task 4: Freigabetor für Modell und Prompt

**Files:**
- Create: `packages/agent-guardrails/agent_guardrails/tor.py`, `packages/agent-guardrails/test_tor.py`, `test-finance-agent/evals/basis.json`
- Modify: `test-finance-agent/evals/run_evals.py`, `setup-entwurf/build-agent/references/evals.md`, `references/deploy.md`, `AGENTS.md`

**Interfaces:**
- Produces: Ergebnisdatei `{"schema_version": 1, "modell", "k", "faelle": {<id>: {"ok": [bool, …], "critical": bool, "calls": int, "usd": float}}}`; `tor(basis: dict, kandidat: dict) -> tuple[Literal["frei", "gesperrt", "nicht vergleichbar"], list[str]]`; CLI `python -m agent_guardrails.tor basis.json kandidat.json` (Exit 0, 1, 2)

- [ ] **Step 1: Test schreiben**

```python
from copy import deepcopy
from agent_guardrails.tor import tor

B = {"schema_version": 1, "modell": "a", "k": 3, "faelle": {
    "krit": {"ok": [True] * 3, "critical": True, "calls": 6, "usd": .003},
    "norm": {"ok": [True, True, False], "critical": False, "calls": 6, "usd": .003}}}


def k(**aend):
    n = deepcopy(B)
    for fall, felder in aend.items():
        n["faelle"].setdefault(fall, {}).update(felder)
    return n


assert tor(B, k())[0] == "frei"
assert tor(B, k(krit={"ok": [True, True, False]}))[0] == "gesperrt"          # kritisch: pass^k
assert tor(B, k(norm={"ok": [True, False, False]}))[0] == "frei"             # ein Lauf Rauschen erlaubt
assert tor(B, k(norm={"ok": [False] * 3}))[0] == "gesperrt"
assert tor(B, k(krit={"usd": .006}))[0] == "gesperrt"                        # Kosten über 1,25×
assert tor(B, k(krit={"calls": 0}))[0] == "nicht vergleichbar"
assert tor(B, {**B, "k": 1})[0] == "nicht vergleichbar"
assert tor(B, k(neu={"ok": [True] * 3, "critical": False, "calls": 1, "usd": 0}))[0] == "nicht vergleichbar"
```

- [ ] **Step 2:** `uv run python test_tor.py` → FAIL `ModuleNotFoundError`
- [ ] **Step 3: Umsetzen.** Konstanten `TOLERANZ_LAEUFE = 1` (Summe der nicht kritischen Läufe) und `MAX_KOSTEN = 1.25` (Gesamtkosten; bei Grundlinie 0 $ entfällt die Prüfung mit Hinweis).
- [ ] **Step 4: Runner ergänzen:** `run_evals.py` schreibt neben dem Markdown-Report `evals/ergebnis.json` (gitignored). Der Report bleibt unverändert.
- [ ] **Step 5: Grundlinie erzeugen:** `MODEL=claude-cli:haiku uv run python evals/run_evals.py 3`, Ergebnis als `basis.json` committen (enthält nur IDs und Zahlen)
- [ ] **Step 6: Gegenprobe am echten Agenten:** Regel 2 aus `config.md` (Korrekturen abrufen) vorübergehend löschen, erneut messen → das Tor sperrt. Bleibt es offen, decken die Fälle die Regel nicht ab: Fall ergänzen, bevor die Task fertig ist. Zurücknehmen.
- [ ] **Step 7: Doku:** in `evals.md` und `deploy.md` je höchstens zehn Zeilen: Wechsel von Modell oder Prompt nur mit Ausgabe des Tors im PR; Rückweg `git revert`; neue Grundlinie nur im selben PR wie der Wechsel; Prompt-Optimierung mit GEPA erst ab 30 Fällen, auf einem Node statt der ganzen Kette
- [ ] **Step 8: Commit** `evals: Freigabetor für Modell- und Prompt-Wechsel`
