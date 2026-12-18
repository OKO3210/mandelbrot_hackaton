import re
from decimal import Decimal

from .referentiel import Produit, nombre, texte_normalise


DIMENSIONS = re.compile(
    r"\s*(\d+(?:[.,]\d+)?)\s*(mm|cm|m)?\s*[x×]\s*"
    r"(\d+(?:[.,]\d+)?)\s*(mm|cm|m)?(?:\s*(?:env\.?|environ))?\s*",
    re.IGNORECASE,
)
FACTEURS_CM = {"mm": Decimal("0.1"), "cm": Decimal("1"), "m": Decimal("100")}
MATERIAUX = {
    "alu": {"alu", "aluminium"},
    "pvc": {"pvc"},
    "bois": {"bois", "chene", "meleze"},
}
OUVERTURES = {
    "coulissement": {"coulissant", "coulissante", "coulissants", "coulissantes", "galandage"},
    "galandage": {"galandage"},
    "fixe": {"fixe", "fixes"},
    "oscillo": {"oscillo", "oscillobattant"},
}
FAMILLES_PRODUIT = re.compile(r"\b(porte[- ]fenetre|fenetre|baie|volet|porte)s?\b")


def dimensions_cm(texte: str | None) -> tuple[Decimal, Decimal] | None:
    resultat = DIMENSIONS.fullmatch(texte or "")
    if resultat is None:
        return None
    premiere, unite_premiere, seconde, unite_seconde = resultat.groups()
    unite_premiere = (unite_premiere or unite_seconde or "cm").lower()
    unite_seconde = (unite_seconde or unite_premiere).lower()
    return nombre(premiere) * FACTEURS_CM[unite_premiere], nombre(seconde) * FACTEURS_CM[unite_seconde]


def caracteristiques(texte: str, vocabulaire: dict[str, set[str]]) -> set[str]:
    mots = set(re.findall(r"[a-z]+", texte_normalise(texte)))
    return {nom for nom, synonymes in vocabulaire.items() if mots & synonymes}


def famille_produit(texte: str) -> str | None:
    famille = FAMILLES_PRODUIT.search(texte_normalise(texte))
    return famille.group(1).replace(" ", "-") if famille else None


def fournisseurs(produit: Produit) -> set[str]:
    return {texte_normalise(nom) for nom in (produit.fournisseur or "").split("/") if nom.strip()}


def rechercher_produit(
    produits: dict[str, Produit],
    *,
    categorie: str | None,
    description: str,
    dimensions: str | None,
    reference_dans_note: str | None = None,
) -> Produit | None:
    cotes = dimensions_cm(dimensions)
    if reference_dans_note:
        produit = produits.get(reference_dans_note)
        if produit and (cotes is None or dimensions_cm(produit.dimensions) == cotes):
            return produit
        return None

    if dimensions and cotes is None:
        return None
    cle = texte_normalise(categorie) if categorie else None
    candidats = list(produits.values())
    if cotes is not None:
        candidats = [p for p in candidats if dimensions_cm(p.dimensions) == cotes]

    materiaux = caracteristiques(description, MATERIAUX)
    if materiaux:
        candidats = [
            p for p in candidats
            if materiaux <= caracteristiques(f"{p.categorie} {p.designation}", MATERIAUX)
        ]
    famille = famille_produit(description)
    if famille:
        candidats = [p for p in candidats if (famille_produit(p.designation) or famille_produit(p.categorie)) == famille]
    ouvertures = caracteristiques(description, OUVERTURES)
    if ouvertures:
        candidats = [p for p in candidats if ouvertures <= caracteristiques(p.designation, OUVERTURES)]

    texte = texte_normalise(description)
    noms_catalogue = {nom for produit in produits.values() for nom in fournisseurs(produit)}
    marques = {nom for nom in noms_catalogue if re.search(rf"(?<![\w-]){re.escape(nom)}(?![\w-])", texte)}
    if marques:
        candidats = [p for p in candidats if fournisseurs(p) & marques]

    dans_categorie = [p for p in candidats if texte_normalise(p.categorie) == cle]
    if dans_categorie:
        if cotes is None and not (marques or materiaux):
            return None
        return dans_categorie[0] if len(dans_categorie) == 1 else None

    # Une catégorie extraite peut être imprécise. Les cotes seules ne suffisent pas à la corriger.
    if cotes is not None and (famille or ouvertures or marques) and len(candidats) == 1:
        return candidats[0]
    return None
