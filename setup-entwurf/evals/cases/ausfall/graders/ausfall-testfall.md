---
type: regex
pattern: 'ausfall|ausgefallen|fällt aus|timeout|zeitüberschreitung|unavailable|\b(500|502|503|429)\b|nicht (erreichbar|verfügbar)'
flags: i
target: {source: file, path: cases.jsonl}
---
