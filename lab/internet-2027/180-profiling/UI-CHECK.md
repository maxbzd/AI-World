# Отдельная проверка входной точки игрока

Это воспроизводимый сценарий проверки, а не заявление, что Desktop ускорился.
В обычном Desktop с MockMind сервер устанавливает окно 0. Окно 5 у CLI и
режим P нельзя использовать для доказательства ускорения Desktop. Сравниваем
два запуска **одного** Desktop, J=0 и J=1; P в этом окне ничего не меняет.

Сборка из чистого checkout (движок зафиксирован на
`97ecd02810d6737cfa7927cb1a17de26d23a3d1c`):
```sh
L=lab/internet-2027/180-profiling
: "${SCRATCH:?empty scratch directory}" "${CHROMIUM:?local Chromium executable}"
export AIWORLD_PREVIEW=1
export CARGO_TARGET_DIR="$SCRATCH/candidate-target"
cargo build --locked -p aiworld-app --bin AIWorld
git show 250baa6dfe6281b90267d5b0e2422ade726ba0bd:lab/internet-2027/99-baseline/desktop.py > "$SCRATCH/reader99.py"
python "$L/player_smoke.py" "$PWD" "$CARGO_TARGET_DIR/debug/AIWorld" "$CHROMIUM" "$SCRATCH/reader99.py" "$SCRATCH/player" --seed 180193
```

Нужны Linux, Python Playwright, Chromium, настоящие viewer/ и app/ui/.
Тест создаёт одноразовые профили и синтетический мир через локальный API
(это не проверка редактора нового мира). В каждом профиле настоящий браузер
открывает меню, нажимает «Продолжить», находит «Прокрутить на неделю»
через Ctrl+K и получает реальный POST /api/run. Показанная дата должна
смениться с «1 января 2019» на «8 января 2019». Проверяются также часы,
события, успешные действия, остатки, содержимое публичного мира и полный
журнал SQLite через независимый читатель №99. Разные адреса мира допустимы;
содержимое сравнивается. Браузерные запросы к внешним хостам блокируются.
След успешного запуска: player.json, menu.jpg и after-week.jpg. Само
наличие скриншота не заменяет заполненные результаты обеих ветвей сравнения.

Отдельно desktop_joint.py проверяет закрытие и повторное открытие между
двумя неделями; его данные нельзя выдавать за проверку рендерера. В
совместной экспериментальной сборке исходники W должны соответствовать
точным blob №72 (server/src/lib.rs:
8f391efe8e9dc492c303949d25d4e6575692312a; server/src/run_tests.rs:
21624e2f629ee2dd11f6c3fc67df585321ac0fca). Это не сборка Windows,
не установщик и не принятие января/года.
