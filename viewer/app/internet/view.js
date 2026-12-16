import { esc, nf, nd } from '../core/util.js';
import { cityName } from '../core/dict.js';
import { icon } from '../ui/icons.js';
import { browsers, sections, card, results } from './model.js';

const action = (key, text, attrs = '') =>
  `<button type="button" class="btn" data-net="${esc(key)}" ${attrs}>${text}</button>`;

function row(s, key, group) {
  const [label, type, glyph] = card(s.data, key);
  return `<button type="button" class="n98-card" data-net="visit" data-key="${esc(key)}" data-zone="${group}">
    <i>${icon(glyph)}</i><span><small>${type}</small><b>${esc(label)}</b></span>${icon('chevR')}</button>`;
}

function tiles(s, keys, zone, empty = 'Пока пусто') {
  return keys.length ? `<div class="n98-grid">${keys.map(k => row(s, k, zone)).join('')}</div>`
    : `<p class="n98-note">${empty}</p>`;
}

function search(s) {
  return `<label class="n98-search">${icon('search')}
    <input type="search" data-net="search" maxlength="100" autocomplete="off"
      aria-label="Поиск по миру" value="${esc(s.frame.query)}"
      placeholder="${s.frame.key === 'site' ? 'Имя или № жителя' : 'Имя, номер, сайт, приложение'}"></label>`;
}

export function list(s) {
  const { frame, data } = s, directory = frame.key === 'site';
  if (!directory && !frame.query.trim()) return '';
  const found = results(data, frame.query, directory);
  return `<section>
    <h2 aria-live="polite">${directory ? 'Жители' : 'Найдено'} · ${nf(found.length)}</h2>
    ${tiles(s, found.slice(0,frame.count), 'results', frame.query.trim()
      ? 'Совпадений нет. Попробуйте другое имя или номер.' : 'Нет доступных профилей.')}
    ${found.length > frame.count ? action('more', 'Показать ещё') : ''}
  </section>`;
}

function home(s) {
  const { desk } = s;
  const parts = {
    apps: tiles(s, ['cities','ages'], 'apps'),
    recent: tiles(s, desk.recent, 'recent', 'Здесь появятся страницы, которые вы откроете в этом окне.'),
    saved: tiles(s, desk.saved, 'saved', 'Откройте страницу и выберите «В закладки» в личном режиме.'),
  };
  return `${search(s)}<div id="n98-results">${list(s)}</div>
    <div id="n98-default" ${s.frame.query.trim() ? 'hidden' : ''}>
      <section><h2>Сайт мира</h2>${row(s,'site','directory')}</section>
      ${Object.entries(sections).map(([id, title]) => desk.hidden.has(id) ? '' :
        `<section data-section98="${id}"><h2>${title}</h2>${parts[id]}</section>`).join('')}
    </div>`;
}

function app(s) {
  const city = s.frame.key === 'cities', data = s.data;
  const buckets = [...data[s.frame.key]].map(([k,n]) =>
    ({ n, key:k, name: city ? cityName(k) : k === 80 ? '80+' : k + '–' + (k + 9) }));
  const unknown = city ? data.noCity : data.noAge;
  const total = data.living;
  buckets.sort((a,b) => s.frame.sort && a.n !== b.n ? b.n - a.n :
    city ? a.name.localeCompare(b.name, 'ru') : a.key - b.key);
  const bar = ({ n, name }) => `<li><span>${esc(name)}</span>
    <meter min="0" max="${total}" value="${n}" aria-label="${esc(name)}"></meter>
    <b>${nf(n)}</b><span>${nd(100 * n / total,1)}%</span></li>`;
  return `<section class="n98-chart">
    <div class="n98-line"><h2>${city ? 'Жители по городам' : 'Возраст в годах'} · ${nf(total)}</h2>
      ${action('sort', s.frame.sort ? (city ? 'По алфавиту' : 'По возрасту') : 'По численности')}</div>
    ${total ? `<ul>${buckets.map(bar).join('')}${unknown ? bar({ n:unknown, name:'Неизвестно' }) : ''}</ul>`
      : '<p class="n98-note">Нет живых жителей для сравнения.</p>'}
    <p class="n98-note">Доли среди живых жителей этого мира. Из-за округления сумма может отличаться от 100%.</p>
    ${row(s, city ? 'ages' : 'cities', 'related')}
  </section>`;
}

function content(s) {
  switch (s.frame.key) {
    case 'home': return home(s);
    case 'site': return `${search(s)}
      <nav class="n98-line n98-shortcuts" aria-label="Приложения справочника">
        ${action('visit',icon('pin') + 'Города','data-key="cities" data-zone="shortcut"')}
        ${action('visit',icon('stats') + 'Поколения','data-key="ages" data-zone="shortcut"')}
      </nav><div id="n98-results">${list(s)}</div>
      <section><h2>Открыть приложение</h2>${tiles(s,['cities','ages'],'related')}</section>`;
    case 'cities': case 'ages': return app(s);
    default: return `<p class="n98-note">Карточка из справочника R6. Это не аккаунт жителя. Личные записи и переписка недоступны.</p>
      <section><h2>Сайт мира</h2>${row(s,'site','directory')}</section>
      <section><h2>Приложения</h2>${tiles(s,['cities','ages'],'related')}</section>`;
  }
}

function mode(s) {
  return `<div class="n98-line n98-modes" aria-label="Режим просмотра" role="group">
    ${action('watch',icon('eye') + 'Наблюдение',`aria-pressed="${!s.personal}"`)}
    ${action('personal',icon('user') + 'Личный',`aria-pressed="${s.personal}"`)}
    ${action('god',icon('bolt') + 'Режим Бога')}
    </div>
    ${s.personal ? `<p class="n98-note">Мои настройки в этом окне. Не даёт права действовать за жителя.</p>
      <div class="n98-line n98-prefs"><label>Профиль браузера
        <select data-net="browser">${browsers.map((name,i) =>
          `<option value="${i}" ${i === s.index ? 'selected' : ''}>${name}</option>`).join('')}</select>
        </label><fieldset><legend>Показать на главной</legend>${Object.entries(sections).map(([key,text]) =>
          `<label><input type="checkbox" data-net="section" data-key="${key}" ${s.desk.hidden.has(key) ? '' : 'checked'}> ${text}</label>`).join('')}</fieldset>
      </div>` : `<p class="n98-note">${browsers[s.index]} · Только просмотр. Жители не тратят время и деньги.</p>`}`;
}

export function render(s, name, notice, god) {
  const { desk, frame } = s, k = frame.key;
  const [title, type] = card(s.data, k);
  const marked = desk.saved.includes(k);
  const back = frame.dossier || desk.frames.has(frame.parent);
  return `<div class="n98-line n98-head">
    <div class="n98-brand">${icon('world')} Интернет <small>Симуляция AI World</small></div>
    <a href="/menu/#worlds" class="btn" data-net="switch" title="Мои миры">${icon('refresh')}<span>${esc(name)} · Сменить мир</span></a></div>
    ${mode(s)}
    ${god ? `<section class="n98-warning" role="alert"><h2>Вмешательство в мир</h2>
      <p>Откроется отдельная панель Бога без выбранной цели. Подтверждённое действие изменит мир и останется в истории.</p>
      <div class="n98-line">${action('cancel-god','Отмена')}${action('confirm-god','Открыть панель Бога')}</div></section>` : ''}
    ${notice ? `<p role="status" class="n98-note">${esc(notice)}</p>` : ''}
    <div class="n98-tools n98-line">
      ${action('back',icon('chevL') + 'Назад',back ? '' : 'disabled')}
      ${action('home',icon('grid') + 'Главная', k === 'home' ? 'aria-current="page"' : '')}
      ${s.personal && k !== 'home' ? action('save', marked ? 'Убрать закладку' : 'В закладки',`aria-pressed="${marked}"`) : ''}
    </div>
    ${desk.tabs.length ? `<nav class="n98-line n98-tabs" aria-label="Вкладки мира">${desk.tabs.map(key => {
      const label = card(s.data,key)[0];
      return `<span>${action('visit',esc(label),`data-key="${esc(key)}" data-zone="tab" ${key === k ? 'aria-current="page"' : ''}`)}
      ${action('close',icon('close'),`data-key="${esc(key)}" aria-label="Закрыть: ${esc(label)}"`)}</span>`;
    }).join('')}</nav>` : ''}
    <header class="n98-title"><small>${type}</small><h1 tabindex="-1" data-net="title">${esc(title)}</h1></header>
    ${content(s)}
    <footer>Вкладки, настройки и закладки хранятся только в этом окне до перезагрузки или смены мира. Без внешних подключений.</footer>`;
}

export function unavailable(text, retry = true) {
  return `<section role="${retry ? 'alert' : 'status'}"><h2>Интернет</h2><p>${esc(text)}</p>
    <div class="n98-line">${retry ? action('retry','Повторить') : ''}
      <button type="button" class="btn" data-go="overview">Вернуться на Сцену</button>
      <a class="btn" data-net="switch" href="/menu/#worlds">Мои миры</a></div></section>`;
}
