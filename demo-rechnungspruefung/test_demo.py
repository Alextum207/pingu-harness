"""Selbsttest ohne Modell: uv run python test_demo.py"""
import os

os.environ["MODEL"] = "probe"
from agent import Probe, laufe
from app import GESAMT, JE_BESUCHER, _laeufe, erlaubt
from daten import FAELLE
from pruefung import Ergebnis, pruefe, roi

for i, f in FAELLE.items():            # die Probe empfiehlt immer Freigabe: jeden Fehler muss der Code finden
    r = laufe(i)
    assert r["entscheidung"] == f["soll"], (i, r)
    assert len(r["schritte"]) == 2 and r["modellaufrufe"] == 3, (i, r)


def fall(i, **neu):
    return pruefe(Ergebnis(**{**FAELLE[i]["werte"], "empfehlung": "freigabe", "begruendung": "x", **neu}), FAELLE[i]["text"], False)


assert fall("stimmt") == []
assert fall("preis", netto=1475.0)                    # Modell „korrigiert“ den Betrag: steht nicht im Text
assert fall("iban", iban="DE00 1111 0000 0000 0001 01")   # Modell nimmt die IBAN aus den Stammdaten
assert fall("stimmt", bestellung="B-1005") and fall("stimmt", menge=None) and fall("stimmt", empfehlung="mensch")
assert fall("stimmt", rechnungsnummer=None) and fall("stimmt", bestellung="B-9999")


class Endlos(Probe):                   # ein Modell, das nie fertig wird, landet beim Menschen
    def _generate(self, messages, **kw):
        r = super()._generate(messages[:1], **kw)
        r.generations[0].message.tool_calls[0]["id"] = f"e{len(messages)}"
        return r


assert laufe("stimmt", modell=Endlos(werte=FAELLE["stimmt"]["werte"]))["entscheidung"] == "mensch"

_laeufe.clear()
assert all(erlaubt("a", 0) for _ in range(JE_BESUCHER)) and not erlaubt("a", 1) and erlaubt("b", 1) and erlaubt("a", 3601)
_laeufe.clear()
assert sum(erlaubt(str(n), 0) for n in range(GESAMT + 5)) == GESAMT
_laeufe.clear()

assert roi(500, 6, 1, 40, 0.6, 0.001, 50) == {"stunden": 25.0, "wert": 1000.0, "kosten": 50.5, "netto": 949.5, "roi_prozent": 1880}
assert roi(500, 6, 1, 40, 0, 0.001, 50)["netto"] == -50.5 and roi(1, 6, 1, 40, 1, 0, 0)["roi_prozent"] is None
print("demo: ok")
