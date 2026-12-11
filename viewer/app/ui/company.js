// Карточка компании: график цены, ключевые показатели, акционеры, сотрудники, продукция.
import { esc, nf, nd, uah, uahc, signed, cls, shortDate, monthYear, plural, count, pct, compact } from '../core/util.js';
import { api, errText } from '../core/api.js';
import { R, company } from '../core/store.js';
import { archName, archRu, archColor, cityName, distName, avatar } from '../core/dict.js';
import { mountLine, donut, PALETTE, POS, NEG } from '../charts/svg.js';
import { icon } from './icons.js';

const cache = new Map();
const sec = (title, inner, sub = '') => `<section class="rs"><h4>${title}${sub ? `<small>${sub}</small>` : ''}</h4>${inner}</section>`;
const tile = (l, v, s = '') => `<div class="tile"><small>${l}</small><b class="num">${v}</b>${s ? `<em>${s}</em>` : ''}</div>`;
const ROLE = { 'основатель': 'gold' };

export function mountCompany(host, id, { setTitle } = {}) {
  let dead = false, chart = null, st = { d: null, err: null }, lastDate = R.world.value?.date;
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

  const load = async (silent) => {
    try { const d = await api.company(id); if (dead) return; st = { d, err: null }; cache.set(id, d); }
    catch (e) { if (dead) return; if (!st.d) st.err = e.status === 404 ? 'Компания не найдена.' : errText(e); }
    render();
  };
  host.onclick = e => { if (e.target.closest('[data-act=retry]')) { st.err = null; render(); load(); } };
  const off = R.world.subscribe(() => { const dt = R.world.value?.date; if (dt && dt !== lastDate) { lastDate = dt; load(true); } });
  R.exchange.ensure();
  if (cache.has(id)) st.d = cache.get(id);
  render(); load(true);
  return { destroy() { dead = true; off(); chart?.destroy(); host.onclick = null; host.innerHTML = ''; } };
}
void compact; void count;
