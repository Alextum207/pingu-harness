"""Webseite und API. Lokal: uv run start.py. Auf Vercel: app wird automatisch gefunden."""
import logging
import time
from collections import deque
from pathlib import Path

from fastapi import FastAPI, HTTPException, Query, Request
from fastapi.responses import FileResponse, JSONResponse
from pydantic import BaseModel

from agent import PROMPT, laufe, waehle_modell
from daten import FAELLE
from pruefung import roi

app = FastAPI(docs_url=None, redoc_url=None, openapi_url=None)
SEITE = Path(__file__).parent / "index.html"
# ponytail: Zähler je Serverinstanz. Die harte Grenze ist das Budget des Projekts im AI Gateway (README).
JE_BESUCHER, GESAMT, FENSTER_S = 12, 150, 3600
_laeufe: deque[tuple[float, str]] = deque()


def erlaubt(wer: str, jetzt: float) -> bool:
    while _laeufe and _laeufe[0][0] <= jetzt - FENSTER_S:
        _laeufe.popleft()
    if len(_laeufe) >= GESAMT or sum(w == wer for _, w in _laeufe) >= JE_BESUCHER:
        return False
    _laeufe.append((jetzt, wer))
    return True


class Auftrag(BaseModel):
    fall: str


@app.get("/")
def seite():
    return FileResponse(SEITE)


@app.get("/api/faelle")
def faelle(request: Request):
    return {"modell": waehle_modell(request.headers.get("x-vercel-oidc-token")),
            "prompt": PROMPT, "faelle": [{"id": i, "titel": f["titel"], "text": f["text"]} for i, f in FAELLE.items()]}


@app.post("/api/pruefe")
def pruefe_fall(auftrag: Auftrag, request: Request):
    if auftrag.fall not in FAELLE:          # nur feste Fälle: kein freier Text, keine echten Daten, planbare Kosten
        raise HTTPException(404, "This case does not exist.")
    wer = (request.headers.get("x-real-ip") or (request.client.host if request.client else "?"))
    if not erlaubt(wer, time.time()):
        raise HTTPException(429, "The hourly limit is reached. Please try again later.")
    try:
        return laufe(auftrag.fall, request.headers.get("x-vercel-oidc-token"))
    except Exception as e:
        logging.error("Lauf gescheitert: %s %s", type(e).__name__, getattr(e, "status_code", ""))     # ohne Inhalt
        return JSONResponse({"detail": "The model is not reachable right now. The invoice goes to a human."}, 502)


@app.get("/api/roi")
def rechne(rechnungen: int = Query(ge=1, le=100_000), minuten_hand: float = Query(ge=0, le=120), minuten_kontrolle: float = Query(ge=0, le=120),
           stundensatz: float = Query(ge=0, le=500), quote: float = Query(ge=0, le=1), kosten_lauf: float = Query(ge=0, le=10),
           fixkosten: float = Query(ge=0, le=100_000)):
    return roi(rechnungen, minuten_hand, minuten_kontrolle, stundensatz, quote, kosten_lauf, fixkosten)
