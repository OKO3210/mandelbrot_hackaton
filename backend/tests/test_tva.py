import json
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory

from openpyxl import load_workbook

from backend.pre_devis.calcul import PreDevis, calculer
from backend.pre_devis.referentiel import charger


DOSSIER_TESTS = Path(__file__).resolve().parent
CLASSEUR = DOSSIER_TESTS.parent / "pre_devis" / "data" / "2-Referentiels-Ateliers-Michel.xlsx"


class TestTva(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.produits, cls.regles = charger(CLASSEUR)
        cls.cas = json.loads((DOSSIER_TESTS / "cas_tva.json").read_text(encoding="utf-8"))

    def catalogue_avec_ajout(self, ajout):
        """Ajoute un produit à une copie du classeur, puis recharge le référentiel."""
        with TemporaryDirectory() as dossier:
            copie = Path(dossier) / CLASSEUR.name
            classeur = load_workbook(CLASSEUR)
            try:
                onglet = classeur["Grille_Tarifs_Fournisseurs"]
                lignes = iter(onglet.values)
                en_tetes = list(next(lignes))
                code_colonne = en_tetes.index("Ref_Produit")
                modele = next(
                    (ligne for ligne in lignes if ligne[code_colonne] == ajout["reference_modele"]),
                    None,
                )
                self.assertIsNotNone(modele, f"Référence modèle inconnue : {ajout['reference_modele']}")
                valeurs = dict(zip(en_tetes, modele))
                valeurs.update(ajout["colonnes"])
                self.assertNotIn(valeurs["Ref_Produit"], self.produits)
                for nom in ajout["colonnes"]:
                    if nom not in en_tetes:
                        en_tetes.append(nom)
                        onglet.cell(row=1, column=len(en_tetes), value=nom)
                onglet.append([valeurs.get(nom) for nom in en_tetes])
                classeur.save(copie)
            finally:
                classeur.close()
            return charger(copie)

    def test_scenarios_du_catalogue(self):
        self.assertTrue(self.cas, "Ajoute au moins un scénario dans cas_tva.json.")
        for scenario in self.cas:
            with self.subTest(scenario=scenario["nom"]):
                ajout = scenario.get("ajout_catalogue")
                produits, regles = (
                    self.catalogue_avec_ajout(ajout) if ajout else (self.produits, self.regles)
                )
                demande = PreDevis.model_validate({"lignes": [scenario["ligne"]]})
                resultat = calculer(demande, produits, regles)["lignes"][0]
                attendu = scenario["attendu"]
                self.assertEqual(resultat["code_regle_tva"], attendu["code_regle_tva"])
                self.assertEqual(resultat["taux_tva"], attendu["taux_tva"])
                for champ in ("total_ht", "total_ttc"):
                    if champ in attendu:
                        self.assertEqual(resultat[champ], attendu[champ])
                for champ in ("motif_tva", "action_tva"):
                    for fragment in attendu.get(f"{champ}_contient", []):
                        self.assertIn(fragment, resultat[champ] or "")
