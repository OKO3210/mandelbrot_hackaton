"""Requêtes SQL sur la base nettoyée (data/clean/base.db).

Chaque requête est un texte (query_...), on l'exécute avec execute_query().

Lancement :
    python -m features.sql   (depuis la racine du projet)
    python features/sql.py
"""

import os
import sqlite3

import pandas as pd

# Chemin calculé depuis l'emplacement du fichier
RACINE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
DATABASE = os.path.join(RACINE, "data", "clean", "base.db")


def execute_query(query, params=(), base=DATABASE):
    """Exécute une requête SQL sur la base et renvoie le résultat sous forme de tableau pandas.
    """
    with sqlite3.connect(base) as connexion:
        return pd.read_sql(query, connexion, params=params)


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
