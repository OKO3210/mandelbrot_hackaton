"""Alertes sur les accords fournisseurs : expirés, bientôt expirés, et produits associés.
"""

import os
from datetime import datetime, timedelta

from sql import execute_query

# Chemin calculé depuis l'emplacement du fichier
RACINE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
DATABASE = os.path.join(RACINE, "data", "clean", "base.db")


def accords_expires(base=DATABASE):
    """Accords expirés (date_fin < aujourd'hui) ou inactifs (accord_actif = 0)."""
    aujourd_hui = datetime.now().strftime("%Y-%m-%d")
    query = f"""
    SELECT
           fournisseur,
           remise_negociee_pct as remise,
           date_fin_accord as date_fin,
           CAST((julianday(date(date_fin_accord)) - julianday('{aujourd_hui}')) AS INTEGER) as jours_restants
    FROM accord_fournisseur
    WHERE date(date_fin_accord) < '{aujourd_hui}' OR accord_actif = 0
    ORDER BY date_fin_accord
    """
    return execute_query(query, base=base)


def accords_bientot_expires(jours=30, base=DATABASE):
    """Accords actifs expirés dans les N prochains jours."""
    aujourd_hui = datetime.now().strftime("%Y-%m-%d")
    limite = (datetime.now() + timedelta(days=jours)).strftime("%Y-%m-%d")
    query = f"""
    SELECT
            fournisseur,
            remise_negociee_pct as remise,
            date_fin_accord as date_fin,
            CAST((julianday(date(date_fin_accord)) - julianday('{aujourd_hui}')) AS INTEGER) as jours_restants
    FROM accord_fournisseur
    WHERE accord_actif = 1 AND date(date_fin_accord) BETWEEN '{aujourd_hui}' AND '{limite}'
    ORDER BY date_fin_accord
    """
    return execute_query(query, base=base)


def produits_accord_expire(jours=30, base=DATABASE):
    """Produits dont l'accord fournisseur est expiré ou expire bientôt.

    Retourne : [ref_produit, designation, fournisseur, remise, date_fin, statut]
    où statut ∈ {'EXPIRE', 'BIENTOT'}.
    """
    aujourd_hui = datetime.now().strftime("%Y-%m-%d")
    limite = (datetime.now() + timedelta(days=jours)).strftime("%Y-%m-%d")
    query = f"""
    SELECT
            P.ref_produit as ref_produit,
            P.designation as designation,
            P.fournisseur as fournisseur,
            A.remise_negociee_pct as remise,
            A.date_fin_accord as date_fin,
            CASE
                WHEN date(A.date_fin_accord) < '{aujourd_hui}' THEN 'EXPIRE'
                WHEN date(A.date_fin_accord) <= '{limite}' THEN 'BIENTOT'
            END as statut
    FROM produit P
    LEFT JOIN accord_fournisseur A ON P.fournisseur = A.fournisseur
    WHERE (date(A.date_fin_accord) < '{aujourd_hui}' OR A.accord_actif = 0)
       OR (date(A.date_fin_accord) BETWEEN '{aujourd_hui}' AND '{limite}' AND A.accord_actif = 1)
    ORDER BY A.date_fin_accord
    """
    return execute_query(query, base=base)


if __name__ == "__main__":
    print("\nAccords expirés ou inactifs :")
    print(accords_expires())

    print("\nAccords actifs bientôt expirés (30 jours) :")
    print(accords_bientot_expires())

    print("\nProduits avec accord expiré ou bientôt expiré :")
    print(produits_accord_expire())
