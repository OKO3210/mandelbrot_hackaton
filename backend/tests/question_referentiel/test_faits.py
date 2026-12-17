"""Âge du logement et usage : le LLM extrait des faits bruts, le code conclut."""

from datetime import date

import pytest

from backend.question_referentiel.faits import resoudre_contexte

AU = date(2026, 12, 17)


@pytest.fixture
def contexte(correspondances):
    def appeler(question, annee=None, age=None, mot_usage=None, requete_logement=None, requete_usage=None):
        return resoudre_contexte(
            question, annee=annee, age=age, mot_usage=mot_usage,
            requete_logement=requete_logement, requete_usage=requete_usage,
            au=AU, correspondances=correspondances,
        )
    return appeler


# --- Année de construction : écart avec l'année en cours -----------------------------------

@pytest.mark.parametrize("annee, attendu", [
    (1978, True), (2023, True),         # 3 ans ou plus : plus de 2 ans
    (2024, None),                        # écart de 2 : on demande
    (2025, False), (2026, False),        # 0 ou 1 : 2 ans ou moins
])
def test_annee_de_construction(contexte, annee, attendu):
    resultat = contexte(f"TVA pour une baie alu, logement de {annee} ?", annee=annee)
    assert resultat.logement_plus_de_2_ans is attendu
    assert f"logement de {annee}" in resultat.faits


def test_annee_future_ignoree(contexte):
    resultat = contexte("logement de 2030", annee=2030)
    assert (resultat.logement_plus_de_2_ans, resultat.faits) == (None, [])


# --- Âge en années --------------------------------------------------------------------------

@pytest.mark.parametrize("age, attendu", [(15, True), (3, True), (2, None), (1, False), (0, False)])
def test_age_du_logement(contexte, age, attendu):
    resultat = contexte(f"une maison de {age} ans", age=age)
    assert resultat.logement_plus_de_2_ans is attendu
    assert f"logement de {age} ans" in resultat.faits


# --- Un fait absent de la question est ignoré -----------------------------------------------

def test_annee_absente_de_la_question_ignoree(contexte):
    resultat = contexte("Quelle TVA pour une baie alu ?", annee=1978)
    assert (resultat.logement_plus_de_2_ans, resultat.faits) == (None, [])


def test_annee_qui_n_est_qu_une_partie_d_un_nombre_ignoree(contexte):
    assert contexte("devis n°197812", annee=1978).logement_plus_de_2_ans is None


def test_age_absent_de_la_question_ignore(contexte):
    assert contexte("Quelle TVA pour une baie alu ?", age=30).logement_plus_de_2_ans is None


def test_mot_d_usage_absent_de_la_question_ignore(contexte):
    assert contexte("Quelle TVA pour une baie alu ?", mot_usage="maison").usage is None


def test_annee_et_age_contradictoires_on_demande(contexte):
    resultat = contexte("logement de 2025, il a 40 ans", annee=2025, age=40)
    assert resultat.logement_plus_de_2_ans is None
    assert resultat.conflits


# --- Usage ----------------------------------------------------------------------------------

@pytest.mark.parametrize("question, mot", [
    ("une maison de 1978", "maison"),
    ("un APPARTEMENT ancien", "appartement"),
    ("logement de 1978", "logement"),
    ("pour mon habitation", "habitation"),
])
def test_maison_appartement_logement_valent_habitation(contexte, question, mot):
    resultat = contexte(question, mot_usage=mot)
    assert resultat.usage == "habitation"
    assert "habitation" in resultat.faits


def test_local_professionnel(contexte):
    resultat = contexte("pour un local professionnel", mot_usage="local professionnel")
    assert resultat.usage == "professionnel"
    assert "local professionnel" in resultat.faits


def test_mot_d_usage_inconnu_ignore(contexte):
    assert contexte("pour un garage", mot_usage="garage").usage is None


# --- Les champs de la requête priment, une contradiction fait demander ----------------------

def test_champ_de_requete_seul(contexte):
    resultat = contexte("TVA baie alu ?", requete_logement=True, requete_usage="habitation")
    assert (resultat.logement_plus_de_2_ans, resultat.usage, resultat.conflits) == (True, "habitation", [])
    assert resultat.faits == ["logement de plus de 2 ans", "habitation"]


def test_champ_de_requete_et_question_d_accord(contexte):
    resultat = contexte("logement de 1978", annee=1978, mot_usage="logement", requete_logement=True)
    assert (resultat.logement_plus_de_2_ans, resultat.usage, resultat.conflits) == (True, "habitation", [])


def test_champ_de_requete_prime_sur_une_question_ambigue(contexte):
    resultat = contexte("logement de 2024", annee=2024, requete_logement=True)
    assert (resultat.logement_plus_de_2_ans, resultat.conflits) == (True, [])


def test_age_contradictoire_entre_requete_et_question(contexte):
    resultat = contexte("logement de 1978", annee=1978, requete_logement=False)
    assert resultat.logement_plus_de_2_ans is None
    assert len(resultat.conflits) == 1


def test_usage_contradictoire_entre_requete_et_question(contexte):
    resultat = contexte("une maison", mot_usage="maison", requete_usage="professionnel")
    assert resultat.usage is None
    assert len(resultat.conflits) == 1


def test_faits_dans_l_ordre_age_puis_usage(contexte):
    resultat = contexte("baie alu, logement de 1978", annee=1978, mot_usage="logement")
    assert resultat.faits == ["logement de 1978", "habitation"]
