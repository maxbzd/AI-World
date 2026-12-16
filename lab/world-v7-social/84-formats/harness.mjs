// Synthetic host, not shipped in Viewer. Minimal substitutes for 81/83 only.
import { catalog, check, clean, id, norm, prices } from '../../../viewer/app/formats/catalog.js';
import { account, blocked, edge, feed, material, readable, ruleFor, has } from '../../../viewer/app/formats/feed.js';
import { plan, applyConfirmed } from '../../../viewer/app/formats/operations.js';

export function fixture({seed=84001, apps=catalog(), budget=500, topic='репетиция', offset=0}={}) {
  const s = { enabled:true, world_id:'synthetic-'+seed, revision:0, lastEvent:0, now:seed,
    apps, accounts:{}, minutes:{}, busy:{}, freeUntil:{}, links:{}, linksSent:{}, blocks:{},
    posts:{}, rooms:{}, preferences:{}, comments:{}, likes:{}, seen:{}, voiceInvites:{} };
  const names = ['','Мира','Лев','Катя','Илья','Рута','Лука','Тая','Ник','Галя'];
  for (const {app_id:n} of apps) {
    for (let person=1;person<=9;person++) {
      const a = offset+n*10+person;
      s.accounts[a] = {account_id:a, app_id:n, owner_id:person, owner_kind:'resident',
        handle:'studio'+person, display_name:names[person], bio:'Студия '+person,
        visibility:'public', status:'live', publisher:person===1,
        interests:[norm(topic)], contacts:[offset+n*10+1]};
      s.minutes[person]=budget;
      s.freeUntil[person]=s.now+budget;
    }
    for (const k of [1,2]) {
      const members = {}, roles = {};
      for (const person of [1,2,3,4]) {
        const a=offset+n*10+person;
        members[a]=true;
        roles[a]=person===1?'admin':person===4?'guest':'member';
      }
      s.rooms[n*100+k] = {app_id:n, members, roles, read:k===1?['admin','member','guest']:['admin','member'],
        write:k===1?['admin','member']:['admin']};
    }
  }
  return s;
}

// Membership and moderation in real deployment come from the host registry.
// Never returns a raw object to the presentation component.
export function reaction(s, ctx, r, me, app) {
  const a=me.account_id, b=r.target_id, key=edge(a,b), p=s.posts[b];
  const next=structuredClone(s);
  if (['follow','unfollow'].includes(r.kind)) {
    check(r.target_kind==='account' && a!==b && account(s,b)?.app_id===app.app_id &&
      !blocked(s,a,b) && s.accounts[b].visibility==='public','account');
    next.links[key]=r.kind==='follow';
    return {next,cost:2};
  }
  check(r.target_kind==='post' && readable(s,app,a,p),'post');
  if (['like','unlike'].includes(r.kind)) {
    const value = r.kind==='like';
    if (!!s.likes[key]===value) return {next,cost:0};
    next.likes[key]=value;
    return {next,cost:1};
  }
  if (['reply','comment'].includes(r.kind)) {
    const comments=next.comments[b]??=[];
    const parent=r.kind==='reply'?r.payload.parent_id:null;
    if (parent!==null) check(material(s,a,app.app_id,b).comments.some(c=>c.event_id===parent),'parent');
    check(clean(r.payload.text,200),'comment');
    comments.push({actor_account_id:a,event_id:ctx.event_id,parent_id:parent,text:r.payload.text,at_minute:s.now});
    return {next,cost:3};
  }
  if (r.kind==='share') {
    const to=r.payload.recipient_id;
    check(account(s,to)?.app_id===app.app_id && to!==a && !blocked(s,a,to),'to');
    next.linksSent[ctx.event_id]={from:a,to,post_id:b,app_id:app.app_id};
    return {next,cost:1};
  }
  check(false,'unsupported');
}

export function packet(s,a,kind,target_kind,target_id,payload={},post_id=null) {
  const ctx = {world_id:s.world_id, resident_id:s.accounts[a]?.owner_id,
    account_id:a,event_id:s.lastEvent+1,post_id,previous:null};
  const r = {request_id:'q'+ctx.event_id,world_id:s.world_id,expected_revision:s.revision,
    actor_account_id:a,kind,target_kind,target_id,payload};
  return {ctx,r};
}

export function harness(snapshot=fixture(), other=reaction, auth={}) {
  let s=snapshot;
  const log=[]; // Test evidence only. The module itself never reads this list.
  const command=(a,kind,target,b,payload={},postId=null,expect=null) => {
    const {ctx,r}=packet(s,a,kind,target,b,payload,postId);
    Object.assign(ctx,auth);
    const draft=plan(s,ctx,r,other);
    const confirm={event:draft.event,result:draft.result,request:r};
    const res=applyConfirmed(s,ctx,r,confirm,other);
    if (res.result.reason!==expect || (expect && res.next!==s))
      throw new Error(JSON.stringify({kind,b,reason:res.result.reason,expect}));
    if (res.event) log.push({event:res.event,...res.result});
    s=res.next;
    return res;
  };
  return {
    get s(){return s}, get log(){return log},
    command,
    publish:(a,postId,p,expect=null)=>command(a,'publish','account',a,p,postId,expect),
    read:(a,n)=>material(s,a,s.accounts[a].app_id,n),
    list:(a,tab,rest={})=>feed(s,a,{app_id:s.accounts[a].app_id,tab,...rest}),
    reopen(){s=JSON.parse(JSON.stringify(s))},
    advance(minutes){s.now+=minutes},
  };
}

export function idea(format, extra={}) {
  return {format, visibility:'public', text:'Пустой зал рядом. Кто придёт играть в субботу?',topic:'репетиция',
    ...(format==='photo'?{scenes:['У окна','Зал вечером','За кулисами']}:{}),
    ...(format==='thread'?{scenes:['Есть рояль и пять стульев.','Записаться можно до пятницы.']}:{}),
    ...(format.endsWith('_video')?{title:'Первый аккорд', duration_minutes:format==='short_video'?1:23,
      scenes:['Свет в пустом зале','Первые такты','Собираемся вместе']}:{}), ...extra };
}

export function price(s, a, p) {
  const me=account(s,a), rule=ruleFor(s.apps.find(x=>x.app_id===me.app_id),p);
  return rule ? prices(rule,p).prepare : null;
}

export function seven({offset=0,seed=84001,topic='репетиция',text,old=33,author='Мира'}={}) {
  const h=harness(fixture({offset,seed,topic,budget:1000}));
  const a=x=>offset+x;
  const post=x=>offset+100+x;
  const publish=(who,n,format,extra={})=>h.publish(a(who),post(n),idea(format,{topic,...(text?{text}:{}),...extra}));
  for (const actor of Object.values(h.s.accounts)) if(actor.owner_id===1) actor.display_name=author;
  publish(51,5,'long_video',{series:'За кулисами',episode:1,title:'Старый зал. Акустика'});
  h.advance(old*1440);
  publish(11,1,'short_text');
  h.command(a(13),'quote','post',post(1),idea('short_text',{topic,text:'Сыграем дуэтом?'}),post(11));
  h.command(a(14),'comment','post',post(11),{text:'Я принесу ноты.'});
  publish(21,2,'thread');
  h.command(a(23),'comment','post',post(2),{text:'Есть место для скрипки?'});
  h.command(a(21),'reply','post',post(2),{parent_id:h.s.lastEvent,text:'Конечно, у окна.'});
  publish(31,3,'photo');
  publish(31,13,'story',{visibility:'followers',text:'До встречи через сутки!'});
  publish(31,23,'short_video');
  publish(41,4,'short_video');
  publish(43,14,'short_video',{topic:'гольф',text:'Тренировка в парке'});
  publish(51,15,'short_video');
  publish(51,25,'long_video',{series:'За кулисами',episode:2,live_at:h.s.now});
  publish(61,6,'channel');
  publish(62,16,'short_text',{visibility:'group',room_id:601,text:'Кто поможет расставить стулья?'});
  publish(61,26,'short_text',{visibility:'private',recipient_id:a(62),text:'Встретимся у входа.'});
  publish(71,7,'short_text',{visibility:'group',room_id:701});
  publish(71,17,'short_text',{visibility:'group',room_id:702,text:'Только для музыкантов.'});
  for (const [from,to] of [[32,31],[52,51],[62,61]]) h.command(a(from),'follow','account',a(to));
  return h;
}
