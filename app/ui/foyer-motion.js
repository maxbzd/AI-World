// Motion belongs to the *selection*, never to a request or a clock.
// Every effect can be interrupted. Focus, state and requests stay synchronous.
const media = matchMedia('(prefers-reduced-motion: reduce)');
const quietURL = new URLSearchParams(location.search).get('motion') === 'off';
const active = new Map();
const easeOut = 'cubic-bezier(.18,.78,.24,1)';
const travel = 'cubic-bezier(.65,0,.2,1)';
let quiet;

function sync() {
  let stored = false;
  try { stored = localStorage.getItem('aiw.motion') === 'false'; } catch { /* OS setting still works */ }
  const stop = quietURL || media.matches || stored || document.hidden || document.body.classList.contains('no-motion');
  if (quiet === stop) return;
  quiet = stop;
  document.documentElement.classList.toggle('foyer-still', stop);
  if (stop) for (const id of active.keys()) cancelCue(id);
  document.dispatchEvent(new Event('aiw:foyer-motion'));
}
sync();
media.addEventListener('change', sync);
window.addEventListener('storage', e => { if (!e.key || e.key === 'aiw.motion') sync(); });
window.addEventListener('pageshow', sync);
document.addEventListener('visibilitychange', sync);
document.addEventListener('aiw:settings', sync);
new MutationObserver(sync).observe(document.body, { attributes:true, attributeFilter:['class'] });

export const canMove = () => !quiet && !document.hidden && typeof Element.prototype.animate === 'function';

export function cancelCue(id) {
  const effect = active.get(id);
  if (!effect) return;
  active.delete(id);
  effect.animation.cancel();
  effect.cleanup?.();
}

export function cue(id, element, frames, duration, options = {}) {
  cancelCue(id);
  const { easing = easeOut, delay = 0, cleanup } = options;
  if (!canMove() || !element?.isConnected) { cleanup?.(); return; }
  const animation = element.animate(frames, { duration, easing, delay, fill:'backwards' });
  animation.id = 'foyer-' + id;
  const effect = { animation, cleanup };
  active.set(id, effect);
  const settle = () => {
    if (active.get(id) !== effect) return;
    active.delete(id);
    cleanup?.();
  };
  animation.finished.then(settle, settle);
}

// Stagger paint, not hit boxes. Inputs never change position while acquiring focus.
export function reveal(id, nodes) {
  if (!canMove()) return;
  const visible = [...nodes].filter(Boolean).slice(0, 6);
  visible.forEach((node, i) => {
    cue(id + i, node, [{ opacity:.58 }, { opacity:1 }], 228, { delay:21*i });
  });
}

// A fast release back to the originating control without keeping a modal or a
// copy of its (possibly sensitive) contents on screen.
export function echo(element, tone = 'gold') {
  if (!canMove() || !element?.isConnected || !element.getClientRects().length) return;
  const rgb = { gold:'255,204,121', mint:'135,228,203', coral:'255,151,136' }[tone];
  const rest = getComputedStyle(element).boxShadow;
  const base = rest === 'none' ? '' : rest + ', ';
  const ring = (spread, alpha) => base + '0 0 0 ' + spread + 'px rgba(' + rgb + ',' + alpha + ')';
  cue('return', element, [
    { boxShadow:ring(0,.12) }, { offset:.22, boxShadow:ring(2,.5) }, { boxShadow:ring(6,0) },
  ], 285);
}

// Use the current in-flight position on repeated arrow presses instead of
// restarting from the previous button's final coordinates.
export function marker(button) {
  if (!canMove() || !button) return null;
  return (button.querySelector('.foyer-ink') || button).getBoundingClientRect();
}
export function slide(id, from, button) {
  cancelCue(id);
  if (!canMove() || !button || !from?.width) return;
  const to = button.getBoundingClientRect();
  if (!to.width || Math.abs(to.top-from.top) > to.height+1 ||
      Math.abs(to.x-from.x) < 1 && Math.abs(to.width-from.width) < 1) return;
  const ink = document.createElement('i');
  ink.className = 'foyer-ink';
  ink.setAttribute('aria-hidden','true');
  button.append(ink);
  const x = from.x-to.x;
  const scale = from.width/to.width;
  cue(id, ink, [
    { transform:'translateX(' + x + 'px) scaleX(' + scale + ')' },
    { transform:'translateX(0) scaleX(1)' },
  ], 250, { easing:travel, cleanup:() => ink.remove() });
}

// One shared plane for a change of scenery. The old painting has no controls,
// focus, form data, IDs, or alt text. Never snapshot the actual page.
export function dissolve(host, image, className) {
  if (!canMove() || !image || !host?.isConnected) return;
  const veil = document.createElement('i');
  veil.className = className;
  veil.style.backgroundImage = image;
  veil.setAttribute('aria-hidden','true');
  host.prepend(veil);
  cue('landscape', veil, [{opacity:1}, {opacity:0}], 410, {
    easing:'cubic-bezier(.35,0,.2,1)', cleanup:() => veil.remove(),
  });
}
