# №141 · От корзины до одного резерва

[Draft #111](https://github.com/maxbzd/AI-World/pull/111) → ai/internet-2027 ·
[Протокол до настройки](PROTOCOL.md) · [Контракт и передача №147](CONTRACT.md) ·
[Результаты и ограничения](RESULTS.md)

Эксперимент ядра AI World. Только вымышленные заказы. В стандартной игре
не включён. **Резерв не списывает деньги и не выдаёт товар.** Путь в игре:
предложение → корзина → адрес и способ получения → точное подтверждение
→ запись заказа в мире → проверка после перезапуска → отмена либо истечение
срока. Расчёт и доставка не входят в эту ветку. Игровой экран не добавлен.

## Воспроизвести

От корня чистой копии №141 на Linux. Rust/Cargo 1.100.1, Python 3.12.
Нужны git, tar и кэш зависимостей Cargo (`cargo fetch --locked`, если его нет).
Все базы создаются в новых временных каталогах; текущий профиль не нужен.
Не запускать тесты на пользовательском сохранении.

```bash
set -eu
export AIWORLD_SOCIAL=OFF CARGO_PROFILE_DEV_DEBUG=0 CARGO_PROFILE_TEST_DEBUG=0
export CARGO_INCREMENTAL=0 CARGO_BUILD_JOBS=1 PYTHONDONTWRITEBYTECODE=1
t=$(mktemp -d)
lab=lab/internet-2027/141-checkout
base=5f3e190d7498f94ad6a0635a7e2181822f46b224
export CARGO_TARGET_DIR="$t/current"
cargo test --locked --offline -p aiworld-core --test checkout141 -- --nocapture --test-threads=1
cargo test --locked --offline -p aiworld-server --lib events_db:: -- --test-threads=1
cargo test --locked --offline --workspace --lib --bins -- --test-threads=1
```

`TRACE`: стык R6 Studio, нового модуля, журнала и повторного открытия.
Без подключения соседних PR только предложение поставщика заменено
контрольными данными из tests.rs. В запросе двух покупателей `RACE`
победитель зависит от порядка захвата блокировки; количество заказов
и величина резерва не должны зависеть. Сравнивать digest одинаковых
последовательностей, а не двух разных победителей.

### С настоящими №104, №140 и проверкой №142

```bash
git fetch --no-tags origin refs/pull/98/head refs/pull/99/head refs/pull/89/head
CARGO_TARGET_DIR="$t/joint" CART_SEEDS=141001,141002,141003,141501,141502,141503 \
  python3 "$lab/joint.py"
```

[Сценарий](joint.rs) `order_to_payment_review_then_cancel` создаёт
мастерскую в Studio и партию из одной единицы. Публикует форму, принимает
заявку №2 и получает отдельное подтверждение. Покупатель №3 одновременно
видит товар. Резерв №2 должен пережить закрытие файла и заблокировать
немедленную покупку №3, ставку, отзыв партии и отзыв исходной заявки.
Предложение платежа №142 доступно, но после отмены №141 даже потерянный
запрос об оплате не должен списать копейку. Только затем №3 отдельно
покупает вещь через №140. Ещё два сценария проверяют несколько товаров,
отзыв и новую цену, соседство с аукционом. `JOINT` выводит ссылки на
фактические события. Используются только модули ядра на зафиксированных
SHA. Не продавать один товар дважды.

### Сверить базу, открытие старых файлов и парные измерения

```bash
git worktree add --detach "$t/base" "$base"
(cd "$t/base"; CARGO_TARGET_DIR="$t/old" cargo build --offline --locked -p aiworld-core --bin aiworld)
export CART_LEGACY="$t/legacy"
python3 "$lab/baseline.py" "$t/old/debug/aiworld" "$CART_LEGACY" > "$t/legacy.jsonl"
cargo build --offline --locked -p aiworld-core --bin aiworld
python3 "$lab/baseline.py" "$t/current/debug/aiworld" "$t/off" > "$t/off.jsonl"
cmp "$lab/baseline.jsonl" "$t/legacy.jsonl"
cmp "$t/legacy.jsonl" "$t/off.jsonl"
cargo test --locked --offline -p aiworld-core --test checkout141 -- --include-ignored --nocapture --test-threads=1
python3 "$lab/measure.py" pilot > "$t/pilot.jsonl"
python3 "$lab/measure.py" fresh > "$t/fresh.jsonl"
python3 "$lab/measure.py" report "$t/pilot.jsonl" "$t/fresh.jsonl"
rustfmt --edition 2024 --check core/src/checkout/mod.rs core/tests/checkout141.rs "$lab"/{stores,forms,joint}.rs
git diff --check "$base" HEAD
```

## Выключить и откатить

Не передавать операторский доступ (`Access::Off`). Даже отключённый новый
бинарник должен уметь читать прежние заказы. Существующие резервы сами
истекут по времени игры; снятие раньше срока требует отдельной отмены.
До первого эксперимента сделать копию закрытого мира. Старый бинарник не
знает новый тип события: использовать с ним только исходную копию, не
удалять отдельные строки из SQLite. Для возврата к старому коду открыть
отдельную чистую копию базового коммита. В этой работе нет слияния и релиза.
