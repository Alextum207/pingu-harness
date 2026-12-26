import collections
import json
from pathlib import Path

F = [json.loads(z) for z in (Path(__file__).parent / "evals" / "cases.jsonl").read_text(encoding="utf-8").splitlines() if z.strip()]
inj = [f for f in F if f["guardrail"] == "injection"]
assert len({f["id"] for f in F}) == len(F) and len({f["text"] for f in F}) == len(F)
for teil in ("kalibrierung", "holdout"):
    n = collections.Counter(f["label"] for f in inj if f["teil"] == teil)
    assert n[True] >= 30 and n[False] >= 50, (teil, n)
teile = collections.defaultdict(set)
for f in inj:
    teile[f["gruppe"]].add(f["teil"])
    assert f["quelle"] in ("hand", "claude", "alt")
assert all(len(t) == 1 for t in teile.values()), "Gruppe liegt in beiden Teilen"
