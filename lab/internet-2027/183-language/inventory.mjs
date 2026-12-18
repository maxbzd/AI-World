import fs from 'node:fs';
import path from 'node:path';
import {execFileSync} from 'node:child_process';
import {fileURLToPath} from 'node:url';
import {check} from './check.mjs';
const root=fileURLToPath(new URL('../../../',import.meta.url));
const base='5f3e190d7498f94ad6a0635a7e2181822f46b224';
const git=(...args)=>execFileSync('git',args,{encoding:'utf8',cwd:root,maxBuffer:16*1024*1024});
const included=p=>(p==='viewer/index.html'||p.startsWith('viewer/app/')||p.startsWith('app/ui/'))&&/\.(?:js|html|css)$/.test(p);
export function staticStrings(text) {
 const found=new Set();
 for(const raw of text.split('\n')){
  const line=raw.trim();if(!line||/^(?:\/\/|\/\*|\*|<!--)/.test(line))continue;
  // Languages using Cyrillic: literal segments also inside templates/attributes, including one word.
  for(const x of line.matchAll(/[\p{Script=Cyrillic}]+(?:[\s’'-]+[\p{Script=Cyrillic}]+)*/gu))found.add(x[0].trim());
  // Also check Latin script in visible HTML and ordinary DOM label assignments.
  for(const x of line.matchAll(/(?:>\s*|(?:aria-label|placeholder|title)=["']|(?:textContent|innerText)\s*=\s*['"])([A-Z][A-Za-z0-9]+(?:[ -]+[A-Za-z]+)*)(?=\s*<|["'])/g))found.add(x[1]);
 }
 return found;
}
const paths=['viewer/app','viewer/index.html','app/ui'];
export function compare() {
 if(git('cat-file','-t',base).trim()!=='commit')throw Error('Missing pinned base commit '+base);
 const changed=new Set((git('diff','--name-only',base,'--',...paths)+'\n'+git('ls-files','--others','--exclude-standard','--',...paths)).split('\n').filter(included));
 const baseline=new Set(git('ls-tree','-r','--name-only',base,'--',...paths).split('\n').filter(included));
 const findings=[];
 for(const p of changed){
   if(p==='viewer/app/language/words.js'||!fs.existsSync(path.join(root,p)))continue;
   const seen=baseline.has(p)?staticStrings(git('show',base+':'+p)):new Set();
   for(const s of staticStrings(fs.readFileSync(path.join(root,p),'utf8')))if(!seen.has(s))findings.push({file:p,string:s});
 }
 return {base,changed:changed.size,findings,missing:check()};
}
if(process.argv[1]===fileURLToPath(import.meta.url)){
 const result=compare();console.log(JSON.stringify(result));if(result.findings.length||result.missing.length)process.exitCode=1;
}
