# Отчёт пайплайна данных

Пайплайн НЕ меняет пак; ниже статус каждого поля пака после слияния фрагментов из `pipeline/out/`.

| Поле пака | Статус | Источник / комментарий |
|---|---|---|
| `world.inflation` 2019..2022 | **derived** | World Bank FP.CPI.TOTL UKR: 2019=1.0000, 2020=1.0528, 2021=1.1159, 2022=1.2793 (сейчас в паке 1.00/1.04/1.09/1.20) |
| `district[].weight` | placeholder | население районов не получено (Wikidata вернул население лишь для 4 из 10 районов: Деснянский, Печерский, Святошинский, Дарницкий, разные годы; смешивать не стали) |
| `district[].price_index` | placeholder | реальных цен по районам нет; OSM даёт только плотность объектов (`amenities.csv`, текущие данные, не 2019) - ориентир, не индекс цен |
| `fx` (новое, не в схеме пака) | **real** | НБУ, 48 месячных точек USD/EUR (`fx.csv`) |
| `demographics.age_bands` | placeholder | нет источника в этом прогоне (Госстат ukrstat.gov.ua недоступен из-за TLS-ошибки сертификата) |
| `demographics.female_share` | placeholder | нет источника в этом прогоне (Госстат ukrstat.gov.ua недоступен из-за TLS-ошибки сертификата) |
| `demographics.homeowner_share` | placeholder | нет источника в этом прогоне (Госстат ukrstat.gov.ua недоступен из-за TLS-ошибки сертификата) |
| `demographics.mortality_a` | placeholder | нет источника в этом прогоне (Госстат ukrstat.gov.ua недоступен из-за TLS-ошибки сертификата) |
| `demographics.mortality_b` | placeholder | нет источника в этом прогоне (Госстат ukrstat.gov.ua недоступен из-за TLS-ошибки сертификата) |
| `demographics.net_wage_ratio` | placeholder | нет источника в этом прогоне (Госстат ukrstat.gov.ua недоступен из-за TLS-ошибки сертификата) |
| `demographics.savings_months_median` | placeholder | нет источника в этом прогоне (Госстат ukrstat.gov.ua недоступен из-за TLS-ошибки сертификата) |
| `demographics.savings_months_sigma` | placeholder | нет источника в этом прогоне (Госстат ukrstat.gov.ua недоступен из-за TLS-ошибки сертификата) |
| `demographics.standard_wage_uah` | placeholder | нет источника в этом прогоне (Госстат ukrstat.gov.ua недоступен из-за TLS-ошибки сертификата) |
| `demographics.premium_wage_uah` | placeholder | нет источника в этом прогоне (Госстат ukrstat.gov.ua недоступен из-за TLS-ошибки сертификата) |
| `labor.find_rate_per_hour` | placeholder | нужен опросный источник (Госстат, ЛФС) |
| `catalog.item[]` (248 записей) | placeholder: 247 | цены на товары не получены: Госстат, Wayback-снимки и портал открытых данных Киева недоступны (BLOCKED_HOSTS.md) |
| `professions.profession[].wage_median` (41 записей) | placeholder: 41 | зарплаты - Госстат; недоступен |

## Что реально получено

- НБУ USD/UAH на 2019-01-01 = 27.688264, 2022-01-01 = 27.2782, 2022-12-01 = 36.5686.
- Инфляция ИПЦ г/г (World Bank): 2019: 7.89%, 2020: 2.73%, 2021: 9.36%, 2022: 20.18%.
- OSM (текущие данные) по городу: {'barber': 679, 'cafe': 2137, 'cinema': 49, 'clinic': 648, 'dentist': 633, 'gym': 202, 'hospital': 155, 'kindergarten': 681, 'pharmacy': 1641, 'restaurant': 1054, 'school': 576, 'supermarket': 793}; по районам получено: 0.

## Ограничения

- CPI среднегодовой, поэтому якорь 1 января - интерполяция (геометрическое среднее соседних лет), не измерение.
- OSM отражает сегодняшнее состояние, не 2019 год.
- Цены на конкретные товары и зарплаты остаются заглушками: нужен Госстат/Wayback, которые недоступны.
