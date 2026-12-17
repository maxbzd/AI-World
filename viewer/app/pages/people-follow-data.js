// Selection and receipt validation are independent of the drawer and simulation.
// Nothing here persists event text, biographies, observed flags or wages.
const int = n => Number.isSafeInteger(n) && n >= 0;
const positive = n => int(n) && n > 0;
const word = s => typeof s === 'string' && !!s.trim();
const same = (xs, ys) => Array.isArray(xs) && xs.length === ys.length && xs.every((x,i) => x === ys[i]);
const memberIds = a => Array.isArray(a) && a.length && a.every(positive) && new Set(a).size === a.length;

export function target(world, picked, group, shown) {
  if (!world) return null;
  const label = !picked.size && group ? group.label : null;
  const ids = picked.size ? [...picked] : group ? [...group.ids] : shown.length === 1 ? [shown[0].id] : [];
  if (!memberIds(ids)) return null;
  ids.sort((a,b) => a-b);
  return { world, label, ids, key: 'aiw.follow.v1:' + JSON.stringify([world, label, ids]) };
}

export function currentList(list, saved) {
  return !list.label || saved.some(g => g.label === list.label && same([...g.ids].sort((a,b) => a-b),list.ids));
}

export const sameWorld = (a, b) => a && b && a.world_id === b.world_id &&
  a.now_minutes === b.now_minutes && a.digest === b.digest;

export function bookmark(key, storage = () => localStorage) {
  let raw, previous = null, error = '';
  try {
    raw = storage().getItem(key);
    if (raw !== null) {
      const data = JSON.parse(raw);
      if (!int(data?.seq) || !int(data.t) || (data.digest !== undefined && !word(data.digest))) throw Error();
      previous = data;
    }
  } catch { error = 'Отметка недоступна. Показано всё доступное окно.'; }
  return {
    previous, error,
    opened(edition) {
      if (error) return error;
      if (edition.missing) return 'Из-за разрыва отметка не изменена. При повторном открытии события могут повториться.';
      try {
        const db = storage();
        if (db.getItem(key) !== raw) return 'Отметка изменилась в другой вкладке. Откройте хронику заново.';
        const next = JSON.stringify({ seq:edition.head, t:edition.now_minutes, digest:edition.digest });
        db.setItem(key, next);
        if (db.getItem(key) !== next) throw Error();
        return '';
      } catch { return 'Не удалось сохранить отметку в браузере.'; }
    },
  };
}

export const topics = {
  job:'Работа', hired:'Работа', quit:'Работа', move:'Переезд', district:'Переезд', home:'Переезд',
  dating:'Отношения', married:'Отношения', separated:'Отношения',
  draft:'Проект', published:'Проект', released:'Проект', died:'Жизнь', revived:'Жизнь',
};
export const sources = {
  action_resolved:'Подтверждённое действие',
  effects:'Прямое изменение в мире',
  god:'Изменение в редакторе',
  status_lost:'Возвращение в город',
  work_monthly:'Итог работы за месяц',
  died:'Запись о смерти',
};
const allowed = {
  action_resolved:['job','hired','quit','move','district','home','dating','married','separated','draft','published'],
  effects:['job','hired','quit','move','district','home','dating','married','separated','published'],
  god:['job','move','died','revived'], status_lost:['move'], work_monthly:['released'], died:['died'],
};

const publicKeys = {
  job:['role'], hired:['company'], move:['city'], district:['district'],
  draft:['project'], published:['project','title'], released:['work','title'],
};

function validFact(f, size) {
  if (!f || !Object.hasOwn(topics, f.kind)) return false;
  const keys = publicKeys[f.kind] || [];
  if (Object.keys(f).some(k => k !== 'kind' && !keys.includes(k))) return false;
  if (['dating','married','separated'].includes(f.kind)) return size === 2;
  if (f.kind === 'draft') return size === 2 && positive(f.project);
  if (f.kind === 'published') return size <= 2 && positive(f.project) && word(f.title);
  if (size !== 1) return false;
  switch (f.kind) {
    case 'job': return f.role === null || word(f.role);
    case 'hired': return positive(f.company);
    case 'move': return word(f.city);
    case 'district': return word(f.district);
    case 'released': return positive(f.work) && word(f.title);
    default: return true;
  }
}

export function editionFor(w, query, data, previous) {
  // Never silently consume a bad/cross-world response as a quiet interval.
  if (!sameWorld(w, query) || !sameWorld(data, query) || !same(data.ids,query.ids) ||
      !word(w.world_id) || !word(w.digest) || !memberIds(query.ids) ||
      ![data.head,data.floor,data.missing,data.pending,data.scanned,data.now_minutes].every(int) ||
      data.head-data.floor !== data.scanned+data.missing || data.pending>data.scanned ||
      data.scanned+data.missing>24000 ||
      !Array.isArray(data.rows) || data.rows.length>2048) throw Error('revision');
  const selected = new Set(query.ids);
  const rows = data.rows;
  const events = new Map();
  for (const row of rows) {
    if (!positive(row?.seq) || Object.keys(row).some(k => !['seq','t','date','people','fact','source'].includes(k)) ||
        row.seq <= data.floor || row.seq > data.head ||
        !int(row.t) || row.t > w.now_minutes || !memberIds(row.people) ||
        !row.people.some(id => selected.has(id)) || !row.people.every(id => w._by.has(id)) ||
        !Object.hasOwn(sources, row.source) || !validFact(row.fact, row.people.length) ||
        !allowed[row.source].includes(row.fact.kind) || row.date !== stamp(row.t)) throw Error('receipt');
    if (events.has(row.seq) && events.get(row.seq) !== row.t) throw Error('inconsistent time');
    events.set(row.seq,row.t);
  }
  if (events.size > data.scanned-data.pending) throw Error('coverage');
  const rewind = previous && (previous.seq > data.head || previous.t > data.now_minutes ||
    (previous.seq === data.head && previous.t === data.now_minutes && !!previous.digest && previous.digest !== data.digest));
  const mark = rewind ? null : previous;
  // Action clocks can run ahead of the journal head. When the world catches
  // up, newly due facts can have sequence numbers BELOW the previous cursor.
  return { ...data, rewind, mark, fresh: mark ?
    rows.filter(r => r.seq > mark.seq || r.t > mark.t) : rows };
}

export function stamp(t) {
  return new Date(Date.UTC(2019,0,1)+t*60000).toISOString().slice(0,16).replace('T',' ');
}
