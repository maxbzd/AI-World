// Overview owns presentation state only: pins never change simulation subscriptions.
import { esc, fuzzyScore, ls, shortDate } from '../core/util.js';
import { R, state, bus } from '../core/store.js';
import { auto, runWorld, setAuto } from '../core/live.js';
import { go } from '../core/router.js';
import { cityName } from '../core/dict.js';
import { createPage, errorBox, skeletonBlock } from '../ui/kit.js';
import { openGod } from '../ui/god.js';
import { heroes, matches, saveKey, MAX_HEROES } from './overview/stories.js';
import { renderView } from './overview/view.js';

let bookmark = null; // Only IDs, open controls and scroll, never the world's records.
bus.on('world-reset', () => { bookmark = null; });
const openKey = d => d.dataset.record || d.dataset.more;
const controlKey = el => el?.id || (el && JSON.stringify(el.tagName === 'SUMMARY'
  ? { summary: openKey(el.parentElement) } : el.dataset));
const STEP = 20;

export default function mount(host) {
  const page = createPage(host);
  const view = host.closest('#view');
  const style = new URL('./overview/overview.css',import.meta.url);
  host.innerHTML = `<link rel="stylesheet" href="${esc(style.href)}">
    <div class="ov">
      <div class="ov-clock ov-row">
        <time id="ov-date"></time><span id="ov-state"></span>
        <button id="ov-auto">Авто</button>
        <button id="ov-week">+ Неделя</button><button id="ov-month">+ Месяц</button>
        <button id="ov-update" hidden>Обновить истории</button>
      </div>
      <div id="ov-status" role="status"></div>
      <div id="ov-body">${skeletonBlock()}</div>
      <dialog id="ov-picker" aria-labelledby="ov-label">
        <h2 id="ov-label">Выберите до пяти героев</h2>
        <label>Имя, номер или город<input type="search" id="ov-query" autofocus></label>
        <div class="ov-row"><p id="ov-count" role="status"></p><button id="ov-reset">Очистить выбор</button></div>
        <div id="ov-options"></div>
        <div class="ov-row"><button id="ov-prev">Назад</button><span id="ov-range"></span><button id="ov-next">Далее</button></div>
        <div class="ov-row"><button id="ov-cancel">Отмена</button><button id="ov-apply">Сохранить</button></div>
      </dialog>
    </div>`;
  const $ = selector => host.querySelector(selector);
  const body = $('#ov-body'), picker = $('#ov-picker'), query = $('#ov-query');
  const status = $('#ov-status'), update = $('#ov-update');
  let key, current, draft, results, offset, options, restore, refetch, scrollFrame;
  let frozen = false, lastFocus = null, pendingFocus = null, followFrom = null;

  function advance(duration) {
    // The embedded R6 chronicle starts below the live stage. Scrolling just to
    // its clock must not freeze the edition explicitly requested at that clock.
    const from = R.world.value?.date;
    followFrom = from;
    runWorld(duration).then(ok => { if (!ok && followFrom === from) followFrom = null; });
  }

  function updateClock(w) {
    const busy = state.run.active, offline = state.conn === 'off';
    $('#ov-date').textContent = shortDate(w.date);
    $('#ov-state').textContent = offline ? 'Нет связи' : busy ? 'Идёт расчёт' : auto.on ? 'Время идёт' : 'Пауза';
    $('#ov-auto').textContent = auto.on ? 'Пауза' : 'Авто';
    $('#ov-auto').disabled = !auto.on && (offline || busy);
    $('#ov-week').disabled = $('#ov-month').disabled = busy || offline || auto.on;
  }

  function checkpoint() {
    const open = [...body.querySelectorAll('details[open]')].map(openKey);
    return { key, open, top: view.scrollTop, active: lastFocus, days: options.days, focus: options.focus };
  }

  function resume(saved) {
    for (const d of body.querySelectorAll('details')) d.open = saved.open.includes(openKey(d));
    const sheet = $('link');
    if (!sheet.sheet) {
      // Do not clamp the scroll against the unstyled document on return.
      page.on(sheet,'load',() => { if (key === saved.key) resume(saved); },{ once:true });
      return;
    }
    const target = [...body.querySelectorAll('button,select,summary')].find(b => controlKey(b) === saved.active);
    target?.focus({preventScroll:true});
    view.scrollTop = saved.top;
    // A dynamic stylesheet may still be in flight on a cold navigation.
    cancelAnimationFrame(scrollFrame);
    scrollFrame = requestAnimationFrame(() => { view.scrollTop = saved.top; });
  }

  function sync() {
    const w = R.world.value, feed = R.news.value;
    if (!w) {
      if (R.world.error) body.innerHTML = errorBox(R.world,'мир');
      return;
    }
    updateClock(w);
    const stamp = saveKey(w);
    if (stamp !== key || (current && w.date < current.date)) {
      if (picker.open) picker.close();
      if ((key && key !== stamp) || (feed && !matches(w,feed))) refetch = R.news.version;
      restore = bookmark?.key === stamp ? bookmark : null;
      bookmark = null;
      key = stamp;
      current = null;
      frozen = false;
      lastFocus = pendingFocus = followFrom = null;
      view.scrollTop = 0;
      body.removeAttribute('data-date');
      body.innerHTML = skeletonBlock();
      options = {
        days: restore?.days || 30, pinned: heroes(ls.get('overview:' + key,[]),w),
        focus: restore && w._by.has(restore.focus) ? restore.focus : null,
      };
      if (refetch != null) R.news.load();
    }
    const ready = matches(w,feed) && (refetch == null || R.news.version > refetch);
    // Changes requested during the WS → news debounce must survive until the
    // matching edition arrives, even though the picker has returned focus.
    const force = pendingFocus && !picker.open;
    const changed = !current || current.digest !== w.digest || current.date !== w.date || current.feed !== R.news.version;
    const interacting = picker.open || body.contains(document.activeElement) ||
      body.querySelector('details[open]') || document.body.classList.contains('has-drawer');
    const follow = followFrom && w.date > followFrom && !interacting;
    const reading = interacting || (!follow && host.getBoundingClientRect().top < view.getBoundingClientRect().top - 8);
    if (follow) frozen = false;
    if (current && changed && reading && !force) frozen = true;
    if (force) frozen = false;
    const hold = current && changed && frozen;
    if (hold || !ready || R.news.error) {
      update.hidden = false;
      status.textContent = R.news.error ? 'Новости недоступны. Повторите загрузку.' :
        hold ? `Вы читаете обзор на ${shortDate(current.date)}. Доступна новая сводка.` : 'Ждём новости на дату мира…';
      if (!current && R.news.error) body.innerHTML = errorBox(R.news,'новости');
      return;
    }
    update.hidden = true;
    status.textContent = '';
    if (!changed && !force) return;
    if (followFrom && w.date > followFrom) followFrom = null;
    current = { date:w.date, digest:w.digest, feed:R.news.version };
    options.pinned = heroes(options.pinned,w);
    if (!w._by.has(options.focus)) options.focus = null;
    body.innerHTML = renderView(w,feed,options);
    body.dataset.date = w.date;
    if (restore) { resume(restore); restore = null; }
    if (force) {
      $(pendingFocus)?.focus({preventScroll:true});
      pendingFocus = null;
      if (!host.contains(document.activeElement)) return;
      document.activeElement.scrollIntoView({block:'nearest'});
    }
  }

  function change(patch,selector) {
    Object.assign(options,patch);
    pendingFocus = selector;
    sync();
  }

  function countDraft() {
    $('#ov-count').textContent = `Выбрано: ${draft.size} из ${MAX_HEROES}`;
    for (const box of picker.querySelectorAll('[data-pick]')) {
      box.checked = draft.has(+box.value);
      box.disabled = !box.checked && draft.size >= MAX_HEROES;
    }
  }

  function showOptions() {
    const rows = results.slice(offset,offset + STEP);
    $('#ov-options').innerHTML = rows.map(r => `<label>
      <input type="checkbox" data-pick value="${r.id}">
      <span>${esc(r.name)} <small>№${r.id} · ${esc(cityName(r.city))}${r.alive === false ? ' · нет в живых' : ''}</small></span>
    </label>`).join('') || '<p>Никого не нашли. Проверьте имя или номер.</p>';
    $('#ov-options').scrollTop = 0;
    $('#ov-range').textContent = results.length ? `${offset+1}–${offset+rows.length} из ${results.length}` : '';
    $('#ov-prev').disabled = offset === 0;
    $('#ov-next').disabled = offset + STEP >= results.length;
    countDraft();
  }

  function search() {
    const q = query.value.trim(), rows = R.world.value.residents;
    results = rows.map(r => ({
      r, score: !q ? (draft.has(r.id) ? 2 : 1) :
        /^#?\d+$/.test(q) ? Number(r.id === +q.replace('#','')) : fuzzyScore(q, r.name + ' ' + cityName(r.city)),
    })).filter(a => a.score > 0).sort((a,b) => b.score-a.score).map(a=>a.r);
    offset = 0;
    showOptions();
  }

  page.on(picker,'close',() => { if (pendingFocus) sync(); });
  page.on(query,'input',search);
  page.on(picker,'change',e => {
    const box = e.target;
    if (!box.hasAttribute('data-pick')) return;
    if (!box.checked) draft.delete(+box.value);
    else if (draft.size < MAX_HEROES) draft.add(+box.value);
    countDraft();
  });
  page.on(body,'focusin',e => { lastFocus = controlKey(e.target); });
  page.on(body,'change',e => {
    if (e.target.id === 'ov-days') change({ days:+e.target.value },'#ov-days');
  });
  page.on(host,'click',e => {
    const b = e.target.closest('button');
    if (!b || b.disabled) return;
    const d = b.dataset;
    if (d.mode || d.person) {
      const focus = d.mode === 'world' ? null : +(d.person || d.star);
      change({ focus },d.person ? `[data-person="${focus}"]` : `[data-mode="${d.mode}"]`);
    } else if (d.life || d.place || b.hasAttribute('data-favourites')) {
      ls.set('peopleFilters',{ ...ls.get('peopleFilters',{}),q:'',age:'',prof:'',city:d.place || '',
        status:d.life || (b.hasAttribute('data-favourites')?'watch':'alive'),view:'cards' });
      go('people');
    } else switch (b.id) {
      case 'ov-god': openGod({}); break;
      case 'ov-week': advance('week'); break;
      case 'ov-month': advance('month'); break;
      case 'ov-auto': setAuto(!auto.on); break;
      case 'ov-update':
        if (R.news.error || !matches(R.world.value,R.news.value)) {
          pendingFocus = '#ov-days';
          R.news.load();
        } else change({},'#ov-days');
        break;
      case 'ov-choose':
        draft = new Set(options.pinned); query.value = ''; search(); picker.showModal(); break;
      case 'ov-prev': offset -= STEP; showOptions(); break;
      case 'ov-next': offset += STEP; showOptions(); break;
      case 'ov-reset': draft.clear(); countDraft(); break;
      case 'ov-cancel': picker.close(); break;
      case 'ov-apply': {
        const pinned = heroes([...draft],R.world.value);
        ls.set('overview:'+key,pinned);
        picker.close();
        change({ pinned, focus:pinned.includes(options.focus) ? options.focus : null },'#ov-choose');
        if (JSON.stringify(ls.get('overview:'+key,null)) !== JSON.stringify(pinned)) {
          status.textContent = 'Не удалось сохранить список в браузере. Выбор действует до выхода из обзора.';
        }
        break;
      }
    }
  });

  page.cleanup(() => {
    cancelAnimationFrame(scrollFrame);
    if (current) bookmark = checkpoint();
    if (picker.open) picker.close();
  });
  page.watch([R.world,R.news,'conn','run','auto'],() => sync());
  R.world.ensure();
  R.news.ensure();
  return page;
}
