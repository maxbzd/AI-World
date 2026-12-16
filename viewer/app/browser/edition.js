import {pageRef, validScope} from './model.js';

const integer = (x, min, max) => Number.isSafeInteger(x) && x >= min && x <= max;
const exact = (o, ...keys) => o && typeof o === 'object' && !Array.isArray(o) &&
  Object.keys(o).length === keys.length && keys.every(k => Object.hasOwn(o,k));
const text = (x, max) => typeof x === 'string' && x.length <= max * 2 &&
  [...x].length <= max && /\P{White_Space}/u.test(x) &&
  !/[\u0000-\u0009\u000b-\u001f\u007f-\u009f\u202a-\u202e\u2066-\u2069\p{Cs}]/u.test(x);
const cities = new Set(['kyiv','warsaw','berlin','lisbon','london','newyork','sanfrancisco','tokyo']);
const image = x => exact(x,'city','alt') && cities.has(x.city) && text(x.alt,140);
const maxMinute = (Date.UTC(9999,11,31) - Date.UTC(2019,0,1))/60000;
const max = Number.MAX_SAFE_INTEGER;

function validBlock(x) {
  switch (x?.kind) {
    case 'text':
      return exact(x,'kind','text') && text(x.text,2000);
    case 'photo':
      return exact(x,'kind','image') && image(x.image);
    case 'gallery':
      return exact(x,'kind','images') && Array.isArray(x.images) &&
        x.images.length >= 2 && x.images.length <= 6 && x.images.every(image);
    case 'portfolio':
      return exact(x,'kind','title','description') && text(x.title,100) && text(x.description,1000);
    case 'product':
      return exact(x,'kind','title','amount_minor') && text(x.title,100) && integer(x.amount_minor,1,9999999999);
    case 'schedule':
      return exact(x,'kind','title','start_minute','duration_minutes') && text(x.title,100) &&
        integer(x.duration_minutes,1,1440) && integer(x.start_minute,0,maxMinute-x.duration_minutes);
    case 'document':
      return exact(x,'kind','title','text') && text(x.title,100) && text(x.text,8000);
    case 'contacts':
      return exact(x,'kind','resident_id') && integer(x.resident_id,1,0xffffffff);
    default:
      return false;
  }
}

const destination = x => validScope(x?.world_id) && pageRef(x,x.world_id);

export function editionPath(ref) {
  if (!destination(ref)) return null;
  // No fallback to an address lookup, a card list, a current version or editor.
  return '/api/builder?' + new URLSearchParams({world_id:ref.world_id, site_id:ref.site_id,
    page_id:ref.id, version:ref.version});
}

export function edition(reply, ref, afterMinute) {
  if (!destination(ref) || reply?.world_id !== ref.world_id || !integer(reply.minute,afterMinute,max) ||
      !integer(reply.revision,1,max)) return null;
  const p = reply.data;
  if (p?.world_id !== ref.world_id || p.site_id !== ref.site_id ||
      p.page_id !== ref.id || p.version !== ref.version || p.state !== 'published' ||
      p.visibility !== 'public' || !integer(p.at_minute,0,Math.min(reply.minute,maxMinute)) ||
      !integer(p.published_seq,1,reply.revision) || !integer(p.source_seq,1,p.published_seq)) return null;
  const c = p.content;
  if (!exact(c,'title','blocks') || c.title !== p.title || !text(c.title,100) ||
      !Array.isArray(c.blocks) || c.blocks.length < 1 || c.blocks.length > 24 ||
      !c.blocks.every(validBlock) || new TextEncoder().encode(JSON.stringify(c)).length > 32768) return null;
  return {kind:'page', title:c.title, version:ref.version, id:ref.id, site:ref.site_id,
    // A public edition is not a grant to show the owner, author or their contacts.
    blocks:c.blocks.map(b=>b.kind === 'contacts' ? {kind:'contacts'} : b)};
}
