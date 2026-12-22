# Таксономия жизненных категорий AI World (Киев, 2019)

Цель: житель может захотеть ЛЮБУЮ реальную покупку или услугу. Здесь карта категорий и статус их поддержки.
Ключ к статусу:
- **M** — моделируется сейчас: разовая покупка со статами (`effects`), временем (`minutes`), риском (`risk`, `risk_health_loss`).
- **M+** — моделируется частично: есть записи в `catalog.toml`, но нужна механика (см. колонку «Нужно движку»).
- **-** — в каталоге нет, нужна новая механика.

Честность данных: почти все цены — оценки автора (`provenance = "placeholder"`, confidence 0.1). Единственная запись с
найденным источником: `smartphone/premium` (derived, цена запуска iPhone XS 64 ГБ в Украине 40 999 грн, epravda.com.ua, 2018-10-19;
для сверки: Galaxy S10 29 990 грн, news.samsung.com/ua, март 2019). Официальной таблицы зарплат Киева по профессиям найти не удалось.

## Механики, которых не хватает движку (сводно)

1. **Владение (`owned`) с эффектом во времени.** Сейчас `owned` лишь сохраняет предмет. Нужно: пассивные эффекты владения
   (машина даёт мобильность и настроение, диван/матрас — сон и энергию, смартфон/ноутбук — доступ к удалённой работе и навыку).
2. **Повторяющиеся платежи и подписки (`valid_days`).** Аренда, коммуналка, связь, интернет, абонементы, страховки: автосписание,
   просрочка, выселение/отключение при долге. Эффект от абонемента должен срабатывать за каждое посещение, а не при покупке.
3. **Кредит и ипотека.** Банковский кредит, рассрочка, ипотека (`apartment_buy_*`, `mortgage_downpayment`), проценты, коллекторы.
4. **Накопительные и многосерийные курсы.** Университет, курсы, брекеты, лазерная эпиляция: прогресс по сеансам, выпуск, диплом
   как условие для профессий (требования к навыку/образованию у профессии).
5. **Условные эффекты и требования.** Покупка зависит от наличия другого предмета (бензин требует машину, корм — питомца, ремонт
   телефона — телефон), от жилья, возраста, семьи.
6. **Жильё как состояние.** Аренда vs собственность, площадь, район (цены по районам Киева), переезд, ремонт по м2 (`home_repair_*_m2`).
7. **Семья и дети.** Свадьба, рождение, детсад/школа, няня, уход за пожилыми: нужны связи между жителями, дети в модели (сейчас только взрослые).
8. **Здоровье как процесс.** Болезни, очереди, госмедицина (бесплатно) против частной, страховка, хронические состояния; `risk` пока
   одно число — нужны осложнения с разной тяжестью и последствиями (инвалидность, смерть).
9. **Право и деньги.** Суд как процесс с исходом (`risk` в `lawyer_court_case` — шанс проигрыша), штрафы, налоги, пенсионные взносы, инвестиции/депозиты, инфляция вкладов.
10. **Преступность и наказания.** Взятки, мошенничество, кража, арест, залог: события с вероятностью, а не покупки.
11. **Путешествия.** Многодневные покупки с отсутствием на работе, визы/загранпаспорт как владение с `valid_days`, курс валют.
12. **Питомцы.** Питомец как сущность с потребностями; пока — покупка и корм/ветеринар по отдельности.
13. **Работа и доход.** Зарплаты по профессиям, налоги (НДФО 18 % + 1,5 % военный сбор), сезонность, бонусы, самозанятость (ФОП), потеря работы.
14. **Качество и ценовая сегментация.** Три уровня (budget/standard/premium) есть только у ключевых товаров, у остальных одна запись `standard`.

## Категории

### 1. Еда и напитки
`groceries_week`, `restaurant_meal`, `fast_food_meal`, `coffee_cafe`, `food_delivery`, `alcohol_evening`, `cigarettes_pack`,
`organic_diet_week`, `birthday_cake`, `catering_event`. Статус: **M** (эффекты energy/mood/health). Нужно: голод как потребность
(сейчас не потребность), вредные привычки и зависимость (алкоголь/курение), диеты.

### 2. Жильё и коммунальные
`rent_room_month`, `rent_1br_month`, `rent_2br_month`, `apartment_buy_1br/2br`, `mortgage_downpayment`, `utilities_month`,
`internet_home_month`, `mobile_plan_month`, `tv_streaming_month`, `home_security_alarm`, `home_insurance_year`, `garden_dacha_plot`. Статус: **M+**.
Нужно: повторяющиеся платежи, статус жилья у жителя, район, кредит/ипотека, выселение.

### 3. Дом, мебель, техника, ремонт
`furniture_set`, `sofa`, `mattress_bed`, `refrigerator`, `washing_machine`, `kitchen_appliances`, `air_conditioner_install`,
`home_repair_cosmetic_m2`, `home_repair_major_m2`, `plumber_visit`, `electrician_visit`, `cleaning_service`, `moving_service`. Статус: **M+**.
Нужно: износ и поломка (`owned` с состоянием), вызов мастера как реакция на поломку, ремонт как проект.

### 4. Транспорт
`transit_pass_month`, `taxi_ride`, `bike`, `scooter_electric`, `car_used`, `car_new`, `fuel_week`, `car_insurance_osago_year`,
`car_kasko_year`, `car_service_visit`, `parking_month`, `driving_school`, `intercity_train_ticket`, `domestic_flight`. Статус: **M+**.
Нужно: машина как владение с расходами (бензин, ОСАГО, ТО), ДТП (риск), права как требование, время в пути.

### 5. Здоровье и медицина
`gp_visit`, `specialist_consult`, `dentist_*`, `dental_implant`, `dental_braces`, `teeth_whitening`, `lab_tests`, `mri_scan`, `ultrasound`,
`medicine_pharmacy_basket`, `vitamins_supplements_month`, `hospital_stay_day`, `surgery_appendectomy`, `physiotherapy_session`,
`psychologist_session`, `sanatorium_stay_week`, `eye_exam_glasses`, `laser_eye_correction`, `health_insurance_year`, `childbirth_package`,
`ivf_cycle`, `vaccination`, `addiction_rehab_month`. Статус: **M** (health, риск осложнений). Нужно: болезни как события, очереди,
страховка как скидка, хронические состояния.

### 6. Красота и уход
`haircut`, `hair_coloring`, `manicure`, `pedicure`, `facial_cosmetologist`, `botox_filler`, `laser_hair_removal_course`, `tattoo`, `piercing`,
`hair_transplant`, `plastic_surgery_rhinoplasty/breast/liposuction/blepharoplasty`, `facelift`, `cosmetics_month`, `perfume`, `spa_day`,
`wedding_dress_suit`. Статус: **M** (appearance, mood, риск). Нужно: затухание внешности со временем, социальный эффект внешности.

### 7. Спорт и фитнес
`gym_membership_month`, `swimming_pool_month`, `yoga_classes_month`, `personal_trainer_session`, `martial_arts_month`, `sports_equipment`,
`ski_trip_day`, `marathon_race_entry`. Статус: **M+** (fitness растёт от посещений, а не от покупки абонемента). Нужно: посещения по `valid_days`, травмы.

### 8. Образование
`university_year_tuition`, `masters_degree_year`, `mba_program`, `language_course_month`, `it_course`, `tutor_hour`, `vocational_course`,
`books_purchase`, `online_course_subscription_month`, `kindergarten_month`, `private_school_year`. Статус: **M+** (skill).
Нужно: прогресс по курсу, диплом/квалификация как условие профессии, дети в школе.

### 9. Развлечения и досуг
`cinema_ticket`, `concert_ticket`, `theatre_ticket`, `museum_ticket`, `nightclub_evening`, `video_game_purchase`, `game_console`,
`hobby_supplies`, `football_stadium_ticket`, `musical_instrument`, `casino_evening`. Статус: **M** (mood, energy). Нужно: азартные игры и зависимость.

### 10. Путешествия
`vacation_turkey_week`, `vacation_egypt_week`, `vacation_europe_week`, `vacation_domestic_week`, `weekend_trip_carpathians`, `hotel_night`,
`travel_insurance_trip`, `foreign_passport`, `visa_schengen`, `emigration_relocation_abroad`. Статус: **M+**. Нужно: отпуск от работы, документы как владение, эмиграция как выход из города.

### 11. Семейные события
`wedding_ceremony`, `engagement_ring`, `honeymoon_trip`, `birthday_party`, `gift_for_loved_one`, `flowers_bouquet`, `funeral_services`,
`baby_equipment_set`, `diapers_baby_month`, `nanny_month`, `elderly_care_month`, `christening_party`, `dating_evening`. Статус: **M+**
(только стоимость и настроение). Нужно: отношения между жителями, рождение/дети, смерть родственников, наследство.

### 12. Право и финансы
`notary_service`, `lawyer_consultation`, `lawyer_court_case`, `divorce_proceedings`, `accountant_month`, `business_registration_fop`,
`consumer_loan_interest_month`, `life_insurance_year`, `pension_fund_contribution_month`, `investment_deposit_account`, `business_startup_capital`. Статус: **M+**.
Нужно: кредиты, депозиты, суды с исходом, налоги, бизнес как работа.

### 13. Питомцы
`pet_dog_purchase`, `pet_cat_purchase`, `pet_food_month`, `vet_visit`, `pet_vaccination_neutering`. Статус: **M+**. Нужно: питомец как сущность с потребностями.

### 14. Техника и гаджеты
`smartphone`, `laptop`, `desktop_pc`, `tablet`, `television`, `headphones`, `smartwatch`, `camera`, `phone_repair`, `software_subscription_month`. Статус: **M+**.
Нужно: влияние техники на работу (ноутбук для IT), износ, ремонт.

### 15. Одежда и аксессуары
`clothing_outfit`, `shoes`, `winter_coat`, `suit_business`, `jewelry_item`, `handbag_watch`. Статус: **M** (appearance, mood). Нужно: сезонность и износ.

### 16. Религия и благотворительность
`church_donation`, `church_wedding_baptism_service`, `charity_donation`, `pilgrimage_trip`. Статус: **M+** (только mood). Нужно: ценности/мотивация жителя, социальный капитал.

### 17. Преступность, штрафы, потери
`traffic_fine`, `parking_fine`, `administrative_fine`, `bribe_traffic_police`, `bribe_official_service`, `fake_medical_certificate`, `bail_deposit`,
`lost_stolen_replacement`, `fraud_victim_loss`. Статус: **M+** (стоимость и риск; `risk` здесь — шанс попасться). Нужно: преступления как действия,
полиция/суд/тюрьма, репутация, жертвы мошенников как случайное событие.

### 18. Прочее
`dating_evening`, `business_startup_capital`. Нужно: отдельные подсистемы (знакомства, бизнес).

### Профессии (`professions.toml`, 41 запись)
ИТ, инженерия, образование, медицина, транспорт, торговля, общепит, офис и финансы, право, госслужба, силовые, строительство и ремонт,
производство, охрана и уборка, красота, творчество, предпринимательство, фриланс, агро + статусы student/unemployed/pensioner. Нужно:
требования образования, карьерный рост, сезонность, налоги, больничные.
