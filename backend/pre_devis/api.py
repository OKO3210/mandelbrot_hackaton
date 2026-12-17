from dataclasses import asdict
from pathlib import Path
from typing import Literal

from fastapi import FastAPI, HTTPException, Request
from starlette.concurrency import run_in_threadpool
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field

from .calcul import PreDevis, calculer
from .extraction import Extraction, ExtractionIndisponible, extraire, rapprocher_catalogue
from .referentiel import charger
from .tva import code_regle_produit
from .transcription import MAX_AUDIO_BYTES, transcrire


DOSSIER = Path(__file__).resolve().parent
DONNEES = DOSSIER / "data"
PRODUITS, REGLES = charger(DONNEES / "2-Referentiels-Ateliers-Michel.xlsx")

app = FastAPI(title="Ateliers Michel — Pré-devis")
app.mount("/ui", StaticFiles(directory=DOSSIER / "ui"), name="ui")


class Note(BaseModel):
    texte: str = Field(min_length=10, max_length=4000)


class Exemple(BaseModel):
    note: str
    extraction: Extraction


@app.get("/", include_in_schema=False)
def page() -> FileResponse:
    return FileResponse(DOSSIER / "ui" / "index.html")


@app.get("/api/referentiel")
def referentiel() -> dict:
    return {
        "produits": [
            {**asdict(produit), "code_regle_tva": code_regle_produit(produit)}
            for produit in PRODUITS.values()
        ],
        "regles": [asdict(regle) for regle in REGLES.values()],
    }


@app.get("/api/pre-devis/exemple")
def exemple(cas: Literal["gaudin", "tva"] = "gaudin") -> Exemple:
    if cas == "tva":
        resultat = Exemple.model_validate_json((DONNEES / "exemple-tva.json").read_text(encoding="utf-8"))
    else:
        resultat = Exemple(
            note=(DONNEES / "note_01.txt").read_text(encoding="utf-8"),
            extraction=Extraction.model_validate_json(
                (DONNEES / "exemple-gaudin.json").read_text(encoding="utf-8")
            ),
        )
    rapprocher_catalogue(resultat.extraction, resultat.note, PRODUITS)
    return resultat


@app.post("/api/pre-devis/extraction")
def extraction(demande: Note) -> Extraction:
    if len(demande.texte.strip()) < 10:
        raise HTTPException(422, "Colle une note de chantier avant de lancer l’extraction.")
    try:
        return extraire(demande.texte, PRODUITS)
    except ExtractionIndisponible as erreur:
        raise HTTPException(503, str(erreur)) from erreur


@app.post("/api/pre-devis/calcul")
def chiffrage(demande: PreDevis) -> dict:
    try:
        return calculer(demande, PRODUITS, REGLES)
    except ValueError as erreur:
        raise HTTPException(422, str(erreur)) from erreur


@app.post("/api/pre-devis/transcription")
async def transcription(request: Request):
    if not request.headers.get("content-type", "").startswith("audio/"):
        raise HTTPException(415, "Format audio non reconnu.")
    audio = bytearray()
    async for chunk in request.stream():
        if len(audio) + len(chunk) > MAX_AUDIO_BYTES:
            raise HTTPException(413, "Enregistrement trop volumineux.")
        audio.extend(chunk)
    if not audio:
        raise HTTPException(422, "Enregistrement vide.")
    try:
        texte = await run_in_threadpool(transcrire, bytes(audio))
    except ImportError as exc:
        raise HTTPException(503, "Whisper est indisponible sur le serveur.") from exc
    except Exception as exc:
        raise HTTPException(503, "La transcription audio a échoué.") from exc
    return {"texte": texte}
