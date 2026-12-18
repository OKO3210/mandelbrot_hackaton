import { $, icon, escape as esc, dashboard, money, date, loadAlerts } from './atelier.js';
import { quoteTable } from './devis.js';

const months = ['Janv.', 'Févr.', 'Mars', 'Avr.', 'Mai', 'Juin', 'Juil.', 'Août', 'Sept.', 'Oct.', 'Nov.', 'Déc.'];
const sum = rows => rows.reduce((total,row) => total + (row.montant ?? 0), 0);
const waiting = d => ['envoyé', 'relancé'].includes(d.statut);
const signed = d => d.statut === 'signé';
const decided = d => signed(d) || d.statut === 'perdu';
const rate = rows => rows.some(decided) ? rows.filter(signed).length / rows.filter(decided).length * 100 : null;

function curve(points) {
  // Tangentes horizontales aux extrêmes pour ne pas dépasser les valeurs observées.
  const slopes = points.map(([,y], i) => {
    const prev = y - points[i-1]?.[1], next = points[i+1]?.[1] - y;
    return prev * next > 0 ? 2 * prev * next / (prev + next) : 0;
  });
  return points.reduce((path, [x,y], i) => {
    if (!i) return `M${x} ${y}`;
    const [a,b] = points[i-1], dx = (x-a)/3;
    return path + ` C${a+dx} ${b+slopes[i-1]/3},${x-dx} ${y-slopes[i]/3},${x} ${y}`;
  }, '');
}

function metrics(rows, total) {
  const pending = rows.filter(waiting), pct = rate(rows);
  const nSigned = rows.filter(signed).length, nLost = rows.filter(d => d.statut === 'perdu').length;
  const cards = [
    ['green', 'euro', 'Chiffre d’affaires', money(total), 'Facturé HT sur la période'],
    ['blue', 'file', 'Devis émis', rows.length, money(sum(rows)) + ' au total'],
    ['orange', 'clock', 'Devis en attente', pending.length, money(sum(pending)) + ' envoyés ou relancés'],
    ['purple', 'trend', 'Taux de signature', pct == null ? '—' : pct.toLocaleString('fr-FR',{maximumFractionDigits:1}) + ' %',
      `${nSigned} signés sur ${nSigned + nLost} devis tranchés`]
  ];
  $('metrics').innerHTML = cards.map(([color,name,label,value,caption]) => `
    <article class="panel metric ${color}">
      <div class="metric-head"><span class="tile">${icon(name,19)}</span>${label}</div>
      <strong>${value}</strong><small>${caption}</small>
    </article>`).join('');
}
let traced = false;
function drawChart(series) {
  const chart = $('chart');
  const w = chart.clientWidth, h = chart.clientHeight;
  if (w < 120 || h < 80) return; // pas encore mis en page : le ResizeObserver redessinera
  const left = 51, top = 14, bottom = h-29, right = w-18;
  const max = Math.max(1,...series.map(s => s.billed));
  const step = Math.pow(10, Math.floor(Math.log10(max/4)));
  const ceiling = Math.ceil(max/(step*4))*step*4;
  const x = i => left + (right-left)*(series.length === 1 ? 0.5 : i/(series.length-1));
  const y = value => bottom - value/ceiling*(bottom-top);
  const points = key => series.map((s,i) => [x(i),y(s[key])]);
  const billed = curve(points('billed'));
  const boundary = i => {
    if (i === 0) return left-10;
    if (i === series.length) return right+10;
    return (x(i-1)+x(i))/2;
  };
  const axes = Array.from({length:5}, (_,i) => {
    const value = ceiling*i/4;
    return `<path d="M${left} ${y(value)}H${right}" stroke="#e5e9e5" stroke-dasharray="${i ? '4 4' : '0'}"/>
      <text x="0" y="${y(value)+4}">${value ? value/1000 + ' k€' : '0 €'}</text>`;
  }).join('');
  const interval = Math.ceil(series.length*42 / (right-left));
  chart.innerHTML = `<svg width="100%" height="100%" role="group" aria-label="Montants facturés HT par mois">
    <defs><linearGradient id="fill" x2="0" y2="1"><stop stop-color="#489b7d" stop-opacity=".26"/><stop offset="1" stop-color="#489b7d" stop-opacity=".015"/></linearGradient></defs>
    ${axes}
    <path d="${billed} V${bottom} H${x(0)}Z" fill="url(#fill)"/>
    <path d="${billed}" fill="none" stroke="#22745b" stroke-width="2.8" pathLength="1" class="${traced ? '' : 'trace'}"/>
    ${series.map((s,i) => `<g>
      ${i % interval ? '' : `<text x="${x(i)}" y="${h-5}" text-anchor="middle">${s.label}</text>`}
      <circle cx="${x(i)}" cy="${y(s.billed)}" r="3.6" fill="white" stroke="#22745b" stroke-width="2"/>
      <rect tabindex="0" x="${boundary(i)}" width="${boundary(i+1) - boundary(i)}" y="0" height="${bottom+6}" fill="transparent"
        aria-label="${s.label}, facturé ${money(s.billed,2)} HT"/>
    </g>`).join('')}</svg><div class="tip" hidden></div>`;
  const tip = chart.querySelector('.tip');
  chart.querySelectorAll('rect').forEach((rect,i) => {
    rect.onfocus = rect.onpointerenter = () => {
      const s = series[i];
      tip.innerHTML = `<b>${s.label}</b><br>Facturé · ${money(s.billed,2)} HT`;
      tip.hidden = false;
      tip.style.left = Math.max(0, Math.min(w-tip.offsetWidth,x(i)-tip.offsetWidth/2))+'px';
    };
    rect.onblur = rect.onpointerleave = () => tip.hidden = true;
  });
  traced = true;
}

// Phrase de synthèse : calculée sans IA, à partir de la période choisie et des alertes.
const summary = {};
function writeSummary() {
  const {periode, alertes, reference} = summary;
  if (!periode) return;
  const parts = [`<strong>${money(periode.total)} HT</strong> facturés`];
  if (alertes) {
    const count = code => alertes.find(a => a.code === code)?.nombre || 0;
    const plural = (n, one, many) => `<strong>${n}</strong> ${n === 1 ? one : many}`;
    if (count('devis_sans_reponse')) parts.push(plural(count('devis_sans_reponse'), 'devis à relancer', 'devis à relancer'));
    const silent = alertes.find(a => a.code === 'devis_sans_nouvelles');
    if (silent?.nombre) parts.push(`<strong>${silent.nombre}</strong> devis sans nouvelles depuis plus de ${silent.titre.match(/(\d+) jours/)?.[1] ?? 90} jours`);
    if (count('accords_expires')) parts.push(plural(count('accords_expires'), 'accord fournisseur à renouveler', 'accords fournisseurs à renouveler'));
  }
  const last = parts.pop();
  $('synthese').innerHTML = `${esc(periode.label)} : ${parts.length ? parts.join(', ') + ' et ' + last : last}.`
    + (reference ? ` Délais comptés au ${date(reference)}, dernière date des données.` : '');
}

function setup({devis, ventes, date_reference}) {
  summary.reference = date_reference;
  const dates = [...devis.map(d => d.date_devis), ...ventes.map(v => v.mois)].filter(Boolean);
  if (!dates.length) throw Error('Aucun devis ni aucune vente à afficher.');
  const years = [...new Set(dates.map(d => d.slice(0,4)))].sort().reverse();
  for (const year of years) {
    for (const [i,label] of ['Année', '1er semestre', '2e semestre'].entries()) {
      $('period').add(new Option(label+' '+year,year+'-'+i));
    }
  }
  let series;
  function plot() {
    let groups = series;
    if ($('group').value === '3') {
      groups = [];
      for (let i=0; i<series.length; i+=3) {
        const part = series.slice(i,i+3);
        groups.push({label:'T'+(part[0].month/3+1), billed:part.reduce((n,s)=>n+s.billed,0)});
      }
    }
    drawChart(groups);
  }
  function update() {
    const [year,half] = $('period').value.split('-');
    const start = half === '2' ? 6 : 0;
    const end = Math.min(half === '1' ? 6 : 12, Math.max(start+1,...dates.filter(d => d.startsWith(year)).map(d => Number(d.slice(5,7)))));
    series = Array.from({length:end-start}, (_,i) => {
      const month = i+start, key = year+'-'+String(month+1).padStart(2,'0');
      const rows = devis.filter(d => d.date_devis?.startsWith(key));
      return {month, label:months[month], rows, billed:sum(ventes.filter(v => v.mois === key))};
    });
    const rows = series.flatMap(s => s.rows).sort((a,b) => b.date_devis.localeCompare(a.date_devis));
    const total = series.reduce((n,s) => n+s.billed,0);
    metrics(rows, total);
    summary.periode = {label:$('period').selectedOptions[0].textContent, total};
    writeSummary();
    quoteTable($('recent'),rows.slice(0,5));
    $('all').href = '/devis/?periode='+encodeURIComponent($('period').value);
    plot();
  }
  $('period').onchange = update;
  $('group').onchange = plot;
  update();
  new ResizeObserver(plot).observe($('chart'));
}

const shortDate = value => new Date(value + 'T12:00:00').toLocaleDateString('fr-FR', {day:'numeric', month:'short'});
const hoursFr = n => Number(n).toLocaleString('fr-FR', {maximumFractionDigits:1}) + ' h';
// Une ligne par alerte : un nombre, puis ce qu'il faut savoir pour agir.
const highlights = [
  ['devis_sans_reponse','orange','clock','devis à relancer','devis à relancer', a => {
    const recent = a.lignes.filter(d => d.jours_sans_reponse <= 30).length;
    return `${money(a.lignes.reduce((n,d) => n + (d.montant || 0), 0))} · ${recent} de moins de 30 jours`;
  }],
  ['devis_sans_nouvelles','orange','file','devis sans nouvelles','devis sans nouvelles', a =>
    `${money(a.lignes.reduce((n,d) => n + (d.montant || 0), 0))} · rappeler ou classer perdu`],
  ['accords_expires','red','warning','accord à renouveler','accords à renouveler', a =>
    a.lignes.map(l => l.fournisseur).join(', ')],
  ['accords_bientot_expires','orange','box','accord expire bientôt','accords expirent bientôt', a => {
    const dates = [...new Set(a.lignes.map(l => l.date_fin))];
    const names = a.lignes.map(l => l.fournisseur);
    return (dates.length === 1 ? `Le ${shortDate(dates[0])} : ` : '') + names.slice(0,3).join(', ') + (names.length > 3 ? '…' : '');
  }],
  ['poses_depassees','blue','calendar','pose en dépassement','poses en dépassement', a => {
    const extra = a.lignes.reduce((n,p) => n + (p.heures_reelles - p.heures_prevues), 0);
    return `+${hoursFr(extra)} de plus que prévu`;
  }],
  ['ecritures_compta_anomalies','purple','receipt','écriture à corriger','écritures à corriger', a => {
    const kinds = {};
    for (const l of a.lignes) kinds[l.anomalie] = (kinds[l.anomalie] || 0) + 1;
    return Object.entries(kinds).map(([k,n]) => `${n} ${k}`).join(' · ');
  }]
];
document.addEventListener('alerts', ({detail:{items,error}}) => {
  if (error) { $('watchlist').textContent = error.message; return; }
  summary.alertes = items;
  writeSummary();
  $('watchlist').innerHTML = highlights.map(([code,color,name,one,many,subtitle]) => {
    const item = items.find(a => a.code === code);
    if (!item?.nombre) return '';
    return `<a class="watch-item ${color}" href="/alertes/#${code}"><span class="tile">${icon(name,19)}</span>
      <span><strong>${item.nombre} ${item.nombre === 1 ? one : many}</strong><small>${esc(subtitle(item))}</small></span>${icon('right',16)}</a>`;
  }).join('') || '<p>Aucune alerte en cours.</p>';
});
loadAlerts();
dashboard().then(setup).catch(error => {
  $('error').hidden = false;
  $('error').textContent = error.message;
  $('period').parentNode.hidden = $('group').parentNode.hidden = true;
  $('chart').textContent = 'Données indisponibles';
});
