import { count, esc, shortDate, timeOf } from '../core/util.js';
import { residentName } from '../core/store.js';
import { SX } from '../core/social.js';

const sheet = document.createElement('link');
sheet.rel = 'stylesheet';
sheet.href = new URL('../css/social-trail.css', import.meta.url).href;
document.head.append(sheet);

const stamp = date => esc([shortDate(date), timeOf(date)].filter(Boolean).join(' · '));
const anchor = (p,seq,caption) =>
  `<button class="ent" data-rdkey="source-${p.id}-${seq}" data-source="${seq}" data-post="${p.id}">${caption} №${seq}</button>`;

export function trailHTML(p, rows, open) {
  const h = SX.history, log = SX.trail;
  const partial = log.partial(SX.seen, h);
  const coverage = partial && log.first
    ? `<p class="rd-note">Часть журнала: ${esc(log.since)} — ${esc(log.until)} · №${log.first}–${log.last}${SX.seen.size < log.last-log.first+1 ? ', с пропусками' : ''}.</p>` : '';
  const summary = rows.length ? count(rows.length,'подписка','подписки','подписок') : '';
  const receipts = rows.map(r => `<li>
    <div><strong>${esc(residentName(r.reader))}</strong> <small>№${r.reader}</small>
    <div>Подписка на автора из этого поста</div></div>
    <div><time>${stamp(r.date)}</time>${anchor(p,r.seq,'Действие')}</div>
  </li>`).join('');
  const empty = h.state === 'loading' ? 'Проверяем журнал…'
    : partial ? 'В доступных записях нет подтверждённых подписок из этого поста.'
    : 'Подтверждённых подписок из этого поста нет.';
  return `<details class="sx-trail" data-trail="${p.id}" ${open ? 'open' : ''}>
    <summary data-rdkey="trail-${p.id}">Что произошло после публикации${summary ? `<span>${summary}</span>` : ''}</summary>
    ${receipts ? `<ul>${receipts}</ul>` : `<p>${empty}</p>`}
    ${coverage}
    <footer>${p.publicSource ? anchor(p,p.seq,'Публикация') : 'Исходная запись не загружена'}
    <span>В счётчике автора есть и внешняя аудитория. Подписки жителей не прибавляются повторно.</span></footer>
  </details>`;
}

// Jump to the precise public record cached from /api/events, not a resident's
// dossier. Never dump the raw payload: unrelated effects can be private.
export function openSource(button, now) {
  const p = SX.posts.get(Number(button.dataset.post));
  if (!p?.publicSource) return;
  const seq = Number(button.dataset.source);
  const row = SX.trail.confirmed(p, now).find(r=>r.seq===seq);
  if (seq !== p.seq && !row) return;
  const dialog = document.createElement('dialog');
  dialog.className = 'sx-source';
  dialog.setAttribute('aria-label', 'Запись журнала');
  const author = esc(residentName(p.author));
  dialog.innerHTML = `<form method="dialog">
    <header>Журнал · №${seq}<button class="btn ghost" autofocus>Закрыть</button></header>
    <time>${stamp(row ? row.date : p.when)}</time>
    <h2>${row ? 'Подписка на автора' : 'Публикация'} · пост №${p.id}</h2>
    ${row ? `<p>${esc(residentName(row.reader))} (№${row.reader}) → ${author} (№${p.author})</p>
    <p>Источник: запись №${p.seq} · ${stamp(p.when)}</p>` : `<p>${author} · №${p.author}</p>`}
    <blockquote>${esc(p.text)}</blockquote>
  </form>`;
  dialog.addEventListener('close', () => dialog.remove(), {once:true});
  document.body.append(dialog);
  dialog.showModal();
}
