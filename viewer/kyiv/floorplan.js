import * as T from '../vendor/three.module.min.js';
import { kindFor } from './venues.js';

function clip(poly, axis, bound, sign) {
  const out = [];
  let a = poly.at(-1);
  for (const b of poly) {
    const from = (a[axis] - bound) * sign >= 0,
      to = (b[axis] - bound) * sign >= 0;
    if (from !== to) out.push(a.clone().lerp(b, (bound - a[axis]) / (b[axis] - a[axis])));
    if (to) out.push(b);
    a = b;
  }
  return out;
}
const area = (p) => Math.abs(T.ShapeUtils.area(p));
const path = (p) => 'M' + p.map((v) => v.x.toFixed(3) + ' ' + v.y.toFixed(3)).join('L') + 'Z';
const total = (p) => p.reduce((n, ring) => n + area(ring), 0);

// Work in the survey's local metre grid. Clip triangles rather than the whole
// ring so courtyards and concave outlines cannot get filled by a partition.
export function floorplan(home) {
  const primary = home.edges.reduce((best, e) => (e.len > (best?.len || 0) ? e : best), null);
  const angle = primary ? Math.atan2(primary.b.y - primary.a.y, primary.b.x - primary.a.x) : 0;
  const project = (poly) =>
    poly.map((v) => v.clone().sub(new T.Vector2(home.x, home.z)).rotateAround(new T.Vector2(), -angle));
  const outer = project(home.poly),
    holes = home.holes.map(project);
  const gross = area(outer) - total(holes);
  if (gross < 18) return null;
  const indices = T.ShapeUtils.triangulateShape(outer, holes);
  const vertices = [outer, ...holes].flat(),
    box = new T.Box2().setFromPoints(outer);
  const { x: w, y: h } = box.getSize(new T.Vector2());
  const cols = Math.min(32, Math.max(1, Math.round(w / 10.8))),
    rows = Math.min(24, Math.max(1, Math.round(h / 8.4)));
  const passages = [];
  const cells = new Map(),
    dx = w / cols,
    dy = h / rows;
  for (const face of indices) {
    const tri = face.map((i) => vertices[i]),
      bound = new T.Box2().setFromPoints(tri);
    const i0 = Math.max(0, Math.floor((bound.min.x - box.min.x) / dx)),
      i1 = Math.min(cols - 1, Math.floor((bound.max.x - box.min.x) / dx));
    const j0 = Math.max(0, Math.floor((bound.min.y - box.min.y) / dy)),
      j1 = Math.min(rows - 1, Math.floor((bound.max.y - box.min.y) / dy));
    for (let j = j0; j <= j1; j++)
      for (let i = i0; i <= i1; i++) {
        const x = box.min.x + i * dx,
          y = box.min.y + j * dy;
        let p = clip(clip(tri, 'x', x, 1), 'x', x + dx, -1);
        p = clip(clip(p, 'y', y, 1), 'y', y + dy, -1);
        if (p.length < 3 || area(p) < 1e-7) continue;
        // Reserve a two-metre aisle between rows. Only the part inside the
        // surveyed polygon counts toward common space.
        if (rows > 1 && dy > 6) {
          for (const [limit, sign] of [
            [y + 1, 1],
            [y + dy - 1, -1],
          ]) {
            if ((sign > 0 && j === 0) || (sign < 0 && j === rows - 1)) continue;
            const strip = clip(p, 'y', limit, -sign);
            if (strip.length >= 3 && area(strip) > 1e-7) passages.push(strip);
            p = clip(p, 'y', limit, sign);
          }
          if (p.length < 3 || area(p) < 1e-7) continue;
        }
        const id = i + j * cols;
        if (!cells.has(id)) cells.set(id, { id, i, j, x, y, parts: [], area: 0 });
        const unit = cells.get(id);
        unit.parts.push(p);
        unit.area += area(p);
      }
  }
  if (
    !cells.size ||
    Math.abs(total([...cells.values()].flatMap((c) => c.parts)) + total(passages) - gross) > 0.03
  )
    return null;
  // Merge small perimeter slivers only across shared segments.
  function common(a, b) {
    let len = 0;
    for (const p of a.parts)
      for (const q of b.parts) {
        for (let i = 0; i < p.length; i++)
          for (let j = 0; j < q.length; j++) {
            const s = p[i],
              t = p[(i + 1) % p.length],
              u = q[j],
              v = q[(j + 1) % q.length];
            for (const [axis, along] of [
              ['x', 'y'],
              ['y', 'x'],
            ]) {
              if (
                Math.max(
                  Math.abs(s[axis] - t[axis]),
                  Math.abs(s[axis] - u[axis]),
                  Math.abs(s[axis] - v[axis]),
                ) > 1e-5
              )
                continue;
              len += Math.max(
                0,
                Math.min(Math.max(s[along], t[along]), Math.max(u[along], v[along])) -
                  Math.max(Math.min(s[along], t[along]), Math.min(u[along], v[along])),
              );
            }
          }
      }
    return len;
  }
  for (const a of [...cells.values()].sort((a, b) => a.area - b.area)) {
    if (a.area >= 32 || !cells.has(a.id)) continue;
    let best = 0,
      target;
    for (const id of [a.id + 1, a.id - 1, a.id + cols, a.id - cols]) {
      const b = cells.get(id);
      if (!b) continue;
      const score = common(a, b);
      if (score > best) {
        best = score;
        target = b;
      }
    }
    if (target) {
      target.area += a.area;
      target.parts.push(...a.parts);
      cells.delete(a.id);
    }
  }
  const units = [...cells.values()].sort((a, b) => a.id - b.id);
  for (const unit of units) {
    unit.path = unit.parts.map(path).join('');
    const middle = new T.Vector2();
    for (const tri of unit.parts) {
      const center = tri.reduce((v, p) => v.add(p), new T.Vector2()).divideScalar(tri.length);
      middle.addScaledVector(center, area(tri) / unit.area);
    }
    unit.center = middle;
  }
  return {
    gross,
    hall: { parts: passages, area: total(passages), path: passages.map(path).join('') },
    units,
    outline: [outer, ...holes].map(path).join(''),
    viewBox: [box.min.x - 1, box.min.y - 1, w + 2, h + 2].join(' '),
    floors: Math.max(1, Math.round(home.floors)),
  };
}
export function unitType(home, floor, index) {
  const seed =
    (Math.imul(home.id, 1597334677) ^ Math.imul(floor, 3812015801) ^ Math.imul(index + 1, 2246822519)) >>> 0;
  const base = kindFor(home);
  let kind = base;
  if (floor === 1 && index > 0 && !/house$/.test(home.type))
    kind = ['cafe', 'shop', 'office', 'flat'][(index + home.id + (seed >>> 12)) & 3];
  if (floor > 1)
    kind = base === 'office' || (base !== 'flat' && floor <= 3 && seed % 3 === 0) ? 'office' : 'flat';
  return { kind, seed };
}
