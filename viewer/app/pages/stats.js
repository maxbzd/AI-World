// The world at a date. Data are the game's actual aggregates, not a historical series.
import { esc, nf, nd, pct, uahc, clamp, ruDate, count, ls } from '../core/util.js';
import { R } from '../core/store.js';
import { cityName, countryName, distName, archName, langName, BODY } from '../core/dict.js';
import { errorBox, skeletonBlock, createPage } from '../ui/kit.js';
import { href } from '../core/router.js';

const SCREENS = [
  ['people','Население','Кто живёт в мире'],
  ['places','География','Где живут жители'],
  ['money','Экономика','Работа и капитал'],
  ['family','Семья','Из чего складываются семьи'],
  ['body','Самочувствие','Как себя чувствуют жители'],
  ['talk','Общение','Языки и общение'],
];
// Engraved marks identify the six topics without adding new instructions or decorative assets.
const MARK = {
  people:'M22 53v-7a8 8 0 0 1 8-8h4a8 8 0 0 1 8 8v7M13 51v-4a6 6 0 0 1 5-6m33 10v-4a6 6 0 0 0-5-6M27 27a5 5 0 1 0 10 0 5 5 0 1 0-10 0m-15 8a4 4 0 1 0 8 0 4 4 0 1 0-8 0m32 0a4 4 0 1 0 8 0 4 4 0 1 0-8 0',
  places:'M11 32h42M32 11v42m-16-32c9 4 23 4 32 0m-32 22c9-4 23-4 32 0M32 11a13 21 0 1 1 0 42 13 21 0 1 1 0-42m0 0a21 21 0 1 1 0 42 21 21 0 1 1 0-42',
  money:'M13 22h38M13 42h38m-32-7V18m13 14V13m13 22V19m-26 30v-5m13 8v-9m13 5v-5',
  family:'M29 26a10 10 0 1 0-20 0c0 12 20 23 23 25 3-2 23-13 23-25a10 10 0 1 0-20 0M24 35h16',
  body:'M9 34h14l4-13 8 23 5-10h15',
  talk:'M11 19h33v21H26l-8 7v-7h-7zm38 9h4v21h-6v5l-6-5H28v-4m-9-18h16m-16 6h11',
};
const seal = k => `<div class="cs-seal" aria-hidden="true"><svg viewBox="0 0 104 104" focusable="false"><circle cx="52" cy="52" r="50" fill="none"/><circle cx="52" cy="52" r="36" fill="none" stroke-dasharray="1 3"/><path d="${MARK[k]}" transform="translate(20 20)" fill="none" stroke-linecap="round" stroke-linejoin="round"/></svg></div>`;
const peopleCount = n => count(n,'человек','человека','человек');
const AGE = ['0–17','18–29','30–44','45–59','60–74','75+'];
const LOVE = [['single','Не в отношениях'],['dating','В отношениях'],['married','В браке'],['divorced','В разводе'],['widowed','Вдовы и вдовцы']];
const fmt = (v,f=nf) => Number.isFinite(v) ? f(v) : '—';
const metric = (v,l) => `<div><dt>${esc(l)}</dt><dd>${esc(v)}</dd></div>`;
const number = (v,l) => metric(fmt(v),l);
const money = (v,l) => metric(fmt(v,uahc),l);
const metrics = (...entries) => `<dl class="cs-metrics">${entries.join('')}</dl>`;
const section = (title,body,sub='',str='') => `<section class="cs-section ${str}"><h3>${esc(title)}</h3>${sub ? `<p class="cs-note">${esc(sub)}</p>`:''}${body}</section>`;
const link = (page,label) => `<a class="btn sm cs-link" href="${href(page)}">${esc(label)} <svg viewBox="0 0 16 16" width="14" height="14" aria-hidden="true" focusable="false"><path fill="none" stroke="currentColor" stroke-linecap="round" stroke-linejoin="round" stroke-width="1.5" d="M3 8h9m-4-4 4 4-4 4"/></svg></a>`;
const empty = (text='Для этой выборки пока нет записей.') => `<p class="cs-empty">${esc(text)}</p>`;
const method = (title,plain) => `<details class="cs-explain"><summary>${esc(title)}</summary><p>${esc(plain)}</p></details>`;
const entries = (obj,label=k=>k) => Object.entries(obj||{}).filter(([,n])=>Number.isFinite(n)).sort((a,b)=>b[1]-a[1]).map(([k,n])=>[label(k),n]);
function shareBar(rows, limit=100) {
  return `<div class="cs-strip" aria-hidden="true">${rows.map(([_,x],i)=>x>0?`<i class="cs-color-${i%6}" style="--w:${clamp(x/limit,0,1)*100}%"></i>`:'').join('')}</div>`;
}
function bars(rows,{denom=null,scale=null,tone='gold',compact=8,categorical=false,fmtLabel=n=>nf(n)}={}) {
  if (!rows.length) return empty();
  const maximum = Number.isFinite(scale) && scale>0 ? scale : Math.max(1,...rows.map(([,n])=>n));
  const one = ([label,n],i)=>`<li${categorical?' class="cs-color-'+i%6+'"':''}><span>${esc(label)}</span><i class="cs-bar-bg" aria-hidden="true"><i style="--w:${clamp(n/maximum,0,1)*100}%"></i></i>
    <b>${esc(fmtLabel(n))}</b>${Number.isFinite(denom)&&denom>0 ? `<small>${pct(n/denom,1)}</small>` : ''}</li>`;
  const list = a=>`<ol class="cs-bars ${tone}" data-share="${Boolean(denom)}">${a.map(one).join('')}</ol>`;
  return list(rows.slice(0,compact)) + (rows.length>compact ?
    `<details class="cs-explain cs-rest"><summary>Ещё ${rows.length-compact}</summary>${list(rows.slice(compact))}</details>`:'');
}
function about(s,k) {
  const p=s.population||{}, w=s.wealth||{}, inc=s.income||{}, l=s.love||{}, m=s.migration||{}, so=s.social||{}, wb=s.wellbeing||{};
  const n=p.alive, total=Number.isFinite(p.dead)&&Number.isFinite(n)?p.dead+n:null, cityKeys=entries(p.by_city,cityName);
  if (k==='people') return {label:'Живых жителей',value:fmt(n),facts:[
       Number.isFinite(total)?`${peopleCount(total)} в истории мира`:'',Number.isFinite(n)&&n>0&&Number.isFinite(p.mean_age)?`Средний возраст ${nd(p.mean_age,1)}`:''],
       note:'Группы по возрасту и полу учитывают только живых. Полная численность включает умерших.',cta:link('people','Каталог жителей')};
  if (k==='places') return {label:'Города с жителями',value:fmt(p.by_city?cityKeys.length:null),facts:[
    cityKeys[0] ? `${esc(cityKeys[0][0])} · ${peopleCount(cityKeys[0][1])}`:'', Number.isFinite(m.abroad)?`${peopleCount(m.abroad)} не в домашнем городе`:''],
    note:'Место проживания не равно гражданству. «Не в домашнем городе» не означает выезд за границу.',cta:link('planet','Открыть планету')};
  if (k==='money') return {label:'Медианный капитал',value:n?fmt(w.median_uah,uahc):'—',facts:[
    Number.isFinite(inc.workers)?`${count(inc.workers,'житель','жителя','жителей')} 18–64 лет`:'', Number.isFinite(s.usd_rate)?`Курс в игре ${nd(s.usd_rate,2)} ₴/$`:''],
    note:'Капитал включает активы, зарплата относится к работе. Медиана показывает центр распределения, а не общий капитал.',cta:link('rankings','Сравнить жителей')};
  if (k==='family') return {label:'Пары сейчас',value:fmt(l.couples),facts:[Number.isFinite(l.children)?`${count(l.children,'ребёнок','ребёнка','детей')} до 18 лет`:'',Number.isFinite(l.expecting)?`${nf(l.expecting)} ожидают ребёнка`:''],
    note:'Число нынешних пар и число событий в истории — разные показатели.',cta:link('news','Открыть новости')};
  if (k==='body') return {label:'Среднее настроение',value:n?fmt(wb.mood,x=>nd(x,0))+' / 100':'—',facts:[Number.isFinite(n)?`В выборке: ${peopleCount(n)}`:''],
    note:'Здесь средние значения по живым, а не оценка конкретного человека.',cta:link('people','Найти жителя')};
  return {label:'Сообщения',value:fmt(so.messages_total),facts:[Number.isFinite(so.posts_total)?`${count(so.posts_total,'публикация','публикации','публикаций')}`:'',s.languages?`${count(Object.keys(s.languages).length,'язык','языка','языков')} с уровнем от 50%`:''],
    note:'Счётчики суммируются у живущих. Один человек может знать несколько языков.',cta:link('social','Открыть соцсеть')};
}
function body(s,k) {
  const p=s.population||{}, w=s.wealth||{}, inc=s.income||{}, b=s.business||{}, l=s.love, m=s.migration||{}, so=s.social||{}, wb=s.wellbeing||{};
  const n=p.alive;
  if (k==='people') {
    const sex = entries(p.by_sex,q=>({Female:'Женщины',female:'Женщины',Male:'Мужчины',male:'Мужчины'})[q]||q);
    const age = AGE.map(k=>[k,p.by_age?.[k]||0]);
    const high = Math.max(1,...age.map(([,v])=>v));
    const shape = n ? `<ol class="cs-age">${age.map(([a,v])=>`<li><b>${fmt(v)}</b><div><i style="--v:${clamp(v/high,0,1)*100}%"></i></div><span>${a}</span></li>`).join('')}</ol>` : empty('Нет жителей в выборке.');
    return section('Возраст',shape,'Число живых по возрастным группам.','cs-wide') +
      section('Состав',n?shareBar(sex,n)+bars(sex,{denom:n,scale:n,tone:'blue',categorical:true}):empty(),'Доля от живого населения.') +
      section('Всего в мире',metrics(number(p.alive,'живых'),number(p.dead,'умерших'),metric(n?fmt(p.mean_age,v=>nd(v,1)):'—','средний возраст живых')),'Данные по умершим не входят в график возраста.');
  }
  if (k==='places') return section('Города',bars(entries(p.by_city,cityName),{denom:n,scale:n,tone:'gold'}),'Доля живых жителей по текущему месту.') +
    section('Страны проживания',bars(entries(p.by_country,countryName),{denom:n,scale:n,tone:'blue'}),'Где находятся жители, независимо от паспорта.') +
    section('Гражданство',bars(entries(p.by_citizenship,countryName),{denom:n,scale:n,tone:'plum'}),'По стране гражданства, а не по месту проживания.') +
    section('Районы',bars(entries(p.by_district,distName),{denom:n,scale:n,tone:'green'}),'Учитываются названия районов из мира.') +
    section('Поездки и переезды',metrics(number(m.abroad,'не в домашнем городе'),number(m.with_permit,'с ВНЖ'),number(m.foreign_citizens,'гражданство не Украины'),number(m.trips_total,'поездок'),number(m.moves_total,'переездов'),number(m.deportations,'депортаций')),'Накопленные счётчики поездок относятся к живущим.','cs-wide');
  if (k==='money') {
    const axis=[w.p10_uah,w.median_uah,w.mean_uah,w.p90_uah];
    const lo = Math.min(0,...axis.filter(Number.isFinite)), hi=Math.max(1,...axis.filter(Number.isFinite));
    const x=v=>clamp((v-lo)/(hi-lo),0,1)*100;
    const range=n&&axis.every(Number.isFinite)?`<div class="cs-axis" aria-hidden="true"><span> ${esc(uahc(lo))}</span><div>
      <i style="--lo:${x(axis[0])}%;--width:${Math.max(0,x(axis[3])-x(axis[0]))}%"></i>
      <b style="--x:${x(axis[1])}%"></b><em style="--x:${x(axis[2])}%"></em></div><span>${esc(uahc(hi))}</span></div>`:'';
    const decile = Number.isFinite(n) && n>0 ? Math.max(1,Math.floor(n/10)) : null;
    // The engine uses max(total, 1) for shares and returns a placeholder Gini at non-positive wealth.
    const concentration = n>0 && w.total_uah>=1;
    const validGini = n>1 && w.total_uah>0;
    return section('Распределение капитала',range+metrics(
      metric(n?fmt(w.p10_uah,uahc):'—','граница нижних 10%'),
      metric(n?fmt(w.median_uah,uahc):'—','медиана · центр выборки'),
      metric(n?fmt(w.mean_uah,uahc):'—','средний капитал'),
      metric(n?fmt(w.p90_uah,uahc):'—','граница верхних 10%')
    )+method('Как читать шкалу','Подсвеченный отрезок между границами нижних и верхних 10%. Светлая метка показывает медиану, золотая — среднее. Это сравнение распределения, а не изменение по дням.'),'Наличные и вклады, оценки жилья и бизнеса за вычетом кредитов. В гривнах.','cs-wide') +
    section('Кому принадлежит капитал',metrics(
      money(w.total_uah,'весь капитал'),metric(validGini?fmt(w.gini,v=>nd(v,2)):'—','индекс Джини'),
      metric(concentration?fmt(w.top1_share,v=>pct(v,0)):'—','доля самого богатого'),
      metric(concentration?fmt(w.top10pct_share,v=>pct(v,0)):'—',decile===1?'верхняя группа: 1 житель':decile?'верхняя группа: '+nf(decile)+' чел.':'верхняя группа'),
      number(w.in_debt,'с отрицательными наличными')
    ),concentration?'В верхней группе 10% выборки с округлением вниз, но не менее одного человека.':'Для долей нужен общий капитал не ниже 1 гривны.') +
    section('Работа и зарплаты',metrics(
      metric(n?fmt(inc.median_wage_uah,uahc):'—','медианная зарплата'),metric(n?fmt(inc.p90_wage_uah,uahc):'—','граница верхних 10% зарплат'),
      number(inc.workers,'жителей 18–64 лет'),metric(inc.workers?fmt(inc.jobless_share,v=>pct(v,1)):'—','без работы в этой группе')
    ),'Зарплаты рассчитаны по всем живым, включая нулевые. Без работы: нет профессии и работодателя.') +
    section('Бизнес',metrics(number(b.open,'открыто'),number(b.closed,'закрыто'),number(b.staff,'сотрудников'),money(b.total_value_uah,'стоимость открытых'))+bars(entries(b.by_archetype,archName),{tone:'gold'}),'Распределение по отраслям учитывает открытые компании.','cs-wide');
  }
  if (k==='family') {
    if (!l) return section('Семьи',empty(),'','cs-wide');
    const status=LOVE.map(([k,label])=>[label,l[k]]).filter(([,v])=>Number.isFinite(v));
    const sum=status.reduce((n,[,x])=>n+x,0);
    const news=R.news.error?null:R.news.value?.items;
    const births=Array.isArray(news)?news.filter(x=>x.kind==='family' && x.icon==='👶').length:null;
    const generations=Number.isFinite(n)&&Number.isFinite(l.children)?[['Дети до 18',l.children],['Взрослые',Math.max(0,n-l.children)]]:[];
    return section('Семейное положение',sum?shareBar(status,sum)+bars(status,{denom:sum,scale:sum,tone:'plum',categorical:true}):empty(),'Включены жители с перечисленными статусами, одиночки учитываются с 18 лет.') +
    section('Дети и новые семьи',(n&&generations.length?shareBar(generations,n)+bars(generations,{denom:n,scale:n,tone:'plum',categorical:true}):'')+
      metrics(number(l.expecting,'ожидают ребёнка'),number(l.married,'в браке'),number(births,'рождений в полученной сводке'))+
      method('Как считаются рождения','Это только события в последней полученной сводке. Прочерк означает, что сводка ещё не получена.'),'Доля детей и взрослых среди всех живых.') +
    section('Состояние и накопленные события',metrics(number(l.couples,'пар сейчас'),number(l.marriages_total,'браков заключено'),number(l.breakups_total,'расставаний'),number(l.intimacy_total,'случаев близости')),'Счётчики событий, не прогноз.','cs-wide');
  }
  if (k==='body') return section('Оценки состояния',n?bars(BODY.filter(([k])=>Number.isFinite(wb[k])).map(([k,l])=>[l,wb[k]]),{scale:100,tone:'green',fmtLabel:v=>nd(v,1)+' / 100'}):empty('Нет живых жителей для расчёта средних.'),'Одна шкала 0–100 для сравнения показателей.','cs-wide') +
    section('Размер выборки',metrics(number(n,'живых жителей')),'Средние не означают, что любой отдельный житель чувствует себя так же.','cs-wide');
  return section('Итоги общения',metrics(number(so.followers_total,'подписчиков суммарно'),number(so.posts_total,'публикаций'),number(so.likes_total,'отметок «нравится»'),number(so.messages_total,'сообщений')),'Суммы по живущим. Подписчики не обязательно уникальны.') +
    section('Языки',bars(entries(s.languages,langName),{scale:n,tone:'blue'}),'Уровень владения не ниже 50%. Один человек может знать несколько языков.');
}

export default function mount(host) {
  const p=createPage(host);
  if (!document.getElementById('census-style')) {
    const link=document.createElement('link');
    link.id='census-style';link.rel='stylesheet';link.href=new URL('../css/census.css',import.meta.url);
    document.head.append(link);
  }
  let category=ls.get('census-view','people'), entered=false, returningRetry=false;
  const accordionKey = el => el.closest('.cs-section')?.querySelector('h3')?.textContent + '/' + el.querySelector('summary')?.textContent;
  const heading = (date, caption) => `<header class="cs-head">
    <div><span>СВОДКА МИРА${date?' / '+esc(ruDate(date)):''}</span><h1>Статистика мира</h1></div><p>${caption}</p>
  </header>`;
  const scrollView = host.closest('#view');
  if (!SCREENS.some(x=>x[0]===category)) category='people';
  function render() {
    const s=R.stats.value;
    const focused=host.querySelector(':focus');
    const tab=focused?.dataset.csTab;
    const detailsKey=focused?.matches('summary')?accordionKey(focused.parentElement):null;
    if (focused?.matches('[data-retry="stats"]')) returningRetry=true;
    const ctaFocused=focused?.matches('.cs-link');
    if (!s) {
      host.innerHTML=`<div class="page census">${heading(null,R.stats.error?'Данные пока недоступны.':'Запрашиваем снимок мира…')}${R.stats.error?'<div role="status">'+errorBox(R.stats,'статистику')+'</div>':skeletonBlock(250)}</div>`;
      if (returningRetry && R.stats.error && document.activeElement===document.body) {
        host.querySelector('[data-retry="stats"]')?.focus({preventScroll:true}); returningRetry=false;
      }
      return;
    }
    const keep=new Set([...host.querySelectorAll('details[open]')].map(accordionKey));
    const index=Math.max(0,SCREENS.findIndex(x=>x[0]===category)), ctr=about(s,category);
    host.innerHTML=`<div class="page census">
      ${heading(s.date,'Расселение, экономика и жизнь людей <b>на дату снимка</b>.')}
      ${R.stats.error?`<div class="cs-stale" role="status">Показываем последний полученный снимок. <button class="btn sm" data-retry="stats">Повторить запрос</button></div>`:''}
      <nav class="cs-tabs" role="tablist" aria-label="Разделы статистики">${SCREENS.map(([k,t])=>`<button class="btn sm" type="button" role="tab" id="cs-tab-${k}" aria-controls="cs-panel" aria-selected="${k===category}" tabindex="${k===category?0:-1}" data-cs-tab="${k}">${t}</button>`).join('')}</nav>
      <div id="cs-panel" class="${entered?'cs-enter':''}" role="tabpanel" aria-labelledby="cs-tab-${category}">
        <article class="cs-cover ${category}">
          ${seal(category)}<div class="cs-main-value"><div><small>${String(index+1).padStart(2,'0')} / ${SCREENS.length}</small><span>${esc(ctr.label)}</span></div><b>${esc(ctr.value)}</b></div>
          <div class="cs-context"><h2>${SCREENS[index][2]}</h2><p>${esc(ctr.note)}</p><div>${ctr.facts.filter(Boolean).map(x=>`<span>${x}</span>`).join('')}</div></div>
          <div class="cs-rule-actions">${ctr.cta}</div>
        </article>
        <div class="cs-grid">${body(s,category)}</div>
      </div></div>`;
    entered=false;
    for (const x of host.querySelectorAll('details')) {
      if (keep.has(accordionKey(x))) x.open=true;
      if (detailsKey && detailsKey===accordionKey(x)) x.querySelector('summary')?.focus({preventScroll:true});
    }
    if (ctaFocused) host.querySelector('.cs-link')?.focus({preventScroll:true});
    if (returningRetry) {
      if (document.activeElement===document.body) host.querySelector('[data-retry="stats"],[role=tab][aria-selected=true]')?.focus({preventScroll:true});
      returningRetry=false;
    }
    if (tab) host.querySelector('[data-cs-tab="'+tab+'"]')?.focus({preventScroll:true});
  }
  p.on(host,'click',e=>{
    const val=e.target.closest('[data-cs-tab]')?.dataset.csTab;
    if (!val || val===category) return;
    category=val;ls.set('census-view',category);entered=true;
    render();
    if (scrollView) scrollView.scrollTop=0;
    host.querySelector('[data-cs-tab="'+category+'"]')?.focus({preventScroll:true});
  });
  p.on(host,'keydown',e=>{
    const a=e.target.closest('[data-cs-tab]');if(!a||!['Home','End','ArrowLeft','ArrowRight'].includes(e.key))return;
    const group=[...host.querySelectorAll('[data-cs-tab]')],i=group.indexOf(a),n=group.length;
    const j={Home:0,End:n-1,ArrowLeft:(i+n-1)%n,ArrowRight:(i+1)%n}[e.key];
    e.preventDefault();group[j]?.focus();
  });
  p.watch([R.stats,R.news],render);
  R.stats.ensure();R.news.ensure();
  return p;
}

