// Only this module requests an edition. Opening a dossier is a separate user action.
import { post } from '../core/api.js';
import { cityName, distName, profName } from '../core/dict.js';
import { bus, R } from '../core/store.js';
import { route, openResident } from '../core/router.js';
import { esc, nf, ruDate } from '../core/util.js';
import { icon } from '../ui/icons.js';
import { shelf } from './people-shelf.js';
import { target, currentList, bookmark, sameWorld, editionFor, topics, sources, stamp } from './people-follow-data.js';

const style = document.createElement('link');
style.rel = 'stylesheet';
style.href = new URL('../css/people-follow.css', import.meta.url);
document.head.append(style);

const signs = { Работа:'business', Переезд:'pin', Отношения:'heart', Проект:'book', Жизнь:'people' };
const time = date => ruDate(date.slice(0,10)) + ' · ' + date.slice(11);
const CAP = 30;
function describe(f) {
  switch (f.kind) {
    case 'job': return f.role ? 'Назначение: ' + profName(f.role) : 'Занятие снято';
    case 'hired': return 'Приём на работу в компанию №' + f.company;
    case 'quit': return 'Уход с работы';
    case 'move': return 'Место жительства: ' + cityName(f.city);
    case 'district': return 'Переезд в район: ' + distName(f.district);
    case 'home': return 'Переезд в собственное жильё';
    case 'dating': return 'Теперь вместе';
    case 'married': return 'Заключили брак';
    case 'separated': return 'Расстались';
    case 'draft': return 'Совместный черновик №' + f.project + ' завершён';
    case 'published': return 'Опубликован проект «' + f.title + '»';
    case 'released': return 'Вышла работа «' + f.title + '» · №' + f.work;
    case 'died': return 'Уход из жизни';
    case 'revived': return 'Возвращение к жизни';
  }
}

function receipt(row, names) {
  const f = row.fact, topic = topics[f.kind];
  const name = id => esc(names.get(id)) + ' · №' + id;
  const people = row.people.map(id => `<button class="pf-person" data-pf-person="${id}"
    aria-label="Открыть досье: ${name(id)}">${name(id)}</button>`).join('<span>и</span>');
  return `<article data-pf-seq="${row.seq}" data-kind="${f.kind}">
    <div class="pf-tag">${icon(signs[topic])} ${topic}</div>
    <div class="pf-entry">
      <time datetime="${row.date.replace(' ','T')}">${time(row.date)}</time>
      <h3>${esc(describe(f))}</h3>
      <div class="pf-people">${people}</div>
      <details><summary>Основание · запись №${row.seq}</summary>
        <p>${sources[row.source]} · ${time(row.date)}<br>
        ${esc(describe(f))}${f.kind === 'published' ? ' · №' + f.project : ''}<br>
        ${row.people.map(name).join(' и ')}${f.kind === 'draft' ? '<br>Оба участника закончили свою часть. Это ещё не публикация.' : ''}
        </p>
      </details>
    </div>
  </article>`;
}

function coverage(e) {
  const lines = [e.rewind ? 'Мир вернулся назад. Предыдущая отметка не применена.' :
    !e.mark ? 'Первая доступная подборка событий.' :
      'После открытия ' + time(stamp(e.mark.t)) + ' · запись №' + e.mark.seq + '.'];
  if (e.head > e.floor) lines.push(`Проверено: ${nf(e.scanned)} записей, №${e.floor+1}–${e.head}.`);
  else lines.push('Журнал пуст.');
  if (e.floor) lines.push(`Только последнее окно: записи до №${e.floor} включительно вне обзора.`);
  if (e.missing) lines.push(`Разрыв в журнале: недостающих записей — ${nf(e.missing)}.`);
  if (e.pending) lines.push('Записи с будущим временем пока не показаны.');
  return lines.join(' ');
}

export function mountFollow(page) {
  let button, dialog, wanted, reading, edition, returning, ticket = 0;
  let who, allRows, topic, count, notice;
  const $ = sel => dialog.querySelector(sel);
  const valid = list => list.world === R.world.value?.world_id &&
    (!list.label || currentList(list,shelf(list.world).lists));
  function close() {
    ticket++;
    reading = edition = returning = null;
    dialog?.close();
    if (dialog) dialog.innerHTML = '';
    button?.focus({preventScroll:true});
  }

  function attach(group) {
    if (dialog) close();
    // Kill switch for side-by-side checks with #54. No writes to a save.
    if (route.params.follow === 'off') return;
    button = document.createElement('button');
    button.id = 'pp-follow';
    button.className = 'btn';
    button.type = 'button';
    button.setAttribute('aria-haspopup','dialog');
    button.onclick = () => { if (wanted) open(wanted); };
    group.after(button);
    page.host.querySelector('#pp-about').append(' Для хроники отметьте жителей или выберите подборку.');
    dialog = document.createElement('dialog');
    dialog.className = 'pf-dialog';
    dialog.setAttribute('aria-labelledby','pf-title');
    dialog.onkeydown = e => e.stopPropagation();
    dialog.oncancel = e => { e.preventDefault(); close(); };
    dialog.onclick = click;
    page.host.append(dialog);
  }

  function sync(world, picked, group, shown) {
    if (!button) return;
    wanted = target(world,picked,group,shown);
    const count = wanted?.ids.length || 0;
    const reason = !world ? 'Нет ID мира' : !wanted ? 'Отметьте жителя, выберите подборку или найдите одного человека' :
      count > 1000 ? 'Выберите не более 1 000 жителей' :
      wanted.label ? 'Подборка «' + wanted.label + '»' :
      picked.size ? 'Отмеченные жители' : 'Результат поиска';
    button.disabled = !count || count > 1000;
    button.title = reason;
    button.innerHTML = icon('clock') + 'Пока меня не было' + (count ? ' · ' + nf(count) : '');
    button.setAttribute('aria-label', 'Пока меня не было. ' + reason);
    if (!reading) return;
    if (!world || reading.world !== world || !valid(reading)) return close();
    if (edition && !sameWorld(edition,R.world.value)) changed();
  }

  function changed() {
    $('#pf-notice').textContent = 'Мир обновился. Открытая хроника не изменилась.';
    $('#pf-refresh').hidden = false;
  }
  function warning(text) {
    $('#pf-notice').textContent = text;
    $('#pf-refresh').hidden = false;
  }

  async function open(list) {
    if (!valid(list) || route.r || route.c) return;
    const n = ++ticket, w = R.world.value;
    const check = () => n === ticket && dialog?.open && dialog.isConnected &&
      route.page === 'people' && !route.r && !route.c && valid(list);
    const mark = bookmark(list.key);
    const names = new Map(), dup = new Set();
    for (const r of w.residents) {
      if (names.has(r.id)) dup.add(r.id);
      names.set(r.id,r.name || 'Без имени');
    }
    const ids = list.ids.filter(id => names.has(id) && !dup.has(id));
    const caption = list.label ? 'Подборка «' + list.label + '»' :
      ids.length === 1 ? names.get(ids[0]) + ' · №' + ids[0] : 'Отмеченные жители';
    reading = list; edition = returning = null;
    dialog.innerHTML = `<header>
        <div><div class="pf-kicker">${icon('clock')} Личная хроника</div>
        <h2 id="pf-title">Пока меня не было</h2></div>
        <button class="btn icon" id="pf-close" aria-label="Закрыть хронику">${icon('close')}</button>
      </header>
      <div id="pf-sub">${esc(caption)} · ${nf(ids.length)} из ${nf(list.ids.length)} · ${time(stamp(w.now_minutes))}</div>
      <div class="pf-alert"><span id="pf-notice" role="status">Читаю журнал…</span>
        <button class="btn sm" id="pf-refresh" hidden>${icon('refresh')} Обновить</button></div>
      <div id="pf-report"></div>`;
    if (!dialog.open) dialog.showModal();
    $('#pf-close').focus({preventScroll:true});
    if (!ids.length || ids.length !== list.ids.length) {
      warning('Часть выбранных жителей отсутствует или имеет неоднозначный номер. Отметка не изменена.');
      return;
    }
    const query = { ids, world_id:list.world, digest:w.digest, now_minutes:w.now_minutes };
    try {
      const data = await post('/api/people/follow', query, { timeout:20000 });
      if (!check()) return;
      const e = editionFor(R.world.value,query,data,mark.previous);
      if (e.rows.some(r => r.people.some(id => dup.has(id)))) throw Error('ambiguous');
      edition = e; who = names;
      allRows = !e.mark; topic = ''; count = CAP;
      notice = mark.error;
      $('#pf-report').innerHTML = `<div id="pf-cover" class="${e.floor || e.missing || e.rewind ? 'pf-limited' : ''}">${esc(coverage(e))}</div>
        <div id="pf-filter"></div><div id="pf-stream" tabindex="0" aria-label="События жителей"></div>`;
      $('#pf-notice').textContent = notice;
      render();
      // No read-through from boot, automatic turns, prefetched or late
      // responses, closing, a different save, a hidden tab or a drawer.
      requestAnimationFrame(() => {
        if (!check() || document.hidden || !sameWorld(R.world.value,e)) return;
        notice = mark.opened(e);
        $('#pf-notice').textContent = notice;
      });
    } catch (error) {
      if (!check()) return;
      warning(error.status === 409 || !sameWorld(w,R.world.value) ?
        'Мир изменился. Обновите хронику. Отметка не изменена.' :
        'Не удалось подтвердить события. Отметка не изменена. Проверьте версию сервера или сократите выбор.');
    }
  }

  function render(more = false) {
    const rows = allRows ? edition.rows : edition.fresh;
    const filtered = topic ? rows.filter(r => topics[r.fact.kind] === topic) : rows;
    const stream = $('#pf-stream');
    if (!more) {
      const chip = (name,num) => `<button data-pf-topic="${name}" aria-pressed="${name === topic}">${name || 'Все'} · ${num}</button>`;
      $('#pf-filter').innerHTML = chip('',rows.length) + Object.keys(signs).map(name => {
        const num = rows.filter(r => topics[r.fact.kind] === name).length;
        return num ? chip(name,num) : '';
      }).join('') + (edition.mark ?
        `<button id="pf-history">${allRows ? 'Только новые' : 'Всё окно · ' + edition.rows.length}</button>` : '');
      stream.innerHTML = '';
      stream.scrollTop = 0;
    }
    if (!filtered.length) {
      stream.innerHTML = `<p class="pf-empty">${allRows ? 'В доступном окне нет открытых событий для этого выбора.' :
        'После прошлого открытия в доступном окне нет новых открытых событий.'}</p>`;
      return;
    }
    const before = more ? count - CAP : 0;
    $('#pf-more')?.remove();
    stream.insertAdjacentHTML('beforeend',filtered.slice(before,count).map(r => receipt(r,who)).join('') +
      (filtered.length > count ? `<button class="btn" id="pf-more">Ещё ${Math.min(CAP,filtered.length-count)} из ${filtered.length-count}</button>` : ''));
    if (more) stream.children[before]?.querySelector('button')?.focus();
  }

  function click(e) {
    const b = e.target.closest('button');
    if (e.target === dialog || b?.id === 'pf-close') return close();
    if (!b || !reading) return;
    if (b.id === 'pf-refresh') return open(reading);
    if (b.id === 'pf-history' || b.hasAttribute('data-pf-topic')) {
      if (b.id === 'pf-history') allRows = !allRows;
      topic = b.dataset.pfTopic || '';
      count = CAP;
      render();
      $(b.id ? '#pf-history' : '[aria-pressed=true]')?.focus();
    } else if (b.id === 'pf-more') {
      count += CAP; render(true);
    } else if (b.dataset.pfPerson && valid(reading) && R.world.value._by.has(+b.dataset.pfPerson)) {
      returning = { b, top:$('#pf-stream').scrollTop };
      dialog.close();
      openResident(+b.dataset.pfPerson);
    }
  }

  page.cleanup(bus.on('route', () => {
    if (!returning || route.page !== 'people' || route.r || route.c) return;
    if (!valid(reading)) return close();
    const { b, top } = returning;
    returning = null;
    dialog.showModal();
    b.focus({preventScroll:true});
    $('#pf-stream').scrollTop = top;
  }));
  page.cleanup(close);
  function deleted(world, group) {
    try { localStorage.removeItem(target(world,new Set(),group,[]).key); } catch { /* read-only storage */ }
  }
  return { attach, sync, deleted, close };
}
