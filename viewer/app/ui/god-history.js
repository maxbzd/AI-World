// The editor owns the draft; this read-only dialog never writes into it.
import { $, esc } from '../core/util.js';
import { errText, post } from '../core/api.js';
import { icon } from './icons.js';

const names = {
  spend_time: 'Потратить время', buy: 'Покупка', message: 'Сообщение', transfer: 'Перевод',
  say: 'Разговор', post: 'Публикация', plan: 'Личный план', review: 'Пересмотр плана',
  initiative: 'Инициатива', apply: 'Отклик на вакансию', ask_raise: 'Просьба о повышении',
  move: 'Переезд', research: 'Изучение условий', leisure: 'Досуг', follow: 'Подписка',
  discovery: 'Исследование', society: 'Общественное дело', start_business: 'Открытие компании',
  collaborate: 'Приглашение в проект', project_reply: 'Ответ на приглашение', contribute: 'Работа над проектом',
  stop_project: 'Закрытие проекта', meet: 'Встреча', seek_funding: 'Поиск вложений', invest: 'Инвестиция',
  hire: 'Найм работника', advertise: 'Реклама', close_business: 'Закрытие компании', add_product: 'Новый товар',
  set_price: 'Изменение цены', travel: 'Поездка', apply_visa: 'Заявка на визу', apply_residence: 'Заявка на проживание',
  seek_foreign_job: 'Поиск работы за рубежом', relocate: 'Переезд в другой город', plan_move: 'План переезда',
  drop_move_plan: 'Отмена переезда', study_language: 'Изучение языка', apply_citizenship: 'Заявка на гражданство',
  date: 'Свидание', propose: 'Предложение брака', breakup: 'Расставание', create_group: 'Создание сообщества',
  join_group: 'Вступление в сообщество', leave_group: 'Выход из сообщества', create_work: 'Творческая работа',
  gift: 'Подарок', host_event: 'Приём гостей', buy_shares: 'Покупка акций', sell_shares: 'Продажа акций',
  list_company: 'Размещение акций', crime: 'Нарушение закона', see_doctor: 'Визит к врачу', plan_family: 'Планы о детях',
  quit: 'Увольнение', change_profession: 'Смена профессии', enroll: 'Запись на учёбу', drop_out: 'Прекращение учёбы',
  borrow: 'Заявка на кредит', repay: 'Погашение долга', deposit: 'Вклад', withdraw: 'Снятие со вклада',
  buy_home: 'Покупка жилья', sell_home: 'Продажа жилья', buy_property: 'Покупка недвижимости',
  sell_property: 'Продажа недвижимости', rent_out: 'Сдача в аренду', end_rent: 'Окончание аренды',
  move_into: 'Смена жилья', buy_car: 'Покупка автомобиля', sell_car: 'Продажа автомобиля',
  improvise: 'Собственная идея', noop: 'Без действия'
};
const assigned = {player:'Назначил игрок', mock:'Локальное решение · MockMind', other:'Решение жителя'};
const sources = {
  skill: 'Общий навык входит в рабочий уровень. Прирост на занятии считается отдельно, по теме. Более высокая база не гарантирует успеха.',
  effective: 'У рабочего уровня есть предел 100. Чем выше база, тем меньше добавка от темы. Ошибки снижают результат.',
  history: 'Это число записей дневника. Правка добавляет служебную запись, а не новое личное воспоминание.',
  schedule: 'Это график, а не подтверждение выхода на работу.',
  wage: 'Это ставка, а не выплата. При найме платит компания по своему календарю.',
  district: 'Новый район сам по себе не меняет работодателя.',
  cash: 'Остаток меняется также при покупках, доходах и списаниях.',
  'portrait.goals.short_term': 'Запись о цели не равна принятому плану.',
  'portrait.goals.long_term': 'Запись о цели не равна принятому плану.',
  'portrait.memories': 'Субъективная память не переписывает произошедшие события.'
};
const numeric = n => {
  // A small nonzero delta must never turn into a measured zero on screen.
  if (n && Math.abs(n)<0.0001) return n.toPrecision(3).replace('.',',');
  return n.toLocaleString('ru-RU',{maximumFractionDigits:4});
};
function showAction(a) {
  const label = a.label || names[a.kind] || a.kind;
  return `<li><b>${esc(label)}</b> · ${a.ok?'выполнено':'не выполнено'} · ${a.minutes} мин
    <details><summary>Запись №${a.seq} · ${esc(a.date)}</summary>
      <p>ActionResolved · ${esc(a.kind)}. ${a.player?'Назначение игрока.':''}</p>
      ${a.sessions.map(s=>`<p>Session · ${esc(s.subject)} · ${s.minutes} мин · Δ ${esc(s.change)}</p>`).join('')}
    </details>
    ${a.refusal ? `<p>${esc(a.refusal)}</p>` : ''}
    ${a.sessions.map(s=>`<p>Изменение уровня темы: <strong>${s.change > 0 ? '+' : ''}${esc(numeric(s.change))}</strong> · ${esc(s.note)}</p>`).join('')}
    ${a.study && !a.sessions.length?'<p>Занятие по теме не записано. Прирост не измерен.</p>':''}</li>`;
}
function receipt(data, fields, display) {
  const { turn, actions, other_edits, prior_actions } = data;
  const rows = data.fields.map(row=>{
    const current = fields.get(row.key);
    const scopeChanged = ['practice_cases','practice_ceiling'].includes(row.key) && current?.label!==row.label;
    const target = current && !row.unstable && !scopeChanged;
    const render = v => esc(typeof v==='number'?numeric(v):display(current, v));
    const value = (name, v) => `<div><dt>${name}</dt><dd>${render(v)}</dd></div>`;
    const tip = row.key.startsWith('practice.') ?
      'Без рабочих случаев предел тренировки равен 40. При успешном упражнении значение выше предела может снизиться до него.' :
      sources[row.key] || row.hint;
    const kind = !row.explicit ? (row.changed?'Связано с правкой':'Без изменения') : row.action ? 'Команда' : row.unstable ? 'Ввод' : row.changed ? 'Изменено' : 'Уже было так';
    return `<article class="gh-field" data-effect="${esc(row.key)}">
      <div class="gh-line">${target?`<button class="gh-link" data-property="${esc(row.key)}">${esc(row.label)} ${icon('external')}</button>`:`<b>${esc(row.label)}</b>`}<small>${kind}</small></div>
      ${row.unstable ? '<p>Позиция в списке могла измениться. Не сравниваем разные объекты.</p>':''}
      ${row.action || row.unstable ? (row.requested==null?'':`<p>Ввод: ${render(row.requested)}</p>`) : `
        <dl>${value('До',row.before)}${value('Сразу',row.after)}
        ${turn ? (row.missing ? '<div><dt>После хода</dt><dd>Недоступно</dd></div>' : value('После хода',row.next)) : '<div><dt>После хода</dt><dd>Ждём</dd></div>'}</dl>`}
      ${tip ? `<p>${esc(tip)}</p>` : ''}
      ${row.explicit && !row.action && !row.unstable && typeof row.requested==='number' ?
          `<details><summary>Точные числа · №${data.seq}</summary><p>Ввод: ${esc(row.requested)}. До: ${esc(row.before??'нет')}. Сразу: ${esc(row.after??'нет')}.${turn?' После хода: '+esc(row.next??'нет'):''}</p></details>`:''}
      ${scopeChanged ? '<p>Рабочая тема изменилась. Не сравниваем счётчики разных тем.</p>' : !current && !row.unstable ? '<p>Свойство недоступно в текущем выборе.</p>' : ''}
    </article>`;
  });
  return `<div class="gh-line"><span class="gw-kicker">ПРАВКА №${data.seq}</span><small>${esc(data.date)} · участников: ${data.count}</small></div>
    ${rows[0] || ''}
    <section class="gh-turn"><h3>${turn?'Следующий ход':'Ждём следующего хода'}</h3>
    ${turn?`<small>${esc(assigned[turn.source])} · №${turn.seq} · ${esc(turn.date)}</small>
      ${actions.length?`<ol>${actions.map(showAction).join('')}</ol>`:'<p>Решение есть, выполненных действий в этом блоке нет.</p>'}`:
       '<p>В журнале нет нового решения этого жителя. Это не нулевой результат. Запустите время и снова откройте историю.</p>'}
     ${other_edits.length?`<p class="gh-warn">Затем были и другие вмешательства: ${other_edits.map(n=>'№'+n).join(', ')}.</p>`:''}
     ${prior_actions?`<p>До решения отдельно записано действий: ${prior_actions}.</p>`:''}
     <details><summary>Как это проверено</summary>
       <p>Источник: журнал этого мира. Правка №${data.seq} · God. Сравниваем состояние до и после одной записи.${turn?` После хода: решение №${turn.seq} · Reflected и следующие подряд действия этого жителя по часам хода (ActionResolved) до №${data.last} включительно.`:''}</p>
       <p>Порядок событий не доказывает, что житель выбрал это из-за правки. Текущие свойства открываются по стрелке.</p>
     </details></section>
    ${rows.slice(1).join('')}`;
}

export function openHistory(host, snap, jump, display, markStale) {
  if (host.querySelector('.gh-dialog')) return;
  const fields = new Map(snap.fields.map(f=>[f.key,f]));
  const dialog = document.createElement('dialog');
  dialog.className = 'gw-review gh-dialog';
  dialog.setAttribute('aria-labelledby','gh-title');
  dialog.innerHTML = `<header><div class="gh-line"><div><span class="gw-kicker">РЕЖИМ БОГА　/　ЖУРНАЛ</span>
    <h2 id="gh-title">История правок</h2></div><button class="btn sm" data-dismiss>Закрыть</button></div>
    ${snap.targets.length===1 ? `<p>${esc(snap.names[0])} · №${snap.targets[0]}</p>` :
      `<label>Участник<select aria-label="Участник" class="input">${snap.targets.map((id,i)=>`<option value="${id}">${esc(snap.names[i])} · №${id}</option>`).join('')}</select></label>`}
    <small>Показываем, что было после правки, а не причину выбора. Черновик не учитывается.</small></header>
    <div class="gh-body" aria-live="polite"></div>`;
  host.append(dialog);
  const body = $('.gh-body',dialog);
  let ticket = 0, resident = snap.targets[0], cursors = [null], page, selected;
  const active = () => ticket && dialog.isConnected && dialog.open;
  const title = e => e.keys.map(k=>fields.get(k)?.label || (k==='meeting'?'Встреча':k)).join(', ') + (e.size>e.keys.length?'…':'');
  function paint(html) {
    body.innerHTML = html;
    body.scrollTop = 0;
  }
  function list() {
    const back = cursors.length>1?'<button class="btn sm" data-newer>Новее</button>':'';
    const more = page.before?'<button class="btn sm" data-older>Раньше</button>':'';
    paint(page.entries.length ? `<div class="gh-list">${page.entries.map(e=>`<button data-entry="${e.seq}">
      <small>№${e.seq} · ${esc(e.date)}${e.count>1?' · группа '+e.count:''}</small>
      <b>${esc(title(e))} ${icon('external')}</b></button>`).join('')}</div><div class="gh-line">${back}${more}</div>`:
      '<p>У этого жителя пока нет правок редактора или встреч.</p>');
  }
  async function load(seq) {
    const request=++ticket;
    selected=seq;
    paint('<p role="status">Сверяем с журналом…</p>');
    try {
      const data = await post('/api/god/editor/history',{
        targets:snap.targets, revision:snap.revision, resident, ...(seq?{seq}:{before:cursors.at(-1)})
      });
      if (!active() || request!==ticket) return;
      if (data?.resident!==resident || (seq && data.seq!==seq)) throw new Error('Ответ не совпадает с выбранной записью.');
      if (seq) {
        paint(`<button class="gh-link" data-back>← Все правки</button>${receipt(data,fields,display)}`);
        $('[data-back]',body).focus({preventScroll:true});
      } else { page=data; list(); }
    } catch(e) {
      if (!active() || request!==ticket) return;
      if(e.status===409)markStale();
      paint(e.status===409?'<p>Мир изменился. Закройте историю и перечитайте данные редактора.</p>':
        `<p role="alert">${esc(errText(e))}</p><button class="btn sm" data-retry>Повторить</button>`);
    }
  }
  dialog.addEventListener('close',()=>dialog.remove(),{once:true});
  dialog.addEventListener('change',e=>{
    if(e.target.matches('select')){resident=Number(e.target.value); cursors=[null]; load();}
  });
  dialog.addEventListener('click',e=>{
    const b=e.target.closest('button'); if(!b) return;
    const d=b.dataset;
    if ('dismiss' in d) dialog.close();
    else if ('property' in d) {dialog.close(); jump(d.property);}
    else if ('retry' in d) load(selected);
    else if ('entry' in d) load(Number(d.entry));
    else if ('back' in d) {list(); $(`[data-entry="${selected}"]`,body)?.focus();}
    else if ('older' in d && page.before) {cursors.push(page.before); load();}
    else if ('newer' in d && cursors.length>1) {cursors.pop(); load();}
  });
  dialog.showModal();
  load();
}
