# №73 · Карта, камера и восстановление контекста

[План до изменения кода](protocol.md) · [Результаты и ограничения](results.md)

## Что проверить вручную

1. В **тестовом** мире на несколько дней остановите автопрогон. Откройте
   «3D-город → Камера → День жителя». Выберите человека и дату, затем «Дом»
   и событие. Точка — район, а не подтверждение визита в конкретное здание.
2. При показе дня покрутите колесо: показ должен встать на паузу. Закройте
   дневник, чередуйте «Улица», «Квартал» и «С высоты», войдите в интерьер
   и вернитесь на улицу. Сравните тот же ракурс до и после.
3. Проверьте «Весь город» и «Панорама», затем Майдан с дождём и снегом.
   Включите системное уменьшение движения и снова пройдите день. На месте
   должна быть склейка без дуги. При настоящей потере контекста есть
   сообщение и кнопка **Перезагрузить карту**: это ручной запасной путь,
   который перезапускает только карту, а не симуляцию.
4. При отключённом WebGL 2 ожидается **2D**: реальная обзорная текстура
   именно выбранного города, перетаскивание, приближение и сброс. В игре
   открывайте «День жителя» прямо из нижнего меню. Без 3D нет погоды,
   транспорта, вращения и интерьеров. Отдельный HTML без мира не читает
   дневник. Это не замена 3D при наличии WebGL 2.

## Повторение

Из чистой копии ветки №73. Node 24, Python 3.12, Playwright для Python
с Chromium, Pillow, Rust/Cargo. Прогоны использовали **одну** сборку
настольного приложения для обеих контрольных версий и изменений интерфейса:
app, server, core, Cargo.lock и модель города совпадают. Сервер запускается
на loopback, использует отдельный временный каталог, MockMind и отключённую
проверку обновлений. В настоящие миры заходить не нужно.

Команды ниже разделяют два профиля: **стандартный** запуск и отдельную
сравнимую серию на **CPU 0** (Linux, util-linux, процессор 0 доступен).
Код smoke, флаги WebGL и тайм-ауты в обоих случаях одинаковые. Не переносите
результат одного профиля на другой. Сценарий записывает ненулевой код
стандартного прогона, продолжает остальные проверки и возвращает этот код
в конце. Отказы неизменённых баз также сохраняются в stock.json.

~~~sh
set -eu
export PYTHONDONTWRITEBYTECODE=1
# Если Chromium установлен вне Playwright, укажите реальный путь к бинарнику:
# export CHROMIUM=/path/to/chromium-headless-shell
LAB=lab/world-v6/73-render
PRE=lab/world-v5/59-city
OLD=86012594a125a26329bc48994f3e4eafa3d65279
PIN=03ad7374a9e96aee5c1fedd96c0c4b43c7543d9e
OUT=$(mktemp -d)
echo "$OUT"
git worktree add --detach "$OUT/old" "$OLD"
git worktree add --detach "$OUT/city" "$PIN"
git diff --exit-code "$OLD" "$PIN" -- app core server Cargo.lock viewer/data
git diff --check "$PIN"...HEAD
CARGO_PROFILE_DEV_DEBUG=0 CARGO_INCREMENTAL=0 cargo build --locked -j2 -p aiworld-app
EXE=$PWD/target/debug/AIWorld
node --test --test-concurrency=1 "$PRE"/*.test.mjs "$LAB"/queue.test.mjs
node scripts/atlas/interiors.mjs
node scripts/atlas/addresses.mjs
for task in detail buffers streets traffic; do node "scripts/atlas/$task.mjs"; done
python3 "$LAB/test_shader_sources.py" -v
python3 "$LAB/handles.py" . "$OUT/handles.json"
python3 "$LAB/programs.py" "$OUT/city" "$OUT/programs-59.json"
python3 "$LAB/programs.py" . "$OUT/programs.json"
# Отдельная синтетическая проба планировщика. Настройки только во временных cwd.
python3 "$LAB/driver.py" > "$OUT/driver.ndjson"
# Прямой отрицательный контроль намеренно НЕ проходит: Three + сырой GLSL ES 3 на WebGL 1.
# Проверьте, что это именно ошибки компиляции/линковки, не ошибка запуска браузера.
python3 "$LAB/programs.py" "$OUT/city" "$OUT/legacy-programs.json" --webgl1 || echo "inspect legacy-programs.json"
python3 "$LAB/fallback.py" "$OUT/flat"
python3 "$LAB/fallback.py" "$OUT/flat-webgl1" --webgl1
python3 "$LAB/fallback.py" "$OUT/flat-app" --exe "$EXE"
python3 "$LAB/fallback.py" "$OUT/flat-app-webgl1" --webgl1 --exe "$EXE"
# Прошлые ошибки оставляем видимыми, в том числе код возврата и stdout исходного скрипта.
for dir in old city; do
  python3 "$LAB/probe.py" "$EXE" "$OUT/$dir" "$OUT/default-$dir" --mode smoke || echo "inspect default-$dir/stock.json"
  taskset -c 0 python3 "$LAB/probe.py" "$EXE" "$OUT/$dir" "$OUT/stock-$dir" --mode smoke || echo "inspect stock-$dir/stock.json"
done
standard_rc=0
python3 "$LAB/probe.py" "$EXE" . "$OUT/default" --mode smoke || standard_rc=$?
echo "default rc=$standard_rc"
taskset -c 0 python3 "$LAB/probe.py" "$EXE" . "$OUT/stock" --mode smoke
taskset -c 0 python3 "$LAB/measure.py" "$EXE" "$OUT/before" --root "$OUT/city"
taskset -c 0 python3 "$LAB/measure.py" "$EXE" "$OUT/after" --before "$OUT/before"
# Контроль потери неподвижного кадра: те же проверки для старой и новой копии.
taskset -c 0 python3 "$LAB/loss_control.py" "$EXE" "$OUT/city" "$OUT/loss-old" || echo "inspect loss-old/loss.json"
taskset -c 0 python3 "$LAB/loss_control.py" "$EXE" . "$OUT/loss-new"
taskset -c 0 python3 "$LAB/recovery.py" "$EXE" "$OUT/recovery"
taskset -c 0 python3 "$LAB/recovery.py" "$EXE" "$OUT/fresh" --fresh
taskset -c 0 python3 "$PRE/scenarios.py" "$EXE" "$OUT/day" recheck
git worktree remove "$OUT/old"
git worktree remove "$OUT/city"
echo "$OUT"
(exit "$standard_rc")
~~~

Для полного текста GL и исходников неудачной программы при необходимости
отдельно выполните **до удаления worktree**:
~~~sh
python3 "$LAB/probe.py" "$EXE" "$OUT/city" "$OUT/trace" --mode trace
# Ещё одна диагностика. В отличие от trace не вставляет между вводами снимки экрана.
taskset -c 0 python3 "$LAB/observe.py" "$EXE" "$OUT/city" "$OUT/observed"
~~~

В observe.py обёрнут только Browser.new_page, чтобы навесить слушатели
до загрузки. Она возвращает ту же страницу, динамически запускается
исходный скрипт с теми же проверками. После неуспешного запроса LINK_STATUS
наблюдатель читает журнал и стадии GLSL; Three получает исходный результат.
Файлы .glsl для разбора остаются рядом с observed.json. Порядковый
номер файла — индекс вложения, не тип шейдера. Для отказавшей программы
сопоставьте поле sha256 по отдельности для обеих стадий с результатами
programs.py. Если несколько программ имеют одинаковую стадию, не называйте
материал по ней одной. Этот прогон не является зачётом штатного smoke.

Режим smoke запускает неизменённый scripts/smoke_kyiv.py в отдельном процессе.
В копии stdout для публикации сокращены пути до каталога проекта и Playwright.
Таймауты и настройки исходного теста не меняются. На общей машине
можно запускать лабораторный замер через GNU `timeout -k 10s 480s python3 …`:
срабатывание означает **неполный** замер. Внутри Python сигнал не гарантирует
немедленного выхода из браузерного readback. Диагностика отдельно допускает
до 300 с на навигацию и 240 с на снимок, чтобы локализовать блокировку.
Режим trace — другой прогон: фиксирует стадию и наблюдает только запросы
LINK_STATUS, не меняет результат WebGL. Выгружает полный текст сообщений и
исходники не связавшихся программ отдельно. programs.py использует реальные
шейдеры и минимальные объекты Three на 1×1 **без отрисовки города**; этот
контроль не подменяет ни одного штатного теста. У сценариев нет прав на
изменение истории; журнал и его чтение остаются из №59.

**Откат проверки**: закройте тестовое приложение. В чистом рабочем каталоге
переключитесь обратно на закреплённую версию (команда ниже), затем заново
откройте карту. Схема сохранений не менялась.

~~~sh
git switch --detach 03ad7374a9e96aee5c1fedd96c0c4b43c7543d9e
~~~

`taskset -c 0` перед python3 — ограничение диспетчера
CPU для всех дочерних процессов, не замена SwiftShader и не один поток
драйвера. Если есть лимит на непрерывный замер, запускайте отдельный
процесс для каждого города (те же размеры, семплы и критерии):

~~~sh
for city in kyiv london warsaw; do
  taskset -c 0 python3 "$LAB/measure.py" "$EXE" "$OUT/$city-pre" --root "$OUT/city" --city "$city"
  taskset -c 0 python3 "$LAB/measure.py" "$EXE" "$OUT/$city-post" --before "$OUT/$city-pre" --city "$city"
done
~~~

Блок запускается **до** `git worktree remove`. Сравнение из неполного
`metrics.json` исключено: проверяйте `complete`, в том числе после прерывания.
