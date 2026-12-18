"""Raccord de Woody au graphe d'Harold (module question_referentiel).

Woody pose d'abord la question au graphe (Neo4j + Groq). Si le graphe est en panne
(variables absentes, Neo4j injoignable, Groq indisponible) ou ne trouve rien, la route
de Woody répond avec son moteur de secours (regex sur le référentiel Excel).
"""

import logging
from datetime import date

from neo4j.exceptions import DriverError, Neo4jError

from ..pre_devis.tva import ContexteTva
from ..question_referentiel.modeles import QuestionRequete, ReponseQuestion
from ..question_referentiel.orchestration.agent import repondre
from ..question_referentiel.orchestration.routes_api import (
    graphe_partage,
    obtenir_correspondances,
    obtenir_llm,
)
from ..question_referentiel.retrieval.recherche_plein_texte import RechercheMotsCles

journal = logging.getLogger(__name__)

USAGES = {"logement": "habitation", "professionnel": "professionnel"}


def plus_de_2_ans(contexte: ContexteTva, aujourd_hui: date) -> bool | None:
    """Le bâtiment est-il achevé depuis plus de 2 ans ? None quand on ne peut pas le dire."""
    if contexte.date_achevement:
        fin = contexte.date_achevement
        try:
            deux_ans = fin.replace(year=fin.year + 2)
        except ValueError:                  # achevé un 29 février
            deux_ans = fin.replace(year=fin.year + 2, day=28)
        return aujourd_hui > deux_ans
    if contexte.annee_achevement:
        ecart = aujourd_hui.year - contexte.annee_achevement
        if ecart >= 3:                      # achevé au plus tard le 31/12 de cette année-là
            return True
        if ecart <= 1:
            return False
    return None                             # année seule, ni sûr ni impossible : le graphe demandera


def vers_harold(texte: str, reference: str | None, contexte: ContexteTva, aujourd_hui: date,
                page: str | None = None) -> QuestionRequete:
    """Traduit la demande de Woody dans le format attendu par le module d'Harold."""
    return QuestionRequete(
        question=f"{texte} (référence {reference})" if reference else texte,
        logement_plus_de_2_ans=plus_de_2_ans(contexte, aujourd_hui),
        usage=USAGES.get(contexte.usage_local),
        page=page,
    )


def interroger_graphe(requete: QuestionRequete, aujourd_hui: date) -> ReponseQuestion | None:
    """Réponse du graphe, ou None s'il est en panne ou ne trouve rien (Woody passe alors en secours)."""
    try:
        graphe = graphe_partage()
        correspondances = obtenir_correspondances()
        reponse = repondre(
            requete, referentiel=graphe.referentiel(), recherche=RechercheMotsCles(graphe),
            llm=obtenir_llm(correspondances), au=aujourd_hui, correspondances=correspondances,
        )
    except (RuntimeError, DriverError, Neo4jError) as erreur:   # LLMIndisponible hérite de RuntimeError
        journal.warning("Graphe indisponible, Woody passe en secours : %s", erreur)
        return None
    if reponse.statut == "non_trouve":
        return None
    return reponse
