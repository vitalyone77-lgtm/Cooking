"""Сторож сайта: раз в час проверяет /api/health и пишет владельцу, если сайт упал или ожил.

Сайт и бот — разные процессы. Если сайт завис или у него не открывается база, бот остаётся
на связи и может предупредить (аудит 14.12.2026: внешнего монитора нет).
"""
import asyncio
import os
import sys

PROJ = "/tmp/ct"
os.chdir(PROJ)
sys.path.insert(0, PROJ)
for f in ("accounts_watch.db", "accounts_watch.db-wal", "accounts_watch.db-shm"):
    if os.path.exists(f):
        os.remove(f)
os.environ["ACCOUNTS_DB"] = PROJ + "/accounts_watch.db"

import accounts
import alerts
import config

accounts._conn()

fails = []


def check(name, cond, extra=""):
    print(("PASS " if cond else "FAIL ") + name + (f"  [{extra}]" if extra and not cond else ""))
    if not cond:
        fails.append(name)


class Resp:
    def __init__(self, status_code=200, data=None):
        self.status_code = status_code
        self._data = data if data is not None else {"ok": True}

    def json(self):
        return self._data


def fake_client(resp=None, exc=None):
    class Client:
        def __init__(self, *a, **k):
            pass

        async def __aenter__(self):
            return self

        async def __aexit__(self, *a):
            return False

        async def get(self, url, **kw):
            if exc:
                raise exc
            return resp

    return Client


class FakeBot:
    def __init__(self):
        self.sent = []

    async def send_message(self, chat_id, text, parse_mode=None):
        self.sent.append(text)


old_client = alerts.httpx.AsyncClient
old_admins = config.ADMIN_TG_IDS
config.ADMIN_TG_IDS = [777]

try:
    alerts.httpx.AsyncClient = fake_client(Resp(200, {"ok": True}))
    check("живой сайт — проблемы нет", asyncio.run(alerts.web_health()) is None)

    alerts.httpx.AsyncClient = fake_client(Resp(503, {"ok": False, "problems": ["база сайта: файла нет"]}))
    problem = asyncio.run(alerts.web_health())
    check("503 — проблема названа", bool(problem) and "503" in problem and "база сайта" in problem, str(problem))

    alerts.httpx.AsyncClient = fake_client(exc=alerts.httpx.ConnectError("refused"))
    problem = asyncio.run(alerts.web_health())
    check("сайт не отвечает — проблема названа", bool(problem) and "не отвечает" in problem, str(problem))

    bot = FakeBot()
    alerts.httpx.AsyncClient = fake_client(Resp(503, {"ok": False, "problems": ["база сайта: файла нет"]}))
    asyncio.run(alerts._check_web(bot))
    check("падение — владельцу ушло сообщение", len(bot.sent) == 1 and "ответил 503" in bot.sent[0], str(bot.sent))
    check("падение запомнено", (accounts.sess_get("alert:web") or {}).get("down") is True)

    asyncio.run(alerts._check_web(bot))
    check("второй раз в тот же час — без спама", len(bot.sent) == 1, str(bot.sent))

    alerts.httpx.AsyncClient = fake_client(Resp(200, {"ok": True}))
    asyncio.run(alerts._check_web(bot))
    check("восстановление — одно сообщение", len(bot.sent) == 2 and "снова отвечает" in bot.sent[1], str(bot.sent))
    check("состояние сброшено", (accounts.sess_get("alert:web") or {}).get("down") is False)

    asyncio.run(alerts._check_web(bot))
    check("повторное «жив» — без сообщений", len(bot.sent) == 2, str(bot.sent))
finally:
    alerts.httpx.AsyncClient = old_client
    config.ADMIN_TG_IDS = old_admins

print("ИТОГ:", "все проверки прошли" if not fails else f"провалов: {len(fails)} — {fails}")
sys.exit(1 if fails else 0)
