"""Raccord de Woody au graphe : traduction des formats et bascule sur le moteur de secours."""

from datetime import date

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from backend.chatbot import api, raccord
from backend.pre_devis.tva import ContexteTva
from backend.question_referentiel.modeles import ReponseQuestion, Source

AUJOURD_HUI = date(2026, 12, 17)

app = FastAPI()
app.include_router(api.router)
client = TestClient(app)


@pytest.mark.parametrize(
    ("contexte", "attendu"),
    [
        (ContexteTva(annee_achevement=2020), True),
        (ContexteTva(annee_achevement=2024), None),           # fin 2024 ou début 2024 : on ne sait pas
        (ContexteTva(annee_achevement=2026), False),
        (ContexteTva(date_achevement=date(2024, 12, 1)), True),
        (ContexteTva(date_achevement=date(2025, 1, 10)), False),
        (ContexteTva(), None),
    ],
)
def test_plus_de_2_ans(contexte, attendu):
    assert raccord.plus_de_2_ans(contexte, AUJOURD_HUI) is attendu


def test_vers_harold_traduit_usage_et_reference():
    requete = raccord.vers_harold("TVA ?", "FEN-PVC-01", ContexteTva(usage_local="logement"), AUJOURD_HUI)
    assert requete.question == "TVA ? (référence FEN-PVC-01)"
    assert requete.usage == "habitation"
    assert requete.logement_plus_de_2_ans is None


def test_vers_harold_transmet_la_page():
    requete = raccord.vers_harold("Combien sont signés ?", None, ContexteTva(), AUJOURD_HUI, page="Devis")
    assert requete.page == "Devis"


def test_la_page_de_woody_arrive_au_graphe(monkeypatch):
    recues = []
    reponse = ReponseQuestion(reponse="30 devis signés.", statut="repondu",
                              sources=[Source(reference="D2026-001", onglet="Suivi des devis")], reserves=[])
    monkeypatch.setattr(raccord, "interroger_graphe", lambda requete, au: recues.append(requete) or reponse)
    corps = client.post("/api/woody/question", json={"texte": "Combien sont signés ?", "page": "Devis"}).json()
    assert recues[0].page == "Devis"
    assert corps["sources"] == ["Atelier · Suivi des devis · D2026-001"]


def test_reponse_du_graphe_traduite(monkeypatch):
    graphe = ReponseQuestion(
        reponse="TVA à 5,5 %.", statut="repondu",
        sources=[Source(reference="TVA-RENO-STD-05", onglet="Regles_RGE_2026", origine="CGI")],
        reserves=["Accord qui expire bientôt."],
    )
    monkeypatch.setattr(raccord, "interroger_graphe", lambda requete, au: graphe)
    corps = client.post("/api/woody/question", json={"texte": "TVA d'une fenêtre ?"}).json()
    assert corps["moteur"] == "graphe"
    assert corps["statut"] == "reponse"
    assert corps["texte"] == "TVA à 5,5 %."
    assert corps["sources"] == ["Référentiel · Regles_RGE_2026 · TVA-RENO-STD-05 · CGI"]
    assert corps["reserves"] == ["Accord qui expire bientôt."]


def test_precision_requise_devient_precision(monkeypatch):
    graphe = ReponseQuestion(reponse="Le logement a-t-il plus de 2 ans ?", statut="precision_requise",
                             sources=[], reserves=[])
    monkeypatch.setattr(raccord, "interroger_graphe", lambda requete, au: graphe)
    corps = client.post("/api/woody/question", json={"texte": "TVA ?"}).json()
    assert (corps["statut"], corps["moteur"]) == ("precision", "graphe")


def test_secours_quand_le_graphe_ne_repond_pas(monkeypatch):
    monkeypatch.setattr(raccord, "interroger_graphe", lambda requete, au: None)
    corps = client.post("/api/woody/question", json={"texte": "Bonjour Woody"}).json()
    assert corps["moteur"] == "secours"


def test_panne_du_graphe_donne_none(monkeypatch):
    def panne():
        raise RuntimeError("Variables d'environnement manquantes : NEO4J_URI")
    monkeypatch.setattr(raccord, "graphe_partage", panne)
    assert raccord.interroger_graphe(raccord.vers_harold("TVA ?", None, ContexteTva(), AUJOURD_HUI), AUJOURD_HUI) is None


def test_non_trouve_donne_none(monkeypatch):
    class FauxGraphe:
        def referentiel(self):
            return None
    monkeypatch.setattr(raccord, "graphe_partage", FauxGraphe)
    monkeypatch.setattr(raccord, "obtenir_correspondances", dict)
    monkeypatch.setattr(raccord, "obtenir_llm", lambda correspondances: None)
    monkeypatch.setattr(raccord, "repondre", lambda *a, **k: ReponseQuestion(
        reponse="Je ne trouve pas.", statut="non_trouve", sources=[], reserves=[]))
    assert raccord.interroger_graphe(raccord.vers_harold("Météo ?", None, ContexteTva(), AUJOURD_HUI), AUJOURD_HUI) is None
