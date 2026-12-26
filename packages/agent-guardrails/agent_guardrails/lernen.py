"""Lernschleife: maskierter Inhalt je Lauf, neben dem Trace (Plan D).

Traces enthalten bewusst keine Inhalte. Sie liegen in <ordner>/content/<case_id>.json, der Span trägt nur den Hash.
Geschrieben wird nur bei `personal_data: nein`. Der Ordner gehört nie in Git.

Datensätze enthalten nur Ziele, die ein Mensch geschrieben hat. Claude-Ausgaben sind gesperrt, ohne Schalter zum Umgehen:
Die Usage Policy verbietet das Training mit ihnen ohne Genehmigung (https://www.anthropic.com/legal/aup, gültig ab 2026-12-08).
"""
import argparse
import hashlib
import json
import logging
import os
import re
import sys
import time
from pathlib import Path
from typing import Literal

from . import TAINT_NOTE, Policy, load_policy

SCHEMA_VERSION = 1
URTEILE = ("gut", "schlecht", "unklar")
_ROLLEN = {"human": "user", "ai": "assistant"}     # system und tool heißen schon so


def _datei(ordner: Path, case_id: str) -> Path:
    if not re.fullmatch(r"[A-Za-z0-9_-]+", case_id):
        raise ValueError(f"ungültige case_id: {case_id!r}")
    return Path(ordner) / "content" / f"{case_id}.json"


def maskiere(wert, policy: Policy):
    """Nur Textfelder maskieren, nie fertiges JSON. Ein String mit JSON-Objekt oder -Liste (Tool-Ergebnis) wird feldweise
    maskiert: ein Umbruch steht darin als die zwei Zeichen \\n, dahinter greifen IBAN- und Telefonmuster nicht."""
    if isinstance(wert, str):
        if wert.startswith(TAINT_NOTE):        # Warnhinweis der GuardrailMiddleware vor dem Tool-Ergebnis
            return TAINT_NOTE + maskiere(wert[len(TAINT_NOTE):], policy)
        try:
            if isinstance(daten := json.loads(wert), (dict, list)):
                return json.dumps(maskiere(daten, policy), ensure_ascii=False)
        except (ValueError, RecursionError):   # kein JSON oder absurd tief verschachtelt: normaler Text
            pass
        return policy.mask(wert)
    if isinstance(wert, dict):
        return {policy.mask(str(k)): maskiere(v, policy) for k, v in wert.items()}
    if isinstance(wert, list):
        return [maskiere(v, policy) for v in wert]
    return wert


def _nachricht(msg, policy: Policy) -> dict:
    out = {"role": _ROLLEN.get(msg.type, msg.type), "content": maskiere(msg.text, policy)}
    if calls := getattr(msg, "tool_calls", None):
        out["tool_calls"] = [{"name": c["name"], "args": maskiere(c["args"], policy)} for c in calls]
    if msg.name:
        out["name"] = msg.name
    return out


def schreibe_inhalt(ordner: Path, *, case_id: str, gruppe: str, modell: str, system: str, messages: list,
                    policy: Policy, personal_data: str) -> str:
    """Schreibt den maskierten Inhalt eines Laufs und liefert seinen SHA-256 (über system und messages)."""
    if personal_data != "nein":
        raise PermissionError(f"Inhalte nur bei personal_data: nein, nicht {personal_data!r}")
    ziel = _datei(ordner, case_id)
    inhalt = {"system": policy.mask(system), "messages": [_nachricht(m, policy) for m in messages]}
    sha = hashlib.sha256(json.dumps(inhalt, sort_keys=True, ensure_ascii=False).encode("utf-8")).hexdigest()
    satz = {"schema_version": SCHEMA_VERSION, "case_id": case_id, "gruppe": gruppe, "modell": modell,
            **inhalt, "sha256": sha, "ts": time.time()}
    ziel.parent.mkdir(parents=True, exist_ok=True)
    tmp = ziel.with_suffix(".tmp")
    try:
        tmp.write_text(json.dumps(satz, ensure_ascii=False), encoding="utf-8")
        os.replace(tmp, ziel)       # erst ganz schreiben, dann umbenennen: nie eine halbe Inhaltsdatei
    finally:
        tmp.unlink(missing_ok=True)
    return sha


def _pruefe_version(satz, quelle: str) -> dict:
    if not isinstance(satz, dict) or satz.get("schema_version") != SCHEMA_VERSION:
        raise ValueError(f"{quelle}: unbekannte schema_version")
    return satz


def lies_inhalt(ordner: Path, case_id: str) -> dict:
    datei = _datei(ordner, case_id)
    return _pruefe_version(json.loads(datei.read_text(encoding="utf-8")), datei.name)


def lies_jsonl(datei: Path) -> list[dict]:
    """Jede Zeile trägt schema_version 1. Nur eine defekte letzte Zeile (Schreibabbruch) wird mit Warnung übersprungen.
    Bytes wie in tracing.lies_spans: ein abgeschnittener Umlaut verdirbt nur seine Zeile, U+2028 trennt keine."""
    zeilen = [z for z in Path(datei).read_bytes().splitlines() if z.strip()]
    saetze = []
    for nr, zeile in enumerate(zeilen, 1):
        try:
            satz = json.loads(zeile.decode("utf-8"))
        except ValueError as e:         # JSONDecodeError und UnicodeDecodeError
            if nr < len(zeilen):
                raise ValueError(f"{Path(datei).name}: Zeile {nr} defekt") from e
            logging.getLogger(__name__).warning("%s: defekte letzte Zeile übersprungen", datei)
            break
        saetze.append(_pruefe_version(satz, f"{Path(datei).name}, Zeile {nr}"))
    return saetze


def prune_inhalt(ordner: Path, retention_days: int) -> int:
    """Aufbewahrung nach log_retention_days: löscht in content/ *.json und *.tmp, die länger nicht geändert wurden.
    Läuft beim Start des Agenten: eine gesperrte Datei wird übersprungen und beim nächsten Mal gelöscht."""
    grenze, n = time.time() - retention_days * 86400, 0
    for f in (Path(ordner) / "content").glob("*"):
        if f.suffix not in (".json", ".tmp"):
            continue
        try:
            if f.stat().st_mtime < grenze:
                f.unlink()
                n += 1
        except OSError:
            continue
    return n


def _haenge_an(datei: Path, satz: dict) -> None:
    """Hängt eine Zeile an. Fehlt am Ende der Umbruch (Absturz beim Schreiben), wird ein halber Satz abgeschnitten:
    sonst wäre er eine defekte Zeile mitten in der Datei und lies_jsonl bräche dauerhaft ab."""
    zeile = json.dumps(satz, ensure_ascii=False).encode("utf-8") + b"\n"
    # ponytail: ohne Dateisperre, ein Prüfer; bei mehreren gleichzeitig sperren oder MLflow-Feedback (Plan E)
    with open(datei, "a+b") as f:
        f.seek(0)
        alt = f.read()
        if alt and not alt.endswith(b"\n"):
            ende = alt.rfind(b"\n") + 1
            try:
                json.loads(alt[ende:].decode("utf-8"))      # ganzer Satz, nur der Umbruch fehlt
                zeile = b"\n" + zeile
            except ValueError:
                logging.getLogger(__name__).warning("%s: halbe letzte Zeile entfernt", datei)
                f.truncate(ende)
        f.write(zeile)


def urteile(ordner: Path, *, case_id: str, urteil: Literal["gut", "schlecht", "unklar"], fehlerart: str = "",
            korrektur: str = "", rolle: str = "entwickler") -> dict:
    """Urteil eines Menschen an labels.jsonl anhängen. rolle ist eine Funktion, nie ein Name."""
    if urteil not in URTEILE:
        raise ValueError(f"urteil muss eines von {URTEILE} sein, nicht {urteil!r}")
    if urteil == "schlecht" and not fehlerart.strip():
        raise ValueError("urteil schlecht braucht eine fehlerart")
    policy = load_policy()
    satz = {"schema_version": SCHEMA_VERSION, "case_id": case_id, "urteil": urteil,
            "fehlerart": policy.mask(fehlerart.strip()), "korrektur": policy.mask(korrektur.strip()), "rolle": rolle,
            "sha256": lies_inhalt(ordner, case_id)["sha256"], "ts": time.time()}
    _haenge_an(Path(ordner) / "labels.jsonl", satz)
    return satz


def labels(ordner: Path) -> dict[str, dict]:
    """Letztes Urteil je Fall, auch wenn der Inhalt schon gelöscht ist."""
    datei = Path(ordner) / "labels.jsonl"
    return {s["case_id"]: s for s in lies_jsonl(datei)} if datei.exists() else {}


def _inhalte(ordner: Path) -> list[dict]:
    """Alle lesbaren Inhalte nach case_id; kaputte und fremde Dateien mit Warnung übersprungen."""
    out = []
    for f in sorted((Path(ordner) / "content").glob("*.json")):
        try:
            r = lies_inhalt(ordner, f.stem)
            float(r["ts"]), r["sha256"], r["gruppe"], r["system"], [(m["role"], m["content"]) for m in r["messages"]]
            if r["case_id"] != f.stem:
                raise ValueError("case_id passt nicht zum Dateinamen")
        except (OSError, ValueError, KeyError, TypeError) as e:
            logging.getLogger(__name__).warning("%s übersprungen: %r", f, e)
            continue
        out.append(r)
    return out


def offen(ordner: Path) -> list[str]:
    """Fälle ohne Urteil oder mit seither geändertem Inhalt, neueste zuerst."""
    alt = labels(ordner)
    faelle = [(r["ts"], r["case_id"]) for r in _inhalte(ordner) if alt.get(r["case_id"], {}).get("sha256") != r["sha256"]]
    return [case_id for _, case_id in sorted(faelle, reverse=True)]


def fallvorschlag(ordner: Path, case_id: str) -> dict:
    """Zeile für evals/cases.jsonl. expect bleibt leer: was richtig ist, entscheidet ein Mensch."""
    for m in lies_inhalt(ordner, case_id)["messages"]:
        if m["role"] == "user":
            return {"id": f"regression-{case_id}", "kategorie": "regression", "question": m["content"],
                    "expect": {}, "critical": False}
    raise ValueError(f"{case_id}: keine Nutzerfrage im Inhalt")


def teil(gruppe: str, holdout_prozent: int = 20) -> Literal["train", "holdout"]:
    """Fest je Gruppe: alle Läufe desselben Falls landen im selben Teil."""
    return "holdout" if int(hashlib.sha256(gruppe.encode("utf-8")).hexdigest(), 16) % 100 < holdout_prozent else "train"


def _trainierbar(r: dict, label: dict) -> bool:
    """Nur mit Korrektur eines Menschen zu genau diesem Inhalt. Eine kopierte Modellantwort ist keine Korrektur.
    Folgefragen sind gesperrt: ihr Kontext bestünde aus Modellantworten."""
    ziel = " ".join(label.get("korrektur", "").split())
    return (bool(ziel) and label["urteil"] in ("gut", "schlecht") and label["sha256"] == r["sha256"]
            and sum(m["role"] == "user" for m in r["messages"]) == 1
            and not any(ziel in " ".join(m["content"].split()) for m in r["messages"] if m["role"] == "assistant"))


def exportiere(ordner: Path, name: str) -> dict:
    """Schreibt datasets/<name>/{train,holdout}.jsonl und manifest.json; ein vorhandener Name wird nie überschrieben."""
    if not re.fullmatch(r"[A-Za-z0-9_-]+", name):
        raise ValueError(f"ungültiger Name: {name!r}")
    ziel = Path(ordner) / "datasets" / name
    urteil, zeilen, case_ids, gesperrt = labels(ordner), {}, [], 0
    for r in _inhalte(ordner):
        label = urteil.get(r["case_id"])
        if not label or not _trainierbar(r, label):
            gesperrt += 1
            continue
        frage = next(m["content"] for m in r["messages"] if m["role"] == "user")
        zeile = json.dumps({"prompt": [{"role": "system", "content": r["system"]}, {"role": "user", "content": frage}],
                            "completion": [{"role": "assistant", "content": label["korrektur"]}]}, ensure_ascii=False)
        zeilen.setdefault(zeile, teil(r["gruppe"]))     # Dublette zählt einmal, auch über die Teile hinweg
        case_ids.append(r["case_id"])                   # Dubletten mitzählen, sonst übersieht loesche() den Datensatz
    ziel.mkdir(parents=True)                            # FileExistsError, wenn es den Namen schon gibt
    sha = {}
    for t in ("train", "holdout"):
        daten = "".join(z + "\n" for z, wo in zeilen.items() if wo == t).encode("utf-8")
        (ziel / f"{t}.jsonl").write_bytes(daten)
        sha[f"{t}.jsonl"] = hashlib.sha256(daten).hexdigest()
    manifest = {"schema_version": SCHEMA_VERSION, "name": name, "ts": time.time(), "case_ids": case_ids, "sha256": sha,
                "gesperrt": gesperrt, "gueltig": True}
    _schreibe_manifest(ziel, manifest)                  # zuletzt: ohne Manifest ist ein Datensatz unfertig
    return manifest


def _schreibe_manifest(ziel: Path, manifest: dict) -> None:
    tmp = ziel / "manifest.tmp"
    tmp.write_text(json.dumps(manifest, ensure_ascii=False, indent=1), encoding="utf-8")
    os.replace(tmp, ziel / "manifest.json")


def loesche(ordner: Path, case_id: str) -> list[str]:
    """Löscht den Inhalt eines Falls und liefert die Datensätze, die dadurch ungültig sind.
    Deren Dateien und frühere Korrekturen in labels.jsonl bleiben liegen: ungültige Datensätze von Hand löschen und neu exportieren."""
    datei, betroffen = _datei(ordner, case_id), []
    for m in sorted((Path(ordner) / "datasets").glob("*/manifest.json")):
        manifest = _pruefe_version(json.loads(m.read_text(encoding="utf-8")), str(m))
        if case_id in manifest["case_ids"]:
            _schreibe_manifest(m.parent, manifest | {"gueltig": False})
            betroffen.append(manifest["name"])
    if not (datei.exists() or betroffen or case_id in labels(ordner)):
        raise FileNotFoundError(f"unbekannter Fall: {case_id}")
    _haenge_an(Path(ordner) / "labels.jsonl", {"schema_version": SCHEMA_VERSION, "case_id": case_id, "urteil": "geloescht",
                                               "fehlerart": "", "korrektur": "", "rolle": "entwickler", "sha256": "", "ts": time.time()})
    datei.unlink(missing_ok=True)       # zuletzt: nach einem Abbruch lässt sich der Aufruf wiederholen
    return betroffen


def _pruefen(ordner: Path) -> None:
    # ponytail: Terminal reicht für einen Prüfer; ab dem zweiten die Feedback-Funktion von MLflow (Plan E) anbinden
    faelle = offen(ordner)
    print(f"{len(faelle)} offene Fälle. Enter: überspringen, q: Ende.")
    kurz = {u[0]: u for u in URTEILE}
    for nr, case_id in enumerate(faelle, 1):
        r = lies_inhalt(ordner, case_id)
        print(f"\n=== {nr}/{len(faelle)}: {case_id} ({r.get('gruppe')}, {r.get('modell')}) ===")
        for m in r["messages"]:
            if m["role"] == "user":
                print(f"Frage: {m['content']}")
            elif m["role"] == "assistant":
                for c in m.get("tool_calls", []):
                    print(f"Tool: {c['name']} {json.dumps(c['args'], ensure_ascii=False)}")
                if m["content"]:
                    print(f"Antwort: {m['content']}")
        while (wahl := input("Urteil [g]ut / [s]chlecht / [u]nklar: ").strip().lower()) not in ("", "q", *kurz, *URTEILE):
            pass
        if wahl == "q":
            return
        if not wahl:
            continue
        urteil, fehlerart = kurz.get(wahl, wahl), ""
        while urteil == "schlecht" and not fehlerart:
            fehlerart = input("Fehlerart: ").strip()
        urteile(ordner, case_id=case_id, urteil=urteil, fehlerart=fehlerart, korrektur=input("Korrektur (Enter: keine): "))
        if urteil == "schlecht":
            try:
                zeile = json.dumps(fallvorschlag(ordner, case_id), ensure_ascii=False)
            except ValueError as e:
                print(f"Kein Fallvorschlag: {e}")
                continue
            print(f"Vorschlag für evals/cases.jsonl (expect selbst ausfüllen, leer prüft nichts):\n{zeile}")


def main() -> None:
    for strom in (sys.stdout, sys.stderr):
        strom.reconfigure(errors="replace")     # Windows-Konsole cp1252: Modelltext kann mehr Zeichen enthalten
    ap = argparse.ArgumentParser(prog="python -m agent_guardrails.lernen")
    ap.add_argument("befehl", choices=["pruefen", "export", "loeschen"])
    ap.add_argument("ordner", type=Path, help="Ordner mit content/ und labels.jsonl")
    ap.add_argument("name", nargs="?", help="export: Name des Datensatzes; loeschen: case_id")
    args = ap.parse_args()
    if (args.befehl == "pruefen") == bool(args.name):
        ap.error("export und loeschen brauchen einen Namen, pruefen keinen")
    if not args.ordner.is_dir():
        ap.error(f"kein Ordner: {args.ordner}")
    try:
        if args.befehl == "pruefen":
            _pruefen(args.ordner)
        elif args.befehl == "export":
            m = exportiere(args.ordner, args.name)
            print(f"{len(m['case_ids'])} trainierbar, {m['gesperrt']} gesperrt (Claude-Ausgabe)")
        else:
            print(f"Gelöscht. Ungültige Datensätze: {', '.join(loesche(args.ordner, args.name)) or 'keine'}")
    except (EOFError, KeyboardInterrupt):
        print("\nAbgebrochen.")
    except (OSError, ValueError) as e:
        sys.exit(f"{type(e).__name__}: {e}")


if __name__ == "__main__":
    main()
