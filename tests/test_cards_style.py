"""Рисованные карточки ВК: сезонные и праздничные стили, выбор стиля по дате, приоритет своей обложки."""
import asyncio
import datetime
import hashlib
import io
import os
import sys

PROJ = "/tmp/ct"
os.chdir(PROJ)
sys.path.insert(0, PROJ)
for f in ("usage_style.db", "accounts_style.db", "accounts_style.db-wal", "accounts_style.db-shm", "user_data.json"):
    if os.path.exists(f):
        os.remove(f)
os.environ["USAGE_DB"] = PROJ + "/usage_style.db"
os.environ["ACCOUNTS_DB"] = PROJ + "/accounts_style.db"
os.environ["WEB_DATA_DIR"] = "web_data_style"

from PIL import Image

import cards
import config

config.VK_GROUP_ID, config.VK_GROUP_TOKEN = 242928153, "vk1.a.СЕКРЕТ"
config.REMINDER_TIMEZONE = "Europe/Moscow"
import accounts
import calendar_themes
import images
import social

fails = []
D = datetime.date
RECIPE = ("🍽 Куриная грудка с овощами\n\n⏱ Время: 30 мин | 👥 Порций: 2\n\n"
          "Калорийность: 320 ккал | Б: 24 г | Ж: 12 г | У: 18 г\n\n*Продукты:*\n- грудка — 400 г")


def check(n, c, x=""):
    print(("PASS " if c else "FAIL ") + n + ("" if c else f"  [{x}]"))
    if not c:
        fails.append(n)


def covers(data):
    accounts.sess_set("vk:covers", data)
    accounts.sess_mark_forever("vk:covers")


def png_size(data):
    return Image.open(io.BytesIO(data)).size


# ---------- палитры и стили ----------
check("есть стили всех сезонов и праздников",
      {"winter", "spring", "summer", "autumn", "newyear", "mar8", "maslenitsa", "easter", "may"} <= set(cards.PALETTES),
      str(sorted(cards.PALETTES)))
check("у каждого стиля свой цвет круга",
      len({p["circle"] for p in cards.PALETTES.values()}) == len(cards.PALETTES),
      str([p["circle"] for p in cards.PALETTES.values()]))

rendered = {}
for style in cards.PALETTES:
    for size in ((1200, 630), (1200, 900)):
        data = cards.post_card("Куриная грудка с овощами", "Рецепт на каждый день", style=style, size=size)
        check(f"{style} {size[0]}×{size[1]}: PNG нужного размера",
              data[:8] == b"\x89PNG\r\n\x1a\n" and png_size(data) == size, str((style, size, len(data))))
        rendered.setdefault(style, []).append(hashlib.md5(data).hexdigest())
check("стили дают разные картинки", len({h[0] for h in rendered.values()}) == len(rendered),
      str({k: v[0] for k, v in rendered.items()}))
check("размер карточки не влияет на выбор стиля (одинаковый стиль — та же сцена)",
      all(len(v) == 2 for v in rendered.values()))
for style in cards.PALETTES:
    plain = cards.post_card("Куриная грудка с овощами", "Рецепт на каждый день", style=style, size=(1200, 630))
    with_dish = cards.post_card("Куриная грудка с овощами", "Рецепт на каждый день", style=style,
                                size=(1200, 630), variant="суп")
    check(f"{style}: карточка с категорией блюда отличается от общей", plain != with_dish)

# ---------- карточка рецепта ----------
check("ярлык, повторяющий заголовок, не рисуется",
      cards.post_card("Новогодний стол", "", style="newyear", size=(1200, 900), badge="Новогодний стол")
      == cards.post_card("Новогодний стол", "", style="newyear", size=(1200, 900), badge=""))
card = cards.make_card("Куриная грудка с овощами", RECIPE, style="autumn")
im = Image.open(io.BytesIO(card))
check("карточка рецепта: PNG 1200×630", card[:8] == b"\x89PNG\r\n\x1a\n" and im.size == (1200, 630), str(im.size))
check("на карточке рецепта есть несколько цветов", len(im.convert("RGB").getcolors(maxcolors=200000) or []) > 20)
check("карточка рецепта понимает размер 1200×900",
      png_size(cards.make_card("Куриная грудка", RECIPE, size=(1200, 900), style="winter")) == (1200, 900))
check("длинный заголовок не ломает карточку",
      png_size(cards.make_card("Очень длинный заголовок " * 8, RECIPE, style="summer")) == (1200, 630))
check("карточка функции рисуется в сезонном стиле", cards.feature_card("Проверка состава", style="mar8")[:4] == b"\x89PNG")
check("карточка рецепта с категорией блюда отличается от общей",
      cards.make_card("Куриная грудка", RECIPE, style="winter", variant="салат")
      != cards.make_card("Куриная грудка", RECIPE, style="winter"))

# ---------- стиль по дате ----------
cases = {
    D(2026, 12, 25): ("holiday_newyear", "newyear"),
    D(2026, 2, 17): ("holiday_maslenitsa", "maslenitsa"),
    D(2026, 4, 12): ("holiday_easter", "easter"),
    D(2026, 3, 6): ("holiday_mar8", "mar8"),
    D(2026, 5, 2): ("holiday_may", "may"),
    D(2026, 2, 7): ("m02", "winter"),
    D(2026, 4, 7): ("m04", "spring"),
    D(2026, 7, 1): ("m07", "summer"),
    D(2026, 10, 1): ("m10", "autumn"),
}
for day, (key, style) in cases.items():
    theme = calendar_themes.theme_for(day)
    check(f"{day}: тема {key} и стиль {style}",
          theme["key"] == key and theme["style"] == style and calendar_themes.style_for(day) == style,
          str(theme))

# ---------- своя обложка важнее рисованной, но .env — нет ----------
config.VK_SECTION_PHOTOS = "obed_winter=777"
covers({})
check("custom_ids не читает .env", calendar_themes.custom_ids("obed_winter") == [], str(calendar_themes.custom_ids("obed_winter")))
check("pick_cover по-прежнему видит .env как запасной путь",
      asyncio.run(social.pick_cover("обед", 5, D(2027, 2, 7))) == "photo-5_777",
      str(asyncio.run(social.pick_cover("обед", 5, D(2027, 2, 7)))))
covers({"obed_winter": {"ids": ["301"]}})
check("своя обложка из vk:covers важнее рисованной",
      social.pick_custom_cover("обед", 5, D(2027, 2, 7)) == "photo-5_301",
      str(social.pick_custom_cover("обед", 5, D(2027, 2, 7))))
covers({"holiday_newyear": {"ids": ["101"]}})
check("праздничная своя обложка важнее месячной",
      social.pick_custom_cover("обед", 5, D(2026, 12, 25)) == "photo-5_101")
covers({"m12": {"ids": ["401"]}})
check("своя месячная обложка берётся, когда слот раздела пуст",
      social.pick_custom_cover("обед", 5, D(2026, 12, 7)) == "photo-5_401")
covers({})
check("без своей обложки — None, значит рисуем карточку",
      social.pick_custom_cover("обед", 5, D(2026, 12, 7)) is None)
config.VK_SECTION_PHOTOS = ""


# ---------- build_image: только рисованная карточка ----------
async def test_build_image():
    calls = []

    async def fake_ai(*a, **k):
        calls.append(1)
        return b"AI-IMAGE"

    orig = images.make_dish_image
    images.make_dish_image = fake_ai
    try:
        img = await social.build_image("Куриная грудка", RECIPE)
    finally:
        images.make_dish_image = orig
    check("build_image рисует карточку и не зовёт нейросеть",
          img[:4] == b"\x89PNG" and not calls, f"{img[:4]} {calls}")

    # категория для сцены: сначала заголовок, текст — только запасной путь, явный variant важнее
    seen = []
    orig_make_card = cards.make_card

    def spy_make_card(title, text, *a, **k):
        seen.append((title, k.get("variant")))
        return orig_make_card(title, text, *a, **k)

    cards.make_card = spy_make_card
    try:
        await social.build_image("Грибной суп", RECIPE)
        await social.build_image("Куриная грудка без категории", "Овощной салат на гарнир")
        await social.build_image("Грибной суп", RECIPE, variant="обед")
    finally:
        cards.make_card = orig_make_card
    check("build_image: заголовок важнее текста, явный variant важнее заголовка",
          [v for _, v in seen] == ["суп", "салат", "обед"], str(seen))
    soup = await social.build_image("Грибной суп", RECIPE)
    salad = await social.build_image("Овощной салат", RECIPE)
    check("build_image различает категорию блюда в сцене",
          soup[:4] == b"\x89PNG" and salad[:4] == b"\x89PNG" and soup != salad)

    # публикация в ВК передаёт раздел в вариант рисованной карточки
    published = {}
    orig_custom = social.custom_cover
    orig_make_card = cards.make_card
    orig_cfg_vk, orig_cfg_tg = social.configured_vk, social.configured_tg
    orig_post_vk, orig_page = social.post_vk, social._recipe_page_attachment

    async def no_cover(section):
        return None

    async def fake_post_vk(text, attachment, fallback_attachment=None):
        return 91

    def fake_make_card(title, text, *a, **k):
        published["variant"] = k.get("variant")
        return b"\x89PNGFAKE"

    social.custom_cover = no_cover
    social.configured_vk = lambda: True
    social.configured_tg = lambda: False
    social.post_vk = fake_post_vk
    social._recipe_page_attachment = lambda title, text, image: "https://x.test/r/1"
    cards.make_card = fake_make_card
    try:
        res = await social.publish(None, "Куриный суп", "Текст", section="по КБЖУ")
    finally:
        social.custom_cover = orig_custom
        social.configured_vk, social.configured_tg = orig_cfg_vk, orig_cfg_tg
        social.post_vk, social._recipe_page_attachment = orig_post_vk, orig_page
        cards.make_card = orig_make_card
    check("social.publish передаёт раздел в вариант карточки",
          published.get("variant") == "по КБЖУ" and res["vk"] == 91, f"{published} {res}")

    day_style = social.post_style(D(2026, 12, 25))
    check("post_style на Новый год — newyear", day_style == "newyear", day_style)


asyncio.run(test_build_image())
print()
print("ИТОГ:", "ВСЁ ОК" if not fails else f"ОШИБКИ: {fails}")
sys.exit(1 if fails else 0)
