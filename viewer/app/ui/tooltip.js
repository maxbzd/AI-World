// Подсказки: любой элемент с data-tip="..." (HTML экранируйте сами) показывает тултип при наведении/фокусе.
import { bus } from '../core/store.js';
let tip, cur = null, timer = 0;
function ensure() { if (!tip) { tip = document.createElement('div'); tip.id = 'tooltip'; tip.setAttribute('role', 'tooltip'); document.body.appendChild(tip); } return tip; }
function place(el) {
  const t = ensure(), r = el.getBoundingClientRect();
  t.style.left = '0px'; t.style.top = '0px';
  const w = t.offsetWidth, h = t.offsetHeight;
  let x = r.left + r.width / 2 - w / 2, y = r.top - h - 8;
  if (y < 6) y = r.bottom + 8;
  x = Math.max(6, Math.min(innerWidth - w - 6, x));
  t.style.left = x + 'px'; t.style.top = y + 'px';
}
function show(el) {
  const text = el.getAttribute('data-tip'); if (!text) return;
  cur = el; const t = ensure(); t.innerHTML = text; place(el); t.classList.add('show');
}
function hide() { clearTimeout(timer); cur = null; tip?.classList.remove('show'); }
export function initTooltips() {
  bus.on('world-reset', () => { hide(); tip?.replaceChildren(); });
  document.addEventListener('pointerover', e => {
    const el = e.target.closest?.('[data-tip]'); if (!el || el === cur) return;
    clearTimeout(timer); timer = setTimeout(() => show(el), 280);
  });
  document.addEventListener('pointerout', e => { const el = e.target.closest?.('[data-tip]'); if (el && !el.contains(e.relatedTarget)) hide(); });
  document.addEventListener('focusin', e => { const el = e.target.closest?.('[data-tip]'); if (el && el.matches(':focus-visible')) show(el); });
  document.addEventListener('focusout', hide);
  document.addEventListener('pointerdown', hide, true);
  document.addEventListener('scroll', hide, true);
}
