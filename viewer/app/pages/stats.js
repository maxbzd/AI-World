// СТАТИСТИКА: сводные карточки мира (порт из stats.js) на диаграммах дизайн-системы.
import { esc, nf, nd, pct, uah, uahc, clamp, ruDate } from '../core/util.js';
import { R } from '../core/store.js';
import { cityName, countryName, distName, archName, langName, BODY } from '../core/dict.js';
import { hbars, donut, legend, PALETTE } from '../charts/svg.js';
import { pageHead, errorBox, skeletonBlock, createPage } from '../ui/kit.js';

const kpi = (v, l, c = '') => `<div><b class="${c}">${v}</b><small>${l}</small></div>`;
const toItems = (map, label = k => k, color) => Object.entries(map || {}).sort((a, b) => b[1] - a[1]).map(([k, v], i) => ({ label: label(k), value: v, color: color || PALETTE[i % PALETTE.length] }));

export default function mount(host) {
  const page = createPage(host);
  function render() {
    const s = R.stats.value;
    if (!s) { host.innerHTML = `<div class="page">${pageHead('Статистика', 'Загружаю…')}${R.stats.error ? errorBox(R.stats, 'статистику') : skeletonBlock(300)}</div>`; return; }
    const p = s.population, w = s.wealth, inc = s.income, b = s.business, m = s.migration, so = s.social, wb = s.wellbeing;
    const SEX = { Female: ['Женщины', '#ee8aa8'], female: ['Женщины', '#ee8aa8'], Male: ['Мужчины', '#6fa8e0'], male: ['Мужчины', '#6fa8e0'] };
    const sexItems = Object.entries(p.by_sex || {}).map(([k, v]) => ({ label: (SEX[k] || [k])[0], value: v, color: (SEX[k] || [0, '#8a93a6'])[1] }));
    const ageOrder = Object.keys(p.by_age || {});
    const ageItems = ageOrder.map(k => ({ label: k, value: p.by_age[k], color: '#6fa8e0' }));
    const maxW = Math.max(w.p90_uah, w.mean_uah, w.median_uah, 1) * 1.05, minW = Math.min(0, w.p10_uah);
    const pos = v => clamp((v - minW) / (maxW - minW)) * 100;
    host.innerHTML = `<div class="page">
      ${pageHead('Статистика мира', `Агрегаты по всем жителям · данные на <b>${ruDate(s.date)}</b> · курс ${nd(s.usd_rate, 2)} ₴/$`)}
      <div class="ws-grid">
        <div class="card"><div class="card-b"><div class="row" style="justify-content:space-between"><h3>Население</h3><span class="dim">${nf(p.alive + p.dead)} всего</span></div>
          <div class="ws-kpis">${kpi(nf(p.alive), 'живых', 'pos')}${kpi(nf(p.dead), 'умерших', p.dead ? 'neg' : '')}${kpi(nd(p.mean_age, 1), 'средний возраст')}</div>
          <div class="row" style="gap:var(--s-5);align-items:center;margin:var(--s-3) 0">${donut(sexItems, { size: 116, thick: 15, center: { value: nf(p.alive + p.dead), label: 'жителей' } })}<div class="grow">${legend(sexItems)}</div></div>
          <h3 style="font-size:var(--fs-sm);color:var(--text-2);margin:var(--s-4) 0 var(--s-2)">По возрасту</h3>${hbars(ageItems, { color: '#6fa8e0' })}</div></div>
        <div class="card"><div class="card-b"><h3 style="margin-bottom:var(--s-3)">География</h3>
          <div class="lbl" style="margin-top:0">По городам</div>${hbars(toItems(p.by_city, cityName, '#49c68f'))}
          <div class="lbl" style="margin-top:var(--s-4)">По странам проживания</div>${hbars(toItems(p.by_country, countryName, '#62cfd6'))}
          <div class="lbl" style="margin-top:var(--s-4)">Гражданство</div>${hbars(toItems(p.by_citizenship, countryName, '#b58ce6'))}</div></div>
        <div class="card"><div class="card-b"><h3 style="margin-bottom:var(--s-3)">По районам</h3>${hbars(toItems(p.by_district, distName, '#e7b552'))}</div></div>
        <div class="card wide"><div class="card-b"><div class="row" style="justify-content:space-between"><h3>Богатство</h3><span class="dim">чистый капитал жителей</span></div>
          <div class="ws-kpis">${kpi(nd(w.gini, 2), 'индекс Джини', w.gini > 0.5 ? 'neg' : 'gold')}${kpi(uahc(w.median_uah), 'медиана', 'gold')}${kpi(uahc(w.mean_uah), 'среднее')}${kpi(pct(w.top1_share, 0), 'доля топ-1%', 'neg')}${kpi(pct(w.top10pct_share, 0), 'доля топ-10%', 'neg')}${kpi(nf(w.in_debt), 'в долгах', w.in_debt ? 'neg' : '')}${kpi(uahc(w.total_uah), 'всего в мире')}</div>
          <div class="rangebar"><div class="tr"></div><div class="rg" style="left:${pos(w.p10_uah)}%;width:${pos(w.p90_uah) - pos(w.p10_uah)}%"></div>
            <div class="pt" style="left:${pos(w.p10_uah)}%"><u>p10</u><s>${uahc(w.p10_uah)}</s></div>
            <div class="pt" style="left:${pos(w.median_uah)}%"><u>медиана</u><s>${uahc(w.median_uah)}</s></div>
            <div class="pt mean" style="left:${pos(w.mean_uah)}%;background:var(--accent)"><u>среднее</u></div>
            <div class="pt" style="left:${pos(w.p90_uah)}%"><u>p90</u><s>${uahc(w.p90_uah)}</s></div></div>
          <div class="dim" style="font-size:12px">Шкала от p10 до p90; золотая метка — среднее. Чем дальше среднее от медианы, тем сильнее неравенство.</div></div></div>
        <div class="card"><div class="card-b"><h3>Работа</h3><div class="ws-kpis">${kpi(uahc(inc.median_wage_uah), 'медианная зарплата', 'gold')}${kpi(uahc(inc.p90_wage_uah), 'зарплата p90')}${kpi(nf(inc.workers), 'работают')}${kpi(pct(inc.jobless_share, 1), 'безработица', inc.jobless_share > 0.1 ? 'neg' : 'pos')}</div></div></div>
        <div class="card"><div class="card-b"><h3>Бизнес</h3><div class="ws-kpis">${kpi(nf(b.open), 'открыто', 'pos')}${kpi(nf(b.closed), 'закрыто', b.closed ? 'neg' : '')}${kpi(nf(b.staff), 'сотрудников')}${kpi(uahc(b.total_value_uah), 'стоимость всего', 'gold')}</div>
          <div class="lbl">По отраслям</div>${hbars(toItems(b.by_archetype, archName, '#e7b552'))}</div></div>
        <div class="card"><div class="card-b"><h3>Миграция</h3><div class="ws-kpis">${kpi(nf(m.abroad), 'за границей', 'gold')}${kpi(nf(m.with_permit), 'с ВНЖ')}${kpi(nf(m.foreign_citizens), 'иностранцев')}${kpi(nf(m.trips_total), 'поездок')}${kpi(nf(m.moves_total), 'переездов')}${kpi(nf(m.deportations), 'депортаций', m.deportations ? 'neg' : '')}</div></div></div>
        <div class="card"><div class="card-b"><h3>Соцсеть</h3><div class="ws-kpis">${kpi(nf(so.followers_total), 'подписчиков', 'gold')}${kpi(nf(so.posts_total), 'постов')}${kpi(nf(so.likes_total), 'лайков')}${kpi(nf(so.messages_total), 'сообщений')}</div></div></div>
        <div class="card"><div class="card-b"><h3>Самочувствие <span class="dim" style="font-weight:400;font-size:12px">среднее по живым</span></h3><div style="margin-top:var(--s-3)">${hbars(BODY.filter(x => wb[x[0]] != null).map(([k, l, c]) => ({ label: l, value: wb[k], color: c, fmt: nd(wb[k], 0) })), { fmt: v => nd(v, 0) })}</div></div></div>
        <div class="card"><div class="card-b"><h3>Языки <span class="dim" style="font-weight:400;font-size:12px">носителей и знающих</span></h3><div style="margin-top:var(--s-3)">${hbars(toItems(s.languages, langName, '#62cfd6'), { max: 12 })}</div></div></div>
      </div></div>`;
  }
  page.watch([R.stats], render);
  R.stats.ensure();
  return page;
}
void esc; void uah;
