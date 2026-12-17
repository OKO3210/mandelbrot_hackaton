"""Âge du logement et usage, à partir des faits bruts extraits par le LLM et des champs de la requête.

Le LLM ne conclut jamais « plus de 2 ans » : il recopie une année, un âge ou un mot de la question.
Le code vérifie que ce fait figure bien dans la question, puis fait le calcul avec la date passée en
paramètre. Les champs de la requête priment ; s'ils contredisent la question, on demande.
"""

import re
from datetime import date

from pydantic import BaseModel

from .regles import normaliser

LIBELLE_USAGE = {"habitation": "habitation", "professionnel": "local professionnel"}


class Contexte(BaseModel):
    logement_plus_de_2_ans: bool | None = None
    usage: str | None = None
    faits: list[str] = []
    conflits: list[str] = []


def figure(nombre: int, question: str) -> bool:
    """Le nombre apparaît tel quel dans la question, pas comme morceau d'un autre nombre."""
    return re.search(rf"(?<!\d){nombre}(?!\d)", question) is not None


def selon_ecart(ecart: int) -> bool | None:
    """3 ans ou plus : plus de 2 ans · 0 ou 1 : 2 ans ou moins · 2 : impossible à trancher."""
    return True if ecart >= 3 else False if ecart <= 1 else None


def logement_dans_la_question(
    question: str, annee: int | None, age: int | None, au: date
) -> tuple[bool | None, list[str], list[str]]:
    """→ (plus de 2 ans ?, faits retenus, contradictions)."""
    lus = []
    if annee is not None and figure(annee, question) and annee <= au.year:
        lus.append((selon_ecart(au.year - annee), f"logement de {annee}"))
    if age is not None and figure(age, question) and age >= 0:
        lus.append((selon_ecart(age), f"logement de {age} ans"))
    faits = [fait for _, fait in lus]
    valeurs = {valeur for valeur, _ in lus}
    if len(valeurs) > 1:
        return None, faits, [f"La question donne deux âges incompatibles : {' et '.join(faits)}."]
    return (valeurs.pop() if valeurs else None), faits, []


def usage_dans_la_question(question: str, mot: str | None, correspondances: dict) -> str | None:
    if not mot or normaliser(mot) not in normaliser(question):
        return None
    for usage, mots in correspondances["usage"].items():
        if normaliser(mot) in {normaliser(m) for m in mots}:
            return usage
    return None


def resoudre_contexte(
    question: str,
    *,
    annee: int | None,
    age: int | None,
    mot_usage: str | None,
    requete_logement: bool | None,
    requete_usage: str | None,
    au: date,
    correspondances: dict,
) -> Contexte:
    logement, faits, conflits = logement_dans_la_question(question, annee, age, au)
    if requete_logement is not None:
        if logement is not None and logement != requete_logement:
            conflits.append(f"La question indique « {', '.join(faits)} », la requête dit le contraire.")
            logement = None
        elif logement is None:              # la question ne tranchait pas : le champ décide
            logement = requete_logement
            faits = ["logement de plus de 2 ans" if requete_logement else "logement de 2 ans ou moins"]

    usage = usage_dans_la_question(question, mot_usage, correspondances)
    if requete_usage is not None:
        if usage is not None and usage != requete_usage:
            conflits.append(
                f"La question indique « {LIBELLE_USAGE[usage]} », la requête « {LIBELLE_USAGE[requete_usage]} »."
            )
            usage = None
        else:
            usage = requete_usage
    if usage is not None:
        faits.append(LIBELLE_USAGE[usage])

    return Contexte(logement_plus_de_2_ans=logement, usage=usage, faits=faits, conflits=conflits)
