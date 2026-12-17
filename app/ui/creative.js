// Synthetic residents only. Never cache contents in storage or in the URL.
const world = new URLSearchParams(location.search).get('id');
const by = id => document.getElementById(id);
const host = by('work'), status = by('status'), modal = document.querySelector('dialog');
const roles = {illustrator:'Иллюстрация', layout:'Макет', author:'Автор материала'};
const layouts = {grid:'Сетка', column:'Лента', lead:'Большая обложка'};
const palette = ['#f5e8d3','#ff982f','#dc5851','#50b5aa','#4e7396','#202937'];
const colors = ['Слоновая кость','Апельсин','Коралловый','Бирюза','Синий','Графит'];
const services = {cases:'Behance', shots:'Dribbble', drafts:'Canva', inbox:'Приглашения'};
const phrases = {
  invalid:'Проверьте название и рисунок. Используйте не меньше двух цветов.',
  unavailable:'Не удалось выполнить действие. Проверьте права и состав доски.',
  full:'Достигнут предел. Закройте неиспользуемые доски.',
  stale:'Мир изменился. Обновлены доступные действия.',
  duplicate:'Эта работа или приглашение уже есть.',
  conflict:'Номер запроса занят другой командой.'
};
let state, token, busy = false, epoch = 0, retry, tab = 'cases', comparison = [];
const element = (tag, text='', cls='') => {
  const x=document.createElement(tag);
  if (cls) x.className=cls;
  if (text!=='') x.textContent=text;
  return x;
};
const div = (cls,...children) => {
  const d=element('div','',cls);
  d.append(...children);
  return d;
};
function button(text,click,cls='') {
  const b=element('button',text,cls);
  b.type='button'; b.onclick=click;
  return b;
}
function field(label, control, cls='') {
  const l=element('label',label,cls);
  control.setAttribute('aria-label',label);
  l.append(control);
  return l;
}
function choice(list) {
  const select=element('select');
  for (const [value,text] of list) select.add(new Option(text, value));
  return select;
}
function titleInput() {
  const t=element('input'); t.type='text'; t.required=true; t.maxLength=64;
  return t;
}
const nameOf = id => (state.people.find(p=>p.id===id)?.name || 'Участник')+' · №'+id;
const people = except => state.people.filter(p=>p.id!==except).map(p=>[p.id,nameOf(p.id)]);
function dialog(title, action, fields, accept) {
  by('title').textContent=title;
  by('fields').replaceChildren(...fields);
  by('confirm').textContent=action;
  by('form').onsubmit=e=>{
    e.preventDefault();
    modal.close();
    accept();
  };
  modal.showModal();
}
by('cancel').onclick=()=>modal.close();

async function api(op, session=token) {
  const headers={'Content-Type':'application/json', 'X-AIWorld':'1'};
  if (session) headers['X-Creative-Token']=session;
  const res=await fetch('/app/api/creative', {method:'POST', headers, cache:'no-store',
    signal:AbortSignal.timeout(12000),body:JSON.stringify({world_id:world, op})});
  if (!res.ok) throw new Error('unavailable');
  return res.json();
}
function clear() {
  host.replaceChildren();
  by('fields').replaceChildren();
  by('form').onsubmit=null;
  if (modal.open) modal.close();
  state=null;
}
function expired(message) {
  epoch++;
  token=null; retry=null; comparison=[]; tab='cases';
  by('retry').hidden=true;
  busy=false; by('refresh').disabled=false;
  clear(); status.textContent=message;
}
function matches(view,check) {
  return view.world_id===world && check.world_id===world &&
    view.actor===check.actor && view.revision===check.revision && view.minute===check.minute;
}
async function refresh(op={kind:'read'},notice='') {
  if (busy || !world) return;
  const serial=++epoch;
  busy=true;
  clear();
  by('retry').hidden=true;
  by('refresh').disabled=true;
  status.textContent=op.kind==='command'?'Проверяю доступ и сохраняю…':'Обновляю…';
  let ack;
  try {
    let view=await api(op);
    if (serial!==epoch) return;
    if (op.kind==='command') {
      ack=view; retry=null;
      notice=ack.accepted ? (ack.reason==='replayed'?'Уже записано':'Готово')+
        ' · событие №'+ack.event_refs[0] : (phrases[ack.reason] || 'Действие отклонено.');
      view=await api({kind:'read'});
    } else if (op.kind==='enter') {
      token=view.token; delete view.token; comparison=[];
    } else if (op.kind==='leave') {
      token=null; tab='cases'; comparison=[];
    }
    if (serial!==epoch) return;
    // Revalidate delayed responses before putting any private label on screen.
    const check=await api({kind:'check'});
    if (serial!==epoch) return;
    if (!matches(view,check)) return expired('Мир изменился. Обновите портфолио.');
    state=view;
    status.textContent=notice || 'Событий в мире: '+state.revision;
    render();
  } catch {
    if (serial!==epoch) return;
    clear();
    if (op.kind==='command' && !ack) {
      retry=op;
      by('retry').hidden=false;
      status.textContent='Ответ не получен. Повторите тот же запрос или перечитайте мир.';
    } else {
      expired((ack?.accepted?'Команда записана. ':'')+'Доступ потерян. Вернитесь в «Мои миры» или обновите.');
    }
  } finally {
    if (serial===epoch) { busy=false; by('refresh').disabled=false; }
  }
}
function send(action) {
  if (!state?.actor || busy) return;
  const request={actor:state.actor,world_id:world,request_id:crypto.randomUUID(),
    expected_revision:state.revision,expected_minute:state.minute,action};
  refresh({kind:'command',request});
}
by('refresh').onclick=()=>{ retry=null; refresh(); };
by('retry').onclick=()=>{ if (retry) refresh(retry); };
addEventListener('pagehide',()=>expired('Окно закрыто.'));
addEventListener('pageshow',e=>{if(e.persisted)refresh()});
let watching=false;
async function guard() {
  if (watching || busy || !state) return;
  const serial=epoch;
  watching=true;
  try {
    const check=await api({kind:'check'});
    if (epoch===serial && !matches(state,check)) {
      expired('Данные изменились. Обновите портфолио.');
    }
  } catch {
    if (epoch===serial) expired('Мир закрыт или сменился. Вернитесь к списку миров.');
  } finally {watching=false;}
}
setInterval(guard,1500);
document.addEventListener('visibilitychange',()=>{
  if (document.hidden) host.hidden=true;
  else guard().finally(()=>{host.hidden=false;});
});
function changeTab(next) {
  tab=next; comparison=[]; render();
  document.querySelector('nav [aria-pressed=true]')?.focus();
}
function operator() {
  if (state.actor) return div('line',
    element('span','Режим Бога','chip warn'), element('strong',nameOf(state.actor)),
    button('К наблюдению',()=>refresh({kind:'leave'})));
  const who=choice(people());
  const enter=button('Режим Бога',()=>{
    const actor=Number(who.value);
    dialog('Действия за жителя','Войти',[element('p',nameOf(actor)),
      element('p','Вы будете создавать работы и отправлять приглашения за жителя. Это ручное вмешательство в сохранение, без оплаты и расхода игрового времени.')],
      ()=>refresh({kind:'enter',actor,confirm_god:true}));
  });
  enter.disabled=!who.value;
  return div('line',element('span','Наблюдение','chip'),field('Житель',who),enter);
}

function paint() {
  const title=titleInput();
  const pixels=Array(36).fill(0);
  const panel=div('art136'), choices=div('line');
  let ink=1;
  palette.forEach((color,i)=>{
    const b=button('',()=>{
      ink=i;
      [...choices.children].forEach((x,j)=>x.setAttribute('aria-pressed',j===i));
    },'swatch');
    b.style.background=color;
    b.setAttribute('aria-label',colors[i]); b.setAttribute('aria-pressed',i===ink);
    choices.append(b);
  });
  pixels.forEach((_,i)=>{
    const update=()=>{
      b.style.background=palette[pixels[i]];
      b.setAttribute('aria-label','Ячейка '+(i+1)+': '+colors[pixels[i]]);
      by('confirm').disabled=pixels.every(v=>v===pixels[0]);
    };
    const b=button('',()=>{pixels[i]=ink; update();});
    b.tabIndex=i===0?0:-1;
    b.onkeydown=e=>{
      const delta={ArrowUp:-6,ArrowDown:6,ArrowLeft:-1,ArrowRight:1}[e.key];
      if (!delta) return;
      e.preventDefault();
      const next=panel.children[i+delta];
      if (next) { b.tabIndex=-1; next.tabIndex=0; next.focus(); }
    };
    panel.append(b); update();
  });
  dialog('Canva · новый рисунок','Сохранить рисунок',[
    field('Название рисунка',title),element('p','Выберите цвет и заполните клетки. Стрелки перемещают кисть, пробел красит. Пока рисунок не на доске, его видите только вы.'),
    choices,panel],()=>send({kind:'draw',title:title.value.trim(),pixels:pixels.join('')}));
}
modal.addEventListener('close',()=>{by('confirm').disabled=false;});
const kinds={work:'Произведение',tile:'Рисунок',document:'Документ',page:'Страница'};
const label=x=>kinds[x.source.kind]+' №'+x.source.id+' · '+x.title;
function edit(kind,board) {
  const stock=state.materials, material=choice(stock.map((x,i)=>[i,label(x)]));
  const title=titleInput(), layout=choice(Object.entries(layouts)), role=choice(Object.entries(roles));
  const partner=choice([['','Без соавтора'],...people(state.actor)]);
  const contact=element('input'); contact.type='checkbox';
  const nodes=[field('Мой материал',material)];
  if (kind==='make') nodes.unshift(field('Название кейса',title),field('Макет',layout),field('Соавтор',partner));
  if (kind!=='add') nodes.push(field('Моя роль',role),field('Принимать игровые приглашения',contact,'check'));
  nodes.push(element('p',kind==='join'?
    'Владелец увидит вклад и сможет опубликовать его с вашим именем и ролью. Ваш отзыв скроет весь кейс.':
    'Только собственные материалы. Соавтор увидит их до выпуска. Публикация открывает имена и роли внутри мира.'));
  dialog('Canva · общая доска',{make:'Создать доску',join:'Подтвердить вклад',add:'Добавить блок'}[kind],nodes,()=>{
    const action={kind, source:stock[+material.value].source};
    if (kind==='make') Object.assign(action,{title:title.value.trim(),layout:layout.value,partner:+partner.value||null});
    else action.board=board;
    if (kind!=='add') Object.assign(action,{role:role.value,contact:contact.checked});
    send(action);
  });
}
function artwork(x) {
  const fig=element('figure');
  if (x.pixels) {
    const art=div('art136'); art.setAttribute('aria-label',x.title); art.setAttribute('role','img');
    for (const digit of x.pixels) {
      const cell=element('span'); cell.style.background=palette[+digit]; art.append(cell);
    }
    fig.append(art);
  }
  fig.append(element('strong',x.title),element('figcaption',kinds[x.source.kind]+' №'+x.source.id+' · '+nameOf(x.author)));
  return fig;
}
function withdraw(board) {
  return button('Отозвать показ',()=>dialog('Закрыть кейс?','Отозвать',[
    element('p','Все профили, фрагменты и связанные приглашения потеряют доступ. Восстановить этот кейс нельзя. Сами материалы и история в сохранении останутся.')],
    ()=>send({kind:'withdraw',board})),'danger');
}
const replyLabels={waiting:'Ждёт ответа',interested:'Есть интерес',declined:'Отказ',cancelled:'Отменено'};
function caseLink(id) {
  // A fragment is a reference to one case, not to the entire feed.
  return button('Кейс №'+id,async()=>{
    tab='cases'; comparison=[];
    await refresh();
    const target=by('case-'+id);
    if (target) target.focus();
    else if (state) status.textContent='Этот кейс больше недоступен.';
  });
}
function card(c) {
  const item=element('article'), board=c.id, me=state.actor;
  item.id='case-'+board; item.tabIndex=-1;
  const mine=c.members.find(m=>m.id===me);
  item.append(element('span',(c.release?'Кейс':'Черновик')+' №'+board,'tag'),element('h3',c.title));
  const blocks=div('blocks '+({grid:'pair',lead:'lead136',column:'single'}[c.layout]));
  blocks.append(...c.blocks.map(artwork)); item.append(blocks);
  for (const m of c.members) {
    const row=div('line',element('span',m.name+' · №'+m.id),element('small','Роль: '+roles[m.role]));
    if (c.release && m.contact && state.people.some(p=>p.id===m.id)) {
      const sent=state.letters?.find(l=>l.board===board && l.from===me && l.to===m.id);
      if (me && !mine && !sent) row.append(button('Пригласить №'+m.id,()=>dialog('Игровое приглашение','Отправить',[
        element('p','Предложить обсудить работу «'+c.title+'» участнику '+nameOf(m.id)+'? Приглашение не создаёт заказ.')],
        ()=>send({kind:'invite',board,recipient:m.id})),'primary'));
      else row.append(element('small',sent?replyLabels[sent.status]:'Открыт для приглашений'));
    }
    item.append(row);
  }
  const controls=div('line');
  if (!c.release) {
    if (!mine) controls.append(button('Внести вклад',()=>edit('join',board),'primary'));
    else {
      if (!c.ready) item.append(element('p','Ждём участника '+nameOf(c.partner)));
      if (state.materials.length && c.blocks.length<(c.ready?6:5)) controls.append(button('Добавить материал',()=>edit('add',board)));
      const layout=choice(Object.entries(layouts)); layout.value=c.layout;
      const arrange=button('Изменить макет',()=>send({kind:'arrange',board,layout:layout.value}));
      arrange.disabled=true;
      layout.onchange=()=>{arrange.disabled=layout.value===c.layout;};
      controls.append(field('Раскладка',layout),arrange);
      if (c.owner===me && c.ready) controls.append(button('Опубликовать',()=>dialog('Открыть работу миру?','Выпустить',[
        element('p','Станут видны вклады всех участников и согласованные способы связи. Изменить блоки после выпуска нельзя.')],
        ()=>{tab='cases';send({kind:'publish',board});}),'primary'));
    }
    if (!mine && !state.materials.length) {
      controls.firstChild.disabled=true;
      item.append(element('p','Сначала создайте рисунок, чтобы принять приглашение.'));
    }
    controls.append(withdraw(board));
  } else if (mine) {
    const arts=c.blocks.filter(x=>x.author===me);
    const shot=state.shots.find(s=>s.board===board && s.author===me);
    controls.append(button(shot?'Скрыть фрагмент':'В Dribbble',()=>{
      if (shot) return send({kind:'shot',board,source:null});
      const pick=choice(arts.map((x,i)=>[i,label(x)]));
      dialog('Фрагмент для Dribbble','Показать',[field('Материал',pick)],
        ()=>send({kind:'shot',board,source:arts[+pick.value].source}));
    }),withdraw(board));
  }
  item.append(controls);
  return item;
}
function render() {
  const me=state.actor;
  if (!me && !['cases','shots'].includes(tab)) tab='cases';
  const nav=element('nav'); nav.setAttribute('aria-label','Мастерские');
  for (const [key,title] of Object.entries(services)) {
    const b=button(title,()=>changeTab(key));
    b.setAttribute('aria-pressed',tab===key);
    b.disabled=!me && (key==='drafts'||key==='inbox');
    nav.append(b);
  }
  host.replaceChildren(operator(),nav);
  const cards=div('tiles');
  const empty=text=>host.append(element('p',text,'empty136'));
  if (tab==='cases') {
    host.append(element('h2','Кейсы · '+state.cases.length));
    if (!state.cases.length) empty('Пока нет открытых работ. В режиме Бога выберите Canva, нарисуйте материал и соберите доску.');
    const ids=Object.keys(state.profiles);
    if (ids.length>=2) {
      if (!comparison.every(i=>state.profiles[i])) comparison=[];
      const opts=ids.map(id=>[id,nameOf(+id)]);
      const left=choice(opts),right=choice(opts);
      left.value=comparison[0]||ids[0]; right.value=comparison[1]||ids[1];
      const compare=button('Сравнить',()=>{
        comparison=[left.value,right.value];
        render();
      });
      left.onchange=right.onchange=()=>{compare.disabled=left.value===right.value};
      host.append(div('line',field('Первое портфолио',left),field('Второе портфолио',right),compare));
    }
    if (comparison.length && comparison.every(i=>state.profiles[i])) {
      const lists=comparison.map(i=>state.profiles[i]);
      const combined=new Set(lists.flat());
      const row=div('tiles');
      comparison.forEach((id,i)=>{
        const box=div('panel136',element('strong',nameOf(+id)),element('p','Кейсы: '+lists[i].map(k=>'№'+k).join(', ')));
        for (const c of state.cases.filter(x=>lists[i].includes(x.id))) {
          const m=c.members.find(m=>m.id===+id);
          box.append(element('small',c.title+' · '+roles[m.role]+' · блоков: '+c.blocks.filter(x=>x.author===+id).length));
        }
        row.append(box);
      });
      host.append(row,div('line',element('strong','Разных кейсов: '+combined.size),button('Все работы',()=>changeTab('cases'))));
      cards.append(...state.cases.filter(x=>combined.has(x.id)).map(card));
    } else cards.append(...state.cases.map(card));
  } else if (tab==='drafts') {
    const controls=div('line',button('Новый рисунок',paint,'primary'));
    if (state.materials.length) controls.append(button('Новая доска',()=>edit('make')));
    host.append(controls,element('h2','Свободные материалы · '+state.materials.length));
    if (state.materials.length) host.append(div('tiles',...state.materials.map(artwork)));
    host.append(element('h2','Общие доски · '+state.drafts.length));
    if (!state.drafts.length) empty('Создайте доску из своих материалов или примите приглашение соавтора.');
    cards.append(...state.drafts.map(card));
    for(const id of state.unavailable) cards.append(div('panel136',element('p','Доска №'+id+': доступ к источнику закрыт.'),withdraw(id)));
  } else if (tab==='shots') {
    host.append(element('h2','Фрагменты работ · '+state.shots.length));
    if (!state.shots.length) empty('Здесь видны только фрагменты, которые участники выбрали из собственных опубликованных блоков.');
    for (const shot of state.shots) {
      const c=state.cases.find(c=>c.id===shot.board);
      const x=c.blocks.find(b=>b.author===shot.author && JSON.stringify(b.source)===JSON.stringify(shot.source));
      if (x) cards.append(div('panel136',artwork(x),caseLink(c.id)));
    }
  } else {
    host.append(element('h2','Игровые приглашения'));
    if (!state.letters.length) empty('Пока нет доступных приглашений. Они не создают заказ автоматически.');
    for (const l of state.letters) {
      const c=state.cases.find(c=>c.id===l.board);
      const incoming=l.to===me;
      const item=div('panel136',element('strong',c.title+' · №'+c.id),
        element('p',(incoming?'От: ':'Кому: ')+nameOf(incoming?l.from:l.to)),
        element('small',replyLabels[l.status]),caseLink(c.id));
      if (l.status==='waiting') item.append(incoming?
        div('line',button('Мне интересно',()=>send({kind:'answer',invitation:l.id,accept:true}),'primary'),
                   button('Отклонить',()=>send({kind:'answer',invitation:l.id,accept:false}))):
        div('line',button('Отменить приглашение',()=>send({kind:'cancel',invitation:l.id}))));
      cards.append(item);
    }
  }
  host.append(cards);
}
if (world) refresh();
else expired('Сначала выберите мир.');
