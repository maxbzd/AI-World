# №76. Как знакомиться, не назначая пар

[Результаты и проверка](REPORT.md) · [Исходный план](PROTOCOL.md) · [Второй опыт](PACE.md) · [События](results/trace.json) · [Команды](#повтор-опытов)

## Проверка владельца

1. Запустите тестовую копию в отдельном пустом каталоге (команды ниже).
   «Новая игра» → 24 жителя → код состава **762091**. «Новые романы»:
   исходно «Как раньше · R6». В этом режиме настройка даже не передаётся
   при создании, прежние миры продолжают жить по прежним правилам.
2. Выберите «По взаимному интересу». Оставьте встречи по общим увлечениям.
   «Только разнополые пары» выключено, пока его не выберет игрок. Для
   повторения теста интерфейса включите его и возможность вспоминать
   знакомых из других районов. «К персонажам» → начните игру без ручной
   правки досье. Проживите 60 суток. Приглашение возможно, но не гарантировано.
3. На паузе: «Мои миры» → открытый мир → «Отношения». Выберите
   «Выключены», снимите «Встречи по общим увлечениям» и сохраните.
   Закройте программу, откройте этот же тестовый мир. Проверьте режим
   на том же экране и продолжите ещё 14 суток. Старые записи остаются,
   новых пар не появляется. Обычные встречи, дружба и история **не**
   выключаются. Действующая пара может расстаться или перейти к браку.
   Для сравнения сделайте ветку мира до переключения.
4. Чтобы вернуть выбранный режим, на паузе явно восстановите переключатели.
   «Дольше знакомиться» увеличивает срок знакомства с 7–21 до 21–63 дней.
   «Реже приглашать на свидание» (второй тест, **764091**) оставляет
   обычный срок знакомства, но открывает для каждого инициатора в среднем
   один день из трёх. Переименование, повтор или загрузка не меняют
   доступность в тот же день. Это не квота на пары и не настройка
   готовности **отвечать**. У R6 нет перехода на новые правила задним числом.

[Новая игра](frames/new-world.jpg) · [Узкий экран, романы выключены](frames/mobile-off.jpg) · [Сохранено в мире](frames/saved-state.jpg)

**Ограничение совместимости:** в режиме «Как раньше · R6» не применяется
новый запрет пары родитель/взрослый ребёнок. Не используйте этот режим
как защиту от родственных пар. Для нового мира с проверкой родства
выбирайте любой из остальных режимов. Учитываются известные записи
родительства, а не догадки по имени или рассказу. Прошлые события и
сложившиеся пары не переписываются.

## Что добавлено

- [Модуль совместного дела](../../../core/src/relationships/common.rs):
  один вариант в недельном меню встроенных правил, а не событие по таймеру.
  До 24 записей хобби из досье, 16 поддерживаемых меток или один общий
  клуб. Тот же город, взрослые вымышленные участники, без подбора по
  личным предпочтениям. Проверяются оба ближайших бронирования по верхнему
  пределу длительности. Для повторения предпочтительно то же занятие с тем
  же человеком. После явки пауза минимум 6 суток, после неявки или
  третьей встречи 21. Обычный Meet оставляет время, поездку, неловкую
  встречу и неявку реальными возможными исходами.
- [Взаимность](../../../core/src/relationships.rs): не менее двух разных
  дней положительного обмена, последний в пределах 90 дней, ожидание от
  первого, интерес и порог близости каждого, затем штатное решение R6.
  Одиночество допустимо. После отказа 30 дней паузы в обе стороны,
  после разрыва 45 и заново копятся контакты. Не допускаются реальные
  люди, несовершеннолетние, общий известный предок, недоступность, другое
  партнёрство или вторая заявка в составном ходе. Студия может задать
  предысторию только через две согласованные стороны, не обходя ограничения.
- Дополнительное выражение интереса: максимум одна альтернатива, если
  случайный сосед не дал кандидата. Смотрим на готовность отправителя,
  не на ответ адресата. После паузы для **этой дополнительной** возможности
  нужен новый тёплый контакт. Обычное приглашение R6 с фильтром №48
  по-прежнему возможно после истечения паузы. Эти подсказки работают
  во встроенных правилах, не являются новым промптом для внешнего ИИ.
  Судья проверяет и запросы из других источников.
- [Хранение и API](../../../app/src/api/relationships.rs): все флаги
  в SQLite конкретного мира, а не в браузере. При чтении старого R6
  ничего не записывается, ключ лаборатории №48 читается с обеими новыми
  подсказками выключенными. При первой явной правке настройки и маркер
  записываются одной транзакцией. Неизвестный формат или утрата помеченной
  настройки останавливают открытие. Устаревшая форма не затирает другую
  настройку. Отдельного аудита истории **переключений** нет: текущее
  значение относится к будущим решениям, прошлые события не переписываются.
  Интерес, ожидание, порог восстанавливаются от исходного seed и id,
  история контактов из событий, а не из текста досье.

## Повтор опытов

Из корня **этой ветки** в отдельной копии. Linux, bash, Python 3.11+,
локально установленные Rust 1.100.1 и зависимости Cargo.lock.
Для теста интерфейса нужны Python Playwright и Chromium. Задайте
`CHROMIUM` путём к исполняемому файлу, если он не называется `chromium`.
Ключи не нужны. Вариант сборки для ограниченной памяти, не профиль дистрибутива.

```bash
set -eu
D=lab/world-v6/76-relationships
T=$(mktemp -d)
export CARGO_TARGET_DIR="$T/target" CARGO_BUILD_JOBS=1 CARGO_INCREMENTAL=0
export CARGO_PROFILE_RELEASE_LTO=false CARGO_PROFILE_RELEASE_CODEGEN_UNITS=256
export CARGO_PROFILE_RELEASE_OPT_LEVEL=1 CARGO_NET_OFFLINE=true RUST_TEST_THREADS=1
c76() { cargo --config profile.release.package.aiworld-core.opt-level=0 "$@"; }
c76 build --release --locked -p aiworld-app
c76 build --release --locked -p aiworld-core --example relationships
EXE="$CARGO_TARGET_DIR/release/examples/relationships"
APP="$CARGO_TARGET_DIR/release/AIWorld"
c76 test --release --locked -p aiworld-core --lib --test personal --test studio_next --test scale_replay --test relationships
c76 test --release --locked -p aiworld-core --test engine -- --exact \
  love_lives_form_break_and_are_counted_honestly rankings_dossiers_and_god_mode_work_and_replay \
  a_real_person_can_be_added_and_is_protected same_district_name_does_not_allow_a_conversation_across_cities \
  fork_continues_identically_unless_reseeded stop_and_resume_equals_one_long_run \
  families_grow_children_cost_money_and_estates_pass_on agenda_checkin_reaches_only_the_contact_and_never_transfers_cash \
  groups_form_and_bind_people
c76 test --release --locked -p aiworld-app --bin AIWorld
c76 test --release --workspace --locked
python3 -B "$D/test_run.py"
python3 -B "$D/run.py" owner --exe "$EXE" --workers 2 --out "$T/owner"
python3 -B "$D/run.py" pace-owner --exe "$EXE" --workers 2 --out "$T/pace-owner"
cmp "$D/owner/first.csv" "$T/owner/worlds.csv"
cmp "$D/owner/pace.csv" "$T/pace-owner/worlds.csv"
CHROMIUM=${CHROMIUM:-$(command -v chromium)}
python3 -B "$D/desktop.py" --exe "$APP" --browser "$CHROMIUM" --out "$T/regular" --seed 762091
python3 -B "$D/desktop.py" --exe "$APP" --browser "$CHROMIUM" --out "$T/frames" --seed 764091 --pace
```

Для проверки интерфейса и служебных команд запускайте из корня
репозитория, с браузером, указанным выше, и свободным localhost:18799.
Это отдельные сценарии проекта. Запуск с `env -i` не передаёт ключи.

```bash
mkdir "$T/demo"
for k in providers.toml data viewer app; do ln -s "$PWD/$k" "$T/demo/$k"; done
cp "$APP" "$T/demo/AIWorld"
env -i PATH="$PATH" HOME="$HOME" TMPDIR="$T" python3 -B scripts/smoke_app.py "$T/demo/AIWorld"
env -i PATH="$PATH" HOME="$HOME" TMPDIR="$T" CHROMIUM="$CHROMIUM" python3 -B scripts/smoke_studio_next.py "$APP"
```

Интерактивная проверка в новом каталоге без ключей. Не передавайте сюда
свой обычный профиль. Для повторного входа используйте тот же `$T/game`.

```bash
mkdir "$T/game"
printf '%s\n' '{"mode":"mock","check_updates":false}' > "$T/game/settings.json"
env -i PATH="$PATH" HOME="$T/game" AIWORLD_HOME="$PWD" "$APP" --data "$T/game" --no-browser --port 31876
# В браузере: http://127.0.0.1:31876/menu/#new
```

Расширенная проверка с неизменённым предшественником в другом worktree.
Для каждой серии нужен ещё не существующий выходной каталог.
Не запускайте несколько Cargo-сборок в один target одновременно.

```bash
BASE=b585133fb3e12fe931af9c99dfe0e8f66b4f4dd7
git worktree add --detach "$T/old" "$BASE"
OLD=lab/world-v5/48-relationships
(cd "$T/old" && CARGO_TARGET_DIR="$T/original-target" python3 -B "$OLD/run.py" series --validation --workers 2 --offline --out "$T/original")
for f in worlds.csv results.md examples.json; do cmp "$T/original/$f" "$T/old/$OLD/validation/$f"; done
python3 -B "$D/run.py" historical --exe "$EXE" --workers 2 --out "$T/history"
python3 -B "$D/run.py" study --exe "$EXE" --workers 2 --out "$T/study"
python3 -B "$D/run.py" reserve --exe "$EXE" --workers 2 --out "$T/reserve"
diff -ru "$D/historical" "$T/history"
diff -ru "$D/results" "$T/study"
diff -ru "$D/reserve" "$T/reserve"
python3 -B "$D/previous.py" "$T/old"
git worktree remove "$T/old"
```

**Откат механик:** выключить новые романы и совместное дело в открытом
тестовом мире. Для чистого R6 создать **другой** мир «Как раньше · R6».
Откат кода: закрыть тестовое приложение и использовать отдельную сборку
`git worktree add --detach "$T/before" "$BASE"` в отдельном пустом профиле.
Не открывайте новые миры старым бинарником: он не умеет соблюдать флаги.
Не удаляйте ключи SQLite; для сравнения до и после используйте копии.
