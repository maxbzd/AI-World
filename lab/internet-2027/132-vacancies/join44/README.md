# Отдельная рабочая копия №44 + №132

Только воспроизводимый лабораторный стык, а не включение №44 в игру или полная проверка №44. Основа №132: Rust 750222d915ed5ef9323457b912d368f2702ba4be, UI aac97a40277652907e41524f22b9255efec333c0. Реквизиты [PR №40](https://github.com/maxbzd/AI-World/pull/40): ветка ai/v5-44-lives, head 0fa13f31caf0718bbce20ee7916ca72a648cbe9b, base при проверке 86012594a125a26329bc48994f3e4eafa3d65279. Ни одного изменения для №94.

Из отдельной временной рабочей копии финального SHA №132, имея оба коммита №44 и общую историю:
```sh
J=lab/internet-2027/132-vacancies/join44
BASE=86012594a125a26329bc48994f3e4eafa3d65279
HEAD44=0fa13f31caf0718bbce20ee7916ca72a648cbe9b
git diff "$BASE...$HEAD44" -- core/src app/src/worlds.rs core/examples/lives44_census.rs core/examples/lives44_pairs.rs viewer/app/ui/resident.js > /tmp/132-44-upstream.patch
# Следующая команда ожидаемо НЕ проходит на трёх файлах: business.rs, sim.rs, world.rs.
git apply --reject --whitespace=nowarn /tmp/132-44-upstream.patch
git apply --check "$J/resolution.patch" && git apply "$J/resolution.patch"
sha256sum -c "$J/SHA256SUMS" || exit 1
cargo build --locked -p aiworld-core --bin aiworld --example vacancy132_world
AIWORLD_44_CASE=supported python "$J/short.py" target/debug/aiworld target/debug/examples/vacancy132_world
env -u AIWORLD_44_CASE python "$J/short.py" target/debug/aiworld target/debug/examples/vacancy132_world
```

20 хешей идентифицируют именно источники проверяемой комбинации. Не игнорируйте несовпадения. В положительном контроле три компании создаются обычным Judge с предоставленным тестовым капиталом, отрасль — разработка программ. Кандидат сначала получает местную работу, затем удалённую. В отрицательном — консалтинг: №44 не даёт откликнуться из другого города, несмотря на пометку вакансии «удалённо». Этот отказ не подменяет положительный контроль. В исходный код приложения в данной ветке эти правила не перенесены. Ограничения: эти две пробы не проводят отдельного начисления зарплаты и не проверяют весь остальной №44, ни один из сценариев не использует реальные данные.
