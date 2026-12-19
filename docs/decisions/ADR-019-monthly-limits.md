# ADR-019: Месячные лимиты подбора по 8 видам, добрые отказы с книгой и сборка меню из книги

| Поле | Значение |
|---|---|
| Статус | Принято |
| Дата | 2026-12-19 |
| Ветка | `feature/monthly-limits` |
| Связанные документы | `docs/designs/monthly-limits.md`, `docs/ARCHITECTURE.md` |

## Контекст

Лимиты тарифов считались на скользящее дневное окно (`вид=N/дней`), поэтому в поездке нельзя было
собрать рацион на 3 дня и несколько раз за месяц попробовать меню/рецепты, а бесплатные и платные
упирались в «1 в сутки». Нужны календарные месячные лимиты по всем видам генераций, счётчик
«Осталось в этом месяце: X из Y», честные тексты «в месяц», добрые отказы с «Книгой рецептов»
и возможность собрать меню/план из книги без ИИ и без лимита. Владелец утвердил числа 19.12.2026
(платным ≤100 ₽/мес себестоимости, бесплатным 1–2 раза в неделю).

## Решение

1. **Период** — календарный месяц по Москве (`usage.month_start()`, сброс 1-го числа 00:00 МСК).
   `usage.try_spend`, `usage.left`, `usage.month_count` считают `ts >= month_start()`. Счёт
   бота и сайта общий (`gens`), проверка и запись — одной транзакцией под `usage._lock`.
2. **8 видов** — `plans.KINDS = (recipe, daymenu, week, missing, photo, label, voice, foodai)`:
   `photo` общий для фото рецепта и полки; `label` — для проверки состава; `missing` — для замен
   и «Под меня»; `voice` и `foodai` переведены со своих дневных счётчиков на `gens`.
3. **Формат** — строки `вид=N/m`; старые `вид=N/дней` парсер `plans._parse_limits` игнорирует,
   недостающие виды берутся из `config.MONTHLY_LIMITS[plan]`. Внутренний контракт:
   `limits_of(plan)` → `{kind: (n, "month")}`, `usage.left` → `(осталось, n, "month")`.
   Админка пишет `вид=N/m` по 8 видам, форма — одна колонка «в месяц».
4. **Утверждённые значения по умолчанию** (`config.MONTHLY_LIMITS`):

   | Вид | open | free | premium | anon |
   |---|---:|---:|---:|---:|
   | recipe | 90 | 20 | 100 | 1 |
   | daymenu | 30 | 8 | 12 | 0 |
   | week | 10 | 4 | 10 | 0 |
   | missing | 150 | 8 | 30 | 1 |
   | photo | 150 | 8 | 30 | 1 |
   | label | 90 | 8 | 20 | 0 |
   | voice | 120 | 8 | 50 | 0 |
   | foodai | 300 | 8 | 200 | 0 |

5. **Fair-use** — личные скрытые потолки `FREE_TEXT_MONTH`/`FREE_PHOTO_MONTH` и дневные
   `PREMIUM_TEXT_DAILY`/`PREMIUM_PHOTO_MONTH` убраны; остаются общий пул `FREE_MONTHLY_POOL`
   (free/anon), порог `PREMIUM_TEXT_MONTH` + дешёвый каскад моделей (`_set_cheap`), а также
   дневные общие предохранители `DAILY_GEN_CAP`, `DAILY_GEN_CAP_ANON`, `WEB_IP_DAILY_GENS`
   (тексты про «сегодня/завтра» — это защита проекта, а не тариф).
6. **Тексты** — везде «в месяц»: `plans.status_text`, `plans.next_step`, `payinfo.TARIFF_ROWS`
   (8 строк, включая «Голосовой ввод» и «Вопросы о калорийности»), `helpdata`, счётчик
   на сайте и в боте, `TRIAL_TEXT` про месяц. `usage._refusal` говорит про «в этом месяце»
   и обновление 1-го числа и добавляет `BOOK_HINT`; для `voice`/`daymenu`/`week` — свои тексты.
7. **Добрые отказы** — `bot_profile.upsell_kb(uid, kind)` и `spend_gate(..., kind)`:
   «📖 Книга рецептов» (`book:open`) доступна всем; для `daymenu`/`week` — кнопка «Собрать
   меню/план из книги» (`daymenu:frombook`/`weekmenu:frombook`); пробная подписка и
   «Поддержать проект» — только когда `plans.can_upsell`. Клавиатуру с книгой показывают также
   отказы фото, голоса, состава и «Под меня».
8. **Меню и план из книги** — `book.pick(meal_key, base, exclude)` подбирает готовый рецепт
   раздела книги с учётом техники/времени/порций (с расширением условий при отсутствии точных),
   обходит исключённые продукты и уже выбранные рецепты; `day_menu.from_book` сохраняет меню,
   `week_menu.from_book` — сразу все дни плана (продукты дня — только новые к докупке);
   ИИ и лимит не тратятся, книга не пополняется; при отсутствии рецептов — понятный `ValueError`.
9. **Голос и FoodAI** — `bot_vision.voice_middleware` и `food_ai.estimate` списывают
   `usage.try_spend(uid, "voice"/"foodai", src)` и возвращают попытку `usage.unlog` при сбое
   до/во время запроса к модели; кэш `food_ai` лимит не тратит; `GEN_COST_RUB["voice"] = 0.1`.
10. **Обложка ВК** — `reminders.setup_scheduler` снова ставит ежедневную отправку `vk_covers`
    в 10:00 владельцу (возврат функции, потерянной при переписывании планировщика).

## Последствия

- Плюсы: лимиты предсказуемы за месяц и понятны человеку; себестоимость «Повара» ограничена;
  при упоре в лимит человек получает не тупик, а книгу рецептов и готовое меню/план из неё;
  старые дневные строки в БД/`.env` не ломают поведение.
- Минусы: на проде `PAYWALL_ENABLED=True`, поэтому free/premium лимиты начинают действовать
  сразу, с учётом генераций текущего месяца (числа заметно выше прежних дневных, риск минимален);
  месячный счёт `voice`/`foodai` начинается с момента выкладки (история `events`/сессий не
  мигрируется); при деплое в середине месяца «open» не «×30», а утверждённая таблица.
- Схемных миграций нет. Откат: revert коммита и деплой предыдущей версии — старые `LIMITS_*`
  в БД и таблица `gens` не меняются.
- После выкладки надо проверить на проде: `plans.limits_of("open")` и `free` → кортежи
  `(n, "month")`, `/api/health`, `/admin` → «Тарифы и лимиты» (одна колонка «в месяц», 8 строк),
  `/oplata`, счётчик в боте, расходы ИИ за сутки.

## Ссылки

- Код: `config.py`, `plans.py`, `usage.py`, `bot.py`, `bot_profile.py`, `bot_vision.py`,
  `bot_extras.py`, `bot_book.py`, `book.py`, `day_menu.py`, `week_menu.py`, `food_ai.py`,
  `web_api.py`, `web/index.html`, `web/admin.html`, `payinfo.py`, `helpdata.py`, `reminders.py`,
  `bot_social.py`.
- Тесты: `tests/test_monthly_limits.py`, `tests/test_menu_book.py`, `tests/test_limits.py`,
  `tests/test_fairuse.py`, `tests/test_vision.py`, `tests/test_launch.py`, `tests/test_v2_bot.py`,
  `tests/test_v2_admin.py`, `tests/test_v2_web.py`, `tests/test_web_missing.py`,
  `tests/test_audit.py`, `tests/test_audit2.py`, `tests/test_price_ladder.py`,
  `tests/test_extras.py`, `tests/test_lists.py`.
- `docs/designs/monthly-limits.md`.
