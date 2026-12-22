import * as T from '../vendor/three.module.min.js';

const shops = [
  ['Juniper', '#15493d', 'COFFEE  &  PASTRY'],
  ['EMPIRE DELI', '#9a3627', 'SANDWICHES  •  COLD DRINKS'],
  ['FOLIO', '#273646', 'BOOKS   /   PRINT'],
  ['ORCHARD', '#396238', 'FRESH PRODUCE'],
  ['Marina', '#b04e29', 'PIZZA   •   PASTA'],
  ['N O R T H', '#233039', 'MENSWEAR'],
  ['GOLDEN CRUST', '#865031', 'BAKERY  •  EST. 1972'],
  ['RIVER RECORDS', '#34304b', 'VINYL   •   HI-FI'],
  ['C A N A L', '#973b31', 'NOODLE HOUSE'],
  ['MOSS & CO.', '#284d44', 'FLOWERS   /   PLANTS'],
  ['FIFTH', '#382d2b', 'BARBER SHOP'],
  ['LUMEN', '#284f68', 'OPTICAL'],
];
let display,
  shopBrightness = 0.93;
// One shared 4 × 3 sheet. The red instance channel selects a shop window.
// Everything projecting beyond the glazing uses the regular 3D batches.
const localNames = {
  prague: 'Kavárna|POTRAVINY|KNIHY|OVOCE|Pekařství|MÓDA|CUKRÁRNA|HUDBA|BISTRO|KVĚTINY|HOLIČ|OPTIKA'.split(
    '|',
  ),
  lviv: 'Каварня|КРАМНИЦЯ|КНИГАРНЯ|ОВОЧІ|Пекарня|ОДЯГ|ЦУКЕРНЯ|ПЛАТІВКИ|ГАЛИЦЬКА КУХНЯ|КВІТИ|ЦИРУЛЬНЯ|ОПТИКА'.split(
    '|',
  ),
  berlin:
    'Kaffeehaus|FEINKOST|BÜCHER|OBST & GEMÜSE|Bäckerei|MODE|KONDITOREI|SCHALLPLATTEN|IMBISS|BLUMEN|FRISEUR|OPTIK'.split(
      '|',
    ),
  london:
    'The Tea Room|GROCERS|BOOKSELLERS|FRESH MARKET|The Bakehouse|TAILORS|PATISSERIE|RECORDS|FISH & CHIPS|FLORIST|BARBER|OPTICIANS'.split(
      '|',
    ),
  istanbul: 'Kahve|BÜFE|KİTAPÇI|MANAV|Fırın|MODA|PASTANE|PLAK|LOKANTA|ÇİÇEKÇİ|BERBER|OPTİK'.split('|'),
  tbilisi: 'კაფე|მაღაზია|წიგნები|ხილი|საცხობი|მოდა|საკონდიტრო|მუსიკა|სახინკლე|ყვავილები|სალონი|ოპტიკა'.split(
    '|',
  ),
  kyiv: [
    'Каштан',
    'ПРОДУКТИ',
    'КНИГИ',
    'ОВОЧІ',
    'Пекарня',
    'ОДЯГ',
    'КАВ’ЯРНЯ',
    'ПЛАТІВКИ',
    'ВАРЕНИЧНА',
    'КВІТИ',
    'ПЕРУКАРНЯ',
    'ОПТИКА',
  ],
  warsaw: [
    'Kawiarnia',
    'DELIKATESY',
    'KSIĘGARNIA',
    'WARZYWA',
    'Piekarnia',
    'MODA',
    'CUKIERNIA',
    'PŁYTY',
    'PIEROGARNIA',
    'KWIATY',
    'FRYZJER',
    'OPTYK',
  ],
};
function shopWindows(city) {
  const canvas = document.createElement('canvas');
  canvas.width = 2048;
  canvas.height = 768;
  const g = canvas.getContext('2d');
  const palette = ['#dba058', '#d5c6a8', '#b44834', '#6c8049', '#93b7ae', '#693633'];
  const rect = (x, y, w, h, c) => {
    g.fillStyle = c;
    g.fillRect(x, y, w, h);
  };
  for (const [i, [title, colour, text]] of shops.entries()) {
    const name = localNames[city]?.[i] ?? title;
    const tag =
      {
        kyiv: 'К И Ї В',
        warsaw: 'W A R S Z A W A',
        london: 'L O N D O N',
        berlin: 'B E R L I N',
        lviv: 'Л Ь В І В',
        prague: 'P R A H A',
        istanbul: 'İ S T A N B U L',
        tbilisi: 'თბილისი',
      }[city] ?? text;
    g.save();
    g.translate((i % 4) * 512, Math.floor(i / 4) * 256);
    rect(0, 0, 512, 256, colour);
    rect(5, 6, 502, 1, '#eaba83');
    g.fillStyle = '#ffeaca';
    g.textAlign = 'center';
    g.font =
      i % 4 === 0
        ? 'italic bold 39px Georgia, serif'
        : i % 3 === 0
          ? 'bold 32px Georgia, serif'
          : 'bold 31px Arial,sans-serif';
    g.fillText(name, 256, 40, 469);
    g.font = 'bold 10px Arial,sans-serif';
    g.fillText(tag, 256, 55, 410);
    const glow = g.createLinearGradient(0, 61, 0, 242);
    glow.addColorStop(0, '#1c2023');
    glow.addColorStop(0.26, i % 2 ? '#ae7140' : '#ba915b');
    glow.addColorStop(1, '#3d2824');
    rect(8, 63, 496, 174, glow);
    for (const base of [21, 309]) {
      if (i === 5 || i === 10) {
        for (let j = 0; j < 3; j++) {
          const x = base + 23 + 57 * j;
          rect(x, 125, 28, 76, palette[(j + i) % 6]);
          rect(x - 12, 124, 52, 20, palette[(j + i) % 6]);
          rect(x + 8, 110, 12, 15, '#e6b469');
        }
      } else {
        for (let y = 121; y < 220; y += 31) {
          rect(base, y, 172, 6, '#382622');
          for (let j = 0; j < 15; j++) {
            const h = 9 + ((j * 7 + y * 3 + i * 11) % 18);
            rect(base + j * 11 + 4, y - h, 9, h, palette[(j * y + i + j) % 6]);
            rect(base + j * 11 + 4, y - 8, 9, 3, '#fcdfa8');
          }
        }
      }
      for (let j = 0; j < 3; j++) {
        const x = base + 29 + j * 57;
        rect(x, 63, 2, 20, '#242019');
        const bloom = g.createRadialGradient(x, 87, 0, x, 87, 33);
        bloom.addColorStop(0, '#fff4ad');
        bloom.addColorStop(1, '#ffaf2800');
        rect(x - 33, 63, 66, 57, bloom);
        rect(x - 7, 83, 15, 6, '#fff4d7');
      }
    }
    rect(210, 70, 85, 171, '#211d1a');
    rect(218, 77, 69, 123, '#47372f');
    rect(229, 141, 45, 20, '#923329');
    g.font = 'bold 13px Arial';
    g.fillStyle = '#fff6d3';
    g.fillText(
      {
        kyiv: 'ВІДЧИНЕНО',
        lviv: 'ВІДЧИНЕНО',
        berlin: 'OFFEN',
        prague: 'OTEVŘENO',
        istanbul: 'AÇIK',
        tbilisi: 'ღიაა',
        warsaw: 'OTWARTE',
      }[city] ?? 'OPEN',
      252,
      156,
      42,
    );
    rect(8, 63, 496, 174, '#1a3a4866');
    for (let x = -50; x < 441; x += 144) {
      g.beginPath();
      g.moveTo(x + 96, 64);
      g.lineTo(x + 172, 64);
      g.lineTo(x + 59, 230);
      g.lineTo(x, 230);
      g.fillStyle = '#e0edef18';
      g.fill();
    }
    g.restore();
  }
  const map = new T.CanvasTexture(canvas);
  map.colorSpace = T.SRGBColorSpace;
  map.anisotropy = 4;
  const m = new T.MeshBasicMaterial({ map });
  m.color.setScalar(shopBrightness);
  m.onBeforeCompile = (s) => {
    s.vertexShader = s.vertexShader.replace(
      '#include <uv_vertex>',
      `
    #include <uv_vertex>
    float shopNo=floor(instanceColor.r*12.);
    vMapUv=(vec2(mod(shopNo,4.),2.-floor(shopNo/4.))+.007+.986*uv)/vec2(4.,3.);
   `,
    );
    s.fragmentShader = s.fragmentShader.replace('#include <color_fragment>', '');
  };
  return m;
}
export function shopLight(dark) {
  shopBrightness = 0.93 + dark * 0.63;
  if (display) display.color.setScalar(shopBrightness);
}

export function shopfront(draw, width, storey, variant, awning, porch) {
  const { B, C, add, plane, solid, lit, halo } = draw;
  display ??= shopWindows(draw.city);
  const id = variant % shops.length,
    paint = Number('0x' + shops[id][1].slice(1));
  const h = Math.min(3.8, storey - 0.08),
    trim = 0x212528,
    cream = 0xf8e9cb;
  const w = width - 0.19;
  B(0, h * 0.46, 0.125, w, h * 1.08, 0.29, paint);
  add(plane, 0, h * 0.5, 0.287, w - 0.18, h, 1, new T.Color((id + 0.5) / 12, 1, 1), display);
  B(0, h - 0.023, 0.37, w + 0.08, 0.18, 0.84, trim);
  B(0, h * 0.75, 0.34, w, 0.105, 0.37, trim);
  B(0, 0.19, 0.36, w, 0.37, 0.28, trim);
  B(0, 0.113, 0.57, w * 0.214, 0.193, 0.87, 0xaaa296);
  for (const sign of [-1, 1]) {
    B(sign * (w / 2 - 0.14), h * 0.46, 0.32, 0.25, h * 1.09, 0.31, paint);
    B(sign * w * 0.091, h * 0.383, 0.34, 0.107, h * 0.74, 0.16, trim);
    B(sign * w * 0.297, h * 0.38, 0.326, 0.075, h * 0.74, 0.1, trim);
    B(sign * 0.052 * w, 1.1, 0.45, 0.046, 0.46, 0.07, 0xd1ab72);
  }
  if (awning) {
    const count = Math.min(27, Math.floor(w / 0.56) * 2 + 1),
      step = w / count;
    for (let j = 0; j < count; j++) {
      const color = j % 2 ? cream : paint;
      B(
        -w * 0.5 + (j + 0.5) * step,
        h * 0.75 - 0.125,
        0.956,
        step + 0.006,
        0.075,
        1.36,
        color,
        solid,
        0,
        0.23,
      );
      B(-w * 0.5 + (j + 0.5) * step, h * 0.75 - 0.39, 1.606, step + 0.006, 0.22, 0.07, color);
    }
  } else {
    B(0, h * 0.75 - 0.08, 0.499, w - 0.48, 0.045, 0.068, 0xffe4a9, lit);
    if (porch)
      for (const sign of [-1, 1]) {
        B(w * 0.29 * sign, h + 0.21, 0.47, 0.063, 0.07, 0.95, trim);
        B(w * 0.29 * sign, h + 0.17, 0.94, 0.41, 0.14, 0.24, trim);
      }
  }
  add(plane, 0, 0.18, 1.9, w, 5.42, 1, 0xffae61, halo, 0, -Math.PI / 2);
  if (!porch) return;
  for (const sign of [-1, 1]) {
    const x = sign * (w * 0.5 - 0.58);
    B(x, 0.26, 0.97, 0.75, 0.53, 0.75, 0x473931);
    for (const f of [-0.17, 0, 0.17])
      C(x + f, 0.71, 0.97, 0.19, 0.43 + 0.34 * (1 - Math.abs(f) * 4), f ? 0x527438 : 0x719553);
  }
  if (id === 0 || id === 4 || id === 6 || id === 8) {
    const x = -w * 0.265;
    C(x, 0.77, 2.37, 0.49, 0.068, 0xb88350);
    C(x, 0.4, 2.37, 0.063, 0.76, trim);
    for (const f of [-1, 1]) {
      B(x + 0.75 * f, 0.49, 2.37, 0.43, 0.087, 0.48, paint);
      B(x + 0.95 * f, 0.738, 2.37, 0.07, 0.53, 0.49, paint);
      for (const s of [-1, 1]) B(x + 0.75 * f, 0.24, 2.37 + s * 0.19, 0.29, 0.48, 0.049, trim);
    }
  }
}

export function escapeStairs(draw, step, floors) {
  const { B, solid } = draw;
  const steel = 0x252628;
  const n = Math.min(floors, 9);
  for (let i = 1; i < n; i++) {
    const y = i * step + 0.04,
      sign = i % 2 ? 1 : -1;
    B(0, y, 0.73, 4.46, 0.12, 1.46, steel);
    for (const side of [-1, 1]) {
      B(side * 2.16, y + 1, 0.73, 0.072, 0.072, 1.46, steel);
      B(side * 2.16, y - 0.4, 0.64, 0.087, 0.079, 1.56, steel, solid, 0, -0.56);
      for (let j = 0; j < 4; j++) B(side * 2.16, y + 0.51, 0.25 + j * 0.38, 0.056, 1, 0.056, steel);
    }
    for (const h of [0.34, 1.02]) B(0, y + h, 1.434, 4.38, 0.056, 0.057, steel);
    for (let k = -7; k <= 7; k++) B(k * 0.305, y + 0.53, 1.434, 0.044, 1.02, 0.046, steel);
    if (i + 1 === n) continue;
    for (const f of [-1, 1]) {
      B(
        0,
        y + step * 0.5,
        0.73 + f * 0.42,
        Math.hypot(step, 3),
        0.13,
        0.08,
        steel,
        solid,
        0,
        0,
        sign * Math.atan2(step, 3),
      );
    }
    for (let k = 1; k < 12; k++)
      B(sign * (k * 0.25 - 1.5), y + (step * k) / 12, 0.73, 0.25, 0.063, 0.84, steel);
  }
  for (const f of [-1, 1]) B(1.5 + f * 0.32, step - 0.73, 1.61, 0.048, 2.86, 0.05, steel);
  for (let j = 0; j < 9; j++) B(1.5, step - 2.05 + j * 0.345, 1.61, 0.67, 0.05, 0.054, steel);
}
