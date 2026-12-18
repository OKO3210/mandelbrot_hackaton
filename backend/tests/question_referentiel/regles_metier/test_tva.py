"""Règle de TVA : fonction pure, testée sans base ni LLM, sur les données réelles de l'Excel."""

from collections import Counter

import pytest

from backend.question_referentiel.ingestion.referentiel_excel import lire_produits, lire_regles
from backend.question_referentiel.regles_metier.tva_et_accords import determiner_tva

AGENCEMENTS = ["AGENC-DRESSING-10", "AGENC-BIBLIO-12"]


@pytest.fixture(scope="module")
def produits(referentiel, correspondances):
    return {produit.ref: produit for produit in lire_produits(referentiel, correspondances)}


@pytest.fixture(scope="module")
def regles(referentiel, correspondances):
    return lire_regles(referentiel, correspondances)


@pytest.fixture
def tva(regles, correspondances):
    """determiner_tva avec les règles et la configuration réelles."""
    def appeler(produit, logement_plus_de_2_ans, usage, regles_utilisees=None):
        return determiner_tva(produit, regles_utilisees or regles, logement_plus_de_2_ans, usage, correspondances)
    return appeler


# --- Habitation de plus de 2 ans : répartition attendue ------------------------------------

def test_habitation_plus_de_2_ans_repartition_11_1_2(produits, tva):
    taux = Counter(tva(produit, True, "habitation").taux_tva for produit in produits.values())
    assert taux == {5.5: 11, 10.0: 1, 20.0: 2}


@pytest.mark.parametrize("ref, code", [
    ("KL-FEN-ALU-01", "RGE-FEN-01"),
    ("PVC-FEN-CONF-04", "RGE-FEN-01"),
    ("BOIS-FEN-MELEZE-13", "RGE-FEN-01"),
    ("KL-BAIE-GALAND-14", "RGE-BAIE-02"),
    ("KL-PORTE-ALU-03", "RGE-PORTE-03"),
    ("BOIS-PORTE-MASSIF-07", "RGE-PORTE-03"),
    ("VR-ELEC-SOMFY-09", "RGE-VOLET-04"),
])
def test_seuil_respecte_5_5_avec_le_code_de_la_regle_rge(produits, tva, ref, code):
    decision = tva(produits[ref], True, "habitation")
    assert (decision.statut, decision.taux_tva, decision.regle) == ("repondu", 5.5, code)


@pytest.mark.parametrize("ref, code", [("KL-FEN-ALU-01", "RGE-FEN-01"), ("KL-BAIE-ALU-02", "RGE-BAIE-02")])
def test_exactement_au_seuil_reste_a_5_5(produits, tva, ref, code):
    decision = tva(produits[ref], True, "habitation")
    assert (decision.taux_tva, decision.regle) == (5.5, code)


def test_volet_a_0_22_n_est_pas_strictement_superieur_donc_10(produits, tva):
    decision = tva(produits["VR-SOLAIRE-BUB-08"], True, "habitation")
    assert (decision.statut, decision.taux_tva, decision.regle) == ("repondu", 10.0, "TVA-RENO-STD-05")


@pytest.mark.parametrize("ref", AGENCEMENTS)
def test_agencement_20_quel_que_soit_le_logement(produits, tva, ref):
    for logement in (True, False, None):
        for usage in ("habitation", "professionnel", None):
            decision = tva(produits[ref], logement, usage)
            assert (decision.statut, decision.taux_tva, decision.regle) == ("repondu", 20.0, "TVA-NEUF-AGENC-06")


# --- Local professionnel, logement récent ---------------------------------------------------

@pytest.mark.parametrize("logement", [True, False, None])
def test_local_professionnel_20_meme_si_l_age_est_inconnu(produits, tva, logement):
    decision = tva(produits["KL-FEN-ALU-01"], logement, "professionnel")
    assert (decision.statut, decision.taux_tva, decision.regle) == ("repondu", 20.0, "TVA-NEUF-AGENC-06")


@pytest.mark.parametrize("usage", ["habitation", None])
def test_logement_de_2_ans_ou_moins_20(produits, tva, usage):
    decision = tva(produits["KL-FEN-ALU-01"], False, usage)
    assert (decision.statut, decision.taux_tva, decision.regle) == ("repondu", 20.0, "TVA-NEUF-AGENC-06")


# --- Information manquante : pas de taux ----------------------------------------------------

def test_age_inconnu_precision_requise_sans_taux(produits, tva):
    decision = tva(produits["KL-FEN-ALU-01"], None, "habitation")
    assert decision.statut == "precision_requise"
    assert decision.taux_tva is None and decision.regle is None
    assert decision.precisions == ["logement_plus_de_2_ans"]


def test_usage_inconnu_precision_requise_sans_taux(produits, tva):
    decision = tva(produits["KL-FEN-ALU-01"], True, None)
    assert (decision.statut, decision.taux_tva, decision.precisions) == ("precision_requise", None, ["usage"])


def test_age_et_usage_inconnus_demande_les_deux(produits, tva):
    decision = tva(produits["VR-SOLAIRE-BUB-08"], None, None)
    assert decision.statut == "precision_requise"
    assert decision.precisions == ["logement_plus_de_2_ans", "usage"]


# --- Performance absente du référentiel : donnée manquante, pas une question à Bruno -------

@pytest.fixture
def sans_mesure(produits):
    return produits["KL-FEN-ALU-01"].model_copy(update={"performance": None, "type_performance": None})


def test_performance_absente_donnee_manquante_sans_taux(sans_mesure, tva):
    decision = tva(sans_mesure, True, "habitation")
    assert (decision.statut, decision.taux_tva, decision.regle) == ("donnee_manquante", None, None)
    assert decision.precisions == []
    assert "manque dans le référentiel" in decision.motif


@pytest.mark.parametrize("logement, usage", [(True, "professionnel"), (None, "professionnel"), (False, "habitation")])
def test_performance_absente_mais_20_reste_determine(sans_mesure, tva, logement, usage):
    decision = tva(sans_mesure, logement, usage)
    assert (decision.statut, decision.taux_tva, decision.regle) == ("repondu", 20.0, "TVA-NEUF-AGENC-06")


# --- Réserves : celles de la règle appliquée, sans bloquer -----------------------------------

def test_reserves_de_la_regle_fenetres(produits, tva):
    decision = tva(produits["KL-FEN-ALU-01"], True, "habitation")
    assert decision.statut == "repondu"
    assert len(decision.reserves) == 2
    assert any("Sw" in reserve for reserve in decision.reserves)
    assert any("remplacement" in reserve for reserve in decision.reserves)


@pytest.mark.parametrize("ref", ["KL-BAIE-ALU-02", "KL-BAIE-GALAND-14"])
def test_reserve_de_la_regle_baies(produits, tva, ref):
    decision = tva(produits[ref], True, "habitation")
    assert (decision.statut, decision.regle) == ("repondu", "RGE-BAIE-02")
    assert len(decision.reserves) == 1 and "remplacement" in decision.reserves[0]


def test_reserve_de_la_regle_portes(produits, tva):
    decision = tva(produits["KL-PORTE-ALU-03"], True, "habitation")
    assert len(decision.reserves) == 1 and "extérieur" in decision.reserves[0]


@pytest.mark.parametrize("ref", ["VR-ELEC-SOMFY-09", "VR-SOLAIRE-BUB-08", "AGENC-DRESSING-10"])
def test_pas_de_reserve_quand_la_regle_appliquee_n_en_a_pas(produits, tva, ref):
    assert tva(produits[ref], True, "habitation").reserves == []


def test_fenetre_a_10_ne_porte_pas_les_reserves_rge(produits, regles, tva):
    seuil_bas = [r.model_copy(update={"seuil": 1.0}) if r.code == "RGE-FEN-01" else r for r in regles]
    decision = tva(produits["KL-FEN-ALU-01"], True, "habitation", seuil_bas)
    assert (decision.taux_tva, decision.regle, decision.reserves) == (10.0, "TVA-RENO-STD-05", [])


# --- Les majorations ne servent jamais à la TVA ---------------------------------------------

def test_aucune_decision_ne_cite_une_majoration(produits, tva):
    for produit in produits.values():
        for logement in (True, False, None):
            for usage in ("habitation", "professionnel", None):
                assert not (tva(produit, logement, usage).regle or "").startswith("MAJ-")


# --- Aucun taux ni seuil dans le code : ils viennent des paramètres -------------------------

def test_le_taux_vient_de_la_regle_passee_en_parametre(produits, regles, tva):
    autre_taux = [r.model_copy(update={"taux_tva": 7.0}) if r.code == "RGE-FEN-01" else r for r in regles]
    assert tva(produits["KL-FEN-ALU-01"], True, "habitation", autre_taux).taux_tva == 7.0


def test_le_seuil_vient_de_la_regle_passee_en_parametre(produits, regles, tva):
    autre_seuil = [r.model_copy(update={"seuil": 0.20}) if r.code == "RGE-VOLET-04" else r for r in regles]
    assert tva(produits["VR-SOLAIRE-BUB-08"], True, "habitation", autre_seuil).taux_tva == 5.5
