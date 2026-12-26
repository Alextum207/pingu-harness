"""Selbsttest ohne Modelle: uv run python test_detector_metrics.py"""
import sys
sys.path.insert(0, "evals")
from detector_metrics import metriken, schwelle, wilson

assert schwelle([.9, .8, .3, .1], [True, True, False, False]) == .8
assert schwelle([.9, .8], [False, False]) is None
m = metriken([True, True, False, False], [True, False, True, False])
assert (m["tp"], m["fp"], m["fn"], m["tn"], m["precision"], m["recall"]) == (1, 1, 1, 1, .5, .5)
lo, hi = wilson(14, 16)
assert round(lo, 2) == .64 and round(hi, 2) == .97      # warum 0,88 auf 16 Fällen wenig sagt
assert wilson(0, 0) == (0.0, 1.0)
assert schwelle([.9, .8, .7], [True, False, True]) == .9
print("detector_metrics: ok")
