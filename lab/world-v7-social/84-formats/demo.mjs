import { mountFormats } from '../../../viewer/app/formats/panel.js';
import { feed, material, roomAccess, has } from '../../../viewer/app/formats/feed.js';
import { seven } from './harness.mjs';

const held = location.search === '?held';
const options = held ? {seed:84072, offset:880, topic:'мастерская', old:400, author:'Данило',
  text:'В субботу собираем первый макет квартала. Кто возьмёт картон?'} : {};
const h=seven(options);
const viewer=app=>(options.offset||0)+app*10+2;
const source={
  services:()=>h.s.apps,
  notice:'Взгляд Льва · синтетический мир, современная витрина. Вы наблюдаете, время жителя не расходуется.',
  tabs(app){
    const tabs=[];
    const add=(name,tab,extra={})=>tabs.push({name,query:{tab,...extra}});
    const rooms=Object.entries(h.s.rooms).filter(([n])=>roomAccess(h.s,app,+n,viewer(app.app_id)));
    if(app.ranking!=='invite') {
      add('Подписки','subscriptions');
      add('Открытия','discover');
      if (!feed(h.s,viewer(app.app_id),{app_id:app.app_id,tab:'subscriptions'}).length) tabs.reverse();
    }
    if(has(app,'direct')) add('Личные','inbox');
    for (const [n] of rooms) if (has(app,'groups') || has(app,'rooms'))
      add('Комната '+n,'room',{room:+n});
    return tabs;
  },
  read(q){
    const v=viewer(q.app_id);
    return q.tab==='post' ? [material(h.s,v,q.app_id,q.post_id)].filter(Boolean) : feed(h.s,v,q);
  },
};
mountFormats(document.getElementById('reader'),source);
