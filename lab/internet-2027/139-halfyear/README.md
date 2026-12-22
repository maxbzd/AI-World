# №139 · Полугодовая проверка

**Проверяются вымышленные жители локальной симуляции. Это лаборатория, не сборка для выпуска.** Стенд не пишет в игровые профили владельца. Не передавайте ему старое или единственное сохранение. Ничего не отправляется на внешние площадки, модели и платежи. Изменений в продукте/установщике нет.

[Предварительный протокол](PROTOCOL.md) · [закреплённые версии](manifest.json) · [21 проверка конфликтов](conflicts.json) · [итоги, измерения и нерешённые критерии](RESULTS.md).

## Маршрут владельца, 10 минут после сборки

Отсчёт **после** загрузки исходников и сборки. Нужны Linux, Python 3.12+ и Git с `merge-tree --merge-base`, Rust с поддержкой edition 2024, локальный пакет kyiv-2019. Полную серию не обещаем за десять минут.

1. **0–2 мин.** Из корня checkout откройте `manifest.json`. Январь–май и общий SHA отмечены отдельно. Посмотрите две строки №132+134 и №133+136 из `conflicts.json`: `conflicting_paths` означает реальный текстовый конфликт; пустой массив ещё не доказывает, что приложение запускается.
2. **2–4 мин.** Запустите одну короткую пару: `python3 "$D/halfyear.py" --binary "$STOCK" --quick --mutation`. Появятся два отчёта после переоткрытия. `now=20160` — всего 14 суток, а не полгода. Отказ и добровольное действие можно проверить по позициям `[seq, minute, actor, ...]`. Изменённая копия сохраняет число строк, но не контрольную сумму журнала.
3. **4–8 мин.** `python3 "$D/story.py" "$JOINT" "$BINS" 139301 --primary-dir "$T"`. Только отдельный временный мир, только назначенные роли. Посмотрите, кто учился и кто получил заказ, какие документы и какие выплаты действительно записаны. Присутствие рисунка, заявки или оффера само по себе не является зарплатой. Отказ остаётся в выводе, процесс возвращает 2 при незавершённой стадии. Это путь через штатные CLI и узкий нативный адаптер портфолио, **не** проверка экрана Desktop.
4. **8–10 мин.** `python3 "$D/summarize.py" "$D/controls.jsonl" --require-all-pairs` проверяет только стендовую выборку; затем `python3 "$D/halfyear.py" --require-halfyear`. У второго ожидается код 2: общий игровой кандидат не принят. Не исправляйте этот статус изменением метки.

## Сборка и повтор из исходников

Запустите из копии PR, целевая ветка `ai/internet-2027`. `D` — абсолютный путь. Каждый каталог назначения должен быть новым. Доступ к GitHub нужен только для получения зафиксированных объектов, игровой прогон работает локально:

```sh
set -eu
R="$(pwd)"
D="$R/lab/internet-2027/139-halfyear"
T="$(mktemp -d)"
export CARGO_INCREMENTAL=0 CARGO_PROFILE_DEV_DEBUG=0 CARGO_PROFILE_TEST_DEBUG=0
BASE=5f3e190d7498f94ad6a0635a7e2181822f46b224
# SHA, а не подвижные имена PR. Для совместимости с shallow clone база задана явно.
for sha in $(python3 -c 'import json,sys; m=json.load(open(sys.argv[1])); print(m["base"],*(m["pins"][str(n)]["sha"] for n in range(132,139)))' "$D/manifest.json"); do
  git cat-file -e "$sha^{commit}" 2>/dev/null || git fetch --no-tags --depth=1 origin "$sha"
done
git worktree add --detach "$T/base" "$BASE"
(cd "$T/base"; CARGO_TARGET_DIR="$T/stock-build" cargo build --locked -p aiworld-core --bin aiworld)
STOCK="$T/stock-build/debug/aiworld"
python3 "$D/matrix.py" "$R" >"$T/conflicts.json"
JOINT="$T/joint"
python3 "$D/compose.py" "$R" "$JOINT" >"$T/composition.json"
python3 "$D/stamp.py" "$R" "$JOINT" "$T/composition.json" >"$T/runtime.json"
(cd "$JOINT"; CARGO_TARGET_DIR="$T/joint-build" cargo build --locked -p aiworld-core --bins --example vacancy132_world --example creative139)
BINS="$T/joint-build/debug"
(cd "$D"; python3 -m unittest -v)
for seed in 139301 139302; do
  python3 "$D/story.py" "$JOINT" "$BINS" "$seed" --primary-dir "$T" >"$T/story-$seed.json"
  python3 "$D/story_check.py" "$T/story-$seed.json" --mutations
done
python3 "$D/story.py" "$JOINT" "$BINS" 139303 --decline-and-independent --primary-dir "$T" >"$T/declined.json"
python3 "$D/story_check.py" "$T/declined.json" --expect-declined
if python3 "$D/story_check.py" "$T/declined.json"; then exit 1; else test "$?" = 2; fi
diff -u "$D/runtime.json" "$T/runtime.json"
```

Файлы `primary-<seed>.json` отдельно извлечены из закрываемого вымышленного журнала и нативных чтений штата, письма и ответа на повтор. Они нужны валидатору наряду с рассказом. Ключ положительного заказа фиксирует выбор владельца стенда, а не самостоятельное решение игрового движка. `story-pilot.json` — устаревший пилот, не принимается вместо пары документов.

`compose.py` экспортирует **только временное ядро** №132/133/134/136. Соседние файлы не входят в diff этого PR. Общие подключения сохраняют отдельную проверку каждого события при replay. Для пересекающихся проверок индекса `events` сверяется реальный тип **и** actor с индексом. Никакое соединение Desktop и сервера не объявлено готовым. Проверки ядра композиции:

```sh
(cd "$JOINT"; CARGO_TARGET_DIR="$T/joint-build" cargo test --locked -p aiworld-core --lib --test freelance133 --test learn134 --test creative136 -- --test-threads=1)
for i in $(seq 1 12); do
  opt=""; if [ "$i" = 1 ]; then opt=--mutation; fi
  python3 "$D/halfyear.py" --pack "$R/data/world/kyiv-2019" --binary "$STOCK" --pair "$i" $opt
done > "$T/controls.jsonl"
python3 "$D/summarize.py" "$T/controls.jsonl" --require-all-pairs
for i in $(seq 1 12); do
  python3 "$D/halfyear.py" --pack "$R/data/world/kyiv-2019" --binary "$STOCK" --second "$BINS/aiworld" --pair "$i"
done >"$T/contrasts.jsonl"
python3 "$D/compare.py" "$T/controls.jsonl" "$T/contrasts.jsonl" --require-all-pairs
python3 "$D/halfyear.py" --binary "$STOCK" --pair 1 --holdout --mutation
python3 "$D/verify.py" # проверяет сохранённые доказательства стенда, не принимает полугодие
```

На общей машине ресурсоёмкие вызовы выполняйте последовательно под общей блокировкой команды. Отдельные каталоги сборки на разные исходники обязательны. Полугодие пакета: **2019‑01‑01 → 2019‑07‑01**, а не календарные даты 2027. Для второй машины не ожидайте совпадения времени или размера файла бинарника; сравнивайте закреплённые исходники, игру, события/метрики и границы наблюдения.

**Откат:** закрыть тестовые процессы, удалить свои временные миры и каталоги сборки, отсоединённый checkout удалить командой `git worktree remove "$T/base"`. Не открывать испытательную копию со смешанными событиями в старом клиенте. Поскольку стенд не устанавливает модулей в игру и работает с одноразовыми копиями, изменение системной БД, миграция или откат в main не требуются.
