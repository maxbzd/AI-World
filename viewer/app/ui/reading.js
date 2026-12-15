import "./flow.js";
// Общие средства чтения ленты, публикаций и диалогов.
// Никаких новых правил мира, сетевых записей или внешних зависимостей.
import { esc, nf, ruDate } from '../core/util.js';
import { SX, loadHistory } from '../core/social.js';
import { icon } from './icons.js';

const sheet = document.createElement('link');
sheet.rel = 'stylesheet';
sheet.href = new URL('../css/reading.css', import.meta.url).href;
// Не показывать содержимое на один кадр без сетки при первом переходе.
const styled = document.fonts && new Promise(resolve => {
  sheet.addEventListener('load', resolve, {once:true});
  sheet.addEventListener('error', resolve, {once:true});
});
document.head.append(sheet);
if (styled) await styled;

export function historyNotice() {
  const h = SX.history;
  if (h.state==='loading') {
    const part = h.total > 0 && Number.isFinite(h.loaded) ? ' · ' + nf(h.loaded) + ' из ' + nf(h.total) : '';
    return `<span class="rd-discreet" role="status">Загружаем историю${part}…</span>`;
  }
  if (h.state==='error') return '<div class="rd-warning" role="status">История загрузилась не полностью. <button class="btn sm" data-retry-history>Повторить</button></div>';
  if (h.total>0 && h.loaded<h.total) return '<span class="rd-discreet">Показана доступная часть истории</span>';
  return '';
}
export function retryHistory(page,host) {
  page.on(host,'click',e=>{ if (e.target.closest('[data-retry-history]')) loadHistory(); });
}
export function queryBox(id, value, placeholder) {
  return `<div class="search-box">${icon('search')}<input class="input" data-local-search id="${id}" placeholder="${esc(placeholder)}  /" aria-label="${esc(placeholder)}" value="${esc(value)}" autocomplete="off"></div>`;
}
export function dateLine(day) {
  return day ? esc(ruDate(day)) : 'Дата неизвестна';
}
export function currentAuthor(route) {
  const raw = route.params.a;
  if (raw==null) return null;
  return /^\d+$/.test(raw) && Number.isSafeInteger(Number(raw)) ? Number(raw) : -1;
}
// Перестроение DOM не должно сбрасывать положение курсора или прокрутку читателя.
export function capture(host) {
  const active = document.activeElement;
  if (!host.contains(active)) return ()=>{};
  const id = active.id;
  const key = active.dataset?.rdkey;
  const start = active.selectionStart, end = active.selectionEnd;
  return () => {
    const next = id ? host.querySelector('#'+CSS.escape(id)) : key ? host.querySelector('[data-rdkey="'+CSS.escape(key)+'"]') : null;
    if (!next) return;
    next.focus({preventScroll:true});
    if (start!=null && end!=null && next.setSelectionRange) next.setSelectionRange(start,end);
  };
}
