// РЕЙТИНГИ: Forbes-список богатейших и 30+ рейтингов жителей и бизнесов (порт из stats.js).
import { esc, nf, nd, clamp, ls, ruDate } from '../core/util.js';
import { R } from '../core/store.js';
import { avatar } from '../core/dict.js';
import { pageHead, emptyState, errorBox, skeletonRows, createPage } from '../ui/kit.js';

const GROUPS = [
  ['Люди · деньги', ['net_worth', 'cash', 'income_total', 'spent_total', 'wage', 'debt', 'investors', 'founders', 'job_creators']],
  ['Люди · соцсеть', ['followers', 'likes', 'posts', 'messages', 'popular', 'friends']],
  ['Люди · путешествия и язык', ['trips', 'polyglots', 'paperwork']],
  ['Люди · характер и здоровье', ['skill', 'health', 'fitness', 'appearance', 'mood_top', 'mood_low', 'oldest', 'youngest', 'openness', 'conscientiousness', 'extraversion', 'agreeableness', 'neuroticism']],
];
const FB_COL = [['налич', '#6fa8e0', 'наличные'], ['бизнес', '#e7b552', 'бизнес'], ['доли', '#b58ce6', 'доли'], ['жиль', '#49c68f', 'жильё']];
const S = ls.get('rankState', { list: 'net_worth', limit: 30 });

function fmtVal(v, unit) {
  unit = unit || '';
  if (unit.startsWith('грн')) return `${nf(v)}<small>${esc(unit.replace('грн', '₴'))}</small>`;
  const s = unit.includes('0–1') ? nd(v, 2) : unit.includes('0–100') ? nd(v, 1) : Number.isInteger(v) ? nf(v) : nd(v, 1);
  return `${s}<small>${esc(unit)}</small>`;
}

export default function mount(host) {
  const page = createPage(host);
  let sideScroll = 0;

  function rowHtml(x, L, top, forbes, isBiz) {
    const w = clamp(Math.abs(x.value) / top, 0, 1) * 100;
    const cls = `rk-row${x.place <= 3 ? ' p' + x.place : ''}${forbes ? ' fb' : ''}`;
    const name = isBiz
      ? `<button class="rk-name" data-c="${x.id}"><span class="avatar" style="--h:${(x.id * 47) % 360};--s:${forbes ? 38 : 30}px;border-radius:9px">${esc((x.name || '?')[0].toUpperCase())}</span><span class="ellipsis">${esc(x.name)}</span></button>`
      : `<button class="rk-name" data-r="${x.id}">${avatar(x.name, forbes ? 40 : 30)}<span class="ellipsis">${esc(x.name)}</span></button>`;
    if (forbes) {
      const parts = String(x.detail || '').split(' · ');
      const um = /≈\s*([\d\s.,-]+)\s*\$/.exec(parts[0] || '');
      const chips = parts.slice(1).map(p => { const m = /^(.*?)\s+(-?[\d.]+)$/.exec(p); return m ? { l: m[1], v: Number(m[2]) } : { l: p, v: NaN }; });
      const tot = chips.reduce((a, c) => a + (c.v > 0 ? c.v : 0), 0) || 1;
      const stack = chips.map(c => { const col = (FB_COL.find(f => c.l.startsWith(f[0])) || [0, '#888'])[1]; return c.v > 0 ? `<i style="flex:${c.v / tot};--c:${col}" data-tip="${esc(c.l)}: ${nf(c.v)} ₴"></i>` : ''; }).join('');
      return `<div class="${cls}"><div class="bg" style="--w:${w}"></div><div class="rk-pl">${x.place}</div>${name}
        <div><div class="fb-chips">${chips.map(c => { const col = (FB_COL.find(f => c.l.startsWith(f[0])) || [0, '#888'])[1]; return `<span><i class="dot" style="--c:${col};margin-right:4px"></i>${esc(c.l)}<b>${isNaN(c.v) ? '' : nf(c.v)}</b></span>`; }).join('')}</div><div class="stackbar" style="height:6px">${stack}</div></div>
        <div class="rk-val">${nf(x.value)}<small>₴</small>${um ? `<span class="usd">≈ ${esc(um[1].trim().replace(/\s+/g, ' '))} $</span>` : ''}</div></div>`;
    }
    return `<div class="${cls}"><div class="bg" style="--w:${w}"></div><div class="rk-pl">${x.place}</div>${name}<div class="rk-det">${esc(x.detail || '')}</div><div class="rk-val">${fmtVal(x.value, L.unit)}</div></div>`;
  }

  function render() {
    const r = R.rankings.value;
    if (!r) { host.innerHTML = `<div class="page">${pageHead('Рейтинги', 'Загружаю…')}${R.rankings.error ? errorBox(R.rankings, 'рейтинги') : skeletonRows(10)}</div>`; return; }
    const byId = id => r.residents.find(l => l.id === id) || r.businesses.find(l => l.id === id) || null;
    const known = new Set(GROUPS.flatMap(g => g[1]));
    const groups = GROUPS.map(([t, ids]) => [t, ids.filter(id => r.residents.some(l => l.id === id))]);
    const rest = r.residents.filter(l => !known.has(l.id)).map(l => l.id);
    if (rest.length) groups.push(['Люди · прочее', rest]);
    groups.push(['Бизнесы', r.businesses.map(l => l.id)]);
    if (!byId(S.list)) S.list = 'net_worth';
    const L = byId(S.list);
    const isBiz = r.businesses.includes(L), forbes = L?.id === 'net_worth';
    const rows = (L?.rows || []).slice(0, S.limit);
    const top = Math.max(...rows.map(x => Math.abs(x.value)), 1e-9);
    const side = groups.filter(g => g[1].length).map(([t, ids]) => `<div class="rk-grp">${esc(t)}</div>` + ids.map(id => `<button class="rk-item${id === 'net_worth' ? ' gold' : ''}${id === S.list ? ' on' : ''}" data-l="${esc(id)}">${esc(byId(id)?.title || id)}</button>`).join('')).join('');
    const keep = host.querySelector('.rk-side')?.scrollTop ?? sideScroll;
    host.innerHTML = `<div class="page">
      ${pageHead('Рейтинги', `Данные на <b>${ruDate(r.date)}</b> · курс ${nd(r.usd_rate, 2)} ₴/$`, `<label class="row dim" style="font-size:12px">Показать <select class="select" id="rk-lim" style="width:auto">${[10, 30, 50].map(n => `<option${n === S.limit ? ' selected' : ''}>${n}</option>`).join('')}</select></label>`)}
      <div class="rk-layout">
        <aside class="card rk-side">${side}</aside>
        <div class="card"><div class="card-h" style="padding-bottom:var(--s-3);border-bottom:1px solid var(--line)"><div><h3 style="font-size:var(--fs-xl)">${esc(L?.title || '')}</h3>${L?.note ? `<div class="sub" style="margin-top:2px">${esc(L.note)}</div>` : ''}</div></div>
          ${rows.length ? rows.map(x => rowHtml(x, L, top, forbes, isBiz)).join('') : emptyState('rankings', 'В этом рейтинге пока никого нет', 'Он наполнится, когда в мире накопятся данные.')}
        </div></div></div>`;
    const sideEl = host.querySelector('.rk-side'); sideEl.scrollTop = keep;
    sideEl.onclick = e => { const b = e.target.closest('[data-l]'); if (!b) return; sideScroll = sideEl.scrollTop; S.list = b.dataset.l; ls.set('rankState', S); render(); document.getElementById('view').scrollTop = 0; };
    host.querySelector('#rk-lim').onchange = e => { S.limit = Number(e.target.value); ls.set('rankState', S); render(); };
  }
  page.watch([R.rankings], render);
  R.rankings.ensure();
  return page;
}
