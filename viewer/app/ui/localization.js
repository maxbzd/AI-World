// Observer only. Never translate a cached feed snippet or send the post body.
import { esc } from '../core/util.js';
import { R, state, bus } from '../core/store.js';

const words = {
  ru: {
    title:'Языки и города', filters:'Фильтры и языки', sim:'Симуляция · открытые посты R6', close:'Назад',
    ui:'Язык панели', reader:'Оценить для жителя', none:'Не оценивать', target:'Перевод на',
    region:'Город в тексте', any:'Все', lang:'Язык текста', mixed:'Смешанный',
    unknown:'Не определён', unplaced:'Город не указан', search:'Фрагмент оригинала',
    submit:'Найти', loading:'Проверяем источники…', dirty:'Примените фильтры кнопкой «Найти».',
    empty:'Нет совпадений. Смените язык или город.', error:'Источник недоступен или изменился.',
    retry:'Обновить', translate:'Перевести', more:'Показать ещё', found:'Найдено',
    original:'Оригинал', lower:'Риск ниже', higher:'Риск выше', risk:'Непонимание', skill:'Навыки',
    norisk:'Оценка неизвестна', translation:'Локальный разговорник v1',
    price:'Цена неоднозначна. Сверьте разделитель и единицу с автором.',
    already_in_language:'Оригинал уже на этом языке.', unsupported:'Нет подходящей фразы.',
    unavailable:'Переводчик отключён. Доступен только оригинал.', cost:'0 мин · без оплаты',
    note:'До 400 постов. Язык определяет разговорник, не профиль. Оценка учитывает навык каждого языка текста (порог 60%). Просмотр не считается чтением жителя.',
    caution:'Возможны неточности. Сверьте с оригиналом.', hide:'Скрыть перевод', cancel:'Отменить',
    kyiv:'Киев', warsaw:'Варшава', fixed:'фраза', city:'фраза с городом', notice:'объявление',
  },
  uk: {
    title:'Мови й міста', filters:'Фільтри й мови', sim:'Симуляція · відкриті дописи R6', close:'Назад',
    ui:'Мова панелі', reader:'Оцінити для мешканця', none:'Не оцінювати', target:'Переклад на',
    region:'Місто в тексті', any:'Усі', lang:'Мова тексту', mixed:'Змішана',
    unknown:'Не визначено', unplaced:'Місто не вказано', search:'Фрагмент оригіналу',
    submit:'Знайти', loading:'Перевіряємо джерела…', dirty:'Застосуйте фільтри кнопкою «Знайти».',
    empty:'Немає збігів. Змініть мову чи місто.', error:'Джерело недоступне або змінилося.',
    retry:'Оновити', translate:'Перекласти', more:'Показати ще', found:'Знайдено',
    original:'Оригінал', lower:'Ризик нижчий', higher:'Ризик вищий', risk:'Нерозуміння', skill:'Навички',
    norisk:'Оцінка невідома', translation:'Локальний розмовник v1',
    price:'Ціна неоднозначна. Звірте роздільник та одиницю з автором.',
    already_in_language:'Оригінал уже цією мовою.', unsupported:'Немає відповідної фрази.',
    unavailable:'Перекладач вимкнено. Доступний лише оригінал.', cost:'0 хв · без оплати',
    note:'До 400 дописів. Мову визначає розмовник, не профіль. Оцінка враховує навички кожної мови тексту (поріг 60%). Перегляд не є читанням мешканця.',
    caution:'Можливі неточності. Звірте з оригіналом.', hide:'Сховати переклад', cancel:'Скасувати',
    kyiv:'Київ', warsaw:'Варшава', fixed:'фраза', city:'фраза з містом', notice:'оголошення',
  },
};
const names = {ru:'Русский', uk:'Українська', pl:'Polski'};
const options = map => Object.entries(map).map(([key,value]) =>
  `<option value="${esc(key)}">${esc(value)}</option>`).join('');

export function openLocalization() {
  const world = R.world.value;
  if (!world?.localization || !world.world_id || document.querySelector('.loc114')) return;
  if (!document.querySelector('link[data-loc114]')) {
    const link = document.createElement('link');
    link.rel = 'stylesheet'; link.dataset.loc114 = '';
    link.href = new URL('../css/localization.css',import.meta.url);
    document.head.append(link);
  }
  const d = document.createElement('dialog');
  d.className = 'loc114';
  d.setAttribute('aria-labelledby','loc114-title');
  document.body.append(d);
  const $ = sel => d.querySelector(sel);
  let lang = 'ru', t = words.ru, next = 0, flight = null, revision = null, rows = [], shown = 20, provider = false, skills = null;
  const fields = { query:'', region:'', language:'', reader:'', target:'uk' };
  const residents = world.residents.filter(r=>r.alive)
    .map(r=>`<option value="${r.id}">${esc(r.name)} · №${r.id}</option>`).join('');
  function panel() {
    d.lang = lang;
    const select = (key,title,content) =>
      `<label>${title}<select class="select" name="${key}">${content}</select></label>`;
    d.innerHTML = `<header><div><small>${t.sim}</small><h2 id="loc114-title">${t.title}</h2></div>
      <button class="btn" type="button" data-close>${t.close}</button></header>
      <details open><summary>${t.filters}</summary><form>
        ${select('interface',t.ui,options({ru:names.ru,uk:names.uk}))}
        ${select('target',t.target,options(names))}
        ${select('reader',t.reader,options({'':t.none})+residents)}
        ${select('region',t.region,options({'':t.any,kyiv:t.kyiv,warsaw:t.warsaw}))}
        ${select('language',t.lang,options({'':t.any,...names,mixed:t.mixed,unknown:t.unknown}))}
        <label>${t.search}<input class="input" type="search" name="query" maxlength="120" autocomplete="off"></label>
        <button class="btn primary" type="submit">${t.submit}</button>
      </form></details>
      <p class="loc-note">${t.note}</p>
      <p class="loc-note" data-ability></p><div role="status"></div><section></section>`;
    const controls = $('form').elements;
    controls.interface.value = lang;
    for (const [key,value] of Object.entries(fields)) controls[key].value = value;
  }
  function cancel() {
    ++next;
    flight?.abort();
    flight = null;
  }
  function clear(message) {
    cancel();
    rows = []; revision = null;
    $('section').replaceChildren();
    $('[data-ability]').textContent = '';
    $('[role=status]').textContent = message;
  }
  function draw() {
    const status = $('[role=status]');
    const bands = skills ? Object.keys(names).map(key=>
      names[key]+': '+(skills[key]===true?'≥60%':skills[key]===false?'<60%':'?')).join(' · ') : '';
    const person=world._by.get(Number(fields.reader));
    const label=person ? person.name+' #'+person.id+' · ' : '';
    $('[data-ability]').textContent = [bands?label+t.skill+' · '+bands:'',provider?'':t.unavailable].filter(Boolean).join(' · ');
    status.textContent = rows.length ? `${t.found}: ${rows.length} · ${t.cost}` : t.empty;
    $('section').innerHTML = rows.slice(0,shown).map((r,i)=>{
      const p = r.source;
      const labels = r.languages.map(code=>names[code]).join(' + ') || t.unknown;
      const risk = r.risk ? `<p class="loc-note">${t.risk} · ${r.risk==='unknown'?t.norisk:t[r.risk]}</p>` : '';
      return `<article data-row="${i}">
        <div class="loc-tags">${labels} · ${t[r.region]||t.unplaced} · ${t[r.rule]}</div>
        <p class="loc-source">${t.original} · №${p.post_id} · ${esc(world._by.get(p.author)?.name||'')} #${p.author}</p>
        <p class="loc-text" dir="auto" lang="${r.languages.length===1?r.languages[0]:'und'}">${esc(r.original)}</p>
        ${risk}${r.ambiguous?`<p class="loc-warning">${t.price}</p>`:''}
        <div data-result aria-live="polite"></div>
        <button class="btn sm" ${provider?'':'disabled'} data-tr="${i}">${t.translate} · ${names[fields.target]}</button>
      </article>`;
    }).join('') + (shown < rows.length ? `<button class="btn" data-more>${t.more}</button>` : '');
  }
  function renderResult(i,r) {
    const tr = r.translation;
    const article = $(`[data-row="${i}"]`);
    const note = tr.status==='ambiguous_price' ? t.price : t[tr.status];
    article.querySelector('[data-result]').innerHTML = tr.status==='translated'
      ? `<p class="loc-source">${t.translation} · ${names[tr.target]} · ${t.cost}</p>
         <p lang="${tr.target}" class="loc-text">${esc(tr.text)}</p><p class="loc-note">${t.caution}</p>`
      : `<p class="loc-warning">${note||t.error}</p>`;
    const btn = article.querySelector('[data-tr]');
    btn.textContent = tr.status==='translated'? t.hide : t.close;
    btn.dataset.dismiss = '';
    // A translation grows the card above the focused button. On a small
    // screen the result and the undo action must remain in reach.
    if (tr.status==='translated' && matchMedia('(max-width:630px)').matches) $('details').open=false;
    article.scrollIntoView({block:'nearest',behavior:'instant'});
  }
  async function load(i = null) {
    cancel();
    const token = next;
    const source = i===null ? null : rows[i];
    const req = {world_id:world.world_id, region:fields.region||null, language:fields.language||null,
      reader:Number(fields.reader)||null, query:fields.query};
    if (source) req.translate = {...source.source,revision,target:fields.target};
    else { $('section').replaceChildren(); $('[data-ability]').textContent=''; shown=20; }
    const status = $('[role=status]');
    status.innerHTML = `${t.loading} <button class="btn sm" data-cancel>${t.cancel}</button>`;
    const ctl = flight = new AbortController();
    const timer = setTimeout(()=>ctl.abort(),12000);
    try {
      const response = await fetch('/api/localization',{method:'POST',cache:'no-store',
        signal:ctl.signal,headers:{'Content-Type':'application/json'},body:JSON.stringify(req)});
      if (!response.ok) throw Error('unavailable');
      const data = await response.json();
      if (next!==token || !d.open || R.world.value!==world) return;
      if (data.world_id!==req.world_id || data.reader!==req.reader || !Array.isArray(data.rows)
          || !Number.isSafeInteger(data.revision)) throw Error('stale');
      if (source) {
        if (!provider || data.provider_available!==true) throw Error('unavailable');
        const row = data.rows[0];
        if (data.revision!==revision || data.rows.length!==1 ||
          Object.keys(source.source).some(k=>source.source[k]!==row.source[k]) ||
          source.original!==row.original || !row.translation ||
          (row.translation.status==='translated' && (row.translation.target!==fields.target
            || row.translation.provider!=='r6-phrasebook-v1'))) throw Error('stale');
        status.textContent = `${t.found}: ${rows.length} · ${t.cost}`;
        renderResult(i,row);
      } else {
        rows=data.rows; revision=data.revision; skills=data.skills; provider=data.provider_available===true; draw();
      }
    } catch {
      if (next===token && d.open) {
        clear(t.error);
        status.innerHTML += ` <button class="btn sm" data-reload>${t.retry}</button>`;
      }
    } finally {
      clearTimeout(timer);
      if (token===next) flight=null;
    }
  }
  panel();
  const close = () => { cancel(); if (d.open) d.close(); };
  const offs = [
    R.world.subscribe(() => { if (R.world.value!==world || R.world.error) close(); }),
    bus.on('route',close),bus.on('run',run=>{ if (run.active) close(); }),
    bus.on('conn',conn=>{ if (conn==='off') close(); }),
  ];
  d.onclose = () => {
    cancel();
    for (const off of offs) off();
    d.remove();
    document.querySelector('[data-localization]')?.focus();
  };
  d.onkeydown = e => e.stopPropagation();
  d.onsubmit = e => { e.preventDefault(); load(); };
  d.oninput = e => {
    const {name,value}=e.target;
    if (name==='interface') {
      cancel(); lang=value; t=words[lang]; panel(); $('[name=interface]').focus(); load();
    } else if (Object.hasOwn(fields,name)) {
      fields[name]=value;
      if (name==='query') clear(t.dirty); else load();
    }
  };
  d.onclick = e => {
    const b=e.target.closest('button');
    if (!b) return;
    if (b.hasAttribute('data-close')) close();
    else if (b.hasAttribute('data-reload')) load();
    else if (b.hasAttribute('data-cancel')) clear(t.dirty);
    else if (b.hasAttribute('data-more')) { cancel(); const first=shown; shown+=20; draw(); $(`[data-tr="${first}"]`)?.focus(); }
    else if (b.hasAttribute('data-dismiss')) {
      cancel(); $('details').open=true; b.closest('article').querySelector('[data-result]').replaceChildren();
      delete b.dataset.dismiss; b.textContent=`${t.translate} · ${names[fields.target]}`;
      $('[role=status]').textContent=`${t.found}: ${rows.length} · ${t.cost}`;
    } else if (b.hasAttribute('data-tr')) load(Number(b.dataset.tr));
  };
  d.showModal();
  $('[name=query]').focus();
  load();
}
