# AI World — единая корзина и жильё 2019: финальный отчёт

Дата операции: 2026-12-13. Симулятор стартует 01.01.2019, поэтому все значения приведены к 2019 году в местной валюте.

## Итог

- Всего строк: **888** (блок A 480 + блок B 408).
- Блок A (единая корзина 60 позиций × 8 городов): found **433/480 = 90,2%** (квота ≥80% — выполнена), estimate 43, not_found 4.
- Блок B (жильё 12 показателей × 34 города): found **333/408 = 81,6%** (квота ≥70% — выполнена), estimate 72, not_found 3.
- Итого found 766/888 = 86,3%. Различных URL в строках данных: **497** (квота ≥250 — выполнена); в sources_log.csv 516 записей (включая источники low/high и CPI-индексов из note).
- Валидация скриптом assemble_validate.py: ошибок 0 (точные счётчики, нет дублей city+item_id внутри блока, у found/estimate есть http(s) URL и value_2019, not_found с пустыми значениями, estimate confidence ≤0,3, Numbeo-источники ≤0,4, low ≤ value_2019 ≤ high где задан диапазон). Вывод: validation_output.txt.

## Таблица город × блок (found/квота, % подтверждено URL)

| Город | Блок A found/60 | % A | Блок B found/12 | % B |
|---|---:|---:|---:|---:|
| Киев (Kyiv) | 54/60 | 90.0% | 9/12 | 75.0% |
| Варшава (Warsaw) | 53/60 | 88.3% | 10/12 | 83.3% |
| Берлин (Berlin) | 56/60 | 93.3% | 10/12 | 83.3% |
| Лондон (London) | 53/60 | 88.3% | 11/12 | 91.7% |
| Нью-Йорк (New York) | 51/60 | 85.0% | 10/12 | 83.3% |
| Токио (Tokyo) | 53/60 | 88.3% | 10/12 | 83.3% |
| Лиссабон (Lisbon) | 54/60 | 90.0% | 11/12 | 91.7% |
| Дубай (Dubai) | 59/60 | 98.3% | 11/12 | 91.7% |

Остальные города блока B:

| Город | Блок B found/12 | % | estimate | not_found |
|---|---:|---:|---:|---:|
| Львов (Lviv) | 9/12 | 75.0% | 3 | 0 |
| Одесса (Odesa) | 9/12 | 75.0% | 3 | 0 |
| Харьков (Kharkiv) | 7/12 | 58.3% | 5 | 0 |
| Днепр (Dnipro) | 9/12 | 75.0% | 3 | 0 |
| Краков (Krakow) | 12/12 | 100.0% | 0 | 0 |
| Мюнхен (Munich) | 11/12 | 91.7% | 1 | 0 |
| Прага (Prague) | 10/12 | 83.3% | 2 | 0 |
| Сан-Франциско (San Francisco) | 12/12 | 100.0% | 0 | 0 |
| Торонто (Toronto) | 12/12 | 100.0% | 0 | 0 |
| Стамбул (Istanbul) | 10/12 | 83.3% | 2 | 0 |
| Тбилиси (Tbilisi) | 9/12 | 75.0% | 3 | 0 |
| Тель-Авив (Tel Aviv) | 8/12 | 66.7% | 4 | 0 |
| Барселона (Barcelona) | 11/12 | 91.7% | 1 | 0 |
| Рим (Rome) | 11/12 | 91.7% | 1 | 0 |
| Париж (Paris) | 11/12 | 91.7% | 1 | 0 |
| Амстердам (Amsterdam) | 11/12 | 91.7% | 1 | 0 |
| Стокгольм (Stockholm) | 11/12 | 91.7% | 0 | 1 |
| Вильнюс (Vilnius) | 11/12 | 91.7% | 1 | 0 |
| Хургада (Hurghada) | 9/12 | 75.0% | 3 | 0 |
| Бангкок (Bangkok) | 7/12 | 58.3% | 5 | 0 |
| Москва (Moscow) | 12/12 | 100.0% | 0 | 0 |
| Минск (Minsk) | 9/12 | 75.0% | 3 | 0 |
| Шанхай (Shanghai) | 9/12 | 75.0% | 3 | 0 |
| Мумбаи (Mumbai) | 7/12 | 58.3% | 5 | 0 |
| Лагос (Lagos) | 5/12 | 41.7% | 7 | 0 |
| Сан-Паулу (Sao Paulo) | 9/12 | 75.0% | 3 | 0 |

## Метод и честность

- Работали 13 параллельных агентов по городам/группам + 2 агента второго прохода (Варшава; Лондон B и коммунальные группы east) + повторный агент по Токио после падения первого по rate limit.
- Кандидаты майнились из пула операции 12.12, но found ставился только после проверки URL поиском/открытием в этом запуске. Из-за общей квоты поиска (429) часть URL верифицирована по страницам результатов поиска (сниппетам), а не полным открытием страницы — это честно указано в accessed_note источников и в отчётах агентов. Это главное ограничение качества.
- Год 2019 напрямую где возможно; другой год пересчитан в value_2019 по официальному CPI с методом и URL индекса в note. Часть found — CPI-дефляция современных (вплоть до 2026) цен ритейлеров (Киев, Лиссабон, Дубай): формально по SPEC, но слабее прямого наблюдения 2019, confidence понижена и в note прямо указан год исходной цены.
- Numbeo использован только как запасной вариант: 126 строк упоминают Numbeo, из них 121 с confidence ≤0,4; 5 строк с confidence >0,4 упоминают Numbeo лишь как сравнение/источник value_high, основной источник у них не Numbeo (Berlin bread/gym/kindergarten, Lisbon beef high, Dubai cola).
- Национальный показатель вместо городского помечен в note, confidence ≤0,7. Цены объявлений помечены «asking, listings». value_low/value_high — только из источников, спреды не выдумывались.
- Второй проход: Варшава A 44→53 found, B 7→10 (в т.ч. 8 строк — национальный Numbeo 2021 с CPI-дефляцией, самые слабые found); Лондон B 8→11 (таблица QUB от 11.12.2019, Numbeo-подобная, conf 0,4; rent_3br — centre mean 3128 GBP, заметно выше городской медианы); коммунальные east 0/6→3 found + 3 estimate.

## Провалы

not_found всего 7:
- Берлин / cola_033l_shop: Searched Getränke Hoffmann KW40 2019 flyer, Aldi/REWE 2019 flyers, supermarktcheck history; no verified 2019 single 0.33 l can price (Aldi 1.25 l bottle 0.89 not convertible to can).
- Берлин / paracetamol_pack: Searched 2019 pharmacy prices/AVP history for paracetamol 500 mg 20 tablets; only current undated online prices (AVP 2.58-4.39) found, not usable as 2019 without dated source.
- Нью-Йорк / sunflower_oil_1l: Searched USDA 2019 sunflower seed/oil prices and US retailer listings; no reliable 2019 US/NYC retail price for 1 litre sunflower oil found; current prices not used due to post-2022 oil price spike
- Нью-Йорк / water_15l: Searched BLS average prices, PPI and retailer archives for 2019 bottled water 1.5 l; no reliable 2019 US/NYC retail price found
- Нью-Йорк / living_area_per_person_m2: Searched ACS 2019 NYC rooms/household size and average apartment size sources; found average unit sizes (~700 sq ft listings) but no reliable 2019 living area per person for NYC without inventing household-size assumptio
- Токио / living_area_per_person_m2: Searched 2018 Housing and Land Survey Tokyo tables (e-Stat, Tokyo Metropolitan) for floor area per person/dwelling; only table metadata found in search results, no readable Tokyo value. Not invented.
- Стокгольм / utilities_85m2_monthly: searched Eurostat 2019 energy prices (EUR only) and SCB rent incl heating; no opened SEK utilities source for 85 m2, no FX conversion invented

Города блока B ниже 70% found: Лагос 5/12 (41,7% — аренда и цена м² только estimate от исследований Ikeja/Lekki и Numbeo Nigeria), Харьков 7/12, Бангкок 7/12, Мумбаи 7/12 (58,3%), Тель-Авив 8/12 (66,7%). Общая квота блока B при этом выполнена с запасом.

Самые частые estimate-позиции: utilities_85m2_monthly ×26, rent_1br_outside_centre_monthly ×9, living_area_per_person_m2 ×9, realtor_commission ×6, rent_deposit_months ×6, rent_2br_monthly ×6, dentist_filling ×4, nanny_hour ×4, cleaning_hour ×4, rent_1br_centre_monthly ×4.
Типовые причины: нет датированного городского источника 2019 на коммунальные 85 м², площадь на человека, комиссию риелтора и депозит (обычай, не статистика), услуги (няня/уборка/стрижки) и технику в отдельных городах.
Семантические оговорки (подробно в note строк): Берлин kindergarten 23 € — только питание, публичная Kita бесплатна; Лондон dentist — NHS Band 2, не частный; Нью-Йорк обед/ужин — Restaurant Week prix-fixe без налога/чаевых, сигареты — законный минимум; Стокгольм аренда — регулируемая first-hand с отоплением; Дубай алкоголь — лицензированные магазины, газ — estimate от LPG; Тбилиси/Хургада/Минск аренда и покупка частично в USD (currency=USD, без молчаливой конвертации); Хургада — национальный Numbeo Египта (Каир-доминантный), вероятно завышает Хургаду.

## 30 самых сомнительных значений

Отсортированы по confidence (все estimate ≤0,3); причина — начало note строки, полный метод в CSV.

| Город | Позиция | value_2019 | Валюта | conf | Статус | Почему сомнительно (note) |
|---|---|---:|---|---:|---|---|
| Дубай | gas_m3_or_kwh | 4.6 | AED | 0.25 | estimate | Estimate: no piped household gas tariff found for Dubai (mostly electric cooking, LPG cylinders, central gas). Method: LPG 11kg cylinder 60 AED incl. VAT+delivery from 1 Oct 2020;  |
| Тбилиси | living_area_per_person_m2 | 22.5 |  | 0.25 | estimate | Estimate: average housing space ~22.5 m2 per capita at end of Soviet period (UNECE), no 2019 city series opened; carried forward. |
| Тель-Авив | living_area_per_person_m2 | 32 |  | 0.25 | estimate | Estimate: assumed avg dwelling ~105 m2 / CBS avg household 3.24 persons (2019) = ~32 m2/person, national. |
| Вильнюс | utilities_85m2_monthly | 157 | EUR | 0.25 | estimate | Estimate, national (not Vilnius): Lithuania 2019 household expenditure housing/water/electricity/gas 1577 EUR per capita/year minus imputed rent 710 = 867 EUR/person/year (still in |
| Хургада | utilities_85m2_monthly | 350 | EGP | 0.25 | estimate | Estimate: electricity 300-600 EGP + water 30-50 EGP in later guide, deflated for 2019 tariffs/AC use => ~350 EGP/mo for 85 m2. |
| Хургада | living_area_per_person_m2 | 22 |  | 0.25 | estimate | Estimate: assumed avg dwelling ~90 m2 / CAPMAS avg household 4.0 persons (3.9 urban) = ~22 m2/person, national. |
| Бангкок | living_area_per_person_m2 | 27 |  | 0.25 | estimate | Estimate: assumed avg dwelling ~75 m2 / avg household 2.8 persons (NSO SES 2015) = ~27 m2/person, national. |
| Лагос | utilities_85m2_monthly | 80000 | NGN | 0.25 | estimate | Numbeo fallback; estimate: 2026 Numbeo 223327 NGN (incl. generator-era costs) deflated by approx cumulative Nigeria CPI 2019-2026 (~180%) =80000; very uncertain |
| Киев | cola_033l_shop | 10 | UAH | 0.3 | estimate | Estimate: 2024 Coca-Cola 1.75 l = 47.41 UAH; per 0.33 l proportional 8.94, small-can premium assumed, CPI-deflated 2020-2024 (1.721) and rounded to 10 UAH; CPI https://index.minfin |
| Киев | meal_for_two_midrange | 600 | UAH | 0.3 | estimate | Estimate: source meal in average restaurant 200 UAH/person Oct 2019; 3 courses for two estimated at 3x single meal = 600 UAH |
| Киев | fastfood_combo | 85 | UAH | 0.3 | estimate | Estimate: Big Mac Ukraine Jul 2019 = 57 UAH (Jan 54); combo with fries+drink estimated +50% = 85 UAH |
| Киев | car_new_compact_vw_golf_class | 517000 | UAH | 0.3 | estimate | Estimate: used 2019 Golf listings 2026 around 14000-17181 USD; new 2019 Golf-class estimated 20000 USD x 25.85 UAH/USD avg 2019 = 517000 UAH; FX source https://www.rbc.ua/ukr/news/ |
| Киев | utilities_85m2_monthly | 2200 | UAH | 0.3 | estimate | Estimate: Kyiv resident report utilities 1-bedroom flat summer 700, winter up to 2000 UAH/month; scaled to 85 m2 and annualised (heating season ~6 months) gives about 2200 UAH/mont |
| Киев | primary_school_private_monthly | 15000 | UAH | 0.3 | estimate | Estimate: NV 2021 reports Kyiv parents ready to pay 15000 UAH/month, private schools up to 20000-30000; 2019 typical taken as 15000 (premium segment; no mid segment per source) |
| Варшава | haircut_women | 100.7 | PLN | 0.3 | estimate | method: current Warsaw women medium wash+cut+dry 150 deflated CPI factor ~1.49: 150/1.49=100.70; CPI GUS via https://dobrykalkulator.pl/kalkulator-inflacji-pln/ |
| Варшава | dentist_filling | 195 | PLN | 0.3 | estimate | method: current Warsaw medium composite filling 290 deflated CPI factor ~1.49: 290/1.49=195; CPI GUS via https://dobrykalkulator.pl/kalkulator-inflacji-pln/; no dated 2019 cennik f |
| Варшава | paracetamol_pack | 2.01 | PLN | 0.3 | estimate | 10 tablets 500mg; method current typical 2.99 deflated CPI factor ~1.49: 2.99/1.49=2.01; CPI GUS via https://dobrykalkulator.pl/kalkulator-inflacji-pln/ |
| Варшава | washing_machine | 1499.99 | PLN | 0.3 | estimate | method: archived model listing 1499.99 with 2019 reviews but price itself undated, so estimate |
| Варшава | fridge | 1673.34 | PLN | 0.3 | estimate | method: archived retailer offer Bosch fridge-freezer 354l 1673.34, date in listing 2019-11-20 but price dating ambiguous, so estimate |
| Варшава | nanny_hour | 20 | PLN | 0.3 | estimate | method: English-speaking expat nanny Warsaw 25 net/h in 2018 is premium; typical 2019 estimated 20, above 2019 minimum hourly 14.70 |
| Варшава | cleaning_hour | 26.85 | PLN | 0.3 | estimate | method: current Warsaw private home help median offer 40/h deflated CPI factor ~1.49: 40/1.49=26.85; CPI GUS via https://dobrykalkulator.pl/kalkulator-inflacji-pln/; no dated 2019  |
| Берлин | doctor_private_visit | 30.82 | EUR | 0.3 | estimate | Method: sum of national private fee items at standard 2.3x factor: GOÄ 3 in-depth consultation 20.10 + GOÄ 1/5 consultation/examination 10.72 = 30.82. Actual private invoices often |
| Берлин | nanny_hour | 11.5 | EUR | 0.3 | estimate | Method: midpoint of hourly wage offered by a Berlin family Jan 2019 (8-15 EUR/h) = 11.50. Agency nanny gross wages were higher (16-21 in later listings). |
| Лондон | rice_1kg | 1.24 | GBP | 0.3 | estimate | Estimate: London list rice 1.25 GBP/kg (2020) backcast to 2019: 1.25*107.8/108.7=1.24. ONS CPI annual avg 2015=100: 2018=105.9, 2019=107.8, 2020=108.7 (https://inflationrecord.com/ |
| Лондон | sunflower_oil_1l | 1.1 | GBP | 0.3 | estimate | Estimate: own-brand sunflower oil 1L averaged 1.14 GBP in Jan 2022 (1.26 after +12p rise); 2019 taken as 1.10, consistent with Jan 2018 guide '1L bottles less than 1.40 GBP' (https |
| Лондон | beer_05l_shop | 1.0 | GBP | 0.3 | estimate | Estimate: cheapest normal-strength beer in England 4x440ml=2.15 GBP (=0.61 per 0.5L multipack) and 2019 Hansard noted supermarket pint under 1 GBP; typical single 0.5L taken as 1.0 |
| Лондон | meal_for_two_midrange | 65 | GBP | 0.3 | estimate | Estimate: mid-range 3 courses about 30 GBP/person (starter 6 + main 18 + dessert 6, 2019 London anecdote https://www.pistonheads.com/gassing/topic.asp?h=0&f=192&t=1824039&i=20) plu |
| Лондон | utilities_85m2_monthly | 135.0 | GBP | 0.3 | estimate | Estimate: time-weighted Ofgem typical dual-fuel cap 2019 ((1137*3+1254*6+1179*3)/12=1205 GBP/yr) + average water/sewerage bill 415 GBP/yr 2019/20 England & Wales (https://water.org |
| Лондон | haircut_men | 15.3 | GBP | 0.3 | estimate | Estimate: ONS UK average men's haircut 16.03 GBP Jan 2021 backcast about 5% for 2019-2020 hairdressing inflation (2.6% in 2019) to 15.30 GBP for 2019. UK national, not London. |
| Лондон | sneakers_nike | 70 | GBP | 0.3 | estimate | Estimate: Nike Air Force 1 listed at 90 USD in Sep 2019; converted at about 1.28 USD/GBP = 70 GBP. No exact 2019 UK retail price found. |

## Файлы

- blockA_unified_basket_2019.csv — 480 строк; blockB_housing_2019.csv — 408 строк; sources_log.csv — 516 источников; parts/ — исходные файлы агентов и их генераторы; assemble_validate.py + validation_output.txt + validation.json — сборка и валидация; SPEC.md — спецификация.
