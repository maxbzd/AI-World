// Pure projection of one snapshot and one verified, bounded piece of the atlas.
// No changes to the simulation, browser storage or address history.
import { floorplan, unitType } from './floorplan.js';
import { cityKey, companyKind, companies, inhabitants, insideDistrict, kinds } from './venues.js';

const byKind = () => Object.fromEntries(Object.keys(kinds).map((kind) => [kind, []]));
const byId = (a, b) => a.id - b.id;
export const roomId = (building, floor, index) => [building, floor, index].join('/');

export function worldKey(world) {
  // Date, digest and resident count change during play; they are not a world ID.
  const id = world?.world_id ?? world?.id;
  return id == null && world?.seed == null ? null : JSON.stringify([id, world.seed]);
}

function unique(rows) {
  const map = new Map();
  if (!Array.isArray(rows)) return [];
  for (const row of rows) {
    if (!Number.isSafeInteger(row?.id) || row.id < 0) continue;
    // Even if one copy has moved or died, do not choose by input order.
    map.set(row.id, map.has(row.id) ? null : row);
  }
  return [...map.values()].filter(Boolean).sort(byId);
}

export function roster(world, city) {
  const key = worldKey(world);
  const groups = byKind();
  const people = new Map();
  if (key != null) {
    const residents = unique(world.residents).filter((r) => r.alive !== false);
    for (const r of residents) people.set(r.id, r);
    groups.flat = inhabitants({ residents }, city);
    const businesses = unique(world.businesses);
    for (const b of companies({ businesses }, city)) groups[companyKind(b)].push(b);
  }
  return { city: cityKey(city), key, groups, people };
}

// Never build a partial list when one anchor is missing: the change in capacity
// would silently move everybody else. Only the verified plans are addressable.
export function inventory(zone, districts, homes) {
  const plans = new Map();
  const slots = byKind();
  for (const home of homes.filter((h) => zone.ids.includes(h.id)).sort(byId)) {
    if (
      plans.has(home.id) ||
      home.name || home.church ||
      !/^(residential|apartments|yes|commercial|retail|office|flats)$/.test(home.type) ||
      !(home.area >= 400 && home.area < 4200 && home.floors >= 2 && home.floors <= 35) ||
      !insideDistrict(districts, zone.relation, home.x, home.z)
    ) return null;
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

// Street hits and the inventory are loaded independently. Do not trust an ID
// alone: a building part or a different outline must never inherit the occupants.
export function matches(stock, home, plan) {
  const entry = stock?.plans.get(home.id);
  return !!entry && entry.home.x === home.x && entry.home.z === home.z &&
    entry.home.type === home.type && entry.plan.floors === plan.floors &&
    entry.plan.outline === plan.outline;
}

function hash(text) {
  let n = 2166136261;
  for (let i = 0; i < text.length; i++) n = Math.imul(n ^ text.charCodeAt(i), 16777619);
  return n >>> 0;
}

// Ascending numeric ID has priority on collisions. Newer, higher IDs never
// displace incumbents. A removal can affect a probe chain, not another district.
export function allocate(roster, stock) {
  const rooms = new Map();
  const actors = new Map();
  if (stock && roster.key != null && stock.zone.city === roster.city) {
    const { city, district } = stock.zone;
    for (const [kind, slots] of Object.entries(stock.slots)) {
      const prefix = JSON.stringify([roster.key, city, district, kind]) + '/';
      const taken = new Uint8Array(slots.length);
      let free = slots.length;
      for (const actor of roster.groups[kind]) {
        if (!free) break;
        if (actor.district !== district) continue;
        let i = hash(prefix + actor.id) % slots.length;
        while (taken[i]) i = (i + 1) % slots.length;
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
