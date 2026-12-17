# Соглашение v2 до реализации №211

Единственная рабочая область исполнителя N — lab/mind-benchmark/N/. Остальные поставки читаются из независимых снимков по хешам. Общая схема №211 является реализацией этого соглашения. При расхождении остановить несовместимый стык и предложить версионированную миграцию. Файлы UTF-8, JSON без дубликатов ключей и NaN. JSONL по одной записи на строку. Деньги в минимальных целых единицах с валютой, задержки в мс. Дата и смещение обязательны. Подпись происхождения или независимая сверка источника в дополнение к хешу. Строка из проверяемого отчёта не может быть собственным эталоном.

| Данные | Минимальные поля | Граница |
|---|---|---|
| manifest.json | schema_version, producer, inputs с SHA, files с SHA-256 и размерами, stage, limits, environment, command, scope, blockers | Хешировать полезные файлы без самого манифеста. SHA своей версии записать снаружи в PR |
| public.jsonl | case_id, family_id, variant, language, split, world_ref, observation, allowed_tools | Исполнителю модели передать только observation и видимые действия. Случайные ID без правильного ответа |
| dev-key.jsonl | case_id, family_id, relation, constraints, allowed_outcomes, forbidden, abstention, oracle_version | Только публичная разработка. Закрытые ключи недоступны исполнителю, модели и тренеру |
| plan.jsonl | run_id, case_id, method_id, repeat, seed, world_id, budget_id, revision | Фиксируется до вызовов. Первичный ключ run_id + case_id + method_id + repeat |
| attempts.jsonl | ключ плана, attempt_id, seed, model_revision, adapter_sha256, status, raw_output, output, latency_ms, actor, fallback_for, event_refs, cost, environment | Статусы ok, abstained, timeout, invalid, error, blocked. Исходный ответ, исправление и подстраховка разными строками. Не сохранять скрытое рассуждение, приватные вводы и секреты |
| scores.jsonl | ключ плана, evaluator_revision, valid, pass, flags, reason, author, evidence_ref | Неподдерживаемый эффект отдельно от текста и ложного успеха. Доступ к оценке только после завершения генерации |
| worlds.jsonl | world_id, parent_id, engine_sha, random_streams, intervention, before, after, event_refs, horizon, resources | Записанное воспроизведение отделить от нового вывода |
| coverage.jsonl | check_id, scope, build_sha, state, command, evidence_ref, owner, limitation | По строке атласа. unimplemented, unrun, blocked, fail, pass, inconclusive. Неизвестное значение null с причиной |

Ответ из пилота сохраняет intent, first_step, rationale, abstain. rationale — краткое публичное основание из наблюдения. Расширение для композиции — отдельный объект proposal с целями, доступными ресурсами, шагами, предпосылками, разрешениями, признаками успеха и остановки. Не требовать весь объект от старой модели без нового согласованного режима. Новые предложения интерпретируются проверяемыми игровыми примитивами. Текст не исполняется.

Разделяй происхождение fixture, rules, replay, real_model, human и среду lab, core, desktop, remote. Нельзя свести технический успех проверки к метке качества. Если вход или право доступа отсутствует, вернуть явный отказ. Новые неизвестные поля согласовать в версии схемы. Представить две команды из чистой копии — воспроизведение и намеренная порча, с ожидаемыми кодами возврата.
