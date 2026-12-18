import re
from dataclasses import dataclass
from datetime import date
from decimal import Decimal
from operator import ge, gt, le, lt
from typing import Literal

from pydantic import BaseModel

from .referentiel import Produit, Regle, nombre, texte_normalise


UsageLocal = Literal["logement", "professionnel"]
NatureTravaux = Literal["remplacement", "renovation", "autre"]

TVA_NORMALE = "TVA-NEUF-AGENC-06"
TVA_RENOVATION = "TVA-RENO-STD-05"
REGLES_RGE_GEREES = {"RGE-FEN-01", "RGE-BAIE-02", "RGE-PORTE-03", "RGE-VOLET-04"}
REGLES_PAR_CATEGORIE = {
    "fenetres alu": "RGE-FEN-01",
    "fenetres pvc": "RGE-FEN-01",
    "fenetres bois": "RGE-FEN-01",
    "baies vitrees": "RGE-BAIE-02",
    "portes d'entree": "RGE-PORTE-03",
    "volets roulants": "RGE-VOLET-04",
    "volets battants": "RGE-VOLET-04",
    "agencement sur mesure": TVA_NORMALE,
}
COMPARER = {"<=": le, ">=": ge, "<": lt, ">": gt}
SEUIL = r"(<=|>=|<|>)\s*(\d+(?:[.,]\d+)?)"
LIBELLES_MESURES = {
    "Uw": ("coefficient thermique Uw", "Coef_Uw_Thermique"),
    "Sw": ("facteur solaire Sw", "Sw"),
    "Ud": ("coefficient thermique Ud", "Ud"),
    "ΔR": ("résistance thermique additionnelle ΔR", "Delta_R"),
}


class ContexteTva(BaseModel):
    usage_local: UsageLocal | None = None
    nature_travaux: NatureTravaux | None = None
    annee_achevement: int | None = None
    date_achevement: date | None = None
    porte_exterieure: bool | None = None


@dataclass(frozen=True)
class SuggestionTva:
    regle: Regle | None
    motif: str
    action: str | None = None


@dataclass(frozen=True)
class Critere:
    satisfait: bool | None
    motif: str
    action: str | None = None


def code_regle_produit(produit: Produit) -> str | None:
    return produit.code_regle_tva or REGLES_PAR_CATEGORIE.get(texte_normalise(produit.categorie))


def age_relatif(contexte: ContexteTva, au: date) -> int | None:
    """Renvoie -1, 0 ou 1 pour un âge respectivement inférieur, égal ou supérieur à deux ans."""
    if contexte.date_achevement:
        if contexte.date_achevement > au:
            return None
        achevement = contexte.date_achevement
        comparaison = (achevement.year + 2, achevement.month, achevement.day)
        maintenant = (au.year, au.month, au.day)
        return (maintenant > comparaison) - (maintenant < comparaison)

    annee = contexte.annee_achevement
    if annee is None or annee < 1000 or annee > au.year:
        return None
    ecart = au.year - annee
    return None if ecart == 2 else (-1 if ecart < 2 else 1)


def verifier_mesure(nom: str, valeur: Decimal | None, texte: str) -> Critere:
    if valeur is None or (nom == "Sw" and not 0 <= valeur <= 1):
        libelle, colonne = LIBELLES_MESURES[nom]
        return Critere(
            None,
            f"Fiche produit à compléter · {libelle}",
            f"Relève la valeur sur la fiche fabricant et renseigne la colonne « {colonne} » du catalogue.",
        )
    seuil = re.search(SEUIL, texte.replace("≤", "<=").replace("≥", ">="))
    if seuil is None:
        return Critere(
            None,
            f"Seuil {nom} à vérifier dans le référentiel",
            "Vérifie le seuil indiqué sur la ligne de la règle dans l’Excel.",
        )
    operateur, limite = seuil.groups()
    conforme = COMPARER[operateur](valeur, nombre(limite))
    return Critere(conforme, f"{nom} {valeur} hors seuil ({operateur} {limite})")


def conditions_rge(
    produit: Produit, regle: Regle, contexte: ContexteTva
) -> list[Critere]:
    nature = contexte.nature_travaux
    remplacement = Critere(
        None if nature is None else nature == "remplacement",
        "Remplacement à vérifier" if nature is None else "L’ouvrage ne remplace pas un élément existant",
        "Indique la nature des travaux dans les critères de TVA de l’ouvrage.",
    )
    if regle.code == "RGE-FEN-01":
        condition = regle.condition.replace("≤", "<=").replace("≥", ">=")
        sw = re.search(rf"\bSw\b\s*{SEUIL}", condition, re.IGNORECASE)
        return [
            remplacement,
            verifier_mesure("Uw", produit.uw, regle.seuil),
            verifier_mesure("Sw", produit.sw, sw.group() if sw else ""),
        ]
    if regle.code == "RGE-BAIE-02":
        mots = set(re.findall(r"[a-z]+", texte_normalise(produit.designation)))
        coulissante = bool(mots & {"coulissante", "coulissant", "galandage"})
        materiau = bool(mots & {"alu", "aluminium", "pvc"})
        type_baie = True if coulissante and materiau else None
        return [
            remplacement,
            Critere(
                type_baie,
                "Type de baie à vérifier",
                "Vérifie que la référence correspond à une baie coulissante en aluminium ou PVC.",
            ),
            verifier_mesure("Uw", produit.uw, regle.seuil),
        ]
    if regle.code == "RGE-PORTE-03":
        return [
            Critere(
                contexte.porte_exterieure,
                "Destination de la porte à vérifier" if contexte.porte_exterieure is None
                else "La porte ne donne pas sur l’extérieur",
                "Indique dans les critères de TVA si la porte donne sur l’extérieur.",
            ),
            verifier_mesure("Ud", produit.ud, regle.seuil),
        ]
    return [verifier_mesure("ΔR", produit.delta_r, regle.seuil)]


def expliquer_reference_manquante(
    categorie: str | None, dimensions: str | None, produits: dict[str, Produit]
) -> SuggestionTva:
    motif = ["Référence produit manquante."]
    if dimensions:
        motif.append(f"La note indique « {dimensions} ».")
    if not categorie:
        return SuggestionTva(
            None, " ".join(motif), "Identifie la catégorie, vérifie les dimensions et choisis une référence."
        )

    cle = texte_normalise(categorie)
    formats = list(dict.fromkeys(
        produit.dimensions for produit in produits.values()
        if produit.dimensions and texte_normalise(produit.categorie) == cle
    ))
    if formats:
        liste = ", ".join(formats[:3])
        motif.append(f"Le catalogue propose {liste}{'…' if len(formats) > 3 else '.'}")
    else:
        motif.append(f"Aucun format standard renseigné pour « {categorie} ».")
    return SuggestionTva(
        None,
        " ".join(motif),
        "Vérifie les dimensions du chantier puis choisis la référence correspondante. "
        "Si elle manque, ajoute sa fiche technique au catalogue.",
    )


def proposer_tva(
    produit: Produit | None,
    contexte: ContexteTva | None,
    regles: dict[str, Regle],
    *,
    au: date | None = None,
) -> SuggestionTva:
    if produit is None:
        return SuggestionTva(None, "Référence produit à confirmer")
    contexte = contexte or ContexteTva()
    code = code_regle_produit(produit)
    if code == TVA_NORMALE:
        return appliquer(regles, TVA_NORMALE, "Mobilier du catalogue")
    if contexte.usage_local == "professionnel":
        return appliquer(regles, TVA_NORMALE, "Local professionnel")
    if contexte.usage_local is None:
        return SuggestionTva(
            None, "Usage du local à confirmer", "Sélectionne Logement ou Local professionnel dans les critères de TVA."
        )

    age = age_relatif(contexte, au or date.today())
    if age is None or age == 0:
        return SuggestionTva(
            None, "Ancienneté du logement à préciser", "Renseigne l’année d’achèvement ou la date exacte si elle est connue."
        )
    if age < 0:
        return appliquer(regles, TVA_NORMALE, "Logement de moins de deux ans")
    if code is None:
        return SuggestionTva(
            None,
            f"Aucune règle associée à la catégorie {produit.categorie}",
            "Associe cette catégorie à une règle existante avec la colonne « Code_Regle_TVA » du produit.",
        )
    if code == TVA_RENOVATION:
        if contexte.nature_travaux in {"remplacement", "renovation"}:
            return appliquer(regles, code, "Rénovation d’un logement de plus de deux ans, hors RGE selon le catalogue")
        return SuggestionTva(
            None, "Destination des travaux à préciser", "Indique la nature des travaux dans les critères de TVA."
        )
    if code not in REGLES_RGE_GEREES:
        return SuggestionTva(
            None,
            f"Règle {code} non automatisée",
            "Vérifie le code dans « Code_Regle_TVA » ou fais ajouter les critères de cette règle au moteur.",
        )
    regle = regles.get(code)
    if regle is None:
        return appliquer(regles, code, "")

    conditions = conditions_rge(produit, regle, contexte)
    echec = next((critere.motif for critere in conditions if critere.satisfait is False), None)
    if echec:
        if contexte.nature_travaux in {"remplacement", "renovation"}:
            return appliquer(regles, TVA_RENOVATION, f"Critère {code} non rempli : {echec}")
        return SuggestionTva(
            None, f"Nature des travaux à confirmer · {echec}", "Précise la nature des travaux dans les critères de TVA."
        )
    manquants = [critere for critere in conditions if critere.satisfait is None]
    if manquants:
        motifs = " · ".join(critere.motif for critere in manquants)
        actions = " ".join(dict.fromkeys(critere.action for critere in manquants if critere.action))
        return SuggestionTva(None, motifs, actions or None)
    return SuggestionTva(regle, "Critères du référentiel remplis")


def appliquer(regles: dict[str, Regle], code: str, motif: str) -> SuggestionTva:
    regle = regles.get(code)
    if regle:
        return SuggestionTva(regle, motif)
    return SuggestionTva(None, f"Règle {code} absente du référentiel", "Vérifie l’onglet Regles_RGE_2026 du catalogue.")
