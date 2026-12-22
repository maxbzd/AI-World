# AI World — хронология технологий 2018–2025: финальный отчёт

Собрано скриптом из готовых файлов блоков 1–8 в этой папке; новых чисел из интернета не добавлялось. Процент заполненных — доля строк с непустым значением (`value`, для блока 6 — `price_local`, для блока 7 — все строки с событием). Средняя уверенность — среднее `confidence` по всем строкам клетки, включая пустые «не найдено».

## 1. Таблица «блок × страна»

Формат клетки: строк / % заполненных / средняя уверенность.

| Блок | UA | PL | DE | GB | US | JP | PT | AE | GLOBAL | ИТОГО | Норма |
|---|---|---|---|---|---|---|---|---|---|---|---|
| 1. Электромобили и авторынок | 147 / 94.6% / 0.692 | 152 / 96.1% / 0.764 | 109 / 97.2% / 0.637 | 78 / 98.7% / 0.622 | 149 / 99.3% / 0.765 | 119 / 94.1% / 0.655 | 50 / 90.0% / 0.574 | 136 / 87.5% / 0.528 | 51 / 88.2% / 0.659 | **991 / 94.6% / 0.668** | 350 |
| 2. Цифровые услуги и платформы | 99 / 97.0% / 0.615 | 105 / 95.2% / 0.623 | 94 / 97.9% / 0.552 | 89 / 97.8% / 0.543 | 170 / 98.8% / 0.514 | 77 / 94.8% / 0.484 | 124 / 97.6% / 0.714 | 94 / 94.7% / 0.561 | — | **852 / 96.9% / 0.578** | 350 |
| 3. Удалённая работа и офис | 86 / 100.0% / 0.579 | 100 / 100.0% / 0.658 | 97 / 100.0% / 0.781 | 90 / 100.0% / 0.682 | 159 / 100.0% / 0.604 | 82 / 100.0% / 0.522 | 96 / 100.0% / 0.46 | 95 / 100.0% / 0.449 | — | **805 / 100.0% / 0.595** | 250 |
| 4. ИИ и новые технологии | 55 / 90.9% / 0.63 | 56 / 94.6% / 0.613 | 77 / 98.7% / 0.681 | 67 / 100.0% / 0.722 | 147 / 100.0% / 0.764 | 51 / 96.1% / 0.751 | 45 / 88.9% / 0.532 | 42 / 85.7% / 0.621 | 124 / 98.4% / 0.717 | **664 / 96.4% / 0.692** | 250 |
| 5. Новые профессии и рынок труда | 94 / 92.6% / 0.498 | 141 / 96.5% / 0.628 | 122 / 97.5% / 0.522 | 101 / 92.1% / 0.619 | 160 / 98.8% / 0.793 | 91 / 95.6% / 0.579 | 105 / 93.3% / 0.583 | 93 / 92.5% / 0.5 | — | **907 / 95.3% / 0.605** | 250 |
| 6. Цены на технику и услуги | 53 / 81.1% / 0.448 | 75 / 94.7% / 0.472 | 96 / 94.8% / 0.595 | 90 / 94.4% / 0.584 | 100 / 100.0% / 0.662 | 75 / 90.7% / 0.539 | 67 / 88.1% / 0.54 | 64 / 95.3% / 0.512 | — | **620 / 93.2% / 0.556** | 300 |
| 7. События и даты | 69 / 100.0% / 0.704 | 63 / 100.0% / 0.63 | 71 / 100.0% / 0.623 | 67 / 100.0% / 0.7 | 60 / 100.0% / 0.618 | 61 / 100.0% / 0.667 | 60 / 100.0% / 0.663 | 57 / 100.0% / 0.509 | — | **508 / 100.0% / 0.642** | 300 |
| 8. Устаревание | 49 / 95.9% / 0.549 | 42 / 97.6% / 0.617 | 37 / 100.0% / 0.73 | 40 / 100.0% / 0.655 | 58 / 100.0% / 0.59 | 36 / 91.7% / 0.681 | 59 / 96.6% / 0.729 | 32 / 93.8% / 0.737 | — | **353 / 97.2% / 0.655** | 150 |
| **ИТОГО по стране** | **652 / 94.6% / 0.603** | **734 / 96.7% / 0.642** | **703 / 98.0% / 0.628** | **622 / 97.4% / 0.635** | **1003 / 99.5% / 0.672** | **592 / 95.4% / 0.599** | **606 / 95.0% / 0.603** | **613 / 93.5% / 0.531** | **175 / 95.4% / 0.7** | **5700 / 96.5%** | 3000 |

Расхождения с отчётами блоков: число строк по всем 8 блокам в отчётах совпало со скриптом (991/852/805/664/907/620/508/353). Средняя уверенность в отчётах блоков 4 и 6 посчитана только по заполненным строкам (0,718 и 0,596), здесь — по всем строкам (0,692 и 0,556). В отчёте блока 5 норма ошибочно названа 350 вместо 250 из задания — по факту блок норму превышает в обоих вариантах. GLOBAL — глобальные ряды (даты запусков ИИ, батареи, NFT и т.п.), в блоки 2, 3, 5–8 не входит.

## 2. Итоговые счётчики и нормы

- Открыто страниц (журналы sources-block1..8.csv): сумма уникальных URL по блокам — **694** (блок 1: 90, блок 2: 89, блок 3: 71, блок 4: 105, блок 5: 63, блок 6: 91, блок 7: 105, блок 8: 80); после дедупликации между блоками — **682 уникальных URL**. Всего строк в журналах 715 (часть страниц записана отдельно по странам/блокам). Норма 400 страниц — **выполнена** (682 > 400).
- Строк данных всего: **5700**, из них со значением **5501** (96.5%), пустых «не найдено» 199. Норма 3000 строк — **выполнена** с запасом почти в 2 раза.
- Нормы по блокам (350/350/250/250/250/300/300/150): **выполнены все 8**, каждый блок превышает норму в 1,9–3,6 раза (см. таблицу выше). Не выполненных клеток по норме строк нет.
- Качество: строк с confidence ≤0,3 (число только из выдержки поиска или слабый источник, помечено в comment) — **1082** из 5700 (19.0%). Это главный долг качества: такие строки честно помечены, но не равны открытым страницам.
- Строк с годом 2026 (контекстные, где источник уже опубликован): 78. Они не входят в окно 2018–2025 и при загрузке в симулятор их стоит отделить.
- Заявления отчётов об открытых страницах чуть выше журналов: блок 2 — 92 открыто против 89 уникальных URL в журнале, блок 5 — 65 против 63, блок 7 — 107 против 105 (открытые, но не использованные/дедуплицированные страницы). В счётчик выше взят только журнал, как требует задание.
- В данных есть source_url, которых нет в журналах открытых страниц, — это сниппетные строки (в блоке 3, например, 116 уникальных URL в данных против 71 в журнале). Они помечены confidence ≤0,3.

## 3. Что появляется когда (40 строк)

Год появления — дата запуска/доступности из данных, где она есть; иначе первый год наблюдения в собранных рядах (это не обязательно год изобретения технологии). Доля распространения 2025 — только из строк CSV; где значения за 2025 нет, честно указано «нет данных» с ближайшим известным значением. Отдельный файл: `what-appears-when.csv`.

| item | страна | год появления | распространение 2025 | ключевой источник |
|---|---|---|---|---|
| bev_share_new_sales | GB | 2018 | 23.4% новых продаж BEV | https://www.webuyanycar.com/about-us/press-centre/ev-statistics/ |
| bev_share_new_sales | DE | 2019 | 19.1% новых продаж BEV | https://www.radialinsights.com/thought-leadership/evs-took-38-of-germany-s-new-cars-in-november-but-drove-only-4-6-of-its-car-kilometers |
| bev_phev_share_new_sales | US | 2018 | 10% новых продаж BEV+PHEV | https://scraping-agency.com/stats/vehicles/electric-car-sales-share/united-states/ |
| bev_share_new_passenger_market | UA | 2018 | 28.3% рынка новых легковых авто (BEV) | https://open4business.com.ua/en/electric-vehicle-fleet-in-ukraine-more-than-doubled-in-2025/ |
| bev_share_new_sales | PT | 2023 | 22.5% новых продаж BEV (альт. источник: 23.2%) | https://www.best-selling-cars.com/europe/2025-full-year-europe-bev-electric-car-sales-per-european-country/ |
| bev_phev_share_new_sales | JP | 2018 | 3% новых продаж BEV+PHEV | https://geofactbook.com/countries/japan/share-of-new-cars-sold-that-are-electric |
| 5g | AE | 2019 | 99.5% населённых территорий покрыто 5G | https://germanpedia.com/eu-fastest-internet-speed/ |
| 5g | PL | 2020 | нет данных за 2025 (91.0% населения покрыто в 2024) | https://grupapolsatplus.pl/en/archive/plus-launches-first-and-only-commercial-5g-network-poland |
| 5g | JP | 2020 | 38.4% времени на 5G (Docomo, Q3 2025) | https://www.ookla.com/articles/japan-5g-q3-2025 |
| 5g | UA | 2024 | нет данных (коммерческий запуск в данных не зафиксирован; тесты с 2024) | https://app.researchpool.com/index.php/company/kyiv-bmg5331n1011-kyivstar-group-ltd-TDPu0TCNK8/press/kyivstar-group-ltd-kyiv-kyivstar-launches-5g-pilot-program-in-lviv-2n6T0emZ8H |
| starlink | GB | 2021 | нет данных за 2025 (87 000 подключений в 2024) | https://en.wikipedia.org/wiki/List_of_Countries_with_Starlink_availability |
| starlink | UA | 2022 | нет данных за 2025 (23 000 терминалов работало в ноябре 2022) | https://ts2.tech/en/starlink-global-availability-and-impact-report/ |
| chatgpt | GLOBAL | 2022 | 400 млн WAU | https://techcrunch.com/2025/03/06/chatgpt-doubled-its-weekly-active-users-in-under-6-months-thanks-to-new-releases/ |
| chatgpt | UA | 2023 | нет данных (доля пользователей в UA в данных нет) | https://english.nv.ua/life/chatgpt-now-officially-available-in-ukraine-says-information-technology-minister-fedorov-50305145.html |
| github_copilot | GLOBAL | 2022 | нет данных за 2025 (40% кода в файлах с Copilot в 2022) | https://www.theregister.com/software/2022/06/21/github-copilot-launches-with-10/month-subscription-fee/701788 |
| midjourney | GLOBAL | 2022 | нет данных (пользователи по годам в данных нет) | https://kenerateai.com/blogs/history-of-ai-image-generators |
| stable_diffusion | GLOBAL | 2022 | нет данных (пользователи по годам в данных нет) | https://kenerateai.com/blogs/history-of-ai-image-generators |
| ai_in_enterprises | DE | 2021 | 25.97% предприятий (10+ сотрудников) используют ИИ | https://createandgrow.com/research/ai-adoption-enterprises-europe/ |
| telemedicine_video_consultation | DE | 2019 | нет данных за 2025 (27% населения 16+ пользовались в 2024) | https://secpaid.com/blog/launching-telemedicine-platform-germany/ |
| waymo_robotaxi | US | 2018 | 250 000 платных поездок в неделю (альт. источник: 200 000) | https://marketstory.com/data/robotaxi-tracker |
| robotaxi_pilot | AE | 2025 | нет данных (пилот WeRide/Uber и разрешение Baidu Apollo Go в Дубае, 2025) | https://www.khaleejtimes.com/uae/transport/dubai-self-driving-robotaxis-autonomous-vehicle-data-safety |
| escooter_sharing | DE | 2019 | нет данных за 2025 (80 млн поездок в 2023) | https://www.berlin.de/en/getting-around/electric-scooter-sharing/ |
| escooter_sharing | PL | 2021 | нет данных за 2025 (парк 72 000+ самокатов в 2022; закон 2021) | https://mdpi-res.com/d_attachment/energies/energies-16-00554/article_deploy/energies-16-00554.pdf |
| blik | PL | 2024 | нет данных за 2025 (17–18.5 млн активных пользователей в 2024) | https://www.clubitc.eu/2025/02/24/over-2-4-bn-blik-transactions-in-2024-and-7-bn-in-10-years/ |
| monobank | UA | 2018 | 10 млн клиентов | https://en.wikipedia.org/wiki/Monobank_(Ukraine) |
| paypay | JP | 2023 | 70 млн зарегистрированных пользователей | https://japonity.com/tech/japan-fintech-revolution-cashless/ |
| mb_way | PT | 2024 | нет данных за 2025 (6 млн пользователей в 2024) | https://xsolla.com/blog/xsolla-expands-payment-coverage-in-portugal-with-mb-way |
| apple_vision_pro_vr | DE | 2024 | нет данных (доля пользователей VR в DE в данных нет) | https://www.fastcompany.com/91154522/apple-vision-pro-sales-supply-chain-idc-asia-europe-price-cost?partner=rss&utm_source=rss&utm_medium=feed&utm_campaign=rss+fastcompany&utm_content=rss |
| ebike | DE | 2023 | нет данных за 2025 (53% продаж велосипедов в 2023) | https://ebikes-international.com/german-market-report-for-2023-shows-ebikes-at-53-surpass-bicycle-sales-at-47/ |
| tiktok | US | 2021 | 37% взрослых используют TikTok | https://www.pewresearch.org/chart/which-social-media-platforms-are-most-popular-2/ |
| tiktok | UA | 2024 | 30% (опрос, доля пользователей) | https://adsly.pro/guides/telegram-users-in-ukraine-2026/ |
| telegram_news | UA | 2022 | 72% городских жителей 18–65 получают новости из Telegram | https://adsly.pro/guides/telegram-users-in-ukraine-2026/ |
| doordash_food_delivery | US | 2018 | нет данных за 2025 (42 млн пользователей в 2024) | https://www.demandsage.com/doordash-statistics/ |
| remote_work | DE | 2019 | нет данных за 2025 (24% занятых работали из дома в 2024) | https://www.destatis.de/DE/Presse/Pressemitteilungen/2025/09/PD25_N051_13.html |
| remote_work | GB | 2019 | нет данных за 2025 в выбранном ряду (12% работающих взрослых из дома в 2019, пик 49% в 2020) | https://backup.ons.gov.uk/wp-content/uploads/sites/3/2023/02/Characteristics-of-homeworkers-Great-Britain-September-2022-to-January-2023.pdf |
| heat_pumps | DE | 2022 | 299 000 проданных тепловых насосов за 2025 | https://www.strategicrevenueinsights.com/blogs/are-heat-pump-sales-recovering-in-2026 |
| heat_pumps | GB | 2023 | нет данных за 2025 (3% рынка отопления в 2023) | https://www.carbonbrief.org/guest-post-heat-pumps-gained-european-market-share-in-2023-despite-falling-sales |
| rooftop_solar_households | UA | 2018 | 70 000 домохозяйств с СЭС по «зелёному» тарифу | https://www.iea.org/reports/policy-options-to-accelerate-distributed-solar-pv-in-ukraine/distributed-solar-pv-in-ukraine |
| rooftop_solar_shams_dubai | AE | 2024 | 8 430 подключённых зданий, 725 МВт | https://solarquarter.com/2025/06/25/shams-dubai-rooftop-solar-initiative-connects-over-725-mw-to-grid-across-8430-buildings/ |
| crypto_ownership | US | 2021 | 10% взрослых использовали или держали крипту | https://walnutinvest.com/stats/crypto-ownership-statistics |

## 4. 20 самых слабых мест и что искать дальше

1. Блок 5, все страны: 299 сниппет-строк (confidence ≤0,3) — перепроверить открытием страниц, в первую очередь UA и AE (средняя уверенность ~0,50).
2. Блок 3, PT и AE: самая низкая уверенность (0,46/0,45), 94 строки с 0,3 — искать официальные ряды удалёнки (INE, UAE FCSC) вместо СМИ.
3. Блок 6, UA: заполнено только 81,1% цен, уверенность 0,448 — нет рядов laptop/TV, iPhone только 2021/2022/2024, авиабилеты после 2022 отсутствуют (закрытое небо).
4. Блок 1, PT: самая тонкая страна блока (50 строк) — нет долей BEV/PHEV 2018–2022, цен Tesla/VW и остаточной стоимости.
5. Блок 1, AE: 17 пустых строк — парк Дубая и доля EV-продаж 2018–2021, станции DEWA 2018–2022, цены Tesla до 2021 не найдены; часть цен — каталог 2026 г.
6. Блок 1, все страны: сопоставимое бензиновое авто закрыто точечно, не годовыми рядами; остаточная стоимость EV через 3/5 лет фрагментарна (JP в % нет, DE 5 лет нет, PL — немецкий прокси).
7. Блок 2, все страны: подписчики стриминга по странам почти не публикуются — есть цены Netflix/Spotify/Disney+, нет числа подписчиков (GB Netflix, PL/UA Disney+ — пустые строки).
8. Блок 2: тарифы мобильной связи и скорость домашнего интернета по годам 2018–2023 слабые (в основном медианы ~2025); цена такси за км пуста для DE/JP/PL/US.
9. Блок 2: доставка еды — пользователи и средний чек UA и DE слабые, средний чек AE пуст; каршеринг (доли/парк) почти не закрыт.
10. Блок 3: зарплатная премия/скидка за удалёнку не найдена для UA, PL, DE, PT, AE; GB — только сниппеты.
11. Блок 3, UA: удалёнка по всей экономике 2018–2021 и 2025 почти отсутствует (война, статистика прерывается); доля remote-вакансий AE и JP отсутствует.
12. Блок 4: MAU ИИ-ассистентов по странам и пользователи Claude/Midjourney отсутствуют; цены подписок ИИ в PLN/UAH/AED не найдены.
13. Блок 4: абоненты Starlink по странам (кроме GB) и цена Starlink в PT отсутствуют; 5G-абоненты AE не найдены.
14. Блок 4: тепловые насосы UA/PT/JP/AE и цена СЭС 5 кВт UA/PT/AE — пробелы; частные продажи e-scooter вне DE/US e-bike отсутствуют.
15. Блок 5: годы 2018–2021 тонкие (76 строк суммарно) — нет длинных зарплатных рядов по новым ролям вне Eurostat/ONS; prompt engineer без официальной статистики везде.
16. Блок 5, AE/JP: официальная занятость по профессиям почти отсутствует — гайды рекрутеров с широкими противоречивыми диапазонами.
17. Блок 6: аренда авто в сутки — датированного исторического тарифа нет почти везде (пустые строки по 6 странам); авиабилеты DE/PL/PT по годам не найдены.
18. Блок 7: платформенная занятость (даты законов) не покрыта ни по одной стране; tech_law тонкий (21/508), городская специфика слабая (в основном национальный уровень).
19. Блок 8: определения неоднородны между странами (отделения банков — абсолютные числа vs на 100 тыс. взрослых; такси — город vs страна) — симулятору нужна нормализация scope; DVD/физические носители UA/PT/JP и self-checkout PT/AE не найдены.
20. Все блоки: ранние годы 2018–2019 заметно тоньше 2024–2025; часть цен/тарифов без даты на странице отнесена к 2025 с оговоркой — при моделировании старта 2019 года это даёт завышенную точность базы.

## 5. 10 самых полезных источников по каждой стране

Отобраны из журналов sources-block*.csv по числу строк данных, которые на них ссылаются (в скобках), только URL из журналов открытых страниц. Частота не равна официальности: агрегаторы с длинными рядами (DataReportal, countrydata/ITU) дают много строк, но confidence у них ниже, чем у статслужб.

### Украина (UA) — в журналах 77 разных URL, используемых строками этой страны

1. Market Study of Electric Transport and Charging Station Networks 2025 Ukraine (39 строк) — https://www.researchgate.net/publication/403074019_Market_Study_of_Electric_Transport_and_Charging_Station_Networks_2025
2. NBU Key Policy Rate (27 строк) — https://finliteracy.bank.gov.ua/en/monetary/archive-rish
3. Labour Economics in Context of Digitalization Ukraine (25 строк) — http://www.baltijapublishing.lv/omp/index.php/bp/catalog/download/679/17918/38334-1?inline=1
4. Cashless card transactions 2024 NBU (18 строк) — https://aub.org.ua/en/94-6protsent-operatsii-z-kartkamy-u-2024-rotsi-buly-bezhotivkovymy-nbu-2/
5. Ukraine: the front file (17 строк) — https://www.nemico.co/briefings/ukraine-front-file
6. Digital year-end results for Ukraine (16 строк) — https://mezha.ua/en/articles/yakim-bude-internet-ta-cifrova-ekonomika-u-2026-roci-307553/
7. Скільки коштує розмитнення електромобіля 2026 (15 строк) — https://delo.ua/auto/skilki-koshtuye-rozmitnennya-elektromobilya-457390/
8. Electric vehicle fleet in Ukraine doubled in 2025 (15 строк) — https://open4business.com.ua/en/electric-vehicle-fleet-in-ukraine-more-than-doubled-in-2025/
9. Ukraine e-commerce market 2026 study (15 строк) — https://spilnoagency.com.ua/en/instructions-us/ukraine-ecommerce-market-research-2026
10. Український ринок електромобілів торік зріс на 38% (14 строк) — https://business.rayon.in.ua/news/773954-ukrainskiy-rinok-elektromobiliv-torik-zris-na-38

### Польша (PL) — в журналах 93 разных URL, используемых строками этой страны

1. EV registrations in Poland and the EU by year | Fleetscope (64 строк) — https://fleetscope.dawidolko.pl/en/electric/
2. Salaries in IT and Tech - Polish IT Community Report 2024 (49 строк) — https://bulldogjob.com/it-report/2024/salaries
3. NBP interest rates (22 строк) — https://liczymyfinanse.pl/en/guides/nbp-interest-rates/
4. Manager+ No Fluff Jobs IT salaries 2025 (21 строк) — https://managerplus.pl/wynagrodzenia-w-it-w-2025-r-kto-wygral-kto-stracil-co-przyniesie-2026
5. Digital 2024: Poland (19 строк) — https://datareportal.com/reports/digital-2024-poland?rq=poland
6. Digital 2026: Poland (19 строк) — https://datareportal.com/reports/digital-2026-poland
7. Dofinansowanie do samochodu elektrycznego PIRE (16 строк) — https://pire.pl/dofinansowanie-do-samochodu-elektrycznego-naszeauto/
8. Chinskie samochody w Polsce 2025 Wezwleasing (14 строк) — https://www.wezwleasing.eu/blog/chi%C5%84skie-samochody-w-polsce-2025-oferta-koszty-osi%C4%85gi-i-opinie
9. Working in IT - Polish IT Community Report 2024 (14 строк) — https://bulldogjob.com/it-report/2024/work
10. Number of electric cars in Poland exceeded 57 thousand (13 строк) — https://polandinsight.com/the-number-of-electric-cars-in-poland-has-exceeded-57-thousand-98711/

### Германия (DE) — в журналах 108 разных URL, используемых строками этой страны

1. ZSW Data Service (45 строк) — https://www.zsw-bw.de/en/media-center/data-service.html
2. Employed persons working from home - destatis (31 строк) — https://www.destatis.de/EN/Themes/Labour/Labour-Market/Quality-Employment/Dimension3/3_11_homeoffice.html
3. Streaming-Abo-Preise Deutschland (26 строк) — https://movieradar.tv/abo-preise
4. ECB Interest Rates - Central Bank of Ireland (19 строк) — https://www.centralbank.ie/statistics/interest-rates-exchange-rates/ecb-interest-rates
5. Homeoffice 2024 - destatis press release N051 (18 строк) — https://www.destatis.de/DE/Presse/Pressemitteilungen/2025/09/PD25_N051_13.html
6. Germany EVs Radial Insights (17 строк) — https://www.radialinsights.com/thought-leadership/evs-took-38-of-germany-s-new-cars-in-november-but-drove-only-4-6-of-its-car-kilometers
7. Germany Infrastructure and Technology (14 строк) — https://countrydata.com/germany/technology.html
8. Payment behaviour in Germany in 2023 (12 строк) — https://www.bundesbank.de/en/press/press-releases/payment-behaviour-in-germany-in-2023-934894
9. COVID-19 pandemic in Germany - Wikipedia (12 строк) — https://en.wikipedia.org/wiki/COVID-19_pandemic_in_Germany
10. Energiewende ist Jobmotor fuer Deutschland (10 строк) — https://energiewende-tipps.de/energiewende-ist-jobmotor-fuer-deutschland/

### Великобритания (GB) — в журналах 89 разных URL, используемых строками этой страны

1. UK Tech Salaries (ONS ASHE 2025 analysis) (40 строк) — https://careermetrics.co.uk/blog/uk-tech-salaries-2026-cyber-data-developers/
2. Electric car market statistics (27 строк) — https://www.webuyanycar.com/about-us/press-centre/ev-statistics/
3. Characteristics of homeworkers GB Sep2022-Jan2023 - ONS (22 строк) — https://backup.ons.gov.uk/wp-content/uploads/sites/3/2023/02/Characteristics-of-homeworkers-Great-Britain-September-2022-to-January-2023.pdf
4. Bank of England Bank Rate history (22 строк) — https://www.bankofengland.co.uk/boeapps/database/Bank-Rate.asp?Travel=NIxSUx&FromSeries=1&ToSeries=50&DAT=RNG&FD=13&FM=Jan&FY=2017&TD=13&TM=Jan&TY=2017&FNY=&CSVF=TT&html.x=180&html.y=34&C=5JK&Filter=N
5. United Kingdom Infrastructure and Technology (21 строк) — https://countrydata.com/united-kingdom/technology.html
6. Netflix UK Price history (18 строк) — https://mapsub.com/pricing/netflix-uk-price-history/
7. Coronavirus history of English lockdown laws - Commons Library (14 строк) — https://commonslibrary.parliament.uk/research-briefings/cbp-9068
8. iPhone price history by year (14 строк) — https://www.iphonenation.com/history/
9. Retail cashiers UK JobFacts/ONS (12 строк) — https://jobfacts.uk/jobs/retail-cashiers-and-check-out-operators/
10. One third of UK adults now use mobile contactless (11 строк) — https://www.ukfinance.org.uk/news-and-insight/press-release/one-third-uk-adults-now-use-mobile-contactless-payments

### США (US) — в журналах 126 разных URL, используемых строками этой страны

1. Electric cars in the US by the numbers (47 строк) — https://theenergycollective.com/electric-cars/
2. How Americans pay (33 строк) — https://digitaltreed.com/statistics/payments/how-americans-pay
3. Highlights of data on telework (August 2023) (28 строк) — https://www.BLS.Gov/cps/telework/highlights.htm
4. Hybrid & Remote Work Statistics (27 строк) — https://www.rewordin.com/blog/hybrid-remote-work-statistics-2026
5. Which social media platforms are most popular (22 строк) — https://www.pewresearch.org/chart/which-social-media-platforms-are-most-popular-2/
6. Fed Funds Target Range History Since 2018 (22 строк) — https://bitssecurity.com/fed-funds-target-range/
7. Work From Home Statistics by State Census ACS (17 строк) — https://remotelaws.com/statistics/work-from-home-by-state/
8. Ecommerce share of retail sales (16 строк) — https://www.atlasbig.com/economy/ecommerce-share-of-retail-sales
9. Streaming service price increases (15 строк) — https://www.cabletv.com/news/streaming-service-price-increases
10. DoorDash statistics (14 строк) — https://www.demandsage.com/doordash-statistics/

### Япония (JP) — в журналах 78 разных URL, используемых строками этой страны

1. Japan - Automotive (trade.gov) (23 строк) — https://www.trade.gov/country-commercial-guides/japan-automotive
2. Japan ecommerce METI data (21 строк) — https://ecommerceviews.com/japan-ecommerce-meti-data/
3. Japan EV Market 2026 (EVS Worldwide) (20 строк) — https://evsworldwide.com/market-intelligence/japan
4. Japan Fintech Revolution: From Cash Society to Cashless Powerhouse (20 строк) — https://japonity.com/tech/japan-fintech-revolution-cashless/
5. Local effects of NPIs in Japan (19 строк) — https://www.nature.com/articles/s41598-024-78583-0
6. Nomura Real Estate Market Trends Summer 2025 (18 строк) — https://www.nomu.com/english/report/pdf/Real_Estate_Market_Trends_2025_Summer.pdf
7. Software Developer Salaries in Japan (TokyoDev) (18 строк) — https://www.tokyodev.com/articles/software-developer-salaries-in-japan
8. Netflix price 2026 Japan (15 строк) — https://4k8ktv.jp/en/2026/12/05/netflix-price-2026/
9. Telework in Japan (Chapter 5) (13 строк) — https://www.cambridge.org/core/books/remote-work-and-labor-institutions/telework-in-japan/73F3793876486764F748945999B4ACBF
10. Half of Tokyo Companies Still Offering Remote Work (12 строк) — https://www.nippon.com/en/articles/-/18371

### Португалия (PT) — в журналах 87 разных URL, используемых строками этой страны

1. Portugal technology ITU (28 строк) — https://countrydata.com/portugal/technology.html
2. Top 10 In-Demand Skills in Portugal for 2026 | Edstellar (21 строк) — https://www.edstellar.com/blog/skills-in-demand-in-portugal
3. ECB Interest Rates - Central Bank of Ireland (19 строк) — https://www.centralbank.ie/statistics/interest-rates-exchange-rates/ecb-interest-rates
4. Digital 2024 Portugal (18 строк) — https://datareportal.com/reports/digital-2024-portugal
5. PORDATA newspapers periodicals (16 строк) — https://www.pordata.pt/en/portugal/newspapers+and+other+periodicals+editions++print+run++circulation+and+copies+sold-402
6. Digital 2025 Portugal (15 строк) — https://Datareportal.com/reports/digital-2025-portugal
7. Empregos em energia solar | Rejobs.org (15 строк) — https://rejobs.org/pt/empregos-na-energia-solar
8. Xataka Portugal four-day workweek results (12 строк) — https://www.xatakaon.com/business-and-economics/the-results-of-portugals-four-day-workweek-make-one-thing-clear-not-all-companies-can-handle-it/amp
9. Estudo de Caracterizacao e Benchmarking 2025 da APCC (press release) (11 строк) — https://www.apcontactcenters.pt/_files/ugd/43c603_98acb83a152a4e878fcb68c0f9eee280.pdf
10. ZSW Data Service (10 строк) — https://www.zsw-bw.de/en/media-center/data-service.html

### ОАЭ (AE) — в журналах 98 разных URL, используемых строками этой страны

1. UAE technology ITU (28 строк) — https://countrydata.com/united-arab-emirates/technology.html
2. Tech Hiring Trends Dubai 2025: AI & Salary Guide (24 строк) — https://blog.huntingcube.ai/tech-hiring-trends-dubai-2025-ai-cloud-fintech-talent-demand/
3. eMobility Outlook 2024: UAE Edition (19 строк) — https://www.pwc.com/m1/en/publications/emobility-outlook-2024-uae-edition.html
4. New Electric Cars Prices UAE - ArabiaWheel (17 строк) — https://uae.arabiawheel.com/new-car/electric-cars
5. Insider Offices in Dubai rents and yields 2025 (16 строк) — https://www.insider-realestate.com/en/offices
6. Saudi Arabia and the UAE: Two Different EV Markets - PTR (14 строк) — https://ptr.inc/saudi-arabia-and-the-uae-two-different-ev-markets-facing-a-difficult-year/
7. UAE Fuel Price History - Brook Drive (13 строк) — https://brook-drive.rent/uae-fuel-price-history/
8. UAE ecommerce (12 строк) — https://estasoft.com/blogs/insights/ecommerce-in-dubai-and-the-uae-2026
9. UAE social media 2024 (12 строк) — https://enumdigital.com/blog/decoding-uae-social-media-trends-insights-and-statistics-for-2024/
10. Shams Dubai buildings and capacity (DEWA figures via SOLTECH) (12 строк) — https://soltech.solutions/wiki/shams-dubai-net-metering-vs-other-emirates-2026

## 6. Журнал источников

`sources_log.csv` — слияние sources-block1..8.csv: 715 строк, колонки url,title,what_taken,block,country, точных дублей строк нет, сортировка по block и country. Уникальных URL в журнале 682.
