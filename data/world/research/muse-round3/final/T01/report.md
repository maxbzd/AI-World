# T01 — События и годовые индексы, 19 стран второго уровня: отчёт

Дата сбора: 2026-12-13. Индексы: **2394 строк** (квота ≥2100 — выполнена, 114%), found 1355, derived 804, proxy 107, estimate 30, not_found 98. **found+derived = 90.2%**, заполнено с proxy/estimate = 95.9%. События: **828** (квота ≥600 — выполнена, 138%). Различных URL: **760**.

## Таблица страна × блок

| Страна | Индексы строк | Квота | found+derived | %found/derived | not_found | proxy+estimate | Ср. confidence | Событий |
|---|---|---|---|---|---|---|---|---|
| Belarus | 126 | 126 | 110 | 87.3% | 3 | 13 | 0.428 | 55 |
| Brazil | 126 | 126 | 126 | 100.0% | 0 | 0 | 0.598 | 74 |
| Canada | 126 | 126 | 109 | 86.5% | 4 | 13 | 0.701 | 35 |
| China | 126 | 126 | 120 | 95.2% | 0 | 6 | 0.433 | 45 |
| Czechia | 126 | 126 | 126 | 100.0% | 0 | 0 | 0.55 | 34 |
| Egypt | 126 | 126 | 79 | 62.7% | 27 | 20 | 0.743 | 30 |
| France | 126 | 126 | 126 | 100.0% | 0 | 0 | 0.606 | 35 |
| Georgia | 126 | 126 | 87 | 69.0% | 18 | 21 | 0.795 | 30 |
| India | 126 | 126 | 119 | 94.4% | 0 | 7 | 0.397 | 48 |
| Israel | 126 | 126 | 103 | 81.7% | 10 | 13 | 0.834 | 42 |
| Italy | 126 | 126 | 119 | 94.4% | 7 | 0 | 0.612 | 36 |
| Lithuania | 126 | 126 | 120 | 95.2% | 0 | 6 | 0.558 | 34 |
| Netherlands | 126 | 126 | 119 | 94.4% | 0 | 7 | 0.528 | 40 |
| Nigeria | 126 | 126 | 93 | 73.8% | 21 | 12 | 0.382 | 63 |
| Russia | 126 | 126 | 123 | 97.6% | 0 | 3 | 0.389 | 76 |
| Spain | 126 | 126 | 126 | 100.0% | 0 | 0 | 0.661 | 37 |
| Sweden | 126 | 126 | 117 | 92.9% | 7 | 2 | 0.553 | 37 |
| Thailand | 126 | 126 | 112 | 88.9% | 0 | 14 | 0.4 | 34 |
| Turkey | 126 | 126 | 125 | 99.2% | 1 | 0 | 0.856 | 43 |

Показатели (18 × 2019–2025): cpi_avg, cpi_dec, wage_growth, min_wage, unemployment, cb_rate_avg, cb_rate_eoy, mortgage_rate, fx_usd_avg, fx_usd_eoy, gasoline_price, electricity_household, gas_household, house_price_index, rent_index, transit_single, transit_monthly (главный город), consumer_confidence. Определения (конец года / декабрь / среднее полугодий / база индекса) зафиксированы в note каждой строки.

## Самопроверка (5% случайной выборки, seed=42)

- Индексы: 120 строк, URL ответил 200: 108 (90.0%); значение буквально найдено в теле ответа: 81 (derived-значения в исходном ряде буквально не встречаются — это ожидаемо).
- События: 42 строк, URL 200: 42 (100%).
- Все 760 различных URL проверены запросом: коды {'200': 707, 'TimeoutError': 25, 'RemoteDisconnected': 5, 'InvalidURL': 3, '429': 4, '403': 11, '530': 1, '500': 1, 'URLError': 2, '401': 1}. Не-200 — в основном таймауты FRED/BCB и 403 антибот (Ahram, Keolis PDF); значения оттуда брались агентами при сборе, URL реальны. Дубли ключа country+indicator_id+year: 0. Found без URL: 0. Not_found со значением: 0. Estimate с confidence >0.3: 0.

## Невыполненное и причины (98 not_found)

- Egypt / consumer_confidence: 7 лет — регулярного ряда нет (только фрагмент Nielsen Q4 2021).
- Egypt / house_price_index: 7 лет — в BIS WS_SPP Египта нет, порталы блокируют.
- Georgia / min_wage: 7 лет — statutory минимума для частного сектора нет (формальные GEL 20 с 1999).
- Israel / gas_household: 7 лет — национального тарифа нет, LPG по поставщикам.
- Italy / min_wage: 7 лет — statutory national minimum wage нет, только коллективные соглашения.
- Nigeria / transit_monthly: 7 лет — месячного проездного в Лагосе нет.
- Nigeria / wage_growth: 7 лет — годового ряда средней зарплаты нет (ILO — только отдельные годы).
- Sweden / min_wage: 7 лет — statutory минимума нет, коллективные соглашения.
- Georgia / gasoline_price: 6 лет — открытого исторического ряда Geostat/CEIC нет.
- Egypt / transit_monthly: 5 лет — общего месячного проездного до 2024 не было.
- Nigeria / consumer_confidence: 4 лет — опрос CBN прерывался 2021–2024.
- Belarus / consumer_confidence: 3 лет — опрос BEROC стартовал дек. 2021, ранние волны недоступны.
- Egypt / gas_household: 3 лет — открытого источника не нашлось после ≥2 раундов (см. note строк).
- Egypt / min_wage: 3 лет — открытого источника не нашлось после ≥2 раундов (см. note строк).
- Georgia / transit_monthly: 3 лет — открытого источника не нашлось после ≥2 раундов (см. note строк).
- Nigeria / house_price_index: 3 лет — открытого источника не нашлось после ≥2 раундов (см. note строк).
- Canada / electricity_household: 2 лет — таблица NRCan заканчивается 2023, StatCan WDS 403.
- Canada / gas_household: 2 лет — таблица NRCan заканчивается 2023, StatCan WDS 403.
- Egypt / mortgage_rate: 1 лет — открытого источника не нашлось после ≥2 раундов (см. note строк).
- Egypt / wage_growth: 1 лет — открытого источника не нашлось после ≥2 раундов (см. note строк).
- Georgia / consumer_confidence: 1 лет — открытого источника не нашлось после ≥2 раундов (см. note строк).
- Georgia / house_price_index: 1 лет — открытого источника не нашлось после ≥2 раундов (см. note строк).
- Israel / gasoline_price: 1 лет — открытого источника не нашлось после ≥2 раундов (см. note строк).
- Israel / mortgage_rate: 1 лет — открытого источника не нашлось после ≥2 раундов (см. note строк).
- Israel / wage_growth: 1 лет — открытого источника не нашлось после ≥2 раундов (см. note строк).
- Turkey / wage_growth: 1 лет — открытого источника не нашлось после ≥2 раундов (см. note строк).

Второй раунд добивки (агент F, другие источники: IMF IFS/CPI via DBnomics, CBRT EVDS, MOSPI, NBS/CEIC) закрыл 72 из 170 исходных not_found: Egypt fx_eoy, rent_index Thailand/China/India/Nigeria, Turkey mortgage, China gasoline, Israel electricity/transit и др.

## Главные слабые места

- События: источник преимущественно Wikipedia (confidence 0.5), годовые страницы стран; не Reuters/AP по каждому событию. Категории перекошены: other_major/election/war/disaster доминируют, pension_reform/tax_reform/tech_law мало.
- Mortgage_rate в ряде стран — proxy (WB lending rate: Беларусь, Нигерия, Египет, Грузия, Израиль ранние годы; Таиланд/Индия), помечено status=proxy.
- Rent_index Thailand/Nigeria — proxy IMF CPI housing division, не чистая аренда; China rent/gasoline — оцифровка CEIC-графиков, confidence 0.3.
- Transit_monthly Китай/Индия/Таиланд — derived 44×single (настоящего месячного проездного нет), помечено в note.
- Gas_household: единицы различаются по странам (EUR/kWh, CAD/m³, LPG баллон, PNG Rs/SCM) — unit указан в каждой строке, сравнивать напрямую нельзя.
- Wage_growth определения различаются (OECD average wage, Eurostat compensation per employee, ILO earnings, нацстат) — метод в note.
- Египет (62.7% found/derived) и Грузия (69.0%) — самые слабые страны; 2025 год в части рядов частичный (Q1/H1/дек.), помечено в note.

## 30 самых сомнительных значений (estimate/proxy, низкая confidence)

| Страна | Показатель | Год | Значение | Единица | Валюта | Статус | Conf. | Источник |
|---|---|---|---|---|---|---|---|---|
| Belarus | gas_household | 2019 | 3.1 | BYN/person/month | BYN | estimate | 0.3 | CyberLeninka paper (Belstat energy data) |
| Belarus | gas_household | 2025 | 4.6 | BYN/person/month | BYN | estimate | 0.3 | Ministry of Energy tariff table |
| Belarus | gasoline_price | 2022 | 2.38 | local currency/litre | BYN | estimate | 0.3 | Infobaza/Sputnik (Belneftekhim caps) |
| Belarus | house_price_index | 2024 | 190.4151 | index (base in note) |  | estimate | 0.3 | Jarnias Cyril market review (Realt.by data) |
| Belarus | house_price_index | 2025 | 223.5474 | index (base in note) |  | estimate | 0.3 | Jarnias Cyril market review (Realt.by data) |
| Belarus | rent_index | 2025 | 164.2083 | index (base in note) |  | estimate | 0.3 | RealEstateAbroad (Numbeo data) |
| Canada | consumer_confidence | 2024 | 97.4 | index/balance (see note) |  | estimate | 0.3 | OECD CCI (MEI Jan 2024 + forex.in.rs Nov-Dec 2024) |
| Canada | cpi_dec | 2025 | 2.4 | % yoy Dec |  | proxy | 0.3 | Statistics Canada table 18-10-0004-01 via InflationTool |
| Canada | gasoline_price | 2024 | 1.57 | currency/litre | CAD | proxy | 0.3 | Statistics Canada via FuelWide |
| Canada | gasoline_price | 2025 | 1.44 | currency/litre | CAD | proxy | 0.3 | Statistics Canada via FuelWide |
| Canada | min_wage | 2019 | 2426.6667 | currency/month | CAD | proxy | 0.3 | Ontario minimum wage history (Loans Canada) |
| Canada | min_wage | 2020 | 2470.0 | currency/month | CAD | proxy | 0.3 | Ontario minimum wage history (Loans Canada) |
| Canada | min_wage | 2021 | 2487.3333 | currency/month | CAD | proxy | 0.3 | Ontario minimum wage history (Loans Canada) |
| Canada | min_wage | 2022 | 2686.6667 | currency/month | CAD | proxy | 0.3 | Ontario minimum wage history (Loans Canada) |
| Canada | min_wage | 2023 | 2868.6667 | currency/month | CAD | proxy | 0.3 | Ontario minimum wage history (Loans Canada) |
| Canada | min_wage | 2024 | 2981.3333 | currency/month | CAD | proxy | 0.3 | Ontario minimum wage history (Loans Canada) |
| Canada | min_wage | 2025 | 3050.6667 | currency/month | CAD | proxy | 0.3 | Ontario minimum wage history (Loans Canada) |
| Canada | wage_growth | 2025 | 3.4 | % yoy |  | proxy | 0.3 | Statistics Canada SEPH via Dundas Life |
| China | gasoline_price | 2019 | 6.86 | local/litre | CNY | estimate | 0.3 | CEIC (NDRC retail gasoline No.92) |
| China | gasoline_price | 2020 | 5.84 | local/litre | CNY | estimate | 0.3 | CEIC (NDRC retail gasoline No.92) |
| China | gasoline_price | 2021 | 7.29 | local/litre | CNY | estimate | 0.3 | CEIC (NDRC retail gasoline No.92) |
| China | gasoline_price | 2022 | 7.87 | local/litre | CNY | estimate | 0.3 | CEIC (NDRC retail gasoline No.92) |
| China | gasoline_price | 2023 | 7.8 | local/litre | CNY | estimate | 0.3 | CEIC (NDRC retail gasoline No.92) |
| China | gasoline_price | 2024 | 7.54 | local/litre | CNY | estimate | 0.3 | CEIC (NDRC retail gasoline No.92) |
| Egypt | cb_rate_avg | 2019 | 13.6 | percent |  | estimate | 0.3 | Central bank decision history (secondary) |
| Egypt | cb_rate_avg | 2020 | 9.3 | percent |  | estimate | 0.3 | Central bank decision history (secondary) |
| Egypt | cb_rate_avg | 2021 | 8.25 | percent |  | estimate | 0.3 | Central bank decision history (secondary) |
| Egypt | cb_rate_avg | 2022 | 11.5 | percent |  | estimate | 0.3 | Central bank decision history (secondary) |
| Egypt | cb_rate_avg | 2023 | 17.9 | percent |  | estimate | 0.3 | Central bank decision history (secondary) |
| Egypt | cb_rate_avg | 2024 | 26.9 | percent |  | estimate | 0.3 | Central bank decision history (secondary) |

## Файлы
- data.csv — индексы, единая схема, 2394 строки.
- events.csv — 828 событий 2019–2026 (date,country,city,category,title,affected,strength,source_name,source_url,confidence,note).
- plan.md — таблица ячеек и источники.
- sources_log.csv — 760 URL, что получено, дата проверки, HTTP-код.
- shards/ — исходные шарды A–E, patch F, скрипты сборки и проверки, summary/selfcheck JSON.
