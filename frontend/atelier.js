import { icon } from './icons.js';
import { installerWoody } from './chatbot/woody.js';
export { icon };
export const $ = id => document.getElementById(id);
export const escape = value => String(value ?? '—').replace(/[&<>"']/g, c =>
  ({'&':'&amp;', '<':'&lt;', '>':'&gt;', '"':'&quot;', "'":'&#39;'})[c]);
export const money = (value, digits = 0) => value == null ? '—' :
  Number(value).toLocaleString('fr-FR', {style:'currency', currency:'EUR', minimumFractionDigits:digits, maximumFractionDigits:digits});
export const date = value => value ? new Date(value.slice(0,10) + 'T12:00:00').toLocaleDateString('fr-FR', {
  day:'2-digit', month:'short', year:'numeric'
}) : '—';
export const normalize = value => String(value ?? '').toLowerCase().normalize('NFD').replace(/\p{Diacritic}/gu, '');
export async function read(url) {
  const response = await fetch(url);
  if (!response.ok) {
    const data = await response.json().catch(() => ({}));
    throw Error(typeof data.detail === 'string' ? data.detail : 'Données indisponibles. Vérifiez la base locale.');
  }
  return response.json();
}
let activity;
export function dashboard() {
  return activity ??= read('/api/tableau-de-bord').then(data => {
    if (data.demo) throw Error('Base locale absente. Lancez les quatre imports de données indiqués dans le README.');
    return data;
  });
}
const defaults = {jours_devis:10, jours_abandon:90, jours_accord:30, tolerance_pct:10};
const settings = {...defaults, ...JSON.parse(localStorage.getItem('seuils') || '{}')};
const pages = [
  ['/', 'Tableau de bord', 'dashboard'], ['/devis/', 'Devis', 'file'],
  ['/planning/', 'Planning de pose', 'calendar'], ['/factures/', 'Factures', 'receipt'],
  ['/alertes/', 'Alertes', 'bell'], ['/pre-devis/', 'Pré-devis', 'edit'],
  ['/catalogue/', 'Catalogue', 'catalog']
];
const current = location.pathname.replace(/index\.html$/, '');
function navigation([url, label, name]) {
  return `<a href="${url}" ${current === url ? 'aria-current="page"' : ''}>${icon(name)}${label}
    ${name === 'bell' ? '<span id="badge" hidden></span>' : ''}</a>`;
}
document.body.insertAdjacentHTML('afterbegin', `
  <a href="#contenu" class="skip">Accéder au contenu</a>
  <div id="shade" hidden></div>
  <aside id="sidebar">
    <a class="brand" href="/"><img src="/assets/logo.svg" width="43" alt="">
      <div>Ateliers Michel<small>Menuiserie</small></div></a>
    <nav aria-label="Navigation principale">
      <h2>Mon atelier</h2>${pages.slice(0,5).map(navigation).join('')}
      <h2>Outils</h2>${pages.slice(5).map(navigation).join('')}
    </nav>
    <div class="drawing"><img src="/assets/atelier.webp" alt=""></div>
    <div class="utilities">
      <button id="settings">${icon('settings')}Paramètres</button>
      <button id="help">${icon('help')}Aide</button>
    </div>
  </aside>
  <header id="top">
    <button class="plain" id="toggle" aria-label="Afficher ou masquer le menu" aria-controls="sidebar">${icon('menu',21)}</button>
    <span class="divider"></span>
    <button class="plain" id="search" aria-label="Rechercher dans l’atelier">${icon('search',19)}<span>Rechercher…</span><kbd>⌘ K</kbd></button>
    <a class="plain" id="notifications" href="/alertes/" aria-label="Voir les alertes">${icon('bell',22)}</a>
    <span class="divider"></span>
    <button class="plain" id="profile" aria-label="Profil de Bruno Michel"><span class="avatar">BM</span><span>Bruno Michel</span>${icon('down',15)}</button>
  </header>
  <dialog id="modal" aria-labelledby="modal-title"></dialog>`);
document.querySelector('main').insertAdjacentHTML('afterend', `
  <footer id="pied">
    <span class="marque">Ateliers Michel</span>
    <span>Copilote de l’artisan · Hackathon MD5 Data &amp; IA × Mandelbrot, décembre 2026</span>
    <span>Données fictives du kit pédagogique, janv. à nov. 2026</span>
    <span class="equipe">Équipe : Harold · Jiek · Nassim · Rodrigue · Patron</span>
  </footer>`);
$('toggle').after(document.querySelector('.brand').cloneNode(true));
document.querySelector('main').id = 'contenu';
document.querySelectorAll('[data-icon]').forEach(node => node.innerHTML = icon(node.dataset.icon,18));
const mobile = matchMedia('(max-width: 900px)');
function menu(open) {
  document.body.classList.toggle('drawer', mobile.matches && open);
  document.body.classList.toggle('compact', !mobile.matches && !open);
  $('shade').hidden = !(mobile.matches && open);
  $('sidebar').inert = !open;
  $('toggle').setAttribute('aria-expanded', open);
}
menu(!mobile.matches);
mobile.onchange = () => menu(!mobile.matches);
$('toggle').onclick = () => menu($('sidebar').inert);
$('shade').onclick = () => menu(false);

export function modal(title, body) {
  if (mobile.matches) menu(false);
  $('modal').innerHTML = `<div class="section-head"><h2 id="modal-title">${escape(title)}</h2>
    <button class="plain" aria-label="Fermer" id="close">${icon('close')}</button></div>${body}`;
  $('close').onclick = () => $('modal').close();
  $('modal').showModal();
}
$('modal').onclick = e => {
  const box = $('modal').getBoundingClientRect();
  if (e.target === $('modal') && (e.clientX < box.left || e.clientX > box.right || e.clientY < box.top || e.clientY > box.bottom)) $('modal').close();
};
$('profile').onclick = () => {
  modal('Bruno Michel', `<p>Menuisier · Ateliers Michel</p><p>Cet espace local utilise les données fictives du kit Ateliers Michel.</p>
    <button id="prefs" class="secondary">${icon('settings',17)}Paramètres des alertes</button>`);
  $('prefs').onclick = () => $('settings').click();
};
$('help').onclick = () => modal('Aide de l’atelier', `
  <h3>Préparer un devis</h3><p>Ouvrez <a href="/pre-devis/">Pré-devis</a> pour saisir une note de chantier ou essayer un exemple. Vérifiez les références et les dimensions avant de valider. Le résultat reste sur la page.</p>
  <h3>Importer une facture</h3><p>Déposez un scan JPG ou PNG dans <a href="/factures/">Factures</a>. Relisez les montants extraits avant l’enregistrement local.</p>
  <h3>Suivre les chantiers</h3><p>Retrouvez un client avec la recherche ou ouvrez le <a href="/planning/">planning de pose</a>. Les seuils de relance et de dépassement se règlent dans Paramètres.</p>`);
$('settings').onclick = () => {
  modal('Paramètres des alertes', `<form id="limits">
    <p>Les seuils sont enregistrés dans ce navigateur.</p>
    <label>Relance des devis (jours)<input type="number" min="1" max="365" name="jours_devis" required></label>
    <label>Devis à rappeler ou classer perdu après (jours)<input type="number" min="2" max="730" name="jours_abandon" required></label>
    <label>Échéance des accords (jours)<input type="number" min="1" max="365" name="jours_accord" required></label>
    <label>Dépassement de pose toléré (%)<input type="number" min="0" max="500" step="0.1" name="tolerance_pct" required></label>
    <div class="actions"><button>Enregistrer</button><button type="button" class="secondary" id="reset">Réinitialiser</button></div></form>`);
  function fill(values) {
    for (const key of Object.keys(defaults)) $('limits').elements[key].value = values[key];
  }
  fill(settings);
  $('reset').onclick = () => fill(defaults);
  $('limits').onsubmit = event => {
    event.preventDefault();
    Object.assign(settings, Object.fromEntries(new FormData(event.target)));
    localStorage.setItem('seuils', JSON.stringify(settings));
    $('modal').close();
    loadAlerts();
  };
};
function readAlerts() {
  return read('/api/alertes?' + new URLSearchParams(settings));
}

export function loadAlerts() {
  readAlerts().then(items => {
    const count = items.filter(item => item.nombre).length;
    $('badge').hidden = !count;
    $('badge').textContent = count;
    $('notifications').classList.toggle('unread', count > 0);
    document.dispatchEvent(new CustomEvent('alerts', {detail:{items}}));
  }).catch(error => document.dispatchEvent(new CustomEvent('alerts', {detail:{error}})));
}

$('search').onclick = async () => {
  modal('Rechercher dans l’atelier', `<input type="search" id="query" placeholder="Client, numéro de devis, produit…" aria-label="Recherche"><div id="hits"></div>`);
  const input = $('query');
  input.focus();
  const links = [...pages];
  function update() {
    const q = normalize(input.value.trim());
    const matches = links.filter(([,label,,terms]) => normalize(label + ' ' + (terms || '')).includes(q));
    $('hits').innerHTML = matches.slice(0, 30).map(([url, label, name]) =>
      `<a href="${url}">${icon(name,17)}${escape(label)}</a>`).join('') || '<p>Aucun résultat.</p>';
  }
  input.oninput = update;
  input.onkeydown = e => { if (e.key === 'Enter') $('hits').querySelector('a')?.click(); };
  update();
  const [activity, catalog] = await Promise.allSettled([dashboard(), read('/api/referentiel')]);
  if ($('query') !== input) return;
  for (const d of activity.value?.devis || []) links.push(['/devis/?id=' + encodeURIComponent(d.num_devis), d.num_devis + ' · ' + (d.client || 'Client inconnu'), 'file', d.ville + ' ' + d.objet]);
  for (const p of catalog.value?.produits || []) links.push(['/catalogue/?id=' + encodeURIComponent(p.reference), p.reference + ' · ' + p.designation, 'box', p.fournisseur]);
  update();
};
document.addEventListener('keydown', e => {
  if (e.key === 'Escape' && mobile.matches && !$('modal').open) menu(false);
  if ((e.ctrlKey || e.metaKey) && e.key.toLowerCase() === 'k') {
    e.preventDefault();
    $('search').click();
  }
});
if (!navigator.platform.includes('Mac')) document.querySelector('kbd').textContent = 'Ctrl K';
if (!['/', '/alertes/'].includes(current)) loadAlerts();


installerWoody(current, {
  lire: read,
  lireTableau: dashboard,
  lireAlertes: readAlerts,
  formatDate: date,
  formatMontant: money,
});
