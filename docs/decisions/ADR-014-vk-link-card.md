# ADR-014: Страница рецепта вместо «сообщенческих» фото ВКонтакте

| Поле | Значение |
|---|---|
| Статус | принято |
| Дата | 06.12.2026 |
| Автор | команда проекта |
| Ветка / коммит | `fix/vk-wall-card-fallback` → `b4a6382` (merge `ddcd2d8`) |
| Связанные документы | `docs/ARCHITECTURE.md` §4.5, §4.11, `docs/STATE.md`, `docs/decisions/ADR-013-vk-images.md` |

## Контекст

ADR-013 оставил без `VK_PHOTO_TOKEN` загрузку через альбом сообщений
(`photos.getMessagesUploadServer` / `photos.saveMessagesPhoto`). Живой пост `/postvk` на стене
сообщества `https://vk.ru/kbzum` показал: ВКонтакте принимает такое фото в `wall.post` без
ошибки, но **не показывает его на стене сообщества**. Запись выходит без картинки, а фоллбэк
на страницу `/r/<slug>` не срабатывает — `vk_photo_attachment` не выбрасывает ошибку.

Дополнительно проверили страницу рецепта: `recipe_pages.render` всегда писал
`og:image:width=1200` и `og:image:height=630`, хотя нейросети отдают 768×768 или 1024×1024,
а `/rimg/<slug>.png` всегда отвечал `Content-Type: image/png`, даже когда внутри JPEG.
Для парсера ссылок ВК это риск: размеры в метках не совпадают с файлом, тип не соответствует
содержимому.

## Решение

1. **Убрать «сообщенческий» путь.** `social.vk_photo_attachment()` вызывает только
   `photos.getWallUploadServer` → upload → `photos.saveWallPhoto` с пользовательским
   `VK_PHOTO_TOKEN`. Если токена нет, функция сразу выбрасывает
   `RuntimeError("Не задан VK_PHOTO_TOKEN для загрузки фото на стену")` и не делает запросов
   к ВК. `photos.getMessagesUploadServer` / `photos.saveMessagesPhoto` из кода удалены.
2. **Страница `/r/<slug>` — основной путь без токена.** В `social.publish()` и
   `social.publish_feature()` при пустом `VK_PHOTO_TOKEN` (или отказе загрузки) сразу
   создаётся страница рецепта через `accounts.pub_recipe_add(slug, title, body, image)`,
   а в `wall.post` уходит `page_url(slug)`. ВК показывает большую карточку-ссылку с картинкой
   из `og:image`. Если страницу создать не удалось, только тогда берутся `section_photo()`
   (рецепт дня) или `function_photo()` (пост о функции).
3. **Честные метки и тип картинки.** `recipe_pages.image_size()` берёт реальные ширину и
   высоту через Pillow (фоллбэк 1200×630), `recipe_pages.image_mime()` определяет PNG/JPEG/
   WebP/GIF по сигнатуре. `web_api` передаёт картинку в `render` и отдаёт `/rimg/<slug>.png`
   с правильным `Content-Type`. Минимум ВК 537×240 соблюдается, `noindex` на странице нет.
4. **Совместимость.** `VK_PHOTO_TOKEN` остаётся необязательным: без него работает
   карточка-ссылка, с ним — нативное фото на стене. `VK_IMAGE_MODE` по-прежнему ни на что
   не влияет.

## Последствия

- Без `VK_PHOTO_TOKEN` запись ВК всегда выходит с картинкой: превью страницы `/r/<slug>`
  с той же сгенерированной картинкой или фирменной карточкой.
- `photos.getMessagesUploadServer` больше не используется; «тихих» постов без картинки,
  которые ВК не рендерит, нет. Ошибка 27 остаётся только в логе и не попадает в отчёт.
- В старых записях `pub_recipes` картинки могли быть JPEG при метках 1200×630 — теперь
  метки и `Content-Type` считаются по фактическому файлу.
- Нативное фото на стене требует пользовательского токена админа с правами `photos` и `wall`.
  Инструкция — в отчёте и `CHANGELOG.md`.
- Новых маршрутов нет: `/r/{slug}` и `/rimg/{slug}.png` уже существовали, в `web_api.py`
  по-прежнему 119 маршрутов.

## Ссылки

- Код: `social.vk_photo_attachment`, `social._recipe_page_attachment`, `social.publish`,
  `social.publish_feature`; `recipe_pages.image_size`, `recipe_pages.image_mime`,
  `recipe_pages.render`; `web_api.recipe_page`, `web_api.recipe_image`;
  `accounts.pub_recipe_add`, `accounts.pub_recipe_image`.
- Настройки: `config.VK_PHOTO_TOKEN`, `config.VK_GROUP_TOKEN`, `config.VK_GROUP_ID`,
  `config.VK_SECTION_PHOTOS`, `config.WEB_APP_URL`.
- Тесты: `tests/test_social_images.py` (59), `tests/test_social.py` (31),
  `tests/test_social2.py` (17), `tests/test_cards_pages.py` (22),
  `tests/test_lists.py` (222).
- Коммит `b4a6382`, merge `ddcd2d8`.
