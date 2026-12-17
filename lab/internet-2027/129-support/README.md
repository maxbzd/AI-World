# №129 · Поддержка автора в AI World

[Задание](../../../docs/internet-2027/05/129.md) · [до настройки](PROTOCOL.md) · [контракт для №131](CONTRACT.md) · [испытания и ограничения](RESULTS.md) · [Draft #128](https://github.com/maxbzd/AI-World/pull/128)

Это **эксперимент ядра**, доступный оператору остановленной локальной копии R6. Вместо внешних сайтов, настоящих подписок и email используются вымышленные каналы Patreon и Substack, календарь, внутриигровая рассылка и уже существующие кошельки жителей. У канала один автор. Ключ канала — событие открытия, не название или никнейм. Общий follow, спонсорский CreatorIncome и подписка на приложение №86 не дают платного доступа.

## Быстрая проверка без профиля

Из корня рабочей копии PR, Linux, Cargo с поддержкой Rust 2024 и Python 3. Запускать без API-ключей; выбран штатный MockMind. Все новые БД — временные. Ручные команды требуют закрыть клиент и другие процессы записи.

```bash
set -eu
L=lab/internet-2027/129-support
cargo build --locked -p aiworld-core --bin aiworld --bin aiworld-support
cargo test --locked -p aiworld-core --test support129 -- --test-threads=1
cargo test --locked -p aiworld-server --lib events_db:: -- --test-threads=1
python3 -B "$L/audit.py" "$L/pilot.jsonl" "$L/holdout.jsonl"
```

Независимое повторение эксперимента рядом с закреплённой базой (не использовать проектную БД). Для времени/RSS нужен Linux с `os.wait4`; не задавайте `PYTHONOPTIMIZE`. Красный выход или пустой файл результатов — не пройдено.

```bash
set -eu
L=lab/internet-2027/129-support
BASE=5f3e190d7498f94ad6a0635a7e2181822f46b224
T=$(mktemp -d)
git worktree add --detach "$T/base" "$BASE"
export CARGO_BUILD_JOBS=1 CARGO_INCREMENTAL=0 CARGO_PROFILE_DEV_DEBUG=0 CARGO_PROFILE_TEST_DEBUG=0
export CARGO_TARGET_DIR="$T/stock"
(cd "$T/base" && cargo build --locked -p aiworld-core --bin aiworld)
export CARGO_TARGET_DIR="$T/current"
cargo build --locked -p aiworld-core --bin aiworld --bin aiworld-support
python3 -B "$L/exercise.py" --stock "$T/stock/debug/aiworld" --bin-dir "$T/current/debug" --pilot > "$T/pilot.jsonl"
python3 -B "$L/exercise.py" --stock "$T/stock/debug/aiworld" --bin-dir "$T/current/debug" > "$T/holdout.jsonl"
python3 -B "$L/audit.py" "$T/pilot.jsonl" "$T/holdout.jsonl"
git worktree remove "$T/base"
```

В каждом мире это несколько самостоятельных процессов, а не подмена ответов CLI. `exercise.py` создаёт недельную историю в базовой версии, сверяет три копии без вмешательства и проходит весь маршрут четвёртой: открыть каналы → объявить три выпуска → оформить три уровня → отправить два письма → прожить 14 дней → повысить уровень, отменить продление, отправить третий выпуск → возврат → поддержка и отказ при нехватке средств → возврат → прожить ещё 14 дней. Кошельки сверяются отдельно от расходов обычной жизни. Аудит проверяет заявленный сценарий на JSONL и намеренно испорченных копиях. Это не измерение спонтанного спроса.

## Самостоятельное действие в режиме Бога

Пример из корня репозитория после сборки; отдельный новый мир, не личный профиль. Сначала просмотр, затем явная отправка подтверждённого запроса. Для ручного прогона возьмите ID взрослого из первой строки `pilot.jsonl`, поле `actors[0]`, или запустите пример целиком.

```bash
set -eu
L=lab/internet-2027/129-support
B=${CARGO_TARGET_DIR:-target}/debug
D=$(mktemp -d)
"$B/aiworld" new --db "$D/world.db" --residents 16 --seed 129001
"$B/aiworld" run --db "$D/world.db" --days 7 --parallel 0
export AIWORLD_SUPPORT=1
A=$(python3 -c 'import json,sys;print(json.loads(open(sys.argv[1]).readline())["actors"][0])' "$L/pilot.jsonl")
"$B/aiworld-support" --db "$D/world.db" --player "$A" > "$D/head.json"
python3 - "$D/head.json" > "$D/request.json" <<'PY'
import json,sys
s=json.load(open(sys.argv[1]))
print(json.dumps(dict(world_id=s["world_id"],actor=s["actor"],channel=None,
    request_id="demo-1",expected_revision=s["revision"],expected_minute=s["minute"],
    quote_minor=0,action=dict(kind="open",service="substack",name="Ноты",
        member_minor=101,patron_minor=304)),ensure_ascii=False))
PY
cat "$D/request.json"
"$B/aiworld-support" --db "$D/world.db" --player "$A" --execute < "$D/request.json"
"$B/aiworld-support" --db "$D/world.db"
unset AIWORLD_SUPPORT
```

Повтор того же файла с тем же участником и тем же миром возвращает исходную квитанцию, не повторяет действие. Успех процесса — не подтверждение чтения. Проверяйте `accepted`, `reason`, номера событий, кошелёк, `calendar`, `archive`, `inbox`, `membership` и `payments`. При отказе код процесса 2 и пустые ссылки на события; аборты ввода, открытия или записи — ошибка, не фиктивная квитанция. Актуальное состояние перечитывается отдельным вызовом.

## Временная сборка с №86 и №105

Только для совместного теста, не для старых пользовательских сохранений. Имена веток недостаточны — нужны точные SHA. `joint.py` читает содержимое Git, проверяет SHA восьми файлов, в новую внешнюю папку копирует исходники и подключает два модуля и их методы записи. В PR их код не включён. Дополнительное разрешение вложений есть только там.

```bash
set -eu
L=lab/internet-2027/129-support
git fetch --no-tags origin 1e15f11a5828f6fb6c096de9e5dc39e878a6a0e1 bf4ae7232d5b95d4fd15c5825f887fa0f31043e6
J=$(mktemp -d)
python3 -B "$L/joint.py" "$J/joint"
(cd "$J/joint" && CARGO_TARGET_DIR="$J/target" cargo test --locked -p aiworld-core --test joint129 joined_clock_wallet_and_withdrawal -- --test-threads=1 --nocapture)
```

## Отключение и откат

Не выставлять `AIWORLD_SUPPORT=1`, не разрешать `Access::Player` в хосте. У штатного запуска R6 нет фонового продления или нового обработчика оплат. Установить флаг недостаточно, чтобы создать событие: нужно отдельное действие через CLI. Новое ядро обязано воспроизводить уже существующие квитанции и при выключенном инструменте.

До эксперимента сделать копию закрытого сохранения, работать **только** на копии. При откате открыть исходную копию старой версией; базовый декодер не знает `support_v1`. Не удалять события точечно: это разрушит журнал и остатки. Прошлые оплаты можно отменять возвратами в новом ядре, но это не стирает историю. Полная БД, резервная копия и экспорт с БД приватны и содержат тексты и историю операций.
