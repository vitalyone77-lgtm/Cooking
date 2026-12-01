"""Счётчики админки: подписи колонок партнёров, нормализация ref_ при записи, запрет кодов ref_."""
import os
import re
import sys

PROJ = "/tmp/ct"
os.chdir(PROJ)
sys.path.insert(0, PROJ)
for f in ("accounts_ac.db", "accounts_ac.db-wal", "accounts_ac.db-shm", "usage_ac.db",
          "usage_ac.db-wal", "usage_ac.db-shm"):
    if os.path.exists(f):
        os.remove(f)
os.environ["ACCOUNTS_DB"] = PROJ + "/accounts_ac.db"
os.environ["USAGE_DB"] = PROJ + "/usage_ac.db"
os.environ["WEB_DATA_DIR"] = "web_data_ac"

import accounts
import partners

fails = []


def check(n, c, x=""):
    print(("PASS " if c else "FAIL ") + n + ("" if c else f"  [{x}]"))
    if not c:
        fails.append(n)


def ref_of(uid):
    r = accounts._q("SELECT ref FROM refs WHERE uid=?", (str(uid),), one=True)
    return r[0] if r else None


accounts.set_ref(1001, "ref_x")
check("set_ref: ведущий ref_ срезан", ref_of(1001) == "x", ref_of(1001))
accounts.set_ref(1002, "Anna")
check("set_ref: регистр сохранён", ref_of(1002) == "Anna", ref_of(1002))

try:
    partners.ensure("ref_bad")
    raised = False
except ValueError:
    raised = True
check("ensure: код ref_ запрещён", raised)

p = partners.ensure("good")
check("ensure: обычный код создаётся", bool(p) and p["code"] == "good", str(p))

accounts.set_ref(1003, "good")
accounts.set_ref(1004, "good")
s = partners.stats(partners.get("good"))
row = next((r for r in accounts.ref_stats() if r["ref"] == "good"), {})
check("stats: те же люди, что в ref_stats", s["users"] == 2 and row.get("users") == s["users"], f"{s['users']}/{row.get('users')}")

idx = open("web/admin.html", encoding="utf-8").read()
check("админка: заголовки партнёров с «Переходы»",
      "<th>Код</th><th>%</th><th>Переходы</th><th>Пришли</th><th>Оплатили</th><th>Выручка</th><th>К выплате</th><th>Кабинет</th>" in idx)
mt = re.search(r"function partnerRow\(p\)\{(.*?)\}", idx, re.S)
rowjs = mt.group(1) if mt else ""
expect = "'<td>'+p.clicks+'</td><td>'+p.users+'</td><td>'+p.buyers+'</td><td>'+num(p.gross)+'</td><td>'+num(p.due)+'</td>'"
check("админка: clicks → Переходы, buyers → Оплатили", expect in rowjs, rowjs[:300])
check("админка: пустое состояние на 8 колонок", '<tr><td colspan="8">Партнёров пока нет' in idx)
check("админка: метка без искусственного ref_", "ref_'+esc(r.ref)" not in idx)
check("админка: у агрегата «друзья» нет кнопки копирования (по флагу)", "r.aggregate?'':" in idx and "refLink(r.ref)" in idx and 'r.ref==="Друзья"' not in idx)

print("ИТОГО: упало", len(fails))
sys.exit(1 if fails else 0)
