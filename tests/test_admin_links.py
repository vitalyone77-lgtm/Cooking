"""Единая таблица «Ссылки и промокоды»: API /admin/api/links, флаг aggregate у «друзей»,
видимость по ролям, метрики и сортировка, статика админки."""
import os
import re
import sys
import time

PROJ = "/tmp/ct"
os.chdir(PROJ)
sys.path.insert(0, PROJ)
for f in ("accounts_links.db", "accounts_links.db-wal", "accounts_links.db-shm",
          "usage_links.db", "usage_links.db-wal", "usage_links.db-shm"):
    if os.path.exists(f):
        os.remove(f)
os.environ["ACCOUNTS_DB"] = PROJ + "/accounts_links.db"
os.environ["USAGE_DB"] = PROJ + "/usage_links.db"
os.environ["WEB_DATA_DIR"] = "web_data_links"

from fastapi.testclient import TestClient
import config
config.LIMITS_FREE = "recipe=3/1,daymenu=1/7,week=0/3,missing=2/1,photo=1/1"
config.PREMIUM_PLANS = "month=30:199:150,year=365:1990:1500"
config.ADMIN_PASSWORD, config.PARTNER_PASSWORD, config.WEB_SECRET = "owner-pass-1", "partner-pass-1", "secret-x"
config.PROMO_CODES = ""

import accounts
import partners
import plans
import usage
import web_api

fails = []


def check(n, c, x=""):
    print(("PASS " if c else "FAIL ") + n + ("" if c else f"  [{x}]"))
    if not c:
        fails.append(n)


# ---- данные: две обычные метки, «друзья», партнёр, промокод ----
accounts.set_ref(1001, "anna")
accounts.set_ref(1002, "anna")
accounts.set_ref(1003, "bob")
accounts.set_ref(2001, "fr_abc")
accounts.set_ref(2002, "fr_def")
accounts.set_ref(3001, "blogger")
partners.ensure("blogger")
accounts.apply_payment("pw:l1", 1001, 290, "RUB", 30, "month")
accounts.apply_payment("pw:l2", 2001, 500, "RUB", 30, "month")
accounts.apply_payment("pw:l3", 3001, 290, "RUB", 30, "month")
accounts.promo_save([{"code": "promo1", "days": 7, "max_uses": 5, "valid_days": 0}], "owner")
accounts.use_promo(4001, "promo1")
accounts.apply_payment("pw:l4", 4001, 199, "RUB", 30, "month")

refs = {r["ref"]: r for r in accounts.ref_stats()}
fr = refs.get("друзья") or {}
ana = refs.get("anna") or {}
check("ref_stats: у «друзей» aggregate=True", fr.get("aggregate") is True, str(fr))
check("ref_stats: у обычной метки aggregate=False", ana.get("aggregate") is False, str(ana))


def login(cl, pw):
    cl.cookies.clear()
    return cl.post("/admin/login", json={"password": pw})


def items_for(cl, q=""):
    r = cl.get("/admin/api/links" + (("?" + q) if q else ""))
    return r, (r.json().get("items", []) if r.status_code == 200 else [])


with TestClient(web_api.app) as cl:
    r, its = items_for(cl)
    check("аноним: 401", r.status_code == 401, r.status_code)
    check("пароль владельца принимается", login(cl, "owner-pass-1").status_code == 200)

    r, its = items_for(cl)
    types = {x["type"] for x in its}
    check("owner: три типа строк", r.status_code == 200 and types == {"ref", "partner", "promo"}, f"{r.status_code} {types}")
    check("owner: «друзья» одной строкой aggregate", any(x["type"] == "ref" and x["aggregate"] and x["code"] == "друзья" for x in its))

    anna = next((x for x in its if x["type"] == "ref" and x["code"] == "anna"), {})
    check("метрики метки = ref_stats",
          anna.get("users") == ana.get("users") and anna.get("paid") == ana.get("paid_users")
          and abs((anna.get("revenue") or 0) - (ana.get("amount") or 0)) < 0.01, str(anna))

    p = partners.get("blogger")
    s = partners.stats(p)
    pr = next((x for x in its if x["type"] == "partner" and x["code"] == "blogger"), {})
    check("метрики партнёра = partners.stats",
          pr.get("percent") == p["share"] and pr.get("clicks") == s["clicks"] and pr.get("users") == s["users"]
          and pr.get("paid") == s["buyers"] and abs((pr.get("revenue") or 0) - s["gross"]) < 0.01
          and abs((pr.get("due") or 0) - s["due"]) < 0.01, str(pr))

    ps = accounts.promo_stats_detailed()[0]
    xr = next((x for x in its if x["type"] == "promo" and x["code"] == ps["code"]), {})
    check("метрики промокода = promo_stats_detailed",
          xr.get("users") == ps["used"] and xr.get("paid") == ps["paid_users"]
          and abs((xr.get("revenue") or 0) - ps["revenue_rub"]) < 0.01
          and xr.get("stars") == ps["revenue_stars"], str(xr))

    def codes(q):
        rr, ii = items_for(cl, q)
        return [x["code"] for x in ii] if rr.status_code == 200 else []

    def revs(q):
        rr, ii = items_for(cl, q)
        return [x.get("revenue") or 0 for x in ii] if rr.status_code == 200 else []

    d = revs("sort=revenue&dir=desc")
    a = revs("sort=revenue&dir=asc")
    check("сортировка revenue desc", d == sorted(d, reverse=True) and bool(d) and d[0] == 500, str(d))
    check("сортировка revenue asc", a == sorted(a) and bool(a) and a[-1] == 500, str(a))
    check("по умолчанию revenue desc", revs("") == d, str(revs("")))
    paid_asc = codes("sort=paid&dir=asc")
    paid_desc = codes("sort=paid&dir=desc")
    check("сортировка paid меняет порядок", paid_asc and paid_asc[0] == "bob" and paid_desc and paid_desc[0] != "bob",
          f"{paid_asc[:3]} / {paid_desc[:3]}")

    check("пароль партнёра принимается", login(cl, "partner-pass-1").status_code == 200)
    r, its = items_for(cl, "sort=revenue&dir=desc")
    check("partner: только refs", r.status_code == 200 and bool(its) and {x["type"] for x in its} == {"ref"},
          f"{r.status_code} {[x['type'] for x in its][:5]}")
    check("partner: без промокодов и партнёрских полей",
          not any(x["type"] in ("promo", "partner") for x in its) and "cabinet_password" not in r.text
          and "due" not in (its[0] if its else {}), r.text[:200])

idx = open("web/admin.html", encoding="utf-8").read()
start = idx.find("Ссылки и промокоды")
end = idx.find("Ссылки для продвижения")
seg = idx[start:end] if start >= 0 and end > start else ""
check("админка: единая таблица над блоками управления", bool(seg) and 'id="m-links"' in seg, seg[:80])
heads = ["Метка/Код", "Тип", "%", "Переходы", "Пришли", "Оплатили", "Выручка", "⭐"]
pos = [seg.find("<th>" + h) for h in heads]
check("админка: заголовки и порядок колонок", all(p >= 0 for p in pos) and pos == sorted(pos), str(pos))
check("админка: кнопки сортировки по колонкам",
      '[data-lsort]' in idx and 'data-lsort="revenue"' in idx and 'data-lsort="paid"' in idx
      and 'getAttribute("data-lsort")' in idx)
check("админка: копирование скрыто по aggregate, не по строке",
      "r.aggregate?" in idx and 'r.ref==="друзья"' not in idx and 'r.ref==="Друзья"' not in idx)
mt = re.search(r"function loadLinks\(\)\{(.*?)\n\}", idx, re.S)
check("админка: у единой таблицы нет кнопки копирования", bool(mt) and "data-copy" not in mt.group(1))

print("ИТОГО: упало", len(fails))
sys.exit(1 if fails else 0)
