// Studio owns /start and navigation. These effects never delay or retry either.
import { cityName } from '/app/core/dict.js';
import { esc, plural } from '/app/core/util.js';

const ticketKey = 'aiworld.launch.v1';
const unit = (n, one, few, many) => n.toLocaleString('ru') + ' ' + plural(n, one, few, many);
export function facts(people, count) {
  return unit(people, 'житель', 'жителя', 'жителей')+' · '+unit(count, 'город', 'города', 'городов');
}

export function framing() {
  return '<img class="opening-mark" src="/menu/mark.svg" alt="AI World">' +
    '<button type="button" id="opening-skip" aria-label="Пропустить заставку. Запуск продолжится.">Пропустить заставку <kbd>Esc</kbd></button>';
}

export function beginLaunch({ worldId, name, people, person, visual }) {
  const media = matchMedia('(prefers-reduced-motion: reduce)');
  const style = visual === 'folio' ? 'folio' : 'atlas';
  try {
    sessionStorage.removeItem(ticketKey);
    if (localStorage.getItem('aiw.motion') === 'false') return null;
  } catch { return null; }
  if (media.matches || visual === 'off' || !worldId) return null;

  const panel = document.createElement('section');
  panel.className = 'world-opening';
  panel.dataset.visual = style;
  panel.setAttribute('role', 'dialog');
  panel.setAttribute('aria-modal', 'true');
  panel.setAttribute('aria-labelledby', 'opening-title');
  panel.setAttribute('aria-describedby', 'opening-status');
  const cities = new Set(people.map(x => x.city));
  panel.innerHTML = framing() + `
    <div class="opening-ember" aria-hidden="true"><i></i><i></i><i></i><i></i><i></i></div>
    <div class="opening-pending">
      <h1 id="opening-title">${esc(name)}</h1>
      <p class="opening-facts">${facts(people.length, cities.size)}</p>
      ${style === 'folio' && person ? `<p class="opening-card"><b>${esc(person.name)}</b> · ${esc(cityName(person.city))}</p>` : ''}
      <span id="opening-status" role="status">Сохраняем черновик</span>
    </div>`;
  let skipped = false;
  const stop = () => {
    skipped = true;
    media.removeEventListener('change', stop);
    panel.remove();
    try { sessionStorage.removeItem(ticketKey); } catch { /* private session */ }
  };
  const skip = panel.querySelector('button');
  skip.onclick = stop;
  panel.addEventListener('keydown', e => {
    if (e.key === 'Escape') { e.preventDefault(); e.stopPropagation(); stop(); }
    if (e.key === 'Tab') { e.preventDefault(); skip.focus(); }
  });
  document.body.append(panel);
  skip.focus({preventScroll:true});
  media.addEventListener('change', stop);
  return {
    step(text) {
      if (!skipped) panel.querySelector('#opening-status').textContent = text;
    },
    commit() {
      // This is a single, expiring cut across document navigation. No photos, profiles or drafts.
      if (skipped || media.matches) return;
      try {
        sessionStorage.setItem(ticketKey, JSON.stringify({
          worldId, name: String(name || '').slice(0, 160), style,
          personId: style === 'folio' ? person?.id : null, expires: Date.now() + 6000,
        }));
      } catch { /* opening the game requires no storage */ }
      media.removeEventListener('change', stop);
    },
    dismiss: stop,
  };
}

