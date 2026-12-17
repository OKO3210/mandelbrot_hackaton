"""Chemins communs à tout le backend.

Un seul endroit dit où sont les données : chaque module importe ses chemins d'ici.
"""

from pathlib import Path

RACINE = Path(__file__).resolve().parents[1]

DATA = RACINE / "data"
RAW = DATA / "raw"
REFERENTIELS = DATA / "referentiels"
EXEMPLES = DATA / "exemples"
CLEAN = DATA / "clean"

BASE = CLEAN / "base.db"
REFERENTIEL = REFERENTIELS / "2-Referentiels-Ateliers-Michel.xlsx"
NOTES_CHANTIER = RAW / "05-Notes-de-chantier"

FRONTEND = RACINE / "frontend"
