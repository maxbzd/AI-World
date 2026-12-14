// НАСТРОЙКИ: сервер и данные, внешний вид, горячие клавиши, старый просмотрщик, о программе.
import { esc, nf, ruDate, ls, count } from '../core/util.js';
import { R, state, bus, eventsBuf } from '../core/store.js';
import { settings, setSetting } from '../core/settings.js';
import { get, post, ORIGIN } from '../core/api.js';
import { pageHead, createPage } from '../ui/kit.js';
import { icon } from '../ui/icons.js';
import { toast } from '../ui/toast.js';
import { toggleSidebar } from '../ui/shell.js';

const KEYS = [['Ctrl K', 'Командная палитра: поиск людей, компаний, страниц и действий'], ['/', 'Фокус на поиск страницы (или палитра)'], ['Esc', 'Закрыть окно, ящик или меню'], ['[', 'Свернуть или развернуть боковую панель'], ['Alt 1', 'Прокрутить мир на 1 день'], ['Alt 2', 'Прокрутить мир на неделю'], ['Alt 3', 'Прокрутить мир на месяц'], ['Alt A', 'Автопрокрутка вкл/выкл'], ['Alt G', 'Режим Бога']];

export default function mount(host) {
  const page = createPage(host);
  let ping = null, usage=null, draftLimit;
  let section = 'look', costError = false, mounted = true;
  page.cleanup(() => { mounted = false; });
  async function costs(limit) {
    try {
      costError = false;
      usage = await (limit===undefined ? get('/api/usage') : post('/api/usage',{limit}));
      if(limit!==undefined){draftLimit=undefined;toast.success('Лимит сохранён')}
      render();
    } catch(e){costError = true; render(); if (limit!==undefined) toast.error('Не удалось записать лимит',e.message)}
  }
  function budget(){
    if(!usage) return `<div class="card" data-panel="engine"><div class="card-h"><h3>Запросы ИИ</h3></div><div class="card-b"><p class="muted">${costError?'Не удалось получить данные об использовании ИИ.':'Загружаем данные…'}</p>${costError?'<button class="btn" id="usage-retry">Повторить</button>':''}</div></div>`;
    const sum=k=>usage.models.reduce((n,x)=>n+x.usage[k],0);
    return `<div class="card" data-panel="engine"><div class="card-h"><h3>ИИ · с открытия мира</h3><span class="grow"></span><button class="btn sm" id="usage-refresh">Обновить</button></div><div class="card-b">
      ${costError ? '<p role="status" class="neg">Не удалось обновить расход. Показаны последние полученные данные.</p>' : ''}
      <div class="kv"><span>Запросы</span><b>${nf(sum('calls'))} / ${usage.decision_limit||'∞'}</b></div>
      <div class="kv"><span>Токены · вход / выход</span><b>${nf(sum('prompt_tokens'))} / ${nf(sum('completion_tokens'))}</b></div>
      <div class="kv"><span>Повторы · ошибки формата · ошибки API</span><b>${nf(sum('retries'))} · ${nf(sum('parse_failures'))} · ${nf(sum('errors'))}</b></div>
      ${usage.asked_ahead ? `<div class="kv"><span>Пригодились запросы, сделанные заранее</span><b>${nf(usage.asked_ahead_used)} из ${nf(usage.asked_ahead)}</b></div>` : ''}
      ${sum('substituted') ? `<div class="kv"><span>Провайдер заменил модель</span><b>${nf(sum('substituted'))}</b></div>` : ''}
      ${usage.models.map(m=>`<div class="kv"><span>${esc(m.name)}</span><b>${nf(m.usage.calls)} зап.</b></div>`).join('')}
      <label>Порог запросов на сеанс <input id="limit" class="input" type="number" min="0" max="10000000" value="${esc(String(draftLimit??usage.decision_limit))}"></label>
      <button class="btn sm" id="limit-save">Сохранить</button>
      <p class="muted">После порога новые решения жителей переходят на встроенную логику. 0 — без ограничения. Это не денежный лимит. Текущие запросы могут превысить порог. Редактор и генерация изображений в счётчик не входят.</p>
    </div></div>`;
  }
  async function measure() {
    const t0 = performance.now();
    try { await get('/api/news?limit=1'); ping = { ok: true, ms: Math.round(performance.now() - t0) }; } catch { ping = { ok: false }; }
    render();
  }
  function render() {
    if (!mounted) return;
    const active = document.activeElement;
    const restore = host.contains(active) && active.id;
    const w = R.world.value;
    host.innerHTML = `<div class="page">
      ${pageHead('Настройки', '', `<div class="seg" id="st-sections" role="group" aria-label="Раздел настроек">
        <button id="st-look" data-section="look">Интерфейс</button>
        <button id="st-engine" data-section="engine">Мир и ИИ</button>
        <button id="st-help" data-section="help">О программе</button>
      </div>`)}
      <div class="set-grid">
        ${budget()}
        <div class="card" data-panel="engine"><div class="card-h"><h3>Сервер и данные</h3><span class="grow"></span><button class="btn sm" id="st-ping">${icon('refresh')}Проверить</button></div><div class="card-b">
          <div class="kv"><span>Адрес</span><b class="mono">${esc(ORIGIN)}</b></div>
          <div class="kv"><span>API</span><b><span class="status-dot${ping && !ping.ok ? ' bad' : ''}"></span>${ping ? (ping.ok ? `отвечает · ${ping.ms} мс` : 'не отвечает') : 'не проверялось'}</b></div>
          <div class="kv"><span>WebSocket</span><b><span class="status-dot${state.conn === 'on' ? '' : ' bad'}"></span>${state.conn === 'on' ? 'подключён' : state.conn === 'connecting' ? 'подключаюсь…' : 'нет связи'}</b></div>
          <div class="kv"><span>Дата мира</span><b>${w ? ruDate(w.date) : '—'}</b></div>
          <div class="kv"><span>Зерно мира</span><b class="mono">${w ? esc(String(w.seed)) : '—'}</b></div>
          <div class="kv"><span>Контрольная сумма</span><b class="mono">${w ? esc(String(w.digest)) : '—'}</b></div>
          <div class="kv"><span>Жителей / бизнесов / постов</span><b class="num">${w ? `${nf(w.residents.length)} / ${nf(w.businesses.length)} / ${Array.isArray(w.posts)?nf(w.posts.length):'—'}` : '—'}</b></div>
          <div class="kv"><span>Последнее событие</span><b class="num">№ ${nf(state.headSeq || state.lastSeq)}</b></div>
          <div class="kv"><span>События в памяти браузера</span><b class="num">${nf(eventsBuf.list.length)}</b></div>
        </div></div>
        <div class="card" data-panel="look"><div class="card-h"><h3>Внешний вид</h3></div><div class="card-b">
          <div class="set-row"><div class="grow"><b>Плотность таблиц</b><small>Компактный режим вмещает больше строк</small></div><div class="seg" id="st-density"><button id="st-comfortable" data-v="comfortable" class="${settings.density === 'comfortable' ? 'on' : ''}">Комфортно</button><button id="st-compact" data-v="compact" class="${settings.density === 'compact' ? 'on' : ''}">Компактно</button></div></div>
          <div class="set-row"><div class="grow"><b>Анимации</b><small>Плавные переходы и появление элементов</small></div><button class="sw${settings.motion ? ' on' : ''}" id="st-motion" role="switch" aria-checked="${settings.motion}" aria-label="Анимации"></button></div>
          <div class="set-row"><div class="grow"><b>Боковая панель</b><small>Свернуть до иконок (горячая клавиша <span class="kbd">[</span>)</small></div><button class="btn" id="st-sb">${icon('sidebar')}Переключить</button></div>
          <div class="set-row"><div class="grow"><b>Сбросить сохранённые фильтры</b><small>Поиск, сортировка и фильтры в списках</small></div><button class="btn" id="st-reset">Сбросить</button></div>
        </div></div>
        <div class="card" data-panel="help"><div class="card-h"><h3>Старый просмотрщик</h3></div><div class="card-b">
          <p class="muted" style="margin-bottom:var(--s-3)">Отладочный вид с 3D-сценой Three.js, лентой событий и панелями рейтингов. Остался для совместимости и сравнения.</p>
          <a class="btn" href="classic.html">${icon('external')}Открыть «Старый просмотрщик»</a>
        </div></div>
        <div class="card" data-panel="look"><div class="card-h"><h3>Горячие клавиши</h3></div><div class="card-b"><div class="hotkeys">${KEYS.map(([k, d]) => `<span>${k.split(' ').map(x => `<span class="kbd">${esc(x)}</span>`).join(' ')}</span><span class="muted">${esc(d)}</span>`).join('')}</div></div></div>
        <div class="card" data-panel="help"><div class="card-b">
          <div class="about-logo"><div class="brand-mark">${icon('logo')}</div><div><h3 style="font-size:var(--fs-2xl)">AI World</h3><div class="muted">Симулятор жизни: ИИ-жители в настоящих городах</div></div></div>
          <p class="muted" style="max-width:820px;line-height:1.65">Каждый житель — отдельный разум со своим характером, деньгами, работой, друзьями и страхами. Они переписываются, открывают бизнесы, инвестируют, переезжают и стареют. Интерфейс не требует интернета: все шрифты, иконки и графики нарисованы локально. Деньги показаны в гривнах (₴); курс доллара — в рейтингах и статистике.</p>
        </div></div>
      </div></div>`;
    const $ = s => host.querySelector(s);
    const choose = value => {
      section = value;
      for (const panel of host.querySelectorAll('[data-panel]')) panel.hidden = panel.dataset.panel !== value;
      for (const btn of host.querySelectorAll('#st-sections button')) {
        const on = btn.dataset.section === value;
        btn.classList.toggle('on',on);
        btn.setAttribute('aria-pressed', String(on));
      }
    };
    choose(section);
    $('#st-sections').onclick = e => {
      const b = e.target.closest('button[data-section]');
      if (b) choose(b.dataset.section);
    };
    $('#usage-retry')?.addEventListener('click',()=>costs());
    if (restore) document.getElementById(restore)?.focus({preventScroll:true});
    if(usage){
      $('#usage-refresh').onclick=()=>costs();
      $('#limit').oninput=e=>draftLimit=e.target.value;
      $('#limit-save').onclick=()=>{if($('#limit').reportValidity()&&$('#limit').value!=='')costs(+$('#limit').value)};
    }
    $('#st-ping').onclick = measure;
    $('#st-density').onclick = e => { const b = e.target.closest('[data-v]'); if (b) { setSetting('density', b.dataset.v); render(); } };
    $('#st-motion').onclick = () => { setSetting('motion', !settings.motion); render(); };
    $('#st-sb').onclick = () => toggleSidebar();
    $('#st-reset').onclick = () => { for (const k of ['peopleFilters', 'bizFilters', 'exFilters', 'newsFilters', 'rankState']) localStorage.removeItem('aiw.' + k); toast.success('Фильтры сброшены', 'Применятся при следующем открытии страниц.'); };
  }
  page.watch([R.world], render);
  page.cleanup(bus.on('conn', render));
  measure();costs();
  return page;
}
void ls; void count;
