import json
import unittest
from contextlib import contextmanager
from dataclasses import replace
from io import BytesIO
from unittest.mock import patch
from urllib.error import HTTPError, URLError

from backend.pre_devis.api import DONNEES, PRODUITS, Exemple, chiffrage, exemple
from backend.pre_devis.calcul import PreDevis
from backend.pre_devis.extraction import ExtractionIndisponible, extraire, rapprocher_catalogue


class TestRapprochement(unittest.TestCase):
    def exemple_sans_code(self):
        return Exemple.model_validate_json((DONNEES / "exemple-tva.json").read_text(encoding="utf-8"))

    def test_note_sans_code_retrouve_la_baie_et_calcule_la_tva(self):
        source = self.exemple_sans_code()
        self.assertNotIn("KL-BAIE-ALU-02", source.note)
        self.assertIsNone(source.extraction.lignes[0].reference_suggeree)

        demo = exemple("tva")
        ouvrage = demo.extraction.lignes[0]
        self.assertEqual(ouvrage.reference_suggeree, "KL-BAIE-ALU-02")
        devis = chiffrage(PreDevis(lignes=[{
            "description": ouvrage.description,
            "quantite": ouvrage.quantite,
            "reference": ouvrage.reference_suggeree,
            "reference_confirmee": False,
            "contexte_tva": {
                "usage_local": ouvrage.usage_local,
                "nature_travaux": ouvrage.nature_travaux,
                "annee_achevement": demo.extraction.annee_achevement,
            },
        }]))
        self.assertEqual(devis["lignes"][0]["taux_tva"], "5.5")
        self.assertEqual(devis["total_ttc"], "1811.96")
        self.assertFalse(devis["peut_valider"])

    def test_catalogue_modifie_ou_ambigu(self):
        reference = "TEST-BAIE-ALU"
        baie = replace(PRODUITS["KL-BAIE-ALU-02"], reference=reference)
        for catalogue, attendu in [
            ({reference: baie}, reference),
            ({**PRODUITS, reference: baie}, None),
        ]:
            with self.subTest(reference_attendue=attendu):
                demo = self.exemple_sans_code()
                rapprochement = rapprocher_catalogue(demo.extraction, demo.note, catalogue)
                self.assertEqual(rapprochement.lignes[0].reference_suggeree, attendu)

    def test_gaudin_garde_les_dimensions_incompatibles_ouvertes(self):
        resultat = exemple("gaudin")
        self.assertEqual(
            [ouvrage.reference_suggeree for ouvrage in resultat.extraction.lignes],
            [None, None, "VR-ELEC-SOMFY-09"],
        )

    def test_un_type_explicite_incompatible_bloque_le_changement_de_categorie(self):
        demo = self.exemple_sans_code()
        ouvrage = demo.extraction.lignes[0]
        ouvrage.categorie = "Fenêtres Alu"
        ouvrage.description = "Fenêtre coulissante alu"
        resultat = rapprocher_catalogue(demo.extraction, demo.note, PRODUITS)
        self.assertIsNone(resultat.lignes[0].reference_suggeree)
        self.assertEqual(resultat.lignes[0].categorie, "Fenêtres Alu")

    def test_extraction_ia_utilise_le_meme_rapprochement(self):
        demo = self.exemple_sans_code()
        demo.extraction.lignes[0].description = "coulissante alu"
        demo.extraction.lignes[0].categorie = "Fenêtres Alu"

        @contextmanager
        def reponse_ia(requete, timeout):
            demande = json.loads(requete.data)
            self.assertEqual(demande["messages"][1]["content"], demo.note)
            self.assertNotIn("KL-BAIE-ALU-02", demande["messages"][0]["content"])
            self.assertEqual(requete.get_header("Authorization"), "Bearer test")
            self.assertEqual(requete.get_header("User-agent"), "Menuiserie-Copilote/0.1")
            self.assertEqual(requete.get_header("Accept"), "application/json")
            contenu = demo.extraction.model_dump_json()
            yield BytesIO(json.dumps({"choices": [{"message": {"content": contenu}}]}).encode())

        with patch.dict("os.environ", {"GROQ_API_KEY": " test\n"}), patch(
            "backend.pre_devis.extraction.urlopen", reponse_ia
        ):
            resultat = extraire(demo.note, PRODUITS)
        self.assertEqual(resultat.lignes[0].reference_suggeree, "KL-BAIE-ALU-02")
        self.assertEqual(resultat.lignes[0].categorie, "Baies Vitrées")

    def test_rappel_isole_et_ouvrage_supplementaire_conserve(self):
        debut = (
            "Mme Moreau, maison de 1984. Séjour : déposer l’ancienne baie bois et "
            "poser une coulissante alu, 215 × 210 cm."
        )
        for fin, nombre in [
            ("Une baie à prévoir.", 1),
            ("Une autre baie à prévoir dans la cuisine.", 2),
            ("Cuisine : une baie à prévoir.", 2),
        ]:
            with self.subTest(fin=fin):
                demo = self.exemple_sans_code()
                baie = demo.extraction.lignes[0]
                baie.description = "coulissante alu"
                baie.dimensions = "215 × 210 cm"
                baie.categorie = "Fenêtres Alu"
                demo.extraction.lignes.append(baie.model_copy(update={
                    "description": "baie à prévoir", "dimensions": None, "categorie": None,
                }))
                contenu = demo.extraction.model_dump_json()
                reponse = BytesIO(json.dumps({"choices": [{"message": {"content": contenu}}]}).encode())
                with patch.dict("os.environ", {"GROQ_API_KEY": "test"}), patch(
                    "backend.pre_devis.extraction.urlopen", return_value=reponse
                ):
                    resultat = extraire(f"{debut} {fin}", PRODUITS)
                self.assertEqual(len(resultat.lignes), nombre)
                self.assertEqual(resultat.lignes[0].reference_suggeree, "KL-BAIE-ALU-02")
                if nombre == 1:
                    self.assertIn("Une baie à prévoir", resultat.contraintes[-1])
                    self.assertIn("supplémentaire est confirmé", resultat.contraintes[-1])
                else:
                    self.assertEqual(resultat.lignes[1].description, "baie à prévoir")
                    self.assertEqual(resultat.contraintes, [])

    def test_refus_groq_affiche_le_statut_sans_le_contenu_brut(self):
        for statut, code, fragment in [
            (401, "invalid_api_key", "refusé la clé API"),
            (400, "invalid_json_schema", "refusé le format"),
            (403, "code_non_public", "refuse l’accès"),
            (403, "model_permission_blocked_org", "L’organisation Groq bloque le modèle"),
            (403, "model_permission_blocked_project", "Le projet Groq bloque le modèle"),
            (429, "rate_limit_exceeded", "quota"),
            (500, None, "momentanément indisponible"),
        ]:
            with self.subTest(statut=statut):
                corps = json.dumps({"error": {"code": code, "message": "CONTENU NON PUBLIC"}})
                erreur = HTTPError("https://api.groq.com", statut, "erreur", None, BytesIO(corps.encode()))
                with patch.dict("os.environ", {"GROQ_API_KEY": "test"}), patch(
                    "backend.pre_devis.extraction.urlopen", side_effect=erreur
                ), self.assertRaises(ExtractionIndisponible) as obtenu:
                    extraire("Note fictive pour tester le diagnostic.", PRODUITS)
                message = str(obtenu.exception)
                self.assertIn(f"HTTP {statut}", message)
                self.assertIn(fragment, message)
                self.assertNotIn("CONTENU NON PUBLIC", message)
                self.assertNotIn("code_non_public", message)

    def test_refus_non_json_ne_conclut_pas_a_un_blocage_du_modele(self):
        erreur = HTTPError("https://api.groq.com", 403, "erreur", None, BytesIO(b"<html>Forbidden</html>"))
        with patch.dict("os.environ", {"GROQ_API_KEY": "test"}), patch(
            "backend.pre_devis.extraction.urlopen", side_effect=erreur
        ), self.assertRaisesRegex(ExtractionIndisponible, "réponse non JSON.*HTTP 403"):
            extraire("Note fictive pour tester le diagnostic.", PRODUITS)

    def test_connexion_groq_indisponible(self):
        with patch.dict("os.environ", {"GROQ_API_KEY": "test"}), patch(
            "backend.pre_devis.extraction.urlopen", side_effect=URLError("hors ligne")
        ), self.assertRaisesRegex(ExtractionIndisponible, "n’a pas pu joindre Groq"):
            extraire("Note fictive pour tester la connexion.", PRODUITS)
