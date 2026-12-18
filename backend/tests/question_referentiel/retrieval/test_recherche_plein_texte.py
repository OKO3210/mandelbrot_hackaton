"""Recherche de produit : des mots de Bruno aux références."""

import pytest

from backend.question_referentiel.graphe.chargement import charger
from backend.question_referentiel.graphe.acces_neo4j import Graphe
from backend.question_referentiel.retrieval.recherche_plein_texte import RechercheMotsCles, termes


# --- Découpage de la saisie (sans base) -----------------------------------------------------

def test_termes_sans_operateur_lucene():
    assert termes('Baie" OR *:* AND (alu') == ["baie", "or", "and", "alu"]


def test_termes_apostrophe_typographique():
    assert termes("porte d’entrée") == ["porte", "d'entrée"]


# --- Recherche plein texte réelle -----------------------------------------------------------

@pytest.fixture(scope="module")
def recherche(referentiel, correspondances):
    with Graphe.depuis_env() as graphe:
        charger(graphe, referentiel, correspondances)
        yield RechercheMotsCles(graphe)


@pytest.mark.neo4j
@pytest.mark.parametrize("texte, attendu", [
    ("baie alu", {"KL-BAIE-ALU-02", "KL-BAIE-GALAND-14"}),
    ("baie", {"KL-BAIE-ALU-02", "KL-BAIE-GALAND-14"}),          # pas le volet « bloc-baie »
    ("fenêtre", {"KL-FEN-ALU-01", "PVC-FEN-CONF-04", "PVC-PORTE-FEN-05", "BOIS-FEN-CHENE-06",
                 "BOIS-FEN-MELEZE-13", "PVC-OSCILLO-015"}),
    ("KL-FEN-ALU-01", {"KL-FEN-ALU-01"}),
    ("volet roulant solaire", {"VR-SOLAIRE-BUB-08"}),
    ("volet roulant", {"VR-SOLAIRE-BUB-08", "VR-ELEC-SOMFY-09"}),
    ("dressing", {"AGENC-DRESSING-10"}),
    ("agencement", {"AGENC-DRESSING-10", "AGENC-BIBLIO-12"}),
    ("fenêtre PVC", {"PVC-FEN-CONF-04", "PVC-PORTE-FEN-05", "PVC-OSCILLO-015"}),
    ("fenetre pvc", {"PVC-FEN-CONF-04", "PVC-PORTE-FEN-05", "PVC-OSCILLO-015"}),
    ("porte d'entrée en chêne", {"BOIS-PORTE-MASSIF-07"}),
    ("fenêtre mélèze", {"BOIS-FEN-MELEZE-13"}),
    ("volet Somfy", {"VR-ELEC-SOMFY-09"}),
])
def test_retrouve_les_produits(recherche, texte, attendu):
    assert set(recherche.chercher(texte)) == attendu


@pytest.mark.neo4j
@pytest.mark.parametrize("texte", ["parquet flottant", "", "   ", "la"])
def test_rien_ne_correspond(recherche, texte):
    assert recherche.chercher(texte) == []


@pytest.mark.neo4j
def test_caracteres_speciaux_sans_erreur(recherche):
    assert recherche.chercher('baie" OR *:* AND (alu') == recherche.chercher("baie OR alu")
