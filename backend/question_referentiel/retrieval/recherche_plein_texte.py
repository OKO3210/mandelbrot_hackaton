"""Retrouver un produit à partir des mots de Bruno, avec l'index plein texte de Neo4j.

`RechercheProduit` décrit l'interface attendue par les outils : les tests la remplacent par une table.
"""

import re
from typing import Protocol

MOT = re.compile(r"[\w']+")


class RechercheProduit(Protocol):
    def chercher(self, description: str) -> list[str]: ...


def termes(description: str) -> list[str]:
    """Mots seuls, en minuscules : aucun opérateur Lucene (AND, *, guillemets…) ne passe."""
    return MOT.findall(description.replace("’", "'").lower())


class RechercheMotsCles:
    def __init__(self, graphe):
        self.graphe = graphe

    def chercher(self, description: str) -> list[str]:
        """Références, plus pertinentes d'abord."""
        mots = termes(description)
        if not mots:
            return []
        # D'abord les produits qui contiennent tous les mots, sinon ceux qui en contiennent au moins un.
        return (
            self.graphe.chercher_plein_texte(" ".join(f"+{mot}" for mot in mots))
            or self.graphe.chercher_plein_texte(" ".join(mots))
        )
