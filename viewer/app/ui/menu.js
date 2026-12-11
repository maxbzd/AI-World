// Выпадающее меню у якорного элемента. items: [{id,label,hint,on,disabled}|{header}]
import { esc } from '../core/util.js';
import { icon } from './icons.js';

let open = null;
export function closeMenu() { if (open) { open.el.remove(); document.removeEventListener('pointerdown', open.off, true); document.removeEventListener('keydown', open.key, true); open = null; } }
export function openMenu(anchor, items, onPick, { align = 'left', width } = {}) {
  closeMenu();
  const el = document.createElement('div'); el.className = 'menu'; el.setAttribute('role', 'menu');
  el.innerHTML = items.map((it, i) => it.header ? `<div class="menu-h">${esc(it.header)}</div>` :
    `<button role="menuitem" data-i="${i}" class="${it.on ? 'on' : ''}"${it.disabled ? ' disabled' : ''}>${it.icon ? icon(it.icon) : ''}<span>${esc(it.label)}</span>${it.hint ? `<small>${esc(it.hint)}</small>` : ''}${it.on ? icon('check', 'check') : ''}</button>`).join('');
  document.body.appendChild(el);
  if (width) el.style.minWidth = width + 'px';
  const r = anchor.getBoundingClientRect(), w = el.offsetWidth, h = el.offsetHeight;
  let x = align === 'right' ? r.right - w : r.left, y = r.bottom + 6;
  if (y + h > innerHeight - 8) y = Math.max(8, r.top - h - 6);
  x = Math.max(8, Math.min(innerWidth - w - 8, x));
  el.style.left = x + 'px'; el.style.top = y + 'px';
  const btns = [...el.querySelectorAll('button:not([disabled])')];
  let fi = Math.max(0, btns.findIndex(b => b.classList.contains('on')));
  const focus = () => btns.forEach((b, i) => { b.classList.toggle('focus', i === fi); if (i === fi) b.focus({ preventScroll: true }); });
  el.onclick = e => { const b = e.target.closest('button[data-i]'); if (!b) return; const it = items[Number(b.dataset.i)]; closeMenu(); onPick(it); };
  const off = e => { if (!el.contains(e.target) && !anchor.contains(e.target)) closeMenu(); };
  const key = e => {
    if (e.key === 'Escape') { e.stopPropagation(); closeMenu(); anchor.focus?.(); }
    else if (e.key === 'ArrowDown') { e.preventDefault(); fi = (fi + 1) % btns.length; focus(); }
    else if (e.key === 'ArrowUp') { e.preventDefault(); fi = (fi - 1 + btns.length) % btns.length; focus(); }
  };
  document.addEventListener('pointerdown', off, true); document.addEventListener('keydown', key, true);
  open = { el, off, key }; focus();
  return el;
}
