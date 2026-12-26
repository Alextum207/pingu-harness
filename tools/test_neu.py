"""Selbsttest: python tools/test_neu.py"""
import tempfile
from pathlib import Path

from neu import lege_an

with tempfile.TemporaryDirectory() as t:
    z = lege_an("mein-agent", Path(t))
    assert {"app.py", "agent.py", "start.py", "index.html", "uv.lock"} <= {p.name for p in z.iterdir()} and not (z / ".venv").exists()
    assert all('name = "mein-agent"' in (z / d).read_text(encoding="utf-8") for d in ("pyproject.toml", "uv.lock"))
    for schlecht in ("mein-agent", "../weg", "Mein Agent"):
        try:
            lege_an(schlecht, Path(t))
            raise SystemExit(f"{schlecht} hätte scheitern müssen")
        except ValueError:
            pass
print("neu: ok")
