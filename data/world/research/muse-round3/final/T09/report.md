# T09. Эталоны реализма — отчёт

Всего строк: **8764** (квота: страны ≥3 200 + города ≥2 000 = ≥5 200). Со значением: **7407** (84.5%). found: 5221 (59.6%), derived: 1006, proxy: 1150, estimate: 30, not_found: 1357. Различных URL в данных: **1212**; в sources_log.csv: 1488. found без URL: 0; значений без URL: 0; дублей ключа (city,country,indicator_id,group,year): 0. Добивка пробелов: заменено 271 строк, добавлено 341.

Квота по строкам со значением выполнена по каждой единице: страны минимум 121 (Канада) при квоте 120; города минимум 65 (Львов/Одесса/Харьков/Днепр) при квоте 60. Имена стран/городов нормализованы к русским при слиянии.

## Страны (квота ≥120 строк со значением)

| Страна | Строк | Со значением | found | %found | not_found | Ср. confidence |
|---|---:|---:|---:|---:|---:|---:|
| Беларусь | 331 | 166 | 120 | 36.3% | 165 | 0.33 |
| Бразилия | 166 | 123 | 114 | 68.7% | 43 | 0.80 |
| Великобритания | 150 | 141 | 107 | 71.3% | 9 | 0.47 |
| Германия | 296 | 280 | 270 | 91.2% | 16 | 0.47 |
| Грузия | 194 | 153 | 147 | 75.8% | 41 | 0.39 |
| Египет | 194 | 165 | 160 | 82.5% | 29 | 0.41 |
| Израиль | 194 | 158 | 144 | 74.2% | 36 | 0.40 |
| Индия | 195 | 167 | 143 | 73.3% | 28 | 0.80 |
| Испания | 150 | 148 | 142 | 94.7% | 2 | 0.49 |
| Италия | 150 | 148 | 142 | 94.7% | 2 | 0.49 |
| Канада | 167 | 121 | 110 | 65.9% | 46 | 0.78 |
| Китай | 195 | 157 | 136 | 69.7% | 38 | 0.79 |
| Литва | 296 | 261 | 251 | 84.8% | 35 | 0.44 |
| Нигерия | 194 | 147 | 120 | 61.9% | 47 | 0.74 |
| Нидерланды | 150 | 148 | 142 | 94.7% | 2 | 0.49 |
| ОАЭ | 194 | 166 | 143 | 73.7% | 28 | 0.42 |
| Польша | 296 | 280 | 270 | 91.2% | 16 | 0.47 |
| Португалия | 150 | 148 | 142 | 94.7% | 2 | 0.49 |
| Россия | 194 | 172 | 146 | 75.3% | 22 | 0.82 |
| США | 196 | 157 | 116 | 59.2% | 39 | 0.81 |
| Таиланд | 198 | 167 | 146 | 73.7% | 31 | 0.81 |
| Турция | 194 | 173 | 161 | 83.0% | 21 | 0.43 |
| Украина | 321 | 167 | 108 | 33.6% | 154 | 0.35 |
| Франция | 150 | 147 | 141 | 94.0% | 3 | 0.49 |
| Чехия | 296 | 280 | 270 | 91.2% | 16 | 0.47 |
| Швеция | 150 | 148 | 142 | 94.7% | 2 | 0.49 |
| Япония | 164 | 128 | 111 | 67.7% | 36 | 0.75 |

## Города (квота ≥60 строк со значением)

| Город | Строк | Со значением | found | %found | city+region | not_found | Ср. confidence |
|---|---:|---:|---:|---:|---:|---:|---:|
| Амстердам | 85 | 66 | 33 | 38.8% | 58 (68.2%) | 19 | 0.67 |
| Бангкок | 72 | 71 | 21 | 29.2% | 44 (61.1%) | 1 | 0.65 |
| Барселона | 85 | 80 | 40 | 47.1% | 58 (68.2%) | 5 | 0.77 |
| Берлин | 181 | 167 | 116 | 64.1% | 133 (73.5%) | 14 | 0.74 |
| Варшава | 129 | 107 | 56 | 43.4% | 81 (62.8%) | 22 | 0.59 |
| Вильнюс | 85 | 78 | 36 | 42.4% | 58 (68.2%) | 7 | 0.75 |
| Днепр | 105 | 65 | 28 | 26.7% | 77 (73.3%) | 40 | 0.62 |
| Дубай | 94 | 67 | 16 | 17.0% | 63 (67.0%) | 27 | 0.38 |
| Киев | 99 | 72 | 24 | 24.2% | 67 (67.7%) | 27 | 0.50 |
| Краков | 85 | 78 | 34 | 40.0% | 56 (65.9%) | 7 | 0.74 |
| Лагос | 84 | 76 | 21 | 25.0% | 56 (66.7%) | 8 | 0.64 |
| Лиссабон | 135 | 113 | 61 | 45.2% | 86 (63.7%) | 22 | 0.65 |
| Лондон | 133 | 114 | 74 | 55.6% | 96 (72.2%) | 19 | 0.60 |
| Львов | 105 | 65 | 28 | 26.7% | 77 (73.3%) | 40 | 0.62 |
| Минск | 72 | 71 | 21 | 29.2% | 44 (61.1%) | 1 | 0.65 |
| Москва | 72 | 71 | 22 | 30.6% | 44 (61.1%) | 1 | 0.65 |
| Мумбаи | 72 | 70 | 22 | 30.6% | 44 (61.1%) | 2 | 0.65 |
| Мюнхен | 85 | 73 | 37 | 43.5% | 58 (68.2%) | 12 | 0.72 |
| Нью-Йорк | 187 | 168 | 7 | 3.7% | 158 (84.5%) | 19 | 0.68 |
| Одесса | 105 | 65 | 28 | 26.7% | 77 (73.3%) | 40 | 0.62 |
| Париж | 85 | 79 | 37 | 43.5% | 58 (68.2%) | 6 | 0.76 |
| Прага | 85 | 79 | 35 | 41.2% | 56 (65.9%) | 6 | 0.74 |
| Рим | 85 | 80 | 38 | 44.7% | 56 (65.9%) | 5 | 0.76 |
| Сан-Паулу | 72 | 71 | 23 | 31.9% | 44 (61.1%) | 1 | 0.66 |
| Сан-Франциско | 72 | 69 | 24 | 33.3% | 44 (61.1%) | 3 | 0.65 |
| Стамбул | 72 | 71 | 20 | 27.8% | 44 (61.1%) | 1 | 0.65 |
| Стокгольм | 85 | 77 | 35 | 41.2% | 58 (68.2%) | 8 | 0.74 |
| Тбилиси | 72 | 71 | 21 | 29.2% | 44 (61.1%) | 1 | 0.65 |
| Тель-Авив | 72 | 69 | 20 | 27.8% | 44 (61.1%) | 3 | 0.64 |
| Токио | 135 | 112 | 17 | 12.6% | 104 (77.0%) | 23 | 0.56 |
| Торонто | 72 | 70 | 22 | 30.6% | 44 (61.1%) | 2 | 0.65 |
| Харьков | 105 | 65 | 28 | 26.7% | 77 (73.3%) | 40 | 0.62 |
| Хургада | 85 | 71 | 12 | 14.1% | 53 (62.4%) | 14 | 0.64 |
| Шанхай | 72 | 70 | 20 | 27.8% | 44 (61.1%) | 2 | 0.65 |

## Блоки (как названы в шардах; номенклатура блоков между шардами не унифицирована)

- labour: 1524
- demography: 777
- income_distribution: 552
- housing: 526
- business: 478
- income: 424
- expenditure: 418
- wealth: 404
- poverty: 358
- migration: 335
- labor: 267
- education: 244
- consumption: 239
- household: 228
- transport: 228
- companies: 162
- income_poverty: 160
- housing_households: 152
- household_finance: 144
- housing_index: 117
- population_households: 110
- living: 107
- sector: 104
- context: 95
- debt_savings: 92
- consumption_coicop: 81
- migration_citizenship: 74
- housing_market: 72
- expenditure_coicop: 60
- savings_debt: 33
- housing_prices: 32
- finance: 31
- demographics: 30
- housing_transport: 18
- labor_education: 18
- living_conditions: 18
- households: 15
- cars: 15
- financial_inclusion: 9
- prices: 5
- homelessness: 5
- labor_race: 3

## Годы

- 2019: 7221
- 2018: 370
- (пусто, not_found): 355
- 2015: 222
- 2020: 180
- 2017: 164
- 2016: 109
- 2021: 37
- 2022: 33
- 2011: 31
- 2023: 16
- 2012: 6

## Самопроверка
Случайная выборка 200 строк со значением (seed 42, ~2,7% строк со значением; полная 5%-перепроверка значений вручную не проводилась):
HTTP 200 у 144/200 URL (остальные: 45 URLError — в основном длинные API-URL/блокировки при повторном запросе из песочницы,
5 timeout, 4×403, 1×400, 1×406); буквальное вхождение строки значения в тело ответа — 86/144
(derived/proxy/округлённые значения и JSON-форматирование API буквального совпадения не дают, поэтому это нижняя оценка, а не доля ошибок).
Скрипт: spotcheck.py. Структурные проверки (дубли, found без URL, estimate confidence>0.3, not_found со значением) — все чистые.

## Невыполненное и слабые места (честно)
- Украина/Беларусь: по ~155–165 not_found — Eurostat их не покрывает; добивка из Укрстата/Белстата закрыла COICOP, децили, домохозяйства, но не tenure/overcrowding, HPI/индекс аренды, бизнес-демографию, долг домохозяйств, возраст выхода из родительского дома. Часть значений ежегодников взята через browser text fetch (прямые сайты недоступны из песочницы), помечено в source_name/note.
- Индекс аренды 2015–2019: есть в основном для ЕС (HICP CP041) и США; для большинства не-ЕС стран и городов — not_found.
- Бизнес-демография (смерти/выживаемость компаний, SME-доли): полная только в ЕС (Eurostat bd_*); вне ЕС — регистрации/плотность новых фирм (WDI), остальное not_found.
- Возраст выхода из родительского дома: надёжно только ЕС (Eurostat); вне ЕС преимущественно not_found/proxy доли живущих с родителями.
- Бездомные: определения несопоставимы между странами (OECD HC3.1, PIT-счёты, rough sleeping); для многих стран/городов not_found, часть — estimate.
- Богатство по децилям/top1/top10: Credit Suisse Databook 2019 даёт полные таблицы только для selected countries; для остальных — mean/median/Gini и распределение по диапазонам.
- COICOP вне ЕС: частично веса CPI вместо обследования бюджетов (Индия, Таиланд, Израиль, ОАЭ-Абу-Даби) — помечено proxy; Россия — структура 2022 года с честным year.
- Города c3 (Сан-Франциско…Сан-Паулу): много derived (доли из официальных числителей) и country-proxy (COICOP + WDI); found-доля низкая при высокой заполненности. Хургада/Лагос после добивки: estimate осталось 6 и 9 соответственно.
- Киев и украинские города: городские ряды частично областные (scope=region); возрастная структура, foreign-born, модальный сплит, городской Джини — not_found/proxy.
- Лондон: Eurostat urban заканчивается 2018 годом. Токио: перепись 2020/обследования 2017–2018, scope=region. Дубай: scope=region (эмират), часть через вторичные публикации DSC.
- Бедность $: текущий винтаж World Bank — $3.00/$4.20/$8.30 (2021 PPP) вместо $2.15/$3.65/$6.85 (2017 PPP); переименовано в indicator_name/note.
- Денежные значения соседних лет: в части шардов value_2019 пересчитан по CPI/HICP с методом в note, в части оставлен пустым с пояснением (не пересчитывался молча); доли/индексы без механического пересчёта.
- Confidence: шарды g2/g1 ставили 0.5 всем агрегатам Eurostat/WB/OECD; g3–g5 и города — дифференцированно до 0.8–1.0. Межшардовая шкала не полностью едина.

## 30 самых сомнительных значений
Отобраны программно: наименьший confidence среди строк со значением, затем самый ранний год (estimate и старые ряды).

| Единица | indicator_id | Значение | Год | Статус | Conf. | Источник |
|---|---|---:|---:|---|---:|---|
| ОАЭ | household_size | 5.1 persons per household | 2009 | found | 0.3 | UAE Ministry of Economy HIES via Emirates247 |
| ОАЭ | national_households_share | 19.1 % of households | 2009 | found | 0.3 | UAE Ministry of Economy HIES via Emirates247 |
| Китай | homeless_per_10000 | 19.2 per_10000 | 2011 | estimate | 0.3 | National/OECD estimates via compilation |
| Китай | homeless_population | 2579000 persons | 2011 | estimate | 0.3 | National/OECD estimates via compilation |
| Индия | homeless_per_10000 | 12.6 per_10000 | 2011 | estimate | 0.3 | National/OECD estimates via compilation |
| Индия | homeless_population | 1770000 persons | 2011 | estimate | 0.3 | National/OECD estimates via compilation |
| Египет | coicop05_share | 4.1 % of household consumption/CPI weight | 2015 | found | 0.3 | CAPMAS HIECS 2015 via Ahram |
| Египет | coicop07_share | 6.3 % of household consumption/CPI weight | 2015 | found | 0.3 | CAPMAS HIECS 2015 via Ahram |
| Египет | coicop08_share | 2.5 % of household consumption/CPI weight | 2015 | found | 0.3 | CAPMAS HIECS 2015 via Ahram |
| Египет | coicop09_share | 2.1 % of household consumption/CPI weight | 2015 | found | 0.3 | CAPMAS HIECS 2015 via Ahram |
| Египет | coicop11_share | 4.0 % of household consumption/CPI weight | 2015 | found | 0.3 | CAPMAS HIECS 2015 via Ahram |
| Египет | coicop12_share | 3.9 % of household consumption/CPI weight | 2015 | found | 0.3 | CAPMAS HIECS 2015 via Ahram |
| Грузия | motor_vehicles_per_1000 | 280.59 per 1000 people | 2015 | found | 0.3 | OICA via countryeconomy |
| Киев | new_business_density_country | 1.64611 value | 2017 | proxy | 0.3 | World Bank WDI (country) |
| Киев | new_business_registrations_country | 51349 value | 2017 | proxy | 0.3 | World Bank WDI (country) |
| Лондон | poverty_national_country | 18.6 % | 2017 | proxy | 0.3 | World Bank WDI (country) |
| Израиль | coicop01_share | 17.5 % of household consumption/CPI weight | 2018 | proxy | 0.3 | CBS CPI basket update via Reuters/Business Standard |
| Израиль | coicop04_share | 24.1 % of household consumption/CPI weight | 2018 | proxy | 0.3 | CBS CPI basket update via Reuters/Business Standard |
| Израиль | coicop07_share | 20.3 % of household consumption/CPI weight | 2018 | proxy | 0.3 | CBS CPI basket update via Reuters/Business Standard |
| Египет | coicop01_share | 37.1 % of household consumption/CPI weight | 2018 | found | 0.3 | CAPMAS HIECS 2017/18 via Daily News Egypt |
| Египет | coicop04_share | 18.6 % of household consumption/CPI weight | 2018 | found | 0.3 | CAPMAS HIECS 2017/18 via Daily News Egypt |
| Египет | coicop06_share | 9.9 % of household consumption/CPI weight | 2018 | found | 0.3 | CAPMAS HIECS 2017/18 via Daily News Egypt |
| Египет | coicop10_share | 4.5 % of household consumption/CPI weight | 2018 | found | 0.3 | CAPMAS HIECS 2017/18 via Daily News Egypt |
| Израиль | living_with_parents_share | 50.0 % | 2018 | found | 0.3 | CBS via Globes |
| Дубай | gini_country | 26.4 value | 2018 | proxy | 0.3 | World Bank WDI (country) |
| Дубай | income_share_d10_country | 20.5 % | 2018 | proxy | 0.3 | World Bank WDI (country) |
| Дубай | income_share_d1_country | 2.8 % | 2018 | proxy | 0.3 | World Bank WDI (country) |
| Дубай | income_share_q1_country | 8.2 % | 2018 | proxy | 0.3 | World Bank WDI (country) |
| Дубай | income_share_q2_country | 14.8 % | 2018 | proxy | 0.3 | World Bank WDI (country) |
| Дубай | income_share_q3_country | 18.9 % | 2018 | proxy | 0.3 | World Bank WDI (country) |

## Файлы
- data.csv — слитые данные (8 базовых шардов + 3 добивки, замены not_found/estimate).
- plan.md, sources_log.csv (объединение логов шардов, дедуп по URL), report.md (этот файл).
- shards/ — исходные шарды и их sources; merge_check.py, final_merge.py, make_report.py, spotcheck.py, stats.json — воспроизводимая сборка и проверки.

## Волна 4: самопроверка

Метод: стратифицированная случайная выборка valued-строк по страна × статус (пропорционально, seed 20261222 = 20261213+9), 370 строк = 5,0% от 7 407 valued; все 27 стран (10–26 строк на страну), статусы: found 259, proxy 59, derived 51, estimate 1. Каждый из 249 различных URL открыт один раз последовательно (кэш по URL, пауза ≥1,2 с на домен, при 429/5xx/таймауте — одна отложенная повторная попытка, максимум 2); для части недоступных/JS-страниц вторая попытка — browser.open. Сверка значения: World Bank/Eurostat — структурно (страна/geo + год + ячейка), WB csv-zip и PIP — по полям, Census API — пересчёт долей из переменных, derived/proxy — база и арифметика из note, HTML/PDF — токен значения с контекстом; сомнительные совпадения и все не-confirmed пересмотрены вручную по сниппетам (shards/audit_manual.csv). Полный лог: audit_log.csv; скрипт: shards/audit_wave4.py; бэкап до аудита: shards/backup_pre_audit/.

| Вердикт | Строк | % выборки |
|---|---:|---:|
| confirmed | 316 | 85,4% |
| plausible_not_seen | 43 | 11,6% |
| contradicted | 2 | 0,5% |
| inaccessible | 9 | 2,4% |

**Подтверждено 316 из 361 проверяемых (не inaccessible) = 87,5%; из решительных (confirmed+contradicted) 316/318 = 99,4%.** По статусам confirmed: found 243/259, proxy 47/59, derived 26/51, estimate 0/1. Недоступное подтверждённым не считалось.

Contradicted и исправления (2 sampled, системная ошибка): Токио age_share_20-24 2020 = 2,88733 и age_share_5--9 = 1,92227 — знаменатель дважды считал население (Total+Male+Female). По тому же Tokyo census CSV пересчитана вся серия age_share 2020 (23 строки, пометка audit wave4 в note): напр. 20–24 → 5,68655, 5–9 → 3,78587, 0–14 → 11,1538, 15–64 → 63,67064, 65+ → 22,12352. Других contradicted нет; первоначальные автоматические «contradicted» по derived-отношениям WB/Eurostat при ручной проверке оказались верными преобразованиями базы.

Plausible_not_seen (43): значение на переоткрытой странице не увидено, но и не опровергнуто. Главные причины: городские шарды с общим URL главной/профиля и округлёнными значениями (citypopulation.de 11, Census Reporter SF — текущий профиль вместо 2019 — 6, geostat/tjj.sh.gov.cn главные — по 3, Toronto PDF 4), UNHCR API отдаёт только первую страницу из 100 записей, сумму по всем страницам с одного URL не воспроизвести (4), derived без полной базы в одном ответе (Eurostat Прага/Амстердам, Дубай). Это слабое место трека: такие строки формально found/derived/proxy, но по cited URL не верифицируются — кандидаты на понижение confidence или замену источника при следующей добивке.

Inaccessible (9): ukrstat.gov.ua — 5 строк (таймаут ×2 попытки, в т.ч. yearbook PDF), FRED csv — 1 (таймаут ×2), belstat через proxy-воркер — 1 (таймаут ×2), data.tuik.gov.tr — 2 (JS, текста нет и через browser.open). HTTP 429 в этой волне не встретился.
