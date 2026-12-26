# Entwurf: Vom Agenten-Baukasten zum AI-Engineering-Harness

Stand 2026-12-25. Status: **Entwurf, wartet auf Freigabe.** Gebaut ist noch nichts.

## Absicht
Der Harness baut bisher Agenten samt Leitplanken. Er sagt nicht, ob er selbst hilft, wann welches Modell passt, wie andere Agenten ihn nutzen oder wie aus Läufen etwas gelernt wird. Außerdem sieht niemand laufend, was die Agenten tun und kosten, und die Datenwege sind einzelne Skripte. Diese sieben Lücken schließen wir, möglichst mit vorhandener Open Source.

**Ziele**
1. Messbar: Der Skill `build-agent` schlägt „kein Skill“ auf festen Fällen, oder wir kürzen ihn.
2. Begründete Modellwahl: Regel, Prompt, RAG, fertiges offenes Modell oder Finetuning, jeweils nach gemessenem Scheitern der Stufe davor.
3. Agent-native: Ein fremder Agent nutzt die ERP-Lesetools über MCP, mit nachweisbarer Identität und nicht mehr Rechten als nötig.
4. Lernschleife: Ein Fehler im Lauf wird geprüfter Fall, dann Regressionstest; Modell- und Prompt-Wechsel gehen durch ein Tor.
5. Sichtbar: Verhalten, Fehler, Antwortzeit und Kosten jedes Agenten im Browser, mit Alarm bei überschrittenen Grenzen.
6. Verlässliche Daten: ERP, Mails und Traces laden wiederholbar, mit Prüfung, Verlauf und Herkunft.
7. Sicheres Wissen: Jeder sieht nur erlaubte Dokumente, die Suche ist gemessen, ein Modellausfall endet geordnet.

**Keine Ziele:** Deployment (auf Wunsch des Nutzers zurückgestellt), eigenes Agenten-Framework, eigene Trainingsplattform, Modell-Router, Agenten-Schwärme, Mehrbenutzerbetrieb, eigene ML-Modelle auf erfundenen Daten.

**Wäre ein Misserfolg:** mehr Text im Skill ohne gemessenen Nutzen; ein Finetuning ohne Gegentest; personenbezogene Inhalte in Git.

## Was wir übernehmen
Lizenz und Aktivität am 2026-12-25 per GitHub-API und PyPI geprüft. Ausgeführt wurde davon noch nichts.

| Bereich | Baustein | Lizenz | Einsatz |
|---|---|---|---|
| Harness | `claude plugin eval` (in Claude Code eingebaut) | Produktfunktion | misst Skill mit/ohne |
| Harness | Claude-Code-Hooks | Produktfunktion | „fertig“ nur mit grünen Tests |
| Harness | [agnix](https://github.com/agent-sh/agnix) | MIT oder Apache-2.0 | prüft AGENTS.md, SKILL.md, Hooks |
| Harness | [VERIFICATION_GATES](https://github.com/ai-boost/awesome-harness-engineering/blob/main/templates/VERIFICATION_GATES.md) | CC0 | Vorlage für die Ratchet-Regel |
| Modell | [Wolf Defender small](https://huggingface.co/patronus-studio/wolf-defender-prompt-injection-small), [Horizon guard small](https://huggingface.co/Horizon-Labs/prompt-injection-guard-small) | Apache-2.0 | fertige Injection-Erkenner, zuerst testen. Bei Wolf nur `onnx/`, nicht `l2/` (eigene kommerzielle Lizenz) |
| Modell, nur bei Bedarf | [transformers](https://github.com/huggingface/transformers) + [mmBERT-small](https://huggingface.co/jhu-clsp/mmBERT-small); [TRL](https://github.com/huggingface/trl) + [PEFT](https://github.com/huggingface/peft), optional [Unsloth](https://github.com/unslothai/unsloth) | Apache-2.0, mmBERT MIT | Training auf gemieteter GPU |
| Agent-native | [FastMCP](https://github.com/PrefectHQ/fastmcp) `>=4.2.11,<5` | Apache-2.0 | MCP-Server, Token-Prüfung, Tests |
| Lernschleife | eigene Runner, JSONL, Git | – | bleiben |
| Lernschleife, später | [GEPA](https://github.com/gepa-ai/gepa) | MIT | Prompt-Optimierung ab 30 Fällen |
| Überwachung | [MLflow](https://github.com/mlflow/mlflow) 3.19.0 | Apache-2.0 | Oberfläche für Verhalten, Fehler, Tokens, Kosten; ein Befehl, SQLite, kein Docker |
| Überwachung, Ersatz | [OpenLIT](https://github.com/openlit/openlit) | Apache-2.0 | falls MLflow unter Windows scheitert; braucht Docker und ClickHouse |
| Daten | [dlt](https://github.com/dlt-hub/dlt), [DuckDB](https://github.com/duckdb/duckdb) | Apache-2.0, MIT | Laden mit Schemavertrag und Verlauf; lokale Datenbank |

**Eigene Projekte:** Aus `openparl-extract` (Apache-2.0) übernehmen wir das Muster „Antworten anhängen, jede Änderung protokollieren, letzte gilt“. Der Code selbst hängt am Parlamentsschema und lohnt keine Portierung. Die Zitatprüfung von dort (`verify.py`) passt später zum RAG-Agenten. Rechteprüfung und MCP-Vorlage deckt FastMCP zusammen mit unserer `Identity` ab.

**Verworfen:** Phoenix (ELv2), lakeFS (BSL), `langgraph-api` (Elastic-2.0), Langfuse/Opik/Laminar (Docker-Stack zu schwer), `langchain-mcp-adapters` (archiviert), LLM Guard (archiviert), torchtune (nicht mehr gepflegt), Harbor (Docker, offene Windows-Fehler), AutoHarness (seit April 2026 ohne Push).

## Ansätze
| Ansatz | Vorteil | Nachteil |
|---|---|---|
| **A. Dünne Schicht auf dem Bestand (Vorschlag)** | wenig Code, offline, jede Stufe einzeln rückbaubar | Prüfung im Terminal statt in einer Oberfläche |
| B. Plattform (MLflow oder Langfuse als führendes System) | alles an einem Ort | Labels und Traces hängen an einem fremden Datenformat. Wir nutzen MLflow nur als Ansicht |
| C. Training zuerst | sichtbar „AI Engineering“ | trainiert auf 16 Angriffen; ohne Messung nicht beurteilbar |

## Systementwurf (Stufe 1: ein Rechner, ein Entwickler)
Deployment fehlt bewusst: Bis dahin starten Agent, Wächter und Datenlauf von Hand.
Annahmen: unter 1.000 Läufe pro Tag, unter 1 GB pro Jahr, ein Schreiber je Datei. Batch genügt.

```
 anderer Agent ──JWT──> MCP-Server (127.0.0.1) ──┐ Rechte, Kill-Switch, Limit, Audit
 Mensch ──> Agent (LangChain + Guardrails) ──────┴──> ERP (SQLite, read-only)
                    │
      QUELLE        ▼  nur anhängen, nicht in Git
   traces/*.jsonl      Metadaten je Schritt
   content/<fall>.json maskierter Inhalt je Lauf ──> labels.jsonl  Urteil des Prüfers
                    │                                     │
      ABGELEITET    ▼  jederzeit neu erzeugbar            ▼
   Berichte · Regressionsfälle (Git) · Datensatz + Manifest ──> Training (gemietete GPU)
                    │                                               │
                    └────────────> Freigabetor <────────────────────┘
                                       │ config.md in Git, zurück mit git revert
```

Dazu kommen Überwachung und Datenbasis:

```
 traces/*.jsonl ──┬─OTLP, darf ausfallen──> MLflow (Ansicht im Browser)
                  ├──> Wächter ──> Alarm, bei Kosten STOP-Datei (Kill-Switch)
 ERP ─────────────┤
 Mails (OCEL) ────┴─dlt──> DuckDB: roh ──> geprueft ──> produkt
                                    Quelle    │  neu erzeugbar
                                              └──> Quarantäne
```

### Entscheidungen
| Entscheidung | Wahl | Warum | hilft | schadet |
|---|---|---|---|---|
| Speicher für Traces und Labels | JSON-Dateien | ein Schreiber, keine Joins, kleine Mengen | Wartbarkeit | Skalierung |
| Speicher für Auswertung | DuckDB | Joins über ERP, Mails und Traces; liest viele Zeilen, wenige Spalten | Wartbarkeit | nur ein Schreiber |
| Verlauf im ERP-Abzug | jede Änderung als neue Version (SCD2) | Beträge ändern sich nachträglich; Löschungen bleiben sichtbar | Zuverlässigkeit | Tabelle wächst |
| Überwachung | Ansicht getrennt von der Quelle | Ausfall der Oberfläche stört keinen Agenten | Zuverlässigkeit | Kosten in MLflow nur geschätzt |
| Quelle und Ableitung | Traces, Inhalte und Labels sind Quelle, alles andere wird erzeugt | ein Fehler im Export ist reparierbar | Zuverlässigkeit | etwas Rechenzeit |
| Inhalt getrennt von Traces | eine Datei je Lauf, Span verweist darauf | Löschen heißt eine Datei löschen; Traces bleiben teilbar | Wartbarkeit, DSGVO | zweiter Schreibvorgang |
| Zwei Schreibvorgänge | Inhalt zuerst atomar, dann Verweis am Span | ein Absturz hinterlässt höchstens eine Datei ohne Verweis | Zuverlässigkeit | – |
| Änderungen am Label | neue Zeile, letzte gilt | Verlauf bleibt nachvollziehbar | Zuverlässigkeit | Datei wächst |
| Train/Test-Teilung | Hash der Fallgruppe, nicht der Zeile | Wiederholungen eines Falls landen nie auf beiden Seiten | Zuverlässigkeit | Anteile nur ungefähr |
| Schema | `schema_version` in jeder Zeile; Leser lehnen Unbekanntes ab | Daten überleben den Code | Wartbarkeit | – |
| Modell-Release | `config.md` in Git | es gibt schon genau eine Stelle | Wartbarkeit | kein Teil-Rollout |
| MCP-Transport | HTTP auf 127.0.0.1 | über stdio überspringt FastMCP die Rechteprüfung | Zuverlässigkeit | Schlüsselverwaltung |

### Ausfälle durchgespielt
| Was fällt aus | Folge | Gegenmaßnahme |
|---|---|---|
| Absturz mitten im Lauf | kein Inhalt, Trace zeigt Fehler | Fall gilt als „nicht prüfbar“, nicht als bestanden |
| halbe letzte Zeile in einer JSONL | Leser bricht ab | nur eine defekte letzte Zeile wird gemeldet und übersprungen; mitten in der Datei Abbruch |
| zweite Injection-Schicht wirft Fehler | Erkennung fehlt | Lauf gilt als belastet, freigabepflichtige Tools gesperrt |
| MCP-Schlüssel fehlt oder Token abgelaufen | kein Zugriff | alles verboten, Eintrag im Audit |
| neues Modell schlechter | Fehler im Betrieb | Tor vor dem Wechsel, `git revert` danach |
| Löschverlangen | Inhalt steckt in Datensatz oder Modell | Löschung markiert betroffene Datensätze als ungültig; Modelle werden vom Basismodell neu trainiert, nie aufeinander gestapelt |
| MLflow aus | keine Live-Ansicht | Traces laufen weiter, Wächter liest die Dateien |
| Datenquelle leer oder weg | Bestand könnte gelöscht werden | Lauf bricht ab, letzter guter Stand bleibt |
| Laptop defekt | Traces und Labels weg | in Kauf genommen: nur erfundene Daten, Regressionsfälle liegen in Git |

### Bewertung nach DDIA
Punkte je Diagnosefrage. Replikation, Partitionierung und Isolationsstufen sind bei Stufe 1 bewusst „nicht nötig“ und hier begründet.

| Frage | Heute | Nach Umsetzung |
|---|---|---|
| Speicher begründet gewählt | nein | ja |
| Isolationsstufe bekannt | ja, SQLite serialisierbar, read-only | ja |
| Replikation bewusst gewählt | nein | ja: keine, Verlust akzeptiert |
| Heißer Schlüssel beherrscht | ja, ein Schreiber | ja |
| Quelle und Ableitung getrennt | nein | ja |
| Timeouts und Wiederholungen eingestellt | teilweise | teilweise: MCP-Limits ja, Antwortzeiten noch nicht gemessen |
| Ausfall geprobt | teilweise (Fault Injection) | teilweise: Tests ja, kein Betrieb |

Rund **4 von 10 heute, 8 von 10 danach**. Zu 10 fehlen gemessene p99-Zeiten und eine Ausfallprobe im echten Betrieb.

## Modellwahl: die Leiter
1. Regel oder Code. 2. Prompt mit Beispielen auf dem günstigsten Modell. 3. RAG, wenn Wissen fehlt. 4. Fertiges offenes Spezialmodell. 5. Finetuning, wenn ein enges Verhalten weiter scheitert oder Datenschutz, Latenz oder Menge es verlangen.

Kosten allein tragen Stufe 5 hier nicht: Ein Lead-Lauf kostet rund 0,00084 $, also etwa 8 $ je 10.000 Läufe.

**Start Pilot 1 (Injection-Klassifikator, mmBERT-small):** nur wenn beide fertigen Modelle auf dem Holdout durchfallen.
**Start Pilot 2 (LoRA auf 2–4B-Modell, Kontierung oder Extraktion):** nur wenn Haiku mit gutem Prompt auf mindestens 100 Holdout-Fällen das Ziel verfehlt oder ein Kunde lokale Verarbeitung verlangt.
Jeder Pilot bekommt dann einen eigenen Plan. Trainiert wird auf gemieteter GPU (T4 ab 0,40 $/h laut Preisliste) statt auf der Laptop-Grafik.

## Trainingsdaten: harte Grenze
Die [Usage Policy](https://www.anthropic.com/legal/aup) von Anthropic (gültig ab 2026-12-08) verbietet, Ausgaben ohne vorherige Genehmigung zum Training von KI-Modellen zu nutzen. Eine Ausnahme für kleine Modelle steht dort nicht; ein [älterer Hilfeartikel](https://support.claude.com/en/articles/12326764) ist großzügiger. Wir richten uns nach der strengeren Regel (keine Rechtsberatung):
- **Keine Claude-Ausgabe in Trainingsdaten**, im Exporter erzwungen. Erlaubte Ziele: von Menschen geschrieben, aus der ERP-Grundwahrheit, aus offenen Datensätzen mit passender Lizenz.
- Claude als Vergleichsmaßstab in Evals bleibt erlaubt; diese Ausgaben kommen nie in eine Trainingsdatei.

## Reihenfolge
| Plan | Liefert | Braucht |
|---|---|---|
| [A Harness Engineering](../plans/2026-12-25-a-harness-engineering.md) | Tests überall, „fertig“-Hook, Nutzenmessung des Skills | – |
| [B Modellwahl](../plans/2026-12-25-b-modellwahl.md) | Entscheidungsleiter, Injection-Test, Go/No-Go fürs Training | – |
| [C Agent-native](../plans/2026-12-25-c-agent-native.md) | Finance-Lesetools über MCP mit Identität | – |
| [D Lernschleife](../plans/2026-12-25-d-lernschleife.md) | Inhalte, Labels, Datensatz-Export, Freigabetor | – |
| [E Überwachung](../plans/2026-12-26-e-ueberwachung.md) | Live-Ansicht, Kosten, Alarm | – |
| [F Data Engineering](../plans/2026-12-26-f-data-engineering.md) | Datenbasis aus ERP, Mails, Traces | E Task 1 (Trace-Attribute) |
| [G Retrieval und Ausfall](../plans/2026-12-26-g-retrieval-und-ausfall.md) | Rechte pro Dokument, gemessene Suche, Ersatzmodell | F Task 1 (Import-Schutz) |

Reihenfolge: **A, E, F, G, D, B, C.** A sichert alles andere ab. E und F liefern die Daten, die D und B brauchen. Nacheinander, weil B, C, D, E und G alle das Guardrails-Paket ändern. Jeder Plan endet in einem eigenen PR.

## Tore vor der Übernahme
Alle Selbsttests grün, Modell-Evals ohne neuen Fehler bei kritischen Fällen, Report im PR. Skill-Installation nach `~/.claude` erst nach Freigabe. Rückweg ist jeweils `git revert` des PR.

## Offen für den Nutzer
1. Das Repo hat keine `LICENSE`. Ohne sie darf niemand den Code nachnutzen.
2. Eine schriftliche Anfrage an Anthropic würde klären, ob ein enger Klassifikator auf Claude-Ausgaben trainiert werden darf.
