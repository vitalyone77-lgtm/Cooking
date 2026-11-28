"""Промокоды: таблица promo_codes, срок действия, лимиты, аналитика «пришло/оплатили/выручка»,
админка и отдельное сообщение об истёкшем коде в боте.

ВНИМАНИЕ: это НЕ tests/test_promo.py — там админские задания по продвижению, другая сущность.
"""
import asyncio
import os
import sys
import time
from datetime import datetime

PROJ = "/tmp/ct"
os.chdir(PROJ)
sys.path.insert(0, PROJ)
for f in ("usage_pc.db", "accounts_pc.db"):
    if os.path.exists(f):
        os.remove(f)
os.environ["USAGE_DB"] = PROJ + "/usage_pc.db"
os.environ["ACCOUNTS_DB"] = PROJ + "/accounts_pc.db"
os.environ["WEB_DATA_DIR"] = "web_data_pc"

from fastapi.testclient import TestClient
import config
config.LIMITS_FREE = "recipe=3/1,daymenu=1/7,week=0/3,missing=2/1,photo=1/1"   # не зависим от .env сервера
config.PREMIUM_PLANS = "month=30:199:150,year=365:1990:1500"                   # цены фиксируем
config.ADMIN_PASSWORD, config.PARTNER_PASSWORD, config.WEB_SECRET = "owner-pass-1", "partner-pass-1", "secret-x"
config.PROMO_CODES = ""                                                        # источник правды — таблица

import accounts
import plans
import usage
import web_api

fails = []


def check(n, c, x=""):
    print(("PASS " if c else "FAIL ") + n + ("" if c else f"  [{x}]"))
    if not c:
        fails.append(n)


def info(code):
    return plans.promo_info(code) or {}


# ---- 1. Таблица вместо строки PROMO_CODES ----
accounts.promo_save([("welcome10", 7, 1, 0)], "owner")
p = info("welcome10")
check("код хранится в таблице: верхний регистр, 7 дней, 1 использование",
      p.get("code") == "WELCOME10" and p.get("days") == 7 and p.get("max") == 1, str(p))
check("у нового кода есть created_at и created_by", p.get("created_at", 0) > 0 and p.get("created_by") == "owner", str(p))
check("бессрочный код не истёк и без остатка дней", p.get("expired") is False and p.get("days_left") is None, str(p))
check("plans.promo_days/promo_max читают таблицу (регистр и пробелы не важны)",
      plans.promo_days(" Welcome10 ") == 7 and plans.promo_max("welcome10") == 1)
accounts.settings_set({"PROMO_CODES": "ENVONLY=5:1"}, "test")
plans.reload()
check("старая настройка PROMO_CODES больше не источник правды", plans.promo_days("ENVONLY") == 0)


# ---- 2. Срок действия ----
now = time.time()
accounts.promo_save([("old30", 7, 1, 30)], "owner")
accounts._q("UPDATE promo_codes SET created_at=? WHERE code='OLD30'", (now - 31 * 86400,))
p = info("old30")
check("истёкший код: expired=True и promo_days=0", p.get("expired") is True and plans.promo_days("OLD30") == 0, str(p))
check("истёкший код остаётся в админке (видно, что истёк)", "OLD30" in plans.promo_codes())
accounts._q("UPDATE promo_codes SET created_at=? WHERE code='OLD30'", (now - 29 * 86400,))
check("код внутри срока действует", plans.promo_days("OLD30") == 7 and not info("old30").get("expired"))

accounts.promo_save([("keep", 7, 1, 0)], "owner")
ts = info("keep")["created_at"]
accounts.promo_save([("keep", 14, 2, 0)], "owner")
check("правка дней/лимита не сбрасывает created_at", info("keep")["created_at"] == ts and info("keep")["days"] == 14)
accounts.promo_save([("keep", 14, 2, 10)], "owner")
p = info("keep")
check("включение срока (0 → 10) начинает отсчёт заново",
      p["valid_days"] == 10 and p["created_at"] >= ts and not p["expired"], str(p))


# ---- 3. Удаление и лимиты ----
accounts.promo_save([("a1", 7, 1, 0), ("b1", 7, 1, 0)], "owner")
accounts.promo_save([("a1", 7, 1, 0)], "owner")
check("код, убранный из формы, удаляется", "A1" in plans.promo_codes() and "B1" not in plans.promo_codes())

accounts.promo_save([("one", 7, 1, 0), ("free", 7, 0, 0)], "owner")
check("лимит 1: первый человек принят", accounts.use_promo_capped(501, "ONE", plans.promo_max("ONE")) == "ok")
check("лимит 1: тот же человек — used", accounts.use_promo_capped(501, "ONE", 1) == "used")
check("лимит 1: второй человек — full", accounts.use_promo_capped(502, "ONE", 1) == "full")
check("лимит 0 — без ограничений", all(accounts.use_promo_capped(510 + i, "FREE", 0) == "ok" for i in range(3)))


# ---- 4. Аналитика: пришло / оплатили / выручка ----
accounts.promo_save([("stat", 7, 10, 0)], "owner")
for uid in (601, 602, 603):
    accounts.use_promo_capped(uid, "STAT", 10)
accounts.apply_payment("pc:ok1", 601, 19900, "RUB", 30, "month")     # 199 ₽
accounts.apply_payment("pc:ok2", 602, 150, "XTR", 30, "month")       # 150 ⭐
accounts.apply_payment("pc:test", 603, 19900, "RUBTEST", 30, "month")  # тест — не считается
accounts.apply_payment("pc:ref", 603, 19900, "RUB", 30, "month")
accounts.refund_payment("pc:ref")                                      # возврат — не считается
# оплата ДО активации кода этому коду не принадлежит
accounts._q("INSERT INTO payments(charge_id, uid, amount, currency, days, plan, ts) VALUES(?,?,?,?,?,?,?)",
            ("pc:before", 604, 19900, "RUB", 30, "month", time.time() - 100))
time.sleep(0.02)
accounts.use_promo_capped(604, "STAT", 10)
s = {x["code"]: x for x in accounts.promo_stats()}.get("STAT", {})
check("аналитика: «пришло» — сколько активировали код", s.get("used") == 4, str(s))
check("аналитика: «оплатили» — только оплаты после активации", s.get("paid_users") == 2, str(s))
check("аналитика: выручка отдельно рубли и звёзды, без теста и возвратов",
      s.get("rub") == 199 and s.get("stars") == 150, str(s))


# ---- 5. Админка ----
cl = TestClient(web_api.app)
r = cl.post("/admin/login", json={"password": "owner-pass-1"})
check("владелец входит в админку", r.status_code == 200, r.text[:120])

r = cl.post("/admin/api/settings", json={"promo": {"web10": [10, 1, 0]}})
check("админка сохраняет код с тремя полями",
      r.status_code == 200 and "PROMO_CODES" in r.json().get("changed", []), r.text[:200])
p = info("web10")
check("код из админки действует: 10 дней, 1 использование, бессрочный",
      plans.promo_days("WEB10") == 10 and p["max"] == 1 and p["valid_days"] == 0, str(p))
pv = cl.get("/admin/api/stats").json()["settings"]["promo"].get("WEB10", {})
check("админка отдаёт срок, статус и аналитику по коду",
      pv.get("valid_days") == 0 and pv.get("expired") is False
      and "used" in pv and "paid_users" in pv and "rub" in pv and "stars" in pv, str(pv))

r = cl.post("/admin/api/settings", json={"promo": {"legacy": 5}})
check("старый формат (число) — дни без лимита и без срока",
      r.status_code == 200 and plans.promo_days("LEGACY") == 5 and plans.promo_max("LEGACY") == 0)
cl.post("/admin/api/settings", json={"promo": {"keepvalid": [7, 1, 10]}})
cl.post("/admin/api/settings", json={"promo": {"keepvalid": 7}})
check("старый формат не стирает уже настроенный срок", info("keepvalid").get("valid_days") == 10, str(info("keepvalid")))
cl.post("/admin/api/settings", json={"promo": {"keepvalid": [7, 2]}})
p = info("keepvalid")
check("два поля (старая страница) сохраняют срок и меняют лимит",
      p.get("valid_days") == 10 and p.get("max") == 2, str(p))
p = info("clamp")
r = cl.post("/admin/api/settings", json={"promo": {"clamp": [10, -5, 99999]}})
p = info("clamp")
check("значения ограничены: лимит >= 0, срок <= 3650", p.get("max") == 0 and p.get("valid_days") == 3650, str(p))
r = cl.post("/admin/api/settings", json={"promo": {"zero": [0, 1, 0], "ok": [7, 1, 0]}})
check("код с нулём дней не сохраняется, остальные сохраняются",
      "ZERO" not in plans.promo_codes() and "OK" in plans.promo_codes())

cl.post("/admin/logout")
cl.cookies.clear()
cl.post("/admin/login", json={"password": "partner-pass-1"})
st = cl.get("/admin/api/stats").json()
check("партнёр не видит промокоды", st["settings"]["promo"] == {} and st["promos"] == [])
r = cl.post("/admin/api/settings", json={"promo": {"hack": [7, 1, 0]}})
check("партнёр не может создать промокод", r.status_code == 403 and "HACK" not in plans.promo_codes())


# ---- 6. Бот: истёкший код отличается от несуществующего ----
import bot_profile
from aiogram.types import Chat, Message


class _State:
    async def clear(self):
        pass


notes = []


async def _show(target, text, kb=None, **kw):
    notes.append(text)


async def _drop(target):
    pass


bot_profile.ui.show = _show
bot_profile.ui.drop = _drop


def _msg(text):
    return Message(message_id=1, date=datetime.now(), chat=Chat(id=777, type="private"), text=text)


accounts.promo_save([("gone", 7, 1, 1)], "owner")
accounts._q("UPDATE promo_codes SET created_at=? WHERE code='GONE'", (time.time() - 2 * 86400,))
asyncio.run(bot_profile.promo_enter(_msg("gone"), _State()))
check("бот: истёкший код — «истёк», а не «нет такого»", notes and "истёк" in notes[-1].lower(), str(notes[-1:]))
asyncio.run(bot_profile.promo_enter(_msg("nosuch"), _State()))
check("бот: неизвестный код — «нет такого»",
      notes and "нет" in notes[-1].lower() and "истёк" not in notes[-1].lower(), str(notes[-1:]))

accounts.promo_save([("botok", 3, 1, 0)], "owner")
asyncio.run(bot_profile.promo_enter(_msg("botok"), _State()))
check("бот: рабочий код выдаёт подписку", notes and "принят" in notes[-1].lower() and accounts.is_premium(777), str(notes[-1:]))
asyncio.run(bot_profile.promo_enter(_msg("botok"), _State()))
check("бот: повторный ввод — «уже использован»", notes and "уже использован" in notes[-1].lower(), str(notes[-1:]))


print("\nИТОГ:", "ВСЁ ОК" if not fails else "ПРОВАЛЕНО: " + ", ".join(fails))
sys.exit(1 if fails else 0)
