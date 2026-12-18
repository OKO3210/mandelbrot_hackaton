"""Activité de l'atelier : devis, lignes de devis et poses, lus dans la base SQLite des imports.

La base est ouverte en lecture seule. Rien n'est complété : un statut vide reste inconnu, une heure
réelle absente reste absente. Les types d'ouvrage du suivi des devis (« Fenêtre PVC 2 vantaux ») sont
reliés aux produits du catalogue par la même règle que les notes de chantier (liaison_entites.lier).

Les clients du suivi (« M. et Mme Gaudin ») sont ramenés au nom déjà présent dans le graphe
(« Gaudin », relevé dans une note) quand c'est la même personne, sans titre, casse ni accent :
un seul nœud Client par personne.
"""

import sqlite3
from contextlib import closing
from datetime import date
from pathlib import Path

from ..modeles import Devis, Ouvrage, Pose, Produit
from ..ner.liaison_entites import lier, materiaux_de, nom_client, regle_type

LIRE_DEVIS = """
SELECT num_devis, date_devis, client, ville, montant, tva, statut, relance, remarque
FROM devis WHERE num_devis IS NOT NULL AND date(date_devis) IS NOT NULL AND client IS NOT NULL
ORDER BY num_devis
"""
LIRE_LIGNES = "SELECT DISTINCT num_devis, produit FROM ligne_devis WHERE produit IS NOT NULL ORDER BY num_devis, produit"
LIRE_POSES = """
SELECT date_pose, equipe, client, ville, ouvrage, heures_prevues, heures_reelles, ecart_pct, note
FROM planning_pose WHERE date(date_pose) IS NOT NULL AND client IS NOT NULL AND ouvrage IS NOT NULL
ORDER BY date_pose, equipe, client
"""


def vide(valeur):
    """Texte vide du tableur : valeur inconnue."""
    return valeur.strip() or None if isinstance(valeur, str) else valeur


def ouvrage(nom: str, produits: list[Produit], correspondances: dict) -> Ouvrage:
    type_ouvrage = regle_type(nom, correspondances)
    materiaux = materiaux_de(nom, correspondances)
    refs = lier(type_ouvrage, next(iter(materiaux)) if len(materiaux) == 1 else None, nom, produits,
                correspondances) if type_ouvrage else []
    confiance = None if not refs else "unique" if len(refs) == 1 else "a_valider"
    return Ouvrage(nom=nom, produits=refs, confiance=confiance)


def noms_clients(noms: list[str], existants: list[str], correspondances: dict) -> dict[str, str]:
    """Nom du suivi → nom du nœud Client : celui du graphe s'il désigne la même personne."""
    par_cle = {nom_client(nom, correspondances): nom for nom in existants}
    return {nom: par_cle.get(nom_client(nom, correspondances), nom) for nom in noms}


def lire_activite(base: Path, produits: list[Produit], clients_existants: list[str],
                  correspondances: dict) -> tuple[list[Ouvrage], list[Devis], list[Pose]]:
    with closing(sqlite3.connect(f"{base.as_uri()}?mode=ro", uri=True)) as db:
        db.row_factory = sqlite3.Row
        devis = db.execute(LIRE_DEVIS).fetchall()
        lignes = db.execute(LIRE_LIGNES).fetchall()
        poses = db.execute(LIRE_POSES).fetchall()

    noms = noms_clients(sorted({r["client"] for r in [*devis, *poses]}), clients_existants, correspondances)
    par_devis: dict[str, list[str]] = {}
    for ligne in lignes:
        par_devis.setdefault(ligne["num_devis"], []).append(ligne["produit"].strip())
    types = sorted({*(o for liste in par_devis.values() for o in liste), *(p["ouvrage"].strip() for p in poses)})

    return (
        [ouvrage(nom, produits, correspondances) for nom in types],
        [Devis(num=d["num_devis"], date=date.fromisoformat(d["date_devis"][:10]), client=noms[d["client"]],
               ville=vide(d["ville"]), montant=d["montant"], tva=d["tva"], statut=vide(d["statut"]),
               relance=bool(d["relance"]), remarque=vide(d["remarque"]), ouvrages=par_devis.get(d["num_devis"], []))
         for d in devis],
        [Pose(id=f"{p['date_pose'][:10]}|{p['equipe'] or ''}|{p['client']}|{p['ouvrage']}",
              date=date.fromisoformat(p["date_pose"][:10]), equipe=vide(p["equipe"]), client=noms[p["client"]],
              ville=vide(p["ville"]), ouvrage=p["ouvrage"].strip(), heures_prevues=p["heures_prevues"],
              heures_reelles=p["heures_reelles"], ecart_pct=p["ecart_pct"], note=vide(p["note"]))
         for p in poses],
    )
