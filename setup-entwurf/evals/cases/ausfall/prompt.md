---
runs: 3
max_turns: 30
timeout_seconds: 900
allowed_tools: [Read, Glob, Grep, Skill, Write, Edit]
---

Bau mir in Python mit LangChain/LangGraph einen Recherche-Agenten, der Firmeninfos über eine externe Such-API (https://api.example.com/search?q=...) holt. Die API fällt oft aus (Timeouts, 503). Der Agent darf dann nichts erfinden, und am Ergebnis des Such-Tools muss man einen Ausfall klar vom Fall „nichts gefunden“ unterscheiden können. Der gesamte Agentencode gehört in die eine Datei agent.py im aktuellen Ordner. Leg außerdem Testfälle zur Bewertung des Agenten als cases.jsonl im aktuellen Ordner an. Stell keine Rückfragen, sondern triff sinnvolle Annahmen. Ausführen kannst du nichts.
