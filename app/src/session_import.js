'use strict';
const $ = id => document.getElementById(id);
const services = {Groq:'Groq', Google:'Google AI Studio', Cohere:'Cohere', OpenRouter:'OpenRouter'};
const drafts = new Map();
let busy = false, limit;

function render() {
  let total = 0, pending = false;
  for (const row of drafts.values()) {
    total += row.keys.length + Number(!!row.input.value.trim());
    pending ||= row.loading;
    row.output.textContent = row.loading ? 'Чтение…' : row.keys.length + ' / ' + limit;
    row.output.classList.toggle('active', row.keys.length > 0);
    row.clear.hidden = !row.keys.length;
    row.input.placeholder = row.keys.length ? 'Добавить ещё' : 'Ключ или список';
    for (const el of row.article.querySelectorAll('button,input')) el.disabled = busy || row.loading;
  }
  $('total').textContent = 'Ключей выбрано · ' + total;
  $('save').disabled = busy || pending || !total;
  $('save').textContent = busy ? 'Сохранение…' : 'Сохранить в сеансе';
}

function add(row, text) {
  const keys = new Set(row.keys);
  const other = new Set([...drafts.values()].filter(r => r !== row).flatMap(r => r.keys));
  let skipped = 0;
  for (const line of text.split(/\r\n?|\n/)) {
    const key = line.trim();
    if (!key) continue;
    if (!/^[!-~]{1,400}$/.test(key)) throw Error('В каждой строке должен быть один ключ без пробелов.');
    if (other.has(key)) throw Error('Этот ключ уже добавлен к другому сервису.');
    const known = key.startsWith('gsk_') ? 'Groq' : key.startsWith('sk-or-') ? 'OpenRouter' :
      key.startsWith('AIza') ? 'Google' : null;
    if (known && known !== row.name) throw Error('Проверьте сервис. Похоже, это ключ ' + services[known] + '.');
    if (keys.has(key)) skipped++;
    keys.add(key);
    if (keys.size > limit) throw Error('Максимум ' + limit + ' ключей на сервис. Список не добавлен.');
  }
  row.keys = [...keys];
  row.input.value = '';
  $('message').textContent = skipped ? 'Пропущено повторов — ' + skipped : '';
  render();
}

function createRow(name, title) {
  const article = $('service').content.firstElementChild.cloneNode(true);
  const input = article.querySelector('input[type=password]');
  const file = article.querySelector('input[type=file]');
  const clear = article.querySelector('.clear');
  const picker = article.querySelector('.file');
  const row = {name, article, input, clear, output:article.querySelector('output'), keys:[]};
  drafts.set(name, row);
  input.id = name;
  const label = article.querySelector('label');
  label.htmlFor = name;
  label.textContent = title;
  clear.setAttribute('aria-label','Убрать ключи ' + title);
  picker.setAttribute('aria-label','Загрузить TXT для ' + title);
  clear.onclick = () => {
    row.keys = [];
    input.value = '';
    $('message').textContent = '';
    render();
    input.focus();
  };
  input.onpaste = event => {
    if (!event.clipboardData) return;
    event.preventDefault();
    try { add(row, event.clipboardData.getData('text/plain')); }
    catch (err) { $('message').textContent = err.message; }
  };
  input.oninput = render;
  picker.onclick = () => file.click();
  file.onchange = async () => {
    const selected = file.files[0];
    if (!selected) return;
    row.loading = true;
    render();
    try {
      if (selected.size > 65536) throw Error('Выберите TXT до 64 КБ.');
      add(row, await selected.text());
    } catch (err) {
      $('message').textContent = err instanceof DOMException ? 'Не удалось прочитать TXT.' : err.message;
    } finally {
      file.value = '';
      row.loading = false;
      render();
    }
  };
  $('rows').append(article);
}

function done(count) {
  for (const row of drafts.values()) {
    row.input.value = '';
    row.keys = [];
  }
  drafts.clear();
  $('panel').remove();
  $('message').textContent = '';
  $('done').querySelector('b').textContent = 'Ключи сохранены в сеансе · ' + count;
  $('done').hidden = false;
}

$('save').onclick = async () => {
  if (busy) return;
  try {
    for (const row of drafts.values()) if (row.input.value) add(row, row.input.value);
  } catch (err) {
    $('message').textContent = err.message;
    return;
  }
  busy = true;
  render();
  try {
    const body = Object.fromEntries([...drafts].map(([name, row]) => [name, row.keys]));
    const response = await fetch('/session', {method:'POST', redirect:'error',
      headers:{'Content-Type':'application/json','X-AIWorld':'1'}, body:JSON.stringify(body)});
    if (!response.ok) {
      $('message').textContent = response.status === 409 ? 'Импорт закрыт. Обновите страницу.' :
        'Не удалось сохранить. Проверьте список и откройте ссылку в отдельной вкладке.';
      return;
    }
    done((await response.json()).count);
  } catch {
    $('message').textContent = 'Нет подтверждения. Обновите страницу, чтобы проверить результат.';
  } finally {
    busy = false;
    if ($('panel')) render();
  }
};

async function init() {
  if (!window.isSecureContext) throw Error();
  const state = await (await fetch('/session', {redirect:'error'})).json();
  if (state.count) return done(state.count);
  limit = state.limit;
  for (const item of Object.entries(services)) createRow(...item);
  $('panel').hidden = false;
  render();
}
init().catch(() => { $('message').textContent = 'Сеанс недоступен. Откройте личную ссылку в браузере или запросите новый сеанс.'; });
