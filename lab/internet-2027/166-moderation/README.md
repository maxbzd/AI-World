# №166 · Совет клуба

**AI World, локальная симуляция. Эксперимент выключен по умолчанию.**
Это рабочий путь через ядро и консоль владельца отдельной копии, а не
новая кнопка Desktop, приложение реальной соцсети или автономный агент.
Работает с уже существующими клубами R6, только с вымышленными доступными
совершеннолетними. Не передавайте чужие сохранения, личные данные или ключи.

- [Протокол до настройки](PROTOCOL.md) · [Результаты и передача №171](RESULTS.md)
- [Draft PR #130](https://github.com/maxbzd/AI-World/pull/130) в
  `ai/internet-2027`. База `5f3e190d7498f94ad6a0635a7e2181822f46b224`.
- До испытания остановите другие процессы, изменяющие тот же мир. Пользуйтесь
  только копией. Старая сборка не знает события `moderation_v1`.

## Путь владельца с нуля

Linux, из корня репозитория. Нужны Rust/Cargo, Python 3 с SQLite.
Ни одна команда не требует модели, доступа к реальной площадке или оплаты.
Сначала сборка и свежий мир (дальше переменные используются в том же shell):

```sh
L=lab/internet-2027/166-moderation
B="${CARGO_TARGET_DIR:-target}/debug"
D="$(mktemp -d)"
cargo build --locked -p aiworld-core --bins --example moderation166
"$B/aiworld" new --db "$D/original.db" --seed 16631 --residents 16
"$B/aiworld" fork --db "$D/original.db" --out "$D/club.db"
export AIWORLD_MODERATION=1
"$B/examples/moderation166" "$D/club.db" owner
"$B/aiworld-moderation" --db "$D/club.db"
```

`owner` создаёт штатными действиями три клуба и разыгрывает выборы, заметку и
цитату. Это **назначенная подготовка только свежего тестового мира**.
`state.quote` в ответе — номер спорного размещения в клубе 3.
Другие режимы примера: `prepare` заканчивается сразу после выборов, `full` на
отдельной новой копии сам доводит маршрут до смены команды, восстановления
и отзыва оригинала. Публикации и жалобы не генерируются в обычном ходе мира.

Ниже короткий сценарий для созданной выше копии. Каждое обращение —
отдельный процесс. Сначала читатель №7 увидит запись. №4 оспорит её,
№5 снимет, №3 обжалует, №6 восстановит. №8 состоит в клубе цитаты,
но не имеет доступа к первоисточнику. Перед подтверждением записи
проверьте номера, владельца и действие; это вмешательство в режиме Бога.

```sh
export B D
python3 - <<'PY'
import json, os, subprocess
cli = [os.environ["B"]+"/aiworld-moderation","--db",os.environ["D"]+"/club.db"]
def status():
    return json.loads(subprocess.check_output(cli))
world = status()["world_id"]
def call(actor, kind, **fields):
    cmd = cli + ["--resident",str(actor)]
    if kind in ("wall","case"):
        data = dict(world_id=world, query=dict(kind=kind,group=3,**fields))
    else:
        s = status()
        data = dict(world_id=world, actor=actor, group=3, request_id="demo-"+kind,
                    expected_revision=s["revision"], expected_minute=s["at_minute"],
                    action=dict(kind=kind,**fields))
        cmd.append("--intervene")
    r = json.loads(subprocess.check_output(cmd,input=json.dumps(data).encode()))
    if "data" in r:
        return r["data"]
    if not r["accepted"]:
        raise RuntimeError(r["reason"])
    return r["event_ids"][0]
q = call(7,"wall")["items"][0]["event"]
case = call(4,"report", item=q, complaint="off_topic")
assert call(7,"wall")["items"] and not call(8,"wall")["items"]
call(5,"decide", case=case, finding="outside_topic")
assert not call(7,"wall")["items"]
call(3,"appeal", case=case)
call(6,"review", case=case, finding="on_topic")
assert call(7,"wall")["items"] and not call(8,"wall")["items"]
print(json.dumps(call(3,"case",case=case),ensure_ascii=False,indent=2))
PY
```

Сценарий рассчитан на один запуск на подготовленной копии. Если ответ
потерян, отправляйте **те же байты запроса**, не получайте новую ревизию
поверх старого `request_id`. Для следующего нового действия нужны свежие
`world_id,revision,at_minute` и новый идентификатор запроса. При `busy`
время не перематывается: дождитесь следующего свободного отрезка в самой
симуляции. Перечитайте карточку при смене команды или мира.

## Что разрешено

- Без `--resident` возвращаются границы текущего файла. С `--resident ID`
  и без `--intervene` разрешены только запросы: `clubs`, `wall`, `item`,
  `desk`, `case`. Форма `{"world_id":"…","query":{"kind":"wall","group":3}}`.
  Списки до 40 строк, `after` — последний полученный номер клуба или события.
  Чтение не создаёт событий или голосов. Закрытый объект не отличается по
  ответу от отсутствующего. Модератор не получает текст без допуска к источнику.
- Председатель предлагает единый набор из 2–8 разных участников и политики
  `original_only` или `cited_welcome` (`nominate`). Нужно строго больше
  половины голосов доступных взрослых членов, включая право голоса
  председателя и кандидатов (`ballot` с `proposal`, `approve`). Смена состава
  требует нового предложения. Первичный номер предложения — версия устава.
- `note` публикует текст; `quote` ссылается на номер исходной заметки другого
  клуба, не копирует текст и не передаёт права. Участник может отозвать свою
  запись (`withdraw`) или скрыть/вернуть её только себе (`personal` с `hidden`).
  Правила применяются при разборе, это не предварительная цензура.
- `report` / `cancel` до решения. Два разных основания не блокируют друг
  друга, повтор по тому же основанию после решения не открывает новое дело.
  По `repost`: `original` только для оригинала; `no_reposts` (снять) или
  `cited` (оставить) по версии устава на момент публикации цитаты. По
  `off_topic`: оценка выбранного модератора `on_topic` или `outside_topic`.
  Русское объяснение берётся из решения, не из свободного текста от модели.
- `decide` — первое решение. `appeal` может подать проигравшая сторона:
  автор снятого размещения либо заявитель при отказе. `review` — один
  пересмотр другим нейтральным членом **действующей** команды. Нельзя судить
  свою жалобу, свою запись или цитату собственного оригинала. При нехватке
  нейтральных участников дело ждёт новых выборов, а не одобряется автоматически.
- Время: 1 минута за голос, личный фильтр, отзыв или отмену, 3 за цитату,
  жалобу или апелляцию, 5 за предложение или заметку, 10 за решение или
  пересмотр. Лимит 60 минут на человека в сутки, без пересечения полуночи.
  Это проверка доступности R6 и запись занятости в `life::Path`, не замена
  глобального планировщика. Прямых денежных списаний нет.

## Повтор и откат

```sh
unset AIWORLD_MODERATION
"$B/aiworld" report --db "$D/club.db" --sample 0
cargo test --locked -p aiworld-core --test moderation166 -- --test-threads=1
cargo test --locked -p aiworld-core --lib -- --test-threads=1
cargo test --locked -p aiworld-server --lib -- --test-threads=1
git worktree add --detach "$D/base" 5f3e190d7498f94ad6a0635a7e2181822f46b224
CARGO_TARGET_DIR="$D/stock" cargo build --manifest-path "$D/base/Cargo.toml" --locked -p aiworld-core --bin aiworld
for sample in pilot held clean; do
  python3 -B "$L/verify.py" "$B" "$D/stock/debug/aiworld" "$sample" > "$D/$sample.jsonl" || exit 1
done
```

`verify.py` не принимает путь к сохранению: создаёт временные старые профили
оригинальным бинарником, проверяет целостность и снимает показатели Linux.
Для контрольного повтора на чистой копии заново соберите **кандидат**
в отдельном каталоге из проверяемого SHA и запустите `clean` там.
Отключение запрещает новые команды и чтение консоли, но не стирает историю:
новая версия всё ещё умеет открывать созданный ею мир. Для возврата на старую
версию откройте именно нетронутый `original.db`. Не удаляйте отдельные строки
SQLite. Сама база и её полная выгрузка — привилегированный архив владельца,
не публикация для участников клуба.

## Временная проверка №89 и №119

Требуются Git-объекты двух PR. Для неглубокого клона сначала получите их
ветки PR. `join.py` сверяется с полными SHA из протокола, собирает новый
каталог из коммита, не применяет патчи к вашей рабочей копии. Временная
склейка только для ядра и испытаний, не запускайте её как сервер.

```sh
git fetch --no-tags origin refs/pull/85/head refs/pull/113/head
python3 "$L/join.py" "$D/joint" HEAD
(cd "$D/joint" && CARGO_TARGET_DIR="$D/joint-build" cargo build --locked -p aiworld-core --example moderation166joint)
AIWORLD_MODERATION=1 "$D/joint-build/debug/examples/moderation166joint" "$D/joint-trials"
```

Граница эксперимента: проверка `#89 State::open/search/prepare/apply`
через временный `Gate` для одной ссылки и вымышленных тестовых аккаунтов.
Чтение пересекает живые допуски `#166 Host::read` и `#119 Session::view`
на одной ревизии. Состояние личного фильтра №89 в памяти стенда, это
не перенос его аккаунтов, журнала и уведомлений в основную игру.
