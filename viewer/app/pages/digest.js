// Explicit facts, never generated copy. No free-form action text is rendered.
import { get } from '../core/api.js';
import { R } from '../core/store.js';
import { esc, count, nf, plural, shortDate, timeOf } from '../core/util.js';
import { emptyState, skeletonRows } from '../ui/kit.js';
import { capture } from '../ui/reading.js';

const fact = {
  published:'Работа опубликована', registered:'Исследование зарегистрировано',
  reviewed:'Проведена независимая проверка', withdrawn:'Исследование отозвано',
  adopted:'Житель применил работу', workshop:'Открыт практикум по работе',
  ticket:'Продано место на практикуме', stopped:'Практикум остановлен',
  offer:'Предложено участие инвесторам', opened:'Компания открылась',
  product:'Добавлен товар', price:'Установлена цена', purchase:'Покупка у компании, товар не указан',
  closed:'Компания закрылась', prior_loss:'Предыдущий отчёт: убыток',
  prior_profit:'Предыдущий отчёт: прибыль', loss:'Новый отчёт: убыток', profit:'Новый отчёт: прибыль',
};

// A review need not be positive; a pilot receipt is not proof of adoption.
// Even for the same entity, two observations do not imply causation.
function summary(card) {
  const kinds = new Set(card.sources.map(s=>s.fact));
  const has = key=>kinds.has(key);
  const lines=[];
  let label, tone='';
  if (card.kind==='idea') {
    if (has('published')) lines.push('Работа опубликована.');
    if (has('registered')) lines.push('Исследование зарегистрировано.');
    if (has('reviewed')) lines.push('Проведена проверка. Сама по себе она не подтверждает выводы.');
    if (has('adopted')) {
      const verb=plural(card.adopters,'применил','применили','применили');
      lines.push(`Идею ${verb} ${count(card.adopters,'житель','жителя','жителей')}.`);
      if (card.skill) {
        const {up,down,measured}=card.skill;
        lines.push(`Рост навыка зафиксирован в ${count(up,'случае','случаях','случаях')} из ${nf(measured)}.`);
        if (down) lines.push(`Снижение отмечено в ${count(down,'случае','случаях','случаях')}.`);
      }
    }
    if (has('workshop')) lines.push('По работе открыли практикум.');
    if (has('ticket')) lines.push(`Место на практикуме ${plural(card.attendees,'купил','купили','купили')} ${count(card.attendees,'человек','человека','человек')}.`);
    if (has('withdrawn')) lines.push('Исследование отозвано.');
    if (has('stopped')) lines.push('Практикум остановлен.');
    if (!has('adopted') && !has('ticket') && !has('withdrawn') && !has('stopped')) {
      lines.push('Применение жителями за этот период не зафиксировано.');
    }
    label = has('withdrawn')?'Отозвано':has('stopped')?'Остановлено':has('ticket')?'Есть продажи':
      has('adopted')?'Внедрено':has('workshop')?'Запущено':has('reviewed')?'Проверено':
      has('registered')?'Зарегистрировано':'Опубликовано';
    if (has('withdrawn')||has('stopped')) tone='negative';
    else if (has('adopted')||has('ticket')) tone='positive';
  } else {
    if (has('opened')) lines.push('Компания начала работу.');
    if (has('offer')) lines.push('Инвесторам предложили долю в компании.');
    if (has('product')) lines.push('Ассортимент пополнился.');
    if (has('price')) lines.push('Компания установила цену товара.');
    if (has('purchase')) lines.push(`Покупателей в журнале: ${nf(card.buyers)}. Конкретный товар неизвестен.`);
    const changes = card.sources.filter(s=>s.fact==='loss'||s.fact==='profit');
    for (const s of changes) lines.push(s.fact==='profit' ?
      'Вместо убытка в предыдущем отчёте компания показала прибыль.' :
      'Вместо прибыли в предыдущем отчёте компания показала убыток.');
    if (card.paid) lines.push(`Зарплату ${plural(card.paid,'получил','получили','получили')} ${count(card.paid,'сотрудник','сотрудника','сотрудников')}.`);
    if (has('closed')) lines.push('Компания закрылась.');
    if (changes.length && (has('price')||has('product'))) lines.push('Причина смены результата неизвестна.');
    label = has('closed')?'Закрытие':changes.length?'Смена результата':has('product')?'Новый товар':
      has('opened')?'Открытие':has('price')?'Цена':'Предложено';
    if (has('closed')||changes.at(-1)?.fact==='loss') tone='negative';
    else if (changes.length) tone='positive';
  }
  return {label, tone, body:lines.join(' ')};
}

// Number formatters elsewhere in the viewer turn missing input into a zero.
// Here that would invent a measured result, so treat inconsistent data as an error.
function validCard(card) {
  const natural=n=>Number.isSafeInteger(n) && n>=0;
  if (!['idea','firm'].includes(card.kind) || !natural(card.id) || typeof card.title!=='string' ||
      !Array.isArray(card.sources) || !card.sources.length ||
      !card.sources.every(s=>Object.hasOwn(fact,s.fact) && /^\d+$/.test(s.seq) && typeof s.date==='string') ||
      ![card.adopters,card.attendees,card.buyers,card.paid].every(natural)) return false;
  const n=kind=>card.sources.filter(s=>s.fact===kind).length;
  if (n('adopted')!==card.adopters || n('ticket')!==card.attendees || card.buyers>n('purchase') ||
      Boolean(n('purchase'))!==Boolean(card.buyers)) return false;
  if (card.skill!=null) {
    const {measured,up,down}=card.skill;
    if (![measured,up,down].every(natural) || measured<3 || measured>card.adopters || up+down>measured) return false;
  }
  return true;
}

function story(card, opened) {
  const {label, tone, body}=summary(card);
  const key=card.kind+'-'+card.id;
  const tracks={research:'Исследование',venture:'Разработка',civic:'Городская инициатива',art:'Творческий проект'};
  const object=card.kind==='idea' && Object.hasOwn(tracks,card.track)?tracks[card.track]:card.kind==='idea'?'Работа':'Компания';
  const chain=card.sources.map(s=>`<li><time>${esc(shortDate(s.date))} · ${esc(timeOf(s.date))}</time>
    <span>${fact[s.fact]}${s.product==null?'':' №'+esc(s.product)}</span><small>№${esc(s.seq)}</small></li>`).join('');
  const name=esc(card.title||object+' №'+card.id);
  const heading=card.kind==='firm'?`<button class="ent" data-c="${card.id}" id="company-${card.id}">${name}</button>`:name;
  return `<article class="nw-story ${tone}" data-story="${key}">
    <div class="nw-kicker"><b>${label}</b> ${object} №${card.id}</div>
    <h3>${heading}</h3><p>${body}</p>
    <details ${opened.has(key)?'open':''}><summary id="sources-${key}">Основания · ${count(card.sources.length,'событие','события','событий')}</summary>
      <ol>${chain}</ol></details></article>`;
}

export function digestRail(days) {
  return `<div class="seg" role="group" aria-label="Период сводки" id="nw-period">
    ${[[7,'Неделя'],[30,'Месяц']].map(([n,name])=>`<button id="days-${n}" data-days="${n}" class="${days===n?'on':''}" aria-pressed="${days===n}">${name}</button>`).join('')}</div>
    <p class="rd-note">Последние ${days} дней, включая сегодня. Личные истории остаются в ленте.</p>
    <details class="nw-how"><summary>Как отбираем</summary><p class="rd-note">До пяти изменений в проектах и компаниях. Учитываем охват, новизну, разные виды подтверждений и дни наблюдений. Повторные посты не дают преимущества. Если были закрытия, отзывы, остановки или переход к убытку, показываем хотя бы один такой сюжет.</p></details>`;
}

export function createDigest(page, host) {
  let version=0, lastWorld='';
  const opened=new Set();
  const invalidate=()=>{version++;};
  page.cleanup(invalidate);
  page.on(host,'toggle',e=>{
    const key=e.target.closest('[data-story]')?.dataset.story;
    if (key && e.target.tagName==='DETAILS') {
      if (e.target.open) opened.add(key); else opened.delete(key);
    }
  },true);
  async function show(feed,days) {
    const ticket=++version;
    const w=R.world.value;
    const world=JSON.stringify([w?.world_id,w?.seed]);
    if (lastWorld!==world) opened.clear();
    lastWorld=world;
    const retry=document.activeElement?.id==='nw-retry';
    const restore=capture(feed);
    feed.setAttribute('aria-busy','true');
    feed.innerHTML=skeletonRows(4);
    try {
      const data=await get('/api/news/digest?days='+days);
      if (ticket!==version) return;
      const live=R.world.value;
      if (!data || data.days!==days || !Array.isArray(data.cards) || data.cards.length>5 ||
          (live && (Number(data.seed)!==live.seed || data.now_minutes!==live.now_minutes ||
            (data.world_id??null)!==(live.world_id??null)))) throw Error();
      const keys=new Set();
      const cards=data.cards.map(card=>{
        const key=card.kind+'-'+card.id;
        if (!validCard(card) || keys.has(key)) throw Error();
        keys.add(key);
        return story(card,opened);
      }).join('');
      feed.innerHTML=`<header class="nw-edition"><h2>Что изменилось за ${days===7?'неделю':'месяц'}</h2>
        <span>${esc(shortDate(data.start))} — ${esc(shortDate(data.end))}, ${esc(timeOf(data.end))}</span></header>`+
        (cards||emptyState('news','Спокойный выпуск','За этот период нет подтверждённых изменений для сводки. Отдельные события остались в ленте.'));
    } catch {
      if (ticket!==version) return;
      feed.innerHTML='<div class="rd-warning" role="alert">Не удалось собрать сводку. <button class="btn sm" id="nw-retry">Повторить</button></div>';
    }
    feed.removeAttribute('aria-busy');
    if (document.activeElement===document.body) {
      restore();
      if (retry && document.activeElement===document.body) feed.focus({preventScroll:true});
    }
  }
  return {show,invalidate};
}
