"""Selbsttest ohne Model-Calls: uv run python test_ingest.py"""
import os
import subprocess
import sys
import tempfile
from pathlib import Path

import docx
import openpyxl

from ingest import ingest

with tempfile.TemporaryDirectory() as tmp:
    src, brain = Path(tmp, "src"), Path(tmp, "brain")
    (src / "finance").mkdir(parents=True)
    (src / "finance" / "freigabe.html").write_text(
        "<h1>Freigaberegel: Rechnungen</h1><p>Rechnungen über 5000 EUR gibt die Leitung frei.</p>", encoding="utf-8")
    (src / "kreditoren.csv").write_text("nr,name\n70001,Muster GmbH\n", encoding="utf-8")
    d = docx.Document()
    d.add_heading("Reisekosten", 1)
    d.add_paragraph("Hotel bis 120 EUR pro Nacht.")
    d.save(src / "reisekosten.docx")
    wb = openpyxl.Workbook()
    wb.active.append(["Konto", "Bezeichnung"])
    wb.active.append([4930, "Bürobedarf"])
    wb.save(src / "kontenplan.xlsx")
    (src / "notiz.txt").write_text("Skonto immer ziehen.", encoding="utf-8")
    (src / "~$sperre.docx").write_text("x", encoding="utf-8")
    (src / "leer.txt").write_text("", encoding="utf-8")

    s = ingest(src, "laufwerk", brain, sichtbar_fuer=["alle"])
    assert s["neu"] == 6 and not s["fehler"], s
    ctx = brain / "context/laufwerk"
    doc = (ctx / "finance/freigabe.html.md").read_text(encoding="utf-8")
    assert doc.startswith("---\ntype: Reference\n") and "5000 EUR" in doc, doc
    assert 'title: "Freigaberegel: Rechnungen"' in doc and '- resource: "laufwerk/finance/freigabe.html"' in doc, doc
    assert '"company-brain/docling-' in doc and "x-sha256: " in doc, doc
    assert "Muster GmbH" in (ctx / "kreditoren.csv.md").read_text(encoding="utf-8")
    assert "120 EUR" in (ctx / "reisekosten.docx.md").read_text(encoding="utf-8")
    assert "Bürobedarf" in (ctx / "kontenplan.xlsx.md").read_text(encoding="utf-8")
    assert "markitdown-" in (ctx / "notiz.txt.md").read_text(encoding="utf-8")
    assert not (ctx / "~$sperre.docx.md").exists()
    index = (brain / "index.md").read_text(encoding="utf-8")
    assert index.startswith('---\nokf_version: "0.3"\n'), index
    assert "[Freigaberegel: Rechnungen](context/laufwerk/finance/freigabe.html.md)" in index, index
    assert "⚠ leer" in index, index

    # Ein Mensch bestätigt ein Dokument; ein Lauf ohne Änderung darf das nicht überschreiben
    p = ctx / "notiz.txt.md"
    p.write_text(p.read_text(encoding="utf-8").replace("x-sha256", 'verified: { by: "human:b3", at: "2030-01-01" }\nx-sha256'), encoding="utf-8")
    s = ingest(src, "laufwerk", brain, sichtbar_fuer=["alle"])
    assert s["unverändert"] == 6 and s["neu"] == 0, s
    assert "human:b3" in p.read_text(encoding="utf-8")

    (src / "kreditoren.csv").unlink()
    (src / "leer.txt").write_text("jetzt mit Text", encoding="utf-8")
    s = ingest(src, "laufwerk", brain, sichtbar_fuer=["alle"])
    assert s["gelöscht"] == 1 and s["neu"] == 1, s
    assert "kreditoren" not in (brain / "index.md").read_text(encoding="utf-8")
    log = (brain / "log.md").read_text(encoding="utf-8")
    assert log.count("\n## ") == 1 and log.count("- laufwerk:") == 3, log


# Regressionen mit Fake-Konverter (lädt kein Docling)
kaputt = set()


def fake(f: Path) -> tuple[str, str]:
    if f.name in kaputt:
        raise ValueError("kaputt")
    return f.read_text(encoding="utf-8"), "fake"


with tempfile.TemporaryDirectory() as tmp:
    src, brain = Path(tmp, "src"), Path(tmp, "brain")
    src.mkdir()
    (src / "regel.txt").write_text("# Regel\nalt", encoding="utf-8")
    (src / "Q&A [v2] #1.txt").write_text("# Titel [Entwurf]\nText", encoding="utf-8")
    (src / "tags.txt").write_text("#tag ohne Leerzeichen\n\n## Echter Titel\nText", encoding="utf-8")
    assert ingest(src, "x", brain, sichtbar_fuer=["alle"], convert=fake)["neu"] == 3
    ctx = brain / "context/x"
    # 7: "#tag" ist keine Überschrift
    assert 'title: "Echter Titel"' in (ctx / "tags.txt.md").read_text(encoding="utf-8")
    # 6: Link kodiert, eckige Klammern im Titel escaped
    index = (brain / "index.md").read_text(encoding="utf-8")
    assert r"- [Titel \[Entwurf\]](context/x/Q%26A%20%5Bv2%5D%20%231.txt.md)" in index, index
    # 5: Neue Fassung lässt sich nicht konvertieren → alte, geprüfte Fassung bleibt
    p = ctx / "regel.txt.md"
    p.write_text(p.read_text(encoding="utf-8").replace("x-sha256", 'verified: { by: "human:b3", at: "2030-01-01" }\nx-sha256'), encoding="utf-8")
    (src / "regel.txt").write_text("# Regel\nneu", encoding="utf-8")
    kaputt.add("regel.txt")
    s = ingest(src, "x", brain, sichtbar_fuer=["alle"], convert=fake)
    assert len(s["fehler"]) == 1 and s["gelöscht"] == 0 and s["neu"] == 0, s
    assert "human:b3" in p.read_text(encoding="utf-8")
    assert "Regel" in (brain / "index.md").read_text(encoding="utf-8")

def scheitert(typ, *args, **kwargs):
    try:
        ingest(*args, convert=fake, **{"sichtbar_fuer": ["alle"]} | kwargs)
    except typ:
        return
    raise AssertionError(f"{typ.__name__} erwartet")


# Löschschutz: fehlende, leere oder halb verschwundene Quelle darf das Brain nicht leeren
with tempfile.TemporaryDirectory() as tmp:
    src, brain = Path(tmp, "src"), Path(tmp, "brain")
    src.mkdir()
    for n in "abc":
        (src / f"{n}.txt").write_text(f"# {n}", encoding="utf-8")
    assert ingest(src, "y", brain, sichtbar_fuer=["alle"], convert=fake)["neu"] == 3
    ctx = brain / "context/y"
    stand = lambda: {p.name: p.read_bytes() for p in brain.rglob("*") if p.is_file()}
    vorher = stand()

    weg = Path(tmp, "nicht-verbunden")
    scheitert(FileNotFoundError, weg, "y", brain)
    scheitert(FileNotFoundError, weg, "y", brain, max_loeschanteil=1.0)
    assert stand() == vorher
    leer = Path(tmp, "leer")
    leer.mkdir()
    scheitert(RuntimeError, leer, "y", brain)
    scheitert(RuntimeError, leer, "y", brain, max_loeschanteil=1.0)
    assert stand() == vorher

    (src / "a.txt").unlink()
    s = ingest(src, "y", brain, sichtbar_fuer=["alle"], convert=fake)
    assert s["gelöscht"] == 1 and sorted(p.name for p in ctx.iterdir()) == ["b.txt.md", "c.txt.md"], s

    (src / "a.txt").write_text("# a", encoding="utf-8")
    ingest(src, "y", brain, sichtbar_fuer=["alle"], convert=fake)
    (src / "a.txt").unlink()
    (src / "b.txt").unlink()
    (src / "c.txt").write_text("# c geändert", encoding="utf-8")
    (src / "d.txt").write_text("# neu", encoding="utf-8")
    vorher = stand()
    scheitert(RuntimeError, src, "y", brain)
    assert stand() == vorher, "abgebrochener Lauf ändert nichts"

    cli = [sys.executable, str(Path(__file__).parent / "ingest.py"), str(src), "y", str(brain), "--sichtbar-fuer", "alle"]
    r = subprocess.run(cli, capture_output=True, text=True, encoding="utf-8")
    assert r.returncode != 0 and "--loeschen-erlaubt" in r.stderr and "Traceback" not in r.stderr, r.stderr
    assert stand() == vorher

    s = ingest(src, "y", brain, sichtbar_fuer=["alle"], convert=fake, max_loeschanteil=1.0)
    assert s["gelöscht"] == 2 and sorted(p.name for p in ctx.iterdir()) == ["c.txt.md", "d.txt.md"], s

    (src / "c.txt").unlink()
    (src / "d.txt").unlink()
    (src / "e.txt").write_text("", encoding="utf-8")  # leere Datei: markitdown ohne Docling
    r = subprocess.run(cli + ["--loeschen-erlaubt"], capture_output=True, text=True, encoding="utf-8")
    assert r.returncode == 0 and [p.name for p in ctx.iterdir()] == ["e.txt.md"], r.stderr

# Unlesbarer Unterordner bricht ab, gesperrte Datei landet in `fehler`; in beiden Fällen geht nichts verloren
with tempfile.TemporaryDirectory() as tmp:
    src, brain = Path(tmp, "src"), Path(tmp, "brain")
    (src / "gesperrt").mkdir(parents=True)
    for n in ("a.txt", "b.txt", "c.txt", "gesperrt/d.txt"):
        (src / n).write_text("# alt", encoding="utf-8")
    assert ingest(src, "z", brain, sichtbar_fuer=["alle"], convert=fake)["neu"] == 4
    stand = lambda: {p.as_posix(): p.read_bytes() for p in brain.rglob("*") if p.is_file()}
    vorher = stand()

    scandir = os.scandir
    def kein_zugriff(path="."):
        if Path(path).name == "gesperrt":
            raise PermissionError(f"Zugriff verweigert: {path}")
        return scandir(path)
    os.scandir = kein_zugriff
    try:
        scheitert(PermissionError, src, "z", brain)
    finally:
        os.scandir = scandir
    assert stand() == vorher

    (src / "c.txt").write_text("# neu", encoding="utf-8")
    read_bytes = Path.read_bytes
    def belegt(self):
        if self.name == "a.txt":
            raise PermissionError("Datei ist gesperrt")
        return read_bytes(self)
    Path.read_bytes = belegt
    try:
        s = ingest(src, "z", brain, sichtbar_fuer=["alle"], convert=fake)
    finally:
        Path.read_bytes = read_bytes
    assert len(s["fehler"]) == 1 and s["neu"] == 1 and s["unverändert"] == 2 and s["gelöscht"] == 0, s
    assert (brain / "context/z/a.txt.md").exists()


# Rechte pro Dokument: Pflichtangabe, Änderung ohne Neuimport, Index ohne eingeschränkte Dokumente
with tempfile.TemporaryDirectory() as tmp:
    src, offen, brain = Path(tmp, "src"), Path(tmp, "offen"), Path(tmp, "brain")
    src.mkdir()
    offen.mkdir()
    quelle = src / "geheimdatei.txt"
    quelle.write_text("# Geheimer Titel\nInhalt", encoding="utf-8")
    (offen / "offen.txt").write_text("# Offene Regel\nInhalt", encoding="utf-8")
    for schlecht in ([], [""], ["leitung", " "], "leitung"):
        scheitert(ValueError, src, "r", brain, sichtbar_fuer=schlecht)
        assert not brain.exists(), "vor dem ersten Schreiben abgelehnt"
    try:
        ingest(src, "r", brain, convert=fake)
        raise AssertionError("sichtbar_fuer ist Pflicht")
    except TypeError:
        pass

    ingest(offen, "o", brain, convert=fake, sichtbar_fuer=["alle"])
    ingest(src, "r", brain, convert=fake, sichtbar_fuer=["alle"])
    p = brain / "context/r/geheimdatei.txt.md"
    assert 'x-sichtbar-fuer: ["alle"]\n' in p.read_text(encoding="utf-8")
    assert "Geheimer Titel" in (brain / "index.md").read_text(encoding="utf-8")
    p.write_text(p.read_text(encoding="utf-8").replace("x-sha256", 'verified: { by: "human:b3", at: "2030-01-01" }\nx-sha256'), encoding="utf-8")
    vorher = p.read_text(encoding="utf-8")

    s = ingest(src, "r", brain, convert=fake, sichtbar_fuer=["leitung", "finanzen", "leitung"])
    assert s["rechte_geändert"] == 1 and s["unverändert"] == 1 and s["neu"] == 0, s
    assert p.read_text(encoding="utf-8") == vorher.replace('["alle"]', '["finanzen", "leitung"]'), "nur die Kopfzeile ändert sich"
    s = ingest(src, "r", brain, convert=fake, sichtbar_fuer=["finanzen", "leitung"])
    assert s["rechte_geändert"] == 0 and s["unverändert"] == 1, s

    index = (brain / "index.md").read_text(encoding="utf-8")
    log = (brain / "log.md").read_text(encoding="utf-8")
    assert "Offene Regel" in index, index
    for verraten in ("Geheimer Titel", "geheimdatei", "## r"):
        assert verraten not in index, index
    assert "Geheimer" not in log and "geheimdatei" not in log and "1 Rechte geändert" in log, log

    # Gesperrte Quelle: die neuen, engeren Rechte gelten trotzdem
    read_bytes = Path.read_bytes
    def gesperrt(self):
        if self == quelle:
            raise PermissionError("Datei ist gesperrt")
        return read_bytes(self)
    Path.read_bytes = gesperrt
    try:
        s = ingest(src, "r", brain, convert=fake, sichtbar_fuer=["leitung"])
    finally:
        Path.read_bytes = read_bytes
    assert len(s["fehler"]) == 1 and s["rechte_geändert"] == 1 and not s["rechte_fehler"], s
    assert 'x-sichtbar-fuer: ["leitung"]\n' in p.read_text(encoding="utf-8")

    # Nicht konvertierbare neue Fassung: alte Fassung samt `verified` bleibt, aber mit neuen Rechten
    quelle.write_text("# Geheimer Titel\nneu", encoding="utf-8")
    kaputt.add(quelle.name)
    s = ingest(src, "r", brain, convert=fake, sichtbar_fuer=["finanzen"])
    assert len(s["fehler"]) == 1 and s["rechte_geändert"] == 1 and not s["rechte_fehler"], s
    text = p.read_text(encoding="utf-8")
    assert 'x-sichtbar-fuer: ["finanzen"]\n' in text and "human:b3" in text and "Inhalt" in text, text
    kaputt.discard(quelle.name)

    # Alte Fassung ohne Rechtezeile bekommt sie nachgetragen
    ingest(src, "r", brain, convert=fake, sichtbar_fuer=["leitung"])
    p.write_text(p.read_text(encoding="utf-8").replace('x-sichtbar-fuer: ["leitung"]\n', ""), encoding="utf-8")
    s = ingest(src, "r", brain, convert=fake, sichtbar_fuer=["leitung"])
    assert s["rechte_geändert"] == 1 and s["neu"] == 0, s
    assert p.read_text(encoding="utf-8").partition("\n---\n")[0].count('x-sichtbar-fuer: ["leitung"]') == 1

    # CLI ohne oder mit leerer Gruppe: sauberer Fehler, nichts geändert
    stand = lambda: {f.as_posix(): f.read_bytes() for f in brain.rglob("*") if f.is_file()}
    vorher = stand()
    cli = [sys.executable, str(Path(__file__).parent / "ingest.py"), str(src), "r", str(brain)]
    for extra in ([], ["--sichtbar-fuer", ""], ["--sichtbar-fuer", "leitung,"]):
        r = subprocess.run(cli + extra, capture_output=True, text=True, encoding="utf-8")
        assert r.returncode != 0 and "Traceback" not in r.stderr and "sichtbar" in r.stderr, r.stderr
        assert stand() == vorher
    r = subprocess.run(cli + ["--sichtbar-fuer", "finanzen, leitung"], capture_output=True, text=True, encoding="utf-8")
    assert r.returncode == 0 and 'x-sichtbar-fuer: ["finanzen", "leitung"]' in p.read_text(encoding="utf-8"), r.stderr

    # Abgebrochener Lauf (Löschschutz) ändert auch die Rechte nicht
    for n in ("x", "y"):
        (src / f"{n}.txt").write_text(n, encoding="utf-8")
    ingest(src, "r", brain, convert=fake, sichtbar_fuer=["finanzen"])
    quelle.unlink()
    (src / "x.txt").unlink()
    vorher = stand()
    scheitert(RuntimeError, src, "r", brain, sichtbar_fuer=["alle"])
    assert stand() == vorher

# Bricht der Lauf nach der Rechteänderung ab, verrät index.md trotzdem keine eingeschränkten Titel
with tempfile.TemporaryDirectory() as tmp:
    src, brain = Path(tmp, "src"), Path(tmp, "brain")
    src.mkdir()
    for n in "abc":
        (src / f"{n}.txt").write_text(f"# Plan {n}", encoding="utf-8")
    ingest(src, "t", brain, convert=fake, sichtbar_fuer=["alle"])
    (src / "a.txt").unlink()  # a soll gelöscht werden, das Löschen scheitert
    unlink = Path.unlink
    def belegt(self, *args, **kwargs):
        if self.name == "a.txt.md":
            raise PermissionError("Datei ist gesperrt")
        return unlink(self, *args, **kwargs)
    Path.unlink = belegt
    try:
        scheitert(PermissionError, src, "t", brain, sichtbar_fuer=["leitung"])
    finally:
        Path.unlink = unlink
    index = (brain / "index.md").read_text(encoding="utf-8")
    assert "Plan" not in index, index
    a = (brain / "context/t/a.txt.md").read_text(encoding="utf-8")
    assert "x-sichtbar-fuer: []\n" in a, "die zu löschende Fassung sieht niemand mehr"

    # Strg-C beim Konvertieren
    ingest(src, "t", brain, convert=fake, sichtbar_fuer=["alle"])
    (src / "b.txt").write_text("# Plan b neu", encoding="utf-8")
    def strg_c(f):
        raise KeyboardInterrupt
    try:
        ingest(src, "t", brain, convert=strg_c, sichtbar_fuer=["leitung"])
        raise AssertionError("KeyboardInterrupt erwartet")
    except KeyboardInterrupt:
        pass
    index = (brain / "index.md").read_text(encoding="utf-8")
    assert "Plan" not in index, index

# Scheitert die Rechteänderung: eigene Liste, Dokument bleibt unangetastet, CLI endet mit Fehler
with tempfile.TemporaryDirectory() as tmp:
    src, brain = Path(tmp, "src"), Path(tmp, "brain")
    src.mkdir()
    (src / "a.txt").write_text("# Plan a", encoding="utf-8")
    ingest(src, "u", brain, convert=fake, sichtbar_fuer=["alle"])
    p = brain / "context/u/a.txt.md"
    p.write_text(p.read_text(encoding="utf-8").replace("x-sha256", 'verified: { by: "human:b3", at: "2030-01-01" }\nx-sha256'), encoding="utf-8")
    vorher = p.read_bytes()
    (src / "a.txt").write_text("# Plan a neu", encoding="utf-8")

    replace, versuche = os.replace, []
    def einmal_gesperrt(von, nach):
        if Path(nach) == p and not versuche:  # nur die Rechteänderung scheitert, ein zweites Schreiben ginge durch
            versuche.append(1)
            raise PermissionError("Datei ist gesperrt")
        return replace(von, nach)
    os.replace = einmal_gesperrt
    try:
        s = ingest(src, "u", brain, convert=fake, sichtbar_fuer=["leitung"])
    finally:
        os.replace = replace
    assert len(s["rechte_fehler"]) == 1 and not s["fehler"] and s["neu"] == 0 and s["rechte_geändert"] == 0, s
    assert p.read_bytes() == vorher, "nicht neu konvertiert, `verified` bleibt"
    assert "1 Rechte-Fehler" in (brain / "log.md").read_text(encoding="utf-8")

    # Zieldatei nicht lesbar: kein Abbruch, nicht im Index
    read_text = Path.read_text
    def unlesbar(self, *args, **kwargs):
        if self == p:
            raise PermissionError("Datei ist gesperrt")
        return read_text(self, *args, **kwargs)
    Path.read_text = unlesbar
    try:
        s = ingest(src, "u", brain, convert=fake, sichtbar_fuer=["leitung"])
    finally:
        Path.read_text = read_text
    assert len(s["rechte_fehler"]) == 1 and "Plan" not in (brain / "index.md").read_text(encoding="utf-8"), s

    # CLI: Statistik ausgeben und mit Fehler enden; ein Ordner auf dem .tmp-Pfad blockiert das Schreiben
    Path(f"{p}.tmp").unlink(missing_ok=True)
    Path(f"{p}.tmp").mkdir()
    cli = [sys.executable, str(Path(__file__).parent / "ingest.py"), str(src), "u", str(brain), "--sichtbar-fuer", "leitung"]
    r = subprocess.run(cli, capture_output=True, text=True, encoding="utf-8")
    assert r.returncode != 0 and '"rechte_fehler"' in r.stdout and "Rechte nicht geändert" in r.stderr, (r.stdout, r.stderr)
    assert "Traceback" not in r.stderr and p.read_bytes() == vorher, r.stderr

# Zu löschende Dokumente werden nie weiter sichtbar, auch wenn neue Rechte weiter sind und das Löschen scheitert
with tempfile.TemporaryDirectory() as tmp:
    src, brain = Path(tmp, "src"), Path(tmp, "brain")
    src.mkdir()
    for n in ("geheim", "b", "c"):
        (src / f"{n}.txt").write_text(f"# Plan {n}", encoding="utf-8")
    ingest(src, "v", brain, convert=fake, sichtbar_fuer=["leitung"])
    (src / "geheim.txt").unlink()
    unlink = Path.unlink
    def belegt(self, *args, **kwargs):
        if self.name == "geheim.txt.md":
            raise PermissionError("Datei ist gesperrt")
        return unlink(self, *args, **kwargs)
    Path.unlink = belegt
    try:
        scheitert(PermissionError, src, "v", brain, sichtbar_fuer=["alle"])
    finally:
        Path.unlink = unlink
    geheim = (brain / "context/v/geheim.txt.md").read_text(encoding="utf-8")
    assert "x-sichtbar-fuer: []\n" in geheim, geheim
    index = (brain / "index.md").read_text(encoding="utf-8")
    assert "Plan b" in index and "geheim" not in index, index

print("ok")
