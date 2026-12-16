// Static controls; documents here are NOT copied to the game.
import { textMatch } from '../../../viewer/app/core/translit.js';
import { readFileSync } from 'node:fs';
import { pathToFileURL } from 'node:url';
import assert from 'node:assert/strict';
const load = file => JSON.parse(readFileSync(new URL(file, import.meta.url)));
export const cases = load('gold.json');
export const rows = load('corpus.json');
export const now = 180000;
const DAY = 1440;
export function fixture(data = rows) {
  const world_id = 'test-109';
  const documents = data.map(([id, kind, author, name, title, text, days]) => ({
    target: { world_id, kind, id, version: 1, app_id: 8 },
    author, name, title, text, published_minute: now - DAY*days,
    public_context: true, visibility: 'public', listed: true, status: 'live',
    source_seq: id, expires_minute: null
  }));
  return {world_id, now_minute: now, revision:1000, documents};
}
export function benchmark(top5, sets = cases) {
  const groups = {}, all = [];
  for (const [label, query, gold, filters = {}] of sets) {
    const ids = top5(query, filters);
    assert.ok(ids.length <= 5 && ids.length === new Set(ids).size);
    const found = ids.filter(id => gold.includes(id)).length;
    all.push(ids);
    for (const key of [label,'all']) {
      const g = groups[key] ??= {n:0, hit:0, recall:0, precision:0, empty:0, falseAnswers:0};
      if (!gold.length) { g.empty++; g.falseAnswers += Number(ids.length>0); continue; }
      g.n++; g.hit += Number(found>0); g.recall += found/gold.length; g.precision += found/5;
    }
  }
  for (const g of Object.values(groups)) {
    g.recall = g.n ? +(g.recall/g.n).toFixed(5) : null;
    g.precision = g.n ? +(g.precision/g.n).toFixed(5) : null;
  }
  return {groups, top5:all};
}
export function control(method, data=rows) {
  return (q, f) => data.filter(([id,kind,author,name,title,text,days]) => {
    if ((f.kind && kind!==f.kind) || (f.author && author!==f.author) ||
        (f.days!=null && days>f.days)) return false;
    const line = [name,text,title].join(' ');
    if (method==='feed') return textMatch(q,line);
    const words = s=>s.toLowerCase().match(/[\p{L}\p{N}]+/gu) || [];
    const bag = new Set(words(line));
    return words(q).every(w => bag.has(w));
  }).sort((a,b)=> (method==='feed'? 0 : a[6]-b[6]) || b[0]-a[0]).slice(0,5).map(r=>r[0]);
}
if (pathToFileURL(process.argv[1]).href === import.meta.url) {
  assert.equal(cases.length,50);
  assert.equal(new Set(cases.map(([,q,,f])=>JSON.stringify([q,f]))).size,50);
  assert.ok(cases.every(([,,gold])=>gold.every(id=>rows.some(r=>r[0]===id))));
  console.log(JSON.stringify({feed:benchmark(control('feed')), words:benchmark(control('words'))}));
}
