# T04 — Работодатели, компании, бизнес (26 городов второго уровня)

Всего строк: **7953** (квота ≥6500, ≥250/город — выполнена по всем городам). Различных URL в данных: **300**, в sources_log.csv: 311 записей (включая честно записанные 429-попытки).

Статусы: found 4279 (53.8%), estimate 1667 (21.0%), not_found 1634 (20.5%), proxy 264 (3.3%), derived 109 (1.4%).

Scope: city 4632, country 2937, proxy 253, region 131.

Годы значений: 2019 4837, 2026 2311, 2025 210, 2023 134, 2020 129, 2022 121, 2024 114, 2018 51, 2016 26, 2015 12, 2007 4, 2017 2, 2011 2. Значения не-2019 честно помечены year, value_2019 без метода не заполнялся.


## Город × блок: найдено (found+derived+proxy) / строк блока; итог города vs квота 250

| Город | Страна | Строк | Квота | %found | Ср.confidence | employment | employers | chains | smb | tax_registration |
|---|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| Amsterdam | Netherlands | 327 | 250 | 54.4% | 0.37 | 14/15 | 80/120 | 93/120 | 0/60 | 5/12 |
| Bangkok | Thailand | 287 | 250 | 71.8% | 0.38 | 15/15 | 77/80 | 103/120 | 0/60 | 11/12 |
| Barcelona | Spain | 327 | 250 | 58.7% | 0.37 | 5/15 | 80/120 | 104/120 | 0/60 | 8/12 |
| Dnipro | Ukraine | 295 | 250 | 37.6% | 0.42 | 16/16 | 67/85 | 96/120 | 0/60 | 14/14 |
| Hurghada | Egypt | 327 | 250 | 37.3% | 0.32 | 3/15 | 68/120 | 43/120 | 0/60 | 8/12 |
| Istanbul | Turkey | 327 | 250 | 43.7% | 0.32 | 4/15 | 63/120 | 68/120 | 0/60 | 8/12 |
| Kharkiv | Ukraine | 295 | 250 | 46.1% | 0.43 | 16/16 | 79/85 | 101/120 | 0/60 | 14/14 |
| Krakow | Poland | 260 | 250 | 70.4% | 0.33 | 1/15 | 78/80 | 93/93 | 0/60 | 11/12 |
| Lagos | Nigeria | 287 | 250 | 66.9% | 0.32 | 1/15 | 80/80 | 100/120 | 0/60 | 11/12 |
| Lviv | Ukraine | 295 | 250 | 45.8% | 0.43 | 16/16 | 76/85 | 104/120 | 0/60 | 14/14 |
| Minsk | Belarus | 327 | 250 | 37.0% | 0.23 | 5/15 | 55/120 | 49/120 | 0/60 | 12/12 |
| Moscow | Russia | 327 | 250 | 37.3% | 0.24 | 15/15 | 49/120 | 63/120 | 0/60 | 10/12 |
| Mumbai | India | 287 | 250 | 65.9% | 0.30 | 7/15 | 78/80 | 97/120 | 0/60 | 7/12 |
| Munich | Germany | 266 | 250 | 67.3% | 0.35 | 1/15 | 69/80 | 99/99 | 0/60 | 10/12 |
| Odesa | Ukraine | 295 | 250 | 41.0% | 0.42 | 16/16 | 70/85 | 103/120 | 0/60 | 14/14 |
| Paris | France | 327 | 250 | 57.5% | 0.35 | 11/15 | 80/120 | 100/120 | 0/60 | 8/12 |
| Prague | Czechia | 265 | 250 | 69.8% | 0.34 | 1/15 | 76/80 | 98/98 | 0/60 | 10/12 |
| Rome | Italy | 327 | 250 | 56.9% | 0.35 | 15/15 | 80/120 | 101/120 | 0/60 | 5/12 |
| San Francisco | USA | 328 | 250 | 62.2% | 0.38 | 14/16 | 80/120 | 98/120 | 0/60 | 12/12 |
| Sao Paulo | Brazil | 327 | 250 | 60.9% | 0.34 | 4/15 | 80/120 | 103/120 | 0/60 | 12/12 |
| Shanghai | China | 287 | 250 | 65.9% | 0.32 | 1/15 | 77/80 | 102/120 | 0/60 | 9/12 |
| Stockholm | Sweden | 327 | 250 | 37.9% | 0.24 | 1/15 | 48/120 | 64/120 | 0/60 | 11/12 |
| Tbilisi | Georgia | 327 | 250 | 41.0% | 0.34 | 8/15 | 52/120 | 64/120 | 0/60 | 10/12 |
| Tel Aviv | Israel | 327 | 250 | 49.8% | 0.35 | 5/15 | 65/120 | 85/120 | 0/60 | 8/12 |
| Toronto | Canada | 327 | 250 | 64.8% | 0.34 | 15/15 | 80/120 | 105/120 | 0/60 | 12/12 |
| Vilnius | Lithuania | 255 | 250 | 64.7% | 0.35 | 1/15 | 64/80 | 88/88 | 0/60 | 12/12 |

## Проверки слияния
- Дублей (city,indicator_id): 0. found без URL: 0. found без значения: 0. not_found со значением: 0. estimate с confidence>0.3: 0.
- Самопроверка: агенты шардов валидировали свои CSV скриптом; координатор пересчитал всё после слияния. Полное повторное открытие 5% строк (≈398) не выполнено из-за массовых 429 browser.open/search в этой сессии (зафиксированы в sources_log http_status); часть значений агентами взята из прочитанных search-сниппетов тех же URL с confidence ≤0.5 — это главная слабость трека, помечена честно, а не скрыта.


## Невыполненное и причины

- **entry_salary работодателей**: почти везде not_found (компании не публикуют зарплату новичка; городской минимум работодателям не приписывался, дан отдельной tax-строкой где найден). Исключение — Украина: 5 estimate от минзарплаты 2019.
- **SMB 20 типов ×3**: прямых городских реестровых данных по типам бизнеса не нашлось ни в одном городе — все 1560 строк estimate (conf ≤0.3, method+low/high в note, якоря: нац. базы MSME, SBA Fact Sheets, зарплатные якоря, Укрстат). Это модель, не измерение.
- **Employment по 15 секторам**: городская разбивка 2019 редка; чаще scope=country/region (Укрстат-области, ILO/World Bank, NSO Thailand, INSEE/CBS/Idescat, ACS/StatCan), часть секторов not_found или derived/estimate-расщепление агрегатов.
- **Employees/size сущностей**: часто групповые/страновые числа и годы 2024–2026 (LinkedIn/Tamtam-списки, conf 0.3–0.5, year честный, value_2019 пуст) — не городской headcount 2019. Presence из текущих списков не доказывает присутствие именно в 2019 (помечено в note).
- **Хургада**: реально мало вузов (2)/банков (5)/операторов; лишние слоты not_found, работодатели добиты отелями/туризмом.
- **Телеком**: реальных операторов <10 в большинстве стран — слоты сверх рынка not_found, не выдуманы.
- Налоги/регистрация: в основном Doing Business 2020 (данные май 2019), для городов вне профиля DB — scope=proxy (Киев для Украины, NYC/LA для SF, Каир для Хургады).


## 30 самых сомнительных значений

| Город | indicator_id | Значение | Год | Scope | Conf | Status | Почему сомнительно (note, сокращённо) |
|---|---|---:|---|---|---:|---|---|
| Amsterdam | hospital_01_presence | 1 present_in_city_2019 | 2026 | city | 0.3 | found | name=Amsterdam UMC; segment=mid; two locations AMC and VUmc merger per Wikipedia; size employees tamtam |
| Bangkok | bank_01_size | 33086 employees | 2026 | country | 0.3 | found | name=Bank of Ayudhya (Krungsri); segment=mid; size as listed in source (2026, not 2019; value_2019 blank) |
| Barcelona | hospital_01_presence | 1 present_in_city_2019 | 2026 | city | 0.3 | found | name=Hospital Universitari Vall d Hebron; segment=mid; public hospital; size employees tamtam |
| Dnipro | bank_01_presence | 1 present_in_city_2019 | 2026 | country | 0.3 | proxy | name=PrivatBank; segment=mid; systemically important bank in Jan 2019 list (NBU) / branch network national; city branch presence proxy |
| Hurghada | bank_05_size | 50 branch_number_2023_opening | 2026 | city | 0.3 | found | name=Suez Canal Bank; segment=mid; size unit=branch_number_2023_opening, scope as stated |
| Istanbul | bank_01_size | 16695 employees | 2026 | city | 0.3 | found | name=Garanti BBVA; segment=mid; size unit=employees, scope as stated |
| Kharkiv | bank_01_presence | 1 present_in_city_2019 | 2026 | country | 0.3 | proxy | name=PrivatBank; segment=mid; systemically important bank in Jan 2019 list (NBU) / branch network national; city branch presence proxy |
| Krakow | bank_01_presence | 1 present_in_city_2019 | 2026 | country | 0.3 | found | name=PKO Bank Polski; segment=mid; presence scope=country (country=national chain, city-level presence not separately verified in source; source year 2026) |
| Lagos | bank_01_size | 12064 employees_linkedin | 2026 | country | 0.3 | found | name=Zenith Bank; segment=premium; size as listed in source (2026, not 2019; value_2019 blank) |
| Lviv | bank_01_presence | 1 present_in_city_2019 | 2026 | country | 0.3 | proxy | name=PrivatBank; segment=mid; systemically important bank in Jan 2019 list (NBU) / branch network national; city branch presence proxy |
| Minsk | bank_01_size | 11353 employees_company | 2026 | country | 0.3 | found | name=Belarusbank; segment=mid; HQ Minsk; employees undated/current sample; size scope as in unit |
| Mumbai | bank_01_size | 213593 employees_linkedin | 2026 | country | 0.3 | found | name=HDFC Bank; segment=premium; size as listed in source (2026, not 2019; value_2019 blank) |
| Munich | bank_01_presence | 1 present_in_city_2019 | 2026 | country | 0.3 | found | name=Deutsche Bank; segment=premium/mid; presence scope=country (country=national chain, city-level presence not separately verified in source; source year 2026 |
| Odesa | bank_01_presence | 1 present_in_city_2019 | 2026 | country | 0.3 | proxy | name=PrivatBank; segment=mid; systemically important bank in Jan 2019 list (NBU) / branch network national; city branch presence proxy |
| Paris | hospital_01_presence | 1 present_in_city_2019 | 2026 | city | 0.3 | found | name=Hopital Pitie-Salpetriere (AP-HP); segment=mid; Paris 13th per page; beds not given |
| Prague | bank_01_presence | 1 present_in_city_2019 | 2026 | city | 0.3 | found | name=Ceska sporitelna; segment=mid; presence scope=city (country=national chain, city-level presence not separately verified in source; source year 2026) |
| Rome | hospital_01_presence | 1 present_in_city_2019 | 2026 | city | 0.3 | found | name=Agostino Gemelli University Polyclinic; segment=mid; presence also Wikipedia Rome list; size employees tamtam |
| San Francisco | bank_01_presence | 1 present_in_city | 2026 | city | 0.3 | found | name=Wells Fargo; segment=mid; presence per opened list (2026/current), 2019 presence not separately proven |
| Sao Paulo | bank_01_presence | 1 present_in_city | 2026 | city | 0.3 | found | name=Itau Unibanco; segment=mid; presence per opened list (2026/current), 2019 presence not separately proven |
| Shanghai | hospital_01_size | 1216 beds | 2026 | city | 0.3 | found | name=Huashan Hospital (Fudan University); segment=mid/public tertiary; size as listed in source (2026, not 2019; value_2019 blank) |
| Stockholm | bank_01_size | 20986 employees_company | 2026 | country | 0.3 | found | name=SEB; segment=premium; HQ Stockholm; size scope as in unit |
| Tbilisi | hospital_01_size | 200 beds | 2026 | city | 0.3 | found | name=Kipshidze Central University Clinic (Republican Hospital); segment=mid; size unit=beds, scope as stated |
| Tel Aviv | hospital_01_size | 1300 beds | 2026 | city | 0.3 | found | name=Tel Aviv Sourasky Medical Center Ichilov; segment=mid; size unit=beds, scope as stated |
| Toronto | bank_01_presence | 1 present_in_city | 2026 | city | 0.3 | found | name=TD; segment=mid; presence per opened list (2026/current), 2019 presence not separately proven |
| Vilnius | bank_01_presence | 1 present_in_city_2019 | 2026 | city | 0.3 | found | name=Swedbank Lietuvoje; segment=mid; presence scope=city (country=national chain, city-level presence not separately verified in source; source year 2026) |
| Moscow | hospital_01_size | 1600 beds | 2025 | city | 0.3 | found | name=Botkin Hospital (MMNKC Botkina); segment=mid; beds and 5000 employees in search result, current; size scope as in unit |
| Amsterdam | hospital_01_size | 18288 employees | 2026 | city | 0.3 | found | name=Amsterdam UMC; segment=mid; two locations AMC and VUmc merger per Wikipedia; size employees tamtam |
| Amsterdam | hospital_02_presence | 1 present_in_city_2019 | 2026 | city | 0.3 | found | name=VUmc; segment=mid; part of Amsterdam UMC; size employees tamtam |
| Amsterdam | hospital_02_size | 6527 employees | 2026 | city | 0.3 | found | name=VUmc; segment=mid; part of Amsterdam UMC; size employees tamtam |
| Amsterdam | hospital_03_presence | 1 present_in_city_2019 | 2026 | city | 0.3 | found | name=OLVG; segment=mid; Amsterdam top clinical hospital; size employees tamtam |

## Файлы
- data.csv — слитые 7 шардов (shards/data_G1..G7.csv, build_G*.py — воспроизводимые генераторы)
- plan.md — единый подход к сущностям
- sources_log.csv — 311 URL с http_status (включая 429/search_result_read)

## Волна 4: самопроверка (аудит 2026-12-13)

Метод: стратифицированная случайная выборка 316 valued-строк из 6319 (5,0%; страты город×статус, пропорциональная аллокация, seed=20261217), плюс оверсэмпл 36 snippet-строк (в треке всего 81 snippet-строка по note, в основной выборке их только 5). Итого проверено 352 строки, 150 уникальных URL. URL открывались последовательно с кэшем (один URL — одно открытие), пауза ≥1,2 с по домену, при 429/5xx/таймауте — отложенный второй проход (максимум 2 попытки), curl + выборочно browser.open. Вердикты: confirmed / plausible_not_seen / contradicted / inaccessible; автоматический матчинг значения/сущности по тексту страницы + ручная адъюдикация всех plausible_not_seen и всех evidence-контекстов confirmed (ложные совпадения числа с чужим показателем понижены до plausible_not_seen, 11 строк). Полный лог: audit_log.csv (колонки verdict_auto, verdict, audit_override, correction_applied). Бэкап до аудита: shards/backup_pre_audit/.

Результаты основной выборки (316): confirmed 149, plausible_not_seen 69, contradicted 2, inaccessible 96. Проверяемых (страница открылась) 220; **подтверждено 67,7% проверяемых** (149/220). Только status=found: 140/173 = **80,9%**. Без estimate (модельные значения на странице не ожидаются): 149/187 = 79,7%. Snippet-строки (41 с оверсэмплом): confirmed 19, plausible_not_seen 14, inaccessible 8; **57,6% проверяемых** (19/33) — заметно хуже found в целом: сниппетные больницы Львова/Одессы (beds) и Munich employer presence на открытых страницах не видны (имена по-украински подтверждают presence, но не число коек). Недоступное НЕ засчитано как подтверждённое.

Inaccessible (96/316): 32 estimate без URL; tamtam.ai 23 (curl даёт 410 — бот-блок; browser.open проверил 37 tamtam-строк из выборки, все 37 confirmed, но Barcelona/Lagos и мелкие списки повторить не удалось, они остались inaccessible); ukrstat.gov.ua 16 (403/таймаут; в треке 324 valued-строки на этом домене); thebanks.eu 5; остальные по 1–4. Системный риск: tamtam.ai — источник 1253 valued-строк (19,8% трека), curl-доступ закрыт, проверка возможна только через browser-кэш; значения там — LinkedIn-оценки численности 2026 года, не 2019.

Contradicted и исправления (внесены в data.csv, пометка audit в note):
1. Dnipro university_01_size: 11140 → **9576** студентов (текущая страница CollegeMatcher).
2. Tbilisi retail_08_size (AgroHub 220 employees): 220 на странице — аптеки PSP, AgroHub на странице нет; значение очищено, status=not_found.

Прочие находки: presence-строки подтверждаются именем сущности, но не доказывают присутствие именно в 2019 (как и помечено в note); DOU Top-50 таблица не отдаётся в текст (Daxx/Infopulse/ISD presence и employees SoftServe/GlobalLogic — plausible_not_seen); Tel Aviv companydata — пагинация, сущности не на первой странице; China Telecom 332,53 млн (окт. 2019) на текущей странице нет (там 439 млн, 2025) — plausible_not_seen, год значения страницей не подтверждён.
