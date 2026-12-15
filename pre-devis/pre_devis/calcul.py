from decimal import ROUND_HALF_UP, Decimal

from pydantic import BaseModel, Field

from .referentiel import Produit, Regle
from .tva import ContexteTva, expliquer_reference_manquante, proposer_tva


class Ligne(BaseModel):
    description: str = Field(min_length=1, max_length=250)
    quantite: int | None = Field(default=None, gt=0, le=999)
    reference: str | None = None
    categorie: str | None = None
    dimensions_demandees: str | None = None
    reference_confirmee: bool = True
    regle_tva: str | None = None
    contexte_tva: ContexteTva | None = None
    majorations: list[str] = Field(default_factory=list, max_length=3)


class PreDevis(BaseModel):
    lignes: list[Ligne] = Field(min_length=1, max_length=30)
    valider: bool = False


def centimes(montant: Decimal) -> Decimal:
    return montant.quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)


def calculer(
    demande: PreDevis, produits: dict[str, Produit], regles: dict[str, Regle]
) -> dict:
    lignes = []
    complet = True
    cumul_ht = Decimal("0.00")
    cumul_tva = Decimal("0.00")
    for ligne in demande.lignes:
        produit = produits.get(ligne.reference) if ligne.reference else None
        tva_manuelle = regles.get(ligne.regle_tva) if ligne.regle_tva else None
        if ligne.reference and produit is None:
            raise ValueError(f"Référence inconnue : {ligne.reference}.")
        if ligne.regle_tva and (tva_manuelle is None or tva_manuelle.majoration):
            raise ValueError(f"Règle de TVA inconnue : {ligne.regle_tva}.")
        if produit:
            suggestion = proposer_tva(produit, ligne.contexte_tva, regles)
        else:
            suggestion = expliquer_reference_manquante(ligne.categorie, ligne.dimensions_demandees, produits)
        tva = tva_manuelle or suggestion.regle

        majorations = []
        for code in dict.fromkeys(ligne.majorations):
            regle = regles.get(code)
            if regle is None or not regle.majoration:
                raise ValueError(f"Majoration de pose inconnue : {code}.")
            majorations.append(regle)

        resultat = {
            "description": ligne.description,
            "reference": ligne.reference,
            "reference_confirmee": bool(produit and ligne.reference_confirmee),
            "fourniture_ht": None,
            "pose_ht": None,
            "total_ht": None,
            "tva": None,
            "code_regle_tva": tva.code if tva else None,
            "taux_tva": str(tva.taux_tva) if tva else None,
            "mode_tva": "manuel" if tva_manuelle else "automatique" if tva else None,
            "motif_tva": "Règle choisie manuellement" if tva_manuelle else suggestion.motif,
            "action_tva": None if tva_manuelle else suggestion.action,
            "total_ttc": None,
            "source_tarif": produit.source if produit else None,
            "sources_regles": [
                {"code": regle.code, "source": regle.source, "mention": regle.mention}
                for regle in ([tva] if tva else []) + majorations
            ],
        }
        if produit is None or ligne.quantite is None:
            complet = False
            lignes.append(resultat)
            continue

        quantite = ligne.quantite
        coef_pose = 1 + sum(r.majoration for r in majorations) / Decimal(100)
        fourniture = centimes(quantite * produit.prix_vente_ht)
        pose = centimes(quantite * produit.heures_pose * produit.taux_pose_ht * coef_pose)
        ht = fourniture + pose
        cumul_ht += ht
        resultat.update(fourniture_ht=str(fourniture), pose_ht=str(pose), total_ht=str(ht))
        if tva is None:
            complet = False
        else:
            taxe = centimes(ht * tva.taux_tva / 100)
            cumul_tva += taxe
            resultat.update(tva=str(taxe), total_ttc=str(ht + taxe))
        lignes.append(resultat)

    peut_valider = complet and all(ligne["reference_confirmee"] for ligne in lignes)
    if demande.valider and not peut_valider:
        raise ValueError("Confirme la référence, les dimensions, la quantité et la TVA de chaque ligne.")

    return {
        "statut": "validé" if demande.valider else "brouillon",
        "lignes": lignes,
        "sous_total_ht_lignes_chiffrees": (
            str(cumul_ht) if any(ligne["total_ht"] is not None for ligne in lignes) else None
        ),
        "total_ttc": str(cumul_ht + cumul_tva) if complet else None,
        "peut_valider": peut_valider,
    }
