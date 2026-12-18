"""Lecture de l'activité commerciale, sans modifier la base du kit."""

import sqlite3
from contextlib import closing

from fastapi import APIRouter, HTTPException

from backend.config import BASE
from backend.donnees.sql import date_de_reference

router = APIRouter(tags=["Tableau de bord"])


@router.get("/api/tableau-de-bord")
def tableau_de_bord() -> dict:
    if not BASE.is_file():
        return {"demo": True}

    try:
        with closing(sqlite3.connect(f"{BASE.as_uri()}?mode=ro", uri=True)) as db:
            db.row_factory = sqlite3.Row
            devis = db.execute("""
                SELECT num_devis, date_devis, client, ville, montant, statut, objet, remarque
                FROM devis ORDER BY date_devis DESC, num_devis DESC
            """).fetchall()
            ventes = db.execute("""
                SELECT substr(date_ecriture, 1, 7) AS mois, ROUND(SUM(credit), 2) AS montant
                FROM ecriture_compta
                WHERE journal = 'VE' AND date(date_ecriture) IS NOT NULL
                GROUP BY mois ORDER BY mois
            """).fetchall()
    except sqlite3.Error as exc:
        raise HTTPException(503, "Base inaccessible ou incomplète. Vérifiez les imports des devis et de la comptabilité.") from exc

    return {"demo": False, "date_reference": date_de_reference(BASE).isoformat(),
            "devis": [dict(row) for row in devis], "ventes": [dict(row) for row in ventes]}


@router.get("/api/planning")
def planning() -> list[dict]:
    """Renvoie les poses, des plus récentes aux plus anciennes."""
    if not BASE.is_file():
        raise HTTPException(503, "Importez le planning des poses dans la base locale.")
    try:
        with closing(sqlite3.connect(f"{BASE.as_uri()}?mode=ro", uri=True)) as db:
            db.row_factory = sqlite3.Row
            poses = db.execute("""
                SELECT date_pose, equipe, client, ville, ouvrage, heures_prevues,
                       heures_reelles, ecart_pct, note
                FROM planning_pose ORDER BY date_pose DESC, equipe, client
            """)
            return [dict(row) for row in poses]
    except sqlite3.Error as exc:
        raise HTTPException(503, "Planning inaccessible. Vérifiez l’import des poses.") from exc
