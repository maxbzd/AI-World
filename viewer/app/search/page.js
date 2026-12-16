// Local observer search. Never write words, snippets or refs into the URL or storage.
import { R, bus, state } from '../core/store.js';
import { route, PAGES, go } from '../core/router.js';
import { esc } from '../core/util.js';
import { createPage } from '../ui/kit.js';
import { search, strategies, visible, pin, resolve } from './rank.js';

const options = values => values.map(v=>`<option value="${esc(v)}">${esc(v)}</option>`).join('');
const engines = Object.entries(strategies).map(([id,[title,rule]]) =>
  `<label><input type="radio" name="strategy" value="${id}" ${id==='google'?'checked':''}>
    <span><strong>${title}</strong><small>${rule}</small></span></label>`).join('');
const layout = `<section class="page s109" aria-labelledby="s109-title">
  <header><p>AI WORLD · СИМУЛЯЦИЯ</p><h1 id="s109-title">Поиск по миру</h1>
  <div>До 60 открытых публикаций. Это игровые правила, не алгоритмы компаний.
    Запрос остаётся на этом устройстве.</div></header>
  <form role="search" autocomplete="off">
    <fieldset><legend class="sr-only">Правило выдачи</legend>${engines}</fieldset>
    <div class="s109-query">
      <input id="s109-q" name="words" type="search" aria-label="Слова запроса"
        spellcheck="false" maxlength="180" placeholder="Тема, имя или слова из текста">
      <button class="btn primary" type="submit">Найти</button>
    </div>
    <div class="s109-refine">
      <label>Категория<select name="topic"><option value="">Все темы</option></select></label>
      <label>Период<select name="period"><option value="">За всё время</option>
        <option value="1">Последние сутки</option><option value="7">7 дней</option>
        <option value="30">30 дней</option></select></label>
      <label>Место в тексте<input name="place" maxlength="60" spellcheck="false"
         placeholder="Город или район"></label>
      <label class="s109-check"><input type="checkbox" name="phrase">Точная фраза</label>
    </div>
    <button type="button" class="btn" data-remove hidden></button>
  </form>
  <div role="status" aria-live="polite" data-label></div>
  <div data-list></div>
</section>`;

function excerpt(d) {
  const words=Array.from(d.text);
  return esc(words.slice(0,165).join('')+(words.length>165?'…':''));
}
function byline(d) {
  return `<small>${esc(d.name)} · автор №${d.author} · запись №${d.target.id}</small>`;
}
function result({doc:d,reasons}, i) {
  return `<article>
    <div class="s109-line"><button class="ent" data-open="${i}">${esc(d.title||'Без темы')}</button>
      ${byline(d)}</div>
    <p>${excerpt(d)}</p><div class="s109-line">
      <small>${esc(reasons.join(' · '))}</small>
      <button class="ent" data-by="${i}">Только этот автор</button></div></article>`;
}

export default function mount(host) {
  const page=createPage(host);
  const sheet=document.createElement('link');
  sheet.rel='stylesheet';
  sheet.href=new URL('./style.css', import.meta.url).href;
  document.head.append(sheet);
  page.cleanup(()=>sheet.remove());
  let active=true, world, request, revision, checking=false, author, refs=[], detail;
  host.innerHTML=layout;
  const $=q=>host.querySelector(q);
  const form=$('form'), f=form.elements, label=$('[data-label]'), list=$('[data-list]');
  const same=()=>active && route.page==='search' && R.world.value?.world_id===world;
  const clear=()=>{
    request?.abort(); request=null;
    // Clearing results must not stop scope checks while topic labels remain.
    refs=[]; detail=null;
    list.replaceChildren();
    label.textContent='';
    form.hidden=false;
  };
  function unavailable(message, retry=true) {
    clear();
    revision=null;
    const reset=retry && f.topic.value!=='';
    f.topic.innerHTML='<option value="">Все темы</option>';
    label.textContent=message+(reset?' Фильтр темы снят.':'');
    if (retry) list.innerHTML='<button class="btn" data-again>Проверить заново</button>';
    else { form.reset(); form.hidden=true; author=null; }
  }
  function invalidate() {
    if (!same()) return unavailable('Мир сменился. Откройте поиск заново.',false);
    unavailable('Мир обновился. Запрос нужно проверить заново.');
  }
  async function read(path,signal) {
    const r=await fetch(path,{mode:'same-origin', redirect:'error', cache:'no-store',
      headers:{'X-AIWorld-World':world},signal});
    if (!r.ok) throw Error(r.status===409 && path.endsWith('/scope')?'scope':'unavailable');
    const data=await r.json();
    if (data.world_id!==world) throw Error('scope');
    return data;
  }
  // Re-read the exact pinned record, not a fresh word match with the same heading.
  async function load(ref=null, browser=false, focus=null) {
    if (!same() || !world || !R.world.value?.search109 || state.run.active) return invalidate();
    const words=f.words.value.trim();
    const filters={topic:f.topic.value, local:f.place.value,
      days:f.period.value ? Number(f.period.value) : null, phrase:f.phrase.checked, author};
    const engine=f.strategy.value;
    clear();
    label.textContent='Проверяем открытые записи…';
    list.innerHTML='<button data-stop class="btn">Отменить</button>';
    const job=request=new AbortController();
    const live=()=>same() && request===job && !job.signal.aborted && !document.hidden;
    try {
      const snapshot=await read('/api/search',job.signal);
      if (!live()) return;
      const docs=visible(snapshot,world);
      const found=ref ? resolve(snapshot,world,ref) : null;
      const bridge=browser ? await import('../browser/entry.js') : null;
      if (!live()) return;
      const stamp=await read('/api/search/scope',job.signal);
      if (!live()) return;
      if (stamp.revision!==snapshot.revision || state.run.active) return invalidate();
      revision=stamp.revision;
      list.replaceChildren();
      const topics=[...new Set(docs.map(d=>d.title).filter(Boolean))].sort();
      f.topic.innerHTML='<option value="">Все темы</option>'+options(topics);
      if (filters.topic && !topics.includes(filters.topic)) return invalidate();
      f.topic.value=filters.topic;
      if (ref) {
        if (!found) return unavailable('Эта версия больше недоступна.');
        if (browser) {
          if (bridge.fromPost(R.world.value,{id:found.target.id, author:found.author,
            text:found.text,visibility:'public'})) return go('browser');
          return unavailable('Браузер не смог подтвердить эту запись.');
        }
        detail=pin(found); form.hidden=true;
        label.textContent='Источник · публикация, версия '+found.target.version;
        list.innerHTML=`<article><button class="ent" data-back>← К результатам</button>
          <h2>${esc(found.title||'Без темы')}</h2>${byline(found)}<p>${esc(found.text)}</p>
          <small>Минута мира ${found.published_minute} · событие №${found.source_seq}</small>
          ${PAGES.includes('browser') ? '<button class="btn" data-browser>Открыть в игровом браузере</button>' : ''}
        </article>`;
        $('[data-back]').focus();
        return;
      }
      if (!words) {
        label.textContent=docs.length ? 'Что ищем? Введите до 16 слов.' : 'Открытых публикаций пока нет.';
        list.innerHTML=topics.filter(t=>t.length<=180 && t.split(/\s+/).length<=16).slice(0,5).map(t=>`<button class="btn" data-example="${esc(t)}">${esc(t)}</button>`).join('');
        return;
      }
      const {hits,fixes}=search(snapshot,world,words,filters,engine);
      refs=hits.map(h=>pin(h.doc));
      const note=fixes.length ? ' · Исправление: '+fixes.map(([a,b])=>a+' → '+b).join(', ') : '';
      label.textContent=hits.length ? 'Показано: '+hits.length+' из первых пяти'+note :
        'Ничего не найдено. Проверьте слова или снимите фильтры.';
      list.innerHTML=hits.map(result).join('') || '<button class="btn" data-reset>Снять фильтры</button>';
      if (focus) {
        const index=refs.findIndex(r=>r.source_seq===focus.source_seq && r.target.id===focus.target.id);
        ($('[data-open="'+index+'"]')||f.words).focus();
      }
    } catch (e) {
      if (live() && e.message==='scope') return unavailable('Мир сменился. Откройте поиск заново.',false);
      if (live()) unavailable(e.message==='length'?'Сократите запрос до 16 слов.':'Не удалось проверить открытые записи.');
    } finally {
      if (request===job) request=null;
    }
  }
  function by(id) {
    author=id;
    const remove=$('[data-remove]');
    remove.hidden=!id;
    remove.textContent=id ? 'Автор №'+id+' ×' : '';
    load();
  }
  function stop() {
    clear();
    label.textContent='Поиск отменён.';
    f.words.focus();
  }
  page.on(form,'submit',e=>{e.preventDefault();load();});
  page.on(form,'input',e=>{
    if (e.target===f.words || e.target===f.place) clear();
  });
  page.on(form,'change',e=>{if(e.target!==f.words && e.target!==f.place)load();});
  page.on(host,'click',e=>{
    const b=e.target.closest('button');
    if (!b) return;
    const a=b.dataset;
    if ('open' in a) load(refs[a.open]);
    else if ('by' in a) by(refs[a.by]?.author);
    else if ('remove' in a) by(undefined);
    else if ('back' in a) load(null,false,detail);
    else if ('browser' in a) load(detail,true);
    else if ('again' in a) load();
    else if ('stop' in a) stop();
    else if ('reset' in a) {
      f.topic.value=f.period.value=f.place.value=''; f.phrase.checked=false; by(undefined);
    } else if ('example' in a) { f.words.value=a.example; load(); }
  });
  page.on(host,'keydown',e=>{
    if (e.key!=='Escape') return;
    if (request) {e.preventDefault(); stop();}
    else if (detail) {e.preventDefault();load(null,false,detail);}
  });
  function start() {
    const w=R.world.value;
    if (!w) { form.hidden=true; label.textContent='Загружаем мир…'; return; }
    if (!w.search109) return unavailable('Поиск выключен.',false);
    if (world && world!==w.world_id) return invalidate();
    world=w.world_id;
    load();
  }
  page.cleanup(R.world.subscribe(start));
  page.cleanup(bus.on('run',r=>{if (r.active && same()) invalidate();}));
  page.on(document,'visibilitychange',()=>{
    if (document.hidden) unavailable('Поиск приостановлен.');
    else start();
  });
  const timer=setInterval(async()=>{
    if (checking || !same() || document.hidden || !revision) return;
    const current=revision;
    checking=true;
    try {
      const stamp=await read('/api/search/scope');
      if (same() && current===revision && stamp.revision!==revision) invalidate();
    } catch (error) {
      if (same() && current===revision) {
        if (error.message==='scope') unavailable('Мир сменился. Откройте поиск заново.',false);
        else invalidate();
      }
    }
    finally { checking=false; }
  },1500);
  page.cleanup(()=>{active=false;request?.abort();clearInterval(timer);});
  start();
  return page;
}
