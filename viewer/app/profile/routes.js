// Entity IDs never leave the current world. The server, not this guard, chooses the viewer.
import { href } from '../core/router.js';
import { archive, historicalId, validId } from './source.js';

const ephemeral = 'session-' + crypto.getRandomValues(new Uint32Array(3)).join('-');
export const scope = world => String(world.world_id ?? ephemeral);
export const path = (world, params = {}) => href('social', {
  params:{profiles:'1',scope:scope(world),...params}
});
export const residentPath = (w,id) => path(w,{resident:id});
export const authorPath = (w,id) => path(w,{
  service:archive.service_key,app:archive.app_id,account:historicalId(id)
});
export const tabs = {
  posts:'Публикации', replies:'Ответы', reposts:'Репосты',
  followers:'Подписчики', following:'Подписки'
};

function id(s) {
  const n = Number(s);
  if (!validId(n) || String(n) !== s) throw new TypeError('Invalid ID');
  return n;
}

export function target(world, params, apps) {
  if (params.profiles !== '1' || params.scope !== scope(world)) return null;
  const { app, service, account, post, resident, tab } = params;
  const dest = {};
  if (resident != null) dest.owner_id = id(resident);
  if (app != null || service != null) {
    dest.app = apps.find(a => a.app_id === id(app) && a.service_key === service);
    if (!dest.app || dest.app.status !== 'live') return null;
  }
  if (account != null) {
    if (!dest.app || resident != null) return null;
    dest.account_id = id(account);
    if (post != null && tab == null) dest.post_id = id(post);
    else if (post != null || (tab != null && !Object.hasOwn(tabs, tab))) return null;
    else dest.tab = tab || 'posts';
  } else if (post != null || tab != null) return null;
  return dest;
}
