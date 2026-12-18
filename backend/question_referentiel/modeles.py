"""Modèles de données du référentiel.

Champs en snake_case côté Python, propriétés en camelCase côté Neo4j (alias générés).
Les champs `categorie`, `fournisseur` et `categories` deviennent des relations, pas des propriétés.
"""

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


# --- Notes de chantier ----------------------------------------------------------------------

TypeEntite = Literal["CLIENT", "OUVRAGE", "MATERIAU", "COTES", "QUANTITE", "ANNEE_LOGEMENT", "USAGE", "REMPLACEMENT"]


class Entite(BaseModel):
    """Entité nommée d'une note : son type (liste fermée), le passage exact et la valeur retenue."""

    type: TypeEntite
    passage: str
    valeur: str | int | bool


class OuvrageReleve(Noeud):
    """Ouvrage noté pendant la visite. Une valeur absente ou incertaine reste vide, jamais complétée.
    produits : candidats du référentiel (entity linking) ; plusieurs = confiance « a_valider »."""

    RELATIONS = frozenset({"produits", "confiance"})

    passage: str
    ouvrage: str
    quantite: int | None = None
    materiau: str | None = None
    cotes: str | None = None
    remplacement: bool | None = None
    remplacement_passage: str | None = None
    incertitudes: list[str] = []
    produits: list[str] = []
    confiance: Literal["unique", "a_valider"] | None = None
    motif: str | None = None       # pourquoi aucun produit n'est rattaché


class Chantier(Noeud):
    RELATIONS = frozenset({"client", "ouvrages"})

    note: str                      # nom du fichier, cité en source
    client: str | None = None
    annee: int | None = None
    logement: str | None = None    # mot qui porte l'année : « maison » dans « maison 1978 »
    usage: Literal["habitation", "professionnel"] | None = None
    ouvrages: list[OuvrageReleve] = []
    incertitudes: list[str] = []


# --- Activité de l'atelier (base SQLite des devis et du planning) ---------------------------

class Ouvrage(Noeud):
    """Type d'ouvrage du suivi des devis de Bruno (« Fenêtre PVC 2 vantaux »), relié aux produits du
    catalogue par la même règle que les notes. Plusieurs produits : confiance « a_valider »."""

    RELATIONS = frozenset({"produits", "confiance"})

    nom: str
    produits: list[str] = []
    confiance: Literal["unique", "a_valider"] | None = None


class Devis(Noeud):
    RELATIONS = frozenset({"client", "ouvrages"})

    num: str
    date: date
    client: str
    ville: str | None = None
    montant: float | None = None
    tva: float | None = None
    statut: str | None = None      # brouillon, envoyé, relancé, signé, perdu ; vide dans le suivi : inconnu
    relance: bool = False
    remarque: str | None = None
    ouvrages: list[str] = []


class Pose(Noeud):
    RELATIONS = frozenset({"client", "ouvrage"})

    id: str                        # date|équipe|client|ouvrage : le planning n'a pas d'identifiant
    date: date
    equipe: str | None = None
    client: str
    ville: str | None = None
    ouvrage: str
    heures_prevues: float | None = None
    heures_reelles: float | None = None
    ecart_pct: float | None = None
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
    """Le référentiel tel que lu dans le graphe : 14 produits, 9 règles, 5 accords, les chantiers
    relevés dans les notes, et l'activité de l'atelier (devis, poses, types d'ouvrage)."""

    produits: list[Produit]
    regles: list[Regle]
    accords: list[Accord]
    chantiers: list[Chantier] = []
    ouvrages: list[Ouvrage] = []
    devis: list[Devis] = []
    poses: list[Pose] = []


class Source(BaseModel):
    reference: str                 # code de règle, référence produit ou fournisseur
    onglet: str                    # onglet de l'Excel d'origine
    origine: str | None = None     # source réglementaire ou catalogue


class ResultatOutil(BaseModel):
    """Résultat d'une demande : la phrase affichée, ses sources et ses réserves, tout écrit par le code."""

    sujet: str
    statut: Statut
    phrase: str
    sources: list[Source] = []
    reserves: list[str] = []


class QuestionRequete(BaseModel):
    question: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=2000)]
    logement_plus_de_2_ans: bool | None = None
    usage: Literal["habitation", "professionnel"] | None = None
    page: Annotated[str, StringConstraints(strip_whitespace=True, max_length=40)] | None = None   # page de l'appli


class ReponseQuestion(BaseModel):
    reponse: str
    statut: Statut
    sources: list[Source]
    reserves: list[str]
