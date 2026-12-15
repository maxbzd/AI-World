import { cityPlate } from './city-plate.js';
import { initiatives, rememberIdeas, restoreIdeas } from './resident-initiatives.js';
import { turnPanel, bindTurn } from './turn.js';
import { society, societyFilters } from './resident-society.js';
import { intentRu, thoughtRu } from '../core/intent-ru.js';
// Досье жителя: шапка с портретом и вкладки.
import { ls, esc, nf, nd, pct, uah, uahc, usd, compact, plural, count, clamp, shortDate, ruDate, signed } from '../core/util.js';
import { api, errText } from '../core/api.js';
import { R, resident, gender, isFemale } from '../core/store.js';
import { lifeTerms } from './resident-terms.js';
import { setPhoto, removePhoto, hasPhoto } from '../core/photos.js';
import { cityName, distName, countryName, profName, profOf, archName, archRu, archColor, LIFESTYLE, TIER, possName, BODY, TRAITS, langName, avatar } from '../core/dict.js';
import { radar, stackbar, legend, PALETTE } from '../charts/svg.js';
import { icon } from './icons.js';
import { openGod } from './god.js';
import { toast } from './toast.js';
import { go, route } from '../core/router.js';
import { SX } from '../core/social.js';
import { bankSection, educationSection, familySection, healthSection, lawSection, worksSection } from './resident-life.js';

const TABS = [['portrait', 'Портрет'], ['turn','Мой ход'], ['observe','Наблюдение'], ['ideas', 'Идеи'], ['money', 'Финансы'], ['ties', 'Связи'], ['life', 'Жизнь'], ['chron', 'Хроника']];
const cache = new Map();                    // id -> {d, version}
const ui = { tab: 'portrait' };

const sec = (title, inner, { sub = '', cls = '' } = {}) => `<section class="rs ${cls}"><h4>${title}${sub ? `<small>${sub}</small>` : ''}</h4>${inner}</section>`;
const chipList = (arr, cls = '') => (arr && arr.length ? `<div class="chips">${arr.map(x => `<span class="chip ${cls}">${esc(x)}</span>`).join('')}</div>` : '');
const para = t => (t ? `<p class="rp">${esc(t)}</p>` : '');
const fact = (k, v) => (v ? `<div class="fact"><span>${k}</span><b>${esc(v)}</b></div>` : '');
const meter = (label, v, max, color, fmt) => `<div class="mrow"><span>${label}</span><div class="meter" style="--v:${clamp(v / max) * 100};--c:${color}"><i></i></div><b class="num">${fmt ? fmt(v) : nd(v, 0)}</b></div>`;
const plain = v => {
  if (v == null) return '';
  if (Array.isArray(v)) return v.map(plain).join(', ');
  if (typeof v === 'object') return Object.entries(v).filter(([, x]) => x != null && x !== '').map(([k, x]) => `${k}: ${plain(x)}`).join(' · ');
  return String(v);
};
const permitText = p => (typeof p === 'object' && p ? `${countryName(p.country)}${p.allows_work === false ? ' · без права работы' : p.allows_work ? ' · можно работать' : ''}${p.years_to_citizenship ? ` · до гражданства ${nd(p.years_to_citizenship, 1)} л.` : ''}` : plain(p));
const isChild = d => (d.age ?? 99) < 18;
const empty = t => `<div class="dim" style="padding:4px 0">${esc(t)}</div>`;

/* ---------- вкладки ---------- */
function handset(d) {
  const dialog=document.createElement('dialog');
  dialog.className='resident-phone';
  document.body.append(dialog);
  dialog.onclose=()=>dialog.remove();
  function show(tab) {
    const messages=(d.mail||[]).map(m=>`<article><small>${esc(m.sender)} · ${esc(m.date)}</small>${para(m.text)}</article>`).join('');
    const posts=(d.social?.recent_posts||[]).map(m=>`<article><small>${esc(m.date)} · ♥ ${nf(m.likes)}</small>${para(m.text)}</article>`).join('');
    const contacts=(d.relations||[]).map(x=>`<article>${esc(x.name)} <button data-call="${x.id}" class="btn sm">Звонок</button></article>`).join('');
    dialog.innerHTML=`<div class="phone-top"><b>${esc(d.name)}</b><button class="btn sm" data-exit>Закрыть</button></div>
      <nav>${['Входящие','Посты','Контакты'].map((label,i)=>`<button class="btn sm ${tab===i?'primary':''}" data-mode="${i}">${label}</button>`).join('')}</nav>
      <div class="phone-scroll">${[messages,posts,contacts][tab]||empty('Пока пусто')}</div>
      ${tab===0?'<button class="btn" data-threads>Вся переписка →</button>':''}`;
  }
  dialog.onkeydown=e=>e.stopPropagation();
  dialog.onclick=async e=>{
    const b=e.target.closest('button');if(!b)return;
    if(b.hasAttribute('data-exit'))return dialog.close();
    if(b.hasAttribute('data-threads')){dialog.close();return go('chats',{a:d.id})}
    if(b.dataset.mode)return show(+b.dataset.mode);
    if(b.dataset.call){
      const id=+b.dataset.call;
      const text=prompt('Режим Бога · что произошло во время звонка? Оба собеседника запомнят разговор, близость вырастет на 0,1.')?.trim();
      if(!text)return;
      b.disabled=true;
      try{
        await api.god({targets:[d.id,id],ops:[{op:'meeting',text:'Телефонный разговор. '+text}]});
        document.dispatchEvent(new CustomEvent('aiw:god-applied'));
        toast.success('Разговор добавлен в память обоих жителей');dialog.close();
      }catch(err){b.disabled=false;toast.error('Не удалось позвонить',errText(err))}
    }
  };
  show(0);dialog.showModal();
}
function convictions(d) {
  if(!d.beliefs?.length)return '';
  return sec('Убеждения', `<div class="convictions">${d.beliefs.map(b=>`
    <article><div><b>${esc(b.title)}</b><span>${b.score} / 100</span></div>
    <div class="axis" aria-hidden="true"><i style="left:${b.score}%"></i></div>
    <strong>${esc(b.stance)}</strong><small>${esc(b.reason)}</small></article>`).join('')}</div>
    <details><summary>Что значат эти оценки?</summary>
    ${para('50 — нейтральная позиция. Доверие зависит от близких связей, конфликтов и расставаний. Снижение наличных и неплатежи усиливают стремление к запасу. Поездки и одобренные заявления поощряют перемены. Опыт влияет на решения, исходные черты характера сохраняются.')}</details>`);
}
function projects(d) {
  if (!d.projects?.length) return '';
  const labels = { invited:'Приглашение', active:'В работе', finished:'Готово', declined:'Отказ', stopped:'Остановлено' };
  const name = id => id === d.id ? d.name : resident(id)?.name || d.relations?.find(x => x.id === id)?.name || '№' + id;
  const card = p => {
    const person = p.team.find(id => id !== d.id);
    const authors = p.team.map((id,i) => meter(esc(name(id)), p.effort[i], 120, i ? '#74ccba':'#efa941', x => x + ' / 120 мин')).join('');
    const notes = p.entries.map(e => `<div class="draft-entry"><small>${esc(name(e.author))} · ${esc(e.date)} · ${e.minutes} мин</small>${para(e.text)}</div>`).join('');
    return `<article data-scene-project="${esc(p.id)}" tabindex="-1">
      <div><b>${esc(p.title)}</b><span>${labels[p.status]}</span></div>
      <small>${esc(p.updated)} · <button class="btn sm" data-r="${person}">${esc(name(person))} →</button></small>
      ${para(p.brief)}
      ${['active','finished'].includes(p.status) ? authors : ''}
      ${notes ? `<details data-keep="draft-${p.id}"><summary>Читать черновик · ${p.entries.length}</summary>${notes}</details>` : ''}
    </article>`;
  };
  const current = d.projects.filter(p => ['invited','active'].includes(p.status));
  const past = d.projects.filter(p => !current.includes(p));
  return sec('Совместные проекты', `<div class="convictions joint-drafts">${current.map(card).join('')}
    ${past.length ? `<details data-keep="archive" ${current.length ? '' : 'open'}><summary>Недавние проекты · ${past.length}</summary>${past.map(card).join('')}</details>` : ''}
    </div>`);
}

function memoryLine(text) {
  const [date,status,intent,...rest] = text.split(' · ');
  if (!['Отказ','Действие'].includes(status) || !intent) return para(text);
  const note = rest.join(' · ')
    .replace(/^already paid at the top of the scale for this work$/, 'зарплата уже на верхней границе для этой должности')
    .replace(/^wrote to (.+?): "(.*)"$/, 'сообщение для $1 «$2»')
    .replace(/^posted: (\d+) likes, (\d+) comments, (\d+) new followers$/, 'публикация · лайков $1, комментариев $2, новых подписчиков $3')
    .replace(/^met (.+) at (.+): it went well$/, 'удачная встреча · $1 · $2')
    .replace(/^met (.+) at (.+): it was awkward$/, 'неловкая встреча · $1 · $2')
    .replace(/^talked with (.+) and it went well$/, 'приятный разговор · $1')
    .replace(/^(.+) politely declined$/, '$1 · вежливый отказ');
  return `<div class="draft-entry"><small>${esc(date)} · ${status}</small>${para(intentRu(intent))}${para(note)}</div>`;
}

function agenda(d) {
  const plans = [...(d.plans || [])].sort((a,b) => a.due - b.due);
  if (!plans.length) return '';
  const cards = plans.map(p => {
    const person = d.relations?.find(x => x.id === p.to);
    const status = p.date < d.today ? 'Срок прошёл' : p.date === d.today ? 'Сегодня' : 'К сроку';
    const who = p.to == null ? 'Личная цель' : 'Обещание · ' + (person?.name || '#' + p.to);
    return `<article data-scene-promise="${esc(p.id)}" tabindex="-1">
      <div><b>${esc(who)}</b><span>${status} · ${esc(p.date)}</span></div>
      <strong>${esc(p.goal)}</strong>${para(p.next)}
      <small>Обновлений плана — ${p.steps}</small>
    </article>`;
  }).join('');
  return sec('Планы и обещания', `<div class="convictions">${cards}</div>`, {sub: plans.length});
}

function decisionContext(m) {
  const reason = {weekly:'План недели', distress:'Финансовые трудности', message:'Новое сообщение', deadline:'Срок по плану'}[m.reason];
  const mode = m.source === 'player' ? 'Ваш ход' : m.source === 'mock-v1' ? 'Встроенные правила · без ИИ' : m.source;
  const recalled = (m.recalled || []).map(memoryLine).join('');
  const lookup = m.lookup ? para('Поиск в архиве · ' + m.lookup + (recalled ? '' : ' · совпадений нет')) : '';
  return chipList([reason, mode].filter(Boolean)) + lookup + (recalled ?
    `<details><summary>Что было в памяти при решении</summary>
      ${para('До трёх воспоминаний из контекста решения.')}${recalled}</details>` : '');
}

function observe(d, selected) {
  const mind = d.reflection, home = d.residence || {};
  const frequency = [[1,'Каждую неделю'],[2,'Раз в две недели'],[4,'Раз в четыре недели'],[0,'Только местная логика решений']];
  const mail = (d.mail || []).map(m => `<li><b>${esc(m.sender)}</b> · ${esc(m.date)}${para(m.text)}</li>`).join('');
  return sec('Наблюдение', `<button class="btn sm" data-act="phone">Телефон</button> <button class="btn sm" data-act="watch">${d.observed?'★ Отписаться':'☆ Следить за событиями'}</button>
    <p class="rp">${esc(home.away ? cityName(home.away) : home.city)} · ${esc(distName(home.district))}</p>
    ${meter('Настроение',d.body?.mood||0,100,'#efa941')}${meter('Энергия',d.body?.energy||0,100,'#74ccba')}`)
    + (d.stipend?sec('Ежемесячная выплата',uahc(d.stipend)):'')
    + sec('Последнее решение', mind ? para(mind.date)+para(thoughtRu(mind.thought,mind.intents))+chipList(mind.intents.map(intentRu))+decisionContext(mind) : empty('Пока нет решений'))
    + society(d, selected)
    + projects(d)
    + agenda(d)
    + (d.expecting?.length ? sec('Ждёт ответа по обещанию', d.expecting.map(para).join('')) : '')
    + (d.episodes?.length ? sec('Личный опыт', `<details><summary>Недавние события · ${d.episodes.length}</summary>${d.episodes.map(memoryLine).join('')}</details>`) : '')
    + convictions(d)
    + sec('Долгая память', (d.portrait?.memories||[]).map((m,i)=>para(m)+`<button class="btn sm" data-act="memory" data-index="${i}">Изменить воспоминание</button>`).join('') || empty('Нет воспоминаний'))
    + sec('Входящие', mail ? `<ul class="diary">${mail}</ul>`:empty('Нет сообщений'))
    + sec('Плановые решения ИИ',`<select class="select" data-pace>${frequency.map(([n,t])=>`<option value="${n}" ${n===(d.attention??1)?'selected':''}>${t}</option>`).join('')}</select>
      <button class="btn sm" data-act="pace">Применить</button>${para('В остальные недели работает встроенная логика. Важные события и новые письма могут вызвать внеплановое решение. Настройка касается решений персонажа, другие запросы мира оплачиваются отдельно.')}`);
}

function tabPortrait(d, st) {
  const p = d.portrait, f = isFemale(d);
  if (!p) {
    return sec('Биография', para(d.facts || d.biography || '—')) +
      loveSection(d) + `<div class="notice">${icon('info')}<div><b>Подробный портрет ещё не написан.</b> Он появляется после команды <span class="mono">aiworld cast</span> — тогда здесь будут внешность, ум, характер, история, секреты и цели. Пока показана краткая сводка.</div></div>` +
      sec('Характер и тело', traitsAndBody(d));
  }
  const a = p.appearance || {}, m = p.mind || {}, ps = p.personality || {}, h = p.history || {}, dl = p.daily_life || {}, rl = p.relationships || {}, g = p.goals || {};
  const apFacts = [['Рост', a.height_cm ? `${nd(a.height_cm, 0)} см` : ''], ['Телосложение', a.build], ['Волосы', a.hair], ['Глаза', a.eyes], ['Кожа', a.skin], ['Лицо', a.face], ['Стиль', a.style], ['Голос', a.voice], ['Приметы', a.distinguishing]].filter(x => x[1]);
  let out = '';
  out += sec('Суть', `<blockquote class="essence">${esc(p.essence || p.biography || d.facts || '')}</blockquote>${p.biography && p.biography !== p.essence ? para(p.biography) : ''}`);
  out += loveSection(d);
  out += `<div class="two">${sec('Внешность', `${meter('Привлекательность', a.attractiveness ?? d.body?.appearance ?? 0, 100, '#ee8aa8')}${apFacts.length ? `<div class="facts">${apFacts.map(([k, v]) => fact(k, v)).join('')}</div>` : ''}`)}
    ${sec('Ум', `${meter('Интеллект', m.intelligence ?? 0, 100, '#6fa8e0')}<div class="facts">${fact('Образование', m.education)}${fact('Стиль обучения', m.learning_style)}${fact('Образ мышления', m.way_of_thinking)}</div>${m.talents?.length ? `<div style="margin-top:8px"><div class="dim" style="font-size:12px;margin-bottom:4px">Таланты</div>${chipList(m.talents, 'gold')}</div>` : ''}`)}</div>`;
  out += sec('Характер', `${para(ps.summary)}<div class="facts">${fact('Темперамент', ps.temperament)}${fact('Юмор', ps.humor)}${fact('Манера речи', ps.speech_style)}</div>
    <div class="trio">${ps.values?.length ? `<div><div class="lbl">Ценности</div>${chipList(ps.values, 'pos')}</div>` : ''}${ps.dreams?.length ? `<div><div class="lbl">Мечты</div>${chipList(ps.dreams, 'info')}</div>` : ''}${ps.fears?.length ? `<div><div class="lbl">Страхи</div>${chipList(ps.fears, 'neg')}</div>` : ''}${ps.flaws?.length ? `<div><div class="lbl">Недостатки</div>${chipList(ps.flaws, 'neg')}</div>` : ''}${ps.quirks?.length ? `<div><div class="lbl">Странности</div>${chipList(ps.quirks)}</div>` : ''}</div>`);
  const hist = [['Детство', h.childhood], ['Семья', h.family], ['Путь в образовании', h.education_path], ['Карьера', h.career], ...(h.turning_points || []).map(t => ['Поворотный момент', t])].filter(x => x[1]);
  if (hist.length) out += sec('История', `<ol class="timeline">${hist.map(([k, t]) => `<li><i></i><div><b>${esc(k)}</b><p>${esc(t)}</p></div></li>`).join('')}</ol>`);
  const daily = [['Дом', dl.home], ['Вкусы', dl.tastes], ['Гардероб', dl.wardrobe]].filter(x => x[1]);
  if (daily.length || dl.habits?.length || dl.hobbies?.length) out += sec('Повседневность', `<div class="facts">${daily.map(([k, v]) => fact(k, v)).join('')}</div>${dl.hobbies?.length ? `<div class="lbl">Увлечения</div>${chipList(dl.hobbies)}` : ''}${dl.habits?.length ? `<div class="lbl">Привычки</div>${chipList(dl.habits)}` : ''}`);
  const rels = [['Личная жизнь', rl.love_life], ['Друзья', rl.friends], ...(rl.family_members || []).map(x => ['Семья', x])].filter(x => x[1]);
  if (rels.length) out += sec('Отношения', `<div class="facts">${rels.map(([k, v]) => fact(k, v)).join('')}</div>`);
  if (g.short_term?.length || g.long_term?.length) out += sec('Цели', `<div class="two">${g.short_term?.length ? `<div><div class="lbl">Ближайшие</div><ul class="bul">${g.short_term.map(x => `<li>${esc(x)}</li>`).join('')}</ul></div>` : ''}${g.long_term?.length ? `<div><div class="lbl">Долгосрочные</div><ul class="bul">${g.long_term.map(x => `<li>${esc(x)}</li>`).join('')}</ul></div>` : ''}</div>`);
  if (p.secrets?.length) out += sec('Секреты', st.secret ? `<ul class="bul secret-list">${p.secrets.map(x => `<li>${esc(x)}</li>`).join('')}</ul><button class="btn sm ghost" data-act="secret">скрыть</button>` : `<div class="secret-hide">${icon('eye')}<span>${count(p.secrets.length, 'секрет', 'секрета', 'секретов')} скрыто от посторонних глаз</span><button class="btn sm" data-act="secret">показать</button></div>`);
  out += sec('Характер по Big Five и состояние тела', traitsAndBody(d));
  return out;
}
function traitsAndBody(d) {
  const SHORT = { openness: 'Откр.', conscientiousness: 'Добр.', extraversion: 'Экстр.', agreeableness: 'Дружел.', neuroticism: 'Нейрот.' };
  const items = TRAITS.map(([k, l]) => ({ key: k, label: SHORT[k], full: l, value: d.traits?.[k] ?? 0 }));
  return `<div class="two"><div class="center">${radar(items, { size: 230 })}</div><div>${BODY.map(([k, l, c]) => meter(l, d.body?.[k] ?? 0, 100, c)).join('')}<hr class="sep" style="margin:10px 0">${items.map(i => meter(i.full, i.value, 1, '#6fa8e0', v => nd(v, 2))).join('')}</div></div>`;
}

function marketSection(d) {
  const market = d.local_market;
  if (!market?.prices?.length && !market?.wage) return '';
  const labels = {
    coffee_cafe: 'Капучино', cinema_ticket: 'Кино · билет', gym_membership_month: 'Спортзал · месяц',
    internet_home_month: 'Домашний интернет · месяц', mobile_plan_month: 'Мобильная связь · месяц',
    transit_pass_month: 'Проездной · месяц', fast_food_meal: 'Обед в фастфуде',
    cigarettes_pack: 'Сигареты · пачка', dentist_filling: 'Пломба', laptop: 'Ноутбук',
    smartphone: 'Смартфон', groceries_week: 'Продукты · неделя'
  };
  const wage = market.wage;
  const scope = {city: 'город', region: 'регион', proxy: 'сопоставимая выборка'};
  const benchmark = wage ? `<div class="kv big"><span>Зарплата по профессии · ${scope[wage.scope] || 'оценка'}</span><b class="num">${uah(wage.uah)} / мес</b></div>` : '';
  const prices = [...market.prices].sort((a,b) => (labels[a.category] || a.category).localeCompare(labels[b.category] || b.category, 'ru')).map(p => `<div class="kv"><span>${esc(labels[p.category] || p.category)}</span><b class="num">${uahc(p.uah)}</b></div>`).join('');
  return sec('Цены в городе · ' + esc(cityName(d.residence.city_id)), benchmark + prices +
    '<p class="rp dim">Ориентиры для стандартных товаров и услуг в гривнах. За основу взяты данные 2019 года с поправкой на игровую инфляцию. Сумма чека зависит от места и качества покупки.</p>');
}

// Older saved snapshots and older servers do not have the optional projection.
function workTerms(wk) {
  const d = wk.duties;
  if (!d) return '';
  const row = (key, val) => val ? `<div class="kv"><span>${key}</span><b>${esc(val)}</b></div>` : '';
  const last = d.last_primary;
  const payer = last?.payer || (last?.company != null ? 'Компания' : 'Внешняя выплата');
  return [
    row('Сфера', d.skill ? `${d.skill} · ${nd(d.level, 0)} / 100` : ''),
    row('Где', d.city ? `${cityName(d.city)}${d.remote ? ' · удалённо' : ''}` : ''),
    row('График', wk.occupation ? '' : d.schedule),
    row('Сегодня по графику', d.schedule ? `${d.minutes_today} мин` : ''),
    row('Источник', d.source),
    row('Последнее начисление', last ? `${ruDate(last.date)} · ${payer} · ${uah(last.net_uah)}` : ''),
    row('Заказы в работе', d.main_orders ? String(d.main_orders) : ''),
    row('Подработка', d.side_orders ? `Активных заказов: ${d.side_orders}` : ''),
    row('Хобби', d.channel_hobby ? 'Личный канал о городе' : ''),
    row('Приоритет', d.motive)
  ].join('');
}

function tabMoney(d) {
  const f = d.finance, wk = d.work;
  const comps = [['Наличные', f.cash_uah, '#6fa8e0'], ['Свои бизнесы', f.own_businesses_uah, '#e7b552'], ['Доли в чужих', f.stakes_uah, '#b58ce6'], ['Жильё', f.home_uah, '#49c68f']].map(c => ({ label: c[0], value: c[1], color: c[2], fmt: uah(c[1]) }));
  const earned = [['Зарплата', f.earned_wages_uah, '#49c68f'], ['Дивиденды', f.earned_dividends_uah, '#e7b552'], ['Блог', f.earned_creator_uah, '#b58ce6'], ['Выплаты бизнеса', f.earned_business_payout_uah, '#6fa8e0']];
  const eSum = earned.reduce((a, c) => a + c[1], 0), spent = f.spent_living_uah + f.spent_consumption_uah;
  let out = sec('Капитал', `<div class="nw"><b class="num">${uah(f.net_worth_uah)}</b><span class="dim num">≈ ${usd(f.net_worth_usd)} · курс ${nd(f.usd_rate, 2)}</span></div>${stackbar(comps, { height: 12 })}<div style="margin-top:10px">${legend(comps)}</div>`);
  out += `<div class="two">${sec('Доход за всё время', `<div class="kv big"><span>Итого</span><b class="pos num">${uah(eSum)}</b></div>${earned.map(c => `<div class="kv"><span><i class="dot" style="--c:${c[2]}"></i> ${c[0]}</span><b class="num">${uah(c[1])}</b></div>`).join('')}`)}
    ${sec('Расходы и баланс', `<div class="kv big"><span>Итого</span><b class="num">${uah(spent)}</b></div><div class="kv"><span>Жильё и еда</span><b class="num">${uah(f.spent_living_uah)}</b></div><div class="kv"><span>Покупки</span><b class="num">${uah(f.spent_consumption_uah)}</b></div><div class="kv"><span>Пик наличных</span><b class="num">${uah(f.peak_cash_uah)}</b></div><div class="kv"><span>Баланс</span><b class="num ${eSum - spent >= 0 ? 'pos' : 'neg'}">${eSum - spent >= 0 ? '+' : ''}${uah(eSum - spent)}</b></div>`)}</div>`;
  out += bankSection(d);
  out += marketSection(d);
  if (isChild(d) && !wk.profession && !wk.wage_uah) out += sec('Занятость', `<div class="notice">${icon('info')}<div><b>Ребёнок.</b> Своей работы и зарплаты нет — расходы на содержание несут родители.</div></div>`);
  else out += sec('Работа', `<div class="kv"><span>Профессия</span><b>${esc(wk.occupation ? wk.profession : profName(wk.profession))}</b></div>${wk.occupation ? `<div class="kv"><span>График</span><b>${esc(({full_time:'Будни · 8 часов',part_time:'Будни · 4 часа',shifts:'Смены 2/2',freelance:'По заказам · без оклада'})[wk.occupation.schedule])}</b></div>` : ''}${workTerms(wk)}<div class="kv"><span>${wk.duties && !wk.duties.schedule ? 'Выплата' : 'Зарплата'}</span><b class="num">${wk.wage_uah ? uah(wk.wage_uah) + ' / мес' : '—'}</b></div><div class="kv"><span>Работодатель</span><b>${wk.employer ? `<button class="ent" data-c="${wk.employer.id}">${esc(wk.employer.name)}</button>` : '—'}</b></div><div class="kv"><span>Образ жизни</span><b>${esc(LIFESTYLE[d.lifestyle] || d.lifestyle || '—')}</b></div><div class="kv"><span>Навык</span><b class="num">${nd(d.skill, 0)} / 100</b></div>`);
  if ((d.businesses || []).length) out += sec('Свои бизнесы', d.businesses.map(b => `<button class="biz-row${b.open ? '' : ' closed'}" data-c="${b.id}"><span class="dot" style="--c:${archColor(b.archetype)}"></span><div class="grow"><b>${esc(b.name)}</b><small>${esc(archRu(b))} · основан ${shortDate(b.founded)}${b.open ? '' : ' · закрыт ' + shortDate(b.closed)} · штат ${b.staff}</small></div><div class="right"><b class="num">${uahc(b.value_uah)}</b><small class="num">выручка ${uahc(b.revenue_last_uah)} · <span class="${b.profit_last_uah >= 0 ? 'pos' : 'neg'}">${b.profit_last_uah >= 0 ? '+' : ''}${uahc(b.profit_last_uah)}</span></small></div></button>`).join(''));
  if ((d.stakes || []).length) out += sec('Доли в чужих бизнесах', d.stakes.map(s => `<button class="biz-row${s.open ? '' : ' closed'}" data-c="${s.id}"><span class="dot" style="--c:#b58ce6"></span><div class="grow"><b>${esc(s.name)}</b><small>доля ${nd(s.pct, 1)}%${s.open ? '' : ' · закрыт'}</small></div><div class="right"><b class="num">${uahc(s.value_uah)}</b></div></button>`).join(''));
  return out;
}

function loveSection(d) {
  const l = d.love; if (!l) return '';
  const f = isFemale(d);
  const paired = !!l.partner;
  const stCls = /married/i.test(l.status) ? 'gold' : paired ? 'love' : /divorced|widowed/i.test(l.status) ? 'neg' : '';
  const together = l.since ? daysBetweenIso(l.since, R.world.value?.date) : null;
  let out = `<div class="lv-head"><span class="chip lg ${stCls}">${icon('love')}${esc(l.status_ru || '—')}</span>`;
  if (l.partner) out += `<button class="lv-partner" data-r="${l.partner.id}">${avatar(l.partner.name, 26)}<span>${esc(l.partner.name)}</span></button>`;
  if (l.since && l.partner) out += `<span class="lv-since">вместе с ${shortDate(l.since)}${together != null && together >= 0 ? ` · ${durationRu(together)}` : ''}</span>`;
  out += '</div>';
  if (l.adult) {
    out += `<div class="mini-kpis four"><div><b class="num">${nf(l.intimacy_total)}</b><small>близостей всего</small></div><div><b class="num">${nf(l.partners_total)}</b><small>${plural(l.partners_total, 'партнёр', 'партнёра', 'партнёров')}</small></div><div><b class="num">${nf(l.marriages)}</b><small>${plural(l.marriages, 'брак', 'брака', 'браков')}</small></div><div><b class="num">${nf(l.breakups)}</b><small>${plural(l.breakups, 'расставание', 'расставания', 'расставаний')}</small></div></div>`;
    const dsi = l.days_since_intimacy;
    out += l.never_observed
      ? `<div class="lv-last never"><span class="ico">${icon('love')}</span><div><b>За время наблюдения ни разу</b><small>наблюдение идёт ${durationRu(dsi)}</small></div></div>`
      : `<div class="lv-last"><span class="ico">${icon('love')}</span><div><b>Последний раз ${dsi <= 0 ? 'сегодня' : dsi === 1 ? 'вчера' : `${nf(dsi)} ${plural(dsi, 'день', 'дня', 'дней')} назад`}</b><small>${ruDate(l.last_intimacy)}</small></div></div>`;
  } else if (l.partners_total || l.marriages || l.breakups) {
    out += `<div class="dim" style="font-size:var(--fs-sm)">Подробности личной жизни скрыты: ${f ? 'несовершеннолетняя' : 'несовершеннолетний'}.</div>`;
  }
  return sec('Личная жизнь', out);
}
const daysBetweenIso = (a, b) => { const x = Date.parse(String(a).slice(0, 10)), y = Date.parse(String(b || '').slice(0, 10)); return Number.isFinite(x) && Number.isFinite(y) ? Math.round((y - x) / 864e5) : null; };
const durationRu = n => (n >= 365 ? `${nd(n / 365.25, 1)} ${plural(Math.round(n / 365.25 * 10) / 10, 'год', 'года', 'лет')}` : n >= 31 ? `${Math.round(n / 30.4)} мес.` : `${nf(n)} ${plural(n, 'день', 'дня', 'дней')}`);

function tabTies(d) {
  const so = d.social, rels = [...(d.relations || [])].sort((a, b) => b.closeness - a.closeness);
  const friends = rels.filter(r => r.closeness > 0.15).slice(0, 14), foes = rels.filter(r => r.closeness < -0.1).sort((a, b) => a.closeness - b.closeness).slice(0, 10);
  const rest = rels.filter(r => !friends.includes(r) && !foes.includes(r)).slice(0, 12);
  const rb = (r, cls) => `<button class="rel ${cls}" data-r="${r.id}">${avatar(r.name, 24)}<span class="ellipsis">${esc(r.name)}</span><small class="num">${r.closeness > 0 ? '+' : ''}${nd(r.closeness, 2)}</small></button>`;
  let out = sec('Отношения', `<div class="rels">${friends.length ? `<div class="lbl">Друзья</div>` + friends.map(r => rb(r, 'fri')).join('') : ''}${foes.length ? `<div class="lbl">Недруги</div>` + foes.map(r => rb(r, 'foe')).join('') : ''}${rest.length ? `<div class="lbl">Знакомые</div>` + rest.map(r => rb(r, '')).join('') : ''}${rels.length ? '' : empty('Связей пока нет.')}</div>`, { sub: `${rels.length} ${plural(rels.length, 'связь', 'связи', 'связей')}` });
  out += sec('Соцсеть', `<div class="mini-kpis"><div><b class="num">${nf(so.followers)}</b><small>подписчиков</small></div><div><b class="num">${nf(so.following)}</b><small>подписок</small></div><div><b class="num">${nf(so.likes)}</b><small>лайков</small></div><div><b class="num">${nf(so.posts)}</b><small>постов</small></div><div><b class="num">${nf(so.messages_sent)}/${nf(so.messages_received)}</b><small>сообщений</small></div><div><b class="num">${nf(so.peak_followers)}</b><small>пик подписчиков</small></div></div>
    <div class="row" style="margin:8px 0">${so.posts ? `<button class="btn sm" data-go="social" data-gp="a=${d.id}">Все посты</button>` : ''}${(so.messages_sent || so.messages_received) ? `<button class="btn sm" data-go="chats" data-gp="a=${d.id}">Переписки</button>` : ''}</div>
    ${(so.recent_posts || []).length ? so.recent_posts.map(p => `<div class="post"><p>${esc(p.text)}</p><small class="dim">${shortDate(p.date)} · ${icon('heart')} ${p.likes} · ${icon('comment')} ${p.comments}</small></div>`).join('') : empty('Постов пока нет.')}`);
  return out;
}

function tabLife(d) {
  const lg = d.legal, res = d.residence;
  let out = familySection(d) + healthSection(d) + educationSection(d, { child: isChild(d) }) + worksSection(d) + lawSection(d);
  out += sec('Гражданство и документы', `<div class="two"><div>
      <div class="kv"><span>Гражданство</span><b>${esc(countryName(lg.citizenship) || lg.citizenship_name)}</b></div>
      <div class="kv"><span>Вид на жительство</span><b>${lg.permit ? esc(permitText(lg.permit)) : 'нет'}</b></div>
      <div class="kv"><span>Виза до</span><b>${esc(lg.visitor_until || '—')}</b></div>
      <div class="kv"><span>Предложение работы</span><b>${lg.offer ? esc(plain(lg.offer)) : '—'}</b></div></div><div>
      <div class="kv"><span>Дела одобрены</span><b class="pos num">${lg.cases_approved}</b></div>
      <div class="kv"><span>Отказы</span><b class="num ${lg.cases_refused ? 'neg' : ''}">${lg.cases_refused}</b></div>
      <div class="kv"><span>Депортации</span><b class="num ${lg.deportations ? 'neg' : ''}">${lg.deportations}</b></div>
      <div class="kv"><span>Поездок / переездов</span><b class="num">${d.mobility?.trips ?? 0} / ${d.mobility?.moves ?? 0}</b></div></div></div>
    ${(lg.visas || []).length ? chipList(lg.visas.map(v => 'виза: ' + plain(v)), 'info') : ''}${(lg.open_cases || []).length ? chipList(lg.open_cases.map(v => 'дело: ' + plain(v)), 'neg') : ''}`);
  out += sec('Где живёт', `<div class="kv"><span>Город</span><b>${esc(cityName(res.city_id || res.city))}</b></div><div class="kv"><span>Район</span><b>${esc(distName(res.district))}</b></div><div class="kv"><span>Жильё</span><b>${res.owns_home ? 'своё' : 'съёмное'}</b></div>${res.away ? `<div class="kv"><span>Сейчас в поездке</span><b>${esc(cityName(res.away))}</b></div>` : ''}`);
  out += sec('Языки', (d.languages || []).length ? d.languages.map(l => meter(esc(l.name || langName(l.code)), l.level, 1, '#62cfd6', v => Math.round(v * 100) + '%')).join('') : empty('нет данных'));
  out += sec('Имущество', (d.possessions || []).length ? `<div class="chips">${d.possessions.map(p => `<span class="chip" data-tip="с ${shortDate(p.since)}">${esc(possName(p.category))} · ${esc(TIER[p.tier] || p.tier)}</span>`).join('')}</div>` : empty('Ничего не куплено.'));
  out += sec('Знания', (d.knowledge || []).length ? `<ul class="bul">${d.knowledge.slice(0, 12).map(k => `<li>${esc(k)}</li>`).join('')}</ul>` : empty('нет'), { sub: String((d.knowledge || []).length) });
  return out;
}

function tabChron(d, st) {
  const tl = d.timeline || [], show = st.tl ? tl : tl.slice(0, 25);
  const diary = [...(d.diary || [])].slice(-24).reverse();
  return sec('Хроника жизни', `<ul class="tl">${show.map(t => `<li><i>${esc(t.icon || '•')}</i><time class="num">${shortDate(t.date)}</time><span>${esc(thoughtRu(t.text))}</span></li>`).join('') || '<li><span class="dim">пока пусто</span></li>'}</ul>${tl.length > 25 ? `<button class="btn sm" data-act="tl" style="margin-top:8px">${st.tl ? 'свернуть' : `показать все · ${tl.length}`}</button>` : ''}`, { sub: `${tl.length} записей` })
    + sec('Дневник', `<ul class="diary">${diary.length ? diary.map(t => `<li>${esc(t)}</li>`).join('') : '<li class="dim">пусто</li>'}</ul>`);
}

/* ---------- сборка ---------- */
function header(d, wr) {
  const f = d.finance, so = d.social;
  const terms = lifeTerms(d), alive = d.alive !== false;
  const res = d.residence;
  const where = `${cityName(res.city_id || res.city)}${res.district && res.district !== res.city_id && res.district !== 'center' ? ' · ' + distName(res.district) : ''}`;
  const headline = d.portrait?.headline;
  const nPosts = so.posts || 0, nMsg = (so.messages_sent || 0) + (so.messages_received || 0);
  return `<div class="rh" style="${cityPlate(res.city_id || res.city)}">
    <div class="rh-av"><button class="rh-photo" data-act="photo" title="${hasPhoto(d.id) ? 'Заменить фото' : 'Добавить фото'} (можно перетащить файл сюда)" aria-label="Фото">${avatar(d.name, 84, alive, true)}<span class="rh-cam">${icon('camera')}</span></button></div>
    <div class="rh-main">
      <h2>${esc(d.name)}</h2>
      <div class="chips" style="margin:6px 0 8px">
        <span class="chip ${alive ? 'pos' : 'neg'}">${alive ? terms.alive : terms.dead + (d.died ? (terms.label ? ' ' : ' · ') + shortDate(d.died) : '')}</span>
        <span class="chip">${terms.label ? terms.label + ', ' : ''}${d.age} ${plural(d.age, 'год', 'года', 'лет')}</span>
        <span class="chip ${isChild(d) && !d.work?.profession ? '' : 'gold'}">${esc(profOf(d.work?.profession, d.age))}</span>
        <span class="chip">${icon('pin')}${esc(where)}</span>
        ${d.love && d.love.status_ru && (d.love.adult || d.love.partner) ? `<span class="chip ${d.love.partner ? 'love' : ''}">${icon('love')}${esc(d.love.status_ru)}</span>` : ''}
        ${res.away ? `<span class="chip info">в поездке: ${esc(cityName(res.away))}</span>` : ''}
      </div>
      ${headline ? `<p class="rh-headline">${esc(headline)}</p>` : `<p class="rh-headline dim">${d.born ? terms.born + ' ' + shortDate(d.born) + ' · ' : ''}№${d.id}</p>`}
    </div></div>
    <div class="rh-kpis">
      <div><b class="num gold">${uahc(f.net_worth_uah)}</b><small>капитал</small></div>
      <div><b class="num">${nf(so.followers)}</b><small>подписчиков</small></div>
      <div><b class="num">${nf((d.relations || []).length)}</b><small>связей</small></div>
      <div><b class="num">${nd(d.body?.mood ?? 0, 0)}%</b><small>настроение</small></div>
    </div>
    <div class="rh-actions">
      <button class="btn god-btn danger" data-act="god">${icon('bolt')}Режим Бога</button>
      ${nPosts ? `<button class="btn" data-go="social" data-gp="a=${d.id}">${icon('social')}Посты · ${nPosts}</button>` : ''}
      ${nMsg ? `<button class="btn" data-go="chats" data-gp="a=${d.id}">${icon('chats')}Переписки</button>` : ''}
      <button class="btn" data-act="photo">${icon('camera')}${hasPhoto(d.id) ? 'Заменить фото' : 'Добавить фото'}</button>
      ${hasPhoto(d.id) ? '<button class="btn" data-act="photo-del">Убрать фото</button>' : ''}
    </div>`;
}

export function mountResident(host, id, { setTitle, resume } = {}) {
  let selected = route.page === 'people' ? ls.get('peopleFilters', {}).status : null;
  if (['has_plans','has_projects','has_drafts','has_promises'].includes(selected) || societyFilters.some(([key]) => key === selected)) {
    ui.tab = 'observe';
  }
  const takeScene = route.page==='overview' && Number(route.params.owner)===id && ['promise','project'].includes(route.params.scene) &&
    /^\d+$/.test(route.params.line||'') ? { kind: route.params.scene, ref: route.params.line } : null;
  let jumpPending = Boolean(takeScene);
  if (takeScene) ui.tab = 'observe';
  if (resume && (resume.id !== id || resume.seed !== R.world.value?.seed)) resume = null;
  if (resume) ui.tab = 'ideas';
  let showSociety = !resume && societyFilters.some(([key]) => key === selected);
  const st = { secret: false, tl: false, d: null, err: null, loading: true, stale: false };
  let dead = false, lastDate = R.world.value?.date, scrollRestore = null;
  let request = 0, seed = R.world.value?.seed;
  const expandedState = () => new Map([...host.querySelectorAll('details[data-keep]')].map(el => [el.dataset.keep, el.open]));
  let ideasView = resume?.ideas;
  const checkpoint = () => ui.tab === 'ideas' && st.d ? { id, seed, ideas: rememberIdeas(host) } : null;

  const render = () => {
    if (dead) return;
    const d = st.d;
    if (st.err) { host.innerHTML = `<div class="rs"><div class="errbox"><div class="grow"><b>Не удалось загрузить досье.</b><div style="margin-top:2px">${esc(st.err)}</div></div><button class="btn sm" data-act="retry">Повторить</button></div></div>`; return; }
    if (!d) {
      const quick = resident(id);
      const nm = quick?.name || `№${id}`;
      host.innerHTML = `<div class="rh" style="${cityPlate(quick?.city)}"><div class="rh-av">${avatar(nm, 84, quick?.alive !== false)}</div><div class="rh-main"><h2>${esc(nm)}</h2>${quick ? `<div class="chips" style="margin-top:6px"><span class="chip">${esc(profOf(quick.profession, quick.age))}</span><span class="chip">${esc(cityName(quick.city))}</span></div>` : ''}</div></div><div style="padding:24px"><span class="skel line" style="width:80%"></span><span class="skel line" style="width:92%"></span><span class="skel line" style="width:60%"></span><span class="skel block" style="margin-top:16px"></span></div>`;
      return;
    }
    setTitle?.(`Досье · ${d.name}${st.stale ? ' · данные не обновлены' : ''}`);
    const focusTab = host.querySelector('.dr-tabs button:focus');
    ideasView = rememberIdeas(host) ?? ideasView;
    const backToIdeas = ui.tab === 'ideas' && ideasView;
    const tabs = `<div class="tabs dr-tabs" role="tablist">${TABS.map(([k, l]) => `<button role="tab" data-tab="${k}" class="${ui.tab === k ? 'on' : ''}" aria-selected="${ui.tab === k}">${l}</button>`).join('')}</div>`;
    const content = ui.tab === 'turn' ? turnPanel(d,st) : ui.tab === 'observe' ? observe(d, selected) : ui.tab === 'ideas' ? initiatives(d, !ideasView?.expanded.size) : ui.tab === 'portrait' ? tabPortrait(d, st) : ui.tab === 'money' ? tabMoney(d) : ui.tab === 'ties' ? tabTies(d) : ui.tab === 'life' ? tabLife(d) : tabChron(d, st);
    const body = host.closest('.dr-body') || host;
    const expanded = backToIdeas ? ideasView.expanded : expandedState();
    const stale = st.stale ? '<div class="notice" role="status">Не удалось обновить досье. Показаны предыдущие данные. <button class="btn sm" data-act="retry">Повторить</button></div>' : '';
    host.innerHTML = header(d) + tabs + `<div class="dr-content">${stale}${content}</div>`;
    if (ui.tab==='turn') bindTurn(host,st,()=>{scrollRestore=body.scrollTop; render()},load);
    for (const node of host.querySelectorAll('details[data-keep]')) {
      if (expanded.has(node.dataset.keep)) node.open = expanded.get(node.dataset.keep);
    }
    if (backToIdeas) restoreIdeas(host, ideasView, focusTab);
    else if (scrollRestore != null) body.scrollTop = scrollRestore;
    scrollRestore = null;
    const active = host.querySelector('.dr-tabs button.on');
    const strip = active.parentElement;
    if (active.offsetLeft + active.offsetWidth > strip.clientWidth)
      strip.scrollLeft = active.offsetLeft - (strip.clientWidth - active.offsetWidth) / 2;
    if (focusTab) active.focus({ preventScroll: true });
    if (jumpPending && !st.loading && ui.tab === 'observe') {
      jumpPending = false;
      const target = host.querySelector(`[data-scene-${takeScene.kind}="${takeScene.ref}"]`);
      // A card may become historical while a drawer is opening. Show the recorded entry,
      // never a different current story. If gone, the existing Observation tab is safe.
      const detail=target?.closest('details');
      if(detail)detail.open=true;
      (target||active).focus({preventScroll:true});
      target?.scrollIntoView({block:'nearest',behavior:'instant'});
    }
    if (showSociety && !st.loading && ui.tab === 'observe') {
      showSociety = false;
      host.querySelector('.society')?.scrollIntoView({ block:'start' });
    }
  };

  const load = async (silent) => {
    const current = ++request;
    if (!silent) { st.loading = true; st.err = null; render(); }
    try {
      const d = await api.resident(id); if (dead || current !== request) return;
      if (d?.id !== id) { st.d = null; throw new Error('Сервер не передал досье этого жителя.'); }
      st.d = d; st.err = null; st.stale = false;
      cache.set(id, { d, version: R.world.version });
    } catch (e) {
      if (dead || current !== request) return;
      cache.delete(id);
      if (!st.d || e.status === 404) {
        st.d = ideasView = null;
        setTitle?.(`Досье · №${id}`);
        st.err = e.status === 404 ? 'Житель не найден.' : errText(e);
      } else st.stale = true;
    }
    st.loading = false;
    scrollRestore = silent && st.d ? host.scrollTop : null;
    render();
  };

  host.onclick = e => {
    const source = e.target.closest('.ideas [data-source]');
    if (source) {
      const target = host.querySelector(`[data-keep="idea-${source.dataset.source}"]`);
      if (target) {
        target.open = true;
        target.querySelector('summary').focus({ preventScroll: true });
        target.scrollIntoView({ block: 'start' });
      }
      return;
    }
    const panel = e.target.closest('[data-soc]');
    if (panel) {
      selected = panel.dataset.soc;
      const body = host.closest('.dr-body') || host;
      const top = body.scrollTop;
      host.querySelector('.society').outerHTML = society(st.d, selected);
      body.scrollTop = top;
      host.querySelector('[data-soc][aria-pressed=true]')?.focus({preventScroll:true});
      return;
    }
    const t = e.target.closest('[data-tab]');
    if (t) {
      if (ui.tab === t.dataset.tab) return;
      ui.tab = t.dataset.tab;
      const restoring = ui.tab === 'ideas' && ideasView;
      render();
      if (!restoring) host.scrollTop = Math.min(host.scrollTop, host.querySelector('.dr-tabs').offsetTop);
      return;
    }
    const a = e.target.closest('[data-act]'); if (!a) return;
    const act = a.dataset.act;
    if(act==='phone')return handset(st.d);
    if(act==='memory'){
      const replace=+a.dataset.index;
      const text=prompt('Новое воспоминание. Записи дневника останутся в истории.',st.d.portrait.memories[replace])?.trim();
      if(!text)return;
      api.god({targets:[id],ops:[{op:'memory',replace,text}]}).then(()=>load(true)).catch(err=>toast.error('Не удалось изменить память',errText(err)));
      return;
    }
    if (act === 'watch' || act === 'pace') {
      const operation = act === 'watch' ? {op:'observe',enabled:!st.d.observed} : {op:'attention',weeks:+host.querySelector('[data-pace]').value};
      a.disabled=true;
      api.god({targets:[id],ops:[operation]}).then(async()=>{
        await load(true);
        await R.world.load();
        toast.success('Настройки сохранены');
      }).catch(err=>{a.disabled=false;toast.error('Не удалось сохранить',errText(err))});
      return;
    }
    if (act === 'secret') { st.secret = !st.secret; scrollRestore = (host.closest('.dr-body') || host).scrollTop; render(); }
    else if (act === 'tl') { st.tl = !st.tl; scrollRestore = (host.closest('.dr-body') || host).scrollTop; render(); }
    else if (act === 'god') openGod({ id });
    else if (act === 'retry') load(false);
    else if (act === 'photo') pickPhoto();
    else if (act === 'photo-del') removePhoto(id).then(() => { toast.success('Фото убрано'); render(); }).catch(err => toast.error('Не удалось убрать фото', errText(err)));
  };

  // Фото: кнопка «Добавить фото» или файл, брошенный на карточку.
  const takePhoto = async file => {
    if (!file) return;
    try { await setPhoto(id, file); toast.success('Фото сохранено'); render(); }
    catch (err) { toast.error('Фото не сохранено', errText(err)); }
  };
  const pickPhoto = () => {
    const inp = document.createElement('input'); inp.type = 'file'; inp.accept = 'image/jpeg,image/png,image/webp,image/*';
    inp.onchange = () => takePhoto(inp.files?.[0]); inp.click();
  };
  host.ondragover = e => { if ([...(e.dataTransfer?.types || [])].includes('Files')) { e.preventDefault(); host.classList.add('drop'); } };
  host.ondragleave = () => host.classList.remove('drop');
  host.ondrop = e => { host.classList.remove('drop'); const f = e.dataTransfer?.files?.[0]; if (f) { e.preventDefault(); takePhoto(f); } };

  const off = R.world.subscribe(() => {
    const w = R.world.value;
    if (!w || (w.date === lastDate && w.seed === seed)) return;
    const changedWorld = seed != null && w.seed !== seed;
    seed = w.seed;
    lastDate = w.date;
    if (changedWorld) {
      st.d = ideasView = null;
      st.stale = false;
      setTitle?.(`Досье · №${id}`);
    }
    load(!changedWorld);
  });
  const onGod = () => load(true); document.addEventListener('aiw:god-applied', onGod);
  const c = cache.get(id);
  if (c?.version === R.world.version) { st.d = c.d; render(); }
  load(!!st.d);
  return { checkpoint, destroy() { dead = true; off(); document.removeEventListener('aiw:god-applied', onGod); host.onclick = null; host.ondragover = host.ondragleave = host.ondrop = null; host.innerHTML = ''; } };
}
void signed; void compact; void pct; void ruDate; void gender; void PALETTE; void SX; void go;
