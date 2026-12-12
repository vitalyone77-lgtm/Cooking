"""Fair-use: месячные запасы платящего и бесплатного, общий пул проекта, мягкое снижение лимитов."""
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
config.LIMITS_FREE = "recipe=10/1,daymenu=3/1,week=1/3,missing=5/1,photo=3/1,label=3/1"
config.LIMITS_PREMIUM = "recipe=2/1,daymenu=2/1,week=1/2,missing=10/1,photo=5/1,label=10/1"
plans.reload()

# --- бесплатный: личный месячный запас ---
config.FREE_TEXT_MONTH = 3
config.FREE_PHOTO_MONTH = 2
config.FREE_MONTHLY_POOL = 0
FREE = 510001
seed(FREE, "recipe", 3)
check("бесплатный: 3 текстовых подбора уже были в этом месяце", usage.month_count(FREE, usage.TEXT_KINDS) == 3)
check("бесплатный: фото не считаются текстом", usage.month_count(FREE, usage.PHOTO_KINDS) == 0)
rid, why = usage.try_spend(FREE, "recipe", "web")
check("бесплатный: 4-й текстовый подбор в месяце отклонён", rid is None and why == usage.MONTH_TEXT, why)
check("в отказе есть совет дождаться 1-го числа и поддержать проект",
      "1-го числа" in why and "поддержать" in why.lower(), why)
rid, why = usage.try_spend(FREE, "missing", "web")
check("бесплатный: общий месячный запас распространяется на замены продуктов", rid is None and why == usage.MONTH_TEXT, why)
seed(FREE, "photo", 2)
rid, why = usage.try_spend(FREE, "photo", "web")
check("бесплатный: после 2 фото в месяце третье отклонено", rid is None and why == usage.MONTH_TEXT, why)
check("дневные лимиты бесплатного не тронуты", plans.limit(FREE, "recipe") == (10, 1), str(plans.limit(FREE, "recipe")))

# --- счётчик месяца не смешивает прошлый месяц ---
OLD = 510002
seed(OLD, "recipe", 5, ts=usage.month_start() - 120)
check("прошлый месяц в счётчик не входит", usage.month_count(OLD, usage.TEXT_KINDS) == 0)

# --- общий пул проекта ---
config.FREE_MONTHLY_POOL = 0
config.FREE_TEXT_MONTH = 100
before = usage.pool_used()
seed(510003, "recipe", 4)
base = usage.pool_used()
check("в пул добавились 4 бесплатные генерации", base == before + 4, f"{before} -> {base}")
config.FREE_MONTHLY_POOL = base
POOL = 510004
rid, why = usage.try_spend(POOL, "recipe", "web")
check("общий пул исчерпан: новый человек получает отказ", rid is None and why == usage.POOL_TEXT, why)
check("текст общего пула совпадает с личным", usage.POOL_TEXT == usage.MONTH_TEXT)
seed(510005, "recipe", 50, pay=1)
check("платящие не расходуют общий бесплатный пул", usage.pool_used() == base, str(usage.pool_used()))

# --- платящий: полные лимиты, затем мягкое снижение и бесплатный каскад ---
config.FREE_MONTHLY_POOL = 0
PAY = 520001
accounts.grant_days(PAY, 30, "payment")
plans.reload()
check("аккаунт считается платящим", plans.plan_of(PAY) == "premium")
check("платящий: без месячного запаса лимит полный", usage.effective_limit(PAY, "recipe") == (2, 1),
      str(usage.effective_limit(PAY, "recipe")))
config.PREMIUM_TEXT_MONTH = 0
config.PREMIUM_TEXT_DAILY = 1
config.PREMIUM_PHOTO_MONTH = 2
plans.reload()
check("после месячного запаса дневной потолок рецептов мягко снижен",
      usage.effective_limit(PAY, "recipe") == (1, 1), str(usage.effective_limit(PAY, "recipe")))
check("счётчик «осталось» показывает мягкий лимит", usage.left(PAY, "recipe") == (1, 1, 1), str(usage.left(PAY, "recipe")))
rid, why = usage.try_spend(PAY, "recipe", "web")
check("платящий после запаса: первый подбор в день проходит", bool(rid), why)
check("включён бесплатный каскад моделей", ai.CHEAP.get() is True)
rid, why = usage.try_spend(PAY, "recipe", "web")
check("платящий после запаса: второй подбор в день отклонён дневным потолком",
      rid is None and "Лимит" in why, why)
seed(PAY, "photo", 2)
check("платящий: после месячного запаса фото — 1 в день",
      usage.effective_limit(PAY, "photo") == (1, 1), str(usage.effective_limit(PAY, "photo")))
config.GROQ_API_KEY, config.OPENROUTER_API_KEY, config.DEEPSEEK_API_KEY = "test", "test", "test"
check("бесплатный каскад: Groq первым, DeepSeek последним",
      (lambda ch: ch[0][0] == "groq" and ch[-1][0] == "deepseek")(ai.provider_chain()),
      str(ai.provider_chain()))

# --- аноним ---
ANO = "w600001"
config.LIMITS_ANON = "recipe=1/1,daymenu=0/1,week=0/3,missing=1/1,photo=0/1"
config.FREE_TEXT_MONTH = 3
config.FREE_MONTHLY_POOL = 0
plans.reload()
seed(ANO, "recipe", 1, ts=time.time() - 60)
rid, why = usage.try_spend(ANO, "recipe", "web", ip="10.0.0.1")
check("аноним: дневной лимит 1/день работает", rid is None and "Лимит" in why and why != usage.MONTH_TEXT, why)

print("ИТОГО: упало", len(fails))
sys.exit(1 if fails else 0)
