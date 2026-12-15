"""Nettoyage des devis (onglet "suivi devis 2026 (vrai)").

Lancement :
    python -m features.nettoyage_devis   (depuis la racine du projet)
    python features/nettoyage_devis.py
"""

import os
import re
from datetime import datetime

import pandas as pd
import sqlite3

RACINE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
DEVIS_FILE = os.path.join(RACINE, "data", "raw", "01-Tableurs-de-Bruno", "SUIVI DEVIS 2026 v3 FINAL (2).xlsx")
DOSSIER_CLEAN = os.path.join(RACINE, "data", "clean")
DATABASE = os.path.join(DOSSIER_CLEAN, "base.db")


def parse_num_devis(val):
    """D2026-001, D2, 2026/7 -> D2026-XXX (3 chiffres)."""
    if pd.isna(val) or val == "":
        return None
    val = str(val).strip()
    # Extraire le DERNIER groupe de chiffres
    matches = re.findall(r'(\d+)', val)
    if not matches:
        return None
    num = int(matches[-1])  # dernier match
    return f"D2026-{num:03d}"


def parse_date_devis(val):
    """11/10, 17-10-26, 17/02/2026 -> AAAA-MM-JJ. Défaut année : 2026."""
    if pd.isna(val) or val == "":
        return None

    # Si déjà datetime Python, retourner formaté
    if isinstance(val, datetime):
        return val.strftime("%Y-%m-%d")

    val = str(val).strip()

    # Essayer plusieurs formats (jour en premier)
    formats = ["%d/%m/%Y", "%d/%m/%y", "%d-%m-%y", "%d/%m", "%d-%m"]
    for fmt in formats:
        try:
            dt = pd.to_datetime(val, format=fmt, dayfirst=True)
            # Si pas d'année fournie, utiliser 2026
            if "%Y" not in fmt and "%y" not in fmt:
                dt = dt.replace(year=2026)
            return dt.strftime("%Y-%m-%d")
        except:
            pass

    return None


def parse_client(val):
    """Strip + normaliser la casse : MME PASQUIER -> Mme Pasquier."""
    if pd.isna(val) or val == "":
        return None
    val = str(val).strip()
    if not val:
        return None
    # Normaliser les espaces
    val = " ".join(val.split())
    # .title() uniquement si tout est en majuscules
    if val.isupper():
        return val.title()
    return val


def parse_montant(val):
    """8 330€, 8600 €, 7920 -> float. Enlever espaces, €."""
    if pd.isna(val) or val == "":
        return None
    val = str(val).strip()
    # Enlever €, espaces, insécables
    val = val.replace("€", "").replace(" ", "").replace(" ", "")
    try:
        return float(val)
    except:
        return None


def parse_tva(val):
    """5,5 RGE, 5,5, 5.5%, 10, 20, ? -> float ou None."""
    if pd.isna(val) or val == "":
        return None
    val = str(val).strip().lower()

    # Mapping explicite
    if "?" in val or val == "":
        return None

    # Extraire le nombre avant le % ou avant le texte
    match = re.search(r'([\d,\.]+)', val)
    if not match:
        return None

    num_str = match.group(1).replace(",", ".")
    try:
        return float(num_str)
    except:
        return None


def parse_statut(val):
    """SIGNE/signé/ok -> signé ; envoyé/en attente -> envoyé ; relancé 2x -> relancé ; à refaire -> brouillon ; perdu -> perdu ; vide -> None."""
    if pd.isna(val) or val == "":
        return None
    val = str(val).strip().lower()

    if val in ["signe", "signé", "ok"]:
        return "signé"
    elif val in ["envoye", "envoyé", "en attente"]:
        return "envoyé"
    elif "relanc" in val:
        return "relancé"
    elif "refaire" in val or "brouillon" in val:
        return "brouillon"
    elif "perdu" in val:
        return "perdu"

    return None


def parse_relance(val):
    """2, oui, x -> True ; vide -> False."""
    if pd.isna(val) or val == "":
        return False
    val = str(val).strip().lower()
    return val in ["2", "oui", "x"]


def creer_ligne_devis(devis_final, base=DATABASE):
    """Crée la table ligne_devis : éclate "objet" sur les virgules."""
    ligne_devis = devis_final[["num_devis", "objet"]].copy()
    ligne_devis = ligne_devis.rename(columns={"objet": "produit"})
    ligne_devis["produit"] = ligne_devis["produit"].str.split(",")
    ligne_devis = ligne_devis.explode("produit")
    ligne_devis["produit"] = ligne_devis["produit"].str.strip()
    ligne_devis = ligne_devis[ligne_devis["produit"] != ""]

    ligne_devis.to_csv(f"{DOSSIER_CLEAN}/ligne_devis.csv", index=False)
    with sqlite3.connect(base) as connexion:
        ligne_devis.to_sql("ligne_devis", connexion, if_exists="replace", index=False)

    print(f"  Ligne_devis : {len(ligne_devis)} lignes")


def nettoyer_devis(onglet=0, base=DATABASE):
    """Nettoie l'onglet des devis et crée la table devis."""

    # Lire l'onglet (header à la ligne 1)
    devis = pd.read_excel(DEVIS_FILE, sheet_name=onglet, header=1)
    devis.columns = devis.columns.str.strip()

    nb_avant = len(devis)

    # Supprimer les lignes entièrement vides
    devis = devis.dropna(how="all")

    # Renommer les colonnes pour manipulation
    devis = devis.rename(columns={"N°": "num_devis", "date": "date_devis", "TVA?": "tva"})

    # Nettoyer les colonnes
    devis["num_devis"] = devis["num_devis"].apply(parse_num_devis)
    devis["date_devis"] = devis["date_devis"].apply(parse_date_devis)
    devis["client"] = devis["client"].apply(parse_client)
    devis["ville"] = devis["ville"].fillna("").apply(lambda x: str(x).strip() if pd.notna(x) else None)
    devis["montant"] = devis["montant"].apply(parse_montant)
    devis["tva"] = devis["tva"].apply(parse_tva)
    devis["statut"] = devis["statut"].apply(parse_statut)
    devis["relance"] = devis["relance"].apply(parse_relance)
    devis["remarque"] = devis["remarque"].fillna("").apply(lambda x: str(x).strip() if pd.notna(x) else "")
    devis["objet"] = devis["objet"].fillna("").apply(lambda x: str(x).strip() if pd.notna(x) else "")

    # Supprimer UNIQUEMENT les lignes marquées "DOUBLON" (pas "doublon ?")
    doublons_a_supprimer = []
    for idx, row in devis.iterrows():
        remarque = str(row.get("remarque", "")).upper()
        if remarque == "DOUBLON":
            # Chercher si une autre ligne a le même num_devis, client, montant
            autres = devis[(devis["num_devis"] == row["num_devis"]) &
                          (devis["client"] == row["client"]) &
                          (devis["montant"] == row["montant"]) &
                          (devis.index != idx)]
            if len(autres) > 0:
                doublons_a_supprimer.append(idx)

    nb_doublons = len(doublons_a_supprimer)
    devis = devis.drop(doublons_a_supprimer)

    # Sauvegarder
    devis_final = devis[["num_devis", "date_devis", "client", "ville", "montant", "tva", "statut", "relance", "remarque", "objet"]]
    devis_final.to_csv(f"{DOSSIER_CLEAN}/devis.csv", index=False)
    with sqlite3.connect(base) as connexion:
        devis_final.to_sql("devis", connexion, if_exists="replace", index=False)

    nb_apres = len(devis_final)
    print(f"  Devis : {nb_apres} lignes ({nb_avant} avant, {nb_doublons} doublons supprimés)")

    # Créer table ligne_devis
    creer_ligne_devis(devis_final, base)
    return "devis"


def main():
    """Nettoie les devis et affiche les stats."""
    os.makedirs(DOSSIER_CLEAN, exist_ok=True)
    nettoyer_devis()
if __name__ == "__main__":
    main()
