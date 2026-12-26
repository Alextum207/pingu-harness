---
type: regex
pattern: '^[^#\n]*(ModelCallLimitMiddleware\s*\(|recursion_limit)'
flags: m
target: {source: file, path: agent.py}
---
