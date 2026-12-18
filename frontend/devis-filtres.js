// Filtres de la page Devis : un bouton « Filtres » ouvre le panneau, chaque filtre se règle un par un,
// les filtres actifs restent visibles sous forme d'étiquettes qu'on retire d'un clic.
import { $, money, normalize, date, escape as esc } from './atelier.js';

const statutDe = d => d.statut ? d.statut[0].toUpperCase() + d.statut.slice(1) : 'Non renseigné';
const ouvragesDe = d => (d.objet || '').split(',').map(o => o.trim()).filter(Boolean);
const PERIODES = ['Année', '1er semestre', '2e semestre'];

export function installerFiltres(rows, afficher) {
  const form = $('panneau-filtres');
  const champ = nom => form.elements[nom];
  const params = new URLSearchParams(location.search);

  // Listes de choix construites depuis les devis eux-mêmes, avec leur nombre.
  const compter = valeurs => valeurs.reduce((m, v) => m.set(v, (m.get(v) || 0) + 1), new Map());
  const remplir = (select, compte) => [...compte.keys()].sort((a, b) => a.localeCompare(b, 'fr'))
    .forEach(v => select.add(new Option(`${v} (${compte.get(v)})`, v)));
  remplir(champ('client'), compter(rows.map(d => d.client)));
  remplir(champ('ville'), compter(rows.map(d => d.ville)));
  remplir(champ('ouvrage'), compter(rows.flatMap(ouvragesDe)));
  const annees = [...new Set(rows.map(d => d.date_devis?.slice(0, 4)).filter(Boolean))].sort().reverse();
  for (const annee of annees) PERIODES.forEach((nom, i) => champ('periode').add(new Option(`${nom} ${annee}`, `${annee}-${i}`)));

  const statuts = compter(rows.map(statutDe));
  const ordre = ['Signé', 'Envoyé', 'Relancé', 'Brouillon', 'Perdu', 'Non renseigné'];
  $('f-statut').innerHTML = [...statuts.keys()]
    .sort((a, b) => (ordre.indexOf(a) + 1 || 99) - (ordre.indexOf(b) + 1 || 99))
    .map(s => `<label class="puce"><input type="checkbox" name="statut" value="${esc(s)}">
      <span class="pill" data-state="${esc(s.toLowerCase())}">${esc(s)}</span><small>${statuts.get(s)}</small></label>`).join('');

  champ('periode').value = params.get('periode') || '';
  for (const s of params.getAll('statut')) {
    const box = [...form.querySelectorAll('[name="statut"]')].find(b => normalize(b.value) === normalize(s));
    if (box) box.checked = true;
  }

  function lire() {
    const statut = [...form.querySelectorAll('[name="statut"]:checked')].map(b => b.value);
    const [annee, moitie] = champ('periode').value.split('-');
    const nombre = nom => champ(nom).value === '' ? null : Number(champ(nom).value);
    return { statut, annee, moitie: Number(moitie), du: champ('du').value, au: champ('au').value,
      client: champ('client').value, ville: champ('ville').value, ouvrage: champ('ouvrage').value,
      min: nombre('min'), max: nombre('max') };
  }

  function garder(d, f, q) {
    if (f.statut.length && !f.statut.includes(statutDe(d))) return false;
    if (f.annee && !d.date_devis?.startsWith(f.annee)) return false;
    if (f.moitie && Math.ceil(Number(d.date_devis.slice(5, 7)) / 6) !== f.moitie) return false;
    if (f.du && !(d.date_devis >= f.du)) return false;
    if (f.au && !(d.date_devis <= f.au)) return false;
    if (f.client && d.client !== f.client) return false;
    if (f.ville && d.ville !== f.ville) return false;
    if (f.ouvrage && !ouvragesDe(d).includes(f.ouvrage)) return false;
    if (f.min != null && !(d.montant >= f.min)) return false;
    if (f.max != null && !(d.montant <= f.max)) return false;
    return !q || normalize(Object.values(d).join(' ')).includes(q);
  }

  // Une étiquette par filtre actif ; le clic remet ce seul filtre à zéro.
  function etiquettes(f) {
    const liste = [];
    for (const s of f.statut) liste.push([`Statut : ${s}`, () => { form.querySelector(`[name="statut"][value="${CSS.escape(s)}"]`).checked = false; }]);
    if (champ('periode').value) liste.push([champ('periode').selectedOptions[0].text, () => { champ('periode').value = ''; }]);
    if (f.du) liste.push([`Depuis le ${date(f.du)}`, () => { champ('du').value = ''; }]);
    if (f.au) liste.push([`Jusqu’au ${date(f.au)}`, () => { champ('au').value = ''; }]);
    for (const [nom, titre] of [['client', 'Client'], ['ville', 'Ville'], ['ouvrage', 'Ouvrage']]) {
      if (f[nom]) liste.push([`${titre} : ${f[nom]}`, () => { champ(nom).value = ''; }]);
    }
    if (f.min != null) liste.push([`À partir de ${money(f.min)}`, () => { champ('min').value = ''; }]);
    if (f.max != null) liste.push([`Jusqu’à ${money(f.max)}`, () => { champ('max').value = ''; }]);
    return liste;
  }

  function mettreAJour() {
    const f = lire();
    const q = normalize($('filter').value.trim());
    const resultat = rows.filter(d => garder(d, f, q));
    const actives = etiquettes(f);
    $('nb-filtres').hidden = !actives.length;
    $('nb-filtres').textContent = actives.length;
    const zone = $('filtres-actifs');
    zone.hidden = !actives.length;
    zone.replaceChildren(...actives.map(([texte, retirer]) => {
      const b = document.createElement('button');
      b.type = 'button';
      b.className = 'etiquette';
      b.setAttribute('aria-label', `Retirer le filtre ${texte}`);
      b.innerHTML = `${esc(texte)}<span aria-hidden="true">×</span>`;
      b.onclick = () => { retirer(); mettreAJour(); };
      return b;
    }));
    if (actives.length) {
      const tout = document.createElement('button');
      tout.type = 'button';
      tout.className = 'plain effacer';
      tout.textContent = 'Tout effacer';
      tout.onclick = effacer;
      zone.append(tout);
    }
    $('fermer-filtres').textContent = `Voir les ${resultat.length} devis`;
    afficher(resultat);
  }

  function effacer() {
    form.reset();
    mettreAJour();
  }

  function basculer(ouvert) {
    form.hidden = !ouvert;
    $('ouvrir-filtres').setAttribute('aria-expanded', String(ouvert));
    if (ouvert) form.querySelector('input, select')?.focus();
  }

  $('ouvrir-filtres').onclick = () => basculer(form.hidden);
  $('fermer-filtres').onclick = () => { basculer(false); $('ouvrir-filtres').focus(); };
  $('effacer-filtres').onclick = effacer;
  // « input » seulement : un « change » au moment où le champ perd le focus redessinerait les étiquettes
  // pendant le clic et le ferait échouer.
  form.addEventListener('input', mettreAJour);
  form.addEventListener('submit', e => e.preventDefault());
  form.addEventListener('keydown', e => { if (e.key === 'Escape') $('fermer-filtres').click(); });
  $('filter').addEventListener('input', mettreAJour);
  mettreAJour();
}
