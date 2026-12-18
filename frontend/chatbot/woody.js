(() => {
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

  const bouton = element("open");
  const panneau = element("panel");

  function afficherConversation(ouverte) {
    panneau.hidden = !ouverte;
    bouton.setAttribute("aria-expanded", String(ouverte));
    if (ouverte && !element("messages").firstChild) {
      message("Woody", "Bonjour ! Je peux chercher une référence, un tarif, des dimensions, des caractéristiques ou une règle de TVA. Quel produit ou quelle règle veux-tu vérifier ?");
    }
    (ouverte ? question : bouton).focus();
  }

  bouton.addEventListener("click", () => afficherConversation(panneau.hidden));
  const expand = element("expand");
  expand.addEventListener("click", () => {
    const expanded = panneau.classList.toggle("expanded");
    expand.setAttribute("aria-pressed", String(expanded));
    expand.setAttribute("aria-label", expanded ? "Réduire la taille de Woody" : "Agrandir Woody");
    expand.title = expanded ? "Réduire la taille de Woody" : "Agrandir Woody";
    expand.textContent = expanded ? "⤡" : "⤢";
  });
  element("close").addEventListener("click", () => afficherConversation(false));
  panneau.addEventListener("keydown", (event) => {
    if (event.key === "Escape") afficherConversation(false);
  });

  function message(auteur, texte, sources = [], reserves = []) {
    const bloc = document.createElement("article");
    bloc.className = "woody-message" + (auteur === "Vous" ? " user" : "");
    const contenu = document.createElement("p");
    const nom = document.createElement("strong");
    nom.textContent = auteur;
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
    const fil = element("messages");
    fil.append(bloc);
    fil.scrollTop = fil.scrollHeight;
  }

  async function proposerReferences(references) {
    if (!catalogue) {
      const reponse = await fetch("/api/referentiel");
      if (!reponse.ok) throw new Error("Le catalogue est indisponible.");
      catalogue = (await reponse.json()).produits;
    }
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
      reference: reference.value || null,
      contexte: {
        usage_local: element("usage").value || null,
        nature_travaux: element("works").value || null,
        date_achevement: element("date").value || null,
        annee_achevement: annee ? Number(annee) : null,
        porte_exterieure: porte ? porte === "oui" : null,
      },
    };
    message("Vous", texte);
    submit.disabled = true;
    question.readOnly = true;
    details.disabled = true;
    avatar.src = "/chatbot/woody-reflechit.png";
    status.textContent = "Woody consulte le référentiel…";
    try {
      const reponse = await fetch("/api/woody/question", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify(demande),
      });
      if (!reponse.ok) throw new Error("Woody n’a pas pu vérifier cette question. Réessaie.");
      const resultat = await reponse.json();
      message("Woody", resultat.texte, resultat.sources, resultat.reserves);
      details.hidden = !resultat.references.length;
      if (!details.hidden) await proposerReferences(resultat.references);
      else reference.replaceChildren(new Option("Choisir une référence", ""));
      question.value = "";
      status.textContent = "";
    } catch (erreur) {
      status.textContent = erreur.message;
    } finally {
      submit.disabled = false;
      question.readOnly = false;
      details.disabled = false;
      avatar.src = "/chatbot/woody-repond.png";
    }
  });
})();
