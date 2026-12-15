"""Nettoyage du planning des poses (onglet "planning poses").

Lancement :
    python -m features.nettoyage_poses   (depuis la racine du projet)
    python features/nettoyage_poses.py
"""

import os
import re
from datetime import date

import pandas as pd
import sqlite3

from nettoyage_devis import parse_client

RACINE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
PLANNING_FILE = os.path.join(RACINE, "data", "raw", "01-Tableurs-de-Bruno", "planning poses 2026.xlsx")
DOSSIER_CLEAN = os.path.join(RACINE, "data", "clean")
DATABASE = os.path.join(DOSSIER_CLEAN, "base.db")


def parse_semaine(val):
    """S2 -> 2."""
    if pd.isna(val) or val == "":
        return None
    val = str(val).strip().upper()
    match = re.search(r'(\d+)', val)
    if match:
        return int(match.group(1))
    return None


def parse_jour(val):
    """lun/lundi -> lundi, mar/Mardi -> mardi, etc."""
    if pd.isna(val) or val == "":
        return None
    val = str(val).strip().lower()

    mapping = {
        "lun": "lundi", "lundi": "lundi",
        "mar": "mardi", "mardi": "mardi",
        "mer": "mercredi", "mercredi": "mercredi",
        "jeu": "jeudi", "jeudi": "jeudi",
        "ven": "vendredi", "vendredi": "vendredi",
    }
    return mapping.get(val, None)


def jour_to_num(jour):
    """lundi -> 1, mardi -> 2, ..., vendredi -> 5."""
    mapping = {"lundi": 1, "mardi": 2, "mercredi": 3, "jeudi": 4, "vendredi": 5}
    return mapping.get(jour, None)


def parse_date_pose(semaine, jour):
    """Construire date_pose avec date.fromisocalendar(2026, semaine, jour_num)."""
    if pd.isna(semaine) or pd.isna(jour):
        return None

    jour_num = jour_to_num(jour)
    if jour_num is None:
        return None

    try:
        dt = date.fromisocalendar(2026, int(semaine), jour_num)
        return dt.strftime("%Y-%m-%d")
    except:
        return None


def parse_heures(val):
    """Float ; vide -> None (jamais 0)."""
    if pd.isna(val) or val == "":
        return None
    try:
        h = float(str(val).strip())
        return h if h != 0 else None
    except:
        return None


def parse_ecart_pct(heures_reelles, heures_prevues):
    """(heures_reelles - heures_prevues) / heures_prevues * 100, arrondi à 1 décimale."""
    if pd.isna(heures_reelles) or pd.isna(heures_prevues) or heures_prevues == 0:
        return None
    return round((heures_reelles - heures_prevues) / heures_prevues * 100, 1)


def nettoyer_poses(onglet="planning poses", base=DATABASE):
    """Nettoie l'onglet des poses et crée la table planning_pose."""

    # Lire l'onglet
    poses = pd.read_excel(PLANNING_FILE, sheet_name=onglet, header=1)
    poses.columns = poses.columns.str.strip()

    nb_avant = len(poses)

    # Supprimer les lignes entièrement vides
    poses = poses.dropna(how="all")

    # Nettoyer les colonnes
    poses["semaine"] = poses["semaine"].apply(parse_semaine)
    poses["jour"] = poses["jour"].apply(parse_jour)
    poses["date_pose"] = poses.apply(lambda row: parse_date_pose(row["semaine"], row["jour"]), axis=1)
    poses["equipe"] = poses["équipe"].fillna("").apply(lambda x: str(x).strip() if pd.notna(x) else None)
    poses["client"] = poses["client"].apply(parse_client)
    poses["ville"] = poses["adresse"].fillna("").apply(lambda x: str(x).strip() if pd.notna(x) else None)
    poses["ouvrage"] = poses["ouvrage"].fillna("").apply(lambda x: str(x).strip() if pd.notna(x) else None)
    poses["note"] = poses["note"].fillna("").apply(lambda x: str(x).strip() if pd.notna(x) else None)
    poses["heures_prevues"] = poses["heures prévues"].apply(parse_heures)
    poses["heures_reelles"] = poses["heures réelles"].apply(parse_heures)
    poses["ecart_pct"] = poses.apply(lambda row: parse_ecart_pct(row["heures_reelles"], row["heures_prevues"]), axis=1)

    # Sauvegarder
    poses_final = poses[["semaine", "jour", "date_pose", "equipe", "client", "ville", "ouvrage", "heures_prevues", "heures_reelles", "ecart_pct", "note"]]
    poses_final.to_csv(f"{DOSSIER_CLEAN}/planning_pose.csv", index=False)
    with sqlite3.connect(base) as connexion:
        poses_final.to_sql("planning_pose", connexion, if_exists="replace", index=False)

    nb_apres = len(poses_final)
    print(f"  Planning_pose : {nb_apres} lignes ({nb_avant} avant)")
    return "planning_pose"


def main():
    """Nettoie les poses et affiche les stats."""
    os.makedirs(DOSSIER_CLEAN, exist_ok=True)
    nettoyer_poses()
    

if __name__ == "__main__":
    main()
