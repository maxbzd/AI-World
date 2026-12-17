import { reading } from './preferences.js';

export function enterPage(view, title) {
  if (!reading()) return;
  view.setAttribute('aria-label', title || 'Содержание');
  if (document.querySelector('.drawer.open, dialog[open], .modal-back, .menu')) return;
  // A newly mounted chapter (e.g. Internet) may already have focused its own heading.
  if (!view.contains(document.activeElement)) {
    view.focus({preventScroll:true});
  }
}

// Remember a logical source as well as its node. The feed may repaint behind
// the modal, replacing buttons and changing the conversation being shown.
let anchor;
const tabbable = 'button, a[href], input, select, textarea, summary, [tabindex], [contenteditable="true"]';
function wrap(e) {
  if (e.defaultPrevented || e.key !== 'Tab' || e.ctrlKey || e.altKey || e.metaKey) return;
  const panel = e.currentTarget;
  const elements = [...panel.querySelectorAll(tabbable)].filter(el =>
    el.tabIndex >= 0 && !el.matches(':disabled') && !el.closest('[inert], [hidden]') &&
    el.getClientRects().length && getComputedStyle(el).visibility === 'visible');
  const first = elements[0] || panel;
  const last = elements.at(-1) || panel;
  if (!elements.includes(e.target) || e.target === (e.shiftKey ? first : last)) {
    e.preventDefault();
    (e.shiftKey ? last : first).focus();
  }
}

export function enterDrawer(panel, source) {
  if (!reading()) return;
  const app = document.getElementById('app');
  anchor = {
    app: app.inert ? null : app,
    key: source?.dataset.rdkey,
    thread: document.querySelector('.thread.on')?.dataset.k,
    page: document.body.dataset.section
  };
  app.inert = true;
  panel.addEventListener('keydown', wrap);
}

export function leaveDrawer(panel, source) {
  if (!anchor) return source;
  panel.removeEventListener('keydown', wrap);
  const { app, key, thread, page } = anchor;
  anchor = null;
  if (app) app.inert = false;
  const view = document.getElementById('view');
  if (page !== document.body.dataset.section ||
      thread !== document.querySelector('.thread.on')?.dataset.k) return view;
  if (source?.isConnected && source !== document.body) return source;
  return (key && view.querySelector('[data-rdkey="' + CSS.escape(key) + '"]')) || view;
}
