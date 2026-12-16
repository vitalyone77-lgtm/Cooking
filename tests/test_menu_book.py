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

print("ИТОГ:", "ВСЁ ОК" if not fails else "ПРОВАЛЕНО: " + ", ".join(fails))
sys.exit(1 if fails else 0)
