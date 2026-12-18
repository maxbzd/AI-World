// Клиент HTTP API. Один origin с сервером.
import { view, loseView, takeSnapshot } from './view.js';
export const ORIGIN = location.origin;

export class ApiError extends Error {
  constructor(message, status = 0, body = null) { super(message); this.status = status; this.body = body; }
}

const RU_ERRORS = [
  [/already at .* not later|not later/i, 'Мир уже находится в этой дате или позже'],
  [/run is already in progress|already in progress|in progress/i, 'Сервер занят расчётом — подождите, пока он закончится'],
  [/no resident/i, 'Житель не найден'],
  [/no company|no business/i, 'Компания не найдена'],
  [/no such API/i, 'Такого метода нет на сервере'],
];
/** Короткое сообщение об ошибке по-русски. */
export function errText(e) {
  if (!e) return 'Неизвестная ошибка';
  if (e.status === 0 || e.name === 'TypeError') return 'Нет связи с сервером. Проверьте, что он запущен, и повторите.';
  if (e.name === 'AbortError') return 'Сервер слишком долго не отвечает';
  const raw = String(e.message || '');
  for (const [re, t] of RU_ERRORS) if (re.test(raw)) return t;
  if (e.status === 409) return 'Сервер занят расчётом — подождите';
  if (e.status === 404) return 'Не найдено';
  if (e.status >= 500) return `Ошибка сервера (${e.status}): ${raw}`;
  return raw || `Ошибка ${e.status}`;
}

export async function request(path, opt = {}) {
  const owner = view;
  const changed = () => new ApiError('Открытый мир изменился', 412);
  if (!owner) throw changed();
  const { timeout = 60000, json, ...rest } = opt;
  const ctl = new AbortController();
  const t = setTimeout(() => ctl.abort(), timeout);
  try {
    const init = { ...rest, signal: ctl.signal };
    if (json !== undefined) { init.method = init.method || 'POST'; init.headers = { 'content-type': 'application/json', ...(init.headers || {}) }; init.body = JSON.stringify(json); }
    if (owner.token) {
      init.headers = { ...init.headers, 'X-AIWorld-View': owner.token };
      init.cache = 'no-store';
    }
    let r;
    try { r = await fetch(ORIGIN + path, init); } catch (e) { throw e.name === 'AbortError' ? e : new ApiError('network', 0); }
    let body = null;
    try { body = await r.json(); } catch { /* не JSON */ }
    if (owner !== view) throw changed();
    if (r.status === 412) {
      const sameOpening = owner.token && r.headers.get('x-aiworld-view') === owner.token;
      if (path !== '/api/god' || !sameOpening || body?.code !== 'stale_god_confirmation') throw changed();
    }
    if (path === '/api/world' && owner.token && r.ok &&
        (r.headers.get('x-aiworld-view') !== owner.token || body?.world_id !== owner.id)) throw changed();
    if (!r.ok) throw new ApiError((body && body.error) || `HTTP ${r.status}`, r.status, body);
    return body;
  } catch (e) {
    if (path === '/api/world' || (e.status === 412 && !e.body)) loseView(owner);
    throw e;
  } finally { clearTimeout(t); }
}

export const get = (path, opt) => request(path, opt);
export const post = (path, json, opt) => request(path, { method: 'POST', json, ...opt });

export const api = {
  world: async () => takeSnapshot() || get('/api/world'),
  stats: () => get('/api/stats'),
  rankings: (limit = 30) => get(`/api/rankings?limit=${limit}`),
  resident: id => get(`/api/resident/${id}`),
  company: id => get(`/api/company/${id}`),
  news: (limit = 300, min = 1) => get(`/api/news?limit=${limit}&min=${min}`),
  exchange: () => get('/api/exchange'),
  events: (after, limit = 500) => get(`/api/events?after=${after}&limit=${limit}`),
  run: spec => post('/api/run', spec, { timeout: 15 * 60 * 1000 }),
  studyModel: (id,enabled) => post(`/api/resident/${id}/study-model`,{enabled}),
  turn: (id,choice) => post(`/api/resident/${id}/turn`,{choice}),
  god: body => post('/api/god', body),
  photos: () => get('/api/photos'),
  putPhoto: (id, blob) => request(`/api/photo/${id}`, { method: 'PUT', body: blob, headers: { 'content-type': blob.type || 'image/jpeg' } }),
  delPhoto: id => request(`/api/photo/${id}`, { method: 'DELETE' }),
};
