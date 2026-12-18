"""Appels au LLM (Groq) : limites par minute, quota du jour, comptage. Sans réseau."""

import io
import json
from urllib.error import HTTPError, URLError

import pytest

from backend.question_referentiel.orchestration import client_llm as llm
from backend.question_referentiel.orchestration.client_llm import (
    LLMIndisponible, QuotaJourEpuise, attente_fenetre, avec_tentatives, reserver_creneau,
)


def erreur_http(code, entetes=None, message="erreur"):
    corps = io.BytesIO(json.dumps({"error": {"message": message, "type": "rate_limit_exceeded"}}).encode())
    return HTTPError("https://api.groq.com", code, "erreur", entetes or {}, corps)


class Envoi:
    """Échoue avec les erreurs données, dans l'ordre, puis réussit."""

    def __init__(self, *erreurs):
        self.erreurs = list(erreurs)
        self.appels = 0

    def __call__(self):
        self.appels += 1
        if self.erreurs:
            raise self.erreurs.pop(0)
        return {"ok": True}


def sans_pause(_):
    return None


# --- Limite par minute : on attend et on réessaie -------------------------------------------

def test_limite_par_minute_reussit_apres_deux_429_avec_attente_croissante():
    pauses = []
    envoi = Envoi(erreur_http(429), erreur_http(429))
    assert avec_tentatives(envoi, tentatives=4, attente=2, dormir=pauses.append) == {"ok": True}
    assert envoi.appels == 3
    assert pauses == [2, 4]


def test_respecte_l_entete_retry_after():
    pauses = []
    avec_tentatives(Envoi(erreur_http(429, {"retry-after": "7"})), tentatives=3, attente=2, dormir=pauses.append)
    assert pauses == [7]


def test_limite_par_minute_a_chaque_tentative_llm_indisponible():
    envoi = Envoi(*[erreur_http(429)] * 5)
    with pytest.raises(LLMIndisponible, match="minute"):
        avec_tentatives(envoi, tentatives=3, attente=1, dormir=sans_pause)
    assert envoi.appels == 3


# --- Quota du jour : on ne réessaie pas -----------------------------------------------------

def test_quota_du_jour_par_l_entete_sans_nouvelle_tentative():
    envoi = Envoi(erreur_http(429, {"x-ratelimit-remaining-requests": "0", "retry-after": "3600"}))
    with pytest.raises(QuotaJourEpuise, match="jour"):
        avec_tentatives(envoi, tentatives=4, attente=1, dormir=sans_pause)
    assert envoi.appels == 1


def test_quota_du_jour_par_le_message_sans_nouvelle_tentative():
    message = "Rate limit reached for model on tokens per day (TPD): Limit 200000, Used 199999"
    envoi = Envoi(erreur_http(429, message=message))
    with pytest.raises(QuotaJourEpuise):
        avec_tentatives(envoi, tentatives=4, attente=1, dormir=sans_pause)
    assert envoi.appels == 1


def test_quota_du_jour_est_une_indisponibilite():
    assert issubclass(QuotaJourEpuise, LLMIndisponible)


# --- Autres erreurs -------------------------------------------------------------------------

def test_cle_refusee_sans_nouvelle_tentative_avec_le_message_du_fournisseur():
    envoi = Envoi(erreur_http(401, message="Invalid API Key"))
    with pytest.raises(LLMIndisponible, match="401.*Invalid API Key"):
        avec_tentatives(envoi, tentatives=3, attente=1, dormir=sans_pause)
    assert envoi.appels == 1


def test_reseau_injoignable_llm_indisponible():
    with pytest.raises(LLMIndisponible):
        avec_tentatives(Envoi(URLError("hors ligne")), tentatives=3, attente=1, dormir=sans_pause)


# --- Espacement : 10 requêtes par minute ----------------------------------------------------

LIMITES = dict(max_requetes=10, max_tokens=8000)


def test_fenetre_vide_on_part_tout_de_suite():
    assert attente_fenetre([], maintenant=100.0, tokens_prevus=500, **LIMITES) == 0.0


def test_neuf_requetes_dans_la_minute_la_dixieme_part_tout_de_suite():
    historique = [[100.0 + i, 100] for i in range(9)]
    assert attente_fenetre(historique, maintenant=110.0, tokens_prevus=100, **LIMITES) == 0.0


def test_dix_requetes_dans_la_minute_on_attend_que_la_plus_ancienne_sorte():
    historique = [[100.0 + i, 100] for i in range(10)]
    assert attente_fenetre(historique, maintenant=130.0, tokens_prevus=100, **LIMITES) == 30.0


def test_les_requetes_de_plus_de_60_s_ne_comptent_plus():
    historique = [[10.0 + i, 100] for i in range(10)]
    assert attente_fenetre(historique, maintenant=100.0, tokens_prevus=100, **LIMITES) == 0.0


def test_limite_de_tokens_on_attend_juste_ce_qu_il_faut():
    historique = [[100.0, 5000], [120.0, 2000]]
    # 7 000 + 2 000 > 8 000 : attendre que l'appel de t=100 sorte (t=160), pas celui de t=120.
    assert attente_fenetre(historique, maintenant=130.0, tokens_prevus=2000, **LIMITES) == 30.0


def test_appel_plus_gros_que_la_limite_attend_une_fenetre_vide():
    historique = [[100.0, 1000], [110.0, 1000]]
    assert attente_fenetre(historique, maintenant=115.0, tokens_prevus=9000, **LIMITES) == 55.0
    assert attente_fenetre([], maintenant=115.0, tokens_prevus=9000, **LIMITES) == 0.0


def test_horloge_simulee_douze_appels_rapides():
    """Les 10 premiers partent sans attendre, le 11e attend que le 1er ait 60 s."""
    horloge = [0.0]
    historique = []
    departs = []

    def dormir(secondes):
        horloge[0] += secondes

    for _ in range(12):
        reserver_creneau(historique, tokens_prevus=100, horloge=lambda: horloge[0], dormir=dormir, **LIMITES)
        departs.append(horloge[0])
        horloge[0] += 1.0          # chaque appel dure 1 s
    assert departs[:10] == [float(i) for i in range(10)]
    assert departs[10] == 60.0     # 60 s après le départ du 1er
    assert departs[11] == 61.0


def test_ajuster_tokens_remplace_l_estimation_par_la_consommation_reelle():
    historique = []
    entree = reserver_creneau(historique, tokens_prevus=3000, horloge=lambda: 0.0, dormir=lambda _: None, **LIMITES)
    entree[1] = 1200
    assert historique == [[0.0, 1200]]


# --- Comptage -------------------------------------------------------------------------------

def test_compteur_de_requetes():
    llm.remettre_a_zero()
    llm.compter(tokens=120)
    llm.compter(tokens=None)
    assert llm.requetes_utilisees() == {"requetes": 2, "tokens": 120, "restantes_jour": None}
