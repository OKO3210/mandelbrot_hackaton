"""Nettoyage de l'export comptable du cabinet -> table ecriture_compta.

Lancement :
    python -m features.nettoyage_compta   (depuis la racine du projet)
"""

import os
import sqlite3

import pandas as pd

try:
    from features.nettoyage_devis import parse_client  # lancé avec python -m
except ModuleNotFoundError:
    from nettoyage_devis import parse_client  # lancé directement (bouton ▶)

RACINE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
COMPTA_FILE = os.path.join(RACINE, "data", "raw", "02-Comptabilite", "export_compta_2026_cabinet.csv")
DOSSIER_CLEAN = os.path.join(RACINE, "data", "clean")
DATABASE = os.path.join(DOSSIER_CLEAN, "base.db")


def parse_date_ecriture(val):
    """'20261022' -> '2026-10-22'. Illisible -> None."""
    date = pd.to_datetime(str(val).strip(), format="%Y%m%d", errors="coerce")
    return None if pd.isna(date) else date.strftime("%Y-%m-%d")


def parse_client_compta(libelle, journal):
    """Client uniquement pour les ventes : 'Fact M. Le Goff' -> 'M. Le Goff'."""
    if journal != "VE" or pd.isna(libelle):
        return None
    nom = str(libelle).strip()
    if nom.startswith("Fact "):
        nom = nom[len("Fact "):]
    return parse_client(nom)


def parse_anomalie(debit, credit):
    """Texte d'anomalie si débit/crédit incohérents, sinon None."""
    if pd.notna(debit) and pd.notna(credit):
        return "débit et crédit remplis"
    if pd.isna(debit) and pd.isna(credit):
        return "aucun montant"
    return None


def nettoyer_compta(base=DATABASE):
    """Lit l'export comptable, nettoie, enregistre en CSV + SQLite (aucune ligne supprimée)."""
    brut = pd.read_csv(COMPTA_FILE, sep=";", decimal=",", encoding="latin-1", skiprows=1)
    brut.columns = brut.columns.str.strip()

    compta = pd.DataFrame()
    compta["journal"] = brut["JournalCode"].astype(str).str.strip()
    compta["date_ecriture"] = brut["EcritureDate"].apply(parse_date_ecriture)
    compta["compte"] = brut["CompteNum"].astype(str).str.strip()
    compta["compte_lib"] = brut["CompteLib"].astype(str).str.strip()
    compta["piece"] = brut["PieceRef"].astype(str).str.strip()
    compta["libelle"] = brut["EcritureLib"].astype(str).str.strip()

    # Client : seulement pour le journal des ventes
    compta["client"] = [parse_client_compta(l, j) for l, j in zip(brut["EcritureLib"], compta["journal"])]

    # Montants : vide -> NULL (jamais 0)
    compta["debit"] = pd.to_numeric(brut["Debit"], errors="coerce")
    compta["credit"] = pd.to_numeric(brut["Credit"], errors="coerce")

    # montant = credit - debit, NULL traité comme 0
    compta["montant"] = compta["credit"].fillna(0) - compta["debit"].fillna(0)

    compta["anomalie"] = [parse_anomalie(d, c) for d, c in zip(compta["debit"], compta["credit"])]

    compta.to_csv(f"{DOSSIER_CLEAN}/ecriture_compta.csv", index=False)
    with sqlite3.connect(base) as connexion:
        compta.to_sql("ecriture_compta", connexion, if_exists="replace", index=False)

    print(f"  ecriture_compta : {len(compta)} lignes")
    return "ecriture_compta"


def main():
    """Nettoie l'export comptable et affiche des contrôles."""
    os.makedirs(DOSSIER_CLEAN, exist_ok=True)
    nettoyer_compta()


if __name__ == "__main__":
    main()
