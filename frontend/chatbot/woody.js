function normaliserQuestion(texte) {
  return texte.toLowerCase().normalize("NFD").replace(/\p{M}/gu, "")
    .replace(/[’']/g, " ").replace(/[?!.,]+$/, "").replace(/\s+/g, " ").trim();
}

const nombresDevis = {
  un: 1, deux: 2, trois: 3, quatre: 4, cinq: 5,
  six: 6, sept: 7, huit: 8, neuf: 9, dix: 10,
};

function reconnaitreDerniersDevis(texte) {
  const correspondance = /^(?:(?:quels sont|quel est|montre moi|affiche moi|liste moi|donne moi|affiche|liste) )?(?:(?:les|le) )?(?:(10|[1-9]|un|deux|trois|quatre|cinq|six|sept|huit|neuf|dix) )?derniers? devis(?: et (?:leurs? |les? )?statuts?| avec (?:leurs? |les? )?statuts?)?$/.exec(texte);
  if (!correspondance) return null;
  const nombre = correspondance[1];
  return { limite: nombre ? nombresDevis[nombre] ?? Number(nombre) : /\bdernier devis$/.test(texte) ? 1 : 3 };
}

const questionChiffreAffaires = /^(?:(?:quel est|c est quoi|combien vaut|donne moi|affiche) )?(?:le )?(?:chiffre d affaires|ca|total facture)(?: total)?(?: de l atelier| sur la periode affichee)?$/;

export function installerWoody(page, { lire, lireTableau, lireAlertes, formatDate, formatMontant }) {
  const pages = {
    "/": {
      titre: "Tableau de bord",
      accueil: "Je peux te donner le chiffre d’affaires de la période affichée ou chercher une information dans le référentiel.",
      question: "Quel est le chiffre d’affaires sur la période affichée ?",
      reconnaitre: texte => questionChiffreAffaires.test(texte) ? {} : null,
      async reponse() {
        const { ventes } = await lireTableau();
        const periode = document.getElementById("period");
        if (!periode?.value) return ["Aucune période disponible sur le tableau de bord."];
        const [annee, semestre] = periode.value.split("-");
        const total = ventes.reduce((montant, vente) => {
          const [anneeVente, mois] = vente.mois.split("-");
          const incluse = anneeVente === annee &&
            (semestre === "0" || (semestre === "1" ? Number(mois) <= 6 : Number(mois) > 6));
          return incluse ? montant + (vente.montant ?? 0) : montant;
        }, 0);
        return [`Pour la période « ${periode.selectedOptions[0].textContent} », le chiffre d’affaires facturé est de ${formatMontant(total)}.`];
      },
    },
    "/devis/": {
      titre: "Devis",
      accueil: "Je peux te montrer les derniers devis et leur statut. Tu peux aussi me poser une question sur les devis d’un client ou les relances.",
      question: "Quels sont les derniers devis ?",
      reconnaitre: reconnaitreDerniersDevis,
      async reponse({ limite }) {
        const { devis } = await lireTableau();
        return devis.slice(0, limite).map(d =>
          `${d.num_devis} · ${d.client || "Client inconnu"} · ${d.statut || "Statut inconnu"} · ${formatMontant(d.montant, 2)}`
        );
      },
    },
    "/planning/": {
      titre: "Planning de pose",
      accueil: "Je peux te montrer les dernières poses. Depuis la fiche d’une pose en dépassement, clique sur « Demander à Woody pourquoi » pour vérifier les heures et la note.",
      question: "Quelles sont les dernières poses du planning ?",
      async reponse() {
        const poses = await lire("/api/planning");
        return poses.slice(0, 3).map(p =>
          `${formatDate(p.date_pose)} · ${p.equipe || "Équipe non renseignée"} · ${p.ouvrage || "Ouvrage non renseigné"}`
        );
      },
    },
    "/factures/": {
      titre: "Factures",
      accueil: "Je peux te montrer les dernières factures fournisseurs validées et leur montant TTC.",
      question: "Quelles sont les dernières factures validées ?",
      async reponse() {
        const factures = await lire("/api/factures?limite=3");
        return factures.map(f =>
          `${f.numero} · ${f.fournisseur} · ${formatMontant(f.total_ttc_centimes / 100, 2)} TTC`
        );
      },
    },
    "/alertes/": {
      titre: "Alertes",
      accueil: "Je peux te résumer les alertes actives selon les seuils de l’atelier.",
      question: "Quelles alertes sont à vérifier ?",
      async reponse() {
        const alertes = await lireAlertes();
        return alertes.filter(a => a.nombre).map(a => `${a.titre} · ${a.nombre}`);
      },
    },
    "/pre-devis/": {
      titre: "Pré-devis",
      accueil: "Je peux t’aider à préparer ton pré-devis en vérifiant les références, les tarifs, le temps de pose et les règles de TVA. Que veux-tu vérifier ?",
    },
    "/catalogue/": {
      titre: "Catalogue",
      accueil: "Je peux chercher une référence, ses dimensions ou son tarif dans le catalogue. Quel produit cherches-tu ?",
    },
  };
  const configuration = pages[page];
  if (!configuration) return;

  const style = document.createElement("link");
  style.rel = "stylesheet";
  style.href = "/chatbot/woody.css";
  document.head.append(style);
  document.body.insertAdjacentHTML("beforeend", `    <button class="woody-launcher" id="woody-open" type="button" aria-controls="woody-panel" aria-expanded="false">
      <img src="/chatbot/woody-repond.png" alt="" width="42" height="42">
      <span>Parler à Woody</span>
    </button>
    <section class="woody" id="woody-panel" role="dialog" aria-labelledby="woody-title" hidden>
      <header class="woody-heading">
        <img id="woody-avatar" src="/chatbot/woody-repond.png" alt="" width="68" height="68">
        <div>
          <h2 id="woody-title">Woody</h2>
          <p id="woody-topic"></p>
        </div>
        <button class="woody-expand" id="woody-expand" type="button" aria-label="Agrandir Woody" title="Agrandir Woody" aria-pressed="false">⤢</button>
        <button class="woody-close" id="woody-close" type="button" aria-label="Réduire Woody" title="Réduire Woody">−</button>
        <button class="woody-clear" id="woody-clear" type="button" aria-label="Effacer la conversation" title="Effacer la conversation" aria-haspopup="dialog">×</button>
      </header>
      <div id="woody-messages" role="log" aria-label="Conversation avec Woody"></div>
      <p id="woody-status" role="status"></p>
      <form id="woody-form">
        <fieldset id="woody-details" hidden>
          <legend>Préciser les informations du chantier</legend>
          <label for="woody-reference">Référence du produit</label>
          <select id="woody-reference"><option value="">Choisir une référence</option></select>
          <label for="woody-usage">Usage du local</label>
          <select id="woody-usage"><option value="">D’après la note ou à préciser</option><option value="logement">Logement</option><option value="professionnel">Professionnel</option></select>
          <label for="woody-date">Date d’achèvement si connue</label>
          <input type="date" id="woody-date">
          <label for="woody-year">Année d’achèvement si la date est inconnue</label>
          <input type="number" id="woody-year" min="1000" max="9999">
          <label for="woody-works">Nature des travaux</label>
          <select id="woody-works"><option value="">D’après la note ou à préciser</option><option value="remplacement">Remplacement</option><option value="renovation">Rénovation</option><option value="autre">Autre</option></select>
          <label for="woody-door">Pour une porte, donne-t-elle sur l’extérieur ?</label>
          <select id="woody-door"><option value="">À préciser</option><option value="oui">Oui</option><option value="non">Non</option></select>
        </fieldset>
        <div class="woody-compose">
          <input id="woody-question" aria-label="Ta question" maxlength="500" placeholder="Écris ta question…">
          <button id="woody-submit" type="submit" aria-label="Envoyer la question">↑</button>
        </div>
      </form>
    </section>
    <dialog id="woody-confirm-clear" aria-labelledby="woody-confirm-title" aria-describedby="woody-confirm-description">
      <h2 id="woody-confirm-title">Effacer cette conversation ?</h2>
      <p id="woody-confirm-description">Tous les messages de cette page seront supprimés.</p>
      <form method="dialog" class="actions">
        <button type="submit" class="secondary" value="cancel" autofocus>Annuler</button>
        <button type="submit" value="clear">Effacer et fermer</button>
      </form>
    </dialog>
  `);

  const cleHistorique = `woody:conversation:${page}`;
  let historique = [];
  try {
    const sauvegarde = JSON.parse(sessionStorage.getItem(cleHistorique));
    if (Array.isArray(sauvegarde)) historique = sauvegarde;
  } catch {
    // Woody reste utilisable quand le navigateur bloque le stockage.
  }

  const element = (id) => document.getElementById("woody-" + id);
  const form = element("form");
  const question = element("question");
  const details = element("details");
  const reference = element("reference");
  const avatar = element("avatar");
  const status = element("status");
  const submit = element("submit");
  let derniereQuestion = "";
  let catalogue;
  let requeteEnCours;
  let questionPreparee;

  const bouton = element("open");
  const panneau = element("panel");
  element("topic").textContent = configuration.titre;
  const fil = element("messages");
  let filAffiche = false;

  function afficherAccueil() {
    afficherMessage("Woody", `Bonjour ! ${configuration.accueil}`);
    if (configuration.question) {
      const suggestion = document.createElement("button");
      suggestion.type = "button";
      suggestion.className = "woody-suggestion";
      suggestion.textContent = configuration.question;
      suggestion.addEventListener("click", () => {
        if (submit.disabled) return;
        question.value = configuration.question;
        form.requestSubmit();
      });
      fil.append(suggestion);
    }
  }

  function afficherConversation(ouverte) {
    panneau.hidden = !ouverte;
    bouton.setAttribute("aria-expanded", String(ouverte));
    if (ouverte && !filAffiche) {
      afficherAccueil();
      historique.forEach(entree => afficherMessage(...entree));
      filAffiche = true;
    }
    if (ouverte) fil.scrollTop = fil.scrollHeight;
    (ouverte ? question : bouton).focus();
  }

  bouton.addEventListener("click", () => afficherConversation(panneau.hidden));
  document.addEventListener("woody:preparer-question", ({ detail }) => {
    afficherConversation(true);
    if (submit.disabled) return;
    questionPreparee = detail;
    question.value = detail.texte;
    question.dispatchEvent(new Event("input"));
  });
  const expand = element("expand");
  expand.addEventListener("click", () => {
    const expanded = panneau.classList.toggle("expanded");
    expand.setAttribute("aria-pressed", String(expanded));
    expand.setAttribute("aria-label", expanded ? "Réduire la taille de Woody" : "Agrandir Woody");
    expand.title = expanded ? "Réduire la taille de Woody" : "Agrandir Woody";
    expand.textContent = expanded ? "⤡" : "⤢";
  });
  element("close").addEventListener("click", () => afficherConversation(false));
  const confirmation = element("confirm-clear");
  element("clear").addEventListener("click", () => {
    confirmation.returnValue = "";
    confirmation.showModal();
  });
  confirmation.addEventListener("close", () => {
    if (confirmation.returnValue !== "clear") return;

    requeteEnCours?.abort();
    retablirSaisie();
    historique = [];
    try {
      sessionStorage.removeItem(cleHistorique);
    } catch {
      // La suppression s’applique au fil affiché même si le stockage est bloqué.
    }
    derniereQuestion = "";
    questionPreparee = undefined;
    form.reset();
    reference.replaceChildren(new Option("Choisir une référence", ""));
    details.hidden = true;
    status.textContent = "";
    fil.replaceChildren();
    filAffiche = false;
    afficherConversation(false);
  });
  panneau.addEventListener("keydown", (event) => {
    if (event.key === "Escape") afficherConversation(false);
  });

  function message(...entree) {
    afficherMessage(...entree);
    fil.lastElementChild?.classList.add("woody-nouveau");      // seul un nouveau message s'anime
    historique = [...historique, entree].slice(-100);
    try {
      sessionStorage.setItem(cleHistorique, JSON.stringify(historique));
    } catch {
      // La conversation reste visible sur la page en cours.
    }
  }

  function afficherMessage(auteur, texte, sources = [], reserves = []) {
    const bloc = document.createElement("article");
    bloc.className = "woody-message" + (auteur === "Vous" ? " user" : "");
    const contenu = document.createElement("p");
    const nom = document.createElement("strong");
    nom.textContent = auteur === "Woody" ? `Woody (${configuration.titre})` : auteur;
    contenu.append(nom, document.createElement("br"), texte);
    const bulle = document.createElement("div");
    bulle.className = "woody-message-bubble";
    bulle.append(contenu);
    const portrait = document.createElement(auteur === "Vous" ? "span" : "img");
    portrait.className = "woody-portrait";
    portrait.setAttribute("aria-hidden", "true");
    if (auteur === "Vous") {
      portrait.textContent = "V";
      bloc.append(bulle, portrait);
    } else {
      portrait.src = "/chatbot/woody-repond.png";
      portrait.alt = "";
      bloc.append(portrait, bulle);
    }
    if (reserves.length) {
      const liste = document.createElement("ul");
      liste.className = "woody-reserves";
      liste.setAttribute("aria-label", "Réserves");
      for (const reserve of reserves) {
        const ligne = document.createElement("li");
        ligne.textContent = `Réserve : ${reserve}`;
        liste.append(ligne);
      }
      bulle.append(liste);
    }
    if (sources.length) {
      const liste = document.createElement("ul");
      liste.setAttribute("aria-label", "Sources");
      for (const source of sources) {
        const ligne = document.createElement("li");
        ligne.textContent = source;
        liste.append(ligne);
      }
      bulle.append(liste);
    }
    fil.append(bloc);
    fil.scrollTop = fil.scrollHeight;
  }

  function retablirSaisie() {
    requeteEnCours = undefined;
    panneau.classList.remove("woody-occupe");
    submit.disabled = false;
    question.readOnly = false;
    details.disabled = false;
    avatar.src = "/chatbot/woody-repond.png";
  }

  async function proposerReferences(references, signal) {
    if (!catalogue) {
      const reponse = await fetch("/api/referentiel", { signal });
      if (!reponse.ok) throw new Error("Le catalogue est indisponible.");
      catalogue = (await reponse.json()).produits;
    }
    if (signal.aborted) return;
    const selection = reference.value;
    reference.replaceChildren(new Option("Choisir une référence", ""));
    for (const produit of catalogue) {
      if (references.includes(produit.reference) || produit.reference === selection) {
        reference.add(new Option(`${produit.reference} · ${produit.designation} · ${produit.dimensions}`, produit.reference));
      }
    }
    reference.value = selection;
  }

  question.addEventListener("input", () => {
    details.hidden = question.value.trim() !== derniereQuestion || reference.options.length < 2;
  });

  form.addEventListener("submit", async (event) => {
    event.preventDefault();
    const texte = question.value.trim() || (!details.hidden ? derniereQuestion : "");
    if (!texte || submit.disabled) return;
    if (texte !== derniereQuestion) {
      for (const champ of details.querySelectorAll("input, select")) champ.value = "";
      details.hidden = true;
    }
    derniereQuestion = texte;
    const annee = element("year").value;
    const porte = element("door").value;
    const demande = {
      texte,
      page: configuration.titre,
      selection: texte === questionPreparee?.texte ? questionPreparee.selection : undefined,
      reference: reference.value || null,
      contexte: {
        usage_local: element("usage").value || null,
        nature_travaux: element("works").value || null,
        date_achevement: element("date").value || null,
        annee_achevement: annee ? Number(annee) : null,
        porte_exterieure: porte ? porte === "oui" : null,
      },
    };
    requeteEnCours = new AbortController();
    const { signal } = requeteEnCours;
    message("Vous", texte);
    submit.disabled = true;
    question.readOnly = true;
    details.disabled = true;
    avatar.src = "/chatbot/woody-reflechit.png";
    panneau.classList.add("woody-occupe");
    const texteNormalise = normaliserQuestion(texte);
    const criteres = configuration.reconnaitre
      ? configuration.reconnaitre(texteNormalise)
      : configuration.question && texteNormalise === normaliserQuestion(configuration.question) ? {} : null;
    status.textContent = criteres || demande.selection
      ? "Woody consulte les données de cette page…"
      : "Woody consulte le graphe de l’atelier…";
    try {
      if (criteres) {
        const lignes = await configuration.reponse(criteres);
        if (signal.aborted) return;
        message("Woody", lignes.join("\n") || "Aucun élément à afficher.", [configuration.titre]);
        question.value = "";
        status.textContent = "";
        return;
      }
      const reponse = await fetch("/api/woody/question", {
        method: "POST",
        signal,
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify(demande),
      });
      if (!reponse.ok) throw new Error("Woody n’a pas pu vérifier cette question. Réessaie.");
      const resultat = await reponse.json();
      if (signal.aborted) return;
      message("Woody", resultat.texte, resultat.sources, resultat.reserves);
      details.hidden = !resultat.references.length;
      if (!details.hidden) await proposerReferences(resultat.references, signal);
      else reference.replaceChildren(new Option("Choisir une référence", ""));
      if (signal.aborted) return;
      questionPreparee = undefined;
      question.value = "";
      status.textContent = "";
    } catch (erreur) {
      if (!signal.aborted) status.textContent = erreur.message;
    } finally {
      if (!signal.aborted) retablirSaisie();
    }
  });
}
