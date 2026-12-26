"""Alle Selbsttests ohne Model-Calls über ein Skript (lokal und in CI).

python tools/run_checks.py               nur Suites mit Änderungen gegenüber HEAD
python tools/run_checks.py --alle        alle Suites
python tools/run_checks.py --nur <suite> eine Suite
python tools/run_checks.py --hook        Stop-Hook für Claude Code (.claude/settings.json), Hook-JSON auf stdin
"""
import argparse
import contextlib
import json
import os
import signal
import subprocess
import sys
import tempfile
import time
import traceback
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
TIMEOUT = 300  # Sekunden je Testdatei
SYNC_TIMEOUT = 1200  # Sekunden je Suite für die Installation (kalt: docling/torch dauert Minuten)
# Gesamtlimit im Hook: ein Hook, der in seinen Timeout läuft (600 s, settings.json), blockiert nicht
HOOK_FRIST = 540
FRIST = float("inf")  # time.monotonic()-Zeitpunkt, nur im Hook-Modus gesetzt

# Projektordner -> Pfade, deren Änderung die Suite auslöst (Ordner; erp.py, weil Mail- und Datenbasis-Test es importieren)
SUITES: dict[str, list[str]] = {
    "packages/agent-guardrails": ["packages/agent-guardrails"],
    "packages/mail-connector": ["packages/mail-connector", "test-finance-agent/erp.py"],
    "packages/datenbasis": ["packages/datenbasis", "test-finance-agent/erp.py"],
    "company-brain": ["company-brain"],
    "test-finance-agent": ["test-finance-agent", "packages/agent-guardrails"],
    "test-rag-agent": ["test-rag-agent", "packages/agent-guardrails"],
    "demo-rechnungspruefung": ["demo-rechnungspruefung"],
}
ZUSATZ = {"packages/agent-guardrails": [["evals/run_guardrail_evals.py", "--ci"]]}


def betroffen(geaendert: list[str]) -> list[str]:
    """Suites zu den geänderten Pfaden (relativ zum Repo, mit /). Von den .md-Dateien zählt nur config.md."""
    code = [p for p in geaendert if not p.endswith(".md") or p.rsplit("/", 1)[-1] == "config.md"]
    return [s for s, pfade in SUITES.items() if any(p == q or p.startswith(q + "/") for p in code for q in pfade)]


def _git(*args: str, check: bool = True) -> str:
    lauf = subprocess.run(["git", *args], cwd=ROOT, capture_output=True, check=check, timeout=30)
    return lauf.stdout.decode("utf-8", "replace")


def vergleichsbasis(merker: Path) -> str:
    """Für den Hook, damit auch Committetes zählt: letzter grüner Stand, sonst Abzweig von main."""
    sha = merker.read_text(errors="replace").strip() if merker.exists() else ""
    if sha and _git("rev-parse", "--verify", "--quiet", f"{sha}^{{commit}}", check=False):
        return sha
    for zweig in ("main", "origin/main"):
        if sha := _git("merge-base", "HEAD", zweig, check=False).strip():
            return sha
    return "HEAD"


def geaenderte(basis: str = "HEAD") -> list[str]:
    # -z: sonst setzt git Pfade mit Umlauten in Anführungszeichen; --no-renames: auch der alte Pfad zählt
    pfade = []
    for args in (["diff", "--name-only", "--no-renames", "-z", basis], ["ls-files", "--others", "--exclude-standard", "-z"]):
        pfade += _git(*args).split("\0")
    return [p for p in pfade if p]


def _lauf(befehl: list[str], ordner: Path, timeout: int = TIMEOUT) -> str | None:
    """None bei Erfolg, sonst die letzten 40 Ausgabezeilen."""
    rest = FRIST - time.monotonic()
    if rest <= 0:
        return f"{' '.join(befehl)}: nicht gestartet, Gesamtfrist {HOOK_FRIST} s abgelaufen"
    timeout = min(timeout, rest)
    env = {k: v for k, v in os.environ.items() if k not in ("SSL_CERT_FILE", "VIRTUAL_ENV")}
    env |= {"UV_LINK_MODE": "copy", "PYTHONIOENCODING": "utf-8", "INJECTION_MODELL": "aus"}     # Tests ohne Modell-Download
    # Ausgabe in eine Datei statt Pipe: ein hängender Enkelprozess kann den Timeout so nicht blockieren
    with tempfile.TemporaryFile() as log:
        grund = None
        try:
            p = subprocess.Popen(befehl, cwd=ordner, env=env, stdin=subprocess.DEVNULL, stdout=log,
                                 stderr=subprocess.STDOUT, start_new_session=True)
            try:
                if p.wait(timeout) != 0:
                    grund = f"Exit {p.returncode}"
            except subprocess.TimeoutExpired:
                grund = f"Timeout nach {timeout:.0f} s"
                # uv startet Python als Kindprozess: den ganzen Baum beenden
                if os.name == "nt":
                    subprocess.run(["taskkill", "/T", "/F", "/PID", str(p.pid)], capture_output=True)
                else:
                    os.killpg(p.pid, signal.SIGKILL)
                p.wait()
        except FileNotFoundError:
            grund = f"{befehl[0]} nicht gefunden"
        if grund is None:
            return None
        log.seek(0)
        zeilen = log.read().decode("utf-8", "replace").splitlines()
    return "\n".join([*zeilen[-40:], f"{' '.join(befehl)}: {grund}"])


def _suite(suite: str) -> list[tuple[str, str]]:
    ordner, start, fehler = ROOT / suite, time.monotonic(), []
    laeufe = [[t.name] for t in sorted(ordner.glob("test_*.py"))]
    if not laeufe:
        fehler.append((suite, "keine test_*.py gefunden"))
    # Installation vorab mit eigenem Limit, damit sie nicht in die Zeit der ersten Testdatei fällt
    sync = _lauf(["uv", "sync", "--frozen", "--inexact", "--system-certs"], ordner, SYNC_TIMEOUT)
    if sync is not None:
        fehler.append((suite, sync))
    else:
        for args in laeufe + ZUSATZ.get(suite, []):
            aus = _lauf(["uv", "run", "--frozen", "--system-certs", "python", *args], ordner)
            if aus is not None:
                fehler.append((suite, aus))
    print(f"{'FEHLER' if fehler else 'ok'}  {suite}  ({time.monotonic() - start:.1f} s)", flush=True)
    return fehler


def laufen(suites: list[str]) -> list[tuple[str, str]]:
    """Zwei Suites gleichzeitig (eine dauert über 5 Minuten, nacheinander reißt der Hook seine Frist); liefert je Fehler (Suite, letzte Zeilen)."""
    with ThreadPoolExecutor(2) as ex:
        return [f for teil in ex.map(_suite, suites) for f in teil]


def hook(eingabe: dict, fehler: list[tuple[str, str]]) -> tuple[int, str, str]:
    """(Exit-Code, stdout, stderr) für den Stop-Hook: einmal blockieren, danach nur noch warnen."""
    if not fehler:
        return 0, "", ""
    if not eingabe.get("stop_hook_active"):
        text = "\n\n".join(f"--- {suite} ---\n{aus}" for suite, aus in fehler)
        return 2, "", f"Noch nicht fertig, die Selbsttests sind rot. Ursache beheben.\n{text}"
    kurz = "; ".join(f"{suite}: {aus.strip().splitlines()[-1] if aus.strip() else 'rot'}" for suite, aus in fehler)
    return 0, json.dumps({"systemMessage": f"WARNUNG: Selbsttests weiter rot. {kurz}"}), ""


def hook_lauf() -> int:
    global FRIST
    FRIST = time.monotonic() + HOOK_FRIST
    eingabe = {"stop_hook_active": True}  # unlesbare Eingabe: nur warnen, sonst droht eine Endlosschleife
    try:
        eingabe = dict(json.load(sys.stdin.buffer))  # Bytes: das JSON ist UTF-8, die Konsole cp1252
        with contextlib.redirect_stdout(sys.stderr):  # stdout gehört dem Hook-JSON
            merker = ROOT / _git("rev-parse", "--git-path", "run_checks_gruen").strip()  # je Worktree
            stand = _git("rev-parse", "HEAD").strip()  # vor den Tests gelesen
            fehler = laufen(betroffen(geaenderte(vergleichsbasis(merker))))
            if not fehler:
                merker.write_text(stand)
    except Exception:  # ein Absturz wäre Exit 1, und das winkt Claude Code durch
        fehler = [("run_checks.py", traceback.format_exc())]
    code, aus, err = hook(eingabe, fehler)
    if aus:
        print(aus)
    if err:
        print(err, file=sys.stderr)
    return code


def main() -> int:
    for strom in (sys.stdout, sys.stderr):
        strom.reconfigure(encoding="utf-8", errors="replace")  # Windows-Konsole: cp1252
    ap = argparse.ArgumentParser(description="Selbsttests ohne Model-Calls")
    wahl = ap.add_mutually_exclusive_group()
    wahl.add_argument("--alle", action="store_true", help="alle Suites")
    wahl.add_argument("--nur", choices=list(SUITES), help="eine Suite")
    wahl.add_argument("--hook", action="store_true", help="Stop-Hook von Claude Code")
    args = ap.parse_args()
    if args.hook:
        return hook_lauf()
    suites = list(SUITES) if args.alle else [args.nur] if args.nur else betroffen(geaenderte())
    if not suites:
        print("keine Suite betroffen")
        return 0
    fehler = laufen(suites)
    for suite, aus in fehler:
        print(f"\n--- {suite} ---\n{aus}")
    return 1 if fehler else 0


if __name__ == "__main__":
    sys.exit(main())
