# Лондон (GBP) — вторая волна: аудит и добивка, 2026-12-12

## Счётчики до → после

| Показатель | v1 | v2 |
|---|---|---|
| Строк данных | 208 | 219 |
| found | 146 (70,2%) | 154 (70,3%) |
| estimate | 57 | 64 |
| not_found | 5 | 1 |
| Уникальных непустых URL | 14 | 20 |
| occupation_id | 160 | 160 |

% found почти не вырос сознательно: добавлено 11 вторых строк (часть — честные estimate), а 6 прокси/секторных found понижены до estimate. Главное изменение волны — не счётчик, а география и качество: см. ниже.

## Главное: UK-wide → Лондон (127 строк)

В v1 155 строк опирались на UK-медианы ONS ASHE 2019 (fig11, provisional). Во второй волне скачана официальная **ONS ASHE 2019 Table 15.7a (region × 4-digit SOC, 2019 revised)**, лист Full-Time, блок London (2 601 тыс. jobs, медиана всех профессий £39 013/год против UK £30 378).

- **110 строк** получили London median по своему SOC;
- **17 строк** — London mean (медиана подавлена ONS из-за CV>20%; в note помечено «mean, not median»);
- **28 строк** остались UK: London-значение подавлено/disclosive полностью; обновлены до revised UK median, в note честно «country-wide, not London», conf found снижена до 0,6.

Итого **127 UK-wide значений заменено на лондонские**. Примеры сдвига (год, £): solicitors 42 494 → **72 909**; programmers 43 188 → **51 131**; police 41 277 → **43 573**; fire service 38 137; primary teachers 35 683 → **40 100**; secondary 39 404 → **44 203**; medical practitioners 72 019 → **65 956** (Лондон ниже UK); chief executives 97 467 → **111 164**; LGV drivers 30 521 → **32 595**; kitchen assistants 16 717 → **19 501**. Перцентили p25/p75 заполнены из London-блока там, где ONS их не подавил (в Лондоне перцентили в основном подавлены — опубликованы лишь у 91 SOC).

## Апгрейды estimate → found (6)

Прямой SOC в Лондоне или прямой лондонский источник:
- hotel_receptionist — SOC 4216 Receptionists, London median £21 715;
- courier — SOC 9211 Postal/mail/couriers, £32 168 (conf 0,65: группа шире курьеров);
- train_conductor — SOC 6215 Rail travel assistants, £38 902 (conf 0,65);
- cosmetologist — SOC 6222 Beauticians, £22 331 (в v1 был прокси hairdressing managers);
- real_estate_agent — SOC 3544 Estate agents, London mean £40 565 (медиана подавлена);
- interior_designer — Hays Consultants Salary Survey 2019 (Building), London midweight £39 500.

## Даунгрейды found → estimate (6, conf 0,3, method в note)

Аудит показал: значение не той профессии / секторное среднее:
- accountant, financial_analyst, software_developer (Robert Walters 2019) — это средние по сектору London accounting&finance £79k / banking AVP-Associate £59k / IT £85k, не профессия (у financial analyst прямая ступень Analyst £43k);
- industrial_engineer (Liberty Games) — industrial designer, другая профессия;
- marketing_specialist (Liberty) — brand manager, прокси;
- dancer (Liberty) — choreographer, прокси.

## not_found 5 → 1

- truck_driver junior/senior → estimate: UK p25/p75 SOC 8211 (£25 478/£35 638), масштабированы отношением London/UK median 32 595/30 521 → £27 209 / £38 060;
- taxi_driver junior → estimate: UK p25 SOC 8214 £16 296 × London/UK mean 30 594/23 112 → £21 571;
- pensioner_part_time → estimate (conf 0,25): ASHE Table 15 London part-time, медиана всех профессий £11 287/год, прокси в note;
- **taxi_driver senior остался not_found**: p75 подавлен и в London, и в UK; надёжного senior-сплита (TfL/LTDA) не нашлось, блоговые цифры £30–39,6k противоречивы — не использованы.

## Новые вторые строки (11)

Found (Лондон, 2019): architect £45 000 (Hays, 5 yrs PQE), surveyor £45 000 (Hays, newly qualified QS), civil_engineer £41 250 (Hays, structural), cad_technician £41 500 (Hays/CIBSE), environmental_engineer £55 000 (Hays/CIBSE sustainability consultant, conf 0,5), transport_dispatcher £31 000 (Michael Page, transport planner London & SE), nanny_childcare £34 717 (Nannytax 2019/20, live-out London, 50 ч/нед), florist £26 643 (Liberty floral designer, UK mean).
Estimate: construction_foreman £49 000 (Hays project manager — ступень выше), warehouse_worker £28 000 (Michael Page warehouse supervisor — ступень выше), it_product_manager £57 500 (Cogs London PM range £45–70k, середина диапазона).

## Исправления значений

- nurse (2-я строка): Band 6 £32 525 + inner London HCAS 20% = **£39 030** (в v1 лондонская надбавка отсутствовала);
- police_officer (2-я строка): constable top point £40 128 + London Weighting £2 505 = **£42 633**, источник заменён на PRRB Fifth Report 2019 (London Allowance 1/2/3 не добавлены — размер надёжно не подтверждён);
- game_developer estimate: UK-прокси programmers заменён на London games sector mean **£51 000** (Skillsearch 2019);
- все ASHE-строки: provisional UK-медианы v1 сверены с revised; расхождения найдены у 145 из 155 (в основном <£150, максимум £3 334) — в v2 стоят revised/London значения.

## Аудит: что переоткрыто

- **Все 31 found conf<0,6**: Morgan McKinley ×9 — все значения совпали точно (UK commercial averages, в note честно); Robert Walters ×4 — значения верны, но 3 секторных понижены (выше); FMB trades ×8 — совпали точно (UK mean 2018, ×1,018); Liberty Games ×9 — совпали, 3 прокси понижены; truck HGV London £31 110 подтверждён.
- **Сомнительные из final_report.md**: строк London в списке 30 нет.
- **Минимум 20 остальных found**: все 155 ASHE-значений v1 сверены скриптом с UK-блоком Table 15.7a revised (см. расхождения выше); вручную переоткрыты NHS GP (combined median £90 500, contractor £111 200, salaried £56 400 — подтверждены), judge £140 289, DfE Inner London scales £30 480–41 483 / upper до £49 571.
- **Арифметика value_2019 скриптом**: аномалий в v1 нет (2019: =gross; 2018: ×1,018 CPI). В v2 value_2019 и net пересчитаны скриптом для всех строк по формуле UK 2019 (tax 20% £12 500–50 000, 40% выше; NI 12% £8 632–50 000, 2% выше; /12).

## Что не удалось

- taxi_driver senior — см. выше, единственный оставшийся not_found.
- Reed Salary Guide 2019 (London PDF) не найден — только актуальные выпуски и пересказы; закрыто Hays/Michael Page/Cogs.
- Notary (London 2019): зарплатных данных нет (Faculty Office публикует число нотариусов и turnover bands); строка осталась estimate по SOC 2419 London median £94 138.
- Soldier mid: надёжно только стартовые £20 000; строка осталась estimate.
- 28 SOC подавлены ONS в Лондоне полностью (в т.ч. bricklayer, welder, painter, plasterer, crane operator, musician, farmer, miner) — остались UK-медианы с честной пометкой; FMB-строки trades дают второй UK-источник.
- London Fire Brigade: median hourly firefighter £16,79 (Mar 2019) найден, но годовая экстраполяция — estimate; главная строка закрыта ASHE London median £38 137, вторую строку не добавляли.

## Проверка v2 скриптом

219 строк; found 154 / estimate 64 / not_found 1; % found 70,3; уникальных URL 20; все 160 occupation_id на месте; found с пустым gross = 0; точных дублей (id+level+значение+URL) нет; estimate conf ≤0,3 (junior/senior из шкал ≤0,5 — 10 строк GP/учителя/software/retail).
