// AI World — social life & business layer for both viewers (index.html / real.html).
// Self-contained: owns the right-hand "Соцсеть" panel (feed / conversations / businesses),
// the event-to-Russian ticker sentences, and the resident-card extras.
//
//   import { Social } from './social.js';
//   Social.init({ onOpenResident: id => ..., button: el, moodMax: 1|100 });
//   Social.setWorld(world);          // on every /api/world snapshot
//   Social.ingest(events, live);     // on every batch of events (REST or WS)
//   Social.describe(ev)              // -> [{text,color,subject}] ticker lines for social/business events
//   Social.cardExtras(id)            // HTML for the resident card, then Social.bindCard(rootEl)

const API = location.origin;

/* ------------------------------------------------------------------ helpers */
const esc = s => String(s ?? '').replace(/[&<>"]/g, c => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;' }[c]));
const nf = n => Math.round(n).toLocaleString('ru-RU');
const grn = n => `${nf(n)} грн`;
const clamp = (v, a = 0, b = 1) => Math.max(a, Math.min(b, v));
const median = a => { if (!a.length) return 0; const s = [...a].sort((x, y) => x - y), m = s.length >> 1; return s.length % 2 ? s[m] : (s[m - 1] + s[m]) / 2; };
const short = (s, n) => { s = String(s ?? '').replace(/\s+/g, ' ').trim(); return s.length > n ? s.slice(0, n - 1).trimEnd() + '…' : s; };
function plural(n, one, few, many) {
  const a = Math.abs(n) % 100, b = a % 10;
  if (a > 10 && a < 20) return many;
  if (b > 1 && b < 5) return few;
  return b === 1 ? one : many;
}
const cnt = (n, one, few, many) => `${nf(n)} ${plural(Math.round(n), one, few, many)}`;
const MON = ['янв', 'фев', 'мар', 'апр', 'мая', 'июн', 'июл', 'авг', 'сен', 'окт', 'ноя', 'дек'];
function when(d) { // "2020-06-30 17:24" | "2020-06-30"
  if (!d) return '';
  const m = /^(\d{4})-(\d\d)-(\d\d)(?:[ T](\d\d:\d\d))?/.exec(d);
  if (!m) return String(d);
  return `${+m[3]} ${MON[+m[2] - 1]}${m[4] ? ' · ' + m[4] : ''}`;
}
const money = minor => grn(minor / 100);
function whenY(d) { const m = /^(\d{4})-(\d\d)-(\d\d)/.exec(d || ''); return m ? `${+m[3]} ${MON[+m[2] - 1]} ${m[1]}` : ''; }
function delay(min) { if (min < 1) return 'сразу'; if (min < 90) return `через ${Math.round(min)} мин`; const h = min / 60; return h < 36 ? `через ${Math.round(h)} ч` : `через ${Math.round(h / 24)} дн`; }

/* kind labels + neon colours per archetype */
export const KINDS = {
  local_service: { ru: 'Услуги', low: 'услуги', c: '#7aa7ff' },
  food_venue: { ru: 'Кафе/еда', low: 'кафе/еда', c: '#ffb347' },
  retail_shop: { ru: 'Магазин', low: 'магазин', c: '#ff7ab0' },
  online_store: { ru: 'Онлайн-магазин', low: 'онлайн-магазин', c: '#b08bff' },
  software_startup: { ru: 'IT-стартап', low: 'IT-стартап', c: '#4de1a6' },
  consulting: { ru: 'Консалтинг', low: 'консалтинг', c: '#8fe3ff' },
  manufacturing: { ru: 'Производство', low: 'производство', c: '#ff8a5c' },
  real_estate: { ru: 'Недвижимость', low: 'недвижимость', c: '#e6d36a' },
  education: { ru: 'Образование', low: 'образование', c: '#5cd6ff' },
  agency: { ru: 'Агентство', low: 'агентство', c: '#ff5fd2' },
  creative_studio: { ru: 'Студия', low: 'студия', c: '#c9ff6a' },
  other: { ru: 'Другое', low: 'другое', c: '#9aa6d6' },
};
export const kindOf = a => KINDS[a] || KINDS.other;
const REASONS = { 'the owner gave up under market pressure': 'владелец сдался под давлением рынка', 'ran out of money': 'закончились деньги' };
const reasonRu = r => REASONS[r] || r || 'причина не указана';
const DISTRICTS_RU = { pecherskyi: 'Печерский', shevchenkivskyi: 'Шевченковский', podilskyi: 'Подольский', holosiivskyi: 'Голосеевский', solomianskyi: 'Соломенский', obolonskyi: 'Оболонский', dniprovskyi: 'Днепровский', darnytskyi: 'Дарницкий', sviatoshynskyi: 'Святошинский', desnianskyi: 'Деснянский' };
const distRu = id => DISTRICTS_RU[id] || id || '—';

/* ------------------------------------------------------------------ store */
const st = {
  world: null, byId: new Map(), biz: new Map(), bizNames: new Map(),
  posts: new Map(),          // id -> post
  msgs: [],                  // ascending by seq
  wakes: [],                 // reflected(reason=message)
  monthly: new Map(),        // bizId -> [{t,date,rev,profit}]
  closed: new Map(),         // bizId -> {reason,date}
  income: new Map(),         // resId -> {amount,followers,date}
  seen: new Set(),
  nowMin: 0, dirty: true, threads: [], threadMap: new Map(), unseen: 0, historyDone: false, historyPages: 0,
};
const opts = { onOpenResident: () => {}, moodMax: 1, onOpenBusiness: null, onChange: null };
const ui = { open: false, tab: 'feed', thread: null, threadRes: null, showClosed: true, freshPosts: new Set(), firstFeed: true, bizFocus: null, feedFilter: null, onlyViral: false };

export function setWorld(w) {
  st.world = w;
  st.byId = new Map((w.residents || []).map(r => [r.id, r]));
  st.biz = new Map((w.businesses || []).map(b => [b.id, b]));
  for (const b of w.businesses || []) st.bizNames.set(b.id, b.name);
  if (typeof w.now_minutes === 'number') st.nowMin = Math.max(st.nowMin, w.now_minutes);
  for (const p of w.posts || []) {
    const cur = st.posts.get(p.id) || {};
    st.posts.set(p.id, { newFollowers: 0, ...cur, ...p, likes: Math.max(p.likes || 0, cur.likes || 0), comments: Math.max(p.comments || 0, cur.comments || 0) });
  }
  st.dirty = true; scheduleRender();
}

const resName = id => st.byId.get(id)?.name || [...st.posts.values()].find(p => p.author === id)?.author_name || `№${id}`;
const firstName = id => resName(id).split(' ')[0];
const isF = id => /^(f|ж|female)/i.test(String(st.byId.get(id)?.sex || ''));
const vb = (id, m, f) => (isF(id) ? f : m);
const bizName = id => st.bizNames.get(id) || st.biz.get(id)?.name || `бизнес №${id}`;

export function ingest(events, live = false) {
  let added = 0;
  for (const ev of events || []) {
    if (st.seen.has(ev.seq)) continue;
    st.seen.add(ev.seq);
    const p = ev.payload || {};
    if (typeof ev.t === 'number') st.nowMin = Math.max(st.nowMin, ev.t);
    switch (ev.kind) {
      case 'action_resolved':
        for (const a of p.actions || []) for (const [rid, ef] of a.effects || []) {
          if (ef.type === 'message') { st.msgs.push({ seq: ev.seq, t: ev.t, date: ev.date, from: rid, to: ef.to, text: ef.text, woke: null }); added++; if (live) st.unseen++; }
          else if (ef.type === 'post') {
            const cur = st.posts.get(ef.id) || {};
            st.posts.set(ef.id, { ...cur, id: ef.id, author: rid, author_name: cur.author_name || null, text: ef.text, topic: ef.topic, likes: Math.max(ef.likes || 0, cur.likes || 0), comments: Math.max(ef.comments || 0, cur.comments || 0), newFollowers: ef.new_followers || 0, date: cur.date || (ev.date || '').slice(0, 10), when: ev.date, seq: ev.seq });
            if (live) { ui.freshPosts.add(ef.id); st.unseen++; }
            added++;
          } else if (ef.type === 'found_business') { st.bizNames.set(ef.id, ef.name); added++; if (live) st.unseen++; }
        }
        break;
      case 'reflected': if (p.reason === 'message') { st.wakes.push({ seq: ev.seq, t: ev.t, id: p.id ?? ev.subject, thought: p.thought }); added++; } break;
      case 'business_monthly': {
        const a = st.monthly.get(p.id) || []; a.push({ t: ev.t, date: ev.date, rev: p.revenue_minor / 100, profit: p.profit_minor / 100 }); a.sort((x, y) => x.t - y.t); st.monthly.set(p.id, a); added++; break;
      }
      case 'business_closed': st.closed.set(p.id, { reason: p.reason, date: (ev.date || '').slice(0, 10) }); if (live) st.unseen++; added++; break;
      case 'creator_income': st.income.set(p.id ?? ev.subject, { amount: p.amount_minor / 100, followers: p.followers, date: ev.date }); added++; break;
      default:
    }
  }
  if (st.msgs.length > 2500) st.msgs.splice(0, st.msgs.length - 2500);
  if (st.wakes.length > 4000) st.wakes.splice(0, st.wakes.length - 4000);
  if (added) { st.dirty = true; scheduleRender(); updateBadge(); scheduleNotify(); }
}

/* derive threads (pairs of residents) + "woke the recipient" flags */
function derive() {
  if (!st.dirty) return;
  st.dirty = false;
  st.msgs.sort((a, b) => a.seq - b.seq);
  st.wakes.sort((a, b) => a.seq - b.seq);
  for (const m of st.msgs) m.woke = null;
  const lastTo = new Map(); let wi = 0;
  const flush = seq => {
    while (wi < st.wakes.length && st.wakes[wi].seq < seq) {
      const w = st.wakes[wi++], m = lastTo.get(w.id);
      if (m && !m.woke && w.t - m.t <= 2 * 1440) m.woke = w;
    }
  };
  for (const m of st.msgs) { flush(m.seq); lastTo.set(m.to, m); }
  flush(Infinity);
  const map = new Map();
  for (const m of st.msgs) {
    const key = m.from < m.to ? `${m.from}-${m.to}` : `${m.to}-${m.from}`;
    let th = map.get(key);
    if (!th) { th = { key, a: m.from, b: m.to, msgs: [], wakes: 0 }; map.set(key, th); }
    th.msgs.push(m); if (m.woke) th.wakes++;
  }
  st.threadMap = map;
  st.threads = [...map.values()].sort((x, y) => y.msgs[y.msgs.length - 1].seq - x.msgs[x.msgs.length - 1].seq);
}

/* ------------------------------------------------------------------ public queries (3D page etc.) */
export const businesses = () => [...st.biz.values()];
/** Conversations active in the last `windowMin` sim-minutes (latest message per pair). */
export function activePairs(windowMin = 360, max = 24) {
  derive();
  const out = [];
  for (const th of st.threads) {
    const m = th.msgs[th.msgs.length - 1];
    const age = st.nowMin - m.t;
    if (age > windowMin) break; // threads are ordered by recency
    out.push({ a: m.from, b: m.to, t: m.t, age, n: th.msgs.length });
    if (out.length >= max) break;
  }
  return out;
}
export function recentPairs(max = 8) {
  derive();
  return st.threads.slice(0, max).map(th => { const m = th.msgs[th.msgs.length - 1]; return { a: m.from, b: m.to, t: m.t, age: st.nowMin - m.t, n: th.msgs.length }; });
}
export const simNow = () => st.nowMin;

/* ------------------------------------------------------------------ ticker sentences */
function effText(ev, a, actions) {
  const out = [];
  const effs = a.effects || [];
  for (const [rid, ef] of effs) {
    const who = firstName(rid);
    switch (ef.type) {
      case 'message': out.push({ text: `${who} → ${firstName(ef.to)}: «${short(ef.text, 90)}»`, color: '#4de1a6', subject: rid }); break;
      case 'post': {
        const bits = [];
        if (ef.likes) bits.push(cnt(ef.likes, 'лайк', 'лайка', 'лайков'));
        if (ef.new_followers) bits.push(`+${cnt(ef.new_followers, 'подписчик', 'подписчика', 'подписчиков')}`);
        out.push({ text: `${who} ${vb(rid, 'опубликовал', 'опубликовала')} пост: «${short(ef.text, 80)}»${bits.length ? ` (${bits.join(', ')})` : ''}`, color: '#ffb347', subject: rid });
        break;
      }
      case 'follow': out.push({ text: `${who} ${vb(rid, 'подписался', 'подписалась')} на ${firstName(ef.target)}`, color: '#8fe3ff', subject: rid }); break;
      case 'found_business': {
        st.bizNames.set(ef.id, ef.name);
        out.push({ text: `${who} ${vb(rid, 'основал', 'основала')} бизнес «${ef.name}» (${kindOf(ef.archetype).low}${ef.capital_minor ? `, капитал ${money(ef.capital_minor)}` : ''})`, color: '#4de1a6', subject: rid });
        break;
      }
      case 'employ': out.push({ text: `${who} ${vb(rid, 'устроился', 'устроилась')} в «${bizName(ef.business)}»${ef.wage_minor ? ` (${money(ef.wage_minor)} в месяц)` : ''}`, color: '#7aa7ff', subject: rid }); break;
      case 'stake': {
        const cash = effs.find(([, e]) => e.type === 'business_cash' && e.id === ef.business);
        out.push({ text: `${who} ${vb(rid, 'вложил', 'вложила')} ${cash ? money(cash[1].amount) + ' ' : ''}в «${bizName(ef.business)}» (доля ${(ef.pct * 100).toFixed(1).replace('.', ',')}%)`, color: '#ffb347', subject: rid });
        break;
      }
      case 'funding_ask':
        if (a.primitive?.kind === 'seek_funding') out.push({ text: `${who} ${vb(rid, 'ищет', 'ищет')} инвестора для «${bizName(ef.id)}»: ${money(ef.amount_minor)} за ${Math.round((ef.equity_pct <= 1 ? ef.equity_pct * 100 : ef.equity_pct))}%`, color: '#ffb347', subject: rid });
        break;
      case 'close_biz': out.push({ text: `${who} ${vb(rid, 'закрыл', 'закрыла')} бизнес «${bizName(ef.id ?? ef.business)}»`, color: '#ff5470', subject: rid }); break;
      default:
    }
  }
  return out;
}
export function describe(ev) {
  const p = ev.payload || {};
  if (ev.kind === 'action_resolved') {
    const out = [];
    for (const a of p.actions || []) if (a.ok !== false) out.push(...effText(ev, a));
    return out;
  }
  if (ev.kind === 'business_closed') return [{ text: `Бизнес «${bizName(p.id)}» закрылся: ${reasonRu(p.reason)}`, color: '#ff5470', subject: null }];
  if (ev.kind === 'creator_income') {
    const id = p.id ?? ev.subject;
    return [{ text: `${firstName(id)} ${vb(id, 'заработал', 'заработала')} ${money(p.amount_minor)} на блоге${p.followers ? ` (${cnt(p.followers, 'подписчик', 'подписчика', 'подписчиков')})` : ''}`, color: '#ffb347', subject: id }];
  }
  return [];
}
/** true when this action produced any social/business ticker lines */
export const describeAction = (ev, a) => (a.ok === false ? [] : effText(ev, a));

/* ------------------------------------------------------------------ avatars & icons */
function moodHue(id) {
  const r = st.byId.get(id); const m = r?.body?.mood;
  if (m == null) return (id * 47) % 360;
  const v = clamp(m / opts.moodMax);
  return Math.round(8 + v * 150);
}
const av = (id, size = 34) => {
  const h = moodHue(id), n = resName(id), ch = (n.match(/\p{L}/u) || ['?'])[0].toUpperCase();
  return `<i class="sx-av" style="--h:${h};--s:${size}px">${esc(ch)}</i>`;
};
const IC = {
  heart: '<svg viewBox="0 0 16 16" width="13" height="13"><path d="M8 13.6 2.6 8.3a3.3 3.3 0 0 1 4.7-4.6L8 4.4l.7-.7a3.3 3.3 0 0 1 4.7 4.6z" fill="currentColor"/></svg>',
  chat: '<svg viewBox="0 0 16 16" width="13" height="13"><path d="M2.5 3h11a1 1 0 0 1 1 1v6.2a1 1 0 0 1-1 1H8l-3 2.4v-2.4H2.5a1 1 0 0 1-1-1V4a1 1 0 0 1 1-1z" fill="currentColor"/></svg>',
  user: '<svg viewBox="0 0 16 16" width="13" height="13"><circle cx="6.5" cy="5" r="2.6" fill="currentColor"/><path d="M1.5 13.5c0-3 2.2-4.6 5-4.6s5 1.6 5 4.6z" fill="currentColor"/><path d="M13 3.5v4M11 5.5h4" stroke="currentColor" stroke-width="1.4" stroke-linecap="round"/></svg>',
  bolt: '<svg viewBox="0 0 16 16" width="11" height="11"><path d="M9 1 3 9h4l-1 6 6-8H8z" fill="currentColor"/></svg>',
  pin: '<svg viewBox="0 0 16 16" width="12" height="12"><path d="M8 1.5a4.5 4.5 0 0 0-4.5 4.5c0 3.2 4.5 8.5 4.5 8.5S12.5 9.2 12.5 6A4.5 4.5 0 0 0 8 1.5zm0 6.2A1.7 1.7 0 1 1 8 4.3a1.7 1.7 0 0 1 0 3.4z" fill="currentColor"/></svg>',
};

/* ------------------------------------------------------------------ panel DOM */
let root, bodyEl, tabsEl, titleCnt;
function build() {
  const css = document.createElement('link'); css.rel = 'stylesheet'; css.href = new URL('./social.css', import.meta.url).href; document.head.appendChild(css);
  root = document.createElement('aside'); root.className = 'sx-panel'; root.setAttribute('aria-label', 'Соцсеть');
  root.innerHTML = `
    <div class="sx-head">
      <div class="sx-title"><span class="sx-kicker">AI World</span><h2>Соцсеть и бизнес</h2></div>
      <button class="sx-close" aria-label="Закрыть">✕</button>
    </div>
    <div class="sx-tabs" role="tablist">
      <button role="tab" data-tab="feed">Соцсеть<em></em></button>
      <button role="tab" data-tab="chats">Переписки<em></em></button>
      <button role="tab" data-tab="biz">Бизнес<em></em></button>
    </div>
    <div class="sx-body" id="sx-body"></div>`;
  document.body.appendChild(root);
  bodyEl = root.querySelector('.sx-body'); tabsEl = root.querySelector('.sx-tabs');
  root.querySelector('.sx-close').onclick = () => close();
  tabsEl.addEventListener('click', e => { const b = e.target.closest('[data-tab]'); if (b) setTab(b.dataset.tab); });
  bodyEl.addEventListener('click', onBodyClick);
  bodyEl.addEventListener('change', e => { if (e.target.id === 'sx-resel') { ui.threadRes = e.target.value ? Number(e.target.value) : null; render(); bodyEl.scrollTop = 0; } });
}
function onBodyClick(e) {
  const t = e.target.closest('[data-act]'); if (!t) return;
  const [act, arg] = t.dataset.act.split(':'), id = Number(arg);
  if (act === 'res') opts.onOpenResident(id);
  else if (act === 'thread') { ui.thread = arg; render(); bodyEl.scrollTop = 1e9; }
  else if (act === 'back') { ui.thread = null; render(); }
  else if (act === 'closed') { ui.showClosed = !ui.showClosed; render(); }
  else if (act === 'bizres') opts.onOpenResident(id);
  else if (act === 'resfeed') { ui.feedFilter = id; render(); }
  else if (act === 'clearfeed') { ui.feedFilter = null; render(); }
  else if (act === 'viral') { ui.onlyViral = !ui.onlyViral; render(); }
}

function setBadge() {
  const [f, c, b] = tabsEl.querySelectorAll('em');
  f.textContent = st.posts.size ? Math.min(st.posts.size, 99) + (st.posts.size > 99 ? '+' : '') : '';
  c.textContent = st.threads.length ? Math.min(st.threads.length, 99) + (st.threads.length > 99 ? '+' : '') : '';
  const open = [...st.biz.values()].filter(x => x.open).length; b.textContent = open || '';
}

export function setTab(tab) {
  ui.tab = tab; if (tab !== 'chats') { ui.thread = null; } render(); bodyEl.scrollTop = 0;
}
export function open(tab, arg) {
  if (!root) return;
  if (tab) { ui.tab = tab; ui.thread = null; }
  if (tab === 'chats' && arg != null) { ui.threadRes = arg; }
  if (tab === 'feed' && arg != null) { ui.feedFilter = arg; }
  ui.open = true; root.classList.add('open'); document.body.classList.add('soc-open');
  st.unseen = 0; updateBadge(); render(); btn?.setAttribute('aria-pressed', 'true');
}
export function close() {
  ui.open = false; root.classList.remove('open'); document.body.classList.remove('soc-open'); btn?.setAttribute('aria-pressed', 'false');
}
export const toggle = () => (ui.open ? close() : open());
export function openBusiness(id) {
  ui.tab = 'biz'; ui.bizFocus = id; open('biz');
  requestAnimationFrame(() => { const el = bodyEl.querySelector(`[data-biz="${id}"]`); if (el) { el.scrollIntoView({ block: 'center', behavior: 'smooth' }); el.classList.add('flash'); } });
}
let btn;
function updateBadge() {
  if (!btn) return;
  let b = btn.querySelector('.sx-dot');
  if (!b) { b = document.createElement('i'); b.className = 'sx-dot'; btn.appendChild(b); }
  b.textContent = st.unseen > 0 && !ui.open ? Math.min(st.unseen, 99) : '';
  b.hidden = !(st.unseen > 0 && !ui.open);
}

let nt = 0;
function scheduleNotify() { if (nt || !opts.onChange) return; nt = setTimeout(() => { nt = 0; derive(); opts.onChange(); }, 600); }
let rt = 0;
function scheduleRender() { if (!ui.open || rt) return; rt = setTimeout(() => { rt = 0; render(); }, 300); }

/* ------------------------------------------------------------------ renderers */
function render() {
  if (!root) return;
  derive(); setBadge();
  tabsEl.querySelectorAll('[data-tab]').forEach(b => { b.classList.toggle('on', b.dataset.tab === ui.tab); b.setAttribute('aria-selected', String(b.dataset.tab === ui.tab)); });
  if (!ui.open) return;
  const top = bodyEl.scrollTop;
  bodyEl.innerHTML = ui.tab === 'feed' ? renderFeed() : ui.tab === 'chats' ? renderChats() : renderBiz();
  bodyEl.scrollTop = top;
  if (ui.tab === 'chats' && ui.thread) { /* keep reading position at the end when a thread is opened */ }
  ui.freshPosts.clear(); ui.firstFeed = false;
}

/* ---- feed */
function authorStats() {
  const m = new Map();
  for (const p of st.posts.values()) { const a = m.get(p.author) || []; a.push(p.likes || 0); m.set(p.author, a); }
  return m;
}
function isViral(p, by, glob) {
  if ((p.likes || 0) < 8) return false;
  const others = (by.get(p.author) || []).slice(); const i = others.indexOf(p.likes); if (i >= 0) others.splice(i, 1);
  const base = others.length >= 2 ? median(others) : glob;
  return p.likes >= 4 * (base + 1);
}
function renderFeed() {
  const by = authorStats(), glob = median([...st.posts.values()].map(p => p.likes || 0));
  let list = [...st.posts.values()].sort((a, b) => b.id - a.id);
  if (ui.feedFilter != null) list = list.filter(p => p.author === ui.feedFilter);
  const viral = list.filter(p => isViral(p, by, glob)).length;
  if (ui.onlyViral) list = list.filter(p => isViral(p, by, glob));
  const bloggers = [...st.byId.values()].filter(r => r.alive !== false && (r.followers || 0) > 0).sort((a, b) => b.followers - a.followers).slice(0, 7);
  const totalFollowers = [...st.byId.values()].reduce((s, r) => s + (r.followers || 0), 0);
  let h = `<section class="sx-strip"><div class="sx-strip-h"><span>Блогеры</span><small>${cnt(totalFollowers, 'подписчик', 'подписчика', 'подписчиков')} всего</small></div><div class="sx-chips">`;
  h += bloggers.map((r, i) => `<button class="sx-chip" data-act="res:${r.id}" title="${esc(r.name)}">${av(r.id, 26)}<span><b>${esc(r.name.split(' ')[0])}</b><small>${i === 0 ? '★ ' : ''}${nf(r.followers)}</small></span></button>`).join('');
  h += `</div></section>`;
  if (ui.feedFilter != null) h += `<div class="sx-filter">Посты: <b>${esc(resName(ui.feedFilter))}</b><button data-act="clearfeed:0">показать всех ✕</button></div>`;
  h += `<div class="sx-sub"><span>Лента · ${cnt(list.length, 'пост', 'поста', 'постов')}</span>${viral ? `<button class="sx-hotbtn${ui.onlyViral ? ' on' : ''}" data-act="viral:0" title="показать только вирусные посты">🔥 ${viral} ${plural(viral, 'вирусный', 'вирусных', 'вирусных')}${ui.onlyViral ? ' ✕' : ''}</button>` : ''}</div>`;
  if (!list.length) return h + `<div class="sx-empty"><b>Пока тихо</b>Здесь появятся посты жителей, как только они начнут публиковать.</div>`;
  h += list.slice(0, 80).map(p => {
    const r = st.byId.get(p.author), vir = isViral(p, by, glob), name = p.author_name || resName(p.author);
    return `<article class="sx-post${vir ? ' viral' : ''}${ui.freshPosts.has(p.id) && !ui.firstFeed ? ' fresh' : ''}">
      <div class="sx-post-h">${av(p.author, 36)}
        <div class="sx-who"><button class="sx-name" data-act="res:${p.author}">${esc(name)}</button><small>${r ? nf(r.followers || 0) + ' ' + plural(r.followers || 0, 'подписчик', 'подписчика', 'подписчиков') : ''}${p.topic ? ` · <span class="sx-topic">#${esc(p.topic.replace(/\s+/g, '_'))}</span>` : ''}</small></div>
        <time>${esc(when(p.when || p.date))}</time></div>
      <p class="sx-text">${esc(p.text)}</p>
      <div class="sx-metrics"><span class="m-like">${IC.heart}${nf(p.likes || 0)}</span><span class="m-com">${IC.chat}${nf(p.comments || 0)}</span>${p.newFollowers ? `<span class="m-fol">${IC.user}+${nf(p.newFollowers)}</span>` : ''}${vir ? '<span class="sx-viral">🔥 вирусный</span>' : ''}</div>
    </article>`;
  }).join('');
  return h;
}

/* ---- conversations */
function threadsOf(id) { return st.threads.filter(t => t.a === id || t.b === id); }
function renderChats() {
  if (ui.thread) { const th = st.threadMap.get(ui.thread); if (th) return renderThread(th); ui.thread = null; }
  const pool = ui.threadRes != null ? threadsOf(ui.threadRes) : st.threads;
  const counts = new Map(); for (const m of st.msgs) { counts.set(m.from, (counts.get(m.from) || 0) + 1); counts.set(m.to, (counts.get(m.to) || 0) + 1); }
  const people = [...counts.keys()].sort((a, b) => resName(a).localeCompare(resName(b), 'ru'));
  const woke = st.msgs.filter(m => m.woke).length;
  let h = `<div class="sx-toolbar"><label class="sx-sel"><span>Житель</span><select id="sx-resel"><option value="">Все переписки · ${st.threads.length}</option>${people.map(id => `<option value="${id}"${ui.threadRes === id ? ' selected' : ''}>${esc(resName(id))} · ${counts.get(id)}</option>`).join('')}</select></label></div>`;
  h += `<div class="sx-sub"><span>${cnt(pool.length, 'диалог', 'диалога', 'диалогов')}</span><span class="wk" title="доля сообщений, после которых адресат сразу «проснулся» и задумался об ответе">${IC.bolt} ${st.msgs.length ? Math.round(woke / st.msgs.length * 100) : 0}% будят адресата</span></div>`;
  if (!pool.length) return h + `<div class="sx-empty"><b>Нет переписок</b>${ui.threadRes != null ? 'У этого жителя пока нет переписок.' : 'Личные сообщения жителей появятся здесь.'}</div>`;
  h += pool.slice(0, 70).map(th => {
    const m = th.msgs[th.msgs.length - 1], other = ui.threadRes != null ? (th.a === ui.threadRes ? th.b : th.a) : null;
    const head = other != null ? `${esc(resName(other))}` : `${esc(firstName(th.a))} <span>↔</span> ${esc(firstName(th.b))}`;
    return `<button class="sx-thread" data-act="thread:${th.key}">
      <span class="sx-pair">${av(other ?? th.a, 34)}${other == null ? av(th.b, 34) : ''}</span>
      <span class="sx-tbody"><span class="sx-trow"><b>${head}</b><time>${esc(when(m.date))}</time></span>
      <span class="sx-prev"><i>${esc(firstName(m.from))}:</i> ${esc(short(m.text, 70))}</span></span>
      <span class="sx-tcnt">${th.msgs.length}${th.wakes ? `<u title="сообщения разбудили получателя">${IC.bolt}${th.wakes}</u>` : ''}</span></button>`;
  }).join('');
  if (pool.length > 70) h += `<div class="sx-more">и ещё ${pool.length - 70} диалогов</div>`;
  return h;
}
function renderThread(th) {
  const left = th.a;
  let h = `<div class="sx-thead"><button class="sx-back" data-act="back:0">← все диалоги</button>
    <div class="sx-tpair"><button data-act="res:${th.a}" title="${esc(resName(th.a))}">${av(th.a, 28)}<span>${esc(firstName(th.a))}</span></button><em>↔</em><button data-act="res:${th.b}" title="${esc(resName(th.b))}">${av(th.b, 28)}<span>${esc(firstName(th.b))}</span></button></div>
    <small>${cnt(th.msgs.length, 'сообщение', 'сообщения', 'сообщений')}${th.wakes ? ` · ${IC.bolt} ${th.wakes} ${plural(th.wakes, 'разбудило', 'разбудили', 'разбудили')} получателя` : ''}</small></div><div class="sx-chat">`;
  let lastDay = '';
  for (const m of th.msgs.slice(-80)) {
    const day = (m.date || '').slice(0, 10);
    if (day !== lastDay) { h += `<div class="sx-day">${esc(when(day))}</div>`; lastDay = day; }
    const me = m.from === left;
    h += `<div class="sx-msg ${me ? 'l' : 'r'}"><div class="sx-bub"><b>${esc(firstName(m.from))}</b>${esc(m.text)}<time>${esc((m.date || '').slice(11))}</time></div>`;
    if (m.woke) {
      const th = m.woke.thought && !/wrote to me/.test(m.woke.thought) ? ` — «${esc(short(m.woke.thought, 80))}»` : '';
      h += `<div class="sx-wake">${IC.bolt}<span>разбудило ${esc(firstName(m.to))} · ${delay(m.woke.t - m.t)}${th}</span></div>`;
    }
    h += `</div>`;
  }
  return h + '</div>';
}

/* ---- business */
function spark(a, w = 128, h = 32) {
  const rev = a.map(x => x.rev), pr = a.map(x => x.profit);
  if (a.length < 2) return `<div class="sx-spark none">нет истории</div>`;
  const lo = Math.min(0, ...pr, ...rev), hi = Math.max(1, ...rev, ...pr), sp = hi - lo || 1, n = a.length;
  const X = i => 2 + i * (w - 4) / (n - 1), Y = v => h - 3 - (v - lo) / sp * (h - 6);
  const line = vs => vs.map((v, i) => `${i ? 'L' : 'M'}${X(i).toFixed(1)} ${Y(v).toFixed(1)}`).join('');
  const last = n - 1;
  return `<svg class="sx-spark" viewBox="0 0 ${w} ${h}" width="${w}" height="${h}" role="img" aria-label="выручка и прибыль по месяцам">
    <line x1="0" x2="${w}" y1="${Y(0).toFixed(1)}" y2="${Y(0).toFixed(1)}" stroke="rgba(160,180,255,.18)" stroke-dasharray="2 3"/>
    <path d="${line(rev)}L${X(last)} ${h}L${X(0)} ${h}Z" fill="url(#sxg)" opacity=".5"/>
    <path d="${line(rev)}" fill="none" stroke="#ffb347" stroke-width="1.6" stroke-linejoin="round"/>
    <path d="${line(pr)}" fill="none" stroke="${pr[last] >= 0 ? '#4de1a6' : '#ff5470'}" stroke-width="1.3" stroke-dasharray="3 2"/>
    <circle cx="${X(last)}" cy="${Y(rev[last]).toFixed(1)}" r="2.3" fill="#ffb347"/></svg>`;
}
const bar = (label, pct, c) => `<div class="sx-bar"><span>${label}</span><i><em style="width:${clamp(pct, 0, 100).toFixed(0)}%;--c:${c}"></em></i></div>`;
function bizCard(b) {
  const k = kindOf(b.archetype), hist = st.monthly.get(b.id) || [], closed = !b.open;
  const cl = st.closed.get(b.id);
  const staff = (b.employees || []).length;
  const sf = b.seeking_funding;
  const eq = sf ? (sf.equity_pct <= 1 ? sf.equity_pct * 100 : sf.equity_pct) : 0;
  const profit = b.profit_last_uah;
  return `<article class="sx-biz${closed ? ' closed' : ''}${ui.bizFocus === b.id ? ' flash' : ''}" data-biz="${b.id}" style="--k:${k.c}">
    <div class="sx-biz-h"><span class="sx-sign">${esc(k.ru)}</span>
      ${sf && !closed ? `<span class="sx-seek">ищет инвестора</span>` : ''}${closed ? `<span class="sx-shut">закрыт</span>` : ''}</div>
    <h4>${esc(b.name)}</h4>
    <div class="sx-biz-meta"><button data-act="bizres:${b.owner}">${esc(b.owner_name || resName(b.owner))}</button><span>${IC.pin} ${esc(distRu(b.district))}</span><span>основан ${esc(whenY(b.founded))}</span></div>
    ${closed ? `<div class="sx-reason">закрыт ${esc(whenY(b.closed || cl?.date))}${cl ? ` · ${esc(reasonRu(cl.reason))}` : ''}</div>` : ''}
    <div class="sx-biz-grid">
      <div><small>Штат</small><b>${staff}<s> / ${b.target_staff ?? '—'}</s></b></div>
      <div><small>Касса</small><b>${nf(b.cash_uah)} <s>грн</s></b></div>
      <div><small>Выручка · мес</small><b>${nf(b.revenue_last_uah)} <s>грн</s></b></div>
      <div><small>Прибыль · мес</small><b class="${profit >= 0 ? 'pos' : 'neg'}">${profit >= 0 ? '+' : '−'}${nf(Math.abs(profit))} <s>грн</s></b></div>
    </div>
    <div class="sx-biz-mid">${spark(hist)}<div class="sx-bars">${bar(`репутация ${Math.round(b.reputation)}`, b.reputation, k.c)}${bar(`рынок ${Math.round(b.market_fit * 100)}%`, b.market_fit * 100, '#8fe3ff')}</div></div>
    ${sf && !closed ? `<div class="sx-ask">${IC.bolt} ищет ${grn(sf.amount_uah)} за ${Math.round(eq)}% доли</div>` : ''}
    ${(b.stakes || []).length ? `<div class="sx-inv"><small>Инвесторы</small>${b.stakes.map(s => `<button data-act="bizres:${s.resident}"><b>${esc(s.name.split(' ')[0])}</b> ${s.pct.toFixed(1).replace('.', ',')}%</button>`).join('')}</div>` : ''}
  </article>`;
}
function renderBiz() {
  const all = [...st.biz.values()];
  const open = all.filter(b => b.open).sort((a, b) => b.revenue_last_uah - a.revenue_last_uah);
  const shut = all.filter(b => !b.open).sort((a, b) => (b.closed || '').localeCompare(a.closed || ''));
  const rev = open.reduce((s, b) => s + b.revenue_last_uah, 0), prof = open.reduce((s, b) => s + b.profit_last_uah, 0);
  const jobs = open.reduce((s, b) => s + (b.employees || []).length, 0);
  const seeking = open.filter(b => b.seeking_funding).length;
  let h = `<svg width="0" height="0" style="position:absolute"><defs><linearGradient id="sxg" x1="0" x2="0" y1="0" y2="1"><stop offset="0" stop-color="#ffb347" stop-opacity=".55"/><stop offset="1" stop-color="#ffb347" stop-opacity="0"/></linearGradient></defs></svg>`;
  h += `<section class="sx-kpis">
    <div><b>${open.length}</b><small>работает</small></div><div><b>${nf(jobs)}</b><small>рабочих мест</small></div>
    <div><b>${compact(rev)}</b><small>выручка/мес</small></div><div><b class="${prof >= 0 ? 'pos' : 'neg'}">${prof >= 0 ? '+' : '−'}${compact(Math.abs(prof))}</b><small>прибыль/мес</small></div></section>`;
  h += `<div class="sx-sub"><span>По выручке${seeking ? ` · <span class="hot">${seeking} ищут инвестора</span>` : ''}</span><button class="sx-link" data-act="closed:0">${ui.showClosed ? 'скрыть' : 'показать'} закрытые · ${shut.length}</button></div>`;
  if (!all.length) return h + `<div class="sx-empty"><b>Бизнеса ещё нет</b>Первый стартап появится, когда кто-то из жителей решит открыть своё дело.</div>`;
  h += open.map(bizCard).join('');
  if (ui.showClosed && shut.length) h += `<div class="sx-sub dim"><span>Закрытые</span></div>` + shut.map(bizCard).join('');
  return h;
}
function compact(n) { return n >= 1e6 ? (n / 1e6).toFixed(1).replace('.', ',') + ' М' : n >= 1e4 ? nf(n / 1e3) + ' тыс' : nf(n); }

/* ------------------------------------------------------------------ resident card extras */
export function cardExtras(id) {
  const r = st.byId.get(id); if (!r) return '';
  const owns = (r.owns_businesses || []).map(b => st.biz.get(b)).filter(Boolean);
  const inc = st.income.get(id);
  const nThreads = threadsOf(id).length, nPosts = [...st.posts.values()].filter(p => p.author === id).length;
  let h = `<div class="sx-x"><div class="sx-x-h">Соцсеть и бизнес</div>
    <div class="sx-x-grid"><div><b>${nf(r.followers || 0)}</b><small>подписчиков</small></div><div><b>${(r.following || []).length}</b><small>подписок</small></div><div><b class="${r.unread_messages ? 'hot' : ''}">${r.unread_messages || 0}</b><small>непрочитанных</small></div></div>`;
  if ((r.followers || 0) >= 100) h += `<div class="sx-x-line"><span class="sx-tag">блогер</span> аудитория шире выборки города</div>`;
  if (inc) h += `<div class="sx-x-line">Доход с блога: <b>${grn(inc.amount)}</b> <small>${esc(when(inc.date))}</small></div>`;
  if (r.employer) h += `<div class="sx-x-line">Работает: <button class="sx-lnk" data-soc="biz:${r.employer.id}">${esc(r.employer.name)}</button></div>`;
  for (const b of owns) {
    const k = kindOf(b.archetype);
    h += `<button class="sx-x-biz" data-soc="biz:${b.id}" style="--k:${k.c}"><span class="sx-sign">${esc(k.ru)}</span><b>${esc(b.name)}</b>
      <span>${b.open ? 'владелец' : 'закрыт'} · выручка ${compact(b.revenue_last_uah)} · <i class="${b.profit_last_uah >= 0 ? 'pos' : 'neg'}">${b.profit_last_uah >= 0 ? '+' : '−'}${compact(Math.abs(b.profit_last_uah))}</i> грн/мес · штат ${(b.employees || []).length}</span></button>`;
  }
  const stakes = [...st.biz.values()].filter(b => (b.stakes || []).some(s => s.resident === id));
  if (stakes.length) h += `<div class="sx-x-line">Инвестор: ${stakes.map(b => `<button class="sx-lnk" data-soc="biz:${b.id}">${esc(b.name)}</button> <small>${b.stakes.find(s => s.resident === id).pct.toFixed(1).replace('.', ',')}%</small>`).join(', ')}</div>`;
  h += `<div class="sx-x-btns"><button data-soc="chats:${id}"${nThreads ? '' : ' disabled'}>Переписки · ${nThreads}</button><button data-soc="feed:${id}"${nPosts ? '' : ' disabled'}>Посты · ${nPosts}</button></div></div>`;
  return h;
}
export function bindCard(el) {
  el?.querySelectorAll('[data-soc]').forEach(b => {
    b.onclick = () => { const [a, arg] = b.dataset.soc.split(':'); if (a === 'biz') openBusiness(Number(arg)); else if (a === 'chats') { ui.threadRes = Number(arg); ui.thread = null; open('chats', Number(arg)); } else if (a === 'feed') open('feed', Number(arg)); };
  });
}

/* ------------------------------------------------------------------ history bootstrap */
async function getJSON(url) { const r = await fetch(API + url); if (!r.ok) throw new Error('HTTP ' + r.status); return r.json(); }
export async function loadHistory(pages = 14) {
  try {
    const head = (await getJSON('/api/events?after=0&limit=1')).head_seq;
    let after = Math.max(0, head - 5000);
    for (let i = 0; i < pages; i++) {
      const d = await getJSON(`/api/events?after=${after}&limit=5000`);
      ingest(d.events, false); st.historyPages++;
      if (after === 0) break;
      after = Math.max(0, after - 5000);
      await new Promise(r => setTimeout(r, 60));
    }
  } catch (e) { /* offline / mock server: the panel simply stays with what the snapshot has */ }
  st.historyDone = true; st.dirty = true; scheduleRender(); scheduleNotify();
}

export function init(o = {}) {
  Object.assign(opts, o);
  build();
  if (o.button) { btn = o.button; btn.onclick = toggle; btn.setAttribute('aria-pressed', 'false'); updateBadge(); }
  loadHistory();
  setBadge();
}

export const Social = { init, setWorld, ingest, describe, describeAction, cardExtras, bindCard, open, close, toggle, openBusiness, setTab, businesses, activePairs, recentPairs, simNow, kindOf, KINDS, loadHistory, state: st, ui };
export default Social;
