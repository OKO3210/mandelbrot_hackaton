"""Entity linking : relier les entités des notes et des questions aux nœuds du graphe.

- Ouvrage relevé → produits du catalogue : même type d'ouvrage, sauf ceux qui contredisent un
  attribut de la note (vantaux, matériau, marque citée).
- Client cité dans une question → chantier : même nom, sans titre, casse ni accent.
"""

import re

from ..modeles import Chantier, Produit
from ..regles_metier.tva_et_accords import normaliser

AUCUN_PRODUIT = "aucun produit du catalogue ne correspond"


def _mot(mot: str) -> str:
    """Motif d'un mot ou d'une expression, pluriel admis : « volet roulant » trouve « volets roulants »."""
    return r"(?<![\w-])" + r"s?\s+".join(map(re.escape, normaliser(mot).split())) + r"s?(?![\w-])"


def regle_type(texte: str, correspondances: dict) -> str | None:
    """Type d'ouvrage par les mots et abréviations de Bruno (PE, PF, VR…). Sert pour la note et pour
    la désignation du produit. Aucun type ou plusieurs : None."""
    texte = normaliser(texte)
    types = {type_ for mot, type_ in correspondances["notes"]["types"].items() if re.search(_mot(mot), texte)}
    return types.pop() if len(types) == 1 else None


def materiaux_de(texte: str, correspondances: dict) -> set[str]:
    texte = normaliser(texte)
    return {m for m, mots in correspondances["notes"]["materiaux"].items() if any(re.search(_mot(x), texte) for x in mots)}


def vantaux_de(texte: str) -> int | None:
    """« 2v », « 1 vantail », « 2 vantaux » → 2, 1, 2 ; absent ou ambigu : None."""
    nombres = set(re.findall(r"\b(\d)\s*(?:v|vantail|vantaux)\b", normaliser(texte)))
    return int(nombres.pop()) if len(nombres) == 1 else None


# --- Entity linking -------------------------------------------------------------------------

def lier(type_ouvrage: str, materiau: str | None, passage: str, produits: list[Produit],
         correspondances: dict) -> list[str]:
    """Produits du même type d'ouvrage, sauf ceux qui contredisent un attribut lu dans la note :
    nombre de vantaux, matériau, marque citée. Un attribut inconnu d'un côté ne contredit rien.
    Aucun candidat : liste vide, jamais un produit approchant."""
    vantaux = vantaux_de(passage)
    texte = normaliser(passage)
    marques = {f for mot, noms in correspondances["notes"]["marques"].items()
               if re.search(_mot(mot), texte) for f in noms}

    def contredit(produit: Produit) -> bool:
        description = f"{produit.ref} {produit.designation} {produit.categorie}"
        siens, nombre = materiaux_de(description, correspondances), vantaux_de(produit.designation)
        return bool((materiau and siens and materiau not in siens)
                    or (vantaux and nombre and vantaux != nombre)
                    or (marques and produit.fournisseur not in marques))

    return sorted(p.ref for p in produits
                  if regle_type(p.designation, correspondances) == type_ouvrage and not contredit(p))



def nom_client(texte: str, correspondances: dict) -> str:
    """« Mme Pasquier », « les Gaudin » → « pasquier », « gaudin » : sans titre, casse ni accent."""
    titres = {normaliser(t).strip(".") for t in correspondances["notes"]["titres"]}
    mots = [m.strip(".,;:") for m in normaliser(texte).split()]
    return " ".join(m for m in mots if m and m not in titres)


def trouver_chantier(client: str, chantiers: list[Chantier], correspondances: dict) -> Chantier | None:
    """Même nom, sans titre, casse ni accent. Aucun rapprochement approché : pas de devinette."""
    cle = nom_client(client, correspondances)
    return next((c for c in chantiers if cle and c.client and nom_client(c.client, correspondances) == cle), None)

