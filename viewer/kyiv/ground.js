import { streetMaterial } from './streetscape.js';
import { city, isKyiv } from './cities.js';
import { dampSurface } from './weather.js';
import { squareHeight, squarePaint } from './squareMap.js';
import * as T from '../vendor/three.module.min.js';

export const root = isKyiv ? './data/kyiv2019/' : './data/atlas/' + city + '/';
// One request serves up to 16 adjacent tiles. Consumers cancel independently.
const groups = new Map();
export async function readCell(id, signal) {
  if (isKyiv) return read(id + '.bin', signal);
  const name =
    'g' +
    id
      .split('_')
      .map((v) => Math.floor(+v / 4))
      .join('_') +
    '.bin';
  if (!groups.has(name)) {
    const promise = read(name).catch((e) => {
      groups.delete(name);
      throw e;
    });
    groups.set(name, promise);
    if (groups.size > 10) groups.delete(groups.keys().next().value);
  }
  const group = await groups.get(name);
  signal.throwIfAborted();
  if (!group[id]) throw Error('Нет участка ' + id);
  return group[id];
}
export async function read(name, signal) {
  const r = window.kyivFiles
    ? new Response(Uint8Array.from(atob(window.kyivFiles[name]), (c) => c.charCodeAt(0)))
    : await fetch(root + name, { signal });
  if (!r.ok) throw Error(name + ' · HTTP ' + r.status);
  if (name.endsWith('.json')) return r.json();
  if (
    name === 'coverage.bin' ||
    name === 'pavement.bin' ||
    name === 'buildings3d.bin' ||
    name === 'skyline.bin' ||
    name === 'lights.bin' ||
    name === 'avenues.bin'
  )
    return new Uint8Array(
      await new Response(r.body.pipeThrough(new DecompressionStream('gzip'))).arrayBuffer(),
    );
  if (name === 'relief.bin') return new Uint8Array(await r.arrayBuffer());
  return new Response(r.body.pipeThrough(new DecompressionStream('gzip'))).json();
}
export const clamp = (x, a, b) => Math.min(b, Math.max(a, x));
export function random(n) {
  let state = n | 0;
  return () => (state = (Math.imul(1664525, state) + 1013904223) >>> 0) / 4294967296;
}
export function makeGround(idx, dem) {
  const { half: H, size: S } = idx,
    step = idx.step || 40,
    n = (H * 2) / step + 1;
  function height(x, z) {
    const a = clamp((x + H) / step, 0, n - 1.001),
      b = clamp((z + H) / step, 0, n - 1.001),
      i = Math.floor(a),
      j = Math.floor(b),
      k = i + j * n,
      u = a - i,
      v = b - j;
    const value =
      (dem[k] * (1 - u) + dem[k + 1] * u) * (1 - v) + (dem[k + n] * (1 - u) + dem[k + n + 1] * u) * v;
    return isKyiv ? squareHeight(x, z, value - 90) : value * idx.scale;
  }
  function mesh(x, z, s, steps, map, off = 0) {
    const g = new T.PlaneGeometry(s, s, steps, steps).rotateX(-Math.PI / 2);
    const p = g.attributes.position;
    for (let j = 0; j < p.count; j++) p.setY(j, height(x + p.getX(j), z + p.getZ(j)) + off);
    g.computeVertexNormals();
    map.colorSpace = T.SRGBColorSpace;
    map.anisotropy = 4;
    const m = new T.MeshLambertMaterial({ map });
    const o = new T.Mesh(g, m);
    o.position.set(x, 0, z);
    o.receiveShadow = true;
    return o;
  }
  function tile(data, i, j, near, winter) {
    const canvas = document.createElement('canvas'),
      res = near ? 2048 : 512;
    canvas.width = canvas.height = res;
    const g = canvas.getContext('2d'),
      x = i * S,
      z = j * S;
    g.fillStyle = winter ? '#dde6eb' : city === 'newyork' ? '#aca59b' : '#aaa986';
    g.fillRect(0, 0, res, res);
    g.scale(res / S, res / S);
    g.translate(-x, -z);
    const tint = {
      residential: '#bdb6a7',
      industrial: '#aeaa9f',
      parking: '#888786',
      plaza: '#c3b9ac',
      sport: '#76996a',
      park: '#81a451',
      wood: '#577540',
      sand: '#eac78b',
      water: '#347f91',
    };
    function path(a) {
      g.moveTo(a[0] / 10, a[1] / 10);
      for (let k = 2; k < a.length; k += 2) g.lineTo(a[k] / 10, a[k + 1] / 10);
    }
    for (const [type, ...rings] of data.a) {
      g.beginPath();
      for (const p of rings) {
        path(p);
        g.closePath();
      }
      g.fillStyle = winter && type !== 'water' ? '#e3eaf0' : tint[type];
      g.fill('evenodd');
    }
    g.lineCap = 'round';
    g.lineJoin = 'round';
    const roads = data.r
      .filter(
        (a) =>
          !(
            isKyiv &&
            a[2] &&
            (a[3] === 'Метро міст' ||
              (a[0] === 'footway' &&
                a[4][0] > 21000 &&
                a[4][0] < 28700 &&
                Math.abs(a[4][1] + 43780 + 0.435 * (a[4][0] - 21210)) < 350))
          ),
      )
      .map(([kind, width, bridge, name, pts, one]) => ({
        kind,
        w: width / 10,
        bridge,
        pts,
        one,
        rail: ['rail', 'tram', 'light_rail'].includes(kind),
        walk: ['path', 'footway', 'steps', 'cycleway', 'pedestrian'].includes(kind),
      }));
    roads.sort((a, b) => a.bridge - b.bridge || b.walk - a.walk || a.rail - b.rail || a.w - b.w);
    function stroke(pts, w, c, dash = []) {
      g.beginPath();
      path(pts);
      g.lineWidth = w;
      g.strokeStyle = c;
      g.setLineDash(dash);
      g.stroke();
    }
    for (const layer of [0, 1]) {
      const list = roads.filter((r) => r.bridge === layer);
      for (const { pts, w, rail, walk } of list) {
        if (walk) stroke(pts, w, winter ? '#ced6d7' : '#c7bdab');
        else if (!rail) {
          stroke(pts, w + (w >= 5 ? 5 : 1.3), winter ? '#f1f6ff' : '#a49f96');
          stroke(pts, w + 0.65, '#d8cebc');
        }
      }
      for (const { pts, w, rail, walk } of list)
        if (!walk && !rail) stroke(pts, w, winter ? '#6c7278' : w > 5 ? '#515157' : '#746f6b');
      for (const { pts, w, rail, walk, one } of list) {
        if (rail) {
          if (w > 2.9) stroke(pts, w, '#766e64');
          stroke(pts, 1.7, '#383735');
          stroke(pts, 1.24, '#99938a');
          stroke(pts, 0.94, '#565352');
        } else if (!walk && near && w >= 5.5) {
          stroke(pts, 0.16, '#ded9c7', one || w < 9 ? [3, 4] : []);
          if (w > 9) {
            for (let k = 2; k < pts.length; k += 2) {
              const u = pts[k - 2],
                v = pts[k - 1],
                dx = pts[k] - u,
                dz = pts[k + 1] - v,
                len = Math.hypot(dx, dz);
              if (!len) continue;
              for (const side of [-1, 1]) {
                let a = (-dz / len) * side * w * 2.5,
                  b = (dx / len) * side * w * 2.5;
                stroke([u + a, v + b, u + dx + a, v + dz + b], 0.12, '#efe8d9', [3.4, 4.2]);
              }
            }
          }
        }
      }
    }
    if (isKyiv && i === -1 && j === -9) squarePaint(g, winter);
    const out = mesh(
      x + S / 2,
      z + S / 2,
      S,
      i === -1 && j === -9 ? 128 : near ? 32 : 16,
      new T.CanvasTexture(canvas),
    );
    out.material.onBeforeCompile = (s) => {
      s.vertexShader =
        'varying vec3 wp;\n' +
        s.vertexShader.replace(
          '#include <begin_vertex>',
          '#include <begin_vertex>\n wp=(modelMatrix*vec4(position,1.)).xyz;',
        );
      s.fragmentShader =
        'varying vec3 wp;\n' +
        s.fragmentShader.replace(
          '#include <opaque_fragment>',
          `
       vec2 p=wp.xz;
       float grit=fract(52.982*fract(dot(floor(p*11.),vec2(.06711,.005837))));
       float variation=sin(.38*p.x+.6*sin(p.y))*cos(.65*p.y);
       outgoingLight*=.94+(.16*(grit-.5)+.05*variation)*(1.-smoothstep(34.,140.,distance(wp,cameraPosition)));
       if(diffuseColor.b>diffuseColor.r*1.9){
        float waves=sin(.91*p.y+sin(.95*p.x)+1.85*variation)+.48*cos(p.x*1.62+p.y*.51);
        outgoingLight*=.83+.045*waves;
        outgoingLight+=vec3(.016,.025,.028)*max(0.,waves);
       }
       #include <opaque_fragment>`,
        );
      streetMaterial(s);
      dampSurface(s);
    };
    return out;
  }
  return { height, mesh, tile };
}
