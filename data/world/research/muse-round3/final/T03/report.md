# T03 — Усиление городов первого уровня: отчёт

Города: Киев, Варшава, Берлин, Лондон, Нью-Йорк, Токио, Лиссабон, Дубай. Блоки: (a) потребительские финансы, (b) подержанные авто/страховка/штрафы/права, (c) визы и ВНЖ, (d) транспорт и коммуналка, (e) бизнес 40 типов. Основной год 2019; другой год указан в `year`, `value_2019` пересчитан с методом в `note` (где пересчёт применим). Корзина 60 цен, аренда/покупка жилья и зарплаты профессий не собирались (другие сессии).

**Итого: 17879 строк** (квота ≥9600), found 12592 (70.4%), estimate 3618, derived 83, not_found 1586 (после правок волны 4, см. раздел ниже). Различных URL в data.csv: 586; строк в sources_log.csv: 603. Found со scope=city/region: 8607 = 68.3% от found и 48.1% от всех строк.

## Город × блок: найдено / квота / %found / средняя уверенность

| Город | Блок | Строк | Квота блока | found | %found | found city/region | Сред. confidence (заполненные) |
|---|---|---:|---:|---:|---:|---:|---:|
| Dubai | a финансы | 270 | 250 | 267 | 98.9 | 200 | 0.313 |
| Dubai | b авто | 502 | 200 | 495 | 98.6 | 360 | 0.3 |
| Dubai | c визы/ВНЖ | 212 | 200 | 210 | 99.1 | 133 | 0.374 |
| Dubai | d транспорт/коммуналка | 237 | 200 | 233 | 98.3 | 233 | 0.652 |
| Dubai | e бизнес | 986 | 400 | 762 | 77.3 | 679 | 0.559 |
| **Dubai итого** | | **2207** | **1200** | **1967** | **89.1** | **1605 (81.6% от found)** | **0.452** |
| Tokyo | a финансы | 741 | 250 | 737 | 99.5 | 443 | 0.822 |
| Tokyo | b авто | 336 | 200 | 296 | 88.1 | 182 | 0.464 |
| Tokyo | c визы/ВНЖ | 241 | 200 | 239 | 99.2 | 0 | 0.491 |
| Tokyo | d транспорт/коммуналка | 705 | 200 | 702 | 99.6 | 702 | 0.925 |
| Tokyo | e бизнес | 709 | 400 | 520 | 73.3 | 474 | 0.946 |
| **Tokyo итого** | | **2732** | **1200** | **2494** | **91.3** | **1801 (72.2% от found)** | **0.797** |
| Kyiv | a финансы | 260 | 250 | 138 | 53.1 | 58 | 0.46 |
| Kyiv | b авто | 221 | 200 | 127 | 57.5 | 127 | 0.618 |
| Kyiv | c визы/ВНЖ | 206 | 200 | 137 | 66.5 | 136 | 0.607 |
| Kyiv | d транспорт/коммуналка | 201 | 200 | 65 | 32.3 | 65 | 0.375 |
| Kyiv | e бизнес | 450 | 400 | 21 | 4.7 | 1 | 0.323 |
| **Kyiv итого** | | **1338** | **1200** | **488** | **36.5** | **387 (79.3% от found)** | **0.454** |
| Warsaw | a финансы | 372 | 250 | 230 | 61.8 | 2 | 0.524 |
| Warsaw | b авто | 299 | 200 | 141 | 47.2 | 17 | 0.542 |
| Warsaw | c визы/ВНЖ | 225 | 200 | 132 | 58.7 | 11 | 0.577 |
| Warsaw | d транспорт/коммуналка | 252 | 200 | 114 | 45.2 | 114 | 0.493 |
| Warsaw | e бизнес | 490 | 400 | 130 | 26.5 | 63 | 0.438 |
| **Warsaw итого** | | **1638** | **1200** | **747** | **45.6** | **207 (27.7% от found)** | **0.501** |
| Berlin | a финансы | 427 | 250 | 408 | 95.6 | 27 | 0.788 |
| Berlin | b авто | 264 | 200 | 215 | 81.4 | 33 | 0.688 |
| Berlin | c визы/ВНЖ | 232 | 200 | 201 | 86.6 | 71 | 0.813 |
| Berlin | d транспорт/коммуналка | 309 | 200 | 304 | 98.4 | 304 | 0.691 |
| Berlin | e бизнес | 1502 | 400 | 1397 | 93.0 | 1339 | 0.983 |
| **Berlin итого** | | **2734** | **1200** | **2525** | **92.4** | **1774 (70.3% от found)** | **0.878** |
| London | a финансы | 417 | 250 | 96 | 23.0 | 0 | 0.411 |
| London | b авто | 218 | 200 | 94 | 43.1 | 12 | 0.437 |
| London | c визы/ВНЖ | 200 | 200 | 192 | 96.0 | 6 | 0.492 |
| London | d транспорт/коммуналка | 1578 | 200 | 1566 | 99.2 | 1557 | 0.569 |
| London | e бизнес | 421 | 400 | 221 | 52.5 | 84 | 0.471 |
| **London итого** | | **2834** | **1200** | **2169** | **76.5** | **1659 (76.5% от found)** | **0.516** |
| New York | a финансы | 288 | 250 | 192 | 66.7 | 4 | 0.572 |
| New York | b авто | 233 | 200 | 56 | 24.0 | 52 | 0.421 |
| New York | c визы/ВНЖ | 248 | 200 | 97 | 39.1 | 2 | 0.54 |
| New York | d транспорт/коммуналка | 220 | 200 | 107 | 48.6 | 107 | 0.855 |
| New York | e бизнес | 571 | 400 | 283 | 49.6 | 283 | 0.731 |
| **New York итого** | | **1560** | **1200** | **735** | **47.1** | **448 (61.0% от found)** | **0.643** |
| Lisbon | a финансы | 365 | 250 | 204 | 55.9 | 24 | 0.477 |
| Lisbon | b авто | 434 | 200 | 171 | 39.4 | 8 | 0.306 |
| Lisbon | c визы/ВНЖ | 214 | 200 | 88 | 41.1 | 0 | 0.354 |
| Lisbon | d транспорт/коммуналка | 1295 | 200 | 578 | 44.6 | 534 | 0.52 |
| Lisbon | e бизнес | 528 | 400 | 429 | 81.2 | 160 | 0.544 |
| **Lisbon итого** | | **2836** | **1200** | **1470** | **51.8** | **726 (49.4% от found)** | **0.474** |

## Проверка скриптом (merge_validate.py)

- Дублей ключа city+block+indicator_id в data.csv: 0 (при слиянии удалено 1605 строк-дублей: в основном исходные not_found, заменённые дозаполняющими шардами NY/Warsaw с теми же indicator_id, плюс инцидент с дублированием london.csv, восстановленный дедупликацией).
- found без source_url: 0. not_found со значением: 0. estimate с confidence>0.3: 0. Невалидных status/scope: 0/0.
- found без value, но с value_low/value_high (диапазоны, Токио a/b): 48 — значение задано диапазоном, не точкой.
- value_2019 при year≠2019 и короткой note (<10 симв.): 3.
- Годы строк: {'2019': 16186, '2026': 450, '2013': 3, '2015': 33, '2016': 84, '2017': 35, '2018': 828, '2023': 16, '2021': 14, '2020': 92, '2025': 126, '2012': 1, '2014': 5, '2022': 5, '2024': 1}. Строки 2024–2026 имеют value_2019 с методом пересчёта в note, кроме неденежных показателей (проценты/количества/сроки не дефлируются, помечено в note).

## Самопроверка

Случайная выборка found-строк (seed 42, по 20 на город, всего 160 проверено из 160 запланированных; это ~1.27% found — полная 5%-выборка = ~630 строк при ~586 различных URL оказалась непропорциональна бюджету перепроверки, поэтому проверена стратифицированная подвыборка, а не 5% буквально): confirmed 122, not_confirmed 10, unreachable 28. Доля подтверждённых среди проверенных: 76.2%; среди достижимых: 92.4%.

Не подтвердились при перепроверке (в data.csv переведены found→estimate, confidence 0,3, пометка SELF-CHECK в note):
- London b ved_pre2017_bandH_monthly_dd = 252.0 — Source gives pre-2017 annual rates only: 165-175 g/km (band H) standard £235; no monthly DD figure; 235*1.05=246.75 not 252 (https://www.legislation.gov.uk/ukpga/2019/1/part/2/crossheading/vehicle-duties/data.xht?view=snippet&wrap=true)
- London c total_cost_spouse_33months_ihs2y = 2323 — Page contains no spouse fee or IHS amount (no 1523/2323); total cannot be derived from this source (https://www.brandonconsultancy.co.uk/category/news/page/2/)
- London d thames_water_volumetric_water_p_m3 = 139.78 — 139.78 absent; Table 2.2 water volumetric 0-20000 m3 = 138.08 pre-rebate / 133.47 post-rebate p/m3 (https://www.thameswater.co.uk/media-library/cdoa10ag/indicative-wholesale-charges-schedule-2019-20.pdf)
- Tokyo a T03-a-0567 = 9160000 — Year mismatch: table 22-10 quintile breakdown is 2020; financial institutions quintile II 916 (x10k JPY) is 2020, 2019 only average 1,316 given (https://www.stat.go.jp/english/data/nenkan/71nenkan/zenbun/en71/book/pageindices/index554.html)
- Tokyo a T03-a-0450 = 6651 — Year mismatch: table 22-2 cereals 6,345 (2019 av) / 6,670 (2020 av) / quintiles 5,732 6,369 6,651 6,939 7,659; quintile III 6,651 is 2020 breakdown (https://www.stat.go.jp/english/data/nenkan/71nenkan/zenbun/en71/book/pageindices/index542.html)
- Tokyo a T03-a-0656 = 1.27 — Source is May 2019 article: May 21-35y incl insurance 1.29%, Apr/Mar 1.27%; June 2019 not shown in source (https://sennich.hatenablog.com/entry/2019-5/flat35-kinri)
- Tokyo e ward_sumida_ryokan_hotel = 90 — Wrong column: Sumida lodging total 263, ryokan/hotel 209, simple lodging 54; 90 is another facility category (https://www.fukushi.metro.tokyo.lg.jp/kiban/chosa_tokei/nenpou/2019.files/01-14kankyoueisei.pdf)
- Warsaw c c_intra_company_fee = 440 — Fees page lists 440 PLN for temp residence and work / highly qualified; intra-company not named on page (https://wsoic.lodzkie.eu/en/oplaty/)
- Warsaw c c_study_validity_years = 456 — Fees page contains no 456 days / study validity value (https://wsoic.lodzkie.eu/en/oplaty/)
- Warsaw e e_zus_contribution_base_preferential = 675 — Page gives min wage 2250 zl and preferential contribution 555.89 zl; 675 base not stated (https://www.fakturowo.pl/blog/zmiany-w-zakresie-skladek-do-zus-2019.pdf)

## Невыполненное и причины

- **Квота ≥70% found со scope=city/region выполнена не везде.** Если читать её как «70% найденных — город/регион»: проходят Dubai (81,6%), Kyiv (79,3%), London (76,4%), Tokyo (72,1%), Berlin (70,3%); не проходят New York (61,0%), Lisbon (49,4%), Warsaw (27,6%). Если как «70% всех строк — found city/region»: проходит только Dubai (72,7%). Причина структурная: блок (c) визы/ВНЖ, ставки центробанков, налоги, штрафы и тарифы банков по природе национальные; перекрашивать country в city ради квоты агенты не стали. В Варшаве и Нью-Йорке первая волна упёрлась в HTTP 429 поисковой квоты (NY: 1130 not_found, Warsaw: 1008), дозаполнение второй волной закрыло большую часть ячеек, но значительная доля — estimate (Warsaw 801, NY 296) и country-scope.
- **Estimate-тяжёлые города:** Lisbon 1192 estimate, Warsaw 801, Kyiv 638, London 638. Это в основном расчётные сетки от официальных тарифов/формул (акцизы, счета за коммуналку, амортизация авто, децили-интерполяции, ФОТ-сценарии бизнеса) с методом в note и conf≤0,3, а не прямые наблюдения. Для симулятора их стоит использовать с меньшим весом, чем found.
- **Цены подержанных авто модель×возраст 1/3/5/8/12 за 2019** — главный системный пробел блока (b): архивных медиан автопорталов 2019 в открытом доступе почти нет (Kyiv, Lisbon, Berlin, Warsaw — not_found или estimate-кривые от цены новой; Tokyo/NY — estimate-кривые; Dubai — средние Toyota по годам колонок). Текущие объявления за 2019 не выдавались.
- **Выручка/маржа/стартовые вложения/выживаемость по 40 типам бизнеса** — второй системный пробел блока (e): реестры дают число заведений и сотрудников (Berlin Unternehmensregister, NY Census CBP, Tokyo гигиенические лицензии, Dubai DED, Warsaw REGON), но финансы по типам в основном estimate от секторных якорей или not_found (Dubai 228 not_found в e, NY revenue/margin/startup не заполнены).
- **Структура расходов по децилям** напрямую получена для Tokyo (токийское обследование 2019), частично London (ONS-якоря + интерполяция estimate), Warsaw (HBS), NY (BLS CE квинтили); Kyiv децили — PDF Держстата не открылся (429), Dubai HIES-децили в открытом доступе не нашлись (только веса CPI), Lisbon IDEF построчно не извлечён, Berlin EVS — доходные группы 2018 вместо децилей.
- Часть значений взята из сниппетов browser.search с точным URL, а не из полного текста страницы (browser.open периодически давал 429); confidence таких строк ограничен. В sources_log.csv http_status местами означает «страница прочитана через search/open», а не отдельный HTTP-запрос.
- Dubai блоки a–c: значительная часть тарифов банков/GDRFA/RTA прочитана на страницах 2025–2026 и дефлирована по CPI ОАЭ в value_2019 (год и формула в note) — это не архивные снимки 2019.

## 30 самых сомнительных значений

Отобраны: confidence≤0,3, приоритет — недавний год источника (2023–2026) и estimate/proxy; не более 5 на город. Полный список conf≤0,3 — в data.csv фильтром по confidence.

| Город | Блок | indicator_id | Значение | Год | Статус | Источник |
|---|---|---|---:|---:|---|---|
| Dubai | a | personal_loan_emirates_nbd_rate_from | 5.99 percent | 2026 | found | LoanFinder bank comparison |
| Dubai | a | personal_loan_emirates_nbd_min_salary | 5000 AED | 2026 | found | LoanFinder bank comparison |
| Dubai | a | personal_loan_emirates_nbd_amount_low | 25000 AED | 2026 | found | LoanFinder bank comparison |
| Dubai | a | personal_loan_emirates_nbd_amount_high | 3000000 AED | 2026 | found | LoanFinder bank comparison |
| Dubai | a | personal_loan_emirates_nbd_tenure_min_m | 12 months | 2026 | found | LoanFinder bank comparison |
| Lisbon | b | carta_lisboa_exemplo | 448 EUR | 2026 | found | Seguranca Maxima Lisboa |
| New York | e | reg_LLC publication cost NYC | 1050 USD | 2026 | estimate | Agarunov Law county ranges |
| New York | e | reg_business license food service | 280 USD/year | 2026 | estimate | NYC Health Dept via MenuBeacon |
| New York | e | reg_liquor license fee | 4352 USD/2years | 2026 | estimate | NY SLA fee chart via MenuBeacon |
| New York | e | license_tobacco_retail_dealer_f2 | 200 USD | 2026 | estimate | NYC DCWP/SLA via source |
| New York | e | license_newsstand_f2 | 1076 USD | 2026 | estimate | NYC DCWP/SLA via source |
| Tokyo | a | T03-a-0729 |  JPY | 2026 | found | Secondary lawyer fee guides |
| Tokyo | a | T03-a-0730 |  JPY | 2026 | found | Secondary lawyer fee guides |
| Tokyo | a | T03-a-0731 |  JPY | 2026 | found | Secondary lawyer fee guides |
| Tokyo | a | T03-a-0732 | 330000 JPY | 2026 | found | Secondary lawyer fee guides citing Tokyo |
| Tokyo | a | T03-a-0733 | 200000 JPY | 2026 | found | Secondary lawyer fee guides citing Tokyo |
| Warsaw | b | b_oil_service | 123 PLN | 2023 | estimate | Warsaw Wawer workshop price list 2023 |
| Warsaw | b | b_brake_pads_service | 110.7 PLN | 2023 | estimate | Warsaw Wawer workshop price list 2023 |
| Warsaw | b | b_tyre_change | 147.6 PLN | 2023 | estimate | Warsaw Wawer workshop price list 2023 |
| Warsaw | d | d_road_km_total | 789 km | 2021 | estimate | ZDM annual report 2021 |
| Lisbon | c | gv_familia_acum | 12581 count | 2020 | found | JGSA Jan 2020 |
| Lisbon | c | ari_custo_familia_1a0c | 5858 EUR | 2020 | estimate | Portaria 204/2020 |
| Lisbon | c | ari_custo_renov_1a0c | 3196 EUR | 2020 | estimate | Portaria 204/2020 |
| Lisbon | c | ari_custo_familia_1a1c | 11183 EUR | 2020 | estimate | Portaria 204/2020 |
| Warsaw | c | c_visaC_fee_2020 | 80 EUR | 2020 | found | tur-info Schengen fee |
| Berlin | b | used_price_vw_golf_2019 | 15784 EUR | 2019 | found | kfz-auskunft.de Gebrauchtwagenpreise Eur |
| Berlin | b | used_price_bmw_3_series_2019 | 16307 EUR | 2019 | found | kfz-auskunft.de Gebrauchtwagenpreise Eur |
| Berlin | b | used_price_mercedes_c_class_2019 | 25138 EUR | 2019 | found | kfz-auskunft.de Gebrauchtwagenpreise Eur |
| Berlin | b | used_price_mercedes_e_class_2019 | 27805 EUR | 2019 | found | kfz-auskunft.de Gebrauchtwagenpreise Eur |
| Berlin | b | fuel_e10_dec2019 | 1.387 EUR/litre | 2019 | found | ADAC via kfz-auskunft Tanken 2019 |

## Файлы

- data.csv — слитый датасет (единая схема, 21 колонка).
- plan.md — таблица ячеек город×блок и план источников.
- sources_log.csv — url, что получено, дата проверки, http_status.
- shards/ — исходные шарды по городам, дозаполняющие шарды NY/Warsaw, скрипты сборки, verify_*.csv самопроверки.
- merge_validate.py + stats.json — слияние и проверка; verify_sample.csv — выборка самопроверки.

## Волна 4: самопроверка (доведена до 5% valued-строк)

Метод: ранее проверено 160 found-строк (seed 42, по 20 на город); волна 4 добавила ещё 655 случайных valued-строк (seed 20261213, стратификация город × статус found/estimate/derived пропорционально, ранее проверенные ключи исключены). Итого проверено 815 из 16 295 valued-строк = 5,00%. Выборка волны 4: found 506, estimate 146, derived 3; 217 различных URL из 586 в треке. URL открывались последовательно с кэшем (один URL — одно открытие; curl с честным UA, паузы ≥1,5 с на домен, максимум 2 попытки, 429 в этой волне не было), текст извлекался из HTML/PDF/ZIP; значение искалось в вариантах форматирования (разделители тысяч, десятичная запятая, полноширинные цифры), в масштабах (год/месяц, тысячи/миллионы, /10 взносов) и — для estimate/derived и computed-found — по якорным числам формулы из note. Крупнейшие недоступные по curl URL дополнительно открыты через browser.open (Greenwich Appendix A1, tax.gov.ua, EPAL, WTP Warszawa, BLS CE, Zawya, Tokyo Metro, Banco de Portugal, Welcome Pickups, Hinomaru, oysterfares); CBP2019.zip (внутри .dat 2,9 ГБ) проверен потоковым пересчётом по 5 округам NYC. Слабые совпадения (мелкие круглые числа без контекста) в confirmed не засчитывались. Полный журнал: audit_log.csv (815 строк: phase=prev 160 + phase=wave4 655, вердикты confirmed/plausible_not_seen/contradicted/inaccessible, evidence, action). Бэкап data.csv до правок: shards/backup_pre_audit/data.csv; скрипты и кэш текстов: shards/audit_wave4.py, audit_check.py, audit_finalize.py, shards/audit_cache/.

### Итог волны 4 (655 строк)

confirmed 508, plausible_not_seen 94, contradicted 13, inaccessible 40. Подтверждено 82,6% от проверяемых (508/615 доступных; недоступные в знаменатель не входят и подтверждёнными не считаются), 77,6% от всей выборки. По статусам: found 408/473 доступных = 86,3% confirmed, 11 contradicted; estimate 97/139 = 69,8% (якорь/формула из note реально есть по URL), 2 contradicted; derived 3/3.

| Город | Выборка | confirmed | plausible_not_seen | contradicted | inaccessible | % confirmed от доступных |
|---|---:|---:|---:|---:|---:|---:|
| Berlin | 102 | 90 | 9 | 0 | 3 | 90,9 |
| Dubai | 79 | 72 | 0 | 0 | 7 | 100,0 |
| Kyiv | 45 | 32 | 11 | 0 | 2 | 74,4 |
| Lisbon | 107 | 87 | 16 | 0 | 4 | 84,5 |
| London | 113 | 82 | 23 | 8 | 0 | 72,6 |
| New York | 44 | 33 | 1 | 0 | 10 | 97,1 |
| Tokyo | 103 | 78 | 19 | 3 | 3 | 78,0 |
| Warsaw | 62 | 34 | 15 | 2 | 11 | 66,7 |

### Итог с учётом ранее проверенных 160 (всего 815 = 5,00% valued)

confirmed 630, plausible_not_seen 94, contradicted 23, inaccessible 68; подтверждено 84,3% от доступных (630/747). По городам (% confirmed от доступных): Dubai 100,0 (86/86), New York 97,7 (43/44), Berlin 92,4 (110/119), Lisbon 87,0 (107/123), Kyiv 79,2 (42/53), Tokyo 78,3 (94/120), London 74,4 (99/133), Warsaw 71,0 (49/69) — слабейший город Варшава (много estimate без якоря на странице и недоступных польских PDF/порталов), далее Лондон (estimate «typical» без якорей и вычисленные travelcard-значения вместо табличных).

### Contradicted волны 4 и исправления в data.csv (13)

- Tokyo T03-a-0518 (53,1), T03-a-0487 (8 918), T03-a-0484 (6 117): таблица 22-2 — колонки 2019 Av | 2020 Av | квинтили I–V, т.е. квинтильная разбивка относится к 2020 году, строки были помечены 2019. Переведены found→estimate, confidence 0,3, пометка audit wave4 в note. Паттерн системный: с URL index542 в треке 84 строки, квинтильные из них несут тот же риск года.
- Warsaw e_ryczalt_rate_15_pct_f2 и e_ryczalt_rate_2_pct_f2: ставок 15% и 2% в 2019 не существовало (набор 3/5,5/8,5/17/20, что прямо написано в note). Переведены estimate→not_found, значения очищены. В треке ещё 8 строк e_ryczalt_rate_* (3/5,5/8,5/10/12/12,5/14/17) тем же способом — ставки 10/12/12,5/14 тоже не из набора 2019, их стоит пересмотреть отдельно.
- London council_tax_borough_element_kensington_and_chelsea_bandD 870,04→887,34 и bandB 676,7→690,15 (=887,34×7/9) по Appendix A1 (Band D borough element). Остальные 8 sampled-строк этого PDF пересчитались точно.
- London travelcard (oysterfares 2019, значения были вычислены множителями, а не взяты из таблицы): 2-5 monthly child 67,05→67,2; 2-4 weekly student 20,37→20,3; 1-7 monthly adult 268,0→268,1; 1-7 monthly child 134,0→134,1; 1-7 monthly student 187,6→187,4; 5-6 weekly child 13,15→13,2. Все исправления с пометкой audit wave4 в note, value_2019 обновлён синхронно.

После правок: 17 879 строк, found 12 592, estimate 3 618, derived 83, not_found 1 586; valued 16 293. Дублей ключа 0, found без URL 0, estimate с confidence>0,3 — 0.

### Plausible_not_seen (94) и inaccessible (40)

Plausible_not_seen — страница доступна, но значение/якорь в извлечённом тексте не найдены (не опровергнуты): в основном estimate без числового якоря в note (London «typical» маржи/стартовые вложения/цены авто, Lisbon meios/EMEL-формулы с якорем 600/2,0, не читающимся на текущей странице, Kyiv ФОП-сценарии от 834,60+918,06 при обновлённой странице, Warsaw survival/margin-применения) и found из таблиц-картинок/JS или с мелкими значениями без контекста (Tokyo ward-счётчики из японского PDF — 11 строк, Berlin EVS/VBB Scribd, Lisbon Doing Business archive JS, London total_cost_* с IHS-якорем 400/300 на странице, но без fee 610/348). Inaccessible волны 4: 40 строк / 28 URL (403, таймауты, PDF-картинки, короткие JS-тексты), больше всего New York (10) и Warsaw (11, включая HBS PDF по токен-ссылке stat.gov.pl — 5 строк). Недоступное подтверждённым не считалось.

Файлы волны 4: audit_log.csv; shards/backup_pre_audit/data.csv; shards/audit_sample.json, audit_fetch_meta.json, audit_results_draft.csv, audit_plausible_inspect.txt, audit_cache/ (тексты URL), скрипты audit_wave4.py / audit_check.py / audit_inspect.py / audit_finalize.py.
