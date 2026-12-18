import { messages,nouns,ukCities,ukJobs,ukDistricts } from './words.js';
import { CITIES,DISTRICTS,PROF } from '../core/dict.js';
import { fuzzyScore } from '../core/util.js';
const langs=['ru','uk'], currencies=new Map(), dates=new Map(), integers=new Map();
const cities=new Map(CITIES.map(([id,ru,,en])=>[id,{ru,en}]));
const districts=new Map([...DISTRICTS,['center',messages.center[0]]]);
const value=(o,k)=>Object.hasOwn(o,k)?o[k]:undefined;
const idx=l=>l==='uk'?1:0;
export const languageMode=s=>langs.includes(s)?s:'off';
export const hasMessage=key=>Object.hasOwn(messages,key);
export function message(l,k,vars={}) {
  const v=value(messages,k)?.[idx(l)];
  if(typeof v!=='string') throw Error('Missing message: '+k);
  return v.replace(/\{(\w+)\}/g,(_,id)=>{if(!Object.hasOwn(vars,id))throw Error('Missing variable: '+id);return String(vars[id]);});
}
export const integer=(l,n)=>{
  if(!Number.isSafeInteger(n))return '—';
  if(!integers.has(l))integers.set(l,new Intl.NumberFormat(l==='uk'?'uk-UA':'ru-RU'));
  return integers.get(l).format(n);
};
export function counted(l,key,n) {
  if(!Number.isSafeInteger(n)||n<0)return '—';
  const forms=value(nouns,key)?.[idx(l)];if(!forms)throw Error('Missing noun: '+key);
  const d=n%10,h=n%100, i=h>=11&&h<=14?2:d===1?0:d>=2&&d<=4?1:2;
  return integer(l,n)+' '+forms[i];
}
// Snapshot date is a civil date in the world. Never reinterpret it as the viewer's time zone.
export function worldDate(l,iso) {
  if(typeof iso!=='string'||!/^\d{4}-\d{2}-\d{2}$/.test(iso))return '—';
  const d=new Date(iso+'T00:00:00Z');
  if(!Number.isFinite(+d)||d.toISOString().slice(0,10)!==iso)return '—';
  if(!dates.has(l))dates.set(l,new Intl.DateTimeFormat(l==='uk'?'uk-UA':'ru-RU',{dateStyle:'long',timeZone:'UTC'}));
  return dates.get(l).format(d);
}
// One minor unit always means one hundredth UAH in this R6 contract. No rate conversion.
export function minorMoney(l,minor) {
  if(typeof minor!=='bigint'&&(!Number.isSafeInteger(minor)))return '—';
  let n=BigInt(minor),sign=n<0n?'−':'';if(n<0n)n=-n;
  if(!currencies.has(l))currencies.set(l,new Intl.NumberFormat(l==='uk'?'uk-UA':'ru-RU'));
  return sign+currencies.get(l).format(n/100n)+','+String(n%100n).padStart(2,'0')+'\u00a0₴';
}
// R6 supplies cash_uah as a JSON number, not an integer. Refuse values whose last cent is ambiguous.
export function cashDisplay(l,uah) {
  if(!Number.isFinite(uah)||Math.abs(uah)>=2**45)return '—';
  const s=String(uah),m=/^(-?)(\d+)(?:\.(\d{1,2}))?$/.exec(s);if(!m)return '—';
  return minorMoney(l,(m[1]?-1n:1n)*(BigInt(m[2])*100n+BigInt((m[3]||'').padEnd(2,'0'))));
}
export const city=(l,id)=>cities.has(id)?(l==='uk'?value(ukCities,id):cities.get(id).ru)??id:id??'—';
export const district=(l,id)=>districts.has(id)?(l==='uk'?value(ukDistricts,id):districts.get(id))??id:id??'—';
export const job=(l,id,age)=>!id?message(l,age!=null&&age<18?(age<7?'child':'pupil'):'noneJob'):value(l==='uk'?ukJobs:PROF,id)??id;
const norm=s=>String(s).normalize('NFC').toLowerCase().replace(/[’ʼ`]/g,"'");
export function searchFields(r) {
  return {rawName:r.name, tokens:[r.name,r.id,r.city,cities.get(r.city)?.en,city('ru',r.city),city('uk',r.city),r.profession,job('ru',r.profession,r.age),job('uk',r.profession,r.age)].filter(x=>x!=null).map(norm)};
}
const exactCities=new Set(CITIES.flatMap(([key,ru,,en])=>[key,ru,en,ukCities[key]].filter(Boolean).map(norm)));
export function score(q,{rawName,tokens:fields}) {
  if(q.trim().startsWith('@'))return q.trim()===rawName?1000:0;
  const s=norm(q).trim();if(!s)return 1;
  if(fields.some(x=>x===s))return 1000;
  // Handles are identifiers, never fuzzy/interchangeable; omit the ordinary name fallbacks for @.
  if(s.startsWith('@')||exactCities.has(s))return 0;
  return fuzzyScore(s,fields.join(' '));
}
const estimates=new Map();
export function worth(l,uah) {
  if(!Number.isFinite(uah))return '—';
  if(!estimates.has(l))estimates.set(l,new Intl.NumberFormat(l==='uk'?'uk-UA':'ru-RU',{maximumFractionDigits:2}));
  return '≈ '+estimates.get(l).format(uah)+'\u00a0₴';
}
// Dates, names and diary entries come from R6. Only synthetic interface labels are looked up.
export function watchChange(l,before,r) {
  if(!before||before.id!==r.id||before.name!==r.name)return '';
  const key=before.alive&&!r.alive?'death':before.city!==r.city?'moved':
    before.profession!==r.profession?'newJob':before.unread_messages<r.unread_messages?'inbox':null;
  const latest=r.diary?.at(-1);
  const description=key?message(l,key):typeof latest==='string'&&latest!==before.diary?.at(-1)?latest:'';
  return description?r.name+' · '+description:'';
}
