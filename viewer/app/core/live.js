// «Живое» соединение: WebSocket с переподключением, первичная загрузка и запуск расчёта (кнопки времени).
import { view, viewQuery, loseView } from './view.js';
import { api, errText } from './api.js';
import { R, bus, state, setConn, setRun, ingestEvents, invalidate, world, syncPhotoNames } from './store.js';
import { loadPhotos } from './photos.js';
import { toast } from '../ui/toast.js';
import { sleep, ruDate, count, plural } from './util.js';

let ws = null, retry = 0, retryTimer = 0, closing = false;
let runPromise = null;

const wsUrl = () => (location.protocol === 'https:' ? 'wss://' : 'ws://') + location.host + '/ws' + (view.token ? '?' + viewQuery() : '');

function applyWorld(w) {
  if (view?.id && w?.world_id !== view.id) { loseView(view); return; }
  // сервер присылает снимок целиком; декорируем так же, как при REST-загрузке
  w._by = new Map((w.residents || []).map(r => [r.id, r]));
  w._biz = new Map((w.businesses || []).map(b => [b.id, b]));
  w._dist = new Map((w.districts || []).map(d => [d.id, d.name]));
  syncPhotoNames(w);
  const changedDate = R.world.value && R.world.value.date !== w.date;
  R.world.set(w);
  bus.emit('world-applied', w);
  if (changedDate) { invalidate('news', 'exchange', 'stats', 'rankings'); }
}

function onMessage(m) {
  let d; try { d = JSON.parse(m.data); } catch { return; }
  switch (d.type) {
    case 'view_closed': loseView(view); break;
    case 'hello': state.headSeq = d.last_seq || 0; break;
    case 'run_started':
      if (!state.run.active) setRun({ active: true, startedAt: Date.now(), events: 0, error: null, label: '' });
      break;
    case 'events': state.headSeq = Math.max(state.headSeq, d.last_seq || 0); ingestEvents(d.events, true); break;
    case 'state': applyWorld(d.world); break;
    case 'run_finished':
      invalidate('world', 'news', 'exchange', 'stats', 'rankings');
      if (!runPromise && state.run.active) setRun({ active: false });
      bus.emit('run-finished', d.stats);
      break;
    case 'run_failed':
      if (!runPromise) { setRun({ active: false, error: d.error }); toast.error('Расчёт не удался', errText({ message: d.error })); }
      bus.emit('run-failed', d.error); break;
    case 'error': toast.error('Ошибка сервера', errText({ message: d.error })); break;
    case 'lagged': invalidate('world', 'news'); break;
    default:
  }
}

function connect() {
  if (closing || !view) return;
  clearTimeout(retryTimer);
  setConn('connecting');
  try { ws = new WebSocket(wsUrl()); } catch { return schedule(); }
  const socket = ws;
  socket.onopen = () => { if (ws === socket) { retry = 0; setConn('on'); } };
  socket.onmessage = message => { if (ws === socket) onMessage(message); };
  socket.onclose = () => {
    if (ws !== socket) return;
    ws = null;
    setConn('off'); schedule();
  };
  socket.onerror = () => { if (ws === socket) socket.close(); };
}
function schedule() {
  if (closing) return;
  retry++;
  const wait = Math.min(1000 * 2 ** Math.min(retry, 4), 15000);
  clearTimeout(retryTimer);
  retryTimer = setTimeout(async () => {
    // пока сервер недоступен, WS-соединение не нужно — но данные подтянем, когда он вернётся
    connect();
    if (R.world.error) R.world.load();
  }, wait);
}

export function stopLive() {
  closing = true;
  clearTimeout(retryTimer);
  const old = ws;
  ws = null;
  old?.close();
  retry = 0;
  runPromise = null;
  setAuto(false);
}

/** первичная загрузка + подключение */
export async function boot() {
  const owner = view;
  closing = false;
  const t0 = performance.now();
  const w = R.world.load();
  connect();
  await w;
  if (view !== owner) return;
  loadPhotos();
  state.serverInfo = { latencyMs: Math.round(performance.now() - t0), checkedAt: Date.now() };
  // недавние события: для графика активности и живой ленты
  try {
    const head = await api.events(0, 1);
    if (owner !== view) return;
    state.headSeq = head.head_seq ?? head.last_seq ?? 0;
    const after = Math.max(0, state.headSeq - 3000);
    const ev = await api.events(after, 3000);
    if (owner === view) ingestEvents(ev.events, false);
  } catch (e) { if (owner === view) console.warn('[boot] события недоступны', e); }
}

/* ---------- запуск расчёта ---------- */
export const RUNS = {
  day: { spec: { days: 1 }, label: '+1 день' },
  week: { spec: { days: 7 }, label: '+1 неделя' },
  month: { spec: { months: 1 }, label: '+1 месяц' },
};

/** Запустить расчёт; возвращает true, если успешно. Ошибки показываются тостами. */
export async function runWorld(key, opt = {}) {
  const owner = view;
  if (!owner || !world()) return false;
  const def = typeof key === 'string' ? RUNS[key] : key;
  if (state.run.active) { if (!opt.quiet) toast.info('Расчёт уже идёт', 'Подождите, пока он закончится'); return false; }
  const from = world()?.date;
  setRun({ active: true, startedAt: Date.now(), events: 0, error: null, label: def.label });
  runPromise = api.run(def.spec);
  try {
    const out = await runPromise;
    if (owner !== view) return false;
    // WebSocket мог не доставить снимок (нет связи) — подстрахуемся
    if (state.conn !== 'on') { await R.world.load(); invalidate('news', 'exchange', 'stats', 'rankings'); }
    else await sleep(60);
    if (owner !== view) return false;
    const n = out?.stats?.events ?? out?.stats?.events_written;
    if (!opt.quiet) toast.success(`${def.label} · готово`, `${from ? ruDate(from) + ' → ' : ''}${ruDate(out?.to || world()?.date)}${n ? ' · ' + count(n, 'событие', 'события', 'событий') : ''}`);
    setRun({ active: false, last: { label: def.label, to: out?.to, at: Date.now() } });
    bus.emit('run-done', out);
    return true;
  } catch (e) {
    if (owner !== view) return false;
    const msg = errText(e);
    if (e.status === 409) toast.info('Сервер занят', msg);
    else toast.error(e.status === 400 ? 'Нельзя выполнить запуск' : 'Расчёт не удался', msg);
    setRun({ active: false, error: msg });
    bus.emit('run-error', e);
    return false;
  } finally {
    if (owner === view) {
      runPromise = null;
      if (state.run.active) setRun({ active: false });
    }
  }
}

/* ---------- авто-прокрутка ---------- */
export const SPEEDS = [
  { id: 'd-slow', label: '1 день · не спеша', run: 'day', wait: 2200 },
  { id: 'd-fast', label: '1 день · быстро', run: 'day', wait: 250 },
  { id: 'w-slow', label: '1 неделя · не спеша', run: 'week', wait: 1800 },
  { id: 'w-fast', label: '1 неделя · быстро', run: 'week', wait: 150 },
];
export const auto = { on: false, speed: 'd-slow' };
let autoToken = 0;
export function setAuto(on) {
  if (auto.on === on || (on && (!view || !world()))) return;
  auto.on = on; bus.emit('auto', auto);
  if (!on) { autoToken++; return; }
  const token = ++autoToken;
  (async () => {
    while (auto.on && token === autoToken) {
      const sp = SPEEDS.find(s => s.id === auto.speed) || SPEEDS[0];
      if (state.run.active) { await sleep(300); continue; }
      const ok = await runWorld(sp.run, { quiet: true });
      if (!ok) { if (token === autoToken) { auto.on = false; bus.emit('auto', auto); toast.info('Автопрокрутка остановлена', state.run.error || ''); } return; }
      await sleep(sp.wait);
    }
  })();
}
export function setSpeed(id) { auto.speed = id; bus.emit('auto', auto); }
export const pluralDays = n => plural(n, 'день', 'дня', 'дней');
