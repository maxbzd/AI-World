# Входные версии · 18 декабря 2026

Новая ветка заданий основана на [ec87e991a1eea0d04b30a68d1bf1c935b4bc95c3](https://github.com/maxbzd/AI-World/tree/ec87e991a1eea0d04b30a68d1bf1c935b4bc95c3). Содержит тексты заданий, не собранные воедино PR. Для исходных тестов бери базу, для кандидата свою ветку. Для каждого отдельного источника получи конкретный Git-объект по SHA и проверь дерево. Имена веток служат подсказкой, они могут измениться. Нельзя считать поставки интегрированными только по наличию ссылок.

## Что уже проверено

- №233 и отдельные повторы №229/231. CPU-пакет частично воспроизводим, в 96 планах работы с 4B нет ни одной реальной генерации. Контрольные случайные мини-сети не являются готовыми весами. №210 — сериализация и локальная имитация, внешний запуск не активирован.
- Реестр №208 и пути №209 — начать с них. Манифест №202 сверить с точной ревизией по каждому файлу. №208 подтверждал метаданные, а не байты полных весов. Не клонируй десятки гигабайт без проверки места.
- Регрессии — №216 (08.4), №218 (firm:15, firm:18 и прямой перевод), №224 и №225. Старый вход без ключа и защищённый клиент №201 — разные режимы. Проверки исходных веток не заменяют проверки общей копии.
- [Контракт записей](../mind-benchmark/CONTRACT.md), [объективность](../mind-benchmark/PROTOCOL.md), [первый рецепт LoRA](../mind-benchmark/TRAINING.md), [атлас](../mind-benchmark/ATLAS.md), [основы и языки](../mind-benchmark/MODELS.md). Прежний порядок выдачи №208–233 не перезапускать. Политику внешней подачи этой волны определяет [RUN.md](RUN.md).

## Модели

1. [Qwen/Qwen3-4B-Instruct-2507](https://huggingface.co/Qwen/Qwen3-4B-Instruct-2507/tree/cdbee75f17c01a7cc42f958dc650907174af0554) — `cdbee75f17c01a7cc42f958dc650907174af0554`. Первая основа. Шаблон, хеши, формат и право на применение проверяются до загрузки. Полную модель и квантованный вариант считать раздельно.
2. [Qwen/Qwen3-0.6B](https://huggingface.co/Qwen/Qwen3-0.6B/tree/c1899de289a04d12100db370d81485cdf75e47ca) — `c1899de289a04d12100db370d81485cdf75e47ca`. Отдельный локальный запасной научный контроль на предобученной сети. Собери собственный манифест и проверь все файлы, не используй хеши 4B. Не подменяет целевую модель.
3. Прочие основы только из утверждённых профилей. Проверить совместимость библиотек, условия использования и загрузку без исполнения стороннего кода. [Официальная документация Kaggle CLI](https://github.com/Kaggle/kaggle-cli/blob/main/docs/kernels.md) и [репозиторий оператора](https://github.com/maxbzd/AI-World-Training). Репозиторий оператора публичный. Проверка входа не даёт разрешения на выполнение и не предоставляет токен другим процессам.

## Источники для воспроизведения

| Ветка источника | Точная версия |
|---|---|
| ai/bench-208 | [0d68d876ae702ad0e0276fa5a38aca76d3457fb1](https://github.com/maxbzd/AI-World/tree/0d68d876ae702ad0e0276fa5a38aca76d3457fb1/lab/mind-benchmark/208) |
| ai/bench-209 | [90e62743041c8d3593af5984a1c852957359f6ee](https://github.com/maxbzd/AI-World/tree/90e62743041c8d3593af5984a1c852957359f6ee/lab/mind-benchmark/209) |
| ai/bench-210 | [c1d89adb51c2d58f88a1a9862fe6cfc0aeb5ffe3](https://github.com/maxbzd/AI-World/tree/c1d89adb51c2d58f88a1a9862fe6cfc0aeb5ffe3/lab/mind-benchmark/210) |
| ai/bench-211 | [213b0c311d43d9e4e118c4194d90b493cf4de68e](https://github.com/maxbzd/AI-World/tree/213b0c311d43d9e4e118c4194d90b493cf4de68e/lab/mind-benchmark/211) |
| ai/bench-212 | [45e4cb9fc1c4dc345bd98eec875961f9880f5393](https://github.com/maxbzd/AI-World/tree/45e4cb9fc1c4dc345bd98eec875961f9880f5393/lab/mind-benchmark/212) |
| ai/bench-213 | [d34ea198146262fbe3eff5e89c54a026e5458e1d](https://github.com/maxbzd/AI-World/tree/d34ea198146262fbe3eff5e89c54a026e5458e1d/lab/mind-benchmark/213) |
| ai/bench-214 | [c7e0e4604230de5b5253254b7a28e7c2caab6b05](https://github.com/maxbzd/AI-World/tree/c7e0e4604230de5b5253254b7a28e7c2caab6b05/lab/mind-benchmark/214) |
| ai/bench-215 | [8424753276188e893944e47f7613f72a80035d27](https://github.com/maxbzd/AI-World/tree/8424753276188e893944e47f7613f72a80035d27/lab/mind-benchmark/215) |
| ai/bench-216 | [06231b6fcc8d0c6986438640efc27c7810b6beb3](https://github.com/maxbzd/AI-World/tree/06231b6fcc8d0c6986438640efc27c7810b6beb3/lab/mind-benchmark/216) |
| ai/bench-217 | [785a28f38526a838661b5b45edc797b8fc156c5e](https://github.com/maxbzd/AI-World/tree/785a28f38526a838661b5b45edc797b8fc156c5e/lab/mind-benchmark/217) |
| ai/bench-218 | [2fe314955f0405b5f81cbdafad201d9d32138780](https://github.com/maxbzd/AI-World/tree/2fe314955f0405b5f81cbdafad201d9d32138780/lab/mind-benchmark/218) |
| ai/bench-219 | [729ae7a4845b937041afafc3a3d1d22d950b9c54](https://github.com/maxbzd/AI-World/tree/729ae7a4845b937041afafc3a3d1d22d950b9c54/lab/mind-benchmark/219) |
| ai/bench-220 | [ac3ca66679193fe14da33298b02f4372496a01bc](https://github.com/maxbzd/AI-World/tree/ac3ca66679193fe14da33298b02f4372496a01bc/lab/mind-benchmark/220) |
| ai/bench-221 | [4c5046bee7031674fdf60835a4f8c6cfc430b4cc](https://github.com/maxbzd/AI-World/tree/4c5046bee7031674fdf60835a4f8c6cfc430b4cc/lab/mind-benchmark/221) |
| ai/bench-222 | [6429259257ef90633ff8382ea18457cc60729629](https://github.com/maxbzd/AI-World/tree/6429259257ef90633ff8382ea18457cc60729629/lab/mind-benchmark/222) |
| ai/bench-223 | [083258e1223b164f519529d024f28e2b283484a9](https://github.com/maxbzd/AI-World/tree/083258e1223b164f519529d024f28e2b283484a9/lab/mind-benchmark/223) |
| ai/bench-224 | [afcf1cf39b3c9e404963dbf67b30c2968c69464f](https://github.com/maxbzd/AI-World/tree/afcf1cf39b3c9e404963dbf67b30c2968c69464f/lab/mind-benchmark/224) |
| ai/bench-225 | [424051e14a38ba4d4b0a42742307b611b4d3d12e](https://github.com/maxbzd/AI-World/tree/424051e14a38ba4d4b0a42742307b611b4d3d12e/lab/mind-benchmark/225) |
| ai/bench-226 | [9d59662d68e4cc377d0df9992c330931567fdbb7](https://github.com/maxbzd/AI-World/tree/9d59662d68e4cc377d0df9992c330931567fdbb7/lab/mind-benchmark/226) |
| ai/bench-227 | [cf6f232726eb5d7d9e2ea49c658d517bafc68321](https://github.com/maxbzd/AI-World/tree/cf6f232726eb5d7d9e2ea49c658d517bafc68321/lab/mind-benchmark/227) |
| ai/bench-228 | [59f3d2a4c8f3dafab88669421481ff67b722588b](https://github.com/maxbzd/AI-World/tree/59f3d2a4c8f3dafab88669421481ff67b722588b/lab/mind-benchmark/228) |
| ai/bench-229 | [9ca4776b76f2f41cd28992ceac298d2a04aca07b](https://github.com/maxbzd/AI-World/tree/9ca4776b76f2f41cd28992ceac298d2a04aca07b/lab/mind-benchmark/229) |
| ai/bench-230 | [142505feec1056cdec6208ab8473640b68ac3b06](https://github.com/maxbzd/AI-World/tree/142505feec1056cdec6208ab8473640b68ac3b06/lab/mind-benchmark/230) |
| ai/bench-231 | [11e21be0d10e44606e62813d7635697876220dd6](https://github.com/maxbzd/AI-World/tree/11e21be0d10e44606e62813d7635697876220dd6/lab/mind-benchmark/231) |
| ai/bench-232 | [689ed19cdf458a54f8fb18ac5611df8726207c91](https://github.com/maxbzd/AI-World/tree/689ed19cdf458a54f8fb18ac5611df8726207c91/lab/mind-benchmark/232) |
| ai/bench-233 | [0548a024b6d1d05d8602cdc8c471fd1007ebc234](https://github.com/maxbzd/AI-World/tree/0548a024b6d1d05d8602cdc8c471fd1007ebc234/lab/mind-benchmark/233) |
| ai/mind-202 | [3ea7ee13f0ee1651f95268ff6c7475030a2e990a](https://github.com/maxbzd/AI-World/tree/3ea7ee13f0ee1651f95268ff6c7475030a2e990a/lab/mind-free/202) |
| ai/mind-203 | [522d9169de703aadf66ebd86b2e2e42409e6036b](https://github.com/maxbzd/AI-World/tree/522d9169de703aadf66ebd86b2e2e42409e6036b/lab/mind-free/203) |
| ai/mind-204 | [30d1d95ea8cacd3e07ecbe86d30795d5837b4e5f](https://github.com/maxbzd/AI-World/tree/30d1d95ea8cacd3e07ecbe86d30795d5837b4e5f/lab/mind-free/204) |
| ai/mind-205 | [4dd0ffb54b90fa597e944e0b2f5dfed6a3678358](https://github.com/maxbzd/AI-World/tree/4dd0ffb54b90fa597e944e0b2f5dfed6a3678358/lab/mind-free/205) |
| ai/mind-206 | [8ad3e67239b739ba214ff3d4bbf7e57974d1e786](https://github.com/maxbzd/AI-World/tree/8ad3e67239b739ba214ff3d4bbf7e57974d1e786/lab/mind-free/206) |
| ai/mind-207 | [5e2e90e67acb47e11261de082512ad96957df174](https://github.com/maxbzd/AI-World/tree/5e2e90e67acb47e11261de082512ad96957df174/lab/mind-free/207) |
| ai/fix-195-world | [067411e0072087d9456662ba3dcb443602671e4d](https://github.com/maxbzd/AI-World/tree/067411e0072087d9456662ba3dcb443602671e4d) |
| ai/fix-196-money | [eaa11d08dfc8d720d1219d7a4319d592c604e6a3](https://github.com/maxbzd/AI-World/tree/eaa11d08dfc8d720d1219d7a4319d592c604e6a3) |
| ai/lab-201-world-money | [546fbfba2aa74ace4287e62b346befdcb820840a](https://github.com/maxbzd/AI-World/tree/546fbfba2aa74ace4287e62b346befdcb820840a) |
| ai/net-140-stores | [9cf054ed6edcf5659b41ac1789a765df1530bb5f](https://github.com/maxbzd/AI-World/tree/9cf054ed6edcf5659b41ac1789a765df1530bb5f) |
| ai/net-141-checkout | [a171671863ec61ada5fd961abea7bcbdfdd4014c](https://github.com/maxbzd/AI-World/tree/a171671863ec61ada5fd961abea7bcbdfdd4014c) |
| ai/net-142-payments | [621075a75045b7c4e18a3e5f7737c296ef1c34c4](https://github.com/maxbzd/AI-World/tree/621075a75045b7c4e18a3e5f7737c296ef1c34c4) |
| ai/net-145-returns | [3ef9412f35e70d722efdad417cc19dc30e5d7b9d](https://github.com/maxbzd/AI-World/tree/3ef9412f35e70d722efdad417cc19dc30e5d7b9d) |
