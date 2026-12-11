// МИР: 3D-город (real.html) во весь экран внутри приложения. Фрейм создаётся один раз и живёт между переходами.
import { esc, ls } from '../core/util.js';
import { icon } from '../ui/icons.js';

let built = false, cities = [{ id: 'kyiv', name: 'Киев' }], cur = ls.get('worldCity', 'kyiv');

async function loadCities() {
  try {
    const r = await fetch('data/cities.json'); if (!r.ok) return;
    const j = await r.json();
    if (Array.isArray(j.cities) && j.cities.length) { cities = j.cities.map(c => ({ id: c.id, name: c.name })); if (!cities.some(c => c.id === cur)) cur = j.default || cities[0].id; }
  } catch { /* нет файла — остаётся только Киев */ }
}
const src = id => `real.html?city=${encodeURIComponent(id)}&embed=1`;

export default function mount() {
  const hostEl = document.getElementById('world-host');
  if (!built) {
    built = true;
    hostEl.innerHTML = `<div class="world-bar"><span class="lbl">Город</span><div class="seg" id="wd-cities"></div><span class="grow"></span><span class="dim" style="font-size:12px">Колесо — масштаб, перетаскивание — вращение, клик по жителю — карточка</span><a class="btn sm" id="wd-open" target="_blank" rel="noopener" href="${src(cur)}">${icon('external')}В отдельной вкладке</a></div><iframe id="wd-frame" title="3D-город" src="${src(cur)}" allow="fullscreen"></iframe>`;
    const draw = () => {
      hostEl.querySelector('#wd-cities').innerHTML = cities.map(c => `<button data-id="${esc(c.id)}" class="${c.id === cur ? 'on' : ''}">${esc(c.name)}</button>`).join('');
      hostEl.querySelector('#wd-open').href = src(cur);
    };
    draw();
    hostEl.querySelector('#wd-cities').onclick = e => {
      const b = e.target.closest('[data-id]'); if (!b || b.dataset.id === cur) return;
      cur = b.dataset.id; ls.set('worldCity', cur); hostEl.querySelector('#wd-frame').src = src(cur); draw();
    };
    loadCities().then(() => { if (cities.length > 1 || cities[0].id !== 'kyiv') { const f = hostEl.querySelector('#wd-frame'); if (!f.src.includes('city=' + cur)) f.src = src(cur); draw(); } });
  }
  return { destroy() { /* фрейм сохраняем */ } };
}
