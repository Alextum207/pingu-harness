import tempfile
from pathlib import Path
from run_skill_eval import baue_plugin, zusammenfassung

HIER = Path(__file__).resolve().parent
with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as d:
    p = baue_plugin(HIER.parent / "build-agent", HIER / "cases", Path(d))
    assert (p / ".claude-plugin" / "plugin.json").exists()
    assert (p / "skills" / "build-agent" / "SKILL.md").exists()
    assert len(list((p / "evals").glob("*/prompt.md"))) == 5

voll = {"partial": False, "costUsd": 1.2, "aggregates": {"overallScore": .8, "casesPassed": 4, "casesTotal": 5, "meanDelta": .3},
        "cases": [{"name": "mail-agent", "aggregates": {"score": .8, "delta": .3}}]}
assert "+0.30" in zusammenfassung(voll) and "mail-agent" in zusammenfassung(voll)
abbruch = zusammenfassung({**voll, "partial": True, "partialReason": "cost"})
assert "unvollständig" in abbruch and "+0.30" not in abbruch

# Lauffehler (z. B. Rate-Limit) setzen partial nicht, müssen aber im Report stehen.
fehler = zusammenfassung({**voll, "cases": [{**voll["cases"][0], "arms": {"with": [{"error": None}], "without": [{"error": "rate limit"}]}}]})
assert "rate limit" in fehler and "mail-agent, without, Lauf 1" in fehler
