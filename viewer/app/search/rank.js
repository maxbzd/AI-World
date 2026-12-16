// Fictional public records only. No network, persisted history or resident actions.
// These are AI World strategies, not algorithms of the similarly named companies.
import { cyrToLat } from '../core/translit.js';

export const strategies = Object.freeze({
  google: ['Google', 'Фраза и заголовок'],
  bing: ['Bing', 'Место и свежесть'],
  duck: ['DuckDuckGo', 'Разные источники'],
});
export const categories = Object.freeze({
  page:'Страницы', site:'Сайты', post:'Публикации', document:'Статьи',
  comment:'Обсуждения', app:'Приложения',
});
const id = n => Number.isSafeInteger(n) && n > 0;
const time = n => Number.isSafeInteger(n) && n >= 0;
const day = 1440;
const terms = s => s.normalize('NFC').toLowerCase().replace(/ё/g,'е')
  .replace(/['’ʼ`]/gu,'').match(/[\p{L}\p{N}]+/gu) || [];
const key = t => JSON.stringify([t.world_id, t.kind, t.app_id??null, t.id]);
const origin = d => JSON.stringify([d.target.app_id??null, d.author]);
const resolved = d => JSON.stringify([key(d.target), d.target.version, d.source_seq, d.author]);

// The host must first authorize Find + Open. Never use this check as an ACL.
// Reject mixed worlds, duplicate live keys and incomplete projections as a unit.
export function visible(snapshot, world) {
  const {world_id, now_minute, revision, documents} = snapshot;
  const seen = new Set();
  if (!world || typeof world !== 'string' || world !== world_id || !time(now_minute)
      || !id(revision) || !Array.isArray(documents) || documents.length>512) throw Error('snapshot');
  return documents.filter(d => {
    const t = d.target;
    if (t.world_id !== world || !Object.hasOwn(categories,t.kind) || !id(t.id) || !id(t.version)
        || (t.app_id!=null && !id(t.app_id)) || (['post','comment'].includes(t.kind) && !id(t.app_id))
        || !id(d.author) || seen.has(key(t))) throw Error('target');
    seen.add(key(t));
    return d.status === 'live' && d.visibility === 'public' && d.public_context === true
      && d.listed === true && id(d.source_seq) && d.source_seq<=revision
      && time(d.published_minute) && d.published_minute<=now_minute
      && (d.expires_minute===null || (time(d.expires_minute) && d.expires_minute>now_minute))
      && typeof d.name==='string' && d.name.length<=1024
      && typeof d.text==='string' && d.text.length<=65536
      && typeof d.title==='string' && d.title.length<=1024;
  });
}

export function pin(d) {
  return {target:{...d.target}, source_seq:d.source_seq, author:d.author};
}
export function resolve(snapshot, world, ref) {
  return visible(snapshot, world).find(d=>resolved(d)===resolved(ref)) ?? null;
}

function phraseIn(words, query) {
  return query.length>0 && words.some((w,i) =>
    w===query[0] && query.every((v,k)=>v===words[i+k]));
}

// One insertion, deletion, substitution or adjacent transposition.
// Only on an unknown long word; never numbers, names, short tokens or exact phrases.
function near(word, candidate) {
  if (word.length>candidate.length) return near(candidate,word);
  if (candidate.length-word.length>1 || word===candidate) return false;
  let i=0;
  while (i<word.length && word[i]===candidate[i]) i++;
  if (word.length!==candidate.length) return word.slice(i)===candidate.slice(i+1);
  return word.slice(i+1)===candidate.slice(i+1) ||
    (word[i]===candidate[i+1] && word[i+1]===candidate[i] &&
      word.slice(i+2)===candidate.slice(i+2));
}
const longWord = w => /^[а-яіїєґ]{5,32}$/u.test(w) || /^[a-z]{5,32}$/.test(w);
const alias = w => /[а-яіїєґ]/u.test(w) ? cyrToLat(w) : w;
function parsed(d) {
  const title=terms(d.title), body=terms(d.text), name=terms(d.name);
  return {d,title,body,name,aliases:name.map(alias), bag:new Set([...body,...title,...name])};
}
function correct(query, records) {
  const words = new Set(), names = new Set();
  for (const r of records) {
    for (const word of [...r.title,...r.body]) if (longWord(word)) words.add(word);
    for (const word of r.aliases) names.add(word);
  }
  const fixes = new Map();
  const tokens = query.map(q=>{
    if (!longWord(q) || words.has(q) || names.has(alias(q))) return q;
    let suggestion;
    for (const w of words) if (near(q,w)) {
      if (suggestion) return q;
      suggestion=w;
    }
    if (!suggestion) return q;
    fixes.set(q,suggestion);
    return suggestion;
  });
  return {tokens, fixes:[...fixes]};
}
function rank(r, query, local, strategy, now, phrase) {
  const full = phraseIn(r.title,query) || phraseIn(r.body,query) || phraseIn(r.name,query);
  if (phrase && !full) return;
  let direct=0;
  const tokens = [...new Set(query)];
  for (const w of tokens) {
    if (r.bag.has(w)) direct++;
    else if (!r.aliases.includes(alias(w))) return;
  }
  const heading=tokens.filter(w=>r.title.includes(w)).length;
  const age = Math.floor((now-r.d.published_minute)/day);
  const close = phraseIn(r.title,local) || phraseIn(r.body,local);
  const fresh = Math.max(0, 30-age);
  const exact = 20*direct/tokens.length;
  const inTitle = 30*heading/tokens.length;
  const score = strategy==='bing'
    ? exact + 60*Number(close) + 2*fresh + inTitle/3 + 8*Number(full)
    : exact + 10*Number(close) + fresh/3 + inTitle + 32*Number(full);
  const reasons = [full && tokens.length>1 ? 'Фраза целиком' : 'Все слова',
    heading ? 'В заголовке: '+heading : '',
    direct<tokens.length ? 'Транслитерация имени' : '',
    close ? 'Упоминается место' : '',
    age===0 ? 'За последние сутки' : 'Дней назад: '+age];
  return {doc:r.d, score, reasons:reasons.filter(Boolean)};
}
function compare(a,b) {
  const x=a.doc, y=b.doc;
  return b.score-a.score || y.published_minute-x.published_minute ||
    x.target.id-y.target.id || (x.target.app_id??0)-(y.target.app_id??0) ||
    (x.target.kind===y.target.kind ? 0 : x.target.kind<y.target.kind ? -1 : 1);
}

export function search(snapshot, world, q, filters={}, strategy='google') {
  const {kind, author, days, local='', phrase=false, topic} = filters;
  if (!Object.hasOwn(strategies,strategy) || typeof q!=='string' || q.length>180
    || typeof local!=='string' || local.length>60 || (days!=null && !time(days))
    || (author!=null && !id(author)) || (kind && !Object.hasOwn(categories,kind))) throw Error('query');
  const query=terms(q);
  if (query.length>16) throw Error('length');
  const docs=visible(snapshot,world);
  if (!query.length) return {hits:[], fixes:[]};
  const records = docs.filter(d=>(!kind || d.target.kind===kind) &&
    (!author || d.author===author) && (!topic || d.title===topic) &&
    (days==null || snapshot.now_minute-d.published_minute<=days*day)).map(parsed);
  const {tokens,fixes}=phrase ? {tokens:query,fixes:[]} : correct(query,records);
  const place=terms(local);
  const hits=records.map(r=>rank(r,tokens,place,strategy,snapshot.now_minute,phrase))
    .filter(Boolean).sort(compare);
  if (strategy==='duck') {
    const seen=new Set(), rest=[], distinct=[];
    for (const hit of hits) {
      const source=origin(hit.doc);
      if (seen.has(source)) rest.push(hit);
      else {
        seen.add(source);
        hit.reasons.push('Отдельный источник');
        distinct.push(hit);
      }
    }
    hits.splice(0,hits.length,...distinct,...rest);
  }
  return {hits:hits.slice(0,5), fixes:hits.length ? fixes : []};
}
