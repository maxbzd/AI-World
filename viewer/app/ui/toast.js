// Уведомления: лента в настольном интерфейсе, плавающие карточки в обычном.
import { esc } from '../core/util.js';
import { icon } from './icons.js';

let host, previous;
function place() {
  const dock = document.querySelector('.desktop-play #main > #play-tabs');
  const drawer = dock && document.querySelector('.drawer.open');
  if (drawer) {
    if (host.parentElement !== drawer) drawer.append(host);
  } else if (dock && host.nextElementSibling !== dock) dock.before(host);
  else if (!host.isConnected) document.body.appendChild(host);
}
function ensure() {
  if (!host) {
    host = document.createElement('div'); host.id = 'toasts'; host.setAttribute('aria-live', 'polite');
    // Одна и та же лента переезжает в досье вместе с активными сообщениями.
    new MutationObserver(place).observe(document.body, {attributes:true, attributeFilter:['class']});
  }
  place();
  return host;
}
const ICONS = { success: 'check', error: 'alert', info: 'info' };

function show(kind, title, msg = '', ms, closeLabel='Закрыть') {
  const h = ensure();
  // не дублируем одинаковые подряд
  const key = kind + title + msg;
  const dup = [...h.children].find(c => c.dataset.key === key);
  if (dup?.contains(document.activeElement)) return () => dup.querySelector('.t-x').click();
  // Прокручивали список до конца? При нескольких сообщениях сохраняем последнюю строку.
  const pinned = h.parentElement?.id === 'main' ? [...document.querySelectorAll('#view .vt, #view .cards-scroll')]
    .filter(list => list.clientHeight && list.scrollTop > 0 && list.scrollHeight - list.clientHeight - list.scrollTop < 1) : [];
  dup?.remove();
  const el = document.createElement('div');
  el.className = `toast ${kind}`; el.dataset.key = key; el.setAttribute('role', kind === 'error' ? 'alert' : 'status');
  el.innerHTML = `${icon(ICONS[kind], 't-ico')}<div class="t-body"><div class="t-title">${esc(title)}</div>${msg ? `<div class="t-msg">${esc(msg)}</div>` : ''}</div><button class="t-x" aria-label="Закрыть">${icon('close')}</button>`;
  const button = el.querySelector('.t-x');
  button.setAttribute('aria-label', closeLabel+': '+title);
  let t;
  const close = () => {
    if (el.classList.contains('out')) return;
    clearTimeout(t);
    el.classList.add('out');
    if (button === document.activeElement) {
      const next = [...h.querySelectorAll('.toast:not(.out) .t-x')].at(-1);
      if (next) next.focus();
      else {
        const panel = h.closest('.drawer.open');
        const back = previous?.isConnected && !previous.disabled && (!panel || panel.contains(previous))
          ? previous : panel?.querySelector('[data-dr=close]') || document.querySelector('#play-tabs [aria-current]') || document.getElementById('play-open');
        previous = null;
        back?.focus({preventScroll:true});
      }
    }
    button.disabled = true;
    if (parseFloat(getComputedStyle(el).transitionDuration)) setTimeout(() => el.remove(), 220);
    else el.remove();
  };
  button.onclick = close;
  h.appendChild(el);
  while (h.children.length > 5) h.querySelector('.toast:not(:focus-within)').remove();
  const life = ms ?? (kind === 'error' ? 7000 : 4200);
  for (const list of pinned) list.scrollTop = list.scrollHeight;
  if (!h.matches(':hover, :focus-within') && h.scrollHeight > h.clientHeight) {
    h.scrollTop += el.getBoundingClientRect().top - h.getBoundingClientRect().top;
  }
  const pause = () => clearTimeout(t);
  const resume = () => {
    pause();
    if (!el.matches(':hover, :focus-within, .out')) t = setTimeout(close, 2000);
  };
  t = setTimeout(close, life);
  button.onfocus = e => {
    pause();
    if (!h.contains(e.relatedTarget)) previous = e.relatedTarget;
  };
  el.onmouseenter = pause;
  el.onmouseleave = button.onblur = resume;
  return close;
}
export const toast = {
  success: (t, m, ms) => show('success', t, m, ms),
  error: (t, m, ms) => show('error', t, m, ms),
  info: (t, m, ms, closeLabel) => show('info', t, m, ms, closeLabel),
};
