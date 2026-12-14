"""Обложки праздничного набора: у каждого блюда своя сцена, а не одна картинка на всю тему.

Владелец 15.12.2026: «для каждого типа карточка — свой сет блюд». До правки все 7 карточек
«Новогоднего стола» рисовали одну и ту же сцену, менялся только ярлык (салат, горячее, ...).
"""
import hashlib
import os
import sys

PROJ = "/tmp/ct"
os.chdir(PROJ)
sys.path.insert(0, PROJ)

import cards

fails = []


def check(name, cond, extra=""):
    print(("PASS " if cond else "FAIL ") + name + (f"  [{extra}]" if extra and not cond else ""))
    if not cond:
        fails.append(name)


def cover(variant: str) -> bytes:
    # подпись одинаковая: сравниваем именно сцену, а не текст на карточке
    return cards.post_card("Новогодний стол", "", style="newyear", size=(1200, 900),
                           badge="Новогодний стол", variant=variant)


DISHES = ["закуска", "салат", "горячее", "рыба", "гарнир", "десерт", "напиток"]
imgs = {v: cover(v) for v in DISHES}
hashes = {v: hashlib.sha256(img).hexdigest() for v, img in imgs.items()}
default = cover("")
default_hash = hashlib.sha256(default).hexdigest()

check("все 7 карточек отрисовались", all(len(img) > 20_000 for img in imgs.values()),
      str({v: len(i) for v, i in imgs.items()}))
check("у каждого блюда своя картинка", len(set(hashes.values())) == len(DISHES),
      f"уникальных {len(set(hashes.values()))} из {len(DISHES)}")
check("ни один вариант не совпал с общей сценой", all(h != default_hash for h in hashes.values()))
check("повторный рендер того же блюда совпадает", cover("салат") == imgs["салат"])
check("неизвестный ярлык — прежняя общая сцена", cover("что-то ещё") == default)
check("общая сцена отличается от салата", default != imgs["салат"])

# старые карточки и промо-набор не должны пострадать от нового параметра
old = cards.post_card("Суп", "Простой суп", style="default", size=(1200, 630))
check("обычная карточка рецепта рисуется", len(old) > 20_000, str(len(old)))
promo = cards.promo_cards((1200, 900))
check("промо-набор по-прежнему 9 карточек 1200×900", len(promo) == 9 and all(len(p["png"]) > 20_000 for p in promo),
      str([p["filename"] for p in promo]))

print("ИТОГ:", "все проверки прошли" if not fails else f"провалов: {len(fails)} — {fails}")
sys.exit(1 if fails else 0)
