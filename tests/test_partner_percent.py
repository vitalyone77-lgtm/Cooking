"""Партнёры: индивидуальный процент, админка, пароль кабинета, команда /partner код %70."""
import asyncio
import os
import sys
from types import SimpleNamespace

PROJ = "/tmp/ct"
os.chdir(PROJ)
sys.path.insert(0, PROJ)
for f in ("usage_pp.db", "accounts_pp.db", "accounts_pp.db-wal", "accounts_pp.db-shm"):
    if os.path.exists(f):
        os.remove(f)
os.environ["USAGE_DB"] = PROJ + "/usage_pp.db"
os.environ["ACCOUNTS_DB"] = PROJ + "/accounts_pp.db"
os.environ["WEB_DATA_DIR"] = "web_data_pp"

from fastapi.testclient import TestClient
import accounts
import bot_social
import config
import partners
import web_api

config.ADMIN_PASSWORD, config.PARTNER_PASSWORD, config.WEB_SECRET = "owner-pass-2", "partner-pass-2", "secret-pp"
config.ADMIN_TG_IDS = (555001,)

fails = []


def check(name, ok, extra=""):
    print(("PASS " if ok else "FAIL ") + name + ("" if ok else f" :: {extra}"))
    if not ok:
        fails.append(name)


# ---------- 1. процент при создании и смене ----------
check("процент: создаётся с заданным", partners.ensure("ppone", 70)["share"] == 70)
check("процент: повторный ensure не сбрасывает", partners.ensure("ppone")["share"] == 70)
check("процент: ноль допустим", partners.ensure("ppzero", 0)["share"] == 0)
check("процент: смена существующему", partners.set_share("ppone", 55) and partners.get("ppone")["share"] == 55)
check("процент: несуществующий код не меняется", partners.set_share("ppnone", 50) is False)
for bad in (-1, 101):
    try:
        partners.set_share("ppone", bad)
        check(f"процент: {bad} отклоняется", False)
    except ValueError:
        check(f"процент: {bad} отклоняется", True)
try:
    partners.ensure("x", 50)
    check("процент: короткий код отклоняется", False)
except ValueError:
    check("процент: короткий код отклоняется", True)

# ---------- 2. расчёт по индивидуальному проценту ----------
accounts.set_ref(9101, "ppone")
accounts.apply_payment("pw:pp1", 9101, 1000, "RUB", 30, "month")
_s = partners.stats(partners.get("ppone"))
check("расчёт: доля по текущему проценту", _s["unpaid"] == 1000 and _s["due"] == 503.25, str(_s)[:200])
check("расчёт: база = оплаты − налог − комиссия", round(_s["unpaid"] - _s["tax"] - _s["fee"], 2) == 915)
partners.set_share("ppone", 90)
check("расчёт: новый процент применяется к остатку", partners.stats(partners.get("ppone"))["due"] == 823.5)
partners.set_share("ppone", 55)

# ---------- 3. GET /admin/api/partners — только владелец ----------
with TestClient(web_api.app) as cl:
    check("админка: аноним — 401", cl.get("/admin/api/partners").status_code == 401)
    cl.post("/admin/login", json={"password": "partner-pass-2"})
    check("админка: партнёр — 403", cl.get("/admin/api/partners").status_code == 403)
    cl.cookies.clear()
    cl.post("/admin/login", json={"password": "owner-pass-2"})
    r = cl.get("/admin/api/partners")
    j = r.json() if r.status_code == 200 else {}
    item = next((x for x in j.get("items", []) if x["code"] == "ppone"), {})
    check("админка: владелец видит партнёров", r.status_code == 200 and item.get("share") == 55 and item.get("due") == 503.25, r.text[:200])
    check("админка: пароль кабинетов в ответе", j.get("cabinet_password") == "partner-pass-2")
    check("админка: личная ссылка кабинета", item.get("links", {}).get("cabinet", "").endswith("/partner/" + partners.get("ppone")["token"]))

    # ---------- 4. POST /admin/api/partner/{code}/share ----------
    check("смена: аноним — 401", TestClient(web_api.app).post("/admin/api/partner/ppone/share", json={"share": 60}).status_code == 401)
    check("смена: нет кода — 404", cl.post("/admin/api/partner/ppnone/share", json={"share": 60}).status_code == 404)
    for bad in ("abc", 101, -1, None):
        r = cl.post("/admin/api/partner/ppone/share", json={"share": bad})
        check(f"смена: {bad!r} — 400", r.status_code == 400, r.text[:120])
    r = cl.post("/admin/api/partner/ppone/share", json={"share": 70})
    check("смена: владелец меняет процент", r.status_code == 200 and r.json()["share"] == 70 and partners.get("ppone")["share"] == 70, r.text[:120])
    log = accounts.admin_log_list(50)
    check("смена: запись в журнале", any(x["who"] == "owner" and x["action"] == "процент партнёра" and x["details"] == "ppone: 55 → 70" for x in log), str(log[:5]))
    check("смена: новый процент в расчёте", partners.stats(partners.get("ppone"))["due"] == 640.5)

    # ---------- 5. кабинет без пароля открыт, page() ----------
    tok = partners.get("ppone")["token"]
    config.PARTNER_PASSWORD = ""
    r = cl.get("/partner/" + tok)
    check("кабинет без пароля: открыт", r.status_code == 200 and "Накоплено к выплате" in r.text and "Введите пароль" not in r.text)
    check("кабинет: база для расчёта", "База для расчёта" in r.text and "915" in r.text, r.text[:200])
    check("кабинет: примечание про текущий процент", "Расчёт по текущему проценту с последней выплаты" in r.text)
    check("кабинет: доля по индивидуальному проценту", "Ваша доля 70%" in r.text)
    check("кабинет: no-store и noindex", r.headers.get("cache-control") == "no-store" and r.headers.get("x-robots-tag") == "noindex")

    # ---------- 6. вход по паролю ----------
    config.PARTNER_PASSWORD = "partner-pass-2"
    r = cl.get("/partner/" + tok)
    check("пароль: форма вместо сумм", r.status_code == 200 and "Введите пароль" in r.text and "Накоплено к выплате" not in r.text and f'/partner/{tok}/login' in r.text)
    check("пароль: форма закрыта от поиска", "noindex" in r.text)
    r = cl.post(f"/partner/{tok}/login", data={"password": "wrong"}, headers={"X-Real-IP": "10.0.0.1"}, follow_redirects=False)
    check("пароль: неверный — 401", r.status_code == 401)
    r = cl.post(f"/partner/{tok}/login", data={"password": "partner-pass-2"}, headers={"X-Real-IP": "10.0.0.2"}, follow_redirects=False)
    cab = cl.cookies.get("cab")
    check("пароль: верный — 303 и cookie", r.status_code == 303 and r.headers["location"] == "/partner/" + tok and cab and cab.startswith(tok + "."), str(r.headers))
    r = cl.get("/partner/" + tok)
    check("пароль: cookie открывает кабинет", r.status_code == 200 and "Накоплено к выплате" in r.text)

    # ---------- 7. подпись cookie привязана к токену и паролю ----------
    tok2 = partners.ensure("ppother", 80)["token"]
    r = cl.get("/partner/" + tok2, cookies={"cab": cab})
    check("cookie: чужой токен не открывает", r.status_code == 200 and "Введите пароль" in r.text)
    config.PARTNER_PASSWORD = "partner-pass-new"
    r = cl.get("/partner/" + tok, cookies={"cab": cab})
    check("cookie: смена пароля гасит вход", r.status_code == 200 and "Введите пароль" in r.text)
    r = cl.post(f"/partner/{tok}/login", data={"password": "partner-pass-2"}, headers={"X-Real-IP": "10.0.0.3"}, follow_redirects=False)
    check("cookie: старый пароль больше не подходит", r.status_code == 401)
    config.PARTNER_PASSWORD = "partner-pass-2"
    cl.cookies.clear()

    # ---------- 8. лимит 5 неудач за 10 минут на IP ----------
    ip = "10.9.9.9"
    codes = []
    for _ in range(6):
        codes.append(cl.post(f"/partner/{tok}/login", data={"password": "wrong"}, headers={"X-Real-IP": ip}, follow_redirects=False).status_code)
    check("лимит: 5 неудач, затем 429", codes[:5] == [401] * 5 and codes[5] == 429, str(codes))
    r = cl.post(f"/partner/{tok}/login", data={"password": "partner-pass-2"}, headers={"X-Real-IP": ip}, follow_redirects=False)
    check("лимит: даже верный пароль ждёт", r.status_code == 429)
    r = cl.post(f"/partner/{tok}/login", data={"password": "partner-pass-2"}, headers={"X-Real-IP": "10.9.9.10"}, follow_redirects=False)
    check("лимит: другой IP входит", r.status_code == 303)

# ---------- 9. бот: /partner код %70 ----------
def run(args):
    texts = []

    class Msg:
        chat = SimpleNamespace(id=555001)

        async def answer(self, text, **kw):
            texts.append(text)

    asyncio.run(bot_social.cmd_partner(Msg(), SimpleNamespace(args=args)))
    return texts[0] if texts else ""


t = run("ppbot")
check("бот: создан с 80%", "Процент: 80%" in t, t[:80])
t = run("ppbot %70")
check("бот: смена процента", "Процент: 70%" in t and partners.get("ppbot")["share"] == 70, t[:80])
log = accounts.admin_log_list(50)
check("бот: смена в журнале", any(x["action"] == "процент партнёра" and x["details"] == "ppbot: 80 → 70" for x in log))
t = run("ppbot 123456")
check("бот: голый номер — это tg_id, не процент", "Привязан к tg_id 123456" in t and partners.get("ppbot")["owner_tg"] == "123456" and partners.get("ppbot")["share"] == 70, t[:120])
t = run("ppbot %101")
check("бот: процент вне 0–100 отклоняется", "0 до 100" in t and partners.get("ppbot")["share"] == 70, t[:120])
t = run("ppbot %abc")
check("бот: нечисловой процент отклоняется", "0 до 100" in t and partners.get("ppbot")["share"] == 70, t[:120])
t = run("ppbot %0")
check("бот: 0% допустим", "Процент: 0%" in t and partners.get("ppbot")["share"] == 0, t[:80])

print()
if fails:
    print(f"ПРОВАЛЕНО {len(fails)}: " + ", ".join(fails))
    sys.exit(1)
print("ВСЕ ПРОВЕРКИ ПРОЙДЕНЫ")
