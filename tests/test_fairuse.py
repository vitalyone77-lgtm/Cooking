"""Fair-use при месячных лимитах: лимиты по видам за месяц, общий пул проекта, дешёвый каскад платящего."""
import os
import sys
import time

PROJ = "/tmp/ct"
os.chdir(PROJ)
sys.path.insert(0, PROJ)
for f in ("usage_fu.db", "accounts_fu.db", "accounts_fu.db-wal", "accounts_fu.db-shm"):
    if os.path.exists(f):
        os.remove(f)
os.environ["USAGE_DB"] = PROJ + "/usage_fu.db"
os.environ["ACCOUNTS_DB"] = PROJ + "/accounts_fu.db"
os.environ["WEB_DATA_DIR"] = "web_data_fu"

import accounts
import ai
import config
import plans
import usage

fails = []


def check(n, c, x=""):
    print(("PASS " if c else "FAIL ") + n + ("" if c else f"  [{x}]"))
    if not c:
        fails.append(n)


def seed(uid, kind, n, pay=0, ts=None):
    for _ in range(n):
        usage._q("INSERT INTO gens(src, uid, kind, ts, ip, pay) VALUES (?,?,?,?,?,?)",
                 ("seed", str(uid), kind, ts if ts is not None else usage.month_start() + 60, None, pay))


config.PAYWALL_ENABLED = True
config.DAILY_GEN_CAP = 100000
config.DAILY_GEN_CAP_ANON = 0
config.WEB_IP_DAILY_GENS = 0
config.TRIAL_DAYS = 0
config.LIMITS_FREE = "recipe=3/m,daymenu=3/m,week=1/m,missing=2/m,photo=2/m,label=3/m,voice=5/m,foodai=5/m"
config.LIMITS_PREMIUM = "recipe=2/m,daymenu=2/m,week=1/m,missing=10/m,photo=5/m,label=10/m,voice=20/m,foodai=50/m"
plans.reload()

# --- бесплатный: месячные лимиты по видам ---
config.FREE_MONTHLY_POOL = 0
FREE = 510001
seed(FREE, "recipe", 3)
check("бесплатный: 3 рецепта уже были в этом месяце", usage.month_count(FREE, usage.TEXT_KINDS) == 3)
check("бесплатный: фото не считаются текстом", usage.month_count(FREE, usage.PHOTO_KINDS) == 0)
rid, why = usage.try_spend(FREE, "recipe", "web")
check("бесплатный: 4-й рецепт в месяце отклонён", rid is None and "в этом месяце" in why, why)
check("в отказе есть совет дождаться 1-го числа и поддержать проект",
      "1-го числа" in why and "поддержать" in why.lower(), why)
check("в отказе есть подсказка про «Книгу рецептов»", "Книг" in why, why)
seed(FREE, "missing", 2)
rid, why = usage.try_spend(FREE, "missing", "web")
check("бесплатный: замены продуктов считаются отдельным видом", rid is None and "в этом месяце" in why, why)
seed(FREE, "photo", 2)
rid, why = usage.try_spend(FREE, "photo", "web")
check("бесплатный: после 2 фото в месяце третье отклонено", rid is None and "в этом месяце" in why, why)
check("формат лимита — месяц", plans.limit(FREE, "recipe") == (3, "month"), str(plans.limit(FREE, "recipe")))
check("бесплатный: счётчик recipe и строка «осталось» видны",
      usage.left(FREE, "recipe") == (0, 3, "month") and usage.left_text(FREE, "recipe") == "Осталось в этом месяце: 0 из 3",
      f"{usage.left(FREE, 'recipe')} / {usage.left_text(FREE, 'recipe')}")

# --- счётчик месяца не смешивает прошлый месяц ---
OLD = 510002
seed(OLD, "recipe", 5, ts=usage.month_start() - 120)
check("прошлый месяц в счётчик не входит", usage.month_count(OLD, usage.TEXT_KINDS) == 0)

# --- общий пул проекта ---
before = usage.pool_used()
seed(510003, "recipe", 4)
base = usage.pool_used()
check("в пул добавились 4 бесплатные генерации", base == before + 4, f"{before} -> {base}")
config.FREE_MONTHLY_POOL = base
POOL = 510004
rid, why = usage.try_spend(POOL, "recipe", "web")
check("общий пул исчерпан: новый человек получает отказ", rid is None and why == usage.POOL_TEXT, why)
seed(510005, "recipe", 50, pay=1)
check("платящие не расходуют общий бесплатный пул", usage.pool_used() == base, str(usage.pool_used()))

# --- платящий: полные месячные лимиты, затем дешёвый каскад без дневного потолка ---
config.FREE_MONTHLY_POOL = 0
PAY = 520001
accounts.grant_days(PAY, 30, "payment")
plans.reload()
check("аккаунт считается платящим", plans.plan_of(PAY) == "premium")
check("платящий: лимит recipe в тарифе остаётся справочным", plans.limits_of("premium")["recipe"] == (2, "month"),
      str(plans.limits_of("premium")["recipe"]))
config.PREMIUM_TEXT_MONTH = 100
plans.reload()
ai.set_cheap(False)
passed = [usage.try_spend(PAY, "recipe", "web")[0] for _ in range(100)]
check("платящий: 100 рецептов в месяце проходят без отказа", all(passed) and ai.CHEAP.get() is False,
      str([p for p in passed if not p][:3]))
rid, why = usage.try_spend(PAY, "recipe", "web")
check("платящий: 101-й рецепт тоже проходит", bool(rid), why)
check("после 100 текстовых генераций включается бесплатный каскад", ai.CHEAP.get() is True)
config.PREMIUM_TEXT_MONTH = 0
plans.reload()
ai.set_cheap(False)
rid, why = usage.try_spend(PAY, "recipe", "web")
check("платящий: при PREMIUM_TEXT_MONTH=0 подбор проходит и сразу дешёвый каскад", bool(rid) and ai.CHEAP.get() is True, why)
check("платящий: счётчик recipe скрыт", usage.left(PAY, "recipe") is None and usage.left_text(PAY, "recipe") == "",
      f"{usage.left(PAY, 'recipe')} / {usage.left_text(PAY, 'recipe')}")
rid, why = usage.try_spend(PAY, "recipe", "web")
check("платящий: рецепты после порога не упираются в месячный лимит", bool(rid) and not why, why)
config.GROQ_API_KEY, config.OPENROUTER_API_KEY, config.DEEPSEEK_API_KEY = "test", "test", "test"
check("бесплатный каскад: Groq первым, DeepSeek последним",
      (lambda ch: ch[0][0] == "groq" and ch[-1][0] == "deepseek")(ai.provider_chain()),
      str(ai.provider_chain()))

# --- аноним ---
ANO = "w600001"
config.LIMITS_ANON = "recipe=1/m,daymenu=0/m,week=0/m,missing=1/m,photo=1/m,label=0/m,voice=0/m,foodai=0/m"
plans.reload()
seed(ANO, "recipe", 1)
rid, why = usage.try_spend(ANO, "recipe", "web", ip="10.0.0.1")
check("аноним: месячный лимит 1/месяц работает", rid is None and "в этом месяце" in why and why != usage.MONTH_TEXT, why)
check("аноним: счётчик recipe виден", usage.left(ANO, "recipe") == (0, 1, "month") and usage.left_text(ANO, "recipe") != "",
      f"{usage.left(ANO, 'recipe')} / {usage.left_text(ANO, 'recipe')}")

print("ИТОГО: упало", len(fails))
sys.exit(1 if fails else 0)
