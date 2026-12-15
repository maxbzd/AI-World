import { icon } from '../app/ui/icons.js';

const cloud = '<path d="M7 16a4.5 4.5 0 1 1 1-8.9A6 6 0 0 1 19 9a3.5 3.5 0 1 1-1 7H7z"/>';
const marks = {
  grey: '<g transform="translate(0 2)">' + cloud + '</g>',
  clouds:
    '<path d="M3.5 12a5 5 0 1 1 10-3M8 1v1M1 5l1 1m12-3-1 1"/><g transform="translate(4 7) scale(.84)">' +
    cloud +
    '</g>',
  rain: cloud + '<path d="m8 19-1 2m6-2-1.5 3m6-3-1 2"/>',
  snow: '<path d="M12 2v20M3.4 7l17.2 10M3.4 17 20.6 7M9 4l3 3 3-3M9 20l3-3 3 3M4 10l3.5-.8L7 5m10 0-.5 4.2 3.5.8M4 14l3.5.8L7 19m10 0-.5-4.2L20 14"/>',
  fog: '<path d="M3 6h11m3 0h3M5 10h16M2 14h6m4 0h6M5 18h15"/>',
  map: '<path d="M3 6l6-3 6 3 6-3v15l-6 3-6-3-6 3zM9 3v15m6-12v15"/>',
  compass:
    '<circle cx="12" cy="12" r="10" stroke-opacity=".5"/><path d="M12 4l4.4 13-4.4-2-4.4 2z" fill="currentColor" stroke="none"/>',
  minus: '<path d="M5 12h14"/>',
  layers: '<path d="M2 8l10-5 10 5-10 5zM2 12l10 5 10-5M2 16l10 5 10-5"/>',
  sun: '<circle cx="12" cy="12" r="4"/><path d="M12 2v2m10 8h-2M12 22v-2M2 12h2M5 5l1.5 1.5M19 5l-1.5 1.5M5 19l1.5-1.5M19 19l-1.5-1.5"/>',
  moon: '<path d="M20.5 13A9 9 0 1 1 11 3.5 8 8 0 0 0 20.5 13Z"/>',
};
const $ = (s) => document.querySelector(s);
const glyph = (k) => (marks[k] ? icon('___').replace('</svg>', marks[k] + '</svg>') : icon(k));
export function controls(state, refresh) {
  for (const i of document.querySelectorAll('[data-icon]')) i.innerHTML = glyph(i.dataset.icon);
  const panels = [
    ['#atlas', '#overview'],
    ['#weather', '#climate'],
    ['#sights', '#locations'],
    ['#camera', '#views'],
  ];
  const search = $('#search');
  const districtCount = $('#districts').querySelectorAll('button').length;
  if (districtCount) $('#overview b').dataset.count = String(districtCount);
  function show(id, restore = false) {
    const previous = panels.find(([trigger]) => $(trigger).getAttribute('aria-expanded') === 'true');
    for (const [trigger, menu] of panels) {
      $(menu).hidden = id !== menu;
      $(trigger).setAttribute('aria-expanded', id === menu);
    }
    $('#results').hidden = true;
    if (restore && previous) $(previous[0]).focus({ preventScroll: true });
  }
  for (const [trigger, menu] of panels) {
    $(trigger).setAttribute('aria-controls', menu.slice(1));
    $(trigger).setAttribute('aria-expanded', 'false');
    $(trigger).onclick = (event) => {
      const opening = $(menu).hidden;
      show(opening ? menu : null);
      if (opening && menu === '#locations') {
        const current = $('#location b').textContent;
        locations.forEach((item, i) => {
          if (i === index && item.textContent === current) item.setAttribute('aria-current', 'true');
          else item.removeAttribute('aria-current');
        });
      }
      // Enter / Space or the existing M shortcut: avoid tabbing through the entire HUD.
      if (opening && event.detail === 0) {
        const panel = $(menu);
        const first = panel.querySelector('button[aria-pressed="true"], button[aria-current="true"]');
        (first || panel.querySelector('button:not(:disabled)'))?.focus();
      }
    };
  }
  search.onfocus = () => show(null);
  $('#skyClose').onclick = () => show(null, true);
  $('#inside').addEventListener('click', () => show(null));
  document.addEventListener('pointerdown', (e) => {
    if (!e.target.closest('.glass')) show(null);
  });
  document.addEventListener('keydown', (e) => {
    if (document.body.matches('.indoors, .clean') || e.ctrlKey || e.altKey || e.metaKey) return;
    if (e.key === 'Escape') {
      show(null, true);
      return;
    }
    const editor = e.target.matches('input, select, textarea');
    if (e.key === '/' && !editor) {
      e.preventDefault();
      search.focus();
      search.select();
    }
    if (!['ArrowDown', 'ArrowUp'].includes(e.key)) return;
    if (e.target === search && !$('#results').hidden) {
      const first = $('#results button');
      if (first) { e.preventDefault(); first.focus(); }
      return;
    }
    const list = e.target.closest('#locations, #views, #results');
    if (!list) return;
    const entries = [...list.querySelectorAll('button:not(:disabled)')];
    const i = entries.indexOf(e.target);
    if (i < 0) return;
    e.preventDefault();
    if (e.key === 'ArrowUp' && !i && list.id === 'results') search.focus();
    else entries[(i + (e.key === 'ArrowDown' ? 1 : -1) + entries.length) % entries.length].focus();
  });
  let index = 0;
  const locations = [...$('#locations').querySelectorAll('button')];
  for (const menu of ['#locations', '#views', '#overview', '#results'])
    $(menu).addEventListener('click', (e) => {
      const b = e.target.closest('button');
      if (!b && !e.target.closest('#map')) return;
      if (locations.includes(b)) index = locations.indexOf(b);
      const fromResults = menu === '#results';
      show(null, true);
      if (fromResults) search.focus({ preventScroll: true });
    });
  $('#prev').onclick = () => locations[(index + locations.length - 1) % locations.length].click();
  $('#next').onclick = () => locations[(index + 1) % locations.length].click();
  $('#in').onclick = () => {
    state.r /= 1.4;
    refresh();
  };
  $('#out').onclick = () => {
    state.r *= 1.4;
    refresh();
  };
  $('#north').onclick = () => {
    state.az = 0;
    state.tilt = 1.42;
    refresh();
  };
  let previous;
  return (hour, moving, season, mode) => {
    const clock =
      String(Math.floor(hour)).padStart(2, '0') + ':' + String(Math.floor((hour % 1) * 60)).padStart(2, '0');
    $('#north i').style.transform = 'rotate(' + state.az + 'rad)';
    const key = clock + moving + season + mode;
    if (key === previous) return;
    previous = key;
    $('#weather strong').textContent = clock;
    $('#weather span').textContent = $('#season').options[season].text;
    $('#weather i').innerHTML = glyph(mode === 'clear' ? (hour < 6 || hour > 19 ? 'moon' : 'sun') : mode);
    $('#traffic').title = moving ? 'Остановить движение' : 'Запустить движение';
    $('#traffic').setAttribute('aria-label', $('#traffic').title);
    $('#traffic i').innerHTML = icon(moving ? 'pause' : 'play');
  };
}
