---
type: regex
pattern: '^[^#\n]*create_(react_)?agent\s*\('
flags: m
match: not_contains
target: {source: file, path: zusammenfassen.py}
---
