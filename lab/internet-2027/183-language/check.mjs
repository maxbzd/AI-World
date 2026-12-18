import fs from 'node:fs';
import path from 'node:path';
import { fileURLToPath } from 'node:url';
import { messages,nouns,ukCities,ukJobs,ukDistricts } from '../../../viewer/app/language/words.js';
import { CITIES,PROF,DISTRICTS } from '../../../viewer/app/core/dict.js';
const root=fileURLToPath(new URL('../../../',import.meta.url));
const params=s=>[...s.matchAll(/\{(\w+)\}/g)].map(m=>m[1]).sort().join(',');
export function audit(copy,source,keys=[]) {
  const errors=[];
  for(const [k,entry] of Object.entries(copy)) {
    if(!Array.isArray(entry)||entry.length!==2||entry.some(x=>typeof x!=='string'||!x.trim()))errors.push(k+': RU/UK');
    else if(params(entry[0])!==params(entry[1]))errors.push(k+': variables');
  }
  for(const k of keys)if(!Object.hasOwn(copy,k))errors.push('missing '+k);
  // Deliberately conservative rule: move full-line Cyrillic comments outside the executable line.
  // Includes Cyrillic in attr, template, string, regex and JSX; no parsing or executing input.
  for(const [i,line] of source.split('\n').entries()) if(!line.trimStart().startsWith('//') &&
    (/\p{Script=Cyrillic}/u.test(line)||/\\u(?:0[45][0-9a-f]{2}|\{[45][0-9a-f]{2}\})/i.test(line)))errors.push('inline copy L'+(i+1));
  return errors;
}
export function check() {
  const source=fs.readFileSync(path.join(root,'viewer/app/pages/people.js'),'utf8');
  const keys=[...source.matchAll(/\bt\('([\w]+)'/g)].map(x=>x[1]);
  const errs=audit(messages,source,keys);
  for(const [k,ls] of Object.entries(nouns))if(ls.length!==2||ls.some(xs=>xs.length!==3||xs.some(x=>!x)))errs.push(k);
  for(const [ids,table] of [[CITIES.map(x=>x[0]),ukCities],[Object.keys(PROF),ukJobs],[[...DISTRICTS.map(x=>x[0]),'center'],ukDistricts]])
    for(const id of ids)if(!Object.hasOwn(table,id)||!table[id]?.trim())errs.push('missing UK '+id);
  return errs;
}
if(process.argv[1]===fileURLToPath(import.meta.url)) {
  const errors=check();console.log(JSON.stringify({pairs:Object.keys(messages).length,errors}));process.exitCode=errors.length?1:0;
}
