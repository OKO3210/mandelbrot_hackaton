"""Plusieurs produits possibles : on demande lequel, sauf si la décision est la même pour tous."""

import pytest

from backend.question_referentiel.ingestion.referentiel_excel import lire_produits, lire_regles
from backend.question_referentiel.regles_metier.tva_et_accords import tva_pour_candidats


@pytest.fixture(scope="module")
def produits(referentiel, correspondances):
    return {produit.ref: produit for produit in lire_produits(referentiel, correspondances)}


@pytest.fixture
def tva(produits, referentiel, correspondances):
    regles = lire_regles(referentiel, correspondances)

    def appeler(refs, logement=True, usage="habitation"):
        return tva_pour_candidats([produits[ref] for ref in refs], regles, logement, usage, correspondances)
    return appeler


def test_deux_baies_meme_decision_donc_reponse(tva):
    decision = tva(["KL-BAIE-ALU-02", "KL-BAIE-GALAND-14"])
    assert (decision.statut, decision.taux_tva, decision.regle) == ("repondu", 5.5, "RGE-BAIE-02")
    assert decision.produits == ["KL-BAIE-ALU-02", "KL-BAIE-GALAND-14"]
    assert len(decision.reserves) == 1


def test_trois_fenetres_pvc_meme_decision(tva):
    decision = tva(["PVC-FEN-CONF-04", "PVC-PORTE-FEN-05", "PVC-OSCILLO-015"])
    assert (decision.statut, decision.taux_tva, decision.regle) == ("repondu", 5.5, "RGE-FEN-01")


def test_deux_volets_decisions_differentes_donc_on_demande_lequel(tva):
    decision = tva(["VR-SOLAIRE-BUB-08", "VR-ELEC-SOMFY-09"])
    assert (decision.statut, decision.taux_tva, decision.regle) == ("precision_requise", None, None)
    assert decision.precisions == ["produit"]
    assert decision.produits == ["VR-SOLAIRE-BUB-08", "VR-ELEC-SOMFY-09"]


def test_meme_question_manquante_pour_tous_on_demande_l_age(tva):
    decision = tva(["VR-SOLAIRE-BUB-08", "VR-ELEC-SOMFY-09"], logement=None)
    assert (decision.statut, decision.precisions) == ("precision_requise", ["logement_plus_de_2_ans"])


def test_local_professionnel_les_volets_ont_la_meme_reponse(tva):
    decision = tva(["VR-SOLAIRE-BUB-08", "VR-ELEC-SOMFY-09"], usage="professionnel")
    assert (decision.statut, decision.taux_tva) == ("repondu", 20.0)


def test_un_seul_candidat(tva):
    decision = tva(["VR-SOLAIRE-BUB-08"])
    assert (decision.statut, decision.taux_tva, decision.produits) == ("repondu", 10.0, ["VR-SOLAIRE-BUB-08"])


def test_aucun_candidat_non_trouve(tva):
    decision = tva([])
    assert (decision.statut, decision.taux_tva, decision.produits) == ("non_trouve", None, [])
