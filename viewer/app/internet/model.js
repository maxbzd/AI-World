// The shell holds *references*, not copies of cards, account permissions or events.
// A browser profile is a UI workspace. It cannot select a resident to act for.
export const browsers = ['Chrome', 'Firefox', 'Safari', 'Microsoft Edge'];
export const sections = { apps: 'Приложения', recent: 'Недавние', saved: 'Закладки' };
export const pages = {
  home: ['Главная', 'Интернет', 'world'],
  site: ['Справочник жителей', 'Сайт', 'people'],
  cities: ['Города', 'Приложение', 'pin'],
  ages: ['Поколения', 'Приложение', 'stats'],
};

const plain = s => typeof s === 'string' && s.trim() && s.length <= 256;
const natural = n => Number.isSafeInteger(n) && n >= 0;
export const scoped = id => typeof id === 'string' && /^[a-zA-Z0-9_-]{1,128}$/.test(id);

export function currentName(list, id) {
  if (!scoped(id) || list?.current !== id || !Array.isArray(list.worlds)) return null;
  const matches = list.worlds.filter(x => x?.id === id);
  return matches.length === 1 && plain(matches[0].name) ? matches[0].name : null;
}

// Existing R6 world snapshot. No private text, addresses, images, finances,
// profession or list of followers is retained or added to the search index.
export function project(w) {
  if (!scoped(w?.world_id) || !natural(w.now_minutes) || !Array.isArray(w.residents)) return null;
  const names = new Map(), cities = new Map(), ages = new Map();
  const seen = new Set();
  let living = 0, noCity = 0, noAge = 0;
  for (const person of w.residents) {
    if (!natural(person?.id) || seen.has(person.id)) return null;
    seen.add(person.id);
    if (person.alive !== true) continue;
    living++;
    // The unversioned R6 directory is the only supported source. Explicit
    // audience restrictions or a malformed name never imply public visibility.
    if ((person.visibility === undefined || person.visibility === 'public') && plain(person.name)) {
      names.set(person.id, person.name);
    }
    if (plain(person.city)) cities.set(person.city, (cities.get(person.city) || 0) + 1);
    else noCity++;
    if (natural(person.age)) {
      const group = Math.min(80, Math.floor(person.age / 10) * 10);
      ages.set(group, (ages.get(group) || 0) + 1);
    } else noAge++;
  }
  return { id: w.world_id, minute: w.now_minutes, names, cities, ages, living, noCity, noAge };
}

export function card(data, key) {
  if (Object.hasOwn(pages, key)) return pages[key];
  if (!/^person:[0-9]+$/.test(key)) return null;
  const id = Number(key.slice(7));
  return key === 'person:' + id && data.names.has(id)
    ? [data.names.get(id), 'Профиль · №' + id, 'user'] : null;
}

function matches(s, query) {
  const norm = text => text.normalize('NFKC').toLowerCase().replaceAll('ё','е');
  return norm(s).includes(norm(query.trim()));
}
export function results(data, query, directory = false) {
  const exact = /^(?:№|#)?\s*(\d+)$/.exec(query.trim());
  if (exact) {
    const id = Number(exact[1]);
    return data.names.has(id) ? ['person:' + id] : [];
  }
  const keys = [];
  if (!directory) {
    for (const key of ['site', 'cities', 'ages']) {
      if (matches(pages[key][0] + ' ' + pages[key][1], query)) keys.push(key);
    }
  }
  for (const [id, name] of data.names) {
    if (matches(name + ' №' + id, query)) keys.push('person:' + id);
  }
  return keys;
}

const append = (refs, key, limit) => [key, ...refs.filter(x => x !== key)].slice(0, limit);
const entry = (key, parent = null) => ({ key, parent, focus: '', y: 0, query: '', count: 18, sort: false });
const profile = () => ({
  tabs: [], recent: [], saved: [], hidden: new Set(), frames: new Map(), active: null,
});

// Only a random session token and monotonic visit ID go into browser history.
// Losing the session, leaving this world, or switching simulated browsers must
// never reinterpret an old ID as a person in another workspace.
export class Session {
  constructor(data, token) {
    this.id = data.id;
    this.token = token;
    this.index = 0;
    this.seq = 0;
    this.personal = false;
    this.profiles = browsers.map(profile);
    this.refresh(data);
  }
  get desk() { return this.profiles[this.index]; }
  get frame() { return this.desk.frames.get(this.desk.active); }
  refresh(data) {
    if (data.id !== this.id) throw new Error('World mismatch');
    this.data = data;
    for (const desk of this.profiles) {
      for (const group of ['tabs', 'recent', 'saved']) {
        desk[group] = desk[group].filter(key => card(data, key));
      }
      for (const [token, frame] of desk.frames) {
        if (!card(data, frame.key)) desk.frames.delete(token);
      }
    }
  }
  open(key, asChild = true) {
    if (!card(this.data, key)) return null;
    const d = this.desk, token = this.token + '-' + (++this.seq);
    const frame = entry(key, asChild && this.frame ? d.active : null);
    d.frames.set(token, frame);
    if (d.frames.size > 64) d.frames.delete(d.frames.keys().next().value);
    this.restore(token);
    return token;
  }
  restore(token) {
    const d = this.desk, frame = d.frames.get(token);
    if (!frame) return false;
    d.active = token;
    if (frame.key !== 'home') {
      if (!d.tabs.includes(frame.key)) d.tabs = append(d.tabs, frame.key, 6);
      d.recent = append(d.recent, frame.key, 8);
    }
    return true;
  }
  choose(index) {
    if (!Number.isInteger(index) || !this.profiles[index]) return false;
    // Changing workspace replaces a history entry. The browser's previous
    // item can now belong to another workspace. Back must resolve locally.
    for (const frame of this.desk.frames.values()) {
      frame.localBack = true;
      frame.dossier = false;
    }
    this.index = index;
    if (!this.frame) this.open('home', false);
    return true;
  }
  save() {
    if (!this.personal || !this.frame || this.frame.key === 'home') return;
    const d = this.desk, k = this.frame.key;
    d.saved = d.saved.includes(k) ? d.saved.filter(x => x !== k) : append(d.saved, k, 24);
  }
}
