import { wallShader } from './facade.js';
import { windows } from './windows.js';
import { city, isKyiv, profile } from './cities.js';
import { replaced } from './landmarks.js';
import * as T from '../vendor/three.module.min.js';
import { random, clamp } from './ground.js';

// Local UVs count bays and storeys, so every footprint can share one material.
export const facadeSky = { value: new T.Color() };
export const dark = { value: 0 };
const regional = ['berlin', 'prague', 'london', 'istanbul', 'lviv', 'tbilisi'].includes(city);
const facade = new T.MeshLambertMaterial({ vertexColors: true, side: T.DoubleSide });
facade.onBeforeCompile = (s) => {
  s.uniforms.dark = dark;
  s.uniforms.offices = { value: windows };
  // Fractions of exposed brick, traditional masonry and light-painted sash.
  const palette = {
    london: [0.87, 0.36, 0.78],
    berlin: [0.26, 0.46, 0.53],
    prague: [0.07, 0.61, 0.41],
    lviv: [0.12, 0.62, 0.36],
    tbilisi: [0.37, 0.39, 0.29],
    istanbul: [0.14, 0.27, 0.51],
    kyiv: [0.32, 0.53, 0.39],
    warsaw: [0.23, 0.43, 0.58],
    newyork: [0.79, 0.31, 0.155],
  };
  s.uniforms.district = { value: new T.Vector3(...palette[city]) };
  s.uniforms.skyTint = facadeSky;
  s.vertexShader =
    'attribute vec4 finish;varying vec2 bay;varying vec3 local;varying vec4 wall;\n' +
    s.vertexShader.replace(
      '#include <begin_vertex>',
      '#include <begin_vertex>\n bay=uv;local=position;wall=finish;',
    );
  s.fragmentShader =
    wallShader +
    s.fragmentShader.replace(
      '#include <opaque_fragment>',
      `
  if(bay.y>0.){
    outgoingLight=streetWall(outgoingLight, normalize(inverseTransformDirection(normal,viewMatrix)));
  }else if(bay.x<0.){
    // Negative UVs encode direction and roofing type without a new vertex buffer.
    float az=-bay.x-5.;
    vec2 axis=vec2(cos(az),sin(az));
    vec2 st=vec2(dot(local.xz,axis),dot(local.xz,vec2(-axis.y,axis.x)));
    vec2 sheet=st*(bay.y< -1.5?vec2(.56,.9):vec2(3.4,2.75));
    vec2 fw=fwidth(sheet);
    sheet.x+=.5*mod(floor(sheet.y),2.);
    vec2 rel=fract(sheet);
    float edge=smoothstep(.79,.99,rel.y)+.44*smoothstep(.83,.98,rel.x);
    float tint=fract(dot(floor(sheet),vec2(.756,.327)));
    float closeup=1.-smoothstep(.27,1.12,max(fw.x,fw.y));
    outgoingLight*=.98+closeup*(.082*(tint-.5)-.175*edge+.064*(1.-rel.y));
  }else outgoingLight*=.73;
  #include <opaque_fragment>`,
    );
};
function ring(list) {
  const v = [];
  for (let i = 0; i < list.length; i += 2) v.push(new T.Vector2(list[i] / 10, list[i + 1] / 10));
  return v;
}
const plaster = [0xe2b074, 0xf1d39e, 0xcb876c, 0xb2c2ad, 0x9ab7ba, 0xdb9c85, 0xc7aa88, 0xe9c58e];
const panel = [0xabaaa0, 0xc7b9ab, 0xd9c5ab, 0xb29d8a, 0xbcaa9e, 0xe2d7c7];
const roofs = [0x4b6766, 0x5b7374, 0x884d38, 0x52606a, 0x66524b];
export function buildings(data, height, winter, near) {
  const ny = city === 'newyork',
    finishes = [];
  let style = 0,
    pitchX = 0,
    elevation = 0,
    count = 0;
  const indices = [],
    positions = [],
    colors = [],
    bays = [],
    homes = [];
  function vertex(p, h, u, v, c) {
    positions.push(p.x, h, p.y);
    colors.push(Math.round(c.r * 65535), Math.round(c.g * 65535), Math.round(c.b * 65535));
    bays.push(u, v);
    finishes.push(style, count, elevation, pitchX);
  }
  for (const [id, type, levels, decimeters, hex, shape, name, points, inner = []] of data.b) {
    if (isKyiv ? replaced.has(id) : profile.skip?.includes(id)) continue;
    const rand = random(ny || regional ? Math.imul(id, 2654435761) : id),
      choose = (a) => a[Math.floor(rand() * a.length)];
    const firstFace = indices.length / 3;
    const poly = ring(points),
      holes = inner.map(ring);
    if (poly.length < 3) continue;
    const area = Math.abs(T.ShapeUtils.area(poly)),
      church = type === 'church' || type === 'cathedral' || /собор|церква/i.test(name);
    const center = poly.reduce((a, p) => a.add(p), new T.Vector2()).multiplyScalar(1 / poly.length);
    const { x, y: z } = center;
    const historic = isKyiv
      ? Math.hypot(x + 1200, z + 5700) < 2700
      : Math.hypot(x - profile.x, z - profile.z) < 3200;
    const small = area < 180 || /garage|shed|house|hut|barn|cabin/.test(type);
    const hall = /warehouse|industrial|hangar|supermarket|garages/.test(type);
    const floors =
      levels ||
      (decimeters
        ? Math.max(1, Math.round(decimeters / 32))
        : church
          ? 5
          : hall
            ? 2
            : small
              ? 1 + Math.floor(rand() * 1.5)
              : historic
                ? 2 + Math.floor(rand() * 4)
                : type === 'apartments'
                  ? choose([5, 9, 9, 12, 16])
                  : area > 500
                    ? choose([3, 4, 5, 9])
                    : 2);
    const h = decimeters / 10 || floors * (historic ? 3.55 : 3.04) + 0.8;
    const old = historic && floors <= 6;
    const color = new T.Color(
      church
        ? 0xf5e8c8
        : /^#[\da-f]{6}$/i.test(hex)
          ? hex
          : choose(profile.walls || (old || small ? plaster : panel)),
    );
    if (ny) {
      style = rand();

      if (!church && !hex) {
        const pigment =
          style < 0.165
            ? [0xccc4af, 0xb0aca1, 0xe0d4c2]
            : style > 0.859 && h > 29
              ? [0x606d75, 0x7a848a, 0x393d42]
              : [0x834934, 0x92523a, 0xaa7356, 0x6d4435, 0x864334, 0xaa8061, 0xb5a48f, 0x794538];
        color.setHex(choose(pigment));
        if (h < 12 && area < 320) color.setHex(choose([0xc4bba5, 0x768f9a, 0xaaa294, 0xa67655, 0x98513f]));
      }
    }
    // Warm ochre plaster of the October Palace. The raw yellow tag clips in sunlight.
    if (isKyiv && id === 125610372) color.setHex(0xe3bd76);
    style = ny ? Math.round(style * 255) : Math.imul(id ^ (id >>> 12), 0x9e3779b1) >>> 24;
    elevation = Math.min(255, floors);
    const roof = new T.Color(winter ? 0xe6ecf3 : church ? 0x357969 : choose(profile.roofs || roofs));
    const levelsY = poly.map((p) => height(p.x, p.y)),
      bottom = Math.min(...levelsY) - 1,
      ground = height(x, z),
      top = ground + h;
    const pitch =
      city !== 'newyork' && shape !== 'flat' && !hall && floors < 7 && (old || small || church || shape);
    const high = pitch ? clamp(Math.sqrt(area) * 0.143, 1.25, 4.1) : 0;
    const simple = high && poly.length === 4 && !holes.length && area > 15;
    const edges = [];
    for (const r of [poly, ...holes]) {
      const flip = T.ShapeUtils.isClockWise(r) !== (r === poly);
      for (let k = 0; k < r.length; k++) {
        let a = r[k],
          b = r[(k + 1) % r.length];
        if (flip) [a, b] = [b, a];
        const len = a.distanceTo(b);
        if (len < 0.01) continue;
        const n = Math.max(1, Math.round(len / (old ? 2.98 : 3.52)));
        pitchX = Math.min(255, Math.round((32 * len) / n));
        count = Math.min(n, 255);
        const zero = (-(ground - bottom) * floors) / h;
        // Share the diagonal within a bay, never across corners. Adjacent
        // walls need independent normals, window counts and texture seams.
        const first = positions.length / 3;
        vertex(a, bottom, 0, zero, color);
        vertex(b, bottom, n, zero, color);
        vertex(b, top, n, floors, color);
        vertex(a, top, 0, floors, color);
        indices.push(first, first + 1, first + 2, first + 2, first + 3, first);
        if (near && r === poly && len > 4) edges.push({ a, b, len, n });
      }
    }
    let roofU = -5;
    if (!ny) {
      let longest = 0;
      for (let i = 0; i < poly.length; i++) {
        const a = poly[i],
          b = poly[(i + 1) % poly.length],
          d = a.distanceToSquared(b);
        if (d > longest) {
          longest = d;
          roofU = -5 - Math.atan2(b.y - a.y, b.x - a.x);
        }
      }
    }
    if (simple) {
      const p = poly.slice();
      if (p[0].distanceTo(p[1]) > p[1].distanceTo(p[2])) p.push(p.shift());
      const ridge = [0, 2].map((k) =>
        p[k]
          .clone()
          .lerp(p[k + 1], 0.5)
          .lerp(center, 0.28),
      );
      const v = (k) => vertex(k < 4 ? p[k] : ridge[k - 4], top + (k >= 4 ? high : 0), roofU, -1, roof);
      // Retain each pitched triangle's flat normal, even on uneven lots.
      for (const k of [0, 1, 4, 1, 2, 5, 1, 5, 4, 2, 3, 5, 3, 0, 4, 3, 4, 5]) {
        indices.push(positions.length / 3);
        v(k);
      }
    } else {
      const tris = T.ShapeUtils.triangulateShape(poly, holes),
        pts = poly.concat(...holes);
      // Earcut normally emits one winding. Long, nearly collinear edges
      // can reverse after conversion to Float32. Split those vertices so
      // a sliver cannot invert the normal of a neighbouring triangle.
      const corners = [];
      for (const [a, b, c] of tris) {
        const A = pts[a],
          B = pts[b],
          C = pts[c];
        const f = Math.fround;
        const winding = Math.sign(
          (f(C.y) - f(B.y)) * (f(A.x) - f(B.x)) - (f(C.x) - f(B.x)) * (f(A.y) - f(B.y)),
        );
        for (const i of [a, b, c]) {
          const key = i * 3 + winding + 1;
          if (corners[key] === undefined) {
            corners[key] = positions.length / 3;
            vertex(pts[i], top, roofU, high ? -1 : -2, roof);
          }
          indices.push(corners[key]);
        }
      }
      // A shallow mansard keeps concave city blocks and courtyards open.
      if (high && area > 120) for (const edge of edges) edge.mansard = true;
    }
    if (near && type !== 'tower_section')
      homes.push({
        type,
        firstFace,
        lastFace: indices.length / 3,
        mappedLevels: Boolean(levels),
        id,
        edges,
        x,
        z,
        h,
        ground,
        top,
        area,
        old,
        church,
        floors,
        roof,
        color,
        name,
        poly,
        holes,
      });
  }
  const g = new T.BufferGeometry();
  for (const [key, items, n] of [
    ['position', positions, 3],
    ['uv', bays, 2],
  ])
    g.setAttribute(key, new T.Float32BufferAttribute(items, n));
  g.setIndex(indices);
  g.setAttribute('color', new T.Uint16BufferAttribute(colors, 3, true));
  g.setAttribute('finish', new T.Uint8BufferAttribute(finishes, 4));
  g.computeVertexNormals();
  const mesh = new T.Mesh(g, facade);
  mesh.castShadow = near;
  mesh.receiveShadow = true;
  return { mesh, homes };
}
