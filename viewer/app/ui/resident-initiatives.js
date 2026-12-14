// Только данные открытого досье. Публичные карточки не содержат журнала работы.
import { count, esc, nd, nf, shortDate, uah, UAH } from '../core/util.js';
import { resident } from '../core/store.js';
import { icon } from './icons.js';

const STAGES = new Map([
  ['draft', ['Замысел', 'gold']], ['prototype', ['Прототип', 'info']],
  ['testing', ['Испытания', 'info']], ['ready', ['Готово к публикации', 'gold']],
  ['published', ['Опубликовано', 'pos']], ['stopped', ['Работа прекращена', '']],
]);
const TRACKS = new Map([
  ['venture', 'Продукт'], ['research', 'Исследование'], ['art', 'Творчество'], ['civic', 'Общественная идея'],
]);
const list = value => Array.isArray(value) ? value : [];
const validId = id => Number.isSafeInteger(id) && id > 0;
const amount = n => Number.isSafeInteger(n) && n >= 0;
const money = minor => amount(minor) ? nd(minor / 100, 2) + ' ' + UAH : '—';

// SimTime — местные минуты игрового мира, независимо от часового пояса браузера.
function stamp(minutes) {
  if (!Number.isSafeInteger(minutes)) return '';
  const date = new Date(Date.UTC(2019, 0, 1) + minutes * 60000);
  if (!Number.isFinite(date.getTime())) return '';
  const iso = date.toISOString();
  return shortDate(iso) + ' · ' + iso.slice(11, 16);
}

function person(d, id) {
  if (!validId(id)) return '—';
  if (id === d.id) return esc(d.name || '№' + id);
  const who = resident(id);
  if (!who) return '№' + id;
  return `<button class="ent" data-r="${id}">${esc(who.name || '№' + id)} →</button>`;
}

function trials(d, card, steps) {
  const total = amount(card.attempts) ? card.attempts : null;
  if (!steps?.length) {
    return total ? `<p class="idea-meta">Попыток: ${nf(total)} · журнал недоступен</p>` : '';
  }
  const partial = total !== steps.length;
  const shown = total > steps.length ? `${nf(steps.length)} из ${nf(total)}` : nf(steps.length);
  const failed = steps.filter(s => s.passed === false).length;
  return `<details class="idea-trials" data-keep="trials-${card.id}">
    <summary>История попыток · ${shown}${failed ? `<span class="neg">Неудачных: ${failed}</span>` : ''}${icon('chevD')}</summary>
    ${partial ? '<p class="idea-meta">Показаны только известные попытки. Общие затраты неизвестны.</p>' : ''}
    <ol>${steps.map(s => `<li>
      <div>${s.passed === true ? '<b class="pos">Удачно</b>' : s.passed === false ? '<b class="neg">Неудача</b>' : '<b>Итог неизвестен</b>'}
        <span>${stamp(s.at)}</span><strong>${money(s.cost_minor)}</strong></div>
      <p>${validId(s.who) ? person(d, s.who) : 'Автор не указан'}${s.note ? ' · ' + esc(s.note) : ''}</p>
    </li>`).join('')}</ol>
  </details>`;
}

const FINDINGS = new Map([
  ['unverified', 'Пока без подтверждения'], ['confirmed', 'Подтверждено в симуляции'],
  ['refuted', 'Опровергнуто'], ['disputed', 'Есть разногласия'],
  ['needs_review', 'Нужна повторная проверка'], ['withdrawn', 'Отозвано'],
]);

function details(d, c) {
  const extra = d.initiative_details?.[c.id];
  if (!extra) return '';
  const { progress: p, baseline: b, origin, finding: f } = extra;
  const lines = [];
  if (p && amount(p.done) && validId(p.total) && p.done <= p.total)
    lines.push(`Этапы плана · ${p.done} из ${p.total}`);
  if (origin?.check && origin.source && amount(origin.year))
    lines.push(`${!String(c.method).includes(origin.check) ? 'Как проверить · ' + esc(origin.check) + ' · ' : ''}Источник наблюдения · ${esc(origin.source)}, ${origin.year}`);
  if (b && [b.published, b.adopted].every(n => Number.isFinite(n) && n >= 0 && n <= 1) && b.adopted <= b.published)
    lines.push(`За 26 недель в прошлых симуляциях этого направления опубликовали ${Math.round(100 * b.published)}% идей, применили ${Math.round(100 * b.adopted)}%.`);
  if (c.track === 'research' && FINDINGS.has(f?.status) &&
      [f.supporting, f.contrary, f.inconclusive].every(amount))
    lines.push(`${FINDINGS.get(f.status)} · за ${f.supporting}, против ${f.contrary}, без вывода ${f.inconclusive}`);
  return lines.map(text => `<p class="idea-meta idea-detail">${text}</p>`).join('');
}

function idea(d, { card: c, steps }, cards, open) {
  const [stage, tone] = STAGES.get(c.stage) || ['Стадия неизвестна', ''];
  const track = TRACKS.get(c.track);
  // The engine limits identifiers to 64 characters. Recover the full
  // audience label only for a matching catalogue title.
  const audience = d.initiative_details?.[c.id]?.origin?.audience;
  let title = c.title || 'Без названия';
  const parts = String(title).split(' · ');
  if (parts.length === 3 && typeof audience === 'string' && audience.startsWith(parts[2]))
    title = [parts[0], parts[1], audience].join(' · ');
  const subject = list(d.personal?.skills).find(s => s?.id === c.field)?.name;
  const role = validId(c.invite) ? 'Приглашение' : c.partner === d.id ? 'Соавтор' : '';
  const meta = ['№' + c.id, track, subject, role].filter(Boolean);
  const published = c.stage === 'published';
  const source = cards.get(c.parent)?.card;
  const parent = source ? `<button class="ent" data-source="${source.id}">№${source.id} ${esc(source.title)} ${icon('link')}</button>` : '№' + c.parent;
  const complete = steps && c.attempts === steps.length;
  const knownAuthors = complete && steps.length && steps.every(s => validId(s.who));
  const cost = complete && steps.every(s => amount(s.cost_minor))
    ? money(steps.reduce((sum, s) => sum + s.cost_minor, 0)) : '—';
  const price = !amount(c.fee_uah) ? '—' : c.fee_uah ? uah(c.fee_uah) : 'Бесплатно';
  const author = (id, worked) => {
    const contribution = knownAuthors
      ? count(steps.filter(s => s.who === id).length, 'попытка', 'попытки', 'попыток')
      : worked === true ? 'есть вклад' : '';
    return person(d, id) + (contribution ? `<small> · ${contribution}</small>` : '');
  };
  const created = stamp(c.created), updated = stamp(c.updated);

  return `<details class="idea" data-keep="idea-${c.id}"${open ? ' open' : ''}>
    <summary>
      <span><small>${esc(meta.join(' · '))}</small><b>${esc(title)}</b></span>
      <span class="chip ${tone}">${stage}</span>${icon('chevD')}
    </summary>
    <div class="idea-body">
      <dl>
        <dt>Проблема</dt><dd>${esc(c.need || '—')}</dd>
        <dt>Решение</dt><dd>${esc(c.method || '—')}</dd>
        ${validId(c.parent) ? `<dt>Источник</dt><dd>${parent}</dd>` : ''}
      </dl>
      <dl>
        <dt>Основатель</dt><dd>${author(c.owner, c.owner_work)}</dd>
        ${validId(c.partner) ? `<dt>Соавтор</dt><dd>${author(c.partner, c.partner_work)}</dd>` : ''}
        ${validId(c.invite) ? `<dt>Приглашение</dt><dd>${person(d, c.invite)} · ждём ответа</dd>` : ''}
      </dl>
      ${steps || published ? `<div class="idea-stats">
        ${steps ? `<span title="Расходы на все попытки, включая неудачные">Затраты<b>${cost}</b></span>` : ''}
        ${published ? `<span title="Сколько жителей впервые применили результат">Применения<b>${amount(c.users) ? nf(c.users) : '—'}</b></span><span title="Цена первого применения">Цена<b>${price}</b></span>` : ''}
      </div>` : ''}
      ${published && c.track === 'research' ? '<p class="idea-meta">Публикация в игре не подтверждает научное открытие.</p>' : ''}
      ${details(d, c)}
      ${trials(d, c, steps)}
      <div class="idea-meta">${created ? `<span>Начало: ${created}</span>` : ''}${updated && updated !== created ? `<span>Обновлено: ${updated}</span>` : ''}</div>
    </div>
  </details>`;
}

export function initiatives(d, openFirst = true) {
  const team = c => c.owner === d.id || c.partner === d.id;
  const own = c => team(c) || c.invite === d.id;
  const cards = new Map();
  for (const item of list(d.initiatives)) {
    const c = item?.card;
    if (!validId(c?.id) || !own(c)) continue;
    const steps = team(c) && Array.isArray(item.steps) ? item.steps.filter(s => s && typeof s === 'object') : null;
    cards.set(c.id, { card: c, steps });
  }
  for (const c of list(d.initiative_shelf)) {
    if (!validId(c?.id) || cards.has(c.id)) continue;
    if (own(c) || c.stage === 'published') cards.set(c.id, { card: c });
  }
  const sources = new Set(list(d.initiative_sources).filter(validId));
  const personal = [...cards.values()].filter(x => own(x.card));
  const shelf = [...cards.values()].filter(x => !own(x.card) && !sources.has(x.card.id));
  const available = [d.initiatives, d.initiative_sources, d.initiative_shelf].some(Array.isArray);
  const empty = available ? 'Здесь появятся первые идеи и приглашения.' : 'Сервер не передал данные об идеях.';
  const used = [...sources].map(id => {
    const item = cards.get(id);
    if (!item) return `<span class="chip">№${id}</span>`;
    return own(item.card) ? '' : idea(d, item, cards, false);
  }).join('');
  return `<section class="rs ideas">
    <h4>Идеи и разработки${personal.length ? `<small>${personal.length}</small>` : ''}</h4>
    ${personal.map((item, i) => idea(d, item, cards, openFirst && i === 0)).join('') || `<p class="muted">${empty}</p>`}
    ${used ? `<h4>Недавно применённые идеи</h4>${used}` : ''}
    ${shelf.length ? `<h4>Другие публикации</h4>${shelf.map(item => idea(d, item, cards, false)).join('')}` : ''}
  </section>`;
}

// Позицию запоминаем относительно читаемой карточки, а не только в пикселях:
// после перемотки наверху может появиться новая идея. Текст досье не сохраняем.
export function rememberIdeas(host) {
  const section = host.querySelector('.ideas');
  if (!section) return null;
  const view = { top: host.scrollTop, expanded: new Map() };
  const edge = host.querySelector('.dr-tabs').getBoundingClientRect().bottom;
  const bottom = host.getBoundingClientRect().bottom;
  const focus = document.activeElement;
  const focused = focus?.closest('.ideas details');
  for (const el of section.querySelectorAll('details[data-keep]')) {
    const key = el.dataset.keep;
    view.expanded.set(key, el.open);
    const rect = el.getBoundingClientRect();
    if (rect.bottom > edge && rect.top < bottom && (el === focused || (view.top && !view.anchor))) {
      view.anchor = { key, y: rect.top };
    }
    if (el === focused) {
      const index = [...el.querySelectorAll('summary,button')].indexOf(focus);
      view.focus = { key, index, resident: focus.dataset.r, source: focus.dataset.source };
    }
  }
  return view;
}

export function restoreIdeas(host, view, focusTab) {
  const byKey = key => host.querySelector(`.ideas [data-keep="${key}"]`);
  const anchor = view.anchor && byKey(view.anchor.key);
  host.scrollTop = anchor ? host.scrollTop + anchor.getBoundingClientRect().top - view.anchor.y : view.top;
  if (focusTab || !view.focus) return;
  const { key, index, resident, source } = view.focus;
  const el = byKey(key)?.querySelectorAll('summary,button')[index];
  if (el && el.dataset.r === resident && el.dataset.source === source) el.focus({ preventScroll: true });
}
