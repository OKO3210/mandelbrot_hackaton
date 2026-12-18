"""Questions sur les produits et les règles du référentiel de l’atelier."""

import re
from datetime import date
from typing import Literal

from fastapi import APIRouter, HTTPException
from pydantic import BaseModel, Field

from ..config import EXEMPLES
from ..pre_devis.api import PRODUITS, REGLES
from ..pre_devis.extraction import Extraction
from ..pre_devis.rapprochement import DIMENSIONS, MATERIAUX, OUVERTURES, caracteristiques, famille_produit, rechercher_produit
from ..pre_devis.referentiel import texte_normalise
from ..pre_devis.tva import ContexteTva, expliquer_reference_manquante, proposer_tva
from ..question_referentiel.modeles import ReponseQuestion, Source
from ..question_referentiel.regles_metier.tva_et_accords import nombre_fr
from ..tableau_de_bord.api import planning
from . import raccord

router = APIRouter(prefix="/api/woody", tags=["Woody"])


class SelectionPose(BaseModel):
    type: Literal["pose"]
    date_pose: date
    client: str = Field(max_length=250)
    ouvrage: str | None = Field(default=None, max_length=500)
    equipe: str | None = Field(default=None, max_length=150)
    ville: str | None = Field(default=None, max_length=150)


class Question(BaseModel):
    texte: str = Field(min_length=1, max_length=500)
    reference: str | None = Field(default=None, max_length=100)
    contexte: ContexteTva = Field(default_factory=ContexteTva)
    page: str | None = Field(default=None, max_length=40)
    selection: SelectionPose | None = None


CHAMPS_PRODUIT = {
    "prix": (r"prix|tarifs?|cout|combien coute", "Prix de vente de base HT", "prix_vente_ht", " €"),
    "dimensions": (r"dimensions?|mesures?|largeur|hauteur|cotes?|format", "Dimensions standard", "dimensions", ""),
    "fournisseur": (r"fournisseurs?|fabricant|marque", "Fournisseur", "fournisseur", ""),
    "pose": (r"temps de pose|duree de pose|combien d.heures|heures de pose", "Temps de pose", "heures_pose", " h"),
    "uw": (r"uw|coefficient thermique", "Uw", "uw", " W/m²K"),
    "sw": (r"sw|facteur solaire", "Sw", "sw", ""),
    "ud": (r"ud", "Ud", "ud", " W/m²K"),
    "delta_r": (r"delta ?r|resistance thermique", "ΔR", "delta_r", " m²K/W"),
}


class Reponse(BaseModel):
    statut: Literal["reponse", "precision", "hors_sujet"]
    texte: str
    sources: list[str] = Field(default_factory=list)
    references: list[str] = Field(default_factory=list)
    reserves: list[str] = Field(default_factory=list)
    moteur: Literal["graphe", "secours", "base_locale"] = "secours"


def cite_produit(produit) -> str:
    source = f"Référentiel · Grille_Tarifs_Fournisseurs · {produit.reference}"
    return f"{source} · {produit.source}" if produit.source else source


def cite_regle(regle) -> str:
    source = f"Référentiel · Regles_RGE_2026 · {regle.code}"
    return f"{source} · {regle.source}" if regle.source else source


STATUTS_HAROLD = {"repondu": "reponse", "precision_requise": "precision", "donnee_manquante": "reponse"}


ONGLETS_ATELIER = {"Suivi des devis", "Planning des poses", "Notes de chantier"}


def cite_source(source: Source) -> str:
    """Le référentiel Excel ou l'activité de l'atelier (devis, poses, notes), chargés dans le graphe."""
    origine = "Atelier" if source.onglet in ONGLETS_ATELIER else "Référentiel"
    return " · ".join(filter(None, (origine, source.onglet, source.reference, source.origine)))


def depuis_harold(reponse: ReponseQuestion) -> Reponse:
    """Traduit la réponse du graphe dans le format affiché par woody.js."""
    return Reponse(
        statut=STATUTS_HAROLD[reponse.statut],
        texte=reponse.reponse,
        sources=[cite_source(source) for source in reponse.sources],
        reserves=reponse.reserves,
        moteur="graphe",
    )


def expliquer_pose(selection: SelectionPose) -> Reponse:
    """Retrouve la fiche du planning et distingue l'écart mesuré de sa cause."""
    identite = selection.model_dump(mode="json", exclude={"type"})
    try:
        fiches = [
            pose for pose in planning()
            if all(pose.get(champ) == valeur for champ, valeur in identite.items())
        ]
    except HTTPException as erreur:
        if erreur.status_code != 503:
            raise
        return Reponse(statut="precision", texte="Le planning local est indisponible. Réessaie quand il sera accessible.",
                       moteur="base_locale")

    if len(fiches) != 1:
        texte = ("Cette pose n’est plus dans le planning. Sélectionne à nouveau sa fiche." if not fiches
                 else "Plusieurs fiches correspondent à cette pose. Je ne peux pas attribuer l’écart à une fiche unique.")
        return Reponse(statut="precision", texte=texte, moteur="base_locale")

    pose = fiches[0]
    prevu, reel = pose["heures_prevues"], pose["heures_reelles"]
    titre = f"Pose chez {selection.client} du {selection.date_pose:%d/%m/%Y}"
    source = f"Planning des poses · {selection.client} · {selection.date_pose:%d/%m/%Y}"
    if prevu is None or reel is None:
        return Reponse(statut="precision", texte=f"{titre}. Les heures prévues ou réelles manquent pour calculer l’écart.",
                       sources=[source], moteur="base_locale")

    ecart = reel - prevu
    texte = f"{titre}. {nombre_fr(prevu)} h prévues et {nombre_fr(reel)} h réelles."
    if ecart > 0:
        pourcentage = f" (+{nombre_fr(round(100 * ecart / prevu, 1))} %)" if prevu > 0 else ""
        texte += f" La pose a dépassé le temps prévu de {nombre_fr(ecart)} h{pourcentage}."
    elif ecart < 0:
        texte += f" La pose a pris {nombre_fr(-ecart)} h de moins que prévu."
    else:
        texte += " Le temps réel correspond au temps prévu."

    note = (pose["note"] or "").strip()
    if note:
        texte += f" Note de pose « {note} »."
    if ecart > 0:
        if not note or re.sub(r"[^a-z]", "", texte_normalise(note)) in {"ras", "rienasignaler", "aucune"}:
            texte += " La cause du dépassement n’est pas renseignée."
        else:
            texte += " La note est le seul élément de contexte disponible sur cette fiche."
    return Reponse(statut="reponse", texte=texte, sources=[source], moteur="base_locale")


@router.post("/question")
def repondre(question: Question) -> Reponse:
    """Consulte la fiche sélectionnée ou utilise le graphe pour une question libre."""
    if question.page == "Planning de pose" and question.selection is not None:
        return expliquer_pose(question.selection)

    aujourd_hui = date.today()
    requete = raccord.vers_harold(question.texte, question.reference, question.contexte, aujourd_hui,
                                  page=question.page)
    reponse = raccord.interroger_graphe(requete, aujourd_hui)
    if reponse:
        return depuis_harold(reponse)
    secours = repondre_par_regex(question)
    if secours.statut == "hors_sujet" and question.page in {
        "Tableau de bord", "Devis", "Planning de pose", "Factures", "Alertes"
    }:
        texte = f"Je n’ai pas trouvé de donnée pour répondre à cette question sur la page {question.page}."
        if question.page == "Planning de pose":
            texte += " Pour vérifier un dépassement précis, ouvre la fiche de la pose et clique sur « Demander à Woody pourquoi »."
        return Reponse(statut="precision", texte=texte)
    return secours


def repondre_par_regex(question: Question) -> Reponse:
    texte = texte_normalise(question.texte)
    demande_tva = bool(re.search(r"\b(tva|taxe|taxation|taux reduit)\b", texte))
    champs = [
        (libelle, attribut, unite)
        for motif, libelle, attribut, unite in CHAMPS_PRODUIT.values()
        if re.search(rf"\b(?:{motif})\b", texte)
    ]
    codes = [code for code in REGLES if re.search(rf"(?<![\w-]){re.escape(code.casefold())}(?![\w-])", texte)]
    if len(codes) == 1 and not re.search(r"\bgaudin\b", texte):
        regle = REGLES[codes[0]]
        taux = format(regle.taux_tva, "f").replace(".", ",")
        return Reponse(statut="reponse", texte=f"Règle {regle.code}, taux de {taux} %. {regle.condition}",
                       sources=[cite_regle(regle)])

    contexte_note = {}
    sources = []
    description = texte
    categorie = None
    cote = DIMENSIONS.search(texte)
    dimensions = cote.group().strip() if cote else None
    reference_note = None
    if re.search(r"\bgaudin\b", texte):
        chantier = Extraction.model_validate_json((EXEMPLES / "exemple-gaudin.json").read_text(encoding="utf-8"))
        famille = famille_produit(texte)
        ouvrages = [ligne for ligne in chantier.lignes if famille and famille_produit(ligne.description) == famille]
        if len(ouvrages) != 1:
            noms = ", ".join(ligne.description for ligne in chantier.lignes)
            return Reponse(statut="precision", texte=f"Quel ouvrage veux-tu vérifier chez les Gaudin ? La note mentionne {noms}.", sources=["Note de chantier Gaudin · exemple du kit"])
        ligne = ouvrages[0]
        description = ligne.description
        categorie = ligne.categorie
        dimensions = dimensions or ligne.dimensions
        reference_note = ligne.reference_suggeree
        contexte_note = dict(
            usage_local=ligne.usage_local, nature_travaux=ligne.nature_travaux,
            porte_exterieure=ligne.porte_exterieure, annee_achevement=chantier.annee_achevement,
            date_achevement=chantier.date_achevement,
        )
        sources.append("Note de chantier Gaudin · exemple du kit")

    references_citees = [
        ref for ref in PRODUITS
        if re.search(rf"(?<![\w-]){re.escape(ref.casefold())}(?![\w-])", texte)
    ]
    reference = question.reference or (references_citees[0] if len(references_citees) == 1 else None)
    produit = PRODUITS.get(reference) if reference else None
    if not reference and not references_citees and (dimensions or (champs and famille_produit(description))):
        produit = rechercher_produit(PRODUITS, categorie=categorie, description=description,
                                     dimensions=dimensions, reference_dans_note=reference_note)
    references = [p.reference for p in PRODUITS.values()
                  if not categorie or texte_normalise(p.categorie) == texte_normalise(categorie)]
    if len(references_citees) > 1 and not question.reference:
        return Reponse(statut="precision", texte="Choisis la référence que tu veux vérifier en premier.",
                       references=[ref for ref in references_citees if ref in references])
    if not demande_tva and not champs and not produit and famille_produit(description):
        famille = famille_produit(description)
        materiaux = caracteristiques(description, MATERIAUX)
        ouvertures = caracteristiques(description, OUVERTURES)
        candidats = [
            p for p in PRODUITS.values()
            if (famille_produit(p.designation) or famille_produit(p.categorie)) == famille
            and materiaux <= caracteristiques(f"{p.categorie} {p.designation}", MATERIAUX)
            and ouvertures <= caracteristiques(p.designation, OUVERTURES)
        ]
        if candidats:
            return Reponse(statut="reponse",
                           texte="Références possibles : " + " · ".join(
                               f"{p.reference} ({p.dimensions})" for p in candidats),
                           sources=[cite_produit(p) for p in candidats],
                           references=[p.reference for p in candidats])
    if not demande_tva and not champs and not produit:
        return Reponse(statut="hors_sujet", texte="Je peux chercher une référence, un tarif, des dimensions, des caractéristiques ou une règle de TVA. Quel produit ou quelle règle veux-tu vérifier ?")
    if produit and produit.reference not in references:
        return Reponse(statut="precision", texte="Cette référence ne correspond pas à la catégorie de l’ouvrage. Choisis une référence adaptée.",
                       sources=sources, references=references)
    if not produit:
        suggestion = expliquer_reference_manquante(categorie, dimensions, PRODUITS)
        return Reponse(statut="precision", texte=f"{suggestion.motif} Confirme les dimensions et choisis la référence correspondante.",
                       sources=[*sources, "Référentiel · Grille_Tarifs_Fournisseurs"], references=references)

    if not demande_tva:
        valeurs = []
        for libelle, attribut, unite in champs or [
            ("Référence", "reference", ""), ("Dimensions standard", "dimensions", ""),
            ("Fournisseur", "fournisseur", ""), ("Prix de vente de base HT", "prix_vente_ht", " €"),
        ]:
            valeur = getattr(produit, attribut)
            affichage = "non renseigné dans le référentiel" if valeur is None or valeur == "" else f"{valeur}{unite}"
            valeurs.append(f"{libelle} — {affichage}")
        return Reponse(statut="reponse", texte=f"{produit.designation} ({produit.reference}). " + " · ".join(valeurs),
                       sources=[*sources, cite_produit(produit)])

    contexte_texte = {}
    if re.search(r"\b(logement|maison|appartement|habitation)\b", texte):
        contexte_texte["usage_local"] = "logement"
    elif re.search(r"\b(local professionnel|commerce|bureau)\b", texte):
        contexte_texte["usage_local"] = "professionnel"
    if re.search(r"\b(remplac\w*|change\w*)\b", texte):
        contexte_texte["nature_travaux"] = "remplacement"
    elif re.search(r"\b(renov\w*|ameliore\w*)\b", texte):
        contexte_texte["nature_travaux"] = "renovation"
    annee = re.search(r"\b(?:achev\w*|construit\w*|datant de)\s*(?:en |depuis |de )?(19\d{2}|20\d{2})\b", texte)
    if annee:
        contexte_texte["annee_achevement"] = int(annee.group(1))
    contexte = ContexteTva(**(contexte_note | contexte_texte | question.contexte.model_dump(exclude_none=True)))
    decision = proposer_tva(produit, contexte, REGLES)
    sources.append(cite_produit(produit))
    if decision.regle is None:
        return Reponse(statut="precision", texte=" ".join(filter(None, (decision.motif, decision.action))),
                       sources=sources, references=references)

    regle = decision.regle
    sources.append(cite_regle(regle))
    taux = format(regle.taux_tva, "f").replace(".", ",")
    details = [decision.motif.rstrip(".")]
    if contexte.annee_achevement and contexte.usage_local == "logement":
        details.append(f"logement achevé en {contexte.annee_achevement}")
    if produit.uw is not None and regle.code in {"RGE-BAIE-02", "RGE-FEN-01"}:
        details.append(f"Uw {produit.uw} pour un seuil {regle.seuil}")
    precision = f" La note indique « {dimensions} ». Ce taux vaut pour la référence {produit.reference} ({produit.dimensions}) à condition qu’elle corresponde bien à la pose." if reference and dimensions else ""
    return Reponse(statut="reponse", texte=f"TVA proposée de {taux} % pour {produit.designation}. {', '.join(details)}.{precision}", sources=sources)
