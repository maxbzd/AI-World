import { esc, ruDate, uah } from '../core/util.js';
import { icon } from './icons.js';
import { api, errText } from '../core/api.js';
import { runWorld, setAuto } from '../core/live.js';
import { toast } from './toast.js';

const categories = [
  ['Учёба','stats','book course video mentor practice conference'],
  ['Люди','people','invite message date party'],
  ['Отдых и дом','social','walk sleep sport games series chores phone'],
  ['Работа','business','job extra raise'],
];
const round = v => v.toLocaleString('ru',{maximumFractionDigits:2});
const delta = v => Math.abs(v)<0.005 ? '' : `<strong class="${v>0?'turn-up':'turn-down'}">${v>0?'+':''}${round(v)}</strong>`;
const resultText = note => {
  const messages = {
    'has no job to take extra work in':'Сейчас нет работы, где можно взять дополнительную смену.',
    'has no job to ask a raise in':'Чтобы просить прибавку, нужно устроиться на работу.',
    'only found offers no better than the current job':'Лучших предложений пока нет.',
    'looked for a job, nothing came of it':'В этот раз поиск работы не дал результата.',
    'no jobs open to this resident':'Нет подходящих вакансий.',
    'the boss said no':'Руководитель отказал в прибавке.',
    'too soon: less than six months in this job':'На этой работе пока не прошло полгода.',
    'had a raise less than nine months ago':'После последней прибавки прошло меньше девяти месяцев.',
    'already paid at the top of the scale for this work':'Зарплата уже на верхней границе для этой работы.',
    'has already sent too many messages today':'На сегодня лимит сообщений исчерпан.',
    'there is no such person to message':'Собеседник недоступен.',
  };
  return Object.hasOwn(messages,note) ? messages[note] : note
    .replace(/^worked extra, earned (.+) UAH$/, 'За подработку получено $1 ₴.')
    .replace(/^got a raise: (.+) -> (.+) UAH a month .+$/, 'Зарплата выросла с $1 до $2 ₴ в месяц в ценах 2019 года.')
    .replace(/^found a job: (.+) at (.+) UAH.month$/, 'Новая работа · $1 · $2 ₴ в месяц')
    .replace(/^already in a relationship with (.+)$/, 'Уже есть отношения с $1.')
    .replace(/^(.+) is already in a relationship$/, '$1 уже в отношениях.')
    .replace(/^(.+) is not here to meet$/, '$1 сейчас в другом городе.')
    .replace(/^(.+) does not like them enough$/, 'Пока не хватает взаимной симпатии.')
    .replace(/^(.+) said yes: they are together now$/, 'Теперь в паре с $1.')
    .replace(/^(.+) politely declined$/, '$1 не хочет начинать отношения.')
    .replace(/^just said almost the same to (.+): .+$/, 'В переписке с $1 уже было похожее сообщение.')
    .replace(/^has already written to (.+) several times today.+$/, 'Стоит дождаться ответа от $1.')
    .replace(/^wrote to (.+?): "(.+)"$/, 'Отправлено · $1 · «$2»');
};
const dateTime = text => ruDate(text.slice(0,10))+' · '+text.slice(11);
const hints = {
  book:'Четыре главы. Книга из библиотеки может оказаться сложной или дать сомнительный совет.',
  course:'Шесть уроков. Цена указана за урок. При действующей подписке занятия бесплатны.',
  practice:'Проверить знания в деле. Без обратной связи можно закрепить ошибку.',
  mentor:'Наставник помогает обнаружить ошибку. На результат влияют силы и подготовка.',
  conference:'Послушать доклады и пообщаться с коллегами.',
  video:'Одна лекция. Эффект зависит от качества материала и внимания.',
  invite:'Второй человек сам решит, согласиться ли на встречу. Время появится в обоих календарях.',
  message:'Собеседник получит сообщение в игре и сможет ответить.',
  date:'Нужны взаимная симпатия и согласие. Решение остаётся за обоими.',
  party:'Шанс познакомиться и развеяться. На следующий день останется меньше сил.',
  extra:'Нужна работа. Дополнительный доход потребует сил.',
  raise:'Результат зависит от стажа, навыков переговоров и настроения.',
};
const meter = (label,n,color) => `<div class="turn-meter"><span>${label}</span><b>${round(n)}</b><i><i style="width:${Math.min(100,Math.max(0,n))}%;background:var(--${color})"></i></i></div>`;
const options = (items,selected) => items.map(x=>`<option value="${esc(String(x.id))}" ${x.id===selected?'selected':''}>${esc(x.name||x.label)}</option>`).join('');
function track(p,key){
  const {name,level,state:s,loss}=p.skills.find(x=>x.id===key);
  const courses={...s.paused,[s.last_format]:[s.source,s.part,s.last_title]};
  const inProgress=Object.entries(courses).filter(([,x])=>x[1]>0).map(([k,[,part,title]])=>
    `<button class="turn-resume" data-turn="resume" data-first="${esc(k)}">${icon('play')} ${esc(title)} · ${k==='book'?'глава':'урок'} ${part+1} из ${k==='book'?4:6}</button>`).join('');
  return `<div class="turn-track"><div class="turn-line"><b>${esc(name)}</b><span>${round(s.minutes/60)} ч · опыт <b>${round(level)}</b> / 100</span></div>
    <div class="turn-grid">${meter('Теория',s.theory,'info')}${meter('Практика',s.practice,'pos')}${meter('Заблуждения',s.error,'neg')}</div>
    ${inProgress}
    ${loss>0.01?`<p>Без практики потеряно ${round(loss)} опыта с последнего занятия</p>`:''}
    ${s.minutes>0?`<p>Попыток на практике · ${s.attempts} &nbsp; Реальных задач · ${s.cases||0}</p>`:''}
    ${s.minutes===0?'<p>Занятий пока не было. Здесь учитывается опыт с начала наблюдения.</p>':''}
  </div>`;
}
function forecast(p,skill,act,cash,saving){
  if(!skill.forecast?.[act.id] || typeof skill.forecast[act.id].gain!=='number')return '';
  const chance=p=>p>.99?'&gt;99%':p<.01?'&lt;1%':Math.round(100*p)+'%';
  const names={book:'Книга',course:'Курс',video:'Лекция',mentor:'Наставник',practice:'Практика',conference:'Конференция'};
  const rows=p.activities.filter(a=>a.learn).map(a=>{
    const {probability,gain}=skill.forecast[a.id];
    const pct=Math.round(100*probability);
    const costly=a.cost>0&&a.cost>cash;
    return `<button type="button" data-turn="format" data-first="${a.id}" aria-pressed="${act.id===a.id}" ${saving?'disabled':''}>
      <span>${names[a.id]}</span><strong>${chance(probability)}</strong>
      <i><i style="width:${pct}%"></i></i>
      <small>Опыт ≈ ${gain>=0.005?'+':''}${round(Math.abs(gain)<.005?0:gain)}</small>
      <small class="${costly?'turn-warn':''}">${a.minutes} мин · ${a.cost?uah(a.cost):'бесплатно'}${costly?' · не хватает денег':''}</small>
    </button>`;
  }).join('');
  return `<details class="lab" data-keep="forecast">
    <summary><span>AI World Lab</span> Шанс прогресса <b>${chance(skill.forecast[act.id].probability)}</b></summary>
    <p>Сравните занятия по навыку «${esc(skill.name)}». Выберите карточку, чтобы поменять формат хода.</p>
    <div class="lab-choices">${rows}</div>
    <p>Процент показывает шанс получить больше 0,01 опыта. Ниже — среднее изменение опыта с учётом возможных потерь. Оба прогноза приблизительные и зависят от состояния жителя.</p>
    <div class="lab-mode">
      <span>Помогать жителю выбирать формат</span>
      <button type="button" role="switch" aria-label="Помогать жителю выбирать формат" aria-checked="${p.study_model}" data-turn="model" ${saving?'disabled':''}>${p.study_model?'Вкл':'Выкл'}</button>
    </div>
    <p>Эксперимент. В свободное время житель иногда сменит формат, если оба прогноза заметно лучше. Тема та же, занятие не дольше и не дороже. Ваш ход не изменится.</p>
  </details>`;
}
function journal(p,activity){
  const records=p.history.map(({event:e,date})=>`<li><div class="turn-line"><b>${esc(activity(e.activity))} ${delta(e.change)}</b><small>${ruDate(date)} · ${e.minutes} мин</small></div>${esc(e.note)}</li>`);
  const bonds=p.contacts.filter(x=>x.bond).map(({name,bond:b})=>`<li><b>${esc(name)}</b> · встреч ${b.meetings}<p>Доверие ${round(b.trust)} · симпатия ${round(b.affection)} · уважение ${round(b.respect)} · обида ${round(b.hurt)}</p></li>`);
  const years=Object.entries(p.years).reverse().slice(0,10);
  return `<div class="turn-log"><h4>Последние события</h4>${records.length?`<ol>${records.slice(0,4).join('')}</ol>`:'<p>После первого хода здесь появится история решений.</p>'}
    ${records.length>4?`<details data-keep="history"><summary>Ещё ${records.length-4} событий</summary><ol>${records.slice(4).join('')}</ol></details>`:''}
    ${p.days.length?`<details data-keep="days"><summary>Будни за неделю</summary>${p.days.map(([date,label])=>`<div class="turn-line"><small>${ruDate(date)}</small>${esc(label)}</div>`).join('')}</details>`:''}
    ${bonds.length?`<details data-keep="bonds"><summary>Отношения · ${bonds.length}</summary><ol>${bonds.join('')}</ol></details>`:''}
    ${years.length?`<details data-keep="years"><summary>Как менялся характер</summary>${years.map(([year,[stress,company,warmth,drive]])=>`<p>${year} · нагрузка ${round(stress)} · нехватка общения ${round(company)} · сдвиг амбиций ${round(drive)}</p>`).join('')}</details>`:''}
  </div>`;
}
export function turnPanel(d,st){
  const p=d.personal;
  if(!p)return '<section class="rs">Для управления обновите приложение.</section>';
  const draft=st.turn??={...(p.pending||p.suggestion)};
  const act=p.activities.find(x=>x.id===draft.activity)||p.activities[0];
  const group=categories.find(g=>g[2].split(' ').includes(act.id));
  const choices=group[2].split(' ').map(id=>p.activities.find(a=>a.id===id));
  const skill=p.skills.find(s=>s.id===draft.subject)||p.skills[0];
  const groups=[...new Set(p.skills.map(x=>x.group))];
  const contact=['invite','message','date'].includes(act.id);
  const available=p.contacts.filter(x=>act.id==='message'||(x.local&&(act.id!=='date'||x.date)));
  const who=available.find(x=>x.id===draft.who)||available[0];
  const label=id=>p.activities.find(a=>a.id===id)?.label||({work:'На работе',experience:'Опыт',meeting:'Встреча',missed:'Срыв встречи'}[id]||id);
  const locked=!p.enabled||st.saving;
  const learned=p.skills.filter(x=>x.state.minutes).sort((a,b)=>b.level-a.level);
  const favorites=learned.slice(0,4).map(x=>`<button data-turn="skill" data-key="${x.id}">${esc(x.name)} <b>${round(x.level)}</b></button>`).join('');
  const fields=act.learn?`<label>Навык<select data-pick="subject">${groups.map(g=>`<optgroup label="${esc(g)}">${options(p.skills.filter(x=>x.group===g),skill.id)}</optgroup>`).join('')}</select></label>`:contact?`<label>С кем<select data-pick="who">${available.length?options(available,who.id):'<option>Нет доступных жителей</option>'}</select></label>`:'';
  return `<section class="rs turn-panel">
    <div class="turn-head"><div class="turn-line"><b>${esc(p.style)}</b><small>${icon('clock')} ${p.enabled?'Следующий ход · '+esc(dateTime(p.next)):'Ход недоступен'}</small></div>
    <div class="turn-grid">${meter('Усталость',p.fatigue,'accent')}${meter('Не хватает общения',p.company,'info')}${p.warmth==null?'':meter('Не хватает близости',p.warmth,'love')}</div></div>
    ${p.booking?`<div class="turn-note">${icon('people')} ${esc(dateTime(p.booking.date))} · ${esc(p.booking.name)} · ${esc(p.booking.place)}</div>`:''}
    ${p.last?`<div class="turn-note"><b>Ваш прошлый ход · ${esc(label(p.last.activity))} ${delta(p.last.change)}</b><br>${esc(resultText(p.last.note))}</div>`:''}
    ${p.pending?`<div class="turn-note"><button class="btn sm" data-turn="cancel" ${st.saving?'disabled':''}>Отменить</button>Запланировано · ${esc(label(p.pending.activity))} ${esc(p.skills.find(s=>s.id===p.pending.subject)?.name||p.contacts.find(s=>s.id===p.pending.who)?.name||'')}</div>`:''}
    <div class="turn-line"><h4>Один ход за персонажа</h4><small>${uah(d.finance.cash_uah)}</small></div>
    <div class="turn-cats">${categories.map(g=>`<button data-turn="category" data-first="${g[2].split(' ')[0]}" aria-pressed="${group===g}">${icon(g[1])} ${g[0]}</button>`).join('')}</div>
    <div class="turn-fields"><label>Действие<select data-pick="activity">${options(choices,act.id)}</select></label>${fields}</div>
    ${['message','invite'].includes(act.id)?`<label>${act.id==='message'?'Сообщение':'Место встречи'}<input data-pick="text" maxlength="${act.id==='message'?320:80}" value="${esc(draft.text)}" placeholder="${act.id==='message'?'Напишите пару слов…':'Прогулка по парку'}"></label>`:''}
    ${act.learn?forecast(p,skill,act,d.finance.cash_uah,st.saving)+track(p,skill.id):''}
    ${act.cost>d.finance.cash_uah && act.cost>0?'<p class="turn-warn">Сейчас на это не хватает денег. Если к моменту хода сумма не изменится, действие сорвётся.</p>':''}
    ${contact&&!who?'<p class="turn-warn">Сейчас нет подходящего собеседника. Можно выбрать другое действие.</p>':''}
    ${act.id==='invite'&&p.booking?'<p class="turn-warn">Следующее приглашение можно отправить после запланированной встречи.</p>':''}
    <p>${esc(hints[act.id]||'')} <b>≈ ${act.minutes} мин${act.cost?' · '+uah(act.cost):''}</b></p>
    <div class="turn-buttons">${['save','play'].map((op,i)=>`<button class="btn ${i?'primary':''}" data-turn="${op}" ${locked||(contact&&!who)?'disabled':''}>${i?icon('play')+' Сыграть неделю':p.pending?'Заменить':'Запланировать'}</button>`).join('')}</div>
    <p>${!p.enabled?'Сейчас ход недоступен.':'После одного решения управление вернётся жителю. «Сыграть неделю» продвинет весь мир на 7 дней.'}</p>
    ${favorites?`<div class="turn-favorites">${favorites}</div>`:''}
    <details data-keep="skills"><summary>Навыки · ${learned.length} из ${p.skills.length}</summary>
    <label class="turn-search">Найти навык<input type="search" data-skill-search placeholder="Например, переговоры" value="${esc(st.skillSearch||'')}"></label>
    <p hidden data-no-matches>Такого навыка нет. Попробуйте другое название.</p>
    <p>Чтение даёт базу. Упражнения и разборы развивают практику до 40. Чтобы двигаться дальше, нужно применять навык в жизни. Без повторения теория забывается быстрее практики.</p>
    <p>Выберите навык, чтобы открыть занятие. Библиотека · ${p.library}${p.course?' · подписка до '+esc(p.course):''}</p>
    ${groups.map(g=>`<details data-skill-group data-keep="${esc(g)}"><summary>${esc(g)}</summary>${p.skills.filter(x=>x.group===g).sort((a,b)=>b.level-a.level).map(x=>`<button class="turn-line" data-turn="skill" data-key="${x.id}">${esc(x.name)}<small>${round(x.state.minutes/60)} ч · опыт ${round(x.level)} ${icon('chevR')}</small></button>`).join('')}</details>`).join('')}</details>
    ${journal(p,label)}
  </section>`;
}
export function bindTurn(host,st,refresh,load){
  const root=host.querySelector('.turn-panel');
  if(!root)return;
  const sync=()=>root.querySelectorAll('[data-pick]').forEach(el=>{
    st.turn[el.dataset.pick]=el.dataset.pick==='who'?Number(el.value):el.value;
  });
  const filter=()=>{
    const term=(st.skillSearch||'').trim().toLowerCase().replaceAll('ё','е');
    let total=0;
    for(const section of root.querySelectorAll('[data-skill-group]')){
      let hits=0;
      for(const el of section.querySelectorAll('[data-key]')){
        const name=el.firstChild.textContent+' '+section.dataset.keep;
        el.hidden=!name.toLowerCase().replaceAll('ё','е').includes(term);
        if(!el.hidden)hits++;
      }
      if(term||section.dataset.filtered)section.open=!!term&&hits>0;
      section.dataset.filtered=term;
      section.hidden=!hits;
      total+=hits;
    }
    root.querySelector('[data-no-matches]').hidden=total>0;
  };
  if(st.skillSearch)filter();
  root.oninput=e=>{
    if(e.target.matches('[data-skill-search]')){st.skillSearch=e.target.value;filter();}
    else if(e.target.matches('input'))sync();
  };
  root.onchange=e=>{
    if(!e.target.matches('select'))return;
    sync();
    if(e.target.dataset.pick==='activity')st.turn.text='';
    refresh();
    host.querySelector(`[data-pick="${e.target.dataset.pick}"]`)?.focus({preventScroll:true});
  };
  root.onclick=async e=>{
    const button=e.target.closest('[data-turn]');
    if(!root.isConnected||!button||st.saving)return;
    const op=button.dataset.turn;
    sync();
    if(op==='model'){
      const id=st.d.id, enabled=!st.d.personal.study_model;
      st.saving=true;
      refresh();
      try{
        const updated=await api.studyModel(id,enabled);
        if(st.d?.id===id)st.d=updated;
        toast.success(enabled?'Помощь с учёбой включена':'Помощь с учёбой выключена');
      }catch(err){toast.error('Настройка не сохранена',errText(err));}
      finally{st.saving=false;refresh();}
      return;
    }
    if(op==='category'||op==='skill'||op==='resume'||op==='format'){
      st.turn.activity=op==='category'&&button.dataset.first==='invite'&&!st.d.personal.contacts.some(x=>x.local)?'message':button.dataset.first||'practice';
      st.turn.text='';
      if(op==='skill'){
        st.turn.subject=button.dataset.key;
        st.skillSearch='';
        root.querySelector('[data-keep="skills"]').open=false;
      }
      refresh();
      if(op==='skill')host.querySelector('.turn-cats')?.scrollIntoView({block:'center'});
      return;
    }
    if(op!=='cancel'&&st.turn.activity==='message'&&!st.turn.text.trim())return toast.info('Введите сообщение');
    st.saving=true;
    const data={...st.turn};
    if(!root.querySelector('[data-pick="subject"]'))data.subject='';
    if(!root.querySelector('[data-pick="who"]'))data.who=0;
    if(!root.querySelector('[data-pick="text"]'))data.text='';
    refresh();
    try{
      setAuto(false);
      st.d=await api.turn(st.d.id,op==='cancel'?null:data);
      if(op==='play'){await runWorld('week');}
      else toast.success(op==='cancel'?'Ход отменён':'Решение сохранено');
      await load(true);
    }catch(err){toast.error('Ход не сохранён',errText(err));}
    finally{st.saving=false;refresh();}
  };
}
