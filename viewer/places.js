// Shared, presentation-only behaviour for the detached 3D and diagram documents.
(() => {
  const root = document.documentElement;
  const $ = selector => document.querySelector(selector);
  const media = matchMedia('(prefers-reduced-motion: reduce)');
  const running = new Map();
  let trail;
  function dropTrail() {
    if (!trail) return;
    for (const node of [trail, ...trail.children]) {
      running.get(node)?.cancel();
      running.delete(node);
    }
    trail.remove();
    trail = null;
  }
  function clear() {
    dropTrail();
    for (const animation of running.values()) animation.cancel();
    running.clear();
  }
  function motion() {
    let off = media.matches;
    try { off ||= localStorage.getItem('aiw.motion') === 'false'; } catch { /* Private browsing. */ }
    if (off === root.classList.contains('still')) return;
    root.classList.toggle('still', off);
    if (off) {
      root.classList.add('place-visited');
      clear();
      window.dispatchEvent(new Event('aiw:reduce-motion'));
    }
  }
  media.addEventListener('change', motion);
  window.addEventListener('storage', e => { if (!e.key || e.key === 'aiw.motion') motion(); });
  window.addEventListener('pageshow', motion);
  window.addEventListener('pagehide', clear);
  window.addEventListener('resize', clear);
  document.addEventListener('visibilitychange', () => { if (document.hidden) clear(); else motion(); });
  motion();

  // No ticker and no hold on UI state or focus. The only moving pieces are
  // decoration, never a hit target, the WebGL canvas or a copy of a game panel.
  const settle = 'cubic-bezier(.18,.78,.24,1)';
  const coast = 'cubic-bezier(.65,0,.2,1)';
  const enabled = () => !root.classList.contains('still') && !document.hidden &&
    !document.body.matches('.clean, .no-gl') && typeof Element.prototype.animate === 'function';

  function play(node, frames, duration, delay = 0, easing = settle) {
    if (!node || !enabled()) return;
    running.get(node)?.cancel();
    const animation = node.animate(frames, { duration, delay, easing, fill: 'backwards' });
    running.set(node, animation);
    function done() {
      if (running.get(node) === animation) running.delete(node);
    }
    animation.oncancel = animation.onfinish = done;
    return animation;
  }

  const center = element => {
    const box = element?.getBoundingClientRect();
    if (box?.width && box.height) return [box.left + box.width / 2, box.top + box.height / 2];
  };
  const vector = (name, attrs) => {
    const node = document.createElementNS('http://www.w3.org/2000/svg', name);
    for (const [key, value] of Object.entries(attrs)) node.setAttribute(key, value);
    return node;
  };

  // A single moving pen stroke connects the actual point of choice to its
  // receipt (place name or weather glyph). It is not a simulated route on the map.
  function trace(origin, anchor, mint = false) {
    if (!enabled()) return;
    const end = center(anchor);
    if (!end) return;
    dropTrail();
    const [x, y] = end;
    const svg = vector('svg', {
      class: 'place-flight', 'aria-hidden': 'true', focusable: 'false',
      width: innerWidth, height: innerHeight, fill: 'none',
    });
    if (mint) svg.classList.add('mint');
    const distance = origin ? Math.hypot(origin[0] - x, origin[1] - y) : 0;
    const duration = distance < 55 ? 0 : Math.min(370, Math.round(165 + distance * .21));
    if (duration) {
      const [a, b] = origin;
      const bow = Math.min(80, distance * .16);
      const midX = (x + a) / 2 + (b - y) / distance * bow;
      const midY = (y + b) / 2 + (x - a) / distance * bow;
      const d = 'M' + a + ' ' + b + ' Q' + midX + ' ' + midY + ' ' + x + ' ' + y;
      for (const [width, length, opacity] of [[4, .27, .19], [1.6, .15, .95], [3, .009, 1]]) {
        const line = vector('path', {
          d, pathLength: 1, 'stroke-width': width, 'stroke-linecap': 'round',
          'stroke-dasharray': length + ' 2', stroke: width === 3 ? '#fff7dd' : 'currentColor',
          opacity: 0,
        });
        svg.append(line);
        play(line, [
          { strokeDashoffset: String(length), opacity: 0 },
          { opacity, offset: .17 },
          { opacity, offset: .86 },
          { strokeDashoffset: '-1', opacity: 0 },
        ], duration, 0, coast);
      }
    }
    for (const [radius, delay] of [[23, 0], [13, 38]]) {
      const ring = vector('circle', {
        cx: x, cy: y, r: radius, 'stroke-width': 1.5, stroke: 'currentColor', opacity: 0,
      });
      svg.append(ring);
      play(ring, [
        { scale: '.25', opacity: .9 }, { scale: '1', opacity: 0 },
      ], 268, Math.max(0, duration - 70) + delay);
    }
    document.body.append(svg);
    trail = svg;
    const fade = play(svg, [{ opacity: 1 }, { opacity: 0 }], 136, duration + 165);
    fade.addEventListener('finish', () => {
      svg.remove();
      if (trail === svg) trail = null;
    });
  }

  const atlas = document.body.classList.contains('atlas-view');
  if (atlas) {
    // Capture the original bounds before the existing controls dismiss the menu.
    // The nested synthetic click from the previous/next arrows has no bounds.
    const choices = new WeakMap();
    document.addEventListener('click', e => {
      if (!enabled()) return;
      const control = e.target.closest('#map, #districts button, #locations button, #results button, #prev, #next, #conditions button');
      if (!control) return;
      const origin = control.id === 'map' && e.detail ? [e.clientX, e.clientY] : center(control);
      if (origin) choices.set(e, { origin, weather: control.hasAttribute('data-mode') });
    }, true);
    document.addEventListener('click', e => {
      const choice = choices.get(e);
      if (!choice || document.body.classList.contains('indoors')) return;
      trace(choice.origin, $(choice.weather ? '#weather i' : '#location em'));
    });
    const title = $('#location b');
    let lastPlace = title.textContent;
    new MutationObserver(() => {
      if (lastPlace === title.textContent) return;
      lastPlace = title.textContent;
      play(title, [
        { opacity: .42, translate: '0 6px' }, { opacity: 1, translate: '0 0' },
      ], 260);
    }).observe(title, { childList: true });
    new MutationObserver(() => {
      if (!enabled() || document.body.classList.contains('indoors')) clear();
    }).observe(document.body, { attributes: true, attributeFilter: ['class'] });
  }

  window.addEventListener('aiw:place-ready', () => {
    if (!enabled()) return;
    if (atlas && !document.body.classList.contains('indoors')) {
      trace(null, $('#location em'));
      play($('#location'), [
        { opacity: .25, translate: '-9px 0' }, { opacity: 1, translate: '0 0' },
      ], 410);
    } else if (document.body.classList.contains('real')) {
      trace(null, $('#cities a.on'), true);
    }
  }, { once: true });

  // Do not pre-create a context: the three renderers request different GL attributes.
  const canvas = document.querySelector('#city, #gl');
  canvas.addEventListener('webglcontextcreationerror', () => {
    setTimeout(() => {
      if (canvas.dataset.mapMode === '2d' || document.querySelector('.place-failure') || canvas.getContext('webgl2')) return;
      const panel = document.createElement('section');
      panel.className = 'place-failure';
      panel.setAttribute('role', 'alert');
      panel.innerHTML = '<h2>3D-вид недоступен</h2>' +
        '<p>Для этого ракурса нужен WebGL 2. Проверьте аппаратное ускорение браузера.</p>' +
        '<button type="button">Повторить</button>';
      panel.querySelector('button').onclick = () => location.reload();
      document.body.append(panel);
      document.body.classList.add('no-gl');
      if (window === window.top) {
        const back = document.createElement('a');
        back.className = 'place-back';
        back.href = './#/overview';
        back.textContent = 'К сцене';
        panel.append(back);
      }
    }, 0);
  }, { once: true });
})();
