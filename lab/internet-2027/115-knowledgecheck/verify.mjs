import {readFileSync} from 'node:fs';
import {join} from 'node:path';
import assert from 'node:assert/strict';
import '../../../viewer/app/knowledgecheck/evidence.js';
const {verify}=globalThis.Knowledge115;
const object=name=>JSON.parse(readFileSync(join(process.argv[2],name+'.json'),'utf8'));
const original=object('owner'), owner=verify(original);
for(const name of ['base','empty','public','none','unread']) verify(object(name));
assert.equal(owner.actions.length,5);
assert.equal(owner.posts.size,3);
const primary=original.posts.find(p=>p.link.origin.relation==='primary').target;
const revised=original.posts.find(p=>p.link.origin.relation==='correction').target;
const witness=original.posts.find(p=>p.link.origin.relation==='witness').target;
assert.equal(owner.stance(primary.id).index,75);
const unread=verify(object('unread'));
assert.equal(unread.stance(primary.id).index,50);
assert.equal(unread.resolve(revised).target.id,revised.id);
assert.equal(verify(object('none')).stance(primary.id).index,null);
assert.equal(verify(object('public')).actor,null);
assert.equal(verify(object('empty')).posts.size,0);
const changes={
  missing:d=>{d.posts=d.posts.filter(p=>p.target.id!==primary.id);},
  other:d=>{d.personal.actions[0].target=d.personal.actions[1].target;},
  otherSeq:d=>{d.personal.actions[0].target.source_seq=witness.source_seq===d.personal.actions[0].target.source_seq
    ? primary.source_seq : witness.source_seq;},
  futureVersion:d=>{d.personal.actions[0].target.version++;},
  futureTime:d=>{d.posts[1].target.at_minute=d.now+1;},
  futureSeq:d=>{d.revision=d.personal.actions.at(-1).seq-1;},
  duplicate:d=>{d.posts.push(d.posts[0]);},
  conflictingAuthor:d=>{d.posts[0].target.author++;},
  mixed:d=>{d.posts[0].target.world_id+='x';},
  kind:d=>{d.posts[0].target.kind='page';},
  otherReader:d=>{d.personal.actions.at(-1).actor++;},
  openAsRead:d=>{d.personal.actions.splice(3,1);},
  incompleteRead:d=>{d.personal.actions[3].at=d.now-1;},
  clock:d=>{d.personal.actions[2].at=d.personal.actions[1].at;},
  unlinked:d=>{d.posts[1].link=null;},
  swappedParent:d=>{d.posts.find(p=>p.target.id===revised.id).link.origin.parent=primary;},
  score:d=>{d.personal.actions.at(-1).opinion.index=99;},
  fakeEffect:d=>{d.personal.actions.at(-1).followed=null;},
  count:d=>{d.personal.actions.at(-1).opinion.for_count++;},
  extra:d=>{d.posts[0].readers=[1,2,3];},
  malformed:d=>{d.personal.actions[0].actor=String(d.personal.actor);},
  sequence:d=>{d.personal.actions[0].seq=d.personal.actions.at(-1).seq;},
};
for(const [label,change] of Object.entries(changes)){
  const copy=structuredClone(original);
  change(copy);
  assert.throws(()=>verify(copy),Error,label);
}
console.log(JSON.stringify({accepted:6,rejected:Object.keys(changes).length}));
