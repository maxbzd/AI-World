// The archive is a read-only view, not a second store. Trust only public
// /api/builder GET results for a single save and revision. Never read /desk.
export const id = n => Number.isSafeInteger(n) && n > 0;
const resident = n => id(n) && n <= 0xffffffff;
const minute = n => Number.isSafeInteger(n) && n >= 0 && n <= 4197598560;
const scope = s => typeof s === 'string' && /^[a-z0-9_.-]{1,96}$/i.test(s);
function check(ok) {
  if (!ok) throw new Error('changed');
}
function exact(x, fields) {
  check(x && typeof x === 'object' && !Array.isArray(x) &&
    Object.keys(x).length === fields.split(' ').length && fields.split(' ').every(k => Object.hasOwn(x, k)));
}
function text(s, limit) {
  check(typeof s === 'string' && s.trim() && s.length <= limit * 2 &&
    Array.from(s).length <= limit && !/[\x00-\x09\x0b-\x1f\x7f-\x9f\u202a-\u202e\u2066-\u2069]/u.test(s));
}
function image(i) {
  exact(i, 'city alt');
  check(['kyiv', 'warsaw', 'berlin', 'lisbon', 'london', 'newyork', 'sanfrancisco', 'tokyo'].includes(i.city));
  text(i.alt, 140);
}
function block(b, owner) {
  const schema = {
    text: 'text', photo: 'image', gallery: 'images', portfolio: 'title description',
    product: 'title amount_minor', schedule: 'title start_minute duration_minutes',
    document: 'title text', contacts: 'resident_id'
  };
  check(b && typeof b.kind === 'string' && Object.hasOwn(schema, b.kind));
  exact(b, 'kind ' + schema[b.kind]);
  if ('title' in b) text(b.title, 100);
  switch (b.kind) {
    case 'text': text(b.text, 2000); break;
    case 'document': text(b.text, 8000); break;
    case 'photo': image(b.image); break;
    case 'gallery':
      check(Array.isArray(b.images) && b.images.length >= 2 && b.images.length <= 6);
      b.images.forEach(image);
      break;
    case 'portfolio': text(b.description, 1000); break;
    case 'product': check(id(b.amount_minor) && b.amount_minor <= 9999999999); break;
    case 'schedule':
      check(minute(b.start_minute) && id(b.duration_minutes) && b.duration_minutes <= 1440 &&
        minute(b.start_minute + b.duration_minutes));
      break;
    case 'contacts': check(resident(owner) && b.resident_id === owner); break;
  }
}
export function date(n) {
  check(minute(n));
  const d = new Date(Date.UTC(2019, 0, 1) + 60000 * n);
  return d.toLocaleString('ru-RU', {dateStyle:'long', timeStyle:'short', timeZone:'UTC'});
}
const fields = 'world_id site_id page_id version route state visibility title';
function card(p, key, detail) {
  check(p && typeof p === 'object');
  const owner = Object.hasOwn(p, 'owner_id');
  const author = Object.hasOwn(p, 'author');
  exact(p, fields + (owner ? ' owner_id' : '') + (detail ?
    ' source_seq published_seq at_minute content' + (author ? ' author' : '') : ''));
  check(!owner || resident(p.owner_id));
  check(p.world_id === key.world_id && id(p.site_id) && id(p.page_id) && id(p.version) &&
    p.version <= 128 && p.state === 'published' && p.visibility === 'public');
  check(typeof p.route === 'string' && /^\/[a-z0-9_-]{1,48}$/.test(p.route));
  text(p.title, 100);
  if (detail) {
    check(p.site_id === key.site_id && p.page_id === key.page_id &&
      (key.version === undefined || p.version === key.version));
    check((!author || owner && p.author === p.owner_id) && minute(p.at_minute) && id(p.source_seq) && id(p.published_seq) &&
      p.page_id <= p.source_seq && p.source_seq < p.published_seq);
    exact(p.content, 'title blocks');
    const blocks = p.content.blocks;
    check(p.content.title === p.title && Array.isArray(blocks) && blocks.length && blocks.length <= 24);
    blocks.forEach(b => block(b, p.owner_id));
    check(new TextEncoder().encode(JSON.stringify(p.content)).length <= 32 * 1024);
  }
}
export function keyFrom(raw) {
  const u = new URLSearchParams(raw);
  check([...u.keys()].every(k => /^[a-z_]+$/.test(k)));
  const keys = [...u.keys()].sort().join(' ');
  const world_id = u.get('world_id');
  check(scope(world_id));
  const key = {world_id};
  if (keys === 'world_id') return key;
  if (keys === 'after world_id') key.after = Number(u.get('after'));
  else {
    check(keys === 'page_id site_id version world_id');
    for (const k of ['site_id','page_id','version']) key[k] = Number(u.get(k));
    check(key.version <= 128);
  }
  for (const [k,n] of Object.entries(key)) if (k !== 'world_id') check(id(n) && String(n) === u.get(k));
  return key;
}
export function pointer({world_id, site_id, page_id, version}) {
  return keyFrom(new URLSearchParams({world_id, site_id, page_id, version}));
}
function frame(x, key) {
  exact(x, 'world_id revision minute data');
  check(x.world_id === key.world_id && id(x.revision) && minute(x.minute));
  if (key.page_id) {
    if (x.data !== null) {
      card(x.data, key, true);
      check(x.data.at_minute <= x.minute && x.data.published_seq <= x.revision && x.data.site_id <= x.data.page_id);
    }
  } else {
    check(Array.isArray(x.data) && x.data.length <= 32);
    let last = key.after || 0;
    for (const p of x.data) {
      card(p, key, false);
      check(p.page_id > last && p.page_id <= x.revision && p.site_id <= p.page_id);
      last = p.page_id;
    }
  }
  return x;
}
export function same(x, y) {
  return x.world_id === y.world_id && x.revision === y.revision && x.minute === y.minute;
}
const options = {cache:'no-store', mode:'same-origin', redirect:'error', referrerPolicy:'no-referrer'};
async function get(key, signal) {
  const response = await fetch('/api/builder?' + new URLSearchParams(key), {...options, signal});
  if (response.status === 404) throw new Error('missing');
  check(response.ok);
  return frame(await response.json(), key);
}
export function stamp(world_id, signal) {
  // Read zero bodies; ask for a card after the last possible ID.
  return get({world_id, after:Number.MAX_SAFE_INTEGER}, signal);
}
export async function read(key, signal, request = get) {
  const view = await request(key, signal);
  frame(view, key);
  const history = [];
  if (key.page_id && view.data) {
    // Editions below first_visible return null. Do not display their titles.
    const {world_id, site_id, page_id} = key;
    const latest = {world_id, site_id, page_id};
    const head = frame(await request(latest, signal), latest);
    check(same(view, head));
    const tip = head.data;
    if (tip) {
      check(tip.version >= key.version && tip.owner_id === view.data.owner_id &&
        tip.route === view.data.route);
      if (tip.version === key.version) {
        check(tip.published_seq === view.data.published_seq &&
          tip.source_seq === view.data.source_seq && tip.author === view.data.author &&
          tip.at_minute === view.data.at_minute && JSON.stringify(tip.content) === JSON.stringify(view.data.content));
      }
    }
    // With the current #102 policy a contact-only edition can be absent in
    // between readable releases, including the latest. Do not infer its title.
    const high = Math.min(tip?.version ?? key.version, key.version + 2);
    let upper = tip?.version > high ? tip.published_seq : Infinity;
    let later = tip?.at_minute ?? view.data.at_minute;
    for (let version = high; version >= Math.max(1, high - 4); version--) {
      const exactKey = {...latest, version};
      const x = version === key.version ? view : version === tip?.version ? head :
        frame(await request(exactKey, signal), exactKey);
      check(same(x, view));
      const p = x.data;
      if (!p) continue;
      check(p.owner_id === view.data.owner_id && p.route === view.data.route && p.published_seq < upper && p.at_minute <= later);
      later = p.at_minute;
      upper = p.published_seq;
      history.push({key:pointer(p), published_seq:p.published_seq, at_minute:p.at_minute});
    }
    if (tip?.version > high) {
      history.unshift({key:pointer(tip), published_seq:tip.published_seq, at_minute:tip.at_minute});
    }
  }
  const tipKey = {world_id:key.world_id, after:Number.MAX_SAFE_INTEGER};
  const current = frame(await request(tipKey, signal), tipKey);
  check(same(view, current) && !current.data.length);
  return {view, history};
}

// Lookup is a *new* visit, never used on Back or when opening a saved edition.
// The response from №101/100 is a pointer, never authority to show a page.
export async function lookup(world, address, signal) {
  check(scope(world));
  if (typeof address !== 'string' || address.length > 196 ||
      !/^[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?\.sim(?:\/[a-z0-9_-]{1,48})*$/i.test(address))
    throw new Error('address');
  const response = await fetch('/api/browser', {
    ...options, signal, method:'POST', body:JSON.stringify({op:'lookup', address}),
    headers:{'Content-Type':'application/json','X-AIWorld':'1','X-AIWorld-World':world}
  });
  if (response.status === 404) throw new Error('resolver');
  check(response.ok);
  const result = await response.json();
  check(result.world_id === world);
  if (result.resolution?.state !== 'open') throw new Error('address');
  const link = result.resolution.link;
  exact(link, 'world_id address hops destination');
  const canonical = address.replace(/^[^/]+/, s => s.toLowerCase());
  check(link.world_id === world && link.address === canonical &&
    Array.isArray(link.hops) && link.hops.length && link.hops.length <= 8);
  for (const hop of link.hops) {
    exact(hop, 'domain_id tenure_seq binding_seq');
    check(id(hop.domain_id) && id(hop.tenure_seq) && id(hop.binding_seq));
  }
  const target = link.destination;
  if (target?.kind !== 'page') throw new Error('address');
  exact(target, 'world_id kind site_id id version');
  check(target.world_id === world && id(target.site_id) && id(target.id) && id(target.version));
  return pointer({...target, page_id:target.id});
}
