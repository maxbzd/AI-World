# №104 · Один ответ, одно место

[Draft PR #98](https://github.com/maxbzd/AI-World/pull/98) →
ai/internet-2027 · [Протокол](PROTOCOL.md) · [Контракт №107 / №141](CONTRACT.md)
· [Измерения и ограничения](RESULTS.md)

Вымышленный мир R6, локальный Desktop. Житель публикует небольшую страницу
без фирмы. Другой житель по точной ссылке видит выпуск, роль, цену,
время, кому станет доступен ответ и порядок отзыва. Владелец может
изменить условия. Бронь создаёт запись в расписании обоих, не посещение.
Заказ — подтверждённое намерение, не продажа. **Деньги не списываются**.

## Проверить глазами

Работать только с отдельным профилем. Нужны установленный Rust/Cargo,
Python 3.11+, Playwright с локальным Chromium для UI-проверок. Из корня
репозитория в bash:

```bash
set -eu
export CARGO_PROFILE_DEV_DEBUG=0 CARGO_PROFILE_TEST_DEBUG=0 CARGO_INCREMENTAL=0
export CARGO_BUILD_JOBS=1
tmp=$(mktemp -d)
export CARGO_TARGET_DIR="$tmp/target"
export AIWORLD_BINARY="$CARGO_TARGET_DIR/debug/AIWorld"
lab=lab/internet-2027/104-forms
cargo build --locked -p aiworld-app
AIWORLD_HOME="$PWD" AIWORLD_SOCIAL=OFF AIWORLD_FORMS=1 "$AIWORLD_BINARY" --data "$tmp/profile"
```

1. Создать обычный локальный мир на 16 жителей, seed 104001. Не запускать
   автоход. В досье взрослого вымышленного жителя №1 открыть «Формы и
   запись» → «Войти в режим Бога» → «Создать страницу». Указать
   «Вечер керамики», 12345 копеек, завтрашний вечер и 45 минут.
   «Проверить публикацию» → «Подтвердить».
2. Открыть «Ссылка на это издание» в другой вкладке. Наблюдение бесплатно
   и ничего не записывает. Выбрать №2, войти в режим Бога, проверить
   условия. Не подтверждать. От владельца изменить цену на 12346 и
   опубликовать. В старом окне подтвердить старую цену: ожидать отказ,
   а не оплату или автоматическую подмену выпуска.
3. «Все страницы» → проверить уже новые условия за №2 и за №3 в
   разных вкладках. После первого подтверждения второй видит конфликт.
   Обновить страницу владельца. Проверить «Расписание и ответы» у
   владельца и записавшегося. Выйти из режима Бога: личные данные
   исчезают. Вновь открыть мир. Отозвать бронь за №2; №3 может
   занять место только после нового подтверждения.
4. Аналогично проверить заявку с ролью, анкету об интересах, голос
   из двух вариантов, заявку на 1–9 единиц товара. Голос — только
   в личной истории голосовавшего и в общем счётчике.
   Термин «анонимность» здесь не подразумевается: оператор владеет
   SQLite и по малой группе можно делать выводы.

## Повторить проверки

Сначала закрыть Desktop. Путь CHROMIUM нужен только для внешней установки
браузера; он не указывает на живой пользовательский профиль. Ни один из
сценариев не использует реальные аккаунты или платные модели. Все
временные игры создаются заново.

```bash
cargo test --locked --workspace --lib --bins -- --test-threads=1
cargo test --locked -p aiworld-core --test forms104 -- --test-threads=1
for n in 104001 104002 104003 104501 104502 104503; do
  FORMS_SEED="$n" cargo test --locked -p aiworld-core --test forms104 \
    measure::assigned_pairs -- --exact --nocapture --test-threads=1 > "$tmp/trace-$n.log"
done
for n in 104001 104501; do
  python3 "$lab/check.py" "$tmp" "$n" > "$tmp/pairs-$n.jsonl"
  python3 "$lab/journey.py" "$n" --shots "$tmp/shots-$n"
  python3 "$lab/components.py" "$n"
done
python3 "$lab/baseline.py" > "$tmp/off.jsonl"
cmp "$lab/legacy.jsonl" "$tmp/off.jsonl"
python3 "$lab/check.py"
node --check viewer/app/forms/forms.js
rustfmt --edition 2024 --check core/src/forms/mod.rs core/tests/forms104.rs server/src/forms.rs "$lab/bridge.rs" "$lab/joint.rs"
git diff --check 5f3e190d7498f94ad6a0635a7e2181822f46b224 HEAD
```

Старые профили: использовать оригинальный бинарник R6, не выключенный
новый. Отдельная копия для каждого seed. Проверка завершает только
созданный ею процесс Desktop на временном профиле.

```bash
git worktree add --detach "$tmp/old" 5f3e190d7498f94ad6a0635a7e2181822f46b224
(cd "$tmp/old"; CARGO_TARGET_DIR="$tmp/legacy-target" cargo build --locked -p aiworld-app)
export AIWORLD_LEGACY="$tmp/legacy-target/debug/AIWorld"
AIWORLD_BINARY="$AIWORLD_LEGACY" python3 "$lab/baseline.py"
python3 "$lab/recovery.py" 104001
python3 "$lab/recovery.py" 104501
```

Совместное **ядро**. Отдельный каталог обязателен. Не применять к
рабочему миру и не использовать как сервер. Скрипт не делает слияния
или изменения рабочих веток. Перед запуском получить именно
зафиксированные SHA, повторная сборка использует их напрямую.

```bash
git fetch origin bbd2eb8b5303f1bf03f07ca97df45d8e76129bd0 \
  cecf59ed282840a0f1580a3e5c0981c8fc394854 1dcf61eedc342431489bbd8a74a573050c7deeef
python3 "$lab/joint.py" "$tmp/joint"
(cd "$tmp/joint"; CARGO_TARGET_DIR="$tmp/paired-target" cargo build --locked -p aiworld-core --example joint104)
for n in 104001 104002 104003 104501 104502 104503; do
  "$tmp/paired-target/debug/examples/joint104" "$tmp/joint-$n.db" "$n"
done
```

## Отключить и откатить

Без AIWORLD_FORMS=1 нет кнопки и API возвращает 404. Уже записанные
события воспроизводятся той же версией приложения; отключение не
отменяет бронь и не удаляет квитанции. Чтобы вернуться к старому R6,
восстановить прежнее приложение **и нетронутую копию до эксперимента**.
Не передавать старому бинарнику новое сохранение, не чистить журнал
вручную. Никакой автоматической интеграции в обычную игру.

[Дополнение: проверенный переход №101 → №102 → №104](SOURCE-LINK.md).

[Нативное прикрепление существующей формы из редактора №102](ATTACH.md).
