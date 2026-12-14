import * as T from '../vendor/three.module.min.js';
import { atelier, parquet } from './atelier.js';
import { unitType } from './floorplan.js';

const key = (p) => Math.round(p.x * 10000) + '_' + Math.round(p.y * 10000);
const tint = { flat: 0xd5a66d, shop: 0xc57449, cafe: 0x659485, office: 0x718b9e };
const cream = 0xffefd1,
  oak = 0x995637,
  teal = 0x225654,
  dark = 0x193747;
function contains(poly, x, z) {
  let hit = false;
  for (let i = 0, j = poly.length - 1; i < poly.length; j = i++) {
    const a = poly[i],
      b = poly[j];
    if (a.y > z !== b.y > z && x < ((b.x - a.x) * (z - a.y)) / (b.y - a.y) + a.x) hit = !hit;
  }
  return hit;
}
// A scale model of the whole level. Cancel internal triangle edges using
// metre-grid endpoint pairs. A second match between units denotes a partition.
export function storeyModel(plan, building, floor, selected) {
  const scene = new T.Scene(),
    kit = atelier(scene, building.id + floor);
  const { B, C, E, print, shadow, flush, random } = kit;
  const [left, top, w, d] = plan.viewBox.split(' ').map(Number);
  const cx = left + w / 2,
    cz = top + d / 2,
    r = Math.hypot(w, d),
    edges = new Map();
  const deck = [],
    uv = [],
    colors = [],
    faces = [];
  for (const [index, unit] of [...plan.units, plan.hall].entries()) {
    const hall = unit === plan.hall;
    const boundary = new Map();
    const kind = unitType(building, floor, index).kind;
    const color = new T.Color(hall ? 0xa6c2cc : index === selected ? 0xffedba : tint[kind]);
    for (const poly of unit.parts) {
      for (let i = 2; i < poly.length; i++) {
        for (const p of [poly[0], poly[i - 1], poly[i]]) {
          deck.push(p.x - cx, 0, p.y - cz);
          uv.push(p.x / 12, p.y / 8);
          colors.push(color.r, color.g, color.b);
        }
        faces.push(hall ? null : index);
      }
      for (let i = 0; i < poly.length; i++) {
        const a = poly[i],
          b = poly[(i + 1) % poly.length];
        if (a.distanceTo(b) < 0.0001) continue;
        const id = [key(a), key(b)].sort().join('/');
        if (boundary.has(id)) boundary.delete(id);
        else boundary.set(id, { a, b, index });
      }
    }
    for (const [id, line] of boundary) {
      if (edges.has(id)) {
        const edge = edges.get(id);
        edge.shared = true;
        if (hall) edge.aisle = true;
      } else edges.set(id, line);
    }
    if (hall || plan.units.length > 100) continue;
    const x = unit.center.x - cx,
      z = unit.center.y - cz;
    const valid = (a, b) => unit.parts.some((poly) => contains(poly, x + cx + a, z + cz + b));
    const inside = (i, j, b, h) =>
      [-1, 1].every((k) => [-1, 1].every((m) => valid(i + (k * b) / 2, j + (m * h) / 2)));
    if (!inside(0, 0, 4.75, 4.1)) continue;
    const hue = [0x36576b, teal, 0x934230, 0x50765a][Math.floor(random() * 4)];
    shadow(x, z, 6.4, 4.5, 0.02);
    B(x, 0.025, z, 4.64, 0.035, 3.95, kind === 'office' ? 0x63636b : 0x9e543f);
    B(x, 0.049, z, 4.34, 0.016, 3.66, kind === 'office' ? 0x7c817d : 0xbe885c);
    if (kind === 'flat') {
      B(x - 1.1, 0.31, z, 1.98, 0.51, 3.2, oak);
      B(x - 1.1, 0.63, z, 1.92, 0.28, 3.13, cream);
      B(x - 1.1, 0.81, z + 0.51, 2.01, 0.18, 2.16, hue);
      for (const k of [-1, 1]) E(x - 1.1 + k * 0.5, 0.91, z - 1.19, 0.88, 0.32, 0.7, cream);
      B(x + 1.71, 0.41, z, 1.08, 0.74, 3.32, hue);
      B(x + 2.06, 0.9, z, 0.36, 0.73, 3.38, hue);
      C(x + 0.74, 0.38, z, 0.38, 0.71, oak);
      C(x + 0.74, 0.76, z, 0.48, 0.1, cream);
    } else if (kind === 'office') {
      B(x, 0.73, z, 3.9, 0.19, 1.23, oak);
      for (const k of [-1, 1]) {
        B(x + k * 1.52, 0.38, z, 0.14, 0.76, 1.19, dark);
        for (const f of [-1, 1]) {
          B(x + k, 0.4, z + f * 1.23, 0.73, 0.75, 0.75, hue);
          B(x + k, 0.99, z + f * 1.53, 0.73, 0.53, 0.12, dark);
          B(x + k, 1.18, z + f * 0.13, 0.92, 0.58, 0.052, dark);
          B(x + k, 0.88, z + f * 0.43, 0.5, 0.041, 0.19, cream);
        }
      }
    } else if (kind === 'shop') {
      for (const k of [-1, 1]) {
        B(x + k * 1.28, 0.47, z, 1.43, 0.86, 3.44, oak);
        for (let i = 0; i < 5; i++)
          for (const f of [-1, 1])
            B(
              x + k * 1.28 + f * 0.294,
              1,
              z + (i - 2) * 0.62,
              0.49,
              0.21,
              0.52,
              [hue, cream, teal, 0xe68b42][(i + f + 1) % 4],
            );
      }
    } else {
      B(x, 0.63, z - 1.42, 4.2, 1.16, 0.91, hue);
      B(x, 1.23, z - 1.42, 4.32, 0.14, 1, cream);
      for (const k of [-1, 1]) {
        C(x + k * 1.13, 0.45, z + 0.69, 0.16, 0.81, oak);
        C(x + k * 1.13, 0.875, z + 0.69, 0.64, 0.102, cream);
        for (const f of [-1, 1]) B(x + k * 1.13 + f * 0.822, 0.42, z + 0.69, 0.48, 0.71, 0.58, hue);
      }
    }
    if (inside(2.52, -1.72, 1.05, 1.05)) {
      C(x + 2.52, 0.34, z - 1.72, 0.34, 0.68, oak);
      for (let i = 0; i < 8; i++)
        E(
          x + 2.52 + 0.21 * Math.sin(i),
          1,
          z - 1.72 + 0.21 * Math.cos(i),
          0.34,
          1.17,
          0.34,
          i % 2 ? 0x69923b : 0x365e38,
          undefined,
          i,
          0.41,
        );
    }
  }
  const doors = new Map();
  for (const e of edges.values()) {
    const length = e.a.distanceTo(e.b);
    if (e.aisle && length > 1.5 && length > (doors.get(e.index)?.length || 0))
      doors.set(e.index, { length, e });
  }
  for (const edge of edges.values()) {
    const { a, b, shared } = edge;
    const len = a.distanceTo(b),
      x = (a.x + b.x) * 0.5 - cx,
      z = (a.y + b.y) * 0.5 - cz;
    const yaw = Math.atan2(a.y - b.y, b.x - a.x),
      h = shared ? 1.07 : 1.69;
    const wall = (y, height, width, thickness, color) =>
      B(x, y, z, width, height, thickness, color, undefined, yaw);
    wall(-0.33, 0.68, len + 0.04, 0.25, dark);
    wall(-0.061, 0.075, len + 0.04, 0.263, 0xe3aa62);
    if (doors.get(edge.index)?.e === edge) {
      for (const side of [-1, 1]) {
        const offset = (side * (len + 1.12)) / 4;
        for (const [height, y, depth, paint] of [
          [h, h / 2, 0.21, 0xb39c80],
          [0.085, h, 0.25, cream],
        ]) {
          B(
            x + offset * Math.cos(yaw),
            y,
            z - offset * Math.sin(yaw),
            (len - 1.12) / 2 + 0.03,
            height,
            depth,
            paint,
            undefined,
            yaw,
          );
        }
      }
      wall(0.04, 0.08, 1.12, 0.26, oak);
      continue;
    }
    wall(0.35, 0.7, len + 0.04, 0.21, shared ? 0xa28c71 : teal);
    wall((h + 0.7) / 2, h - 0.7, len + 0.04, 0.18, shared ? 0xe8d4bd : 0x427784);
    wall(h, 0.092, len + 0.06, 0.237, cream);
    if (!shared) {
      const n = Math.max(1, Math.ceil(len / 2.1));
      for (let i = 0; i < n; i++)
        B(
          a.x + ((b.x - a.x) * i) / n - cx,
          1.21,
          a.y + ((b.y - a.y) * i) / n - cz,
          0.15,
          0.94,
          0.23,
          oak,
          undefined,
          yaw,
        );
    }
  }
  flush();
  const geometry = new T.BufferGeometry();
  for (const [attr, array, size] of [
    ['position', deck, 3],
    ['uv', uv, 2],
    ['color', colors, 3],
  ])
    geometry.setAttribute(attr, new T.Float32BufferAttribute(array, size));
  geometry.computeVertexNormals();
  const wood = parquet(kit, false);
  wood.map.wrapS = wood.map.wrapT = T.RepeatWrapping;
  wood.side = T.DoubleSide;
  wood.vertexColors = true;
  wood.color.setRGB(1.72, 1.98, 2.05);
  const surface = new T.Mesh(geometry, wood);
  surface.receiveShadow = true;
  scene.add(surface);
  const sun = new T.DirectionalLight(0xffeed2, 2.2);
  sun.position.set(0.45 * r, r, 0.48 * r);
  sun.castShadow = true;
  sun.shadow.mapSize.set(1536, 1536);
  Object.assign(sun.shadow.camera, {
    left: -r * 0.57,
    right: r * 0.57,
    top: r * 0.57,
    bottom: -r * 0.57,
    near: 0.01,
    far: r * 2,
  });
  sun.shadow.camera.updateProjectionMatrix();
  sun.shadow.normalBias = 0.024;
  sun.shadow.bias = -0.00015;
  scene.add(sun, new T.HemisphereLight(0xfff4de, 0xf8d1ac, 1.57));
  scene.background = print(
    256,
    256,
    (c) => {
      const g = c.createRadialGradient(128, 128, 1, 128, 128, 177);
      g.addColorStop(0, '#405e63');
      g.addColorStop(1, '#0d1d2a');
      c.fillStyle = g;
      c.fillRect(0, 0, 256, 256);
    },
    true,
  ).map;
  return {
    scene,
    count: 0,
    extent: r,
    tick() {},
    dispose() {
      geometry.dispose();
      sun.shadow.dispose();
      kit.dispose();
    },
    pick(point, camera) {
      const ray = new T.Raycaster();
      ray.setFromCamera(point, camera);
      const hit = ray.intersectObject(surface)[0];
      return hit ? faces[hit.faceIndex] : null;
    },
  };
}
