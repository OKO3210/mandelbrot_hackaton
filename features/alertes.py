"""Alertes sur les accords fournisseurs : expirés ou bientôt expirés.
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
           CAST((julianday(date_fin_accord) - julianday('{aujourd_hui}')) AS INTEGER) as jours_restants
    FROM accord_fournisseur
    WHERE date_fin_accord < '{aujourd_hui}' OR accord_actif = 0
    ORDER BY date_fin_accord
    """
    return execute_query(query, base=base)


def accords_bientot_expires(jours=30, base=DATABASE):
    """Accords actifs expirés dans les 30 prochains jours."""
    aujourd_hui = datetime.now().strftime("%Y-%m-%d")
    limite = (datetime.now() + timedelta(days=jours)).strftime("%Y-%m-%d")
    query = f"""
    SELECT 
            fournisseur, 
            remise_negociee_pct as remise, date_fin_accord as date_fin,
           CAST((julianday(date_fin_accord) - julianday('{aujourd_hui}')) AS INTEGER) as jours_restants
    FROM accord_fournisseur
    WHERE accord_actif = 1 AND date_fin_accord BETWEEN '{aujourd_hui}' AND '{limite}'
    ORDER BY date_fin_accord
    """
    return execute_query(query, base=base)


if __name__ == "__main__":
    print("\nAccords expirés ou inactifs :")
    print(accords_expires())

    print("\nAccords actifs bientôt expirés (30 jours) :")
    print(accords_bientot_expires())

   
