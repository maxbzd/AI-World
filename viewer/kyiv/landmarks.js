// Model anchors are the projected centres of the OSM footprints (decimetres converted to metres).
import * as T from '../vendor/three.module.min.js';

const pi = Math.PI,
  gold = 0xecad39,
  brass = 0xc58024,
  ivory = 0xfff9e9,
  jade = 0x15544d,
  aqua = 0x7fcac1,
  glass = 0x25394b;
const sphere = new T.SphereGeometry(1, 14, 10),
  rod = new T.CylinderGeometry(1, 1, 1, 16);
const lathe = (points) =>
  new T.LatheGeometry(
    points.map((p) => new T.Vector2(...p)),
    32,
  );
const dome = lathe([
  [1, 0],
  [1, 0.16],
  [0.95, 0.38],
  [0.82, 0.62],
  [0.63, 0.82],
  [0.39, 0.95],
  [0.24, 1],
]);
const cap = lathe([
  [1, 0],
  [0.93, 0.43],
  [0.55, 0.6],
  [0.47, 0.84],
  [0.3, 1],
]);
const bulb = lathe([
  [0.61, 0],
  [1, 0.19],
  [1.07, 0.38],
  [0.97, 0.55],
  [0.61, 0.67],
  [0.34, 0.77],
  [0.13, 1],
]);
const arch = new T.TorusGeometry(1, 0.104, 6, 20, pi);
const ring = new T.TorusGeometry(1, 0.09, 6, 24);
const goldMat = new T.MeshPhongMaterial({ specular: 0xffdea0, shininess: 18, emissive: 0x402508 });
const aluminium = new T.MeshPhongMaterial({ specular: 0x718491, shininess: 15 });
export const replaced = new Set([
  126224880, 1028068634, 1066988862, 343198546, 805290612, 805290618, 805290650, 202329818, 343019430, 805790818,
  805790820, 61286056, 63646060, 288451840, 343003470, 521589088, 996759842, 347214298,
]);
export function landmarks({ add, B, C, frame }, height, site) {
  const orb = (x, y, z, w, h, d, c, m) => add(sphere, x, y, z, w, h, d, c, m);
  function bar(x, y, z, u, v, w, r, c, m) {
    const dir = new T.Vector3(u - x, v - y, w - z),
      length = dir.length();
    const e = new T.Euler().setFromQuaternion(
      new T.Quaternion().setFromUnitVectors(new T.Vector3(0, 1, 0), dir.normalize()),
      'YXZ',
    );
    add(rod, (x + u) / 2, (y + v) / 2, (z + w) / 2, r, length, r, c, m, e.y, e.x, e.z);
  }
  function gilded(x, y, z, r, h) {
    add(bulb, x, y, z, r, h, r, jade, aluminium);
    for (let j = 0; j < 10; j++) {
      const a = j * pi * 0.2;
      let prior;
      for (const [k, t] of [
        [0.61, 0],
        [1, 0.19],
        [1.07, 0.38],
        [0.97, 0.55],
        [0.61, 0.67],
        [0.34, 0.77],
        [0.13, 1],
      ]) {
        const p = [x + Math.sin(a) * k * r, y + t * h, z + Math.cos(a) * k * r];
        if (prior) bar(...prior, ...p, 0.043 * r, gold, goldMat);
        prior = p;
      }
    }
    C(x, y + h, z, 0.175 * r, 0.31 * r, gold, goldMat);
    orb(x, y + h + 0.45 * r, z, 0.24 * r, 0.29 * r, 0.24 * r, gold, goldMat);
    C(x, y + h + 1.07 * r, z, 0.045 * r, 1.06 * r, gold, goldMat);
    B(x, y + h + 1.26 * r, z, 0.72 * r, 0.089 * r, 0.083 * r, gold, goldMat);
  }
  if (site === 'andrew') {
    const x = -853,
      z = -6337,
      y = height(x, z),
      a = -0.87;
    frame(x, y, z, a);
    B(0, 2, 0, 35, 14, 37, 0x76cdc6);
    for (const Y of [0, 4.4, 8.75, 9.24]) B(0, Y, 0, 35.7, 0.36, 37.6, ivory);
    for (let i = 0; i < 4; i++) {
      frame(x, y, z, a + (i * pi) / 2);
      const end = i % 2 ? 17.52 : 18.53;
      for (let k = -4; k <= 4; k++) {
        for (const l of [2.04, 6.56]) {
          B(k * 3.8, l, end, 1.77, 2.86, 0.31, ivory);
          B(k * 3.8, l, end + 0.18, 1.33, 2.4, 0.16, glass);
          B(k * 3.8, l, end + 0.31, 0.091, 2.4, 0.13, ivory);
        }
        B(k * 3.8, 9.94, end, 0.49, 1.3, 0.53, ivory);
        B(k * 3.8, 10.6, end, 0.71, 0.18, 0.77, ivory);
        orb(k * 3.8, 10.94, end, 0.21, 0.34, 0.21, glass);
      }
      B(0, 10.38, end, 35, 0.11, 0.1, glass);
      for (let j = -55; j <= 55; j++) B(j * 0.31, 9.96, end, 0.048, 0.94, 0.049, glass);
      B(0, 16.72, 0, 13.6, 14.76, 28.2, 0xaedbd5);
      for (let u of [-6.6, -5.69, 5.69, 6.6]) {
        C(u, 16.52, 14.35, 0.47, 12.9, ivory);
        for (let l of [11, 22.71]) {
          B(u, l, 14.35, 1.15, 0.65, 1.15, ivory);
          C(u, l + 0.39, 14.35, 0.63, 0.33, gold, goldMat);
        }
      }
      for (let u of [-3, 0, 3]) {
        B(u, 14.04, 14.19, 2.32, 5.79, 0.44, ivory);
        B(u, 14.04, 14.48, 1.7, 5.37, 0.17, glass);
        orb(u, 16.68, 14.45, 0.85, 0.92, 0.104, glass);
        add(arch, u, 16.68, 14.56, 1.16, 1.22, 1, ivory);
        for (let l = 0; l < 7; l++) B(u, 11.79 + l * 0.73, 14.6, 1.74, 0.049, 0.06, 0x91a4a2);
        B(u, 14.37, 14.61, 0.062, 5.8, 0.07, 0x94a79d);
        orb(u, 19.95, 14.22, 1.06, 1.22, 0.33, glass);
        add(ring, u, 19.95, 14.55, 1.22, 1.39, 1, gold, goldMat);
        orb(u, 21.56, 14.45, 0.37, 0.48, 0.19, gold, goldMat);
      }
      for (let l of [10.83, 22.97, 23.5, 24.11]) B(0, l, 13.84, 14.72, 0.44, 2.1, ivory);
      B(0, 24.44, 7.13, 14, 0.49, 14, jade);
      orb(0, 24.46, 13.76, 3.32, 2.71, 0.72, ivory);
      add(arch, 0, 24.38, 14.32, 3.29, 2.67, 1, jade);
      orb(0, 25.49, 14.61, 0.92, 1.36, 0.39, gold, goldMat);
    }
    frame(x, y, z, a);
    for (let j = 0; j < 42; j++) {
      const Y = 9.5 - j * 0.235,
        Z = 18.7 + j * 0.376;
      B(0, Y - 0.24, Z, 7.31, 0.48, 0.47, 0x76574c);
      for (let s of [-1, 1]) {
        B(s * 3.89, Y - 0.74, Z, 0.62, 3.56, 0.46, ivory);
        if (j % 7 === 0) {
          B(s * 4, Y + 0.79, Z, 1.11, 1.76, 1.11, ivory);
          orb(s * 4, Y + 1.93, Z, 0.27, 0.47, 0.27, glass);
        }
      }
    }
    for (let u of [-9.12, 9.12])
      for (let v of [-9.12, 9.12]) {
        C(u, 18.05, v, 2.88, 17.33, ivory);
        for (let j = 0; j < 8; j++) {
          const X = u + 2.57 * Math.cos((j * pi) / 4),
            Z = v + 2.57 * Math.sin((j * pi) / 4);
          C(X, 22.25, Z, 0.37, 21.24, ivory);
          C(X, 22.49, Z, 0.5, 0.6, gold, goldMat);
          C(X, 32.55, Z, 0.45, 0.51, gold, goldMat);
        }
        C(u, 28, v, 1.68, 9.9, 0xb4dad4);
        for (let l of [23.7, 24.25, 32.94, 33.51]) C(u, l, v, 3.04, 0.39, ivory);
        add(cap, u, 33.7, v, 2.84, 2.44, 2.84, jade);
        gilded(u, 36, v, 1.51, 4.32);
      }
    C(0, 28.65, 0, 7.26, 10.31, 0xb3ddd6);
    for (let j = 0; j < 16; j++) {
      const v = (j * pi) / 8;
      C(7.24 * Math.cos(v), 29.06, 7.24 * Math.sin(v), 0.38, 7.53, ivory);
      const u = v + 0.196;
      B(7.22 * Math.cos(u), 28.86, 7.22 * Math.sin(u), 1.44, 4.44, 0.27, glass, aluminium, pi / 2 - u);
      orb(7.22 * Math.cos(u), 31.01, 7.22 * Math.sin(u), 0.75, 0.92, 0.75, glass);
    }
    for (let l of [24.97, 32.7, 33.33]) C(0, l, 0, 7.93, 0.43, ivory);
    add(dome, 0, 33.5, 0, 7.84, 7.42, 7.84, jade, aluminium);
    for (let i = 0; i < 8; i++) {
      const a = (pi / 4) * i;
      orb(7.26 * Math.cos(a), 35.47, 7.26 * Math.sin(a), 1.18, 1.36, 1.18, brass, goldMat);
      orb(7.63 * Math.cos(a), 35.47, 7.63 * Math.sin(a), 0.94, 1.04, 0.94, glass);
    }
    C(0, 40.82, 0, 1.94, 1.25, brass, goldMat);
    gilded(0, 41.3, 0, 2.89, 6.2);
    return;
  }
}
