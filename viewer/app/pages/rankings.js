// РЕЙТИНГИ: Forbes-список богатейших и 30+ рейтингов жителей и бизнесов (порт из stats.js).
import { esc, nf, nd, clamp, ls, ruDate, plural } from '../core/util.js';
import { R } from '../core/store.js';
import { avatar } from '../core/dict.js';
import { pageHead, emptyState, errorBox, skeletonRows, createPage } from '../ui/kit.js';
import { icon } from '../ui/icons.js';
import { api } from '../core/api.js';
import { openResident } from '../core/router.js';

const GROUPS = [
  ['Деньги и капитал', ['net_worth', 'cash', 'income_total', 'spent_total', 'wage', 'investors', 'founders', 'job_creators']],
  ['Деньги и банк', ['deposits', 'loans', 'debt']],
  ['Соцсеть', ['followers', 'likes', 'posts', 'messages', 'popular', 'friends']],
  ['Путешествия и язык', ['trips', 'polyglots', 'paperwork']],
  ['Образование и характер', ['education', 'skill', 'appearance', 'mood_top', 'mood_low', 'openness', 'conscientiousness', 'extraversion', 'agreeableness', 'neuroticism']],
  ['Семья и здоровье', ['children', 'health', 'fitness', 'sick', 'oldest', 'youngest']],
  ['Закон', ['offenders']],
  ['Культура', ['creators']],
];
const LOVE_TITLE = 'Отношения и близость';
const SECTIONS = [['people', 'Люди', 'people'], ['love', 'Отношения', 'love'], ['biz', 'Бизнесы', 'business']];
const FB_COL = [['налич', '#6fa8e0', 'наличные'], ['бизнес', '#e7b552', 'бизнес'], ['доли', '#b58ce6', 'доли'], ['жиль', '#49c68f', 'жильё']];
const S = ls.get('rankState', { list: 'net_worth', limit: 30 });
const LOVE_HINT = {
  love_total: 'Только счётчик: движок не описывает ничего, кроме факта и даты.',
};
const MARITAL = /^(не в отношениях|в отношениях|в браке|в разводе|вдова\/вдовец)$/;
const STATUS_CLS = s => (s === 'в браке' ? 'gold' : s === 'в отношениях' ? 'love' : /разв|вдов/.test(s) ? 'neg' : '');
const statusChip = t => `<span class="chip ${STATUS_CLS(t)}">${esc(t)}</span>`;
let namesIdx = null, namesFor = null;
function byName(name) {
  const w = R.world.value;
  if (!w) return [];
  if (namesFor !== w) { namesIdx = new Map(); for (const r of w.residents) { const a = namesIdx.get(r.name); if (a) a.push(r.id); else namesIdx.set(r.name, [r.id]); } namesFor = w; }
  return namesIdx.get(name) || [];
}
/** кликабельное имя партнёра; при совпадении имён у нескольких жителей id уточняется по досье */
function personChip(name, { of = null, size = 22 } = {}) {
  const ids = byName(name);
  const attr = ids.length === 1 ? `data-r="${ids[0]}"` : of != null ? `data-pof="${of}" data-pname="${esc(name)}"` : '';
  return `<button class="chip ent person" ${attr}>${avatar(name, size)}<span class="ellipsis">${esc(name)}</span></button>`;
}
const daysLabel = d => (d >= 365 ? `≈ ${nd(d / 365.25, 1)} ${plural(Math.round(d / 365.25 * 10) / 10, 'год', 'года', 'лет')}` : d >= 60 ? `≈ ${Math.round(d / 30.4)} мес.` : '');

const UNIT_PLURAL = { 'детей': ['ребёнок', 'ребёнка', 'детей'], 'приговоров': ['приговор', 'приговора', 'приговоров'], 'кредитов': ['кредит', 'кредита', 'кредитов'] };
function fmtVal(v, unit) {
  unit = unit || '';
  if (UNIT_PLURAL[unit] && Number.isInteger(v)) return `${nf(v)}<small>${plural(v, ...UNIT_PLURAL[unit])}</small>`;
  if (unit.startsWith('грн')) return `${nf(v)}<small>${esc(unit.replace('грн', '₴'))}</small>`;
  const s = unit.includes('0–1') ? nd(v, 2) : unit.includes('0–100') ? nd(v, 1) : Number.isInteger(v) ? nf(v) : nd(v, 1);
  return `${s}<small>${esc(unit)}</small>`;
}

export default function mount(host) {
  const page = createPage(host);
  let sideScroll = 0;

  function loveRow(x, L, top) {
    const w = clamp(Math.abs(x.value) / top, 0, 1) * 100;
    const cls = `rk-row love${x.place <= 3 ? ' p' + x.place : ''}`;
    const det = String(x.detail || '');
    let who, extra = '', val;
    if (L.id === 'love_couples') {
      const [a, b] = String(x.name).split(' + ');
      who = `<div class="couple">${personChip(a, { of: x.id })}<i class="heart">${icon('heart')}</i>${personChip(b, { of: x.id })}</div>`;
      extra = det.split(' · ').map((t, i) => (i === 0 ? statusChip(t) : `<span>${esc(t)}</span>`)).join('');
      val = `${nd(x.value, 0)}<small>/ 100</small>`;
    } else {
      who = `<button class="rk-name" data-r="${x.id}">${avatar(x.name, 30)}<span class="ellipsis">${esc(x.name)}</span></button>`;
      const never = /ни разу/.test(det);
      const parts = det.split(' · ').filter(Boolean);
      extra = parts.map((t, i) => {
        let m;
        if (/ни разу/.test(t)) return '';
        if (i === 0 && MARITAL.test(t)) return statusChip(t);
        if ((m = /^партнёр: (.+)$/.exec(t))) return `<span class="dim">партнёр</span>${personChip(m[1], { of: x.id, size: 18 })}`;
        if ((m = /^(не в отношениях|в отношениях|в браке|в разводе|вдова\/вдовец) с (.+)$/.exec(t))) return `${statusChip(m[1])}<span class="dim">с</span>${personChip(m[2], { of: x.id, size: 18 })}`;
        return `<span>${esc(t)}</span>`;
      }).join('');
      if (never) extra = `${MARITAL.test(parts[0] || '') ? statusChip(parts[0]) : ''}<span class="chip never">никогда за время наблюдения</span>`;
      if (L.id === 'love_dry') val = `${nf(x.value)}<small>дн.</small>${never ? '<span class="usd">с начала наблюдения</span>' : daysLabel(x.value) ? `<span class="usd">${daysLabel(x.value)}</span>` : ''}`;
      else if (L.id === 'love_longest') val = `${nf(x.value)}<small>дн.</small>${daysLabel(x.value) ? `<span class="usd">${daysLabel(x.value)}</span>` : ''}`;
      else if (L.id === 'love_rate') val = `${nd(x.value, 1)}<small>раз/мес</small>`;
      else val = fmtVal(x.value, L.unit);
    }
    return `<div class="${cls}"><div class="bg" style="--w:${w}"></div><div class="rk-pl">${x.place}</div>${who}<div class="rk-det love-det">${extra}</div><div class="rk-val">${val}</div></div>`;
  }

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
    const loves = r.love || [];
    const byId = id => r.residents.find(l => l.id === id) || loves.find(l => l.id === id) || r.businesses.find(l => l.id === id) || null;
    const secOf = id => (loves.some(l => l.id === id) ? 'love' : r.businesses.some(l => l.id === id) ? 'biz' : 'people');
    const known = new Set(GROUPS.flatMap(g => g[1]));
    const groups = GROUPS.map(([t, ids]) => [t, ids.filter(id => r.residents.some(l => l.id === id))]);
    const rest = r.residents.filter(l => !known.has(l.id)).map(l => l.id);
    if (rest.length) groups.push(['Прочее', rest]);
    const secGroups = { people: groups.slice(), love: loves.length ? [[LOVE_TITLE, loves.map(l => l.id)]] : [], biz: [['Бизнесы', r.businesses.map(l => l.id)]] };
    if (!byId(S.list)) S.list = 'net_worth';
    const sec = secOf(S.list);
    const L = byId(S.list);
    const isBiz = r.businesses.includes(L), isLove = sec === 'love', forbes = L?.id === 'net_worth';
    const rows = (L?.rows || []).filter(x => L.id !== 'children' || x.value > 0).slice(0, S.limit);
    const top = Math.max(...rows.map(x => Math.abs(x.value)), 1e-9);
    const side = secGroups[sec].filter(g => g[1].length).map(([t, ids]) => `<div class="rk-grp${t === LOVE_TITLE ? ' love' : ''}">${t === LOVE_TITLE ? icon('love') + ' ' : ''}${esc(t)}</div>` + ids.map(id => `<button class="rk-item${id === 'net_worth' ? ' gold' : ''}${id === S.list ? ' on' : ''}" data-l="${esc(id)}">${esc(byId(id)?.title || id)}</button>`).join('')).join('');
    const keep = host.querySelector('.rk-side')?.scrollTop ?? sideScroll;
    host.innerHTML = `<div class="page">
      ${pageHead('Рейтинги', `Данные на <b>${ruDate(r.date)}</b> · курс ${nd(r.usd_rate, 2)} ₴/$`, `<div class="seg rk-sec" id="rk-sec">${SECTIONS.filter(x => secGroups[x[0]].some(g => g[1].length)).map(([k, l, ic]) => `<button data-sec="${k}" class="${k === sec ? 'on' : ''}${k === 'love' ? ' love' : ''}">${icon(ic === 'love' ? 'love' : ic)}${l}</button>`).join('')}</div><label class="row dim" style="font-size:12px">Показать <select class="select" id="rk-lim" style="width:auto">${[10, 30, 50].map(n => `<option${n === S.limit ? ' selected' : ''}>${n}</option>`).join('')}</select></label>`)}
      <div class="rk-layout">
        <aside class="card rk-side" data-sec="${sec}">${side}</aside>
        <div class="card${isLove ? ' love-card' : ''}"><div class="card-h" style="padding-bottom:var(--s-3);border-bottom:1px solid var(--line)"><div><h3 style="font-size:var(--fs-xl)">${isLove ? `<span class="love-ico">${icon('love')}</span>` : ''}${esc(L?.title || '')}</h3>${L?.note ? `<div class="sub" style="margin-top:2px">${esc(L.note)}</div>` : ''}${isLove && LOVE_HINT[L.id] ? `<div class="sub" style="margin-top:2px">${esc(LOVE_HINT[L.id])}</div>` : ''}</div></div>
          ${rows.length ? rows.map(x => (isLove ? loveRow(x, L, top) : rowHtml(x, L, top, forbes, isBiz))).join('') : emptyState('rankings', 'В этом рейтинге пока никого нет', 'Он наполнится, когда в мире накопятся данные.')}
        </div></div></div>`;
    const sideEl = host.querySelector('.rk-side'); sideEl.scrollTop = keep;
    host.querySelector('#rk-sec').onclick = e => {
      const b = e.target.closest('[data-sec]'); if (!b || b.dataset.sec === sec) return;
      S.last = { ...(S.last || {}), [sec]: S.list };
      const prev = S.last[b.dataset.sec], first = secGroups[b.dataset.sec].flatMap(g => g[1])[0];
      S.list = prev && secOf(prev) === b.dataset.sec ? prev : first; ls.set('rankState', S); render(); document.getElementById('view').scrollTop = 0;
    };
    host.onclick = async e => {
      const b = e.target.closest('[data-pof]'); if (!b) return;
      e.preventDefault(); e.stopPropagation();
      try { const d = await api.resident(Number(b.dataset.pof)); const pid = d?.love?.partner?.id; if (pid != null) openResident(pid); } catch { /* досье недоступно */ }
    };
    sideEl.onclick = e => { const b = e.target.closest('[data-l]'); if (!b) return; sideScroll = sideEl.scrollTop; S.list = b.dataset.l; ls.set('rankState', S); render(); document.getElementById('view').scrollTop = 0; };
    host.querySelector('#rk-lim').onchange = e => { S.limit = Number(e.target.value); ls.set('rankState', S); render(); };
  }
  page.watch([R.rankings], render);
  R.rankings.ensure();
  return page;
}
