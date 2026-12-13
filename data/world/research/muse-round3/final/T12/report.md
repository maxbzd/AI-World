# T12. Паспорт страны для 195 стран мира, 2019 — отчёт

Дата сборки: 2026-12-13. Файлы: `data.csv` (главный), `plan.md`, `countries.csv`,
`sources_log.csv`, шарды и скрипты в `shards/`.

## Итог против квоты

| Метрика | Значение |
|---|---|
| Квота | 195 стран × 25 показателей = 4 875 строк |
| Строк в data.csv | **4 925** (4 875 квотных + 50 сверх квоты: Тайвань TWN и Косово XKX, помечены «extra beyond 195» в note) |
| Стран | 197 (193 ООН + Ватикан + Палестина + TWN + XKX), у каждой ровно 25 строк |
| Квотных строк с данными (found+derived+proxy+estimate) | **4 681 / 4 875 = 96,0%** |
| Квотных строк строго found | 4 363 / 4 875 = 89,5% |
| not_found (квотные / все) | 194 / 199 |
| Различных source_url в data.csv | **108** (пакетные API: один запрос WB/ILOSTAT закрывает ~190 стран) |
| URL в sources_log.csv | 131 запись, 128 различных (включая неудачные попытки и служебные запросы) |
| Средняя confidence строк с данными | 0,49 |
| Дублей country+indicator_id | 0; found/derived/proxy/estimate без URL — 0 (проверено скриптом `shards/_finalize.py`) |

25-й показатель — unemployment_rate_pct: в задании перечислено 24 (занятость = 3 строки),
безработица добавлена до ровно 25 и зафиксирована в plan.md. Текстовые показатели
(currency_code, languages, religions, largest_city): value пусто, текст в note после
«TEXT:», status=found при открытом URL — как зафиксировано в plan.md.

## Покрытие по показателям (квотные 195 стран)

| Показатель | С данными | % | found | derived | proxy/estimate | not_found | из них год=2019 |
|---|---:|---:|---:|---:|---:|---:|---:|
| population | 195 | 100,0 | 195 | 0 | 0 | 0 | 195 |
| currency_code (текст) | 195 | 100,0 | 195 | 0 | 0 | 0 | 195 |
| languages (текст) | 195 | 100,0 | 195 | 0 | 0 | 0 | 122* |
| religions (текст) | 195 | 100,0 | 195 | 0 | 0 | 0 | 32* |
| largest_city (текст) | 195 | 100,0 | 195 | 0 | 0 | 0 | 1† |
| largest_city_population | 195 | 100,0 | 195 | 0 | 0 | 0 | 1† |
| passport_visa_free_score | 195 | 100,0 | 195 | 0 | 0 | 0 | 195 |
| vat_rate_pct | 195 | 100,0 | 195 | 0 | 0 | 0 | 195 |
| fx_local_per_usd | 194 | 99,5 | 191 | 0 | 3 proxy | 1 | 191 |
| life_expectancy_years | 194 | 99,5 | 194 | 0 | 0 | 1 | 194 |
| fertility_rate | 194 | 99,5 | 194 | 0 | 0 | 1 | 194 |
| gdp_per_capita_usd | 193 | 99,0 | 193 | 0 | 0 | 2 | 191 |
| price_level_index_us100 | 193 | 99,0 | 0 | 191 | 2 proxy | 2 | 192 |
| pension_age_years | 193 | 99,0 | 193 | 0 | 0 | 2 | 104‡ |
| hdi | 192 | 98,5 | 192 | 0 | 0 | 3 | 191 |
| inflation_cpi_pct | 191 | 97,9 | 191 | 0 | 0 | 4 | 188 |
| homicide_rate_per100k | 191 | 97,9 | 157 | 0 | 34 estimate | 4 | 162 |
| unemployment_rate_pct | 190 | 97,4 | 190 | 0 | 0 | 5 | 186 |
| employment_agriculture_pct | 186 | 95,4 | 179 | 7 | 0 | 9 | 183 |
| employment_industry_pct | 186 | 95,4 | 179 | 7 | 0 | 9 | 183 |
| employment_services_pct | 186 | 95,4 | 179 | 7 | 0 | 9 | 183 |
| income_tax_top_pct | 174 | 89,2 | 174 | 0 | 0 | 21 | 170 |
| min_wage_monthly | 165 | 84,6 | 161 | 4 | 0 | 30 | 164 |
| mean_wage_monthly | 156 | 80,0 | 110 | 46 | 0 | 39 | 114 |
| median_wage_monthly | 143 | 73,3 | 126 | 17 | 0 | 52 | 98 |

\* Языки/религии — CIA World Factbook (снапшот нояб. 2020): year = год оценки CIA, где известен
(языки 1999–2018 у 74 стран, религии 2001–2019 у 168), иначе 2019 с пометкой в note.
† Крупнейший город — CIA «major urban areas» (urban agglomeration): в основном оценки 2020
(148 стран) и 2018 (44); value_2019 заполнен только при year=2019.
‡ Пенсии: SSA-тома Африка/Америка — законы 2019, Европа/Азия — законы 2018 (year=2018 честно,
value_2019 пуст). value = возраст мужчин, женский — «women: XX» в note.

## Покрытие по регионам (квотные страны, все 25 показателей)

| Регион (World Bank) | Стран | С данными | % |
|---|---:|---:|---:|
| North America | 2 | 50/50 | 100,0 |
| South Asia | 6 | 149/150 | 99,3 |
| Sub-Saharan Africa | 48 | 1 166/1 200 | 97,2 |
| Latin America & Caribbean | 33 | 798/825 | 96,7 |
| Europe & Central Asia | 53 | 1 272/1 325 | 96,0 |
| Middle East, North Africa, Afghanistan & Pakistan | 23 | 546/575 | 95,0 |
| East Asia & Pacific | 30 | 700/750 | 93,3 |

East Asia & Pacific ниже всех из-за микрогосударств Океании (занятость/безработица/налоги)
и зарплатных дыр; Ватикан (Europe & Central Asia) — самая дырявая страна (нет GDP, инфляции,
безработицы, HDI, налогов, зарплат, продолжительности жизни).

## Главные источники и метод

- **World Bank WDI API** (curl, URL запроса = source_url): население, ВВП/душу, инфляция,
  курс, безработица, занятость по отраслям, продолжительность жизни, рождаемость, убийства
  (UNODC), индекс цен. ⚠️ PA.NUS.PPPC.RF архивирован в WDI; использован преемник
  **PA.NUS.GDP.PLI** с тождественным определением (PPP-курс / рыночный курс, USA=100):
  США 2019 = 100,0, status=derived, метод в note каждой строки.
- **ILOSTAT rplumber API** (EAR_EMTM/EAR_EMTA/EAR_INEE и др.) + OECD average wages +
  Eurostat: медианная/средняя/минимальная зарплаты, брутто/месяц в местной валюте;
  пересчёты год→месяц, час→месяц, EUR/USD→LCU и в цены 2019 по CPI — status=derived, метод в note.
- **UNDP HDR** time-series (hdi_2019 из HDR 2023-24, пересмотренный ряд — помечено в note);
  **Henley Passport Index Q3, 2 июля 2019** (PDF через web.archive.org, 199 паспортов:
  Япония 189, США/Великобритания 183, Ватикан 148, Афганистан 25);
  **CIA World Factbook** JSON-зеркало: языки, религии, крупнейшие города;
  **SSA Social Security Programs Throughout the World 2018–2019**: возраст пенсии;
  **PwC Tax Summaries × Wikipedia-ревизия 31.12.2019**: НДС; **OECD Tax Database +
  Wikipedia-ревизия 31.12.2019 + EY Worldwide Personal Tax Guide 2019–20**: подоходный налог;
  **IMF WEO**: добивка инфляции/GDP/цен; **WHO GHE**: 34 оценки убийств (estimate, conf 0,3);
  Wikidata SPARQL: валюты (с историческими правками: HRV=HRK, SLE=SLL, CUB=CUP+CUC и т.д.).

## Самопроверка (волна G, `shards/_verify_G.csv/.md`)

Случайная стратифицированная выборка 5% строк с данными: N=230, seed=20261213, URL заново
запрошены. **Подтверждено 198/230 = 86,1%** (144 точно + 54 с округлением); среди строк,
чей источник удалось перечитать, **198/198 = 100%, расхождений значений — 0**. Не подтверждены
32 строки — все из-за анти-бот блокировок при перепроверке (Wikimedia HTTP 429: валюты,
налоги, НДС; ssa.gov HTTP 403: пенсии), а не из-за ошибок в значениях; мёртвых URL нет.
Оговорки перепроверки: PwC-URL по НДС — живая страница, привязка к 2019 держится на сверке
с Wikipedia-ревизией 2019 (в note); часть CIA-текстов дословно повторяет покорёженные места
зеркала (см. сомнительные №21–22).

## Невыполненное и причины (194 квотные дыры)

- **median_wage 52, mean_wage 39** — главная дыра трека. Сопоставимой брутто-медианы/месяц
  за 2015–2023 нет в ILOSTAT/OECD/Eurostat и открытых нац. источниках для большинства стран
  Ближнего Востока, части Африки, Азии и Океании. Среднюю вместо медианы не подставляли.
  Дозаполнение (F) закрыло лишь 2 медианы и 5 средних из 99 зарплатных дыр — способы исчерпаны
  без платных баз (WageIndicator microdata и т.п.).
- **min_wage 30** — в основном не дыра данных, а отсутствие института: национального
  законодательного минимума в 2019 не было (ARE, AUT, BRN, CHE, DJI, DNK, ERI, ETH, FIN,
  FSM, ITA, LCA, LIE, MDV, NAM, NOR, NRU, PRK, QAT, SAU, SGP, SOM, SSD, STP, SWE, TON,
  TUV, VAT, YEM, ZWE; коллективные договоры / секторные / кантональные / только госслужба).
  Оставлены not_found с объяснением в note, выдумывать не стали.
- **income_tax_top 21** (COM, DJI, ERI, FSM, GNB, KIR, MLI, NER, NRU, PLW, PRK, SDN, SLB,
  SOM, TGO, TKM, TLS, TON, TUV, VAT, WSM): только текущие слабые порталы без привязки
  к 2019 или противоречивые ставки. Все 22 первоначальные строки с year=2026 (PwC) заменены
  ставками 2019 (EY Guide 2019–20 и др.).
- **employment ×3 по 9** (AND, DMA, FSM, KNA, LIE, MCO, NRU, SMR, VAT) и **unemployment 5**
  (DMA, FSM, KNA, TUV, VAT): микрогосударства без LFS/ILO-модели; TUV сознательно не закрыт
  из-за противоречия источников (26,6% перепись 2017 против 8,5% HIES 2016).
- **homicide 4** (MHL, MCO, NRU, SMR; +TWN сверх квоты): нет UNODC/WHO в окне 2013–2022.
- **inflation 4** (CUB, MCO, PRK, VAT), **gdp_per_capita 2** (PRK, VAT), **fx 1** (PRK),
  **hdi 3** (MCO, PRK, VAT — UNDP не рассчитывает), **price_level 2** (CUB, PRK),
  **pension_age 2** (SOM, SSD — системы не действовали), **life/fertility по 1** (VAT).
  КНДР и Ватикан — принципиально закрытые/специфические случаи, честно not_found.

## 30 самых сомнительных значений

1. CAF life_expectancy = 31,53 (2019): WB реально отдаёт это при 52,3 (2018) и 50,6 (2020) — аномалия источника, в note предупреждение; для симулятора лучше заменить интерполяцией ~51,5 как estimate.
2. VEN median_wage = 2,5 VES (2017) при min_wage 11 250 000 — гиперинфляция/реденоминация, ряд несопоставим.
3. BRA vat_rate: единственная found-строка без value (value_low=17, value_high=20, ICMS по штатам) — потребитель получит NaN, если не читает low/high.
4. 34 homicide estimate по WHO GHE (modelled mortality, не регистрация UNODC), conf 0,3; крайности LSO=40,6 и PRK=4,2.
5. CIV income_tax_top = 60% (EY, шкала wage income; National Contribution и Tax on Salaries не добавлены).
6. COD income_tax_top = 40% при общем cap IPR 30% налогооблагаемого дохода.
7. CUB fx = 1 CUP/USD (официальный курс для госпредприятий; бытовой CADECA ~25).
8. MCO и VAT price_level — proxy Франции/Италии (MCO, вероятно, занижен).
9. XKX hdi = 0,776 — Global Data Lab SHDI estimate, не UNDP (сверх квоты).
10. KHM pension_age = 60 с year=2022 (схема NSSF стартовала в окт. 2022; в 2019 статутной пенсии не было).
11. MMR pension_age = 60 (SSA/ISSA 2018, но old-age branch тогда не внедрён).
12. LBR mean_wage: ILO USD 1 308,6/мес конвертирован в LRD и CPI-пересчитан — формальный survey mean выглядит завышенным (median<min у LBR тоже флаг).
13. QAT mean_wage — ILO помечает ряд как real values; ISR median — CBS через СМИ, conf 0,3.
14. Зарплаты 2022–2023 с CPI-пересчётом через гиперинфляцию (SDN: деление на ~28,9; GNQ, PLW, MOZ) — value_2019 чувствителен к индексу.
15. median<min у 14 стран (COD, DOM, GTM, HND, KEN, LBR, MDG, MHL, PAK, PRY, SEN, TUR, WSM, VEN) — несопоставимость охвата/лет/определений ILOSTAT, не обязательно ошибка.
16. mean<median у BEL (3 936<4 507), HRV, CZE, FIN, GIN, HUN, NOR, SWE — разные источники/охват средней (OECD) и медианы (ILOSTAT).
17. SGP largest_city_population 5 935 000 > population 5 703 569; MCO 39 000 > 38 109; VAT 1 000 > 543 — разные определения/годы CIA против WB.
18. AUS largest_city: по CIA-2020 Мельбурн впереди Сиднея (агломерации; помечено в note).
19. Языки/религии с годом оценки ≤2005 (MNG 1999, DMA/KNA 2001, UKR 2001 и др.) — доли могли заметно измениться к 2019.
20. QAT unemployment = 0,1%, KHM = 0,119% (ILO-модель) — методологически спорно низкие.
21. Покорёженные CIA-тексты зеркала: «Aranese speakers 5000%», GNQ «1994%», NGA «500%», SLB/TCD «120%», MKD «2002%» и подобные в languages/religions — транскрипция верна, семантика битая; перед использованием в симуляторе нужен парсер с чисткой.
22. PSE languages/religions — по CIA-записи West Bank (Gaza аналогична, помечено).
23. Pension крайности: LSO=70, NGA/SWZ/MWI=50 — по SSA, но режимы сильно различаются (не везде contributory old-age).
24. ISR pension 67/62 и MEX 65 — исправлены по Wikipedia-2019 против SSA (безусловная/неконтрибутивная пенсия у SSA); conf 0,3.
25. ARM income_tax_top = 36% (Wikipedia-2019) — возможно, включает соцплатежи; POL 32% без 4% solidarity levy выше 1 млн PLN (методология OECD Table I.7).
26. THA vat = 7% (эффективная, при статутных 10%); CAN vat = 5% (только федеральный GST, провинциальные налоги не включены); IND = 18% (общая ставка GST при нескольких плитах).
27. AGO vat = 14% введён 01.10.2019; JPN 10% и UZB 15%, LKA 8% — ставки на конец 2019 (прежние в note).
28. HDI значения — пересмотренный ряд HDR 2023-24, могут на ~0,001–0,01 отличаться от HDR 2020, который «видел» мир в 2019–2020.
29. SOM hdi = 0,380 за 2022 (UNDP; за 2019 не публиковался) — year честный, value_2019 пуст.
30. NRU country name «Naoero» — дословно из WB/countries.csv (не Nauru); потребителю нужен маппинг по iso3 в note, а не по имени.

## Рекомендации следующему сбору

Медианные зарплаты добирать из WageIndicator/национальных LFS-микроданных платно или вручную
по странам; CIA-тексты перепарсить с чисткой процентов; для Wikidata/Wikipedia/SSA сохранить
архивные снимки рядом с шардами (анти-бот мешает перепроверке); CAF life expectancy заменить
estimate-интерполяцией на стороне симулятора.
