"""Месячные лимиты подбора (19.12.2026): календарный месяц МСК по всем 8 видам, счётчики, отказы,
совместимость со старыми строками «N/дней», админка, голос, FoodAI, сайт, оплата."""
import asyncio
import calendar
import json
import os
import sys
import time

PROJ = "/tmp/ct"
os.chdir(PROJ)
sys.path.insert(0, PROJ)
for f in ("usage_ml.db", "accounts_ml.db", "accounts_ml.db-wal", "accounts_ml.db-shm"):
    if os.path.exists(PROJ + "/" + f):
        os.remove(PROJ + "/" + f)
os.environ["USAGE_DB"] = PROJ + "/usage_ml.db"
os.environ["ACCOUNTS_DB"] = PROJ + "/accounts_ml.db"
os.environ["WEB_DATA_DIR"] = PROJ + "/web_data_ml"

fails = []


def check(n, c, x=""):
    print(("PASS " if c else "FAIL ") + n + ("" if c else f"  [{x}]"))
    if not c:
        fails.append(n)


import config
import plans
import usage
import accounts
import food_ai
import payinfo
import ai

config.ADMIN_PASSWORD, config.PARTNER_PASSWORD, config.WEB_SECRET = "owner-pass-1", "partner-pass-1", "secret-x"

# ---------- 1. период: календарный месяц по Москве ----------
ts_dec = calendar.timegm((2026, 12, 19, 12, 0, 0)) - usage.MSK          # 19.12.2026 12:00 МСК
check("месяц: начало декабря по Москве (1-е число 00:00 МСК)", usage.month_start(ts_dec) == calendar.timegm((2026, 12, 1, 0, 0, 0)) - usage.MSK)
ts_jan = calendar.timegm((2027, 1, 1, 0, 30, 0)) - usage.MSK            # 00:30 1 января МСК — уже новый месяц
check("месяц: 1 января 00:30 МСК — уже новый месяц", usage.month_start(ts_jan) == calendar.timegm((2027, 1, 1, 0, 0, 0)) - usage.MSK)

# ---------- 2. все 8 видов и утверждённые числа ----------
APPROVED = {
    "open": {"recipe": 90, "daymenu": 30, "week": 10, "missing": 150, "photo": 150, "label": 90, "voice": 120, "foodai": 300},
    "free": {"recipe": 20, "daymenu": 8, "week": 4, "missing": 8, "photo": 8, "label": 8, "voice": 8, "foodai": 8},
    "premium": {"recipe": 100, "daymenu": 12, "week": 10, "missing": 30, "photo": 30, "label": 20, "voice": 50, "foodai": 200},
    "anon": {"recipe": 1, "daymenu": 0, "week": 0, "missing": 1, "photo": 1, "label": 0, "voice": 0, "foodai": 0},
}
defaults_ok = True
for plan, exp in APPROVED.items():
    got_def = plans._parse_limits(config.MONTHLY_LIMITS.get(plan, ""))
    if got_def != {k: (n, "month") for k, n in exp.items()}:
        defaults_ok = False
        print("   ", plan, got_def)
check("config.py: стартовые месячные значения совпадают с утверждёнными числами", defaults_ok,
      str(config.MONTHLY_LIMITS)[:400])
config.LIMITS_OPEN = config.MONTHLY_LIMITS["open"]
config.LIMITS_FREE = config.MONTHLY_LIMITS["free"]
config.LIMITS_PREMIUM = config.MONTHLY_LIMITS["premium"]
config.LIMITS_ANON = config.MONTHLY_LIMITS["anon"]
plans.reload()
check("виды: ровно 8 видов лимитов", plans.KINDS == ("recipe", "daymenu", "week", "missing", "photo", "label", "voice", "foodai")
      and set(plans.KIND_TITLES) == set(plans.KINDS), str(plans.KINDS))
ok_all = True
for plan, exp in APPROVED.items():
    got = plans.limits_of(plan)
    if set(got) != set(plans.KINDS) or any(got[k] != (n, "month") for k, n in exp.items()):
        ok_all = False
        print("   ", plan, got)
check("лимиты: все тарифы отдают (n, 'month') по утверждённым числам", ok_all, str({p: plans.limits_of(p) for p in APPROVED})[:400])

# ---------- 3. старые строки «N/дней» игнорируются ----------
config.LIMITS_FREE = "recipe=3/1,daymenu=1/7,week=0/3,missing=2/1,photo=1/1,label=1/1"
config.LIMITS_ANON = "recipe=1/1,daymenu=0/1,week=0/3,missing=1/1,photo=1/7,label=0/1"
plans.reload()
fl = plans.limits_of("free")
check("старый формат: «recipe=3/1» не действует, берутся месячные значения",
      fl["recipe"] == (20, "month") and fl["daymenu"] == (8, "month") and fl["week"] == (4, "month")
      and fl["missing"] == (8, "month") and fl["photo"] == (8, "month") and fl["label"] == (8, "month"), str(fl))
check("старый формат: аноним тоже из месячных значений", plans.limits_of("anon")["recipe"] == (1, "month") and plans.limits_of("anon")["week"] == (0, "month"))
config.LIMITS_FREE = "recipe=2/m,daymenu=3/1,label=0/m"
plans.reload()
fl = plans.limits_of("free")
check("смешанный формат: «2/m» понят, «3/1» пропущен", fl["recipe"] == (2, "month") and fl["daymenu"] == (8, "month")
      and fl["label"] == (0, "month"), str(fl))
config.LIMITS_FREE = config.MONTHLY_LIMITS["free"]
config.LIMITS_ANON = config.MONTHLY_LIMITS["anon"]
plans.reload()

# ---------- 4. счёт по календарному месяцу, сброс 1-го числа ----------
config.PAYWALL_ENABLED = True
config.TRIAL_DAYS = 0
config.FREE_MONTHLY_POOL = 0
config.DAILY_GEN_CAP = 500
config.DAILY_GEN_CAP_ANON = 150
config.LIMITS_FREE = "recipe=2/m,daymenu=1/m,week=1/m,missing=1/m,photo=1/m,label=1/m,voice=1/m,foodai=1/m"
plans.reload()
U = 810001
old_id = usage.log("bot", U, "recipe")
usage._q("UPDATE gens SET ts=? WHERE id=?", (usage.month_start() - 5 * 86400, old_id))   # потрачено в прошлом месяце
check("месяц: трата прошлого месяца не считается", usage.left(U, "recipe") == (2, 2, "month") and usage.left_text(U, "recipe") == "Осталось в этом месяце: 2 из 2",
      str(usage.left(U, "recipe")))
r1, _ = usage.try_spend(U, "recipe", "bot")
check("месяц: первая трата этого месяца прошла", bool(r1) and usage.left(U, "recipe") == (1, 2, "month")
      and usage.left_text(U, "recipe") == "Осталось в этом месяце: 1 из 2", str(usage.left(U, "recipe")))
r2, _ = usage.try_spend(U, "recipe", "web")
check("месяц: вторая трата этого месяца прошла (бота и сайта общий счёт)", bool(r2) and usage.left(U, "recipe")[0] == 0)
r3, why3 = usage.try_spend(U, "recipe", "bot")
check("месяц: третья — отказ про месяц и 1-е число, без «завтра»",
      r3 is None and "в этом месяце" in why3 and "1-го числа" in why3 and "завтра" not in why3.lower(), why3)
check("отказ: напоминает про «Книгу рецептов» и поддержку", "Книгу рецептов" in why3 and "поддержать" in why3, why3)
usage._q("UPDATE gens SET ts=? WHERE id=?", (usage.month_start() - 1, r1))     # первая трата была в прошлом месяце
check("месяц: на границе месяца счётчик не сбрасывается через сутки, а только по календарю",
      usage.left(U, "recipe") == (1, 2, "month"), str(usage.left(U, "recipe")))

# ---------- 5. счётчик и тексты: «в месяц» ----------
UT = 810002
anas = usage.left_text(UT, "recipe")
check("счётчик: формат «Осталось в этом месяце: X из Y»", anas.startswith("Осталось в этом месяце: ") and " из " in anas, anas)
check("счётчик: у всех 8 видов период 'month'", all((usage.left(UT, k) or ("?", "?", "?"))[2] == "month" for k in plans.KINDS))
txt_status = plans.status_text("w810099")
check("статус анонима: «в месяц», а не «в день»", "в месяц" in txt_status and "в день" not in txt_status
      and "Блюда: 1 в месяц" in txt_status, txt_status)
txt_free = plans.status_text(UT)
check("статус бесплатного: все 8 видов «в месяц»", "в месяц" in txt_free and "в день" not in txt_free
      and all(plans.KIND_TITLES[k] in txt_free for k in plans.KINDS), txt_free)
opl = payinfo.page()
check("оплата: таблица «в месяц» и 8 строк, включая голос и вопросы о калорийности",
      "в месяц" in opl and "в день" not in opl and "Голосовой ввод" in opl and "Вопросы о калорийности" in opl
      and len(payinfo.TARIFF_ROWS) == 8, str(payinfo.TARIFF_ROWS))
check("подсказка анониму: «рецептов в месяц»", "рецептов в месяц" in (plans.next_step("w810099") or {}).get("text", ""))

# ---------- 6. голос и FoodAI ----------
UV = 810003
vr1, _ = usage.try_spend(UV, "voice", "bot")
vr2, vwhy = usage.try_spend(UV, "voice", "bot")
vgens = usage._q("SELECT COUNT(*) FROM gens WHERE uid=? AND kind='voice'", (str(UV),), one=True)[0]
check("голос: лимит voice тратится и пишется в gens", bool(vr1) and vr2 is None and vgens == 1, f"{bool(vr1)} {vgens}")
check("голос: отказ вежливый, про месяц", "Голосовых" in vwhy and "в этом месяце" in vwhy and "1-го числа" in vwhy, vwhy)


async def fake_llm(messages, max_tokens=3000):
    return json.dumps({"food": True, "name": "Шаурма с курицей", "grams": 300, "label": "1 шт, 300 г",
                       "kcal100": 210, "protein100": 11, "fat100": 10, "carb100": 18})


ai.call_llm_with_fallback = fake_llm
UF = "810004"
f1, _ = asyncio.run(food_ai.estimate(UF, "шаурма по-домашнему"))
f2, fwhy = asyncio.run(food_ai.estimate(UF, "другое новое блюдо"))
fgens = usage._q("SELECT COUNT(*) FROM gens WHERE uid=? AND kind='foodai'", (str(UF),), one=True)[0]
check("foodai: лимит тратится, отказ про месяц", bool(f1) and f2 is None and "в этом месяце" in fwhy and fgens == 1, f"{bool(f1)} {fwhy}")
f3, _ = asyncio.run(food_ai.estimate(UF, "шаурма  ПО-ДОМАШНЕМУ"))
fgens2 = usage._q("SELECT COUNT(*) FROM gens WHERE uid=? AND kind='foodai'", (str(UF),), one=True)[0]
check("foodai: кэшированный ответ лимит не тратит", bool(f3) and f3["id"] == f1["id"] and fgens2 == 1, f"gens={fgens2}")


async def boom_llm(messages, max_tokens=3000):
    raise RuntimeError("ИИ упал")


ai.call_llm_with_fallback = boom_llm
UF2 = "810005"
fb, fwhy2 = asyncio.run(food_ai.estimate(UF2, "сбойное блюдо"))
fgens3 = usage._q("SELECT COUNT(*) FROM gens WHERE uid=? AND kind='foodai'", (str(UF2),), one=True)[0]
check("foodai: сбой ИИ возвращает попытку", fb is None and "не отвечает" in fwhy2 and fgens3 == 0, fwhy2)

# ---------- 6b. напоминание после пробного периода — тоже «в месяц» ----------
import reminders


class _FakeBot:
    def __init__(self):
        self.sent = []

    async def send_message(self, chat_id, text, reply_markup=None, parse_mode=None):
        self.sent.append((chat_id, text))


_nudge_uid = 810030
accounts._q("INSERT OR REPLACE INTO subs(uid, until, source) VALUES(?,?,?)", (str(_nudge_uid), time.time() - 60, "trial"))
_nb = _FakeBot()
asyncio.run(reminders.trial_nudge_job(_nb))
_ntext = next((t for uid, t in _nb.sent if uid == _nudge_uid), "")
check("напоминание после пробного: «в месяц», без «в день» и дневных лимитов",
      "в месяц" in _ntext and "месячными лимитами" in _ntext and "в день" not in _ntext and "дневными" not in _ntext, _ntext)

# ---------- 7. админка и сайт ----------
import web_api
from fastapi.testclient import TestClient

spec = web_api._limits_spec({"recipe": [2, 1], "label": [1, 7]})
check("админка: _limits_spec пишет N/m", "recipe=2/m" in spec and "label=1/m" in spec, spec)

with TestClient(web_api.app) as cl:
    dev = cl.post("/api/device").json()["device"]
    me = cl.get("/api/me", headers={"X-Device": dev}).json()
    lft = me.get("left", {})
    check("сайт: /api/me отдаёт left в формате [осталось, n, 'month']",
          isinstance(lft.get("recipe"), list) and len(lft["recipe"]) == 3 and lft["recipe"][2] == "month"
          and lft["recipe"][1] == 1, str(lft)[:200])
    page = cl.get("/").text
    check("сайт: счётчик «Осталось в этом месяце» есть в странице", "Осталось в этом месяце" in page)
    check("сайт: в странице выводится строка оценки полезности дневника", "esc(d.score.line)" in page)
    check("сайт: /oplata с 8 строками и «в месяц»", "в месяц" in cl.get("/oplata").text and "Вопросы о калорийности" in cl.get("/oplata").text)
    r = cl.post("/admin/login", json={"password": "owner-pass-1"})
    check("админка: вход владельца", r.status_code == 200)
    r = cl.post("/admin/api/settings", json={"limits": {"free": {"recipe": 4, "daymenu": 1, "week": 0, "missing": 2, "photo": 1, "label": 1, "voice": 2, "foodai": 2}}})
    plans.reload()
    check("админка: лимиты сохраняются и доходят до тарифов", r.status_code == 200 and plans.limits_of("free")["recipe"] == (4, "month")
          and plans.limits_of("free")["voice"] == (2, "month"), r.text[:200])
    UA = 810010
    got = [usage.try_spend(UA, "recipe", "bot")[0] for _ in range(4)]
    denied = usage.try_spend(UA, "recipe", "bot")[0]
    check("админка: новый лимит 4 в месяц действует (5-й отказ)", all(got) and denied is None)
    adm = cl.get("/admin").text
    check("админка: одна колонка «в месяц» и 8 видов в форме",
          " в месяц</td>" in adm and 'var kinds=["recipe","daymenu","week","missing","photo","label","voice","foodai"]' in adm
          and " в день</td>" not in adm)

    # счётчик recipe: виден бесплатному и анониму, скрыт только у premium
    FREE_UID, PREM_UID = 810040, 810041
    dev_f = cl.post("/api/device").json()["device"]
    hf = {"X-Device": dev_f}
    accounts.use_link_code(cl.post("/api/link/start", headers=hf).json()["code"], FREE_UID)
    me_f = cl.get("/api/me", headers=hf).json()
    check("сайт: у free счётчик recipe виден", plans.plan_of(FREE_UID) == "free" and "recipe" in me_f.get("left", {})
          and me_f["left"]["recipe"][2] == "month", str(me_f.get("left")))
    check("free: строка счётчика recipe не пуста", usage.left_text(FREE_UID, "recipe") == "Осталось в этом месяце: 4 из 4",
          usage.left_text(FREE_UID, "recipe"))
    accounts.grant_days(PREM_UID, 30, "payment")
    plans.reload()
    dev_p = cl.post("/api/device").json()["device"]
    hp = {"X-Device": dev_p}
    accounts.use_link_code(cl.post("/api/link/start", headers=hp).json()["code"], PREM_UID)
    me_p = cl.get("/api/me", headers=hp).json()
    check("сайт: у premium счётчик recipe скрыт", plans.plan_of(PREM_UID) == "premium" and "recipe" not in me_p.get("left", {}),
          str(me_p.get("left")))
    check("premium: left/left_text по recipe пусты", usage.left(PREM_UID, "recipe") is None and usage.left_text(PREM_UID, "recipe") == "",
          f"{usage.left(PREM_UID, 'recipe')} / {usage.left_text(PREM_UID, 'recipe')}")
    check("premium: в тарифе по-прежнему справочные 100 рецептов в месяц", plans.limits_of("premium")["recipe"] == (100, "month"),
          str(plans.limits_of("premium")["recipe"]))

# ---------- 8. дневные общие потолки остаются дневными ----------
config.DAILY_GEN_CAP = 0
usage._q("UPDATE gens SET ts=? WHERE ts > ?", (usage.month_start() - 2 * 86400, usage.msk_midnight()))   # прошлые дни месяца не считаются днём
config.DAILY_GEN_CAP = usage.total_today() + 1
check("дневной потолок: траты прошлых дней месяца не считаются сегодня", not usage.cap_reached(), str(usage.total_today()))
usage.log("bot", 810020, "recipe")
check("дневной потолок: сегодняшняя трата его достигает", usage.cap_reached())
cap_id, cap_why = usage.bot_try_spend(810021, "recipe")
check("дневной потолок: отказ по-прежнему «завтра»", cap_id is None and "завтра" in cap_why, cap_why)
config.DAILY_GEN_CAP = 500

print("\nИТОГ:", "ВСЁ ОК" if not fails else "ПРОВАЛЕНО: " + ", ".join(fails))
sys.exit(1 if fails else 0)
