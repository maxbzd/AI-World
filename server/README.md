# aiworld-server

Сетевой сервер AI World: открывает файл мира (SQLite) и отдаёт его вьюерам по HTTP и WebSocket.
Слушает **только 127.0.0.1**. Симуляция живёт в одном отдельном потоке ОС (`Sim` не `Sync`),
HTTP-обработчики общаются с ней через каналы. Весь доступ к API ядра изолирован в `src/adapter.rs`.

## Запуск

```sh
cargo run -p aiworld-server --release -- --db worlds/kyiv.db
# опции: --pack data/world/kyiv-2019  --port 8787  --static viewer
```

Файл мира создаётся командой ядра: `cargo run -p aiworld-core -- new --db worlds/kyiv.db`.
Сейчас используется `MockMind` (`CacheMode::Record`). Статика из `--static` отдаётся по `/`
(если каталога нет, сервер пишет предупреждение и отдаёт только API).

## Протокол

Все ошибки: JSON `{"error":"..."}` с кодом 400/404/409/500.

### GET /api/world
Снимок мира: `{seed, now_minutes, date, digest, districts:[{id,name}], residents:[{id,name,sex,age,alive,district,profession,cash_uah,wage_uah,lifestyle,body{health,energy,fitness,appearance,mood},traits{openness,conscientiousness,extraversion,agreeableness,neuroticism},skill,relations:[{with,closeness}],diary:[...]}]}`.

### GET /api/events?after=SEQ&limit=N
По умолчанию `after=0`, `limit=500` (допустимо 1..5000, иначе 400).
Ответ: `{events:[{seq,t,date:"YYYY-MM-DD HH:MM",kind,subject,payload}], last_seq}`.
`payload` это JSON события из ядра как есть. `last_seq` равен seq последнего возвращённого события
(или `after`, если новых нет). Чтение идёт отдельным read-only соединением к тому же файлу (WAL),
поэтому доступно и во время прогона; во время прогона видны только уже зафиксированные события.

### POST /api/run
Тело: ровно одно из `{"days":N}`, `{"months":N}`, `{"until":"YYYY-MM-DD"}`
(пределы: 36500 дней, 1200 месяцев; цель должна быть позже текущей даты, иначе 400).
Ответ: `{from,to,stats:{reflections,actions_ok,actions_refused,deaths,distress,events}}`.
Пока идёт другой прогон: **409**. Прогон блокирует поток симуляции; при ошибке файл остаётся
как был (ядро откатывает транзакцию), сервер переоткрывает мир из файла, ответ 500.

### GET /ws (WebSocket)
Сервер шлёт JSON-текст:

| type | поля | когда |
|---|---|---|
| `hello` | `last_seq` | при подключении |
| `run_started` | | начало прогона (любого: HTTP или WS) |
| `events` | `events[]`, `last_seq` | после прогона, пачки не более 500 событий, seq идут подряд |
| `state` | `world` (как `/api/world`) | один раз в конце прогона |
| `run_finished` | `stats` | конец прогона |
| `run_failed` | `error` | прогон упал (дополнение к протоколу) |
| `error` | `error` | только тому клиенту, чьё сообщение было неверным или чей запуск отклонён (например 409) |
| `lagged` | `missed` | клиент отстал от рассылки и пропустил сообщения: перечитайте `/api/events` |

Клиент может послать `{"type":"run","days":N}` (также `months` или `until`).
Сообщения рассылаются всем подключённым клиентам.

### Статика и CORS
`--static` отдаётся через tower-http `ServeDir` с корректными content-type.
CORS и WebSocket принимают только запросы того же источника, `http://localhost:*` и `http://127.0.0.1:*`
(чужой `Origin` у `/ws` получает 403).

## Тесты

`cargo test -p aiworld-server`: интеграционные тесты в `tests/api.rs` поднимают сервер на свободном порту
над свежесозданным миром во временном каталоге и проверяют все эндпоинты, 409, ошибки, CORS, статику и WebSocket.
