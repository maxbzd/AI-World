import { dampSurface } from './weather.js';
// Maidan Nezalezhnosti, Kyiv. Coordinates are in the monument's local frame, in metres.
import * as T from '../vendor/three.module.min.js';
import { angle, level, world } from './squareMap.js';
import { random } from './ground.js';
import { sculpture } from './berehynia.js';

const pi = Math.PI,
  stone = 0xe8d9bd,
  white = 0xfcf3de,
  granite = 0x967a70,
  iron = 0x303338,
  bronze = 0x43534e;
const gold = new T.MeshPhongMaterial({ shininess: 29, specular: 0xffdf9e, emissive: 0x392006 });
const masonry = new T.MeshLambertMaterial(),
  flood = new T.MeshLambertMaterial();
const glass = new T.MeshPhongMaterial({ shininess: 48, specular: 0x9cbed1 });
const rooms = new T.MeshBasicMaterial({ transparent: true, depthWrite: false });
const water = new T.MeshPhongMaterial({ shininess: 75, specular: 0xb8faff });
const spray = new T.MeshBasicMaterial({ transparent: true, opacity: 0.71, depthWrite: false });
const warm = new T.MeshBasicMaterial();
const night = { value: 0 },
  snow = { value: 0 };
export function updateSquareLight(value, winter) {
  night.value = value;
  snow.value = Number(winter);
  rooms.visible = value > 0.01;
  rooms.opacity = 0.92 * value;
  gold.emissive.setHex(0xffac33).multiplyScalar(0.045 + 0.5 * value);
  flood.emissive.setHex(0xffd099).multiplyScalar(0.68 * value);
  masonry.emissive.setHex(0xffbb82).multiplyScalar(0.15 * value);
  glass.emissive.setHex(0x095389).multiplyScalar(value * 0.18);
  spray.visible = !winter;
  spray.color.setHex(value > 0.4 ? 0x82ddff : 0xd3f4ff);
  water.color.setHex(winter ? 0xe6f5f8 : 0x62adb9);
  water.emissive.setHex(0x127599).multiplyScalar(value * 0.64);
  warm.color.setHex(value > 0.4 ? 0xffde8a : 0xfffbec);
}
// Keep darker carved recesses in the lit stone visible at night.
for (const m of [masonry, flood])
  m.onBeforeCompile = (shader) => {
    shader.fragmentShader = shader.fragmentShader.replace(
      '#include <emissivemap_fragment>',
      `
 #include <emissivemap_fragment>
 vec3 wn=inverseTransformDirection(normal,viewMatrix);
 totalEmissiveRadiance*=diffuseColor.rgb*(.45+.55*abs(wn.x)-.31*wn.y);
 `,
    );
  };
glass.onBeforeCompile = (shader) => {
  shader.uniforms.night = night;
  shader.fragmentShader =
    'uniform float night;\n' +
    shader.fragmentShader.replace(
      '#include <opaque_fragment>',
      `
 vec3 R=inverseTransformDirection(reflect(-normalize(vViewPosition),normal),viewMatrix);
 float clouds=.38+sin(R.x*16.+R.z*6.)*.13+.17*sin(R.z*22.+R.y*8.);
 float skyline=step(R.y,.03+.18*fract(sin(dot(floor(R.xz*25.),vec2(127.1,311.7)))*432.1));
 outgoingLight+=mix(vec3(.25,.45,.63)*clouds,vec3(.018,.029,.043),skyline)*(1.-.92*night);
 #include <opaque_fragment>`,
    );
};
const disc = new T.CylinderGeometry(1, 1, 1, 48),
  orbGeo = new T.SphereGeometry(1, 12, 8),
  tube = new T.CylinderGeometry(1, 1, 1, 7);
const plane = new T.PlaneGeometry();
function surface(w, h, draw) {
  const cv = document.createElement('canvas');
  cv.width = w;
  cv.height = h;
  draw(cv.getContext('2d'), w, h);
  const tex = new T.CanvasTexture(cv);
  tex.colorSpace = T.SRGBColorSpace;
  tex.anisotropy = 4;
  return tex;
}
function paving(north) {
  const width = north ? 60 : 96,
    depth = north ? 155 : 132;
  const tex = surface(1024, 2048, (g, w, h) => {
    const rng = random(332);
    g.scale(w / width, h / depth);
    g.translate(north ? 28 : 48, north ? -127 : 35);
    const start = north ? 127 : -35;
    g.fillStyle = '#a29083';
    g.fillRect(-50, start, 100, depth);
    for (let j = start; j < start + depth; j += 1.35)
      for (let k = -48; k < 49; k += 1.14) {
        const light = 70 + rng() * 9;
        g.fillStyle = 'hsl(32,18%,' + light + '%)';
        g.fillRect(k, j, 1.105, 1.319);
      }
    function band(x, z, b, d, color = '#a48e82') {
      g.fillStyle = color;
      g.fillRect(x, z, b, d);
    }
    if (north) {
      for (let i = -3; i <= 3; i++) band(i * 8 + 2, 127, 0.48, 155);
      for (let i = 0; i < 17; i++) band(-28, 128 + i * 9, 60, 0.52);
    } else {
      for (let i = -6; i < 7; i++) band(i * 8 - 0.32, -35, 0.64, 132);
      for (let i = -4; i <= 12; i++) band(-48, i * 8 - 0.32, 96, 0.64);
      for (let j = -4; j <= 12; j++)
        for (let i = -6; i <= 6; i++) {
          g.save();
          g.translate(i * 8, j * 8);
          g.rotate(pi / 4);
          band(-0.79, -0.79, 1.58, 1.58, '#785f59');
          band(-0.42, -0.42, 0.84, 0.84, '#dbba97');
          g.restore();
        }
      for (const [r, size, col] of [
        [35.5, 1.3, '#7f6a62'],
        [34.5, 0.4, '#f2dcc0'],
        [33.8, 0.52, '#926158'],
        [25, 0.45, '#88655b'],
        [17, 1.3, '#967165'],
        [16, 0.4, '#73524b'],
        [14, 0.2, '#8e695a'],
      ]) {
        g.beginPath();
        g.arc(0, 0, r, 0, pi * 2);
        g.strokeStyle = col;
        g.lineWidth = size;
        g.stroke();
      }
      for (let i = 0; i < 48; i++) {
        g.save();
        g.rotate((i * pi) / 24);
        band(-0.14, 16, 0.28, 18, '#98776c');
        g.restore();
      }
    }
    function shade(x, z, r) {
      const shade = g.createRadialGradient(x, z, r * 0.23, x, z, r);
      shade.addColorStop(0, '#31282a81');
      shade.addColorStop(1, '#49302a00');
      band(x - r, z - r, r * 2, r * 2, shade);
    }
    if (!north) {
      shade(0, 0, 18);
      shade(-22, 52.7, 9);
      shade(32.7, 40.7, 14);
      for (let j = -4; j <= 4; j++) shade(8 * j, -39 + j * j * 0.74, 12);
    } else {
      shade(2, 258, 22);
      shade(-7, 238, 12);
      for (let s of [-1, 1]) for (let j = 0; j < 3; j++) shade(2 + s * 15, 176 + j * 15.5, 6);
    }
    for (let i = 0; i < 160000; i++)
      band(rng() * 96 - 48, start + rng() * depth, 0.06, 0.07, rng() > 0.5 ? '#ffffff21' : '#00000019');
  });
  const mat = new T.MeshLambertMaterial({ map: tex });
  mat.onBeforeCompile = (s) => {
    s.uniforms.snow = snow;
    s.fragmentShader =
      'uniform float snow;\n' +
      s.fragmentShader.replace(
        '#include <map_fragment>',
        `
     #include <map_fragment>
     diffuseColor.rgb=mix(diffuseColor.rgb,vec3(.80,.86,.91),snow*.66);
   `,
      );
    dampSurface(s);
  };
  return [mat, width, depth];
}
export function buildSquare(batches, { halo, leaf, lit }) {
  const group = new T.Group(),
    rng = random(1991);
  // Short local frames keep the individual assemblies editable, while instances share draw calls.
  function kit(material = masonry) {
    const { frame, add, B, C, done } = batches(material);
    function at(x = 0, y = 0, z = 0, a = 0) {
      const [X, Z] = world(x, z);
      frame(X, level + y, Z, angle + a);
    }
    at();
    const O = (x, y, z, w, h, d, color, m, ry = 0, rx = 0, rz = 0) =>
      add(orbGeo, x, y, z, w, h, d, color, m, ry, rx, rz);
    const D = (x, y, z, r, h, col, m) => add(disc, x, y, z, r, h, r, col, m);
    function bar(x, y, z, X, Y, Z, r, col, m) {
      const v = new T.Vector3(X - x, Y - y, Z - z),
        len = v.length();
      const a = new T.Euler().setFromQuaternion(
        new T.Quaternion().setFromUnitVectors(new T.Vector3(0, 1, 0), v.normalize()),
        'YXZ',
      );
      add(tube, (x + X) / 2, (y + Y) / 2, (z + Z) / 2, r, len, r, col, m, a.y, a.x, a.z);
    }
    function sign(text, x, y, z, w, h, color, back = '', font = 'Georgia', yaw = 0) {
      const map = surface(512, 104, (g, W, H) => {
        if (back) {
          g.fillStyle = back;
          g.fillRect(0, 0, W, H);
        }
        g.textAlign = 'center';
        g.font = 'bold 86px ' + font;
        g.fillStyle = color;
        g.fillText(text, W / 2, 83, W - 16);
      });
      add(
        plane,
        x,
        y,
        z,
        w,
        h,
        1,
        0xffffff,
        new T.MeshBasicMaterial({ map, alphaTest: 0.32, side: T.DoubleSide }),
        yaw,
      );
    }
    function glow(x, y, z, d, h, color = 0xffb85d, rx = 0) {
      add(leaf, x, y, z, d, h, 1, color, halo, 0, rx);
    }
    return { at, B, C, D, bar, sign, glow, O, add, lit, finish: () => group.add(done()), gold, glass };
  }
  const sculptureKit = kit(flood);
  sculpture(sculptureKit);
  sculptureKit.finish();
  const k = kit();
  const { B, C, O, D, at, sign, add, bar, glow } = k;
  for (let north of [false, true]) {
    const [mat, w, d] = paving(north);
    add(plane, north ? 2 : 0, 0.055, (north ? 127 : -35) + d / 2, w, d, 1, 0xffffff, mat, 0, -pi / 2);
  }
  function lamp(x, z, y = 0, arms = false) {
    C(x, y + 0.53, z, 0.21, 1.02, iron);
    C(x, y + 3, z, 0.093, 5.4, iron);
    for (const l of [0.12, 0.91, 1.2, 4.7, 5.55]) C(x, y + l, z, l > 2 ? 0.146 : 0.247, 0.15, iron);
    for (const s of arms ? [-1, 0, 1] : [0]) {
      const Y = y + 5.96 - Math.abs(s) * 0.59,
        X = x + s * 0.77;
      if (s) bar(x, y + 4.38, z, X, Y - 0.28, z, 0.069, iron);
      C(X, Y - 0.3, z, 0.173, 0.21, iron);
      O(X, Y, z, 0.235, 0.31, 0.235, white, warm);
      glow(X, Y, z, 3.5, 3.5);
    }
    glow(x, y + 0.13, z, 15, 15, 0xffbd76, -pi / 2);
  }
  function fountain(x, z, r, jets = 12, high = 2) {
    D(x, 0.23, z, r + 0.44, 0.45, 0x816e65);
    D(x, 0.46, z, r + 0.26, 0.11, 0xdac7b2);
    D(x, 0.53, z, r, 0.07, 0xffffff, water);
    glow(x, 0.66, z, r * 3.3, r * 3.3, 0x197991, -pi / 2);
    for (let i = 0; i < jets; i++) {
      const a = (i * 2 * pi) / jets,
        u = Math.sin(a),
        v = Math.cos(a),
        h = high * (0.8 + 0.32 * rng());
      for (let j = 0; j < 5; j++) {
        const t = j / 5,
          t2 = t + 0.2,
          R = r * (0.84 - 0.36 * t),
          R2 = r * (0.84 - 0.36 * t2);
        bar(
          x + R * u,
          0.56 + 4 * h * t * (1 - t),
          z + R * v,
          x + R2 * u,
          0.56 + 4 * h * t2 * (1 - t2),
          z + R2 * v,
          0.054,
          0xffffff,
          spray,
        );
      }
      O(x + 0.49 * r * u, 0.6, z + 0.49 * r * v, 0.34, 0.18, 0.32, white, spray);
    }
  }
  // Bronze boat, founders and the opposing circular fountains.
  fountain(-22, 52.7, 5.92, 17, 2.2);
  fountain(32.7, 40.7, 10.1, 26, 2.76);
  fountain(75, 46.7, 5.2, 15, 2.4);
  for (let i = -3; i <= 3; i++) C(32.7 + i * 0.58, 2.42, 40.7, 0.13, 4.4 - Math.abs(i), 0xffffff, spray);
  at(-22, 0.48, 52.7, 0.73);
  O(0, 1.04, 0, 1.37, 1.03, 3.48, bronze);
  for (let side of [-1, 1]) {
    for (let j = 0; j < 6; j++)
      B(
        side * (0.96 - j * 0.089),
        1.16 + j * 0.16,
        0,
        0.31,
        0.35,
        6.8 + j * 0.24,
        bronze,
        undefined,
        0,
        0,
        side * 0.4,
      );
    bar(0, 1.31, 3.21 * side, 0, 3.42, 4.16 * side, 0.42, bronze);
  }
  for (const [x, z, h] of [
    [-0.57, -2, 1.1],
    [0.54, -1, 1.17],
    [-0.42, 0.5, 1.04],
    [0, 2.67, 0.95],
  ]) {
    O(x, 3.24, z, 0.54, h, 0.54, bronze);
    O(x, 4.52, z, 0.305, 0.38, 0.32, bronze);
    for (let side of [-1, 1]) {
      bar(x + side * 0.31, 3.95, z, x + side * (z > 2 ? 1.36 : 0.89), 4.3 + side * 0.28, z + 0.36, 0.168, bronze);
      bar(x + side * 0.18, 3, z, x + side * 0.35, 1.84, z + 0.28, 0.24, bronze);
    }
  }
  at();
  // Facade, terraces and the two frame buildings to the north.
  terrace(k, rng);
  hotel(k, rng);
  academy(k);
  const northern = kit();
  northSide(northern, rng, lamp, fountain);
  northern.finish();
  at();
  for (let s of [-1, 1]) {
    // Granite retaining walls and cast-iron railing on the promenades.
    for (let j = 0; j < 3; j++) {
      const x = s * 39,
        z = j * 9 - 6;
      B(x, 0.39, z, 0.52, 0.73, 8.8, granite);
      B(x, 0.8, z, 0.61, 0.13, 9, stone);
      for (let i = 0; i < 8; i++) C(x, 1.19, z - 4 + i * 1.14, 0.035, 0.77, iron);
      B(x, 1.59, z, 0.082, 0.09, 9, iron);
    }
    for (let j = -1; j <= 3; j++) if (!(s === 1 && j === 3)) lamp(s * 36, 12 * j, 0, true);
    for (let j = 0; j < 4; j++) lamp(s * 45, 53 + 12 * j);
    for (let j = 0; j < 13; j++) {
      B(s * (14 + j * 2.5), 0.27, 92, 0.32, 0.53, 0.32, iron);
    }
  }
  for (let i = 0; i < 4; i++)
    for (let s of [-1, 1]) {
      const x = s * (10 + i * 4.8);
      C(x, 5.34, 9, 0.061, 10.68, 0x676669);
      O(x, 10.78, 9, 0.1, 0.13, 0.1, 0xeab43d, gold);
      for (let t = 0; t < 12; t++)
        for (let j = 0; j < 2; j++) {
          B(
            x + 0.09 + t * 0.176,
            10.23 - 0.62 * j - (0.145 * t) / 12,
            9 + 0.15 * Math.sin(t * 0.64),
            0.21,
            0.633,
            0.034,
            j ? 0xffd031 : 0x006acb,
            undefined,
            -0.44 * Math.cos(t * 0.64),
          );
        }
    }
  // Underground stair entrances with stone parapets.
  for (let [x, z] of [
    [-13, 148],
    [18, 148],
    [-23, 86],
    [18, 86],
  ]) {
    B(x, 0.14, z, 6, 0.17, 9, iron);
    for (let s of [-1, 1]) {
      B(x + s * 3, 0.52, z, 0.43, 1.02, 9.45, granite);
      B(x + s * 3, 1.09, z, 0.57, 0.16, 9.55, stone);
    }
    B(x, 0.6, z + 4.5, 6, 1, 0.45, granite);
    for (let j = 0; j < 9; j++)
      B(x, 0.24, z - 4.32 + 0.45 * j, 5.55, 0.07, 0.4, new T.Color(0xbcada1).multiplyScalar(1 - j * 0.094));
  }
  // The green west edge and a line of interpretive panels along the alley.
  for (let j = 0; j < 8; j++) {
    const z = 9 + j * 4.76;
    B(-40.62, 0.65, z, 6.9, 1.17, 4.76, 0x81746a);
    B(-40.62, 1.26, z, 6.77, 0.165, 4.73, 0x6d893e);
    B(-36.55, 0.24, z, 0.81, 0.4, 3.02, granite);
  }
  for (let j = 0; j < 7; j++) {
    const x = -30 + 3.5 * j;
    B(x, 0.13, 64, 2.64, 0.13, 2.83, 0x9d512c);
    B(x, 1.74, 63, 2.64, 3.26, 0.136, 0x904326);
    B(x, 1.62, 63.1, 2.25, 1.88, 0.114, 0xd7c9b0);
    for (let t = 0; t < 6; t++) B(x, 2.28 - t * 0.165, 63.17, 1.96, 0.067, 0.026, 0x746863);
  }
  for (let j = -5; j <= 5; j++) {
    for (let n = 0; n < 3; n++) B(j * 3.3, 0.13, 94 + n * 0.59, 3.29, 0.22, 0.36, 0x857870);
  }
  k.finish();
  // Beyond the detailed neighbourhood preserve only the skyline.
  const far = batches(masonry);
  const [X, Z] = world(0, 0);
  far.frame(X, level, Z, angle);
  far.B(0, 45, -169, 64, 48, 35, 0xb69b83);
  far.B(0, 76, -169, 25, 19, 23, 0xa48264);
  far.B(65, 9, -30, 35, 20, 92, stone);
  far.B(-66, 14, 181, 19, 29, 102, stone);
  far.B(-66, 36, 142, 9, 16, 9, 0xbbaf98);
  far.B(77, 14, 183, 20, 29, 109, granite);
  far.B(0, 5, 0, 10, 10, 10, stone);
  far.C(0, 29, 0, 1.62, 46, white);
  far.C(0, 55, 0, 1.22, 9, bronze);
  const lod = new T.LOD();
  lod.position.set(X, level, Z);
  const proxy = far.done();
  for (const assembly of [group, proxy]) assembly.position.copy(lod.position).negate();
  lod.addLevel(group, 0);
  lod.addLevel(proxy, 870, 0.1);
  return lod;
}
function terrace({ at, B, C, D, bar, add, sign, O }, rng) {
  // Sloping glass follows the two surveyed arcs (radii about 45 and 56 metres).
  at();
  for (let j = -14; j <= 14; j++) {
    const a = j * 0.048,
      s = Math.sin(a),
      c = Math.cos(a);
    at(0, 0, 7, -a);
    B(0, 5.17, -50, 2.72, 0.24, 15.03, 0x214053, glass, 0, 0.753);
    for (let t = -4; t <= 4; t++) B(0, 5.32 + t * 1.19, -49.83 - t * 1.27, 2.73, 0.076, 0.103, 0x74949b);
    B(0, 5.33, -49.82, 0.107, 0.21, 15.08, 0x82959b, undefined, 0, 0.753);
    B(0, 10.42, -56, 2.83, 0.44, 1.43, 0x936f5a);
    B(0, 5, -57, 2.94, 10.23, 2.2, granite);
    B(0, 9.95, -66, 3.45, 0.88, 18, stone);
    B(0, 4.62, -67, 3.58, 10, 19, granite);
    for (let n = -1; n <= 1; n++) C(n * 0.85, 11.08, -56, 0.063, 1.09, iron);
    B(0, 11.61, -56, 2.82, 0.09, 0.09, iron);
    if (Math.abs(j) === 10) sign('GLOBUS', 0, 8.91, -53.1, 9, 2.3, 'white', '#243446', 'Arial');
  }
  at();
  for (let s of [-1, 1]) {
    const x = s < 0 ? -39 : 33,
      z = s < 0 ? -34 : -29;
    D(x, 5.13, z, 4.21, 10.48, 0x244459, glass);
    for (let k = 0; k < 5; k++) D(x, 1.3 + k * 2.06, z, 4.28, 0.146, 0x80979a);
    for (let k = 0; k < 16; k++)
      C(x + 4.19 * Math.cos((k * pi) / 8), 5.31, z + 4.19 * Math.sin((k * pi) / 8), 0.065, 10.51, stone);
    D(x, 10.54, z, 4.4, 0.4, stone);
    for (let i = 0; i < 31; i++) B(s * 36, 0.05 + i * 0.335, -16.1 - i * 0.57, 6.5, 0.54, 0.74, 0x99847c);
    for (let j = 0; j < 9; j++) {
      B(s * 23, 10.42 + j * 0.34, -71.3 - j * 2.35, 24, 1.6, 2.6, j % 2 ? 0x819247 : 0x789047);
      for (let i = 0; i < 6; i++)
        O(s * (12.41 + i * 4), 11.26 + j * 0.34, -71.3 - j * 2.35, 1.33, 0.67, 0.92, 0x4b6d36);
    }
  }
  // A timber balustrade, footbridge and clock on the planted slope.
  B(-62, 10.16, -34, 42, 0.71, 5.64, 0xa99885);
  B(-40, 10.24, -34, 4, 0.52, 6, stone);
  for (let i = 0; i < 9; i++) {
    const x = -31.86 + i * 8;
    C(x, 12.3, -55, 0.076, 4.03, iron);
    O(x, 14.48, -55, 0.23, 0.36, 0.23, white, warm);
  }

  for (let k = 0; k < 36; k++) {
    const x = -42 - k * 1.13;
    C(x, 11.06, -31.31, 0.065, 1.16, iron);
    C(x, 8.41 + 1.45 * Math.sin((k * pi) / 12), -31.31, 0.066, 3 + 2.9 * Math.sin((-k * pi) / 12), stone);
  }
  B(-62, 11.72, -31.31, 41, 0.112, 0.12, iron);
  for (let j = 0; j < 3; j++) {
    const x = -49 - j * 13;
    for (let k = 0; k < 14; k++) {
      const p = (k * pi) / 14,
        q = ((k + 1) * pi) / 14;
      bar(
        x + 6.64 * Math.cos(p),
        4.23 + 5.48 * Math.sin(p),
        -31.31,
        x + 6.64 * Math.cos(q),
        4.23 + 5.48 * Math.sin(q),
        -31.31,
        0.18,
        stone,
      );
    }
    B(x - 6.51, 3.13, -33, 0.62, 8.44, 4.3, stone);
  }
  const face = surface(512, 512, (g) => {
    g.translate(256, 256);
    function ring(x, y, r, col) {
      g.fillStyle = col;
      g.beginPath();
      g.arc(x, y, r, 0, pi * 2);
      g.fill();
    }
    ring(0, 0, 255, '#cc8966');
    ring(0, 0, 231, '#d79d31');
    ring(0, 0, 131, '#14404a');
    g.textAlign = 'center';
    g.font = 'bold 29px Georgia';
    for (let k = 0; k < 12; k++) {
      ring(0, -179, 34, '#fff5dc');
      g.fillStyle = '#2e2322';
      g.fillText(['XII', 'I', 'II', 'III', 'IV', 'V', 'VI', 'VII', 'VIII', 'IX', 'X', 'XI'][k], 0, -169);
      ring(0, -106, 7, '#edcc65');
      g.rotate(pi / 6);
    }
    g.fillStyle = '#191e22';
    g.rotate(0.6);
    g.fillRect(-6, -162, 12, 182);
    g.rotate(2.6);
    g.fillRect(-8, -103, 16, 124);
  });
  // Tangent plane of the landscaped slope at the clock.
  at(-80, 7.6, -22, pi / 2);
  add(
    plane,
    0,
    0,
    0,
    15.5,
    15.5,
    1,
    0xffffff,
    new T.MeshLambertMaterial({ map: face, alphaTest: 0.45 }),
    0,
    -1.302,
  );
  for (let j = 0; j < 48; j++) {
    const a = (j * pi) / 24;
    const x = Math.sin(a) * 8.73,
      v = Math.cos(a) * 8.73;
    O(x, -0.274 * v - 0.18, v, 0.56, 0.37, 0.56, j % 4 === 0 ? 0xeaaf4b : 0x772b39);
  }
  at(3, 10.44, -66);
  D(0, 1, 0, 10, 2, 0x305061, glass);
  O(0, 1.74, 0, 9.8, 3.24, 9.8, 0x2e5060, glass);
  for (let j = 0; j < 18; j++)
    bar(0, 5, 0, 9.8 * Math.sin((j * pi) / 9), 2.2, 9.8 * Math.cos((j * pi) / 9), 0.06, iron);
  for (let i = 0; i < 42; i++) B(0, 1.03 + 0.189 * i, -12 - i * 0.894, 14, 2.03, 0.94, granite);
  for (let t of [-1, 0, 1]) {
    bar(6.8 * t, 2.95, -12, 6.8 * t, 10.71, -49, 0.08, iron);
    for (let i = 0; i < 10; i++) C(6.8 * t, 2.49 + i * 0.8, -12 - i * 3.8, 0.06, 1.12, iron);
  }
  for (let i = 0; i < 18; i++) {
    const a = (i * pi) / 9;
    for (let j = 0; j < 6; j++) {
      const t = (j * pi) / 12,
        q = ((j + 1) * pi) / 12;
      bar(
        Math.sin(a) * 9.85 * Math.sin(t),
        1.74 + 3.27 * Math.cos(t),
        Math.cos(a) * 9.85 * Math.sin(t),
        Math.sin(a) * 9.85 * Math.sin(q),
        1.74 + 3.27 * Math.cos(q),
        Math.cos(a) * 9.85 * Math.sin(q),
        0.061,
        iron,
      );
    }
  }
  at();
}
function hotel({ at, B, C, sign, add }, rng) {
  at(0, 21, -170);
  const wall = 0xc09975,
    trim = 0xdcc19e;
  function wing(x, z, w, d, h, n, bays) {
    B(x, h / 2 - 2, z, w, h + 4, d, wall);
    const front = z + d / 2;
    for (let y of [1, 5.7, 9.93, h - 1.44, h - 0.88, h]) B(x, y, z, w + 1.1, 0.37, d + 1.05, trim);
    const step = w / bays;
    for (let i = 0; i < bays; i++) {
      const X = x - w / 2 + step * (i + 0.5);
      B(X - step * 0.47, h / 2, front, 0.35, h - 1.94, 0.87, trim);
      for (let j = 0; j < n; j++) {
        const Y = 3.4 + j * 3.51;
        for (const side of [-1, 1]) {
          const Z = z + side * (d / 2 + 0.09);
          B(X, Y, Z, 1.68, 2.55, 0.28, 0x19232f, glass);
          B(X, Y + 0.56, Z + side * 0.18, 1.75, 0.095, 0.13, 0x563f30);
          B(X, Y, Z + side * 0.18, 0.098, 2.45, 0.16, 0x694e3d);
          if (rng() > 0.49) add(plane, X, Y, Z + side * 0.159, 1.55, 2.38, 1, 0xffdba2, rooms, side < 0 ? pi : 0);
        }
        B(X, Y - 1.28, front + 0.31, 2, 0.19, 0.9, trim);
        if ((Math.abs(x) > 19 || i % 4 === 1 || i % 4 === 2) && j > 1) {
          B(X, Y - 1.15, front + 0.8, step - 0.45, 0.24, 1.79, 0x826350);
          B(X, Y - 0.34, front + 1.61, step - 0.45, 0.12, 0.14, iron);
          for (let t = -3; t <= 3; t++) B(X + t * 0.34, Y - 0.75, front + 1.61, 0.063, 0.88, 0.084, iron);
        }
      }
    }
    if (x !== 0)
      for (let j = 0; j < n; j++)
        for (let i = -5; i <= 5; i++)
          B(x + Math.sign(x) * w * 0.503, 3.41 + j * 3.51, z + i * 3.35, 0.19, 2.29, 1.69, 0x2c3640, glass);
  }
  wing(0, 0, 40, 21, 48, 13, 12);
  for (let s of [-1, 1]) {
    wing(s * 26.1, 1, 12.24, 40.1, 47.5, 13, 4);
    sign(s === -1 ? 'ГОТЕЛЬ' : 'HOTEL', s * 26, 49.3, 20, 13.91, 3.5, '#255e72');
    for (let i = 0; i < 4; i++) B(21.65 * s + i * s * 2.94, 48.5, 19.94, 0.09, 2.86, 0.136, iron);
  }
  B(0, 55, 0, 24.54, 15.5, 21.11, 0x3c3836);
  for (let j = -4; j <= 4; j++) B(j * 2.86, 55, 10.74, 0.58, 14.3, 1.16, trim);
  for (let y of [49.8, 61.5, 62.2, 63.1]) B(0, y, 0, 28, 0.48, 23.6, trim);
  B(0, 64, 0, 23.5, 2.77, 18, 0x423936);
  B(0, 65.66, 0, 24.37, 0.51, 19, iron);
  sign('У К Р А Ї Н А', 0, 57.43, 11.7, 23.7, 4.7, '#5ab4d8', '#252b31');
  for (let k = -4; k <= 4; k++) B(k * 3.18, 5.4, 13, 0.9, 10.73, 1.2, trim);
  B(0, 10.56, 12.46, 28, 1.1, 5.65, trim);
  for (let j = 0; j < 8; j++) B(0, 0.16 * j, 18 - 0.48 * j, 30 - j * 0.51, 0.26, 0.6, granite);
  at();
}
function academy({ at, B, C, O, add }) {
  // The long colonnade on the south-west side, facing the monument.
  at(49.9, 0, 18, -pi / 2 + 0.143);
  B(-35, 9, -19, 70, 21, 36, 0xe4d4bf);
  B(-89, 10, -22, 40, 20, 36, 0xe4d4bf);
  B(-85, 14, -31, 68, 12, 15, stone);
  for (const y of [1, 1.64, 5.22, 6.27, 17.8, 18.55, 19.41, 20]) B(-35, y, -17.6, 71, 0.44, 36.8, white);
  B(-35, 20.49, -17.6, 70.2, 0.54, 35.74, 0x667579);
  for (let i = 0; i < 3; i++) B(-35, 20.88, -4.53 - i * 11.7, 69, 0.26, 0.27, 0x526267);
  for (let j = 0; j < 11; j++) B(-5 - 5.89 * j, 21.22, -19.1, 2.23, 1.2, 2.1, 0xc5b8a2);
  for (let j = 0; j < 20; j++) {
    const X = -1.75 - j * 3.5;
    for (let k = 0; k < 3; k++) {
      B(X, 2.82 + k * 5.35, -0.46, 1.74, 3.25, 0.31, 0x3e464a, glass);
      B(X, 2.82 + k * 5.35, -0.25, 0.079, 3.33, 0.13, 0xc7b69d);
      if ((j + k) % 3 === 0) add(plane, X, 2.82 + k * 5.35, -0.29, 1.59, 3.04, 1, 0xffd18d, rooms);
      O(X, 4.31 + k * 5.35, -0.93, 0.87, 1.01, 0.18, 0x39474c, glass);
    }
    C(X - 1.68, 12.21, 0.29, 0.53, 11.7, white);
    C(X - 1.68, 17.34, 0.29, 0.73, 0.55, white);
    B(X, 18.84, 0.93, 0.42, 0.69, 0.65, stone);
  }
  for (let i = 0; i < 10; i++) {
    const Z = -2 - i * 3.49;
    for (let j = 0; j < 3; j++) B(0.07, 3.2 + j * 5.32, Z, 0.27, 3.15, 1.9, 0x34414b, glass);
    if (i < 8) C(1.95, 12.24, Z, 0.69, 11.1, white);
  }
  for (let j = 0; j < 14; j++) B(4.1 + j * 0.45, 5.76 - j * 0.42, -13.7, 0.51, 0.59, 29.8, 0xb3a196);
  B(2, 5.51, -13.7, 4.8, 0.8, 30, stone);
  for (let t of [-1, -13, -28])
    for (let j = 0; j < 15; j++) B(4.1 + j * 0.45, 6.1 - j * 0.42, t, 0.55, 1.13, 0.46, stone);
  for (let j = 0; j < 14; j++) B(3, 19.62, -1.7 - j * 2.1, 0.81, 0.77, 0.41, stone);
  B(2, 18.61, -13.7, 5.26, 1.62, 29.89, white);
  at();
}
// North side of Khreshchatyk. The glass roof is made of separate panes with a steel grid.
function northSide({ lit, at, B, C, D, O, bar, sign, add, glow }, rng, lamp, fountain) {
  function dome(x, z, r, h) {
    at(x, 0, z);
    D(0, 0.38, 0, r + 0.24, 0.67, granite);
    const n = r > 6 ? 36 : 18,
      m = r > 6 ? 7 : 4;
    for (let i = 0; i < n; i++) {
      const a = (2 * pi * i) / n;
      at(x, 0, z, a);
      for (let j = 0; j < m; j++) {
        const t = (j * pi) / (2 * m),
          u = ((j + 1) * pi) / (2 * m);
        const p = r * Math.sin(t),
          q = r * Math.sin(u),
          y = 0.58 + h * Math.cos(t),
          v = 0.58 + h * Math.cos(u);
        const k = Math.tan(pi / n);
        if (!panes.has(r + ':' + j)) {
          const geom = new T.BufferGeometry();
          geom.setAttribute(
            'position',
            new T.Float32BufferAttribute([-p * k, y, p, p * k, y, p, q * k, v, q, -q * k, v, q], 3),
          );
          geom.setIndex([0, 3, 2, 0, 2, 1]);
          geom.computeVertexNormals();
          // Reuse the same profile on each radial segment.
          panes.set(r + ':' + j, geom);
        }
        add(
          panes.get(r + ':' + j),
          0,
          0,
          0,
          1,
          1,
          1,
          [0x6f8f9b, 0x415b72, 0x6e858f, 0x7297ab][Math.floor(rng() * 4)],
          glass,
        );
        bar(-p * k, y + 0.04, p, -q * k, v + 0.04, q, 0.055, iron);
        bar(-q * k, v + 0.04, q, q * k, v + 0.04, q, 0.046, iron);
      }
    }
    D(0, h + 0.67, 0, r * 0.107, 0.32, iron);
    O(0, h + 0.95, 0, 0.26, 0.44, 0.26, 0xeec281, gold);
    at();
  }
  const panes = new Map();
  dome(1.8, 258, 13.1, 7.78);
  dome(2, 148.5, 3.85, 1.87);
  // Glass barrel vault.
  for (let j = -6; j <= 6; j++) {
    const a = j * 0.127;
    B(2 + Math.sin(a) * 5.31, -3.01 + Math.cos(a) * 5.31, 192, 0.694, 0.113, 38, 0x79949a, glass, 0, 0, -a);
    B(2 + Math.sin(a) * 5.4, -3.01 + Math.cos(a) * 5.4, 192, 0.062, 0.077, 38, iron, undefined, 0, 0, -a);
    for (let i = 0; i < 15; i++)
      B(
        2 + Math.sin(a) * 5.4,
        -3.01 + Math.cos(a) * 5.4,
        173 + i * 2.7,
        0.71,
        0.083,
        0.053,
        iron,
        undefined,
        0,
        0,
        -a,
      );
  }
  for (let x of [-2.81, 6.81]) B(x, 0.25, 192, 1.38, 0.45, 43, 0x788745);
  for (let s of [-1, 1]) {
    for (let j = 0; j < 3; j++) fountain(2 + s * 15, 176 + j * 15.5, 3.43, 13, 2.37 + j * 0.36);
    for (let j = 0; j < 7; j++) lamp(2 + s * 21, 151 + j * 13);
    for (let j = 0; j < 4; j++) {
      const X = 2 + s * 26.4,
        Z = 153 + j * 19;
      B(X, 0.47, Z, 6, 0.86, 16.5, granite);
      B(X, 0.9, Z, 5.89, 0.23, 16.15, 0x658438);
      for (let k = 0; k < 6; k++)
        for (let t of [-1, 1]) {
          const col = [0xd04043, 0xfbba51, 0x923853][j % 3];
          B(X + t * 1.58, 1.11, Z - 6 + k * 2.38, 1.88, 0.32, 2.36, 0x495629);
          for (let a = 0; a < 6; a++)
            B(
              X + t * 1.58 + ((a % 2) - 0.5) * 0.87,
              1.32,
              Z - 6 + k * 2.38 + (Math.floor(a / 2) - 1) * 0.71,
              0.76,
              0.24,
              0.61,
              col,
            );
        }
    }
    for (let j = 0; j < 4; j++) {
      const X = 2 + s * 8.2,
        Z = 174 + j * 11;
      B(X, 0.54, Z, 1.6, 0.92, 1.71, granite);
      O(X, 2.82, Z, 0.86, 2.26, 0.86, 0x244728);
    }
  }
  for (let i = 0; i < 54; i++) {
    if (i > 21 && i < 33) continue;
    const a = (i * 2 * pi) / 54,
      x = 2 + Math.sin(a) * 18,
      z = 258 + Math.cos(a) * 18;
    C(x, 0.73, z, 0.059, 1.35, iron);
    bar(x, 1.36, z, 2 + Math.sin(a + 0.119) * 18, 1.36, 258 + Math.cos(a + 0.119) * 18, 0.066, iron);
  }
  // Liadski Gate. Build the arch out of voussoirs so the opening stays clear.
  at(-7.76, 0, 238.6, pi - 0.108);
  const ochre = 0xd9a854;
  for (let t of [-1, 1]) {
    B(t * 2.71, 1.78, 0, 0.44, 3.46, 5.84, stone);
    B(t * 2.17, 6.58, 0, 1.3, 1.29, 5.58, ochre);
    for (let z of [-1, 1]) C(t * 2.76, 1.95, z * 2.97, 0.18, 3.56, white);
  }
  for (let s of [-1, 1]) {
    B(s * 4.38, 3.7, 0, 3.63, 7.4, 5.73, ochre);
    for (let side of [-1, 1])
      for (let j of [3.45, 5.42]) {
        B(j * s, 3.75, side * 2.89, 0.66, 7.15, 0.56, white);
        for (let h of [0.42, 6.81, 7.12]) B(j * s, h, side * 2.89, 1.09, 0.43, 0.92, stone);
      }
    B(s * 4.76, 8.69, 0, 2.65, 1.69, 4.21, ochre);
    D(s * 4.8, 9.76, 0, 0.63, 0.61, stone);
    O(s * 4.8, 10.43, 0, 0.49, 0.6, 0.49, 0xb39e6a, gold);
  }
  for (let j = 0; j < 18; j++) {
    const a = ((j + 0.5) * pi) / 18 - pi / 2;
    B(Math.sin(a) * 3.19, 3.46 + Math.cos(a) * 3.19, 0, 0.78, 1.44, 5.77, ochre, undefined, 0, 0, -a);
    for (let s of [-1, 1])
      B(Math.sin(a) * 2.62, 3.46 + Math.cos(a) * 2.62, 2.99 * s, 0.497, 0.32, 0.27, stone, undefined, 0, 0, -a);
  }
  for (let y of [7.19, 7.69, 8.15]) B(0, y, 0, 13.45, 0.41, 6.73, white);
  B(0, 9.13, 0, 7.33, 2.21, 5.58, ochre);
  for (let s of [-1, 1]) O(0, 9.24, 2.85 * s, 1.11, 1.21, 0.21, 0x53626b);
  B(0, 10.42, 0, 7.85, 0.53, 5.78, white);
  B(0, 10.99, 0, 3.41, 0.75, 3.41, ochre);
  O(0, 11.93, 0, 0.72, 0.85, 0.72, bronze);
  for (const t of [-1, 1]) {
    bar(t * 0.17, 13.36, 0, t * 0.31, 12.39, 0.15, 0.17, 0xb28843, gold);
    bar(t * 0.25, 14.11, 0.07, t * 0.93, 13.67, 0.42, 0.126, 0xe3bb72, gold);
    bar(t * 0.93, 13.67, 0.42, t * 1.21, 14.05, 0.6, 0.114, 0xe3bb72, gold);
    for (const z of [-1, 1]) {
      bar(0, 8.69, z * 3.2, t * 0.48, 9.04, z * 3.2, 0.063, 0xceac52, gold);
      bar(t * 0.48, 9.04, z * 3.2, t * 0.58, 9.98, z * 3.2, 0.063, 0xceac52, gold);
      bar(0, 9.62, z * 3.2, t * 0.36, 9.24, z * 3.2, 0.064, 0xceac52, gold);
    }
  }
  bar(0, 8.67, 3.18, 0, 10, 3.18, 0.069, 0xe3b94f, gold);
  B(0, 13.22, 0, 1, 0.26, 0.96, 0xcd9d53, gold);
  O(0, 13.59, 0, 0.52, 1.18, 0.47, 0xd89729, gold);
  O(0, 14.98, 0, 0.32, 0.42, 0.31, 0xe6b13a, gold);
  for (let s of [-1, 1])
    for (let j = 0; j < 7; j++)
      O(s * (0.66 + j * 0.24), 13.56 + j * 0.24, 0, 0.23, 1.12 - j * 0.068, 0.27, 0xe8b136, gold, 0, 0, -s * 0.5);
  at();
  // Globe marking kilometre zero.
  D(39, 0.54, 152, 3.29, 0.94, granite);
  C(39, 4.45, 152, 0.51, 7.73, stone);
  D(39, 8.31, 152, 0.96, 0.43, stone);
  O(39, 9.77, 152, 1.47, 1.47, 1.47, 0x45859b, glass);
  for (let j = 0; j < 12; j++)
    O(
      39 + Math.sin(1.7 * j) * 1.34,
      9.77 + Math.cos(j) * 0.49,
      152 + Math.cos(1.7 * j) * 1.34,
      0.36,
      0.48,
      0.33,
      0x8f9877,
    );
  // The post office turns the corner through a tall three-bay arcade.
  for (let side = 0; side < 2; side++) {
    const len = side ? 88 : 92,
      n = side ? 20 : 21;
    if (!side) at(68, 0, 131, -pi / 2);
    else at(68, 0, 131, pi);
    const dir = side ? -1 : 1;
    B((dir * len) / 2, 14, -8, len, 28.4, 16, 0xb59c84);
    for (let h of [1.1, 6.6, 7.3, 16.35, 17.3, 26, 27.6, 28.6])
      B((dir * len) / 2, h, -7.94, len + 1.89, 0.46, 17.7, 0xe2c9a6);
    for (let i = 0; i < n; i++) {
      const X = (dir * (i + 0.5) * len) / n;
      B(X - dir * 2, 16, 0.31, 0.78, 20.14, 1.43, 0xd5b897);
      for (let j = 0; j < 6; j++) {
        const Y = 8.95 + j * 3.09;
        B(X, Y, 0.07, 2.26, 2.37, 0.34, 0x192a32, glass);
        if (rng() > 0.72) add(plane, X, Y, 0.26, 1.97, 2.13, 1, 0xffdb96, rooms);
        B(X, Y, 0.37, 0.09, 2.41, 0.21, 0x9d8c7b);
        B(X, Y - 1.23, 0.45, 2.77, 0.25, 0.77, 0xe5ceac);
        if (j === 2 || j === 4) {
          B(X, Y - 1.22, 0.96, 3.22, 0.24, 1.71, granite);
          B(X, Y - 0.53, 1.67, 3.14, 0.09, 0.1, iron);
          for (let l = -3; l <= 3; l++) B(X + l * 0.47, Y - 0.91, 1.67, 0.049, 0.66, 0.1, iron);
        }
      }
      B(X, 3.56, 0.06, 2.95, 5.84, 0.37, 0x1e292e, glass);
    }
  }
  at(67, 0, 144, -pi / 2);
  B(0, 14.6, -5, 26, 29.2, 14, 0xc8aa88);
  for (let i = -1; i <= 1; i++) {
    B(i * 7.25, 6.41, 2.13, 5.17, 12.37, 0.53, 0x18242a, glass);
    O(i * 7.25, 12.54, 2.24, 2.59, 2.69, 0.25, 0x1b2632, glass);
  }
  for (let i = 0; i < 6; i++) C(-10.77 + i * 4.27, 21.86, 2.72, 0.68, 11.29, stone);
  for (let y of [15.56, 16.11, 27.6, 28.61, 29.2]) B(0, y, 1.33, 27.11, 0.54, 5.22, stone);
  sign('ПОШТА', 0, 30.74, 0.46, 12.1, 3.95, '#194e68', '#e6d7b9', 'Georgia', pi);
  for (let i = -2; i <= 2; i++) {
    B(i * 4.21, 21.86, 2.16, 2.49, 8.8, 0.46, 0x253542, glass);
    for (let j = 0; j < 3; j++) B(i * 4.21, 18.23 + j * 3.16, 2.45, 2.5, 0.25, 0.46, stone);
  }
  for (let i = -1; i <= 1; i++) {
    for (let t = -1; t <= 1; t++) B(i * 7.25 + t * 1.22, 7.2, 2.5, 0.105, 13.6, 0.126, 0xb69365);
    for (let t = 0; t < 4; t++) B(i * 7.25, 2.93 + t * 3.17, 2.53, 5.07, 0.127, 0.126, 0xb69365);
  }
  // Trade Unions Building and its clock tower.
  at(-56, 0, 130, pi / 2 + 0.016);
  B(-51, 14, -10, 102, 29, 19, 0xb9afa3);
  B(-10, 14, -26, 19, 29, 51, 0xc8bfae);
  for (let j = 0; j < 2; j++) {
    const length = j === 0 ? 102 : 51;
    if (j) at(-56, 0, 130, pi - 0.017);
    const direction = j ? 1 : -1;
    const x = (direction * length) / 2;
    B(x, 14, -0.27, length, 26, 0.86, 0x303139, glass);
    for (let k = 0; k <= length; k += 3.4) B(k * direction, 14.35, 0.28, 0.78, 28.7, 1.77, 0xd8c9bb);
    for (let y of [6, 10.4, 14.8, 19.2, 23.6, 27.78, 28.84])
      B(x, y, 0.18, length + 1.22, y > 27 ? 0.92 : 0.46, 2.75, 0xd2c6b7);
    for (let k = 1; k < length; k += 3.4)
      for (let y = 1; y <= 5; y++)
        if (rng() > 0.68) add(plane, k * direction, 4.1 + y * 4.3, 0.23, 1.29, 2.73, 1, 0xffd8a6, rooms);
  }
  at(-66, 0, 142);
  B(0, 36, 0, 8.42, 15.4, 8.45, 0xcdbfac);
  for (let j = 0; j < 4; j++) {
    at(-66, 0, 142, (j * pi) / 2);
    B(0, 36.56, 4.28, 5.2, 6.3, 0.18, 0x34393a);
    B(0, 42, 4.47, 9.79, 4.45, 0.87, iron);
    B(0, 43, 4.95, 9.41, 1.79, 0.12, 0x125da5, lit);
    B(0, 41.12, 4.95, 9.41, 1.91, 0.12, 0xf2ca38, lit);
  }
  B(0, 44.64, 0, 10.21, 0.69, 10.21, stone);
  at();
}
