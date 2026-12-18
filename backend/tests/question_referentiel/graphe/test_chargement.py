"""Chargement dans Neo4j : effectifs attendus et relance sans doublon.

Ces tests écrivent dans la base AuraDB configurée dans .env (les mêmes données que le chargement normal).
"""

import pytest

from backend.question_referentiel.graphe.chargement import charger
from backend.question_referentiel.graphe.acces_neo4j import Graphe

pytestmark = pytest.mark.neo4j

ATTENDU = {
    "Produit": 14,
    "Regle": 9,
    "Accord": 5,
    "Fournisseur": 6,
    "Categorie": 7,
    "APPARTIENT_A": 14,
    "FOURNI_PAR": 14,
    "S_APPLIQUE_A": 7,
    "A_NEGOCIE": 5,
}


@pytest.fixture(scope="module")
def graphe():
    with Graphe.depuis_env() as graphe:
        yield graphe


def test_chargement_effectifs(graphe, referentiel, correspondances):
    charger(graphe, referentiel, correspondances)
    assert graphe.compter() == ATTENDU


def test_second_chargement_ne_change_rien(graphe, referentiel, correspondances):
    charger(graphe, referentiel, correspondances)
    avant = graphe.compter()
    charger(graphe, referentiel, correspondances)
    assert graphe.compter() == avant == ATTENDU


def test_majorations_stockees_sans_taux_de_tva(graphe, referentiel, correspondances):
    charger(graphe, referentiel, correspondances)
    majorations = [regle for regle in graphe.regles() if regle.type == "majoration"]
    assert len(majorations) == 3
    assert all(regle.taux_tva is None for regle in majorations)


def test_relecture_des_regles_avec_categories(graphe, referentiel, correspondances):
    charger(graphe, referentiel, correspondances)
    regles = {regle.code: regle for regle in graphe.regles()}
    assert set(regles["RGE-FEN-01"].categories) == {"Fenêtres Alu", "Fenêtres PVC", "Fenêtres Bois"}
    assert (regles["RGE-VOLET-04"].seuil, regles["RGE-VOLET-04"].operateur) == (0.22, ">")


def test_referentiel_relu_identique_a_l_excel(graphe, referentiel, correspondances):
    from backend.question_referentiel.ingestion.referentiel_excel import lire_accords, lire_produits, lire_regles

    charger(graphe, referentiel, correspondances)
    relu = graphe.referentiel()
    assert sorted(relu.produits, key=lambda p: p.ref) == sorted(lire_produits(referentiel, correspondances), key=lambda p: p.ref)
    assert sorted(relu.accords, key=lambda a: a.id) == sorted(lire_accords(referentiel), key=lambda a: a.id)
    regles_excel = {r.code: r.model_copy(update={"categories": sorted(r.categories)}) for r in lire_regles(referentiel, correspondances)}
    assert {r.code: r.model_copy(update={"categories": sorted(r.categories)}) for r in relu.regles} == regles_excel


def test_verifier_interroge_la_base(graphe):
    graphe.verifier()
