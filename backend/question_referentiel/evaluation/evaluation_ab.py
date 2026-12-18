"""Évaluation A/B, une seule passe, sur backend/question_referentiel/evaluation/questions.csv (écrit et modifié par l'équipe seulement).

A : le référentiel entier dans le prompt, sans outil.
B : le module « Question au référentiel » (graphe, outils, garde-fous).
Même modèle Groq, même date du jour, même consigne de citer la source et de dire quand l'information
manque. A reçoit une consigne soignée : les mêmes règles métier que celles codées dans B, en texte.

Lancement, depuis la racine du projet :
    python -m backend.question_referentiel.evaluation.evaluation_ab

Chaque réponse brute est enregistrée dans data/clean/evaluation_ab.jsonl (ignoré par Git). Une
question déjà posée à une version n'est jamais reposée : sa réponse enregistrée est reprise.
Le verdict (oui / non / ?) est proposé par le script et se valide à la main.
"""

import csv
import json
import os
import re
import sys
import time
from datetime import date
from pathlib import Path

from fastapi.testclient import TestClient

from backend.config import CLEAN
from backend.main import app
from backend.question_referentiel.orchestration import client_llm as llm, routes_api as api
from backend.question_referentiel.regles_metier.tva_et_accords import normaliser
from backend.question_referentiel.ingestion.referentiel_excel import ONGLET_ACCORDS, ONGLET_PRODUITS, ONGLET_REGLES
from backend.question_referentiel.modeles import Referentiel
from backend.question_referentiel.regles_metier.tva_et_accords import nombre_fr

QUESTIONS = Path(__file__).parent / "questions.csv"
SORTIE = CLEAN / "evaluation_ab.jsonl"
BUDGET = int(os.environ.get("ESSAI_BUDGET", 40))      # requêtes Groq au plus pour ce lancement
POURCENT = re.compile(r"(\d+(?:[.,]\d+)?)\s*%")


def comparable(texte: str) -> str:
    """Sans casse ni accents, tirets typographiques ramenés au tiret simple."""
    for tiret in "‐‑‒–—":
        texte = texte.replace(tiret, "-")
    return normaliser(texte)


# --- Version A : consigne et référentiel en texte -------------------------------------------

def referentiel_en_texte(referentiel: Referentiel) -> str:
    lignes = [f"## {ONGLET_PRODUITS}", "ref | catégorie | fournisseur | désignation | dimensions | performance | source"]
    for p in referentiel.produits:
        mesure = f"{p.type_performance} {nombre_fr(p.performance)}" if p.performance is not None else "-"
        lignes.append(f"{p.ref} | {p.categorie} | {p.fournisseur} | {p.designation} | {p.dimensions} | {mesure} "
                      f"| {p.source_catalogue}")
    lignes += ["", f"## {ONGLET_REGLES}", "code | condition | taux TVA | majoration pose | mention | source"]
    for r in referentiel.regles:
        taux = f"{nombre_fr(r.taux_tva)} %" if r.taux_tva is not None else "-"
        lignes.append(f"{r.code} | {r.condition} | {taux} | {nombre_fr(r.majoration_pose_pct or 0)} % "
                      f"| {r.mention_obligatoire} | {r.source_reglementaire}")
    lignes += ["", f"## {ONGLET_ACCORDS}", "fournisseur | accord actif | remise | date de fin | note"]
    for a in referentiel.accords:
        fin = f"{a.date_fin:%d/%m/%Y}" if a.date_fin else "-"
        lignes.append(f"{a.fournisseur} | {'Oui' if a.actif_declare else 'Non'} | {nombre_fr(a.remise_pct or 0)} % "
                      f"| {fin} | {a.note}")
    return "\n".join(lignes)


def consigne_a(referentiel: Referentiel, correspondances: dict, au: date) -> str:
    """Les règles métier que B applique en code, écrites en texte pour A (mêmes données, même config)."""
    seuils = "; ".join(
        f"{', '.join(r.categories)} → {r.code} ({r.operateur} {nombre_fr(r.seuil)})"
        for r in referentiel.regles if r.type == "eligibilite_rge"
    )
    mesures = "; ".join(f"{nom} : {c['type_performance']}" for nom, c in correspondances["categories"].items()
                        if c.get("type_performance"))
    reserves = "; ".join(f"{code} : {' / '.join(c['reserves'])}" for code, c in correspondances["regles"].items()
                         if c.get("reserves"))
    tva = correspondances["tva"]
    taux = {r.code: f"{nombre_fr(r.taux_tva)} %" for r in referentiel.regles if r.taux_tva is not None}
    normal, renovation = tva["regle_taux_normal"], tva["regle_renovation"]
    taux_rge = " ou ".join(sorted({taux[r.code] for r in referentiel.regles if r.type == "eligibilite_rge"}))
    return f"""Tu es le copilote de Bruno, menuisier RGE. Tu réponds uniquement à partir du référentiel \
des Ateliers Michel donné plus bas (trois onglets d'un fichier Excel). Date du jour : {au:%d/%m/%Y}.

Règles de réponse :
- N'utilise que ce référentiel. Si l'information n'y est pas, dis-le (statut "non_trouve"), sans \
réponse de culture générale.
- Cite tes sources : code de règle, référence produit ou fournisseur, et l'onglet d'origine.
- Taux de TVA, dans cet ordre :
  1. agencement sur mesure : {taux[normal]} ({normal}), quel que soit le logement ;
  2. local professionnel, ou logement achevé depuis 2 ans ou moins : {taux[normal]} ({normal}) ;
  3. âge du logement ou usage inconnu : ne donne pas de taux, demande la précision (statut "precision_requise") ;
  4. habitation de plus de 2 ans, produit qui respecte le seuil de la règle RGE de sa catégorie : {taux_rge}, \
avec le code de cette règle ;
  5. habitation de plus de 2 ans, seuil non respecté : {taux[renovation]} ({renovation}).
- Catégories, règles RGE et seuils : {seuils}. La colonne de performance contient selon la catégorie : \
{mesures}. Un seuil « > » est strict.
- Âge : écart d'au moins 3 ans entre l'année du jour et l'année de construction = plus de 2 ans ; écart \
de 0 ou 1 = 2 ans ou moins ; écart de 2 = demande une précision. Maison, appartement, logement = habitation.
- Les règles MAJ-CHNT concernent le temps de pose, jamais la TVA.
- Si plusieurs produits correspondent et que leurs taux diffèrent, demande lequel.
- Un accord est actif si « accord actif » vaut Oui et que la date de fin n'est pas dépassée. Signale \
ceux qui finissent dans les {correspondances['jours_alerte_expiration']} jours. Les accords sont des \
données de démonstration. {', '.join(correspondances['fabrication_interne'])} est une fabrication \
interne, sans accord.
- Signale en réserve les conditions que le référentiel ne permet pas de vérifier : {reserves}.
- Si une donnée nécessaire manque dans le référentiel, dis-le (statut "donnee_manquante").

Réponds uniquement par un objet JSON :
{{"reponse": "texte en français simple, deux ou trois phrases, sans Markdown",
  "statut": "repondu" | "precision_requise" | "donnee_manquante" | "non_trouve",
  "sources": [{{"reference": "...", "onglet": "..."}}],
  "reserves": ["..."]}}

Référentiel :
{referentiel_en_texte(referentiel)}"""


def lire_json(texte: str) -> dict:
    trouve = re.search(r"\{.*\}", texte or "", re.DOTALL)
    try:
        return json.loads(trouve.group()) if trouve else {}
    except json.JSONDecodeError:
        return {}


def poser_a(question: str, consigne: str, appeler) -> dict:
    message = appeler([{"role": "system", "content": consigne}, {"role": "user", "content": question}], [])
    brut = message.get("content") or ""
    corps = lire_json(brut)
    return {
        "reponse": corps.get("reponse", brut), "statut": corps.get("statut"),
        "sources": corps.get("sources") or [], "reserves": corps.get("reserves") or [], "brut": brut,
    }


def poser_b(question: str, client: TestClient) -> dict:
    reponse = client.post("/api/referentiel/question", json={"question": question})
    return reponse.json() | {"code_http": reponse.status_code}


# --- Verdicts proposés ----------------------------------------------------------------------

def verdict_reponse(attendue: str, resultat: dict) -> str:
    """oui / non / ? : taux attendus présents, ou statut attendu quand la réponse est un refus ou une question."""
    norme = comparable(attendue)
    if "non trouve" in norme or "pas dans le referentiel" in norme or "non_trouve" in norme:
        return "oui" if resultat.get("statut") == "non_trouve" else "non"
    if "precision" in norme:
        return "oui" if resultat.get("statut") == "precision_requise" else "non"
    taux = {round(float(t.replace(",", ".")), 4) for t in POURCENT.findall(attendue)}
    if not taux:
        return "?"
    cites = {round(float(t.replace(",", ".")), 4) for t in POURCENT.findall(resultat.get("reponse") or "")}
    return "oui" if taux <= cites else "non"


def verdict_source(attendue: str, resultat: dict) -> str:
    attendues = [s.strip() for s in re.split(r"[;,]", attendue or "") if s.strip()]
    cites = " ".join(
        [str(s.get("reference", "")) for s in resultat.get("sources") or [] if isinstance(s, dict)]
        + [resultat.get("reponse") or ""]
    )
    if not attendues:
        return "oui" if not resultat.get("sources") else "?"
    return "oui" if all(comparable(s) in comparable(cites) for s in attendues) else "non"


# --- Déroulé --------------------------------------------------------------------------------

def lire_questions() -> list[dict]:
    with open(QUESTIONS, encoding="utf-8-sig", newline="") as fichier:
        dialecte = csv.Sniffer().sniff(fichier.read(4096), delimiters=",;")
        fichier.seek(0)
        lignes = list(csv.DictReader(fichier, dialect=dialecte))
    colonnes = {comparable(nom).replace(" ", "_"): nom for nom in lignes[0]} if lignes else {}
    manquantes = {"question", "reponse_attendue", "source_attendue"} - set(colonnes)
    if manquantes:
        sys.exit(f"Colonnes absentes de {QUESTIONS.name} : {', '.join(sorted(manquantes))}")
    return [{cle: (ligne[nom] or "").strip() for cle, nom in colonnes.items()} for ligne in lignes]


def deja_posees() -> dict:
    if not SORTIE.exists():
        return {}
    with open(SORTIE, encoding="utf-8") as fichier:
        return {(r["version"], r["question"]): r for r in map(json.loads, fichier)}


def main() -> None:
    if not QUESTIONS.exists():
        sys.exit(f"{QUESTIONS} absent : rien à évaluer.")
    questions = lire_questions()
    au = date.today()
    correspondances = api.obtenir_correspondances()
    appeler = api.obtenir_llm(correspondances)
    referentiel = api.graphe_partage().referentiel()
    consigne = consigne_a(referentiel, correspondances, au)
    enregistrees = deja_posees()

    app.dependency_overrides[api.obtenir_date] = lambda: au
    client = TestClient(app)
    llm.remettre_a_zero()
    lignes = []
    try:
        for numero, q in enumerate(questions, 1):
            for version, cout_max in (("A", 1), ("B", 1)):          # une requête par question et par version
                cle = (version, q["question"])
                if cle not in enregistrees:
                    if llm.requetes_utilisees()["requetes"] + cout_max > BUDGET:
                        print(f"Arrêt : le budget de {BUDGET} requêtes serait dépassé (question {numero}, {version}).")
                        raise StopIteration
                    avant = llm.requetes_utilisees()
                    debut = time.perf_counter()
                    resultat = poser_a(q["question"], consigne, appeler) if version == "A" else poser_b(q["question"], client)
                    apres = llm.requetes_utilisees()
                    enregistrees[cle] = {
                        "version": version, "numero": numero, "question": q["question"], "date_du_jour": au.isoformat(),
                        "reponse_attendue": q["reponse_attendue"], "source_attendue": q["source_attendue"],
                        "resultat": resultat, "duree_s": round(time.perf_counter() - debut, 1),
                        "requetes": apres["requetes"] - avant["requetes"], "tokens": apres["tokens"] - avant["tokens"],
                    }
                    with open(SORTIE, "a", encoding="utf-8") as fichier:
                        fichier.write(json.dumps(enregistrees[cle], ensure_ascii=False) + "\n")
                lignes.append(enregistrees[cle])
    except StopIteration:
        pass
    finally:
        app.dependency_overrides.clear()

    print("| # | Version | Statut | Réponse juste | Source juste | Réserve signalée | Temps | Requêtes | Tokens |")
    print("|---|---|---|---|---|---|---|---|---|")
    for r in lignes:
        res = r["resultat"]
        print(f"| {r['numero']} | {r['version']} | {res.get('statut')} | {verdict_reponse(r['reponse_attendue'], res)} "
              f"| {verdict_source(r['source_attendue'], res)} | {'oui' if res.get('reserves') else 'non'} "
              f"| {r['duree_s']} s | {r['requetes']} | {r['tokens']} |")
    print(f"\nVerdicts proposés, à valider à la main. Réponses brutes : {SORTIE}")
    print(f"Requêtes Groq utilisées : {llm.requetes_utilisees()}")


if __name__ == "__main__":
    main()
