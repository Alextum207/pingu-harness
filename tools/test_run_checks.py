"""Selbsttest der Suite-Auswahl: python tools/test_run_checks.py"""
import run_checks
from run_checks import SUITES, betroffen

assert set(SUITES) == {"packages/agent-guardrails", "packages/mail-connector", "company-brain", "test-finance-agent", "test-rag-agent"}
assert betroffen(["README.md", "docs/x.md"]) == []
assert betroffen(["company-brain/ingest.py"]) == ["company-brain"]
assert betroffen(["test-finance-agent/config.md"]) == ["test-finance-agent"]          # config.md ist Code
assert betroffen(["test-finance-agent/evals/report-2026-12-08.md"]) == []
assert set(betroffen(["packages/agent-guardrails/agent_guardrails/policy.json"])) == {
    "packages/agent-guardrails", "test-finance-agent", "test-rag-agent"}
# der Mail-Test importiert erp.py aus dem Finance-Agenten
assert betroffen(["test-finance-agent/erp.py"]) == ["packages/mail-connector", "test-finance-agent"]
# scheitert der Sync, gibt es genau einen Fehler und keine Testläufe
aufrufe = []
run_checks._lauf = lambda befehl, ordner, timeout=0: aufrufe.append((befehl[1], timeout)) or "kaputt"
assert run_checks.laufen(["company-brain"]) == [("company-brain", "kaputt")]
assert aufrufe == [("sync", run_checks.SYNC_TIMEOUT)]
print("ok")
