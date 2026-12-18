"""Alertes du copilote : accords fournisseurs, devis, poses, comptabilité.

Chaque alerte est une requête SQL paramétrée sur la base nettoyée (data/clean/base.db).
toutes_les_alertes() les renvoie toutes au même format, pour l'API et la page :
    {code, titre, niveau, nombre, action, lignes}

`aujourd_hui` peut être fixé (tests, démo) ; par défaut c'est la date du jour.
L'API passe la date de référence (fin des données du kit), voir backend.donnees.sql.

Lancement :
    python -m backend.alertes.alertes   (depuis la racine du projet)
"""

import json
from datetime import date, timedelta

import pandas as pd

from backend.config import BASE
from backend.donnees.sql import execute_query

DATABASE = BASE

NIVEAUX = ("critique", "attention", "info")


def _jour(aujourd_hui=None, decalage=0):
    """Date ISO (AAAA-MM-JJ) d'aujourd'hui, décalée de `decalage` jours."""
    return ((aujourd_hui or date.today()) + timedelta(days=decalage)).isoformat()


# =============================================================================
# ACCORDS FOURNISSEURS
# =============================================================================

def accords_expires(base=DATABASE, aujourd_hui=None):
    """Accords expirés ou désactivés : renouveler l'accord ou changer de fournisseur.

    Retourne : fournisseur, remise %, date fin, jours restants (négatif = expiré).
    """
    jour = _jour(aujourd_hui)
    query = """
    SELECT fournisseur, remise_negociee_pct AS remise, date(date_fin_accord) AS date_fin,
           CAST(julianday(date(date_fin_accord)) - julianday(?) AS INTEGER) AS jours_restants
    FROM accord_fournisseur
    WHERE date(date_fin_accord) < ? OR accord_actif = 0
    ORDER BY date_fin_accord
    """
    return execute_query(query, params=(jour, jour), base=base)


def accords_bientot_expires(jours=30, base=DATABASE, aujourd_hui=None):
    """Accords actifs qui expirent dans les `jours` prochains jours : préparer la renégociation.

    Retourne : fournisseur, remise %, date fin, jours restants.
    """
    jour, limite = _jour(aujourd_hui), _jour(aujourd_hui, jours)
    query = """
    SELECT fournisseur, remise_negociee_pct AS remise, date(date_fin_accord) AS date_fin,
           CAST(julianday(date(date_fin_accord)) - julianday(?) AS INTEGER) AS jours_restants
    FROM accord_fournisseur
    WHERE accord_actif = 1 AND date(date_fin_accord) BETWEEN ? AND ?
    ORDER BY date_fin_accord
    """
    return execute_query(query, params=(jour, jour, limite), base=base)


def produits_accord_expire(jours=30, base=DATABASE, aujourd_hui=None):
    """Produits dont l'accord fournisseur est expiré, désactivé ou expire bientôt.

    Retourne : ref_produit, designation, fournisseur, remise %, date fin, statut.
    """
    jour, limite = _jour(aujourd_hui), _jour(aujourd_hui, jours)
    query = """
    SELECT P.ref_produit, P.designation, P.fournisseur, A.remise_negociee_pct AS remise,
           date(A.date_fin_accord) AS date_fin,
           CASE
               WHEN date(A.date_fin_accord) < ? THEN 'EXPIRE'
               WHEN A.accord_actif = 0 THEN 'INACTIF'
               ELSE 'BIENTOT'
           END AS statut
    FROM produit P
    JOIN accord_fournisseur A ON P.fournisseur = A.fournisseur
    WHERE date(A.date_fin_accord) < ? OR A.accord_actif = 0
       OR (A.accord_actif = 1 AND date(A.date_fin_accord) BETWEEN ? AND ?)
    ORDER BY A.date_fin_accord, P.ref_produit
    """
    return execute_query(query, params=(jour, jour, jour, limite), base=base)


# =============================================================================
# DEVIS
# =============================================================================

def devis_sans_reponse(jours=10, jours_abandon=90, base=DATABASE, aujourd_hui=None):
    """Devis envoyés ou relancés depuis `jours` à `jours_abandon` jours, sans réponse : relancer.

    Au-delà de `jours_abandon` jours, ce n'est plus une relance : voir devis_sans_nouvelles().
    Retourne : n° devis, date, client, ville, montant, statut, relance, remarque,
               jours sans réponse. Les plus anciens d'abord.
    """
    jour, limite, abandon = _jour(aujourd_hui), _jour(aujourd_hui, -jours), _jour(aujourd_hui, -jours_abandon)
    query = """
    SELECT num_devis, date_devis, client, ville, montant, statut, relance, remarque,
           CAST(julianday(?) - julianday(date_devis) AS INTEGER) AS jours_sans_reponse
    FROM devis
    WHERE statut IN ('envoyé', 'relancé') AND date(date_devis) <= ? AND date(date_devis) >= ?
    ORDER BY date_devis
    """
    return execute_query(query, params=(jour, limite, abandon), base=base)


def devis_sans_nouvelles(jours_abandon=90, base=DATABASE, aujourd_hui=None):
    """Devis envoyés ou relancés depuis plus de `jours_abandon` jours : rappeler une dernière fois ou classer perdu.

    Retourne les mêmes colonnes que devis_sans_reponse(), les plus anciens d'abord.
    """
    jour, abandon = _jour(aujourd_hui), _jour(aujourd_hui, -jours_abandon)
    query = """
    SELECT num_devis, date_devis, client, ville, montant, statut, relance, remarque,
           CAST(julianday(?) - julianday(date_devis) AS INTEGER) AS jours_sans_reponse
    FROM devis
    WHERE statut IN ('envoyé', 'relancé') AND date(date_devis) < ?
    ORDER BY date_devis
    """
    return execute_query(query, params=(jour, abandon), base=base)


def devis_en_double(base=DATABASE):
    """Devis probablement en double : même client, même ouvrage, même montant.

    Retourne : le premier devis (n°, date, statut) et l'autre devis (n°, date, statut).
    Souvent un ancien devis resté « envoyé » alors que le nouveau est signé.
    """
    query = """
    SELECT a.num_devis, a.date_devis, a.statut, a.client, a.objet, a.montant,
           b.num_devis AS autre_devis, b.date_devis AS date_autre, b.statut AS statut_autre
    FROM devis a
    JOIN devis b ON a.client = b.client AND a.objet = b.objet AND a.montant = b.montant
                AND a.num_devis < b.num_devis
    ORDER BY a.num_devis
    """
    return execute_query(query, base=base)


# =============================================================================
# POSES
# =============================================================================

def poses_depassees(tolerance_pct=10, base=DATABASE):
    """Poses dont les heures réelles dépassent les prévues de plus de `tolerance_pct` %.

    Retourne : date, équipe, client, ville, ouvrage, heures prévues/réelles, écart %, cause.
    """
    query = """
    SELECT date_pose, equipe, client, ville, ouvrage, heures_prevues,
           heures_reelles, ecart_pct, note
    FROM planning_pose
    WHERE heures_reelles IS NOT NULL AND ecart_pct > ?
    ORDER BY ecart_pct DESC
    """
    return execute_query(query, params=(tolerance_pct,), base=base)


def depassements_par_cause(tolerance_pct=10, base=DATABASE):
    """Causes des dépassements de pose, regroupées : nombre de poses et écart moyen %."""
    query = """
    SELECT note AS cause, COUNT(*) AS nb_poses, ROUND(AVG(ecart_pct), 1) AS ecart_moyen
    FROM planning_pose
    WHERE heures_reelles IS NOT NULL AND ecart_pct > ?
    GROUP BY note
    ORDER BY nb_poses DESC
    """
    return execute_query(query, params=(tolerance_pct,), base=base)


def ouvrages_sous_estimes(tolerance_pct=10, base=DATABASE):
    """Ouvrages dont l'écart moyen de pose dépasse `tolerance_pct` % : leur temps catalogue est trop court.

    Retourne : ouvrage, poses (avec heures réelles), poses dépassées, écart moyen %, heures en plus.
    """
    query = """
    SELECT ouvrage, COUNT(*) AS nb_poses, SUM(ecart_pct > ?) AS nb_depassees,
           ROUND(AVG(ecart_pct), 1) AS ecart_moyen,
           ROUND(SUM(heures_reelles - heures_prevues), 1) AS heures_en_plus
    FROM planning_pose
    WHERE heures_reelles IS NOT NULL
    GROUP BY ouvrage
    HAVING AVG(ecart_pct) > ?
    ORDER BY ecart_moyen DESC
    """
    return execute_query(query, params=(tolerance_pct, tolerance_pct), base=base)


def poses_sans_heures_reelles(base=DATABASE, aujourd_hui=None):
    """Poses passées dont les heures réelles n'ont pas été saisies.

    Retourne : date, équipe, client, ville, ouvrage, heures prévues, note.
    """
    query = """
    SELECT date_pose, equipe, client, ville, ouvrage, heures_prevues, note
    FROM planning_pose
    WHERE heures_reelles IS NULL AND date(date_pose) <= ?
    ORDER BY date_pose
    """
    return execute_query(query, params=(_jour(aujourd_hui),), base=base)


# =============================================================================
# COMPTABILITÉ
# =============================================================================

def ecritures_compta_anomalies(base=DATABASE):
    """Écritures comptables signalées au nettoyage (aucun montant, débit et crédit remplis…)."""
    query = """
    SELECT date_ecriture, journal, piece, libelle, client, debit, credit, anomalie
    FROM ecriture_compta
    WHERE anomalie IS NOT NULL AND anomalie <> ''
    ORDER BY date_ecriture
    """
    return execute_query(query, base=base)


# =============================================================================
# FORMAT COMMUN
# =============================================================================

def _lignes(tableau):
    """DataFrame → liste de dicts compatible JSON (NaN → None)."""
    return json.loads(tableau.to_json(orient="records", force_ascii=False))


def toutes_les_alertes(jours_accord=30, jours_devis=10, tolerance_pct=10, jours_abandon=90,
                       base=DATABASE, aujourd_hui=None):
    """Toutes les alertes au même format : {code, titre, niveau, nombre, action, lignes}."""
    definitions = [
        ("accords_expires", "Accords fournisseurs expirés ou inactifs", "critique",
         "Renouveler l'accord ou changer de fournisseur.",
         accords_expires(base=base, aujourd_hui=aujourd_hui)),
        ("accords_bientot_expires", f"Accords qui expirent dans les {jours_accord} jours", "attention",
         "Préparer la renégociation avant l'échéance.",
         accords_bientot_expires(jours_accord, base=base, aujourd_hui=aujourd_hui)),
        ("produits_accord_expire", "Produits touchés par un accord expiré ou bientôt expiré", "attention",
         "Vérifier la remise appliquée à ces produits dans les devis.",
         produits_accord_expire(jours_accord, base=base, aujourd_hui=aujourd_hui)),
        ("devis_sans_reponse", f"Devis à relancer : sans réponse depuis {jours_devis} à {jours_abandon} jours",
         "attention", "Relancer le client.",
         devis_sans_reponse(jours_devis, jours_abandon, base=base, aujourd_hui=aujourd_hui)),
        ("devis_sans_nouvelles", f"Devis sans nouvelles depuis plus de {jours_abandon} jours", "attention",
         "Rappeler le client une dernière fois ou classer le devis perdu.",
         devis_sans_nouvelles(jours_abandon, base=base, aujourd_hui=aujourd_hui)),
        ("devis_en_double", "Devis probablement en double", "info",
         "Vérifier : classer l'ancien devis si le nouveau le remplace.",
         devis_en_double(base=base)),
        ("ecritures_compta_anomalies", "Écritures comptables à corriger", "attention",
         "Corriger l'écriture avec le cabinet comptable.",
         ecritures_compta_anomalies(base=base)),
        ("poses_depassees", f"Poses dépassées de plus de {tolerance_pct} %", "info",
         "Analyser les causes et ajuster les temps de pose du catalogue.",
         poses_depassees(tolerance_pct, base=base)),
        ("ouvrages_sous_estimes", f"Ouvrages dont la pose dépasse en moyenne de plus de {tolerance_pct} %", "info",
         "Allonger le temps de pose de ces ouvrages dans le catalogue.",
         ouvrages_sous_estimes(tolerance_pct, base=base)),
        ("causes_depassement", "Causes des dépassements de pose", "info",
         "Traiter d'abord les causes les plus fréquentes.",
         depassements_par_cause(tolerance_pct, base=base)),
        ("poses_sans_heures_reelles", "Poses passées sans heures réelles", "info",
         "Saisir les heures réelles pour suivre les écarts.",
         poses_sans_heures_reelles(base=base, aujourd_hui=aujourd_hui)),
    ]
    return [
        {"code": code, "titre": titre, "niveau": niveau, "nombre": len(tableau),
         "action": action, "lignes": _lignes(tableau)}
        for code, titre, niveau, action, tableau in definitions
    ]


# =============================================================================
# AFFICHAGE
# =============================================================================

def main():
    """Affiche toutes les alertes dans le terminal."""
    for alerte in toutes_les_alertes():
        print("\n" + "=" * 80)
        print(f"[{alerte['niveau'].upper()}] {alerte['titre']} : {alerte['nombre']}")
        print(f"Action : {alerte['action']}")
        print("-" * 80)
        if alerte["nombre"]:
            print(pd.DataFrame(alerte["lignes"]).to_string(index=False))
        else:
            print("Rien à signaler.")
    print("\n" + "=" * 80)


if __name__ == "__main__":
    main()
