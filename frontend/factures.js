import { $, date, escape as esc, icon, money } from './atelier.js';

let depot = null;
const message = text => $('message').textContent = text;
const euros = centimes => centimes == null ? '—' : money(centimes / 100, 2);

function field(parent, key, label, value, type = 'text') {
  const wrapper = document.createElement('label');
  wrapper.textContent = label;
  const input = document.createElement('input');
  input.name = key; input.type = type; input.required = true;
  if (type === 'number') {
    input.min = key === 'quantite' ? '1' : '0';
    input.step = key === 'quantite' ? '1' : '0.01';
  }
  input.value = value ?? '';
  wrapper.append(input);
  parent.append(wrapper);
}
function line(data = {}) {
  const row = document.createElement('div');
  row.className = 'line grid';
  field(row, 'reference_originale', 'Référence', data.reference_originale);
  field(row, 'designation', 'Désignation', data.designation);
  field(row, 'quantite', 'Quantité', data.quantite ?? data.quantite_proposee, 'number');
  field(row, 'prix_unitaire_ht', 'Prix unitaire HT', data.prix_unitaire_ht, 'number');
  const remove = document.createElement('button');
  remove.type = 'button'; remove.className = 'secondary'; remove.textContent = 'Retirer';
  remove.onclick = () => row.remove();
  row.append(remove);
  $('lines').append(row);
}
async function request(url, options) {
  const response = await fetch(url, options);
  const data = await response.json();
  if (!response.ok) throw Error(typeof data.detail === 'string' ? data.detail : JSON.stringify(data.detail));
  return data;
}
async function upload(file) {
  if (!file) return;
  if (!['image/jpeg', 'image/png'].includes(file.type) || file.size > 10485760) {
    message('Choisissez un JPG ou un PNG de moins de 10 Mo.');
    return;
  }
  $('zone').inert = true; $('review').hidden = true; depot = null;
  message('Lecture du scan en cours…');
  try {
    const data = await request('/api/factures/depots', {method:'POST', headers:{'Content-Type':file.type}, body:file});
    depot = data.id;
    const f = data.facture;
    $('fields').replaceChildren(); $('lines').replaceChildren(); $('confirm').checked = false;
    for (const [key, label, type] of [
      ['fournisseur', 'Fournisseur'], ['numero', 'Numéro'], ['date', 'Date', 'date'],
      ['total_ht', 'Total HT', 'number'], ['taux_tva', 'TVA (%)', 'number'],
      ['montant_tva', 'Montant TVA', 'number'], ['total_ttc', 'Total TTC', 'number']
    ]) field($('fields'), key, label, f[key], type);
    for (const item of data.lignes) line(item);
    if (!data.lignes.length) line();
    $('scan').src = '/api/factures/depots/' + depot + '/scan';
    $('review').hidden = false;
    message(f.anomalies || 'Scan lu. Vérifiez les informations avant de valider.');
  } catch (error) {
    message(error.message);
  } finally {
    $('zone').inert = false; $('file').value = '';
  }
}
$('zone').onclick = () => $('file').click();
$('zone').onkeydown = e => { if (e.key === 'Enter' || e.key === ' ') { e.preventDefault(); $('file').click(); } };
$('file').onchange = () => upload($('file').files[0]);
$('zone').ondragover = e => { e.preventDefault(); $('zone').classList.add('over'); };
$('zone').ondragleave = () => $('zone').classList.remove('over');
$('zone').ondrop = e => { e.preventDefault(); $('zone').classList.remove('over'); upload(e.dataTransfer.files[0]); };
$('add').onclick = () => line();

function render(rows) {
  if (!rows.length) {
    $('factures').innerHTML = `<div class="etat-vide"><strong>Aucune facture enregistrée pour l’instant</strong>
      Les factures validées apparaissent ici, avec leurs montants.
      <div><button class="button" id="first">${icon('upload',18)}Déposer une première facture</button></div></div>`;
    $('first').onclick = () => { $('zone').scrollIntoView({block:'center'}); $('zone').focus(); $('file').click(); };
    return;
  }
  $('factures').innerHTML = `<table><thead><tr><th>Fournisseur</th><th>N° de facture</th><th>Date</th>
    <th>Total HT</th><th>TVA</th><th>Total TTC</th></tr></thead><tbody>${rows.map(r => `<tr>
      <td><strong>${esc(r.fournisseur)}</strong></td><td>${esc(r.numero)}</td><td>${date(r.date_facture)}</td>
      <td>${euros(r.total_ht_centimes)}</td><td>${esc(String(r.taux_tva).replace('.', ','))} %</td>
      <td><strong>${euros(r.total_ttc_centimes)}</strong></td></tr>`).join('')}</tbody></table>`;
}
async function refresh() {
  try {
    render(await request('/api/factures'));
  } catch (error) {
    $('factures').innerHTML = `<p class="empty">${esc(error.message)}</p>`;
  }
}
$('refresh').onclick = refresh;
$('form').onsubmit = async e => {
  e.preventDefault();
  if (!depot) return;
  const data = Object.fromEntries(new FormData($('form')));
  data.lignes = [...$('lines').children].map(row => Object.fromEntries([...row.querySelectorAll('input')]
    .map(input => [input.name, input.name === 'quantite' ? Number(input.value) : input.value])));
  $('save').disabled = true;
  try {
    await request('/api/factures/depots/' + depot + '/validation', {method:'POST', headers:{'Content-Type':'application/json'}, body:JSON.stringify(data)});
    $('review').hidden = true; depot = null;
    message('Facture enregistrée.');
    await refresh();
  } catch (error) {
    message(error.message);
  } finally {
    $('save').disabled = false;
  }
};
refresh();
