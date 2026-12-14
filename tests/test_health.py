"""Здоровье сайта: HEAD для главной и /api/health, глубокая проверка базы и места на диске.

Аудит 14.12.2026: HEAD отдавал 405 (аптайм-мониторы считают сайт упавшим), а /api/health
всегда отвечал {"ok": true}, даже если база не открывается или диск полон.
"""
import os
import shutil
import sys

PROJ = "/tmp/ct"
os.chdir(PROJ)
sys.path.insert(0, PROJ)
for f in ("accounts_h.db", "accounts_h.db-wal", "accounts_h.db-shm",
          "web_h.db", "web_h.db-wal", "web_h.db-shm"):
    if os.path.exists(f):
        os.remove(f)
os.environ["ACCOUNTS_DB"] = PROJ + "/accounts_h.db"
os.environ["WEB_DATA_DIR"] = PROJ + "/web_data_h"
shutil.rmtree(PROJ + "/web_data_h", ignore_errors=True)

from fastapi.testclient import TestClient
import accounts
import web_api

accounts._conn()          # как на сервере: база аккаунтов уже создана ботом

fails = []


def check(name, cond, extra=""):
    print(("PASS " if cond else "FAIL ") + name + (f"  [{extra}]" if extra and not cond else ""))
    if not cond:
        fails.append(name)


with TestClient(web_api.app) as c:
    r = c.head("/")
    check("HEAD / — 200 без тела", r.status_code == 200 and not r.content, f"{r.status_code}")
    check("HEAD / — та же Cache-Control, что у GET", r.headers.get("cache-control") == "no-cache",
          r.headers.get("cache-control", ""))

    r = c.get("/")
    check("GET / — 200", r.status_code == 200 and len(r.content) > 1000, str(r.status_code))

    r = c.head("/api/health")
    check("HEAD /api/health — 200", r.status_code == 200 and not r.content, str(r.status_code))

    r = c.get("/api/health")
    j = r.json()
    check("health: живая база и место — 200 и ok", r.status_code == 200 and j.get("ok") is True, f"{r.status_code} {j}")
    check("health: нет служебных подробностей в ответе", set(j) == {"ok"}, str(j))

    # битая база: файла нет и создать его нельзя (read-only) — 503, а не «всё хорошо»
    old_db = accounts.DB_PATH
    accounts.DB_PATH = PROJ + "/no_such_dir/accounts_broken.db"
    try:
        r = c.get("/api/health")
        check("health: база не открывается — 503", r.status_code == 503, str(r.status_code))
        check("health: причина названа", r.json().get("ok") is False and r.json().get("problems"),
              str(r.json()))
        r = c.head("/api/health")
        check("HEAD health: база не открывается — 503", r.status_code == 503, str(r.status_code))
    finally:
        accounts.DB_PATH = old_db

    # место на диске: порог поднят выше реального — 503
    old_limit = web_api.HEALTH_MIN_FREE_MB
    web_api.HEALTH_MIN_FREE_MB = 10 ** 12
    try:
        r = c.get("/api/health")
        check("health: мало места — 503", r.status_code == 503 and r.json().get("ok") is False,
              f"{r.status_code} {r.text[:200]}")
    finally:
        web_api.HEALTH_MIN_FREE_MB = old_limit

    r = c.get("/api/health")
    check("health: после восстановления снова 200", r.status_code == 200 and r.json().get("ok") is True,
          str(r.status_code))

print("ИТОГ:", "все проверки прошли" if not fails else f"провалов: {len(fails)} — {fails}")
sys.exit(1 if fails else 0)
