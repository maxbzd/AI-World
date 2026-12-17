# №78. Подтверждение проверок

Чистый GitHub-клон коммита [81da73a8](https://github.com/maxbzd/AI-World/commit/81da73a89bc771a75d6a223b6f880f5e2593be91). По сравнению с испытанным Desktop [93e01f7e](https://github.com/maxbzd/AI-World/commit/93e01f7e12fbe4e8714d3956fad048a04a82753c) добавлены только результаты и восемь кадров. Сравнение исходников приложения и испытательных сценариев через git diff не показало отличий. Проверка состояния клона и git diff --check от 18bce5fe прошли.

## Rust

Один запуск по всему workspace. Приведены строки test result с названиями наборов; временные пути к сборкам убраны. Сумма: 286 пройдено, 0 ошибок, 5 штатно пропущено. Ранее запущенные тесты библиотеки сервера не прибавляются к workspace повторно. Версии и настройки ограниченного профиля release приведены в [инструкции](README.md).

```text
cargo --config 'profile.release.package.aiworld-core.codegen-units=256' test --offline --locked --release --workspace -j1
aiworld-app unittests src/main.rs
test result: ok. 34 passed; 0 failed; 0 ignored; 0 measured; 0 filtered out; finished in 5.76s

aiworld-core unittests src/lib.rs
test result: ok. 102 passed; 0 failed; 2 ignored; 0 measured; 0 filtered out; finished in 42.11s

aiworld-core unittests src/main.rs
test result: ok. 0 passed; 0 failed; 0 ignored; 0 measured; 0 filtered out; finished in 0.00s

aiworld-core tests/discovery.rs
test result: ok. 16 passed; 0 failed; 0 ignored; 0 measured; 0 filtered out; finished in 2.38s

aiworld-core tests/engine.rs
test result: ok. 46 passed; 0 failed; 3 ignored; 0 measured; 0 filtered out; finished in 963.59s

aiworld-core tests/evidence_chain.rs
test result: ok. 2 passed; 0 failed; 0 ignored; 0 measured; 0 filtered out; finished in 0.34s

aiworld-core tests/initiative_integration.rs
test result: ok. 2 passed; 0 failed; 0 ignored; 0 measured; 0 filtered out; finished in 1.91s

aiworld-core tests/initiatives.rs
test result: ok. 6 passed; 0 failed; 0 ignored; 0 measured; 0 filtered out; finished in 1.19s

aiworld-core tests/intent_planner.rs
test result: ok. 24 passed; 0 failed; 0 ignored; 0 measured; 0 filtered out; finished in 8.63s

aiworld-core tests/personal.rs
test result: ok. 8 passed; 0 failed; 0 ignored; 0 measured; 0 filtered out; finished in 2.34s

aiworld-core tests/review_balance.rs
test result: ok. 16 passed; 0 failed; 0 ignored; 0 measured; 0 filtered out; finished in 56.00s

aiworld-core tests/scale_replay.rs
test result: ok. 4 passed; 0 failed; 0 ignored; 0 measured; 0 filtered out; finished in 2.81s

aiworld-core tests/studio_next.rs
test result: ok. 3 passed; 0 failed; 0 ignored; 0 measured; 0 filtered out; finished in 1.79s

aiworld-server unittests src/lib.rs
test result: ok. 13 passed; 0 failed; 0 ignored; 0 measured; 0 filtered out; finished in 0.16s

aiworld-server unittests src/main.rs
test result: ok. 0 passed; 0 failed; 0 ignored; 0 measured; 0 filtered out; finished in 0.00s

aiworld-server tests/api.rs
test result: ok. 10 passed; 0 failed; 0 ignored; 0 measured; 0 filtered out; finished in 57.41s

Doc-tests aiworld_core
test result: ok. 0 passed; 0 failed; 0 ignored; 0 measured; 0 filtered out; finished in 0.00s

Doc-tests aiworld_server
test result: ok. 0 passed; 0 failed; 0 ignored; 0 measured; 0 filtered out; finished in 0.00s
```

Штатные пропуски:

```text
test business::tests::print_economics ... ignored
test identity::trials::paired_worlds ... ignored, explicit protocol: full 2-year paired worlds; run with --ignored --nocapture
test debug_bisect_replay ... ignored
test debug_replay_error ... ignored
test debug_two_fresh_runs ... ignored
```

## Проверки интерфейса

В том же клоне: rustfmt --edition 2024 --check server/src/follow.rs, Node receipts.mjs 7/7, поиск №54 на словоформах 21/21, shelf.mjs. Проходы Playwright с настоящим Desktop выполнены отдельно на 93e01f7e, а не в Rust-процессе. Сопоставлены все 5 начальных и 6 последующих повторов из [results.json](results.json): для каждого seed сохранились trace_sha256, events_hash, диапазон, точность, число совпавших новостей и число различающихся конечных состояний. Это сравнение сохранённых чисел, а не ещё семь новых симуляций.

Контрольные суммы SHA-256 файлов в клоне. Для проверки из корня сохраните блок в отдельном текстовом файле и выполните sha256sum -c с его именем.

```text
0a79f1b12c903c76c76f7522e8ce6237fcccbcefdf7a4ef78f872e0c2a8f2e41  lab/world-v6/78-follow/results.json
3faa227e493ea82d943c016ca9efd25d63f65befc374a89984156e969a56f7e8  lab/world-v6/78-follow/check.py
57a18a5f8dd1a0557861bb068ae6aaa86aab9bd4fb3e7d2975808ebf0099f499  lab/world-v6/78-follow/journeys.py
531bec724f00ec3aabe5adf78777bf3b55cb4b83c0e129864dbde5bc9111fb93  lab/world-v6/78-follow/receipts.mjs
2f898e399c9885d722a670e24dd5b839fef8c00b0ea2482de78584b569a91b26  lab/world-v6/78-follow/screens/after-pause.jpg
a53fa05907c70b9bb62ceda7e764c37eed8f7cc5d2169c302947f50738698155  lab/world-v6/78-follow/screens/before.jpg
019cb6017434af3e5292c04ef131f2e2dc4c487bb86b4f0a84c06a92c9e3cc37  lab/world-v6/78-follow/screens/during-change.jpg
535e7236d16668fb993bde3d9b829e6101aab906dfbfe3504c7377bbf50fc189  lab/world-v6/78-follow/screens/fixture-gap.jpg
2ded368a2e89125957897fa01431de6e18e156b23385bcc298f3201aff0f5d3f  lab/world-v6/78-follow/screens/people-1440.jpg
78798bae4b028a49f25d00005589caaff70984f2db86ccc084c0d64f2fd566ca  lab/world-v6/78-follow/screens/people-390.jpg
3576bcf1231c1162ff9381625aea582182162fea2df7fd06f8d116f289fd8fdf  lab/world-v6/78-follow/screens/proof-768.jpg
8d1e9cf804f9e37554efea952707eec6c1141998fbd6a2119437ab26c2e6b397  lab/world-v6/78-follow/screens/thousand.jpg
```
