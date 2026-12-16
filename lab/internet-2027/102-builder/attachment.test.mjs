import test from 'node:test';
import assert from 'node:assert/strict';
import {
  editionSource, formChoices, attachCommand, attachmentReceipt,
} from '../../../viewer/app/builder/form-attach.mjs';

const source = {world_id:'studio',site_id:18,page_id:22,owner_id:1,version:2,published_seq:30};
const selected = {world_id:'studio',site_id:19,page_id:19,owner_id:1,version:2,published_seq:25};
const edition = {...source,state:'published',visibility:'public',title:'Клуб',
  content:{title:'Клуб',blocks:[{kind:'text',text:'Студия'}]}};
const scope = {world_id:'studio',site_id:18,page_id:22,version:2};
const option = {target:selected,title:'Клуб',kind:'application',unit_minor:0};
const reply = {world_id:'studio',revision:38,minute:0,source,options:[option]};

test('the source must be exact and disclose the current owner', () => {
  assert.deepEqual(editionSource(edition,scope,1),source);
  assert.equal(editionSource({...edition,owner_id:undefined},scope,1),null);
  assert.equal(editionSource(edition,scope,2),null);
  assert.equal(editionSource({...edition,version:1},scope,1),null);
  assert.equal(editionSource({...edition,world_id:'elsewhere'},scope,1),null);
  assert.equal(editionSource({...edition,state:'draft'},scope,1),null);
});
test('choices agree with the same confirmed source, revision and time', () => {
  assert.deepEqual(formChoices(reply,source,38,0),[option]);
  assert.deepEqual(formChoices({...reply,options:[]},source,38,0),[]);
  assert.equal(formChoices(reply,source,39,0),null);
  assert.equal(formChoices(reply,source,38,1),null);
  assert.equal(formChoices({...reply,source:{...source,published_seq:31}},source,38,0),null);
  assert.equal(formChoices({...reply,world_id:'elsewhere'},source,38,0),null);
});
test('only bounded, distinct typed options from the same owner are shown', () => {
  assert.equal(formChoices({...reply,options:[option,option]},source,38,0),null);
  for (const row of [
    {...option, target:{...selected,owner_id:2}},
    {...option, target:{...selected,world_id:'elsewhere'}},
    {...option, target:{...selected,version:0}},
    {...option, unit_minor:-1},
    {...option, kind:'external'}, {...option, kind:['application']}, {...option,title:''},
  ]) assert.equal(formChoices({...reply,options:[row]},source,38,0),null);
});
test('an explicit selection sends only exact IDs, not terms', () => {
  const command = attachCommand(source,option,38,0,'known-id');
  assert.deepEqual(command,{
    world_id:'studio', actor:1, expected_revision:38, expected_minute:0, request_id:'known-id',
    intent:{kind:'attach',target:selected,source},
  });
});
test('a recorded operation and exact retry acknowledge the same single event', () => {
  const r = {accepted:true,reason:'applied',event_refs:[39],revision:39,cost_minutes:0,amount_minor:0};
  const req = attachCommand(source,option,38,0,'known-id');
  assert.equal(attachmentReceipt(r,req),39);
  assert.equal(attachmentReceipt({...r,reason:'replayed',revision:50},req),39);
  for (const changed of [{accepted:false},{reason:'stale'},{event_refs:[39,40]},
    {event_refs:[40]},{revision:38},{amount_minor:1},{cost_minutes:1}]) {
    assert.equal(attachmentReceipt({...r,...changed},req),null);
  }
});
