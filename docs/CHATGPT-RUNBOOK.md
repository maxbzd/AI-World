# Как отдать работу ChatGPT, у которого есть доступ к GitHub

Ничего прикреплять не надо: ChatGPT читает репозиторий https://github.com/maxbzd/ai-world (он публичный) и сам берёт шаблоны и правила оттуда.

## Как это устроено

1. **Один промпт на один город.** Просто вставляете промпт города целиком в **новый чат** (режим Deep Research / Agent / Work — самый «думающий», с поиском в интернете). Он сам делает все 6 задач (A–F) по этому городу и кладёт файлы в `data/world/cities/<город>/`.
2. **Идти по очереди.** Начните с **Варшавы** (пилот). Когда придёт отчёт — скиньте мне. Я проверю валидатором и подключу. Если качество устраивает, шлёте остальные города (можно в параллельных чатах — файлы лежат в разных папках и не конфликтуют).
3. Потом 4 промпта на проверку визовых правил (по группам стран).
4. **Куда он пушит.** В свою ветку `data/<город>` (создаёт от `claude/optimistic-planck-cqmlfj`), не трогая ничего вне папки города. Я потом вливаю. В промпте есть запасной вариант: если у него нет прав писать в GitHub, он отдаёт файлы для скачивания (тогда вы кладёте их в папку `data/world/cities/<город>/` — или просто присылаете мне, я положу).

**Важная честность про GitHub:** подключение ChatGPT к GitHub часто бывает только «на чтение» (Deep Research читает репозитории, но писать не умеет). Писать в репозиторий и открывать PR умеет Codex в ChatGPT. Я не могу проверить, что именно доступно в вашем аккаунте, поэтому в каждом промпте есть оба сценария: если не может запушить — отдаёт файлы, не делая вид, что запушил. Если окажется, что пушить не может: пусть исследует в Deep Research/Agent и отдаёт файлы, а вы кидаете их мне.

Порядок (рекомендую): 1) Варшава → проверка, 2) Лиссабон, Берлин, Лондон, Нью-Йорк, Сан-Франциско, Токио, Киев, 3) визы a–d.

---

## Промпт 1: Warsaw

```
You are a data researcher for an open-source life-simulation game. I need REAL, SOURCED data for one city, delivered as files in a GitHub repository.

REPOSITORY: https://github.com/maxbzd/ai-world (public). Read branch `claude/optimistic-planck-cqmlfj`.
CITY: Warsaw, Poland (folder id `warsaw`, country code PL). YEAR: 2019.

STEP 0 - READ (do not skip):
- https://raw.githubusercontent.com/maxbzd/ai-world/claude/optimistic-planck-cqmlfj/docs/CHATGPT-TASKS.md - your exact instructions. Do tasks A, B, C, D, E, F from it for THIS city. Ignore every sentence that says "attach the template file": the templates are in the repo.
- Templates (copy them, keep the same file names, column order and keys): data/world/cities/_template/ (city_core.toml, basket.csv, wages.csv, districts.csv, vehicles.csv, employers.csv, businesses.csv, names.toml).
- Validator you must satisfy: scripts/validate_city.py (read it; it states exactly what is checked).

NON-NEGOTIABLE RULES:
1. Every number has a source_url you actually opened. Never invent a URL or cite a page you did not read.
2. If you cannot find a reliable figure, leave the cell empty and say why in "note". An empty cell is correct; a guess is wrong.
3. Year 2019 (closest year if unavailable; put the year in the "year" column). Local currency, nominal, no conversions. Percentages as plain numbers.
4. confidence 0..1: 1.0 official primary source for exactly this item; 0.7 reputable aggregator for exactly this item; 0.4 indirect/other year; 0.2 rough estimate.
5. Do not change the schema. Do not touch any file outside data/world/cities/warsaw/.

WHAT TO DELIVER (all inside data/world/cities/warsaw/):
city_core.toml (task A), basket.csv (task B: all 77 `core` rows first, then as many `extra` rows as you can source), wages.csv (task C), districts.csv + vehicles.csv (task D), employers.csv + businesses.csv (task E), names.toml (task F).

HOW TO DELIVER:
- Create a branch `data/warsaw` from `claude/optimistic-planck-cqmlfj`, commit each file as soon as it is finished (one commit per file, message "data(warsaw): <file>"), push the branch. If you can, open a pull request into `claude/optimistic-planck-cqmlfj`.
- If your tools can run code: run `python3 -I scripts/validate_city.py data/world/cities/warsaw` and fix every ERROR before the final commit.
- If you CANNOT push to GitHub from here: output every finished file as a downloadable file (same file names) and tell me clearly that you could not push; do not pretend you did.
- Work through the tasks in order; if time runs out, deliver what is done and list exactly what is missing.

FINAL REPORT (in Russian, short): which files are done, how many cells are filled / empty, the 5 numbers you are least sure of, sources that contradict each other, and whether you pushed (branch name / PR link) or not.
```

## Промпт 2: Lisbon

```
You are a data researcher for an open-source life-simulation game. I need REAL, SOURCED data for one city, delivered as files in a GitHub repository.

REPOSITORY: https://github.com/maxbzd/ai-world (public). Read branch `claude/optimistic-planck-cqmlfj`.
CITY: Lisbon, Portugal (folder id `lisbon`, country code PT). YEAR: 2019.

STEP 0 - READ (do not skip):
- https://raw.githubusercontent.com/maxbzd/ai-world/claude/optimistic-planck-cqmlfj/docs/CHATGPT-TASKS.md - your exact instructions. Do tasks A, B, C, D, E, F from it for THIS city. Ignore every sentence that says "attach the template file": the templates are in the repo.
- Templates (copy them, keep the same file names, column order and keys): data/world/cities/_template/ (city_core.toml, basket.csv, wages.csv, districts.csv, vehicles.csv, employers.csv, businesses.csv, names.toml).
- Validator you must satisfy: scripts/validate_city.py (read it; it states exactly what is checked).

NON-NEGOTIABLE RULES:
1. Every number has a source_url you actually opened. Never invent a URL or cite a page you did not read.
2. If you cannot find a reliable figure, leave the cell empty and say why in "note". An empty cell is correct; a guess is wrong.
3. Year 2019 (closest year if unavailable; put the year in the "year" column). Local currency, nominal, no conversions. Percentages as plain numbers.
4. confidence 0..1: 1.0 official primary source for exactly this item; 0.7 reputable aggregator for exactly this item; 0.4 indirect/other year; 0.2 rough estimate.
5. Do not change the schema. Do not touch any file outside data/world/cities/lisbon/.

WHAT TO DELIVER (all inside data/world/cities/lisbon/):
city_core.toml (task A), basket.csv (task B: all 77 `core` rows first, then as many `extra` rows as you can source), wages.csv (task C), districts.csv + vehicles.csv (task D), employers.csv + businesses.csv (task E), names.toml (task F).

HOW TO DELIVER:
- Create a branch `data/lisbon` from `claude/optimistic-planck-cqmlfj`, commit each file as soon as it is finished (one commit per file, message "data(lisbon): <file>"), push the branch. If you can, open a pull request into `claude/optimistic-planck-cqmlfj`.
- If your tools can run code: run `python3 -I scripts/validate_city.py data/world/cities/lisbon` and fix every ERROR before the final commit.
- If you CANNOT push to GitHub from here: output every finished file as a downloadable file (same file names) and tell me clearly that you could not push; do not pretend you did.
- Work through the tasks in order; if time runs out, deliver what is done and list exactly what is missing.

FINAL REPORT (in Russian, short): which files are done, how many cells are filled / empty, the 5 numbers you are least sure of, sources that contradict each other, and whether you pushed (branch name / PR link) or not.
```

## Промпт 3: Berlin

```
You are a data researcher for an open-source life-simulation game. I need REAL, SOURCED data for one city, delivered as files in a GitHub repository.

REPOSITORY: https://github.com/maxbzd/ai-world (public). Read branch `claude/optimistic-planck-cqmlfj`.
CITY: Berlin, Germany (folder id `berlin`, country code DE). YEAR: 2019.

STEP 0 - READ (do not skip):
- https://raw.githubusercontent.com/maxbzd/ai-world/claude/optimistic-planck-cqmlfj/docs/CHATGPT-TASKS.md - your exact instructions. Do tasks A, B, C, D, E, F from it for THIS city. Ignore every sentence that says "attach the template file": the templates are in the repo.
- Templates (copy them, keep the same file names, column order and keys): data/world/cities/_template/ (city_core.toml, basket.csv, wages.csv, districts.csv, vehicles.csv, employers.csv, businesses.csv, names.toml).
- Validator you must satisfy: scripts/validate_city.py (read it; it states exactly what is checked).

NON-NEGOTIABLE RULES:
1. Every number has a source_url you actually opened. Never invent a URL or cite a page you did not read.
2. If you cannot find a reliable figure, leave the cell empty and say why in "note". An empty cell is correct; a guess is wrong.
3. Year 2019 (closest year if unavailable; put the year in the "year" column). Local currency, nominal, no conversions. Percentages as plain numbers.
4. confidence 0..1: 1.0 official primary source for exactly this item; 0.7 reputable aggregator for exactly this item; 0.4 indirect/other year; 0.2 rough estimate.
5. Do not change the schema. Do not touch any file outside data/world/cities/berlin/.

WHAT TO DELIVER (all inside data/world/cities/berlin/):
city_core.toml (task A), basket.csv (task B: all 77 `core` rows first, then as many `extra` rows as you can source), wages.csv (task C), districts.csv + vehicles.csv (task D), employers.csv + businesses.csv (task E), names.toml (task F).

HOW TO DELIVER:
- Create a branch `data/berlin` from `claude/optimistic-planck-cqmlfj`, commit each file as soon as it is finished (one commit per file, message "data(berlin): <file>"), push the branch. If you can, open a pull request into `claude/optimistic-planck-cqmlfj`.
- If your tools can run code: run `python3 -I scripts/validate_city.py data/world/cities/berlin` and fix every ERROR before the final commit.
- If you CANNOT push to GitHub from here: output every finished file as a downloadable file (same file names) and tell me clearly that you could not push; do not pretend you did.
- Work through the tasks in order; if time runs out, deliver what is done and list exactly what is missing.

FINAL REPORT (in Russian, short): which files are done, how many cells are filled / empty, the 5 numbers you are least sure of, sources that contradict each other, and whether you pushed (branch name / PR link) or not.
```

## Промпт 4: London

```
You are a data researcher for an open-source life-simulation game. I need REAL, SOURCED data for one city, delivered as files in a GitHub repository.

REPOSITORY: https://github.com/maxbzd/ai-world (public). Read branch `claude/optimistic-planck-cqmlfj`.
CITY: London, United Kingdom (folder id `london`, country code GB). YEAR: 2019.

STEP 0 - READ (do not skip):
- https://raw.githubusercontent.com/maxbzd/ai-world/claude/optimistic-planck-cqmlfj/docs/CHATGPT-TASKS.md - your exact instructions. Do tasks A, B, C, D, E, F from it for THIS city. Ignore every sentence that says "attach the template file": the templates are in the repo.
- Templates (copy them, keep the same file names, column order and keys): data/world/cities/_template/ (city_core.toml, basket.csv, wages.csv, districts.csv, vehicles.csv, employers.csv, businesses.csv, names.toml).
- Validator you must satisfy: scripts/validate_city.py (read it; it states exactly what is checked).

NON-NEGOTIABLE RULES:
1. Every number has a source_url you actually opened. Never invent a URL or cite a page you did not read.
2. If you cannot find a reliable figure, leave the cell empty and say why in "note". An empty cell is correct; a guess is wrong.
3. Year 2019 (closest year if unavailable; put the year in the "year" column). Local currency, nominal, no conversions. Percentages as plain numbers.
4. confidence 0..1: 1.0 official primary source for exactly this item; 0.7 reputable aggregator for exactly this item; 0.4 indirect/other year; 0.2 rough estimate.
5. Do not change the schema. Do not touch any file outside data/world/cities/london/.

WHAT TO DELIVER (all inside data/world/cities/london/):
city_core.toml (task A), basket.csv (task B: all 77 `core` rows first, then as many `extra` rows as you can source), wages.csv (task C), districts.csv + vehicles.csv (task D), employers.csv + businesses.csv (task E), names.toml (task F).

HOW TO DELIVER:
- Create a branch `data/london` from `claude/optimistic-planck-cqmlfj`, commit each file as soon as it is finished (one commit per file, message "data(london): <file>"), push the branch. If you can, open a pull request into `claude/optimistic-planck-cqmlfj`.
- If your tools can run code: run `python3 -I scripts/validate_city.py data/world/cities/london` and fix every ERROR before the final commit.
- If you CANNOT push to GitHub from here: output every finished file as a downloadable file (same file names) and tell me clearly that you could not push; do not pretend you did.
- Work through the tasks in order; if time runs out, deliver what is done and list exactly what is missing.

FINAL REPORT (in Russian, short): which files are done, how many cells are filled / empty, the 5 numbers you are least sure of, sources that contradict each other, and whether you pushed (branch name / PR link) or not.
```

## Промпт 5: New York City

```
You are a data researcher for an open-source life-simulation game. I need REAL, SOURCED data for one city, delivered as files in a GitHub repository.

REPOSITORY: https://github.com/maxbzd/ai-world (public). Read branch `claude/optimistic-planck-cqmlfj`.
CITY: New York City, United States (folder id `newyork`, country code US). YEAR: 2019.

STEP 0 - READ (do not skip):
- https://raw.githubusercontent.com/maxbzd/ai-world/claude/optimistic-planck-cqmlfj/docs/CHATGPT-TASKS.md - your exact instructions. Do tasks A, B, C, D, E, F from it for THIS city. Ignore every sentence that says "attach the template file": the templates are in the repo.
- Templates (copy them, keep the same file names, column order and keys): data/world/cities/_template/ (city_core.toml, basket.csv, wages.csv, districts.csv, vehicles.csv, employers.csv, businesses.csv, names.toml).
- Validator you must satisfy: scripts/validate_city.py (read it; it states exactly what is checked).

NON-NEGOTIABLE RULES:
1. Every number has a source_url you actually opened. Never invent a URL or cite a page you did not read.
2. If you cannot find a reliable figure, leave the cell empty and say why in "note". An empty cell is correct; a guess is wrong.
3. Year 2019 (closest year if unavailable; put the year in the "year" column). Local currency, nominal, no conversions. Percentages as plain numbers.
4. confidence 0..1: 1.0 official primary source for exactly this item; 0.7 reputable aggregator for exactly this item; 0.4 indirect/other year; 0.2 rough estimate.
5. Do not change the schema. Do not touch any file outside data/world/cities/newyork/.

WHAT TO DELIVER (all inside data/world/cities/newyork/):
city_core.toml (task A), basket.csv (task B: all 77 `core` rows first, then as many `extra` rows as you can source), wages.csv (task C), districts.csv + vehicles.csv (task D), employers.csv + businesses.csv (task E), names.toml (task F).

HOW TO DELIVER:
- Create a branch `data/newyork` from `claude/optimistic-planck-cqmlfj`, commit each file as soon as it is finished (one commit per file, message "data(newyork): <file>"), push the branch. If you can, open a pull request into `claude/optimistic-planck-cqmlfj`.
- If your tools can run code: run `python3 -I scripts/validate_city.py data/world/cities/newyork` and fix every ERROR before the final commit.
- If you CANNOT push to GitHub from here: output every finished file as a downloadable file (same file names) and tell me clearly that you could not push; do not pretend you did.
- Work through the tasks in order; if time runs out, deliver what is done and list exactly what is missing.

FINAL REPORT (in Russian, short): which files are done, how many cells are filled / empty, the 5 numbers you are least sure of, sources that contradict each other, and whether you pushed (branch name / PR link) or not.
```

## Промпт 6: San Francisco

```
You are a data researcher for an open-source life-simulation game. I need REAL, SOURCED data for one city, delivered as files in a GitHub repository.

REPOSITORY: https://github.com/maxbzd/ai-world (public). Read branch `claude/optimistic-planck-cqmlfj`.
CITY: San Francisco, United States (folder id `sanfrancisco`, country code US). YEAR: 2019.

STEP 0 - READ (do not skip):
- https://raw.githubusercontent.com/maxbzd/ai-world/claude/optimistic-planck-cqmlfj/docs/CHATGPT-TASKS.md - your exact instructions. Do tasks A, B, C, D, E, F from it for THIS city. Ignore every sentence that says "attach the template file": the templates are in the repo.
- Templates (copy them, keep the same file names, column order and keys): data/world/cities/_template/ (city_core.toml, basket.csv, wages.csv, districts.csv, vehicles.csv, employers.csv, businesses.csv, names.toml).
- Validator you must satisfy: scripts/validate_city.py (read it; it states exactly what is checked).

NON-NEGOTIABLE RULES:
1. Every number has a source_url you actually opened. Never invent a URL or cite a page you did not read.
2. If you cannot find a reliable figure, leave the cell empty and say why in "note". An empty cell is correct; a guess is wrong.
3. Year 2019 (closest year if unavailable; put the year in the "year" column). Local currency, nominal, no conversions. Percentages as plain numbers.
4. confidence 0..1: 1.0 official primary source for exactly this item; 0.7 reputable aggregator for exactly this item; 0.4 indirect/other year; 0.2 rough estimate.
5. Do not change the schema. Do not touch any file outside data/world/cities/sanfrancisco/.

WHAT TO DELIVER (all inside data/world/cities/sanfrancisco/):
city_core.toml (task A), basket.csv (task B: all 77 `core` rows first, then as many `extra` rows as you can source), wages.csv (task C), districts.csv + vehicles.csv (task D), employers.csv + businesses.csv (task E), names.toml (task F).

HOW TO DELIVER:
- Create a branch `data/sanfrancisco` from `claude/optimistic-planck-cqmlfj`, commit each file as soon as it is finished (one commit per file, message "data(sanfrancisco): <file>"), push the branch. If you can, open a pull request into `claude/optimistic-planck-cqmlfj`.
- If your tools can run code: run `python3 -I scripts/validate_city.py data/world/cities/sanfrancisco` and fix every ERROR before the final commit.
- If you CANNOT push to GitHub from here: output every finished file as a downloadable file (same file names) and tell me clearly that you could not push; do not pretend you did.
- Work through the tasks in order; if time runs out, deliver what is done and list exactly what is missing.

FINAL REPORT (in Russian, short): which files are done, how many cells are filled / empty, the 5 numbers you are least sure of, sources that contradict each other, and whether you pushed (branch name / PR link) or not.
```

## Промпт 7: Tokyo

```
You are a data researcher for an open-source life-simulation game. I need REAL, SOURCED data for one city, delivered as files in a GitHub repository.

REPOSITORY: https://github.com/maxbzd/ai-world (public). Read branch `claude/optimistic-planck-cqmlfj`.
CITY: Tokyo, Japan (folder id `tokyo`, country code JP). YEAR: 2019.

STEP 0 - READ (do not skip):
- https://raw.githubusercontent.com/maxbzd/ai-world/claude/optimistic-planck-cqmlfj/docs/CHATGPT-TASKS.md - your exact instructions. Do tasks A, B, C, D, E, F from it for THIS city. Ignore every sentence that says "attach the template file": the templates are in the repo.
- Templates (copy them, keep the same file names, column order and keys): data/world/cities/_template/ (city_core.toml, basket.csv, wages.csv, districts.csv, vehicles.csv, employers.csv, businesses.csv, names.toml).
- Validator you must satisfy: scripts/validate_city.py (read it; it states exactly what is checked).

NON-NEGOTIABLE RULES:
1. Every number has a source_url you actually opened. Never invent a URL or cite a page you did not read.
2. If you cannot find a reliable figure, leave the cell empty and say why in "note". An empty cell is correct; a guess is wrong.
3. Year 2019 (closest year if unavailable; put the year in the "year" column). Local currency, nominal, no conversions. Percentages as plain numbers.
4. confidence 0..1: 1.0 official primary source for exactly this item; 0.7 reputable aggregator for exactly this item; 0.4 indirect/other year; 0.2 rough estimate.
5. Do not change the schema. Do not touch any file outside data/world/cities/tokyo/.

WHAT TO DELIVER (all inside data/world/cities/tokyo/):
city_core.toml (task A), basket.csv (task B: all 77 `core` rows first, then as many `extra` rows as you can source), wages.csv (task C), districts.csv + vehicles.csv (task D), employers.csv + businesses.csv (task E), names.toml (task F).

HOW TO DELIVER:
- Create a branch `data/tokyo` from `claude/optimistic-planck-cqmlfj`, commit each file as soon as it is finished (one commit per file, message "data(tokyo): <file>"), push the branch. If you can, open a pull request into `claude/optimistic-planck-cqmlfj`.
- If your tools can run code: run `python3 -I scripts/validate_city.py data/world/cities/tokyo` and fix every ERROR before the final commit.
- If you CANNOT push to GitHub from here: output every finished file as a downloadable file (same file names) and tell me clearly that you could not push; do not pretend you did.
- Work through the tasks in order; if time runs out, deliver what is done and list exactly what is missing.

FINAL REPORT (in Russian, short): which files are done, how many cells are filled / empty, the 5 numbers you are least sure of, sources that contradict each other, and whether you pushed (branch name / PR link) or not.
```

## Промпт 8: Kyiv

```
You are a data researcher for an open-source life-simulation game. I need REAL, SOURCED data for one city, delivered as files in a GitHub repository.

REPOSITORY: https://github.com/maxbzd/ai-world (public). Read branch `claude/optimistic-planck-cqmlfj`.
CITY: Kyiv, Ukraine (folder id `kyiv`, country code UA). YEAR: 2019.

STEP 0 - READ (do not skip):
- https://raw.githubusercontent.com/maxbzd/ai-world/claude/optimistic-planck-cqmlfj/docs/CHATGPT-TASKS.md - your exact instructions. Do tasks A, B, C, D, E, F from it for THIS city. Ignore every sentence that says "attach the template file": the templates are in the repo.
- Templates (copy them, keep the same file names, column order and keys): data/world/cities/_template/ (city_core.toml, basket.csv, wages.csv, districts.csv, vehicles.csv, employers.csv, businesses.csv, names.toml).
- Validator you must satisfy: scripts/validate_city.py (read it; it states exactly what is checked).

NON-NEGOTIABLE RULES:
1. Every number has a source_url you actually opened. Never invent a URL or cite a page you did not read.
2. If you cannot find a reliable figure, leave the cell empty and say why in "note". An empty cell is correct; a guess is wrong.
3. Year 2019 (closest year if unavailable; put the year in the "year" column). Local currency, nominal, no conversions. Percentages as plain numbers.
4. confidence 0..1: 1.0 official primary source for exactly this item; 0.7 reputable aggregator for exactly this item; 0.4 indirect/other year; 0.2 rough estimate.
5. Do not change the schema. Do not touch any file outside data/world/cities/kyiv/.

WHAT TO DELIVER (all inside data/world/cities/kyiv/):
city_core.toml (task A), basket.csv (task B: all 77 `core` rows first, then as many `extra` rows as you can source), wages.csv (task C), districts.csv + vehicles.csv (task D), employers.csv + businesses.csv (task E), names.toml (task F).

HOW TO DELIVER:
- Create a branch `data/kyiv` from `claude/optimistic-planck-cqmlfj`, commit each file as soon as it is finished (one commit per file, message "data(kyiv): <file>"), push the branch. If you can, open a pull request into `claude/optimistic-planck-cqmlfj`.
- If your tools can run code: run `python3 -I scripts/validate_city.py data/world/cities/kyiv` and fix every ERROR before the final commit.
- If you CANNOT push to GitHub from here: output every finished file as a downloadable file (same file names) and tell me clearly that you could not push; do not pretend you did.
- Work through the tasks in order; if time runs out, deliver what is done and list exactly what is missing.

FINAL REPORT (in Russian, short): which files are done, how many cells are filled / empty, the 5 numbers you are least sure of, sources that contradict each other, and whether you pushed (branch name / PR link) or not.
```

## Промпт 9: визы и вид на жительство, страны назначения PL, CZ, LT, DE, NL

```
You are a researcher verifying immigration rules for an open-source life-simulation game. REPOSITORY: https://github.com/maxbzd/ai-world (public), branch `claude/optimistic-planck-cqmlfj`.

STEP 0 - READ: https://raw.githubusercontent.com/maxbzd/ai-world/claude/optimistic-planck-cqmlfj/docs/CHATGPT-TASKS.md, section "Задача G"; and the data file data/world/migration.toml (tables visa_rule, residence_path, route, country). Rules with provenance = "real" are already confirmed; the rest (provenance placeholder/derived) are unverified author memory.

YOUR JOB: for the destination countries PL, CZ, LT, DE, NL, check every visa_rule and residence_path whose provenance is not "real" against official government sources (immigration ministries, consular/embassy pages, EU/Schengen regulations), for the dates the rule covers (note COVID-19 border measures 2020-2021 and Russia-Ukraine war measures from 24 Feb 2022). Fees: give the fee in original currency in the note and the UAH conversion at the 2019 average rate you cite.

RULES: every correction needs an official source_url you actually opened. If you cannot verify a rule, mark it UNKNOWN; never guess. Do not edit data/world/migration.toml itself.

DELIVERABLE: for each destination country create `data/world/migration-review/<COUNTRY_CODE>.csv` with columns: kind(visa_rule|residence_path|route|country), key (from+to+start for visa rules, id for residence paths), field, current_value, verified_value, verdict(OK|CORRECTED|UNKNOWN|ADD), source_url, confidence, note. Add rows with verdict ADD for missing entry regimes of common nationalities (UA, PL, DE, GB, US, TR, GE, IN, BR).

DELIVERY: create a branch `data/migration-a` from `claude/optimistic-planck-cqmlfj`, one commit per country file, push it, open a PR into `claude/optimistic-planck-cqmlfj` if you can. If you cannot push, output the files as downloadable files and say so plainly. Final report in Russian: countries done, counts of OK/CORRECTED/UNKNOWN/ADD, the biggest corrections.
```

## Промпт 10: визы и вид на жительство, страны назначения GB, FR, ES, PT, IT, SE

```
You are a researcher verifying immigration rules for an open-source life-simulation game. REPOSITORY: https://github.com/maxbzd/ai-world (public), branch `claude/optimistic-planck-cqmlfj`.

STEP 0 - READ: https://raw.githubusercontent.com/maxbzd/ai-world/claude/optimistic-planck-cqmlfj/docs/CHATGPT-TASKS.md, section "Задача G"; and the data file data/world/migration.toml (tables visa_rule, residence_path, route, country). Rules with provenance = "real" are already confirmed; the rest (provenance placeholder/derived) are unverified author memory.

YOUR JOB: for the destination countries GB, FR, ES, PT, IT, SE, check every visa_rule and residence_path whose provenance is not "real" against official government sources (immigration ministries, consular/embassy pages, EU/Schengen regulations), for the dates the rule covers (note COVID-19 border measures 2020-2021 and Russia-Ukraine war measures from 24 Feb 2022). Fees: give the fee in original currency in the note and the UAH conversion at the 2019 average rate you cite.

RULES: every correction needs an official source_url you actually opened. If you cannot verify a rule, mark it UNKNOWN; never guess. Do not edit data/world/migration.toml itself.

DELIVERABLE: for each destination country create `data/world/migration-review/<COUNTRY_CODE>.csv` with columns: kind(visa_rule|residence_path|route|country), key (from+to+start for visa rules, id for residence paths), field, current_value, verified_value, verdict(OK|CORRECTED|UNKNOWN|ADD), source_url, confidence, note. Add rows with verdict ADD for missing entry regimes of common nationalities (UA, PL, DE, GB, US, TR, GE, IN, BR).

DELIVERY: create a branch `data/migration-b` from `claude/optimistic-planck-cqmlfj`, one commit per country file, push it, open a PR into `claude/optimistic-planck-cqmlfj` if you can. If you cannot push, output the files as downloadable files and say so plainly. Final report in Russian: countries done, counts of OK/CORRECTED/UNKNOWN/ADD, the biggest corrections.
```

## Промпт 11: визы и вид на жительство, страны назначения US, CA, BR, JP, CN, IN

```
You are a researcher verifying immigration rules for an open-source life-simulation game. REPOSITORY: https://github.com/maxbzd/ai-world (public), branch `claude/optimistic-planck-cqmlfj`.

STEP 0 - READ: https://raw.githubusercontent.com/maxbzd/ai-world/claude/optimistic-planck-cqmlfj/docs/CHATGPT-TASKS.md, section "Задача G"; and the data file data/world/migration.toml (tables visa_rule, residence_path, route, country). Rules with provenance = "real" are already confirmed; the rest (provenance placeholder/derived) are unverified author memory.

YOUR JOB: for the destination countries US, CA, BR, JP, CN, IN, check every visa_rule and residence_path whose provenance is not "real" against official government sources (immigration ministries, consular/embassy pages, EU/Schengen regulations), for the dates the rule covers (note COVID-19 border measures 2020-2021 and Russia-Ukraine war measures from 24 Feb 2022). Fees: give the fee in original currency in the note and the UAH conversion at the 2019 average rate you cite.

RULES: every correction needs an official source_url you actually opened. If you cannot verify a rule, mark it UNKNOWN; never guess. Do not edit data/world/migration.toml itself.

DELIVERABLE: for each destination country create `data/world/migration-review/<COUNTRY_CODE>.csv` with columns: kind(visa_rule|residence_path|route|country), key (from+to+start for visa rules, id for residence paths), field, current_value, verified_value, verdict(OK|CORRECTED|UNKNOWN|ADD), source_url, confidence, note. Add rows with verdict ADD for missing entry regimes of common nationalities (UA, PL, DE, GB, US, TR, GE, IN, BR).

DELIVERY: create a branch `data/migration-c` from `claude/optimistic-planck-cqmlfj`, one commit per country file, push it, open a PR into `claude/optimistic-planck-cqmlfj` if you can. If you cannot push, output the files as downloadable files and say so plainly. Final report in Russian: countries done, counts of OK/CORRECTED/UNKNOWN/ADD, the biggest corrections.
```

## Промпт 12: визы и вид на жительство, страны назначения TR, GE, IL, AE, EG, TH, NG, RU, BY, UA

```
You are a researcher verifying immigration rules for an open-source life-simulation game. REPOSITORY: https://github.com/maxbzd/ai-world (public), branch `claude/optimistic-planck-cqmlfj`.

STEP 0 - READ: https://raw.githubusercontent.com/maxbzd/ai-world/claude/optimistic-planck-cqmlfj/docs/CHATGPT-TASKS.md, section "Задача G"; and the data file data/world/migration.toml (tables visa_rule, residence_path, route, country). Rules with provenance = "real" are already confirmed; the rest (provenance placeholder/derived) are unverified author memory.

YOUR JOB: for the destination countries TR, GE, IL, AE, EG, TH, NG, RU, BY, UA, check every visa_rule and residence_path whose provenance is not "real" against official government sources (immigration ministries, consular/embassy pages, EU/Schengen regulations), for the dates the rule covers (note COVID-19 border measures 2020-2021 and Russia-Ukraine war measures from 24 Feb 2022). Fees: give the fee in original currency in the note and the UAH conversion at the 2019 average rate you cite.

RULES: every correction needs an official source_url you actually opened. If you cannot verify a rule, mark it UNKNOWN; never guess. Do not edit data/world/migration.toml itself.

DELIVERABLE: for each destination country create `data/world/migration-review/<COUNTRY_CODE>.csv` with columns: kind(visa_rule|residence_path|route|country), key (from+to+start for visa rules, id for residence paths), field, current_value, verified_value, verdict(OK|CORRECTED|UNKNOWN|ADD), source_url, confidence, note. Add rows with verdict ADD for missing entry regimes of common nationalities (UA, PL, DE, GB, US, TR, GE, IN, BR).

DELIVERY: create a branch `data/migration-d` from `claude/optimistic-planck-cqmlfj`, one commit per country file, push it, open a PR into `claude/optimistic-planck-cqmlfj` if you can. If you cannot push, output the files as downloadable files and say so plainly. Final report in Russian: countries done, counts of OK/CORRECTED/UNKNOWN/ADD, the biggest corrections.
```
