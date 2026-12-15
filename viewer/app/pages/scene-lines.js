// The Scene selects up to two verifiable open threads. No mutations and no new endpoint.
import { api } from '../core/api.js';
import { eventsBuf, state } from '../core/store.js';
import { href } from '../core/router.js';
import { addDays, dayKey, esc, shortDate, count, ruDate } from '../core/util.js';
import { avatar, cityName } from '../core/dict.js';
import { icon } from '../ui/icons.js';

const WINDOW = 7;                       // editorial recency, not a simulation deadline
const CANDIDATES = 3;                   // at most 6 dossier GETs for a snapshot
const iso = /^\d{4}-\d{2}-\d{2}$/;
const residentId = v => Number.isInteger(v) && v > 0;
const text = v => typeof v === 'string' && v.trim() !== '';
const order = (a,b) => b.date.localeCompare(a.date) || b.seq - a.seq;
const valid = (d, id, today) => d?.id === id && d.today === today;

export function sceneSignals(w, events) {
  const today = dayKey(w.date), from = addDays(today, -(WINDOW - 1));
  const alive = new Map(w.residents.filter(r => r.alive !== false).map(r => [r.id,r]));
  const promises = new Map(), projects = new Map();
  let pulse=null;
  const fresh = d => iso.test(d) && d >= from && d <= today;
  const append = (m,id,v) => m.has(id) ? m.get(id).push(v) : m.set(id,[v]);
  for (const e of events) {
    if (e.kind !== 'action_resolved' || !fresh(dayKey(e.date))) continue;
    if (Number.isFinite(e.t) && Number.isFinite(w.now_minutes) && e.t > w.now_minutes) continue;
    const id = e.payload?.id ?? e.subject, person = alive.get(id);
    if (!person) continue;
    const actions = Array.isArray(e.payload?.actions) ? e.payload.actions : [];
    for (const a of actions) {
      const p = a?.primitive;
      if (a?.ok !== true || !p) continue;
      const s = { p, date: dayKey(e.date), seq: e.seq || 0 };
      if (text(p.kind) && (!pulse || s.date >= pulse.date)) {
        if (s.date !== pulse?.date) pulse={date:s.date,actors:new Set(),actions:0,posts:0,messages:0};
        pulse.actors.add(id);
        pulse.actions++;
        for (const pair of Array.isArray(a.effects)?a.effects:[]) {
          if (!Array.isArray(pair)) continue;
          if (pair[1]?.type==='post') pulse.posts++;
          if (pair[1]?.type==='message') pulse.messages++;
        }
      }
      if (person.has_promises === true &&
          (p.kind === 'plan' && alive.has(p.to) && text(p.goal) && text(p.next) ||
           p.kind === 'review' && residentId(p.id) && text(p.next))) append(promises,id,s);
      if (person.has_projects === true && (
          p.kind === 'contribute' || (p.kind === 'project_reply' && p.accept === true)) &&
          residentId(p.project)) append(projects,id,s);
    }
  }
  for (const map of [promises,projects]) for (const records of map.values()) records.sort(order);
  const promiseIds = [...promises.keys()].sort((a,b) => order(promises.get(a)[0],promises.get(b)[0]) || a-b).slice(0,CANDIDATES);
  const projectPeople = [...alive.values()].filter(r => r.has_projects === true);
  const projectIds = projectPeople.sort((a,b) => {
    const x=projects.get(a.id)?.[0], y=projects.get(b.id)?.[0];
    return x && y ? order(x,y) || a.id-b.id : Boolean(y)-Boolean(x) || a.id-b.id;
  }).slice(0,CANDIDATES).map(r => r.id);
  return { population:w.residents.length, alive, today, pulse, started:w.now_minutes>0, fresh, promises, promiseIds, projectIds, request: [...new Set([...promiseIds,...projectIds])] };
}

export function chooseSceneLines(s, records) {
  const get = id => {
    const d = records.get(id);
    return valid(d,id,s.today) && d.alive !== false ? d : null;
  };
  const promises = [], projects = new Map();
  for (const id of s.promiseIds) {
    const d = get(id);
    for (const plan of Array.isArray(d?.plans) ? d.plans : []) {
      if (!residentId(plan.id) || !s.alive.has(plan.to) || plan.to === id || !text(plan.goal) || !text(plan.next)) continue;
      // Plan creation has no ID in the event payload. Match the author, recipient and
      // exact text against current active plans. Review has a stable author-scoped ID.
      const proof = s.promises.get(id).find(({p}) => p.kind==='review' ?
        p.id===plan.id && p.next===plan.next : p.to===plan.to && p.goal===plan.goal && p.next===plan.next
      );
      if (proof) promises.push({ kind:'promise', who:id, peer:plan.to, ref:plan.id, title:plan.goal, detail:plan.next, date:proof.date, seq:proof.seq });
    }
  }
  for (const id of s.projectIds) {
    const d = get(id);
    for (const p of Array.isArray(d?.projects) ? d.projects : []) {
      if (p.status !== 'active' || !residentId(p.id) || !s.fresh(p.updated) ||
          !Array.isArray(p.team) || p.team.length !== 2 || !p.team.includes(id) ||
          p.team[0] === p.team[1] || !p.team.every(n=>s.alive.has(n)) || !text(p.title)) continue;
      const line = {
        kind:'project', who:p.team[0], peer:p.team[1], openId:id, ref:p.id, title:p.title, detail:p.brief,
        last:(Array.isArray(p.entries)?p.entries:[]).filter(e=>p.team.includes(e.author)&&text(e.text)&&iso.test(e.date)&&e.date<=p.updated).sort((a,b)=>a.date.localeCompare(b.date)).at(-1), date:p.updated, seq:0
      };
      const before = projects.get(p.id);
      if (!before || order(line,before)<0 || (order(line,before)===0&&line.openId===line.who)) projects.set(line.ref,line);
    }
  }
  return [promises.sort(order)[0], [...projects.values()].sort(order)[0]].filter(Boolean);
}
const keyed = key => 'data-scene-key="'+esc(key)+'"';
const openLink = l => href('overview',{r:l.openId??l.who,params:{scene:l.kind,line:l.ref,owner:l.openId??l.who}});
function card(l,s) {
  const a=s.alive.get(l.who), b=s.alive.get(l.peer), promise=l.kind==='promise';
  const last=l.last;
  const stamp=promise ? 'Запись о плане' : 'Обновлён проект';
  const names=promise ? a.name+' → '+b.name : a.name+' · '+b.name;
  const body=promise ?
    '<span>Следующий шаг в плане</span><p>'+esc(l.detail)+'</p>' :
    last ? '<span>'+esc(s.alive.get(last.author).name)+' · запись от '+esc(shortDate(last.date))+'</span><p>'+esc(last.text)+'</p>' :
    '<span>Черновик пока без записей</span><p>'+esc(l.detail || '')+'</p>';
  return `<article class="scene-read ${l.kind}" aria-label="${promise?'Открытое обещание':'Совместный проект'}: ${esc(l.title)}" data-line="${l.kind}">
    <div class="scene-stamp"><span>${promise?'Открытое обещание':'Совместный проект'}</span><time datetime="${esc(l.date)}" title="${stamp}">${esc(shortDate(l.date))}</time></div>
    <h3>${esc(l.title)}</h3>
    <div class="scene-between" aria-label="${esc(names)}">
      <span aria-hidden="true">${avatar(a.name,32)} <b>${esc(a.name)}</b></span>
      <div aria-hidden="true" class="scene-thread">${icon(promise?'chevR':'link')}</div>
      <span aria-hidden="true">${avatar(b.name,32)} <b>${esc(b.name)}</b></span>
    </div>
    <div class="scene-particular">${body}</div>
    <a href="${esc(openLink(l))}" data-scene-open="${l.openId??l.who}" data-scene-where="${l.kind}" data-scene-line="${l.ref}" ${keyed(l.kind+':'+l.ref)} aria-label="${promise?'Открыть обещание':'Открыть проект'}: ${esc(l.title)}">${promise?'Открыть обещание':'Открыть проект'} ${icon('chevR')}</a>
  </article>`;
}

// These are world snapshot filters, not headlines. A person can match several;
// never add the counts or suggest a new event, outcome or failed promise.
const focusThemes = [
  ['has_strategy','star','К чему стремятся жители?'],
  ['has_plans','clock','Кто строит планы?'],
  ['has_promises','link','Кто дал обещание?'],
  ['has_projects','people','Кто работает вместе?'],
  ['has_drafts','book','Чьи черновики готовы?'],
  ['has_orders','business','У кого есть заказы и договоры?'],
  ['has_councils','world','Кто участвует в сообществах?'],
  ['has_reports','chats','У кого есть новости о знакомых?']
];
function groupsFor(residents) {
  return focusThemes.flatMap(([key,glyph,title])=>{
    // Mirror the destination's status predicate, including completed drafts.
    const rows=residents.filter(r=>r[key] && (r.alive!==false || key==='has_drafts'));
    if (!rows.length) return [];
    const towns=[...new Set(rows.map(r=>r.city).filter(Boolean))];
    const where=towns.length<=2 ? towns.map(cityName).join(' · ') : count(towns.length,'город','города','городов');
    return [{key,glyph,title,detail:[count(rows.length,'житель','жителя','жителей'),where].filter(Boolean).join(' · ')}];
  });
}
function pursuits(groups) {
  return `<section class="life-strip scene-pursuits${groups.length>3?' is-rich':''}" aria-label="Дела жителей">${groups.map(({key,glyph,title,detail})=>
    `<button type="button" data-life="${key}" data-scene-filter="${key}" ${keyed(key)}>
      <i aria-hidden="true">${icon(glyph)}</i><b>${title}</b><span>${esc(detail)}</span>${icon('chevR')}
    </button>`).join('')}</section>`;
}
// A quiet world can be explored immediately. Distinct destinations, real
// information from the snapshot, no clock advance and no extra requests.
function introductions(s) {
  const rows=[...s.alive.values()];
  const professions=new Set(rows.map(r=>r.profession).filter(Boolean)).size;
  const towns=new Set(rows.map(r=>r.city).filter(Boolean)).size;
  const subscribed=rows.filter(r=>r.observed).length;
  const routes=[
    ['planet','world','Выбрать город на планете',towns ? count(towns,'город','города','городов')+' с жителями' : 'Карта мира и города'],
    ['people','people','Выбрать, за кем следить',subscribed ? 'Под наблюдением: '+count(subscribed,'житель','жителя','жителей') :
      professions ? count(professions,'профессия','профессии','профессий')+' в каталоге жителей' : 'Досье, характер и связи жителей'],
    ['stats','stats','Сравнить условия жизни','Возраст, доходы и настроение жителей']
  ];
  return `<nav class="scene-trails" aria-label="Знакомство с миром">${routes.map(([key,glyph,title,detail])=>{
    const inner=`<i aria-hidden="true">${icon(glyph)}</i><b>${title}</b><span>${esc(detail)}</span>${icon('chevR')}`;
    return key==='people' ? `<button type="button" data-scene-filter="alive" ${keyed(key)}>${inner}</button>` :
      `<a href="${href(key)}" ${keyed(key)}>${inner}</a>`;
  }).join('')}</nav>`;
}

// The log is bounded. Describe only the newest *dated batch we can see*,
// not an exhaustive daily total. Do not expose private text or infer motives.
function journal(pulse) {
  if (!pulse) return '';
  const parts=[count(pulse.actors.size,'житель','жителя','жителей')];
  if (pulse.posts) parts.push(count(pulse.posts,'пост','поста','постов'));
  if (pulse.messages) parts.push(count(pulse.messages,'сообщение','сообщения','сообщений'));
  if (parts.length===1) parts.push(count(pulse.actions,'действие','действия','действий'));
  return `<button type="button" class="scene-pulse" data-scene-feed="live" ${keyed('live')}>
    ${icon('exchange')}<span>Из журнала за ${esc(ruDate(pulse.date))}</span><b>${parts.join(' · ')}</b>
    <em>Живая лента ${icon('chevR')}</em></button>`;
}

function layer(s, records, loading, stale, groups) {
  const lines=stale?[]:chooseSceneLines(s,records);
  const bad=stale||s.request.some(id=>records.has(id)&&!valid(records.get(id),id,s.today));
  const quiet=!groups.length && !lines.length && !loading && !bad && s.alive.size>0;
  const note=lines.length ? 'Открытые дела из записей за неделю мира' :
    quiet ? (s.pulse ? '' : s.started ? 'Можно изучить города и жителей или открыть журнал.' : 'Чтобы увидеть решения жителей, нажмите «+1 день».') :
    groups.length ? 'Выберите тему, чтобы увидеть всех участников.' : '';
  const notice=!lines.length&&(loading||bad||(!groups.length&&!s.alive.size));
  return `<section class="scene-curation" aria-labelledby="scene-now">
    <div class="scene-curation-head">
      <h2 id="scene-now">${quiet?(s.pulse||s.started?'Мир сегодня':'Знакомство с миром'):'За чем следить'}</h2>${note?`<p>${note}</p>`:''}
    </div>
    ${stale?'':journal(s.pulse)}
    ${lines.length?`<div class="scene-grid ${lines.length===1?'solo':''}">${lines.map(l=>card(l,s)).join('')}</div>`:''}
    ${notice?`<div class="scene-calm" role="status"><i aria-hidden="true"></i>
      <div><h3>${loading?'Ищем продолжения':bad?'Не удалось сверить детали':s.population?'Нет живых жителей':'В мире пока нет жителей'}</h3>
      <p>${loading?'Сверяем недавние записи с досье жителей.':bad?'Откройте архив. Неподтверждённые дела здесь не показываются.':'Здесь появятся планы и совместные дела жителей.'}</p></div>
    </div>`:''}
    ${quiet?introductions(s):groups.length?pursuits(groups):''}
    <nav aria-label="К остальному миру" class="scene-outs">
      ${!quiet && s.alive.size?`<button class="btn ghost" type="button" data-scene-filter="alive" ${keyed('people')}>${icon('people')} Жители</button>`:''}
      ${!quiet?`<a class="btn ghost" href="${href('planet')}" ${keyed('planet')}>${icon('world')} Планета</a>`:''}
      ${quiet?`<a class="btn ghost" href="${href('social')}" ${keyed('social')}>${icon('social')} Соцсеть</a>`:''}
      <button class="btn ghost" type="button" data-scene-feed="news" ${keyed('archive')}>${icon('news')} Архив новостей</button>
    </nav>
  </section>`;
}

export function mountSceneLines(root) {
  let snap=null, groups=[], stale=false, token='', records=new Map(), pending=new Set(), html='', disposed=false;
  const refresh=() => {
    if (disposed || !snap || !root.isConnected) return;
    const s=sceneSignals(snap,eventsBuf.list);
    const budget=Math.max(0,CANDIDATES*2 - pending.size - records.size);
    const queue=state.run.active||stale?[]:s.request.filter(id=>!records.has(id)&&!pending.has(id)).slice(0,budget);
    const loading=!stale&&(pending.size>0 || queue.length>0);
    const next=layer(s,records,loading,stale,groups);
    if (next!==html) {
      const focused=root.contains(document.activeElement)?document.activeElement.dataset.sceneKey:null;
      root.innerHTML=next; html=next;
      if (focused) focus(focused);
    }
    if (state.run.active) return;
    for (const id of queue) {
      pending.add(id);
      const current=records;
      api.resident(id).then(d=>{
        if (disposed || current!==records) return;
        // Keep only fields needed to establish/open the scene card. The rest is dossier-only.
        records.set(id,valid(d,id,s.today)?{id:d.id,today:d.today,alive:d.alive,plans:d.plans,projects:d.projects}:null);
      },()=>{
        if (!disposed && current===records) records.set(id,null);
      }).finally(()=>{
        if (disposed || current!==records) return;
        pending.delete(id);
        refresh();
      });
    }
  };
  function focus(key){
    const b=root.querySelector('[data-scene-key="'+CSS.escape(key)+'"]') ||
      root.querySelector('[data-scene-key="people"],[data-scene-key="archive"]');
    b?.focus({preventScroll:true});
  }
  return {
    set(w,{error=false}={}) {
      stale=Boolean(error);
      const stamp=w ? `${w.seed}:${w.date}:${w.digest??w.now_minutes}` : '';
      if (token!==stamp) { token=stamp; records=new Map(); pending=new Set(); }
      snap=w;
      groups=w&&!stale ? groupsFor(w.residents) : [];
      refresh();
    },
    refresh,
    focus,
    destroy(){disposed=true;records.clear();pending.clear();},
  };
}

