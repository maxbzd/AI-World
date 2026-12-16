// Only observer preferences are durable. No resident state, text, topics,
// wall clock, push subscription or globally shared last-seen cursor here.
export const defaults = () => ({enabled:false, start:1380, end:420, muted:[], later:{}});
export const storageKey = (world,seed) => 'aiw.inbox.1.observer.' + encodeURIComponent(world) + ':' + seed;
const natural = n => Number.isSafeInteger(n) && n > 0;

export function decode(raw) {
  if (raw === null) return defaults();
  const p = JSON.parse(raw);
  if (!p || typeof p.enabled !== 'boolean'
    || ![p.start,p.end].every(n=>Number.isInteger(n) && n>=0 && n<1440)
    || !Array.isArray(p.muted) || !p.muted.every(natural)
    || !p.later || typeof p.later !== 'object' || Array.isArray(p.later)
    || !Object.entries(p.later).every(([id,t])=>natural(+id) && id===String(+id) && natural(t)))
    throw Error('preferences');
  return {enabled:p.enabled, start:p.start, end:p.end, muted:p.muted, later:p.later};
}

export function sections(groups,p,now) {
  const lists = {now:[],later:[],muted:[]};
  for (const group of groups) {
    const split = {now:[],later:[],muted:[]};
    for (const ref of group.sources) {
      const tab = p.muted.includes(group.key.author) ? 'muted' :
        p.later[ref.ticket] > now ? 'later' : 'now';
      split[tab].push(ref);
    }
    for (const [tab,sources] of Object.entries(split)) {
      if (sources.length) lists[tab].push({key:group.key,sources});
    }
  }
  return lists;
}

// Display labels only. Never use a translation as a grouping or access key.
const labels = new Map([['daily life','Повседневность'],['fitness','Тренировки'],['food','Еда'],
  ['the city','Город'],['work','Работа'],['humor','Юмор']]);
export const topicLabel = id => labels.get(id) ?? (id || 'Без темы');
