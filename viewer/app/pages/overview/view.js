import { esc, addDays, shortDate, ruDate, count, nf, initials } from '../../core/util.js';
import { cityName, profOf, ruBody, ruify } from '../../core/dict.js';
import { societyFilters } from '../../ui/resident-society.js';
import { icon } from '../../ui/icons.js';
import { selectStories, MAX_HEROES } from './stories.js';

const date = day => `<time datetime="${esc(day)}">${esc(shortDate(day))}</time>`;
const who = (w,id) => w._by.get(id);
const name = (w,id) => esc(who(w,id)?.name || `Житель №${id}`);
const city = r => esc(cityName(r.city));
const status = r => r.alive === false ? 'Нет в живых' : city(r);
const marker = r => `<i class="ov-initials" aria-hidden="true">${esc(initials(r.name))}</i>`;

function people(w,ids) {
  return ids.map(id => who(w,id)
    ? `<button data-r="${id}">${icon('people')} ${name(w,id)}</button>`
    : `<span>Житель №${id} · нет досье</span>`).join('');
}

function entities(w,r) {
  const companies = r.firms.map(id => {
    const b = w._biz.get(id);
    return b ? `<button data-c="${id}">${icon('business')} ${esc(b.name)}</button>`
      : `<span>Компания №${id} · нет карточки</span>`;
  }).join('');
  return `<div class="ov-row ov-links">${people(w,r.people)}${companies}</div>`;
}

// Exact record (including raw text and long sequence id), not a link to a
// changing list. For a publication, show only the fields on its public card.
function source(w,r) {
  const isProject = r.kind === 'project';
  return `<details class="ov-source" data-record="${r.key}">
    <summary>${isProject ? 'Карточка публикации' : r.kind === 'service' ? 'Первая продажа · фирма' : 'Исходная новость'} · №${r.id}</summary>
    <blockquote>${date(r.date)}<p>${esc(r.title)}</p>${r.body ? `<p>${esc(r.body)}</p>` : ''}
      ${isProject ? `<p>Начало: ${date(r.created)} · Цена использования: ${r.price} ₴ · Пользователи: ${nf(r.users)}</p>` : ''}
      ${entities(w,r)}
    </blockquote>
  </details>`;
}

function evidence(w,r) {
  if (r.kind === 'service') return `<p>${esc(r.body)}</p>
    <p class="ov-dim">Это цена занятия, не прибыль и не стоимость компании. Покупатель не раскрывается.</p>`;
  if (r.kind === 'project') return `<p>${date(r.created)} · Задача: ${esc(r.body)}</p>
    <p>${date(r.date)} · Публикация. ${r.price ? `Цена использования: ${nf(r.price)} ₴` : 'Использование бесплатно'}</p>
    <p>На ${date(w.date)}: <strong>${count(r.users,'пользователь','пользователя','пользователей')}</strong>. Причины выбора не записаны.</p>`;
  const reason = r.closed && r.body;
  const detail = r.body ? `<p>${reason ? 'Причина в записи: ' : ''}${esc(reason ? r.body : ruBody(r.body))}</p>` : '';
  const finance = ['company','invest'].includes(r.kind);
  const price = finance && !/₴|грн|UAH/i.test(r.title + r.body) ? ' Цена не указана.' : '';
  return `${detail}<p class="ov-dim">${reason ? '' : 'Причина в записи не указана.'}${price}</p>`;
}

function question(w,r) {
  const alive = r.people.some(id => who(w,id)?.alive);
  switch (r.kind) {
    case 'service': return 'Сколько мест будет продано через неделю?';
    case 'project': return 'Станет ли больше пользователей у этой идеи за неделю?';
    case 'culture': if (alive) return 'Появится ли у автора новая работа за неделю?'; break;
    case 'invest': case 'company':
      return r.closed ? 'Появятся ли новые компании за неделю?' : 'Что изменится в карточке компании за неделю?';
    case 'market': return 'Изменится ли индекс к следующему месяцу?';
    case 'move': if (alive) return 'Останется ли герой в том же городе через неделю?'; break;
  }
  return 'Какие события попадут в новости на следующей неделе?';
}

function story(w,{lead:r,prior},main,pinned) {
  const relevant = r.people.filter(id => pinned.includes(id));
  const meta = `<div class="ov-row ov-kicker"><span>${esc(r.topic)}</span> ${date(r.date)}
    ${relevant.length ? `<span>Мои герои: ${relevant.map(id => name(w,id)).join(', ')}</span>` : ''}</div>`;
  const history = prior.length ? `<div class="ov-history">
    <p>Ранее с теми же участниками или фирмой. Это хронология, не причина.</p>
    ${prior.map(p => `<div>${date(p.date)} · ${esc(ruify(p.title))}${source(w,p)}</div>`).join('')}
  </div>` : '';
  // Generated catalogue names can stop mid-word at the engine's 64-character
  // limit. Keep the full original in the source, without inventing an ending.
  const parts = r.title.split(' · ');
  const subject = r.kind === 'project' && parts.length === 3 ? parts.slice(0,2).join(' · ') : r.title;
  const title = `<h2>${r.kind === 'project' ? 'Опубликовано: ' : ''}${esc(ruify(subject))}</h2>`;
  const body = `${evidence(w,r)}${entities(w,r)}${source(w,r)}
    <p class="ov-question">${question(w,r)}</p>${history}`;
  return main ? `<article class="ov-lead ov-card" data-lead="${r.key}">${meta}${title}${body}</article>`
    : `<details class="ov-extra ov-card" data-more="${r.key}"><summary>${meta}${title}</summary>${body}</details>`;
}

function quiet(w,r,focus) {
  const actor = r && r.alive !== false;
  return `<article class="ov-lead ov-card">
    <div class="ov-kicker">${w.now_minutes === 0 ? 'Первый день' : 'Публичная хроника'}</div>
    <h2>${w.residents.length ? focus ? 'У героя нет публичных новостей' : 'Пока без новых историй' : 'В мире пока нет жителей'}</h2>
    <p>${focus && !actor ? 'Досье остаётся доступным. Можно переключиться на другую историю.' :
      'Здесь появятся открытые записи о компаниях, переездах, работах и идеях. Личные записи сюда не попадают.'}</p>
    ${actor ? `<div class="ov-row ov-links">${people(w,[r.id])}<button data-place="${esc(r.city)}">${city(r)}</button></div>
      <p class="ov-question">${name(w,r.id)} · ${esc(profOf(r.profession,r.age))}. ${r.employer ?
        `Останется ли место работы прежним через неделю? Сейчас: ${esc(r.employer.name)}.` :
        'Появится ли у героя своя история за неделю?'}</p>` :
      `<p class="ov-question">${w.residents.length ? 'Что изменится в мире через неделю?' : 'Добавьте жителя в разделе «Люди», чтобы начать наблюдение.'}</p>
       <button data-go="people">Открыть людей →</button>`}
  </article>`;
}

function portrait(w,r) {
  return `<section class="ov-portrait ov-card">
    <div class="ov-kicker">Судьба героя · сейчас</div>
    <div class="ov-row">${marker(r)}<div><h2>${esc(r.name)}</h2>
    <p>${status(r)} · ${esc(profOf(r.profession,r.age))}</p></div></div>
    <div class="ov-row ov-links">
      <button data-r="${r.id}">Открыть досье →</button>
      ${r.alive === false ? '' : `<button data-place="${esc(r.city)}">Люди · ${city(r)}</button>`}
      ${r.employer && w._biz.has(r.employer.id) ? `<button data-c="${r.employer.id}">${esc(r.employer.name)}</button>` : ''}
    </div>
    <p class="ov-dim">Проекты героя ищите во вкладке «Идеи» в досье.</p>
  </section>`;
}

function watchlist(w,selected,suggestions,focus) {
  const list = selected.length ? selected : suggestions;
  return `<aside class="ov-card ov-watch">
    <div class="ov-row"><h2>Мои герои</h2><span class="ov-dim">${selected.length} из ${MAX_HEROES}</span></div>
    <p class="ov-dim">${selected.length ? 'Выберите имя для личной хроники.' : 'Выберите жителя из списка или найдите по имени.'}</p>
    ${list.map(id => {
      const r = who(w,id);
      return `<div class="ov-row ov-person"><button data-person="${id}" aria-pressed="${focus===id}">
        ${marker(r)}<span>${name(w,id)}<small>${status(r)}</small></span></button>
        <button data-r="${id}" aria-label="Досье: ${name(w,id)}">Досье</button></div>`;
    }).join('')}
    <button id="ov-choose" ${!w.residents.length ? 'disabled' : ''}>${selected.length ? 'Изменить список' : 'Выбрать героев'}</button>
    <p class="ov-dim">Только для обзора. Подписки и ход мира не меняются.</p>
  </aside>`;
}

function discover(w) {
  const cities = new Map(), followed = [];
  for (const r of w.residents) {
    if (r.observed) followed.push(r.id);
    if (r.alive !== false) cities.set(r.city,(cities.get(r.city)||0)+1);
  }
  const filters = [['has_plans','Строят планы'],['has_promises','Дали обещание'],
    ['has_projects','Работают вместе'],['has_drafts','Закончили черновик'], ...societyFilters];
  const activities = filters.map(([k,label]) => {
    const n = w.residents.filter(r => r[k] && (r.alive !== false || k === 'has_drafts')).length;
    return n ? `<button data-life="${k}">${esc(label)} · ${nf(n)}</button>` : '';
  }).join('');
  const places = [...cities].sort((a,b) => b[1]-a[1]).map(([id,n]) =>
    `<button data-place="${esc(id)}">${esc(cityName(id))} · ${nf(n)}</button>`).join('');
  const shortcuts = [['people','Люди'],['business','Бизнесы'],['rankings','Рейтинги'],['exchange','Биржа'],
    ['stats','Статистика'],['social','Соцсеть'],['news','Новости'],['planet','Карта']];
  return `<section class="ov-card ov-discover">
    <h2>В мире сейчас</h2>
    <p class="ov-dim">${count(w.residents.filter(r=>r.alive!==false).length,'житель','жителя','жителей')} ·
      ${count(w.businesses.filter(b=>b.open).length,'открытая фирма','открытые фирмы','открытых фирм')}</p>
    ${followed.length ? `<div class="ov-row ov-links"><button data-favourites>★ Подписки · ${followed.length}</button>${people(w,followed.slice(0,12))}</div>` : ''}
    ${activities ? `<div class="ov-row ov-links">${activities}</div>` : ''}
    <div class="ov-row ov-links">${places}</div>
    <div class="ov-row">${shortcuts.map(([id,label]) => `<button data-go="${id}">${label} →</button>`).join('')}
    <button id="ov-god">Режим Бога</button></div>
  </section>`;
}

export function renderView(w,feed,options) {
  const { pinned, focus, days } = options;
  const stories = selectStories(w,feed,options);
  const candidates = [...new Set([...(focus ? [focus] : []), ...stories.flatMap(s=>s.lead.people), ...w.residents.map(r=>r.id)])]
    .filter(id => who(w,id)?.alive).slice(0,3);
  const star = focus ?? pinned[0] ?? candidates[0];
  const actor = who(w,star);
  return `<header class="ov-title ov-row"><div>
    <h1>Обзор</h1><p>${esc(ruDate(addDays(w.date,1-days)))} — ${esc(ruDate(w.date))}</p>
    </div><div class="ov-row">
      <div class="ov-switch" role="group" aria-label="Что показать">
        <button data-mode="world" aria-pressed="${!focus}">Мир</button>
        <button data-mode="hero" aria-pressed="${!!focus}" data-star="${star ?? ''}" ${actor?'':'disabled'}>Герой</button>
      </div>
      <select id="ov-days" aria-label="Период обзора">${[7,30,90].map(n =>
        `<option value="${n}" ${n===days?'selected':''}>${n} дней</option>`).join('')}</select>
    </div></header>
    <div class="ov-grid">
      <div class="ov-stories">${focus && actor ? portrait(w,actor) : ''}
        ${stories.length ? stories.map((s,i) => story(w,s,!i,pinned)).join('') : quiet(w,actor,focus)}
        <div class="ov-row ov-after"><button data-go="news">Все новости →</button>
          <button data-go="planet">Карта мира →</button></div>
        <p class="ov-dim">Выборка: до 300 последних новостей и 100 публикаций. Сначала герои, затем важность и разные темы.</p>
      </div>
      ${watchlist(w,pinned,candidates,focus)}
    </div>${discover(w)}`;
}
