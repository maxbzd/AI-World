// Five intersecting slices keep the crown three-dimensional all the way
// from a shallow river view to a vertical map. Sixteen triangles per cluster.
import * as T from '../vendor/three.module.min.js';
import { random } from './ground.js';

export function crownGeometry() {
  const geo = new T.BufferGeometry(),
    pos = [],
    uv = [],
    indices = [];
  function slice(origin, u, v, variant) {
    const start = pos.length / 3;
    for (const [i, j] of [
      [-1, -1],
      [1, -1],
      [1, 1],
      [-1, 1],
    ]) {
      for (let k = 0; k < 3; k++) pos.push(origin[k] + i * u[k] + j * v[k]);
      // Offset distinguishes the cutouts in the shared depth pass.
      uv.push(2 + ((variant % 2) + (i + 1) * 0.5) * 0.5, (Math.floor(variant / 2) + (j + 1) * 0.5) * 0.5);
    }
    if (variant < 3 && origin[1] === 0) {
      pos.push(origin[0] * 3.27, 0.16, origin[2] * 3.27);
      uv.push(2 + ((variant % 2) + 0.5) * 0.5, (Math.floor(variant / 2) + 0.5) * 0.5);
      for (let k = 0; k < 4; k++) indices.push(start + k, start + ((k + 1) % 4), start + 4);
    } else indices.push(start, start + 1, start + 2, start, start + 2, start + 3);
  }
  for (let i = 0; i < 3; i++) {
    const a = (i * 2 * Math.PI) / 3,
      c = Math.cos(a),
      s = Math.sin(a);
    slice([s * 0.22, 0, -c * 0.22], [c, 0, s], [s * 0.21, 1, -c * 0.21], i);
  }
  slice([0, 0.39, 0], [0.9, 0.18, 0], [0, 0.03, -0.9], 3);
  slice([0, -0.15, 0], [0.84, -0.28, 0.56], [0.56, 0.12, -0.84], 1);
  geo.setAttribute('position', new T.Float32BufferAttribute(pos, 3));
  geo.setAttribute('uv', new T.Float32BufferAttribute(uv, 2));
  geo.setIndex(indices);
  return geo;
}

// Generate once per viewer. Red stores light within the leaf clusters,
// green the branch skeleton, blue the clump age, alpha the silhouette.
let atlas;
export function crownTexture() {
  if (atlas) return atlas;
  const canvas = document.createElement('canvas');
  canvas.width = canvas.height = 512;
  const g = canvas.getContext('2d', { willReadFrequently: true }),
    rand = random(381747);
  g.lineCap = 'round';
  for (let variant = 0; variant < 4; variant++) {
    g.save();
    g.translate(128 + 256 * (variant % 2), 128 + 256 * Math.floor(variant / 2));
    const tufts = [];
    function branch(x, y, angle, length, level) {
      const u = x + Math.sin(angle) * length,
        v = y - Math.cos(angle) * length;
      g.lineWidth = 1 + Math.pow(level, 1.65) * 0.52;
      g.strokeStyle = 'rgb(72,255,45)';
      g.beginPath();
      g.moveTo(x, y);
      g.lineTo(u, v);
      g.stroke();
      if (level < 2) tufts.push([u, v, rand(), rand()]);
      if (!level) return;
      for (const sign of [-1, 1])
        branch(u, v, angle + sign * (0.26 + 0.52 * rand()), length * (0.59 + 0.21 * rand()), level - 1);
    }
    for (let i = 0; i < 9; i++) branch(0, 58, (i - 4) * 0.32, 36 + rand() * 20, 4);
    for (let i = 0; i < 32; i++) {
      const a = rand() * Math.PI * 2,
        r = rand() * 71;
      tufts.push([r * Math.cos(a), r * Math.sin(a), rand(), rand()]);
    }
    // Branches stay visible through the leaf layer in winter.
    const limbs = g.getImageData(256 * (variant % 2), 256 * Math.floor(variant / 2), 256, 256);
    tufts.sort((a, b) => b[1] - a[1]);
    for (const [x, y, depth, age] of tufts) {
      const r = 7 + depth * 12;
      const illum = 112 + depth * 94 - y * 0.27;
      for (let k = 0; k < 34; k++) {
        const a = rand() * 6.283,
          d = Math.sqrt(rand()) * r;
        const u = x + Math.cos(a) * d,
          v = y + Math.sin(a) * d;
        if (u * u + v * v > 119 * 119) continue;
        const l = illum + rand() * 54 - 31 + (y - v) * 2;
        g.fillStyle = 'rgb(' + Math.round(l) + ',0,' + Math.round(age * 255) + ')';
        g.beginPath();
        g.arc(u, v, 2 + rand() * 3.6, 0, 6.284);
        g.fill();
      }
    }
    const out = g.getImageData(256 * (variant % 2), 256 * Math.floor(variant / 2), 256, 256);
    for (let k = 0; k < out.data.length; k += 4) out.data[k + 1] = limbs.data[k + 3];
    g.putImageData(out, 256 * (variant % 2), 256 * Math.floor(variant / 2));
    g.restore();
  }
  atlas = new T.CanvasTexture(canvas);
  return atlas;
}
