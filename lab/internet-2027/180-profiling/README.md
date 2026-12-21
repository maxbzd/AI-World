# №180 · Реальные игровые сутки и цена подготовки решений

Никакого внешнего ИИ, платёжного сервиса или второго журнала. R6 с MockMind,
киевским пакетом и вымышленными жителями. Для владельца — CLI
`AIWORLD_PROFILE180=1 aiworld run --db ... --months 1 --mind mock --parallel 5`.
Не используйте профиль игрока для бенчмарка. Переменная должна быть задана
на момент открытия Sim; без неё движок оставляет старый путь. Режим не
сохраняется в SQLite, откат: закрыть и открыть без этой переменной.
В смешанном пуле окно целиком сохраняется, пока хотя бы один провайдер не
объявил, что спекуляция для него всегда невозможна. Никакие настоящие
решения, платежи, сообщения, сортировки или посты не пропускаются.

## Чистый повтор на Linux
Исходные условия, пины и критерии — PROTOCOL.md. Используйте две чистые
копии, одну на указанном базовом SHA и одну на проверяемом SHA. Путь для
сборок и экспериментов отдельный, диск не заполнять. Одинаковый toolchain и
профиль обоих бинарников. Ниже от корня кандидата, переменные — абсолютные пути:
```sh
export CARGO_TARGET_DIR="$TMPDIR/net180-build" CARGO_PROFILE_DEV_DEBUG=0 CARGO_PROFILE_TEST_DEBUG=0
export CARGO_BUILD_JOBS=1 CARGO_INCREMENTAL=0 RUST_TEST_THREADS=1
# В чистой базе: cargo build --locked -p aiworld-core --bin aiworld
# Сохранить БАЗОВЫЙ бинарник отдельно, его полный хеш записать в отчёт.
: "${STOCK:?absolute path to stock binary}" "${SCRATCH:?existing disposable directory}"
L=lab/internet-2027/180-profiling
cargo build --locked -p aiworld-core --bin aiworld --example profiling180
cargo test --locked -p aiworld-core --lib --test profiling180
(cd "$L" && python -m unittest -v test_campaign test_summary)
CAND="$CARGO_TARGET_DIR/debug/aiworld"; BENCH="$CARGO_TARGET_DIR/debug/examples/profiling180"
for spec in 150:180152 500:180502 1000:181002; do
  n=${spec%:*}; s=${spec#*:}
  for m in month daily; do
    python "$L/campaign.py" --stock "$STOCK" --candidate "$CAND" --bench "$BENCH" \
      --scratch "$SCRATCH" --people "$n" --seed "$s" --mode "$m" > "$SCRATCH/$m-$s.json" || exit 1
  done
done
python "$L/summarize.py" --holdout "$SCRATCH"/month-18*.json "$SCRATCH"/daily-18*.json
python "$L/crash.py" --stock "$STOCK" --bench "$BENCH" --scratch "$SCRATCH"
```
Для `--mode old,restart,repeat,constrained` передавать один режим за вызов; на
150 можно задать `--short-days 7`. Перезапуск делит отрезок на два процесса.
`crash.py` дополнительно посылает SIGKILL только своему процессу, читает реальный
зафиксированный день и докручивает остаток. Проверка ограниченного хоста:
одна доступная CPU, 384 МиБ **виртуального** адресного пространства (не RSS);
это не отдельный физический слабый ПК. Холодный старт — новый процесс и
восстановление мира, без очистки системного дискового кэша.

`month` — календарный месяц штатного CLI одним вызовом; `daily` —
31 настоящий суточный шаг в одном Sim, с отдельными транзакциями, сбором
p50/p95 по 31 суткам и полным совпадением SHA-256. Это разные расписания:
нельзя суммировать производительность разных процессов или объявлять
месяц подменённым коротким экстраполированным тестом. Телеметрия опциональна:
`AIWORLD_PROFILE180_TIMINGS=1` для единственного JSON в stderr после успешного
CLI-хода. Время журнала включает сериализацию и запись с индексами, время
расчётов — штатную выплату зарплаты, не все финансовые действия в мире.
Отдельно: 32 реальных запроса истории жителей через Store::events_of после хода,
не внешняя поисковая система. Верхняя RSS включает процесс и аллокатор,
размеры SQLite — после закрытия. Диапазоны вложены (например, payday пишет
в журнал), складывать их времена как отдельные доли месяца нельзя.

## Временный стык, не слияние
```sh
git fetch origin 78bc06c9cbba4262da5779f2cea009d3ed2d3746 12c5fc548ab88b8597c20aae3fb4c2d23908d6be 250baa6dfe6281b90267d5b0e2422ade726ba0bd
python "$L/joint.py" stage "$PWD" "$SCRATCH/joint180"
(cd "$SCRATCH/joint180" && CARGO_TARGET_DIR="$SCRATCH/joint-target" cargo test --locked -p aiworld-core --test nearby --test profiling180 && CARGO_TARGET_DIR="$SCRATCH/joint-target" cargo build --locked -p aiworld-core --bin aiworld)
python "$L/joint.py" check "$SCRATCH/joint180" "$STOCK" "$SCRATCH/joint-target/debug/aiworld"
```
Берётся лишь B-отбор ближайших №72 и настоящий читатель SQLite №99; это не
совместная приёмка всего Desktop, не принятие января и не №191.

## Проверка полноты отчётов

`summarize.py` принимает календарный месяц только с тремя оригинальными
плечами stock/OFF/ON и конечной минутой 44 640. В режиме `daily` требуются
ровно 31 измеренный игровой день в том же процессе; номер, минута и границы
этапа проверяются по каждой строке. Короткий диагностический запуск не
является полным daily holdout. Для режимов восстановления проверяются также
их собственные начальные минуты и согласованность повторного открытия.
Позитивный тест и десять отрицательных сценариев читают опубликованный
`evidence/scale-150-500.json`: убирают stock, подставляют псевдомесяц из
одного дня с исходным хешем, переставляют шаги, смещают часы и искажают
p95. Ни один тест не изменяет первичные экспериментальные данные.
