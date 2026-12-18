// Транслитерация кириллицы (украинский и русский) в латиницу и обратно — только для сопоставления при поиске.
// Имена жителей в данных латинские («Olena Moroz»), а искать их удобно по-русски или по-украински: «олена мороз».
// Данные не меняются: и запрос, и текст приводятся к общему «ключу» (norm), по нему идёт сравнение.

export const hasCyr = s => /[Ѐ-ӿ]/.test(String(s ?? ''));

/* ---------- кириллица -> латиница (украинская транскрипция КМУ-2010, русские буквы добавлены) ---------- */
const C2L = {
  а: 'a', б: 'b', в: 'v', г: 'h', ґ: 'g', д: 'd', е: 'e', є: 'ie', ж: 'zh', з: 'z', и: 'y', і: 'i', ї: 'i', й: 'y', к: 'k', л: 'l', м: 'm',
  н: 'n', о: 'o', п: 'p', р: 'r', с: 's', т: 't', у: 'u', ф: 'f', х: 'kh', ц: 'ts', ч: 'ch', ш: 'sh', щ: 'shch', ь: '', ю: 'yu', я: 'ya',
  ы: 'y', э: 'e', ъ: '', ё: 'yo', '\'': '', '’': '', 'ʼ': '', '`': '',
};
// русские формы популярных имён, которые по правилам не совпадут с украинской латиницей в данных
const RU_ALIAS = {
  александр: 'oleksandr', александра: 'oleksandra', елена: 'olena', наталья: 'natalia', наталия: 'natalia', татьяна: 'tetiana', юлия: 'yulia',
  мария: 'maria', дарья: 'daria', ольга: 'olha', ирина: 'iryna', сергей: 'serhii', андрей: 'andrii', дмитрий: 'dmytro', николай: 'mykola',
  владимир: 'volodymyr', игорь: 'ihor', юрий: 'yurii', василий: 'vasyl', павел: 'pavlo', артём: 'artem', артем: 'artem', максим: 'maksym',
  людмила: 'liudmyla', виктория: 'viktoria', галина: 'halyna', светлана: 'svitlana', екатерина: 'kateryna', оксана: 'oksana', анна: 'anna',
  богдан: 'bohdan', тарас: 'taras', роман: 'roman', иван: 'ivan', михаил: 'mykhailo', анатолий: 'anatolii', виталий: 'vitalii', евгений: 'yevhen',
  алексей: 'oleksii', олег: 'oleh', виктор: 'viktor', денис: 'denys', кирилл: 'kyrylo', вадим: 'vadym', леонид: 'leonid', степан: 'stepan',
  надежда: 'nadiia', вера: 'vira', любовь: 'liubov', валентина: 'valentyna', лариса: 'larysa', инна: 'inna', алла: 'alla',
  зинченко: 'zinchenko', мороз: 'moroz', мельник: 'melnyk', бойко: 'boyko', кравченко: 'kravchenko', гриценко: 'hrytsenko', полищук: 'polishchuk',
};

/** «Олена Мороз» -> «Olena Moroz». Регистр сохраняется только по первой букве слова. */
export function cyrToLat(s) {
  return String(s ?? '').split(/(\s+|-)/).map(w => {
    const low = w.toLowerCase();
    let out;
    if (Object.hasOwn(RU_ALIAS,low)) out = RU_ALIAS[low];
    else { out = ''; for (const ch of low) out += ch in C2L ? C2L[ch] : ch; }
    return w && w[0] !== low[0] && out ? out[0].toUpperCase() + out.slice(1) : out;
  }).join('');
}

/* ---------- латиница -> кириллица (украинская) ---------- */
const FIRST = {
  Olena: 'Олена', Iryna: 'Ірина', Natalia: 'Наталія', Oksana: 'Оксана', Kateryna: 'Катерина', Tetiana: 'Тетяна', Svitlana: 'Світлана', Yulia: 'Юлія',
  Anna: 'Анна', Maria: 'Марія', Daria: 'Дарія', Olha: 'Ольга', Viktoria: 'Вікторія', Halyna: 'Галина', Liudmyla: 'Людмила',
  Oleksandr: 'Олександр', Andrii: 'Андрій', Dmytro: 'Дмитро', Serhii: 'Сергій', Volodymyr: 'Володимир', Mykola: 'Микола', Ihor: 'Ігор',
  Maksym: 'Максим', Taras: 'Тарас', Bohdan: 'Богдан', Yurii: 'Юрій', Vasyl: 'Василь', Artem: 'Артем', Roman: 'Роман', Pavlo: 'Павло',
  Oleksandra: 'Олександра', Ivan: 'Іван', Mykhailo: 'Михайло', Oleh: 'Олег', Viktor: 'Віктор', Denys: 'Денис', Kyrylo: 'Кирило', Vadym: 'Вадим',
};
const SUR = {
  Shevchenko: 'Шевченко', Kovalenko: 'Коваленко', Bondarenko: 'Бондаренко', Tkachenko: 'Ткаченко', Kravchenko: 'Кравченко', Melnyk: 'Мельник',
  Boyko: 'Бойко', Moroz: 'Мороз', Lysenko: 'Лисенко', Savchenko: 'Савченко', Marchenko: 'Марченко', Petrenko: 'Петренко', Hrytsenko: 'Гриценко',
  Polishchuk: 'Поліщук', Kovalchuk: 'Ковальчук', Ponomarenko: 'Пономаренко', Rudenko: 'Руденко', Savchuk: 'Савчук', Klymenko: 'Клименко', Zinchenko: 'Зінченко',
};
const L2C_RULES = [
  ['shch', 'щ'], ['zh', 'ж'], ['kh', 'х'], ['ts', 'ц'], ['ch', 'ч'], ['sh', 'ш'], ['ie', 'є'], ['iu', 'ю'], ['ia', 'я'], ['yu', 'ю'], ['ya', 'я'], ['ye', 'є'], ['yi', 'ї'],
  ['a', 'а'], ['b', 'б'], ['c', 'к'], ['d', 'д'], ['e', 'е'], ['f', 'ф'], ['g', 'ґ'], ['h', 'г'], ['i', 'і'], ['j', 'й'], ['k', 'к'], ['l', 'л'], ['m', 'м'],
  ['n', 'н'], ['o', 'о'], ['p', 'п'], ['q', 'к'], ['r', 'р'], ['s', 'с'], ['t', 'т'], ['u', 'у'], ['v', 'в'], ['w', 'в'], ['x', 'кс'], ['y', 'и'], ['z', 'з'],
];
function latWord(w) {
  if (Object.hasOwn(FIRST,w)) return FIRST[w];
  if (Object.hasOwn(SUR,w)) return SUR[w];
  const low = w.toLowerCase(); let out = '';
  for (let i = 0; i < low.length;) {
    const r = L2C_RULES.find(([k]) => low.startsWith(k, i));
    if (r) { out += r[1]; i += r[0].length; } else { out += low[i]; i++; }
  }
  return out ? out[0].toUpperCase() + out.slice(1) : out;
}
/** «Olena Moroz» -> «Олена Мороз» (словарь самых частых имён + правила для остальных). */
export const latToCyr = s => String(s ?? '').split(/(\s+|-)/).map(w => (/^[A-Za-z]+$/.test(w) ? latWord(w) : w)).join('');

/* ---------- ключ сравнения ---------- */
/**
 * Приводит текст к «звуковому» ключу: кириллица -> латиница, затем сливаются близкие написания
 * (y/i/j, h/g/kh, w/v, ei/ey, удвоенные буквы). Melnyk = Melnik = Мельник.
 */
export function norm(s) {
  let t = hasCyr(s) ? cyrToLat(s) : String(s ?? '');
  t = t.toLowerCase().replace(/['’ʼ`]/g, '');
  t = t.replace(/shch|sch/g, 'sh').replace(/kh/g, 'h').replace(/ph/g, 'f').replace(/w/g, 'v').replace(/x/g, 'ks')
    .replace(/[yj]/g, 'i').replace(/h/g, 'g').replace(/ck/g, 'k');
  t = t.replace(/ei/g, 'i').replace(/(.)\1+/g, '$1');
  return t;
}

/** Содержится ли запрос в тексте — с учётом транслита (для простых полей поиска). */
export function textMatch(query, text) {
  const q = String(query ?? '').trim().toLowerCase();
  if (!q) return true;
  const t = String(text ?? '').toLowerCase();
  if (t.includes(q)) return true;
  const qn = norm(q), tn = norm(t);
  return qn.split(/\s+/).every(tok => tn.includes(tok));
}
