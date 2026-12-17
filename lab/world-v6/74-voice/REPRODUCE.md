# №74 · Воспроизведение без пользовательских данных

Для личной пробы достаточно [шагов в README](README.md) и локального пакета. Ни синтезатор, ни игра, ни аккаунт поставщика речи для неё не нужны. Ниже техническая проверка. Не использовать реальные голоса, сейвы, ключи и каталоги основной игры.

## Подготовка

Используйте клон `ai/v6-74-voice` и отдельный старый клон на `13a2553e9200ca425020320f0fe857c15ab9b79b`. Команды выполняются в Bash из корня нового клона, выходные файлы вне него. Не проводите другие сборки, инференс или измерения в это время.

Проверялось в Linux x86-64, Python 3.12.16, Node 24.24.0, Chromium headless shell 156.0.8078.129, eSpeak NG 1.52.0, ffmpeg 7.1.6, OpenSSL. В изолированной среде Python установите `playwright==1.62.0 psutil==7.2.2 piper-tts==1.5.0 onnxruntime==1.23.2`. Сеть нужна на этапе получения открытых зависимостей и весов, не для самой локальной диктовки.

```bash
set -e
L=lab/world-v6/74-voice
D=$(mktemp -d)
OLD=/absolute/path/to/clean-13a2553e
TTS=/absolute/path/to/piper-fixtures
export CHROMIUM=/absolute/path/to/chromium-headless-shell
export OMP_NUM_THREADS=1 OPENBLAS_NUM_THREADS=1 MKL_NUM_THREADS=1
export PYTHONDONTWRITEBYTECODE=1
python3 scripts/voice-local-pack.py --download base --output "$D/base.awv"
python3 scripts/voice-local-pack.py --download small --output "$D/small.awv"
sha256sum "$D"/*.awv
```

В `$TTS` поместите четыре файла из [рецепта и SHA-256 №51](../../world-v5/51-voice/voice-local-report.md#воспроизведение): ru_RU-dmitri-medium и uk_UA-ukrainian_tts-medium (для каждого .onnx и .onnx.json). [Дмитрий](https://huggingface.co/rhasspy/piper-voices/tree/main/ru/ru_RU/dmitri/medium) и [украинский голос](https://huggingface.co/rhasspy/piper-voices/tree/main/uk/uk_UA/ukrainian_tts/medium), id 0, CPU, оба параметра шума синтеза 0, length_scale 0,95/1,08. Для eSpeak NG: штатные ru/uk, 159/134 слов в минуту. Паузы и отдельный шум описаны в [протоколе](PROTOCOL.md).

## Проверки без инференса

```bash
node --test scripts/voice-local-check.mjs scripts/voice-local-review.mjs
python3 scripts/voice-local-verify.py
python3 "$L/test_data.py"
python3 "$L/repeat.py" "$L/before.jsonl"
python3 "$L/verify.py" "$L"/first/{base,small,pauses,auto}.jsonl --sources piper
python3 "$L/verify.py" "$L"/results/{piper,espeak}-*.jsonl --details
python3 "$L/verify.py" "$L/results/check.jsonl" --set check --sources piper --arms ABC
python3 - <<'PY'
import json
from pathlib import Path
L = Path("lab/world-v6/74-voice")
def rows(paths):
    return {(r["arm"], r["n"]): r for p in paths for line in p.read_text().splitlines()
            if (r := json.loads(line))["source"] == "piper"}
x = rows(L / "first" / (n + ".jsonl") for n in ("base","small","pauses","auto"))
y = rows((L / "results").glob("piper-*.jsonl"))
assert x.keys() == y.keys() and len(y) == 144
for keys in [("pcm","samples"), ("errors","missed","blocked","segments"),
             ("digits_errors","digits_missed","offers","flags")]:
    print(keys, "changed", [k for k in x if any(x[k][f] != y[k][f] for f in keys)])
PY
```

`repeat.py` сравнивает с таблицей №51. `verify.py` проверяет охват, хеши и длины пар, ноль запросов, отказы, векторы потерь и суммы. В `missed` единица означает пропуск группы слов соответствующей позиции в TSV. `digits_*` показывает, что было бы при выборе всех доступных чисел, не оценивает действия человека. `total` и `asr` в мс, `rss` в МиБ, `segments` означает запланированные фрагменты (0 при отказе до ASR). В JSONL нет звука или расшифровок. Пересчёт этих файлов не заменяет инференс.

## Синтетический прогон

```bash
offline() { unshare --user --map-root-user --net python3 "$@"; }
offline "$OLD/scripts/voice-local-bench.py" "$D/base.awv" --split control \
  --piper-dir "$TTS" >"$D/old.jsonl"
python3 "$L/repeat.py" "$D/old.jsonl"

offline "$L/bench.py" "$D" --piper-dir "$TTS" --arms ABCM >"$D/piper.jsonl"
offline "$L/bench.py" "$D" --arms ABCM >"$D/espeak.jsonl"
offline "$L/bench.py" "$D" --piper-dir "$TTS" --arms ABC --set check >"$D/check.jsonl"
python3 "$L/verify.py" "$D"/{piper,espeak}.jsonl --details
python3 "$L/verify.py" "$D/check.jsonl" --set check --sources piper --arms ABC
```

Если `unshare` недоступен, запускайте на машине без выхода в интернет. Новый тестовый документ получает локальный HTML от Playwright, затем включается offline, а обращения к ресурсам модели обслуживаются в памяти Worker. Можно вызывать отдельно с `--arms A`, и т. д. Small запускался в две части: `--arms B --ids {1..18}`, затем `--arms B --ids {19..36}`. Сохраните в разные файлы и передайте проверке все части. Нельзя заменять оборванную серию другой моделью. Отличия между версиями синтезатора и ресемплера проверяйте по SHA-256 PCM.

## Реальная Студия, синтетический микрофон

```bash
export AIWORLD_HOME="$PWD" AIWORLD_NO_BROWSER=1 AIWORLD_MIND=mock
export CARGO_PROFILE_DEV_DEBUG=0 CARGO_INCREMENTAL=0
cargo build --locked -p aiworld-app
EXE="$PWD/target/debug/AIWorld"
python3 scripts/voice-local-smoke.py "$EXE" --pack "$D/base.awv" --piper-dir "$TTS"
python3 scripts/voice-local-smoke.py "$EXE" --pack "$D/base.awv" --piper-dir "$TTS" --no-keys
python3 scripts/smoke_studio_voice.py "$EXE"
python3 "$L/walk.py" "$EXE"
python3 "$L/walk.py" "$EXE" "$D/base.awv" "$TTS" --shots "$D/base"
python3 "$L/walk.py" "$EXE" "$D/small.awv" "$TTS" --plain --shots "$D/small"
```

Ограниченный профиль для этой проверки (включая отдельно собранный Desktop; не оценка скорости движка в оптимизированном выпуске):

```bash
export CARGO_TARGET_DIR="$D/target" CARGO_NET_OFFLINE=true
export CARGO_BUILD_JOBS=1 CARGO_INCREMENTAL=0 CARGO_PROFILE_RELEASE_DEBUG=0
export CARGO_PROFILE_RELEASE_CODEGEN_UNITS=16 CARGO_PROFILE_RELEASE_LTO=false
export CARGO_PROFILE_RELEASE_OPT_LEVEL=0 MALLOC_ARENA_MAX=2 MALLOC_TRIM_THRESHOLD_=131072
cargo --config 'profile.release.package.aiworld-core.codegen-units=256' build --offline --locked --release -j1 -p aiworld-app
EXE="$CARGO_TARGET_DIR/release/AIWorld"
export RUST_TEST_THREADS=3
cargo --config 'profile.release.package.aiworld-core.codegen-units=256' test --offline --locked --release --workspace -j1 --no-fail-fast
```

Для воспроизведения проверок интерфейса выше используйте этот `EXE` или стандартный debug. Офлайн-вариант требует заранее загруженного Cargo registry.

Здесь нужен локальный адрес 127.0.0.1; в сценариях используются временные миры. `smoke_studio_voice.py` имитирует облачную передачу на локальном стенде и не определяет качество распознавания Deepgram. Подготовку полного профиля на машине без ограничений заканчивают `cargo test --release --workspace`. Проверенные команды и отличия от стандартного профиля приведены в [отчёте](REPORT.md).

[Остановка и откат](README.md). Для полного возврата к исходному клиенту используйте отдельную копию, не сбрасывая правки в текущей: `git worktree add --detach ../AI-World-before-74 13a2553e9200ca425020320f0fe857c15ab9b79b`. Закройте вкладку новой версии, соберите старый клиент в той копии и укажите её как `AIWORLD_HOME`. При отказе модели или невозможности подтвердить хеш продолжайте вручную; запись не направляйте в другую службу.
