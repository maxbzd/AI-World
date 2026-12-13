# T06 — Места и геоданные: отчёт

Дата сборки: 2026-12-13. 7 агентов по группам городов (A–G, шарды в `shards/`), слияние и проверка координатором (`merge_verify.py`, `topup.py`, `recheck.py`).

## Итог по квотам

| Блок | Квота | Получено | % |
|---|---|---|---|
| places.csv (34 города × 150) | 5100 | **5100** | 100 |
| мест с координатами lat/lon | ≥90% | **5100/5100 = 100%** | — |
| districts.csv (26 городов 2-го уровня × 15) | 390 | **390** | 100 |
| opendata.csv (≥3 набора × 34 города) | ≥102 | **142** (3–7 на город) | 139 |
| различных URL в данных | — | **5303** | — |
| sources_log.csv | — | 780 строк, 554 различных URL запросов | — |

## Города: места / районы / opendata

| Город | Мест/150 | % координат | Районов/15 | Opendata |
|---|---|---|---|---|
| Kyiv | 150 | 100 | — (1-й уровень) | 3 |
| Warsaw | 150 | 100 | — | 4 |
| Berlin | 150 | 100 | — | 4 |
| London | 150 | 100 | — | 4 |
| New York | 150 | 100 | — | 4 |
| Tokyo | 150 | 100 | — | 4 |
| Lisbon | 150 | 100 | — | 4 |
| Dubai | 150 | 100 | — | 4 |
| Lviv | 150 | 100 | 15 | 3 |
| Odesa | 150 | 100 | 15 | 3 |
| Kharkiv | 150 | 100 | 15 | 3 |
| Dnipro | 150 | 100 | 15 | 4 |
| Krakow | 150 | 100 | 15 | 7 |
| Munich | 150 | 100 | 15 | 4 |
| Prague | 150 | 100 | 15 | 4 |
| San Francisco | 150 | 100 | 15 | 4 |
| Toronto | 150 | 100 | 15 | 4 |
| Istanbul | 150 | 100 | 15 | 4 |
| Tbilisi | 150 | 100 | 15 | 4 |
| Tel Aviv | 150 | 100 | 15 | 4 |
| Barcelona | 150 | 100 | 15 | 4 |
| Rome | 150 | 100 | 15 | 4 |
| Paris | 150 | 100 | 15 | 5 |
| Amsterdam | 150 | 100 | 15 | 5 |
| Stockholm | 150 | 100 | 15 | 4 |
| Vilnius | 150 | 100 | 15 | 4 |
| Hurghada | 150 | 100 | 15 | 4 |
| Bangkok | 150 | 100 | 15 | 4 |
| Moscow | 150 | 100 | 15 | 4 |
| Minsk | 150 | 100 | 15 | 4 |
| Shanghai | 150 | 100 | 15 | 6 |
| Mumbai | 150 | 100 | 15 | 5 |
| Lagos | 150 | 100 | 15 | 5 |
| Sao Paulo | 150 | 100 | 15 | 5 |

## Метод

- **Места**: Overpass API (overpass-api.de и зеркала lz4/z/maps.mail.ru — основной часто давал 502) и Nominatim по bbox города (для мегаполисов bbox сужен к центру; Hurghada расширена на El Gouna/Sahl Hasheesh/Makadi с пометками в note). Только именованные реальные OSM-объекты, `source_url` = страница объекта `openstreetmap.org/node|way|relation/<id>`, confidence 0.8, status found. Квоты разнообразия на город: transport ~20, park 15, street/square 15, museum/theatre/cinema 15, university/hospital/library 15, market/mall 15, cafe/bar/restaurant 25, sport 10, hotel/office/attraction/other 20. Топ категорий суммарно: park 447, restaurant 384, station 346, museum 255, hotel 238, cafe 216, mall 212, transport_station 200, attraction 197, street 194, square 193, bar 188.
- При слиянии удалены 32 дубля city+name (сетевые точки Bangkok/Moscow/Tel Aviv/Minsk/Hurghada: McDonald's, Vkusno i tochka и т.п. разными node) и добраны 32 уникальных места из кэша Overpass группы F (`topup.py`) — итог ровно 150/город, дублей 0. В B_districts.csv исправлено закавычивание 24 Wikipedia-URL с запятой.
- **Районы**: административные единицы из Wikipedia/OSM/официальных страниц; где административных <15 (Lviv 6, Odesa 4, Minsk 9, Tbilisi 10, Barcelona 10, Amsterdam 7+Weesp и др.) — добиты историческими местностями/микрорайонами с источником. Население заполнено у 267/390 только с источником (годы разные: перепись 2001 Украина, 2009 Bangkok, 2010 Krakow, 2014 Stockholm, 2017 Tbilisi, 2021 Prague/Barcelona/Rome, 2023 Paris/Istanbul/Minsk, 2025 Munich и т.д.); у 123 пусто. Статусы строк: found 248, estimate 105, not_found 37. Оценки safety/transport/green 1–5, building_type, price_level — estimate, confidence ≤0.3, обоснование в note. Цена м² и аренда не собирались (другая сессия).
- **Opendata**: Geofabrik-экстракты (ODbL, размеры из HEAD), BBBike, городские/национальные порталы, 3D/CityGML где подтверждены (Berlin 3D-Downloadportal, Amsterdam 3d.amsterdam.nl LoD2 + TU Delft CityGML, Munich LoD2 Баварии, Stockholm 3D/3CIM, Prague IPR 3D, Tokyo PLATEAU). Страницы реально открывались curl; license/size = unknown, где не видны.

## Самопроверка (5%)

- Места: случайная выборка 255 строк (seed 20261213) перепроверена через OSM API (`api.openstreetmap.org/api/0.6/{nodes,ways,relations}.json`): все 255 объектов возвращены, имя совпало с name/name:en или оригиналом в note — **подтверждено 255/255 = 100%** (`recheck_places.json`).
- Районы: HEAD по случайным 20 URL — 20×200.
- Opendata: HEAD по случайным 20 URL — 17×200, 1×412, 1×400, 1 обрыв соединения (порталы с бот-защитой; в sources_log коды зафиксированы честно).
- found без URL: 0. Дубли ключа city+name: 0.

## Невыполненное и слабые места (честно)

1. **price_segment = unknown у всех 5100 мест** — ценовых данных в OSM нет, не выдумывали.
2. **district у мест заполнен только у 793/5100 (15,5%)** — только из OSM-тегов addr:suburb/district; геокодирование по полигонам районов не делалось.
3. **Население районов**: пусто у 123/390; заполненное — разных лет (2001–2025), между городами напрямую не сравнивать. Hurghada 0/15, Mumbai и Sao Paulo 0/15 по населению.
4. **Оценки районов 1–5 — экспертные estimate**, не измеренные; safety украинских городов — с военным дисконтом.
5. **Выборка мест — не «топ-150»**: отбор внутри категорий по наличию wikidata/website/алфавиту, bbox центральный — периферия мегаполисов представлена слабо; отдельные пограничные объекты внутри bbox (станции пригородов Львова/Кракова).
6. **Имена не латиницей у 496 мест** (Lviv 107, Dnipro 94, Kharkiv 75, Shanghai 66, Odesa 60, Kyiv 41, Minsk 26, Moscow 18) — где в OSM нет name:en, транслитерацию не выдумывали.
7. **Категориальные перекосы**: Vilnius transport 12/20 (нет метро/трамвая, закрыто парками); Lagos street/square 0 кандидатов (добрано place_of_worship/suburb/neighbourhood), university 0; market/mall местами содержит супермаркеты (группа A: 6–7/город); office редка.
8. **Opendata**: лицензии у многих наборов unknown (не видны на лендингах/HEAD); BBBike нет для Kyiv, Vilnius, Rome, Tbilisi, Tel Aviv, Hurghada и украинских городов; городские порталы Kyiv/Lisbon/Berlin/Barcelona/Istanbul/Tbilisi/Tel Aviv/Bangkok/Moscow/Minsk/Vilnius блокировали curl (403/таймаут/обрыв) — заменены Geofabrik/BBBike/HDX/национальными порталами; CityGML/3D подтверждены только для части европейских городов и Tokyo.
9. Координаты way/relation — центр объекта из Overpass (`out center`), не вход/центроид полигона в строгом смысле.
10. Данные OSM — текущие (2026), не срез 2019 года: места могли открыться/закрыться после 2019.

## 30 самых сомнительных значений

Реальные OSM-объекты, но слабые как «места жизни» (аббревиатуры, служебные категории, природные объекты):

1. Shanghai — «4» (station) — openstreetmap.org/node/573255220
2. Dnipro — «2.25» (restaurant) — node/718501096
3. Hurghada — Taxi (taxi) — node/6275242055
4. Hurghada — Sharm al Naqa (bay) — node/767991726
5. Hurghada — Tobia Hamra (reef) — node/663869789
6. Bangkok — Sena Ruam (construction) — node/270666805
7. Bangkok — Pak Khlong San (site) — node/10599332769
8. Bangkok — Thonburi (Original) (site) — node/10610358534
9. Minsk — Joint stock company (company) — node/3888276706
10. Minsk — Belcommunproekt (company) — node/4092288274
11. Moscow — Kremlin Clock (clock) — node/1994968044
12. London — Ukrainian Catholic Cathedral… (other) — way/138198272
13. Amsterdam — HBOK (sports_centre) — node/4702023918
14. Amsterdam — HEMA (department_store) — node/1625025605
15. Paris — HEMA (department_store) — way/333491865
16. Paris — EDO (garden) — way/1315920536
17. Paris — ACBB (sports_centre) — node/1272963732
18. Barcelona — ADK (supermarket) — node/14109181101
19. Istanbul — A101 (supermarket) — node/2501476741
20. Kharkiv — VIVA (hotel) — node/1436732039
21. Krakow — UNA (cafe) — node/475613765
22. Lisbon — UCI (cinema) — node/476943348
23. Mumbai — CCD (bar) — node/3204250715
24. Mumbai — BSEL (office) — node/415303786
25. Mumbai — SAC (sports_centre) — way/52511856
26. Munich — HIT (supermarket) — node/291204623
27. Prague — IKEM (hospital) — way/23093458
28. Shanghai — UCAN (sports_centre) — node/6528030465
29. Shanghai — BHG (supermarket) — node/1954012896
30. Tbilisi — ALG (office) — node/14081913530

## Файлы

- `places.csv` (5100), `districts.csv` (390), `opendata.csv` (142), `sources_log.csv` (780), `plan.md`, `report.md`
- Шарды и скрипты агентов: `shards/A_*` … `G_*` (+ кэши Overpass), отчёты групп `shards/*_report.md`
- Проверка: `merge_verify.py`, `topup.py`, `recheck.py`, `recheck_places.json`, `merge_stats.json`
