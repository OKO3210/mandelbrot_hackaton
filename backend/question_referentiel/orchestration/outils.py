"""L'outil du LLM et l'exécution de ses demandes.

Le LLM appelle un seul outil, `interroger_referentiel`, avec la liste des demandes de la question
(une par sujet : tva, accord, produit, regle, devis, pose) et les passages exacts qu'il en a recopiés.
Le code exécute chaque demande et rédige lui-même la phrase affichée, à partir des seuls résultats :
le texte libre du LLM n'est jamais montré.
"""

import json
from datetime import date, timedelta

from ..ingestion.referentiel_excel import ONGLET_ACCORDS, ONGLET_PRODUITS, ONGLET_REGLES, fournisseurs
from ..regles_metier.faits_question import avec_chantier, date_demandee, present, resoudre_contexte
from ..modeles import (Chantier, Devis, EtatAccord, OuvrageReleve, Pose, Produit, QuestionRequete, Referentiel,
                      Regle, ResultatOutil, Source)
from ..ner.liaison_entites import materiaux_de, nom_client, regle_type, trouver_chantier
from ..retrieval.recherche_plein_texte import RechercheProduit
from ..regles_metier.tva_et_accords import (accords_du_fournisseur, etat_accords, nombre_fr, normaliser, pourcent,
                                            tva_pour_candidats)

NOM_OUTIL = "interroger_referentiel"
ONGLET_NOTES = "Notes de chantier"
ONGLET_DEVIS = "Suivi des devis"
ONGLET_POSES = "Planning des poses"
SUJETS = ["tva", "accord", "produit", "regle", "devis", "pose"]
STATUTS = ["brouillon", "envoye", "relance", "en_attente", "signe", "perdu", "sans_statut"]
CALCULS = ["liste", "nombre", "total", "plus_eleve", "plus_faible"]
QUESTIONS_PRECISION = {
    "logement_plus_de_2_ans": "Le bâtiment est-il achevé depuis plus de 2 ans ?",
    "usage": "S'agit-il d'une habitation ou d'un local professionnel ?",
}


def definition(referentiel: Referentiel) -> dict:
    """Schéma JSON de l'outil. Chaque champ est obligatoire, et tous sauf le sujet acceptent null :
    le modèle se prononce sur chacun au lieu d'en omettre un (il oubliait le produit), et peut
    envoyer null pour un fait absent sans que Groq refuse l'appel (400 hors schéma)."""
    def facultatif(type_, description, **autres):
        return {"type": [type_, "null"], "description": description, **autres}

    categories = ", ".join(sorted({produit.categorie for produit in referentiel.produits}))
    demande = {
        "type": "object",
        "properties": {
            "sujet": {"type": "string", "enum": SUJETS,
                      "description": "tva : taux de TVA d'un produit · accord : accord ou remise d'un fournisseur · "
                                     "produit : informations sur un produit (prix, dimensions, temps de pose, fournisseur) · "
                                     "regle : lire une règle par son code · devis : devis de l'atelier (liste, "
                                     "nombre, montant, statut, devis ou clients à relancer, devis d'un client ou d'un ouvrage) · "
                                     "pose : poses du planning (équipe, heures, dépassements)"},
            "produit": facultatif("string", "Pour tva et produit : toujours rempli ; pour devis et pose : seulement si "
                                            "la question nomme un ouvrage. Les mots du produit "
                                            "recopiés de la question (type, matériau, marque) ou sa référence "
                                            "exacte, même s'ils ne figurent pas tels quels dans le catalogue "
                                            "(« bibliothèque sur mesure », « dressing »). Le catalogue "
                                            f"comprend : {categories}."),
            "batiment": facultatif("array", "Passages exacts de la question qui décrivent le bâtiment des travaux. "
                                            "Chaque passage garde le mot du bâtiment avec son année ou son âge : "
                                            "« maison de 1978 », « construit en 1978 », « extension de 2026 », "
                                            "jamais « 1978 » seul. Jamais une quantité, une date de pose ou de devis.",
                                   items={"type": "string"}),
            "usage": facultatif("string", "Mot de la question qui dit l'usage, recopié tel quel : maison, "
                                          "appartement, logement, local professionnel…"),
            "client": facultatif("string", "Pour tva, devis et pose : nom du client recopié de la question tel quel, "
                                           "par exemple « les Gaudin » ou « Mme Pasquier » ; null si aucun client "
                                           "n'est nommé."),
            "statut": facultatif("string", "Pour devis : statut demandé. en_attente = envoyés ou relancés, sans "
                                           "réponse ; sans_statut = statut vide dans le suivi.",
                                 enum=STATUTS + [None]),
            "a_relancer": facultatif("boolean", "Pour devis : true si la question demande les devis ou les clients "
                                                "à relancer (« quels clients relancer ? », « qui n'a pas répondu ? »)."),
            "equipe": facultatif("string", "Pour pose : nom de l'équipe ou du poseur recopié de la question."),
            "depassement": facultatif("boolean", "Pour pose : true si la question porte sur les poses qui dépassent "
                                                 "le temps prévu."),
            "calcul": facultatif("string", "Pour devis et pose : liste (par défaut), nombre, total (somme des montants "
                                           "ou des heures), plus_eleve, plus_faible (montant d'un devis, écart d'une pose).",
                                 enum=CALCULS + [None]),
            "fournisseur": facultatif("string", "Nom du fournisseur recopié de la question ; vide pour tous les accords."),
            "date": facultatif("string", "Passage exact de la question qui donne la date demandée pour un accord, "
                                         "par exemple « le 15 janvier »."),
            "code_regle": facultatif("string", "Code exact d'une règle citée dans la question.",
                                     enum=[r.code for r in referentiel.regles] + [None]),
        },
    }
    demande["required"] = list(demande["properties"])
    return {"type": "function", "function": {
        "name": NOM_OUTIL,
        "description": "Interroge le référentiel des Ateliers Michel. Une demande par sujet de la question.",
        "parameters": {"type": "object", "properties": {"demandes": {"type": "array", "items": demande}},
                       "required": ["demandes"]},
    }}


# --- Aides de rédaction ---------------------------------------------------------------------

def liste_fr(elements: list[str]) -> str:
    return elements[0] if len(elements) == 1 else f"{', '.join(elements[:-1])} et {elements[-1]}"


def jour_fr(jour: date) -> str:
    return f"{jour:%d/%m/%Y}"


def phrase_faits(faits: list[str]) -> str:
    return f" Faits retenus : {', '.join(faits)}." if faits else ""


def source_produit(produit: Produit) -> Source:
    return Source(reference=produit.ref, onglet=ONGLET_PRODUITS, origine=produit.source_catalogue)


def source_regle(regle: Regle) -> Source:
    return Source(reference=regle.code, onglet=ONGLET_REGLES, origine=regle.source_reglementaire)


def description_produit(produit: Produit) -> str:
    mesure = f", {produit.type_performance} {nombre_fr(produit.performance)}" if produit.performance is not None else ""
    return f"{produit.ref} ({produit.designation} ; {produit.categorie}, {produit.fournisseur}{mesure})"


def euros(centimes: int) -> str:
    """147000 → « 1 470,00 € »."""
    return f"{centimes / 100:,.2f} €".replace(",", " ").replace(".", ",")


def fiche_produit(produit: Produit) -> str:
    """La description, plus ce que Bruno demande d'un produit : dimensions, prix de vente, temps de pose."""
    details = [
        f"dimensions {produit.dimensions}" if produit.dimensions else None,
        f"prix de vente {euros(produit.prix_vente_ht_centimes)} HT" if produit.prix_vente_ht_centimes is not None else None,
        f"pose {nombre_fr(produit.temps_pose_heures)} h" if produit.temps_pose_heures is not None else None,
    ]
    details = [d for d in details if d]
    return f"{description_produit(produit)} : {', '.join(details)}" if details else description_produit(produit)


def trouver_produits(description: str, referentiel: Referentiel, recherche: RechercheProduit) -> list[Produit]:
    """Référence exacte d'abord, sinon recherche plein texte."""
    par_ref = {produit.ref.lower(): produit for produit in referentiel.produits}
    cle = description.strip().lower()
    if not cle:
        return []
    if cle in par_ref:
        return [par_ref[cle]]
    return [par_ref[ref.lower()] for ref in recherche.chercher(description) if ref.lower() in par_ref]


def texte(demande: dict, champ: str) -> str:
    valeur = demande.get(champ)
    return valeur.strip() if isinstance(valeur, str) else ""


def produit_manquant(sujet: str) -> ResultatOutil:
    return ResultatOutil(sujet=sujet, statut="precision_requise", phrase="De quel produit s'agit-il ?")


# --- Notes de chantier ----------------------------------------------------------------------

def source_note(chantier: Chantier) -> Source:
    return Source(reference=chantier.note, onglet=ONGLET_NOTES, origine=f"Chantier {chantier.client}")


def sans_ouvrage(chantier: Chantier, description: str) -> ResultatOutil:
    """Aucun ouvrage du chantier n'est rattaché à un produit trouvé : pas de taux, on le dit."""
    sans_produit = [f"« {o.passage} »" for o in chantier.ouvrages if not o.produits]
    detail = f" Sans produit correspondant dans le référentiel : {', '.join(sans_produit)}." if sans_produit else ""
    return ResultatOutil(
        sujet="tva", statut="non_trouve",
        phrase=f"Aucun ouvrage relevé chez {chantier.client} ({chantier.note}) ne correspond à un produit "
               f"du référentiel pour « {description} ».{detail}",
        sources=[source_note(chantier)],
    )


def remplacement_selon_la_note(reserves: list[str], ouvrages: list[OuvrageReleve],
                               correspondances: dict) -> tuple[list[str], str]:
    """Remplacement établi par la note pour chaque ouvrage visé : la réserve correspondante disparaît.
    Sinon elle reste, et la réponse dit pour quel ouvrage la note ne le précise pas."""
    a_lever = set(correspondances["notes"]["reserves_remplacement"]) & set(reserves)
    if not ouvrages or not a_lever:
        return reserves, ""
    if all(o.remplacement is True for o in ouvrages):
        passages = ", ".join(f"« {o.remplacement_passage} »" for o in ouvrages)
        return [r for r in reserves if r not in a_lever], f" Remplacement établi par la note : {passages}."
    flous = ", ".join(f"« {o.passage} »" for o in ouvrages if o.remplacement is not True)
    return reserves, f" La note ne précise pas le remplacement pour {flous}."


# --- TVA ------------------------------------------------------------------------------------

def demande_tva(demande: dict, referentiel: Referentiel, recherche: RechercheProduit,
                requete: QuestionRequete, au: date, correspondances: dict) -> ResultatOutil:
    description = texte(demande, "produit")
    if not description:
        return produit_manquant("tva")
    client = texte(demande, "client")
    chantier = None
    # Le nom, sans titre (« les », « Mme »), doit figurer dans la question : un client inventé est ignoré.
    if client and present(nom_client(client, correspondances), requete.question):
        chantier = trouver_chantier(client, referentiel.chantiers, correspondances)
        if chantier is None:
            return ResultatOutil(sujet="tva", statut="non_trouve",
                                 phrase=f"Aucune note de chantier pour le client « {client} » : "
                                        "je ne peux pas savoir de quel chantier il s'agit.")
    produits = trouver_produits(description, referentiel, recherche)
    ouvrages = []
    if chantier is not None:                                  # seuls les produits rattachés à ses ouvrages
        ouvrages = [o for o in chantier.ouvrages if {p.ref for p in produits} & set(o.produits)]
        if not ouvrages:
            return sans_ouvrage(chantier, description)
        produits = [p for p in produits if any(p.ref in o.produits for o in ouvrages)]
    if not produits:
        return ResultatOutil(sujet="tva", statut="non_trouve",
                             phrase=f"Aucun produit du référentiel ne correspond à « {description} ».")
    passages = demande.get("batiment") if isinstance(demande.get("batiment"), list) else []
    contexte = resoudre_contexte(
        requete.question, passages=passages, mot_usage=demande.get("usage"),
        requete_logement=requete.logement_plus_de_2_ans, requete_usage=requete.usage,
        au=au, correspondances=correspondances,
    )
    if chantier is not None:
        contexte = avec_chantier(contexte, chantier, au)
    if contexte.conflits:
        return ResultatOutil(sujet="tva", statut="precision_requise", phrase=" ".join(contexte.conflits))

    decision = tva_pour_candidats(produits, referentiel.regles, contexte.logement_plus_de_2_ans,
                                  contexte.usage, correspondances)
    refs = liste_fr(decision.produits)
    faits = phrase_faits(contexte.faits)
    notes = [source_note(chantier)] if chantier else []
    if decision.statut == "repondu":
        regle = next(r for r in referentiel.regles if r.code == decision.regle)
        reserves, remplacement = remplacement_selon_la_note(decision.reserves, ouvrages, correspondances)
        return ResultatOutil(
            sujet="tva", statut="repondu",
            phrase=f"TVA à {pourcent(decision.taux_tva)} pour {refs} (règle {decision.regle}). "
                   f"{decision.motif.replace('<=', '≤')}.{faits}{remplacement}",
            sources=[source_regle(regle), *map(source_produit, produits), *notes],
            reserves=reserves,
        )
    if decision.statut == "donnee_manquante":
        return ResultatOutil(sujet="tva", statut="donnee_manquante", phrase=f"{decision.motif}{faits}",
                             sources=[*map(source_produit, produits), *notes])
    if chantier is not None and chantier.annee is None and "logement_plus_de_2_ans" in decision.precisions:
        faits = f" La note {chantier.note} ne donne pas l'âge du logement.{faits}"
    if decision.precisions == ["produit"]:
        return ResultatOutil(
            sujet="tva", statut="precision_requise",
            phrase=f"Plusieurs produits correspondent, avec des TVA différentes : "
                   f"{' ; '.join(map(description_produit, produits))}. Lequel ?{faits}",
        )
    questions = " ".join(QUESTIONS_PRECISION[p] for p in decision.precisions)
    return ResultatOutil(sujet="tva", statut="precision_requise",
                         phrase=f"Pour donner la TVA de {refs}, il me faut une précision. {questions}{faits}")


# --- Accords --------------------------------------------------------------------------------

VERBES = {  # présent, futur, passé : (être, ne plus être, prendre fin)
    "present": ("est", "n'est plus", "il a pris fin"),
    "futur": ("sera", "ne sera plus", "il finit"),
    "passe": ("était", "n'était plus", "il avait pris fin"),
}


def phrase_accord(etat: EtatAccord, jour: date, au: date) -> str:
    if etat.statut == "fabrication_interne":
        return f"{etat.fournisseur} est une fabrication interne : pas d'accord fournisseur."
    if etat.statut == "aucun_accord":
        return f"Aucun accord n'est enregistré pour {etat.fournisseur}."
    if etat.date_fin is None:
        return f"L'accord {etat.fournisseur} n'est pas considéré comme actif : date de fin absente."
    temps = "futur" if jour > au else "passe" if jour < au else "present"
    etre, plus, fin = VERBES[temps]
    debut = "L'accord" if temps == "present" else f"Au {jour_fr(jour)}, l'accord"
    date_fin = jour_fr(etat.date_fin)
    if etat.actif:
        alerte = f" (fin dans {etat.jours_restants} jours)" if etat.expire_bientot and temps == "present" else ""
        return f"{debut} {etat.fournisseur} {etre} actif : remise de {pourcent(etat.remise_pct or 0)}, " \
               f"jusqu'au {date_fin}{alerte}."
    if etat.date_fin < jour:
        cause = "déclaré inactif dans le référentiel, " if not etat.actif_declare else ""
        return f"{debut} {etat.fournisseur} {plus} actif : {cause}{fin} le {date_fin}."
    return f"{debut} {etat.fournisseur} {etre} déclaré inactif dans le référentiel (fin prévue le {date_fin})."


def demande_accord(demande: dict, referentiel: Referentiel, requete: QuestionRequete, au: date,
                   correspondances: dict, **_) -> ResultatOutil:
    passage = texte(demande, "date")
    try:
        jour = date_demandee(passage, requete.question, au) or au
    except ValueError:
        return ResultatOutil(sujet="accord", statut="precision_requise",
                             phrase=f"Je n'ai pas compris la date « {passage} » : à quelle date (jour/mois/année) ?")
    fournisseur = texte(demande, "fournisseur")
    if fournisseur:
        etats = accords_du_fournisseur(fournisseur, fournisseurs(referentiel.produits), referentiel.accords,
                                       jour, correspondances)
    else:
        etats = etat_accords(referentiel.accords, jour, correspondances["jours_alerte_expiration"])
    if all(etat.statut == "fournisseur_inconnu" for etat in etats):
        return ResultatOutil(sujet="accord", statut="non_trouve",
                             phrase=f"Aucun fournisseur du référentiel ne correspond à « {fournisseur} ».")

    phrases = [phrase_accord(etat, jour, au) for etat in etats]
    if len(etats) > 1:                          # le compte est fait par le code
        actifs = sorted(etat.fournisseur for etat in etats if etat.actif)
        prefixe = "" if jour == au else f"Au {jour_fr(jour)}, "
        verbe = "sont actifs" if len(actifs) > 1 else "est actif"
        noms = f" : {', '.join(actifs)}" if actifs else ""
        phrases.insert(0, f"{prefixe}{len(actifs)} accords sur {len(etats)} {verbe}{noms}.")
    return ResultatOutil(
        sujet="accord", statut="repondu", phrase=" ".join(phrases),
        sources=[Source(reference=etat.fournisseur,
                        onglet=ONGLET_ACCORDS if etat.statut == "accord" else ONGLET_PRODUITS)
                 for etat in etats],
        reserves=list(dict.fromkeys(etat.note for etat in etats if etat.note)),
    )


# --- Produit et règle -----------------------------------------------------------------------

def demande_produit(demande: dict, referentiel: Referentiel, recherche: RechercheProduit, **_) -> ResultatOutil:
    description = texte(demande, "produit")
    if not description:
        return produit_manquant("produit")
    produits = trouver_produits(description, referentiel, recherche)
    if not produits:
        return ResultatOutil(sujet="produit", statut="non_trouve",
                             phrase=f"Aucun produit du référentiel ne correspond à « {description} ».")
    return ResultatOutil(
        sujet="produit", statut="repondu",
        phrase=f"Produits correspondants : {' ; '.join(map(fiche_produit, produits))}.",
        sources=list(map(source_produit, produits)),
    )


def demande_regle(demande: dict, referentiel: Referentiel, correspondances: dict, **_) -> ResultatOutil:
    code = texte(demande, "code_regle").upper()
    regle = next((r for r in referentiel.regles if r.code == code), None)
    if regle is None:
        return ResultatOutil(sujet="regle", statut="non_trouve",
                             phrase=f"Aucune règle du référentiel ne correspond à « {code} ».")
    morceaux = [f"Règle {regle.code} : {regle.condition}."]
    if regle.taux_tva is not None:
        morceaux.append(f"TVA à {pourcent(regle.taux_tva)}.")
    if regle.majoration_pose_pct:
        morceaux.append(f"Majoration du temps de pose : {pourcent(regle.majoration_pose_pct)}.")
    return ResultatOutil(
        sujet="regle", statut="repondu", phrase=" ".join(morceaux), sources=[source_regle(regle)],
        reserves=correspondances["regles"].get(regle.code, {}).get("reserves", []),
    )


# --- Activité : devis et poses ---------------------------------------------------------------

LIBELLES_STATUT = {
    "brouillon": "en brouillon", "envoye": "envoyés", "relance": "relancés",
    "en_attente": "en attente de réponse (envoyés ou relancés)", "signe": "signés", "perdu": "perdus",
    "sans_statut": "sans statut dans le suivi",
}


def montant_fr(montant: float | None) -> str:
    return "montant inconnu" if montant is None else euros(round(montant * 100))


def chantier_du_client(nom: str, referentiel: Referentiel, correspondances: dict) -> Chantier | None:
    return trouver_chantier(nom, referentiel.chantiers, correspondances)


def client_demande(demande: dict, requete: QuestionRequete, correspondances: dict) -> str:
    """Clé du client nommé dans la question (sans titre ni accent). Un nom absent de la question est ignoré."""
    client = texte(demande, "client")
    cle = nom_client(client, correspondances) if client else ""
    return cle if cle and present(cle, requete.question) else ""


def ouvrages_demandes(description: str, referentiel: Referentiel, recherche: RechercheProduit,
                      correspondances: dict) -> set[str]:
    """Types d'ouvrage du suivi visés par les mots de la question : même type et même matériau
    (« fenêtre pvc »), sinon ceux reliés aux produits trouvés par la recherche (« somfy »)."""
    type_ouvrage, materiaux = regle_type(description, correspondances), materiaux_de(description, correspondances)
    if type_ouvrage or materiaux:
        return {o.nom for o in referentiel.ouvrages
                if (not type_ouvrage or regle_type(o.nom, correspondances) == type_ouvrage)
                and (not materiaux or materiaux & materiaux_de(o.nom, correspondances))}
    refs = {p.ref for p in trouver_produits(description, referentiel, recherche)}
    return {o.nom for o in referentiel.ouvrages if refs & set(o.produits)}


def ligne_devis(d: Devis) -> str:
    ouvrages = f" : {', '.join(d.ouvrages)}" if d.ouvrages else ""
    return f"• {d.num} du {jour_fr(d.date)}, {d.client} ({d.ville or 'ville inconnue'}), {montant_fr(d.montant)}, " \
           f"{d.statut or 'statut inconnu'}{ouvrages}"


def ligne_pose(p: Pose) -> str:
    heures = f"{nombre_fr(p.heures_prevues)} h prévues" if p.heures_prevues is not None else "heures prévues inconnues"
    if p.heures_reelles is not None:
        ecart = f" ({'+' if (p.ecart_pct or 0) > 0 else ''}{nombre_fr(p.ecart_pct)} %)" if p.ecart_pct is not None else ""
        heures += f", {nombre_fr(p.heures_reelles)} h réelles{ecart}"
    note = f", {p.note}" if p.note else ""
    return f"• {jour_fr(p.date)}, {p.equipe or 'équipe inconnue'}, {p.client} : {p.ouvrage}, {heures}{note}"


def filtres_communs(elements: list, demande: dict, referentiel: Referentiel, recherche: RechercheProduit,
                    requete: QuestionRequete, correspondances: dict, sujet: str):
    """Filtres client et ouvrage, partagés par les devis et les poses. Renvoie (éléments, libellés,
    chantier du client, résultat non_trouve éventuel)."""
    libelles, chantier = [], None
    cle = client_demande(demande, requete, correspondances)
    if cle:
        elements = [e for e in elements if nom_client(e.client, correspondances) == cle]
        if not elements:
            return [], [], None, ResultatOutil(sujet=sujet, statut="non_trouve",
                                               phrase=f"Aucun {'devis' if sujet == 'devis' else 'pose'} pour le client "
                                                      f"« {texte(demande, 'client')} ».")
        libelles.append(f"de {elements[0].client}")
        chantier = chantier_du_client(elements[0].client, referentiel, correspondances)
    description = texte(demande, "produit")
    if description:
        noms = ouvrages_demandes(description, referentiel, recherche, correspondances)
        if not noms:
            return [], [], None, ResultatOutil(sujet=sujet, statut="non_trouve",
                                               phrase=f"Aucun ouvrage du suivi de l'atelier ne correspond à « {description} ».")
        elements = [e for e in elements if noms & set(e.ouvrages if isinstance(e, Devis) else [e.ouvrage])]
        libelles.append(f"pour {liste_fr(sorted(noms))}")
    return elements, libelles, chantier, None


def avec_note(phrase: str, sources: list[Source], chantier: Chantier | None) -> tuple[str, list[Source]]:
    """Le client a une note de chantier : on la signale, c'est le lien entre l'activité et la visite."""
    if chantier is None:
        return phrase, sources
    batiment = f", {chantier.logement or 'bâtiment'} de {chantier.annee}" if chantier.annee else ""
    return f"{phrase}\nNote de chantier : {chantier.note}{batiment}.", [*sources, source_note(chantier)]


def demande_devis(demande: dict, referentiel: Referentiel, recherche: RechercheProduit, requete: QuestionRequete,
                  au: date, correspondances: dict) -> ResultatOutil:
    reglages = correspondances["activite"]
    devis, libelles, chantier, vide = filtres_communs(referentiel.devis, demande, referentiel, recherche, requete,
                                                      correspondances, "devis")
    if vide:
        return vide
    reserves = []
    statut = demande.get("statut")
    if statut == "sans_statut":
        devis = [d for d in devis if d.statut is None]
    elif statut in reglages["statuts"]:
        sans = sum(d.statut is None for d in devis)
        devis = [d for d in devis if d.statut in reglages["statuts"][statut]]
        if sans:
            reserves.append(f"{sans} devis sans statut dans le suivi ne sont pas comptés.")
    if statut in LIBELLES_STATUT:
        libelles.insert(0, LIBELLES_STATUT[statut])
    if demande.get("a_relancer") is True:
        jours = reglages["jours_relance_devis"]
        limite = au - timedelta(days=jours)
        devis = [d for d in devis if d.statut in ("envoyé", "relancé") and d.date <= limite]
        libelles.insert(0, f"à relancer (envoyés ou relancés depuis au moins {jours} jours)")
    filtres = "".join(f" {libelle}" for libelle in libelles)
    calcul = demande.get("calcul") if demande.get("calcul") in CALCULS else "liste"

    if not devis:
        phrase, sources = avec_note(f"Aucun devis{filtres}.", [], chantier)
        return ResultatOutil(sujet="devis", statut="repondu", phrase=phrase, sources=sources, reserves=reserves)

    chiffres = [d for d in devis if d.montant is not None]
    if calcul in ("plus_eleve", "plus_faible") and chiffres:
        retenu = (max if calcul == "plus_eleve" else min)(chiffres, key=lambda d: d.montant)
        mot = "le plus élevé" if calcul == "plus_eleve" else "le plus faible"
        phrase, montres = f"Devis {mot} parmi {len(devis)} devis{filtres} :\n{ligne_devis(retenu)}", [retenu]
    elif calcul == "total":
        total = sum(d.montant for d in chiffres)
        inconnus = len(devis) - len(chiffres)
        reste = f" ({inconnus} sans montant)" if inconnus else ""
        phrase, montres = f"Montant total de {len(devis)} devis{filtres}{reste} : {montant_fr(total)}.", []
    else:
        devis = sorted(devis, key=lambda d: (d.date, d.num), reverse=True)
        montres = devis[:reglages["lignes_max"]]
        suite = f". Les {len(montres)} plus récents :" if len(devis) > len(montres) else " :"
        clients = ""
        if demande.get("a_relancer") is True:          # « quels clients relancer ? » : le compte par client
            par_client = {}
            for d in devis:
                par_client[d.client] = par_client.get(d.client, 0) + 1
            clients = "\nClients : " + ", ".join(f"{nom} ({n})" for nom, n in sorted(par_client.items(),
                                                                                      key=lambda x: (-x[1], x[0])))
        phrase = f"{len(devis)} devis{filtres}{clients}{suite}\n" + "\n".join(map(ligne_devis, montres))
    phrase, sources = avec_note(phrase, [Source(reference=d.num, onglet=ONGLET_DEVIS) for d in montres], chantier)
    return ResultatOutil(sujet="devis", statut="repondu", phrase=phrase, sources=sources, reserves=reserves)


def demande_pose(demande: dict, referentiel: Referentiel, recherche: RechercheProduit, requete: QuestionRequete,
                 correspondances: dict, **_) -> ResultatOutil:
    reglages = correspondances["activite"]
    poses, libelles, chantier, vide = filtres_communs(referentiel.poses, demande, referentiel, recherche, requete,
                                                      correspondances, "pose")
    if vide:
        return vide
    equipe = texte(demande, "equipe")
    if equipe:
        poses = [p for p in poses if p.equipe and normaliser(equipe) in normaliser(p.equipe)]
        libelles.append(f"de l'équipe {equipe}")
    if demande.get("depassement") is True:
        tolerance = reglages["tolerance_pose_pct"]
        poses = [p for p in poses if p.heures_reelles is not None and (p.ecart_pct or 0) > tolerance]
        libelles.insert(0, f"en dépassement (plus de {nombre_fr(tolerance)} % au-delà du temps prévu)")
    filtres = "".join(f" {libelle}" for libelle in libelles)
    calcul = demande.get("calcul") if demande.get("calcul") in CALCULS else "liste"
    if not poses:
        phrase, sources = avec_note(f"Aucune pose{filtres}.", [], chantier)
        return ResultatOutil(sujet="pose", statut="repondu", phrase=phrase, sources=sources)

    mesurees = [p for p in poses if p.ecart_pct is not None]
    if calcul in ("plus_eleve", "plus_faible") and mesurees:
        retenue = (max if calcul == "plus_eleve" else min)(mesurees, key=lambda p: p.ecart_pct)
        mot = "le plus fort" if calcul == "plus_eleve" else "le plus faible"
        phrase, montres = f"Écart {mot} parmi {len(poses)} poses{filtres} :\n{ligne_pose(retenue)}", [retenue]
    elif calcul == "total":
        prevues = sum(p.heures_prevues or 0 for p in poses)
        reelles = [p for p in poses if p.heures_reelles is not None]
        phrase = (f"{len(poses)} poses{filtres} : {nombre_fr(prevues)} h prévues ; "
                  f"{nombre_fr(sum(p.heures_reelles for p in reelles))} h réelles sur les {len(reelles)} poses terminées.")
        montres = []
    else:
        poses = sorted(poses, key=lambda p: (p.date, p.id), reverse=True)
        montres = poses[:reglages["lignes_max"]]
        suite = f". Les {len(montres)} plus récentes :" if len(poses) > len(montres) else " :"
        phrase = f"{len(poses)} poses{filtres}{suite}\n" + "\n".join(map(ligne_pose, montres))
    phrase, sources = avec_note(phrase, [Source(reference=f"{jour_fr(p.date)} · {p.client}", onglet=ONGLET_POSES) for p in montres],
                                chantier)
    return ResultatOutil(sujet="pose", statut="repondu", phrase=phrase, sources=sources)


DEMANDES = {"tva": demande_tva, "accord": demande_accord, "produit": demande_produit, "regle": demande_regle,
            "devis": demande_devis, "pose": demande_pose}


def executer(arguments: str | dict | None, **contexte) -> list[ResultatOutil]:
    """Exécute chaque demande. Des arguments illisibles ou un sujet inconnu ne donnent aucun résultat."""
    if isinstance(arguments, str):
        try:
            arguments = json.loads(arguments or "{}")
        except json.JSONDecodeError:
            return []
    demandes = arguments.get("demandes") if isinstance(arguments, dict) else None
    if not isinstance(demandes, list):
        return []
    return [DEMANDES[d["sujet"]](d, **contexte) for d in demandes
            if isinstance(d, dict) and d.get("sujet") in DEMANDES]
