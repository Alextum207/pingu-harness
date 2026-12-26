"""Lernschleife: maskierter Inhalt je Lauf, neben dem Trace (Plan D).

Traces enthalten bewusst keine Inhalte. Sie liegen in <ordner>/content/<case_id>.json, der Span trägt nur den Hash.
Geschrieben wird nur bei `personal_data: nein`. Der Ordner gehört nie in Git.
"""
import hashlib
import json
import logging
import os
import re
import time
from pathlib import Path

from . import TAINT_NOTE, Policy

SCHEMA_VERSION = 1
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
