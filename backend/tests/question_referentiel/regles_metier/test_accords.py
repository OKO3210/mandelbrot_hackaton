"""Accords fournisseurs : fonctions pures, la date du jour est toujours passée en paramètre."""

from datetime import date

import pytest

from backend.question_referentiel.ingestion.referentiel_excel import fournisseurs, lire_accords, lire_produits
from backend.question_referentiel.modeles import Accord
from backend.question_referentiel.regles_metier.tva_et_accords import accords_du_fournisseur, etat_accords

JOURS_ALERTE = 30
AU = date(2026, 12, 16)


@pytest.fixture(scope="module")
def accords(referentiel):
    return lire_accords(referentiel)


@pytest.fixture(scope="module")
def noms(referentiel, correspondances):
    return fournisseurs(lire_produits(referentiel, correspondances))


@pytest.fixture
def chercher(noms, accords, correspondances):
    def appeler(recherche, accords_utilises=None):
        return accords_du_fournisseur(recherche, noms, accords_utilises or accords, AU, correspondances)
    return appeler


def par_fournisseur(etats):
    return {etat.fournisseur: etat for etat in etats}


# --- État des accords à une date ------------------------------------------------------------

def test_au_16_12_2026_quatre_actifs_qui_expirent_tous_dans_les_30_jours(accords):
    actifs = [etat for etat in etat_accords(accords, AU, JOURS_ALERTE) if etat.actif]
    assert len(actifs) == 4
    assert all(etat.expire_bientot for etat in actifs)
    assert all(etat.jours_restants == 15 for etat in actifs)


def test_au_16_12_2026_millet_inactif(accords):
    millet = par_fournisseur(etat_accords(accords, AU, JOURS_ALERTE))["Millet Portes & Fenêtres"]
    assert millet.actif is False
    assert millet.expire_bientot is False


def test_au_01_01_2027_aucun_actif(accords):
    assert not any(etat.actif for etat in etat_accords(accords, date(2027, 1, 1), JOURS_ALERTE))


def test_le_dernier_jour_de_l_accord_est_encore_actif(accords):
    k_line = par_fournisseur(etat_accords(accords, date(2026, 12, 31), JOURS_ALERTE))["K-Line"]
    assert (k_line.actif, k_line.jours_restants) == (True, 0)


def test_accord_declare_oui_mais_date_depassee_est_inactif(accords):
    k_line = par_fournisseur(etat_accords(accords, date(2027, 1, 1), JOURS_ALERTE))["K-Line"]
    assert (k_line.actif, k_line.actif_declare) == (False, True)


def test_accord_sans_date_de_fin_est_inactif():
    sans_date = Accord(id="X", fournisseur="X", actif_declare=True, remise_pct=5.0, note="démo")
    etat = etat_accords([sans_date], AU, JOURS_ALERTE)[0]
    assert (etat.actif, etat.expire_bientot, etat.jours_restants) == (False, False, None)
    assert etat.motif == "date de fin absente"


def test_le_delai_d_alerte_vient_du_parametre(accords):
    etats = etat_accords(accords, date(2026, 11, 16), JOURS_ALERTE)     # 45 jours avant la fin
    assert not any(etat.expire_bientot for etat in etats)
    etats = etat_accords(accords, date(2026, 11, 16), 60)
    assert sum(etat.expire_bientot for etat in etats) == 4


def test_la_note_de_demonstration_accompagne_chaque_accord(accords):
    for etat in etat_accords(accords, AU, JOURS_ALERTE):
        assert "DÉMO" in etat.note


# --- Recherche par nom de fournisseur -------------------------------------------------------

def test_fournisseur_avec_accord(chercher):
    [etat] = chercher("Deceuninck")
    assert (etat.statut, etat.actif, etat.remise_pct) == ("accord", True, 5.0)


def test_atelier_michel_fabrication_interne_sans_accord(chercher):
    [etat] = chercher("Atelier Michel (Fabrication)")
    assert (etat.statut, etat.actif) == ("fabrication_interne", False)


def test_fournisseur_du_referentiel_sans_ligne_d_accord(chercher, accords):
    sans_deceuninck = [accord for accord in accords if accord.fournisseur != "Deceuninck"]
    [etat] = chercher("Deceuninck", sans_deceuninck)
    assert (etat.statut, etat.actif) == ("aucun_accord", False)


def test_fournisseur_absent_du_referentiel(chercher):
    [etat] = chercher("Inconnu SA")
    assert (etat.statut, etat.actif) == ("fournisseur_inconnu", False)


@pytest.mark.parametrize("saisie", ["deceuninck", "  DECEUNINCK ", "Décéuninck"])
def test_recherche_ignore_casse_accents_et_espaces(chercher, saisie):
    assert [etat.fournisseur for etat in chercher(saisie)] == ["Deceuninck"]


def test_millet_retrouve_avec_espaces_superflus(chercher):
    [etat] = chercher("millet   portes &  fenetres")
    assert (etat.fournisseur, etat.statut, etat.actif) == ("Millet Portes & Fenêtres", "accord", False)


def test_somfy_retrouve_somfy_bubendorff(chercher):
    assert [etat.fournisseur for etat in chercher("Somfy")] == ["Somfy / Bubendorff"]


def test_bubendorff_renvoie_les_deux_accords_sans_choisir(chercher):
    etats = chercher("bubendorff")
    assert sorted(etat.fournisseur for etat in etats) == ["Bubendorff", "Somfy / Bubendorff"]
    assert all(etat.statut == "accord" for etat in etats)
