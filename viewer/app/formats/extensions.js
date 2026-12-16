// Optional mechanics for experimental catalog entries. No active expansion is
// registered by default. No payment authority: entitlement comes from the host.
import { check, id, minute, clean } from './catalog.js';
import { has, account, blocked, edge, material, roomAccess, service } from './feed.js';

const pair = (a,b) => edge(Math.min(a,b),Math.max(a,b));
function peer(s, app, a, b) {
  return b !== a && account(s,b)?.app_id === app.app_id && !blocked(s,a,b);
}
function contacts(s,a,b) {
  return s.friendships?.[pair(a,b)] === true;
}
function publicItem(s, a, app, post) {
  return post?.visibility === 'public' && s.accounts[post.account_id]?.visibility === 'public' &&
    !post.tier && material(s,a,app.app_id,post.post_id);
}
function put(s, table, key, value, cost=1) {
  return { next:{ ...s,[table]:{...s[table],[key]:value} },cost };
}

const capability = {
  befriend:'contacts', confirm_contact:'contacts', city_event:'event', rsvp:'event', arrive:'event',
  vote:'forum', moderate:'forum', keep:'keepsake', board:'board', add_pin:'board',
  experience:'career', endorse:'career', apply:'career', interview:'career',
  chat_live:'stream', clip:'stream', transfer:'stream',
  offer_call:'call', accept_call:'call', permission:'consent', announce:'notice',
  curate:'curation', import_selection:'curation', federate:'federation',
  subscribe_tier:'support', cancel_tier:'support',
};

/** Inject as the optional "other" handler of plan/applyConfirmed. */
export function extension(s,ctx,r,me,app) {
  const k=r.kind, a=me.account_id, b=r.target_id, d=r.payload;
  check(Object.hasOwn(capability,k) && has(app,capability[k]),'unsupported');
  const target=type=>check(r.target_kind===type,'target');
  if (r.target_kind==='account') check(peer(s,app,a,b),'peer');
  const post=s.posts[b];
  const visible=()=>{
    target('post');
    check(material(s,a,app.app_id,b),'post');
  };
  switch(k) {
    case 'befriend':
      target('account');
      return put(s,'proposals',edge(a,b),true);
    case 'confirm_contact': {
      target('account');
      check(s.proposals?.[edge(b,a)],'request');
      const step=put(s,'proposals',edge(b,a),false);
      return put(step.next,'friendships',pair(a,b),true);
    }
    case 'city_event':
      visible();
      check(post.account_id===a && minute(d.start) && s.now<d.start && clean(d.city,80)
        && !s.eventsAt?.[b], 'organizer');
      return put(s,'eventsAt',b,{city:d.city,start:d.start},5);
    case 'rsvp':
      visible();
      check(s.eventsAt?.[b]?.start>s.now,'past');
      return put(s,'attending',edge(a,b),'planned');
    case 'arrive': {
      visible();
      const ev=s.eventsAt?.[b];
      check(ev && s.attending?.[edge(a,b)]==='planned' && s.now>=ev.start && s.now-ev.start<60
        && ctx.presentCity===ev.city, 'absent');
      return put(s,'attending',edge(a,b),'present',15);
    }
    case 'vote':
      visible();
      check(post.visibility==='group' && [-1,0,1].includes(d.direction),'vote');
      return put(s,'votes',edge(b,a),d.direction);
    case 'moderate':
    case 'announce':
      visible();
      if(k==='announce') check(post.account_id===a,'admin');
      check(post.visibility==='group' && s.rooms[post.room_id].roles[a]==='admin' &&
        roomAccess(s,app,post.room_id,a,true),'admin');
      return k==='moderate' ? put(s,'removed',b,true) : put(s,'announcements',post.room_id,b);
    case 'keep':
      visible();
      check(post.allow_keep && post.expires_minute!==null && post.account_id!==a,'no-consent');
      return put(s,'kept',edge(a,b),true);
    case 'board':
      target('account_home');
      check(a===b && clean(d.name,80) && Array.isArray(d.editors) &&
        d.editors.every(x=>peer(s,app,a,x)) && typeof d.private==='boolean' &&
        (!d.private || d.editors.length===0),'board');
      return put(s,'boards',ctx.event_id,{owner:a,name:d.name,private:d.private,
        editors:[...new Set(d.editors)],posts:[]});
    case 'add_pin': {
      visible();
      const board=id(d.board) && s.boards?.[d.board];
      check(board && (a===board.owner || (board.editors.includes(a) && peer(s,app,a,board.owner))) &&
        post.format==='photo' && publicItem(s,a,app,post),'board');
      return put(s,'boards',d.board,{...board,posts:[...new Set([...board.posts,b])]});
    }
    case 'experience':
      target('account_home');
      check(a===b && clean(d.experience,160),'experience');
      return put(s,'experience',a,d.experience,5);
    case 'endorse':
      target('account');
      check(contacts(s,a,b) && s.experience?.[b],'contact');
      return put(s,'endorsements',edge(a,b),s.experience[b],3);
    case 'apply':
      target('account');
      check(s.experience?.[a] && !s.jobs?.[edge(a,b)],'resume');
      return put(s,'jobs',edge(a,b),'submitted',8);
    case 'interview':
      target('account');
      check(s.jobs?.[edge(b,a)]==='submitted' && minute(d.at) && d.at>s.now,'application');
      return put(s,'jobs',edge(b,a),{interview:d.at},5);
    case 'chat_live':
    case 'clip':
    case 'transfer': {
      visible();
      const active=p=>p && p.live_at<=s.now && p.live_at+p.duration_minutes>s.now;
      check(publicItem(s,a,app,post) && active(post),'offline');
      if(k==='chat_live') {
        check(clean(d.text,160),'message');
        return put(s,'liveMessages',b,[...(s.liveMessages?.[b]??[]).slice(-39),
          {author:a,text:d.text}]);
      }
      if(k==='clip') {
        check(id(d.scene) && d.scene<=post.scenes.length,'scene');
        return put(s,'clips',ctx.event_id,{post_id:b,scene:d.scene},2);
      }
      const dest=id(d.to) && s.posts[d.to];
      check(active(dest) && dest.account_id!==post.account_id && publicItem(s,a,app,dest),'stream');
      return put(s,'watching',a,d.to);
    }
    case 'offer_call':
      target('account');
      check(id(d.duration) && d.duration<=60,'duration');
      return put(s,'calls',edge(a,b),d.duration);
    case 'accept_call': {
      target('account');
      const duration=s.calls?.[edge(b,a)], caller=s.accounts[b].owner_id;
      check(id(duration) && caller!==me.owner_id && minute(s.now+duration) &&
        s.minutes[caller]>=duration && (s.busy[caller]??0)<=s.now &&
        s.freeUntil[caller]>=s.now+duration && s.freeUntil[me.owner_id]>=s.now+duration,'call');
      const done=put(s,'calls',edge(b,a),null).next;
      return {next:{...done,
        busy:{...s.busy,[caller]:s.now+duration,[me.owner_id]:s.now+duration},
        minutes:{...s.minutes,[caller]:s.minutes[caller]-duration}}, cost:duration,peer:caller};
    }
    case 'permission':
      target('account');
      check(typeof d.approved==='boolean' && id(d.ttl) && d.ttl<=60 &&
        typeof d.notify==='boolean','settings');
      return put(s,'consent',edge(a,b),{approved:d.approved,ttl:d.ttl,notify:d.notify,
        permission_id:ctx.event_id});
    case 'curate':
      target('account_home');
      check(a===b && Array.isArray(d.posts) && d.posts.length>0 && d.posts.length<=100 &&
        d.posts.every(n=>id(n) && publicItem(s,a,app,s.posts[n])),'collection');
      return put(s,'selections',a,[...new Set(d.posts)],3);
    case 'import_selection': {
      target('account');
      check(s.selections?.[b] && account(s,b).visibility==='public','missing');
      const links=s.selections[b].filter(n=>publicItem(s,a,app,s.posts[n]));
      return put(s,'selections',a,links);
    }
    case 'federate': {
      target('account');
      const home=me.server, away=s.accounts[b].server;
      check(home!==away && roomAccess(s,app,home,a) && roomAccess(s,app,away,b) &&
        s.rooms[home].outgoing?.includes(away) && s.rooms[away].incoming?.includes(home) &&
        s.accounts[b].visibility==='public','server');
      return put(s,'links',edge(a,b),true,2);
    }
    case 'subscribe_tier':
      target('account');
      check(id(d.tier) && d.tier<=3 && ctx.entitlement?.creator===b &&
        ctx.entitlement.account_id===a && ctx.entitlement.tier===d.tier &&
        minute(ctx.entitlement.renewal) && ctx.entitlement.renewal>s.now,'authorization');
      return put(s,'support',edge(a,b),{tier:d.tier,renewal:ctx.entitlement.renewal,until:null});
    case 'cancel_tier': {
      target('account');
      const grant=s.support?.[edge(a,b)];
      check(grant && grant.until===null && grant.renewal>s.now,'inactive');
      return put(s,'support',edge(a,b),{...grant,until:grant.renewal});
    }
  }
}

/** Recheck author, access and expiry even for stored boards, clips or imports. */
export function collection(s,a,kind,n) {
  const me=account(s,a),app=me && service(s,me.app_id);
  if (!app || !id(n)) return [];
  const read=b=>material(s,a,app.app_id,b);
  if(kind==='alerts' && has(app,'consent') && s.consent?.[edge(a,n)]?.notify===true) {
    return Object.values(s.posts).filter(p=>p.recipient_id===a && p.account_id===n)
      .map(p=>read(p.post_id)).filter(Boolean).map(p=>p.post_id);
  }
  if(kind==='board' && has(app,'board')) {
    const board=s.boards?.[n];
    if(!board || (board.owner!==a && (board.private || !peer(s,app,a,board.owner)))) return [];
    return board.posts.map(read).filter(Boolean);
  }
  if(kind==='selection' && has(app,'curation') &&
      (a===n || (peer(s,app,a,n) && account(s,n).visibility==='public'))) {
    return (s.selections?.[n]??[]).filter(b=>publicItem(s,a,app,s.posts[b])).map(read);
  }
  if(kind==='clip' && has(app,'stream')) {
    const clip=s.clips?.[n], item=clip && read(clip.post_id);
    return item ? [{post_id:item.post_id, scene:item.scenes[clip.scene-1]}] : [];
  }
  if(kind==='chat' && has(app,'stream') && read(n)) {
    return (s.liveMessages?.[n]??[]).filter(m=>m.author===a ||
      (peer(s,app,a,m.author) && s.accounts[m.author].visibility==='public')).map(m=>({...m}));
  }
  if(kind==='kept' && has(app,'keepsake') && s.kept?.[edge(a,n)]) {
    // Private, explicit preservation; never reinsert an expired story in a feed.
    const p=s.posts[n];
    if (!p?.allow_keep || s.removed?.[n] || p.app_id!==app.app_id ||
        !peer(s,app,a,p.account_id) || s.accounts[p.account_id].visibility!=='public' ||
        !((p.visibility==='private' && p.recipient_id===a) || p.visibility==='public')) return [];
    return [{post_id:n,text:p.text}];
  }
  if(kind==='notice' && has(app,'notice')) {
    const item=read(s.announcements?.[n]);
    if (item?.room_id===n && s.rooms[n]?.roles[item.account_id]==='admin') return [item];
  }
  if(kind==='mail' && has(app,'mailing') && s.links[edge(a,n)]) {
    return Object.values(s.posts).filter(p=>p.account_id===n && p.format==='channel')
      .map(p=>read(p.post_id)).filter(Boolean).sort((x,y)=>y.created_minute-x.created_minute);
  }
  if(kind==='forum' && has(app,'forum') && roomAccess(s,app,n,a)) {
    return Object.values(s.posts).filter(p=>p.room_id===n).map(p=>read(p.post_id)).filter(Boolean)
      .map(row=>({...row, score:Object.entries(s.votes??{}).reduce((sum,[key,value])=>{
        const [post,voter]=key.split(':').map(Number);
        return post===row.post_id && account(s,voter) && !blocked(s,a,voter) &&
          roomAccess(s,app,n,voter) ? sum+value : sum;
      },0)})).sort((x,y)=>y.score-x.score || y.post_id-x.post_id);
  }
  return [];
}
