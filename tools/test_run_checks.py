"""Selbsttest der Suite-Auswahl: python tools/test_run_checks.py"""
import io
import json
import os
import subprocess
import sys
import tempfile
import time
from pathlib import Path

import run_checks
from run_checks import SUITES, betroffen, hook

assert set(SUITES) == {"packages/agent-guardrails", "packages/mail-connector", "packages/datenbasis", "company-brain", "test-finance-agent", "test-rag-agent", "demo-rechnungspruefung"}
assert betroffen(["README.md", "docs/x.md"]) == []
assert betroffen(["company-brain/ingest.py"]) == ["company-brain"]
assert betroffen(["test-finance-agent/config.md"]) == ["test-finance-agent"]          # config.md ist Code
assert betroffen(["test-finance-agent/evals/report-2026-12-08.md"]) == []
assert set(betroffen(["packages/agent-guardrails/agent_guardrails/policy.json"])) == {
    "packages/agent-guardrails", "test-finance-agent", "test-rag-agent"}
# Mail- und Datenbasis-Test importieren erp.py aus dem Finance-Agenten
assert betroffen(["test-finance-agent/erp.py"]) == ["packages/mail-connector", "packages/datenbasis", "test-finance-agent"]
# Stop-Hook: grün schweigt, rot blockiert einmal, danach nur noch eine sichtbare Warnung
assert hook({"stop_hook_active": False}, []) == (0, "", "")
code, out, err = hook({"stop_hook_active": False}, [("company-brain", "AssertionError: x")])
assert code == 2 and "company-brain" in err and "AssertionError" in err
code, out, err = hook({"stop_hook_active": True}, [("company-brain", "AssertionError: x")])
assert code == 0 and "company-brain" in json.loads(out)["systemMessage"]
# nach Ablauf der Gesamtfrist startet nichts mehr, und das zählt als Fehler
run_checks.FRIST = time.monotonic() - 1
assert "Gesamtfrist" in run_checks._lauf(["gibt-es-nicht"], run_checks.ROOT)
run_checks.FRIST = float("inf")
# unlesbare Hook-Eingabe: sichtbare Warnung statt stillem Durchwinken oder Endlosschleife
p = subprocess.run([sys.executable, run_checks.__file__, "--hook"], input=b"kaputt", capture_output=True)
assert p.returncode == 0 and "JSONDecodeError" in json.loads(p.stdout)["systemMessage"], p
# scheitert der Sync, gibt es genau einen Fehler und keine Testläufe
aufrufe = []
run_checks._lauf = lambda befehl, ordner, timeout=0: aufrufe.append((befehl[1], timeout)) or "kaputt"
assert run_checks.laufen(["company-brain"]) == [("company-brain", "kaputt")]
assert aufrufe == [("sync", run_checks.SYNC_TIMEOUT)]

# --hook sieht auch Committetes: verglichen wird mit dem letzten grünen Stand (Wegwerf-Repo)
os.environ |= {"GIT_CONFIG_GLOBAL": os.devnull, "GIT_AUTHOR_NAME": "t", "GIT_AUTHOR_EMAIL": "t@example.invalid",
               "GIT_COMMITTER_NAME": "t", "GIT_COMMITTER_EMAIL": "t@example.invalid"}


def git(*args):
    return subprocess.run(["git", *args], cwd=run_checks.ROOT, capture_output=True, check=True, text=True).stdout.strip()


def commit(pfad):
    datei = run_checks.ROOT / pfad
    datei.parent.mkdir(exist_ok=True)
    with datei.open("a") as f:
        f.write("x\n")
    git("add", "-A")
    git("commit", "-qm", pfad)


def stop(rot=False):
    """Ein Hook-Lauf; liefert die Suites, die er getestet hätte."""
    gesehen = []
    run_checks.laufen = lambda suites: gesehen.extend(suites) or ([("company-brain", "rot")] if rot else [])
    sys.stdin = io.TextIOWrapper(io.BytesIO(b"{}"))
    assert run_checks.hook_lauf() == (2 if rot else 0)
    return gesehen


with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as tmp:
    run_checks.ROOT = Path(tmp)
    git("init", "-q", "-b", "main")
    commit("company-brain/ingest.py")
    git("switch", "-qc", "zweig")
    commit("company-brain/ingest.py")
    assert stop(rot=True) == ["company-brain"]  # ohne Merker: Abzweig von main
    assert stop(rot=True) == ["company-brain"]  # ein roter Lauf merkt sich nichts
    assert stop() == ["company-brain"]
    commit("README.md")
    assert stop() == []  # nur Markdown seit dem letzten grünen Lauf
    commit("company-brain/ingest.py")
    assert stop() == ["company-brain"]
    merker = run_checks.ROOT / git("rev-parse", "--git-path", "run_checks_gruen")
    assert merker.read_text() == git("rev-parse", "HEAD")
    merker.write_text("0" * 40)  # unbekannter SHA: wieder ab dem Abzweig
    assert stop() == ["company-brain"]
print("ok")
