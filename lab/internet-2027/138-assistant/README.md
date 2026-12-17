# №138 · Можно спросить, необязательно следовать

[Draft #139](https://github.com/maxbzd/AI-World/pull/139) ·
[Исходные условия](PROTOCOL.md) · [Отчёт](RESULTS.md)

Для №139: это **эксперимент ядра и консоль владельца**, не вкладка
Desktop. В симуляции ChatGPT, Gemini и Claude обозначают вымышленные
площадки с **одним** локальным движком. Здесь нет облачных провайдеров,
LLM-диалога или входа в аккаунт. Помощник не отправляет текст и не выполняет
внешние действия. Для использования профиля закройте приложение и работайте
на копии. Не подключайте этот порт владельца к HTTP.

Четыре задачи: найти занятие (`search`, 5 мин), набросать план (`draft`, 12),
объяснить выбор (`explain`, 8), сопоставить варианты (`compare`, 10).
Лимит минут — общее время **на чтение и само занятие**, а не дедлайн
в календаре. Чтение занимает один сеанс досуга R6: новое занятие в течение
следующих суток судья может отклонить. Это важнее самих десяти минут.

## Быстрый путь из корня

Linux, Rust 2024, Python 3.10+. Начните с нового вымышленного профиля.
Требуются штатные зависимости Cargo. При заполненном кеше можно задать
`CARGO_NET_OFFLINE=true`. Дополнительные модели не нужны.

```sh
set -eu
T=$(mktemp -d)
export CARGO_INCREMENTAL=0 CARGO_BUILD_JOBS=1 CARGO_PROFILE_DEV_DEBUG=0
unset AIWORLD_SOCIAL
cargo build --locked --target-dir "$T/current" -p aiworld-core --bins
BIN=$T/current/debug
"$BIN/aiworld" new --seed 138001 --residents 16 --db "$T/game.db"
export AIWORLD_ASSISTANT=1
cat > "$T/question" <<'JSON'
{"service":"Claude","task":"compare","dossier":1,"subject":"sales","formats":["book","practice","video"],"goal":"fastest","budget_minor":0,"minutes":90}
JSON
"$BIN/aiworld-assistant" --actor 1 --db "$T/game.db" preview < "$T/question" > "$T/card"
python3 -m json.tool --no-ensure-ascii "$T/card"
```

Просмотр владельцем не записывает событие. Карточка показывает доступные
источники, ограничения и стоимость **будущей** консультации. Здесь 45 минут
видео плюс 10 минут чтения помещаются в 90 минут. 90 минут практики плюс
чтение уже нет. Дальше сознательное вмешательство. Выберите ровно одно:
`read` — прочитать, `decline` — прочитать и отказаться, `queue` — прочитать
и отложить бесплатный выбор до следующего еженедельного хода R6.

```sh
python3 - "$T" queue <<'PY'
import json, sys
from pathlib import Path
p = Path(sys.argv[1])
cmd = dict(actor=1, request_id=1, expected=json.loads((p/"card").read_text())["snapshot"],
           intent=dict(kind=sys.argv[2], question=json.loads((p/"question").read_text())))
(p/"command").write_text(json.dumps(cmd))
PY
"$BIN/aiworld-assistant" --actor 1 --db "$T/game.db" god < "$T/command"
"$BIN/aiworld-assistant" --actor 1 --db "$T/game.db" god < "$T/command"
"$BIN/aiworld" run --db "$T/game.db" --days 7 --mind mock
python3 - "$T/game.db" <<'PY'
import json, sqlite3, sys
with sqlite3.connect(sys.argv[1]) as db:
    for n,t,raw in db.execute("SELECT seq,t,payload FROM events WHERE subject=1 ORDER BY seq"):
        e = json.loads(raw)
        if e.get("cause","").startswith("assistant138/") or e.get("source") == "player" or e["type"] == "action_resolved":
            print(n,t,e)
PY
```

Вторая команда из нового процесса возвращает ту же квитанцию с
`replayed=true`, **не повторную трату**. Квитанция хранит исходную цену,
не текущее состояние очереди. Лишь `action_resolved` с `ok` и собственным
`life/session` соответствующего формата подтверждает занятие. Смотрите
`entry.change`: у состоявшегося занятия возможен нулевой или отрицательный
результат. Роль владельца, не автономный спрос.

**Отмена и отключение.** До `run` повторите `preview`, возьмите его свежий
`snapshot` в `expected`, новый `request_id` и замените `intent` на
`{"kind":"cancel","queued_seq":18}`, указав фактический `event_seq` из
квитанции. Передайте команду в `god`. Отмена не возвращает время и не стирает
чужой или заменённый ход. `unset AIWORLD_ASSISTANT` отключает консоль; уже
выбранный ход R6 остаётся, если его не отменить. Полный откат — исходный
неизменённый профиль, не ручное удаление событий из SQLite.

## Где проходит граница

- [Модуль](../../../core/src/assistant/mod.rs) сверяет тему и форматы с
  `life::SUBJECTS` и `lab::FORMATS` (`book,video,practice,mentor,course,conference`).
  Тариф — `life::ACTIVITIES` и `priced` с текущей инфляцией и действующим
  пропуском своего героя. Сначала время с чтением, бюджет и наличие денег.
  Цели `fastest`, `cheapest`, `longest`: при равенстве меньше цена или
  время соответственно, затем ключ формата. Дорогой формат не ставится
  в очередь, даже если по сегодняшнему абонементу урок бесплатен.
- Встроенная нейросеть [study-v1](../../../core/src/lab.rs) даёт для каждой
  строки оценку изменения и вероятности прироста **свыше 0,01**. Для
  критериев с точным ответом используется проверяемая сортировка, не
  предсказание. Прогноз на момент вопроса может не совпасть с исходом
  следующего хода; он не причина допуска или роста навыка.
- `notes` — до 12 непроверенных числовых записей самого героя, например
  `[{"format":"video","minutes":1,"price_minor":1}]`. Противоречия явно
  указываются по номерам, а не заменяют первоисточник. Житель не ставит
  спорный совет в очередь. При энергии ниже 20 также отказывается.
  Сторонние досье и несуществующие адреса неразличимы. Смена локального
  `--actor` — привилегия владельца, а не авторизация удалённого пользователя.
- [Запись](../../../core/src/assistant/ledger.rs) использует текущие часы,
  `SavedReplay`, одну транзакцию и ровно один штатный `effects` на принятую
  операцию. Нет новой валюты или журнала. Сложность одного запроса линейна
  по журналу мира. Локальная привязка к файлу, заголовку, версии, времени,
  вопросу и герою; перенос файла требует нового просмотра. Контрольные суммы
  против случайной порчи, не подпись против владельца БД. Ни заметки, ни
  полный вопрос, ни прогноз не записываются в квитанцию. На общей выдаче
  HTTP/WS скрыты и квитанция, и связанный с ней субъект; сам факт хода R6
  позже идёт обычным путём игры.
- [Консоль](../../../core/src/bin/aiworld-assistant.rs): только два явных
  режима, максимум 8192 байта структурированного ввода. Нет обёртки,
  которая исполняет текст. При конфликте записи заново проверьте исходную
  команду с тем же ключом; для нового действия получите свежий снимок.

## Наборы проверки

В продолжение команд выше. Для отдельной исходной сборки в полной
копии должны быть доступны коммиты; при необходимости заранее получите
их через `git fetch --no-tags origin <SHA>`. Проверки офлайн.

```sh
BASE=5f3e190d7498f94ad6a0635a7e2181822f46b224
L=lab/internet-2027/138-assistant
git worktree add --detach "$T/base" "$BASE"
(cd "$T/base" && cargo build --locked --target-dir "$T/stock" -p aiworld-core --bin aiworld)
cargo test --locked --target-dir "$T/current" -p aiworld-core --lib --test assistant138
cargo test --locked --target-dir "$T/current" -p aiworld-server --lib events_db
for batch in pilot holdout fresh; do
    python3 "$L/verify.py" --stock "$T/stock/debug/aiworld" --core "$BIN/aiworld" \
      --assistant "$BIN/aiworld-assistant" --out "$T/$batch" --batch "$batch"
done
sh "$L/join.sh" "$T/holdout"
```

Для независимого повтора `fresh` используйте новую копию, новый каталог
результатов и пустые профили, а не предыдущий `$T/game.db`.
[Контроль](verify.py) сохраняет `tasks.jsonl` и `weeks.jsonl`. Правильный
ответ задают начальные тарифы R6 на 01.01.2019 без пропуска и собственные
ограничения задачи. Не делайте вывод об интеллекте в произвольном диалоге
из совпадения с этой узкой проверкой. Для №64 и №96 [стык](join.sh)
собирает отдельное дерево и использует только выбранные SHA из протокола.
