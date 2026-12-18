"""Lecture des trois onglets du référentiel et conversion en modèles.

Fonctions pures : elles lisent le fichier, n'écrivent nulle part. Toute incohérence entre l'Excel
et correspondances.toml arrête la lecture avec un message qui nomme la ligne en cause.
"""

import re
from datetime import date, datetime
from decimal import Decimal
from pathlib import Path

from openpyxl import load_workbook

from ..modeles import Accord, Produit, Regle

ONGLET_PRODUITS = "Grille_Tarifs_Fournisseurs"
ONGLET_REGLES = "Regles_RGE_2026"
ONGLET_ACCORDS = "Accords_Fournisseurs"

SEUIL_ECRIT = re.compile(r"(<=|>)\s*(\d+(?:[.,]\d+)?)")


# --- Conversions des cellules ---------------------------------------------------------------

def decimal(valeur: object) -> Decimal | None:
    """« 1 470,00 € », « 2,5 h », « 5,5% », « 1,30 » → Decimal. Cellule vide → None."""
    if valeur is None or str(valeur).strip() == "":
        return None
    texte = "".join(str(valeur).split()).replace("€", "").replace("h", "").replace("%", "")
    return Decimal(texte.replace(",", "."))


def nombre(valeur: object) -> float | None:
    resultat = decimal(valeur)
    return None if resultat is None else float(resultat)


def centimes(valeur: object) -> int | None:
    resultat = decimal(valeur)
    if resultat is None:
        return None
    montant = resultat * 100
    if montant != montant.to_integral_value():
        raise ValueError(f"Montant avec plus de deux décimales : {valeur!r}")
    return int(montant)


def oui_non(valeur: object) -> bool:
    texte = str(valeur).strip().casefold()
    if texte not in {"oui", "non"}:
        raise ValueError(f"Valeur attendue « Oui » ou « Non », lu : {valeur!r}")
    return texte == "oui"


def jour(valeur: object) -> date | None:
    if valeur is None or valeur == "":
        return None
    if isinstance(valeur, datetime):
        return valeur.date()
    if isinstance(valeur, date):
        return valeur
    return date.fromisoformat(str(valeur).strip())


def texte(valeur: object) -> str | None:
    return None if valeur is None or str(valeur).strip() == "" else str(valeur).strip()


def lignes(chemin: Path, onglet: str) -> list[dict]:
    classeur = load_workbook(chemin, read_only=True, data_only=True)
    try:
        valeurs = classeur[onglet].iter_rows(values_only=True)
        en_tetes = next(valeurs)
        return [dict(zip(en_tetes, ligne)) for ligne in valeurs if any(c is not None for c in ligne)]
    finally:
        classeur.close()


# --- Onglets --------------------------------------------------------------------------------

def lire_produits(chemin: Path, correspondances: dict) -> list[Produit]:
    categories = correspondances["categories"]
    produits = []
    for ligne in lignes(chemin, ONGLET_PRODUITS):
        categorie = texte(ligne["Categorie"])
        if categorie not in categories:
            raise ValueError(
                f"Catégorie « {categorie} » du produit {ligne['Ref_Produit']} absente de correspondances.toml"
            )
        performance = nombre(ligne["Coef_Uw_Thermique"])
        produits.append(Produit(
            ref=texte(ligne["Ref_Produit"]),
            categorie=categorie,
            fournisseur=texte(ligne["Fournisseur"]),
            designation=texte(ligne["Designation"]),
            dimensions=texte(ligne["Dimensions_Standard"]),
            prix_achat_ht_centimes=centimes(ligne["Prix_Achat_HT"]),
            prix_vente_ht_centimes=centimes(ligne["Prix_Vente_Base_HT"]),
            temps_pose_heures=nombre(ligne["Temps_Pose_Heures"]),
            performance=performance,
            type_performance=categories[categorie].get("type_performance") if performance is not None else None,
            source_catalogue=texte(ligne["Source_Catalogue"]),
        ))
    return produits


def fournisseurs(produits: list[Produit]) -> list[str]:
    return sorted({produit.fournisseur for produit in produits})


def verifier_seuil(code: str, ecrit: object, attendu: dict) -> None:
    """Le seuil de correspondances.toml doit être celui écrit dans l'Excel."""
    trouve = SEUIL_ECRIT.search(str(ecrit or ""))
    lu = (trouve.group(1), float(trouve.group(2).replace(",", "."))) if trouve else None
    if lu != (attendu["operateur"], attendu["seuil"]):
        raise ValueError(
            f"Règle {code} : l'Excel indique « {ecrit} », correspondances.toml indique "
            f"{attendu['operateur']} {attendu['seuil']}. Corriger l'un des deux."
        )


def lire_regles(chemin: Path, correspondances: dict) -> list[Regle]:
    config_regles = correspondances["regles"]
    regles = []
    for ligne in lignes(chemin, ONGLET_REGLES):
        code = texte(ligne["Code_Regle"])
        if code not in config_regles:
            raise ValueError(f"Règle {code} absente de correspondances.toml")
        config = config_regles[code]
        if config["type"] == "eligibilite_rge":
            verifier_seuil(code, ligne["Seuil_Technique_Uw"], config)
        regles.append(Regle(
            code=code,
            type=config["type"],
            categories=[nom for nom, cat in correspondances["categories"].items() if cat["regle"] == code],
            condition=texte(ligne["Condition_Declenchement"]),
            # Les majorations affichent un taux de TVA qui ne s'applique pas : il n'est pas chargé.
            taux_tva=None if config["type"] == "majoration" else nombre(ligne["Taux_TVA_Applicable"]),
            seuil=config.get("seuil"),
            operateur=config.get("operateur"),
            majoration_pose_pct=nombre(ligne["Majoration_Temps_Pose_Pct"]),
            mention_obligatoire=texte(ligne["Mention_Obligatoire_Devis"]),
            source_reglementaire=texte(ligne["Source_Reglementaire"]),
        ))
    return regles


def lire_accords(chemin: Path) -> list[Accord]:
    accords = []
    for ligne in lignes(chemin, ONGLET_ACCORDS):
        nom = texte(ligne["Fournisseur"])
        if any(accord.id == nom for accord in accords):
            raise ValueError(
                f"Fournisseur « {nom} » présent deux fois dans {ONGLET_ACCORDS} : "
                "un seul accord par fournisseur est attendu."
            )
        accords.append(Accord(
            id=nom,
            fournisseur=nom,
            actif_declare=oui_non(ligne["Accord_Actif"]),
            remise_pct=nombre(ligne["Remise_Negociee_Pct"]),
            date_fin=jour(ligne["Date_Fin_Accord"]),
            note=texte(ligne["Note"]),
        ))
    return accords
