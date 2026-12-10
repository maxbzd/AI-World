# Недоступные хосты

Хосты, до которых прокси не пропустил запросы или которые не прошли проверку. Обход не предпринимался (проверка TLS не отключалась).

- `overpass-api.de`: соединение сброшено (Connection reset by peer). Используется зеркало maps.mail.ru.
- `web.archive.org`: соединение сброшено при CDX-запросе и при загрузке снимков. Доступен только `archive.org/wayback/available` (метаданные).
- `ukrstat.gov.ua`, `www.ukrstat.gov.ua`: ошибка проверки TLS-сертификата (SSLCertVerificationError) - не обходим. Госстат недоступен.
- `data.kyivcity.gov.ua`: HTTP 403, Cloudflare challenge.
- `data.gov.ua`: HTTP 403 на API-запрос.
- `overpass.kumi.systems`, `overpass.private.coffee`: отвечают, но бэкенд сломан (runtime error: open64 osm3s_osm_base).
- `overpass.openstreetmap.fr`: только для белого списка.
- `en.wikipedia.org`, `uk.wikipedia.org` (api.php): HTTP 429 (лимит), не использовались.

- `maps.mail.ru` (Overpass-зеркало): городской запрос прошёл (OSM по Киеву целиком), но запросы по отдельным районам дали 504 Gateway Time-out (перегрузка/лимит слотов); повторный запуск `fetch_overpass.py` продолжит из кэша.
- `overpass-api.de`: недоступно после повторов: ('Connection aborted.', ConnectionResetError(104, 'Connection reset by peer'))
