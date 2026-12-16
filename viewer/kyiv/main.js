import { retire } from './retire.js';
import { presentQueue } from './presentQueue.js';
import { flatMap } from './flatMap.js';
import { rideCamera } from './ride.js';
import { interiors } from './interiors.js';
import { city, isKyiv, profile } from './cities.js';
import { climate, createWeather } from './weather.js';
import { skyline } from './skyline.js';
import { world, angle } from './squareMap.js';
import { controls } from './controls.js';
import * as T from '../vendor/three.module.min.js';
import { root, read, readCell, clamp, makeGround } from './ground.js';
import { buildings, dark, facadeSky } from './architecture.js';
import { forest, decorate, special, evening } from './street.js';

const $ = (s) => document.querySelector(s),
  canvas = $('#city'),
  status = $('#status');
const scene = new T.Scene(),
  camera = new T.PerspectiveCamera(41, 1, 0.65, 16000);
const api = (window.__aiw = { ready: false, errors: [] });
function error(e) {
  console.error(e);
  api.errors.push(String(e));
  status.hidden = false;
  status.textContent = 'Не удалось открыть карту. ' + e.message;
}
async function start() {
  const target = window.atlasCity || new URLSearchParams(location.search).get('city');
  if (target != null && target !== city) {
    status.textContent = 'Для этого города нет 3D-модели';
    return;
  }
  status.textContent = 'Загрузка карты…';
  const options = { antialias: true, powerPreference: 'high-performance' };
  // Match three r160's context attributes. Let Three keep its normal alpha
  // and clear semantics rather than supplying the context as an external one.
  const context = () => canvas.getContext('webgl2', { ...options, alpha: true, stencil: true });
  if (!context()) {
    options.antialias = false;
    if (!context()) return flatMap(canvas, city, api);
  }
  const renderer = new T.WebGLRenderer({ canvas, ...options });
  api.renderer = 'webgl2';
  const presentations = presentQueue(renderer.getContext());
  // Three restores its own GL state. Our camera, cached passes and still frames
  // are application state: a restored context has not drawn any of them yet.
  const notice = document.createElement('div');
  notice.id = 'context-status';
  notice.className = 'glass';
  notice.setAttribute('role', 'status');
  notice.textContent = 'Связь с графикой прервана. Ждём восстановления…';
  const retry = document.createElement('button');
  retry.textContent = 'Перезагрузить карту';
  retry.onclick = () => location.reload();
  notice.append(retry);
  let retireFrame, resume;
  canvas.addEventListener('webglcontextlost', (event) => {
    event.preventDefault();
    presentations.release();
    api.contextLost = true;
    api.ready = false;
    document.body.append(notice);
    retireFrame?.();
  });
  canvas.addEventListener('webglcontextrestored', () => {
    api.contextLost = false;
    renderer.shadowMap.needsUpdate = true;
    resume?.();
    notice.remove();
  });
  renderer.shadowMap.enabled = true;
  renderer.shadowMap.autoUpdate = false;
  renderer.shadowMap.type = T.PCFSoftShadowMap;
  const [idx, dem, map, directory] = await Promise.all([
    read('index.json'),
    read('relief.bin'),
    new T.TextureLoader().loadAsync(window.kyivOverview ?? root + 'overview.png'),
    window.cityDirectory || fetch('./data/cities.json').then((r) => r.json()),
  ]);
  const { height, mesh, tile } = makeGround(idx, dem),
    { size: S, half: H } = idx;
  const metadata = directory.cities.find((row) => row.id === city);
  if (!metadata?.name) throw new Error('Город не найден в каталоге.');
  const cityName = metadata.name;
  api.city = city;
  // Until the catalogue confirms the city, the static shell is deliberately neutral.
  if (isKyiv) {
    document.title = 'AI World · ' + cityName + ' 2019';
    canvas.setAttribute('aria-label', cityName + ' в 3D');
    $('#cityName').textContent = cityName;
    $('#atlas').setAttribute('aria-label', 'Карта Киева');
    $('#search').setAttribute('aria-label', 'Поиск по украинскому названию');
    $('#map svg').setAttribute('aria-label', 'Карта Киева');
    $('#overview b').textContent = 'Районы Киева';
    $('#location div').lastChild.textContent =
      cityName.toUpperCase() + '  /  ' + metadata.country.toUpperCase();
    $('#source a').textContent = '© OpenStreetMap contributors · 2019';
    $('#classic')?.setAttribute('href', './real.html?city=kyiv&embed=1');
    $('#whole').lastChild.textContent = 'Весь Киев';
    $('#banks').lastChild.textContent = 'Оба берега';
  } else {
    profile.x = (profile.hero[2] - idx.origin[1]) * idx.k[0];
    profile.z = (idx.origin[0] - profile.hero[1]) * idx.k[1];
    const years = idx.date.slice(0, 4) + (idx.infill ? ' + ' + idx.infill.date.slice(0, 4) : '');
    document.title = 'AI World · ' + cityName + ' ' + years;
    canvas.setAttribute('aria-label', cityName + ' в 3D');
    $('#cityName').textContent = cityName;
    $('#atlas').setAttribute('aria-label', 'Карта · ' + cityName);
    $('#search').setAttribute('aria-label', 'Поиск по местному названию');
    $('#map svg').setAttribute('viewBox', '0 0 ' + 2 * H + ' ' + 2 * H);
    $('#map svg').style.strokeWidth = H * 0.004 + 'px';
    $('#map svg').setAttribute('aria-label', 'Карта · ' + cityName);
    $('#overview b').textContent = cityName + ' · районы';
    $('#location div').lastChild.textContent =
      cityName.toUpperCase() + '  /  ' + metadata.country.toUpperCase();
    $('#source a').textContent = '© OpenStreetMap contributors · ' + years;
    if (city === 'newyork') {
      const source = document.createElement('a');
      source.href = 'https://data.cityofnewyork.us/d/tnru-abg2';
      source.target = '_blank';
      source.rel = 'noopener';
      source.textContent = 'NYC Open Data';
      $('#source').append(' · ', source);
    }
    $('#classic')?.setAttribute('href', './real.html?city=' + city + '&embed=1');
    $('#whole').lastChild.textContent = 'Весь город';
    $('#banks').lastChild.textContent = 'Панорама';
  }
  // A CSS background on the hidden atlas starts decoding on its first reveal.
  // Prepare the confirmed city separately; never resize the GPU texture's image.
  const preview = new Image();
  preview.alt = '';
  preview.draggable = false;
  preview.onload = () => $('#map').prepend(preview);
  preview.src = map.image.src;
  const block = Number(document.body.dataset.block);
  let initialHome = block;
  const available = new Set(idx.cells);
  const background = mesh(0, 0, H * 2, 144, map, -105);
  background.receiveShadow = false;
  const weather = createWeather(scene, () => {
    api.ready = false;
    daylight();
  });
  const landmarks = special(height);
  scene.add(background, landmarks);
  const wideLimit = city === 'newyork' ? 1160 : 2400;
  let panorama,
    gettingPanorama = false;
  scene.fog = new T.FogExp2(0xc4d7e6, 0.00185);
  scene.background = scene.fog.color;
  const sky = new T.Mesh(
    new T.SphereGeometry(12500, 32, 18),
    new T.ShaderMaterial({
      depthWrite: false,
      side: T.BackSide,
      uniforms: { ...climate, haze: { value: scene.fog.color }, dark },
      vertexShader:
        'varying vec3 v; void main(){v=position;gl_Position=projectionMatrix*modelViewMatrix*vec4(position,1.);}',
      fragmentShader: `uniform vec4 weather; uniform float windTime; uniform vec3 haze; uniform float dark; varying vec3 v;
     float hash(vec2 p){return fract(sin(dot(p,vec2(27.3,91.7)))*1171.51);}
     float n(vec2 p){vec2 f=fract(p); f=f*f*(3.-2.*f);vec2 i=floor(p);return mix(mix(hash(i),hash(i+vec2(1,0)),f.x),mix(hash(i+vec2(0,1)),hash(i+vec2(1,1)),f.x),f.y);}
     void main(){
       vec3 dir=normalize(v);
       float h=max(.0,dir.y);vec2 p=dir.xz/(.064+h)*1.5+vec2(-.047,-.015)*windTime;
       float a=.49*n(p)+.26*n(2.3*p)+.15*n(5.1*p)+.075*n(11.3*p);
       float density=smoothstep(.61-.58*weather.x,.926-.60*weather.x,a);
       vec3 cloud=mix(vec3(.97,.944,.885),vec3(.196,.266,.35),weather.x)*(.55+a);
       vec3 sky=mix(mix(vec3(.057,.273,.601),haze,weather.x),cloud,density);
       sky=mix(sky,haze,weather.w*.51);
       sky=mix(sky,vec3(.006,.013,.046)+density*.039,dark);
       gl_FragColor=vec4(mix(haze,sky,smoothstep(.0,.21,h)),1.);
       #include <colorspace_fragment>
     }`,
    }),
  );
  sky.renderOrder = -3;
  scene.add(sky);
  const hemi = new T.HemisphereLight(0xc9e4ff, 0xf3cfb0, 1.2);
  const sun = new T.DirectionalLight(0xffe3ba, 2.55);
  scene.add(hemi, sun, sun.target);
  sun.castShadow = true;
  Object.assign(sun.shadow.camera, { near: 1, far: 1800 });
  sun.shadow.bias = -0.00019;
  sun.shadow.normalBias = 0.073;
  sun.shadow.mapSize.set(2048, 2048);
  let dirty = true,
    moving = city === 'newyork' && !document.documentElement.classList.contains('still') &&
      !matchMedia('(prefers-reduced-motion: reduce)').matches,
    time = 14,
    season = 1,
    phase = 0,
    paused = false;
  $('#traffic').setAttribute('aria-pressed', moving);
  const state = { x: -657, z: -6640, r: 82, az: 2.27, tilt: 0.53 };
  let detail,
    focusX = Infinity,
    focusZ = Infinity;
  const full = new Map(),
    wanted = new Map(),
    pending = new Map(),
    reuse = new Map();
  function disposeInstances(o) {
    if (!o) return;
    o.removeFromParent();
    o.traverse((m) => {
      if (m.isInstancedMesh) m.dispose();
    });
  }
  function release(c) {
    c.group.removeFromParent();
    c.ground.geometry.dispose();
    c.ground.material.map.dispose();
    c.ground.material.dispose();
    c.blocks.geometry.dispose();
    disposeInstances(c.woods);
  }
  function clear() {
    for (const c of full.values()) release(c);
    full.clear();
    disposeInstances(detail);
    detail = null;
    focusX = Infinity;
  }
  function makeCell(id, data, near) {
    const [i, j] = id.split('_').map(Number),
      group = new T.Group();
    const ground = tile(data, i, j, near, season === 3);
    const { mesh: blocks, homes } = buildings(data, height, season === 3, near);
    const woods = forest(data, height, season, i, j, near);
    group.add(ground, blocks, woods);
    if (full.has(id)) release(full.get(id));
    full.set(id, { group, ground, blocks, homes, woods, near, data });
    scene.add(group);
    if (near) focusX = Infinity;
    renderer.shadowMap.needsUpdate = true;
  }
  let scheduled = false,
    drawn = false,
    settled = false;
  function schedule() {
    if (!scheduled) {
      scheduled = true;
      setTimeout(pump, 0);
    }
  }
  function pump() {
    scheduled = false;
    let active = false;
    for (const [id, near] of wanted) {
      if (full.get(id)?.near === near) continue;
      if (reuse.has(id)) {
        try {
          makeCell(id, reuse.get(id), near);
        } catch (e) {
          error(e);
          wanted.delete(id);
        }
        schedule();
        return;
      }
      if (pending.has(id)) {
        active = true;
        continue;
      }
      if (pending.size >= 4) return;
      const ctrl = new AbortController();
      pending.set(id, ctrl);
      active = true;
      readCell(id, ctrl.signal)
        .then((data) => {
          reuse.set(id, data);
          if (reuse.size > 64) reuse.delete(reuse.keys().next().value);
        })
        .catch((e) => {
          if (e.name !== 'AbortError') {
            error(e);
            wanted.delete(id);
          }
        })
        .finally(() => {
          if (pending.get(id) === ctrl) pending.delete(id);
          schedule();
        });
    }
    if (!active && wanted.size) {
      settled = true;
      if (!api.errors.length) status.hidden = true;
      dirty = true;
    }
  }
  function wideView() {
    return state.r > wideLimit || (state.aerial && state.r >= 370);
  }
  function pageDistrict() {
    panorama?.userData.district?.select(wideView() ? state : { r: 0 }, (err) => {
      if (err) error(err);
      dirty = true;
    });
  }
  function stream() {
    pageDistrict();
    const { x, z, r } = state,
      candidates = [];
    if (wideView()) {
      clear();
      wanted.clear();
      for (const ctrl of pending.values()) ctrl.abort();
      api.ready = false;
      settled = Boolean(panorama);
      if (panorama) {
        status.hidden = api.errors.length === 0;
        return;
      }
      status.hidden = false;
      status.textContent = 'Загрузка панорамы…';
      if (!gettingPanorama) {
        gettingPanorama = true;
        skyline(idx, height, mesh, landmarks)
          .then((layer) => {
            panorama = layer;
            panorama.visible = false;
            scene.add(panorama);
            pageDistrict();
            if (wideView()) {
              settled = true;
              dirty = true;
              status.hidden = true;
            }
          })
          .catch(error)
          .finally(() => {
            gettingPanorama = false;
          });
      }
      return;
    }
    const radius = city === 'newyork' ? clamp(600 + r * 0.52, 682, 1370) : clamp(860 + r * 0.76, 910, 1700);
    for (let i = Math.floor((x - radius) / S); i <= Math.floor((x + radius) / S); i++)
      for (let j = Math.floor((z - radius) / S); j <= Math.floor((z + radius) / S); j++) {
        const id = i + '_' + j;
        if (!available.has(id)) continue;
        let d = Math.hypot(x - clamp(x, i * S, (i + 1) * S), z - clamp(z, j * S, (j + 1) * S));
        if (d < radius) candidates.push({ id, d });
      }
    wanted.clear();
    candidates.sort((a, b) => a.d - b.d).forEach(({ id, d }) => wanted.set(id, d < 210 && r < 515));
    for (const [key, ctrl] of pending) if (!wanted.has(key)) ctrl.abort();
    for (const [key, c] of full)
      if (!wanted.has(key)) {
        release(c);
        full.delete(key);
      }
    if (!wanted.size) {
      status.hidden = false;
      status.textContent = 'За пределами карты · выберите район';
      settled = true;
      dirty = true;
      return;
    }
    settled = false;
    api.ready = false;
    schedule();
  }
  function daylight() {
    display(time, moving, season, weather.mode);
    const angle = ((time - 6) * Math.PI) / 12,
      alt = Math.sin(angle);
    const day = clamp((alt + 0.14) * 3.75, 0, 1),
      sunset = day * (1 - clamp((alt - 0.05) * 1.55, 0, 1));
    dark.value = 1 - day;
    evening(dark.value, season === 3);
    const { x, z, r } = state,
      y = height(x, z);
    sun.target.position.set(x, y, z);
    sun.position.set(x + Math.cos(angle) * 435, y + Math.max(0.27, alt) * 510, z + 270);
    sun.color
      .set(0xffe4bb)
      .lerp(new T.Color(0xff9b56), sunset)
      .lerp(new T.Color(0x84acff), 1 - day);
    sun.intensity = 0.65 + day * 2.38 + sunset * 0.54;
    hemi.intensity = 0.37 + 0.87 * day;
    hemi.color.set(day > 0.5 ? 0xd1e1ff : 0x6588cd);
    scene.fog.color
      .set(0x122544)
      .lerp(new T.Color(0xc3d7e4), day)
      .lerp(new T.Color(0xffba93), sunset * 0.91);
    scene.fog.density = r > wideLimit ? 0.218 / r : 0.00192 / (1 + r * 0.0033);
    weather.light(sun, hemi, scene.fog, 1 - day, r);
    facadeSky.value.copy(scene.fog.color);
    const w = clamp(r * 1.09, 76, 325);
    Object.assign(sun.shadow.camera, { left: -w, right: w, top: w, bottom: -w });
    sun.shadow.camera.updateProjectionMatrix();
    sun.castShadow = r < 510 && !wideView();
    renderer.shadowMap.needsUpdate = true;
    dirty = true;
  }
  function info() {
    const { x, z } = state;
    $('#map i').style.left = 50 + (x / H) * 50 + '%';
    $('#map i').style.top = 50 + (z / H) * 50 + '%';
    $('#location span').textContent =
      (idx.origin[0] - z / idx.k[1]).toFixed(5) +
      '° N   ' +
      Math.abs(idx.origin[1] + x / idx.k[0]).toFixed(5) +
      (idx.origin[1] + x / idx.k[0] < 0 ? '° W' : '° E');
  }
  function refresh() {
    if (block) {
      state.x = clamp(state.x, -1180, -810);
      state.z = clamp(state.z, -7350, -7000);
      state.r = Math.min(265, state.r);
    }
    state.x = clamp(state.x, -H + 1, H - 1);
    state.z = clamp(state.z, -H + 1, H - 1);
    state.r = clamp(state.r, 24, Math.max(84000, H * 7));
    state.tilt = clamp(
      state.tilt,
      state.lift ? Math.max(-0.31, Math.asin(-Math.min(0.99, (state.lift - 2) / state.r / 1.32))) : 0.17,
      1.52,
    );
    info();
    stream();
    daylight();
  }
  function fly(x, z, r = 165, az = 0.45, tilt = 0.75, name = cityName, lift = null) {
    stopCamera();
    if (Math.hypot(x - state.x, z - state.z) > 490) {
      status.hidden = false;
      status.textContent = 'Загрузка кварталов…';
    }
    const aerial = city === 'newyork' && name !== profile.hero[0];
    Object.assign(state, { x, z, r, az, tilt, lift, aerial });
    $('#location b').textContent = name;
    $('#overview').hidden = true;
    $('#results').hidden = true;
    refresh();
  }
  const places = [
    ['Голосеевский', 50.397, 30.509],
    ['Дарницкий', 50.3986, 30.635],
    ['Деснянский', 50.514, 30.607],
    ['Днепровский', 50.451, 30.599],
    ['Оболонский', 50.512, 30.498],
    ['Печерский', 50.437, 30.54],
    ['Подольский', 50.465, 30.516],
    ['Святошинский', 50.457, 30.371],
    ['Соломенский', 50.429, 30.472],
    ['Шевченковский', 50.451, 30.512],
  ];
  function goLL(lat, lon, ...args) {
    fly((lon - idx.origin[1]) * idx.k[0], (idx.origin[0] - lat) * idx.k[1], ...args);
  }
  function button(where, name, click) {
    const b = document.createElement('button');
    b.textContent = name;
    b.onclick = click;
    $(where).append(b);
  }
  if (!isKyiv) {
    for (const [, name, , x, z] of idx.districts)
      button('#districts', name, () => fly(x, z, 610, 0.54, 0.86, name));
  } else
    for (const [name, lat, lon] of places)
      button('#districts', name, () => goLL(lat, lon, 445, 0.54, 0.86, name + ' район'));
  for (const [id, name, parts] of idx.districts) {
    for (const p of parts) {
      const path = document.createElementNS('http://www.w3.org/2000/svg', 'path');
      path.setAttribute('d', 'M' + p.map((x) => x + H).join(' ') + 'Z');
      $('#map svg').append(path);
    }
  }
  $('#map').onclick = (e) => {
    const b = $('#map').getBoundingClientRect();
    fly(
      (((e.clientX - b.left) / b.width) * 2 - 1) * H,
      (((e.clientY - b.top) / b.height) * 2 - 1) * H,
      580,
      0.11,
      1.05,
    );
  };

  if (isKyiv) {
    for (const [id, title, x, z, r, az, tilt] of [
      ['khoryva', 'Подол · улица Хорива', -998.3, -7181.5, 58, 0.86, 0.55],
      ['spaska', 'Подол · Спасская', -894.3, -7081.6, 58, -0.61, 0.57],
      ['teresh', 'Бульвар Шевченко', -1069.2, -4564.5, 67, 1.34, 0.57],
    ]) {
      button('#locations', title, () => fly(x, z, r, az, tilt, title, 3.4));
      $('#locations').lastChild.id = id;
    }
    $('#home').onclick = () => fly(-508, -6489, 87, -2.72, 0.61, 'Подол');
    $('#andrew').onclick = () => fly(-853, -6337, 105, -0.39, 0.27, 'Андреевская церковь', 22);
    $('#river').onclick = () => goLL(50.4423, 30.564, 596, 0.77, 0.34, 'Мост Метро');
  }
  const squareViews = !isKyiv
    ? []
    : [
        ['maidan', 0, 0, 156, 0.215, 0.197, 'Майдан Независимости', 26],
        ['streetMaidan', 0, 0, 107, -0.148, -0.164, 'У монумента', 25],
        ['avenue', 1, 172, 154, Math.PI + 0.075, 0.235, 'Крещатик', 5],
        ['gate', -6, 236, 64, Math.PI - 0.51, 0.26, 'Лядские ворота', 6],
        ['berehynia', 0, 0, 23, 0.59, 0.17, 'Берегиня', 54],
        ['aerial', 0, 76, 367, 1.22, 0.87, 'Панорама Майдана', 6],
      ];
  for (const [id, u, v, r, yaw, tilt, name, lift] of squareViews)
    $('#' + id).onclick = () => fly(...world(u, v), r, angle + yaw, tilt, name, lift);
  for (const [id, r, tilt] of [
    ['street', 62, 0.47],
    ['blocks', 222, 0.74],
    ['high', 1000, 1.06],
  ])
    $('#' + id).onclick = () => {
      Object.assign(state, { r, tilt, lift: null });
      refresh();
    };
  let names;
  const normalize = (t) =>
    t
      .toLowerCase()
      .normalize('NFD')
      .replace(/[\u0300-\u036f]/g, '')
      .replaceAll('ł', 'l')
      .replaceAll('и', 'і')
      .replace(/[’'.,-]/g, ' ')
      .replace(/\s+/g, ' ')
      .trim();
  const search = $('#search'),
    results = $('#results');

  search.oninput = async () => {
    const input = search.value;
    const q = normalize(input.trim()).split(/\s+/);
    if (!q[0]) {
      results.hidden = true;
      return;
    }
    names ??= read('places.bin');
    const rows = await names;
    if (search.value !== input) return;
    results.replaceChildren();
    results.hidden = !q[0];
    if (results.hidden) return;
    let num = 0;
    for (let i = 0; i < rows.length; i++) {
      if (i && i % 12000 === 0) {
        await new Promise((resolve) => setTimeout(resolve, 0));
        if (search.value !== input) return;
      }
      const row = rows[i];
      const [n, x, z] = row,
        key = (row[3] ??= normalize(n));
      if (q.every((v) => (/^\d+$/.test(v) ? key.split(' ').includes(v) : key.includes(v)))) {
        button('#results', n, () => {
          search.value = '';
          fly(x, z, 146, 0.42, 0.86, n);
        });
        if (++num >= 7) break;
      }
    }
    if (!num) results.innerHTML = '<small>Попробуйте местное название</small>';
  };
  search.onkeydown = (e) => {
    if (e.key === 'Enter') results.querySelector('button')?.click();
  };
  const seasons = $('#season');
  const host = window.frameElement;
  function updateSeason() {
    const month = Number(host?.dataset.worldDate?.split('-')[1]);
    const calendar =
      Number.isInteger(month) && month >= 1 && month <= 12 ? Math.floor(((month + 9) % 12) / 3) : 1;
    const next = seasons.value === 'calendar' ? calendar : seasons.selectedIndex;
    if (next === season) return;
    season = next;
    clear();
    refresh();
  }
  seasons.onchange = updateSeason;
  $('#hour').onchange = (e) => {
    if (e.target.value !== 'auto') time = +e.target.value;
    api.ready = false;
    daylight();
  };
  function traffic(on) {
    moving = on;
    dirty = true;
    $('#traffic').setAttribute('aria-pressed', moving);
    display(time, moving, season, weather.mode);
  }
  $('#traffic').onclick = () => traffic(!moving);
  let filmCity = false,
    ride = null,
    requested = false;
  function board(skip) {
    ride = rideCamera(detail, state, skip);
    requested = false;
    $('#trip').hidden = false;
    $('#switchRide').hidden = !ride;
    $('#ride').setAttribute('aria-pressed', !!ride);
    if (!ride) {
      $('#trip b').textContent = 'Здесь нет транспорта';
      $('#trip span').textContent = 'Выберите улицу в меню «Места»';
    } else if (!moving) $('#traffic').click();
    dirty = true;
  }
  $('#ride').onclick = () => {
    if (ride) {
      stopCamera();
      return;
    }
    stopCamera();
    if (wideView() || state.r >= 515 || !detail?.userData.routes?.some((r) => r.len >= 26 && r.cars.length)) {
      $(isKyiv ? '#khoryva' : city === 'newyork' ? '#marks' : '#avenue').click();
      requested = true;
    } else board();
  };
  $('#switchRide').onclick = () => board(ride?.car);
  $('#endRide').onclick = () => stopCamera();
  function stopCamera() {
    if (ride || filmCity) dirty = true;
    filmCity = false;
    ride = null;
    requested = false;
    api.ride = null;
    $('#trip').hidden = true;
    $('#filmCity').setAttribute('aria-pressed', false);
    $('#ride').setAttribute('aria-pressed', false);
  }
  const rooms = interiors({
    city,
    cityName,
    idx,
    renderer,
    host,
    api,
    getHour: () => time,
    changeHour: (t) => {
      $('#hour').value = t;
      time = t;
      daylight();
    },
    exit() {
      api.ready = false;
      renderer.shadowMap.needsUpdate = true;
      dirty = true;
      canvas.focus();
    },
  });
  retireFrame = () => {
    const live = panorama?.userData.live;
    retire(scene, rooms.scene, live?.layer);
    live?.release();
    panorama?.userData.prepare.invalidate();
    weather.release();
  };
  resume = () => {
    rooms.invalidate();
    dirty = true;
  };
  if (block) {
    const b = document.createElement('button');
    b.textContent = 'Дом';
    b.id = 'demoHome';
    b.onclick = () => {
      stopCamera();
      const h = [...full.values()].flatMap((c) => c.homes).find((h) => h.id === block);
      if (h) rooms.enter(h);
      else {
        initialHome = block;
        $('#khoryva').click();
      }
    };
    $('#inside').before(b);
  }
  $('#inside').onclick = () => {
    stopCamera();
    rooms.enter(null);
  };
  $('#filmCity').onclick = () => {
    const next = !filmCity;
    stopCamera();
    filmCity = next;
    $('#filmCity').setAttribute('aria-pressed', filmCity);
  };
  let tap;
  canvas.addEventListener('pointerup', (e) => {
    if (
      !tap ||
      tap.pointerId !== e.pointerId ||
      Math.hypot(e.clientX - tap.clientX, e.clientY - tap.clientY) > 5 ||
      wideView() ||
      state.r >= 515 ||
      !api.ready
    )
      return;
    tap = null;
    const ray = new T.Raycaster();
    ray.setFromCamera({ x: (e.clientX / innerWidth) * 2 - 1, y: 1 - (e.clientY / innerHeight) * 2 }, camera);
    const cells = [...full.values()].filter((c) => c.near);
    const hit = ray.intersectObjects(
      cells.map((c) => c.blocks),
      false,
    )[0];
    if (!hit) return;
    const home = cells
      .find((c) => c.blocks === hit.object)
      .homes.find((h) => hit.faceIndex >= h.firstFace && hit.faceIndex < h.lastFace);
    if (home && !home.church && !/shed|garage|roof|hut|barn/.test(home.type)) rooms.enter(home);
  });
  let drag;
  const pointers = new Map();
  canvas.oncontextmenu = (e) => e.preventDefault();
  canvas.onpointerdown = (e) => {
    stopCamera();
    tap = !pointers.size && e.button === 0 && !e.shiftKey ? e : null;
    canvas.setPointerCapture(e.pointerId);
    pointers.set(e.pointerId, e);
    drag = e.button !== 0 || e.shiftKey;
    $('#results').hidden = true;
    $('#overview').hidden = true;
  };
  canvas.onpointermove = (e) => {
    const prev = pointers.get(e.pointerId);
    if (!prev) return;
    if (tap && Math.hypot(e.clientX - tap.clientX, e.clientY - tap.clientY) > 5) tap = null;
    pointers.set(e.pointerId, e);
    const dx = e.clientX - prev.clientX,
      dy = e.clientY - prev.clientY;
    if (pointers.size === 2) {
      const p = [...pointers.values()].find((v) => v.pointerId !== e.pointerId);
      state.r *=
        Math.hypot(p.clientX - prev.clientX, p.clientY - prev.clientY) /
        Math.max(1, Math.hypot(p.clientX - e.clientX, p.clientY - e.clientY));
    } else if (drag) {
      state.az -= dx * 0.005;
      state.tilt += dy * 0.005;
    } else {
      const s = (0.74 * state.r) / innerHeight,
        c = Math.cos(state.az),
        a = Math.sin(state.az);
      state.lift = null;
      state.x -= s * (dx * c + dy * a);
      state.z -= s * (dy * c - dx * a);
      $('#location b').textContent = cityName;
    }
    refresh();
  };
  canvas.onlostpointercapture = (e) => pointers.delete(e.pointerId);
  canvas.onwheel = (e) => {
    e.preventDefault();
    stopCamera();
    state.r *= Math.exp(clamp(0.0012 * e.deltaY, -0.5, 0.5));
    refresh();
  };
  addEventListener('keydown', (e) => {
    if (e.key === 'Escape') {
      stopCamera();
      $('#overview').hidden = true;
      results.hidden = true;
      search.blur();
    }
    if (e.target === search) return;
    if (e.code === 'KeyM') $('#atlas').click();
    if (e.code === 'KeyH') document.body.classList.toggle('clean');
  });
  function resize() {
    camera.aspect = innerWidth / innerHeight;
    camera.updateProjectionMatrix();
    renderer.setPixelRatio(Math.min(devicePixelRatio, 1.6, Math.sqrt(3000000 / (innerWidth * innerHeight))));
    renderer.setSize(innerWidth, innerHeight);
    dirty = true;
  }
  addEventListener('resize', resize);
  resize();
  const io = new IntersectionObserver((entries) => {
    paused = !entries[0].isIntersecting;
  });
  io.observe(canvas);
  let last = performance.now(),
    lastLive = 0,
    announced = false;
  function frame(now) {
    if (!paused && !api.contextLost && presentations.busy()) {
      requestAnimationFrame(frame);
      return;
    }
    const dt = Math.min((now - last) / 1000, 0.12);
    last = now;
    if (!paused && !api.contextLost) {
      if ($('#hour').value === 'auto') {
        time = (time + dt * 0.22) % 24;
        daylight();
      }
      if (rooms.active) {
        rooms.frame(dt);
        if (api.room?.triangles && !api.errors.length) api.ready = true;
        requestAnimationFrame(frame);
        return;
      }
      if (filmCity) {
        state.az += dt * 0.092;
        dirty = true;
        $('#north i').style.transform = 'rotate(' + state.az + 'rad)';
      }
      if (moving && detail && !wideView()) {
        phase += dt;
        detail.userData.animate(phase);
        dirty = true;
        renderer.shadowMap.needsUpdate = true;
      }
      const live = wideView() && state.r < 11600 && panorama?.userData.live;
      const tick = live && moving && now - lastLive >= 32;
      if (tick) {
        phase += Math.min(0.15, (now - lastLive) * 0.001);
        lastLive = now;
      }
      if (!moving) lastLive = now;
      const weatherFrame = weather.animate(now, state.r);
      // Hold the previous image through a jump instead of paying for two
      // full renders. Continuous panning stays responsive while tiles load.
      const jumping =
        panorama?.userData.district?.pending() &&
        (!drawn || Math.hypot(api.x - state.x, api.z - state.z) > 1100);
      if (!jumping && (dirty || weatherFrame || tick) && (settled || api.ready || (drawn && status.hidden))) {
        const { x, z, r, az, tilt } = state;
        const target = new T.Vector3(x, height(x, z) + (state.lift ?? Math.min(6, r * 0.052)), z);
        camera.position
          .setFromSphericalCoords(
            r * Math.max(1, Math.min(1.32, 0.7 / camera.aspect)),
            Math.PI / 2 - tilt,
            az,
          )
          .add(target);
        camera.lookAt(target);
        if (requested && settled && detail && Math.hypot(x - focusX, z - focusZ) <= 38) board();
        if (ride) {
          // A weather redraw must not continue a paused camera's follow easing.
          const hold = !moving && document.documentElement.classList.contains('still');
          api.ride = detail === ride.detail && !wideView() && r < 515 ? ride.update(camera, hold ? 0 : dt) : null;
          if (!api.ride) stopCamera();
          else {
            $('#trip b').textContent = api.ride.name;
            $('#trip span').textContent = api.ride.status;
          }
        }
        sky.position.copy(camera.position);
        const wide = wideView();
        camera.near = wide ? Math.max(5, r / 340) : 0.65;
        camera.far = wide ? Math.max(180000, r * 1.6 + 2 * H) : 16000;
        camera.updateProjectionMatrix();
        sky.visible = !wide;
        scene.background = wide && r >= 16000 ? overviewColor : scene.fog.color;
        if (panorama) {
          panorama.visible = wide;
          panorama.userData.style?.(wide);
          if (wide) panorama.userData.sync(season, dark.value, r, time, canvas.height, camera.position);
        }
        landmarks.visible = !wide || (!isKyiv && r < 16000);
        background.visible = !wide && r > 510;
        if (!wide && r < 515 && Math.hypot(x - focusX, z - focusZ) > 38) {
          disposeInstances(detail);
          detail = decorate(
            [...full.values()].filter((c) => c.near),
            height,
            x,
            z,
            season,
          );
          scene.add(detail);
          focusX = x;
          focusZ = z;
          renderer.shadowMap.needsUpdate = true;
        } else if (r >= 515 && detail) {
          disposeInstances(detail);
          detail = null;
          focusX = Infinity;
        }
        if (wide && panorama && dirty) panorama.userData.prepare(renderer, scene, camera, target);
        weather.setLayer(live?.layer);
        weather.render(renderer, camera, r, height(x, z), dark.value, dirty);
        if (live) {
          const refresh = dirty;
          api.live = live.draw(renderer, scene, camera, refresh, phase, r);
        } else {
          panorama?.userData.live?.release();
          api.live = null;
          renderer.render(scene, camera);
        }
        presentations.sent();
        Object.assign(api, {
          ready: settled && full.size === wanted.size && !panorama?.userData.district?.pending(),
          street: wide ? null : (detail?.userData.stats ?? null),
          district: panorama?.userData.district?.stats(),
          ...state,
          season,
          time,
          weather: weather.mode,
          intensity: weather.amount,
          overview: wide,
          loaded: full.size,
          expected: wanted.size,
          draws: renderer.info.render.calls + (api.live && !api.live.reused ? api.live.staticCalls : 0),
          triangles:
            renderer.info.render.triangles + (api.live && !api.live.reused ? api.live.staticTriangles : 0),
          geometries: renderer.info.memory.geometries,
          textures: renderer.info.memory.textures,
        });
        if (!announced && api.ready) {
          announced = true;
          window.dispatchEvent(new Event('aiw:place-ready'));
        }
        if (initialHome && api.ready) {
          const home = [...full.values()].flatMap((c) => c.homes).find((h) => h.id === initialHome);
          initialHome = 0;
          if (home) rooms.enter(home);
        }
        drawn = true;
        dirty = requested && settled;
      }
    }
    requestAnimationFrame(frame);
  }
  const overviewColor = new T.Color(0x142331);
  $('#whole').onclick = () =>
    fly(0, 4220, Math.max(49700, 45700 / camera.aspect), -0.065, 0.919, 'Киев целиком');
  $('#banks').onclick = () => fly(-100, -5230, 7980, -0.74, 0.695, 'Днепр и центр Киева');
  if (!isKyiv) {
    const view =
      ([name, lat, lon, r, az, tilt, lift]) =>
      () =>
        goLL(lat, lon, r, az, tilt, name, lift);
    $('#banks').onclick = view(profile.banks);
    $('#whole').onclick = () =>
      fly(0, H * 0.078, Math.max(H * 2.68, (H * 2.57) / camera.aspect), 0, 1.13, cityName);
    const list = $('#locations');
    list.querySelectorAll('button').forEach((b) => b.remove());
    const locations = [
      profile.hero,
      profile.street,
      ...metadata.landmarks
        .filter((l) => Math.hypot(l.ll[0] - profile.hero[1], l.ll[1] - profile.hero[2]) > 0.00068)
        .map((l) => [l.n, ...l.ll, city === 'newyork' ? 518 : 295, 0.57, 0.75, city === 'newyork' ? 73 : 14]),
    ];
    for (const [id, row] of Object.entries(profile.panoramas || {})) {
      button('#locations', row[0], view(row));
      list.lastChild.id = id;
    }
    locations.forEach((row, i) => {
      button('#locations', row[0], view(row));
      list.lastChild.id = i === 0 ? 'landmark' : i === 1 ? 'avenue' : 'place' + i;
    });
  }
  if (host?.cityWorld && !block) {
    const day = document.createElement('button');
    day.id = 'follow-day';
    day.innerHTML = '<i data-icon="people"></i>День жителя';
    $('#ride').before(day);
    day.onclick = async () => {
      try {
        const { openDay } = await import('./follow-day.js');
        openDay({ host, idx, city, fly, api, turn(az) {
          state.az = az;
          api.ready = false;
          $('#north i').style.transform = 'rotate(' + az + 'rad)';
          dirty = true;
        } });
      } catch {
        status.hidden = false;
        status.textContent = 'Не удалось открыть день жителя';
      }
    };
  }
  const display = controls(state, refresh);
  // A preference can change while this frame is mounted but off screen. Pause
  // in place; never board, change the weather or start a ride on re-enable.
  addEventListener('aiw:reduce-motion', () => {
    if (filmCity || requested) stopCamera();
    if (moving) traffic(false);
  });
  for (const b of document.querySelectorAll('#zoom button,#views button:not(#filmCity,#ride)'))
    b.addEventListener('click', stopCamera, true);
  // Replacing the city's iframe should release its WebGL resources now, not
  // when a later garbage collection happens to visit the detached document.
  // Keep a hidden tab or a BFCache entry intact: both can still resume.
  let seasonObserver;
  addEventListener('pagehide', (e) => {
    if (e.persisted) return;
    paused = true;
    io.disconnect();
    seasonObserver?.disconnect();
    clear();
    pending.clear();
    reuse.clear();
    scene.clear();
    presentations.release();
    renderer.dispose();
    renderer.forceContextLoss();
  });
  if (host?.id === 'wd-frame') {
    seasons.add(new Option('По календарю', 'calendar'));
    seasons.value = 'calendar';
    seasonObserver = new MutationObserver(updateSeason);
    seasonObserver.observe(host, {
      attributes: true,
      attributeFilter: ['data-world-date'],
    });
    updateSeason();
  }
  const startView = block ? 'khoryva' : location.hash.slice(1) || document.body.dataset.start;
  const selected = [
    'whole',
    'banks',
    ...Array.from(document.querySelectorAll('#locations button'), (b) => b.id),
  ].includes(startView)
    ? startView
    : isKyiv
      ? 'andrew'
      : city === 'newyork'
        ? 'banks'
        : 'landmark';
  if (city === 'newyork' && (selected === 'banks' || selected === 'sunset')) {
    time = 18;
    $('#hour').value = '18';
  }
  document.getElementById(selected).click();
  requestAnimationFrame(frame);
}
start().catch(error);
