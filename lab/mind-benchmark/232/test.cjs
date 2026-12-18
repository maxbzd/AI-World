'use strict';const fs=require('node:fs'),assert=require('node:assert/strict');const {test}=require('node:test');const {check,strictJSON}=require('./ledger.js');const sample=JSON.parse(fs.readFileSync(__dirname+'/sample.json')),schemas=Object.fromEntries(Object.keys(sample.tables).map(k=>[k,JSON.parse(fs.readFileSync(__dirname+'/inputs/211/schemas/'+k+'.json'))])),ids=new Set(Array.from({length:120},(_,i)=>String(1+(i>>2)).padStart(2,'0')+'.'+(1+i%4)));
const clone=()=>structuredClone(sample),run=r=>check(r,schemas,ids);
const mutations={
 duplicatePlan:r=>r.tables.plan.push(r.tables.plan[0]),duplicatePublic:r=>r.tables.public.push(r.tables.public[0]),
 badRev:r=>r.tables.attempts[0].model_revision='other',wrongSeed:r=>r.tables.attempts[0].seed++,
 notPlanned:r=>r.tables.plan.pop()&&r.tables.plan.pop(),wrongActor:r=>r.tables.attempts[0].actor='real_model',
 hidden:r=>r.tables.public[0].split='final',extra:r=>r.tables['dev-key']=[],
 badSchema:r=>r.format='v3',emptySuccess:r=>r.tables.attempts[0].output=null,
 reserved:r=>r.tables.attempts[0].fallback_for='unknown',wrongScore:r=>r.tables.scores[0].evidence_ref='other',
 rowMismatch:r=>r.tables.attempts[0].raw_output='{}',
 failedOutput:r=>r.tables.attempts[0].status='timeout',
 missingEvent:r=>r.tables.attempts[0].event_refs=['event-from-other-world'],
 missingCoverageEvidence:r=>r.tables.coverage[0].state='pass',
 cycle:r=>{const a=r.tables.worlds[0];r.tables.worlds.push({...a,world_id:'w2',parent_id:'w1'});a.parent_id='w2'},
 mixedRun:r=>r.tables.plan[1].run_id='x',badCurrency:r=>r.tables.attempts[0].cost.currency='?'
};for(const [name,mut] of Object.entries(mutations))test('refuses '+name,()=>{let r=clone();mut(r);assert.throws(()=>run(r))});
test('exact demo reconciles',()=>{const v=run(sample);assert.deepEqual([v.planned,v.originals,v.missing,v.passes,v.reserves,v.unscored],[2,1,1,1,0,1]);assert.equal(v.sums.get('USD'),0)});
test('empty table is no data',()=>{const r=clone();Object.keys(r.tables).forEach(k=>r.tables[k]=[]);assert.equal(run(r).planned,0)});
test('labelled fallback not promoted; currencies separate',()=>{const r=clone(),a=r.tables.attempts[0];r.tables.scores=[];r.tables.attempts.push({...a,attempt_id:'backup',fallback_for:'a1',cost:{minor:8,currency:'EUR'}});a.status='invalid';a.output=null;a.cost.minor=5;let v=run(r);assert.deepEqual([v.errors,v.missing,v.passes,v.reserves,v.sums.get('EUR'),v.sums.get('USD')],[1,1,0,1,8,5])});
for(const s of ['{"a":1,"\\u0061":2}','NaN','{"x":1e999}','9007199254740993','[] trailing', '[1,]','[1'])test('refuses corrupt text '+s,()=>assert.throws(()=>strictJSON(s)));
test('safe unicode and escaped punctuation',()=>assert.equal(strictJSON('{"x":"<demo>/«так»"}').x,'<demo>/«так»'));
