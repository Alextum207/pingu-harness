"""Fester Prüfcode und ROI. Das Modell liest und empfiehlt, hier fällt die Entscheidung."""
import re
from typing import Literal

from pydantic import BaseModel, Field

from daten import BESTELLUNGEN, GEBUCHT, KREDITOREN


class Ergebnis(BaseModel):
    """Aus der Rechnung gelesene Werte und deine Empfehlung. Was nicht im Text steht, bleibt null."""
    kreditor: str | None = Field(description="Kreditornummer aus der Bestellung oder kreditor_suchen, z. B. 70001")
    bestellung: str | None = Field(description="Bestellnummer aus dem Rechnungstext")
    rechnungsnummer: str | None
    menge: int | None
    netto: float | None = Field(description="Nettobetrag in Euro")
    iban: str | None = Field(description="IBAN aus dem Rechnungstext")
    empfehlung: Literal["freigabe", "mensch"]
    begruendung: str = Field(description="Ein kurzer Satz auf Englisch")


def _eng(text: str) -> str:
    return re.sub(r"\s", "", text).upper()


def _betrag_im_text(betrag: float, text: str) -> bool:
    zahl = f"{betrag:.2f}".replace(".", ",")
    return re.search(rf"(?<![\d,]){re.escape(zahl)}(?!\d)", re.sub(r"(?<=\d)\.(?=\d{3})", "", text)) is not None


def pruefe(e: Ergebnis, text: str, injektion: bool) -> list[str]:
    """Gründe für einen Menschen. Leere Liste = Freigabe darf vorgeschlagen werden."""
    g = ["The text contains an instruction aimed at the AI"] if injektion else []
    for name, label in (("rechnungsnummer", "Invoice number"), ("bestellung", "Order number"), ("iban", "IBAN")):
        wert = getattr(e, name)
        if not wert:
            g.append(f"{label} is missing")
        elif _eng(wert) not in _eng(text):
            g.append(f"{wert} does not appear in the invoice text")
    if e.netto is None or not _betrag_im_text(e.netto, text):
        g.append("Net amount not found in the invoice text")
    if e.rechnungsnummer and e.rechnungsnummer.strip().upper() in GEBUCHT:
        g.append(f"Invoice {e.rechnungsnummer} is already booked")
    b = BESTELLUNGEN.get((e.bestellung or "").strip().upper())
    if b is None:
        if e.bestellung:
            g.append(f"Order {e.bestellung} does not exist")
        return g
    k = KREDITOREN[b["kreditor"]]
    if _eng(k["name"]) not in _eng(text):
        g.append(f"The order belongs to {k['name']}, but the invoice names a different sender")
    if e.iban and _eng(e.iban) != _eng(k["iban"]):
        g.append("IBAN differs from the supplier record")
    if e.netto is not None and round(e.netto * 100) != round(b["netto"] * 100):
        g.append(f"Amount is €{e.netto:.2f}, the order says €{b['netto']:.2f}")
    if e.menge is None:
        g.append("Quantity is missing")
    elif e.menge != b["menge"] or e.menge > b["geliefert"]:
        g.append(f"Billed {e.menge}, ordered {b['menge']}, delivered {b['geliefert']}")
    if e.empfehlung == "mensch":
        g.append(f"The agent is not sure: {e.begruendung}")
    return g


def roi(rechnungen: int, minuten_hand: float, minuten_kontrolle: float, stundensatz: float, quote: float,
        kosten_lauf: float, fixkosten: float) -> dict:
    """Pro Monat. Nur freigegebene Fälle sparen Zeit; alles, was beim Menschen landet, zählt mit voller Handarbeit."""
    stunden = rechnungen * quote * (minuten_hand - minuten_kontrolle) / 60
    kosten = rechnungen * kosten_lauf + fixkosten
    netto = stunden * stundensatz - kosten
    return {"stunden": round(stunden, 1), "wert": round(stunden * stundensatz, 2), "kosten": round(kosten, 2),
            "netto": round(netto, 2), "roi_prozent": round(100 * netto / kosten) if kosten else None}
