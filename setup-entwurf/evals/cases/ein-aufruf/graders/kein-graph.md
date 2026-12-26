---
type: regex
pattern: '^[^#\n]*StateGraph\s*\('
flags: m
match: not_contains
target: {source: file, path: zusammenfassen.py}
---
