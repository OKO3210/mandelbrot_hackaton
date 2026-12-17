"""Nettoyage du référentiel des Ateliers Michel.

Chaque table a sa fonction : elle prend un onglet Excel (et la base), nettoie,
enregistre en CSV + SQLite, et renvoie le nom de la table créée.

Lancement (marche depuis n'importe quel dossier, y compris avec le bouton ▶ de VSCode) :
    python -m features.nettoyage_referentiel   (depuis la racine du projet)
    python features/nettoyage_referentiel.py
"""

import os
import sqlite3

import pandas as pd

# Dossier racine du projet = un cran au-dessus de features/ (marche quel que soit le dossier de lancement)
RACINE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))

REFERENTIEL_MICHEL = os.path.join(RACINE, "data", "raw", "06-Referentiel-Ateliers","2-Referentiels-Ateliers-Michel.xlsx")
DOSSIER_CLEAN = os.path.join(RACINE, "data", "clean")
DATABASE = os.path.join(DOSSIER_CLEAN, "base.db")



# Fonctions auxiliaires
def colonnes_clean(table):
    """Noms de colonnes en snake_case : "Prix_Achat_HT" -> "prix_achat_ht"."""
    table.columns = table.columns.str.strip().str.lower().str.replace(" ", "_")
    return table


def delete_space(table):
    """Retire les espaces superflus (début/fin, doublés, insécables) dans toutes les colonnes texte."""
    for colonne in table.select_dtypes(include=["object", "string"]).columns:
        table[colonne] = table[colonne].map(lambda v: " ".join(v.split()) if isinstance(v, str) else v)
    return table


def transform_prctg(serie):
    """'5,5%' -> 5.5 ; '20,0%' -> 20.0. Valeur illisible -> NaN."""
    texte = serie.astype(str).str.replace("%", "").str.replace(",", ".").str.strip()
    return pd.to_numeric(texte, errors="coerce")


def transform_number(serie, refs):
    """'1 470,00 €' -> 1470.0 ; '2,5 h' -> 2.5 ; '1,30' -> 1.3.

    Illisible -> NaN + avertissement. `refs` sert à dire quelle ligne pose problème.
    """
    texte = (
        serie.astype(str)
        .str.replace(r"[^0-9,.\-]", "", regex=True)  # on garde seulement chiffres, virgule, point, signe -
        .str.replace(",", ".")                       # virgule française -> point
    )
    nombres = pd.to_numeric(texte, errors="coerce")

    # Il y avait une valeur dans l'Excel mais on n'a pas réussi à la lire -> on prévient
    illisibles = serie.notna() & nombres.isna()
    for ref, valeur in zip(refs[illisibles], serie[illisibles]):
        print(f"  ⚠️ {serie.name} illisible pour {ref} : {valeur!r} -> NULL")
    return nombres


def save_table(table, nom_table, base):
    """Écrit la table en CSV (data/clean/) et dans la base SQLite, puis renvoie son nom."""
    table.to_csv(f"{DOSSIER_CLEAN}/{nom_table}.csv", index=False)
    with sqlite3.connect(base) as connexion:
        table.to_sql(nom_table, connexion, if_exists="replace", index=False)
    print(f"  {nom_table} : {len(table)} lignes")
    return nom_table


def read_table(nom_table, base):
    """Relit une table déjà enregistrée dans la base."""
    with sqlite3.connect(base) as connexion:
        return pd.read_sql(f"SELECT * FROM {nom_table}", connexion)



# Fonction de nettoyage pour chaque table du référentiel


## 1. Table de correspondance catégorie produit -> règle
def creer_categorie_regle(base=DATABASE):
    """Table de correspondance catégorie produit -> règle, écrite à la main."""
    correspondance = [
        ("Fenêtres Alu",          "RGE-FEN-01"),
        ("Fenêtres PVC",          "RGE-FEN-01"),
        ("Fenêtres Bois",         "RGE-FEN-01"),
        ("Baies Vitrées",         "RGE-BAIE-02"),
        ("Portes d'entrée",       "RGE-PORTE-03"),
        ("Volets Roulants",       "RGE-VOLET-04"),
        ("Agencement sur mesure", "TVA-NEUF-AGENC-06"),  # mobilier -> TVA 20 %
    ]
    categorie_regle = pd.DataFrame(correspondance, columns=["categorie_produit", "id_regle"])
    return save_table(categorie_regle, "categorie_regle", base)


### 2. Table des accords fournisseurs
def creer_accords(onglet, base=DATABASE):
    """Onglet des accords fournisseurs -> table accord_fournisseur."""
    accords = pd.read_excel(REFERENTIEL_MICHEL, sheet_name=onglet)
    accords = colonnes_clean(accords)

    # Colonne inutile
    accords = accords.drop(columns=["note"], errors="ignore")
    accords = delete_space(accords)

    # "Oui" -> True, "Non" -> False
    accords["accord_actif"] = accords["accord_actif"].astype(str).str.strip().map({"Oui": True, "Non": False})
    accords["remise_negociee_pct"] = pd.to_numeric(accords["remise_negociee_pct"], errors="coerce").astype(float)
    # conversion en datetime
    accords["date_fin_accord"] = pd.to_datetime(
        accords["date_fin_accord"], format="mixed", dayfirst=True, errors="coerce" # mixed : accepte plusieurs formats de date
    )
    return save_table(accords, "accord_fournisseur", base)

### 3. Table des règles RGE
def creer_regles(onglet, base=DATABASE):
    """Onglet des règles RGE -> table regle_rge. Le seuil est gardé tel quel (texte)."""
    regles = pd.read_excel(
        REFERENTIEL_MICHEL,
        sheet_name=onglet,
        keep_default_na=False,  # garde le texte "N/A" tel qu'il est écrit dans l'Excel
        na_values=[""],         # seules les cellules vraiment vides deviennent NaN
    )
    regles = colonnes_clean(regles)
    regles = delete_space(regles)

    regles["taux_tva_applicable"] = transform_prctg(regles["taux_tva_applicable"])
    regles["majoration_temps_pose_pct"] = transform_prctg(regles["majoration_temps_pose_pct"])
    return save_table(regles, "regle_rge", base)


### 4. Table des produits
def creer_produits(onglet, base=DATABASE):
    """Onglet de la grille tarifaire -> table produit."""
    # "N/A" -> NaN ici : ces colonnes deviennent des nombres, elles ne peuvent pas contenir de texte
    produits = pd.read_excel(REFERENTIEL_MICHEL, sheet_name=onglet)
    produits = colonnes_clean(produits)
    produits = delete_space(produits)

    colonnes_nombres = [
        "prix_achat_ht", "prix_vente_base_ht", "taux_horaire_pose_ht",  # prix en €
        "temps_pose_heures",                                        # heures
        "coefficient_marge", "coef_uw_thermique",                   # coefficients
    ]
    for colonne in colonnes_nombres:
        produits[colonne] = transform_number(produits[colonne], produits["ref_produit"])
    return save_table(produits, "produit", base)



def main():
    os.makedirs(DOSSIER_CLEAN, exist_ok=True)  # crée data/clean/ s'il n'existe pas

    print("categorie_regle")
    creer_categorie_regle()

    print("accord_fournisseur")
    creer_accords("Accords_Fournisseurs")

    print("regle_rge")
    creer_regles("Regles_RGE_2026")

    print("produit")
    creer_produits("Grille_Tarifs_Fournisseurs")

    print(f"\nBase prête : {DATABASE}")


if __name__ == "__main__":
    main()
