"""Charge l'activité de l'atelier (devis, lignes de devis, poses) de la base SQLite dans Neo4j.

À lancer après le chargement du référentiel (les produits doivent exister) et, de préférence, après
celui des notes de chantier (leurs clients sont réutilisés). Relançable sans doublon, sans LLM.

Lancement, depuis la racine du projet :
    python -m backend.question_referentiel.graphe.chargement_activite
"""

from pathlib import Path

from backend.config import BASE, CORRESPONDANCES

from ..ingestion.activite_sqlite import lire_activite
from ..ingestion.correspondances import lire_correspondances
from .acces_neo4j import Graphe


def charger_activite(graphe: Graphe, base: Path, correspondances: dict) -> None:
    if not base.is_file():
        raise FileNotFoundError(f"Base SQLite absente : {base}. Lancer d'abord les imports de données.")
    produits = graphe.produits()
    if not produits:
        raise RuntimeError("Aucun produit dans le graphe : charger d'abord le référentiel (graphe.chargement).")
    # Toute la base est lue avant la première écriture.
    ouvrages, devis, poses = lire_activite(base, produits, graphe.clients(), correspondances)
    graphe.creer_contraintes()
    graphe.charger_activite(ouvrages, devis, poses)


def main() -> None:
    with Graphe.depuis_env() as graphe:
        charger_activite(graphe, BASE, lire_correspondances(CORRESPONDANCES))
        for cle, total in sorted(graphe.compter_activite().items()):
            print(f"{cle:<22}{total:>4}")


if __name__ == "__main__":
    main()
