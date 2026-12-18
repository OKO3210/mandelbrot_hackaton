"""Démarrage en ligne (Render) : prépare les données, construit la base, lance le serveur.

Les données ne vont jamais sur GitHub. Render les reçoit en « Secret File »
nommé donnees.zip.b64 (le référentiel et le kit, en zip encodé en base64, moins de 1 Mo),
lisible au démarrage dans /etc/secrets/.

    python -m backend.demarrer emballer    # sur son PC : crée donnees.zip.b64 à la racine
    python -m backend.demarrer             # sur Render (Dockerfile) : extrait, construit base.db, lance l'API
"""

import base64
import io
import os
import runpy
import sys
import zipfile
from pathlib import Path

from backend.config import DATA, RACINE

ARCHIVE = Path(os.environ.get("DONNEES_ARCHIVE", "/etc/secrets/donnees.zip.b64"))
SORTIE = RACINE / "donnees.zip.b64"
DOSSIERS = ("referentiels", "raw")
# Les scans ne servent pas au démarrage et pèsent lourd : on les laisse sur le PC.
EXCLUS = {"03-Factures-fournisseurs-scannees"}
NETTOYAGES = (
    "backend.donnees.nettoyage_referentiel",
    "backend.donnees.nettoyage_devis",
    "backend.donnees.nettoyage_poses",
    "backend.donnees.nettoyage_compta",
)


def emballer(sortie=SORTIE, data=DATA):
    """Zippe data/referentiels et data/raw (sans les scans), puis encode en base64."""
    tampon = io.BytesIO()
    with zipfile.ZipFile(tampon, "w", zipfile.ZIP_DEFLATED) as archive:
        for dossier in DOSSIERS:
            for fichier in sorted((data / dossier).rglob("*")):
                relatif = fichier.relative_to(data)
                if fichier.is_file() and fichier.name != ".gitkeep" and not EXCLUS & set(relatif.parts):
                    archive.write(fichier, relatif.as_posix())
    sortie.write_bytes(base64.b64encode(tampon.getvalue()))
    print(f"{sortie.name} : {sortie.stat().st_size // 1024} Ko (limite Render : 1 Mo)")


def deballer(archive=ARCHIVE, cible=DATA):
    """Extrait l'archive dans data/. Sans archive (sur son PC), garde les données locales."""
    if not archive.is_file():
        print(f"Pas d'archive {archive} : données locales gardées.")
        return False
    cible = cible.resolve()
    with zipfile.ZipFile(io.BytesIO(base64.b64decode(archive.read_bytes()))) as contenu:
        for nom in contenu.namelist():
            if not (cible / nom).resolve().is_relative_to(cible):
                raise ValueError(f"Chemin refusé dans l'archive : {nom}")
        contenu.extractall(cible)
    print(f"Données extraites dans {cible}")
    return True


def construire_base():
    """Lance les 4 nettoyages dans l'ordre. Un échec est signalé mais n'empêche pas le démarrage."""
    for module in NETTOYAGES:
        try:
            runpy.run_module(module, run_name="__main__")
        except (Exception, SystemExit) as exc:
            print(f"Échec de {module} : {exc}", file=sys.stderr)


def main():
    if sys.argv[1:] == ["emballer"]:
        emballer()
        return
    deballer()
    construire_base()
    import uvicorn

    uvicorn.run("backend.main:app", host="0.0.0.0", port=int(os.environ.get("PORT", "10000")))


if __name__ == "__main__":
    main()
