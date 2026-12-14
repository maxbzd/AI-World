import * as T from '../vendor/three.module.min.js';
import { random } from './ground.js';

// Periodic directional wave slopes. Build once, then sample filtered octaves
// in world space. Mips remove the short waves when the camera moves away.
function waveField() {
  const n = 256,
    length = n * n,
    slopes = new Float32Array(length * 2),
    rand = random(623497);
  const cos = Float32Array.from({ length: n }, (_, i) => Math.cos((i * 2 * Math.PI) / n));
  for (let j = 0; j < 48; j++) {
    const scale = 4 + rand() * 42;
    const theta = rand() * 1.8 - 0.48;
    const kx = Math.round(Math.sin(theta) * scale),
      kz = Math.round(Math.cos(theta) * scale);
    const phase = Math.floor(rand() * n);
    for (let z = 0; z < n; z++)
      for (let x = 0; x < n; x++) {
        const wave = cos[(x * kx + z * kz + phase) & 255] / scale;
        const base = (z * n + x) * 2;
        slopes[base] += wave * kx;
        slopes[base + 1] += wave * kz;
      }
  }
  const bytes = Uint8ClampedArray.from(slopes, (v) => 128 + v * 10);
  const t = new T.DataTexture(new Uint8Array(bytes.buffer), n, n, T.RGFormat);
  t.magFilter = T.LinearFilter;
  t.minFilter = T.LinearMipmapLinearFilter;
  t.generateMipmaps = true;
  t.wrapS = t.wrapT = T.RepeatWrapping;
  t.needsUpdate = true;
  return t;
}
export const ripples = waveField();
