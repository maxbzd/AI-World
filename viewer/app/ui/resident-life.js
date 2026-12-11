// Новые разделы досье: банк и кредиты, образование и карьера, семья, здоровье, закон, творчество.
// Каждый раздел возвращает '' , если данных нет: пустые блоки не показываются.
import { esc, nf, nd, uah, uahc, clamp, plural, shortDate, daysBetween, ruDate } from '../core/util.js';
import { R } from '../core/store.js';
import { avatar } from '../core/dict.js';
import { icon } from './icons.js';

const sec = (title, inner, { sub = '', cls = '' } = {}) => `<section class="rs ${cls}"><h4>${title}${sub ? `<small>${sub}</small>` : ''}</h4>${inner}</section>`;
const today = () => R.world.value?.date;
const months = n => `${nf(n)} ${plural(n, 'месяц', 'месяца', 'месяцев')}`;
const person = (p, extra = '') => `<button class="chip ent person${p.alive === false ? ' gone' : ''}" data-r="${p.id}">${avatar(p.name, 22, p.alive !== false)}<span class="ellipsis">${esc(p.name)}</span>${extra}</button>`;
const kvRow = (k, v, c = '') => `<div class="kv"><span>${k}</span><b class="num ${c}">${v}</b></div>`;

/** Срок в виде «2 г. 3 мес.» между датами. */
function spanRu(from, to) {
  const d = daysBetween(from, to); if (!Number.isFinite(d) || d < 0) return '';
  const m = Math.round(d / 30.44), y = Math.floor(m / 12), mm = m % 12;
  if (y) return `${y} ${plural(y, 'год', 'года', 'лет')}${mm ? ` ${mm} мес.` : ''}`;
  return m ? `${m} мес.` : 'меньше месяца';
}

/* ---------- Банк и кредиты ---------- */
const LOAN_KIND = { consumer: ['Потребительский', 'info', 60], mortgage: ['Ипотека', 'gold', 240] };
function creditBand(v) {
  if (v < 30) return ['банк не кредитует', 'neg'];
  if (v < 55) return ['низкий', 'warn'];
  if (v < 75) return ['средний', ''];
  if (v < 90) return ['хороший', 'pos'];
  return ['отличный', 'pos'];
}
export function bankSection(d) {
  const f = d.finance; if (!f) return '';
  const loans = f.loans || [], dep = f.deposit_uah || 0, score = Number(f.credit_score ?? 0);
  const debt = loans.reduce((a, l) => a + l.principal_minor / 100, 0), pay = loans.reduce((a, l) => a + l.payment_minor / 100, 0);
  const [band, bcls] = creditBand(score);
  const bankrupt = f.bankrupt_until && today() && f.bankrupt_until > today();
  const gauge = `<div class="score"><div class="score-h"><span>Кредитный рейтинг</span><b class="num ${bcls}">${nd(score, 0)}<small> / 100</small></b><em class="${bcls}">${band}</em></div>
    <div class="score-track"><i class="z z1"></i><i class="z z2"></i><i class="z z3"></i><i class="z z4"></i><u style="left:${clamp(score / 100) * 100}%"></u></div>
    <div class="score-scale"><span>0</span><span style="left:30%">30 · порог банка</span><span>100</span></div></div>`;
  let out = '';
  if (bankrupt) out += `<div class="notice warn">${icon('alert')}<div><b>Банкрот до ${shortDate(f.bankrupt_until)}.</b> Банк не выдаёт новых кредитов, пока длится ограничение.</div></div>`;
  out += `<div class="mini-kpis four bank-kpis"><div><b class="num pos">${uahc(dep)}</b><small>на вкладе</small></div><div><b class="num ${debt ? 'neg' : ''}">${uahc(debt)}</b><small>долг банку</small></div><div><b class="num">${uahc(pay)}</b><small>платежей в месяц</small></div><div><b class="num ${f.defaults ? 'neg' : ''}">${nf(f.defaults || 0)}</b><small>${plural(f.defaults || 0, 'дефолт', 'дефолта', 'дефолтов')}</small></div></div>`;
  out += gauge;
  if (loans.length) {
    out += `<div class="lbl">Кредиты</div><div class="loans">${loans.map(l => {
      const [kname, kcls, maxM] = LOAN_KIND[l.kind] || [l.kind, '', 60];
      const left = clamp(l.months_left / Math.max(maxM, l.months_left)) * 100;
      return `<div class="loan ${l.missed ? 'late' : ''}"><div class="loan-h"><span class="chip ${kcls}">${esc(kname)}</span><span class="chip">${nd(l.apr * 100, l.apr * 100 % 1 ? 1 : 0)}% годовых</span>${l.missed ? `<span class="chip neg">${icon('alert')}просрочек: ${l.missed}</span>` : '<span class="chip pos">платежи вовремя</span>'}<b class="num loan-sum">${uah(l.principal_minor / 100)}<small>остаток долга</small></b></div>
        <div class="loan-bar"><div class="meter thick" style="--v:${left};--c:${l.missed ? 'var(--neg)' : l.kind === 'mortgage' ? 'var(--accent)' : 'var(--info)'}"><i></i></div></div>
        <div class="loan-f"><span>${uah(l.payment_minor / 100)} <small>в месяц</small></span><span>осталось <b class="num">${months(l.months_left)}</b></span></div></div>`;
    }).join('')}</div>`;
  }
  const ip = f.interest_paid_uah || 0, ie = f.interest_earned_uah || 0;
  if (ip > 0 || ie > 0) out += `<div class="two" style="margin-top:var(--s-3)"><div>${kvRow('Проценты по вкладу получено', uah(ie), ie ? 'pos' : '')}</div><div>${kvRow('Проценты по кредитам уплачено', uah(ip), ip ? 'neg' : '')}</div></div>`;
  if (!loans.length && !dep && !(ip > 0 || ie > 0)) out += `<div class="dim" style="margin-top:var(--s-3)">Вкладов и кредитов нет.</div>`;
  return sec('Банк и кредиты', out, { sub: loans.length ? `${loans.length} ${plural(loans.length, 'кредит', 'кредита', 'кредитов')}` : '' });
}

/* ---------- Образование и карьера ---------- */
const LEVELS = ['нет диплома', 'колледж', 'бакалавр', 'магистр', 'кандидат наук'];
const PROGRAM_RU = { course: 'курсы', vocational: 'колледж', bachelor: 'бакалавриат', master: 'магистратура', phd: 'аспирантура' };
export function educationSection(d, { child = false } = {}) {
  const e = d.education; if (!e) return '';
  const lvl = clamp(Number(e.level) || 0, 0, 4);
  const hasAny = lvl > 0 || e.studying || e.job_since || e.last_raise;
  if (child && !hasAny) return '';
  const steps = `<div class="edu-steps">${LEVELS.map((l, i) => `<div class="${i < lvl ? 'done' : i === lvl ? 'cur' : ''}"><i></i><span>${l}</span></div>`).join('')}</div>`;
  let out = `<div class="edu-head"><span class="chip lg ${lvl >= 3 ? 'gold' : lvl > 0 ? 'info' : ''}">${icon('book')}${esc(e.level_ru || LEVELS[lvl])}</span>${e.program ? `<span class="dim">${esc(PROGRAM_RU[e.program] || e.program)}</span>` : ''}</div>${steps}`;
  if (e.studying) {
    const s = e.studying, total = { course: 3, vocational: 24, bachelor: 48, master: 24, phd: 36 }[s.program] || Math.max(s.months_left, 1);
    const done = clamp(1 - s.months_left / total) * 100;
    out += `<div class="study"><div class="study-h"><span class="chip info">учится</span><b>${esc(PROGRAM_RU[s.program] || s.program)}</b><small class="dim">до диплома: ${months(s.months_left)}</small></div><div class="meter thick" style="--v:${done};--c:var(--info)"><i></i></div></div>`;
  }
  const now = today();
  const career = [];
  if (!child) {
    const wk = d.work || {};
    if (e.job_since) career.push(kvRow('На текущей работе', `с ${shortDate(e.job_since)}${now ? ` · ${spanRu(e.job_since, now)}` : ''}`));
    else if (wk.profession && wk.profession !== 'unemployed') career.push(kvRow('На текущей работе', 'стаж не засчитан'));
    if (e.last_raise) career.push(kvRow('Последнее повышение', `${shortDate(e.last_raise)}${now ? ` · ${spanRu(e.last_raise, now)} назад` : ''}`));
    else if (e.job_since) career.push(kvRow('Последнее повышение', 'пока не было'));
  }
  if (career.length) out += `<div class="facts" style="margin-top:var(--s-3)">${career.join('')}</div>`;
  return sec('Образование и карьера', out);
}

/* ---------- Семья ---------- */
const PLAN = { want: ['хотят детей', 'pos'], avoid: ['не планируют детей', ''], neutral: ['', ''] };
export function familySection(d) {
  const fm = d.family; if (!fm) return '';
  const kids = fm.children || [], [plan, planCls] = PLAN[fm.plan] || ['', ''];
  const adult = (d.age ?? 18) >= 18;
  if (!fm.mother && !fm.father && !kids.length && !fm.pregnant_due && !plan) return '';
  let out = '';
  if (fm.pregnant_due) {
    const now = today(), left = now ? Math.max(0, Math.round(daysBetween(now, fm.pregnant_due) / 30.44)) : null;
    out += `<div class="notice love-n">${icon('love')}<div><b>Ждёт ребёнка</b> · срок ${shortDate(fm.pregnant_due)}${left != null ? ` (${left > 0 ? `через ${months(left)}` : 'вот-вот'})` : ''}</div></div>`;
  }
  if (fm.mother || fm.father) out += `<div class="lbl">Родители</div><div class="chips fam">${fm.mother ? `<span class="fam-r"><small>мать</small>${person(fm.mother)}</span>` : ''}${fm.father ? `<span class="fam-r"><small>отец</small>${person(fm.father)}</span>` : ''}</div>`;
  if (kids.length) out += `<div class="lbl">Дети · ${kids.length}</div><div class="chips fam">${kids.map(k => person(k, `<small class="num">${k.alive === false ? '†' : `${k.age} ${plural(k.age, 'год', 'года', 'лет')}`}</small>`)).join('')}</div>`;
  if (plan && adult) out += `<div class="lbl">Планы</div><div class="chips"><span class="chip ${planCls}">${icon('heart')}${plan}</span></div>`;
  return out ? sec('Семья', out, { sub: kids.length ? `${kids.length} ${plural(kids.length, 'ребёнок', 'ребёнка', 'детей')}` : '' }) : '';
}

/* ---------- Здоровье ---------- */
export function healthSection(d) {
  const cs = d.health?.conditions || [];
  const hp = d.body?.health;
  let out = '';
  if (hp != null) out += `<div class="mrow"><span>Самочувствие</span><div class="meter" style="--v:${clamp(hp / 100) * 100};--c:#49c68f"><i></i></div><b class="num">${nd(hp, 0)}</b></div>`;
  if (!cs.length) out += `<div class="health-ok"><span class="chip pos">${icon('check')}болезней нет</span></div>`;
  else out += `<div class="conds">${cs.map(c => {
    const sev = clamp(Number(c.severity) || 1, 1, 3);
    return `<div class="cond sev${sev}"><i class="sev-dot"></i><div class="cond-m"><b>${esc(c.ru || c.kind)}</b><small>${esc(c.severity_ru || '')} · с ${shortDate(c.since)}${c.chronic ? ' · хроническая' : ''}</small></div><span class="chip ${c.treated ? 'pos' : 'neg'}">${c.treated ? icon('check') + 'лечится' : 'не лечится'}</span></div>`;
  }).join('')}</div>`;
  return sec('Здоровье', out, { sub: cs.length ? `${cs.length} ${plural(cs.length, 'болезнь', 'болезни', 'болезней')}` : '' });
}

/* ---------- Закон ---------- */
export function lawSection(d) {
  const l = d.law; if (!l) return '';
  const rec = l.record || [], now = today();
  const inPrison = l.in_prison_until && (!now || l.in_prison_until > now);
  const clean = !rec.length && !inPrison && !l.unsolved && !l.crimes && !l.jail_days;
  if (clean && (d.age ?? 18) < 18) return '';
  if (clean) return sec('Закон', `<div class="health-ok"><span class="chip">${icon('shield')}нарушений не было</span></div>`);
  let out = '';
  if (inPrison) out += `<div class="notice warn">${icon('alert')}<div><b>Отбывает наказание</b> до ${shortDate(l.in_prison_until)}${now ? ` · ещё ${months(Math.max(1, Math.round(daysBetween(now, l.in_prison_until) / 30.44)))}` : ''}</div></div>`;
  out += `<div class="mini-kpis"><div><b class="num ${rec.length ? 'neg' : ''}">${nf(rec.length)}</b><small>${plural(rec.length, 'приговор', 'приговора', 'приговоров')}</small></div><div><b class="num">${nf(l.crimes || 0)}</b><small>${plural(l.crimes || 0, 'преступление', 'преступления', 'преступлений')}</small></div><div><b class="num">${nf(l.jail_days || 0)}</b><small>дней в заключении</small></div></div>`;
  if (rec.length) out += `<div class="lbl">Судимости</div><ul class="record">${[...rec].reverse().map(o => `<li><time class="num">${shortDate(o.date)}</time><b>${esc(o.ru || o.kind)}</b><span class="dim">${o.prison_months ? `${o.prison_months} мес. лишения свободы` : o.fine_uah ? `штраф ${uah(o.fine_uah)}` : 'без наказания'}${o.prison_months && o.fine_uah ? ` · штраф ${uah(o.fine_uah)}` : ''}</span></li>`).join('')}</ul>`;
  if (l.unsolved) out += `<div class="dim" style="margin-top:var(--s-2);font-size:var(--fs-sm)">Нераскрытых дел за этим человеком: ${nf(l.unsolved)}.</div>`;
  return sec('Закон', out);
}

/* ---------- Творчество ---------- */
const qCls = q => (q >= 75 ? 'var(--pos)' : q >= 45 ? 'var(--accent)' : 'var(--text-3)');
export function worksSection(d) {
  const ws = d.works || []; if (!ws.length) return '';
  const total = ws.reduce((a, w) => a + (w.income_uah || 0), 0);
  const cards = ws.map(w => {
    const out = !!w.published;
    return `<div class="work ${out ? '' : 'wip'}"><div class="work-h"><span class="chip gold">${esc(w.ru || w.kind)}</span><b class="work-t">«${esc(w.title)}»</b>${out ? `<span class="chip pos">вышло ${shortDate(w.published)}</span>` : `<span class="chip info">в работе · ещё ${months(w.months_left)}</span>`}</div>
      <div class="work-b"><div class="mrow"><span>Оценка</span><div class="meter" style="--v:${clamp(w.quality / 100) * 100};--c:${qCls(w.quality)}"><i></i></div><b class="num">${out ? nd(w.quality, 0) : '—'}</b></div><div class="work-inc"><small>доход</small><b class="num ${w.income_uah ? 'pos' : ''}">${uah(w.income_uah || 0)}</b></div></div></div>`;
  }).join('');
  return sec('Творчество', `<div class="works">${cards}</div>`, { sub: `${ws.length} · заработано ${uahc(total)}` });
}

void ruDate;
