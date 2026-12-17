// Не пишем в профиль мира: настройка экрана относится только к браузеру.
import { ls } from '../core/util.js';
import { icon } from '../ui/icons.js';

const key = 'reading182';
const stops = [100, 125, 150, 200];
const saved = ls.get(key, null);
let scale = stops.includes(saved?.scale) ? saved.scale : 100;
let active = saved?.active === true;
let skip;

export const reading = () => active;

function apply() {
  document.body.classList.toggle('read182', active);
  if (active) document.body.style.setProperty('--read-scale', scale / 100);
  else {
    document.body.style.removeProperty('--read-scale');
    document.getElementById('view').removeAttribute('aria-label');
  }
  skip.hidden = !active;
}

export function startReading() {
  skip = document.createElement('button');
  skip.id = 'read-skip';
  skip.textContent = 'К содержимому';
  skip.addEventListener('click', () => document.getElementById('view').focus());
  document.getElementById('app').prepend(skip);
  apply();
}

export function mountPreference(page, before, checkStorage) {
  const group = document.createElement('div');
  group.innerHTML = `<button id="st-reading" class="pr-control" role="switch"
    aria-labelledby="read-label" aria-describedby="read-info" aria-controls="read-size">
    ${icon('chats')}<span><b id="read-label">Удобное чтение</b>
    <small id="read-info">Крупный текст в переписках и ленте, заметный фокус и навигация с клавиатуры</small></span>
    <i class="pr-switch"></i></button>
    <div id="read-size" role="group" aria-label="Размер текста для чтения">
    ${stops.map(n => '<button type="button" data-scale="' + n + '">' + n + '%</button>').join('')}</div>`;
  before.before(group);
  const toggle = group.querySelector('#st-reading');
  const sizes = group.querySelector('#read-size');
  const buttons = [...sizes.children];
  const sync = () => {
    toggle.setAttribute('aria-checked', String(active));
    sizes.hidden = !active;
    for (const b of buttons) b.setAttribute('aria-pressed', String(Number(b.dataset.scale) === scale));
  };
  function save() {
    apply();
    sync();
    const value = {active, scale};
    ls.set(key, value);
    // Check the object by value, not by reference (ls parses JSON).
    const stored = ls.get(key, null);
    if (stored?.active !== active || stored?.scale !== scale) checkStorage(key, value);
  }
  page.on(toggle, 'click', () => { active = !active; save(); });
  for (const b of buttons) page.on(b, 'click', () => { scale = Number(b.dataset.scale); save(); });
  sync();
}
