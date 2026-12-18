"""Chargement des notes de chantier dans Neo4j : relance sans doublon, nœuds existants inchangés.

Ces tests écrivent dans la base AuraDB configurée dans .env (le contenu validé de notes_chantier.json).
"""

import pytest

from backend.question_referentiel.graphe.chargement import charger
from backend.question_referentiel.graphe.acces_neo4j import Graphe
from backend.question_referentiel.ner.extraction_entites import NOTES_EXTRAITES, lire_chantiers

pytestmark = pytest.mark.neo4j


@pytest.fixture(scope="module")
def graphe(referentiel, correspondances):
    with Graphe.depuis_env() as graphe:
        charger(graphe, referentiel, correspondances)       # les produits doivent exister avant les liens
        graphe.charger_chantiers(lire_chantiers(NOTES_EXTRAITES))
        yield graphe


def attendu(chantiers):
    ouvrages = [o for c in chantiers for o in c.ouvrages]
    return {
        "Chantier": len(chantiers),
        "Client": len({c.client for c in chantiers if c.client}),
        "OuvrageReleve": len(ouvrages),
        "POUR_CLIENT": sum(1 for c in chantiers if c.client),
        "CONTIENT": len(ouvrages),
        "CORRESPOND_A": sum(len(o.produits) for o in ouvrages),
    }


def test_effectifs_et_relance_sans_doublon(graphe):
    chantiers = lire_chantiers(NOTES_EXTRAITES)
    graphe.charger_chantiers(chantiers)
    assert graphe.compter_notes() == attendu(chantiers)


def test_noeud_existant_inchange(graphe):
    [premier, *autres] = lire_chantiers(NOTES_EXTRAITES)
    graphe.charger_chantiers([premier.model_copy(update={"annee": 1900}), *autres])
    relu = next(c for c in graphe.chantiers() if c.note == premier.note)
    assert relu.annee == premier.annee


def test_relecture_identique_au_fichier(graphe):
    def trier(chantiers):
        return sorted((c.model_copy(update={"ouvrages": sorted(c.ouvrages, key=lambda o: o.passage)})
                       for c in chantiers), key=lambda c: c.note)

    assert trier(graphe.chantiers()) == trier(lire_chantiers(NOTES_EXTRAITES))


def test_plusieurs_candidats_a_valider(graphe):
    lignes = graphe.lire("MATCH (:OuvrageReleve)-[l:CORRESPOND_A]->(p:Produit {ref: 'KL-BAIE-GALAND-14'}) "
                         "RETURN l.confiance AS confiance")
    assert [ligne["confiance"] for ligne in lignes] == ["a_valider"]
