# Контроль до/после по отдельным источникам №195, №196, №201

**Не одно и то же приложение.** Базовый Desktop собран без трёх исправлений. №195 проверялся отдельно через фактические modules view.js/api.js при управляемых HTTP-ответах; №196 — через реальный god-confirmation.js и отдельно его Rust/SQLite тесты (см. ниже). №201 — набор инструкций по объединению, не готовый бинарник, поэтому хеш коммита одной инструкции не маркирует продуктовую сборку автоматически.

**Настоящий №201:** `joint_sources.py` извлекает из двух закреплённых Git-версий все отличия app/core/server, применяет точный integration.patch для этих директорий, проверяет Git blob-постобразы его частей. Собираются изменённые бинарные компоненты только в отдельном каталоге; для этих HTTP-проверок базовые viewer-ресурсы **не** выдаются за собранный объединённый GUI. Отдельно `fixes.py` проверяет клиентские модули. Мы **не** заявляем эквивалентность всего дерева, всех UI-файлов, Windows-установщика или релиза.

```sh
here="$PWD"  # out-of-tree clone of PR, cwd set to lab/mind-benchmark/225
python -B joint_sources.py "$REPO" "$GAME" "$NEW_DIR"
export CARGO_TARGET_DIR="$BUILD_CACHE" CARGO_INCREMENTAL=0 CARGO_BUILD_JOBS=1 MALLOC_ARENA_MAX=1
export CARGO_PROFILE_DEV_DEBUG=0 CARGO_PROFILE_TEST_DEBUG=0
(cd "$NEW_DIR" && cargo build --offline --locked -j1 -p aiworld-app --bin AIWorld \
   --config 'profile.dev.package.aiworld-core.codegen-units=256')
python -B joint_probe.py "$GAME" "$BUILD_CACHE/debug/AIWorld" > "$EMPTY_OUTPUT/joint.json"
python -B fixes.py "$REPO" > "$EMPTY_OUTPUT/modules.json"
```

**Фактические наблюдения** (`joint.json`): один key, повторный запрос после игнорируемого ответа, тот же seq и одна операция +1337; другой осознанный key — новый seq и итог +2674 копеек. Отвергнуты запись из прежнего открытия в копию B, чтение по прежнему открытию после A→B→A и устаревшая ревизия денег в текущем A. В последнем случае совпадает текущий токен и код stale_god_confirmation. Проверены в новом временном мире реальные балансы, две строки god в SQLite, неизменность источника. Устаревший запрос не имитирует полную потерю соединения: сервер реально ответил, наш клиент намеренно не подтвердил получение и повторил тело.

В первой сборке отсутствовали ссылки на lab-входы для include_str!, после проверки входных Git blob они подключены. Дальнейшие сборки с большим кэшем в tmpfs получили SIGKILL. После переноса только временного кэша на диск сборка завершилась, код 0, очередь сборки 1. Проблема окружения не была записана как дефект продукта. Отдельный воспроизводимый upstream тест №196:
```sh
# MONEY: чистое дерево eaa11d08dfc8d720d1219d7a4319d592c604e6a3 с lab/data
(cd "$MONEY" && cargo test --offline --locked -j1 -p aiworld-core --test god_confirmation \
    --config 'profile.test.package.aiworld-core.codegen-units=256')
```

Фактически на входе №196: **3 passed, 0 failed, 0 ignored**; проверены две SQLite-сессии, проигнорированная запись и повтор исходной группы после изменения состояния. Проверки HTTP №201 и модулей JS независимы от этой тройки.
