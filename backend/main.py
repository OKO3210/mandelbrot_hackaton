"""Point d'entrée unique : une seule application FastAPI pour tout le copilote.

Lancement, depuis la racine du projet :
    python -m uvicorn backend.main:app --reload

Chaque module expose un `router` (ses routes /api/...). Le front est servi en dernier,
pour que les routes /api passent toujours avant les fichiers statiques.
"""

from fastapi import FastAPI
from fastapi.staticfiles import StaticFiles

from backend.alertes.api import router as alertes_router
from backend.chatbot.api import router as woody_router
from backend.config import FRONTEND
from backend.factures.api import router as factures_router
from backend.pre_devis.api import router as pre_devis_router
from backend.question_referentiel.orchestration.routes_api import router as question_referentiel_router
from backend.tableau_de_bord.api import router as tableau_router


class FrontSansCache(StaticFiles):
    """Fichiers du front avec « Cache-Control: no-cache ».

    Le navigateur garde sa copie mais la revérifie à chaque chargement (ETag) :
    après une mise à jour, il ne réaffiche plus l'ancien CSS ou l'ancien JS.
    """

    async def get_response(self, path, scope):
        reponse = await super().get_response(path, scope)
        reponse.headers["Cache-Control"] = "no-cache"
        return reponse


app = FastAPI(title="Ateliers Michel — Copilote")

app.include_router(pre_devis_router)
app.include_router(factures_router)
app.include_router(alertes_router)
app.include_router(tableau_router)
app.include_router(question_referentiel_router)

app.include_router(woody_router)

app.mount("/", FrontSansCache(directory=FRONTEND, html=True), name="frontend")
