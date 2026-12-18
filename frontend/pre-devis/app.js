const byId = (id) => document.getElementById(id);
const euros = new Intl.NumberFormat("fr-FR", { style: "currency", currency: "EUR" });
const decimal = new Intl.NumberFormat("fr-FR");
const catalog = { produits: [], regles: [] };
const verifications = new Map();
let revision = 0;
let busy = false;
let estimation = null;
let clientCourant = "";
let autoPriceTimer = null;

// Attend la fin de la saisie et garde le calcul manuel disponible.
function schedulePrice() {
  clearTimeout(autoPriceTimer);
  if (!byId("lines").children.length) return;
  byId("approval-status").textContent = "Mise à jour de l’estimation…";
  autoPriceTimer = setTimeout(function updatePrice() {
    if (busy) {
      autoPriceTimer = setTimeout(updatePrice, 200);
      return;
    }
    const rows = [...byId("lines").children];
    if (!rows.length || rows.some((row) =>
      !row.querySelector('[name="description"]').value.trim() ||
      !/^[0-9]+$/.test(row.querySelector('[name="quantite"]').value) ||
      Number(row.querySelector('[name="quantite"]').value) < 1 ||
      Number(row.querySelector('[name="quantite"]').value) > 999
    )) {
      buttons();
      return;
    }
    run(() => price());
  }, 450);
}
let hintNumber = 0;
const SpeechRecognition = window.SpeechRecognition || window.webkitSpeechRecognition;
let dictation = null;
let dictationStopping = false;

function node(tag, label, parent) {
  const element = document.createElement(tag);
  if (label) element.textContent = label;
  parent?.append(element);
  return element;
}

// Repère d'étapes 1 → 4 : déduit de l'état de la page, rien n'est enregistré.
function updateSteps() {
  const hasLines = byId("lines").children.length > 0;
  const hasNote = byId("note").value.trim() !== "" || hasLines;
  const hasEstimate = estimation !== null && !byId("result").hidden;
  // L'estimation est « faite » quand toutes les lignes sont chiffrées avec leur TVA (total TTC connu).
  const current = estimation?.statut === "validé" ? 5
    : hasEstimate && estimation.total_ttc != null ? 4 : hasEstimate ? 3 : hasNote ? 2 : 1;
  for (const [index, step] of [...byId("etapes").children].entries()) {
    const state = index + 1 < current ? "fait" : index + 1 === current ? "en-cours" : "a-venir";
    step.dataset.etat = state;
    if (state === "en-cours") step.setAttribute("aria-current", "step");
    else step.removeAttribute("aria-current");
  }
}

function buttons() {
  updateSteps();
  const takingNotes = dictation !== null;
  byId("demo").disabled = busy || takingNotes;
  byId("demo-tva").disabled = busy || takingNotes;
  byId("extract").disabled = busy || takingNotes;
  byId("dictate").disabled = !SpeechRecognition || dictationStopping || (busy && !takingNotes);
  byId("dictate").setAttribute("aria-pressed", String(takingNotes));
  byId("dictate-label").textContent = takingNotes ? "Arrêter la dictée" : "Dicter";
  byId("add").disabled = busy || byId("lines").children.length >= 30;
  byId("price").disabled = busy || !byId("lines").children.length;
  const confirmees = [...verifications.values()].filter(({ confirmation }) => confirmation.checked).length;
  const toutesVerifiees = verifications.size > 0 && confirmees === verifications.size;
  const ttcComplet = estimation?.total_ttc != null;
  const dejaValide = estimation?.statut === "validé";
  byId("approval").hidden = verifications.size === 0;
  byId("approval").classList.toggle("est-valide", dejaValide);
  byId("approve").disabled = busy || !toutesVerifiees || !ttcComplet || dejaValide;
  for (const { confirmation, product } of verifications.values()) {
    confirmation.disabled = busy || !product.value;
  }

  const statut = byId("approval-status");
  if (dejaValide) {
    statut.textContent = `Pré-devis validé · ${euros.format(estimation.total_ttc)} TTC.`;
  } else if (!estimation) {
    statut.textContent = "Calcule l’estimation pour vérifier les montants.";
  } else if (!ttcComplet) {
    statut.textContent = "Pour valider le pré-devis, complète les informations signalées en rouge dans les ouvrages.";
  } else if (!toutesVerifiees) {
    statut.textContent = `Contrôles effectués · ${confirmees} sur ${verifications.size}. Confirme les références et dimensions.`;
  } else {
    statut.textContent = `Total à valider · ${euros.format(estimation.total_ttc)} TTC.`;
  }
}

async function request(path, data) {
  const options = data === undefined ? undefined : {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(data),
  };
  const response = await fetch(path, options);
  const result = await response.json();
  if (!response.ok) {
    throw new Error(typeof result.detail === "string" ? result.detail : "Vérifie les champs renseignés.");
  }
  return result;
}

async function run(action) {
  busy = true;
  byId("status").textContent = "";
  buttons();
  try {
    await action();
  } catch (error) {
    byId("status").textContent = error.message || "Une erreur est survenue.";
  } finally {
    busy = false;
    buttons();
  }
}

function clearPrice() {
  revision += 1;
  estimation = null;
  byId("result").hidden = true;
  for (const output of byId("lines").querySelectorAll(".decision-tva")) output.hidden = true;
  buttons();
}

function field(parent, label, tag, name) {
  const control = node(tag, "", node("label", label, parent));
  control.name = name;
  return control;
}

function showRequired(control, message) {
  const label = control.parentElement;
  const hint = label.querySelector(".required-hint") || node("small", "", label);
  hint.className = "required-hint";
  if (!hint.id) {
    hint.id = `required-hint-${++hintNumber}`;
    control.setAttribute("aria-describedby", hint.id);
  }
  hint.hidden = !message;
  hint.textContent = message;
  if (message) control.setAttribute("aria-invalid", "true");
  else control.removeAttribute("aria-invalid");
}

function checkFields(row) {
  const description = row.querySelector('[name="description"]');
  const quantity = row.querySelector('[name="quantite"]');
  const reference = row.querySelector('[name="reference"]');
  const validQuantity = /^[0-9]+$/.test(quantity.value) && Number(quantity.value) >= 1 && Number(quantity.value) <= 999;
  showRequired(description, description.value.trim() ? "" : "Indique le nom de l’ouvrage.");
  showRequired(quantity, validQuantity ? "" : "Indique une quantité entière de 1 à 999.");
  showRequired(reference, reference.value ? "" : "Choisis une référence après avoir vérifié les dimensions.");
  return Boolean(description.value.trim() && (validQuantity || quantity.value === ""));
}

function option(select, value, label) {
  const item = node("option", label, select);
  item.value = value;
}

function choice(parent, label, name, selection, choices) {
  const control = field(parent, label, "select", name);
  option(control, "", "À confirmer");
  for (const [value, text] of choices) option(control, value, text);
  control.value = selection ?? "";
  return control;
}

function readDimensionsCm(text) {
  const match = (text ?? "").trim().match(
    /^(\d+(?:[.,]\d+)?)\s*(mm|cm|m)?\s*(?:[x×]|par)\s*(\d+(?:[.,]\d+)?)\s*(mm|cm|m)?$/i,
  );
  if (!match) return [];
  const [, width, widthUnit, height, heightUnit] = match;
  const toCm = (value, unit) => Number(value.replace(",", ".")) * ({ mm: 0.1, cm: 1, m: 100 }[unit.toLowerCase()]);
  return [toCm(width, widthUnit || heightUnit || "cm"), toCm(height, heightUnit || widthUnit || "cm")];
}

function addLine(line = {}) {
  const row = node("fieldset", "", byId("lines"));
  row.dataset.dimensionsDemandees = line.dimensions ?? "";
  node("legend", line.description || "Nouvel ouvrage", row);
  if (line.description) {
    const dimensions = line.dimensions || "Dimensions à confirmer";
    const suggestion = line.reference_suggeree ? "Référence proposée" : "Référence à rechercher";
    node("p", `${dimensions} · ${suggestion}`, row);
  }
  const grid = node("div", "", row);
  grid.className = "grid";
  const description = field(grid, "Ouvrage", "input", "description");
  description.maxLength = 250;
  description.value = line.description ?? "";
  const quantity = field(grid, "Quantité", "input", "quantite");
  quantity.type = "number";
  quantity.min = "1";
  quantity.max = "999";
  quantity.value = line.quantite ?? "";
  const [initialWidth, initialHeight] = readDimensionsCm(line.dimensions);
  const width = field(grid, "Largeur relevée (cm)", "input", "largeur_cm");
  const height = field(grid, "Hauteur relevée (cm)", "input", "hauteur_cm");
  for (const [control, initial] of [[width, initialWidth], [height, initialHeight]]) {
    control.type = "number";
    control.step = "any";
    control.min = "0";
    control.value = initial ?? "";
  }
  const dimensionStatus = node("p", "", row);
  dimensionStatus.setAttribute("role", "status");
  const category = field(grid, "Catégorie", "select", "categorie");
  option(category, "", "Toutes les catégories");
  const categories = [...new Set(catalog.produits.map((item) => item.categorie))];
  for (const name of categories.sort((a, b) => a.localeCompare(b, "fr"))) option(category, name, name);

  const product = field(grid, "Produit et dimensions standard", "select", "reference");
  const suggested = catalog.produits.find((item) => item.reference === line.reference_suggeree);
  category.value = suggested?.categorie ?? line.categorie ?? "";
  const showProducts = (reference = "") => {
    product.replaceChildren();
    option(product, "", "Choisir une référence");
    const products = catalog.produits.filter((item) => !category.value || item.categorie === category.value);
    const matches = (item) => {
      const [w, h] = readDimensionsCm(item.dimensions);
      return w === Number(width.value) && h === Number(height.value);
    };
    const exact = Number(width.value) > 0 && Number(height.value) > 0 ? products.filter(matches) : [];
    dimensionStatus.textContent = exact.length
      ? "Les références aux dimensions relevées sont affichées en premier."
      : Number(width.value) > 0 && Number(height.value) > 0
        ? "Aucune référence aux dimensions exactes dans cette sélection."
        : "";
    for (const item of [...exact, ...products.filter((item) => !exact.includes(item))]) {
      option(product, item.reference, `${item.reference} · ${item.designation} · ${item.dimensions}`);
    }
    product.value = reference;
  };
  showProducts(suggested?.reference);

  const taxBox = node("div", "", grid);
  const tax = field(taxBox, "Règle de TVA", "select", "regle_tva");
  option(tax, "", "Proposer automatiquement");
  for (const rule of catalog.regles.filter((item) => Number(item.majoration) === 0)) {
    option(tax, rule.code, `${rule.code} · ${rule.taux_tva} %`);
  }
  const taxOutput = node("div", "", taxBox);
  taxOutput.className = "decision-tva";
  taxOutput.hidden = true;
  const clearTaxRequirement = () => showRequired(tax, "");
  const condition = node("p", "", row);
  tax.addEventListener("change", () => {
    condition.textContent = catalog.regles.find((rule) => rule.code === tax.value)?.condition ?? "";
  });
  const confirmationLabel = node("label", "", byId("confirmations"));
  confirmationLabel.className = "verification-card";
  const confirmation = node("input", "", confirmationLabel);
  confirmation.type = "checkbox";
  confirmation.name = "reference_confirmee";
  const confirmationText = node("span", "", confirmationLabel);
  node("strong", "Référence et dimensions vérifiées", confirmationText);
  const recap = node("small", "", confirmationText);
  verifications.set(row, { confirmation, product });
  const showSummary = () => {
    const selected = catalog.produits.find((item) => item.reference === product.value);
    recap.textContent = [
      description.value.trim() || "Nouvel ouvrage",
      selected ? `${selected.reference} · ${selected.dimensions}` : "Référence à choisir",
      row.dataset.dimensionsDemandees && `Cotes relevées ${row.dataset.dimensionsDemandees}`,
    ].filter(Boolean).join(" · ");
  };
  description.addEventListener("input", showSummary);
  showSummary();
  confirmation.addEventListener("change", () => {
    clearPrice();
    schedulePrice();
  });
  const resetConfirmation = () => {
    confirmation.checked = false;
    tax.value = "";
    condition.textContent = "";
    showSummary();
    checkFields(row);
    clearPrice();
  };
  for (const control of [width, height]) {
    control.addEventListener("input", () => {
      row.dataset.dimensionsDemandees = Number(width.value) > 0 && Number(height.value) > 0
        ? `${width.value} × ${height.value} cm`
        : "";
      showProducts();
      resetConfirmation();
    });
  }
  product.addEventListener("change", resetConfirmation);
  category.addEventListener("change", () => {
    showProducts();
    resetConfirmation();
  });
  const taxDetails = node("details", "", row);
  node("summary", "Critères de TVA de cet ouvrage", taxDetails);
  const taxFields = node("div", "", taxDetails);
  taxFields.className = "grid";
  choice(taxFields, "Usage du local", "usage_local", line.usage_local, [
    ["logement", "Logement"], ["professionnel", "Local professionnel"],
  ]);
  choice(taxFields, "Nature des travaux", "nature_travaux", line.nature_travaux, [
    ["remplacement", "Remplacement"], ["renovation", "Autre rénovation"], ["autre", "Autres travaux"],
  ]);
  const exterior = choice(taxFields, "Porte donnant sur l’extérieur ?", "porte_exterieure",
    line.porte_exterieure == null ? "" : String(line.porte_exterieure), [
      ["true", "Oui"], ["false", "Non"],
    ]);
  const showDoorCriterion = () => {
    const selected = catalog.produits.find((item) => item.reference === product.value);
    const isDoor = selected?.code_regle_tva === "RGE-PORTE-03";
    exterior.parentElement.hidden = !isDoor;
    exterior.disabled = !isDoor;
  };
  product.addEventListener("change", showDoorCriterion);
  category.addEventListener("change", showDoorCriterion);
  showDoorCriterion();

  const more = node("details", "", row);
  node("summary", "Majorations du temps de pose", more);
  for (const rule of catalog.regles.filter((item) => Number(item.majoration) > 0)) {
    const label = node("label", "", more);
    label.className = "check";
    const checkbox = node("input", "", label);
    checkbox.type = "checkbox";
    checkbox.name = "majorations";
    checkbox.value = rule.code;
    label.append(` +${rule.majoration} % · ${rule.condition}`);
  }
  const remove = node("button", "Retirer cette ligne", row);
  remove.className = "secondary";
  remove.addEventListener("click", () => {
    row.remove();
    confirmationLabel.remove();
    verifications.delete(row);
    clearPrice();
  });
  row.addEventListener("input", () => {
    checkFields(row);
    clearTaxRequirement();
    clearPrice();
    schedulePrice();
  });
  checkFields(row);
  clearPrice();
}

function showExtraction(extraction) {
  byId("lines").replaceChildren();
  byId("confirmations").replaceChildren();
  verifications.clear();
  byId("context").replaceChildren();
  byId("annee-achevement").value = extraction.annee_achevement ?? "";
  byId("date-achevement").value = extraction.date_achevement ?? "";
  clientCourant = extraction.client || "";
  if (extraction.client) node("p", `Client · ${extraction.client}`, byId("context"));
  if (extraction.contraintes.length) {
    const list = node("ul", "", byId("context"));
    for (const constraint of extraction.contraintes) node("li", constraint, list);
  }
  clearPrice();
  for (const line of extraction.lignes) addLine(line);
}

async function price(approve = false) {
  const currentRevision = revision;
  const year = byId("annee-achevement").value;
  const completionDate = byId("date-achevement").value;
  const rows = [...byId("lines").children];
  const validFields = rows.map(checkFields);
  if (validFields.includes(false)) throw new Error("Complète les champs signalés en rouge avant de calculer.");
  const lines = rows.map((row) => {
    const value = (name) => row.querySelector(`[name="${name}"]`).value.trim();
    const exteriorControl = row.querySelector('[name="porte_exterieure"]');
    const exterior = exteriorControl.disabled ? "" : exteriorControl.value;
    return {
      description: value("description"),
      quantite: value("quantite") ? Number(value("quantite")) : null,
      reference: value("reference") || null,
      categorie: value("categorie") || null,
      dimensions_demandees: row.dataset.dimensionsDemandees || null,
      reference_confirmee: verifications.get(row).confirmation.checked,
      regle_tva: value("regle_tva") || null,
      contexte_tva: {
        usage_local: value("usage_local") || null,
        nature_travaux: value("nature_travaux") || null,
        annee_achevement: year ? Number(year) : null,
        date_achevement: completionDate || null,
        porte_exterieure: exterior ? exterior === "true" : null,
      },
      majorations: [...row.querySelectorAll('[name="majorations"]:checked')].map((item) => item.value),
    };
  });
  const quote = await request("/api/pre-devis/calcul", { lignes: lines, valider: approve });
  if (currentRevision !== revision) return;
  estimation = quote;
  const result = byId("result");
  result.replaceChildren();
  result.hidden = false;
  node("h2", quote.statut === "validé" ? "3 · Pré-devis validé" : "3 · Estimation", result);
  node("p", "Seules les lignes complètes sont chiffrées. La TVA s’applique quand elle est confirmée.", result);
  const table = node("table", "", node("div", "", result));
  table.parentElement.className = "scroll";
  const head = node("tr", "", node("thead", "", table));
  for (const title of ["Ouvrage", "Fourniture HT", "Pose HT", "Total HT", "TVA"]) node("th", title, head);
  const body = node("tbody", "", table);
  const sources = new Map();
  for (const [index, line] of quote.lignes.entries()) {
    const row = node("tr", "", body);
    node("td", line.description, row);
    const priced = line.total_ht !== null;
    node("td", priced ? euros.format(line.fourniture_ht) : "—", row);
    node("td", priced ? euros.format(line.pose_ht) : "—", row);
    const total = node("td", priced ? euros.format(line.total_ht) : "À compléter", row);
    if (!priced) total.className = "a-completer";
    const decision = rows[index].querySelector(".decision-tva");
    const enAttente = line.taux_tva === null;
    const taxCell = node("td", enAttente ? "À confirmer" : `${decimal.format(line.taux_tva)} %`, row);
    if (enAttente) taxCell.className = "a-completer";
    const taxField = rows[index].querySelector('[name="regle_tva"]');
    showRequired(taxField, enAttente && line.reference ? "Ouvre « Voir ce qui manque » pour compléter la TVA." : "");
    const label = enAttente
      ? "TVA à confirmer"
      : `${decimal.format(line.taux_tva)} % de TVA ${line.mode_tva === "automatique" ? "proposée" : "choisie"}`;
    decision.replaceChildren();
    decision.dataset.situation = enAttente ? "manquante" : "proposee";
    node("strong", label, decision);
    let contenu = decision;
    if (enAttente) {
      contenu = node("details", "", decision);
      contenu.className = "details-tva";
      node("summary", "Voir ce qui manque", contenu);
    }

    const motif = line.code_regle_tva ? `${line.code_regle_tva} · ${line.motif_tva}` : line.motif_tva;
    node("span", motif, contenu);
    if (line.action_tva) {
      const action = node("p", `À faire · ${line.action_tva}`, contenu);
      action.className = "action-tva";
    }
    decision.hidden = false;
    if (line.source_tarif) sources.set(`Tarif · ${line.source_tarif}`, true);
    for (const rule of line.sources_regles) sources.set(`${rule.code} · ${rule.mention} · ${rule.source}`, true);
  }
  const foot = node("tr", "", node("tfoot", "", table));
  if (quote.sous_total_ht_lignes_chiffrees === null) {
    node("td", "Aucune ligne chiffrable. Choisis une référence pour afficher son estimation.", foot).colSpan = 5;
  } else {
    node("td", quote.total_ttc === null ? "Sous-total des lignes chiffrées" : "Total", foot);
    node("td", "", foot).colSpan = 2;
    node("td", `${euros.format(quote.sous_total_ht_lignes_chiffrees)} HT`, foot);
    node("td", quote.total_ttc === null ? "TTC après la TVA" : `${euros.format(quote.total_ttc)} TTC`, foot);
  }
  if (sources.size) {
    const list = node("div", "", result);
    list.className = "sources";
    node("strong", "Sources et mentions à reporter sur le devis", list);
    for (const text of sources.keys()) node("p", text, list);
  }
  updateSteps();
}

// Retour visuel de la validation : coche animée et récapitulatif. Rien n'est enregistré en base.
function celebrerValidation(quote) {
  const lignes = quote.lignes.length;
  const ht = quote.sous_total_ht_lignes_chiffrees;
  byId("valide-client").textContent = clientCourant ? `Client · ${clientCourant}` : "";
  byId("valide-ouvrages").textContent = `${lignes} ouvrage${lignes > 1 ? "s" : ""}`;
  byId("valide-ht").textContent = euros.format(ht);
  byId("valide-tva").textContent = euros.format(quote.total_ttc - ht);
  byId("valide-ttc").textContent = euros.format(quote.total_ttc);
  const maintenant = new Date();
  byId("valide-quand").textContent = `Validé le ${maintenant.toLocaleDateString("fr-FR", { day: "numeric", month: "long", year: "numeric" })}`
    + ` à ${maintenant.toLocaleTimeString("fr-FR", { hour: "2-digit", minute: "2-digit" })}`;
  byId("valide").showModal();
}

async function showExample(cas, titre) {
  const example = await request(`/api/pre-devis/exemple?cas=${cas}`);
  byId("note").value = example.note;
  showExtraction(example.extraction);
  byId("status").textContent = titre;
  await price();
}

async function recordDictation() {
  const stream = await navigator.mediaDevices.getUserMedia({ audio: true });
  const release = () => stream.getTracks().forEach((track) => track.stop());
  try {
    const recorder = new MediaRecorder(stream);
    const chunks = [];
    const audio = new Promise((resolve) => {
      recorder.ondataavailable = (event) => {
        if (event.data.size) chunks.push(event.data);
      };
      recorder.onstop = () => {
        release();
        resolve(new Blob(chunks, { type: recorder.mimeType || chunks[0]?.type || "audio/webm" }));
      };
      recorder.onerror = () => {
        release();
        resolve(null);
      };
    });
    recorder.start();
    return {
      async stop() {
        if (recorder.state !== "inactive") recorder.stop();
        return audio;
      },
      release,
    };
  } catch (error) {
    release();
    throw error;
  }
}

async function refineDictation(recording) {
  const audio = await recording.stop();
  if (!audio?.size) return "";
  const response = await fetch("/api/pre-devis/transcription", {
    method: "POST",
    body: audio,
    signal: AbortSignal.timeout(90_000),
  });
  if (!response.ok) throw new Error("Transcription indisponible");
  return (await response.json()).texte.trim();
}

function setupDictation() {
  const status = byId("dictation-status");
  const note = byId("note");
  if (!SpeechRecognition) {
    status.textContent = "La dictée est indisponible dans ce navigateur. Tu peux écrire ou coller tes notes.";
    return;
  }

  const errors = {
    "not-allowed": "Autorise l’accès au micro dans le navigateur, puis réessaie.",
    "service-not-allowed": "Le navigateur bloque la dictée. Tu peux écrire ou coller tes notes.",
    "audio-capture": "Micro indisponible. Vérifie le micro sélectionné.",
    "no-speech": "Aucune parole détectée. Tu peux relancer la dictée.",
    "network": "Le service de dictée est inaccessible. Vérifie ta connexion.",
  };

  byId("dictate").addEventListener("click", async () => {
    if (dictation) {
      dictationStopping = true;
      buttons();
      status.textContent = "Fin de la dictée…";
      dictation.stop();
      return;
    }

    if (note.value.length >= note.maxLength) {
      status.textContent = "La note a atteint 4 000 caractères.";
      return;
    }

    const recognition = new SpeechRecognition();
    recognition.lang = "fr-FR";
    recognition.continuous = true;
    recognition.interimResults = true;
    const initialNote = note.value;
    const finalSegments = new Map();
    note.readOnly = true;
    let outcome = "";
    let recording;
    let recordingTimer;
    let pageClosing = false;
    const stopOnPageHide = () => {
      pageClosing = true;
      recording?.release();
      recognition.abort();
    };
    window.addEventListener("pagehide", stopOnPageHide, { once: true });
    recognition.onstart = () => {
      if (!dictationStopping) status.textContent = "Le micro est à l’écoute.";
    };
    recognition.onresult = (event) => {
      const interim = [];
      for (let i = 0; i < event.results.length; i++) {
        const result = event.results[i];
        const transcript = result[0].transcript.trim();
        if (!transcript) continue;
        if (result.isFinal) finalSegments.set(i, transcript);
        else interim.push(transcript);
      }
      const separator = initialNote && !/\s$/.test(initialNote) ? " " : "";
      const finalized = [...finalSegments.entries()].sort((a, b) => a[0] - b[0]).map(([, text]) => text);
      const confirmedText = initialNote + (finalized.length ? separator + finalized.join(" ") : "");
      const preview = interim.length ? (confirmedText && !/\s$/.test(confirmedText) ? " " : "") + interim.join(" ") : "";
      if (confirmedText.length > note.maxLength) {
        outcome = "La dictée dépasse la limite de 4 000 caractères.";
        dictationStopping = true;
        buttons();
        recognition.stop();
      } else {
        note.value = (confirmedText + preview).slice(0, note.maxLength);
        note.dispatchEvent(new Event("input", { bubbles: true }));
      }
    };
    recognition.onerror = (event) => {
      outcome = errors[event.error] || "La dictée a été interrompue. Tu peux réessayer.";
      status.textContent = outcome;
    };
    recognition.onend = async () => {
      clearTimeout(recordingTimer);
      window.removeEventListener("pagehide", stopOnPageHide);
      const separator = initialNote && !/\s$/.test(initialNote) ? " " : "";
      const finalized = [...finalSegments.entries()].sort((a, b) => a[0] - b[0]).map(([, text]) => text);
      let transcript = finalized.join(" ");
      if (recording && !pageClosing) {
        dictationStopping = true;
        buttons();
        status.textContent = "Whisper affine la transcription…";
        try {
          const refined = await refineDictation(recording);
          if (refined) {
            transcript = refined;
            outcome = "";
          } else {
            outcome = "Whisper n’a pas reconnu de parole. Relis le texte affiché.";
          }
        } catch {
          outcome = "Whisper est indisponible. Relis la transcription du navigateur.";
        }
      }
      const result = initialNote + (transcript ? separator + transcript : "");
      if (result.length > note.maxLength) outcome = "La transcription a été limitée à 4 000 caractères.";
      note.value = result.slice(0, note.maxLength);
      note.readOnly = false;
      dictation = null;
      dictationStopping = false;
      note.dispatchEvent(new Event("input", { bubbles: true }));
      status.textContent = outcome || (transcript
        ? "Dictée terminée. Relis tes notes avant de lancer l’extraction."
        : "Aucune parole transcrite. Tu peux relancer la dictée.");
      buttons();
    };

    dictation = recognition;
    dictationStopping = true;
    buttons();
    status.textContent = "Activation du micro…";
    if (navigator.mediaDevices?.getUserMedia && window.MediaRecorder) {
      try {
        recording = await recordDictation();
      } catch {
        // La dictée du navigateur peut fonctionner indépendamment de l’enregistrement.
      }
    }
    if (pageClosing) {
      recording?.release();
      return;
    }
    dictationStopping = false;
    buttons();
    try {
      recognition.start();
      if (recording) {
        recordingTimer = setTimeout(() => {
          if (!dictationStopping) byId("dictate").click();
        }, 90_000);
      }
    } catch {
      recording?.stop();
      window.removeEventListener("pagehide", stopOnPageHide);
      note.readOnly = false;
      dictation = null;
      buttons();
      status.textContent = "Impossible d’activer la dictée. Tu peux réessayer.";
    }
  });
}

setupDictation();
run(async () => {
  Object.assign(catalog, await request("/api/referentiel"));
  byId("demo").addEventListener("click", () => run(() => showExample("gaudin", "Exemple Gaudin · extraction préparée.")));
  byId("demo-tva").addEventListener("click", () => run(() => showExample("tva", "Exemple fictif · extraction préparée, rapprochement catalogue calculé.")));
  byId("extract").addEventListener("click", () => run(async () => {
    const note = byId("note").value.trim();
    const extraction = await request("/api/pre-devis/extraction", { texte: note });
    if (note === byId("note").value.trim()) {
      showExtraction(extraction);
      if (extraction.lignes.length) await price();
    }
  }));
  byId("add").addEventListener("click", () => addLine());
  byId("price").addEventListener("click", () => run(() => price()));
  byId("approve").addEventListener("click", () => run(async () => {
    await price(true);
    if (estimation?.statut === "validé") celebrerValidation(estimation);
  }));
  byId("valide-voir").addEventListener("click", () => {
    byId("valide").close();
    byId("result").scrollIntoView({ behavior: "smooth", block: "start" });
  });
  byId("note").addEventListener("input", clearPrice);
  for (const id of ["annee-achevement", "date-achevement"]) {
    byId(id).addEventListener("input", () => {
      clearPrice();
      schedulePrice();
    });
  }
});
