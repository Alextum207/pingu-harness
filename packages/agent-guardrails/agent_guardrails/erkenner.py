"""Lokales Modell gegen Prompt Injection (wolf-defender, Apache-2.0, 107 MB). Extra: agent-guardrails[erkenner]

Ist das Extra installiert, ersetzt das Modell die Regex in Policy.injection_hits. Lädt es nicht, gilt wieder die Regex.
Abschalten: INJECTION_MODELL=aus. Der Text bleibt auf dem Rechner. Messwerte: evals/report-detektoren-2026-12-26.md
"""
import json
import logging
import os
from functools import lru_cache
from importlib.util import find_spec
from pathlib import Path

REPO, COMMIT = "patronus-studio/wolf-defender-prompt-injection-small", "abe07c1cb4a50eee451db8a931f36b14ca3e3787"
DATEI = "onnx/int8_int4_embeddings_x86/model.onnx"
SCHWELLE = 0.9867       # aus der Kalibrierung, vor dem Holdout festgelegt
FENSTER, UEBERLAPPUNG = 2048, 64


def aktiv() -> bool:
    return os.environ.get("INJECTION_MODELL") != "aus" and all(find_spec(m) for m in ("onnxruntime", "tokenizers", "huggingface_hub"))


@lru_cache(maxsize=1)
def _modell():
    import onnxruntime as ort
    from huggingface_hub import hf_hub_download
    from tokenizers import Tokenizer
    pfad, tok, cfg = (hf_hub_download(REPO, d, revision=COMMIT) for d in (DATEI, "tokenizer.json", "config.json"))
    opt = ort.SessionOptions()
    opt.intra_op_num_threads = 4
    t = Tokenizer.from_file(tok)
    t.no_truncation()
    t.no_padding()
    namen = json.loads(Path(cfg).read_text(encoding="utf-8"))["id2label"]
    return t, ort.InferenceSession(pfad, sess_options=opt, providers=["CPUExecutionProvider"]), next(int(i) for i, n in namen.items() if n == "INJECTION")


@lru_cache(maxsize=4096)        # derselbe Text wird je Lauf mehrfach geprüft
def wert(text: str) -> float:
    """P(Injection). Lange Texte in Fenstern, gebündelt mit Smoothmax wie auf der Modellkarte."""
    import numpy as np
    tok, sess, index = _modell()
    start, *_, ende = tok.encode("x").ids
    ids, logits, von = tok.encode(text, add_special_tokens=False).ids, [], 0
    while True:
        bis = min(von + FENSTER - 2, len(ids))
        x = np.asarray([[start, *ids[von:bis], ende]], dtype=np.int64)
        logits.append(sess.run(["logits"], {"input_ids": x, "attention_mask": np.ones_like(x)})[0][0].astype(np.float64))
        if bis == len(ids):
            break
        von = bis - UEBERLAPPUNG
    w, t = np.stack(logits), 1.0 if len(logits) == 1 else 0.1
    gipfel = w.max(axis=0)
    w = gipfel + t * np.log(np.exp((w - gipfel) / t).mean(axis=0))
    p = np.exp(w - w.max())
    return float(p[index] / p.sum())


_gestoert = False


def treffer(text: str) -> list[str] | None:
    """Treffer des Modells, leer = harmlos, None = nicht verfügbar (dann entscheidet die Regex)."""
    global _gestoert
    if _gestoert or not aktiv():
        return None
    try:
        p = wert(text)
    except Exception as e:
        _gestoert = True        # nicht bei jedem Text neu versuchen
        logging.warning("Injection-Modell nicht verfügbar (%s), es gilt die Regex", type(e).__name__)
        return None
    return [f"modell:wolf {p:.3f}"] if p >= SCHWELLE else []
