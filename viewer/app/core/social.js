// Соцсеть: посты, переписки, помесячная история бизнесов — собирается из событий (порт social.js).
import { PublicTrail, publicPost, historyWindows } from './social-trail.js';
import { api } from './api.js';
import { bus, state as appState, world } from './store.js';
import { median, sleep } from './util.js';

const fresh = () => ({
  trail: new PublicTrail(),
  posts: new Map(),          // id -> пост
  msgs: [],                  // сообщения по возрастанию seq
  wakes: [],                 // reflected(reason=message)
  monthly: new Map(),        // businessId -> [{t,date,rev,profit}]
  closed: new Map(),         // businessId -> {reason,date}
  seen: new Set(),
  threads: [], threadMap: new Map(), dirty: true,
  history: { state: 'idle', pages: 0, total: 0, loaded: 0 }, // idle | loading | done | error
  version: 0,
});
export const SX = fresh();

let notifyT = 0;
function changed() {
  SX.dirty = true; SX.version++;
  if (notifyT) return;
  notifyT = setTimeout(() => { notifyT = 0; bus.emit('social'); }, 400);
}

/** Слить посты из снимка мира (там сохраняются последние ~60). */
export function setWorld(w) {
  for (const p of w.posts || []) {
    const cur = SX.posts.get(p.id) || {};
    SX.posts.set(p.id, { newFollowers: 0, ...cur, ...p, likes: Math.max(p.likes || 0, cur.likes || 0), comments: Math.max(p.comments || 0, cur.comments || 0) });
  }
  changed();
}

export function ingest(events) {
  let added = 0;
  for (const ev of events || []) {
    if (SX.seen.has(ev.seq)) continue;
    SX.seen.add(ev.seq);
    if (SX.trail.ingest(ev)) added++;
    const p = ev.payload || {};
    switch (ev.kind) {
      case 'action_resolved':
        for (const a of p.actions || []) for (const [rid, ef] of a.effects || []) {
          if (ef.type === 'message') { SX.msgs.push({ seq: ev.seq, t: ev.t, date: ev.date, from: rid, to: ef.to, text: ef.text, woke: null }); added++; }
          else if (ef.type === 'post') {
            const cur = SX.posts.get(ef.id) || {};
            SX.posts.set(ef.id, { ...cur, id: ef.id, author: rid, author_name: cur.author_name || null, text: ef.text, topic: ef.topic, likes: Math.max(ef.likes || 0, cur.likes || 0), comments: Math.max(ef.comments || 0, cur.comments || 0), newFollowers: ef.new_followers || 0, date: cur.date || (ev.date || '').slice(0, 10), when: ev.date, seq: ev.seq, t: ev.t, publicSource: publicPost(ev, a, rid, ef) });
            added++;
          }
        }
        break;
      case 'reflected': if (p.reason === 'message') { SX.wakes.push({ seq: ev.seq, t: ev.t, id: p.id ?? ev.subject, thought: p.thought }); added++; } break;
      case 'business_monthly': {
        const a = SX.monthly.get(p.id) || [];
        a.push({ t: ev.t, date: ev.date, rev: p.revenue_minor / 100, profit: p.profit_minor / 100 }); a.sort((x, y) => x.t - y.t);
        SX.monthly.set(p.id, a); added++; break;
      }
      case 'business_closed': SX.closed.set(p.id, { reason: p.reason, date: (ev.date || '').slice(0, 10) }); added++; break;
      default:
    }
  }
  if (SX.msgs.length > 6000) SX.msgs.splice(0, SX.msgs.length - 6000);
  if (SX.wakes.length > 9000) SX.wakes.splice(0, SX.wakes.length - 9000);
  if (added) changed();
}

/** Собрать диалоги и пометить сообщения, «разбудившие» адресата. */
export function derive() {
  if (!SX.dirty) return;
  SX.dirty = false;
  SX.msgs.sort((a, b) => a.seq - b.seq);
  SX.wakes.sort((a, b) => a.seq - b.seq);
  for (const m of SX.msgs) m.woke = null;
  const lastTo = new Map(); let wi = 0;
  const flush = seq => {
    while (wi < SX.wakes.length && SX.wakes[wi].seq < seq) {
      const w = SX.wakes[wi++], m = lastTo.get(w.id);
      if (m && !m.woke && w.t - m.t <= 2 * 1440) m.woke = w;
    }
  };
  for (const m of SX.msgs) { flush(m.seq); lastTo.set(m.to, m); }
  flush(Infinity);
  const map = new Map();
  for (const m of SX.msgs) {
    const key = m.from < m.to ? `${m.from}-${m.to}` : `${m.to}-${m.from}`;
    let th = map.get(key);
    if (!th) { th = { key, a: Math.min(m.from, m.to), b: Math.max(m.from, m.to), msgs: [], wakes: 0 }; map.set(key, th); }
    th.msgs.push(m); if (m.woke) th.wakes++;
  }
  SX.threadMap = map;
  SX.threads = [...map.values()].sort((x, y) => y.msgs[y.msgs.length - 1].seq - x.msgs[x.msgs.length - 1].seq);
}

/* ---------- вирусность постов ---------- */
export function viralityIndex() {
  const by = new Map();
  for (const p of SX.posts.values()) { const a = by.get(p.author) || []; a.push(p.likes || 0); by.set(p.author, a); }
  const glob = median([...SX.posts.values()].map(p => p.likes || 0));
  return p => {
    if ((p.likes || 0) < 8) return false;
    const others = (by.get(p.author) || []).slice(); const i = others.indexOf(p.likes); if (i >= 0) others.splice(i, 1);
    const base = others.length >= 2 ? median(others) : glob;
    return p.likes >= 4 * (base + 1);
  };
}

/** Прогрузить историю событий (сообщения/посты). Вызывается лениво при открытии страниц «Соцсеть»/«Переписки»/«Бизнесы». */
let histP = null;
bus.on('world-reset', () => {
  clearTimeout(notifyT);
  notifyT = 0;
  histP = null;
  Object.assign(SX, fresh());
});
export function loadHistory(pages = 12) {
  if (SX.history.state === 'done') return Promise.resolve();
  if (histP) return histP;
  const history = SX.history;
  histP = (async () => {
    SX.history.state = 'loading'; bus.emit('social');
    try {
      const head = (await api.events(0, 1)).head_seq;
      if (history !== SX.history) return;
      SX.history.total = head;
      SX.history.pages = SX.history.loaded = 0;
      for (const {after,limit,needed} of historyWindows(head, pages, SX.seen)) {
        if (needed) {
          const { events } = await api.events(after, limit);
          if (history !== SX.history) return;
          ingest(events);
        }
        SX.history.loaded = head - after;
        SX.history.pages = Math.ceil(SX.history.loaded / 5000);
        if (after && SX.history.loaded % 5000 === 0) {
          bus.emit('social');
          await sleep(40);
          if (history !== SX.history) return;
        }
      }
      SX.history.state = 'done';
    } catch (e) {
      if (history !== SX.history) return;
      console.warn('[social] история недоступна', e);
      SX.history.state = 'error';
    }
    histP = null; changed(); bus.emit('social');
  })();
  return histP;
}

// живые события из WebSocket / буфера
bus.on('events', ({ events }) => ingest(events));
bus.on('world-applied', () => { const w = world(); if (w) setWorld(w); });
void appState;
