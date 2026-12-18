"""Routes : POST /api/referentiel/question et GET /health.

Les dépendances (base, recherche, LLM, date du jour) sont injectées : les tests les remplacent.
Si la base ou le LLM ne répond pas, l'API renvoie une erreur 503 claire, jamais une réponse inventée.
"""

from datetime import date
from functools import lru_cache, partial

from fastapi import APIRouter, Depends, HTTPException
from neo4j.exceptions import DriverError, Neo4jError

from backend.config import CORRESPONDANCES

from .agent import repondre
from ..ingestion.correspondances import lire_correspondances
from ..graphe.acces_neo4j import Graphe
from .client_llm import LLMIndisponible, appeler_groq
from ..modeles import QuestionRequete, ReponseQuestion
from ..retrieval.recherche_plein_texte import RechercheMotsCles

BASE_INDISPONIBLE = (
    "Base Neo4j injoignable. AuraDB Free se met en pause après 72 h sans activité : "
    "la reprendre depuis la console Neo4j Aura, puis réessayer."
)

router = APIRouter(tags=["Question au référentiel"])


@lru_cache(maxsize=1)
def graphe_partage() -> Graphe:
    return Graphe.depuis_env()


def obtenir_graphe():
    try:
        return graphe_partage()
    except RuntimeError as erreur:          # variables NEO4J_* absentes
        raise HTTPException(503, f"{BASE_INDISPONIBLE} ({erreur})") from erreur


@lru_cache(maxsize=1)
def obtenir_correspondances() -> dict:
    return lire_correspondances(CORRESPONDANCES)


def obtenir_recherche(graphe=Depends(obtenir_graphe)):
    return RechercheMotsCles(graphe)


def obtenir_llm(correspondances: dict = Depends(obtenir_correspondances)):
    reglages = correspondances["llm"]
    return partial(
        appeler_groq,
        tentatives=reglages["tentatives"],
        attente=reglages["attente_secondes"],
        requetes_par_minute=reglages["requetes_par_minute"],
        tokens_par_minute=reglages["tokens_par_minute"],
        effort_raisonnement=reglages["effort_raisonnement"],
    )


def obtenir_date() -> date:
    return date.today()


@router.get("/health")
def sante(graphe=Depends(obtenir_graphe)) -> dict:
    try:
        graphe.verifier()
    except (DriverError, Neo4jError) as erreur:
        raise HTTPException(503, BASE_INDISPONIBLE) from erreur
    return {"statut": "ok", "base": "neo4j"}


@router.post("/api/referentiel/question", response_model=ReponseQuestion)
def question(
    requete: QuestionRequete,
    graphe=Depends(obtenir_graphe),
    recherche=Depends(obtenir_recherche),
    llm=Depends(obtenir_llm),
    au: date = Depends(obtenir_date),
    correspondances: dict = Depends(obtenir_correspondances),
) -> ReponseQuestion:
    try:
        return repondre(
            requete, referentiel=graphe.referentiel(), recherche=recherche,
            llm=llm, au=au, correspondances=correspondances,
        )
    except (DriverError, Neo4jError) as erreur:
        raise HTTPException(503, BASE_INDISPONIBLE) from erreur
    except LLMIndisponible as erreur:
        raise HTTPException(503, f"LLM indisponible : {erreur}") from erreur
