import * as T from '../vendor/three.module.min.js';

// Normalised lane centres and dividing lines, measured from the road axis.
const layouts = [
  { centres: [0], lines: [] },
  { centres: [-0.25, 0.25], lines: [0] },
  { centres: [-1 / 3, 0, 1 / 3], lines: [-1 / 6, 1 / 6] },
  { centres: [-0.25, 0.25], lines: [] },
  { centres: [-0.375, -0.125, 0.125, 0.375], lines: [-0.25, 0.25] },
];
export function lanes(w, one) {
  return layouts[one ? (w >= 10 ? 2 : w >= 6 ? 1 : 0) : w >= 11 ? 4 : 3];
}
// Map axes point east and south. Positive lane offsets are on the
// right of a forward vehicle. One-way ways already have travel order.
export function directionFor(one, lane, left) {
  return one ? 1 : (lane > 0 ? 1 : -1) * (left ? -1 : 1);
}
export function stopLine(w, one, atEnd, left) {
  if (one && !atEnd) return null;
  return { z: one || !left ? -w / 2 + 0.23 : 0.2, width: (one ? w : w / 2) - 0.43 };
}
export function contains(h, x, z) {
  function ring(p) {
    let inside = false;
    for (let i = 0, j = p.length - 1; i < p.length; j = i++) {
      const a = p[i],
        b = p[j];
      if (a.y > z !== b.y > z && x < ((b.x - a.x) * (z - a.y)) / (b.y - a.y) + a.x) inside = !inside;
    }
    return inside;
  }
  return ring(h.poly) && !h.holes.some(ring);
}

// Topology comes from shared, decimetre-quantised map nodes, not proximity
// in the projected view. A grade-separated crossing cannot become a junction.
export function streets(cells, cx, cz, join = false, city = '') {
  const nodes = new Map(),
    segments = [],
    walks = [],
    tracks = [],
    seen = new Set();
  function node(i, j) {
    const key = i + ',' + j;
    if (!nodes.has(key)) nodes.set(key, { x: i * 0.1, z: j * 0.1, key, arms: [], clearance: 0 });
    return nodes.get(key);
  }
  for (const { data } of cells)
    for (const [kind, width, raised, name, p, one] of data.r) {
      if (
        raised ||
        (width < 45 && kind !== 'pedestrian' && kind !== 'tram') ||
        ['steps', 'rail', 'light_rail', 'path', 'footway', 'cycleway'].includes(kind)
      )
        continue;
      const highway = kind === 'motorway' || kind === 'trunk' || kind.endsWith('_link');
      for (let i = 2; i < p.length; i += 2) {
        const a = node(p[i - 2], p[i - 1]),
          b = node(p[i], p[i + 1]);
        if (
          Math.min(a.x, b.x) > cx + 210 ||
          Math.max(a.x, b.x) < cx - 210 ||
          Math.min(a.z, b.z) > cz + 210 ||
          Math.max(a.z, b.z) < cz - 210
        )
          continue;
        const key =
          (kind === 'pedestrian' ? 'p' : kind === 'tram' ? 't' : 'r') + [a.key, b.key].sort().join('/');
        if (seen.has(key)) continue;
        seen.add(key);
        const len = Math.hypot(b.x - a.x, b.z - a.z);
        if (len < 0.1) continue;
        const u = (b.x - a.x) / len,
          v = (b.z - a.z) / len,
          w = width * 0.1;
        const segment = { a, b, w, u, v, len, yaw: Math.atan2(-v, u), name, one, highway, kind };
        if (kind === 'tram') {
          tracks.push(segment);
          continue;
        }
        if (kind === 'pedestrian') {
          walks.push(segment);
          continue;
        }
        segments.push(segment);
        if (join) {
          (a.edges ??= []).push(segment);
          (b.edges ??= []).push(segment);
        }
        if (highway || kind === 'service') continue;
        a.arms.push({ u, v, w, name, len });
        b.arms.push({ u: -u, v: -v, w, name, len });
      }
    }
  const junctions = [];
  for (const n of nodes.values()) {
    if (n.arms.length < 3) continue;
    n.arms.sort((a, b) => Math.atan2(a.v, a.u) - Math.atan2(b.v, b.u));
    if (!n.arms.some((a) => n.arms.some((b) => Math.abs(a.u * b.v - a.v * b.u) > 0.54))) continue;
    n.clearance = Math.max(...n.arms.map((a) => a.w * 0.5)) + 1;
    junctions.push(n);
  }
  function distance(x, z, s) {
    const t = Math.min(s.len, Math.max(0, (x - s.a.x) * s.u + (z - s.a.z) * s.v));
    return Math.hypot(x - s.a.x - t * s.u, z - s.a.z - t * s.v);
  }
  const clear = (x, z, r) => !segments.some((s) => distance(x, z, s) < s.w * 0.5 + r);
  let frontages;
  function frontage(x, z, yaw) {
    const nx = Math.sin(yaw),
      nz = Math.cos(yaw);
    let best = null,
      range = 24;
    for (const s of frontages) {
      if (s.highway || Math.abs(s.u * nx + s.v * nz) > 0.43) continue;
      const side = (s.a.x - x) * nx + (s.a.z - z) * nz;
      if (side <= 0) continue;
      const d = distance(x, z, s);
      if (d < range && d > s.w * 0.5 + 0.5) {
        range = d;
        best = s;
      }
    }
    return best;
  }
  if (join) {
    // A crossing or a kerb cut is often mapped as an extra node in a
    // perfectly straight block. Keep every actual fork and change of width.
    const result = [];
    const taken = new Set();
    function extend(s, end, from) {
      let n = end,
        last = s;
      while (n.edges?.length === 2) {
        const p = n.edges.find((e) => e !== last);
        if (!p || taken.has(p) || s.name !== p.name || s.w !== p.w || s.one !== p.one || s.kind !== p.kind)
          break;
        const forward = p.a === n;
        if (s.one && forward !== from) break;
        const q = forward ? p.b : p.a;
        if (q === s.a || q === s.b) break;
        const dx = q.x - end.x,
          dz = q.z - end.z;
        if (Math.abs(dx * s.v - dz * s.u) > 0.32 || (dx * s.u + dz * s.v) * (from ? 1 : -1) < 0) break;
        if (Math.abs(p.u * s.u + p.v * s.v) < 0.997) break;
        taken.add(p);
        n = q;
        last = p;
      }
      return n;
    }
    // Grow outward from intersections and dead ends first.
    segments.sort(
      (a, b) =>
        Number(a.a.edges.length === 2 && a.b.edges.length === 2) -
        Number(b.a.edges.length === 2 && b.b.edges.length === 2),
    );
    for (const s of segments) {
      if (taken.has(s)) continue;
      taken.add(s);
      const a = extend(s, s.a, false),
        b = extend(s, s.b, true);
      const len = Math.hypot(b.x - a.x, b.z - a.z);
      if (!len) continue;
      const u = (b.x - a.x) / len,
        v = (b.z - a.z) / len;
      result.push({ ...s, a, b, len, u, v, yaw: Math.atan2(-v, u) });
    }
    for (const n of nodes.values()) delete n.edges;
    segments.length = 0;
    for (const s of result) segments.push(s);
  }
  frontages = segments.concat(walks);
  return { segments, walks, tracks, junctions, frontage, clear, left: city === 'london', city };
}

// Reuse one high-resolution material across tile seams, independent of the
// size of the city. The same graph drives the props, cars and lane paint.
const roadMap = { value: null },
  origin = { value: new T.Vector2(1e6, 1e6) },
  span = 184;
export function hideRoadPaint() {
  origin.value.set(1e6, 1e6);
}
export function streetMaterial(s) {
  Object.assign(s.uniforms, { roadMap, roadOrigin: origin });
  s.fragmentShader =
    'uniform sampler2D roadMap;uniform vec2 roadOrigin;\n' +
    s.fragmentShader.replace(
      '#include <map_fragment>',
      `
    #include <map_fragment>
    vec2 relative=(wp.xz-roadOrigin)/${span}.;
    vec4 paint=texture2D(roadMap,relative+.5);
    float weight=1.-smoothstep(.41,.495,max(abs(relative.x),abs(relative.y)));
    diffuseColor.rgb=mix(diffuseColor.rgb,paint.rgb,paint.a*weight);
  `,
    );
}

export function roadPaint(network, cx, cz, winter, blocks, ny) {
  if (!roadMap.value) {
    const canvas = document.createElement('canvas');
    canvas.width = canvas.height = 2048;
    const map = new T.CanvasTexture(canvas);
    map.flipY = false;
    map.colorSpace = T.SRGBColorSpace;
    map.anisotropy = 4;
    roadMap.value = map;
  }
  const map = roadMap.value,
    g = map.image.getContext('2d'),
    k = map.image.width / span;
  g.resetTransform();
  g.clearRect(0, 0, 2048, 2048);
  origin.value.set(cx, cz);
  g.scale(k, k);
  g.translate(span * 0.5 - cx, span * 0.5 - cz);
  const { segments, walks, tracks, left, city } = network;
  function stroke(x, y, l, width, color, dash = []) {
    g.strokeStyle = color;
    g.lineWidth = width;
    g.setLineDash(dash);
    g.beginPath();
    g.moveTo(x, y);
    g.lineTo(x + l, y);
    g.stroke();
  }
  function along(s) {
    g.save();
    g.translate(s.a.x, s.a.z);
    g.rotate(-s.yaw);
  }
  // Fill the setback only for walls facing a nearby road. Leave deep
  // gardens, courtyards and open parkland on the original land layer.
  for (const block of blocks) {
    if (block.church) continue;
    for (const { a, b, len } of block.edges) {
      const x = (a.x + b.x) * 0.5,
        z = (a.y + b.y) * 0.5;
      if (Math.abs(cx - x) > 134 || Math.abs(cz - z) > 134 || len > 70) continue;
      const yaw = Math.atan2(a.y - b.y, b.x - a.x);
      const s = network.frontage(x, z, yaw);
      if (!s) continue;
      const projection = (x - s.a.x) * s.u + (z - s.a.z) * s.v;
      if (projection < -1 || projection > s.len + 1) continue;
      const d = Math.abs((x - s.a.x) * s.v - (z - s.a.z) * s.u) - s.w * 0.5;
      if (d < 2.8 || d > (left ? 15 : 11.4)) continue;
      g.save();
      g.translate(a.x, a.y);
      g.rotate(-yaw);
      g.fillStyle = winter ? '#d6e0e4' : '#b3ac9f';
      g.fillRect(-0.12, -0.1, len + 0.24, d + 0.34);
      g.fillStyle = 'rgba(61,55,44,.21)';
      for (let i = 0; i < len; i += 1.64) g.fillRect(i, 0, 0.072, d);
      for (let j = 0; j < d; j += 1.64) g.fillRect(0, j, len, 0.072);
      g.restore();
    }
  }
  // Rounded kerb returns, jointed concrete flags and a continuous gutter.
  for (const s of segments) {
    along(s);
    const half = s.w * 0.5;
    g.lineCap = 'round';
    stroke(0, 0, s.len, s.w + 10, winter ? '#d5dfe4' : '#aca69b');
    g.lineCap = 'butt';
    for (const sign of [-1, 1]) {
      const base = sign * (half + 2.56);
      for (let i = 0; i < s.len; i += 1.7) {
        const shade = (Math.sin(s.a.x + i * 31 + s.a.z * 7) + 1) * 0.038;
        g.fillStyle = 'rgba(255,245,227,' + shade + ')';
        g.fillRect(i, base - 2.45, 1.7, 4.9);
        g.fillStyle = 'rgba(47,41,35,.39)';
        g.fillRect(i, base - 2.45, 0.075, 4.9);
      }
      for (const d of [-0.86, 0.86]) stroke(0, base + d, s.len, 0.083, '#88827a');
      stroke(0, sign * (half + 1.05), s.len, 0.093, '#867d71', [0.8, 0.05]);
    }
    g.restore();
  }
  for (const foot of walks) {
    const s = walkingLine(foot, tracks);
    along(s);
    const width = Math.max(s.w, s.shared ? 7.8 : 3.2);
    g.lineCap = 'round';
    stroke(0, 0, s.len, width + 2.2, winter ? '#e7eaec' : '#bdb39e');
    g.lineCap = 'butt';
    for (const side of [-1, 1]) {
      stroke(0, side * width * 0.39, s.len, 0.41, winter ? '#c3cbd5' : '#837567');
      stroke(0, side * width * 0.39, s.len, 0.16, '#e8dfc9', [0.45, 0.44]);
    }
    g.fillStyle = 'rgba(49,39,33,.19)';
    for (let i = 0.6; i < s.len; i += 1.06) g.fillRect(i, -width * 0.5, 0.055, width);
    g.restore();
  }
  for (const [extra, color] of [
    [1.1, '#837e76'],
    [0.87, '#ded8c9'],
    [0.28, '#292a2d'],
    [0, winter ? '#666c73' : '#414349'],
  ]) {
    for (const s of segments) {
      along(s);
      g.lineCap = 'round';
      stroke(0, 0, s.len, s.w + extra, color);
      g.restore();
    }
  }
  for (const s of segments) {
    along(s);
    const { a, b, w, len, one } = s,
      half = w * 0.5;
    const start = a.clearance ? a.clearance + 4.4 : 0,
      end = b.clearance ? len - b.clearance - 4.4 : len;
    g.lineCap = 'butt';
    if (end > start) {
      // Faint rubber tracks inside the wheel paths, storm drains along
      // each kerb. Stop short of intersections and pedestrian crossings.
      const centres = lanes(w, one).centres;
      for (const t of centres) {
        for (const wheel of [-0.76, 0.76]) {
          const lateral = t * w + wheel;
          if (Math.abs(lateral) > half - 0.42) continue;
          stroke(start, lateral, end - start, 0.58, 'rgba(14,17,24,.085)');
          stroke(start, lateral, end - start, 0.278, 'rgba(14,17,24,.069)');
        }
      }
      for (let a = start + 7; a < end - 3; a += 19.5) {
        for (const side of [-1, 1]) {
          const gutter = side * (half - 0.25);
          stroke(a, gutter, 0.95, 0.46, '#292a2f');
          for (let b = 0; b < 6; b++) stroke(a + 0.065 + b * 0.15, gutter, 0.061, 0.39, '#74736e');
        }
      }
      for (const t of [-1, 1]) {
        stroke(start, t * (half - 0.22), end - start, 0.43, '#34363b');
        stroke(start, t * (half - 0.47), end - start, 0.074, '#545459');
        if (left)
          for (const off of [0.19, 0.4]) stroke(start, t * (half - off), end - start, 0.114, '#e6bd58');
        if (!one && ny) stroke(start, t * 0.135, end - start, 0.113, '#e7b448');
      }
      if (!one && !ny) stroke(start, 0, end - start, 0.15, '#e7e5d9', w < 8 ? [3, 3] : []);
      for (const line of lanes(w, one).lines) stroke(start, line * w, end - start, 0.144, '#d3d2cb', [3, 5]);
      if (end - start > 14) {
        g.fillStyle = '#2e3134';
        g.beginPath();
        g.arc(start + 5.4, 0.89, 0.44, 0, 7);
        g.fill();
        for (let i = 0; i < 5; i++) stroke(start + 5.12, 0.69 + i * 0.1, 0.56, 0.038, '#686660');
      }
    }
    for (const n of [a, b]) {
      if (!n.clearance || s.highway || len < a.clearance + b.clearance + 9.2) continue;
      g.save();
      if (n === b) {
        g.translate(len, 0);
        g.rotate(Math.PI);
      }
      const l = n.clearance;
      const count = Math.max(4, Math.round(w / 0.94));
      g.fillStyle = '#e1ded3';
      if (left) {
        for (let i = -half + 0.18; i < half - 0.15; i += 0.58)
          for (const along of [0.22, 3]) g.fillRect(l + along, i, 0.21, 0.19);
      } else {
        for (let i = 0; i < count; i++)
          g.fillRect(l + 0.16, -half + ((i + 0.23) * w) / count, 2.97, (w / count) * 0.49);
      }
      const stop = stopLine(w, one, n === b, left);
      if (stop) g.fillRect(l + 4.11, stop.z, 0.275, stop.width);
      for (const sign of [-1, 1]) {
        g.fillStyle = '#c89852';
        g.fillRect(l + 0.76, sign * (half + 0.64), 1.72, sign * 0.58);
        g.fillStyle = '#f5d483';
        for (let i = 0; i < 11; i++)
          for (let j = 0; j < 3; j++) {
            g.fillRect(l + 0.825 + 0.151 * i, sign * (half + 0.7 + 0.18 * j), 0.069, sign * 0.082);
          }
        g.fillStyle = '#22262b';
        g.fillRect(l + 5, sign * (half - 0.09), 1.08, -sign * 0.44);
        for (let i = 0; i < 8; i++) g.fillRect(l + 5 + 0.135 * i, sign * (half + 0.1), 0.086, sign * 0.09);
      }
      g.restore();
    }
    g.restore();
  }
  // Embedded tram rails stay visible when pavement overlays the base map.
  for (const s of tracks) {
    along(s);
    for (const side of [-1, 1]) {
      const off = side * (city === 'lviv' || city === 'istanbul' ? 0.5 : 0.7175);
      stroke(0, off, s.len, 0.23, '#393b3c');
      stroke(0, off, s.len, 0.098, '#afb2b2');
    }
    g.restore();
  }
  // Layered contact shadows along exterior walls, batched as one path.
  g.beginPath();
  for (const { poly } of blocks) {
    g.moveTo(poly[0].x, poly[0].y);
    for (let i = 1; i < poly.length; i++) g.lineTo(poly[i].x, poly[i].y);
    g.closePath();
  }
  g.lineJoin = 'round';
  g.setLineDash([]);
  for (const w of [3.8, 2.4, 1.4, 0.86, 0.48]) {
    g.lineWidth = w;
    g.strokeStyle = 'rgba(28,24,21,.09)';
    g.stroke();
  }
  map.needsUpdate = true;
}

// A pedestrian way can wander across the centreline of separately mapped
// rails. On shared stretches, measure both foot lanes from the rails.
export function walkingLine(walk, tracks) {
  let best = 3,
    line = walk;
  for (const rail of tracks) {
    const { a, u, v, len } = rail;
    if (Math.abs(walk.u * u + walk.v * v) < 0.99) continue;
    const along = (p) => (p.x - a.x) * u + (p.z - a.z) * v;
    const across = (p) => Math.abs((p.x - a.x) * v - (p.z - a.z) * u);
    const start = along(walk.a),
      end = along(walk.b);
    const separation = Math.max(across(walk.a), across(walk.b));
    if (separation >= best || Math.min(start, end) < -3 || Math.max(start, end) > len + 3) continue;
    best = separation;
    const dir = Math.sign(end - start);
    line = {
      ...walk,
      a: { x: a.x + u * start, z: a.z + v * start },
      b: { x: a.x + u * end, z: a.z + v * end },
      u: u * dir,
      v: v * dir,
      len: Math.abs(end - start),
      yaw: Math.atan2(-v * dir, u * dir),
      shared: true,
    };
  }
  return line;
}
