// Карточка компании: график цены, ключевые показатели, акционеры, сотрудники, продукция.
import { esc, nf, nd, uah, uahc, signed, cls, shortDate, monthYear, plural, count, pct, compact } from '../core/util.js';
import { api, errText, post } from '../core/api.js';
import { R, company, invalidate } from '../core/store.js';
import { archName, archRu, archColor, cityName, distName, avatar } from '../core/dict.js';
import { mountLine, donut, PALETTE, POS, NEG } from '../charts/svg.js';
import { icon } from './icons.js';

const sec = (title, inner, sub = '') => `<section class="rs"><h4>${title}${sub ? `<small>${sub}</small>` : ''}</h4>${inner}</section>`;
const tile = (l, v, s = '') => `<div class="tile"><small>${l}</small><b class="num">${v}</b>${s ? `<em>${s}</em>` : ''}</div>`;
const currency = new Intl.NumberFormat('ru-RU', { minimumFractionDigits: 2, maximumFractionDigits: 2 });
const amount = minor => currency.format(minor / 100) + ' ₴';
const purpose = s => `<div style="overflow-wrap:anywhere"><b>№${s.id} · ${esc(s.title)}</b>
  <button class="ent" data-r="${s.author}">· Автор №${s.author}</button>
  <div class="dim">${esc(s.need)} · ${esc(s.subject)}</div></div>`;

function workshop(d, notice) {
  const p = d.pilot;
  if (!p && !d.pilot_choices?.length) return '';
  const status = `<div role="status" data-pilot-note>${esc(notice)}</div>`;
  if (!p) return sec('Свой практикум', `<div data-pilot style="display:grid;gap:10px">
    <div class="dim">Владелец может провести пробную серию по своей бесплатной разработке. Одна серия на компанию. Расходы не вернутся даже без продаж.</div>
    ${d.pilot_choices.map(({ source, terms: t, affordable }, i) => `<div>
      ${purpose(source)}
      <p>${t.seats} места по ${amount(t.price_minor)}. С продажи: комиссия ${amount(t.commission_minor)}, налог ${amount(t.tax_minor)}.</p>
      <button class="btn sm" data-launch="${i}" ${affordable ? '' : 'disabled'}>${affordable ? 'Запустить из кассы' : 'Не хватает в кассе'} · ${amount(t.setup_minor)}</button>
      <span class="dim"> −12 энергии автора</span></div>`).join('')}
    ${status}</div>`, 'Эксперимент');
  const x = p.summary, t = p.terms;
  const expenses = p.commission_minor + p.tax_minor + t.setup_minor;
  const stopped = p.stopped || !d.open || x.sold === x.seats || d.owner?.id !== t.owner;
  return sec('Практикум', `<div data-pilot style="display:grid;gap:9px">
    ${p.source ? purpose(p.source) : 'Источник недоступен'}
    <div>${x.first ? `Первая продажа · ${shortDate(x.first.date)} · <b>${amount(x.first.price_minor)}</b>` : 'Продаж пока нет'}
      <div class="dim">Отказы: ${p.refused} · Выбрали другое: ${p.alternatives} · Мест осталось: ${x.seats - x.sold}</div></div>
    <div class="tiles">${tile('Выручка', amount(p.revenue_minor), `Продано: ${x.sold} из ${x.seats}`)}
      ${tile('Результат', `<span class="${cls(x.net_minor)}">${amount(x.net_minor)}</span>`, `Расходы ${amount(expenses)}`)}</div>
    <div class="dim">Подготовка ${amount(t.setup_minor)} · Комиссия ${amount(p.commission_minor)} · Налог ${amount(p.tax_minor)}.
      Учтено в кассе отдельно от обычных продаж за месяц.</div>
    ${x.inactive ? `<b>${esc(x.inactive)}</b>` : `<details>
      <summary style="cursor:pointer">Решить за жителя · ${amount(t.price_minor)} за час</summary>
      <div style="display:grid;gap:8px;min-width:0;margin-top:8px">
        <div class="dim">Покупка или отказ действуют один раз. Можно закрыть карточку без ответа.
          Занятие требует 6 энергии. Прогресс не гарантирован.</div>
        <input class="input" data-filter aria-label="Поиск покупателя" placeholder="Имя или номер жителя">
        <select class="input" data-who aria-label="Житель" style="width:100%"></select>
        <select class="input" data-bid aria-label="Что нужно жителю" style="width:100%">
          <option value="">Что нужно жителю?</option>
          <option value="workshop">${esc(p.source?.subject)} · Практикум · ${amount(t.price_minor)}</option>
          <optgroup label="Самообучение с репетитором">
            ${p.offers.map((q, i) => `<option value="${i}">${amount(q.price_minor)} · ${esc(q.name)} · ${pct(q.quality, 0)}</option>`).join('')}
          </optgroup>
          <option value="refuse">Не нужно · Отказаться без оплаты</option>
        </select>
        ${p.offer_count > p.offers.length ? `<div class="dim">Показаны ${p.offers.length} самых доступных альтернатив из ${p.offer_count}.</div>` : ''}
        <button class="btn sm" data-answer disabled>Подтвердить решение</button>
      </div>
    </details>`}
    ${stopped ? '' : '<div><button class="btn sm" data-stop>Остановить без возврата</button></div>'}
    ${status}</div>`, 'С ' + shortDate(p.started));
}

export function mountCompany(host, id, { setTitle } = {}) {
  let dead = false, chart = null, st = { d: null, err: null }, busy = false, version = 0, notice = '';
  const quote = () => company(id);

  const render = () => {
    if (dead) return;
    chart?.destroy(); chart = null;
    const d = st.d, q = quote();
    if (st.err) { host.innerHTML = `<div class="rs"><div class="errbox"><div class="grow"><b>Не удалось загрузить компанию.</b><div>${esc(st.err)}</div></div><button class="btn sm" data-act="retry">Повторить</button></div></div>`; return; }
    if (!d) { host.innerHTML = `<div class="ch"><div class="skel" style="width:60%;height:28px"></div><div class="skel block" style="margin-top:20px;height:200px"></div></div>`; return; }
    setTitle?.(`${d.ticker || 'Компания'} · ${d.name}`);
    const hist = d.history || [];
    const first = hist[0]?.price, last = hist.length ? hist[hist.length - 1].price : d.price;
    const prev = hist.length > 1 ? hist[hist.length - 2].price : null;
    const ch1 = q?.change_1m ?? (prev ? (last / prev - 1) * 100 : null);
    const chT = q?.change_total ?? (first ? (last / first - 1) * 100 : null);
    const pe = q?.pe;
    const holders = d.holders || [];
    const pub = holders.find(h => h.id === 0), realHolders = holders.filter(h => h.id !== 0);
    const floatNote = pub ? `<div class="notice float-note">${icon('exchange')}<div><b>${nd(pub.pct, 1)}% акций</b> в свободном обращении (${uahc(pub.value)} по текущей цене). Их покупают и продают жители через биржу, поэтому у этой доли нет конкретного владельца.</div></div>` : '';
    const don = holders.map((h, i) => ({ label: h.id === 0 ? 'Публика' : h.name, value: h.pct, color: h.id === 0 ? '#8a93a6' : PALETTE[i % PALETTE.length], fmt: nd(h.pct, 1) + '%' }));
    host.innerHTML = `
    <div class="ch">
      <div class="ch-top"><span class="ticker lg">${esc(d.ticker || '—')}</span><span class="chip" style="--c:${archColor(d.archetype)}"><i class="dot" style="--c:${archColor(d.archetype)}"></i>${esc(archRu(d))}</span><span class="chip ${d.open ? 'pos' : 'neg'}">${d.open ? 'торгуется' : 'снята с торгов'}</span>${d.seeking_funding ? '<span class="chip gold">ищет инвестора</span>' : ''}</div>
      <h2>${esc(d.name)}</h2>
      <div class="dim" style="margin-top:2px">${icon('pin')} ${esc(cityName(d.city))}${d.district && d.district !== d.city ? ' · ' + esc(distName(d.district)) : ''} · основана ${shortDate(d.founded)}${d.closed ? ' · закрыта ' + shortDate(d.closed) : ''}${d.owner ? ` · владелец <button class="ent" data-r="${d.owner.id}">${esc(d.owner.name)}</button>` : ''}</div>
      ${d.pitch ? `<p class="ch-pitch">«${esc(d.pitch)}»</p>` : ''}
      ${workshop(d, notice)}
      <div class="ch-price"><b class="num">${nd(d.price, 2)}</b><span class="dim">₴ за акцию</span>
        ${ch1 != null ? `<span class="delta ${cls(ch1)}">${ch1 > 0 ? icon('up') : ch1 < 0 ? icon('down') : ''}${signed(ch1)}<small class="dim" style="font-weight:400"> за месяц</small></span>` : ''}
        ${chT != null ? `<span class="delta ${cls(chT)}">${signed(chT, 0)}<small class="dim" style="font-weight:400"> с листинга</small></span>` : ''}</div>
      <div id="ch-chart" class="chart-host"></div>
    </div>
    <div class="dr-content">
      ${sec('Показатели', `<div class="tiles">
        ${tile('Капитализация', uahc(d.market_cap))}${tile('Акций', nf(d.shares), pub ? `${nd(pub.pct, 1)}% в свободном обращении` : '')}
        ${tile('Выручка / мес', uahc(d.revenue_month))}${tile('Прибыль / мес', `<span class="${cls(d.profit_month)}">${d.profit_month > 0 ? '+' : ''}${uahc(d.profit_month)}</span>`)}
        ${tile('Касса', uahc(d.cash))}${tile('P/E', pe ? nd(pe, 1) : '—', pe ? 'цена / годовая прибыль' : '')}
        ${tile('Репутация', nd(d.reputation, 0) + ' / 100')}${tile('Соответствие рынку', pct(d.fit, 0))}
        ${tile('Сотрудники', `${(d.employees || []).length} / ${d.target_staff ?? '—'}`)}${tile('Убыточных месяцев', d.months_loss ?? 0, d.months_loss >= 3 ? 'риск закрытия' : '')}
      </div>`)}
      ${d.seeking_funding ? sec('Ищет финансирование', `<div class="notice">${icon('coin')}<div>Нужно <b>${uah(d.seeking_funding.amount_uah ?? d.seeking_funding.amount ?? 0)}</b> за <b>${nd(d.seeking_funding.equity_pct, 0)}%</b> доли.</div></div>`) : ''}
      ${sec('Акционеры', holders.length ? `<div class="holders"><div class="donut-wrap">${donut(don, { size: 128, thick: 16, center: { value: String(realHolders.length), label: plural(realHolders.length, 'держатель', 'держателя', 'держателей') } })}</div><div class="grow">${holders.map((h, i) => h.id === 0
          ? `<div class="holder public" data-tip="Акции в свободном обращении: их можно купить и продать на бирже"><i class="pub-ico"></i><span class="grow ellipsis">Публика<small class="dim"> · свободное обращение</small></span><b class="num">${nd(h.pct, 1)}%</b><span class="dim num">${uahc(h.value)}</span></div>`
          : `<button class="holder" data-r="${h.id}"><i class="dot" style="--c:${PALETTE[i % PALETTE.length]}"></i><span class="grow ellipsis">${esc(h.name)}<small class="dim"> · ${esc(h.role)}</small></span><b class="num">${nd(h.pct, 1)}%</b><span class="dim num">${uahc(h.value)}</span></button>`).join('')}</div></div>${pub ? floatNote : ''}` : '<div class="dim">Данных об акционерах нет.</div>')}
      ${sec('Сотрудники', (d.employees || []).length ? `<div class="people-grid">${d.employees.map(e => `<button class="rel" data-r="${e.id}">${avatar(e.name, 24)}<span class="ellipsis">${esc(e.name)}</span></button>`).join('')}</div>` : '<div class="dim">Сейчас никто не работает.</div>', String((d.employees || []).length))}
      ${(d.products || []).length ? sec('Продукция', `<div class="tbl-wrap" style="border-radius:10px"><table class="tbl"><thead><tr><th>Название</th><th class="r">Цена</th><th class="r">Качество</th></tr></thead><tbody>${d.products.map(p => `<tr><td>${esc(p.name)}<div class="dim" style="font-size:11px">${esc(String(p.category || '').replace(/_/g, ' '))}</div></td><td class="r num">${uah(p.price)}</td><td class="r num">${pct(p.quality, 0)}</td></tr>`).join('')}</tbody></table></div>`) : ''}
    </div>`;
    const el = host.querySelector('#ch-chart');
    if (hist.length >= 2) {
      const up = hist[hist.length - 1].price >= hist[0].price;
      chart = mountLine(el, { points: hist.map(h => ({ label: monthYear(h.date), full: shortDate(h.date), value: h.price })), color: up ? POS : NEG, height: 200, fmtY: v => nd(v, v < 10 ? 2 : 0), fmtTip: v => nd(v, 2) + ' ₴' });
    } else el.innerHTML = '<div class="empty" style="padding:24px"><p>История котировок появится после первого месячного закрытия.</p></div>';
  };

  const fillBuyers = () => {
    const list = host.querySelector('[data-who]');
    if (!list) return;
    const term = host.querySelector('[data-filter]').value.trim().toLowerCase();
    const matches = [];
    for (const r of R.world.value?.residents || []) {
      if (!r.alive || r.age < 18 || r.city !== st.d.city || r.id === st.d.owner?.id) continue;
      if (term && String(r.id) !== term && !r.name.toLowerCase().includes(term)) continue;
      matches.push(`<option value="${r.id}">№${r.id} · ${esc(r.name)} · ${amount(Math.round(100 * r.cash_uah))}</option>`);
      if (matches.length === 50) break;
    }
    list.innerHTML = `<option value="">${matches.length ? 'Выбрать жителя' : 'Нет подходящих жителей'}</option>` + matches.join('');
  };
  const snapshot = () => {
    const w = R.world.value;
    return w ? { world_id: w.world_id, now_minutes: w.now_minutes, digest: w.digest } : null;
  };
  const load = async () => {
    const serial = ++version;
    try {
      await R.world.ensure();
      const context = snapshot();
      const d = await api.company(id);
      if (dead || serial !== version) return;
      st = { d, context, err: null };
    } catch (e) {
      if (dead || serial !== version) return;
      st.err = e.status === 404 ? 'Компания не найдена.' : errText(e);
    }
    render();
    fillBuyers();
  };
  const submit = async action => {
    if (busy || dead || !st.context) return;
    busy = true;
    ++version;
    host.querySelectorAll('[data-pilot] button').forEach(b => { b.disabled = true; });
    const marker = host.querySelector('[data-pilot-note]');
    marker.textContent = 'Сохраняем решение…';
    try {
      const result = await post(`/api/company/${id}/pilot`, { ...st.context, action });
      notice = `Решение записано в журнал · №${result.seq}`;
    } catch (e) {
      notice = errText(e);
    } finally {
      invalidate('exchange', 'stats', 'rankings', 'news');
      await R.world.load();
      if (!dead) await load();
      busy = false;
    }
  };
  host.oninput = e => {
    if (e.target.matches('[data-filter]')) fillBuyers();
    const button = host.querySelector('[data-answer]');
    if (!button || busy) return;
    const buyer = host.querySelector('[data-who]').value;
    const bid = host.querySelector('[data-bid]').value;
    for (const opt of host.querySelectorAll('[data-bid] optgroup option')) {
      const q = st.d.pilot.offers[opt.value];
      opt.disabled = q.seller.kind === 'product' && R.world.value?._biz.get(q.seller.business)?.owner === Number(buyer);
    }
    const self = host.querySelector('[data-bid] option:checked')?.disabled;
    button.disabled = !buyer || !bid || self;
    if (self) { button.textContent = 'Нельзя купить у самого себя'; return; }
    button.textContent = !bid ? 'Подтвердить решение' : bid === 'refuse' ? 'Отказаться без оплаты' :
      'Оплатить · ' + amount(bid === 'workshop' ? st.d.pilot.terms.price_minor : st.d.pilot.offers[bid].price_minor);
  };
  host.onclick = e => {
    if (e.target.closest('[data-act=retry]')) { st.err = null; render(); load(); return; }
    const btn = e.target.closest('[data-launch],[data-stop],[data-answer]');
    if (!btn || busy) return;
    if (btn.hasAttribute('data-launch')) {
      const { owner, idea, setup_minor, price_minor } = st.d.pilot_choices[btn.dataset.launch].terms;
      submit({ op: 'launch', owner, idea, setup_minor, price_minor });
      return;
    }
    const p = st.d.pilot, { owner, idea, price_minor } = p.terms;
    if (btn.hasAttribute('data-stop')) { submit({ op: 'stop', owner, idea }); return; }
    const buyer = Number(host.querySelector('[data-who]').value);
    const key = host.querySelector('[data-bid]').value;
    if (!buyer || !key || btn.disabled) return;
    const bid = key === 'workshop' ? { kind: key, subject: p.source.field, price_minor } :
      key === 'refuse' ? { kind: key } :
        { kind: 'tutor', seller: p.offers[key].seller, price_minor: p.offers[key].price_minor };
    submit({ op: 'respond', buyer, idea, bid });
  };
  const off = R.world.subscribe(() => {
    if (dead || busy || !st.context) return;
    if (JSON.stringify(snapshot()) !== JSON.stringify(st.context)) { notice = ''; load(); }
  });
  R.exchange.ensure();
  render(); load();
  return { destroy() { dead = true; off(); chart?.destroy(); host.oninput = host.onclick = null; host.innerHTML = ''; } };
}
void compact; void count;
