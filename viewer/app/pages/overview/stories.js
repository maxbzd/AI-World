// A selection from public records, not an inference engine. No diary, raw event,
// conversation or private project history is an input to this projection.
import { addDays, nd } from '../../core/util.js';

export const MAX_HEROES = 5;
const TOPICS = new Map([
  ['culture', 'Культура'], ['company', 'Компании'], ['market', 'Биржа'],
  ['invest', 'Инвестиции'], ['move', 'Переезды'], ['world', 'В мире'],
]);

const idOK = id => Number.isSafeInteger(id) && id > 0;
const ids = a => Array.isArray(a) ? [...new Set(a.filter(idOK))] : [];
const nonempty = v => typeof v === 'string' && v.trim().length > 0;
function validDay(d) {
  if (typeof d !== 'string' || !/^\d{4}-\d\d-\d\d$/.test(d)) return false;
  const t = Date.parse(d);
  return Number.isFinite(t) && new Date(t).toISOString().slice(0, 10) === d;
}

export function saveKey(w) {
  return nonempty(w.world_id) ? 'save:' + w.world_id : 'seed:' + w.seed;
}

export function matches(w, feed) {
  if (!feed || w.date !== feed.date || !Array.isArray(feed.items)) return false;
  const m = feed.overview;
  // Older servers do not supply a save stamp or public project shelf.
  return !m || ((w.world_id ?? null) === m.world_id && Number(m.seed) === w.seed);
}

export function heroes(list, w) {
  return ids(list).filter(id => w._by.has(id)).slice(0, MAX_HEROES);
}

function fromNews(i) {
  if (!i || !TOPICS.has(i.kind) || !nonempty(i.headline) || !nonempty(i.id) ||
      !/^\d+-\d+$/.test(i.id) || ![1,2,3].includes(i.importance)) return null;
  const closed = i.kind === 'company' && i.icon === '📉' && i.headline.endsWith('» закрылась');
  return {
    key: 'n' + i.id, id: i.id, date: i.date, topic: TOPICS.get(i.kind),
    kind: i.kind, importance: i.importance, title: i.headline,
    body: nonempty(i.body) ? i.body : '', closed,
    people: ids(i.people), firms: ids(i.businesses),
  };
}

// The collapsed R6 ledger must not reintroduce a future or private headline.
export function archiveNews(w,feed) {
  if (!matches(w,feed) || !validDay(w.date)) return [];
  return feed.items.filter(i=>fromNews(i) && validDay(i.date) && i.date<=w.date);
}

function fromPublication(p) {
  if (!p || (p.stage != null && p.stage !== 'published') || !idOK(p.id) || !idOK(p.owner) || !nonempty(p.title) ||
      !nonempty(p.need) || !validDay(p.created) || p.created > p.published ||
      !Number.isSafeInteger(p.fee_uah) || p.fee_uah < 0 ||
      !Number.isSafeInteger(p.users) || p.users < 0) return null;
  return {
    key: 'p' + p.id, id: p.id, date: p.published, created: p.created,
    kind: 'project', topic: 'Идеи', importance: p.users ? 3 : 2,
    title: p.title, body: p.need,
    users: p.users, price: p.fee_uah, people: ids([p.owner, p.partner]), firms: [],
  };
}

// Only the public receipt from the world snapshot. A founder's investment,
// the price of a share or an advertised course is never proof of a purchase.
function firstSale(b, byIdea) {
  const p = b?.pilot, first = p?.first;
  if (!first || !idOK(b.id) || !idOK(p.idea) || !idOK(p.sold) || !nonempty(b.name) ||
      first.event !== 'service_sale' || first.kind !== 'company' || first.company_id !== b.id ||
      !validDay(first.date) || !idOK(first.price_minor)) return null;
  const publication = byIdea.get(p.idea);
  // Do not infer that the current owner sold it or that the buyer used the idea directly.
  const author = publication?.date <= first.date ? publication.people : [];
  return {
    key: 's' + b.id, kind: 'service', topic: 'Практикум', importance: 3,
    id: b.id, date: first.date, people: author, firms: [b.id],
    title: 'Первое место на практикуме «' + b.name + '» продано',
    body: 'Идея №' + p.idea + ' · Цена первого занятия: ' + nd(first.price_minor / 100, 2) + ' ₴',
  };
}

const overlaps = (a,b) => a.some(id => b.includes(id));
const related = (a,b) => overlaps(a.firms, b.firms) || overlaps(a.people, b.people);

// Each earlier link must share an explicit entity with the lead, not merely
// with a neighbour. Date ties are not evidence of order or causality.
export function selectStories(w, feed, { pinned = [], focus = null, days = 30 } = {}) {
  if (!matches(w, feed) || !validDay(w.date) || ![7,30,90].includes(days)) return [];
  const from = addDays(w.date, 1 - days);
  const shelf = feed.overview?.publications;
  const publications = (Array.isArray(shelf) ? shelf.map(fromPublication) : []).filter(Boolean);
  const byIdea = new Map(publications.filter(p => validDay(p.date)).map(p => [p.id, p]));
  const sales = Array.isArray(w.businesses) ? w.businesses.map(b => firstSale(b, byIdea)) : [];
  const records = [...sales, ...feed.items.map(fromNews), ...publications];
  const seen = new Set();
  const available = records.filter(r => {
    if (!r || seen.has(r.key) || !validDay(r.date) || r.date < from || r.date > w.date ||
        (focus != null && !r.people.includes(focus))) return false;
    seen.add(r.key);
    return true;
  }).sort((a,b) => b.date.localeCompare(a.date));

  const stories = [], usedTopics = new Set();
  let rest = available;
  while (rest.length && stories.length < 3) {
    // Because rest is newest first, the last date stored is the oldest.
    // Avoid scanning all 400 possible matches for each candidate.
    const early = new Map();
    const keys = r => [...r.people.map(id=>'r'+id), ...r.firms.map(id=>'c'+id)];
    for (const r of rest) for (const key of keys(r)) early.set(key,r.date);
    let best = -1, lead;
    for (const r of rest) {
      const score = (overlaps(r.people, pinned) ? 100 : 0) + r.importance * 10
        + (usedTopics.has(r.kind) ? 0 : 12)
        + (r.kind === 'service' ? 6 : r.kind === 'project' || r.closed ? 5 : 0)
        + (keys(r).some(key => early.get(key) < r.date) ? 3 : 0);
      if (score > best) { best = score; lead = r; }
    }
    usedTopics.add(lead.kind);
    const prior = rest.filter(x => x.date < lead.date && related(lead, x)).slice(0, 2).reverse();
    stories.push({ lead, prior });
    rest = rest.filter(r => r !== lead && !related(lead, r));
  }
  return stories;
}
