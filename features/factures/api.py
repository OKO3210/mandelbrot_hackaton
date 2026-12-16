"""API de dépôt et de validation des factures fournisseurs."""

import json
import os
import sqlite3
import subprocess
import unicodedata
from contextlib import contextmanager
from datetime import date
from decimal import Decimal
from pathlib import Path
from typing import Annotated
from uuid import UUID, uuid4

from fastapi import APIRouter, FastAPI, Header, HTTPException, Query, Request
from fastapi.responses import FileResponse
from pydantic import BaseModel, ConfigDict, Field, StringConstraints
from starlette.concurrency import run_in_threadpool

from .factures_fournisseurs import lire_facture

router = APIRouter(prefix="/api/factures", tags=["Factures fournisseurs"])
MAX_UPLOAD = 10 * 1024 * 1024
FORMATS = {"image/jpeg": ".jpg", "image/png": ".png"}
DEFAULT_DATA = Path(__file__).resolve().parents[2] / "data" / "factures-local"
Texte = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=250)]
Montant = Annotated[Decimal, Field(ge=0, max_digits=12, decimal_places=2)]


class LigneValidee(BaseModel):
    model_config = ConfigDict(extra="forbid")
    reference_originale: Texte
    designation: Texte
    quantite: Annotated[int, Field(strict=True, gt=0, le=99999)]
    prix_unitaire_ht: Montant


class FactureValidee(BaseModel):
    model_config = ConfigDict(extra="forbid")
    fournisseur: Texte
    numero: Texte
    date: date
    total_ht: Montant
    taux_tva: Annotated[Montant, Field(le=100)]
    montant_tva: Montant
    total_ttc: Montant
    lignes: Annotated[list[LigneValidee], Field(min_length=1, max_length=500)]


@contextmanager
def connexion():
    base = Path(os.environ.get("FACTURES_DB_PATH", DEFAULT_DATA / "factures.sqlite3"))
    base.parent.mkdir(parents=True, exist_ok=True)
    db = sqlite3.connect(base, timeout=10)
    db.row_factory = sqlite3.Row
    try:
        db.execute("PRAGMA foreign_keys = ON")
        db.executescript("""
            CREATE TABLE IF NOT EXISTS factures_depots (
                id TEXT PRIMARY KEY, nom_fichier TEXT NOT NULL, type_fichier TEXT NOT NULL,
                chemin_scan TEXT NOT NULL, extraction TEXT NOT NULL
            );
            CREATE TABLE IF NOT EXISTS factures_validees (
                id TEXT PRIMARY KEY REFERENCES factures_depots(id),
                fournisseur TEXT NOT NULL, numero TEXT NOT NULL, date_facture TEXT NOT NULL,
                fournisseur_cle TEXT NOT NULL, numero_cle TEXT NOT NULL,
                total_ht_centimes INTEGER NOT NULL, taux_tva TEXT NOT NULL,
                montant_tva_centimes INTEGER NOT NULL, total_ttc_centimes INTEGER NOT NULL,
                valide_le TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
                UNIQUE (fournisseur_cle, numero_cle)
            );
            CREATE TABLE IF NOT EXISTS factures_lignes_validees (
                facture_id TEXT NOT NULL REFERENCES factures_validees(id),
                position INTEGER NOT NULL, reference TEXT NOT NULL, designation TEXT NOT NULL,
                quantite INTEGER NOT NULL, prix_ht_centimes INTEGER NOT NULL,
                montant_ht_centimes INTEGER NOT NULL, PRIMARY KEY (facture_id, position)
            );
        """)
        with db:
            yield db
    finally:
        db.close()


def cle_identite(texte):
    return " ".join(unicodedata.normalize("NFKC", texte).casefold().split())


def centimes(montant):
    return int(montant * 100)


def depot_existant(db, identifiant):
    depot = db.execute("SELECT * FROM factures_depots WHERE id = ?", (identifiant,)).fetchone()
    if depot is None:
        raise HTTPException(404, "Dépôt introuvable.")
    return depot


def enregistrer_depot(identifiant, nom, type_image, chemin):
    try:
        facture, lignes = lire_facture(chemin)
    except FileNotFoundError as erreur:
        raise HTTPException(503, "Tesseract est indisponible sur le serveur.") from erreur
    except subprocess.TimeoutExpired as erreur:
        raise HTTPException(504, "La lecture du scan a pris trop de temps.") from erreur
    except (subprocess.CalledProcessError, ValueError) as erreur:
        raise HTTPException(422, "Impossible de lire ce scan. Essaie une image plus nette.") from erreur
    facture["fichier_source"] = nom
    extraction = {"facture": facture, "lignes": lignes}
    with connexion() as db:
        db.execute("INSERT INTO factures_depots VALUES (?, ?, ?, ?, ?)",
                   (identifiant, nom, type_image, str(chemin), json.dumps(extraction, ensure_ascii=False)))
    return {"id": identifiant, "statut": "a_verifier", **extraction}


@router.post("/depots", status_code=201, openapi_extra={"requestBody": {"required": True, "content": {
    type_image: {"schema": {"type": "string", "format": "binary"}} for type_image in FORMATS
}}})
async def deposer(request: Request, nom_fichier: Annotated[str | None, Header()] = None):
    type_image = request.headers.get("content-type", "").split(";")[0].strip().lower()
    if type_image not in FORMATS:
        raise HTTPException(415, "Dépose une image JPEG ou PNG.")
    identifiant = str(uuid4())
    nom = ((nom_fichier or "").replace("\\", "/").rsplit("/", 1)[-1].strip()[:250]
           or f"scan{FORMATS[type_image]}")
    dossier = Path(os.environ.get("FACTURES_SCAN_DIR", DEFAULT_DATA / "scans")).resolve()
    dossier.mkdir(parents=True, exist_ok=True)
    chemin = dossier / f"{identifiant}{FORMATS[type_image]}"
    try:
        taille = 0
        with chemin.open("xb") as fichier:
            async for bloc in request.stream():
                taille += len(bloc)
                if taille > MAX_UPLOAD:
                    raise HTTPException(413, "Le scan dépasse 10 Mio.")
                fichier.write(bloc)
        with chemin.open("rb") as fichier:
            signature = fichier.read(8)
        signatures = {"image/jpeg": b"\xff\xd8\xff", "image/png": b"\x89PNG\r\n\x1a\n"}
        if not signature.startswith(signatures[type_image]):
            raise HTTPException(422, "Le fichier ne correspond pas au format annoncé.")
        return await run_in_threadpool(enregistrer_depot, identifiant, nom, type_image, chemin)
    except Exception:
        chemin.unlink(missing_ok=True)
        raise


@router.get("/depots/{depot_id}")
def lire_depot(depot_id: UUID):
    identifiant = str(depot_id)
    with connexion() as db:
        depot = depot_existant(db, identifiant)
        validee = db.execute("SELECT 1 FROM factures_validees WHERE id = ?", (identifiant,)).fetchone()
    return {"id": identifiant, "statut": "validee" if validee else "a_verifier",
            **json.loads(depot["extraction"])}


@router.get("/depots/{depot_id}/scan")
def lire_scan(depot_id: UUID):
    with connexion() as db:
        depot = depot_existant(db, str(depot_id))
    if not Path(depot["chemin_scan"]).is_file():
        raise HTTPException(404, "Scan introuvable.")
    return FileResponse(depot["chemin_scan"], media_type=depot["type_fichier"],
                        filename=depot["nom_fichier"], content_disposition_type="inline")


@router.post("/depots/{depot_id}/validation", status_code=201)
def valider(depot_id: UUID, facture: FactureValidee):
    identifiant = str(depot_id)
    somme_lignes = sum(ligne.quantite * ligne.prix_unitaire_ht for ligne in facture.lignes)
    erreurs = []
    if abs(somme_lignes - facture.total_ht) > Decimal("0.05"):
        erreurs.append("La somme des lignes ne correspond pas au total HT.")
    if abs(facture.total_ht + facture.montant_tva - facture.total_ttc) > Decimal("0.01"):
        erreurs.append("Le total HT et la TVA ne correspondent pas au TTC.")
    if erreurs:
        raise HTTPException(422, erreurs)
    with connexion() as db:
        depot_existant(db, identifiant)
        insertion = db.execute("""
            INSERT INTO factures_validees (
                id, fournisseur, numero, date_facture, fournisseur_cle, numero_cle,
                total_ht_centimes, taux_tva, montant_tva_centimes, total_ttc_centimes
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?) ON CONFLICT DO NOTHING
        """, (identifiant, facture.fournisseur, facture.numero, facture.date.isoformat(),
              cle_identite(facture.fournisseur), cle_identite(facture.numero),
              centimes(facture.total_ht), str(facture.taux_tva), centimes(facture.montant_tva),
              centimes(facture.total_ttc)))
        if not insertion.rowcount:
            raise HTTPException(409, "Cette facture fournisseur a déjà été validée.")
        db.executemany("INSERT INTO factures_lignes_validees VALUES (?, ?, ?, ?, ?, ?, ?)", [
            (identifiant, position, ligne.reference_originale, ligne.designation, ligne.quantite,
             centimes(ligne.prix_unitaire_ht), centimes(ligne.quantite * ligne.prix_unitaire_ht))
            for position, ligne in enumerate(facture.lignes, start=1)
        ])
    return {"id": identifiant, "statut": "validee"}


@router.get("")
def lister_factures(limite: Annotated[int, Query(ge=1, le=100)] = 50,
                    decalage: Annotated[int, Query(ge=0)] = 0):
    with connexion() as db:
        lignes = db.execute("""
            SELECT id, fournisseur, numero, date_facture, total_ht_centimes, taux_tva,
                   montant_tva_centimes, total_ttc_centimes, valide_le
            FROM factures_validees ORDER BY valide_le DESC, id LIMIT ? OFFSET ?
        """, (limite, decalage)).fetchall()
    return [dict(ligne) for ligne in lignes]


app = FastAPI(title="Factures fournisseurs")
app.include_router(router)


@app.get("/", include_in_schema=False)
def accueil():
    return FileResponse(Path(__file__).with_name("interface.html"), media_type="text/html")
