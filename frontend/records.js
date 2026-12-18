import { $, read, dashboard, money, normalize, escape as esc } from './atelier.js';
import { installerFiltres } from './devis-filtres.js';
import { table, details, quoteTable, quoteDetails } from './devis.js';

const hours = n => n == null ? '—' : Number(n).toLocaleString('fr-FR') + ' h';
function productDetails(p) {
  details(p.reference, {
    Produit:p.designation, Catégorie:p.categorie, Fournisseur:p.fournisseur,
    Dimensions:p.dimensions, 'Prix de vente HT':money(p.prix_vente_ht,2),
    'Temps de pose':hours(p.heures_pose), 'Taux horaire HT':money(p.taux_pose_ht,2),
    'Règle de TVA':p.code_regle_tva, Source:p.source
  });
}
const views = {
  devis: {
    load:async () => (await dashboard()).devis, category:d => d.statut || 'Non renseigné',
    id:'num_devis', open:quoteDetails, render:quoteTable,
  },
  catalogue: {
    load:async () => (await read('/api/referentiel')).produits,
    category:p => p.fournisseur, id:'reference', open:productDetails,
    render:(container,rows) => table(container, ['Référence', 'Désignation', 'Fournisseur', 'Pose', 'Vente HT'], rows, p => [
      esc(p.reference), `<span class="truncate" title="${esc(p.designation)}">${esc(p.designation)}</span>`,
      esc(p.fournisseur), hours(p.heures_pose), money(p.prix_vente_ht,2)
    ], productDetails)
  }
};
const page = document.querySelector('[data-view]').dataset.view;
const view = views[page];
const params = new URLSearchParams(location.search);

function ouvrirDepuisLien(rows) {
  const target = params.get('id');
  const match = target && view.id && rows.find(row => row[view.id] === target);
  if (match) view.open(match);
}

// Catalogue : une recherche et un filtre par fournisseur suffisent.
function setup(rows) {
  const values = [...new Set(rows.map(view.category))].sort();
  for (const value of values) $('category').add(new Option(value,value));
  function update() {
    const q = normalize($('filter').value.trim());
    const filtered = rows.filter(row =>
      (!$('category').value || view.category(row) === $('category').value)
      && (!q || normalize(Object.values(row).join(' ')).includes(q)));
    $('count').textContent = filtered.length + ' résultat' + (filtered.length === 1 ? '' : 's');
    view.render($('results'),filtered);
  }
  $('filter').oninput = $('category').onchange = update;
  update();
  ouvrirDepuisLien(rows);
}

view.load().then(rows => {
  if (page === 'devis') {
    installerFiltres(rows, filtered => {
      $('count').textContent = filtered.length + ' devis';
      view.render($('results'), filtered);
    });
    ouvrirDepuisLien(rows);
  } else setup(rows);
}).catch(error => {
  $('results').classList.add('empty');
  $('results').textContent = error.message;
});
