// Публикации жителей. Фильтры работают по загруженным данным, без действий за персонажа.
import { saveGate } from '../profile/session.js';
import { profilePanel } from '../profile/panel.js';
import { authorPath, path } from '../profile/routes.js';
import { trailHTML, openSource } from '../ui/social-trail.js';
import { esc, nf, count, shortDate, dayKey, timeOf, debounce } from '../core/util.js';
import { R, resident, residentName, bus } from '../core/store.js';
import { route, setParams } from '../core/router.js';
import { SX, viralityIndex, setWorld } from '../core/social.js';
import { textMatch } from '../core/translit.js';
import { avatar } from '../core/dict.js';
import { pageHead, emptyState, errorBox, skeletonRows, createPage } from '../ui/kit.js';
import { icon } from '../ui/icons.js';
import { currentAuthor, capture, queryBox, historyNotice, dateLine } from '../ui/reading.js';

export default function mount(host) {
  const page=createPage(host);
  const view=document.getElementById('view');
  let shown=40,confirmedOnly=false,viralOnly=false,q='',topic='',seen=new Set(),first=true,lastWorld=null;
  const $=s=>host.querySelector(s);
  const profiles = profilePanel(page,host,view,render);
  const ready = saveGate(page,host,profiles,render);
  const name=p=>p.author_name || residentName(p.author);

  function render() {
    const w=R.world.value;
    if (!w) { profiles.cancel();host.innerHTML=`<div class="page">${pageHead('Соцсеть','Загружаем публикации…')}${R.world.error?errorBox(R.world,'мир'):skeletonRows(6)}</div>`;return; }
    if (!ready(w)) return;
    if (w!==lastWorld) {lastWorld=w;if(Array.isArray(w.posts)) setWorld(w);}
    if (route.params.profiles!=null) {profiles.show(w,SX);return;}
    const previous = profiles.leave();
    const restore=capture(host);
    const expanded = new Set([...host.querySelectorAll('[data-trail][open]')].map(n=>Number(n.dataset.trail)));
    for (const id of previous?.expanded || []) expanded.add(Number(id));
    const keep=previous?.top ?? view.scrollTop, railY=previous?.left ?? $('.rd-rail')?.scrollTop ?? 0;
    const author=currentAuthor(route), isViral=viralityIndex();
    const posts=[...SX.posts.values()].sort((a,b)=>b.id-a.id);
    const topics=new Map();
    for (const p of posts) if(p.topic) topics.set(p.topic,(topics.get(p.topic)||0)+1);
    const hot=[...topics].sort((a,b)=>b[1]-a[1]).slice(0,8);
    const bloggers=w.residents.filter(r=>r.alive!==false && (r.followers||0)>0).sort((a,b)=>b.followers-a.followers).slice(0,8);
    const total=w.residents.reduce((s,r)=>s+(r.followers||0),0);
    const base=posts.filter(p=>(author==null||p.author===author) && (!topic||p.topic===topic) &&
      (!q.trim() || textMatch(q,[name(p),p.text,p.topic].filter(Boolean).join(' '))));
    const viral=base.filter(isViral);
    const traces = new Map(base.map(p=>[p.id,SX.trail.confirmed(p, w.now_minutes)]));
    const confirmed = base.filter(p=>traces.get(p.id).length);
    const rows=confirmedOnly?confirmed:viralOnly?viral:base;
    const filtered=Boolean(confirmedOnly||q.trim()||author!=null||topic||viralOnly);
    const h=SX.history;
    let none;
    if(h.state==='loading') none=emptyState('social','Читаем историю','Публикации появятся по мере загрузки.');
    else if(h.state==='error') none=emptyState('alert','Нет полной истории','Повторите загрузку, чтобы проверить публикации.');
    else if(filtered) none=emptyState('search','Нет совпадений','Сейчас в выборке нет публикаций. Можно вернуться ко всем записям.','<button class="btn" data-sx-reset>Все публикации</button>');
    else none=emptyState('social','В ленте пока нет публикаций','Здесь появятся записи жителей. Их досье уже можно открыть в разделе «Жители».','<button class="btn" data-go="people">К жителям</button>');
    const current=dayKey(w.date),latest=rows.some(p=>dayKey(p.when||p.date)===current);
    const silent=rows.length && current && rows.every(p=>p.when||p.date) && !latest && h.state==='done';
    host.innerHTML=`<div class="page rd rd-social">
      ${pageHead('Соцсеть',count(posts.length,'пост','поста','постов')+' · '+count(total,'подписчик','подписчика','подписчиков')+' по счётчикам авторов',historyNotice())}
      <div class="rd-layout">
        <aside class="rd-rail" aria-label="Публикации и авторы">
          <a data-rdkey="directory" class="btn" href="${esc(path(w))}">${icon('people')} Профили</a>
          ${queryBox('sx-q',q,'Автор, текст или тема')}
          <button class="kind-btn${viralOnly?' on':''}" id="sx-viral" aria-pressed="${viralOnly}" title="Не менее 8 лайков и как минимум вчетверо больше медианы плюс единица. Если других постов у автора меньше двух, берётся медиана всех постов.">${icon('heart')}Вирусные<span class="cnt">${nf(viral.length)}</span></button>
          <button class="kind-btn${confirmedOnly?' on':''}" id="sx-confirmed" aria-pressed="${confirmedOnly}">${icon('user')}С подписками из поста<span class="cnt">${nf(confirmed.length)}</span></button>
          ${hot.length?`<section><h3>Темы</h3><div class="chips">${hot.map(([t,n])=>`<button class="chip${t===topic?' on':''}" aria-pressed="${t===topic}" data-topic="${esc(t)}" data-rdkey="topic-${esc(t)}">#${esc(t.replace(/\s+/g,'_'))} <span class="cnt">${nf(n)}</span></button>`).join('')}</div></section>`:''}
          <section><h3>Блогеры <small>по подписчикам</small></h3><div class="rd-bloggers">${bloggers.map(r=>`<div class="rd-blogger"><button class="blogger" data-r="${r.id}" data-rdkey="author-${r.id}">${avatar(r.name,32)}<span class="grow"><b>${esc(r.name)}</b><small>${nf(r.followers)}</small></span></button><button class="btn ghost icon" data-author="${r.id}" data-rdkey="posts-${r.id}" title="Публикации: ${esc(r.name)}" aria-label="Публикации: ${esc(r.name)}">${icon('news')}</button></div>`).join('')||'<p class="rd-note">Пока нет блогеров с подписчиками.</p>'}</div></section>
        </aside>
        <section class="rd-main" aria-label="Публикации">
          ${filtered?`<div class="rd-selected">${author!=null?`<button class="chip gold lg" data-clear aria-label="Снять фильтр автора">${esc(residentName(author))}${icon('close')}</button>`:''}
            ${topic?`<button class="chip gold lg" data-topic="${esc(topic)}">#${esc(topic)}${icon('close')}</button>`:''}
            <span role="status">Найдено ${nf(rows.length)} из ${nf(posts.length)}</span><button data-sx-reset class="ent">Сбросить</button></div>`:''}
          ${silent?`<p class="rd-quiet">${dateLine(current)} · В этой ленте нет свежих публикаций. Ниже более ранние записи.</p>`:''}
          ${rows.length?rows.slice(0,shown).map(p=>{
            const r=resident(p.author),who=name(p),vir=isViral(p),fresh=!first&&!seen.has(p.id),stamp=p.when||p.date;
            return `<article class="card sx-post${vir?' viral':''}${fresh?' fresh':''}">
              <div class="sx-ph">${avatar(who,42,r?.alive!==false)}
                <div class="who"><button class="ent" data-r="${p.author}" data-rdkey="person-${p.id}">${esc(who)}</button><small>${r?count(r.followers||0,'подписчик','подписчика','подписчиков'):''}</small></div>
                <time>${stamp?esc([shortDate(stamp),timeOf(stamp)].filter(Boolean).join(' · ')):'Дата неизвестна'}</time></div>
              <p class="sx-text">${esc(p.text)}</p>
              <div class="sx-metrics">
                <span>Расчётные реакции</span>
                <span class="m-like" aria-label="Отметки нравится: ${nf(p.likes||0)}">${icon('heart')}${nf(p.likes||0)}</span><span aria-label="Комментарии: ${nf(p.comments||0)}">${icon('comment')}${nf(p.comments||0)}</span>
                ${p.newFollowers?`<span class="pos">${icon('user')}+${nf(p.newFollowers)}</span>`:''}
                ${p.topic?`<button class="ent" data-topic="${esc(p.topic)}" data-rdkey="post-topic-${p.id}">#${esc(p.topic.replace(/\s+/g,'_'))}</button>`:''}
                <a class="ent" data-rdkey="profile-${p.id}" aria-label="Профиль: ${esc(who)}" href="${esc(authorPath(w,p.author))}">${icon('user')} Профиль</a>
                ${vir?'<span class="chip gold">Вирусный</span>':''}
              </div>
              ${trailHTML(p, traces.get(p.id), expanded.has(p.id))}</article>`;
          }).join(''):none}
          ${rows.length>shown?'<div class="load-more"><button class="btn" id="sx-more">Показать ещё</button></div>':''}
        </section>
      </div></div>`;
    view.scrollTop=keep;$('.rd-rail').scrollTop=railY;
    restore();
    if (previous?.focus) host.querySelector('[data-rdkey="'+CSS.escape(previous.focus)+'"]')?.focus({preventScroll:true});
    for (const p of posts) seen.add(p.id);first=false;
  }
  const refresh=debounce(render,130);
  function filterAuthor(a) {
    const params={...route.params};
    if (a==null) delete params.a; else params.a=String(a);
    if (route.params.a===params.a) render(); else setParams(params);
  }
  page.on(host,'input',e=>{if(e.target.id==='sx-q'){q=e.target.value;shown=40;refresh();}});
  page.on(host,'click',e=>{
    const b=e.target.closest('button');if(!b)return;
    if (b.id==='sx-more'){shown+=40;render();return;}
    if (b.hasAttribute('data-source')){openSource(b, R.world.value?.now_minutes);return;}
    if (b.id==='sx-confirmed'){confirmedOnly=!confirmedOnly;viralOnly=false;shown=40;render();return;}
    if (b.id==='sx-viral'){confirmedOnly=false;viralOnly=!viralOnly;shown=40;render();return;}
    if (b.hasAttribute('data-topic')){topic=topic===b.dataset.topic?'':b.dataset.topic;shown=40;render();return;}
    if (b.hasAttribute('data-author')){filterAuthor(b.dataset.author);return;}
    if (b.hasAttribute('data-clear')){filterAuthor(null);return;}
    if (b.hasAttribute('data-sx-reset')){q='';topic='';viralOnly=false;confirmedOnly=false;shown=40;filterAuthor(null);$('#sx-q')?.focus();}
  });
  let lastA=route.params.a, lastRoute=JSON.stringify(route.params);
  page.watch([R.world,'social'],render);
  page.cleanup(bus.on('route',()=>{
    const next = JSON.stringify(route.params);
    if (route.page!=='social' || next===lastRoute) return;
    lastRoute=next;
    if (route.params.profiles==null && route.params.a!==lastA) {lastA=route.params.a;shown=40;}
    refresh.cancel();
    render();
  }));
  page.cleanup(()=>refresh.cancel());
  R.world.ensure();
  return page;
}
