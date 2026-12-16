// A new fork is an explicit menu action, never an edit to the person or the source.
import { cityName } from '/app/core/dict.js';
import { esc } from '/app/core/util.js';

const stamp = minute => new Date(Date.UTC(2019, 0, 1) + minute * 60000)
  .toLocaleString('ru-RU', { timeZone: 'UTC', dateStyle: 'medium', timeStyle: 'short' });
const number = value => value.toLocaleString('ru-RU', { maximumFractionDigits: 2 });
const percent = value => (value > 0 ? '+' : '−') + Math.abs(value) + '%';
const token = () => crypto.randomUUID().replaceAll('-', '');

export function mountTransit(root, worlds, enabled, ui) {
  for (const card of root.querySelectorAll('.slot[data-id]')) {
    const w = worlds.find(row => row.id === card.dataset.id);
    const actions = card.querySelector('.acts');
    if (!w || (!enabled && !w.transit)) continue;
    const path = '/worlds/' + encodeURIComponent(w.id) + '/transit';
    const button = document.createElement('button');
    button.type = 'button';
    button.className = 'sm';
    const law = w.transit;
    if (law) {
      const notice = document.createElement('div');
      notice.className = 'ticket-status';
      card.querySelector('.caption').append(notice);
      if (law.error) {
        notice.textContent = law.error;
        card.querySelector('[data-a="play"]').disabled = true;
        continue;
      }
      const end = law.start + law.terms.days * 1440;
      const status = law.stopped == null ? 'Действует до ' + stamp(end)
        : (law.stopped < end ? 'Отменено ' : 'Завершено ') + stamp(law.stopped);
      notice.innerHTML = `<b>Маршруты v1 · ${esc(cityName(law.terms.city))} · ${percent(law.terms.percent)}</b>
        <span>С ${stamp(law.start)} на ${law.terms.days} сут. · ${status}</span>`;
      if (law.stopped != null) continue;
      button.textContent = 'Отменить правило';
      button.onclick = () => ui.act(button, async () => {
        const ok = await ui.dialog({
          title: 'Вернуть обычные маршруты?',
          body: 'В мире «' + esc(w.name) + '» с ' + stamp(w.now_minutes) +
            ' билеты и время в пути вернутся к обычным. Уже решённые поездки и вся история останутся.',
          ok: 'Вернуть обычные', cancel: 'Оставить правило',
        });
        if (!ok) return;
        await ui.api(path + '/stop', 'POST', { at: w.now_minutes });
        ui.toast('Обычные маршруты восстановлены', 'ok');
        await ui.render();
      });
    } else {
      button.textContent = 'Изменить поездки в копии';
      button.setAttribute('aria-expanded', 'false');
      button.onclick = () => ui.act(button, async () => {
        const previous = card.querySelector('.ticket');
        if (previous) {
          previous.remove();
          button.setAttribute('aria-expanded', 'false');
          return;
        }
        const routes = await ui.api(path);
        if (!card.isConnected) return;
        const form = build(w, routes, path, ui);
        card.append(form);
        button.setAttribute('aria-expanded', 'true');
        form.querySelector('select').focus({ preventScroll: true });
        form.scrollIntoView({ block: 'nearest' });
      });
    }
    actions.insertBefore(button, actions.querySelector('details'));
  }
}

function build(w, routes, path, ui) {
  const form = document.createElement('form');
  form.className = 'ticket';
  const ids = Object.keys(routes).sort((a, b) => cityName(a).localeCompare(cityName(b), 'ru'));
  form.innerHTML = `
    <div class="ticket-top"><h3>Ветка Б · Поездки</h3><span class="chip info">Только версия с маршрутами v1</span></div>
    <p>У жителей будет то же прошлое, но изменятся время в пути и цена билета. Только на прямых маршрутах из выбранного города и обратно.</p>
    <div class="ticket-fields">
      <label>Город<select name="city">${ids.map(id => `<option value="${esc(id)}"${id === 'kyiv' ? ' selected' : ''}>${esc(cityName(id))}</option>`).join('')}</select></label>
      <label>Изменение, %<input type="number" name="percent" min="-80" max="300" step="1" value="100" required></label>
      <label>Суток<input type="number" name="days" min="1" max="90" step="1" value="30" required></label>
    </div>
    <output aria-live="polite"></output>
    <div class="ticket-foot"><small>Код состава и прошлое сохранятся. Исходный мир не изменится. Отмена в «Моих мирах».</small>
    <button class="primary" type="submit">Создать и открыть Б</button></div>`;
  const { city, percent: change, days } = form.elements;
  const submit = form.querySelector('button'), out = form.querySelector('output');
  const read = () => ({ city: city.value, percent: change.valueAsNumber, days: days.valueAsNumber });
  let key = token();
  function preview() {
    const rule = read(), road = routes[rule.city];
    change.setCustomValidity(rule.percent === 0 ? 'Выберите изменение, отличное от нуля' : '');
    if (!form.checkValidity() || !road) {
      out.textContent = 'Целое изменение от −80 до +300%, кроме нуля. Срок от 1 до 90 суток.';
      return;
    }
    const k = (100 + rule.percent) / 100;
    const time = hours => Math.trunc(hours * 60).toLocaleString('ru') + ' мин';
    out.innerHTML = `<div><b>${esc(cityName(rule.city))} ⇄ ${esc(cityName(road.to))}</b>
      <span>${stamp(w.now_minutes)} → ${stamp(w.now_minutes + rule.days * 1440)}</span></div>
      <div><b>${time(road.hours)} → ${time(road.hours * k)}</b>
      <span>Время в пути</span></div>
      <div><b>${number(road.price)} → ${number(road.price * k)} ₴</b>
      <span>Один билет в ценах 2019 года</span></div>`;
  }
  form.oninput = () => { key = token(); preview(); };
  preview();
  form.onsubmit = e => {
    e.preventDefault();
    if (submit.disabled) return;
    const body = { token: key, at: w.now_minutes, seq: w.events, terms: read() };
    ui.act(submit, async () => {
      city.disabled = change.disabled = days.disabled = true;
      let copy;
      try {
        copy = await ui.api(path, 'POST', body);
      } finally {
        city.disabled = change.disabled = days.disabled = false;
      }
      if (!form.isConnected) return;
      try {
        await ui.api('/worlds/' + encodeURIComponent(copy.id) + '/open', 'POST', {});
      } catch (err) {
        await ui.render();
        throw new Error('Ветка Б сохранена. Не удалось открыть: ' + err.message);
      }
      window.location.href = '/';
    });
  };
  return form;
}
