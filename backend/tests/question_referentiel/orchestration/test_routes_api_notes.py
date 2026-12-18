"""Questions qui nomment un client : âge, usage et remplacement viennent de sa note de chantier.

Mêmes doublures que test_api.py. Les chantiers sont écrits ici, tels que relevés dans les notes :
le test ne dépend pas d'une extraction par le LLM.
"""

import pytest
from fastapi.testclient import TestClient

from backend.main import app
from backend.question_referentiel.orchestration import routes_api as api
from backend.question_referentiel.modeles import Chantier, OuvrageReleve

from .test_routes_api import AU, FauxGraphe, FauxLLM, analyse, demande, referentiel_excel, references  # noqa: F401

PVC = ["PVC-FEN-CONF-04", "PVC-OSCILLO-015", "PVC-PORTE-FEN-05"]
RECHERCHES = {
    "baie alu": ["KL-BAIE-ALU-02", "KL-BAIE-GALAND-14"],
    "baie": ["KL-BAIE-ALU-02", "KL-BAIE-GALAND-14"],
    "fenêtre pvc": PVC,
    "fenêtres": ["KL-FEN-ALU-01", *PVC, "BOIS-FEN-CHENE-06", "BOIS-FEN-MELEZE-13"],
    "fenêtre": ["KL-FEN-ALU-01", *PVC, "BOIS-FEN-CHENE-06", "BOIS-FEN-MELEZE-13"],
    "volets roulants": ["VR-ELEC-SOMFY-09", "VR-SOLAIRE-BUB-08"],
    "volets battants": ["VR-ELEC-SOMFY-09", "VR-SOLAIRE-BUB-08"],   # « volets » seul trouve les volets roulants
}
CUISINE = "cuisine fenetre 2v pvc blanc 115x125 env."

CHANTIERS = [
    Chantier(note="note_01.txt", client="Gaudin", annee=1978, logement="maison", usage="habitation", ouvrages=[
        OuvrageReleve(passage="salon : baie 240 alu RAL 7016 (anthracite) remplace ancienne bois, dépose ok",
                      ouvrage="baie", materiau="alu", cotes="240", remplacement=True,
                      remplacement_passage="remplace ancienne bois",
                      produits=["KL-BAIE-ALU-02", "KL-BAIE-GALAND-14"], confiance="a_valider"),
        OuvrageReleve(passage=CUISINE, ouvrage="fenêtre", materiau="pvc", cotes="115x125 env.",
                      incertitudes=["cotes approximatives : « 115x125 env. »"], produits=["PVC-FEN-CONF-04"],
                      confiance="a_valider"),
        OuvrageReleve(passage="3 VR élec, motorisation somfy demandée", ouvrage="volet roulant", quantite=3,
                      produits=["VR-ELEC-SOMFY-09"], confiance="unique"),
    ]),
    Chantier(note="note_02.txt", client="Pasquier", usage="habitation", ouvrages=[
        OuvrageReleve(passage="4 fenêtres pvc 2v, dont 1 cintrée (?? demander kpro)", ouvrage="fenêtre", quantite=4,
                      materiau="pvc", incertitudes=["?? demander kpro"], produits=["PVC-FEN-CONF-04"],
                      confiance="a_valider"),
    ]),
    Chantier(note="note_04.txt", client="Rouxel", ouvrages=[
        OuvrageReleve(passage="la porte d'entrée en alu gris comme chez le voisin", ouvrage="porte d'entrée",
                      materiau="alu", produits=["KL-PORTE-ALU-03"], confiance="unique"),
        OuvrageReleve(passage="les volets battants en bois, il veut garder le bois", ouvrage="volet battant",
                      materiau="bois", motif="aucun produit du catalogue ne correspond"),
    ]),
]


class FausseRecherche:
    def chercher(self, description):
        return RECHERCHES.get(description.lower(), [])


@pytest.fixture
def poser(referentiel_excel):  # noqa: F811
    referentiel = referentiel_excel.model_copy(update={"chantiers": CHANTIERS})

    def appeler(question, *demandes, **champs):
        app.dependency_overrides[api.obtenir_graphe] = lambda: FauxGraphe(referentiel)
        app.dependency_overrides[api.obtenir_recherche] = FausseRecherche
        app.dependency_overrides[api.obtenir_llm] = lambda: FauxLLM(analyse(*demandes))
        app.dependency_overrides[api.obtenir_date] = lambda: AU
        try:
            reponse = TestClient(app).post("/api/referentiel/question", json={"question": question, **champs})
        finally:
            app.dependency_overrides.clear()
        return reponse.json()
    return appeler


def tva(produit, client, **champs):
    return demande("tva", produit=produit, client=client, **champs)


# --- Les six questions attendues ------------------------------------------------------------

def test_baie_alu_des_gaudin(poser):
    corps = poser("Quelle TVA pour la baie alu des Gaudin ?", tva("baie alu", "Gaudin"))
    assert corps["statut"] == "repondu"
    assert corps["reponse"].startswith("TVA à 5,5 % pour KL-BAIE-ALU-02 et KL-BAIE-GALAND-14 (règle RGE-BAIE-02).")
    assert "Faits retenus : maison de 1978 (note_01.txt), habitation (note_01.txt)." in corps["reponse"]
    assert "Remplacement établi par la note : « remplace ancienne bois »." in corps["reponse"]
    assert corps["reserves"] == []
    note = next(s for s in corps["sources"] if s["reference"] == "note_01.txt")
    assert (note["onglet"], note["origine"]) == ("Notes de chantier", "Chantier Gaudin")


def test_fenetre_pvc_des_gaudin_remplacement_non_precise(poser):
    corps = poser("Quelle TVA pour la fenêtre PVC des Gaudin ?", tva("fenêtre PVC", "Gaudin"))
    assert corps["statut"] == "repondu"
    assert "TVA à 5,5 %" in corps["reponse"] and "RGE-FEN-01" in corps["reponse"]
    assert f"La note ne précise pas le remplacement pour « {CUISINE} »." in corps["reponse"]
    assert len(corps["reserves"]) == 2
    assert any("Sw" in r for r in corps["reserves"]) and any("remplacement" in r for r in corps["reserves"])
    assert "note_01.txt" in references(corps)


def test_volets_roulants_des_gaudin_seul_le_produit_de_la_note(poser):
    corps = poser("Quelle TVA pour les volets roulants des Gaudin ?", tva("volets roulants", "les Gaudin"))
    assert corps["statut"] == "repondu"
    assert corps["reponse"].startswith("TVA à 5,5 % pour VR-ELEC-SOMFY-09 (règle RGE-VOLET-04).")
    assert "VR-SOLAIRE-BUB-08" not in corps["reponse"]


def test_fenetres_de_mme_pasquier_age_absent_de_la_note(poser):
    corps = poser("Quelle TVA pour les fenêtres de Mme Pasquier ?", tva("fenêtres", "Mme Pasquier"))
    assert corps["statut"] == "precision_requise"
    assert "La note note_02.txt ne donne pas l'âge du logement." in corps["reponse"]
    assert "plus de 2 ans" in corps["reponse"] and "%" not in corps["reponse"]
    assert "KL-FEN-ALU-01" not in corps["reponse"]


def test_volets_battants_de_m_rouxel_aucun_produit(poser):
    corps = poser("Quelle TVA pour les volets battants de M. Rouxel ?", tva("volets battants", "M. Rouxel"))
    assert corps["statut"] == "non_trouve"
    assert "« les volets battants en bois, il veut garder le bois »" in corps["reponse"]
    assert "%" not in corps["reponse"]
    assert references(corps) == ["note_04.txt"]


def test_baie_des_martin_client_inconnu(poser):
    corps = poser("Quelle TVA pour la baie des Martin ?", tva("baie", "Martin"))
    assert (corps["statut"], corps["sources"]) == ("non_trouve", [])
    assert "Martin" in corps["reponse"] and "%" not in corps["reponse"]


# --- Priorité de la question, passages inventés ---------------------------------------------

def test_question_contredit_la_note_on_demande(poser):
    corps = poser("Quelle TVA pour la baie alu des Gaudin, maison de 2025 ?",
                  tva("baie alu", "Gaudin", batiment=["maison de 2025"], usage="maison"))
    assert corps["statut"] == "precision_requise"
    assert "note_01.txt" in corps["reponse"] and "%" not in corps["reponse"]


def test_champ_de_la_requete_prime_sans_contradiction(poser):
    corps = poser("Quelle TVA pour les fenêtres de Mme Pasquier ?", tva("fenêtres", "Mme Pasquier"),
                  logement_plus_de_2_ans=True)
    assert corps["statut"] == "repondu" and "TVA à 5,5 %" in corps["reponse"]


def test_client_absent_de_la_question_ignore(poser):
    """Le LLM a inventé le client : sans lui, l'âge manque, on le demande."""
    corps = poser("Quelle TVA pour une baie alu ?", tva("baie alu", "Gaudin"))
    assert corps["statut"] == "precision_requise"
    assert "note_01.txt" not in corps["reponse"]


def test_la_fenetre_de_mme_pasquier_au_singulier(poser):
    """La question posée en réel."""
    corps = poser("Quelle TVA pour la fenêtre de Mme Pasquier ?", tva("fenêtre", "Mme Pasquier"))
    assert corps["statut"] == "precision_requise"
    assert "PVC-FEN-CONF-04" in corps["reponse"] and "La note note_02.txt ne donne pas l'âge" in corps["reponse"]
