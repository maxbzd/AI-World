// Виртуализированная таблица: рисует только видимые строки, поэтому тянет тысячи записей.
import { esc } from '../core/util.js';

/**
 * columns: [{key,label,width,align:'r'|'c',sortable,sort:(row)=>val, render:(row,i)=>html, tip}]
 * opts: {rows, sort:{key,dir}, onSort, onRow(row,event), rowClass(row), empty: html, overscan}
 */
export function mountVTable(host, opts) {
  let o = { overscan: 8, ...opts };
  let rows = o.rows || [], view = rows, sort = o.sort || null, rh = 48, raf = 0, last = { s: -1, e: -1 };
  host.classList.add('tbl-wrap', 'vt');
  host.innerHTML = `<table class="tbl"><colgroup></colgroup><thead><tr></tr></thead><tbody></tbody></table>`;
  const table = host.firstChild, colg = table.querySelector('colgroup'), thr = table.querySelector('thead tr'), tb = table.querySelector('tbody');
  const cols = () => o.columns;

  const rowH = () => { const v = parseFloat(getComputedStyle(document.body).getPropertyValue('--row-h')); return Number.isFinite(v) && v > 0 ? v : 48; };
  function buildHead() {
    colg.innerHTML = cols().map(c => `<col style="${c.width ? `width:${c.width}${typeof c.width === 'number' ? 'px' : ''}` : ''}">`).join('');
    thr.innerHTML = cols().map(c => `<th data-k="${esc(c.key)}" class="${c.align === 'r' ? 'r' : c.align === 'c' ? 'c' : ''}${c.sortable === false ? '' : ' sortable'}${sort && sort.key === c.key ? ' sorted' : ''}"${c.tip ? ` data-tip="${esc(c.tip)}"` : ''}${c.sortable === false ? '' : ` aria-sort="${sort && sort.key === c.key ? (sort.dir > 0 ? 'ascending' : 'descending') : 'none'}"`}>${esc(c.label)}<span class="arr">${sort && sort.key === c.key ? (sort.dir > 0 ? '▲' : '▼') : '▼'}</span></th>`).join('');
  }
  function applySort() {
    view = rows;
    if (sort) {
      const c = cols().find(x => x.key === sort.key);
      if (c && c.sortable !== false) {
        const f = c.sort || (r => r[c.key]), d = sort.dir;
        view = [...rows].sort((a, b) => {
          const x = f(a), y = f(b);
          if (x == null && y == null) return 0; if (x == null) return 1; if (y == null) return -1;
          return (typeof x === 'string' ? x.localeCompare(y, o.locale || 'ru') : x - y) * d;
        });
      }
    }
  }
  function paint(force) {
    const H = host.clientHeight || 600, top = host.scrollTop, headH = thr.offsetHeight || 36;
    const s = Math.max(0, Math.floor((top - headH) / rh) - o.overscan), e = Math.min(view.length, Math.ceil((top + H) / rh) + o.overscan);
    if (!force && s === last.s && e === last.e) return;
    last = { s, e };
    const cs = cols();
    let h = s > 0 ? `<tr class="pad" style="height:${s * rh}px"><td colspan="${cs.length}" style="height:${s * rh}px;padding:0;border:0"></td></tr>` : '';
    for (let i = s; i < e; i++) {
      const r = view[i];
      h += `<tr data-i="${i}" class="${o.onRow ? 'clickable' : ''} ${o.rowClass ? o.rowClass(r) : ''}">${cs.map(c => `<td class="${c.align === 'r' ? 'r' : c.align === 'c' ? 'c' : ''} ${c.cls || ''}">${c.render(r, i)}</td>`).join('')}</tr>`;
    }
    if (e < view.length) h += `<tr class="pad"><td colspan="${cs.length}" style="height:${(view.length - e) * rh}px;padding:0;border:0"></td></tr>`;
    if (!view.length) h = `<tr><td colspan="${cs.length}" style="height:auto;padding:0;border:0;white-space:normal">${o.empty || '<div class="empty"><h4>Ничего не найдено</h4></div>'}</td></tr>`;
    tb.innerHTML = h;
  }
  const schedule = () => { if (raf) return; raf = requestAnimationFrame(() => { raf = 0; paint(false); }); };
  host.addEventListener('scroll', schedule, { passive: true });
  const ro = new ResizeObserver(() => { rh = rowH(); paint(true); });
  ro.observe(host);

  thr.addEventListener('click', e => {
    const th = e.target.closest('th.sortable'); if (!th) return;
    const k = th.dataset.k, c = cols().find(x => x.key === k);
    const dir = sort && sort.key === k ? -sort.dir : (c.defaultDir || (c.align === 'r' ? -1 : 1));
    sort = { key: k, dir }; applySort(); buildHead(); host.scrollTop = 0; paint(true); o.onSort?.(sort);
  });
  tb.addEventListener('click', e => {
    const tr = e.target.closest('tr[data-i]'); if (!tr || !o.onRow) return;
    if (e.target.closest('a,button,[data-r],[data-c]')) { if (!e.target.closest('[data-rowclick]')) return; }
    o.onRow(view[Number(tr.dataset.i)], e);
  });

  rh = rowH(); buildHead(); applySort(); paint(true);
  return {
    setRows(next) { rows = next; applySort(); paint(true); },
    setSort(s) { sort = s; applySort(); buildHead(); paint(true); },
    getView: () => view,
    get sort() { return sort; },
    refresh() { rh = rowH(); paint(true); },
    destroy() { ro.disconnect(); cancelAnimationFrame(raf); host.removeEventListener('scroll', schedule); },
  };
}
