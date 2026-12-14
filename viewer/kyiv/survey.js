// NYC Open Data, OTI 3-D Building Model. See scripts/atlas/nyc3d.py for the
// sector format. Keep indexed positions on disk, expand only for per-wall UVs.
import * as T from '../vendor/three.module.min.js';
import { blockFragment, furnitureVertex, furnitureFragment } from './panorama.js';

export const surveyVertex = `
  attribute vec4 detail;
  #ifdef DISTRICT
    attribute float breadth;
  #endif
  varying vec3 world, local;
  varying vec4 metrics;
  varying vec2 facade;
  void main(){
    world=position;
    metrics=vec4(1.,detail.z,1.,detail.w);
    local=vec3(0.,detail.y-detail.z*.5,0.);
    facade=detail.xy;
    #ifdef DISTRICT
      metrics.x=breadth;
      if(breadth<=0.)local.y=detail.z*.5;
    #endif
    gl_Position=projectionMatrix*viewMatrix*vec4(world,1.);
  }
`;

// Inscribe a service enclosure in a horizontal roof triangle. Its incircle
// keeps the detail within the surveyed roof even for setbacks and courtyards.
export function equipment(positions, start, end, seed, items, barrels, axis) {
  let best = 2.68,
    site;
  for (let t = start * 3; t < end * 3; t += 9) {
    const y = positions[t + 1];
    if (y !== positions[t + 4] || y !== positions[t + 7]) continue;
    const ax = positions[t],
      az = positions[t + 2];
    const bx = positions[t + 3],
      bz = positions[t + 5];
    const cx = positions[t + 6],
      cz = positions[t + 8];
    const area = Math.abs((bx - ax) * (cz - az) - (cx - ax) * (bz - az));
    if (area < best * best * 9) continue;
    const a = Math.hypot(bx - cx, bz - cz),
      b = Math.hypot(ax - cx, az - cz),
      c = Math.hypot(ax - bx, az - bz);
    const perimeter = a + b + c,
      r = area / perimeter;
    if (r > best) {
      best = r;
      const yaw =
        a > b && a > c
          ? Math.atan2(bz - cz, cx - bx)
          : b > c
            ? Math.atan2(az - cz, cx - ax)
            : Math.atan2(az - bz, bx - ax);
      site = [(a * ax + b * bx + c * cx) / perimeter, y, (a * az + b * bz + c * cz) / perimeter, yaw];
    }
  }
  if (!site) return;
  const [x, y, z, angle] = site;
  const yaw = axis ?? angle;
  const r = Math.min(8, best),
    h = 1.13 + 0.22 * r;
  const unit = new T.Object3D();
  function box(offset, base, width, height, depth, color) {
    unit.position.set(x + offset * Math.cos(yaw), y + base + height * 0.5, z - offset * Math.sin(yaw));
    unit.rotation.y = yaw;
    unit.scale.set(width, height, depth);
    unit.updateMatrix();
    items.push([unit.matrix.clone(), color]);
  }
  if (seed < 0.31 && y > 16 && y < 106) {
    const radius = Math.min(2.8, r * 0.69);
    // Timber rooftop tank with hoops and steel cradle.
    for (const sign of [-1, 1]) box(sign * radius * 0.61, -0.22, 0.32, 2.84, 1.63 * radius, 0x353c45);
    box(0, 2.48, 2 * radius, 0.25, 2 * radius, 0x373f49);
    function drum(base, h, rad, tint) {
      unit.position.set(x, y + base + h * 0.5, z);
      unit.scale.set(rad, h, rad);
      unit.updateMatrix();
      barrels.push([unit.matrix.clone(), tint]);
    }
    drum(2.7, 4.4, radius, 0x946342);
    for (const y of [2.74, 4.38, 6.2, 7.07]) drum(y, 0.16, radius + 0.065, 0x373a3e);
    drum(7.18, 0.47, radius + 0.19, 0x56504b);
    drum(7.62, 0.39, radius * 0.61, 0x474648);
    return;
  }
  if (seed > 0.86 && r > 4.15) {
    box(0, -0.12, 1.46 * r, 0.38, r * 1.2, 0xbaa887);
    for (const sign of [-1, 1]) {
      box(sign * 0.6 * r, 0.23, 0.22 * r, 1.26, r, 0x48633c);
      box(sign * 0.26 * r, 0.23, 0.29 * r, 0.44, 0.81 * r, 0xdfd2af);
    }
    return;
  }
  if (seed > 0.71) {
    // Glazed roof lantern with transverse ribs.
    box(0, -0.11, r * 1.5, 0.61, r, 0xb9b2a7);
    box(0, 0.48, r * 1.39, 0.31, r * 0.92, 0x497584);
    for (const i of [-1, 0, 1]) box(i * r * 0.58, 0.74, 0.21, 0.15, r * 0.93, 0xbcc6c7);
    return;
  }
  if (seed > 0.43 && seed < 0.565) {
    box(0, -0.14, 1.32 * r, 0.36, r, 0x45434a);
    for (const sign of [-1, 1]) {
      box(sign * r * 0.48, 0.19, 0.28 * r, 1.35, r * 0.81, 0x995540);
      box(sign * r * 0.48, 1.49, 0.31 * r, 0.29, r * 0.84, 0x635952);
    }
    return;
  }
  box(0, -0.16, 1.56 * r, h, r, seed > 0.45 ? 0x9e9a8e : 0x57565a);
  box(0, h - 0.18, 1.62 * r, 0.26, r * 1.09, seed > 0.74 ? 0x757d83 : 0xd4d2c8);
  if (seed > 0.595)
    for (const sign of [-1, 1]) box(sign * 0.395 * r, h + 0.06, 0.47 * r, 0.26, 0.63 * r, 0x424c53);
}

export function survey(bytes, height, uniforms, group, count) {
  const data = new DataView(bytes.buffer, bytes.byteOffset, bytes.byteLength);
  if (data.getUint32(0) !== 0x4e594331) throw Error('Неверный формат модели NYC');
  const replaced = new Uint8Array(count);
  const sectors = [];
  const serviceBox = new T.BoxGeometry();
  const barrel = new T.CylinderGeometry(1, 1, 1, 10);
  const landmarks = new Map([
    ['-2540,-1137', 0.565],
    ['-2370,-1077', 0.281],
    ['-2420,-1741', 0.299],
    ['-2192,-1569', 0.917],
  ]);

  const serviceMaterial = new T.ShaderMaterial({
    uniforms,
    vertexShader: furnitureVertex,
    fragmentShader: furnitureFragment,
  });
  const material = new T.ShaderMaterial({
    uniforms,
    vertexShader: surveyVertex,
    fragmentShader: blockFragment,
    side: T.DoubleSide,
    defines: { SURVEY: 1 },
  });
  let offset = 8;
  const int = () => {
    const value = data.getInt16(offset, true);
    offset += 2;
    return value;
  };
  const uint = () => {
    const value = data.getUint32(offset, true);
    offset += 4;
    return value;
  };
  for (let n = 1; n <= data.getUint32(4, true); n++) {
    const sx = int(),
      sz = int(),
      proxies = uint(),
      models = uint();
    for (let i = 0; i < proxies; i++) replaced[uint()] = n;
    const start = offset;
    let vertices = 0;
    for (let i = 0; i < models; i++) {
      const size = data.getUint16(offset + 6, true),
        faces = data.getUint16(offset + 8, true);
      offset += 10 + 6 * (size + faces);
      vertices += 3 * faces;
    }
    const positions = new Float32Array(vertices * 3),
      detail = new Float32Array(vertices * 4);
    offset = start;
    const units = [],
      barrels = [];
    let vertex = 0;
    for (let i = 0; i < models; i++) {
      const x = int(),
        z = int(),
        h = int() * 0.1,
        nv = int(),
        nf = int(),
        y = height(x, z);
      const begin = vertex;
      const seed =
        landmarks.get(x + ',' + z) ??
        (((Math.imul(x, 73856093) ^ Math.imul(z, 19349663)) >>> 0) % 4093) / 4093;
      const points = new Int16Array(bytes.buffer, bytes.byteOffset + offset, nv * 3);
      offset += nv * 6;
      const indices = new Uint16Array(bytes.buffer, bytes.byteOffset + offset, nf * 3);
      offset += nf * 6;
      for (let j = 0; j < indices.length; j += 3) {
        // Project along the longest horizontal edge to avoid stretching the
        // window grid on skewed walls and narrow vertical triangles.
        let dx = 0,
          dz = 0,
          len = 0;
        for (let k = 0; k < 3; k++) {
          const a = indices[j + k] * 3,
            b = indices[j + ((k + 1) % 3)] * 3;
          const u = points[b] - points[a],
            v = points[b + 2] - points[a + 2],
            l = u * u + v * v;
          if (l > len) {
            len = l;
            dx = u;
            dz = v;
          }
        }
        const scale = (dx < 0 || (dx === 0 && dz < 0) ? -1 : 1) / Math.sqrt(len || 1);
        for (let k = 0; k < 3; k++, vertex++) {
          const p = indices[j + k] * 3,
            u = points[p] * 0.1,
            v = points[p + 2] * 0.1,
            rise = points[p + 1] * 0.1;
          positions[vertex * 3] = x + u;
          positions[vertex * 3 + 1] = y + rise;
          positions[vertex * 3 + 2] = z + v;
          detail[vertex * 4] = (dx * u + dz * v) * scale;
          detail[vertex * 4 + 1] = rise;
          detail[vertex * 4 + 2] = h;
          detail[vertex * 4 + 3] = seed;
        }
      }
      if (seed > 0.18) equipment(positions, begin, vertex, seed, units, barrels);
    }
    const geo = new T.BufferGeometry();
    geo.setAttribute('position', new T.BufferAttribute(positions, 3));
    geo.setAttribute('detail', new T.BufferAttribute(detail, 4));
    const mesh = new T.Mesh(geo, material);
    for (const [primitive, parts] of [
      [serviceBox, units],
      [barrel, barrels],
    ])
      if (parts.length) {
        const equipmentMesh = new T.InstancedMesh(primitive, serviceMaterial, parts.length);
        const color = new T.Color();
        parts.forEach(([matrix, tint], index) => {
          equipmentMesh.setMatrixAt(index, matrix);
          equipmentMesh.setColorAt(index, color.setHex(tint));
        });
        mesh.add(equipmentMesh);
      }
    group.add(mesh);
    sectors[n] = { mesh, x: (sx + 0.5) * 1250, z: (sz + 0.5) * 1250 };
  }
  if (offset !== bytes.length) throw Error('Повреждена модель NYC');
  return { replaced, sectors };
}
