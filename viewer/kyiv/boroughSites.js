// Local metric coordinates from the 2019 atlas. Footprints are known, the
// elevations, seating bowls and decorative details are artistic approximations.
import * as T from '../vendor/three.module.min.js';
import { shared } from './panorama.js';

export const customSites = new Set([4870779, 14185807, 16841433, 41359006, 496332538]);
const tau = Math.PI * 2;
const chalk = 0xf9f4df;
const arenas = [
  [4484, -14769, 112, 114, -0.53, 'yankee'],
  [11291, -6698, 113, 130, 0.36, 'citi'],
  [11190, -5903, 69, 69, -0.22, 'ashe'],
];

export function districtLandmarks(cx, cz, span, group, props, height, uniforms) {
  const positions = [],
    colors = [],
    tint = new T.Color();
  const near = (x, z, extra = 160) => Math.max(Math.abs(x - cx), Math.abs(z - cz)) < span / 2 + extra;
  function triangle(a, b, c, paint) {
    positions.push(...a, ...b, ...c);
    tint.setHex(paint);
    for (let i = 0; i < 3; i++) colors.push(tint.r, tint.g, tint.b);
  }
  function quad(a, b, c, d, paint) {
    triangle(a, b, c, paint);
    triangle(a, c, d, paint);
  }
  function local(x, y, z, yaw) {
    const s = Math.sin(yaw),
      c = Math.cos(yaw);
    const pt = (u, v, w) => [x + u * c + w * s, y + v, z + w * c - u * s];
    const box = (u, v, w, l, h, d, color, a = 0, t = 0) =>
      props.box(...pt(u, v, w), l, h, d, color, yaw + a, t);
    function beam(a, b, r, paint) {
      const dx = b[0] - a[0],
        dy = b[1] - a[1],
        dz = b[2] - a[2];
      box(
        (a[0] + b[0]) / 2,
        (a[1] + b[1]) / 2,
        (a[2] + b[2]) / 2,
        Math.hypot(dx, dy, dz) + 0.13,
        r,
        r,
        paint,
        -Math.atan2(dz, dx),
        Math.atan2(dy, Math.hypot(dx, dz)),
      );
    }
    function disc(u, v, w, rx, rz, paint, from = 0, to = tau) {
      for (let j = 0; j < 64; j++) {
        const rim = (i) => pt(u + Math.cos(i) * rx, v, w + Math.sin(i) * rz);
        triangle(
          pt(u, v, w),
          rim(from + ((to - from) * j) / 64),
          rim(from + ((to - from) * (j + 1)) / 64),
          paint,
        );
      }
    }
    return { pt, box, beam, disc };
  }
  for (const [x, z, w, d, yaw, name] of arenas) {
    if (!near(x, z)) continue;
    let floor = height(x, z);
    for (let i = 0; i < 12; i++)
      floor = Math.max(
        floor,
        height(x + Math.cos((i * tau) / 12) * w * 0.82, z + Math.sin((i * tau) / 12) * d * 0.82),
      );
    const { pt, box, beam, disc } = local(x, floor + 0.35, z, yaw);
    const tennis = name === 'ashe',
      brick = name === 'citi';
    const seat = tennis ? 0x3069a2 : brick ? 0x326353 : 0x315285;
    const wall = brick ? 0xac6044 : 0xd0c7b6;
    const seg = 96;
    const rim = (i, r, y) => pt(Math.sin((i * tau) / seg) * w * r, y, Math.cos((i * tau) / seg) * d * r);
    function strip(i, r1, y1, r2, y2, paint) {
      quad(rim(i, r1, y1), rim(i + 1, r1, y1), rim(i + 1, r2, y2), rim(i, r2, y2), paint);
    }
    disc(0, 0, 0, w * 0.94, d * 0.94, tennis ? 0x4c8379 : 0x4a8c45);
    for (let i = 0; i < seg; i++) {
      const a = ((i + 0.5) * tau) / seg,
        high = tennis || Math.cos(a) > -0.44;
      const r0 = tennis ? 0.328 : 0.748,
        end = high ? 3 : 1;
      strip(i, r0, -0.35, r0, 2, 0x1e4553);
      strip(i, 1, -9, 1, high ? 27 : 10, wall);
      const ring = (level) => r0 + level * ((1 - r0) / 3);
      for (let tier = 0; tier < end; tier++) {
        const r = ring(tier),
          step = (ring(tier + 1) - r) / 8,
          base = 2 + tier * 9;
        for (let row = 0; row < 7; row++) {
          strip(
            i,
            r + step * row,
            base + row,
            r + step * (row + 1),
            base + row + 1,
            i % 6 === 0 ? 0xb5bbb9 : row % 2 ? seat : tennis ? 0x4f80ba : brick ? 0x285245 : 0x273f69,
          );
        }
        strip(i, r + 7 * step, base + 7, r + 8 * step, base + 7, 0xe2dac5);
        strip(i, r + 8 * step, base + 7, r + 8 * step, base + 9, i % 8 === 0 ? 0xef9d39 : 0x274254);
        strip(i, 1.005, base, 1.005, base + 4.75, i % 3 === 0 ? wall : 0x364c59);
        strip(i, 1.01, base + 4.75, 1.01, base + 5.7, 0xede6d6);
      }
      const top = high ? 29 : 11;
      strip(i, 1.01, top, 0.986, top, 0xf0ead9);
      if (!high) strip(i, ring(1), 11, 1, 10, 0x6b797b);
      else {
        strip(i, 1, top, tennis ? 0.57 : 0.895, top + 2.6, i % 4 === 0 ? 0xd7d5cb : 0xf5f2ea);
        if (i % 2 === 0)
          beam(
            [Math.sin(a) * w, top + 1, Math.cos(a) * d],
            [Math.sin(a) * w * 0.86, top + 4, Math.cos(a) * d * 0.86],
            0.7,
            0xc3c9c9,
          );
      }
      if (i % 3 === 0) {
        box(Math.sin(a) * w, top * 0.49, Math.cos(a) * d, 2.6, top, 3.5, wall, a);
        if (high && i % 12 === 0 && !tennis) {
          box(Math.sin(a) * w * 0.96, 34, Math.cos(a) * d * 0.96, 0.87, 9, 0.87, 0x758083);
          box(Math.sin(a) * w * 0.96, 39, Math.cos(a) * d * 0.96, 11, 3, 1.45, 0xeae8d5, a);
        }
      }
    }
    if (tennis) {
      box(0, 0.14, 0, 17, 0.22, 33, 0x2464a5);
      for (const u of [-5.49, -4.12, 4.12, 5.49]) box(u, 0.32, 0, 0.15, 0.09, 23.77, chalk);
      for (const v of [-11.9, -6.4, 6.4, 11.9]) box(0, 0.32, v, 10.97, 0.08, 0.15, chalk);
      box(0, 0.87, 0, 12.85, 1.1, 0.22, 0x172637);
      box(0, 1.46, 0, 13, 0.14, 0.28, chalk);
      for (const s of [-1, 1]) {
        box(0, 32, 42 * s, 87, 2.3, 13, 0xe9ebea);
        box(41 * s, 32, 0, 10, 2.3, 85, 0xe9ebea);
        for (let i = -4; i <= 4; i++) box(41 * s, 34, 9 * i, 14, 1, 1.5, 0xbac2c6);
      }
    } else {
      const home = d * 0.46;
      disc(0, 0.1, home, 49, 49, 0xbf794d, -Math.PI * 0.75, -Math.PI * 0.25);
      box(0, 0.22, home - 19.36, 24, 0.14, 24, 0x4f984e, Math.PI * 0.25);
      disc(0, 0.34, home - 18.4, 3.35, 3.35, 0xc88a60);
      for (const [u, v] of [
        [0, 0],
        [19.36, -19.36],
        [-19.36, -19.36],
        [0, -38.72],
      ]) {
        disc(u, 0.38, home + v, 2.72, 2.72, 0xc88a60);
        box(u, 0.46, home + v, 1, 0.13, 1, chalk, Math.PI * 0.25);
      }
      for (const sign of [-1, 1]) {
        beam([0, 0.61, home], [sign * 60, 0.61, home - 60], 0.35, chalk);
        box(60 * sign, 8, home - 60, 0.37, 16, 0.37, 0xefce42);
      }
      // Outfield video wall and two side scoreboards.
      box(0, 17, -d * 0.8, 49, 20, 3, 0x1c3044);
      box(0, 17, -d * 0.8 + 1.6, 43, 14, 0.38, 0x367695);
      for (let j = -3; j <= 3; j++) box(j * 5, 15, -d * 0.8 + 2, 3.2, 3, 0.55, 0xf2e6c0);
      for (let s of [-1, 1]) box(s * 38, 14, -d * 0.735, 16, 6, 2, 0x285670, -s * 0.45);
    }
  }
  // The surveyed fountain is already a water polygon in shore.bin.
  if (near(11357, -5514.5)) {
    const { pt, disc, beam } = local(11357, 0, -5514.5, 0);
    disc(0, 0.16, 0, 7.8, 7.8, 0x859298);
    for (let i = 0; i < 3; i++) {
      const a = (tau * i) / 3;
      beam([0, 6, 0], [7 * Math.cos(a), 0.2, 7 * Math.sin(a)], 1.71, 0xa7b4bc);
    }
    const tilt = 0.405,
      co = Math.cos(tilt),
      si = Math.sin(tilt);
    const tilted = (x, y, z) => [x * co - y * si, 23 + y * co + x * si, z];
    function globe(lon, lat, r = 18) {
      const a = ((lon + 29) * tau) / 360,
        b = (lat * tau) / 360;
      return tilted(r * Math.cos(b) * Math.sin(a), r * Math.sin(b), -r * Math.cos(b) * Math.cos(a));
    }
    for (let lat = -75; lat <= 75; lat += 15)
      for (let lon = 0; lon < 360; lon += 10) beam(globe(lon, lat), globe(lon + 10, lat), 0.29, 0xbfcad1);
    for (let lon = 0; lon < 360; lon += 15)
      for (let lat = -90; lat < 90; lat += 10) beam(globe(lon, lat), globe(lon, lat + 10), 0.28, 0xdce7ec);
    for (let i = 0; i < 3; i++) {
      function orbit(t) {
        const a = 1.65 * i,
          b = 0.47 + i * 0.24,
          x = 22 * Math.cos(t),
          z = 22 * Math.sin(t);
        return [
          x * Math.cos(a) - z * Math.sin(a) * Math.cos(b),
          23 + z * Math.sin(b),
          x * Math.sin(a) + z * Math.cos(a) * Math.cos(b),
        ];
      }
      for (let j = 0; j < 48; j++) beam(orbit((j * tau) / 48), orbit(((j + 1) * tau) / 48), 0.29, 0xeaece4);
    }
    // Approximate coastlines in degrees. Split long edges so the metal
    // panels follow the sphere instead of clipping through the meridians.
    function panel(a, b, c) {
      if (a.distanceToSquared(b) > 144 || b.distanceToSquared(c) > 144 || c.distanceToSquared(a) > 144) {
        const ab = a.clone().lerp(b, 0.5),
          bc = b.clone().lerp(c, 0.5),
          ca = c.clone().lerp(a, 0.5);
        panel(a, ab, ca);
        panel(b, bc, ab);
        panel(c, ca, bc);
        panel(ab, bc, ca);
        return;
      }
      const v = (q) => pt(...globe(q.x, q.y, 18.53));
      triangle(v(a), v(b), v(c), 0xb1bec6);
    }
    for (const outline of [
      [
        [-168, 65],
        [-152, 71],
        [-125, 68],
        [-93, 75],
        [-81, 62],
        [-62, 59],
        [-53, 48],
        [-75, 40],
        [-81, 25],
        [-89, 30],
        [-98, 24],
        [-88, 16],
        [-78, 9],
        [-85, 9],
        [-108, 21],
        [-121, 38],
        [-129, 52],
        [-142, 60],
        [-162, 55],
      ],
      [
        [-81, 8],
        [-67, 12],
        [-52, 4],
        [-35, -6],
        [-43, -22],
        [-55, -36],
        [-67, -55],
        [-74, -52],
        [-72, -22],
        [-81, -7],
      ],
      [
        [-52, 59],
        [-72, 78],
        [-33, 84],
        [-14, 77],
        [-27, 66],
      ],
      [
        [-17, 15],
        [-5, 36],
        [12, 37],
        [34, 31],
        [43, 12],
        [51, 11],
        [41, -1],
        [40, -17],
        [27, -34],
        [19, -34],
        [11, -14],
        [9, 3],
        [-7, 5],
      ],
      [
        [-10, 36],
        [-9, 44],
        [3, 48],
        [10, 56],
        [6, 61],
        [22, 71],
        [54, 68],
        [80, 74],
        [110, 73],
        [145, 71],
        [177, 66],
        [162, 53],
        [141, 54],
        [133, 40],
        [120, 30],
        [106, 20],
        [102, 7],
        [89, 22],
        [78, 8],
        [66, 24],
        [47, 29],
        [45, 13],
        [35, 30],
        [28, 39],
        [16, 43],
        [7, 44],
        [0, 38],
      ],
      [
        [112, -22],
        [131, -12],
        [139, -17],
        [145, -12],
        [154, -27],
        [148, -38],
        [126, -32],
        [115, -35],
      ],
      [
        [-9, 50],
        [-5, 59],
        [1, 53],
      ],
      [
        [130, 32],
        [142, 44],
        [142, 36],
      ],
      [
        [94, 4],
        [121, -6],
        [112, -9],
      ],
      [
        [44, -25],
        [50, -15],
        [47, -24],
      ],
    ]) {
      const ring = outline.map(([u, v]) => new T.Vector2(u, v));
      for (const [a, b, c] of T.ShapeUtils.triangulateShape(ring, [])) panel(ring[a], ring[b], ring[c]);
    }
    for (let i = 0; i < 48; i++) {
      const a = (i * tau) / 48,
        x = Math.cos(a),
        z = Math.sin(a);
      disc(x * 31, 0.14, z * 31, 1.48, 1.48, 0xadcad2);
      const h = i % 4 === 0 ? 5.7 : 3.42;
      for (const s of [-1, 1]) {
        beam([x * 31, 0.22, z * 31], [x * 30.5 + s * 0.28 * z, h, z * 30.5 - s * 0.28 * x], 0.24, 0xd3e7f1);
      }
    }
  }
  // 2019 outline 496332538, oriented along Washington Square North.
  if (near(-1474, -3830)) {
    const { box, pt } = local(-1474.25, height(-1474.25, -3830.15), -3830.15, -0.572);
    const stone = 0xeadfca,
      trim = 0xfff6df,
      grey = 0xc3b39c;
    for (const s of [-1, 1]) {
      box(s * 7.02, 5.18, 0, 5.3, 11.2, 6.35, stone);
      box(s * 7.02, 0.6, 0, 5.84, 1.8, 6.94, grey);
      box(s * 7.02, 1.73, 0, 5.65, 0.44, 6.84, trim);
      box(s * 7.02, 9.73, 0, 5.71, 0.58, 6.88, trim);
      for (const side of [-1, 1]) {
        for (const x of [5.25, 8.84]) {
          box(x * s, 5.86, side * 3.23, 0.64, 7.34, 0.44, 0xd6c9b3);
          box(x * s, 9.22, side * 3.35, 0.85, 0.46, 0.6, trim);
        }
        box(7 * s, 3.1, side * 3.42, 2.4, 2.6, 1.24, grey);
        box(7 * s, 4.43, side * 3.53, 2.64, 0.28, 1.49, trim);
        box(7 * s, 6.14, side * 3.6, 1.14, 3.2, 0.93, stone);
        box(7 * s, 8.04, side * 3.58, 0.72, 0.85, 0.78, trim);
      }
    }
    const arc = (i, r, z) => pt(Math.cos((i * Math.PI) / 24) * r, 10 + Math.sin((i * Math.PI) / 24) * r, z);
    for (let i = 0; i < 24; i++) {
      quad(arc(i, 4.37, 3.2), arc(i + 1, 4.37, 3.2), arc(i + 1, 4.37, -3.2), arc(i, 4.37, -3.2), grey);
      for (const side of [-1, 1]) {
        const upper = (j) => pt(4.37 * Math.cos((j * Math.PI) / 24), 15.1, side * 3.19);
        quad(arc(i, 4.37, side * 3.19), arc(i + 1, 4.37, side * 3.19), upper(i + 1), upper(i), stone);
        quad(
          arc(i, 4.37, side * 3.33),
          arc(i + 1, 4.37, side * 3.33),
          arc(i + 1, 4.97, side * 3.33),
          arc(i, 4.97, side * 3.33),
          i % 2 ? trim : 0xe0d3c3,
        );
      }
    }
    for (const s of [-1, 1]) box(s * 7, 12.8, 0, 5.31, 4.6, 6.38, stone);
    box(0, 17.92, 0, 19.38, 5.96, 6.41, stone);
    for (const y of [15.1, 17.2, 20.8]) box(0, y, 0, 20.08, 0.45, 7.17, trim);
    box(0, 21.19, 0, 19.47, 0.39, 6.43, grey);
    for (const s of [-1, 1]) {
      for (let i = -9; i <= 9; i++) box(i, 16.24, s * 3.28, 0.47, 0.98, 0.26, grey);
      for (const y of [18.1, 19.97]) box(0, y, s * 3.26, 13.2, 0.16, 0.23, trim);
    }
    const plaza = local(-1504.25, height(-1504.25, -3783.75) + 0.09, -3783.75, -0.572);
    for (let j = 0; j < 4; j++)
      plaza.disc(0, j * 0.13, 0, 11.3 - j * 0.68, 11.3 - j * 0.68, j % 2 ? 0xc3b8a9 : 0xd9ccb3);
    plaza.disc(0, 0.43, 0, 8.69, 8.69, 0x4a9394);
    for (let i = 0; i < 20; i++) {
      const a = (i * tau) / 20,
        c = Math.cos(a),
        s = Math.sin(a);
      const h = i % 2 ? 3.2 : 1.48;
      plaza.beam([0.3 * c, 0.4, 0.3 * s], [1.7 * c, h, 1.7 * s], 0.146, 0xe8eeee);
      plaza.beam([1.7 * c, h, 1.7 * s], [3.4 * c, 0.43, 3.4 * s], 0.097, 0xaed8e2);
      if (i % 5 === 0) continue;
      plaza.box(17 * c, 0.65, 17 * s, 3.51, 0.42, 0.93, 0x80583b, -a + Math.PI / 2);
      plaza.box(17.46 * c, 1.02, 17.46 * s, 3.51, 0.48, 0.23, 0x714932, -a + Math.PI / 2);
    }
  }
  if (near(898, 2545)) {
    const { box, beam } = local(898, height(898, 2545), 2545, -0.57);
    for (const s of [-1, 1]) {
      box(s * 8, 9, 0, 6, 18, 9, 0xd1c7b0);
      box(s * 8, 1.5, 0, 7.3, 3, 10.5, 0xa99983);
      box(s * 8, 13, 0, 7, 1.3, 10.2, 0xf6edda);
    }
    box(0, 18, 0, 24, 4, 10, 0xcebda8);
    box(0, 20, 0, 25, 0.65, 11, chalk);
    box(0, 21, 0, 8, 1.7, 5, 0x40615a);
    for (let i = 0; i < 10; i++) {
      const q = (j) => [5 * Math.cos((j * Math.PI) / 10), 12 + 5 * Math.sin((j * Math.PI) / 10), 0];
      beam(q(i), q(i + 1), 1.42, 0xf0e2d0);
    }
  }
  // The road surfaces, suspension systems and traffic share each centreline.
  const lanes = [];
  for (const [x, z, yaw, half, peak, level, run, width, kind] of [
    [-5510, 10033, 0.402, 649, 211, 74, 1330, 32, 'narrows'],
    [580, -1889, -0.379, 244, 102, 44, 887, 34, 'williamsburg'],
    [2310, -6573, -0.517, 244, 106, 45, 897, 29, 'queensboro'],
  ]) {
    if (!near(x, z, run * 0.83)) continue;
    const { box, pt, beam } = local(x, 0, z, yaw);
    const steel = kind === 'narrows' ? 0x91adbc : kind === 'williamsburg' ? 0x675e63 : 0xa18e74;
    const side = width / 2;
    const a = pt(-run, 0, 0),
      b = pt(run, 0, 0);
    const start = Math.max(4, height(a[0], a[2]) + 0.7),
      end = Math.max(4, height(b[0], b[2]) + 0.7);
    function y(u) {
      const f = Math.max(0, Math.abs(u) - half) / (run - half);
      return (
        level * (1 - f) +
        f * (u < 0 ? start : end) -
        4 * Math.pow(Math.min(1, Math.abs(u) / half), 2) * (1 - f)
      );
    }
    const road = [];
    const count = kind === 'narrows' ? 136 : 94;
    for (let i = 0; i <= count; i++) {
      const x0 = run * ((2 * i) / count - 1),
        x1 = x0 + (2 * run) / count;
      const h = y(x0),
        v = y(x1);
      road.push(pt(x0, h + 0.15, 0));
      if (i === count) break;
      const mid = (x0 + x1) * 0.5,
        k = (h + v) * 0.5,
        tilt = Math.atan2(v - h, x1 - x0),
        d = Math.hypot(x1 - x0, v - h);
      box(mid, k - 1.45, 0, d + 0.18, 2.84, width, 0x555865, 0, tilt);
      if (kind !== 'williamsburg') box(mid, k - 8, 0, d + 0.25, 1.54, width, 0x415469, 0, tilt);
      box(mid, k + 0.3, 0, d + 0.21, 0.68, 0.6, 0xbdbcb4, 0, tilt);
      for (const sign of [-1, 1]) {
        const off = sign * (side - 0.51);
        box(mid, k + 0.47, off, d + 0.19, 0.98, 0.68, steel, 0, tilt);
        box(mid, k + 0.02, off * 0.93, d + 0.16, 0.12, 0.25, 0xf4f1e5, 0, tilt);
        for (const lane of [0.33, 0.66]) box(mid, k + 0.04, off * lane, 4, 0.1, 0.21, 0xfff3c7, 0, tilt);
        if (i % 3 === 0) {
          box(x0, h + 3.76, off, 0.29, 8, 0.29, 0x65717d);
          box(x0, h + 7.83, off - sign, 0.83, 0.48, 2.7, 0xffedba);
        }
        if (kind !== 'williamsburg') {
          beam([x0, h - 2, off], [x1, v - 8, off], 0.83, steel);
          beam([x0, h - 8, off], [x1, v - 2, off], 0.83, steel);
        }
      }
      if (i % 5 === 0 && Math.abs(mid) > half + 25 && k > 11)
        box(mid, (k - 8) * 0.5, 0, 4, k - 8, side * 1.48, 0x818586);
    }
    lanes.push([road, width]);
    for (const u of [-half, half]) {
      box(u, 4, 0, 23, 10, width + 17, 0x77828b);
      for (const s of [-1, 1]) {
        const k = s * (side + 1);
        box(u, peak * 0.5, k, 10, peak, 6, steel);
        box(u, peak - 0.64, k, 11, 3, 7, 0xf4e7cc);
        box(u, peak + 1.5, k, 1.4, 1.5, 1.4, 0xfe4c24);
        if (kind !== 'narrows') {
          for (let j = 0; j < 4; j++)
            beam([u, level + 7 + j * 11, k], [u, level + 18 + j * 11, -k], 1.5, steel);
        }
      }
      for (const m of [0.22, 0.74, 0.945]) box(u, peak * m, 0, 7, 4.2, width + 4, steel);
    }
    for (const s of [-1, 1]) {
      const off = s * (side - 0.47);
      if (kind === 'queensboro') {
        const top = (x) => y(x) + 9 + 52 * Math.max(0, 1 - Math.abs(Math.abs(x) - half) / 258);
        for (let i = -32; i < 32; i++) {
          const u = 18 * i,
            v = u + 18;
          beam([u, top(u), off], [v, top(v), off], 2.4, steel);
          beam([u, top(u), off], [u, y(u), off], 1.25, steel);
          beam([u, i % 2 ? top(u) : y(u), off], [v, i % 2 ? y(v) : top(v), off], 1.3, steel);
        }
      } else {
        const support = kind === 'narrows' ? 1.84 : 2.29;
        const cable = (u) =>
          level +
          6 +
          (peak - level - 6) *
            Math.pow(Math.abs(u) < half ? u / half : (support - Math.abs(u) / half) / (support - 1), 2);
        const n = kind === 'narrows' ? 58 : 39;
        for (let i = -n; i < n; i++) {
          const u = (i * support * half) / n,
            v = ((i + 1) * support * half) / n;
          beam([u, cable(u), off], [v, cable(v), off], kind === 'narrows' ? 2.05 : 1.57, 0xc0c4b9);
          beam([u, y(u), off], [u, cable(u), off], 0.64, steel);
          if (kind === 'williamsburg') {
            beam([u, y(u) + 6, off], [v, y(v) + 6, off], 1.3, steel);
            beam([u, y(u), off], [v, y(v) + 6, off], 1.14, steel);
          }
        }
      }
    }
  }
  if (positions.length) {
    const geo = new T.BufferGeometry();
    geo.setAttribute('position', new T.Float32BufferAttribute(positions, 3));
    geo.setAttribute('color', new T.Float32BufferAttribute(colors, 3));
    const mat = new T.ShaderMaterial({
      uniforms,
      side: T.DoubleSide,
      vertexColors: true,
      vertexShader: `varying vec3 world,paint;void main(){world=position;paint=color;gl_Position=projectionMatrix*viewMatrix*vec4(world,1.);}`,
      fragmentShader:
        shared +
        `
        varying vec3 paint;
        void main(){
          vec3 n=normalize(cross(dFdx(world),dFdy(world)));
          vec3 c=sqrt(paint);
          vec3 day=c*(vec3(.58,.64,.72)+max(0.,dot(n,sunlight))*.66)*(1.-sunShade(n)*.36);
          vec3 dark=c*vec3(.68,.76,.88)+ambientGlow(coord(world.xz));
          gl_FragColor=vec4(air(mix(day,dark,night)),1.);
        }`,
    });
    group.add(new T.Mesh(geo, mat));
  }
  return lanes;
}

// The 2019 extract is almost empty on Roosevelt Island. A local sketch
// along the surveyed bank, with the bridge crossing at u ≈ 235 metres.
// Keep the additions separate from the indexed source rows.
export function roosevelt(cx, cz, span) {
  if (Math.max(Math.abs(cx - 2480), Math.abs(cz + 7260)) > span * 0.5 + 1450) return null;
  const b = [],
    r = [],
    a = [];
  const pt = (u, v) => [Math.round(20200 + 5 * u + 8.66 * v), Math.round(-64700 - 8.66 * u + 5 * v)];
  const rect = (u, v, l, w) => [
    ...pt(u - l / 2, v - w / 2),
    ...pt(u + l / 2, v - w / 2),
    ...pt(u + l / 2, v + w / 2),
    ...pt(u - l / 2, v + w / 2),
  ];
  function home(u, v, l, w, h) {
    b.push([900000 + 73 * b.length, 'yes', 0, h * 10, '', 'flat', '', rect(u, v, l, w)]);
  }
  function link(path, w = 4) {
    r.push([w > 6 ? 'residential' : 'footway', w * 10, 0, '', path.flatMap(([u, v]) => pt(u, v)), 0]);
  }
  a.push(['park', rect(-580, -109, 230, 39)], ['plaza', rect(-667, -123, 45, 34)]);
  link([
    [-710, -125],
    [-490, -86],
    [-335, -62],
    [-100, -32],
    [155, 1],
  ]);
  link(
    [
      [-407, -101],
      [-126, -71],
      [95, -46],
      [310, -9],
      [470, -3],
      [745, 29],
      [910, 42],
      [1210, 73],
      [1490, 82],
      [1820, 96],
      [2050, 123],
      [2180, 140],
    ],
    10,
  );
  // Campus and The House, then Southtown and Main Street.
  home(-261, -28, 77, 45, 23);
  home(-159, -16, 81, 42, 30);
  home(-47, -5, 82, 27, 84);
  home(29, -4, 46, 34, 21);
  home(87, -9, 45, 24, 16);
  for (const [u, v, h] of [
    [394, -62, 56],
    [491, -53, 52],
    [580, -43, 63],
    [669, -32, 57],
    [433, 51, 55],
    [533, 62, 68],
    [633, 70, 50],
  ]) {
    home(u, v, 67, 29, h);
  }
  for (const [u, v] of [
    [775, 30],
    [952, 41],
    [1131, 57],
    [1310, 76],
    [1489, 81],
    [1668, 88],
  ]) {
    for (const sign of [-1, 1]) {
      home(u, v + sign * 34, 119, 21, 32 + ((u * 7) % 20));
      home(u - 48, v + sign * 58, 23, 27, 35);
      home(u + 48, v + sign * 58, 23, 27, 41);
    }
    link([
      [u + 77, v - 72],
      [u + 77, v + 77],
    ]);
  }
  home(1800, 46, 119, 52, 21);
  home(1932, 74, 103, 27, 49);
  home(1980, 168, 38, 68, 48);
  home(2053, 181, 98, 26, 45);
  a.push(['sport', rect(2140, 106, 90, 51)]);
  return { b, r, a };
}
