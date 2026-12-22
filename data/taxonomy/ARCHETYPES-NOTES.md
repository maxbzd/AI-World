# Архетипы бизнеса: заметки по калибровке (ARCHETYPES-NOTES)

Файл: `data/world/kyiv-2019/business.toml`. Добавлено 20 архетипов к исходным 12 (12 и таблица `[social]` не тронуты). Деньги в гривнах, базовый 2019 год, месячные значения.

## Принцип калибровки

По формулам `core/src/business.rs`: выручка = min(спрос, ёмкость), спрос ~ `revenue_median_uah`, ёмкость = `revenue_per_staff_uah` x (1,5 + сотрудники); постоянные расходы масштабируются от 35% (владелец один) до 100% (достигнут `target_staff`); прибыль = выручка x (1 - cogs - 0,05 налог) - постоянные - сотрудники x зарплата.

Для каждого архетипа задана целевая маржа при `target_staff` (8-30%), затем `fixed_costs_uah` решено из уравнения: fixed = median x (1 - cogs - 0,05 - маржа) - target_staff x wage (округлено до тысяч). `revenue_per_staff_uah` = 1,25 x median / (1,5 + target_staff): ёмкость на 25% выше спроса, поэтому на полной укомплектации бизнес упирается в спрос, а соло-владелец упирается в ёмкость (1,5 работника).

## Проверочная таблица (python, нейтральный спрос: fit 0,5, репутация 50, без маркетинга, luck=1)

| id | median | cogs | target | wage | fixed | rev/staff | маржа на target | выручка соло | прибыль соло/мес |
|---|---|---|---|---|---|---|---|---|---|
| ai_lab | 2,000,000 | 0.25 | 12 | 55,000 | 440,000 | 185,200 | 15.0% | 277,800 | 8,682 |
| hardware_maker | 900,000 | 0.55 | 8 | 18,000 | 108,000 | 118,400 | 12.0% | 177,600 | 22,156 |
| biotech_lab | 800,000 | 0.2 | 8 | 26,000 | 272,000 | 105,300 | 15.0% | 157,950 | -4,653 |
| media_company | 350,000 | 0.3 | 6 | 16,000 | 89,000 | 58,300 | 12.1% | 87,450 | 14,122 |
| bank_fintech | 3,000,000 | 0.35 | 15 | 16,000 | 960,000 | 227,300 | 20.0% | 340,950 | -188,157 |
| game_studio | 500,000 | 0.3 | 6 | 35,000 | 40,000 | 83,300 | 15.0% | 124,950 | 62,017 |
| logistics | 450,000 | 0.62 | 6 | 11,000 | 38,000 | 75,000 | 9.9% | 112,500 | 18,885 |
| agriculture | 500,000 | 0.55 | 6 | 8,000 | 92,000 | 83,300 | 12.0% | 124,950 | 5,820 |
| construction | 1,200,000 | 0.6 | 8 | 12,000 | 204,000 | 157,900 | 10.0% | 236,850 | -9,439 |
| hospitality | 500,000 | 0.28 | 7 | 9,500 | 198,000 | 73,500 | 14.1% | 110,250 | -18,144 |
| clinic | 700,000 | 0.2 | 8 | 15,000 | 251,000 | 92,100 | 22.0% | 138,150 | -9,998 |
| transport_service | 350,000 | 0.45 | 5 | 11,000 | 78,000 | 67,300 | 12.0% | 100,950 | 11,475 |
| energy_utility | 2,500,000 | 0.45 | 10 | 14,000 | 610,000 | 271,700 | 20.0% | 407,550 | -61,442 |
| wholesale_trade | 1,800,000 | 0.82 | 5 | 13,000 | 25,000 | 346,200 | 8.0% | 519,300 | 55,009 |
| repair_workshop | 150,000 | 0.3 | 3 | 12,000 | 31,000 | 41,700 | 20.3% | 62,550 | 23,091 |
| entertainment_venue | 600,000 | 0.3 | 8 | 10,000 | 238,000 | 78,900 | 12.0% | 118,350 | -30,799 |
| fitness_club | 350,000 | 0.08 | 5 | 10,500 | 200,000 | 67,300 | 14.9% | 100,950 | -12,174 |
| beauty_salon | 180,000 | 0.2 | 4 | 11,000 | 59,000 | 40,900 | 17.8% | 61,350 | 14,903 |
| pharmacy | 450,000 | 0.68 | 3 | 12,000 | 49,000 | 125,000 | 8.1% | 187,500 | 22,858 |
| telecom | 1,200,000 | 0.3 | 10 | 14,000 | 340,000 | 130,400 | 25.0% | 195,600 | -20,686 |

Соло-владелец: либо скромная прибыль (до ~60 тыс.), либо небольшой убыток (до ~30 тыс. в мес., у банка/коммунальщика пропорционально масштабу: -188 тыс. и -61 тыс. при капитале 20 млн и 12 млн). Накопленный убыток до выхода на зрелость при соло-режиме (скрипт: рамп^1,5 до maturity_months) составил 0-58% стартового капитала; максимум у entertainment_venue (58%) и fitness_club (35%), у остальных ниже ~31%. Для ai_lab, biotech_lab и telecom убыток до зрелости при найме команды выше (команда с зарплатами за год до выручки), но стартовый капитал рассчитан на 2-3 года зарплат; успешный экземпляр выходит на 15-25% маржи.

## Что покрывает каждый архетип и откуда цифры

- **ai_lab** (provenance = placeholder): AI research lab or foundation-model company (Anthropic-like): ML research, compute-heavy model training, API and licensing revenue. Выручка в зрелости 2,000,000 грн/мес, cogs 0.25, штат 12, зарплата 55,000, sigma 1.9, зрелость 30 мес. Комментарий: Frontier AI lab. Payroll of ~55k UAH per ML researcher (about 2k USD at 2019 rates), compute is the cogs. Years of losses before revenue; hit-or-miss outcome.
- **hardware_maker** (provenance = placeholder): Electronics and hardware maker: computers, phones, thermometers, light-bulb and appliance brands, devices. Выручка в зрелости 900,000 грн/мес, cogs 0.55, штат 8, зарплата 18,000, sigma 0.9, зрелость 16 мес. Комментарий: Brand electronics (assembly from components, outsourced factory). Gross margin ~40-45%, long certification and tooling cycle.
- **biotech_lab** (provenance = placeholder): Biotech, pharma R&D or diagnostics lab: drug discovery, genetic testing, medical devices R&D. Выручка в зрелости 800,000 грн/мес, cogs 0.2, штат 8, зарплата 26,000, sigma 1.8, зрелость 36 мес. Комментарий: Slow R&D; most ventures fail, a few succeed. Damodaran biotech net margin is negative on average: only a successful one earns a margin.
- **media_company** (provenance = placeholder): Media company: news site, TV or radio channel, magazine, podcast network, streaming platform. Выручка в зрелости 350,000 грн/мес, cogs 0.3, штат 6, зарплата 16,000, sigma 1.0, зрелость 14 мес. Комментарий: Advertising-funded content producer; thin margins, hits dominate.
- **bank_fintech** (provenance = derived): Bank, payment service, lending, insurance or fintech company. Выручка в зрелости 3,000,000 грн/мес, cogs 0.35, штат 15, зарплата 16,000, sigma 0.7, зрелость 24 мес. Комментарий: Capital-heavy and regulated; staff wage anchored on Ukrstat financial sector (11.3k average in 2019, bank staff higher in Kyiv).
- **game_studio** (provenance = placeholder): Video game or interactive entertainment studio: mobile, PC, console games. Выручка в зрелости 500,000 грн/мес, cogs 0.3, штат 6, зарплата 35,000, sigma 1.9, зрелость 18 мес. Комментарий: Hit-driven. Kyiv game dev salaries are high versus the market (about 1.2-1.5k USD per month for mid developers). Platform fee 30% is the cogs.
- **logistics** (provenance = placeholder): Logistics, freight forwarding, courier, delivery, warehousing. Выручка в зрелости 450,000 грн/мес, cogs 0.62, штат 6, зарплата 11,000, sigma 0.5, зрелость 6 мес. Комментарий: Asset-based freight/courier. Trucking net margin ~4% in Damodaran; set a bit higher for a surviving operator.
- **agriculture** (provenance = derived): Farm, greenhouse, agro-producer, food processing at farm scale. Выручка в зрелости 500,000 грн/мес, cogs 0.55, штат 6, зарплата 8,000, sigma 0.6, зрелость 12 мес. Комментарий: Seasonal farming; wage anchored on Ukrstat agriculture (about 7.4k in 2019, rounded up to the end-2019 level).
- **construction** (provenance = derived): Construction, renovation, building contractor, developer of small projects. Выручка в зрелости 1,200,000 грн/мес, cogs 0.6, штат 8, зарплата 12,000, sigma 0.6, зрелость 8 мес. Комментарий: Contractor with subcontracting; wage anchored on Ukrstat construction (about 8.9k in 2019, rounded up to the end-2019 level and for Kyiv).
- **hospitality** (provenance = derived): Hotel, hostel, guest house, apartment rentals, tourism operator. Выручка в зрелости 500,000 грн/мес, cogs 0.28, штат 7, зарплата 9,500, sigma 0.5, зрелость 8 мес. Комментарий: Wage anchored on Ukrstat accommodation and food (about 7.1k in 2019, rounded up for Kyiv end-2019).
- **clinic** (provenance = placeholder): Private clinic, dental practice, medical centre, veterinary clinic. Выручка в зрелости 700,000 грн/мес, cogs 0.2, штат 8, зарплата 15,000, sigma 0.3, зрелость 10 мес. Комментарий: Private health care in Kyiv: doctors earn 15-25k, nurses 8-10k, so a blended 15k. Healthcare facilities margin 13% in Damodaran.
- **transport_service** (provenance = derived): Taxi, ride-hailing, passenger transport, car sharing, car rental. Выручка в зрелости 350,000 грн/мес, cogs 0.45, штат 5, зарплата 11,000, sigma 0.5, зрелость 4 мес. Комментарий: Wage anchored on Ukrstat transport and storage (about 7.4k, rounded up for Kyiv driver pay).
- **energy_utility** (provenance = derived): Energy producer or utility: solar plant, heat supply, water and waste company. Выручка в зрелости 2,500,000 грн/мес, cogs 0.45, штат 10, зарплата 14,000, sigma 0.3, зрелость 12 мес. Комментарий: Regulated, stable revenue; Damodaran utilities net margin 14%, operating 23%; wage from Ukrstat industry (about 7.4k, higher for Kyiv utilities).
- **wholesale_trade** (provenance = derived): Wholesale distributor, importer, trading company, supply company. Выручка в зрелости 1,800,000 грн/мес, cogs 0.82, штат 5, зарплата 13,000, sigma 0.5, зрелость 8 мес. Комментарий: Distributors earn thin margins (Damodaran distributors net 6% / operating 10%); wage anchored on Ukrstat trade (about 8.3k, rounded up for Kyiv).
- **repair_workshop** (provenance = placeholder): Repair workshop: electronics, appliances, auto repair, tailoring, locksmith, small specialist craft. Выручка в зрелости 150,000 грн/мес, cogs 0.3, штат 3, зарплата 12,000, sigma 0.4, зрелость 4 мес. Комментарий: Labour-based craft; materials ~30% of revenue.
- **entertainment_venue** (provenance = placeholder): Club, cinema, bar-club, escape room, theatre, event space, amusement venue. Выручка в зрелости 600,000 грн/мес, cogs 0.3, штат 8, зарплата 10,000, sigma 0.7, зрелость 8 мес. Комментарий: Hit-driven nightlife and events; Damodaran entertainment operating margin ~11%.
- **fitness_club** (provenance = placeholder): Gym, fitness club, yoga studio, sports school, swimming pool. Выручка в зрелости 350,000 грн/мес, cogs 0.08, штат 5, зарплата 10,500, sigma 0.4, зрелость 8 мес. Комментарий: Membership business with high rent; Kyiv trainers earn about 10k. Ukrstat arts and sports average was higher (about 9.9k) but is a decoded value with uncertain label.
- **beauty_salon** (provenance = placeholder): Beauty salon, nail studio, spa, cosmetology, massage. Выручка в зрелости 180,000 грн/мес, cogs 0.2, штат 4, зарплата 11,000, sigma 0.35, зрелость 4 мес. Комментарий: Service business; masters are paid about 11k as a base.
- **pharmacy** (provenance = placeholder): Pharmacy, drugstore, medical goods retail, optics. Выручка в зрелости 450,000 грн/мес, cogs 0.68, штат 3, зарплата 12,000, sigma 0.3, зрелость 5 мес. Комментарий: Pharmacy gross margin ~30-35% under regulated markups; licence required.
- **telecom** (provenance = derived): Telecom operator, ISP, mobile virtual operator, cloud and data-centre services, hosting. Выручка в зрелости 1,200,000 грн/мес, cogs 0.3, штат 10, зарплата 14,000, sigma 0.5, зрелость 18 мес. Комментарий: Damodaran telecom services net 14%, operating 20%; wage anchored on Ukrstat information and telecom (about 13k in 2019).

## Реальные источники и их ограничения

1. **Держстат (ukrstat.gov.ua)**, таблицы средней зарплаты по видам экономической деятельности за 2019 год (например, `km.ukrstat.gov.ua/ukr/statinf/dn/szp_ved0119.htm`). При автоматическом извлечении кодировка таблицы нарушена, подписи строк восстановлены по порядку КВЭД и не гарантированы. Использованы значения: сельское хозяйство ~7,4 тыс., строительство ~8,9 тыс., торговля ~8,3 тыс., транспорт ~7,4 тыс., информация и телекоммуникации ~13,0 тыс., финансовая деятельность ~11,3 тыс., размещение и питание ~7,1 тыс. Это годовые средние по стране; в `wage_uah` значения округлены вверх (уровень конца 2019, Киев выше средней по стране; в среднем по стране в ноябре 2019 было 10 679 грн, по сообщению Держстату). Поэтому «derived» там означает «привязано к зарплатной статистике», а не «точное значение».
2. **Damodaran (NYU Stern), маржа по отраслям** (`pages.stern.nyu.edu/~adamodar/New_Home_Page/datafile/margin.html`). Прочитана версия на январь 2026, не на январь 2019, и это данные по США: ориентир только по порядку величин. Использованные значения (чистая / операционная до налога): ПО 25% / 33%; биотех -5% / 9%; фарма 19% / 30%; телеком 14% / 20%; электроэнергетика 14% / 23%; строительство/инжиниринг 6% / 6%; грузовики 4% / 7%; дистрибьюторы 6% / 10%; развлечения 4% / 11%; больницы 6% / 13%; сельское хозяйство 4% / 5%; отели/гейминг 10% / 19%. Реальные малые украинские бизнесы обычно ниже больших публичных американских компаний; я намеренно держу целевую маржу 8-30%, как требует калибровка, а не по Damodaran.
3. Всё остальное (капитал, sigma, hazard, maturity, skill_weight, cogs, структура постоянных расходов) **не взято из источника**: это инженерные оценки автора. Поиск не дал табличных украинских данных по начальному капиталу и долям cogs по секторам.

## Сомнения

- Целевая маржа 8-30% принудительная; в реальности у ритейла-подобных (wholesale_trade, pharmacy, logistics) она ближе к 3-8%.
- ai_lab и biotech_lab: капитал 8 и 5 млн грн (~300 и ~190 тыс. долларов по курсу 2019) мало для настоящих фронтирных лабораторий; сделано, чтобы в симуляции они были достижимы, а потери до выхода окупаемости давали естественный отбор. Маржа у них показана для успешного исхода; sigma 1,8-1,9 и maturity 30-36 мес. задают высокий риск.
- bank_fintech: на деле требует лицензии НБУ и минимального уставного капитала (для банка в 2019 году 200 млн грн); здесь это модель малого финтеха/платёжной компании, а не банка с лицензией.
- `provenance = "derived"` стоит у 8 архетипов только за привязку зарплаты (Держстат) и класса маржи (Damodaran); остальные числа в них placeholder.
- Конкретная калибровка зарплат ai_lab/game_studio/biotech_lab/hardware_maker (55k/35k/26k/18k) основана на общих знаниях о зарплатах в Киеве в 2019, не на проверенной статистике.
