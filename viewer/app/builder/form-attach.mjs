// The editor selects an exact existing #104 target. It never copies or sends terms.
const keys = ['world_id', 'site_id', 'page_id', 'owner_id', 'version', 'published_seq'];
const positive = n => Number.isSafeInteger(n) && n > 0;
const token = s => typeof s === 'string' && /^[A-Za-z0-9_.-]{1,96}$/.test(s);
export const formLabels = Object.freeze({
  application:'Заявка', booking:'Запись', survey:'Анкета', vote:'Голосование', order:'Заказ',
});

function target(raw) {
  if (!raw || !token(raw.world_id) || !keys.slice(1).every(k => positive(raw[k])) ||
      raw.owner_id > 0xffffffff) return null;
  return Object.fromEntries(keys.map(k => [k,raw[k]]));
}

export function editionSource(edition, scope, actor) {
  const pin = target(edition);
  if (!pin || pin.owner_id !== actor || edition.state !== 'published' ||
      edition.visibility !== 'public' || pin.world_id !== scope.world_id ||
      pin.site_id !== scope.site_id || pin.page_id !== scope.page_id || pin.version !== scope.version ||
      edition.title !== edition.content?.title || !Array.isArray(edition.content?.blocks)) return null;
  return pin;
}

export function formChoices(reply, source, revision, minute) {
  const confirmed = target(reply?.source);
  if (!confirmed || keys.some(k => confirmed[k] !== source[k]) ||
      reply.world_id !== source.world_id || reply.revision !== revision || reply.minute !== minute ||
      !Array.isArray(reply.options) || reply.options.length > 32) return null;
  const choices = [], seen = new Set();
  for (const row of reply.options) {
    const t = target(row?.target);
    if (!t || t.world_id !== source.world_id || t.owner_id !== source.owner_id ||
        t.site_id !== t.page_id || typeof row.title !== 'string' || !row.title.trim() ||
        Array.from(row.title).length > 96 || typeof row.kind !== 'string' || !Object.hasOwn(formLabels,row.kind) ||
        !Number.isSafeInteger(row.unit_minor) || row.unit_minor < 0 ||
        row.unit_minor > 9999999999 || seen.has(t.page_id)) return null;
    seen.add(t.page_id);
    choices.push({target:t,title:row.title,kind:row.kind,unit_minor:row.unit_minor});
  }
  return choices;
}

export function attachCommand(source, selection, revision, minute, nonce) {
  return {
    world_id:source.world_id, actor:source.owner_id, expected_revision:revision,
    expected_minute:minute, request_id:nonce,
    intent:{kind:'attach',target:selection.target,source},
  };
}
export function attachmentReceipt(reply, request) {
  if (reply?.accepted !== true || !['applied','replayed'].includes(reply.reason) ||
      !Array.isArray(reply.event_refs) || reply.event_refs.length !== 1 ||
      !positive(reply.revision) || !positive(reply.event_refs[0]) ||
      reply.event_refs[0] !== request.expected_revision + 1 || reply.revision < reply.event_refs[0] ||
      reply.cost_minutes !== 0 || reply.amount_minor !== 0) return null;
  return reply.event_refs[0];
}
