const byId = (id) => document.getElementById(id);
const euros = new Intl.NumberFormat("fr-FR", { style: "currency", currency: "EUR" });
const decimal = new Intl.NumberFormat("fr-FR");
const catalog = { produits: [], regles: [] };
const verifications = new Map();
let revision = 0;
let busy = false;
let estimation = null;
let hintNumber = 0;

function node(tag, label, parent) {
  const element = document.createElement(tag);
  if (label) element.textContent = label;
  parent?.append(element);
  return element;
}

function buttons() {
  byId("demo").disabled = busy;
  byId("demo-tva").disabled = busy;
  byId("extract").disabled = busy;
  byId("add").disabled = busy || byId("lines").children.length >= 30;
  byId("price").disabled = busy || !byId("lines").children.length;
  const confirmees = [...verifications.values()].filter(({ confirmation }) => confirmation.checked).length;
  const toutesVerifiees = verifications.size > 0 && confirmees === verifications.size;
  const ttcComplet = estimation?.total_ttc != null;
  const dejaValide = estimation?.statut === "validé";
  byId("approval").hidden = verifications.size === 0;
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
    for (const item of catalog.produits) {
      if (category.value && item.categorie !== category.value) continue;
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
      line.dimensions && `Cotes relevées ${line.dimensions}`,
    ].filter(Boolean).join(" · ");
  };
  description.addEventListener("input", showSummary);
  showSummary();
  confirmation.addEventListener("change", () => {
    if (estimation?.statut === "validé") clearPrice();
    buttons();
    const toutesVerifiees = [...verifications.values()].every((item) => item.confirmation.checked);
    if (!estimation && toutesVerifiees) run(() => price());
  });
  const resetConfirmation = () => {
    confirmation.checked = false;
    tax.value = "";
    condition.textContent = "";
    showSummary();
    checkFields(row);
    clearPrice();
  };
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
  node("h2", quote.statut === "validé" ? "Pré-devis validé" : "Estimation", result);
  for (const [index, line] of quote.lignes.entries()) {
    const amounts = line.total_ht === null
      ? "Référence ou quantité à confirmer"
      : `${euros.format(line.total_ht)} HT (${euros.format(line.fourniture_ht)} de fourniture + ${euros.format(line.pose_ht)} de pose)`
        + (line.total_ttc === null ? "" : ` · ${euros.format(line.total_ttc)} TTC`);
    node("p", `${line.description} · ${amounts}`, result);
    const decision = rows[index].querySelector(".decision-tva");
    const enAttente = line.taux_tva === null;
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
    if (line.source_tarif) node("small", `Tarif · ${line.source_tarif}`, result);
    for (const rule of line.sources_regles) {
      node("p", `${rule.code} · ${rule.mention} · ${rule.source}`, result);
    }
  }
  if (quote.sous_total_ht_lignes_chiffrees === null) {
    node("p", "Aucune ligne chiffrable. Choisis une référence pour afficher son estimation.", result);
  } else {
    const total = quote.total_ttc === null
      ? `Sous-total des lignes chiffrées · ${euros.format(quote.sous_total_ht_lignes_chiffrees)} HT`
      : `Total · ${euros.format(quote.total_ttc)} TTC`;
    node("p", total, result).className = "total";
  }
}

async function showExample(cas, titre) {
  const example = await request(`/api/pre-devis/exemple?cas=${cas}`);
  byId("note").value = example.note;
  showExtraction(example.extraction);
  byId("status").textContent = titre;
  await price();
}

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
  byId("approve").addEventListener("click", () => run(() => price(true)));
  byId("note").addEventListener("input", clearPrice);
  byId("annee-achevement").addEventListener("input", clearPrice);
  byId("date-achevement").addEventListener("input", clearPrice);
});
