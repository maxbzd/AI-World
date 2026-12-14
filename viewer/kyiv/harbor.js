import { crownGeometry } from './canopy.js';
import { furnitureVertex, furnitureFragment } from './panorama.js';
import * as T from '../vendor/three.module.min.js';
import { random } from './ground.js';
import { city } from './cities.js';

// Small-scale pier furniture, tree groups and vessels use shared primitives.
// Positions in the four pier parks are local to the long axis of each OSM deck.
export function harbor(height, uniforms, source) {
  const group = new T.Group(),
    rand = random(5392);
  const box = new T.BoxGeometry(),
    tree = crownGeometry(),
    parasol = new T.IcosahedronGeometry(1, 0);
  const parts = new Map(),
    unit = new T.Object3D();
  const frame = new T.Matrix4();
  function origin(x, z, angle = 0, y = 0) {
    frame.makeRotationY(angle);
    frame.setPosition(x, y, z);
  }
  function add(geo, x, y, z, w, h, d, color, a = 0, tilt = 0) {
    unit.position.set(x, y, z);
    unit.scale.set(w, h, d);
    unit.rotation.set(0, a, tilt, 'YXZ');
    unit.updateMatrix();
    if (!parts.has(geo)) parts.set(geo, []);
    parts.get(geo).push([unit.matrix.clone().premultiply(frame), color]);
  }
  const B = (...args) => add(box, ...args);
  // Six crown silhouettes, four leaf palettes and independent sizes.
  const forms = [
    [1, 0.81, 0.92],
    [0.68, 1.53, 0.71],
    [0.93, 1.03, 1],
    [1.14, 0.68, 1.02],
    [0.55, 1.64, 0.54],
    [0.91, 1.18, 0.78],
  ];
  const leaves = [0x416331, 0x57813c, 0x337054, 0x7c983c];
  function grove(x, y, z, size, single = false) {
    const r = size * (0.77 + rand() * 0.46),
      [w, h, d] = forms[Math.floor(rand() * 6)];
    const paint = leaves[Math.floor(rand() * 4)];
    if (single) B(x, y + 1.5, z, 0.43, 3, 0.43, 0x54473b);
    const base = y + (single ? 1.64 : 0);
    add(tree, x, base + r * h * 0.93, z, r * w, r * h, r * d, paint, rand() * 3);
    if (!single)
      add(
        tree,
        x + r * w * 0.42,
        base + r * h * 1.49,
        z - r * 0.14,
        r * w * 0.81,
        r * h * 0.77,
        r * d * 0.78,
        rand() > 0.45 ? 0x78a54b : paint,
      );
  }
  function viaduct(r, width) {
    for (const { start, end } of r.segments) {
      const [x, y, z, yaw, tilt] = r.at((start + end) / 2);
      origin(x, z, yaw, y);
      const len = (end - start) / Math.cos(tilt);
      B(0, -0.61, 0, len + 0.48, 1.13, width, 0x525962, 0, tilt);
      for (const side of [-1, 1]) {
        B(0, 0.41, side * (width * 0.5 - 0.18), len + 0.42, 1, 0.36, 0xbebeba, 0, tilt);
        B(
          0,
          0.025,
          side * (width * 0.5 - 0.7),
          len + 0.16,
          0.106,
          0.17,
          side > 0 ? 0xf3efe0 : 0xffb63e,
          0,
          tilt,
        );
      }
      for (let u = 3; u < end - start; u += 10)
        B(
          u - (end - start) / 2,
          (u - (end - start) / 2) * Math.tan(tilt) + 0.04,
          0,
          3.6,
          0.09,
          0.2,
          0xece9df,
          0,
          tilt,
        );
    }
    for (let t = 16; t < r.length; t += 29) {
      const [x, y, z, yaw] = r.at(t),
        h = y - source.surfaceY(x, z);
      if (h < 2) continue;
      origin(x, z, yaw, y);
      B(0, -h / 2, 0, 2.5, h + 1, h < 4 ? width - 0.42 : 2.6, 0x79797a);
      B(0, -1.38, 0, 3.15, 1, width * 0.91, 0xb0aaa2);
    }
  }
  function courtyard([kind, x, z, r, yaw]) {
    const ground = source.surfaceY(x, z),
      d = r * 0.59,
      w = r * 0.76;
    // Avoid a flat platform on a steep bank.
    for (const dx of [-w, w])
      for (const dz of [-d, d]) {
        const y = source.surfaceY(
          x + Math.cos(yaw) * dx + Math.sin(yaw) * dz,
          z - Math.sin(yaw) * dx + Math.cos(yaw) * dz,
        );
        if (Math.abs(y - ground) > 0.83) return;
      }
    origin(x, z, yaw, ground + 0.45);
    const sport = kind === 'sport',
      car = kind === 'residential' && r > 12;
    B(
      0,
      -0.61,
      0,
      w * 2,
      1.23,
      d * 2,
      sport ? 0x467c86 : car ? 0x484f56 : kind === 'park' ? 0x789351 : 0xc1b39b,
    );
    if (sport) {
      for (const sign of [-1, 1]) {
        B(sign * (w - 0.74), 0.06, 0, 0.21, 0.1, d * 2 - 1, 0xfaf8eb);
        B(0, 0.06, sign * (d - 0.5), 2 * w - 1.4, 0.1, 0.21, 0xfaf8eb);
        B(0, 0.65, sign * (d - 0.44), 0.17, 1.3, 0.17, 0x433931);
      }
      B(0, 0.71, 0, 0.12, 0.99, d * 2 - 1, 0xb3bdba);
      B(0, 1.24, 0, 0.17, 0.09, d * 2 - 1, 0xffffff);
    } else if (car) {
      for (let u = -w + 0.5; u < w - 2.9; u += 3) {
        B(u, 0.07, -d + 2.8, 0.14, 0.09, 5.2, 0xece8e2);
        if (rand() > 0.35) {
          B(u + 1.5, 0.65, -d + 2.86, 2, 1.2, 4.7, rand() > 0.5 ? 0xe8e7e0 : 0x273549);
          B(u + 1.5, 1.32, -d + 3, 1.84, 0.51, 2.78, 0x516374);
        }
      }
    } else {
      for (const sign of [-1, 1]) {
        B(sign * (w - 1), 0.52, 0, 1.36, 1.02, d * 1.72, 0x4a772b);
        B(0, 0.35, sign * (d - 1), 3.3, 0.7, 0.79, 0x8f563a);
        B(0, 0.83, sign * (d - 0.68), 3.3, 0.63, 0.14, 0x683e2c);
        for (let i = -1; i <= 1; i++)
          add(
            parasol,
            sign * (w - 1),
            1.18,
            i * d * 0.44,
            0.78,
            0.47,
            0.94,
            sign === 1 ? 0xfa9674 : 0xf7bb48,
          );
        grove(sign * (w * 0.57), 0, sign * d * 0.42, 2.35);
      }
    }
  }
  function park(u, v, kind) {
    origin(u, v, -0.432, 3.86);
    const long = kind === 2 ? 74 : 88;
    for (let side of [-1, 1]) {
      for (let t = -long; t <= long; t += 10) {
        B(t, 1, side * 47, 1.3, 2.25, 1.3, 0x3d4854);
        if (t % 3 === 0) B(t, 1, side * 40, 4, 1.55, 1.34, 0x785437);
      }
      B(0, 0.16, side * 46.8, long * 2, 0.35, 1.1, 0xe6c9a7);
      B(-long, 0.25, 0, 1, 0.42, 93, 0xead9bf);
    }
    if (kind === 3 || kind === 6) {
      B(0, 0.24, 0, 162, 0.42, 82, 0x659147);
      for (const s of [-1, 1]) {
        for (let i = -75; i < 79; i += 9) grove(i, 0.4, s * (31 + rand() * 6), 4.7);
        B(s * 71, 0.48, 0, 3, 0.18, 64, 0xcfbc95);
        B(0, 0.49, 29 * s, 144, 0.18, 3, 0xdac79e);
      }
      if (kind === 6)
        for (let i = 0; i < 3; i++) {
          B(25 * i - 22, 0.53, 2, 21, 0.3, 41, 0xe0bc85);
          B(25 * i - 22, 1.4, 2, 18, 2.1, 0.6, 0xf4ecd4);
        }
    } else if (kind === 5) {
      for (let i = -1; i <= 1; i++) {
        const a = i * 54;
        B(a, 0.25, 0, 52, 0.42, 79, 0x468554);
        for (let j = -3; j <= 3; j++) B(a, 0.48, j * 11, 50, 0.14, 5, 0x569563);
        for (const s of [-1, 1]) {
          B(a + 23 * s, 0.63, 0, 0.67, 0.18, 72, 0xfaf1de);
          B(a, 0.63, 36 * s, 46, 0.18, 0.67, 0xfaf1de);
          B(a, 1.52, 36 * s, 10, 2.36, 2.12, 0xedebde);
        }
        B(a, 0.62, 0, 46, 0.18, 0.62, 0xedf0eb);
      }
    } else {
      for (let i = -2; i <= 2; i++) {
        B(i * 23, 0.25, 12, 22, 0.45, 42, i % 2 === 0 ? 0x4a9295 : 0xaa674c);
        B(i * 23, 0.55, 12, 20, 0.08, 0.7, 0xffffff);
      }
      for (let i = -54; i <= 57; i += 11) for (let j of [-38, -14]) B(i, 5, j, 1.4, 10, 1.4, 0x928777);
      B(0, 10, -26, 119, 1.32, 31, 0xb4c5c8);
      for (let i = -57; i < 58; i += 9) B(i, 10.7, -26, 0.89, 0.56, 31, 0xefead9);
    }
  }
  if (city === 'newyork') {
    for (const [r, width] of source.decks3d) viaduct(r, width);
    for (const lot of source.spaces) courtyard(lot);
    for (let i = 0; i < source.trees.length; i += 2) {
      const x = source.trees[i],
        z = source.trees[i + 1];
      origin(x, z, 0, height(x, z));
      grove(0, 0.4, 0, 4.5 + rand() * 3.3);
    }
    // Footways are baked into the paving surface, avoiding floating slabs.
    for (let i = 0; i < source.streetTrees.length; i += 3) {
      const x = source.streetTrees[i],
        z = source.streetTrees[i + 1],
        r = source.streetTrees[i + 2] * 0.1;
      origin(x, z, 0, height(x, z));
      grove(0, 0, 0, r, true);
    }
    park(-1632, -311, 2);
    park(-1695, -133, 3);
    park(-1861, 212, 5);
    park(-1941, 393, 6);
  }
  function line(a, b, urban, dock) {
    const dx = b.x - a.x,
      dz = b.z - a.z,
      len = Math.hypot(dx, dz);
    if (len < 8 || len > 1000) return;
    const n = Math.max(1, Math.round(len / (dock ? 17 : 12)));
    const yaw = -Math.atan2(dz, dx);
    for (let j = 0; j < n; j++) {
      const t = (j + 0.5) / n,
        x = a.x + t * dx,
        z = a.z + t * dz;
      if (dock) {
        origin(x, z, yaw);
        B(0, 2.17, 0, 1.76, 5.4, 1.76, 0x3a4652);
        B(0, 4.98, 0, 1.87, 0.36, 1.87, 0xe3d0aa);
      } else if (urban && len > 24 && rand() > 0.34) {
        const u = x + (dz * 10) / len,
          v = z - (dx * 10) / len;
        origin(u, v, 0, height(u, v));
        grove(0, 0.4, 0, 4.8);
      }
    }
  }
  function done() {
    for (const [geo, instances] of parts) {
      const mat = new T.ShaderMaterial({
        uniforms,
        side: geo === tree ? T.DoubleSide : T.FrontSide,
        defines: geo === tree ? { CANOPY: 1 } : {},
        vertexShader: furnitureVertex,
        fragmentShader: furnitureFragment,
      });
      const sectors = new Map();
      for (const item of instances) {
        const e = item[0].elements;
        const id = Math.floor((e[12] + 1300) / 3200) * 100 + Math.floor((e[14] + 1600) / 3200);
        if (!sectors.has(id)) sectors.set(id, []);
        sectors.get(id).push(item);
      }
      for (const instances of sectors.values()) {
        // Order canopies by radius so the smallest trees drop out first.
        const radius = (item) => Math.hypot(item[0].elements[0], item[0].elements[2]);
        if (geo === tree) instances.sort((a, b) => radius(b) - radius(a));
        const batch = new T.InstancedMesh(geo, mat, instances.length);
        instances.forEach(([matrix, color], i) => {
          batch.setMatrixAt(i, matrix);
          batch.setColorAt(i, new T.Color(color));
        });
        batch.computeBoundingSphere();
        if (geo === tree)
          batch.userData.crowns = [0, 2.7, 3.7, 5.3].map(
            (size) => instances.filter((entry) => radius(entry) >= size).length,
          );
        group.add(batch);
      }
    }
    return group;
  }
  return { line, done };
}
