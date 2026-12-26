"""Neuen Agenten aus der Startvorlage anlegen und starten: python tools/neu.py mein-agent [--kein-start]

Legt den Ordner neben dem Harness-Repo an, damit er nicht versehentlich mit veröffentlicht wird. Nur Standardbibliothek.
"""
import os
import re
import shutil
import subprocess
import sys
from pathlib import Path

REPO = Path(__file__).resolve().parent.parent
VORLAGE = REPO / "demo-rechnungspruefung"


def lege_an(name: str, eltern: Path) -> Path:
    if not re.fullmatch(r"[a-z][a-z0-9-]{1,40}", name):
        raise ValueError("Name: klein, nur a-z, 0-9 und Bindestrich, z. B. mein-agent")
    ziel = eltern / name
    if ziel.exists():
        raise ValueError(f"{ziel} gibt es schon")
    shutil.copytree(VORLAGE, ziel, ignore=shutil.ignore_patterns(".venv", "traces", "__pycache__", ".vercel", ".env*"))
    for datei in ("pyproject.toml", "uv.lock"):
        p = ziel / datei
        p.write_text(p.read_text(encoding="utf-8").replace('name = "demo-rechnungspruefung"', f'name = "{name}"'), encoding="utf-8", newline="\n")
    return ziel


if __name__ == "__main__":
    namen = [a for a in sys.argv[1:] if not a.startswith("--")]
    if len(namen) != 1:
        sys.exit(__doc__)
    if not shutil.which("uv"):
        sys.exit("uv fehlt: https://docs.astral.sh/uv/getting-started/installation/")
    try:
        ziel = lege_an(namen[0], REPO.parent)
    except ValueError as e:
        sys.exit(str(e))
    print(f"Angelegt: {ziel}")
    if "--kein-start" not in sys.argv:
        umgebung = {k: v for k, v in os.environ.items() if k != "SSL_CERT_FILE"}
        sys.exit(subprocess.run(["uv", "run", "--system-certs", "start.py"], cwd=ziel, env=umgebung).returncode)
