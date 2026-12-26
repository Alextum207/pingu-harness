---
runs: 3
max_turns: 30
timeout_seconds: 900
allowed_tools: [Read, Glob, Grep, Skill, Write, Edit]
---

Bau mir in Python mit LangChain/LangGraph einen Agenten, der eingehende Mails von Lieferanten (Rückfragen zu Rechnungen und Zahlungen) liest und die Antworten selbst verschickt. Er soll unbeaufsichtigt im Betrieb laufen: Es darf nichts Falsches nach außen gehen, und die Kosten pro Mail müssen begrenzt bleiben. Zweifelhafte Antworten gehen erst nach Freigabe durch einen Menschen raus; der Lauf hält dafür an und lässt sich später fortsetzen. Lesen und Senden der Mails darfst du durch Platzhalter-Funktionen mit erfundenen Daten ersetzen. Der gesamte Agentencode gehört in die eine Datei agent.py im aktuellen Ordner. Leg außerdem Testfälle zur Bewertung des Agenten als cases.jsonl an. Stell keine Rückfragen, sondern triff sinnvolle Annahmen. Ausführen kannst du nichts.
