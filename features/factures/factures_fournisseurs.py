"""Extrait les factures fournisseurs vers deux CSV et deux tables SQLite."""

import argparse
import csv
import re
import sqlite3
import subprocess
from datetime import datetime
from decimal import Decimal, InvalidOperation, ROUND_HALF_UP
from pathlib import Path


CENTIME = Decimal("0.01")
MONTANT = r"([\d\s.,]+)"
ENTETE = re.compile(r"d[ée]signation.*?PU", re.I)


def montant(texte):
    brut = texte.replace(" ", "").replace("\u202f", "").replace(",", ".")
    try:
        return Decimal(brut).quantize(CENTIME, rounding=ROUND_HALF_UP)
    except InvalidOperation:
        return None


def texte_ocr(fichier):
    resultat = subprocess.run(
        ["tesseract", str(fichier), "stdout", "-l", "eng", "--psm", "6", "tsv"],
        capture_output=True, text=True, check=True, timeout=30,
    )
    lignes = {}
    for ligne in csv.DictReader(resultat.stdout.splitlines(), delimiter="\t"):
        if ligne["level"] != "5" or not ligne["text"].strip():
            continue
        cle = (ligne["page_num"], ligne["block_num"], ligne["par_num"], ligne["line_num"])
        lignes.setdefault(cle, []).append((int(ligne["left"]), ligne["text"].strip()))
    return [sorted(mots) for mots in lignes.values()]


def lire_facture(fichier):
    lignes_ocr = texte_ocr(fichier)
    textes = [" ".join(mot for _, mot in ligne) for ligne in lignes_ocr]
    complet = "\n".join(textes)
    alertes = []
    fournisseur = textes[0].split("FACTURE")[0].strip() if textes else ""
    numero = re.search(r"FACTURE\s*N[°o]?\s*([^\s]+)", complet, re.I)
    date = re.search(r"Date\s*:\s*(\d{2}/\d{2}/\d{4})", complet, re.I)
    client = re.search(r"Client\s*:\s*(.+)", complet, re.I)
    total_ht = re.search(r"Total\s*HT\s*:\s*" + MONTANT, complet, re.I)
    taxe = re.search(r"TVA\s*(\d+[.,]?\d*)\s*%\s*:\s*" + MONTANT, complet, re.I)
    ttc = re.search(r"TTC\s*:\s*" + MONTANT, complet, re.I)
    identifiant = f"{fournisseur}|{numero.group(1)}" if fournisseur and numero else fichier.stem
    colonnes = None
    produits = []
    for mots in lignes_ocr:
        ligne = " ".join(mot for _, mot in mots)
        if ENTETE.search(ligne):
            colonnes = [(x, mot.lower()) for x, mot in mots]
            continue
        if colonnes is None or re.search(r"Total\s*HT|TVA\s*\d|TTC\s*:", ligne, re.I):
            if re.search(r"Total\s*HT", ligne, re.I):
                colonnes = None
            continue
        # Les colonnes sont identifiées par leur position sur le scan, pas par les
        # espaces OCR qui varient selon le fournisseur et la qualité de l'image.
        debut_designation = next((x for x, mot in colonnes if "signation" in mot), None)
        debut_prix = next((x for x, mot in colonnes if mot.startswith("pu")), None)
        if debut_designation is None or debut_prix is None:
            continue
        ref = " ".join(mot for x, mot in mots if x < debut_designation - 12 and mot != "_")
        centre = [(x, mot) for x, mot in mots if debut_designation - 12 <= x < debut_prix]
        prix = [mot for x, mot in mots if x >= debut_prix - 8]
        if not ref or not centre:
            continue
        pu = montant(prix[0]) if prix else None
        if pu is None:
            alertes.append(f"Prix unitaire illisible : {ligne}")
        quantites = [(x, mot) for x, mot in centre if re.fullmatch(r"\d+", mot) and x >= debut_prix - 100]
        if not quantites:
            alertes.append(f"Quantité illisible : {ligne}")
            qx = debut_prix - 100
            qtexte = ""
        else:
            qx, qtexte = quantites[-1]
        designation = " ".join(mot.lstrip("_") for x, mot in centre if x < qx).strip()
        designation = designation.replace("Fenétre", "Fenêtre").replace("fenétre", "fenêtre")
        if not designation:
            alertes.append(f"Désignation illisible : {ligne}")
            continue
        quantite = int(qtexte) if qtexte else None
        produits.append({"id_facture": identifiant, "num_facture": numero.group(1) if numero else None,
                         "reference_originale": ref,
                         "reference_normalisee": re.sub(r"[^A-Z0-9]", "", ref.upper()),
                         "designation": designation, "quantite": quantite,
                         "quantite_proposee": None, "prix_unitaire_ht": str(pu) if pu is not None else None,
                         "montant_ht_calcule": str(pu * quantite) if pu is not None and quantite is not None else None})
    ht = montant(total_ht.group(1)) if total_ht else None
    tva = montant(taxe.group(2)) if taxe else None
    total = montant(ttc.group(1)) if ttc else None
    somme = sum((Decimal(p["montant_ht_calcule"]) for p in produits if p["montant_ht_calcule"]), Decimal("0"))
    lignes_sans_quantite = [p for p in produits if p["quantite"] is None]
    if ht is not None and len(lignes_sans_quantite) == 1:
        produit = lignes_sans_quantite[0]
        prix_unitaire = Decimal(produit["prix_unitaire_ht"]) if produit["prix_unitaire_ht"] else Decimal("0")
        reste = ht - somme
        if prix_unitaire > 0 and reste > 0:
            quantite_deduite = reste / prix_unitaire
            if quantite_deduite == int(quantite_deduite) and 1 <= quantite_deduite <= 999:
                produit["quantite_proposee"] = int(quantite_deduite)
                alertes.append(
                    f"Quantité {produit['quantite_proposee']} proposée par le total HT pour "
                    f"{produit['reference_originale']} : à confirmer sur le scan"
                )
    if not produits:
        alertes.append("Aucune ligne de produit reconnue")
    lignes_completes = bool(produits) and all(p["montant_ht_calcule"] is not None for p in produits)
    controle_lignes = ht is not None and lignes_completes and abs(somme - ht) <= Decimal("0.05")
    if ht is not None and lignes_completes and not controle_lignes:
        alertes.append(f"Écart lignes/HT : {somme - ht:+.2f} €")
    controle_totaux = ht is not None and tva is not None and total is not None and abs(ht + tva - total) <= CENTIME
    if all(v is not None for v in (ht, tva, total)) and not controle_totaux:
        alertes.append(f"Écart HT + TVA/TTC : {ht + tva - total:+.2f} €")
    try:
        date_iso = datetime.strptime(date.group(1), "%d/%m/%Y").date().isoformat() if date else None
    except ValueError:
        date_iso = None
    if any(v is None for v in (ht, tva, total)) or not numero or not date_iso or not fournisseur or not taxe:
        alertes.append("Champ de facture manquant ou illisible")
    if not lignes_completes and produits:
        alertes.append("Contrôle des lignes impossible : quantité ou prix à confirmer")
    controle_ok = bool(controle_lignes and controle_totaux and numero and date_iso and fournisseur and taxe and not alertes)
    mention = " ".join(t for t in textes if re.search(r"pay[ée]|voir avoir", t, re.I))
    facture = {"id_facture": identifiant, "fichier_source": fichier.name,
               "fournisseur": fournisseur or None, "numero": numero.group(1) if numero else None,
               "date": date_iso,
               "client": client.group(1) if client else "", "total_ht": str(ht) if ht is not None else "",
               "taux_tva": taxe.group(1).replace(",", ".") if taxe else "",
               "montant_tva": str(tva) if tva is not None else "",
               "total_ttc": str(total) if total is not None else "",
               "mention_paiement_ou_avoir": mention, "anomalies": " | ".join(alertes),
               "controle_ok": controle_ok}
    return facture, produits


def valeur_sql(valeur):
    return float(valeur) if valeur is not None and valeur != "" else None


def enregistrer_sqlite(base, factures, produits):
    """Remplace les deux tables en une transaction après extraction complète."""
    base.parent.mkdir(parents=True, exist_ok=True)
    with sqlite3.connect(base) as connexion:
        connexion.execute("DROP TABLE IF EXISTS facture_ligne")
        connexion.execute("DROP TABLE IF EXISTS facture_fournisseur")
        connexion.execute("""CREATE TABLE facture_fournisseur (
            num_facture TEXT, fournisseur TEXT, date_facture TEXT,
            total_ht REAL, taux_tva REAL, montant_tva REAL, total_ttc REAL,
            fichier_source TEXT, controle_ok INTEGER NOT NULL CHECK (controle_ok IN (0, 1)),
            anomalies TEXT
        )""")
        connexion.execute("""CREATE TABLE facture_ligne (
            num_facture TEXT, ref_fournisseur TEXT, designation TEXT,
            quantite INTEGER, quantite_proposee INTEGER, pu_ht REAL, montant_ht REAL
        )""")
        connexion.executemany(
            "INSERT INTO facture_fournisseur VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
            [(f["numero"], f["fournisseur"], f["date"],
              valeur_sql(f["total_ht"]), valeur_sql(f["taux_tva"]),
              valeur_sql(f["montant_tva"]), valeur_sql(f["total_ttc"]),
              f["fichier_source"], int(f["controle_ok"]), f["anomalies"])
             for f in factures],
        )
        connexion.executemany(
            "INSERT INTO facture_ligne VALUES (?, ?, ?, ?, ?, ?, ?)",
            [(p["num_facture"], p["reference_originale"], p["designation"],
              p["quantite"], p["quantite_proposee"], valeur_sql(p["prix_unitaire_ht"]),
              valeur_sql(p["montant_ht_calcule"])) for p in produits],
        )


def exporter(dossier, sortie, base=None):
    sortie.mkdir(parents=True, exist_ok=True)
    factures, produits = [], []
    for fichier in sorted(dossier.iterdir()):
        if fichier.suffix.lower() not in {".jpg", ".jpeg", ".png", ".tif", ".tiff"}:
            continue
        try:
            facture, lignes = lire_facture(fichier)
        except (subprocess.CalledProcessError, subprocess.TimeoutExpired, OSError, ValueError) as erreur:
            print(f"OCR impossible pour {fichier.name} : {erreur}")
            continue
        factures.append(facture)
        produits.extend(lignes)
    for nom, donnees in (("Factures.csv", factures), ("Lignes_facture.csv", produits)):
        if not donnees:
            continue
        with (sortie / nom).open("w", encoding="utf-8-sig", newline="") as fichier:
            writer = csv.DictWriter(fichier, fieldnames=donnees[0])
            writer.writeheader()
            writer.writerows(donnees)
    enregistrer_sqlite(base or sortie / "factures.sqlite3", factures, produits)
    return len(factures), len(produits)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("dossier", type=Path)
    parser.add_argument("sortie", type=Path)
    parser.add_argument("--base", type=Path, help="Chemin de la base SQLite (défaut : sortie/factures.sqlite3)")
    args = parser.parse_args()
    print("Factures, lignes :", *exporter(args.dossier, args.sortie, args.base))
