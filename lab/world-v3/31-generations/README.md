# №31 · Что переходит от поколения к поколению

Изолированный эксперимент, **не изменение игры**. После смерти владельца деньги получили четверо детей, компанию один, а умение собрать заказ не получил никто автоматически. Что меняет обучение, проверяем на копиях одного и того же расчёта.

**[Результат](REPORT.md)** · [повтор на 256 новых мирах: архив и наставник](FOLLOWUP.md) · [правила ядра, дефекты и маршруты](AUDIT.md) · [первичный протокол](PLAN.md) · [замороженная методика](METHOD.md) · [числа и контрольная сумма](results.json)

## Воспроизведение

Из корня репозитория на Linux, в отдельной рабочей копии. Проверено на Python 3.12.16 (только стандартная библиотека), rustc/cargo 1.100.1, с C-компилятором для bundled SQLite. Нужен неизменённый `data/world/kyiv-2019`. Для первого запуска Cargo может потребоваться загрузка пакетов корневого Cargo.lock. При заполненном кэше можно задать `CARGO_NET_OFFLINE=true`. Ключи, сохранения и внешний ИИ не нужны.

```sh
cd lab/world-v3/31-generations
python3 -B -m unittest -v
python3 -B study.py --check
python3 -B followup.py --check
python3 -B study.py --trace 1
python3 -B study.py --trace 3
python3 -B study.py --trace 1 --case debt
python3 -B study.py --trace 1 --case remainders --replay
```

* Первая команда пересобирает зонд и проверяет 51 сценарий/инвариант на разработке. Вторая заново создаёт 128 миров плюс независимый повтор первого, выполняет все копии и сверяет **весь** объект с `results.json`; ожидается `OK 63c8f14616a4c2e5618b3adedcc96a903ac4122997d8c02df87e48a30750f50f`. Для вывода чисел вместо сверки: `python3 -B study.py --phase evaluation`. Без параметров идут только 16 стартов разработки.
* `followup.py --check` сверяет отдельную оценку на 256 новых стартах, три копии каждого и расклад минут, ожидается `OK f8dd29ec5642a09b5c0a9dce334a7c119e28ab2577fd667b32e86744651b754f`. Без `--check` или `--phase followup` это только разработочные 16 стартов.
* `--trace` выводит JSON: `core.events` с seq и точными Event, `core.before/after`, `audit`, пять `laboratory.<ветвь>.events`, решения и кошельки. Идентификатор лабораторного события читается **в пределах мира и ветви**. Варианты стресс-тестов см. `--help`, они не участвуют в оценке. С `--replay` на временных копиях Store проверяются повторная загрузка и повторная вставка: реальные файлы игры не используются. Файлы БД временные, печатать журналы всех миров не требуется.
* `engine.py` берёт пути библиотек из вывода `cargo build --locked -p aiworld-core --lib` и собирает отдельный `engine.rs` через rustc. Всё генерируемое проектом здесь лежит в локальном игнорируемом `target/`. Зонд требует именно эту версию формата и состояния пакета. Если проверка не совпала, не перезаписывать эталон: сравнить SHA, первый вход и `--trace 1001`.

Целевые проверки неизменённого ядра из корня (не весь workspace):

```sh
export CARGO_TARGET_DIR="$PWD/lab/world-v3/31-generations/target"
export CARGO_PROFILE_DEV_DEBUG=0 CARGO_INCREMENTAL=0
mkdir -p "$CARGO_TARGET_DIR"
TMPDIR="$(mktemp -d "$CARGO_TARGET_DIR/tests.XXXXXX")" \
  cargo test --locked -p aiworld-core --test engine -- --test-threads=1 --exact \
  careers_and_education_follow_their_rules \
  families_grow_children_cost_money_and_estates_pass_on \
  property_is_bought_let_earns_rent_and_is_sold_with_the_mortgage \
  stop_and_resume_equals_one_long_run
git diff --check ffea26bf1d591f755dfac710df14bd9778a676d4 HEAD
git diff --name-only ffea26bf1d591f755dfac710df14bd9778a676d4 HEAD
```

Эти четыре теста создают более крупные временные БД, чем сам эксперимент. Тестовые данные можно убрать вместе с локальным `target/` после прогона. Все изменения PR должны иметь префикс `lab/world-v3/31-generations/`.
