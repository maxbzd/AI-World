import { aspect, phaseGroup } from './streetTraffic.js';
import * as T from '../vendor/three.module.min.js';

const steel = 0x273033,
  yellow = 0xeca227;
const sedan = [
  [-2.22, 0.37],
  [-2.21, 0.81],
  [-1.86, 0.965],
  [1.19, 0.96],
  [1.99, 0.818],
  [2.24, 0.623],
  [2.18, 0.34],
];
const glass = [
  [-1.72, 0.91],
  [-0.97, 1.503],
  [0.35, 1.503],
  [1.27, 0.91],
];
const profiles = new Map();
function profile(points) {
  if (profiles.has(points)) return profiles.get(points);
  const shape = new T.Shape(points.map(([x, y]) => new T.Vector2(x, y)));
  const geo = new T.ExtrudeGeometry(shape, {
    depth: 1,
    bevelEnabled: true,
    bevelThickness: 0.052,
    bevelSize: 0.052,
    bevelSegments: 1,
  });
  geo.translate(0, 0, -0.5);
  profiles.set(points, geo);
  return geo;
}
export function vehicle(draw, bus, rand, taxiRate) {
  const { add, B, metal, solid, lit, pole, plane, halo } = draw;
  const c = rand(),
    taxi = !bus && c < taxiRate;
  const van = !taxi && c > 0.84;
  const london = draw.city === 'london';
  const [paint, stripe, cab] = {
    london: [0xb41523, 0x81212a, 0x191b20],
    prague: [0xe7dfcd, 0xb5212f, 0xe5b233],
    berlin: [0xf6c028, 0x48423b, 0xeee1be],
    tbilisi: [0x3588ae, 0xeae8db, 0xeeeae4],
    istanbul: [0xf0c23a, 0x4b4b51, 0xf3b027],
    lviv: [0xf9c634, 0x563a36, 0xf8c636],
    warsaw: [0xe9b432, 0xc42c29, 0xededdf],
    newyork: [0xe6eae7, 0x254b7b, 0xffb715],
  }[draw.city] ?? [0xffcc39, 0x254b7b, 0xededdf];
  const color = bus
    ? paint
    : taxi
      ? cab
      : [0x803630, 0xebebe3, 0x204977, 0xabb2b3, 0x272e35, 0xb02e26, 0x365250, 0xd2cebf][
          Math.floor(rand() * 8)
        ];
  const length = bus ? 9.42 : 4.48,
    side = bus ? 1.19 : 0.926;
  const pane = 0x1b3548;
  if (bus) {
    B(0, 1.59, 0, length, 2.64, 2.38, color, metal);
    B(0, 1.9, 0, length + 0.024, 1.18, 2.412, pane, metal);
    B(0, 1.1, 0, length + 0.038, 0.32, 2.418, stripe);
    if (london) {
      B(0, 3.56, 0, length, 1.58, 2.38, paint, metal);
      B(0, 3.61, 0, length + 0.032, 1.05, 2.413, pane, metal);
      B(0, 4.4, 0, length - 0.1, 0.135, 2.32, paint);
      for (let j = -3; j <= 3; j++) B(j * 1.22, 3.61, 0, 0.074, 1.08, 2.44, steel);
      for (const x of [3.58, -0.92]) {
        B(x, 1.45, -1.226, 1.25, 2.11, 0.07, pane);
        B(x, 1.45, -1.28, 0.056, 2.15, 0.06, steel);
      }
      B(4.748, 2.69, 0, 0.063, 0.404, 1.9, steel);
      B(4.793, 2.69, 0, 0.042, 0.108, 1.33, 0xffb235, lit);
    } else B(-0.56, 3, 0, 4.91, 0.22, 1.54, 0x8e959b);
    const deck = london ? 4.485 : 2.925;
    // Rounded vent covers and inset cooling grilles on the roof.
    B(-1.58, deck + 0.055, 0, 3.83, 0.145, 1.62, london ? stripe : 0x989e9f, metal);
    for (const x of [-2.66, -1.64, -0.62]) {
      add(pole, x, deck + 0.143, 0, 0.428, 0.058, 0.428, steel, solid);
      add(pole, x, deck + 0.172, 0, 0.268, 0.048, 0.268, 0x606467, metal);
    }
    B(2.19, deck + 0.08, 0, 1.11, 0.12, 1.34, 0x55616b, metal);
    B(2.19, deck + 0.16, 0, 0.97, 0.063, 1.21, 0x93a0a8, metal);
    B(-4.76, 0.69, 0, 0.06, 0.43, 1.14, stripe);
    B(-4.806, 0.68, 0, 0.032, 0.164, 0.579, 0xeab351, lit);
    B(-4.761, 1.4, 0, 0.066, 0.53, 1.43, steel);
    for (let j = 0; j < 4; j++) B(-4.81, 1.215 + j * 0.116, 0, 0.047, 0.042, 1.38, stripe);
    for (const f of [-1, 1]) {
      B(-4.76, 1.06, 0.98 * f, 0.06, 0.67, 0.124, 0xde2b1d, lit);
      B(4.3, 2.24, 1.29 * f, 0.09, 0.49, 0.19, steel);
    }
    B(4.762, 2.32, 0, 0.07, 0.18, 1.48, 0xffba54, lit);
  } else {
    add(profile(sedan), 0, 0, 0, 1, 1, 1.69, color, metal);
    const wagon = !van && ((london && taxi) || (!taxi && c > 0.59));
    add(profile(glass), 0, 0, 0, 1, 1, 1.51, pane, metal);
    if (wagon) {
      B(-0.967, 1.24, 0, 2.136, 0.681, 1.65, pane, metal);
      B(-0.76, 1.601, 0, 2.675, 0.119, 1.705, color, metal);
      B(-2.025, 1.231, 0, 0.088, 0.703, 1.733, color, metal);
      B(-2.086, 1.308, 0, 0.057, 0.45, 1.51, pane, metal);
      for (const side of [-1, 1]) {
        B(-1.36, 1.223, 0.842 * side, 0.117, 0.66, 0.068, color, metal);
        B(-0.73, 1.691, 0.61 * side, 2.49, 0.078, 0.08, steel);
      }
    }
    B(-0.305, 1.55, 0, 1.49, 0.086, 1.62, color, metal);
    if (van) {
      B(-0.88, 1.43, 0, 2.53, 1.167, 1.765, color, metal);
      B(-2.16, 1.56, 0, 0.042, 0.63, 1.36, pane, metal);
    }
    if (taxi) {
      B(-0.32, 1.695, 0, 0.25, 0.22, 0.91, 0xfcf5cf, lit);
      B(-0.32, 1.834, 0, 0.28, 0.06, 0.95, steel);
    }
    B(2.198, 0.556, 0, 0.11, 0.207, 1.02, 0x161c21);
    B(-2.269, 0.486, 0, 0.05, 0.154, 0.491, london ? 0xe7b24c : 0xe7dfce);
    B(2.266, 0.548, 0, 0.042, 0.133, 0.453, 0xe6e6dc);
    B(2.19, 0.373, 0, 0.09, 0.086, 1.58, steel);
    B(-2.178, 0.368, 0, 0.126, 0.077, 1.625, steel);
    B(-2.251, 0.766, 0, 0.064, 0.045, 1.614, 0x999ea1, metal);
    for (const f of [-1, 1]) {
      B(0.815, 1.239, 0.79 * f, 1.081, 0.064, 0.066, color, metal, 0, 0, -0.559);
      if (!van && !wagon) B(-1.358, 1.248, 0.795 * f, 0.979, 0.083, 0.081, color, metal, 0, 0, 0.667);
      B(0.03, 0.948, 0.904 * f, 2.33, 0.039, 0.052, steel);
      B(0.632, 0.84, 0.932 * f, 0.183, 0.042, 0.044, 0xb2bac1, metal);
    }
  }
  for (const s of [-1, 1]) {
    if (bus) {
      for (let k = -3; k <= 3; k++) B(k * 1.22, 1.87, s * 1.216, 0.071, 1.21, 0.056, steel);
    } else {
      B(-0.16, 1.242, s * 0.841, 0.091, 0.604, 0.061, steel);
      B(0.921, 1, s * 0.982, 0.25, 0.156, 0.23, color, metal);
      B(-0.43, 0.84, s * 0.932, 0.207, 0.041, 0.04, 0xb2bac1, metal);
      if (taxi) B(-0.17, 0.693, 0.94 * s, 1.25, 0.117, 0.032, 0x202124);
    }
    for (const f of [-1, 1]) {
      const x = length * 0.302 * f,
        r = bus ? 0.481 : 0.342;
      add(pole, x, r, s * (side - 0.098), r, 0.273, r, 0x141719, solid, 0, Math.PI / 2);
      add(pole, x, r, s * (side + 0.052), r * 0.61, 0.042, r * 0.61, 0xb5b9bc, metal, 0, Math.PI / 2);
      B(f * length * 0.5, 0.691, s * side * 0.672, 0.108, 0.155, 0.394, f === 1 ? 0xfff3c9 : 0xf52821, lit);
    }
  }
  for (const f of [-1, 1]) {
    const x = length * 0.5 * f;
    for (const sideSign of [-1, 1]) {
      add(
        plane,
        x + f * 0.1,
        0.701,
        sideSign * side * 0.67,
        1.48,
        1.25,
        1,
        f > 0 ? 0xffedbe : 0xe81609,
        halo,
        Math.PI / 2,
      );
    }
    add(
      plane,
      x + f * (f > 0 ? 1.9 : 0.53),
      0.09,
      0,
      f > 0 ? 7.81 : 2.87,
      3.76,
      1,
      f > 0 ? 0xc3b088 : 0xb52617,
      halo,
      0,
      -Math.PI / 2,
    );
  }
  return taxi;
}

// One reusable sheet of local street names. Both faces use upright lettering.
let plates;
function streetName(draw, labels, name) {
  if (!name) return;
  if (!plates) {
    const canvas = document.createElement('canvas');
    canvas.width = 512;
    canvas.height = 2048;
    const map = new T.CanvasTexture(canvas);
    map.colorSpace = T.SRGBColorSpace;
    map.anisotropy = 4;
    plates = new T.MeshLambertMaterial({ map, emissive: 0x090c0b });
    plates.onBeforeCompile = (s) => {
      s.vertexShader = s.vertexShader.replace(
        '#include <uv_vertex>',
        `
       #include <uv_vertex>
       float row=floor(instanceColor.r*32.);
       vMapUv=vec2(uv.x,(31.-row+.012+uv.y*.976)/32.);
     `,
      );
      s.fragmentShader = s.fragmentShader.replace('#include <color_fragment>', '');
    };
  }
  const { B, add, plane } = draw;
  if (!labels.has(name)) {
    if (labels.size >= 32) return;
    const g = plates.map.image.getContext('2d');
    g.save();
    g.translate(0, 64 * labels.size);
    const light = draw.city === 'london' || draw.city === 'berlin';
    g.fillStyle =
      { newyork: '#095039', warsaw: '#15418e', prague: '#912530', istanbul: '#a72536' }[draw.city] ??
      (light ? '#efeee6' : '#16365e');
    g.fillRect(0, 0, 512, 64);
    g.strokeStyle = light ? '#282831' : '#eff7ee';
    g.lineWidth = 3;
    g.strokeRect(4, 4, 504, 56);
    g.font = 'bold 46px Arial, sans-serif';
    g.textAlign = 'center';
    g.fillStyle = light ? '#181821' : '#ffffff';
    g.fillText(
      name
        .replace(/Street$/, 'St')
        .replace(/Avenue$/, 'Av')
        .replace(/Place$/, 'Pl'),
      256,
      48,
      464,
    );
    g.restore();
    labels.set(name, labels.size);
    plates.map.needsUpdate = true;
  }
  B(0.69, 3.69, 0, 1.99, 0.392, 0.094, 0x184132);
  for (const f of [-1, 1])
    add(
      plane,
      0.69,
      3.69,
      f * 0.052,
      1.99,
      0.391,
      1,
      new T.Color((labels.get(name) + 0.5) / 32, 1, 1),
      plates,
      f === 1 ? 0 : Math.PI,
    );
}

export function signals(network, draw, height, cx, cz) {
  const { B, C, frame, lit, add, plane, halo } = draw;
  let count = 0;
  const labels = new Map();
  for (const n of network.junctions) {
    if (Math.hypot(n.x - cx, n.z - cz) > 104) continue;
    const arms = n.arms;
    for (let i = 0; i < arms.length; i++) {
      const arm = arms[i],
        next = arms[(i + 1) % arms.length];
      const cross = arm.u * next.v - arm.v * next.u;
      if (cross < 0.64 || count >= 40) continue;
      const l = (next.w * 0.5 + 0.96 + (arm.u * next.u + arm.v * next.v) * (arm.w * 0.5 + 0.96)) / cross;
      const x = n.x + l * arm.u - arm.v * (arm.w * 0.5 + 0.96),
        z = n.z + l * arm.v + arm.u * (arm.w * 0.5 + 0.96);
      if (!network.clear(x, z, 0.61)) continue;
      const approach = network.left ? next : arm;
      const side = network.left ? -1 : 1;
      frame(x, height(x, z), z, Math.atan2(-approach.v, approach.u));
      streetName(draw, labels, approach.name);
      C(0, 2.96, 0, 0.109, 5.92, steel);
      C(0, 0.51, 0, 0.218, 1.02, steel);
      B(0, 5.68, -side * 1.92, 0.13, 0.137, 4.04, steel);
      B(0, 5.98, -side * 1.95, 0.084, 0.09, 3.98, steel, undefined, 0, side * 0.15);
      const group = phaseGroup(n, approach.u, approach.v);
      const housing = draw.city === 'newyork' ? yellow : 0x303633;
      const lens = (color, off = 0x0e1817) => ({
        signal: (t) =>
          aspect(t, group) === color ? { green: 0x3fff88, amber: 0xffba21, red: 0xff3921 }[color] : off,
      });
      B(0, 4.98, -side * 3.74, 0.53, 1.41, 0.61, housing);
      B(0.281, 4.98, -side * 3.74, 0.081, 1.28, 0.49, steel);
      for (let k = -1; k <= 1; k++) {
        const color = ['green', 'amber', 'red'][k + 1];
        B(0.343, 4.98 + k * 0.386, -side * 3.74, 0.044, 0.256, 0.25, lens(color), lit);
        B(0.395, 5.136 + k * 0.386, -side * 3.74, 0.277, 0.043, 0.34, steel);
        add(plane, 0.414, 4.98 + k * 0.386, -side * 3.74, 1.42, 1.42, 1, lens(color, 0), halo, Math.PI / 2);
      }
      B(0, 2.45, -side * 0.379, 0.4, 0.67, 0.526, housing);
      B(0.218, 2.45, -side * 0.38, 0.055, 0.56, 0.44, 0x151e23);
      B(
        0.255,
        2.45,
        -side * 0.38,
        0.058,
        0.237,
        0.14,
        { signal: (t) => (aspect(t, 1 - group) === 'green' ? 0xe2ffe4 : 0xf15226) },
        lit,
      );
      count++;
    }
  }
  return count;
}

export function fittings(draw, x, y, z, yaw, side, variant) {
  const { frame, B, C, lit, add, plane, halo } = draw;
  frame(x, y, z, yaw + (side < 0 ? Math.PI : 0));
  if (variant === 0) {
    C(0, 3.44, 0, 0.081, 6.88, steel);
    C(0, 0.57, 0, 0.176, 1.14, steel);
    B(0, 6.93, -0.98, 0.1, 0.119, 2.11, steel);
    B(0, 6.596, -0.516, 0.109, 0.103, 1.22, steel, undefined, 0, 0.53);
    B(0, 6.863, -1.952, 0.418, 0.175, 0.93, 0x657276);
    B(0, 6.761, -1.952, 0.35, 0.059, 0.85, 0xffe6b7, lit);
    add(plane, 0, 0.14, -1.63, 13, 13, 1, 0xffb45c, halo, 0, -Math.PI / 2);
    add(plane, 0, 6.69, -1.96, 2.35, 2.35, 1, 0xffca87, halo);
  } else if (variant === 1) {
    for (const h of [0.12, 0.58, 0.97]) C(0, h, 0, 0.31, 0.11, steel);
    C(0, 0.528, 0, 0.267, 0.894, 0x355544);
    C(0, 1.033, 0, 0.19, 0.03, 0x161c1d);
  } else if (variant === 2) {
    C(0, 0.45, 0, 0.175, 0.842, 0xaf3828);
    C(0, 0.86, 0, 0.218, 0.15, steel);
    C(0, 1, 0, 0.11, 0.13, steel);
    B(0, 0.578, 0, 0.563, 0.222, 0.25, 0xb43e28);
  } else {
    for (let i = 0; i < 4; i++) B(0, 0.481, i * 0.135, 1.94, 0.07, 0.108, 0x905834);
    for (let i = 0; i < 3; i++) B(0, 0.68 + i * 0.136, 0.468, 1.94, 0.112, 0.069, 0xa16c46);
    for (const s of [-1, 1]) {
      B(s * 0.82, 0.25, 0.215, 0.083, 0.496, 0.34, steel);
      B(s * 0.82, 0.71, 0.464, 0.083, 0.597, 0.069, steel);
    }
  }
}

// Historic İstiklal tram. Pick one mapped stretch of rail inside the pedestrian
// corridor, with room for the car and its reversing movement at both ends.
export function istiklal(network, draw, height, cx, cz, move) {
  if (draw.city !== 'istanbul') return 0;
  const { B, C, frame, add, pole, solid, metal, lit } = draw;
  let best = 96,
    track,
    mid;
  for (const s of network.tracks) {
    if (s.len < 25) continue;
    const d = s.len / 2,
      x = s.a.x + s.u * d,
      z = s.a.z + s.v * d;
    const dist = Math.hypot(x - cx, z - cz);
    if (dist >= best || !network.clear(x, z, 1.4)) continue;
    if (
      !network.walks.some((w) => {
        if (!/stiklal/i.test(w.name)) return false;
        const t = Math.min(w.len, Math.max(0, (x - w.a.x) * w.u + (z - w.a.z) * w.v));
        return Math.hypot(x - w.a.x - t * w.u, z - w.a.z - t * w.v) < 2.5;
      })
    )
      continue;
    best = dist;
    track = s;
    mid = d;
  }
  if (!track) return 0;
  const { a, u, v, yaw } = track;
  const x = a.x + u * mid,
    z = a.z + v * mid,
    h = height(x, z);
  const red = 0xb02521,
    wood = 0x6a3421,
    cream = 0xffe2ae,
    iron = 0x282834,
    glass = 0x244055;
  // Span wires between the rows of buildings; follow local street grade.
  const span = Math.min(mid - 6, 56);
  for (let i = -3; i <= 3; i++) {
    const t = (i * span) / 3,
      y = height(x + t * u, z + t * v);
    frame(x + t * u, y, z + t * v, yaw);
    B(0, 5.14, 0, 0.042, 0.044, 14, iron);
    if (i < 3) {
      const dx = span / 3,
        dy = height(x + (t + dx) * u, z + (t + dx) * v) - y;
      B(
        dx * 0.5,
        5.11 + dy * 0.5,
        0,
        Math.hypot(dx, dy),
        0.052,
        0.052,
        iron,
        solid,
        0,
        0,
        Math.atan2(dy, dx),
      );
    }
  }
  frame(x, h, z, yaw);
  move({ x: u, z: v, shuttle: span, sample: (d) => height(x + u * d, z + v * d) - h });
  draw.shadow?.(9.82, 3.0);
  B(0, 0.462, 0, 7.83, 0.43, 1.72, iron);
  B(0, 1.24, 0, 8.16, 1.33, 2.13, red);
  B(0, 2.34, 0, 8.06, 1.14, 2.07, glass, metal);
  B(0, 1.79, 0, 8.22, 0.107, 2.22, cream);
  B(0, 0.824, 0, 8.24, 0.077, 2.21, cream);
  B(0, 2.93, 0, 8.25, 0.24, 2.22, red);
  B(0, 3.136, 0, 8.61, 0.21, 2.46, cream);
  B(0, 3.3, 0, 6.54, 0.19, 1.68, 0x795442);
  B(0, 3.42, 0, 6.74, 0.11, 1.84, 0xd9c8aa);
  for (const f of [-1, 1]) {
    for (let i = -5; i <= 5; i++) B(0.779 * i, 2.33, 1.06 * f, 0.092, 1.04, 0.094, wood);
    for (const end of [-1, 1]) {
      add(pole, end * 2.584, 0.38, 0.5 * f, 0.35, 0.198, 0.35, iron, solid, 0, Math.PI / 2);
      B(end * 3.3, 1.17, 1.087 * f, 0.74, 1.22, 0.085, wood);
      B(end * 3.3, 0.49, 1.128 * f, 0.89, 0.14, 0.287, iron);
      B(end * 4.047, 2.33, f * 0.49, 0.084, 0.994, 0.071, cream);
      B(end * 4.118, 1.279, f * 0.717, 0.071, 0.144, 0.13, 0xffcb68, lit);
    }
    B(4.162 * f, 0.686, 0, 0.231, 0.176, 2.27, iron);
    B(f * 4.063, 2.713, 0, 0.08, 0.306, 1.52, 0x3c2a26);
    B(f * 4.128, 2.727, 0, 0.031, 0.076, 0.98, cream);
    B(f * 4.13, 2.725, f * 0.65, 0.035, 0.205, 0.042, cream);
    for (const side of [-1, 1]) {
      B(f * 4.12, 2.25, side * 0.951, 0.134, 1.05, 0.105, wood);
      B(f * 4.145, 2.1, side * 0.455, 0.036, 0.031, 0.707, iron, solid, 0, 0, 0.14);
      B(f * 4.14, 1.603, side * 0.832, 0.081, 0.092, 0.108, cream);
    }
    add(pole, f * 4.115, 1.34, 0, 0.154, 0.118, 0.154, 0xffe3aa, lit, 0, 0, Math.PI / 2);
    B(0.35, 4.259, 0.39 * f, 3.16, 0.055, 0.049, iron, solid, 0, 0, 0.535);
  }
  B(1.72, 5.066, 0, 0.085, 0.08, 1.08, iron);
  move(null);
  return 1;
}
