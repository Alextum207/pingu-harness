"""MLflow als Oberfläche für die Traces: python tools/monitor.py [--port 5000] [--daten <Ordner>]

Startet einen lokalen MLflow-Server (nur 127.0.0.1, Telemetrie aus), legt je Agent ein Experiment an, druckt die
Umgebungsvariablen und läuft im Vordergrund. Ctrl+C beendet ihn samt Kindprozessen. Nur Standardbibliothek.
"""
import argparse
import ctypes
import json
import os
import re
import signal
import socket
import subprocess
import sys
import time
import urllib.error
import urllib.parse
import urllib.request
from pathlib import Path

REPO = Path(__file__).resolve().parent.parent
MLFLOW = "mlflow==3.19.0"
HTTP = urllib.request.build_opener(urllib.request.ProxyHandler({}))   # localhost nie über einen Proxy


def agenten() -> list[str]:
    """agent_id aus dem identity-Block jeder */config.md."""
    muster = re.compile(r"^identity:[ \t]*\n(?:[ \t]+.*\n)*?[ \t]+agent_id:[ \t]*[\"']?([\w.-]+)", re.M)
    treffer = (muster.search(p.read_text(encoding="utf-8")) for p in sorted(REPO.glob("*/config.md")))
    return [m.group(1) for m in treffer if m]


def belegt(port: int) -> bool:
    """Lauscht schon jemand (auch auf 0.0.0.0)? Dann nie mitbenutzen."""
    with socket.socket() as s:
        s.settimeout(1)
        if s.connect_ex(("127.0.0.1", port)) == 0:
            return True
    with socket.socket() as s:
        try:
            s.bind(("127.0.0.1", port))
        except OSError:
            return True
    return False


def kinder_mitnehmen() -> None:
    """Windows: diesen Prozess in ein Job-Objekt legen. Alle Kinder (uvx → python → Worker) erben es, und Windows
    beendet sie, sobald monitor.py endet, auch beim Schließen des Fensters."""
    k = ctypes.WinDLL("kernel32", use_last_error=True)
    k.CreateJobObjectW.restype = k.GetCurrentProcess.restype = ctypes.c_void_p
    k.SetInformationJobObject.argtypes = [ctypes.c_void_p, ctypes.c_int, ctypes.c_void_p, ctypes.c_uint32]
    k.AssignProcessToJobObject.argtypes = [ctypes.c_void_p, ctypes.c_void_p]
    info = (ctypes.c_ubyte * (144 if ctypes.sizeof(ctypes.c_void_p) == 8 else 112))()   # EXTENDED_LIMIT_INFORMATION
    ctypes.c_uint32.from_buffer(info, 16).value = 0x2000                                # KILL_ON_JOB_CLOSE
    job = k.CreateJobObjectW(None, None)                       # Handle bleibt bis zum Prozessende offen
    if not (job and k.SetInformationJobObject(job, 9, info, len(info))
            and k.AssignProcessToJobObject(job, k.GetCurrentProcess())):
        raise ctypes.WinError(ctypes.get_last_error())


def api(basis: str, pfad: str, daten: dict | None = None) -> dict:
    anfrage = urllib.request.Request(basis + "/api/2.0/mlflow/" + pfad,
                                     data=json.dumps(daten).encode() if daten else None,
                                     headers={"Content-Type": "application/json"})
    with HTTP.open(anfrage, timeout=30) as r:
        return json.load(r)


def experiment(basis: str, name: str) -> str:
    try:
        q = urllib.parse.urlencode({"experiment_name": name})
        return api(basis, f"experiments/get-by-name?{q}")["experiment"]["experiment_id"]
    except urllib.error.HTTPError as e:
        if e.code != 404:
            raise
    return api(basis, "experiments/create", {"name": name})["experiment_id"]


def warte(basis: str, server: subprocess.Popen) -> None:
    ende = time.monotonic() + 600                              # erster Start lädt MLflow herunter
    while server.poll() is None and time.monotonic() < ende:
        try:
            with HTTP.open(basis + "/health", timeout=2):
                return
        except OSError:
            time.sleep(1)
    sys.exit(f"MLflow antwortet nicht (Exit-Code {server.poll()}).")


def main() -> None:
    p = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    p.add_argument("--port", type=int, default=5000)
    p.add_argument("--daten", type=Path, default=Path.home() / ".agent-harness" / "mlflow")
    args = p.parse_args()
    if belegt(args.port):
        sys.exit(f"Port {args.port} ist belegt. Dort nichts angefasst; anderen Port mit --port wählen.")
    daten = args.daten.expanduser().resolve()
    daten.mkdir(parents=True, exist_ok=True)

    env = {**os.environ, "MLFLOW_DISABLE_TELEMETRY": "true", "UV_SYSTEM_CERTS": "true",   # TLS-Proxy und
           "UV_LINK_MODE": "copy"}                                                              # OneDrive, siehe AGENTS.md
    env.pop("SSL_CERT_FILE", None)
    if os.name == "nt":
        kinder_mitnehmen()
    signal.signal(signal.SIGTERM, lambda *_: sys.exit(0))
    server = subprocess.Popen(
        ["uvx", "--from", MLFLOW, "mlflow", "server", "--host", "127.0.0.1", "--port", str(args.port),
         "--backend-store-uri", f"sqlite:///{(daten / 'mlflow.db').as_posix()}"],
        cwd=daten, env=env, start_new_session=os.name != "nt")     # cwd: Artefakte landen im Datenordner
    basis = f"http://127.0.0.1:{args.port}"
    try:
        warte(basis, server)
        zeilen = [f"\nMLflow läuft: {basis}   (Daten: {daten}, Ende mit Ctrl+C)",
                  "PowerShell, je Agent in dem Fenster setzen, in dem er läuft:"]
        for name in agenten():
            zeilen += [f"\n# {name}",
                       f'$env:OTEL_EXPORTER_OTLP_TRACES_ENDPOINT = "{basis}/v1/traces"',
                       f'$env:OTEL_EXPORTER_OTLP_TRACES_HEADERS = "x-mlflow-experiment-id={experiment(basis, name)}"']
        print("\n".join(zeilen), flush=True)
        sys.exit(f"MLflow wurde beendet (Exit-Code {server.wait()}).")
    except KeyboardInterrupt:
        pass
    finally:
        if os.name != "nt" and server.poll() is None:
            os.killpg(server.pid, signal.SIGTERM)


if __name__ == "__main__":
    for strom in (sys.stdout, sys.stderr):
        strom.reconfigure(errors="replace")                    # cp1252-Konsole: nie am Zeichensatz scheitern
    main()
