# Что отдать ChatGPT, а что делаю я

Коротко: **ChatGPT — для сбора реальных данных из интернета (параллельно, в нескольких чатах). Я — для кода движка, интеграции, проверки и тестов.**

## Что я выяснил про ChatGPT (июль 2026)

- В ChatGPT есть агент **ChatGPT Work** (запущен 9 июля 2026, модель GPT‑5.6): по плану, с подтверждением, ходит по сайтам, собирает таблицы/документы, умеет повторять задачи по расписанию. Сначала раскатывался на Pro/Enterprise/Edu, у вас может быть и что-то другое — смотрите, что есть в вашем тарифе: режим **Deep Research** или **Agent/Work**. ([OpenAI](https://openai.com/index/chatgpt-for-your-most-ambitious-work/), [VentureBeat](https://venturebeat.com/ai/openai-introduces-chatgpt-work-a-cloud-based-ai-agent-that-manages-tasks-across-email-slack-and-calendars/))
- Deep Research с февраля 2026 работает на модели семейства GPT‑5.2, умеет ограничивать поиск выбранными сайтами. ([Wikipedia](https://en.wikipedia.org/wiki/ChatGPT_Deep_Research))
- Слабое место всех «глубоких исследователей»: **выдуманные ссылки** — 3–13 % URL не существуют, 5–18 % не открываются ([arXiv 2604.03173](https://arxiv.org/pdf/2604.03173)); а числа по ссылкам никто системно не проверял. Поэтому: (1) просим «не знаю» вместо догадки, (2) требуем URL у каждого числа, (3) мой валидатор проверяет структуру, диапазоны, внутреннюю согласованность и (с `--urls`) что ссылки открываются, (4) выборочно сверяем числа руками.
- Файлы: в чат можно загружать до 512 МБ (таблицы ~50 МБ), до ~20 файлов за сообщение — наши шаблоны маленькие. ([Fastero](https://fastero.com/blog/chatgpt-file-upload-limits))
- Названия моделей быстро меняются; выбирайте самый «думающий» режим с веб-поиском (Deep Research / Work / Thinking), а не мгновенный.

**Вывод по разделению:**

| Задача | Кто | Почему |
|---|---|---|
| Цены, зарплаты, налоги, ставки ипотеки, районы, цены машин, работодатели, имена — по 8 городам | **ChatGPT** | нужно много веб-чтения параллельно; у меня поиск ограничен и дорог |
| Проверка визовых правил (200+ строк) | **ChatGPT** | много мелких фактов с официальных сайтов |
| Идеи сценариев жизни вокруг машин/жилья по странам | **ChatGPT** (необязательно) | мозговой штурм по странам |
| Движок: недвижимость, машины, переезды, города, сделки, баланс | **я** | код, тесты, согласованность с событийной моделью |
| Валидация присланных данных, импорт в формат игры | **я** | скрипты `scripts/validate_city.py` |
| Решения, что реально считать «правдой» при конфликте источников | **вы + я** | выборочная ручная сверка |

## Как работать

1. Откройте **отдельный новый чат на каждую задачу** (город × задача). Включите Deep Research / Agent / Work.
2. Первым сообщением вставьте блок **«ПРАВИЛА»** ниже, потом нужную задачу, и **прикрепите файл(ы) шаблона** из папки `data/world/cities/_template/` (она в репозитории; скачайте их с GitHub или возьмите из архива).
3. Результат — файлы того же формата. Сложите их в `data/world/cities/<id_города>/` (имя файла как у шаблона). Не правьте руками форматы.
4. Проверка (я могу запустить, или вы):
   ```bash
   python3 -I scripts/validate_city.py data/world/cities/warsaw --urls
   ```
   Исправляйте, пока не будет `0 errors`. Предупреждения (WARN) — на ваше усмотрение: низкая уверенность, странный разброс.
5. Скиньте мне папку (или сообщите, что положили в репозиторий) — я подключу к движку.

Города (id для папки): `kyiv`, `warsaw`, `lisbon`, `berlin`, `london`, `newyork`, `sanfrancisco`, `tokyo`. Год — **2019** (стартовая точка игры); если данных за 2019 нет — ближайший год и пометить `year`.

---

## ПРАВИЛА (вставляйте первым сообщением в каждый чат)

```
You are a data researcher for a life-simulation game set in 2019. I need REAL, SOURCED data, not plausible-sounding data.

Hard rules:
1. Every number needs a source URL that you actually opened. Never invent a URL, never cite a page you did not read. Prefer official statistics offices, central banks, tax authorities, ministries, municipal open data, Eurostat/OECD/World Bank, then reputable aggregators (Numbeo, Expatistan, Idealista, ImmoScout24, Rightmove, Zillow, SUUMO, etc.), then news.
2. Target year: 2019 (annual average or 1 Jan 2019 situation). If 2019 is unavailable, use the closest year and put that year in the "year" column; do not silently deflate or inflate.
3. If you cannot find a reliable figure, LEAVE THE CELL EMPTY and say why in "note". An empty cell is correct. A guess is wrong. Do not interpolate from other cities without saying so in "note" and setting confidence <= 0.3.
4. "confidence" is 0..1: 1.0 = official statistic or primary source for exactly this item, 0.7 = reputable aggregator for exactly this item, 0.4 = indirect/derived/other year, 0.2 = rough estimate. Be honest.
5. Money in the LOCAL currency of the city, nominal for the stated year. No conversions. No thousands separators, decimal point is ".". Percentages as plain numbers (12.5 means 12.5 %).
6. Keep the file format EXACTLY as in the attached template: same file name, same column order, same header, same keys. Do not add, rename or reorder columns/keys. Do not translate keys. Output the finished file as a downloadable file AND show a 10-line preview.
7. Work in batches if needed, but the final deliverable is ONE complete file. At the end add a short "report": how many cells filled / left empty, the 5 numbers you are least sure of, and any source that contradicts another.
8. Answer in English for data, Russian for the final report to me.
Reply "ready" and wait for my task.
```

---

## Задача A — ядро города (`city_core.toml`) · на каждый город

Прикрепить: `_template/city_core.toml`

```
Task A. City: <CITY, COUNTRY>. Year: 2019. Fill the attached city_core.toml completely for this city (set city.id to "<id>").
Sections to research and where to look:
- [city], [fx]: statistics office; fx = 2019 annual average from the central bank.
- [inflation]: CPI annual average change 2019..2023 (national if city not available).
- [labor]: median/mean gross monthly wage (city level if the statistics office publishes it, else national, say which in a "# comment" line right above the field), statutory minimum wage (monthly, gross), unemployment, working hours, minimum paid leave, retirement ages (2019 rules), median net wage.
- [tax]: 2019 personal income tax brackets on ANNUAL gross as [[upper_bound, rate_pct], ..., [0, top_rate]], employee and employer social contributions as % of gross, standard VAT, how property is taxed each year (one sentence with the rate), buyer's transfer tax/stamp duty for a typical flat.
- [housing]: owner-occupied share, typical new mortgage rate in 2019, usual term, maximum LTV and minimum down payment under 2019 rules, buyer's total transaction costs as % of price (notary, agent, registry, taxes), rent deposit (months), tenant agent fee, typical flat sizes, one-sentence rent regulation summary, whether foreigners may buy (with restrictions).
- [transport]: 95-octane price per litre (2019 average), monthly public transport pass, single ticket, taxi start and per-km, cars per 1000 inhabitants, total cost to obtain a driving licence, annual vehicle tax rule, compulsory insurance rule with a typical annual price for a mid-size car.
- [health], [education], [culture]: as described in the file.
Put the source URL(s) in each section's source_url (several separated by " | ") and a section confidence. Use "# comment" lines for notes. Return the completed city_core.toml.
```

## Задача B — корзина цен (`basket.csv`) · на каждый город · 2 захода

Прикрепить: `_template/basket.csv`. Сначала только строки `priority = core` (77), затем, если сил хватает, `extra`.

```
Task B. City: <CITY, COUNTRY>. Year: 2019. In the attached basket.csv fill the rows with priority = core first (77 rows), then, in a second pass, as many "extra" rows as you can reliably source.
For each row: keep key, unit, priority and tier exactly. Fill price_local (the typical price of a STANDARD-tier item in this city, in local currency, for the unit shown in "unit"), low_local (a clearly cheap but normal price) and high_local (a clearly expensive but normal price), year, source_url, source_name, confidence, note.
The "key" names are a game vocabulary; interpret them sensibly: e.g. groceries_week = weekly food shopping for ONE adult at standard supermarkets; rent_1br_month = monthly rent for a 1-bedroom flat in the city average (not the centre); apartment_buy_1br = purchase price of a typical 1-bedroom flat (total, not per m2); car_used = a typical used car aged ~8 years of a mass-market make; car_new = a new mass-market compact; clothing_outfit = a standard outfit in a mid-range shop; kindergarten_month / private_school_year = what a parent pays; lab_tests = a basic panel; health_insurance_year = typical private cover per year for one adult; etc. Write the interpretation you used in "note" when it is not obvious.
Prefer city-level sources (Numbeo city pages with an archived 2019 snapshot via web.archive.org, official city tariffs, rental portals, ministries). When you use an archived page, give the archive URL.
Return the completed basket.csv.
```

## Задача C — зарплаты по профессиям (`wages.csv`) · на каждый город

Прикрепить: `_template/wages.csv`

```
Task C. City: <CITY, COUNTRY>. Year: 2019. Fill the attached wages.csv: for every profession row give gross_monthly_median_local, p25_local and p75_local (gross monthly, local currency, full-time employees, 2019).
Sources: the national/city statistics office occupation or sector tables (e.g. ISCO/NACE based earnings surveys), national salary guides (Hays, Robert Half, Glassdoor/Levels.fyi for IT only if nothing official), public-sector pay scales for teacher, nurse, police_officer, military, civil_servant, doctor (use the official 2019 scale and say which grade). "entrepreneur" and "freelancer": use median income of the self-employed. If only a sector figure exists, use it and lower confidence to <= 0.4 and write the sector in "note". Return the completed wages.csv.
```

## Задача D — районы и транспорт (`districts.csv`, `vehicles.csv`) · на каждый город

Прикрепить: `_template/districts.csv`, `_template/vehicles.csv`

```
Task D. City: <CITY, COUNTRY>. Year: 2019. Two files, both with only a header row in the attachment; you create all rows.
districts.csv: 8 to 14 districts (use the official administrative districts/boroughs/wards; for very large cities such as Tokyo or New York pick the 10-14 most relevant ones and make share_of_city_pct sum to ~100 by grouping the rest into "other"). id = lowercase latin with underscores. kind = centre|inner|residential|suburb|industrial|periphery. For each: population, share of city population in %, median monthly rent of a 1-bedroom flat in local currency, median purchase price per square metre in local currency (both for 2019, from the city's rental/sales statistics or portals), and 1..5 scores for safety (official crime stats if available), public transport, green space with one-line justification in "note".
vehicles.csv: for the CAR MARKET OF THIS COUNTRY in 2019 give 5 classes (city_mini, compact, family_sedan_or_suv, premium, van_or_pickup_or_motorbike) with one model_example each and 3 rows per model: condition new, used_3y, used_8y (and optionally used_15y). price_local is the realistic transaction price; fuel_l_per_100 from the manufacturer combined cycle (0 for electric, say so in note); annual_insurance_local = typical compulsory (+ comprehensive if usual) premium for an adult driver in this city; annual_tax_local = yearly vehicle tax/registration fee for that car; service_per_year_local = routine maintenance per year. Include one electric car row set if EVs were sold in meaningful numbers (otherwise leave it out and say so).
Return both completed files.
```

## Задача E — работодатели и бизнес города (`employers.csv`, `businesses.csv`) · на каждый город

Прикрепить: `_template/employers.csv`, `_template/businesses.csv`. Дополнительно скопируйте в чат список архетипов:
`local_service food_venue retail_shop online_store software_startup consulting manufacturing real_estate education agency creative_studio other ai_lab hardware_maker biotech_lab media_company bank_fintech game_studio logistics agriculture construction hospitality clinic transport_service energy_utility wholesale_trade repair_workshop entertainment_venue fitness_club beauty_salon pharmacy telecom`

```
Task E. City: <CITY, COUNTRY>. Year: 2019.
employers.csv: the real structure of the city's economy: 25-40 rows, one per sector or major employer type (sector = NACE/ISIC-style name; employer_type = public|large_private|sme|self_employed; example_real_employer = a real, well-known employer in that sector in this city, or empty; employees_in_city; share_of_city_jobs_pct; typical_entry_wage_local = gross monthly for a new hire). Shares must sum to roughly 100.
businesses.csv: for each archetype in this list (<paste archetype list>) give the number of such businesses per 100 000 inhabitants, typical employees, typical monthly revenue and gross margin of a typical small firm of that kind, start-up cost, and one sentence on licences/registration needed to open one. Use business registers, chamber of commerce and statistics-office enterprise statistics; if an archetype does not exist as a statistical category, derive it from the nearest NACE class and say so in "note" with confidence <= 0.4.
Return both completed files.
```

## Задача F — имена (`names.toml`) · на каждый город

Прикрепить: `_template/names.toml`

```
Task F. City: <CITY, COUNTRY>. Fill names.toml: 60 most common female first names, 60 male first names and 80 surnames among people born 1960-2000 in this city's population, ordered by real frequency (use the statistics office or civil registry name statistics; cite the source in a "# source:" comment line at the top of each array). Use the spelling locals use (native script for Japanese: kanji for surnames, and for first names too; for everyone else the local alphabet incl. diacritics). Then add a [minority_<group>] block (female, male, surname arrays, 40/40/50) for the largest immigrant community in this city in 2019 (name the group in a comment). No duplicates, no invented names.
```

## Задача G — проверка миграционных правил (один раз, по странам)

Экспорт непроверенных правил (я или вы):

```bash
python3 -I scripts/export_migration_review.py /tmp/migration_review
```

Каждый файл `visa_rules_<СТРАНА>.csv`, `residence_paths_<СТРАНА>.csv` — в отдельный чат. Приложить файл, вставить:

```
Task G. The attached CSV lists immigration/visa rules into <COUNTRY> as they applied between 2019 and 2023 in a simulation. Every row carries a claim made from memory by the author; NONE is verified. For each row, check it against the official government source (immigration ministry, consular pages, EU/Schengen regulations, embassy pages) for the date range given (note COVID-19 border measures 2020-2021 and the Russia-Ukraine war measures from 24 Feb 2022).
In the last three columns write: verified_value_or_OK ("OK" if the row is right, otherwise the corrected value for the relevant column in the form column=value; if the whole rule is wrong, "REPLACE:" and a corrected row in the same column order), source_url, confidence (0..1). Fees: give the fee in the original currency in the note and also convert to UAH at the 2019 average rate you cite. If a row cannot be verified, write "UNKNOWN" - do not guess. Also add rows the table is missing for the most common nationalities (UA, PL, DE, GB, US, TR, GE, IN, BR) if the entry regime differed, marked "ADD:".
Return the completed CSV.
```

## Задача H (необязательно) — мозговой штурм сценариев жизни

```
Task H. Brainstorm for a realistic life simulator: for <COUNTRY/CITY>, list the 60 most common life situations involving (a) buying, selling, renting out or inheriting a home; (b) buying, financing, insuring, repairing, selling or losing a car; (c) moving between countries and cities (documents, deadlines, typical failures and costs). For each: trigger, the legal/administrative steps in order, typical cost (local currency, 2019), typical duration, how it commonly goes wrong, and the official source. Output as CSV with those columns. Mark anything you are not certain of.
```

---

## Что я делаю параллельно

1. Движок: имущество (несколько объектов, ипотека по стране, сдача в аренду, продажа, наследство), машины (покупка/кредит/износ/страховка/ремонт/ДТП/продажа), покупки в любом городе — уже в работе, **не зависит** от файлов выше (параметры по умолчанию, потом заменяются реальными).
2. Города как полноценные локации (жители, магазины, фирмы, имена) — читают `data/world/cities/<id>/…` после проверки валидатором.
3. Валидатор и импортёр: `scripts/validate_city.py`; импорт в формат пакета данных напишу, когда придут первые файлы (иначе гадаю в формат).
