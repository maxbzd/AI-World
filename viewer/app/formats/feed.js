// Pure engine-side projection over a *current*, trusted per-world snapshot.
// The UI receives only the result, never the accounts/ACL object or watch history.
import { id, minute, check, norm } from './catalog.js';

export const edge = (a,b) => a + ':' + b;
export const has = (app, feature) => app.features.includes(feature);
export const blocked = (s,a,b) => s.blocks[edge(a,b)] === true || s.blocks[edge(b,a)] === true;
export const follows = (s,a,b) => s.links[edge(a,b)] === true;
export const account = (s,n) => id(n) && s.accounts[n]?.account_id === n &&
  s.accounts[n].status === 'live' ? s.accounts[n] : null;

export function service(s, n) {
  return s.enabled === true && minute(s.now) && id(n)
    ? s.apps.find(a => a.app_id === n && a.status === 'live') : null;
}
export function ruleFor(app, p) {
  return app.rules.find(r => r.format === p.format && r.scopes.includes(p.visibility));
}
export function roomAccess(s, app, n, viewer, writing = false) {
  const room = id(n) && s.rooms[n];
  if (!room || room.app_id !== app.app_id || !id(viewer) ||
      room.members?.[viewer] !== true) return false;
  const role = room.roles[viewer];
  return room.read.includes(role) && (!writing || room.write.includes(role));
}

// A membership, notification, result from a previous page, or forwarded ID is not a grant.
export function readable(s, app, viewer, p) {
  if (!p || !app || p.app_id !== app.app_id || !id(p.post_id) || s.posts[p.post_id] !== p || !minute(p.created_minute) ||
      p.created_minute > s.now || (p.expires_minute !== null &&
      (!minute(p.expires_minute) || p.expires_minute <= s.now))) return false;
  const author = account(s,p.account_id);
  const me = account(s,viewer);
  if (!author || author.app_id !== app.app_id || (viewer !== null &&
      (me?.app_id !== app.app_id || blocked(s,viewer,p.account_id)))) return false;
  const rule = ruleFor(app,p);
  if (!rule || s.removed?.[p.post_id] || (rule.ttl !== null &&
      (p.expires_minute === null || p.expires_minute > p.created_minute + rule.ttl))) return false;
  const self = viewer === p.account_id;
  const followsAuthor = viewer !== null && follows(s,viewer,p.account_id);
  if (!self && !(author.visibility === 'public' ||
      (author.visibility === 'followers' && followsAuthor))) return false;
  if (p.tier && !self) {
    const grant = s.support?.[edge(viewer,p.account_id)];
    if (!grant || !id(grant.tier) || grant.tier < p.tier ||
        !minute(grant.renewal) || s.now >= grant.renewal ||
        (grant.until !== null && grant.until <= s.now)) return false;
  }
  if (p.visibility === 'private' && has(app,'consent')) {
    const acl=s.consent?.[edge(p.recipient_id,p.account_id)];
    if (!acl?.approved || !id(p.permission_id) || p.permission_id!==acl.permission_id) return false;
  }
  switch (p.visibility) {
    case 'public': return true;
    case 'followers': return self || followsAuthor;
    case 'group': return roomAccess(s,app,p.room_id,viewer);
    case 'private': return self || (viewer !== null && p.recipient_id === viewer);
    default: return false;
  }
}

function card(s, app, viewer, p, withOrigin = true) {
  const author = s.accounts[p.account_id], rule = ruleFor(app,p);
  const out = { app_id:p.app_id, post_id:p.post_id, account_id:p.account_id,
    author:author.display_name, handle:author.handle, format:p.format, label:rule.label,
    created_minute:p.created_minute, expires_minute:p.expires_minute,
    visibility:p.visibility, text:p.text, topic:p.topic ?? null, prices:p.prices ? {...p.prices} : null,
    searchable:rule.search && author.visibility==='public' && p.visibility==='public' && !p.tier,
    repost:rule.repost && author.visibility==='public' && p.visibility==='public' && !p.tier };
  for (const field of ['series','episode','duration_minutes','title','room_id','live_at','song'])
    if (p[field] !== undefined) out[field] = p[field];
  if (p.scenes && (p.live_at === undefined || p.live_at <= s.now)) out.scenes = [...p.scenes];
  if (p.live_at !== undefined) out.stage = s.now < p.live_at ? 'scheduled'
    : s.now < p.live_at + p.duration_minutes ? 'live' : 'replay';
  if (p.origin_post_id === null) out.origin_post_id = null;
  else if (withOrigin) {
    const src = s.posts[p.origin_post_id];
    if (src?.post_id === p.origin_post_id && readable(s,app,viewer,src)) {
      out.origin_post_id = src.post_id;
      out.origin = card(s,app,viewer,src,false);
    }
  }
  if (p.format === 'story') out.remaining = p.expires_minute - s.now;
  // No comment count, author or parent ID for hidden conversations.
  out.comments = [];
  const seen = new Set();
  for (const c of s.comments?.[p.post_id] ?? []) {
    const a = account(s,c.actor_account_id);
    if (!a || a.app_id !== app.app_id || c.at_minute > s.now ||
        (c.parent_id !== null && !seen.has(c.parent_id)) ||
        (viewer !== null && blocked(s,viewer,c.actor_account_id)) ||
        (a.visibility !== 'public' && a.account_id !== viewer &&
          !(a.visibility === 'followers' && follows(s,viewer,a.account_id)))) continue;
    seen.add(c.event_id);
    out.comments.push({ event_id:c.event_id, parent_id:c.parent_id,
      author:a.display_name, text:c.text });
  }
  return out;
}

/** viewer is the authenticated account ID or null. Denials intentionally have one shape. */
export function material(s, viewer, appId, postId) {
  const app = service(s,appId), p = id(postId) && s.posts[postId];
  return p?.post_id === postId && readable(s,app,viewer,p) ? card(s,app,viewer,p) : null;
}

// A reference carries no copied content, even in the recipient's inbox.
export function openForward(s, viewer, eventId) {
  const link = id(eventId) && s.linksSent?.[eventId];
  if (!link || link.to !== viewer || account(s,link.from)?.app_id !== link.app_id ||
      blocked(s,viewer,link.from)) return null;
  return material(s,viewer,link.app_id,link.post_id);
}

export function affinity(s, me, p) {
  if (!me) return 0;
  const interest = p.topic && me.interests?.includes(norm(p.topic)) ? 12 : 0;
  const key = edge(me.account_id, p.account_id);
  return interest + (s.preferences[key] ?? 0);
}
const newest = (a,b) => b.created_minute - a.created_minute || b.post_id - a.post_id;

export function feed(s,viewer,options) {
  return page(s,viewer,options,false);
}

function page(s, viewer, {app_id, tab='discover', query='', limit=30,
    author, room, series, format, before = null, strategy='C'}, choosing) {
  const app = service(s,app_id), me = account(s,viewer);
  check(id(limit) && limit <= 100 && typeof query === 'string' && query.length <= 256);
  check(['A','B','C'].includes(strategy));
  if (!app || (viewer !== null && me?.app_id !== app_id)) return [];
  const q = norm(query), result = [];
  const byTopic = new Map();
  for (const p of Object.values(s.posts)) {
    if (!readable(s,app,viewer,p) || (format && format !== p.format)) continue;
    const publicOnly = p.visibility === 'public' && s.accounts[p.account_id].visibility === 'public' &&
      !p.tier;
    const fresh = s.now - p.created_minute < ruleFor(app,p).fresh;
    const followed = me && follows(s,viewer,p.account_id);
    switch (tab) {
      case 'subscriptions':
        if (!followed || !fresh || !['public','followers'].includes(p.visibility)) continue;
        break;
      case 'discover':
        if (!publicOnly || !fresh || p.account_id === viewer || app.ranking === 'invite' ||
            (strategy !== 'A' && followed)) continue;
        break;
      case 'search':
        if (!ruleFor(app,p).search || !publicOnly ||
            (strategy !== 'C' && !fresh) || !q ||
            ![p.text,p.topic,p.title,p.series,s.accounts[p.account_id].display_name]
              .some(x => x && norm(x).includes(q))) continue;
        break;
      case 'profile':
        if (p.account_id !== author || !['public','followers'].includes(p.visibility)) continue;
        break;
      case 'room':
        if (p.visibility !== 'group' || p.room_id !== room) continue;
        break;
      case 'inbox':
        if (p.visibility !== 'private') continue;
        break;
      case 'playlist':
        if (!has(app,'playlist') || !series || p.account_id !== author || p.series !== series) continue;
        break;
      default: return [];
    }
    // Apply affordability and watch history before pagination. Thirty seen
    // items must never hide the only affordable new one on the next page.
    if (choosing && (p.account_id===viewer || !id(p.prices?.read) ||
        p.prices.read > (s.minutes[me.owner_id] ?? 0) || affinity(s,me,p)<0 ||
        Object.hasOwn(s.seen,edge(viewer,p.post_id)) || p.live_at>s.now)) continue;
    result.push(p);
    if (tab === 'discover' && me && strategy === 'C') {
      const friends = me.contacts?.includes(p.account_id);
      const interest = affinity(s,me,p);
      const score = app.ranking === 'interest' ? interest :
        app.ranking === 'friends' ? (friends ? 20 : 0) + interest : 0;
      byTopic.set(p.post_id, score);
    }
  }
  const difference = (a,b) => (byTopic.get(b.post_id) ?? 0) - (byTopic.get(a.post_id) ?? 0);
  if (tab === 'playlist') result.sort((a,b) => a.episode-b.episode || newest(a,b));
  else if (tab === 'profile') {
    const pin=s.pins?.[author];
    result.sort((a,b) => Number(b.post_id===pin)-Number(a.post_id===pin) || newest(a,b));
  } else result.sort((a,b) => difference(a,b) || newest(a,b));
  const index = before === null ? 0 : result.findIndex(p => p.post_id === before) + 1;
  if (before !== null && !index) return [];
  return result.slice(index,index+limit).map(p => card(s,app,viewer,p));
}

// Resident choices, not observer clicks. No implicit debits or post creation.
export function chooseRead(s, viewer, options) {
  const actor = account(s,viewer);
  if (!actor) return null;
  if ((s.busy[actor.owner_id] ?? 0) > s.now) return null;
  return page(s,viewer,{...options,limit:1},true)[0]?.post_id ?? null;
}

export function chooseDraft(s, viewer, alternatives, quote) {
  const me = account(s,viewer);
  if (!me || !service(s,me.app_id) || (s.busy[me.owner_id] ?? 0) > s.now ||
      !minute(s.minutes[me.owner_id])) return null;
  let result = null, best = 0;
  for (const idea of alternatives) {
    const cost = quote(idea);
    if (!id(cost) || !minute(idea.value) || cost > s.minutes[me.owner_id]) continue;
    const utility = idea.value - cost;
    if (utility > best) { best = utility; result = idea; }
  }
  return result;
}
