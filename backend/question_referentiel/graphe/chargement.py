"""Charge le référentiel Excel dans Neo4j. Relançable sans doublon (MERGE sur l'identifiant).

Lancement, depuis la racine du projet :
    python -m backend.question_referentiel.graphe.chargement
"""

from pathlib import Path

from backend.config import CORRESPONDANCES, REFERENTIEL

from ..ingestion.correspondances import lire_correspondances
from ..ingestion.referentiel_excel import lire_accords, lire_produits, lire_regles
from .acces_neo4j import Graphe


def charger(graphe: Graphe, chemin: Path, correspondances: dict) -> None:
    # Tout l'Excel est lu et contrôlé avant la première écriture.
    produits = lire_produits(chemin, correspondances)
    regles = lire_regles(chemin, correspondances)
    accords = lire_accords(chemin)
    graphe.creer_contraintes()
    graphe.charger(produits, regles, accords)
    graphe.creer_index()


def main() -> None:
    with Graphe.depuis_env() as graphe:
        charger(graphe, REFERENTIEL, lire_correspondances(CORRESPONDANCES))
        for cle, total in sorted(graphe.compter().items()):
            print(f"{cle:<14}{total:>4}")


if __name__ == "__main__":
    main()
