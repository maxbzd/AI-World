// МИР: 3D-город (kyiv.html / real.html) во весь экран внутри приложения. Фрейм создаётся один раз и живёт между переходами.
import { esc, ls } from '../core/util.js';
import { openCompany, openResident } from '../core/router.js';
import { R } from '../core/store.js';
import { icon } from '../ui/icons.js';

let built = false, cities = [{ id: 'kyiv', name: 'Киев' }], cur = ls.get('worldCity', 'kyiv');

async function loadCities() {
  try {
    const r = await fetch('data/cities.json'); if (!r.ok) return;
    const j = await r.json();
    if (Array.isArray(j.cities) && j.cities.length) { cities = j.cities.map(c => ({ id: c.id, name: c.name })); if (!cities.some(c => c.id === cur)) cur = j.default || cities[0].id; }
  } catch { /* нет файла — остаётся только Киев */ }
}
const src = id => id === 'kyiv' ? 'kyiv.html' : `kyiv.html?city=${encodeURIComponent(id)}`;

export default function mount() {
  const hostEl = document.getElementById('world-host');
  if (!built) {
    built = true;
    hostEl.innerHTML = `<div class="world-bar"><span class="lbl">Город</span><div class="seg" id="wd-cities"></div><span class="grow"></span><a class="btn sm" id="wd-open" target="_blank" rel="noopener" href="${src(cur)}">${icon('external')}Открыть</a></div><iframe id="wd-frame" title="3D-город" src="${src(cur)}" allow="fullscreen"></iframe>`;
    // The same frame is kept when navigating between pages and cities.
    const frame = hostEl.querySelector('#wd-frame');
    frame.cityWorld = { get snapshot() { return R.world.value; }, openCompany, openResident };
    R.world.ensure();
    const syncCalendar = () => {
      frame.dispatchEvent(new CustomEvent('cityworld'));
      const date = R.world.value?.date;
      if (date && frame.dataset.worldDate !== date) frame.dataset.worldDate = date;
    };
    R.world.subscribe(syncCalendar);
    syncCalendar();
    const draw = () => {
      hostEl.querySelector('#wd-cities').innerHTML = cities.map(c => `<button data-id="${esc(c.id)}" class="${c.id === cur ? 'on' : ''}">${esc(c.name)}</button>`).join('');
      hostEl.querySelector('#wd-open').href = src(cur);
    };
    draw();
    hostEl.querySelector('#wd-cities').onclick = e => {
      const b = e.target.closest('[data-id]'); if (!b || b.dataset.id === cur) return;
      cur = b.dataset.id; ls.set('worldCity', cur); hostEl.querySelector('#wd-frame').src = src(cur); draw();
    };
    loadCities().then(() => { if (cities.length > 1 || cities[0].id !== 'kyiv') { const f = hostEl.querySelector('#wd-frame'); if (f.getAttribute('src') !== src(cur)) f.src = src(cur); draw(); } });
  }
  return { destroy() { /* фрейм сохраняем */ } };
}
