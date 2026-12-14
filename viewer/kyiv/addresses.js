// Pure projection of one snapshot and one verified, bounded piece of the atlas.
// No changes to the simulation, browser storage or address history.
import { floorplan, unitType } from './floorplan.js';
import { cityKey, companyKind, insideDistrict, kinds, recordCity } from './venues.js';

const byKind = () => Object.fromEntries(Object.keys(kinds).map((kind) => [kind, []]));
const byId = (a, b) => a.id - b.id;
export const roomId = (building, floor, index) => [building, floor, index].join('/');

export function worldKey(world) {
  // Date, digest and resident count change during play; they are not a world ID.
  const id = world?.world_id ?? world?.id;
  if ((typeof id === 'string' && id.trim()) || Number.isSafeInteger(id)) return JSON.stringify(['id', id]);
  const seed = world?.seed;
  if ((Number.isInteger(seed) && seed >= 0) || (typeof seed === 'string' && /^\d+$/.test(seed)))
    return JSON.stringify(['seed', String(seed)]);
  return null;
}

function indexRows(rows) {
  const map = new Map();
  if (!Array.isArray(rows)) return map;
  for (const row of rows) {
    if (!Number.isSafeInteger(row?.id) || row.id < 0) continue;
    // Even if one copy has moved or died, do not choose by input order.
    map.set(row.id, map.has(row.id) ? null : row);
  }
  return map;
}

export function roster(world, city) {
  city = cityKey(city);
  const key = worldKey(world);
  const groups = byKind();
  const people = indexRows(key == null ? [] : world.residents);
  for (const [id, r] of people) {
    if (r?.alive !== true) people.delete(id);
    else if (recordCity(r) === city) groups.flat.push(r);
  }
  for (const b of indexRows(key == null ? [] : world.businesses).values()) {
    if (b?.open === true && !b.closed && recordCity(b) === city) groups[companyKind(b)].push(b);
  }
  // The server normally sends records in ID order. Check, rather than sorting
  // the entire world just to find people in one city.
  for (const rows of Object.values(groups))
    if (rows.some((row, i) => i && rows[i - 1].id > row.id)) rows.sort(byId);
  return { city, key, groups, people };
}

export function actorById(rows, id) {
  let lo = 0,
    hi = rows.length;
  while (lo < hi) {
    const mid = (lo + hi) >>> 1;
    if (rows[mid].id < id) lo = mid + 1;
    else hi = mid;
  }
  return rows[lo]?.id === id ? rows[lo] : undefined;
}

// Search across record metadata, but never create thousands of DOM options.
export const galleryPageSize = 24;
const normalize = (s) => s.normalize('NFC').toLowerCase().replaceAll('ё', 'е').trim();
export function galleryPage(rows, query, page) {
  const q = normalize(query);
  if (/^(?:[#№]\s*)?\d+$/.test(q)) {
    const row = actorById(rows, Number(q.replace(/^[#№]\s*/, '')));
    return { rows: row ? [row] : [], page: 0, total: Number(!!row) };
  }
  const matches = q
    ? rows.filter((row) => typeof row.name === 'string' && normalize(row.name).includes(q))
    : rows;
  const total = matches.length;
  page = Math.max(0, Math.min(page, Math.ceil(total / galleryPageSize) - 1));
  const from = page * galleryPageSize;
  return { rows: matches.slice(from, from + galleryPageSize), page, total };
}

// Never build a partial list when one anchor is missing: the change in capacity
// would silently move everybody else. Only the verified plans are addressable.
export function inventory(zone, districts, homes) {
  const plans = new Map();
  const slots = byKind();
  for (const home of homes.filter((h) => zone.ids.includes(h.id)).sort(byId)) {
    if (
      plans.has(home.id) ||
      home.name ||
      home.church ||
      !/^(residential|apartments|yes|commercial|retail|office|flats)$/.test(home.type) ||
      !(home.area >= 400 && home.area < 4200 && home.floors >= 2 && home.floors <= 35) ||
      !insideDistrict(districts, zone.relation, home.x, home.z)
    )
      return null;
    const plan = floorplan(home);
    if (!plan?.units.length || !plan.units.every((u) => Number.isFinite(u.area))) return null;
    plans.set(home.id, { home, plan });
    for (let floor = 1; floor <= plan.floors; floor++) {
      plan.units.forEach((unit, index) => {
        if (unit.area < 18) return;
        const { kind } = unitType(home, floor, index);
        slots[kind].push({ building: home.id, floor, index });
      });
    }
  }
  return plans.size === zone.ids.length ? { zone, plans, slots } : null;
}

// Street hits and the inventory are loaded independently. Reuse the plan only
// for the exact original geometry, not a similarly numbered building part.
// Shape (not terrain or season) determines the partition.
const sameRing = (a, b) =>
  a.length === b.length && a.every((p, i) => p.x === b[i].x && p.y === b[i].y);
export function verifiedPlan(stock, home) {
  const entry = stock?.plans.get(home.id);
  if (!entry || home.name || home.church) return null;
  const original = entry.home;
  if (
    original === home ||
    (original.x === home.x &&
      original.z === home.z &&
      original.type === home.type &&
      original.floors === home.floors &&
      sameRing(original.poly, home.poly) &&
      original.holes.length === home.holes.length &&
      original.holes.every((ring, i) => sameRing(ring, home.holes[i])))
  )
    return entry.plan;
  return null;
}

function hash(text) {
  let n = 2166136261;
  for (let i = 0; i < text.length; i++) n = Math.imul(n ^ text.charCodeAt(i), 16777619);
  return n >>> 0;
}

function gcd(a, b) {
  while (b) {
    const remainder = a % b;
    a = b;
    b = remainder;
  }
  return a;
}
function stride(n, salt) {
  if (n < 2) return 1;
  let step = 1 + salt % (n - 1);
  while (gcd(n, step) !== 1) step++;
  return step;
}

// The first choices permute IDs modulo the capacity. Every ID in a run of at
// most that many consecutive IDs starts at a different slot. For sparse IDs
// that do collide, each gets its own full-cycle probe, avoiding shared chains.
export function allocate(roster, stock) {
  const rooms = new Map();
  const actors = new Map();
  if (stock && roster.key != null && stock.zone.city === roster.city) {
    const { city, district } = stock.zone;
    for (const [kind, slots] of Object.entries(stock.slots)) {
      const count = slots.length;
      if (!count) continue;
      const salt = hash(JSON.stringify([roster.key, city, district, kind]));
      const offset = salt % count;
      const spread = stride(count, hash(String(salt)));
      const taken = new Uint8Array(count);
      let free = count;
      for (const actor of roster.groups[kind]) {
        if (!free) break;
        if (actor.district !== district) continue;
        let i = (offset + (actor.id % count) * spread) % count;
        if (taken[i]) {
          const step = stride(count, hash(salt + '/' + actor.id));
          while (taken[i]) i = (i + step) % count;
        }
        taken[i] = 1;
        const slot = slots[i];
        rooms.set(roomId(slot.building, slot.floor, slot.index), actor);
        actors.set(kind + '/' + actor.id, slot);
        free--;
      }
    }
  }
  return { rooms, actors };
}
