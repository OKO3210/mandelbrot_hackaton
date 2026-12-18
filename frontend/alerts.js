import { $, dashboard, date, escape as esc, icon, loadAlerts, money } from './atelier.js';

const levels = {all:'Toutes', critique:'Critiques', attention:'À surveiller', info:'Informations'};
const labels = {
  ref_produit:'Référence', date_fin:'Date de fin', remise:'Remise (%)', date_devis:'Date',
  num_devis:'N° de devis', jours_restants:'Jours restants', jours_sans_reponse:'Jours sans réponse',
  date_pose:'Date de pose', heures_prevues:'Prévu (h)', heures_reelles:'Réel (h)', ecart_pct:'Écart (%)',
  ecart_moyen:'Écart moyen (%)', nb_poses:'Poses', date_ecriture:'Date', piece:'Pièce',
  libelle:'Libellé', debit:'Débit', credit:'Crédit', echeance:'Échéance', equipe:'Équipe', designation:'Désignation',
  relance:'Déjà relancé', objet:'Ouvrage', autre_devis:'Autre devis', date_autre:'Date de l’autre',
  statut_autre:'Statut de l’autre', nb_depassees:'Poses dépassées', heures_en_plus:'Heures en plus'
};
const colors = {critique:'red', attention:'orange', info:'blue'};
// Statut d'accord renvoyé par produits_accord_expire, affiché avec les couleurs des devis.
const accordStates = {EXPIRE:['Expiré','perdu'], INACTIF:['Inactif','perdu'], BIENTOT:['Bientôt','relancé']};
const devisLink = n => `<a href="/devis/?id=${encodeURIComponent(n)}">${esc(n)}</a>`;
const pill = v => `<span class="pill" data-state="${esc(v)}">${esc(v ? v[0].toUpperCase() + v.slice(1) : 'Non renseigné')}</span>`;
function value(key, v) {
  if (key === 'statut' && accordStates[v]) return `<span class="pill" data-state="${accordStates[v][1]}">${accordStates[v][0]}</span>`;
  if (['statut','statut_autre'].includes(key)) return pill(v);
  if (v == null) return '—';
  if (['num_devis','autre_devis'].includes(key)) return devisLink(v);
  if (key === 'jours_sans_reponse') return v.toLocaleString('fr-FR') + ' j';
  if (key === 'heures_en_plus') return (v > 0 ? '+' : '') + v.toLocaleString('fr-FR') + ' h';
  if (key.startsWith('date_')) return date(v);
  if (['debit','credit','montant'].includes(key)) return money(v,2);
  if (key === 'relance') return v ? 'Oui' : 'Non';
  return esc(v.toLocaleString('fr-FR'));
}
function alertTable(rows) {
  const keys = Object.keys(rows[0]);
  return `<div class="scroll"><table><thead><tr>${keys.map(k =>
    `<th>${esc(labels[k] || k[0].toUpperCase()+k.slice(1).replaceAll('_',' '))}</th>`).join('')}</tr></thead>
    <tbody>${rows.map(row => `<tr>${keys.map(k => `<td>${value(k,row[k])}</td>`).join('')}</tr>`).join('')}</tbody></table></div>`;
}
function showTarget() {
  const target = $(location.hash.slice(1));
  if (target?.matches('#alerts details')) {
    target.open = true;
    target.scrollIntoView({block:'start'});
  }
}
function render(items) {
  $('levels').innerHTML = Object.entries(levels).map(([level,label]) => {
    const count = items.filter(a => a.nombre && (level === 'all' || a.niveau === level)).length;
    return `<button class="secondary" data-level="${level}" aria-pressed="${level === 'all'}">${label} · ${count}</button>`;
  }).join('');
  $('alerts').innerHTML = items.map(a => `<details id="${esc(a.code)}" class="panel ${colors[a.niveau]}" data-level="${esc(a.niveau)}">
    <summary><span class="tile">${icon(a.nombre ? (a.niveau === 'critique' ? 'warning' : 'bell') : 'check',18)}</span>
      <span>${esc(a.titre.replace(/(\d+)\.0 %/g,'$1 %'))}<small>${a.nombre ? esc(a.action) : 'Rien à signaler.'}</small></span>
      <b>${a.nombre}</b>${icon('down',17)}</summary>
      ${a.nombre ? alertTable(a.lignes) : '<p class="empty">Aucune ligne concernée.</p>'}
    </details>`).join('');
  $('levels').querySelectorAll('button').forEach(button => button.onclick = () => {
    $('levels').querySelectorAll('button').forEach(b => b.setAttribute('aria-pressed', b === button));
    for (const card of $('alerts').children) card.hidden = button.dataset.level !== 'all' && card.dataset.level !== button.dataset.level;
  });
  showTarget();
}
$('configure').onclick = () => $('settings').click();
document.addEventListener('alerts', ({detail:{items,error}}) => {
  if (!error) return render(items);
  $('levels').replaceChildren();
  $('alerts').textContent = error.message;
});
window.addEventListener('hashchange', showTarget);
dashboard().then(({date_reference}) => {
  if (date_reference) $('reference').textContent = `Délais comptés au ${date(date_reference)}, dernière date des données de l’atelier.`;
}).catch(() => {});
loadAlerts();
