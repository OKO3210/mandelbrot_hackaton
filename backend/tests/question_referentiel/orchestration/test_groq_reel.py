"""Le seul test qui appelle réellement Groq (et Neo4j) : l'exemple de la slide, de bout en bout.

Lancer : pytest -m groq (2 à 4 requêtes sur le quota du jour). Exclu de la suite habituelle :
pytest -m "not groq".
"""

import pytest
from fastapi.testclient import TestClient

from backend.main import app
from backend.question_referentiel.orchestration import client_llm as llm

pytestmark = [pytest.mark.groq, pytest.mark.neo4j]


def test_slide_de_bout_en_bout():
    llm.remettre_a_zero()
    reponse = TestClient(app).post(
        "/api/referentiel/question", json={"question": "Quelle TVA pour une baie alu, logement de 1978 ?"}
    )
    print(f"\nRequêtes Groq utilisées : {llm.requetes_utilisees()}")
    assert reponse.status_code == 200, reponse.text
    corps = reponse.json()
    assert corps["statut"] == "repondu", corps
    assert "5,5" in corps["reponse"]
    assert "RGE-BAIE-02" in [source["reference"] for source in corps["sources"]]
    assert any("remplacement" in reserve for reserve in corps["reserves"])
