import { societyFilters } from '../ui/resident-society.js';
// ЛЮДИ: поиск, фильтры, сортировка; таблица (виртуализированная) и карточки.
import { esc, nf, uahc, count, plural, ls, debounce, fuzzyScore } from '../core/util.js';
import { R } from '../core/store.js';
import { lifeTerms } from '../ui/resident-terms.js';
import { cityName, distName, profName, profOf, avatar } from '../core/dict.js';
import { pageHead, emptyState, errorBox, skeletonRows, createPage } from '../ui/kit.js';
import { icon } from '../ui/icons.js';
import { mountVTable } from '../ui/vtable.js';
import { openResident } from '../core/router.js';
import { openGod } from '../ui/god.js';

const AGES = [['', 'Любой возраст'], ['0-17', 'Дети до 18'], ['18-200', 'Взрослые 18+'], ['0-24', 'до 25'], ['25-39', '25–39'], ['40-59', '40–59'], ['60-200', '60 и старше']];
const SORTS = [['nw', 'Капитал'], ['name', 'Имя'], ['age', 'Возраст'], ['followers', 'Подписчики'], ['mood', 'Настроение'], ['ties', 'Связи']];
const moodColor = m => `hsl(${Math.round(Math.max(0, Math.min(100, m)) * 1.54)} 58% 68%)`;

function rowsOf(w) {
  return w.residents.map(r => ({
    r, id: r.id, name: r.name, age: r.age, alive: r.alive !== false, city: r.city, cityRu: cityName(r.city), prof: r.profession || '', profRu: profOf(r.profession, r.age),
    nw: r.net_worth_uah || 0, mood: r.body?.mood ?? 0, followers: r.followers || 0, ties: (r.relations || []).length, district: r.district,
    hay: `${r.name} ${profOf(r.profession, r.age)} ${r.profession || ''} ${cityName(r.city)} ${r.id}`,
  }));
}

export default function mount(host) {
  const F = { q: '', city: '', prof: '', status: 'all', age: '', view: innerWidth<=720?'cards':'table', sort: { key: 'nw', dir: -1 } };
  const page = createPage(host, { fill: true });
  Object.assign(F, ls.get('peopleFilters', {})); // фильтр мог поменять другой экран (например, планета)
  if (!F.sort || !SORTS.some(([k])=>k===F.sort.key)) F.sort={key:'nw',dir:-1};
  let vt = null, all = [], shown = [], max = 1, cardsN = 60;
  const save = () => ls.set('peopleFilters', F);

  function apply() {
    let list = all;
    if (F.status === 'watch') list = list.filter(x=>x.r.observed); else if (F.status === 'alive') list = list.filter(x => x.alive); else if (F.status === 'dead') list = list.filter(x => !x.alive);
    if (['has_plans','has_promises','has_projects','has_drafts'].includes(F.status) || societyFilters.some(([key]) => key === F.status)) {
      list = list.filter(x => x.r[F.status] && (x.alive || F.status === 'has_drafts'));
    }
    if (F.city) list = list.filter(x => x.city === F.city);
    if (F.prof) list = list.filter(x => x.prof === F.prof);
    if (F.age) { const [a, b] = F.age.split('-').map(Number); list = list.filter(x => x.age >= a && x.age <= b); }
    if (F.q.trim()) { const q = F.q.trim(); list = list.map(x => ({ x, s: fuzzyScore(q, x.hay) })).filter(o => o.s > 0).sort((a, b) => b.s - a.s).map(o => o.x); }
    shown = list;
  }
  const columns = [
    { key: 'name', label: 'Человек', width: '28%', sort: x => x.name, render: x => `<div class="name-cell">${avatar(x.name, 32, x.alive, true)}<div><b title="${esc(x.cityRu)} · ${esc(x.profRu)} · ${x.age}">${x.r.observed?'★ ':''}${esc(x.name)}</b><small>${esc(x.profRu)}</small></div></div>` },
    { key: 'age', label: 'Возраст', width: 84, align: 'r', sort: x => x.age, render: x => `<span class="num">${x.age}</span>` },
    { key: 'city', label: 'Город', width: '13%', sort: x => x.cityRu, render: x => `<span>${esc(x.cityRu)}</span>${x.city === 'kyiv' && x.district ? `<small class="dim" style="display:block;font-size:11px">${esc(distName(x.district))}</small>` : ''}` },
    { key: 'nw', label: 'Капитал', width: 150, align: 'r', sort: x => x.nw, render: x => `<span class="nw-cell"><b class="num" style="font-weight:550">${uahc(x.nw)}</b><i><em style="width:${Math.max(1.5, x.nw / max * 100).toFixed(1)}%"></em></i></span>` },
    { key: 'mood', label: 'Настроение', width: 150, sort: x => x.mood, render: x => `<span class="mood-cell"><span class="meter" style="--v:${x.mood};--c:${moodColor(x.mood)}"><i></i></span><b class="num">${Math.round(x.mood)}</b></span>` },
    { key: 'followers', label: 'Подписчики', width: 120, align: 'r', sort: x => x.followers, render: x => `<span class="num">${nf(x.followers)}</span>` },
    { key: 'ties', label: 'Связи', width: 84, align: 'r', sort: x => x.ties, render: x => `<span class="num">${x.ties}</span>` },
    { key: 'status', label: 'Статус', width: 104, align: 'c', sort: x => (x.alive ? 1 : 0), render: x => x.alive ? `<span class="chip pos">${lifeTerms(x.r).alive}</span>` : `<span class="chip">${lifeTerms(x.r).dead}</span>` },
  ];

  function shell() {
    const w = R.world.value;
    const cities = [...new Set(w.residents.map(r => r.city))].sort((a, b) => cityName(a).localeCompare(cityName(b), 'ru'));
    const profs = [...new Set(w.residents.map(r => r.profession || ''))].filter(Boolean).sort((a, b) => profName(a).localeCompare(profName(b), 'ru'));
    host.innerHTML = `<div class="page fit wide" style="max-width:1560px;margin:0 auto;width:100%">
      ${pageHead('Жители', `<span id="pp-sub" aria-live="polite"></span><button type="button" id="play-reset" aria-label="Сбросить фильтры жителей" hidden>Сбросить фильтры</button>`, `<div id="pp-quick" role="group" aria-label="Быстрые фильтры">
        <button class="btn" data-status="watch">${icon('star')}Подписки</button>
        <button class="btn" data-status="has_promises">Дали обещание</button>
        <button class="btn" data-status="has_projects">Общие проекты</button>
        <button class="btn" data-status="has_plans">Есть планы</button>
      </div><button class="btn" id="pp-god">${icon('bolt')}Режим Бога…</button>`)}
      <div class="filters">
        <div class="search-box" style="width:280px">${icon('search')}<input class="input" data-local-search id="pp-q" placeholder="Имя, профессия, город…  /" value="${esc(F.q)}" autocomplete="off"></div>
        <select class="select" id="pp-city" aria-label="Город"><option value="">Все города</option>${cities.map(c => `<option value="${esc(c)}"${F.city === c ? ' selected' : ''}>${esc(cityName(c))}</option>`).join('')}</select>
        <select class="select" id="pp-prof" aria-label="Профессия"><option value="">Любая профессия</option>${profs.map(p => `<option value="${esc(p)}"${F.prof === p ? ' selected' : ''}>${esc(profName(p))}</option>`).join('')}</select>
        <select class="select" id="pp-age" aria-label="Возраст">${AGES.map(([v, l]) => `<option value="${v}"${F.age === v ? ' selected' : ''}>${l}</option>`).join('')}</select>
        <select class="select" id="pp-status" aria-label="Статус и дела">${[['all', 'Все жители'], ['alive','Живые'], ['dead','Умершие'], ['watch','★ Подписки'], ['has_plans','Есть планы'], ['has_promises','Дали обещание'], ['has_projects','Общие проекты'], ['has_drafts','Готовые черновики'], ...societyFilters].map(([v,l]) => `<option value="${v}"${F.status === v ? ' selected' : ''}>${l}</option>`).join('')}</select>
        <span class="grow"></span>
        <select class="select" id="pp-sort" aria-label="Сортировка" style="display:none">${SORTS.map(([k, l]) => `<option value="${k}"${F.sort.key === k ? ' selected' : ''}>↓ ${l}</option>`).join('')}</select>
        <div class="seg" id="pp-view"><button data-v="table" class="${F.view === 'table' ? 'on' : ''}" data-tip="Таблица" aria-label="Таблица">${icon('list')}</button><button data-v="cards" class="${F.view === 'cards' ? 'on' : ''}" data-tip="Карточки" aria-label="Карточки">${icon('grid')}</button></div>
      </div>
      <div id="pp-body" style="flex:1;min-height:0;display:flex;flex-direction:column"></div>
    </div>`;
    const $ = s => host.querySelector(s);
    // Запрос нужен при следующем открытии, даже если список уже закрыт.
    const upd = debounce(() => body(), 140);
    $('#pp-q').oninput = e => { F.q = e.currentTarget.value; save(); upd(); };
    page.cleanup(() => { upd.cancel(); vt?.destroy(); });
    $('#pp-quick').onclick = e => {
      const b = e.target.closest('[data-status]'); if (!b) return;
      const el = $('#pp-status');
      el.value = F.status === b.dataset.status ? 'all' : b.dataset.status;
      el.dispatchEvent(new Event('change'));
    };
    $('#play-reset').onclick = () => {
      Object.assign(F, { q:'', city:'', prof:'', status:'all', age:'' });
      for (const k of ['city','prof','status','age','q']) $('#pp-'+k).value = F[k];
      save(); body(); $('#pp-q').focus();
    };
    $('#pp-city').onchange = e => { F.city = e.target.value; save(); body(); };
    $('#pp-prof').onchange = e => { F.prof = e.target.value; save(); body(); };
    $('#pp-age').onchange = e => { F.age = e.target.value; save(); body(); };
    $('#pp-status').onchange = e => { F.status = e.target.value; save(); body(); };
    $('#pp-view').onclick = e => { const b = e.target.closest('[data-v]'); if (!b) return; F.view = b.dataset.v; save(); $('#pp-view').querySelectorAll('button').forEach(x => x.classList.toggle('on', x === b)); body(true); };
    $('#pp-sort').onchange = e => { F.sort = { key: e.target.value, dir: e.target.value === 'name' ? 1 : -1 }; save(); body(); };
    $('#pp-god').onclick = () => openGod({});
  }

  function body(viewChanged) {
    const w = R.world.value; if (!w) return;
    all = rowsOf(w); max = Math.max(1, ...all.map(x => x.nw));
    apply();
    const el = host.querySelector('#pp-body'); if (!el) return;
    const alive = shown.filter(x => x.alive).length;
    const filtered = Boolean(F.q || F.city || F.prof || F.age || F.status!=='all');
    host.querySelector('#play-reset').hidden = !filtered;
    for (const button of host.querySelectorAll('#pp-quick [data-status]')) {
      const k = button.dataset.status;
      const active = k===F.status;
      button.hidden = !active && k!=='watch' && !all.some(({r,alive})=>alive && r[k]);
      button.classList.toggle('on',active);
      button.setAttribute('aria-pressed',String(active));
    }
    host.querySelector('#pp-sub').textContent = filtered
      ? `Найдено ${nf(shown.length)} из ${nf(all.length)} · живых ${nf(alive)}`
      : `${nf(all.length)} ${plural(all.length, 'человек', 'человека', 'человек')} в мире`;
    const sortSel = host.querySelector('#pp-sort'); sortSel.style.display = F.view === 'cards' ? '' : 'none'; sortSel.value = F.sort.key;
    const emptyHtml = F.status==='watch' && all.length && !all.some(x=>x.r.observed)
      ? emptyState('star','Пока нет подписок','Откройте досье жителя и включите наблюдение. Здесь можно будет быстро вернуться к знакомым людям.', '<button class="btn" id="pp-reset">Ко всем жителям</button>')
      : emptyState('people', all.length ? 'Никого не нашли' : 'В мире пока нет жителей', all.length ? 'Измените запрос или сбросьте фильтры.' : 'Создайте мир командой <span class="mono">aiworld new</span>.', all.length ? '<button class="btn" id="pp-reset">Сбросить фильтры</button>' : '');
    if (F.view === 'table') {
      if (viewChanged || !vt || !el.querySelector('.vt')) {
        vt?.destroy(); el.innerHTML = '<div class="vt-host" style="flex:1;min-height:0;display:flex;flex-direction:column"><div id="pp-tbl" style="flex:1;min-height:0"></div></div>';
        vt = mountVTable(el.querySelector('#pp-tbl'), { columns, rows: shown, sort: F.sort, empty: emptyHtml, onRow: x => openResident(x.id), onSort: s => { F.sort = s; save(); } });
        // сортировка таблицы: порядок хранится внутри vtable; для консистентности подхватываем F.sort
      } else vt.setRows(shown);
      vt.setSort(F.sort);
    } else {
      vt?.destroy(); vt = null;
      const key = F.sort.key, dir = F.sort.dir;
      const sorted = [...shown].sort((a, b) => { const x = key === 'name' ? a.name : a[key], y = key === 'name' ? b.name : b[key]; return (typeof x === 'string' ? x.localeCompare(y, 'ru') : x - y) * dir; });
      if (viewChanged) cardsN = 60;
      const part = sorted.slice(0, cardsN);
      el.innerHTML = `<div class="cards-scroll"><div class="pcards">${part.map(cardHtml).join('')}</div>${sorted.length > cardsN ? `<div class="load-more"><button class="btn" id="pp-more">Показать ещё ${Math.min(60, sorted.length - cardsN)} из ${nf(sorted.length - cardsN)}</button></div>` : ''}${sorted.length ? '' : emptyHtml}</div>`;
      el.querySelector('#pp-more')?.addEventListener('click', () => { cardsN += 60; body(); });
      el.querySelector('.cards-scroll').onclick = e => { const c = e.target.closest('[data-card]'); if (c && !e.target.closest('[data-r],[data-c]')) openResident(Number(c.dataset.card)); };
    }
    if (!shown.length && F.view==='table') {
      const cell=el.querySelector('.vt tbody td');
      if (cell) cell.innerHTML=emptyHtml;
    }
    el.querySelector('#pp-reset')?.addEventListener('click', () => host.querySelector('#play-reset').click());
  }
  const cardHtml = x => `<button class="card hover pcard${x.alive ? '' : ' dead'}" data-card="${x.id}">
      <div class="top">${avatar(x.name, 44, x.alive, true)}<div class="grow" style="min-width:0"><b class="ellipsis">${esc(x.name)}</b><small>${esc(x.profRu)} · ${x.age}</small></div></div>
      <div class="nums"><div><small>Капитал</small><b class="num gold">${uahc(x.nw)}</b></div><div class="right"><small>Подписчики</small><b class="num">${nf(x.followers)}</b></div></div>
      <div class="mood-cell" style="width:100%"><span class="meter" style="--v:${x.mood};--c:${moodColor(x.mood)}"><i></i></span><b class="num">${Math.round(x.mood)}</b></div>
      <div class="dim" style="font-size:12px">${icon('pin')} ${esc(x.cityRu)}${x.city === 'kyiv' && x.district ? ' · ' + esc(distName(x.district)) : ''}</div></button>`;

  let built = false;
  page.watch([R.world], () => {
    const w = R.world.value;
    if (!w) { host.innerHTML = `<div class="page">${pageHead('Жители', 'Загружаю…')}${R.world.error ? errorBox(R.world, 'список жителей') : skeletonRows(10)}</div>`; built = false; return; }
    if (!built) { shell(); built = true; body(true); } else body();
  });
  R.world.ensure();
  return page;
}
void count;
