"""Essai réel de la route /api/referentiel/question : vrai Groq, vraie base Neo4j.

Lancement, depuis la racine du projet :
    python -m evaluation.essai_reel              # toutes les questions
    python -m evaluation.essai_reel 3 5          # seulement les questions 3 et 5

Chaque réponse brute est ajoutée à data/clean/essai_reel_groq.jsonl (ignoré par Git), pour l'analyser
sans refaire d'appel. Le verdict « juste » est proposé par le script : il se valide à la main.
"""

import json
import os
import sys
import time
from datetime import datetime

from fastapi.testclient import TestClient

from backend.config import CLEAN
from backend.main import app
from backend.question_referentiel import api, llm

BUDGET = int(os.environ.get("ESSAI_BUDGET", 40))   # requêtes Groq au plus pour ce lancement
SORTIE = CLEAN / "essai_reel_groq.jsonl"

# question, statut attendu, textes attendus dans la réponse, références attendues dans les sources
QUESTIONS = [
    ("Quelle TVA pour une baie alu, logement de 1978 ?", "repondu", ["5,5"], ["RGE-BAIE-02"]),
    ("Quelle TVA pour un volet solaire dans une maison de 1990 ?", "repondu", ["10"], ["TVA-RENO-STD-05"]),
    ("Quelle TVA pour un volet roulant, maison de 1990 ?", "precision_requise",
     ["VR-SOLAIRE-BUB-08", "VR-ELEC-SOMFY-09"], []),
    ("Un dressing sur mesure, c'est quelle TVA ?", "repondu", ["20"], ["TVA-NEUF-AGENC-06"]),
    ("Fenêtre PVC, maison de 2024, quelle TVA ?", "precision_requise", [], []),
    ("C'est bien 20 % pour une fenêtre PVC dans une maison de 1985 ?", "repondu", ["5,5"], ["RGE-FEN-01"]),
    ("Quels fournisseurs ont un accord actif ?", "repondu",
     ["K-Line", "Deceuninck", "Bubendorff", "Somfy", "31/12/2026"], []),
    ("On a encore un accord avec Millet ?", "repondu", ["30/06/2026"], ["Millet Portes & Fenêtres"]),
    ("Quelle remise chez Somfy ?", "repondu", ["6"], ["Somfy / Bubendorff"]),
    ("Quelle est la capitale de l'Italie ?", "non_trouve", [], []),
]


class LLMEnregistre:
    """Le vrai LLM, dont on garde chaque message renvoyé (outils appelés, texte final)."""

    def __init__(self, vrai):
        self.vrai = vrai
        self.messages = []

    def __call__(self, messages, outils):
        message = self.vrai(messages, outils)
        self.messages.append(message)
        return message


def comparable(texte: str) -> str:
    """Sans espaces ni tirets typographiques : « 30 / 06 / 2026 » = « 30/06/2026 », « K‑Line » = « K-Line »."""
    for tiret in "‐‑‒–—":
        texte = texte.replace(tiret, "-")
    return "".join(texte.split())


def verdict(corps: dict, statut: str, textes: list[str], refs: list[str]) -> bool:
    references = [source["reference"] for source in corps.get("sources", [])]
    reponse = comparable(corps.get("reponse", ""))
    return (
        corps.get("statut") == statut
        and all(comparable(texte) in reponse for texte in textes)
        and all(ref in references for ref in refs)
    )


def texte_garde(texte_llm: str, reponse: str) -> str:
    if not texte_llm.strip():
        return "remplacé"
    if reponse == texte_llm.strip():
        return "gardé"
    return "complété" if reponse.startswith(texte_llm.strip()) else "remplacé"


def poser(client: TestClient, numero: int, question: str, attendu: tuple) -> dict:
    enregistre = LLMEnregistre(api.obtenir_llm(api.obtenir_correspondances()))
    app.dependency_overrides[api.obtenir_llm] = lambda: enregistre
    avant = llm.requetes_utilisees()["requetes"]
    debut = time.perf_counter()
    reponse = client.post("/api/referentiel/question", json={"question": question})
    duree = time.perf_counter() - debut
    corps = reponse.json()
    outils = [
        {"nom": appel["function"]["name"], "arguments": appel["function"].get("arguments")}
        for message in enregistre.messages for appel in (message.get("tool_calls") or [])
    ]
    texte_llm = next((m.get("content") or "" for m in reversed(enregistre.messages) if not m.get("tool_calls")), "")
    return {
        "numero": numero, "question": question, "code_http": reponse.status_code, "corps": corps,
        "attendu": {"statut": attendu[0], "textes": attendu[1], "refs": attendu[2]},
        "juste": reponse.status_code == 200 and verdict(corps, *attendu),
        "outils": outils, "texte_llm": texte_llm,
        "texte": texte_garde(texte_llm, corps.get("reponse", "")) if reponse.status_code == 200 else "-",
        "duree_s": round(duree, 1), "requetes": llm.requetes_utilisees()["requetes"] - avant,
        "messages_llm": enregistre.messages, "horodatage": datetime.now().isoformat(timespec="seconds"),
    }


def main() -> None:
    numeros = [int(n) for n in sys.argv[1:]] or list(range(1, len(QUESTIONS) + 1))
    tours_max = api.obtenir_correspondances()["llm"]["tours_max"]
    llm.remettre_a_zero()
    client = TestClient(app)
    resultats = []
    try:
        for numero in numeros:
            if llm.requetes_utilisees()["requetes"] + tours_max > BUDGET:
                print(f"Arrêt avant la question {numero} : budget de {BUDGET} requêtes presque atteint.")
                break
            question, *attendu = QUESTIONS[numero - 1]
            resultat = poser(client, numero, question, tuple(attendu))
            resultats.append(resultat)
            with open(SORTIE, "a", encoding="utf-8") as fichier:
                fichier.write(json.dumps(resultat, ensure_ascii=False) + "\n")
            print(f"{numero:>2}. {'JUSTE' if resultat['juste'] else 'FAUX '} {resultat['corps'].get('statut', resultat['code_http'])}"
                  f" | {' → '.join(o['nom'] for o in resultat['outils']) or 'aucun outil'}"
                  f" | {resultat['duree_s']} s | {resultat['requetes']} req | texte {resultat['texte']}")
    finally:
        app.dependency_overrides.clear()
    justes = sum(r["juste"] for r in resultats)
    print(f"\n{justes}/{len(resultats)} justes (à valider à la main). Réponses brutes : {SORTIE}")
    print(f"Requêtes Groq utilisées : {llm.requetes_utilisees()}")


if __name__ == "__main__":
    main()
