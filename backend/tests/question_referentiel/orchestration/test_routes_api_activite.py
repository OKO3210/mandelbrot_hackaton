"""Questions sur l'activité de l'atelier : devis et poses, reliés aux clients, aux ouvrages et aux notes.

Mêmes doublures que test_routes_api.py. Les devis et les poses sont écrits ici : le test ne dépend
pas des données du kit. Le LLM est scripté ; ce qui est testé, c'est la réponse écrite par le code.
"""

from datetime import date

import pytest
from fastapi.testclient import TestClient

from backend.main import app
from backend.question_referentiel.modeles import Chantier, Devis, Ouvrage, OuvrageReleve, Pose
from backend.question_referentiel.orchestration import routes_api as api

from .test_routes_api import AU, FauxGraphe, FauxLLM, analyse, demande, referentiel_excel  # noqa: F401

OUVRAGES = [
    Ouvrage(nom="Baie coulissante alu 240", produits=["KL-BAIE-ALU-02", "KL-BAIE-GALAND-14"], confiance="a_valider"),
    Ouvrage(nom="Fenêtre PVC 2 vantaux", produits=["PVC-FEN-CONF-04"], confiance="unique"),
    Ouvrage(nom="Volet battant bois"),
]
DEVIS = [
    Devis(num="D2026-010", date=date(2026, 12, 1), client="Gaudin", ville="Angers", montant=16980.0,
          statut="envoyé", ouvrages=["Baie coulissante alu 240"]),
    Devis(num="D2026-011", date=date(2026, 11, 2), client="Gaudin", ville="Angers", montant=1836.0,
          statut="signé", ouvrages=["Fenêtre PVC 2 vantaux"]),
    Devis(num="D2026-012", date=date(2026, 11, 20), client="Mme Nguyen", ville="Trélazé", montant=3900.0,
          statut="relancé", relance=True, ouvrages=["Volet battant bois"]),
    Devis(num="D2026-013", date=date(2026, 12, 10), client="Mme Nguyen", ville="Trélazé", montant=500.0,
          statut="envoyé", ouvrages=["Fenêtre PVC 2 vantaux"]),
    Devis(num="D2026-014", date=date(2026, 10, 5), client="M. Hamon", ville="Avrillé", montant=None,
          statut=None, ouvrages=["Fenêtre PVC 2 vantaux"]),
]
POSES = [
    Pose(id="1", date=date(2026, 1, 7), equipe="Kevin + Théo", client="Gaudin", ouvrage="Fenêtre PVC 2 vantaux",
         heures_prevues=8.0, heures_reelles=12.0, ecart_pct=50.0, note="client absent"),
    Pose(id="2", date=date(2026, 1, 9), equipe="Bruno", client="Mme Nguyen", ouvrage="Baie coulissante alu 240",
         heures_prevues=16.0, heures_reelles=17.0, ecart_pct=6.25),
    Pose(id="3", date=date(2026, 2, 3), equipe="Kevin", client="M. Hamon", ouvrage="Fenêtre PVC 2 vantaux",
         heures_prevues=6.0),
]
CHANTIERS = [Chantier(note="note_01.txt", client="Gaudin", annee=1978, logement="maison", usage="habitation", ouvrages=[
    OuvrageReleve(passage="salon : baie 240 alu remplace ancienne bois", ouvrage="baie", materiau="alu",
                  remplacement=True, remplacement_passage="remplace ancienne bois",
                  produits=["KL-BAIE-ALU-02", "KL-BAIE-GALAND-14"], confiance="a_valider"),
])]


class FausseRecherche:
    def chercher(self, description):
        return {"somfy": ["VR-ELEC-SOMFY-09"], "baie": ["KL-BAIE-ALU-02", "KL-BAIE-GALAND-14"]}.get(description.lower(), [])


@pytest.fixture
def poser(referentiel_excel):  # noqa: F811
    referentiel = referentiel_excel.model_copy(update={"chantiers": CHANTIERS, "ouvrages": OUVRAGES,
                                                       "devis": DEVIS, "poses": POSES})

    def appeler(question, *demandes, page=None):
        llm = FauxLLM(analyse(*demandes))
        app.dependency_overrides[api.obtenir_graphe] = lambda: FauxGraphe(referentiel)
        app.dependency_overrides[api.obtenir_recherche] = FausseRecherche
        app.dependency_overrides[api.obtenir_llm] = lambda: llm
        app.dependency_overrides[api.obtenir_date] = lambda: AU
        try:
            corps = {"question": question, **({"page": page} if page else {})}
            reponse = TestClient(app).post("/api/referentiel/question", json=corps)
        finally:
            app.dependency_overrides.clear()
        return reponse.json(), llm
    return appeler


def devis(**champs):
    return demande("devis", **champs)


def pose(**champs):
    return demande("pose", **champs)


def test_page_ouverte_transmise_au_llm(poser):
    _, llm = poser("Combien sont signés ?", devis(statut="signe", calcul="nombre"), page="Devis")
    messages, outils = llm.recus[0]
    assert messages[1]["content"] == "[Page ouverte : Devis] Combien sont signés ?"
    sujets = outils[0]["function"]["parameters"]["properties"]["demandes"]["items"]["properties"]["sujet"]["enum"]
    assert {"devis", "pose"} <= set(sujets)


def test_nombre_de_devis_signes(poser):
    reponse, _ = poser("Combien sont signés ?", devis(statut="signe", calcul="nombre"), page="Devis")
    assert reponse["statut"] == "repondu"
    assert reponse["reponse"].startswith("1 devis signés :")
    assert "D2026-011" in reponse["reponse"]
    assert reponse["reserves"] == ["1 devis sans statut dans le suivi ne sont pas comptés."]


def test_devis_en_attente(poser):
    reponse, _ = poser("Quels devis sont en attente ?", devis(statut="en_attente"))
    assert reponse["reponse"].startswith("3 devis en attente de réponse (envoyés ou relancés) :")
    assert [s["reference"] for s in reponse["sources"]] == ["D2026-013", "D2026-010", "D2026-012"]   # plus récents d'abord
    assert all(s["onglet"] == "Suivi des devis" for s in reponse["sources"])


def test_devis_a_relancer_selon_la_regle_des_alertes(poser):
    # AU = 16/12/2026 : D2026-013 (10/12) n'a que 6 jours, il n'est pas encore à relancer.
    reponse, _ = poser("Quels clients faut-il relancer ?", devis(a_relancer=True))
    assert "à relancer (envoyés ou relancés depuis au moins 10 jours)" in reponse["reponse"]
    refs = [s["reference"] for s in reponse["sources"]]
    assert refs == ["D2026-010", "D2026-012"]
    assert "\nClients : Gaudin (1), Mme Nguyen (1) :" in reponse["reponse"]


def test_devis_le_plus_eleve(poser):
    reponse, _ = poser("Quel est le devis le plus élevé ?", devis(calcul="plus_eleve"))
    assert "Devis le plus élevé parmi 5 devis" in reponse["reponse"]
    assert "D2026-010" in reponse["reponse"] and "16 980,00 €" in reponse["reponse"]


def test_total_des_devis_dit_ceux_sans_montant(poser):
    reponse, _ = poser("Total des devis ?", devis(calcul="total"))
    assert reponse["reponse"] == "Montant total de 5 devis (1 sans montant) : 23 216,00 €."


def test_devis_d_un_client_avec_sa_note_de_chantier(poser):
    reponse, _ = poser("Quels devis pour les Gaudin ?", devis(client="les Gaudin"))
    assert reponse["reponse"].startswith("2 devis de Gaudin :")
    assert "Note de chantier : note_01.txt, maison de 1978." in reponse["reponse"]
    assert {"reference": "note_01.txt", "onglet": "Notes de chantier", "origine": "Chantier Gaudin"} in reponse["sources"]


def test_client_sans_devis_non_trouve(poser):
    reponse, _ = poser("Devis de M. Martin ?", devis(client="M. Martin"))
    assert reponse["statut"] == "non_trouve"


def test_client_absent_de_la_question_ignore(poser):
    reponse, _ = poser("Quels devis sont signés ?", devis(client="Gaudin", statut="signe"))
    assert reponse["reponse"].startswith("1 devis signés :")         # pas de filtre inventé par le LLM


def test_devis_par_ouvrage(poser):
    reponse, _ = poser("Quels devis contiennent une fenêtre PVC ?", devis(produit="fenêtre pvc"))
    assert reponse["reponse"].startswith("3 devis pour Fenêtre PVC 2 vantaux :")


def test_ouvrage_inconnu_non_trouve(poser):
    reponse, _ = poser("Devis de portail ?", devis(produit="portail coulissant"))
    assert reponse["statut"] == "non_trouve"


def test_poses_en_depassement(poser):
    reponse, _ = poser("Quelles poses dépassent ?", pose(depassement=True), page="Planning de pose")
    assert reponse["reponse"].startswith("1 poses en dépassement (plus de 10 % au-delà du temps prévu) :")
    assert "8 h prévues, 12 h réelles (+50 %), client absent" in reponse["reponse"]


def test_poses_d_une_equipe(poser):
    reponse, _ = poser("Poses de Kevin ?", pose(equipe="Kevin"))
    assert reponse["reponse"].startswith("2 poses de l'équipe Kevin :")


def test_pose_avec_plus_gros_ecart(poser):
    reponse, _ = poser("Quelle pose a le plus gros écart ?", pose(calcul="plus_eleve"))
    assert "Écart le plus fort parmi 3 poses" in reponse["reponse"] and "Gaudin" in reponse["reponse"]


def test_question_d_activite_et_tva_dans_la_meme_question(poser):
    reponse, _ = poser("Devis des Gaudin et TVA de leur baie alu ?",
                       devis(client="Gaudin"), demande("tva", produit="baie", client="Gaudin", batiment=None))
    assert "2 devis de Gaudin" in reponse["reponse"]
    assert "TVA à 5,5 %" in reponse["reponse"]                         # le graphe relie devis, note et règle
