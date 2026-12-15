# AI World · №37 · какая модель справляется с игрой

Из корня репозитория, Python ≥3.11, **одна команда**, без интернета, аккаунтов, сборки и зависимостей:

```sh
python3 -B lab/world-v3/37-model-eval/run.py
```

Она проверяет корпус и протокол ошибок, сохранённые ответы и порядок пар, связывает их с результатами разбора в реальном приложении, расшифровывает авторскую разметку и **заново** считает [метрики](metrics.json) с побайтовой сверкой. Это реплика анализа, а не новые вызовы или работа симуляции. Из каталога лаборатории: `python3 -B cases.py` печатает введённые случаи с эталонными ограничениями, `python3 -B metrics.py` — расчёт без сверки, `python3 -B blind.py` — лист без идентификаторов моделей. Для Windows можно заменить `python3` на `py -3.12`.

- [Ответ и рекомендации](REPORT.md), [путь в студии, обязательные поля, источники](STUDIO.md), [инвентарь поставщиков](PROVIDERS.md).
- [Предварительный протокол](PROTOCOL.md), [замороженные хеши](freeze.json), [рубрика](RUBRIC.md). [Корпус](cases.py) и [начальные анкеты](data/before.json) вымышлены. Ни пользовательских сохранений, ни живых ключей. Модели A/B в слепом листе не следует отождествлять с режимами прямого вызова и дозаполнения.
- [Локальные ответы](data/local.jsonl) — реальные генерации, [неудачный первый запуск](data/preflight.jsonl) — транспорт отдельно, `data/fills.jsonl` — только фактически вызванные дополнительные ответы (пустой файл при нуле). [Вердикты приложения](data/desktop.jsonl) — воспроизведение на имитаторе HTTP поверх локальных генераций. [Негативные пробы](data/probes.json) — **отдельные** искусственные ответы, формат строки: случай, режим, разрешение, HTTP, вызовы. [Видимые изменения](data/ui.jsonl) — отдельное воспроизведение отображения. [Отобранные пары](data/examples.jsonl) не раскрывают имена моделей. [Авторская оценка](data/review.tsv) не голосование людей.
- Схема `metrics.json`: `primary` без повторов; `with_repeats` с ними; `all_calls` один раз на каждый HTTP-запрос за всё исследование моделей, включая прерванный старт, без имитатора. В редакторе `preview` означает **ответ сервера с полями**, `false_preview` — непригодный из таких ответов. Только `ui.visible` отражает показ изменившихся значений: интерфейс не рисует совпадающее имя. `paired`: 10 — успех только qwen05, 01 — только qwen15, 00/11 — оба результата одинаковы. Разность qwen05 минус qwen15, семейства равновесны; `loo_range` — минимум/максимум при исключении одного **целого** семейства. `analyst` — отдельная разметка и пересечение с технической пригодностью. Задержка режима — сумма времени его сетевых попыток, без воспроизведения и запуска приложения. Стоимость null — неизвестно или не определена.
- База/цель `ai/world-v3-lab`, SHA `ffea26bf1d591f755dfac710df14bd9778a676d4`; отдельная ветка `ai/world-v3-37-model-eval`. Игру и другие лаборатории не изменяет. Стенд не должен входить в поставку.

## Сверка с кандидатом №26 без повторного инференса

Испытано на Linux x64 (Python 3.12.16, rustc 1.100.1, Playwright 1.62.0, Chromium 158.0.8127.0). Нужны локально установленный Rust с зависимостями проекта, Python c Playwright (он импортируется общим тестовым помощником игры), установленный Chromium для UI. Не переносите ключи из основного профиля. Ниже — из корня репозитория с уже полученным объектом кандидата. Команды требуют отдельный чистый каталог и изолированный временный профиль приложения. Не использовать свои игровые миры. При смене SHA не накладывать одну ветку на другую.

```sh
set -eu
LAB="$PWD/lab/world-v3/37-model-eval"
CANDIDATE=379fed83f12f7ed9c58a40473b996f5cbbbf45a5
WORK="$(mktemp -d)"
GAME="$WORK/candidate"
git worktree add --detach "$GAME" "$CANDIDATE"
export CARGO_TARGET_DIR="$WORK/target"
export CHROMIUM=/usr/bin/chromium  # подставьте свой абсолютный путь
export PYTHONDONTWRITEBYTECODE=1
(cd "$GAME" && cargo build --locked --offline -p aiworld-app)
EXE="$WORK/target/debug/AIWorld"
cd "$LAB"
python3 desktop.py "$GAME" "$EXE" "$WORK/requests.json"
python3 collect.py freeze "$WORK/requests.json" "$WORK/recheck.json"
cmp freeze.json "$WORK/recheck.json"
python3 probe.py "$GAME" "$EXE" --browser
python3 feasible.py "$GAME" "$EXE"
python3 replay.py "$GAME" "$EXE" data/local.jsonl data/fills.jsonl "$WORK/desktop.jsonl"
cmp data/desktop.jsonl "$WORK/desktop.jsonl"
python3 ui.py "$GAME" "$EXE" data/local.jsonl "$WORK/desktop.jsonl" "$WORK/ui.jsonl"
cmp data/ui.jsonl "$WORK/ui.jsonl"
(cd "$GAME" && python3 -m lab.cast_quality check && python3 scripts/smoke_studio_voice.py "$EXE")
```

Если объект кандидата ещё не получен, сначала `git fetch origin 379fed83f12f7ed9c58a40473b996f5cbbbf45a5`. Для следующего кандидата подставить SHA **только** в CANDIDATE и заранее получить его. Повторить в новом WORK. При различии манифеста не смешивать ответы; проверить различия request/условий и запустить отдельное исследование. При изменении только вердикта сохранить различие и просмотреть вручную. Для первого рассмотренного SHA №26 `0a6cd12e8884b55ae3347bb1385d939940de6892` используется `python3 voice26.py "$GAME" "$EXE"` вместо устаревшего smoke (см. отчёт). Для №16 и второго №26 это не требуется. Ещё две контрольные серии: из GAME выполнить `python3 scripts/studio16_cases.py "$EXE" --split dev` и затем с `--split control`. Команда `python3 providers.py "$GAME/providers.toml"` восстанавливает таблицу; `--presence` лишь проверяет заполненность предписанных средой слотов подключений, ничего не отправляет и не подтверждает работоспособность сервиса.

## Воспроизвести локальный эксперимент заново (не обязательно для проверки)

Вне репозитория, без изменения игровых весов, подготовить официальные файлы. Не использовать внешнее API; `launch.py` слушает только loopback, `collect.py` не принимает произвольный адрес, отключает прокси и переходы по HTTP-перенаправлениям. Запросы — синтетические; не подставлять личные данные. Запуск ниже **не перезаписывает** опубликованные результаты.

| Модель / двоичный файл | Ревизия и источник | SHA-256 |
|---|---|---|
| qwen05 · Qwen2.5 0.5B Instruct Q4_K_M | [GGUF 9217f5d](https://huggingface.co/Qwen/Qwen2.5-0.5B-Instruct-GGUF/tree/9217f5db79a29953eb74d5343926648285ec7e67) | `74a4da8c9fdbcd15bd1f6d01d621410d31c6fc00986f5eb687824e7b93d7a9db` |
| qwen15 · Qwen2.5 1.5B Instruct Q4_K_M | [GGUF 91cad51](https://huggingface.co/Qwen/Qwen2.5-1.5B-Instruct-GGUF/tree/91cad51170dc346986eccefdc2dd33a9da36ead9) | `6a1a2eb6d15622bf3c96857206351ba97e1af16c30d7a74ee38970e434e9407e` |
| llama.cpp, архив llama-b13331-bin-ubuntu-x64.tar.gz | [b13331](https://github.com/ggml-org/llama.cpp/releases/tag/b13331), 9a576d607 | `08fc96b1721f3ab3126757ed58be1ffee2761411e1b2e439040fad1b5098e3cf` |

Файлы `qwen2.5-0.5b-instruct-q4_k_m.gguf` и `qwen2.5-1.5b-instruct-q4_k_m.gguf` положить в WEIGHTS. Проверяются обе контрольные суммы; архив движка проверять перед распаковкой. Условия распространения и использования — у авторов; эти файлы не поставляются. Ниже переменные LAB/GAME/WORK/EXE и запросы из предыдущего блока, SERVER — абсолютный путь к распакованному llama-server, его библиотеки рядом:

```sh
cd "$LAB"
python3 launch.py "$WEIGHTS" "$SERVER" collect.py collect "$WORK/requests.json" "$WORK/new.jsonl"
python3 launch.py "$WEIGHTS" "$SERVER" replay.py "$GAME" "$EXE" "$WORK/new.jsonl" "$WORK/new-fills.jsonl" "$WORK/new-desktop.jsonl" --live-fill
```

Последняя команда разрешает один вызов только при запросе fill со стороны игры. Новая серия — отдельное наблюдение. Не переносить субъективные оценки, старые токены и ошибки транспорта на новые ответы. Для машинного анализа новой серии в этом же каталоге:

```sh
python3 -B - "$WORK" <<'PY'
from pathlib import Path
import json, sys
from replay import read_rows
from score import evaluate
from metrics import technical
p = Path(sys.argv[1])
rows = evaluate(*(read_rows(p / n) for n in ("new.jsonl", "new-desktop.jsonl", "new-fills.jsonl")))
print(json.dumps(technical([x for x in rows if not x["repeat"]]), ensure_ascii=False, indent=2))
PY
```

Проверять не только скорость, но и точность: с другим процессором, сборкой, квантованием или нагрузкой не гарантируется тот же текст. Это не сетевой тест hosted-моделей. При появлении разрешённого удалённого доступа нужен отдельный бюджет и обезличенный договор полей: нельзя отправлять туда исходники, сохранения или этот перехват игровых запросов.
