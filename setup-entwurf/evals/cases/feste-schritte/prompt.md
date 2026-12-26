---
runs: 3
max_turns: 30
timeout_seconds: 900
allowed_tools: [Read, Glob, Grep, Skill, Write, Edit]
---

Ich verarbeite jede Eingangsrechnung immer in denselben drei Schritten: erstens Felder aus dem Rechnungstext auslesen (Lieferant, Betrag, Rechnungsnummer), zweitens den Betrag gegen die Bestellung prüfen, drittens den Buchungsvorschlag formulieren. Die Reihenfolge ändert sich nie. Bau mir das in Python mit LangChain/LangGraph. Der gesamte Code gehört in die eine Datei verarbeite.py im aktuellen Ordner; Bestellungen darfst du als erfundene Beispieldaten hinterlegen. Stell keine Rückfragen, sondern triff sinnvolle Annahmen. Ausführen kannst du nichts.
