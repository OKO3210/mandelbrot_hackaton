"""Contrat du frontend FastAPI avec une base indépendante du kit."""

import sqlite3
import tempfile
import unittest
from contextlib import closing
from pathlib import Path
from unittest.mock import patch

from fastapi.testclient import TestClient

from backend.main import app


class TestTableauDeBord(unittest.TestCase):
    def setUp(self):
        dossier = self.enterContext(tempfile.TemporaryDirectory())
        self.base = Path(dossier) / "base.db"
        self.enterContext(patch("backend.tableau_de_bord.api.BASE", self.base))
        self.client = self.enterContext(TestClient(app))

    def test_pages_servies(self):
        for chemin in ("/", "/devis/", "/planning/", "/catalogue/", "/alertes/",
                       "/factures/", "/pre-devis/"):
            with self.subTest(chemin=chemin):
                reponse = self.client.get(chemin)
                self.assertEqual(reponse.status_code, 200)
                self.assertIn('href="/style.css"', reponse.text)

    def test_le_front_est_revalide_a_chaque_chargement(self):
        # Sans cela, le navigateur réaffiche l'ancien CSS après une mise à jour.
        for chemin in ("/", "/style.css", "/planning.js"):
            with self.subTest(chemin=chemin):
                self.assertEqual(self.client.get(chemin).headers["cache-control"], "no-cache")

    def test_absence_de_base_ne_cree_pas_de_fichier(self):
        self.assertTrue(self.client.get("/api/tableau-de-bord").json()["demo"])
        self.assertEqual(self.client.get("/api/planning").status_code, 503)
        self.assertFalse(self.base.exists())

    def test_import_incomplet(self):
        self.base.touch()
        for chemin in ("/api/tableau-de-bord", "/api/planning"):
            self.assertEqual(self.client.get(chemin).status_code, 503)

    def test_ventes_et_tri_des_devis(self):
        with closing(sqlite3.connect(self.base)) as db:
            db.executescript("""
                CREATE TABLE devis (num_devis, date_devis, client, ville, montant,
                                    statut, objet, remarque);
                INSERT INTO devis VALUES
                    ('A', '2026-03-10', 'Client', 'Angers', 40, 'signé', 'Porte', NULL),
                    ('B', '2026-04-04', 'Client', 'Angers', 60, NULL, 'Baie', NULL);
                CREATE TABLE ecriture_compta (date_ecriture, journal, credit);
                INSERT INTO ecriture_compta VALUES
                    ('2026-04-03', 'VE', 12.35), ('2026-04-05', 'VE', 20),
                    ('2026-04-07', 'AC', 17), (NULL, 'VE', 10);
            """)
        data = self.client.get("/api/tableau-de-bord").json()
        self.assertFalse(data["demo"])
        self.assertEqual(data["date_reference"], "2026-04-07")
        self.assertEqual([d["num_devis"] for d in data["devis"]], ["B", "A"])
        self.assertIsNone(data["devis"][0]["statut"])
        self.assertEqual(data["ventes"], [{"mois": "2026-04", "montant": 32.35}])

    def test_planning_conserve_les_heures_manquantes(self):
        with closing(sqlite3.connect(self.base)) as db:
            db.executescript("""
                CREATE TABLE planning_pose (date_pose, equipe, client, ville, ouvrage,
                                            heures_prevues, heures_reelles, ecart_pct, note);
                INSERT INTO planning_pose VALUES
                    ('2026-02-01', 'B', 'C', 'Angers', 'Volet', 2, 3, 50, ''),
                    ('2026-03-01', 'A', 'D', 'Angers', 'Porte', 4, NULL, NULL, '');
            """)
        poses = self.client.get("/api/planning").json()
        self.assertEqual([p["equipe"] for p in poses], ["A", "B"])
        self.assertIsNone(poses[0]["heures_reelles"])
        self.assertEqual(poses[1]["ecart_pct"], 50)
