// The browser test installs this adapter only inside a disposable page.
// Deliberately separate from the R6 projection and NOT part of viewer.
async ({reverse}) => {
  const {R,bus} = await import('/app/core/store.js');
  const {installProfileSource} = await import('/app/profile/panel.js');
  const world = R.world.value;
  const now = world.now_minutes;
  const offset = reverse ? 80000 : 0;
  const id = n => n+offset;
  const apps = ['X (Twitter)','Threads','Instagram','TikTok','YouTube','Telegram','Discord'].map((name,i)=>({
    app_id:i+1,name,status:'live',version:1,owner_kind:'system',owner_id:null,
    service_key:['x','threads','instagram','tiktok','youtube','telegram','discord'][i]
  }));
  const account = (n,app_id,display_name,handle,owner_id,extra={})=>({
    account_id:id(n),app_id,display_name,handle,owner_id,owner_kind:'resident',visibility:'public',
    status:'live',created_minute:240,...extra
  });
  const names=['Лера Ким','Соня Ким','Фёдор Зотов','Анна Ким','Никита Степанов','Ира Борисова'];
  const hero=account(11,3,'Алиса Север','sever',1,{
    bio:'Собираю цвета города до того, как откроются кофейни. По субботам рисуем вместе.',
    interests:['Уличная графика','Архитектура','Скетчи'],city:'Киев',pinned_post_id:101
  });
  const writer=account(21,2,'Алиса Север','sever',1,{
    bio:'Говорим о том, что меняет наши улицы. Сейчас ищу тихие дворы для занятий с натуры.',
    interests:['Город','Пленэр'],city:'Киев'
  });
  const director=account(31,4,'Алиса Север','sever.film',1,{
    bio:'Город за полминуты. Показываю, как рождается рисунок.',
    interests:['Таймлапс','Наброски']
  });
  const group=account(41,3,'Студия «Восход»','sunrise',9,{group_name:'Участники студии',owner_kind:'business',
    bio:'Знакомим соседей через рисунок.'});
  const outsider=account(42,3,'Алиса Север','other',10);
  const locked=account(43,3,'Круг','circle',null,{visibility:'followers'});
  const long=account(45,3,'Вечерний'+('оченьдлинный'.repeat(24))+'<img src=x onerror=alert(1)>','atelier',null);
  const busy=account(51,1,'Афиша района','poster',8);
  const other=[account(61,5,'Один канал','one',20),account(71,6,'Открытая среда','wednesday',21),
    account(81,7,'Городской клуб','club',22)];
  const pages=[hero,writer,director,group,outsider,locked,long,busy,...other];
  const followers=new Map();
  for (const [a,readers] of [[hero,[2,3,4]],[writer,[3,4,5,6]],[director,[2,3,4,5,6,7]]]) {
    followers.set(a.account_id,readers.map(r=>account(a.app_id*100+r,a.app_id,names[r-2],'p'+r,r)));
  }
  const bulk=Array.from({length:1000},(_,i)=>account(10000+i,1,'Подписчик '+i,'reader'+i,100+i));
  followers.set(busy.account_id,bulk);
  const following=new Map([[hero.account_id,[group,outsider]]]);
  const known=[...pages,...[...followers.values()].flat()];
  if(reverse) {apps.reverse();pages.reverse();bulk.reverse();}
  const counters=a=>({
    account_id:a.account_id,followers_known:followers.get(a.account_id)?.length||0,
    following_known:following.get(a.account_id)?.length||0,as_of_minute:now,
    ...(a===director?{followers_external_estimate:1220,estimate_source:'оценка тестовой выборки'}:{}),
    ...(a===outsider?{active_7d:0,active_30d:null}:{})
  });
  function material(a, post_id, format, text, extra={}) {
    const cover_style = {101:'tram',103:'sky',104:'bridge',107:'rain',301:'river',302:'sky'}[post_id];
    return {post_id,cover_style,account_id:a.account_id,app_id:a.app_id,format,created_minute:now-2880,
      visibility:'public',text,origin_post_id:null,expires_minute:null,...extra};
  }
  const posts=[
    material(hero,103,'story','Какой цвет выбрать для неба?',{created_minute:now-100,expires_minute:now+1340}),
    material(hero,101,'photo','Утро на Подоле. Пока рисовала, на крышах трижды сменился свет.',{title:'До первого трамвая'}),
    material(hero,104,'photo','Трамвайное кольцо с другой стороны улицы.',{title:'Тёплые рельсы'}),
    material(hero,107,'photo','Тени стали длиннее, пока я подбирала оттенок стен.',{title:'После дождя'}),
    material(hero,102,'photo','НЕ ПОКАЗЫВАТЬ',{visibility:'followers'}),
    material(hero,105,'story','ИСТЕКЛО',{created_minute:now-1440,expires_minute:now}),
    material(writer,201,'thread','Кто знает двор, где удобно рисовать после работы? Вчера под аркой было темновато.'),
    material(writer,202,'short_text','Уличная выставка у булочной открылась раньше срока. На стене ещё есть место!'),
    material(director,301,'short_video','Двадцать минут у реки за полминуты.',{
      title:'От линии к свету',duration_seconds:32,scenes:['Провожу линию берега.','Добавляю блики, пока солнце у воды.']}),
    material(director,302,'short_video','Первая проба синей туши на крафтовой бумаге.',{
      title:'Синий вечер',duration_seconds:19,scenes:['Рисую тени на стене.','Добавляю тёплое окно.']}),
    material(group,401,'photo','Выставка нашей студии во дворе.'),
    material(other[0],501,'long_video','Длинный выпуск'),
    material(other[0],502,'short_video','Shorts'),
  ];
  const status={revoked:false,later:false,reverse,log:[],fail:false,delay:false,done:false};
  const event=(event_id,kind,actor,text,extra={})=>({
    event_id,kind,actor,actor_account_id:actor.account_id,text,at_minute:now-60,
    app_id:actor.app_id,visibility:'public',target_kind:'post',target_id:201,parent_id:null,
    origin_post_id:null,...extra
  });
  const [friend,two]=followers.get(writer.account_id);
  const comments=[
    event(1,'comment',friend,'За библиотекой есть длинная скамейка. Вечером там светло.'),
    event(2,'reply',writer,'Спасибо! Подойдёт и для всей группы?',{target_kind:'comment',target_id:1,parent_id:1}),
    event(3,'reply',two,'Нас поместилось восемь. Вход со стороны сквера.',{target_kind:'comment',target_id:2,parent_id:2}),
    event(4,'comment',friend,'НЕ ПОКАЗЫВАТЬ',{visibility:'followers'}),
    event(5,'reply',friend,'ОСИРОТЕЛО',{target_kind:'comment',parent_id:4,target_id:4}),
    event(1,'comment',friend,'ДУБЛИКАТ'),
  ];
  const permitted = p=>p.visibility==='public' && !(status.revoked && p.post_id===201)
    && (!p.expires_minute || p.expires_minute>now+(status.later?1340:0));
  const present=a=>({...a,counters:counters(a)});
  const slice=(arr,{cursor,limit})=>{
    const start=cursor?Number(cursor.split(':')[1]):0;
    if(limit>50 || limit<1) throw Error('bad page');
    return {accounts:arr.slice(start,start+limit),next_cursor:start+limit<arr.length?'opaque:'+(start+limit):null};
  };
  function profile(req) {
    const {tab,account_id}=req;
    const a=known.find(b=>b.account_id===account_id);
    if (!a) return null;
    const result={account:a,tab,next_cursor:null,accounts:[],posts:[],revision:32};
    if (a===locked) return result;
    result.counters=counters(a);
    const associated=[hero,writer,director];
    if (associated.includes(a)) result.linked_accounts=associated.map(present);
    if (a===group) result.collaborators=[hero,outsider];
    if (tab==='posts') result.posts=posts.filter(p=>p.account_id===account_id && permitted(p));
    else if (tab==='followers') Object.assign(result,slice(followers.get(account_id)||[],req));
    else if (tab==='following') Object.assign(result,slice(following.get(account_id)||[],req));
    return result;
  }
  const source={
    world_id:world.world_id,apps,
    catalog(req) {
      const {owner_id,query,service_key}=req;
      const found=pages.filter(a=>{
        const app=apps.find(p=>p.app_id===a.app_id);
        return (!owner_id || a.owner_id===owner_id) && (!service_key || app.service_key===service_key)
          && a.visibility==='public'
          && [a.display_name,a.handle,app.name].some(t=>t.toLowerCase().includes(query.toLowerCase()));
      });
      return slice(found.map(a=>({...present(a),latest:posts.find(p=>p.account_id===a.account_id && permitted(p))})),req);
    },
    async profile(req) {
      status.log.push({...req});
      if(status.fail) {status.fail=false;throw Error('НЕ ПОКАЗЫВАТЬ');}
      const value=profile(req);
      if(status.delay) {
        status.delay=false;
        await new Promise(resolve=>{status.resolve=resolve;});
        status.done=true;
      }
      return value;
    },
    activity(req) {
      const result=profile(req);
      const fields={account_id:writer.account_id,app_id:2,post_id:201};
      const shared=event(9,'repost',writer,null,{origin:fields,origin_post_id:201});
      result.events=req.account_id!==writer.account_id?[]:req.tab==='replies'?
        [{...comments[1],origin:fields}]:[shared];
      return result;
    },
    thread({app_id,account_id,post_id}) {
      const account=known.find(a=>a.account_id===account_id && a.app_id===app_id);
      const post=posts.find(p=>p.post_id===post_id && p.account_id===account_id && permitted(p));
      return account && post ? {account,post,comments:post_id===201?comments:[]} : null;
    }
  };
  status.endpoint=source;
  status.refresh=()=>bus.emit('profile-update');
  status.stop=installProfileSource(source);
  status.bench=()=>({...profile({account_id:busy.account_id,tab:'followers',limit:40}),
    accounts:bulk,next_cursor:null});
  window.fixture82=status;
  return {offset,world_id:world.world_id};
}
