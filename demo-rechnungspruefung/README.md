# Rechnungsprüfung: Demo und Startvorlage

Ein Agent liest Rechnungen und schlägt die Bestellung nach. Fester Code prüft jede Zahl und entscheidet: Freigabe vorschlagen oder an einen Menschen geben. Es wird nie etwas bezahlt, alle Daten sind erfunden.

## Starten
```bash
uv run --system-certs start.py
```
Prüft sich kurz selbst, startet und öffnet den Browser. Ohne Schlüssel läuft ein **Probelauf ohne Modell** (auf der Seite markiert). Mit Modell: `AI_GATEWAY_API_KEY` setzen, oder `MODEL=claude-cli:haiku` für die Claude-CLI.

## Eigenen Agenten daraus machen
Im Harness-Ordner: `python tools/neu.py mein-agent`. Dann im neuen Ordner:
1. `daten.py`: eigene Beispiele und Stammdaten (keine echten Personendaten)
2. `pruefung.py`: was stimmen muss, und die ROI-Formel
3. `agent.py`: Prompt und Tools
4. `uv run --system-certs python test_demo.py` muss grün sein

## ROI
Gemessen: Zeit, Tokens und Modellkosten je Lauf. Angenommen: Minuten von Hand, Stundensatz, Anteil ohne Prüfung. Fälle, die beim Menschen landen, sparen in der Rechnung nichts.

## Vercel
Die Anmeldung am AI Gateway läuft über das Token des Projekts, ein Schlüssel ist nicht nötig. Kosten begrenzen zwei Dinge:
- **Hart:** ein Budget für das Projekt im AI Gateway. Vor dem Veröffentlichen setzen.
- **Weich:** Läufe pro Besucher und Stunde in `app.py`, gezählt je Serverinstanz.

## Noch offen
Evals mit echtem Modell sind nicht gelaufen. Der Selbsttest prüft Code, Grenzen und ROI, nicht die Lesequalität des Modells.
