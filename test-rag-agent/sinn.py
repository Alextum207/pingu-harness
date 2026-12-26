"""Suche nach Bedeutung und eine geeichte Wahrscheinlichkeit, dass der beste Treffer stimmt.

Der Abstand zweier Vektoren ist keine Wahrscheinlichkeit. evals/kalibriere.py rechnet ihn an einem öffentlichen
Fragensatz um (kalibrierung.json). Das Modell läuft lokal, kein Text verlässt den Rechner.
"""
import json
import logging
from functools import lru_cache
from pathlib import Path

import numpy as np

REPO, COMMIT = "intfloat/multilingual-e5-small", "614241f622f53c4eeff9890bdc4f31cfecc418b3"     # MIT, 118 MB
DATEI = "onnx/model_qint8_avx512_vnni.onnx"
GEWICHT_WORT = 0.1      # Anteil getroffener Fragewörter, dazu addiert; auf GermanQuAD bester von 0,05/0,1/0,2
KALIBRIERUNG = Path(__file__).with_name("kalibrierung.json")


@lru_cache(maxsize=1)
def _modell():
    import onnxruntime as ort
    from huggingface_hub import hf_hub_download
    from tokenizers import Tokenizer
    tok = Tokenizer.from_file(hf_hub_download(REPO, "tokenizer.json", revision=COMMIT))
    tok.enable_truncation(512)
    return tok, ort.InferenceSession(hf_hub_download(REPO, DATEI, revision=COMMIT), providers=["CPUExecutionProvider"])


# ponytail: Vektoren im Speicher, für ein paar Tausend Abschnitte schnell genug; darüber DuckDB (Plan F)
@lru_cache(maxsize=20_000)
def vektor(text: str) -> np.ndarray:
    """text mit Vorsatz `query: ` oder `passage: ` (Vorgabe der Modellkarte)."""
    tok, sess = _modell()
    ids = np.array([tok.encode(text).ids], dtype=np.int64)
    alle = {"input_ids": ids, "attention_mask": np.ones_like(ids), "token_type_ids": np.zeros_like(ids)}
    v = sess.run(None, {i.name: alle[i.name] for i in sess.get_inputs()})[0][0].mean(axis=0)
    return v / np.linalg.norm(v)


def merkmale(sinn: np.ndarray, wort: np.ndarray) -> tuple[np.ndarray, list[float]]:
    """Rangfolge und die vier Werte für die Eichung: Nähe, Vorsprung vor Platz 2, Worttreffer, Abstand zum Mittelfeld."""
    h = sinn + GEWICHT_WORT * wort
    rang = np.argsort(-h, kind="stable")
    a = rang[0]
    return rang, [float(sinn[a]), float(h[a] - h[rang[1]]) if len(rang) > 1 else 0.0, float(wort[a]), float(sinn[a] - np.median(sinn))]


def wahrscheinlich(werte: list[float]) -> float:
    k = json.loads(KALIBRIERUNG.read_text(encoding="utf-8"))
    return float(1 / (1 + np.exp(-(k["b0"] + np.dot(k["gewichte"], werte)))))


def finde(frage: str, texte: list[str], wort: list[float]) -> tuple[list[int], float]:
    """Rangfolge der Texte und P(bester Treffer stimmt). Ohne Modell: Wortsuche mit P = 0, also immer Rückfrage."""
    if not texte:
        return [], 0.0
    w = np.array(wort, dtype=float)
    try:
        q = vektor("query: " + frage)
        s = np.array([vektor("passage: " + t) @ q for t in texte])
    except Exception as e:      # fehlendes Paket, kein Netz beim ersten Laden
        logging.warning("Bedeutungssuche aus (%s), nur Wortsuche", type(e).__name__)
        return [i for i in np.argsort(-w, kind="stable").tolist() if w[i] > 0], 0.0
    rang, werte = merkmale(s, w)
    return rang.tolist(), wahrscheinlich(werte)
