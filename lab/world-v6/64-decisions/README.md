# №64 · Когда локальная модель полезнее правила

Отдельный стенд на базе [№49](https://github.com/maxbzd/AI-World/pull/45).
[Условия до наблюдения](PROTOCOL.md) · [результаты и ограничения](REPORT.md) ·
[Draft PR](https://github.com/maxbzd/AI-World/pull/70).

- [Сценарии](scenes.py): 60 неповторяющихся текстов, 15 однофакторных пар.
  [Выбор](moves.py) не импортирует сценарии или метки.
- [Контроллер](bench.py) пользуется **тем же** временным Rust-портом,
  той же локальной обёрткой и симулятором, что и №49. [Квитанции](ledger.py)
  проверяют, что именно сделал конкретный житель; [сводка](score.py)
  отличает действие модели от подстановки, а оба — от полезного эффекта.
- Нет подключения к Desktop или API игры. Веса и сторонние библиотеки
  Python не требуются для проверки по записям. Работа только на синтетических
  мирах, без аргумента для чужой базы и без смены провайдера.

## Короткая проверка владельца

Linux x86-64, Python 3.11+, Rust/Cargo из окружения проекта, Bash **из корня**
чистой копии ветки `ai/v6-64-decisions`. В новом окружении сначала нужен
`cargo fetch --locked` для зависимостей проекта. Остальное офлайн.
Компиляция копии в отдельную папку, настройки без LTO и без оптимизации
нужны для экономии памяти. На другом CPU результаты времени и живой модели
могут отличаться. Не включайте дополнительные режимы игры.

```bash
set -eu
D=lab/world-v6/64-decisions
L=lab/world-v5/49-mind
T=$(mktemp -d)
export CARGO_TARGET_DIR="$T/target" CARGO_BUILD_JOBS=1 CARGO_INCREMENTAL=0
export CARGO_PROFILE_RELEASE_LTO=off CARGO_PROFILE_RELEASE_CODEGEN_UNITS=64
export CARGO_PROFILE_RELEASE_OPT_LEVEL=0
python3 -B "$D/test_decisions.py"
python3 -B "$L/test_mind.py"
python3 -B "$L/build.py" "$T"
run64() { python3 -B "$D/bench.py" --engine "$T/lab49" "$@"; }
run64 --split owner --rules --out "$T/control.json"
run64 --split owner --replay "$D/owner.jsonl" --out "$T/check.json"
python3 -B "$D/score.py" "$T/check.json"
```

Ожидается `Matched requests, decisions, events and reopened states; no inference.`
Последний запуск — **не новая генерация**, а новые синтетические миры, в которых
заново проходят запросы, модельные ответы из ленты, проверка, события и повторное
открытие. Выходные файлы должны быть новыми. Для всех команд ниже оставьте
`T`, `L`, `D`, `run64` из этого сеанса.

## Проверить полный опыт без весов

```bash
python3 -B "$L/run.py" --engine "$T/lab49" --replay "$L/main.jsonl" --out "$T/old.json"
for s in pilot cards weeks; do
    run64 --split "$s" --replay "$D/$s.jsonl" --out "$T/$s.json"
    python3 -B "$D/score.py" "$T/$s.json"
done
python3 -B "$D/compare.py" "$T/cards.json" "$T/weeks.json"
```

Для опубликованных лент ожидается `"keep_cheap":true` и `"passes":false`
у G, U и K. Ответы намеренно не меняются при повторе. Чтобы увидеть
реальную структуру одного решения, включая журнал конкретного жителя:

```bash
python3 -B - "$T/weeks.json" <<'PY'
import json, sys
with open(sys.argv[1], encoding="utf-8") as f:
    data = json.load(f)
for trial in data["trials"]:
    if trial["seed"] != 64601:
        continue
    for choice in trial["choices"]:
        view = choice["view"]
        if view["id"] == 1 and view["date"] == "2019-01-05":
            print(trial["arm"], choice["reflect"], choice["event"],
                  choice["by"], choice["code"], choice["minutes"],
                  choice["benefit"], choice["delta"])
PY
```

Ожидается, что в G у событий 53 и 54 стоит `rule study`, а не G: модель
не сделала полезного выбора. В U и K там `exercise` без улучшения дефицита.

В `$T/weeks.json` каждая строка `trials` — мир и режим.
Внутри `choices` — вид до решения, индекс `call` в `calls` (если был),
`proposed`, фактический `by` и `code`, источник в игре `source`,
номера `reflect` и `event`, время, дельты и причины `benefit`.
В `view.cash` гривны, а в `delta.money` и итоговом `people[].cash` копейки.
Сессия обучения меняет предметный опыт `delta.learning`, не обязательно общий навык.
В вариантах U/K знак `-` означает обратный порядок только текста карточки.
Коды транспорта в журнале относятся к старому порту, а не к условиям №49:
`lab49-B` = G, `lab49-C` = U, `lab49-D` = K, `lab49-E` = правило,
`mock-v1` = штатный выбор. По полю `by` видно, кто выбрал шаг на самом деле.
На карточке нет события Reflected, ответ сразу направляется в Sim::act_now.
Метка `accepted` означает выбор модели до Judge, а не успешное выполнение.

`pilot.jsonl`, `cards.jsonl`, `weeks.jsonl`, `owner.jsonl` — первая строка с описанием
живого прогона и контрольной суммой, затем фактические выходы, токены,
время и отпечатки запросов. Лента не содержит миров. Время вызова в
повторе берётся из ленты; стенд не выдаёт скорость повтора за живую.
Сравнивается SHA-256 нормализованных записей (кроме времени), включая
хеши всех журналов и открытых заново состояний. Не редактируйте ленту вручную.

## Новый локальный опыт

Нужны [Qwen2.5-0.5B Instruct Q4_K_M](https://huggingface.co/Qwen/Qwen2.5-0.5B-Instruct-GGUF/tree/9217f5db79a29953eb74d5343926648285ec7e67)
и [llama.cpp b13331](https://github.com/ggml-org/llama.cpp/releases/tag/b13331)
для Ubuntu x64, заранее скачанные **вне** рабочей копии. Проверьте
лицензии и контрольные суммы до запуска. Запишите путь к каталогу
как `M` (`model.gguf` = `qwen2.5-0.5b-instruct-q4_k_m.gguf`,
`bin.tgz` = `llama-b13331-bin-ubuntu-x64.tar.gz`,
`llama-b13331/` = распакованный архив).

```bash
echo "74a4da8c9fdbcd15bd1f6d01d621410d31c6fc00986f5eb687824e7b93d7a9db  $M/model.gguf" | sha256sum -c -
echo "08fc96b1721f3ab3126757ed58be1ffee2761411e1b2e439040fad1b5098e3cf  $M/bin.tgz" | sha256sum -c -
server="$M/llama-b13331/llama-server"
echo "855b0b1c6a6e222f0ca4558bca911aac8034726f79ae6010525dc66d2b49565c  $server" | sha256sum -c -
python3 -B "$D/reproduce.py" --engine "$T/lab49" --server "$server" \
    --model "$M/model.gguf" --out "$T/diagnostic.json"
for s in pilot cards weeks owner; do
    run64 --split "$s" --server "$server" --model "$M/model.gguf" \
        --record "$T/live-$s.jsonl" --out "$T/live-$s.json"
done
```

Один локальный процесс `llama-server` на 127.0.0.1 со случайным портом и
разовым доступом, `--offline --no-webui -ngl 0 -np 1 -c 1024 -t 2 -tb 2`.
`temperature=0`, seed 49, лимит 24, без переноса префикса. Не подставляйте
непроверенные файлы. Ошибка сервера останавливает опыт; обрезанный или
неразобранный **ответ** — неуспех модели и отдельный выбор резерва.
Тесты отказов на искусственных объектах не попадают в ленты.

## Смежные проверки

При достаточной памяти полная команда проекта:
`cargo test --locked --offline --release --workspace -j1`. См. ограничение
и фактически проверенный объём в [отчёте](REPORT.md). Воспроизвести
целевой набор можно без сборки всех серверных и настольных примеров:

```bash
cargo build --locked --offline --release -p aiworld-core --bin aiworld
python3 -B "$L/baseline.py" "$T/target/release/aiworld"
cargo test --locked --offline --release -p aiworld-core \
  --test personal --test initiative_integration --test intent_planner --test studio_next \
  -- --test-threads=1
cargo test --locked --offline --release -p aiworld-core --test engine -- --test-threads=1 \
  replay_from_recorded_calls_needs_no_model replay_miss_fails_cleanly_and_leaves_the_world_untouched \
  stop_and_resume_equals_one_long_run agenda_survives_reopen_and_wakes_once_per_deadline \
  agenda_checkin_reaches_only_the_contact_and_never_transfers_cash \
  same_district_name_does_not_allow_a_conversation_across_cities \
  memory_lookup_is_private_bounded_routed_and_replayable residents_see_their_money_calendar_and_conversations
```

**Откат:** Ctrl+C завершает контроллер, временные копии и сервер закрываются.
Уберите только созданную вами папку `$T`; вернитесь в чистой копии
на `ai/v5-49-mind`. У игры нет настроек или истории, которые требуется
откатывать. Не используйте каталоги пользователя, сохранения или каталоги
провайдеров вместо `$T`. Для отдельной чистой копии с доступным коммитом основы:

```bash
git switch --detach ec59dbcbef9cd2f77fc7483f4e73b36c3d23841e
```
