// Общие помощники: экранирование, числа, даты, функции-утилиты.
import { view } from './view.js';
import { norm } from './translit.js';

export const $ = (s, r = document) => r.querySelector(s);
export const $$ = (s, r = document) => [...r.querySelectorAll(s)];

const ESC = { '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' };
export const esc = s => String(s ?? '').replace(/[&<>"']/g, c => ESC[c]);

export const clamp = (v, a = 0, b = 1) => Math.max(a, Math.min(b, v));
export const sum = (a, f = x => x) => a.reduce((s, x) => s + (Number(f(x)) || 0), 0);
export const median = a => { if (!a.length) return 0; const s = [...a].sort((x, y) => x - y), m = s.length >> 1; return s.length % 2 ? s[m] : (s[m - 1] + s[m]) / 2; };

/* ---------- числа ---------- */
const THIN = '\u2009';
const group = s => s.replace(/\B(?=(\d{3})+(?!\d))/g, THIN);
/** 1234567 -> «1 234 567» (тонкий пробел) */
export const nf = n => {
  n = Math.round(Number(n) || 0);
  return (n < 0 ? '\u2212' : '') + group(String(Math.abs(n)));
};
/** число с дробной частью и запятой */
export const nd = (n, d = 1) => {
  n = Number(n) || 0;
  let [i, f = ''] = Math.abs(n).toFixed(d).split('.');
  f = f.replace(/0+$/, '');
  return (n < 0 && (Number(i) > 0 || f) ? '\u2212' : '') + group(i) + (f ? ',' + f : '');
};
/** компактно: 1,2 млн / 45 тыс / 3,4 млрд */
export const compact = (n, d = 1) => {
  n = Number(n) || 0;
  const a = Math.abs(n), sg = n < 0 ? '\u2212' : '';
  if (a >= 1e12) return sg + nd(a / 1e12, d) + THIN + 'трлн';
  if (a >= 1e9) return sg + nd(a / 1e9, d) + THIN + 'млрд';
  if (a >= 1e6) return sg + nd(a / 1e6, d) + THIN + 'млн';
  if (a >= 1e4) return sg + nd(a / 1e3, a >= 1e5 ? 0 : d) + THIN + 'тыс';
  return sg + nf(a);
};
export const UAH = '\u20B4';
export const uah = n => `${nf(n)}${THIN}${UAH}`;
export const uahc = (n, d = 1) => `${compact(n, d)}${THIN}${UAH}`;
export const usd = n => `${nf(n)}${THIN}$`;
export const pct = (x, d = 1) => `${nd((Number(x) || 0) * 100, d)}%`;
/** с обязательным знаком: +12,3% / −4,5% */
export const signed = (n, d = 1, suffix = '%') => {
  n = Number(n) || 0;
  const s = nd(Math.abs(n), d);
  return (n > 0 ? '+' : n < 0 && s !== '0' ? '\u2212' : '') + s + suffix;
};
export const signedMoney = n => (n > 0 ? '+' : n < 0 ? '\u2212' : '') + compact(Math.abs(n)) + THIN + UAH;
export const cls = n => (n > 0.0001 ? 'pos' : n < -0.0001 ? 'neg' : 'zero');

export function plural(n, one, few, many) {
  const a = Math.abs(Math.round(n)) % 100, b = a % 10;
  if (a > 10 && a < 20) return many;
  if (b > 1 && b < 5) return few;
  return b === 1 ? one : many;
}
export const count = (n, one, few, many) => `${nf(n)}${THIN}${plural(n, one, few, many)}`;

/* ---------- даты ---------- */
export const MONTHS = ['января', 'февраля', 'марта', 'апреля', 'мая', 'июня', 'июля', 'августа', 'сентября', 'октября', 'ноября', 'декабря'];
export const MON = ['янв', 'фев', 'мар', 'апр', 'мая', 'июн', 'июл', 'авг', 'сен', 'окт', 'ноя', 'дек'];
const DM = /^(\d{4})-(\d\d)-(\d\d)(?:[ T](\d\d:\d\d))?/;
export const ruDate = iso => { const m = DM.exec(iso || ''); return m ? `${+m[3]} ${MONTHS[m[2] - 1]} ${m[1]}` : (iso || '—'); };
export const shortDate = iso => { const m = DM.exec(iso || ''); return m ? `${+m[3]} ${MON[m[2] - 1]} ${m[1]}` : (iso || '—'); };
export const dayMonth = iso => { const m = DM.exec(iso || ''); return m ? `${+m[3]} ${MON[m[2] - 1]}` : (iso || ''); };
export const monthYear = iso => { const m = DM.exec(iso || ''); return m ? `${MON[m[2] - 1]} ${m[1]}` : (iso || ''); };
export const timeOf = iso => { const m = DM.exec(iso || ''); return m && m[4] ? m[4] : ''; };
export const dayKey = iso => String(iso || '').slice(0, 10);
export const toDate = iso => { const m = DM.exec(iso || ''); return m ? new Date(Date.UTC(+m[1], m[2] - 1, +m[3])) : null; };
export const addDays = (iso, n) => { const d = toDate(iso); if (!d) return iso; d.setUTCDate(d.getUTCDate() + n); return d.toISOString().slice(0, 10); };
export const daysBetween = (a, b) => Math.round((toDate(b) - toDate(a)) / 864e5);

/* ---------- прочее ---------- */
export const hash = s => { let h = 0; for (const c of String(s)) h = (h * 31 + c.charCodeAt(0)) >>> 0; return h; };
export const hueOf = s => hash(s) % 360;
export const initials = name => {
  const p = String(name || '?').trim().split(/\s+/);
  return ((p[0]?.[0] || '?') + (p.length > 1 ? p[p.length - 1][0] : '')).toUpperCase();
};
export const short = (s, n) => { s = String(s ?? '').replace(/\s+/g, ' ').trim(); return s.length > n ? s.slice(0, n - 1).trimEnd() + '…' : s; };
export const debounce = (fn, ms = 200) => { let t; const f = (...a) => { clearTimeout(t); t = setTimeout(() => fn(...a), ms); }; f.cancel = () => clearTimeout(t); return f; };
export const throttleRaf = fn => { let q = 0; return (...a) => { if (q) return; q = requestAnimationFrame(() => { q = 0; fn(...a); }); }; };
export const uniq = a => [...new Set(a)];
export const sleep = ms => new Promise(r => setTimeout(r, ms));
export const byKey = (arr, k = 'id') => new Map(arr.map(x => [x[k], x]));

/** компактный русский текст «5 мин назад» по миллисекундам */
export const ago = ms => {
  const s = Math.max(0, Math.round(ms / 1000));
  if (s < 60) return `${s} с назад`;
  if (s < 3600) return `${Math.floor(s / 60)} мин назад`;
  return `${Math.floor(s / 3600)} ч назад`;
};

/** безопасный JSON из localStorage */
const scoped = new Set(['recent','newsSeen','peopleFilters','newsFilters','bizFilters','exFilters','rankState']);
const localKey = k => 'aiw.' + (view?.id && scoped.has(k) ? view.id + '.' : '') + k;
export const ls = {
  get(k, d) { try { const v = localStorage.getItem(localKey(k)); return v == null ? d : JSON.parse(v); } catch { return d; } },
  set(k, v) { try { localStorage.setItem(localKey(k), JSON.stringify(v)); } catch { /* приватный режим */ } },
};

/** нечёткое совпадение: все токены запроса встречаются как подстроки, с бонусами за начало слова */
export function fuzzyScore(query, text) {
  const cyr = /[\u0400-\u04FF]/.test(query);
  const s = fuzzyRaw(query, text, !cyr);
  if (s > 0) return s;
  // запасной путь: транслит и «звуковое» сворачивание (олена мороз -> Olena Moroz, Melnik -> Melnyk)
  const qn = norm(query).trim();
  return qn ? fuzzyRaw(qn, norm(text), !cyr) : 0;
}
function fuzzyRaw(query, text, subseq = true) {
  const q = query.toLowerCase().trim(), t = text.toLowerCase();
  if (!q) return 1;
  let score = 0;
  for (const tok of q.split(/\s+/)) {
    const i = t.indexOf(tok);
    if (i >= 0) { score += 10 + (i === 0 ? 8 : /[\s\-_/(]/.test(t[i - 1]) ? 5 : 0) - Math.min(i, 20) * 0.1; continue; }
    if (!subseq) return 0;
    // подпоследовательность
    let j = 0, gaps = 0, last = -1;
    for (const ch of tok) { const k = t.indexOf(ch, j); if (k < 0) { j = -1; break; } if (last >= 0 && k > last + 1) gaps++; last = k; j = k + 1; }
    if (j < 0 || tok.length < 3) return 0;
    score += 3 - gaps * 0.6;
    if (score <= 0) return 0;
  }
  return score;
}
