# №101 → №102 · открытие страницы в браузере мира

Обновление существующего [Draft #87](https://github.com/maxbzd/AI-World/pull/87) после независимой
[приёмки №107](https://github.com/maxbzd/AI-World/pull/109). Изменены только браузер R6 и проверки.
Страница открывается по внутреннему адресу, если два источника подтвердили **тот же выпуск**.
Старый пост остаётся постом. Нет разрешения по общей нумерации или отображения последнего выпуска
вместо закреплённого.

## Повтор без интеграционной ветки

- [Стенд №107](https://github.com/maxbzd/AI-World/blob/2ae6cbf3183c9da1e40ef99ce1c00a0d7de8e959/lab/internet-2027/107-webcheck/assemble.py)
  нужен как отдельный checkout `2ae6cbf3183c9da1e40ef99ce1c00a0d7de8e959`
  с Git-объектами из его `manifest.json`. Он собирает точный №102
  `1dcf61eedc342431489bbd8a74a573050c7deeef`, №100
  `adbee3f6a642a713d0453d8220cc146ef2ecaa34` и №92
  `ffd1e4fff2e7849c6f606fe2f1fa59bc06268d8e`. Остальные пины читай там же.
  Штатный ограничитель №107 оставлен; действия владельца выполняет
  `owner107` только на остановленном синтетическом сохранении с маркером.
- Сторона №102 читает публичный `Sim::read_builder → Directory::open` по
  **world_id / site_id / page_id / version**. До выдачи в UI клиент проверяет тело,
  повторно делает `follow` с полным закреплённым Link, затем сверяет активный мир.
  Запросы идут через loopback текущего R6, без заголовка редактора.
- Для проверки до исправления нужен нетронутый результат сборки №107
  (её манифест уже пинит исходный №101 `31baae5cb57d9b99adec5421f6098c998dc1c49c`).
  Для исправления подставь **только** папку `viewer/app/browser/` из новой ветки.

```sh
# Актуальная ветка №101, отдельная чистая копия №107, внешний временный каталог.
B101=$PWD
B107=/path/to/checkout-107
TMP=$(mktemp -d)
export CARGO_TARGET_DIR="$TMP/target" CARGO_INCREMENTAL=0 CARGO_BUILD_JOBS=1
export CARGO_PROFILE_DEV_DEBUG=0 PYTHONDONTWRITEBYTECODE=1
export AIWORLD_PREVIEW=1 AIWORLD_BUILDER=1
node --test lab/internet-2027/101-browser/{model,page102}.test.mjs \
  scripts/overview/stories.test.mjs lab/world-v6/80-social/trail.test.mjs
python3 "$B107/lab/internet-2027/107-webcheck/assemble.py" "$TMP/joint"
cd "$TMP/joint"
cargo build --locked -p aiworld-app --bin AIWorld -p aiworld-core --example owner107
export AIWORLD_BINARY="$CARGO_TARGET_DIR/debug/AIWorld" OWNER107="$CARGO_TARGET_DIR/debug/examples/owner107"
D=$B101/lab/internet-2027/101-browser
# Если Chromium не установлен Playwright, задай CHROMIUM=/path/to/chromium.
python3 "$D/page102.py" --before --seed 101290
cp -R "$B101/viewer/app/browser/." "$TMP/joint/viewer/app/browser/"
python3 "$D/page102.py" --seed 101290
python3 "$D/page102.py" --seed 101320 --shots "$TMP/screens"
```

Ветка №101 сама не включает №92/100/102. Скрытый владелец закрывается серверным
ограничителем №107; клиент не публикует имя, ID или контакты владельца и не
исправляет сырые данные чужого API. Не проверены форма №104, редактор и Windows.
Видимая вкладка перечитывает страницу на переходе, восстановлении или обновлении;
пассивная проверка проверяет только мир, а не отзыв всех выпусков на сервере.
