# №97 · Названия и эпохи игрового Интернета

[Draft #64](https://github.com/maxbzd/AI-World/pull/64) → `ai/internet-2027`. База
`5f3e190d7498f94ad6a0635a7e2181822f46b224`. Проверенная версия кода
[`35660071`](https://github.com/maxbzd/AI-World/commit/356600713d0f45ee925ad05806d4a3b338cd5ce2).
[Исходное наблюдение](protocol.md) · [Все 79 имён и недостающие механики](coverage.md) ·
[Первичные источники дат](dates.md) · [Результаты и ограничения](results.md).

Это **симуляция**. Нет запросов к настоящим площадкам, личных аккаунтов,
логотипов или платных моделей. Ни один новый бренд сам по себе не делает
сервис рабочим. В этой ветке есть каталог, выбор режима при создании из CLI,
поиск по разрешённому срезу №81 и чтение через R6. В Desktop нет нового экрана.
Пустой `apps` на исходной ветке правилен: ни один отличительный сценарий
своей площадки ещё не проверен и не подключён в клиенте.

## Запуск из корня репозитория

Команды ниже для Bash, Linux, stable Rust с edition 2024, Python ≥3.11.
Впервые дайте Cargo получить зафиксированные зависимости. При заполненном
кэше можно добавить `--offline`. Не использовать пользовательские сохранения.

```bash
set -euo pipefail
lab=lab/internet-2027/97-catalog
tmp=$(mktemp -d)
export CARGO_TARGET_DIR="$tmp/target" CARGO_PROFILE_DEV_DEBUG=0 CARGO_PROFILE_TEST_DEBUG=0
export CARGO_BUILD_JOBS=1 CARGO_INCREMENTAL=0
cargo build --locked -p aiworld-core --bin aiworld
bin="$CARGO_TARGET_DIR/debug/aiworld"
"$bin" new --seed 97001 --residents 12 --catalog modern --db "$tmp/m.db"
"$bin" catalog --db "$tmp/m.db" --world-id demo-m --query Twitter --lang uk
"$bin" new --seed 97001 --residents 12 --catalog calendar --db "$tmp/c.db"
"$bin" catalog --db "$tmp/c.db" --world-id demo-c --query 'YouTube Shorts'
"$bin" new --seed 97001 --residents 12 --catalog empty --db "$tmp/e.db" \
  --founder 1 --first-app 'Соседи: карта мастерских'
"$bin" catalog --db "$tmp/e.db" --world-id demo-e --query X
"$bin" run --db "$tmp/e.db" --months 3 --parallel 0
"$bin" run --db "$tmp/e.db" --months 4 --parallel 0
"$bin" catalog --db "$tmp/e.db" --world-id demo-e --query X
```

У первой команды поиска `service_key=x` и украинское описание. Во втором
мире в 2019-м Shorts ещё не допущен, основной YouTube уже кандидат. У третьего
нет встроенных площадок. `--founder` и `--first-app` только вместе — **явное
вмешательство при создании нового мира**, а не действие наблюдателя.
Обычный судья R6 разрешает или отклоняет `CreateWork app`. На этом seed
после старта есть одна работа, после 3+4 месяцев — одна публикация; ни
создание работы, ни доход автора не доказывают готовность самого сервиса.
Без этих двух ключей никто за жителя не действует. Обращение к уже созданному
файлу через `new` отклоняется. Если отказ судьи или сбой случился после
создания мира, команда сообщает об этом: сначала перечитайте существующую
копию. Инициализация мира, метаданные и действие — не одна транзакция.

## Подключение №99

- [Генератор](generate.py) проверяет 27 групп, обе таблицы PLATFORMS,
  порядок семи ключей, источники, точность дат и отсутствие конфликтов.
  [keys.tsv](keys.tsv) — стабильные ключи, алиасы, ru/uk и идентификаторы
  отличительных проверок. `python3 "$lab/generate.py"` обновляет
  [v1.json](../../../core/src/catalog/v1.json) и [coverage.md](coverage.md).
  Любая правка документа меняет контрольную сумму. Для смены семантики
  существующего ключа, даты или режима нужна новая версия, не тихая замена v1.
- [Общий коммит 32b8cb65](https://github.com/maxbzd/AI-World/commit/32b8cb65135ed86ed8cae90a3a2867bc61556257):
  регистрации в core/src/lib.rs, core/src/main.rs, core/src/store.rs и server/src/lib.rs.
  Остальной код изолирован в [core/src/catalog](../../../core/src/catalog),
  [server/src/catalog.rs](../../../server/src/catalog.rs) и [тесте HTTP](../../../server/tests/catalog97.rs).
- `Start::create` записывает только `meta.net97_catalog={"version":1,"mode":"…"}`
  при явном включении. Новая демонстрация с `--catalog` без значения выбирает
  modern. Отсутствие метаданных означает off. Неизвестная версия или испорченные
  настройки приводят к ошибке, а не к расширению доступа. `empty` означает отсутствие
  предустановленных сервисов №97, не удаление прежних механизмов общения R6.
- `Scope::current(&sim, &host_world_id)`: ID от хоста (никогда не seed или
  имя), последняя seq и meta.now из одной выборки SQLite, те же SimTime и БД.
  При копировании присвойте новый ID. Изменившиеся мир, время, ревизия либо режим
  требуют новой проекции. `inspect` и поле CLI `developer_only` — **план допуска**,
  в том числе неизвестные даты. Не отдавать его обычному зрителю. Цифры для
  приложений 1…7 согласованы с №81, №8 оставлен legacy. Новых аккаунтов,
  журнала, валюты или часов каталог не создаёт.
- `PublicAccounts::find(&scope,"Twitter","@atelier")` принимает через
  тип `PublicAccounts` только свежую, отфильтрованную хостом публичную
  проекцию №81. Результат — `Option<(app_id,account_id)>`, не право открыть
  пост. `lookup` сверяет уже известный ID. Приватные, отсутствующие и закрытые
  аккаунты не возвращаются; неоднозначный адрес — ошибка. При клике заново
  проверить полномочия и ревизию. Не использовать этот API как проверку доступа.
- `GET /api/internet/catalog?world_id=demo-m&lang=ru&query=Twitter` в R6 с
  `build_app_with_world_id`: `{world_id,revision,now_minute,mode,language,simulation,
  notice,apps}`. Нет стабильного ID или мир изменён — 409, неверный запрос — 400.
  Никаких разрешений из запроса. В `server/src/catalog.rs` пока передан пустой
  срез. При интеграции заменить его результатом свежей проверки №81/92/96
  для текущего зрителя. `AllowedApp.checked` заполняет только доверенный адаптер,
  из доказанного для данного приложения и версии сценария, **не** из названия
  или декларации модели. Launch требует `live`, возможностей и нужной проверки
  из keys.tsv; Shorts дополнительно требует `short_video` и `channel_shorts`.
  Свои продукты №92: `work_<app_id>`, диапазон выше 2⁵², нужен
  `resident_product` от проверяющего №85. Два одинаковых названия не склеивать.
  Перед закрытием окна/сменой мира выбрасывать старый срез.
- Выключение: не передавать `--catalog` или выбрать `--catalog off` для нового мира.
  Для отката существующего опыта открыть на копии исходной версией R6
  (дополнительный ключ meta ей не нужен). Это отключает каталог, но не отменяет
  уже совершённый CreateWork; для отмены вмешательства нужна контрольная копия.
  Незавершённую копию открывать через SQLite backup, не копировать только .db
  при активном WAL.

## Проверка

```bash
python3 "$lab/generate.py" --check
cargo test --locked -p aiworld-core -p aiworld-server --lib --tests --no-fail-fast -- --test-threads=1
cargo test --locked -p aiworld-core --lib catalog::tests::compare_same_lookup_corpus -- --exact --nocapture
git diff --check 5f3e190d7498f94ad6a0635a7e2181822f46b224..HEAD

# Отдельная база и отдельный target: не подхватить бинарь из другой копии.
git worktree add --detach "$tmp/base" 5f3e190d7498f94ad6a0635a7e2181822f46b224
(cd "$tmp/base" && CARGO_TARGET_DIR="$tmp/base-target" cargo build --locked -p aiworld-core --bin aiworld)
python3 "$lab/replay.py" "$bin" "$tmp/base-target/debug/aiworld" > "$tmp/training.jsonl"
python3 "$lab/replay.py" "$bin" "$tmp/base-target/debug/aiworld" --holdout > "$tmp/holdout.jsonl"
```

В обычный тестовый набор не подмешиваются внешние входы. Для двух проверок
ниже нужны отдельные зафиксированные версии **этого же репозитория**.
Не сливать их с №97. Команды из полной копии с доступом к origin:

```bash
git fetch origin b9b9f1ccb9ae88f5c594a1b17d5ad3544eee7c5b 9ca386439a7491ab6d8d2dec78b15f9d3f181a5e
export AIWORLD_97_81_PATH="$tmp/catalog81.json"
git show b9b9f1ccb9ae88f5c594a1b17d5ad3544eee7c5b:lab/world-v7-social/81-core/catalog.json > "$AIWORLD_97_81_PATH"
cargo test --locked -p aiworld-core --lib catalog::tests::from_real_social81 -- --exact --ignored --nocapture
git worktree add --detach "$tmp/registry" 9ca386439a7491ab6d8d2dec78b15f9d3f181a5e
for seed in 92001 92002 92003; do
  (cd "$tmp/registry" && CARGO_TARGET_DIR="$tmp/registry-target" cargo run --locked -p aiworld-core --example registry92_baseline -- "$tmp/base-$seed" "$seed")
done
python3 "$lab/paired92.py" "$bin" "$tmp"/base-9200{1,2,3}/a.db
```

Для получения таблицы измерений из двух отчётов: `python3 "$lab/summary.py" "$tmp/training.jsonl" "$tmp/holdout.jsonl"`.
