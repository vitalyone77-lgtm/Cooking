"""Меню на день, план на неделю и напоминания пополняют общую книгу рецептов.

Баг 15.12.2026: «Пикша, тушённая с овсянкой и морковью» из меню на день не нашлась в книге.
book.add стоял только в запасной независимой генерации (day_menu._generate_one_meal), а основной
путь — совместная генерация одним вызовом — и план на неделю книгу не пополняли; рецепты из
напоминаний тоже не попадали в книгу.
"""
import asyncio
import os
import sys
from pathlib import Path

PROJ = "/tmp/ct"
os.chdir(PROJ)
sys.path.insert(0, PROJ)
for f in ("usage_mb.db", "accounts_mb.db", "accounts_mb.db-wal", "accounts_mb.db-shm", "day_menu_mb.json"):
    if os.path.exists(PROJ + "/" + f):
        os.remove(PROJ + "/" + f)
os.environ["USAGE_DB"] = PROJ + "/usage_mb.db"
os.environ["ACCOUNTS_DB"] = PROJ + "/accounts_mb.db"

import accounts
import book
import day_menu
import week_menu
import reminders

accounts._conn()
day_menu.DAY_MENU_FILE = Path(PROJ) / "day_menu_mb.json"

fails = []


def check(n, c, x=""):
    print(("PASS " if c else "FAIL ") + n + ("" if c else f"  [{x}]"))
    if not c:
        fails.append(n)


def recipe(title, minutes=25, kcal=350, protein=24, food="Курица — 200 г\n- Гречка — 80 г", servings=2):
    return (f"🍽 {title}\n\n⏱ Время: {minutes} мин | 👥 Порций: {servings} | 🔥 Способ: Плита\n\n"
            f"Калорийность: {kcal} ккал | Б: {protein} г | Ж: 9 г | У: 36 г\n\n*Продукты:*\n- {food}\n\n"
            "*Инструкция:*\n1. Подготовьте продукты и разогрейте сковороду.\n"
            "2. Обжарьте основной продукт до готовности и подавайте горячим.\n"
            "3. Проверьте готовность самостоятельно: прожарка зависит от плиты и толщины кусков. Приятного аппетита!\n\n"
            + "Подробности приготовления. " * 6)


DATA = {"cuisine": "classic", "macro_goal": "", "preferred": "", "excluded": "", "time": "30 мин", "servings": 2,
        "portion": "normal", "appliance": ["stove"], "appliance_labels": ["Плита"]}


def book_titles():
    return [r[0] for r in accounts._q("SELECT title FROM book ORDER BY id", all_=True)]


async def no_info(meal_keys, base):
    return [{"meal_key": k, "label": k, "search": ""} for k in meal_keys]


# ---- меню на день: основной путь (совместная генерация одним вызовом) ----
day_menu.prepare_meals_info = no_info
day_menu.build_day_menu_user_prompt = lambda info, base: "меню"
COMBINED = day_menu.DAY_MENU_BLOCK_DELIMITER.join([
    recipe("Овсянка с яблоком и корицей", 10, 280, 10, "Овсянка — 60 г\n- Яблоко — 1 шт")
    + "\nПРОДУКТЫ_СПИСОК: овсянка, яблоко",
    recipe("Пикша, тушённая с овсянкой и морковью", 30, 405, 30, "Филе пикши — 120 г\n- Овсяные хлопья — 30 г")
    + "\nПРОДУКТЫ_СПИСОК: пикша, овсянка",
])


async def combined_llm(messages, max_tokens=0):
    return COMBINED


day_menu.call_llm_with_fallback = combined_llm
asyncio.run(day_menu.generate_day_menu(555001, ["breakfast", "dinner"], DATA))
titles = book_titles()
check("меню на день (совместная генерация): завтрак в книге", "Овсянка с яблоком и корицей" in titles, str(titles))
check("меню на день (совместная генерация): ужин в книге",
      "Пикша, тушённая с овсянкой и морковью" in titles, str(titles))
check("меню на день: в книге ровно два блюда меню", len(titles) == 2, str(titles))
check("меню на день: само меню сохранено как раньше",
      ((day_menu._load_menu(555001) or {}).get("meals", {}).get("dinner") or {}).get("ok") is True)

asyncio.run(day_menu.generate_day_menu(555002, ["breakfast", "dinner"], DATA))
check("то же меню второй раз — без дублей в книге", len(book_titles()) == 2, str(book_titles()))

# ---- меню на день: запасной путь (совместная генерация упала — блюда по одному) ----


async def broken_combined(messages, max_tokens=0):
    raise RuntimeError("модель не ответила")


async def fake_search(data):
    return "запрос", []


async def fake_recipe(data, query, results_text):
    if (data.get("preferred") or "").startswith("Ужин"):
        return recipe("Котлеты из индейки с гречкой", 35, 390, 32, "Индейка — 150 г\n- Гречка — 70 г") + "\nПРОДУКТЫ_СПИСОК: индейка, гречка"
    return recipe("Омлет с сыром", 10, 300, 20, "Яйца — 2 шт\n- Сыр — 40 г") + "\nПРОДУКТЫ_СПИСОК: яйца, сыр"


day_menu.call_llm_with_fallback = broken_combined
day_menu.search_recipes = fake_search
day_menu.generate_recipe = fake_recipe
asyncio.run(day_menu.generate_day_menu(555003, ["breakfast", "dinner"], DATA))
titles = book_titles()
check("запасной путь: завтрак в книге", "Омлет с сыром" in titles, str(titles))
check("запасной путь: ужин в книге", "Котлеты из индейки с гречкой" in titles, str(titles))
check("запасной путь: по одному экземпляру каждого блюда",
      titles.count("Омлет с сыром") == 1 and titles.count("Котлеты из индейки с гречкой") == 1, str(titles))

# ---- план на несколько дней: блюда собранного дня тоже в книге ----
W = 990077


async def week_llm(messages, max_tokens=0):
    return recipe("Куриное филе с гречкой и овощами", 25, 420, 36, "Курица — 150 г\n- Гречка — 70 г") + "\nПРОДУКТЫ_СПИСОК: курица, гречка"


week_menu.build_day_menu_user_prompt = lambda info, base: "меню"
week_menu.call_llm_with_fallback = week_llm
week_menu._save(W, {"base_data": DATA, "meal_keys": ["dinner"], "days_total": 3,
                    "inventory": {"курица": 600, "гречка": 300}, "inventory_initial": {"курица": 600, "гречка": 300},
                    "basket_text": "корзина", "history_titles": [], "days": {}, "current_day": 1, "progress_index": 0})
asyncio.run(week_menu._generate_day(W, week_menu._load(W)))
titles = book_titles()
check("план на неделю: блюдо дня в книге", "Куриное филе с гречкой и овощами" in titles, str(titles))
check("план на неделю: день сохранён как раньше", "1" in ((week_menu._load(W) or {}).get("days") or {}))


# ---- напоминание с рецептом тоже пополняет книгу ----
class FakeBot:
    def __init__(self):
        self.sent = []

    async def send_message(self, chat_id, text, reply_markup=None):
        self.sent.append(text)


async def rem_search(data):
    return "запрос", []


async def rem_recipe(data, query, results_text):
    return recipe("Творожная запеканка с яблоком", 40, 300, 25, "Творог — 200 г\n- Яблоко — 1 шт") + "\nПРОДУКТЫ_СПИСОК: творог, яблоко"


reminders.search_recipes = rem_search
reminders.generate_recipe = rem_recipe
reminders.save_last_request = lambda *a, **k: None
reminders.save_reminder_recipe = lambda *a, **k: None
reminders.push_reminder_history = lambda *a, **k: None
bot = FakeBot()
asyncio.run(reminders._remind_one(bot, 555010, dict(DATA, reminder_history=[])))
titles = book_titles()
check("напоминание: рецепт в книге", "Творожная запеканка с яблоком" in titles, str(titles))
check("напоминание: сообщение пользователю по-прежнему уходит",
      len(bot.sent) == 1 and "Творожная запеканка с яблоком" in bot.sent[0], str(bot.sent))

# ---- меню и план из книги (без ИИ и без лимита) ----
import config
import plans
import usage
import bot_profile

book.add(DATA, "Суп гороховый с курицей", recipe("Суп гороховый с курицей", 40, 320, 22, "Горох — 150 г\n- Курица — 200 г"), ["горох", "курица"])
config.PAYWALL_ENABLED = False
plans.reload()

_no_ai = []


def boom_llm(messages, **kw):
    _no_ai.append(1)
    raise AssertionError("ИИ не должен вызываться при сборе из книги")


day_menu.call_llm_with_fallback = boom_llm
week_menu.call_llm_with_fallback = boom_llm
UID_B = 555020
res = day_menu.from_book(UID_B, ["breakfast", "lunch", "dinner"], DATA)
saved = day_menu._load_menu(UID_B) or {}
meals = saved.get("meals") or {}
check("меню из книги: все приёмы пищи собраны", set(meals) == {"breakfast", "lunch", "dinner"}
      and all((meals[k] or {}).get("ok") and (meals[k] or {}).get("text") for k in meals), str(meals)[:300])
check("меню из книги: блюда действительно из книги",
      all(m.get("title") in book_titles() for m in meals.values()), str([m.get("title") for m in meals.values()]))
check("меню из книги: рецепты разных приёмов не повторяются",
      len({(meals[k] or {}).get("title") for k in meals}) == 3, str([m.get("title") for m in meals.values()]))
check("меню из книги: без ИИ и без списания лимита", not _no_ai and usage.used(UID_B, "daymenu") == 0,
      f"ai={len(_no_ai)} used={usage.used(UID_B, 'daymenu')}")
view = day_menu.build_summary_view(UID_B)
check("меню из книги: показывает обычный экран меню", bool(view) and "меню на день" in view[0].lower(), str(view)[:120])

W2 = 555021
wres = week_menu.from_book(W2, ["breakfast", "dinner"], 3, DATA)
wstate = week_menu._load(W2) or {}
wdays = wstate.get("days") or {}
check("план из книги: собраны все дни и приёмы пищи", set(wdays) == {"1", "2", "3"}
      and all(set((wdays[d].get("meals") or {})) == {"breakfast", "dinner"} for d in wdays), str(list(wdays))[:200])
check("план из книги: сохранены названия и тексты блюд", all(
    (m or {}).get("title") and (m or {}).get("text") for d in wdays.values() for m in (d.get("meals") or {}).values()))
wview = week_menu.build_status_view(W2)
check("план из книги: открывается обычный экран плана", bool(wview) and "План" in wview[0], str(wview)[:120])
check("план из книги: без ИИ и без списания лимита", not _no_ai and usage.used(W2, "week") == 0 and bool(wres.get("days")))

try:
    day_menu.from_book(555022, ["breakfast", "lunch"], {**DATA, "excluded": "суп"})
    _missing_err = ""
except ValueError as e:
    _missing_err = str(e)
check("меню из книги: если в книге нет блюда — понятный текст", "В книге пока нет рецептов" in _missing_err, _missing_err)

# ---- клавиатуры отказов: книга и сбор из книги ----
config.PAYWALL_ENABLED = True
config.TRIAL_DAYS = 0
config.FREE_MONTHLY_POOL = 0
config.LIMITS_FREE = "recipe=1/m,daymenu=1/m,week=1/m,missing=1/m,photo=1/m,label=1/m,voice=1/m,foodai=1/m"
plans.reload()
FREE_U = 555030
PREMIUM_U = 555031
accounts.grant_days(PREMIUM_U, 10, "promo:TEST")
kf = bot_profile.upsell_kb(FREE_U, "daymenu")
kfs = [x.callback_data for r in kf.inline_keyboard for x in r]
check("отказ daymenu: кнопки «собрать из книги» и «книга рецептов»", "daymenu:frombook" in kfs and "book:open" in kfs, str(kfs))
check("отказ daymenu: бесплатному — поддержать проект/пробный", "pf:sub" in kfs, str(kfs))
kp = bot_profile.upsell_kb(PREMIUM_U, "week")
kps = [x.callback_data for r in kp.inline_keyboard for x in r]
check("отказ week: платному — тоже книга и сбор из книги, без апсейла",
      "weekmenu:frombook" in kps and "book:open" in kps and "pf:sub" not in kps, str(kps))
kr = bot_profile.upsell_kb(FREE_U, "recipe")
krs = [x.callback_data for r in kr.inline_keyboard for x in r]
check("отказ recipe: книга рецептов есть, кнопки сбора меню нет", "book:open" in krs and "daymenu:frombook" not in krs, str(krs))
rid, why = usage.try_spend(FREE_U, "recipe", "bot")
rid2, why2 = usage.try_spend(FREE_U, "recipe", "bot")
check("отказ по лимиту: напоминает про книгу и поддержку",
      rid2 is None and "Книгу рецептов" in why2 and "поддержать" in why2, why2)
config.PAYWALL_ENABLED = False
plans.reload()

print("ИТОГ:", "ВСЁ ОК" if not fails else "ПРОВАЛЕНО: " + ", ".join(fails))
sys.exit(1 if fails else 0)
