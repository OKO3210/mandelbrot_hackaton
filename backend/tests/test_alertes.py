"""Tests des alertes sur une petite base SQLite créée pour l'occasion.

Ils ne dépendent pas des données du kit : ils tournent sur n'importe quel poste.
"""

import sqlite3
import tempfile
from contextlib import closing
import unittest
from datetime import date
from pathlib import Path
from unittest.mock import patch

from fastapi.testclient import TestClient

from backend.alertes import alertes as module
from backend.alertes.alertes import toutes_les_alertes
from backend.main import app

AUJOURD_HUI = date(2026, 12, 17)

SCHEMA = """
CREATE TABLE accord_fournisseur (fournisseur TEXT, accord_actif INTEGER, remise_negociee_pct REAL, date_fin_accord TEXT);
CREATE TABLE produit (ref_produit TEXT, designation TEXT, fournisseur TEXT);
CREATE TABLE devis (num_devis TEXT, date_devis TEXT, client TEXT, ville TEXT, montant REAL,
                    statut TEXT, relance INTEGER, remarque TEXT, objet TEXT);
CREATE TABLE planning_pose (date_pose TEXT, equipe TEXT, client TEXT, ville TEXT, ouvrage TEXT,
                            heures_prevues REAL, heures_reelles REAL, ecart_pct REAL, note TEXT);
CREATE TABLE ecriture_compta (date_ecriture TEXT, journal TEXT, piece TEXT, libelle TEXT, client TEXT,
                              debit REAL, credit REAL, anomalie TEXT);

INSERT INTO accord_fournisseur VALUES
  ('Expire', 1, 5, '2026-06-30 00:00:00'),
  ('Inactif', 0, 0, '2027-06-30 00:00:00'),
  ('Bientot', 1, 8, '2026-12-31 00:00:00'),
  ('Tranquille', 1, 6, '2027-06-30 00:00:00');
INSERT INTO produit VALUES
  ('P1', 'Fenêtre', 'Expire'), ('P2', 'Porte', 'Inactif'),
  ('P3', 'Volet', 'Bientot'), ('P4', 'Baie', 'Tranquille');
INSERT INTO devis VALUES
  ('D1', '2026-11-30', 'A', 'Angers', 1000, 'envoyé', 0, '', 'Fenêtre'),
  ('D2', '2026-12-07', 'B', 'Angers', 1000, 'relancé', 1, '', 'Fenêtre'),
  ('D3', '2026-12-10', 'C', 'Angers', 1000, 'envoyé', 0, '', 'Fenêtre'),
  ('D4', '2026-01-01', 'D', 'Angers', 1000, 'signé', 0, '', 'Porte'),
  ('D5', '2026-09-18', 'D', 'Angers', 1000, 'envoyé', 0, '', 'Porte'),
  ('D6', '2026-09-17', 'E', 'Angers', 500, 'relancé', 1, '', 'Volet');
INSERT INTO planning_pose VALUES
  ('2026-05-01', 'Kevin', 'A', 'Angers', 'Fenêtre', 10, 12.5, 25, 'pluie'),
  ('2026-05-02', 'Kevin', 'B', 'Angers', 'Fenêtre', 10, 11, 10, 'RAS'),
  ('2026-05-03', 'Bruno', 'C', 'Angers', 'Porte', 10, NULL, NULL, '');
INSERT INTO ecriture_compta VALUES
  ('2026-03-01', 'VE', 'F1', 'Vente', 'A', 100, 100, 'débit et crédit remplis'),
  ('2026-03-02', 'VE', 'F2', 'Vente', 'B', NULL, 200, NULL);
"""


class TestAlertes(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.dossier = tempfile.TemporaryDirectory()
        cls.base = Path(cls.dossier.name) / "base.db"
        with closing(sqlite3.connect(cls.base)) as connexion:
            connexion.executescript(SCHEMA)
        cls.alertes = {
            a["code"]: a for a in toutes_les_alertes(base=cls.base, aujourd_hui=AUJOURD_HUI)
        }

    @classmethod
    def tearDownClass(cls):
        cls.dossier.cleanup()

    def colonne(self, code, nom):
        return [ligne[nom] for ligne in self.alertes[code]["lignes"]]

    def test_format_commun(self):
        for alerte in self.alertes.values():
            self.assertEqual(set(alerte), {"code", "titre", "niveau", "nombre", "action", "lignes"})
            self.assertIn(alerte["niveau"], module.NIVEAUX)
            self.assertEqual(alerte["nombre"], len(alerte["lignes"]))

    def test_accords_expires_ou_inactifs(self):
        self.assertEqual(self.colonne("accords_expires", "fournisseur"), ["Expire", "Inactif"])

    def test_accords_bientot_expires(self):
        self.assertEqual(self.colonne("accords_bientot_expires", "fournisseur"), ["Bientot"])
        self.assertEqual(self.colonne("accords_bientot_expires", "jours_restants"), [14])

    def test_produits_touches(self):
        statuts = dict(zip(self.colonne("produits_accord_expire", "ref_produit"),
                           self.colonne("produits_accord_expire", "statut"), strict=True))
        self.assertEqual(statuts, {"P1": "EXPIRE", "P2": "INACTIF", "P3": "BIENTOT"})

    def test_devis_a_relancer_entre_10_et_90_jours(self):
        # D2 a exactement 10 jours et D5 exactement 90 : ils comptent.
        # D3 (7 jours), D4 (signé) et D6 (91 jours) non.
        self.assertEqual(self.colonne("devis_sans_reponse", "num_devis"), ["D5", "D1", "D2"])
        self.assertEqual(self.colonne("devis_sans_reponse", "jours_sans_reponse"), [90, 17, 10])

    def test_devis_sans_nouvelles_au_dela_de_90_jours(self):
        self.assertEqual(self.colonne("devis_sans_nouvelles", "num_devis"), ["D6"])
        self.assertEqual(self.colonne("devis_sans_nouvelles", "jours_sans_reponse"), [91])

    def test_devis_en_double(self):
        # Même client, même ouvrage, même montant : D4 (signé) et D5 (envoyé).
        self.assertEqual(self.colonne("devis_en_double", "num_devis"), ["D4"])
        self.assertEqual(self.colonne("devis_en_double", "autre_devis"), ["D5"])

    def test_poses_depassees_au_dela_de_la_tolerance(self):
        # 10 % pile ne compte pas, une pose sans heures réelles non plus.
        self.assertEqual(self.colonne("poses_depassees", "client"), ["A"])
        self.assertEqual(self.colonne("causes_depassement", "cause"), ["pluie"])

    def test_ouvrages_sous_estimes(self):
        # Fenêtre : (25 + 10) / 2 = 17,5 % en moyenne. Porte n'a pas d'heures réelles.
        self.assertEqual(self.colonne("ouvrages_sous_estimes", "ouvrage"), ["Fenêtre"])
        self.assertEqual(self.colonne("ouvrages_sous_estimes", "nb_depassees"), [1])
        self.assertEqual(self.colonne("ouvrages_sous_estimes", "heures_en_plus"), [3.5])

    def test_poses_passees_sans_heures_reelles(self):
        self.assertEqual(self.colonne("poses_sans_heures_reelles", "client"), ["C"])

    def test_ecritures_compta_anomalies(self):
        self.assertEqual(self.colonne("ecritures_compta_anomalies", "piece"), ["F1"])


class TestApiAlertes(unittest.TestCase):
    def test_route_renvoie_les_11_alertes(self):
        with tempfile.TemporaryDirectory() as dossier:
            base = Path(dossier) / "base.db"
            with closing(sqlite3.connect(base)) as connexion:
                connexion.executescript(SCHEMA)
            with patch("backend.alertes.api.BASE", base):
                reponse = TestClient(app).get("/api/alertes")
        self.assertEqual(reponse.status_code, 200)
        self.assertEqual(len(reponse.json()), 11)

    def test_route_compte_depuis_la_fin_des_donnees(self):
        # Les dernières données datent du 10/12/2026 (D3), pas du jour du test :
        # D1 (30/11) a 10 jours et D6 (17/09) revient dans les relances avec 84 jours.
        with tempfile.TemporaryDirectory() as dossier:
            base = Path(dossier) / "base.db"
            with closing(sqlite3.connect(base)) as connexion:
                connexion.executescript(SCHEMA)
            with patch("backend.alertes.api.BASE", base):
                alertes = TestClient(app).get("/api/alertes").json()
        relances = next(a for a in alertes if a["code"] == "devis_sans_reponse")
        self.assertEqual([d["jours_sans_reponse"] for d in relances["lignes"]], [84, 83, 10])

    def test_base_absente_renvoie_503(self):
        with patch("backend.alertes.api.BASE", Path("introuvable/base.db")):
            reponse = TestClient(app).get("/api/alertes")
        self.assertEqual(reponse.status_code, 503)


if __name__ == "__main__":
    unittest.main()
