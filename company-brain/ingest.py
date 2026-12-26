"""Liest einen Ordner mit Firmendokumenten ins Company Brain ein, als Bundle im Open Knowledge Format (OKF v0.3).

Jede Datei wird ein OKF-Konzept unter brain/context/<quelle>/<pfad>.md. Herkunft steht in `sources`,
Erzeugung in `generated`, die Prüfsumme in `x-sha256`. Unveränderte Dateien werden übersprungen, damit
eingetragene `verified`-Prüfungen erhalten bleiben. Gelöschte Quellen werden entfernt.
Fehlt der Quellordner, ist er leer oder würde mehr als die Hälfte der Dokumente gelöscht, bricht der Lauf ab,
ohne etwas zu ändern (z. B. Netzlaufwerk nicht verbunden). Gewolltes Massenlöschen: --loeschen-erlaubt.
Zugriffsrechte sind Pflicht und gelten je Lauf für alle Dokumente der Quelle, nur für Gruppen, nie für Personen.
Sie stehen im Kopf als `x-sichtbar-fuer: ["finanzen", "leitung"]`; für alle sichtbar heißt ausdrücklich `alle`.
Neue Rechte werden in vorhandenen Köpfen eingetragen, bevor die Quelle gelesen wird; `verified` bleibt.
Zu löschende Dokumente bekommen `[]` (niemand). Scheitert das bei einem Dokument (`rechte_fehler`), bleibt es unangetastet und die CLI endet mit Fehler.
Danach werden brain/index.md (Bundle-Root, nur Dokumente für `alle`) und brain/log.md fortgeschrieben.

    uv run python ingest.py <ordner> <quellname> [<brain-ordner>] --sichtbar-fuer finanzen,leitung [--loeschen-erlaubt]

Standard-Brain-Ordner: company-brain/brain
"""
import argparse
import datetime as dt
import hashlib
import json
import os
import re
import sys
from importlib.metadata import version
from pathlib import Path
from urllib.parse import quote

import truststore

truststore.inject_into_ssl()  # Docling lädt Modelle von Hugging Face; TLS-Proxy auf diesem Rechner

BRAIN = Path(__file__).parent / "brain"
SKIP_DIRS = {".git", ".venv", "node_modules", "__pycache__"}
# Docling für Layout, Tabellen und Scans. Alles andere (txt, msg, json, md, …) über markitdown.
DOCLING_SUFFIXES = {".pdf", ".docx", ".xlsx", ".pptx", ".html", ".htm", ".csv",
                    ".png", ".jpg", ".jpeg", ".tif", ".tiff", ".bmp", ".webp"}
OKF_VERSION = "0.3"


class Converter:
    """Lädt Docling erst beim ersten Dokument, das es braucht (Modelle laden dauert)."""

    def __init__(self):
        self._docling = self._markitdown = None

    def __call__(self, f: Path) -> tuple[str, str]:
        if f.suffix.lower() in DOCLING_SUFFIXES:
            if self._docling is None:
                from docling.datamodel.base_models import InputFormat
                from docling.datamodel.pipeline_options import PdfPipelineOptions
                from docling.document_converter import DocumentConverter, PdfFormatOption
                # Standard-OCR ließ bei einem Scan den Betrag weg ("Betrag:" ohne Zahl); ganze Seite OCR fand ihn.
                # ponytail: OCR auch auf PDFs mit Textebene = langsamer; pro Datei umschalten, wenn Menge das braucht
                o = PdfPipelineOptions()
                o.ocr_options.force_full_page_ocr = True
                self._docling = DocumentConverter(format_options={InputFormat.PDF: PdfFormatOption(pipeline_options=o)})
            text = self._docling.convert(f).document.export_to_markdown()
            return text, f"company-brain/docling-{version('docling')}"
        if self._markitdown is None:
            from markitdown import MarkItDown
            self._markitdown = MarkItDown(enable_plugins=False)
        return self._markitdown.convert(str(f)).markdown, f"company-brain/markitdown-{version('markitdown')}"


def _wanted(p: Path, src: Path) -> bool:
    parts = p.relative_to(src).parts
    # ~$ = Office-Sperrdateien; . = versteckt (OKF schließt Punkt-Pfade ohnehin aus)
    return p.is_file() and not SKIP_DIRS & set(parts) and not any(x.startswith((".", "~$")) for x in parts)


def _files(src: Path) -> list[Path]:
    def abbrechen(e: OSError):
        raise e  # rglob überspringt unlesbare Ordner still; ihre Dokumente gälten dann als gelöscht

    files = []
    for ordner, unterordner, namen in os.walk(src, onerror=abbrechen):
        unterordner[:] = [d for d in unterordner if d not in SKIP_DIRS and not d.startswith((".", "~$"))]
        files += [p for n in namen if _wanted(p := Path(ordner, n), src)]
    return sorted(files)


def _title(text: str, fallback: str) -> str:
    # nur echte Überschriften ("# Titel", "## Titel"), nicht "#tag"
    return next((m[1].strip() for l in text.splitlines() if (m := re.match(r"#{1,6} +(\S.*)", l))), fallback)


def _q(s: str) -> str:
    return json.dumps(s, ensure_ascii=False)  # JSON-String ist gültiges YAML 1.2, auch mit ':' oder '#'


def _now() -> str:
    return dt.datetime.now(dt.timezone.utc).replace(microsecond=0).isoformat().replace("+00:00", "Z")


def _schreiben(out: Path, text: str) -> None:
    tmp = out.with_name(out.name + ".tmp")  # erst vollständig schreiben, dann ersetzen
    tmp.write_text(text, encoding="utf-8")
    os.replace(tmp, out)


def _rechte_setzen(out: Path, zeile: str) -> bool:
    """Ersetzt nur die Rechtezeile im Kopf einer vorhandenen Fassung. True, wenn sich etwas geändert hat."""
    head, ende, body = out.read_text(encoding="utf-8").partition("\n---\n")
    if not head.startswith("---\n") or not ende:
        return False  # kein gültiger Kopf: für die Suche unsichtbar, wird unten neu erzeugt
    alt = head.split("\n")  # nicht splitlines(): U+2028 im Dateinamen ist keine neue Kopfzeile
    neu = [l for l in alt if not l.startswith("x-sichtbar-fuer:")] + [zeile]
    if sorted(alt) == sorted(neu):
        return False
    stelle = next((i for i, l in enumerate(alt) if l.startswith("x-sichtbar-fuer:")), len(alt))
    neu.insert(stelle, neu.pop())
    _schreiben(out, "\n".join(neu) + ende + body)
    return True


def ingest(src: Path, name: str, brain: Path = BRAIN, convert=None, max_loeschanteil: float = 0.5, *,
           sichtbar_fuer: list[str]) -> dict:
    if isinstance(sichtbar_fuer, str) or not sichtbar_fuer or not all(g.strip() for g in sichtbar_fuer):
        raise ValueError("sichtbar_fuer braucht mindestens eine Gruppe ohne leere Namen; für alle: alle")
    rechte = f"x-sichtbar-fuer: {json.dumps(sorted({g.strip() for g in sichtbar_fuer}), ensure_ascii=False)}"
    out_root = brain / "context" / name
    if not src.is_dir():
        raise FileNotFoundError(f"Kein Ordner: {src}")
    files = _files(src)
    if not files:
        raise RuntimeError(f"Keine Dokumente in {src}; Brain bleibt unverändert")
    # Löschprüfung vor dem ersten Schreiben: die Zielpfade folgen allein aus der Dateiliste
    ziele = {f: out_root / f.relative_to(src).with_name(f.name + ".md") for f in files}
    vorhanden = set(out_root.rglob("*.md"))
    weg = vorhanden - set(ziele.values())
    if vorhanden and len(weg) / len(vorhanden) > max_loeschanteil:
        raise RuntimeError(f"{len(weg)} von {len(vorhanden)} Dokumenten würden gelöscht; Brain bleibt unverändert. "
                           "Wenn gewollt: --loeschen-erlaubt")
    convert = convert or Converter()
    stats = {"neu": 0, "unverändert": 0, "gelöscht": 0, "rechte_geändert": 0, "rechte_fehler": [], "fehler": []}

    # Rechte zuerst, auch für gleich zu löschende Fassungen: eine gesperrte oder kaputte Quelle und ein späterer
    # Abbruch dürfen nie die alten, weiteren Rechte behalten; deshalb auch der Index sofort, selbst bei Strg-C
    gescheitert = set()
    try:
        for out in sorted(vorhanden):
            try:
                # zu Löschendes sieht niemand mehr: nie weiter als vorher, falls das Löschen scheitert
                stats["rechte_geändert"] += _rechte_setzen(out, "x-sichtbar-fuer: []" if out in weg else rechte)
            except Exception as e:
                gescheitert.add(out)
                stats["rechte_fehler"].append(f"{out.relative_to(out_root).as_posix()}: {type(e).__name__}: {e}"[:200])
    finally:
        write_index(brain)

    for f, out in ziele.items():
        rel = f.relative_to(src)
        if out in gescheitert:
            continue  # nicht neu konvertieren: `verified` bleibt, der Lauf endet mit Fehler
        try:
            digest = hashlib.sha256(f.read_bytes()).hexdigest()
            kopf = out.read_text(encoding="utf-8").partition("\n---\n")[0].split("\n") if out.exists() else []
            if f"x-sha256: {digest}" in kopf and rechte in kopf:
                stats["unverändert"] += 1
                continue
            text, by = convert(f)
            text = text.strip()
        except Exception as e:  # eine kaputte Datei darf den Lauf nicht abbrechen
            stats["fehler"].append(f"{rel.as_posix()}: {type(e).__name__}: {e}"[:200])
            continue  # alte, gute Fassung (samt `verified`) bleibt stehen
        modified = dt.date.fromtimestamp(f.stat().st_mtime).isoformat()
        out.parent.mkdir(parents=True, exist_ok=True)
        _schreiben(
            out,
            "---\n"
            "type: Reference\n"
            f"title: {_q(_title(text, f.name))}\n"
            "sources:\n"
            f"  - resource: {_q(f'{name}/{rel.as_posix()}')}\n"
            f"    last_modified: {modified}\n"
            f"generated: {{ by: {_q(by)}, at: {_q(_now())} }}\n"
            f"x-sha256: {digest}\n"
            f"{rechte}\n"
            "---\n\n"
            f"{text}\n",
        )
        stats["neu"] += 1

    for old in weg:
        old.unlink()
        stats["gelöscht"] += 1

    write_index(brain)
    _log(brain, name, stats)
    return stats


def _field(head: str, key: str) -> str:
    raw = next((l.split(":", 1)[1].strip() for l in head.splitlines() if l.strip().startswith(key + ":")), "")
    return json.loads(raw) if raw.startswith('"') else raw


def _fuer_alle(head: str) -> bool:
    zeilen = [l for l in head.split("\n") if l.startswith("x-sichtbar-fuer:")]
    try:
        wert = json.loads(zeilen[0].split(":", 1)[1]) if head.startswith("---\n") and len(zeilen) == 1 else None
    except ValueError:
        return False
    return isinstance(wert, list) and all(isinstance(g, str) for g in wert) and "alle" in wert


def write_index(brain: Path = BRAIN) -> None:
    """OKF-Bundle-Root: Metadaten im Frontmatter, darunter ein Abschnitt pro Quelle mit Links.

    Agenten lesen die Datei ohne Rechteprüfung, deshalb stehen nur Dokumente für `alle` darin.
    """
    ctx = brain / "context"
    lines = [
        "---", f'okf_version: "{OKF_VERSION}"', 'title: "Company Brain"',
        'description: "Firmendokumente als Markdown, erzeugt von ingest.py"', "---", "",
        "Pro Dokument: Link, Wörter, Stand der Quelle. `⚠ leer` heißt meist: Scan, bei dem OCR nichts fand.",
    ]
    sources = sorted(p for p in ctx.iterdir() if p.is_dir()) if ctx.exists() else []
    for s in sources:
        eintraege = []
        for p in sorted(s.rglob("*.md")):
            try:
                head, ende, body = p.read_text(encoding="utf-8").partition("\n---\n")
            except OSError:
                continue  # unlesbar: Rechte unbekannt, also nicht listen
            if not ende or not _fuer_alle(head):
                continue
            words = len(body.split())
            flag = " ⚠ leer" if words == 0 else ""
            link = quote(p.relative_to(brain).as_posix())
            title = _field(head, "title")[:80].replace("[", r"\[").replace("]", r"\]")
            eintraege.append(f"- [{title}]({link}) · {words} Wörter{flag} · {_field(head, 'last_modified')}")
        if eintraege:  # sonst verriete schon die Überschrift eine eingeschränkte Quelle
            lines += ["", f"## {s.name}", "", *eintraege]
    brain.mkdir(parents=True, exist_ok=True)
    (brain / "index.md").write_text("\n".join(lines) + "\n", encoding="utf-8")


def _log(brain: Path, name: str, stats: dict) -> None:
    """OKF log.md: ohne Frontmatter, Überschriften im Format YYYY-MM-DD."""
    log = brain / "log.md"
    old = log.read_text(encoding="utf-8") if log.exists() else "# Log\n"
    day = f"## {dt.date.today().isoformat()}"
    entry = (f"- {name}: {stats['neu']} neu, {stats['unverändert']} unverändert, "
             f"{stats['gelöscht']} gelöscht, {stats['rechte_geändert']} Rechte geändert, "
             f"{len(stats['rechte_fehler'])} Rechte-Fehler, {len(stats['fehler'])} Fehler")
    log.write_text(old.rstrip("\n") + ("\n" if day in old else f"\n\n{day}\n\n") + entry + "\n", encoding="utf-8")


if __name__ == "__main__":
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("ordner", type=Path)
    ap.add_argument("quellname")
    ap.add_argument("brain_ordner", type=Path, nargs="?", default=BRAIN)
    ap.add_argument("--sichtbar-fuer", required=True, metavar="GRUPPEN",
                    help="Gruppen mit Zugriff, durch Komma getrennt, z. B. finanzen,leitung; für alle: alle")
    ap.add_argument("--loeschen-erlaubt", action="store_true",
                    help="auch dann löschen, wenn mehr als die Hälfte der Dokumente wegfällt")
    a = ap.parse_args()
    try:
        s = ingest(a.ordner.resolve(), a.quellname, a.brain_ordner.resolve(),
                   max_loeschanteil=1.0 if a.loeschen_erlaubt else 0.5, sichtbar_fuer=a.sichtbar_fuer.split(","))
    except (OSError, RuntimeError, ValueError) as e:
        sys.exit(str(e))
    print(json.dumps(s, ensure_ascii=False, indent=1))
    if s["rechte_fehler"]:
        sys.exit(f"Rechte nicht geändert bei {len(s['rechte_fehler'])} Dokument(en): alte Rechte gelten weiter")
