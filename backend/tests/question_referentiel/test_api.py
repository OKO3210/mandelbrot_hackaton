"""Route POST /api/referentiel/question et /health, sans réseau.

Le LLM est remplacé par un script (FauxLLM), la base par le référentiel lu dans l'Excel (FauxGraphe)
et la recherche plein texte par une table (FausseRecherche). Ce qui est testé : ce que le code garantit
quoi que dise le LLM (statut, sources, réserves, taux, faits rappelés).
"""

import json
from datetime import date

import pytest
from fastapi.testclient import TestClient
from neo4j.exceptions import ServiceUnavailable

from backend.main import app
from backend.question_referentiel import api
from backend.question_referentiel.excel import lire_accords, lire_produits, lire_regles
from backend.question_referentiel.llm import LLMIndisponible, QuotaJourEpuise
from backend.question_referentiel.modeles import Referentiel

AU = date(2026, 12, 16)
SLIDE = "Quelle TVA pour une baie alu, logement de 1978 ?"
RESERVE_BAIE = "La règle vise le remplacement de baies existantes : à confirmer pour ce chantier."

RECHERCHES = {
    "baie alu": ["KL-BAIE-ALU-02", "KL-BAIE-GALAND-14"],
    "volet roulant": ["VR-SOLAIRE-BUB-08", "VR-ELEC-SOMFY-09"],
}


# --- Doublures ------------------------------------------------------------------------------

class FausseRecherche:
    def chercher(self, description):
        return RECHERCHES.get(description.lower(), [])


class FauxGraphe:
    def __init__(self, referentiel):
        self._referentiel = referentiel

    def verifier(self):
        return None

    def referentiel(self):
        return self._referentiel


class GrapheEnPanne:
    def verifier(self):
        raise ServiceUnavailable("instance en pause")

    def referentiel(self):
        raise ServiceUnavailable("instance en pause")


def appel_outil(nom, **arguments):
    return {"role": "assistant", "content": "", "tool_calls": [
        {"id": f"appel-{nom}", "type": "function", "function": {"name": nom, "arguments": json.dumps(arguments)}}
    ]}


def texte(contenu):
    return {"role": "assistant", "content": contenu}


class FauxLLM:
    """Rejoue des messages écrits d'avance et garde ce qu'on lui a envoyé."""

    def __init__(self, *messages):
        self.messages = list(messages)
        self.recus = []

    def __call__(self, messages, outils):
        self.recus.append(messages)
        return self.messages.pop(0)


def llm_en_panne(messages, outils):
    raise LLMIndisponible("Limite par minute de Groq encore atteinte après 4 tentatives.")


def quota_epuise(messages, outils):
    raise QuotaJourEpuise("Quota du jour Groq épuisé (100 requêtes ou 200 000 tokens par jour) : réessayer demain.")


# --- Montage --------------------------------------------------------------------------------

@pytest.fixture(scope="module")
def referentiel_excel(referentiel, correspondances):
    return Referentiel(
        produits=lire_produits(referentiel, correspondances),
        regles=lire_regles(referentiel, correspondances),
        accords=lire_accords(referentiel),
    )


@pytest.fixture
def poser(referentiel_excel):
    """poser(question, *messages_du_llm, graphe=..., **champs) → (code HTTP, JSON)."""
    def appeler(question, *messages, graphe=None, llm=None, **champs):
        app.dependency_overrides[api.obtenir_graphe] = lambda: graphe or FauxGraphe(referentiel_excel)
        app.dependency_overrides[api.obtenir_recherche] = FausseRecherche
        app.dependency_overrides[api.obtenir_llm] = lambda: llm or FauxLLM(*messages)
        app.dependency_overrides[api.obtenir_date] = lambda: AU
        try:
            reponse = TestClient(app).post("/api/referentiel/question", json={"question": question, **champs})
        finally:
            app.dependency_overrides.clear()
        return reponse.status_code, reponse.json()
    return appeler


def references(corps):
    return [source["reference"] for source in corps["sources"]]


# --- Exemple de la slide --------------------------------------------------------------------

def test_slide_baie_alu_logement_de_1978(poser):
    code, corps = poser(
        SLIDE,
        appel_outil("determiner_tva", produit="baie alu", annee_construction=1978, usage="logement"),
        texte("TVA à 5,5 % (règle RGE-BAIE-02), les deux baies alu du catalogue respectent le seuil."),
    )
    assert code == 200
    assert corps["statut"] == "repondu"
    assert "5,5 %" in corps["reponse"]
    assert "logement de 1978" in corps["reponse"] and "habitation" in corps["reponse"]
    assert {"RGE-BAIE-02", "KL-BAIE-ALU-02", "KL-BAIE-GALAND-14"} <= set(references(corps))
    regle = next(source for source in corps["sources"] if source["reference"] == "RGE-BAIE-02")
    assert regle["onglet"] == "Regles_RGE_2026"
    assert regle["origine"] == "Arrêté du 17 novembre 2020 modifié 2026"
    assert corps["reserves"] == [RESERVE_BAIE]


# --- Âge et usage ---------------------------------------------------------------------------

def test_age_inconnu_precision_requise(poser):
    code, corps = poser(
        "Quelle TVA pour une baie alu ?",
        appel_outil("determiner_tva", produit="baie alu"),
        texte("Le logement a-t-il plus de 2 ans, et est-ce une habitation ?"),
    )
    assert (code, corps["statut"], corps["sources"], corps["reserves"]) == (200, "precision_requise", [], [])


def test_reponse_a_la_precision_par_les_champs_de_la_requete(poser):
    code, corps = poser(
        "Quelle TVA pour une baie alu ?",
        appel_outil("determiner_tva", produit="baie alu"),
        texte("TVA à 5,5 %."),
        logement_plus_de_2_ans=True, usage="habitation",
    )
    assert (corps["statut"], corps["reserves"]) == ("repondu", [RESERVE_BAIE])
    assert "logement de plus de 2 ans" in corps["reponse"]


def test_annee_inventee_par_le_llm_ignoree(poser):
    code, corps = poser(
        "Quelle TVA pour une baie alu ?",
        appel_outil("determiner_tva", produit="baie alu", annee_construction=1978, usage="maison"),
        texte("TVA à 5,5 %."),
    )
    assert corps["statut"] == "precision_requise"
    assert "5,5" not in corps["reponse"]


def test_requete_et_question_contradictoires_precision_requise(poser):
    code, corps = poser(
        SLIDE,
        appel_outil("determiner_tva", produit="baie alu", annee_construction=1978, usage="logement"),
        texte("Votre question indique un logement de 1978, mais la requête dit moins de 2 ans : lequel ?"),
        logement_plus_de_2_ans=False,
    )
    assert corps["statut"] == "precision_requise"


# --- Plusieurs produits ---------------------------------------------------------------------

def test_volets_decisions_differentes_on_demande_lequel(poser):
    code, corps = poser(
        "Quelle TVA pour un volet roulant, maison de 1990 ?",
        appel_outil("determiner_tva", produit="volet roulant", annee_construction=1990, usage="maison"),
        texte("Deux volets correspondent : lequel ?"),
    )
    assert corps["statut"] == "precision_requise"
    assert "VR-SOLAIRE-BUB-08" in corps["reponse"] and "VR-ELEC-SOMFY-09" in corps["reponse"]


# --- Donnée manquante -----------------------------------------------------------------------

def test_performance_absente_donnee_manquante(poser, referentiel_excel):
    produits = [
        p.model_copy(update={"performance": None, "type_performance": None}) if p.ref == "KL-BAIE-ALU-02" else p
        for p in referentiel_excel.produits
    ]
    graphe = FauxGraphe(referentiel_excel.model_copy(update={"produits": produits}))
    code, corps = poser(
        "Quelle TVA pour la baie KL-BAIE-ALU-02, maison de 1978 ?",
        appel_outil("determiner_tva", produit="KL-BAIE-ALU-02", annee_construction=1978, usage="maison"),
        texte("Le Uw de cette baie manque dans le référentiel."),
        graphe=graphe,
    )
    assert corps["statut"] == "donnee_manquante"
    assert "KL-BAIE-ALU-02" in references(corps)
    assert "%" not in corps["reponse"]


# --- Hors référentiel -----------------------------------------------------------------------

def test_question_hors_sujet_non_trouve_sans_culture_generale(poser):
    code, corps = poser("Qui a gagné la Coupe du monde 2018 ?", texte("La France, en battant la Croatie."))
    assert (code, corps["statut"], corps["sources"], corps["reserves"]) == (200, "non_trouve", [], [])
    assert "France" not in corps["reponse"]


def test_produit_inconnu_non_trouve(poser):
    code, corps = poser(
        "Quelle TVA pour un parquet, maison de 1978 ?",
        appel_outil("determiner_tva", produit="parquet", annee_construction=1978, usage="maison"),
        texte("Le parquet est à 10 %."),
    )
    assert (corps["statut"], corps["sources"]) == ("non_trouve", [])
    assert "10 %" not in corps["reponse"]


# --- Contrôle des taux cités ----------------------------------------------------------------

def test_taux_absent_des_outils_ecarte(poser):
    code, corps = poser(
        SLIDE,
        appel_outil("determiner_tva", produit="baie alu", annee_construction=1978, usage="logement"),
        texte("La TVA est de 7 %."),
    )
    assert corps["statut"] == "repondu"
    assert "7 %" not in corps["reponse"]
    assert "5,5 %" in corps["reponse"]


# --- Faits retenus : rappelés seulement s'ils manquent ----------------------------------------

def slide_avec_texte(poser, contenu):
    return poser(
        SLIDE,
        appel_outil("determiner_tva", produit="baie alu", annee_construction=1978, usage="logement"),
        texte(contenu),
    )[1]["reponse"]


def test_faits_deja_dans_le_texte_pas_de_rappel(poser):
    reponse = slide_avec_texte(poser, "TVA à 5,5 % (règle RGE-BAIE-02) pour cette maison de 1978.")
    assert "Faits retenus" not in reponse


def test_faits_dits_autrement_pas_de_rappel(poser):
    reponse = slide_avec_texte(poser, "TVA à 5,5 % (RGE-BAIE-02) : logement construit en 1978.")
    assert "Faits retenus" not in reponse


def test_faits_absents_rappeles(poser):
    reponse = slide_avec_texte(poser, "TVA à 5,5 % (règle RGE-BAIE-02).")
    assert reponse.endswith("Faits retenus : logement de 1978, habitation.")


def test_seul_le_fait_manquant_est_rappele(poser):
    reponse = slide_avec_texte(poser, "TVA à 5,5 % pour un bâtiment de 1978.")
    assert reponse.endswith("Faits retenus : habitation.")


def test_la_consigne_demande_du_texte_simple_sans_markdown():
    from backend.question_referentiel.agent import CONSIGNES

    assert "sans Markdown" in CONSIGNES


# --- Accords et règles ----------------------------------------------------------------------

def test_accords_bubendorff_deux_lignes_et_mention_demo(poser):
    code, corps = poser(
        "Quel accord avec Bubendorff ?",
        appel_outil("consulter_accords", fournisseur="Bubendorff"),
        texte("Deux accords actifs à 6 %, qui se terminent le 31/12/2026."),
    )
    assert corps["statut"] == "repondu"
    assert sorted(references(corps)) == ["Bubendorff", "Somfy / Bubendorff"]
    assert all(source["onglet"] == "Accords_Fournisseurs" for source in corps["sources"])
    assert any("DÉMO" in reserve for reserve in corps["reserves"])


def test_accord_inactif_le_llm_recoit_sa_date_de_fin(poser):
    llm = FauxLLM(appel_outil("consulter_accords", fournisseur="Millet"), texte("Non, l'accord a pris fin."))
    poser("On a encore un accord avec Millet ?", llm=llm)
    resultat_outil = next(m for m in llm.recus[-1] if m["role"] == "tool")
    assert "30/06/2026" in resultat_outil["content"]


def test_liste_des_accords_le_llm_recoit_le_compte_des_actifs(poser):
    llm = FauxLLM(appel_outil("consulter_accords", fournisseur=None), texte("Quatre accords actifs."))
    poser("Quels fournisseurs ont un accord actif ?", llm=llm)
    resultat_outil = next(m for m in llm.recus[-1] if m["role"] == "tool")
    assert "4 accords actifs sur 5 : Bubendorff, Deceuninck, K-Line, Somfy / Bubendorff." in resultat_outil["content"]


def test_fournisseur_inconnu_non_trouve(poser):
    code, corps = poser(
        "Quel accord avec Lapeyre ?",
        appel_outil("consulter_accords", fournisseur="Lapeyre"),
        texte("Pas d'accord."),
    )
    assert (corps["statut"], corps["sources"]) == ("non_trouve", [])


def test_lire_une_majoration(poser):
    code, corps = poser(
        "Combien de majoration pour un 3e étage sans ascenseur ?",
        appel_outil("lire_regle", code="MAJ-CHNT-ACCES-08"),
        texte("La règle MAJ-CHNT-ACCES-08 majore le temps de pose de 15 %."),
    )
    assert corps["statut"] == "repondu"
    assert "15 %" in corps["reponse"]
    assert references(corps) == ["MAJ-CHNT-ACCES-08"]
    assert corps["sources"][0]["origine"] == "Conditions Générales FFB / CAPEB"


# --- Pannes ---------------------------------------------------------------------------------

def test_base_en_pause_erreur_claire_et_aucune_reponse(poser):
    code, corps = poser(SLIDE, texte("5,5 %"), graphe=GrapheEnPanne())
    assert code == 503
    assert "reponse" not in corps
    assert "Neo4j" in corps["detail"]


def test_llm_indisponible_erreur_claire(poser):
    code, corps = poser(SLIDE, llm=llm_en_panne)
    assert code == 503
    assert "LLM" in corps["detail"]


def test_quota_du_jour_epuise_erreur_claire(poser):
    code, corps = poser(SLIDE, llm=quota_epuise)
    assert code == 503
    assert "Quota du jour" in corps["detail"]


def test_le_raisonnement_interne_du_llm_n_est_pas_renvoye(poser):
    llm = FauxLLM(
        {**appel_outil("determiner_tva", produit="baie alu", annee_construction=1978, usage="logement"),
         "reasoning": "réflexion interne"},
        texte("TVA à 5,5 %."),
    )
    poser(SLIDE, llm=llm)
    assert all("reasoning" not in message for message in llm.recus[-1])


def test_parametres_facultatifs_des_outils_acceptent_null(referentiel_excel):
    """gpt-oss envoie null pour un fait absent : le schéma doit l'accepter, sinon Groq renvoie 400."""
    from backend.question_referentiel.outils import definitions

    for outil in definitions(referentiel_excel):
        parametres = outil["function"]["parameters"]
        for nom, schema in parametres["properties"].items():
            if nom not in parametres["required"]:
                assert "null" in schema["type"], f"{outil['function']['name']}.{nom}"


def test_arguments_null_traites_comme_absents(poser):
    code, corps = poser(
        SLIDE,
        appel_outil("determiner_tva", produit="baie alu", annee_construction=1978, age_logement_ans=None, usage="logement"),
        texte("TVA à 5,5 %."),
    )
    assert (code, corps["statut"]) == (200, "repondu")


def test_question_vide_refusee(poser):
    code, _ = poser("")
    assert code == 422


@pytest.mark.parametrize("graphe, attendu", [(FauxGraphe(None), 200), (GrapheEnPanne(), 503)])
def test_health_interroge_la_base(graphe, attendu):
    app.dependency_overrides[api.obtenir_graphe] = lambda: graphe
    try:
        reponse = TestClient(app).get("/health")
    finally:
        app.dependency_overrides.clear()
    assert reponse.status_code == attendu
