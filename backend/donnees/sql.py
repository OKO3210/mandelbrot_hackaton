"""Requêtes SQL sur la base nettoyée (data/clean/base.db).

Chaque requête est un texte (query_...), on l'exécute avec execute_query().

Lancement :
    python -m backend.donnees.sql   (depuis la racine du projet)
"""

import sqlite3
from contextlib import closing
from datetime import date
from pathlib import Path

import pandas as pd

from backend.config import BASE

DATABASE = BASE


def execute_query(query, params=(), base=DATABASE):
    """Exécute une requête SQL sur la base et renvoie le résultat sous forme de tableau pandas.
    """
    # closing() ferme vraiment la connexion (le simple « with » ne fait que valider la transaction).
    with closing(sqlite3.connect(base)) as connexion:
        return pd.read_sql(query, connexion, params=params)


def date_des_donnees(base=DATABASE):
    """Dernière date connue de l'activité (devis et comptabilité), ou None si la base est vide.

    Les données du kit s'arrêtent fin novembre 2026 : compter les jours depuis
    « aujourd'hui » donnerait des devis « sans réponse depuis 346 jours ».
    """
    dates = []
    with closing(sqlite3.connect(f"{Path(base).resolve().as_uri()}?mode=ro", uri=True)) as db:
        tables = {nom for (nom,) in db.execute("SELECT name FROM sqlite_master WHERE type = 'table'")}
        for table, colonne in (("devis", "date_devis"), ("ecriture_compta", "date_ecriture")):
            if table in tables:
                (derniere,) = db.execute(f"SELECT MAX(date({colonne})) FROM {table}").fetchone()
                if derniere:
                    dates.append(derniere)
    return date.fromisoformat(max(dates)) if dates else None


def date_de_reference(base=DATABASE, aujourd_hui=None):
    """Date à partir de laquelle on compte les délais : aujourd'hui, ou la fin des données si elle est passée."""
    aujourd_hui = aujourd_hui or date.today()
    derniere = date_des_donnees(base)
    return min(aujourd_hui, derniere) if derniere else aujourd_hui


# =============================================================================
# Requêtes
# =============================================================================

# 1. Premier test : tous les produits
query = """
SELECT * FROM produit
"""

# 2. Test devis
query_devis = """
SELECT * FROM devis LIMIT 5
"""

# 3. Test ligne_devis
query_ligne_devis = """
SELECT * FROM ligne_devis
"""

# 4. Prix d'achat remisé

query_prix_achat_remise = """
SELECT P.ref_produit as Produit,
       P.fournisseur as Fournisseur,
       P.prix_achat_ht as Prix_Achat_HT,
       ACF.accord_actif as Accord_Actif,
       ACF.remise_negociee_pct as Remise_Pourcentage,
       ROUND(P.prix_achat_ht * (1 - ACF.remise_negociee_pct / 100.0), 2) as Prix_Achat_Remise_HT
FROM produit P LEFT JOIN accord_fournisseur ACF ON P.fournisseur = ACF.fournisseur
WHERE ACF.accord_actif = 1
"""

# 5. Compta : total des ventes par client
query_compta_ventes = """
SELECT *
FROM ecriture_compta
"""


if __name__ == "__main__":
    print("Ventes par client (compta) :")
    print(execute_query(query_compta_ventes))
