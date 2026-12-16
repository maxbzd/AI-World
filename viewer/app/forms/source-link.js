// Only data from the successful, repeated #101 follow result.
const integer = n => Number.isSafeInteger(n) && n > 0;
const world = s => typeof s === 'string' && /^[A-Za-z0-9_.-]{1,96}$/.test(s);
const exact = (o, keys) => o && typeof o === 'object' && !Array.isArray(o) &&
  Object.keys(o).length === keys.length && keys.every(k => Object.hasOwn(o,k));

const labels = Object.freeze({
  booking:'Запись', application:'Заявка', survey:'Анкета', vote:'Голосование', order:'Заказ'
});

export function formPointers(payload, page, publishedSeq) {
  const src = payload?.source;
  if (!exact(payload,['source','forms']) || !page || page.kind !== 'page' ||
      !exact(src,['world_id','site_id','page_id','version','published_seq']) ||
      !world(src.world_id) || src.world_id !== page.world_id ||
      ![src.site_id,src.page_id,src.version,src.published_seq].every(integer) ||
      src.site_id !== page.site_id || src.page_id !== page.id || src.version !== page.version ||
      src.published_seq !== publishedSeq || !Array.isArray(payload.forms) ||
      payload.forms.length > 32) return [];
  const seen = new Set(), links = [];
  for (const row of payload.forms) {
    if (!exact(row,['page_id','version','kind']) || !integer(row.page_id) || !integer(row.version) ||
        typeof row.kind !== 'string' || !Object.hasOwn(labels,row.kind) || seen.has(row.page_id)) return [];
    seen.add(row.page_id);
    links.push({
      label: labels[row.kind]+' · форма №'+row.page_id,
      // No href, author, or context-selection parameter from the source.
      href: '/forms.html?' + new URLSearchParams({world_id:src.world_id,
        page_id:row.page_id, version:row.version, source_seq:src.published_seq})
    });
  }
  return links;
}
