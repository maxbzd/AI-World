// Observer only. An injected adapter must use the host's current save + principal,
// never the URL, to authorise every read. No world writes or network fallbacks.
export const archive = { app_id: 8, service_key: 'r6_history', name: 'Архив R6', status: 'live' };
export const historicalId = resident => 2 ** 52 + resident; // №81
export const validId = x => Number.isSafeInteger(x) && x > 0;
export const natural = x => Number.isSafeInteger(x) && x >= 0;
export const PAGE = 40;
// Fail closed on an older revision even if it is the *last* request to complete.
export function acceptPage(page,worldId,revision) {
  if (page == null) return revision;
  if (page.world_id != null && page.world_id !== worldId) throw new Error('world');
  for (const k of ['accounts','posts','events']) {
    if (page[k] != null && (!Array.isArray(page[k]) || page[k].length>PAGE)) throw new Error('page');
  }
  if (page.revision == null) return revision;
  if (!natural(page.revision) || page.revision<revision) throw new Error('stale');
  return page.revision;
}

const topics = new Map([
  ['daily life','Повседневность'],['fitness','Тренировки'],['food','Еда'],
  ['the city','Город'],['work','Работа'],['humor','Юмор']
]);
const unique = array => [...new Set(array)];
const publicRow = row => row?.visibility === 'public' && validId(row.account_id) && validId(row.app_id);

export function visiblePost(p, account, now) {
  return publicRow(account) && publicRow(p) && validId(p.post_id)
    && p.account_id === account.account_id && p.app_id === account.app_id
    && (natural(p.created_minute) ? p.created_minute <= now :
      p.created_minute === null && p.app_id === 8 && typeof p.date === 'string')
    && (p.expires_minute === null ? p.format !== 'story' :
      natural(p.expires_minute) && now < p.expires_minute);
}

// Reverse only explicit R6 edges, never likes, reach, names, messages or diaries.
// These are reading cards, not registration events in seven other services.
export function archiveSource(world, posts) {
  const people = new Map(world.residents.map(r => [r.id,r]));
  const incoming = new Map(), outgoing = new Map(), byOwner = new Map();
  function add(map, id, item) {
    if (!map.has(id)) map.set(id, []);
    map.get(id).push(item);
  }
  for (const r of people.values()) {
    for (const id of unique(r.following || [])) {
      if (id === r.id || !people.has(id)) continue;
      add(incoming,id,r.id);
      add(outgoing,r.id,id);
    }
  }
  const now = world.now_minutes;
  for (const p of posts) {
    if (!people.has(p.author) || !validId(p.id) || p.publicSource === false) continue;
    if (p.visibility != null && p.visibility !== 'public') continue;
    if (p.t != null ? !natural(p.t) || p.t > now : !p.date || p.date > world.date) continue;
    add(byOwner,p.author,{
      post_id:p.id, app_id:8, account_id:historicalId(p.author),
      created_minute:p.t ?? null, date:p.date, visibility:'public', format:'short_text',
      expires_minute:null, origin_post_id:null, text:p.text, topic:p.topic,
      estimated_likes:p.likes, estimated_comments:p.comments
    });
  }
  const accounts = new Map();
  for (const [id,r] of people) {
    if (!incoming.has(id) && !outgoing.has(id) && !byOwner.has(id)) continue;
    const items = byOwner.get(id) || [];
    items.sort((a,b) => b.post_id-a.post_id);
    const account = {
      account_id:historicalId(id), app_id:8, owner_kind:'resident', owner_id:id,
      display_name:r.name, handle:'r6_'+id, visibility:'public', status:'live',
      created_minute:null, topics:unique(items.map(p => topics.get(p.topic) ?? p.topic).filter(Boolean)).slice(0,5)
    };
    accounts.set(account.account_id,account);
  }
  function counters(a) {
    const id = a.owner_id, r = people.get(id);
    const known = incoming.get(id)?.length || 0;
    const estimate = natural(r.followers) && r.followers >= known ? r.followers-known : null;
    return { account_id:a.account_id, followers_known:known, following_known:outgoing.get(id)?.length || 0,
      followers_external_estimate:estimate, estimate_source:estimate == null ? null : 'r6_total_minus_known',
      as_of_minute:now };
  }
  function slice(rows,cursor,limit) {
    const start = Number(cursor ?? 0);
    if (!natural(start) || !validId(limit) || limit > 50) throw new RangeError('page');
    const part = rows.slice(start,start+limit);
    return [part, start+limit < rows.length ? String(start+limit) : null];
  }
  return {
    apps:[archive], world_id:world.world_id,
    catalog({owner_id, query, cursor, limit}) {
      const q = query.toLowerCase();
      const rows = [...accounts.values()].filter(a => (!owner_id || a.owner_id === owner_id)
        && [a.display_name, '@'+a.handle, archive.name, ...a.topics]
          .some(s => s.toLowerCase().includes(q)));
      const [page,next_cursor] = slice(rows,cursor,limit);
      return {accounts:page.map(a => ({...a, counters:counters(a),
        latest:byOwner.get(a.owner_id)?.[0]})), next_cursor};
    },
    profile({account_id, tab, cursor, limit}) {
      const account = accounts.get(account_id);
      if (!account || !['posts','followers','following'].includes(tab)) return null;
      const id = account.owner_id;
      const rows = (tab === 'posts' ? byOwner : tab === 'followers' ? incoming : outgoing).get(id) || [];
      const [page,next_cursor] = slice(rows,cursor,limit);
      return {account, counters:counters(account), tab, next_cursor,
        posts:tab === 'posts' ? page : [],
        accounts:tab !== 'posts' ? page.map(i => accounts.get(historicalId(i))) : []};
    },
    thread({account_id,post_id}) {
      const account = accounts.get(account_id);
      const post = byOwner.get(account?.owner_id)?.find(p => p.post_id === post_id);
      return post ? {account,post} : null;
    }
  };
}
