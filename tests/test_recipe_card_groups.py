"""Обложки ВК «период × тип блюда»: улучшенный рендер, маппинг слотов и 5 старорусских праздников."""
import asyncio
import datetime
import hashlib
import io
import os
import sys
import types

PROJ = "/tmp/ct"
os.chdir(PROJ)
sys.path.insert(0, PROJ)
for f in ("usage_covers.db", "accounts_covers.db", "accounts_covers.db-wal", "accounts_covers.db-shm",
          "user_data.json"):
    if os.path.exists(f):
        os.remove(f)
os.environ["USAGE_DB"] = PROJ + "/usage_covers.db"
os.environ["ACCOUNTS_DB"] = PROJ + "/accounts_covers.db"
os.environ["WEB_DATA_DIR"] = "web_data_covers"

from PIL import Image, ImageDraw

import accounts
import bot_social
import calendar_themes
import cards
import config
import cover_art
import social

config.VK_GROUP_ID, config.VK_GROUP_TOKEN = 242928153, "vk1.a.СЕКРЕТ"
config.VK_SECTION_PHOTOS = ""
config.REMINDER_TIMEZONE = "Europe/Moscow"
config.ADMIN_TG_IDS = [880098]

fails = []
D = datetime.date


def check(name, cond, extra=""):
    print(("PASS " if cond else "FAIL ") + name + (f"  [{extra}]" if extra and not cond else ""))
    if not cond:
        fails.append(name)


def png(data):
    return Image.open(io.BytesIO(data))


def sha(data):
    return hashlib.sha256(data).hexdigest()


# ---------- 5 старорусских праздников в календаре ----------
NEW_HOLIDAYS = {
    "holiday_rozhestvo": ("Рождество", D(2027, 1, 7), "rozhestvo", "сочиво"),
    "holiday_kreschenie": ("Крещение", D(2027, 1, 19), "kreschenie", "кутья"),
    "holiday_troitsa": ("Троица", D(2026, 5, 31), "troitsa", "зелёные щи"),
    "holiday_kupala": ("Иван Купала", D(2026, 7, 7), "kupala", "ягодный пирог"),
    "holiday_pokrov": ("Покров", D(2026, 10, 14), "pokrov", "осенний пирог"),
}
for key, (title, day, style, label) in NEW_HOLIDAYS.items():
    h = calendar_themes.HOLIDAYS.get(key)
    start, end = calendar_themes.holiday_window(key, day.year) if h else (None, None)
    check(f"{key}: есть в HOLIDAYS, окно в один день и тематический тип",
          bool(h) and h["style"] == style and len(h["days"]) == 1
          and h["days"][0]["label"] == label and start == day == end
          and calendar_themes.theme_for(day)["key"] == key,
          str((h and h["style"], start, end, calendar_themes.theme_for(day)["key"])))
    check(f"{key}: ярлык распознан и описан для рецепта",
          bool(cards.dish_code(label)) and label in social.HOLIDAY_BRIEFS
          and cards.dish_code(social.HOLIDAY_BRIEFS[label][0]) == cards.dish_code(label),
          str((cards.dish_code(label), label in social.HOLIDAY_BRIEFS)))
    check(f"{key}: сцена и промпт — сервировка стола",
          "table setting" in h["scene"] and "setting" in h["days"][0]["scene"]
          and "setting" in h["days"][0]["scene"].lower())

check("Троица считается от Пасхи (2026: 12.04 + 49 = 31.05)",
      calendar_themes.holiday_window("holiday_troitsa", 2026) == (D(2026, 5, 31), D(2026, 5, 31)))
p = calendar_themes.progress(D(2026, 12, 7))
check("прогресс: 229 старых целей + 5 новых = 234", p["total"] == 234 and p["done"] == 0, str(p))
check("в прогрессе видны все 12 праздников",
      len(p["holidays"]) == 12 and all(calendar_themes.HOLIDAYS[key]["title"] in [x["title"] for x in p["holidays"]]
                                       for key in NEW_HOLIDAYS),
      str([x["key"] for x in p["holidays"]]))

# ---------- маппинг слотов: тип блюда + период ----------
check("у праздничных, сезонных и месячных типов есть подписи",
      len(set(calendar_themes.TYPE_LABELS[c] for c in calendar_themes.SECTION_CODES)) == 12)

spec = calendar_themes.cover_group({"slot": "holiday_maslenitsa", "title": "Масленица: блины",
                                    "style": "maslenitsa", "variant": "блины",
                                    "badge": "Масленица: блины"})
check("Масленица: тип «Блины», период «Масленица»",
      spec["type"] == "Блины" and spec["period"] == "Масленица"
      and spec["period_code"] == "maslenitsa" and spec["variant"] == "блины", str(spec))

spec = calendar_themes.cover_group({"slot": "holiday_rozhestvo", "title": "Рождество: сочиво",
                                    "style": "rozhestvo", "variant": "сочиво",
                                    "badge": "Рождество: сочиво"})
check("Рождество: тип «Сочиво», период «Рождество»",
      spec["type"] == "Сочиво" and spec["period"] == "Рождество"
      and spec["period_code"] == "rozhestvo", str(spec))

spec = calendar_themes.cover_group({"slot": "obed_winter", "title": "Обед, зима",
                                    "style": "winter", "variant": "obed", "badge": "Обед, зима"})
check("сезон: тип «Обед», период «Зима»",
      spec["type"] == "Обед" and spec["period"] == "Зима"
      and spec["period_code"] == "winter" and spec["style"] == "winter", str(spec))

spec = calendar_themes.cover_group({"slot": "supy_m03", "title": "Суп, март",
                                    "style": "spring", "variant": "supy", "badge": "Суп, март"})
check("месяц: тип «Суп», период «Март»",
      spec["type"] == "Суп" and spec["period"] == "Март"
      and spec["period_code"] == "m03" and spec["style"] == "spring", str(spec))

spec = calendar_themes.cover_group({"slot": "kbzhu_m12", "title": "Полезное, декабрь",
                                    "style": "winter", "variant": "kbzhu", "badge": "Полезное, декабрь"})
check("раздел КБЖУ подписан как «КБЖУ»",
      spec["type"] == "КБЖУ" and spec["period"] == "Декабрь", str(spec))

spec = calendar_themes.cover_group({"slot": "holiday_post_ny", "title": "После Нового года: лёгкий суп",
                                    "style": "winter", "variant": "лёгкий суп",
                                    "badge": "После Нового года: лёгкий суп"})
check("праздник со стилем winter: период «После Нового года», тип «Лёгкий суп»",
      spec["type"] == "Лёгкий суп" and spec["period"] == "После Нового года"
      and spec["period_code"] == "post_ny" and spec["style"] == "winter", str(spec))

# ---------- новые палитры ----------
check("5 новых стилей есть в PALETTES и у всех уникальный circle",
      all(s in cards.PALETTES for s in ("rozhestvo", "kreschenie", "troitsa", "kupala", "pokrov"))
      and len({p["circle"] for p in cards.PALETTES.values()}) == len(cards.PALETTES),
      str(sorted(cards.PALETTES)))

# ---------- улучшенный рендер ----------
mas = cover_art.group_card("Блины", "Масленица", style="maslenitsa",
                           period_code="maslenitsa", variant="блины")
roz = cover_art.group_card("Сочиво", "Рождество", style="rozhestvo",
                           period_code="rozhestvo", variant="сочиво")
for name, data in (("Блины / Масленица", mas), ("Сочиво / Рождество", roz)):
    im = png(data)
    check(f"{name}: PNG 1200×630, не пустой", data[:8] == b"\x89PNG\r\n\x1a\n"
          and im.size == (1200, 630) and len(data) > 20_000, str((im.size, len(data))))
    check(f"{name}: на карточке несколько цветов",
          len(im.convert("RGB").getcolors(maxcolors=200000) or []) > 200)
check("повторный рендер совпадает байт-в-байт", cover_art.group_card(
    "Блины", "Масленица", style="maslenitsa", period_code="maslenitsa", variant="блины") == mas)
check("разные типы/периоды дают разные карточки", sha(mas) != sha(roz))


def card(type_title, period, style, period_code, variant):
    return cover_art.group_card(type_title, period, style=style, period_code=period_code, variant=variant)


def tile_hash(data):
    """Хеш правой плитки (без левого текста): проверяет именно орнамент и героя."""
    im = png(data).convert("RGB")
    box = (cover_art.TILE_X, cover_art.TILE_Y, cover_art.TILE_X1, cover_art.TILE_Y1)
    return hashlib.sha256(im.crop(box).tobytes()).hexdigest()


def gap_clear(data):
    # между левым текстовым блоком и плиткой (x=586) не должно быть тёмных пикселей заголовка
    im = png(data).convert("RGB")
    return min(sum(px) for px in im.crop((562, 120, 582, 470)).getdata()) > 480


type_cards = {}
type_tiles = {}
for code in calendar_themes.SECTION_CODES:
    spec = calendar_themes.cover_group({"slot": f"{code}_winter", "title": f"{code}, зима",
                                        "style": "winter", "variant": code, "badge": "x"})
    data = card(spec["type"], spec["period"], spec["style"], spec["period_code"], spec["variant"])
    type_cards[spec["type"]] = sha(data)
    type_tiles[spec["type"]] = tile_hash(data)
    im = png(data)
    check(f"тип «{spec['type']}»: PNG 1200×630", im.size == (1200, 630) and len(data) > 20_000,
          str((im.size, len(data))))
check("12 типов разделов дают 12 разных карточек", len(set(type_cards.values())) == 12,
      str(len(set(type_cards.values()))))
check("12 типов разделов дают 12 разных плиток-героев при одном периоде",
      len(set(type_tiles.values())) == 12, str(len(set(type_tiles.values()))))

# Правые плитки сравниваются при одинаковом левом тексте («Суп», «Проверка»):
# различия карточек обязаны приходиться на орнамент/градиент/героя, а не на подпись.
season_tiles = {}
month_cards = []
for season in calendar_themes.SEASONS:
    slot = calendar_themes._season_slots(season)[0]
    spec = calendar_themes.cover_group(slot)
    data = card(spec["type"], spec["period"], spec["style"], spec["period_code"], spec["variant"])
    season_tiles[season] = tile_hash(card("Суп", "Проверка", spec["style"], spec["period_code"],
                                          spec["variant"]))
    check(f"сезон {season}: карточка 1200×630", png(data).size == (1200, 630) and len(data) > 20_000
          and gap_clear(data), str((png(data).size, len(data), gap_clear(data))))
check("4 сезона дают 4 разных плитки при одинаковом тексте",
      len(set(season_tiles.values())) == len(calendar_themes.SEASONS), str(season_tiles))

for month in calendar_themes.MONTHS:
    slot = calendar_themes._month_slots(month)[0]
    spec = calendar_themes.cover_group(slot)
    data = card(spec["type"], spec["period"], spec["style"], spec["period_code"], spec["variant"])
    month_cards.append(data)
    check(f"месяц {month}: карточка 1200×630", png(data).size == (1200, 630) and len(data) > 20_000
          and gap_clear(data), str((month, png(data).size, len(data), gap_clear(data))))
check("12 месяцев дают 12 разных карточек (период в подписи)",
      len({sha(x) for x in month_cards}) == len(calendar_themes.MONTHS),
      str(len({sha(x) for x in month_cards})))

# Неизвестный тип/вариант рисует героя «горячее» (тот же правый тайл, что и явное «Горячее»).
check("неизвестный тип/вариант совпадает по плитке с явным «горячее»",
      tile_hash(card("Неизвестный тип", "Зима", "winter", "winter", "неизвестный"))
      == tile_hash(card("Горячее", "Зима", "winter", "winter", "неизвестный")),
      "плитки различаются")

# Регрессия _fit_title: при усечении до 2 строк многоточие ставится всегда, даже если
# вторая строка короткая и с «…» влезает без дополнительного укорачивания.
_fd = ImageDraw.Draw(Image.new("RGB", (cover_art.W, cover_art.H)))
_long = ("Очень длинное название блюда из множества слов и травами которые не помещаются "
         "в две строки и требуют переноса ещё на одну строку")
_max_w = cover_art._q(cover_art.TILE_X - 72 - 36)
_fs, _lines = cover_art._fit_title(_fd, _long, _max_w)
_ff = cards._font(_fs, True)
check("_fit_title: усечение до двух строк всегда с многоточием",
      len(_lines) == 2 and _lines[-1].endswith("…")
      and all(_fd.textlength(ln, font=_ff) <= _max_w for ln in _lines),
      str((_fs, _lines)))
_word = "Оченьдлинноесловобезпробеловкотороеневлезаетвстрокудажешрифтомвосемнадцатьпикселей"
_fsw, _wlines = cover_art._fit_title(_fd, _word, _max_w)
check("_fit_title: длинное слово без пробелов укорачивается с многоточием",
      len(_wlines) == 1 and _wlines[0].endswith("…")
      and _fd.textlength(_wlines[0], font=cards._font(_fsw, True)) <= _max_w,
      str((_fsw, _wlines)))

long_cards = [card("Сбалансированное", "Зима", "winter", "winter", "balans"),
              card("Возможности", "Зима", "winter", "winter", "vozmozhnosti"),
              card("Творожная пасха", "Пасха", "easter", "easter", "творожная пасха"),
              card("Овощи на мангале", "Майские", "may", "may", "овощи на мангале")]
check("длинные типы блюд рисуются в 1200×630", all(png(x).size == (1200, 630) for x in long_cards))


check("длинные заголовки не залезают на плитку", all(gap_clear(x) for x in long_cards),
      str([gap_clear(x) for x in long_cards]))

holiday_cards = {}
holiday_tiles = {}
for key, h in calendar_themes.HOLIDAYS.items():
    label = h["days"][0]["label"]
    spec = calendar_themes.cover_group({"slot": key, "title": f"{h['title']}: {label}",
                                        "style": h.get("style") or "default", "variant": label,
                                        "badge": f"{h['title']}: {label}"})
    data = card(spec["type"], spec["period"], spec["style"], spec["period_code"], spec["variant"])
    holiday_cards[key] = data
    holiday_tiles[key] = tile_hash(card("Суп", "Проверка", spec["style"], spec["period_code"],
                                        spec["variant"]))
    check(f"{key}: карточка 1200×630 без наезда заголовка на плитку",
          png(data).size == (1200, 630) and len(data) > 20_000 and gap_clear(data),
          str((key, png(data).size, len(data), gap_clear(data))))
check("12 праздников дают 12 разных плиток при одинаковом тексте",
      len(set(holiday_tiles.values())) == len(calendar_themes.HOLIDAYS),
      str(len(set(holiday_tiles.values()))))
new_cards = [holiday_cards[key] for key in NEW_HOLIDAYS]
check("5 новых праздников дают 5 разных карточек",
      len({sha(x) for x in new_cards}) == len(NEW_HOLIDAYS),
      str(len({sha(x) for x in new_cards})))
check("5 новых праздников дают 5 разных плиток при одинаковом тексте",
      len({holiday_tiles[key] for key in NEW_HOLIDAYS}) == len(NEW_HOLIDAYS),
      str(len({holiday_tiles[key] for key in NEW_HOLIDAYS})))

# ---------- _send_cover переключён на новый рендер ----------
accounts.sess_set("vk:covers", {})
accounts.sess_mark_forever("vk:covers")


async def test_send_cover():
    calls = []
    sent_files = []
    orig_group_card = cover_art.group_card
    orig_post_card = cards.post_card

    def spy_group_card(*a, **k):
        calls.append((a, k))
        return orig_group_card(*a, **k)

    def banned_post_card(*a, **k):
        raise AssertionError("_send_cover не должен звать старый post_card")

    class FakeBot:
        async def send_photo(self, chat_id, file, caption="", parse_mode=None, reply_markup=None):
            sent_files.append((chat_id, file.data, caption, reply_markup))
            return types.SimpleNamespace(message_id=555)

    slot = calendar_themes.next_needed_cover(D(2026, 12, 7))
    cover_art.group_card = spy_group_card
    cards.post_card = banned_post_card
    try:
        ok = await bot_social._send_cover(FakeBot(), 880098, slot)
    finally:
        cover_art.group_card = orig_group_card
        cards.post_card = orig_post_card
    check("_send_cover вызвал cover_art.group_card", ok and len(calls) == 1, str(calls))
    if calls:
        args, kwargs = calls[0]
        expected = calendar_themes.cover_group(slot)
        check("_send_cover передал тип/период/стиль/вариант слота",
              args == (expected["type"], expected["period"])
              and kwargs.get("style") == expected["style"]
              and kwargs.get("period_code") == expected["period_code"]
              and kwargs.get("variant") == expected["variant"],
              str((args, kwargs, expected)))
    check("_send_cover отправил PNG 1200×630 и сохранил ожидающий слот",
          len(sent_files) == 1 and sent_files[0][1][:8] == b"\x89PNG\r\n\x1a\n"
          and png(sent_files[0][1]).size == (1200, 630)
          and calendar_themes.get_pending(880098)["slot"] == slot["slot"],
          str((len(sent_files), png(sent_files[0][1]).size if sent_files else None,
               calendar_themes.get_pending(880098))))


asyncio.run(test_send_cover())

# ---------- старые карточки не изменились ----------
old = cards.post_card("Куриная грудка", "Рецепт на каждый день", style="winter", size=(1200, 630))
check("старый post_card по-прежнему 1200×630", png(old).size == (1200, 630))
recipe = cards.make_card("Куриная грудка", "⏱ Время: 30 мин | 👥 Порций: 2", style="autumn")
check("старая карточка рецепта по-прежнему 1200×630", png(recipe).size == (1200, 630))

print()
print("ИТОГ:", "всё ок" if not fails else f"провалы: {fails}")
sys.exit(1 if fails else 0)
