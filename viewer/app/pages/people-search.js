// Public fields of one R6 snapshot. Never search a diary, a biography or a dossier.
import { norm } from '../core/translit.js';
import { cityName, profOf, PROF } from '../core/dict.js';

const collate = new Intl.Collator('ru', { numeric: true });
export const byText = (a, b) => collate.compare(a, b);
const lower = s => String(s ?? '').normalize('NFC').toLowerCase().replace(/ё/g, 'е');
const words = s => lower(s).match(/[\p{L}\p{M}\d]+(?:\+{1,2}|#)?/gu) || [];
const endings = /(?:иями|ями|ами|ого|его|ому|ему|ими|ыми|иях|иям|ой|ый|ий|ая|яя|ую|юю|ое|ее|ие|ые|ым|им|ых|их|ах|ях|ов|ев|ей|ам|ям|ом|ем|а|я|ы|и|у|ю|е|ь)$/u;

// Limited inflections, not an inference about the resident's work. A short
// common root is not a match (e.g. "мир" is not the occupation "миротворец").
function token(word) {
  // Даритель → дарителя; продавец → продавца, кравець → кравця.
  // Only drop е before terminal ц after a consonant. No arbitrary inner edits.
  const stem = /^[а-яіїєґ]+$/u.test(word)
    ? word.replace(endings, '').replace(/([бвгґджзклмнпрстфхцчшщ])ец$/u, '$1ц')
    : word;
  return { word, stem: stem.length >= 4 ? stem : word, phonetic: norm(word) };
}

export function rowsOf(w) {
  const source = w.residents || [];
  const counts = new Map();
  for (const r of source) counts.set(r?.id, (counts.get(r?.id) || 0) + 1);
  return source.filter(r => Number.isSafeInteger(r?.id) && r.id > 0 && counts.get(r.id) === 1).map(r => {
    const prof = typeof r.profession === 'string' ? r.profession : '';
    const custom = !!prof && !Object.hasOwn(PROF, prof);
    const profRu = !Object.hasOwn(r, 'profession') ? 'Занятие не указано' :
      custom ? prof : profOf(prof, r.age);
    const cityRu = cityName(r.city);
    const name = words(r.name);
    const tokens = new Set([...name, ...words(r.city), ...words(cityRu),
      ...words(prof), ...words(profRu)]);
    return {
      r, id: r.id, name: r.name || 'Без имени', age: Number.isFinite(r.age) ? r.age : '—', alive: r.alive !== false, city: r.city, cityRu,
      prof, profRu, custom, nw: r.net_worth_uah || 0, mood: r.body?.mood ?? 0,
      followers: r.followers || 0, ties: (r.relations || []).length, district: r.district,
      key: name.join(' '), tokens: [...tokens].map(token),
    };
  });
}

function match(query, words, flex) {
  let score = 0;
  for (const item of words) {
    if (item.word === query.word) return 5;
    if (query.word.length >= 2 && item.phonetic === query.phonetic) score = 4;
    if (flex && query.stem === item.stem) score = Math.max(score, 3);
    if (item.word.startsWith(query.word) ||
        (query.phonetic.length >= 3 && item.phonetic.startsWith(query.phonetic))) {
      score = Math.max(score, 1);
    }
  }
  return score;
}

export function search(rows, query, flex = true) {
  if (!query.trim()) return rows;
  const terms = words(query);
  if (!terms.length) return [];
  const numbered = terms.filter(t => /^\d+$/.test(t));
  const tokens = terms.filter(t => !/^\d+$/.test(t)).map(token);
  const fullName = tokens.map(t => t.word).join(' ');
  // A standalone number or an explicit №/# always denotes the exact ID.
  // A free title may also contain a number: «мастер 5 разряда».
  const strict = !tokens.length || /(?:№|(?:^|\s)#)\s*\d/u.test(query);
  const matches = [];
  for (const row of rows) {
    if (!numbered.every(n => Number(n) === row.id ||
        (!strict && row.tokens.some(t => t.word === n)))) continue;
    let rank = row.key === fullName ? 1000 : 0;
    if (numbered.some(n => Number(n) === row.id)) rank += 2000;
    let pass = true;
    for (const t of tokens) {
      const points = match(t, row.tokens, flex);
      if (!points) { pass = false; break; }
      rank += points;
    }
    if (pass) matches.push({ ...row, rank });
  }
  return matches.sort((a, b) => b.rank - a.rank);
}

export function filter(rows, f, group) {
  const [min, max] = f.age ? f.age.split('-').map(Number) : [0, Infinity];
  const list = rows.filter(x => {
    if (group && !group.has(x.id)) return false;
    if (f.city && x.city !== f.city) return false;
    if (f.prof && x.prof !== f.prof) return false;
    if (f.age && !(x.age >= min && x.age <= max)) return false;
    if (f.kind === 'custom' && !x.custom) return false;
    if (f.kind === 'staff' && !x.r.employer) return false;
    if (f.kind === 'owner' && !x.r.owns_businesses?.length) return false;
    if (f.kind === 'part_time' && x.r.occupation?.schedule !== 'part_time') return false;
    switch (f.status) {
      case 'all': return true;
      case 'alive': return x.alive;
      case 'dead': return !x.alive;
      case 'watch': return x.r.observed;
      default: return x.r[f.status] && (x.alive || f.status === 'has_drafts');
    }
  });
  const { key, dir } = f.sort;
  const value = x => key === 'city' ? x.cityRu : key === 'status' ? Number(x.alive) : x[key];
  list.sort((a, b) => {
    const x = value(a), y = value(b);
    return (typeof x === 'string' ? byText(x, y) : x - y) * dir || a.id - b.id;
  });
  // Stable sort by relevance *after* the user key. Capital cannot bury an exact name.
  return search(list, f.q);
}

// One equal ticket per living candidate. No popularity weights. When a smaller
// filter runs out, only its members re-enter the draw. This never advances Sim.
export function picker(random = Math.random, id = null) {
  const key = id && 'aiw.people.draw:' + id;
  const seen = new Set();
  let last;
  if (key) {
    try {
      const stored = JSON.parse(sessionStorage.getItem(key));
      if (Array.isArray(stored)) for (const n of stored) {
        if (Number.isSafeInteger(n) && n > 0) { seen.add(n); last = n; }
      }
    } catch { /* private windows: keep the current page's draw in memory */ }
  }
  return rows => {
    const pool = rows.filter(x => x.alive);
    if (!pool.length) return null;
    let available = pool.filter(x => !seen.has(x.id));
    if (!available.length) {
      for (const x of pool) seen.delete(x.id);
      available = pool.length === 1 ? pool : pool.filter(x => x.id !== last);
    }
    const selected = available[Math.floor(random() * available.length)];
    last = selected.id;
    seen.add(last);
    if (key) {
      try { sessionStorage.setItem(key, JSON.stringify([...seen])); } catch { /* memory only */ }
    }
    return { selected, total: pool.length, eligible: available.length };
  };
}
