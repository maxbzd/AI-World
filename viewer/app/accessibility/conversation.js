import { reading } from './preferences.js';
import { residentName } from '../core/store.js';
import { count } from '../core/util.js';

export function reader(page, host) {
  if (!reading()) return null;
  const get = selector => host.querySelector(selector);
  // Small screens keep a one-row preview. Open the list in its place, not a second drawer.
  const compact = matchMedia('(max-width:680px)');
  let choosing = false;
  function list() {
    choosing = compact.matches;
    get('.chat-layout')?.classList.toggle('read-choosing', choosing);
    (get('.thread.on') || get('#ch-q'))?.focus();
  }
  function selected() {
    choosing = false;
    get('.chat-layout')?.classList.remove('read-choosing');
    get('.chat-body')?.focus();
  }
  page.on(compact, 'change', () => {
    choosing = compact.matches && !!document.activeElement.closest('.rd-contacts');
    get('.chat-layout')?.classList.toggle('read-choosing', choosing);
  });
  function edge(last) {
    const messages = host.querySelectorAll('.chat-body .msg');
    const target = messages[last ? messages.length - 1 : 0];
    if (!target) return;
    target.focus({preventScroll:true});
    target.scrollIntoView({block:last ? 'end' : 'start', behavior:'instant'});
  }
  page.on(host, 'keydown', e => {
    if (e.defaultPrevented || e.isComposing || e.ctrlKey || e.altKey || e.metaKey || e.shiftKey) return;
    const item = e.target.closest('.thread');
    const body = e.target.closest('.chat-body');
    const up = e.key === 'ArrowUp', down = e.key === 'ArrowDown';
    const start = e.key === 'Home', end = e.key === 'End';
    if (e.key === 'Escape' && choosing && e.target.closest('.rd-contacts') && get('.chat-body')) {
      e.preventDefault();
      selected();
    } else if (e.key === 'Escape' && e.target.closest('.chat-pane')) {
      e.preventDefault();
      list();
    } else if (item && (up || down || start || end)) {
      const all = [...host.querySelectorAll('.thread')];
      const i = start ? 0 : end ? all.length - 1 : all.indexOf(item) + (up ? -1 : 1);
      e.preventDefault();
      all[i]?.focus();
    } else if (body && (start || end)) {
      e.preventDefault();
      edge(end);
    } else if (body && (up || down) && e.target.matches('.msg, .chat-body')) {
      const items = [...body.querySelectorAll('.msg')];
      const i = items.indexOf(e.target);
      if (i === -1) {
        const box = body.getBoundingClientRect();
        const visible = items.filter(n => n.getBoundingClientRect().bottom > box.top &&
          n.getBoundingClientRect().top < box.bottom);
        const next = up ? visible.at(-1) : visible[0];
        if (next) { e.preventDefault(); next.focus(); }
      } else {
        // A single message can exceed the viewport at 200%. Leave native
        // scrolling intact until the hidden part has actually been reached.
        const box = body.getBoundingClientRect(), msg = e.target.getBoundingClientRect();
        if ((down && msg.bottom > box.bottom + 1) || (up && msg.top < box.top - 1)) return;
        const next = items[i + (up ? -1 : 1)];
        if (next) {
          e.preventDefault();
          next.focus({preventScroll:true});
          next.scrollIntoView({block:up ? 'end' : 'start', behavior:'instant'});
        }
      }
    }
  });
  page.on(host, 'click', e => {
    const b = e.target.closest('[data-read]');
    if (b?.dataset.read === 'list') list();
    else if (b) edge(b.dataset.read === 'last');
  });

  function decorate(threads, current) {
    const contacts = get('.chat-list');
    get('.chat-layout').classList.toggle('read-choosing', choosing && !!current);
    contacts.setAttribute('role', 'group');
    for (const avatar of host.querySelectorAll('.rd-chats .avatar')) avatar.setAttribute('aria-hidden', 'true');
    contacts.querySelectorAll('.thread').forEach((button, index) => {
      const t = threads[index];
      const names = residentName(t.a) + ' и ' + residentName(t.b);
      button.setAttribute('aria-label', names + ', ' + count(t.msgs.length, 'сообщение', 'сообщения', 'сообщений'));
      button.title = names;
      button.setAttribute('aria-controls', 'reading-pane');
    });
    const body = get('.chat-body');
    get('.chat-pane').id = 'reading-pane';
    if (!body) {
      get('.chat-pane .empty')?.setAttribute('role', 'status');
      return;
    }
    body.setAttribute('role', 'region');
    body.setAttribute('aria-describedby', 'read-keys');
    body.dataset.rdkey = 'body-' + current.key;
    const tools = document.createElement('div');
    tools.className = 'read-tools';
    tools.innerHTML = `<button data-read="list" id="read-list">К списку · ${threads.length}</button>
      <button data-read="first" id="read-first">К началу</button>
      <button data-read="last" id="read-last">В конец</button>
      <span id="read-keys" hidden>Вверх и вниз: по сообщениям. Home и End: первое и последнее загруженные. Escape: к списку диалогов.</span>`;
    body.before(tools);
    for (const button of host.querySelectorAll('.chat-head [data-r]')) {
      button.setAttribute('aria-haspopup', 'dialog');
      button.setAttribute('aria-label', button.textContent + ' · Открыть досье');
    }
    // One journal event can contain multiple message effects. Number each
    // within its event, including siblings before the visible 150-row window.
    let index = current.msgs.length - body.querySelectorAll('.msg').length;
    let occurrence = 0, previous = current.msgs[index]?.seq;
    for (let i = index - 1; i >= 0 && current.msgs[i].seq === previous; i--) occurrence++;
    let day = '';
    for (const row of body.children) {
      if (row.classList.contains('chat-day')) day = row.textContent;
      if (!row.matches('.msg')) continue;
      row.tabIndex = -1;
      const message = current.msgs[index++];
      if (message.seq !== previous) occurrence = 0;
      previous = message.seq;
      row.dataset.rdkey = 'msg-' + current.key + '-' + message.seq + '-' + occurrence++;
      row.setAttribute('role', 'article');
      row.setAttribute('aria-label', 'Сообщение ' + index + ' из ' + current.msgs.length + ', ' +
        residentName(message.from) +
        ', ' + day + ', ' + row.querySelector('time').textContent);
    }
  }
  return { decorate, selected };
}
