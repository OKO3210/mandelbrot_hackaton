"""Modèles de données du référentiel.

Champs en snake_case côté Python, propriétés en camelCase côté Neo4j (alias générés).
Les champs `categorie`, `fournisseur` et `categories` deviennent des relations, pas des propriétés.
"""

import json
from datetime import date
from typing import Annotated, ClassVar, Literal

from pydantic import BaseModel, ConfigDict, StringConstraints
from pydantic.alias_generators import to_camel

TypePerformance = Literal["Uw", "Ud", "DeltaR"]
TypeRegle = Literal["eligibilite_rge", "tva_defaut", "majoration"]
Operateur = Literal["<=", ">"]


class Noeud(BaseModel):
    model_config = ConfigDict(alias_generator=to_camel, populate_by_name=True, frozen=True)

    RELATIONS: ClassVar[frozenset[str]] = frozenset()

    def proprietes(self) -> dict:
        """Propriétés du nœud Neo4j : camelCase, valeur inconnue = propriété absente."""
        return self.model_dump(by_alias=True, exclude_none=True, exclude=set(self.RELATIONS))


class Produit(Noeud):
    RELATIONS = frozenset({"categorie", "fournisseur"})

    ref: str
    categorie: str
    fournisseur: str
    designation: str
    dimensions: str | None = None
    prix_achat_ht_centimes: int | None = None
    prix_vente_ht_centimes: int | None = None
    temps_pose_heures: float | None = None
    performance: float | None = None
    type_performance: TypePerformance | None = None
    source_catalogue: str | None = None


class Regle(Noeud):
    RELATIONS = frozenset({"categories"})

    code: str
    type: TypeRegle
    categories: list[str] = []
    condition: str | None = None
    taux_tva: float | None = None
    seuil: float | None = None
    operateur: Operateur | None = None
    majoration_pose_pct: float | None = None
    mention_obligatoire: str | None = None
    source_reglementaire: str | None = None


class Accord(Noeud):
    RELATIONS = frozenset({"fournisseur"})

    id: str
    fournisseur: str
    actif_declare: bool
    remise_pct: float | None = None
    date_fin: date | None = None
    note: str | None = None


# --- Résultats des règles métier ------------------------------------------------------------

class DecisionTva(BaseModel):
    """repondu : taux déterminé · precision_requise : Bruno doit préciser (precisions) ·
    donnee_manquante : le référentiel ne permet pas de conclure · non_trouve : aucun produit."""

    statut: Literal["repondu", "precision_requise", "donnee_manquante", "non_trouve"]
    motif: str
    taux_tva: float | None = None
    regle: str | None = None
    reserves: list[str] = []
    precisions: list[str] = []
    produits: list[str] = []


class EtatAccord(BaseModel):
    fournisseur: str
    statut: Literal["accord", "fabrication_interne", "aucun_accord", "fournisseur_inconnu"]
    actif: bool
    actif_declare: bool | None = None
    remise_pct: float | None = None
    date_fin: date | None = None
    jours_restants: int | None = None
    expire_bientot: bool = False
    note: str | None = None
    motif: str | None = None


# --- API ------------------------------------------------------------------------------------

Statut = Literal["repondu", "precision_requise", "donnee_manquante", "non_trouve"]


class Referentiel(BaseModel):
    """Le référentiel tel que lu dans le graphe : 14 produits, 9 règles, 5 accords."""

    produits: list[Produit]
    regles: list[Regle]
    accords: list[Accord]


class Source(BaseModel):
    reference: str                 # code de règle, référence produit ou fournisseur
    onglet: str                    # onglet de l'Excel d'origine
    origine: str | None = None     # source réglementaire ou catalogue


class ResultatOutil(BaseModel):
    """Résultat d'un outil. sources, reserves et taux sont remplis par le code, jamais par le LLM."""

    outil: str
    statut: Statut
    resume: str
    donnees: dict | list = {}
    sources: list[Source] = []
    reserves: list[str] = []
    taux: list[float] = []
    faits: list[str] = []
    produits_a_choisir: list[str] = []

    def pour_llm(self) -> str:
        contenu = self.model_dump(include={"statut", "resume", "faits", "reserves"})
        return json.dumps(contenu, ensure_ascii=False, default=str)


class QuestionRequete(BaseModel):
    question: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=2000)]
    logement_plus_de_2_ans: bool | None = None
    usage: Literal["habitation", "professionnel"] | None = None


class ReponseQuestion(BaseModel):
    reponse: str
    statut: Statut
    sources: list[Source]
    reserves: list[str]
