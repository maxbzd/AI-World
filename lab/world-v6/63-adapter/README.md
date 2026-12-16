# №63 · Что человек выбрал, а что отверг

Это лабораторный **классификатор** мотивов для [№45](../../world-v5/45-local/README.md), не новая игровая нейросеть. Вход — одно описание. Возможные ответы: A — наём, B — своё дело, C — не для заработка. Если исходных сведений недостаточно, **не применяйте** букву как решение. Четвёртого обученного класса «не знаю» здесь нет.

[Разбор результатов](REPORT.md) · [План до обучения, данные и лицензии](PROTOCOL.md) · [тренировка](train.tsv) · [контрольные пары](holdout.tsv). Вся работа в этой директории. Код R6, провайдеры, исходные веса и сохранения не меняются.

## Быстрая проверка

Из `lab/world-v6/63-adapter`, Linux x86-64. `corpus.py` требует только Python 3.11+ и проверяет разделение и хеши. С NumPy пройдут тесты вычислений, остановок, чтения параметров и целостности отчётов. Это **не** запуск модели. Метрики из [записи первого прогона](evidence.json) и отдельные ошибки можно проверить без NumPy.

```bash
python3 -B corpus.py
python3 -B score.py evidence.json
python3 -B audit.py evidence.json --case h06C
OPENBLAS_NUM_THREADS=1 python3 -B -m unittest -q
(cd ../../world-v5/45-local && python3 -B -m unittest -q)
```

## Полный опыт

Нужны g++ с C++17, Bash, GNU coreutils, tar, Python и NumPy (контроль: Python 3.12.16, NumPy 2.3.5, GCC 14.2). Скачивание разовое, явное, без учётных записей и платежей. Не нужны GPU, приложение, сервер или реальные анкеты людей. Указывайте только доверенные локальные файлы.

1. Создайте отдельную папку **вне Git**. Если файлы уже есть, укажите свои пути. Нужны [архив b13331 Ubuntu x64](https://github.com/ggml-org/llama.cpp/releases/download/b13331/llama-b13331-bin-ubuntu-x64.tar.gz), семь [заголовков той же версии](https://github.com/ggml-org/llama.cpp/tree/b13331) и [GGUF от Qwen](https://huggingface.co/Qwen/Qwen2.5-0.5B-Instruct-GGUF/resolve/9217f5db79a29953eb74d5343926648285ec7e67/qwen2.5-0.5b-instruct-q4_k_m.gguf). Для новой загрузки в Bash:

```bash
T=$(mktemp -d)
H="$T/headers"
L="$T/llama.tgz"
G="$T/model.gguf"
mkdir -p "$H/include" "$H/ggml/include"
for f in include/llama.h ggml/include/{ggml,ggml-cpu,ggml-backend,ggml-opt,ggml-alloc,gguf}.h; do
  curl --fail --location "https://raw.githubusercontent.com/ggml-org/llama.cpp/b13331/$f" -o "$H/$f" || break
done
curl --fail --location https://github.com/ggml-org/llama.cpp/releases/download/b13331/llama-b13331-bin-ubuntu-x64.tar.gz -o "$L"
curl --fail --location https://huggingface.co/Qwen/Qwen2.5-0.5B-Instruct-GGUF/resolve/9217f5db79a29953eb74d5343926648285ec7e67/qwen2.5-0.5b-instruct-q4_k_m.gguf -o "$G"
```

2. Дальше интернет не нужен. [verify.sh](verify.sh) проверяет хеши до сборки, прогоняет тесты, собирает неизменённый [экстрактор №45](../../world-v5/45-local/extract.cpp), повторяет №45, обучает три головы №63 и повторно считает метрики по логитам. Вне основной оценки он проверяет совпадение короткого свободного продолжения до и после, а также три новые фразы о музыканте. Скрипт откажется перезаписывать папку. Сохраните её при ошибке. Для жёсткого отключения сети на системах с разрешёнными user namespaces можно поставить `unshare --user --map-root-user --net` перед `bash`.

```bash
bash verify.sh "$H" "$L" "$G" "$T/first"
cat "$T/first/summary.json"
bash verify.sh "$H" "$L" "$G" "$T/second"
cmp "$T/first/summary.json" "$T/second/summary.json"
```

3. Для новой реплики повторите обучение с прежними данными: только диагностический вывод изменится, в тестовую выборку текст не попадёт. Ввод записывается в локальный отчёт, используйте только вымышленные ситуации. Не указывайте реальные данные. `run.py` — низкоуровневый путь, он ожидает уже проверенные экстрактор и каталог библиотек.

```bash
D="$T/first"
LIB="$D/llama-b13331"
LD_LIBRARY_PATH="$LIB" OPENBLAS_NUM_THREADS=1 python3 -B run.py \
  "$D/extract" "$G" "$LIB" "$D/new.json" \
  --probe 'Часовщица хочет ремонтировать часы только для внуков, не продавать их.'
python3 -B score.py "$D/new.json"
```

В отчёте: `rows` — реальные логиты по буквам A/B/C, `id` — семейство + желаемая буква, `variant` — 0 (простая фраза) или 1 (с отказом). `rank2` — алгоритм №45 на новых обучающих данных, `paired` — с дополнительным штрафом за путаницу и расхождение ответов, `rotated` — отрицательный контроль. `unscored` — заведомо неразрешимые и дополнительные запросы, **не** часть баллов. `sha256_parameters` рассчитаны по массивам U и V в little-endian float64 без контейнера. `score.py` повторяет только оценку; это не новый вывод модели.

**Остановка и откат:** прервите процесс Ctrl+C. На выходе `run.py` оставляет только завершённый JSON, при остановке всего сценария ранние файлы в выделенной временной папке могут остаться. Параметры сохраняются в краткоживущий локальный NPZ и считываются обратно без pickle. При нормальном завершении NPZ удаляется. Для отката достаточно убрать созданную вами папку опыта; не удаляйте общие файлы модели. В проект ничего не устанавливается, адаптеры и GGUF добавлять в Git не нужно.
