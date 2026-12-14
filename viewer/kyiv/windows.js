import * as T from '../vendor/three.module.min.js';

// One repeating sheet of offices. A suite shares its lighting and a floor
// shares opening hours. Filter the occupancy, not a random per-pixel threshold.
// R = light through panes, G = glazing, B = bay structure, A = blind shade.
function offices() {
  const side = 512,
    data = new Uint8Array(side * side * 4);
  let seed = 41023;
  const rand = () => ((seed = (Math.imul(seed, 1664525) + 1013904223) | 0) >>> 0) / 4294967296;
  for (let floor = 0; floor < 64; floor++) {
    const occupancy = 0.11 + 0.54 * rand();
    let busy = 0;
    for (let bay = 0; bay < 64; bay++) {
      if (bay % 4 === 0) busy = rand() < occupancy ? 0.92 : 0.065;
      const light = rand() < busy ? 0.58 + 0.42 * rand() : 0.004;
      const shade = 0.37 + 0.55 * rand();
      for (let j = 0; j < 8; j++)
        for (let i = 0; i < 8; i++) {
          const p = 4 * ((8 * floor + j) * side + bay * 8 + i);
          const pane = j === 0 || j === 7 || i === 0 ? 0 : i === 4 ? 0.73 : 1;
          data[p] = 255 * light * pane * (j > 4 ? 1 : 0.82);
          data[p + 1] = 255 * pane;
          data[p + 2] = 255 * (bay % 3 === 0 && i < 2 ? 0 : j === 0 ? 0.33 : 1);
          data[p + 3] = 255 * shade;
        }
    }
  }
  const t = new T.DataTexture(data, side, side);
  t.wrapS = t.wrapT = T.RepeatWrapping;
  t.magFilter = T.LinearFilter;
  t.minFilter = T.LinearMipmapLinearFilter;
  t.generateMipmaps = true;
  t.anisotropy = 4;
  t.needsUpdate = true;
  return t;
}
export const windows = offices();
