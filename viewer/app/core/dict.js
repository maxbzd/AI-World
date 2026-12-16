import { viewQuery } from './view.js';
// Словари: города, страны, районы, профессии, типы бизнеса, новости (русские названия).
import { esc, hueOf } from './util.js';

export const CITIES = [
  ['kyiv', 'Киев', 'UA', 'Kyiv'], ['lviv', 'Львов', 'UA', 'Lviv'], ['odesa', 'Одесса', 'UA', 'Odesa'], ['kharkiv', 'Харьков', 'UA', 'Kharkiv'], ['dnipro', 'Днепр', 'UA', 'Dnipro'],
  ['warsaw', 'Варшава', 'PL', 'Warsaw'], ['krakow', 'Краков', 'PL', 'Krakow'], ['berlin', 'Берлин', 'DE', 'Berlin'], ['munich', 'Мюнхен', 'DE', 'Munich'], ['prague', 'Прага', 'CZ', 'Prague'],
  ['london', 'Лондон', 'GB', 'London'], ['new_york', 'Нью-Йорк', 'US', 'New York'], ['san_francisco', 'Сан-Франциско', 'US', 'San Francisco'], ['toronto', 'Торонто', 'CA', 'Toronto'],
  ['istanbul', 'Стамбул', 'TR', 'Istanbul'], ['dubai', 'Дубай', 'AE', 'Dubai'], ['tbilisi', 'Тбилиси', 'GE', 'Tbilisi'], ['tel_aviv', 'Тель-Авив', 'IL', 'Tel Aviv'],
  ['barcelona', 'Барселона', 'ES', 'Barcelona'], ['rome', 'Рим', 'IT', 'Rome'], ['paris', 'Париж', 'FR', 'Paris'], ['amsterdam', 'Амстердам', 'NL', 'Amsterdam'],
  ['stockholm', 'Стокгольм', 'SE', 'Stockholm'], ['vilnius', 'Вильнюс', 'LT', 'Vilnius'], ['lisbon', 'Лиссабон', 'PT', 'Lisbon'], ['hurghada', 'Хургада', 'EG', 'Hurghada'],
  ['bangkok', 'Бангкок', 'TH', 'Bangkok'], ['tokyo', 'Токио', 'JP', 'Tokyo'], ['moscow', 'Москва', 'RU', 'Moscow'], ['minsk', 'Минск', 'BY', 'Minsk'],
  ['shanghai', 'Шанхай', 'CN', 'Shanghai'], ['mumbai', 'Мумбаи', 'IN', 'Mumbai'], ['lagos', 'Лагос', 'NG', 'Lagos'], ['sao_paulo', 'Сан-Паулу', 'BR', 'Sao Paulo'],
];
export const COUNTRIES = [
  ['UA', 'Украина', 'Ukraine'], ['PL', 'Польша', 'Poland'], ['DE', 'Германия', 'Germany'], ['CZ', 'Чехия', 'Czechia'], ['GB', 'Великобритания', 'United Kingdom'], ['US', 'США', 'United States'],
  ['CA', 'Канада', 'Canada'], ['TR', 'Турция', 'Turkey'], ['AE', 'ОАЭ', 'United Arab Emirates'], ['GE', 'Грузия', 'Georgia'], ['IL', 'Израиль', 'Israel'], ['ES', 'Испания', 'Spain'],
  ['IT', 'Италия', 'Italy'], ['FR', 'Франция', 'France'], ['NL', 'Нидерланды', 'Netherlands'], ['SE', 'Швеция', 'Sweden'], ['LT', 'Литва', 'Lithuania'], ['PT', 'Португалия', 'Portugal'],
  ['EG', 'Египет', 'Egypt'], ['TH', 'Таиланд', 'Thailand'], ['JP', 'Япония', 'Japan'], ['RU', 'Россия', 'Russia'], ['BY', 'Беларусь', 'Belarus'], ['CN', 'Китай', 'China'],
  ['IN', 'Индия', 'India'], ['NG', 'Нигерия', 'Nigeria'], ['BR', 'Бразилия', 'Brazil'],
];
export const DISTRICTS = [
  ['pecherskyi', 'Печерский'], ['shevchenkivskyi', 'Шевченковский'], ['podilskyi', 'Подольский'], ['holosiivskyi', 'Голосеевский'], ['solomianskyi', 'Соломенский'],
  ['obolonskyi', 'Оболонский'], ['dniprovskyi', 'Днепровский'], ['darnytskyi', 'Дарницкий'], ['sviatoshynskyi', 'Святошинский'], ['desnianskyi', 'Деснянский'],
];
export const LANGS = [['uk', 'украинский'], ['ru', 'русский'], ['en', 'английский'], ['de', 'немецкий'], ['pl', 'польский'], ['cs', 'чешский'], ['fr', 'французский'], ['es', 'испанский'], ['it', 'итальянский'], ['tr', 'турецкий'], ['ar', 'арабский'], ['he', 'иврит'], ['ka', 'грузинский'], ['nl', 'нидерландский'], ['sv', 'шведский'], ['lt', 'литовский'], ['pt', 'португальский'], ['ja', 'японский'], ['th', 'тайский'], ['zh', 'китайский'], ['hi', 'хинди'], ['be', 'белорусский']];

const mapOf = arr => new Map(arr.map(x => [x[0], x[1]]));
const CITY_RU = mapOf(CITIES), COUNTRY_RU = mapOf(COUNTRIES), DIST_RU = mapOf(DISTRICTS), LANG_RU = mapOf(LANGS);
const CITY_BY_EN = new Map(CITIES.map(c => [c[3], c[1]]));
DIST_RU.set('center', 'Центр');
export const cityName = c => CITY_RU.get(c) || CITY_BY_EN.get(c) || c || '—';
export const countryName = c => COUNTRY_RU.get(c) || c || '—';
export const distName = d => DIST_RU.get(d) || (d ? String(d).replace(/_/g, ' ').replace(/(^|\s)\S/g, c => c.toUpperCase()) : '—');
export const langName = c => LANG_RU.get(c) || c;

export const PROF = {
  software_developer: 'Разработчик ПО', it_support: 'ИТ-поддержка', engineer: 'Инженер', teacher: 'Учитель', university_lecturer: 'Преподаватель вуза',
  kindergarten_worker: 'Воспитатель', nurse: 'Медсестра', doctor: 'Врач', dentist: 'Стоматолог', pharmacist: 'Фармацевт', driver: 'Водитель', taxi_driver: 'Таксист',
  courier: 'Курьер', shop_assistant: 'Продавец', cashier: 'Кассир', waiter: 'Официант', cook: 'Повар', office_worker: 'Офисный работник', accountant: 'Бухгалтер',
  manager: 'Менеджер', sales_manager: 'Менеджер по продажам', marketer: 'Маркетолог', lawyer: 'Юрист', bank_clerk: 'Банковский служащий', civil_servant: 'Госслужащий',
  police_officer: 'Полицейский', military: 'Военный', builder: 'Строитель', repairman: 'Мастер по ремонту', factory_worker: 'Рабочий на заводе', security_guard: 'Охранник',
  cleaner: 'Уборщик', hairdresser_beauty: 'Парикмахер', artist_designer: 'Дизайнер', journalist: 'Журналист', entrepreneur: 'Предприниматель', freelancer: 'Фрилансер',
  farmer_agri: 'Фермер', student: 'Студент', unemployed: 'Безработный', pensioner: 'Пенсионер', employee: 'Наёмный сотрудник',
};
export const profName = p => (p == null || p === '' ? 'Без занятости' : PROF[p] || String(p).replace(/_/g, ' ').replace(/^./, c => c.toUpperCase()));
/** Занятие жителя: несовершеннолетние без работы — «Ребёнок» / «Школьник». */
export const profOf = (profession, age) => (age != null && age < 18 && !profession ? (age < 7 ? 'Ребёнок' : 'Школьник') : profName(profession));

export const ARCH = {
  local_service: ['Услуги', '#6fa8e0'], food_venue: ['Общепит', '#ee9a62'], retail_shop: ['Магазин', '#ee8aa8'], online_store: ['Интернет-магазин', '#b58ce6'],
  software_startup: ['ИТ-стартап', '#49c68f'], consulting: ['Консалтинг', '#62cfd6'], manufacturing: ['Производство', '#ee9a62'], real_estate: ['Недвижимость', '#e7b552'],
  education: ['Образование', '#6fa8e0'], agency: ['Агентство', '#ee8aa8'], creative_studio: ['Креативная студия', '#a9c46a'], other: ['Другое', '#8a93a6'],
  ai_lab: ['ИИ-лаборатория', '#49c68f'], hardware_maker: ['Железо', '#62cfd6'], biotech_lab: ['Биотех', '#a9c46a'], media_company: ['Медиа', '#ee8aa8'], bank_fintech: ['Финтех', '#e7b552'],
  game_studio: ['Игровая студия', '#b58ce6'], logistics: ['Логистика', '#6fa8e0'], agriculture: ['Агро', '#a9c46a'], construction: ['Строительство', '#ee9a62'], hospitality: ['Гостиничный бизнес', '#ee9a62'],
  clinic: ['Клиника', '#49c68f'], transport_service: ['Транспорт', '#6fa8e0'], energy_utility: ['Энергетика', '#e7b552'], wholesale_trade: ['Опт', '#8a93a6'], repair_workshop: ['Мастерская', '#6fa8e0'],
  entertainment_venue: ['Развлечения', '#b58ce6'], fitness_club: ['Фитнес', '#49c68f'], beauty_salon: ['Салон красоты', '#ee8aa8'], pharmacy: ['Аптека', '#49c68f'], telecom: ['Связь', '#62cfd6'],
};
// Русские названия типов бизнеса приходят с сервера (archetype_ru); словарь выше — запасной вариант.
let ARCH_SRV = {};
export function resetDictionary() {
  ARCH_SRV = {};
  photoReg.ver.clear();
  photoReg.byName.clear();
}
export const noteArch = list => { for (const x of list || []) if (x && x.archetype && x.archetype_ru) ARCH_SRV[x.archetype] = x.archetype_ru; };
export const archName = a => ARCH_SRV[a] || (ARCH[a] || [String(a || 'Другое').replace(/_/g, ' ')])[0];
/** Тип бизнеса для объекта с сервера: archetype_ru, если есть. */
export const archRu = o => o?.archetype_ru || archName(o?.archetype);
export const archColor = a => (ARCH[a] || [0, '#8a93a6'])[1];

export const LIFESTYLE = { budget: 'эконом', frugal: 'экономный', standard: 'стандарт', modest: 'скромный', comfortable: 'комфортный', premium: 'премиум', luxury: 'роскошный' };
export const TIER = { budget: 'эконом', standard: 'стандарт', premium: 'премиум' };
export const POSSESSION = { smartphone: 'смартфон', laptop: 'ноутбук', car: 'автомобиль', gym_membership_month: 'абонемент в зал', bicycle: 'велосипед', tv: 'телевизор' };
export const possName = c => POSSESSION[c] || String(c || '').replace(/_/g, ' ');

export const BODY = [['health', 'Здоровье', '#49c68f'], ['energy', 'Энергия', '#e7b552'], ['fitness', 'Форма', '#6fa8e0'], ['appearance', 'Внешность', '#b58ce6'], ['mood', 'Настроение', '#ee8aa8']];
export const TRAITS = [['openness', 'Открытость'], ['conscientiousness', 'Добросовестность'], ['extraversion', 'Экстраверсия'], ['agreeableness', 'Доброжелательность'], ['neuroticism', 'Нейротизм']];

/** вид новостей */
export const NEWS_KINDS = {
  company: { ru: 'Компании', c: '#e7b552' },
  invest: { ru: 'Инвестиции', c: '#49c68f' },
  move: { ru: 'Переезды', c: '#6fa8e0' },
  social: { ru: 'Соцсеть', c: '#ee8aa8' },
  legal: { ru: 'Право', c: '#b58ce6' },
  death: { ru: 'Утраты', c: '#8a93a6' },
  market: { ru: 'Рынок', c: '#62cfd6' },
  love: { ru: 'Любовь', c: '#e8688f' },
  family: { ru: 'Семья', c: '#ee9a62' },
  health: { ru: 'Здоровье', c: '#a9c46a' },
  crime: { ru: 'Закон', c: '#ef6a5e' },
  culture: { ru: 'Культура', c: '#7f8cf5' },
};

// Серверные новости называют страны и города по-английски — приводим к русскому.
const en2ru = new Map([...COUNTRIES.map(c => [c[2], c[1]]), ...CITIES.map(c => [c[3], c[1]])]);
const en2ruRe = new RegExp('(?<![A-Za-z])(' + [...en2ru.keys()].sort((a, b) => b.length - a.length).map(s => s.replace(/[.*+?^${}()|[\]\\]/g, '\\$&')).join('|') + ')(?![A-Za-z])', 'g');
export const ruify = s => String(s ?? '').replace(en2ruRe, m => en2ru.get(m) || m);

/** Фото жителей: id → версия файла (меняется при замене фото) и имя → id (по уникальным именам: аватары рисуются по имени). */
export const photoReg = { ver: new Map(), byName: new Map() };

/** Аватар: фото, если оно загружено, иначе инициалы на цветном градиенте. */
export const avatar = (name, size = 32, alive = true, showStatus = false) => {
  const p = String(name || '?').trim().split(/\s+/);
  const ini = ((p[0]?.[0] || '?') + (p.length > 1 ? p[p.length - 1][0] : '')).toUpperCase();
  const pid = photoReg.byName.get(name);
  const img = pid != null ? `;background-image:url('/api/photo/${pid}?v=${photoReg.ver.get(pid) || 0}&${viewQuery()}')` : '';
  return `<i class="avatar${alive ? '' : ' dead'}${pid != null ? ' photo' : ''}" style="--h:${hueOf(name)};--s:${size}px${img}">${esc(ini)}${showStatus ? '<b class="st"></b>' : ''}</i>`;
};

const ARCH_RE = new RegExp('\\b(' + Object.keys(ARCH).join('|') + ')\\b', 'g');
const BODY_REASONS = [[/the owner gave up under market pressure/gi, 'владелец сдался под давлением рынка'], [/ran out of money/gi, 'закончились деньги']];
/** Тексты новостей иногда содержат английские фразы и коды отраслей — приводим к русскому. */
export const ruBody = s => {
  let t = ruify(s).replace(ARCH_RE, m => archName(m).toLowerCase());
  for (const [re, r] of BODY_REASONS) t = t.replace(re, r);
  t = t.replace(/\s+start an? [^.]*$/i, '');
  return t.replace(/^./, c => c.toUpperCase());
};
