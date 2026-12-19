"""
Напоминание тем, кто пропал: раз в день проверяем, кто давно не заходил, и предлагаем новый рецепт
по сохранённым параметрам. Не каждый день — только после config.REMINDER_GAPS дней тишины (по умолчанию
первое через 4 дня, второе ещё через 6), дальше молчим до следующего визита.
В сообщении — только название и время; кнопки: «Готовить» (полный рецепт), «Найти другое» (анкета), «Выключить напоминания».
"""
import asyncio
import logging
import random
import time

from aiogram import Bot, Dispatcher
from aiogram.exceptions import TelegramForbiddenError
from aiogram.types import InlineKeyboardButton, InlineKeyboardMarkup
from aiogram.utils.keyboard import InlineKeyboardBuilder
from apscheduler.schedulers.asyncio import AsyncIOScheduler
from apscheduler.triggers.cron import CronTrigger

import config
import usage
import profile_ctx
import book
from ai import generate_recipe
from search import search_recipes, format_results_for_prompt
from shopping import extract_shopping_terms, extract_dish_title
from storage import get_all_users, save_last_request, save_reminder_recipe, push_reminder_history

logger = logging.getLogger(__name__)


def reminder_kb() -> InlineKeyboardMarkup:
    b = InlineKeyboardBuilder()
    b.button(text="🍳 Готовить", callback_data="reminder:cook")
    b.button(text="🔍 Найти другое", callback_data="reminder:next")
    b.button(text="🔕 Выключить напоминания", callback_data="reminder:off")
    b.adjust(2, 1)
    return b.as_markup()


# Вступление по номеру напоминания (1 — первое после паузы, 2 — последнее)
REMINDER_INTROS = {1: "👋 Давно не виделись! Вот идея, что приготовить —",
                   2: "👋 Подобрал для вас идею, что приготовить —"}
# Тип блюда на сегодня — по кругу случайно, чтобы напоминания не предлагали каждый день похожее
VARIETY_HINTS = ["суп", "рагу или тушёное блюдо", "запеканка", "сытный салат", "каша или блюдо из крупы",
                 "паста или лапша", "котлеты или тефтели", "блюдо из яиц", "блюдо из бобовых",
                 "блюдо из овощей", "блюдо из рыбы", "блюдо из птицы", "блюдо из мяса", "плов или ризотто"]
_PARALLEL = 3            # одновременно готовим рецепты для 3 пользователей (не перегружаем ИИ и поиск)
_PER_USER_TIMEOUT = 150  # секунд на одного пользователя: поиск + ИИ


def recipe_teaser(recipe_text: str, n: int = 1) -> str:
    """Короткое превью рецепта: строка с названием (🍽) и строка «⏱ Время | 👥 Порций | 🔥 Способ»."""
    lines = [ln.strip() for ln in recipe_text.splitlines() if ln.strip()]
    title = next((ln for ln in lines if ln.startswith("🍽")), lines[0] if lines else "")
    meta = next((ln for ln in lines if ln.startswith("⏱")), "")
    return "\n\n".join(x for x in (REMINDER_INTROS.get(n, REMINDER_INTROS[1]), title, meta) if x)


async def _remind_one(bot: Bot, chat_id: int, data: dict, n: int = 1) -> None:
    # Прошлые параметры, но без названия прошлого блюда — иначе ИИ снова предложит то же самое
    search_data = {k: v for k, v in data.items()
                   if k not in ("reminders_off", "reminder_recipe", "reminder_history", "dish_title")}
    search_data["preferred"] = ""
    history = data.get("reminder_history") or []
    recent_hints = {h.get("hint") for h in history[-5:]}
    hint = random.choice([h for h in VARIETY_HINTS if h not in recent_hints] or VARIETY_HINTS)
    gen_data = dict(search_data, variety_hint=hint,
                    avoid_titles=[h["title"] for h in history if h.get("title")] + ([data["dish_title"]] if data.get("dish_title") else []))

    search_query, results = await search_recipes(gen_data)
    recipe_text = await generate_recipe(gen_data, search_query, format_results_for_prompt(results))
    recipe_text, terms = extract_shopping_terms(recipe_text)

    if not recipe_text.strip() or recipe_text.startswith("😔"):
        # ИИ недоступен — короткое напоминание без рецепта, чем ничего или текст ошибки
        await bot.send_message(
            chat_id, "👋 Давно не виделись! Как насчёт приготовить что-нибудь новое?",
            reply_markup=InlineKeyboardBuilder().button(text="🍳 Подобрать рецепт", callback_data="menu:open").as_markup(),
        )
        return

    title = extract_dish_title(recipe_text)
    book.add(search_data, title, recipe_text, terms)      # рецепт из напоминания тоже пополняет книгу
    save_last_request(chat_id, search_data, title)
    push_reminder_history(chat_id, title, hint)
    # Полный рецепт храним в файле (переживёт перезапуск бота) и показываем по кнопке «Готовить»
    save_reminder_recipe(chat_id, recipe_text, terms)
    await bot.send_message(chat_id, recipe_teaser(recipe_text, n), reply_markup=reminder_kb())


async def send_daily_reminders(bot: Bot, dp: Dispatcher):
    users = {cid: d for cid, d in get_all_users().items() if d.get("cuisine") and not d.get("reminders_off")}
    # только тем, кто пропал на config.REMINDER_GAPS дней (и не больше len(gaps) раз подряд)
    due = {}
    for cid, d in users.items():
        n = usage.reminder_due(int(cid), config.REMINDER_GAPS)
        if n:
            due[cid] = (d, n)
    if not due:
        logger.info("Напоминания: некому отправлять")
        return
    sem = asyncio.Semaphore(_PARALLEL)

    async def guarded(chat_id: int, data: dict, n: int):
        async with sem:
            if usage.cap_reached():          # дневной запас генераций исчерпан — напоминание уйдёт завтра
                return
            usage.log("reminder", chat_id, "reminder")
            profile_ctx.set_user(chat_id)
            profile_ctx.set_avoid((data or {}).get("excluded"))     # исключения из последнего запроса (у каждой задачи gather свой контекст)
            try:
                await asyncio.wait_for(_remind_one(bot, chat_id, data, n), timeout=_PER_USER_TIMEOUT)
                usage.mark_reminded(chat_id, n)
            except TelegramForbiddenError:
                usage.mark_reminded(chat_id, len(config.REMINDER_GAPS))   # заблокировал бота — больше не пытаемся
                logger.info("Напоминание %s: пользователь заблокировал бота", chat_id)
            except Exception as e:  # noqa: BLE001 — один пользователь не должен ломать рассылку остальным
                usage.mark_reminded(chat_id, n)      # одна попытка на этап: иначе сбой доставки оплачивал бы генерацию каждый день (аудит 15.11.2026)
                logger.warning("Не удалось отправить напоминание %s: %r", chat_id, e)

    await asyncio.gather(*(guarded(int(cid), data, n) for cid, (data, n) in due.items()))
    logger.info("Напоминания разосланы: %d пользователей", len(due))


def setup_scheduler(bot: Bot, dp: Dispatcher) -> AsyncIOScheduler:
    scheduler = AsyncIOScheduler(timezone=config.REMINDER_TIMEZONE)
    if config.REMINDER_ENABLED:           # флаг отключает только напоминания, остальное расписание работает всегда (аудит 15.11.2026)
        scheduler.add_job(
            send_daily_reminders,
            trigger=CronTrigger(hour=config.REMINDER_HOUR, minute=config.REMINDER_MINUTE),
            args=[bot, dp],
            id="daily_reminder",
            replace_existing=True,
        )
    # тревоги админу: 80% дневного потолка, мало денег на DeepSeek
    import alerts
    scheduler.add_job(alerts.check, trigger=CronTrigger(minute=7), args=[bot], id="admin_alerts", replace_existing=True)
    # «рецепт дня» в сообщество ВК и канал (публикует сам только при SOCIAL_AUTOPOST=true)
    import social
    scheduler.add_job(social.weekly_feature_job, trigger=CronTrigger(day_of_week=config.SOCIAL_FEATURE_DAY, hour=config.SOCIAL_FEATURE_HOUR, minute=0),
                      args=[bot], id="social_weekly_feature", replace_existing=True)
    scheduler.add_job(social.daily_job, trigger=CronTrigger(hour=config.SOCIAL_POST_HOUR, minute=config.SOCIAL_POST_MINUTE),
                      args=[bot], id="social_daily", replace_existing=True)
    # утренняя обложка ВК владельцу (одна в день, как договаривались); вручную — из /covers
    import bot_social
    scheduler.add_job(bot_social.daily_cover_job, trigger=CronTrigger(hour=10, minute=0),
                      args=[bot], id="vk_covers", replace_existing=True)
    scheduler.add_job(trial_nudge_job, trigger=CronTrigger(hour=12, minute=30), args=[bot], id="trial_nudge", replace_existing=True)
    import referrals
    import partners
    import stars_rate
    scheduler.add_job(stars_rate.job, trigger=CronTrigger(hour=12, minute=5), args=[bot], id="stars_rate", replace_existing=True)
    scheduler.add_job(referrals.job, trigger=CronTrigger(minute="*/10"), args=[bot], id="friend_rewards", replace_existing=True)
    scheduler.add_job(partners.monthly_reminder, trigger=CronTrigger(day=1, hour=10, minute=0), args=[bot], id="partner_payouts", replace_existing=True)
    # недельные задания по продвижению владельцу (понедельник утром)
    import bot_promo
    scheduler.add_job(bot_promo.weekly_job, trigger=CronTrigger(day_of_week="mon", hour=10, minute=0),
                      args=[bot], id="promo_weekly", replace_existing=True)
    import digest
    scheduler.add_job(digest.job, trigger=CronTrigger(day_of_week="sun", hour=18, minute=0), args=[bot], id="weekly_digest", replace_existing=True)
    scheduler.start()
    logger.info(
        f"Напоминания пропавшим (паузы {config.REMINDER_GAPS} дн.): проверка в {config.REMINDER_HOUR:02d}:{config.REMINDER_MINUTE:02d} "
        f"({config.REMINDER_TIMEZONE})"
    )
    return scheduler


async def trial_nudge_job(bot) -> None:
    """Пробный период: за 2 дня до конца и после конца по одному сообщению. Только при включённой подписке и только в Telegram."""
    import accounts
    import plans
    if not plans.paywall():
        return
    now = time.time()
    rows = accounts._q("SELECT uid, until FROM subs WHERE source='trial' AND until > ? AND until < ?", (now - 3 * 86400, now + 2 * 86400), all_=True)
    for uid, until in rows:
        if not str(uid).isdigit() or int(uid) >= accounts.VK_OFFSET:
            continue
        ended = until <= now
        key = f"nudge:{'end' if ended else 'soon'}:{uid}"
        if accounts.sess_get(key):
            continue
        accounts.sess_set(key, {"ts": now})
        accounts.sess_mark_forever(key)
        name = plans.PREMIUM_NAME
        text = (f"Пробный период удобных функций закончился. Рецепты и книга остаются доступны с месячными лимитами. "
                f"Если проект был полезен, его можно поддержать — вернутся план на 3 дня, PDF и больше рецептов в месяц." if ended else
                f"Пробный период удобных функций закончится {time.strftime('%d.%m', time.localtime(until))}. "
                "Если функции пригодились, проект можно поддержать заранее, срок сложится.")
        kb = InlineKeyboardMarkup(inline_keyboard=[[InlineKeyboardButton(text="💛 Поддержать", callback_data="pf:sub")]])
        try:
            await bot.send_message(int(uid), text, reply_markup=kb, parse_mode=None)
            usage.event("nudge_end" if ended else "nudge_soon", uid)
        except Exception as e:  # noqa: BLE001 — человек мог заблокировать бота
            logger.info("Сообщение о пробном периоде %s не ушло: %r", uid, e)
