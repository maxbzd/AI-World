// Recalculate archived evidence; no Desktop rerun is implied. The only live
// module here is #109, invoked on public projections from the #111 fixtures.
import {readFileSync} from 'node:fs';
import {execFileSync} from 'node:child_process';
import {resolve, join} from 'node:path';
import {pathToFileURL} from 'node:url';
import assert from 'node:assert/strict';
const pins=JSON.parse(readFileSync(new URL('manifest.json',import.meta.url)));
const rank=await import(pathToFileURL(join(resolve(process.argv[2]),'viewer/app/search/rank.js')));
const get=(n,path)=>execFileSync('git',['show',pins[n].sha+':lab/internet-2027/'+n+'-'+path],
  {encoding:'utf-8',maxBuffer:8*1024*1024}).trim();
const lines=(n,p)=>get(n,p).split('\n').map(s=>JSON.parse(s));
const report={};
const jan=lines(99,'baseline/evidence/clean.jsonl').slice(1);
assert.equal(jan.length,4);
for(const run of jan){
  const cases=Object.fromEntries(run.cases.map(x=>[x.case,x]));
  for(const key of ['repeat','upgrade']) assert.deepEqual(cases[key].final,cases.off.final);
}
report.january={archived:jan.length,gate:'blocked'};
const feb=lines(107,'webcheck/browser-native-evidence/live.jsonl');
assert.deepEqual(feb.map(x=>x.width).sort(),[1440,390]);
for(const x of feb){
  assert(x.browser_client==='pinned-native' && x.receipts.length===2
    && x.replayed_attach && x.reused_application_denied && x.preserved_original_receipt);
  assert(x.receipts[0]<x.pub2 && x.receipts[1]>x.pub2 && x.receipts[1]<x.withdrawn);
}
report.february={archived:feb.length,gate:'blocked'};
const wiki=lines(110,'wiki/fresh.jsonl');
assert.equal(wiki.length,3);
for(const x of wiki){
  const e=new Map(x.events.map(([n,a,k])=>[n,[a,k]]));
  const a=x.before, b=x.after;
  assert(a.target.id===b.target.id && a.target.version===1 && b.target.version===2);
  assert(a.disputed && !b.disputed && a.seq < b.seq && a.at===b.at);
  assert.deepEqual(e.get(a.seq),e.get(b.seq));
  assert.equal(e.get(a.seq)[1],'read');
  const writes=x.events.filter(row=>row[2]==='write').map(row=>row[0]);
  assert(writes[0]<a.seq && writes[1]>a.seq && writes[1]<b.seq);
  assert.equal(x.off.event_sha256,x.base.event_sha256);
}
report.wiki={archived:wiki.length,sameMinuteDifferentEdition:wiki.length};
const variants=lines(113,'discovery/evidence/holdout.jsonl');
assert.equal(variants.length,12);
report.discovery={archived:variants.length};
for(const key of ['authors','read_new','later']){
  report.discovery[key]=['d','e'].map(k=>variants.reduce((acc,x)=>acc+x[k][key],0));
}
const local=lines(114,'localization/evidence/clean.jsonl').filter(x=>x.next_day);
assert.equal(local.length,6);
for(const x of local) assert.deepEqual(x.next_day.off.journal,x.next_day.local.journal);
report.localization={archived:local.length};
for(const key of ['B','C','posts']) report.localization[key]=local.reduce((acc,x)=>acc+x[key],0);

function snapshot(x,phase){
  const p=x[phase], rows=new Map(x.records.map(r=>[r[0],r]));
  const documents=[];
  for(const group of p.groups) for(const article of group.articles){
    const c=article.current, event=rows.get(c.published_seq), r=event[4].record.request;
    const e=rows.get(r.action.draft_seq)[4].record.request;
    assert(c.published_seq<=p.revision && c.at_minute===event[1] && event[1]<=p.now_minutes);
    assert(r.world_id===p.world_id && e.world_id===p.world_id && r.action.kind==='publish'
      && r.action.article===article.article && e.action.kind==='edit'
      && e.action.article===article.article && e.action.title===c.title && e.action.copy===c.editorial_copy);
    assert.deepEqual(rows.get(article.article)[4].record.request.action.source,group.source);
    documents.push({target:{world_id:p.world_id,kind:'page',id:article.article,version:c.version},
      source_seq:c.published_seq,author:r.actor,name:article.name,title:c.title,text:c.editorial_copy,
      published_minute:c.at_minute,status:'live',visibility:'public',public_context:true,listed:true,
      expires_minute:null});
  }
  const result={world_id:p.world_id,revision:p.revision,now_minute:p.now_minutes,documents};
  assert(!JSON.stringify(result).includes('private_'));
  return result;
}
const press=[];
for(let seed=111011;seed<=111016;seed++){
  const x=JSON.parse(get(111,'press/samples/'+seed+'.json'));
  const [a,b,c]=['front','corrected','removed'].map(stage=>snapshot(x,stage));
  const w=a.world_id;
  const lookup=(s,q)=>rank.search(s,w,q,{},'duck').hits.map(h=>h.doc);
  const old=a.documents.find(d=>d.source_seq===x.story[0][2]);
  const revised=b.documents.find(d=>d.source_seq===x.correction);
  const sameTitle=lookup(a,old.title);
  assert.equal(sameTitle.length,2);
  const other=sameTitle.find(d=>d.target.id!==old.target.id);
  assert(other && old.target.id===revised.target.id && revised.target.version===old.target.version+1);
  const current=rank.pin(old);
  const exact=(s,ref)=>rank.resolve(s,w,ref)===old;
  assert(exact(a,current));
  // Three genuinely available references. The material expected by
  // this reading comes from the independent, earlier receipt.
  const removed={...a,documents:a.documents.filter(d=>d!==old)};
  const attempts=[[removed,current],[a,rank.pin(other)],[a,rank.pin(revised)]];
  const idOnly=attempts.map(([s,r])=>s.documents.some(d=>d.target.id===r.target.id));
  const full=attempts.map(([s,r])=>exact(s,r));
  assert.deepEqual(idOnly,[false,true,true]);
  assert.deepEqual(full,[false,false,false]);
  assert.equal(rank.resolve(b,w,current),null);
  assert.equal(lookup(b,revised.title)[0],revised);
  const closed=b.documents.filter(d=>!c.documents.some(k=>k.target.id===d.target.id));
  assert.equal(closed.length,2);
  for(const d of closed){
    assert.equal(rank.resolve(c,w,rank.pin(d)),null);
    assert(!lookup(c,d.title).some(hit=>hit.target.id===d.target.id));
  }
  press.push({seed,world:w,first:current,other:rank.pin(other),future:rank.pin(revised),
    idOnly,full,closed:closed.map(d=>d.target.id)});
}
report.press=press;
console.log(JSON.stringify(report,null,2));
