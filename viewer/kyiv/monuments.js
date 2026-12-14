import { shared } from './panorama.js';
import { crossings } from './river.js';
import { windows } from './windows.js';
import * as T from '../vendor/three.module.min.js';
import { city, profile } from './cities.js';
import { dark } from './architecture.js';

const pi = Math.PI,
  stone = 0xe1cba1,
  brass = 0xe3a543,
  iron = 0x364150,
  glass = 0x344859;
const round = new T.CylinderGeometry(1, 1, 1, 32),
  point = new T.ConeGeometry(1, 1, 24),
  ball = new T.SphereGeometry(1, 32, 16),
  hip = new T.ConeGeometry(Math.SQRT1_2, 1, 4).rotateY(pi / 4);

// A local wash of light on the main landmark. Evaluate against the ground
// anchor, so the pattern stays put while the player orbits the building.
function architecturalLight(height) {
  const mat = new T.MeshLambertMaterial();
  const { x, z } = profile;
  const base = height(x, z);
  const mastBase = city === 'tbilisi' ? height(-1871.53, 4003.33) : base;
  const crownStart = {
    prague: 38,
    london: 56,
    warsaw: 118,
    istanbul: 35,
    lviv: 36,
    berlin: 178,
    newyork: 255,
    tbilisi: 19,
  }[city];
  mat.onBeforeCompile = (shader) => {
    shader.uniforms.nightfall = dark;
    shader.uniforms.sill = { value: new T.Vector4(x, base, z, crownStart) };
    shader.uniforms.towerBase = { value: mastBase };
    shader.vertexShader =
      'varying vec3 site;\n' +
      shader.vertexShader.replace(
        '#include <project_vertex>',
        `#include <project_vertex>
        site=(modelMatrix*instanceMatrix*vec4(transformed,1.)).xyz;`,
      );
    shader.fragmentShader =
      'uniform float nightfall,towerBase;uniform vec4 sill;varying vec3 site;\n' +
      shader.fragmentShader.replace(
        '#include <opaque_fragment>',
        `
      if(nightfall>.01){
        vec3 relative=site-sill.xyz;
        vec3 N=inverseTransformDirection(normal,viewMatrix);
        float incidence=.37+.63*abs(dot(N,vec3(.78,-.51,.36)));
        float high=smoothstep(.59,1.,relative.y/sill.w);
        float phase=dot(relative.xz,vec2(.913,.775));
        float shafts=pow(.5+.5*cos(phase*.84),3.);
        float spread=mix(.39+.39*shafts,.92,high);
        vec3 warm=mix(vec3(1.,.51,.157),vec3(1.,.76,.46),high);
        vec3 fill=diffuseColor.rgb*warm*incidence*spread;
        ${
          city === 'tbilisi'
            ? `
        if(distance(site.xz,vec2(-1871.53,4003.33))<65.){
          float h=site.y-towerBase;
          float wash=.49+.42*pow(.5+.5*cos((h-7.)*.177),2.);
          vec3 led=mix(vec3(.106,.39,1.),vec3(1.,.60,.285),smoothstep(65.,103.,h));
          led=mix(led,vec3(.27,.64,1.),smoothstep(131.,184.,h));
          float steel=smoothstep(.067,.24,diffuseColor.r);
          fill=steel*led*wash*(.61+.66*incidence)*smoothstep(1.,12.,h);
          fill=mix(fill,vec3(1.,.148,.032)*wash,step(212.,h)*step(diffuseColor.g,.11));
        }`
            : ''
        }
        outgoingLight+=fill*nightfall;
      }
      #include <opaque_fragment>`,
      );
  };
  return mat;
}

// Architectural dimensions in metres. Instances share materials with the streets.
export function cityMonument(batches, height, lit) {
  const { frame, add, B, C, done } = batches(architecturalLight(height));
  const { x, z } = profile;
  const angle = { newyork: -0.505, london: 0.2, warsaw: 0.32, prague: 0.24, lviv: -0.16 }[city] || 0;
  frame(x, height(x, z), z, angle);
  const drum = (y, r, h, c, m) => add(round, 0, y, 0, r, h, r, c, m);
  const cap = (y, r, h, c) => add(point, 0, y, 0, r, h, r, c);
  const band = (y, w, h, c, d = w, m) => B(0, y, 0, w, h, d, c, m);
  function faces(w, d, draw) {
    for (let k = 0; k < 4; k++) {
      const s = k % 2 ? d : w,
        l = k % 2 ? w : d;
      draw(s, (u, y, t, a, b, e, c, m, rot = 0) =>
        B(
          ...[
            [u, y, l / 2 + t],
            [l / 2 + t, y, -u],
            [-u, y, -l / 2 - t],
            [-l / 2 - t, y, u],
          ][k],
          a,
          b,
          e,
          c,
          m,
          (k * pi) / 2,
          0,
          rot,
        ),
      );
    }
  }
  function clock(y, w, r, white = true) {
    for (let k = 0; k < 4; k++) {
      const a = (k * pi) / 2;
      for (const [t, size, c] of [
        [0.31, 1.12, brass],
        [0.4, 1.06, iron],
        [0.49, 1, white ? 0xffefd3 : 0x162532],
      ]) {
        add(
          round,
          Math.sin(a) * (w * 0.5 + t),
          y,
          Math.cos(a) * (w * 0.5 + t),
          r * size,
          0.12,
          r * size,
          c,
          t === 0.49 ? lit : undefined,
          a,
          pi / 2,
        );
      }
    }
    faces(w, w, (_, b) => {
      const ink = white ? 0x182437 : 0xffcf60;
      for (let i = 0; i < 60; i++) {
        let a = (i * pi) / 30;
        b(
          0.85 * r * Math.sin(a),
          y + 0.85 * r * Math.cos(a),
          0.57,
          0.029 * r,
          i % 5 ? 0.065 * r : 0.236 * r,
          0.04,
          ink,
          lit,
          -a,
        );
      }
      for (const [a, s] of [
        [0.97, 0.56],
        [-1.05, 0.8],
      ])
        b(
          (Math.sin(a) * r * s) / 2,
          y + (Math.cos(a) * r * s) / 2,
          0.6,
          0.071 * r,
          s * r,
          0.09,
          ink,
          lit,
          -a,
        );
    });
  }
  function tier(low, hi, w, d, spacing, c) {
    const h = hi - low,
      y = (hi + low) / 2;
    band(y, w, h, c, d);
    faces(w, d, (s, b) => {
      const n = Math.floor(s / spacing);
      for (let i = 1; i < n; i++) {
        const u = (i / n - 0.5) * s;
        b(u, y, 0.04, spacing * 0.57, h - 1, 0.22, glass);
        b(u + spacing * 0.38, y, 0.22, spacing * 0.18, h + 0.3, 0.77, c);
      }
      for (let v = low + 3; v < hi; v += 3.85) b(0, v, 0.18, s - 0.9, 0.68, 0.12, c);
    });
    band(hi, w + 0.9, 0.65, stone, d + 0.9);
  }
  if (city === 'newyork') {
    for (const p of [
      [0, 20, 129, 58],
      [20, 53, 114, 55],
      [53, 72, 90, 50],
      [72, 92, 75, 45],
      [92, 265, 58, 39],
      [265, 290, 51, 35],
      [290, 316, 41, 28],
    ])
      tier(...p, 3.12, 0xd2bfa5);
    for (const s of [-1, 1]) {
      B(0, 177, s * 21, 26, 176, 5, stone);
      for (let i = -4; i <= 4; i++) B(i * 2.7, 178, s * 23.52, 1.55, 171, 0.24, glass);
    }
    for (const [y, w, h, d, c] of [
      [269, 54, 4, 38, 0x83c6ff],
      [294, 45, 4, 32, 0xffbc70],
      [317, 40, 5, 27, 0xffe6b4],
      [324, 31, 9, 23, 0xfff5d7],
    ])
      band(y, w, h, c, d, lit);
    for (const [y, r, h, c] of [
      [333, 11, 11, stone],
      [349, 6, 26, 0xd4e6ef],
      [366, 8, 9, glass],
      [374, 7, 7, stone],
      [389, 3, 24, iron],
      [419, 1.2, 48, 0xbecbdb],
    ])
      drum(y, r, h, c);
    for (let i = 0; i < 8; i++) {
      const a = (i * pi) / 4;
      B(6 * Math.cos(a), 350, 6 * Math.sin(a), 1.7, 34, 1.7, 0xffdeb1, lit);
    }
    for (let i = 0; i < 5; i++) drum(402 + i * 9, 1.38, 4, 0xf04830, lit);
    drum(443, 1.8, 2, 0xff553e, lit);
    const group = done();
    group.add(manhattan(batches, lit, height));
    return group;
  }
  if (city === 'warsaw') {
    tier(0, 26, 150, 106, 5, stone);
    for (const a of [-1, 1])
      for (const b of [-1, 1]) {
        B(a * 61, 19, b * 41, 28, 38, 24, 0xd2b997);
        for (let i = 0; i < 5; i++) B(a * 61 + i * 4 - 8, 20, b * 53.1, 2, 30, 0.4, glass);
        B(a * 61, 38, b * 41, 30, 2, 26, stone);
        for (const k of [-1, 1]) add(point, a * 61 + k * 11, 44, b * 52, 1.3, 11, 1.3, stone);
      }
    for (const p of [
      [26, 44, 83, 76],
      [44, 60, 60, 58],
      [60, 122, 44, 43],
      [122, 140, 35, 34],
      [140, 151, 26, 26],
    ])
      tier(...p, 4, 0xd6c6ac);
    for (const y of [60, 122, 140])
      for (const a of [-1, 1])
        for (const b of [-1, 1]) {
          const u = y === 60 ? 27 : y === 122 ? 20 : 16;
          B(a * u, y + 3, b * u, 4, 10, 4, stone);
          add(point, a * u, y + 11, b * u, 2, 9, 2, brass);
        }
    band(161, 19, 20, stone);
    clock(162, 19, 4.2);
    band(171, 21, 1, stone);
    add(hip, 0, 180, 0, 20, 18, 20, 0x738b85);
    drum(194, 3, 26, stone);
    drum(219, 1, 36, iron);
  } else if (city === 'berlin') {
    add(new T.CylinderGeometry(5, 16, 211, 40), 0, 105.5, 0, 1, 1, 1, 0xdcd8cb);
    for (const y of [23, 31, 177, 184, 189]) drum(y, y > 100 ? 9 : 17, 2, iron);
    add(ball, 0, 207, 0, 16, 16, 16, 0xc9d6df);
    for (let i = -6; i <= 6; i++)
      drum(207 + i * 2, Math.sqrt(256 - i * i * 4) + 0.23, 1.1, Math.abs(i) < 2 ? glass : 0xe8ebea);
    drum(207, 16.6, 0.53, 0xffb461, lit);
    drum(236, 4, 34, 0xf5e9cc);
    for (let i = 0; i < 16; i++) drum(253 + i * 7.13, 3.35 - i * 0.184, 7.15, i % 2 ? 0xdf422b : 0xfff5e5);
    drum(368, 0.98, 1.4, 0xf64535, lit);
  } else if (city === 'istanbul') {
    drum(23, 8.23, 46, 0xceb697);
    for (let i = 0; i < 24; i++) {
      const a = (i * pi) / 12;
      for (const y of [14, 24, 33, 42, 48]) {
        if (y < 40 && i % 2) continue;
        const r = y === 48 ? 8.97 : 8.26;
        B(Math.sin(a) * r, y, Math.cos(a) * r, 1.04, 2.74, 0.24, iron, undefined, a);
      }
      C(9.3 * Math.sin(a), 45, 9.3 * Math.cos(a), 0.13, 1.9, iron);
    }
    drum(48, 8.9, 5, stone);
    for (const y of [10, 21, 30, 39, 44, 50]) drum(y, y < 40 ? 8.45 : 9.75, 0.56, 0xe4d0ae);
    cap(58, 10, 16, 0x475760);
    drum(66, 0.17, 3, brass);
  } else if (city === 'tbilisi') {
    mtatsminda({ frame, B, C }, height, lit);
    frame(x, height(x, z), z, angle);
    for (let i = 0; i < 5; i++) drum(0.26 + i * 0.53, 6 - i * 0.72, 0.54, stone);
    drum(13, 1.04, 21, 0xe7ddca);
    for (let y of [3, 4, 22, 23, 24]) drum(y, 1.6, 0.54, brass);
    add(ball, 0, 26, 0, 2.3, 0.85, 0.79, brass);
    add(ball, 0, 27.6, 0, 0.66, 1.34, 0.58, brass);
    add(ball, 0, 29.14, 0, 0.51, 0.62, 0.5, brass);
    add(ball, 1.94, 27, 0, 0.53, 1.26, 0.51, brass, undefined, 0, 0, -0.31);
    for (let a of [-1, 1])
      for (let b of [-1, 1]) B(1.4 * a, 25, 0.47 * b, 0.28, 2.1, 0.25, brass, undefined, 0, 0, a * 0.43);
    B(1, 27, 0.83, 0.13, 7, 0.13, brass, undefined, 0, 0, 0.54);
  } else {
    const big = city === 'london',
      cz = city === 'prague',
      w = big ? 12 : cz ? 11.9 : 9.5,
      h = big ? 70 : cz ? 44 : 56,
      c = big ? 0xd7ae75 : cz ? 0xbd9776 : 0xf0dcbc;
    band(h / 2, w, h, c);
    faces(w, w, (_, b) => {
      for (let i = -2; i <= 2; i++) {
        for (let y = big ? 4 : 18; y < h - 15; y += 6)
          b((i * w) / 6, y, 0.03, big ? 0.63 : 0.84, 3.8, 0.18, glass);
        if (big) b(((i + 0.5) * w) / 6, (h - 13) / 2, 0.15, 0.48, h - 13, 0.5, stone);
      }
    });
    for (let i = 0; i <= 6; i++) band(h - 14 - (i * (h - 14)) / 6, w + 0.44, 0.48, stone);
    clock(h - 7, w, w * 0.304, big);
    for (let k = 0; k < 4; k++) band(h - 1 + k * 0.53, w + k * 0.58, 0.56, k % 2 ? c : stone);
    if (cz) clock(11, w, 2.33, false);
    if (big || cz) {
      const roof = 0x374454;
      add(hip, 0, h + 11, 0, w + 2, 20, w + 2, roof);
      for (let a of [-1, 1])
        for (let b of [-1, 1]) {
          C(a * w * 0.51, h + 2, b * w * 0.51, 0.81, 7, c);
          add(point, a * w * 0.51, h + 8, b * w * 0.51, 1.14, 8, 1.14, roof);
          C(a * w * 0.51, h + 12, b * w * 0.51, 0.09, 3, brass);
        }
      band(h + 13, 4.6, 5, brass);
      band(h + 13, 4.67, 3.5, roof);
      cap(h + 20, 3.42, 11, roof);
      drum(h + 25, 0.14, 3, brass);
    } else {
      band(h + 2, w + 1, 1.4, iron);
      drum(h + 5, 3, 6, stone);
      cap(h + 10, 4, 5, 0x5b766d);
      drum(h + 14, 0.1, 8, brass);
      B(1, h + 16, 0, 2, 1.2, 0.11, 0x2273c9);
      B(1, h + 15, 0, 2, 1, 0.11, 0xffdd45);
    }
  }
  return done();
}

// Anchor coordinates use the same local metric grid as the 2019 NYC extract.
// The square podium changes to a rotated square at the crown through eight facets.
function manhattan(batches, lit, height) {
  const { frame, B, C, done } = batches();
  const x = -2832,
    z = -1803,
    y = height(x, z);
  frame(x, y, z, 0.33);
  B(0, 30, 0, 63, 60, 63, 0x537891);
  for (let j = 0; j < 10; j++) B(0, 8 + j * 5, 0, 64, 1, 64, 0xacc4c6);
  const positions = [];
  const base = [
      [-32, 60, 32],
      [32, 60, 32],
      [32, 60, -32],
      [-32, 60, -32],
    ],
    top = [
      [0, 417, 31],
      [31, 417, 0],
      [0, 417, -31],
      [-31, 417, 0],
    ];
  for (let i = 0; i < 4; i++) {
    const j = (i + 1) % 4;
    positions.push(...base[i], ...base[j], ...top[i], ...top[i], ...base[j], ...top[j]);
  }
  const geo = new T.BufferGeometry();
  geo.setAttribute('position', new T.Float32BufferAttribute(positions, 3));
  const prism = new T.Mesh(
    geo,
    new T.ShaderMaterial({
      uniforms: { dark, offices: { value: windows } },
      vertexShader: `varying vec3 point,world;void main(){
        point=position;
        world=(modelMatrix*vec4(position,1.)).xyz;
        gl_Position=projectionMatrix*modelViewMatrix*vec4(position,1.);
      }`,
      fragmentShader: `#ifdef AERIAL
   ${shared}
   #endif
   varying vec3 point;uniform float dark;uniform sampler2D offices;
   void main(){
    vec3 n=normalize(cross(dFdx(point),dFdy(point)));
    float k=dot(n,normalize(vec3(.8,.4,.5)));
    float up=point.y/417.;
    float shine=smoothstep(.54,.98,up);
    vec4 suite=texture2D(offices,vec2(point.x+point.z,point.y)/vec2(255.,310.));
    vec3 c=mix(vec3(.055,.15,.27),vec3(.46,.71,.88),up)*(.84+.43*k+1.48*n.y);
    c+=vec3(.51,.299,.173)*shine*max(0.,k);
    c*=.88+.12*suite.b;
    vec3 evening=vec3(.018,.075,.161)+vec3(.55,.812,1.)*suite.r*(.68+up*.42)+shine*vec3(.09,.174,.253);
    c=mix(c,evening,dark);
    #ifdef AERIAL
     c=air(c);
    #endif
    gl_FragColor=vec4(c,1.);
   }`,
    }),
  );
  prism.rotation.y = 0.33;
  prism.position.set(x, y, z);
  C(0, 420, 0, 20, 6, 0xa2d2e9);
  C(0, 424, 0, 18, 2, 0xd5faff, lit);
  for (let a = 0; a < 8; a++)
    C(16 * Math.cos((a * pi) / 4), 431, 16 * Math.sin((a * pi) / 4), 0.68, 14, iron);
  C(0, 472, 0, 2.6, 92, 0xe0eff3, lit);
  C(0, 529, 0, 1, 24, 0xd1e4ec, lit);
  for (let i = 0; i < 5; i++) C(0, 449 + i * 18, 2, 1.35, 9, 0x67b3ff, lit);
  C(0, 541, 0, 1.8, 2.4, 0xff4537, lit);
  // Late nineteenth and early twentieth century crowns. Heights and
  // offsets follow apex vertices in the city mesh, preserving its setbacks.
  for (const [cx, cz, dx, dz, top, tint] of [
    [-2540, -1137, 4.9, 5.7, 275.7, 0x4b917b],
    [-2370, -1077, 1.5, 4.6, 260.6, 0xd1c8a7],
    [-2420, -1741, 11.8, 7.8, 248.7, 0x60a292],
  ]) {
    frame(cx + dx, height(cx, cz) + top, cz + dz);
    C(0, -1.7, 0, 0.58, 5.4, tint);
    C(0, 1.12, 0, 0.39, 0.85, 0xff9c63, lit);
    if (cx === -2370)
      for (let j = 0; j < 8; j++)
        C(2.4 * Math.cos((j * Math.PI) / 4), -11, 2.4 * Math.sin((j * Math.PI) / 4), 0.36, 9.8, tint);
  }
  // Memorial pools and the ribbed white wings of the transit hall.
  for (const [cx, cz] of [
    [-2850, -1639],
    [-2824, -1516],
  ]) {
    frame(cx, height(cx, cz) + 0.48, cz, 0.16);
    B(0, -0.43, 0, 65, 1, 65, 0xb8b4a9);
    B(0, 0.15, 0, 57, 0.28, 57, 0x326975);
    B(0, 0.32, 0, 22, 0.13, 22, 0x162e39);
    for (const side of [-1, 1]) {
      B(side * 29, 0.55, 0, 1.4, 0.91, 59, 0x343a40);
      B(0, 0.55, side * 29, 59, 0.91, 1.4, 0x343a40);
    }
  }
  frame(-2685, height(-2685, -1648), -1648, 0.16);
  for (let j = -19; j <= 19; j++) {
    const f = Math.sqrt(1 - (j / 20) ** 2);
    for (const side of [-1, 1]) {
      B(2.61 * j, 10 * f, side * 9 * f, 1.1, 27 * f, 1.25, 0xffffff, undefined, 0, -side * 0.724);
      B(2.61 * j, 27 * f, side * 15 * f, 1.04, 36 * f, 1.02, 0xffffff, undefined, 0, side * 0.94);
    }
  }
  // Main span, approaches and parabolic suspension cables over the East River.
  for (const [u, v, yaw, span, peak, c] of crossings) {
    frame(u, 0, v, yaw);
    const r = span * 0.5;
    const deckColor = 0x626972;
    function deck(x, y, length, tilt) {
      const strip = (z, above, h, w, color) => {
        B(
          x - Math.sin(tilt) * above,
          y + Math.cos(tilt) * above,
          z,
          length,
          h,
          w,
          color,
          undefined,
          0,
          0,
          tilt,
        );
      };
      if (peak === 102) {
        strip(0, -8, 1.4, 26, 0x425975);
        for (const side of [-1, 1]) strip(side * 9, -6.8, 0.45, 4, 0x283342);
      }
      strip(0, 0, 4.4, 27, deckColor);
      strip(0, 2.46, 0.75, 2.85, 0xb1aaa0);
      for (const side of [-1, 1]) {
        strip(13.1 * side, 2.83, 1.38, 0.73, 0xa0a09a);
        strip(11.69 * side, 2.27, 0.15, 0.32, 0xe2dbbd);
        strip(1.94 * side, 2.27, 0.15, 0.3, 0xf2bd63);
        for (const lane of [5.11, 8.45]) strip(lane * side, 2.26, 0.14, 0.21, 0xe6e7df);
      }
    }
    deck(0, 40, span * 2.08, 0);
    if (peak === 102) {
      // Manhattan Bridge lower rail deck and the steel side trusses.

      for (const side of [-1, 1]) {
        for (let i = -38; i < 38; i++)
          B((i + 0.5) * 12, 36, side * 12.6, 14.2, 0.84, 0.75, c, undefined, 0, 0, i % 2 ? 0.52 : -0.52);
      }
    }
    for (let s of [-1, 1]) {
      const p = r * s;
      // Sloped approaches carry the deck down to the road elevation.
      const start = span * 1.04;
      const run = peak === 84 ? (s > 0 ? 282 : 300) : 380;
      const end = start + run;
      const px = u + s * end * Math.cos(yaw),
        pz = v - s * end * Math.sin(yaw);
      const landing = Math.min(37, height(px, pz) - 2.22);
      deck(
        s * (start + run * 0.5),
        (40 + landing) * 0.5,
        Math.hypot(run, 40 - landing),
        s * Math.atan2(landing - 40, run),
      );
      for (let k = 0; k < 6; k++) {
        const h = 40 - ((40 - landing) * k) / 6;
        const column = peak === 102 ? h - 8 : h;
        if (column > 0) B(s * (start + (k * run) / 6), column * 0.5 - 1, 0, 5, column, 24, c);
      }
      for (let t of [-1, 1]) {
        B(p, peak * 0.5, t * 13, 14, peak, 5, c);
        B(p, peak - 1, t * 13, 16, 3, 6, c);
        C(p, peak + 1, t * 13, 1.15, 2, 0xff8e59, lit);
      }
      B(p, peak - 6, 0, 14, 8, 31, c);
      B(p, peak === 102 ? 16 : 21, 0, 17, peak === 102 ? 32 : 42, 33, c);
      if (peak === 84) {
        B(p, peak * 0.5, 0, 14, peak, 3.2, c);
        // Twin pointed stone arches and projecting cornices.
        for (const side of [-1, 1]) {
          for (let i = 0; i < 10; i++) {
            const y = 62 + i * 1.65,
              w = 0.45 + 4.65 * (i / 9) ** 1.65;
            B(p, y, side * (1.4 + w * 0.5), 14, 1.75, w, c);
            B(p, y, side * (10.65 - w * 0.5), 14, 1.75, w, c);
          }
          for (const y of [31, 46, 78, 82]) B(p, y, side * 12.4, 16, 1.5, 6.5, 0xd1b898);
          B(p, 81, side * 6, 15, 6, 11, c);
          for (let i = 0; i < 5; i++) B(p, 83.7, side * (2 + 2 * i), 15, 1.35, 0.84, 0xe0c5a2);
        }
      } else {
        for (let i = 0; i < 5; i++)
          for (const sign of [-1, 1]) B(p, 54 + i * 9, 0, 2, 1.2, 25, c, undefined, 0, sign * 0.345);
      }
      for (let i = -32; i <= 32; i++) {
        let a = (i * r) / 16;
        const cable = (t) => 47 + (peak - 47) * (Math.abs(t) <= r ? t / r : 2 - Math.abs(t) / r) ** 2;
        const h = cable(a);
        B(a, (40 + h) / 2, s * 12, 0.71, h - 40, 0.71, c);
        if (i < 32) {
          const d = r / 16,
            dy = cable(a + d) - h;
          B(
            a + d / 2,
            h + dy / 2,
            s * 12,
            Math.hypot(d, dy) + 0.2,
            1.14,
            1.14,
            peak === 84 ? 0xffd2a1 : 0xb5d6ee,
            lit,
            0,
            0,
            Math.atan2(dy, d),
          );
        }
        if (i % 2 === 0) C(a, 44, s * 13, 0.92, 1.5, 0xffcb6d, lit);
      }
    }
  }
  const result = done();
  result.add(prism);
  return result;
}

// The mapped Mtatsminda tower has a triangular footprint. Build its open
// frame at the three mapped feet instead of extruding a solid 274.5 m prism.
export function mtatsminda({ frame, B, C }, height, lit) {
  const x = -1871.53,
    z = 4003.33,
    base = height(x, z);
  frame(x, base, z);
  const feet = [
    [-1889.8, 3973.5],
    [-1889.1, 4032.1],
    [-1835.7, 4004.4],
  ].map(([u, v]) => [u - x, height(u, v) - base, v - z]);
  const red = 0xb74636,
    ivory = 0xe8e3cf,
    steel = 0x727d88;
  function beam(a, b, d, c, m) {
    const dx = b[0] - a[0],
      dy = b[1] - a[1],
      dz = b[2] - a[2];
    const len = Math.hypot(dx, dy, dz);
    B(
      (a[0] + b[0]) * 0.5,
      (a[1] + b[1]) * 0.5,
      (a[2] + b[2]) * 0.5,
      len,
      d,
      d,
      c,
      m,
      Math.atan2(-dz, dx),
      0,
      Math.atan2(dy, Math.hypot(dx, dz)),
    );
  }
  for (const [u, y, v] of feet) B(u, y - 0.4, v, 6.5, 6, 6.5, 0xa4a196);
  let prev = feet;
  for (let i = 1; i <= 24; i++) {
    const y = i <= 10 ? i * 10 : 100 + (i - 10) * 8;
    const radius = i <= 10 ? 34.5 - 2.74 * i : 7.1 - (i - 10) * 0.39;
    const next = feet.map(([u, _, v]) => [(u * radius) / 34.5, y, (v * radius) / 34.5]);
    const color = Math.floor((i - 1) / 3) % 2 ? red : ivory;
    for (let k = 0; k < 3; k++) {
      const j = (k + 1) % 3;
      beam(prev[k], next[k], i < 11 ? 1.54 : 0.87, color);
      beam(next[k], next[j], 0.54, steel);
      if (i > 3) {
        beam(prev[k], next[j], 0.36, color);
        beam(prev[j], next[k], 0.36, color);
      }
    }
    prev = next;
  }
  for (const [y, r, h] of [
    [99, 9.6, 7.5],
    [111, 10.4, 3.8],
    [148, 7.2, 4.3],
    [175, 6.1, 3.5],
    [207, 3.9, 2.1],
  ]) {
    C(0, y, 0, r, h, glass);
    for (const side of [-1, 1]) C(0, y + side * h * 0.48, 0, r + 0.45, 0.94, ivory);
    for (let i = 0; i < 15; i++) {
      const a = (i * 2 * pi) / 15;
      C(Math.cos(a) * r, y, Math.sin(a) * r, 0.18, h, steel);
    }
    C(0, y - h * 0.5 - 0.39, 0, r + 0.28, 0.33, 0xffca7b, lit);
  }
  for (let i = 0; i < 10; i++) C(0, 212 + (i + 0.5) * 6.2, 0, 1.96 - 0.179 * i, 6.22, i % 2 ? ivory : red);
  C(0, 274.25, 0, 0.42, 0.5, 0xff4130, lit);
}
