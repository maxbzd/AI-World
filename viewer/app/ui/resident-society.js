// A resident's own information. Never fill in missing details from a subject's dossier.
import { esc, nf, uah, clamp, shortDate, count } from '../core/util.js';
import { resident } from '../core/store.js';
import { cityName, distName, profName } from '../core/dict.js';

export const societyFilters = [
  ['has_strategy', 'Долгосрочные цели'],
  ['has_orders', 'Заказы и договоры'],
  ['has_councils', 'Участие в сообществах'],
  ['has_reports', 'Сведения о знакомых']
];

const name = id => esc(resident(id)?.name || '№' + id);
const link = (id, text = name(id)) => `<button class="person-ref" data-r="${id}">${text} →</button>`;
const bar = (part, total, pace) => `<div class="soc-bar" aria-hidden="true">
  <i style="width:${100 * clamp(part / total)}%"></i>
  ${pace == null ? '' : `<em style="left:${100 * clamp(pace / total)}%"></em>`}
</div>`;
const heading = (title, state, good = false) => `<div class="soc-top"><b>${title}</b><span class="${good ? 'soc-good' : ''}">${state}</span></div>`;

function priority(g) {
  const label = { cash:'Наличные', skill:'Квалификация', fitness:'Форма', friends:'Близкие связи' }[g.metric];
  const fmt = g.metric === 'cash' ? uah : nf;
  const done = g.current >= g.target;
  const state = done ? 'Цель достигнута' : g.overdue ? 'Срок прошёл' : g.current < g.expected ? 'Есть отставание' : 'По плану';
  return `<article>
    ${heading(esc(g.goal), state, done)}
    <small>До ${shortDate(g.deadline)} · на старте ${fmt(g.start)}</small>
    <div class="soc-amount">${label} <b>${fmt(g.current)} / ${fmt(g.target)}</b></div>
    ${bar(g.current - g.start, g.target - g.start, g.expected - g.start)}
    <small>Отметка на сегодня · ${fmt(g.expected)}</small>
  </article>`;
}

function order(d, id) {
  const t = d.history.at(-1);
  const buyer = d.buyer === id;
  const labels = {offered:'Переговоры',working:d.feedback ? 'Доработка' : 'В работе',delivered:'На приёмке',paid:'Оплачено',cancelled:'Отменён',expired:'Истёк'};
  const turn = d.phase === 'offered' ? (t.author === id ? 'Ждёт ответа' : 'Нужно ответить') :
    d.phase === 'working' ? 'Сдать работу' : d.phase === 'delivered' ? 'Проверить и оплатить' : '';
  const history = d.history.map(t => `<div class="soc-amount">${name(t.author)} <b>${uah(t.fee)} · ${t.days} дн.</b></div>`).join('');
  return `<article>
    ${heading('Заказ №' + d.id + ' · ' + uah(t.fee), labels[d.phase], d.phase === 'paid')}
    ${d.evening ? `<small>Вечерний кружок №${d.evening} · личный договор. Переписка доступна сторонам.</small>` : ''}
    <small>${buyer ? 'Исполнитель' : 'Заказчик'} · ${link(buyer ? d.worker : d.buyer)}</small>
    <p class="rp">${esc(d.brief)}</p>
    ${turn ? `<small>${turn} до ${shortDate(d.deadline)}${d.late ? ' · просрочено' : ''}</small>` : ''}
    <details data-keep="order-${d.id}"><summary>Переговоры${d.result ? ' и работа' : ''} · ${d.history.length}</summary>
      ${history}
      ${d.feedback ? `<div class="draft-entry"><small>Просьба о доработке</small>${esc(d.feedback)}</div>` : ''}
      ${d.result ? `<div class="draft-entry"><small>Последний вариант</small>${esc(d.result)}</div>` : ''}
    </details>
  </article>`;
}

// The group record deliberately contains facts, not correspondence or a delivery draft.
function evening(p) {
  const votes = { voting:'Идёт голосование', rejected:'Отклонено', expired:'Срок истёк',
    approved:p.mandate ? 'Есть большинство' : 'Утрачена поддержка',
    published:!p.mandate ? 'Утрачена поддержка' : p.closed ? 'Заказчик не нашёлся' : 'Нужен доброволец' };
  const phases = { offered:'Предложен заказ', working:p.revised ? 'На доработке' : 'В работе',
    delivered:'Сдано, не оплачено', paid:'Расписание оплачено', expired:'Заказ истёк', cancelled:'Заказ отменён' };
  const state = phases[p.phase] || votes[p.outcome];
  const line = (date, text) => date ? `<small>${shortDate(date)} · ${text}</small>` : '';
  return `<article>
    ${heading('Вечерний кружок №' + p.plan, state, p.phase === 'paid')}
    <p class="rp">${esc(p.name)} · ${count(p.requests, 'заявка', 'заявки', 'заявок')} на занятия после работы${p.mine ? ' · в том числе моя' : ''}</p>
    <small>Мой голос: ${p.vote == null ? 'не подан' : p.vote ? 'за' : 'против'} · За ${p.yes}, против ${p.no} · нужно ${p.required}</small>
    ${p.left || p.dissolved ? `<small>${p.dissolved ? 'Клуб распущен' : 'Участие прекращено'}. Принятый договор остаётся личным.</small>` : ''}
    ${p.deal ? `<small>Договор №${p.deal} · ${link(p.sponsor)} ${p.paid ? 'оплатил(а)' : 'предложил(а)'} ${uah(p.fee)} · исполнитель ${link(p.worker)}</small>`
      : '<small>Голос за идею не означает согласия платить.</small>'}
    ${p.deadline && ['offered','working','delivered'].includes(p.phase) ? `<small>Срок · ${shortDate(p.deadline)}${p.late ? ' · просрочено' : ''}</small>` : ''}
    ${p.paid ? `<small>Оплачена подготовка, не посещение. Посещений: ${p.visits} · моих: ${p.attended}</small>` : ''}
    <details data-keep="evening-${p.plan}"><summary>История решения${p.paid ? ' и расписание' : ''}</summary>
      ${line(p.opened, 'Инициатор · ' + link(p.author))}
      <small>${p.funding === 'author' ? 'Личный заказ автора' : 'Открытый набор одного заказчика'} · осталось голосов за: ${p.remaining_yes}</small>
      ${line(p.published,'Опубликовано предложение, а не результат')}
      ${p.deal ? '<small>Добровольный заказ из личных средств, без списания при голосовании</small>' : ''}
      ${line(p.accepted,'Исполнитель согласился')}
      ${line(p.deliveries[0],'Сдана работа')}
      ${line(p.revised,'Запрошена доработка')}
      ${line(p.deliveries[1],'Повторная сдача')}
      ${line(p.paid,'Принято и оплачено')}
      ${p.slots.map(slot => `<small>${esc(slot)} · 20 мин.</small>`).join('')}
    </details>
  </article>`;
}

function charter(a) {
  if (!a) return '';
  const states = { discussion:'Обсуждение',voting:'Идёт голосование',no_quorum:'Нет кворума',tie:'Ничья',rejected:'Отклонено',scheduled:'Решение принято; ещё не действует',effective:'Вступило в силу' };
  const since = a.phase === 'effective' && a.effective_if_passed ? a.effective_if_passed : a.since;
  return `<details data-keep="charter-${Number(a.group)}"><summary>Устав · версия ${Number(a.version)}</summary>
    <p>Обычные предложения вносит ${a.floor === 'chair' ? 'только организатор' : 'любой участник'}. Действует с ${esc(since)}.</p>
    ${a.proposed_floor ? `<p>Предложение: ${a.proposed_floor === 'chair' ? 'слово даёт только организатор' : 'вносить вопросы может любой участник'}. Кворум: ${Number(a.quorum_percent)}%.</p>` : ''}
    ${a.phase ? `<p>${esc(states[a.phase] || 'Неизвестный итог')}</p>
      ${a.deadline ? `<small>${a.phase === 'voting' ? 'Голосование до' : 'Голосование завершилось'} ${esc(a.deadline)}</small>` : ''}` : ''}
    ${a.required != null ? `<small>За: ${Number(a.yes)} · против: ${Number(a.no)} · воздержались: ${Number(a.abstained)} · кворум: ${Number(a.required)}</small>` : ''}
    ${a.phase === 'scheduled' ? `<small>Новые права с ${esc(a.effective_if_passed)}</small>` : ''}
  </details>`;
}

function council(c, need, rules) {
  const labels = {voting:'Голосование', approved:'Одобрено', rejected:'Отклонено', expired:'Срок истёк', published:'Опубликовано'};
  return `<article>
    ${heading(esc(c.name), labels[c.outcome] || (c.mission ? 'По приглашению' : 'Открытый клуб'), c.outcome === 'published')}
    ${c.mission ? `<p class="rp">${esc(c.mission)}</p>` : ''}
    ${need ? `<small>Заявки на вечерние занятия · ${need.count}${need.mine ? " · моя учтена" : ""}</small>` : ''}
    ${charter(rules)}
    <small>Руководитель · ${name(c.chair)}</small>
    <details data-keep="team-${c.group}"><summary>${count(c.members,'участник','участника','участников')}</summary>
      <div class="soc-team">${c.team.map(id => link(id)).join('')}</div>
    </details>
    ${c.outcome ? `<div class="draft-entry">${esc(c.text)}</div>
      ${bar(c.yes,c.required)}
      <small>За · ${c.yes} &nbsp; Против · ${c.no} &nbsp; Порог на дату предложения · ${c.required}</small>
      ${['voting','approved'].includes(c.outcome) ? `<small>${c.can_vote ? 'Можно проголосовать' : 'Срок решения'} до ${shortDate(c.deadline)}</small>` : ''}` : ''}
  </article>`;
}

function report(r) {
  const sources = r.path.slice(0,-1);
  const date = new Date(Date.UTC(2019,0,1) + r.observed * 60000).toISOString().slice(0,10);
  return `<article>
    ${heading(link(r.person, esc(r.name)), r.confidence ? 'Уверенность ' + r.confidence + '%' : 'Устарело', r.confidence >= 75)}
    <small>${esc(cityName(r.city))} · ${esc(distName(r.district))} · ${esc(profName(r.job))}</small>
    ${bar(r.confidence,100)}
    <small>${shortDate(date)} · ${sources.length ? 'Со слов знакомых' : 'Лично'}${r.corrected ? ' · уточнено' : ''}</small>
    ${sources.length ? `<div class="soc-team">${sources.map(id => link(id)).join(' → ')}</div>` : ''}
  </article>`;
}

export function society(d, selected) {
  const s = d.society;
  if (!s) return '';
  const plans = s.evenings || [];
  const tabs = [
    ['has_strategy','Цель',s.strategy ? 1 : 0,() => priority(s.strategy)],
    ['has_orders','Договоры',s.orders.length,() => s.orders.map(o => order(o,d.id)).join('')],
    ['has_councils','Сообщества',s.councils.length + s.invitations.length + plans.length,() =>
      plans.map(evening).join('') +
      s.invitations.map(i => `<article>${heading(esc(i.name),'Приглашение')}<small>От ${link(i.from)} · до ${shortDate(i.deadline)}</small><p class="rp">${esc(i.mission)}</p></article>`).join('') +
      s.councils.map(c => council(c, s.needs?.find(n => n.group === c.group), d.club_charters?.find(a => a.group === c.group))).join('')],
    ['has_reports','Знакомые',s.reports.length,() => {
      const more = s.reports.slice(3);
      return s.reports.slice(0,3).map(report).join('') + (more.length ? `<details data-keep="reports"><summary>Ещё сведений · ${more.length}</summary>${more.map(report).join('')}</details>` : '');
    }]
  ].filter(t => t[2]);
  if (!tabs.length) return '';
  const active = tabs.find(t => t[0] === selected) || tabs[0];
  return `<section class="rs society">
    <h4>Цели и окружение</h4>
    <div class="soc-nav" role="group" aria-label="Цели и окружение">${tabs.map(([key,label,n]) =>
      `<button data-soc="${key}" aria-pressed="${key === active[0]}">${label}${key === 'has_strategy' ? '' : ' · ' + n}</button>`).join('')}</div>
    <div class="convictions joint-drafts" data-panel="${active[0]}">${active[3]()}</div>
  </section>`;
}
