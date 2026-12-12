"""КБЖУ-справка по продукту: карточка на 100 г, порцию и введённое количество.

Функция платная: без доступа показываем витрину с примерами и кнопку подписки.
Запись в дневник — только если дневник включён в профиле, и через тот же accounts.diary_add.
"""
import logging

from aiogram import F, Router
from aiogram.fsm.context import FSMContext
from aiogram.types import CallbackQuery, InlineKeyboardButton, InlineKeyboardMarkup, Message

import accounts
import food_ai
import foods
import plans
import usage
from states import KbjuForm

logger = logging.getLogger(__name__)
router = Router(name="kbju")

SHOWCASE = ("гречка", "яйцо")


def _m(n: dict) -> str:
    return (f"{n['kcal']} ккал · Б {n['protein']:g} · Ж {n['fat']:g} · У {n['carb']:g}")


def _source(food: dict) -> str:
    if food.get("verified"):
        return "✅ проверено владельцем"
    if food.get("source") == "ai" or food.get("ai"):
        return "🤖 оценка ИИ"
    return "📚 справочник"


def card_text(uid, food: dict, qty: str = "") -> str:
    grams = float(food.get("grams") or 100)
    lines = [f"📊 {food['name']}", "", f"На 100 г: {_m(foods.nutrition(food, 100))}"]
    lines.append(f"Порция ({food.get('label') or 'обычная'}, {grams:g} г): {_m(foods.nutrition(food, grams))}")
    q = foods.parse_qty(qty, food) if qty else None
    if q:
        desc = q.get("desc") or f"{q['grams']:g} г"
        lines.append(f"{desc} ({q['grams']:g} г): {_m(foods.nutrition(food, q['grams']))}")
    lines += ["", f"Источник: {_source(food)}"]
    if food.get("suspect"):
        lines.append("⚠️ Калории не сходятся с БЖУ — проверьте упаковку.")
    if plans.diary_on(uid):
        lines.append("Можно сразу записать в дневник.")
    else:
        lines.append("ℹ️ Включите «Дневник питания» в профиле — тогда запись пойдёт в дневник.")
    lines += ["", accounts.DIARY_NOTE]
    return "\n".join(lines)[:4000]


def card_kb(uid, food: dict, qty: str = "") -> InlineKeyboardMarkup:
    q = foods.parse_qty(qty, food) if qty else None
    grams = q["grams"] if q else float(food.get("grams") or 100)
    rows = []
    first = [InlineKeyboardButton(text="🔎 Другой продукт", callback_data="kb:o")]
    if plans.diary_on(uid):
        first.insert(0, InlineKeyboardButton(text="➕ В дневник",
                                             callback_data=f"kb:ad:{food['id']}:{int(round(grams))}"))
    rows.append(first)
    rows.append([InlineKeyboardButton(text="⬅️ Профиль", callback_data="pf:main")])
    return InlineKeyboardMarkup(inline_keyboard=rows)


def showcase_text() -> str:
    lines = ["📊 КБЖУ-справка", "", "Покажу калории и БЖУ на 100 г, на обычную порцию и на ваше количество. Например:"]
    for q in SHOWCASE:
        found = foods.search(q)
        if not found:
            continue
        f = found[0]
        lines.append(f"• {f['name']}: {_m(foods.nutrition(f, 100))} на 100 г; порция — {foods.portion_kcal(f)} ккал.")
    lines += ["", "Полная справка по любому продукту открывается за поддержку проекта."]
    return "\n".join(lines)


def _upsell_kb() -> InlineKeyboardMarkup:
    return InlineKeyboardMarkup(inline_keyboard=[[InlineKeyboardButton(text="💛 Поддержать", callback_data="pf:sub")],
                                                  [InlineKeyboardButton(text="⬅️ Профиль", callback_data="pf:main")]])


def _ask_kb() -> InlineKeyboardMarkup:
    return InlineKeyboardMarkup(inline_keyboard=[[InlineKeyboardButton(text="⬅️ Профиль", callback_data="pf:main")]])


@router.callback_query(F.data == "kb:o")
async def kbju_open(callback: CallbackQuery, state: FSMContext):
    uid = callback.message.chat.id
    if not plans.kbju_on(uid):
        usage.event("gate_kbju", uid)
        await callback.answer()
        await callback.message.answer(showcase_text(), reply_markup=_upsell_kb(), parse_mode=None)
        return
    await callback.answer()
    await state.set_state(KbjuForm.query)
    await callback.message.answer("📊 Что посчитать? Напишите продукт или блюдо, можно с количеством:\n"
                                  "«гречка», «2 яйца», «180 г творога».", reply_markup=_ask_kb(), parse_mode=None)


@router.message(KbjuForm.query, F.text, ~F.text.startswith("/"))
async def kbju_query(message: Message, state: FSMContext):
    uid = message.chat.id
    if not plans.kbju_on(uid):
        usage.event("gate_kbju", uid)
        await state.clear()
        await message.answer(showcase_text(), reply_markup=_upsell_kb(), parse_mode=None)
        return
    raw = (message.text or "").strip()[:60]
    q, qty = foods.split_qty(raw)
    found = foods.search(q)
    why = ""
    food = found[0] if found else None
    if not food:
        food, why = await food_ai.estimate(uid, q)
    if not food:
        await message.answer(why or "Не нашёл такой продукт. Напишите проще, например «гречка» или «2 яйца».",
                             reply_markup=_ask_kb(), parse_mode=None)
        return
    await state.clear()
    usage.event("kbju", uid)
    await message.answer(card_text(uid, food, qty), reply_markup=card_kb(uid, food, qty), parse_mode=None)


@router.callback_query(F.data.startswith("kb:ad:"))
async def kbju_add(callback: CallbackQuery):
    uid = callback.message.chat.id
    if not plans.kbju_on(uid):
        usage.event("gate_kbju", uid)
        await callback.answer("КБЖУ-справка открывается за поддержку проекта", show_alert=True)
        return
    try:
        _, _, fid, grams = callback.data.split(":", 3)
        grams = float(grams)
    except ValueError:
        await callback.answer("Не понял количество", show_alert=True)
        return
    if not plans.diary_on(uid):
        await callback.answer()
        await callback.message.answer("ℹ️ Дневник питания выключен. Включите его в профиле — и запись появится там.",
                                      reply_markup=_ask_kb(), parse_mode=None)
        return
    food = food_ai.lookup(fid)
    if not food or not 1 <= grams <= 2000:
        await callback.answer("Продукт не найден, найдите его ещё раз", show_alert=True)
        return
    n = foods.nutrition(food, grams)
    title = foods.entry_title(food, grams)
    accounts.diary_add(uid, title, n["kcal"], n["protein"], n["fat"], n["carb"], "ai" if food.get("ai") else "list")
    usage.event("diary_add", uid)
    await callback.answer("Записано")
    await callback.message.answer(f"✅ В дневнике: {title} — {n['kcal']} ккал.",
                                  reply_markup=_ask_kb(), parse_mode=None)
