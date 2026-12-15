// Read-only, bounded projection. Keep no messages, prompts, raw actions, notes or dossier.
import { cityKey, insideDistrict, zonesFor } from './venues.js';
import { roster, worldKey } from './addresses.js';
import { cityName, distName } from '../app/core/dict.js';

export const limit = 1600;
const id = (n) => Number.isSafeInteger(n) && n >= 0;
const key = (s) => typeof s === 'string' && /^[a-z][a-z_0-9]{0,63}$/.test(s);
function slug(r) {
  const primary = cityKey(r?.city_id), secondary = cityKey(r?.city);
  if (primary && secondary && primary !== secondary) return null;
  return key(primary || secondary) ? primary || secondary : null;
}

export function residents(world, city) {
  // Do not infer a missing city even from an apparently unique district.
  return roster(world, city).groups.flat.filter((r) => slug(r) === cityKey(city));
}

export function revision(w) {
  if (!worldKey(w) || !w.digest || !id(w.now_minutes)) return null;
  return JSON.stringify([worldKey(w), w.seed, w.now_minutes, w.digest]);
}

// A district view target, never a building, a door, or the resident's position.
export function anchor(idx, model, row) {
  if (slug(row) !== model) return null;
  const zone = zonesFor(model)?.get(row.district);
  if (!zone || !idx.cells?.includes(zone.cell) || !(idx.size > 0)) return null;
  const [cx, cz] = zone.cell.split('_').map(Number);
  // A cell can straddle a boundary. Start in the middle, then sample inwards.
  for (const n of [1, 8]) {
    for (let ix = 0; ix < n; ix++) {
      for (let iz = 0; iz < n; iz++) {
        const x = (cx + (ix + 0.5) / n) * idx.size;
        const z = (cz + (iz + 0.5) / n) * idx.size;
        if (Math.max(Math.abs(x), Math.abs(z)) < idx.half &&
            insideDistrict(idx.districts, zone.relation, x, z))
          return { x, z, name: distName(zone.district) };
      }
    }
  }
  return null;
}

const activities = new Map(Object.entries({
  sleep: 'Сон', exercise: 'Тренировка', study: 'Учёба', work_extra: 'Подработка',
  chores: 'Домашние дела', course: 'Курс', party: 'Вечеринка', plan: 'Планы',
  phone: 'Телефон', walk: 'Прогулка', games: 'Игры', series: 'Сериал', video: 'Видео',
  conference: 'Конференция', research: 'Исследование', book: 'Книга',
  sport: 'Спорт', mentor: 'Наставничество', practice: 'Практика',
  invite: 'Приглашение', review: 'Разбор', create_work: 'Творчество',
}));
const kinds = new Map(Object.entries({
  post: 'Публикация', message: 'Сообщение', buy: 'Покупка', say: 'Разговор',
  study_language: 'Изучение языка', ask_raise: 'Запрос повышения',
  apply_visa: 'Заявка на визу', apply_residence: 'Заявка на проживание',
  seek_foreign_job: 'Поиск работы за рубежом', create_group: 'Создание группы',
  research: 'Поиск сведений', create_work: 'Творчество',
  initiative: 'Работа над инициативой', join_group: 'Участие в группе',
  plan: 'Планы', review: 'Разбор планов', society: 'Общественные дела',
  follow: 'Подписка', deposit: 'Вклад', enroll: 'Запись на учёбу',
  start_business: 'Заявка на открытие фирмы', transfer: 'Перевод',
  business: 'Дела фирмы', quit: 'Уход с работы', apply: 'Заявка на работу',
  relocate: 'Заявка на переезд', move: 'Заявка на переезд', travel: 'План поездки',
  meet: 'Попытка встречи', plan_move: 'Планы переезда', job_search: 'Поиск работы',
}));

function describe(a, actor, companies) {
  const p = a?.primitive;
  if (!key(p?.kind) || typeof a.ok !== 'boolean') return null;
  const label = (p.kind === 'spend_time' || p.kind === 'leisure')
    ? activities.get(p.activity) || 'Занятие' : kinds.get(p.kind) || 'Действие';
  if (!a.ok) return { title: label + ' · отказ' };
  const effects = Array.isArray(a.effects) ? a.effects : [];
  function effect(type, who = actor) {
    const matches = effects.filter((e) => Array.isArray(e) && e[0] === who && e[1]?.type === type);
    return matches.length === 1 ? matches[0][1] : null;
  }
  // ok=true can mean the other person never showed up or a job application was rejected.
  if (p.kind === 'meet' && id(p.who) && p.who !== actor &&
      effect('relation')?.with === p.who && effect('relation', p.who)?.with === actor)
    return { title: 'Встреча' };
  if (p.kind === 'relocate' || p.kind === 'travel') {
    const d = effect(p.kind === 'travel' ? 'trip' : 'move_city');
    if (key(d?.city) && d.city === p.city) {
      const name = cityName(d.city);
      if (p.kind === 'travel') return { title: 'Поездка · ' + name, place: { city: d.city } };
      return { title: 'Переезд · ' + name, place: { city: d.city, district: d.district },
        context: 'Новый район по записи' };
    }
  }
  if (p.kind === 'move' && key(p.to) && effect('move_to')?.district === p.to)
    return { title: 'Переезд · ' + distName(p.to) }; // No city in MoveTo; never infer one.
  if (p.kind === 'start_business') {
    const d = effect('found_business');
    if (d && key(d.city) && key(d.district))
      return { title: 'Открытие фирмы', place: { city: d.city, district: d.district },
        context: 'Район фирмы по записи' };
  }
  if (p.kind === 'buy') {
    const sale = effect('sale');
    if (id(sale?.business) && (p.seller == null || p.seller === sale.business))
      return { title: label, place: companies.get(sale.business), context: 'Район продавца сейчас' };
  }
  if (p.kind === 'apply' && id(p.business) && effect('employ')?.business === p.business) {
    const b = companies.get(p.business);
    return { title: 'Приём на работу', place: b, context: 'Район фирмы сейчас' };
  }
  return { title: label };
}

function stamp(t) {
  if (!id(t)) return null;
  const time = new Date(Date.UTC(2019, 0, 1) + t * 60000);
  return Number.isFinite(time.getTime()) ? time.toISOString().slice(0, 16).replace('T', ' ') : null;
}

export function project(world, page, after, head) {
  if (!revision(world) || !id(after) || !id(head) || head < after || head - after > limit ||
      page.head_seq !== head || page.last_seq !== head || !Array.isArray(page.events) ||
      page.events.length !== head - after || page.events.some((e, i) => e?.seq !== after + i + 1))
    throw new Error('Журнал изменился или в нём пропущены записи');
  const companies = new Map();
  for (const b of world.businesses || []) {
    if (id(b?.id)) companies.set(b.id, companies.has(b.id) || b.open !== true || b.closed
      ? null : { city: slug(b), district: b.district });
  }
  const days = new Map();
  let skipped = 0;
  for (const e of page.events) {
    if (e.kind !== 'action_resolved') continue;
    const p = e.payload;
    const when = stamp(e.t);
    if (!id(e.subject) || p?.type !== e.kind || p.id !== e.subject || e.t > world.now_minutes ||
        !when || e.date !== when || !Array.isArray(p.actions) || !p.actions.length) {
      skipped++;
      continue;
    }
    const steps = p.actions.map((a) => describe(a, e.subject, companies)).filter(Boolean);
    if (steps.length !== p.actions.length) skipped++;
    if (!steps.length) continue;
    const date = e.date.slice(0, 10);
    if (!days.has(e.subject)) days.set(e.subject, new Map());
    const actor = days.get(e.subject);
    if (!actor.has(date)) actor.set(date, []);
    // One timestamp belongs to the entire batch, not separate inferred start times.
    const spots = steps.filter((s) => s.place && s.place.district);
    const link = steps.length === 1 ? steps[0] : spots.length === 1 ? spots[0] : null;
    actor.get(date).push({ seq: e.seq, time: e.date.slice(11), title: steps.map(s => s.title).join(' · '),
      place: link?.place, context: link?.context });
  }
  for (const actor of days.values()) {
    for (const list of actor.values()) list.sort((a,b) => a.time.localeCompare(b.time) || a.seq - b.seq);
  }
  return { days, skipped, partial: after > 0 };
}

export async function readJournal(world, signal, request = fetch) {
  async function get(path) {
    const r = await request(path, { signal, cache: 'no-store', mode: 'same-origin', redirect: 'error' });
    if (!r.ok) throw new Error('Журнал недоступен');
    return r.json();
  }
  const first = await get('/api/events?after=0&limit=1');
  const head = first.head_seq, start = first.events?.[0]?.payload;
  if (!id(head) || (head && (start?.type !== 'world_created' || start.seed !== world.seed)))
    throw new Error('Мир не совпадает с журналом');
  const after = Math.max(0, head - limit);
  const page = await get('/api/events?after=' + after + '&limit=' + limit);
  // Event pages have no world_id. Do not bind a stale iframe to a new Desktop session.
  const result = project(world, page, after, head);
  if (revision(await get('/api/world')) !== revision(world)) throw new Error('Мир изменился');
  return result;
}
