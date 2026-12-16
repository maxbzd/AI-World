// Optional public #104 projection. No import from the optional forms UI.
import {pageRef, validScope} from './model.js';

const positive = n => Number.isSafeInteger(n) && n > 0;
const resident = n => positive(n) && n <= 0xffffffff;
const exact = (o, keys) => o && typeof o === 'object' && !Array.isArray(o) &&
  Object.keys(o).length === keys.length && keys.every(k => Object.hasOwn(o,k));
const sourceKeys = ['world_id','site_id','page_id','version','published_seq'];
const formKeys = ['page_id','version','kind'];
const labels = new Map([
  ['booking','Запись'],['application','Заявка'],['survey','Анкета'],
  ['vote','Голосование'],['order','Заказ'],
]);
const sameSource = (a,b) => a && sourceKeys.every(k => a[k] === b[k]);
const pin = p => exact(p,sourceKeys) && validScope(p.world_id) && sourceKeys.slice(1).every(k => positive(p[k]));
const form = f => exact(f,formKeys) && positive(f.page_id) && positive(f.version) && labels.has(f.kind);

export function linkedForms(payload, dest, published) {
  const release = published?.data;
  // A public text alone is not consent to the identity on a #104 card.
  if (!resident(release?.owner_id) || !pageRef(dest,release.world_id) ||
      release.site_id !== dest.site_id || release.page_id !== dest.id || release.version !== dest.version ||
      release.state !== 'published' || release.visibility !== 'public' ||
      !exact(payload,['source','forms']) || !pin(payload.source) ||
      !Array.isArray(payload.forms) || payload.forms.length > 32) return [];
  const source = {world_id:dest.world_id,site_id:dest.site_id,page_id:dest.id,
    version:dest.version,published_seq:release.published_seq};
  if (!sameSource(payload.source,source)) return [];
  const seen = new Set();
  for (const row of payload.forms) {
    if (!form(row) || seen.has(row.page_id)) return [];
    seen.add(row.page_id);
  }
  return payload.forms.map(row => ({source,form:row}));
}

export const formLabel = ({form:f}) => labels.get(f.kind)+' · форма №'+f.page_id;

export function formPath(pointer, verify=false) {
  const {source,form:f} = pointer || {};
  if (!pin(source) || !form(f)) return null;
  const params = new URLSearchParams({world_id:source.world_id,page_id:f.page_id,
    version:f.version,source_seq:source.published_seq});
  return (verify ? '/api/forms?' : '/forms.html?') + params;
}

export function exactForm(reply, pointer, published) {
  const {source,form:f} = pointer, owner = published.data.owner_id;
  if (!resident(owner) || reply?.world_id !== source.world_id || reply.actor !== null ||
      !Number.isSafeInteger(reply.minute) || reply.minute < published.minute ||
      !Number.isSafeInteger(reply.revision) || reply.revision < published.revision ||
      !Array.isArray(reply.pages) || reply.pages.length !== 1 || reply.more_pages !== false ||
      !Array.isArray(reply.entries) || reply.entries.length !== 0 || reply.more_entries !== false)
    return false;
  const p = reply.pages[0], t = p?.target, host = p?.terms?.source;
  return p?.closed === false && t?.world_id === source.world_id &&
    t.page_id === f.page_id && t.version === f.version && t.owner_id === owner &&
    positive(t.site_id) && positive(t.published_seq) && t.published_seq > source.published_seq &&
    t.published_seq <= reply.revision && p.terms?.service?.kind === f.kind &&
    host?.owner_id === owner && Boolean(sameSource(host,source));
}
