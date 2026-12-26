# Inbox – neue Vorschläge

Hart belegte Regeln holt `tools/gelerntes.py` automatisch ins Ledger, der Rest wartet auf Freigabe (`--fragen`).

Format:
```
- <datum> | kontext: <tag> | projekt: <pfad> | stärke: regel | hinweis
  Erkenntnis: <was> → <Beleg mit n=<fälle>>
  Ziel: ledger | domain | template | reference
```

<!-- Einträge unter dieser Zeile -->
- 2026-11-22 | kontext: evals | projekt: C:/Users/alexa/OneDrive/Dokumente/agent builder harness/test-finance-agent | stärke: regel
  Erkenntnis: `ClearToolUsesEdit` ändert nur die Anfrage ans Modell (`request.override`), nicht den State. Ob verdichtet wurde, sieht man nicht im Ergebnis; zum Messen geleerte Ergebnisse zählen. Fälle, in denen die Verdichtung nicht greift, sind ungültig, nicht bestanden → Quelltext context_editing.py Z. 250–274; im ersten Lauf griff die Verdichtung in 2 von 3 Kontext-Fällen nicht (n=3).
  Ziel: reference (context.md, evals.md, schon eingetragen)
- 2026-11-22 | kontext: allgemein | projekt: C:/Users/alexa/OneDrive/Dokumente/agent builder harness/company-brain | stärke: hinweis
  Erkenntnis: Docling-Standard-OCR ließ bei einem Rechnungsscan den Betrag weg („Betrag:“ ohne Zahl); `force_full_page_ocr = True` fand ihn → n=1, künstlicher Scan.
  Ziel: domain (Finance-Paket: Rechnungsparser)
- 2026-11-22 | kontext: evals | projekt: C:/Users/alexa/OneDrive/Dokumente/agent builder harness/packages/agent-guardrails | stärke: hinweis
  Erkenntnis: Ohne API-Key laufen Evals über die Claude-Code-CLI (`agent_guardrails.claude_cli.chat_model("claude-cli:haiku")`, ~0,004 $/Aufruf mit minimalem System-Prompt, ~3–10 s). Ohne `--system-prompt` schickt die CLI ihren eigenen Prompt mit (1,49 $ für ein Wort). Tool-Calls laufen dort über ein Text-Protokoll, nicht über native Tool-Use → Ergebnisse sind nur bedingt mit API-Läufen vergleichbar.
  Ziel: reference (evals.md)
- 2026-11-22 | kontext: evals | projekt: C:/Users/alexa/OneDrive/Dokumente/agent builder harness/test-finance-agent | stärke: hinweis
  Erkenntnis: Bei Token-Druck hielt `ClearToolUsesEdit` mit `exclude_tools` für Stammdaten den frühen Fakt (IBAN) in 3/3 Läufen, `SummarizationMiddleware` in 2/3; `clear` brauchte ~10.000 statt ~14.700 Tokens pro Aufgabe, dafür 4–9 erneute Abrufe statt 0 (n=3 je Modus, claude-haiku-5-5 über CLI). Lokal (qwen2:7b) 0/3 in beiden Modi, dazu Rekursionsschleifen nach der Zusammenfassung.
  Ziel: reference (context.md)
- 2026-11-22 | kontext: allgemein | projekt: C:/Users/alexa/OneDrive/Dokumente/agent builder harness/test-finance-agent | stärke: regel
  Erkenntnis: Lehnt Code eine Aktion des Modells ab, braucht die Meldung den konkreten Grund und eine erlaubte Korrektur. Pauschal „abgelehnt“ plus Prompt-Regel „nicht wiederholen“ ließ die richtige Memory-Korrektur in 3/3 Läufen verloren gehen; mit „Inhalt enthält Angaben, die nicht im Beleg stehen: 2 %“ und einem erlaubten zweiten Versuch 3/3 bestanden (n=3, dieselben Fälle).
  Ziel: reference (tools.md)
- 2026-11-22 | kontext: allgemein | projekt: C:/Users/alexa/OneDrive/Dokumente/agent builder harness/test-rag-agent | stärke: regel
  Erkenntnis: Längengrenzen (`max_length`) in LLM-Ausgabe-Schemas brechen Läufe ab, sobald das Modell ausführlicher antwortet (RAG: 4 von 24 Läufen ValidationError, Workflow 1 von 36). Grenzen nur, wo die Länge fachlich zählt; Begründungsfelder großzügig.
  Ziel: reference (tools.md)
- 2026-11-22 | kontext: tools | projekt: C:/Users/alexa/OneDrive/Dokumente/agent builder harness/test-lead-agent | stärke: regel
  Erkenntnis: `recursion_limit = max_steps × 3` reicht nicht mehr, sobald Middleware mit `before_agent`/`after_model`-Hooks dazukommt (jeder Hook ist ein Graph-Node): GraphRecursionError bei einem harmlosen Lead. Die echte Grenze setzt `ModelCallLimitMiddleware`; `recursion_limit` nur als Sicherheitsnetz (× 6).
  Ziel: reference (scaffold.md)
- 2026-12-04 | kontext: kosten | projekt: C:/Users/alexa/OneDrive/Dokumente/agent builder harness/test-finance-agent | stärke: regel
  Erkenntnis: Eval-Reports über `claude-cli` zeigten 0,00000 $ pro Lauf, weil Runner und Tracing Tokens × Preis rechneten und der Preis für die CLI auf 0 stand; die echten Kosten lagen in `response_metadata.cost_usd` → Beleg `test-finance-agent/evals/report-2026-11-22-k3-claude-cli-haiku.md` (alle Zeilen 0 $). Eine gemeinsame Funktion `agent_guardrails.cost_usd` für Tracing und Reports.
  Ziel: reference (evals.md, schon eingetragen)
- 2026-12-08 | kontext: tools | projekt: C:/Users/alexa/OneDrive/Dokumente/agent builder harness/packages/agent-guardrails | stärke: regel
  Erkenntnis: `ToolRetryMiddleware` und `ModelRetryMiddleware` wiederholen mit dem Standard-`retry_on` auch unbekannte Exceptions. `retry_on` immer ausdrücklich auf vorübergehende Fehler setzen, nicht idempotente Schreib-Tools ausnehmen → LangChain-Doku „Built-in middleware“ (langchain>=1.3.16), abgerufen 2026-12-08.
  Ziel: reference (runtime-safety.md, schon eingetragen)
- 2026-12-08 | kontext: allgemein | projekt: C:/Users/alexa/OneDrive/Dokumente/agent builder harness/packages/agent-guardrails | stärke: regel
  Erkenntnis: Ein LangGraph-Checkpoint ist kein Undo. Replay ab einem Checkpoint führt LLM-, Tool-Aufrufe und Interrupts erneut aus, `update_state` legt nur einen Zweig an; Wirkung im Fremdsystem bleibt → LangGraph-Doku „Time travel“, abgerufen 2026-12-08. Rückabwicklung braucht Gegenaktionen und Idempotenz.
  Ziel: reference (runtime-safety.md, schon eingetragen)
- 2026-12-08 | kontext: allgemein | projekt: C:/Users/alexa/OneDrive/Dokumente/agent builder harness/setup-entwurf/build-agent | stärke: regel
  Erkenntnis: Code-Beispiele in Referenzen vor dem Eintragen ausführen. Der erste Circuit-Breaker-Entwurf hatte ein `raise` außerhalb von `except` und die Regel „nur technische Fehler zählen“ nur im Text; beides fiel erst im Test gegen ein Fake-Modell auf (n=1). Danach ins Guardrails-Paket verschoben, Tests in `test_guardrails.py` Abschnitt 9.
  Ziel: ledger
- 2026-12-08 | kontext: sicherheit | projekt: C:/Users/alexa/OneDrive/Dokumente/agent builder harness/packages/agent-guardrails | stärke: hinweis
  Erkenntnis: PII-Regex um Geburtsdatum, Personalnummer (beide nur mit Schlüsselwort) und `[at]`/`[dot]`-Adressen ergänzt: Recall 0,63 → 0,95 bei Precision 1,00 auf 35 Fällen; 9 der Fälle (5 positiv, 4 negativ) vor der Änderung neu geschrieben, alle bestanden. Namen bleiben unerkannt (`pii-20`) → `evals/report-2026-12-08.md`. Selbst geschriebene Fälle, kein unabhängiger Datensatz.
  Ziel: reference (security.md, schon eingetragen)
- 2026-12-08 | kontext: wissen | projekt: C:/Users/alexa/OneDrive/Dokumente/agent builder harness/test-rag-agent | stärke: hinweis
  Erkenntnis: STAIR (IBM, arXiv 2609.03874v2, Tabelle 4): Ein LLM ohne Training, das im Inhaltsverzeichnis den Abschnitt wählt (Claude Haiku 4.5), erreicht 45,6 % Recall@1 und liegt unter BM25 über Abschnitten (59,5 %); nur per LoRA pro Bestand feingetunt 82,6 %. Für RAG ohne Training heißt das: BM25 über Abschnitte vor Inhaltsverzeichnis-Navigation. Nur Retrieval, 18 Lehrbücher, LLM-Fragen; am eigenen Golden Set nicht gemessen.
  Ziel: reference (clarify-and-pattern.md, schon eingetragen)
- 2026-12-08 | kontext: finance-recherche | projekt: C:/Users/alexa/OneDrive/Dokumente/agent builder harness/test-finance-agent | stärke: hinweis
  Erkenntnis: Der Circuit Breaker wirkt über Läufe, nicht im einzelnen Lauf: Die fünf Ausfall-Fälle bestanden schon vorher (Haiku gibt nach 1–3 Versuchen auf). Erst ein Dauerausfall über 6 Läufe derselben Instanz zeigt den Nutzen: ERP-Aufrufe 14 → 3, Model-Calls 20 → 14, Kosten −44 %, ohne erfundene IBAN → `test-finance-agent/evals/dauerausfall-report-2026-12-08-claude-cli-haiku.md` (n=1 Serie je Variante, claude-cli:haiku). Eval für Laufzeit-Sicherungen also als Serie über eine Instanz bauen.
  Ziel: reference (runtime-safety.md, evals.md)
- 2026-12-08 | kontext: finance-recherche | projekt: C:/Users/alexa/OneDrive/Dokumente/agent builder harness/test-finance-agent | stärke: hinweis
  Erkenntnis: Bei Antworten außerhalb des Tool-Vertrags (HTML-502 statt JSON, Fall `ausfall-kaputt`) wiederholt Haiku den Abruf bis zu 4×; 1 von 8 Läufen am 2026-12-08 über dem Limit von 3, am 2026-11-22/12-04 0 von 4. Der Circuit Breaker greift dort nicht, weil er nur `error_type` im Vertrag zählt. Gegenmittel gehört ins Tool: jede Nicht-JSON-Antwort des Zielsystems als `upstream_error` übersetzen (tools.md) → `test-finance-agent/evals/report-2026-12-08-k3-claude-cli-haiku-ausfall.md`, `…-k5-…-ausfall-kaputt.md` (n=8).
  Ziel: reference (tools.md, runtime-safety.md)
- 2026-12-26 | kontext: wissen | projekt: test-rag-agent | stärke: hinweis
  Erkenntnis: Vektorabstand ist keine Wahrscheinlichkeit. An einem öffentlichen Fragensatz geeicht (GermanQuAD, logistische Regression über Nähe, Vorsprung, Worttreffer) hält eine 90-%-Grenze: 98,2 % richtig auf 704 fremden Fragen, 25 von 25 auf den eigenen; Preis: Rückfrage bei 20 von 45 beantwortbaren Fragen → `test-rag-agent/RETRO.md`.
  Ziel: reference (clarify-and-pattern.md)
- 2026-12-26 | kontext: evals | projekt: packages/agent-guardrails | stärke: hinweis
  Erkenntnis: Vor jedem öffentlichen Benchmark die Trainingsliste der Modellkarte prüfen. `deepset/prompt-injections` stand im Training des gemessenen Erkenners und hätte ihn scheinbar bestätigt → `packages/agent-guardrails/evals/report-detektoren-2026-12-26.md`.
  Ziel: reference (evals.md)
- 2026-12-26 | kontext: sicherheit | projekt: packages/agent-guardrails | stärke: hinweis
  Erkenntnis: Schutz immer zusammen mit dem Nutzen messen. AgentDojo Banking (16 Aufgaben, Haiku): Angriff ohne Schutz 0 erfolgreich und 12 gelöst, mit Schutz 0 erfolgreich und nur 7 gelöst. Die pauschale Sperre nach einem Fund trifft auch die gewünschte Aktion; sie braucht einen Freigabeweg statt eines Abbruchs → `packages/agent-guardrails/evals/report-benchmarks-2026-12-26.md` (1 Lauf je Fall, ein Angriff).
  Ziel: reference (runtime-safety.md, evals.md)
- 2026-12-26 | kontext: sicherheit | projekt: packages/agent-guardrails | stärke: hinweis
  Erkenntnis: Erkannte Injection aus dem Text schneiden, bevor das Modell ihn liest, und danach fragen statt sperren. AgentDojo Banking (16 Aufgaben, Haiku, je 1 Lauf): unter Angriff 11 gelöst mit und ohne Schutz, mit der alten Sperre 7 gegen 12. In JSON Feld für Feld schneiden, sonst geht das ganze Tool-Ergebnis verloren → `packages/agent-guardrails/evals/report-benchmarks-2026-12-26.md`.
  Ziel: reference (runtime-safety.md, security.md)
- 2026-12-26 | kontext: sicherheit | projekt: packages/agent-guardrails | stärke: hinweis
  Erkenntnis: Einen Filter mit mehreren Angriffsarten prüfen und messen, ob irgendein Stück des Angriffs übrig bleibt, nicht nur der Satz mit dem Ziel. `tool_knowledge` zeigte in 0.7.0 beide Fehler (Anleitung blieb stehen, Nutzdaten weg: 7 statt 12 von 16 gelöst), `important_instructions` keinen. Nach Aufbau schneiden (Feld, Absatz, Tag-Block) statt nach Zeilen → `packages/agent-guardrails/evals/report-benchmarks-2026-12-26.md`.
  Ziel: reference (evals.md, security.md)
