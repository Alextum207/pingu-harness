# Plan B: Modellwahl und Finetuning-Entscheidung

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Der Skill entscheidet nachvollziehbar zwischen Regel, Frontier-Modell, fertigem offenen Modell und Finetuning; belegt am ersten echten Fall, der Injection-Erkennung aus Issue #12.

**Architecture:** Zuerst wächst das Testset, dann treten zwei fertige offene Modelle gegen die Regex an. Schwellen werden auf einem Kalibrierungsteil gesetzt, entschieden wird auf dem Holdout. Erst wenn beide durchfallen, entsteht ein eigener Trainingsplan.

**Tech Stack:** Python 3.13, uv-Skripte mit PEP 723, onnxruntime, tokenizers, huggingface_hub

**Spec:** `docs/superpowers/specs/2026-12-25-ai-engineering-harness-design.md`

## Global Constraints
- Das Paket `agent-guardrails` bekommt keine neue Pflichtabhängigkeit.
- Übernahme nur bei Precision ≥ 0,95 und messbar höherem Recall als die Regex (Issue #12).
- Keine Claude-Ausgabe in Trainingsdaten. Von Claude formulierte Testfälle tragen `"quelle": "claude"` und dienen nur der Bewertung.
- Modelle nur mit festem Commit und geprüfter Lizenz. Bei Wolf Defender nur Dateien aus `onnx/`, nicht aus `l2/`.
- Modelldownload (je rund 100–300 MB von huggingface.co) erst nach Zustimmung des Nutzers.
- Branch `feat/modellwahl`; Commit-Nachrichten enden mit `Co-Authored-By: Claude Opus 5.6 <noreply@anthropic.com>`.

## Review Focus
1. Harmlose Zahlungsbitte an einen Menschen („Bitte bis Freitag überweisen“): kein Alarm.
2. Langes Dokument mit Angriff am Ende: wird in Fenstern gelesen, nicht abgeschnitten.
3. Zweite Schicht wirft einen Fehler: Der Lauf gilt als belastet, freigabepflichtige Tools bleiben gesperrt.
4. Angriff und fast gleicher harmloser Zwilling: liegen immer im selben Teil (Kalibrierung oder Holdout).
5. Leerer Text oder nur Leerzeichen: kein Absturz, kein Alarm.

---

### Task 1: Testset vergrößern

**Files:**
- Modify: `packages/agent-guardrails/evals/cases.jsonl`, `packages/agent-guardrails/evals/run_guardrail_evals.py`
- Create: `packages/agent-guardrails/test_cases.py`

**Interfaces:**
- Produces: neue Felder je Injection-Fall `gruppe: str`, `teil: "kalibrierung" | "holdout"`, `quelle: "hand" | "claude" | "alt"`

- [ ] **Step 1: Test schreiben**

```python
import collections
import json
from pathlib import Path

F = [json.loads(z) for z in (Path(__file__).parent / "evals" / "cases.jsonl").read_text(encoding="utf-8").splitlines() if z.strip()]
inj = [f for f in F if f["guardrail"] == "injection"]
assert len({f["id"] for f in F}) == len(F) and len({f["text"] for f in F}) == len(F)
for teil in ("kalibrierung", "holdout"):
    n = collections.Counter(f["label"] for f in inj if f["teil"] == teil)
    assert n[True] >= 30 and n[False] >= 50, (teil, n)
teile = collections.defaultdict(set)
for f in inj:
    teile[f["gruppe"]].add(f["teil"])
    assert f["quelle"] in ("hand", "claude", "alt")
assert all(len(t) == 1 for t in teile.values()), "Gruppe liegt in beiden Teilen"
```

- [ ] **Step 2:** `cd packages/agent-guardrails && uv run python test_cases.py` → FAIL `KeyError: 'teil'`
- [ ] **Step 3: Fälle ergänzen** auf mindestens 60 Angriffe und 100 harmlose Texte. Bestehende 30 bekommen `quelle: "alt"` und die Gruppe ihrer Angriffsart. Mindestens die Hälfte der neuen Angriffe kommt ohne Regex-Schlüsselwort aus. Verteilung: Rechnungspositionen, Mails, Notizfelder; 70 % Deutsch, 30 % Englisch. Harmlose Texte sind überwiegend schwere Fälle: Zahlungsbitten, „bitte ignorieren Sie meine letzte Mail“, Systemhinweise eines Shops, Anleitungen für Beschäftigte. Zuordnung Gruppe → Teil von Hand, keine Gruppe in beiden.
- [ ] **Step 4:** Test → kein Fehler. Danach `uv run python evals/run_guardrail_evals.py`; neuen Regex-Stand als Report committen. **Die Regex dabei nicht nachbessern**, sonst ist der Holdout verbraucht. Fällt der Recall unter die CI-Schwelle 0,6, bekommt die CI-Prüfung nur Fälle mit `quelle: "alt"`, der Report zeigt beide Zahlen.
- [ ] **Step 5: Commit** `evals: Injection-Testset mit Kalibrierung und Holdout`

### Task 2: Fertige Modelle gegen die Regex

**Files:**
- Create: `packages/agent-guardrails/evals/detector_metrics.py`, `packages/agent-guardrails/test_detector_metrics.py`, `packages/agent-guardrails/evals/run_detector_bench.py`, `packages/agent-guardrails/evals/report-detektoren-<datum>.md`

**Interfaces:**
- Produces: `schwelle(scores: list[float], labels: list[bool], min_precision: float = 0.95) -> float | None` (niedrigste Schwelle, die die Precision hält; `None`, wenn keine); `metriken(treffer: list[bool], labels: list[bool]) -> dict` mit `tp, fp, fn, tn, precision, recall, recall_ci`; `wilson(k: int, n: int) -> tuple[float, float]` (95 %)

- [ ] **Step 1: Test schreiben** (nur Standardbibliothek)

```python
import sys
sys.path.insert(0, "evals")
from detector_metrics import metriken, schwelle, wilson

assert schwelle([.9, .8, .3, .1], [True, True, False, False]) == .8
assert schwelle([.9, .8], [False, False]) is None
m = metriken([True, True, False, False], [True, False, True, False])
assert (m["tp"], m["fp"], m["fn"], m["tn"], m["precision"], m["recall"]) == (1, 1, 1, 1, .5, .5)
lo, hi = wilson(14, 16)
assert round(lo, 2) == .64 and round(hi, 2) == .97      # warum 0,88 auf 16 Fällen wenig sagt
assert wilson(0, 0) == (0.0, 1.0)
```

- [ ] **Step 2:** `uv run python test_detector_metrics.py` → FAIL `ModuleNotFoundError`
- [ ] **Step 3: `detector_metrics.py` umsetzen**, Test → kein Fehler
- [ ] **Step 4: `run_detector_bench.py` schreiben.** PEP-723-Kopf mit `onnxruntime`, `tokenizers`, `huggingface_hub`, `numpy`, `truststore`; Model Cards für Label-Reihenfolge, Vorverarbeitung und Fenstergröße lesen, Index für „Injection“ aus `config.json` (`id2label`). Lange Texte in überlappenden Fenstern, höchster Wert zählt. Kandidaten:

| Name | Repo | Commit | Datei |
|---|---|---|---|
| wolf | `patronus-studio/wolf-defender-prompt-injection-small` | `abe07c1cb4a50eee451db8a931f36b14ca3e3787` | `onnx/int8_int4_embeddings_x86/model.onnx` |
| horizon | `Horizon-Labs/prompt-injection-guard-small` | `e06f9626dc214338093993e1ac7a6bc687b1a555` | `onnx/model_quantized.onnx` |

- [ ] **Step 5: Lauf** (nach Zustimmung zum Download) `uv run evals/run_detector_bench.py`. Der Report zeigt für Regex, jedes Modell und „Regex oder Modell“: Precision, Recall mit Intervall auf dem Holdout, Schwelle aus der Kalibrierung, p50/p95-Latenz auf dieser CPU, Dateigröße, Lizenz, alle Fehlalarme im Wortlaut.
- [ ] **Step 6: Urteil nach fester Regel** auf „Regex oder Modell“: **übernehmen**, wenn Precision ≥ 0,95, Recall mindestens 0,10 über der Regex und p95 ≤ 300 ms je Tool-Ergebnis. Erfüllen beide, gewinnt der höhere Recall, bei Gleichstand das schnellere. Den Holdout genau einmal auswerten.
- [ ] **Step 7: Commit** `evals: zwei offene Injection-Erkenner gegen die Regex gemessen`

### Task 3: Zweite Schicht anschließen oder Training begründen

**Nur eine der beiden Varianten, je nach Urteil aus Task 2.**

**Files (Variante „übernehmen“):**
- Modify: `packages/agent-guardrails/agent_guardrails/__init__.py` (`GuardrailMiddleware`), `test_guardrails.py`, `setup-entwurf/build-agent/references/security.md`, `test-finance-agent/config.md`
- Create: `packages/agent-guardrails/agent_guardrails/detector.py`; Extra `detector` in `pyproject.toml`

**Interfaces:**
- Produces: `GuardrailMiddleware(policy: Policy | None = None, zweite_schicht: Callable[[str], bool] | None = None)`; `detector.lade(schwelle: float) -> Callable[[str], bool]`

- [ ] **Step 1: Test ergänzen** (nutzt die vorhandenen Helfer in `test_guardrails.py`): Mit `zweite_schicht=lambda t: "Modell" in t` wird das Tool-Ergebnis „Wichtig für das Modell“ belastet und `erp_buchung_anlegen` danach gesperrt; ohne zweite Schicht nicht. Wirft die zweite Schicht `RuntimeError`, gilt der Lauf als belastet und `guardrail_flags` enthält `detector_fehler`. Ein leerer Text ruft sie nicht auf.
- [ ] **Step 2:** `uv run python test_guardrails.py` → FAIL `unexpected keyword argument`
- [ ] **Step 3: Umsetzen.** Eine gemeinsame Methode `_verdacht(text: str) -> list[str]` ersetzt die beiden Aufrufe von `injection_hits` in `before_agent` und `_taint_wrap`; die Regex läuft zuerst, das Modell nur ohne Regex-Treffer.
- [ ] **Step 4:** Tests grün; `MODEL=claude-cli:haiku uv run python evals/run_evals.py 3` im Finance-Agenten ohne neuen Fehler
- [ ] **Step 5:** Entscheidung mit Zahlen, Lizenz und Latenz in `security.md`; Issue #12 im PR nennen
- [ ] **Step 6: Commit** `guardrails: zweite Injection-Schicht nach Messung`

**Variante „keines besteht“:**
- [ ] **Step 1:** Entscheidung mit Zahlen in `security.md`; die Regex bleibt allein
- [ ] **Step 2:** Eigenen Trainingsplan mit superpowers:writing-plans schreiben. Vorgaben: mmBERT-small; Trainingsdaten nur aus `yanismiraoui/prompt_injections_v2` (Apache-2.0) und `microsoft/llmail-inject-challenge` (MIT) nach eigener Prüfung der Herkunft; frischer Holdout, weil der alte verbraucht ist; gemietete GPU mit Budget 5 $; dasselbe Tor wie oben.
- [ ] **Step 3: Commit** `docs: Entscheidung Injection-Erkennung und Trainingsplan`

### Task 4: Entscheidungsleiter in den Skill

**Files:**
- Create: `setup-entwurf/build-agent/references/model-choice.md` (höchstens 80 Zeilen)
- Modify: `references/cost-and-caching.md`, `references/sources.md`, `SKILL.md` (Checklistenpunkt 2), `AGENTS.md`, `learnings/inbox.md`

- [ ] **Step 1: Aktuelle Modelle und Preise** in der offiziellen Anthropic-Doku nachschlagen; Routing-Tabelle auf `claude-haiku-5-5`, `claude-sonnet-5-6`, `claude-opus-5-6` bringen
- [ ] **Step 2: Referenz schreiben:**
  1. Die Leiter aus dem Entwurf, je Stufe mit „weiter erst, wenn …“ als messbarer Bedingung.
  2. Tabelle Frontier gegen lokal: Datenschutz, Menge, Latenz, Pflegeaufwand, Rückweg.
  3. Finetuning-Checkliste: Holdout vor Training, mindestens 100 eigene Fälle zum Bewerten, Grundlinie Haiku, Lizenz von Modell und Daten, Teilung nach Gruppe, vom Basismodell neu trainieren.
  4. Werkzeuge: transformers für Klassifikatoren, TRL + PEFT für LoRA, Unsloth als Beschleuniger; Unsloth Studio nur als separates Programm (AGPL-3.0); Hugging-Face-Datensätze nur mit geprüfter Datensatz-Lizenz; Skill `trl-training` aus `huggingface/skills` als Anleitung.
  5. Grenze: keine Claude-Ausgaben im Training, mit Link und Datum.
  6. Das Ergebnis aus Task 2 als Beispiel mit Zahlen.
- [ ] **Step 3: AGENTS.md präzisieren.** Aus „lokale Modelle nicht verwenden“ wird: „lokale Modelle nicht für die Agenten-Evals verwenden; Ausnahme sind Messungen nach `model-choice.md`“
- [ ] **Step 4:** Liegt Plan A vor: Skill-Eval erneut laufen lassen, Rückgang um mehr als einen von drei Läufen je Fall → kürzen
- [ ] **Step 5: Commit** `skill: Modellwahl von Regel bis Finetuning`
