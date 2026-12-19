"""Лестница цен: этапы по московским датам, цены и звёзды, ручной режим, фото-функции и тексты поддержки."""
import os
import sys
from datetime import datetime, timezone, timedelta

PROJ = "/tmp/ct"
os.chdir(PROJ)
sys.path.insert(0, PROJ)
for f in ("usage_pl.db", "accounts_pl.db", "accounts_pl.db-wal", "accounts_pl.db-shm"):
    if os.path.exists(f):
        os.remove(f)
os.environ["USAGE_DB"] = PROJ + "/usage_pl.db"
os.environ["ACCOUNTS_DB"] = PROJ + "/accounts_pl.db"
os.environ["WEB_DATA_DIR"] = "web_data_pl"

import config
import plans

fails = []


def check(n, c, x=""):
    print(("PASS " if c else "FAIL ") + n + ("" if c else f"  [{x}]"))
    if not c:
        fails.append(n)


def ts(day: str, hm: str = "00:00") -> float:
    """Московское время -> секунды эпохи (без зависимости от часового пояса машины)."""
    y, m, d = (int(x) for x in day.split("-"))
    hh, mm = (int(x) for x in hm.split(":"))
    return datetime(y, m, d, hh, mm, tzinfo=timezone(timedelta(hours=3))).timestamp()


# --- расписание ---
st = plans.price_stage(ts("2026-12-12"))
check("этап 1 с 12 декабря 2026", st["month"] == (99, 65) and st["year"] == (790, 525), str(st))
check("подпись этапа 1", st["label"] == "Стартовая цена для первых участников", st.get("label"))
check("этап 1 до последней минуты 11 марта", plans.price_stage(ts("2027-03-11", "23:59"))["month"] == (99, 65))
st2 = plans.price_stage(ts("2027-03-12"))
check("этап 2 с 12 марта 2027: 149 ₽ / 100 ⭐, 1199 ₽ / 800 ⭐",
      st2["month"] == (149, 100) and st2["year"] == (1199, 800), str(st2))
check("подпись этапа 2", st2["label"] == "Специальная цена раннего доступа", st2.get("label"))
check("этап 2 до последней минуты 11 сентября", plans.price_stage(ts("2027-09-11", "23:59"))["month"] == (149, 100))
st3 = plans.price_stage(ts("2027-09-12"))
check("этап 3 с 12 сентября 2027: 199 ₽ / 135 ⭐, 1499 ₽ / 1000 ⭐",
      st3["month"] == (199, 135) and st3["year"] == (1499, 1000), str(st3))
check("подпись этапа 3", st3["label"] == "Поддержка развития проекта", st3.get("label"))
check("этап 3 не заканчивается", plans.price_stage(ts("2031-01-01"))["month"] == (199, 135))

off1 = {o["key"]: o for o in plans._ladder_offers(ts("2026-12-12"))}
check("месяц этапа 1: 99 ₽ и 65 ⭐", (off1["month"]["rub"], off1["month"]["stars"], off1["month"]["days"]) == (99, 65, 30), str(off1))
check("год этапа 1: 790 ₽ и 525 ⭐", (off1["year"]["rub"], off1["year"]["stars"], off1["year"]["days"]) == (790, 525, 365), str(off1))
off2 = {o["key"]: o for o in plans._ladder_offers(ts("2027-04-01"))}
check("цены этапа 2 в витрине", (off2["month"]["rub"], off2["month"]["stars"]) == (149, 100) and
      (off2["year"]["rub"], off2["year"]["stars"]) == (1199, 800), str(off2))
off3 = {o["key"]: o for o in plans._ladder_offers(ts("2027-10-01"))}
check("цены этапа 3 в витрине", (off3["month"]["rub"], off3["month"]["stars"]) == (199, 135) and
      (off3["year"]["rub"], off3["year"]["stars"]) == (1499, 1000), str(off3))

# --- настройки по умолчанию ---
check("лестница включена по умолчанию", bool(plans.cfg("PRICE_LADDER")) is True)
check("автопересчёт звёзд выключен по умолчанию", bool(plans.cfg("STARS_AUTO")) is False)
check("звёзды текущего этапа совпадают с расписанием",
      {o["key"]: o["stars"] for o in plans.offers()} == {"month": plans.price_stage()["month"][1],
                                                          "year": plans.price_stage()["year"][1]})

# --- ручной режим: админка перекрывает лестницу ---
import accounts
accounts.settings_set({"PRICE_LADDER": False, "PREMIUM_PLANS": "month=30:250:170,year=365:2500:1700"}, "тест")
plans.reload()
manual = {o["key"]: o for o in plans.offers(ts("2028-01-01"))}
check("при выключенной лестнице работают ручные цены",
      (manual["month"]["rub"], manual["month"]["stars"]) == (250, 170), str(manual))
accounts.settings_set({"PRICE_LADDER": True}, "тест")
plans.reload()
check("лестницу можно включить обратно", plans.offers()[0]["rub"] in (99, 149, 199))

# --- фото-функции открыты всем, голос остаётся тестировщикам ---
roll = plans.rollout()
check("рецепт по фото — всем", roll["photo_recipe"] == "all", str(roll))
check("полка по фото — всем", roll["photo_shelf"] == "all", str(roll))
check("голосовой ввод — тестировщикам", roll["voice"] == "testers", str(roll))
config.PAYWALL_ENABLED = True
plans.reload()
check("фото-функция доступна бесплатному", plans.feature_on("424242", "photo_recipe"))
check("фото-функция доступна анониму", plans.feature_on("w424242", "photo_shelf"))

# --- тексты ---
config.LIMITS_ANON = "recipe=1/m,daymenu=0/m,week=0/m,missing=1/m,photo=0/m,label=0/m,voice=0/m,foodai=0/m"
config.LIMITS_FREE = "recipe=7/m,daymenu=2/m,week=1/m,missing=3/m,photo=2/m,label=2/m,voice=8/m,foodai=8/m"
txt = plans.status_text("w999")
check("статус анонима показывает лимиты без входа, а не бесплатные", "Блюда: 1 в месяц" in txt and "7" not in txt, txt)
check("в статусе нет слова «тариф»", "тариф" not in txt.lower(), txt)
check("закрытая функция предлагает поддержку", "поддержк" in plans.locked_text("PDF", "424242").lower(),
      plans.locked_text("PDF", "424242"))

print("ИТОГО: упало", len(fails))
sys.exit(1 if fails else 0)
