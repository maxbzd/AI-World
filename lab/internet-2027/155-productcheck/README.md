# №155 · Рождение приложений: независимая проверка, не игровой переключатель

**Приёмщик и нативная CLI-проверка работают. Август не принят.** Если политика строит продукт, а план посещения его не видит, это не «нулевой спрос». Подробности: [результат и матрица](RESULTS.md), [заранее заданные пороги](PROTOCOL.md), [точные Git SHA](manifest.json), [измерения](evidence/).

Изменена только эта папка. Никакого рабочего кода соседей, серверного маршрута, второго реестра, валюты или миграции в diff нет. Источник истины — сохранение R6. Один seq имеет смысл только в конкретном мире: ID соглашения №150 **не** является номером опубликованной работы №149. Заголовок или совпавший seed не создают связи. Всё вымышлено, без внешних аккаунтов и моделей.

## Что делает каждый инструмент

- `productcheck.py` читает **остановленную закрытую копию** SQLite, в режиме immutable/query_only. Проверяет целостность БД, заголовок мира и границу истории, адресата, материалы и труд в квитанциях №150; строит хронологии, отдельно считает купленные лицензии, открытия витрины №149 и повтор одного неавтора в разные игровые дни. Не считает автора, установку или повторное чтение JSON пользователем. Сводка двух окон 30+30 суток использует число уникальных пар «посетитель/продукт»; одного человека, пользующегося двумя продуктами, не выдаёт за двух людей. Неполное окно или пустой знаменатель не означает монополию. Это не универсальная защита от переписывания журнала его владельцем. При повреждении/живом WAL ошибка, а не «0 результатов».
- Квитанции №150 засчитываются только после успешного штатного `aiworld report` **всего журнала** на отдельной временной копии, сверки SHA-256 бинарника, числа событий по каждому типу и наличия нативного слепка. Для стенда обязателен `--game-bin`. На испытанной сборке проверяется опубликованный SHA-256; при своём проверенном rebuild укажите его отдельно зафиксированный SHA-256 через `--game-sha256` или `PRODUCTCHECK_GAME_SHA256`. Отсутствие/подмена бинарника, неверный пакет, неполный отчёт или отказ ядра означают NOT VERIFIED, без хронологии и подсчётов. Поля запроса не могут назначить проверяющий бинарник или его хеш. Учёт долей в Python служит дополнительной проверкой, не заменяет правила игры.
- Для баз с квитанциями №149 требуется доверенный штатный `--store-bin "$B/aiworld-appstores"`. На отдельной копии он проверяет полное воспроизведение, права участников, идентичность снимка, платёж и контрольную запись магазина. Без бинарника или контрольной записи результат **не засчитывается**. `rights.py` восстанавливает момент приглашения, принятия доли, передачи руководства, выхода и точную сумму каждому участнику при продаже.
- `run.py` сам создаёт копии, передаёт одному и тому же R6 параметры `empty/modern`, проверяет исходное равенство, настоящий каталог, продукт, снимок №151, чистый OFF и перезапуск. Наблюдатель не создаёт действий за жителя. Практическая проверка авторской функции — явно отдельный вызов после автономного маршрута, не пользовательское возвращение. `--manual` на **другом** мире демонстрирует обратное: выбраны автор и посетитель, оплачен и дважды выполнен работающий сервис, а второе одноимённое предприятие закрыто до выпуска.
- `damage.py` сначала создаёт настоящую копию через CLI, изменяет ровно одну строку в каждой из шести отдельных копий, сверяет отказ собственного считывателя с реакцией штатной команды report. `editions.py` отдельно доказывает чтение истории после отзыва и реальный повтор доступа на назначенном выпущенном произведении. Для назначения исходного состояния берётся **проверенный по SHA-256** генератор №154. Это не автономный стартап.
- `stage.py` пробует соединить **разности игровых исходников** каждого из восьми входов с общей базой, сообщает первые конфликтные участки по файлам и хеши чисто сведённых путей. Это диагностическое дерево изменённых файлов, не готовый checkout. `core_mix.py` на чистой временной копии сборщика №154 отдельно соединяет **ядро** №97, 148–154. Сборка не включает приёмку июля, не реализует автоматический мост ID и не включает живой рекламный процессор №87/142. Не запускать сервер или выпускать приложение из этой смеси: серверный и Desktop-слои в ней не соединены.

## Воспроизведение

Linux, Python ≥3.11 (stdlib), Git с `merge-file`, Rust с edition 2024, пакет данных из той же ревизии. Никаких ключей и сетевых вызовов при симуляции. Каждая компиляция запускается в своём Cargo target; не используйте бинарник от другого checkout.

```bash
set -eu
# В чистом клоне AI-World, на проверяемом HEAD данного Draft PR
ROOT=$PWD
L="$ROOT/lab/internet-2027/155-productcheck"
D=$(mktemp -d)
export PYTHONDONTWRITEBYTECODE=1 CARGO_BUILD_JOBS=1 CARGO_INCREMENTAL=0 CARGO_PROFILE_DEV_DEBUG=0 CARGO_PROFILE_TEST_DEBUG=0
python3 -m unittest discover -v -s "$L" -p 'test_*.py'
# Скачать только опубликованные пины: скрипт печатает аргументы, не меняет refs.
PINS=$(python3 - "$L/manifest.json" <<'PY'
import sys,json
m=json.load(open(sys.argv[1]));s=m['selected_recipe']
print(' '.join([m['base'],m['catalog97']['sha'],s['reported_final'],s['founding_recipe_pin'],*[v['sha'] for v in m['cohort'].values()]]))
PY
)
git fetch --no-tags origin $PINS
BASE=5f3e190d7498f94ad6a0635a7e2181822f46b224
OWNER=d4628f2e9638c673bafafc94709094516fcf796f
git worktree add --detach "$D/base" "$BASE"
git worktree add --detach "$D/owner" "$OWNER"
python3 "$L/stage.py" "$D/diagnostic" > "$D/source-overlay.json"
(cd "$D/owner" && python3 lab/internet-2027/154-ownership/joint_stage.py "$D/selected")
python3 "$L/core_mix.py" "$D/selected" "$D/core-only"
(cd "$D/base" && CARGO_TARGET_DIR="$D/t0" cargo build --locked -p aiworld-core --bin aiworld)
(cd "$D/core-only" && CARGO_TARGET_DIR="$D/tmix" cargo build --locked -p aiworld-core --bins)
B="$D/tmix/debug"; S="$D/t0/debug/aiworld"
# Только если вы независимо проверили исходники, сборку и зафиксировали иной SHA:
# export PRODUCTCHECK_GAME_SHA256=<доверенный 64-символьный sha256 собранного aiworld>
(cd "$D/core-only" && CARGO_TARGET_DIR="$D/tmix" cargo test --locked -p aiworld-core --lib -- --test-threads=1)
git show cd23bcaf005d18948f0334483646df6242bb8901:core/tests/composer148.rs > "$D/core-only/core/tests/composer148.rs"
(cd "$D/core-only" && CARGO_TARGET_DIR="$D/tmix" cargo test --locked -p aiworld-core --test composer148 -- --test-threads=1)
git show 8a3cf3e3ca707add5f9089192f3c66280a663f77:lab/internet-2027/153-services/campaign.py > "$D/153-native.py"
python3 "$D/153-native.py" --stock "$S" --engine "$B/aiworld" --services "$B/aiworld-services" --seeds 155031
for seed in 150001 155011 155021 155031 155041; do
  python3 "$L/run.py" --stock "$S" --catalog "$B/aiworld" --game "$B/aiworld" --seed "$seed" --manual > "$D/pair-$seed.json"
done
python3 "$L/damage.py" --stock "$S" --game "$B/aiworld"
python3 "$L/editions.py" --stock "$S" --game "$B/aiworld" --fixture "$D/owner/lab/internet-2027/154-ownership/check.py" --seed 155041
python3 "$D/owner/lab/internet-2027/154-ownership/joint_check.py" --stock "$S" --bin-dir "$B" --seed 155041
# Существующий путь владельца: на НОВОЙ искусственной игре.
"$B/aiworld" new --db "$D/demo.db" --residents 20 --seed 150001 --catalog empty
"$B/aiworld" run --db "$D/demo.db" --days 10 --parallel 0 --mind mock --founding
"$B/aiworld" catalog --db "$D/demo.db" --world-id demo
AIWORLD_APPSTORES=1 AIWORLD_GROWTH=1 "$B/aiworld-growth" --db "$D/demo.db" summary
python3 "$L/productcheck.py" "$D/demo.db" --game-bin "$B/aiworld" --store-bin "$B/aiworld-appstores"
python3 "$L/founding_failures.py" --stock "$S" --game "$B/aiworld" --seed 155031
python3 "$L/receipt_failures.py" --stock "$S" --game "$B/aiworld" --fixture "$D/owner/lab/internet-2027/154-ownership/check.py" --seed 155031
```

Воспроизводятся журнал, хронологии, деньги, отказы и запросы, а не wall-clock время на другой машине. Снимки с привязкой к файлу и номера inode не переносим между копиями. Не подавайте пользовательские/живые файлы; используйте только одноразовые профили. Для выключения №155 достаточно не запускать эти скрипты. Ветка не меняет ни обычную симуляцию, ни сохранения существующей игры. Для отката испытаний не удалять строки SQLite, а открыть целый fork, сделанный до эксперимента. Развёртывание, merge, выпуск, Windows и новый интерфейс здесь не заявлены.
