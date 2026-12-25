"""Selbsttest der Suite-Auswahl: python tools/test_run_checks.py"""
import json
import subprocess
import sys
import time

import run_checks
from run_checks import SUITES, betroffen, hook

assert set(SUITES) == {"packages/agent-guardrails", "packages/mail-connector", "company-brain", "test-finance-agent", "test-rag-agent"}
assert betroffen(["README.md", "docs/x.md"]) == []
assert betroffen(["company-brain/ingest.py"]) == ["company-brain"]
assert betroffen(["test-finance-agent/config.md"]) == ["test-finance-agent"]          # config.md ist Code
assert betroffen(["test-finance-agent/evals/report-2026-12-08.md"]) == []
assert set(betroffen(["packages/agent-guardrails/agent_guardrails/policy.json"])) == {
    "packages/agent-guardrails", "test-finance-agent", "test-rag-agent"}
# der Mail-Test importiert erp.py aus dem Finance-Agenten
assert betroffen(["test-finance-agent/erp.py"]) == ["packages/mail-connector", "test-finance-agent"]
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
print("ok")
