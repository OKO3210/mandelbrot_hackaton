"""Indicateurs de pilotage : devis, chiffre d'affaires, produits, équipes.

Chaque fonction lit la base SQLite et renvoie un DataFrame (ou un dict pour les KPI).
Aucun affichage graphique : on affiche seulement les tableaux dans __main__.

Lancement :
    python -m features.indicateurs   (depuis la racine du projet)
"""

import os

try:
    from features.sql import execute_query  # lancé avec python -m
except ModuleNotFoundError:
    from sql import execute_query  # lancé directement (bouton ▶)

# Chemin calculé depuis l'emplacement du fichier
RACINE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
DATABASE = os.path.join(RACINE, "data", "clean", "base.db")


# =============================================================================
# 1. KPI globaux
# =============================================================================

def kpi_globaux(base=DATABASE):
    """Chiffres clés de l'entreprise, dans un dict.

    Sert à : avoir la vue d'ensemble en une ligne (devis, CA signé, CA facturé...).
    taux_signature_pct = signés / (signés + perdus) : les devis encore en cours
    (envoyé, relancé, brouillon) ne comptent pas, ils ne sont pas tranchés.
    """
    query = """
    SELECT
        (SELECT COUNT(*) FROM devis)                                    AS nb_devis,
        (SELECT SUM(montant) FROM devis)                                AS montant_total_devis,
        (SELECT COUNT(*) FROM devis WHERE statut = 'signé')             AS nb_signes,
        (SELECT SUM(montant) FROM devis WHERE statut = 'signé')         AS ca_signe,
        (SELECT ROUND(100.0 * SUM(statut = 'signé')
                / NULLIF(SUM(statut IN ('signé', 'perdu')), 0), 1)
         FROM devis)                                                    AS taux_signature_pct,
        (SELECT SUM(credit) FROM ecriture_compta WHERE journal = 'VE')  AS ca_facture,
        (SELECT SUM(debit)  FROM ecriture_compta WHERE journal = 'AC')  AS total_achats,
        (SELECT COUNT(*) FROM ecriture_compta WHERE anomalie IS NOT NULL) AS nb_anomalies_compta
    """
    return execute_query(query, base=base).iloc[0].to_dict()


# =============================================================================
# 2. Devis par statut
# =============================================================================

def devis_par_statut(base=DATABASE):
    """Nombre et montant des devis pour chaque statut (NULL affiché "inconnu")."""
    query = """
    SELECT COALESCE(statut, 'inconnu') AS statut,
           COUNT(*)                    AS nb,
           SUM(montant)                AS montant_total
    FROM devis
    GROUP BY COALESCE(statut, 'inconnu')
    ORDER BY nb DESC
    """
    return execute_query(query, base=base)


# =============================================================================
# 3. Devis par mois
# =============================================================================

def devis_par_mois(base=DATABASE):
    """Activité commerciale mois par mois : devis émis, montant, devis signés."""
    query = """
    SELECT COALESCE(substr(date_devis, 1, 7), 'inconnu') AS mois,
           COUNT(*)                                      AS nb,
           SUM(montant)                                  AS montant,
           SUM(statut = 'signé')                         AS nb_signes
    FROM devis
    GROUP BY COALESCE(substr(date_devis, 1, 7), 'inconnu')
    ORDER BY mois
    """
    return execute_query(query, base=base)


# =============================================================================
# 4. CA signé (devis) vs CA facturé (compta)
# =============================================================================

def ca_signe_vs_facture(base=DATABASE):
    """Par client : ce qui a été signé en devis, ce qui a été facturé en compta.

    Sert à : repérer les devis signés jamais facturés (ecart négatif) ou les
    factures sans devis signé (ecart positif). ecart = ca_facture - ca_signe.
    Chaque côté est agrégé AVANT la jointure pour ne pas multiplier les lignes,
    et la liste des clients vient des deux côtés (un client peut n'être que d'un côté).
    Les lignes sans nom de client ne peuvent pas être rapprochées : elles sont exclues.
    """
    query = """
    WITH signe AS (
        SELECT client, SUM(montant) AS ca_signe
        FROM devis
        WHERE statut = 'signé' AND client IS NOT NULL
        GROUP BY client
    ),
    facture AS (
        SELECT client, SUM(credit) AS ca_facture
        FROM ecriture_compta
        WHERE journal = 'VE' AND client IS NOT NULL
        GROUP BY client
    ),
    clients AS (
        SELECT client FROM signe
        UNION
        SELECT client FROM facture
    )
    SELECT c.client,
           COALESCE(s.ca_signe, 0)                                 AS ca_signe,
           COALESCE(f.ca_facture, 0)                               AS ca_facture,
           ROUND(COALESCE(f.ca_facture, 0) - COALESCE(s.ca_signe, 0), 2) AS ecart
    FROM clients c
    LEFT JOIN signe   s ON s.client = c.client
    LEFT JOIN facture f ON f.client = c.client
    ORDER BY ecart
    """
    return execute_query(query, base=base)


# =============================================================================
# 5. Produits les plus demandés
# =============================================================================

def top_produits(base=DATABASE):
    """Produits les plus présents dans les devis, et combien ont été signés."""
    query = """
    SELECT l.produit,
           COUNT(DISTINCT l.num_devis)                                  AS nb_devis,
           COUNT(DISTINCT CASE WHEN d.statut = 'signé' THEN l.num_devis END) AS nb_devis_signes
    FROM ligne_devis l
    JOIN devis d ON d.num_devis = l.num_devis
    GROUP BY l.produit
    ORDER BY nb_devis DESC
    """
    return execute_query(query, base=base)


# =============================================================================
# 6. Activité des équipes de pose
# =============================================================================

def activite_equipes(base=DATABASE):
    """Par équipe : nombre de poses, heures prévues/réelles, écart moyen en %.

    Les heures vides restent NULL dans la base : SUM et AVG les ignorent.
    """
    query = """
    SELECT equipe,
           COUNT(*)                    AS nb_poses,
           SUM(heures_prevues)         AS heures_prevues,
           SUM(heures_reelles)         AS heures_reelles,
           ROUND(AVG(ecart_pct), 1)    AS ecart_moyen_pct
    FROM planning_pose
    GROUP BY equipe
    ORDER BY nb_poses DESC
    """
    return execute_query(query, base=base)


# =============================================================================
# AFFICHAGE
# =============================================================================

def main():
    """Affiche tous les indicateurs avec un titre."""
    print("\n=== KPI globaux ===")
    for nom, valeur in kpi_globaux().items():
        print(f"  {nom} : {valeur}")

    print("\n=== Devis par statut ===")
    print(devis_par_statut())

    print("\n=== Devis par mois ===")
    print(devis_par_mois())

    print("\n=== CA signé vs CA facturé (par client) ===")
    print(ca_signe_vs_facture())

    print("\n=== Produits les plus demandés ===")
    print(top_produits())

    print("\n=== Activité des équipes ===")
    print(activite_equipes())


if __name__ == "__main__":
    main()
