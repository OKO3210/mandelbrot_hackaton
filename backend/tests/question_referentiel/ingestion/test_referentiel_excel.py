"""Lecture de l'Excel : conversions et contrôles, sans base de données."""

import copy
from datetime import date

import pytest
from openpyxl import Workbook

from backend.question_referentiel.ingestion.referentiel_excel import fournisseurs, lire_accords, lire_produits, lire_regles


def par_cle(elements, cle):
    return {getattr(element, cle): element for element in elements}


# --- Produits -------------------------------------------------------------------------------

def test_14_produits(referentiel, correspondances):
    assert len(lire_produits(referentiel, correspondances)) == 14


def test_montants_en_centimes_entiers(referentiel, correspondances):
    produit = par_cle(lire_produits(referentiel, correspondances), "ref")["KL-BAIE-ALU-02"]
    assert produit.prix_achat_ht_centimes == 98_000
    assert produit.prix_vente_ht_centimes == 147_000   # « 1 470,00 € » avec séparateur de milliers
    assert produit.temps_pose_heures == 4.5


def test_type_de_performance_selon_la_categorie(referentiel, correspondances):
    produits = par_cle(lire_produits(referentiel, correspondances), "ref")
    assert (produits["KL-FEN-ALU-01"].type_performance, produits["KL-FEN-ALU-01"].performance) == ("Uw", 1.30)
    assert (produits["KL-PORTE-ALU-03"].type_performance, produits["KL-PORTE-ALU-03"].performance) == ("Ud", 1.10)
    assert (produits["VR-SOLAIRE-BUB-08"].type_performance, produits["VR-SOLAIRE-BUB-08"].performance) == ("DeltaR", 0.22)


def test_agencement_sans_performance_donc_proprietes_absentes(referentiel, correspondances):
    produit = par_cle(lire_produits(referentiel, correspondances), "ref")["AGENC-DRESSING-10"]
    proprietes = produit.proprietes()
    assert "performance" not in proprietes
    assert "typePerformance" not in proprietes
    assert proprietes["prixVenteHtCentimes"] == 206_250


def test_proprietes_en_camel_case_sans_relations(referentiel, correspondances):
    proprietes = par_cle(lire_produits(referentiel, correspondances), "ref")["KL-FEN-ALU-01"].proprietes()
    assert set(proprietes) == {
        "ref", "designation", "dimensions", "prixAchatHtCentimes", "prixVenteHtCentimes",
        "tempsPoseHeures", "performance", "typePerformance", "sourceCatalogue",
    }


def test_6_fournisseurs(referentiel, correspondances):
    assert len(fournisseurs(lire_produits(referentiel, correspondances))) == 6


def test_categorie_absente_de_la_configuration_arrete_la_lecture(referentiel, correspondances):
    incomplete = copy.deepcopy(correspondances)
    del incomplete["categories"]["Volets Roulants"]
    with pytest.raises(ValueError, match="Volets Roulants"):
        lire_produits(referentiel, incomplete)


# --- Règles ---------------------------------------------------------------------------------

def test_9_regles(referentiel, correspondances):
    assert len(lire_regles(referentiel, correspondances)) == 9


def test_seuils_et_operateurs_viennent_de_la_configuration(referentiel, correspondances):
    regles = par_cle(lire_regles(referentiel, correspondances), "code")
    assert (regles["RGE-FEN-01"].seuil, regles["RGE-FEN-01"].operateur) == (1.30, "<=")
    assert (regles["RGE-VOLET-04"].seuil, regles["RGE-VOLET-04"].operateur) == (0.22, ">")
    assert regles["RGE-FEN-01"].taux_tva == 5.5
    assert regles["TVA-RENO-STD-05"].taux_tva == 10.0


def test_categories_rattachees_aux_regles(referentiel, correspondances):
    regles = par_cle(lire_regles(referentiel, correspondances), "code")
    assert set(regles["RGE-FEN-01"].categories) == {"Fenêtres Alu", "Fenêtres PVC", "Fenêtres Bois"}
    assert regles["TVA-NEUF-AGENC-06"].categories == ["Agencement sur mesure"]
    assert regles["TVA-RENO-STD-05"].categories == []


def test_majorations_sans_taux_de_tva(referentiel, correspondances):
    majorations = [regle for regle in lire_regles(referentiel, correspondances) if regle.type == "majoration"]
    assert len(majorations) == 3
    for regle in majorations:
        assert regle.categories == []
        assert "tauxTva" not in regle.proprietes()
    assert par_cle(majorations, "code")["MAJ-CHNT-DEPOSE-07"].majoration_pose_pct == 25.0


def test_seuil_de_configuration_different_de_l_excel_arrete_la_lecture(referentiel, correspondances):
    fausse = copy.deepcopy(correspondances)
    fausse["regles"]["RGE-FEN-01"]["seuil"] = 1.50
    with pytest.raises(ValueError, match="RGE-FEN-01"):
        lire_regles(referentiel, fausse)


# --- Accords --------------------------------------------------------------------------------

def test_5_accords(referentiel):
    accords = par_cle(lire_accords(referentiel), "id")
    assert len(accords) == 5
    assert accords["K-Line"].actif_declare is True
    assert accords["K-Line"].remise_pct == 8.0
    assert accords["K-Line"].date_fin == date(2026, 12, 31)
    assert accords["Millet Portes & Fenêtres"].actif_declare is False


def test_fournisseur_en_double_dans_les_accords_arrete_la_lecture(tmp_path):
    classeur = Workbook()
    feuille = classeur.active
    feuille.title = "Accords_Fournisseurs"
    feuille.append(["Fournisseur", "Accord_Actif", "Remise_Negociee_Pct", "Date_Fin_Accord", "Note"])
    feuille.append(["K-Line", "Oui", "8", "2026-12-31", "démo"])
    feuille.append(["K-Line", "Non", "5", "2026-06-30", "démo"])
    chemin = tmp_path / "doublon.xlsx"
    classeur.save(chemin)

    with pytest.raises(ValueError, match="K-Line"):
        lire_accords(chemin)
