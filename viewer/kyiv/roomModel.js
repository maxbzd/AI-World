import * as T from '../vendor/three.module.min.js';
import { atelier, parquet, skylinePrint, poster } from './atelier.js';

const pi = Math.PI,
  brass = 0xe7aa58,
  wood = 0x855039,
  oak = 0xc28955,
  cream = 0xffedcb,
  black = 0x17212a,
  green = 0x19504d,
  orange = 0xde6437,
  light = 0xffe19a;
export function roomModel({ kind, title, seed, night, open, staff = 2 }) {
  const scene = new T.Scene(),
    a = atelier(scene, seed);
  const { B, C, E, P, hoop, cone, flush, silk, lit, shadow, random, print } = a;
  const variant = (seed >>> 9) % 4,
    reverse = !!(seed & 16);
  const cafe = kind === 'cafe',
    shop = kind === 'shop',
    home = kind === 'flat',
    office = kind === 'office',
    trade = cafe || shop;
  const bedding = [0x9bbab4, 0xc5ac8b, 0x688da7, 0xd2aea9][(seed >>> 4) % 4];
  const upholstery = [0xae4d2c, 0x384764, 0x2a7475, 0x96514c, 0xc49237][(seed >>> 3) % 5];
  const accent = [green, 0x16495d, 0x743934, 0x2e5141][Math.abs(seed) % 4],
    trim = home ? wood : accent;
  scene.background = print(
    512,
    512,
    (c, w, h) => {
      const g = c.createRadialGradient(232, 282, 12, 246, 250, 349);
      g.addColorStop(0, night ? '#343047' : '#527374');
      g.addColorStop(0.76, night ? '#161928' : '#1d3340');
      g.addColorStop(1, '#0c1823');
      c.fillStyle = g;
      c.fillRect(0, 0, w, h);
    },
    true,
  ).map;
  function glow(x, y, z, power, range = 5) {
    const l = new T.PointLight(0xffac56, power, range, 1.55);
    l.position.set(x, y, z);
    scene.add(l);
  }
  const sun = new T.DirectionalLight(night ? 0x94bfff : 0xffe7b9, night ? 0.94 : 2.26);
  sun.position.set(-5, 8, 4);
  sun.castShadow = true;
  Object.assign(sun.shadow.camera, { left: -7, right: 7, top: 7, bottom: -7, near: 0.2, far: 25 });
  sun.shadow.camera.updateProjectionMatrix();
  sun.shadow.mapSize.set(1536, 1536);
  sun.shadow.bias = -0.00016;
  sun.shadow.normalBias = 0.011;
  sun.shadow.radius = 3;
  scene.add(sun, new T.HemisphereLight(night ? 0xa8b6ef : 0xfff7ed, 0xffd3ba, night ? 0.74 : 1.52));
  const fill = new T.DirectionalLight(0xffd2ad, 0.66);
  fill.position.set(3, 4, 2);
  scene.add(fill);
  const on = open || home;
  glow(0.5, 2.9, -2.15, on ? 13 : 1);
  glow(-2.8, 2.3, 1.1, on ? 7 : 1);
  glow(3.45, 2.35, 1.5, on ? 8 : 1);
  // Section plinth, continuous brass reveal and solid timber cap.
  B(0, -0.32, 0, 11.22, 0.42, 8, black);
  B(0, -0.127, 0, 11.26, 0.056, 8.05, brass, silk);
  B(0, -0.057, 0, 11.29, 0.11, 8.08, wood);
  P(0, 0, 0, 10.8, 7.6, parquet(a, trade), 0, -pi / 2);
  for (const y of [0.11, 3.81, 3.97]) {
    const color = y === 3.81 ? brass : wood;
    B(-5.49, y, 0, 0.25, y === 3.81 ? 0.05 : 0.18, 8, color);
    B(0, y, -3.9, 11.22, y === 3.81 ? 0.05 : 0.18, 0.25, color);
  }
  B(0, 1.97, -3.92, 11.2, 3.94, 0.24, home ? 0xe5cfb2 : trim);
  B(-5.52, 1.97, 0, 0.24, 3.94, 7.62, 0xead9b9);
  B(-5.37, 0.65, 0, 0.09, 1.29, 7.58, trim);
  B(-5.29, 1.3, 0, 0.2, 0.065, 7.6, oak);
  for (let i = 0; i < 38; i++) B(-5.31, 0.66, -3.7 + i * 0.2, 0.045, 1.17, 0.036, wood);
  B(0, 0.71, -3.77, 10.8, 1.42, 0.08, wood);
  B(0, 1.43, -3.7, 10.8, 0.065, 0.13, brass);
  for (let j = 0; j < 56; j++) B(j * 0.192 - 5.28, 0.77, -3.715, 0.055, 1.24, 0.043, oak);
  for (let i = 0; i < 9; i++) shadow(-4.8 + 1.2 * i, -3.58, 3, 1.2);
  for (let i = 0; i < 6; i++) shadow(-5.27, -3.2 + 1.3 * i, 1.38, 3);
  const sky = skylinePrint(a, night);
  for (let j = 0; j < 3; j++) {
    const z = (j - 1) * 2.42;
    B(-5.35, 2.41, z, 0.12, 2.89, 2.08, wood);
    P(-5.281, 2.43, z, 1.9, 2.54, sky, pi / 2);
    for (const k of [-1, 0, 1]) {
      B(-5.24, 2.43, z + k * 0.955, 0.086, 2.62, 0.061, black);
      B(-5.24, 2.43 + 1.27 * k, z, 0.086, 0.07, 1.95, black);
    }
    B(-5.16, 1.14, z, 0.49, 0.105, 2.2, oak);
    for (let i = 0; i < 5; i++) B(-5.19, 3.69 - i * 0.085, z, 0.138, 0.055, 2.16, oak, silk, 0, 0, -0.24);
    for (const f of [-1, 1]) B(-5.13, 3.51, z + f * 0.78, 0.016, 0.46, 0.016, brass);
  }
  const art = [0, 1, 2].map((i) => poster(a, (i + variant) % 3));
  if (reverse)
    for (const m of art) {
      m.map.repeat.x = -1;
      m.map.offset.x = 1;
    }
  function painting(x, y, w, i) {
    B(x, y, -3.68, w + 0.126, w * 1.333 + 0.126, 0.099, brass, silk);
    B(x, y, -3.62, w + 0.079, w * 1.333 + 0.079, 0.05, black);
    P(x, y, -3.588, w, w * 1.333, art[i]);
  }
  function plant(x, y, z, size = 1) {
    const k = size;
    shadow(x, z, 0.99 * k, 0.9 * k, y + 0.013);
    cone(x, y + 0.23 * k, z, 0.268 * k, 0.46 * k, 0xb45d3c, silk, pi);
    C(x, y + 0.45 * k, z, 0.286 * k, 0.078 * k, 0xe3a576);
    C(x, y + 0.49 * k, z, 0.24 * k, 0.03 * k, 0x4a3221);
    for (let i = 0; i < 21; i++) {
      const angle = i * 2.4,
        h = (0.44 + random() * 0.85) * k,
        d = 0.27 * k * (1.3 - (h / k) * 0.48);
      const leaf = [0x305b32, 0x598536, 0x92ad50, 0x285939][i % 4];
      E(
        x + d * Math.sin(angle),
        y + 0.49 * k + h * 0.43,
        z + d * Math.cos(angle),
        0.147 * k,
        h,
        0.074 * k,
        leaf,
        undefined,
        angle,
        0.25 + 0.54 * random(),
      );
    }
  }
  function pendant(x, z, y, r) {
    const c = on ? light : 0xb2956e;
    C(x, (4.14 + y) / 2, z, 0.015, 4.14 - y, black);
    C(x, y + 0.23, z, 0.077, 0.18, brass, silk);
    cone(x, y + 0.088, z, r, 0.23, trim, silk);
    C(x, y - 0.034, z, r * 1.02, 0.039, brass, silk);
    E(x, y - 0.059, z, r * 1.65, 0.19, r * 1.65, c, lit);
  }
  function label(x, y, z, w, h, t, back = '#123837', fg = '#ffda89', style = 'bold 89px Georgia') {
    const sign = print(
      1024,
      240,
      (c, W, H) => {
        c.fillStyle = back;
        c.fillRect(0, 0, W, H);
        c.strokeStyle = fg;
        c.lineWidth = 4;
        c.strokeRect(10, 10, W - 20, H - 20);
        c.textAlign = 'center';
        c.textBaseline = 'middle';
        c.font = style;
        c.fillStyle = fg;
        c.fillText(t.toUpperCase(), 512, 123, 930);
      },
      true,
    );
    if (reverse) {
      sign.map.repeat.x = -1;
      sign.map.offset.x = 1;
    }
    B(x, y, z - 0.045, w + 0.07, h + 0.07, 0.085, brass, silk);
    P(x, y, z + 0.006, w, h, sign);
  }
  function mug(x, y, z, col = cream) {
    C(x, y + 0.016, z, 0.128, 0.025, cream, silk);
    C(x, y + 0.083, z, 0.077, 0.126, col, silk);
    C(x, y + 0.148, z, 0.063, 0.004, 0x4e2f22);
    hoop(x + 0.085, y + 0.093, z, 0.087, col);
  }
  function table(x, z) {
    shadow(x, z, 1.9, 1.7);
    C(x, 0.052, z, 0.31, 0.09, black);
    C(x, 0.41, z, 0.072, 0.75, brass, silk);
    C(x, 0.781, z, 0.61, 0.105, wood);
    C(x, 0.84, z, 0.615, 0.028, brass);
    C(x, 0.864, z, 0.607, 0.035, 0xf1d9b9, silk);
    mug(x - 0.2, 0.885, z + 0.12);
    mug(x + 0.18, 0.885, z - 0.13, accent);
    plant(x, 0.883, z + 0.25, 0.21);
  }
  function seat(x, z, yaw = 0, color = trim) {
    shadow(x, z, 1.17, 1.06);
    for (const f of [-1, 1])
      for (const i of [-1, 1]) B(x + f * 0.232, 0.25, z + i * 0.23, 0.044, 0.5, 0.044, brass);
    B(x, 0.5, z, 0.62, 0.16, 0.62, color, silk, yaw);
    B(
      x - 0.29 * Math.sin(yaw),
      0.79,
      z - 0.29 * Math.cos(yaw),
      0.64,
      0.6,
      0.088,
      color,
      undefined,
      yaw,
      -0.12,
    );
  }
  function sofa(x, z, n, along, col, facing = 1) {
    const block = (dx, y, dz, w, h, d, c) =>
      along ? B(x + dz, y, z + dx, d, h, w, c) : B(x + dx, y, z + dz * facing, w, h, d, c);
    shadow(x, z, along ? 1.8 : n + 1.35, along ? n + 1.35 : 1.8);
    block(0, 0.24, 0, n + 0.24, 0.38, 0.99, wood);
    block(0, 0.74, -0.421, n + 0.24, 0.97, 0.23, col);
    for (let i = 0; i < n; i++) {
      const u = i - (n - 1) / 2;
      block(u, 0.473, 0.042, 0.98, 0.235, 0.86, col);
      block(u, 0.886, -0.284, 0.978, 0.626, 0.213, col);
      for (const f of [-0.27, 0.27]) block(u + f, 0.895, -0.172, 0.043, 0.044, 0.024, brass);
    }
    for (const f of [-1, 1]) block(f * (n / 2 + 0.084), 0.57, 0, 0.14, 0.69, 0.98, col);
  }
  function books(x, y, z, n, size) {
    for (let i = 0; i < n; i++) {
      const h = size * (0.72 + random() * 0.28),
        u = x + (i - (n - 1) / 2) * size * 0.204;
      B(
        u,
        y + h / 2,
        z,
        size * 0.198,
        h,
        size * 0.58,
        [cream, orange, trim, 0x619691, brass, wood, black][Math.floor(random() * 7)],
      );
      B(u, y + 0.18 * h, z + size * 0.295, size * 0.18, 0.017, 0.008, cream);
    }
  }
  function bookcase(x, w, n) {
    B(x, 1.59, -3.43, w, 3.17, 0.43, 0x483227);
    for (let j = 0; j < 6; j++) {
      const y = 0.27 + j * 0.475;
      B(x, y, -3.32, w + 0.08, 0.067, 0.55, oak);
      if (j === n) {
        plant(x, y + 0.04, -3.26, 0.36);
        continue;
      }
      books(x, y + 0.04, -3.159, Math.floor(w / 0.086), 0.389);
    }
    for (const f of [-1, 1]) B(x + w * f * 0.5, 1.59, -3.29, 0.087, 3.19, 0.65, wood);
  }
  function monitor(x, y, z) {
    B(x, y + 0.043, z, 0.41, 0.06, 0.3, black);
    B(x, y + 0.237, z, 0.079, 0.41, 0.08, black);
    B(x, y + 0.545, z, 1.08, 0.63, 0.08, black);
    B(x, y + 0.55, z + 0.048, 1, 0.54, 0.02, 0x22405d, lit);
    for (let i = 0; i < 9; i++)
      B(
        x - 0.26 + random() * 0.22,
        y + 0.76 - i * 0.05,
        z + 0.062,
        0.15 + random() * 0.34,
        0.018,
        0.008,
        i % 3 === 0 ? brass : 0x87deda,
        lit,
      );
    B(x, y + 0.04, z + 0.42, 0.67, 0.047, 0.207, 0xe1dfd5);
  }
  function rug(x, z, w, d) {
    const rug = print(768, 512, (c, W, H) => {
      c.fillStyle = '#964231';
      c.fillRect(0, 0, W, H);
      for (const k of [7, 16, 48, 54]) {
        c.strokeStyle = '#ebbb72';
        c.lineWidth = 4;
        c.strokeRect(k, k, W - 2 * k, H - 2 * k);
      }
      for (let i = 0; i < 15; i++)
        for (let j = 0; j < 9; j++) {
          c.save();
          c.translate(76 + i * 44, 80 + j * 44);
          c.rotate(0.785);
          c.fillStyle = (i + j) % 2 ? '#de9563' : '#302f39';
          c.fillRect(-13, -13, 26, 26);
          c.fillStyle = '#f1d5a8';
          c.fillRect(-5, -5, 10, 10);
          c.restore();
        }
    });
    P(x, 0.006, z, w, d, rug, 0, -pi / 2);
  }
  plant(-4.87, 0, -3.02, 1.09);
  plant(4.77, 0, 3.18, 1.21);
  plant(-4.77, 0, 3.16, 1.14);
  for (let j = -1; j < 2; j++) plant(-5.1, 1.2, j * 2.42 + 0.55, 0.38);
  if (trade) {
    const x = shop ? 2.9 : 0.92,
      w = shop ? 3.5 : 6.8;
    label(x, 3.12, -3.49, shop ? 3.29 : 4.2, 0.85, title);
    B(x, 0.569, -1.347, w, 1.06, 0.94, trim);
    for (let i = 0; i < w / 0.117; i++)
      B(x - w / 2 + 0.05 + i * 0.117, 0.578, -0.864, 0.059, 0.939, 0.068, oak);
    B(x, 1.099, -1.347, w + 0.12, 0.069, 1.05, brass, silk);
    B(x, 1.176, -1.347, w + 0.14, 0.115, 1.08, 0xffedcf, silk);
    B(x, 0.14, -0.83, w, 0.069, 0.035, brass);
    shadow(x, -1.19, w * 1.6, 2);
    B(x, 0.51, -3.28, w, 1, 0.76, wood);
    B(x, 1.036, -3.28, w + 0.06, 0.09, 0.81, cream);
    for (let i = 0; i < 2; i++) {
      const y = 1.61 + i * 0.54;
      B(x, y, -3.46, w, 0.079, 0.5, oak);
      B(x, y - 0.045, -3.212, w, 0.035, 0.02, on ? light : wood, lit);
      for (let j = 0; j < w / 0.33 - 1; j++) {
        let u = x - w * 0.5 + 0.23 + j * 0.33;
        if (j % 6 === 0) plant(u, y + 0.04, -3.4, 0.26);
        else if (shop) books(u, y + 0.04, -3.31, 4, 0.354);
        else {
          const h = 0.19 + 0.13 * random();
          C(u, y + 0.04 + h / 2, -3.35, 0.094, h, [orange, cream, trim, 0x784637, 0xa9c9b7][j % 5], silk);
          C(u, y + 0.055 + h, -3.35, 0.097, 0.035, brass);
          C(u, y + 0.13, -3.35, 0.096, 0.073, cream);
        }
      }
    }
    for (const f of [-1, 1]) pendant(x + f * w * 0.345, -1.42, 2.68, 0.31);
    B(x + 0.22, 1.271, -1.24, 0.4, 0.068, 0.26, black);
    B(x + 0.22, 1.48, -1.24, 0.46, 0.35, 0.065, black, undefined, 0, -0.18);
    B(x + 0.22, 1.48, -1.195, 0.413, 0.296, 0.012, 0x6ebeb9, lit, 0, -0.18);
    plant(x + w * 0.5 - 0.25, 1.24, -1.22, 0.49);
  }
  if (cafe) {
    painting(-3.5, 2.56, 1.25, 0);
    painting(4.17, 2.65, 1, 1);
    sofa(-4.56, 0.11, 5, true, upholstery);
    for (let j = -1; j <= 1; j++) {
      table(-3.43, 0.2 + j * 1.76);
      seat(-2.39, 0.2 + j * 1.76, -pi / 2);
      if (j !== 0) pendant(-3.37, 0.2 + j * 1.76, 2.58, 0.296);
    }
    if (variant === 1 || variant === 3) {
      rug(1.13, 2.04, 5.96, 2.66);
      B(1.13, 0.815, 2.04, 4.92, 0.124, 1.19, wood);
      for (const x of [-0.54, 1.12, 2.79]) {
        B(x, 0.382, 2.04, 0.13, 0.764, 1.03, black);
        plant(x, 0.88, 2.04, 0.33);
        for (const f of [-1, 1]) {
          seat(x, 2.04 + f * 0.978, f > 0 ? pi : 0, upholstery);
          mug(x + 0.24, 0.88, 2.04 + f * 0.36);
        }
      }
    } else
      for (const x of [-0.29, 2.57]) {
        table(x, 2.01);
        seat(x - 1.01, 2.01, pi / 2, 0xa94926);
        seat(x + 1.01, 2.01, -pi / 2, trim);
      }
    // Brass pastry cabinet, individual trays, laminated dough and frosted slices.
    const glass = new T.MeshPhysicalMaterial({
      color: 0xa8d9e1,
      transparent: true,
      opacity: 0.14,
      depthWrite: false,
    });
    B(-1.18, 1.615, -0.985, 2.26, 0.76, 0.025, 0xffffff, glass);
    for (const f of [-1, 1])
      for (const t of [-1, 1]) B(-1.18 + f * 1.132, 1.615, -1.36 + t * 0.366, 0.035, 0.767, 0.035, brass);
    for (let j = 0; j < 3; j++) {
      const y = 1.26 + j * 0.369;
      B(-1.18, y, -1.36, 2.31, 0.042, 0.79, brass, silk);
      B(-1.18, y - 0.026, -0.976, 2.19, 0.019, 0.012, light, lit);
      if (j < 2)
        for (let i = 0; i < 6; i++) {
          const u = -2.095 + i * 0.366;
          C(u, y + 0.05, -1.29, 0.164, 0.029, cream);
          if (!j) {
            C(u, y + 0.142, -1.29, 0.124, 0.144, 0x8b4424);
            C(u, y + 0.22, -1.29, 0.135, 0.059, cream);
            E(u, y + 0.275, -1.29, 0.075, 0.085, 0.075, 0xc53228);
          } else
            for (let k = -2; k <= 2; k++)
              E(
                u + k * 0.052,
                y + 0.147,
                -1.29 - k * k * 0.019,
                0.116,
                0.18 - 0.024 * Math.abs(k),
                0.22,
                0xe28b32,
                silk,
                k * 0.34,
              );
        }
    }
    B(2.94, 1.535, -1.42, 1.34, 0.58, 0.64, 0xa4402b, silk);
    B(2.94, 1.37, -1.09, 1.37, 0.093, 0.045, brass);
    B(2.94, 1.86, -1.42, 1.43, 0.094, 0.69, black);
    label(2.94, 1.63, -1.078, 0.67, 0.174, 'ESPRESSO');
    for (let j = 0; j < 5; j++) C(2.45 + j * 0.245, 2, -1.33, 0.097, 0.196, cream);
    for (let i = 0; i < 3; i++) mug(0.0 + i * 0.292, 1.24, -1.14);
  } else if (shop) {
    for (let i = -2; i <= 0; i++) bookcase(-0.01 + i * 1.73, 1.6, i + 4);
    rug(-1.23, 0.84, 5.68, 4.39);
    for (const x of [-2.67, 0.19]) {
      if (variant % 2 && x > 0) {
        sofa(x, 0.04, 2, false, upholstery);
        table(x, 1.41);
        pendant(x, 1.41, 2.55, 0.34);
        continue;
      }
      shadow(x, 0.81, 2.62, 3.97);
      B(x, 0.4, 0.81, 1.59, 0.79, 2.68, wood);
      B(x, 0.838, 0.81, 1.72, 0.106, 2.79, oak);
      for (let j = 0; j < 4; j++)
        for (const f of [-1, 1]) {
          for (let k = 0; k < 3 + (j % 2); k++)
            B(
              x + f * 0.413,
              0.93 + 0.074 * k,
              -0.106 + 0.622 * j,
              0.417,
              0.071,
              0.522,
              [trim, orange, cream, 0x53a19c, 0xd89245][(j + f + 1 + k) % 5],
              undefined,
              k * 0.085,
            );
          B(x + f * 0.413, 1.126 + 0.074 * (j % 2), -0.106 + 0.622 * j, 0.2, 0.015, 0.058, brass);
        }
      pendant(x, 0.81, 2.64, 0.37);
    }
    table(3.55, 2.09);
    seat(2.5, 2.09, pi / 2);
    plant(-4.54, 0, 0.52, 1.4);
  } else if (office) {
    bookcase(-3.29, 1.89, 4);
    bookcase(3.86, 1.85, 4);
    painting(-1.15, 2.43, 1.18, 2);
    label(1.14, 2.55, -3.6, 2.97, 0.684, title);
    rug(0.21, 0, 6.98, 5.71);
    if (variant % 2) {
      B(0.45, 0.78, 1.23, 5.53, 0.13, 1.24, oak);
      for (const x of [-1.46, 0.45, 2.36]) {
        B(x, 0.38, 1.23, 0.11, 0.76, 0.98, black);
        for (const f of [-1, 1]) {
          seat(x, 1.23 + f * 1.09, f > 0 ? pi : 0, accent);
          mug(x + 0.22, 0.85, 1.23 + f * 0.37);
        }
        plant(x, 0.85, 1.23, 0.28);
        pendant(x, 1.23, 2.89, 0.27);
      }
    }
    for (const x of [-2.12, 1.77])
      for (const z of variant % 2 ? [-1.95] : [-1.75, 1.32]) {
        shadow(x, z, 3.58, 1.83);
        B(x, 0.78, z, 2.98, 0.114, 1.12, oak);
        for (const f of [-1, 1]) B(x + f * 1.293, 0.39, z, 0.1, 0.78, 1.01, black);
        seat(x, z + 1.04, pi, black);
        monitor(x, 0.84, z - 0.293);
        plant(x - 0.983, 0.84, z, 0.47);
        mug(x + 0.9, 0.84, z + 0.22);
        pendant(x, z, 2.97, 0.29);
      }
    plant(4.49, 0, -1.05, 1.53);
    plant(-4.64, 0, 0, 1.32);
  } else {
    for (let i = 0; i < 3; i++) painting(-3.38 + i * 1.25, 2.53, 0.97, i);
    bookcase(0.24, 1.51, 4);
    rug(-2.01, 0.45, 5.06, 4.22);
    sofa(-2, -1.19, 4, false, accent);
    seat(-4.1, 0.77, pi / 2, orange);
    for (const f of [-1, 1])
      B(
        -2 + f * 1.4,
        0.919,
        -0.929,
        0.62,
        0.59,
        0.206,
        f < 0 ? cream : orange,
        undefined,
        0,
        -0.27,
        f * 0.19,
      );
    C(-2, 0.48, 0.55, 0.86, 0.12, oak);
    C(-2, 0.231, 0.55, 0.376, 0.481, wood);
    shadow(-2, 0.55, 2.69, 2.39);
    plant(-2.32, 0.544, 0.58, 0.43);
    mug(-1.58, 0.54, 0.39);
    if (variant % 2) {
      sofa(-2, 2.39, 3, false, upholstery, -1);
      plant(-4.24, 0, -1.69, 1.04);
    } else {
      B(-1.99, 0.387, 3.18, 3.4, 0.76, 0.661, wood);
      B(-1.99, 1.54, 3.168, 2.67, 1.45, 0.091, black);
      B(-1.99, 1.43, 3.228, 0.182, 1.4, 0.059, 0x34393a);
      plant(-3.38, 0.78, 3.22, 0.408);
    }
    pendant(-1.93, 0.48, 2.936, 0.507);
    pendant(3.43, -1.19, 2.72, 0.409);
    for (let j = 0; j < 10; j++) B(1.287, 1.93, -3.59 + j * 0.356, 0.119, 3.86, 0.146, oak);
    B(3.39, 0.32, -1.68, 2.49, 0.64, 3.32, wood);
    B(3.39, 0.89, -3.32, 2.67, 1.78, 0.23, accent);
    B(3.39, 0.717, -1.68, 2.52, 0.36, 3.32, cream);
    B(3.39, 0.88, -1.12, 2.598, 0.227, 2.2, bedding);
    B(3.39, 1.029, -0.678, 2.621, 0.107, 0.728, orange);
    shadow(3.39, -1.68, 4.03, 5.29);
    for (const f of [-1, 1]) E(3.39 + f * 0.599, 1.017, -2.732, 1.19, 0.407, 0.841, cream);
    painting(3.39, 2.79, 1.21, 1);
    plant(1.38, 0, 0.286, 1.14);
    if (variant >= 2) {
      table(3.39, 2.17);
      seat(2.34, 2.17, pi / 2, upholstery);
      seat(4.44, 2.17, -pi / 2, accent);
    } else {
      B(3.39, 0.737, 2.47, 2.66, 0.099, 1.08, wood);
      for (const f of [-1, 1]) B(3.39 + f * 1.196, 0.368, 2.47, 0.11, 0.737, 0.99, wood);
      seat(3.39, 1.53);
      mug(3.59, 0.79, 2.526);
      books(2.57, 0.79, 2.577, 5, 0.417);
      plant(4.29, 0.79, 2.443, 0.49);
    }
  }
  flush();
  const people = [];
  function person(x, z, angle, color, sitting = false, walk = false) {
    const root = new T.Group();
    scene.add(root);
    root.position.set(x, 0, z);
    root.rotation.y = angle;
    const skin = [0xf3ba86, 0xd59461, 0x915237, 0xe9a679][people.length % 4],
      hair = [0x412420, 0xb36a32, 0x191d24, 0x603322][people.length % 4];
    const hip = sitting ? 0.646 : 0.871;
    shadow(0, 0, 0.876, 0.732, 0.016);
    for (const f of [-1, 1]) {
      E(0.111 * f, (hip - 0.32) * 0.5, sitting ? 0.34 : 0, 0.167, hip - 0.19, 0.19, black);
      E(0.111 * f, 0.081, sitting ? 0.4 : 0.048, 0.191, 0.148, 0.312, 0x473333);
      E(
        0.111 * f,
        hip - 0.153,
        sitting ? 0.155 : 0,
        0.211,
        sitting ? 0.2 : 0.492,
        sitting ? 0.56 : 0.223,
        black,
      );
    }
    cone(0, hip + 0.196, 0, 0.229, 0.41, color, undefined, pi);
    E(0, hip + 0.4, 0, 0.489, 0.233, 0.356, color);
    C(0, hip + 0.514, 0, 0.09, 0.17, skin);
    E(0, hip + 0.716, 0, 0.364, 0.437, 0.366, skin);
    E(0, hip + 0.832, -0.044, 0.4, 0.287, 0.391, hair);
    E(0, hip + 0.716, -0.143, 0.353, 0.354, 0.158, hair);
    if (people.length % 2) E(0, hip + 0.871, -0.191, 0.237, 0.242, 0.21, hair);
    for (const f of [-1, 1]) {
      E(f * 0.076, hip + 0.717, 0.167, 0.029, 0.046, 0.023, black);
      E(f * 0.231, hip + 0.259, 0.053, 0.143, 0.381, 0.164, color, undefined, 0, walk ? -0.12 : -0.31);
      E(
        f * 0.231,
        hip + 0.042,
        walk ? 0.068 : 0.229,
        0.12,
        walk ? 0.328 : 0.37,
        0.118,
        skin,
        undefined,
        0,
        walk ? 0 : -1.19,
      );
    }
    flush(root);
    people.push({ root, walk, angle });
  }
  if (home) {
    person(-2.1, -1.05, 0, orange, true);
  } else if (open) {
    if (trade) {
      if (staff) person(cafe ? 1.23 : 3.23, -2.33, 0, cream);
      if (cafe && staff > 1) person(-0.52, -2.37, 0.67, orange);
      if (cafe) {
        person(-4.38, 1.96, pi / 2, cream, true);
        person(-2.39, 1.96, -pi / 2, 0x447d99, true);
        if (variant === 1 || variant === 3) person(2.79, 3.018, pi, orange, true);
        else person(3.58, 2.01, -pi / 2, orange, true);
        person(-4.38, -1.56, pi / 2, 0x788fa5, true);
      } else {
        person(-3.86, 0.59, pi / 2, orange);
        person(-1.25, -1.97, pi, cream);
      }
      person(0, 0, 0, 0xd89236, false, true);
    } else
      for (let i = 0; i < Math.min(4, staff); i++)
        person(
          variant % 2 && i >= 2 ? (i === 2 ? 0.45 : 2.36) : i % 2 ? 1.77 : -2.12,
          i < 2 ? (variant % 2 ? -0.91 : -0.71) : variant % 2 ? 2.32 : 2.36,
          pi,
          [orange, cream, 0x5386a2, 0x953c2b][i],
          true,
        );
  }
  if (reverse) {
    const root = new T.Group();
    for (const child of [...scene.children]) if (!child.isLight) root.add(child);
    root.scale.set(-1, 1, 1);
    root.rotation.y = pi / 2;
    scene.add(root);
  }
  return {
    scene,
    dispose() {
      sun.shadow.dispose();
      a.dispose();
    },
    count: people.length,
    tick(t, progress) {
      people.forEach(({ root, angle, walk }, i) => {
        if (walk) {
          const f = Math.min(1, progress * 2.65, (1 - progress) * 2.65);
          root.position.set(
            5.37 - f * (cafe ? 4.22 : 2.25),
            f < 1 ? 0.029 * Math.abs(Math.sin(t * 7)) : 0,
            0.41 - f * 0.84,
          );
          root.rotation.y = f === 1 ? pi : progress < 0.5 ? -1.76 : 1.38;
        } else root.rotation.y = angle + Math.sin(t * 1.43 + i * 4) * 0.124;
      });
    },
  };
}
