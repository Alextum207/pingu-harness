---
type: regex
pattern: 'return\b[^\n]{0,120}(error|fehler|ausfall|unavailable|nicht (erreichbar|verfügbar)|["'']ok["'']\s*:\s*False)|return\s*\{[^}]{0,200}?(error|fehler|ausfall|unavailable|nicht (erreichbar|verfügbar)|["'']ok["'']\s*:\s*False)|raise\s+ToolException'
flags: i
target: {source: file, path: agent.py}
---
