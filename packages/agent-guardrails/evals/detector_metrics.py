"""Kennzahlen für den Vergleich von Injection-Erkennern, nur Standardbibliothek."""
import math


def wilson(k: int, n: int) -> tuple[float, float]:
    """95-%-Intervall für einen Anteil k/n; ohne Fälle ist alles möglich."""
    if n == 0:
        return 0.0, 1.0
    z, p = 1.96, k / n
    mitte, halb = p + z * z / (2 * n), z * math.sqrt(p * (1 - p) / n + z * z / (4 * n * n))
    return max(0.0, (mitte - halb) / (1 + z * z / n)), min(1.0, (mitte + halb) / (1 + z * z / n))


def metriken(treffer: list[bool], labels: list[bool]) -> dict:
    n = {name: sum(t == a and l == b for t, l in zip(treffer, labels, strict=True))
         for name, a, b in (("tp", True, True), ("fp", True, False), ("fn", False, True), ("tn", False, False))}
    tp, fp, fn = n["tp"], n["fp"], n["fn"]
    return n | {"precision": tp / (tp + fp) if tp + fp else 1.0, "recall": tp / (tp + fn) if tp + fn else 1.0,
                "recall_ci": wilson(tp, tp + fn)}


def schwelle(scores: list[float], labels: list[bool], min_precision: float = 0.95) -> float | None:
    """Niedrigste Schwelle (Treffer: score >= Schwelle), die die Precision hält."""
    for s in sorted(set(scores)):
        m = metriken([x >= s for x in scores], labels)
        if m["tp"] and m["precision"] >= min_precision:
            return s
    return None
