# Dubai v2 — аудит и добивка (2026-12-12)

## Счётчики до/после
| | v1 | v2 |
|---|---|---|
| Строк | 174 | 178 (+4 вторые независимые строки) |
| found | 155 (89,1%) | 127 (71,3%) |
| estimate | 19 | 51 |
| not_found | 0 | 0 |
| Уникальных URL | 131 | 110 |
| Профессий (id) | 160 | 160 |
| Годы | 2026:127, 2019:34, 2018:4, 2025:3, 2024:2, 2020:1, 2017:1, 2021:1, 2016:1 | 2026:95, 2019:63, 2018:6, 2016:6, 2025:3, 2024:2, 2020:1, 2017:1, 2021:1 |

% found упал сознательно: год ближе к 2019 и честность важнее счётчика. Диапазоны гайдов даны как estimate (середина), прокси-профессии — estimate, а не found.

## Что проверено (аудит Б)
- Michael Page Middle East Salary Survey 2019 — переоткрыт целиком (все сектора). Все v1-строки Michael Page сверены с колонкой Average (SME, где есть разбивка): software/devops/data/ux/cyber/product/dba/civil/retail/store/insurance/lawyer/accountant/auditor/financial analyst/hr/marketing/smm/graphic/fashion/manufacturing supervisor/quality/transport/top manager/office admin. Значения Average подтверждены, кроме graphic_designer (v1 взял Junior Graphic Designer 12 500 для mid — исправлено на Cooper Fitch Digital Graphic Designer 16–19k, середина 17 500 estimate) и прокси (см. даунгрейды). Michael Page = TOTAL basic+housing+transport, не basic — в note каждой строки.
- Cooper Fitch 2019 по секторам: Manufacturing & Supply Chain, Digital, Sales & Marketing, Accounting & Finance, Advisory, Banking, HR, Technology, Strategy. Все диапазоны = basic+allowances, без бонуса.
- guide2dubai таблица средних по профессиям 2019 (через Lovin Dubai, 11.07.2019) — mean, total-leaning экспат-выборка, basic/allowances не разделены. Использована только где значение правдоподобно для профессионального сегмента; waiter 10 067 / cashier 9 932 / teller 11 713 отклонены как неправдоподобные для этих ролей (вместо них Gulf News/DubaiFAQs).
- DubaiFAQs таблица по годам до 2019 — диапазоны низких профессий; Gulf News 2023 ретроспектива отелей 2019 (wait staff/front desk 1 500–2 200, head chef 14 000, commis 1 700).
- Robert Half UAE 2019 (WhatsOn/Gulf News/Arabian Business): диапазоны starting salary, basic/total в статьях не разделён.
- Bayt MENA Salary Survey 2019, Hays GCC 2019, GulfTalent 2019: открытых таблиц по профессиям не нашлось (Bayt — ожидания/структура allowances; Hays 2019 — только полоса Dh12–70k и % повышений; GulfTalent — % роста). Строк из них не взято, честно зафиксировано.
- Indeed переоткрыты напрямую: GP, nurse, electrician, social worker, plasterer (+ сомнительные Dubai из final_report: train_conductor, shoemaker, judge — estimate оставлены, источника 2019 нет; social_worker, electronics_engineer, plasterer, blogger, farmer, chemical_plant_operator — см. исправления). Остальные Indeed-строки conf<0,6 целиком переоткрыть не удалось: browser.open дал 429 на пакете запросов; выборка + все гайдовые строки (>20 остальных found) проверены. Это пробел аудита, не замаскирован.
- Арифметика value_2019 скриптом по всем строкам v1 и v2: расхождений нет. Коэффициенты сверены с UAE CPI World Bank/FRED (2016 +1,62%, 2017 +1,97%, 2018 +3,07%, 2019 −1,93%, 2020 −2,08%, 2021 +0,18%): 2016×1,0307, 2017×1,0108, 2018×0,9807, 2020×1,0212, 2021×1,0194, 2024×0,9371, 2025×0,9255, 2026×0,903 — верны. Net = value_2019 (подоходного налога в ОАЭ в 2019 нет).

## Главные замены 2026 → 2019 (и ближе)
Found 2019 (точка/среднее гайда): dentist 11 062→39 123, nurse 5 117→13 852, pharmacist 4 441→18 418, primary teacher mid 7 160→11 185, secondary teacher mid 13 500→13 303, architect 6 220→15 009, journalist 9 945→16 886, photographer 3 706→11 485, police officer 12 500→12 706, hotel manager 19 500→24 447, cad technician (2018) 9 500→12 558, cook/chef 2 999→14 000 (head chef, Gulf News), web developer 4 020→20 000 (Michael Page Front End average, total package).
Estimate 2019 (середина диапазона/прокси): mechanical 10 500, electrical 11 000, chemical (process proxy) 12 500, industrial (manufacturing proxy) 12 500, environmental (HSE proxy) 14 000, electronics (electrical proxy) 11 000, qa tester (quality eng proxy) 11 000, game developer (software eng proxy) 21 500, surveyor (quantity surveyor proxy) 25 000, engineering technician (maintenance eng proxy) 11 000, waiter 1 850, hotel receptionist 1 850.
Estimate ближе к 2019 из DubaiFAQs: taxi driver 2018 (junior/mid/senior 1 000/3 000/5 000), cashier 2016 2 250, bus driver 2016 2 000, kindergarten educator 2016 5 500, domestic cleaner 2016 1 850, nanny 2016 1 850.
Вторые независимые строки (+4, все estimate 2019): accountant Cooper Fitch 12 500, store manager Cooper Fitch 13 500, retail salesperson Cooper Fitch 6 500, financial analyst Robert Half 22 500.

Важно про basic vs total: замены гайдами резко поднимают значения (nurse basic Indeed 2026 = 5 114 при переоткрытии, guide total-leaning 2019 = 13 852; web developer basic 4 020 vs total 20 000). Это разные сегменты/пакеты, в note каждой заменённой строки это разделено явно. Сравнивать v1 и v2 значения напрямую без note нельзя.

## Исправления аудита
- GP: 9 005→8 953, диапазон 4 117–19 466, junior/senior обновлены (Indeed переоткрыт, 532 зарплаты).
- Electrician: 2 316→2 174, диапазон 840–5 628 (837 зарплат).
- Plasterer: 2 102→2 043, страница UAE-wide, не Dubai (25 зарплат), conf 0,3.
- Social worker: v1 6 520 не подтвердилось; страница даёт UAE 7 460 на n=7 (Dubai 15 803 недостоверно) — значение заменено, found→estimate conf 0,25.
- Graphic designer: junior-значение для mid исправлено (см. выше).
- Blogger/farmer/chemical plant operator: страницы Indeed UAE-wide, не Dubai — география и conf поправлены в note.

## Даунгрейды found→estimate (28 всего с заменами)
Середина диапазона, а не точка: network_engineer (Cooper Fitch 13 260–16 320), cleaner (800–1 800), construction_labourer (500–1 500), small_company_director (15–40k, 2016). Прокси-профессия: insurance_agent, transport_dispatcher, quality_inspector. Нет прямого источника: pensioner_part_time. Плюс все новые estimate-замены выше и social_worker.

## Апгрейды
Estimate→found: 0. Not_found в v1 не было. Добивка шла заменой года/источника, а не повышением статуса.

## Что не удалось
- 95 строк остались 2026 (в основном Indeed basic): гайды 2019 не покрывают trades/низкие профессии (bricklayer, plumber, welder, carpenter, painter, crane/excavator/HVAC, truck/courier/forklift, barista/bartender/hairdresser, security guard, warehouse/production и т.д.), медицину кроме dentist/nurse/pharmacist (surgeon, pediatrician, paramedic, physiotherapist, psychologist, veterinarian, midwife, lab tech, radiographer, optometrist, speech therapist, GP), творческие/прочие (actor, musician, dancer, editor, translator, librarian). Для них Indeed 2026 basic с дефляцией ×0,903 честнее выдуманного прокси; basic vs total (проживание/транспорт часто сверху) в note.
- Bayt/Hays GCC/GulfTalent 2019 таблиц по профессиям в открытом доступе не нашлось; web.archive.org для них не дал таблиц в рамках волны.
- Полный переоткрытый аудит всех Indeed conf<0,6 не завершён из-за 429 browser.open; проверены гайдовые строки целиком, сомнительные Dubai и прямая выборка Indeed.

## Проверка v2 скриптом
178 строк, found 127 / estimate 51 / not_found 0, % found 71,3%, уникальных URL 110, id 160/160, пустых gross при found 0, точных дублей 0, арифметика value_2019 по коэффициентам года — расхождений 0, estimate conf>0,3 только junior/senior от концов диапазона (≤0,5, разрешено).
