"""Point d'entrée unique : une seule application FastAPI pour tout le copilote.

Lancement, depuis la racine du projet :
    python -m uvicorn backend.main:app --reload

Chaque module expose un `router` (ses routes /api/...). Le front est servi en dernier,
pour que les routes /api passent toujours avant les fichiers statiques.
"""

from fastapi import FastAPI
from fastapi.staticfiles import StaticFiles

from backend.config import FRONTEND
from backend.factures.api import router as factures_router
from backend.pre_devis.api import router as pre_devis_router
from backend.question_referentiel.orchestration.routes_api import router as question_referentiel_router

app = FastAPI(title="Ateliers Michel — Copilote")

app.include_router(pre_devis_router)
app.include_router(factures_router)
app.include_router(question_referentiel_router)

app.mount("/", StaticFiles(directory=FRONTEND, html=True), name="frontend")
