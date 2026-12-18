"""Accès à Neo4j : connexion et requêtes Cypher écrites d'avance, toujours paramétrées.

Aucune requête n'est construite à partir d'une saisie ou d'une réponse du LLM.
"""

import os

import certifi
from neo4j import GraphDatabase, TrustCustomCAs

import backend.config  # noqa: F401  (charge .env avant de lire les variables NEO4J_*)

from ..modeles import Accord, Chantier, OuvrageReleve, Produit, Referentiel, Regle

CONTRAINTES = [
    "CREATE CONSTRAINT produit_ref IF NOT EXISTS FOR (n:Produit) REQUIRE n.ref IS UNIQUE",
    "CREATE CONSTRAINT categorie_nom IF NOT EXISTS FOR (n:Categorie) REQUIRE n.nom IS UNIQUE",
    "CREATE CONSTRAINT regle_code IF NOT EXISTS FOR (n:Regle) REQUIRE n.code IS UNIQUE",
    "CREATE CONSTRAINT fournisseur_nom IF NOT EXISTS FOR (n:Fournisseur) REQUIRE n.nom IS UNIQUE",
    "CREATE CONSTRAINT accord_id IF NOT EXISTS FOR (n:Accord) REQUIRE n.id IS UNIQUE",
    "CREATE CONSTRAINT client_nom IF NOT EXISTS FOR (n:Client) REQUIRE n.nom IS UNIQUE",
    "CREATE CONSTRAINT chantier_note IF NOT EXISTS FOR (n:Chantier) REQUIRE n.note IS UNIQUE",
]

# Un seul index plein texte sur les produits, leurs catégories et leurs fournisseurs :
# « agencement » trouve la catégorie, « Somfy » la référence, « baie alu » la désignation.
INDEX_PLEIN_TEXTE = """
CREATE FULLTEXT INDEX recherche_referentiel IF NOT EXISTS
FOR (n:Produit|Categorie|Fournisseur) ON EACH [n.ref, n.designation, n.nom]
OPTIONS {indexConfig: {`fulltext.analyzer`: 'french'}}
"""

# Un nœud trouvé (produit, catégorie ou fournisseur) est ramené aux produits qu'il désigne.
# parCategorie : le produit a été trouvé par le nom de sa catégorie.
CHERCHER_PLEIN_TEXTE = """
CALL db.index.fulltext.queryNodes('recherche_referentiel', $requete) YIELD node, score
MATCH (p:Produit)
WHERE p = node OR (p)-[:APPARTIENT_A|FOURNI_PAR]->(node)
WITH p, max(score) AS pertinence, max(CASE WHEN node:Categorie THEN 1 ELSE 0 END) = 1 AS parCategorie
RETURN p.ref AS ref, parCategorie
ORDER BY pertinence DESC, ref
"""

# SET n = $proprietes remplace toutes les propriétés : une valeur devenue inconnue disparaît.
CHARGER_PRODUITS = """
UNWIND $lignes AS ligne
MERGE (p:Produit {ref: ligne.proprietes.ref})
SET p = ligne.proprietes
MERGE (c:Categorie {nom: ligne.categorie})
MERGE (f:Fournisseur {nom: ligne.fournisseur})
MERGE (p)-[:APPARTIENT_A]->(c)
MERGE (p)-[:FOURNI_PAR]->(f)
"""

CHARGER_REGLES = """
UNWIND $lignes AS ligne
MERGE (r:Regle {code: ligne.proprietes.code})
SET r = ligne.proprietes
WITH r, ligne
UNWIND ligne.categories AS nom
MERGE (c:Categorie {nom: nom})
MERGE (r)-[:S_APPLIQUE_A]->(c)
"""

CHARGER_ACCORDS = """
UNWIND $lignes AS ligne
MERGE (a:Accord {id: ligne.proprietes.id})
SET a = ligne.proprietes
MERGE (f:Fournisseur {nom: ligne.fournisseur})
MERGE (f)-[:A_NEGOCIE]->(a)
"""

# Notes de chantier. ON CREATE SET : un nœud déjà chargé ne change pas à la relance.
# Un ouvrage est identifié par son passage dans la note de son chantier.
CHARGER_CHANTIERS = """
UNWIND $lignes AS ligne
MERGE (ch:Chantier {note: ligne.proprietes.note})
  ON CREATE SET ch = ligne.proprietes
FOREACH (nom IN CASE WHEN ligne.client IS NULL THEN [] ELSE [ligne.client] END |
  MERGE (c:Client {nom: nom})
  MERGE (ch)-[:POUR_CLIENT]->(c))
WITH ch, ligne
UNWIND ligne.ouvrages AS ouvrage
MERGE (ch)-[:CONTIENT]->(o:OuvrageReleve {passage: ouvrage.proprietes.passage})
  ON CREATE SET o = ouvrage.proprietes
WITH o, ouvrage
UNWIND ouvrage.produits AS ref
MATCH (p:Produit {ref: ref})
MERGE (o)-[l:CORRESPOND_A]->(p)
  ON CREATE SET l.confiance = ouvrage.confiance
"""

LIRE_CHANTIERS = """
MATCH (ch:Chantier)
OPTIONAL MATCH (ch)-[:POUR_CLIENT]->(c:Client)
OPTIONAL MATCH (ch)-[:CONTIENT]->(o:OuvrageReleve)
OPTIONAL MATCH (o)-[l:CORRESPOND_A]->(p:Produit)
WITH ch, c, o, p.ref AS ref, l.confiance AS confiance ORDER BY ref
WITH ch, c, o, collect(ref) AS produits, head(collect(confiance)) AS confiance
WITH ch, c, collect(CASE WHEN o IS NULL THEN null ELSE o {.*, produits: produits, confiance: confiance} END) AS ouvrages
RETURN ch {.*} AS proprietes, c.nom AS client, ouvrages
ORDER BY proprietes.note
"""

COMPTER_NOTES = """
MATCH (n) WHERE n:Chantier OR n:Client OR n:OuvrageReleve
RETURN labels(n)[0] AS cle, count(*) AS total
UNION ALL
MATCH ()-[r:POUR_CLIENT|CONTIENT|CORRESPOND_A]->()
RETURN type(r) AS cle, count(*) AS total
"""

COMPTER = """
MATCH (n) WHERE n:Produit OR n:Regle OR n:Accord OR n:Fournisseur OR n:Categorie
RETURN labels(n)[0] AS cle, count(*) AS total
UNION ALL
MATCH ()-[r:APPARTIENT_A|FOURNI_PAR|S_APPLIQUE_A|A_NEGOCIE]->()
RETURN type(r) AS cle, count(*) AS total
"""

LIRE_REGLES = """
MATCH (r:Regle)
OPTIONAL MATCH (r)-[:S_APPLIQUE_A]->(c:Categorie)
RETURN r {.*} AS proprietes, collect(c.nom) AS categories
ORDER BY proprietes.code
"""

LIRE_PRODUITS = """
MATCH (p:Produit)-[:APPARTIENT_A]->(c:Categorie), (p)-[:FOURNI_PAR]->(f:Fournisseur)
RETURN p {.*} AS proprietes, c.nom AS categorie, f.nom AS fournisseur
ORDER BY p.ref
"""

LIRE_ACCORDS = """
MATCH (f:Fournisseur)-[:A_NEGOCIE]->(a:Accord)
RETURN a {.*} AS proprietes, f.nom AS fournisseur
ORDER BY a.id
"""


def parametres_connexion(uri: str) -> tuple[str, dict]:
    """neo4j+s:// vérifie le certificat avec le magasin du système. Sous Windows, il manque la racine
    SSL.com utilisée par AuraDB : on garde le chiffrement et la vérification, avec le bundle certifi."""
    schema, reste = uri.split("://", 1)
    if schema.endswith("+s"):
        return f"{schema[:-2]}://{reste}", {
            "encrypted": True,
            "trusted_certificates": TrustCustomCAs(certifi.where()),
        }
    return uri, {}


class Graphe:
    def __init__(self, uri: str, utilisateur: str, mot_de_passe: str, base: str):
        adresse, options = parametres_connexion(uri)
        self.base = base
        self.driver = GraphDatabase.driver(
            adresse, auth=(utilisateur, mot_de_passe), connection_timeout=15, **options
        )

    @classmethod
    def depuis_env(cls) -> "Graphe":
        noms = ["NEO4J_URI", "NEO4J_USERNAME", "NEO4J_PASSWORD", "NEO4J_DATABASE"]
        manquantes = [nom for nom in noms if not os.environ.get(nom)]
        if manquantes:
            raise RuntimeError(f"Variables d'environnement manquantes : {', '.join(manquantes)} (voir .env.example)")
        return cls(*(os.environ[nom] for nom in noms))

    def __enter__(self) -> "Graphe":
        return self

    def __exit__(self, *erreur) -> None:
        self.driver.close()

    def lire(self, cypher: str, **parametres) -> list[dict]:
        enregistrements, _, _ = self.driver.execute_query(cypher, parametres, database_=self.base)
        return [enregistrement.data() for enregistrement in enregistrements]

    def creer_contraintes(self) -> None:
        for contrainte in CONTRAINTES:
            self.driver.execute_query(contrainte, database_=self.base)

    def creer_index(self) -> None:
        self.driver.execute_query(INDEX_PLEIN_TEXTE, database_=self.base)
        self.driver.execute_query("CALL db.awaitIndexes(60)", database_=self.base)

    def chercher_plein_texte(self, requete: str) -> list[str]:
        """Si des produits sont trouvés par le nom de leur catégorie, eux seuls sont gardés :
        « baie » donne les baies vitrées, pas le volet dont la désignation contient « bloc-baie »."""
        lignes = self.lire(CHERCHER_PLEIN_TEXTE, requete=requete)
        par_categorie = [ligne["ref"] for ligne in lignes if ligne["parCategorie"]]
        return par_categorie or [ligne["ref"] for ligne in lignes]

    def charger(self, produits: list[Produit], regles: list[Regle], accords: list[Accord]) -> None:
        """Tout le référentiel dans une seule transaction : en cas d'erreur, rien n'est écrit."""
        lignes_produits = [
            {"proprietes": p.proprietes(), "categorie": p.categorie, "fournisseur": p.fournisseur} for p in produits
        ]
        lignes_regles = [{"proprietes": r.proprietes(), "categories": r.categories} for r in regles]
        lignes_accords = [{"proprietes": a.proprietes(), "fournisseur": a.fournisseur} for a in accords]

        def ecrire(transaction):
            transaction.run(CHARGER_PRODUITS, lignes=lignes_produits).consume()
            transaction.run(CHARGER_REGLES, lignes=lignes_regles).consume()
            transaction.run(CHARGER_ACCORDS, lignes=lignes_accords).consume()

        with self.driver.session(database=self.base) as session:
            session.execute_write(ecrire)

    def charger_chantiers(self, chantiers: list[Chantier]) -> None:
        """Toutes les notes dans une transaction. Un ouvrage sans produit n'a pas de lien CORRESPOND_A."""
        lignes = [{
            "proprietes": c.proprietes(), "client": c.client,
            "ouvrages": [{"proprietes": o.proprietes(), "produits": o.produits, "confiance": o.confiance}
                         for o in c.ouvrages],
        } for c in chantiers]
        with self.driver.session(database=self.base) as session:
            session.execute_write(lambda tx: tx.run(CHARGER_CHANTIERS, lignes=lignes).consume())

    def compter_notes(self) -> dict[str, int]:
        return {ligne["cle"]: ligne["total"] for ligne in self.lire(COMPTER_NOTES)}

    def chantiers(self) -> list[Chantier]:
        return [
            Chantier.model_validate({**ligne["proprietes"], "client": ligne["client"],
                                     "ouvrages": [OuvrageReleve.model_validate(o) for o in ligne["ouvrages"]]})
            for ligne in self.lire(LIRE_CHANTIERS)
        ]

    def compter(self) -> dict[str, int]:
        return {ligne["cle"]: ligne["total"] for ligne in self.lire(COMPTER)}

    def regles(self) -> list[Regle]:
        return [
            Regle.model_validate({**ligne["proprietes"], "categories": ligne["categories"]})
            for ligne in self.lire(LIRE_REGLES)
        ]

    def produits(self) -> list[Produit]:
        return [
            Produit.model_validate({**ligne["proprietes"], "categorie": ligne["categorie"], "fournisseur": ligne["fournisseur"]})
            for ligne in self.lire(LIRE_PRODUITS)
        ]

    def accords(self) -> list[Accord]:
        accords = []
        for ligne in self.lire(LIRE_ACCORDS):
            proprietes = ligne["proprietes"]
            if proprietes.get("dateFin") is not None:
                proprietes["dateFin"] = proprietes["dateFin"].to_native()   # Date Neo4j → date Python
            accords.append(Accord.model_validate({**proprietes, "fournisseur": ligne["fournisseur"]}))
        return accords

    def referentiel(self) -> Referentiel:
        """Le référentiel entier (14 produits, 4 chantiers) : assez petit pour être relu à chaque question."""
        return Referentiel(produits=self.produits(), regles=self.regles(), accords=self.accords(),
                           chantiers=self.chantiers())

    def verifier(self) -> None:
        """Interroge réellement la base : lève une erreur si AuraDB est en pause ou injoignable."""
        self.lire("RETURN 1 AS ok")
