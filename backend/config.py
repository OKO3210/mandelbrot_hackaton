"""Configuration commune à tout le backend : chemins et variables d'environnement.

Un seul endroit dit où sont les données : chaque module importe ses chemins d'ici.
"""

from pathlib import Path

from dotenv import load_dotenv

RACINE = Path(__file__).resolve().parents[1]

# Lit .env à la racine s'il existe. Une variable déjà définie (Render, terminal) reste prioritaire.
load_dotenv(RACINE / ".env")

DATA = RACINE / "data"
RAW = DATA / "raw"
REFERENTIELS = DATA / "referentiels"
EXEMPLES = DATA / "exemples"
CLEAN = DATA / "clean"

BASE = CLEAN / "base.db"
REFERENTIEL = REFERENTIELS / "2-Referentiels-Ateliers-Michel.xlsx"
NOTES_CHANTIER = RAW / "05-Notes-de-chantier"

FRONTEND = RACINE / "frontend"

# Question au référentiel : seuils et catégories transcrits de l'Excel (versionné, relu à la main).
CORRESPONDANCES = RACINE / "backend" / "question_referentiel" / "ingestion" / "correspondances.toml"
