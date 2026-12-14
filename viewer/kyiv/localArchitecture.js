// Street-facing modules. All dimensions are in metres in the wall frame.
// Render with the existing instance batches and only within the near ring.
export function localArchitecture(draw, wall, rng) {
  const { B, C, city, metal, solid } = draw;
  const { h, len, n, delta, floors, trim, mansard, roof } = wall;
  const uk = city === 'london',
    southern = city === 'istanbul' || city === 'tbilisi';
  const ornate = city === 'prague' || city === 'lviv' || (city === 'kyiv' && floors <= 5);
  const bay = len / n,
    iron = 0x354345;
  if (city === 'warsaw' && len > 6 && floors < 8) {
    // Raised portal and projecting ribbon cornice on narrow stucco blocks.
    B(0, h - 0.13, 0.19, len + 0.15, 0.15, 0.68, trim);
    for (let k = 1; k < floors; k++) {
      const y = k * delta + 0.175 * delta;
      B(0, y, 0.07, len, 0.13, 0.27, trim);
    }
  }
  if (uk && len > 7 && floors < 8 && rng() < 0.76) {
    const x = len * 0.5 - 1.45;
    B(x, h + 1.51, -1.05, 1.39, 3.14, 0.74, 0x895549);
    B(x, h + 3.12, -1.05, 1.53, 0.17, 0.89, 0xd3b7a0);
    for (let j = -1; j <= 1; j++) C(x + j * 0.43, h + 3.46, -1.05, 0.16, 0.6, 0xa6654b);
  }
  if (mansard && len > 8 && !southern && rng() < 0.82) {
    for (let j = 1; j < n && j < 12; j += 2) {
      if (rng() < 0.18) continue;
      const x = (j + 0.5) * bay - len * 0.5;
      B(x, h + 0.89, -0.63, 1.32, 1.54, 1.17, trim);
      B(x, h + 0.99, -0.024, 1.09, 1.08, 0.08, 0x304052, metal);
      B(x, h + 0.99, 0.027, 0.07, 1.12, 0.084, trim);
      B(x, h + 1.67, -0.55, 1.54, 0.127, 1.53, 0x495057, metal, 0, 0.12);
    }
  }
  if (southern && len > 5.4 && floors <= 7 && rng() < 0.76) {
    const wood =
      city === 'tbilisi' ? [0x286968, 0x446779, 0x776449, 0x7b4530][Math.floor(rng() * 4)] : 0x725044;
    const w = Math.min(5.8, len * 0.76),
      k = 1 + Math.floor(rng() * (Math.min(floors, 4) - 1));
    const y = k * delta + 0.14;
    B(0, y, 0.67, w + 0.25, 0.19, 1.5, wood);
    B(0, y + delta - 0.24, 0.67, w + 0.44, 0.18, 1.74, roof, solid, 0, 0.098);
    if (city === 'tbilisi') {
      for (const x of [-w * 0.49, 0, w * 0.49]) {
        B(x, y + delta * 0.5, 1.32, 0.124, delta, 0.124, wood);
        for (const f of [-1, 1])
          B(x + f * 0.239, y + delta - 0.61, 1.32, 0.079, 0.717, 0.11, wood, solid, 0, 0, -f * 0.74);
      }
      for (const v of [0.21, 1.04, delta - 0.27]) B(0, y + v, 1.32, w, 0.103, 0.129, wood);
      for (let i = 0; i < 22; i++) B(w * (i / 22 - 0.477), y + 0.6, 1.32, 0.054, 0.812, 0.06, wood);
    } else {
      B(0, y + delta * 0.465, 0.74, w, delta * 0.89, 1.23, trim);
      B(0, y + delta * 0.517, 1.36, w - 0.31, delta * 0.57, 0.087, 0x385466, metal);
      for (let j = -2; j <= 2; j++) B(j * w * 0.215, y + delta * 0.51, 1.43, 0.097, delta * 0.6, 0.096, wood);
      B(0, y + delta * 0.214, 1.42, w, 0.12, 0.16, wood);
    }
    return true;
  }
  if ((ornate || uk || city === 'berlin') && floors < 8 && bay > 2.1) {
    const frame = uk ? 0xe0c9ac : trim;
    for (let j = 0; j < n && j < 16; j++) {
      const x = (j + 0.5) * bay - len / 2;
      B(x, delta * 1.83, 0.111, bay * 0.69, 0.133, 0.348, frame);
      if (ornate) {
        B(x, delta * 1.89, 0.115, bay * 0.76, 0.087, 0.428, frame);
        B(x, delta * 1.79, 0.16, 0.27, 0.295, 0.242, frame);
      }
      if (city === 'berlin' && j % 3 === 1 && floors >= 4) {
        B(x, delta * 1.14, 0.238, bay * 0.61, 0.314, 0.33, iron);
        B(x, delta * 1.217, 0.231, bay * 0.56, 0.31, 0.29, 0x426439);
      }
    }
  }
  return false;
}
