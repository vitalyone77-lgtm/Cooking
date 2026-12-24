"""
/postvk — черновик «рецепта дня» для владельца: смотрим текст и карточку и жмём «Опубликовать» (сообщество ВК и/или канал).
Карточка для ВК рисуется локально (cards.py) и стоит ноль; SOCIAL_IMAGES=true сразу присылает её вместе с черновиком,
иначе владелец нажимает «С картинкой». Нейросеть для ВК не используется — только для Telegram-канала. Команда для ADMIN_TG_IDS.
"""
import logging
import secrets
import time

from aiogram import F, Router
from aiogram.filters import Command, CommandObject
from aiogram.types import BufferedInputFile, CallbackQuery, InlineKeyboardMarkup, Message
from aiogram.utils.keyboard import InlineKeyboardBuilder

import accounts
import analytics
import calendar_themes
import cards
import config
import feature_posts
import httpx
import partners
import social

logger = logging.getLogger(__name__)
router = Router(name="social")
_images: dict[int, bytes] = {}      # картинка к черновику владельца (только в памяти, пока не опубликована)


def _is_admin(chat_id: int) -> bool:
    return chat_id in config.ADMIN_TG_IDS


def _kb() -> InlineKeyboardMarkup:
    b = InlineKeyboardBuilder()
    b.button(text="✅ Опубликовать", callback_data="soc:go")
    b.button(text="🖼 С карточкой", callback_data="soc:img")
    b.button(text="🔄 Другой рецепт", callback_data="soc:next")
    b.button(text="Отмена", callback_data="soc:no")
    b.adjust(1, 2, 1)
    return b.as_markup()


def _image_kb() -> InlineKeyboardMarkup:
    b = InlineKeyboardBuilder()
    b.button(text="✅ Опубликовать с картинкой", callback_data="soc:goimg")
    b.button(text="🔄 Другая картинка", callback_data="soc:img")
    b.button(text="Без картинки", callback_data="soc:go")
    b.button(text="Отмена", callback_data="soc:no")
    b.adjust(1, 2, 1)
    return b.as_markup()


def _where() -> str:
    parts = (["сообщество ВКонтакте"] if social.configured_vk() else []) + (["Telegram-канал"] if social.configured_tg() else [])
    return " и ".join(parts)


async def _send_image(bot, chat_id: int, draft: dict) -> None:
    wait = await bot.send_message(chat_id, "⏳ Делаю карточку…", parse_mode=None)
    img = await social.build_image(draft["title"], draft.get("body") or draft["text"],
                                   variant=draft.get("section") or "")
    await wait.delete()
    if not img:
        await bot.send_message(chat_id, "😔 Картинка не получилась. Опубликовать без неё или попробовать ещё раз?",
                               parse_mode=None, reply_markup=_kb())
        return
    _images[chat_id] = img
    caption = "Карточка для ВК" + ("; в Telegram поедет живая картинка, если она включена" if social.configured_tg() else "")
    await bot.send_photo(chat_id, BufferedInputFile(img, "dish.png"), caption=caption,
                         parse_mode=None, reply_markup=_image_kb())


async def _draft(bot, chat_id: int, variant: int = 0) -> None:
    _images.pop(chat_id, None)
    try:
        d = await social.build_post_full(variant)
    except Exception as e:  # noqa: BLE001
        await bot.send_message(chat_id, f"😔 Не получилось составить рецепт: {e}", parse_mode=None)
        return
    draft = {"title": d["title"], "text": d["text"], "body": d["body"], "variant": variant, "section": d["section"],
             "products": d.get("products") or [], "method": d.get("method") or ""}
    accounts.sess_set(f"soc:draft:{chat_id}", draft)
    auto = bool(config.SOCIAL_IMAGES)
    await bot.send_message(chat_id, f"Черновик ({_where()}):\n\n{d['text'][:3500]}", parse_mode=None,
                           reply_markup=None if auto else _kb())
    if auto:
        await _send_image(bot, chat_id, draft)


# ---------- обложки календаря: одна карточка в день владельцу, загрузка в альбом ВК вручную ----------

def _covers_kb() -> InlineKeyboardMarkup:
    b = InlineKeyboardBuilder()
    b.button(text="🎨 Сгенерировать следующую обложку сейчас", callback_data="cv:next")
    b.button(text="🔄 Обновить", callback_data="cv:show")
    b.adjust(1)
    return b.as_markup()


def _cover_kb() -> InlineKeyboardMarkup:
    b = InlineKeyboardBuilder()
    b.button(text="🔄 Перерисовать", callback_data="cv:redo")
    b.button(text="⏭ Пропустить", callback_data="cv:skip")
    b.adjust(2)
    return b.as_markup()


def _cover_caption(slot: dict) -> str:
    gid = social.normalize_group(config.VK_GROUP_ID) or "242928153"
    return (f"🎨 Обложка ВК: {slot['label']}\n"
            f"Слот: {slot['slot']}\n\n"
            f"Карточку бот рисует сам. Но ВК не даёт загрузить её ключом сообщества:\n"
            f"если в .env задан VK_PHOTO_TOKEN (пользовательский ключ с правом photos), бот загрузит сам.\n"
            f"Без него загрузите карточку в альбом сообщества и пришлите ссылку вида\n"
            f"https://vk.ru/photo-{gid}_457239031\n"
            f"или ответьте этой ссылкой на это сообщение. Своя обложка важнее рисованной.")


async def _send_cover(bot, chat_id: int, slot: dict) -> bool:
    try:
        img = cards.post_card(slot["title"], "", style=slot.get("style") or "default",
                              size=(1200, 900), badge=calendar_themes.cover_badge(slot),
                              variant=slot.get("variant") or calendar_themes.cover_badge(slot))
    except Exception:  # noqa: BLE001
        logger.exception("Обложка ВК не нарисовалась")
        return False
    if not img:
        logger.warning("Обложка ВК не нарисовалась: пусто (%s)", slot.get("slot"))
        return False
    try:
        sent = await bot.send_photo(chat_id, BufferedInputFile(img, "cover.png"),
                                    caption=_cover_caption(slot), parse_mode=None, reply_markup=_cover_kb())
    except Exception:  # noqa: BLE001
        logger.exception("Не удалось отправить обложку ВК владельцу")
        return False
    calendar_themes.set_pending(chat_id, sent.message_id, slot)
    return True


async def daily_cover_job(bot, force: bool = False):
    """Одна обложка из очереди календаря каждому админу. force — ручной запуск из /covers.
    Утром в 10:00 её запускает планировщик (vk_covers в reminders.setup_scheduler)."""
    if not config.ADMIN_TG_IDS or not social.configured_vk():
        return None
    if not force and calendar_themes.quota_used() >= calendar_themes.COVER_DAILY_LIMIT:
        return None
    slot = calendar_themes.next_needed_cover()
    if not slot:
        return None
    sent_any = False
    for admin in config.ADMIN_TG_IDS:
        try:
            sent_any = await _send_cover(bot, admin, slot) or sent_any
        except Exception:  # noqa: BLE001
            logger.exception("Ошибка отправки обложки ВК")
    if sent_any:
        calendar_themes.bump_quota()
    return slot if sent_any else None


def _cover_link_filter(message: Message) -> bool:
    if not message.chat or not _is_admin(message.chat.id):
        return False
    if calendar_themes.parse_photo_link(message.text or "")[1]:
        return True
    reply = getattr(message, "reply_to_message", None)
    return bool(reply and calendar_themes.get_pending_by_message(message.chat.id, reply.message_id))


async def _vk_gid() -> int | None:
    raw = social.normalize_group(config.VK_GROUP_ID)
    if raw.isdigit():
        return int(raw)
    try:
        async with httpx.AsyncClient(timeout=30) as client:
            return await social.group_numeric_id(client)
    except Exception:  # noqa: BLE001
        return None


@router.message(Command("covers"))
async def cmd_covers(message: Message):
    if not _is_admin(message.chat.id):
        return
    await message.answer(calendar_themes.progress_text(), reply_markup=_covers_kb(), parse_mode=None)


@router.callback_query(F.data == "cv:show")
async def covers_show(callback: CallbackQuery):
    if not _is_admin(callback.message.chat.id):
        await callback.answer()
        return
    await callback.answer()
    await callback.message.edit_text(calendar_themes.progress_text(), reply_markup=_covers_kb(), parse_mode=None)


@router.callback_query(F.data == "cv:next")
async def covers_next(callback: CallbackQuery):
    if not _is_admin(callback.message.chat.id):
        await callback.answer()
        return
    await callback.answer()
    slot = await daily_cover_job(callback.bot, force=True)
    if not slot:
        await callback.message.answer("Нечего генерировать: все слоты заполнены.",
                                      parse_mode=None, reply_markup=_covers_kb())


@router.callback_query(F.data == "cv:redo")
async def covers_redo(callback: CallbackQuery):
    if not _is_admin(callback.message.chat.id):
        await callback.answer()
        return
    slot = calendar_themes.get_pending(callback.message.chat.id)
    if not slot:
        await callback.answer("Нет ожидающего слота", show_alert=True)
        return
    await callback.answer("Перерисовываю…")
    if not await _send_cover(callback.bot, callback.message.chat.id, slot):
        await callback.message.answer("Картинка не получилась. Попробуйте ещё раз.", parse_mode=None)


@router.callback_query(F.data == "cv:skip")
async def covers_skip(callback: CallbackQuery):
    if not _is_admin(callback.message.chat.id):
        await callback.answer()
        return
    slot = calendar_themes.get_pending(callback.message.chat.id)
    if not slot:
        await callback.answer("Нет ожидающего слота", show_alert=True)
        return
    until = calendar_themes.skip_slot(slot["slot"])
    calendar_themes.clear_pending(callback.message.chat.id)
    nxt = calendar_themes.next_needed_cover()
    tail = f" Следующее по плану: «{nxt['title']}»." if nxt else " Больше нечего генерировать."
    await callback.answer()
    await callback.message.answer(f"⏭ Пропустил «{slot['title']}» до {until}.{tail}", parse_mode=None)


@router.message(_cover_link_filter)
async def cover_link(message: Message):
    gid = await _vk_gid()
    reply = getattr(message, "reply_to_message", None)
    res = calendar_themes.save_cover_link(message.chat.id, message.text or "",
                                          reply_message_id=reply.message_id if reply else None, gid=gid)
    await message.answer(res["text"], parse_mode=None)


# ---------- промо-набор «Что умеет Кухонный помощник» (/promocards) ----------

def _promo_dir():
    from pathlib import Path
    folder = Path(config.PROMO_CARDS_DIR).expanduser()
    if not folder.is_absolute():
        folder = Path(__file__).resolve().parent / folder
    return folder


@router.message(Command("promocards"))
async def cmd_promocards(message: Message):
    """Рисует 9 промо-карточек 1200×900, сохраняет их на сервере и присылает владельцу файлами."""
    if not _is_admin(message.chat.id):
        return
    try:
        items = cards.promo_cards()
        folder = _promo_dir()
        folder.mkdir(parents=True, exist_ok=True)
        saved = []
        for item in items:
            path = folder / item["filename"]
            path.write_bytes(item["png"])
            saved.append((path, item))
    except Exception as e:  # noqa: BLE001
        logger.exception("Промо-набор не нарисовался")
        await message.answer(f"😔 Не получилось нарисовать промо-набор: {e}", parse_mode=None)
        return
    await message.answer(f"🖼 Промо-набор «Что умеет Кухонный помощник»: {len(saved)} карточек 1200×900.\n"
                         f"Папка на сервере: {folder}\nПрисылаю файлами без сжатия.", parse_mode=None)
    for path, item in saved:
        try:
            await message.answer_document(BufferedInputFile(path.read_bytes(), path.name),
                                          caption=f"{item['badge']}: {item['title']}", parse_mode=None)
        except Exception:  # noqa: BLE001
            logger.exception("Не удалось отправить промо-карточку %s", path.name)


# ---------- посты о функциях (/postfunc): только по нажатию владельца, по одному ----------

def _func_kb() -> InlineKeyboardMarkup:
    done = social.feature_done()
    b = InlineKeyboardBuilder()
    for key, title, _, _, _ in feature_posts.POSTS:
        mark = "✅ " if key in done else ("🔒 " if not social.feature_open(key) else "")
        b.button(text=mark + title, callback_data=f"sf:v:{key}")
    b.adjust(1)
    return b.as_markup()


@router.message(Command("postfunc"))
async def cmd_postfunc(message: Message):
    if not _is_admin(message.chat.id):
        return
    await message.answer("Посты о функциях. ✅ уже опубликован, 🔒 функция открыта не всем, такой пост лучше отложить. Выберите пост:", reply_markup=_func_kb(), parse_mode=None)


@router.callback_query(F.data.startswith("sf:v:"))
async def func_view(callback: CallbackQuery):
    key = callback.data.split(":", 2)[2]
    if not _is_admin(callback.message.chat.id) or key not in feature_posts.BY_KEY:
        await callback.answer()
        return
    await callback.answer()
    b = InlineKeyboardBuilder()
    b.button(text="✅ Опубликовать", callback_data=f"sf:go:{key}")
    b.button(text="⬅️ К списку", callback_data="sf:l")
    b.adjust(1)
    await callback.message.edit_text(social.feature_text(key)[:3900], reply_markup=b.as_markup(), parse_mode=None, disable_web_page_preview=True)


@router.callback_query(F.data == "sf:l")
async def func_list(callback: CallbackQuery):
    if not _is_admin(callback.message.chat.id):
        await callback.answer()
        return
    await callback.answer()
    await callback.message.edit_text("Посты о функциях. ✅ уже опубликован, 🔒 функция открыта не всем, такой пост лучше отложить. Выберите пост:", reply_markup=_func_kb(), parse_mode=None)


@router.callback_query(F.data.startswith("sf:go:"))
async def func_go(callback: CallbackQuery):
    key = callback.data.split(":", 2)[2]
    if not _is_admin(callback.message.chat.id) or key not in feature_posts.BY_KEY:
        await callback.answer()
        return
    if not (social.configured_vk() or social.configured_tg()):
        await callback.answer("ВКонтакте и Telegram не настроены", show_alert=True)
        return
    await callback.answer()
    await callback.message.edit_reply_markup()               # второе нажатие ничего не опубликует
    res = await social.publish_feature(callback.bot, key)
    lines = ([f"✅ ВКонтакте: запись №{res['vk']} опубликована"] if res["vk"] else []) + (["✅ Telegram: опубликовано"] if res["tg"] else []) + [f"⚠️ {e}" for e in res["errors"]]
    await callback.message.answer("\n".join(lines) or "Некуда публиковать", reply_markup=_func_kb(), parse_mode=None)


# ---------- только для владельца: тестовый аккаунт и партнёры ----------

@router.message(Command("stats"))
async def cmd_stats(message: Message):
    """Воронка и что люди делают: для решений, что улучшать."""
    if _is_admin(message.chat.id):
        await message.answer(analytics.report_text(), parse_mode=None)


@router.message(Command("refund"))
async def cmd_refund(message: Message, command: CommandObject):
    """/refund номер_операции — отметить возврат, сделанный в кабинете платёжного сервиса."""
    if not _is_admin(message.chat.id):
        return
    op = (command.args or "").strip()
    pay = accounts.payment_by_op(op) if op else None
    if not pay:
        await message.answer("Формат: /refund номер_операции из кабинета платёжного сервиса. Такой операции не нашёл.", parse_mode=None)
        return
    if pay["currency"] not in ("RUB", "XTR"):
        await message.answer("Этот платёж уже отмечен как возврат или не является настоящей оплатой.", parse_mode=None)
        return
    token = secrets.token_hex(6)                       # номер операции звёзд длинный и в кнопку не помещается
    accounts.sess_set(f"rf:{token}", {"op": op})
    b = InlineKeyboardBuilder()
    b.button(text="✅ Да, вернуть звёзды" if pay["currency"] == "XTR" else "✅ Да, отметить возврат", callback_data=f"rf:go:{token}")
    b.button(text="Отмена", callback_data="rf:no")
    b.adjust(1)
    await message.answer(f"Операция {op}: {pay['amount']} ₽, пользователь {pay['uid']}, тариф {pay['plan']}.\n\nПодписка сократится на {pay['days']} дн., платёж уйдёт из выручки и расчёта партнёра. "
                         + ("Звёзды бот вернёт сам." if pay["currency"] == "XTR" else "Сами деньги возвращаются в кабинете платёжного сервиса."),
                         reply_markup=b.as_markup(), parse_mode=None)


@router.callback_query(F.data == "rf:no")
async def refund_no(callback: CallbackQuery):
    await callback.answer("Отменил")
    await callback.message.edit_reply_markup()


@router.callback_query(F.data.startswith("rf:go:"))
async def refund_go(callback: CallbackQuery):
    if not _is_admin(callback.message.chat.id):
        await callback.answer()
        return
    rec = accounts.sess_get(f"rf:{callback.data.split(':', 2)[2]}") or {}
    op = rec.get("op") or ""
    pay = accounts.payment_by_op(op) if op else None
    await callback.answer()
    await callback.message.edit_reply_markup()
    if pay and pay["currency"] == "XTR":
        try:                                          # звёзды возвращает сам Telegram по номеру операции; сначала деньги, потом отметка
            await callback.bot.refund_star_payment(user_id=int(pay["uid"]), telegram_payment_charge_id=pay["charge_id"])
        except Exception as e:  # noqa: BLE001
            await callback.message.answer(f"Telegram не вернул звёзды: {str(e)[:200]}. Ничего не отмечено.", parse_mode=None)
            return
    res = accounts.refund_payment(op) if op else None
    if not res:
        await callback.message.answer("Платёж уже отмечен как возврат.", parse_mode=None)
        return
    what = f"{res['amount']} ⭐" if res.get("currency") == "XTR" else f"{res['amount']} ₽"
    accounts.admin_log("owner", "возврат", f"операция {op}, {what}, пользователь {res['uid']}")
    await callback.message.answer(f"✅ Возврат {'сделан' if res.get('currency') == 'XTR' else 'отмечен'}: операция {op}, {what}.", parse_mode=None)


@router.message(Command("testacc"))
async def cmd_testacc(message: Message):
    """Две одноразовые ссылки: чистый гость и чистый вошедший. Для них подписка как будто включена, для остальных людей ничего не меняется."""
    if not _is_admin(message.chat.id):
        return
    site = (config.WEB_APP_URL or "https://menu.ymayaka.ru").rstrip("/")
    guest, acc = secrets.token_urlsafe(16), secrets.token_urlsafe(16)
    accounts.sess_set(f"prev:{guest}", {"mode": "guest", "ts": time.time()})
    accounts.sess_set(f"prev:{acc}", {"mode": "account", "uid": accounts.VK_OFFSET + 9 * 10**11 + int(time.time()) % 10**8, "ts": time.time()})
    await message.answer("🧪 Чистый аккаунт для проверки. Откройте ссылку в режиме инкогнито, она одноразовая и действует час.\n\n"
                         f"Как гость (без входа):\n{site}/?test={guest}\n\nКак новый вошедший пользователь:\n{site}/?test={acc}\n\n"
                         "Подписка включена только для этих аккаунтов. Для других людей ничего не меняется.", parse_mode=None, disable_web_page_preview=True)


def _partner_text(p: dict) -> str:
    s, ln = partners.stats(p), partners.links(p)
    return (f"🤝 Партнёр {p['code']}\nПроцент: {p['share']:g}%\n\nСсылка на сайт: {ln['site']}\nСсылка на бота: {ln['bot']}\nКабинет (личная ссылка): {ln['cabinet']}\n\n"
            f"Переходов: {s['clicks']}, пришло людей: {s['users']}, оплатили: {s['buyers']}, оплаченных подписок сейчас: {s['active']}\n\n"
            f"С прошлой выплаты: {s['unpaid']:g} ₽, налог {p['tax']:g}%: {s['tax']:g} ₽, комиссия платёжного сервиса: {s['fee']:g} ₽\n"
            f"Доля {p['share']:g}%: {s['due']:g} ₽" + (" (можно выплачивать)" if s["ready"] else f" (меньше {partners.MIN_PAYOUT} ₽, переносится)") + f"\nВсего выплачено: {s['paid']:g} ₽\n"
            f"Звёзды: всего {s['stars']}, к выплате {s['stars_due']} ⭐, выплачено {s['stars_paid']} ⭐")


@router.message(Command("partner"))
async def cmd_partner(message: Message, command: CommandObject):
    """/partner код — создать партнёра или посмотреть его ссылки и итоги.
    /partner код tg_id — привязать партнёра к его Telegram id (один раз при подключении): без этого оплата
    по своей же ссылке с левого аккаунта засчитывалась бы ему как привод (баг от 2026-11-11).
    /partner код %70 — создать с процентом или сменить процент существующему (знак % обязателен:
    голый номер остаётся tg_id)."""
    if not _is_admin(message.chat.id):
        return
    parts = (command.args or "").strip().split()
    code = parts[0] if parts else ""
    pct = None
    if len(parts) == 2 and parts[1].startswith("%"):
        raw = parts[1][1:]
        if not raw.isdigit() or not 0 <= int(raw) <= 100:
            return await message.answer("Процент: /partner код %70 (от 0 до 100).", parse_mode=None)
        pct = int(raw)
    try:
        prev = partners.get(code)
        p = partners.ensure(code, pct)
    except ValueError as e:
        return await message.answer(f"Формат: /partner код [tg_id|%процент]. {e}", parse_mode=None)
    note = ""
    if pct is not None:
        old = prev["share"] if prev else p["share"]
        if old != pct:
            partners.set_share(code, pct)
            accounts.admin_log("owner", "процент партнёра", f"{code}: {old:g} → {pct}")
        p = partners.get(code)
    elif len(parts) == 2:
        if not parts[1].isdigit():
            return await message.answer("tg_id должен быть числом. Процент пишется со знаком %: %70.", parse_mode=None)
        partners.set_owner(code, parts[1])
        p = partners.get(code)
        note = f"\n\n🔒 Привязан к tg_id {parts[1]} — оплата с этого id по его же ссылке не даст ему комиссию."
    await message.answer(_partner_text(p) + note, parse_mode=None, disable_web_page_preview=True)


@router.message(Command("partnerpaid"))
async def cmd_partner_paid(message: Message, command: CommandObject):
    """/partnerpaid код — рубли выплачены. /partnerpaid код всё — выплатить меньше минимума. /partnerpaid код звёзды — звёзды выплачены."""
    if not _is_admin(message.chat.id):
        return
    parts = (command.args or "").split()
    p = partners.get(parts[0]) if parts else None
    if not p or len(parts) > 2 or (len(parts) == 2 and parts[1] not in ("всё", "все", "звёзды", "звезды")):
        await message.answer("Формат: /partnerpaid код. Меньше минимума: /partnerpaid код всё. Звёзды: /partnerpaid код звёзды", parse_mode=None)
        return
    if len(parts) == 2 and parts[1] in ("звёзды", "звезды"):
        n = partners.settle_stars(p["code"])
        note = f"✅ Отмечено: {n} ⭐" if n > 0 else "Звёзд к выплате нет."
    else:
        s = partners.stats(p)
        if s["due"] <= 0:
            note = "Выплачивать нечего."
        elif not s["ready"] and len(parts) == 1:
            note = f"Накоплено {s['due']:g} ₽, это меньше {partners.MIN_PAYOUT} ₽: сумма переносится. Если всё же выплатили: /partnerpaid {p['code']} всё"
        else:
            note = f"✅ Отмечена выплата: {partners.settle(p['code']):g} ₽"
    await message.answer(note + "\n\n" + _partner_text(p), parse_mode=None, disable_web_page_preview=True)


@router.message(Command("postvk"))
async def cmd_postvk(message: Message):
    if not _is_admin(message.chat.id):
        return
    if not (social.configured_vk() or social.configured_tg()):
        await message.answer("ВКонтакте и канал не настроены. Добавьте VK_GROUP_ID и VK_GROUP_TOKEN (или TG_CHANNEL_ID) "
                             "в .env на сервере, подробности в KEYS.md.", parse_mode=None)
        return
    wait = await message.answer("⏳ Придумываю рецепт дня…", parse_mode=None)
    await _draft(message.bot, message.chat.id)
    await wait.delete()


@router.callback_query(F.data == "soc:next")
async def next_recipe(callback: CallbackQuery):
    if not _is_admin(callback.message.chat.id):
        await callback.answer()
        return
    draft = accounts.sess_get(f"soc:draft:{callback.message.chat.id}") or {}
    await callback.answer("Придумываю другой…")
    await callback.message.edit_reply_markup()
    await _draft(callback.bot, callback.message.chat.id, draft.get("variant", 0) + 1)


@router.callback_query(F.data == "soc:no")
async def cancel(callback: CallbackQuery):
    _images.pop(callback.message.chat.id, None)
    await callback.answer("Отменил")
    await callback.message.edit_reply_markup()


@router.callback_query(F.data == "soc:img")
async def draw(callback: CallbackQuery):
    chat_id = callback.message.chat.id
    if not _is_admin(chat_id):
        await callback.answer()
        return
    draft = accounts.sess_get(f"soc:draft:{chat_id}")
    if not draft or not draft.get("text"):
        await callback.answer("Черновик устарел, вызовите /postvk ещё раз", show_alert=True)
        return
    await callback.answer()
    await _send_image(callback.bot, chat_id, draft)


async def _publish(callback: CallbackQuery, with_image: bool) -> None:
    chat_id = callback.message.chat.id
    if not _is_admin(chat_id):
        await callback.answer()
        return
    draft = accounts.sess_get(f"soc:draft:{chat_id}")
    img = _images.get(chat_id) if with_image else None
    if not draft or not draft.get("text") or (with_image and not img):
        await callback.answer("Черновик устарел, вызовите /postvk ещё раз", show_alert=True)
        return
    await callback.answer()
    await callback.message.edit_reply_markup()
    accounts.sess_set(f"soc:draft:{chat_id}", {})          # второе нажатие ничего не опубликует
    _images.pop(chat_id, None)
    res = await social.publish(callback.bot, draft["title"], draft["text"], img, draft.get("body"), draft.get("section"),
                               products=draft.get("products"), method=draft.get("method"))
    lines = []
    if res["vk"]:
        lines.append(f"✅ ВКонтакте: запись №{res['vk']} опубликована")
    if res["tg"]:
        lines.append("✅ Telegram-канал: опубликовано")
    lines += [f"⚠️ {e}" for e in res["errors"]]
    await callback.message.answer("\n".join(lines) or "Некуда публиковать", parse_mode=None)


@router.callback_query(F.data == "soc:go")
async def go(callback: CallbackQuery):
    await _publish(callback, with_image=False)


@router.callback_query(F.data == "soc:goimg")
async def go_with_image(callback: CallbackQuery):
    await _publish(callback, with_image=True)
