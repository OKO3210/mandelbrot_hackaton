"""Woody explique une pose choisie dans le planning, sans graphe ni LLM."""

from fastapi import FastAPI
from fastapi.testclient import TestClient

from backend.chatbot import api, raccord

app = FastAPI()
app.include_router(api.router)
client = TestClient(app)

POSE = {"date_pose": "2026-11-03", "client": "Mme Pasquier", "ouvrage": "Baie coulissante alu 240",
        "equipe": "Kevin", "ville": "Avrillé", "heures_prevues": 12, "heures_reelles": 14, "note": "pluie"}
QUESTION = {"texte": "Pourquoi la pose chez Mme Pasquier a-t-elle dépassé ?", "page": "Planning de pose",
            "selection": {"type": "pose", "date_pose": "2026-11-03", "client": "Mme Pasquier",
                          "ouvrage": "Baie coulissante alu 240", "equipe": "Kevin", "ville": "Avrillé"}}


def test_la_pose_choisie_est_expliquee_depuis_la_base_locale(monkeypatch):
    monkeypatch.setattr(api, "planning", lambda: [POSE])
    monkeypatch.setattr(raccord, "interroger_graphe", lambda *a, **k: (_ for _ in ()).throw(AssertionError("graphe appelé")))
    reponse = client.post("/api/woody/question", json=QUESTION).json()
    assert reponse["moteur"] == "base_locale"
    assert reponse["statut"] == "reponse"
    assert "12 h prévues et 14 h réelles" in reponse["texte"]
    assert "(+16,7 %)" in reponse["texte"]
    assert "« pluie »" in reponse["texte"]


def test_une_pose_disparue_demande_de_la_reselectionner(monkeypatch):
    monkeypatch.setattr(api, "planning", list)
    reponse = client.post("/api/woody/question", json=QUESTION).json()
    assert reponse["statut"] == "precision"
    assert "plus dans le planning" in reponse["texte"]
