// The shutter only opens into a real, matching world. Continue, reload and deep links go straight in.
import { R, bus } from './core/store.js';
import { cityName } from './core/dict.js';
import { esc, ruDate, plural } from './core/util.js';

const art = new Map([
  ['san_francisco','sanfrancisco'], ['new_york','newyork'], ['lisbon','lisbon'], ['london','london'],
  ['berlin','berlin'], ['warsaw','warsaw'], ['kyiv','kyiv'], ['tokyo','tokyo'],
]);

function expose(bridge) {
  const {seed, release, css, signal} = bridge;
  const host = document.getElementById('page-host');
  let motion, shared;
  const watch = new MutationObserver(ready);
  watch.observe(host, {subtree:true,childList:true});
  const unsubscribe = R.world.subscribe(ready);
  const off = bus.on('world-reset', release);
  signal.addEventListener('abort', () => { off(); unsubscribe(); watch.disconnect(); });
  css.addEventListener('load',ready,{signal});
  Promise.all([import('/menu/overture.js'), import('/menu/launch.js')]).then(modules => {
    [motion,shared] = modules;
    ready();
  }).catch(release);

  function ready() {
    if (signal.aborted) return;
    const world = R.world.value;
    if (R.world.error || host.querySelector('.errbox') || seed.expires <= Date.now() ||
        (world && String(world.world_id) !== String(seed.worldId)) ||
        document.body.classList.contains('no-motion')) return release();
    if (!world || !motion || !css.sheet || !host.querySelector('h1')) return;
    release();
    arrive(world,seed,motion.project,shared);
  }
}

function arrive(world,seed,project,{facts,framing}) {
  const tally = new Map();
  for (const {city} of world.residents) tally.set(city,(tally.get(city)||0)+1);
  const focus = seed.style === 'folio' && world.residents.find(p => p.id === seed.personId);
  const places = [...art.keys()].filter(id => tally.has(id) && (!focus || focus.city === id));
  const plates = places.map((id, index) =>
    `<div class="opening-plate" style="--delay:${Math.abs(index-(places.length-1)/2)*85}ms">
      <div class="opening-photo" style="background-image:url('/plates/city-${art.get(id)}.jpg')"></div>
      <div class="opening-label">${esc(cityName(id))}<small>${tally.get(id)} ${plural(tally.get(id),'житель','жителя','жителей')}</small></div>
    </div>`).join('');
  const panel = document.createElement('dialog');
  panel.className = 'world-arrival';
  panel.dataset.visual = focus ? 'folio' : 'atlas';
  panel.setAttribute('aria-labelledby','opening-title');
  panel.setAttribute('aria-describedby','opening-details');
  panel.innerHTML = framing() + `
    <canvas aria-hidden="true"></canvas>
    <div class="opening-panorama" aria-hidden="true">${plates}</div>
    <div class="opening-caption">
      <strong>${esc(ruDate(world.date))}</strong>
      <h1 id="opening-title" dir="auto">${esc(seed.name || 'Первый день')}</h1>
      <p id="opening-details">${focus ? esc(focus.name)+' · '+esc(cityName(focus.city)) : facts(world.residents.length, tally.size)}</p>
    </div>`;
  const events = new AbortController();
  const opts = {signal:events.signal, capture:true};
  const button = panel.querySelector('button');
  function close() {
    events.abort();
    if (panel.open) panel.close();
    panel.remove();
  }
  try {
    document.body.append(panel);
    panel.showModal();
    const stop = project(panel.querySelector('canvas'),world.residents.length,null,close);
    if (events.signal.aborted) return; // The first frame can cancel synchronously.
    const off = bus.on('world-reset', stop);
    events.signal.addEventListener('abort', off, {once:true});
    panel.addEventListener('click',stop,opts);
    panel.addEventListener('cancel',stop,opts);
    window.addEventListener('hashchange',stop,opts);
    window.addEventListener('keydown',e => {
      if (e.key === 'Tab') button.focus();
      if (!e.ctrlKey && !e.metaKey && !e.altKey) e.preventDefault();
      e.stopImmediatePropagation();
      if (e.key === 'Escape' || e.key === 'Enter' || e.key === ' ') stop();
    },opts);
  } catch { close(); }
}

if (window.aiwOpening) expose(window.aiwOpening);
