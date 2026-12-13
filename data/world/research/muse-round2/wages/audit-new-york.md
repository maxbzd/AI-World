# Аудит и добивка второй волны — Нью-Йорк (2026-12-12)

## Счётчики до → после

| | v1 | v2 |
|---|---|---|
| Строк | 174 | 174 |
| found | 125 (71,8%) | **153 (87,9%)** |
| estimate | 13 | 20 |
| not_found | 36 | **1** |
| Уникальных source_url | 121 | 155 |
| Профессий (occupation_id) | 160 | 160 |

Переходы: not_found→found **28**, not_found→estimate **7**, not_found→not_found 1,
found→found 125 (значения не менялись), estimate→estimate 13 (значения не менялись).
Даунгрейдов и исправлений значений в ранее заполненных строках: **0**.
Проверка скриптом: дубли (occupation_id, level) — 0; пустой gross при found/estimate — 0;
gross при not_found — 0; арифметика `value_2019 = gross × CPI-U(2019)/CPI-U(year)` по всем
строкам v1 и v2 — расхождений нет (CPI-U annual average: 2017=245.120, 2018=251.107,
2019=255.657, 2020=258.811, 2022=292.655, 2024=313.689).

## Задача А: закрытые not_found (35 из 36)

Ключевой приём: поиск по SOC-коду (`41-2011 Cashiers BLS May 2019 oes412011`) находит профиль
BLS, поиск по названию профессии — часто нет; именно поэтому v1 оставил 36 дыр. Год определялся
по URL и заголовку «May YYYY» — выдача сильно смешивает годы, агрегаторы по умолчанию показывают
May 2025.

### Прямые значения BLS OES May 2019, метро NY-Newark-Jersey City, mean, conf 0,75 (10)
cashier $27,550/год; baker $33,930; bank_clerk (Tellers) $34,480; fitter_locksmith $52,860;
photographer $63,850; glazier $68,820; carpenter $71,040; roofer $74,180; surveyor $84,970;
economist $149,360.

### Прокси / гибридные SOC, метро May 2019, mean, conf 0,65 (5)
private_tutor — 25-3097 Tutors and Teachers/Instructors, All Other (гибрид, включает 25-3041
Tutors) $61,250; data_analyst — 15-2041 Statisticians $107,150; barista — 35-3023 Fast Food and
Counter Workers $26,970 (отдельного SOC бариста у BLS нет); agronomist — 19-1013 Soil and Plant
Scientists $86,570 (employment ~100); forester — 19-1032 $67,230 (employment ~80).

### Hourly-only профессии, FTE = hourly×2080, conf 0,6 (2)
actor $43.29/ч → $90,043/год; dancer $28.27/ч → $58,802/год. BLS годовую зарплату для них не
публикует (footnote 4); реальные часы нерегулярны, помечено в note. Так же в v1 сделан musician.

### Median вместо mean (по брифу — предпочитать median)
- **lawyer**: метро-median May 2019 **$155,020** (mean $174,720, p25 $97,850, employment 82,110),
  conf 0,65. Первичный профиль BLS даёт только mean по географии; median метро живёт только в
  downloadable XLS, который текстовым доступом не открывается (страницы метро/штата BLS открыты,
  но экстрактор вырезает таблицы; XLS-ссылка ведёт на zip). Значение взято у factanker —
  перепубликации BLS OEWS XLS; надёжность проверена: его May 2018 mean $172,020 точно совпал с
  профилем BLS 2018. Вторичность источника честно указана в note.
- machine_operator: штат NY median 2019 $38,760 (usawage, вторичный), conf 0,6.
- miner: US median 2019 $55,280 (wagedex, вторичный; NY-значения нет, employment в NY
  ничтожный), conf 0,5, country-wide помечено.
- mining_engineer: US median May 2019 $91,160, p25 $68,240, p75 $120,890 (первичный профиль
  BLS), conf 0,5, country-wide.
- fisher: US median $28,530, May 2017 — последнее обновление BLS OOH для этой профессии,
  conf 0,5, country-wide, value_2019 через CPI ×255.657/245.120.

**Методическая оговорка mean vs median:** для остальных новых строк взят первичный BLS mean по
метро, а не median из вторичных агрегаторов: (1) все 125 found-строк v1 — mean, смешивание
mean/median внутри одного города исказило бы сравнения сильнее, чем сам mean; (2) первичный
источник надёжнее перепубликации. Где median был доступен из первичного/проверенного источника
(lawyer, machine_operator, miner, mining_engineer, fisher) — взят median. В каждой строке note
честно пишет «mean, not median» или «median». Если координатор решит переводить весь город на
median — нужен доступ к XLS-файлам BLS (oesm19ma.zip), текстовым fetch они не берутся.

### Suppressed в метро NY → соседнее метро, conf 0,6 (2)
plasterer: метро NY suppressed (footnote 8, employment 1,360) → Boston-Cambridge-Nashua mean
$69,530; crane_operator: метро NY suppressed (employment 1,420) → Buffalo-Cheektowaga-Niagara
Falls mean $79,130. География «НЕ Нью-Йорк» явно в note; национальные mean ($49,710 / $60,530)
приведены там же для контекста. Это самые слабые found-строки v2 после country-wide.

### Другой год + CPI, conf 0,65 (4)
editor — May 2018 метро $84,180 (профиль 2019 поиском не всплыл: 2018/2020/2021/2022 есть);
engineering_technician — May 2018 $61,480; power_plant_operator — May 2018 $88,580;
chemical_plant_operator — May 2020 $74,120. value_2019 пересчитан по CPI-U, метод в note.

### Estimate conf 0,3 (7), method в note каждой строки
- general_practitioner senior: метро mean $198,780 × capped p75/median (208,000/205,590) —
  нижняя граница, т.к. p75 у BLS обрезан footnote 5.
- insulation_worker: метро mean May 2022 $69,340, дефляция CPI 2022→2019.
- livestock_worker: штат NY median May 2024 $40,750 (payscaleindex), дефляция CPI 2024→2019.
- blogger_creator: прокси Writers and Authors метро $92,780; распределение доходов креаторов
  иное, поэтому estimate, а не found.
- game_developer: Dice NYC tech average 2019 $102,359 (отдельного SOC нет).
- soldier: E-5 (>6 лет) basic pay $3,001.50/мес + BAH NYC $3,366/мес = $6,367.50/мес;
  без BAS; BAH не облагается налогом — net-формула завышает налог, помечено.
- notary: Indeed 2018, штат NY average $53,972, CPI 2018→2019.

### Остался not_found (1)
**pensioner_part_time** — не профессия BLS, SOC нет, сеток NYC payroll/профсоюзов для
«пенсионер на подработке» не существует. Честный not_found вместо выдуманной цифры.

### Estimate v1 (13) — оставлены без изменений
junior/senior для general_practitioner, primary/secondary_school_teacher, software_developer,
taxi_driver, truck_driver, retail_salesperson (метро mean × национальное p25/p75 к median,
conf 0,5). Прямых сеток DOE/NYPD/FDNY/Robert Half, которые дали бы честный апгрейд до found,
во второй волне не нашлось; метод v1 прозрачен и помечен, поэтому строки не трогали.

## Задача Б: аудит found

- Found с confidence <0,6 в v1: **нет** (0,75 — 96 строк, 0,65 — 26, 0,6 — 3).
- Сомнительных строк New York в списке «30 самых сомнительных» final_report.md: **нет**.
- Все 3 строки conf 0,6 переоткрыты поиском по профилям BLS May 2019, значения совпали точно:
  air_traffic_controller (штат NY mean $131,200), tailor_seamstress (штат $38,960, метро
  suppressed), musician (метро $44.84/ч).
- Две строки 2018 года перепроверены: veterinarian $122,280 и electrical_engineer $112,190 —
  значения верны, профили May 2019 поиском не всплывают (только 2018/2017 и агрегаторы 2025),
  оставлены как 2018+CPI.
- **21 «остальная» found-строка** перепроверена по профилям BLS May 2019, метро mean совпал с v1
  точно во всех случаях: police_officer $83,040; firefighter $81,470; accountant $102,090;
  waiter $35,970; plumber $75,410; truck_driver $54,500; security_guard $36,560; cleaner $37,140;
  journalist $89,670; electrician $82,640; civil_engineer $106,430; architect $105,670;
  primary_school_teacher $83,990; pharmacist $121,900; software_developer $122,230 (гибридный
  SOC 15-1256); dentist $170,640; nurse $93,280; cook_chef $33,680; secondary_school_teacher
  $90,050; hairdresser $36,130; surgeon $239,950 (гибридный SOC 29-1248).
- Не подтверждены и не опровергнуты (профиль 2019 поиском не всплыл, выдача — агрегаторы 2025 и
  страница метро без таблиц): retail_salesperson, sales_manager. Значения v1 оставлены; оснований
  для даунгрейда нет — метод и источник у них те же, что у 21 подтверждённой строки.
- Ошибок не найдено, исправлений и даунгрейдов — 0. Арифметика value_2019 проверена скриптом
  по всем строкам (см. выше), net для новых/изменённых строк пересчитан по формуле assemble.py
  (федеральные bracket'ы после $12,200 + штат NY после $8,000 + NYC bracket'ы после $3,000 +
  FICA 7,65% с потолком Social Security $132,900) от value_2019.

## Ограничения второй волны (честно)

- Значения в основном сняты из поисковых сниппетов профилей BLS (страницы индексируются с
  таблицами), а не открытием каждой страницы: прямое открытие страниц метро/штата BLS даёт текст
  без таблиц, XLS — zip. В sources-log это помечено («snippet» / «page opened»).
- Одно прямое открытие профиля plasterer упало с 429; значение взято из сниппета того же профиля.
- NYC payroll/DOE/NYPD/FDNY сетки и Robert Half Salary Guide 2019 для добивки не понадобились:
  все закрываемые профессии нашлись в BLS OES; для estimate-строк они апгрейда не давали.
- Самые слабые места v2, если координатор захочет ужесточить: plasterer/crane_operator
  (чужое метро), miner/mining_engineer/fisher (country-wide), lawyer (вторичный источник),
  insulation_worker/livestock_worker (дефляция CPI через 3–5 лет).
