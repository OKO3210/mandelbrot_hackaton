"""Lecture de l'activité dans SQLite : une petite base écrite ici, jamais les données du kit."""

import sqlite3
from datetime import date

import pytest

from backend.question_referentiel.ingestion.activite_sqlite import lire_activite, noms_clients, ouvrage
from backend.question_referentiel.ingestion.referentiel_excel import lire_produits

DEVIS = [
    ("D1", "2026-11-28", "M. et Mme Gaudin", "Angers", 7920.0, 5.5, "signé", 0, "", "x"),
    ("D2", "2026-11-30", "Mme Nguyen", "Trélazé", 16980.0, 5.5, None, 1, "3e étage", "x"),
]
LIGNES = [("D1", "Fenêtre PVC 2 vantaux"), ("D1", "Volet battant bois"), ("D2", "Baie coulissante alu 240")]
POSES = [(2, "mercredi", "2026-01-07", "Kevin + Théo", "M. et Mme Gaudin", "Angers", "Fenêtre PVC 2 vantaux",
          8.0, 12.0, 50.0, "client absent"),
         (2, "lundi", "2026-01-05", "Bruno", "Mme Nguyen", "Trélazé", "Baie coulissante alu 240", 16.0, None, None, "")]


@pytest.fixture
def base(tmp_path):
    chemin = tmp_path / "base.db"
    with sqlite3.connect(chemin) as db:
        db.execute("CREATE TABLE devis (num_devis, date_devis, client, ville, montant, tva, statut, relance, remarque, objet)")
        db.execute("CREATE TABLE ligne_devis (num_devis, produit)")
        db.execute("CREATE TABLE planning_pose (semaine, jour, date_pose, equipe, client, ville, ouvrage, "
                   "heures_prevues, heures_reelles, ecart_pct, note)")
        db.executemany("INSERT INTO devis VALUES (?,?,?,?,?,?,?,?,?,?)", DEVIS)
        db.executemany("INSERT INTO ligne_devis VALUES (?,?)", LIGNES)
        db.executemany("INSERT INTO planning_pose VALUES (?,?,?,?,?,?,?,?,?,?,?)", POSES)
    return chemin


@pytest.fixture(scope="module")
def produits(referentiel, correspondances):
    return lire_produits(referentiel, correspondances)


def test_devis_lignes_et_poses_lus_sans_rien_completer(base, produits, correspondances):
    ouvrages, devis, poses = lire_activite(base, produits, [], correspondances)
    assert [o.nom for o in ouvrages] == ["Baie coulissante alu 240", "Fenêtre PVC 2 vantaux", "Volet battant bois"]
    d1, d2 = devis
    assert (d1.num, d1.date, d1.statut, d1.relance, d1.remarque) == ("D1", date(2026, 11, 28), "signé", False, None)
    assert d1.ouvrages == ["Fenêtre PVC 2 vantaux", "Volet battant bois"]
    assert (d2.statut, d2.relance) == (None, True)            # statut vide : inconnu, jamais deviné
    en_cours = next(p for p in poses if p.equipe == "Bruno")   # lues par date de pose
    assert en_cours.heures_reelles is None and en_cours.note is None
    assert len({p.id for p in poses}) == 2


def test_client_du_suivi_ramene_au_client_de_la_note(base, produits, correspondances):
    _, devis, poses = lire_activite(base, produits, ["Gaudin", "Rouxel"], correspondances)
    assert devis[0].client == "Gaudin"                         # « M. et Mme Gaudin » = « Gaudin »
    assert {p.client for p in poses} == {"Gaudin", "Mme Nguyen"}
    assert devis[1].client == "Mme Nguyen"                     # pas de note : nom du suivi gardé


def test_noms_clients_sans_titre(correspondances):
    noms = noms_clients(["SCI Les Tilleuls", "Mme Pasquier", "M. Hamon"], ["SCI Tilleuls", "Pasquier"], correspondances)
    assert noms == {"SCI Les Tilleuls": "SCI Tilleuls", "Mme Pasquier": "Pasquier", "M. Hamon": "M. Hamon"}


@pytest.mark.parametrize("nom, refs", [
    ("Fenêtre PVC 2 vantaux", ["PVC-FEN-CONF-04"]),
    ("Baie coulissante alu 240", ["KL-BAIE-ALU-02", "KL-BAIE-GALAND-14"]),
    ("Fenêtre alu 1 vantail", []),             # KL-FEN-ALU-01 a 2 vantaux : pas de lien approchant
    ("Volet battant bois", []),
])
def test_ouvrage_relie_au_catalogue_par_la_regle_des_notes(nom, refs, produits, correspondances):
    resultat = ouvrage(nom, produits, correspondances)
    assert resultat.produits == refs
    assert resultat.confiance == (None if not refs else "unique" if len(refs) == 1 else "a_valider")
