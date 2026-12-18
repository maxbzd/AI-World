// Desktop can replace the save without changing the tab, URL, seed or entity IDs.
// Keep the very same object until that opening ends. Never reuse it, even on A → B → A.
const standalone = { id: null, token: '' };
export let view = standalone;
let notify, timer, ticket = 0, desktop = false;

function publish(next) {
  if (view !== undefined && view?.token === next?.token && view?.id === next?.id) return;
  const previous = view;
  view = next;
  notify(next, previous);
}

function schedule() {
  clearTimeout(timer);
  if (view !== standalone) timer = setTimeout(checkView, 1000);
}

// A failed or superseded check is not evidence for continuing to use the last save.
export function loseView(owner) {
  if (!owner?.token || view !== owner) return;
  ++ticket;
  publish(null);
  schedule();
}

let firstSnapshot;
export function takeSnapshot() {
  const snapshot = firstSnapshot;
  firstSnapshot = null;
  return snapshot;
}

async function identify(signal) {
  // The same viewer is shipped with the single-world server. Use its ordinary
  // first snapshot rather than guessing from a missing Desktop endpoint.
  let snapshot, token;
  if (!desktop) {
    const world = await fetch('/api/world', { cache: 'no-store', signal });
    if (!world.ok) return {};
    snapshot = await world.json();
    token = world.headers.get('x-aiworld-view');
    if (!token) return { next: standalone, snapshot };
  }
  const res = await fetch('/app/api/ping', { cache: 'no-store', signal });
  if (!res.ok) return {};
  const info = await res.json();
  const v = info?.view;
  if (info?.app !== 'aiworld' || !v?.id || !v.token) return {};
  return { next: v, snapshot: token === v.token && snapshot?.world_id === v.id ? snapshot : null };
}

export async function checkView() {
  if (!notify || view === standalone) return;
  const n = ++ticket;
  clearTimeout(timer);
  const ctl = new AbortController();
  // Loading the first snapshot may wait behind a long turn. Subsequent checks
  // only read Desktop's pointer and never wait on the simulation thread.
  const deadline = setTimeout(() => ctl.abort(), desktop ? 4000 : 60000);
  let result;
  try { result = await identify(ctl.signal); }
  catch { result = {}; }
  finally { clearTimeout(deadline); }
  if (n !== ticket) return;
  const { next, snapshot } = result;
  if (next?.token) desktop = true;
  firstSnapshot = snapshot;
  publish(next || null);
  schedule();
}

export function watchView(onChange) {
  notify = onChange;
  view = undefined;
  addEventListener('focus', checkView);
  document.addEventListener('visibilitychange', () => { if (!document.hidden) checkView(); });
  addEventListener('pagehide', e => { if (e.persisted) loseView(view); });
  addEventListener('pageshow', e => { if (e.persisted) checkView(); });
  checkView();
}

export const viewQuery = () => view?.token ? 'aiw_view=' + encodeURIComponent(view.token) : '';
