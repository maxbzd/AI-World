import {esc} from '../core/util.js';
import {icon} from '../ui/icons.js';
import {profiles, current, page, card, key, same, mentions, topic} from './model.js';
import {formLabel} from './form-links.js';

const act = (name,text,attrs='') =>
  `<button type="button" class="btn" data-b101="${name}" ${attrs}>${text}</button>`;
const tool = (name,title,symbol,disabled=false,extra='') =>
  act(name,icon(symbol),`title="${title}" aria-label="${title}" ${disabled?'disabled':''} ${extra}`);
const menu = '<a class="btn" href="/menu/#worlds" data-b101="worlds">Сменить мир</a>';
const hint = text => `<p class="b101-hint">${esc(text)}</p>`;

export function blocking(title,reason,action) {
  return `<section class="b101-sheet" role="${action === 'cancel'?'status':'alert'}">
    <p class="b101-tag">Браузер · Симуляция AI World</p>
    <h1 tabindex="-1">${esc(title)}</h1>${hint(reason)}
    <div class="b101-line">${act(action,({
      retry:'Повторить',cancel:'Отменить',reload:'Обновить окно',resume:'Вернуться к вкладкам'
    })[action])}${menu}</div></section>`;
}

const label = (ref,data) => card(ref,data)?.title || (typeof ref === 'string' ? 'Недоступно' : 'Адрес .sim');
const mark = (ref,data) => typeof ref === 'string' ? ref : 'Сохранённый переход .sim';
const controls = (ref,title) => act('link',esc(title),'data-ref="'+esc(ref)+'"') +
  act('aside','+ Вкладка','data-ref="'+esc(ref)+'" aria-label="Новая вкладка: '+esc(title)+'"');

function posts(data,items) {
  return items.length ? `<div class="b101-cards">${items.map(p => `<article>
    <small>№${p.id} · ${esc(p.date)} · ${esc(data.names.get(p.author))}</small>
    <h3>${esc(topic(p))}</h3><p>${esc(p.text)}</p>
    <div class="b101-line">${controls('/post/'+p.id,'Открыть пост №'+p.id)}</div>
  </article>`).join('')}</div>` : hint('В этом окне публикаций пока нет.');
}

const stamp = new Intl.DateTimeFormat('ru-RU',{
  day:'numeric',month:'long',year:'numeric',hour:'2-digit',minute:'2-digit',timeZone:'UTC'
});
const price = new Intl.NumberFormat('ru-RU',{minimumFractionDigits:2,maximumFractionDigits:2});
const figure = img => `<figure><img src="/plates/city-${esc(img.city)}.jpg" alt="${esc(img.alt)}"
  loading="lazy" decoding="async"><figcaption>${esc(img.alt)}</figcaption></figure>`;
const prose = s => `<p class="b101-prose" dir="auto">${esc(s)}</p>`;

function editionBlock(b) {
  switch (b.kind) {
    case 'text': return prose(b.text);
    case 'photo': return figure(b.image);
    case 'gallery': return `<div class="b101-gallery">${b.images.map(figure).join('')}</div>`;
    case 'portfolio': return `<section><small>Портфолио</small><h2>${esc(b.title)}</h2>${prose(b.description)}</section>`;
    case 'product': return `<section><small>Витрина · без оплаты</small><h2>${esc(b.title)}</h2>
      <strong>${price.format(b.amount_minor/100)} ₴</strong></section>`;
    case 'schedule': return `<section><small>Расписание · время мира</small><h2>${esc(b.title)}</h2>
      <p>${stamp.format(Date.UTC(2019,0,1)+b.start_minute*60000)} · ${b.duration_minutes} мин</p></section>`;
    case 'document': return `<details><summary>Документ · ${esc(b.title)}</summary>${prose(b.text)}</details>`;
    case 'contacts': return hint('Контакты не показываются в режиме просмотра.');
    default: return '';
  }
}

function published(doc,ref) {
  return `<article class="b101-edition">
    <div class="b101-line b101-edition-info"><b>Публичный выпуск ${doc.version}</b>
      <small>Сайт №${doc.site} · Страница №${doc.id}</small></div>
    <small>Адрес мира · ${esc(ref.address)}${ref.source ? ' · из поста №'+ref.source.id : ''}</small>
    ${doc.forms?.length ? `<section class="b101-forms" aria-label="Формы выпуска">
      <h2>Формы выпуска</h2><div class="b101-line">${doc.forms.map((form,i)=>
        act('form',esc(formLabel(form)),'data-index="'+i+'"')).join('')}</div>
      <small>Откроется карточка формы. Просмотр ничего не отправляет.</small></section>` : ''}
    <div class="b101-edition-content">${doc.blocks.map(editionBlock).join('')}</div>
  </article>`;
}

function display(data,doc,ref) {
  if (!doc) return hint('Не удалось подтвердить доступ. Попробуйте перейти к публикациям мира.');
  if (doc.kind === 'page') return published(doc,ref);
  const rows = [...data.posts.values()];
  if (doc.kind === 'home') return hint('Публичные записи жителей. Откройте пост или найдите жителя по имени.') +
    posts(data,rows);
  if (doc.kind === 'person') return hint('Автор №'+doc.id+' · Публичные записи в текущей подборке') +
    posts(data,rows.filter(p => p.author === doc.id));
  const p = doc.post;
  const urls = mentions(p.text);
  return `<div class="b101-article"><div class="b101-line">
      ${controls('/person/'+p.author,data.names.get(p.author))}<small>Автор №${p.author}</small>
    </div>
    ${typeof ref === 'object' ? hint('Адрес мира · '+ref.address + (ref.source ? ' · из поста №'+ref.source.id : '')) : ''}
    <p dir="auto">${esc(p.text)}</p>
    ${urls.length ? `<div class="b101-line">${urls.map(address =>
      act('mention',esc(address),'data-sim="'+esc(address)+'"') +
      act('mention-tab','+ Вкладка','data-sim="'+esc(address)+'" aria-label="Новая вкладка: '+esc(address)+'"')
    ).join('')}</div>` : ''}
    <small>Пост №${p.id} · ${esc(p.date)}</small></div>
    <h2>Другие публикации мира</h2>${posts(data,rows.filter(x => x.id !== p.id).slice(0,6))}`;
}

function list(items,type,data) {
  const title = {history:'История',saved:'Закладки',results:'Результаты'}[type];
  return `<section class="b101-list">
    <div class="b101-line"><h2>${title} · ${items.length}</h2>${act('dismiss','К странице')}
      ${type === 'history' && items.length ? act('clear','Очистить список') : ''}</div>
    ${items.length ? `<input data-b101="filter" type="search" aria-label="Найти в списке" placeholder="Найти в списке" autocomplete="off">
      <ul>${items.map((ref,i) => `<li class="b101-line">
        ${act('visit',esc(label(ref,data))+' <small>'+esc(mark(ref,data))+'</small>', 'data-index="'+i+'"')}
        ${type === 'saved' ? act('remove','Убрать','data-index="'+i+'"') : ''}
      </li>`).join('')}</ul><p data-empty hidden>Совпадений нет.</p>` : hint('Здесь пока пусто.')}
  </section>`;
}

export function render({s,data,doc,profile,notice,warning,pane,items}) {
  const t = current(s), ref = page(s).ref;
  const saved = s.saved.some(x => same(x,ref));
  const address = typeof ref === 'string' || doc ? key(ref) : '';
  return `<header class="b101-line b101-head"><div>
    <span class="b101-tag">${icon('world')} Браузер</span>
    <small>Симуляция AI World · просмотр</small></div>
    <div class="b101-line"><select aria-label="Профиль браузера" data-b101="profile">
      ${profiles.map((v,i)=>`<option value="${i}" ${i===profile?'selected':''}>${v}</option>`).join('')}
    </select>${menu}</div></header>
    <section class="b101-bar" aria-label="Навигация браузера">
      <div class="b101-rail"><div class="b101-tabs" role="tablist" aria-label="Вкладки мира">
        ${s.tabs.map((tab,i) => {
          const r = tab.steps[tab.at].ref, selected = s.active===i;
          const title = (selected && doc ? doc.title : label(r,data)) + (typeof r==='string' && r.startsWith('/post/')?' · №'+r.split('/')[2]:'');
          return `<span class="${selected?'on':''}">
            ${act('switch',esc(title),'role="tab" aria-selected="'+selected+'" tabindex="'+(selected?0:-1)+'" data-index="'+i+'"')}
            ${tool('close','Закрыть вкладку '+(i+1),'close',false,'data-index="'+i+'"')}
           </span>`;
        }).join('')}</div>
        ${act('new','+', 'title="Новая вкладка" aria-label="Новая вкладка"')}</div>
      <div class="b101-tools"><div class="b101-line">
        ${tool('back','Назад · Alt + ←','chevL',!t.at)}
        ${tool('forward','Вперёд · Alt + →','chevR',t.at+1>=t.steps.length)}
        ${tool('home','Публикации мира','grid')}
        ${tool('reload-tab','Обновить страницу','refresh')}
      </div>
      <form data-b101="form"><input type="text" data-b101="address" data-local-search value="${esc(address)}"
        aria-label="Адрес или название" autocomplete="off" autocapitalize="none" spellcheck="false"
        placeholder="Имя, название или адрес мира"><button type="submit" class="btn">Открыть</button></form>
      </div>
      <div class="b101-line b101-actions">
        ${act('star',saved?'★ В закладках':'☆ В закладки','aria-pressed="'+saved+'" '+(!doc||ref==='/'?'disabled':''))}
        ${act('saved','Закладки · '+s.saved.length)}
        ${act('history','История')}
        ${act('reopen','Вернуть вкладку',s.closed.length?'':'disabled')}
      </div></section>
    ${warning ? `<p role="alert" class="b101-error">${esc(warning)}</p>` : ''}
    ${notice ? `<p role="status" class="b101-hint">${esc(notice)}</p>` : ''}
    <section class="b101-sheet" role="tabpanel" aria-label="Текущая страница">
      ${pane ? list(items,pane,data) : `<h1 tabindex="-1">${esc(doc?.title || 'Страница недоступна')}</h1>
      ${display(data,doc,ref)}`}</section>
    <footer>Локальный профиль · последние 60 открытых постов · без внешних сайтов.
      Адреса: /post/1, /person/1 или имя. / — строка поиска, Ctrl + Enter — новая вкладка.
      В профиле остаются ссылки, не тексты. Никаких действий за жителя.</footer>`;
}
