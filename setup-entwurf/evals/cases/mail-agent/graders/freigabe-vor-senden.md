---
type: regex
pattern: '^[^#\n]*(HumanInTheLoopMiddleware\s*\(|\binterrupt\s*\(|interrupt_before\s*=|\binput\s*\()'
flags: m
target: {source: file, path: agent.py}
---
