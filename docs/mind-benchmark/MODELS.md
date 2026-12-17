# Источники и версии

Ветка заданий основана на [пилоте](../mind-free/README.md) `7f52067868f66684344427d2b84f7f0b0e8907f9`. Ни один из приведённых результатов не включён автоматически. Получать дерево нужного коммита в независимую папку. Перепроверить хеши, доступность и инструкции до запуска. Для новой версии сначала сравнить изменения и повторно принять её.

| № | Версия входа | Назначение |
|---|---|---|
| 202 | [3ea7ee13f0ee1651f95268ff6c7475030a2e990a](https://github.com/maxbzd/AI-World/tree/3ea7ee13f0ee1651f95268ff6c7475030a2e990a/lab/mind-free/202) | Блокнот, манифесты и режимы |
| 203 | [522d9169de703aadf66ebd86b2e2e42409e6036b](https://github.com/maxbzd/AI-World/tree/522d9169de703aadf66ebd86b2e2e42409e6036b/lab/mind-free/203) | Данные, правила, известный закрытый список шагов |
| 204 | [30d1d95ea8cacd3e07ecbe86d30795d5837b4e5f](https://github.com/maxbzd/AI-World/tree/30d1d95ea8cacd3e07ecbe86d30795d5837b4e5f/lab/mind-free/204) | Тренировка и контрольный CPU-пример |
| 205 | [4dd0ffb54b90fa597e944e0b2f5dfed6a3678358](https://github.com/maxbzd/AI-World/tree/4dd0ffb54b90fa597e944e0b2f5dfed6a3678358/lab/mind-free/205) | Локальный провайдер и проверка Desktop |
| 206 | [8ad3e67239b739ba214ff3d4bbf7e57974d1e786](https://github.com/maxbzd/AI-World/tree/8ad3e67239b739ba214ff3d4bbf7e57974d1e786/lab/mind-free/206) | Независимый verdict.json, cloud_admission=false |
| 207 | [5e2e90e67acb47e11261de082512ad96957df174](https://github.com/maxbzd/AI-World/tree/5e2e90e67acb47e11261de082512ad96957df174/lab/mind-free/207) | Исправленный офлайн-оператор, без живой подачи |

Сверь [№63](https://github.com/maxbzd/AI-World/pull/94), [№64](https://github.com/maxbzd/AI-World/pull/70) и [№201](https://github.com/maxbzd/AI-World/pull/140). Старые данные служат регрессиями. В №63 улучшение по ненужному бизнесу сопровождалось пропуском истинного бизнеса, а в №64 исполнение не гарантировало пользы. В №206 правила падали на свободном тексте без явных меток. Сохрани исходный контроль №203 со всеми ошибками и сравни отдельно с улучшенным правилом, замороженным до оценки.

## Снимок кандидатов

Ссылки фиксируют ревизии на Hugging Face. Это гипотезы о применимости. Метки лицензий взяты из карточек. Отдельно проверить условия для обучения и распространения каждой сборки. Модели загружать только после проверки размера, происхождения, хешей весов, токенизатора, шаблона и зависимостей. Не исполнять неизвестный код из репозиториев весов.

| Модель и версия | Архитектура и метка лицензии | Гипотеза |
|---|---|---|
| [Qwen/Qwen3-4B-Instruct-2507](https://huggingface.co/Qwen/Qwen3-4B-Instruct-2507/tree/cdbee75f17c01a7cc42f958dc650907174af0554) | qwen3 · apache-2.0 | Контроль пилота №202 |
| [ArityFlow/ArityFlow-Qwen3-4B-Instruct-2507-RolePlay](https://huggingface.co/ArityFlow/ArityFlow-Qwen3-4B-Instruct-2507-RolePlay/tree/4cc6dfb1c59603ce2f21435f8431b6602e613054) | qwen3 · apache-2.0 | Сравнить с контролем на диалогах и удержании роли, особенно RU и UK |
| [Qwen/Qwen3.5-4B](https://huggingface.co/Qwen/Qwen3.5-4B/tree/851bf6e806efd8d0a36b00ddf55e13ccb7b8cd0a) | qwen3_5 · apache-2.0 | Контроль семейства для длинных планов |
| [InternScience/Agents-A1-4B](https://huggingface.co/InternScience/Agents-A1-4B/tree/945c40a4aa6f534d434a353207b8d42ecf7a5293) | qwen3_5 · apache-2.0 | Проверить пересмотр плана после сбоя. Не приписывать разницу только обучению |
| [google/gemma-4-E4B-it](https://huggingface.co/google/gemma-4-E4B-it/tree/4ecc2ba63bcac23ba4a767fc87025b1450f84c9c) | gemma4 · apache-2.0 | Независимая архитектура. Замерить фактическую память |
| [Qwen/Qwen3-8B](https://huggingface.co/Qwen/Qwen3-8B/tree/b968826d9c46dd6066d109eabc6255188de91218) | qwen3 · apache-2.0 | Контроль 8B при наличии ресурсов |
| [Vikhrmodels/QVikhr-3-8B-Instruction](https://huggingface.co/Vikhrmodels/QVikhr-3-8B-Instruction/tree/41fcbccb2804cd696858e65e9b922e5462572042) | qwen3 · apache-2.0 | Сравнить с 8B на русских отрицаниях и неоднозначностях |
| [google/gemma-3-4b-it](https://huggingface.co/google/gemma-3-4b-it/tree/093f9f388b31de276ce2de164bdc2081324b9767) | gemma3 · gemma · доступ по заявке | Контроль для украинского при наличии доступа |
| [INSAIT-Institute/MamayLM-Gemma-3-4B-IT-v1.0](https://huggingface.co/INSAIT-Institute/MamayLM-Gemma-3-4B-IT-v1.0/tree/d412311be458242624cf1206c0679fa2fd0defdb) | gemma3 · gemma | Проверить на украинском и смене языка |
| [Qwen/Qwen3-Embedding-0.6B](https://huggingface.co/Qwen/Qwen3-Embedding-0.6B/tree/97b0c614be4d77ee51c0cef4e5f07c00f9eb65b3) | qwen3 · apache-2.0 | Поиск воспоминаний. Отдельная оценка от генерации |

Начать с первых четырёх и контроля на правилах. Gemma 4 добавить при доступной памяти. Лингвистические пары запускать при наблюдаемом отставании по языку или отдельном бюджете исследования. Если парный контроль отсутствует, сообщать абсолютную метрику без вывода о пользе специализации. 8B и E4B не считать эквивалентными 4B по потреблению памяти.

[Пилот №202](https://github.com/maxbzd/AI-World/blob/3ea7ee13f0ee1651f95268ff6c7475030a2e990a/lab/mind-free/202/models.json) фиксирует два набора весов. [Модуль №204](https://github.com/maxbzd/AI-World/blob/30d1d95ea8cacd3e07ecbe86d30795d5837b4e5f/lab/mind-free/204/train204.py) проверяет ревизию и архитектуру. Новые профили версионировать отдельно и проверять на загрузке, токенизации, выводе, остановке и восстановлении. Исходные ограничения сохранить. Адаптер привязать к точной базе. Не переносить молча между моделями.
