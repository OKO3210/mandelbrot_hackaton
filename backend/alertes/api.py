"""API des alertes : GET /api/alertes renvoie toutes les alertes au format commun."""

from fastapi import APIRouter, HTTPException, Query

from backend.config import BASE
from backend.donnees.sql import date_de_reference

from .alertes import toutes_les_alertes

router = APIRouter(prefix="/api/alertes", tags=["Alertes"])


@router.get("")
def alertes(
    jours_accord: int = Query(30, ge=1, le=365, description="Horizon d'expiration des accords"),
    jours_devis: int = Query(10, ge=1, le=365, description="Jours sans réponse avant relance"),
    tolerance_pct: float = Query(10, ge=0, le=500, description="Dépassement de pose toléré, en %"),
    jours_abandon: int = Query(90, ge=2, le=730, description="Jours sans réponse avant de rappeler ou classer perdu"),
) -> list[dict]:
    if not BASE.exists():
        raise HTTPException(503, "Base absente : lancer d'abord les scripts de backend/donnees (voir le README).")
    jours_abandon = max(jours_abandon, jours_devis + 1)
    return toutes_les_alertes(jours_accord, jours_devis, tolerance_pct, jours_abandon,
                              base=BASE, aujourd_hui=date_de_reference(BASE))
