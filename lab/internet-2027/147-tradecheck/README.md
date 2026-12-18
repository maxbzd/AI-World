# №147 · Независимая сверка вымышленной торговли R6

**Июль не принят.** Это диагностический режим владельца: он читает копию SQLite, но не меняет мир, не создаёт новую кассу, не подключает настоящий банк и не включает эксперимент в игре. База, семь SHA и критерии до реализации в [manifest.json](manifest.json); фактические прогоны и блокеры в [RESULTS.md](RESULTS.md).

## Проверить сохранение

Требуется Python 3.10+ со штатным sqlite3. Используйте остановленный мир, экспортированный через SQLite backup или VACUUM INTO. Нельзя просто копировать один файл рядом с активным WAL. Непустой WAL/rollback-журнал отвергается. Имена жителей не нужны. Закрытые отчёты владельца не выставлять в публичный API.

```sh
python3 scripts/tradecheck.py /path/to/sealed-world.db
python3 scripts/tradecheck.py results/147011-cancel.db --observation results/147011-cancel.json
python3 scripts/tradecheck.py results/147011-mixed.db --observation results/147011-mixed.json
```

Коды: **0** — поддерживаемый маршрут сверён с независимым снимком; **1** — ошибка сверки с номером записи; **2** — недостаточно доказательств или неверный вход. Даже при коде 0 поле `july_accepted` остаётся false. Подставлять снимок из другого мира или той же операции другого заказа нельзя. Отказ по устаревшему формату означает «не проверено», не «денег нет».

В `transfer_edges` каждая строка содержит [seq, исходная операция, откуда, куда, целые копейки UAH]. Счёт `hold:SEQ` — временно удержанная часть существующей квитанции, не новый кошелёк. `trade_cash_delta_minor` относится к исследуемым переводам, не к *полному* изменению бюджета за полгода. `custody` перечисляет принятую выдачу конкретной партии конкретному жителю; это не обещание вечной собственности на расходуемый товар. В смешанной серии сравнивается точный состав инвентаря в момент покупки, включая истечение срока старых вещей. `legacy_monthly` отделяет валовую месячную сводку от уже зачисленных продаж и итоговой корректировки кассы. В старых безымянных покупках нельзя выдумывать получателя.

## Воспроизвести с нуля

1. Нужны git-объекты закреплённых коммитов (не однокоммитный shallow-клон), совместимый Rust, зависимости из Cargo.lock. Параметр `--offline` в совместной сборке не скачивает зависимости. В обычном полном клоне однажды выполните `cargo fetch --locked` при наличии доступа. Укажите **новые** каталоги результатов; не перезаписывайте сохранения.
2. Подготовьте отдельные базу и №146 и соберите локальные двоичные файлы из указанных SHA. В общем ограниченном окружении для тяжёлых шагов используйте один рабочий процесс, без одновременной нагрузки на Rust. Не применяйте патчи соседей в вашей игровой ветке.

```sh
ROOT=$PWD
LAB="$ROOT/lab/internet-2027/147-tradecheck"
OUT=$(mktemp -d)
BASE="$OUT/base"; SUB="$OUT/sub"
git fetch origin ai/internet-2027 ai/net-140-stores ai/net-141-checkout ai/net-142-payments ai/net-143-delivery ai/net-144-reputation ai/net-145-returns ai/net-146-subscriptions
git worktree add --detach "$BASE" 5f3e190d7498f94ad6a0635a7e2181822f46b224
git worktree add --detach "$SUB" 8d43e6e2dbf93599352f1b764d17c767d28c54e1
export CARGO_BUILD_JOBS=1 CARGO_INCREMENTAL=0 CARGO_PROFILE_DEV_DEBUG=0 CARGO_PROFILE_TEST_DEBUG=0
(cd "$BASE" && cargo build --locked -p aiworld-core --bin aiworld)
(cd "$SUB" && cargo build --locked -p aiworld-core --bin aiworld --bin subscriptions)
python3 -m unittest discover -s "$LAB" -v
SEEDS="147011 147012 147081 147082 147101 147102"
python3 "$LAB/stock.py" "$BASE/target/debug/aiworld" "$BASE/data/world/kyiv-2019" "$OUT/stock" $SEEDS
python3 "$LAB/joint.py" "$ROOT" "$OUT/live" --mixed --seeds $SEEDS
python3 "$LAB/campaign.py" "$OUT/live" --stock "$OUT/stock" --seeds $SEEDS > "$OUT/measured.json"
python3 "$LAB/joint.py" "$ROOT" "$OUT/partial" --mixed --mixed-mode partial --seeds $SEEDS
python3 "$LAB/campaign.py" "$OUT/partial" --stock "$OUT/stock" --seeds $SEEDS > "$OUT/fractional.json"
python3 "$LAB/subscriptions.py" "$SUB/target/debug" "$SUB/data/world/kyiv-2019" "$OUT/sub-results" 147011 147012 147081 147082
python3 "$ROOT/scripts/tradecheck.py" "$OUT/live/147011-mixed.db" --observation "$OUT/live/147011-mixed.json"
```

`joint.py` восстанавливает из закреплённых объектов настоящий временный адаптер №144/145/143 и регистрации №140–145; сохраняет SQLite-снимок **после** прежних тестов и сверки переоткрытого мира. Режим `--mixed` добавляет только в эту временную сборку 180-дневный сценарий владельца. Ревизия открытия, реальные исходные/конечные кошельки, остатки и вещи наблюдаются через существующий Rust API R6; сам аудитор на Python не вызывает реализацию пересчёта денег из Rust. Предусмотрено 8 дат, но алгоритм не принуждает продавца совершить недоступную сделку. `campaign.py` использует только собственные копии, не повреждает оригиналы. Пины см. в manifest.json; семена, seq и результаты есть в [measured.json](measured.json), [fractional.json](fractional.json) и [примере пути владельца](native-trace.json).

**Откат:** ничего не включается по умолчанию. Закройте инструмент и не переносите его лабораторные файлы в сборку. Не удаляйте записи из мира для «исправления» сальдо. Код соседей, CI-конфигурация, клиент и формат рабочего сохранения в diff не изменены.
