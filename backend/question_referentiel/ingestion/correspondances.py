"""Lecture du fichier correspondances.toml (seuils, catégories, réserves)."""

import tomllib
from pathlib import Path


def lire_correspondances(chemin: Path) -> dict:
    with open(chemin, "rb") as fichier:
        return tomllib.load(fichier)
