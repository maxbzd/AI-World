# №143 · Отличить оплаченный заказ от полученного

[Draft #114](https://github.com/maxbzd/AI-World/pull/114) → `ai/internet-2027` ·
[Протокол](PROTOCOL.md) · [Измерения](RESULTS.md) · [Для интегратора №147](CONTRACT.md)

**Эксперимент ядра R6, по умолчанию выключен.** Вымышленный покупатель
забирает заказ сам или принимает его у курьера. Пока заказ ждёт, едет или
возвращается, предметов у покупателя нет. Пропущенная выдача не означает
доставку. Обратная дорога занимает время и после успешной выдачи. Данные
только локальные: ни заказов во внешних службах, ни настоящих адресов.

## Проверка из корня

Нужны Rust/Cargo 1.100.1, Python 3.11+, git и tar. Linux. Если в кэше
нет зависимостей из Cargo.lock, сначала `cargo fetch --locked`.
Выбрать новый каталог, **не рабочие сохранения**. Все пути в примере
принадлежат временному эксперименту.

```sh
set -eu
lab=lab/internet-2027/143-delivery
tmp=$(mktemp -d)
export AIWORLD_SOCIAL=OFF CARGO_BUILD_JOBS=1 CARGO_INCREMENTAL=0
export CARGO_PROFILE_TEST_DEBUG=0 CARGO_PROFILE_DEV_DEBUG=0
export CARGO_TARGET_DIR="$tmp/candidate"
cargo test --locked --offline -p aiworld-core --test delivery143 -- --test-threads=1 --nocapture
cargo test --locked --offline -p aiworld-server --lib events_db -- --test-threads=1
```

[Тесты](tests.rs) создают новый мир Studio, действующие фирмы, сдвигают
календарь через Sim, проверяют календарь и предметы после перезапуска.
В узких тестах вход оплаты и одна запись встречи контрольные. Это не
автономный поток заказов. [Совместный тест](joint.rs) ниже строит вход
из реальных модулей в отдельной временной копии, с экспериментальным
согласованием их контрактов. Он не меняет ни одну из исходных веток.

```sh
git fetch --no-tags origin ai/net-140-stores ai/net-141-checkout ai/net-142-payments
CARGO_TARGET_DIR="$tmp/four" python3 "$lab/joint.py" 143001 143502 143901 > "$tmp/four.jsonl"
python3 "$lab/verify.py" audit "$tmp/four.jsonl"
```

Сценарии каждой серии: самовывоз, вручение у двери, отмена до отправки
с полным возвратом, отказ и повтор, переезд между отправкой и визитом с
проверкой восстановления старого адреса. Покупатель №2, магазин №1,
вымышленный сервис №2, курьер №4 заданы явно. Временное соединение
собирает только ядро. Это не приёмка игрового интерфейса.

## Контроль и измерения

```sh
git worktree add --detach "$tmp/base" 5f3e190d7498f94ad6a0635a7e2181822f46b224
(cd "$tmp/base" && CARGO_TARGET_DIR="$tmp/original" cargo build --locked --offline -p aiworld-core --bin aiworld)
cargo build --locked --offline -p aiworld-core --bin aiworld
testbin=$(cargo test --locked --offline -p aiworld-core --test delivery143 --no-run --message-format=json |
  python3 -c 'import json,sys; print(next(o["executable"] for o in map(json.loads,sys.stdin) if o.get("target",{}).get("name")=="delivery143" and o.get("executable")))')
python3 "$lab/verify.py" trial "$tmp/original/debug/aiworld" "$tmp/candidate/debug/aiworld" "$testbin" > "$tmp/series.jsonl"
python3 "$lab/verify.py" trial "$tmp/original/debug/aiworld" "$tmp/candidate/debug/aiworld" "$testbin" 143901 143902 143903 143904 > "$tmp/fresh.jsonl"
git worktree remove "$tmp/base"
```

Пустой набор, ненулевой статус, пропущенное восстановление или отличие
штатного журнала от старого в OFF прерывают сверку. Изменчивые wall_us,
peak_kib и время хода не сравниваются побайтно. Для производительности
сравнивать одинаковые сборки, семена и размер населения, не окна UI.

## Полная сверка опубликованных измерений

Два первых вызова проверяют уже сохранённые данные и 12 намеренно
испорченных **копий**: денежная ошибка на единицу при нулевом общем
сальдо, потеря товара, неверное время повтора, подмена мира и другие.
Это проверки отчёта, а не повторный запуск игры.

```sh
python3 "$lab/report.py"
python3 "$lab/test_report.py" -v
```

Для полного повтора выполнить команды выше в чистой копии. Вместо
короткого запуска `four.jsonl` и его сверки выполнить:

```sh
cp "$lab/baseline.jsonl" "$tmp/"
CARGO_TARGET_DIR="$tmp/four" python3 "$lab/joint.py" 143001 143002 143003 143004 143501 143502 143503 143504 > "$tmp/joint.jsonl"
CARGO_TARGET_DIR="$tmp/clean" python3 "$lab/joint.py" 143901 143902 143903 143904 > "$tmp/joint-fresh.jsonl"
python3 "$lab/report.py" "$tmp"
```

Этот вариант собирает несколько целей. Можно очистить **свой** временный
каталог сборки между этапами после завершения процессов. В чистой проверке
ядра использовали те же версии библиотек, но заново собрали локальные
пакеты и повторили `cargo test` с `DELIVERY_SEED=143901`.

## Выключить или откатить

Без явного вызова хоста модуль не инициирует действий. `Access::Off` не
открывает карточки и не пишет команд. Отключение не стирает рейсы или
предметы, записанные в сохранении. Закрыть активные заказы до отключения.
Старая версия не знает новый тип события: для полного отката использовать
исходную сборку с **копией до эксперимента**, а не вырезать записи SQLite.
Не выполнять merge и не выпускать сборку по этому PR.
