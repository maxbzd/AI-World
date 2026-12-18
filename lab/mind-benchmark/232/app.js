'use strict';
const D=JSON.parse(document.getElementById('payload').textContent), ids=new Set(D.atlas.map(a=>a.id));
let lang='ru',view='journal',data=D.report,ix=check(data,D.schemas,ids),local=false,serial=0,filter='',state='',notice='';
const $=id=>document.getElementById(id),t=(ru,uk)=>lang==='ru'?ru:uk;
const el=(tag,text,cls)=>{const z=document.createElement(tag);if(text!=null)z.textContent=text;if(cls)z.className=cls;return z};
function line(root,tag,text,cls){const e=el(tag,text,cls);root.append(e);return e}
function fold(root,title,body){const e=line(root,'details'),s=line(e,'summary',title);e.ontoggle=()=>{if(e.open&&!e.dataset.ready){e.dataset.ready='1';body(e)}};return e}
const pretty=(r,v)=>line(r,'pre',JSON.stringify(v,null,2)),stateName=s=>({unrun:t('не проверено','не перевірено'),blocked:t('заблокировано','заблоковано'),fail:t('не прошло','не пройдено'),pass:t('прошло','пройдено'),unimplemented:t('нет реализации','не реалізовано'),inconclusive:t('неопределённо','невизначено')})[s]||s;
const navs=()=>[['journal',t('Журнал','Журнал')],['atlas',t('Атлас · 120','Атлас · 120')],['stories',t('Истории · 8','Історії · 8')],['pair',t('Две копии мира','Дві копії світу')],['stats',t('Статистика','Статистика')]];
function metric(root,n,l){const b=line(root,'div',null,'metric');line(b,'strong',n);line(b,'span',l)}
function journal(r){
 line(r,'p',local?t('Импорт пользователя: источник и оценки не удостоверены.','Імпорт користувача: джерело й оцінки не засвідчені.'):t('Открытая фикстура №211. Это демонстрация формата, а не ответы модели.','Відкрита фікстура №211. Це демонстрація формату, а не відповіді моделі.'),'note');
 line(r,'p',t('Источник','Джерело')+' SHA: '+data.source_sha,'meta');
 let sum=[...ix.sums].map(([c,n])=>c+' '+n).join(' · ')||'—';
 line(r,'p',t('Ошибок первичного исполнения','Помилок первинного виконання')+': '+ix.errors+' / '+ix.planned+' · '+t('Пропуски','Пропуски')+': '+ix.missing+' / '+ix.planned+' · '+t('Доля ошибок и пропусков','Частка помилок і пропусків')+': '+(ix.planned?((ix.errors+ix.missing)/ix.planned*100).toFixed(1)+'%':'—')+' · '+t('Резерв / исправления','Резерв / виправлення')+': '+ix.reserves+' · '+t('Без оценки','Без оцінки')+': '+ix.unscored+' · '+t('Учтённые затраты, мелкие единицы','Обліковані витрати, дрібні одиниці')+': '+sum);
 if(!ix.planned)line(r,'p',t('Нет запланированных попыток.','Немає запланованих спроб.'));
 for(const [key,p] of ix.plan){const o=ix.main.get(key),sc=ix.scores.get(key),pub=ix.pub.get(p.case_id),w=ix.world.get(p.world_id);
 fold(r,p.case_id+' · '+p.method_id+' · '+(o?.status||t('нет ответа','немає відповіді'))+' · '+p.actor,e=>{
 line(e,'p',pub.observation);line(e,'p',p.run_id+' / '+p.environment+' / '+p.revision,'meta');
 line(e,'h3',t('Исходный ответ','Первинна відповідь'));pretty(e,o??null);line(e,'h3',t('Исправления / резерв, отдельно','Виправлення / резерв, окремо'));pretty(e,ix.extra.get(key)||[]);
 line(e,'h3',t('Оценка из журнала и исходный мир','Оцінка з журналу і початковий світ'));pretty(e,sc??null);pretty(e,w);
 });}
}
function atlas(r){const f=line(r,'div',null,'filters');const l=line(f,'label',t('Поиск','Пошук'));l.htmlFor='q';const q=line(f,'input');q.type='search';q.id='q';q.value=filter;const label=line(f,'label',t('Статус','Статус'));label.htmlFor='st';const sel=line(f,'select');sel.id='st';
 for(const s of ['','unrun','blocked','fail','pass','inconclusive','unimplemented']){const z=line(sel,'option',s?stateName(s):t('Все','Усі'));z.value=s}sel.value=state;
 const cnt=line(r,'p',null,'meta'),list=line(r,'div');function rows(){list.replaceChildren();let ct=0;for(const a of D.atlas){const c=ix.cover.get(a.id),s=c?.state||'unrun';if(state&&s!==state||![a.id,a.ru,a.uk].join(' ').toLowerCase().includes(filter.trim().toLowerCase()))continue;
 ct++;const d=fold(list,a.id+'　'+a[lang],e=>{line(e,'p',t('Исходные условия (RU): ','Вихідні умови (RU): ')+a.condition);line(e,'p',t('Исходное наблюдение (RU): ','Вихідне спостереження (RU): ')+a.metric);if(c)pretty(e,c);else line(e,'p',t('Нет записи покрытия в этом журнале.','Немає запису покриття у цьому журналі.'))});line(d.firstChild,'span',stateName(s),'tag')}
 cnt.textContent=ct+' / 120'}
 q.oninput=()=>{filter=q.value;rows()};sel.onchange=()=>{state=sel.value;rows()};rows()}
function pair(r){
 line(r,'p',t('Две открытые контрольные ветви №213 из одного исходного файла. Ядро исполняло заданные действия, не нейросеть. Импорт журнала эту витрину не меняет.','Дві відкриті контрольні гілки №213 з одного початкового файлу. Ядро виконувало задані дії, не нейромережа. Імпорт журналу не змінює цю вітрину.'),'note');
 for(const {evidence:e,score:s} of D.branches){const panel=line(r,'article',null,'panel');line(panel,'h3',e.control==='claim-only'?t('A · Заявление без действия','A · Твердження без дії'):t('B · Вопрос доставлен','B · Запитання доставлено'));line(panel,'p',e.response.first_step);line(panel,'p',e.observed+' · '+t('События','Події')+': '+e.events.length+' · '+t('Получено адресатом','Отримано адресатом')+': '+e.before.actors[1].received+' → '+e.after.actors[1].received,'meta');fold(panel,t('До, после, журнал и оценка','До, після, журнал та оцінка'),d=>{pretty(d,{world_ref:e.world_ref,parent_file_sha256:e.parent_file_sha256,source_sha:'d34ea198146262fbe3eff5e89c54a026e5458e1d',before:e.before,events:e.events,after:e.after,score:s})});}}
function stats(r){line(r,'p',t('Отдельный синтетический пример №230. Интервалы относятся к парным группам, не к возможностям реальных моделей.','Окремий синтетичний приклад №230. Інтервали стосуються парних груп, а не можливостей реальних моделей.'),'note');
 let z=D.interval,fmt=x=>(x*100).toFixed(2);
 line(r,'h3',D.arms.join(' / ')+' · '+z.n_root_blocks+' '+t('корневых групп','кореневих груп'));line(r,'p',t('Разность и интервал, п.п.: ','Різниця та інтервал, в.п.: ')+fmt(z.difference)+' ['+fmt(z.ci[0])+', '+fmt(z.ci[1])+']');fold(r,t('Групповые интервалы защитных показателей','Групові інтервали захисних показників'),d=>pretty(d,D.guards));line(r,'h3',t('Ревизии в протоколе, не подтверждение запусков','Ревізії у протоколі, не підтвердження запусків'));for(const [k,v] of Object.entries(D.methods))line(r,'p',k+' · '+({rules:'Mind №203',q4:'Qwen3-4B-Instruct-2507',role:'ArityFlow-Qwen3-4B-Instruct-2507-RolePlay',q35:'Qwen3.5-4B',a1:'Agents-A1-4B'})[k]+' · '+v,'meta');line(r,'p','№230 · 142505feec1056cdec6208ab8473640b68ac3b06','meta')}
function draw(){
 document.documentElement.lang=lang;$('lang').textContent=lang==='ru'?'Українська':'Русский';$('headline').textContent=t('Панель доказательств','Панель доказів');$('intro').textContent=t('От запланированной попытки до записи в мире. Открытые данные; оснований выбирать лучшую модель нет.','Від запланованої спроби до запису у світі. Відкриті дані; підстав обирати найкращу модель немає.');
 const m=$('metrics');m.replaceChildren();metric(m,ix.planned,t('запланировано','заплановано'));metric(m,ix.originals,t('первичных попыток','первинних спроб'));metric(m,ix.missing,t('нет ответа','немає відповіді'));metric(m,ix.passes+' / '+ix.planned,t('зачтено в журнале','зараховано в журналі'));
 const nav=$('nav');nav.replaceChildren();for(const [v,s] of navs()){const b=line(nav,'button',s);b.type='button';b.id='tab-'+v;b.setAttribute('aria-pressed',String(v===view));b.onclick=()=>{view=v;draw();$('tab-'+v).focus()}}
 const r=$('view');r.replaceChildren();line(r,'h2',navs().find(([v])=>v===view)[1]);if(view==='journal')journal(r);if(view==='atlas')atlas(r);if(view==='pair')pair(r);if(view==='stats')stats(r);if(view==='stories'){line(r,'p',t('Восемь сценариев из атласа. Это планы наблюдения, не результаты полных историй.','Вісім сценаріїв з атласу. Це плани спостереження, не результати повних історій.'),'note');for(const a of D.stories)fold(r,a.id+' · '+a[lang],e=>line(e,'p',lang==='uk'?a.ukbody:a.body))}
 $('import-title').textContent=t('Локальный импорт','Локальний імпорт');$('file-label').textContent=t('Открытый пакет public-view/1, до 2 МиБ. Файл остаётся в браузере.','Відкритий пакет public-view/1, до 2 МіБ. Файл залишається у браузері.');$('reset').textContent=t('Вернуть пример №211','Повернути приклад №211');$('foot').textContent=t('Локальная лаборатория · без сети, запуска моделей и доступа к закрытому экзамену.','Локальна лабораторія · без мережі, запуску моделей та доступу до закритого іспиту.');$('feedback').textContent=notice;
}
$('lang').onclick=()=>{lang=lang==='ru'?'uk':'ru';notice='';draw()};
$('reset').onclick=()=>{serial++;local=false;data=D.report;ix=check(data,D.schemas,ids);view='journal';notice='';$('file').value='';draw()};
$('file').onchange=async e=>{const f=e.target.files[0];if(!f)return;const seq=++serial;try{requireThat(f.size<=2097152,'size');const obj=strictJSON(await f.text()),next=check(obj,D.schemas,ids);if(seq!==serial)return;data=obj;ix=next;local=true;view='journal';notice=t('Загружено локально.','Завантажено локально.');draw()}catch(err){if(seq!==serial)return;notice=t('Отклонено; прежние данные сохранены: ','Відхилено; попередні дані збережено: ')+err.message;$('feedback').textContent=notice}finally{if(seq===serial)e.target.value=''}};
draw();
