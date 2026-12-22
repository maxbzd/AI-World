// Карточка новости (для «Обзора» и страницы «Новости»).
import { esc, dayMonth, shortDate } from '../core/util.js';
import { NEWS_KINDS, ruify, ruBody } from '../core/dict.js';
import { residentName, businessName } from '../core/store.js';

const IMP = { 1: '', 2: 'важно', 3: 'главное' };
export const kindMeta = k => NEWS_KINDS[k] || { ru: k, c: '#8a93a6' };

export function newsItem(it, { compact = false, fresh = false } = {}) {
  const k = kindMeta(it.kind);
  const people = (it.people || []).slice(0, 3), biz = (it.businesses || []).slice(0, 2);
  const links = [...people.map(id => `<button class="chip ent" data-r="${id}">${esc(residentName(id))}</button>`), ...biz.map(id => `<button class="chip ent" data-c="${id}">${esc(businessName(id))}</button>`)];
  const primary = people.length ? `data-r="${people[0]}"` : biz.length ? `data-c="${biz[0]}"` : '';
  return `<article class="news ${it.importance >= 3 ? 'imp3' : it.importance === 2 ? 'imp2' : ''}${fresh ? ' fresh' : ''}${compact ? ' compact' : ''}" style="--k:${k.c}">
    <div class="n-ico" aria-hidden="true">${esc(it.icon || '•')}</div>
    <div class="n-main">
      <div class="n-head"><b class="n-title"${primary && compact ? ` ${primary}` : ''}>${esc(ruify(it.headline))}</b>${it.importance >= 3 ? '<span class="pill gold">главное</span>' : ''}</div>
      ${it.body && !compact ? `<div class="n-body">${esc(ruBody(it.body))}</div>` : ''}
      <div class="n-meta"><span class="n-kind"><i class="dot" style="--c:${k.c}"></i>${esc(k.ru)}</span><time>${compact ? dayMonth(it.date) : shortDate(it.date)}</time>${!compact && links.length ? `<span class="n-links">${links.join('')}</span>` : ''}</div>
    </div>
  </article>`;
}
void IMP;
