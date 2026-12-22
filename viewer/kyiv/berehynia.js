import * as T from '../vendor/three.module.min.js';
const pi = Math.PI,
  gilt = 0xe8a634,
  cream = 0xeee4d1,
  jade = 0x335044;
// Rings with sculpted folds for the robe, crown and fluted marble shaft.
function profile(rings, flutes, depth, segments = 96) {
  const g = new T.LatheGeometry(
    rings.map((p) => new T.Vector2(...p)),
    segments,
  );
  const p = g.attributes.position;
  for (let j = 0; j < p.count; j++) {
    const y = p.getY(j),
      a = Math.atan2(p.getX(j), p.getZ(j));
    const f = 1 + depth * Math.cos(flutes * a + (depth > 0.04 ? 0.48 * Math.sin(2 * y + a * 4) : 0));
    p.setXYZ(j, p.getX(j) * f, y, p.getZ(j) * f);
  }
  g.computeVertexNormals();
  return g;
}
export function sculpture({ at, B, C, O, D, bar, add, gold, glass }) {
  const arch = new T.TorusGeometry(1, 0.102, 7, 24, pi);
  const scroll = new T.TorusGeometry(0.34, 0.077, 6, 14, 1.86 * pi);
  for (let j = 0; j < 12; j++) {
    C(0, 0.156 + j * 0.164, 0, 12 - j * 0.365, 0.227, j % 2 ? 0x9b837c : 0xa48f85);
  }
  B(0, 5.13, 0, 8.6, 6.32, 8.6, cream);
  const trident = (x, y, z) => {
    for (let s of [-1, 1]) {
      bar(x + s * 0.62, y + 0.73, z, x + s * 0.55, y - 0.4, z, 0.067, gilt, gold);
      bar(x + s * 0.55, y - 0.4, z, x, y - 0.51, z, 0.069, gilt, gold);
      bar(x + s * 0.51, y + 0.14, z, x, y - 0.82, z, 0.059, gilt, gold);
      bar(x + s * 0.36, y - 0.16, z, x, y + 0.49, z, 0.059, gilt, gold);
    }
    bar(x, y - 0.8, z, x, y + 0.91, z, 0.071, gilt, gold);
  };
  for (let i = 0; i < 4; i++) {
    at(0, 0, 0, (i * pi) / 2);
    B(0, 4.14, 4.36, 2.85, 4.34, 0.13, 0x23384b, glass);
    O(0, 6.31, 4.38, 1.424, 1.36, 0.13, 0x27353e, glass);
    add(arch, 0, 6.31, 4.55, 1.47, 1.46, 1, 0x958675);
    for (let t = -4; t <= 4; t++) B(t * 0.29, 4.73, 4.53, 0.041, 5.36, 0.058, 0x9e958a);
    for (let t = 0; t < 11; t++) B(0, 2.32 + t * 0.39, 4.54, 2.71, 0.036, 0.053, 0x99938b);
    for (let k = -1; k <= 1; k += 2) {
      for (let u of [2.34, 3.41, 4.43]) {
        const x = k * u;
        B(x, 2.48, 4.81, 0.96, 0.86, 0.98, 0xc0b4a4);
        C(x, 5.39, 4.81, 0.362, 5.06, cream);
        for (let y of [2.92, 3.13, 7.64, 7.92, 8.13])
          D(x, y, 4.81, y > 7 ? 0.52 : 0.457, 0.18, y > 7 ? gilt : cream, y > 7 ? gold : undefined);
        for (let n = -1; n <= 1; n++) O(x + n * 0.27, 7.85, 5.18, 0.12, 0.26, 0.126, gilt, gold, 0, 0, -n * 0.35);
      }
      for (let j = 0; j < 5; j++) {
        const X = k * (2.25 + 0.46 * j),
          Y = 10.3 - 0.25 * j;
        O(X, Y, 4.7, 0.76, 0.39, 0.6, cream, undefined, 0, 0, -k * 0.45);
      }
    }
    for (let y of [8.28, 8.67, 9, 9.22]) B(0, y, 4.52, 10.54, 0.265, 1.67, y === 8.67 ? 0xbaaa96 : cream);
    O(0, 9.5, 4.62, 2.83, 2.43, 0.72, cream);
    add(arch, 0, 9.42, 5.06, 2.93, 2.48, 1, cream);
    O(0, 9.94, 5.34, 1.03, 1.22, 0.18, 0x826f5b);
    trident(0, 9.96, 5.57);
    for (let t = -1; t <= 1; t += 2)
      for (let n = 0; n < 9; n++) {
        const a = n * 0.32;
        O(t * (1.22 + 0.52 * Math.sin(a)), 10.94 - 0.24 * n, 5.41, 0.15, 0.315, 0.115, gilt, gold, 0, 0, t * 0.92);
      }
  }
  at();
  add(
    profile(
      [
        [5.13, 8.95],
        [4.59, 9.83],
        [3.23, 10.62],
        [2.37, 11.99],
        [2.16, 13],
        [0, 13],
      ],
      8,
      0.016,
    ),
    0,
    0,
    0,
    1,
    1,
    1,
    cream,
  );
  for (const [y, r, h] of [
    [12.49, 2.5, 0.43],
    [12.97, 2.19, 0.55],
    [13.32, 2.05, 0.18],
    [13.66, 1.92, 0.39],
    [47.17, 1.72, 0.34],
    [47.59, 1.9, 0.21],
    [51.59, 2.67, 0.36],
  ])
    D(0, y, 0, r, h, gilt, gold);
  add(
    profile(
      [
        [1.77, 13.65],
        [1.65, 19],
        [1.41, 47.36],
      ],
      24,
      0.012,
    ),
    0,
    0,
    0,
    1,
    1,
    1,
    0xf8f4eb,
  );
  for (let j = 1; j <= 21; j++) D(0, 14 + j * 1.5, 0, 1.77 - j * 0.016, 0.033, 0xb8ada1);
  add(
    profile(
      [
        [1.67, 47.4],
        [1.81, 48.65],
        [2.14, 50.4],
        [2.73, 51.46],
        [0, 51.5],
      ],
      12,
      0.025,
    ),
    0,
    0,
    0,
    1,
    1,
    1,
    gilt,
    gold,
  );
  for (let i = 0; i < 20; i++) {
    at(0, 0, 0, (i * pi) / 10);
    const h = i % 2 ? 1 : 0;
    for (let j = 0; j < 3; j++)
      O((j - 1) * 0.22, 48.84 + h, 1.93 + h * 0.31, 0.17, 0.97, 0.21, gilt, gold, 0, 0.32, (j - 1) * 0.31);
    O(0, 49.65 + h, 2.15 + h * 0.37, 0.23, 0.28, 0.45, gilt, gold, 0, -0.45);
    if (i % 2 === 0) add(scroll, 0, 50.96, 2.54, 1, 1, 1, gilt, gold);
  }
  at();
  for (let y of [51.92, 52.2]) B(0, y, 0, 5.54, 0.21, 5.54, gilt, gold);
  D(0, 52.48, 0, 1.2, 0.38, gilt, gold);
  O(0, 53.08, 0, 0.91, 0.82, 0.91, gilt, gold);
  // Nine metre bronze figure. Each sleeve fans out from the wrist into a folded mantle.
  const bronze = new T.MeshPhongMaterial({ specular: 0xbda579, shininess: 17, emissive: 0x111610 });
  add(
    profile(
      [
        [0.1, 0],
        [0.78, 0.11],
        [0.91, 0.46],
        [0.74, 1.63],
        [0.69, 2.33],
        [0.51, 3.24],
        [0.68, 3.96],
        [0.68, 4.32],
        [0.37, 4.63],
        [0.24, 4.72],
      ],
      16,
      0.093,
    ),
    0,
    53.61,
    0,
    1,
    1,
    0.85,
    jade,
    bronze,
  );
  D(0, 54.01, 0, 0.89, 0.11, gilt, gold);
  D(0, 56.87, 0, 0.56, 0.132, gilt, gold);
  for (let s of [-1, 1]) {
    bar(0.08 * s, 56.87, 0.42, 0.29 * s, 54.15, 0.71, 0.045, gilt, gold);
    bar(0.13 * s, 57, 0.42, 0.3 * s, 58.11, 0.5, 0.045, gilt, gold);
    for (let j = 0; j < 7; j++) {
      const t = j / 6;
      bar(
        s * (0.34 + 0.92 * t),
        56.72 + t * 1.3,
        -0.26,
        s * (0.85 + 1.34 * t),
        58 + t * 1.66,
        0.05,
        0.29 - 0.09 * t,
        j % 2 ? 0x293f38 : jade,
        bronze,
      );
    }
    bar(s * 0.48, 57.89, 0, s * 1.61, 58.84, 0.15, 0.39, jade, bronze);
    bar(s * 1.61, 58.84, 0.15, s * 2.19, 59.68, 0.19, 0.28, jade, bronze);
    for (let j = 0; j < 4; j++)
      O(s * (1.95 + 0.14 * j), 59.48 + 0.074 * j, 0.17, 0.15, 0.37, 0.32, gilt, gold, 0, 0, -s * 0.38);
    O(s * 2.03, 59.98, 0.18, 0.145, 0.29, 0.17, 0x896335, bronze, 0, 0, s * 0.6);
    for (let i = 0; i < 14; i++) {
      const u = i / 14,
        x = 2.11 * s * u,
        y = 60.75 - 0.74 * u * u;
      bar(x, y, 0.19, x + (2.11 * s) / 14, 60.75 - 0.74 * (u + 1 / 14) ** 2, 0.19, 0.048, gilt, gold);
      for (const d of [-1, 1])
        O(x, y + 0.146 * d, 0.18, 0.073, 0.21, 0.051, gilt, gold, 0, 0, s * d * (i % 2 ? 0.61 : 0.87));
      if (i % 3 === 1)
        for (let j = 0; j < 5; j++)
          O(
            x + 0.123 * Math.sin(j * 2),
            y - 0.22 + 0.11 * Math.cos(j * 2),
            0.25,
            0.074,
            0.081,
            0.075,
            0xffbc38,
            gold,
          );
    }
  }
  C(0, 58.34, 0, 0.205, 0.49, jade, bronze);
  O(0, 58.85, 0.045, 0.375, 0.495, 0.39, 0x937149, bronze);
  O(0, 58.85, -0.19, 0.46, 0.594, 0.373, jade, bronze);
  O(0, 58.8, 0.414, 0.053, 0.092, 0.071, 0x876640, bronze);
  for (let s of [-1, 1]) {
    O(s * 0.135, 58.91, 0.395, 0.088, 0.024, 0.021, 0x2b312b, bronze);
    for (let j = 0; j < 6; j++) O(s * 0.38, 59.04 - j * 0.19, -0.13, 0.131, 0.18, 0.145, 0x433d2b, bronze);
  }
  for (let j = 0; j < 12; j++)
    O(0.391 * Math.sin((j * pi) / 6), 59.18, 0.39 * Math.cos((j * pi) / 6), 0.132, 0.132, 0.103, gilt, gold);
}
