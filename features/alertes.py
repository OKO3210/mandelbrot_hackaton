"""Alertes sur les accords fournisseurs et les poses.

Ce module centralise toutes les alertes critiques pour le suivi du projet :
- Accords fournisseurs : expirés, bientôt expirés, produits sans accord
- Poses : dépassements de temps de réalisation

Lancement :
    python -m features.alertes   (depuis la racine du projet)
    python features/alertes.py
"""

import os
from datetime import datetime, timedelta

import pandas as pd
import sqlite3

# Chemin calculé depuis l'emplacement du fichier
RACINE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
DATABASE = os.path.join(RACINE, "data", "clean", "base.db")


def execute_query(query, params=(), base=DATABASE):
    """Exécute une requête SQL sur la base et renvoie un DataFrame."""
    with sqlite3.connect(base) as connexion:
        return pd.read_sql(query, connexion, params=params)


# =============================================================================
# ALERTES SUR LES ACCORDS FOURNISSEURS
# =============================================================================

def accords_expires(base=DATABASE):
    """
    Accords expirés ou inactifs.

    Sert à : identifier les fournisseurs avec lesquels on n'a plus d'accord
    (date expirée ou accord désactivé). Utile pour négocier un renouvellement
    ou chercher un autre fournisseur.

    Retourne : fournisseur, remise %, date fin, jours depuis expiration (négatif).
    """
    aujourd_hui = datetime.now().strftime("%Y-%m-%d")
    query = f"""
    SELECT fournisseur, remise_negociee_pct as remise, date_fin_accord as date_fin,
           CAST((julianday(date(date_fin_accord)) - julianday('{aujourd_hui}')) AS INTEGER) as jours_restants
    FROM accord_fournisseur
    WHERE date(date_fin_accord) < '{aujourd_hui}' OR accord_actif = 0
    ORDER BY date_fin_accord
    """
    return execute_query(query, base=base)


def accords_bientot_expires(jours=30, base=DATABASE):
    """
    Accords actifs expirés dans les N prochains jours.

    Sert à : anticiper les renouvellements de contrats. Permet de démarrer
    les négociations avant que l'accord ne s'arrête.

    Retourne : fournisseur, remise %, date fin, jours avant expiration.
    """
    aujourd_hui = datetime.now().strftime("%Y-%m-%d")
    limite = (datetime.now() + timedelta(days=jours)).strftime("%Y-%m-%d")
    query = f"""
    SELECT fournisseur, remise_negociee_pct as remise, date_fin_accord as date_fin,
           CAST((julianday(date(date_fin_accord)) - julianday('{aujourd_hui}')) AS INTEGER) as jours_restants
    FROM accord_fournisseur
    WHERE accord_actif = 1 AND date(date_fin_accord) BETWEEN '{aujourd_hui}' AND '{limite}'
    ORDER BY date_fin_accord
    """
    return execute_query(query, base=base)


def produits_accord_expire(jours=30, base=DATABASE):
    """
    Produits dont l'accord fournisseur est expiré ou expire bientôt.

    Sert à : voir QUELS PRODUITS sont affectés par un accord qui va expirer.
    Utile pour prioriser les renouvellements (si c'est un produit clé, urgent).

    Retourne : ref_produit, designation, fournisseur, remise %, date fin, statut.
    """
    aujourd_hui = datetime.now().strftime("%Y-%m-%d")
    limite = (datetime.now() + timedelta(days=jours)).strftime("%Y-%m-%d")
    query = f"""
    SELECT P.ref_produit, P.designation, P.fournisseur, A.remise_negociee_pct as remise,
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


# =============================================================================
# ALERTES SUR LES POSES
# =============================================================================

def poses_depassees(tolerance_pct=10, base=DATABASE):
    """
    Poses où les heures réelles dépassent les heures prévues.

    Sert à : identifier les chantiers qui ont pris plus de temps que prévu.
    Utile pour analyser les causes (client absent, travail plus complexe, etc.)
    et affiner les estimations futures.

    Retourne : date, equipe, client, lieu, ouvrage, heures prévues/réelles,
               écart %, cause (note). Triées par écart décroissant.
    """
    query = f"""
    SELECT date_pose, equipe, client, ville, ouvrage, heures_prevues,
           heures_reelles, ecart_pct, note
    FROM planning_pose
    WHERE heures_reelles IS NOT NULL AND ecart_pct > {tolerance_pct}
    ORDER BY ecart_pct DESC
    """
    return execute_query(query, base=base)


def depassements_par_cause(tolerance_pct=10, base=DATABASE):
    """
    Analyse les causes des dépassements de temps (groupé par note).

    Sert à : identifier les patterns : certaines causes (client absent, SAV...)
    reviennent-elles souvent ? Permet de mieux estimer ou de prévenir.

    Retourne : cause (note), nb de poses dépassées, écart moyen %.
    """
    query = f"""
    SELECT note, COUNT(*) as nb_poses, ROUND(AVG(ecart_pct), 1) as ecart_moyen
    FROM planning_pose
    WHERE heures_reelles IS NOT NULL AND ecart_pct > {tolerance_pct}
    GROUP BY note
    ORDER BY nb_poses DESC
    """
    return execute_query(query, base=base)


# =============================================================================
# AFFICHAGE PRINCIPAL
# =============================================================================

def main():
    """Affiche tous les alertes."""

    print("\n" + "=" * 80)
    print("ALERTES - ACCORDS FOURNISSEURS")
    print("=" * 80)

    # Accords expirés
    print("\n📛 ACCORDS EXPIRÉS OU INACTIFS")
    print("-" * 80)
    print("⚠️  Fournisseurs avec lesquels on n'a plus d'accord (expiré ou désactivé).")
    print("   Action : renouveler l'accord ou trouver un autre fournisseur.\n")
    exp = accords_expires()
    if len(exp) > 0:
        print(exp)
    else:
        print("✅ Aucun accord expiré.")

    # Accords bientôt expirés
    print("\n⏰ ACCORDS EXPIRÉS DANS LES 30 JOURS")
    print("-" * 80)
    print("⚠️  Fournisseurs dont l'accord arrive à expiration.")
    print("   Action : préparer la négociation du renouvellement.\n")
    bientot = accords_bientot_expires()
    if len(bientot) > 0:
        print(bientot)
    else:
        print("✅ Aucun accord n'expire dans les 30 jours.")

    # Produits affectés
    print("\n📦 PRODUITS AVEC ACCORD EXPIRÉ OU BIENTÔT EXPIRÉ")
    print("-" * 80)
    print("⚠️  Liste des produits concernés par une expiration d'accord.")
    print("   Action : prioriser selon l'importance du produit.\n")
    prod = produits_accord_expire()
    if len(prod) > 0:
        print(prod)
    else:
        print("✅ Aucun produit affecté.")

    # Poses dépassées
    print("\n" + "=" * 80)
    print("ALERTES - POSES")
    print("=" * 80)

    print("\n⏱️ POSES AVEC DÉPASSEMENT DE TEMPS (> 10%)")
    print("-" * 80)
    print("⚠️  Chantiers ayant pris plus de temps que prévu.")
    print("   Action : analyser les causes, affiner les estimations.\n")
    poses = poses_depassees()
    if len(poses) > 0:
        print(poses)
    else:
        print("✅ Aucune pose dépassée (> 10%).")

    # Causes des dépassements
    print("\n📊 ANALYSE DES CAUSES DE DÉPASSEMENT")
    print("-" * 80)
    print("⚠️  Raisons des dépassements, regroupées et statistiques.")
    print("   Action : adresser les causes fréquentes.\n")
    causes = depassements_par_cause()
    if len(causes) > 0:
        print(causes)
    else:
        print("✅ Pas de cause enregistrée.")

    print("\n" + "=" * 80)


if __name__ == "__main__":
    main()
