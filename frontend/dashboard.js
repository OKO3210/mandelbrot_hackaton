import { $, icon, escape as esc, dashboard, money, loadAlerts } from './atelier.js';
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

function spark(values, id) {
  const valid = values.map((value,i) => [i,value]).filter(([,v]) => v !== null);
  if (valid.length < 2) return '';
  const low = Math.min(...valid.map(([,v]) => v)), high = Math.max(...values);
  const points = valid.map(([i,v]) => [2 + 88*i/(values.length-1), 33-27*(v-low)/(high-low || 1)]);
  const path = curve(points);
  return `<svg class="spark" viewBox="0 0 92 44" aria-hidden="true">
    <defs><linearGradient id="${id}" x2="0" y2="1"><stop stop-color="currentColor" stop-opacity=".24"/><stop offset="1" stop-color="currentColor" stop-opacity="0"/></linearGradient></defs>
    <path d="${path} V44 H${points[0][0]} Z" fill="url(#${id})"/>
    <path d="${path}" stroke="currentColor" stroke-width="2" fill="none" stroke-linecap="round"/></svg>`;
}
function metrics(rows, total, series) {
  const pending = rows.filter(waiting), pct = rate(rows);
  const cards = [
    ['green', 'euro', 'Chiffre d’affaires', money(total), 'Total facturé', s => s.billed],
    ['blue', 'file', 'Devis émis', rows.length, money(sum(rows)) + ' au total', s => s.rows.length],
    ['orange', 'clock', 'Devis en attente', pending.length, money(sum(pending)) + ' en attente', s => s.rows.filter(waiting).length],
    ['purple', 'trend', 'Taux de signature', pct == null ? '—' : pct.toLocaleString('fr-FR',{maximumFractionDigits:1}) + ' %',
      rows.filter(signed).length + ' signés · ' + rows.filter(d => d.statut === 'perdu').length + ' perdus', s => rate(s.rows)]
  ];
  $('metrics').innerHTML = cards.map(([color,name,label,value,caption,get]) => `
    <article class="panel metric ${color}">
      <div class="metric-head"><span class="tile">${icon(name,19)}</span>${label}</div>
      <strong>${value}</strong><small>${caption}</small>${spark(series.map(get),color)}
    </article>`).join('');
}
function drawChart(series) {
  const chart = $('chart');
  const w = chart.clientWidth, h = chart.clientHeight;
  const left = 51, top = 14, bottom = h-29, right = w-18;
  const max = Math.max(1,...series.flatMap(s => [s.billed, s.signed]));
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
  chart.innerHTML = `<svg width="100%" height="100%" role="group" aria-label="Montants facturés et devis signés">
    <defs><linearGradient id="fill" x2="0" y2="1"><stop stop-color="#489b7d" stop-opacity=".26"/><stop offset="1" stop-color="#489b7d" stop-opacity=".015"/></linearGradient></defs>
    ${axes}
    <path d="${billed} V${bottom} H${x(0)}Z" fill="url(#fill)"/>
    <path d="${billed}" fill="none" stroke="#22745b" stroke-width="2.8"/>
    <path d="${curve(points('signed'))}" fill="none" stroke="#cc8b48" stroke-width="2.2" stroke-dasharray="6 5" stroke-linecap="round"/>
    ${series.map((s,i) => `<g>
      ${i % interval ? '' : `<text x="${x(i)}" y="${h-5}" text-anchor="middle">${s.label}</text>`}
      <circle cx="${x(i)}" cy="${y(s.billed)}" r="3.6" fill="white" stroke="#22745b" stroke-width="2"/>
      <rect tabindex="0" x="${boundary(i)}" width="${boundary(i+1) - boundary(i)}" y="0" height="${bottom+6}" fill="transparent"
        aria-label="${s.label}, facturé ${money(s.billed,2)}, signé ${money(s.signed,2)}"/>
    </g>`).join('')}</svg><div class="tip" hidden></div>`;
  const tip = chart.querySelector('.tip');
  chart.querySelectorAll('rect').forEach((rect,i) => {
    rect.onfocus = rect.onpointerenter = () => {
      const s = series[i];
      tip.innerHTML = `<b>${s.label}</b><br>Facturé · ${money(s.billed,2)}<br>Signé · ${money(s.signed,2)}`;
      tip.hidden = false;
      tip.style.left = Math.max(0, Math.min(w-tip.offsetWidth,x(i)-tip.offsetWidth/2))+'px';
    };
    rect.onblur = rect.onpointerleave = () => tip.hidden = true;
  });
}

function setup({devis, ventes}) {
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
        groups.push({label:'T'+(part[0].month/3+1), billed:part.reduce((n,s)=>n+s.billed,0), signed:part.reduce((n,s)=>n+s.signed,0)});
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
      return {month, label:months[month], rows, signed:sum(rows.filter(signed)), billed:sum(ventes.filter(v => v.mois === key))};
    });
    const rows = series.flatMap(s => s.rows).sort((a,b) => b.date_devis.localeCompare(a.date_devis));
    metrics(rows, series.reduce((n,s) => n+s.billed,0), series);
    quoteTable($('recent'),rows.slice(0,5));
    $('all').href = '/devis/?periode='+encodeURIComponent($('period').value);
    plot();
  }
  $('period').onchange = update;
  $('group').onchange = plot;
  update();
  new ResizeObserver(plot).observe($('chart'));
}

document.addEventListener('alerts', ({detail:{items,error}}) => {
  if (error) { $('watchlist').textContent = error.message; return; }
  const highlights = [
    ['accords_expires','red','warning','Accord à renouveler','Accords à renouveler'],
    ['devis_sans_reponse','orange','clock','Devis à relancer','Devis à relancer'],
    ['poses_depassees','blue','calendar','Pose en dépassement','Poses en dépassement'],
    ['ecritures_compta_anomalies','purple','receipt','Anomalie comptable','Anomalies comptables'],
    ['accords_bientot_expires','orange','box','Accord bientôt expiré','Accords bientôt expirés']
  ];
  $('watchlist').innerHTML = highlights.map(([code,color,name,one,many]) => {
    const item = items.find(a => a.code === code);
    if (!item?.nombre) return '';
    const subtitle = {
      accords_expires:item.lignes[0].fournisseur,
      devis_sans_reponse:item.titre.replace('Devis sans réponse depuis', 'Sans réponse depuis').replace(' ou plus', ''),
      poses_depassees:item.titre.replace('Poses dépassées', 'Écart').replace('.0 %',' %').replace('.',','),
      ecritures_compta_anomalies:'Écritures à vérifier',
      accords_bientot_expires:item.titre.replace('Accords qui expirent','Échéance')
    }[code];
    return `<a class="watch-item ${color}" href="/alertes/#${code}"><span class="tile">${icon(name,19)}</span>
      <span><strong>${item.nombre} ${(item.nombre === 1 ? one : many).toLowerCase()}</strong><small>${esc(subtitle)}</small></span>${icon('right',16)}</a>`;
  }).filter(Boolean).slice(0,4).join('') || '<p>Aucune alerte en cours.</p>';
});
loadAlerts();
dashboard().then(setup).catch(error => {
  $('error').hidden = false;
  $('error').textContent = error.message;
  $('period').parentNode.hidden = $('group').parentNode.hidden = true;
  $('chart').textContent = 'Données indisponibles';
});
