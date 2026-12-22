'use strict';
const $ = id => document.getElementById(id);
let filter = 'all';
function filterRows() {
  const query = $('search').value.trim().toLowerCase();
  let visible = 0;
  for (const row of drafts.values()) {
    row.article.hidden = !row.search.includes(query.replaceAll('мистраль', 'mistral').replaceAll('мистрал', 'mistral')) ||
      (filter === 'selected' && !row.keys.length && !row.input.value) ||
      (filter === 'mistralFilter' && !row.search.includes('mistral'));
    if (!row.article.hidden) visible++;
  }
  $('empty').hidden = visible > 0;
  $('locked').hidden = filter !== 'all' || !!query;
}
function selectFilter(id) {
  filter = id;
  $('search').value = '';
  for (const btn of $('filter').querySelectorAll('button')) btn.setAttribute('aria-pressed', btn.id === id);
  filterRows();
}
$('search').oninput = filterRows;
for (const btn of $('filter').querySelectorAll('button')) btn.onclick = () => selectFilter(btn.id);

const drafts = new Map();
let busy = false, limit;

function render() {
  let total = 0, chosen = 0, pending = false;
  for (const row of drafts.values()) {
    const count = row.keys.length + Number(!!row.input.value.trim());
    total += count;
    if (count) chosen++;
    row.article.classList.toggle('chosen', !!count);
    pending ||= row.loading;
    row.output.textContent = row.loading ? 'Чтение…' : count + ' / ' + limit;
    row.output.classList.toggle('active', count > 0);
    row.clear.hidden = !count;
    row.input.placeholder = row.keys.length ? 'Добавить ещё' : 'Ключ или список';
    for (const el of row.article.querySelectorAll('button,input')) el.disabled = busy || row.loading;
  }
  $('all').textContent = 'Все · ' + drafts.size;
  $('selected').textContent = 'Выбранные · ' + chosen;
  $('total').textContent = 'Сервисов · ' + chosen + '    /    Ключей · ' + total;
  filterRows();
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
    if (known && known !== row.name) throw Error('Проверьте сервис. Похоже, это ключ ' + drafts.get(known)?.title + '.');
    if (keys.has(key)) skipped++;
    keys.add(key);
    if (keys.size > limit) throw Error('Максимум ' + limit + ' ключей на сервис. Список не добавлен.');
  }
  row.keys = [...keys];
  row.input.value = '';
  $('message').textContent = skipped ? 'Пропущено повторов — ' + skipped : '';
  render();
}

function createRow({id:name, title, tier, models, note, url}) {
  const article = $('service').content.firstElementChild.cloneNode(true);
  const input = article.querySelector('input[type=password]');
  const file = article.querySelector('input[type=file]');
  const clear = article.querySelector('.clear');
  const picker = article.querySelector('.file');
  const row = {name, article, input, clear, output:article.querySelector('output'), keys:[]};
  row.title = title;
  row.search = [name, title, ...models].join(' ').toLowerCase();
  article.querySelector('.models').textContent = models.join(' · ');
  article.querySelector('summary').textContent = tier + ' · условия';
  article.querySelector('details').append(document.createTextNode(note));
  article.querySelector('a').href = url;
  if (name === 'Cloudflare') {
    const id = document.createElement('input');
    id.type = 'text';
    id.autocomplete = 'off';
    id.id = 'account';
    id.placeholder = 'Account ID Cloudflare · 32 символа';
    id.setAttribute('aria-label', 'Account ID Cloudflare');
    article.querySelector('.row').before(id);
    article.querySelector('a').textContent = 'Как подключить';
  }
  if (name === 'Kitani' || name === 'Mistral') article.querySelector('details').open = true;
  if (name === 'Mistral') {
    const terms = document.createElement('label');
    terms.className = 'terms';
    const consent = document.createElement('input');
    consent.type = 'checkbox';
    consent.id = 'consent';
    terms.append(consent, ' Я ограничил расходы в Mistral и разрешаю использовать кредиты API.');
    article.append(terms);
  }
  drafts.set(name, row);
  input.id = name;
  const label = article.querySelector('label');
  label.htmlFor = name;
  label.textContent = title;
  clear.setAttribute('aria-label','Убрать ключи ' + title);
  picker.setAttribute('aria-label','Загрузить TXT для ' + title);
  clear.onclick = () => {
    row.keys = [];
    if (name === 'Mistral') $('consent').checked = false;
    if (name === 'Cloudflare') $('account').value = '';
    input.value = '';
    $('message').textContent = '';
    render();
    if (!article.hidden) input.focus();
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
  $('done').querySelector('b').textContent = 'Ключи сохранены в сеансе · ' + count;
  $('done').hidden = false;
}

$('save').onclick = async () => {
  if (busy) return;
  try {
    for (const row of drafts.values()) {
      if (!row.input.value) continue;
      try { add(row, row.input.value); }
      catch (err) {
        selectFilter('all');
        row.input.focus();
        throw Error(row.title + ' · ' + err.message);
      }
    }
  } catch (err) {
    $('message').textContent = err.message;
    return;
  }
  if (drafts.get('Mistral')?.keys.length && !$('consent').checked) {
    selectFilter('mistralFilter');
    $('consent').focus();
    $('message').textContent = 'Для прямого Mistral подтвердите расход кредитов или уберите его ключи.';
    return;
  }
  if (drafts.get('Cloudflare')?.keys.length && !/^[a-f0-9]{32}$/i.test($('account').value.trim())) {
    selectFilter('selected');
    $('account').focus();
    $('message').textContent = 'Проверьте Account ID Cloudflare. Нужны 32 символа от 0 до 9 и от A до F.';
    return;
  }
  busy = true;
  render();
  try {
    const body = Object.fromEntries([...drafts].filter(([,r]) => r.keys.length).map(([name, row]) => [name, row.keys]));
    if (body.Cloudflare) body.cloudflare_account_id = $('account').value.trim();
    if (body.Mistral) body.mistral_credits = $('consent').checked;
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
  const locked = [];
  for (const item of state.services) {
    if (item.models.length) createRow(item);
    else locked.push(item.title);
  }
  if (!drafts.size) throw Error();
  $('locked').querySelector('p').textContent = locked.join(', ') + '. Для этих сервисов в каталоге нет доступных моделей без отдельной оплаты.';
  $('panel').hidden = false;
  render();
}
init().catch(() => { $('failure').textContent = 'Сеанс недоступен. Откройте личную ссылку в браузере или запросите новый сеанс.'; });
