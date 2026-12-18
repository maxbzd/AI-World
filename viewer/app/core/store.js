// Хранилище: ресурсы с кэшем (мир, новости, биржа, статистика, рейтинги), шина событий, состояние подключения и расчёта.
import { api, errText } from './api.js';
import { debounce } from './util.js';
import { checkView, view } from './view.js';
import { noteArch, photoReg, resetDictionary } from './dict.js';

/* ---------- шина ---------- */
const handlers = new Map();
export const bus = {
  on(evt, fn) { let s = handlers.get(evt); if (!s) handlers.set(evt, s = new Set()); s.add(fn); return () => s.delete(fn); },
  emit(evt, data) { const s = handlers.get(evt); if (s) for (const fn of [...s]) { try { fn(data); } catch (e) { console.error('[bus]', evt, e); } } },
};

/* ---------- ресурс ---------- */
export class Resource {
  constructor(name, loader, { ttl = 0 } = {}) {
    this.name = name; this.loader = loader; this.ttl = ttl;
    this.subs = new Set();
    this.reset();
  }
  reset() {
    this.value = null; this.error = null; this.loading = false; this.ts = 0;
    this._p = null; this.version = 0; this.dirty = false;
  }
  subscribe(fn) { this.subs.add(fn); return () => this.subs.delete(fn); }
  _notify() { for (const fn of [...this.subs]) { try { fn(this); } catch (e) { console.error('[resource]', this.name, e); } } }
  get stale() { return this.value == null || this.dirty || (this.ttl > 0 && Date.now() - this.ts > this.ttl); }
  set(v) { this.value = v; this.error = null; this.ts = Date.now(); this.version++; this._notify(); }
  /** загрузить (или вернуть идущий запрос) */
  load() {
    if (this._p) return this._p;
    this.loading = true; this.error = null; this.dirty = false; if (this.value == null) this._notify();
    // An older request cannot commit data, set an error or clear a newer load.
    const p = this.loader().then(v => {
      if (this._p !== p) return null;
      this.value = v; this.ts = Date.now(); this.version++;
      return v;
    }).catch(e => {
      if (this._p !== p) return null;
      this.error = e;
      console.warn(`[${this.name}]`, e);
      return null;
    }).finally(() => {
      if (this._p !== p) return;
      this.loading = false; this._p = null; this._notify();
    });
    this._p = p; return p;
  }
  ensure() { return this.stale ? this.load() : Promise.resolve(this.value); }
  get errorText() { return this.error ? errText(this.error) : ''; }
}

/** Имя → id для тех, у кого есть фото (только если имя в мире одно: аватары рисуются по имени). */
export function syncPhotoNames(w) {
  photoReg.byName = new Map();
  if (!w || !photoReg.ver.size) return;
  const count = new Map();
  for (const r of w.residents || []) count.set(r.name, (count.get(r.name) || 0) + 1);
  for (const r of w.residents || []) if (photoReg.ver.has(r.id) && count.get(r.name) === 1) photoReg.byName.set(r.name, r.id);
}

const decorateWorld = w => {
  syncPhotoNames(w);
  noteArch(w.businesses);
  w._by = new Map((w.residents || []).map(r => [r.id, r]));
  w._biz = new Map((w.businesses || []).map(b => [b.id, b]));
  w._dist = new Map((w.districts || []).map(d => [d.id, d.name]));
  return w;
};
const decorateExchange = e => { noteArch(e.companies); e._by = new Map((e.companies || []).map(c => [c.id, c])); return e; };

export const R = {
  world: new Resource('world', () => api.world().then(decorateWorld)),
  news: new Resource('news', () => api.news(300, 1)),
  exchange: new Resource('exchange', () => api.exchange().then(decorateExchange)),
  stats: new Resource('stats', () => api.stats()),
  rankings: new Resource('rankings', () => api.rankings(50)),
};

/* ---------- быстрые геттеры ---------- */
export const world = () => R.world.value;
export const resident = id => R.world.value?._by.get(Number(id)) || null;
export const business = id => R.world.value?._biz.get(Number(id)) || null;
export const company = id => R.exchange.value?._by.get(Number(id)) || null;
export const residentName = id => resident(id)?.name || `№${id}`;
export const businessName = id => business(id)?.name || company(id)?.name || `бизнес №${id}`;
export const isFemale = r => /^(f|ж|female)/i.test(String(r?.sex || ''));
export const gender = (r, m, f) => (isFemale(r) ? f : m);

/* ---------- состояние подключения / расчёта ---------- */
export const state = {
  conn: 'connecting',            // connecting | on | off
  run: { active: false, startedAt: 0, events: 0, label: '', error: null, last: null },
  lastSeq: 0,
  headSeq: 0,
  serverInfo: { latencyMs: null, checkedAt: 0 },
};
export const setConn = c => { if (state.conn !== c) { state.conn = c; bus.emit('conn', c); } };
export const setRun = patch => { Object.assign(state.run, patch); bus.emit('run', state.run); };

/* ---------- буфер событий ---------- */
export const eventsBuf = { list: [], seen: new Set() };
const EV_CAP = 12000;
export function ingestEvents(evs, live = true) {
  let added = 0;
  for (const ev of evs || []) {
    if (eventsBuf.seen.has(ev.seq)) continue;
    eventsBuf.seen.add(ev.seq); eventsBuf.list.push(ev); added++;
    if (ev.seq > state.lastSeq) state.lastSeq = ev.seq;
  }
  if (!added) return;
  if (eventsBuf.list.length > EV_CAP) {
    eventsBuf.list.sort((a, b) => a.seq - b.seq);
    const cut = eventsBuf.list.splice(0, eventsBuf.list.length - EV_CAP);
    for (const e of cut) eventsBuf.seen.delete(e.seq);
  }
  if (live && state.run.active) setRun({ events: state.run.events + added });
  bus.emit('events', { events: evs, added, live });
}

/* ---------- обновление данных (с «гашением» частых вызовов) ---------- */
let wanted = new Set();
const flush = debounce(() => {
  const w = [...wanted]; wanted = new Set();
  for (const k of w) { R[k].dirty = true; if (R[k].subs.size || k === 'exchange' || k === 'news') R[k].load(); }
}, 350);
/** Пометить ресурсы устаревшими; те, что сейчас смотрят, перезагрузятся. */
export function invalidate(...keys) {
  for (const k of keys) wanted.add(k);
  flush();
}
export async function refreshAll() {
  const owner = view;
  await checkView();
  if (owner && owner === view) invalidate('world', 'news', 'exchange', 'stats', 'rankings');
}

// Called after unmounting consumers and stopping the live channel. Notify only
// once all caches are empty, so no subscriber can observe a half-reset world.
export function resetStore() {
  wanted.clear();
  for (const r of Object.values(R)) r.reset();
  eventsBuf.list = [];
  eventsBuf.seen.clear();
  state.lastSeq = state.headSeq = 0;
  state.serverInfo = { latencyMs: null, checkedAt: 0 };
  resetDictionary();
  bus.emit('world-reset');
  setRun({ active: false, startedAt: 0, events: 0, label: '', error: null, last: null });
  setConn(view ? 'connecting' : 'off');
  for (const r of Object.values(R)) r._notify();
}

/** Подписка на несколько ресурсов + «событийные» темы с объединением перерисовок в один кадр. */
export function watch(sources, fn) {
  let q = 0;
  const run = () => { if (q) return; q = requestAnimationFrame(() => { q = 0; fn(); }); };
  const offs = sources.map(s => (typeof s === 'string' ? bus.on(s, run) : s.subscribe(run)));
  return () => { offs.forEach(o => o()); cancelAnimationFrame(q); };
}
