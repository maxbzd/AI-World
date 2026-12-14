import { harbor } from './harbor.js';
import * as T from '../vendor/three.module.min.js';
import { city } from './cities.js';
import { terrainVertex, terrainFragment, shoreVertex, shoreFragment } from './panorama.js';

// The surface and the walls come from the same polygon union. Only the water
// triangles are clipped to the elevation grid. Banks follow uninterrupted rings.
export function waterfront(source, height, uniforms) {
  const ny = city === 'newyork';
  // Rasterize the surveyed seawalls once, sharing the exact coordinates
  // of the pier and bank meshes. No additional city textures on disk.
  uniforms.tide = { value: null };
  function coastMask(x, y, z) {
    const mask = document.createElement('canvas');
    mask.width = mask.height = 2048;
    const ctx = mask.getContext('2d', { alpha: false });

    ctx.scale(2048 / z, 2048 / z);
    ctx.translate(z * 0.5 - x, z * 0.5 - y);
    ctx.lineJoin = 'round';
    ctx.beginPath();
    for (const ring of [...source.banks, ...source.piers]) {
      ctx.moveTo(ring[0] / 10, ring[1] / 10);
      for (let i = 2; i < ring.length; i += 2) ctx.lineTo(ring[i] / 10, ring[i + 1] / 10);
      ctx.closePath();
    }
    for (const [width, color] of [
      [72, '#222'],
      [38, '#444'],
      [18, '#777'],
      [9, '#aaa'],
      [4, '#fff'],
    ]) {
      ctx.lineWidth = width;
      ctx.strokeStyle = color;
      ctx.stroke();
    }
    const tide = new T.CanvasTexture(mask);
    tide.flipY = false;
    return tide;
  }
  if (ny) uniforms.tide.value = coastMask(...uniforms.pavingBounds.value.toArray());
  const detail = harbor(height, uniforms, source);
  const level = (x, z) => (ny ? 0 : height(x, z));
  const buffer = new Float32Array(source.surface.length * 1.5);
  for (let k = 0, i = 0; k < source.surface.length; k += 2) {
    const x = source.surface[k] / 10,
      z = source.surface[k + 1] / 10;
    buffer[i++] = x;
    buffer[i++] = level(x, z);
    buffer[i++] = z;
  }
  const geo = new T.BufferGeometry();
  geo.setAttribute('position', new T.BufferAttribute(buffer, 3));
  // Replace underlying relief only where a water triangle covers the sample.
  // Later structures depth-test normally against the new water level.
  const surface = new T.Mesh(
    geo,
    new T.ShaderMaterial({
      uniforms,
      defines: { WATER_SURFACE: 1 },
      vertexShader: terrainVertex,
      fragmentShader: terrainFragment,
      depthFunc: T.AlwaysDepth,
      side: T.DoubleSide,
    }),
  );
  surface.renderOrder = -1;
  const edge = new T.Group(),
    vertices = [],
    features = [],
    indices = [];
  function point(x, y, z, band, u, v) {
    vertices.push(x, y, z);
    features.push(band, u, v);
  }
  function strip(start, steps) {
    for (let i = 0; i < steps; i++) {
      const a = start + 2 * i;
      indices.push(a, a + 1, a + 2, a + 2, a + 1, a + 3);
    }
  }
  function trace(ring, dock) {
    const count = ring.length / 2;
    const squared = (x, z) => x * x + z * z;

    // Restrict seawalls to the built waterfront. Most small inland ponds
    // and wooded riverbanks have an unpaved verge.

    const points = [];
    let arc = 0;
    for (let i = 0; i <= count; i++) {
      const prev = (i + count - 1) % count,
        k = i % count,
        next = (i + 1) % count;
      const x = ring[k * 2] / 10,
        z = ring[k * 2 + 1] / 10;
      const dx = x - ring[prev * 2] / 10,
        dz = z - ring[prev * 2 + 1] / 10;
      const ax = ring[next * 2] / 10 - x,
        az = ring[next * 2 + 1] / 10 - z;
      const d = Math.max(0.01, Math.hypot(dx, dz)),
        a = Math.max(0.01, Math.hypot(ax, az));
      if (i) arc += d;
      const nx = dz / d + az / a,
        nz = -dx / d - ax / a;
      const scale = 1 / Math.max(0.81, (nx * az) / a - (nz * ax) / a);
      const u = nx * scale,
        v = nz * scale;
      const urban =
        ny &&
        (squared((x + 1100) / 4300, (z + 4350) / 8600) < 1.48 ||
          (x > -5900 && x < 3400 && z > -12000 && z < 1400));
      const y = level(x, z);
      const top = dock ? 3.8 : urban ? Math.max(3.1, Math.min(height(x, z) + 0.7, 6.8)) : y + 0.78;
      points.push({ x, z, y, top, u, v, arc, urban });
    }
    if (arc < 120 && !dock) return;
    if (ny)
      for (let i = 0; i < count; i++) {
        const a = points[i];
        if (a.x > -5400 && a.x < 2700 && a.z > -10500 && a.z < 1350)
          detail.line(a, points[i + 1], a.urban, dock);
      }
    let start = vertices.length / 3;
    for (const p of points) {
      point(p.x, p.y - 1.5, p.z, 0, p.arc, 0);
      point(p.x, p.top, p.z, 0, p.arc, 1);
    }
    strip(start, count);
    if (!dock) {
      start = vertices.length / 3;
      for (const p of points) {
        const w = p.urban ? 7.6 : 3.2;
        const x = p.x + w * p.u,
          z = p.z + w * p.v;
        point(p.x, p.top, p.z, 1, p.arc, 0);
        point(x, Math.max(height(x, z) + 0.23, p.top - 0.38), z, 1, p.arc, 1);
      }
      strip(start, count);
    }
  }
  for (const ring of source.banks) trace(ring, false);
  for (const ring of source.piers) trace(ring, true);
  for (let i = 0; i < source.decks.length; i += 2) {
    const x = source.decks[i] / 10,
      z = source.decks[i + 1] / 10;
    indices.push(vertices.length / 3);
    point(x, 3.8, z, 2, x, z);
  }
  const ribbon = new T.BufferGeometry();
  ribbon.setAttribute('position', new T.Float32BufferAttribute(vertices, 3));
  ribbon.setAttribute('feature', new T.Float32BufferAttribute(features, 3));
  ribbon.setIndex(indices);
  edge.add(
    new T.Mesh(
      ribbon,
      new T.ShaderMaterial({
        uniforms,
        vertexShader: shoreVertex,
        fragmentShader: shoreFragment,
        side: T.DoubleSide,
      }),
    ),
  );
  const props = detail.done();
  edge.add(props);
  return { surface, edge, props, coastMask };
}
