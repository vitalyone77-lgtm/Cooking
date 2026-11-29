"""Промокоды: таблица promo_codes, срок действия, лимиты, аналитика «пришло/оплатили/выручка»,
админка (форма, список, эндпоинт) и отдельное сообщение об истёкшем коде в боте.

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


# ---- 1. Таблица и базовые функции ----
accounts.promo_save([{"code": "welcome10", "days": 7, "max_uses": 1, "valid_days": 0}], "owner")
rows = accounts.promo_codes_all()
p = rows[0] if rows else {}
check("таблица promo_codes: код в верхнем регистре и все поля",
      p.get("code") == "WELCOME10" and {"days", "max_uses", "valid_days", "created_at", "created_by"} <= set(p), str(p))
check("у нового кода есть created_at и created_by", p.get("created_at", 0) > 0 and p.get("created_by") == "owner", str(p))
check("promo_get: действующий код возвращает dict", (accounts.promo_get("welcome10") or {}).get("days") == 7)
check("promo_get: несуществующий код — None", accounts.promo_get("nosuch") is None)
check("plans.promo_days/promo_max читают таблицу (регистр и пробелы не важны)",
      plans.promo_days(" Welcome10 ") == 7 and plans.promo_max("welcome10") == 1)
check("promo_info: полная информация о действующем коде",
      info("welcome10").get("max_uses") == 1 and info("welcome10").get("valid_days") == 0)
check("promo_days для несуществующего кода — 0", plans.promo_days("nosuch") == 0)
accounts.promo_save([{"code": "defcode", "days": 7}], "owner")
p = accounts.promo_get("defcode") or {}
check("умолчания promo_save: лимит 1, срок 0", p.get("max_uses") == 1 and p.get("valid_days") == 0, str(p))

accounts.settings_set({"PROMO_CODES": "ENVONLY=5:1"}, "test")
plans.reload()
check("старая настройка PROMO_CODES больше не источник правды", plans.promo_days("ENVONLY") == 0)


# ---- 2. Срок действия ----
now = time.time()
accounts.promo_save([{"code": "old30", "days": 7, "max_uses": 1, "valid_days": 30}], "owner")
accounts._q("UPDATE promo_codes SET created_at=? WHERE code='OLD30'", (now - 31 * 86400,))
check("истёкший код: promo_days=0 и promo_get=None", plans.promo_days("OLD30") == 0 and accounts.promo_get("OLD30") is None)
check("promo_expired: true для истёкшего", plans.promo_expired("OLD30") is True)
check("истёкший код остаётся в админке (видно, что истёк)", "OLD30" in plans.promo_codes())
check("promo_max для истёкшего кода — 0", plans.promo_max("OLD30") == 0)
accounts._q("UPDATE promo_codes SET created_at=? WHERE code='OLD30'", (now - 29 * 86400,))
check("код внутри срока действует, promo_expired=false",
      plans.promo_days("OLD30") == 7 and plans.promo_expired("OLD30") is False)

accounts.promo_save([{"code": "keep", "days": 7, "max_uses": 1, "valid_days": 0}], "owner")
ts = accounts.promo_get("keep")["created_at"]
accounts.promo_save([{"code": "keep", "days": 14, "max_uses": 2, "valid_days": 0}], "owner")
check("правка дней/лимита не сбрасывает created_at",
      accounts.promo_get("keep")["created_at"] == ts and accounts.promo_get("keep")["days"] == 14)
accounts.promo_save([{"code": "keep", "days": 14, "max_uses": 2, "valid_days": 10}], "owner")
p = accounts.promo_get("keep") or {}
check("включение срока (0 → 10) начинает отсчёт заново",
      p.get("valid_days") == 10 and p.get("created_at", 0) >= ts and not plans.promo_expired("keep"), str(p))


# ---- 3. Удаление и лимиты ----
accounts.promo_save([{"code": "a1", "days": 7, "max_uses": 1, "valid_days": 0},
                     {"code": "b1", "days": 7, "max_uses": 1, "valid_days": 0}], "owner")
accounts.promo_save([{"code": "a1", "days": 7, "max_uses": 1, "valid_days": 0}], "owner")
check("код, убранный из формы, удаляется", "A1" in plans.promo_codes() and "B1" not in plans.promo_codes())

accounts.promo_save([{"code": "one", "days": 7, "max_uses": 1, "valid_days": 0},
                     {"code": "free", "days": 7, "max_uses": 0, "valid_days": 0}], "owner")
check("лимит 1: первый человек принят", accounts.use_promo_capped(501, "ONE", plans.promo_max("ONE")) == "ok")
check("лимит 1: тот же человек — used", accounts.use_promo_capped(501, "ONE", 1) == "used")
check("лимит 1: второй человек — full", accounts.use_promo_capped(502, "ONE", 1) == "full")
check("лимит 0 — без ограничений", all(accounts.use_promo_capped(510 + i, "FREE", 0) == "ok" for i in range(3)))


# ---- 4. Аналитика: пришло / оплатили / выручка ----
accounts.promo_save([{"code": "stat", "days": 7, "max_uses": 10, "valid_days": 0}], "owner")
for uid in (601, 602, 603):
    accounts.use_promo_capped(uid, "STAT", 10)
accounts.apply_payment("pc:ok1", 601, 19900, "RUB", 30, "month")        # 199 ₽
accounts.apply_payment("pc:ok2", 602, 150, "XTR", 30, "month")          # 150 ⭐
accounts.apply_payment("pc:test", 603, 19900, "RUBTEST", 30, "month")   # тест — не считается
accounts.apply_payment("pc:ref", 603, 19900, "RUB", 30, "month")
accounts.refund_payment("pc:ref")                                       # возврат — не считается
# оплата ДО активации кода этому коду не принадлежит
accounts._q("INSERT INTO payments(charge_id, uid, amount, currency, days, plan, ts) VALUES(?,?,?,?,?,?,?)",
            ("pc:before", 604, 19900, "RUB", 30, "month", time.time() - 100))
time.sleep(0.02)
accounts.use_promo_capped(604, "STAT", 10)
s = {x["code"]: x for x in accounts.promo_stats_detailed()}.get("STAT", {})
check("аналитика: «пришло» — сколько активировали код", s.get("used") == 4, str(s))
check("аналитика: «оплатили» — только оплаты после активации", s.get("paid_users") == 2, str(s))
check("аналитика: выручка отдельно рубли и звёзды (сумма, а не число людей)",
      s.get("revenue_rub") == 199 and s.get("revenue_stars") == 150, str(s))
check("старое имя promo_stats работает", accounts.promo_stats() == accounts.promo_stats_detailed())


# ---- 5. Админка: форма, список, эндпоинт ----
cl = TestClient(web_api.app)
r = cl.post("/admin/login", json={"password": "owner-pass-1"})
check("владелец входит в админку", r.status_code == 200, r.text[:120])

r = cl.post("/admin/api/settings", json={"promo": {"web10": [10, 1, 0]}})
check("админка сохраняет код с тремя полями",
      r.status_code == 200 and "PROMO" in r.json().get("changed", []), r.text[:200])
p = accounts.promo_get("web10") or {}
check("код из админки действует: 10 дней, 1 использование, бессрочный",
      plans.promo_days("WEB10") == 10 and p.get("max_uses") == 1 and p.get("valid_days") == 0, str(p))
check("PROMO_CODES больше не пишется в settings",
      accounts.settings_all().get("PROMO_CODES") == "ENVONLY=5:1", str(accounts.settings_all().get("PROMO_CODES")))
st = cl.get("/admin/api/stats").json()
promo_list = st["settings"]["promo"]
pv = [x for x in promo_list if x["code"] == "WEB10"]
check("_settings_view: promo — список dict с настройками и аналитикой",
      isinstance(promo_list, list) and bool(pv) and pv[0].get("valid_days") == 0
      and pv[0].get("expired") is False and "used" in pv[0] and "revenue_rub" in pv[0], str(pv)[:200])

r = cl.post("/admin/api/settings", json={"promo": {"legacy": 5}})
check("старый формат (число) — одноразовый, без срока",
      r.status_code == 200 and plans.promo_days("LEGACY") == 5 and plans.promo_max("LEGACY") == 1)
cl.post("/admin/api/settings", json={"promo": {"keepvalid": [7, 1, 10]}})
cl.post("/admin/api/settings", json={"promo": {"keepvalid": 7}})
p = accounts.promo_get("keepvalid") or {}
check("старый формат не стирает уже настроенный срок и лимит",
      p.get("valid_days") == 10 and p.get("max_uses") == 1, str(p))

# Legacy-защита: для УЖЕ существующего кода старый формат (число / 2 поля) меняет ТОЛЬКО дни.
accounts.promo_save([{"code": "legacy5", "days": 7, "max_uses": 5, "valid_days": 30}], "owner")
cl.post("/admin/api/settings", json={"promo": {"legacy5": 10}})
p = accounts.promo_get("legacy5") or {}
check("legacy-число у существующего кода: дни меняются, лимит 5 и срок 30 сохранены",
      p.get("days") == 10 and p.get("max_uses") == 5 and p.get("valid_days") == 30, str(p))
cl.post("/admin/api/settings", json={"promo": {"legacy5": [12, 2]}})
p = accounts.promo_get("legacy5") or {}
check("legacy-два поля у существующего кода: тоже меняются только дни",
      p.get("days") == 12 and p.get("max_uses") == 5 and p.get("valid_days") == 30, str(p))
cl.post("/admin/api/settings", json={"promo": {"freshnum": 9}})
p = accounts.promo_get("freshnum") or {}
check("legacy-число для нового кода: дефолты лимит 1, срок 0",
      p.get("days") == 9 and p.get("max_uses") == 1 and p.get("valid_days") == 0, str(p))

cl.post("/admin/api/settings", json={"promo": {"clamp": [10, -5, 99999]}})
p = accounts.promo_get("clamp") or {}
check("значения ограничены: лимит >= 0, срок <= 3650", p.get("max_uses") == 0 and p.get("valid_days") == 3650, str(p))
cl.post("/admin/api/settings", json={"promo": {"zero": [0, 1, 0], "ok": [7, 1, 0]}})
check("код с нулём дней не сохраняется, остальные сохраняются",
      "ZERO" not in plans.promo_codes() and "OK" in plans.promo_codes())
cl.post("/admin/api/settings", json={"promo": {"a b": [7, 1, 0], "ab": [9, 1, 0]}})
check("дубликаты после нормализации: остаётся один код (первый)",
      [x["code"] for x in accounts.promo_codes_all()] == ["AB"]
      and (accounts.promo_get("AB") or {}).get("days") == 7, str(accounts.promo_codes_all()))

r = cl.get("/admin/api/promo-stats")
check("эндпоинт /admin/api/promo-stats: owner 200 и список",
      r.status_code == 200 and isinstance(r.json().get("items"), list), r.text[:120])

cl.post("/admin/logout")
cl.cookies.clear()
cl.post("/admin/login", json={"password": "partner-pass-1"})
st = cl.get("/admin/api/stats").json()
check("партнёр не видит промокоды", st["settings"]["promo"] == [] and st["promos"] == [])
r = cl.post("/admin/api/settings", json={"promo": {"hack": [7, 1, 0]}})
check("партнёр не может создать промокод", r.status_code == 403 and "HACK" not in plans.promo_codes())
check("эндпоинт /admin/api/promo-stats: партнёру 403", cl.get("/admin/api/promo-stats").status_code == 403)
cl.post("/admin/logout")
cl.cookies.clear()
check("эндпоинт /admin/api/promo-stats: анониму 401", cl.get("/admin/api/promo-stats").status_code == 401)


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


accounts.promo_save([{"code": "gone", "days": 7, "max_uses": 1, "valid_days": 1}], "owner")
accounts._q("UPDATE promo_codes SET created_at=? WHERE code='GONE'", (time.time() - 2 * 86400,))
asyncio.run(bot_profile.promo_enter(_msg("gone"), _State()))
check("бот: истёкший код — «истёк», а не «нет такого»", notes and "истёк" in notes[-1].lower(), str(notes[-1:]))
asyncio.run(bot_profile.promo_enter(_msg("nosuch"), _State()))
check("бот: неизвестный код — «нет такого»",
      notes and "нет" in notes[-1].lower() and "истёк" not in notes[-1].lower(), str(notes[-1:]))

accounts.promo_save([{"code": "botok", "days": 3, "max_uses": 1, "valid_days": 0}], "owner")
asyncio.run(bot_profile.promo_enter(_msg("botok"), _State()))
check("бот: рабочий код выдаёт подписку", notes and "принят" in notes[-1].lower() and accounts.is_premium(777), str(notes[-1:]))
asyncio.run(bot_profile.promo_enter(_msg("botok"), _State()))
check("бот: повторный ввод — «уже использован»", notes and "уже использован" in notes[-1].lower(), str(notes[-1:]))

accounts.promo_save([{"code": "full1", "days": 3, "max_uses": 1, "valid_days": 0}], "owner")
accounts.use_promo_capped(888, "FULL1", 1)
asyncio.run(bot_profile.promo_enter(_msg("full1"), _State()))
check("бот: лимит исчерпан — «закончился лимит использований»",
      notes and "лимит" in notes[-1].lower(), str(notes[-1:]))


print("\nИТОГ:", "ВСЁ ОК" if not fails else "ПРОВАЛЕНО: " + ", ".join(fails))
sys.exit(1 if fails else 0)
