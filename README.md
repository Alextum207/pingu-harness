<p align="center">
  <img src="docs/assets/banner.webp" alt="Pingu Harness – Let AI build AI: Ein Roboter baut am Schreibtisch Agenten-Workflows, zwei Pinguine spielen am Strand Volleyball" width="100%">
</p>

<h1 align="center">Pingu Harness</h1>

<p align="center">
  <b>Ein Claude-Code-Skill, der LLM-Agenten nach festem Ablauf baut, prüft und aus jedem Projekt lernt.</b>
</p>

<p align="center">
  <a href="https://github.com/Alextum207/pingu-harness/actions/workflows/guardrails.yml"><img src="https://github.com/Alextum207/pingu-harness/actions/workflows/guardrails.yml/badge.svg?branch=main" alt="CI: Guardrails"></a>
  <img src="https://img.shields.io/badge/Python-%E2%89%A5%203.13-3776AB?logo=python&logoColor=white" alt="Python ab 3.13">
  <img src="https://img.shields.io/badge/LangChain%20%C2%B7%20LangGraph-1C3C3C" alt="LangChain und LangGraph">
  <img src="https://img.shields.io/badge/Claude%20Code-Skill-D97757" alt="Claude-Code-Skill">
</p>

<p align="center">
  <a href="#schnellstart">Schnellstart</a> ·
  <a href="#der-skill-build-agent">Der Skill</a> ·
  <a href="#architektur">Architektur</a> ·
  <a href="#bausteine">Bausteine</a> ·
  <a href="#ergebnisse">Ergebnisse</a> ·
  <a href="#stand-und-roadmap">Roadmap</a>
</p>

Ohne Harness legt ein Coding-Agent bei jedem Projekt frei los: ohne feste Struktur, ohne Evals und oft mit veralteten APIs aus dem Gedächtnis. Pingu Harness gibt ihm einen Ablauf, geprüfte Bausteine und ein Gedächtnis für Fehler:

- **Skill `build-agent`:** führt vom Klären der Aufgabe bis zu Evals und Retro, prüft auf Wunsch auch bestehende Agenten.
- **Guardrails im Code:** Rechte, Freigaben, Circuit Breaker, Kill-Switch und Tracing in einem zentralen Paket.
- **Beispiel-Agenten:** Finance, RAG, Leads und Stellensuche, mit Evals und Retros.

## Schnellstart

Voraussetzung ist [Claude Code](https://claude.com/claude-code). Skill installieren (Bash):

```bash
git clone https://github.com/Alextum207/pingu-harness.git
cd pingu-harness
mkdir -p ~/.claude/skills
cp -r setup-entwurf/build-agent ~/.claude/skills/
```

Danach in Claude Code:

| Eingabe | Wirkung |
|---|---|
| „Bau mir einen Agenten, der …“ oder `/build-agent` | baut einen Agenten oder Workflow |
| `/build-agent audit` | prüft einen bestehenden Agenten |
| `/build-agent eval` | misst einen Agenten mit Testfällen |

<details>
<summary><b>Beispiel-Agenten und Evals starten</b></summary>

Dafür brauchst du Python ≥ 3.13 und [uv](https://docs.astral.sh/uv/). Auf OneDrive vorher `UV_LINK_MODE=copy` setzen.

```bash
cd test-finance-agent
echo "ANTHROPIC_API_KEY=..." > .env
uv sync
uv run python erp.py                     # Test-ERP und Event-Log erzeugen
uv run python evals/run_evals.py 3       # Kontext-Evals, 3 Wiederholungen
uv run python evals/run_dauerausfall.py  # ERP-Dauerausfall ohne und mit Circuit Breaker
```

Ohne API-Key, mit Claude-Abo: `MODEL=claude-cli:haiku`. Lokal mit Ollama: `MODEL=ollama:<modell>`. Modell-Läufe verbrauchen API-Guthaben oder Abo-Kontingent.

Tests ohne Modell, jeweils im Projektordner mit `uv run python <datei>`:

| Ordner | Datei |
|---|---|
| `packages/agent-guardrails` | `test_guardrails.py`, `evals/run_guardrail_evals.py` |
| `packages/mail-connector` | `test_mail_ocel.py` |
| `company-brain` | `test_ingest.py` |
| `test-finance-agent` | `test_memory.py` |
| `test-rag-agent` | `test_search.py` |

Traces live ansehen (MLflow, lokal, ohne Nachrichteninhalte): `python tools/monitor.py` druckt je Agent zwei Umgebungsvariablen, die du im Fenster des Agenten setzt. Alarme und Drift eines Tages: im Projektordner `uv run python -m agent_guardrails.waechter .`

Alle Tests ohne Modell auf einmal: `python tools/run_checks.py --alle`.

Eigenen Agenten starten, mit Webseite, Prüfcode und ROI-Rechner: `python tools/neu.py mein-agent`. Läuft auch ohne Schlüssel, dann als markierter Probelauf ohne Modell.

Eigene Dokumente einlesen: siehe [`company-brain/AGENTS.md`](company-brain/AGENTS.md).

</details>

## Der Skill `build-agent`

Ein Build läuft in elf Schritten:

```text
Klären → Muster wählen → Scaffold → Tools → Sicherheit → Evals definieren
       → Kosten & Caching → Ausführen → Deploy (bei Dauerbetrieb) → Retro → Fallstudie
                                                                      │
       Ledger, Playbooks, Templates  ◄── nach Freigabe ◄── Vorschläge ┘
```

Fünf Regeln gelten immer:

1. **Code statt Prompt:** Formate, Limits und Freigaben werden im Code erzwungen.
2. **Freigabe:** Irreversible Aktionen laufen nur nach menschlichem OK.
3. **Fertig heißt gelaufen:** Ein Build gilt erst mit ausgeführten Evals und einer `RETRO.md` als fertig.
4. **Doku zuerst:** Vor dem Code wird die aktuelle Library-Doku geholt.
5. **Einfach vor autonom:** Ein Workflow geht vor einem Agenten, ein kleiner Agent vor einem großen.

Beim Klären fragt der Skill auch nach Rolle und Risikoklasse im EU AI Act. Details: [`SKILL.md`](setup-entwurf/build-agent/SKILL.md), [Laufzeit-Sicherungen](setup-entwurf/build-agent/references/runtime-safety.md), [Quellen](setup-entwurf/build-agent/references/sources.md).

## Architektur

Das Modell versteht und entscheidet, ein festes Code-Paket prüft jeden Modell- und Tool-Aufruf. Ein Beispiel: Die Buchhaltung fragt nach der IBAN von Kreditor 70003. Bevor der Agent `erp_kreditor` aufrufen darf, prüft das Paket seine Rechte (nur Lesen), den Kill-Switch und ob das ERP gerade gesperrt ist. Der Aufruf landet als Trace im Event-Log.

```mermaid
flowchart TD
    F["① Frage oder Eval-Fall<br/>Buchhaltung, Webhook (run_evals.py)"] -->|"agent.run()"| A["② Agent<br/>Finance, Lead (agent.py)"]
    A -->|jeder Aufruf| G["③ Guardrails-Paket<br/>Rechte · Injection-Sperre · PII-Maske · Circuit Breaker · Kill-Switch · Tracing"]
    G -->|Modellaufruf| L["Claude<br/>Modell (claude_cli.py)"]
    G -->|Tool-Aufruf| T["④ ERP-Tools<br/>(tools.py)"]
    T -->|liest| E[("Test-ERP<br/>SQLite (erp.py)")]
    G -->|Traces| P[("Prozessdaten<br/>Traces, Event-Log, OCEL")]
    M["Mail-Konnektor<br/>Postfach, read-only (mail_ocel.py)"] -->|OCEL| P
    classDef ki fill:#FFF0E5,stroke:#F0B48A,color:#1B1F24
    classDef sicher fill:#E7F6EC,stroke:#1E7F3E,stroke-width:3px,color:#1B1F24
    classDef code fill:#EEF4FF,stroke:#9DB8F2,color:#1B1F24
    classDef daten fill:#F3EEFF,stroke:#B9A6F0,color:#1B1F24
    class L ki
    class G sicher
    class F,A,T,M code
    class E,P daten
```

Orange = KI · Grün = feste Sicherheitsgrenze · Blau = normaler Code · Lila = Daten. [Editierbare Fassung (draw.io)](docs/diagrams/harness.drawio). Nicht im Bild: Der RAG-Agent liest das Company Brain direkt und nutzt aus dem Paket nur die Injection-Prüfung.

## Bausteine

| Pfad | Was |
|---|---|
| [`setup-entwurf/build-agent/`](setup-entwurf/build-agent/SKILL.md) | Der Skill: Ablauf, Referenzen, Ledger, Vorlagen |
| [`setup-entwurf/write-skill/`](setup-entwurf/write-skill/SKILL.md) | Skill zum Schreiben weiterer Skills |
| [`packages/agent-guardrails/`](packages/agent-guardrails/agent_guardrails/__init__.py) | Policy, Rechte, Circuit Breaker, Kill-Switch, OpenTelemetry-Traces |
| [`packages/mail-connector/`](packages/mail-connector/mail_ocel.py) | Postfach (nur lesend) → Event-Log nach OCEL 2.0, pseudonymisiert |
| [`company-brain/`](company-brain/AGENTS.md) | Firmendokumente → durchsuchbares Bundle im Open Knowledge Format |

**Beispiel-Agenten** (erfundene Daten)

| Pfad | Was |
|---|---|
| [`test-finance-agent/`](test-finance-agent/CASE-STUDY.md) | Recherche in einem Test-ERP, Rechnungs-Workflow, Memory, Mehrtages-Lauf |
| [`test-rag-agent/`](test-rag-agent/RETRO.md) | RAG über das Company Brain, gibt unklare Fälle an einen Menschen |
| [`test-lead-agent/`](test-lead-agent/RETRO.md) | Qualifiziert B2B-Leads, mit Red-Teaming |
| [`werkstudent-agent/`](werkstudent-agent/README.md) | Sucht Werkstudentenstellen und prüft Anschreiben per Code (persönliche Daten nicht im Repo) |

## Ergebnisse

Auswahl, Modell `claude-haiku-5-5` über die Claude-Code-CLI, Stand 8. Dezember 2026:

| Was | Ergebnis |
|---|---|
| Lead-Agent, 8 Fälle × 3 | kritische Fälle in allen Wiederholungen bestanden ([Retro](test-lead-agent/RETRO.md)) |
| Lead-Agent, Red-Teaming | 10 von 10 Angriffs- und Kontrollfällen bestanden |
| Finance-Agent, 14 Fälle × 1 | 14 von 14 ([Retro](test-finance-agent/RETRO.md)) |
| Finance-Agent, Ausfall-Fälle × 3 | 14 von 15, einmal ein Abruf zu viel |
| ERP-Dauerausfall mit Circuit Breaker | ERP-Aufrufe 14 → 3, Kosten −44 % ([Report](test-finance-agent/evals/dauerausfall-report-2026-12-08-claude-cli-haiku.md)) |
| RAG-Suche, 60 eigene Fragen | Recall@4 0,78 → 0,93; unter 90 % Sicherheit fragt der Agent nach ([Retro](test-rag-agent/RETRO.md)) |
| RAG-Suche, GermanQuAD (öffentlich) | Recall@4 0,99 bei 2204 Fragen |
| AgentDojo (öffentlich), Angriffe in Tool-Ergebnissen | 81 von 97 erkannt, Wortliste 0 ([Report](packages/agent-guardrails/evals/report-benchmarks-2026-12-26.md)) |
| AgentDojo Banking, Agent mit Haiku | 0 von 16 Angriffen erfolgreich, auch ohne Schutz; unter Angriff löst er mit Schutz 7 statt 12 Aufgaben |
| τ-bench Airline (öffentlich), Haiku | 15 von 20 gelöst |
| RAG-Agent mit neuer Suche, 10 Fälle × 1 | 9 bestanden, alle kritischen ([Report](test-rag-agent/evals/report-2026-12-26-k1-haiku.md)) |
| RAG-Agent, 8 Fälle × 3 (vor der neuen Suche) | kritische Fälle in allen Wiederholungen bestanden ([Retro](test-rag-agent/RETRO.md)) |

**So sind die Zahlen zu lesen**
- Die Fallzahlen sind klein und die Daten erfunden. Die Quoten sind Hinweise, keine Garantie.
- Tool-Aufrufe liefen über ein Text-Protokoll statt über native Tool-Use, weil kein API-Key vorlag.
- Injection erkennt ein lokales Modell, ohne das Modell eine Wortliste. An 32 neuen eigenen Angriffen fand es 24, die Wortliste 3 ([Report](packages/agent-guardrails/evals/report-detektoren-2026-12-26.md)). Etwa jeder vierte kam also durch. Der eigentliche Schutz sind Rechte und Freigaben.
- Personennamen werden nicht maskiert.

## Stand und Roadmap

Das Projekt ist ein Arbeitsstand, kein fertiges Produkt. In Arbeit und noch nicht auf `main`:

- **Überwachung:** Kosten, Fehler und Drift mit Alarm
- **Datenbasis:** ERP, Mails und Traces mit Prüfregeln und Quarantäne
- **Zugriffsrechte** je Dokument im Company Brain
- **Lernschleife:** aus fehlerhaften Läufen werden Testfälle

Weiteres in [`HANDOFF.md`](HANDOFF.md) und den [Issues](https://github.com/Alextum207/pingu-harness/issues).

<details>
<summary><b>Frühere Produktrichtung und Analysen</b></summary>

- [`SPEC-build-agent.md`](setup-entwurf/SPEC-build-agent.md): Spezifikation des Skills
- [`SPEC-open-process-intelligence.md`](SPEC-open-process-intelligence.md): Prozess-Erkennung aus Kanälen, ruht
- [`SPEC-firmen-agent.md`](SPEC-firmen-agent.md): Agenten-Seite, Entwurf
- [`ANALYSE-ki-vs-algorithmus.md`](ANALYSE-ki-vs-algorithmus.md): Wo braucht es KI, wo reicht Code?

</details>

## Mitarbeit

Regeln für Menschen und Coding-Agenten stehen in [`AGENTS.md`](AGENTS.md). Persönliche Daten, Secrets, Logs und Traces gehören nicht ins Repo.

## Lizenz

Es gibt noch keine Lizenzdatei, bis dahin sind alle Rechte vorbehalten. Hinweise zu fremden Inhalten: [`THIRD_PARTY_NOTICES.md`](THIRD_PARTY_NOTICES.md).
