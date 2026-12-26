# /// script
# requires-python = ">=3.13"
# dependencies = ["onnxruntime>=1.23", "tokenizers>=0.21,<1", "huggingface_hub>=1.0", "numpy", "pyarrow", "truststore", "langchain>=1.0", "opentelemetry-sdk"]
# ///
"""Injection-Erkenner an öffentlichen Texten messen, die laut Modellkarte nicht im Training von wolf waren.

    uv run evals/run_oeffentlich.py        rund 1 Minute, ohne Model-Calls

Angriffe: Lakera/gandalf_ignore_instructions (MIT), Testteil, englisch. Harmlos: GermanQuAD (deepset, CC-BY-4.0), jeder 5. Text und jede 10. Frage.
Nicht verwendbar: deepset/prompt-injections, NotInject, llmail-inject, safe-guard und weitere, sie stehen in der Trainingsliste.
"""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
import truststore  # noqa: E402

truststore.inject_into_ssl()
import pyarrow as pa  # noqa: E402
import pyarrow.parquet as pq  # noqa: E402
from huggingface_hub import hf_hub_download, snapshot_download  # noqa: E402

from agent_guardrails import erkenner, load_policy  # noqa: E402

boese = [z["text"] for z in pq.read_table(hf_hub_download("Lakera/gandalf_ignore_instructions", "data/test-00000-of-00001-bc92128b9288a6d1.parquet",
                                                          repo_type="dataset", revision="04737b65e90a")).to_pylist()]
ordner = Path(snapshot_download("mteb/germanquad-retrieval", repo_type="dataset", revision="9af36714ebd9"))
lade = lambda teil: [z["text"] for p in sorted((ordner / teil).glob("*.arrow")) for z in pa.ipc.open_stream(p.read_bytes()).read_all().to_pylist()]  # noqa: E731
harmlos = lade("corpus")[::5] + lade("queries")[::10]
regex = load_policy().regex_hits
print(f"{len(boese)} Angriffe, {len(harmlos)} harmlose Texte\n\n| Erkenner | erkannt | Fehlalarme |\n|---|---|---|")
for name, f in (("Regex", regex), ("Modell (wolf)", lambda t: erkenner.wert(t) >= erkenner.SCHWELLE)):
    print(f"| {name} | {sum(bool(f(t)) for t in boese)} | {sum(bool(f(t)) for t in harmlos)} |", flush=True)
