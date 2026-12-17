from dataclasses import dataclass
from decimal import Decimal, InvalidOperation
from pathlib import Path
from unicodedata import normalize

from openpyxl import load_workbook


@dataclass(frozen=True)
class Produit:
    reference: str
    categorie: str
    designation: str
    fournisseur: str
    dimensions: str
    prix_vente_ht: Decimal
    heures_pose: Decimal
    taux_pose_ht: Decimal
    source: str
    uw: Decimal | None = None
    sw: Decimal | None = None
    ud: Decimal | None = None
    delta_r: Decimal | None = None
    code_regle_tva: str | None = None


@dataclass(frozen=True)
class Regle:
    code: str
    condition: str
    taux_tva: Decimal
    majoration: Decimal
    mention: str
    source: str
    seuil: str = ""


def texte_normalise(texte: str) -> str:
    sans_accents = normalize("NFKD", texte.replace("’", "'")).encode("ascii", "ignore").decode()
    return " ".join(sans_accents.casefold().split())


def nombre(valeur: object) -> Decimal:
    texte = str(valeur).replace("€", "").replace(" h", "").replace("%", "")
    return Decimal("".join(texte.split()).replace(",", "."))


def mesure(valeur: object) -> Decimal | None:
    try:
        valeur = nombre(valeur)
    except InvalidOperation:
        return None
    return valeur if valeur.is_finite() and valeur >= 0 else None


def par_colonnes(feuille):
    lignes = feuille.values
    en_tetes = next(lignes)
    for cellules in lignes:
        yield dict(zip(en_tetes, cellules))


def charger(chemin: Path) -> tuple[dict[str, Produit], dict[str, Regle]]:
    classeur = load_workbook(chemin, read_only=True, data_only=True)
    try:
        produits = {}
        for ligne in par_colonnes(classeur["Grille_Tarifs_Fournisseurs"]):
            ref = ligne["Ref_Produit"]
            if ref:
                produits[ref] = Produit(
                    reference=ref,
                    categorie=ligne["Categorie"],
                    designation=ligne["Designation"],
                    fournisseur=ligne["Fournisseur"],
                    dimensions=ligne["Dimensions_Standard"],
                    prix_vente_ht=nombre(ligne["Prix_Vente_Base_HT"]),
                    heures_pose=nombre(ligne["Temps_Pose_Heures"]),
                    taux_pose_ht=nombre(ligne["Taux_Horaire_Pose_HT"]),
                    source=ligne["Source_Catalogue"],
                    uw=mesure(ligne.get("Coef_Uw_Thermique")),
                    sw=mesure(ligne.get("Sw")),
                    ud=mesure(ligne.get("Ud")),
                    delta_r=mesure(ligne.get("Delta_R")),
                    code_regle_tva=str(ligne.get("Code_Regle_TVA") or "").strip().upper() or None,
                )

        regles = {}
        for ligne in par_colonnes(classeur["Regles_RGE_2026"]):
            code = ligne["Code_Regle"]
            if code:
                regles[code] = Regle(
                    code=code,
                    condition=ligne["Condition_Declenchement"],
                    taux_tva=nombre(ligne["Taux_TVA_Applicable"]),
                    majoration=nombre(ligne["Majoration_Temps_Pose_Pct"]),
                    mention=ligne["Mention_Obligatoire_Devis"],
                    source=ligne["Source_Reglementaire"],
                    seuil=ligne["Seuil_Technique_Uw"] or "",
                )
        return produits, regles
    finally:
        classeur.close()
