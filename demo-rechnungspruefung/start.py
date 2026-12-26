"""Ein Befehl: uv run start.py  (prüft kurz, startet, öffnet den Browser)"""
import socket
import subprocess
import sys
import threading
import webbrowser

import uvicorn

if __name__ == "__main__":
    if subprocess.run([sys.executable, "test_demo.py"]).returncode:
        sys.exit("Selbsttest rot, Start abgebrochen.")
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        port = s.getsockname()[1]
    if "--kein-browser" not in sys.argv:
        threading.Timer(1.5, webbrowser.open, [f"http://127.0.0.1:{port}"]).start()
    print(f"Läuft auf http://127.0.0.1:{port}  (Ende mit Strg+C)", flush=True)
    uvicorn.run("app:app", host="127.0.0.1", port=port, log_level="warning")
