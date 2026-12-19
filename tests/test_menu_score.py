"""Оценка полезности рациона A–E (меню на день / план): эвристика без ИИ и строка на экранах."""
import os
import sys

PROJ = "/tmp/ct"
os.chdir(PROJ)
sys.path.insert(0, PROJ)
for f in ("usage_ms.db", "accounts_ms.db", "accounts_ms.db-wal", "accounts_ms.db-shm"):
    if os.path.exists(PROJ + "/" + f):
        os.remove(PROJ + "/" + f)
os.environ["USAGE_DB"] = PROJ + "/usage_ms.db"
os.environ["ACCOUNTS_DB"] = PROJ + "/accounts_ms.db"

import accounts
import day_menu
import menu_score
import week_menu

fails = []


def check(n, c, x=""):
    print(("PASS " if c else "FAIL ") + n + ("" if c else f"  [{x}]"))
    if not c:
        fails.append(n)


healthy = menu_score.score_texts([
    "Куриное филе с гречкой и овощами: курица, гречка, морковь, кабачок",
    "Овсянка с яблоком: овсяные хлопья, яблоко, корица",
])
check("полезный рацион: оценка A или B, без ИИ", healthy["letter"] in ("A", "B") and healthy["avg"] > 1.5, str(healthy))
check("полезный рацион: добрая подпись и формат строки", healthy["line"].startswith("🥗 Оценка полезности рациона: ")
      and healthy["letter"] in healthy["line"] and len(healthy["title"]) > 10, healthy["line"])
fast = menu_score.score_texts([
    "Бургер с картофелем фри и сладкой газировкой: булочка, котлета, майонез, сахар",
    "Шоколадный торт с кремом: сахар, шоколад, сливки, мука",
])
check("фастфуд и сладости: оценка D или E", fast["letter"] in ("D", "E"), str(fast))
check("оценка детерминирована и пустой список не ломает", menu_score.score_texts([]) is None
      and menu_score.score_texts(["Курица с гречкой"]) == menu_score.score_texts(["Курица с гречкой"]))
cookie = menu_score.score_texts(["Печенье с чаем: мука, сахар, печенье"])
check("печенье не засчитывается как белок (печень) и получает D/E", cookie["letter"] in ("D", "E") and cookie["avg"] < 0, str(cookie))

# экран меню на день
UID = 910001
day_menu._save_menu(UID, {"order": ["breakfast", "dinner"], "base_data": {}, "shopping_terms": [],
                          "meals": {
                              "breakfast": {"title": "Овсянка с яблоком", "ok": True,
                                            "text": "🍽 Овсянка с яблоком\n\nОвсяные хлопья, яблоко"},
                              "dinner": {"title": "Курица с гречкой и овощами", "ok": True,
                                         "text": "🍽 Курица с гречкой и овощами\n\nКурица, гречка, морковь, кабачок"}}})
view = day_menu.build_summary_view(UID)
check("меню на день: строка оценки полезности на экране", bool(view) and "Оценка полезности рациона:" in view[0]
      and "🥗" in view[0], (view or [""])[0][:200])

# экран плана на 3 дня
W = 910002
week_menu._save(W, {"base_data": {}, "meal_keys": ["breakfast", "dinner"], "days_total": 1, "inventory": {},
                    "inventory_initial": {}, "basket_text": "", "history_titles": [], "current_day": 1,
                    "progress_index": 0, "days": {"1": {"order": ["breakfast", "dinner"], "shopping_message": "",
                                                         "shopping_terms": [], "meals": {
                                                             "breakfast": {"title": "Овсянка с яблоком",
                                                                           "text": "Овсяные хлопья, яблоко"},
                                                             "dinner": {"title": "Курица с гречкой",
                                                                        "text": "Курица, гречка, овощи"}}}}})
wview = week_menu.build_status_view(W)
check("план: строка оценки полезности на экране", bool(wview) and "Оценка полезности рациона:" in wview[0]
      and "🥗" in wview[0], (wview or [""])[0][:200])

print("\nИТОГ:", "ВСЁ ОК" if not fails else "ПРОВАЛЕНО: " + ", ".join(fails))
sys.exit(1 if fails else 0)
