# №107 · Штатный переход из №101 к прикреплённой форме

[Draft #109](https://github.com/maxbzd/AI-World/pull/109). Этот повтор
закрывает только прежнюю необходимость вставлять клиентские правки в
браузер №101. **Общая приёмка февраля остаётся заблокированной.**

## Входы и неизменный Desktop

[Полный манифест](manifest-browser-native.json): №101
[Draft #87](https://github.com/maxbzd/AI-World/pull/87) на
`c489569cae0e1bef38f7efb83c16c2e2f7454a9e`. Исполняемый код №101
не отличается от `46520df4d02be63612d35775ff34ede2008c0d01`.
№102 `2ea6f52b3ceb0e9dc3ea063aa905c236d8b0559e` и №104
`301e55c94ed8b87bad9bcc0131b243a8e9abe7d8`, остальные пины без изменений.

От `b214a9f` до нового №101 в исполняемой части изменились ровно
четыре статических файла: browser.css, form-links.js, page.js и
view.js в viewer/app/browser. Сборщик `--browser-native` **не
применяет ни одной** из пяти старых клиентских правок. Собранный
каталог viewer/app/browser совпадает побайтово с `git archive`
для нового SHA. В режиме повторения нет даже альтернативной
копии клиента `107-stock-browser` или перехвата модулей в тесте.

Любой из путей core, app, server, data, .cargo, Cargo.toml, Cargo.lock
и providers.toml совпадает с уже собранным деревом [нативного
Attach](NATIVE.md). Использованы те же Desktop SHA-256
`36a2b6334b39e62a19c28792cc829d9f0b63aca2f2a78ee28a97fc0f03855cb4`
и оператор синтетики
`c057beafb67c736e50596c73ba7d3a3778629be0c826133ff711cb3a0b851726`.
Хеши повторно проверены. Пересборки Rust не было.

**Что остаётся на сервере.** Смонтирован опубликованный read-only стык
№104 `forms_browser_link.rs`: после адресного разрешения он проверяет
точный публичный выпуск №102 и возвращает ограниченные указатели
`linked_forms`. Связь опубликованной страницы с формой пишет
штатная команда Attach. Старый клиентский адаптер не участвует;
серверное соединение всё ещё нужно. Это не утверждение, что три
раздельные ветки уже слились в обычный исходный Desktop.

## Проверка маршрута

Новые миры, 390 и 1440 px. Временный оператор создаёт игровой сайт,
его адрес, черновик и автономные формы. Штатный редактор публикует и
прикрепляет существующие формы; у подготовки нет прямой записи связей.
Штатный №101 открывает страницу по .sim и проверяет действие перед
переходом, форма №104 показывает условия и принимает заявку только
после явного подтверждения.

На нажатии проверяется порядок реальных запросов: **тот же**
`follow` → анонимное чтение одной карточки формы с точным
world_id/page_id/version/source_seq → повторный `follow` той же
закреплённой ссылки → локальная навигация. Первое открытие карточки
не меняет журнал. Дальше этот же прогон проверяет новую цену,
отзыв согласия, отзыв выпуска, защиту от старого ответа при смене
мира и перезапуск с обеими квитанциями. Это целевой повтор, не
повторный подсчёт 38 ранее пройденных Node-тестов.

## Повтор

Linux, Python 3.12, Playwright Python 1.62.0, Chromium 156.0.8078.129.
Нужны запиненные объекты Git, как в [нативном повторе](NATIVE.md#повтор).
Из корня чистой копии:

```bash
D="$PWD/lab/internet-2027/107-webcheck"
T="$(mktemp -d)"
python3 "$D/assemble.py" --native "$T/baseline"
python3 "$D/assemble.py" --browser-native "$T/current"
git archive c489569cae0e1bef38f7efb83c16c2e2f7454a9e viewer/app/browser | tar -x -C "$T"
diff -qr "$T/viewer/app/browser" "$T/current/viewer/app/browser"
for p in app core server data .cargo Cargo.toml Cargo.lock providers.toml; do
  diff -qr "$T/baseline/$p" "$T/current/$p" || exit 1
done
test ! -e "$T/current/lab/107-stock-browser" || exit 1
```

Если уже есть проверенные бинарники от совпадающего дерева, укажите их
через `AIWORLD_BINARY` и соседний `examples/owner107` (и оставьте
каталог сборки оператора с синтетическим пакетом). Иначе соберите один
раз из `"$T/baseline"`: `cargo build --locked -p aiworld-app --bin AIWorld -p aiworld-core --example owner107`.
Папка с собственным Cargo target должна быть вне рабочих данных.
Выполните из `"$T/current"` с указанными `AIWORLD_BINARY` и
`CHROMIUM`; BASE требуется только при импорте общих тестовых
помощников и не используется на этом маршруте:

```bash
export BASE="$AIWORLD_BINARY" AIWORLD_PREVIEW=1 PYTHONDONTWRITEBYTECODE=1
python3 "$D/native.py" --browser-native --seed 107991 --shots "$T/screens" > "$T/live.jsonl"
# Проверить сохранённые результаты и подписи кадров из опубликованного отчёта:
python3 "$D/native_audit.py" --browser-native
python3 "$D/native_audit.py" --browser-native --month    # ожидается 2, BLOCKED
```
