# ADR-024: Обложки ВК «период × тип блюда» в улучшенном Pillow-стиле

| Поле | Значение |
|---|---|
| Статус | принято (ветка `feature/vk-cover-groups`, коммит после ревью) |
| Дата | 2026-12-28 |
| Автор | агент (рыбка), согласовано с владельцем |
| Ветка / коммит | `feature/vk-cover-groups` (коммит после ревью) |
| Связанные документы | `docs/designs/vk-recipe-day-card-groups.md`, `docs/ARCHITECTURE.md` (4.12, 4.20), `docs/STATE.md`, `CHANGELOG.md`, ADR-022, ADR-023 |

## Контекст

Ежедневная очередь `/covers` (`bot_social.daily_cover_job`) присылает владельцу одну
будущую обложку сообщества ВК; владелец вручную загружает карточку в альбом и присылает
ссылку боту (`cover_link` → `calendar_themes.save_cover_link`). До изменения
`bot_social._send_cover` рисовал обложку через `cards.post_card(..., size=(1200, 900))`:
старый «книжный» стиль с заголовком-слотом («Обед, зима») и сезонной сценой справа; тип
блюда не был главным, а размер не совпадал со стандартом обложки ВК 1200×630.

Владелец утвердил новый визуальный стиль по Pillow-прототипам
`improved/01_maslenitsa_bliny.png` и `improved/02_rozhestvo_sochivo.png`: тёплый кремовый
фон с бумажным зерном, мягкие тени, многослойные иллюстрации с бликами и полутенями,
бейдж «РЕЦЕПТ ДНЯ», крупный тип блюда, период под ним, подвал
«Кухонный помощник · menu.ymayaka.ru», размер 1200×630. Карточка показывает группу
«период × тип блюда», без конкретного рецепта, порций и КБЖУ. Дополнительно нужно было
добавить 5 старорусских праздников в очередь `/covers`: Рождество 07.01 (сочиво),
Крещение 19.01 (кутья), Троица (Пасха + 49 дней, зелёные щи), Иван Купала 07.07
(ягодный пирог), Покров 14.10 (осенний пирог).

Ограничения: только Pillow, без numpy и новых зависимостей, без нейросетей и внешних API;
ручной процесс загрузки и `vk:covers` не меняются; старые карточки
(`cards.post_card`/`make_card`), промо, Telegram, 7 новогодних карточек и старые тесты
должны продолжать работать.

## Решение

1. Новый модуль `cover_art.py` с функцией
   `group_card(type_title, period, *, style="default", period_code="", variant="",
   size=(1200, 630), badge="РЕЦЕПТ ДНЯ") -> bytes` (PNG). Рендер идёт в 2× (2400×1260) и
   уменьшается `Image.LANCZOS` до 1200×630.
2. Композиция: слева бейдж, крупный тип блюда (`_fit_title`, кегль 112→42, до 2 строк,
   проверка ширины каждой строки), акцентная черта, период и подвал; справа скруглённая
   плитка с градиентом (`TILE_GRADIENTS`), свечением, орнаментом периода (`_pattern_*`;
   для Масленицы и Рождества — авторские `_decor_maslenitsa`/`_decor_rozhestvo`) и
   героем по коду `cards.dish_code` (`_HEROES`, fallback «горячее»). Полупрозрачные слои
   рисуются на отдельных RGBA-слоях и композитятся; зерно детерминировано
   (`random.Random(7).randbytes` → `ImageChops.add`), без numpy.
3. В `calendar_themes.py` добавлены `TYPE_LABELS` (12 подписей типов), `PERIOD_TITLES`
   (12 периодов), 5 новых `HOLIDAYS` по одной карточке (`holiday_rozhestvo`,
   `holiday_kreschenie`, `holiday_troitsa` с `start_days=49/end_days=49`,
   `holiday_kupala`, `holiday_pokrov`) и `cover_group(slot) -> {type, period,
   period_code, style, variant}`. `progress().total` стал 234 (229 старых + 5 новых).
4. В `cards.py` добавлены 5 палитр (`rozhestvo`, `kreschenie`, `troitsa`, `kupala`,
   `pokrov`) с уникальными `circle`, правила `_DISH_RULES` и сцены `_dish` для новых
   ярлыков; `social.HOLIDAY_BRIEFS` дополнен 5 ярлыками.
5. `bot_social._send_cover` вызывает `calendar_themes.cover_group(slot)` и
   `cover_art.group_card(spec["type"], spec["period"], style=spec["style"],
   period_code=spec["period_code"], variant=spec["variant"])`; старый `cards.post_card`
   из `_send_cover` убран. Ручной процесс (`pending`, `save_cover_link`, `vk:covers`)
   не изменён.

## Последствия

- Плюсы: `/covers` отдаёт карточки 1200×630 в утверждённом стиле; тип блюда и период
  читаются сразу; все 5 старорусских праздников автоматически попадают в очередь и
  прогресс; рендер детерминирован, без сети и новых зависимостей; старые карточки
  постов/рецептов/промо не затронуты.
- Минусы/ограничения: рендер 2× с размытиями занимает ~0,7–1 с на карточку (одна в день
  по расписанию); контрактный тест делает ~65 рендеров (~45 с); неизвестный тип
  получает героя «горячее»; орнамент месяца использует сезонный паттерн.
- Обратная совместимость: `cards.post_card`/`make_card` без изменений поведения;
  `vk:covers`, `parse_photo_link`, `save_cover_link` и ручная загрузка не меняются;
  старые 7 праздничных окон и 229 целей сохраняются. Откат — revert коммита.
- Запрещено: подключать нейросети/внешние API и numpy для обложек `/covers`; менять
  `cards.post_card`/`make_card` по умолчанию; сбрасывать `vk:covers`; возвращать
  `cards.post_card` в `_send_cover`.

## Ссылки

- Код: `cover_art.py` (`group_card`, `_fit_title`, `_HEROES`, `_decor_maslenitsa`,
  `_decor_rozhestvo`), `calendar_themes.py` (`TYPE_LABELS`, `PERIOD_TITLES`, `HOLIDAYS`,
  `cover_group`), `cards.py` (`PALETTES`, `_DISH_RULES`, `_dish`), `social.py`
  (`HOLIDAY_BRIEFS`), `bot_social.py` (`_send_cover`).
- Тесты: `tests/test_recipe_card_groups.py` (89 проверок: контракт `group_card`,
  все 12 праздников + 4 сезона + 12 месяцев, разные правые плитки при одинаковом тексте,
  fallback на «горячее», многоточие `_fit_title` при усечении и для длинного слова без
  пробелов, 5 праздников,
  `cover_group`, палитры, `_send_cover`, `gap_clear`), `tests/test_calendar_themes.py`,
  `tests/test_cards_style.py`, `tests/test_cover_variants.py`, `tests/test_promo_cards.py`.
- Связанные: `docs/designs/vk-recipe-day-card-groups.md`, ADR-022, ADR-023.
