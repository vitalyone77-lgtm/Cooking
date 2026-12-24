"""Обложки праздничного набора: у каждого блюда своя сцена, а не одна картинка на всю тему.

Владелец 15.12.2026: «для каждого типа карточка — свой сет блюд». До правки все 7 карточек
«Новогоднего стола» рисовали одну и ту же сцену, менялся только ярлык (салат, горячее, ...).
"""
import hashlib
import io
import os
import sys

PROJ = "/tmp/ct"
os.chdir(PROJ)
sys.path.insert(0, PROJ)

from PIL import Image

import cards
import calendar_themes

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

# ---------- категории блюд для всех стилей (сезоны, месяцы, праздники) ----------

section_codes = {c: cards.dish_code(c) for c in calendar_themes.SECTION_CODES}
check("у каждого раздела есть свой код блюда", all(section_codes.values()) and len(set(section_codes.values())) == 12,
      str(section_codes))
check("главное слово блюда важнее ингредиентов: овощной/куриный суп — суп",
      cards.dish_code("Овощной суп") == "суп" and cards.dish_code("Куриный суп с крупой") == "суп"
      and cards.dish_code("Овощной салат") == "салат",
      str([cards.dish_code(x) for x in ("Овощной суп", "Куриный суп с крупой", "Овощной салат")]))
check("название раздела с сезоном распознаётся как его код",
      all(cards.dish_code(f"{calendar_themes.SECTION_LABELS[c]}, зима") == section_codes[c]
          for c in calendar_themes.SECTION_CODES),
      str({c: cards.dish_code(f"{calendar_themes.SECTION_LABELS[c]}, зима") for c in calendar_themes.SECTION_CODES}))
social_labels = ["завтрак", "обед", "ужин", "перекус", "десерт", "суп", "по КБЖУ",
                 "подготовка к забегу", "набор массы", "сбалансированное блюдо", "аюрведа"]
check("разделы постов ВК распознаются", all(cards.dish_code(x) for x in social_labels),
      str({x: cards.dish_code(x) for x in social_labels}))
check("неизвестный вариант — без категории", cards.dish_code("") == "" and cards.dish_code("что-то ещё") == "")

holiday_codes = {key: [cards.dish_code(d["label"]) for d in h["days"]]
                 for key, h in calendar_themes.HOLIDAYS.items()}
check("ярлыки всех праздников распознаны и уникальны внутри праздника",
      all(all(v) and len(set(v)) == len(v) for v in holiday_codes.values()), str(holiday_codes))


def dish_card(style: str, variant: str) -> bytes:
    return cards.post_card("Рецепт дня", "", style=style, size=(1200, 900),
                           badge="Кухонный помощник", variant=variant)


def sha(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


for key, h in calendar_themes.HOLIDAYS.items():
    style = h.get("style") or "winter"
    default_h = sha(dish_card(style, ""))
    imgs = [dish_card(style, d["label"]) for d in h["days"]]
    hashes = [sha(x) for x in imgs]
    check(f"праздник {key}: у каждой категории своя сцена",
          all(len(x) > 20_000 for x in imgs) and len(set(hashes)) == len(hashes)
          and all(x != default_h for x in hashes),
          f"уникальных {len(set(hashes))} из {len(hashes)}")
    if imgs:
        check(f"праздник {key}: повторный рендер совпадает", dish_card(style, h["days"][0]["label"]) == imgs[0])

season_styles = [calendar_themes.SEASONS[s].get("style") or s for s in calendar_themes.SEASONS]
for style in season_styles:
    default = dish_card(style, "")
    default_h = sha(default)
    imgs = [dish_card(style, code) for code in calendar_themes.SECTION_CODES]
    hashes = [sha(x) for x in imgs]
    check(f"стиль {style}: 12 разделов дают 12 разных сцен",
          all(len(x) > 20_000 for x in imgs) and len(set(hashes)) == len(hashes)
          and all(x != default_h for x in hashes),
          f"уникальных {len(set(hashes))} из {len(hashes)}")
    corners = {Image.open(io.BytesIO(x)).convert("RGB").getpixel((4, 4)) for x in imgs + [default]}
    check(f"стиль {style}: у всех вариантов общий фон и рамка", len(corners) == 1, str(corners))

for style in cards.PALETTES:
    check(f"стиль {style}: неизвестный вариант — прежняя общая сцена",
          dish_card(style, "что-то ещё") == dish_card(style, ""))

check("карточка рецепта с категорией отличается от общей",
      cards.make_card("Куриная грудка", "⏱ Время: 30 мин | 👥 Порций: 2", style="winter", variant="суп")
      != cards.make_card("Куриная грудка", "⏱ Время: 30 мин | 👥 Порций: 2", style="winter"))

print("ИТОГ:", "все проверки прошли" if not fails else f"провалов: {len(fails)} — {fails}")
sys.exit(1 if fails else 0)
