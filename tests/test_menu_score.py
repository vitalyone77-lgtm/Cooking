"""Оценка полезности рациона A–E (меню на день / план): эвристика без ИИ и строка на экранах."""
import datetime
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
import bot_diary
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

# дневник питания: та же оценка A–E в боте и на сайте
from fastapi.testclient import TestClient
import web_api

DUI = 910010
accounts.consent_set(DUI)
accounts.goals_set(DUI, feats=["diary"])
empty_view, _ = bot_diary.diary_view(DUI)
check("дневник без записей: оценки нет", "Оценка полезности рациона" not in empty_view, empty_view[:200])
accounts.diary_add(DUI, "Куриное филе с гречкой и овощами", 450, 35, 12, 40, "list")
accounts.diary_add(DUI, "Овсянка с яблоком", 300, 9, 6, 50, "list")
dsc = menu_score.score_texts(["Куриное филе с гречкой и овощами", "Овсянка с яблоком"])
dtext, _ = bot_diary.diary_view(DUI)
dlines = dtext.splitlines()
bi = next((i for i, ln in enumerate(dlines) if ln.startswith("Б ")), -1)
check("дневник: после полезных записей оценка A/B строкой после Б/Ж/У",
      dsc["letter"] in ("A", "B") and bi >= 0 and bi + 1 < len(dlines) and dlines[bi + 1] == dsc["line"]
      and dlines[bi + 1].startswith("🥗 Оценка полезности рациона: "), f"{dsc} / {dlines[bi:bi + 3]}")

with TestClient(web_api.app) as cl:
    dev = cl.post("/api/device").json()["device"]
    hdr = {"X-Device": dev}
    accounts.use_link_code(cl.post("/api/link/start", headers=hdr).json()["code"], DUI)
    dj = cl.get("/api/diary?days=7", headers=hdr).json()
    check("сайт: /api/diary отдаёт score с подписью", (dj.get("score") or {}).get("letter") in ("A", "B")
          and (dj.get("score") or {}).get("line", "").startswith("🥗 Оценка полезности рациона: "), str(dj.get("score"))[:200])
    deleted = None
    for it in accounts.diary_day(DUI)["items"]:
        deleted = cl.delete(f"/api/diary/{it['id']}", headers=hdr)
    dj_empty = cl.get("/api/diary?days=7", headers=hdr).json()
    check("дневник: DELETE возвращает score=None, после удаления записей score снова None",
          deleted is not None and deleted.status_code == 200 and deleted.json()["diary"].get("score") is None
          and dj_empty.get("score") is None, str(dj_empty.get("score")))
    added = cl.post("/api/diary", json={"title": "Бургер с картофелем фри и газировкой", "kcal": 700,
                                        "protein": 25, "fat": 35, "carb": 70}, headers=hdr)
    accounts.diary_add(DUI, "Шоколадный торт с кремом", 500, 6, 30, 55, "manual")
    fsc = menu_score.score_texts(["Бургер с картофелем фри и газировкой", "Шоколадный торт с кремом"])
    fview, _ = bot_diary.diary_view(DUI)
    dj_fast = cl.get("/api/diary?days=7", headers=hdr).json()
    check("дневник: POST и GET отдают фастфуд-оценку D/E, бот — D/E",
          added.status_code == 200 and (added.json()["diary"].get("score") or {}).get("letter") in ("D", "E")
          and fsc["letter"] in ("D", "E") and fsc["line"] in fview and (dj_fast.get("score") or {}).get("letter") in ("D", "E"),
          f"{fsc} / {dj_fast.get('score')}")
    yd = (datetime.date.today() - datetime.timedelta(days=1)).isoformat()
    yid = accounts.diary_add(DUI, "Овсянка с яблоком", 300, 9, 6, 50, "list", day=yd)
    copied = cl.post(f"/api/diary/{yid}/copy", headers=hdr)
    check("дневник: копирование вчерашней записи возвращает пересчитанный score",
          copied.status_code == 200 and isinstance(copied.json()["diary"].get("score"), dict),
          str(copied.text)[:200])

print("\nИТОГ:", "ВСЁ ОК" if not fails else "ПРОВАЛЕНО: " + ", ".join(fails))
sys.exit(1 if fails else 0)
