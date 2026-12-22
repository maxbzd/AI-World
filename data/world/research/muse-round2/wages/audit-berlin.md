# Берлин, волна 2 — аудит и добивка (2026-12-12)

Файлы: `cities/wages-berlin-v2.csv` (v1 не тронут), `logs/sources-log-berlin-v2.csv`.
Валюта EUR, город Berlin во всех строках.

## Счётчики до → после (проверено скриптом)

| Метрика | v1 | v2 |
|---|---|---|
| Строк | 174 | 174 |
| found | 129 (74,1%) | 132 (75,9%) |
| estimate | 33 | 33 |
| not_found | 12 | 9 |
| Уникальных source_url | 47 | 45 |
| Покрытие occupations_160 | 160/160 | 160/160 |
| Дубли (occupation_id+level) | — | 0 |
| found с пустым gross | 0 | 0 |
| Расхождения арифметики value_2019 | 0 | 0 |

Распределение по годам (year):

| Год | v1 | v2 |
|---|---|---|
| 2018 | 1 | 21 |
| 2019 | 28 | 72 |
| 2020 | 0 | 11 |
| 2025 | 138 | 65 |
| 2026 | 7 | 5 |

**75 строк переведены с 2025/2026 на источники 2018–2020.** Доля строк 2018–2020: 29/174 (16,7%) → 104/174 (59,8%).
Переходы статусов: estimate→found 11, not_found→estimate 3, found→estimate 8 (даунгрейды аудита, см. ниже), остальные без изменения статуса (но 60+ из них получили источник 2018–2020 вместо 2025).

Конверсия value_2019 (метод в note каждой строки): 2018 ×1,014 (CPI 2019 +1,4%); 2019 = gross; 2020 /1,005 (CPI 2020 +0,5%); 2025 и 2026 /1,225 (Destatis CPI 2019=99,5 → 2025=121,9; для 2026 инфляция неизвестна — slight overestimate, помечено в v1-note). Net пересчитан для всех строк от value_2019 по формуле Германии из source_plan.md (Lohnsteuer класс I, тариф §32a 2019, Soli 5,5% от налога, соцвзносы работника 20,625% с потолками 2019, без церкви); формула сохранена в note.

## Аудит v1: что переоткрыто

Found с confidence <0,6 в v1 — 118 из 129, но они сконцентрированы в двух таблицах-источниках, поэтому аудит сделан по источникам целиком + точечные проверки, а не построчно 118 раз:

1. **Lohnhelden** (Entgeltatlas 2025, таблица 99 профессий) переоткрыт целиком. ~35 значений v1 совпали точно: pharmacist 5404 (4443–6376), architect 4950, bank_clerk 5980, bus_driver 3733, electrician 3935, lawyer 7922, notary 7505, psychologist 5336, veterinarian 5205, midwife 4846, paramedic 4447, data_analyst 5924, bricklayer 3894, roofer 3783, crane_operator 4157, flight_attendant 2977, hairdresser 2236, cook 3018, office_administrator 4022, insurance_agent 5534, postal_worker 3180, surveyor 4309, welder 3843, carpenter 3355, real_estate_agent 4624, software_developer 6301 (5034–7723), mechanical_engineer 7084, construction_foreman 5962, store_manager 6209, train_driver 4251 и др.
2. **CVBooster** (Destatis Verdiensterhebung Apr 2025, 227 профессий) переоткрыт: surgeon 9881, airline_pilot 10102, air_traffic_controller 12904, pediatrician 8423, dentist 6000, accountant 4333, social_worker 4615, graphic_designer 4000 — все совпали с v1 точно.
3. **Арифметика value_2019 v1** проверена скриптом по всем 174 строкам: расхождений нет.
4. **16 сомнительных Berlin из final_report.md** — все 16 заменены источниками 2018–2020 (см. апгрейды): qa_tester и database_administrator остались estimate 2025 (прямого источника 2018–2020 нет), остальные 14 получили 2018–2020.
5. Минимум 20 остальных found — перекрыто пунктами 1–2 (~45 значений).

### Главные находки аудита

- **Дефляция CPI искажает 2019.** Зарплаты 2019→2025 росли быстрее цен, особенно низкие: Altenpfleger Berlin (BA Entgeltatlas) 3024 в 2019; рост к 2025 ~+49% при CPI +22,5%. Деление 2025-значений на 1,225 систематически завышает value_2019 для низких профессий и занижает разрыв. Поэтому замена годом 2018–2020 важнее, чем сохранение «точной» медианы 2025.
- **Прокси-маппинги v1** (значение реальное, профессия соседняя): qa_tester = Fachinformatiker AE, network_engineer = IT-Berater/SAP, excavator_operator = crane_operator, nanny = Kinderpfleger, ux_ui_designer = Mediengestalter, medical_lab_technician = Chemielaborant, optometrist = Augenoptiker, it_support = Fachinformatiker SI, web_developer = Fachinformatiker AE. В v2 большинство заменено прямыми источниками 2018–2020; оставшиеся прокси (ux_ui_designer, optometrist, it_support_specialist) явно помечены в note.
- **Страна вместо Берлина** в большинстве v1-строк (Entgeltatlas/Destatis country-wide) — в v2 помечено в note каждой заменённой строки; Berlin-специфичны только тарифы Besoldung, Bau-Mindestlohn Berlin и Altenpflege-контекст.
- Расхождения между источниками 2025 (не ошибки v1, разные группы): bank_clerk 5980 (Lohnhelden) vs Bankkaufmann 5219 (CVBooster/Destatis); architect 4950 vs 4500; pharmacist 5404 vs 5234; psychologist 5336 vs 5207. Оставлены как есть там, где не заменены годом.

## Апгрейды (11 estimate→found, 3 not_found→estimate)

estimate→found, все с годом 2018–2020:
- software_developer junior/senior — StepStone 2019, опыт <2 / >10 лет (2018, mean)
- network_engineer — Gehalt.de Netzwerkadministrator, медиана 2020, с квартилями
- environmental_engineer — Gehalt.de Umweltingenieur 2019
- cosmetologist — Gehalt.de Handwerk Kosmetiker 2019
- retail_salesperson junior — Gehalt.de Ausbildungsberufe Verkäufer 2019 (entry-сегмент)
- truck_driver junior — Gehalt.de Ausbildungsberufe Berufskraftfahrer 2019 (entry)
- production_worker — Gehalt.de Produktionshelfer 2020, с квартилями
- power_plant_operator — Destatis 2019, Energieversorgung Fachkräfte (mean, отрасль)
- food_processing_operator — Destatis 2019, Nahrungsmittel Fachkräfte (mean, отрасль)
- top_manager — StepStone 2019, руководители >100 подчинённых (2018, mean)

not_found→estimate:
- private_tutor — Nachhilfe 2019: 15 €/час (середина 10–20) × 173,33 ч = 2600, conf 0,25; доход от гонораров, не зарплата
- game_developer — медиана Gehalt.de 48 145/год, цитируется в 2021, год данных неясен → estimate 2020, conf 0,25
- blogger_creator — KSK 2019 Schriftsteller/Publizisten mean 18 900/год, conf 0,25; прибыль самозанятых, не зарплата

## Даунгрейды (8 found→estimate)

- seafarer, ship_officer, agronomist, courier — found conf 0,35 на одиночных агрегаторах 2026 (Indeed/jobvector/StepStone), в волне 2 не перепроверены → estimate conf 0,3, пометка AUDIT v2 в note.
- actor, musician — заменены на KSK 2019 (mean доход самозанятых артистов: darstellende 14 400/год, Musiker 12 300/год) → estimate conf 0,3. Это прибыль, не gross-зарплата; наёмные актёры/музыканты зарабатывают больше — значение сознательно «типичный самозанятый», помечено в note.
- cleaner, painter_decorator — заменены на Branchenmindestlohn 2019 Berlin/West+Berlin (10,56 и 13,30 €/час × 173,33) → estimate conf 0,3: тарифный минимум, не медиана, нижняя граница. Год 2019 куплен ценой концепции — помечено в note. Аналогично construction_labourer (остался estimate, Bau ML1 Berlin 12,20 €/час).

Estimate с conf >0,3 (8 строк: GP junior/senior, учителя primary/secondary junior/senior, truck_driver senior, retail_salesperson senior) — junior/senior из квартилей/тарифных ступеней, conf 0,45–0,5, допустимо по брифу (≤0,5).

## Главные замены 2025→2018–2020 (60+ строк found→found)

- **StepStone Gehaltsreport 2019** (данные окт. 2017–окт. 2018, mean annual incl. bonuses, year=2018): software_developer mid, devops_sysadmin, it_product_manager, mechanical/electrical/chemical/industrial/electronics engineer, engineering_technician, machine_operator, construction_foreman, lawyer, financial_analyst, hr_specialist, insurance_agent, office_administrator, small_company_director.
- **Gehalt.de пресс-релизы 2019** (медианы annual/12): surgeon и pediatrician (Facharzt все специальности), physiotherapist, web_developer, architect, bricklayer, electrician, carpenter, roofer, auto_mechanic, waiter, cook_chef, hairdresser, hotel_receptionist, baker, butcher, call_centre_operator, auditor, smm_specialist, editor, graphic_designer.
- **Gehalt.de 2020** (медианы, данные ≤12 мес., year=2020, квартили где опубликованы): pharmacist, midwife, medical_lab_technician, warehouse_worker, logistics_dispatcher, cashier, marketing_specialist, journalist, social_worker.
- **Destatis 2019** (Vierteljährliche Verdiensterhebung, mean monthly, отрасль × Leistungsgruppe 3): nurse (Krankenhäuser 3502), truck_driver mid, bus_driver, retail_salesperson mid, gardener.
- **TVöD 2019** (тарифы с 01.04.2019; Берлин в 2019 был TV-L, VKA как прокси, помечено): paramedic P8/4, kindergarten_educator S8a/4, nanny_childcare S3/4, librarian E9b/4.
- **Gehalt.de Trendberufe** (данные 09.12.2019): data_analyst (Data Scientist как прокси).

Осталось 65 строк 2025 и 5 строк 2026 — в основном профессии без опубликованных медиан 2018–2020 (dentist, psychologist, veterinarian, pilot, ATC, civil_engineer, bank_clerk, notary, accountant, store_manager и т.д.); их значения аудитом подтверждены по таблицам 2025, дефляция CPI помечена в note.

## Что не удалось

- **BA Entgeltatlas/Entgeltstatistik 2019 по профессиям** — главный желаемый источник недоступен: страница Einzelausgaben statistik.arbeitsagentur.de не отдаёт прямых ссылок на Excel в тексте, поиск прямого URL не дал, скачивание через exec запрещено правилами. Точечно добыт только Altenpfleger Berlin 2019 (3024) через bpa и групповые медианы 2018 через Bundestag Drucksache 19/13028.
- **Destatis Verdienststrukturerhebung 2018** — профессии только ISCO-08 1 знак, слишком грубо для 160 профессий; не использована.
- **Hays Gehaltsstudie 2019** — прямого PDF с таблицами не нашлось.
- **StepStone 2019, вторая половина PDF** (Marketing-детали, Personal, Consulting, Finanzen, Einkauf/Logistik) — повторное открытие дало 429 upstream; использованы только прочитанные разделы.
- **WSI Vergütungstabellen 2019** — отраслевые PDF не извлекаются из текста страницы.
- **TV-N Berlin 2019 (BVG)** — абсолютных значений EG за 2019 нет, только прирост.
- **not_found осталось 9**: mining_engineer, taxi_driver senior, tailor_seamstress, shoemaker_repairer, fashion_designer, professional_athlete, sewing_machine_operator, printing_operator, pensioner_part_time. Прямых источников 2018–2020 по ним не найдено; выдумывать не стал.
- **estimate 2025 без замены**: qa_tester, database_administrator, excavator_operator, glazier, insulation_worker, hotel_manager, sports_coach, fisher, miner — прямых медиан 2018–2020 не опубликовано.
- Berlin-специфичных медиан 2019 по профессиям почти нет: большинство замен country-wide (помечено), StepStone Berlin даёт только агрегаты по полям (IT Berlin 55 975/год, Ingenieure Berlin 59 926/год — использованы как контекст, не как значения профессий).
