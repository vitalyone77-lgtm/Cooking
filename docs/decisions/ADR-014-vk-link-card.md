# ADR-014: Страница рецепта вместо «сообщенческих» фото ВКонтакте

| Поле | Значение |
|---|---|
| Статус | принято |
| Дата | 06.12.2026 |
| Автор | команда проекта |
| Ветка / коммит | `fix/vk-og-1200x630` → `9cbd313` (merge `8328986`); уточнение — `fix/vk-link-retry` → `5fb0432` (merge `518a901`); фоллбэк на обложку — `fix/vk-section-fallback` → `ca6f0cd` (merge `5644ec1`) |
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

После релиза ADR-014 живой пост показал второй риск: ВК отклоняет ссылку с квадратной
картинкой (`1024×1024`) правилом `link_photo_sizing_rule` — запись выходит без превью.
ВК ждёт горизонтальный кадр с пропорциями около 1.91:1 (1200×630, минимум 537×240).
Нужны подготовка превью до 1200×630 и прогрев кэша ссылки перед `wall.post`.

Живой пост 07.12.2026 в 09:59 MSK снова вышел без карточки, хотя превью было 1200×630.
Проверка 07.12.2026 в 10:32 MSK на отложенной записи (`publish_date` +24 ч) дала тот же
`link_photo_sizing_rule`: ВК не сделал ни одного запроса `vkShare` к `/r/<slug>` и
`/rimg/<slug>.png`. Документация ВК (`wall.post`) прямо говорит: «Если передать ссылку
без изображения, сниппет не сформируется. Чтобы получить изображение, используйте метод
`wall.parseAttachedLink`». Этот метод, как и `photos.getWallUploadServer` /
`photos.getUploadServer`, требует **пользовательский** токен; с ключом сообщества все три
возвращают код 27. Значит, без `VK_PHOTO_TOKEN` карточка-ссылка в ВК сейчас недоступна.

Проверили и путь через документы: `docs.getWallUploadServer(group_id=...)` с ключом
сообщества возвращает код 15 «User can't upload docs to this group», хотя право `docs`
в `groups.getTokenPermissions` есть; `docs.getUploadServer` — код 27. Валидный
`doc-242928153_...` получить нельзя, поэтому документ как вложение отпадает.

Остаётся нативное фото из альбома сообщества: `photo-<gid>_<id>` ВК принимает в
`wall.post` без ошибки. Значит, после двух отказов ссылки запись должна уходить не голым
текстом, а с готовой обложкой раздела.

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
5. **Горизонтальное превью 1200×630.** `recipe_pages.prepare_og_image(data)` через Pillow:
   уже готовый 1200×630 и нечитаемые байты возвращаются как есть; иначе
   `ImageOps.fit(..., (1200, 630), Image.Resampling.LANCZOS)` с центральным кропом.
   PNG остаётся PNG, остальные форматы сохраняются как JPEG качества 90 (альфа — на белом).
   `social._recipe_page_attachment` применяет функцию до `accounts.pub_recipe_add`, поэтому
   `og:image:width/height` и `/rimg/<slug>.png` для новых страниц всегда 1200×630 и проходят
   `link_photo_sizing_rule`.
6. **Проверка и повтор ссылки.** В `social.post_vk` для `http`-вложения вызывается
   `utils.checkLink(url=attachment)` (проверка на бан; ошибка только в лог) и пауза
   `LINK_WARM_PAUSE = 1.5` секунды перед `wall.post`. `pages.clearCache` убран: с ключом
   сообщества он возвращает код 27. При первом коде 100 / `link_photo_sizing_rule` ВК
   получает точный ответ в лог, пауза `LINK_RETRY_PAUSE = 3.5` секунды и повторный
   `wall.post` **с тем же вложением**. Вложение заменяется только после второго отказа:
   если передан `fallback_attachment` (обложка раздела), запись выходит с `photo-...`;
   без него — без вложения, со ссылкой в тексте.
7. **Обложка раздела — гарантированный фоллбэк.** `social.section_photo(section, gid, day)`
   поддерживает несколько ID через `|` (`obed=1|2|3`) с ротацией по дню и сезонный ключ
   `obed_winter` / `obed_spring` / `obed_summer` / `obed_autumn` по месяцу (сезонный ключ
   важнее обычного, при отсутствии — обычный). `social.first_section_photo(gid)` берёт первую
   доступную обложку, `social._fallback_photo(section)` — раздел, затем первую доступную,
   затем `function_photo()`. `social.publish` и `social.publish_feature` передают результат
   в `post_vk(..., fallback_attachment=...)`; пост без `section` тоже получает обложку,
   поэтому голым текстом запись не уходит.

## Последствия

- Без `VK_PHOTO_TOKEN` карточка-ссылка в ВК **не гарантирована**: с 07.12.2026 ключ
  сообщества не формирует сниппет, ВК требует `wall.parseAttachedLink` с пользовательским
  токеном. После двух отказов прикрепляется готовая обложка раздела (`photo-...`), поэтому
  запись выходит с картинкой; в журнал пишется точный ответ ВК.
- `docs.getWallUploadServer` с ключом сообщества даёт код 15, `docs.getUploadServer` — код 27:
  документ как вложение недоступен, путь закрыт.
- С `VK_PHOTO_TOKEN` картинка загружается нативно (`photo-...`), и стена показывает её
  независимо от парсера ссылок. Это рекомендуемый путь для карточки.
- `photos.getMessagesUploadServer` больше не используется; «тихих» постов без картинки,
  которые ВК не рендерит, нет. Ошибка 27 остаётся только в логе и не попадает в отчёт.
- В старых записях `pub_recipes` картинки могли быть JPEG при метках 1200×630 — теперь
  метки и `Content-Type` считаются по фактическому файлу.
- Нативное фото, загруженное с `VK_PHOTO_TOKEN`, требует пользовательского токена админа
  с правами `photos` и `wall`. Готовая обложка из альбома сообщества (`photo-<gid>_<id>`)
  работает и с ключом сообщества — это и есть фоллбэк.
- `VK_SECTION_PHOTOS` понимает `obed=1|2|3` (ротация по дню), сезонные ключи
  `obed_winter`/`obed_spring`/`obed_summer`/`obed_autumn` и прежний формат `obed=1`.
  Сезонные сеты можно добавлять без правки кода.
- Новых маршрутов нет: `/r/{slug}` и `/rimg/{slug}.png` уже существовали, в `web_api.py`
  по-прежнему 119 маршрутов.
- Новые страницы `/r/<slug>` получают горизонтальное превью 1200×630; старые записи
  `pub_recipes` не мигрируются — у них остаётся прежний размер.
- Публикация ссылки стала примерно на 1,5 секунды дольше из-за паузы после `utils.checkLink`.
  Если ссылка отклонена дважды, добавляется ещё 3,5 секунды на повтор с вложением.

## Проверка 07.12.2026 (обложка раздела)

- `docs.getWallUploadServer(group_id=242928153)` с боевым `VK_GROUP_TOKEN` — код 15
  «User can't upload docs to this group»; `docs.getUploadServer` — код 27. Право `docs`
  в `groups.getTokenPermissions` есть, но загрузка документов на стену сообщества закрыта.
  Валидного `doc-242928153_...` нет, поэтому отложенную запись с документом не проверяли.
- Отложенная запись (`publish_date` +24 ч, 08.12.2026 11:39 MSK, без Telegram) на новой
  странице `/r/proverka-oblozhki-razdela-vk-07-12-a55a47`: первые две попытки `wall.post`
  вернули код 100 / `link_photo_sizing_rule` с `attachments=https://...`, третья ушла с
  `attachments=photo-242928153_457239031` и вернула `{"response":{"post_id":53}}`.
- В журнале: «ссылка не принята повторно (код 100, ...), прикрепляю обложку раздела».
  Значит, фоллбэк включается сам и ВК принимает нативное фото сообщества.

## Проверка 07.12.2026 (до фоллбэка)

- Отложенная запись (`publish_date` +24 ч) с новой страницей
  `/r/proverka-otlozhennoy-kartochki-vk-07-12-74378b` и превью 1200×630.
- `utils.checkLink` для страницы и картинки — `200`, `not_banned`.
- `wall.post` дважды вернул код 100 / `link_photo_sizing_rule` («No photo given»), в том
  числе после паузы 3,5 с и с сохранённым `attachments`; третья попытка вышла без вложения.
- В nginx за это время **нет ни одного запроса** `vkShare` к `/r/<slug>` или
  `/rimg/<slug>.png`; внешний `curl` с тем же User-Agent отдаёт страницу и картинку `200`.
- `pages.clearCache`, `photos.getWallUploadServer`, `photos.getUploadServer`,
  `wall.parseAttachedLink` с ключом сообщества — код 27. `link_photo_id` с готовым фото
  сообщества ВК тоже отклонил тем же `link_photo_sizing_rule`.
- Вывод: повтор с вложением и `utils.checkLink` оставлены как безопасная страховка и
  диагностика, но карточку без `VK_PHOTO_TOKEN` они не включают. Нужен пользовательский
  токен админа (`photos`, `wall`) либо согласие на запасное фото раздела.

## Ссылки

- Код: `social.vk_photo_attachment`, `social._recipe_page_attachment`, `social.publish`,
  `social.publish_feature`, `social.post_vk`, `social._check_link`, `social.section_photo`,
  `social.first_section_photo`, `social._fallback_photo`, `social.SEASON_SUFFIX`;
  `recipe_pages.image_size`,
  `recipe_pages.image_mime`, `recipe_pages.prepare_og_image`, `recipe_pages.render`;
  `web_api.recipe_page`, `web_api.recipe_image`;
  `accounts.pub_recipe_add`, `accounts.pub_recipe_image`.
- Настройки: `config.VK_PHOTO_TOKEN`, `config.VK_GROUP_TOKEN`, `config.VK_GROUP_ID`,
  `config.VK_SECTION_PHOTOS` (`obed=1|2|3`, `obed_winter=...`), `config.WEB_APP_URL`;
  константы `social.LINK_WARM_PAUSE`, `social.LINK_RETRY_PAUSE`.
- Внешние вызовы: `utils.checkLink` (проверка на бан), `wall.post` (повтор с вложением и
  обложкой), `docs.getWallUploadServer` / `docs.getUploadServer` (проверены, закрыты).
- Тесты: `tests/test_social_images.py` (62), `tests/test_social.py` (34),
  `tests/test_social2.py` (23), `tests/test_cards_pages.py` (26),
  `tests/test_lists.py` (222).
- Коммит `ca6f0cd`, merge `5644ec1`.
