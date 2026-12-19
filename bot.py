"""
Кухонный бот-помощник для мамы 🍲
Анкета (кухня → продукты → исключения → время → порции → техника) →
поиск рецептов в интернете → анализ ИИ → готовый рецепт с продуктами и инструкцией.

Запуск: python bot.py
"""
import asyncio
import logging
from collections import OrderedDict

from aiogram import Bot, Dispatcher, F, Router
from aiogram.client.default import DefaultBotProperties
from aiogram.enums import ParseMode
from aiogram.exceptions import TelegramBadRequest, TelegramRetryAfter
from aiogram.filters import CommandStart, Command, CommandObject, StateFilter
from aiogram.fsm.context import FSMContext
from aiogram.fsm.storage.memory import MemoryStorage
from aiogram.utils.keyboard import InlineKeyboardBuilder
from aiogram.types import Message, CallbackQuery, BotCommand, ErrorEvent, BufferedInputFile, InlineKeyboardButton

import config
import keyboards as kb
import day_menu
import missing
import web_pdf
import timers as step_timers_mod
import week_menu
from cuisines import cuisine_label, MACRO_GOAL_KEY, PORTION_LABELS, PORTION_ORDER
from states import RecipeForm, FavoritesForm, DayMenuForm, WeekMenuForm
from search import search_recipes, format_results_for_prompt
from ai import generate_recipe
from shopping import (
    extract_shopping_terms, extract_dish_title, format_store_links, terms_from_recipe_text,
    amounts_from_recipe_text, merge_amounts,
)
from storage import (
    save_last_request, get_last_request, get_reminder_recipe, set_reminders_enabled, reminders_enabled,
    get_portion, set_portion, save_last_inputs, get_last_inputs, purge_old_inputs,
)
from reminders import setup_scheduler
from favorites import add_favorite, get_favorites, get_favorite, remove_favorite, search_favorites
from last_recipe import set_last_recipe, get_last_recipe
from stores import prefs as store_prefs
from stores import prefs as store_prefs
from stores.links import DEFAULT_STORES
from stores.basket import build_priced_basket
from tg_safety import SafeSendMiddleware, OneHeavyAtATime, FloodGuard, ChatSequential
import usage
import bot_profile
import helpdata
import profile_ctx
import plans
import bot_cook
import bot_shop
import bot_social
import bot_diary
import bot_promo
import bot_book
import digest
import cards
import book
import ui
import bot_vision
import bot_extras
import bot_kbju
import accounts

logging.basicConfig(level=logging.INFO)
logging.getLogger("httpx").setLevel(logging.WARNING)      # адреса запросов (в т.ч. с токеном бота) не пишем в журнал (аудит 15.11.2026)
logger = logging.getLogger(__name__)

APPLIANCE_LABELS = {
    "airfryer": "Аэрогриль",
    "multicooker": "Мультиварка",
    "oven": "Духовка",
    "stove": "Плита",
}

bot = Bot(token=config.BOT_TOKEN, default=DefaultBotProperties(parse_mode=ParseMode.MARKDOWN))
bot.session.middleware(SafeSendMiddleware())   # битая разметка ИИ, длинные тексты, «not modified»
from fsm_store import SqliteStorage
dp = Dispatcher(storage=SqliteStorage())     # анкеты переживают перезапуск (раньше MemoryStorage: выкладка обрывала всем начатое)
_flood = FloodGuard()
dp.message.outer_middleware(_flood)          # десятки нажатий в секунду от одного человека — игнорируем
dp.callback_query.outer_middleware(_flood)
dp.callback_query.outer_middleware(OneHeavyAtATime())
dp.callback_query.outer_middleware(ChatSequential())   # лёгкие кнопки одного чата — по очереди   # двойной тап по «Подобрать», корзине и т. п. не запускает вторую генерацию


@dp.errors()
async def on_error(event: ErrorEvent):
    """Любая непойманная ошибка в обработчике: пишем в лог и коротко сообщаем пользователю, а не молчим."""
    if isinstance(event.exception, TelegramRetryAfter):
        logger.warning("Telegram просит подождать %s с", event.exception.retry_after)
        return True        # ограничение частоты: сообщение «что-то пошло не так» тоже упрётся в него
    logger.exception("Ошибка при обработке обновления", exc_info=event.exception)
    upd = event.update
    chat_id = None
    try:
        if upd.callback_query:
            chat_id = upd.callback_query.message.chat.id if upd.callback_query.message else None
            await upd.callback_query.answer()
        elif upd.message:
            chat_id = upd.message.chat.id
        if chat_id:
            await bot.send_message(chat_id, "😔 Что-то пошло не так. Попробуйте ещё раз или нажмите /start.",
                                   parse_mode=None)
    except Exception:  # noqa: BLE001 — сообщить не удалось (например, бот заблокирован), лог уже есть
        pass
    return True


# ---------- Вспомогательное ----------

HELP_TEXT = helpdata.INTRO


async def answer_long(message: Message, text: str, reply_markup=None, **kwargs):
    """Отправляет длинный текст частями (лимит Telegram — 4096 символов), разметка — на последней."""
    limit = 3900
    parts, buf = [], ""
    for para in text.split("\n"):
        if len(buf) + len(para) + 1 > limit and buf:
            parts.append(buf)
            buf = ""
        buf += (("\n" if buf else "") + para)[:limit]
    if buf:
        parts.append(buf)
    for i, part in enumerate(parts):
        last = i == len(parts) - 1
        markup = reply_markup if last else None
        try:
            await message.answer(part, reply_markup=markup, **kwargs)
        except TelegramBadRequest:
            # Сломалась Markdown-разметка (например, «_» или «*» в названии товара) — шлём без неё
            await message.answer(part, reply_markup=markup, parse_mode=None, **kwargs)


# ---------- Кнопка «🛒 Продукты и магазины» ----------
# Список ссылок не показываем сразу (он длинный): под рецептом/меню/планом стоит кнопка → выбор магазина →
# короткий список ссылок только на этот магазин. Продукты берутся не из памяти, а из данных, которые
# переживают перезапуск: для рецепта — из текста сообщения, на которое ответили (с запасом в памяти — точные названия
# из служебной строки ИИ), для меню и плана — из сохранённых файлов.

_recipe_terms: "OrderedDict[tuple[int, int], list[str]]" = OrderedDict()


def remember_recipe_terms(chat_id: int, message_id: int, terms: list[str]) -> None:
    if terms:
        _recipe_terms[(chat_id, message_id)] = terms
        while len(_recipe_terms) > 300:
            _recipe_terms.popitem(last=False)


def resolve_shopping_terms(message: Message, ctx: str) -> list[str]:
    """ctx: r — рецепт (сообщение, на которое ответили), d — меню на день, w — корзина плана, wd<N> — докупить к дню N."""
    chat_id = message.chat.id
    if ctx == "r":
        # кнопка может стоять на самом сообщении с рецептом, а выбор магазина — ответом на него
        for src in (message.reply_to_message, message):
            if not src:
                continue
            terms = _recipe_terms.get((chat_id, src.message_id)) or terms_from_recipe_text(src.text or "")
            if terms:
                return terms
        return []
    if ctx == "d":
        return day_menu.get_shopping_terms(chat_id)
    if ctx == "w":
        info = week_menu.get_basket_info(chat_id)
        return list(info["inventory_initial"].keys()) if info else []
    if ctx.startswith("wd") and ctx[2:].isdigit():
        return week_menu.get_day_shopping_terms(chat_id, int(ctx[2:]))
    return []


async def edit_text_safe(message: Message, text: str, reply_markup=None, **kwargs):
    try:
        await message.edit_text(text, reply_markup=reply_markup, **kwargs)
    except TelegramBadRequest as e:
        if "message is not modified" in str(e):
            return
        await message.edit_text(text, reply_markup=reply_markup, parse_mode=None, **kwargs)


@dp.callback_query(F.data.startswith("shop:open:"))
async def shop_open(callback: CallbackQuery):
    ctx = callback.data.split(":", 2)[2]
    if not resolve_shopping_terms(callback.message, ctx):
        await callback.answer("Не нашёл список продуктов — откройте рецепт заново.", show_alert=True)
        return
    # Ответом на сообщение с рецептом: так по нему же восстановим продукты на следующем шаге
    await callback.message.reply(
        "🛒 В каком магазине искать продукты?",
        reply_markup=kb.store_pick_kb(ctx, store_prefs.get_enabled(callback.message.chat.id)),
    )
    await callback.answer()


@dp.callback_query(F.data.startswith("shop:s:"))
async def shop_store(callback: CallbackQuery):
    _, _, ctx, store = callback.data.split(":", 3)
    chat_id = callback.message.chat.id
    terms = resolve_shopping_terms(callback.message, ctx)
    if not terms:
        await callback.answer("Не нашёл список продуктов — откройте рецепт заново.", show_alert=True)
        return
    if store not in DEFAULT_STORES:
        await callback.answer("Неизвестный магазин", show_alert=True)
        return
    text = format_store_links(terms, store, resolve_shopping_amounts(callback.message, ctx))
    await edit_text_safe(
        callback.message, text, reply_markup=kb.store_pick_kb(ctx, store_prefs.get_enabled(chat_id), current=store),
        disable_web_page_preview=True,
    )
    await callback.answer()


def resolve_shopping_amounts(message: Message, ctx: str) -> dict[str, int]:
    """Количества продуктов (граммы, яйца — штуки) для сборки корзины: из рецепта, меню на день или корзины плана."""
    chat_id = message.chat.id
    if ctx == "r":
        for src in (message.reply_to_message, message):
            amounts = amounts_from_recipe_text(src.text or "") if src else {}
            if amounts:
                return amounts
        return {}
    if ctx == "d":
        return day_menu.get_shopping_amounts(chat_id)
    if ctx == "w":
        info = week_menu.get_basket_info(chat_id)
        return dict(info["inventory_initial"]) if info else {}
    if ctx.startswith("wd") and ctx[2:].isdigit():
        return week_menu.get_day_shopping_amounts(chat_id, int(ctx[2:]))
    return {}


@dp.callback_query(F.data.startswith("shop:cart:"))
async def shop_cart(callback: CallbackQuery):
    """Собирает корзину во ВкусВилле: подбирает товары и упаковки, считает цену, даёт ссылку «открыть корзину»."""
    ctx = callback.data.split(":", 2)[2]
    if not plans.has_feature(callback.message.chat.id, "cart"):
        await callback.answer(plans.locked_text("Корзина с ценами", callback.message.chat.id), show_alert=True)
        return
    amounts = resolve_shopping_amounts(callback.message, ctx)
    if not amounts:
        await callback.answer("В рецепте нет продуктов с количеством — собрать корзину не из чего.", show_alert=True)
        return
    await callback.answer()
    scope = {"r": "этот рецепт", "d": "весь день", "w": "весь план"}.get(ctx, "весь план")
    wait = await callback.message.answer("💰 Собираю корзину во ВкусВилле…")
    priced = await build_priced_basket(amounts, scope)
    if priced:
        await wait.delete()
        await answer_long(callback.message, priced, disable_web_page_preview=True)
    else:
        await wait.edit_text("ℹ️ ВкусВилл сейчас не ответил или ничего не нашёл — откройте список ссылок и ищи продукты вручную.")


async def ensure_reply_kb(message: Message) -> None:
    """Нижнее меню (Создать · Готовые меню · Профиль): если у человека старое или оно пропало — присылаем один раз."""
    key = f"kbv:{message.chat.id}"
    if (accounts.sess_get(key) or {}).get("v") == kb.KB_VERSION:
        return
    await message.answer("⌨️ Внизу кнопки «🍳 Создать», «🗂 Готовые меню» и «👤 Профиль».", reply_markup=kb.main_reply_kb(), parse_mode=None)
    _kb_sent(message.chat.id)


def _kb_sent(chat_id: int) -> None:
    accounts.sess_set(f"kbv:{chat_id}", {"v": kb.KB_VERSION})
    accounts.sess_mark_forever(f"kbv:{chat_id}")


def _last_value(chat_id: int, field: str) -> tuple[str, str]:
    """Что предложить кнопкой: для цели КБЖУ — цель из профиля (если включена), иначе прошлый ввод."""
    if field == "macro_goal":
        try:
            if accounts.consent_get(chat_id) and "macro" in accounts.goals_get(chat_id)["feats"]:
                text = accounts.goal_text(chat_id)
                if text:
                    return text, "Моя цель"
        except Exception:  # noqa: BLE001 — сбой базы не должен ломать анкету
            pass
    return get_last_inputs(chat_id).get(field, ""), "Как в прошлый раз"


def _skip(step: str, chat_id: int):
    """«Пропустить» и, если в прошлый раз что-то вводили в это поле, «↩️ Как в прошлый раз»."""
    field = step.split("_", 1)[1] if step[:3] in ("dm_", "wm_") else step
    value, label = _last_value(chat_id, field)
    return kb.skip_kb(step, value, label)


def _left_line(chat_id: int, kind: str) -> str:
    """Хвост экрана «Проверим запрос»: что исключено по профилю и счётчик, чтобы лимит не заканчивался внезапно."""
    out = ""
    try:
        g = accounts.goals_get(chat_id)
        if g["never"] and "never" in g["feats"] and accounts.consent_get(chat_id) and plans.has_feature(chat_id, "memory"):
            out += f"\n\n🚫 Всегда исключаю (из профиля): {g['never']}"
    except Exception:  # noqa: BLE001
        pass
    t = usage.left_text(chat_id, kind)
    g = plans.next_step(chat_id)
    return out + (f"\n\n🔢 {t}" if t else "") + (f"\n💡 {g['text']} Профиль → Настройки → Поддержать проект." if g and g["action"] != "login" else "")


def _input_hints(chat_id: int) -> str:
    hints = []
    if plans.feature_on(chat_id, "photo_recipe"):
        hints.append("📷 пришли фото холодильника — подберу рецепт из того, что видно")
    if plans.feature_on(chat_id, "voice"):
        hints.append("🎙 или скажите голосом, что хочется")
    return ("\n\n" + "\n".join(hints)) if hints else ""


def _kind_locked(chat_id: int, kind: str) -> bool:
    """В этом тарифе такого подбора нет совсем: кнопка видна, при нажатии пояснение."""
    lim = plans.limit(chat_id, kind)
    return bool(lim and lim[0] == 0)


async def show_main_menu(message: Message, state: FSMContext, intro: str = "Что готовим? Выберите тип питания:", event=None):
    """event — нажатая кнопка: если она под экраном бота, экран правится на месте, под рецептом приходит новое сообщение."""
    await state.clear()
    await ensure_reply_kb(message)
    last = get_last_recipe(message.chat.id)
    intro += _input_hints(message.chat.id) + _left_line(message.chat.id, "recipe")
    markup = kb.cuisine_kb(fridge=plans.feature_on(message.chat.id, "photo_recipe"), last_title=(last or {}).get("title") or ("Рецепт" if last else None),
                           locked=tuple(k for k in ("daymenu", "week") if _kind_locked(message.chat.id, k)))
    if event is not None:
        await ui.show(event, intro, markup, mode="auto", parse_mode=ParseMode.MARKDOWN)
    else:
        await message.answer(intro, reply_markup=markup)
    await state.set_state(RecipeForm.cuisine)


@dp.callback_query(F.data == "last:open")
async def last_open(callback: CallbackQuery, state: FSMContext):
    last = get_last_recipe(callback.message.chat.id)
    if not last:
        await callback.answer("Последний рецепт не найден — подберите новый.", show_alert=True)
        return
    await state.clear()
    await callback.answer()
    await callback.message.answer(last["text"], reply_markup=recipe_kb(last["text"], callback.message.chat.id))


async def show_ready_menus(message: Message, state: FSMContext):
    """
    Средняя кнопка нижнего меню: всё готовое в одном месте: последний рецепт, меню на день, план, избранное и книга.
    """
    await state.clear()
    await ensure_reply_kb(message)
    chat_id = message.chat.id
    has_day = day_menu.has_menu(chat_id)
    has_week = week_menu.has_plan(chat_id)
    title = ("🗂 Что открыть? Рецепты блюд лежат внутри меню и плана." if has_day or has_week
             else "🗂 Собранных меню пока нет. Рецепты можно открыть здесь или собрать меню:")
    await message.answer(title, reply_markup=kb.ready_hub_kb(has_day, has_week, config.WEEK_MENU_DAYS, bool(get_last_recipe(chat_id))))


# ---------- Старт ----------

@dp.message(CommandStart())
async def cmd_start(message: Message, state: FSMContext, command: CommandObject):
    await state.clear()
    if await bot_profile.handle_start_args(message, command.args):
        return
    # Reply-клавиатура и инлайн-клавиатура — разные типы reply_markup, за один вызов
    # можно прикрепить только один, поэтому нижнее меню отправляем отдельным сообщением.
    await message.answer(
        "Привет! 👋 Я кухонный помощник. Внизу — кнопки «🍳 Создать», «🗂 Готовые меню» и «👤 Профиль» "
        "(свернуть и открыть их — значок ⊞ справа от смайлика).",
        reply_markup=kb.main_reply_kb(),
    )
    _kb_sent(message.chat.id)
    await show_main_menu(message, state, "Для начала выберите тип питания:")


@dp.message(Command("menu"))
async def cmd_menu(message: Message, state: FSMContext):
    await show_main_menu(message, state)


@dp.message(Command("ready"))
async def cmd_ready(message: Message, state: FSMContext):
    await show_ready_menus(message, state)


@dp.message(Command("help"))
async def cmd_help(message: Message, state: FSMContext):
    await state.clear()
    await message.answer(HELP_TEXT, reply_markup=kb.help_hub_kb(), parse_mode=None)


@dp.message(Command("remind"))
async def cmd_remind(message: Message):
    """Включает/выключает ежедневное напоминание."""
    enabled = not reminders_enabled(message.chat.id)
    set_reminders_enabled(message.chat.id, enabled)
    if enabled:
        await message.answer("🔔 Напоминания включены: если вы не заходите несколько дней, пришлю идею блюда "
                             "по вашим прошлым параметрам, не больше двух раз подряд.\n"
                             "Выключить — снова /remind", parse_mode=None)
    else:
        await message.answer("🔕 Напоминания выключены. Включить снова — /remind", parse_mode=None)


@dp.message(Command("app"))
async def cmd_app(message: Message):
    if not config.WEB_APP_URL:
        await message.answer("Веб-версия пока не настроена (нужен WEB_APP_URL в .env).")
        return
    await message.answer(
        "🌐 Веб-версия работает отдельно от Telegram, регистрация не нужна:\n"
        f"{config.WEB_APP_URL}\n\nОткройте на телефоне и добавьте на главный экран."
    )


@dp.callback_query(F.data == "confirm:restart")
async def restart(callback: CallbackQuery, state: FSMContext):
    await show_main_menu(callback.message, state, "Начнём заново. Выберите тип питания:", event=callback)
    await callback.answer()


@dp.callback_query(F.data == "menu:open")
async def menu_open(callback: CallbackQuery, state: FSMContext):
    await show_main_menu(callback.message, state, event=callback)
    await callback.answer()


@dp.callback_query(F.data == "help:open")
async def help_open(callback: CallbackQuery):
    await ui.show(callback, HELP_TEXT, kb.help_hub_kb(), mode="auto")
    await callback.answer()


# ---------- Постоянное нижнее меню (reply-keyboard) ----------
# Зарегистрированы раньше остальных message-хэндлеров, чтобы иметь приоритет: даже если
# пользователь сейчас в середине анкеты, нажатие кнопки нижнего меню перехватывает управление.

@dp.message(F.text == kb.BTN_CREATE)
async def menu_btn_menu(message: Message, state: FSMContext):
    await show_main_menu(message, state)


@dp.message(F.text == kb.BTN_READY)
async def menu_btn_ready(message: Message, state: FSMContext):
    await show_ready_menus(message, state)


@dp.message(F.text == kb.BTN_PROFILE)
async def menu_btn_profile(message: Message, state: FSMContext):
    await bot_profile.show_profile(message, state)


# Кнопки старых версий: клавиатура могла остаться у пользователя в чате. Обрабатываем и
# заодно подставляем новую клавиатуру.
@dp.message(F.text.in_({kb.LEGACY_BTN_COOK, kb.LEGACY_BTN_FAVORITES, kb.LEGACY_BTN_DAY_MENU, kb.LEGACY_BTN_WEEK_MENU,
                         kb.LEGACY_BTN_MENU, kb.LEGACY_BTN_HELP}))
async def legacy_buttons(message: Message, state: FSMContext):
    await message.answer("Обновил нижнее меню ⌨️", reply_markup=kb.main_reply_kb())
    _kb_sent(message.chat.id)
    if message.text == kb.LEGACY_BTN_HELP:
        await state.clear()
        await message.answer(HELP_TEXT, reply_markup=kb.help_hub_kb(), parse_mode=None)
        return
    if message.text == kb.LEGACY_BTN_FAVORITES:
        await state.clear()
        await bot_book.show_favorites(message, 0, "fresh")
        return
    if message.text in (kb.LEGACY_BTN_DAY_MENU, kb.LEGACY_BTN_WEEK_MENU):
        await show_ready_menus(message, state)
        return
    await show_main_menu(message, state)


@dp.callback_query(F.data == "ready:day")
async def ready_day(callback: CallbackQuery):
    view = day_menu.build_summary_view(callback.message.chat.id)
    if not view:
        await callback.answer("Меню на день не найдено.", show_alert=True)
        return
    text, markup = view
    await callback.message.edit_text(text, reply_markup=markup)
    await callback.answer()


@dp.callback_query(F.data == "ready:week")
async def ready_week(callback: CallbackQuery):
    view = week_menu.build_status_view(callback.message.chat.id)
    if not view:
        await callback.answer("План не найден.", show_alert=True)
        return
    text, markup = view
    await callback.message.edit_text(text, reply_markup=markup)
    await callback.answer()


# ---------- Шаг 1: кухня ----------

@dp.callback_query(RecipeForm.cuisine, F.data.startswith("cuisine:"))
async def step_cuisine(callback: CallbackQuery, state: FSMContext):
    cuisine = callback.data.split(":", 1)[1]
    await state.update_data(cuisine=cuisine)
    await callback.message.edit_reply_markup()

    if cuisine == MACRO_GOAL_KEY:
        await callback.message.answer(
            "Укажите цель по КБЖУ на этот приём пищи, например:\n"
            "«500 ккал, белки 40 г» или «около 600 ккал, много белка, поменьше углеводов».\n"
            "Если без разницы — нажмите «Пропустить», подберу сбалансированный вариант.",
            reply_markup=_skip("macro_goal", callback.message.chat.id),
        )
        await state.set_state(RecipeForm.macro_goal)
    else:
        await ask_preferred(callback.message, state)
    await callback.answer()


# ---------- Шаг 1.5 (только ветка «Подобрать по КБЖУ»): цель по КБЖУ ----------

@dp.message(RecipeForm.macro_goal, F.text)
async def step_macro_goal_text(message: Message, state: FSMContext):
    await state.update_data(macro_goal=message.text.strip())
    await ask_preferred(message, state)


@dp.callback_query(RecipeForm.macro_goal, F.data == "skip:macro_goal")
async def step_macro_goal_skip(callback: CallbackQuery, state: FSMContext):
    await state.update_data(macro_goal="")
    await callback.message.edit_reply_markup()
    await ask_preferred(callback.message, state)
    await callback.answer()


async def ask_preferred(message: Message, state: FSMContext):
    data = await state.get_data()
    if data.get("preset_preferred"):        # продукты уже есть — с фото или из голосового
        await state.update_data(preset_preferred=False)
        await ask_excluded(message, state)
        return
    extra = ""
    if plans.feature_on(message.chat.id, "photo_recipe"):
        extra += "\n📷 Можно прислать фото холодильника — найду продукты на нём."
    if plans.feature_on(message.chat.id, "voice"):
        extra += "\n🎙 Можно ответить голосом."
    await message.answer(
        "Какие продукты хотите использовать (например: курица, рис, брокколи)? Можно сразу написать блюдо: «хочу плов» или «хочу борщ».\n"
        "Если без разницы — нажмите «Пропустить»." + extra,
        reply_markup=_skip("preferred", message.chat.id),
    )
    await state.set_state(RecipeForm.preferred)


async def start_recipe_with(message: Message, state: FSMContext, preferred: str,
                            only_available: bool = False, use_all: bool = False):
    """Анкета рецепта с уже известными продуктами (фото холодильника, голосовое вне анкеты)."""
    await state.clear()
    await state.update_data(preferred=preferred, preset_preferred=True,
                            only_available=only_available, use_all=use_all)
    await state.set_state(RecipeForm.cuisine)
    last = get_last_recipe(message.chat.id)
    await message.answer(f"🧺 Продукты: {preferred}\n\nВыберите тип питания:" + _left_line(message.chat.id, "recipe"),
                         reply_markup=kb.cuisine_kb(last_title=(last or {}).get("title") or ("Рецепт" if last else None)),
                         parse_mode=None)


async def set_preferred_from(message: Message, state: FSMContext, preferred: str,
                             only_available: bool = False, use_all: bool = False):
    await state.update_data(preferred=preferred, only_available=only_available, use_all=use_all)
    await message.answer(f"🧺 Продукты: {preferred}", parse_mode=None)
    await ask_excluded(message, state)


# ---------- Шаг 2: предпочитаемые продукты ----------

@dp.message(RecipeForm.preferred, F.text)
async def step_preferred_text(message: Message, state: FSMContext):
    await state.update_data(preferred=message.text.strip())
    await ask_excluded(message, state)


@dp.callback_query(RecipeForm.preferred, F.data == "skip:preferred")
async def step_preferred_skip(callback: CallbackQuery, state: FSMContext):
    await state.update_data(preferred="")
    await callback.message.edit_reply_markup()
    await ask_excluded(callback.message, state)
    await callback.answer()


async def ask_excluded(message: Message, state: FSMContext):
    await message.answer(
        "Какие продукты нужно исключить? (например, нелюбимые)\n"
        "Например: орехи, грибы, лук.\n"
        "Если исключать нечего — нажмите «Пропустить».",
        reply_markup=_skip("excluded", message.chat.id),
    )
    await state.set_state(RecipeForm.excluded)


# ---------- Шаг 3: исключения ----------

@dp.message(RecipeForm.excluded, F.text)
async def step_excluded_text(message: Message, state: FSMContext):
    await state.update_data(excluded=message.text.strip())
    await ask_time(message, state)


@dp.callback_query(RecipeForm.excluded, F.data == "skip:excluded")
async def step_excluded_skip(callback: CallbackQuery, state: FSMContext):
    await state.update_data(excluded="")
    await callback.message.edit_reply_markup()
    await ask_time(callback.message, state)
    await callback.answer()


async def ask_time(message: Message, state: FSMContext):
    await message.answer("Сколько времени есть на готовку?", reply_markup=kb.time_kb())
    await state.set_state(RecipeForm.time)


# ---------- Шаг 4: время ----------

@dp.callback_query(RecipeForm.time, F.data.startswith("time:"))
async def step_time(callback: CallbackQuery, state: FSMContext):
    time_value = callback.data.split(":", 1)[1]
    await state.update_data(time=time_value)
    await callback.message.edit_reply_markup()
    await callback.message.answer("На сколько порций готовим?", reply_markup=kb.servings_kb())
    await state.set_state(RecipeForm.servings)
    await callback.answer()


# ---------- Шаг 5: порции ----------

@dp.callback_query(RecipeForm.servings, F.data.startswith("servings:"))
async def step_servings(callback: CallbackQuery, state: FSMContext):
    servings = int(callback.data.split(":", 1)[1])
    await state.update_data(servings=servings, appliance=[])
    await callback.message.edit_reply_markup()
    await callback.message.answer(
        "В чём будем готовить? Можно выбрать несколько вариантов.",
        reply_markup=kb.appliance_kb(set()),
    )
    await state.set_state(RecipeForm.appliance)
    await callback.answer()


# ---------- Шаг 6: техника (мультивыбор) ----------

@dp.callback_query(RecipeForm.appliance, F.data.startswith("appliance:"))
async def step_appliance(callback: CallbackQuery, state: FSMContext):
    value = callback.data.split(":", 1)[1]
    data = await state.get_data()
    selected = set(data.get("appliance", []))

    if value == "done":
        if not selected:
            await callback.answer("Выберите хотя бы один вариант!", show_alert=True)
            return
        labels = [APPLIANCE_LABELS[k] for k in selected]
        await state.update_data(appliance_labels=labels)
        await callback.message.edit_reply_markup()
        await show_summary(callback.message, state)
        await callback.answer()
        return

    if value in selected:
        selected.remove(value)
    else:
        selected.add(value)
    await state.update_data(appliance=list(selected))
    await callback.message.edit_reply_markup(reply_markup=kb.appliance_kb(selected))
    await callback.answer()


# ---------- Подтверждение ----------

def _flags_line(data: dict) -> str:
    return (f"Только из того, что есть: {'да' if data.get('only_available') else 'нет'}\n"
            f"Использовать всё из списка: {'да' if data.get('use_all') else 'нет'}\n")


def _recipe_summary_text(data: dict, portion: str) -> str:
    macro_goal = data.get("macro_goal")
    return (
        "📋 Проверим запрос:\n\n"
        f"Тип питания: {cuisine_label(data.get('cuisine'))}\n"
        + (f"Цель по КБЖУ: {macro_goal}\n" if macro_goal else "")
        + f"Предпочитаемые продукты: {data.get('preferred') or '—'}\n"
        f"Исключить: {data.get('excluded') or '—'}\n"
        f"Время: {data.get('time')}\n"
        f"Порций: {data.get('servings')}\n"
        f"Размер порции: {PORTION_LABELS[data.get('portion') or portion]}\n"
        f"Техника: {', '.join(data.get('appliance_labels', []))}\n"
        + _flags_line(data)
    )


async def show_summary(message: Message, state: FSMContext):
    data = await state.get_data()
    save_last_inputs(message.chat.id, data)
    portion = data.get('portion') or get_portion(message.chat.id)
    text = _recipe_summary_text(data, portion) + _left_line(message.chat.id, "recipe")
    await message.answer(text, reply_markup=kb.confirm_kb(portion, data.get('only_available'), data.get('use_all')))
    await state.set_state(RecipeForm.confirm)


@dp.callback_query(RecipeForm.confirm, F.data == "confirm:go")
async def step_confirm_go(callback: CallbackQuery, state: FSMContext):
    spent, why = usage.bot_try_spend(callback.message.chat.id, "recipe")
    if not await bot_profile.spend_gate(callback, spent, why, "recipe"):
        return
    await callback.answer()  # отвечаем Telegram сразу, не дожидаясь долгого поиска+ИИ
    await callback.message.edit_reply_markup()
    data = await state.get_data()
    data = {**data, 'portion': data.get('portion') or get_portion(callback.message.chat.id)}
    hit = book.find(callback.message.chat.id, data)
    status_msg = await callback.message.answer("🔎 Подбираю рецепт…")

    try:
        if hit:
            recipe_text, shopping_terms = hit["text"], hit["terms"]
        else:
            data = {**data, "avoid_titles": book.recent_titles(callback.message.chat.id)}
            search_query, results = await search_recipes(data)
            await status_msg.edit_text(
                f"🔎 Искал по запросу: «{search_query}»\n🤖 Анализирую и подбираю рецепт..."
            )

            results_text = format_results_for_prompt(results)
            recipe_text = await generate_recipe(data, search_query, results_text)
            recipe_text, shopping_terms = extract_shopping_terms(recipe_text)

        if not recipe_text.strip():
            await status_msg.edit_text(
                "😔 Не получилось составить рецепт под эти параметры (возможно, слишком "
                "противоречивые условия, например цель по КБЖУ). Попробуйте изменить запрос "
                "и повторить.",
                reply_markup=kb.restart_kb(),
            )
            return

        dish_title = extract_dish_title(recipe_text)
        if not hit:
            new_id = book.add(data, dish_title, recipe_text, shopping_terms)       # новый рецепт пополняет книгу
            if new_id:
                book.mark_seen(callback.message.chat.id, new_id)      # сам себе из книги он не выпадет
        save_last_request(callback.message.chat.id, data, dish_title)

        set_last_recipe(callback.message.chat.id, dish_title, recipe_text, data.get("cuisine"))
    except Exception as e:
        usage.unlog(spent)
        logger.exception("Ошибка при подборе рецепта")
        await status_msg.edit_text(
            f"😔 Что-то пошло не так при подборе рецепта.\n\n"
            "Попробуйте ещё раз.",
            reply_markup=kb.restart_kb(),
        )
        return

    await status_msg.delete()
    try:        # фирменная карточка рецепта (рисуется сразу, ИИ не нужен)
        await callback.message.answer_photo(BufferedInputFile(await asyncio.to_thread(cards.make_card, dish_title, recipe_text), "recipe.png"))
    except Exception:  # noqa: BLE001 — картинка не обязательна
        logger.exception("Карточка рецепта не отправилась")
    # Рецепт и кнопки («Найти продукты в магазине», «В избранное», «Ещё рецепт») — одним сообщением
    sent = await callback.message.answer(recipe_text + support_line(callback.message.chat.id),
                                         reply_markup=recipe_kb(recipe_text, callback.message.chat.id))
    remember_recipe_terms(callback.message.chat.id, sent.message_id, shopping_terms)




@dp.message.outer_middleware()
async def _seen_message(handler, event, data):
    try:
        usage.touch(event.chat.id)
        profile_ctx.set_user(event.chat.id)     # «никогда не использовать» из профиля — во все генерации этого обновления
    except Exception:  # noqa: BLE001 — учёт не должен мешать ответу
        logger.exception("usage.touch")
    return await handler(event, data)


dp.message.outer_middleware(bot_vision.voice_middleware)    # после учёта: голосовое → текст до фильтров


@dp.message.outer_middleware()
async def _command_leaves_form(handler, event, data):
    """Команда (/profile, /menu…) посреди анкеты — это команда, а не ответ на шаг: выходим из анкеты до фильтров
    (аудит 15.11.2026: «/profile» на шаге «что исключить» записывался как исключённый продукт)."""
    text = getattr(event, "text", None) or ""
    if text.startswith("/") and data.get("raw_state") is not None and data.get("state") is not None:
        await data["state"].clear()
        data["raw_state"] = None
    elif data.get("raw_state") is not None and len(text) > FORM_TEXT_MAX:
        # ответ на шаг анкеты уходит в запрос к ИИ: длинная простыня — лишние деньги и простор для подсказок-ловушек (аудит 15.11.2026)
        event = event.model_copy(update={"text": text[:FORM_TEXT_MAX]})
    return await handler(event, data)


FORM_TEXT_MAX = 500


@dp.callback_query.outer_middleware()
async def _seen_callback(handler, event, data):
    try:
        if event.message:
            usage.touch(event.message.chat.id)
            profile_ctx.set_user(event.message.chat.id)
    except Exception:  # noqa: BLE001
        logger.exception("usage.touch")
    return await handler(event, data)


# ---------- PDF: читать без интернета ----------
# PDF приходит в чат файлом: Telegram скачивает его на телефон/компьютер, и рецепт, меню или план открываются без сети
# (сами кнопки бота без интернета не работают — вся история и файлы остаются).

def _pdf_items(chat_id: int, ctx: str, message: Message) -> tuple[list[dict], str]:
    if ctx == "r":
        src = _recipe_source(message) or message
        text = src.text or ""
        title = extract_dish_title(text) or "Рецепт"
        return [{"title": title, "text": text}], title
    if ctx == "d":
        entry = day_menu._load_menu(chat_id)
        if not entry:
            return [], ""
        items = [{"title": f"{kb.MEAL_LABELS.get(k, k)}: {entry['meals'][k].get('title', '')}", "text": entry["meals"][k].get("text", "")}
                 for k in entry["order"] if entry["meals"].get(k, {}).get("ok")]
        terms = entry.get("shopping_terms") or []
        if terms:
            items.append({"title": "Список покупок", "text": "\n".join(f"- {t}" for t in terms)})
        return items, "Меню на день"
    state = week_menu._load(chat_id)
    if not state:
        return [], ""
    items = []
    if state.get("basket_text"):
        items.append({"title": "Корзина и хранение продуктов", "text": state["basket_text"]})
    for d in sorted(state.get("days", {}), key=int):
        day = state["days"][d]
        for k in day.get("order", []):
            ml = day["meals"].get(k) or {}
            items.append({"title": f"День {d} · {kb.MEAL_LABELS.get(k, k)}: {ml.get('title', '')}", "text": ml.get("text", "")})
    return items, "План питания"


@dp.callback_query(F.data.startswith("pdf:"))
async def send_pdf(callback: CallbackQuery):
    ctx = callback.data.split(":", 1)[1]
    chat_id = callback.message.chat.id
    if not plans.has_feature(chat_id, "pdf"):
        await callback.answer(plans.locked_text("PDF", chat_id), show_alert=True)
        return
    items, title = _pdf_items(chat_id, ctx, callback.message) if ctx in ("r", "d", "w") else ([], "")
    items = [i for i in items if i.get("text", "").strip()]
    if not items:
        await callback.answer("Нечего скачивать — откройте рецепт или меню заново.", show_alert=True)
        return
    usage.event("pdf", chat_id)
    await callback.answer("Готовлю PDF…")
    try:
        data = await asyncio.to_thread(web_pdf.build_pdf, items, config.WEB_APP_URL, title)
    except web_pdf.PdfUnavailable as e:
        await callback.message.answer(f"PDF сейчас недоступен: {e}", parse_mode=None)
        return
    name = "".join(ch for ch in title if ch.isalnum() or ch in " -_")[:60].strip() or "recipe"
    await callback.message.answer_document(BufferedInputFile(data, filename=f"{name}.pdf"),
                                           caption="📄 Сохраните файл — откроется без интернета.", parse_mode=None)


# ---------- Таймеры шагов рецепта ----------
# Под рецептом — кнопки «⏱ Шаг 2: 5–6 мин». Нажал → бот напишет, когда пора (для «5–6 мин» — на 5-й минуте «можно снимать»,
# и ещё раз, когда пройдёт максимум). Таймеры живут в памяти бота: при перезапуске бота сбрасываются.

_timer_sleep = asyncio.sleep           # подменяется в тестах
_active_timers: dict[int, set] = {}
MAX_TIMERS_PER_CHAT = 8


def support_line(chat_id) -> str:
    """Ненавязчивая строка внизу рецепта: только бесплатным и не чаще раза в 4 подбора."""
    try:
        if not plans.can_upsell(chat_id) or plans.plan_of(chat_id) != "free":
            return ""
        if usage.used(chat_id, "recipe", 1) % 4:
            return ""
        rub = min([o["rub"] for o in plans.offers() if o["rub"]] or [99])
        return (f"\n\n💛 Нравится готовить с помощником? Поддержите проект (от {rub} ₽/мес) — откроем "
                "«Мою полку», PDF, корзину ВкусВилла и больше подборов.")
    except Exception:  # noqa: BLE001 — подсказка не должна мешать рецепту
        return ""


def recipe_kb(recipe_text: str, chat_id: int | None = None):
    markup = kb.recipe_result_kb(step_timers_mod.step_timers(recipe_text))
    if chat_id is not None and not plans.has_feature(chat_id, "pdf"):        # PDF виден, но с 💛: при нажатии пояснение
        for row in markup.inline_keyboard:
            for btn in row:
                if btn.callback_data == "pdf:r":
                    btn.text = "💛 PDF"
    bot_extras.add_portions(markup, recipe_text)
    bot_extras.add_share(markup)
    bot_extras.add_combo(markup)
    if chat_id is not None and plans.diary_on(chat_id):          # «Съел порцию»: только у тех, кто включил дневник
        markup.inline_keyboard.append([InlineKeyboardButton(text="🍽 Записать в дневник", callback_data="dy:eat")])
    # «Подобрать ещё» — завершающее действие, всегда последней строкой
    rows = markup.inline_keyboard
    more = [r for r in rows if any((b.text or "").startswith("🍳 Подобрать ещё") for b in r)]
    if more:
        rows[:] = [r for r in rows if r not in more] + more        # тот же список: модели клавиатуры не переприсваиваем
    return markup


bot_book.recipe_kb = recipe_kb


async def _run_timer(message: Message, step: int, mn: int, mx: int):
    fm = step_timers_mod.fmt_min
    try:
        await _timer_sleep(mn * 60)
        if mx > mn:
            await message.answer(f"⏰ Шаг {step}: прошло {fm(mn)} — можно снимать (в рецепте до {fm(mx)}).", parse_mode=None)
            await _timer_sleep((mx - mn) * 60)
            await message.answer(f"⏰ Шаг {step}: время вышло ({fm(mx)}).", parse_mode=None)
        else:
            await message.answer(f"⏰ Шаг {step}: время вышло ({fm(mn)})!", parse_mode=None)
    except asyncio.CancelledError:
        raise
    except Exception:  # noqa: BLE001 — не удалось написать (бот заблокирован и т.п.)
        logger.warning("Не удалось отправить сигнал таймера", exc_info=True)


@dp.callback_query(F.data.startswith("tmr:"))
async def timer_start(callback: CallbackQuery):
    try:
        _, mn, mx, step = callback.data.split(":")
        mn, mx, step = int(mn), int(mx), int(step)
    except ValueError:
        await callback.answer("Не удалось запустить таймер", show_alert=True)
        return
    chat_id = callback.message.chat.id
    active = _active_timers.setdefault(chat_id, set())
    if len(active) >= MAX_TIMERS_PER_CHAT:
        await callback.answer("Уже запущено много таймеров — дождитесь сигнала.", show_alert=True)
        return
    fm = step_timers_mod.fmt_min
    task = asyncio.create_task(_run_timer(callback.message, step, mn, mx))
    active.add(task)
    task.add_done_callback(active.discard)
    note = f"сигнал через {fm(mn)}" + (f", потом ещё раз через {fm(mx - mn)} (максимум {fm(mx)})" if mx > mn else "")
    await callback.answer(f"⏱ Таймер запущен: {note}", show_alert=True)


# ---------- Напоминание: кнопки в рассылке ----------

@dp.callback_query(F.data == "reminder:ok")
async def reminder_ok(callback: CallbackQuery):
    """«Приготовить» в напоминании — под рецептом появляются обычные кнопки: продукты, избранное, ещё рецепт."""
    await callback.message.edit_reply_markup(reply_markup=kb.recipe_result_kb())
    await callback.answer("Ниже продукты и избранное")


@dp.callback_query(F.data == "portion:cycle")
async def portion_cycle(callback: CallbackQuery, state: FSMContext):
    """Переключает размер порции (поменьше → обычная → побольше) прямо на экране проверки запроса; запоминается."""
    chat_id = callback.message.chat.id
    data = await state.get_data()
    cur = data.get("portion") or get_portion(chat_id)
    nxt = PORTION_ORDER[(PORTION_ORDER.index(cur) + 1) % len(PORTION_ORDER)] if cur in PORTION_ORDER else "normal"
    set_portion(chat_id, nxt)
    await state.update_data(portion=nxt)
    text = callback.message.text or ""
    lines = [(f"Размер порции: {PORTION_LABELS[nxt]}" if ln.startswith("Размер порции:") else ln) for ln in text.split("\n")]
    await callback.message.edit_text("\n".join(lines), reply_markup=kb.confirm_kb(nxt, data.get("only_available"), data.get("use_all")), parse_mode=None)
    await callback.answer(f"Размер порции: {PORTION_LABELS[nxt]}")


@dp.callback_query(F.data == "reminder:cook")
async def reminder_cook(callback: CallbackQuery, state: FSMContext):
    """«Готовить» в напоминании: присылаем полный рецепт предложенного блюда (он сохранён при рассылке)."""
    chat_id = callback.message.chat.id
    saved = get_reminder_recipe(chat_id)
    if not saved or not saved.get("text"):
        await callback.answer("Этот рецепт уже недоступен — подберём новый", show_alert=True)
        await show_main_menu(callback.message, state)
        return
    await callback.answer()
    await callback.message.edit_reply_markup()
    text = saved["text"]
    set_last_recipe(chat_id, extract_dish_title(text), text, (get_last_request(chat_id) or {}).get("cuisine"))
    sent = await callback.message.answer(text, reply_markup=recipe_kb(text, callback.message.chat.id))
    remember_recipe_terms(chat_id, sent.message_id, saved.get("terms") or [])


@dp.callback_query(F.data == "reminder:next")
async def reminder_next(callback: CallbackQuery, state: FSMContext):
    """Нажатие кнопки «Найти другое» — открываем меню выбора параметров."""
    await callback.answer()
    await show_main_menu(callback.message, state, "Подобрать другой рецепт — выберите параметры:")


@dp.callback_query(F.data == "reminder:off")
async def reminder_off(callback: CallbackQuery):
    set_reminders_enabled(callback.message.chat.id, False)
    await callback.message.edit_reply_markup()
    await callback.answer("Напоминания выключены")
    await callback.message.answer("🔕 Ежедневные напоминания выключены.\nВключить снова — команда /remind",
                                  parse_mode=None)


# ---------- «❌ Нет каких-то продуктов» ----------
# Пользователь отмечает продукты, которых нет в магазине (или пишет названия ответом) → ИИ заменяет их
# аналогами или переделывает рецепт / меню на день / план. Выбор хранится в памяти (при перезапуске бота начнётся заново).

_missing_pick: "OrderedDict[tuple[int, int], dict]" = OrderedDict()


def _missing_state(chat_id: int, picker_id: int, ctx: str) -> dict:
    key = (chat_id, picker_id)
    st = _missing_pick.get(key)
    if st is None:
        st = _missing_pick[key] = {"ctx": ctx, "sel": set(), "extra": []}
        while len(_missing_pick) > 200:
            _missing_pick.popitem(last=False)
    return st


def _recipe_source(message: Message) -> Message | None:
    """Сообщение с текстом рецепта: само сообщение с кнопкой или то, на которое оно отвечает (если кнопка — на сообщении выбора магазина)."""
    for src in (message, message.reply_to_message):
        if src and src.text and terms_from_recipe_text(src.text):
            return src
    return None


@dp.callback_query(F.data.startswith("miss:open:"))
async def miss_open(callback: CallbackQuery):
    ctx = callback.data.split(":", 2)[2]
    msg = callback.message
    anchor = msg
    if ctx == "r":
        anchor = _recipe_source(msg)
        if anchor is None:
            await callback.answer("Не нашёл рецепт — откройте его заново.", show_alert=True)
            return
    terms = resolve_shopping_terms(anchor, ctx)
    if not terms:
        await callback.answer("Не нашёл список продуктов.", show_alert=True)
        return
    picker = await anchor.reply(
        "❌ Каких продуктов нет в магазине? Отметьте нужные кнопками и нажмите «Заменить».\n"
        "Если продукта нет в списке — ответьте на это сообщение текстом (названия через запятую).",
        reply_markup=kb.missing_pick_kb(ctx, terms, set()),
        parse_mode=None,
    )
    _missing_state(msg.chat.id, picker.message_id, ctx)
    await callback.answer()


@dp.callback_query(F.data.startswith("miss:t:"))
async def miss_toggle(callback: CallbackQuery):
    _, _, ctx, idx = callback.data.split(":", 3)
    msg = callback.message
    anchor = msg.reply_to_message if ctx == "r" else msg
    terms = resolve_shopping_terms(anchor, ctx) if anchor else []
    if not idx.isdigit() or int(idx) >= len(terms):
        await callback.answer("Список изменился — откройте кнопку заново.", show_alert=True)
        return
    st = _missing_state(msg.chat.id, msg.message_id, ctx)
    st["sel"] ^= {int(idx)}
    await msg.edit_reply_markup(reply_markup=kb.missing_pick_kb(ctx, terms, st["sel"]))
    await callback.answer()


@dp.message(F.reply_to_message, F.text, lambda m: (m.chat.id, m.reply_to_message.message_id) in _missing_pick)
async def miss_text(message: Message):
    """Ответ текстом на сообщение выбора: добавляет свои названия продуктов, которых нет."""
    st = _missing_pick[(message.chat.id, message.reply_to_message.message_id)]
    names = [x for x in (p.strip() for p in message.text.replace("\n", ",").split(",")) if x]
    st["extra"] = missing.clean_missing(st["extra"] + names)
    await message.reply(
        "Добавил: " + ", ".join(st["extra"]) + "\nТеперь нажмите «✅ Заменить отмеченные» в сообщении выше.",
        parse_mode=None,
    )


@dp.callback_query(F.data.startswith("miss:go:"))
async def miss_go(callback: CallbackQuery):
    ctx = callback.data.split(":", 2)[2]
    msg = callback.message
    chat_id = msg.chat.id
    anchor = msg.reply_to_message if ctx == "r" else msg
    terms = resolve_shopping_terms(anchor, ctx) if anchor else []
    st = _missing_state(chat_id, msg.message_id, ctx)
    names = missing.clean_missing([terms[i] for i in sorted(st["sel"]) if i < len(terms)] + st["extra"])
    if not names:
        await callback.answer("Отметьте хотя бы один продукт.", show_alert=True)
        return
    await run_missing(callback, anchor, ctx, names, picker=msg)


async def run_missing(callback: CallbackQuery, anchor: Message, ctx: str, names: list[str], picker: Message | None = None):
    """Заменить недостающие продукты (ИИ): anchor — сообщение с рецептом / меню / корзиной плана."""
    msg = picker or anchor
    chat_id = msg.chat.id
    spent, why = usage.bot_try_spend(chat_id, "missing")
    if not await bot_profile.spend_gate(callback, spent, why, "missing"):
        return
    await callback.answer()
    if picker:
        _missing_pick.pop((chat_id, picker.message_id), None)
        await picker.edit_reply_markup()
    status = await msg.answer("🔄 Подбираю замену: " + ", ".join(names) + " …", parse_mode=None)
    try:
        if ctx == "r":
            text, new_terms = await missing.adapt_recipe(anchor.text, names, get_last_inputs(chat_id).get("excluded", ""))
            await status.delete()
            set_last_recipe(chat_id, extract_dish_title(text), text, (get_last_request(chat_id) or {}).get("cuisine"))
            sent = await msg.answer(text, reply_markup=recipe_kb(text, msg.chat.id))
            remember_recipe_terms(chat_id, sent.message_id, new_terms)
        elif ctx == "d":
            await missing.rebuild_day(chat_id, names)
            await status.delete()
            view = day_menu.build_summary_view(chat_id)
            await msg.answer("✅ Заменил в меню на день: " + ", ".join(names) + ". Остальные блюда не трогал.", parse_mode=None)
            await msg.answer(view[0], reply_markup=view[1])
        elif ctx == "w":
            mode = await missing.adjust_plan(chat_id, names)
            await status.delete()
            if mode == "rebuild":
                info = week_menu.get_basket_info(chat_id)
                await answer_long(msg, "✅ Корзина плана пересобрана без: " + ", ".join(names) + "\n\n" + info["basket_text"],
                                  reply_markup=kb.shopping_btn_kb("w"), disable_web_page_preview=True)
            else:
                await msg.answer(
                    "✅ Убрал из плана: " + ", ".join(names) + ".\nУже составленные дни не меняются (по ним уже "
                    "посчитаны остатки), а следующие дни будут без этих продуктов.", parse_mode=None)
            view = week_menu.build_status_view(chat_id)
            await msg.answer(view[0], reply_markup=view[1])
        else:
            await status.edit_text("Для этого списка замена пока недоступна.", parse_mode=None)
    except Exception as e:  # noqa: BLE001
        usage.unlog(spent)
        logger.exception("Ошибка замены недостающих продуктов")
        await status.edit_text(f"😔 Не получилось подобрать замену: {e}\nПопробуйте ещё раз.", parse_mode=None)


# ---------- Меню на день ----------

@dp.callback_query(F.data == "daymenu:start")
async def daymenu_start(callback: CallbackQuery, state: FSMContext):
    if _kind_locked(callback.message.chat.id, "daymenu"):
        await callback.answer(plans.locked_text("Меню на день", callback.message.chat.id), show_alert=True)
        return
    await callback.message.edit_reply_markup()
    await callback.message.answer(
        "📅 Соберём меню на день! Выберите приёмы пищи (можно несколько), потом «Готово»:",
        reply_markup=kb.meals_kb(set()),
    )
    await state.set_state(DayMenuForm.meals)
    await callback.answer()


@dp.callback_query(DayMenuForm.meals, F.data.startswith("daymeal:"))
async def dm_step_meals(callback: CallbackQuery, state: FSMContext):
    value = callback.data.split(":", 1)[1]
    data = await state.get_data()
    selected = set(data.get("meals", []))

    if value == "done":
        if not selected:
            await callback.answer("Выберите хотя бы один приём пищи!", show_alert=True)
            return
        await state.update_data(meals=kb.sort_meals(selected))
        await callback.message.edit_reply_markup()
        await callback.message.answer("Теперь выберите тип питания:", reply_markup=kb.cuisine_kb(with_extras=False))
        await state.set_state(DayMenuForm.cuisine)
        await callback.answer()
        return

    if value in selected:
        selected.remove(value)
    else:
        selected.add(value)
    await state.update_data(meals=kb.sort_meals(selected))
    await callback.message.edit_reply_markup(reply_markup=kb.meals_kb(selected))
    await callback.answer()


@dp.callback_query(DayMenuForm.cuisine, F.data.startswith("cuisine:"))
async def dm_step_cuisine(callback: CallbackQuery, state: FSMContext):
    cuisine = callback.data.split(":", 1)[1]
    await state.update_data(cuisine=cuisine)
    await callback.message.edit_reply_markup()

    if cuisine == MACRO_GOAL_KEY:
        await callback.message.answer(
            "Укажите общую цель по КБЖУ на весь день, например:\n"
            "«1800 ккал» или «2000 ккал, белки 120 г».\n"
            "Раздам её по приёмам пищи пропорционально.\n"
            "Если без разницы — нажмите «Пропустить».",
            reply_markup=_skip("dm_macro_goal", callback.message.chat.id),
        )
        await state.set_state(DayMenuForm.macro_goal)
    else:
        await dm_ask_preferred(callback.message, state)
    await callback.answer()


@dp.message(DayMenuForm.macro_goal, F.text)
async def dm_step_macro_goal_text(message: Message, state: FSMContext):
    await state.update_data(macro_goal=message.text.strip())
    await dm_ask_preferred(message, state)


@dp.callback_query(DayMenuForm.macro_goal, F.data == "skip:dm_macro_goal")
async def dm_step_macro_goal_skip(callback: CallbackQuery, state: FSMContext):
    await state.update_data(macro_goal="")
    await callback.message.edit_reply_markup()
    await dm_ask_preferred(callback.message, state)
    await callback.answer()


async def dm_ask_preferred(message: Message, state: FSMContext):
    await message.answer(
        "Какие продукты хотите использовать на весь день, в общих чертах "
        "(например: курица, рис, овощи)? Если без разницы — «Пропустить».",
        reply_markup=_skip("dm_preferred", message.chat.id),
    )
    await state.set_state(DayMenuForm.preferred)


@dp.message(DayMenuForm.preferred, F.text)
async def dm_step_preferred_text(message: Message, state: FSMContext):
    await state.update_data(preferred=message.text.strip())
    await dm_ask_excluded(message, state)


@dp.callback_query(DayMenuForm.preferred, F.data == "skip:dm_preferred")
async def dm_step_preferred_skip(callback: CallbackQuery, state: FSMContext):
    await state.update_data(preferred="")
    await callback.message.edit_reply_markup()
    await dm_ask_excluded(callback.message, state)
    await callback.answer()


async def dm_ask_excluded(message: Message, state: FSMContext):
    await message.answer(
        "Какие продукты исключить на весь день? (например, нелюбимые)\n"
        "Если исключать нечего — нажмите «Пропустить».",
        reply_markup=_skip("dm_excluded", message.chat.id),
    )
    await state.set_state(DayMenuForm.excluded)


@dp.message(DayMenuForm.excluded, F.text)
async def dm_step_excluded_text(message: Message, state: FSMContext):
    await state.update_data(excluded=message.text.strip())
    await dm_ask_time(message, state)


@dp.callback_query(DayMenuForm.excluded, F.data == "skip:dm_excluded")
async def dm_step_excluded_skip(callback: CallbackQuery, state: FSMContext):
    await state.update_data(excluded="")
    await callback.message.edit_reply_markup()
    await dm_ask_time(callback.message, state)
    await callback.answer()


async def dm_ask_time(message: Message, state: FSMContext):
    await message.answer("Сколько времени готовы тратить на каждое блюдо?", reply_markup=kb.time_kb())
    await state.set_state(DayMenuForm.time)


@dp.callback_query(DayMenuForm.time, F.data.startswith("time:"))
async def dm_step_time(callback: CallbackQuery, state: FSMContext):
    time_value = callback.data.split(":", 1)[1]
    await state.update_data(time=time_value)
    await callback.message.edit_reply_markup()
    await callback.message.answer("На сколько человек готовим?", reply_markup=kb.servings_kb())
    await state.set_state(DayMenuForm.servings)
    await callback.answer()


@dp.callback_query(DayMenuForm.servings, F.data.startswith("servings:"))
async def dm_step_servings(callback: CallbackQuery, state: FSMContext):
    servings = int(callback.data.split(":", 1)[1])
    await state.update_data(servings=servings, appliance=[])
    await callback.message.edit_reply_markup()
    await callback.message.answer(
        "В чём будем готовить? Можно выбрать несколько вариантов.",
        reply_markup=kb.appliance_kb(set()),
    )
    await state.set_state(DayMenuForm.appliance)
    await callback.answer()


@dp.callback_query(DayMenuForm.appliance, F.data.startswith("appliance:"))
async def dm_step_appliance(callback: CallbackQuery, state: FSMContext):
    value = callback.data.split(":", 1)[1]
    data = await state.get_data()
    selected = set(data.get("appliance", []))

    if value == "done":
        if not selected:
            await callback.answer("Выберите хотя бы один вариант!", show_alert=True)
            return
        labels = [APPLIANCE_LABELS[k] for k in selected]
        await state.update_data(appliance_labels=labels)
        await callback.message.edit_reply_markup()
        await dm_show_summary(callback.message, state)
        await callback.answer()
        return

    if value in selected:
        selected.remove(value)
    else:
        selected.add(value)
    await state.update_data(appliance=list(selected))
    await callback.message.edit_reply_markup(reply_markup=kb.appliance_kb(selected))
    await callback.answer()


def _day_menu_summary_text(data: dict, portion: str) -> str:
    meals = data.get("meals", [])
    meals_text = ", ".join(kb.MEAL_LABELS[m] for m in meals)
    macro_goal = data.get("macro_goal")
    return (
        "📋 Проверим меню на день:\n\n"
        f"Приёмы пищи: {meals_text}\n"
        f"Тип питания: {cuisine_label(data.get('cuisine'))}\n"
        + (f"Цель по КБЖУ (на весь день): {macro_goal}\n" if macro_goal else "")
        + f"Предпочитаемые продукты: {data.get('preferred') or '—'}\n"
        f"Исключить: {data.get('excluded') or '—'}\n"
        f"Время на каждое блюдо: {data.get('time')}\n"
        f"Порций (на человека): {data.get('servings')}\n"
        f"Размер порции: {PORTION_LABELS[data.get('portion') or portion]}\n"
        f"Техника: {', '.join(data.get('appliance_labels', []))}\n"
        + _flags_line(data)
    )


async def dm_show_summary(message: Message, state: FSMContext):
    data = await state.get_data()
    save_last_inputs(message.chat.id, data)
    portion = data.get('portion') or get_portion(message.chat.id)
    text = _day_menu_summary_text(data, portion) + _left_line(message.chat.id, "daymenu")
    await message.answer(text, reply_markup=kb.confirm_kb(portion, data.get('only_available'), data.get('use_all')))
    await state.set_state(DayMenuForm.confirm)


@dp.callback_query(DayMenuForm.confirm, F.data == "confirm:go")
async def dm_step_confirm_go(callback: CallbackQuery, state: FSMContext):
    spent, why = usage.bot_try_spend(callback.message.chat.id, "daymenu")
    if not await bot_profile.spend_gate(callback, spent, why, "daymenu"):
        return
    await callback.answer()
    await callback.message.edit_reply_markup()
    status_msg = await callback.message.answer(
        "🔎 Собираю меню на день — это займёт немного больше времени, чем один рецепт..."
    )
    data = await state.get_data()
    data = {**data, 'portion': data.get('portion') or get_portion(callback.message.chat.id)}
    meals = data.get("meals", [])

    try:
        summary = await day_menu.generate_day_menu(callback.message.chat.id, meals, data)
    except Exception as e:
        usage.unlog(spent)
        logger.exception("Ошибка при сборке меню на день")
        await status_msg.edit_text(
            f"😔 Что-то пошло не так при сборке меню на день.\n\n"
            "Попробуйте ещё раз.",
            reply_markup=kb.restart_kb(),
        )
        return

    await status_msg.delete()

    # Список продуктов — по кнопке «🛒 Продукты и магазины» в самом меню (day_menu.build_summary_view)
    text, markup = day_menu.build_summary_view(callback.message.chat.id)
    await callback.message.answer(text, reply_markup=markup)


@dp.callback_query(F.data == "daymenu:frombook")
async def daymenu_frombook(callback: CallbackQuery, state: FSMContext):
    """«Собрать меню из книги»: готовые рецепты без ИИ и без списания лимита (кнопка в отказе по лимиту)."""
    chat_id = callback.message.chat.id
    await callback.answer()
    data = await state.get_data() or {}
    if not data.get("meals"):
        prev = get_last_request(chat_id) or {}
        data = {**prev, **get_last_inputs(chat_id), **data, "meals": data.get("meals") or ["breakfast", "lunch", "dinner"]}
    data = {**data, "portion": data.get("portion") or get_portion(chat_id)}
    meals = kb.sort_meals(data.get("meals") or [])
    try:
        day_menu.from_book(chat_id, meals, data)
    except ValueError as e:
        await callback.message.answer(str(e), parse_mode=None, reply_markup=kb.restart_kb())
        return
    await state.clear()
    view = day_menu.build_summary_view(chat_id)
    if not view:
        await callback.message.answer("Не получилось собрать меню из книги — попробуйте ещё раз.", parse_mode=None)
        return
    text, markup = view
    await callback.message.answer("📖 Меню собрано из «Книги рецептов» — без ИИ и без списания лимита.\n\n" + text,
                                  reply_markup=markup, parse_mode=None)


@dp.callback_query(F.data.startswith("daymenu:show:"))
async def daymenu_show(callback: CallbackQuery):
    """Разворачивает рецепт блюда ПРЯМО В ЭТОМ ЖЕ сообщении (без нового сообщения в чат)."""
    meal_key = callback.data.split(":", 2)[2]
    view = day_menu.build_meal_view(callback.message.chat.id, meal_key)
    if not view:
        await callback.answer("Рецепт не найден, соберите меню заново.", show_alert=True)
        return
    text, markup = view
    await callback.message.edit_text(text, reply_markup=markup)
    await callback.answer()


@dp.callback_query(F.data == "daymenu:collapse")
async def daymenu_collapse(callback: CallbackQuery):
    """Сворачивает рецепт обратно в список блюд — тоже редактированием того же сообщения."""
    view = day_menu.build_summary_view(callback.message.chat.id)
    if not view:
        await callback.answer("Меню не найдено, соберите заново.", show_alert=True)
        return
    text, markup = view
    await callback.message.edit_text(text, reply_markup=markup)
    await callback.answer()


# ---------- Меню на несколько дней (пилот на config.WEEK_MENU_DAYS дня) ----------

@dp.callback_query(F.data == "weekmenu:start")
async def weekmenu_start(callback: CallbackQuery, state: FSMContext):
    if _kind_locked(callback.message.chat.id, "week"):
        await callback.answer(plans.locked_text(f"План на {config.WEEK_MENU_DAYS} дня", callback.message.chat.id), show_alert=True)
        return
    await callback.message.edit_reply_markup()
    await callback.message.answer(
        f"📆 Соберём план питания на {config.WEEK_MENU_DAYS} дня! "
        "Выберите приёмы пищи (можно несколько), потом «Готово»:",
        reply_markup=kb.meals_kb(set()),
    )
    await state.set_state(WeekMenuForm.meals)
    await callback.answer()


@dp.callback_query(WeekMenuForm.meals, F.data.startswith("daymeal:"))
async def wm_step_meals(callback: CallbackQuery, state: FSMContext):
    value = callback.data.split(":", 1)[1]
    data = await state.get_data()
    selected = set(data.get("meals", []))

    if value == "done":
        if not selected:
            await callback.answer("Выберите хотя бы один приём пищи!", show_alert=True)
            return
        await state.update_data(meals=kb.sort_meals(selected))
        await callback.message.edit_reply_markup()
        await callback.message.answer("Теперь выберите тип питания:", reply_markup=kb.cuisine_kb(with_extras=False))
        await state.set_state(WeekMenuForm.cuisine)
        await callback.answer()
        return

    if value in selected:
        selected.remove(value)
    else:
        selected.add(value)
    await state.update_data(meals=kb.sort_meals(selected))
    await callback.message.edit_reply_markup(reply_markup=kb.meals_kb(selected))
    await callback.answer()


@dp.callback_query(WeekMenuForm.cuisine, F.data.startswith("cuisine:"))
async def wm_step_cuisine(callback: CallbackQuery, state: FSMContext):
    cuisine = callback.data.split(":", 1)[1]
    await state.update_data(cuisine=cuisine)
    await callback.message.edit_reply_markup()

    if cuisine == MACRO_GOAL_KEY:
        await callback.message.answer(
            "Укажите общую цель по КБЖУ на каждый день плана, например:\n"
            "«1800 ккал» или «2000 ккал, белки 120 г».\n"
            "Если без разницы — нажмите «Пропустить».",
            reply_markup=_skip("wm_macro_goal", callback.message.chat.id),
        )
        await state.set_state(WeekMenuForm.macro_goal)
    else:
        await wm_ask_preferred(callback.message, state)
    await callback.answer()


@dp.message(WeekMenuForm.macro_goal, F.text)
async def wm_step_macro_goal_text(message: Message, state: FSMContext):
    await state.update_data(macro_goal=message.text.strip())
    await wm_ask_preferred(message, state)


@dp.callback_query(WeekMenuForm.macro_goal, F.data == "skip:wm_macro_goal")
async def wm_step_macro_goal_skip(callback: CallbackQuery, state: FSMContext):
    await state.update_data(macro_goal="")
    await callback.message.edit_reply_markup()
    await wm_ask_preferred(callback.message, state)
    await callback.answer()


async def wm_ask_preferred(message: Message, state: FSMContext):
    await message.answer(
        "Какие продукты хотите использовать на весь период, в общих чертах "
        "(например: курица, рис, овощи)? Если без разницы — «Пропустить».",
        reply_markup=_skip("wm_preferred", message.chat.id),
    )
    await state.set_state(WeekMenuForm.preferred)


@dp.message(WeekMenuForm.preferred, F.text)
async def wm_step_preferred_text(message: Message, state: FSMContext):
    await state.update_data(preferred=message.text.strip())
    await wm_ask_excluded(message, state)


@dp.callback_query(WeekMenuForm.preferred, F.data == "skip:wm_preferred")
async def wm_step_preferred_skip(callback: CallbackQuery, state: FSMContext):
    await state.update_data(preferred="")
    await callback.message.edit_reply_markup()
    await wm_ask_excluded(callback.message, state)
    await callback.answer()


async def wm_ask_excluded(message: Message, state: FSMContext):
    await message.answer(
        "Какие продукты исключить на весь период? (например, нелюбимые)\n"
        "Если исключать нечего — нажмите «Пропустить».",
        reply_markup=_skip("wm_excluded", message.chat.id),
    )
    await state.set_state(WeekMenuForm.excluded)


@dp.message(WeekMenuForm.excluded, F.text)
async def wm_step_excluded_text(message: Message, state: FSMContext):
    await state.update_data(excluded=message.text.strip())
    await wm_ask_time(message, state)


@dp.callback_query(WeekMenuForm.excluded, F.data == "skip:wm_excluded")
async def wm_step_excluded_skip(callback: CallbackQuery, state: FSMContext):
    await state.update_data(excluded="")
    await callback.message.edit_reply_markup()
    await wm_ask_time(callback.message, state)
    await callback.answer()


async def wm_ask_time(message: Message, state: FSMContext):
    await message.answer("Сколько времени готовы тратить на каждое блюдо?", reply_markup=kb.time_kb())
    await state.set_state(WeekMenuForm.time)


@dp.callback_query(WeekMenuForm.time, F.data.startswith("time:"))
async def wm_step_time(callback: CallbackQuery, state: FSMContext):
    time_value = callback.data.split(":", 1)[1]
    await state.update_data(time=time_value)
    await callback.message.edit_reply_markup()
    await callback.message.answer("На сколько человек готовим (порций на приём пищи)?", reply_markup=kb.servings_kb())
    await state.set_state(WeekMenuForm.servings)
    await callback.answer()


@dp.callback_query(WeekMenuForm.servings, F.data.startswith("servings:"))
async def wm_step_servings(callback: CallbackQuery, state: FSMContext):
    servings = int(callback.data.split(":", 1)[1])
    await state.update_data(servings=servings, appliance=[])
    await callback.message.edit_reply_markup()
    await callback.message.answer(
        "В чём будем готовить? Можно выбрать несколько вариантов.",
        reply_markup=kb.appliance_kb(set()),
    )
    await state.set_state(WeekMenuForm.appliance)
    await callback.answer()


@dp.callback_query(WeekMenuForm.appliance, F.data.startswith("appliance:"))
async def wm_step_appliance(callback: CallbackQuery, state: FSMContext):
    value = callback.data.split(":", 1)[1]
    data = await state.get_data()
    selected = set(data.get("appliance", []))

    if value == "done":
        if not selected:
            await callback.answer("Выберите хотя бы один вариант!", show_alert=True)
            return
        labels = [APPLIANCE_LABELS[k] for k in selected]
        await state.update_data(appliance_labels=labels)
        await callback.message.edit_reply_markup()
        await wm_show_summary(callback.message, state)
        await callback.answer()
        return

    if value in selected:
        selected.remove(value)
    else:
        selected.add(value)
    await state.update_data(appliance=list(selected))
    await callback.message.edit_reply_markup(reply_markup=kb.appliance_kb(selected))
    await callback.answer()


def _week_menu_summary_text(data: dict, portion: str) -> str:
    meals = data.get("meals", [])
    meals_text = ", ".join(kb.MEAL_LABELS[m] for m in meals)
    macro_goal = data.get("macro_goal")
    return (
        f"📋 Проверим план на {config.WEEK_MENU_DAYS} дня:\n\n"
        f"Приёмы пищи (каждый день): {meals_text}\n"
        f"Тип питания: {cuisine_label(data.get('cuisine'))}\n"
        + (f"Цель по КБЖУ (на каждый день): {macro_goal}\n" if macro_goal else "")
        + f"Предпочитаемые продукты: {data.get('preferred') or '—'}\n"
        f"Исключить: {data.get('excluded') or '—'}\n"
        f"Время на каждое блюдо: {data.get('time')}\n"
        f"Порций: {data.get('servings')}\n"
        f"Размер порции: {PORTION_LABELS[data.get('portion') or portion]}\n"
        f"Техника: {', '.join(data.get('appliance_labels', []))}\n"
        + _flags_line(data)
    )


async def wm_show_summary(message: Message, state: FSMContext):
    data = await state.get_data()
    save_last_inputs(message.chat.id, data)
    portion = data.get('portion') or get_portion(message.chat.id)
    text = _week_menu_summary_text(data, portion) + _left_line(message.chat.id, "week")
    await message.answer(text, reply_markup=kb.confirm_kb(portion, data.get('only_available'), data.get('use_all')))
    await state.set_state(WeekMenuForm.confirm)


@dp.callback_query(F.data.startswith("confirm:opt:"))
async def confirm_option_toggle(callback: CallbackQuery, state: FSMContext):
    """Галочки «только из того, что есть» и «использовать всё» на экране проверки."""
    which = callback.data.rsplit(":", 1)[-1]
    key = "only_available" if which == "only" else "use_all"
    data = await state.get_data()
    value = not bool(data.get(key))
    await state.update_data(**{key: value})
    data = {**data, key: value}
    portion = data.get("portion") or get_portion(callback.message.chat.id)
    st = await state.get_state()
    if st == RecipeForm.confirm.state:
        text = _recipe_summary_text(data, portion) + _left_line(callback.message.chat.id, "recipe")
    elif st == DayMenuForm.confirm.state:
        text = _day_menu_summary_text(data, portion) + _left_line(callback.message.chat.id, "daymenu")
    elif st == WeekMenuForm.confirm.state:
        text = _week_menu_summary_text(data, portion) + _left_line(callback.message.chat.id, "week")
    else:
        await callback.answer("Экран устарел, откройте подбор заново", show_alert=True)
        return
    await callback.message.edit_text(
        text, reply_markup=kb.confirm_kb(portion, data.get("only_available"), data.get("use_all")), parse_mode=None)
    await callback.answer("Включено" if value else "Выключено")


@dp.callback_query(WeekMenuForm.confirm, F.data == "confirm:go")
async def wm_step_confirm_go(callback: CallbackQuery, state: FSMContext):
    spent, why = usage.bot_try_spend(callback.message.chat.id, "week")
    if not await bot_profile.spend_gate(callback, spent, why, "week"):
        return
    await callback.answer()
    await callback.message.edit_reply_markup()
    status_msg = await callback.message.answer(
        "🔎 Считаю продуктовую корзину на весь период..."
    )
    data = await state.get_data()
    data = {**data, 'portion': data.get('portion') or get_portion(callback.message.chat.id)}
    meals = data.get("meals", [])
    chat_id = callback.message.chat.id

    try:
        basket_text, _links = await week_menu.start_week_plan(
            chat_id, meals, config.WEEK_MENU_DAYS, data
        )
    except Exception as e:
        usage.unlog(spent)
        logger.exception("Ошибка при сборке продуктовой корзины плана питания")
        await status_msg.edit_text(
            f"😔 Не получилось составить план питания.\n\n"
            "Попробуйте ещё раз.",
            reply_markup=kb.restart_kb(),
        )
        return

    await status_msg.delete()
    await answer_long(
        callback.message, basket_text, reply_markup=kb.shopping_btn_kb("w"), disable_web_page_preview=True
    )

    info = week_menu.get_basket_info(chat_id)
    if info and config.VKUSVILL_PRICES_ENABLED:
        price_msg = await callback.message.answer("💰 Считаю стоимость корзины во ВкусВилле...")
        priced = await build_priced_basket(info["inventory_initial"])
        if priced:
            week_menu.save_priced_basket(chat_id, priced)
            await price_msg.delete()
            await answer_long(callback.message, priced, disable_web_page_preview=True)
        else:
            await price_msg.edit_text(
                "ℹ️ Цены ВкусВилла сейчас недоступны — воспользуйтесь кнопкой «🛒 Продукты и магазины» выше."
            )

    text, markup = week_menu.build_status_view(chat_id)
    await callback.message.answer(text, reply_markup=markup)


@dp.callback_query(F.data == "weekmenu:frombook")
async def weekmenu_frombook(callback: CallbackQuery, state: FSMContext):
    """«Собрать план из книги»: все дни из готовых рецептов без ИИ и без списания лимита."""
    chat_id = callback.message.chat.id
    await callback.answer()
    data = await state.get_data() or {}
    if not data.get("meals"):
        prev = get_last_request(chat_id) or {}
        data = {**prev, **get_last_inputs(chat_id), **data, "meals": data.get("meals") or ["breakfast", "lunch", "dinner"]}
    data = {**data, "portion": data.get("portion") or get_portion(chat_id)}
    meals = kb.sort_meals(data.get("meals") or [])
    try:
        week_menu.from_book(chat_id, meals, config.WEEK_MENU_DAYS, data)
    except ValueError as e:
        await callback.message.answer(str(e), parse_mode=None, reply_markup=kb.restart_kb())
        return
    await state.clear()
    view = week_menu.build_status_view(chat_id)
    if not view:
        await callback.message.answer("Не получилось собрать план из книги — попробуйте ещё раз.", parse_mode=None)
        return
    text, markup = view
    await callback.message.answer("📖 План собран из «Книги рецептов» — без ИИ и без списания лимита.\n\n" + text,
                                  reply_markup=markup, parse_mode=None)


async def _maybe_send_day_shopping(callback: CallbackQuery, slot: dict):
    """Если день только что сгенерирован и в нём есть продукты сверх основной корзины — присылаем ссылки на докупку."""
    terms = slot.get("shopping_terms") or []
    if slot.get("just_generated") and terms:
        await callback.message.answer(
            f"➕ К дню {slot['day_number']} нужно докупить ещё {len(terms)} продукт(ов) сверх общей корзины.",
            reply_markup=kb.shopping_btn_kb(f"wd{slot['day_number']}"),
        )


@dp.callback_query(F.data.startswith("weekmenu:open:"))
async def weekmenu_open_day(callback: CallbackQuery):
    """Раскрывает/сворачивает день плана (0 — свернуть всё) правкой того же сообщения."""
    day = int(callback.data.split(":", 2)[2])
    view = week_menu.build_status_view(callback.message.chat.id, open_day=day)
    if not view:
        await callback.answer("План не найден.", show_alert=True)
        return
    text, markup = view
    await callback.message.edit_text(text, reply_markup=markup)
    await callback.answer()


@dp.callback_query(F.data == "weekmenu:noop")
async def weekmenu_noop(callback: CallbackQuery):
    await callback.answer("Сначала приготовьте предыдущий день")


@dp.callback_query(F.data == "weekmenu:basket")
async def weekmenu_basket(callback: CallbackQuery):
    chat_id = callback.message.chat.id
    info = week_menu.get_basket_info(chat_id)
    if not info:
        await callback.answer("План не найден.", show_alert=True)
        return
    await callback.answer()
    if info["basket_text"]:
        await answer_long(
            callback.message, info["basket_text"], reply_markup=kb.shopping_btn_kb("w"), disable_web_page_preview=True
        )
    else:
        await callback.message.answer("🛒 Корзина плана:", reply_markup=kb.shopping_btn_kb("w"))
    if info["priced"]:
        await answer_long(callback.message, info["priced"], disable_web_page_preview=True)


@dp.callback_query(F.data == "weekmenu:cook_next")
async def weekmenu_cook_next(callback: CallbackQuery):
    chat_id = callback.message.chat.id
    index = week_menu.current_day_first_index(chat_id)
    if index is None:
        await callback.answer("План уже завершён или не найден.", show_alert=True)
        return
    if usage.cap_reached():
        await callback.answer()
        await callback.message.answer(usage.CAP_TEXT, parse_mode=None)
        return
    await callback.answer()
    await callback.message.edit_text("🔎 Готовлю блюда на сегодня — это займёт чуть больше времени...")

    try:
        slot = await week_menu.ensure_slot(chat_id, index)
    except Exception as e:
        logger.exception("Ошибка при генерации дня плана питания")
        await callback.message.edit_text(
            f"😔 Не получилось приготовить день.\n\nПопробуйте ещё раз.",
        )
        return
    if slot.get("just_generated"):
        usage.log("bot", chat_id, "weekday")

    text, markup = week_menu.build_slot_view(chat_id, slot)
    await callback.message.edit_text(text, reply_markup=markup)
    await _maybe_send_day_shopping(callback, slot)


@dp.callback_query(F.data.startswith("weekmenu:slot:"))
async def weekmenu_slot(callback: CallbackQuery):
    index = int(callback.data.split(":", 2)[2])
    slow = week_menu.needs_generation(callback.message.chat.id, index)
    if slow and usage.cap_reached():          # день ещё не собран, а дневной запас генераций исчерпан (аудит 15.11.2026)
        await callback.answer()
        await callback.message.answer(usage.CAP_TEXT, parse_mode=None)
        return
    if slow:
        # день ещё не готов — сразу отвечаем на нажатие и показываем, что идёт работа (иначе минута тишины)
        await callback.answer()
        await callback.message.edit_text("🔎 Готовлю блюда на этот день — это займёт около минуты…")
    try:
        slot = await week_menu.ensure_slot(callback.message.chat.id, index)
    except (RuntimeError, ValueError) as e:
        if slow:
            await callback.message.edit_text(f"😔 Не получилось открыть: {e}")
        else:
            await callback.answer(f"Не получилось открыть: {e}", show_alert=True)
        return
    except Exception:  # noqa: BLE001 — сбой сети/ИИ: техническую ошибку человеку не показываем
        logger.exception("Ошибка при открытии дня плана")
        msg = "😔 Не получилось приготовить день. Попробуйте ещё раз."
        if slow:
            await callback.message.edit_text(msg)
        else:
            await callback.answer(msg, show_alert=True)
        return
    if slot.get("just_generated"):
        usage.log("bot", callback.message.chat.id, "weekday")
    text, markup = week_menu.build_slot_view(callback.message.chat.id, slot)
    await callback.message.edit_text(text, reply_markup=markup)
    await _maybe_send_day_shopping(callback, slot)
    if not slow:
        await callback.answer()


@dp.callback_query(F.data.startswith("weekmenu:done:"))
async def weekmenu_done(callback: CallbackQuery):
    chat_id = callback.message.chat.id
    index = int(callback.data.split(":", 2)[2])
    week_menu.mark_done(chat_id, index)
    await callback.answer()
    if week_menu.needs_generation(chat_id, index + 1) and usage.cap_reached():
        await callback.message.answer("✅ Отметил. " + usage.CAP_TEXT, parse_mode=None)
        return
    if week_menu.needs_generation(chat_id, index + 1):
        await callback.message.edit_text("✅ Отметил. 🔎 Готовлю блюда на следующий день — это займёт около минуты…")

    try:
        slot = await week_menu.ensure_slot(chat_id, index + 1)
    except ValueError:
        view = week_menu.build_status_view(chat_id)
        if view:
            text, markup = view
            await callback.message.edit_text("🎉 Весь план питания приготовлен!\n\n" + text, reply_markup=markup)
        return
    except Exception as e:
        logger.exception("Ошибка при генерации следующего дня плана питания")
        await callback.message.edit_text("😔 Не получилось составить следующий день. Попробуйте ещё раз.")
        return

    if slot.get("just_generated"):
        usage.log("bot", chat_id, "weekday")          # в расходах и в дневном потолке, как при «Готовить следующий день»
    text, markup = week_menu.build_slot_view(chat_id, slot)
    await callback.message.edit_text(text, reply_markup=markup)
    await _maybe_send_day_shopping(callback, slot)


@dp.callback_query(F.data == "weekmenu:status")
async def weekmenu_status(callback: CallbackQuery):
    view = week_menu.build_status_view(callback.message.chat.id)
    if not view:
        await callback.answer("План не найден.", show_alert=True)
        return
    text, markup = view
    await callback.message.edit_text(text, reply_markup=markup)
    await callback.answer()


@dp.callback_query(F.data.startswith("cuisine:"))
async def stale_cuisine(callback: CallbackQuery, state: FSMContext):
    """Кнопка кухни в старом сообщении с меню (анкету уже сбросили, например открыв профиль): начинаем подбор рецепта заново."""
    await state.clear()
    await state.set_state(RecipeForm.cuisine)
    await step_cuisine(callback, state)


# ---------- Избранное ----------

@dp.callback_query(F.data == "favorites:open")
async def favorites_open(callback: CallbackQuery, state: FSMContext):
    await state.clear()
    await callback.answer()
    await bot_book.show_favorites(callback, 0, "auto")


@dp.callback_query(F.data == "favorites:back")
async def favorites_back(callback: CallbackQuery, state: FSMContext):
    await callback.message.answer("Выберите тип питания:", reply_markup=kb.cuisine_kb())
    await state.set_state(RecipeForm.cuisine)
    await callback.answer()


@dp.callback_query(F.data == "favorites:search")
async def favorites_search_start(callback: CallbackQuery, state: FSMContext):
    await callback.message.answer("Напишите слово из названия или продукта рецепта для поиска:")
    await state.set_state(FavoritesForm.search)
    await callback.answer()


@dp.message(FavoritesForm.search, F.text)
async def favorites_search_run(message: Message, state: FSMContext):
    results = search_favorites(message.chat.id, message.text.strip())
    if results:
        await state.clear()          # нашли — поиск закончен; иначе любой следующий текст считался бы поиском
        await message.answer(
            f"🔎 Найдено рецептов: {len(results)}", reply_markup=kb.favorites_list_kb(results)
        )
    else:
        await message.answer(
            "Ничего не нашлось. Попробуйте другое слово.",
            reply_markup=kb.favorites_list_kb(get_favorites(message.chat.id)),
        )


@dp.callback_query(F.data.startswith("fav:view:"))
async def favorite_view(callback: CallbackQuery):
    fav_id = callback.data.split(":", 2)[2]
    fav = get_favorite(callback.message.chat.id, fav_id)
    if not fav:
        await callback.answer("Рецепт не найден (возможно, уже удалён).", show_alert=True)
        return
    await callback.message.answer(fav["text"], reply_markup=bot_extras.add_share(bot_extras.add_portions(kb.favorite_view_kb(fav_id), fav["text"])))
    await callback.answer()


@dp.callback_query(F.data.startswith("fav:delete:"))
async def favorite_delete(callback: CallbackQuery):
    fav_id = callback.data.split(":", 2)[2]
    remove_favorite(callback.message.chat.id, fav_id)
    await callback.answer("Удалено из избранного")
    favs = get_favorites(callback.message.chat.id)
    if favs:
        await callback.message.answer("⭐ Ваше избранное:", reply_markup=kb.favorites_list_kb(favs))
    else:
        await callback.message.answer("Избранное теперь пусто.", reply_markup=kb.cuisine_kb())


@dp.callback_query(F.data == "fav:save")
async def favorite_save(callback: CallbackQuery):
    last = get_last_recipe(callback.message.chat.id)
    if not last:
        await callback.answer("Не нашёл рецепт для сохранения, попробуйте ещё раз получить его.", show_alert=True)
        return
    add_favorite(callback.message.chat.id, last["title"], last["text"], last["cuisine"])
    usage.event("fav_save", callback.message.chat.id)
    await callback.answer("Добавлено в избранное ⭐")


# ---------- «Как в прошлый раз» для текстовых полей анкеты ----------

def _reuse_handler(state_name: str, field: str):
    return {
        (RecipeForm.macro_goal.state, "macro_goal"): step_macro_goal_text,
        (RecipeForm.preferred.state, "preferred"): step_preferred_text,
        (RecipeForm.excluded.state, "excluded"): step_excluded_text,
        (DayMenuForm.macro_goal.state, "macro_goal"): dm_step_macro_goal_text,
        (DayMenuForm.preferred.state, "preferred"): dm_step_preferred_text,
        (DayMenuForm.excluded.state, "excluded"): dm_step_excluded_text,
        (WeekMenuForm.macro_goal.state, "macro_goal"): wm_step_macro_goal_text,
        (WeekMenuForm.preferred.state, "preferred"): wm_step_preferred_text,
        (WeekMenuForm.excluded.state, "excluded"): wm_step_excluded_text,
    }.get((state_name, field))


@dp.callback_query(F.data.startswith("reuse:"))
async def reuse_last_input(callback: CallbackQuery, state: FSMContext):
    step = callback.data.split(":", 1)[1]
    field = step.split("_", 1)[1] if step[:3] in ("dm_", "wm_") else step
    value = _last_value(callback.message.chat.id, field)[0]
    handler = _reuse_handler(await state.get_state(), field)
    if not value or not handler:
        await callback.answer("Эта кнопка уже не нужна", show_alert=False)
        return
    await callback.answer()
    await callback.message.edit_reply_markup()
    await handler(callback.message.model_copy(update={"text": value}), state)    # как будто человек ввёл это сам


# ---------- Любой другой текст вне анкеты ----------
# Должен быть зарегистрирован ПОСЛЕДНИМ. Если человек пишет что-то вне анкеты, возвращаем ему
# нижнее меню (оно могло пропасть) и главное меню — вместо тишины.

def _orig_kb(message: Message, ctx: str):
    """Кнопки, которые были до раскрытия списка покупок («⬅️ Свернуть»)."""
    if ctx.startswith("f"):
        return kb.favorite_view_kb(ctx[1:])
    if ctx == "d":
        view = day_menu.build_summary_view(message.chat.id)
        return view[1] if view else None
    if ctx == "r":
        return recipe_kb(message.text or "", message.chat.id)
    return kb.shopping_btn_kb(ctx)


bot_shop.hooks.update(terms=resolve_shopping_terms, amounts=resolve_shopping_amounts, orig_kb=_orig_kb,
                      run_missing=run_missing)
bot_vision.hooks.update(start_recipe=start_recipe_with, set_preferred=set_preferred_from,
                        shelf_view=bot_profile.shelf_view)

fallback_router = Router(name="fallback")
dp.include_router(bot_profile.router)
dp.include_router(bot_cook.router)
dp.include_router(bot_shop.router)
dp.include_router(bot_extras.router)
dp.include_router(bot_kbju.router)
dp.include_router(bot_vision.router)
dp.include_router(bot_social.router)
dp.include_router(bot_diary.router)
dp.include_router(bot_promo.router)
dp.include_router(bot_book.router)
dp.include_router(digest.router)
dp.include_router(fallback_router)


STALE_TEXT = "Эта кнопка устарела: шаг уже пройден или сброшен. Открываю меню."


@fallback_router.callback_query()
async def stale_button(callback: CallbackQuery, state: FSMContext):
    """Кнопку не узнал ни один обработчик (старое сообщение анкеты и т. п.): говорим об этом, а не крутим загрузку молча."""
    await callback.answer(STALE_TEXT, show_alert=True)
    await show_main_menu(callback.message, state)


@fallback_router.message(StateFilter(None), F.text)
async def fallback_text(message: Message, state: FSMContext):
    mark = accounts.sess_get(f"dycalc:{message.chat.id}")
    if mark and mark.get("step") == "body" and plans.diary_on(message.chat.id):      # расчёт расхода прервался (бот обновлялся)
        accounts.sess_set(f"dycalc:{message.chat.id}", {"step": "lost"})
        b = InlineKeyboardBuilder()
        b.button(text="🧮 Рассчитать расход заново", callback_data="dy:calc")
        await message.answer("Расчёт расхода прервался: бот обновлялся и забыл, на каком вы шаге. Нажмите кнопку и начните заново, "
                             "это быстро: три числа в одном сообщении.", reply_markup=b.as_markup(), parse_mode=None)
        return
    await message.answer("Не понял запрос. Вот меню:", reply_markup=kb.main_reply_kb())
    _kb_sent(message.chat.id)
    await show_main_menu(message, state)


@fallback_router.message(RecipeForm.cuisine, F.text, ~F.text.startswith("/"))
async def text_at_cuisine(message: Message, state: FSMContext):
    """После меню бот ждёт выбор типа питания, а человек пишет «хочу плов» — раньше было молчание (аудит 15.11.2026).
    Сразу к подбору с этим пожеланием (так же, как голосом)."""
    start = bot_vision.hooks.get("start_recipe")
    if start:
        await start(message, state, message.text[:300])
        return
    await message.answer("Выберите тип питания кнопкой выше. Что хочется — «плов», «из курицы и риса» — напишете на следующем шаге.", parse_mode=None)


@fallback_router.message(F.text, ~F.text.startswith("/"))
async def text_unexpected(message: Message, state: FSMContext):
    """Любой другой шаг, где ждём кнопку, а пришёл текст: подсказываем, а не молчим. Голосовое — сразу к подбору, как раньше."""
    start = bot_vision.hooks.get("start_recipe")
    if message.voice and start:
        await start(message, state, message.text[:300])
        return
    await message.answer("Сейчас жду нажатия кнопки в сообщении выше. Начать заново — /menu", parse_mode=None)


# ---------- Запуск ----------

async def main():
    if not config.BOT_TOKEN:
        raise RuntimeError("Не задан BOT_TOKEN в .env")

    setup_scheduler(bot, dp)       # всегда: оповещения, партнёры, друзья, курс звёзд, итог недели; флаг выключает только напоминания
    accounts.sess_prune()
    purge_old_inputs()
    n = bot_cook.resume_timers(bot)
    if n:
        logger.info("Возобновлено таймеров готовки: %d", n)
    n = await usage.recover_inflight(bot)
    if n:
        logger.warning("Вернул попыток за генерации, оборванные перезапуском: %d", n)

    await bot.set_my_commands([
        BotCommand(command="menu", description="Показать меню"),
        BotCommand(command="ready", description="Готовые меню"),
        BotCommand(command="app", description="Веб-версия для телефона"),
        BotCommand(command="profile", description="Профиль: полка, поддержка проекта, вход на сайт"),
        BotCommand(command="label", description="Проверить состав по фото"),
        BotCommand(command="remind", description="Вкл/выкл напоминания"),
        BotCommand(command="feedback", description="Написать разработчику"),
        BotCommand(command="help", description="Справка"),
    ])

    logger.info("Бот запущен")
    await dp.start_polling(bot)


if __name__ == "__main__":
    asyncio.run(main())
