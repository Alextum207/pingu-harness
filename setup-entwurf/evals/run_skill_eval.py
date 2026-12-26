"""Misst, ob der Skill build-agent hilft: `claude plugin eval` mit und ohne Plugin.

Aufruf: python run_skill_eval.py [--case NAME] [--model M] [--max-cost-usd N]
Modell ist ohne --model immer haiku.
"""
import argparse
import json
import os
import shutil
import subprocess
import sys
import tempfile
from datetime import datetime
from pathlib import Path

HIER = Path(__file__).resolve().parent


def baue_plugin(skill: Path, cases: Path, ziel: Path) -> Path:
    """Legt in `ziel` ein Plugin aus Skill-Entwurf und Fällen an (Entwurf bleibt unverändert)."""
    (ziel / ".claude-plugin").mkdir(parents=True, exist_ok=True)
    (ziel / ".claude-plugin" / "plugin.json").write_text(
        json.dumps({"name": "build-agent-eval", "version": "0.1.0"}), encoding="utf-8")
    shutil.copytree(skill, ziel / "skills" / "build-agent", dirs_exist_ok=True)
    shutil.copytree(cases, ziel / "evals", dirs_exist_ok=True)
    return ziel


def _zahl(wert, muster="{:.2f}"):
    return "—" if wert is None else muster.format(wert)


def zusammenfassung(ergebnis: dict) -> str:
    """Markdown-Report. Unvollständige Läufe zeigen kein Delta."""
    faelle = ergebnis.get("cases", [])
    teil = bool(ergebnis.get("partial"))
    grund = ergebnis.get("partialReason", "unbekannt")
    # Rate-Limit/API-Fehler: 0 Punkte ohne Bewertung, claude setzt dafür kein `partial`.
    if not teil and any(l.get("error") and not l.get("graders")
                        for f in faelle for laeufe in f.get("arms", {}).values() for l in laeufe):
        teil, grund = True, "api_error"
    erwartet = ergebnis.get("erwarteteFaelle")
    if not teil and erwartet and len(faelle) != erwartet:
        teil, grund = True, f"{len(faelle)} von {erwartet} Fällen"
    a = ergebnis.get("aggregates", {})
    z = ["# Skill-Eval build-agent: mit und ohne", ""]
    if teil:
        z += [f"**Lauf unvollständig** ({grund}): kein Vergleich möglich.", ""]
    else:
        z += [f"Score mit Skill: {_zahl(a.get('overallScore'))}, mittleres Delta: {_zahl(a.get('meanDelta'), '{:+.2f}')}, "
              f"Fälle bestanden: {a.get('casesPassed')}/{a.get('casesTotal')}", ""]
    z += [f"Kosten (Listenpreis): {_zahl(ergebnis.get('costUsd'))} $, Dauer: {_zahl(ergebnis.get('durationSeconds'), '{:.0f}')} s, "
          f"Claude Code {ergebnis.get('claudeVersion', '?')}, Modell {ergebnis.get('model', '?')}", "",
          "| Fall | Score mit | Delta | Skill genutzt |", "|---|---|---|---|"]
    fehler = []
    for fall in faelle:
        fa = fall.get("aggregates", {})
        delta = None if teil else fa.get("delta")
        score = None if teil else fa.get("score")
        mit = fall.get("arms", {}).get("with", [])
        genutzt = sum(any(g.get("name") == "skill-genutzt" and g.get("passed") for g in l.get("graders") or [])
                      for l in mit)
        z.append(f"| {fall['name']} | {_zahl(score)} | {_zahl(delta, '{:+.2f}')} | {genutzt}/{len(mit)} |")
        for arm, laeufe in fall.get("arms", {}).items():
            fehler += [f"- {fall['name']}, {arm}, Lauf {i}: {l['error']}"
                       for i, l in enumerate(laeufe, 1) if l.get("error")]
    if fehler:
        z += ["", "## Lauffehler (Scores mit Vorsicht lesen)", ""] + fehler
    return "\n".join(z) + "\n"


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--case")
    ap.add_argument("--model", default="haiku")
    ap.add_argument("--max-cost-usd")
    args = ap.parse_args()

    lauf = HIER / "results" / datetime.now().strftime("%Y-%m-%d_%H%M%S")
    lauf.mkdir(parents=True)
    ergebnis_datei = lauf / "ergebnis.json"
    # Ohne API-Key läuft alles über das Abo.
    env = {k: v for k, v in os.environ.items() if k not in ("ANTHROPIC_API_KEY", "SSL_CERT_FILE")}

    with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as d:
        plugin = baue_plugin(HIER.parent / "build-agent", HIER / "cases", Path(d))
        befehl = [shutil.which("claude"), "plugin", "eval", str(plugin), "--trust-plugin", "--no-publish",
                  "--keep-temp", "--allow-tools", "Write", "Edit", "--json", str(ergebnis_datei), "--output-dir", str(lauf)]
        for name in ("case", "model", "max_cost_usd"):
            if getattr(args, name):
                befehl += [f"--{name.replace('_', '-')}", getattr(args, name)]
        code = subprocess.run(befehl, env=env).returncode

    if not ergebnis_datei.exists():
        print(f"Kein Ergebnis, claude endete mit Exit {code}.", file=sys.stderr)
        return code or 1
    ergebnis = json.loads(ergebnis_datei.read_text(encoding="utf-8"))
    if code == 2:
        ergebnis["partial"] = True
    ergebnis["model"] = args.model
    if not args.case:
        ergebnis["erwarteteFaelle"] = len(list((HIER / "cases").glob("*/prompt.md")))
    # Nur auf die Konsole: die Pfade enthalten den Benutzernamen.
    for fall in ergebnis.get("cases", []):
        for arm, laeufe in fall.get("arms", {}).items():
            for i, l in enumerate(laeufe, 1):
                if l.get("tracePath"):
                    print(f"Sandbox {fall['name']}, {arm}, Lauf {i}: {Path(l['tracePath']).parents[1]}")
    text = zusammenfassung(ergebnis)
    # Nur der Volllauf kommt ins Repo, Teilläufe bleiben in results/.
    report = lauf / "report.md" if args.case else HIER / f"report-{datetime.now():%Y-%m-%d}.md"
    report.write_text(text, encoding="utf-8")
    print(text)
    print(f"Report: {report}\nExit von claude: {code}")
    return code


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8")
    sys.exit(main())
