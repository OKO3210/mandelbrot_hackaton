"""Chargement de l'activité (devis, poses) dans Neo4j : effectifs, relance sans doublon, relecture fidèle.

Ces tests écrivent dans la base AuraDB configurée dans .env les mêmes données que le chargement normal
(la base SQLite locale des imports). Sans cette base, ils sont ignorés.
"""

import sqlite3
from contextlib import closing

import pytest

from backend.config import BASE
from backend.question_referentiel.graphe.acces_neo4j import Graphe
from backend.question_referentiel.graphe.chargement_activite import charger_activite
from backend.question_referentiel.ingestion.activite_sqlite import lire_activite

pytestmark = [pytest.mark.neo4j, pytest.mark.skipif(not BASE.is_file(), reason="base SQLite absente")]


def compte(requete: str) -> int:
    with closing(sqlite3.connect(f"{BASE.as_uri()}?mode=ro", uri=True)) as db:
        return db.execute(requete).fetchone()[0]


@pytest.fixture(scope="module")
def graphe():
    with Graphe.depuis_env() as graphe:
        yield graphe


def test_effectifs_egaux_a_la_base(graphe, correspondances):
    charger_activite(graphe, BASE, correspondances)
    effectifs = graphe.compter_activite()
    assert effectifs["Devis"] == effectifs["Devis-POUR_CLIENT"] == compte("SELECT count(DISTINCT num_devis) FROM devis")
    assert effectifs["Devis-COMPREND"] == compte("SELECT count(*) FROM (SELECT DISTINCT num_devis, produit FROM ligne_devis)")
    assert effectifs["Pose"] == effectifs["Pose-POUR_CLIENT"] == effectifs["Pose-POSE_DE"] == compte("SELECT count(*) FROM planning_pose")


def test_second_chargement_ne_change_rien(graphe, correspondances):
    charger_activite(graphe, BASE, correspondances)
    avant = graphe.compter_activite()
    charger_activite(graphe, BASE, correspondances)
    assert graphe.compter_activite() == avant


def test_activite_relue_identique_a_la_base(graphe, correspondances):
    charger_activite(graphe, BASE, correspondances)
    ouvrages, devis, poses = lire_activite(BASE, graphe.produits(), graphe.clients(), correspondances)
    relu = graphe.referentiel()
    assert relu.ouvrages == ouvrages
    assert relu.devis == devis
    assert relu.poses == poses
