"""
Inline-клавиатуры для анкеты бота.
"""
from aiogram.types import InlineKeyboardMarkup, InlineKeyboardButton, ReplyKeyboardMarkup, KeyboardButton
from aiogram.utils.keyboard import InlineKeyboardBuilder

import config
from cuisines import CUISINE_LABELS, MACRO_GOAL_KEY

# Текст кнопок нижнего меню (reply-keyboard).
BTN_CREATE = "🍳 Создать"
BTN_READY = "🗂 Готовые меню"
BTN_PROFILE = "👤 Профиль"
# Версия нижнего меню: если у человека в чате старая (или клавиатура пропала) — бот пришлёт новую один раз
KB_VERSION = 3

# Тексты кнопок ПРОШЛЫХ версий: у людей, у которых старая клавиатура ещё висит в чате,
# нажатие должно работать, а клавиатура — обновиться на новую.
LEGACY_BTN_COOK = "🍳 Готовить"
LEGACY_BTN_FAVORITES = "⭐ Избранное"
LEGACY_BTN_DAY_MENU = "📅 Меню дня"
LEGACY_BTN_WEEK_MENU = "📆 План питания"
LEGACY_BTN_MENU = "📋 Показать меню"
LEGACY_BTN_HELP = "❓ Справка"


def main_reply_kb() -> ReplyKeyboardMarkup:
    """
    Меню внизу экрана: одна строка из трёх кнопок. Постоянное: на компьютере свёрнутое меню легко потерять.
    """
    return ReplyKeyboardMarkup(
        keyboard=[[
            KeyboardButton(text=BTN_CREATE),
            KeyboardButton(text=BTN_READY),
            KeyboardButton(text=BTN_PROFILE),
        ]],
        resize_keyboard=True,
        is_persistent=True,
        input_field_placeholder="Нажмите «Создать» или напишите, что хотите приготовить",
    )


# Короткие подписи кнопок главного меню (по 2 в ряд, чтобы на телефоне не обрезались).
# Полные названия — в cuisines.CUISINE_LABELS (сводка анкеты, промпт, сайт).
CUISINE_BUTTONS = {
    "classic": "🍲 Классическая",
    "balanced": "⚖️ Сбалансированная",
    "athlete_endurance": "🏃 Спорт: кардио",
    "mass_gain": "💪 Спорт: сила",
    MACRO_GOAL_KEY: "🎯 По КБЖУ",
    "snack": "🥜 Сытный перекус",
    "ayurveda": "🍛 Аюрведа",
}


def cuisine_kb(with_extras: bool = True, last_title: str | None = None, fridge: bool = False, locked: tuple = ()) -> InlineKeyboardMarkup:
    """
    Главное меню («Создать») парами: классическая/сбалансированная, спорт кардио/сила, КБЖУ/перекус,
    аюрведа/избранное, меню на день/на N дней; внизу — «Последний рецепт», если он есть. Внутри анкет
    «на день»/«на N дней» extras не нужны (with_extras=False), иначе можно случайно прервать анкету.
    """
    b = InlineKeyboardBuilder()
    for key, text in CUISINE_BUTTONS.items():
        b.button(text=text, callback_data=f"cuisine:{key}")
    if not with_extras:
        b.adjust(2)
        return b.as_markup()
    if fridge:      # в одной строке с аюрведой: рецепт по фото продуктов
        b.button(text="📷 По фото продуктов", callback_data="fridge:start")
    b.button(text="⭐ Избранное", callback_data="favorites:open", style="primary")     # другой цвет: отдельный раздел и разделитель в меню
    b.button(text="📖 Книга рецептов", callback_data="book:open", style="primary")
    b.button(text=("💎 " if "daymenu" in locked else "📅 ") + "Меню на день", callback_data="daymenu:start")      # недоступное видно, 💎 и пояснение при нажатии
    b.button(text=("💎 " if "week" in locked else "📆 ") + f"Меню на {config.WEEK_MENU_DAYS} дня", callback_data="weekmenu:start")
    if last_title:
        short = last_title if len(last_title) <= 28 else last_title[:26] + "…"
        b.button(text=f"📖 Последний: {short}", callback_data="last:open")
    b.adjust(*((2, 2, 2, 2, 2, 2, 1) if fridge else (2, 2, 2, 1, 2, 2, 1)))
    return b.as_markup()


def help_hub_kb() -> InlineKeyboardMarkup:
    """Справка: разделы кнопками (в Telegram это «выпадающий список»), внизу — написать разработчику."""
    import helpdata
    b = InlineKeyboardBuilder()
    for key, title, _ in helpdata.SECTIONS:
        b.button(text=title, callback_data=f"help:s:{key}")
    b.adjust(2)
    b.row(InlineKeyboardButton(text="✉️ Написать разработчику", callback_data="help:fb"))
    b.row(InlineKeyboardButton(text="⬅️ Меню", callback_data="menu:open"))
    return b.as_markup()


def ready_hub_kb(has_day: bool, has_week: bool, week_days: int, has_last: bool = False) -> InlineKeyboardMarkup:
    """«Готовые меню»: собранные меню и план, а рядом всё, где лежат готовые рецепты."""
    b = InlineKeyboardBuilder()
    if has_last:
        b.button(text="🍳 Последний рецепт", callback_data="last:open")
    if has_day:
        b.button(text="📅 Меню на день", callback_data="ready:day")
    if has_week:
        b.button(text=f"📆 План на {week_days} дня", callback_data="ready:week")
    if not has_day:
        b.button(text="➕ Собрать меню на день", callback_data="daymenu:start")
    if not has_week:
        b.button(text=f"➕ Собрать план на {week_days} дня", callback_data="weekmenu:start")
    b.button(text="⭐ Избранное", callback_data="favorites:open", style="primary")
    b.button(text="📖 Книга рецептов", callback_data="book:open", style="primary")
    b.adjust(*([1] * (int(has_last) + 2)), 2)
    return b.as_markup()


def skip_kb(step: str, last: str = "", label: str = "Как в прошлый раз") -> InlineKeyboardMarkup:
    """Кнопка «пропустить» для шагов со свободным вводом текста; last — что вводили в прошлый раз."""
    b = InlineKeyboardBuilder()
    if last:
        short = last if len(last) <= 28 else last[:27] + "…"
        b.button(text=f"↩️ {label}: {short}", callback_data=f"reuse:{step}")
    b.button(text="➡️ Пропустить", callback_data=f"skip:{step}")
    b.adjust(1)
    return b.as_markup()


def time_kb() -> InlineKeyboardMarkup:
    b = InlineKeyboardBuilder()
    options = ["15 мин", "30 мин", "45 мин", "60 мин", "Не важно"]
    for opt in options:
        b.button(text=opt, callback_data=f"time:{opt}")
    b.adjust(2, 2, 1)
    return b.as_markup()


def servings_kb() -> InlineKeyboardMarkup:
    b = InlineKeyboardBuilder()
    for n in range(1, 7):
        b.button(text=str(n), callback_data=f"servings:{n}")
    b.adjust(3, 3)
    return b.as_markup()


def appliance_kb(selected: set[str] | None = None) -> InlineKeyboardMarkup:
    """
    Мультивыбор режима приготовления. Отмеченные варианты помечаются ✅.
    selected — множество уже выбранных ключей.
    """
    selected = selected or set()
    options = {
        "airfryer": "Аэрогриль",
        "multicooker": "Мультиварка",
        "oven": "Духовка",
        "stove": "Плита",
    }
    b = InlineKeyboardBuilder()
    for key, label in options.items():
        mark = "✅ " if key in selected else ""
        b.button(text=f"{mark}{label}", callback_data=f"appliance:{key}")
    b.button(text="Готово ➡️", callback_data="appliance:done")
    b.adjust(2, 2, 1)
    return b.as_markup()


MEAL_LABELS = {
    "breakfast": "🍳 Завтрак",
    "brunch": "🥐 Бранч",
    "snack": "🍎 Перекус 1",
    "lunch": "🍲 Обед",
    "snack2": "🥜 Перекус 2",
    "dinner": "🍽 Ужин",
}
SNACK_MEALS = ("snack", "snack2")


def sort_meals(keys) -> list[str]:
    """Приёмы пищи в порядке дня (завтрак → … → ужин), без повторов и неизвестных ключей."""
    order = list(MEAL_LABELS)
    return sorted({k for k in keys if k in MEAL_LABELS}, key=order.index)

# Ориентировочная доля от общей дневной цели по КБЖУ (нормализуется под фактически
# выбранный набор приёмов пищи в day_menu.py).
MEAL_KCAL_SHARE = {
    "breakfast": 0.25,
    "brunch": 0.30,
    "lunch": 0.35,
    "snack": 0.15,
    "snack2": 0.15,
    "dinner": 0.30,
}


def day_menu_missing_kb() -> InlineKeyboardMarkup:
    """Показывается, если у пользователя ещё нет собранного меню на день."""
    b = InlineKeyboardBuilder()
    b.button(text="📅 Собрать меню на день", callback_data="daymenu:start")
    return b.as_markup()


def week_menu_missing_kb() -> InlineKeyboardMarkup:
    """Показывается, если у пользователя ещё нет плана питания на несколько дней."""
    b = InlineKeyboardBuilder()
    b.button(text=f"📆 Собрать план на {config.WEEK_MENU_DAYS} дня", callback_data="weekmenu:start")
    return b.as_markup()


def meals_kb(selected: set[str] | None = None) -> InlineKeyboardMarkup:
    """Мультивыбор приёмов пищи для меню на день."""
    selected = selected or set()
    b = InlineKeyboardBuilder()
    for key, label in MEAL_LABELS.items():
        mark = "✅ " if key in selected else ""
        b.button(text=f"{mark}{label}", callback_data=f"daymeal:{key}")
    b.button(text="Готово ➡️", callback_data="daymeal:done")
    b.adjust(2, 2, 2, 1)
    return b.as_markup()


def confirm_kb(portion: str = "normal", only_available: bool = False, use_all: bool = False) -> InlineKeyboardMarkup:
    from cuisines import PORTION_LABELS
    b = InlineKeyboardBuilder()
    b.button(text=("☑" if only_available else "☐") + " Только из того, что есть", callback_data="confirm:opt:only")
    b.button(text=("☑" if use_all else "☐") + " Использовать всё из списка", callback_data="confirm:opt:all")
    b.button(text="🔍 Найти рецепт", callback_data="confirm:go")
    b.button(text=f"🍽 Размер порции: {PORTION_LABELS.get(portion, 'Обычная')} ▸", callback_data="portion:cycle")
    b.button(text="🔄 Начать заново", callback_data="confirm:restart")
    b.adjust(1)
    return b.as_markup()


def restart_kb() -> InlineKeyboardMarkup:
    b = InlineKeyboardBuilder()
    b.button(text="🍳 Подобрать ещё рецепт", callback_data="confirm:restart")
    return b.as_markup()


def recipe_result_kb(timers: list[tuple[int, int, int]] | None = None) -> InlineKeyboardMarkup:
    """
    Кнопки под готовым рецептом. Таймеры — внутри режима готовки по шагам (там же галочки шагов),
    продукты — в «Продукты и магазины» (там галочки, магазины, отправка списка и замена того, чего нет).
    """
    b = InlineKeyboardBuilder()
    b.button(text="👨‍🍳 Готовить по шагам", callback_data="ck:start")
    b.button(text="🛒 Продукты и магазины", callback_data="sl:o:r")
    b.button(text="⭐ В избранное", callback_data="fav:save")
    b.button(text="📄 PDF", callback_data="pdf:r")
    b.button(text="🍳 Подобрать ещё рецепт", callback_data="confirm:restart")
    b.adjust(2, 2, 1)
    return b.as_markup()


def favorites_list_kb(favorites: list[dict]) -> InlineKeyboardMarkup:
    b = InlineKeyboardBuilder()
    for fav in favorites:
        title = fav["title"]
        short = title if len(title) <= 40 else title[:37] + "..."
        b.button(text=f"🍽 {short}", callback_data=f"fav:view:{fav['id']}")
    b.button(text="🔎 Поиск по избранному", callback_data="favorites:search")
    b.button(text="⬅️ Назад", callback_data="favorites:back")
    b.adjust(1)
    return b.as_markup()


def favorite_view_kb(fav_id: str) -> InlineKeyboardMarkup:
    b = InlineKeyboardBuilder()
    b.button(text="👨‍🍳 Готовить по шагам", callback_data="ck:start")
    b.button(text="🛒 Продукты и магазины", callback_data=f"sl:o:f{fav_id}")
    b.button(text="🗑 Удалить из избранного", callback_data=f"fav:delete:{fav_id}")
    b.button(text="⬅️ К избранному", callback_data="favorites:open")
    b.adjust(2, 1, 1)
    return b.as_markup()


def shopping_btn_kb(ctx: str) -> InlineKeyboardMarkup:
    """Кнопка «Продукты и магазины» (ctx: r — рецепт, d — меню на день, w — корзина плана, wd<N> — докупить к дню N)."""
    b = InlineKeyboardBuilder()
    b.button(text="🛒 Продукты и магазины", callback_data=f"sl:o:{ctx}")
    b.adjust(1)
    return b.as_markup()


def store_pick_kb(ctx: str, enabled: list[str], current: str | None = None) -> InlineKeyboardMarkup:
    """
    Выбор ОДНОГО магазина для списка продуктов (каждый раз можно выбрать другой); текущий помечен ✅.
    Для ВкусВилла (ctx r / d / w) добавляется кнопка «Собрать корзину» — реальные цены и ссылка-корзина.
    """
    from stores.links import STORES
    b = InlineKeyboardBuilder()
    for key in enabled:
        if key in STORES:
            mark = "✅ " if key == current else ""
            b.button(text=f"{mark}{STORES[key][0]}", callback_data=f"shop:s:{ctx}:{key}")
    b.adjust(2)
    if current == "vkusvill" and ctx in ("r", "d", "w"):
        b.row(InlineKeyboardButton(text="🧺 Собрать корзину во ВкусВилле (цены)", callback_data=f"shop:cart:{ctx}"))
    if ctx in ("r", "d", "w"):
        b.row(InlineKeyboardButton(text="❌ Нет каких-то продуктов", callback_data=f"miss:open:{ctx}"))
    return b.as_markup()


def missing_pick_kb(ctx: str, terms: list[str], selected: set[int]) -> InlineKeyboardMarkup:
    """Выбор продуктов, которых нет в магазине: кнопка-переключатель на каждый продукт (по номеру — лимит callback_data 64 байта)."""
    b = InlineKeyboardBuilder()
    for i, term in enumerate(terms):
        mark = "❌" if i in selected else "▫️"
        b.button(text=f"{mark} {term[:40]}", callback_data=f"miss:t:{ctx}:{i}")
    b.adjust(2)
    n = len(selected)
    b.row(InlineKeyboardButton(text="✅ Заменить отмеченные" + (f" ({n})" if n else ""), callback_data=f"miss:go:{ctx}"))
    return b.as_markup()
