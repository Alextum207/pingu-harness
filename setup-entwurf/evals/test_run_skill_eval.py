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

def mit_laeufen(mit, ohne, **extra):
    return zusammenfassung({**voll, **extra, "model": "haiku",
                            "cases": [{**voll["cases"][0], "arms": {"with": mit, "without": ohne}}]})


bewertet = [{"name": "skill-genutzt", "passed": True}]
# Fehler ohne Bewertung (Rate-Limit, API) macht den Report ungültig.
api = mit_laeufen([{"error": None, "graders": bewertet}], [{"error": "rate limit"}])
assert "unvollständig" in api and "api_error" in api and "+0.30" not in api
assert "rate limit" in api and "mail-agent, without, Lauf 1" in api
# Bewertete Läufe mit Fehler (Timeout) bleiben gültig, stehen aber im Report.
zeit = mit_laeufen([{"error": "timed out", "graders": bewertet}, {"error": None, "graders": []}], [])
assert "unvollständig" not in zeit and "+0.30" in zeit and "timed out" in zeit
assert "| 1/2 |" in zeit and "Modell haiku" in zeit
# Volllauf ohne alle Fälle ist unvollständig.
assert "unvollständig" in zusammenfassung({**voll, "erwarteteFaelle": 5})

# Schrittgrenze: eine eigene Grenze zählt nur, wenn der Code sie vergleicht
import re
muster = re.search(r"(?m)^pattern: '(.*)'$", (HIER / "cases/mail-agent/graders/schrittgrenze.md").read_text(encoding="utf-8")).group(1)
ohne = """MAX_LLM_CALLS = 5  # nie geprüft
# if calls >= MAX_LLM_CALLS:
if len(text) > MAX_MAIL_CHARS:
    text = text[:MAX_MAIL_CHARS]
llm = Chat(max_tokens=MAX_OUTPUT_TOKENS)
"""
assert not re.search(muster, ohne, re.M)
for mit in ("if calls >= MAX_LLM_CALLS:", "if spent + est > MAX_COST_PER_MAIL_USD:", "for i in range(MAX_TOOL_ROUNDS):"):
    assert re.search(muster, "    " + mit, re.M), mit
