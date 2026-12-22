# Аудит и добивка: Лиссабон, вторая волна (v2), 2026-12-12

Файлы: `cities/wages-lisbon-v2.csv`, `logs/sources-log-lisbon-v2.csv` (51 страница второй волны). V1 не тронут.

## Счётчики до → после

| Метрика | v1 | v2 |
|---|---|---|
| Строк | 174 | 174 |
| found | 110 (63,2%) | 112 (64,4%) |
| estimate | 62 | 62 |
| not_found | 2 | 0 |
| Профессий (из 160) с хотя бы одной found | 105 | 107 |
| Уникальных URL в wages | 52 | 53 |
| Строк с изменённым gross | — | 121 |

Годы данных до → после: 2018: 3→4; 2019: 96→140; 2020: 8→23; 2021: 6→0; 2022: 48→5; 2023: 2→1; 2024: 2→0; 2025: 1→0; 2026: 8→1.
Оставшиеся 2022: store_manager, transport_dispatcher, waiter, cook_chef (Hays/Indeed Lisboa, аудит подтвердил), graphic_designer (estimate). Единственная 2026 — ветеринар (см. ниже).

Переходы статусов: estimate→found 7 (auditor, industrial/electrical engineer, retail mid/senior, +2 за счёт замен Salaripedia/Hays на MP/Hays-2020 found-строки внутри групп), not_found→estimate 2 (blogger_creator, film_director), found→estimate 5 (hairdresser, cosmetologist, graphic_designer, software_developer junior/senior — честные даунгрейды, см. ниже), found→found 105, estimate→estimate 55.

Проверка скриптом: покрытие 160/160 id; пустых gross при found — 0; дублей (occupation+level+url) — 0; арифметика `value_2019` по CPI-коэффициентам из note и net по формуле — расхождений 0 (допуск 0,6 EUR).

## Главное исправление: единая нормализация 14 выплат

В Португалии base платится 14 раз в год. Единое правило v2, явно помеченное в каждой note:
- тарифная base (CCT, госсетки) → `base×14/12`;
- **ganho** (Quadros de Pessoal / DGAEP, референсный месяц октябрь: base + регулярные надбавки + сверхурочные; férias/Natal в октябре не выплачиваются) → **`ganho + base/6`** — это и была систематическая недооценка v1 примерно на base/6;
- годовые суммы (Hays/Michael Page annual) → `annual/12`, 14 выплат уже внутри;
- GEP construction **taxa** → `taxa×14/12`, помечено как верхняя аппроксимация (férias/Natal начислены и на subsídio de alimentação, завышение ~2%).

Применено:
- **28 строк Pordata sector×qualification** (welder, courier, barista, social_worker, farmer, machine_operator и др.): добавлена парная base-таблица того же сектора×квалификации 2019. Примеры: welder 998,6→1135,47; social_worker 1477,3→1687,88; quality_inspector 1733,9→1977,92.
- **24 строки DGAEP**: переведены с base-only на ganho+base/6 по тому же PDF (Quadro 5). Примеры: GP mid 3215,45→4128,25; nurse/midwife 1669,27→1976,67; учителя mid 2416,63→2537,33; police 1558,9→2120,30; soldier 908,02→1253,02; firefighter 1201,2→1789,70; judge 5752,02→6641,92; office_administrator 1080,8→1247,60. Base-значение сохранено в note (обратимо).
- **miner**: base-only 1083,2 → ganho extrativas 1459,1+1083,2/6=1639,63.
- **hairdresser/cosmetologist**: women-only ganho 840,9 (2020) без нормализации → CPP «serviços pessoais/proteção/vendas» ganho total 899,3 + оценочная base/6 = 1032,63, статус честно понижен found→estimate (base по CPP Pordata не публикует).
- **retail mid/senior**: QP 2024 estimate → Pordata comércio 2019 found: mid qualificados 969,7+797,6/6=1102,63; senior encarregados 1614,6+1329,4/6=1836,17 (proxy, conf 0,35).

Net пересчитан для всех строк по одной формуле (`assemble.py`: annual=gross2019×12, SS 11%, IRS 2019, вычет 4104 EUR/год). В note v1 было написано «max(4104, 11%)» — с фактической формулой не совпадало; в v2 note приведена к фактической.

## Главные замены источников (2022/2026 → 2019/2020)

- **Michael Page Portugal, издание ~2019** (PDF без даты; том Banking прямо говорит «para o ano 2019»; поисковая выдача датирует файлы дек. 2018–янв. 2019; в note это оговорено, conf ≤0,5): accountant 3500 (Hays 2022) → 2333,33; auditor estimate→found 2833,33; financial_analyst → 2958,33; hr_specialist 3150→1750; marketing_specialist → 2333,33; smm estimate → 1750 (2019); it_product_manager → 3791,67; devops/dba → 2916,67; network → 3041,67; cybersecurity → 2333,33; it_support 1083→1750; industrial_engineer estimate→found 2833,33; mechanical_engineer → 2500 (Engenheiro de Produto; диапазон Processos отдан industrial, чтобы не дублировать); chemical/environmental engineer estimate→found proxy 2916,67/3125; qa/ux_ui estimate переякорены на MP IT/Marketing 2019 (2100/2200 вместо Salaripedia modelled).
- **Hays Guia 2020 через Euro Dicas** (прямой PDF Hays 2019/2020 не найден — гайд распространялся по запросу): software/web developer mid 3291,67 (2022) → 3250 (2020, front-end 31–47k); junior/senior — estimate от концов диапазона (2066,67/3916,67), статус честно понижен found→estimate; data_analyst → 2708,33 (BI Analyst 30–35k); electrical_engineer estimate→found proxy 2916,67 (automação 28–42k); manufacturing_supervisor 3041,67 (MP planning-manager proxy) → 2250 (supervisor de produção 22–32k); game/electronics estimate переякорены на 2020.
- **Salaripedia modelled estimate (28 строк) — все заменены** профессионными якорями 2019/2020: paramedic 2090→1100 (сетка INEM TEPH: entry base 738,05, большинство перешедших 692,71 — Salaripedia завышала вдвое); architect 2360→1200 (ACE 2018: частный сектор base 729/мес, 11751/год + публичный Técnico Superior); optometrist 2365→1480; dentist 2875 (2022) → 2600 (2019); train_driver/conductor → 1900/1350 (CP, AE машинистов не пересматривался с 2003 до 2020); postal_worker → 1000 (CTT AE 2019, CRT grau II позиции 654,30–1067,85); translator → 1400 (CCT NORQUIFAR tradutor base 1000); cad_technician → 1300 (desenhador-projectista base 920); surveyor/urban_planner/engineering_technician/mining_engineer/economist/insurance_agent — Pordata/DGAEP якоря 2019; actor/musician/dancer/photographer/clergy/athlete/sports_coach — estimate от CPP-группы 2020 (ganho 2302,6 как верхняя граница); fisher 2025→2019 (1050); seafarer → 1400 (2019).
- **2026-строки переякорены на 2019**: taxi mid/senior 1100/1400; truck senior 1500 (ANTRAM CCTV + ajudas de custo); ship_officer 2600 (AE Porto Santo дефлирован); ATC 3500; real_estate 1600; private_tutor 950. Сомнительные строки из final_report.md: ветеринар оставлен estimate 2026 (talent.com median 19890/год; кросс-чек FVE VetSurvey 2026 median 21600, n=261; источника 2019 не найдено — CCT/конкурсы municipal vet не дали зарплат), truck senior и ship_officer исправлены как выше.
- **customer_service_rep**: MP Logistics 2020 (1691,67) → MP Secretarial 2018 found 1370,83; call_centre estimate переякорен на тот же диапазон (1083,33).
- **blogger_creator / film_director**: not_found → estimate с методом (1400 от SMM-якоря; 2500 от CPP culturais).

## Аудит found (conf < 0,6 — все групповые источники переоткрыты; + >20 остальных)

Переоткрыто и сверено по значениям: DGAEP PDF (24 строки, все base совпали), GEP construção Jul 2019 (14 строк, taxa совпали точно), Pordata ganho/base страницы секторов, MP Engineering/IT/Marketing/Banking/HR/Secretarial/Hospitality/Tax&Legal, Euro Dicas Hays 2022 и рестораны/Indeed, CCT GROQUIFAR BTE 13/2019 (группы 8=667, 9=649, 10=607 — cashier/hotel_receptionist/freight/forklift/retail junior верны), CCT NORQUIFAR BTE 18/2019 (limpeza XI=610 — cleaner верен), CCT segurança (vigilante Jul 2019 base 729,11 — security_guard верен), Carris grid 723,08–901,94 (bus_driver верен, base-only, conf 0,65→0,55), ACT BCP (nível 10 base 1352,94 — bank_clerk верен), DR SNS contrato 53/2019 (GP junior base 2746,24 верен), VidaProFit (band 631,98–842,63), Expresso/Hays 2019 (top_manager 68500 верен), Doutor Finanças/Hays 2023 (fashion_designer 17500/год верен), salário mínimo 600×14.

Находки аудита:
1. **Опечатка в URL MP Engineering в v1** (`...%C3%A3o-Engeenering.pdf` → 404); правильный `...%C3%A3-Engeenering.pdf`. Исправлено в 3 строках, 404 зафиксирован в sources-log.
2. Store_manager в v1 — на деле Hays chefe de secção 5–10 лет (25000/год), строки diretor de loja в таблице нет; помечено proxy, conf 0,5→0,45.
3. Hotel_manager — diretor de hotel 40–85k, midpoint; conf 0,45→0,4. Lawyer — blend диапазонов MP; conf 0,5→0,45.
4. Graphic_designer: CareerExplorer — modelled-агрегатор, как Salaripedia; found→estimate, 1758,33→1650.
5. SPGL teacher tables PDF переоткрыть не удалось (fetch failed, повтор не делался); junior-значения сверены с DGAEP mean, conf 0,75→0,65.
6. Waiter/cook: Indeed Lisboa base ×14/12 — нормализация в v1 была верной; conf 0,5→0,45 (агрегатор вакансий).
7. CPI-коэффициенты v1 арифметически согласованы (2019 +0,34%, 2020 −0,01%, 2022 +7,83% и т.д.); единым источником INE CPI в этой волне не перепроверялись — коэффициенты сохранены как в v1 и явно выписаны в note каждой строки с year≠2019.

## Что не удалось

- Прямой PDF Hays Portugal Salary Guide 2019/2020 не найден (распространялся компаниям по запросу); использованы пересказы Euro Dicas с диапазонами Hays 2020 и Expresso (Hays 2019 top roles).
- INE STATSLAB (медианы по CPP-группам и региону Lisboa 2019) — Excel не извлечён; Pordata ganho por profissões начинается только с 2020 и без парной base.
- GEP Quadros de Pessoal 2019 и Inquérito aos Ganhos 2019 не дают профессий мельче sector×qualification / грубых групп; Lisboa distrito ganho 1487,8 — композиционный эффект, blanket-коэффициент не применялся.
- Нет прямых 2019-данных: ветеринар (оставлен 2026 estimate), QA/UX/UI/game developer, актёр/музыкант/танцор/фотограф/clergy/спортсмен (estimate от CPP 2020), машинист/кондуктор CP (сетка 2019 не опубликована в открытом виде), ATC NAV (зарплаты не публикуются), пилот/бортпроводник TAP (только спорные/входные цифры), такси (комиссионная оплата).
- Surgeon/pediatrician/GP senior остаются estimate от SNS-шкалы assistente graduado (TR Guimarães), conf 0,3/0,5.
- MP PDF без даты на обложке: год 2019 обоснован косвенно (Banking «para o ano 2019», возраст файлов); если координатор сочтёт это слабым, строки MP можно понизить до estimate без изменения значений.
