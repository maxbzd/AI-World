// Глобальные ящики справа: досье жителя и карточка компании. Управляются маршрутом (?r=… / ?c=…).
import { bus, R } from '../core/store.js';
import { route, closeDrawer, drawerBack, drawerDepth } from '../core/router.js';
import { icon } from './icons.js';
import { mountResident } from './resident.js';
import { mountCompany } from './company.js';
import { godOpen } from './god.js';
import { toast } from './toast.js';

let scrim, panel, cur = null, restoreFocus = null, closing = null;
const trail = []; // Состояние ящиков, к которым можно вернуться кнопкой «Назад».

export function mountDrawers() {
  scrim = document.createElement('div'); scrim.className = 'dr-scrim'; scrim.onclick = () => closeDrawer();
  panel = document.createElement('aside'); panel.className = 'drawer'; panel.setAttribute('role', 'dialog'); panel.tabIndex = -1; panel.setAttribute('aria-modal', 'true'); panel.setAttribute('aria-label', 'Подробности');
  panel.innerHTML = `<header class="dr-top">
      <button class="btn ghost icon" data-dr="back" aria-label="Назад" data-tip="Назад">${icon('chevL')}</button>
      <div class="dr-crumb" id="dr-crumb"></div>
      <button class="btn ghost icon" data-dr="copy" aria-label="Копировать ссылку" data-tip="Копировать ссылку">${icon('link')}</button>
      <button class="btn ghost icon" data-dr="close" aria-label="Закрыть" data-tip="Закрыть  Esc">${icon('close')}</button>
    </header><div class="dr-body" id="dr-body"></div>`;
  document.body.append(scrim, panel);
  panel.addEventListener('click', e => {
    const b = e.target.closest('[data-dr]'); if (!b) return;
    const a = b.dataset.dr;
    if (a === 'close') closeDrawer();
    else if (a === 'back') drawerBack();
    else if (a === 'copy') { navigator.clipboard?.writeText(location.href).then(() => toast.success('Ссылка скопирована'), () => toast.info('Скопируйте ссылку из адресной строки')); }
  });
  document.addEventListener('keydown', e => {
    if (e.key !== 'Escape' || e.defaultPrevented) return;
    if (cur && !godOpen() && !document.querySelector('.modal-back, .menu')) { e.preventDefault(); closeDrawer(); }
  });
  bus.on('world-reset', () => {
    cur?.view?.destroy?.();
    cur = restoreFocus = closing = null;
    trail.length = 0;
    panel.querySelector('#dr-body').replaceChildren();
    panel.querySelector('#dr-crumb').textContent = '';
    panel.inert = true;
    panel.setAttribute('aria-hidden', 'true');
    panel.classList.remove('open');
    scrim.classList.remove('open');
    document.body.classList.remove('has-drawer');
  });
  bus.on('route', sync);
  sync();
}

function sync() {
  const want = route.c != null ? { t: 'c', id: route.c } : route.r != null ? { t: 'r', id: route.r } : null;
  if (!cur && !want && closing) return; // Let the existing inert exit finish.
  const same = cur && want && cur.t === want.t && cur.id === want.id;
  if (same) { panel.querySelector('[data-dr=back]').hidden = drawerDepth() === 0; return; }
  const depth = drawerDepth();
  if (cur && depth > cur.depth) trail[cur.depth] = cur.view?.checkpoint?.();
  const resume = trail[depth];
  trail.splice(depth);
  const body = panel.querySelector('#dr-body');
  const leaving = cur && !want;
  // Views tear down subscriptions and clear the body immediately. Keep the same
  // nodes (never cloned IDs) for the inert exit only, including a scrolled dossier.
  const nodes = leaving ? [...body.childNodes] : null;
  const scroll = body.scrollTop;
  closing = null;
  if (cur) { cur.view?.destroy?.(); cur = null; }
  if (!want) {
    panel.classList.remove('open'); scrim.classList.remove('open'); document.body.classList.remove('has-drawer');
    panel.inert = true;
    if (restoreFocus?.isConnected) restoreFocus.focus({ preventScroll: true }); restoreFocus = null;
    panel.setAttribute('aria-hidden', 'true');
    const slide = leaving && panel.getAnimations?.().find(a => a.transitionProperty === 'transform');
    if (slide && nodes.length) {
      closing = slide;
      body.replaceChildren(...nodes);
      body.scrollTop = scroll;
      const clear = () => {
        if (closing !== slide) return; // A new drawer superseded the exit.
        closing = null;
        body.replaceChildren();
      };
      slide.finished.then(clear, clear);
    }
    return;
  }
  if (!panel.classList.contains('open')) restoreFocus = document.activeElement;
  panel.inert = false;
  body.scrollTop = 0;
  cur = { ...want, depth, view: null };
  panel.classList.toggle('wide', want.t === 'r');
  panel.querySelector('[data-dr=back]').hidden = drawerDepth() === 0;
  const crumb = panel.querySelector('#dr-crumb');
  crumb.textContent = want.t === 'r' ? `Досье · №${want.id}` : `Компания · №${want.id}`;
  cur.view = (want.t === 'r' ? mountResident : mountCompany)(body, want.id, { resume, setTitle: t => { if (cur && cur.id === want.id) crumb.textContent = t; } });
  panel.classList.add('open'); scrim.classList.add('open'); document.body.classList.add('has-drawer'); panel.removeAttribute('aria-hidden');
  if (!body.contains(document.activeElement)) panel.focus({ preventScroll: true });
}
void R;
