# AI World Wayback 2019 — план источников

Дата: 2026-12-13. Папка: ~/workspace/ai-world-wayback-2026-12-13/

## Пробные запросы к Wayback CDX (2026-12-13, вежливый темп, sleep 3с)
1. Kyiv: CDX numbeo.com/cost-of-living/in/Kiev 20181201-20200131 → 200, снимки 20190406, 20190716, 20190907, 20191019.
2. Warsaw: CDX numbeo.com/cost-of-living/in/Warsaw → 200, снимки 20190406, 20190722, 20190821, 20190907.
3. Lviv: CDX numbeo.com/cost-of-living/in/Lviv → 200, снимки 20190406, 20190716, 20190907, 20191015.
Вывод: архив доступен, Numbeo-снимки середины 2019 есть; берём снимок ближе к 2019-07-01.

## Источники по блокам
- Цены (26 городов 2 уровня): 1) архив Numbeo cost-of-living (снимок ~июль 2019) — основная корзина; 2) архив Expatistan; 3) статслужбы/тарифы для пробелов (транспорт, бензин, ЖКХ); 4) архив онлайн-прайсов.
- Аренда (34 города): 1) статслужбы/реестры/центробанки, отчёты Knight Frank/Savills/Colliers/CBRE/JLL 2019 (PDF); 2) архив нац. порталов (Otodom, ImmoScout24, Rightmove/Zoopla, Dom.ria/OLX, Idealista, Funda, Hemnet, KV.ee/Aruodas, Sahibinden, MyHome.ge, Yad2, ЦИАН/Avito, Kufar/Realt.by, Anjuke/Lianjia, Magicbricks/99acres, PropertyPro Nigeria, VivaReal/ZAP, Propertyfinder/Bayut, Suumo, StreetEasy/Zillow, Rentals.ca); 3) Numbeo архив (centre/outside, buy/m2, utilities) как последнее средство conf 0.3-0.4; citywide — только если источник прямо даёт citywide, иначе estimate с method (среднее centre/outside) conf≤0.3 или not_found.
- Зарплаты (26 городов): 1) архив SalaryExplorer/Paylab (страна/город, профессии); 2) архив Glassdoor/Indeed/Payscale/Jooble/HH/Work.ua/Naukri/Catho/Jobberman; 3) статслужбы по занятиям 2019 (scope country/region честно), бюджетные сетки (врач/учитель/полиция).

## Правила (жёсткие)
См. parts/SPEC.md. Ключевое: число прочитано на реально открытой архивной странице 2018-12-01..2020-01-31 или официальной публикации 2019; сниппет поиска ≠ found; ≤1 запрос/2с на хост (для archive.org в параллельных волнах sleep ≥4с); 429/503 → паузы 30с/2мин/10мин до 5 повторов; snapshot_url+snapshot_date обязательны для found из архива.

## Волны
Волна 1: цены 26 городов (4 группы) + аренда 8 городов 1 уровня.
Волна 2: аренда 26 городов (группы) + зарплаты группы.
Волна 3+: добивка пробелов другими источниками (минимум 5 раундов при недоборе), самопроверка 8%, слияние, report, zip.
