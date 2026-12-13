# AI World — первичные реестры образования и здравоохранения, 2019

Собрано 2026-12-13. 34 города, 27 стран. Источники: государственные реестры, статслужбы, официальные отчёты организаций; порталы — только в последнюю очередь (confidence ≤0,4). Каждое значение — из реально открытого source_url; для файлов указаны file_name и лист/колонка в note. Нет источника — value пусто, status=not_found.

## Итог против квот

| Блок | Строк | Квота | found | derived | estimate | not_found | %found чистый | %found+derived | ср. confidence | URL |
|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| A вузы | 10297 | ≥6100 | 4678 | 3371 | 47 | 2201 | 45.4% | 78.2% | 0.731 | 538 |
| B система образования | 724 | ≥675 | 488 | 94 | 18 | 124 | 67.4% | 80.4% | 0.635 | 261 |
| C больницы | 4543 | ≥2700 | 2986 | 285 | 37 | 1235 | 65.7% | 72.0% | 0.615 | 328 |
| D система здравоохранения | 1108 | ≥970 | 713 | 106 | 16 | 273 | 64.4% | 73.9% | 0.621 | 251 |
| **Итого** | **16672** | **≥10500** | 8865 | 3856 | 118 | 3833 | **53.2%** | **76.3%** | 0.689 | **1333** |

Вузов: 500 (цель 510; Хургада — 5, в 2019 в городе был один факультет, университет создан в 2024). Больниц: 343 (цель 340). Реестров в registries.csv: 398 с проверкой доступности. sources_log.csv: 1643 записей. failures.csv: 2909 записей недобора с перепробованными способами.

**Честно про квоту found:** ≥70% выполнено в счёте found+derived из реестров (76,3% суммарно, A 78,2%, C 72,0% при цели 65%). Чистый found — 53,2% суммарно (A 45,4%, C 65,7% — цель C выполнена и без derived). Derived — не выдумка, а пересчёты из реестровых чисел с формулой в note: суммы студентов по специальностям/формам (ЄДЕБО, GUS/POL-on, MŠMT, мониторинг Минобрнауки), доли факультетов из численностей, per-1000 пересчёты. Где реестр давал значение по организации напрямую, стоит found (регион DE/GB/FR/NL/SE: чистый found A 71,1%).

## Самопроверка 8%

Случайная выборка 1333 строк found/derived (8% всех строк, seed 20190101), источники переоткрыты, derived пересчитаны: **confirmed 1258 (94.4%), contradicted 9, unverifiable 66**. От проверяемых (confirmed+contradicted) — 99.3%. Цель ≥85% выполнена. Все 9 противоречий исправлены в данных, 66 unverifiable переведены в estimate с confidence ≤0,3 и пометкой AUDIT в note. Детали — audit.csv.

| Регион | Выборка | confirmed | contradicted | unverifiable | %confirmed |
|---|---:|---:|---:|---:|---:|
| 1 (UA PL CZ LT BY RU) | 397 | 379 | 0 | 18 | 95.5% |
| 2 (DE GB FR NL SE) | 258 | 246 | 1 | 11 | 95.3% |
| 3 (US CA ES IT PT) | 284 | 274 | 3 | 7 | 96.5% |
| 4 (TR GE IL AE EG) | 196 | 173 | 4 | 19 | 88.3% |
| 5 (TH JP CN IN NG BR) | 198 | 186 | 1 | 11 | 93.9% |

## Вузы по городам (блок A)

| Страна | Город | Организаций | Строк | %found | %found+derived | ср. conf |
|---|---|---:|---:|---:|---:|---:|
| AE | Dubai | 15 | 362 | 61.9% | 76.2% | 0.701 |
| BY | Minsk | 15 | 180 | 61.7% | 70.0% | 0.494 |
| Brazil | Sao Paulo | 15 | 238 | 73.1% | 83.2% | 0.432 |
| CZ | Praha | 15 | 278 | 16.2% | 76.6% | 0.677 |
| Canada | Toronto | 15 | 306 | 46.4% | 76.1% | 0.741 |
| China | Shanghai | 15 | 207 | 78.7% | 82.6% | 0.633 |
| Egypt | Hurghada | 5 | 180 | 55.0% | 65.6% | 0.428 |
| France | Paris | 15 | 372 | 71.5% | 94.4% | 0.904 |
| Georgia | Tbilisi | 15 | 185 | 45.4% | 51.9% | 0.503 |
| Germany | Berlin | 15 | 263 | 69.2% | 93.2% | 0.793 |
| Germany | Munich | 15 | 319 | 65.2% | 90.9% | 0.767 |
| India | Mumbai | 15 | 195 | 58.5% | 75.4% | 0.518 |
| Israel | Tel Aviv | 15 | 301 | 68.1% | 72.4% | 0.533 |
| Italy | Rome | 15 | 480 | 45.8% | 70.8% | 0.849 |
| Japan | Tokyo | 15 | 240 | 35.0% | 70.0% | 0.691 |
| Lithuania | Vilnius | 15 | 210 | 31.9% | 32.4% | 0.8 |
| Netherlands | Amsterdam | 8 | 109 | 71.6% | 82.6% | 0.611 |
| Netherlands | Breukelen | 1 | 13 | 76.9% | 76.9% | 0.58 |
| Netherlands | Delft | 1 | 13 | 92.3% | 100.0% | 0.538 |
| Netherlands | Leiden | 2 | 26 | 61.5% | 65.4% | 0.628 |
| Netherlands | Rotterdam | 1 | 14 | 85.7% | 92.9% | 0.554 |
| Netherlands | Utrecht | 2 | 26 | 73.1% | 96.2% | 0.6 |
| Nigeria | Lagos | 15 | 210 | 47.6% | 72.9% | 0.876 |
| Poland | Krakow | 15 | 210 | 39.0% | 81.9% | 0.984 |
| Poland | Warsaw | 15 | 210 | 41.4% | 83.3% | 0.979 |
| Portugal | Lisbon | 15 | 210 | 37.1% | 66.2% | 0.604 |
| Russia | Moscow | 15 | 195 | 34.9% | 88.7% | 0.759 |
| Spain | Barcelona | 15 | 240 | 31.7% | 70.0% | 0.555 |
| Sweden | Stockholm | 15 | 528 | 75.9% | 84.8% | 0.807 |
| Thailand | Bangkok | 15 | 227 | 71.8% | 99.1% | 0.974 |
| Turkey | Istanbul | 15 | 196 | 60.2% | 72.4% | 0.624 |
| UA | Днепр | 15 | 435 | 5.5% | 71.0% | 0.614 |
| UA | Киев | 15 | 435 | 6.4% | 76.3% | 0.657 |
| UA | Львов | 15 | 435 | 5.1% | 70.6% | 0.611 |
| UA | Одесса | 15 | 435 | 6.2% | 72.6% | 0.625 |
| UA | Харьков | 15 | 435 | 6.7% | 77.5% | 0.667 |
| United Kingdom | London | 15 | 360 | 68.3% | 98.1% | 0.843 |
| United States | New York | 15 | 517 | 59.0% | 87.0% | 1.0 |
| United States | San Francisco | 15 | 502 | 57.6% | 84.5% | 1.0 |

## Больницы по городам (блок C)

| Страна | Город | Организаций | Строк | %found | %found+derived | ср. conf |
|---|---|---:|---:|---:|---:|---:|
| AE | Dubai | 10 | 156 | 59.0% | 74.4% | 0.578 |
| BY | Minsk | 10 | 102 | 73.5% | 73.5% | 0.589 |
| Brazil | Sao Paulo | 10 | 166 | 74.1% | 80.1% | 0.95 |
| CZ | Praha | 10 | 135 | 59.3% | 63.0% | 0.453 |
| Canada | Toronto | 10 | 117 | 70.1% | 70.9% | 0.575 |
| China | Shanghai | 10 | 133 | 65.4% | 66.9% | 0.57 |
| Egypt | Hurghada | 12 | 173 | 64.7% | 67.1% | 0.343 |
| France | Paris | 10 | 130 | 69.2% | 84.6% | 0.964 |
| Georgia | Tbilisi | 10 | 130 | 59.2% | 62.3% | 0.486 |
| Germany | Berlin | 10 | 100 | 80.0% | 80.0% | 0.544 |
| Germany | Munich | 10 | 100 | 83.0% | 83.0% | 0.471 |
| India | Mumbai | 10 | 120 | 75.8% | 77.5% | 0.446 |
| Israel | Tel Aviv | 10 | 282 | 47.2% | 71.6% | 0.632 |
| Italy | Rome | 10 | 220 | 60.5% | 74.1% | 0.799 |
| Japan | Tokyo | 10 | 140 | 64.3% | 72.1% | 0.549 |
| Lithuania | Vilnius | 10 | 120 | 50.0% | 50.0% | 0.843 |
| Netherlands | Almere | 1 | 14 | 57.1% | 71.4% | 0.873 |
| Netherlands | Amstelveen | 1 | 14 | 57.1% | 71.4% | 0.9 |
| Netherlands | Amsterdam | 5 | 67 | 76.1% | 86.6% | 0.793 |
| Netherlands | Haarlem | 1 | 14 | 71.4% | 85.7% | 0.833 |
| Netherlands | Hilversum | 1 | 11 | 63.6% | 63.6% | 0.5 |
| Netherlands | Zaandam | 1 | 14 | 71.4% | 78.6% | 0.855 |
| Nigeria | Lagos | 10 | 110 | 63.6% | 65.5% | 0.48 |
| Poland | Krakow | 10 | 80 | 78.8% | 78.8% | 0.6 |
| Poland | Warsaw | 10 | 80 | 70.0% | 70.0% | 0.484 |
| Portugal | Lisbon | 10 | 150 | 66.7% | 68.7% | 0.573 |
| Russia | Moscow | 10 | 90 | 67.8% | 67.8% | 0.412 |
| Spain | Barcelona | 11 | 165 | 64.2% | 66.7% | 0.578 |
| Sweden | Stockholm | 10 | 234 | 65.4% | 75.6% | 0.689 |
| Thailand | Bangkok | 10 | 103 | 78.6% | 81.6% | 0.471 |
| Turkey | Istanbul | 10 | 123 | 64.2% | 67.5% | 0.435 |
| Ukraine | Dnipro | 10 | 100 | 62.0% | 62.0% | 0.511 |
| Ukraine | Kharkiv | 10 | 100 | 74.0% | 74.0% | 0.465 |
| Ukraine | Kyiv | 10 | 100 | 78.0% | 79.0% | 0.497 |
| Ukraine | Lviv | 10 | 100 | 69.0% | 70.0% | 0.509 |
| Ukraine | Odesa | 10 | 100 | 42.0% | 42.0% | 0.526 |
| United Kingdom | London | 10 | 150 | 81.3% | 86.7% | 0.743 |
| United States | New York | 10 | 150 | 53.3% | 72.7% | 0.855 |
| United States | San Francisco | 10 | 150 | 72.0% | 78.7% | 1.0 |

## Система образования по странам (блок B)

| Страна | Город | Строк | %found | %found+derived | ср. conf |
|---|---|---:|---:|---:|---:|
| AE |  | 27 | 55.6% | 74.1% | 0.552 |
| AE | Dubai | 1 | 100.0% | 100.0% | 0.5 |
| BY |  | 26 | 53.8% | 69.2% | 0.68 |
| Brazil | Sao Paulo | 28 | 50.0% | 60.7% | 0.721 |
| CZ | Praha | 26 | 76.9% | 92.3% | 0.65 |
| Canada |  | 26 | 76.9% | 84.6% | 0.5 |
| China | Shanghai | 27 | 63.0% | 81.5% | 0.623 |
| Egypt | Hurghada | 37 | 81.1% | 83.8% | 0.651 |
| France | Paris | 26 | 76.9% | 92.3% | 0.812 |
| Georgia | Tbilisi | 27 | 59.3% | 66.7% | 0.733 |
| Germany |  | 25 | 64.0% | 96.0% | 0.656 |
| India |  | 26 | 57.7% | 57.7% | 0.587 |
| Israel | Tel Aviv | 30 | 70.0% | 83.3% | 0.59 |
| Italy |  | 27 | 70.4% | 85.2% | 0.762 |
| Japan |  | 26 | 57.7% | 84.6% | 0.648 |
| Lithuania | Vilnius | 26 | 53.8% | 65.4% | 0.772 |
| Netherlands | Amsterdam | 26 | 65.4% | 73.1% | 0.577 |
| Nigeria | Lagos | 26 | 73.1% | 76.9% | 0.56 |
| Poland | Poland | 25 | 68.0% | 84.0% | 0.757 |
| Portugal |  | 27 | 70.4% | 77.8% | 0.686 |
| Russia |  | 25 | 36.0% | 44.0% | 0.328 |
| Spain |  | 26 | 80.8% | 92.3% | 0.65 |
| Sweden | Stockholm | 26 | 92.3% | 100.0% | 0.777 |
| Thailand | Bangkok | 27 | 74.1% | 85.2% | 0.556 |
| Turkey |  | 27 | 66.7% | 88.9% | 0.644 |
| Ukraine |  | 26 | 76.9% | 92.3% | 0.6 |
| United Kingdom |  | 26 | 73.1% | 92.3% | 0.642 |
| United States |  | 26 | 69.2% | 84.6% | 0.55 |

## Система здравоохранения по странам и городам 1-го уровня (блок D)

| Страна | Город | Строк | %found | %found+derived | ср. conf |
|---|---|---:|---:|---:|---:|
| AE |  | 28 | 71.4% | 82.1% | 0.739 |
| AE | Dubai | 26 | 76.9% | 76.9% | 0.492 |
| BY |  | 34 | 79.4% | 82.4% | 0.571 |
| Brazil | Sao Paulo | 35 | 88.6% | 91.4% | 0.741 |
| CZ | Praha | 34 | 79.4% | 82.4% | 0.624 |
| Canada |  | 34 | 64.7% | 79.4% | 0.612 |
| China | Shanghai | 38 | 50.0% | 55.3% | 0.605 |
| Egypt | Hurghada | 50 | 52.0% | 54.0% | 0.472 |
| France | Paris | 34 | 76.5% | 94.1% | 0.637 |
| Georgia | Tbilisi | 35 | 20.0% | 42.9% | 0.588 |
| Germany |  | 34 | 50.0% | 55.9% | 0.368 |
| Germany | Berlin | 20 | 70.0% | 70.0% | 0.395 |
| India |  | 34 | 44.1% | 44.1% | 0.66 |
| Israel | Tel Aviv | 45 | 42.2% | 51.1% | 0.397 |
| Italy |  | 35 | 91.4% | 97.1% | 0.84 |
| Japan |  | 34 | 23.5% | 44.1% | 0.633 |
| Japan | Tokyo | 20 | 0.0% | 20.0% | 0.625 |
| Lithuania | Vilnius | 34 | 61.8% | 79.4% | 0.819 |
| Netherlands | Amsterdam | 34 | 67.6% | 79.4% | 0.659 |
| Nigeria | Lagos | 34 | 35.3% | 41.2% | 0.657 |
| Poland | Poland | 36 | 72.2% | 94.4% | 0.764 |
| Poland | Warsaw | 20 | 85.0% | 85.0% | 0.5 |
| Portugal |  | 35 | 65.7% | 80.0% | 0.639 |
| Portugal | Lisbon | 20 | 60.0% | 75.0% | 0.64 |
| Russia |  | 34 | 67.6% | 67.6% | 0.524 |
| Spain |  | 34 | 88.2% | 91.2% | 0.671 |
| Sweden | Stockholm | 34 | 85.3% | 91.2% | 0.803 |
| Thailand | Bangkok | 35 | 88.6% | 91.4% | 0.551 |
| Turkey |  | 34 | 70.6% | 82.4% | 0.626 |
| Ukraine |  | 34 | 47.1% | 61.8% | 0.505 |
| Ukraine | Kyiv | 20 | 85.0% | 85.0% | 0.5 |
| United Kingdom |  | 30 | 90.0% | 96.7% | 0.713 |
| United Kingdom | London | 20 | 95.0% | 95.0% | 0.8 |
| United States |  | 30 | 96.7% | 96.7% | 0.697 |
| United States | New York | 20 | 20.0% | 100.0% | 0.77 |

## Недобор и слабые места (честно)

- **Чистый found ниже квоты** — см. выше; квота выполнена только с derived из реестров.
- **Хургада**: 5 вузов вместо 15 — в 2019 в городе один факультет, университет Хургады создан в 2024; организации не выдумывались. **Амстердам**: вузы и больницы добраны агломерацией Randstad с фактическим городом в поле city (реестр самого города исчерпан, доказано в failures). Лагос — с агломерацией Огуна (в штате 7 университетов по NUC). Париж — Île-de-France.
- **Слабейшие страны**: Литва (A found+derived ~33%, C ~51% — нет реестров зарплат выпускников, общежитий 2019, врачей по больницам), Грузия (A ~52%, C ~62% — per-entity реестра 2019 не существует), Португалия (A ~66% — institution-level RAIDES публично недоступен).
- **Acceptance rate и зарплаты выпускников** почти везде отсутствуют в реестрах: США (Scorecard — не та когорта), DE/SE зарплаты по вузам не публикуются, FR горизонт 18 мес. вместо 12. Эти строки — честный not_found, а не подмена.
- **Цены услуг D**: Израиль и Египет — все 20 not_found (тарифа 2019 нет, покрытие кассами/UHI); Япония 4/20, Нигерия 2/20, Китай 5/20 подтверждено; Германия — цены 0 для пациента GKV частично не подтверждены цитируемым калькулятором и понижены аудитом до estimate. Где услуга бесплатна по страховке — 0 с тарифом в note/value_high.
- **Недоступные реестры**: INEP (Бразилия) и NHFR (Нигерия) недоступны из песочницы — частные вузы Сан-Паулу частично портальные current с confidence 0,4, tuition estimate 0,3; AISHE PDF — 404, взято NIRF/AQAR. DE QB 2019 недоступен (QB2020+ с confidence ≤0,5).
- **Год**: часть tuition частных вузов CZ/BR — текущие страницы без 2019, confidence 0,3–0,4 с пометкой; BY national_rank — uniRank 2026; UA tuition — минимум МОН 2020.
- Профили больниц (profile_topN) в ряде стран — порядок из алфавитных меню/списков, аудит понизил неподтверждённый порядок до estimate.

## 30 самых сомнительных значений

Отобраны по минимальной confidence среди строк со значением (estimate и портальные — первыми).

| Блок | Город | Организация | Показатель | Значение | Статус | Conf | Реестр/источник |
|---|---|---|---|---|---|---:|---|
| A | Minsk | Белорусский государственный университет | Belarusian State U | dormitory_month | 20.4 BYN | estimate | 0.3 | Нормативка.by, Положение об общежитиях №269 п.55 |
| A | Vilnius | Vilniaus Gedimino technikos universitetas | Vilnius Gedimina | students_total | 10000  | estimate | 0.3 | VGTU 2019 yearbook |
| A | Vilnius | Vilniaus Gedimino technikos universitetas | Vilnius Gedimina | tuition_domestic_year | 0 EUR | estimate | 0.3 | LAMA BPO general admission review 2019 |
| A | Amsterdam | Amsterdam University College | Amsterdam University College | students_foreign | 450  | estimate | 0.3 | University Colleges brochure |
| A | Amsterdam | Amsterdam University College | Amsterdam University College | entry_threshold | vwo-equivalent, selective admission, very good English and good mathematics  | estimate | 0.3 | Eurydice |
| A | Leiden | Hogeschool Leiden | Leiden University of Applied Sciences | dormitory_month | 414 EUR | estimate | 0.3 | LSVb |
| A | Barcelona | Universitat de Barcelona | University of Barcelona | tuition_foreign_year | 1516.2-2371.8 EUR | estimate | 0.3 | Generalitat precios publicos via UdL press note |
| A | Barcelona | Universitat Autonoma de Barcelona | Autonomous University of | tuition_foreign_year | 1516.2-2371.8 EUR | estimate | 0.3 | Generalitat precios publicos via UdL press note |
| A | Barcelona | Universitat Politecnica de Catalunya | Polytechnic Universit | tuition_foreign_year | 1516.2-2371.8 EUR | estimate | 0.3 | Generalitat precios publicos via UdL press note |
| A | Barcelona | Universitat Pompeu Fabra | Pompeu Fabra University | tuition_foreign_year | 1516.2-2371.8 EUR | estimate | 0.3 | Generalitat precios publicos via UdL press note |
| A | Barcelona | Universitat de Girona | University of Girona | tuition_foreign_year | 1516.2-2371.8 EUR | estimate | 0.3 | Generalitat precios publicos via UdL press note |
| A | Barcelona | Universitat de Lleida | University of Lleida | tuition_foreign_year | 1516.2-2371.8 EUR | estimate | 0.3 | Generalitat precios publicos via UdL press note |
| A | Barcelona | Universitat Rovira i Virgili | Rovira i Virgili University | tuition_foreign_year | 1516.2-2371.8 EUR | estimate | 0.3 | Generalitat precios publicos via UdL press note |
| A | Rome | Università Telematica Internazionale Uninettuno | Internatio | tuition_foreign_year | 2540 EUR | estimate | 0.3 | Portale di orientamento universitario |
| A | Rome | LUISS Guido Carli | LUISS Guido Carli University | tuition_domestic_year | 11440 EUR | estimate | 0.3 | Regolamento/pagina ufficiale ateneo (tasse 2019/20 |
| A | Rome | Unitelma Sapienza | Unitelma Sapienza University | tuition_domestic_year | 2240 EUR | estimate | 0.3 | Regolamento/pagina ufficiale ateneo (tasse 2019/20 |
| A | Istanbul | İstanbul Bilgi Üniversitesi | Istanbul Bilgi University | students_master | 3424  | estimate | 0.3 | YOK Vakif 2019 Raporu Tablo 3/9/14 |
| A | Hurghada | كلية التربية بالغردقة | Faculty of Education in Hurghada, So | faculty_share_top1 | 100  | estimate | 0.3 | Hurghada University |
| A | Hurghada | المعهد القومي لعلوم البحار والمصايد فرع البحر الأحمر | Natio | location | Hurghada, Red Sea Governorate  | estimate | 0.3 | Institute branch name |
| A | Hurghada | كلية التربية بالغردقة | Faculty of Education in Hurghada, So | admission_route | national tansik coordination by Thanaweya Amma score  | estimate | 0.3 | WES 2019 |
| A | Tokyo | 青山学院大学 | Aoyama Gakuin University | faculty_count | 817  | estimate | 0.3 | Aoyama Gakuin annual report 2019 |
| A | Sao Paulo | Universidade Presbiteriana Mackenzie | Mackenzie Presbyteria | tuition_domestic_year | 18696 BRL | estimate | 0.3 | Instituto Semesp Mapa 2021 via Banco do Brasil blo |
| A | Sao Paulo | Universidade Presbiteriana Mackenzie | Mackenzie Presbyteria | tuition_foreign_year | 18696 BRL | estimate | 0.3 | Instituto Semesp Mapa 2021 via Banco do Brasil blo |
| A | Sao Paulo | Pontifícia Universidade Católica de São Paulo | Pontifical C | tuition_domestic_year | 18696 BRL | estimate | 0.3 | Instituto Semesp Mapa 2021 via Banco do Brasil blo |
| A | Sao Paulo | Pontifícia Universidade Católica de São Paulo | Pontifical C | tuition_foreign_year | 18696 BRL | estimate | 0.3 | Instituto Semesp Mapa 2021 via Banco do Brasil blo |
| A | Sao Paulo | Universidade Paulista | Paulista University | tuition_domestic_year | 18696 BRL | estimate | 0.3 | Instituto Semesp Mapa 2021 via Banco do Brasil blo |
| A | Sao Paulo | Universidade Paulista | Paulista University | tuition_foreign_year | 18696 BRL | estimate | 0.3 | Instituto Semesp Mapa 2021 via Banco do Brasil blo |
| A | Sao Paulo | Universidade Cruzeiro do Sul | Cruzeiro do Sul University | tuition_domestic_year | 18696 BRL | estimate | 0.3 | Instituto Semesp Mapa 2021 via Banco do Brasil blo |
| A | Sao Paulo | Universidade Cruzeiro do Sul | Cruzeiro do Sul University | tuition_foreign_year | 18696 BRL | estimate | 0.3 | Instituto Semesp Mapa 2021 via Banco do Brasil blo |
| A | Sao Paulo | Universidade Nove de Julho | Nove de Julho University | tuition_domestic_year | 18696 BRL | estimate | 0.3 | Instituto Semesp Mapa 2021 via Banco do Brasil blo |

## Файлы

blockA.csv, blockB.csv, blockC.csv, blockD.csv — данные по схеме брифа (23 колонки); registries.csv — реестры по странам с доступностью; sources_log.csv; failures.csv; audit.csv — самопроверка 8%; stats.json; BRIEF.md — правила и схема; region_reports/ — отчёты пяти регионов с таблицами и сомнительными значениями по регионам.
