// Rendering a document is deliberately the same for preview and publication.
// Only our code supplies tag names, paths, controls and roles.
export function el(tag, text, cls) {
  const node = document.createElement(tag);
  if (text != null) node.textContent = text;
  if (cls) node.className = cls;
  return node;
}
export function button(title, fn, cls) {
  const b = el('button', title, cls);
  b.type = 'button';
  b.onclick = fn;
  return b;
}

const cities = { kyiv: 'Киев', berlin: 'Берлин', warsaw: 'Варшава', london: 'Лондон',
  newyork: 'Нью-Йорк', tokyo: 'Токио', lisbon: 'Лиссабон', sanfrancisco: 'Сан-Франциско' };
const picture = city => ({city, alt: 'Панорама города · ' + cities[city]});
export const kinds = {text: 'Текст', photo: 'Фото', gallery: 'Галерея', portfolio: 'Портфолио',
  product: 'Товар', schedule: 'Расписание', document: 'Документ', contacts: 'Контакты'};
const fields = {
  text: {text: ''}, portfolio: {title: '', description: ''}, product: {title: '', amount_minor: 100},
  document: {title: '', text: ''}, schedule: {title: '', duration_minutes: 60},
};
export function block(kind, minute, owner) {
  if (kind === 'photo') return {kind, image: picture('kyiv')};
  if (kind === 'gallery') return {kind, images: [picture('kyiv'), picture('warsaw')]};
  if (kind === 'contacts') return {kind, resident_id: owner};
  if (kind === 'schedule') return {kind, ...fields[kind], start_minute: minute + 1440};
  return {kind, ...fields[kind]};
}

function image(data) {
  const fig = el('figure');
  if (!Object.hasOwn(cities, data.city)) return fig;
  const img = el('img');
  img.alt = data.alt;
  img.src = '/plates/city-' + data.city + '.jpg';
  fig.append(img, el('figcaption', data.alt));
  return fig;
}

function previewBlock(b) {
  const area = el('section', null, b.kind);
  if (b.kind === 'text') area.append(el('p', b.text));
  if (b.kind === 'photo') area.append(image(b.image));
  if (b.kind === 'gallery') area.append(...b.images.map(image));
  if (b.kind === 'contacts') area.append(el('small', 'Контакты в симуляции'), el('h3', 'Житель №' + b.resident_id));
  if (b.kind === 'portfolio') area.append(el('small', 'Портфолио'), el('h3', b.title), el('p', b.description));
  if (b.kind === 'document') {
    const details = el('details');
    details.append(el('summary', 'Документ · ' + b.title), el('p', b.text));
    area.append(details);
  }
  if (b.kind === 'product') {
    const value = Number.isSafeInteger(b.amount_minor) ? (b.amount_minor / 100).toFixed(2) : '—';
    area.append(el('small', 'Витрина · без оплаты'), el('h3', b.title), el('strong', value + ' ₴'));
  }
  if (b.kind === 'schedule') {
    const date = new Date(Date.UTC(2019, 0, 1) + b.start_minute * 60000);
    const label = Number.isFinite(date.valueOf()) ? date.toLocaleString('ru', {
      day: 'numeric', month: 'long', year: 'numeric', hour: '2-digit', minute: '2-digit', timeZone: 'UTC'
    }) : '—';
    area.append(el('small', label), el('h3', b.title), el('p', b.duration_minutes + ' мин'));
  }
  return area;
}
export function preview(content, head) {
  const paper = el('article');
  paper.append(el('small', head), el('h2', content.title || 'Без названия'));
  paper.append(...content.blocks.map(previewBlock));
  return paper;
}

const constraints = {
  title: ['Название', 100], description: ['Описание работы', 1000],
  text: ['Текст', 2000], amount_minor: ['Цена в копейках', 1, 9999999999],
  start_minute: ['Начало по календарю игры', 0, 4197589920],
  duration_minutes: ['Длительность, мин.', 1, 1440], alt: ['Описание фотографии', 140],
  route: ['Путь · / и 1–48 символов a–z, 0–9, - или _', 49]
};
export function field(src, key, notify, custom) {
  const [title, min, max] = constraints[key];
  const large = key === 'text' || key === 'description';
  const input = el(large ? 'textarea' : 'input');
  const calendar = key === 'start_minute';
  const epoch = Date.UTC(2019,0,1);
  if (calendar) {
    input.type = 'datetime-local';
    input.min = '2019-01-01T00:00';
    input.max = '9999-12-30T23:59';
  } else if (max) {
    input.type = 'number';
    input.min = min;
    input.max = max;
    input.step = 1;
  } else input.maxLength = key === 'text' && src.kind === 'document' ? 8000 : min;
  if (key === 'route') input.pattern = '/[a-z0-9_\\-]{1,48}';
  input.required = true;
  input.name = key;
  input.value = calendar ? (Number.isSafeInteger(src[key]) ?
    new Date(epoch + src[key]*60000).toISOString().slice(0,16) : '') : src[key];
  input.oninput = () => {
    src[key] = calendar ? (input.valueAsNumber-epoch)/60000 :
      max ? input.valueAsNumber : input.value;
    input.setCustomValidity(!max && !src[key].trim() ? 'Введите текст' : '');
    notify();
  };
  const wrap = el('label', custom || title);
  wrap.append(input);
  return wrap;
}
function photoFields(data, notify) {
  const box = el('div', null, 'pair');
  const label = el('label', 'Снимок из игры');
  const select = el('select');
  for (const [key, text] of Object.entries(cities)) select.add(new Option(text, key));
  select.value = data.city;
  select.onchange = () => {
    if (data.alt === picture(data.city).alt) {
      data.alt = picture(select.value).alt;
      box.querySelector('input').value = data.alt;
    }
    data.city = select.value;
    notify();
  };
  label.append(select);
  box.append(label, field(data, 'alt', notify));
  return box;
}
export function blockEditor(content, i, notify, rerender) {
  const b = content.blocks[i];
  const section = el('fieldset');
  section.dataset.kind = b.kind;
  section.append(el('legend', (i + 1) + ' · ' + kinds[b.kind]));
  if (b.image) section.append(photoFields(b.image, notify));
  if (b.images) {
    for (const d of b.images) section.append(photoFields(d, notify));
    if (b.images.length < 6) section.append(button('Ещё фото', () => {
      b.images.push(picture('tokyo')); rerender(i);
    }));
    if (b.images.length > 2) section.append(button('Убрать последнее', () => {
      b.images.pop(); rerender(i);
    }));
  }
  if (b.kind === 'contacts') section.append(el('p', 'Связь с владельцем · №' + b.resident_id));
  for (const key of Object.keys(b)) {
    if (Object.hasOwn(constraints, key)) section.append(field(b, key, notify));
  }
  const actions = el('div', null, 'row');
  for (const [label, index] of [['↑ Выше', i - 1], ['↓ Ниже', i + 1]]) {
    if (!content.blocks[index]) continue;
    actions.append(button(label, () => {
      content.blocks.splice(i, 1);
      content.blocks.splice(index, 0, b);
      rerender(index);
    }));
  }
  actions.append(button('Убрать блок', () => {
    content.blocks.splice(i, 1); rerender(Math.max(0, i - 1));
  }));
  section.append(actions);
  return section;
}
