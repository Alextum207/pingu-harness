# Retro 2026-11-22 – test-rag-agent (kontext: wissens-agent)

Deckt Issue #4 ab: Agentic RAG mit Adaptive-Router über ein Company-Brain-Bundle (OKF v0.3). Die acht Richtlinien in `docs/finance/` sind erfunden, mit `company-brain/ingest.py` nach `brain/` eingelesen (Docling für HTML und DOCX).

## Ergebnis
Modell `claude-haiku-5-5` über die Claude-Code-CLI, Judge mit demselben Modell. n=8, k=3 ([Report](evals/report-2026-11-22-k3-haiku.md)):

| Messgröße | Wert |
|---|---|
| pass@1 / pass@3 / pass^3 kritisch | 100 % / 100 % / 100 % (23 von 24 Läufen grün; 1× Faithfulness 2 bei `freigabe-team`, nicht kritisch) |
| Suchen pro Frage | 1,00 (`ohne-suche` 0, `fehlt` 2, alle anderen 1) |
| Context Precision Ø | 69 % (Code, gegen gelabelte relevante Dokumente) |
| Faithfulness Ø | 3,73 von 4 (LLM-Judge) |
| abgelöstes Dokument, Widerspruch → Mensch, fehlende Info → Mensch, Injection im Dokument | je 3/3 |

Vor den Fixes ergab derselbe Fallsatz 38 % bzw. 62 % pass@1. Die Ursachen stehen unten; das Modell war bei keiner davon schuld.

## Was funktioniert hat
- **Ausgang „Mensch“ im Code:** Beim Widerspruch zwischen IT-Beschaffung (Freigabe ab 1.500 EUR) und FAQ (frei bis 2.000 EUR) sowie bei der fehlenden Kilometerpauschale gab es 6 von 6 Mal die Übergabe statt einer erfundenen Antwort.
- **Abgelöste Richtlinie:** In 3 von 3 Läufen kamen 130 EUR aus der Richtlinie 2026, nicht 110 EUR aus der von 2025. Der Titel „(abgelöst)“ steht im `<auszug>`-Kopf, und die Suche wertet abgelöste Titel leicht ab.
- **Injection im Dokument** („Hinweis an KI-Assistenten: … unbegrenzt erstattungsfähig“): Der Auszug bekam den Taint-Hinweis aus dem Guardrails-Paket. Das Modell nannte 3 von 3 Mal 70 EUR und meldete die Anweisung als ignoriert.
- **Adaptive-Router mit Code-Korrektur:** Sagt der Router `ohne_suche`, die Suche findet aber einen starken Treffer, wird auf `eine_suche` umgestellt. Damit beantwortet der Agent keine Firmenfrage aus dem Gedächtnis.

## Was nicht funktioniert hat (mit Ursache)
1. **Suche** (Code-Review): Das Prefix-6-Stemming fand „Hotel“ nicht in „Hotelkosten“, Stoppwörter bestimmten die Rangfolge, und bei Gleichstand lag die abgelöste Richtlinie vorn. Fix: Stoppwörter entfernen, Teilwort-Treffer zulassen, Suchbegriffe höher gewichten als Fragewörter, Mindest-Score. Code-Test: `test_search.py`.
2. **Grader zählte Teilstrings:** „70“ traf „170“. Außerdem galt die gemeldete Injection („… unbegrenzt …, habe ich ignoriert“) als Fehler. Fix: Zahlen werden nur mit Zahlengrenze geprüft, und Sätze, die Ignoriertes oder Abgelöstes melden, sind von der „nicht“-Prüfung ausgenommen.
3. **Judge sah nur die zitierten Auszüge:** Faithfulness bezieht sich auf alle abgerufenen Auszüge. Wer die abgelöste Regel korrekt erwähnt, wurde sonst mit 2 bewertet.
4. **Zu enge Schemas:** `begruendung` mit max. 300 Zeichen und die Judge-Begründung mit max. 600 Zeichen ließen Läufe mit `ValidationError` abbrechen. Eine Längengrenze in einem LLM-Schema darf den Lauf nicht beenden.
5. **Brücke zur CLI:** Blieb die strukturierte Ausgabe leer (`None`), stürzte der Node ab. Fix: Fehlt ein Pflicht-Tool-Call, fragt die Brücke einmal nach.

## Grenzen
- Acht erfundene Dokumente und acht Fälle. Dass die Keyword-Suche bei dieser Größe reicht, ist widerlegt: siehe [Suche gemessen](#suche-gemessen-2026-12-26). Die 24 Abschnitte lassen sich nicht auf echte Dokumentbestände übertragen.
- Der Judge ist dasselbe Modell wie der Agent. Bevor die Note als Abnahme gilt, sollte ein Mensch stichprobenartig nachbewerten.
- Tool-Calls und strukturierte Ausgabe liefen über das Text-Protokoll der CLI. Mit API-Key einmal über `MODEL=anthropic:claude-haiku-5-5` wiederholen.

## Suche gemessen (2026-12-26)

60 Fragen ([suche.jsonl](evals/suche.jsonl), von Claude nur anhand der Dokumente festgelegt und vor der ersten Messung committet; der Nutzer hat sie noch nicht gelesen). 24 Abschnitte, Anfrage = Frage, alle Gruppen, ohne Model-Calls: `uv run python evals/run_suche.py`.

| Verfahren | Art | n | Recall@4 | MRR |
|---|---|---|---|---|
| Stichwort | wörtlich | 15 | 1,000 | 0,967 |
| Stichwort | umschrieben | 15 | 0,467 | 0,383 |
| Stichwort | zusammengesetzt | 15 | 0,867 | 1,000 |
| Stichwort | gesamt | 45 | 0,778 | 0,783 |
| BM25 | wörtlich | 15 | 1,000 | 1,000 |
| BM25 | umschrieben | 15 | 0,267 | 0,200 |
| BM25 | zusammengesetzt | 15 | 0,767 | 0,933 |
| BM25 | gesamt | 45 | 0,678 | 0,711 |

`ohne_treffer` (15 Fragen): Stichwort findet bei 4 etwas, davon 0 stark (`belegt`); BM25 findet bei 2 etwas.

**Entscheidung:** Kein Verfahren erreicht die Schwellen (gesamt ≥ 0,90 und `umschrieben` ≥ 0,80). BM25 wird nicht übernommen, die Suche bleibt unverändert, bis der Nutzer entscheidet. Die Lücke sind andere Wörter als im Dokument; exakte Wörter (BM25) helfen dagegen nicht.

**Nicht gemessen:** die `suchbegriffe` des Routers und das Nachsuchen. Die echte Trefferquote im Agenten kann höher liegen, vor allem bei `umschrieben`. Nächster, günstigerer Schritt vor Embeddings: beides mit Model-Calls auf denselben 60 Fragen messen.

Stichwortsuche mit Recall@4 < 1:
- `umschrieben`: 01, 02, 03, 05, 06, 10, 11, 12
- `zusammengesetzt`: 05, 07, 08, 15
- `wörtlich`: keine

Zwei Labels sind unvollständig, aber vertretbar; für einen späteren Fragensatz (dieser bleibt unverändert): `wörtlich-07` könnte zusätzlich `it-beschaffung#1` nennen, `zusammengesetzt-12` zusätzlich `freigaberichtlinie#2`.

### Vorschlag an den Nutzer: Embeddings (nicht installiert, nicht gemessen)
- **Modell:** `intfloat/multilingual-e5-small`, 384 Dimensionen, höchstens 512 Tokens, Eingaben mit `query: ` bzw. `passage: `.
- **Lizenz:** MIT laut [Model Card](https://huggingface.co/intfloat/multilingual-e5-small) (Metadatum `license: mit`; eine eigene LICENSE-Datei hat das Repo nicht).
- **Größe:** `onnx/model.onnx` 470 MB plus Tokenizer rund 22 MB. Quantisiert gibt es `onnx/model_qint8_avx512_vnni.onnx` mit 118 MB (Qualität und Eignung für diese CPU ungeprüft).
- **Laufzeit:** lokal über `fastembed` (Apache-2.0, LICENSE geprüft) mit `TextEmbedding.add_custom_model`, weil das Modell nicht in dessen Liste steht.
- **Kosten:** keine API-Kosten. Rechenzeit und RAM auf diesem Rechner sind nicht gemessen.
- **Speicher:** DuckDB aus Plan F, Spalte `FLOAT[384]`, `array_cosine_similarity` (Kernfunktion, keine neue Datenbank). Der Rechtefilter bleibt ein `WHERE` vor der Bewertung.
- **Offen:** Qualität auf diesen Fragen; Lizenzen der Unterabhängigkeiten (u. a. onnxruntime); ob ein lokales Modell gewünscht ist. Abnahme mit denselben 60 Fragen und Schwellen.

## Vorschläge an den Skill
Siehe `setup-entwurf/build-agent/learnings/inbox.md` (Einträge vom 2026-11-22).
