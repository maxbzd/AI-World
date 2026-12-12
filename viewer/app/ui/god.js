// «Режим Бога»: вмешательство в мир (POST /api/god). Порт из stats.js в новую дизайн-систему.
import { esc, nf, nd, $, $$, count, plural } from '../core/util.js';
import { textMatch } from '../core/translit.js';
import { api, errText } from '../core/api.js';
import { R, invalidate, state as appState } from '../core/store.js';
import { CITIES, COUNTRIES, DISTRICTS, LANGS, cityName, countryName } from '../core/dict.js';
import { icon } from './icons.js';
import { toast } from './toast.js';

const STATS = [['health', 'Здоровье'], ['energy', 'Энергия'], ['fitness', 'Форма'], ['appearance', 'Внешность'], ['mood', 'Настроение'], ['skill', 'Навык']];
const TRAITS = [['openness', 'Открытость'], ['conscientiousness', 'Добросовестность'], ['extraversion', 'Экстраверсия'], ['agreeableness', 'Доброжелательность'], ['neuroticism', 'Нейротизм']];

const G = { open: false, mode: 'one', one: null, sel: new Set(), residents: [], q: '', cur: null };
let back, box;

const opt = (v, l, sel) => `<option value="${esc(v)}"${sel ? ' selected' : ''}>${esc(l)}</option>`;
const fr = inner => `<div class="fr">${inner}</div>`;
const range = (key, min, max, step, val) => `<input type="range" min="${min}" max="${max}" step="${step}" value="${val}" data-rg="${key}"><output data-out="${key}">${max <= 1 ? nd(val, 2) : Math.round(val)}</output>`;

function opsHtml(D) {
  const mrow = (kind, k, l, min, max, step, val) => fr(`<label><input type="checkbox" data-ck="${kind}:${k}">${l}</label>${range(kind + ':' + k, min, max, step, val)}`);
  const sel = (items, dflt) => items.map(([v, l]) => opt(v, l, v === dflt)).join('');
  return `
  <section class="op off" data-op="money"><div class="op-h"><input type="checkbox" class="en" aria-label="Включить"><span>Деньги</span><small>set_cash / add_cash</small></div><div class="op-b">
    ${fr(`<select class="select" data-f="mode"><option value="add">Добавить / снять</option><option value="set">Установить сумму</option></select><input class="input" type="number" data-f="uah" value="1000000" step="1000"><span class="dim">грн</span>`)}
    <div class="pre"><button class="btn sm" data-pre="add:10000">+10 тыс</button><button class="btn sm" data-pre="add:1000000">+1 млн</button><button class="btn sm" data-pre="add:10000000">+10 млн</button><button class="btn sm danger" data-pre="add:-10000">−10 тыс</button><button class="btn sm danger" data-pre="add:-1000000">−1 млн</button><button class="btn sm danger" data-pre="set:0">обнулить</button></div></div></section>
  <section class="op off" data-op="stats" data-multi><div class="op-h"><span>Показатели тела и навык</span><small>set_stat · 0–100</small></div><div class="op-b">
    ${STATS.map(([k, l]) => mrow('stat', k, l, 0, 100, 1, D ? Math.round((k === 'skill' ? D.skill : D.body?.[k]) ?? 50) : 50)).join('')}</div></section>
  <section class="op off" data-op="traits" data-multi><div class="op-h"><span>Черты характера</span><small>set_trait · 0–1</small></div><div class="op-b">
    ${TRAITS.map(([k, l]) => mrow('trait', k, l, 0, 1, 0.01, D ? D.traits?.[k] ?? 0.5 : 0.5)).join('')}</div></section>
  <section class="op off" data-op="job"><div class="op-h"><input type="checkbox" class="en" aria-label="Включить"><span>Работа</span><small>set_job</small></div><div class="op-b">
    ${fr(`<label>Профессия</label><input class="input" type="text" data-f="prof" placeholder="например: software_developer" value="${esc(D?.work?.profession || '')}">`)}
    ${fr(`<label>Зарплата</label><input class="input" type="number" data-f="wage" value="${Math.round(D?.work?.wage_uah || 30000)}" step="1000"><span class="dim">грн/мес</span><label><input type="checkbox" data-f="nojob">уволить</label>`)}</div></section>
  <section class="op off" data-op="move"><div class="op-h"><input type="checkbox" class="en" aria-label="Включить"><span>Переезд</span><small>move_city</small></div><div class="op-b">
    ${fr(`<label>Город</label><select class="select" data-f="city">${sel(CITIES.map(c => [c[0], `${c[1]} · ${countryName(c[2])}`]), 'berlin')}</select><select class="select" data-f="district">${sel(DISTRICTS, 'pecherskyi')}</select>`)}</div></section>
  <section class="op off" data-op="citizen"><div class="op-h"><input type="checkbox" class="en" aria-label="Включить"><span>Гражданство</span><small>set_citizenship</small></div><div class="op-b">
    ${fr(`<label>Страна</label><select class="select" data-f="country">${sel(COUNTRIES.map(c => [c[0], c[1]]), D?.legal?.citizenship || 'DE')}</select>`)}</div></section>
  <section class="op off" data-op="permit"><div class="op-h"><input type="checkbox" class="en" aria-label="Включить"><span>Вид на жительство</span><small>grant_permit / clear_permit</small></div><div class="op-b">
    ${fr(`<select class="select" data-f="pmode"><option value="grant">Выдать ВНЖ</option><option value="clear">Отозвать ВНЖ</option></select><select class="select" data-f="country">${sel(COUNTRIES.map(c => [c[0], c[1]]), 'DE')}</select>`)}
    ${fr(`<label>Срок, лет</label><input class="input" type="number" data-f="years" value="5" min="1" max="50" style="width:90px"><label><input type="checkbox" data-f="work" checked>можно работать</label>`)}</div></section>
  <section class="op off" data-op="relation"><div class="op-h"><input type="checkbox" class="en" aria-label="Включить"><span>Отношения</span><small>set_relation</small></div><div class="op-b">
    ${fr(`<label>С кем</label><select class="select" data-f="with"><option value="">— выберите —</option>${G.residents.filter(r => r.id !== D?.id).map(r => opt(r.id, r.name)).join('')}</select>`)}
    ${fr(`<label>Близость</label>${range('rel', -1, 1, 0.01, 0.5)}`)}</div></section>
  <section class="op off" data-op="item"><div class="op-h"><input type="checkbox" class="en" aria-label="Включить"><span>Подарить вещь</span><small>give_item</small></div><div class="op-b">
    ${fr(`<label>Категория</label><input class="input" type="text" data-f="cat" placeholder="smartphone, laptop, car…" value="smartphone"><select class="select" data-f="tier" style="width:auto"><option value="budget">эконом</option><option value="standard" selected>стандарт</option><option value="premium">премиум</option></select>`)}</div></section>
  <section class="op off" data-op="misc"><div class="op-h"><span>Прочее</span><small>подписчики · язык · возраст · жильё · имя</small></div><div class="op-b">
    ${fr(`<label><input type="checkbox" data-ck="followers">Подписчики</label><input class="input" type="number" data-f="followers" value="10000" min="0" step="100">`)}
    ${fr(`<label><input type="checkbox" data-ck="lang">Язык</label><select class="select" data-f="lang">${sel(LANGS, 'en')}</select>${range('lang', 0, 1, 0.01, 0.8)}`)}
    ${fr(`<label><input type="checkbox" data-ck="age">Возраст</label><input class="input" type="number" data-f="age" value="${D?.age ?? 30}" min="0" max="120" style="width:90px"><span class="dim">лет</span>`)}
    ${fr(`<label><input type="checkbox" data-ck="home">Жильё</label><select class="select" data-f="home"><option value="true">есть своё</option><option value="false">нет своего</option></select>`)}
    ${fr(`<label><input type="checkbox" data-ck="rename">Переименовать</label><input class="input" type="text" data-f="rename" value="${esc(D?.name || '')}" placeholder="новое имя">`)}</div></section>
  <section class="op off" data-op="life"><div class="op-h"><input type="checkbox" class="en" aria-label="Включить"><span>Жизнь и смерть</span><small>kill / revive</small></div><div class="op-b">
    ${fr(`<select class="select" data-f="life"><option value="kill">Убить</option><option value="revive">Воскресить</option></select><span class="dim">потребует подтверждения</span>`)}</div></section>
  <section class="op off" data-op="meeting"><div class="op-h"><input type="checkbox" class="en" aria-label="Включить"><span>Устроить встречу</span><small>2–12 человек</small></div><div class="op-b">
    ${fr(`<textarea class="input" data-f="meeting" maxlength="900" placeholder="Выберите группу и опишите общее событие…"></textarea>`)}</div></section>
  <section class="op off" data-op="stipend"><div class="op-h"><input type="checkbox" class="en" aria-label="Включить"><span>Ежемесячная выплата</span><small>₴ на человека</small></div><div class="op-b">
    ${fr(`<input type="number" class="input" data-f="stipend" min="0" max="1000000" value="2000"><small>0 — отменить выплату</small>`)}</div></section>
  <section class="op off" data-op="shock"><div class="op-h"><input type="checkbox" class="en" aria-label="Включить"><span>Финансовый кризис</span><small>Потеря наличных, %</small></div><div class="op-b">
    ${fr(range('shock',1,100,1,15))}</div></section>
  <section class="op off" data-op="memory"><div class="op-h"><input type="checkbox" class="en" aria-label="Включить"><span>Долгая память</span><small>Личный опыт</small></div><div class="op-b">
    ${fr(`<textarea class="input" data-f="memory" maxlength="1400" placeholder="Что запомнит каждый выбранный житель? Например, встречу в кафе или чужой секрет."></textarea>`)}</div></section>
  <section class="op off" data-op="attention"><div class="op-h"><input type="checkbox" class="en" aria-label="Включить"><span>Частота плановых решений ИИ</span></div><div class="op-b">
    ${fr(`<select class="select" data-f="attention"><option value="1">Каждую неделю</option><option value="2">Раз в две недели</option><option value="4">Раз в четыре недели</option><option value="0">Местная логика решений</option></select>`)}</div></section>
  <section class="op off" data-op="whisper"><div class="op-h"><input type="checkbox" class="en" aria-label="Включить"><span>Внутренний голос</span><small>whisper</small></div><div class="op-b">
    ${fr(`<textarea class="input" data-f="whisper" placeholder="Сообщение, которое человек услышит в голове. Он отреагирует на ближайшей мысли."></textarea>`)}</div></section>`;
}

function renderGod(keep) {
  let snap = null;
  if (keep && $('.gd-ops', box)) snap = capture();
  const aliveN = G.residents.filter(r => r.alive).length;
  const q = G.q.trim().toLowerCase();
  const list = G.residents.filter(r => !q || textMatch(q, r.name) || String(r.id) === q);
  const oneName = G.one != null ? (G.residents.find(r => r.id === G.one)?.name || G.cur?.name || '№' + G.one) : null;
  box.innerHTML = `
  <div class="modal-h"><span class="god-ico">${icon('bolt')}</span><h3>Режим Бога</h3><button class="btn ghost icon" data-gact="close" aria-label="Закрыть">${icon('close')}</button></div>
  <div class="gd-warn">${icon('alert')}<div><b>Действия Бога записываются в историю мира</b> как события и воспроизводятся при реплее. Это не «отмена» и не черновик: вмешательство станет частью биографии.</div></div>
  <div class="gd-main">
    <div class="gd-tg"><h4>Кого затронуть</h4>
      <div class="gd-mode">
        <label class="${G.one == null ? 'dis' : ''}"><input type="radio" name="gm" value="one" ${G.one == null ? 'disabled' : ''} ${G.mode === 'one' ? 'checked' : ''}>${G.one == null ? 'Один человек (откройте досье)' : `Этот человек: <b>${esc(oneName)}</b>`}</label>
        <label><input type="radio" name="gm" value="sel" ${G.mode === 'sel' ? 'checked' : ''}>Выбранные жители</label>
        <label><input type="radio" name="gm" value="all" ${G.mode === 'all' ? 'checked' : ''}>Все жители${aliveN ? ` · ${aliveN}` : ''}</label></div>
      ${G.mode === 'sel' ? `<input class="input" id="gd-q" placeholder="Поиск по имени…" value="${esc(G.q)}"><div class="gd-tl"><button class="btn sm" data-gact="selall">выбрать видимых</button><button class="btn sm" data-gact="selnone">снять всех</button></div>
        <div class="gd-list">${list.map(r => `<label><input type="checkbox" data-sel="${r.id}" ${G.sel.has(r.id) ? 'checked' : ''}><span class="ellipsis">${esc(r.name)}${r.alive ? '' : ' †'}</span><small>${esc(cityName(r.city))} · ${nf((r.nw || 0) / 1000)}k</small></label>`).join('') || '<div class="dim" style="padding:10px">никого не найдено</div>'}</div>` : ''}
      <div class="gd-cnt" id="gd-cnt"></div></div>
    <div class="gd-ops"><h4>Что сделать</h4>${opsHtml(G.cur)}</div>
  </div>
  <div class="modal-f gd-foot"><input class="input" type="text" id="gd-note" placeholder="Заметка к вмешательству (необязательно) — попадёт в историю" maxlength="300"><button class="btn" data-gact="close">Отмена</button><button class="btn primary" id="gd-go" data-gact="apply">Применить</button></div>`;
  if (snap) restore(snap);
  bind(); update();
}
function capture() {
  const o = { ops: {}, note: $('#gd-note', box)?.value || '' };
  $$('.op', box).forEach(s => {
    o.ops[s.dataset.op] = { on: s.classList.contains('on'), f: Object.fromEntries($$('[data-f],[data-rg],[data-ck],.en', s).map(x => [x.dataset.f ? 'f:' + x.dataset.f : x.dataset.rg ? 'r:' + x.dataset.rg : x.dataset.ck ? 'c:' + x.dataset.ck : 'en', x.type === 'checkbox' ? x.checked : x.value])) };
  });
  return o;
}
function restore(o) {
  if ($('#gd-note', box)) $('#gd-note', box).value = o.note || '';
  $$('.op', box).forEach(s => {
    const v = o.ops[s.dataset.op]; if (!v) return;
    s.classList.toggle('on', v.on); s.classList.toggle('off', !v.on);
    $$('[data-f],[data-rg],[data-ck],.en', s).forEach(x => {
      const k = x.dataset.f ? 'f:' + x.dataset.f : x.dataset.rg ? 'r:' + x.dataset.rg : x.dataset.ck ? 'c:' + x.dataset.ck : 'en';
      if (!(k in v.f)) return;
      if (x.type === 'checkbox') x.checked = v.f[k]; else { if (x.tagName === 'SELECT' && ![...x.options].some(op => op.value === v.f[k])) return; x.value = v.f[k]; }
      if (x.dataset.rg) { const out = $(`[data-out="${x.dataset.rg}"]`, s); if (out) out.value = out.textContent = Number(x.max) <= 1 ? nd(x.value, 2) : Math.round(x.value); }
    });
  });
}
const targetCount = () => (G.mode === 'all' ? G.residents.length : G.mode === 'one' ? (G.one != null ? 1 : 0) : G.sel.size);
function update() {
  const n = targetCount();
  const cnt = $('#gd-cnt', box); if (cnt) cnt.innerHTML = G.mode === 'all' ? `Будут затронуты <b>все ${n}</b> жителей` : `Выбрано: <b>${n}</b>`;
  $$('.op', box).forEach(s => { if (s.hasAttribute('data-multi') || s.dataset.op === 'misc') { const any = $$('[data-ck]', s).some(c => c.checked); s.classList.toggle('on', any); s.classList.toggle('off', !any); } });
  let ops = 0; try { ops = collect().length; } catch { ops = 0; }
  const go = $('#gd-go', box); if (!go) return;
  go.disabled = !n || !ops;
  go.textContent = ops ? `Применить · ${ops} ${plural(ops, 'операция', 'операции', 'операций')}` : 'Применить';
}
function setOn(s, on) { s.classList.toggle('on', on); s.classList.toggle('off', !on); const en = $('.en', s); if (en) en.checked = on; }
function bind() {
  box.onclick = e => {
    const pre = e.target.closest('[data-pre]');
    if (pre) { const s = pre.closest('.op'), [m, v] = pre.dataset.pre.split(':'); $('[data-f=mode]', s).value = m; $('[data-f=uah]', s).value = v; setOn(s, true); update(); return; }
    const hd = e.target.closest('.op > .op-h');
    if (hd && !e.target.matches('input') && !hd.parentElement.hasAttribute('data-multi') && hd.querySelector('.en')) { const en = hd.querySelector('.en'); en.checked = !en.checked; setOn(hd.parentElement, en.checked); update(); return; }
    const a = e.target.closest('[data-gact]'); if (!a) return;
    const act = a.dataset.gact;
    if (act === 'close') closeGod();
    else if (act === 'apply') apply();
    else if (act === 'selall') { const q = G.q.trim().toLowerCase(); G.residents.filter(r => !q || textMatch(q, r.name)).forEach(r => G.sel.add(r.id)); renderGod(true); }
    else if (act === 'selnone') { G.sel.clear(); renderGod(true); }
  };
  box.onchange = e => {
    const t = e.target;
    if (t.name === 'gm') { G.mode = t.value; renderGod(true); return; }
    if (t.dataset.sel) { const id = Number(t.dataset.sel); t.checked ? G.sel.add(id) : G.sel.delete(id); update(); return; }
    const s = t.closest('.op'); if (!s) return;
    if (t.classList.contains('en')) setOn(s, t.checked);
    else if (t.dataset.ck) { /* множественные */ }
    else if (!s.hasAttribute('data-multi') && s.dataset.op !== 'misc' && s.querySelector('.en')) setOn(s, true);
    if (t.dataset.f === 'city') syncDistrict(s);
    update();
  };
  box.oninput = e => {
    const t = e.target;
    if (t.id === 'gd-q') { G.q = t.value; const pos = t.selectionStart; renderGod(true); const n = $('#gd-q', box); n.focus(); n.setSelectionRange(pos, pos); return; }
    if (t.dataset.rg) {
      const out = $(`[data-out="${t.dataset.rg}"]`, box); if (out) out.textContent = Number(t.max) <= 1 ? nd(t.value, 2) : Math.round(t.value);
      const s = t.closest('.op');
      if (s.hasAttribute('data-multi') || s.dataset.op === 'misc') { const c = $(`[data-ck="${t.dataset.rg}"]`, s); if (c && !c.checked) c.checked = true; }
      else setOn(s, true);
    } else if (t.dataset.f) {
      const s = t.closest('.op');
      if (s.dataset.op === 'misc') { const c = $(`[data-ck="${t.dataset.f}"]`, s); if (c) c.checked = true; } else if (s.querySelector('.en')) setOn(s, true);
    }
    update();
  };
  syncDistrict($('.op[data-op=move]', box));
}
function syncDistrict(s) {
  const city = $('[data-f=city]', s), dist = $('[data-f=district]', s); if (!city || !dist) return;
  dist.style.display = city.value === 'kyiv' ? '' : 'none';
}
function collect() {
  const ops = [], root = box, S = k => $(`.op[data-op=${k}]`, root), on = k => S(k)?.classList.contains('on');
  const need = (cond, msg) => { if (!cond) throw new Error(msg); };
  if (on('money')) { const s = S('money'), v = Number($('[data-f=uah]', s).value); need(isFinite(v), 'Деньги: введите сумму'); ops.push($('[data-f=mode]', s).value === 'set' ? { op: 'set_cash', uah: v } : { op: 'add_cash', uah: v }); }
  const sS = S('stats'); $$('[data-ck^="stat:"]', sS).forEach(c => { if (c.checked) ops.push({ op: 'set_stat', stat: c.dataset.ck.slice(5), value: Number($(`[data-rg="${c.dataset.ck}"]`, sS).value) }); });
  const tS = S('traits'); $$('[data-ck^="trait:"]', tS).forEach(c => { if (c.checked) ops.push({ op: 'set_trait', name: c.dataset.ck.slice(6), value: Number($(`[data-rg="${c.dataset.ck}"]`, tS).value) }); });
  if (on('job')) { const s = S('job'), nojob = $('[data-f=nojob]', s).checked, p = $('[data-f=prof]', s).value.trim(); need(nojob || p, 'Работа: укажите профессию или «уволить»'); ops.push({ op: 'set_job', profession: nojob ? null : p, wage_uah: nojob ? 0 : Number($('[data-f=wage]', s).value) || 0 }); }
  if (on('move')) { const s = S('move'), c = $('[data-f=city]', s).value; ops.push({ op: 'move_city', city: c, district: c === 'kyiv' ? $('[data-f=district]', s).value : c }); }
  if (on('citizen')) ops.push({ op: 'set_citizenship', country: $('[data-f=country]', S('citizen')).value });
  if (on('permit')) { const s = S('permit'); if ($('[data-f=pmode]', s).value === 'clear') ops.push({ op: 'clear_permit' }); else ops.push({ op: 'grant_permit', country: $('[data-f=country]', s).value, years: Math.max(1, Number($('[data-f=years]', s).value) || 1), allows_work: $('[data-f=work]', s).checked }); }
  if (on('relation')) { const s = S('relation'), w = $('[data-f=with]', s).value; need(w !== '', 'Отношения: выберите, с кем'); ops.push({ op: 'set_relation', with: Number(w), value: Number($('[data-rg=rel]', s).value) }); }
  if (on('item')) { const s = S('item'), c = $('[data-f=cat]', s).value.trim(); need(c, 'Вещь: укажите категорию'); ops.push({ op: 'give_item', category: c, tier: $('[data-f=tier]', s).value }); }
  const m = S('misc'), ck = k => $(`[data-ck=${k}]`, m)?.checked;
  if (ck('followers')) ops.push({ op: 'set_followers', n: Math.max(0, Math.round(Number($('[data-f=followers]', m).value) || 0)) });
  if (ck('lang')) ops.push({ op: 'set_language', lang: $('[data-f=lang]', m).value, value: Number($('[data-rg=lang]', m).value) });
  if (ck('age')) ops.push({ op: 'set_age', years: Math.max(0, Math.round(Number($('[data-f=age]', m).value) || 0)) });
  if (ck('home')) ops.push({ op: 'set_owns_home', value: $('[data-f=home]', m).value === 'true' });
  if (ck('rename')) { const n = $('[data-f=rename]', m).value.trim(); need(n, 'Имя не может быть пустым'); ops.push({ op: 'rename', name: n }); }
  if (on('life')) ops.push({ op: $('[data-f=life]', S('life')).value });
  if(on('shock'))ops.push({op:'shock',percent:+$('[data-rg=shock]',box).value});
  if(on('stipend')){
    const uah=$('[data-f=stipend]',box).valueAsNumber;
    need(Number.isInteger(uah)&&uah>=0&&uah<=1000000,'Проверьте сумму выплаты');
    ops.push({op:'stipend',uah});
  }
  if(on('meeting')){
    const text=$('[data-f=meeting]',box).value.trim();
    need(targetCount()>=2&&targetCount()<=12&&text,'Выберите от 2 до 12 участников и опишите встречу');
    ops.push({op:'meeting',text});
  }
  if (on('memory')) {
    const text = $('[data-f=memory]',box).value.trim();
    need(text,'Заполните воспоминание');
    ops.push({op:'memory',text});
  }
  if (on('attention')) ops.push({op:'attention',weeks:+$('[data-f=attention]',box).value});
  if (on('whisper')) { const t = $('[data-f=whisper]', S('whisper')).value.trim(); need(t, 'Внутренний голос: введите текст'); ops.push({ op: 'whisper', text: t }); }
  return ops;
}

function confirmDlg(title, html) {
  return new Promise(res => {
    const el = document.createElement('div'); el.className = 'modal-back center'; el.style.zIndex = 760;
    el.innerHTML = `<div class="modal" style="width:min(440px,100%)" role="alertdialog"><div class="modal-h"><h3>${esc(title)}</h3></div><div class="modal-b">${html}</div><div class="modal-f"><button class="btn" data-c="0">Отмена</button><button class="btn danger" data-c="1">Подтверждаю</button></div></div>`;
    document.body.appendChild(el);
    const done = v => { el.remove(); document.removeEventListener('keydown', key, true); res(v); };
    const key = e => { if (e.key === 'Escape') { e.stopPropagation(); e.preventDefault(); done(false); } };
    document.addEventListener('keydown', key, true);
    el.onclick = e => { const b = e.target.closest('[data-c]'); if (b) done(b.dataset.c === '1'); else if (e.target === el) done(false); };
    el.querySelector('[data-c="0"]').focus();
  });
}

async function apply() {
  let ops;
  try { ops = collect(); } catch (e) { toast.error('Проверьте форму', e.message); return; }
  if (!ops.length) { toast.error('Выберите хотя бы одну операцию'); return; }
  const n = targetCount(); if (!n) { toast.error('Не выбрано ни одного жителя'); return; }
  const targets = G.mode === 'all' ? 'all' : G.mode === 'one' ? [G.one] : [...G.sel];
  const risky = [];
  for (const op of ops) {
    if(op.op==='meeting')risky.push('Знакомство и общая память для '+n+' чел. Близость вырастет на 0,1. '+esc(op.text));
    if(op.op==='stipend')risky.push('Ежемесячно из внешнего источника · '+nf(n*op.uah)+' ₴ на выбранную группу. Новые жители автоматически в неё не попадут.');
    if(op.op==='shock'){
      const cash=G.residents.filter(r=>targets==='all'||targets.includes(r.id)).reduce((sum,r)=>sum+Math.max(0,r.cash_uah||0),0);
      risky.push('Группа потеряет '+op.percent+'% положительных остатков наличных, примерно '+nf(cash*op.percent/100)+' ₴. Вклады сохранятся.');
    }
    if(op.op==='memory') risky.push('Новое воспоминание получат '+n+' чел. · '+esc(op.text));
    if(op.op==='add_cash') risky.push('Суммарное изменение средств · '+nf(n*op.uah)+' ₴');
    if(op.op==='attention') risky.push('Изменится частота плановых решений у '+n+' чел. Влияние на расход зависит от модели и событий.');
  }
  if (G.mode === 'all') risky.push(`Операции будут применены ко <b>всем ${n}</b> жителям мира.`);
  if (ops.some(o => o.op === 'kill')) risky.push('Среди операций — <b>убийство</b>.');
  if (ops.some(o => o.op === 'revive')) risky.push('Среди операций — <b>воскрешение</b>.');
  if (ops.some(o => o.op === 'set_cash' && o.uah === 0)) risky.push('Наличные будут <b>обнулены</b>.');
  if (risky.length && !(await confirmDlg('Подтвердите вмешательство', risky.map(r => `<p style="margin-bottom:8px">${r}</p>`).join('') + '<p class="dim">Это будет записано в историю мира и повторится при реплее.</p>'))) return;
  const body = { targets, ops }; const note = $('#gd-note', box)?.value.trim(); if (note) body.note = note;
  const go = $('#gd-go', box); go.disabled = true; go.textContent = 'Применяю…';
  try {
    const r = await api.god(body);
    toast.success('Мир изменён', `Затронуто: ${count(r.touched, 'житель', 'жителя', 'жителей')} · ${count(ops.length, 'операция', 'операции', 'операций')}${r.date ? ' · ' + r.date : ''}`);
    closeGod();
    invalidate('world', 'news', 'stats', 'rankings', 'exchange');
    document.dispatchEvent(new CustomEvent('aiw:god-applied', { detail: { targets, ops } }));
  } catch (e) {
    toast.error(e.status === 409 ? 'Идёт расчёт мира' : 'Не удалось применить', e.status === 409 ? 'Подождите, пока он закончится, и повторите.' : errText(e));
    go.disabled = false; update();
  }
}

export async function openGod(o = {}) {
  if (G.open) return;
  if (appState.run.active) toast.info('Идёт расчёт', 'Мир сейчас считается — применить вмешательство получится после завершения.');
  const one = o.id ?? null;
  G.one = one; G.mode = one != null ? 'one' : (o.all ? 'all' : 'sel'); G.cur = null;
  if (one != null) G.sel = new Set([one]); else if (o.all) { /* без выбора */ }
  G.open = true; G.q = '';
  back = document.createElement('div'); back.className = 'modal-back god-back';
  box = document.createElement('div'); box.className = 'modal god'; box.setAttribute('role', 'dialog'); box.setAttribute('aria-label', 'Режим Бога');
  back.appendChild(box); document.body.appendChild(back);
  back.addEventListener('mousedown', e => { if (e.target === back) closeGod(); });
  document.addEventListener('keydown', onKey, true);
  const w = R.world.value;
  G.residents = (w?.residents || []).map(r => ({ id: r.id, name: r.name, city: r.city, alive: r.alive !== false, nw: r.net_worth_uah, cash_uah: r.cash_uah }));
  renderGod();
  if (!w) R.world.ensure().then(v => { if (v && G.open) { G.residents = v.residents.map(r => ({ id: r.id, name: r.name, city: r.city, alive: r.alive !== false, nw: r.net_worth_uah, cash_uah: r.cash_uah })); renderGod(true); } });
  if (one != null) api.resident(one).then(d => { if (G.open && G.one === one) { G.cur = d; renderGod(true); } }).catch(() => {});
}
function onKey(e) { if (e.key === 'Escape' && !document.querySelector('.modal-back[style*="760"]')) { e.stopPropagation(); e.preventDefault(); closeGod(); } }
export function closeGod() {
  if (!G.open) return;
  G.open = false; back?.remove(); back = null; box = null; document.removeEventListener('keydown', onKey, true);
}
export const godOpen = () => G.open;
