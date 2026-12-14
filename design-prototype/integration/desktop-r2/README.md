# AI World · Desktop R2

Один патч для **чистой копии** AI World на коммите `baf7050efa3c7a346de0c929912dfc392110dcfe`. Не ставьте его поверх предыдущего набора патчей. Это исходники интерфейса, не установщик и не замена движка.

46 файлов в `app/ui` и `viewer` (25 изменено, 21 добавлен). Включены меню, Студия, Atlas B.1, сцена, навигация, город, Reading A, Economy C, короткие переходы, World Motion V5.1, статистика R2a и режим Бога V5. Порядок 10 слоёв и их пересечения указаны в [LAYERS.txt](LAYERS.txt). Не включены Two-Futures, Parallel и отдельные поправки resident-status/reopen-filters.

## Применение · Linux

Сохраните комплект отдельно от исходников. Выполняйте в корне **новой чистой копии** репозитория. Подставьте абсолютный путь к комплекту:

```bash
set -eu
KIT=/absolute/path/to/desktop-r2
test "$(git rev-parse HEAD)" = baf7050efa3c7a346de0c929912dfc392110dcfe
test -z "$(git status --porcelain)"
(cd "$KIT" && echo 'b7f20b0c9e01a5d0dff27311d77fdf6a56a29d06aa4126420f9c6541ac6a55d4  AIWorld-Desktop-R2.patch' | sha256sum -c -)
git apply --check --whitespace=nowarn "$KIT/AIWorld-Desktop-R2.patch"
git apply --whitespace=nowarn "$KIT/AIWorld-Desktop-R2.patch"
sha256sum -c "$KIT/SHA256SUMS.txt"
```

Должны совпасть все 46 хешей. В некоторых проверенных файлах есть пустая строка в конце. Не используйте `--whitespace=fix`: это изменит байты. Для строгой предварительной проверки вместо первой команды `git apply` можно использовать `git -c core.whitespace=-blank-at-eof apply --check --whitespace=error-all "$KIT/AIWorld-Desktop-R2.patch"`.

## Запуск в отдельном профиле

Нужны полные ресурсы исходной игры, Rust/Cargo и Python 3. Штатный скрипт упаковки удаляет прежнюю папку назначения, поэтому ниже используется **только новая временная папка**. Не передавайте папку игры или своих сохранений.

```bash
cargo build --locked -p aiworld-app --bin AIWorld
RUN="$(mktemp -d)"
python3 scripts/stage_app.py target/debug/AIWorld "$RUN/game"
mkdir "$RUN/profile"
printf '%s\n' '{"mode":"mock","keys":{},"check_updates":false,"paid_ok":false}' > "$RUN/profile/settings.json"
AIWORLD_HOME="$RUN/game" "$RUN/game/AIWorld" --data "$RUN/profile" --port 0
```

## Что проверено

На существующем Linux-бинарнике AIWorld с отдельными тестовыми мирами без ключей моделей: запуск из меню, редактирование жителя, вход в мир, восемь нижних вкладок, биржа без котировок, шесть разделов статистики, черновик изменения возраста в режиме Бога, два нажатия Esc, выход в меню и «Продолжить». Отмена не изменила мир, дату и номер последнего события; при возврате заставка не повторилась. Проверены обычное и сокращённое движение. Все 46 файлов совпали по SHA-256 при получении с локального сервера.

Это проверка основного маршрута на Linux, не полный аудит всех действий, 3D-рендеринга, платных моделей или Windows. Бинарник, сохранения и ресурсы проекта в комплект не входят.
