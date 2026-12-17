// Geometry comes only from the shipped city pack. A focus point is for the camera,
// never a company address. "other" is an aggregate, not one polygon.
import { zonesFor, insideDistrict } from '../../kyiv/venues.js';

export const cities = new Map([['kyiv', 'Киев'], ['warsaw', 'Варшава']]);
const flat = pair => Array.isArray(pair) && pair.length >= 6 && pair.length <= 100000 && pair.length % 2 === 0 && pair.every(Number.isFinite);
export function area(city, district, atlas) {
  if (!cities.has(city) || district === 'other' || !Array.isArray(atlas?.districts)) return null;
  const {relation:rel, cell} = zonesFor(city)?.get(district) || {};
  const rows = atlas.districts.filter(row => Array.isArray(row) && row[0] === rel);
  if (!rel || rows.length !== 1) return null;
  const [, name, parts, x, z] = rows[0];
  if (typeof name!=='string' || !name.trim() || !Array.isArray(parts) || !parts.length || !parts.every(flat)) return null;
  const inside = (u, v) => Number.isFinite(u) && Number.isFinite(v) && insideDistrict(rows, rel, u, v);
  // Some district centroids fall in forest. Prefer the middle of the
  // representative *cell* (not a building or GPS point) if verified inside.
  const framing = cell?.split('_').map(v => (Number(v)+0.5)*atlas.size);
  let center = Array.isArray(atlas.cells) && atlas.cells.includes(cell) &&
    framing?.length===2 && inside(...framing) ? framing : null;
  if(!center && inside(x,z))center=[x,z];
  if (!center) {
    // Concave districts can have their arithmetic mean in a different district.
    const ring = parts.reduce((a,b) => a.length > b.length ? a : b);
    const xs = ring.filter((_,i) => i%2===0), zs = ring.filter((_,i) => i%2===1);
    const u = Math.min(...xs), v = Math.min(...zs), dx = Math.max(...xs)-u, dz = Math.max(...zs)-v;
    let radius = Infinity;
    for (let i=1; i<16; i++) for (let j=1; j<16; j++) {
      const d = (i-8)**2+(j-8)**2;
      if (d >= radius) continue;
      const a = u + dx*i/16, b = v + dz*j/16;
      if (inside(a,b)) { center=[a,b]; radius=d; }
    }
  }
  if (!center) return null;
  return { name, center, parts };
}
export function byFilter(points, {query='', district='', open=false}={}) {
  const text = query.normalize('NFC').toLowerCase().trim();
  return points.filter(p =>
    (!district || p.district === district) && (!open || p.open_now === true) &&
    (text === '' || [p.name,p.category].some(s=>s.normalize('NFC').toLowerCase().includes(text))
      || '#'+p.business === text))
    .sort((a,b) => a.name.localeCompare(b.name,'ru') || a.business-b.business);
}
export function clock(n) {
  return [Math.floor(n/60),n%60].map(v=>String(v).padStart(2,'0')).join(':');
}
export function hoursLabel(h) {
  return !h ? 'Часы неизвестны' : clock(h.start)+'–'+clock(h.end)+(h.end<h.start?' · до утра':'');
}
export function linked(a,b) {
  return a.world_id===b.world_id && a.revision===b.revision && a.now_minute===b.now_minute;
}
