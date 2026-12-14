import { localArchitecture } from './localArchitecture.js';
import { traffic, aspect } from './streetTraffic.js';
import { crownGeometry, crownTexture } from './canopy.js';
import { shopfront, shopLight, escapeStairs } from './storefront.js';
import { vehicle, signals, fittings, istiklal } from './curbside.js';
import {
  walkingLine,
  directionFor,
  streets,
  roadPaint,
  lanes,
  contains,
  hideRoadPaint,
} from './streetscape.js';
import { city, isKyiv, profile } from './cities.js';
import { cityMonument } from './monuments.js';
import { buildSquare, updateSquareLight } from './maidan.js';
import { byClock, khreshchatyk, onSquare, world } from './squareMap.js';
import { landmarks } from './landmarks.js';
import * as T from '../vendor/three.module.min.js';
import { random, clamp } from './ground.js';

const pi = Math.PI,
  iron = 0x293738,
  cream = 0xf7e3c3;
const farTree = new T.IcosahedronGeometry(1, 0);
const box = new T.BoxGeometry(),
  pole = new T.CylinderGeometry(1, 1, 1, 8),
  round = new T.DodecahedronGeometry(1, 0),
  leaf = new T.PlaneGeometry();
const onion = new T.LatheGeometry(
  [
    [0.92, 0],
    [1, 0.1],
    [1.07, 0.3],
    [0.93, 0.58],
    [0.35, 0.85],
    [0.04, 1],
  ].map((v) => new T.Vector2(...v)),
  20,
);
const solid = new T.MeshLambertMaterial(),
  metal = new T.MeshPhongMaterial({ shininess: 24, specular: 0x88898b });
let branches, green;
const skyFill = { value: 1 };
function summerCrown() {
  if (!branches) {
    branches = crownGeometry();
    branches.computeVertexNormals();
    const uv = branches.attributes.uv;
    for (let i = 0; i < uv.count; i++) uv.setX(i, uv.getX(i) - 2);
    green = new T.MeshLambertMaterial({ map: crownTexture(), alphaTest: 0.42, side: T.DoubleSide });
    green.onBeforeCompile = (shader) => {
      shader.uniforms.skyFill = skyFill;
      shader.fragmentShader =
        'uniform float skyFill;\n' +
        shader.fragmentShader
          .replace(
            '#include <opaque_fragment>',
            `
       outgoingLight=mix(outgoingLight,diffuseColor.rgb*skyFill,.62);
       #include <opaque_fragment>
     `,
          )
          .replace(
            '#include <map_fragment>',
            `
       vec4 tuft=texture2D(map,vMapUv);
       float brightness=.16+1.73*tuft.r*tuft.r;
       brightness*=.43+.79*fract(vMapUv.y*2.);
       brightness*=.82+.36*tuft.b;
       diffuseColor*=vec4(brightness*mix(vec3(.77,.93,1.08),vec3(1.11,1.,.82),tuft.r),tuft.a);
     `,
          );
    };
  }
}
// One soft contact patch per actor, animated in the same instance batch as
// its chassis or shoes. Works in overcast light and with sun shadows off.
const contact = new T.MeshBasicMaterial({
  transparent: true,
  depthWrite: false,
  polygonOffset: true,
  polygonOffsetFactor: -1,
  polygonOffsetUnits: -1,
});
contact.onBeforeCompile = (s) => {
  s.vertexShader =
    'varying vec2 footprint;\n' +
    s.vertexShader.replace('#include <begin_vertex>', '#include <begin_vertex>\n footprint=uv*2.-1.;');
  s.fragmentShader =
    'varying vec2 footprint;\n' +
    s.fragmentShader.replace(
      '#include <opaque_fragment>',
      `
   vec2 q=footprint*footprint;
   diffuseColor.a *= .57*(1.-smoothstep(.034,.93,dot(q,q)));
   #include <opaque_fragment>
 `,
    );
};
const lit = new T.MeshBasicMaterial();
function canvas(w, h, paint) {
  const cv = document.createElement('canvas');
  cv.width = w;
  cv.height = h;
  paint(cv.getContext('2d'));
  const t = new T.CanvasTexture(cv);
  t.colorSpace = T.SRGBColorSpace;
  t.anisotropy = 4;
  return t;
}
const crown = new T.MeshLambertMaterial({
  side: T.DoubleSide,
  alphaTest: 0.4,
  map: canvas(128, 128, (g) => {
    const r = random(346);
    for (let i = 0; i < 132; i++) {
      const a = i * 2.4,
        v = r() ** 0.5 * 55;
      g.fillStyle = ['#a7b888', '#ffffe5', '#f4ffc7'][i % 3];
      g.beginPath();
      g.ellipse(64 + v * Math.sin(a), 64 + v * Math.cos(a), 3 + 4 * r(), 2 + 2 * r(), r() * pi, 0, 2 * pi);
      g.fill();
    }
  }),
});
const stores = [
  ['КАВ’ЯРНЯ', '#19524b'],
  ['К Н И Г И', '#943f31'],
  ['МАРКЕТ', '#254355'],
  ['ВИПІЧКА', '#a55532'],
  ['К В І Т И', '#5c374a'],
  ['АПТЕКА', '#336845'],
];
if (profile.signs)
  profile.signs.split('|').forEach((name, i) => {
    stores[i][0] = name;
  });
const signs = stores.map(
  ([text, color]) =>
    new T.MeshBasicMaterial({
      map: canvas(512, 96, (g) => {
        g.fillStyle = color;
        g.fillRect(0, 0, 512, 96);
        g.strokeStyle = g.fillStyle = '#ffedc1';
        g.lineWidth = 2;
        g.strokeRect(5, 6, 502, 84);
        g.font = 'bold 53px Georgia,serif';
        g.textAlign = 'center';
        g.fillText(text, 256, 68, 478);
      }),
    }),
);
const foliage = [
  [0xb8ce66, 0xb3cf60, 0xf0b9bf],
  [0x356842, 0x638d36, 0x92a943, 0x3c7139, 0x638863],
  [0xc45628, 0xf4b02e, 0xdd802a],
  [0xe1ecf4],
];
const halo = new T.MeshBasicMaterial({
  map: canvas(96, 96, (g) => {
    const ramp = g.createRadialGradient(48, 48, 0, 48, 48, 48);
    for (const [k, v] of [
      [0, 1],
      [0.11, 0.69],
      [0.33, 0.27],
      [0.7, 0.068],
      [1, 0],
    ])
      ramp.addColorStop(k, 'rgba(255,255,255,' + v + ')');
    g.fillStyle = ramp;
    g.fillRect(0, 0, 96, 96);
  }),
  transparent: true,
  blending: T.AdditiveBlending,
  depthWrite: false,
  side: T.DoubleSide,
});
const monument = new T.MeshLambertMaterial();
// Preserve window and stone contrast under the warm architectural lighting.
monument.onBeforeCompile = (shader) => {
  shader.fragmentShader = shader.fragmentShader.replace(
    '#include <emissivemap_fragment>',
    `
    #include <emissivemap_fragment>
    totalEmissiveRadiance *= diffuseColor.rgb * (0.36 + 0.74 * abs((inverseTransformDirection(normal,viewMatrix)).x));
  `,
  );
};

const lamp = new T.MeshBasicMaterial();
export function evening(value, winter) {
  shopLight(value);
  skyFill.value = 0.88 - value * 0.795;
  halo.opacity = value * 0.92;
  halo.visible = value > 0.01;

  updateSquareLight(value, winter);
  monument.emissive.setHex(0xffc27a).multiplyScalar(value * 0.55);
  lamp.color.setRGB(1, 0.91, 0.74);
}
function batches(defaultMaterial = solid) {
  const group = new T.Group(),
    items = new Map(),
    unit = new T.Object3D(),
    c = new T.Color();
  let anchor = new T.Matrix4(),
    motion = null;
  function frame(x = 0, y = 0, z = 0, a = 0) {
    anchor.makeRotationY(a);
    anchor.setPosition(x, y, z);
  }
  function add(geo, x, y, z, w, h, d, color, m = defaultMaterial, ry = 0, rx = 0, rz = 0) {
    unit.position.set(x, y, z);
    unit.rotation.set(rx, ry, rz, 'YXZ');
    unit.scale.set(w, h, d);
    unit.updateMatrix();
    const id = geo.id + '-' + m.id + '-' + !!motion;
    if (!items.has(id)) items.set(id, { geo, m, list: [] });
    items.get(id).list.push([unit.matrix.clone().premultiply(anchor), color, motion]);
  }
  const B = (...args) => add(box, ...args),
    C = (x, y, z, r, h, color, m) => add(pole, x, y, z, r, h, r, color, m);
  function done() {
    const dynamic = [],
      bulbs = [];
    for (const { geo, m, list } of items.values()) {
      const o = new T.InstancedMesh(geo, m, list.length);
      list.forEach(([mat, color], i) => {
        o.setMatrixAt(i, mat);
        if (color?.signal) {
          bulbs.push({ o, i, color });
          o.setColorAt(i, c.setHex(color.signal(0)));
        } else o.setColorAt(i, c.set(color));
      });
      o.castShadow = m !== lit && m !== crown && m !== halo && m !== contact;
      o.receiveShadow = true;
      if (list[0][2]) {
        dynamic.push([o, list]);
        o.frustumCulled = false;
        o.instanceMatrix.setUsage(T.DynamicDrawUsage);
      }
      group.add(o);
    }
    let previous = '';
    group.userData.animate = (t) => {
      if (bulbs.length) {
        const status = aspect(t, 0) + aspect(t, 1);
        if (status !== previous) {
          previous = status;
          for (const { o, i, color } of bulbs) {
            o.setColorAt(i, c.setHex(color.signal(t)));
            o.instanceColor.needsUpdate = true;
          }
        }
      }
      for (const [o, list] of dynamic) {
        list.forEach(([mat, , path], i) => {
          if (path.route) {
            const a = o.instanceMatrix.array,
              e = mat.elements,
              base = i * 16;
            const { cos, sin } = path;
            for (let k = 0; k < 12; k += 4) {
              a[base + k] = cos * e[k] + sin * e[k + 2];
              a[base + k + 2] = cos * e[k + 2] - sin * e[k];
            }
            const x = e[12] - path.x,
              z = e[14] - path.z;
            a[base + 12] = path.x + path.dx + x * cos + z * sin;
            a[base + 13] = e[13] + path.dy;
            a[base + 14] = path.z + path.dz + z * cos - x * sin;
            return;
          }
          if (path.t !== t) {
            const u = path.shuttle
              ? path.shuttle * Math.sin((3.4 * t) / path.shuttle)
              : ((((path.offset + t * path.speed) % path.len) + path.len) % path.len) - path.offset;
            path.dx = u * path.x;
            path.dz = u * path.z;
            path.dy = path.sample(u);
            path.t = t;
          }
          const a = o.instanceMatrix.array;
          a[i * 16 + 12] = mat.elements[12] + path.dx;
          a[i * 16 + 13] = mat.elements[13] + path.dy;
          a[i * 16 + 14] = mat.elements[14] + path.dz;
        });
        o.instanceMatrix.needsUpdate = true;
      }
    };
    return group;
  }
  return { frame, add, B, C, done, move: (p) => (motion = p) };
}
function inside(x, z, p) {
  let b = false;
  for (let k = 0, j = p.length - 2; k < p.length; j = k, k += 2) {
    if (p[k + 1] > z !== p[j + 1] > z && x < ((p[j] - p[k]) * (z - p[k + 1])) / (p[j + 1] - p[k + 1]) + p[k])
      b = !b;
  }
  return b;
}
// Low-cost canopy extends past the high-detail street ring.
export function forest(data, height, season, i, j, near) {
  const { add, done } = batches(),
    r = random(i * 7759 + j * 3589),
    tones = foliage[season];
  function tree(x, z) {
    if (onSquare(x, z) || byClock(x, z)) return;
    let s = 2.2 + r() * 2.2;
    const y = height(x, z),
      c = tones[Math.floor(r() * tones.length)];
    if (near && season !== 3) {
      summerCrown();
      add(pole, x, y + s * 0.644, z, 0.16, s * 1.288, 0.16, 0x45392d);
      add(branches, x, y + s * 1.63, z, s * 1.42, s * 1.54, s * 1.42, c, green, x + z);
      return;
    }
    add(farTree, x, y + s * 1.36, z, s, s * 1.31, s, c);
    if (near) {
      for (let j = 0; j < 4; j++)
        add(
          farTree,
          x + s * 0.53 * Math.cos(j * 1.57),
          y + s * 1.31,
          z + s * 0.53 * Math.sin(j * 1.57),
          s * 0.69,
          s * 0.86,
          s * 0.68,
          new T.Color(c).multiplyScalar(0.66 + 0.067 * j),
        );
    }
  }
  for (const [key, p, ...holes] of data.a) {
    if (!['wood', 'park'].includes(key)) continue;
    const step = key === 'wood' ? (near ? 10 : 14) : 16;
    const xs = p.filter((_, i) => !(i % 2)),
      zs = p.filter((_, i) => i % 2);
    const u = Math.max(...xs) / 10,
      v = Math.max(...zs) / 10;
    for (let a = Math.min(...xs) / 10; a < u; a += step)
      for (let b = Math.min(...zs) / 10; b < v; b += step) {
        const x = a + r() * step,
          z = b + r() * step;
        if (inside(10 * x, 10 * z, p) && !holes.some((h) => inside(10 * x, 10 * z, h))) tree(x, z);
      }
  }
  for (let k = 0; k < data.t.length; k += 2) tree(data.t[k], data.t[k + 1]);
  return done();
}
export function decorate(cells, height, cx, cz, season) {
  const { add, B, C, frame, done, move } = batches(),
    winter = season === 3,
    tones = foliage[season];
  const ny = city === 'newyork';
  // Preserve the handcrafted plaza, its crowd and the marked carriageway.
  const active = !isKyiv || Math.hypot(cx + 385, cz + 5350) > 435;
  const network = active ? streets(cells, cx, cz, !ny, city) : null;
  const flow = network ? traffic(network, height) : null;
  const shadow = (w, d) => add(leaf, 0, 0.026, 0, w, d, 1, 0x100f15, contact, 0, -pi / 2);
  const draw = { B, C, frame, add, plane: leaf, lit, halo, pole, solid, metal, city, shadow };
  const stats = { shops: 0, stairs: 0, signals: 0, cars: 0, taxis: 0, rooftops: 0, balconies: 0 };
  const blocks = network
    ? cells.flatMap((c) => c.homes).filter((h) => Math.hypot(h.x - cx, h.z - cz) < 230)
    : [];
  if (network) {
    roadPaint(network, cx, cz, winter, blocks, ny);
    if (!winter) summerCrown();
    stats.signals = signals(network, draw, height, cx, cz);
  } else if (isKyiv) hideRoadPaint();
  let rand,
    trees = 0;
  const near = (x, z, d = 150) => Math.hypot(x - cx, z - cz) < d;
  const pick = (a) => a[Math.floor(rand() * a.length)];
  function tree(x, z, size) {
    if ((isKyiv && Math.hypot(x + 874, z + 6320) < 10) || byClock(x, z) || khreshchatyk(x, z)) return;
    const detail = near(x, z, 91) && trees++ < 55;
    frame(x, height(x, z), z);
    const color = new T.Color(pick(tones));
    const habit = Math.abs(Math.round(x * 17 + z * 13)) % 6;
    const spread = [0.72, 0.91, 1.18, 1.06, 0.84, 1.23][habit];
    const reach = [1.35, 1.15, 0.86, 1, 1.21, 0.91][habit];
    C(0, size * 2.2, 0, 0.155 * size, size * 4.4, 0x48392c);
    if (network) {
      shadow(2.1 * size, 2.1 * size);
      const shape = random(Math.imul(Math.round(x * 10), 1867) ^ Math.round(z * 10));
      for (let j = 0; j < (detail ? 6 : 4); j++) {
        const a = j * 2.4 + habit,
          h = size * (4.71 + shape() * 0.95 + (j === 0 ? 1.48 : 0));
        const d = j === 0 ? 0 : size * (0.91 + shape() * 0.61) * spread;
        const u = Math.sin(a) * d,
          v = Math.cos(a) * d;
        const r = size * (1.4 + shape() * 0.68);
        const tint = color.clone().multiplyScalar((j === 0 ? 1.08 : 0.67) + shape() * 0.32);
        const length = h - size * 2.98;
        add(
          pole,
          u * 0.5,
          h - length * 0.5,
          v * 0.5,
          0.077,
          Math.hypot(d, length),
          0.077,
          0x55402e,
          solid,
          a,
          Math.atan2(d, length),
        );
        if (!winter) add(branches, u, h, v, r * spread, r * 1.19 * reach, r * spread, tint, green, a);
        else
          for (const side of [-1, 1])
            add(pole, u + side * 0.27, h + 0.44, v, 0.032, 1.32, 0.032, 0x544334, solid, 0, 0, side * 0.52);
      }
      return;
    }
    for (let j = 0; j < (detail ? 9 : 4); j++) {
      const a = 2.4 * j,
        h = (4.45 + rand() * 0.91 + (j > 5 ? 1.58 : 0)) * size;
      const u = Math.sin(a) * size * 1.08 * spread,
        v = Math.cos(a) * size * 1.08 * spread,
        r = (1.12 + rand() * 0.61) * size;
      const tint = color.clone().multiplyScalar((j > 5 ? 0.99 : 0.59) + 0.43 * rand());
      if (detail)
        add(pole, u * 0.5, h - 1.36 * size, v * 0.5, 0.074, 3.34 * size, 0.074, 0x55402e, solid, a, 0.37);
      add(round, u, h, v, r * spread, winter ? r * 0.37 : r * 1.12 * reach, r * spread, tint);
      if (!winter && detail)
        for (let k = 0; k < 28; k++) {
          let b = k * 2.4,
            e = k / 14 - 1,
            q = r * spread * Math.sqrt(1 - e * e);
          add(
            leaf,
            u + Math.cos(b) * q,
            h + e * r * reach,
            v + Math.sin(b) * q,
            1.68 * size,
            1.58 * size,
            1,
            tint.clone().multiplyScalar(1 + e * 0.36),
            crown,
            pi / 2 - b,
            rand() * 2 - 1,
            rand() * pi,
          );
        }
    }
  }
  function person(x, z, a) {
    frame(x, height(x, z) + 0.04, z, a);
    if (network) {
      shadow(0.82, 0.96);
      const style = random(Math.imul(Math.round(x * 20), 11939) ^ Math.round(z * 71));
      const choose = (a) => a[Math.floor(style() * a.length)];
      const skin = choose([0xe1ac84, 0x9f6345, 0x734735, 0xc7895a, 0xf0c094]);
      const hair = choose([0x2b211f, 0x583c28, 0x2b2320, 0xad7846, 0xb9a991]);
      const shirt = choose([
        0xba5f37, 0x303541, 0x465569, 0x487777, 0xe0c08b, 0x9a3e32, 0x6082a1, 0x59334a, 0xddd8ce,
      ]);
      const pants = choose([0x263544, 0x3d4655, 0x242529, 0x614d37]);
      const scale = 0.91 + style() * 0.17;
      const part = (x, y, z, w, h, d, col, rx = 0) =>
        add(round, x * scale, y * scale, z * scale, w * scale, h * scale, d * scale, col, solid, 0, rx);
      part(0, 1.09, 0, 0.273, 0.429, 0.194, shirt);
      part(0, 1.543, 0, 0.149, 0.212, 0.163, skin);
      part(0, 1.63, -0.032, 0.162, 0.151, 0.172, hair);
      if (style() < 0.38) part(0, 1.17, -0.189, 0.19, 0.25, 0.112, pants);
      for (const sign of [-1, 1]) {
        part(sign * 0.112, 0.597, -sign * 0.05, 0.112, 0.29, 0.12, pants, -sign * 0.32);
        part(sign * 0.107, 0.257, -sign * 0.135, 0.089, 0.245, 0.092, pants, -sign * 0.19);
        part(sign * 0.107, 0.074, 0.05 - sign * 0.192, 0.104, 0.083, 0.172, 0x2e2823);
        part(sign * 0.221, 1.17, sign * 0.043, 0.085, 0.212, 0.091, shirt, -sign * 0.27);
        part(sign * 0.232, 0.906, sign * 0.126, 0.067, 0.162, 0.065, skin, -sign * 0.43);
      }
      return;
    }
    const coat = pick([0xd46e38, 0x283948, 0x477783, 0xe2c292, 0xbc3c32, 0x6082a1, 0x76394a]);
    C(0, 1.05, 0, 0.219, 0.66, coat);
    add(round, 0, 1.53, 0, 0.172, 0.219, 0.179, 0xdba077);
    add(round, 0, 1.65, -0.04, 0.19, 0.159, 0.18, 0x392924);
    for (const t of [-1, 1]) {
      add(pole, 0.11 * t, 0.42, 0, 0.09, 0.85, 0.09, iron, solid, 0, t * 0.26);
      add(pole, 0.24 * t, 1.04, 0, 0.071, 0.53, 0.071, coat, solid, 0, -t * 0.34);
      B(0.11 * t, 0.07, -t * 0.106, 0.18, 0.128, 0.34, 0x2a2728);
    }
  }
  function car(x, z, a, bus, route) {
    frame(x, height(x, z) + 0.03, z, a);
    move(route);
    if (network) {
      shadow(bus ? 11.4 : 5.48, bus ? 3.49 : 2.62);
      stats.cars++;
      if (vehicle(draw, bus, rand, ny ? (Math.abs(x) < 2700 && z < -700 ? 0.27 : 0.08) : 0.042))
        stats.taxis++;
      move(null);
      return;
    }
    const paint = bus
      ? 0xeeb031
      : pick([0xa72f22, 0xefeae1, 0xd8d5c3, 0x396691, 0x323946, 0x5a615e, 0x9d9fa7, 0x813333]);
    const w = bus ? 8.1 : 4.27,
      d = bus ? 2.39 : 1.82;
    B(0, 0.66, 0, w, 0.75, d, paint, metal);
    B(-0.15, bus ? 1.87 : 1.215, 0, bus ? w - 0.08 : 2.33, bus ? 1.69 : 0.59, d - 0.14, 0x1c303a, metal);
    if (!bus)
      for (let s of [-1, 1])
        B(-0.15 + 1.18 * s, 1.228, 0, 0.63, 0.098, 1.62, 0x20333e, metal, 0, 0, -s * 1.02);
    B(-0.15, bus ? 2.74 : 1.516, 0, bus ? w : 2.15, 0.096, d - 0.15, paint, metal);
    for (let s of [-1, 1]) {
      for (let j = 0; j < (bus ? 7 : 1); j++)
        B(
          bus ? -3.22 + j * 1.08 : -0.15,
          bus ? 1.8 : 1.24,
          s * (d / 2 - 0.05),
          0.086,
          bus ? 1.65 : 0.59,
          0.078,
          paint,
        );
      for (let t of [-1, 1]) {
        const u = t * w * 0.312;
        add(pole, u, 0.371, s * d * 0.45, 0.37, 0.252, 0.37, 0x17181d, solid, 0, pi / 2);
        add(pole, u, 0.371, s * (d * 0.45 + 0.14), 0.212, 0.035, 0.212, 0xc2c4c6, metal, 0, pi / 2);
        B(t * w * 0.5, 0.78, s * 0.59, 0.067, 0.163, 0.43, t > 0 ? 0xffedb2 : 0xff3213, lit);
      }
    }
    move(null);
  }
  for (const { homes, data } of cells) {
    for (const {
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
      name,
      poly,
      holes,
    } of homes) {
      if (!near(x, z, church ? 650 : 220)) continue;
      rand = random(ny ? Math.imul(id, 2654435761) : id);
      const trim = ny ? pick([0x50443d, 0x37383a, 0xc8b399, 0x987f6c, 0xbcb1a3]) : old ? cream : 0xd7cdbb;
      if (
        ny &&
        area > 90 &&
        near(x, z, 155) &&
        !church &&
        contains({ poly, holes }, x, z) &&
        [poly, ...holes].every((ring) =>
          ring.every((p, i) => {
            const q = ring[(i + 1) % ring.length],
              u = q.x - p.x,
              v = q.y - p.y,
              t = clamp(((x - p.x) * u + (z - p.y) * v) / (u * u + v * v || 1), 0, 1);
            return Math.hypot(p.x + t * u - x, p.y + t * v - z) > 2.15;
          }),
        )
      ) {
        frame(x, top, z);
        const yaw = Math.atan2(edges[0]?.a.y - edges[0]?.b.y, edges[0]?.b.x - edges[0]?.a.x) || 0;
        if (h > 19 && rand() < 0.196 && area > 180) {
          stats.rooftops++;
          const r = 1.74;
          for (const t of [-1, 1]) B(t * 0.97, 0.96, 0, 0.24, 2, 2.14, iron);
          C(0, 3.94, 0, r, 4.19, 0x926140);
          for (const y of [1.914, 3.259, 4.65, 5.98]) C(0, y, 0, r + 0.036, 0.114, iron);
          C(0, 6.143, 0, r + 0.16, 0.24, 0x484947);
        } else if (rand() < 0.78) {
          stats.rooftops++;
          B(0, 0.611, 0, 3.22, 1.24, 2.12, 0x858785, solid, yaw);
          B(0, 1.248, 0, 3.34, 0.112, 2.28, 0xc8c3b5, solid, yaw);
          for (const t of [-1, 1]) {
            C(0.743 * t * Math.cos(yaw), 1.34, -0.743 * t * Math.sin(yaw), 0.545, 0.099, 0x384146);
          }
        }
      }
      if (
        (isKyiv || city === 'lviv' || city === 'tbilisi') &&
        church &&
        area > 120 &&
        !/фундамент|дзвіниця/i.test(name)
      ) {
        const radius = clamp(Math.sqrt(area) * 0.117, 2.22, 5.1);
        frame(x, top, z);
        for (const [u, v, s] of [
          [0, 0, 1.25],
          [-1.42, -1.42, 0.62],
          [1.42, -1.42, 0.62],
          [-1.42, 1.42, 0.62],
          [1.42, 1.42, 0.62],
        ]) {
          const r = radius * s,
            X = u * radius,
            Z = v * radius;
          C(X, r * 0.91, Z, r * 0.94, r * 1.86, cream);
          C(X, r * 1.69, Z, r * 1.09, r * 0.25, 0x226664);
          add(onion, X, r * 1.78, Z, r, r * 1.58, r, /Андріїв/.test(name) ? 0x26777a : 0xe3a633, metal);
          C(X, r * 3.51, Z, 0.09, r * 0.87, 0xffbe44, metal);
          B(X, r * 3.72, Z, r * 0.45, 0.112, 0.112, 0xeebb55, metal);
          for (let k = 0; k < 10; k++)
            B(
              X + Math.sin(k * 0.628) * r * 0.93,
              r * 0.91,
              Z + Math.cos(k * 0.628) * r * 0.93,
              r * 0.28,
              r * 0.9,
              0.12,
              0x254047,
              solid,
              k * 0.628,
            );
        }
      }
      if (!near(x, z, 215)) continue;
      for (const { a, b, len, n, mansard } of edges) {
        const angle = Math.atan2(a.y - b.y, b.x - a.x),
          X = (a.x + b.x) / 2,
          Z = (a.y + b.y) / 2;
        if (!near(X, Z, 173)) continue;
        frame(X, ground, Z, angle);
        B(0, h - 0.21, 0.13, len + 0.15, 0.35, 0.47, trim);
        if (mansard) B(0, h + 0.94, -0.86, len + 0.12, 0.21, 3.05, roof, metal, 0, 0.78);
        if (!near(X, Z, 107) || h < 5) continue;
        B(0, h - 0.59, 0.09, len, 0.12, 0.31, trim);
        const delta = h / floors,
          w = len / n;
        if (network) {
          const street = network.frontage(X, Z, angle);
          if (!street || church || floors < 2 || len < 4.1 || h < 5.25) continue;
          const lot = random(Math.imul(id, 11939) ^ Math.round(X * 3 + Z * 7));
          const floorY = height(X, Z);
          const shop = random(Math.imul(id, 70337) ^ Math.round(X * 93 - Z * 117));
          frame(X, ground, Z, angle);
          B(0, delta - 0.047, 0.12, len, 0.191, 0.43, trim);
          B(0, h - 0.362, 0.24, len, 0.25, 0.61, trim);
          if (!ny && old) {
            for (const sign of [-1, 1]) B(sign * (len / 2 - 0.29), h * 0.5, 0.08, 0.51, h, 0.21, trim);
            for (let k = 1; k < floors; k++) B(0, k * delta, 0.07, len, 0.102, 0.23, trim);
          }
          const projecting =
            !ny &&
            near(X, Z, 89) &&
            localArchitecture(
              draw,
              { h, len, n, delta, floors, trim, mansard, roof },
              random(Math.imul(id, 50021) ^ Math.round(X * 127)),
            );
          const steelFloor =
            ny && floors >= 4 && floors <= 10 && len >= 6.6 && lot() < 0.57 && near(X, Z, 84);
          if (steelFloor) {
            escapeStairs(draw, delta, floors);
            stats.stairs++;
          }
          if (
            !projecting &&
            !steelFloor &&
            city !== 'london' &&
            floors >= 3 &&
            floors <= 8 &&
            len > 6 &&
            near(X, Z, 79) &&
            lot() < (ny ? 0.36 : 0.59)
          ) {
            stats.balconies++;
            const span = Math.min(4.42, len * 0.56);
            for (let k = 1; k < floors; k++) {
              const y = delta * k + 0.15;
              B(0, y, 0.57, span + 0.21, 0.18, 1.19, trim);
              for (const t of [-1, 1]) B(t * span * 0.5, y + 1.05, 0.58, 0.08, 0.074, 1.16, iron);
              for (const f of [0.27, 1.05]) B(0, y + f, 1.135, span + 0.068, 0.078, 0.068, iron);
              for (let j = 0; j <= 16; j++) B((j / 16 - 0.5) * span, y + 0.57, 1.135, 0.04, 1, 0.04, iron);
            }
          }
          if (near(X, Z, 67)) {
            for (let j = 0; j < n; j++) {
              const u = (j + 0.5) * w - len * 0.5;
              for (let k = 1; k < Math.min(10, floors); k++) {
                const sill = k * delta + 0.191 * delta;
                B(u, sill, 0.101, 0.58 * w, 0.112, 0.28, trim);
                if (!projecting && !steelFloor && city !== 'london' && lot() < 0.071 && w > 2.12) {
                  B(u, sill + 0.216, 0.24, 0.79, 0.45, 0.57, 0xc9c1b1);
                  B(u, sill + 0.214, 0.54, 0.626, 0.289, 0.034, 0x475155);
                }
              }
            }
          }
          const outward = (dist) =>
            network.clear(X + Math.sin(angle) * dist, Z + Math.cos(angle) * dist, 0.51);
          if (!outward(0.95)) continue;
          frame(X, Math.min(floorY + 0.12, Math.max(floorY - 0.12, ground)), Z, angle);
          if (
            area > 65 &&
            len > 5.28 &&
            delta > 2.62 &&
            shop() <
              (ny ? (street.w >= 7.8 || Math.abs(X) < 2300 ? 0.9 : 0.59) : street.w >= 7.8 ? 0.78 : 0.48)
          ) {
            const variant = Math.floor(shop() * 12);
            const count = Math.max(1, Math.min(4, Math.floor(len / 8.3))),
              width = len / count;
            for (let j = 0; j < count; j++) {
              const off = (j + 0.5) * width - len * 0.5;
              const u = X + Math.cos(angle) * off,
                v = Z - Math.sin(angle) * off;
              const striped = shop() < 0.43;
              if (!near(u, v, 100)) continue;
              frame(u, height(u, v), v, angle);
              shopfront(
                draw,
                width,
                delta,
                (variant + j * 5) % 12,
                striped && delta > 2.96 && outward(1.81),
                near(u, v, 65) && width > 6.69 && outward(3.86),
              );
              stats.shops++;
            }
          } else {
            B(0, 1.39, 0.178, 1.85, 2.799, 0.365, 0x453129);
            B(0, 1.93, 0.378, 1.25, 1.24, 0.052, 0x1f3442, metal);
            B(0, 2.91, 0.31, 2.47, 0.31, 0.89, trim);
            for (const f of [-1, 1]) B(f * 0.927, 1.374, 0.29, 0.19, 2.74, 0.43, trim);
            for (let j = 0; j < 3; j++)
              B(0, 0.084 + j * 0.165, 1.19 - j * 0.325, 1.95, 0.218, 0.408, 0xa18f7c);
            for (const t of [-1, 1]) B(t * 0.94, 1.07, 0.81, 0.068, 0.079, 1.42, iron, solid, 0, 0.431);
          }
          continue;
        }
        B(0, delta - 0.12, 0.12, len, 0.235, 0.41, trim);
        if (old) {
          for (let s of [-1, 1]) B(s * (len * 0.5 - 0.29), h * 0.5, 0.08, 0.51, h, 0.21, trim);
          for (let j = 1; j < floors; j++) B(0, j * delta, 0.07, len, 0.102, 0.23, trim);
        }
        for (let j = 0; j < n; j++) {
          const u = (j + 0.5) * w - len / 2;
          for (let k = 1; k < Math.min(floors, 10); k++) {
            const y = k * delta + 0.21 * delta;
            if (old) B(u, y, 0.113, 0.58 * w, 0.136, 0.32, trim);
            if (j % 4 === 1 && k < 7 && len > 8) {
              B(u, y - 0.4, 0.56, w * 0.84, 0.184, 1.24, trim);
              B(u, y + 0.52, 1.12, w * 0.83, 0.073, 0.08, iron);
              for (let m = -3; m <= 3; m++) B(u + m * w * 0.128, y + 0.06, 1.12, 0.047, 0.89, 0.053, iron);
              for (let s of [-1, 1]) B(u + s * w * 0.394, y + 0.52, 0.61, 0.06, 0.08, 1, iron);
            }
          }
        }
        if (len >= 7 && floors > 1 && !church && area > 140 && near(X, Z, 95) && n >= 2) {
          const k = Math.floor(rand() * signs.length),
            color = parseInt(stores[k][1].slice(1), 16);
          const count = Math.min(4, n),
            width = count * w - 0.35;
          B(0, 1.4, 0.1, width, 2.57, 0.22, iron);
          for (let j = 0; j < count; j++) {
            const u = ((j + 0.5) / count - 0.5) * width;
            B(u, 1.43, 0.224, width / count - 0.13, 2.19, 0.058, 0x233845, metal);
            B(u, 1.45, 0.269, 0.07, 2.31, 0.06, iron);
          }
          B(0, delta - 0.5, 0.22, width, 0.71, 0.31, color);
          add(leaf, 0, delta - 0.5, 0.39, Math.min(width, 5.32), 0.696, 1, 0xffffff, signs[k]);
          if (old && delta > 3.35) {
            B(0, 2.66, 0.8, width, 0.14, 1.32, color, solid, 0, 0.32);
            B(0, 2.36, 1.41, width, 0.26, 0.08, color);
            for (let u = 0.2; u < width; u += 0.47) {
              B(u - width / 2, 2.743, 0.82, 0.134, 0.04, 1.32, cream, solid, 0, 0.32);
              B(u - width / 2, 2.36, 1.455, 0.134, 0.26, 0.03, cream);
            }
          }
        }
      }
    }
    if (network) continue;
    for (const [type, width, bridge, name, p, oneway] of data.r) {
      const walk = type === 'pedestrian',
        w = width / 10;
      if ((bridge && name === 'Метро міст') || w < 4.5 || type === 'rail' || type === 'tram') continue;
      for (let k = 2; k < p.length; k += 2) {
        const x = p[k - 2] / 10,
          z = p[k - 1] / 10,
          dx = p[k] / 10 - x,
          dz = p[k + 1] / 10 - z,
          l = Math.hypot(dx, dz);
        if (l < 5 || !near(x, z, 180 + l)) continue;
        rand = random(Math.floor(x * 11 + z * 151));
        const ux = dx / l,
          uz = dz / l,
          ang = Math.atan2(-dz, dx);
        for (let j = 0; j < l; j += 5) {
          if (!near(x + j * ux, z + j * uz, 143) || onSquare(x + j * ux, z + j * uz)) continue;
          for (const s of [-1, 1]) {
            const off = (w * 0.5 + (walk ? -0.85 : 1.25)) * s;
            const X = x + ux * j - uz * off,
              Z = z + uz * j + ux * off;
            if (name !== 'Хрещатик вулиця' && !bridge && j % 20 === 5 && l > 17)
              tree(X, Z, 0.78 + rand() * 0.65);
            if (j % 25 === 0 && s === 1 && !khreshchatyk(X, Z)) {
              frame(X, height(X, Z), Z, ang);
              C(0, 2.82, 0, 0.074, 5.64, iron);
              C(0, 0.52, 0, 0.149, 1.03, iron);
              B(0, 5.59, -0.66, 0.1, 0.133, 1.51, iron);
              B(0, 5.48, -1.26, 0.39, 0.14, 0.82, 0xffe2ab, lamp);
              add(leaf, 0, 0.17, -1, 13, 13, 1, 0xffb761, halo, 0, -pi / 2);
              add(leaf, 0, 5.33, -1.26, 3.4, 3.4, 1, 0xffc767, halo);
              add(leaf, 0, 5.33, -1.26, 3.4, 3.4, 1, 0xffc767, halo, pi / 2);
            }
            if (!bridge && !khreshchatyk(X, Z) && near(X, Z, 99) && rand() < (walk ? 0.63 : 0.39)) {
              const U = X + ux * 1.29 + rand() * 2.5 - 1,
                V = Z + uz * 1.29 + rand() * 2.5 - 1;
              if (l > 13)
                move({
                  x: ux,
                  z: uz,
                  len: l,
                  offset: j,
                  speed: s * (1.06 + rand() * 0.54),
                  sample: (d) => height(U + ux * d, V + uz * d) - height(U, V),
                });
              person(U, V, ang + (s * pi) / 2);
              move(null);
            }
          }
        }
        if (!walk && l >= 19) {
          for (let s of oneway ? [1] : [-1, 1]) {
            const count = Math.floor(l / 21);
            for (let j = 0; j < count; j++) {
              const offset = ((j + 0.43) * l) / count;
              const lane = (city === 'london' ? -1 : 1) * w * 0.23 * s,
                X = x + ux * offset - uz * lane,
                Z = z + uz * offset + ux * lane;
              if (!near(X, Z, 140) || onSquare(X, Z)) continue;
              const Y = height(X, Z);
              car(X, Z, ang + (s === 1 ? 0 : pi), w > 8 && rand() < 0.14, {
                len: l,
                offset,
                speed: s * 5.7,
                x: ux,
                z: uz,
                sample: (u) => height(X + u * ux, Z + u * uz) - Y,
              });
            }
          }
        }
      }
    }
  }
  if (network) {
    const space = (x, z, r) =>
      network.clear(x, z, r) &&
      !blocks.some((b) => Math.abs(x - b.x) < 100 && Math.abs(z - b.z) < 100 && contains(b, x, z));
    stats.trams = istiklal(network, draw, height, cx, cz, move);
    stats.walkers = 0;
    const buses = [];
    for (const walk of network.walks) {
      const s = walkingLine(walk, network.tracks);
      if (s.len < 3) continue;
      rand = random(Math.imul(Math.round(s.a.x * 10), 6947) ^ Math.round(s.b.z * 111));
      const count = Math.min(24, Math.ceil(s.len / 5));
      for (let i = 0; i < count; i++) {
        const d = (s.len * (i + 0.18 + rand() * 0.64)) / count,
          f = i % 2 ? 1 : -1;
        const tramWalk = s.shared || (city === 'istanbul' && /stiklal/i.test(s.name));
        const off = tramWalk
          ? f * (2.44 + rand() * 0.79)
          : f * (0.46 + rand() * 0.29) * Math.min(2.1, s.w * 0.45);
        const x = s.a.x + s.u * d - s.v * off,
          z = s.a.z + s.v * d + s.u * off;
        if (!near(x, z, 96) || !space(x, z, 0.53)) continue;
        const base = height(x, z);
        if (s.len > 12)
          move({
            x: s.u,
            z: s.v,
            len: s.len,
            offset: d,
            speed: f * (1.06 + rand() * 0.4),
            sample: (t) => height(x + t * s.u, z + t * s.v) - base,
          });
        person(x, z, s.yaw + f * pi * 0.5);
        move(null);
        stats.walkers++;
      }
    }
    for (const s of network.segments) {
      const { a, b, u, v, w, yaw, len, highway, one } = s;
      const start = a.clearance ? a.clearance + 4.8 : 0,
        end = b.clearance ? len - b.clearance - 4.8 : len;
      if (end - start < 2.5) continue;
      rand = random(Math.imul(Math.round(a.x * 10), 11587) ^ Math.round(a.z * 1537));
      if (!highway && s.kind !== 'service') {
        for (const side of [-1, 1]) {
          const off = (w * 0.5 + 1.13) * side;
          for (let d = start + 2 + rand() * 4; d < end - 1.5; d += 9.5 + rand() * 2) {
            const x = a.x + u * d - v * off,
              z = a.z + v * d + u * off;
            if (!near(x, z, 125) || !space(x, z, 0.69)) continue;
            const pick = rand();
            if (pick < 0.37) {
              tree(x, z, 0.66 + 0.31 * rand());
              frame(x, height(x, z), z, yaw);
              B(0, 0.045, 0, 1.79, 0.095, 1.18, 0x544c43);
              for (const f of [-1, 1]) B(0, 0.14, f * 0.584, 1.85, 0.119, 0.09, iron);
            } else
              fittings(
                draw,
                x,
                height(x, z),
                z,
                yaw,
                side,
                pick < 0.61 ? 0 : pick < 0.78 ? 1 : pick < 0.93 ? 2 : 3,
              );
          }
          for (let d = start + 1.2 + rand() * 5; d < end - 1; d += 6 + rand() * 6) {
            const shift = off + side * (0.98 + rand() * 0.64);
            const x = a.x + u * d - v * shift,
              z = a.z + v * d + u * shift;
            if (!near(x, z, 92) || !space(x, z, 0.47)) continue;
            if (end - start > 11) {
              const h = height(x, z);
              move({
                x: u,
                z: v,
                len: end - start,
                offset: d - start,
                speed: side * (1.02 + rand() * 0.48),
                sample: (t) => height(x + t * u, z + t * v) - h,
              });
            }
            person(x, z, yaw + side * pi * 0.5);
            move(null);
          }
        }
      }
      const run = end - start;
      if (run < 8.7) continue;
      rand = random(Math.imul(Math.round(a.z * 10), 564079) ^ Math.round(a.x * 105) ^ Math.round(b.z * 21));

      for (const lane of lanes(w, one).centres) {
        const direction = directionFor(one, lane, network.left);
        const count = Math.max(1, Math.floor(run / 19));
        for (let i = 0; i < count; i++) {
          const d = start + ((i + 0.23 + 0.54 * rand()) * run) / count;
          const x = a.x + d * u - v * w * lane,
            z = a.z + d * v + u * w * lane;
          if (!near(x, z, 134)) continue;
          const londonBus =
            city === 'london' &&
            /Oxford Street|Strand|Regent Street|Piccadilly|Trafalgar Square/.test(s.name);
          const bus =
            run > 32 &&
            (w > 8 || londonBus) &&
            rand() < (londonBus ? 0.28 : 0.086) &&
            !buses.some((b) => Math.hypot(x - b.x, z - b.z) < (londonBus ? 42 : 23));
          if (bus) buses.push({ x, z });
          car(x, z, yaw + (direction < 0 ? pi : 0), bus, flow.spawn(s, lane, d, bus));
        }
      }
    }
    stats.buses = buses.length;
    const platforms = flow.platforms((x, z) => near(x, z, 158) && space(x, z, 0.48));
    stats.platforms = platforms.length;
    for (const stop of platforms) {
      const { x, z, u, v, side } = stop;
      frame(x, height(x, z), z, Math.atan2(-v, u));
      C(0, 1.55, 0, 0.072, 3.1, iron);
      B(0, 2.88, 0, 0.71, 0.78, 0.11, 0x2864a5);
      for (const f of [-1, 1]) {
        B(0, 2.88, f * 0.061, 0.52, 0.49, 0.028, 0xffffff);
        B(0, 2.94, f * 0.082, 0.4, 0.187, 0.024, 0x17395c);
        for (const k of [-1, 1]) B(k * 0.16, 2.65, f * 0.082, 0.092, 0.107, 0.025, 0x17395c);
      }
      B(0, 1.68, 0, 0.44, 0.6, 0.082, 0xf5ebd6);
      for (let j = 0; j < 4; j++) B(0, 1.85 - j * 0.113, -side * 0.05, 0.36, 0.033, 0.012, 0x183444);
    }
  }
  if (isKyiv && near(-385, -5350, 415)) {
    rand = random(8384);
    for (let j = 0; j < 290; j++) {
      const north = j > 164,
        u = rand() * (north ? 49 : 80) - (north ? 23 : 40),
        v = north ? 138 + rand() * 139 : rand() * 117 - 23;
      if (north) {
        if (
          (v > 219 && Math.abs(u) < 19) ||
          (Math.abs(u - 2) < 6 && v > 143 && v < 215) ||
          (Math.abs(Math.abs(u - 2) - 15) < 4.3 && v > 169 && v < 214)
        )
          continue;
      } else if (
        Math.hypot(u, v) < 13 ||
        Math.hypot(u + 22, v - 53) < 8 ||
        Math.hypot(u - 32, v - 41) < 13 ||
        (v < 19 && Math.abs(u) > 35) ||
        (u < -15 && v > 63 && v < 80)
      )
        continue;
      const [x, z] = world(u, v);
      if (near(x, z, 225)) person(x, z, rand() * pi * 2);
    }
    for (const side of [-1, 1]) {
      for (let i = 0; i < 13; i++) tree(...world(side < 0 ? -48 : 51, 144 + i * 8), 1 + rand() * 0.48);
      for (let i = 0; i < 10; i++)
        tree(...world(side * 40 + rand() * 5, -108 + rand() * 46), 0.94 + rand() * 0.48);
      for (let i = 0; i < 5; i++) tree(...world(side * 26, 159 + i * 17), 0.55 + rand() * 0.35);
    }
    for (let i = 0; i < 44; i++) tree(...world(-115 + rand() * 21, -93 + i * 3.73), 1.38 + rand() * 0.85);
    for (let i = 0; i < 13; i++) tree(...world(-66 + rand() * 8, 15 + i * 6.2), 0.85 + rand() * 0.54);
    for (let s of [-1, 1]) {
      for (let i = 0; i < 14; i++) tree(...world(s * (34 + rand() * 9), -144 + i * 5.46), 1 + rand() * 0.56);
      for (let i = 0; i < 8; i++) tree(...world(s * (16 + rand() * 5), -139 + i * 4.9), 0.82 + rand() * 0.43);
      for (let i = 0; i < 5; i++) tree(...world(2 + s * 17, 245 + i * 8), 0.8 + rand() * 0.39);
    }
  }
  const result = done();
  if (network) {
    const animate = result.userData.animate;
    let last = null,
      seconds = 0;
    Object.assign(stats, {
      seconds: 0,
      crossings: 0,
      waiting: 0,
      through: flow.routes.filter((r) => r.stops.length && r.cars.length).length,
    });
    result.userData.animate = (t) => {
      const dt = last === null ? 0 : Math.min(0.12, Math.max(0, t - last));
      last = t;
      seconds += dt;
      flow.step(seconds, dt, stats);
      animate(seconds);
    };
    result.userData.stats = stats;
    result.userData.routes = flow.routes;
  }
  return result;
}
export function special(height) {
  if (!isKyiv) return cityMonument(batches, height, lit);
  const group = new T.Group();
  const church = batches(monument);
  landmarks(church, height, 'andrew');
  group.add(church.done(), buildSquare(batches, { halo, leaf, lit, lamp }));
  const { B, C, frame, done } = batches();
  const x = 2121,
    z = -4378,
    dx = 643,
    dz = -279,
    L = Math.hypot(dx, dz);
  frame(x, 0, z, Math.atan2(-dz, dx));
  B(L / 2, 16, 0, L, 2.4, 28, 0xbfb7a8);
  B(L / 2, 17.24, 0, L, 0.14, 26.8, 0x44464b);
  for (let side of [-1, 1]) {
    B(L / 2, 17.58, side * 7, L, 0.76, 0.33, 0xd1c7b4);
    B(L / 2, 18.14, side * 13.85, L, 0.18, 0.18, 0x696865);
    B(L / 2, 17.38, side * 9.7, L, 0.08, 0.17, 0xece2d2);
    for (let j = 0; j < 5; j++) B(L / 2, 17.42, side * (0.77 + j * 1.16), L, 0.16, 0.146, 0x8d9298);
    for (let j = 0; j < L; j += 4) C(j, 17.6, side * 13.85, 0.071, 1.22, 0x7e756a);
    for (let j = 0; j < L; j += 28) {
      C(j, 21.23, side * 13.45, 0.14, 8.38, 0x666467);
      B(j, 25.5, side * 12.38, 0.21, 0.2, 2.16, 0xefeedf);
      if (j % 3 === 0) B(j, 18, side * 10, 4.31, 1.48, 1.95, 0x485674);
    }
  }
  for (let j = 0; j <= 10; j++) {
    const X = (j * L) / 10;
    B(X, 4, 0, 4.2, 20, 23, 0xaaa092);
    B(X, 13.59, 0, 5, 2.4, 25, 0xbeb6ac);
    if (j < 10)
      for (let k = 0; k < 14; k++) {
        const u = (k + 0.5) / 14;
        B(X + (u * L) / 10, 14.8 - Math.pow(2 * u - 1, 4) * 3.18, 0, L / 140 + 0.1, 2.4, 25, 0xaaa494);
      }
  }
  group.add(done());
  return group;
}
