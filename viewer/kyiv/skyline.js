import { crownTexture } from './canopy.js';
import { borough } from './borough.js';
import { mobility } from './mobility.js';
import { compositor } from './composite.js';
import { ripples } from './ripples.js';
import { survey } from './survey.js';
import { waterfront } from './shore.js';
import { windows } from './windows.js';
import { city, profile } from './cities.js';
import { climate } from './weather.js';
import * as T from '../vendor/three.module.min.js';
import * as aerial from './panorama.js';
import { read, root } from './ground.js';

// Share atmospheric scattering with the city. Preserve the separate
// street materials so descending from a panorama restores local lighting.
function styleLandmarks(group, uniforms) {
  const stone = new T.ShaderMaterial({
    uniforms,
    defines: { MONUMENT: 1 },
    vertexShader: aerial.furnitureVertex,
    fragmentShader: aerial.furnitureFragment,
  });
  const lights = new T.ShaderMaterial({
    uniforms,
    defines: { LUMINOUS: 1 },
    vertexShader: aerial.furnitureVertex,
    fragmentShader: aerial.furnitureFragment,
  });
  const changes = [];
  group.traverse((o) => {
    if (!o.isMesh) return;
    const street = o.material;
    if (o.isInstancedMesh) changes.push([o, street, street.isMeshBasicMaterial ? lights : stone]);
    else if (street.isShaderMaterial && street.uniforms.offices) {
      changes.push([
        o,
        street,
        new T.ShaderMaterial({
          vertexShader: street.vertexShader,
          fragmentShader: street.fragmentShader,
          defines: { AERIAL: 1 },
          uniforms: { ...street.uniforms, ...uniforms },
        }),
      ]);
    }
  });
  let current = false;
  return (wide) => {
    if (wide === current) return;
    for (const [mesh, local, distant] of changes) mesh.material = wide ? distant : local;
    current = wide;
  };
}

// One instance per building. Split into 2.5 km sectors so a view across the river
// does not submit the entire city. The index is loaded only on the first wide shot.
export async function skyline(idx, height, mesh, landmarks) {
  const [bytes, lights, roads, coast, models, atlas, paving, flow, coverage] = await Promise.all([
    read('skyline.bin'),
    read('lights.bin'),
    read('avenues.bin'),
    read('shore.bin'),
    city === 'newyork' ? read('buildings3d.bin') : null,
    new T.TextureLoader().loadAsync(window.kyivPanorama ?? root + 'panorama.png'),
    read('pavement.bin'),
    city === 'newyork' ? read('life.bin') : null,
    city === 'newyork' ? read('coverage.bin') : null,
  ]);
  const raw = new DataView(bytes.buffer, bytes.byteOffset, bytes.byteLength);
  if (raw.byteLength !== (idx.proxies ?? idx.counts.buildings) * 8) throw Error('Повреждены данные панорамы');
  const unitSize = idx.unit || 1,
    group = new T.Group(),
    blocks = new Map();
  const canvas = document.createElement('canvas');
  canvas.width = canvas.height = 2048;
  const g = canvas.getContext('2d'),
    S = idx.half * 2;
  g.scale(2048 / S, 2048 / S);
  g.translate(idx.half, idx.half);
  g.fillStyle = g.strokeStyle = 'white';
  g.lineWidth = 50;
  for (const [, , parts] of idx.border ? [[0, 0, idx.border]] : idx.districts)
    for (const p of parts) {
      g.beginPath();
      g.moveTo(p[0], p[1]);
      for (let i = 2; i < p.length; i += 2) g.lineTo(p[i], p[i + 1]);
      g.closePath();
      g.fill();
      g.stroke();
    }
  const terrain = mesh(0, 0, S, 256, atlas);
  atlas.colorSpace = T.NoColorSpace;
  atlas.anisotropy = 1;
  // A local road mask keeps painted surfaces separate from the blurred light map.
  const header = new DataView(roads.buffer, roads.byteOffset, 12);
  const pixels = header.getUint32(8, true);
  if (!pixels || roads.length !== pixels * pixels + 12) throw Error('Повреждена карта улиц');
  const avenues = new T.DataTexture(roads.subarray(12), pixels, pixels, T.RedFormat);
  avenues.generateMipmaps = true;
  avenues.minFilter = T.LinearMipmapLinearFilter;
  avenues.magFilter = T.LinearFilter;
  avenues.anisotropy = 4;
  avenues.needsUpdate = true;
  const h = new DataView(paving.buffer, paving.byteOffset, 20);
  const n = h.getUint32(8, true),
    step = h.getUint32(12, true),
    trees = h.getUint32(16, true);
  if (!n || !step || paving.length !== 20 + 6 * trees + n * n * 2)
    throw Error('Повреждены данные покрытия улиц');
  coast.streetTrees = new Int16Array(paving.buffer, paving.byteOffset + 20, trees * 3);
  const pavement = new T.DataTexture(paving.subarray(20 + 6 * trees), n, n, T.RGFormat);
  pavement.minFilter = T.LinearMipmapLinearFilter;
  pavement.magFilter = T.LinearFilter;
  pavement.generateMipmaps = true;
  pavement.anisotropy = 4;
  pavement.needsUpdate = true;
  // Use the same pigments as street-level buildings. The aerial shaders
  // work in display space, whereas the Three.js materials work in linear RGB.
  const srgb = (hex) => new T.Color(hex).convertLinearToSRGB();
  const roofs = profile.roofs || [0x4b6766, 0x5b7374, 0x884d38, 0x52606a];
  const walls = profile.walls || [0xe2b074, 0xf1d39e, 0xcb876c, 0xb2c2ad];
  const pitched = {
    kyiv: 0.43,
    london: 0.68,
    prague: 0.89,
    berlin: 0.53,
    warsaw: 0.49,
    lviv: 0.73,
    tbilisi: 0.77,
    istanbul: 0.78,
    newyork: 0,
  };
  const uniforms = {
    valleySoil: { value: city === 'tbilisi' ? 1 : 0 },
    roofPaint: { value: roofs.slice(0, 4).map(srgb) },
    wallPaint: { value: walls.slice(0, 4).map(srgb) },
    pitched: { value: pitched[city] },
    crownAtlas: { value: city === 'newyork' ? crownTexture() : null },
    nearMap: { value: null },
    nearBounds: { value: new T.Vector3() },
    revision: { value: 0 },
    tideBounds: { value: new T.Vector3(h.getInt32(0, true), h.getInt32(4, true), n * step) },
    elapsed: { value: 0 },
    vessels: { value: Array.from({ length: 5 }, () => new T.Vector4(0, 0, 0, 1)) },
    ripples: { value: ripples },
    pavement: { value: pavement },
    pavingBounds: { value: new T.Vector3(h.getInt32(0, true), h.getInt32(4, true), n * step) },
    avenues: { value: avenues },
    avenueBounds: { value: new T.Vector3(header.getInt32(0, true), header.getInt32(4, true), pixels * 4) },
    sunDepth: { value: null },
    sunProjection: { value: new T.Matrix4() },
    shadowStrength: { value: 0 },
    mirrored: { value: null },
    mirrorProjection: { value: new T.Matrix4() },
    mirrorAmount: { value: 0 },
    ...climate,
    offices: { value: windows },
    atlas: { value: atlas },
    boundary: { value: new T.CanvasTexture(canvas) },
    span: { value: S },
    manhattan: { value: city === 'newyork' ? 1 : 0 },
    sunlight: { value: new T.Vector3() },
    night: { value: 0 },
    season: { value: 1 },
    dusk: { value: 0 },
    radius: { value: 0 },
    scale: { value: 0 },
    power: { value: 0 },
  };
  terrain.material.dispose();
  terrain.material = new T.ShaderMaterial({
    uniforms,
    vertexShader: aerial.terrainVertex,
    fragmentShader: aerial.terrainFragment,
  });
  // Match the actual terrain triangles (rather than a denser source DEM).
  function surfaceY(x, z) {
    const u = (x / S + 0.5) * 256,
      v = (z / S + 0.5) * 256;
    const a = Math.floor(u),
      b = Math.floor(v),
      i = a + b * 257;
    const f = u - a,
      g = v - b,
      h = terrain.geometry.attributes.position;
    return f + g < 1
      ? h.getY(i) * (1 - f - g) + h.getY(i + 1) * f + h.getY(i + 257) * g
      : h.getY(i + 258) * (f + g - 1) + h.getY(i + 1) * (1 - g) + h.getY(i + 257) * (1 - f);
  }
  const actors = flow ? mobility(flow, surfaceY, uniforms) : null;
  if (actors) {
    coast.decks3d = actors.decks;
    coast.spaces = flow.spaces;
    coast.surfaceY = surfaceY;
  }
  const { surface, edge, props, coastMask } = waterfront(coast, height, uniforms);
  if (actors) {
    group.userData.live = compositor(surface, actors, uniforms);
    group.userData.style = styleLandmarks(landmarks, uniforms);
  }
  terrain.renderOrder = -2;
  group.add(terrain, surface, edge);
  const sky = new T.Mesh(
    new T.SphereGeometry(1, 48, 28),
    new T.ShaderMaterial({
      uniforms,
      vertexShader: aerial.skyVertex,
      fragmentShader: aerial.skyFragment,
      depthWrite: false,
      depthTest: false,
      side: T.BackSide,
    }),
  );
  sky.frustumCulled = false;
  sky.renderOrder = -3;
  group.add(sky);
  const lamps = streetLights(lights, height, uniforms, unitSize);
  group.add(lamps);
  const detailed = models ? survey(models, height, uniforms, group, idx.proxies) : null;
  for (let i = 0; i < raw.byteLength; i += 8) {
    const x = raw.getInt16(i, true) * unitSize,
      z = raw.getInt16(i + 2, true) * unitSize,
      context = i / 8 >= idx.contextStart,
      sector = detailed?.replaced[i / 8],
      id = sector
        ? 200000 + sector
        : (context ? 100000 : 0) + Math.floor(x / 2500) * 100 + Math.floor(z / 2500);
    if (city === 'tbilisi' && x === -1875 && z === 4011 && raw.getUint8(i + 6) === 255) continue;
    // The original bridge piers are represented by the suspension assemblies.
    if (
      city === 'newyork' &&
      x > -1650 &&
      x < -770 &&
      z > -1410 &&
      z < -760 &&
      (raw.getUint8(i + 6) === 84 || raw.getUint8(i + 6) === 98)
    )
      continue;
    // Dense residential blocks remain in the raster at this scale.
    if (idx.proxies > 260000 && raw.getUint8(i + 6) < 13 && raw.getUint8(i + 4) * raw.getUint8(i + 5) < 275)
      continue;
    if (!blocks.has(id)) blocks.set(id, []);
    blocks.get(id).push(i);
  }
  const cube = house(),
    mat = new T.ShaderMaterial({
      uniforms,
      vertexShader: aerial.blockVertex,
      fragmentShader: aerial.blockFragment,
    }),
    unit = new T.Object3D(),
    tint = new T.Color();
  const slots = coverage ? new Uint32Array(idx.baseCount) : null,
    batches = [];
  for (const [id, ids] of blocks) {
    // Sort by projected size. A single count change hides subpixel geometry;
    // small footprints remain visible on the terrain texture.
    const weight = (i) =>
      Math.max(raw.getUint8(i + 6) * 1.5, Math.sqrt(raw.getUint8(i + 4) * raw.getUint8(i + 5)));
    ids.sort((a, b) => weight(b) - weight(a));
    const batch = new T.InstancedMesh(cube, mat, ids.length);
    batch.userData.context = id > 90000 && id < 200000;
    batch.userData.survey = id > 200000 ? detailed.sectors[id - 200000].mesh : null;
    batch.userData.tiers = [0, 10, 23, 38].map((min) => ids.filter((i) => weight(i) >= min).length);
    ids.forEach((i, k) => {
      const x = raw.getInt16(i, true) * unitSize,
        z = raw.getInt16(i + 2, true) * unitSize,
        h = idx.high?.[i / 8] ?? raw.getUint8(i + 6);
      unit.position.set(x, height(x, z) + h * 0.5 - 2, z);
      unit.rotation.y = (-raw.getUint8(i + 7) * Math.PI) / 255;
      unit.scale.set(raw.getUint8(i + 4), h + 4, raw.getUint8(i + 5));
      unit.updateMatrix();
      if (slots && i / 8 < slots.length) slots[i / 8] = 1 + (batches.length << 16) + k;
      batch.setMatrixAt(k, unit.matrix);
      batch.setColorAt(k, tint.setScalar(((i / 8) * 0.618033989) % 1));
    });
    batch.computeBoundingSphere();
    batches.push(batch);
    group.add(batch);
  }
  group.userData.sync = (season, dark, distance, time, pixels, eye) => {
    sky.visible = distance < 16000;
    edge.visible = distance < 15000;
    props.visible = distance < 9500;
    for (const b of props.children) {
      const range = eye.distanceTo(b.boundingSphere.center) - b.boundingSphere.radius;
      b.visible = range < Math.min(7800, distance * 2.5);
      const crowns = b.userData.crowns;
      if (crowns) {
        const r = Math.max(distance, range);
        b.count = crowns[r > 5100 ? 3 : r > 2600 ? 2 : r > 1450 ? 1 : 0];
      }
    }
    detailed?.sectors.forEach(({ mesh, x, z }) => {
      const range = Math.hypot(x - eye.x, z - eye.z);
      mesh.visible = distance < 7600 && range < Math.min(7100, distance * 1.92 + 1080);
      for (const child of mesh.children) child.visible = range < 2420 && distance < 2850;
    });
    const tier = distance > 28000 ? 3 : distance > 12000 ? 2 : distance > 5200 ? 1 : 0;
    for (const b of group.children)
      if (b.isInstancedMesh) {
        const bound = b.boundingSphere;
        const range = eye.distanceTo(bound.center) - bound.radius;
        const far = range > distance * 2.62 ? 3 : range > distance * 1.65 ? 2 : 0;
        b.count = b.userData.tiers[Math.max(far, tier)];
        b.visible =
          !b.userData.survey?.visible &&
          (!b.userData.context || distance <= 16000) &&
          (distance > 9500 || range < distance * 4.1);
      }
    const angle = ((time - 6) * Math.PI) / 12;
    uniforms.sunlight.value
      .set(Math.cos(angle) * 435, Math.max(0.27, Math.sin(angle)) * 510, 270)
      .normalize();
    uniforms.season.value = season;
    uniforms.night.value = dark;
    uniforms.dusk.value = (1 - dark) * Math.min(1, Math.max(0, 1 - (Math.sin(angle) - 0.05) * 1.55));
    uniforms.radius.value = distance;
    uniforms.scale.value = pixels * 1.34;
    uniforms.power.value =
      Math.min(1, dark * 1.32 + 0.13 * uniforms.dusk.value) *
      (1 - climate.weather.value.w * 0.57) *
      (city === 'newyork' ? 0.58 : 0.82);
    lamps.visible = uniforms.power.value > 0.01;
  };
  if (coverage)
    group.userData.district = borough(
      coverage,
      idx,
      group,
      uniforms,
      surfaceY,
      group.userData.live,
      slots,
      batches,
      detailed.replaced,
      coastMask,
    );
  group.userData.prepare = passes(uniforms, terrain, lamps, sky, surface, edge);
  return group;
}

// Five sides and a pair of ridge vertices. Only 14 triangles per building.
function house() {
  const vertices = [],
    uvs = [];
  const a = [-0.5, -0.5, -0.5],
    b = [0.5, -0.5, -0.5],
    c = [0.5, -0.5, 0.5],
    d = [-0.5, -0.5, 0.5];
  const [e, f, g, h] = [a, b, c, d].map(([x, y, z]) => [x, -y, z]);
  const i = [-0.5, 1, 0],
    j = [0.5, 1, 0];
  function face(points, short = false) {
    for (const k of points.length === 3 ? [0, 1, 2] : [0, 1, 2, 0, 2, 3]) {
      vertices.push(...points[k]);
      uvs.push(k === 0 || k === 3 ? 0 : 1, short ? -1 : 1);
    }
  }
  face([d, c, g, h]);
  face([b, a, e, f]);
  face([a, d, h, e], true);
  face([c, b, f, g], true);
  if (city === 'newyork') {
    face([h, g, f, e]);
  } else {
    face([h, g, j, i]);
    face([f, e, i, j]);
    face([e, h, i]);
    face([g, f, j]);
  }
  const geo = new T.BufferGeometry();
  geo.setAttribute('position', new T.Float32BufferAttribute(vertices, 3));
  geo.setAttribute('uv', new T.Float32BufferAttribute(uvs, 2));
  return geo;
}

function streetLights(bytes, height, uniforms, unitSize) {
  const data = new DataView(bytes.buffer, bytes.byteOffset, bytes.byteLength);
  const count = bytes.length / 5;
  const positions = new Float32Array(count * 3),
    strengths = new Float32Array(count);
  for (let k = 0; k < count; k++) {
    const x = data.getInt16(k * 5, true) * unitSize,
      z = data.getInt16(k * 5 + 2, true) * unitSize;
    strengths[k] = data.getUint8(k * 5 + 4) / 255;
    const bridge = city === 'newyork' && strengths[k] === 1 && x > -1820 && x < -650 && z > -1640 && z < -530;
    positions.set([x, bridge ? 43 : height(x, z) + 11, z], 3 * k);
  }
  const geometry = new T.BufferGeometry();
  geometry.setAttribute('position', new T.BufferAttribute(positions, 3));
  geometry.setAttribute('strength', new T.BufferAttribute(strengths, 1));
  const lamps = new T.Points(
    geometry,
    new T.ShaderMaterial({
      uniforms,
      vertexShader: aerial.lampVertex,
      fragmentShader: aerial.lampFragment,
      transparent: true,
      blending: T.AdditiveBlending,
      depthWrite: false,
    }),
  );
  lamps.renderOrder = 1;
  return lamps;
}

// Render the skyline without the ground into two small, reusable targets.
// The sun camera is snapped to the neighbourhood so panning reuses its depth map.
function passes(u, terrain, lamps, sky, surface, edge) {
  const shadowCamera = new T.OrthographicCamera(-1, 1, 1, -1, 1, 24000);
  const mirror = new T.PerspectiveCamera();
  const depth = new T.MeshDepthMaterial({ side: T.BackSide });
  // Match the procedural roof in the colour pass. The raw ridge vertex
  // sits twice as high as the eave and would cast a phantom pyramid.
  depth.onBeforeCompile = (shader) => {
    shader.uniforms.manhattan = u.manhattan;
    shader.uniforms.pitched = u.pitched;
    shader.uniforms.crownAtlas = u.crownAtlas;
    shader.uniforms.season = u.season;
    shader.fragmentShader =
      'varying vec2 leafUV;uniform sampler2D crownAtlas;uniform float season;\n' +
      shader.fragmentShader.replace(
        '#include <clipping_planes_fragment>',
        `
      #include <clipping_planes_fragment>
      if(leafUV.x>1.5){
        vec4 leaf=texture2D(crownAtlas,leafUV-vec2(2.,0.));
        if((season>2.5?leaf.g:leaf.a)<.42)discard;
      }`,
      );
    shader.vertexShader =
      aerial.roofShape +
      'varying vec2 leafUV;\n' +
      shader.vertexShader.replace(
        '#include <begin_vertex>',
        `
      #include <begin_vertex>
      leafUV=vec2(0.);
      #if defined(USE_INSTANCING) && defined(USE_INSTANCING_COLOR)
        vec3 size=vec3(length(instanceMatrix[0].xyz),length(instanceMatrix[1].xyz),length(instanceMatrix[2].xyz));
        float rise=roofRise(size,instanceColor.r);
        leafUV=uv;
        if(uv.x<1.5){
        if(position.y>.55){
          transformed.y=.5+rise/size.y;
          transformed.xz*=1.-rise*1.8/max(size.x,size.z);
        }
        if(size.z>size.x)transformed.xz=vec2(-transformed.z,transformed.x);
        }
      #endif
    `,
      );
  };
  const anchor = new T.Vector3();
  const direction = new T.Vector3();
  let depthTarget, waterTarget, lastKey, lastReflection;
  const prepare = (renderer, scene, camera, focus) => {
    const r = u.radius.value;
    const side = renderer.domElement.width < 950 ? 1024 : 2048;
    const reach = Math.max(1900, Math.round(r / 1000) * 980);
    const daylight = 1 - u.night.value;
    u.shadowStrength.value = daylight > 0.01 ? 1 - T.MathUtils.smoothstep(r, 9200, 14900) : 0;
    const reflect =
      city === 'newyork' &&
      r < 11800 &&
      (u.nearBounds.value.z > 0 || (focus.x > -9400 && focus.x < 6500 && Math.abs(focus.z + 4100) < 11500));
    u.mirrorAmount.value = reflect ? 1 - T.MathUtils.smoothstep(r, 8250, 11800) : 0;
    anchor.set(Math.round(focus.x / 512) * 512, 0, Math.round(focus.z / 512) * 512);
    const key = [
      u.revision.value,
      u.season.value,
      side,
      reach,
      anchor.x,
      anchor.z,
      Math.round(u.sunlight.value.x * 96),
      r > 5200,
    ].join();
    const makeDepth = u.shadowStrength.value > 0 && key !== lastKey;
    const reflectKey = [
      u.revision.value,
      u.season.value,
      Math.round(u.night.value * 32),
      Math.round(u.dusk.value * 32),
      ...u.weather.value.toArray(),
    ].join();
    // Reproject small camera changes rather than redrawing the reflected skyline.
    const stale =
      !lastReflection ||
      camera.position.distanceTo(lastReflection.eye) > r * 0.049 ||
      camera.quaternion.angleTo(lastReflection.rot) > 0.038 ||
      camera.aspect !== lastReflection.aspect ||
      lastReflection.light !== reflectKey;
    const makeMirror = u.mirrorAmount.value > 0 && stale;
    if (!makeDepth && !makeMirror) return;
    const background = scene.background,
      override = scene.overrideMaterial,
      wasSky = sky.visible,
      wasLit = lamps.visible;
    const previous = renderer.getRenderTarget();
    const clearColor = renderer.getClearColor(new T.Color()),
      clearAlpha = renderer.getClearAlpha();
    scene.background = null;
    const wasEdge = edge.visible;
    terrain.visible = lamps.visible = sky.visible = surface.visible = edge.visible = false;
    try {
      if (makeDepth) {
        if (!depthTarget || depthTarget.width !== side) {
          depthTarget?.dispose();
          depthTarget = new T.WebGLRenderTarget(side, side, {
            depthTexture: new T.DepthTexture(side, side, T.UnsignedIntType),
          });
        }
        Object.assign(shadowCamera, { left: -reach, right: reach, bottom: -reach, top: reach });
        shadowCamera.position.copy(anchor).addScaledVector(u.sunlight.value, 12000);
        shadowCamera.lookAt(anchor);
        shadowCamera.updateProjectionMatrix();
        shadowCamera.updateMatrixWorld();
        u.sunProjection.value.multiplyMatrices(
          shadowCamera.projectionMatrix,
          shadowCamera.matrixWorldInverse,
        );
        scene.overrideMaterial = depth;
        renderer.setRenderTarget(depthTarget);
        renderer.render(scene, shadowCamera);
        scene.overrideMaterial = override;
        u.sunDepth.value = depthTarget.depthTexture;
        lastKey = key;
      }
      if (makeMirror) {
        waterTarget ??= new T.WebGLRenderTarget(1, 1, {
          generateMipmaps: true,
          minFilter: T.LinearMipmapLinearFilter,
        });
        const w = Math.min(768, Math.ceil(renderer.domElement.width * 0.43));
        waterTarget.setSize(w, Math.min(768, Math.ceil(w / camera.aspect)));
        mirror.copy(camera);
        mirror.position.y *= -1;
        camera.getWorldDirection(direction);
        direction.y *= -1;
        mirror.up.set(0, -1, 0);
        mirror.lookAt(direction.add(mirror.position));
        mirror.updateMatrixWorld();
        u.mirrorProjection.value.multiplyMatrices(mirror.projectionMatrix, mirror.matrixWorldInverse);
        renderer.setClearColor(0, 0);
        renderer.setRenderTarget(waterTarget);
        renderer.render(scene, mirror);
        u.mirrored.value = waterTarget.texture;
        lastReflection = {
          light: reflectKey,
          eye: camera.position.clone(),
          rot: camera.quaternion.clone(),
          aspect: camera.aspect,
        };
      }
    } finally {
      renderer.setRenderTarget(previous);
      renderer.setClearColor(clearColor, clearAlpha);
      scene.background = background;
      scene.overrideMaterial = override;
      terrain.visible = surface.visible = true;
      edge.visible = wasEdge;
      lamps.visible = wasLit;
      sky.visible = wasSky;
    }
  };
  prepare.invalidate = () => {
    depthTarget?.dispose();
    waterTarget?.dispose();
    depthTarget = waterTarget = undefined;
    u.sunDepth.value = u.mirrored.value = null;
    lastKey = lastReflection = undefined;
  };
  return prepare;
}
