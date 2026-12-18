# 246 · локальная LoRA на исходной Qwen3-4B-Instruct-2507

**Опыт заблокирован; реального дообучения не было.** Готов автономный
локальный пакет. Ни «до/после», ни метрик качества, ни адаптера, ни
применённых игровых действий не получено. Мы не повторяли случайную мини-сеть.
Квитанция для №248: [handoff.json](handoff.json). Никаких внешних заданий,
платежей, изменений игры, слияния или выпуска.

## Что фактически проверено

1. Прочитаны задание и RUN/SOURCES, рецепт TRAINING.md, форматы и ограничения
   №226/227/228. Зафиксированы SHA и хеши в [manifest.json](manifest.json).
   В №226 — 40 допустимых для отбора синтетических train-строк (20 семей) и
   16 validation (8 семей). Другие строки, предпочтения, неразрешённые и
   отложенные задания не загружаются. В том числе не используем №203 и открытые
   12/192. №227 — случайная миниатюра; №228 — упаковка миниатюры, не исходная 4B.
2. №245 передал 12 реальных генераций малой открытой серии и 8 текстов
   открытой серии из 192 (1 ошибка, 183 не начато). Это CPU Q4_K_M GGUF,
   другой runtime и представление весов. **Это не база сравнения для
   обучения оригинальной сети в FP32** и не разрешённый учебный материал.
   Читались метаданные, объединения этих примеров с обучающими не было.
3. В рабочей среде: физическая память 10 206 448 KiB; при осмотре доступно
   1 896 636 KiB; на диске рабочей копии оставалось около 130 MiB.
   CUDA-устройства не обнаружены; эта версия пакета CUDA не использует.
   Для оригинальной модели нужно **8 044 982 000 байт** трёх safetensors,
   **8 060 896 487 байт** со всеми служебными файлами
   в суммарном манифесте (всего 10 файлов). Веса не скачивались. Уменьшение
   резервов, вытеснение чужих процессов, аренда или перенос на Kaggle запрещены.
4. 27 проверок стандартной библиотеки: точные входы и их реальные схемы,
   семейства/миры/пары переводов, подмена датасета, пропущенная семья в
   заключении, неполная область аудита, повреждение хеша, целиком исключённая
   validation, GGUF вместо оригинала, отказ по RAM/диску, маскирование,
   отказ от обрезки и вызов обоих входов без допуска. Это **проверка пакета,
   а не измерение PyTorch, VRAM, модели или качества текстов**.
5. Независимая проверка №242 обнаружила, что ответ с двумя `intent` в исходном
   SHA `15bf126387d3673f3edb8eff79b4a22a048b25ac` получал отметку «валидная форма»:
   стандартный парсер оставлял последнее значение. Теперь повтор ключа
   отвергается, даже если значения совпадают, ключ записан через Unicode-escape
   или находится во вложенном объекте. Обычный однозначный ответ проходит.
   Сырые невалидные ответы всё равно остаются наблюдениями, а не исчезают из отчёта.
6. №242 также выявил недоступный вне рабочей копии pin №236. Перепроверен
   опубликованный [#183](https://github.com/maxbzd/AI-World/pull/183),
   SHA `4840ee6be0faa34f67b94b170c31c7c0e3aba914`: совпали модель, её ревизия
   и 10 файловых блокировок. Упаковщик теперь считывает только этот точный
   локальный Git-объект, сверяет SHA-256 текста и AST-литералы, не исполняет
   исходник и ничего не загружает из сети. При недоступном пине, изменённом
   источнике или несовпадающих блокировках архив не создаётся.

## Сборка с точных снимков, без ручного переноса датасетов

На доверенной машине с **уже полученными** Git-объектами. Если их нет,
остановиться; автоматическое получение из сети во время воспроизведения не
является частью пакета. Никакой установки окружения или весов не выполняется.
Из каталога этой работы, в чистом окружении Linux с Python 3.12:

```sh
set -eu
umask 077
export GIT_NO_LAZY_FETCH=1 GIT_TERMINAL_PROMPT=0
MID=9d59662d68e4cc377d0df9992c330931567fdbb7
TMP=$(mktemp -d)
mkdir "$TMP/data"
for split in train validation; do
  git -C "$REPO" -c protocol.allow=never show "$MID:lab/mind-benchmark/226/$split.jsonl" > "$TMP/data/$split.jsonl"
done
python3 -B packet.py data --data "$TMP/data"               # 0: 40/16, NOT cleared
DATA246="$TMP/data" python3 -B -m unittest -v test246     # 0
python3 -B bundle.py "$TMP/data" "$TMP/246.zip" --repo "$REPO" # 0; prints SHA-256
python3 -m zipfile -e "$TMP/246.zip" "$TMP/offline"
(cd "$TMP/offline" && python3 -B -m unittest -v test246)  # 0, transport verified
(cd "$TMP/offline" && python3 -B packet.py run --data data) # expected 2, no model loaded
```

The local Git object store also needs the exact published #236 blob and commit above.
The ZIP contains the two source-locked JSONLs, code, SHA locks and reports.
No model, credentials, unrestricted inputs, hidden records or runnable network
transport. An archive hash is not an authorization. Verify delivery SHA via
the Draft, and build locally rather than invoking a downloaded third-party ZIP.

## Gates for a separate local run

* Dedicated, trusted, already-permitted **Linux CPU** with one thread reserved,
  **32 GiB available RAM**, at least **2 GiB free writable disk in addition to**
  the complete original model, private 0700 output parent, externally imposed
  **1,800 s** wall deadline (including preparation) and sufficient local CPU
  quota. Internal compute reserve is 2 GiB; CPU FP32 allocations alone are
  approximately 15 GiB. The 32 GiB admission floor and 2 GiB output floor
  are **conservative requirements, not measured peaks or a promise of fit**.
  Recheck co-tenancy and enforce the host's memory limit. No OOM retry.
* Local Python 3.12 environment: torch 2.6.0 (CPU), transformers 4.57.3,
  tokenizers 0.22.2, safetensors 0.6.2, jinja2 3.1.6, compatible NumPy and
  ordinary transitive dependencies. No PEFT/cloud SDK is needed. Do not install
  on the working host automatically. Isolate networking at the OS boundary;
  offline flags are not an operating-system firewall.
* A flat read-only directory containing **only the ten pinned original model
  files** from `Qwen/Qwen3-4B-Instruct-2507@cdbee75f17c01a7cc42f958dc650907174af0554`
  in [snapshot.json](snapshot.json). Source: №236 pinned file manifest;
  large files and most metadata use SHA-256, merges/vocab use Git blob SHA-1.
  Materialize literal files; links, unknown files, alternate shards, GGUF and
  binary pickle weights are rejected. No trust_remote_code or network lookup.
* **An independent custodian must clear both exact splits**, family, translations,
  source-world lineage and semantic overlap against public 12/192 and independent
  held-out material. №226's internal checks do not certify this; №229 only
  demonstrated a protocol, not clearance for this packet. No closed prompt, key,
  answer, private hash map or reason identifying a hidden item goes here.
  The receipt fields below are a contract, **not** an actual receipt. Custodian
  sends its SHA-256 by an independently authenticated local route. Do not
  generate or approve a receipt as the trainer. The SHA protects integrity,
  not authorship. No actual clearance is currently known.
  - `schema="246-clearance-v1"`, `input_sha256` is the exact train and validation
    hash dictionary from manifest; `coverage=["open12","open192","held_out","translations","world_ancestry","semantic_equivalence"]`.
  - `verdict="cleared_after_exclusions"`, `exclude_families` and
    `remaining_reviewed` enumerate the existing opaque #226 family IDs once,
    without overlap or omission. Remove all translations and all rows descended
    from an excluded source world. Require at least 32 training rows and one
    validation pair; reduced denominators stay visible in the intent/receipts.
    The #226 validation set is disjoint development data, not a blind exam.
* Actual original baseline is generated **before the optimizer is created**,
  on all independently cleared validation prompts using unadapted CPU FP32
  from the verified shards. If it cannot return comparable text for every
  validation observation, stop. Raw generations from the Q4 backend must
  never satisfy this gate.

## Command only on an eligible host, after the separate decision

```sh
cd "$TMP/offline"
# OUT is a new ABSOLUTE directory under an existing trusted 0700 parent.
# REVIEW_SHA comes from the independent custodian, not from re-hashing REVIEW here.
set -- --data data --snapshot "$ORIGINAL" --review "$REVIEW" --review-sha "$REVIEW_SHA" --out "$OUT" --isolated-local-cpu
timeout -k 5s 1800s python3 -B packet.py preflight "$@"   # 0 or 2 (no model)
timeout -k 5s 1800s python3 -B packet.py run "$@"         # 0 only for complete.json
```

Run in an OS-isolated, owner-controlled process; no automatic scheduling. The
training invocation rechecks hashes and gates. Deadline, resource refusal,
non-finite loss/gradient, empty output, schema mismatch and truncation of the
**training target** stop the attempt. The JSON-shape metric for free generation
does not assert semantic correctness; malformed generation remains an observation.
If externally killed (124/137) or failed (2 or Python error), no completed
experiment can be claimed; retain partial observations/errors and shell exit.
For an interrupted, still-authorized local job with time remaining **inside the
original deadline** and a verified committed optimizer checkpoint, use the exact
same arguments plus `--resume` on the same trusted private directory. Never
resume unknown/expired runs or untrusted checkpoints. No retry after OOM.

## What the candidate trainer measures, only if the previous gates pass

Training data, independent review digest, source hashes and experiment profile
are bound before training. Serialized target is the four-field #226 object.
Prompt/answer are constructed separately: mask every system/user/assistant
prefix token with -100; supervise the entire answer and EOS only. Reject
overlength with split/language/intent; do not silently truncate or discard.
One epoch, 4–5 effective steps for 32–40 rows, accumulator 8, microbatch 1,
full-response max length 1,024; rank 8, alpha 16, dropout .05, q/v in all 36
text layers; AdamW lr .0001, clip 1, linear decay, seed 246; never QLoRA or a
random network. Save optimizer/scheduler/CPU RNG/next row after each step;
perturb an adapter parameter and reload checkpoint at step two in the four-step
probe. Every prefix of at least four steps is required for completion.

Every generation uses greedy decoding, cap 96 new tokens. Compare base, adapted,
adapter disabled, and fresh reloaded adapter on the *same ids and tokens*.
Record every training row loss and token count, gradient norms, time and stop
reasons. Require unchanged base fingerprint, no gradient on base, non-zero
finite adapter gradients/change, exact disabled control and exact reload.
`complete.json` links private per-case reports and records peak RSS and elapsed
time. A short validation CE or schema change is **not** evidence for general
intelligence, real-world utility or in-game execution. No game integration.
Most importantly: **these numerical paths have not run on a real 4B here**.

Rollback: this folder is not imported by the app. Ignore this Draft and keep
the game/baseline unchanged. For a local complete run start the original without
installing the adapter; `disabled.json` compares that control on the same cases.
No private destination was approved for persistent weights. No adapter exists
in this run (lifetime: zero). Future artifacts/checkpoints stay on the dedicated
private temporary volume only for the authorized session; the operator must
discard that volume at session end. The trainer does not promise secure erasure
or mount lifecycle management. Never upload model bytes, checkpoints, optimizer
states or raw private data to this repository, and never publish a real result
from the existence of this packet alone.
