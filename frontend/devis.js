import { escape as esc, icon, money, date, modal } from './atelier.js';

export function details(title, fields) {
  modal(title, `<dl>${Object.entries(fields).map(([label, value]) =>
    `<dt>${label}</dt><dd>${esc(value || '—')}</dd>`).join('')}</dl>`);
}

export function table(container, columns, rows, cells, open) {
  if (!rows.length) {
    container.innerHTML = '<p class="empty">Aucun résultat pour cette sélection.</p>';
    return;
  }
  container.innerHTML = `<table><thead><tr>${columns.map(c => `<th>${c}</th>`).join('')}<th aria-label="Détails"></th></tr></thead>
    <tbody>${rows.map(row => `<tr>${cells(row).map((cell, i) =>
      `<td>${i ? cell : `<button class="plain row-link">${cell}</button>`}</td>`).join('')}<td>${icon('right',16)}</td></tr>`).join('')}</tbody></table>`;
  container.querySelectorAll('tbody tr').forEach((tr,i) => tr.onclick = () => open(rows[i]));
}
export function quoteDetails(d) {
  details('Devis ' + d.num_devis, {
    Client:d.client, Ville:d.ville, Date:date(d.date_devis), Ouvrages:d.objet,
    Montant:money(d.montant,2), Statut:d.statut || 'Non renseigné', Remarque:d.remarque
  });
}
export function quoteTable(container, rows) {
  table(container, ['N° de devis', 'Client', 'Ouvrage', 'Date', 'Montant', 'Statut'], rows, d => [
    esc(d.num_devis), esc(d.client), `<span class="truncate" title="${esc(d.objet)}">${esc(d.objet)}</span>`,
    date(d.date_devis), `<strong>${money(d.montant,2)}</strong>`,
    `<span class="pill" data-state="${esc(d.statut)}">${esc(d.statut ? d.statut[0].toUpperCase()+d.statut.slice(1) : 'Non renseigné')}</span>`
  ], quoteDetails);
}
