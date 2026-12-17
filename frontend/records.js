import { $, read, dashboard, date, money, normalize, escape as esc } from './atelier.js';
import { table, details, quoteTable, quoteDetails } from './devis.js';

const hours = n => n == null ? '—' : Number(n).toLocaleString('fr-FR') + ' h';
function poseDetails(p) {
  details('Pose du ' + date(p.date_pose), {
    Client:p.client, Ville:p.ville, Équipe:p.equipe, Ouvrage:p.ouvrage,
    'Temps prévu':hours(p.heures_prevues), 'Temps réel':hours(p.heures_reelles),
    Écart:p.ecart_pct == null ? '—' : p.ecart_pct.toLocaleString('fr-FR')+' %', Note:p.note
  });
}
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
  planning: {
    load:() => read('/api/planning'), category:p => p.equipe || 'Non renseignée',
    render:(container,rows) => table(container, ['Date', 'Équipe', 'Client', 'Ouvrage', 'Prévu', 'Réel'], rows, p => [
      date(p.date_pose), esc(p.equipe), esc(p.client), esc(p.ouvrage), hours(p.heures_prevues), hours(p.heures_reelles)
    ], poseDetails)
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
function setup(rows) {
  const values = [...new Set(rows.map(view.category))].sort();
  for (const value of values) $('category').add(new Option(value,value));
  if (page === 'devis') {
    $('dates').hidden = false;
    const years = [...new Set(rows.map(r => r.date_devis?.slice(0,4)).filter(Boolean))].sort().reverse();
    for (const year of years) {
      ['Année','1er semestre','2e semestre'].forEach((label,i) => $('dates').add(new Option(label+' '+year,year+'-'+i)));
    }
    $('dates').value = params.get('periode') || '';
  }
  function update() {
    const q = normalize($('filter').value.trim());
    const [year,half] = $('dates').value.split('-');
    const filtered = rows.filter(row => {
      if ($('category').value && view.category(row) !== $('category').value) return false;
      if (year && !row.date_devis?.startsWith(year)) return false;
      if (Number(half) && Math.ceil(Number(row.date_devis.slice(5,7))/6) !== Number(half)) return false;
      return !q || normalize(Object.values(row).join(' ')).includes(q);
    });
    $('count').textContent = filtered.length + ' résultat' + (filtered.length === 1 ? '' : 's');
    view.render($('results'),filtered);
  }
  $('filter').oninput = $('category').onchange = $('dates').onchange = update;
  update();
  const target = params.get('id');
  const match = target && view.id && rows.find(row => row[view.id] === target);
  if (match) view.open(match);
}
view.load().then(setup).catch(error => {
  $('results').classList.add('empty');
  $('results').textContent = error.message;
});
