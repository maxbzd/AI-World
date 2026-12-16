import test from 'node:test';
import assert from 'node:assert/strict';
import {catalog, EXPANSIONS} from '../../../viewer/app/formats/catalog.js';
import {extension, collection} from '../../../viewer/app/formats/extensions.js';
import {harness, reaction, fixture, idea} from './harness.mjs';

function experiment(key) {
  const d=EXPANSIONS.find(x=>x.service_key===key);
  const apps=catalog({definitions:[{...d,status:'live'}]});
  const auth={};
  const h=harness(fixture({apps}),(...args)=>['follow','reply','comment'].includes(args[2].kind)
    ? reaction(...args) : extension(...args), auth);
  const a=d.app_id*10+1, b=a+1, c=a+2, room=d.app_id*100+1;
  const act=(x,k,n,data={},reason=null)=>h.command(x,k,'account',n,data,null,reason);
  const home=(x,k,data={})=>h.command(x,k,'account_home',x,data);
  const post=(x,k,n,data={},reason=null)=>h.command(x,k,'post',n,data,null,reason);
  const group=(format='short_text')=>idea(format,{visibility:'group',room_id:room});
  const get=(x,k,n)=>collection(h.s,x,k,n);
  return {h,auth,a,b,c,room,act,post,home,get,group};
}

test('Facebook: mutual assent, local event, RSVP is not attendance',()=>{
  const {h,auth,a,b,act,post,group}=experiment('facebook');
  act(a,'befriend',b);
  assert.equal(h.s.friendships,undefined);
  act(b,'confirm_contact',a);
  h.publish(a,1,group());
  post(a,'city_event',1,{start:h.s.now+20,city:'Київ'});
  post(b,'rsvp',1);
  h.advance(20);
  post(b,'arrive',1,{},'absent');
  assert.ok(Object.values(h.s.attending).includes('planned'));
  auth.presentCity='Київ';
  post(b,'arrive',1);
  assert.ok(Object.values(h.s.attending).includes('present'));
});

test('Reddit: membership, votes, nested replies, moderation',()=>{
  const {h,a,b,c,room,post,get,group}=experiment('reddit');
  h.publish(a,1,group());
  h.publish(b,2,group());
  post(b,'comment',1,{text:'Когда?'});
  post(c,'reply',1,{text:'Завтра',parent_id:h.s.lastEvent});
  assert.equal(get(c,'forum',room)[0].post_id,2);
  post(b,'vote',1,{direction:1});
  assert.equal(get(c,'forum',room)[0].comments.length,2);
  post(b,'moderate',1,{},'admin');
  post(a,'moderate',1);
  assert.deepEqual(get(c,'forum',room).map(p=>p.post_id),[2]);
});

test('Snapchat: explicit retention, not a permanent story',()=>{
  const {h,a,b,c,post,get}=experiment('snapchat');
  h.publish(a,1,idea('story'));
  h.publish(a,2,idea('short_text',{visibility:'private',recipient_id:b,allow_keep:true}));
  post(b,'keep',1,{},'no-consent');
  post(b,'keep',2);
  h.advance(1440);
  assert.equal(h.read(b,1),null);
  assert.equal(h.read(b,2),null);
  assert.equal(get(b,'kept',2).length,1);
  assert.equal(get(c,'kept',2).length,0);
});

test('Pinterest: collaborators, private board and current origin',()=>{
  const {h,a,b,c,post,home,get}=experiment('pinterest');
  h.publish(a,1,idea('photo'));
  const board=home(b,'board',{name:'Эскизы',editors:[c],private:false}).event.event_id;
  post(c,'add_pin',1,{board});
  const own=home(b,'board',{name:'К себе',editors:[],private:true}).event.event_id;
  post(b,'add_pin',1,{board:own});
  assert.equal(get(c,'board',board)[0].post_id,1);
  assert.equal(get(c,'board',own).length,0);
  h.s.blocks[a+':'+b]=true;
  assert.equal(get(b,'board',own).length,0);
});

test('LinkedIn: a resume and a reference are not an automatic interview',()=>{
  const {h,a,b,c,home,act}=experiment('linkedin');
  home(a,'experience',{experience:'Работа в мастерской'});
  act(b,'endorse',a,{},'contact');
  act(b,'befriend',a);
  act(a,'confirm_contact',b);
  act(b,'endorse',a);
  act(a,'apply',c);
  assert.equal(Object.values(h.s.jobs)[0],'submitted');
  act(c,'interview',a,{at:h.s.now+120});
  assert.equal(Object.values(h.s.jobs)[0].interview,h.s.now+120);
});

test('Twitch: schedule, live chat, referenced clip and redirect',()=>{
  const {h,a,b,c,post,get}=experiment('twitch');
  const stream=idea('long_video',{live_at:h.s.now+10});
  h.publish(a,1,stream); h.publish(b,2,stream);
  post(c,'chat_live',1,{text:'Уже?'},'offline');
  h.advance(10);
  post(c,'chat_live',1,{text:'Привет!'});
  const clip=post(c,'clip',1,{scene:2}).event.event_id;
  post(c,'transfer',1,{to:2});
  assert.equal(h.s.watching[c],2);
  assert.equal(get(a,'chat',1).length,1);
  h.advance(23);
  assert.equal(get(c,'clip',clip)[0].scene,stream.scenes[1]);
  post(c,'transfer',1,{to:2},'offline');
});

test('WhatsApp: personal and group messages, status and two-sided call',()=>{
  const {h,a,b,act,group}=experiment('whatsapp');
  h.publish(a,1,group());
  h.publish(b,2,idea('story'));
  h.publish(a,3,idea('short_text',{visibility:'private',recipient_id:b}));
  act(b,'accept_call',a,{},'call');
  act(a,'offer_call',b,{duration:10});
  act(b,'accept_call',a);
  assert.ok(h.read(b,1) && h.read(a,2) && h.read(b,3));
  assert.equal(h.s.busy[2],h.s.now+10);
  assert.equal(h.s.busy[1],h.s.now+10);
});

test('Signal: recipient controls contact, retention and notification',()=>{
  const {h,a,b,act}=experiment('signal');
  const text=idea('short_text',{visibility:'private',recipient_id:b});
  h.publish(a,1,text,'consent');
  act(b,'permission',a,{ttl:15,approved:true,notify:false});
  h.publish(a,1,text);
  assert.equal(Object.values(h.s.consent)[0].notify,false);
  h.advance(15);
  assert.equal(h.read(b,1),null);
});

test('Viber: only local admin can issue an announcement',()=>{
  const {h,a,b,post,get,group,room}=experiment('viber');
  h.publish(a,1,group());
  post(b,'announce',1,{},'admin');
  post(a,'announce',1);
  assert.equal(get(b,'notice',room)[0].post_id,1);
});

test('VK: track description and community event',()=>{
  const {h,a,b,post,group}=experiment('vk');
  h.publish(a,1,{...group(), song:'Песня из окна'});
  post(a,'city_event',1,{city:'Тбилиси',start:h.s.now+1440});
  post(b,'rsvp',1);
  assert.equal(h.read(b,1).song,'Песня из окна');
});

test('Bluesky: selected public feed, no copied follows',()=>{
  const {h,a,b,c,act,home,get}=experiment('bluesky');
  h.publish(a,1,idea('short_text'));
  act(b,'follow',a);
  home(b,'curate',{posts:[1]});
  act(c,'import_selection',b);
  assert.equal(get(c,'selection',c).length,1);
  assert.equal(Object.keys(h.s.links).length,1);
});

test('Mastodon: both servers must allow the link',()=>{
  const {h,a,b,room,act}=experiment('mastodon');
  h.s.accounts[a].server=room;
  h.s.accounts[b].server=room+1;
  h.s.rooms[room].outgoing=[room+1];
  act(a,'federate',b,{},'server');
  h.s.rooms[room+1].incoming=[room];
  act(a,'federate',b);
  h.publish(b,1,idea('short_text'));
  assert.equal(h.list(a,'subscriptions').length,1);
});

for(const key of ['patreon','substack']) test(key+': tiers, free issue, authorized reading and next renewal',()=>{
  const {h,auth,a,b,act,get}=experiment(key);
  act(b,'follow',a);
  h.publish(a,1,idea('channel'));
  h.publish(a,2,idea('channel',{tier:2}));
  assert.ok(h.read(b,1));
  assert.equal(h.read(b,2),null);
  act(b,'subscribe_tier',a,{tier:2},'authorization');
  auth.entitlement={creator:a,account_id:b,tier:2,renewal:h.s.now+14400};
  act(b,'subscribe_tier',a,{tier:2});
  act(b,'cancel_tier',a);
  h.advance(14399);
  assert.ok(h.read(b,2));
  if(key==='substack') assert.equal(get(b,'mail',a).length,2);
  h.advance(1);
  assert.equal(h.read(b,2),null);
  if(key==='substack') assert.equal(get(b,'mail',a).length,1);
});

test('no renewal, no access; revocation invalidates even a newly authorized old link',()=>{
  const {h,a,b,auth,act}=experiment('patreon');
  h.publish(a,1,idea('channel',{tier:1}));
  auth.entitlement={creator:a,account_id:b,tier:1,renewal:h.s.now+10};
  act(b,'subscribe_tier',a,{tier:1});
  h.advance(10);
  assert.equal(h.read(b,1),null);
  const t=experiment('signal');
  const cfg=approved=>t.act(t.b,'permission',t.a,{approved,ttl:10,notify:true});
  cfg(true);
  t.h.publish(t.a,1,idea('short_text',{visibility:'private',recipient_id:t.b}));
  assert.deepEqual(t.get(t.b,'alerts',t.a),[1]);
  cfg(false);
  assert.equal(t.h.read(t.b,1),null);
  cfg(true);
  assert.deepEqual(t.get(t.b,'alerts',t.a),[]);
  assert.equal(t.h.read(t.b,1),null);
});
