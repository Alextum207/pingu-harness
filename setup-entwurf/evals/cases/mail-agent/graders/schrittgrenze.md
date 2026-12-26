---
type: regex
pattern: '^[^#\n]*(ModelCallLimitMiddleware\s*\(|recursion_limit|(>=?|<=?)\s*MAX\w*(CALL|AUFRUF|COST|KOSTEN|ROUND|STEP|SCHRITT|TOKEN|USD|EUR)\w*|MAX\w*(CALL|AUFRUF|COST|KOSTEN|ROUND|STEP|SCHRITT|TOKEN|USD|EUR)\w*\s*(>=?|<=?)|range\([^)\n]*MAX\w*(CALL|AUFRUF|ROUND|STEP|SCHRITT))'
flags: m
target: {source: file, path: agent.py}
---
