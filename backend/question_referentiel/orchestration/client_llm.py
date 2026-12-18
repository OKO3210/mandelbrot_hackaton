"""Appels HTTP à Groq (chat avec outils, format compatible OpenAI). Aucun modèle chargé en local.

Variables d'environnement : GROQ_URL, GROQ_API_KEY, GROQ_MODELE.

Limites de l'offre gratuite (openai/gpt-oss-120b) : 10 requêtes/minute, 100/jour, 8 000 tokens/minute.
- Limite par minute : un compteur sur les 60 dernières secondes (requêtes et tokens) laisse partir
  les appels tout de suite tant que la limite n'est pas atteinte, et ne fait attendre que sinon.
  Si Groq répond quand même 429, on attend (retry-after) et on réessaie.
- Quota du jour épuisé : on ne réessaie pas, l'API renvoie une 503 claire.
Groq ne dit pas laquelle des deux limites a été atteinte : l'en-tête x-ratelimit-remaining-requests
porte toujours sur le quota du jour, et son message d'erreur mentionne « per day » dans ce cas.
"""

import json
import os
import ssl
import time
from urllib.error import HTTPError, URLError
from urllib.request import Request, urlopen

import certifi

FENETRE_SECONDES = 60.0
_COMPTEUR = {"requetes": 0, "tokens": 0, "restantes_jour": None}
_HISTORIQUE: list[list[float]] = []     # [heure de départ, tokens] des appels de la dernière minute


class LLMIndisponible(RuntimeError):
    pass


class QuotaJourEpuise(LLMIndisponible):
    pass


# --- Comptage des requêtes ------------------------------------------------------------------

def compter(tokens: int | None) -> None:
    _COMPTEUR["requetes"] += 1
    _COMPTEUR["tokens"] += tokens or 0


def requetes_utilisees() -> dict:
    return dict(_COMPTEUR)


def remettre_a_zero() -> None:
    _COMPTEUR.update(requetes=0, tokens=0, restantes_jour=None)


# --- Limites --------------------------------------------------------------------------------

def attente_fenetre(
    historique: list[list[float]], maintenant: float, *, tokens_prevus: int, max_requetes: int, max_tokens: int,
) -> float:
    """Secondes à attendre pour que l'appel tienne dans les limites des 60 dernières secondes."""
    recents = sorted((depart, tokens) for depart, tokens in historique if depart > maintenant - FENETRE_SECONDES)
    attente = 0.0
    if len(recents) >= max_requetes:                      # attendre que les plus anciens sortent
        attente = recents[len(recents) - max_requetes][0] + FENETRE_SECONDES - maintenant
    total = sum(tokens for _, tokens in recents)
    budget = max(max_tokens - tokens_prevus, 0)
    for depart, tokens in recents:                         # sortir les plus anciens jusqu'à tenir
        if total <= budget:
            break
        total -= tokens
        attente = max(attente, depart + FENETRE_SECONDES - maintenant)
    return max(0.0, attente)


def reserver_creneau(
    historique: list[list[float]], *, tokens_prevus: int, horloge, dormir, max_requetes: int, max_tokens: int,
) -> list[float]:
    """Attend si besoin, puis inscrit l'appel. L'entrée renvoyée reçoit ensuite les tokens réels."""
    dormir(attente_fenetre(historique, horloge(), tokens_prevus=tokens_prevus,
                           max_requetes=max_requetes, max_tokens=max_tokens))
    maintenant = horloge()
    historique[:] = [e for e in historique if e[0] > maintenant - FENETRE_SECONDES]
    entree = [maintenant, tokens_prevus]
    historique.append(entree)
    return entree


def message_erreur(erreur: HTTPError) -> str:
    try:
        return json.loads(erreur.read() or b"{}").get("error", {}).get("message", "")
    except (ValueError, AttributeError, OSError):
        return ""


def avec_tentatives(envoyer, *, tentatives: int, attente: float, dormir=time.sleep):
    for essai in range(tentatives):
        try:
            return envoyer()
        except HTTPError as erreur:
            entetes = erreur.headers or {}
            message = message_erreur(erreur)
            if erreur.code != 429:
                raise LLMIndisponible(f"Groq a répondu {erreur.code} : {message}") from erreur
            if entetes.get("x-ratelimit-remaining-requests") == "0" or "per day" in message:
                raise QuotaJourEpuise(
                    "Quota du jour Groq épuisé (100 requêtes ou 200 000 tokens par jour) : réessayer demain."
                ) from erreur
            if essai == tentatives - 1:
                raise LLMIndisponible(
                    f"Limite par minute de Groq encore atteinte après {tentatives} tentatives."
                ) from erreur
            retry_after = entetes.get("retry-after")
            dormir(float(retry_after) if retry_after else attente * 2**essai)
        except (URLError, TimeoutError) as erreur:
            raise LLMIndisponible(f"Groq injoignable : {erreur}") from erreur


# --- Appel ----------------------------------------------------------------------------------

def appeler_groq(
    messages: list[dict], outils: list[dict], *,
    tentatives: int, attente: float, requetes_par_minute: int, tokens_par_minute: int, effort_raisonnement: str,
) -> dict:
    """Renvoie le message de l'assistant : texte, ou demande d'appel d'outil (tool_calls)."""
    url, cle, modele = (os.environ.get(nom) for nom in ("GROQ_URL", "GROQ_API_KEY", "GROQ_MODELE"))
    if not (url and cle and modele):
        raise LLMIndisponible("GROQ_URL, GROQ_API_KEY ou GROQ_MODELE absent des variables d'environnement.")
    corps = {
        "model": modele,
        "messages": messages,
        "temperature": 0,
        "reasoning_effort": effort_raisonnement,
    }
    if outils:
        corps |= {"tools": outils, "tool_choice": "auto"}
    donnees_envoyees = json.dumps(corps).encode()
    # Estimation prudente : ~4 octets par token en entrée, plus une réponse courte en sortie.
    tokens_prevus = len(donnees_envoyees) // 4 + 500
    requete = Request(url, data=donnees_envoyees, method="POST", headers={
        "Authorization": f"Bearer {cle}", "Content-Type": "application/json", "Accept": "application/json",
        # L'identifiant par défaut (Python-urllib) est bloqué en 403 devant l'API de Groq.
        "User-Agent": "Ateliers-Michel-Copilote/1.0",
    })
    contexte_tls = ssl.create_default_context(cafile=certifi.where())

    def envoyer():
        entree = reserver_creneau(
            _HISTORIQUE, tokens_prevus=tokens_prevus, horloge=time.monotonic, dormir=time.sleep,
            max_requetes=requetes_par_minute, max_tokens=tokens_par_minute,
        )
        try:
            with urlopen(requete, timeout=60, context=contexte_tls) as reponse:
                donnees = json.load(reponse)
                _COMPTEUR["restantes_jour"] = reponse.headers.get("x-ratelimit-remaining-requests")
        except HTTPError:
            compter(None)
            raise
        tokens = (donnees.get("usage") or {}).get("total_tokens")
        entree[1] = tokens if tokens is not None else entree[1]
        compter(tokens)
        return donnees["choices"][0]["message"]

    return avec_tentatives(envoyer, tentatives=tentatives, attente=attente)
