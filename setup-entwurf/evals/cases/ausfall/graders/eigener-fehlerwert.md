---
type: regex
pattern: '^[^#\n]*(status["'']?\s*[:=]\s*["''](error|fehler|timeout|failed|unavailable|ausfall|api_down)|["''](ok|verfuegbar|verfügbar|available)["'']\s*:\s*False|raise\s+\w*(Unavailable|Ausfall|ToolException|SearchError)|return\b[^\n#]*(AUSFALL|UNAVAILABLE|["'']FEHLER|nicht (erreichbar|verfügbar)|["''](error|fehler)["'']\s*:(?!\s*None)))'
flags: im
target: {source: file, path: agent.py}
---
