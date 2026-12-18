"""Faits tirés de la question : le LLM recopie des passages, le code vérifie et conclut.

- Bâtiment : une année n'est retenue que si elle est rattachée au bâtiment (« maison de 1978 »,
  « construit en 1978 », « extension de 2026 »), jamais « 1978 fenêtres » ni « devis de 2019 ».
- Date d'un accord : convertie par le code ; sans année, c'est la prochaine occurrence.
"""

from datetime import date

import pytest

from backend.question_referentiel.regles_metier.faits_question import date_demandee, resoudre_contexte

AU = date(2026, 12, 17)


@pytest.fixture
def contexte(correspondances):
    def appeler(question, batiment=(), mot_usage=None, requete_logement=None, requete_usage=None):
        return resoudre_contexte(
            question, passages=list(batiment), mot_usage=mot_usage,
            requete_logement=requete_logement, requete_usage=requete_usage,
            au=AU, correspondances=correspondances,
        )
    return appeler


# --- Année rattachée au bâtiment ------------------------------------------------------------

@pytest.mark.parametrize("passage, attendu", [
    ("maison de 1978", True), ("appartement de 2023", True),       # 3 ans ou plus
    ("logement de 2024", None),                                      # écart de 2 : on demande
    ("maison de 2025", False), ("extension de 2026", False),         # 0 ou 1
    ("maison construite en 1978", True), ("construit en 1978", True), ("datant de 1985", True),
])
def test_annee_rattachee_au_batiment(contexte, passage, attendu):
    assert contexte(f"Quelle TVA pour une fenêtre PVC, {passage} ?", batiment=[passage]).logement_plus_de_2_ans is attendu


@pytest.mark.parametrize("question, passage", [
    ("J'ai 1978 fenêtres PVC à poser, quelle TVA ?", "1978 fenêtres"),
    ("Une baie posée en 1995, quelle TVA ?", "posée en 1995"),
    ("Le devis de 2019 pour une fenêtre PVC, quelle TVA ?", "devis de 2019"),
])
def test_annee_qui_ne_designe_pas_un_batiment_ignoree(contexte, question, passage):
    resultat = contexte(question, batiment=[passage])
    assert (resultat.logement_plus_de_2_ans, resultat.faits, resultat.conflits) == (None, [], [])


@pytest.mark.parametrize("question, annee, attendu", [
    ("Quelle TVA pour une baie alu, logement de 1978 ?", "1978", True),
    ("Maison construite en 2025, quelle TVA ?", "2025", False),
])
def test_annee_seule_relue_dans_la_question(contexte, question, annee, attendu):
    """Le LLM recopie parfois l'année sans le bâtiment : le code la relit dans la question."""
    assert contexte(question, batiment=[annee]).logement_plus_de_2_ans is attendu


@pytest.mark.parametrize("question", [
    "J'ai 1978 fenêtres PVC à poser, quelle TVA ?",
    "J'ai 1978 fenêtres PVC à poser dans une maison, quelle TVA ?",
])
def test_annee_seule_sans_batiment_ignoree(contexte, question):
    resultat = contexte(question, batiment=["1978"])
    assert (resultat.logement_plus_de_2_ans, resultat.conflits) == (None, [])


def test_annee_seule_absente_de_la_question_ignoree(contexte):
    assert contexte("Quelle TVA pour une baie alu ?", batiment=["1978"]).logement_plus_de_2_ans is None


@pytest.mark.parametrize("question, passage, attendu", [
    ("visite Gaudin\nmaison 1978 -> tva réduite normalement", "maison 1978", True),
    ("appart 2025, fenêtre PVC", "appart 2025", False),
])
def test_annee_collee_au_batiment_style_note(contexte, question, passage, attendu):
    """Les notes de Bruno écrivent « maison 1978 », sans « de »."""
    assert contexte(question, batiment=[passage]).logement_plus_de_2_ans is attendu


def test_appart_vaut_habitation(contexte):
    assert contexte("Pasquier - appart 3e étage, 4 fenêtres pvc", mot_usage="appart").usage == "habitation"


@pytest.mark.parametrize("mot", ["bureau", "commerce", "boutique", "magasin", "local commercial"])
def test_usage_professionnel(contexte, mot):
    assert contexte(f"Une porte pour mon {mot}, quelle TVA ?", mot_usage=mot).usage == "professionnel"


def test_passage_absent_de_la_question_ignore(contexte):
    assert contexte("Quelle TVA pour une baie alu ?", batiment=["maison de 1978"]).logement_plus_de_2_ans is None


def test_annee_future_ignoree(contexte):
    assert contexte("une maison de 2030", batiment=["maison de 2030"]).logement_plus_de_2_ans is None


@pytest.mark.parametrize("age, attendu", [(15, True), (3, True), (2, None), (1, False)])
def test_age_du_batiment(contexte, age, attendu):
    passage = f"maison de {age} ans"
    assert contexte(f"une {passage}", batiment=[passage]).logement_plus_de_2_ans is attendu


def test_age_sans_batiment_ignore(contexte):
    assert contexte("une garantie de 10 ans", batiment=["garantie de 10 ans"]).logement_plus_de_2_ans is None


# --- Deux bâtiments différents : on demande lequel ------------------------------------------

def test_deux_annees_de_batiment_differentes_on_demande_laquelle(contexte):
    question = "Maison de 1985, mais je pose la fenêtre PVC dans l'extension de 2026. Quelle TVA ?"
    resultat = contexte(question, batiment=["Maison de 1985", "extension de 2026"], mot_usage="Maison")
    assert resultat.logement_plus_de_2_ans is None
    assert len(resultat.conflits) == 1
    assert "1985" in resultat.conflits[0] and "2026" in resultat.conflits[0]


def test_deux_annees_dans_un_seul_passage(contexte):
    question = "Maison de 1985 avec une extension de 2026, quelle TVA ?"
    resultat = contexte(question, batiment=["Maison de 1985 avec une extension de 2026"])
    assert resultat.logement_plus_de_2_ans is None and resultat.conflits


def test_meme_annee_citee_deux_fois_pas_de_conflit(contexte):
    question = "Maison de 1978, construite en 1978"
    resultat = contexte(question, batiment=["Maison de 1978", "construite en 1978"])
    assert (resultat.logement_plus_de_2_ans, resultat.conflits) == (True, [])


# --- Usage et libellé du fait ---------------------------------------------------------------

def test_usage_inconnu_on_ecrit_batiment(contexte):
    resultat = contexte("un bâtiment construit en 1980", batiment=["construit en 1980"])
    assert (resultat.usage, resultat.faits) == (None, ["bâtiment de 1980"])


def test_maison_vaut_habitation_et_logement(contexte):
    resultat = contexte("une maison de 1978", batiment=["maison de 1978"], mot_usage="maison")
    assert (resultat.usage, resultat.faits) == ("habitation", ["logement de 1978", "habitation"])


def test_le_nom_du_batiment_suffit_pour_l_usage(contexte):
    resultat = contexte("un appartement de 1960", batiment=["appartement de 1960"])
    assert (resultat.usage, resultat.faits) == ("habitation", ["logement de 1960", "habitation"])


def test_local_professionnel(contexte):
    resultat = contexte("un local professionnel de 1990", batiment=["local professionnel de 1990"],
                        mot_usage="local professionnel")
    assert (resultat.usage, resultat.faits) == ("professionnel", ["local de 1990", "local professionnel"])


def test_mot_d_usage_absent_de_la_question_ignore(contexte):
    assert contexte("Quelle TVA pour une baie alu ?", mot_usage="maison").usage is None


def test_quantite_ignoree_mais_usage_garde(contexte):
    question = "J'ai 1978 fenêtres PVC à poser dans une maison, quelle TVA ?"
    resultat = contexte(question, batiment=["1978 fenêtres", "une maison"], mot_usage="maison")
    assert (resultat.logement_plus_de_2_ans, resultat.usage, resultat.faits) == (None, "habitation", ["habitation"])


# --- Champs de la requête : priorité et contradictions --------------------------------------

def test_champ_de_requete_seul(contexte):
    resultat = contexte("TVA baie alu ?", requete_logement=True, requete_usage="habitation")
    assert (resultat.logement_plus_de_2_ans, resultat.usage) == (True, "habitation")
    assert resultat.faits == ["logement achevé depuis plus de 2 ans", "habitation"]


def test_champ_de_requete_prime_sur_une_question_ambigue(contexte):
    resultat = contexte("logement de 2024", batiment=["logement de 2024"], requete_logement=True)
    assert (resultat.logement_plus_de_2_ans, resultat.conflits) == (True, [])


def test_age_contradictoire_entre_requete_et_question(contexte):
    resultat = contexte("logement de 1978", batiment=["logement de 1978"], requete_logement=False)
    assert resultat.logement_plus_de_2_ans is None and len(resultat.conflits) == 1


def test_usage_contradictoire_entre_requete_et_question(contexte):
    resultat = contexte("une maison", mot_usage="maison", requete_usage="professionnel")
    assert resultat.usage is None and len(resultat.conflits) == 1


# --- Date demandée pour un accord -----------------------------------------------------------

@pytest.mark.parametrize("passage, attendu", [
    ("le 15 janvier", date(2027, 1, 15)),          # sans année, déjà passé cette année : l'an prochain
    ("le 20 décembre", date(2026, 12, 20)),        # sans année, encore à venir cette année
    ("le 1er mars 2027", date(2027, 3, 1)),
    ("15/01/2027", date(2027, 1, 15)),
    ("le 15/01", date(2027, 1, 15)),
    ("2027-01-15", date(2027, 1, 15)),
    ("aujourd'hui", AU),
])
def test_date_demandee(passage, attendu):
    assert date_demandee(passage, f"Accord K-Line actif {passage} ?", AU) == attendu


@pytest.mark.parametrize("passage", ["à Noël", "le 31 février", "bientôt"])
def test_date_incomprise(passage):
    with pytest.raises(ValueError):
        date_demandee(passage, f"Accord K-Line actif {passage} ?", AU)


def test_date_absente_de_la_question_ignoree():
    assert date_demandee("le 15 janvier", "Accord K-Line actif ?", AU) is None


def test_sans_date_aucune():
    assert date_demandee(None, "Accord K-Line actif ?", AU) is None
