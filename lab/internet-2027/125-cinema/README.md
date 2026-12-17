# Кинотеатры в AI World · эксперимент №125

[Draft PR #122](https://github.com/maxbzd/AI-World/pull/122) → `ai/internet-2027`.
[До настройки](PROTOCOL.md) · [Интерфейс для №131](CONTRACT.md) · [Измерения](RESULTS.md)

Это работа **ядра** R6. `aiworld-cinema` открывает SQLite-**копию остановленного мира**.
Команды владельца меняют обычный журнал, доступный слот досуга, кошельки
и выручку опубликованного фильма. По умолчанию вход выключен.
YouTube, Netflix и «Кинотеатр автора» — игровые витрины. Никакой передачи
аудио, видео, запросов внешним площадкам, API-ключей и реальных платежей.
Нет кнопки в Desktop, плеера или неявного управления жителями.

## С чистого каталога

Нужны Linux, Rust с edition 2024 и зависимостями Cargo.lock, python3 ≥3.10,
Node с поддержкой ESM для .js. Запускать из корня полученной ревизии. Не
использовать каталоги с настоящими мирами. Не запускать Python с `-O`.
Проверить доступность базового commit и двух зависимостей в локальном Git;
в shallow clone недостающие SHA предварительно получить с origin.

```bash
set -eu
L=lab/internet-2027/125-cinema
BASE=5f3e190d7498f94ad6a0635a7e2181822f46b224
OUR=$(git rev-parse HEAD)
root=$(pwd)
tmp=$(mktemp -d)
export CARGO_BUILD_JOBS=1 CARGO_PROFILE_DEV_DEBUG=0 CARGO_PROFILE_TEST_DEBUG=0 CARGO_INCREMENTAL=0
git worktree add --detach "$tmp/base" "$BASE"
git worktree add --detach "$tmp/cinema" "$OUR"
for side in base cinema; do
  cp "$L/driver.rs" "$tmp/$side/core/examples/cinema125driver.rs"
  (cd "$tmp/$side"; export CARGO_TARGET_DIR="$tmp/$side-target"
   cargo build --locked -p aiworld-core --example cinema125driver)
done
cd "$tmp/cinema"
export CARGO_TARGET_DIR="$tmp/cinema-target"
cargo build --locked -p aiworld-core --bin aiworld-cinema
cargo test --locked -p aiworld-core --test cinema125 -- --test-threads=1
cargo test --locked -p aiworld-server --lib events_db::tests
old="$tmp/base-target/debug/examples/cinema125driver"
new="$tmp/cinema-target/debug/examples/cinema125driver"
cinema="$tmp/cinema-target/debug/aiworld-cinema"
CINEMA_125_CAPTURE="$tmp/catalog.json" python3 "$L/owner.py" "$old" "$new" "$cinema" \
    125001 125002 125011 125012 125013 125014 125015 125016 > "$tmp/owner.jsonl"
python3 "$L/audit.py" < "$tmp/owner.jsonl"
python3 -B "$L/controls.py" "$old" "$new" "$cinema" < "$tmp/owner.jsonl" > "$tmp/controls.jsonl"
cp "$tmp/owner.jsonl" "$tmp/routes.jsonl"
python3 -B "$L/report.py" "$tmp"
```

Драйвер один для обеих сборок: два автора через судью `CreateWork`,
естественные восемь месяцев до публикации, дальше только чтение или
ход штатного движка. Сами кинооперации выполняются отдельными процессами
поставляемой CLI; сценарий создаёт одноразовые файлы. Контрольное
сохранение не открывается на запись новой версией. Дополнительная
проверка controls.py сопоставляет исходное ядро и OFF после тех же
остановок на тех же минутах, что у зрителя, а не только одним ходом.
Если экономить место
общей целью Cargo, между рабочими копиями обязательно чистить **свой**
`aiworld-core` и ранее собранный бинарник держать отдельно.

## Один выпуск вручную

Следующие команды используют переменные из блока выше. Нужен только
один новый файл. Имена ролей — вымышленные персонажи этого мира.
Автор берётся по опубликованной работе, а не по подписи на витрине.

```bash
db="$tmp/one.db"
"$new" create "$db" 125001 > "$tmp/people.json"
actor=$(python3 -c 'import json,sys; print(next(x["id"] for x in json.load(sys.stdin)["people"] if x["films"]))' < "$tmp/people.json")
export AIWORLD_CINEMA=1
"$cinema" --db "$db" catalog
"$cinema" --db "$db" --god "$actor" desk > "$tmp/desk.json"
python3 - "$tmp/desk.json" > "$tmp/release.json" <<'PY'
import json, sys
g = json.load(open(sys.argv[1]))['god']
c = g['catalog']
r = dict(world_id=c['world_id'], actor=g['actor'], expected_revision=c['revision'],
         expected_minute=c['now'], request_id='my-premiere-1',
         action=dict(kind='release',work_id=g['works'][0][0],minutes=30,
                     chapter=dict(series_id=None,series_title='Река',season=1,episode=1),
                     service='youtube',window=dict(premiere=c['now'],
                     until=c['now']+5*1440,price_minor=125)))
print(json.dumps(r,ensure_ascii=False))
PY
cat "$tmp/release.json"
# Вмешательство владельца: опубликованная работа появится на витрине на пять суток.
"$cinema" --db "$db" --god "$actor" send < "$tmp/release.json"
"$cinema" --db "$db" --god "$actor" send < "$tmp/release.json" # replayed:true
"$cinema" --db "$db" catalog
unset AIWORLD_CINEMA
```

## Отдельная временная стыковка, без слияния

```bash
cd "$root"
git worktree add --detach "$tmp/together" "$OUR"
cd "$tmp/together"
python3 "$L/mount.py" --temporary-detached-copy
export CARGO_TARGET_DIR="$tmp/together-target"
CINEMA_125_PUBLIC_CATALOG="$tmp/with-library.json" \
  cargo test --locked -p aiworld-core --test joint125 --test library105 --test cinema125 -- --test-threads=1
node --test lab/world-v7-social/84-formats/*.test.mjs
node "$L/joint.mjs" "$tmp/with-library.json"
node "$L/joint.mjs" "$tmp/catalog.json"
```

Сценарий монтажа требует **чистую** отсоединённую копию; переносит лишь
перечисленные модули, тесты и раздельные вставки в общие файлы, при
пересечении строк останавливается. Не предназначен для основной ветки.
Код №84 использует свой контрольный заменитель хоста, не общую базу аккаунтов.
Код №105 сочетается с №125 в одном временном движке и SQLite.

## Отключение

Убрать `AIWORLD_CINEMA`: все три команды CLI откажут. Никакого
автоматического перехода в кино у MockMind нет. Изменённый движок всё равно
обязан воспроизводить уже записанные билеты, отметки и защиту от второго
дохода. Для возврата на старый бинарник взять **нетронутую копию до первого
cinema_v1**. Старый загрузчик не обязан читать новый тип события.
Не вырезать строки SQLite и не перекладывать события между мирами.
