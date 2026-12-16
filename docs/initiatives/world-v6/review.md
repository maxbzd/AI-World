# Проверка №43–60 · 16 декабря 2026

18 из 18 заданий представлены открытыми Draft PR в ai/world-v5-lab. На проверенных SHA GitHub вернул ноль check-runs для каждого. Это не подтверждает зелёный CI. Только №43, №44, №46, №51, №54 и №59 меняют файлы приложения. Остальные 12 ограничены каталогом lab/. Релиза на основании этой проверки нет.

## Что проверено повторно

- Сверены ветки, SHA, изменения файлов и отчёты. Отдельно прогнаны 28 тестов №45, 11 тестов проверяющего стенда №60 и 19 тестов №59. Успешны. №54 — 21/21 поисковых случаев и тесты подборок. Эти проверки не заменяют запуск реальной модели, всего клиента или 3D на физическом GPU.
- Пять общих исходников №43/44/46 на указанных версиях объединяются git merge-file без текстовых конфликтов. Найдено логическое расхождение между сферой работы в редакторе и практикой, а также пробел проверки ссылок сводки. [Сценарии для №61](61-candidate.md).
- Rust workspace, общая Windows-сборка и модели заново в этой проверке не запускались. Числа в таблице ниже относятся к отчётам отдельных веток.

| Задача | PR | Проверенный коммит | Результат отдельной ветки |
|---|---|---|---|
| 43 | [#46](https://github.com/maxbzd/AI-World/pull/46) | [0043d226](https://github.com/maxbzd/AI-World/commit/0043d226f71455bd6cbc5f6815d5476aea0ea568) | Режим Бога получил единый снимок и резервную копию. Проверить приоритет сферы наёмного работника при сочетании с №44. |
| 44 | [#40](https://github.com/maxbzd/AI-World/pull/40) | [0fa13f31](https://github.com/maxbzd/AI-World/commit/0fa13f31caf0718bbce20ee7916ca72a648cbe9b) | 74 → 92 названия и статуса в выборке. В 12 парных мирах изменились решения, но гонораров там не было. |
| 45 | [#42](https://github.com/maxbzd/AI-World/pull/42) | [8deee21c](https://github.com/maxbzd/AI-World/commit/8deee21c1577f950a14728d728db21d0eceacc4a) | Автор получил 20/20 структурно пригодных досье в двух разных режимах после повторов. Сцены повторяются, свободная проза ошибается в хронологии. |
| 46 | [#41](https://github.com/maxbzd/AI-World/pull/41) | [e82c8f0f](https://github.com/maxbzd/AI-World/commit/e82c8f0ff2d1786284b25c213dd29b0749ac262d) | Сводка с источниками за 7/30 суток. Нужно независимо сверять происхождение источников. |
| 47 | [#39](https://github.com/maxbzd/AI-World/pull/39) | [af14628d](https://github.com/maxbzd/AI-World/commit/af14628d9e7d1f4fbc76eff6a0119067ac3d3053) | Две истории на 90 дней. Клиент пока не продолжает игру из лабораторного архива. |
| 48 | [#50](https://github.com/maxbzd/AI-World/pull/50) | [b585133f](https://github.com/maxbzd/AI-World/commit/b585133fb3e12fe931af9c99dfe0e8f66b4f4dd7) | Настройки проверены в эксперименте. В одной серии доля жителей в паре упала с 12,80% до 3,20% при взаимном выборе. |
| 49 | [#45](https://github.com/maxbzd/AI-World/pull/45) | [ec59dbcb](https://github.com/maxbzd/AI-World/commit/ec59dbcbef9cd2f77fc7483f4e73b36c3d23841e) | В опыте D все 30 ответов модели отклонены. Правила дали тот же итог без весов. |
| 50 | [#44](https://github.com/maxbzd/AI-World/pull/44) | [4ee9b056](https://github.com/maxbzd/AI-World/commit/4ee9b056953efdd4c3718b87dbaf390616b18281) | Управляемые примеры убедительны. В восьми обычных мирах 34 плана без единого связанного ответа. |
| 51 | [#48](https://github.com/maxbzd/AI-World/pull/48) | [13a2553e](https://github.com/maxbzd/AI-World/commit/13a2553e9200ca425020320f0fe857c15ab9b79b) | Голосовой черновик. На синтетической речи Piper модель Base сохранила все факты только в 4/12 реплик. |
| 52 | [#51](https://github.com/maxbzd/AI-World/pull/51) | [007c5ebb](https://github.com/maxbzd/AI-World/commit/007c5ebb56faf3a4e158c29341209fb498a444e7) | Повторное начисление при искусственной порче журнала. Наблюдаемые разрывы зарплат ещё не доказывают задолженность. |
| 53 | [#47](https://github.com/maxbzd/AI-World/pull/47) | [78bc06c9](https://github.com/maxbzd/AI-World/commit/78bc06c9cbba4262da5779f2cea009d3ed2d3746) | 150 — предупреждение о возможном расходе на генерацию. Форма поддерживает 5–1 000. Оптимизация 3 000 испытана только на стенде. |
| 54 | [#52](https://github.com/maxbzd/AI-World/pull/52) | [18bce5fe](https://github.com/maxbzd/AI-World/commit/18bce5fe205ae36d25274bb37082910dd4ecd084) | Поиск, подборки и возврат к герою. Кандидат на отдельную совместную проверку. |
| 55 | [#49](https://github.com/maxbzd/AI-World/pull/49) | [7a3c5d3a](https://github.com/maxbzd/AI-World/commit/7a3c5d3a54caa519ee7984b639471ffc87634f75) | 29/36 целей против 8/36 при одинаковом горизонте, при равном числе команд есть более дешёвая альтернатива. |
| 56 | [#53](https://github.com/maxbzd/AI-World/pull/53) | [8cee8dd9](https://github.com/maxbzd/AI-World/commit/8cee8dd9141c83ffb97bfd6b3da338b75548e4d0) | 82 оплаченные сдачи, тексты одинаковы. Условия естественного переноса не подтверждены. |
| 57 | [#54](https://github.com/maxbzd/AI-World/pull/54) | [c50ad290](https://github.com/maxbzd/AI-World/commit/c50ad2900840fcc10948a01ce6e1a7072cc610eb) | На втором срезе выполнено 181/195 обещаний, возможны потери встреч по сравнению с личными планами. |
| 58 | [#55](https://github.com/maxbzd/AI-World/pull/55) | [c90e8403](https://github.com/maxbzd/AI-World/commit/c90e8403d45540d0fcd2a7afb5e7967a9db2eb95) | В эксперименте простое правило распределения встреч сильнее персонального поиска. |
| 59 | [#56](https://github.com/maxbzd/AI-World/pull/56) | [03ad7374](https://github.com/maxbzd/AI-World/commit/03ad7374a9e96aee5c1fedd96c0c4b43c7543d9e) | 3D-дневник. Общий тест шейдера не прошёл и на основе, нужна проверка рендера. |
| 60 | [#43](https://github.com/maxbzd/AI-World/pull/43) | [5e4e9d54](https://github.com/maxbzd/AI-World/commit/5e4e9d5430e680b9219de376b3802d872ce014f5) | На исходной 0.3.2 есть 13 красных строк проверок. Нужен запуск на общем кандидате. |

[Промпты №62–79](README.md) · [Запуск через диспетчера](dispatch.md)
