# №118 · Редакция, клуб и голосовая встреча

[Задание](../../../docs/internet-2027/04/118.md) · [Протокол до настройки](PROTOCOL.md) · [Измерения](RESULTS.md) · [Draft #93](https://github.com/maxbzd/AI-World/pull/93)

**Локальная симуляция AI World.** Реальные названия, вымышленные люди. Только ядро R6 и консоль владельца, не новый экран Desktop. Голосовая встреча — событие и занятость, не передача звука. Ни реальных логинов, ни сетевых запросов в сервисы.

## Путь владельца

Из корня проекта, Rust с поддержкой edition 2024. Указывать только новую БД или отдельную копию. Пример:

```sh
L=lab/internet-2027/118-communities
T=$(mktemp -d)
cargo build --locked -p aiworld-core --bin aiworld --example communities118 --target-dir "$T/build"
W=$T/build/debug/aiworld
C=$T/build/debug/examples/communities118
"$W" new --db "$T/player.db" --seed 118001 --residents 96
"$W" communities --db "$T/player.db"                 # null: выключено
"$W" communities --db "$T/player.db" --enable
"$W" communities --db "$T/player.db" --god 1 > "$T/board.json"
python3 - "$T/board.json" <<'PY' | "$W" communities --db "$T/player.db" --god 1 --send
import json,sys
v=json.load(open(sys.argv[1]))
print(json.dumps(dict(world_id=v["world_id"],expected_revision=v["revision"],
    now_minute=v["now_minute"],actor=1,request_id="open:1",target=None,
    action={"kind":"found","payload":{"channel":"Мастерская звука","local":True}})))
PY
"$W" communities --db "$T/player.db" --step-to 1200   # настоящий ход R6, MockMind
"$W" communities --db "$T/player.db" --god 1
```

Без параметров вмешательства получается публичная проекция. `--god N` явно открывает режим Бога с видом указанного жителя. `--send` требует этот флаг; actor из JSON сам по себе не даёт полномочий. В seed 118001 житель №1 — вымышленный взрослый.

Для дальнейших действий target — номер клуба из event_refs[0] команды found. Перед **новой** командой перечитывать доску и выбирать новый request_id. При потере ответа повторить **тот же** пакет: тот же источник и квитанция, не второй расход. Отказ: accepted=false, пустой event_refs и ненулевой код возврата. Список команд и полей — [Command](../../../core/src/communities/mod.rs). [console.py](console.py) показывает последовательность с новым процессом на каждом шаге, без прямого изменения состояния.

* Подписка на канал (subscribe) не даёт обсуждения или права публикации. Для обсуждения: invite → join с явным accept. Для местного клуба город повторно проверяется при доступе. Владелец назначает moderator. Редактор готовит draft, владелец назначает queue с release или withdraw. После фактического выхода открыт comment; автор и модераторы могут hide. Transfer сбрасывает прежнее одобрение очереди. Опубликованные тексты при этом не меняют авторство.
* Вход в клуб не открывает закрытую комнату: нужен отдельный voice. Schedule — 5–120 минут в следующие 30 дней. Ask приглашает конкретного участника. Respond: yes резервирует интервал, no и later не резервируют. Если явного ответа нет, движок один раз проверяет окно и предпочтение не позднее чем через час и до начала. После later нужен отдельный ответ. Бронь снимается при отзыве, отказе или отмене (cancel). Общий планировщик перепроверяет право, город, занятость, энергию и здоровье. Только реальный вход создаёт club_session в личной истории. Название и состав туда не копируются.
* Для чтения предназначен Board, а не сериализация State. У наблюдателя нет закрытых полей; до старта отсутствует attendance. На клуб: до 32 выпусков, 32 допустимых черновиков, 32 встреч и 64 комментариев. Для REST/WebSocket закрытая строка заменяется нейтральным маркером, чтобы не останавливать курсор. Сам SQLite — **приватное сохранение владельца**, не публичный ответ.

## Маршрут №123

```sh
cargo test --locked -p aiworld-core --example communities118 --target-dir "$T/build" -- --test-threads=1
cargo test --locked -p aiworld-core -p aiworld-server --lib --target-dir "$T/build" -- --test-threads=1
cargo test --locked -p aiworld-app --bin AIWorld --target-dir "$T/build" -- --test-threads=1
cargo test --locked -p aiworld-core --test personal --test scale_replay --target-dir "$T/build" -- --test-threads=1
cargo test --locked -p aiworld-core --test engine --target-dir "$T/build" fork_continues_identically_unless_reseeded -- --exact
"$C" "$T/meeting.db" 118001 restart
python3 "$L/paired.py" "$C" --first 118001 --count 3 > "$T/pilot.ndjson"
python3 "$L/paired.py" "$C" --first 118201 --count 8 > "$T/held.ndjson"
python3 "$L/impact.py" "$C" --first 118201 --count 8 --evidence "$T/held.ndjson"
# STOCK — неизменённый aiworld, собранный на SHA из PROTOCOL.md в отдельном target.
git worktree add --detach "$T/stock" 5f3e190d7498f94ad6a0635a7e2181822f46b224
(cd "$T/stock" && cargo build --locked -p aiworld-core --bin aiworld --target-dir "$T/baseline")
STOCK="$T/baseline/debug/aiworld"
python3 "$L/control.py" "$STOCK" "$W" --first 118201 --count 8
python3 "$L/console.py" "$STOCK" "$W" 118201
```

paired.py сверяет все записи по seq, нормализуя в SHA только случайный ID копии и порядок ключей JSON клубных событий. Сам ID сохраняется в результатах. impact.py независимо пересоздаёт OFF и auto, проверяет их digest/деньги и считает вытесненные действия и прямые денежные эффекты. Проверяются OFF, назначенная встреча, тот же путь через перезапуск и два прогона выбора жителей. Люди взяты по ID совершеннолетних, не по ответам. Для демонстрации неявки меняется энергия четырёх вымышленных людей в режиме Бога за минуту до начала. Это **не** статистика естественного поведения. В auto правки нет. Время и память — локальные диагностические замеры, не обещание скорости.

### Стык во временной копии

```sh
git fetch origin refs/pull/68/head refs/pull/75/head refs/pull/78/head refs/pull/85/head
sh "$L/join.sh" "$T/integration"
(
  cd "$T/integration/game"
  cargo build --locked -p aiworld-core --example joint118 --target-dir "$T/join-target"
  for seed in 118201 118202 118203 118204 118205 118206 118207 118208; do
    "$T/join-target/debug/examples/joint118" "$T/$seed.db" "$seed"
  done > "$T/joint.ndjson"
)
node "$T/integration/format.mjs" < "$T/joint.ndjson"
```

Нужны точные git-объекты из [join.sh](join.sh). Исходники зависимостей не перенесены в PR. Отдельная сборка создаёт настоящие игровые аккаунты №81, использует подключение №83 и проверяет полномочия комнаты №89. В этом контрольном мире ID клуба одновременно задан как ключ сервера и комнаты в разных пространствах. При неоднозначности аккаунта отказ. Вход №84 — фактические ID, права и время опыта в чистых JS-функциях roomAccess и plan. Бюджет пары и приглашение заданы испытанием; JS не списывает минуты в Rust второй раз. Это не единый постоянно подключённый реестр площадок.

## Отключение

```sh
"$W" communities --db "$T/player.db" --disable
```

Будущие брони снимаются и отложенные выпуски убираются из расписания. Уже потраченное время и журнал сохраняются. Закрытые записи остаются в файле мира и в архиве с включённой БД. Не пересылайте такой архив зрителям. Для старого клиента вернуться к исходной копии **до включения** и исходной ветке: он не обязан читать новый вариант Event. Сырые копии файла считаются той же сессией; для самостоятельной ветви применять штатный fork или «Копировать» в совместимом Desktop. Оба теперь используют Store::fork_snapshot. Идентификатор меняется отдельной записью: при буквальном сравнении журналов видно ответвление, даже если игровое состояние на момент копирования совпало.
