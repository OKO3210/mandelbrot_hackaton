"""Faits tirés de la question : âge du bâtiment, usage, date demandée pour un accord.

Le LLM recopie des passages exacts de la question (« maison de 1978 », « le 15 janvier »). Il ne
conclut jamais « plus de 2 ans ». Le code vérifie que chaque passage figure dans la question, qu'il
désigne bien un bâtiment, puis calcule avec la date du jour passée en paramètre.
Les champs de la requête priment ; s'ils contredisent la question, on demande.
"""

import re
from datetime import date

from pydantic import BaseModel

from ..modeles import Chantier
from .tva_et_accords import normaliser

LIBELLE_USAGE = {"habitation": "habitation", "professionnel": "local professionnel"}
NOM_DU_LIEU = {"habitation": "logement", "professionnel": "local", None: "bâtiment"}
MOIS = ["janvier", "fevrier", "mars", "avril", "mai", "juin", "juillet", "aout", "septembre", "octobre",
        "novembre", "decembre"]


class Contexte(BaseModel):
    logement_plus_de_2_ans: bool | None = None
    usage: str | None = None
    faits: list[str] = []
    conflits: list[str] = []


def present(passage: str, question: str) -> bool:
    return bool(passage) and normaliser(passage) in normaliser(question)


def selon_ecart(ecart: int) -> bool | None:
    """3 ans ou plus : plus de 2 ans · 0 ou 1 : 2 ans ou moins · 2 : impossible à trancher."""
    return True if ecart >= 3 else False if ecart <= 1 else None


# --- Bâtiment -------------------------------------------------------------------------------

def motifs_batiment(correspondances: dict) -> tuple[re.Pattern, re.Pattern]:
    """Une année ou un âge n'est retenu que rattaché à un bâtiment : « maison de 1978 »,
    « appartement construit en 1978 », « construit en 1978 », « maison 1978 », « maison de 40 ans »."""
    noms = "|".join(re.escape(normaliser(n)) for n in correspondances["batiment"]["noms"])
    verbes = "|".join(re.escape(normaliser(v)) for v in correspondances["batiment"]["verbes"])
    rattachement = rf"(?:\b(?:{noms})\b(?:\s+[\w']+){{0,3}}?\s+(?:de|du|en|datant de)|\b(?:{verbes})\s+(?:en|de))"
    # Style des notes de chantier : « maison 1978 », l'année collée au nom du bâtiment.
    annee = re.compile(rf"(?:{rattachement}|\b(?:{noms})\b)\s+(\d{{4}})\b")
    age = re.compile(rf"(?:\b(?:{noms})\b(?:\s+[\w']+){{0,3}}?\s+(?:de|a)|\b(?:{verbes})\s+il y a)\s+(\d{{1,3}})\s+ans\b")
    return annee, age


def batiment_dans_les_passages(
    passages: list[str], question: str, au: date, correspondances: dict
) -> tuple[list[tuple[str, int, bool | None]], list[str]]:
    """→ ([(« année » ou « âge », valeur, plus de 2 ans ?)], noms de bâtiment rencontrés)."""
    motif_annee, motif_age = motifs_batiment(correspondances)
    lus, noms = [], []
    for passage in passages:
        if not isinstance(passage, str) or not present(passage, question):
            continue
        texte = normaliser(passage).strip()
        if re.fullmatch(r"\d{4}", texte):
            # Année recopiée seule : on la relit dans la question, avec le même motif strict.
            # « logement de 1978 » est retenu, « 1978 fenêtres » reste ignoré.
            texte = " ".join(t.group(0) for t in motif_annee.finditer(normaliser(question)) if t.group(1) == texte)
            if not texte:
                continue
        for trouve in motif_annee.finditer(texte):
            annee = int(trouve.group(1))
            if 1000 < annee <= au.year:
                lus.append(("annee", annee, selon_ecart(au.year - annee)))
        for trouve in motif_age.finditer(texte):
            age = int(trouve.group(1))
            lus.append(("age", age, selon_ecart(age)))
        noms.append(texte)
    return lus, noms


def usage_des_mots(textes: list[str], correspondances: dict) -> str | None:
    for usage, mots in correspondances["usage"].items():
        if any(re.search(rf"\b{re.escape(normaliser(m))}\b", texte) for m in mots for texte in textes):
            return usage
    return None


def fait_batiment(nature: str, valeur: int, usage: str | None) -> str:
    lieu = NOM_DU_LIEU[usage]
    return f"{lieu} de {valeur}" if nature == "annee" else f"{lieu} de {valeur} ans"


def resoudre_contexte(
    question: str,
    *,
    passages: list[str],
    mot_usage: str | None,
    requete_logement: bool | None,
    requete_usage: str | None,
    au: date,
    correspondances: dict,
) -> Contexte:
    lus, textes_batiment = batiment_dans_les_passages(passages or [], question, au, correspondances)
    conflits = []

    # Usage : le mot recopié, sinon le nom du bâtiment (« maison de 1978 » vaut habitation).
    mot = normaliser(mot_usage) if isinstance(mot_usage, str) and present(mot_usage, question) else None
    usage = usage_des_mots([mot] if mot else textes_batiment, correspondances)
    if requete_usage is not None:
        if usage is not None and usage != requete_usage:
            conflits.append(f"La question indique « {LIBELLE_USAGE[usage]} », la requête « {LIBELLE_USAGE[requete_usage]} ».")
            usage = None
        else:
            usage = requete_usage

    # Âge : deux années de bâtiment différentes, on demande laquelle.
    faits_age = list(dict.fromkeys(fait_batiment(nature, valeur, usage) for nature, valeur, _ in lus))
    valeurs = {plus_de_2_ans for _, _, plus_de_2_ans in lus}
    annees = {valeur for nature, valeur, _ in lus if nature == "annee"}
    logement = None
    if len(annees) > 1 or len(valeurs) > 1:
        conflits.append(f"Deux années de construction différentes ({', '.join(faits_age)}) : "
                        "laquelle correspond à l'endroit des travaux ?")
    elif valeurs:
        logement = valeurs.pop()
    if requete_logement is not None and not (len(annees) > 1 or len(valeurs) > 1):
        if logement is not None and logement != requete_logement:
            conflits.append(f"La question indique « {', '.join(faits_age)} », la requête dit le contraire.")
            logement = None
        elif logement is None:                  # la question ne tranchait pas : le champ décide
            logement = requete_logement
            etat = "achevé depuis plus de 2 ans" if requete_logement else "achevé depuis 2 ans ou moins"
            faits_age = [f"{NOM_DU_LIEU[usage]} {etat}"]

    faits = faits_age + ([LIBELLE_USAGE[usage]] if usage else [])
    return Contexte(logement_plus_de_2_ans=logement, usage=usage, faits=faits, conflits=conflits)


def avec_chantier(contexte: Contexte, chantier: Chantier, au: date) -> Contexte:
    """Complète avec la note de chantier du client. Ce que dit la question prime ; si elle contredit
    la note, on demande. Ce que la note ne dit pas reste inconnu."""
    faits, conflits = list(contexte.faits), list(contexte.conflits)
    logement, usage = contexte.logement_plus_de_2_ans, contexte.usage
    if chantier.usage:
        if usage is None:
            usage = chantier.usage
            faits.append(f"{LIBELLE_USAGE[usage]} ({chantier.note})")
        elif usage != chantier.usage:
            conflits.append(f"La question indique « {LIBELLE_USAGE[usage]} », la note {chantier.note} "
                            f"« {LIBELLE_USAGE[chantier.usage]} » : lequel retenir ?")
    if chantier.annee:
        selon_note = selon_ecart(au.year - chantier.annee)
        fait = f"{chantier.logement or NOM_DU_LIEU[usage]} de {chantier.annee} ({chantier.note})"
        if logement is None:
            logement = selon_note
            faits.insert(0, fait)
        elif selon_note is not None and logement != selon_note:
            conflits.append(f"La question et la note ({fait}) ne disent pas la même chose de l'âge du "
                            "logement : lequel retenir ?")
    return Contexte(logement_plus_de_2_ans=logement, usage=usage, faits=faits, conflits=conflits)


# --- Date demandée pour un accord -----------------------------------------------------------

def prochaine(jour: int, mois: int, au: date) -> date:
    """Sans année : cette année si la date n'est pas passée, sinon l'an prochain."""
    candidate = date(au.year, mois, jour)
    return candidate if candidate >= au else date(au.year + 1, mois, jour)


def date_demandee(passage: str | None, question: str, au: date) -> date | None:
    """None : pas de date (on évalue à la date du jour). ValueError : date incompréhensible."""
    if not isinstance(passage, str) or not present(passage, question):
        return None
    texte = normaliser(passage)
    if "aujourd'hui" in texte or "aujourdhui" in texte:
        return au
    if iso := re.search(r"\b(\d{4})-(\d{2})-(\d{2})\b", texte):
        return date(int(iso[1]), int(iso[2]), int(iso[3]))
    if chiffres := re.search(r"\b(\d{1,2})/(\d{1,2})(?:/(\d{2}|\d{4}))?\b", texte):
        jour, mois, annee = int(chiffres[1]), int(chiffres[2]), chiffres[3]
    elif lettres := re.search(rf"\b(\d{{1,2}}|1er)\s+({'|'.join(MOIS)})(?:\s+(\d{{4}}))?\b", texte):
        jour, mois, annee = (1 if lettres[1] == "1er" else int(lettres[1])), MOIS.index(lettres[2]) + 1, lettres[3]
    else:
        raise ValueError(f"Date incomprise : « {passage} »")
    if annee is None:
        return prochaine(jour, mois, au)
    return date(int(annee) + (2000 if len(annee) == 2 else 0), mois, jour)
