import { bus, R } from '../core/store.js';
import { route, setParams } from '../core/router.js';
import { openGod } from '../ui/god.js';
import { ticket, takeDossier } from './entry.js';
import { currentName, project, Session, sections } from './model.js';
import { list, render, unavailable } from './view.js';

// Retain reference-only history while other R6 sections are mounted, but
// invalidate even an inactive workspace immediately when the host changes.
let session = null;
R.world.subscribe(() => {
  if (session?.id !== R.world.value?.world_id) session = null;
});
addEventListener('pagehide', () => { session = null; });

export default function mountInternet(host) {
  const panel = document.createElement('div');
  panel.className = 'page net98';
  host.append(panel);
  const view = document.getElementById('view');
  let check = null, alive = true, scope = null, notice = '', god = false;
  const active = () => alive && route.page === 'internet';
  const ready = () => active() && scope && scope.id === R.world.value?.world_id &&
    session?.id === scope.id && session.frame;
  const keyOf = el => el?.dataset.net ? JSON.stringify([el.dataset.net, el.dataset.key, el.dataset.zone]) : '';
  const focus = key => [...panel.querySelectorAll('[data-net]')].find(el => keyOf(el) === key);

  function remember() {
    if (!ready()) return;
    session.frame.y = view.scrollTop;
    const el = document.activeElement;
    session.frame.focus = keyOf(el);
    session.frame.selection = el?.dataset?.net === 'search' ? [el.selectionStart, el.selectionEnd] : null;
  }
  function draw(restore = true) {
    if (!ready()) return;
    const frame = session.frame;
    panel.dataset.page = frame.key;
    panel.innerHTML = render(session, scope.name, notice, god);
    if (route.r != null || route.c != null) return;
    const target = restore && frame.focus && focus(frame.focus);
    (target || panel.querySelector('h1')).focus({preventScroll:true});
    if (frame.selection && target?.dataset?.net === 'search') target.setSelectionRange(...frame.selection);
    view.scrollTop = restore ? frame.y : 0;
  }
  function replaceToken() {
    // Only run outside the router's synchronous apply(). No name, query or
    // resident ID goes into the URL, no extra history item on initial mount.
    const token = session.desk.active, before = route.params.n98;
    queueMicrotask(() => {
      if (ready() && route.params.n98 === before && before !== token &&
          session.desk.active === token) setParams({ n98: token });
    });
  }
  function routeFrame() {
    if (!scope || !session) return;
    if (!active()) {
      // R6 resets #view when the next lazy page mounts. Capture before then,
      // even when leaving via the global dock rather than an Internet link.
      if (alive && session.id === scope.id && session.frame) session.frame.y = view.scrollTop;
      return;
    }
    const token = route.params.n98;
    if (token && token === session.desk.active && session.frame) return;
    remember();
    notice = '';
    god = false;
    const launch = takeDossier(token);
    if (launch && launch.scope === session.id && session.open('person:' + launch.resident, false)) {
      session.frame.dossier = true;
      replaceToken();
    } else if (!session.restore(token)) {
      if (token) notice = 'Эта страница больше недоступна. Открыта главная текущего мира.';
      session.open('home', false);
      replaceToken();
    }
    draw();
  }
  function fail(text, retry = true) {
    scope = null;
    panel.removeAttribute('data-page');
    panel.innerHTML = unavailable(text, retry);
  }

  async function verify() {
    if (!active()) return;
    remember();
    check?.abort();
    const request = check = new AbortController();
    const id = R.world.value?.world_id;
    fail('Проверяем открытый мир…', false);
    if (R.world.error) return fail('Не удалось получить снимок мира.');
    if (!R.world.value) return;
    if (!id) return fail('Нет идентификатора сохранения. Откройте мир в Desktop.');
    const timer = setTimeout(() => request.abort(), 7500);
    try {
      const response = await fetch('/app/api/worlds', { cache:'no-store', signal:request.signal });
      if (!response.ok) throw new Error('Desktop');
      const name = currentName(await response.json(), id);
      if (!active() || request !== check || request.signal.aborted) return;
      const data = project(R.world.value);
      if (!name || !data || data.id !== id) {
        session = null;
        return fail('Мир изменился или данные не совпали. Вернитесь в «Мои миры».');
      }
      scope = { id, name };
      if (session?.id === id) session.refresh(data);
      else session = new Session(data, ticket());
      if (session.frame && session.desk.active === route.params.n98) draw();
      else routeFrame();
    } catch {
      if (active() && request === check) fail('Не удалось подтвердить мир. Данные скрыты.');
    } finally {
      clearTimeout(timer);
    }
  }

  function visit(key, resume = false) {
    const d = session.desk;
    const saved = resume && [...d.frames.values()].reverse().find(f => f.key === key);
    if (session.frame.key === key) return;
    const token = session.open(key);
    if (!token) return;
    if (saved) Object.assign(session.frame, { ...saved, parent:session.frame.parent, dossier:false, localBack:false });
    notice = '';
    god = false;
    setParams({ n98: token }, false);
    draw();
  }
  function updateList() {
    const frame = session.frame;
    panel.querySelector('#n98-results').innerHTML = list(session);
    const defaults = panel.querySelector('#n98-default');
    if (defaults) defaults.hidden = !!frame.query.trim();
  }

  panel.oninput = e => {
    if (ready() && e.target.dataset.net === 'search') {
      session.frame.query = e.target.value.slice(0,100);
      session.frame.count = 18;
      updateList();
    }
  };
  panel.onchange = e => {
    if (!ready() || !session.personal) return;
    remember();
    const el = e.target, { net, key } = el.dataset;
    if (net === 'browser' && session.choose(Number(el.value))) {
      god = false;
      notice = '';
      replaceToken();
      draw();
      panel.querySelector('[data-net=browser]').focus({preventScroll:true});
    } else if (net === 'section' && Object.hasOwn(sections,key)) {
      session.desk.hidden[el.checked ? 'delete' : 'add'](key);
      draw();
    }
  };
  panel.onclick = e => {
    const el = e.target.closest('[data-net]');
    if (!el) return;
    const { net, key, zone } = el.dataset;
    if (net === 'switch') {
      check?.abort();
      session = scope = null;
      return;
    }
    if (net === 'retry') {
      if (R.world.error) R.world.load();
      else verify();
      return;
    }
    if (!ready()) return;
    remember();
    const desk = session.desk;
    notice = '';
    switch (net) {
      case 'watch': case 'personal':
        session.personal = net === 'personal';
        god = false;
        return draw();
      case 'god':
        god = true;
        draw();
        panel.querySelector('[data-net=cancel-god]').focus();
        return;
      case 'cancel-god':
        god = false;
        draw();
        panel.querySelector('[data-net=god]').focus();
        return;
      case 'confirm-god':
        if (!god) return;
        god = false;
        draw();
        panel.querySelector('[data-net=god]').focus();
        return openGod({});
      case 'home': return visit('home');
      case 'visit': return visit(key, zone === 'tab' || zone === 'recent');
      case 'close':
        desk.tabs = desk.tabs.filter(ref => ref !== key);
        if (session.frame.key !== key) return draw();
        session.open('home',false);
        replaceToken();
        return draw();
      case 'back':
        if (session.frame.localBack && session.restore(session.frame.parent)) {
          god = false;
          replaceToken();
          draw();
        } else if (desk.frames.has(session.frame.parent) || session.frame.dossier) history.back();
        return;
      case 'save':
        session.save();
        return draw();
      case 'sort':
        session.frame.sort = !session.frame.sort;
        return draw();
      case 'more': {
        const count = session.frame.count;
        session.frame.count += 18;
        updateList();
        panel.querySelectorAll('[data-zone=results]')[count]?.focus();
      }
    }
  };

  const offRoute = bus.on('route', routeFrame);
  const offWorld = R.world.subscribe(() => {
    if (!active()) return;
    if (!scope || R.world.error || R.world.value?.world_id !== scope.id) return verify();
    const data = project(R.world.value);
    if (!data || !session) return verify();
    remember();
    session.refresh(data);
    if (!session.frame) return routeFrame();
    draw();
  });
  const hide = () => {
    check?.abort();
    fail('Мир приостановлен.',false);
  };
  const show = e => { if (e.persisted) verify(); };
  addEventListener('pagehide',hide);
  addEventListener('pageshow',show);
  addEventListener('focus',verify);
  verify();
  return { destroy() {
    alive = false;
    check?.abort();
    offRoute();
    offWorld();
    removeEventListener('pagehide',hide);
    removeEventListener('pageshow',show);
    removeEventListener('focus',verify);
    panel.remove();
  } };
}
