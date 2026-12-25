"""Selbsttest der Suite-Auswahl: python tools/test_run_checks.py"""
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
print("ok")
