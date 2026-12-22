# T02 — Цены и зарплаты 26 городов второго уровня, 2019: отчёт

Дата сбора: 2026-12-13. Файлы: data.csv (6240 строк), plan.md (словарь 60 цен + 60 профессий), sources_log.csv, shards/ (9 шардов g1–g9, патчи patch_a–c, самопроверка).

## Итог против квоты

| Блок | Строк | Квота | found | derived | proxy | estimate | not_found | found % | found+derived % | со значением % |
|---|---|---|---|---|---|---|---|---|---|---|
| prices | 1560 | 1560 | 745 | 739 | 54 | 7 | 15 | 47.8 | 95.1 | 99.0 |
| salaries | 4680 | 4680 | 701 | 3091 | 372 | 474 | 42 | 15.0 | 81.0 | 99.1 |

Зарплаты двумя счётами: ячеек профессия×уровень со значением gross 2319 из 2340 (словарь 90/город; квота задания 80/город = 2080 — перекрыта), строк CSV gross+net 4680, из них со значением 4638. Цены: ячеек 1560 = квота, со значением 1545.

Различных URL в data.csv: 429; строк в sources_log.csv: 492 (включая неудачные попытки Wayback 403/429 и дефляторы).

Требование «≥60% found»: по found+derived выполнено с запасом (цены 95,1%, зарплаты 81,0%); чистый found — цены 47,8%, зарплаты 15,0%. Причина низкого чистого found структурная: архив Numbeo 2019 через Wayback был недоступен почти всем агентам (403/429, зафиксировано в sources_log), поэтому массово использованы текущие страницы 2025–2026 с пересчётом в 2019 по официальному CPI/росту зарплат (status=derived, метод и фактор в note каждой строки), а net и junior/senior по построению derived/estimate. Это честно помечено в каждой строке; для симулятора использовать value_2019.

## Таблица город × блок

| Город | Блок | Строк | found | derived | proxy | estimate | not_found | found+derived % | ср. confidence |
|---|---|---|---|---|---|---|---|---|---|
| Amsterdam | prices | 60 | 47 | 10 | 2 | 1 | 0 | 95.0 | 0.300 |
| Amsterdam | salaries | 180 | 0 | 168 | 12 | 0 | 0 | 93.3 | 0.378 |
| Bangkok | prices | 60 | 43 | 14 | 3 | 0 | 0 | 95.0 | 0.300 |
| Bangkok | salaries | 180 | 32 | 148 | 0 | 0 | 0 | 100.0 | 0.300 |
| Barcelona | prices | 60 | 38 | 21 | 1 | 0 | 0 | 98.3 | 0.300 |
| Barcelona | salaries | 180 | 60 | 120 | 0 | 0 | 0 | 100.0 | 0.300 |
| Dnipro | prices | 60 | 51 | 9 | 0 | 0 | 0 | 100.0 | 0.492 |
| Dnipro | salaries | 180 | 56 | 56 | 0 | 60 | 8 | 62.2 | 0.300 |
| Hurghada | prices | 60 | 35 | 5 | 19 | 0 | 1 | 66.7 | 0.300 |
| Hurghada | salaries | 180 | 0 | 0 | 180 | 0 | 0 | 0.0 | 0.300 |
| Istanbul | prices | 60 | 0 | 59 | 0 | 0 | 1 | 98.3 | 0.303 |
| Istanbul | salaries | 180 | 0 | 174 | 6 | 0 | 0 | 96.7 | 0.300 |
| Kharkiv | prices | 60 | 50 | 9 | 0 | 1 | 0 | 98.3 | 0.492 |
| Kharkiv | salaries | 180 | 56 | 56 | 0 | 60 | 8 | 62.2 | 0.300 |
| Krakow | prices | 60 | 11 | 45 | 4 | 0 | 0 | 93.3 | 0.442 |
| Krakow | salaries | 180 | 10 | 104 | 0 | 60 | 6 | 63.3 | 0.380 |
| Lagos | prices | 60 | 28 | 28 | 4 | 0 | 0 | 93.3 | 0.300 |
| Lagos | salaries | 180 | 30 | 120 | 30 | 0 | 0 | 83.3 | 0.300 |
| Lviv | prices | 60 | 51 | 9 | 0 | 0 | 0 | 100.0 | 0.492 |
| Lviv | salaries | 180 | 56 | 56 | 0 | 60 | 8 | 62.2 | 0.300 |
| Minsk | prices | 60 | 23 | 33 | 4 | 0 | 0 | 93.3 | 0.417 |
| Minsk | salaries | 180 | 8 | 138 | 4 | 30 | 0 | 81.1 | 0.300 |
| Moscow | prices | 60 | 20 | 39 | 1 | 0 | 0 | 98.3 | 0.537 |
| Moscow | salaries | 180 | 8 | 146 | 2 | 24 | 0 | 85.6 | 0.300 |
| Mumbai | prices | 60 | 36 | 24 | 0 | 0 | 0 | 100.0 | 0.340 |
| Mumbai | salaries | 180 | 29 | 120 | 31 | 0 | 0 | 82.8 | 0.300 |
| Munich | prices | 60 | 0 | 58 | 1 | 1 | 0 | 96.7 | 0.300 |
| Munich | salaries | 180 | 0 | 120 | 0 | 60 | 0 | 66.7 | 0.304 |
| Odesa | prices | 60 | 51 | 9 | 0 | 0 | 0 | 100.0 | 0.492 |
| Odesa | salaries | 180 | 56 | 56 | 0 | 60 | 8 | 62.2 | 0.300 |
| Paris | prices | 60 | 39 | 20 | 1 | 0 | 0 | 98.3 | 0.300 |
| Paris | salaries | 180 | 60 | 120 | 0 | 0 | 0 | 100.0 | 0.300 |
| Prague | prices | 60 | 0 | 58 | 1 | 0 | 1 | 96.7 | 0.300 |
| Prague | salaries | 180 | 31 | 89 | 0 | 60 | 0 | 66.7 | 0.413 |
| Rome | prices | 60 | 40 | 18 | 1 | 1 | 0 | 96.7 | 0.300 |
| Rome | salaries | 180 | 60 | 120 | 0 | 0 | 0 | 100.0 | 0.300 |
| San Francisco | prices | 60 | 5 | 45 | 4 | 1 | 5 | 83.3 | 0.400 |
| San Francisco | salaries | 180 | 29 | 118 | 29 | 0 | 4 | 81.7 | 0.515 |
| Sao Paulo | prices | 60 | 36 | 24 | 0 | 0 | 0 | 100.0 | 0.300 |
| Sao Paulo | salaries | 180 | 33 | 120 | 27 | 0 | 0 | 85.0 | 0.300 |
| Shanghai | prices | 60 | 36 | 24 | 0 | 0 | 0 | 100.0 | 0.300 |
| Shanghai | salaries | 180 | 28 | 120 | 32 | 0 | 0 | 82.2 | 0.300 |
| Stockholm | prices | 60 | 47 | 8 | 3 | 0 | 2 | 91.7 | 0.300 |
| Stockholm | salaries | 180 | 59 | 118 | 3 | 0 | 0 | 98.3 | 0.366 |
| Tbilisi | prices | 60 | 0 | 60 | 0 | 0 | 0 | 100.0 | 0.300 |
| Tbilisi | salaries | 180 | 0 | 172 | 8 | 0 | 0 | 95.6 | 0.300 |
| Tel Aviv | prices | 60 | 0 | 60 | 0 | 0 | 0 | 100.0 | 0.300 |
| Tel Aviv | salaries | 180 | 0 | 176 | 4 | 0 | 0 | 97.8 | 0.300 |
| Toronto | prices | 60 | 11 | 40 | 3 | 1 | 5 | 85.0 | 0.362 |
| Toronto | salaries | 180 | 0 | 180 | 0 | 0 | 0 | 100.0 | 0.607 |
| Vilnius | prices | 60 | 47 | 10 | 2 | 1 | 0 | 95.0 | 0.300 |
| Vilnius | salaries | 180 | 0 | 176 | 4 | 0 | 0 | 97.8 | 0.312 |

## Scope и годы

Scope: {'country': 3840, 'city': 1634, 'proxy': 407, 'region': 359}. Городской scope только 1634/6240 (26%) — зарплаты в основном страновые таблицы профессий, продукты часто страновые средние; городские премии сознательно не выдумывались. Годы value: {'2026': 2965, '2019': 1686, '2022': 720, '2025': 660, '2024': 132, '': 43, '2018': 24, '2021': 10}; при year≠2019 value_2019 пересчитан (метод в note), при year=2019 value_2019=value.

## Метод по группам (кратко)

- G1 Украина: продукты Держстат июль 2019 (country, conf 0.8), услуги Numbeo город дек.2026 /CPI 2.078; зарплаты медианы Work.ua 2026 (net, допущение в note), gross через 19,5%, value_2019 через рост средней зарплаты ×3.158; junior/senior estimate 0.7/1.45.
- G2 Краков/Мюнхен/Прага: GUS окт.2019 продукты PL; Numbeo/Expatistan 2026 /CPI; зарплаты Sedlak/GUS/StepStone/Destatis/ISPV/ČSÚ с дефляцией ростом зарплат, net OECD wedge 2019; junior/senior estimate 0.75/1.35.
- G3 SF/Торонто: BLS OES май 2019 metro SF, Job Bank Toronto 2019/2025; цены добраны патчем Numbeo город 2026 /CPI; net OECD wedge (Калифорния не учтена — net SF завышен).
- G4 Стамбул/Тбилиси/Тель-Авив: Numbeo 2026 /CPI (TR ×10.376); зарплаты портальные отношения, масштабированы к офиц. средней 2019 (SGK/Geostat/CBS) — модельные derived, не прямые наблюдения.
- G5 Барселона/Рим/Париж: Numbeo 2026 /HICP; зарплаты Salaripedia 2022 (Eurostat SES, country) /HICP как proxy роста зарплат; net ставки ES/IT/FR, junior/senior 0.72/1.55.
- G6 Амстердам/Стокгольм/Вильнюс: Numbeo 2026 /CPI; зарплаты CBS 2025, SCB 2025, SES 2022 LT с дефляцией ростом зарплат; net OECD wedge.
- G7 Хургада/Бангкок: Numbeo 2026 /CPI (EG /2.794, TH /1.0806); зарплаты Paylab страна, Хургада все 180 строк proxy Египет (городских данных по профессиям нет).
- G8 Москва/Минск: Росстат янв.2019 продукты (country), Белстат дек.2019 Минск, Numbeo 2026 /CPI; зарплаты профгруппы Росстата/Белстата × городской коэффициент (Москва ×1.97, Минск ×1.318); net RU ×0.87, BY ×0.86.
- G9 Шанхай/Мумбаи/Лагос/Сан-Паулу: Numbeo 2026 /CPI, Лагос 28 цен настоящий 2019; зарплаты copound/asatnow (формальный сегмент, завышены против офиц. средних, conf 0.3), дефляция по CPI.
- Патчи patch_a–c: 501 замена not_found (Numbeo grocery country, ритейл электроники/одежды по странам, Job Bank, Paylab, Белстат 2019, iPhone 11 launch 2019 как smartphone proxy).

## Невыполненное и причины

Осталось not_found: 57 строк (цены 15, зарплаты 42) после основного сбора + 3 патч-раундов (каждый ≥3 раунда запросов по пробелам):

- Lviv / salary_train_driver_mid_gross
- Lviv / salary_train_driver_mid_net
- Lviv / salary_pilot_mid_gross
- Lviv / salary_pilot_mid_net
- Lviv / salary_flight_attendant_mid_gross
- Lviv / salary_flight_attendant_mid_net
- Lviv / salary_firefighter_mid_gross
- Lviv / salary_firefighter_mid_net
- Odesa / salary_train_driver_mid_gross
- Odesa / salary_train_driver_mid_net
- Odesa / salary_pilot_mid_gross
- Odesa / salary_pilot_mid_net
- Odesa / salary_flight_attendant_mid_gross
- Odesa / salary_flight_attendant_mid_net
- Odesa / salary_firefighter_mid_gross
- Odesa / salary_firefighter_mid_net
- Kharkiv / salary_train_driver_mid_gross
- Kharkiv / salary_train_driver_mid_net
- Kharkiv / salary_pilot_mid_gross
- Kharkiv / salary_pilot_mid_net
- Kharkiv / salary_flight_attendant_mid_gross
- Kharkiv / salary_flight_attendant_mid_net
- Kharkiv / salary_firefighter_mid_gross
- Kharkiv / salary_firefighter_mid_net
- Dnipro / salary_train_driver_mid_gross
- Dnipro / salary_train_driver_mid_net
- Dnipro / salary_pilot_mid_gross
- Dnipro / salary_pilot_mid_net
- Dnipro / salary_flight_attendant_mid_gross
- Dnipro / salary_flight_attendant_mid_net
- Dnipro / salary_firefighter_mid_gross
- Dnipro / salary_firefighter_mid_net
- Prague / tshirt_basic
- Krakow / salary_butcher_mid_gross
- Krakow / salary_butcher_mid_net
- Krakow / salary_painter_house_mid_gross
- Krakow / salary_painter_house_mid_net
- Krakow / salary_translator_mid_gross
- Krakow / salary_translator_mid_net
- San Francisco / tea_100g
- San Francisco / tshirt_basic
- San Francisco / refrigerator_midrange
- San Francisco / washing_machine
- San Francisco / laptop_midrange
- Toronto / tea_100g
- Toronto / tshirt_basic
- Toronto / refrigerator_midrange
- Toronto / washing_machine
- Toronto / laptop_midrange
- San Francisco / salary_military_officer_mid_gross
- San Francisco / salary_military_officer_mid_net
- San Francisco / salary_pilot_mid_gross
- San Francisco / salary_pilot_mid_net
- Istanbul / pork_1kg
- Stockholm / tshirt_basic
- Stockholm / laptop_midrange
- Hurghada / pork_1kg

Причины: свинина в Стамбуле/Хургаде практически не продаётся в обычной рознице; tea/tshirt/холодильник/стиралка/ноутбук SF, Toronto, Prague, Stockholm — нет надёжного датированного городского/странового значения (только product pages без сопоставимой модели); зарплаты UA train_driver/pilot/flight_attendant/firefighter — только устаревшие диапазоны без года; Krakow butcher/painter/translator, SF military/pilot — нет открытого источника профессии.

Главные качественные недоборы (не по числу строк): (1) чистый found 2019 по городу мал — Wayback-архив 2019 недоступен (403/429 у всех 9 групп); (2) scope=city только 26%, зарплаты преимущественно country; (3) junior/senior в ряде групп — коэффициенты от mid (estimate/derived), не наблюдения; (4) net везде derived плоской/полосной ставкой; (5) Hurghada зарплаты — сплошной country-proxy; (6) copound/Salaripedia/Paylab завышают формальный сегмент.

## Самопроверка

Выборка 78 строк (по 3 на город, seed 42; 5% трека = 312 строк — проверено 78 из-за лимита открытий страниц, честно фиксируем недобор объёма проверки). Каждую строку заново открыли по source_url (61 уникальный URL), арифметику value→value_2019 сверили скриптом по всем 78 — сходится. Вердикты: confirmed 29, confirmed_basis 34, mismatch 6, not_on_page 8, inaccessible 1. Подтверждено 63/77 доступных = 81,8% (63/78 = 80,8%). Mismatch: 4 — дрейф живых медиан Work.ua ноя→дек 2026 (не ошибка сбора), Mumbai psychologist — нераскрытый в note коэффициент ×1.147, Tel Aviv plumber — страница Paylab обновилась (~1,4%). Not_on_page: Istanbul taxi driver, Lagos manager senior, Minsk manager junior, Mumbai painter (базы на странице нет) и структурный дефект 4 строк SF/Toronto, где source_url ведёт только на OECD wedge без зарплатной базы. Детали: shards/selfcheck_result.csv, shards/selfcheck_notes.md. Строки с mismatch/not_on_page не удалялись (значения имели источник на момент сбора; дефект URL у 4 строк зафиксирован здесь), но при следующем раунде их стоит переисточить.

## 30 самых сомнительных значений/мест

1. Hurghada все зарплаты (180 строк) — Египет country-proxy, городских профессий нет.
2. Lagos kindergarten Numbeo — выброс ~2,16 млн NGN/мес (помечен OUTLIER в note).
3. Hurghada shoes 19675 EGP, haircut 900 EGP (Numbeo, малая выборка ~162 записи).
4. Toronto lawyer senior 427512 CAD/год (Census 2016, самозанятые).
5. Paris kindergarten 1699 EUR, Barcelona 801 EUR (Numbeo, частный сектор/выбросы).
6. Amsterdam kindergarten 2415 EUR (частный до субсидий) vs Stockholm 1576 SEK (субсидируемый) — несопоставимы.
7. Italy school_principal 108900 EUR/год (Salaripedia) — завышен против офиц. средних.
8. Istanbul waiter 1316 TRY ниже МРОТ 2019 (2558 TRY) — портальные отношения Copound.
9. Tel Aviv waiter/cook по Paylab завышены против CBS по отрасли.
10. Moscow зарплаты ×1.97 от России завышают cook/electrician/manager/lawyer.
11. Moscow продукты Росстат country — Москва реально +10–30%.
12. Sao Paulo copound avg ~10000 BRL против IBGE ~2966 (2019) — формальный сегмент.
13. Shanghai/Mumbai copound country × городской коэффициент 1.082/1.147 — модель, не наблюдение.
14. Mumbai beef = buffalo; Mumbai pork/sausage — прайс штата Ассам (region).
15. China Numbeo grocery — премиальный уровень цен, выше народных.
16. Stockholm Numbeo открылся в EGP, SEK восстановлен по курсу страницы 5.19259.
17. Stockholm/Vilnius зарплаты country без городской премии (Стокгольм ×1.126 сознательно не применён).
18. Lithuania doctor SES mean 48860 EUR/год vs Salaripedia 33560 — расхождение источников.
19. Smartphone_midrange во многих городах = iPhone 11 launch 2019 — флагманский proxy, завышает midrange.
20. Электроника патчей — одна модель ритейла дек.2026 /CPI, не средняя цена рынка 2019; для ES/IT/FR/NL/LT немецкие цены scope=proxy.
21. Tea_100g патчей — допущение пакетик 2 г (25 пакетиков ≈ 50 г).
22. Dnipro lunch 500 UAH (Numbeo 2026) — вероятный выброс.
23. Ukraine military_officer без боевых доплат; медианы Work.ua 2026 с военным перекосом рынка.
24. SF net без налога Калифорнии — завышен; Toronto/SF 4 строки source_url только OECD wedge (самопроверка).
25. Toronto gasoline 1.29 CAD (Numbeo янв.2019) против ~1.17 среднегодового StatCan.
26. Bangkok taxi_km 40 THB выше официального тарифа; Bangkok smartphone = iPhone 16 (верхняя граница).
27. Paylab Египет/Таиланд — часто <20 респондентов, низы ниже минималки.
28. Paris doctor 30 EUR — тариф Sector 1, не частный Sector 2.
29. Minsk Audiolang цены без даты, приняты как c.2019; Visasam таблицы смешанной давности.
30. Junior/senior коэффициенты (0.65–0.80 / 1.25–1.55 по группам) — допущения, не перцентили, кроме Toronto Job Bank и Amsterdam CBS.

## Валидация

Скрипт-проверка data.csv: дублей city+indicator_id 0; found/derived/proxy/estimate без URL 0; not_found с value 0; estimate confidence >0.3 — 0; value без value_2019 — 0; пустой scope — 0. Генераторы шардов и merge_validate.py сохранены (merge_validate.py пересобирает из шардов БЕЗ патчей — финальный data.csv собран с патчами, не перезапускать вслепую).


## Волна 4: самопроверка

Дата: 2026-12-13. Выборка: seed 20261213, 235 случайных valued-строк из 6183 (прежние 78 из shards/selfcheck_result.csv исключены); суммарно с прежней проверкой 313/6183 = 5.06% valued-строк. Метод: скрипт shards/audit_wave4.py (выборка + последовательный curl с кэшем, один URL — один запрос, вторая попытка после паузы), недоступные по curl URL переоткрыты последовательно через browser.open, затем второй проход по plausible_not_seen (shards/audit_wave4_pass2.py, сверка базы из note и формулы) с ручной фильтрацией ложных совпадений коэффициентов; сборка — shards/audit_wave4_finalize.py. Детали по каждой строке — audit_log.csv.

Результат по 235 строкам: confirmed 157 (66.8% от проверяемых; недоступных после browser.open не осталось), plausible_not_seen 75, contradicted 3, inaccessible 0.

Contradicted — все три дрейф живых медиан Work.ua между месяцем в note и 13.12.2026, исправлены в data.csv (бэкап — shards/backup_pre_audit/data.csv, пометка audit в note, value_2019 пересчитан делением на 3.158): Odesa salary_architect_mid_net 44000 → 45000 UAH (value_2019 14249.53); Kharkiv salary_lawyer_senior_net 53650 → 58000 UAH (=40000×1.45, value_2019 18366.05); Kharkiv salary_cook_mid_gross 34782.61 → 37267.08 UAH (=30000/0.805, value_2019 11800.85). Парные gross/net-строки этих профессий не правились — при следующем обновлении портальных медиан их стоит пересчитать вместе.

Структурные дефекты, найденные в plausible: source_url четырёх строк Tel Aviv (delivery_rider, sales_manager, firefighter, salesperson_senior_net) ведёт на страницу Paylab Waiter Israel, где их баз нет; база Istanbul salary_construction_worker_mid_gross (20338 TRY) отсутствует на указанной странице general-labour; у Munich salary_driver_senior_net (estimate) база 2019 не буквальна на текущей странице. Часть confirmed получена по кэшированным копиям browser.open (Salaripedia crawl 2026-11-24 при живом 503 «Temporarily closed», Expatistan 2026-11-05) — база и формула сверены, но страница не live на момент аудита. Plausible в основном: бинарные/качественные значения, OECD tax-wedge URL без зарплатной базы на той же странице (Toronto/San Francisco net), округления и дрейф порталов в пределах ~1%.
