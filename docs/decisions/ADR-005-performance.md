# ADR-005: Производительность — SW stale-while-revalidate, ленивая Метрика, HTTP/2, SSR списков и тайминг

| Поле | Значение |
|---|---|
| Статус | принято (бэкфилл 01.12.2026) |
| Дата решения | 28.11.2026 — 01.12.2026 |
| Код | `web/sw.js`, `web/index.html`, `shoplists.py`, конфиг nginx на сервере |
| Тесты | `tests/test_speed.py`, `tests/test_page_speed.py`, `tests/test_ui_offline.py` (SKIP без `cdp`), `tests/test_perf.py` |

## Контекст

Первый экран сайта ждал сеть и сторонние скрипты: медленный ответ сервера,
синхронная загрузка Метрики, отсутствие HTTP/2 и повторные запросы списка покупок.
На мобильном это давало пустой экран на несколько секунд.

## Решение

1. **Service worker, stale-while-revalidate.** Оболочка отдаётся из кеша, сеть
   обновляет её в фоне. Если сеть молчит дольше `NET_TIMEOUT = 1800` мс, отдаётся
   кеш; при отсутствии кеша — ошибка, а не бесконечное ожидание.
2. **Ленивая Метрика.** Счётчик `mc.yandex.ru/metrika/tag.js` подключается после
   `load`, а не блокирует первый экран.
3. **HTTP/2 в nginx.** Один TLS-коннект на все ресурсы вместо очереди HTTP/1.1.
4. **SSR списков + опрос 10 секунд.** Страница `/l/<id>` приходит готовым HTML
   с сервера; изменения подтягиваются `setInterval(load, 10000)`, а не полной
   перерисовкой на клиенте.
5. **`X-Process-Time` через uht (только сервер).** На сервере в ответ добавляется
   заголовок `X-Process-Time`; это позволяет отличить медленный бэкенд от медленной
   сети. В репозитории заголовка нет: `web_api.py` его не выставляет, конфиг nginx и
   `uht` живут на сервере. Проверено поиском по коду и истории git.

   Воспроизводимо. Файл `/etc/nginx/sites-available/menu.ymayaka.ru` подключается
   внутри `http`, поэтому `log_format` в нём допустим:

   ```nginx
   log_format cooking_ext '$remote_addr - $remote_user [$time_local] "$request" '
                          '$status $body_bytes_sent "$http_referer" '
                          '"$http_user_agent" '
                          'rt=$request_time uct=$upstream_connect_time uht=$upstream_header_time urt=$upstream_response_time';

   # расширенный лог: rt — всё время запроса, urt — сколько думал uvicorn
   access_log /var/log/nginx/menu.ymayaka.ru.access.log cooking_ext;
   # то же время видно в DevTools → Network → Headers
   add_header X-Process-Time "req:$request_time up:$upstream_header_time" always;
   ```

   `uht` (`$upstream_header_time`), а не `urt` (`$upstream_response_time`): заголовок
   формируется и отправляется раньше тела, в этот момент полного `urt` ещё нет.
   Полное время uvicorn остаётся в access-логе (`urt=...`).

   Проверка (HEAD на `/api/health` даёт 405, но заголовок есть благодаря `always`):

   ```text
   $ curl -sI https://menu.ymayaka.ru/api/health | grep -i x-process-time
   X-Process-Time: req:0.002 up:0.000
   ```

6. **Кнопки входа рисуются до ответа сервера.** В карточке гостя кнопка Telegram
   (`data-link-go`, `role=button`) стоит в разметке сразу; `POST /api/link/start`
   идёт в фоне через `once("link")`, а готовый `href` подставляется в уже видимую
   кнопку. Клик до ответа показывает «Готовлю ссылку…» и ждёт тот же промис.
   Так первый экран не зависит от сети, а повторный запрос не уходит: `once()`
   удаляет ключ `FLIGHT` и при успехе, и при отказе.

## Последствия

- Первый экран не зависит от Метрики и от доступности сети; данные могут быть
  на один цикл устаревшими — это осознанный компромисс.
- Кеш версионируется (`CACHE = "kitchen-shell-v34"`); при изменении оболочки
  версию нужно поднимать, иначе пользователь останется на старом HTML.
- Опрос 10 секунд создаёт фоновую нагрузку; для страницы одного списка это дешевле,
  чем WebSocket/SSE, и не требует инфраструктуры.
- HTTP/2, `keepalive` и `uht` настраиваются на сервере, в репозитории их нет — при переезде
  сервера их нужно воспроизвести из `/etc/nginx/sites-available/menu.ymayaka.ru`. Заголовок
  `X-Process-Time` в коде сайта не выставляется: это серверная настройка, а не middleware `web_api.py`.

## Ссылки

- `web/sw.js`: `NET_TIMEOUT`, `CACHE`, обработка навигации.
- `web/index.html`: ленивая загрузка Метрики, `once()`, `tgMount()`/`vkMount()`.
- `tests/test_page_speed.py`: кнопки входа, `once()` после отказа, кэш профиля.
- `shoplists.py`: серверный `_PAGE`, `setInterval(load, 10000)`.
- `CHANGELOG.md`: записи `cccab65`, `e534d7a`.
