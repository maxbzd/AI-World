# Самостоятельная проверка форматов и смежных модулей

Всё ниже — только для пустого временного каталога, локальных синтетических миров и MockMind. Команды запускать на доверенном checkout. Не используйте здесь пользовательский профиль или единственный экземпляр мира. Для каждого исторического checkout нужен собственный Cargo target: при повторном использовании старого target между двумя версиями одна сборка examples не увидела `Sim::reading`. Не считать неуспешную сборку успешной проверкой формата.

```bash
R=$(pwd); T=$(mktemp -d); L="$R/lab/internet-2027/181-storage"
git worktree add --detach "$T/032" 5e4e9d5430e680b9219de376b3802d872ce014f5
git worktree add --detach "$T/social" b04196908765215c8391114090dabdac032dd2ef
git worktree add --detach "$T/d93" bbd2eb8b5303f1bf03f07ca97df45d8e76129bd0
git worktree add --detach "$T/d167" ab05e8ee95c6d2c02c36817fbe5a4a7e317ca353
(cd "$R" && cargo build --locked --target-dir "$T/current" -p aiworld-core --bin storage181-check)
for v in 032 social; do
  (cd "$T/$v" && cargo build --locked --target-dir "$T/$v-build" -p aiworld-core --bin aiworld)
done
(cd "$T/032" && "$T/032-build/debug/aiworld" new --db "$T/032.db" --seed 181079 --residents 16 &&
 "$T/032-build/debug/aiworld" run --db "$T/032.db" --days 35 --mind mock)
(cd "$T/social" && cargo build --locked --target-dir "$T/social-build" -p aiworld-core --example social80 &&
 AIWORLD_SOCIAL=C "$T/social-build/debug/examples/social80" "$T/social.db" 181080 32 42 >"$T/social-observations.jsonl")
for v in 032 social; do
  python3 "$L/legacy_check.py" --old "$T/$v-build/debug/aiworld" --old-pack "$T/$v/data/world/kyiv-2019" \
    --candidate-pack "$R/data/world/kyiv-2019" --checker "$T/current/debug/storage181-check" \
    --storage "$R/scripts/storage181.py" --db "$T/$v.db"
done
```

`legacy_check.py` сравнивает полный stdout прежнего читателя до и после и независимо сверяет строгую проекцию нового ядра. Испытание №80 — отдельный эксперимент; наличие наблюдения о показе не доказывает реальной новой подписки или естественного социального влияния.

### Перевод №93

```bash
python3 "$L/stage_joint.py" 93 "$T/d93" "$R"
mkdir "$T/receipt"; export R6_181_TEMP="$T/receipt"
(cd "$T/d93" && cargo build --locked --target-dir "$T/93-build" -p aiworld-core --bin storage181-check &&
 cargo test --locked --target-dir "$T/93-build" -p aiworld-core --lib history::digital::tests::storage181_fixture -- --exact --nocapture)
A=(--checker "$T/93-build/debug/storage181-check" --pack "$T/d93/data/world/kyiv-2019")
python3 "$R/scripts/storage181.py" create "$T/receipt/source.db" "$T/receipt/a.r6" "${A[@]}" >"$T/receipt/a.json"
pin=$(python3 -c 'import json,sys;print(json.load(open(sys.argv[1]))["archive_sha256"])' "$T/receipt/a.json")
python3 "$R/scripts/storage181.py" restore "$T/receipt/a.r6" "$T/receipt/restored.db" --sha256 "$pin" "${A[@]}"
(cd "$T/d93" && R6_181_REPEAT=1 cargo test --locked --target-dir "$T/93-build" -p aiworld-core --lib \
 history::digital::tests::storage181_fixture -- --exact --nocapture)
```

`stage_joint.py` записывает вспомогательный тест исключительно в новый временный checkout нужного SHA. Он создаёт реальную установку, выдачу допуска и перевод; после восстановления отправляет исходный идентичный запрос и сверяет оба кошелька, ревизию и минуту. Модуль №93 не включён в обычное ядро этого PR. Сегодняшний базовый бинарник сам по себе не обязан понимать квитанции всех будущих доноров.

### Закрытые публикации №167

```bash
python3 "$L/stage_joint.py" 167 "$T/d167" "$R"
(cd "$T/d167" && cargo build --locked --target-dir "$T/167-build" -p aiworld-core -p aiworld-server --bins)
export D167="$T/167-build/debug" W167="$T/rights" R
mkdir "$W167"
(cd "$T/d167" && "$D167/aiworld" new --db "$W167/source.db" --seed 181167 --residents 16 && python3 - <<'PY'
import json, os, runpy
from pathlib import Path
api=runpy.run_path('lab/internet-2027/167-consent/campaign.py')
w=Path(os.environ['W167']); srv=Path(os.environ['D167'])/'aiworld-server'
out=api['run_case'](srv,w/'source.db',181167)
(w/'refs.json').write_text(json.dumps(out['links']))
PY
)
A=(--checker "$D167/storage181-check" --pack "$T/d167/data/world/kyiv-2019")
python3 "$R/scripts/storage181.py" create "$W167/source.db" "$W167/a.r6" "${A[@]}" > "$W167/a.json"
pin=$(python3 -c 'import json,sys;print(json.load(open(sys.argv[1]))["archive_sha256"])' "$W167/a.json")
python3 "$R/scripts/storage181.py" restore "$W167/a.r6" "$W167/restored.db" --sha256 "$pin" "${A[@]}"
(cd "$T/d167" && python3 - <<'PY'
import json, os, runpy
from pathlib import Path
api=runpy.run_path('lab/internet-2027/167-consent/campaign.py')
w=Path(os.environ['W167']); srv=Path(os.environ['D167'])/'aiworld-server'
refs=json.loads((w/'refs.json').read_text()); n=0
with api['host'](srv,w/'restored.db') as cli:
    assert cli.state(True)['owner']['preview']['closed']
    for link in refs:
        for surface in api['SURFACES']:
            cli.read(link,surface,True,404); n+=1
assert n==28; print(n,'denied')
PY
)
```

Исторический возврат воспроизводит права из архива на зафиксированный момент. Эта проверка не обещает удаление иных личных копий, шифрование, повторное применение более позднего отзыва или безопасное раскрытие архива наблюдателю.
