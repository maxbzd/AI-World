import { cityName, profName } from '/app/core/dict.js';
import { esc } from '/app/core/util.js';

const metrics = [
  ['Имя', (x) => x.name],
  ['Статус', (x) => (x.alive ? 'Живёт' : 'Умер')],
  ['Возраст', (x) => x.age],
  ['Город', (x) => cityName(x.city)],
  ['Работа', (x) => profName(x.job)],
  ['Наличные', (x) => x.cash.toLocaleString('ru') + ' ₴'],
  ['Партнёр', (x) => x.partner || 'Нет'],
  ['Дети', (x) => x.children],
  ['Основано компаний', (x) => x.businesses],
  ['Переезды', (x) => x.moves],
  ['Здоровье', (x) => x.health],
  ['Настроение', (x) => x.mood],
  ['Доверие', (x) => x.beliefs[0]],
  ['Ценность запаса', (x) => x.beliefs[1]],
  ['Готовность к переменам', (x) => x.beliefs[2]],
  ['Последняя запись', (x) => x.last || '—'],
];
function fields({ left, right }) {
  return metrics.map(([label, get]) => {
    const a = left ? get(left) : null,
      b = right ? get(right) : null;
    return { label, a, b, diff: a !== b };
  });
}
export function timelines(list, host, api, date) {
  const box = document.createElement('details');
  box.className = 'card paths';
  const options = list
    .map((w) => `<option value="${esc(w.id)}">${esc(w.name)} · ${esc(date(w.date))}</option>`)
    .join('');
  box.innerHTML = `<summary>Сравнить временные линии</summary>
    <div class="paths-controls"><select aria-label="Первая линия">${options}</select>
    <button type="button" aria-label="Поменять местами">⇄</button>
    <select aria-label="Вторая линия">${options}</select></div>
    <div class="path-stats"></div><section aria-live="polite"></section>`;
  host.before(box);
  const [first, second] = box.querySelectorAll('select'),
    result = box.querySelector('section');
  const child = list.find((x) => list.some((y) => y.id === x.parent));
  first.value = child?.parent || list[0].id;
  second.value = child?.id || list[1].id;
  let version = 0;
  async function load() {
    const current = ++version;
    const [a, b] = [first, second].map((el) => list.find((x) => x.id === el.value));
    box.querySelector('.path-stats').innerHTML = [
      ['Население', a.residents, b.residents],
      ['Живы', a.alive, b.alive],
      ['События', a.events, b.events],
    ]
      .map(([label, x, y]) => `<div>${label}<b>${x ?? '—'} → ${y ?? '—'}</b></div>`)
      .join('');
    if (a.id === b.id) {
      result.textContent = 'Выберите два разных мира';
      return;
    }
    result.textContent = 'Восстанавливаем историю обеих линий…';
    try {
      const data = await api('/compare/' + encodeURIComponent(a.id) + '/' + encodeURIComponent(b.id));
      if (current !== version || !box.isConnected) return;
      const rows = data.rows
        .map((row) => {
          const both = !!(row.left && row.right);
          return { ...row, both, count: both ? fields(row).filter((f) => f.diff).length : 0 };
        })
        .sort((x, y) => y.count - x.count || Number(y.both) - Number(x.both));
      result.innerHTML = `<p>${data.split ? 'Первое различие в журнале · ' + esc(date(data.split)) : 'События совпадают'} · Общих жителей — ${data.shared}</p>
      <div class="path-filter"><input type="search" placeholder="Имя из любой линии или №" aria-label="Поиск по обеим линиям">
      <select aria-label="Фильтр судеб"><option value="all">Все жители</option><option value="changed">Есть отличия</option><option value="single">Только в одной линии</option></select></div>
      <div class="path-body"><div class="path-list"></div><div class="path-sheet"></div></div>`;
      const input = result.querySelector('input'),
        mode = result.querySelector('select'),
        rail = result.querySelector('.path-list'),
        sheet = result.querySelector('.path-sheet');
      function show(i) {
        const row = rows[i];
        rail.querySelector('[aria-pressed=true]')?.setAttribute('aria-pressed', 'false');
        rail.querySelector('[data-row="' + i + '"]')?.setAttribute('aria-pressed', 'true');
        sheet.innerHTML = `<div class="path-line path-names"><span>Показатель</span>${[a, b].map((w, j) => `<b>${esc(w.name)}<small>${esc(date(data.dates[j]))}</small></b>`).join('')}</div>
          ${fields(row)
            .map(
              (f) =>
                `<div class="path-line ${f.diff ? 'different' : ''}"><span>${f.label}</span><div>${esc(String(f.a ?? '—'))}</div><div>${esc(String(f.b ?? '—'))}</div></div>`,
            )
            .join('')}`;
      }
      function filter() {
        const needle = input.value.trim().toLowerCase().replace(/^№\s*/, '');
        let selected;
        rail.innerHTML = rows
          .map((row, i) => {
            if ((mode.value === 'changed' && !row.count) || (mode.value === 'single' && row.both)) return '';
            const x = row.left || row.right;
            if (
              ![row.left, row.right].some(
                (p) => p && (p.name.toLowerCase().includes(needle) || String(p.id) === needle),
              )
            )
              return '';
            selected ??= i;
            return `<button data-row="${i}" aria-pressed="false">${esc(x.name)}<small>№ ${x.id} · ${row.both ? (row.count ? 'Отличий — ' + row.count : 'Без отличий') : row.left ? 'Только слева' : 'Только справа'}</small></button>`;
          })
          .join('');
        rail.scrollTop = 0;
        if (selected === undefined) sheet.textContent = 'Нет подходящих жителей';
        else show(selected);
      }
      rail.onclick = (e) => {
        const btn = e.target.closest('[data-row]');
        if (btn) show(+btn.dataset.row);
      };
      input.oninput = mode.onchange = filter;
      filter();
    } catch (error) {
      if (version === current) result.textContent = error.message;
    }
  }
  box.ontoggle = () => {
    if (box.open) load();
  };
  first.onchange = second.onchange = load;
  box.querySelector('button').onclick = () => {
    [first.value, second.value] = [second.value, first.value];
    load();
  };
}
