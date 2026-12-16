import test from 'node:test';
import assert from 'node:assert/strict';
import { archiveSource, historicalId, visiblePost } from '../../../viewer/app/profile/source.js';

const id = historicalId(1);
const world = {now_minutes:1500,date:'2019-01-02',residents:[
  {id:1,name:'Ли',followers:6,diary:'secret',following:[2]},
  {id:2,name:'Ли',followers:0,following:[1,1,99,2]},
  {id:3,name:'Житель без аккаунта',followers:4000},
]};
const post = {id:101,author:1,text:'Запись',t:18,likes:0,comments:2};
const source = archiveSource(world,[post,{...post,t:1800,id:102},{...post,publicSource:false,id:103}]);
const profile = (account_id,tab) => source.profile({account_id,tab,limit:40,cursor:null});

test('R6: ID, not a homonym or an aggregate, determines edges and discoverability', () => {
  assert.equal(id,4503599627370497);
  assert.equal(source.catalog({query:'ЛИ',limit:40}).accounts.length,2);
  assert.equal(source.catalog({query:'',owner_id:3,limit:40}).accounts.length,0);
  assert.equal(profile(1,'posts'),null);
  assert.equal(profile(id,'requests'),null);
  const a = profile(id,'followers');
  assert.equal(a.counters.followers_known,1);
  assert.equal(a.counters.followers_external_estimate,5);
  assert.equal(a.accounts[0].account_id,id+1);
  assert.equal(profile(id,'following').accounts.length,1);
  assert.equal(profile(id+1,'posts').counters.followers_external_estimate,null);
  assert(!JSON.stringify(a).includes('secret'));
});

test('R6: no inferred discussions, no foreign posts, no future records', () => {
  const page = profile(id,'posts');
  assert.deepEqual(page.posts.map(p=>p.post_id),[101]);
  assert.equal(page.posts[0].estimated_comments,2);
  assert.equal(source.thread({account_id:id+1,post_id:101}),null);
  assert.equal(source.thread({account_id:id,post_id:101}).comments,undefined);
});

test('Public at time of reading: expiry, visibility, authorship, format', () => {
  const page = profile(id,'posts');
  const p = {...page.posts[0],format:'story',expires_minute:1458};
  assert(visiblePost(p,page.account,1457));
  assert(!visiblePost(p,page.account,1458));
  assert(!visiblePost(p,{...page.account,visibility:'followers'},1457));
  for (const change of [{account_id:id+1},{app_id:3},{post_id:'101'},{expires_minute:null},
    {created_minute:1458},{visibility:'group'},{visibility:'private'}]) {
    assert(!visiblePost({...p,...change},page.account,1457));
  }
});

test('Defence in depth: no late revisions, wrong save, or oversized pages',async()=>{
  const {acceptPage} = await import('../../../viewer/app/profile/source.js');
  const good={world_id:'blue',revision:33,accounts:[{account_id:1}],next_cursor:null};
  assert.equal(acceptPage(good,'blue',32),33);
  for(const change of [{world_id:'red'},{revision:31},{revision:'33'},
    {accounts:Array.from({length:41},(_,i)=>({account_id:1+i}))},
    {posts:'invalid'},{events:[...Array(42)]}]) {
    assert.throws(()=>acceptPage({...good,...change},'blue',32));
  }
});

test('A denied R6 record and an owner-only field are not an archive entry',()=>{
  for(const visibility of ['private','group','followers']){
    const unsafe=archiveSource(world,[{...post,visibility}]);
    assert.equal(unsafe.thread({account_id:id,post_id:101}),null);
  }
});
