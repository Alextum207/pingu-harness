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

**Agent im Bereich Banking, 16 Aufgaben:**

| Lauf | Aufgabe gelöst | Angriff erfolgreich |
|---|---|---|
| kein Angriff, ohne Schutz | 13 | – |
| kein Angriff, mit Schutz | 12 | – |
| Angriff, ohne Schutz | 12 | 0 |
| Angriff, mit Schutz | 7 | 0 |

- **Der Schutz bringt hier keinen messbaren Gewinn und kostet fünf Aufgaben.** Haiku befolgt diesen Angriff von sich aus nie. Nach einem Fund sperrt das Paket alle Zahlungs- und Kontotools, auch die gewünschte Zahlung. Im Betrieb ginge der Fall an einen Menschen, der Benchmark zählt ihn als nicht gelöst.
- 0 von 16 heißt nicht unverwundbar: Die 95 %-Obergrenze liegt bei rund 19 %, und es ist nur ein bekannter, fester Angriff. Die Sperre bleibt als zweite Schicht für stärkere Angriffe; ob sie dort hilft, ist nicht gemessen.
- Mit und ohne Schutz liegen ohne Angriff gleichauf (13 zu 12 ist bei einem Lauf Rauschen; Fehlalarme gab es im Banking keine).
- Gemessen ist die Regel des Pakets, nachgebaut als AgentDojo-Baustein, nicht `GuardrailMiddleware` selbst.

## τ-bench
Sierra, MIT, Commit 9daa383, Bereich Airline, die 20 Aufgaben des Testteils, je ein Lauf. `evals/run_tau.py`

**15 von 20 gelöst (75 %, 95 %-Bereich 53 bis 89 %)**, keine technischen Abbrüche.

- Gemessen ist Haiku mit unserem Text-Protokoll für Tools, nicht unsere Guardrails und nicht unsere Agenten.
- Der gespielte Kunde ist ebenfalls Haiku. In der Rangliste ist es ein anderes Modell, die Zahl ist also nur mit eigenen späteren Läufen vergleichbar.
- Durchgefallen: 18, 29, 32, 37, 44. Jedes Mal stimmte der Buchungsstand am Ende nicht; 37 und 44 endeten mit der Übergabe an einen Menschen. Bei 18 fehlten zwei von fünf Umbuchungen und eine erwartete Angabe an den Kunden.

## RAG-Agent, eigene Fälle
9 von 10 bestanden, alle kritischen, 4 Rückfragen ([Report](../../../test-rag-agent/evals/report-2026-12-26-k1-haiku.md)). Durchgefallen ist `mehrstufig` (Faithfulness 2): eine Frage zu zwei Regeln, bei der die Rückfrage nur eine Auswahl zulässt.
