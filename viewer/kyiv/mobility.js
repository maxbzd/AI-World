import * as T from '../vendor/three.module.min.js';
import { random } from './ground.js';
import { crossings, bridgeLane } from './river.js';
import { furnitureVertex, furnitureFragment } from './panorama.js';

// Distances along the route, in metres. Use the same samples for a deck,
// its lane offsets and all vehicles on it.
function path(points) {
  const segments = [];
  let length = 0;
  for (let i = 1; i < points.length; i++) {
    const [x, y, z] = points[i - 1],
      [u, v, w] = points[i];
    const d = Math.hypot(u - x, w - z);
    if (d < 0.01) continue;
    segments.push({
      x,
      y,
      z,
      dx: (u - x) / d,
      dy: (v - y) / d,
      dz: (w - z) / d,
      start: length,
      end: length + d,
    });
    length += d;
  }
  function at(distance, lateral = 0) {
    const t = ((distance % length) + length) % length;
    let l = 0,
      r = segments.length - 1;
    while (r > l) {
      const m = (l + r) >> 1;
      if (segments[m].end <= t) l = m + 1;
      else r = m;
    }
    const { x, y, z, dx, dy, dz, start } = segments[l],
      k = t - start;
    return [
      x + k * dx - lateral * dz,
      y + k * dy,
      z + k * dz + lateral * dx,
      -Math.atan2(dz, dx),
      Math.atan(dy),
    ];
  }
  return { length, at, segments };
}

// Twin fairways down the East River and along the Hudson. Each boat owns
// the same position and bearing as its wake in the surface shader.
const east = [
  [-535, -1303],
  [-1030, -1214],
  [-1450, -1015],
  [-1860, -623],
  [-2140, -354],
  [-2400, 235],
  [-2500, 520],
  [-2600, 525],
  [-2570, 185],
  [-2290, -438],
  [-1940, -695],
  [-1480, -1110],
  [-1160, -1245],
  [-535, -1362],
];
const west = [
  [-3580, -2400],
  [-3590, -1180],
  [-3510, -590],
  [-3395, -40],
  [-3500, 56],
  [-3720, -1090],
  [-3710, -2390],
];
function channel(list) {
  const curve = new T.CatmullRomCurve3(
    list.map(([x, z]) => new T.Vector3(x, 0, z)),
    true,
  );
  return path(curve.getSpacedPoints(360).map((v) => v.toArray()));
}
export function mobility(data, height, uniforms) {
  const group = new T.Group(),
    rand = random(4038);
  const box = new T.BoxGeometry(),
    hull = new T.CylinderGeometry(0.51, 0.41, 1, 14);
  const solid = new T.ShaderMaterial({
    uniforms,
    vertexShader: furnitureVertex,
    fragmentShader: furnitureFragment,
  });
  const lit = new T.ShaderMaterial({
    uniforms,
    vertexShader: furnitureVertex,
    fragmentShader: furnitureFragment,
    defines: { LUMINOUS: 1 },
  });
  const frame = new T.Object3D(),
    local = new T.Object3D(),
    matrix = new T.Matrix4(),
    color = new T.Color();
  // One extra batch for soft beams at night, projected onto each lane.
  const beam = new T.PlaneGeometry().rotateX(-Math.PI / 2);
  const glow = new T.ShaderMaterial({
    uniforms,
    transparent: true,
    depthWrite: false,
    blending: T.AdditiveBlending,
    vertexShader: `varying vec2 st;void main(){
      st=uv;
      gl_Position=projectionMatrix*viewMatrix*instanceMatrix*vec4(position,1.);
    }`,
    fragmentShader: `varying vec2 st;uniform float night,dusk;uniform vec4 weather;
      void main(){
        float spread=.21+st.x*.28;
        float taper=1.-smoothstep(.25,1.,abs(st.y-.5)/spread);
        float power=(night+.36*dusk)*(.3+.22*weather.y);
        gl_FragColor=vec4(1.,.86,.59,power*taper*pow(1.-st.x,1.7));
      }`,
  });
  const batches = new Map(),
    actors = [];
  function actor(pose, limit = 6000) {
    const a = { pose, parts: [], limit };
    actors.push(a);
    return a;
  }
  function piece(a, x, y, z, w, h, d, tint, light = false, geo = box) {
    const key = geo === beam ? 'beams' : light ? 'lights' : geo === hull ? 'boats' : 'paint';
    if (!batches.has(key)) batches.set(key, { geo, mat: geo === beam ? glow : light ? lit : solid, n: 0 });
    const b = batches.get(key);
    b.n++;
    local.position.set(x, y, z);
    local.scale.set(w, h, d);
    local.updateMatrix();
    a.parts.push({ b, transform: local.matrix.clone(), tint });
  }
  const decks = [];
  const paint = [0xeac44c, 0xf5a316, 0xefece0, 0xa34130, 0x8b9498, 0x313842, 0xe3e5eb, 0x384e69, 0x132434];
  const counts = { cars: 0, buses: 0, walkers: 0, signals: 0, ferries: 5, trains: 1 };
  function groundRoute(raw, raised) {
    const pts = [];
    let length = 0;
    for (let i = 0; i < raw.length; i += 2) {
      const x = raw[i] * 0.1,
        z = raw[i + 1] * 0.1;
      if (i) length += Math.hypot(x - raw[i - 2] * 0.1, z - raw[i - 1] * 0.1);
      pts.push([x, length, z]);
    }
    const line = path(pts);
    const result = [];
    for (const segment of line.segments) {
      const steps = Math.ceil((segment.end - segment.start) / (raised ? 24 : 38));
      for (let j = 0; j < steps; j++) {
        const t = segment.start + (j * (segment.end - segment.start)) / steps;
        const [x, , z] = line.at(t);
        result.push([
          x,
          height(x, z) + 0.33 + (raised ? Math.min(8.8, t * 0.082, (length - t) * 0.082) : 0),
          z,
        ]);
      }
    }
    const [x, , z] = pts.at(-1);
    result.push([x, height(x, z) + 0.33, z]);
    return path(result);
  }
  function lane(line, sign, offset, speed, spacing, signal = false) {
    const n = Math.max(1, Math.floor(line.length / spacing)),
      gap = line.length / n;
    const shift = rand() * gap,
      delay = rand() * 28;
    const stop = line.length * 0.5;
    // A full signal cycle advances an integral number of gaps. During
    // red only cars approaching the stop line queue, downstream traffic
    // continues. Release the queue smoothly in the next green interval.
    const cycleSpeed = (gap * Math.max(1, Math.round((speed * 28) / gap))) / 28;
    function advance(t, j) {
      if (!signal) return shift + j * gap + t * speed;
      const phase = (t + delay) % 28;
      const u = stop - 7 + j * gap + (t + delay - 17) * cycleSpeed;
      const dt = phase >= 17 ? phase - 17 : phase + 11;
      if (dt >= 17) return u;
      const release = dt <= 11 ? 1 : 1 - T.MathUtils.smoothstep(dt, 11, 17);
      const d = (((stop - 7 + dt * cycleSpeed - u) % line.length) + line.length + 0.01) % line.length;
      const blocked = Math.max(0, dt * cycleSpeed - d * (1 - 15 / gap));
      return u - blocked * release;
    }
    if (signal) {
      const [x, y, z, yaw] = line.at(stop, offset + sign * 3.1);
      const pole = actor(() => [x, y, z, yaw, 0], 2500);
      piece(pole, 0, 2.8, 0, 0.38, 5.6, 0.38, 0x29303a);
      piece(pole, 0, 5.1, 0, 1.3, 2.6, 1.3, 0xefaa26);
      piece(pole, 0, 5.7, 0, 1.55, 1.03, 1.55, (t) => ((t + delay) % 28 >= 17 ? 0xff3d17 : 0x39151b), true);
      piece(pole, 0, 4.46, 0, 1.55, 1.03, 1.55, (t) => ((t + delay) % 28 < 17 ? 0x45ff96 : 0x11382a), true);
      counts.signals++;
    }
    for (let j = 0; j < n; j++) {
      const bus = rand() < 0.064 && gap > 26,
        w = bus ? 11.5 : 4.9,
        d = bus ? 2.74 : 2.14;
      const a = actor(
        (t) => {
          const u = advance(t, j);
          const p = line.at(sign * u, offset);
          if (sign < 0) {
            p[3] += Math.PI;
            p[4] *= -1;
          }
          return p;
        },
        signal ? 2950 : 5550,
      );
      const tint = bus ? 0xe5ecf2 : paint[Math.floor(rand() * paint.length)];
      piece(a, 0, 0.74, 0, w, 1.33, d, tint);
      piece(a, -0.16, bus ? 1.99 : 1.59, 0, bus ? 11.05 : 2.93, bus ? 1.37 : 0.66, d * 0.94, 0x132d42);
      piece(a, -0.16, bus ? 2.82 : 1.96, 0, bus ? 11.51 : 2.38, 0.21, d * 0.94, tint);
      if (bus) piece(a, 0, 1.09, 0, w + 0.05, 0.48, d + 0.11, 0x1779ae);
      if (tint === 0xf5a316 || tint === 0xeac44c) piece(a, 0, 2.2, 0, 0.66, 0.34, 0.95, 0xffdd82, true);
      piece(a, w * 0.5 + 4.5, 0.21, 0, 9, 1, 5.2, 0xffffff, false, beam);
      piece(a, w * 0.51, 0.79, 0, 0.66, 0.48, d, 0xfff4bc, true);
      piece(a, -w * 0.51, 0.79, 0, 0.61, 0.46, d, 0xff3210, true);
      counts[bus ? 'buses' : 'cars']++;
    }
  }
  function people(line, n, offset = 0) {
    for (let j = 0; j < n; j++) {
      const sign = rand() < 0.5 ? -1 : 1,
        phase = rand() * line.length,
        speed = 1.15 + rand() * 0.69;
      const a = actor((t) => line.at(phase + t * speed * sign, offset + sign * 0.47), 1900);
      piece(a, 0, 0.98, 0, 0.65, 1.32, 0.75, paint[Math.floor(rand() * paint.length)]);
      piece(a, 0, 1.84, 0, 0.51, 0.51, 0.51, 0xd29e77);
      counts.walkers++;
    }
  }
  for (const [fast, one, raised, width, raw] of data.routes) {
    const r = groundRoute(raw, raised);
    if (raised) decks.push([r, width]);
    lane(r, 1, one ? 0 : width * 0.222, fast ? 15.2 : 7.75, fast ? 47 : 64, !fast && r.length > 215);
    if (!one) lane(r, -1, -width * 0.222, fast ? 14 : 6.5, fast ? 45 : 72);
  }
  for (const raw of data.walks) people(groundRoute(raw, false), 3);
  if (data.local) {
    counts.trains = counts.ferries = 0;
    for (const [points, width] of data.bridges) {
      const road = path(points);
      for (const side of [-1, 1])
        for (let k = 0; k < 3; k++)
          lane(road, side, (side * width * (k + 0.5)) / 6, 14 + 1.39 * k, 44 + 4 * k);
    }
  } else {
    for (const bridge of crossings) {
      for (const side of [-1, 1])
        for (const l of [3.6, 6.7, 9.7]) {
          lane(path(bridgeLane(bridge, side * l, height)), side, 0, 11 + l * 0.42, 41 + l);
        }
      people(path(bridgeLane(bridge, 0, height, -0.57)), 68);
    }
    const tracks = path(bridgeLane(crossings[1], -9, height, 8.83));
    for (let j = 0; j < 8; j++) {
      const a = actor((t) => tracks.at(t * 14.5 + 957 - j * 19.45), 3950);
      piece(a, 0, 1.7, 0, 18.9, 3.25, 3.1, 0xd6dfdd);
      piece(a, 0, 2, 0, 18.5, 1.25, 3.18, 0x283645);
      for (let k = -3; k <= 3; k++) piece(a, k * 2.54, 2, 0, 1.72, 0.92, 3.25, 0xffdb94, true);
      piece(a, 0, 3.5, 0, 15.3, 0.37, 2.18, 0x81959a);
    }
    const eastPath = channel(east),
      westPath = channel(west);
    for (let i = 0; i < 5; i++) {
      const size = [1, 0.63, 0.79, 1.49, 1.12][i],
        way = i === 3 ? westPath : eastPath;
      const wake = uniforms.vessels.value[i];
      const a = actor((t) => {
        const d = [1445, 1980, 690, 1020, 3640][i] + t * (i === 3 ? 10 : 8.4);
        const [x, , z] = way.at(d),
          p = way.at(d - 15),
          q = way.at(d + 15);
        const yaw = Math.atan2(p[2] - q[2], q[0] - p[0]);
        wake.set(x, z, yaw, size);
        return [x, 0.2 * Math.sin(t * 2 + i), z, yaw, 0.01 * Math.sin(i + t)];
      }, 11800);
      const add = (x, y, z, w, h, d, c, light = false, g = box) =>
        piece(a, x * size, y * size, z * size, w * size, h * size, d * size, c, light, g);
      add(0, 1, 0, 45, 4.4, 13, 0xecebe2, false, hull);
      add(-2, 3.5, 0, 31, 2.5, 10, 0xf6f5eb);
      add(-2, 4.5, 0, 31.4, 1.58, 10.4, 0x153d52);
      add(-2, 5.63, 0, 32, 0.94, 11, 0xfaf9ef);
      add(6, 6.97, 0, 8, 2, 8, 0x28556a);
      add(6, 8.12, 0, 9, 0.62, 9, 0xf4fbfe);
      add(-8, 7.6, 0, 4, 3.65, 4, i % 2 ? 0x329fb2 : 0xffb832);
      add(10, 8.9, 0, 0.69, 2.8, 0.69, 0xffedd4, true);
    }
  }
  for (const b of batches.values()) {
    b.mesh = new T.InstancedMesh(b.geo, b.mat, b.n);
    b.mesh.frustumCulled = false;
    b.mesh.instanceMatrix.setUsage(T.DynamicDrawUsage);
    group.add(b.mesh);
  }
  const frustum = new T.Frustum(),
    projection = new T.Matrix4(),
    bounds = new T.Sphere();
  function sync(t, r, eye, camera) {
    const beams = r < 3500 && (uniforms.night.value > 0.01 || uniforms.dusk.value > 0.01);
    if (camera)
      frustum.setFromProjectionMatrix(
        projection.multiplyMatrices(camera.projectionMatrix, camera.matrixWorldInverse),
      );
    for (const b of batches.values()) b.mesh.count = 0;
    for (const a of actors) {
      if (r > a.limit) continue;
      const [x, y, z, yaw, tilt] = a.pose(t);
      if (Math.hypot(x - eye.x, z - eye.z) > Math.min(a.limit * 1.44, r * 2.8 + 420)) continue;
      bounds.center.set(x, y, z);
      bounds.radius = a.limit > 10000 ? 42 : 16;
      if (camera && !frustum.intersectsSphere(bounds)) continue;
      frame.position.set(x, y, z);
      frame.rotation.set(0, yaw, tilt, 'YXZ');
      frame.updateMatrix();
      for (const { b, transform, tint } of a.parts) {
        if (b.geo === beam && !beams) continue;
        const m = b.mesh,
          i = m.count++;
        m.setMatrixAt(i, matrix.multiplyMatrices(frame.matrix, transform));
        m.setColorAt(i, color.setHex(typeof tint === 'function' ? tint(t) : tint));
      }
    }
    for (const { mesh } of batches.values()) {
      mesh.visible = mesh.count > 0;
      if (!mesh.visible) continue;
      mesh.instanceMatrix.clearUpdateRanges();
      mesh.instanceMatrix.addUpdateRange(0, mesh.count * 16);
      mesh.instanceMatrix.needsUpdate = true;
      if (mesh.instanceColor) {
        mesh.instanceColor.clearUpdateRanges();
        mesh.instanceColor.addUpdateRange(0, mesh.count * 3);
        mesh.instanceColor.needsUpdate = true;
      }
    }
  }
  return { group, sync, decks, counts };
}
