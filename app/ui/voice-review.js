// A checklist, not confidence estimates. Work in native textarea (UTF-16)
// offsets and never guess a missing "не", a name or which value the user meant.
const numberWords = new Map();
function add(first, step, words) {
  words.split(' ').forEach((word, i) => {
    for (const variant of word.split('/')) numberWords.set(variant, first + i * step);
  });
}
add(0, 1, 'ноль/нуль один/одна/одне/одно два/две/дві три четыре/чотири пять шесть/шість семь/сім восемь/вісім девять');
add(10, 1, 'десять одиннадцать/одинадцять двенадцать/дванадцять тринадцать/тринадцять четырнадцать/чотирнадцять пятнадцать/пятнадцять шестнадцать/шістнадцять семнадцать/сімнадцять восемнадцать/вісімнадцять девятнадцать/девятнадцять');
add(20, 10, 'двадцать/двадцять тридцать/тридцять сорок пятьдесят/пятдесят шестьдесят/шістдесят семьдесят/сімдесят восемьдесят/вісімдесят девяносто');
add(100, 100, 'сто двести/двісті триста четыреста/чотириста пятьсот/пятсот шестьсот/шістсот семьсот/сімсот восемьсот/вісімсот девятьсот/девятсот');
add(1000, 0, 'тысяча/тысячи/тысяч/тисяча/тисячі/тисяч');

function hundreds(values) {
  if (!values.length) return null;
  let n = 0, limit = 1000;
  for (const v of values) {
    if (!v || v >= limit) return null;
    n += v;
    limit = v >= 100 ? 100 : v >= 20 ? 10 : 1;
  }
  return n;
}

// Convert complete, strictly descending cardinal groups only. Irregular or
// fractional sequences can still be selected and corrected, but not rewritten.
function cardinal(values) {
  if (values.length === 1) return values[0];
  const k = values.indexOf(1000);
  if (k < 0) return hundreds(values);
  const hi = k === 0 ? 1 : hundreds(values.slice(0,k));
  const lo = k === values.length-1 ? 0 : hundreds(values.slice(k+1));
  return hi === null || lo === null ? null : hi*1000 + lo;
}

const negations = new Set(['не','ни','без','ніколи','нікуди','никогда','нету','немає']);
const fixes = new Set(['нет','ні','точнее','точніше','вернее','вірніше','поправка','исправь','виправ']);
const nameCues = new Set(['зовут','звати','имя','імя','фамилия','прізвище']);
const pronouns = new Set(['его','ее','його','її','мене','меня','нас']);
const ages = new Set(['лет','год','года','роки','років','рік','возраст','вік']);
const ageCues = new Set(['ему','ей','мне','йому','їй','мені']);
const currency = new Set(['рублей','рубля','рубль','грн','гривень','гривен','гривны','гривні','гривна',
  'гривня','евро','євро','долларов','доларів','доллара','долари','₴','€','$','₽','usd','eur','uah']);
const notNames = new Set(('я мы ты он она они ви вона він вони його її его ее ему ей йому їй мене меня нас ' +
  'звати это це и а но або та до от на по есть нет ни да вы мой моя мій у в с со за без не ' +
  'сейчас сегодня завтра точнее нельзя неможливо оставь оставьте оставляю пусть нехай нести зарплата оклад работа працює работает возраст вік долг аванс').split(' '));
const labels = {name:'Имя?', age:'Возраст', money:'Сумма', number:'Число', neg:'Отрицание',
  correction:'Поправка?', ambiguous:'Сверьте запись'};

export function inspectSpeech(text) {
  const tokens = [];
  for (const match of text.matchAll(/[\p{L}\p{M}]+(?:['’ʼ-][\p{L}\p{M}]+)*|\p{N}+(?:[.,:/–-]\p{N}+)*|[₴€$₽]/gu)) {
    const raw = match[0];
    const key = raw.toLowerCase().replace(/['’ʼ]/g, '').replaceAll('ё', 'е');
    tokens.push({raw, key, start:match.index, end:match.index + raw.length, value:numberWords.get(key)});
  }
  const marks = [];
  for (let i=0; i<tokens.length; i++) {
    const first = tokens[i], before = tokens[i-1]?.key, {key, raw, start} = first;
    let end = first.end, kind, digits;
    if (negations.has(key)) kind = 'neg';
    else if (fixes.has(key)) kind = 'correction';
    else if (first.value !== undefined || /^\p{N}/u.test(raw)) {
      const values = [];
      if (first.value !== undefined) {
        values.push(first.value);
        while (tokens[i+1]?.value !== undefined && /^[^\S\r\n]+$/u.test(text.slice(end, tokens[i+1].start))) {
          values.push(tokens[++i].value);
          end = tokens[i].end;
        }
      }
      const after = tokens[i+1]?.key;
      const money = currency.has(after) || currency.has(before);
      const age = ages.has(after) || ages.has(before) || ageCues.has(before);
      kind = money ? 'money' : age ? 'age' : 'number';
      if (!values.length && /\D/u.test(raw)) kind = 'ambiguous';
      if (values.length) {
        const number = cardinal(values);
        // A pause or punctuation can split one spoken number. Never offer
        // two individual replacements for "сорок, два" (= 42? or 40, 2?).
        const adjacent = numberWords.has(before) || numberWords.has(after) ||
          /^\p{N}/u.test(before || '') || /^\p{N}/u.test(after || '') ||
          /^(миллион|мільйон|миллиард|мільярд|целых|цілих|десятых|десятих)/u.test(after || '') ||
          /^\s+с\s+половин|^\s+з\s+половин/iu.test(text.slice(end));
        if (number === null || adjacent) kind = 'ambiguous';
        else if (number > 1 || money || age) digits = String(number);
      }
    } else if (currency.has(key)) {
      if (marks.at(-1)?.kind !== 'money' || tokens[i-1]?.end !== marks.at(-1).end) kind = 'money';
    } else if (!notNames.has(key) && !nameCues.has(key) && !ages.has(key) &&
      (nameCues.has(before) || (pronouns.has(before) && nameCues.has(tokens[i-2]?.key)) ||
        /^\p{Lu}/u.test(raw))) kind = [...raw].length === 1 ? 'ambiguous' : 'name';
    if (kind) marks.push({kind, start, end, digits});
  }
  return marks;
}

// Recompute after edits, including offsets before the dictated part. Never
// reuse ranges from a different draft or attach ASR text via HTML.
export function mountReview(host, input) {
  const box = document.createElement('details');
  box.dataset.voiceReview = '';
  box.open = true;
  box.hidden = true;
  box.innerHTML = '<summary></summary><div class="voice-row"></div>' +
    '<small>Нажмите на слово, чтобы выделить его. Это подсказки, не оценка точности. Проверьте и пропуски: имя, «не», последнюю поправку.</small>';
  host.append(box);
  const row = box.querySelector('div');
  let visible = false, page = 0, previous, undo;
  const width = 8;
  function render() {
    previous = input.value;
    const marks = inspectSpeech(previous);
    row.replaceChildren();
    if (!previous.trim()) visible = false;
    box.hidden = !visible || host.dataset.stage !== 'idle';
    if (!visible) return;
    const snapshot = previous;
    const pages = Math.max(1, Math.ceil(marks.length / width));
    page = Math.min(page, pages - 1);
    box.querySelector('summary').textContent = marks.length
      ? 'Сверить в тексте · ' + marks.length : 'Проверьте, не пропущены ли слова';
    function button(parent, title, callback) {
      const b = document.createElement('button');
      b.type = 'button';
      b.textContent = title;
      b.style.cssText = 'max-width:100%;white-space:normal;overflow-wrap:anywhere';
      b.onclick = () => {
        if (!b.isConnected || !input.isConnected || input.disabled || input.readOnly || box.hidden) return;
        if (input.value !== snapshot) { undo = undefined; return render(); }
        callback();
      };
      parent.append(b);
      return b;
    }
    if (undo) button(row, 'Вернуть слова: ' + undo.label, () => {
      const {start, label, end} = undo;
      input.setRangeText(label, start, end, 'select');
      input.dispatchEvent(new Event('input', {bubbles:true}));
      input.focus();
    });
    for (const m of marks.slice(page*width, (page+1)*width)) {
      const group = document.createElement('span');
      group.style.cssText = 'display:flex;flex-wrap:wrap;gap:2px;min-width:0;max-width:100%';
      const value = snapshot.slice(m.start, m.end);
      const caption = labels[m.kind] + ' · ' + (value.length > 36 ? [...value].slice(0,33).join('') + '…' : value);
      button(group, caption, () => {
        input.focus();
        input.setSelectionRange(m.start,m.end);
      }).dataset.check = m.kind;
      if (m.digits) {
        const apply = button(group, 'Цифрами: ' + m.digits, () => {
          input.setRangeText(m.digits, m.start, m.end, 'select');
          input.dispatchEvent(new Event('input', {bubbles:true}));
          if (input.value === snapshot.slice(0,m.start) + m.digits + snapshot.slice(m.end)) {
            undo = {label:value, start:m.start, end:m.start + m.digits.length};
            render();
          }
          input.focus();
        });
        apply.style.color = 'var(--info, #96dcff)';
      }
      row.append(group);
    }
    if (pages > 1) {
      button(row, 'Назад', () => { page--; render(); }).disabled = !page;
      row.append(document.createTextNode((page+1)+' / '+pages));
      button(row, 'Дальше', () => { page++; render(); }).disabled = page === pages-1;
    }
  }
  input.addEventListener('input', () => { undo = undefined; if (visible) render(); });
  input.addEventListener('focus', () => { if (visible && previous !== input.value) { undo = undefined; render(); } });
  return {
    open() { undo = undefined; visible = true; page = 0; box.open = true; render(); },
    stage(idle) { box.hidden = !visible || !idle; },
  };
}
