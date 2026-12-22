import { crownGeometry } from './canopy.js';
// A moving window of source geometry. Cell IDs are identical to the ones
// used by the street layer. Nothing here is baked into per-city textures.
import * as T from '../vendor/three.module.min.js';
import { random, readCell } from './ground.js';
import { profile } from './cities.js';
import { blockFragment, furnitureVertex, furnitureFragment } from './panorama.js';
import { equipment, surveyVertex } from './survey.js';
import { mobility } from './mobility.js';
import { districtLandmarks, customSites, roosevelt } from './boroughSites.js';

const size = 640;
const paths = new Set(['pedestrian', 'footway', 'steps', 'cycleway', 'path']);
const rails = new Set(['rail', 'tram', 'light_rail']);
const fill = {
  residential: '#9d4700',
  industrial: '#8a0600',
  wood: '#78ff00',
  park: '#a2f000',
  plaza: '#ca0000',
  parking: '#700000',
  sport: '#984500',
  sand: '#da1000',
  water: '#560000',
};
const hash = (x, z) =>
  (Math.imul(Math.round(x * 10), 73856093) ^ Math.imul(Math.round(z * 10), 19349663)) >>> 0;
function trace(g, p) {
  g.moveTo(p[0] * 0.1, p[1] * 0.1);
  for (let j = 2; j < p.length; j += 2) g.lineTo(p[j] * 0.1, p[j + 1] * 0.1);
}
function paint(g, p, w, tint) {
  g.beginPath();
  trace(g, p);
  g.lineWidth = w;
  g.strokeStyle = tint;
  g.stroke();
}
function land(g, loops, tint) {
  g.beginPath();
  for (const p of loops)
    if (p.length >= 6) {
      trace(g, p);
      g.closePath();
    }
  g.fillStyle = tint;
  g.fill('evenodd');
}
function lot(g, p, sport) {
  let longest = 0,
    yaw = 0;
  for (let i = 2; i < p.length; i += 2) {
    const x = p[i] - p[i - 2],
      z = p[i + 1] - p[i - 1],
      len = x * x + z * z;
    if (len > longest) {
      longest = len;
      yaw = Math.atan2(z, x);
    }
  }
  if (longest < 180 * 180) return;
  const c = Math.cos(yaw),
    s = Math.sin(yaw);
  let l = Infinity,
    r = -l,
    b = l,
    t = -l;
  for (let i = 0; i < p.length; i += 2) {
    const x = 0.1 * (p[i] * c + p[i + 1] * s),
      z = 0.1 * (p[i + 1] * c - p[i] * s);
    l = Math.min(l, x);
    r = Math.max(r, x);
    b = Math.min(b, z);
    t = Math.max(t, z);
  }
  g.save();
  g.clip('evenodd');
  g.rotate(yaw);
  if (sport) {
    const w = r - l,
      d = t - b;
    g.fillStyle = w > 55 ? '#82c700' : '#645830';
    g.fillRect(l, b, w, d);
    g.strokeStyle = '#eb1400';
    g.lineWidth = 0.42;
    g.strokeRect(l + 1, b + 1, w - 2, d - 2);
    g.strokeRect(l + w * 0.5, b + 1, 0.15, d - 2);
    if (w > 48) {
      g.beginPath();
      g.arc(l + w * 0.5, b + d * 0.5, Math.min(8, d * 0.16), 0, Math.PI * 2);
      g.stroke();
      for (const x of [l + 1, r - w * 0.16 - 1]) g.strokeRect(x, b + d * 0.22, w * 0.16, d * 0.56);
    }
  } else {
    const rand = random(hash(l, b));
    for (let z = b + 5; z < t - 2; z += 16) {
      g.fillStyle = '#c70000';
      g.fillRect(l, z, r - l, 0.41);
      for (let x = l; x < r - 2; x += 3) {
        g.fillStyle = '#b20000';
        g.fillRect(x, z - 5, 0.35, 10);
        for (const sign of [-1, 1])
          if (rand() < 0.6) {
            g.fillStyle = rand() < 0.55 ? '#430000' : '#c10000';
            g.fillRect(x + 0.49, z + sign * 0.43, 1.93, sign * 4.1);
          }
      }
    }
  }
  g.restore();
}

// R = paving luminance, G = planting, B = road or path coverage.
function streets(g, roads) {
  g.lineCap = g.lineJoin = 'round';
  roads.sort((a, b) => a[2] - b[2] || a[1] - b[1]);
  for (const raised of [0, 1]) {
    const layer = roads.filter((row) => row[2] === raised);
    for (const [type, w, , , p] of layer) {
      if (rails.has(type)) continue;
      paint(g, p, w * 0.1 + (paths.has(type) ? 1 : 5.4), paths.has(type) ? '#ad0046' : '#bf0057');
    }
    for (const [type, w, , , p] of layer) {
      if (rails.has(type)) {
        paint(g, p, 3.8, '#534413');
        paint(g, p, 1.7, '#a11112');
        continue;
      }
      const foot = paths.has(type);
      paint(g, p, Math.max(1.8, w * 0.1), foot ? '#cf0030' : w >= 86 ? '#4800ff' : '#5900ea');
    }
    g.lineCap = 'butt';
    for (const [type, w, , , p, one] of layer) {
      if (w < 72 || rails.has(type) || paths.has(type)) continue;
      g.setLineDash(one ? [3, 6] : []);
      paint(g, p, w > 103 ? 0.49 : 0.34, one ? '#c300ff' : '#be00ff');
      if (w > 115) {
        g.setLineDash([2.8, 5]);
        for (const sign of [-1, 1]) {
          const q = [];
          for (let i = 0; i < p.length; i += 2) {
            const a = Math.max(0, i - 2),
              b = Math.min(i + 2, p.length - 2);
            const dx = p[b] - p[a],
              dz = p[b + 1] - p[a + 1],
              k = (sign * w * 0.25) / (Math.hypot(dx, dz) || 1);
            q.push(p[i] - dz * k, p[i + 1] + dx * k);
          }
          paint(g, q, 0.35, '#d100ff');
        }
      }
      g.setLineDash([]);
    }
    g.lineCap = 'round';
  }
}

function buildingMesh(uniforms, cx, cz, props) {
  let trimCount = 0,
    serviceCount = 0;
  const widths = [];
  const positions = [],
    uv = [];
  function point(x, y, z, u, v, h, seed, width = 0) {
    widths.push(width);
    positions.push(x, y, z);
    uv.push(u, v, h, seed);
  }
  function building(row, x, z, h, ground, seed, box) {
    const ring = row[7],
      holes = row[8] || [];
    const base = ground(x, z),
      top = base + h,
      loops = [ring, ...holes].filter((p) => p.length >= 6);
    const corners = loops.map((p) => {
      const v = [];
      for (let j = 0; j < p.length; j += 2) v.push(new T.Vector2(p[j] / 10, p[j + 1] / 10));
      return v;
    });
    const quad = ring.length === 8 && !holes.length;
    const faces = quad
      ? [
          [0, 1, 2],
          [0, 2, 3],
        ]
      : T.ShapeUtils.triangulateShape(corners[0], corners.slice(1));
    if (!faces.length) return false;
    let ridge = null;
    const p = corners[0];
    const a = p[0].distanceTo(p[1]),
      b = p[1].distanceTo(p[2]);
    const distance = Math.hypot(x - cx, z - cz);
    // Project roofing panels on the longest footprint edge.
    let ux = 1,
      uz = 0,
      longest = 0;
    for (let i = 0; i < p.length; i++) {
      const next = p[(i + 1) % p.length],
        dx = next.x - p[i].x,
        dz = next.y - p[i].y;
      const l = dx * dx + dz * dz;
      if (l > longest) {
        longest = l;
        ux = dx;
        uz = dz;
      }
    }
    const norm = Math.sqrt(longest) || 1;
    ux /= norm;
    uz /= norm;
    const roof = (v, dy) =>
      point(v.x, top + dy, v.y, (v.x - x) * ux + (v.y - z) * uz, (v.y - z) * ux - (v.x - x) * uz, h, seed);
    const cottage = h < 13.6 && Math.max(a, b) < 28 && Math.min(a, b) > 4.8 && row[5] !== 'flat';
    if (quad && cottage && (seed > 0.28 || row[5] === 'gabled')) {
      const i = a < b ? 0 : 1;
      ridge = [p[i].clone().lerp(p[i + 1], 0.5), p[i + 2].clone().lerp(p[(i + 3) % 4], 0.5)];
      const rise = Math.min(3.2, Math.min(a, b) * 0.265);
      for (let side = 0; side < 2; side++) {
        const j = (i + 2 * side) % 4,
          k = (j + 1) % 4,
          l = (j + 2) % 4;
        const emit = roof;
        emit(p[j], 0);
        emit(p[k], 0);
        emit(ridge[side], rise);
        for (const [v, dy] of [
          [p[k], 0],
          [p[l], 0],
          [ridge[side], rise],
          [p[l], 0],
          [ridge[1 - side], rise],
          [ridge[side], rise],
        ])
          emit(v, dy);
      }
      if (seed > 0.71) box(x, top + rise, z, 0.8, 2.5, 0.94, 0x925841);
    } else {
      const all = corners.flat();
      const start = positions.length / 3;
      for (const tri of faces) for (const k of tri) roof(all[k], 0);
      // Share the surveyed roof fitting code. Select the most spacious
      // triangle so that courtyards and concave roofs never receive a unit.
      if (h > 7 && norm > 9 && distance < 885 && serviceCount < 950) {
        const choice = (hash(x, z) % 1009) / 1009;
        if (choice > 0.16 && (distance < 510 || choice > 0.57)) {
          const count = props.boxes.length;
          equipment(
            positions,
            start,
            positions.length / 3,
            h < 17 ? 0.45 + 0.54 * choice : choice,
            props.boxes,
            props.drums,
            -Math.atan2(uz, ux),
          );
          if (props.boxes.length > count) serviceCount++;
        }
      }
    }
    const trim = !ridge && h >= 7 && distance < 760 && norm > 8;
    for (const verts of corners) {
      const inward = T.ShapeUtils.isClockWise(verts) === (verts === corners[0]) ? -1 : 1;
      for (let j = 0; j < verts.length; j++) {
        const v = verts[j],
          w = verts[(j + 1) % verts.length],
          span = v.distanceTo(w);
        if (span < 0.12) continue;
        if (trim && span > 3.1 && trimCount < 12500) {
          // Stone coping. Offset into the roof, also along courtyard edges.
          const depth = (Math.min(0.68, span * 0.09) * inward) / span,
            dx = -(w.y - v.y) * depth,
            dz = (w.x - v.x) * depth;
          for (const k of [0, 1, 2, 0, 2, 3]) {
            const pt = k === 1 || k === 2 ? w : v;
            point(pt.x + (k >= 2 ? dx : 0), top + 0.16, pt.y + (k >= 2 ? dz : 0), 0, 0, h, seed, -1);
          }
          trimCount++;
        }
        const low = Math.min(base - 2, ground(v.x, v.y) - 0.7, ground(w.x, w.y) - 0.7);
        for (const k of [0, 1, 2, 0, 2, 3]) {
          const pt = k === 1 || k === 2 ? w : v,
            y = k >= 2 ? top : low;
          point(pt.x, y, pt.y, pt === v ? 0 : span, y - base, h, seed, span);
        }
      }
    }
    return true;
  }
  // Flush at cell boundaries so a street-facing camera can cull the
  // opposite side of the district. Avoid small batches on sparse cells.
  const group = new T.Group();
  const material = new T.ShaderMaterial({
    uniforms,
    vertexShader: surveyVertex,
    fragmentShader: blockFragment,
    defines: { SURVEY: 1, DISTRICT: 1 },
    side: T.DoubleSide,
  });
  function flush(final = false) {
    if (!positions.length || (!final && positions.length < 10800)) return;
    const geo = new T.BufferGeometry();
    geo.setAttribute('position', new T.Float32BufferAttribute(positions, 3));
    geo.setAttribute('breadth', new T.Float32BufferAttribute(widths, 1));
    geo.setAttribute('detail', new T.Float32BufferAttribute(uv, 4));
    geo.computeBoundingSphere();
    group.add(new T.Mesh(geo, material));
    widths.length = positions.length = uv.length = 0;
  }
  function finish() {
    flush(true);
    return group;
  }
  return { building, flush, finish, stats: () => ({ serviceCount, trimCount }) };
}

function furniture(group, uniforms) {
  const drums = [],
    boxes = [],
    trees = [],
    unit = new T.Object3D();
  function add(list, x, y, z, w, h, d, tint, yaw = 0, tilt = 0) {
    unit.position.set(x, y, z);
    unit.scale.set(w, h, d);
    unit.rotation.set(0, yaw, tilt, 'YXZ');
    unit.updateMatrix();
    list.push([unit.matrix.clone(), tint]);
  }
  const box = (...args) => add(boxes, ...args);
  const plant = (...args) => add(trees, ...args);
  function finish() {
    for (const [items, geo] of [
      [boxes, new T.BoxGeometry()],
      [trees, crownGeometry()],
      [drums, new T.CylinderGeometry(1, 1, 1, 10)],
    ]) {
      if (!items.length) continue;
      const material = new T.ShaderMaterial({
        uniforms,
        vertexShader: furnitureVertex,
        fragmentShader: furnitureFragment,
        side: items === trees ? T.DoubleSide : T.FrontSide,
        defines: items === trees ? { CANOPY: 1 } : {},
      });
      const batch = new T.InstancedMesh(geo, material, items.length),
        tint = new T.Color();
      items.forEach(([m, c], i) => {
        batch.setMatrixAt(i, m);
        batch.setColorAt(i, tint.setHex(c));
      });
      group.add(batch);
    }
  }
  return { box, plant, finish, boxes, drums };
}

// Estimate small garden plots on sparse residential streets. Orient each
// entrance towards its closest road segment. Parcel boundaries are unknown.
function yards(g, cells) {
  for (const cell of cells) {
    if (cell.b.length > 415 || cell.b.length < 10) continue;
    const segments = [];
    for (const [kind, width, raised, , p] of cell.r) {
      if (raised || !['residential', 'living_street', 'tertiary', 'unclassified'].includes(kind)) continue;
      for (let k = 2; k < p.length; k += 2) {
        const x = p[k - 2] * 0.1,
          z = p[k - 1] * 0.1;
        const dx = p[k] * 0.1 - x,
          dz = p[k + 1] * 0.1 - z,
          l = dx * dx + dz * dz;
        if (l > 4) segments.push({ x, z, dx, dz, l, edge: width * 0.05 + 2.7 });
      }
    }
    if (!segments.length) continue;
    const plots = [];
    for (const [id, type, floors, dm, , , , p] of cell.b) {
      if (!['yes', 'house', 'detached', 'residential'].includes(type) || floors > 3 || dm > 124) continue;
      let x = 0,
        z = 0;
      for (let k = 0; k < p.length; k += 2) {
        x += p[k];
        z += p[k + 1];
      }
      x /= p.length * 5;
      z /= p.length * 5;
      let dist = 46 * 46,
        street;
      for (const seg of segments) {
        const u = seg.x - x,
          v = seg.z - z;
        const t = Math.max(0, Math.min(1, -(u * seg.dx + v * seg.dz) / seg.l));
        const dx = u + t * seg.dx,
          dz = v + t * seg.dz,
          d = dx * dx + dz * dz;
        if (d < dist) {
          dist = d;
          street = { dx, dz, edge: seg.edge };
        }
      }
      if (!street || dist < 100) continue;
      dist = Math.sqrt(dist);
      const c = street.dx / dist,
        s = street.dz / dist;
      let w = 0,
        h = 0;
      for (let k = 0; k < p.length; k += 2) {
        const u = p[k] * 0.1 - x,
          v = p[k + 1] * 0.1 - z;
        w = Math.max(w, Math.abs(u * c + v * s));
        h = Math.max(h, Math.abs(v * c - u * s));
      }
      if (h < 3 || w < 3 || h > 16 || w > 17 || dist - street.edge < w - 1) continue;
      const depth = dist - street.edge,
        rear = w + 9 + (id % 11),
        side = h + 2 + Math.min(6, depth * 0.29);
      plots.push({ x, z, yaw: Math.atan2(s, c), side, rear, depth, w, id });
    }
    if (plots.length < 5) continue;
    for (const entrance of [false, true]) {
      for (const { x, z, yaw, side, rear, depth, w, id } of plots) {
        g.save();
        g.translate(x, z);
        g.rotate(yaw);
        if (!entrance) {
          g.fillStyle = ['#9adc00', '#89c900', '#91be00', '#96cd00'][id % 4];
          g.fillRect(-rear, -side, rear + depth, side * 2);
          g.fillStyle = '#59ec00';
          g.fillRect(-rear, -side, 1.6, side * 2);
          g.fillRect(-rear, -side, rear + w, 1.15);
        } else {
          g.fillStyle = '#b70a02';
          g.fillRect(0, (id % 2 ? 1 : -1) * (side - 3.4) - 1.5, depth + 1, 3);
          g.fillRect(0, -0.62, depth + 1, 1.24);
        }
        g.restore();
      }
    }
  }
}

function pavement(cells, cx, cz, span, ground, props, island) {
  const surfaces = island ? [...cells, island] : cells;
  const canvas = document.createElement('canvas');
  const n = span <= 3200 ? 3200 : 2880;
  canvas.width = canvas.height = n;
  const g = canvas.getContext('2d', { alpha: false, willReadFrequently: true });
  const ox = cx - span * 0.5,
    oz = cz - span * 0.5,
    scale = n / span;
  g.scale(scale, scale);
  g.translate(-ox, -oz);
  g.fillStyle = '#a32700';
  g.fillRect(ox, oz, span, span);
  const areas = [],
    roads = [];
  for (const cell of surfaces) {
    for (const row of cell.a) if (row[0] in fill) areas.push(row);
    for (const r of cell.r) if (r[4].length >= 4) roads.push(r);
  }
  const order = Object.keys(fill);
  areas.sort((a, b) => order.indexOf(a[0]) - order.indexOf(b[0]));
  for (const [kind, ...rings] of areas) if (kind === 'residential') land(g, rings, fill[kind]);
  yards(g, cells);
  for (const [kind, ...rings] of areas) {
    if (kind === 'residential') continue;
    land(g, rings, fill[kind]);
    if (kind === 'parking' || kind === 'sport') lot(g, rings[0], kind === 'sport');
  }
  for (const cell of surfaces)
    for (const row of cell.b) {
      if (row[1] === 'tower_section') continue;
      const p = row[7];
      // Ambient occlusion at the base. Mark the roof interior so sampled
      // trees never start on top of a house or in a loading dock.
      land(g, [p, ...(row[8] || [])], '#620010');
      g.lineWidth = 3.6;
      g.strokeStyle = 'rgba(43,12,0,.23)';
      g.stroke();
    }
  streets(g, roads);
  const pixels = g.getImageData(0, 0, n, n).data;
  let trees = 0;
  const palette = [0x3d683b, 0x739946, 0x648933, 0x325f43, 0x527929, 0x90a649];
  // Leave open grass on Sheep Meadow and the Great Lawn.
  function lawn(x, z, w, h) {
    return ((0.87 * x + 0.49 * z) / w) ** 2 + ((0.87 * z - 0.49 * x) / h) ** 2 < 1;
  }
  function tree(x, z, curb = false) {
    if (lawn(x - 401, z + 8330, 174, 102) || lawn(x - 1100, z + 9386, 124, 158)) return;

    if (Math.max(Math.abs(x + 1630), Math.abs(z + 1170)) < 1770) return;
    if (
      Math.hypot(x - 4484, z + 14769) < 116 ||
      Math.hypot(x - 11291, z + 6698) < 131 ||
      Math.hypot(x - 11190, z + 5903) < 70 ||
      Math.hypot(x - 11357, z + 5514.5) < 51
    )
      return;
    const i = Math.floor((x - ox) * scale),
      j = Math.floor((z - oz) * scale);
    if (i <= 4 || i >= n - 5 || j <= 4 || j >= n - 5) return;
    const k = 4 * (i + j * n),
      green = pixels[k + 1],
      shade = pixels[k];
    if (pixels[k + 2] > 8 || shade < 111) return;
    const rand = random(hash(x, z));
    const distance = Math.hypot(x - cx, z - cz);
    const falloff = 1 - T.MathUtils.smoothstep(distance, 760, Math.min(1930, span * 0.51));
    if (rand() > falloff * (curb ? 0.66 : 1)) return;
    const clump =
      0.5 +
      0.22 * Math.sin(x * 0.061 + z * 0.043) +
      0.18 * Math.cos(z * 0.079 - x * 0.032) +
      0.1 * Math.cos(x * 0.117);
    if (!curb && green < 172 && !(green >= 30 && green < 130 && rand() < 0.128)) return;
    if (green >= 172 && rand() > (green > 250 ? 0.95 : 0.22 + 0.74 * clump)) return;
    const r = (curb ? 2.05 : green < 172 ? 2.36 : 3.44) + rand() * (curb ? 1.92 : 3.25);
    const y = ground(x, z),
      h = r * (0.75 + rand() * 0.69);
    const color = palette[Math.floor(rand() * palette.length)];
    const close = distance < 820;
    if (close) props.box(x, y + 1.46, z, 0.49, 3, 0.49, 0x57473b);
    props.plant(x, y + h + 1.49, z, r, h, r * 0.92, color, rand() * 6);
    if (close && rand() < 0.53)
      props.plant(
        x + r * 0.42,
        y + 1.58 * h + 1.5,
        z - r * 0.31,
        r * 0.69,
        h * 0.73,
        r * 0.68,
        color,
        rand() * 3,
      );
    for (const factor of [1.11, 0.72]) {
      g.fillStyle = 'rgba(18,47,0,.26)';
      g.beginPath();
      g.arc(x, z, r * factor, 0, Math.PI * 2);
      g.fill();
    }
    trees++;
  }
  const routes = [],
    walks = [];
  const sorted = [];
  for (const [type, w, bridge, name, p, one] of roads) {
    if (rails.has(type) || bridge) continue;
    let len = 0;
    const foot = paths.has(type);
    for (let i = 2; i < p.length; i += 2) {
      const x = p[i - 2] / 10,
        z = p[i - 1] / 10,
        dx = p[i] / 10 - x,
        dz = p[i + 1] / 10 - z;
      const d = Math.hypot(dx, dz);
      len += d;
      if (d < 17 || foot || type === 'motorway' || type === 'trunk') continue;
      const spacing = 22 + (hash(x, z) % 14);
      for (let t = 9; t < d - 4; t += spacing)
        for (const sign of [-1, 1]) {
          const k = sign * (w * 0.05 + 3.54);
          tree(x + (dx * t - dz * k) / d, z + (dz * t + dx * k) / d, true);
        }
    }
    const x = p[0] * 0.1,
      z = p[1] * 0.1;
    if (Math.max(Math.abs(x + 1630), Math.abs(z + 1170)) < 1960) continue;
    if (len < 47 || type === 'service') continue;
    const weight = Math.hypot(x - cx, z - cz) + (hash(x, z) % 470) - (foot ? 0 : w * 2);
    sorted.push([weight, foot, type, w, p, one, len]);
  }
  sorted.sort((a, b) => a[0] - b[0]);
  for (const [, foot, type, w, p, one, len] of sorted) {
    if (foot) {
      if (walks.length < 98) walks.push(p);
    } else if (routes.length < 255 && len > 74) {
      routes.push([+(type === 'trunk' || type === 'motorway'), +one, 0, Math.max(w * 0.1, 6), p]);
    }
  }
  // A jittered world grid keeps trees stable when the window moves.
  for (const cell of cells) {
    const [i, j] = cell.key.split('_').map(Number);
    const rand = random(hash(i, j));
    for (let a = 6; a < size; a += 12)
      for (let b = 6; b < size; b += 12) tree(i * size + a + rand() * 10 - 5, j * size + b + rand() * 10 - 5);
  }
  const map = new T.CanvasTexture(canvas);
  map.flipY = false;
  map.anisotropy = 4;
  return { map, roads: roads.length, trees, traffic: { routes, walks, local: true } };
}

function release(group) {
  if (!group) return;
  group.removeFromParent();
  const seen = new Set();
  group.traverse((o) => {
    if (o.isInstancedMesh) o.dispose();
    for (const res of [o.material, o.geometry])
      if (res && !seen.has(res)) {
        seen.add(res);
        res.dispose();
      }
  });
}

export function borough(bytes, idx, group, uniforms, ground, live, slots, batches, replaced, coast) {
  const sizeHead = new DataView(bytes.buffer, bytes.byteOffset, 4).getUint32(0, true);
  const offsets = JSON.parse(new TextDecoder().decode(bytes.subarray(4, 4 + sizeHead)));
  const bits = bytes.subarray(sizeHead + 4);
  let current,
    controller,
    request,
    timer,
    loading = false;
  const downtownTide = uniforms.tide.value;
  function toggle(list, hide) {
    for (const id of list) {
      if (!slots[id]) continue;
      const ref = slots[id] - 1,
        b = batches[ref >>> 16],
        k = (ref & 65535) * 16 + 13;
      const data = b.instanceMatrix;
      if (hide) {
        list.original ??= new Map();
        list.original.set(id, data.array[k]);
        data.array[k] = -3000;
      } else data.array[k] = list.original.get(id);
      data.needsUpdate = true;
    }
  }
  function swap(next) {
    if (current) {
      toggle(current.hidden, false);
      release(current.staticGroup);
      release(current.actors.group);
      current.map.dispose();
      current.shore?.dispose();
    }
    current = next;
    live.near = next?.actors;
    uniforms.nearMap.value = next?.map ?? null;
    uniforms.tide.value = next?.shore ?? downtownTide;
    uniforms.tideBounds.value.copy(uniforms.pavingBounds.value);
    uniforms.nearBounds.value.set(0, 0, 0);
    uniforms.revision.value++;
    if (next) {
      toggle(next.hidden, true);
      group.add(next.staticGroup);
      live.layer.add(next.actors.group);
      uniforms.nearBounds.value.set(next.cx, next.cz, next.span);
      uniforms.tideBounds.value.copy(uniforms.nearBounds.value);
    }
  }
  async function load(key, cx, cz, span, signal) {
    const cells = [],
      tasks = [];
    const lo = (cx - span / 2) / size,
      top = (cz - span / 2) / size;
    for (let i = lo; i < lo + span / size; i++)
      for (let j = top; j < top + span / size; j++) {
        const id = i + '_' + j;
        if (!offsets[id]) continue;
        tasks.push(
          readCell(id, signal).then((data) => {
            cells.push({ key: id, ...data });
          }),
        );
      }
    await Promise.all(tasks);
    signal.throwIfAborted();
    if (!cells.length) {
      swap(null);
      return;
    }
    cells.sort((a, b) => {
      const d = (c) => {
        const [i, j] = c.key.split('_').map(Number);
        return Math.hypot((i + 0.5) * size - cx, (j + 0.5) * size - cz);
      };
      return d(a) - d(b) || a.key.localeCompare(b.key);
    });
    const staticGroup = new T.Group(),
      props = furniture(staticGroup, uniforms),
      build = buildingMesh(uniforms, cx, cz, props);
    const hidden = [];
    let homes = 0,
      skipped = 0;
    const radius = span <= 3200 ? 1380 : span <= 4480 ? 1780 : 2060;
    let start = performance.now();
    for (const cell of cells) {
      const [index, byte] = offsets[cell.key];
      let id = index,
        j = 0;
      for (const row of cell.b) {
        if (row[1] === 'tower_section') continue;
        const proxy = bits[byte + (j >> 3)] & (1 << j % 8) ? id++ : -1;
        j++;
        if (replaced[proxy]) continue;
        if (customSites.has(row[0]) || profile.skip.includes(row[0])) {
          if (proxy >= 0) hidden.push(proxy);
          continue;
        }
        const p = row[7];
        let x = 0,
          z = 0;
        for (let k = 0; k < p.length; k += 2) {
          x += p[k];
          z += p[k + 1];
        }
        x /= p.length * 5;
        z /= p.length * 5;
        const d = Math.hypot(x - cx, z - cz);
        if (d > radius || homes >= 13000) {
          skipped++;
          continue;
        }
        const h =
          row[3] / 10 ||
          row[2] * 3.3 ||
          (row[1] === 'garage' ? 3.7 : row[1] === 'house' ? 8 : 9 + (row[0] % 7));
        if (build.building(row, x, z, h, ground, (((hash(x, z) ^ row[0]) >>> 0) % 8191) / 8191, props.box)) {
          if (proxy >= 0) hidden.push(proxy);
          homes++;
        }
      }
      build.flush();
      if (performance.now() - start > 16) {
        await new Promise((resolve) => setTimeout(resolve, 0));
        signal.throwIfAborted();
        start = performance.now();
      }
    }
    const island = roosevelt(cx, cz, span);
    if (island) {
      for (const row of island.b) {
        const p = row[7],
          x = (p[0] + p[4]) * 0.05,
          z = (p[1] + p[5]) * 0.05;
        build.building(row, x, z, row[3] * 0.1, ground, (row[0] % 797) / 797, props.box);
      }
    }
    const { map, roads, trees, traffic } = pavement(cells, cx, cz, span, ground, props, island);

    const shore = coast(cx, cz, span);
    traffic.bridges = districtLandmarks(cx, cz, span, staticGroup, props, ground, uniforms);
    const actors = mobility(traffic, ground, uniforms);
    props.finish();
    staticGroup.add(build.finish());
    swap({
      key,
      cx,
      cz,
      span,
      hidden,
      map,
      shore,
      staticGroup,
      actors,
      stats: { cells: cells.length, homes, skipped, roads, trees, ...actors.counts, ...build.stats() },
    });
  }
  function select({ x, z, r }, notify) {
    // Keep the high fidelity waterfront bake in its core area.
    const side =
      r > 4800 || r < 370 || Math.max(Math.abs(x + 1630), Math.abs(z + 1170)) < 1140
        ? 0
        : r > 2550
          ? 9
          : r > 1510
            ? 7
            : 5;
    const cx = (Math.floor(x / size) + 0.5) * size,
      cz = (Math.floor(z / size) + 0.5) * size;
    const key = side ? [cx, cz, side].join() : '';
    if (request === key) return;
    clearTimeout(timer);
    controller?.abort();
    request = key;
    loading = false;
    if (!key) {
      swap(null);
      return;
    }
    if (current?.key === key) return;
    loading = true;
    controller = new AbortController();
    const { signal } = controller;
    timer = setTimeout(
      () =>
        load(key, cx, cz, side * size, signal)
          .then(() => {
            if (!signal.aborted) {
              loading = false;
              notify();
            }
          })
          .catch((err) => {
            if (!signal.aborted) {
              loading = false;
              request = null;
              notify(err);
            }
          }),
      85,
    );
  }
  return { select, stats: () => current?.stats ?? null, pending: () => loading };
}
