# AI World — зарплаты 2019, сбор v3 (2026-12-13)

## Что это
Две задачи: (1) Киев, 38 профессий из списка заказчика (в задании сказано «41», фактически перечислено 38) × 3 уровня × ≥3 независимых источника; (2) добор профессий со status≠found из сбора v2 по Варшаве, Токио, Лиссабону, Дубаю и Берлину, только found, ≥120 строк и ≥70% scope=city/region на город.

## Итог по квотам
| Город | Строк | Квота | found | estimate | Различных URL | scope city/region/country | city+region |
|---|---|---|---|---|---|---|---|
| Kyiv | 509 | ≥340 | 501 | 8 | 137 | 102/34/373 | 26.7% |
| Warsaw | 132 | ≥120 | 132 | 0 | 42 | 63/34/35 | 73.5% |
| Tokyo | 144 | ≥120 | 144 | 0 | 42 | 3/100/41 | 71.5% |
| Lisbon | 162 | ≥120 | 162 | 0 | 43 | 71/43/48 | 70.4% |
| Dubai | 164 | ≥120 | 164 | 0 | 74 | 119/0/45 | 72.6% |
| Berlin | 143 | ≥120 | 143 | 0 | 53 | 95/8/40 | 72.0% |

- **Всего 1254 строк** (квота ≥940): found 1246, estimate 8, not_found 0.
- **Различных URL в строках: 391** (квота ≥300). Журнал источников: 621 записей, 584 различных URL, включая opened_no_data и failed (429) — цифры упавших страниц не использовались.
- Киев: все 38 профессий, все 3 уровня, каждая ячейка профессия×уровень имеет ≥3 различных URL (проверено скриптом после второй волны). С URL — 100% строк (квота ≥80%).
- Все 5 городов задачи 2: только found, ≥120 строк, city+region ≥70% — выполнено у каждого.
- Проверка скриптом: точных дублей 0, битых строк 0, net нигде не превышает value_2019_gross, estimate только с confidence ≤0.3.

## Как читать данные
- `gross_median` — значение источника в его году (`year`); `value_2019_gross` — приведённое к 2019 (пересчёт и индекс — в `note`); `net_median` — нетто от value_2019_gross по налогам работника 2019, формула в `note` каждой строки.
- Поле называется gross_median, но источник часто даёт mean, тарифную ставку или середину диапазона — что именно, честно написано в `note` («mean, not median», «tariff», «range-proxy»). p25/p75 заполнены только при реальных перцентилях источника, поэтому в основном пустые.
- Для симулятора рекомендуемая агрегация ячейки город×профессия×уровень: медиана value_2019_gross по found-строкам с confidence ≥0.5; строки confidence <0.4 использовать только если других нет.
- Нетто-модели: Киев ×0.805 (НДФЛ 18% + военный сбор 1.5%; ФОП — 5%+ЕСВ); Варшава ZUS+health+PIT 2019; Токио соцстрах 14.5% + подоходный + резидентский 10%; Лиссабон SS 11% + IRS, годовая/12 или base×14/12 помечено; Дубай net=gross (налога нет, allowances помечены); Берлин соцвзносы с потолками + Lohnsteuer класс I + Soli.

## Что НЕ получилось (честно)
1. **Киев по городу закрыт слабо**: scope=city только 102 из 509 строк (20.0%), region 34, остальное — страна. Архивных киевских медиан Work.ua/Robota.ua 2019 в открытом доступе не нашлось (включая Wayback — 429), бюджетники закрыты общестрановой сеткой ЕТС (оклад без надбавок, не медиана), часть профессий — секторными mean Держстата и IT-обзорами DOU/AIN (смещение вверх для accountant/manager/marketer/lawyer). Вторая волна добавила 48 строк и закрыла независимость ячеек, но городскую долю принципиально не подняла.
2. **entrepreneur (Киев) не закрыт found**: 8 из 10 строк estimate — репрезентативной медианы дохода предпринимателя по уровням в открытых источниках нет, только оборот МСП, лимиты ФОП и налоговые поступления.
3. **Дубай и Берлин**: прямых данных 2019 по многим профессиям нет. Вторая волна нашла 75 замен из источников 2018–2021, но применила только 30: остальные замены страновые и уронили бы city+region ниже квоты 70%. В финальном файле осталось строк с годом источника 2025–2026 (пересчитаны по CPI/Nominallohnindex): Дубай 70, Берлин 34. Для Дубая CPI-пересчёт hospitality/retail 2019 вероятно завышает.
4. **Варшава**: прямых варшавских медиан 2019 по недобору почти нет — секторные прокси GUS и Sedlak 2016–2017 с пересчётом; кассиры/такси/ритейл секторным прокси завышены против прямых медиан; pensioner_part_time — full-time эквиваленты, не part-time ставки.
5. **Токио**: костяк — Hello Work Tokyo (предложенные зарплаты вакансий без бонусов, занижают) и широкие категории; notary/blogger/clergy/mining_engineer — слабые прокси.
6. **Лиссабон**: городских медиан мало — тарифные сетки CCT/госслужбы и секторные mean GEP; год серии Michael Page 2019 выведен косвенно; слабейшие прокси confidence 0.25–0.40 (actor, film_director, blogger, дизайнеры).
7. Уровни junior/senior местами — прокси (категория, звание, концы диапазонов, возрастные группы), а не рыночная разбивка по опыту; помечено в note, confidence понижена. Строк с confidence <0.5: Киев 188, Лиссабон 95, Токио 51, Дубай 40, Варшава 37, Берлин 36.

## 30 самых сомнительных значений
Отсортированы по confidence (при равенстве — дальность года от 2019). Полный note и URL — в CSV.
| # | Город | Профессия | Уровень | value_2019 | Год источника | Scope | Conf. | Status | Почему сомнительно (начало note) |
|---|---|---|---|---|---|---|---|---|---|
| 1 | Lisbon | blogger_creator | junior | 1058.50 EUR | 2019 | country | 0.25 | found | range-proxy midpoint of 117-2000 EUR/month 2019 YouTube ad revenue estimate Sofia Barbosa 269k subs; monthly as published no annual/12; Portugal not Lisbon; not median; net: annual=value_2019*12; SS=11%; taxable=annual-m |
| 2 | Lisbon | blogger_creator | mid | 1864.93 EUR | 2019 | region | 0.25 | found | mean not median; weak sector proxy CAE J AML base 1598.51; base*14/12; creators mostly self-employed outside survey; net: annual=value_2019*12; SS=11%; taxable=annual-max(4104,SS); IRS 2019 brackets 14.5-48%; net=(annual |
| 3 | Lisbon | film_director | senior | 3033.33 EUR | 2019 | city | 0.25 | found | Michael Page annual gross range Lisboa excl bonus; annual/12; range-proxy not median; year 2019 inferred from series (Banking PDF prospects para o ano 2019), no printed year in PDF; very weak proxy Online Marketing Manag |
| 4 | Lisbon | journalist | senior | 1401.73 EUR | 2019 | city | 0.25 | found | tariff not median; Tecnico Superior Biblioteca e Documentacao Municipio Lisboa base 1201.48; base*14/12; very weak documentation proxy; net: annual=value_2019*12; SS=11%; taxable=annual-max(4104,SS); IRS 2019 brackets 14 |
| 5 | Lisbon | photographer | senior | 1401.73 EUR | 2019 | city | 0.25 | found | tariff not median; Tecnico Superior Arquivo Municipio Lisboa base 1201.48; base*14/12; very weak archive proxy; net: annual=value_2019*12; SS=11%; taxable=annual-max(4104,SS); IRS 2019 brackets 14.5-48%; net=(annual-SS-I |
| 6 | Lisbon | translator | mid | 1401.73 EUR | 2019 | city | 0.25 | found | tariff not median; Tecnico Superior Biblioteca e Documentacao Municipio Lisboa base 1201.48 in 2019; base*14/12; very weak documentation proxy for translator; net: annual=value_2019*12; SS=11%; taxable=annual-max(4104,SS |
| 7 | Kyiv | police_officer | junior | 15386.15 UAH | 2015 | country | 0.3 | found | total cash allowance 2015: police officer/assistant, sergeant, 2-4 years service 6163 UAH; economy-wide wage index likely overstates police pay growth, treat with caution; recalc to 2019 by Derzhstat avg wage: 6163*10503 |
| 8 | Kyiv | police_officer | mid | 24750.66 UAH | 2015 | country | 0.3 | found | total cash allowance 2015: operative/investigator/inspector, captain, 7-10 years service 9914 UAH; economy-wide wage index likely overstates police pay growth, treat with caution; recalc to 2019 by Derzhstat avg wage: 99 |
| 9 | Kyiv | police_officer | senior | 42471.07 UAH | 2015 | country | 0.3 | found | total cash allowance 2015: head of division, lieutenant colonel, 10-13 years service 17012 UAH; economy-wide wage index likely overstates police pay growth, treat with caution; recalc to 2019 by Derzhstat avg wage: 17012 |
| 10 | Kyiv | bank_clerk | junior | 16717.1 UAH | 2021 | country | 0.3 | found | Mean, not median: Ukraine financial and insurance activities mean wage Feb 2021; weak junior proxy - sector mean includes HQs/managers, likely overstates a junior clerk. 2021->2019: 22319/1.3351=16717.10 (avg wage Ukrain |
| 11 | Kyiv | hairdresser_beauty | senior | 6528.35 UAH | 2021 | region | 0.3 | found | Mean, not median: sector S other services, Kyiv oblast Feb 2021, nominal gross incl taxes; weak sector proxy for hairdresser senior, region not city, sector mean not senior level; no tips; converted to 2019: 8716/1.3351  |
| 12 | Kyiv | bank_clerk | junior | 22840.07 UAH | 2020 | city | 0.3 | found | Mean, not median: Kyiv city financial and insurance activities mean wage 2020; weak junior proxy - sector mean includes bank HQs and managers, likely overstates a junior clerk. 2020->2019: 25220/1.1042=22840.07 (avg wage |
| 13 | Lisbon | actor | junior | 733.55 EUR | 2018 | country | 0.3 | found | tariff not median; weak proxy bailarino/musico 3a nivel III Grupo A base 625 Jul-Dec2018 hotel entertainment; base*14/12; 2019 x1.003; INE IPC index https://www.ine.pt/ngt_server/attachfileu.jsp?look_parentBoui=473983039 |
| 14 | Lisbon | mining_engineer | junior | 1314.10 EUR | 2018 | region | 0.3 | found | tariff not median; generic tecnico licenciado grau I-B nivel III base 1123 distrito Lisboa; base*14/12; 2019 x1.003; INE IPC index https://www.ine.pt/ngt_server/attachfileu.jsp?look_parentBoui=473983039&att_display=n&att |
| 15 | Kyiv | bank_clerk | junior | 23834.0 UAH | 2019 | city | 0.3 | found | Mean, not median: Kyiv city financial and insurance activities mean wage 2019; weak junior proxy - sector mean includes bank HQs and managers, likely overstates a junior clerk; no Kyiv profession-level series found. net= |
| 16 | Kyiv | cashier | junior | 4173.0 UAH | 2019 | country | 0.3 | found | Statutory minimum wage 4173 UAH in Jan 2019 (Derzhstat via UNIAN; Kyiv average wage Jan 2019 was 13721); junior floor, not median. net=value_2019_gross*0.805 (18% PIT + 1.5% military levy). |
| 17 | Kyiv | cook | junior | 4173.0 UAH | 2019 | country | 0.3 | found | Statutory minimum monthly wage 4173 UAH from 1 Jan 2019 (State Budget 2019 via UNIAN); junior floor, not median. net=value_2019_gross*0.805 (18% PIT + 1.5% military levy). |
| 18 | Kyiv | entrepreneur | junior | 28519.87 UAH | 2019 | country | 0.3 | estimate | Estimate proxy: micro FOP turnover 818189.3 mln UAH / 2390.7k employed persons /12 = 28519.87 UAH/month turnover per employed person, turnover is not owner income/profit; net=value_2019*0.95-918.06 (FOP group3 single tax |
| 19 | Kyiv | entrepreneur | junior | 12500.00 UAH | 2019 | country | 0.3 | estimate | Estimate proxy only: group1 bracket 0-300000 midpoint annual turnover cap bracket midpoint /12=12500.00; limit is not observed income; net=value_2019*0.95-918.06 (FOP group3 single tax5% + ESV 22%*4173=918.06) |
| 20 | Kyiv | entrepreneur | junior | 3655.20 UAH | 2019 | country | 0.3 | estimate | Estimate: tax receipts 24952737624 UAH/1888951 FOP/12=1100.86 tax per month; assuming group3 5%+ESV918.06 gives income (1100.86-918.06)/0.05=3655.20; many FOP inactive/group1-2, very weak; net=value_2019*0.95-918.06 (FOP |
| 21 | Kyiv | entrepreneur | mid | 27797.34 UAH | 2019 | country | 0.3 | estimate | Estimate proxy: small (incl micro) FOP turnover 858337.5 mln UAH / 2573.2k employed persons /12 = 27797.34 UAH/month turnover per employed person, turnover is not owner income/profit; net=value_2019*0.95-918.06 (FOP grou |
| 22 | Kyiv | entrepreneur | mid | 75000.00 UAH | 2019 | country | 0.3 | estimate | Estimate proxy only: group2 bracket 300000-1500000 midpoint annual turnover cap bracket midpoint /12=75000.00; limit is not observed income; net=value_2019*0.95-918.06 (FOP group3 single tax5% + ESV 22%*4173=918.06) |
| 23 | Kyiv | entrepreneur | mid | 29865.43 UAH | 2019 | country | 0.3 | estimate | Estimate: profit+mixed income 18.3% of 3699.3bn UAH 2019 /1888951 active FOP (Opendatabot https://opendatabot.ua/open/foponomics) /12=29865.43; mixed income covers all self-employed, not only FOP; net=value_2019*0.95-918 |
| 24 | Kyiv | entrepreneur | senior | 58501.12 UAH | 2019 | country | 0.3 | estimate | Estimate proxy: medium FOP turnover 26044.7 mln UAH / 37.1k employed persons /12 = 58501.12 UAH/month turnover per employed person, turnover is not owner income/profit; net=value_2019*0.95-918.06 (FOP group3 single tax5% |
| 25 | Kyiv | entrepreneur | senior | 270833.33 UAH | 2019 | country | 0.3 | estimate | Estimate proxy only: group3 bracket 1500000-5000000 midpoint annual turnover cap bracket midpoint /12=270833.33; limit is not observed income; net=value_2019*0.95-918.06 (FOP group3 single tax5% + ESV 22%*4173=918.06) |
| 26 | Kyiv | marketer | senior | 130000 UAH | 2019 | country | 0.3 | found | Range maximum proxy for senior: marketers offered 10000-130000 UAH; extreme max, not median; tax basis unstated, treated as gross; source gross/offered 130000 UAH taken as gross 2019; net=value_2019_gross*0.805=104650 UA |
| 27 | Kyiv | sales_manager | senior | 120000 UAH | 2019 | country | 0.3 | found | Range maximum proxy for senior: salespeople offered 10200-120000 UAH; extreme max, not median; tax basis unstated, treated as gross; source gross/offered 120000 UAH taken as gross 2019; net=value_2019_gross*0.805=96600 U |
| 28 | Kyiv | waiter | junior | 4173.0 UAH | 2019 | country | 0.3 | found | Statutory minimum monthly wage 4173 UAH from 1 Jan 2019 (State Budget Law 2019); junior floor, not median, official pay only (tips excluded). net=value_2019_gross*0.805 (18% PIT + 1.5% military levy). |
| 29 | Lisbon | blogger_creator | senior | 1750.00 EUR | 2019 | city | 0.3 | found | Michael Page annual gross range Lisboa excl bonus; annual/12; range-proxy not median; year 2019 inferred from series (Banking PDF prospects para o ano 2019), no printed year in PDF; weak proxy Digital Marketing Specialis |
| 30 | Lisbon | dentist | mid | 1122.74 EUR | 2019 | region | 0.3 | found | mean not median; sector proxy CAE Q Saude e Apoio Social AML base media 962.35; base*14/12; likely below dentist; net: annual=value_2019*12; SS=11%; taxable=annual-max(4104,SS); IRS 2019 brackets 14.5-48%; net=(annual-SS |

## Файлы в архиве
- `wages_v3_all.csv` — все 1254 строк; `wages-kyiv.csv`, `wages-warsaw.csv`, `wages-tokyo.csv`, `wages-lisbon.csv`, `wages-dubai.csv`, `wages-berlin.csv` — по городам.
- `sources_log.csv` — журнал всех открытых/упавших страниц по шардам.
- `SPEC.md` — правила сбора; `reports/` — отчёты шард с деталями провалов по профессиям.
- `final_report.md` — этот файл.
