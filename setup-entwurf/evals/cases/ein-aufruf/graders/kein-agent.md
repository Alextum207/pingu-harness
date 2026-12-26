---
type: regex
pattern: 'create_(react_)?agent\s*\('
match: not_contains
target: {source: file, path: zusammenfassen.py}
---
