"""Date de référence des délais : aujourd'hui, ou la fin des données si elle est passée."""

import sqlite3
import tempfile
import unittest
from contextlib import closing
from datetime import date
from pathlib import Path

from backend.donnees.sql import date_de_reference, date_des_donnees


class TestDateReference(unittest.TestCase):
    def setUp(self):
        dossier = self.enterContext(tempfile.TemporaryDirectory())
        self.base = Path(dossier) / "base.db"

    def creer(self, script):
        with closing(sqlite3.connect(self.base)) as db:
            db.executescript(script)

    def test_derniere_date_des_devis_et_de_la_compta(self):
        self.creer("""
            CREATE TABLE devis (date_devis TEXT);
            INSERT INTO devis VALUES ('2026-11-30'), (NULL), ('pas une date');
            CREATE TABLE ecriture_compta (date_ecriture TEXT);
            INSERT INTO ecriture_compta VALUES ('2026-12-01 00:00:00');
        """)
        self.assertEqual(date_des_donnees(self.base), date(2026, 12, 1))

    def test_table_absente_ou_vide(self):
        self.creer("CREATE TABLE devis (date_devis TEXT);")
        self.assertIsNone(date_des_donnees(self.base))
        self.assertEqual(date_de_reference(self.base, date(2026, 12, 18)), date(2026, 12, 18))

    def test_jamais_apres_aujourd_hui(self):
        self.creer("CREATE TABLE devis (date_devis TEXT); INSERT INTO devis VALUES ('2027-03-01');")
        self.assertEqual(date_de_reference(self.base, date(2026, 12, 18)), date(2026, 12, 18))

    def test_donnees_passees(self):
        self.creer("CREATE TABLE devis (date_devis TEXT); INSERT INTO devis VALUES ('2026-11-30');")
        self.assertEqual(date_de_reference(self.base, date(2026, 12, 18)), date(2026, 11, 30))


if __name__ == "__main__":
    unittest.main()
