# Текущее состояние проекта «Кухонный помощник» (Cooking)

> На 01.01.2027. `main`, последний коммит `f9282f7` (тип блюда из праздничной карточки
> обязателен для ИИ; «После Нового года» — с 1 января и без повтора чужих обложек).
> Ветки `fix/post-ny-from-jan1` (merge `f490c7f`) и `fix/holiday-required-dish`
> (merge `3ff2670`). Прод выложен на `3ff2670`; `vk:covers` не менялся
> (`holiday_post_ny` 5, `holiday_rozhestvo` 1). Коммит одних документов после
> выкладки сдвигает HEAD, но не прод.

---

## 1. Что работает стабильно

| Область | Модули | Подтверждение |
|---|---|---|
| **Ядро** | `search.py`, `ai.py`, `prompts.py`, `shopping.py`, `recipe_math.py`, `missing.py` | общие для бота и сайта, используются всеми режимами |
| **Режимы** | `day_menu.py` (меню на день), `week_menu.py` (план на 3 дня), `book.py` (книга рецептов) | есть тесты `test_book`, `test_combo`, `test_shelfcook` |
| **Telegram-бот** | `bot.py` + 11 роутеров (`bot_cook`, `bot_profile`, `bot_shop`, `bot_extras`, `bot_kbju`, `bot_vision`, `bot_diary`, `bot_social`, `bot_promo`, `bot_book`, `digest`) | тесты `test_v2_bot`, `test_buttons`, `test_diary`, `test_bot_book`, `test_kbju` и др. |
| **Сайт** | `web_api.py` (119 маршрутов), `web/index.html`, `web_db.py`, `web_pdf.py` | тесты `test_v2_web`, `test_cards_pages`, `test_job_js` |
| **Данные** | `accounts.py` (`accounts.db`, 33 таблицы, включая `promo_codes`/`promo_used`, `partners.share`/`owner_tg`, `shop_lists.saved`, `ai_foods.source`/`verified`/`suspect`), `usage.py` (`usage.db`), `web_db.py` (`web_data/web.db`), `jsonio.py`, `fsm_store.py` | SQLite + атомарная запись JSON, анкеты переживают перезапуск |
| **Деньги** | `plans.py`, `stars_rate.py`, `payanyway.py`, `referrals.py`, `partners.py` | тесты `test_payanyway`, `test_stars`, `test_friends`, `test_promo` |
| **Эксплуатация** | `backup.py`, `alerts.py`, `analytics.py`, `feedback.py` | ночные копии, тревоги, воронка |

**Проверки:**

- 76 production-модулей (`*.py` в корне и `stores/`) компилируются без синтаксических ошибок.
- **84 теста** в `tests/`; **78** подключены к `tests/run_all.sh`, **6** — нет (UI-тесты
  `test_ui1`, `test_ui2`, `test_ui_missing`, `test_ui_offline`, `test_ui_timers` без `cdp`/`pymupdf`
  дают SKIP; `test_load` запускается отдельно). Финальный полный прогон 19.12.2026
  (`check.ps1 -SkipUi -SkipLoad`, ветка `feature/ideas-dec`, после правок ревью, 83 файла): **OK 77,
  SKIP 6 (UI и нагрузка), FAIL 0, 2524 PASS** (4 мин 25 с, 4 потока). Ревью Kimi K3.1: первый круг —
  `changes required` (1 Blocker по исключениям в `book.pick`, 4 Should-fix), исправлено в `8bce5f5`,
  второй круг — `approve`. Первый прогон после месячных лимитов (81 файл) дал OK 74, SKIP 6, FAIL 1 —
  проверка текста админки в `test_monthly_limits` падала из-за слова «в день» в подписи про курс ЦБ;
  проверка исправлена. Полный прогон идёт в 4 потока (`-Jobs N`), каждый поток — в своей копии проекта.
- Книга рецептов пополняется из всех путей генерации: меню на день, план на 3 дня, напоминания
  через `day_menu.add_meal_to_book`; тест `test_menu_book` (27 проверок: пополнение книги, сборка
  меню/плана из книги без ИИ и лимита, клавиатуры отказов). Разово на проде досыпано 88 блюд из
  сохранённых меню (в книге 188 записей, включая пикшу с овсянкой).
- Месячные лимиты по 8 видам (ADR-019): `test_monthly_limits` (37 проверок), обновлены
  `test_limits`, `test_fairuse`, `test_vision`, `test_launch`, `test_v2_bot`, `test_v2_admin`,
  `test_v2_web`, `test_web_missing`, `test_audit`, `test_audit2`, `test_price_ladder`, `test_extras`,
  `test_lists`.
- Идеи 19.12.2026 (ADR-020): `test_menu_score` (7 проверок) и `test_ideas` (32 проверки:
  подсказка полки в промптах и приоритет в `book.find`/`pick`, ккал/100 г и кнопка «В дневник»
  в проверке состава, голос на сайте `/api/voice` с лимитом `voice`).

### Что вошло 01.01.2027 (карточки «После Нового года» с 1 января)

- **Что было.** Окно `holiday_post_ny` было 2–6.01, поэтому 1 января шёл обычный день
  (раздел «по КБЖУ»), а пять подготовленных карточек простаивали. При неполном
  праздничном наборе `_cover_from_ids` ротировал id по кругу и мог повторно прикрепить
  чужую карточку. Праздничный промпт всем праздникам добавлял «основательнее», духовку
  и 45–90 мин, а тип блюда из карточки передавался только как «желательно».
- **Что стало.** `calendar_themes.HOLIDAYS["holiday_post_ny"]` — 1–5.01 (пять карточек
  `457239077..081` идут по ярлыкам: лёгкий суп, тёплый салат, овощное, крупяное,
  фруктовое; 6.01 — обычный день `m01`). `social.pick_cover`/`pick_custom_cover`
  берут праздничную карточку только при `0 <= index < len(ids)`, иначе переходят к
  месячной/сезонной/старой обложке без повтора. `social._is_feast` отделяет праздничный
  стол от `holiday_post_ny`: для него — тема, лёгкая подсказка и `POST_NY_APPLIANCES`
  (плита/мультиварка/духовка/без готовки, без аэрогриля). `build_post_full` передаёт
  `required_dish` — ярлык карточки дня; `prompts.build_user_prompt` требует этот тип
  блюда обязательно (для обычных дней мягкая подсказка сохранена). В праздничные дни
  `publish` берёт готовую карточку через `custom_cover` и прикрепляет `photo-…`
  напрямую; при её отсутствии/отказе остаётся прежний запасной путь.
- **Тесты.** `test_calendar_themes` (142 проверки: окно 1–5.01, тема 1/5/6.01,
  соответствие раздела и всех 5 карточек, неполный набор без повтора, лёгкая техника
  и обязательный `required_dish` в промпте), `test_cards_style` (76: проверка
  праздничной обложки перенесена на 24.12). До кода новые проверки падали. Целевой
  прогон (`test_calendar_themes`, `test_social`, `test_social2`, `test_social_images`)
  — OK; полный `check.ps1 -SkipUi -SkipLoad` (84 файла): OK 78, SKIP 6, FAIL 0
  (04:21). `check_drift.py` — расхождений нет. Smoke прода (`3ff2670`): службы
  `Cooking` и `cooking-web` active, `/api/health` 200, `holiday_post_ny` id на месте,
  `pick_custom_cover` на 01–05.01 отдаёт `457239077..081`, `required_dish` в промпте.
- **Документы.** `docs/ARCHITECTURE.md` (4.12), `docs/decisions/ADR-015-calendar-covers.md`
  (уточнение окна), `docs/decisions/ADR-023-vk-recipe-cover-match.md` (уточнение 6),
  `docs/STATE.md`, `CHANGELOG.md`.
- **Ветка и выкладка.** `fix/post-ny-from-jan1` от `main` (`383e239`), коммит `ee9c75e`,
  merge `--no-ff` — `f490c7f`; `fix/holiday-required-dish`, коммит `f9282f7`, merge —
  `3ff2670`. Оба merge в `origin/main`; прод выложен на `3ff2670`, бэкап
  `/root/backups/predeploy/2027-01-01`.

### Что вошло 24.12.2026 (сцены карточек «Рецепт дня» ВК по категориям блюд)

- **Что было.** Карточки «Рецепта дня» ВК из `/covers` и рисованная карточка поста были одинаковыми
  внутри стиля: `cards._scene` учитывал `variant` только для `style == "newyear"` (7 разных
  новогодних карточек), остальные стили (`winter/spring/summer/autumn/mar8/maslenitsa/easter/may/default`)
  вариант игнорировали. Слоты сезонов/месяцев не несли категорию блюда, поэтому 5 карточек «После
  Нового года» (`holiday_post_ny`) и будущие сезонные/месячные наборы получались одинаковыми.
- **Что стало.** `cards.dish_code(variant)` переводит коды разделов (`zavtrak…funkcii`), названия
  разделов соцсетей и ярлыки праздников в канонические коды блюд (длинные фразы раньше коротких,
  «ё»→«е», неизвестное → `""`). `cards._dish` рисует центральное блюдо по коду для всех категорий
  (завтрак, обед, ужин, перекус, полезное, забег, масса, баланс, аюрведа, возможности, суп, овощи,
  крупы, фрукты, мясо, пирог, выпечка, блины, оладьи, сырники, начинки, кулич, пасха, крашенки,
  гриль, салат, горячее, рыба, гарнир, десерт, напиток, закуска); `_scene` для любого стиля сохраняет
  фон/палитру/рамку/подпись и сезонную основу, а героя заменяет блюдом категории; пустой/неизвестный
  вариант — прежняя общая сцена; для `newyear` сохранены ели, подарок, мандарины и прежние 7 блюд.
  `cards.make_card`/`post_card` получили необязательный `variant=""`. `calendar_themes._slot` несёт
  поле `variant` (код раздела у сезонов/месяцев, ярлык блюда у праздников), `bot_social._send_cover`
  передаёт `slot.get("variant") or cover_badge(slot)`; `social.publish` передаёт в `make_card`
  `variant=section or ""`, `social.build_image(title, text, style=None, variant=None)` берёт явный
  `variant`, иначе сначала заголовок `dish_code(title)`, затем текст; `bot_social._send_image`
  предпросмотра передаёт `variant=draft.get("section") or ""`. «Суп» в `dish_code` проверяется
  раньше ингредиентов, поэтому «Овощной суп» — `суп`.
- **Тесты.** Расширены `test_cover_variants` (47 проверок: ярлыки каждого праздника и 12 разделов
  каждого сезонного стиля дают уникальные PNG 1200×900 с общим фоном/рамкой по пикселю, детерминизм,
  разбор `dish_code` включая «суп» и «ё», неизвестный вариант равен общей сцене для всех стилей,
  сохранность 7 новогодних/обычных/промо), `test_calendar_themes` (96: `variant` слотов, очищенный
  `holiday_post_ny` первым в очереди), `test_cards_style` (61: отличия с вариантом для всех стилей,
  `make_card`/`publish` передают категорию, `build_image` — заголовок приоритетнее текста и явный
  `variant` приоритетнее заголовка). `test_social_images` — моки `build_image` принимают новый
  необязательный аргумент. До кода новые проверки падали. Целевой прогон (6 файлов:
  `test_cover_variants`, `test_calendar_themes`, `test_cards_style`, `test_social_images`,
  `test_social`, `test_social2`) — OK 6/6. Визуально проверен контактный лист из 61 карточки
  (Новогодний стол 7, После Нового года 5, Зима 12, Весна 12, Масленица, Пасха, 8 Марта,
  23 Февраля, Майские): внутри каждого стиля блюда разные, палитра/рамка/основа общие. Полный прогон
  `check.ps1 -SkipUi -SkipLoad` (83 файла): OK 77, SKIP 6, FAIL 0, **2609 PASS** (03:37).
  `check_drift.py` — расхождений нет.
- **Ревью Kimi K3.1 (первый круг — `changes required`).** Should-fix: `social.build_image` разбирал
  весь текст и мог взять «овощи» вместо «супа»; предпросмотр `/postvk` не передавал `section` и мог
  отличаться от публикации; тест `build_image` сравнивал картинки с разными заголовками. Nit:
  проверка палитры в тесте была тавтологичной, а «без варианта не изменилась» сравнивала вызов с
  самим собой. Исправлено: «суп» раньше ингредиентов в `dish_code`; `build_image(..., variant=None)`
  берёт явный `variant`, затем заголовок, затем текст; `_send_image` передаёт `draft["section"]`;
  тесты шпионят за `make_card`/`publish`, проверяют общий фон по пикселю и неизвестный вариант для
  всех стилей. Второй круг — `approve with nits`: ниты только по документации (добавлен
  `tests/test_social_images.py` в список затронутых файлов, перечни правил и описание проверки
  фона приведены к коду), исправлены.
- **Документы.** `docs/designs/vk-cover-dish-scenes.md`,
  `docs/decisions/ADR-022-vk-cover-dish-scenes.md`, `docs/ARCHITECTURE.md` (4.12, 4.15, 4.18),
  `docs/STATE.md`, `CHANGELOG.md`.
- **Ветка и выкладка.** `feature/vk-cover-dish-scenes` от `main` (`6a895fa`), коммит `7790525`,
  merge `--no-ff` в `main` — `16644b7`, пуш в `origin/main`. Деплой на прод (`16644b7`): службы
  `Cooking` и `cooking-web` active, `/api/health` 200. Сброс в `vk:covers` только ключа
  `holiday_post_ny` (прежние 5 id `457239069, 457239073..457239076` — в бэкапе
  `/root/backups/vk_covers_before_holiday_post_ny_2026-12-24.json`; `holiday_newyear` 7, `pending`
  и `quota` не тронуты). Smoke: `progress()` — 7/229, `next_needed_cover()` → `holiday_post_ny`,
  «После Нового года: лёгкий суп 1/5». Старые 5 фото владелец удаляет из альбома сам и присылает
  боту 5 новых ссылок.

### Что вошло 26.12.2026 (рецепт дня ВК совпадает с заготовленной карточкой праздника)

- **Что было.** В праздничные окна `social.section_for(variant, day)` выбирал раздел «Рецепта дня»
  только по перемешанному циклу 11 разделов и не знал ярлыка заготовленной карточки этого дня
  (`HOLIDAYS[key]["days"]`): рецепт мог быть «завтраком», а к посту прикреплялась карточка
  «горячее». `social.pick_custom_cover` брал карточку праздничного слота по `day.toordinal() % len(ids)`,
  а не по номеру дня внутри окна, поэтому даже порядок карточек мог съезжать относительно заготовки.
- **Что стало.** `calendar_themes.holiday_card(day)` возвращает запланированную карточку активного
  праздника (`{**days[index], "key", "index", "title"}`, `index = (day - start_date).days`) или `None`
  вне окна; приоритет пересекающихся окон — как у `holiday_at`. `social.HOLIDAY_BRIEFS` —
  таблица на все 28 уникальных ярлыков праздников: `ярлык → (раздел, подсказка ИИ, хештеги)`;
  раздел равен ярлыку, поэтому `cards.dish_code(section)` совпадает с категорией заготовленной
  карточки. `social.section_for` при активном `holiday_card(day)` возвращает запись из
  `HOLIDAY_BRIEFS` и не зависит от `variant` («Другой рецепт» не меняет категорию); вне праздников —
  прежний цикл 11 разделов. `social.pick_custom_cover` в праздничный день выбирает id слота с
  индексом `(day - start_date).days`; месячные/сезонные слоты по-прежнему ротируются по коду
  раздела рецепта и `day.toordinal()`. Подсказка раздела попадает в `variety_hint` запроса и
  проходит в `publish`/`_send_image` как `variant` рисованной карточки.
- **Тесты.** Расширен `test_calendar_themes` (116 проверок: `holiday_card` на 24–30.12 и `None` вне
  окна, полнота `HOLIDAY_BRIEFS` на все ярлыки, для каждого праздника в активные дни окна
  `section_for(0/1)` равен описанию ярлыка и совпадает по `dish_code`, 7 новогодних id прикрепляются
  по дням окна и совпадают с категорией рецепта, зимние слоты выбираются по разделу рецепта,
  проверка 26.12 — «горячее» и подсказка в `variety_hint`). До кода падал на
  `AttributeError: holiday_card`. В `test_social` проверка подсказки в `variety_hint` брала только
  `social.SECTIONS` и в праздник 26.12 падала — теперь сверяет `section_for(0)[1]`.
  Целевые прогоны `test_calendar_themes`, `test_cover_variants`,
  `test_cards_style`, `test_social2`, `test_social`, `test_social_images` — OK. Первый полный прогон
  `check.ps1 -SkipUi -SkipLoad` (83 файла) дал FAIL 1 (`test_social`); после правки проверки повторный
  прогон — OK 77, SKIP 6, FAIL 0; `check_drift.py` — расхождений нет.
- **Документы.** `docs/designs/vk-recipe-cover-match.md`, `docs/decisions/ADR-023-vk-recipe-cover-match.md`,
  `docs/ARCHITECTURE.md` (4.12, 4.19), `docs/STATE.md`, `CHANGELOG.md`.
- **Ревью Kimi K3.1.** `approve with nits`: блокеров и should-fix нет; нит — лишняя секция
  «Goldfish-аудит» в дизайн-доке (удалена, замечания перенесены в «Решения»).
- **Ветка и выкладка.** `fix/vk-recipe-cover-match` от `main` (`54a356e`), коммит `273d3fc`,
  merge `--no-ff` в `main` — `ad402ff`, пуш в `origin/main`. Деплой на прод (`ad402ff`): бэкап
  `/root/backups/predeploy/2026-12-26`, службы `Cooking` и `cooking-web` active, `/api/health` 200.
  Smoke: `holiday_card(26.12)` → «горячее» (`holiday_newyear`, index 2), `section_for(0, 26.12)` →
  «горячее», `HOLIDAY_BRIEFS` — 28 ярлыков; `vk:covers` не тронут. После деплоя: первый полный
  прогон дал FAIL 1 (`test_speed`, флак таймингов под 4 потоками), отдельно `test_speed` — OK;
  повторный полный прогон `check.ps1 -SkipUi -SkipLoad` (83 файла) — OK 77, SKIP 6, FAIL 0 (03:36).

### Что вошло 28.12.2026 (обложки ВК «период × тип блюда» в улучшенном Pillow-стиле)

- **Что было.** `bot_social._send_cover` рисовал обложку `/covers` через `cards.post_card(...,
  size=(1200, 900))`: старый «книжный» стиль с заголовком-слотом («Обед, зима») и сезонной
  сценой справа, тип блюда не был главным, размер не совпадал с обложкой ВК 1200×630. В очереди
  `/covers` было 7 праздничных окон (229 слотов), старорусских праздников не было.
- **Что стало.** Новый модуль `cover_art.py`: `group_card(type_title, period, *, style="default",
  period_code="", variant="", size=(1200, 630), badge="РЕЦЕПТ ДНЯ") -> bytes` (PNG 1200×630,
  рендер 2× + LANCZOS). Слева бейдж «РЕЦЕПТ ДНЯ», крупный тип блюда (`_fit_title`: кегль 112→42,
  до 2 строк, проверка ширины каждой строки, fallback до 18 с «…»), акцентная черта, период,
  подвал «Кухонный помощник · menu.ymayaka.ru»; справа скруглённая плитка с тенью, градиентом
  (`TILE_GRADIENTS`, 17 кодов), свечением, детерминированным бумажным зерном
  (`random.Random(7).randbytes` → `ImageChops.add`, без numpy), орнаментом периода (`_pattern_*`;
  для Масленицы и Рождества — авторские `_decor_maslenitsa`/`_decor_rozhestvo`) и многослойным
  героем по `cards.dish_code(type_title or variant)` (`_HEROES`, 37 героев, fallback «горячее»).
  Полупрозрачные элементы рисуются на отдельных RGBA-слоях и композитятся (`_layer`, `_Pen`,
  `_soft_ellipse`, `_glow`). Палитры — `cards.PALETTES`, акценты — `COVER_ACCENTS` для
  `maslenitsa`/`rozhestvo`, для остальных `cards._readable(pal["accent"])` и
  `_mix(pal["circle"], BG, 0.42)`; месяц берёт сезонный градиент через `MONTH_SEASON`.
  В `calendar_themes.py` добавлены `TYPE_LABELS` (12 типов), `PERIOD_TITLES` (12 периодов), 5
  новых праздников по одной карточке: `holiday_rozhestvo` (07.01, «Сочиво»), `holiday_kreschenie`
  (19.01, «Кутья»), `holiday_troitsa` (Пасха+49, «Зелёные щи»), `holiday_kupala` (07.07, «Ягодный
  пирог»), `holiday_pokrov` (14.10, «Осенний пирог»), и `cover_group(slot)` →
  `{type, period, period_code, style, variant}`; `progress().total` — 234. В `cards.py` — 5
  палитр (`rozhestvo`, `kreschenie`, `troitsa`, `kupala`, `pokrov`) с уникальными `circle`,
  правила `_DISH_RULES` и сцены `_dish` для новых ярлыков; `social.HOLIDAY_BRIEFS` — 33 ярлыка.
  `bot_social._send_cover` вызывает `calendar_themes.cover_group(slot)` и
  `cover_art.group_card(spec["type"], spec["period"], style=spec["style"],
  period_code=spec["period_code"], variant=spec["variant"])`; старый `cards.post_card` из
  `_send_cover` убран. Ручной процесс (`pending`, `save_cover_link`, `vk:covers`) не менялся;
  `cards.post_card`/`make_card` для рецептов, постов и промо не менялись.
- **Тесты.** Новый `tests/test_recipe_card_groups.py` (89 проверок: контракт `group_card`: PNG
  1200×630, >20 КБ, >200 цветов, детерминизм байт-в-байт, 12 типов и 12 разных плиток-героев при
  одном периоде, все 12 праздников + 4 сезона + 12 месяцев через `cover_group` + `group_card`,
  сравнение правых плиток при одинаковом тексте, fallback неизвестного типа/варианта на
  «горячее», регрессии `_fit_title` (многоточие при усечении до 2 строк всегда; длинное
  слово без пробелов укорачивается с «…»), длинные
  заголовки с проверкой `gap_clear` — тёмные пиксели заголовка не заходят на плитку, 5 новых
  праздников, `cover_group`, палитры, `_send_cover` через шпион `cover_art.group_card` и запрет
  `cards.post_card`, сохранность старых `post_card`/`make_card`). Обновлены
  `test_calendar_themes` (07.01 → `holiday_rozhestvo`, `total == 234`, даты skip-теста 21/28.01.2027,
  т. к. 10.01 попадало в окно Крещения), `tests/run_all.sh` (+файл). Целевой прогон 5 файлов
  (`recipe_card_groups`, `calendar_themes`, `cards_style`, `cover_variants`, `promo_cards`) — OK 5/5.
  Визуально сверены утверждённые прототипы `improved/01_maslenitsa_bliny.png`,
  `improved/02_rozhestvo_sochivo.png`, контактные листы 12 типов, 16 периодов, 5 праздников и
  длинных заголовков. Полный прогон `check.ps1 -SkipUi -SkipLoad` (84 файла): OK 78, SKIP 6,
  FAIL 0; `check_drift.py` — расхождений нет.
- **Ревью Kimi K3.1.** Два круга `changes required` (усиление тестов плиток/fallback, все праздники/сезоны/месяцы через `cover_group` + `group_card`; контракт `/covers` в `ARCHITECTURE.md`; `_fit_title`: многоточие при усечении и для длинного слова без пробелов; docstring `holiday_window`), исправлено; финальный вердикт — `approve`.
- **Документы.** `docs/designs/vk-recipe-day-card-groups.md`,
  `docs/decisions/ADR-024-vk-cover-groups.md`, `docs/ARCHITECTURE.md` (4.12, 4.19, 4.20),
  `docs/STATE.md`, `CHANGELOG.md`.
- **Ветка и выкладка.** `feature/vk-cover-groups` от `main` (`1795e72`), коммит `d02cef0`,
  merge `--no-ff` в `main` — `925eb9a`, пуш в `origin/main`. Деплой на прод (`925eb9a`):
  бэкап `/root/backups/predeploy/2026-12-28`, службы `Cooking` и `cooking-web` active,
  `/api/health` 200. Smoke прода: `progress()` — 9/234, 12 праздников,
  `next_needed_cover()` → `holiday_post_ny` («Овощное» / «После Нового года»), `cover_group` +
  `cover_art.group_card` → PNG 1200×630 (430 КБ).

### Что вошло 21.12.2026 (разнообразие «Рецепта дня», premium-рецепты без лимита, оценка дневника A–E)

- **Что было.** «Рецепт дня» шёл жёсткой ротацией разделов, в будни — только 15–30 мин и 4 техники,
  в выходные — только духовка/аэрогриль и 45–90 мин; `_variety_for` ежедневно подмешивал тему месяца
  с цитрусами, а `season_line()` зимой/весной перечислял цитрусовые. История хранила только названия,
  поэтому продукты и способ готовки могли повторяться. У `premium` 101-й рецепт получал отказ по
  лимиту `recipe=100/m`, при этом счётчик показывался в боте и на сайте. Дневник не показывал оценку
  полезности A–E.
- **Что стало.** `social.section_for` — перемешанный цикл из 11 разделов от `SECTION_EPOCH` (без
  повторов внутри цикла и на стыке, `variant` сдвигает). Техника/время обычных дней — из общих
  `APPLIANCES` (5, включая сборку без готовки) и `TIMES` (15–90), детерминированно с исключением
  вчерашних при наличии альтернатив; праздник сохраняет тему и набор духовка/45–90. В обычные дни
  `Тема:` в `variety_hint` нет; из `_SEASON_FRESH` убраны цитрусовые, `season_line()` — «Сейчас в
  сезон: …». `social:history` хранит `titles` и `items` (`title/products/method/day`, до 40; старый
  формат без `items` синтезируется); `build_post_full` отдаёт `products`/`method`, `publish(...,
  products=None, method=None)` разбирает `body`/`text`, `bot_social` передаёт метаданные черновика;
  `prompts.build_user_prompt` добавляет запреты по `avoid_products` (последние 5 блюд, до 12
  продуктов) и `avoid_methods`. `usage.try_spend` для `premium`/`recipe` лимит не применяет,
  `usage.left(premium,"recipe")` → `None` (счётчик скрыт; `left_text` пуст, `/api/me` без
  `left.recipe`), `plans.limits_of("premium")["recipe"]` остаётся `(100,"month")`; после 100
  текстовых генераций `_set_cheap` включает дешёвый каскад. `free`/`anon` — прежние лимит, счётчик
  и отказ с книгой. `web_api._diary_payload` отдаёт `score`, `bot_diary.diary_view` добавляет строку
  «🥗 Оценка полезности рациона: …» после Б/Ж/У, `web/index.html` (`diaryCards`) выводит
  `esc(d.score.line)` под Б/Ж/У.
- **Тесты.** Обновлены `test_calendar_themes`, `test_social`, `test_social2`, `test_fairuse`,
  `test_monthly_limits`, `test_menu_score` (новые проверки разделов/техник/времени/истории/промпта,
  premium без лимита и порога 100, скрытие счётчика только у premium, оценка дневника A/B и D/E в
  боте и `/api/diary`). До кода новые проверки падали. Полный прогон 21.12.2026
  (`check.ps1 -SkipUi -SkipLoad`, 83 файла): OK 77, SKIP 6, FAIL 0, **2552 PASS** (3 мин 29 с).
- **Документы.** `docs/designs/recipe-variety-diary.md`, `docs/decisions/ADR-021-recipe-variety-diary.md`,
  `docs/ARCHITECTURE.md` (4.16, 4.17), `docs/STATE.md`, `CHANGELOG.md`.

### Что вошло 11.12.2026 (таймер подсушивания, одинаковые меры, чиабата в хлебе)

- **Что было.** «Подсушите ломтик чиабаты на сковороде по 1,5–2 мин с каждой стороны» оставалось
  без таймера — в списке глаголов готовки не было «подсушить». В шагах количества иногда писались
  только в граммах, хотя сверху в «Продуктах» мера бытовая. «Чиабата» попадала в «📦 Прочее».
- **Что стало.** `timers._COOK_RE` и JS `hasCook` (`web/index.html`) знают `подсуш`. В
  `prompts.COOKING_RULES` — правило «ОДИНАКОВЫЕ КОЛИЧЕСТВА В СПИСКЕ И ШАГАХ», в
  `prompts.MEASURE_TAIL` — напоминание повторять в шагах ровно то же количество и те же граммы,
  что в «Продукты:». `shopping._DEPARTMENT_RULES`: `чиабат\w*` вместо `чиабатт\w*`.
- **Тесты.** `test_bot_timers` — таймер на подсушивание; `test_recipe_quality` — правило мер,
  напоминание, «чиабата — хлеб», совпадение `подсуш` в Python и JS. Прогон: 64/64 rc=0,
  **2245 PASS**, FAIL — 0. `check_drift.py` — чисто.
- **Живой рецепт.** Прод-генерация с чиабаттой: хлебный отдел верный, 8/8 продуктов с бытовой
  мерой первой, в шагах количества повторяют список; таймеры у жарки/прогревания на месте.
- **Выкладка.** Код `7d385d9`; merge — `0b960a9`; прод — `0b960a9`; службы active,
  `/api/health` 200.

### Что вошло 11.12.2026 (input поверх кнопки: работает и в Opera)

- **Что было.** В Opera тап по «📷 Снять на камеру» не открывал камеру (в Яндекс.Браузере
  открывал): Opera не активирует label, который ссылается на визуально скрытый input.
- **Что стало.** `viewLabel`: `<label class="lbpick" for="lb…">` содержит сам
  `input[type=file]` и подпись-кнопку. Input растянут на всю кнопку
  (`position:absolute; inset:0; width/height:100%; opacity:0`) и ловит тап напрямую —
  без JS и без label-активации; `display:none`/`pointer-events:none` не используются.
  Камера — `capture="environment"`, галерея — без `capture`; `change` пишет файл в
  `LBL.files[i]` и обновляет подпись.
- **Тесты.** `test_recipe_quality` — 4 label с input внутри, input накрывает кнопку, `capture`
  только у камеры; `test_buttons` — PASS. Прогон: 64/64 rc=0, **2240 PASS**, FAIL — 0.
  `check_drift.py` — чисто.
- **Выкладка.** Код `1878a14`; merge — `b1901d4`; прод — `b1901d4`; службы active,
  `/api/health` 200.

### Что вошло 11.12.2026 (промежуточный шаг: нативные label)

- **Что было.** «Снять на камеру» не реагировала: мобильные браузеры и Telegram WebView
  блокируют программный `input.click()` для скрытого `input[type=file]`.
- **Что стало.** `<label class="btn ghost" for="lb0-cam">` / `for="lb0-gal">`, `.lbinput` скрыт
  через `1px + opacity:0 + pointer-events:none`; ветка `data-lb-pick` удалена.
- **Итог.** В Opera label-активация для такого input не сработала — заменено input'ом поверх
  кнопки (блок выше).

### Что вошло 11.12.2026 (промежуточный шаг: две кнопки через JS)

- **Что было.** После снятия `capture` единственный input на телефоне сразу открывал галерею —
  снять состав на камеру стало нельзя.
- **Что стало.** `viewLabel` в `web/index.html`: у каждого продукта две кнопки в ряд (`.lbrow`).
  «📷 Снять на камеру» (`data-lb-pick="lb0-cam"`) открывает скрытый `input#lb0-cam` с
  `capture="environment"`; «🖼 Выбрать из галереи» (`data-lb-pick="lb0-gal"`) — `input#lb0-gal`
  без `capture`. Для второго продукта — `lb1-cam`/`lb1-gal`. Выбор из любого инпута пишет файл в
  общий `LBL.files[i]` и обновляет подпись с именем; «Проверить» берёт последнее выбранное фото.
- **Тесты.** `test_recipe_quality` — две кнопки на продукт, `capture` только у камеры, галерея
  без `capture`, общий `LBL.files`; `test_buttons` — привязка по id, новых `data-*` без
  обработчика нет. Прогон: 64/64 rc=0, **2239 PASS**, FAIL — 0. `check_drift.py` — чисто.
- **Выкладка.** Код `a98ac7b`; merge — `b0f2dd1`; прод — `b0f2dd1`; службы active,
  `/api/health` 200.
- **Итог.** Этот вариант заменён нативными `<label for=…>` (блок выше): в мобильных WebView
  программный `input.click()` по скрытому инпуту не срабатывает.

### Что вошло 11.12.2026 (живой смок-тест: DeepSeek, таймеры, галочки, выбор файла)

- **Что было.** DeepSeek стоял последним, и бесплатные модели портили русский и меры; в шагах
  подготовки появлялись минуты и кнопки таймеров; в новом рецепте оставались старые галочки
  «куплено»; в «Проверке состава» выбор файла не открывал диалог на телефоне.
- **LLM.** `config.LLM_PROVIDER=deepseek` по умолчанию; `ai.provider_chain()` в
  `deepseek`/`auto`/неизвестном режиме — DeepSeek → Groq → OpenRouter free. Прод-`.env`:
  `LLM_PROVIDER=deepseek`. DeepSeek Vision и Groq Whisper не менялись.
- **Минуты.** `prompts.COOKING_RULES`: минуты только для нагрева/ожидания; `timers.has_cooking`
  и `timers.step_timers` не дают кнопку шагу из одной нарезки/мойки/смешивания. То же в
  `bot_cook.render`, `recipe_share.py` и JS `hasCook`/`stepTimers`.
- **Галочки.** `finishJob` на сайте очищает `localStorage["buy"]` при новом рецепте/меню;
  «Моя полка» не затрагивается.
- **Файл.** Кнопка `data-lb-pick` вызывает `input.click()`; нативный input без `capture`;
  рядом видно имя выбранного файла, `LBL.files` обновляется по `change`.
- **Тесты.** `test_ai_chain` — DeepSeek первым, Groq вторым, OpenRouter резервом;
  `test_bot_timers` — нарезка/мойка без таймера, маринование с таймером, то же в готовке по
  шагам; `test_recipe_quality` — правило минут и статика сайта. Прогон 11.12.2026:
  64/64 rc=0, **2237 PASS**, FAIL — 0. `check_drift.py` — расхождений нет.
- **Выкладка.** Код `bcbe36e`; merge — `e8fdf8e`; прод — `e8fdf8e`; службы active,
  `/api/health` 200.

### Что вошло 10.12.2026 (живая доработка: паста, меры, оценки A–E)

- **Что было.** «Паста» и её виды уезжали в «📦 Прочее»; сливочное масло и болгарский перец
  попадали не в свой отдел; в «Продукты:» меры иногда начинались с граммов; оценка состава
  A–E была без цвета и без справки.
- **Отделы.** `shopping._DEPARTMENT_RULES`: паста, пенне, фузилли, спагетти, тальятелле,
  фарфалле, орзо, лазанья — в крупы/макароны; том ям, мисо, карри и зубная паста — в «Прочее»;
  томатная/арахисовая/ореховая/шоколадная паста — в бакалею. Словарь расширен по всем шести
  отделам (сливочное масло — молочное, болгарский перец — овощи, крупы, мясо, рыба, молочка,
  заморозка).
- **Меры.** `COOKING_RULES`, `SYSTEM_PROMPT`, `DAY_MENU_SYSTEM_PROMPT`: в «Продукты:» и в шагах
  сначала бытовая мера, в скобках точные граммы/мл; старые примеры с граммами впереди убраны,
  в шагах жёстко запрещены только граммы без бытовой меры. В конец запроса добавлен
  `prompts.MEASURE_TAIL` (проверка формата и запрет подмены продуктов сезонными); без цели
  строка «🎯 Цель» не запрашивается.
- **Оценки.** Сайт — цветной бейдж `score-A`…`score-E` и справка «Что значат буквы A–E?»;
  бот — кружок `SCORE_EMOJI` (🟢 A/B, 🟡 C, 🟠 D, 🔴 E) и кнопка `lb:help` с `SCORE_LEGEND`.
- **Тесты.** `tests/test_recipe_quality.py` — 58 проверок (было 29). Прогон 10.12.2026:
  64/64 rc=0, **2226 PASS**, FAIL — 0. `test_load`: бот 7,6 с, сайт 8,3 с, ошибок 0.
  `check_drift.py` — расхождений нет.
- **Живая проверка.** На проде «паста, курица, шпинат, сливки, сыр» → паста с курицей и
  шпинатом у Groq и OpenRouter free; отделы верные (паста — крупы, курица — мясо, сливки/сыр —
  молочное). Меры в шагах есть, но в списке «Продукты:» свободные модели иногда ставят граммы
  впереди — правило в промпте задано, соблюдение зависит от модели.
- **Выкладка.** Код `323cf08` и `acdb494`; merge и прод — `6558398`; службы active, `/api/health` 200.

### Что вошло 09.12.2026 (качество рецептов и бесплатный каскад LLM)

- **Что было.** В шагах рецепта ингредиенты назывались без количества; список «что использовать»
  воспринимался как заказ на всё блюдо; проверка состава не давала простого вывода; покупки шли
  плоским списком; каскад LLM начинался с платного DeepSeek.
- **Меры в шагах.** `prompts.COOKING_RULES`, `SYSTEM_PROMPT`, `DAY_MENU_SYSTEM_PROMPT`: в каждом
  шаге у каждого ингредиента бытовая мера и в скобках точные граммы/мл; меры сходятся с разделом
  «Продукты».
- **Флаги наличия.** `prompts.availability_block`: по умолчанию 3–5 сочетающихся продуктов + 1–2
  добавки; `only_available` — только продукты пользователя (плюс вода, соль, перец, растительное
  масло); `use_all` — каждый продукт из списка; вместе — использовать всё и ничего не добавлять.
  Галочки в боте (`confirm:opt:only/all`, `vp:o:only/all` после фото) и на сайте (`#only-av`,
  `#use-all`); API — `Params.only_available/use_all`.
- **Рейтинг состава.** `vision.LABEL_PROMPT` — оценка A–E с расшифровкой, конкретная частота и
  вердикт при двух фото; `_label_result` нормализует, `check_label(images, goal_text)` учитывает
  цель профиля, `max_tokens` — 1100. `bot_extras.label_text` и сайт ставят «Итог», «Оценка состава»
  и «Как часто» в начало.
- **Отделы покупок.** `shopping.department_of`/`group_terms`: 7 отделов, «🧊 Заморозка» только для
  замороженного, незнакомое — «📦 Прочее»; `format_shopping_message`, `format_store_links`,
  `web_api.links_for` и сайт группируют список по отделам.
- **Каскад LLM.** `ai.provider_chain`: `LLM_PROVIDER=auto` — бесплатные модели OpenRouter
  (`OPENROUTER_FREE_MODELS`), затем Groq (`openai/gpt-oss-120b`; `llama-3.3-70b-versatile` отключена
  09.12.2026), последним платный DeepSeek; у OpenRouter выключен reasoning, у gpt-oss —
  `reasoning_effort: low`. Список моделей меняется через `.env`; явный `LLM_PROVIDER` ставит провайдера первым.
- **Тесты.** Новые `tests/test_recipe_quality.py` (29) и `tests/test_ai_chain.py` (9); обновлены
  `test_extras`, `test_lists`, `test_gen`. Прогон 09.12.2026: 64/64 rc=0, **2192 PASS**, FAIL — 0.
  `test_load`: бот 6,2 с, сайт 9,3 с, ошибок 0. `check_drift.py` — расхождений нет.
- **Живая проверка.** С прод-сервера: 12 бесплатных моделей OpenRouter; `nvidia/nemotron-3.5-lightning:free`
  и `nvidia/nemotron-3-ultra-550b-a55b:free` ответили по-русски с `reasoning: disabled`;
  `google/gemma-4-*` временно 429, `meta/muse-ember-1.1` требует reasoning.
- **Выкладка.** Код `c31fc14`; merge и прод — `bc98429`; на проде `LLM_PROVIDER=auto`.

### Что вошло 08.12.2026 (годовой календарь обложек и разнообразие рецепта дня)

- **Что было.** `social.build_post_full()` всегда просил у ИИ плиту и 30 минут;
  обложки жили только в `VK_SECTION_PHOTOS` (один-три ID на раздел и сезонный ключ),
  без праздников, месяцев и раздельных карточек для каждого типа блюда.
- **Календарь.** Новый `calendar_themes.py`: 5 праздничных окон, 12 месяцев, 4 сезона,
  в каждом месяце и сезоне — 12 слотов разделов; всего 217 слотов. Праздник важнее
  месяца, месяц — сезона. `theme_for(day)` отдаёт тему и подсказку для ИИ.
- **Обложки.** `social.pick_cover(section, gid, day)` идёт по цепочке
  праздник → `<code>_m12` → `m12` → `<code>_winter` → `winter` → база раздела →
  `first_section_photo` → `function_photo`; внутри слота фото ротируются по дню.
  Хранение — `accounts.sess_set("vk:covers", ...)` + `sess_mark_forever`; старый
  `VK_SECTION_PHOTOS` читается как раньше и объединяется без дублей.
- **Рецепт дня.** `social._variety_for(day, variant, hint)`: будни — Плита/Мультиварка/
  Аэрогриль/без варки и 15/20/30 мин; выходные — Духовка/аэрогриль и 45/60/90 мин;
  праздник — Духовка и 60/90/45 мин. `variety_hint` = раздел + тема календаря + день.
- **Утренний генератор.** Задача `vk_covers` в 10:00 `REMINDER_TIMEZONE`:
  `bot_social.daily_cover_job` берёт одну карточку из `next_needed_cover(day)`
  (праздник ≤21 дня → текущий сезон → следующий → месяцы текущего → следующего →
  дальние сезоны → остальные месяцы), рисует через `images.make_dish_image(scene=...)`
  и присылает владельцу с кнопками «Перерисовать» / «Пропустить».
- **Ручная загрузка.** `/covers` показывает прогресс; ссылка `vk.com/vk.ru/photo-...`
  (или `pid` ответом) сохраняется в ожидающий слот, owner проверяется по `VK_GROUP_ID`,
  дубли не добавляются. Загрузка в альбом ВК остаётся ручной: ключ сообщества не умеет
  загружать фото (коды 15/27).
- **Визуал обложек.** `COVER_PROFILES` и промпты праздников/месяцев/сезонов переписаны
  на атмосферный кулинарный натюрморт: сервировка, ингредиенты, посуда и сезонный декор
  вместо одного готового блюда крупным планом. В каждый промпт слота добавлен явный
  запрет (`COVER_RULE_RU`/`COVER_RULE_EN`). Для обложек `images.make_dish_image(scene=...)`
  заказывает 1024×768 и приводит ответ провайдера к 4:3 (`images._landscape`), рецепт дня
  остаётся квадратным 768×768.
- **Тесты.** Новый `tests/test_calendar_themes.py` (окна, приоритет, ротация, очередь,
  `skipped`, прогресс 217, парсинг ссылок, сохранение, ротация техники/времени,
  атмосферные промпты и горизонтальный размер обложки).
  `test_audit2` проверяет задачу `vk_covers`; `test_social`/`test_social2` обновлены
  под новую подсказку.
- **Прогон 08.12.2026.** `sh tests/run_all.sh`: 62/62 rc=0, **2154 PASS**, FAIL — 0.
  `test_load`: бот 8,4 с, сайт 10,3 с, ошибок 0. `check_drift.py` — расхождений нет.
- **Выкладка.** Код `1ca7546`, уточнение визуала — `9bce88e`; merge и прод — `e1581cc`;
  `Cooking`/`cooking-web` active, health 200.

### Что вошло 08.12.2026 (ВК: обложка раздела как фоллбэк)

- **Что было.** После двух отказов `link_photo_sizing_rule` запись выходила голым текстом;
  `section_photo` знал только один ID на раздел и не поддерживал сезоны. Путь через документы
  не проверялся.
- **Документы закрыты.** `docs.getWallUploadServer(group_id=242928153)` с боевым
  `VK_GROUP_TOKEN` — код 15 «User can't upload docs to this group» (право `docs` при этом
  есть), `docs.getUploadServer` — код 27. Валидного `doc-...` нет, документ отпал.
- **Что стало.** `social.post_vk(..., fallback_attachment=...)`: первые две попытки идут
  ссылкой, после второго отказа ставится `photo-<gid>_<id>`, ссылка остаётся в тексте.
  `social.publish` / `publish_feature` передают `social._fallback_photo(section)` — раздел,
  первая доступная обложка, затем `function_photo()`; пост без `section` тоже с обложкой.
  `social.section_photo(section, gid, day=None)` понимает `obed=1|2|3` (ротация по дню) и
  сезонные ключи `obed_winter`/`obed_spring`/`obed_summer`/`obed_autumn`.
- **Тесты.** Красная фаза: `test_social2` — `TypeError`, `test_social_images` — 1 падение,
  `test_social` — новые проверки `post_vk`. Зелёная: `test_social2` — 23,
  `test_social_images` — 62, `test_social` — 34, `test_lists` — 222.
- **Прогон 08.12.2026.** `sh tests/run_all.sh`: 61/61 rc=0, **2082 PASS**, FAIL — 0.
  `test_load`: бот 7,4 с, сайт 9,6 с, ошибок 0. `check_drift.py` — расхождений нет.
- **Выкладка.** Код `ca6f0cd`; merge и прод — `5644ec1`; health 200.
- **Живая проверка.** Отложенная запись (`publish_date` +24 ч, без Telegram) на странице
  `/r/proverka-oblozhki-razdela-vk-07-12-a55a47`: два `wall.post` — код 100 /
  `link_photo_sizing_rule`, третья попытка с `attachments=photo-242928153_457239031` —
  `{"response":{"post_id":53}}`. Запись вышла 08.12.2026 в 11:39 MSK, владелец подтвердил:
  картинка на стене есть.

### Что вошло 07.12.2026 (ВК: повтор с вложением и проверка ссылки)

- **Что было.** При первом коде 100 / `link_photo` `social.post_vk` сразу убирал вложение
  и повторял запись без картинки; `social._warm_link` вызывал `pages.clearCache`, который
  ключу сообщества отвечает кодом 27, а ответ не разбирался — в журнале не было причины.
- **Что стало.** `social._check_link` вызывает `utils.checkLink` (проверка на бан, не прогрев
  OG-кэша). При первом `link_photo` пишется точный ответ ВК, пауза `LINK_RETRY_PAUSE = 3,5` с
  и повтор `wall.post` с тем же вложением; сброс вложения — только после второго отказа.
  `social.post_vk` принимает `publish_date` для отложенной записи.
- **Тесты.** Красная фаза: `test_social2` — 1, `test_social_images` — 1, `test_social` — 4.
  Зелёная: `test_social2` — 20, `test_social_images` — 61, `test_social` — 32.
- **Прогон 07.12.2026.** `sh tests/run_all.sh`: 61/61 rc=0, **2075 PASS**, FAIL — 0.
  `test_load`: бот 8,0 с, сайт 10,1 с, ошибок 0. `check_drift.py` — расхождений нет.
- **Выкладка.** Код `5fb0432`; merge и прод — `518a901`; health 200.
- **Живая проверка.** Отложенная запись (`publish_date` +24 ч, без Telegram) на новой
  странице `/r/proverka-otlozhennoy-kartochki-vk-07-12-74378b`: `utils.checkLink` — 200
  `not_banned`, `wall.post` дважды — код 100 / `link_photo_sizing_rule`, третья попытка без
  вложения. В nginx **нет запросов** `vkShare` к странице и картинке; внешний `curl` отдаёт
  их `200`. `pages.clearCache`, `photos.getWallUploadServer`, `photos.getUploadServer`,
  `wall.parseAttachedLink` с ключом сообщества — код 27; `link_photo_id` с фото сообщества
  ВК тоже отклонил. Причина: ВК строит сниппет только через `wall.parseAttachedLink`
  с пользовательским токеном. Без `VK_PHOTO_TOKEN` карточка недоступна; рекомендация —
  добавить пользовательский токен админа с правами `photos`, `wall` (тогда работает уже
  реализованный нативный путь `photo-...`).

### Что вошло 07.12.2026 (ВК: превью 1200×630 и прогрев ссылки)

- **Причина.** ВК отклонял `/r/<slug>` с квадратной картинкой (`1024×1024`) правилом
  `link_photo_sizing_rule`; запись выходила без превью.
- **Превью.** `recipe_pages.prepare_og_image` приводит картинку к 1200×630 центральным
  кропом (`ImageOps.fit`, LANCZOS); готовый 1200×630 и битые байты возвращаются как есть.
  PNG остаётся PNG, остальное — JPEG 90. `social._recipe_page_attachment` применяет функцию
  до `accounts.pub_recipe_add`, поэтому `og:image:width/height` и `/rimg` новых страниц
  всегда 1200×630.
- **Прогрев.** `social.post_vk` для `http`-вложения вызывает `pages.clearCache` и ждёт
  `LINK_WARM_PAUSE = 1,5` с перед `wall.post`; ошибки прогрева только в лог. Для `photo-...`
  прогрев не нужен.
- **Тесты.** Красная фаза: `test_cards_pages` — `AttributeError: prepare_og_image`,
  `test_social_images` — 3, `test_social2` — 2, `test_social` — 1. Зелёная:
  `test_cards_pages` — 26, `test_social_images` — 60, `test_social2` — 18, `test_social` — 32.
- **Прогон 07.12.2026.** `sh tests/run_all.sh`: 61/61 rc=0, 2072 PASS, FAIL — 0.
  `test_load`: бот 9,2 с, сайт 9,5 с, ошибок 0. `check_drift.py` — расхождений нет.
- **Выкладка.** Код `9cbd313`; merge и прод — `8328986`; health 200. Живая проверка:
  квадрат 1024×1024 → 1200×630, страница отдаёт `og:image:width/height` 1200/630,
  `/rimg/...png` — `image/png` 1200×630.

### Что вошло 06.12.2026 (ВК: страница-карточка вместо «сообщенческих» фото)

- **Причина.** ВК принимает фото из альбома сообщений в `wall.post`, но не показывает его
  на стене сообщества; ошибки нет, поэтому фоллбэк на `/r/<slug>` не срабатывал.
- **Только стена.** `social.vk_photo_attachment` грузит фото только через
  `photos.getWallUploadServer`/`saveWallPhoto` с `VK_PHOTO_TOKEN`; без токена сразу
  `RuntimeError` без запросов к ВК. Путь `getMessagesUploadServer`/`saveMessagesPhoto` удалён.
- **Страница — основной путь.** `social.publish` и `social.publish_feature` без токена
  (или при отказе загрузки) создают страницу `/r/<slug>` через `accounts.pub_recipe_add`
  с той же картинкой и прикрепляют ссылку; `section_photo()`/`function_photo()` — только
  запасной путь, если страницу создать не удалось.
- **Метки и тип.** `recipe_pages.image_size`/`image_mime` отдают реальные ширину/высоту и
  PNG/JPEG/WebP/GIF; `web_api` передаёт картинку в `render` и отдаёт `/rimg/<slug>.png`
  с правильным `Content-Type`.
- **Тесты.** Красная фаза: `test_social` 1, `test_social2` 1, `test_social_images` 6 +
  `TypeError`, `test_cards_pages` 2. Зелёная: `test_social_images` — 59, `test_social` — 31,
  `test_social2` — 17, `test_cards_pages` — 22, `test_lists` — 222.
- **Прогон 06.12.2026.** `sh tests/run_all.sh`: 61/61 rc=0, 2065 PASS, FAIL — 0.
  `test_load`: бот 8,3 с, сайт 8,5 с, ошибок 0.
- **Выкладка.** Код `b4a6382`; merge `ddcd2d8`; релиз и прод — `ddcd2d8`.
  Прод: health 200; страница `/r/<slug>` отдаёт реальные `og:image:width/height`
  (1024×1024 для JPEG), `/rimg/<slug>.png` — `Content-Type: image/jpeg`.

### Что вошло 06.12.2026

- **Живые картинки в ВК.** `images.pick_provider`: при `IMAGE_PROVIDER=card` берётся доступный
  `TG_IMAGE_PROVIDER` (`free`/`cloudflare`/`leonardo`), иначе карточка; при сбое сети —
  `cards.make_card`. `social.build_image` теперь отдаёт то же изображение, что канал, поэтому
  черновик `/postvk`, ВК и Telegram используют одну картинку блюда.
- **Приоритет сгенерированной картинки.** `social.publish` грузит переданный `image`;
  `section_photo()` — только когда `image is None`. При отказе загрузки создаётся страница
  `/r/<slug>` (`accounts.pub_recipe_add`) с той же картинкой, в запись прикрепляется ссылка;
  код 27 остаётся в логе и не попадает в отчёт администратору.
- **Загрузка без ошибки 27.** `social.vk_photo_attachment` вызывает
  `photos.getWallUploadServer`/`saveWallPhoto` только при заданном `VK_PHOTO_TOKEN`; без него
  идёт через `photos.getMessagesUploadServer`/`saveMessagesPhoto` с ключом сообщества.
  Для ключа сообщества передаётся только `group_id`: с `peer_id` ВК принимает файл, но
  возвращает пустой `photo` и сохранение не проходит. `VK_IMAGE_MODE` больше не выбирает
  сервер, оставлен как совместимый флаг.
- **Посты о функциях.** `social.publish_feature` рисует одну `cards.feature_card` для ВК и
  Telegram; `function_photo()` из альбома — только запасной путь.
- **Telegram без двойной генерации.** Переданный `image` уходит в канал как есть;
  `TG_IMAGE_PROVIDER` генерирует только при `image is None`.
- **Тесты.** `test_social_images` — 55 проверок (красная фаза на прежнем коде: 12 падений),
  `test_social` — 30, `test_social2` — 16, `test_tgimage` — 6, `test_lists` — 222;
  загрузка через сообщения проверяется с `group_id` и без `peer_id`.
- **Прогон 06.12.2026.** `sh tests/run_all.sh`: 61/61 rc=0, 2057 PASS, FAIL — 0.
  `test_load`: бот 6,6 с, сайт 9,2 с, ошибок 0.
- **Выкладка.** Код `6a73b0b` + `8cafe47`; merge `ca941a9`; релиз и прод — `ca941a9`.
  Прод: `IMAGE_PROVIDER=card` + `TG_IMAGE_PROVIDER=cloudflare` → `pick_provider()=cloudflare`,
  `VK_PHOTO_TOKEN` не задан, health 200. Боевой `vk_photo_attachment` вернул
  `photo-242928153_457239049` — файл принят, ошибки 27 нет.

- **Свободный секундомер на странице рецепта.** Отдельное состояние `localStorage["cook_sw"]`
  (`idle`/`run`/`pause`, `t0`, `acc`, `alarm`, `ring`); в `timers` секундомер не пишет.
  Время считается только по `Date.now()`, поэтому переживает перезагрузку, смену вкладки
  и сон экрана. В покое — одна круглая кнопка запуска (кнопки звука и ключа `cook_mute` нет),
  дальше пауза/продолжение/сброс, шестерёнка с шагом 1 мин (`0` — «выкл», диапазон `0..180`),
  удержание и стрелки клавиатуры. Сигнал по умолчанию выключен (`alarm:0`): бейджа и шкалы нет,
  время просто идёт вверх; при `alarm>0` внизу овала заполняется шкала `--p` (`.sw-pill::before`).
  Сигнал срабатывает один раз: `beep(3)`, прямой `navigator.vibrate([250,120,250,120,350])`,
  тост и красный овал (`var(--danger)`) «🔔 N мин · готово» до `✕`; при возврате на вкладку
  вибрация повторяется. `SW.mount()` вызывается в `showRecipe` и при открытии аккордеона
  с `.step`, `SW.unmount()` — при уходе с рецепта. Один общий цикл `setInterval(..., 250)`
  обслуживает `tmTick()` и `SW.tick()` и останавливается, когда нет активных таймеров и секундомера.
  Блок размечен `/*COOKSW-START*/…/*COOKSW-END*/`; `web/sw.js` — `kitchen-shell-v39`.
- **Уточнение после первого прогона.** `show(tab)` снимает секундомер только если на экране нет
  открытого аккордеона с рецептом; после перерисовки `SW.mount()` возвращает его, если рецепт
  остался открыт. Клик по активной вкладке больше не показывает ложный тост об уходе с рецепта.
- **Полировка после второго смоука.** Кнопка запуска получила SVG-иконку секундомера вместо `▶`.
  Первое открытие шестерёнки при `alarm===0` и `touched===false` ставит 5 минут (появляются бейдж
  и шкала); ручной `0` запоминается как «выкл» через `touched`, а полный сброс `reset` снимает
  `touched`, чтобы следующий новый запуск снова начинался с 5 минут. `web/sw.js` — `v38`.
- **Чистый старт.** Каждый новый отсчёт по кнопке `start` принудительно ставит `alarm=0` и
  `touched=false` (и сохраняет), поэтому старый сигнал из `localStorage["cook_sw"]` не протекает
  в новый запуск: идёт простой счёт вверх без бейджа и шкалы. `reset` тоже ставит `alarm=0`
  и `touched=false`; первое открытие шестерёнки после этого снова даёт 5 минут. `web/sw.js` — `v39`.
- **Тесты.** `tests/test_cook_sw.py` (39 проверок): статика (маркеры, ключ `cook_sw`, отсутствие
  кнопки звука и `cook_mute`, `alarm:0`, SVG-иконка, дефолт 5 минут и `touched`, шкала `--p`,
  красный овал, прямой `navigator.vibrate`, степпер, состояния, `aria-label`, контракт таймеров
  шагов, версия кэша) и Node-сценарии (старт, границы сигнала, бейдж, прогресс, пауза/продолжение/
  сброс, сигнал один раз, вибрация, возврат на вкладку, повтор вибрации, сброс `touched`,
  старый `alarm` в `cook_sw` не протекает в новый запуск, остановка общего интервала).
  В `run_all.sh` 61 сценарий.
- **Вход ВК на мобильных.** `POST /api/vk/start` добавил в ссылку ВК `prompt=login` и сохраняет
  готовый адрес в сессии `vkst:<state>`; клиенту отдаётся same-origin `go=/api/vk/go?state=…`.
  Новый `GET /api/vk/go` проверяет `state` и cookie `vk_st` (`hmac.compare_digest`) и отдаёт
  `302` на ВК с `Cache-Control: no-store`; при чужом/просроченном `state` — `400`. Кнопка
  `[data-vk-go]` в `web/index.html` больше не получает внешний `href` на `id.vk.ru`: `vkMount`
  ставит `v.go`, обработчик всегда `preventDefault()` → `vkWait()` → `location.href=v.go`.
  Так Android/Opera не перехватывают переход как App Link. Новый маршрут — 119-й в `web_api.py`.
  `web/sw.js` — `kitchen-shell-v40`. Тест `test_vk_login` — 50 проверок (было 42).
- **Прогон 05.12.2026.** Цикл по `tests/test_*.py`: 67 файлов, 61 rc=0, 6 SKIP, 2044 PASS.
  `sh tests/run_all.sh`: 61/61 rc=0, 2044 PASS; `test_load` бот 8,2 с, сайт 9,0 с.
- **Выкладка.** Код `c02cd33`, доки `4cab117`, merge `ff4d9f0`; релиз и прод — `ff4d9f0`.
- **Вход ВК на мобильных: новая вкладка и отклик.** `vkStart` хранит и прямой `url`
  (`{go, url, state, ts}`); `vkOpen` при прогретом `VKST` синхронно из клика делает
  `window.open(VKST.url,"_blank")` (жест не теряется, попап не блокируется), иначе — после
  `vkStart().then`; фолбэк — `location.href=v.url`. Кнопка сразу меняет текст на
  «⏳ Открываю ВКонтакте…» (`aria-busy`), сброс в `then`/`catch`, по `visibilitychange`
  и `pageshow`. Под кнопкой — подсказка про «Войти другим способом» (по номеру телефона)
  и кнопка «Скопировать ссылку для входа» (`navigator.clipboard` + `textarea`/`execCommand`).
  Исходная вкладка остаётся с `vkWait()`. `/api/vk/go` на сервере остался, клиент на него
  не навигирует. `web/sw.js` — `kitchen-shell-v41`.
- **Профиль невошедшего без сети.** `profileLoginHTML` + `viewProfile`: карточка входа
  рисуется сразу из `ME` (0 мс), `loadMe()` идёт в фоне и перерисовывает вкладку только
  при смене `linked`/`vk_app`.
- **Тесты.** `test_vk_login` — 53 проверки (было 50); `test_cook_sw` ждёт `v41`.
  Красная фаза на прежнем коде — 5 падений, зелёная — 0.
- **Прогон 05.12.2026.** Цикл по `tests/test_*.py`: 67 файлов, 61 rc=0, 6 SKIP, 2047 PASS.
  `sh tests/run_all.sh`: 61/61 rc=0, 2047 PASS; `test_load` бот 7,3 с, сайт 10,9 с.
- **Выкладка.** Код `c701278`; merge `83ef5c7`; релиз и прод — `83ef5c7`.
- **Выкладка (предыдущая).** Код `6c12988`, до этого `a32ec77`, `01f8ddf`, `d3492f0`, `a7a1e48`; merge `c5067a6`; релиз и прод — `c5067a6`.

### Что вошло 04.12.2026

- **Кнопки входа рисуются сразу.** В карточке гостя `web/index.html` кнопка Telegram стоит в разметке
  (`data-link-go`, `role=button`) и не ждёт `POST /api/link/start`; `tgMount()` подставляет `href`,
  когда ответит сервер. Клик при неготовой ссылке показывает «Готовлю ссылку…», ждёт тот же промис
  и переходит; отказ — сообщение и повтор. `once()` удаляет ключ `FLIGHT` и при reject.
  `VK_BOX`/`TG_BOX` сбрасываются перед вставкой кэша, `mountButtons()` работает и на кэше.
  Тесты — в `tests/test_page_speed.py`, новых файлов нет.
- **График профиля не роняет экран.** `charts.diary_chart` не рисует сегменты БЖУ ниже 1 px,
  радиус скругления ограничен половиной высоты сегмента; все скругления идут через `_round_rect`.
  `bot_profile._profile_main` при исключении пишет `logger.exception` с uid и отдаёт профиль без png.
  Причина инцидента: запись 02.12 (173 ккал, У 0,8 г) при `ymax = 3500` давала сегмент 0,36 px.
- **Тесты.** `tests/test_charts.py` (28 проверок) и расширенный `tests/test_page_speed.py`
  (26 проверок), в `run_all.sh` 60 сценариев.
  `sh tests/run_all.sh`: 60/60 rc=0, 1997 PASS; `test_load` бот 8,0 с, сайт 8,9 с.

### Что вошло 20.11–01.12.2026

- **Свой список покупок** и страница `/l/<id>` (SSR, опрос 10 с, «найти в магазине»).
- **Флаг `saved`** у `shop_lists` — сохранённые списки без отдельной таблицы; миграция при старте.
- **HMAC-владение** `/l/<id>?k=…` — кнопка сохранения работает при переходе из мессенджера.
- **Промокоды** в `promo_codes`: лимит погашений, срок, аналитика `promo_stats_detailed`.
- **Партнёры**: индивидуальный `share`, `owner_tg`, пароль кабинета `PARTNER_PASSWORD` (cookie `cab`).
- **Единая витрина** `/admin/api/links` и флаг `aggregate` у строки «друзья».
- **Шаринг**: системный лист основным путём, видимая ссылка — запасным.
- **Wake Lock**: компактный чекбокс «Не гасить экран», тихая деградация.
- **Скорость**: SW stale-while-revalidate (`kitchen-shell-v41`), ленивая Метрика, GZip, опрос вместо
  полной перерисовки; HTTP/2 и `X-Process-Time` (`uht`) — на сервере, не в репозитории.

### Что вошло 02.12.2026

- **КБЖУ-справка** (`bot_kbju.py`, `GET /api/kbju`): карточка на 100 г, обычную порцию и введённое
  количество. Порядок: свой справочник → кэш `ai_foods` → оценка ИИ с бейджем. Внешние API не нужны.
- **Админка оценок** (`/admin/api/kbju`): поиск, фильтр «подозрительные», правка и удаление; только владелец.
  `suspect` считается на лету по формуле Атуотера (4/9/4), алкоголь исключён, проверенные не помечаются.
- **Платность через `PREMIUM_FEATURES`**, не через `rollout`: при выключенном paywall `premium`-уровень
  роллаута открывает функцию всем вошедшим. В проде `kbju` добавлен в «только в подписке».
- **Витрина без подписки**: текст с примерами, кнопка «Подписка» и событие `gate_kbju`.
- **Офлайн-кэш** `/api/foods/all` отдаёт БЖУ, но не `source/verified/suspect` — 10 975 байт gzip
  (было 9 294 до расширения); `CATALOG_VERSION` — md5 от состава, стабилен между процессами.
- **Кнопки сайта**: «Свой список» и «КБЖУ» одной строки и равной ширины (`.pnav-eq`); «Проверить состав» не тронут.
- **Ряд действий рецепта**: «Поделиться» и «В список» — одна flex-строка равной ширины (`.arow`), остальные кнопки не переносились; страница `/rc/<id>` не тронута.
- **Вкладка в адресе**: `show()` пишет hash через `history.replaceState`, boot открывает вкладку из белого списка (`#profile`, `#menus`, `#kbju`, `#mylist` и др.), пустой/неизвестный hash — «Создать»; query (`?login=`, `?ref=`, `?vk=`, `?source=pwa`) сохраняется.
- **Дефолт `PREMIUM_FEATURES`** выровнен с продом: `memory,pdf,cart,noads,tailor,mylist,kbju` (на проде значение по-прежнему из БД).

### Что вошло 13.12.2026 (рисованные карточки ВК, сезонность, промо-набор)

- **Что было.** Картинки к постам и обложки календаря в ВК рисовала нейросеть: стиль плавал, всё
  зависело от ключей и сети; обложку каждый день нужно было вручную загружать в альбом и присылать
  боту ссылку. Своего промо-набора для альбома не было.
- **Что стало.** `cards.py` рисует фирменные карточки локально (Pillow, без сети): тёплый кремовый
  фон с бумажной фактурой, двойная рамка, заголовок антиквой слева, волнистая цветная заливка
  справа и живая сезонная сцена на общем столе; подпись «● Кухонный помощник». Обязательного круга
  и технических подписей вроде «Обложка ВК» и «1/7» нет — для `/covers` ярлыком служит день слота
  (без номера в очереди; совпадающий с заголовком ярлык не рисуется).
  Стили `winter/newyear/spring/mar8/summer/autumn/maslenitsa/easter/may/default`
  выбираются по дате через `calendar_themes.style_for` (праздник → месяц → сезон).
- **Календарь.** Добавлены Масленица и Пасха с плавающими датами: православная Пасха — юлианская
  пасхалия +13 дней (`_orthodox_easter`), Масленица — за 55–49 дней, Пасха — −1…+3 дня. Слотов
  стало 229 (было 217).
- **ВК.** `social.publish` всегда рисует карточку дня; нейросеть для ВК не используется и осталась
  только для Telegram-канала (`social.build_tg_image`) и распознавания фото. Своя обложка из
  `/covers` (`vk:covers`) важнее рисованной; фото из `VK_SECTION_PHOTOS` — только запасной путь
  после двух отказов ВК. Ежедневная задача `vk_covers` из `reminders.setup_scheduler` убрана,
  `/covers` остался для прогресса и ручного переопределения.
- **Промо-набор.** `cards.promo_cards()` — 9 карточек 1200×900: обложка альбома, рецепт под
  вкус/время/технику, фото холодильника, меню и план, список покупок по отделам, корзина ВкусВилла,
  проверка состава A–E, меры и таймеры, дневник/КБЖУ и поддержка от 99 ₽.
  `scripts/make_promo_cards.py --out DIR [--season …]` сохраняет `01_cover.png … 09_support.png`;
  админская `/promocards` делает то же на сервере и присылает файлы. Папка —
  `PROMO_CARDS_DIR=promo_cards` (в git не попадает).
- **Тесты.** Новые `tests/test_cards_style.py` (46 проверок) и `tests/test_promo_cards.py`
  (19 проверок); обновлены `test_calendar_themes`, `test_social`, `test_social2`,
  `test_social_images`, `test_tgimage`, `test_audit2`. Оба файла добавлены в `tests/run_all.sh`
  (68 сценариев) и `check.ps1`.
- **Документы.** `docs/decisions/ADR-018-drawn-vk-cards.md`, `docs/ARCHITECTURE.md` (4.11, 4.12, 4.15).
- **Выкладка.** Код `26dd202`; merge — `cda8478`; прод — `cda8478`; службы active, `/api/health` 200.
  Живая проверка на проде: 10 сезонных стилей и 9 промо-карточек 1200×900 рисуются,
  `social.build_image` отдаёт PNG, задачи `vk_covers` в планировщике нет.

### Что вошло 12–13.12.2026

- **Модель «поддержать проект»** (`docs/designs/support-model.md`, `ADR-017-support-model`): вместо «купить подписку» —
  «поддержать проект»; функции открываются «в благодарность». Название программы «Повар» сохранено.
- **Лестница цен** `plans.PRICE_STAGES`: 99/790 ₽ и 65/525 ⭐ с 12.12.2026, 149/1199 ₽ и 100/800 ⭐ с 12.03.2027,
  199/1499 ₽ и 135/1000 ⭐ с 12.09.2027 (МСК). Публичного таймера повышения нет — только подпись этапа.
  Ручной режим: `PRICE_LADDER=false` + `PREMIUM_PLANS` в админке.
- **Фиксированные звёзды**: `STARS_AUTO=false` по умолчанию, курс ЦБ не применяется; `pre_checkout` принимает 95–105 %
  от цены счёта, старые инвойсы 220/270 ⭐ отклоняются.
- **Скрытый fair-use платящего**: 100 текстовых подборов в календарный месяц на DeepSeek, дальше дневной потолок 3
  и каскад Groq → OpenRouter `:free` → DeepSeek при сбое; после 20 фото в месяц — 1 фото в день.
- **Месячный запас бесплатного**: 25 текстовых и 5 фото в календарный месяц сверх дневных лимитов, общий
  `FREE_MONTHLY_POOL=1500` генераций в месяц; тексты отказа предлагают поддержать проект.
- **Апселл**: внизу удачного рецепта и списка покупок, только бесплатным, не чаще 1 раза в 4 подбора.
- **Фото-функции открыты всем**: дефолт `FEATURE_ROLLOUT="voice=testers,photo_recipe=all,photo_shelf=all"`.
- **`noads` убран** из дефолта `PREMIUM_FEATURES` и из `FEATURE_TITLES` (витрина «Сайт без рекламы» удалена;
  обработчик `/api/ad` оставлен для совместимости).
- **Тесты**: `test_price_ladder` (26 проверок), `test_fairuse` (22), обновлены `test_stars`, `test_launch`,
  `test_payanyway`, `test_v2_web`, `test_v2_admin`, `test_vision`, `test_gen`; в `run_all.sh` 66 сценариев.

---

## 2. Известные проблемы и незавершённое

### Баги и риски

- **OpenRouter снова проверен 09.12.2026** — бесплатные модели отвечают; в каскаде auto они идут первыми, модель и список задаются через `.env`.
- **`pollinations.ai` с 20.11 отдаёт 402**, но дефолт `TG_IMAGE_PROVIDER="free"`; есть обход через Cloudflare, дефолт не переключён.
- **Ключ сообщества ВК для загрузки фото отклоняется** (ошибка 27) — используются готовые шаблоны.
- **Секреты из `.env` попадали в логи ассистента** (токен бота, ключи LLM/Tavily, пароль админки) — перевыпуск не подтверждён.
- **Гонки JSON**: бот и сайт пишут в одни файлы — возможна потеря одной отметки (`QUESTIONS.md`).
- **Лимит Telegram 4096 символов** — длинные тексты корзины обрезаются.
- **Единицы корзины**: яйца в штуках, остальное в г/мл; ВкусВилл продаёт не всё по весу → «не нашёл».

### TODO / FIXME

В production-коде **не найдено**. `NotImplementedError` встречается только в тестах-заглушках Telegram API.

### Не сделано по `ROADMAP.md`

- воронка пробного периода: письма на 5-й и 7-й день, отчёт в админке;
- юридические документы (оферта, политика, возвраты) и боевые данные PayAnyWay/чеки;
- семейный профиль, сроки годности на полке;
- корзины Пятёрочки/Перекрёстка/Самоката (ограничения сервисов);
- голосовой ввод на сайте (фото уже есть), APK/TWA, мультиязычность, Mini App;
- план питания на 7 дней, дедупликация продуктов, перенос данных между устройствами.

### Техдолг

- монолиты: `bot.py` — 2013 строк, `web_api.py` — 2752, `web/index.html` — 1891;
- 6 тестов не в общем прогоне (5 UI + `test_load`), CI нет;
- устаревшие места в документации (`PROJECT.md` §22.4, `owner_guide.md` §10);
- мусор в корне: `venv/`, `kitchen_bot/`, `cooking_web_update/`, `admin.html`, `index_1.html`.

---

## 3. Последние 5 коммитов

| Дата | Коммит | Что сделано |
|---|---|---|
| 14.12.2026 | `82ee9f8` | Merge: карточки обложек без номера очереди 1/7 (прод) |
| 13.12.2026 | `cda8478` | Merge: рисованные карточки ВК, сезонность и промо-набор (прод) |
| 13.12.2026 | `e8fffb3` | Доки: хеши рисованных карточек и промо-набора |
| 13.12.2026 | `26dd202` | Рисованные карточки ВК, Масленица/Пасха, `/promocards` |
| 13.12.2026 | `685388d` | Доки: состояние на 13.12.2026 — поддержка проекта в main |
| 13.12.2026 | `3bde7ce` | Merge: поддержка проекта — лестница цен, фиксированные звёзды и fair-use |

**Фокус последних дней:** фирменные рисованные карточки ВК вместо нейросети, сезонные и
праздничные стили (Масленица, Пасха), промо-набор «Что умеет Кухонный помощник» из 9 карточек
1200×900 и поддержка проекта с лестницей цен и fair-use.
До этого — меры в шагах рецепта, флаги «только из наличия»/«использовать всё»,
оценка состава A–E с вердиктом, отделы в списке покупок и бесплатный каскад LLM
(OpenRouter free → Groq → DeepSeek).

---

**Требует уточнения у пользователя:** реальные значения `.env` на сервере (`PAYWALL_ENABLED`, `SOCIAL_AUTOPOST`,
`TG_IMAGE_PROVIDER`), перевыпуск ключей, синхронизация сервера с `2f2ff10` (доки после релиза
не выкладывались), живая проверка ВкусВилл MCP, статус оплаты и юридических документов.
