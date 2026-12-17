from dataclasses import asdict
from typing import Literal

from fastapi import APIRouter, HTTPException, Request
from starlette.concurrency import run_in_threadpool
from pydantic import BaseModel, Field

from ..config import EXEMPLES, NOTES_CHANTIER, REFERENTIEL
from .calcul import PreDevis, calculer
from .extraction import Extraction, ExtractionIndisponible, extraire, rapprocher_catalogue
from .referentiel import charger
from .tva import code_regle_produit
from .transcription import MAX_AUDIO_BYTES, transcrire


DONNEES = EXEMPLES
PRODUITS, REGLES = charger(REFERENTIEL)

router = APIRouter(tags=["Pré-devis"])


class Note(BaseModel):
    texte: str = Field(min_length=10, max_length=4000)


class Exemple(BaseModel):
    note: str
    extraction: Extraction


@router.get("/api/referentiel")
def referentiel() -> dict:
    return {
        "produits": [
            {**asdict(produit), "code_regle_tva": code_regle_produit(produit)}
            for produit in PRODUITS.values()
        ],
        "regles": [asdict(regle) for regle in REGLES.values()],
    }


@router.get("/api/pre-devis/exemple")
def exemple(cas: Literal["gaudin", "tva"] = "gaudin") -> Exemple:
    if cas == "tva":
        resultat = Exemple.model_validate_json((DONNEES / "exemple-tva.json").read_text(encoding="utf-8"))
    else:
        resultat = Exemple(
            note=(NOTES_CHANTIER / "note_01.txt").read_text(encoding="utf-8"),
            extraction=Extraction.model_validate_json(
                (DONNEES / "exemple-gaudin.json").read_text(encoding="utf-8")
            ),
        )
    rapprocher_catalogue(resultat.extraction, resultat.note, PRODUITS)
    return resultat


@router.post("/api/pre-devis/extraction")
def extraction(demande: Note) -> Extraction:
    if len(demande.texte.strip()) < 10:
        raise HTTPException(422, "Colle une note de chantier avant de lancer l’extraction.")
    try:
        return extraire(demande.texte, PRODUITS)
    except ExtractionIndisponible as erreur:
        raise HTTPException(503, str(erreur)) from erreur


@router.post("/api/pre-devis/calcul")
def chiffrage(demande: PreDevis) -> dict:
    try:
        return calculer(demande, PRODUITS, REGLES)
    except ValueError as erreur:
        raise HTTPException(422, str(erreur)) from erreur


@router.post("/api/pre-devis/transcription")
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
