"""Промо-набор «Что умеет Кухонный помощник»: 9 карточек 1200×900 и скрипт выгрузки."""
import hashlib
import io
import os
import subprocess
import sys
import tempfile

PROJ = "/tmp/ct"
os.chdir(PROJ)
sys.path.insert(0, PROJ)
for f in ("usage_promo_cards.db", "accounts_promo_cards.db", "accounts_promo_cards.db-wal",
          "accounts_promo_cards.db-shm", "user_data.json"):
    if os.path.exists(f):
        os.remove(f)
os.environ["USAGE_DB"] = PROJ + "/usage_promo_cards.db"
os.environ["ACCOUNTS_DB"] = PROJ + "/accounts_promo_cards.db"
os.environ["WEB_DATA_DIR"] = "web_data_promo_cards"

from PIL import Image

import cards

fails = []


def check(n, c, x=""):
    print(("PASS " if c else "FAIL ") + n + ("" if c else f"  [{x}]"))
    if not c:
        fails.append(n)


items = cards.promo_cards()
names = [i["filename"] for i in items]
check("9 карточек", len(items) == 9, str(names))
check("имена по порядку 01…09",
      names == ["01_cover.png", "02_recipes.png", "03_photo.png", "04_menus.png", "05_shopping.png",
                "06_cart.png", "07_label.png", "08_cooking.png", "09_support.png"], str(names))
check("все карточки — PNG 1200×900 без ошибок",
      all(i["png"][:8] == b"\x89PNG\r\n\x1a\n" and Image.open(io.BytesIO(i["png"])).size == (1200, 900)
          for i in items),
      str([(i["filename"], Image.open(io.BytesIO(i["png"])).size if i["png"][:4] == b"\x89PNG" else "no") for i in items]))
check("все карточки разные", len({hashlib.md5(i["png"]).hexdigest() for i in items}) == 9)
check("у каждой карточки есть заголовок, подпись и стиль",
      all(i["title"] and i["subtitle"] and i["badge"] and i["style"] in cards.PALETTES for i in items))

titles = " ".join(i["title"].lower() for i in items)
subs = " ".join(i["subtitle"].lower() for i in items)
need = {"рецепт": "рецепт", "холодильник": "холодильник", "меню": "меню", "покупки": "список покупок",
        "вкусвилл": "вкусвилл", "состав": "состав", "меры": "меры", "кбжу": "кбжу", "поддержка": "поддерж"}
for what, needle in need.items():
    check(f"в наборе есть карточка про {what}", needle in titles or needle in subs, f"{titles} / {subs}")
check("в карточке поддержки — цена от 99 ₽",
      any("99 ₽" in i["subtitle"] for i in items), str([i["subtitle"] for i in items]))
check("повторная генерация даёт те же файлы",
      [hashlib.md5(i["png"]).hexdigest() for i in cards.promo_cards()]
      == [hashlib.md5(i["png"]).hexdigest() for i in items])

# ---------- скрипт выгрузки ----------
script = os.path.join(PROJ, "scripts", "make_promo_cards.py")
with tempfile.TemporaryDirectory() as tmp:
    out = os.path.join(tmp, "promo")
    r = subprocess.run([sys.executable, script, "--out", out], capture_output=True, text=True, encoding="utf-8")
    files = sorted(os.listdir(out)) if os.path.isdir(out) else []
    check("скрипт сохраняет 9 PNG и завершается без ошибок",
          r.returncode == 0 and files == names, f"{r.returncode} {files} {r.stderr[-300:]}")
    def disk_size(path):
        with Image.open(path) as im:
            return im.size

    check("файлы на диске — PNG 1200×900",
          all(disk_size(os.path.join(out, f)) == (1200, 900) for f in files), str(files))

    out2 = os.path.join(tmp, "spring")
    r2 = subprocess.run([sys.executable, script, "--out", out2, "--season", "spring"],
                        capture_output=True, text=True, encoding="utf-8")
    files2 = sorted(os.listdir(out2)) if os.path.isdir(out2) else []
    cover_same = (open(os.path.join(out, "01_cover.png"), "rb").read()
                  == open(os.path.join(out2, "01_cover.png"), "rb").read()) if files2 else False
    recipes_differ = (open(os.path.join(out, "04_menus.png"), "rb").read()
                      != open(os.path.join(out2, "04_menus.png"), "rb").read()) if files2 else False
    check("--season spring меняет сезонные карточки, но не обложку",
          r2.returncode == 0 and len(files2) == 9 and cover_same and recipes_differ,
          f"{r2.returncode} {files2} cover_same={cover_same} differ={recipes_differ}")

print()
print("ИТОГ:", "ВСЁ ОК" if not fails else f"ОШИБКИ: {fails}")
sys.exit(1 if fails else 0)
