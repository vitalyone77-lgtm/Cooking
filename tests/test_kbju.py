"""КБЖУ-справка: доступ по подписке, кнопка в профиле, карточка в боте, запись в дневник,
API сайта, стабильная версия справочника, поля ИИ-оценок и админская правка.

Проверки идут блоками 1–13, как в задании. Запуск: python tests/test_kbju.py
"""
import asyncio
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
import time
from datetime import datetime as dt

PROJ = "/tmp/ct"
os.chdir(PROJ)
sys.path.insert(0, PROJ)
for f in ("usage_kb.db", "usage_kb.db-wal", "usage_kb.db-shm", "accounts_kb.db", "accounts_kb.db-wal",
          "accounts_kb.db-shm", "user_data.json"):
    if os.path.exists(f):
        os.remove(f)
os.environ["USAGE_DB"] = PROJ + "/usage_kb.db"
os.environ["ACCOUNTS_DB"] = PROJ + "/accounts_kb.db"
os.environ["WEB_DATA_DIR"] = "web_data_kb"
os.environ.setdefault("BOT_TOKEN", "42:TEST")     # на машине без .env тесту хватает фиктивного токена

from aiogram.client.bot import Bot
from aiogram.client.session.base import BaseSession
from aiogram.types import CallbackQuery, Chat, Message, Update, User
from fastapi.testclient import TestClient

import tg_safety
tg_safety.FloodGuard.__init__.__defaults__ = (100000, 10)
import accounts
import bot as botmod
import bot_profile
import config
import food_ai
import foods
import plans
import usage
import web_api

fails = []


def check(n, c, x=""):
    print(("PASS " if c else "FAIL ") + n + ("" if c else f"  [{x}]"))
    if not c:
        fails.append(n)


# ---------- 1. тариф: новая функция, справка только по подписке ----------
config.PAYWALL_ENABLED = True
accounts.settings_set({"PREMIUM_FEATURES": ["memory", "pdf", "cart", "noads", "tailor", "mylist", "kbju"],
                       "FEATURE_ROLLOUT": {"voice": "testers", "photo_recipe": "testers",
                                           "photo_shelf": "testers", "kbju": "premium"}}, "test")
plans.reload()
FREE, PRO, PRO_NODIARY = 793001, 793002, 793003
accounts.grant_days(PRO, 30, "promo:T")
accounts.grant_days(PRO_NODIARY, 30, "promo:T")
check("1. в новых функциях и подписях есть КБЖУ",
      "kbju" in plans.NEW_FEATURES and "kbju" in plans.FEATURE_TITLES
      and plans.rollout().get("kbju") == "premium", str(plans.rollout()))
check("1. бесплатному нельзя, подписке можно",
      plans.kbju_on(FREE) is False and plans.kbju_on(PRO) is True and plans.kbju_on(PRO_NODIARY) is True,
      f"{plans.kbju_on(FREE)} {plans.kbju_on(PRO)}")


# ---------- 2. кнопка в профиле бота ----------
class FakeSession(BaseSession):
    def __init__(self):
        super().__init__()
        self.calls = []

    async def close(self):
        pass

    async def make_request(self, bot, method, timeout=None):
        name = type(method).__name__
        d = method.model_dump(exclude_none=True)
        self.calls.append((name, d))
        if name in ("SendMessage", "EditMessageText"):
            return Message(message_id=9900, date=dt.now(), chat=Chat(id=d.get("chat_id") or 1, type="private"),
                           text=d.get("text", "x")).as_(bot)
        return True

    async def stream_content(self, *a, **k):
        raise NotImplementedError


seq = [0]


def upd(uid, data=None, text=None):
    seq[0] += 1
    u, c = User(id=uid, is_bot=False, first_name="T"), Chat(id=uid, type="private")
    if data:
        m = Message(message_id=100 + seq[0], date=dt.now(), chat=c, text="x")
        return Update(update_id=seq[0], callback_query=CallbackQuery(id=str(seq[0]), from_user=u,
                                                                   chat_instance="x", message=m, data=data))
    return Update(update_id=seq[0], message=Message(message_id=100 + seq[0], date=dt.now(), chat=c,
                                                   from_user=u, text=text))


def sent(s):
    return [d for n, d in s.calls if n == "SendMessage"]


def all_callbacks(d):
    return re.findall(r"callback_data['\"]?\s*[:=]\s*['\"]([^'\"]+)", str(d.get("reply_markup", "")))


s = FakeSession()
b = Bot(token="42:TEST", session=s)
t, kb, _ = bot_profile._profile_main(PRO, 30)
rows = [[x.callback_data for x in r] for r in kb.inline_keyboard]
kb_row = next((r for r in rows if "ml:o" in r), [])
check("2. «КБЖУ» рядом со «Своим списком», выше Настроек и Справки",
      "kb:o" in kb_row and kb_row.index("kb:o") == kb_row.index("ml:o") + 1
      and rows.index(kb_row) < next(i for i, r in enumerate(rows) if "pf:set" in r), str(rows))
check("2. «Проверить состав» не переехал и остался в той же строке",
      "lb:o" in kb_row and kb_row.index("lb:o") > kb_row.index("ml:o"), str(kb_row))


# ---------- 3. без подписки: витрина, примеры и кнопка подписки ----------
async def bot_block():
    await botmod.dp.feed_update(b, upd(FREE, "kb:o"))
    free_msg = sent(s)[-1]
    text = free_msg.get("text", "")
    cbs = all_callbacks(free_msg)
    check("3. без подписки: витрина с примерами гречки и яйца",
          "КБЖУ" in text and "греч" in text.lower() and "яйц" in text.lower(), text[:300])
    check("3. без подписки: кнопка «Подписка» и событие gate_kbju",
          "pf:sub" in cbs and usage.events_today("gate_kbju", FREE) >= 1, f"{cbs} {usage.events_today('gate_kbju', FREE)}")

    # ---------- 4. с подпиской: вопрос, карточка, количество, кнопки ----------
    accounts.consent_set(PRO)
    accounts.goals_set(PRO, feats=["diary"])
    s.calls.clear()
    await botmod.dp.feed_update(b, upd(PRO, "kb:o"))
    check("4. с подпиской: просит продукт", any("продукт" in d.get("text", "").lower() for d in sent(s)),
          str(sent(s))[:200])
    s.calls.clear()
    await botmod.dp.feed_update(b, upd(PRO, text="2 яйца"))
    card = sent(s)[-1]
    ct = card.get("text", "")
    cc = all_callbacks(card)
    check("4. карточка: на 100 г, порция и введённое количество",
          "100 г" in ct and "порц" in ct.lower() and "2 шт" in ct and "110" in ct, ct[:500])
    check("4. карточка: источник и оговорка дневника",
          ("справочник" in ct.lower() or "ИИ" in ct) and "Калории оценочные" in ct, ct[-400:])
    check("4. карточка: «В дневник», «Другой продукт», «Профиль»",
          any(x.startswith("kb:ad:") for x in cc) and "kb:o" in cc and "pf:main" in cc, str(cc))

    # ---------- 5. запись в дневник только при включённом дневнике ----------
    before = len(accounts.diary_day(PRO)["items"])
    add_cb = next(x for x in cc if x.startswith("kb:ad:"))
    s.calls.clear()
    await botmod.dp.feed_update(b, upd(PRO, add_cb))
    after = len(accounts.diary_day(PRO)["items"])
    check("5. «В дневник» пишет запись", after == before + 1, f"{before} -> {after}")

    s.calls.clear()
    await botmod.dp.feed_update(b, upd(PRO_NODIARY, "kb:o"))
    await botmod.dp.feed_update(b, upd(PRO_NODIARY, text="гречка"))
    card2 = sent(s)[-1]
    check("5. без дневника: вместо кнопки — подсказка",
          not any(x.startswith("kb:ad:") for x in all_callbacks(card2))
          and "дневник" in card2.get("text", "").lower(), card2.get("text", "")[-300:])


asyncio.run(bot_block())


# ---------- 6. ИИ-оценка: источник, проверка, подозрение, алкоголь ----------
real_llm = food_ai.ai.call_llm_with_fallback


async def fake_llm(messages, max_tokens=200):
    q = messages[-1]["content"]
    if "пиво" in q:
        return json.dumps({"food": True, "name": "Пиво", "grams": 500, "label": "бокал 500 г",
                           "kcal100": 100, "protein100": 0.5, "fat100": 0, "carb100": 3.5})
    return json.dumps({"food": True, "name": "Домашняя пицца", "grams": 250, "label": "кусок 250 г",
                       "kcal100": 900, "protein100": 5, "fat100": 5, "carb100": 5})


async def ai_block():
    food_ai.ai.call_llm_with_fallback = fake_llm
    try:
        pizza, why = await food_ai.estimate(793002, "домашняя пицца с грибами")
        beer, why2 = await food_ai.estimate(793002, "пиво светлое")
    finally:
        food_ai.ai.call_llm_with_fallback = real_llm
    check("6. оценка ИИ: поля source/verified/suspect и ai=True",
          bool(pizza) and pizza.get("ai") is True and pizza.get("source") == "ai"
          and pizza.get("verified") == 0 and pizza.get("suspect") == 1, str(pizza))
    check("6. алкоголь не помечается подозрительным", bool(beer) and beer.get("suspect") == 0, str(beer))
    row = accounts._q("SELECT source, verified, suspect FROM ai_foods WHERE id=?", (int(pizza["id"][1:]),), one=True)
    check("6. поля сохранены в базе", row == ("ai", 0, 1), str(row))


asyncio.run(ai_block())
cols = {r[1] for r in accounts._conn().execute("PRAGMA table_info(ai_foods)").fetchall()}
check("6. миграция добавила source/verified/suspect", {"source", "verified", "suspect"} <= cols, str(cols))
accounts._ready = False
try:
    accounts._conn()
    again = True
except Exception as e:  # noqa: BLE001
    again = False
    print(e)
check("6. повторная миграция ai_foods не падает", again)


# ---------- 7. версия справочника стабильна между процессами ----------
code = "import foods; print(foods.CATALOG_VERSION)"
v1 = subprocess.check_output([sys.executable, "-c", code], cwd=PROJ, text=True).strip()
v2 = subprocess.check_output([sys.executable, "-c", code], cwd=PROJ, text=True).strip()
check("7. CATALOG_VERSION одинаков в двух процессах", v1 == v2 == foods.CATALOG_VERSION, f"{v1} {v2}")


# ---------- 8. API сайта ----------
cl = TestClient(web_api.app)


def dev_for(uid):
    d = cl.post("/api/device").json()["device"]
    accounts._q("INSERT INTO links(dev_id, tg_id, ts) VALUES(?,?,?)", (web_api.web_db.device_id(d), uid, time.time()))
    return {"X-Device": d}


Hf, Hp, Hn = dev_for(FREE), dev_for(PRO), dev_for(PRO_NODIARY)
check("8. сайт: без подписки 403", cl.get("/api/kbju", params={"q": "гречка"}, headers=Hf).status_code == 403)
check("8. сайт: замок в /api/me", cl.get("/api/me", headers=Hf).json()["feat"].get("kbju") is False
      and cl.get("/api/me", headers=Hp).json()["feat"].get("kbju") is True)
r = cl.get("/api/kbju", params={"q": "2 яйца"}, headers=Hp)
j = r.json()
item = (j.get("items") or [{}])[0]
check("8. сайт: карточка продукта и разобранное количество",
      r.status_code == 200 and item.get("name", "").lower().startswith("яйц")
      and item.get("ask", {}).get("grams") == 110, r.text[:400])
check("8. сайт: поля для карточки и локального кэша",
      all(k in item for k in ("id", "name", "label", "grams", "kcal100", "p100", "f100", "c100",
                              "source", "units", "portion_kcal", "ask")), str(item)[:500])
check("8. КБЖУ не требует согласия и дневника",
      cl.get("/api/kbju", params={"q": "гречка"}, headers=Hn).status_code == 200)
cat = cl.get("/api/foods/all").json()["items"]
check("8. в справочнике для офлайна есть БЖУ, но нет признаков оценки ИИ",
      all(k in cat[0] for k in ("p100", "f100", "c100"))
      and not any(k in cat[0] for k in ("source", "verified", "suspect")), str(cat[0])[:300])


# ---------- 9. сайт: поля, разметка и обработчики ----------
check("9. GATE_NAMES знает kbju", "kbju" in web_api.GATE_NAMES)
idx = open("web/index.html", encoding="utf-8").read()
check("9. в профиле сайта кнопка КБЖУ рядом со своим списком",
      'data-tab-go="kbju"' in idx and 'data-gate="kbju"' in idx
      and idx.index('data-tab-go="mylist"') < idx.index('data-tab-go="kbju"'), "нет кнопки")
check("9. экран КБЖУ: поле, карточка и вызов API",
      'id="kb-q"' in idx and "/api/kbju" in idx and "viewKbju" in idx and "kbju:viewKbju" in idx)
check("9. экран КБЖУ: локальный кэш справочника и делегированные data-обработчики",
      "/api/foods/all" in idx and "data-kb-go" in idx and "data-kb-save" in idx)


# ---------- 10–13. админка ----------
def admin_login(pw):
    cl.cookies.clear()
    return cl.post("/admin/login", json={"password": pw}).status_code


config.ADMIN_PASSWORD, config.PARTNER_PASSWORD = "owner-kb-pass", "partner-kb-pass"
config.WEB_SECRET = "web-secret-kb"
cl.cookies.clear()
check("10. админка: без входа 401", cl.get("/admin/api/kbju").status_code == 401)
check("10. админка: партнёр только смотрит и не проходит (403)", admin_login("partner-kb-pass") == 200
      and cl.get("/admin/api/kbju").status_code == 403)
check("10. админка: владелец видит список", admin_login("owner-kb-pass") == 200
      and cl.get("/admin/api/kbju").status_code == 200)
allj = cl.get("/admin/api/kbju").json()
sus = cl.get("/admin/api/kbju", params={"suspect": 1}).json()
check("11. админка: фильтр «подозрительные» и поиск",
      bool(sus["items"]) and all(x["suspect"] == 1 for x in sus["items"])
      and all("пицц" in x["name"].lower() or "домаш" in x["key"].lower() for x in sus["items"]),
      str(sus)[:400])
# старая запись из прошлой версии: колонку suspect тогда не заполняли, невязку видно только по формуле
accounts._q("INSERT INTO ai_foods(key, name, grams, kcal100, p100, f100, c100, label, source, verified, suspect, ts) "
            "VALUES(?,?,?,?,?,?,?,?,?,?,?,?)",
            ("старый_тест", "Старая запеканка", 200, 400, 2, 1, 2, "порция 200 г", "ai", 0, 0, 0))
old_id = accounts._q("SELECT id FROM ai_foods WHERE key=?", ("старый_тест",), one=True)[0]
sus_old = cl.get("/admin/api/kbju", params={"suspect": 1, "q": "Старая"}).json()
check("11. старая запись с невязкой сама попала в «подозрительные»",
      any(x["id"] == old_id and x["suspect"] == 1 for x in sus_old["items"]), str(sus_old)[:300])
ok_row = accounts._q("SELECT id FROM ai_foods WHERE key=?", ("старый_тест",), one=True)[0]
cl.post(f"/admin/api/kbju/{ok_row}", json={"kcal100": 25})
sus_after = cl.get("/admin/api/kbju", params={"suspect": 1, "q": "Старая"}).json()
check("11. после ручной проверки запись из фильтра уходит", not sus_after["items"], str(sus_after)[:200])
pid = sus["items"][0]["id"]
edited = cl.post(f"/admin/api/kbju/{pid}", json={"name": "Пицца проверенная", "grams": 260, "kcal100": 240,
                                                 "p100": 10, "f100": 9, "c100": 30, "label": "кусок 260 г"})
row = accounts._q("SELECT name, grams, kcal100, verified, suspect FROM ai_foods WHERE id=?", (pid,), one=True)
log = accounts.admin_log_list(20)
check("12. правка: поля сохранены, verified=1, suspect снят",
      edited.status_code == 200 and row == ("Пицца проверенная", 260, 240, 1, 0), str(row))
check("12. правка записана в журнал", any(x["who"] == "owner" and "kbju" in x["action"] for x in log),
      str(log[:3]))
check("12. партнёр не может править", (admin_login("partner-kb-pass") == 200
      and cl.post(f"/admin/api/kbju/{pid}", json={"kcal100": 1}).status_code == 403))
admin_login("owner-kb-pass")
deleted = cl.delete(f"/admin/api/kbju/{pid}")
check("13. удаление: запись исчезла", deleted.status_code == 200
      and accounts._q("SELECT id FROM ai_foods WHERE id=?", (pid,), one=True) is None)
html = open("web/admin.html", encoding="utf-8").read()
check("13. админка: вкладка, поиск, фильтр и кнопки правки/удаления",
      'data-t="kbju"' in html and 'data-s="kbju"' in html and 'id="k-q"' in html
      and "data-kb-save" in html and "data-kb-del" in html and "/admin/api/kbju" in html)

print("ИТОГО: упало", len(fails))
sys.exit(1 if fails else 0)
