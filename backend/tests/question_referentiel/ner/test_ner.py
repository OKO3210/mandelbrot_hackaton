"""Extraction des entités des notes de chantier (NER à types fermés, puis entity linking).

Le LLM est remplacé par l'analyse qu'il renverrait (arguments de l'outil). Ce qui est testé : les
règles (année, cotes, quantité), le rejet des passages absents de la note, l'incertitude jamais
complétée et le rattachement aux produits du référentiel.
"""

import json

import pytest

from backend.config import CORRESPONDANCES
from backend.question_referentiel.ingestion.referentiel_excel import lire_produits
from backend.question_referentiel.ner.extraction_entites import (
    NOTES_EXTRAITES, analyser, extraire, lire_chantiers, regle_annee, regle_client, regle_cotes, regle_quantite,
)
from backend.question_referentiel.ner.liaison_entites import lier, nom_client, regle_type

GAUDIN = """[DONNÉES FICTIVES · exercice pédagogique MD5 · toute ressemblance serait fortuite]

visite Gaudin 14/10
salon : baie 240 alu RAL 7016 (anthracite) remplace ancienne bois, dépose ok
cuisine fenetre 2v pvc blanc 115x125 env.
maison 1978 -> tva réduite normalement
3 VR élec, motorisation somfy demandée
attention accès jardin étroit, prévoir 2 pers
"""


def ouvrage(passage, type_, materiau=None, remplacement=None):
    """materiau, remplacement : {"passage", "valeur"} → champs à plat de l'outil."""
    return {"passage": passage, "ouvrage": type_,
            "materiau": (materiau or {}).get("valeur"), "passage_materiau": (materiau or {}).get("passage"),
            "remplacement": (remplacement or {}).get("valeur"),
            "passage_remplacement": (remplacement or {}).get("passage")}


ANALYSE_GAUDIN = {
    "client": "Gaudin",
    "usages": [{"passage": "maison", "valeur": "habitation"}],
    "ouvrages": [
        ouvrage("baie 240 alu RAL 7016 (anthracite) remplace ancienne bois, dépose ok", "baie",
                {"passage": "alu", "valeur": "alu"}, {"passage": "remplace ancienne bois", "valeur": True}),
        ouvrage("cuisine fenetre 2v pvc blanc 115x125 env.", "fenêtre", {"passage": "pvc", "valeur": "pvc"}),
        ouvrage("3 VR élec, motorisation somfy demandée", "volet roulant"),
    ],
}


@pytest.fixture(scope="module")
def produits(referentiel, correspondances):
    return lire_produits(referentiel, correspondances)


@pytest.fixture
def gaudin(produits, correspondances):
    return extraire("note_01.txt", GAUDIN, ANALYSE_GAUDIN, produits, correspondances)


# --- Règles pour les formes stables ---------------------------------------------------------

@pytest.mark.parametrize("texte, attendu", [
    ("maison 1978 -> tva réduite", [("maison 1978", 1978, "maison")]),
    ("appartement de 1960", [("appartement de 1960", 1960, "appartement")]),
    ("Pasquier - appart 3e étage", []),
    ("6 logements, 12 fen alu", []),
    ("visite Gaudin 14/10, devis 2019", []),
])
def test_annee_du_logement_rattachee_a_un_batiment(texte, attendu, correspondances):
    trouves = regle_annee(texte, correspondances)     # [(entité ANNEE_LOGEMENT, mot du bâtiment)]
    assert [(e.passage, e.valeur, mot) for e, mot in trouves] == attendu


def test_deux_annees_differentes_restent_inconnues(produits, correspondances):
    note = "Dupont\nmaison 1978, extension 2025\n"
    chantier, _, _ = extraire("note_x.txt", note, {"client": None, "usages": [], "ouvrages": []}, produits,
                              correspondances)
    assert chantier.annee is None and "années différentes" in chantier.incertitudes[0]


@pytest.mark.parametrize("passage, attendu", [
    ("cuisine fenetre 2v pvc blanc 115x125 env.", "115x125 env."),
    ("baie 240 alu RAL 7016 (anthracite)", "240"),
    ("4 fenêtres pvc 2v, dont 1 cintrée", None),
    ("3 VR élec, motorisation somfy demandée", None),
])
def test_cotes_gardent_leur_incertitude(passage, attendu):
    entite = regle_cotes(passage)
    assert (entite.passage if entite else None) == attendu


@pytest.mark.parametrize("passage, attendu", [
    ("3 VR élec, motorisation somfy demandée", 3),
    ("4 fenêtres pvc 2v, dont 1 cintrée", 4),
    ("baie 240 alu RAL 7016", None),          # une cote n'est pas une quantité
    ("cuisine fenetre 2v pvc blanc", None),   # absente : jamais complétée à 1
])
def test_quantite_en_tete_de_l_ouvrage(passage, attendu):
    entite = regle_quantite(passage)
    assert (entite.valeur if entite else None) == attendu


# --- Extraction complète ---------------------------------------------------------------------

def test_chantier_gaudin(gaudin):
    chantier, entites, rejets = gaudin
    assert (chantier.note, chantier.client, chantier.annee, chantier.logement, chantier.usage) == (
        "note_01.txt", "Gaudin", 1978, "maison", "habitation")
    assert rejets == []
    baie, fenetre, volets = chantier.ouvrages
    assert (baie.materiau, baie.cotes, baie.quantite, baie.remplacement) == ("alu", "240", None, True)
    assert baie.remplacement_passage == "remplace ancienne bois"
    assert (fenetre.cotes, fenetre.remplacement, fenetre.quantite) == ("115x125 env.", None, None)
    assert fenetre.incertitudes == ["cotes approximatives : « 115x125 env. »"]
    assert volets.quantite == 3


def test_chaque_entite_a_un_type_autorise_et_figure_dans_la_note(gaudin):
    _, entites, _ = gaudin
    assert {e.type for e in entites} == {"CLIENT", "OUVRAGE", "MATERIAU", "COTES", "QUANTITE", "ANNEE_LOGEMENT",
                                         "USAGE", "REMPLACEMENT"}
    assert all(e.passage in GAUDIN for e in entites)


def test_passage_absent_de_la_note_rejete(produits, correspondances):
    analyse = {**ANALYSE_GAUDIN, "ouvrages": [
        ouvrage("porte d'entrée alu grise", "porte d'entrée"),
        ouvrage("cuisine fenetre 2v pvc blanc 115x125 env.", "fenêtre", {"passage": "PVC blanc", "valeur": "pvc"},
                {"passage": "remplace l'ancienne", "valeur": True}),
    ]}
    chantier, entites, rejets = extraire("note_01.txt", GAUDIN, analyse, produits, correspondances)
    assert [o.passage for o in chantier.ouvrages] == ["cuisine fenetre 2v pvc blanc 115x125 env."]
    assert chantier.ouvrages[0].materiau is None and chantier.ouvrages[0].remplacement is None
    assert {r["passage"] for r in rejets} == {"porte d'entrée alu grise", "PVC blanc", "remplace l'ancienne"}


def test_client_incertain_rejete_jamais_complete(produits, correspondances):
    """« M. ??? » proposé par le LLM est rejeté ; la règle a trouvé le client en tête de note."""
    note = "SCI Tilleuls : 6 logements\ncontact syndic M. ??? numéro perdu\n"
    analyse = {"client": "M. ???", "usages": [], "ouvrages": []}
    chantier, _, rejets = extraire("note_03.txt", note, analyse, produits, correspondances)
    assert chantier.client == "SCI Tilleuls"
    assert rejets[0]["passage"] == "M. ???"


def test_double_point_d_interrogation_signale(produits, correspondances):
    note = "Pasquier - appart 3e étage SANS ascenseur !!\n4 fenêtres pvc 2v, dont 1 cintrée (?? demander kpro)\n"
    analyse = {"client": "Pasquier", "usages": [{"passage": "appart", "valeur": "habitation"}],
               "ouvrages": [ouvrage("4 fenêtres pvc 2v, dont 1 cintrée (?? demander kpro)", "fenêtre",
                                    {"passage": "pvc", "valeur": "pvc"})]}
    chantier, _, _ = extraire("note_02.txt", note, analyse, produits, correspondances)
    assert chantier.annee is None                  # âge absent de la note : jamais deviné
    assert chantier.ouvrages[0].incertitudes == ["forme spéciale : « cintrée »", "?? demander kpro"]


def test_deux_usages_differents_restent_inconnus(produits, correspondances):
    note = "SCI Tilleuls : 6 logements\nlocal commercial au RDC\n"
    analyse = {"client": "SCI Tilleuls", "ouvrages": [], "usages": [
        {"passage": "logements", "valeur": "habitation"}, {"passage": "local commercial", "valeur": "professionnel"}]}
    chantier, _, _ = extraire("note_03.txt", note, analyse, produits, correspondances)
    assert chantier.usage is None
    assert "usages différents" in chantier.incertitudes[0]


# --- Entity linking --------------------------------------------------------------------------

def test_baie_alu_deux_candidats_a_valider(gaudin):
    baie = gaudin[0].ouvrages[0]
    assert (baie.produits, baie.confiance) == (["KL-BAIE-ALU-02", "KL-BAIE-GALAND-14"], "a_valider")


def test_marque_citee_garde_ses_seuls_produits(gaudin):
    volets = gaudin[0].ouvrages[2]
    assert (volets.produits, volets.confiance) == (["VR-ELEC-SOMFY-09"], "unique")


def test_materiau_filtre_les_candidats(produits, correspondances):
    assert lier("porte d'entrée", "alu", "la porte d'entrée en alu gris", produits, correspondances) == ["KL-PORTE-ALU-03"]


@pytest.mark.parametrize("type_, materiau", [("volet battant", "bois"), ("porte d'entrée", "pvc"), ("autre", None)])
def test_aucun_produit_aucun_candidat(produits, correspondances, type_, materiau):
    assert lier(type_, materiau, "les volets battants en bois", produits, correspondances) == []


# --- Appel au LLM ----------------------------------------------------------------------------

def test_analyser_envoie_la_note_comme_donnee_et_lit_l_outil():
    recus = []

    def faux_llm(messages, outils):
        recus.append((messages, outils))
        return {"tool_calls": [{"function": {"name": "relever_entites", "arguments": json.dumps(ANALYSE_GAUDIN)}}]}

    assert analyser(GAUDIN, faux_llm) == ANALYSE_GAUDIN
    messages, [outil] = recus[0]
    assert GAUDIN in messages[-1]["content"]
    assert outil["function"]["name"] == "relever_entites"


def test_analyser_sans_appel_d_outil_ne_releve_rien():
    assert analyser(GAUDIN, lambda m, o: {"content": "Gaudin, baie alu"}) == {}


# --- Fichier versionné -----------------------------------------------------------------------

def test_reserves_de_remplacement_existent_dans_les_regles(correspondances):
    toutes = {r for regle in correspondances["regles"].values() for r in regle.get("reserves", [])}
    assert set(correspondances["notes"]["reserves_remplacement"]) <= toutes


@pytest.mark.parametrize("client, attendu", [("Mme Pasquier", "pasquier"), ("les Gaudin", "gaudin"),
                                             ("M. Rouxel", "rouxel"), ("des Gaudin", "gaudin"),
                                             ("SCI Tilleuls", "tilleuls"), ("les Tilleuls", "tilleuls"),
                                             ("SCI Les Tilleuls", "tilleuls")])
def test_nom_client_sans_titre_ni_casse_ni_accent(client, attendu, correspondances):
    assert nom_client(client, correspondances) == attendu


def test_fichier_extrait_relu_en_modeles():
    if not NOTES_EXTRAITES.exists():
        pytest.skip("notes_chantier.json pas encore produit")
    chantiers = lire_chantiers(NOTES_EXTRAITES)
    assert [c.note for c in chantiers] == ["note_01.txt", "note_02.txt", "note_03.txt", "note_04.txt"]


# --- Garde-fous constatés sur l'extraction réelle -------------------------------------------

def test_usage_sans_mot_de_local_rejete(produits, correspondances):
    """En réel : « pour la cuisine » rendu « habitation ». Une pièce ne dit pas l'usage du local."""
    note = "Rouxel mémo vocal : et euh pour la cuisine on verra plus tard\n"
    analyse = {"client": "Rouxel", "ouvrages": [], "usages": [{"passage": "pour la cuisine", "valeur": "habitation"}]}
    chantier, _, rejets = extraire("note_04.txt", note, analyse, produits, correspondances)
    assert chantier.usage is None
    assert rejets == [{"type": "USAGE", "passage": "pour la cuisine", "motif": "aucun mot de local"}]


def test_un_passage_ne_porte_qu_un_ouvrage(produits, correspondances):
    """En réel : « 12 fen alu 1v + 6 PE » rendu deux fois en fenêtre."""
    note = "SCI Tilleuls : 12 fen alu 1v + 6 PE\n"
    analyse = {"client": "SCI Tilleuls", "usages": [], "ouvrages": [
        ouvrage("12 fen alu 1v + 6 PE", "fenêtre", {"passage": "alu", "valeur": "alu"}),
        ouvrage("12 fen alu 1v + 6 PE", "fenêtre")]}
    chantier, _, rejets = extraire("note_03.txt", note, analyse, produits, correspondances)
    assert len(chantier.ouvrages) == 1
    assert rejets[0]["motif"] == "passage déjà attribué à un autre ouvrage"


# --- Client : règle d'abord, LLM ensuite ----------------------------------------------------

ENTETE = "[DONNÉES FICTIVES · exercice pédagogique MD5 · toute ressemblance serait fortuite]\n\n"


@pytest.mark.parametrize("texte, attendu", [
    ("visite Gaudin 14/10\nsalon : baie 240 alu", "Gaudin"),
    ("Pasquier - appart 3e étage SANS ascenseur !!", "Pasquier"),
    ("SCI Tilleuls : 6 logements\ncontact syndic M. ??? numéro perdu", "SCI Tilleuls"),
    ('Rouxel mémo vocal transcrit :\n"la porte d\'entrée en alu gris comme chez le voisin"', "Rouxel"),
    ("devis pour Mme Bertrand-Lemoine", "Bertrand-Lemoine"),
    ("Mairie de Saint-Sylvain : 3 portes-fenêtres", "Mairie de Saint-Sylvain"),
    ("Copro. Résidence du Lac, bât B", "Copro. Résidence du Lac"),
    ("appel du syndic, rappeler demain", None),            # aucun nom : la règle échoue
])
def test_regle_client(texte, attendu):
    entite = regle_client(ENTETE + texte)
    assert (entite.passage if entite else None) == attendu


def test_regle_muette_le_llm_prend_le_relais(produits, correspondances):
    note = ENTETE + "devis pour la famille Durand, 2 fenêtres\n"
    chantier, entites, _ = extraire("note_x.txt", note, {"client": "Durand", "usages": [], "ouvrages": []},
                                    produits, correspondances)
    assert chantier.client == "Durand"
    assert [e.passage for e in entites if e.type == "CLIENT"] == ["Durand"]


def test_regle_et_llm_se_contredisent_client_vide_et_signale(produits, correspondances):
    note = ENTETE + "visite Gaudin 14/10, voisin Martin intéressé\n"
    chantier, _, _ = extraire("note_01.txt", note, {"client": "Martin", "usages": [], "ouvrages": []},
                              produits, correspondances)
    assert chantier.client is None
    assert chantier.incertitudes == ["client : la règle lit « Gaudin », le LLM « Martin »"]


def test_llm_muet_la_regle_suffit(produits, correspondances):
    """En réel : client vide pour « visite Gaudin » et « Rouxel mémo vocal »."""
    chantier, _, _ = extraire("note_01.txt", GAUDIN, {**ANALYSE_GAUDIN, "client": None}, produits, correspondances)
    assert chantier.client == "Gaudin"


# --- Rattachement : attributs comparés ------------------------------------------------------

@pytest.mark.parametrize("type_, materiau, passage, attendu", [
    ("baie", "alu", "salon : baie 240 alu RAL 7016", ["KL-BAIE-ALU-02", "KL-BAIE-GALAND-14"]),
    ("fenêtre", "pvc", "cuisine fenetre 2v pvc blanc 115x125 env.", ["PVC-FEN-CONF-04"]),   # ni 1 vantail, ni porte-fenêtre
    ("volet roulant", None, "3 VR élec, motorisation somfy demandée", ["VR-ELEC-SOMFY-09"]),
    ("fenêtre", "pvc", "4 fenêtres pvc 2v, dont 1 cintrée (?? demander kpro)", ["PVC-FEN-CONF-04"]),
    ("fenêtre", "alu", "12 fen alu 1v", []),                       # seule fenêtre alu : 2 vantaux
    ("porte d'entrée", None, "6 PE", ["BOIS-PORTE-MASSIF-07", "KL-PORTE-ALU-03"]),
    ("porte d'entrée", "alu", "la porte d'entrée en alu gris", ["KL-PORTE-ALU-03"]),
    ("volet battant", "bois", "les volets battants en bois", []),
    ("porte-fenêtre", "pvc", "3 PF pvc", ["PVC-PORTE-FEN-05"]),
])
def test_un_produit_qui_contredit_un_attribut_est_ecarte(produits, correspondances, type_, materiau, passage, attendu):
    assert lier(type_, materiau, passage, produits, correspondances) == attendu


@pytest.mark.parametrize("passage, attendu", [
    ("6 PE", "porte d'entrée"), ("3 PF pvc", "porte-fenêtre"), ("12 fen alu 1v", "fenêtre"),
    ("3 VR élec", "volet roulant"), ("les volets battants en bois", "volet battant"),
    ("Porte-fenêtre PVC 2 vantaux avec soubassement", "porte-fenêtre"),
    ("Volet roulant motorisé radio io caisson bloc-baie", "volet roulant"),
    ("Dressing sur mesure mélaminé", None),
])
def test_type_d_ouvrage_par_regle(passage, attendu, correspondances):
    assert regle_type(passage, correspondances) == attendu


def test_la_regle_du_type_prime_sur_le_llm_et_le_desaccord_est_note(produits, correspondances):
    note = "SCI Tilleuls : 12 fen alu 1v + 6 PE\n"
    analyse = {"client": None, "usages": [], "ouvrages": [ouvrage("6 PE", "fenêtre")]}
    chantier, _, _ = extraire("note_03.txt", note, analyse, produits, correspondances)
    [pe] = chantier.ouvrages
    assert (pe.ouvrage, pe.produits, pe.confiance) == ("porte d'entrée", ["BOIS-PORTE-MASSIF-07", "KL-PORTE-ALU-03"],
                                                        "a_valider")
    assert pe.incertitudes == ["type : la règle lit « porte d'entrée », le LLM « fenêtre »"]


def test_aucun_produit_motif_et_pas_de_confiance(produits, correspondances):
    note = "SCI Tilleuls : 12 fen alu 1v + 6 PE\n"
    analyse = {"client": None, "usages": [], "ouvrages": [ouvrage("12 fen alu 1v", "fenêtre",
                                                                  {"passage": "alu", "valeur": "alu"})]}
    [fen] = extraire("note_03.txt", note, analyse, produits, correspondances)[0].ouvrages
    assert (fen.produits, fen.confiance, fen.motif) == ([], None, "aucun produit du catalogue ne correspond")


def test_un_seul_produit_mais_note_incertaine_a_valider(gaudin):
    fenetre = gaudin[0].ouvrages[1]
    assert (fenetre.produits, fenetre.confiance) == (["PVC-FEN-CONF-04"], "a_valider")


# --- Garde-fous du deuxième passage réel ----------------------------------------------------

PASQUIER = ENTETE + "Pasquier - appart 3e étage SANS ascenseur !!\n4 fenêtres pvc 2v, dont 1 cintrée (?? demander kpro)\n"


def test_incertitude_lue_sur_la_ligne_meme_si_le_llm_coupe_le_passage(produits, correspondances):
    """En réel : passage rendu « 4 fenêtres pvc 2v, dont 1 cintrée », sans « (?? demander kpro) »."""
    analyse = {"client": "Pasquier", "usages": [], "ouvrages": [
        ouvrage("4 fenêtres pvc 2v, dont 1 cintrée", "fenêtre", {"passage": "pvc", "valeur": "pvc"})]}
    [fenetres] = extraire("note_02.txt", PASQUIER, analyse, produits, correspondances)[0].ouvrages
    assert fenetres.incertitudes == ["forme spéciale : « cintrée »", "?? demander kpro"]
    assert (fenetres.produits, fenetres.confiance) == (["PVC-FEN-CONF-04"], "a_valider")


def test_remplacement_sans_mot_qui_le_dit_rejete(produits, correspondances):
    """En réel : « il veut garder le bois » rendu remplacement = false. C'est un choix de matériau."""
    note = ENTETE + 'Rouxel mémo vocal transcrit :\n"les volets battants en bois, il veut garder le bois"\n'
    analyse = {"client": None, "usages": [], "ouvrages": [ouvrage(
        "les volets battants en bois, il veut garder le bois", "volet battant", {"passage": "bois", "valeur": "bois"},
        {"passage": "il veut garder le bois", "valeur": False})]}
    chantier, _, rejets = extraire("note_04.txt", note, analyse, produits, correspondances)
    assert chantier.ouvrages[0].remplacement is None
    assert rejets == [{"type": "REMPLACEMENT", "passage": "il veut garder le bois", "motif": "aucun mot qui dit le remplacement"}]
