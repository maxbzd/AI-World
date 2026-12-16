# №144 · Отзывы после покупки

[Draft #121](https://github.com/maxbzd/AI-World/pull/121) → `ai/internet-2027`.
[Условия и выбор метода](PROTOCOL.md) · [результат и ограничения](RESULTS.md) ·
[стык для №147](CONTRACT.md) · [задание](../../../docs/internet-2027/07/144.md).

Ядро и локальный терминальный клиент, **выключено по умолчанию**.
Это симуляция. Никаких внешних магазинов, счетов, сообщений, адресов
или настоящих пользователей. Отзыв фиксирует мнение об опыте, не
устанавливает вину и ничего не списывает. Обычная покупка во внешней
экономике не даёт права оценивать произвольный местный бизнес.

## Попробовать на Linux

Из корня чистой копии PR. Bash, Python ≥3.10, Cargo с локальным кэшем
из `Cargo.lock`. Без кэша сначала `cargo fetch --locked` в разрешённой
среде. `AIWORLD_REPUTATION` активирует только этот клиент, а не жителей.
Для запуска берём **новую** вымышленную Studio и совершаем в ней настоящую
покупку через Judge. Не указывайте путь пользовательского профиля.

```bash
set -eu
L=lab/internet-2027/144-reputation
export AIWORLD_SOCIAL=OFF AIWORLD_REPUTATION=1
export CARGO_INCREMENTAL=0 CARGO_BUILD_JOBS=1 CARGO_PROFILE_TEST_DEBUG=0 CARGO_PROFILE_DEV_DEBUG=0
demo=$(mktemp -d)
REVIEW_SEED=144001 REVIEW_TERMINAL_COPY="$demo/shop.db" \
  cargo test --locked --offline -p aiworld-core --test reputation144 \
  cases::old_world_and_terminal_fixture -- --exact --nocapture

shop() {
  cargo run --locked --offline --quiet -p aiworld-core --example reputation -- \
    --db "$demo/shop.db" --world-id lab.144 "$@"
}
shop view --seller 1
shop sales --god 2 > "$demo/sales.json"
cat "$demo/sales.json"
post=$(python3 - "$demo/sales.json" <<'PY'
import json, sys
s = json.load(open(sys.argv[1]))
sale = next(x for x in s["result"]["items"] if x["seller"] == 1)
print(json.dumps(dict(
    actor=2, request_id="purchase.1", world_id=s["world_id"],
    expected_revision=s["revision"], expected_minute=s["minute"],
    action={"publish":{"purchase":sale["purchase"], "feedback":{
        "seller_stars":5, "product_stars":2, "topic":"quality"}}})))
PY
)
shop submit --god 2 --command "$post"
```

Первая сводка пустая: `buyers=0`, `mean_stars=null`. Предпросмотр
раскрывает владельцу команду, **не проверяет и не выполняет** её.
Только после проверки сводки и команды:

```bash
shop submit --god 2 --command "$post" --confirm
shop submit --god 2 --command "$post" --confirm
shop view --seller 1
shop view --seller 1 --product 6
unset AIWORLD_REPUTATION
```

Каждый вызов заново открывает сохранение. На указанном примере первая
запись: `applied`, вторая: `replayed`, один seq, мнение одного автора:
о продавце 5/5, о товаре №6 2/5. Смотрите `accepted` и `reason`, а не
только код завершения процесса. У чужого мира или при выключенном
эксперименте нет доступа. Зависимости заказов не нужны для этой пробы.

## Воспроизвести измерения

Для **быстрой проверки уже приложенных данных** достаточно:
`python3 -B lab/internet-2027/144-reputation/audit.py`. Аудитор не запускает игру.
Для повторного получения данных ниже нужна чистая рабочая копия PR
с Git-историей. Сначала получить точно заданные входы (если отсутствуют):

```bash
git fetch --no-tags origin refs/pull/99/head refs/pull/111/head refs/pull/89/head \
  refs/pull/114/head refs/pull/119/head
```

| Модуль | GitHub | Проверенный объект |
|---|---|---|
| №140 | [#99](https://github.com/maxbzd/AI-World/pull/99) | `9cf054ed6edcf5659b41ac1789a765df1530bb5f` |
| №141 | [#111](https://github.com/maxbzd/AI-World/pull/111) | `a171671863ec61ada5fd961abea7bcbdfdd4014c` |
| №142 | [#89](https://github.com/maxbzd/AI-World/pull/89) | `621075a75045b7c4e18a3e5f7737c296ef1c34c4` |
| №143 | [#114](https://github.com/maxbzd/AI-World/pull/114) | `76a98adac3a6c7c9d20de8aca2e274a56f3745ae` |
| №145 | [#119](https://github.com/maxbzd/AI-World/pull/119) | `3ef9412f35e70d722efdad417cc19dc30e5d7b9d` |

`joint.py` проверяет пины и их общую основу, читает `HEAD` из Git (не
незакоммиченные правки), собирает в одноразовой копии, не меняет ни одну
ветку. Для стыка выполняется также код подготовки из указанных версий
№143/145. Ниже команды из Bash; не нужны токены моделей. Для чистой
сборки создаётся отдельный target. Между несовместимыми сборками
указана предосторожность: очищать только пакет ядра в этом target.
Данные остаются в каталоге `$out`.

```bash
set -eu
test -z "$(git status --porcelain)"
base=5f3e190d7498f94ad6a0635a7e2181822f46b224
L=lab/internet-2027/144-reputation
out=$(mktemp -d)
echo "$out"
export CARGO_TARGET_DIR="$out/build" AIWORLD_SOCIAL=OFF
export CARGO_INCREMENTAL=0 CARGO_BUILD_JOBS=1 CARGO_PROFILE_TEST_DEBUG=0 CARGO_PROFILE_DEV_DEBUG=0
git worktree add --detach "$out/before" "$base"
(cd "$out/before"; cargo build --locked --offline -p aiworld-core --bin aiworld)
cp "$out/build/debug/aiworld" "$out/base-cli"
git worktree remove "$out/before"
cargo clean --offline -p aiworld-core
REVIEW_SEED=144801 cargo test --locked --offline -p aiworld-core --lib --test reputation144 \
  -- --test-threads=1 --nocapture
cargo build --locked --offline -p aiworld-core --bin aiworld --example reputation
tests=$(cargo test --locked --offline -p aiworld-core --test reputation144 --no-run --message-format=json |
  python3 -c 'import json,sys; print(next(x["executable"] for x in map(json.loads,sys.stdin) if x.get("target",{}).get("name")=="reputation144" and x.get("executable")))')
for name in pilot fresh; do
  python3 -B "$L/trial.py" "$out/base-cli" "$out/build/debug/aiworld" \
    "$out/build/debug/examples/reputation" "$tests" "$name" > "$out/$name.jsonl"
done
cargo clean --offline -p aiworld-core
python3 -B "$L/joint.py" 144001 144002 144003 144004 > "$out/joint.jsonl"
cargo clean --offline -p aiworld-core
python3 -B "$L/joint.py" 144001 144002 144003 144004 144801 144802 144803 144804 >> "$out/joint.jsonl"
python3 -B "$L/audit.py" "$out"
cargo clean --offline -p aiworld-core
cargo test --locked --offline -p aiworld-server --lib -- --test-threads=1
rustfmt --edition 2024 --check core/src/reputation/mod.rs \
  core/examples/reputation.rs core/tests/reputation144.rs "$L/joint.rs" "$L/tests.rs"
git diff --check "$base" HEAD
```

## Отключение и откат

* Снять `AIWORLD_REPUTATION`, не выдавать доступ из хоста
  (`Access::Off`). Новая версия по-прежнему прочитает прежние события при
  восстановлении. Фоновая симуляция не пишет отзывов самостоятельно.
* Чтобы вернуть старый бинарник, использовать отдельную резервную копию
  **до первого отзыва**. R6 до патча не понимает новый тип события.
  Не удалять строки, не править seal и не копировать активный WAL по частям.
  Если после отзыва игра продолжалась, старая резервная копия, разумеется,
  не содержит поздних ходов. Текущее сохранение оставить для версии с
  поддержкой этого журнала.
* Приёмщик №147: не дублировать регистрацию ревизии, `replace_draft`,
  контроль индексов и обход событий из других PR. Общие подключения №144:
  [2d2de05](https://github.com/maxbzd/AI-World/commit/2d2de050838e4735bf4d33fd806bd9684aed3265).
  Маршрут по заказам пока только в совместной сборке из таблицы.
