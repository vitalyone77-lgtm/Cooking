"""Крайние данные графика дневника: тонкие сегменты БЖУ, нули, пустые серии, масштаб.

Проверяем не только «не упало»: PNG нужного размера и высота столбика по калориям.
Плюс деградация профиля: если график не нарисовался, экран всё равно отдаёт текст.
"""
import io
import logging
import os
import sys
from datetime import date, timedelta

PROJ = "/tmp/ct"
os.chdir(PROJ)
sys.path.insert(0, PROJ)
for f in ("usage_charts.db", "usage_charts.db-wal", "usage_charts.db-shm",
          "accounts_charts.db", "accounts_charts.db-wal", "accounts_charts.db-shm", "user_data.json"):
    if os.path.exists(f):
        os.remove(f)
os.environ["USAGE_DB"] = PROJ + "/usage_charts.db"
os.environ["ACCOUNTS_DB"] = PROJ + "/accounts_charts.db"
os.environ["WEB_DATA_DIR"] = "web_data_charts"
os.environ.setdefault("BOT_TOKEN", "42:TEST")

from PIL import Image

import accounts
import bot_profile
import charts

fails = []


def check(n, c, x=""):
    print(("PASS " if c else "FAIL ") + n + ("" if c else f"  [{x}]"))
    if not c:
        fails.append(n)


def png_ok(data):
    if not data or data[:8] != b"\x89PNG\r\n\x1a\n":
        return False
    return Image.open(io.BytesIO(data)).size == (1200, 675)


def one_day(kcal, protein=0.0, fat=0.0, carb=0.0, day=None):
    return [{"day": day or date.today().isoformat(), "kcal": kcal,
             "protein": protein, "fat": fat, "carb": carb, "n": 1}]


def ymax_for(kcal, tdee=None):
    raw = max([kcal] + [tdee or 0, 1000]) * 1.12
    return int(-(-raw // 500) * 500)


def bar_height(data, kcal, tdee=None):
    """Высота закрашенной части столбика в центре единственного дня (пиксели)."""
    im = Image.open(io.BytesIO(data)).convert("RGB")
    colors = {tuple(int(h[i:i + 2], 16) for i in (1, 3, 5))
              for h in list(charts.MACRO_COLORS.values()) + [charts.NO_MACRO]}
    x = 630                                                    # left 120, right 1140, один день -> центр
    ys = [y for y in range(0, 521) if im.getpixel((x, y)) in colors]
    return (max(ys) - min(ys) + 1) if ys else 0


def draw_case(name, series, tdee=None, weights=None):
    try:
        data = charts.diary_chart(series, tdee, weights)
    except Exception as e:
        check(name, False, f"{type(e).__name__}: {e}")
        return None
    check(name, png_ok(data), "не PNG 1200x675")
    return data


# ---------- дни с вырожденными сегментами БЖУ ----------
cases = [
    ("день с почти нулевыми углеводами (173 ккал, Б 14, Ж 12,7, У 0,8)", one_day(173, 14, 12.7, 0.8)),
    ("день с нулевыми жирами", one_day(173, 14, 0, 20)),
    ("день с нулевым белком", one_day(173, 0, 12.7, 20)),
    ("день с нулевыми калориями", one_day(0, 0, 0, 0)),
    ("все три макроса по нулю, калории есть", one_day(173, 0, 0, 0)),
    ("очень большие калории (масштаб ymax)", one_day(9000, 200, 300, 1000)),
    ("серия из одного дня", one_day(1200, 30, 40, 150)),
    ("значение ровно на уровне tdee", one_day(2000, 75, 70, 250), 2000),
]
for item in cases:
    name, ser = item[0], item[1]
    tdee = item[2] if len(item) > 2 else None
    draw_case(name, ser, tdee)

data = draw_case("пустая серия", [], None)
check("пустая серия: картинка без столбиков", data is not None and bar_height(data, 0) == 0)

# 30 дней подряд: один день с тонкими углеводами, остальные обычные
start = date.today() - timedelta(days=29)
month = []
for i in range(30):
    d = (start + timedelta(days=i)).isoformat()
    if i == 10:
        month.append({"day": d, "kcal": 173, "protein": 14, "fat": 12.7, "carb": 0.8, "n": 1})
    else:
        month.append({"day": d, "kcal": 1800 + i * 10, "protein": 90, "fat": 70, "carb": 200, "n": 3})
draw_case("30 дней подряд с тонким сегментом", month, 2200)

# Реальный профиль владельца: 02.12.2026 — 173 ккал, Б 14, Ж 12,7, У 0,8.
# Высокий день 08.11 (2895 ккал) поднимает ymax до 3500, и верхний сегмент
# углеводов становится ниже половины пикселя — именно этот случай падал в проде.
prod_days = {
    "2026-11-05": (143, 4.5, 5.7, 19.6),
    "2026-11-06": (1221, 32.4, 45.4, 171.0),
    "2026-11-07": (832, 37.0, 29.2, 103.8),
    "2026-11-08": (2895, 106.6, 95.0, 401.0),
    "2026-11-09": (605, 12.2, 19.7, 93.8),
    "2026-11-10": (2491, 65.1, 113.7, 302.6),
    "2026-11-11": (1033, 34.8, 40.6, 135.3),
    "2026-11-22": (1310, 81.9, 28.3, 182.5),
    "2026-11-24": (415, 19.0, 22.0, 36.0),
    "2026-12-02": (173, 14.0, 12.7, 0.8),
}
prod_like = []
start = date(2026, 11, 5)
for i in range(30):
    d = (start + timedelta(days=i)).isoformat()
    if d in prod_days:
        kcal, protein, fat, carb = prod_days[d]
        prod_like.append({"day": d, "kcal": kcal, "protein": protein, "fat": fat, "carb": carb, "n": 1})
    else:
        prod_like.append({"day": d, "kcal": 0, "protein": 0, "fat": 0, "carb": 0, "n": 0})
draw_case("реальный профиль: 02.12 с 0,8 г углеводов", prod_like, 2100)

# ---------- высота столбика соответствует калориям ----------
for kcal, tdee in ((1000, None), (173, None), (2000, 2000), (9000, None), (0, None)):
    data = draw_case(f"высота столбика: {kcal} ккал", one_day(kcal, 0, 0, 0), tdee)
    if data is not None:
        want = round((520 - 130) * kcal / ymax_for(kcal, tdee))
        got = bar_height(data, kcal, tdee)
        check(f"высота столбика {kcal} ккал ≈ {want} px (получено {got})", abs(got - want) <= 2, f"{got} vs {want}")

# ---------- график веса на крайних данных ----------
weight_cases = [
    ("вес: пустая серия", [], None),
    ("вес: одна точка", [{"day": "2026-11-01", "kg": 80}], None),
    ("вес: все значения равны", [{"day": "2026-11-01", "kg": 80}, {"day": "2026-11-02", "kg": 80}], 80),
    ("вес: цель совпадает с весом", [{"day": "2026-11-01", "kg": 80}, {"day": "2026-11-02", "kg": 81}], 80),
]
for name, ws, goal in weight_cases:
    try:
        data = charts.weight_chart(ws, goal)
        check(name, png_ok(data), "не PNG 1200x675")
    except Exception as e:
        check(name, False, f"{type(e).__name__}: {e}")

# ---------- деградация: график упал, профиль открылся ----------
uid = 881301
accounts.diary_add(uid, "пробный день", 173, protein=14, fat=12.7, carb=0.8)
accounts.energy_set(uid, "office_sport", 2100)

orig = charts.diary_chart


def boom(*args, **kwargs):
    raise ValueError("y1 must be greater than or equal to y0")


records = []


class Capture(logging.Handler):
    def emit(self, record):
        records.append(record)


handler = Capture()
log = logging.getLogger("bot_profile")
log.addHandler(handler)
old_level = log.level
log.setLevel(logging.ERROR)
charts.diary_chart = boom
try:
    try:
        text, markup, png = bot_profile._profile_main(uid, 30)
        err = ""
    except Exception as e:
        text = markup = png = None
        err = f"{type(e).__name__}: {e}"
finally:
    charts.diary_chart = orig
    log.removeHandler(handler)
    log.setLevel(old_level)

check("деградация: профиль вернул текст и разметку без png", bool(text) and markup is not None and png is None, err)
check("деградация: в журнал записан uid", any(r.levelno >= logging.ERROR and str(uid) in r.getMessage() for r in records),
      f"records={len(records)}")

print("\nИтог:", "всё ок" if not fails else "провалено: " + ", ".join(fails))
sys.exit(1 if fails else 0)
