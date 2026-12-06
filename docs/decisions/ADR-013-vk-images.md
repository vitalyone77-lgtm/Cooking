# ADR-013: Живые картинки в постах ВКонтакте и публикация без ошибки 27

| Поле | Значение |
|---|---|
| Статус | принято |
| Дата | 06.12.2026 |
| Автор | команда проекта |
| Ветка / коммит | `fix/vk-images` → `6a73b0b`, `fix/vk-images-group` → `8cafe47` (merge `ca941a9`) |
| Связанные документы | `docs/ARCHITECTURE.md` §4.5, §4.11, `docs/STATE.md`, `docs/decisions/ADR-011-vk-login-mobile.md`; пункт 3 заменён `ADR-014` |

## Контекст

В Telegram-канале и в черновике `/postvk` картинка блюда генерируется нейросетью, а в записи
ВКонтакте уходили статичные шаблоны из альбома сообщества (`section_photo`) или фирменная
карточка. Причина — разные пути выбора изображения:

1. `images.make_dish_image()` смотрел только на `IMAGE_PROVIDER`. По умолчанию там `card`,
   поэтому `social.build_image()` всегда отдавал карточку, даже если для канала задан
   `TG_IMAGE_PROVIDER=free/cloudflare/leonardo` и ключи на месте.
2. `social.publish()` ставил `section_photo()` раньше переданной сгенерированной картинки,
   а в режиме `VK_IMAGE_MODE=upload` при сбое загрузки не делал фоллбэка на страницу рецепта.
3. `social.vk_photo_attachment()` вызывал `photos.getWallUploadServer`, если
   `VK_IMAGE_MODE=upload`. Ключ сообщества этого делать не может — ВК отвечал ошибкой 27
   («Group authorization failed»), и пост либо выходил без картинки, либо с ошибкой в отчёте.
4. `social.publish_feature()` для ВК брал фото «Возможности помощника» из альбома, а для
   Telegram рисовал `cards.feature_card()` — картинки снова расходились.

## Решение

1. **Единый выбор провайдера.** `images.pick_provider()`: если `IMAGE_PROVIDER` оставлен
   по умолчанию (`card`), но `TG_IMAGE_PROVIDER` равен `free`, `cloudflare` или `leonardo`
   и провайдер доступен (`_available`: для `free` ключ не нужен, для `cloudflare` нужны
   `CF_ACCOUNT_ID` + `CF_API_TOKEN`, для `leonardo` — `LEONARDO_API_KEY`), используется
   он. `images.make_dish_image()` без явного `provider` разрешает провайдера через
   `pick_provider()`. Порядок остаётся `[провайдер, card]`, поэтому при сбое сети
   возвращается `cards.make_card()`. `social.build_image()` — тонкая обёртка, но теперь
   отдаёт то же живое изображение, что и канал.
2. **Приоритет сгенерированной картинки.** В `social.publish()`:
   - если `image` передан — загружается и прикрепляется именно он;
   - `section_photo()` используется только когда `image is None` (шаблон раздела — запасной
     путь, а не замена живой картинке);
   - если загрузки нет (нет картинки или ВК отказал), создаётся страница `/r/<slug>`
     (`accounts.pub_recipe_add`) с той же картинкой или карточкой, и в запись прикрепляется
     `page_url(slug)`. Так в ленте всё равно видна картинка, а ошибка 27 не попадает
     в ответ администратору.
3. **Загрузка без ошибки 27.** `social.vk_photo_attachment()` грузит на стену
   (`photos.getWallUploadServer` / `photos.saveWallPhoto`) **только** при заданном
   пользовательском `VK_PHOTO_TOKEN`. Если его нет — идёт через альбом сообщений
   (`photos.getMessagesUploadServer` / `photos.saveMessagesPhoto`) с ключом сообщества.
   Для ключа сообщества в `getMessagesUploadServer` передаётся только `group_id`: с
   `peer_id=0` ВК принимает файл, но возвращает пустой `photo`, и сохранение не проходит
   (проверено на боевом ключе). Любой отказ ВК на этом пути — `RuntimeError`; вызывающий
   код пишет предупреждение в лог и переходит на страницу рецепта. `VK_IMAGE_MODE` больше
   не выбирает сервер загрузки и оставлен только как совместимый флаг.
   **Заменено ADR-014:** ВК не рендерит фото из альбома сообщений на стене, поэтому
   «сообщенческий» путь удалён; без `VK_PHOTO_TOKEN` сразу прикрепляется страница
   `/r/<slug>`.
4. **Telegram не рисует второй раз.** Если `image` уже передан, канал публикует его как есть.
   Генерация по `TG_IMAGE_PROVIDER` остаётся только для `image is None` (например, ручная
   автопубликация без готовой картинки).
5. **Посты о функциях.** `social.publish_feature()` один раз рисует `cards.feature_card()`
   и использует её и в ВК, и в Telegram. `function_photo()` из альбома — только запасной
   вариант, если карточку не удалось загрузить; при полном сбое пост выходит без вложения,
   как раньше.

## Последствия

- В ВК, Telegram и черновике `/postvk` используется одна и та же живая картинка блюда.
- При ключе сообщества без права «Фотографии» или без `VK_PHOTO_TOKEN` запись всё равно
  выходит: с фотографией из альбома сообщений, а при отказе — со ссылкой на `/r/<slug>`
  и `og:image`. Код 27 остаётся только в логе, не в отчёте владельцу.
- `VK_PHOTO_TOKEN` необязателен. Если ВК не показывает фото из альбома сообщений на стене,
  решение — выдать ключу сообщества право «Фотографии» либо задать пользовательский
  `VK_PHOTO_TOKEN`; это конфигурация, а не изменение кода.
- `VK_IMAGE_MODE` больше ни на что не влияет; удалять его из `.env` не обязательно.
- Страница `/r/<slug>` и её `og:image` уже существовали (`accounts.pub_recipe_add`,
  `accounts.pub_recipe_image`, `web_api`), новых маршрутов нет — по-прежнему 119.

## Ссылки

- Код: `images.pick_provider`, `images._available`, `images.make_dish_image`,
  `social.build_image`, `social.vk_photo_attachment`, `social.publish`,
  `social.publish_feature`; `cards.feature_card`; `accounts.pub_recipe_add`,
  `accounts.pub_recipe_image`; `web_api` — `GET /r/{slug}`.
- Настройки: `config.IMAGE_PROVIDER`, `config.TG_IMAGE_PROVIDER`, `config.VK_PHOTO_TOKEN`,
  `config.VK_IMAGE_MODE` (совместимость), `config.SOCIAL_IMAGES`, `config.VK_SECTION_PHOTOS`.
- Тесты: `tests/test_social_images.py` (55), `tests/test_social.py` (30),
  `tests/test_social2.py` (16), `tests/test_tgimage.py` (6), `tests/test_lists.py` (222).
- Коммиты `6a73b0b` + `8cafe47`, merge `ca941a9`.
