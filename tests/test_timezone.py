"""Дневник и недельные задания: «сегодня» — по часовому поясу проекта, а не сервера.

Аудит 14.12.2026: даты брались из `time.strftime`/`date.today()` (локальное время сервера).
Пока сервер в Europe/Moscow это совпадает, но при смене TZ поехали бы границы дня и недели.
"""
import datetime
import os
import sys
from zoneinfo import ZoneInfo

PROJ = "/tmp/ct"
os.chdir(PROJ)
sys.path.insert(0, PROJ)
for f in ("accounts_tz.db", "accounts_tz.db-wal", "accounts_tz.db-shm"):
    if os.path.exists(f):
        os.remove(f)
os.environ["ACCOUNTS_DB"] = PROJ + "/accounts_tz.db"

import accounts
import config

accounts._conn()

fails = []


def check(name, cond, extra=""):
    print(("PASS " if cond else "FAIL ") + name + (f"  [{extra}]" if extra and not cond else ""))
    if not cond:
        fails.append(name)


check("today_local совпадает с часовым поясом проекта",
      config.today_local() == datetime.datetime.now(ZoneInfo(config.REMINDER_TIMEZONE)).date(),
      f"{config.today_local()} vs {config.REMINDER_TIMEZONE}")

fixed = datetime.date(2026, 1, 10)
yesterday = (fixed - datetime.timedelta(days=1)).isoformat()
old = config.today_local
config.today_local = lambda: fixed
try:
    uid = "tz-1"
    accounts.diary_add(uid, "Вчерашний суп", 300)
    check("diary_add без даты пишет во «вчера/сегодня» проекта", accounts.diary_day(uid)["day"] == fixed.isoformat(),
          accounts.diary_day(uid)["day"])

    # записи вокруг границы дня: вчерашняя не должна попасть в сегодняшний итог
    accounts.diary_add(uid, "Позавчерашний салат", 200, day=yesterday)
    accounts.diary_add(uid, "Сегодняшняя каша", 250, day=fixed.isoformat())
    today_items = [i["title"] for i in accounts.diary_day(uid)["items"]]
    check("diary_day по умолчанию — только сегодня", today_items == ["Вчерашний суп", "Сегодняшняя каша"],
          str(today_items))

    y = [i["title"] for i in accounts.diary_yesterday(uid)]
    check("diary_yesterday берёт предыдущий день проекта", y == ["Позавчерашний салат"], str(y))

    series = accounts.diary_series(uid, days=3)
    check("diary_series заканчивается сегодняшним днём проекта",
          [p["day"] for p in series] == [(fixed - datetime.timedelta(days=2)).isoformat(), yesterday,
                                         fixed.isoformat()], str([p["day"] for p in series]))
finally:
    config.today_local = old

print("ИТОГ:", "все проверки прошли" if not fails else f"провалов: {len(fails)} — {fails}")
sys.exit(1 if fails else 0)
