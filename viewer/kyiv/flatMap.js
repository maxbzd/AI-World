// The skyline needs GLSL ES 3 (textureSize and gl_FragDepth). On browsers
// without WebGL 2 use the city's own overview, not another city or a fake 3D frame.
import { clamp, read, root } from './ground.js';

export async function flatMap(canvas, city, api) {
  canvas.dataset.mapMode = '2d'; // Claim the fallback before places.js checks the failed context.
  const $ = (s) => document.querySelector(s);
  const image = new Image();
  image.src = window.kyivOverview ?? root + 'overview.png';
  const [idx, directory] = await Promise.all([
    read('index.json'),
    window.cityDirectory || fetch('./data/cities.json').then((r) => r.json()),
    image.decode(),
  ]);
  const name = directory.cities.find((c) => c.id === city)?.name;
  if (!name) throw new Error('Город не найден в каталоге.');
  // The small offline block demo deliberately embeds only a transparent 1×1 placeholder.
  if (image.naturalWidth < 2 || image.naturalHeight < 2)
    throw new Error('В этой копии нет обзорной схемы. Нужен WebGL 2 или полная карта.');
  const ctx = canvas.getContext('2d');
  if (!ctx) throw new Error('Браузер не поддерживает даже плоскую карту.');
  const half = idx.half;
  let x = 0, z = 0, radius = half, scale, drag;

  function draw() {
    scale = Math.min(innerWidth, innerHeight) / (2 * radius);
    ctx.clearRect(0, 0, innerWidth, innerHeight);
    ctx.drawImage(image, innerWidth / 2 - (half + x) * scale, innerHeight / 2 - (half + z) * scale,
      2 * half * scale, 2 * half * scale);
    Object.assign(api, { ready: true, city, renderer: '2d', overview: true, x, z, r: radius, triangles: 0 });
  }
  function resize() {
    canvas.width = innerWidth;
    canvas.height = innerHeight;
    draw();
  }
  function fly(cx, cz, r) {
    status.hidden = true;
    x = clamp(cx, -half, half);
    z = clamp(cz, -half, half);
    radius = clamp(r, 500, half);
    draw();
  }

  document.title = 'AI World · ' + name + ' · 2D';
  canvas.setAttribute('aria-label', 'Карта · ' + name);
  for (const el of document.querySelectorAll('#finder label,#tools,#prev,#next,#inside,#north,#location'))
    el.hidden = true;
  const status = $('#status');
  status.textContent = 'WebGL 2 недоступен. Открыта схема города.';
  const reset = () => fly(0, 0, half);
  $('#atlas').textContent = name + ' · 2D';
  $('#atlas').title = 'Показать весь город';
  $('#atlas').setAttribute('aria-label', $('#atlas').title);
  $('#atlas').onclick = reset;
  $('#sights').textContent = 'Весь город';
  $('#sights').onclick = reset;
  $('#in').textContent = '+';
  $('#out').textContent = '−';
  $('#in').onclick = () => fly(x, z, radius / 1.5);
  $('#out').onclick = () => fly(x, z, radius * 1.5);
  canvas.onwheel = (e) => {
    e.preventDefault();
    fly(x, z, radius * Math.exp(clamp(e.deltaY * .002, -.5, .5)));
  };
  canvas.onpointerdown = (e) => {
    canvas.setPointerCapture(e.pointerId);
    drag = { id: e.pointerId, u: e.clientX, v: e.clientY, x, z };
  };
  canvas.onpointermove = (e) => {
    if (drag?.id === e.pointerId)
      fly(drag.x - (e.clientX - drag.u) / scale, drag.z - (e.clientY - drag.v) / scale, radius);
  };
  canvas.onlostpointercapture = (e) => { if (drag?.id === e.pointerId) drag = null; };
  addEventListener('resize', resize);
  resize();

  // Reuse the same journal, verified event anchors and interruptions as the 3D view.
  const host = window.frameElement, camera = $('#camera');
  camera.hidden = !host?.cityWorld || !!Number(document.body.dataset.block);
  camera.textContent = 'День жителя';
  camera.onclick = async () => {
    status.hidden = true;
    try {
      const { openDay } = await import('./follow-day.js');
      openDay({ host, idx, city, fly, api, turn() {} });
    } catch (e) {
      console.error(e);
      status.hidden = false;
      status.textContent = 'Не удалось открыть день жителя';
    }
  };
  document.addEventListener('pointerdown', () => { status.hidden = true; }, { once: true });
  window.dispatchEvent(new Event('aiw:place-ready'));
}
