# T08 — Время, поведение, культура: отчёт

Дата сборки: 2026-12-13. Страны (19): Czechia, Canada, Turkey, Georgia, Israel, Spain, Italy, France, Netherlands, Sweden, Lithuania, Egypt, Thailand, Russia, Belarus, China, India, Nigeria, Brazil.

## Итог против квоты

- Всего строк в `data.csv`: **7 564**, из них со значением (valued): **7 396**; `not_found` с пустым value: 168 (честные пробелы, в квоту не засчитываются).
- Квота ≥5 700 valued и ≥300/страну: **выполнена по каждой стране** (минимум Spain 347, максимум France 664 valued).
- Статусы valued: found 6 294 (**85,1%**), proxy 867 (**11,7%**), derived 235 (3,2%, арифметика из sourced-значений, метод в note), estimate 0.
- Различных source_url: **540** (см. `sources_log.csv`).
- Проверки скриптом: дублей ключа country+block+indicator_id+group+year — 0; found без URL — 0; valued без URL — 0; proxy status/scope согласованы; все value числовые (18 строк g8 с перепутанными group/value исправлены при слиянии, помечено в note); scope нормализован (national→country, regional_beijing→region), единицы минут/бинарных нормализованы.
- Годы valued: 2019 — 2 625; ≤2005 — 239 (в основном time_use старых волн); 2024–2026 — 258 (в основном etiquette-гайды и FEDIAF). Для минут/процентов/дней `value_2019=value`, в note «год обследования, без пересчёта»; денежных индикаторов, требующих инфляционного пересчёта, в треке практически нет (чаевые — проценты).

## Страна × блок (valued строк; цели: time_use ≥120, leisure ≥40, pets_vacation ≥30, digital ≥50, values ≥60, etiquette ≥20)

| страна | time_use | leisure | pets_vacation | digital | values | etiquette | valued | found % | proxy % | ср. confidence |
|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| Belarus | 139 | 59 | 36 | 72 | 67 | 22 | 395 | 81,3 | 18,7 | 0,59 |
| Brazil | 139 | 43 | 38 | 58 | 61 | 20 | 359 | 100,0 | 0,0 | 0,59 |
| Canada | 217 | 44 | 30 | 57 | 75 | 20 | 443 | 100,0 | 0,0 | 0,67 |
| China | 120 | 40 | 30 | 53 | 60 | 20 | 323 | 70,3 | 29,7 | 0,60 |
| Czechia | 126 | 69 | 31 | 74 | 68 | 22 | 390 | 67,9 | 30,8 | 0,55 |
| Egypt | 140 | 51 | 31 | 58 | 63 | 20 | 363 | 76,6 | 23,4 | 0,46 |
| France | 422 | 86 | 29 | 43 | 60 | 24 | 664 | 90,8 | 0,0 | 0,66 |
| Georgia | 120 | 50 | 38 | 65 | 68 | 23 | 364 | 98,9 | 1,1 | 0,63 |
| India | 216 | 51 | 30 | 58 | 60 | 20 | 435 | 90,8 | 9,2 | 0,63 |
| Israel | 120 | 45 | 33 | 65 | 60 | 23 | 346 | 82,1 | 17,9 | 0,49 |
| Italy | 161 | 38 | 32 | 47 | 66 | 25 | 369 | 71,3 | 0,0 | 0,57 |
| Lithuania | 149 | 46 | 31 | 61 | 78 | 21 | 386 | 67,9 | 31,1 | 0,53 |
| Netherlands | 149 | 54 | 37 | 61 | 98 | 30 | 429 | 100,0 | 0,0 | 0,63 |
| Nigeria | 159 | 40 | 32 | 50 | 77 | 20 | 378 | 65,9 | 34,1 | 0,45 |
| Russia | 126 | 43 | 32 | 87 | 64 | 20 | 372 | 98,4 | 1,6 | 0,53 |
| Spain | 152 | 42 | 25 | 53 | 52 | 23 | 347 | 83,0 | 0,0 | 0,57 |
| Sweden | 120 | 45 | 31 | 64 | 60 | 20 | 340 | 91,2 | 8,8 | 0,53 |
| Thailand | 120 | 40 | 31 | 57 | 60 | 20 | 328 | 69,2 | 30,8 | 0,58 |
| Turkey | 120 | 50 | 40 | 65 | 68 | 22 | 365 | 100,0 | 0,0 | 0,61 |

Блочные цели не дотянуты только в: Spain pets_vacation 25/30 и values 52/60; Italy leisure 38/40; France pets_vacation 29/30. Остальные 110 ячеек страна×блок цели достигли. Дозаполнение g9 (+182 found) закрыло прежние дефициты Spain/Italy/France digital, Egypt leisure/values, Sweden leisure/pets, Russia time_use.

## Самопроверка (5%)

Случайная стратифицированная по странам выборка 359 valued-строк (5,0% от 7 214 до дозаполнения g9; seed 42, `shards/audit_sample.csv`), URL переоткрыты 4 аудиторами (`shards/audit_result1–4.csv`):
- confirmed: **335 (93,3%)**
- plausible_not_seen: 16 (тот же источник, значение в графике/PDF/таблице за скриптом не видно в извлечённом тексте)
- inaccessible: 5 (429/блокировка, сниппет значение не дал)
- contradicted: **3 (0,8%)** — все исправлены в data.csv с пометкой в note: China cat population 92 056,6 тыс. → 67 000 тыс. (2018, по тексту источника); Turkey device_mobile_any 99% → 98% (99% было TV); Spain media participation women 88,7 → 89,0 и men 88,0 → 87,7 (таблица INE).
- 21 неподтверждённая, но не опровергнутая строка сохранена с флагом `audit 5%: ...` в note — использовать с осторожностью (список ниже, пп. 4–24).

Часть значений при сборе и аудите взята из сниппетов browser.search с дословными URL после 429 на browser.open (DataReportal SlideShare, INSEE, EVS PDF и др.) — это отмечено в summary шардов и evidence аудита; confirmed при аудите ставился только при прямом значении в сниппете.

## Невыполненное и причины

1. **Time use без национального дневника**: Czechia (нет HETUS 2010) и Lithuania (обследование 2003) — по 120 строк proxy Венгрии 2009/2010 (KSH) + страновые фрагменты; Brazil — нет 24-часового дневника, собрано из IBGE PNAD/PNS 2019 (минуты еды/социализации/хобби отсутствуют, не выдуманы); Israel — комплексного дневника нет с 1990-х, 62 proxy-строки от Турции; Egypt/Nigeria — нет полного TUS 2019, proxy Morocco/Tunisia и South Africa/Ghana/Kenya; Thailand/China — детальные таблицы NSO/NBS в открытом доступе фрагментарны, взаимный proxy (Thailand←China, China←Thailand) — самая слабая конструкция трека; Netherlands — открытая таблица CBS 2003; Canada — ядро GSS 2010; Spain/France — 2010, Italy — 2014 (ближайшие волны HETUS/MTUS); Russia — таблицы Росстата напрямую не достались, ядро — молодёжь 25–34 (СГУ) + вторичные; сон/коммутинг по населению в целом для Russia/Belarus — not_found.
2. **Values**: WVS wave 7 микроданные/таблицы важности сфер жизни в открытых сниппетах недоступны для большинства стран — заменены EVS, Eurobarometer, Pew, Afrobarometer, Arab Barometer, Caucasus Barometer, Hofstede (часто не прямая страница Hofstede Insights, а вторичные таблицы PMC/диссертаций/2017, confidence 0,5). Belarus LTO: 81 (таблица 2017) против 53 (новый Culture Factor) — расхождение в note.
3. **Pets**: национальные % домохозяйств 2019 есть не везде; использованы FEDIAF 2021–2024, ANFAAC, Assalco, FACCO, TGM, региональные исследования (Nigeria). Методики (households/respondents/urban) расходятся — помечены в строках.
4. **Etiquette** — самый слабый блок везде: чаевые/часы магазинов из актуальных travel-гайдов (часть датирована 2026), confidence 0,3, value часто середина диапазона (value_low/high сохранены); это нормы-обычаи, не опросы 2019.
5. **Digital**: аудитории платформ DataReportal — addressable ad audience, не MAU (помечено); часы/день по платформам для ряда стран не нашлись (только глобальные GWI).
6. **Leisure**: частота кафе/бара прямыми опросами почти нигде не измерена — прокси-индикаторы плотности HoReCa, расходов, участия за 12 мес./4 недели с разными окнами recall; сравнивать между странами напрямую нельзя без чтения unit/note.
7. Not_found 168 строк сосредоточены в Spain (53), Italy (52), France (43): платформы по отдельности, птицы/рыбы, фактический отпуск, WVS7-пункты. Proxy там сознательно не ставился.

## 30 самых сомнительных значений/мест

1. China cat_population: было 92 056,6 тыс. (2019), источник говорит ~67 млн кошек на конец 2018 — исправлено на 67 000/2018, но методика Euromonitor vs Frost & Sullivan неясна.
2. Turkey device_mobile_any 99%→98% (перепутана колонка TV в слайде DataReportal) — исправлено; риск аналогичных сдвигов в других SlideShare-строках.
3. Spain media_participation women/men — исправлены по таблице INE; другие строки того PDF стоит перепроверить при использовании.
4. China internet_penetration_cnnic 61,2% — аудит: на странице 854 млн пользователей, сам % не виден.
5. China wvs_religion_important 13% — в статье аудитом не найдено.
6. Egypt (proxy Morocco) housework boys 7–14 = 22 мин — такой разбивки в PDF HCP нет.
7. France tourist_nights_per_resident 6,834 — derived из Kaggle-датасета, на странице значения нет.
8. France walking_insee housewives 18 мин — 429, сниппет не подтвердил.
9. Georgia theatre participation 1,7% (proxy) — PDF недоступен при аудите.
10. Georgia necessary time Tbilisi 690 / women 702 мин — маппинг колонок GTUS аудитом не подтверждён.
11. India eat_out_once_week 52% — на странице только среднее 6,6 раза/мес.
12. Netherlands paid_work total 160 / age_25_44 244 мин (2003) — недоступно при аудите, год далёк от 2019.
13. Nigeria men_better_leaders_norm 48% и women_equal_job_right 53% — Afrobarometer, значения в графиках.
14. Russia website_time_per_visit_yandex_ru 10,88 — сниппет не для RF.
15. Russia recovery_sleep_eating_care_weekend 780 мин — табличное значение СГУ аудитом не увидено.
16. Spain sport_seldom_pct 11,0% — страница SGI обрезана/пейволл.
17. Sweden systembolaget_open_sunday 0 — 429, сниппет без явного подтверждения (хотя норма известна).
18. Thailand convenience_open_hours 24 — открылась страница про чаевые, не про 7-Eleven.
19. Thailand business_leave_days 3 — источник про pet ownership, значения нет.
20. Thailand religion_islam 5,37% — страница даёт округлённые 5,4%.
21. Turkey socializing age_35_44 97 мин — PDF недоступен при аудите.
22. Czechia+Lithuania time_use: 240 строк — Венгрия 2009/2010 как proxy двух разных стран; для симулятора это один и тот же дневник на две страны.
23. Thailand↔China взаимный proxy time_use/values (197 proxy-строк на две страны) — культурно/экономически спорная близость.
24. Nigeria proxy 34,1% (South Africa 2000/2010, Ghana 2009, Kenya 2021) — старые и чужие дневники.
25. France online TV 122 мин — сомнительная интерпретация колонки GWI (summary g2).
26. Spain life satisfaction распределение 16/60/24 — распарсено из сниппета графика.
27. Belarus Hofstede LTO 81 vs 53 в новой версии — выбор версии меняет вывод.
28. Etiquette 2026-гайды (168 строк года 2026 по треку, в основном этот блок) — обычаи могли измениться после 2019 (безналичные чаевые и т.п.).
29. Brazil time_use минуты из часов/неделю IBGE (пересчёт /7) — будни/выходные не разделены.
30. Israel pets доли домохозяйств — недатированные вторичные источники, confidence 0,3; Georgia household pet shares — not_found, есть только оценки с бездомными животными.

## Файлы

- `data.csv` — 7 564 строки, единая схема.
- `plan.md` — таблица ячеек и источники.
- `sources_log.csv` — 540 URL, что получено (строк/страны/блоки), дата проверки, http_status где известен.
- `shards/` — g1–g9 CSV + sources + summary, audit_sample/audit_result1–4, merge_t08.py (воспроизводимое слияние с исправлениями аудита).
