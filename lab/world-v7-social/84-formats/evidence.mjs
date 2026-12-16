import assert from 'node:assert/strict';
import { createHash } from 'node:crypto';
import { performance } from 'node:perf_hooks';
import { catalog, PRIMARY, DAY } from '../../../viewer/app/formats/catalog.js';
import { feed, chooseRead, material } from '../../../viewer/app/formats/feed.js';
import { fixture, harness, idea, seven } from './harness.mjs';

const digest = x => createHash('sha256').update(JSON.stringify(x)).digest('hex');

function sample(seed) {
  let n=seed;
  const random=()=>{n=(Math.imul(1664525,n)+1013904223)>>>0;return n/4294967296};
  const subject=['архитектура','книги','ремонт','керамика'][Math.floor(random()*4)];
  const offset=1000*(seed-84100);
  const a=i=>i+offset;
  const h=seven({offset,seed,topic:subject,text:'В субботу обсуждаем проект: '+subject,
    old:100+Math.floor(random()*400),author:'Данило '+seed});
  const t=h.s.now;
  const suppress=h.s.posts[a(114)];
  const followed=a(45), stranger=a(41), viewer=a(42);
  // Shuffle timestamps without changing exposure, text, access or attention budget between arms.
  const first=h.s.posts[a(104)];
  first.created_minute-=Math.floor(random()*30);
  suppress.created_minute-=Math.floor(random()*30);
  h.command(viewer,'follow','account',followed);
  h.advance(1);
  h.publish(followed,a(180),idea('short_video',{topic:'другая тема'}));
  const projection={};
  const state=digest(h.s);
  for(const strategy of ['A','B','C']) {
    const discover=feed(h.s,viewer,{app_id:4,tab:'discover',strategy});
    const found=feed(h.s,a(52),{app_id:5,tab:'search',query:'АКУСТИКА',strategy});
    const other=chooseRead(h.s,viewer,{app_id:4,strategy});
    const privateRows=feed(h.s,a(62),{app_id:6,strategy}).filter(x=>x.visibility!=='public');
    projection[strategy]=[discover[0].account_id===stranger,other===a(104),found.length>0,
      discover.some(x=>x.account_id===followed),privateRows.length>0].map(Number);
    assert.equal(digest(h.s),state);
  }
  assert.equal(h.read(a(32),a(113)).remaining,1439);
  h.s.rooms[702].roles[a(72)]='guest';
  h.s.rooms[601].members[a(62)]=false;
  h.reopen();
  assert.equal(h.read(a(72),a(117)),null);
  assert.equal(h.read(a(62),a(116)),null);
  h.advance(1438);
  assert.equal(h.read(a(32),a(113)).remaining,1);
  h.advance(1);
  assert.equal(h.s.now,t+1440);
  assert.equal(h.read(a(32),a(113)),null);
  assert.ok(h.read(a(32),a(103)));
  assert.deepEqual(projection.C,[1,1,1,0,0]);
  // Reverse the table, rename all seven services and keys, change version. No code by brand.
  const same=structuredClone(h.s);
  same.apps=catalog({definitions:PRIMARY.slice().reverse().map(d=>({...d,version:2,
    name:'Проект '+(seed+d.app_id),service_key:'case_'+seed+'_'+d.app_id}))});
  for(let i=1;i<=7;i++) for(const tab of ['discover','subscriptions','profile']) {
    const req={app_id:i,tab,author:a(i*10+1)};
    assert.deepEqual(feed(same,a(i*10+2),req),feed(h.s,a(i*10+2),req));
  }
  return {seed,projection,hash:digest(h.s)};
}

function timing() {
  // Synthetic costs for complete projections; population is NOT an engine benchmark.
  const out=[];
  for(const count of [150,1000,3000]) {
    const h=harness();
    h.publish(41,101,idea('short_video'));
    const s=h.s;
    for(let n=1;n<count;n++) {
      const account_id=9000+n, post_id=101+n;
      s.accounts[account_id]={...s.accounts[41],account_id,owner_id:9000+n};
      s.posts[post_id]={...s.posts[101],account_id,post_id,created_minute:s.now-n,
        topic:n%4?'парк':'репетиция'};
    }
    const timings={A:[],B:[],C:[]};
    for(let i=0;i<35;i++) for(let j=0;j<3;j++) {
      const strategy='ABC'[(i+j)%3];
      const start=performance.now();
      const rows=feed(s,42,{app_id:4,tab:'discover',limit:30,strategy});
      const spent=performance.now()-start;
      assert.equal(rows.length,30);
      if(i>=5) timings[strategy].push(spent);
    }
    for (const [strategy,values] of Object.entries(timings)) {
      values.sort((a,b)=>a-b);
      out.push({posts:count,strategy,n:values.length,p50ms:+values[14].toFixed(3),
                p95ms:+values[28].toFixed(3),rssMiB:+(process.memoryUsage().rss/1048576).toFixed(1)});
    }
  }
  return out;
}

function trace() {
  const h=seven();
  const rows=[101,102,103,104,105,106,107].map((n,i)=>{
    const p=h.read((i+1)*10+2,n);
    return {app:h.s.apps[i].name,post_id:n,format:p.format,price:p.prices,
      visible:p.visibility,ttl:p.expires_minute,search:p.searchable,repost:p.repost};
  });
  h.command(42,'finish','post',104);
  h.command(42,'video_reply','post',104,idea('short_video',{text:'Я сыграю на басу.'}),130);
  h.advance(DAY);
  h.publish(41,131,idea('short_video',{text:'Есть ещё одна репетиция.'}));
  h.reopen();
  assert.equal(chooseRead(h.s,42,{app_id:4}),131);
  return {rows,chain:h.log.map(({event,cost_minutes})=>[event.event_id,event.at_minute,
    event.actor_account_id,event.kind,event.target_id,event.post_id??null,cost_minutes]),
    next_video:131};
}

let results;
if(process.argv.includes('--time')) results=timing();
else if(process.argv.includes('--held')) {
  const rows=Array.from({length:16},(_,i)=>sample(84101+i));
  const sums=Object.fromEntries(['A','B','C'].map(arm=>[arm,Array.from({length:5},(_,k)=>
    rows.reduce((n,r)=>n+r.projection[arm][k],0))]));
  results={metrics:['relevant_first','next_read','old_search','followed_in_discovery','restricted_leak'],
    sums,hashes:rows.map(x=>[x.seed,x.hash]),per_seed:rows.map(x=>[x.seed,...Object.values(x.projection).map(a=>a.join(''))])};
} else results=trace();
console.log(JSON.stringify(results,null,2));
