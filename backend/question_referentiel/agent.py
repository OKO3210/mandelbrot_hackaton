"""Boucle question → outils → réponse, puis contrôles faits par le code.

Le LLM comprend la question, appelle les outils et rédige. Le code, lui :
- fixe le statut à partir des résultats des outils ;
- remplit sources et réserves, sans jamais les demander au LLM ;
- écarte le texte du LLM s'il cite un taux qu'aucun outil n'a fourni ;
- rappelle les faits utilisés (âge, usage) et les produits entre lesquels choisir ;
- remplace toute réponse sans résultat d'outil par « non trouvé » (pas de culture générale).
"""

import re
from collections.abc import Callable
from datetime import date

from .faits import LIBELLE_USAGE
from .modeles import QuestionRequete, ReponseQuestion, Referentiel, ResultatOutil, Source
from .outils import definitions, executer
from .recherche import RechercheProduit
from .regles import normaliser

PRIORITE = ["precision_requise", "donnee_manquante", "repondu", "non_trouve"]
TAUX_CITE = re.compile(r"(\d+(?:[.,]\d+)?)\s*%")
NON_TROUVE = ("Je ne trouve pas cette information dans le référentiel des Ateliers Michel "
              "(produits, règles RGE et TVA, accords fournisseurs).")

CONSIGNES = """Tu es le copilote de Bruno, menuisier RGE. Tu réponds uniquement à partir du référentiel \
des Ateliers Michel (produits, règles RGE et TVA, accords fournisseurs), en appelant les outils.
- Appelle toujours un outil avant de répondre. Si aucun outil ne s'applique, dis que l'information \
n'est pas dans le référentiel, sans réponse de culture générale.
- Ne donne jamais un taux, un seuil ou une remise qui ne vient pas d'un outil.
- Pour la TVA, appelle determiner_tva en recopiant les faits de la question tels quels (année, âge, \
mot comme « maison »). N'en conclus rien toi-même, l'outil fait le calcul.
- Si l'outil demande une précision, pose la question à Bruno.
- Pour un accord, donne toujours sa date de fin, et signale s'il expire bientôt.
- Réponds en français simple, en deux ou trois phrases de texte brut, sans Markdown (ni gras, ni \
liste, ni titre). Quand une règle s'applique, cite son code, sinon n'en parle pas. Rappelle les \
faits utilisés (par exemple « logement de 1978, habitation »)."""

Llm = Callable[[list[dict], list[dict]], dict]


def unique(elements):
    return list(dict.fromkeys(elements))


def taux_autorises(texte: str, autorises: set[float]) -> bool:
    cites = {round(float(nombre.replace(",", ".")), 4) for nombre in TAUX_CITE.findall(texte)}
    return cites <= autorises


def comparable(texte: str) -> str:
    """Sans casse ni accents, tirets typographiques ramenés au tiret simple (« K‑Line » = « K-Line »)."""
    for tiret in "‐‑‒–—":
        texte = texte.replace(tiret, "-")
    return normaliser(texte)


def fait_present(fait: str, texte: str, correspondances: dict) -> bool:
    """Le texte dit-il déjà ce fait, même formulé autrement ?
    « logement de 1978 » : l'année suffit · « habitation » : maison, appartement, logement… suffisent."""
    nombres = re.findall(r"\d+", fait)
    if nombres:
        return all(re.search(rf"(?<!\d){nombre}(?!\d)", texte) for nombre in nombres)
    usage = next((cle for cle, libelle in LIBELLE_USAGE.items() if libelle == fait), None)
    mots = [fait, *correspondances["usage"].get(usage, [])] if usage else [fait]
    return any(comparable(mot) in comparable(texte) for mot in mots)


def assembler(texte: str, resultats: list[ResultatOutil], correspondances: dict) -> ReponseQuestion:
    statut = min((r.statut for r in resultats), key=PRIORITE.index, default="non_trouve")
    if statut == "non_trouve":
        return ReponseQuestion(reponse=NON_TROUVE, statut="non_trouve", sources=[], reserves=[])

    retenus = [r for r in resultats if r.statut != "non_trouve"]
    autorises = {round(t, 4) for r in retenus for t in r.taux}
    texte = texte.strip()
    if not texte or not taux_autorises(texte, autorises):
        texte = " ".join(r.resume for r in retenus)

    faits = unique(f for r in retenus for f in r.faits)
    manquants = [fait for fait in faits if not fait_present(fait, texte, correspondances)]
    if manquants:
        texte += f" Faits retenus : {', '.join(manquants)}."
    a_choisir = unique(ref for r in retenus for ref in r.produits_a_choisir)
    if any(comparable(ref) not in comparable(texte) for ref in a_choisir):
        texte += f" Produits possibles : {', '.join(a_choisir)}."

    sources = list({(s.reference, s.onglet): s for r in retenus for s in r.sources}.values())
    return ReponseQuestion(
        reponse=texte, statut=statut,
        sources=[Source.model_validate(s) for s in sources],
        reserves=unique(reserve for r in retenus for reserve in r.reserves),
    )


def repondre(
    requete: QuestionRequete,
    *,
    referentiel: Referentiel,
    recherche: RechercheProduit,
    llm: Llm,
    au: date,
    correspondances: dict,
) -> ReponseQuestion:
    outils = definitions(referentiel)
    messages = [{"role": "system", "content": CONSIGNES}, {"role": "user", "content": requete.question}]
    resultats: list[ResultatOutil] = []
    texte = ""
    for _ in range(correspondances["llm"]["tours_max"]):
        message = llm(messages, outils)
        # On ne renvoie au LLM que les champs standard : pas le raisonnement interne (gpt-oss).
        messages.append({cle: message[cle] for cle in ("role", "content", "tool_calls") if cle in message})
        appels = message.get("tool_calls") or []
        if not appels:
            texte = message.get("content") or ""
            break
        for appel in appels:
            resultat = executer(
                appel["function"]["name"], appel["function"].get("arguments") or "{}",
                referentiel=referentiel, recherche=recherche, requete=requete,
                au=au, correspondances=correspondances,
            )
            resultats.append(resultat)
            messages.append({"role": "tool", "tool_call_id": appel.get("id", ""),
                             "name": appel["function"]["name"], "content": resultat.pour_llm()})
    return assembler(texte, resultats, correspondances)
