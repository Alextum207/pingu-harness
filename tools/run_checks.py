"""Alle Selbsttests ohne Model-Calls über ein Skript (lokal und in CI).

python tools/run_checks.py               nur Suites mit Änderungen gegenüber HEAD
python tools/run_checks.py --alle        alle Suites
python tools/run_checks.py --nur <suite> eine Suite
"""
import argparse
import os
import signal
import subprocess
import sys
import tempfile
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
TIMEOUT = 300  # Sekunden je Testdatei
SYNC_TIMEOUT = 1200  # Sekunden je Suite für die Installation (kalt: docling/torch dauert Minuten)

# Projektordner -> Pfade, deren Änderung die Suite auslöst (Ordner; erp.py, weil der Mail-Test es importiert)
SUITES: dict[str, list[str]] = {
    "packages/agent-guardrails": ["packages/agent-guardrails"],
    "packages/mail-connector": ["packages/mail-connector", "test-finance-agent/erp.py"],
    "company-brain": ["company-brain"],
    "test-finance-agent": ["test-finance-agent", "packages/agent-guardrails"],
    "test-rag-agent": ["test-rag-agent", "packages/agent-guardrails"],
}
ZUSATZ = {"packages/agent-guardrails": [["evals/run_guardrail_evals.py", "--ci"]]}


def betroffen(geaendert: list[str]) -> list[str]:
    """Suites zu den geänderten Pfaden (relativ zum Repo, mit /). Von den .md-Dateien zählt nur config.md."""
    code = [p for p in geaendert if not p.endswith(".md") or p.rsplit("/", 1)[-1] == "config.md"]
    return [s for s, pfade in SUITES.items() if any(p == q or p.startswith(q + "/") for p in code for q in pfade)]


def geaenderte() -> list[str]:
    # -z: sonst setzt git Pfade mit Umlauten in Anführungszeichen; --no-renames: auch der alte Pfad zählt
    pfade = []
    for args in (["diff", "--name-only", "--no-renames", "-z", "HEAD"], ["ls-files", "--others", "--exclude-standard", "-z"]):
        aus = subprocess.run(["git", *args], cwd=ROOT, capture_output=True, check=True).stdout
        pfade += aus.decode("utf-8", "replace").split("\0")
    return [p for p in pfade if p]


def _lauf(befehl: list[str], ordner: Path, timeout: int = TIMEOUT) -> str | None:
    """None bei Erfolg, sonst die letzten 40 Ausgabezeilen."""
    env = {k: v for k, v in os.environ.items() if k not in ("SSL_CERT_FILE", "VIRTUAL_ENV")}
    env |= {"UV_LINK_MODE": "copy", "PYTHONIOENCODING": "utf-8"}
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
                grund = f"Timeout nach {timeout} s"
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


def laufen(suites: list[str]) -> list[tuple[str, str]]:
    """Führt die Suites nacheinander aus; liefert je Fehler (Suite, letzte Ausgabezeilen)."""
    fehler = []
    for suite in suites:
        ordner, start, vorher = ROOT / suite, time.monotonic(), len(fehler)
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
        print(f"{'FEHLER' if len(fehler) > vorher else 'ok'}  {suite}  ({time.monotonic() - start:.1f} s)", flush=True)
    return fehler


def main() -> int:
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")  # Windows-Konsole: cp1252
    ap = argparse.ArgumentParser(description="Selbsttests ohne Model-Calls")
    wahl = ap.add_mutually_exclusive_group()
    wahl.add_argument("--alle", action="store_true", help="alle Suites")
    wahl.add_argument("--nur", choices=list(SUITES), help="eine Suite")
    args = ap.parse_args()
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
