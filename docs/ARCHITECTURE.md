# Архитектура проекта «Кухонный помощник» (Cooking)

> Документ описывает текущее состояние репозитория (ветка `main`, последний коммит `f9282f7` от 01.01.2027; прод — merge `3ff2670`).
> Только описание: код проекта не изменялся.

---

## 1. Что это за проект

**«Кухонный помощник»** — приложение, которое решает вопрос «что приготовить?».

Пользователь проходит короткую анкету (тип питания/кухня, цель по КБЖУ, что использовать, что исключить, время,
количество порций, техника), после чего приложение:

1. ищет подходящие рецепты в интернете;
2. отдаёт находки языковой модели, которая собирает **один готовый рецепт**;
3. показывает точные количества, калорийность и **КБЖУ на одну порцию**, пошаговую инструкцию;
4. формирует список продуктов со ссылками на поиск в магазинах (Пятёрочка, ВкусВилл, Перекрёсток, Лавка, Купер).

Дополнительные режимы:

- **Меню на день** — несколько приёмов пищи генерируются одним запросом, чтобы продукты переиспользовались;
- **План питания на 3 дня** — сначала корзина продуктов на весь период, затем рецепты по дням из реального остатка;
- **Книга рецептов** — общая библиотека всех сгенерированных рецептов с фильтрами и поиском;
- **Дневник питания** — запись съеденного, итоги дня, графики калорий и веса;
- **Избранное**, списки покупок, PDF-экспорт, подписка и оплата, партнёрская и реферальная программы.

Ключевая особенность: **одно ядро — два интерфейса**. Telegram-бот и сайт (PWA) используют общие модули
поиска, генерации, парсинга и хранения, но запускаются как два независимых процесса.

| Параметр | Значение |
|---|---|
| Язык | Python 3.11 / 3.12 |
| Telegram-бот | aiogram 3.13 (long polling) |
| Сайт / API | FastAPI 0.115 + uvicorn, фронтенд — один HTML-файл без сборки |
| Планировщик | APScheduler 3.10 (напоминания, дайджесты, автопосты) |
| Хранение | SQLite (`accounts.db`, `usage.db`, `web_data/web.db`) + JSON-файлы |
| PDF / картинки | reportlab, Pillow |
| Внешние сервисы | DeepSeek / Groq / OpenRouter (LLM), Tavily / DuckDuckGo (поиск), ВкусВилл MCP, PayAnyWay, Telegram Stars, ВК |
| Тесты | 84 скрипта в `tests/` (78 в `tests/run_all.sh`, 5 UI — SKIP без `cdp`/`pymupdf`, `test_load` — отдельно bot/web). Windows: `check.ps1` — до 4 потоков, `tests/run_tests.py` |

---

## 2. Структура папок и файлов

Скрытые и служебные каталоги (`.git/`, `.venv/`, `venv/`, `__pycache__/`, `.claude/`) не показаны.

```text
Cooking/
├── bot.py                      # ТОЧКА ВХОДА Telegram-бота (python bot.py)
├── web_api.py                  # ТОЧКА ВХОДА сайта/API (uvicorn web_api:app)
├── config.py                   # все настройки и секреты из .env
├── requirements.txt            # зависимости Python
│
├── web/                        # клиентская часть сайта (без сборки)
│   ├── index.html              # всё приложение: форма, меню, избранное, PDF, таймеры, секундомер
│   ├── admin.html              # страница админки
│   ├── manifest.webmanifest    # PWA-манифест
│   ├── sw.js                   # service worker (офлайн-режим)
│   └── icons/                  # иконки PWA и og-image
│
├── stores/                     # работа с магазинами
│   ├── __init__.py
│   ├── base.py                 # типы, разбор количеств/упаковок
│   ├── links.py                # шаблоны ссылок на поиск в магазинах
│   ├── prefs.py                # выбранные магазины (store_prefs.json)
│   ├── vkusvill.py             # клиент официального MCP ВкусВилла
│   ├── basket.py               # корзина с реальными ценами
│   ├── optimizer.py            # подбор минимально достаточных упаковок
│   └── units.py                # единицы измерения
│
├── tests/                      # 84 тестовых скрипта
│   ├── run_all.sh              # 78 тестов в общем прогоне
│   ├── run_tests.py            # параллельный прогон на Windows (вызывает check.ps1)
│   ├── sync.sh
│   └── test_*.py               # bot, web, меню, дневник, лимиты, оплата, SEO и др.
│
├── docs/                       # документация
│   ├── owner_guide.md          # руководство владельца
│   ├── partner_artem.md        # заметки по партнёру
│   ├── STATE.md                # снимок состояния проекта
│   ├── decisions/              # ADR: принятые решения и их следствия
│   ├── designs/                # дизайн-документы фич (TEMPLATE.md)
│   ├── workflows/              # процессы (feature-development.md, ai-workflow.md)
│   └── ARCHITECTURE.md         # этот файл
│
├── scripts/                    # служебные скрипты
│   └── check_drift.py          # информационная сверка доков с фактом (exit 0)
││
├── design/                     # макеты и материалы для соцсетей
│   └── vk/                     # аватар, обложка, посты, разделы (HTML/PNG)
│
├── kitchen_bot/                # пустой каталог (наследие)
│
├── accounts.py                 # аккаунты, подписки, «полка», избранное → accounts.db
├── usage.py                    # учёт платных генераций и лимитов → usage.db
├── web_db.py                   # БД сайта → web_data/web.db
├── jsonio.py                   # атомарная запись JSON
├── storage.py                  # «последний запрос» пользователя → user_data.json
├── last_recipe.py              # последний показанный рецепт (в БД)
├── fsm_store.py                # SQLite-хранилище состояний анкет (переживает перезапуск)
│
├── ai.py                       # вызов LLM: DeepSeek → Groq → OpenRouter free, модели настраиваются
├── search.py                   # веб-поиск: Tavily → DuckDuckGo → DeepSeek Search
├── prompts.py                  # все промпты для LLM
├── cuisines.py                 # типы питания: подписи, подсказки, правила
├── profile_ctx.py              # список «исключить» для подсказки и проверки ответа ИИ
├── missing.py                  # замена отсутствующих продуктов
├── recipe_math.py              # арифметика: пересчёт порций, объединение списков
├── tailor.py                   # «Под меня»: адаптация рецепта из книги
├── book.py                     # книга рецептов (общая библиотека)
│
├── day_menu.py                 # режим «Меню на день» → day_menu.json
├── week_menu.py                # режим «План на 3 дня» → week_menu.json
├── shopping.py                 # разбор служебных строк ИИ, ссылки на магазины
│
├── bot_cook.py                 # готовка по шагам, таймеры
├── bot_profile.py              # личный кабинет, подписка, промокоды, /grant
├── bot_shop.py                 # «Продукты и магазины» на месте
├── bot_extras.py               # пересчёт порций, общий список, проверка по фото
├── bot_vision.py               # фото и голос в боте
├── bot_social.py               # черновик «рецепта дня» для ВК/канала
├── bot_diary.py                # дневник питания в боте
├── bot_promo.py                # /promo — задания по продвижению
├── bot_book.py                 # книга рецептов в боте
├── digest.py                   # итог недели в Telegram
├── reminders.py                # напоминания «пропавшим» пользователям
├── social.py                   # автопостинг «рецепта дня»
├── keyboards.py                # inline/reply-клавиатуры
├── states.py                   # FSM-состояния анкет
├── ui.py                       # редактирование одного сообщения вместо спама
├── tg_safety.py                # страховка Markdown/HTML при отправке в Telegram
├── helpdata.py                 # тексты справки для бота и сайта
│
├── web_pdf.py                  # PDF рецептов (reportlab)
├── seo_pages.py                # статические SEO-страницы /pitanie
├── seo_book.py                 # публичные страницы книги /recepty, /recept/...
├── recipe_pages.py             # публичная страница рецепта /r/<адрес> (og:*)
├── recipe_share.py             # рецепт по ссылке /rc/<номер>
├── shoplists.py                # список покупок по ссылке /l/<номер>
│
├── cards.py                    # карточка рецепта картинкой (Pillow)
├── charts.py                   # график дневника питания (Pillow)
├── images.py                   # выбор источника картинок (card / free / Leonardo)
├── vision.py                   # распознавание продуктов по фото, речь → текст
├── foods.py                    # справочник продуктов и блюд
├── food_ai.py                  # калорийность блюд вне справочника через ИИ
│
├── plans.py                    # тарифы и лимиты
├── stars_rate.py               # пересчёт цены в Telegram Stars
├── payanyway.py                # оплата картой/СБП (PayAnyWay)
├── payinfo.py                  # страница /oplata
├── referrals.py                # реферальная программа
├── partners.py                 # партнёрские ссылки и кабинет
├── promo_plan.py               # план продвижения для владельца
├── feature_posts.py            # посты о функциях для ВК
│
├── analytics.py                # воронка, функции, слова запросов
├── alerts.py                   # тревоги админу в Telegram
├── backup.py                   # ночные бэкапы баз и файлов
├── feedback.py                 # сообщения разработчику
│
├── .env.example                # шаблон настроек (реальный .env в git не попадает)
├── .env.examplecopy            # копия шаблона (служебная)
├── .gitignore                  # исключения: .env, .venv, базы, JSON с данными
├── README.md                   # краткое введение и быстрый старт
├── PROJECT.md                  # полное описание проекта (история и решения)
├── CHANGELOG.md                # журнал изменений
├── ROADMAP.md                  # планы развития
├── QUESTIONS.md                # открытые вопросы и принятые решения
├── KEYS.md                     # заметки по ключам/доступам
├── DEPLOY_WEB.md               # пошаговый деплой сайта
├── deploy.sh                   # скрипт деплоя (сервер)
├── check_env.sh                # проверка окружения
├── update_cooking.bat          # деплой одним кликом (Windows)
├── index_1.html                # устаревшая страница (не используется)
├── admin.html                  # устаревшая страница админки (не используется)
├── cooking_web_update/         # архив обновления от прошлой сессии (служебный)
├── cooking_web_update.zip
└── Claude outputs/             # рабочие выгрузки (служебный)
```

Файлы данных создаются в рантайме и в git не попадают:

```text
Cooking/
├── accounts.db                 # аккаунты, подписки, платежи, избранное, FSM, «полка»
├── usage.db                    # учёт генераций, лимиты, события, статистика
├── user_data.json              # последний запрос для напоминаний
├── day_menu.json               # сохранённые меню на день
├── week_menu.json              # сохранённые планы на 3 дня
├── store_prefs.json            # выбранные магазины
└── web_data/
    ├── web.db                  # устройства, события, реклама, key-value
    └── uploads/                # загруженные пользователями файлы
```

---

## 3. Точки входа и запуск

| Что | Файл | Команда |
|---|---|---|
| Telegram-бот | `bot.py` | `python bot.py` |
| Сайт + API + админка | `web_api.py` | `uvicorn web_api:app --host 127.0.0.1 --port 8081` |

В `bot.py` функция `main()`:

- проверяет наличие `BOT_TOKEN`;
- настраивает планировщик (`setup_scheduler`) — напоминания, дайджесты, автопосты, тревоги;
- чистит устаревшие сессии и старые анкеты;
- восстанавливает таймеры готовки и «зависшие» генерации;
- регистрирует команды и запускает `dp.start_polling(bot)`.

Роутеры бота подключаются в конце `bot.py` в порядке:
`bot_profile → bot_cook → bot_shop → bot_extras → bot_kbju → bot_vision → bot_social → bot_diary → bot_promo → bot_book → digest → fallback`.

В `web_api.py` создаётся `FastAPI(title="Kitchen")`, монтируются статика (`/uploads`, `/icons`) и определяются
маршруты: страница `/`, API `/api/*`, админка `/admin`, PDF `/api/pdf`, PWA-файлы, SEO-страницы
(`/pitanie`, `/recepty`, `/r/...`, `/rc/...`, `/l/...`), оплата `/pay/...`.

> Порты: в docstring `web_api.py` указан пример `:8081`; по `PROJECT.md` на сервере веб-процесс `cooking-web`
> слушает `:8101` за nginx (`https://menu.ymayaka.ru`), бот работает отдельной systemd-службой `Cooking`.

---

## 4. Ключевые модули

### 4.1. Ядро генерации (общее для бота и сайта)

| Модуль | Ответственность |
|---|---|
| `search.py` | веб-поиск рецептов: Tavily → DuckDuckGo → DeepSeek Search; строит запрос из анкеты |
| `ai.py` | обёртка над LLM; каскад `provider_chain`: DeepSeek → Groq → OpenRouter free, `generate_recipe`, `call_llm_with_fallback` |
| `prompts.py` | все промпты и контракт служебных строк (`ПРОДУКТЫ_СПИСОК`, `БАЗОВЫЕ_ПРОДУКТЫ`, `ИСПОЛЬЗОВАНО_БАЗОВЫЕ`, `ПРИЁМ_ПИЩИ`) |
| `cuisines.py` | единый справочник типов питания и правил для промптов |
| `profile_ctx.py` | передача списка «исключить» в промпт и проверка ответа модели |
| `shopping.py` | вырезание и разбор служебных строк, ссылки на магазины |
| `recipe_math.py` | пересчёт порций и объединение продуктов без участия ИИ |
| `missing.py` | замена отсутствующих продуктов / переделка блюда, меню или плана |
| `book.py` | книга рецептов: поиск готового рецепта до вызова ИИ, пополнение библиотеки |
| `tailor.py` | адаптация рецепта из книги под конкретного человека (премиум-функция) |

Принцип: **арифметику (остатки, лимиты, упаковки) считает код, а не модель**.

### 4.2. Режимы

| Модуль | Ответственность |
|---|---|
| `day_menu.py` | «Меню на день»: совместная генерация нескольких блюд, разбор блоков, хранение в `day_menu.json`, сборка из книги (`from_book`) |
| `week_menu.py` | «План на 3 дня»: корзина на период, остатки, генерация дня по факту, прогресс «готово», сборка из книги (`from_book`) |
| `menu_score.py` | добрая оценка полезности рациона A–E по текстам блюд (эвристика без ИИ) |
| `stores/` | ссылки магазинов, настройки, MCP ВкусВилла, корзина с ценами, подбор упаковок |

### 4.3. Telegram-бот

`bot.py` — каркас, меню, анкеты, fallback. Остальное вынесено в роутеры:

| Модуль | Ответственность |
|---|---|
| `bot_cook.py` | готовка по шагам в одном редактируемом сообщении, таймеры |
| `bot_profile.py` | личный кабинет, подписка, оплата, промокоды, реферальные ссылки |
| `bot_shop.py` | разворачивание блока «Продукты и магазины» на месте |
| `bot_extras.py` | пересчёт порций, общий список покупок, проверка состава по фото |
| `bot_kbju.py` | КБЖУ-справка: карточка продукта, порция и количество, витрина без подписки |
| `bot_vision.py` | голосовые сообщения и фото продуктов |
| `bot_social.py` | черновик «рецепта дня» с публикацией в ВК/канал |
| `bot_diary.py` | дневник питания |
| `bot_promo.py` | недельные задания по продвижению для владельца |
| `bot_book.py` | листание книги рецептов |
| `digest.py` | итог недели в воскресенье |
| `reminders.py` | напоминания тем, кто давно не заходил |
| `keyboards.py` / `states.py` | клавиатуры и FSM-состояния анкет |
| `ui.py` | правка существующего сообщения вместо потока новых |
| `tg_safety.py` | повтор отправки при ошибке разметки Telegram |
| `fsm_store.py` | SQLite-хранилище анкет, переживающее перезапуск |

### 4.4. Сайт

| Модуль | Ответственность |
|---|---|
| `web/index.html` | вся клиентская часть: форма, меню, избранное, PDF, PWA, таймеры шагов, свободный секундомер |
| `web/admin.html` | интерфейс админки |
| `web_pdf.py` | генерация PDF (reportlab + шрифт с кириллицей) |
| `seo_pages.py` | статические страницы `/pitanie` для поисковиков и ИИ-ассистентов |
| `seo_book.py` | публичные страницы книги рецептов + schema.org/Recipe |
| `recipe_pages.py` | страница рецепта с og-разметкой для мессенджеров |
| `recipe_share.py` | рецепт по короткой ссылке `/rc/<номер>` |
| `shoplists.py` | список покупок по ссылке `/l/<номер>` |

### 4.5. Медиа и распознавание

| Модуль | Ответственность |
|---|---|
| `cards.py` | фирменная карточка рецепта (Pillow) |
| `charts.py` | график дневника: калории столбиками, вес линией |
| `images.py` | единый выбор провайдера картинок (`pick_provider`): `card` / `free` / `cloudflare` / Leonardo; фоллбэк на карточку |
| `vision.py` | продукты с фото (DeepSeek), проверка состава с оценкой A–E, речь в текст (Whisper на Groq) |
| `foods.py` | справочник продуктов и блюд |
| `food_ai.py` | оценка калорийности блюд вне справочника через ИИ |

### 4.6. Монетизация

| Модуль | Ответственность |
|---|---|
| `plans.py` | тарифы, лестница цен и лимиты (настройки в админке, значения по умолчанию — в `.env`); `kbju_on` — доступ к справке |
| `usage.py` | учёт генераций и лимитов на аккаунт (общий для бота и сайта); месячный запас и скрытый fair-use |
| `stars_rate.py` | пересчёт рублёвой цены в Telegram Stars по курсу ЦБ; при `STARS_AUTO=false` не используется — звёзды фиксированы в тарифах |
| `payanyway.py` | оплата картой и СБП через PayAnyWay |
| `payinfo.py` | страница с условиями оплаты |
| `referrals.py` | дни тарифа за приглашённых друзей |
| `partners.py` | партнёрские ссылки, кабинет и расчёт доли |
| `promo_plan.py` | план продвижения для владельца |

### 4.7. Эксплуатация

| Модуль | Ответственность |
|---|---|
| `config.py` | единственное место чтения `.env`, значения по умолчанию, лимиты, URL провайдеров |
| `analytics.py` | воронка, использование функций, слова запросов |
| `alerts.py` | тревоги админу (расход лимитов, баланс DeepSeek) |
| `backup.py` | ночные копии баз и файлов, хранение 14 дней |
| `feedback.py` | обратная связь с уведомлением владельцу |
| `helpdata.py` | тексты справки для бота и сайта |
| `tests/` | регрессионные тесты (84 файла) |

### 4.8. Списки, ссылки и админка (ноябрь–декабрь 2026)

| Возможность | Код | Контракт |
|---|---|---|
| Свой список покупок | `shoplists.py`, `accounts.py` (`shop_lists`) | `POST /api/mylist`, `GET /api/mylist/last`, `GET /api/mylist/saved`, `GET/PUT/DELETE /api/mylist/{id}`, `POST /api/mylist/{id}/save` |
| Флаг «сохранён» | `shop_lists.saved INTEGER DEFAULT 0`, `shoplists.saved()`, `shoplists.saved_flag()` | `saved=1` — личная отметка владельца; отдельной таблицы избранных списков нет |
| Публичная страница списка | `shoplists.py` (`_PAGE`), `web_api.py` | `GET /l/{lid}` — SSR, опрос `setInterval(load, 10000)` |
| Владение по ссылке | `shoplists.owner_token`, `is_owner_token`, `owner_url` | `/l/{lid}?k=<HMAC>`; подпись HMAC-SHA256 от `"mylist:" + lid` на `WEB_SECRET`, обрезана до 32 символов |
| Промокоды | `accounts.py` (`promo_codes`, `promo_used`, `promo_save`, `promo_get`, `use_promo_capped`, `promo_stats_detailed`) | `GET /admin/api/promo-stats`; новый код — 7 дней, лимит 1, бессрочный |
| Партнёры | `partners.py` (`ensure`, `set_share`, `stats`, `page`), `partners.share`, `partners.owner_tg` | `GET /admin/api/partners`, `POST /admin/api/partner/{code}/share`, кабинет `/partner/{token}` и `/partner/{token}/login` |
| Пароль кабинета | `config.PARTNER_PASSWORD`, `web_api._cab_cookie` | cookie `cab` — HMAC от токена и пароля; 5 неудач за 10 минут с одного IP — пауза |
| Единая витрина ссылок | `accounts.ref_stats`, `web_api.admin_links`, `web/admin.html` | `GET /admin/api/links?sort=…&dir=…`; флаг `aggregate` у строки «друзья» |
| Системный лист «Поделиться» | `web/index.html` (`SHARE_URLS`, `SHARE_WARM`, `shareKey`, `warmShare`, `shareSend`, `shareLink`), `recipe_share.py` | `POST /api/share-recipe`; ключ `shareKey(title,text)` общий у прогрева и клика, `warmShare` готовит ссылку заранее (стоп-флаг `SHARE_WARM_OFF` при 429/400 про лимит), `MAX_NEW_PER_HOUR=100`; системный лист основной, видимая ссылка — запасной путь |
| Wake Lock | `web/index.html` (`k-wake`, `wakeChange`, `wakeRequest`, `wakeVisible`) | компактный чекбокс «Не гасить экран», тихая деградация без `alert` |

### 4.9. Производительность и мобильный первый экран

| Приём | Где | Детали |
|---|---|---|
| Service worker: stale-while-revalidate | `web/sw.js` | `CACHE = "kitchen-shell-v41"`, `NET_TIMEOUT = 1800` мс; оболочка из кеша, сеть — в фоне |
| Ленивая Метрика | `web/index.html` | `mc.yandex.ru/metrika/tag.js` подключается после `load` |
| HTTP/2 + keepalive | сервер (nginx) | один TLS-коннект на все ресурсы; в репозитории конфига нет |
| SSR списка + опрос | `shoplists.py` | готовый HTML `/l/{id}`, изменения — опрос раз в 10 с |
| Серверный тайминг | сервер (`uht`) | заголовок `X-Process-Time`; в `web_api.py` не выставляется |
| Сжатие ответов | `web_api.py` | `GZipMiddleware(minimum_size=1000)` |
| Вкладка в адресе | `web/index.html` (`HASH_TABS`, `hashTab`, `setHash`, `dropQuery`) | boot открывает вкладку из hash; очистка `?login/?vk/?ref/?rc` не теряет `#menus` |
| Один запрос вместо пачки | `web/index.html` (`once`, `FLIGHT`) | `loadMe`, `vkStart`, `linkCode` делят in-flight промис: два одновременных вызова дают один сетевой запрос |
| Кнопки входа без ожидания | `web/index.html` (`vkMount`, `tgMount`) | кнопка ВК рисуется сразу, `POST /api/vk/start` идёт в фоне; карточка профиля не ждёт `link/start` |
| Профиль невошедшего без сети | `web/index.html` (`viewProfile`, `profileLoginHTML`) | карточка входа рисуется сразу из `ME`; `loadMe()` идёт в фоне и перерисовывает вкладку только при смене `linked`/`vk_app` |
| Вход ВК на мобильных | `web_api.py` (`vk_start`, `vk_go`), `web/index.html` (`vkStart`, `vkMount`, `vkOpen`, `[data-vk-go]`, `[data-vk-copy]`) | ссылка ВК содержит `prompt=login`; кнопка меняет текст сразу и открывает `url` в новой вкладке синхронно из прогретого `VKST` (`window.open`, фолбэк — `location.href`), исходная вкладка ждёт `vkWait()`; под кнопкой подсказка про «Войти другим способом» и копирование ссылки |
| Меню параллельно | `web/index.html` (`viewMenus`) | `/api/day` и `/api/week` стартуют до ответа `/api/overview`, выбранный вариант повторно не запрашивается |
| Свободный секундомер | `web/index.html` (`SW`, `swClick`, `swLoopSync`, `SW.tick`, `swPct`, `swVibrate`) | отдельное состояние `cook_sw`, время только по `Date.now()`; SVG-иконка на кнопке запуска; каждый новый `start` (и `reset`) принудительно ставит `alarm:0` и `touched:false`, поэтому старый сигнал из `localStorage` не протекает; первое открытие шестерёнки ставит 5 мин; шкала `--p` в `.sw-pill::before`, красный овал `.sw-pill.ring`; прямой `navigator.vibrate` при сигнале; один общий цикл 250 мс с `tmTick()`, запускается при активных таймерах шагов или `run` |

### 4.10. КБЖУ-справка (декабрь 2026)

Порядок поиска: справочник `foods.FOODS` → кэш `accounts.ai_foods` → оценка ИИ `food_ai`
с бейджем «оценка ИИ». Внешние API не подключаются: ключи, лимиты и стоимость не нужны,
справка работает на своих данных.

| Возможность | Код | Контракт |
|---|---|---|
| Карточка на сайте | `web_api.kbju`, `web_api._need_kbju`, `plans.kbju_on` | `GET /api/kbju?q=` — вход обязателен, без доступа 403 «Сначала войдите в профиль» / «КБЖУ-справка — в подписке «Повар»» |
| Админка оценок | `web_api.admin_kbju`, `admin_kbju_edit`, `admin_kbju_del`, `web/admin.html` | `GET /admin/api/kbju?q=&suspect=-1\|0\|1`, `POST /admin/api/kbju/{fid}`, `DELETE /admin/api/kbju/{fid}`; только владелец |
| Признаки оценки | `accounts.ai_foods` (`source`, `verified`, `suspect`) | `source TEXT DEFAULT 'ai'`, `verified=1` после ручной правки, `suspect` не хранится |
| «Подозрительные» | `food_ai.suspect_flag` | формула Атуотера 4/9/4, порог `max(30 ккал, 35%)`, алкоголь исключён; проверенные вручную не помечаются |
| Офлайн-кэш справочника | `web_api.foods_all`, `foods.CATALOG_VERSION` | `/api/foods/all` отдаёт БЖУ, но не `source/verified/suspect`; версия — md5 от состава, стабильна между процессами, 10 975 байт gzip |
| Бот | `bot_kbju.py`, `states.KbjuForm` | витрина с `usage.event("gate_kbju", uid)`; карточка на 100 г, порцию и количество; запись в дневник — только при `diary_on` |
| Гейт | `config.PREMIUM_FEATURES`, `plans.DEFAULT_ROLLOUT` | `kbju` входит в «только в подписке»; `rollout` — шаг включения, а не платный гейт |

### 4.11. Картинки соцсетей (декабрь 2026)

| Возможность | Код | Контракт |
|---|---|---|
| Единый провайдер | `images.pick_provider`, `images._available`, `images.make_dish_image` | для Telegram-канала и книги рецептов: `IMAGE_PROVIDER=card` + доступный `TG_IMAGE_PROVIDER` (`free`/`cloudflare`/`leonardo`); иначе `card`; при сбое сети — `cards.make_card`. Для ВК нейросеть не используется |
| Карточка в ВК | `social.publish`, `social.build_image`, `social.post_style`, `_recipe_page_attachment` | ВК всегда получает рисованную карточку `cards.make_card(title, body, style=…)`; стиль — `calendar_themes.style_for(day)` (праздник → месяц → сезон); сама карточка — тёплый кремовый фон с фактурой, двойная рамка, заголовок антиквой слева и сезонная сцена справа на волнистой цветной заливке (обязательного круга и технических подписей вроде «Обложка ВК» и счётчика «1/7» нет); `image` из черновика уходит только в Telegram, для ВК — лишь запасной путь, если карточка не нарисовалась. Без `VK_PHOTO_TOKEN` создаётся страница `/r/<slug>` с карточкой и прикрепляется ссылкой; нативное фото — только с токеном; после двух отказов ВК прикрепляется обложка раздела (`section_photo`), поэтому запись не выходит голым текстом. С 07.12.2026 ключ сообщества не формирует сниппет ссылки (см. строку «Ограничение ВК») |
| Своя обложка | `social.pick_custom_cover`, `social.custom_cover`, `calendar_themes.custom_ids` | обложка, явно загруженная через `/covers`, важнее рисованной: праздник → `<code>_m12` → `m12` → `<code>_winter` → `winter`; старые фото из `VK_SECTION_PHOTOS` здесь не участвуют и рисованную карточку не перебивают |
| Загрузка без кода 27 | `social.vk_photo_attachment` | только `photos.getWallUploadServer`/`saveWallPhoto` с `VK_PHOTO_TOKEN`; без токена — понятный `RuntimeError` без запросов к ВК; «сообщенческого» пути нет |
| Страница с превью | `accounts.pub_recipe_add`, `accounts.pub_recipe_image`, `recipe_pages`, `web_api` | `GET /r/<slug>`; `recipe_pages.prepare_og_image` приводит новое превью к 1200×630 (центральный кроп, PNG→PNG, остальное→JPEG 90); `og:image:width/height` — реальный размер файла; `/rimg/<slug>.png` отдаёт фактический `Content-Type` (PNG/JPEG/WebP/GIF) |
| Проверка и повтор ссылки | `social.post_vk`, `social._check_link` | для `http`-вложения перед `wall.post`: `utils.checkLink(url=...)` (проверка на бан, ошибки только в лог) и пауза `LINK_WARM_PAUSE` (1,5 с); `pages.clearCache` убран — с ключом сообщества даёт код 27. При коде 100 / `link_photo` — точный ответ в лог, пауза `LINK_RETRY_PAUSE` (3,5 с) и повтор с тем же вложением; после второго отказа ставится `fallback_attachment` (обложка) или запись выходит без вложения |
| Обложки разделов | `social.section_photo`, `social.first_section_photo`, `social._fallback_photo`, `social.SEASON_SUFFIX` | `VK_SECTION_PHOTOS`: `obed=457239031`, несколько ID через `|` (`obed=1|2|3`) ротируются по дню, сезонный ключ `obed_winter`/`obed_spring`/`obed_summer`/`obed_autumn` важнее обычного; `first_section_photo` — первая доступная, `_fallback_photo` — раздел → первая → `function_photo` |
| Ограничение ВК (07.12.2026) | `wall.post`, `wall.parseAttachedLink`, `photos.getWallUploadServer`, `docs.getWallUploadServer` | сниппет ссылки ВК строит только через `wall.parseAttachedLink` с пользовательским токеном (`photos`, `wall`); с ключом сообщества `parseAttachedLink`, `getWallUploadServer`, `getUploadServer`, `pages.clearCache` возвращают код 27, а `wall.post` — 100 / `link_photo_sizing_rule`. `docs.getWallUploadServer` — код 15, `docs.getUploadServer` — 27. Без `VK_PHOTO_TOKEN` карточка не гарантирована, но обложка раздела (`photo-...`) принимается |
| Посты о функциях | `social.publish_feature`, `cards.feature_card` | одна карточка для ВК и Telegram; без токена — страница `/r/<slug>`; `function_photo()` — если страница не создалась; после двух отказов ссылки — обложка `funkcii` |
| Telegram без двойной генерации | `social.publish`, `social.build_tg_image` | переданный `image` уходит в канал как есть; `TG_IMAGE_PROVIDER` (`free`/`cloudflare`/`leonardo`) рисует только при `image is None`; при `card` картинка в канал не генерируется |
| Совместимость | `config.VK_IMAGE_MODE` | больше не выбирает сервер загрузки; оставлен как старый флаг |

### 4.12. Годовой календарь и обложки ВК (декабрь 2026)

| Возможность | Код | Контракт |
|---|---|---|
| Календарь | `calendar_themes.HOLIDAYS`, `MONTHS`, `SEASONS`, `SECTION_CODES` | 12 праздничных окон: 7 прежних (плавающие Масленица `start_days=-55`, `end_days=-49` и Пасха `-1..+3` от Пасхи; 24–30.12, 1–5.01, 20–23.02, 5–8.03, 1–5.05) и 5 старорусских по одной карточке (Рождество 07.01, Крещение 19.01, Троица Пасха+49, Иван Купала 07.07, Покров 14.10); 12 месяцев `m01..m12`, 4 сезона; в каждом месяце и сезоне по 12 слотов разделов; всего 234 слота |
| Тема дня | `calendar_themes.theme_for`, `style_for`, `holiday_at`, `holiday_card`, `_orthodox_easter`, `holiday_window`, `month_key`, `season_key` | приоритет от частного к общему: активный праздник → месяц → сезон; `season`, `month` и `style` всегда в ответе; Пасха считается юлианской пасхалией +13 дней, `holiday_window` понимает и фиксированные, и плавающие окна; `holiday_card(day)` — запланированная карточка дня (`label`, `index = (day - start_date).days`, `key`, `title`) или `None` вне праздника |
| Хранение обложек | `accounts.sess_get/sess_set`, `sess_mark_forever`, ключ `vk:covers` | `ids` по слотам, `pending` (слот, ждущий ссылку), `skipped` (до какой даты), `quota` (за день); после каждой записи — `sess_mark_forever`, иначе `sess_prune` удалит через 3 дня |
| Выбор обложки | `social.pick_cover`, `social.pick_custom_cover`, `social._fallback_photo` | своя обложка: праздник → `<code>_m12` → `m12` → `<code>_winter` → `winter` (только `vk:covers`); без неё — рисованная карточка; в праздничном слоте карточка дня берётся по `(day - start_date).days` (i-й день окна — i-я заготовленная карточка), без повтора чужой карточки при неполном наборе (тогда работает месячная/сезонная/старая обложка); в месячных/сезонных слотах фото ротируются по `day.toordinal()`; `pick_cover` по-прежнему отдаёт старые `.env`-обложки как запасной путь после двух отказов ВК |
| Визуал обложки `/covers` | `cover_art.group_card`, `cover_art._fit_title`, `cover_art._HEROES`, `calendar_themes.cover_group`, `TYPE_LABELS`, `PERIOD_TITLES`, `TILE_GRADIENTS`, `MONTH_SEASON`, `COVER_ACCENTS`, `cards.PALETTES` | `/covers` рисует карточку 1200×630 через `cover_art.group_card(type, period, style=…, period_code=…, variant=…)` в 2× с LANCZOS: слева бейдж «РЕЦЕПТ ДНЯ», крупный тип блюда (авто-кегль 112→42, до 2 строк), период и подвал «Кухонный помощник · menu.ymayaka.ru»; справа скруглённая плитка с градиентом/свечением/бумажным зерном, орнаментом периода (`_pattern_*`, для Масленицы/Рождества — `_decor_*`) и героем по `cards.dish_code` (`_HEROES`, fallback «горячее»); 17 градиентов плитки, палитры `cards.PALETTES`, акценты `COVER_ACCENTS` для `maslenitsa`/`rozhestvo`; `cards.post_card`/`make_card` остаются для постов, рецептов и промо и по умолчанию не меняются (см. 4.18, 4.20) |
| Разнообразие рецепта | `social.build_post_full(day=...)`, `social._variety_for`, `social.HOLIDAY_BRIEFS`, `social.section_for` | см. 4.17 и 4.19 (ADR-021, ADR-023): вне праздников разделы — перемешанный цикл 11, обычные дни: общие техники (5, включая сборку без готовки) и время 15–90 без темы месяца/сезона; в праздник (`holiday_at`) раздел и подсказка берутся из ярлыка карточки дня (`HOLIDAY_BRIEFS`), тема праздника; для праздничного стола — духовка и 45–90 мин, а для «После Нового года» (`holiday_post_ny`) — лёгкое меню, общие время и `POST_NY_APPLIANCES` (без аэрогриля); в праздничный день `build_post_full` передаёт в промпт `required_dish` — ярлык карточки дня как обязательный тип блюда, а не мягкую подсказку |
| Очередь | `calendar_themes.next_needed_cover`, `calendar_themes.cover_group` | праздник ≤21 дня → 12 слотов текущего сезона → следующего → месяцы текущего сезона → следующего → дальние сезоны → остальные месяцы; `None`, когда всё заполнено; слот несёт `style` и `variant` (код раздела `SECTION_CODES` для сезонов/месяцев, ярлык блюда для праздника); `cover_group(slot)` даёт `type`/`period`/`period_code`/`style`/`variant` для `cover_art.group_card` |
| Ручной генератор | `bot_social.daily_cover_job`, `reminders.setup_scheduler`, `bot_social._send_cover` | 19.12.2026 ежедневная отправка `vk_covers` в 10:00 владельцу возвращена в планировщик; `daily_cover_job` рисует карточку 1200×630 локально через `cover_art.group_card` (без сети) для `/covers` → «Сгенерировать следующую обложку сейчас»; посты сами рисуют карточку `cards.make_card`, нативная загрузка в ВК возможна с `VK_PHOTO_TOKEN` |
| Ручная загрузка | `bot_social.cmd_covers`, `cv:next/redo/skip/show`, `calendar_themes.save_cover_link` | `/covers` — прогресс и кнопка генерации; бот присылает рисованную карточку с подписью и кнопками; ссылка `vk.com/vk.ru/photo-...` или `pid` ответом сохраняется в ожидающий слот, owner проверяется по `VK_GROUP_ID`, дубли не добавляются |

### 4.13. Качество рецептов и каскад LLM (декабрь 2026)

| Возможность | Код | Контракт |
|---|---|---|
| Меры в шагах | `prompts.COOKING_RULES`, `prompts.MEASURE_TAIL`, `SYSTEM_PROMPT`, `DAY_MENU_SYSTEM_PROMPT` | в каждом шаге у каждого ингредиента количество: сначала бытовая мера, в скобках точные граммы/мл; тот же порядок в списке «Продукты:»; в шагах повторяется ровно то же количество, что в «Продукты:» (та же бытовая мера и те же граммы, в том же порядке); только граммы без бытовой меры в шагах запрещены; финальное напоминание в конце запроса |
| Продукты в наличии | `prompts.availability_block`, `build_user_prompt`, `build_day_menu_user_prompt`, `build_week_basket_user_prompt` | по умолчанию 3–5 сочетающихся продуктов из списка + 1–2 добавки; `only_available` — только список (плюс вода, соль, перец, растительное масло); `use_all` — каждый продукт из списка; вместе — использовать всё и ничего не добавлять |
| Флаги в боте | `keyboards.confirm_kb`, `confirm:opt:only/all`, `bot_vision._pick_kb`, `vp:o:only/all` | галочки на экране подтверждения рецепта/меню/плана и на выборе продуктов после фото; состояние в FSM (`only_available`, `use_all`) |
| Флаги на сайте | `web_api.Params.only_available/use_all`, `web/index.html` (`F.only`, `F.useAll`, `#only-av`, `#use-all`) | галочки в «Дополнительных настройках», уходят в `/api/recipe`, `/api/daymenu`, `/api/week` |
| Рейтинг состава | `vision.LABEL_PROMPT`, `vision._label_result`, `bot_extras.label_text`, `bot_extras.SCORE_EMOJI`/`SCORE_LEGEND`/`label_help_kb`, `lb:help`, `lb:add:<i>`, `bot_extras.add_label_to_diary`, `web/index.html` (`scoreBadge`, `scoreLegend`, `lbCard`, `data-lb-diary`) | в начале ответа оценка A–E с расшифровкой и конкретная частота; при двух фото — явный вердикт, какой продукт лучше, с учётом цели профиля (`goal_text`); модель отдаёт примерные `kcal100/protein100/fat100/carb100`, в тексте «Примерно N ккал на 100 г» и кнопка «📒 В дневник» (100 г, только при включённом дневнике; `POST /api/diary` принимает `protein/fat/carb`); в боте оценка цветным кружком и кнопка справки, на сайте — цветной бейдж, справка «Что значат буквы A–E?» и кнопка «В дневник (100 г)» |
| Отделы покупок | `shopping.department_of`, `shopping.group_terms`, `format_shopping_message`, `format_store_links`, `web_api.links_for` | 6 отделов + «📦 Прочее»; «🧊 Заморозка» только для замороженного; паста и её виды — в крупах, составные пасты (том ям, мисо, карри, зубная) — в «Прочем», томатная/арахисовая/шоколадная — в бакалее; хлеб и его виды (чиабата, багет, лаваш, пита) — в крупах/хлебе; отдел приходит в API и группирует списки в боте и на сайте |
| Каскад LLM | `ai.provider_chain`, `ai.build_payload`, `ai._call_provider(model=...)`, `config.LLM_PROVIDER=deepseek`, `OPENROUTER_FREE_MODELS` | DeepSeek (`deepseek-flash`) → Groq (`openai/gpt-oss-120b`) → OpenRouter free; reasoning у OpenRouter выключен, у gpt-oss — `reasoning_effort: low`; список моделей меняется через `.env`; явный `LLM_PROVIDER` ставит провайдера первым |
| Минуты и таймеры | `prompts.COOKING_RULES`, `timers.has_cooking`, `timers.step_timers`, `bot_cook.render`, `recipe_share.py`, `web/index.html` (`hasCook`, `stepTimers`) | минуты только для тепловой готовки/ожидания (варка, жарка, тушение, запекание, подсушивание, настаивание, маринование); шаг из одной нарезки/мойки/смешивания кнопку таймера не получает |

### 4.14. Поддержка проекта и fair-use (декабрь 2026)

| Возможность | Код | Контракт |
|---|---|---|
| Лестница цен | `plans.PRICE_STAGES`, `plans.price_stage`, `plans.stage_label`, `plans.offers`, `config.PRICE_LADDER` | по Москве: 12.12.2026–11.03.2027 — 99 ₽/65 ⭐ и 790 ₽/525 ⭐ («Стартовая цена для первых участников»); 12.03–11.09.2027 — 149/100 и 1199/800 («Специальная цена раннего доступа»); с 12.09.2027 — 199/135 и 1499/1000 («Поддержка развития проекта»); публичного таймера нет — только подпись текущего этапа |
| Ручной режим | `config.PREMIUM_PLANS`, `web_api.admin_settings`, `web/admin.html` | формат `month=30:99:65,year=365:790:525`; сохранение тарифов без галочки «Цены по расписанию» ставит `PRICE_LADDER=false` и включает ручные значения |
| Фиксированные звёзды | `config.STARS_AUTO=false`, `bot_profile.pre_checkout` | автопересчёт по курсу ЦБ выключен по умолчанию; в `pre_checkout_query` допуск 95–105 % от цены счёта, старые инвойсы 220/270 ⭐ отклоняются |
| Fair-use платящего | `usage.month_count`, `usage._set_cheap`, `usage.left`/`try_spend`, `ai.CHEAP` | после `PREMIUM_TEXT_MONTH=100` текстовых подборов в календарный месяц платящего — дешёвый каскад моделей (Groq → OpenRouter `:free` → DeepSeek при сбое); `recipe` у `premium` не блокируется месячным лимитом (100 — справочное значение тарифа), счётчик `recipe` у `premium` скрыт (`usage.left` → `None`, `/api/me` без `left.recipe`, бот и сайт без строки «Осталось…»), у `free`/`anon` лимит, счётчик и добрый отказ остаются; скрытых дневных потолков `PREMIUM_TEXT_DAILY`/`PREMIUM_PHOTO_MONTH` больше нет (ADR-019); дневные общие предохранители остаются |
| Месячный запас бесплатного | `usage._monthly_refusal`, `usage.MONTH_TEXT`, `usage.POOL_TEXT` | общий пул `FREE_MONTHLY_POOL=1500` бесплатных генераций в календарный месяц; личные скрытые `FREE_TEXT_MONTH`/`FREE_PHOTO_MONTH` убраны — их роль выполняют явные месячные лимиты по 8 видам (`LIMITS_FREE`), отказ предлагает поддержать проект и заглянуть в «Книгу рецептов» |
| Апселл | `bot.support_line`, `web/index.html` (`supportNudge`), `plans.can_upsell` | внизу удачного рецепта и списка покупок, только бесплатным, не чаще 1 раза в 4 подбора |
| Тексты и витрина | `plans.status_text`, `locked_text`, `next_step`, `payinfo.py`, `payanyway.py` | «Поддержать проект», «в благодарность открываются функции „Повар“»; «Купить/Оформить подписку» и «Сайт без рекламы» убраны; `/oplata` и PayAnyWay описывают услугу доступа к цифровым функциям |

### 4.15. Рисованные карточки и промо-набор (декабрь 2026)

| Возможность | Код | Контракт |
|---|---|---|
| Стиль карточки | `cards.post_card`, `cards._header`, `cards._wash`, `cards._frame`, `cards.PALETTES` | тёплый кремовый фон с фактурой, двойная рамка с ромбиками, крупный заголовок антиквой и подзаголовок слева, волнистая заливка справа; подпись «● Кухонный помощник»; примитивы Pillow, без сети и внешних файлов; шрифты: DejaVu Serif/Georgia → DejaVu → Segoe UI/Arial → `CARD_FONT`/`CARD_FONT_BOLD` |
| Сезонные сцены | `cards._scene`, `cards._dish`, `calendar_themes.style_for` | `winter` — какао с маршмеллоу, печенье, хвоя; `newyear` — свеча, мандарины, подарок; `spring`/`mar8` — тюльпаны в вазе, ленты; `summer` — лимонад, солнце, ягоды; `autumn` — тыква, яблоки, листья; `maslenitsa` — блины с мёдом и ягодами; `easter` — кулич, крашенки, верба; `may` — шампур на углях, зелень; `default` — тарелка супа с паром и томатами; при `variant` герой заменяется блюдом категории, декор стиля остаётся (4.18) |
| Карточка рецепта | `cards.make_card`, `cards.parse` | те же метрики, что раньше: время, порции, ккал на порцию, Б/Ж/У; 1200×630 по умолчанию, любой размер (промо — 1200×900); `feature_card` — обёртка `post_card` с сезонным `style`; необязательный `variant` (по умолчанию `""`) передаётся в `_scene` |
| Промо-набор | `cards.promo_cards`, `cards.PROMO` | 9 PNG 1200×900: обложка альбома; рецепт под вкус/время/технику; фото холодильника; меню и план; список покупок по отделам; корзина ВкусВилла; проверка состава A–E; меры и таймеры; дневник/КБЖУ и поддержка от 99 ₽ |
| Выгрузка | `scripts/make_promo_cards.py`, `bot_social.cmd_promocards` | `python scripts/make_promo_cards.py --out DIR [--season …]` сохраняет `01_cover.png … 09_support.png`; `/promocards` (только админ) рисует набор, кладёт в `config.PROMO_CARDS_DIR` (`promo_cards/`, в git не попадает) и присылает файлами без сжатия |
| Тесты | `tests/test_cards_style.py`, `tests/test_promo_cards.py`, `tests/test_cover_variants.py` | все стили и оба размера, праздничные даты (Пасха/Масленица), приоритет своей обложки, отсутствие нейросети для ВК, 9 карточек, CLI и `--season`; варианты блюд/разделов по всем стилям и праздникам, сохранность 7 новогодних и обычных карточек |

### 4.16. Месячные лимиты, книга в отказах и идеи 19.12.2026 (ADR-019, ADR-020)

| Возможность | Код | Контракт |
|---|---|---|
| Месячные лимиты | `config.MONTHLY_LIMITS`, `plans.KINDS`/`_parse_limits`/`limits_of`/`limit`, `usage.month_start`/`try_spend`/`left`/`left_text` | 8 видов (`recipe`, `daymenu`, `week`, `missing`, `photo`, `label`, `voice`, `foodai`) в календарный месяц по Москве; формат `вид=N/m`, старые `вид=N/дней` игнорируются и берутся из `MONTHLY_LIMITS`; `limits_of` → `(n,"month")`, `left_text` → «Осталось в этом месяце: X из Y»; счётчик бота и сайта общий (`gens`); дневные `DAILY_GEN_CAP`/`DAILY_GEN_CAP_ANON`/`WEB_IP_DAILY_GENS` остаются |
| Утверждённые числа | `config.MONTHLY_LIMITS` | `open`: 90/30/10/150/150/90/120/300; `free`: 20/8/4/8/8/8/8/8; `premium`: 100/12/10/30/30/20/50/200; `anon`: 1/0/0/1/1/0/0/0 (в порядке `KINDS`) |
| Админка и витрина | `web_api._limits_spec`, `web/admin.html`, `web/index.html`, `payinfo.TARIFF_ROWS`, `plans.status_text` | одна колонка «в месяц» и 8 строк в админке; `/api/me` `left` = `[осталось, n, "month"]`; `/oplata` и профиль пишут «в месяц»; `TRIAL_TEXT` про месяц |
| Голос и FoodAI в лимитах | `bot_vision.voice_middleware`, `food_ai.estimate`, `usage.GEN_COST_RUB["voice"]=0.1` | голос и вопросы о калорийности пишутся в `gens` через `usage.try_spend(uid, "voice"/"foodai", src)`, сбой возвращает `unlog`; кэш `food_ai` лимит не тратит; `voice` — месячный лимит вместо `VOICE_DAILY` |
| Добрые отказы | `usage.BOOK_HINT`, `usage._refusal`, `bot_profile.upsell_kb(uid, kind)`, `spend_gate`, `bot_vision`, `bot_extras`, `bot_book` | отказ по лимиту говорит про «в этом месяце»/1-е число, напоминает про «Книгу рецептов» и поддержку; клавиатура: «📖 Книга рецептов» (`book:open`) всем, для `daymenu`/`week` — «Собрать из книги» (`daymenu:frombook`/`weekmenu:frombook`), пробная/поддержка — при `can_upsell` |
| Меню и план из книги | `book.pick`, `day_menu.from_book`, `week_menu.from_book`, `daymenu:frombook`, `weekmenu:frombook` | готовые рецепты по разделам книги с учётом техники/времени/порций и исключений; без ИИ, без лимита и без пополнения книги; план — сразу все дни, докупка по дням — только новые продукты; если рецептов нет — понятный `ValueError` |
| Оценка рациона A–E | `menu_score.score_texts`, `day_menu.build_summary_view`, `week_menu.build_status_view`, `bot_diary.diary_view`, `web_api._diary_payload`, `web/index.html` (`diaryCards`) | эвристика по группам полезных продуктов и маркерам переработки; строка «🥗 Оценка полезности рациона: … (примерно, по составу блюд)» на экранах меню, плана, в дневнике бота после Б/Ж/У и на сайте под Б/Ж/У (`/api/diary` → `score`), без ИИ |
| Голос на сайте | `POST /api/voice` (`web_api.voice_transcribe`), `vision.transcribe` (MIME по расширению), `web/index.html` (`VO`, `data-voice`, `#voice-in`, `MediaRecorder`), `/api/me` `voice_on` | запись в браузере или файл ≤10 МБ; `feature_on(uid,"voice")` (403) и месячный лимит `voice` (429 с текстом); ответ `{"text"}`; пустой текст — 422, сбой Whisper — 502; текст дописывается в поле продуктов |
| Приоритет полки | `profile_ctx.shelf_items`/`shelf_block`, `prompts.build_user_prompt`/`build_day_menu_user_prompt`/`build_week_basket_user_prompt`, `book._shelf_hits`/`find`/`pick` | при `plans.shelf_on(uid)` до 25 продуктов с полки попадают в мягкую подсказку промпта (1–3 продукта, повторяющиеся базовые — регулярно, не запрет); `find`/`pick` при прочих равных выбирают рецепт с большим совпадением; `only_available`/`use_all` не меняются |

### 4.17. Разнообразие «Рецепта дня» и оценка дневника (21.12.2026, ADR-021)

| Возможность | Код | Контракт |
|---|---|---|
| Разделы «Рецепта дня» | `social.SECTION_EPOCH`, `social._raw_order`/`_cycle_order`, `social.section_for` | цикл из 11 разделов от 01.01.2026; порядок внутри цикла перемешан `random.Random(20260101 + cycle)`, первый элемент не совпадает с последним прошлым (swap первых двух); `variant` сдвигает позицию в цикле; за цикл все разделы по разу, соседние дни не повторяются |
| Техника и время | `social.APPLIANCES`/`TIMES`/`HOLIDAY_APPLIANCES`/`HOLIDAY_TIMES`, `_daily_choice`, `_variety_for` | обычные дни: 5 техник (включая `[]` — сборка без готовки) и 6 времён (15–90), детерминированный выбор с исключением вчерашнего при наличии альтернатив; праздник (`holiday_at`) — духовка, 45/60/90 и тема праздника в `variety_hint`; в обычные дни `Тема:` и тема месяца/сезона не добавляются |
| Сезонность и запреты в промпте | `prompts._SEASON_FRESH`, `prompts.season_line`, `prompts.build_user_prompt` | сезонные списки без цитрусовых, «Сейчас в сезон: …»; при `avoid_products`/`avoid_methods` строки запрета повторять недавние основные продукты и способы готовки |
| История поста | `social._history`, `_history_items`, `_remember`, `_avoid_from_history`, `build_post_full`, `publish`, `bot_social._draft`/`_publish` | `social:history` = `{"titles": [...], "items": [{title, products, method, day}]}` до 40; старый `{"titles"}` синтезирует записи; продукты из `extract_shopping_terms`, способ из `🔥 Способ:` (запас — техника); `build_post_full` → `products`/`method`, `publish(..., products=None, method=None)` разбирает `body`/`text`; в промпт — последние 5 блюд, до 12 продуктов |
| Дневник: оценка A–E | `bot_diary.diary_view`, `web_api._diary_payload`, `web/index.html` | `score = menu_score.score_texts([title…])` по сегодняшним записям; строка в `diary_view` после Б/Ж/У при наличии записей; `/api/diary` → `score: dict|null` (обновляется при добавлении/удалении/копировании), на сайте `esc(d.score.line)` под Б/Ж/У; пустой дневник — `None` |

### 4.18. Сцены карточек «Рецепт дня» ВК по категориям блюд (24.12.2026, ADR-022)

| Возможность | Код | Контракт |
|---|---|---|
| Разбор категории | `cards.dish_code(variant)` | код раздела (`zavtrak → завтрак`, `obed → обед`, `uzhin → ужин`, `perekus → перекус`, `desert → десерт`, `supy → суп`, `kbzhu → полезное`, `zabeg → забег`, `massa → масса`, `balans → баланс`, `ayurveda → аюрведа`, `funkcii → возможности`), названия разделов соцсетей и ярлыки праздников → канонический код блюда; «ё» → «е», регистр не важен; длинные фразы раньше коротких («блинный пирог» → `пирог`, «мясное горячее» → `мясо`, «лёгкое горячее» → `горячее`, «овощи на мангале» → `овощи`, «лёгкий суп» → `суп`, «тёплый салат»/«весенний салат» → `салат`, «творожная пасха» → `пасха`, «фруктовое»/«крупяное»/«овощное»); пустое/неизвестное → `""` |
| Сцена по категории | `cards._scene`, `cards._dish`, `cards._newyear_variant`/`_newyear_dish` | для любого стиля при известном `code` фон, палитра, рамка, подпись и сезонный декор стиля сохраняются, центральный герой рисуется `_dish` по коду (`завтрак`, `обед`, `ужин`, `перекус`, `полезное`, `забег`, `масса`, `баланс`, `аюрведа`, `возможности`, `суп`, `овощи`, `крупы`, `фрукты`, `мясо`, `пирог`, `выпечка`, `блины`, `оладьи`, `сырники`, `начинки`, `кулич`, `пасха`, `крашенки`, `гриль`, `салат`, `горячее`, `рыба`, `гарнир`, `десерт`, `напиток`, `закуска`); при `code == ""` прежняя общая сцена; для `newyear` сохранены ели, подарок, мандарины и 7 прежних блюд (`закуска`, `салат`, `горячее`, `рыба`, `гарнир`, `десерт`, `напиток`) |
| Вариант слота и публикации | `calendar_themes._slot`/`_season_slots`/`_month_slots`/`next_needed_cover`, `bot_social._send_cover`/`_send_image`, `social.publish`/`build_image`, `cards.make_card`/`post_card` | слот несёт `variant` (код раздела у сезона/месяца, ярлык блюда у праздника); `/covers` (`bot_social._send_cover`) получает группу через `calendar_themes.cover_group(slot)` и рисует `cover_art.group_card(type, period, style=…, period_code=…, variant=…)` (см. 4.20), в подпись к фото идёт `slot['label']` (`bot_social._cover_caption`), `calendar_themes.cover_badge` остался вспомогательным helper'ом (проверяется `test_calendar_themes`); `publish` передаёт `variant=section or ""`; `build_image(title, text, style=None, variant=None)` берёт явный `variant`, иначе `dish_code(title)`, потом `dish_code(text)`; `_send_image` предпросмотра передаёт `variant=draft.get("section") or ""`; `make_card`/`post_card` принимают `variant=""`; вызовы без варианта (рецепты в чате бота, промо) не меняются |
| Тесты | `tests/test_cover_variants.py`, `tests/test_calendar_themes.py`, `tests/test_cards_style.py` | все ярлыки каждого праздника и 12 разделов каждого стиля дают уникальные PNG в общей палитре; неизвестный/пустой вариант равен прежней сцене; детерминизм; слоты/очередь несут `variant`; 7 новогодних, обычные карточки и промо не сломаны |

### 4.19. Согласование «Рецепта дня» с заготовленной карточкой праздника (26.12.2026, ADR-023)

| Возможность | Код | Контракт |
|---|---|---|
| Карточка дня праздника | `calendar_themes.holiday_card(day)` | для активного праздника (`holiday_at`) возвращает `{**HOLIDAYS[key]["days"][index], "key", "index", "title"}`, `index = (day - start_date).days`; вне окна — `None`; при пересечении окон действует приоритет `holiday_at` |
| Раздел и подсказка праздника | `social.HOLIDAY_BRIEFS`, `social.section_for(variant, day)` | 33 уникальных ярлыка праздников (28 прежних + 5 старорусских) → `(раздел, подсказка ИИ, хештеги)`; в праздничный день `section_for` возвращает запись ярлыка карточки дня и не зависит от `variant` («Другой рецепт» не меняет категорию); вне праздников — прежний перемешанный цикл 11 разделов; неизвестный ярлык — раздел с его текстом и общей праздничной подсказкой |
| Соответствие категории | `cards.dish_code`, `social.build_post_full`, `social.publish`, `social.pick_custom_cover` | раздел праздника равен ярлыку (`dish_code` совпадает с категорией заготовленной карточки); `pick_custom_cover` берёт фото праздничного слота по `(day - start_date).days`, месячные/сезонные слоты — по коду раздела и `day.toordinal()`; рисованная карточка поста получает `variant=section` |
| Тесты | `tests/test_calendar_themes.py`, `tests/test_social.py` | `holiday_card` (24–30.12, вне окна), полнота `HOLIDAY_BRIEFS`, для каждого праздника в активные дни `section_for(0/1)` и `dish_code` по карточке дня, 7 новогодних id по дням 24–30.12, зимние слоты по разделу рецепта; всего 116 проверок; `test_social` сверяет подсказку `section_for(0)[1]` в `variety_hint` (работает и в обычный, и в праздничный день) |

### 4.20. Обложки ВК «период × тип блюда» (28.12.2026, ADR-024)

| Возможность | Код | Контракт |
|---|---|---|
| Новый рендер обложек | `cover_art.group_card`, `_fit_title`, `_HEROES`, `_decor_maslenitsa`, `_decor_rozhestvo`, `_make_base`, `TILE_GRADIENTS`, `MONTH_SEASON`, `COVER_ACCENTS` | PNG 1200×630 (рендер 2× + LANCZOS) для `/covers`; слева бейдж «РЕЦЕПТ ДНЯ», крупный тип блюда (кегль 112→42, до 2 строк, проверка ширины строк), период и подвал «Кухонный помощник · menu.ymayaka.ru»; справа плитка с градиентом, свечением, детерминированным бумажным зерном, орнаментом периода и многослойным героем по `cards.dish_code` (fallback «горячее»); только Pillow, без numpy/сети; `cards.post_card`/`make_card` не меняются |
| Маппинг слота и праздники | `calendar_themes.cover_group`, `TYPE_LABELS`, `PERIOD_TITLES`, `HOLIDAYS` | `cover_group(slot)` → `{type, period, period_code, style, variant}`; 12 типов (`TYPE_LABELS`), 12 периодов (`PERIOD_TITLES`), сезон/месяц из `slot_id`; 5 новых однодневных праздников: Рождество 07.01 → «Сочиво», Крещение 19.01 → «Кутья», Троица Пасха+49 → «Зелёные щи», Иван Купала 07.07 → «Ягодный пирог», Покров 14.10 → «Осенний пирог»; `progress().total == 234` |
| Палитры и ярлыки | `cards.PALETTES`, `cards._DISH_RULES`, `cards._dish`, `social.HOLIDAY_BRIEFS` | 5 новых стилей (`rozhestvo`, `kreschenie`, `troitsa`, `kupala`, `pokrov`) с уникальными `circle`; правила `сочиво`, `кутья`, `щи` (для «зелёные щи»), `ягодный пирог`, `осенний пирог` и сцены `_dish`; `HOLIDAY_BRIEFS` дополнен 5 ярлыками (33 всего) |
| Подключение `/covers` | `bot_social._send_cover` | вызывает `calendar_themes.cover_group(slot)` и `cover_art.group_card(spec["type"], spec["period"], style=spec["style"], period_code=spec["period_code"], variant=spec["variant"])`; ручной процесс (`pending`, `save_cover_link`, `vk:covers`) не меняется, `cards.post_card` из `_send_cover` убран |
| Тесты | `tests/test_recipe_card_groups.py`, `tests/test_calendar_themes.py`, `tests/test_cards_style.py`, `tests/test_cover_variants.py`, `tests/test_promo_cards.py` | контракт `group_card` (PNG 1200×630, >20 КБ, >200 цветов, детерминизм, 12 типов и 12 разных плиток-героев, все 12 праздников + 4 сезона + 12 месяцев через `cover_group` + `group_card`, разные правые плитки при одинаковом тексте, fallback неизвестного типа/варианта на «горячее», многоточие `_fit_title` при усечении до 2 строк и укорачивание длинного слова без пробелов, длинные заголовки без наезда на плитку), `cover_group`, палитры, `_send_cover` через шпион `cover_art.group_card` без `cards.post_card`; старые тесты зелёные |

---

## 5. Данные и настройки

### 5.1. Где что хранится

| Хранилище | Путь | Содержимое |
|---|---|---|
| SQLite аккаунтов | `accounts.db` (переопределяется `ACCOUNTS_DB`) | аккаунты, подписки, платежи, избранное, «полка», FSM, настройки, обратная связь, промокоды (`promo_codes`, `promo_used`), партнёры (`partners.share`, `partners.owner_tg`), списки (`shop_lists.saved`) |
| SQLite учёта | `usage.db` (переопределяется `USAGE_DB`) | генерации, лимиты, события, статистика |
| SQLite сайта | `web_data/web.db` (каталог — `WEB_DATA_DIR`) | `devices`, `events`, `ads`, `ad_events`, `kv`, загрузки |
| JSON бота | `user_data.json` | последний запрос, порция, история напоминаний |
| JSON меню | `day_menu.json`, `week_menu.json` | сохранённые меню и планы |
| JSON настроек | `store_prefs.json` | выбранные магазины |
| Память процесса | `last_recipe.py` | последний показанный рецепт (для кнопки «В избранное») |

Таблицы `accounts.SCHEMA` (сверяется `scripts/check_drift.py`):

<!-- SCHEMA-TABLES:START -->
`shelf`, `links`, `link_codes`, `subs`, `payments`, `promo_used`, `promo_codes`, `refs`,
`friend_codes`, `friend_rewards`, `sess`, `shared_recipes`, `menus`, `favs`, `settings`,
`admin_log`, `diary`, `energy`, `pub_recipes`, `feedback`, `consents`, `goals`, `weights`,
`book`, `book_seen`, `alias`, `pay_orders`, `book_votes`, `partners`, `partner_settlements`,
`macro_ref`, `shop_lists`, `ai_foods`
<!-- SCHEMA-TABLES:END -->

Идентификация на сайте — без регистрации: `POST /api/device` создаёт случайный код устройства, который
браузер хранит у себя. В общем ядре устройство приводится к `chat_id = 10**12 + id`, поэтому один код
работает и для сайта, и для привязанного Telegram-аккаунта.

### 5.2. Настройки

- Все секреты и параметры читаются **только** через `config.py` из `.env` (`load_dotenv()`).
- Шаблон переменных — `.env.example`; реальный `.env` в git не попадает (см. `.gitignore`).
- Ключевые группы настроек: `BOT_TOKEN`, провайдеры LLM и их ключи (`LLM_PROVIDER=deepseek`, `OPENROUTER_FREE_MODELS`), `TAVILY_API_KEY`, лимиты и тарифы
  (`LIMITS_*`, `DAILY_GEN_CAP*`, `PREMIUM_PLANS`, `PRICE_LADDER`, `PREMIUM_FEATURES` — по умолчанию `memory,pdf,cart,tailor,mylist,kbju`, fair-use `PREMIUM_TEXT_MONTH`/`PREMIUM_TEXT_DAILY`/`PREMIUM_PHOTO_MONTH`/`FREE_TEXT_MONTH`/`FREE_PHOTO_MONTH`/`FREE_MONTHLY_POOL`), магазины (`STORE_URL_*`, `VKUSVILL_*`), веб
  (`WEB_SECRET`, `WEB_APP_URL`, `WEB_DATA_DIR`, `WEB_DAILY_LIMIT`), напоминания (`REMINDER_*`),
  платежи (`PAYANYWAY_*`, `PAYMENT_*`), соцсети (`VK_*`, `SOCIAL_*`), админы (`ADMIN_TG_IDS`).

> ⚠️ `.env` содержит секреты: его нельзя читать, логировать или передавать во внешние сервисы.

---

## 6. Поток данных (упрощённо)

```text
Telegram (aiogram, bot.py)  ─┐                         ┌→ ПРОДУКТЫ_СПИСОК → ссылки магазинов (stores/)
                             ├→ анкета (FSM/веб-форма) │
Сайт (web/index.html → API) ─┘          │              ├→ БАЗОВЫЕ_ПРОДУКТЫ / ИСПОЛЬЗОВАНО_БАЗОВЫЕ → остатки плана
                                        ▼              │
                                 search.py  →  ai.py  →  prompts.py  →  парсеры (shopping.py, day_menu.py,
                                                                        week_menu.py, book.py)
                                        │
                                        ▼
                          рецепт / меню / план + КБЖУ + список покупок
                                        │
                    ┌───────────────────┼────────────────────┐
                    ▼                   ▼                    ▼
             сообщение в боте      ответ API сайта      сохранение в БД/JSON
```

---

## 7. Что считается устаревшим / служебным

Перечисленное лежит в корне, но в текущей логике не используется или нужно только для истории:

- `venv/` — старое окружение (рабочее — `.venv/`);
- `cooking_web_update/`, `cooking_web_update.zip`, `Claude outputs/` — архивы прошлых сессий;
- `admin.html`, `index_1.html` — старые страницы схемы «сайт на Тильде»;
- `kitchen_bot/` — пустой каталог;
- `favorites.json` — прежнее JSON-хранилище избранного (сейчас избранное в `accounts.db`);
- `.env.examplecopy` — служебная копия шаблона.
