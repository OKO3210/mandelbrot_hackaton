import { $, date, escape as esc, read } from './atelier.js';

// Une couleur par équipe (même palette que la légende de la maquette).
const couleurs = {
  'Bruno':['#237258','#e2f1e9'], 'Kevin':['#406ea6','#e7f0fb'], 'Théo':['#8360a7','#f1ebfa'],
  'Kevin + Théo':['#2f7d87','#e2f2f3'], 'Intérim':['#6b6457','#efece6']
};
const autre = ['#64706c', '#f0f2f1'];
const moisFr = ['janvier','février','mars','avril','mai','juin','juillet','août','septembre','octobre','novembre','décembre'];
const joursCourts = ['Lun.','Mar.','Mer.','Jeu.','Ven.','Sam.','Dim.'];
const TOLERANCE = 10;

const equipe = nom => nom === 'intérim' ? 'Intérim' : (nom || 'Non renseignée');
const teinte = nom => couleurs[nom] || autre;
const iso = d => `${d.getFullYear()}-${String(d.getMonth()+1).padStart(2,'0')}-${String(d.getDate()).padStart(2,'0')}`;
const jour = texte => new Date(texte + 'T12:00:00');
const heures = n => n == null ? '—' : Number(n).toLocaleString('fr-FR') + ' h';
const depasse = p => p.ecart_pct != null && p.ecart_pct > TOLERANCE;
function ecart(p) {
  if (p.heures_reelles == null) return ['Temps réel à saisir', 'vide'];
  const signe = p.ecart_pct > 0 ? '+' : '';
  const texte = `${signe}${Number(p.ecart_pct).toLocaleString('fr-FR', {maximumFractionDigits:1})} %`;
  return depasse(p) ? [texte + ' · dépassement', 'depasse'] : [texte + (p.ecart_pct > 0 ? '' : ' · dans les temps'), ''];
}
const style = p => { const [ton, pale] = teinte(p.equipe); return `--equipe:${ton};--pale:${pale}`; };

let poses = [];
const etat = {y:0, m:0, choisie:null, vue:'mois', lundi:null, jourChoisi:null};

function duMois() {
  const cle = `${etat.y}-${String(etat.m+1).padStart(2,'0')}`;
  return poses.filter(p => p.date_pose.startsWith(cle) && (!$('equipe').value || p.equipe === $('equipe').value));
}

function calendrier(liste) {
  const premier = new Date(etat.y, etat.m, 1, 12);
  const debut = new Date(premier);
  debut.setDate(1 - (premier.getDay() + 6) % 7);
  const decalage = (premier.getDay() + 6) % 7;
  const nbJours = new Date(etat.y, etat.m + 1, 0).getDate();
  const cases = [];
  for (let i = 0; i < Math.ceil((decalage + nbJours) / 7) * 7; i++) {
    const d = new Date(debut);
    d.setDate(debut.getDate() + i);
    const cle = iso(d), dansMois = d.getMonth() === etat.m;
    const ici = dansMois ? liste.filter(p => p.date_pose === cle) : [];
    cases.push(`<div class="case${dansMois ? '' : ' hors-mois'}${i % 7 > 4 ? ' weekend' : ''}">
      <span class="num">${d.getDate()}</span>
      ${ici.map(p => `<button type="button" class="pose" style="${style(p)}" data-i="${p.i}" aria-pressed="${p.i === etat.choisie}"
          aria-label="${esc(p.equipe)}, ${esc(p.client)}, ${esc(ecart(p)[0])}">
        <span class="qui">${esc(p.equipe)}<span class="alerte">${depasse(p) ? '▲' : ''}</span></span>
        <span class="client">${esc(p.client)}</span></button>`).join('')}
    </div>`);
  }
  $('cases').innerHTML = cases.join('');
}

function tableau() {
  const q = $('filtre').value.trim().toLowerCase();
  // Une recherche parcourt toutes les poses ; sinon la liste suit le mois affiché.
  const liste = q ? poses.filter(p => [p.client, p.ville, p.ouvrage, p.equipe].join(' ').toLowerCase().includes(q)
      && (!$('equipe').value || p.equipe === $('equipe').value)) : duMois();
  $('compte').textContent = liste.length + (liste.length > 1 ? ' poses' : ' pose') + (q ? ' sur toute l’année' : ' ce mois-ci');
  if (!liste.length) { $('liste').innerHTML = '<p class="empty">Aucune pose pour cette sélection.</p>'; return; }
  $('liste').innerHTML = `<table><thead><tr><th>Date</th><th>Équipe</th><th>Client</th><th>Ouvrage</th><th>Prévu</th><th>Réel</th><th>Écart</th></tr></thead>
    <tbody>${liste.map(p => { const [texte, classe] = ecart(p); return `<tr data-i="${p.i}" aria-selected="${p.i === etat.choisie}">
      <td><button class="plain row-link" type="button">${date(p.date_pose)}</button></td>
      <td><span class="equipe-point" style="${style(p)}">${esc(p.equipe)}</span></td><td>${esc(p.client)}</td>
      <td><span class="truncate" title="${esc(p.ouvrage)}">${esc(p.ouvrage)}</span></td>
      <td>${heures(p.heures_prevues)}</td><td>${heures(p.heures_reelles)}</td>
      <td><span class="ecart ${classe}">${esc(texte.split(' · ')[0])}</span></td></tr>`; }).join('')}</tbody></table>`;
}

function detail() {
  const p = poses[etat.choisie];
  if (!p) {
    $('detail').innerHTML = `<h2>Aucune pose sélectionnée</h2><p>Choisissez une pose dans le calendrier ou la liste.</p>`;
    return;
  }
  const [texte, classe] = ecart(p);
  $('detail').innerHTML = `<small>Pose du ${date(p.date_pose)}</small>
    <h2>${esc(p.client)}</h2>
    <span class="equipe-point" style="${style(p)}">${esc(p.equipe)} · ${esc(p.ville)}</span>
    <div class="ouvrage">${esc(p.ouvrage)}</div>
    <div class="heures"><div><span>Prévu</span><strong>${heures(p.heures_prevues)}</strong></div>
      <div class="${classe}"><span>Réel</span><strong>${p.heures_reelles == null ? 'À saisir' : heures(p.heures_reelles)}</strong></div></div>
    <span class="ecart ${classe}">${esc(texte)}</span>
    <p>Note de pose : ${esc(p.note || 'aucune')}</p>
    ${depasse(p) ? '<a href="#" id="pourquoi">Demander à Woody pourquoi →</a>' : ''}`;
  $('pourquoi')?.addEventListener('click', event => {
    event.preventDefault();
    document.dispatchEvent(new CustomEvent('woody:preparer-question', {detail:{
      texte: `Pourquoi la pose chez ${p.client} du ${date(p.date_pose)} a-t-elle dépassé le temps prévu ?`,
      selection: {
        type: 'pose', date_pose: p.date_pose, client: p.client,
        ouvrage: p.ouvrage, equipe: p.equipeSource, ville: p.ville,
      },
    }}));
  });
}

function semaine() {
  const lundi = jour(etat.lundi);
  const jours = Array.from({length:7}, (_, i) => { const d = new Date(lundi); d.setDate(lundi.getDate() + i); return d; });
  const fin = jours[6];
  const court = d => d.toLocaleDateString('fr-FR', {day:'numeric', month:'short'});
  $('titre-semaine').textContent = `${court(lundi)} – ${court(fin)} ${fin.getFullYear()}`;
  const filtre = p => !$('equipe').value || p.equipe === $('equipe').value;
  $('jours-semaine').innerHTML = jours.map((d, i) => {
    const ici = poses.filter(p => p.date_pose === iso(d) && filtre(p));
    return `<button type="button" data-jour="${iso(d)}" aria-pressed="${iso(d) === etat.jourChoisi}">
      ${joursCourts[i]}<strong>${d.getDate()}</strong>
      <span class="points">${ici.map(p => `<i style="${style(p)}"></i>`).join('')}</span></button>`;
  }).join('');
  const choisi = jour(etat.jourChoisi);
  $('titre-jour').textContent = choisi.toLocaleDateString('fr-FR', {weekday:'long', day:'numeric', month:'long'});
  const duJour = poses.filter(p => p.date_pose === etat.jourChoisi && filtre(p));
  $('poses-jour').innerHTML = duJour.map(p => { const [texte, classe] = ecart(p); return `<div class="carte-pose" style="${style(p)}">
      <span class="equipe-point" style="${style(p)}">${esc(p.equipe)} · ${esc(p.ville)}</span>
      <strong>${esc(p.client)}</strong><span>${esc(p.ouvrage)}</span>
      <span>Prévu ${heures(p.heures_prevues)} · Réel ${p.heures_reelles == null ? 'à saisir' : heures(p.heures_reelles)}</span>
      <span class="ecart ${classe}">${esc(texte)}</span><small>Note : ${esc(p.note || 'aucune')}</small></div>`; }).join('')
    || '<p class="empty">Aucune pose ce jour-là.</p>';
}

function afficher() {
  const liste = duMois();
  $('titre-mois').textContent = `${moisFr[etat.m][0].toUpperCase()}${moisFr[etat.m].slice(1)} ${etat.y}`;
  const nb = liste.length, nbDepasse = liste.filter(depasse).length, aSaisir = liste.filter(p => p.heures_reelles == null).length;
  $('resume').innerHTML = `<strong>${nb}</strong> ${nb > 1 ? 'poses' : 'pose'} · <strong class="depasse">${nbDepasse}</strong> ${nbDepasse > 1 ? 'dépassements' : 'dépassement'} · ${aSaisir} ${aSaisir > 1 ? 'temps réels' : 'temps réel'} à saisir`;
  if (!liste.some(p => p.i === etat.choisie)) etat.choisie = (liste.find(depasse) || liste[0])?.i ?? null;
  document.querySelector('main').dataset.vue = etat.vue;
  $('vue-mois').setAttribute('aria-pressed', etat.vue === 'mois');
  $('vue-liste').setAttribute('aria-pressed', etat.vue === 'liste');
  document.querySelector('.calendrier').hidden = etat.vue !== 'mois';
  document.querySelector('[data-view="liste"]').hidden = etat.vue !== 'liste';
  calendrier(liste);
  tableau();
  semaine();
  detail();
  history.replaceState(null, '', `?mois=${etat.y}-${String(etat.m+1).padStart(2,'0')}${etat.vue === 'liste' ? '&vue=liste' : ''}`);
}

function changerMois(pas) {
  const d = new Date(etat.y, etat.m + pas, 1, 12);
  etat.y = d.getFullYear(); etat.m = d.getMonth();
  etat.choisie = null;
  afficher();
}
function changerSemaine(pas) {
  const d = jour(etat.lundi);
  d.setDate(d.getDate() + 7 * pas);
  etat.lundi = iso(d);
  etat.jourChoisi = etat.lundi;
  semaine();
}
function lundiDe(texte) {
  const d = jour(texte);
  d.setDate(d.getDate() - (d.getDay() + 6) % 7);
  return iso(d);
}

function installer(lignes) {
  poses = lignes.map((p, i) => ({...p, i, equipeSource:p.equipe, equipe:equipe(p.equipe)}));
  if (!poses.length) throw Error('Aucune pose dans la base. Importez le planning des poses.');
  const equipes = [...new Set(poses.map(p => p.equipe))].sort();
  for (const nom of equipes) $('equipe').add(new Option(nom, nom));
  $('legende').innerHTML = equipes.map(nom => `<span style="--equipe:${teinte(nom)[0]}">${esc(nom)}</span>`).join('');
  const params = new URLSearchParams(location.search);
  const demande = /^\d{4}-\d{2}$/.test(params.get('mois') || '') ? params.get('mois') : poses[0].date_pose.slice(0, 7);
  etat.y = Number(demande.slice(0, 4)); etat.m = Number(demande.slice(5, 7)) - 1;
  etat.vue = params.get('vue') === 'liste' ? 'liste' : 'mois';
  const derniere = poses.find(p => p.date_pose.startsWith(demande))?.date_pose || `${demande}-01`;
  etat.lundi = lundiDe(derniere); etat.jourChoisi = derniere;

  $('avant').onclick = () => changerMois(-1);
  $('apres').onclick = () => changerMois(1);
  $('vue-mois').onclick = () => { etat.vue = 'mois'; afficher(); };
  $('vue-liste').onclick = () => { etat.vue = 'liste'; afficher(); };
  $('equipe').onchange = afficher;
  $('filtre').oninput = tableau;
  $('semaine-avant').onclick = () => changerSemaine(-1);
  $('semaine-apres').onclick = () => changerSemaine(1);
  $('jours-semaine').onclick = event => {
    const bouton = event.target.closest('button[data-jour]');
    if (bouton) { etat.jourChoisi = bouton.dataset.jour; semaine(); }
  };
  const choisir = event => {
    const cible = event.target.closest('[data-i]');
    if (!cible) return;
    etat.choisie = Number(cible.dataset.i);
    for (const el of document.querySelectorAll('.pose')) el.setAttribute('aria-pressed', el.dataset.i === cible.dataset.i);
    for (const el of document.querySelectorAll('#liste tr[data-i]')) el.setAttribute('aria-selected', el.dataset.i === cible.dataset.i);
    detail();
  };
  $('cases').onclick = choisir;
  $('liste').onclick = choisir;
  afficher();
}

read('/api/planning').then(installer).catch(error => {
  $('erreur').hidden = false;
  $('erreur').textContent = error.message;
  $('titre-mois').textContent = 'Planning indisponible';
});
