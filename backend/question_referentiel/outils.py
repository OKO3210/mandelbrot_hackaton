"""Les quatre outils du LLM : chercher un produit, déterminer la TVA, consulter les accords, lire une règle.

Le LLM choisit l'outil et recopie des mots de la question. Tout le reste est fait ici, par le code :
les décisions (regles.py), les sources, les réserves et la liste des taux qu'il a le droit de citer.
"""

import json
from datetime import date

from .excel import ONGLET_ACCORDS, ONGLET_PRODUITS, ONGLET_REGLES, fournisseurs
from .faits import resoudre_contexte
from .modeles import EtatAccord, Produit, QuestionRequete, Referentiel, Regle, ResultatOutil, Source
from .recherche import RechercheProduit
from .regles import accords_du_fournisseur, etat_accords, nombre_fr, pourcent, tva_pour_candidats

QUESTIONS_PRECISION = {
    "logement_plus_de_2_ans": "le logement est-il achevé depuis plus de 2 ans ?",
    "usage": "s'agit-il d'une habitation ou d'un local professionnel ?",
}


def definitions(referentiel: Referentiel) -> list[dict]:
    """Schémas JSON envoyés au LLM. Les codes de règle viennent du graphe, pas du code."""
    regles = "; ".join(f"{r.code} : {(r.condition or '')[:100]}" for r in referentiel.regles)

    def outil(nom, description, proprietes, requis=()):
        # Un paramètre facultatif accepte null : le LLM l'envoie pour un fait absent de la question,
        # et Groq refuse (400) un appel qui ne respecte pas le schéma.
        for cle, schema in proprietes.items():
            if cle not in requis:
                schema["type"] = [schema["type"], "null"]
        return {"type": "function", "function": {
            "name": nom, "description": description,
            "parameters": {"type": "object", "properties": proprietes, "required": list(requis)},
        }}

    texte = {"type": "string"}
    return [
        outil("chercher_produit",
              "Trouve les produits du catalogue qui correspondent à une description ou à une référence.",
              {"description": {**texte, "description": "Mots du produit tirés de la question (type, matériau, "
                                                        "marque) ou référence exacte. Sans nom de client."}},
              ["description"]),
        outil("determiner_tva",
              "Détermine le taux de TVA d'un produit. Recopie les faits de la question tels quels, "
              "sans rien en conclure. Laisse vide ce que la question ne dit pas.",
              {"produit": {**texte, "description": "Description ou référence du produit."},
               "annee_construction": {"type": "integer", "description": "Année écrite dans la question, ex. 1978."},
               "age_logement_ans": {"type": "integer", "description": "Âge en années écrit dans la question."},
               "usage": {**texte, "description": "Mot de la question qui dit l'usage, recopié tel quel : "
                                                 "maison, appartement, logement, local professionnel…"}},
              ["produit"]),
        outil("consulter_accords",
              "Accords commerciaux des fournisseurs : actif ou non, remise, date de fin. "
              "Sans fournisseur : tous les accords.",
              {"fournisseur": {**texte, "description": "Nom du fournisseur, ou vide pour tous."}}),
        outil("lire_regle",
              f"Lit une règle du référentiel. Règles disponibles : {regles}",
              {"code": {"type": "string", "enum": [r.code for r in referentiel.regles]}},
              ["code"]),
    ]


# --- Aides ----------------------------------------------------------------------------------

def source_produit(produit: Produit) -> Source:
    return Source(reference=produit.ref, onglet=ONGLET_PRODUITS, origine=produit.source_catalogue)


def source_regle(regle: Regle) -> Source:
    return Source(reference=regle.code, onglet=ONGLET_REGLES, origine=regle.source_reglementaire)


def entier(valeur) -> int | None:
    try:
        return int(valeur) if valeur is not None and str(valeur).strip() != "" else None
    except (TypeError, ValueError):
        return None


def description_produit(produit: Produit) -> str:
    mesure = f", {produit.type_performance} {nombre_fr(produit.performance)}" if produit.performance is not None else ""
    return f"{produit.ref} : {produit.designation} ({produit.categorie}, {produit.fournisseur}{mesure})"


def trouver_produits(description: str, referentiel: Referentiel, recherche: RechercheProduit) -> list[Produit]:
    """Référence exacte d'abord, sinon recherche plein texte."""
    par_ref = {produit.ref.lower(): produit for produit in referentiel.produits}
    cle = description.strip().lower()
    if cle in par_ref:
        return [par_ref[cle]]
    return [par_ref[ref.lower()] for ref in recherche.chercher(description) if ref.lower() in par_ref]


# --- Outils ---------------------------------------------------------------------------------

def chercher_produit(arguments: dict, referentiel: Referentiel, recherche: RechercheProduit, **_) -> ResultatOutil:
    description = str(arguments.get("description") or "")
    produits = trouver_produits(description, referentiel, recherche)
    if not produits:
        return ResultatOutil(outil="chercher_produit", statut="non_trouve",
                             resume=f"Aucun produit du référentiel ne correspond à « {description} ».")
    return ResultatOutil(
        outil="chercher_produit", statut="repondu",
        resume=" ; ".join(description_produit(produit) for produit in produits),
        donnees=[produit.proprietes() | {"categorie": produit.categorie, "fournisseur": produit.fournisseur}
                 for produit in produits],
        sources=[source_produit(produit) for produit in produits],
    )


def determiner_tva(
    arguments: dict, referentiel: Referentiel, recherche: RechercheProduit,
    requete: QuestionRequete, au: date, correspondances: dict,
) -> ResultatOutil:
    description = str(arguments.get("produit") or "")
    produits = trouver_produits(description, referentiel, recherche)
    contexte = resoudre_contexte(
        requete.question,
        annee=entier(arguments.get("annee_construction")),
        age=entier(arguments.get("age_logement_ans")),
        mot_usage=arguments.get("usage"),
        requete_logement=requete.logement_plus_de_2_ans,
        requete_usage=requete.usage,
        au=au, correspondances=correspondances,
    )
    commun = dict(outil="determiner_tva", faits=contexte.faits)
    if not produits:
        return ResultatOutil(**commun, statut="non_trouve",
                             resume=f"Aucun produit du référentiel ne correspond à « {description} ».")
    if contexte.conflits:
        return ResultatOutil(**commun, statut="precision_requise",
                             resume="Précision nécessaire : " + " ".join(contexte.conflits))

    decision = tva_pour_candidats(produits, referentiel.regles, contexte.logement_plus_de_2_ans,
                                  contexte.usage, correspondances)
    commun["donnees"] = {"decision": decision.model_dump(),
                         "produits": [description_produit(produit) for produit in produits]}
    sources_produits = [source_produit(produit) for produit in produits]

    if decision.statut == "repondu":
        regle = next(r for r in referentiel.regles if r.code == decision.regle)
        return ResultatOutil(
            **commun, statut="repondu",
            resume=f"TVA {pourcent(decision.taux_tva)} (règle {decision.regle}) pour "
                   f"{', '.join(decision.produits)}. {decision.motif}.",
            sources=[source_regle(regle), *sources_produits],
            reserves=decision.reserves,
            taux=[decision.taux_tva],
        )
    if decision.statut == "donnee_manquante":
        return ResultatOutil(**commun, statut="donnee_manquante", resume=decision.motif, sources=sources_produits)
    if decision.precisions == ["produit"]:
        return ResultatOutil(
            **commun, statut="precision_requise",
            resume="Plusieurs produits correspondent et leur TVA diffère, lequel ? "
                   + " ; ".join(description_produit(produit) for produit in produits),
            produits_a_choisir=decision.produits,
        )
    return ResultatOutil(
        **commun, statut="precision_requise",
        resume="Précision nécessaire : " + " ".join(QUESTIONS_PRECISION[p] for p in decision.precisions),
    )


def resume_accord(etat: EtatAccord) -> str:
    if etat.statut != "accord":
        return f"{etat.fournisseur} : {etat.motif}."
    fin = f", fin le {etat.date_fin:%d/%m/%Y}" if etat.date_fin else ""
    if not etat.actif:
        return f"{etat.fournisseur} : accord inactif ({etat.motif}{fin})."
    alerte = f", expire dans {etat.jours_restants} jours" if etat.expire_bientot else ""
    return f"{etat.fournisseur} : accord actif, remise {pourcent(etat.remise_pct or 0)}{fin}{alerte}."


def consulter_accords(arguments: dict, referentiel: Referentiel, au: date, correspondances: dict, **_) -> ResultatOutil:
    fournisseur = str(arguments.get("fournisseur") or "").strip()
    if fournisseur:
        etats = accords_du_fournisseur(fournisseur, fournisseurs(referentiel.produits), referentiel.accords,
                                       au, correspondances)
    else:
        etats = etat_accords(referentiel.accords, au, correspondances["jours_alerte_expiration"])
    if all(etat.statut == "fournisseur_inconnu" for etat in etats):
        return ResultatOutil(outil="consulter_accords", statut="non_trouve",
                             resume=f"Fournisseur « {fournisseur} » absent du référentiel.")
    # Le compte est fait par le code : le LLM n'a pas à dénombrer les lignes lui-même.
    actifs = sorted(etat.fournisseur for etat in etats if etat.actif)
    compte = (f"{len(actifs)} accords actifs sur {len(etats)} : {', '.join(actifs) or 'aucun'}. "
              if len(etats) > 1 else "")
    return ResultatOutil(
        outil="consulter_accords", statut="repondu",
        resume=compte + " ".join(resume_accord(etat) for etat in etats),
        donnees=[etat.model_dump() for etat in etats],
        sources=[Source(reference=etat.fournisseur,
                        onglet=ONGLET_ACCORDS if etat.statut == "accord" else ONGLET_PRODUITS)
                 for etat in etats],
        reserves=list(dict.fromkeys(etat.note for etat in etats if etat.note)),
        taux=[etat.remise_pct for etat in etats if etat.remise_pct is not None],
    )


def lire_regle(arguments: dict, referentiel: Referentiel, correspondances: dict, **_) -> ResultatOutil:
    code = str(arguments.get("code") or "").strip().upper()
    regle = next((r for r in referentiel.regles if r.code == code), None)
    if regle is None:
        return ResultatOutil(outil="lire_regle", statut="non_trouve", resume=f"Règle « {code} » absente du référentiel.")
    morceaux = [f"{regle.code} : {regle.condition}."]
    if regle.taux_tva is not None:
        morceaux.append(f"TVA {pourcent(regle.taux_tva)}.")
    if regle.majoration_pose_pct:
        morceaux.append(f"Majoration du temps de pose : {pourcent(regle.majoration_pose_pct)}.")
    return ResultatOutil(
        outil="lire_regle", statut="repondu",
        resume=" ".join(morceaux),
        donnees=regle.proprietes() | {"categories": regle.categories},
        sources=[source_regle(regle)],
        reserves=correspondances["regles"].get(regle.code, {}).get("reserves", []),
        taux=[t for t in (regle.taux_tva, regle.majoration_pose_pct) if t is not None],
    )


OUTILS = {
    "chercher_produit": chercher_produit,
    "determiner_tva": determiner_tva,
    "consulter_accords": consulter_accords,
    "lire_regle": lire_regle,
}


def executer(nom: str, arguments: str | dict, **contexte) -> ResultatOutil:
    """Exécute l'outil demandé. Un nom ou des arguments invalides donnent un résultat vide, pas une erreur."""
    if isinstance(arguments, str):
        try:
            arguments = json.loads(arguments or "{}")
        except json.JSONDecodeError:
            arguments = None
    if nom not in OUTILS or not isinstance(arguments, dict):
        return ResultatOutil(outil=nom, statut="non_trouve", resume=f"Appel d'outil invalide : {nom}.")
    return OUTILS[nom](arguments, **contexte)
