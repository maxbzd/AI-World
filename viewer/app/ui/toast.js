// Уведомления (тосты) в правом нижнем углу.
import { esc } from '../core/util.js';
import { icon } from './icons.js';

let host;
function ensure() {
  if (host) return host;
  host = document.createElement('div'); host.id = 'toasts'; host.setAttribute('aria-live', 'polite');
  document.body.appendChild(host); return host;
}
const ICONS = { success: 'check', error: 'alert', info: 'info' };

function show(kind, title, msg = '', ms) {
  const h = ensure();
  // не дублируем одинаковые подряд
  const key = kind + title + msg;
  const dup = [...h.children].find(c => c.dataset.key === key);
  if (dup) { dup.remove(); }
  const el = document.createElement('div');
  el.className = `toast ${kind}`; el.dataset.key = key; el.setAttribute('role', kind === 'error' ? 'alert' : 'status');
  el.innerHTML = `${icon(ICONS[kind], 't-ico')}<div class="t-body"><div class="t-title">${esc(title)}</div>${msg ? `<div class="t-msg">${esc(msg)}</div>` : ''}</div><button class="t-x" aria-label="Закрыть">${icon('close')}</button>`;
  const close = () => { el.classList.add('out'); setTimeout(() => el.remove(), 220); };
  el.querySelector('.t-x').onclick = close;
  h.appendChild(el);
  while (h.children.length > 5) h.firstChild.remove();
  const life = ms ?? (kind === 'error' ? 7000 : 4200);
  let t = setTimeout(close, life);
  el.onmouseenter = () => clearTimeout(t);
  el.onmouseleave = () => { t = setTimeout(close, 2000); };
  return close;
}
export const toast = {
  success: (t, m, ms) => show('success', t, m, ms),
  error: (t, m, ms) => show('error', t, m, ms),
  info: (t, m, ms) => show('info', t, m, ms),
};
