# №115 · Основания

[Draft PR #137](https://github.com/maxbzd/AI-World/pull/137) ·
[До настройки](PROTOCOL.md) · [Проверяемые входы](manifest.json) · [Решение по кварталу](RESULTS.md)

**Не включено по умолчанию.** Инспектор для владельца локального вымышленного сохранения. Не клиент сторонней соцсети. Это снимок на момент выгрузки, а не возможность выполнить действие. Поиск по нему не создаёт чтение, не доказывает источник решения и не обращается к интернету. При изменении мира закройте старый снимок и выгрузите новый. Не передавайте личный JSON, храните его вне публичных каталогов Viewer и Desktop.

## Посмотреть своё сохранение

1. Выйдите из игры. Используйте копию закрытого вымышленного мира. Не заменяйте базу данных выводом команды. В корне этой ветки, в отдельном пустом каталоге для вывода:
   ```sh
   umask 077
   out=$(mktemp -d)
   cargo build --locked -p aiworld-core --example knowledgecheck
   target/debug/examples/knowledgecheck /path/to/world.db > "$out/public.json"
   target/debug/examples/knowledgecheck /path/to/world.db --owner-reader 4 > "$out/reader.json"
   ```
   Второй вызов требует ID выбранного живого вымышленного персонажа вместо 4. Без флага личная часть даже не сериализуется. Выгрузка только через локальный CLI, **не** HTTP. Полная проверка штатным SavedReplay в одной read-only транзакции. Профиль с реальными людьми, будущий источник, незавершённая Студия или неподдерживаемая версия не допускаются. Лимит 400 недавних открытых публикаций R6, 4 МиБ на снимок. Если для видимого основания не хватает предка, отказываем, а не дописываем его. Не используется на закрытых площадках.
2. Откройте `viewer/app/knowledgecheck/index.html` в Chromium, либо в запущенном локальном Desktop с этими файлами Viewer перейдите на `/#/social?knowledgecheck=1`, затем **Открыть снимок оснований**. Отдельная вкладка не привязана к активному миру и не получает файл автоматически. Выберите **Открыть снимок**, укажите созданный JSON. Проверьте идентификатор мира, минуту и срез. Последние восемь символов в шапке — краткая метка конкретной выгрузки, не ID игрового мира.
3. Найдите тему или №1, откройте запись. Esc возвращает к тому же месту. В личном файле выберите **Личные основания**. История #80 показывает только подтверждённые подписки с источником. Неизвестно ≠ житель не читал. Ветка №112 добавляет чтение, решение и поправку с авторской связью. В базе её типов нет, поэтому для такого сохранения нужна временная сборка ниже. Индекс 50 — разногласие, не вероятность. Есть отдельная квитанция «подписался»; один текст или индекс сами по себе подписку не создают. Сведения о выборе поиска сохраняются **только в измерении стенда**, не в обычной игре.
4. Нажмите **Закрыть**. Удалите только созданные вами снимки, если они больше не нужны. Не кладите их в репозиторий. Для отключения не добавляйте параметр, не запускайте инструмент. Схема и данные игры не менялись; нет миграции или фоновой службы. Не переносите мир с экспериментальными квитанциями в старый Desktop. Для отката экспериментального сценария оставьте его БД в тестовом каталоге, откройте старую копию.

## Повторить независимый прогон

Linux, Rust/Cargo из проекта, Python 3.12+, Playwright и Chromium (задайте путь в `CHROMIUM`, если используется не браузер Playwright), Node 24. В полном чистом checkout PR и **отдельном** пустом рабочем каталоге (не внутри checkout). Эксперименту нужны точные SHA, а не новые головы PR. `git fetch` ниже — только получение исходников, при наличии объектов его можно пропустить. Выходные папки не должны существовать. Отключение assert запрещено.

```sh
set -eu
L=lab/internet-2027/115-knowledgecheck
tmp=$(mktemp -d)
base=5f3e190d7498f94ad6a0635a7e2181822f46b224
git fetch --no-tags origin "$base" $(python3 -c 'import json,sys; print(*[x["sha"] for x in json.load(open(sys.argv[1])).values()])' "$L/manifest.json")
node --test "$L/basic.test.mjs"
python3 -B "$L/assemble.py" "$tmp/joint"
node "$L/quarter.mjs" "$tmp/joint" | cmp - "$L/evidence/quarter.json"
mkdir "$tmp/base"
git archive "$base" | tar -xC "$tmp/base"
export CARGO_BUILD_JOBS=1 CARGO_INCREMENTAL=0 CARGO_PROFILE_DEV_DEBUG=0
(cd "$tmp/base" && cargo build --locked -p aiworld-core --bin aiworld && cargo build --locked -p aiworld-app)
cargo build --locked -p aiworld-core --example knowledgecheck
(cd "$tmp/joint" && cargo build --locked -p aiworld-core --bin aiworld --example knowledge115 --example knowledgecheck)
for phase in pilot holdout; do
  folder="$tmp/$phase"
  sample=115001; if [ "$phase" = holdout ]; then sample=115501; fi
  python3 -B "$L/run.py" --phase "$phase" --output "$folder" --work "$tmp/joint" \
    --stock "$tmp/base/target/debug/aiworld" --candidate "$tmp/joint/target/debug/aiworld" \
    --reader "$tmp/joint/target/debug/examples/knowledgecheck" \
    --base-reader "$PWD/target/debug/examples/knowledgecheck" \
    --driver "$tmp/joint/target/debug/examples/knowledge115"
  python3 -B "$L/history.py" "$folder/$sample" "$tmp/base/target/debug/aiworld" "$PWD/target/debug/examples/knowledgecheck" "$tmp/joint"
  python3 -B "$L/browser.py" "$folder"
  python3 -B "$L/desktop.py" "$tmp/base/target/debug/AIWorld" "$PWD" "$folder/$sample"
done
```

Сравните `public.json`, `unread.json`, `owner.json` в `$tmp/holdout/115501`. Публичная поправка есть и в непрочитанной копии. Строки `runs.jsonl` привязывают найденные цели, время, чтения и решение к журналу самого сохранения. В реальном ходе состояние A/A проверяется по всем строкам, а не только итоговому хешу. Повторные выгрузки получают новые метки, замеры времени зависят от машины.

Исходники: `core/examples/knowledgecheck.rs` — read-only проекция через штатное ядро; `viewer/app/knowledgecheck/` — проверка и экран; одна регистрация в `viewer/app/pages/social.js`. Под `lab/` находятся только стенд, результаты и инструкции. Никакой код из соседних веток в PR не внесён. Оба исполняемых файла со старыми и новыми типами нельзя подменять друг другом; не переиспользуйте один каталог сборки с неизменными временами файлов без проверки содержимого.
