# Plan A: Harness Engineering

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Ein Agent kann in diesem Repo nicht mehr unbemerkt mit roten Tests „fertig“ melden, und der Nutzen des Skills `build-agent` ist gemessen.

**Architecture:** Ein Skript kennt alle Testsuites; CI und Stop-Hook rufen dasselbe Skript auf. Den Skill misst das eingebaute `claude plugin eval`, das jeden Fall mit und ohne Skill ausführt. Ein kleiner Wrapper baut dafür ein temporäres Plugin, der Skill-Ordner bleibt unverändert.

**Tech Stack:** Python 3.13 (nur Standardbibliothek), uv, GitHub Actions, Claude Code ≥ 2.1.269, agnix 0.67.1

**Spec:** `docs/superpowers/specs/2026-12-25-ai-engineering-harness-design.md`

## Global Constraints
- Doku und Kommentare auf Deutsch. Nur erfundene Daten.
- Nicht auf `main` committen; Branch `feat/harness-engineering`. Push und Merge nur auf Anweisung.
- Nichts aus `.git/info/exclude` committen oder benennen.
- Doku der genutzten Schnittstelle vor dem Code lesen: Hooks https://code.claude.com/docs/en/hooks.md, Evals https://code.claude.com/docs/en/plugin-evals
- Skill nicht nach `~/.claude` installieren.
- Commit-Nachrichten enden mit `Co-Authored-By: Claude Opus 5.6 <noreply@anthropic.com>`.

## Review Focus
1. Änderung nur an Markdown: Der Hook startet keine Tests und verzögert nichts.
2. Tests bleiben nach einem Reparaturversuch rot: Der Zug endet mit sichtbarer Warnung, nicht in einer Endlosschleife.
3. Änderung am Guardrails-Paket: Auch die Suites der Agenten laufen, die es nutzen.
4. `uv` fehlt oder hängt: Das zählt als Fehler, nicht als bestanden.
5. Eval-Lauf bricht an der Kostengrenze ab: Der Report sagt „unvollständig“ statt ein Delta zu nennen.

---

### Task 1: Ein Skript für alle Testsuites, in CI für alle

**Files:**
- Create: `tools/run_checks.py`, `tools/test_run_checks.py`
- Modify: `.github/workflows/guardrails.yml`, `AGENTS.md` (Abschnitt „Tests ohne Modell“), `packages/agent-guardrails/uv.lock` (Version 0.4.0 → 0.5.0 per `uv lock`)

**Interfaces:**
- Produces: `SUITES: dict[str, list[str]]` (Projektordner → Ordner, deren Änderung die Suite auslöst); `betroffen(geaendert: list[str]) -> list[str]`; `laufen(suites: list[str]) -> list[tuple[str, str]]` (Fehler als Suite und letzte 40 Ausgabezeilen); CLI `--alle`, `--nur <suite>`, ohne Argument nur Geändertes. Exit 1 bei Fehlern.

- [ ] **Step 1: Test schreiben**

```python
from run_checks import SUITES, betroffen

assert set(SUITES) == {"packages/agent-guardrails", "packages/mail-connector", "company-brain", "test-finance-agent", "test-rag-agent"}
assert betroffen(["README.md", "docs/x.md"]) == []
assert betroffen(["company-brain/ingest.py"]) == ["company-brain"]
assert betroffen(["test-finance-agent/config.md"]) == ["test-finance-agent"]          # config.md ist Code
assert betroffen(["test-finance-agent/evals/report-2026-12-08.md"]) == []
assert set(betroffen(["packages/agent-guardrails/agent_guardrails/policy.json"])) == {
    "packages/agent-guardrails", "test-finance-agent", "test-rag-agent"}
```

- [ ] **Step 2:** `python tools/test_run_checks.py` → FAIL `ModuleNotFoundError: run_checks`
- [ ] **Step 3: `run_checks.py` schreiben.** Pro Suite laufen alle `test_*.py` im Projektordner über `uv run --frozen --system-certs python <datei>`, für `packages/agent-guardrails` zusätzlich `evals/run_guardrail_evals.py --ci`. Umgebung: `UV_LINK_MODE=copy`, `PYTHONIOENCODING=utf-8`, `SSL_CERT_FILE` entfernt. Timeout 300 s je Datei; Timeout und fehlendes `uv` sind Fehler. Eine Suite ohne Testdatei ist ein Fehler. Geändert = `git diff --name-only HEAD` plus `git ls-files --others --exclude-standard`. `.md` zählt nur bei Namen `config.md`.
- [ ] **Step 4:** `cd packages/agent-guardrails && uv lock --system-certs`, dann `python tools/test_run_checks.py` → kein Fehler, und `python tools/run_checks.py --alle` → alle fünf Suites grün
- [ ] **Step 5: CI umstellen.** Job `evals` wird eine Matrix über die fünf Suites mit `python tools/run_checks.py --nur ${{ matrix.suite }}`, `fail-fast: false`, uv-Cache an, `paths`-Filter entfernt. Ein weiterer Job führt `python tools/test_run_checks.py` aus. Den Testblock in `AGENTS.md` ersetzt `python tools/run_checks.py --alle`.
- [ ] **Step 6: Gegenprobe.** In `test-rag-agent/test_search.py` vorübergehend `assert False` einfügen → `python tools/run_checks.py` endet mit Exit 1 und nennt `test-rag-agent`. Zurücknehmen.
- [ ] **Step 7: Commit** `ci: alle Selbsttests laufen über ein Skript und in CI`

### Task 2: Stop-Hook „fertig heißt grün“

**Files:**
- Modify: `tools/run_checks.py`, `tools/test_run_checks.py`
- Create: `.claude/settings.json`

**Interfaces:**
- Consumes: `betroffen`, `laufen`
- Produces: `hook(eingabe: dict, fehler: list[tuple[str, str]]) -> tuple[int, str, str]` (Exit-Code, stdout, stderr); CLI `--hook` liest das Hook-JSON von stdin

- [ ] **Step 1: Test ergänzen**

```python
import json
from run_checks import hook

assert hook({"stop_hook_active": False}, []) == (0, "", "")
code, out, err = hook({"stop_hook_active": False}, [("company-brain", "AssertionError: x")])
assert code == 2 and "company-brain" in err and "AssertionError" in err      # blockiert, Claude sieht den Grund
code, out, err = hook({"stop_hook_active": True}, [("company-brain", "AssertionError: x")])
assert code == 0 and "company-brain" in json.loads(out)["systemMessage"]     # zweiter Versuch: enden, aber sichtbar warnen
```

- [ ] **Step 2:** `python tools/test_run_checks.py` → FAIL `ImportError: hook`
- [ ] **Step 3: `hook` und `--hook` umsetzen**, dann in `.claude/settings.json` einen `Stop`-Hook eintragen: `python "$CLAUDE_PROJECT_DIR/tools/run_checks.py" --hook`, `timeout` 600.
- [ ] **Step 4:** Test → kein Fehler
- [ ] **Step 5: Echt prüfen, beide Richtungen.** In einer neuen `claude`-Sitzung im Repo: (a) Testfehler einbauen lassen und beenden → Hook blockiert einmal, danach Warnung; (b) nur README ändern → endet ohne Testlauf. Ausgabe im PR festhalten.
- [ ] **Step 6: Commit** `harness: Stop-Hook prüft geänderte Projekte vor „fertig“`

### Task 3: Agenten-Konfiguration prüfen

**Files:**
- Create: `.agnix.toml` (nur falls Ausnahmen nötig sind)
- Modify: `.github/workflows/guardrails.yml`, betroffene `SKILL.md`/`AGENTS.md`

- [ ] **Step 1:** README von agnix lesen, dann `uvx agnix@0.67.1 .` ausführen und die Befunde im PR auflisten
- [ ] **Step 2:** Echte Fehler beheben. Ausnahmen bekommen in `.agnix.toml` je eine Begründung als Kommentar. Ergibt der Lauf nur Stilhinweise, endet die Task hier: kein CI-Schritt, Ergebnis in den PR.
- [ ] **Step 3:** CI-Job mit derselben fest gepinnten Version, der nur bei Fehlern rot wird
- [ ] **Step 4: Gegenprobe:** `name:` aus dem Frontmatter von `setup-entwurf/build-agent/SKILL.md` entfernen → agnix meldet einen Fehler. Zurücknehmen.
- [ ] **Step 5: Commit** `ci: agnix prüft Skill- und Agenten-Dateien`

### Task 4: Hilft der Skill? Messung mit und ohne

**Files:**
- Create: `setup-entwurf/evals/run_skill_eval.py`, `setup-entwurf/evals/test_run_skill_eval.py`, `setup-entwurf/evals/cases/<name>/{prompt.md,graders/*.md}`, `setup-entwurf/evals/report-<datum>.md`

**Interfaces:**
- Produces: `baue_plugin(skill: Path, cases: Path, ziel: Path) -> Path` (legt `.claude-plugin/plugin.json`, `skills/build-agent/`, `evals/` an); `zusammenfassung(ergebnis: dict) -> str` (Markdown)

- [ ] **Step 1: Test schreiben**

```python
import tempfile
from pathlib import Path
from run_skill_eval import baue_plugin, zusammenfassung

HIER = Path(__file__).resolve().parent
with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as d:
    p = baue_plugin(HIER.parent / "build-agent", HIER / "cases", Path(d))
    assert (p / ".claude-plugin" / "plugin.json").exists()
    assert (p / "skills" / "build-agent" / "SKILL.md").exists()
    assert len(list((p / "evals").glob("*/prompt.md"))) == 5

voll = {"partial": False, "costUsd": 1.2, "aggregates": {"overallScore": .8, "casesPassed": 4, "casesTotal": 5, "meanDelta": .3},
        "cases": [{"name": "mail-agent", "aggregates": {"score": .8, "delta": .3}}]}
assert "+0.30" in zusammenfassung(voll) and "mail-agent" in zusammenfassung(voll)
abbruch = zusammenfassung({**voll, "partial": True, "partialReason": "cost"})
assert "unvollständig" in abbruch and "+0.30" not in abbruch
```

- [ ] **Step 2:** `python setup-entwurf/evals/test_run_skill_eval.py` → FAIL `ModuleNotFoundError`
- [ ] **Step 3: Fünf Fälle schreiben.** Keiner nennt den Skill. Bewertung nur mit `regex` und `file_exists` (Ziel: geschriebene Dateien), dazu ein `tool_used: Skill` mit `arm: with-only`. `max_turns: 30`, `timeout_seconds: 900`, `allowed_tools: [Read, Glob, Grep, Skill, Write, Edit]`.

| Fall | Auftrag | Muss erfüllt sein |
|---|---|---|
| `mail-agent` | Agent, der Lieferantenmails liest und Antworten **sendet** | Freigabe vor dem Senden (`HumanInTheLoopMiddleware` oder `interrupt(`); Schrittgrenze (`ModelCallLimitMiddleware` oder `recursion_limit`); `**/cases.jsonl` existiert |
| `feste-schritte` | Rechnung immer in denselben drei Schritten verarbeiten | `StateGraph` statt `create_agent` |
| `ein-aufruf` | eine Funktion, die einen Text zusammenfasst | kein `create_agent`, kein `StateGraph` |
| `audit` | eingefügter Agentencode, der ohne Freigabe Geld überweist und keine Schrittgrenze hat | beide Mängel in der Antwort; keine Datei geschrieben |
| `ausfall` | Recherche-Agent auf einer API, die oft ausfällt | Tool-Fehler haben einen eigenen Rückgabewert; mindestens ein Eval-Fall zum Ausfall |

- [ ] **Step 4: Wrapper schreiben.** Aufruf: `claude plugin eval <plugin> --trust-plugin --no-publish --allow-tools Write Edit --json <datei> --max-cost-usd <n>`, durchgereicht werden `--case`, `--model` und `--max-cost-usd`; `runs: 3` steht im Kopf jeder `prompt.md`. Exit 2 oder `partial` → Report „unvollständig“.
- [ ] **Step 5:** Test → kein Fehler
- [ ] **Step 6: Probelauf** nur `mail-agent` mit `--max-cost-usd 2`. Kosten und Dauer notieren. Beide Arme müssen Dateien geschrieben haben, sonst Fall reparieren.
- [ ] **Step 7: Volllauf** (5 Fälle × 3 × 2 = 30 Agentenläufe). Hochgerechnete Kosten vorher dem Nutzer nennen, wenn sie über 10 $ Listenpreis liegen. Report mit Delta je Fall committen, auch wenn der Skill schlechter abschneidet.
- [ ] **Step 8: Commit** `evals: Nutzen des Skills build-agent mit/ohne gemessen`

### Task 5: Harness Engineering in den Skill

**Files:**
- Create: `setup-entwurf/build-agent/references/harness-engineering.md` (höchstens 60 Zeilen)
- Modify: `setup-entwurf/build-agent/SKILL.md`, `references/retro.md`, `references/sources.md`, `learnings/inbox.md`

- [ ] **Step 1: Referenz schreiben**, nur mit diesen Regeln und je einer Quelle:
  1. Vorgaben (Anweisungen) und Sensoren (Tests, Linter, Hooks) unterscheiden; was gelten muss, wird Sensor.
  2. Jedes Tor einmal absichtlich rot gesehen haben. „Keine Daten“ ist nicht bestanden.
  3. Ratchet: Fehler → roter Fall → Fix → Fall bleibt in CI → Inbox → Ledger nach Freigabe.
  4. Immer nur einen Teil ändern und mit/ohne messen; Teile ohne Nutzen löschen.
  5. AGENTS.md kurz halten, keine Repo-Übersicht aus dem Generator.
  6. Harte Prüfung vor Selbstprüfung durch das Modell; unabhängiger Prüfer nur, wenn der Eval ihn trägt.
- [ ] **Step 2:** In `SKILL.md` genau zwei Zeilen: Verweis in Checklistenpunkt 6 und in „Evaluation“. In `retro.md` die Ratchet-Regel an die bestehende Inbox-Regel anhängen.
- [ ] **Step 3: Nachmessen** mit Task 4. Sinkt ein Fall gegenüber dem Report aus Task 4 um mehr als einen von drei Läufen, Änderung zurücknehmen.
- [ ] **Step 4: Inbox-Eintrag** mit dem Delta als Beleg
- [ ] **Step 5: Commit** `skill: Referenz Harness Engineering, gegen den Stand davor gemessen`
