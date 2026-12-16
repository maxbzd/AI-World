import { esc, nf, shortDate } from '../core/util.js';
import { icon } from '../ui/icons.js';
import { validId, natural, visiblePost } from './source.js';
import { path, tabs } from './routes.js';
import { landscape, monogram, jacket } from './art.js';

const formats = new Map([
  ['short_text','Заметка'],['thread','Ветка'],['story','История'],['photo','Фото'],
  ['short_video','Короткое видео'],['long_video','Выпуск'],['channel','Канал']
]);
const list = rows => Array.isArray(rows) ? rows : [];
const open = a => a?.visibility === 'public' && a.status === 'live'
  && validId(a.account_id) && validId(a.app_id);
const label = a => esc(a.display_name || '@'+a.handle);
const day = minute => {
  if (!natural(minute)) return '';
  const d = new Date(Date.UTC(2019,0,1) + minute*60000);
  return Number.isFinite(+d) ? shortDate(d.toISOString()) : '';
};
const note = text => `<p class="pf-note">${esc(text)}</p>`;
const headings = (title,text) => `<h1 tabindex="-1">${esc(title)}</h1>${note(text)}`;
const checked = (rows, key) => {
  const seen = new Set();
  return rows.filter(r => r && validId(r[key]) && !seen.has(r[key]) && seen.add(r[key]));
};

export function frame(feed, body) {
  return `<div class="page pf">
    <header class="pf-top">
      <a class="pf-feed" href="${esc(feed)}">${icon('chevL')} К ленте</a>
      <span>${icon('eye')} AI World · наблюдение</span>
    </header>
    ${body}
  </div>`;
}

export function unavailable() {
  return headings('Страница недоступна','Проверьте мир и права доступа. Ссылка не открывает закрытые материалы.');
}

export function content({world,source,dest,result,query,previous}) {
  const apps = source.apps.filter(a => a.status === 'live' && validId(a.app_id));
  const appOf = a => apps.find(app => app.app_id === a.app_id);
  const now = world.now_minutes;
  const url = (a,extra={}) => {
    const app = appOf(a);
    return esc(path(world,{service:app.service_key,app:app.app_id,account:a.account_id,...extra}));
  };
  function pageNav() {
    if (!previous && result.next_cursor == null) return '';
    return `<nav class="pf-pager" aria-label="Страницы списка">
      ${previous ? '<button class="btn" data-pf-prev>Предыдущие</button>' : ''}
      <span>Страница ${previous+1}</span>
      ${result.next_cursor != null ? '<button class="btn" data-pf-next>Следующие</button>' : ''}
    </nav>`;
  }
  function entry(a,detail=false) {
    if (!open(a) || !appOf(a)) return '';
    const c = a.counters?.account_id === a.account_id ? a.counters : null;
    const latest = detail && visiblePost(a.latest,a,now) ? a.latest : null;
    return `<a class="pf-entry" href="${url(a)}" data-pf-account="${a.account_id}">
      ${monogram(a)}
      <span class="pf-about"><b>${label(a)}</b>
        <span>@${esc(a.handle)} · ${esc(appOf(a).name)}</span>
        ${detail && natural(c?.followers_known) ? `<span>Известные подписчики: ${nf(c.followers_known)}</span>` : ''}
        ${latest ? `<span class="pf-blurb">${esc(day(latest.created_minute) || shortDate(latest.date))} · ${esc(latest.text)}</span>` : ''}
      </span>${icon('chevR')}
    </a>`;
  }
  function directory() {
    const owner = dest.owner_id;
    const base = owner ? {resident:owner} : {};
    const filter = (title,app) => {
      const to = app ? {...base, app:app.app_id,service:app.service_key} : base;
      return `<a href="${esc(path(world,to))}" ${app===dest.app?'aria-current="page"':''}>${esc(title)}</a>`;
    };
    const accounts = checked(list(result.accounts).filter(a=>open(a) && appOf(a)
      && (!dest.app || a.app_id === dest.app.app_id)
      && (!owner || (a.owner_kind==='resident' && a.owner_id===owner))), 'account_id');
    return `<div class="pf-directory">
      ${headings(owner?'Профили жителя':'Профили',owner?'Только аккаунты с открытой связью с досье.':'Площадки игрового мира. Без связи с реальными сервисами.')}
      ${!owner && apps.length > 1 ? `<nav class="pf-tabs" aria-label="Площадки">${filter('Все')}${apps.map(a=>filter(a.name,a)).join('')}</nav>` : ''}
      ${!owner ? `<form class="pf-search" role="search">
        <input id="pf-query" class="input" type="search" data-local-search autocomplete="off" maxlength="96"
          aria-label="Имя, ник или площадка" placeholder="Имя, ник или площадка" value="${esc(query)}">
        <button class="btn">${icon('search')} Найти</button>
      </form>` : ''}
      <div class="pf-grid">${accounts.map(a=>entry(a,true)).join('') || note(owner?'Нет открытых профилей.':'Нет открытых профилей по этому запросу.')}</div>
      ${pageNav()}
    </div>`;
  }
  if (!result) return unavailable();
  if (!dest.account_id) return directory();
  const a = result.account, app = dest.app;
  if (a?.account_id !== dest.account_id || a.app_id !== app.app_id || a.status !== 'live') return unavailable();
  if (!open(a)) {
    // Never borrow photo, name or relationships from a matching resident.
    return a.visibility === 'followers' && !dest.post_id ?
      headings('Закрытый профиль','Материалы и подписчики не видны наблюдателю.') : unavailable();
  }
  const video = ['tiktok','youtube'].includes(app.service_key);
  const visual = app.service_key === 'instagram';
  const c = result.counters?.account_id === a.account_id ? result.counters : {};
  const types = [a.owner_kind === 'business'?'Организация':a.group_name?'Творческая группа':'',a.city,
    day(a.created_minute) && 'С '+day(a.created_minute)].filter(Boolean);
  const facts = (key,title,tab) => {
    if (!Object.hasOwn(c,key)) return '';
    const value = natural(c[key]) ? nf(c[key]) : 'Нет данных';
    if (!tab || !natural(c[key])) return `<span><b>${value}</b>${title}</span>`;
    return `<a href="${url(a,{tab})}" data-pf-tab="${tab}" ${dest.tab===tab?'aria-current="page"':''}>
      <b>${value} ${icon('chevR')}</b>${title}</a>`;
  };
  function estimate() {
    if (!natural(c.followers_external_estimate) || !c.estimate_source) return '';
    const src = c.estimate_source === 'r6_total_minus_known' ?
      'счётчик R6 за вычетом известных подписчиков' : c.estimate_source;
    return `<p class="pf-note">Внешняя аудитория ≈ ${nf(c.followers_external_estimate)} · ${esc(src)}</p>`;
  }
  function platforms() {
    // Only explicit public links, not a reverse lookup by name or handle.
    const others = checked(list(result.linked_accounts).filter(b =>
      open(b) && appOf(b) && b.account_id!==a.account_id && validId(a.owner_id)
      && b.owner_id===a.owner_id && b.owner_kind===a.owner_kind),'account_id');
    return `<nav class="pf-tabs" aria-label="Профили автора">
      ${[a,...others].sort((b,d)=>b.app_id-d.app_id).map(b=>{
        const count = b===a ? c : b.counters;
        const known = count?.account_id===b.account_id && natural(count.followers_known);
        return `<a href="${url(b)}" ${b===a?'aria-current="page"':''}>${esc(appOf(b).name)}
          ${known ? `<span aria-label="Известных подписчиков: ${count.followers_known}">${nf(count.followers_known)}</span>` : ''}</a>`;
      }).join('')}
      <a class="pf-all" href="${esc(path(world))}">${icon('search')} Все профили</a>
    </nav>`;
  }
  function hero() {
    const tags = a.topics ?? a.interests;
    const members = checked(list(result.collaborators).filter(b=>open(b) && appOf(b)),'account_id');
    const dossier = a.owner_kind==='resident' && validId(a.owner_id);
    return `<section class="pf-card pf-hero">
      <div class="pf-cover">${landscape(a.account_id)}<strong>${esc(app.name)}</strong></div>
      <div class="pf-bio">
        <div class="pf-badge">${monogram(a)}
          ${dossier?`<button class="btn sm" data-r="${a.owner_id}">${icon('user')} Досье</button>`:''}
        </div>
        <h1 tabindex="-1">${label(a)}</h1>
        <div class="pf-byline">@${esc(a.handle)} · открытый профиль</div>
        ${types.length?note(types.join(' · ')):''}
        ${a.bio?`<p class="pf-copy">${esc(a.bio)}</p>`:''}
        ${list(tags).length?`<div class="pf-tags">${a.topics?'Темы постов':'Интересы'}
          ${tags.map(i=>`<span>${esc(i)}</span>`).join('')}</div>`:''}
        <div class="pf-numbers">
          ${facts('followers_known','Известные подписчики','followers')}
          ${facts('following_known','Подписки','following')}
          ${facts('active_7d','Активны за 7 дней')}
          ${facts('active_30d','Активны за 30 дней')}
        </div>
        ${estimate()}
        ${app.service_key==='r6_history' ? note('Архив по загруженным событиям. Ник служит меткой жителя в R6.') : ''}
        ${members.length?`<h3>${esc(a.group_name || 'Связанные профили')}</h3>${members.map(b=>entry(b)).join('')}`:''}
      </div>
    </section>`;
  }
  function postCard(p,full=false) {
    const media = ['photo','story','short_video','long_video'].includes(p.format);
    const clip = p.format==='short_video' || p.format==='long_video';
    const reactions = [natural(p.estimated_likes)?'нравится '+nf(p.estimated_likes):'',
      natural(p.estimated_comments)?'комментарии '+nf(p.estimated_comments):''].filter(Boolean);
    const canOpen = !full && !!source.thread;
    return `<article class="pf-card pf-post" data-pf-post="${p.post_id}">
      ${media?`<div class="pf-poster">${jacket(p.post_id,p.cover_style)}
        <span>${clip && natural(p.duration_seconds)?nf(p.duration_seconds)+' с':'Обложка'}</span></div>`:''}
      <div class="pf-body"><div class="pf-meta">
        <span>${p.post_id===a.pinned_post_id? 'Закреплено · ' : ''}${formats.get(p.format) || 'Запись'}</span>
        <time>${esc(day(p.created_minute) || shortDate(p.date))}</time></div>
        ${p.title?`<h3>${esc(p.title)}</h3>`:''}
        <p class="pf-copy">${esc(p.text)}</p>
        ${reactions.length ? note('Расчётные реакции · '+reactions.join(' · ')):''}
        ${full && clip?note('Описание ролика в игровом мире. Видеофайла нет.'):''}
        ${full && media && list(p.scenes).length?
          `<ol class="pf-scenes">${p.scenes.map(s=>`<li>${esc(s)}</li>`).join('')}</ol>`:''}
        ${canOpen?`<a href="${url(a,{post:p.post_id})}">${icon(clip?'list':media?'grid':'comment')}
          ${clip?'Описание и сцены':media?'Открыть работу':app.service_key==='r6_history'?'Открыть запись':'Читать обсуждение'}</a>`:''}
      </div>
    </article>`;
  }

  function thread() {
    const p = result.post;
    if (!visiblePost(p,a,now) || p.post_id!==dest.post_id) return unavailable();
    const rows = new Map(), comments = [];
    for (const e of list(result.comments)) {
      if (!eventOK(e) || rows.has(e.event_id) || !open(e.actor) || e.actor_account_id!==e.actor.account_id
          || e.actor.app_id!==app.app_id) continue;
      const parent = e.kind==='reply' ? rows.get(e.parent_id) : null;
      if (parent ? e.target_kind!=='comment' || e.target_id!==parent.event_id :
        e.kind!=='comment' || e.target_kind!=='post' || e.target_id!==p.post_id) continue;
      rows.set(e.event_id,e);
      comments.push(`<li class="${parent?'pf-child':''}">
        <a href="${url(e.actor)}">${monogram(e.actor)} ${label(e.actor)} · @${esc(e.actor.handle)}</a>
        ${parent?note('В ответ @'+parent.actor.handle):''}
        <p class="pf-copy">${esc(e.text)}</p></li>`);
    }
    return `<section class="pf-thread">
      <h1 tabindex="-1"><a href="${url(a)}">${monogram(a)} ${label(a)} · ${esc(app.name)}</a></h1>
      ${postCard(p,true)}
      ${comments.length?`<h2>Обсуждение</h2><ol>${comments.join('')}</ol>`:
        note(app.service_key==='r6_history'?'R6 считает реакции, но не хранит текст комментариев.':'Нет открытых ответов.')}
    </section>`;
  }
  function eventOK(e) {
    return e?.visibility==='public' && validId(e.event_id) && e.app_id===app.app_id &&
      natural(e.at_minute) && e.at_minute<=now;
  }
  function activity() {
    const isReply = dest.tab==='replies';
    const items = checked(list(result.events).filter(e=>eventOK(e) && e.actor_account_id===a.account_id
      && (isReply?['comment','reply']:['repost','quote']).includes(e.kind)),'event_id');
    return items.map(e=>{
      const origin = e.origin;
      const link = source.thread && validId(origin?.post_id) && validId(origin.account_id)
        && origin.app_id===app.app_id && (isReply || origin.post_id===e.origin_post_id);
      return `<article class="pf-card pf-body"><div class="pf-meta">
        ${isReply?'Ответ':e.kind==='quote'?'Цитата':'Репост'} · ${day(e.at_minute)}</div>
        ${e.text?`<p class="pf-copy">${esc(e.text)}</p>`:''}
        ${link?`<a href="${url(origin,{post:origin.post_id})}">${icon('link')} Перейти к источнику</a>`:note('Источник недоступен.')}
      </article>`;
    }).join('');
  }

  if (dest.post_id) return thread();
  if (result.tab!==dest.tab) return unavailable();
  const views = ['posts',...(source.activity?['replies','reposts']:[])];
  if (!views.includes(dest.tab)) views.push(dest.tab);
  let rows;
  if (dest.tab==='posts') {
    const posts = checked(list(result.posts).filter(p=>visiblePost(p,a,now)),'post_id');
    const pinned = !previous && visiblePost(result.pinned,a,now) &&
      result.pinned.post_id===a.pinned_post_id ? result.pinned : null;
    if (pinned && !posts.some(p=>p.post_id===pinned.post_id)) posts.unshift(pinned);
    posts.sort((b,d)=>Number(d.post_id===a.pinned_post_id)-Number(b.post_id===a.pinned_post_id));
    rows = posts.map(p=>postCard(p)).join('');
  } else if (['followers','following'].includes(dest.tab)) {
    rows = checked(list(result.accounts).filter(b=>open(b) && b.app_id===app.app_id
      && b.account_id!==a.account_id),'account_id').map(b=>entry(b)).join('');
  } else rows = activity();
  return `${platforms()}<div class="pf-layout">
    ${hero()}<section class="pf-main"><nav class="pf-tabs" aria-label="Разделы профиля">
      ${views.map(tab=>`<a href="${url(a,{tab})}" data-pf-tab="${tab}"
        ${tab===dest.tab?'aria-current="page"':''}>${tabs[tab]}</a>`).join('')}
    </nav>
    <div class="pf-rows ${dest.tab==='posts' ? video?'pf-video':visual?'pf-gallery':'' : ''}">
      ${rows || note(dest.tab==='posts'?'Пока нет открытых публикаций.':'Нет доступных записей.')}
    </div>${pageNav()}</section>
  </div>`;
}
