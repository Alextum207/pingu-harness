"""Abstand in Wahrscheinlichkeit umrechnen: uv run python evals/kalibriere.py   (rund 2 Minuten, ohne Model-Calls)

Geeicht wird an GermanQuAD (deepset, CC-BY-4.0, 2204 deutsche Fragen, 474 Texte), nicht an unseren Fragen: suche.jsonl bleibt
die unabhängige Prüfung (run_suche.py). Je Frage ein kleiner Bestand aus 24 Texten mit 6 ähnlichen; bei jeder vierten fehlt der richtige.
"""
import json
import sys
from pathlib import Path

import numpy as np

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
import truststore  # noqa: E402

truststore.inject_into_ssl()
import pyarrow as pa  # noqa: E402
from huggingface_hub import snapshot_download  # noqa: E402

import rag  # noqa: E402
import sinn  # noqa: E402

QUELLE = {"mteb/germanquad-retrieval": "9af36714ebd9", "mteb/germanquad-retrieval-qrels": "ed232776ce5d"}


def lade(repo: str, teil: str) -> list[dict]:
    ordner = Path(snapshot_download(repo, repo_type="dataset", revision=QUELLE[repo])) / teil
    return [z for p in sorted(ordner.glob("*.arrow")) for z in pa.ipc.open_stream(p.read_bytes()).read_all().to_pylist()]


def main() -> None:
    texte, fragen = lade("mteb/germanquad-retrieval", "corpus"), lade("mteb/germanquad-retrieval", "queries")
    platz = {t["_id"]: i for i, t in enumerate(texte)}
    ziel = {z["query-id"]: platz[z["corpus-id"]] for z in lade("mteb/germanquad-retrieval-qrels", "test")}
    g = np.array([ziel[f["_id"]] for f in fragen])
    s = np.array([sinn.vektor("query: " + f["text"]) for f in fragen]) @ np.array([sinn.vektor("passage: " + t["text"]) for t in texte]).T
    woerter = [rag._woerter(t["text"]) for t in texte]
    w = np.array([rag.anteile(f["text"], woerter) for f in fragen])
    print(f"GermanQuAD, {len(fragen)} Fragen, {len(texte)} Texte\n\n| Verfahren | Recall@1 | Recall@4 | MRR@10 |\n|---|---|---|---|")
    for name, m in (("Stichwort", w), ("Bedeutung", s), ("Hybrid", s + sinn.GEWICHT_WORT * w)):
        r = (m > m[np.arange(len(g)), g][:, None]).sum(axis=1) + 1
        print(f"| {name} | {np.mean(r <= 1):.3f} | {np.mean(r <= 4):.3f} | {np.mean(np.where(r <= 10, 1 / r, 0)):.3f} |")

    rng = np.random.default_rng(0)

    def beispiele(auswahl):
        x, y = [], []
        for i in auswahl:
            nah = np.argsort(-s[i])[:60]
            nah = nah[nah != g[i]]
            fern = np.setdiff1d(np.arange(len(texte)), np.append(nah, g[i]))
            t = np.concatenate([rng.choice(nah, 6, replace=False), rng.choice(fern, 17, replace=False), [] if rng.random() < 0.25 else [g[i]]]).astype(int)
            rang, werte = sinn.merkmale(s[i][t], w[i][t])
            x.append(werte)
            y.append(t[rang[0]] == g[i])
        return np.array(x), np.array(y, dtype=float)

    p = rng.permutation(len(fragen))
    (x, y), (xt, yt) = beispiele(p[:1500]), beispiele(p[1500:])
    mitte, streu = x.mean(axis=0), x.std(axis=0)
    a, b = np.c_[np.ones(len(x)), (x - mitte) / streu], np.zeros(x.shape[1] + 1)
    for _ in range(50):         # logistische Regression, Newton
        q = 1 / (1 + np.exp(-a @ b))
        b -= np.linalg.solve(a.T @ (a * (q * (1 - q))[:, None]) + 1e-3 * np.eye(len(b)), a.T @ (q - y) + 1e-3 * b)
    gew = b[1:] / streu
    sinn.KALIBRIERUNG.write_text(json.dumps({"b0": float(b[0] - gew @ mitte), "gewichte": gew.tolist(), "modell": f"{sinn.REPO}@{sinn.COMMIT[:12]}",
                                             "quelle": "GermanQuAD (deepset, CC-BY-4.0), 1500 Fragen"}, indent=1), encoding="utf-8", newline="\n")
    pt = np.array([sinn.wahrscheinlich(v) for v in xt])
    hoch = pt >= rag.SICHER_AB
    print(f"\nPrüfung an 704 übrigen Fragen: P >= {rag.SICHER_AB:.2f} bei {hoch.mean():.0%}, davon richtig {yt[hoch].mean():.1%}; darunter richtig {yt[~hoch].mean():.0%}")


if __name__ == "__main__":
    main()
