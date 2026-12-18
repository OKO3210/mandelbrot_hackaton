"""Règles métier : TVA et accords fournisseurs.

Fonctions pures : ni base, ni LLM, ni date du jour implicite. Taux, seuils, délai d'alerte et rôles
des règles arrivent en paramètres (règles lues dans le graphe, correspondances.toml).
"""

import operator
from datetime import date
from unicodedata import normalize

from ..modeles import Accord, DecisionTva, EtatAccord, Produit, Regle

COMPARER = {"<=": operator.le, ">": operator.gt}


# --- Affichage ------------------------------------------------------------------------------

def nombre_fr(valeur: float) -> str:
    """1.3 → « 1,3 », 20.0 → « 20 »."""
    return f"{valeur:g}".replace(".", ",")


def pourcent(valeur: float) -> str:
    return f"{nombre_fr(valeur)} %"


# --- TVA ------------------------------------------------------------------------------------

def appliquer(regle: Regle, motif: str, correspondances: dict) -> DecisionTva:
    """Taux de la règle, avec les réserves de cette règle seulement."""
    if regle.taux_tva is None:
        return DecisionTva(
            statut="donnee_manquante",
            motif=f"Le taux de la règle {regle.code} manque dans le référentiel.",
        )
    return DecisionTva(
        statut="repondu",
        motif=motif,
        taux_tva=regle.taux_tva,
        regle=regle.code,
        reserves=correspondances["regles"].get(regle.code, {}).get("reserves", []),
    )


def regle_de_la_categorie(categorie: str, regles: list[Regle]) -> Regle | None:
    # Les majorations ne sont rattachées à aucune catégorie : elles ne peuvent pas être choisies ici.
    return next((r for r in regles if r.type != "majoration" and categorie in r.categories), None)


def determiner_tva(
    produit: Produit,
    regles: list[Regle],
    logement_plus_de_2_ans: bool | None,
    usage: str | None,
    correspondances: dict,
) -> DecisionTva:
    par_code = {regle.code: regle for regle in regles}
    roles = correspondances["tva"]
    regle = regle_de_la_categorie(produit.categorie, regles)

    # 1. Catégorie soumise directement à une règle de TVA (agencement sur mesure).
    if regle is not None and regle.type == "tva_defaut":
        return appliquer(regle, f"Catégorie « {produit.categorie} »", correspondances)

    # 2. Local professionnel, ou logement de 2 ans ou moins.
    if usage == "professionnel" or logement_plus_de_2_ans is False:
        motif = "Local professionnel" if usage == "professionnel" else "Logement achevé depuis 2 ans ou moins"
        return appliquer(par_code[roles["regle_taux_normal"]], motif, correspondances)

    # 3. Information manquante : aucun taux, on demande.
    manquantes = [
        nom for nom, valeur in (("logement_plus_de_2_ans", logement_plus_de_2_ans), ("usage", usage))
        if valeur is None
    ]
    if manquantes:
        return DecisionTva(
            statut="precision_requise",
            motif="Le taux dépend de l'âge du logement et de son usage.",
            precisions=manquantes,
        )

    # 4 et 5. Habitation de plus de 2 ans : seuil de la règle RGE de la catégorie.
    if regle is None:
        return DecisionTva(
            statut="donnee_manquante",
            motif=f"Aucune règle n'est rattachée à la catégorie « {produit.categorie} » : "
                  "la donnée manque dans le référentiel.",
        )
    if produit.performance is None:
        return DecisionTva(
            statut="donnee_manquante",
            motif=f"La performance thermique de {produit.ref} manque dans le référentiel : "
                  f"impossible de vérifier le seuil de {regle.code}.",
        )
    mesure = f"{produit.type_performance} {nombre_fr(produit.performance)} (seuil {regle.operateur} {nombre_fr(regle.seuil)})"
    if COMPARER[regle.operateur](produit.performance, regle.seuil):
        return appliquer(regle, f"Seuil {regle.code} respecté : {mesure}", correspondances)
    return appliquer(
        par_code[roles["regle_renovation"]], f"Seuil {regle.code} non respecté : {mesure}", correspondances
    )


def tva_pour_candidats(
    produits: list[Produit],
    regles: list[Regle],
    logement_plus_de_2_ans: bool | None,
    usage: str | None,
    correspondances: dict,
) -> DecisionTva:
    """Plusieurs produits possibles : une seule réponse si la décision est la même pour tous,
    sinon on demande lequel. Aucun produit n'est choisi à la place de Bruno."""
    refs = [produit.ref for produit in produits]
    if not produits:
        return DecisionTva(statut="non_trouve", motif="Aucun produit du référentiel ne correspond.")
    decisions = [
        determiner_tva(produit, regles, logement_plus_de_2_ans, usage, correspondances) for produit in produits
    ]
    identiques = {
        (d.statut, d.taux_tva, d.regle, tuple(d.reserves), tuple(d.precisions)) for d in decisions
    }
    if len(identiques) == 1:
        return decisions[0].model_copy(update={"produits": refs})
    return DecisionTva(
        statut="precision_requise",
        motif="Plusieurs produits correspondent et leur TVA diffère : lequel ?",
        precisions=["produit"],
        produits=refs,
    )


# --- Accords --------------------------------------------------------------------------------

def normaliser(texte: str) -> str:
    """Sans casse, sans accents, espaces superflus retirés."""
    sans_accents = normalize("NFKD", texte).encode("ascii", "ignore").decode()
    return " ".join(sans_accents.casefold().split())


def etat_accord(accord: Accord, au: date, jours_alerte: int) -> EtatAccord:
    """Actif si l'Excel dit « Oui » ET si la date de fin n'est pas dépassée (dernier jour inclus)."""
    commun = dict(
        fournisseur=accord.fournisseur, statut="accord", actif_declare=accord.actif_declare,
        remise_pct=accord.remise_pct, date_fin=accord.date_fin, note=accord.note,
    )
    if accord.date_fin is None:
        return EtatAccord(**commun, actif=False, motif="date de fin absente")

    jours = (accord.date_fin - au).days
    actif = accord.actif_declare and jours >= 0
    if actif:
        motif = None
    elif not accord.actif_declare:
        motif = "accord déclaré inactif dans le référentiel"
    else:
        motif = "date de fin dépassée"
    return EtatAccord(
        **commun,
        actif=actif,
        jours_restants=jours if jours >= 0 else None,
        expire_bientot=actif and jours <= jours_alerte,
        motif=motif,
    )


def etat_accords(accords: list[Accord], au: date, jours_alerte: int) -> list[EtatAccord]:
    return [etat_accord(accord, au, jours_alerte) for accord in accords]


def accords_du_fournisseur(
    recherche: str, fournisseurs: list[str], accords: list[Accord], au: date, correspondances: dict
) -> list[EtatAccord]:
    """Tous les fournisseurs dont le nom contient la recherche : plusieurs résultats possibles,
    aucun n'est choisi à la place de Bruno."""
    cle = normaliser(recherche)
    connus = sorted(set(fournisseurs) | {accord.fournisseur for accord in accords})
    trouves = [nom for nom in connus if cle and cle in normaliser(nom)]
    if not trouves:
        return [EtatAccord(
            fournisseur=recherche.strip(), statut="fournisseur_inconnu", actif=False,
            motif="fournisseur absent du référentiel",
        )]

    par_nom = {accord.fournisseur: accord for accord in accords}
    internes = {normaliser(nom) for nom in correspondances["fabrication_interne"]}
    jours_alerte = correspondances["jours_alerte_expiration"]
    etats = []
    for nom in trouves:
        if normaliser(nom) in internes:
            etats.append(EtatAccord(
                fournisseur=nom, statut="fabrication_interne", actif=False,
                motif="fabrication interne, sans accord commercial",
            ))
        elif nom in par_nom:
            etats.append(etat_accord(par_nom[nom], au, jours_alerte))
        else:
            etats.append(EtatAccord(
                fournisseur=nom, statut="aucun_accord", actif=False,
                motif="aucune ligne d'accord dans le référentiel",
            ))
    return etats
