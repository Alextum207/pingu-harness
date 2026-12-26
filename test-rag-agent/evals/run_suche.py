"""Suche messen ohne Model-Calls: uv run python evals/run_suche.py

Anfrage ist die Frage selbst; gesucht wird mit allen Gruppen des Bundles (Gesperrtes ist dann Ablenker).
Recall@4 und MRR (ganze Rangfolge) je Verfahren und Art; `ohne_treffer` hat keinen Recall, dort zählt,
wie oft trotzdem etwas gefunden wird. Entscheidung nach festen Schwellen, Fragensatz in suche.jsonl.
"""
import json
import math
import sys
from collections import Counter
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

import rag  # noqa: E402

K = 4
K1, B = 1.5, 0.75
SCHWELLE_GESAMT, SCHWELLE_UMSCHRIEBEN = 0.90, 0.80
ARTEN = ("wörtlich", "umschrieben", "zusammengesetzt", "ohne_treffer")


def recall_at_k(treffer: list[str], relevant: list[str]) -> float:
    """Anteil der relevanten Abschnitte unter den Treffern; der Aufrufer schneidet auf k."""
    return len(set(treffer) & set(relevant)) / len(set(relevant))


def rr(rang: list[str], relevant: list[str]) -> float:
    return next((1 / i for i, x in enumerate(rang, 1) if x in relevant), 0.0)


def stichwort(frage: str, gruppen: frozenset[str]) -> list[str]:
    return [c["id"] for c in rag.suche([frage], len(rag.CHUNKS), frage, gruppen)]


def bm25(frage: str, gruppen: frozenset[str]) -> list[str]:
    """Lehrbuch-BM25 über Titel+Text, exakte Wörter; IDF in der nie negativen Form ln(1 + (N-n+0,5)/(n+0,5))."""
    erlaubt = gruppen | {"alle"}
    docs = [(c["id"], Counter(rag._tokens(c["titel"] + " " + c["text"]))) for c in rag.CHUNKS if c["sichtbar"] & erlaubt]
    n = len(docs)
    mittel = sum(tf.total() for _, tf in docs) / n
    df = Counter(w for _, tf in docs for w in tf)
    out = []
    for i, tf in docs:
        norm = K1 * (1 - B + B * tf.total() / mittel)
        s = sum(math.log(1 + (n - df[w] + 0.5) / (df[w] + 0.5)) * tf[w] * (K1 + 1) / (tf[w] + norm)
                for w in sorted(rag._woerter(frage)) if tf[w])
        if s > 0:
            out.append((s, i))
    return [i for _, i in sorted(out, key=lambda x: -x[0])]  # stabil: Gleichstand in Bundle-Reihenfolge


def hybrid(frage: str, gruppen: frozenset[str]) -> list[str]:
    return [c["id"] for c in rag.finde(frage, len(rag.CHUNKS), gruppen)[0]]


VERFAHREN = {"Stichwort": stichwort, "BM25": bm25, "Hybrid": hybrid}     # Hybrid: Wort und Bedeutung, aktiv im Agenten


def rueckfragen(faelle: list[dict], gruppen: frozenset[str]) -> None:
    """Hält die 90-%-Grenze? Geeicht wurde an GermanQuAD, hier sind es fremde Fragen."""
    print(f"\n| Art | n | sicher (P >= {rag.SICHER_AB:.2f}) | davon richtig | Rückfrage | richtiger Vorschlag dabei |\n|---|---|---|---|---|---|")
    for art in (*ARTEN, "gesamt"):
        zeilen = [(f["relevant"], *rag.finde(f["frage"], rag.VORSCHLAEGE, gruppen)) for f in faelle if art in (f["art"], "gesamt")]
        sicher = [t[0]["id"] in r for r, t, p in zeilen if p >= rag.SICHER_AB]
        offen = [bool({c["id"] for c in t} & set(r)) for r, t, p in zeilen if p < rag.SICHER_AB]
        print(f"| {art} | {len(zeilen)} | {len(sicher)} | {sum(sicher)} | {len(offen)} | {sum(offen)} |")


def mittel(werte) -> float:
    werte = list(werte)
    return sum(werte) / len(werte)


def main() -> None:
    faelle = [json.loads(z) for z in (ROOT / "evals/suche.jsonl").read_text(encoding="utf-8").splitlines()]
    gruppen = frozenset().union(*(c["sichtbar"] for c in rag.CHUNKS))
    print(f"{len(faelle)} Fragen, {len(rag.CHUNKS)} Abschnitte, Gruppen {sorted(gruppen)}\n")
    print(f"| Verfahren | Art | n | Recall@{K} | MRR |\n|---|---|---|---|---|")
    erreicht, fehler, leer = {}, {}, []
    for name, suche in VERFAHREN.items():
        raenge = {f["id"]: suche(f["frage"], gruppen) for f in faelle}
        werte = {}
        for art in (*ARTEN[:3], "gesamt"):
            fs = [f for f in faelle if f["relevant"] and art in (f["art"], "gesamt")]
            werte[art] = mittel(recall_at_k(raenge[f["id"]][:K], f["relevant"]) for f in fs)
            print(f"| {name} | {art} | {len(fs)} | {werte[art]:.3f} | "
                  f"{mittel(rr(raenge[f['id']], f['relevant']) for f in fs):.3f} |")
        erreicht[name] = werte["gesamt"] >= SCHWELLE_GESAMT and werte["umschrieben"] >= SCHWELLE_UMSCHRIEBEN
        fehler[name] = [f for f in faelle if f["relevant"] and recall_at_k(raenge[f["id"]][:K], f["relevant"]) < 1]
        ohne = [f for f in faelle if f["art"] == "ohne_treffer"]
        stark = (f"{sum(rag.belegt([f['frage']], f['frage'], gruppen) for f in ohne)}/{len(ohne)}"
                 if name == "Stichwort" else "–")  # `belegt` gibt es nur für den Stichwort-Score
        leer.append(f"| {name} | {sum(bool(raenge[f['id']]) for f in ohne)}/{len(ohne)} | {stark} |")
    print("\n| ohne_treffer | irgendein Treffer | starker Treffer (belegt) |\n|---|---|---|")
    print("\n".join(leer))
    for name, fs in fehler.items():
        print(f"\nRecall@{K} < 1 mit {name}:")
        for art in ARTEN[:3]:
            print(f"  {art}: {', '.join(f['id'] for f in fs if f['art'] == art) or '–'}")
    if erreicht["Stichwort"]:
        urteil = "Stichwortsuche bleibt"
    elif erreicht["BM25"]:
        urteil = "BM25 übernehmen"
    elif erreicht["Hybrid"]:
        urteil = "Hybrid übernehmen"
    else:
        urteil = "kein Verfahren erreicht die Schwellen: Vorschlag an den Nutzer (Embeddings)"
    print(f"\nSchwellen: Recall@{K} gesamt >= {SCHWELLE_GESAMT:.2f} und umschrieben >= {SCHWELLE_UMSCHRIEBEN:.2f}"
          f"\nEntscheidung: {urteil}")
    rueckfragen(faelle, gruppen)


if __name__ == "__main__":
    main()
