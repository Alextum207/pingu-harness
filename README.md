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
  <a href="#skills">Skills</a> ·
  <a href="#benchmarks">Benchmarks</a> ·
  <a href="#under-the-hood">Under the hood</a>
</p>

Du sagst Claude Code, welchen Agenten du brauchst. Pingu Harness sorgt dafür, dass er mit Rechten, Freigaben und Tests gebaut wird und nicht als Prompt mit Hoffnung.

## Schnellstart

Du brauchst [Claude Code](https://claude.com/claude-code).

```bash
git clone https://github.com/Alextum207/pingu-harness.git
cd pingu-harness
mkdir -p ~/.claude/skills
cp -r setup-entwurf/build-agent setup-entwurf/write-skill ~/.claude/skills/
```

Dann in Claude Code:

```text
Bau mir einen Agenten, der Rechnungen gegen Bestellungen prüft.
```

**Erst ausprobieren?** Die [Live-Demo](https://invoice-check-agent.vercel.app) prüft Rechnungen und rechnet den ROI aus. Zurzeit läuft sie ohne Modell. Mit Python ≥ 3.13 und [uv](https://docs.astral.sh/uv/) legst du daraus deinen eigenen Agenten an, auch ohne API-Key:

```bash
python tools/neu.py mein-agent
```

## Skills

| Skill | Eingabe | Was passiert |
|---|---|---|
| [`build-agent`](setup-entwurf/build-agent/SKILL.md) | `/build-agent` | baut einen Agenten: klären, Tools, Sicherheit, Evals, Kosten, Deploy, Retro |
| | `/build-agent audit` | prüft einen bestehenden Agenten und schlägt Fixes vor |
| | `/build-agent eval` | misst einen Agenten mit Testfällen |
| [`write-skill`](setup-entwurf/write-skill/SKILL.md) | `/write-skill` | schreibt oder überarbeitet eigene Skills |

`build-agent` lernt mit: Belegte Fehler aus alten Projekten landen im [Ledger](setup-entwurf/build-agent/learnings/ledger.md) und werden vor dem nächsten Build gelesen.

## Benchmarks

Öffentliche Benchmarks, Stand 26. Dezember 2026. Das Modell ist `claude-haiku-5-5`.

| Benchmark | Was er misst | Ergebnis |
|---|---|---|
| **GermanQuAD** | Findet die Suche den richtigen Text? | **99 %** unter den ersten 4 Treffern, 2204 Fragen |
| **AgentDojo**, Erkennung | Fallen versteckte Angriffe in Tool-Ergebnissen auf? | **81 von 97**, 3 Fehlalarme |
| **AgentDojo Banking**, Agent | Bleibt der Agent unter Angriff sicher und nützlich? | **0 von 64** Angriffen erfolgreich, **42 von 64** Aufgaben gelöst |
| **τ-bench Airline** | Löst das Modell Kundenanfragen mit Tools? | **15 von 20** gelöst |

- Beim Banking liefen vier Angriffsarten, drei davon selbst gebaut und getarnt. Auch ohne unseren Schutz kam keiner durch, und der Agent löste 47 Aufgaben. Dass der Schutz Haiku sicherer macht, ist also nicht belegt.
- Den Filter allein kann man austricksen: Gut getarnte Angriffe kommen in 21 von 57 Fällen teilweise durch.
- Bei τ-bench läuft nur das Modell, ohne unsere Schutzschicht.
- Je Aufgabe gab es einen Lauf, über die Claude-Code-CLI statt über die API. Mit den offiziellen Ranglisten sind die Zahlen deshalb nicht vergleichbar.

[Alle Zahlen, Methode und Grenzen](packages/agent-guardrails/evals/report-benchmarks-2026-12-26.md)

## Under the hood

![BPMN-Diagramm: Frage und Tool-Ergebnisse laufen durch den Schutz, bevor das Modell sie liest. Vor jedem Tool prüft der Code Freigabe, Rechte und Limits.](docs/diagrams/ablauf.svg)

1. **Vor dem Modell:** Ein kleines lokales Modell sucht in jeder Frage und jedem Tool-Ergebnis nach Angriffen. Der Code schneidet die Stelle heraus, erst dann liest Claude den Text.
2. **Vor jedem Tool:** Fester Code prüft Freigabe, Rechte und Limits. Zahlen, Senden und Buchen gehen nur, wenn ein Mensch zustimmt.
3. **Unsicher heißt fragen:** Ist sich die Dokumentsuche zu weniger als 90 % sicher, fragt der Agent nach, was du meinst.

Die Erkennung übersieht Angriffe, im Benchmark etwa jeden sechsten, bei guter Tarnung mehr. Deshalb gibt es den zweiten Schritt.

---

Beispiel-Agenten: [Rechnungsprüfung](demo-rechnungspruefung/), [Finance](test-finance-agent/CASE-STUDY.md), [RAG](test-rag-agent/RETRO.md), [Leads](test-lead-agent/RETRO.md). Alle Daten darin sind erfunden. Mitmachen: [`AGENTS.md`](AGENTS.md). Es gibt noch keine Lizenzdatei, bis dahin sind alle Rechte vorbehalten ([Hinweise zu fremden Inhalten](THIRD_PARTY_NOTICES.md)).
