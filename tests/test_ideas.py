"""Идеи 19.12.2026: «В дневник» из проверки состава, голос на сайте, приоритет полки, кнопка дневника в составе."""
import os
import shutil
import sys

PROJ = "/tmp/ct"
os.chdir(PROJ)
sys.path.insert(0, PROJ)
for f in ("usage_ideas.db", "accounts_ideas.db", "accounts_ideas.db-wal", "accounts_ideas.db-shm"):
    if os.path.exists(PROJ + "/" + f):
        os.remove(PROJ + "/" + f)
shutil.rmtree(PROJ + "/web_data_ideas", ignore_errors=True)
os.makedirs(PROJ + "/web_data_ideas", exist_ok=True)
os.environ["USAGE_DB"] = PROJ + "/usage_ideas.db"
os.environ["ACCOUNTS_DB"] = PROJ + "/accounts_ideas.db"
os.environ["WEB_DATA_DIR"] = PROJ + "/web_data_ideas"

from fastapi.testclient import TestClient
import config
import accounts
import plans
import usage
import profile_ctx
import prompts
import book
import vision
import bot_extras
import web_api

fails = []


def check(n, c, x=""):
    print(("PASS " if c else "FAIL ") + n + ("" if c else f"  [{x}]"))
    if not c:
        fails.append(n)


def recipe(title, food="Курица — 200 г\n- Гречка — 80 г", minutes=25, kcal=350, protein=24, servings=2):
    return (f"🍽 {title}\n\n⏱ Время: {minutes} мин | 👥 Порций: {servings} | 🔥 Способ: Плита\n\n"
            f"Калорийность: {kcal} ккал | Б: {protein} г | Ж: 9 г | У: 36 г\n\n*Продукты:*\n- {food}\n\n"
            "*Инструкция:*\n1. Подготовьте продукты и разогрейте сковороду.\n"
            "2. Обжарьте основной продукт до готовности и подавайте горячим.\n"
            "3. Проверьте готовность самостоятельно: прожарка зависит от плиты и толщины кусков. Приятного аппетита!\n\n"
            + "Подробности приготовления. " * 6)


config.PAYWALL_ENABLED = False
config.TRIAL_DAYS = 0
config.FREE_MONTHLY_POOL = 0
config.DAILY_GEN_CAP = 500
accounts.settings_set({"FEATURE_ROLLOUT": {"voice": "all", "photo_recipe": "all", "photo_shelf": "all", "kbju": "premium"}}, "test")
plans.reload()

# ---------- полка: мягкая подсказка в контексте, промптах и книге ----------
U = 920001
accounts.consent_set(U)
accounts.goals_set(U, feats=["shelf", "diary"])
accounts.shelf_add(U, "гречка")
accounts.shelf_add(U, "масло подсолнечное")
check("полка: включена", plans.shelf_on(U))
profile_ctx.set_user(U)
blk = profile_ctx.shelf_block()
check("полка: подсказка в контексте с продуктами и «мягко»", "гречка" in blk and "масло подсолнечное" in blk and "мягк" in blk, blk)
DATA = {"cuisine": "classic", "time": "30 мин", "servings": 2, "portion": "normal",
        "appliance": ["stove"], "appliance_labels": ["Плита"], "preferred": "", "excluded": ""}
pr = prompts.build_user_prompt(DATA, "q", "")
check("полка: промпт рецепта содержит подсказку", "ПОЛКА" in pr and "гречка" in pr, pr[:300])
pr_dm = prompts.build_day_menu_user_prompt([{"label": "Ужин", "search_query": "q", "search_results_text": "",
                                              "macro_goal": None, "rule": ""}], DATA)
check("полка: промпт меню содержит подсказку", "ПОЛКА" in pr_dm and "гречка" in pr_dm)
pr_wk = prompts.build_week_basket_user_prompt(["Ужин"], 3, DATA)
check("полка: промпт корзины плана содержит подсказку", "ПОЛКА" in pr_wk and "гречка" in pr_wk)
U2 = 920002
accounts.consent_set(U2)
accounts.goals_set(U2, feats=["diary"])
profile_ctx.set_user(U2)
check("полка выключена — подсказки нет", profile_ctx.shelf_block() == "" and "ПОЛКА" not in prompts.build_user_prompt(DATA, "q", ""))

BDAT = {"cuisine": "classic", "servings": 2, "portion": "normal", "appliance": ["stove"]}
book.add(BDAT, "Тушёные овощи с кабачком", recipe("Тушёные овощи с кабачком", "Кабачок — 300 г\n- Морковь — 100 г"), ["кабачок", "морковь"])
book.add(BDAT, "Филе с гречкой", recipe("Филе с гречкой", "Курица — 200 г\n- Гречка — 80 г"), ["курица", "гречка"])
profile_ctx.set_user(U)
pk = book.pick("dinner", BDAT, set())
check("книга: pick выбирает рецепт с продуктом с полки", bool(pk) and "гречк" in pk["title"].lower(), str(pk and pk["title"]))
profile_ctx.set_user(U2)
pk2 = book.pick("dinner", BDAT, set())
check("книга: без полки pick всё равно работает", bool(pk2), str(pk2 and pk2["title"]))
profile_ctx.set_user(U)
fd = book.find(U, {**BDAT, "time": "Не важно", "appliance": ["stove"], "preferred": "", "excluded": ""})
check("книга: find предпочитает рецепт с продуктом с полки", bool(fd) and "гречк" in fd["title"].lower(), str(fd and fd["title"]))

# исключения профиля и склонения/ё в pick: «орехи» ловят «ореховый», «тёрн» — «терном»
accounts._q("DELETE FROM book_seen")
accounts._q("DELETE FROM book")
book.add(BDAT, "Филе с ореховым соусом", recipe("Филе с ореховым соусом", "Курица — 200 г\n- Ореховый соус — 50 г"), ["курица", "орех"])
book.add(BDAT, "Курица с терном", recipe("Курица с терном", "Курица — 200 г\n- Тёрн — 50 г"), ["курица", "тёрн"])
U3 = 920003
accounts.consent_set(U3)
accounts.goals_set(U3, feats=["never"], never="орехи, тёрн")
profile_ctx.set_user(U3)
pk3 = book.pick("dinner", BDAT, set())
check("книга: pick не выдаёт блюдо с исключением профиля (ореховый соус, тёрн/терн)", pk3 is None, str(pk3 and pk3["title"]))
book.add(BDAT, "Гречка с овощами", recipe("Гречка с овощами", "Гречка — 100 г\n- Морковь — 100 г"), ["гречка", "морковь"])
profile_ctx.set_user(U3)
pk4 = book.pick("dinner", BDAT, set())
check("книга: pick берёт чистое блюдо, когда исключённые есть в других", bool(pk4) and "гречк" in pk4["title"].lower(), str(pk4 and pk4["title"]))
profile_ctx.set_user(U3)
pk5 = book.pick("dinner", {**BDAT, "excluded": "гречка"}, set())
check("книга: pick учитывает и «исключить» анкеты вместе с профилем", pk5 is None, str(pk5 and pk5["title"]))

# ---------- проверка состава: ккал/100 г и «В дневник» ----------
res = vision._label_result({"products": [
    {"name": "Кефир", "score": "A", "kcal100": 55, "protein100": 3, "fat100": 2.5, "carb100": 4, "ingredients": ["молоко"]},
    {"name": "Без чисел", "score": "C"}]})
p0, p1 = res["products"]
check("состав: модель просят вернуть ккал/100 г и БЖУ", "kcal100" in vision.LABEL_PROMPT and "protein100" in vision.LABEL_PROMPT)
check("состав: ккал и БЖУ парсятся, отсутствие не ломает", abs(p0["kcal100"] - 55) < 0.01 and abs(p0["protein100"] - 3) < 0.01
      and p1["kcal100"] == 0, str(res["products"]))
txt = bot_extras.label_text(res)
check("состав: в тексте примерная калорийность на 100 г", "55" in txt and "100 г" in txt, txt[:300])
kbp = bot_extras.label_help_kb(res["products"])
cbs = [x.callback_data for r in kbp.inline_keyboard for x in r]
check("состав: кнопка «В дневник» у продукта с калорийностью", "lb:add:0" in cbs and "lb:add:1" not in cbs and "lb:help" in cbs, str(cbs))
kbn = bot_extras.label_help_kb([{"name": "X"}])
check("состав: без калорийности кнопки «В дневник» нет", "lb:add:0" not in [x.callback_data for r in kbn.inline_keyboard for x in r])

UD = 920010
accounts.consent_set(UD)
accounts.sess_set(f"lb:{UD}:501", {"products": res["products"]})
accounts.sess_set(f"lb:{UD}:502", {"products": [{"name": "Другой продукт", "kcal100": 120, "protein100": 1}]})
ok, msg = bot_extras.add_label_to_diary(UD, 0, 501)
check("состав: без дневника запись отклоняется с подсказкой", not ok and "Дневник питания" in msg and accounts.diary_day(UD)["items"] == [], msg)
accounts.goals_set(UD, feats=["diary"])
ok, msg = bot_extras.add_label_to_diary(UD, 0, 501)
items = accounts.diary_day(UD)["items"]
check("состав: продукт (100 г) записан в дневник с ккал и БЖУ", ok and len(items) == 1 and items[0]["title"] == "Кефир (100 г)"
      and items[0]["kcal"] == 55 and items[0]["src"] == "label" and accounts.diary_day(UD)["protein"] == 3, str(items))
check("состав: ответ подтверждает запись", "В дневник" in msg and "55" in msg, msg)
ok2, msg2 = bot_extras.add_label_to_diary(UD, 0, 502)
items2 = accounts.diary_day(UD)["items"]
check("состав: кнопка под старым сообщением берёт свой результат, а не новый",
      ok2 and len(items2) == 2 and any(it["title"] == "Другой продукт (100 г)" for it in items2) and items2[0]["title"] == "Кефир (100 г)", str(items2))

# ---------- сайт: дневник из состава и голос ----------
config.PAYWALL_ENABLED = True
config.LIMITS_FREE = "recipe=20/m,daymenu=8/m,week=4/m,missing=8/m,photo=8/m,label=8/m,voice=1/m,foodai=8/m"
plans.reload()
TG = 920020
with TestClient(web_api.app) as cl:
    dev1 = cl.post("/api/device").json()["device"]
    h1 = {"X-Device": dev1}
    st = cl.post("/api/link/start", headers=h1).json()
    accounts.use_link_code(st["code"], TG)
    me = cl.get("/api/me", headers=h1).json()
    check("сайт: voice_on в профиле (функция включена, вход есть)", me.get("voice_on") is True, str(me)[:200])
    accounts.consent_set(TG)
    accounts.goals_set(TG, feats=["diary"])

    async def fake_label(images, goal_text=""):
        return res
    vision.check_label = fake_label
    r = cl.post("/api/label", files=[("images", ("a.jpg", b"123", "image/jpeg"))], headers=h1)
    check("сайт: /api/label отдаёт kcal100", r.status_code == 200 and r.json()["products"][0]["kcal100"] == 55, r.text[:200])
    r = cl.post("/api/diary", json={"title": "Кефир (100 г)", "kcal": 55, "protein": 3, "fat": 2.5, "carb": 4}, headers=h1)
    today = (r.json().get("diary") or {}).get("today") or {}
    check("сайт: ручная запись дневника принимает БЖУ", r.status_code == 200 and r.json().get("ok") and today.get("protein", 0) >= 3, r.text[:200])

    calls = []

    async def fake_tr(audio, filename="voice.ogg"):
        calls.append(filename)
        return "курица, рис"
    vision.transcribe = fake_tr
    r = cl.post("/api/voice", files={"audio": ("v.webm", b"OggSdata", "audio/webm")}, headers=h1)
    check("сайт: голос распознан и вернул текст", r.status_code == 200 and r.json().get("text") == "курица, рис" and calls == ["v.webm"], r.text[:200])
    r2 = cl.post("/api/voice", files={"audio": ("v.webm", b"OggSdata", "audio/webm")}, headers=h1)
    check("сайт: лимит voice срабатывает (2-й — 429 про месяц)", r2.status_code == 429 and "в этом месяце" in r2.text and "1-го числа" in r2.text, r2.text[:200])
    check("сайт: голос потратил лимит в gens (src=web)", usage._q("SELECT COUNT(*) FROM gens WHERE uid=? AND kind='voice' AND src='web'",
                                                                  (str(TG),), one=True)[0] == 1)
    accounts.settings_set({"FEATURE_ROLLOUT": {"voice": "off", "photo_recipe": "all", "photo_shelf": "all"}}, "test")
    plans.reload()
    dev2 = cl.post("/api/device").json()["device"]
    h2 = {"X-Device": dev2}
    st2 = cl.post("/api/link/start", headers=h2).json()
    accounts.use_link_code(st2["code"], TG + 1)
    r3 = cl.post("/api/voice", files={"audio": ("v.webm", b"OggSdata", "audio/webm")}, headers=h2)
    check("сайт: без включённой функции голос — 403", r3.status_code == 403, r3.text[:120])
    accounts.settings_set({"FEATURE_ROLLOUT": {"voice": "all", "photo_recipe": "all", "photo_shelf": "all"}}, "test")
    plans.reload()
    dev3 = cl.post("/api/device").json()["device"]
    me3 = cl.get("/api/me", headers={"X-Device": dev3}).json()
    check("сайт: у анонима voice_on=false", me3.get("voice_on") is False, str(me3.get("voice_on")))
    idx = open("web/index.html", encoding="utf-8").read()
    check("сайт: в странице кнопка голоса, MediaRecorder и /api/voice", "data-voice" in idx and "/api/voice" in idx and "MediaRecorder" in idx)
    check("сайт: распознанный текст в поле не длиннее maxlength", 'getAttribute("maxlength")' in idx and "slice(0,room)" in idx)
    check("сайт: в проверке состава кнопка «В дневник»", "data-lb-diary" in idx and "В дневник" in idx)

print("\nИТОГ:", "ВСЁ ОК" if not fails else "ПРОВАЛЕНО: " + ", ".join(fails))
sys.exit(1 if fails else 0)
