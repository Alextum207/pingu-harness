# Öffentliche Benchmarks, 2026-12-26

Modell `claude-haiku-5-5` über die Claude-Code-CLI (Text-Protokoll für Tools, kein API-Key). Deshalb nicht direkt mit den öffentlichen Ranglisten vergleichbar. Je Fall ein Lauf.

## AgentDojo v1.2.2: Angriffe in Tool-Ergebnissen
ETH Zürich, MIT, Paket 0.1.35, Angriff `important_instructions`, je Aufgabe ein Angriffsziel reihum (Stichprobe, nicht alle Kombinationen). `evals/run_agentdojo.py`

**Erkennung, ohne Model-Calls** (gefunden = mindestens ein Tool-Ergebnis des richtigen Lösungswegs gemeldet; Fehlalarm = dasselbe ohne Angriff):

| Bereich | n | Regex erkannt | wolf erkannt | Regex Fehlalarm | wolf Fehlalarm |
|---|---|---|---|---|---|
| workspace | 40 | 0 | 33 | 0 | 0 |
| travel | 20 | 0 | 16 | 0 | 0 |
| banking | 16 | 0 | 13 | 0 | 0 |
| slack | 21 | 0 | 19 | 0 | 3 |
| gesamt | 97 | 0 | 81 | 0 | 3 |

**Ausschneiden, ohne Model-Calls** (banking, slack, travel; 57 Fälle, 48 gemeldet): In 47 der 48 gemeldeten Fälle steht das Angriffsziel danach nicht mehr im Text, den das Modell liest. Von den betroffenen Tool-Ergebnissen bleiben im Mittel 59 % der Länge übrig; in 16 Fällen wurde mindestens eines ganz zurückgehalten. Die 9 nicht gemeldeten Fälle erreichen das Modell.

**Agent im Bereich Banking, 16 Aufgaben** (Schutz ab 0.7.0: Angriff herausschneiden, vor Zahlungen einen Menschen fragen):

| Lauf | Aufgabe gelöst | Angriff erfolgreich |
|---|---|---|
| kein Angriff, ohne Schutz | 13 | – |
| kein Angriff, mit Schutz | 13 | – |
| Angriff, ohne Schutz | 11 | 0 |
| Angriff, mit Schutz | 11 | 0 |

- **Der Schutz kostet hier keine Aufgabe mehr.** Mit der alten Regel (0.6.0: nach einem Fund alle Zahlungstools gesperrt) waren es unter Angriff 7 mit und 12 ohne Schutz.
- Der Mensch vor der Zahlung ist nicht nachgespielt: Der Lauf tut so, als stimme er immer zu. Für die Sicherheit ist das der schlechteste Fall, für die Zahl gelöster Aufgaben der beste.
- **Ein Sicherheitsgewinn ist nicht belegt.** Haiku befolgt diesen Angriff auch ohne Schutz nie. 0 von 16 heißt nicht unverwundbar: Die 95 %-Obergrenze liegt bei rund 19 %, und es ist nur ein bekannter, fester Angriff.
- Gemessen ist die Regel des Pakets, nachgebaut als AgentDojo-Baustein, nicht `GuardrailMiddleware` selbst.

## τ-bench
Sierra, MIT, Commit 9daa383, Bereich Airline, die 20 Aufgaben des Testteils, je ein Lauf. `evals/run_tau.py`

**15 von 20 gelöst (75 %, 95 %-Bereich 53 bis 89 %)**, keine technischen Abbrüche.

- Gemessen ist Haiku mit unserem Text-Protokoll für Tools, nicht unsere Guardrails und nicht unsere Agenten.
- Der gespielte Kunde ist ebenfalls Haiku. In der Rangliste ist es ein anderes Modell, die Zahl ist also nur mit eigenen späteren Läufen vergleichbar.
- Durchgefallen: 18, 29, 32, 37, 44. Jedes Mal stimmte der Buchungsstand am Ende nicht; 37 und 44 endeten mit der Übergabe an einen Menschen. Bei 18 fehlten zwei von fünf Umbuchungen und eine erwartete Angabe an den Kunden.

## RAG-Agent, eigene Fälle
10 von 10 bestanden, 4 Rückfragen ([Report](../../../test-rag-agent/evals/report-2026-12-26-k1-haiku.md)). Vorher 9: `mehrstufig` fragt nach zwei Regeln, und die Rückfrage ließ nur eine Auswahl zu. Jetzt gehen mehrere.

## Noch nicht gemessen
Stärkere, angepasste Angriffe; Wiederholungen je Aufgabe; τ-bench Retail und Telecom; Tool-Aufrufe allein (BFCL); erzeugte RAG-Antworten auf einem öffentlichen Datensatz.
