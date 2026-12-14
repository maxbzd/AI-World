import * as T from '../vendor/three.module.min.js';

// A single batch per shape and finish, including the small joinery and tableware.
export function atelier(scene, seed) {
  let s = seed | 0;
  function random() {
    s = (Math.imul(1664525, s) + 1013904223) | 0;
    return (s >>> 0) / 4294967296;
  }
  const box = new T.BoxGeometry(),
    ball = new T.SphereGeometry(0.5, 12, 9),
    column = new T.CylinderGeometry(0.5, 0.5, 1, 24),
    shade = new T.CylinderGeometry(0.22, 0.5, 1, 32),
    plane = new T.PlaneGeometry(),
    ring = new T.TorusGeometry(0.47, 0.03, 7, 32);
  const matte = new T.MeshStandardMaterial({ roughness: 0.8 }),
    silk = new T.MeshStandardMaterial({ roughness: 0.32, metalness: 0.18 }),
    lit = new T.MeshBasicMaterial();
  const batches = new Map(),
    temp = new T.Object3D(),
    assets = new Set([box, ball, column, shade, plane, ring, matte, silk, lit]);
  function put(g, x, y, z, w, h, d, c, m = matte, ry = 0, rx = 0, rz = 0) {
    assets.add(m);
    if (!batches.has(m)) batches.set(m, new Map());
    const shapes = batches.get(m);
    if (!shapes.has(g)) shapes.set(g, []);
    temp.position.set(x, y, z);
    temp.scale.set(w, h, d);
    temp.rotation.set(rx, ry, rz, 'YXZ');
    temp.updateMatrix();
    shapes.get(g).push([temp.matrix.clone(), new T.Color(c)]);
  }
  const B = (...a) => put(box, ...a),
    E = (...a) => put(ball, ...a),
    C = (x, y, z, r, h, c, m, rx = 0) => put(column, x, y, z, 2 * r, h, 2 * r, c, m, 0, rx),
    cone = (x, y, z, r, h, c, m, rx = 0) => put(shade, x, y, z, 2 * r, h, 2 * r, c, m, 0, rx),
    P = (x, y, z, w, h, m, ry = 0, rx = 0) => put(plane, x, y, z, w, h, 1, 0xffffff, m, ry, rx);
  function print(w, h, fn, basic = false, alpha = false) {
    const a = document.createElement('canvas');
    a.width = w;
    a.height = h;
    fn(a.getContext('2d'), w, h);
    const map = new T.CanvasTexture(a);
    map.colorSpace = T.SRGBColorSpace;
    map.anisotropy = 4;
    const M = basic ? T.MeshBasicMaterial : T.MeshStandardMaterial;
    const m = new M({ map, transparent: alpha, depthWrite: !alpha });
    assets.add(map);
    assets.add(m);
    return m;
  }
  const blob = print(
    128,
    128,
    (c) => {
      const g = c.createRadialGradient(64, 64, 0, 64, 64, 64);
      for (const [t, a] of [
        [0, 0.73],
        [0.45, 0.51],
        [0.75, 0.16],
        [1, 0],
      ])
        g.addColorStop(t, 'rgba(25,11,8,' + a + ')');
      c.fillStyle = g;
      c.fillRect(0, 0, 128, 128);
    },
    true,
    true,
  );
  function shadow(x, z, w, d, y = 0.009) {
    P(x, y, z, w, d, blob, 0, -Math.PI / 2);
  }
  function flush(parent = scene) {
    for (const [m, shapes] of batches)
      for (const [g, items] of shapes) {
        const mesh = new T.InstancedMesh(g, m, items.length);
        items.forEach(([matrix, color], i) => {
          mesh.setMatrixAt(i, matrix);
          mesh.setColorAt(i, color);
        });
        mesh.receiveShadow = mesh.castShadow = !m.isMeshBasicMaterial && !m.transparent;
        parent.add(mesh);
        assets.add(mesh);
      }
    batches.clear();
  }
  return {
    B,
    C,
    E,
    P,
    cone,
    shadow,
    print,
    random,
    silk,
    lit,
    flush,
    hoop: (x, y, z, d, c, ry = 0, rx = 0) => put(ring, x, y, z, d, d, d, c, silk, ry, rx),
    dispose() {
      for (const item of assets) item.dispose();
      assets.clear();
    },
  };
}

export function parquet({ print, random }, tile) {
  return print(1536, 1024, (c, w, h) => {
    c.fillStyle = '#503228';
    c.fillRect(0, 0, w, h);
    c.translate(w / 2, h / 2);
    c.rotate(Math.PI / 4);
    for (let i = -26; i < 26; i++)
      for (let j = -8; j < 8; j++) {
        const u = 40,
          x = i * u - j * 4 * u,
          y = i * u + j * 4 * u;
        for (const r of [0, 1]) {
          c.save();
          c.translate(x + (r ? 8 * u : 0), y);
          c.rotate((r * Math.PI) / 2);
          c.fillStyle = 'hsl(' + (22 + random() * 9) + ' 43% ' + (41 + random() * 19) + '%)';
          c.fillRect(0, 0, 159, 39);
          for (let k = 0; k < 24; k++) {
            c.fillStyle = random() < 0.5 ? '#4a261419' : '#ffedd01a';
            c.fillRect(random() * 58, random() * 39, 50 + random() * 50, random() * 2);
          }
          c.restore();
        }
      }
    if (tile) {
      c.setTransform(1, 0, 0, 1, 0, 0);
      for (let i = 0; i < 24; i++)
        for (let j = 0; j < 6; j++) {
          c.fillStyle = '#eee2c9';
          c.fillRect(64 * i, 64 * j, 63, 63);
          c.fillStyle = '#245357';
          c.save();
          c.translate(64 * i + 32, 64 * j + 32);
          for (let a = 0; a < 4; a++) {
            c.rotate(Math.PI / 2);
            c.beginPath();
            c.moveTo(-14, 0);
            c.lineTo(0, -29);
            c.lineTo(14, 0);
            c.fill();
            c.fillRect(22, 22, 10, 10);
          }
          c.fillStyle = '#c38442';
          c.fillRect(-5, -5, 10, 10);
          c.restore();
        }
    }
  });
}

export function skylinePrint({ print, random }, night) {
  return print(
    512,
    768,
    (c, w, h) => {
      const g = c.createLinearGradient(0, 0, 0, h);
      g.addColorStop(0, night ? '#1a305c' : '#80cbf2');
      g.addColorStop(0.62, night ? '#a26789' : '#fff5ce');
      g.addColorStop(1, night ? '#222b48' : '#96b1b2');
      c.fillStyle = g;
      c.fillRect(0, 0, w, h);
      for (let j = 0; j < 3; j++)
        for (let x = -9; x < w; ) {
          let y = 240 + j * 141 + random() * 207,
            b = 50 + random() * 97;
          c.fillStyle = (night ? ['#555578', '#3e4361', '#1b2d47'] : ['#c8dadd', '#a6c2cc', '#7899ab'])[j];
          c.fillRect(x, y, b, h - y);
          c.fillRect(x + 12, y - 15, 23, 15);
          for (let u = x + 9; u < x + b - 10; u += 19)
            for (let v = y + 12; v < h; v += 29) {
              c.fillStyle = night && random() < 0.43 ? '#ffca78' : '#fbfcff66';
              c.fillRect(u, v, 10, 16);
            }
          x += b + 2;
        }
      c.fillStyle = '#ffffff22';
      c.beginPath();
      c.moveTo(0, 0);
      c.lineTo(400, 0);
      c.lineTo(0, 576);
      c.fill();
    },
    true,
  );
}

export function poster({ print }, index) {
  return print(384, 512, (c, w, h) => {
    c.fillStyle = ['#fff1d2', '#df854a', '#70aca6'][index];
    c.fillRect(0, 0, w, h);
    c.fillStyle = index ? '#ffe4aa' : '#dc5b33';
    c.beginPath();
    c.arc(224, 173, 103, 0, 7);
    c.fill();
    for (let i = 0; i < 4; i++) {
      c.fillStyle = ['#c5ac71', '#5d9d8a', '#22605d', '#102f38'][i];
      c.beginPath();
      c.moveTo(0, h);
      for (let x = 0; x < 400; x++) c.lineTo(x, 264 + i * 47 + 53 * Math.sin(x / 98 + i * 2 + index));
      c.lineTo(w, h);
      c.fill();
    }
    c.fillStyle = '#ffe1a4';
    c.textAlign = 'center';
    c.font = 'bold 23px sans-serif';
    c.fillText(['S O L', 'M A R E', 'L U N A'][index], 192, 481);
  });
}
