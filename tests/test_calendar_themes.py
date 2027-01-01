"""Годовой календарь, сеты обложек, очередь генерации и разнообразие рецепта дня."""
import asyncio
import datetime
import os
import sys

PROJ = "/tmp/ct"
os.chdir(PROJ)
sys.path.insert(0, PROJ)
for f in ("usage_cal.db", "accounts_cal.db", "accounts_cal.db-wal", "accounts_cal.db-shm", "user_data.json"):
    if os.path.exists(f):
        os.remove(f)
os.environ["USAGE_DB"] = PROJ + "/usage_cal.db"
os.environ["ACCOUNTS_DB"] = PROJ + "/accounts_cal.db"
os.environ["WEB_DATA_DIR"] = "web_data_cal"

import config
config.VK_GROUP_ID, config.VK_GROUP_TOKEN = 242928153, "vk1.a.СЕКРЕТ"
config.VK_SECTION_PHOTOS = ""
config.REMINDER_TIMEZONE = "Europe/Moscow"
import accounts
import calendar_themes
import cards
import prompts
import social

fails = []
D = datetime.date


def check(n, c, x=""):
    print(("PASS " if c else "FAIL ") + n + ("" if c else f"  [{x}]"))
    if not c:
        fails.append(n)


def covers(data):
    accounts.sess_set("vk:covers", data)
    accounts.sess_mark_forever("vk:covers")


def reset():
    covers({})
    config.VK_SECTION_PHOTOS = ""


# ---------- календарь: окна и приоритет ----------
for key, h in calendar_themes.HOLIDAYS.items():
    start, end = calendar_themes.holiday_window(key, 2026)
    check(f"{key}: длина окна = числу карточек", (end - start).days + 1 == len(h["days"]), f"{start}..{end}")

check("Православная Пасха 2026 — 12 апреля", calendar_themes._orthodox_easter(2026) == D(2026, 4, 12))
check("Православная Пасха 2027 — 2 мая", calendar_themes._orthodox_easter(2027) == D(2027, 5, 2))
check("Масленица 2026 — 16–22 февраля",
      calendar_themes.holiday_window("holiday_maslenitsa", 2026) == (D(2026, 2, 16), D(2026, 2, 22)))
check("Пасха 2026 — окно накануне и после праздника",
      calendar_themes.holiday_window("holiday_easter", 2026) == (D(2026, 4, 11), D(2026, 4, 15)))
check("17 февраля — Масленица", calendar_themes.theme_for(D(2026, 2, 17))["key"] == "holiday_maslenitsa")
check("12 апреля — Пасха", calendar_themes.theme_for(D(2026, 4, 12))["key"] == "holiday_easter")
check("у праздников есть стиль карточки",
      all(h.get("style") for h in calendar_themes.HOLIDAYS.values()),
      str([k for k, h in calendar_themes.HOLIDAYS.items() if not h.get("style")]))
check("у месяцев и сезонов есть стиль карточки",
      all(m.get("style") for m in calendar_themes.MONTHS.values())
      and all(s.get("style") for s in calendar_themes.SEASONS.values()))

check("24 декабря — Новый год", calendar_themes.theme_for(D(2026, 12, 24))["key"] == "holiday_newyear")
check("30 декабря — ещё Новый год", calendar_themes.theme_for(D(2026, 12, 30))["key"] == "holiday_newyear")
check("31 декабря — декабрь, не праздник", calendar_themes.theme_for(D(2026, 12, 31))["key"] == "m12")
check("После Нового года 2027 — с 1 по 5 января",
      calendar_themes.holiday_window("holiday_post_ny", 2027) == (D(2027, 1, 1), D(2027, 1, 5)))
check("1 января — уже после Нового года", calendar_themes.theme_for(D(2027, 1, 1))["key"] == "holiday_post_ny")
check("5 января — ещё после Нового года", calendar_themes.theme_for(D(2027, 1, 5))["key"] == "holiday_post_ny")
check("6 января — январь, не после НГ", calendar_themes.theme_for(D(2027, 1, 6))["key"] == "m01")
check("3 января — после Нового года", calendar_themes.theme_for(D(2027, 1, 3))["key"] == "holiday_post_ny")
check("7 января — Рождество", calendar_themes.theme_for(D(2027, 1, 7))["key"] == "holiday_rozhestvo")
check("20 февраля — 23 февраля", calendar_themes.theme_for(D(2027, 2, 20))["key"] == "holiday_feb23")
check("24 февраля — февраль", calendar_themes.theme_for(D(2027, 2, 24))["key"] == "m02")
check("5 марта — 8 Марта", calendar_themes.theme_for(D(2027, 3, 5))["key"] == "holiday_mar8")
check("9 марта — Масленица", calendar_themes.theme_for(D(2027, 3, 9))["key"] == "holiday_maslenitsa")
check("15 марта — март", calendar_themes.theme_for(D(2027, 3, 15))["key"] == "m03")
check("1 мая 2026 — майские", calendar_themes.theme_for(D(2026, 5, 1))["key"] == "holiday_may")
check("1 мая 2027 — Пасха", calendar_themes.theme_for(D(2027, 5, 1))["key"] == "holiday_easter")
check("6 мая — май", calendar_themes.theme_for(D(2027, 5, 6))["key"] == "m05")
check("сезон есть в теме месяца", calendar_themes.theme_for(D(2026, 7, 1))["season"] == "summer")
check("у месяца есть промпт обложки", all(m.get("cover_prompt") for m in calendar_themes.MONTHS.values()))
check("у сезона есть промпт обложки", all(s.get("cover_prompt") for s in calendar_themes.SEASONS.values()))
check("месяцы и сезоны — атмосферный натюрморт, а не блюдо",
      all("still life" in m["scene"] for m in calendar_themes.MONTHS.values())
      and all("still life" in s["scene"] for s in calendar_themes.SEASONS.values()))
check("праздники — сервировка стола, а не одно блюдо",
      all("table setting" in h["scene"] for h in calendar_themes.HOLIDAYS.values()))
check("праздничные карточки тоже про сервировку",
      all("setting" in d["scene"] for h in calendar_themes.HOLIDAYS.values() for d in h["days"]))
check("12 разделов в сете", len(calendar_themes.SECTION_CODES) == 12)
check("все разделы social входят в календарь", set(social.SECTION_PHOTO.values()) <= set(calendar_themes.SECTION_CODES))

# ---------- хранение и обратная совместимость ----------
reset()
config.VK_SECTION_PHOTOS = "obed=11|22,obed_winter=44|11"
check("slot_ids читает .env", calendar_themes.slot_ids("obed") == ["11", "22"])
covers({"obed_winter": {"ids": ["33", "11"]}})
check("sess важнее .env и без дублей", calendar_themes.slot_ids("obed_winter") == ["33", "11", "44"],
      str(calendar_themes.slot_ids("obed_winter")))
check("sess хранится вечно", accounts.sess_get("vk:covers") is not None)
row = accounts._q("SELECT ts FROM sess WHERE key=?", ("vk:covers",), one=True)
check("sess_mark_forever выставил большой ts", row and row[0] >= 4e12, str(row))

# ---------- pick_cover: праздник → месяц → сезон → база → запасной ----------
_orig_first, _orig_func = social.first_section_photo, social.function_photo


async def test_pick():
    reset()
    covers({"holiday_newyear": {"ids": ["101", "102"]}})
    got = [await social.pick_cover("обед", 5, D(2026, 12, 24 + i)) for i in (0, 1)]
    check("праздник важнее месяца, карточки по дням окна", got == ["photo-5_101", "photo-5_102"], str(got))

    covers({"holiday_newyear": {"ids": ["101", "102"]}, "obed_m12": {"ids": ["201"]}})
    check("неполный праздничный набор не повторяет первую карточку",
          await social.pick_cover("обед", 5, D(2026, 12, 26)) == "photo-5_201")

    covers({"obed_m12": {"ids": ["201"]}, "obed_winter": {"ids": ["301"]}, "obed": {"ids": ["401"]}})
    check("месяц важнее сезона и базы",
          await social.pick_cover("обед", 5, D(2026, 12, 7)) == "photo-5_201")
    check("пустой праздничный слот падает на месяц",
          await social.pick_cover("обед", 5, D(2026, 12, 25)) == "photo-5_201")

    covers({"obed_winter": {"ids": ["301"]}, "obed": {"ids": ["401"]}})
    check("сезон важнее базы", await social.pick_cover("обед", 5, D(2027, 2, 7)) == "photo-5_301")

    covers({"obed": {"ids": ["401"]}})
    check("база из .env", await social.pick_cover("обед", 5, D(2027, 2, 7)) == "photo-5_401")

    covers({"obed_m12": {"ids": ["11", "22", "33"]}})
    got = [await social.pick_cover("обед", 5, D(2026, 12, d)) for d in (6, 7, 8)]
    check("внутри слота ротация по кругу", set(got) == {"photo-5_11", "photo-5_22", "photo-5_33"} and got[0] != got[1], str(got))

    covers({})
    social.first_section_photo = lambda gid, day=None: "photo-5_501"
    check("нет ничего — первая обложка", await social.pick_cover("обед", 5, D(2027, 2, 7)) == "photo-5_501")

    async def fake_func():
        return "photo-5_502"
    social.first_section_photo, social.function_photo = (lambda gid, day=None: None), fake_func
    check("и её нет — фото функций", await social.pick_cover("обед", 5, D(2027, 2, 7)) == "photo-5_502")


# ---------- очередь генерации ----------
def fill(slots, count=1):
    data = accounts.sess_get("vk:covers") or {}
    for s in slots:
        data[s] = {"ids": [str(i + 1) for i in range(count)]}
    covers(data)


async def test_queue():
    reset()
    slot = calendar_themes.next_needed_cover(D(2026, 12, 7))
    check("праздник в пределах 21 дня первым", slot and slot["slot"] == "holiday_newyear"
          and slot["target"] == 7 and slot["index"] == 0, str(slot))
    check("у праздничного слота есть вариант блюда", slot and slot.get("variant") == "закуска", str(slot))
    check("промпт слота запрещает одно блюдо крупным планом",
          slot and "без одного конкретного готового блюда" in slot["prompt"], str(slot and slot["prompt"]))
    check("ярлык на карточке без технического счётчика",
          slot and slot.get("badge") == "Новогодний стол: закуска" and "1/" not in slot.get("badge", ""),
          str(slot and slot.get("badge")))
    check("счётчик остался только в подписи к сообщению",
          slot and slot["label"] == "Новогодний стол: закуска 1/7", str(slot and slot["label"]))
    check("старый слот без badge — счётчик срезается",
          calendar_themes.cover_badge({"label": "Новогодний стол: закуска 1/7"}) == "Новогодний стол: закуска")
    check("пустой слот — подпись по умолчанию",
          calendar_themes.cover_badge({}) == "Кухонный помощник")
    check("сцена слота — широкий натюрморт без готового блюда",
          slot and "wide atmospheric" in slot["scene"] and "no single finished dish" in slot["scene"]
          and "no close-up plate" in slot["scene"], str(slot and slot["scene"]))

    fill(["holiday_newyear"], 7)
    slot = calendar_themes.next_needed_cover(D(2026, 12, 7))
    check("после праздника — текущий сезон, первый раздел", slot and slot["slot"] == "zavtrak_winter", str(slot))
    check("у сезонного слота вариант — код раздела", slot and slot.get("variant") == "zavtrak", str(slot))

    fill([f"{c}_winter" for c in calendar_themes.SECTION_CODES])
    slot = calendar_themes.next_needed_cover(D(2026, 12, 7))
    check("после текущего сезона — следующий сезон", slot and slot["slot"] == "zavtrak_spring", str(slot))

    fill([f"{c}_spring" for c in calendar_themes.SECTION_CODES])
    slot = calendar_themes.next_needed_cover(D(2026, 12, 7))
    check("после сезонов — месяцы текущего сезона", slot and slot["slot"] == "zavtrak_m12", str(slot))
    check("у месячного слота вариант — код раздела", slot and slot.get("variant") == "zavtrak", str(slot))

    fill([f"{c}_{m}" for m in ("m12", "m01", "m02") for c in calendar_themes.SECTION_CODES])
    slot = calendar_themes.next_needed_cover(D(2026, 12, 7))
    check("после месяцев текущего сезона — месяцы следующего", slot and slot["slot"] == "zavtrak_m03", str(slot))

    fill([f"{c}_{m}" for m in ("m03", "m04", "m05") for c in calendar_themes.SECTION_CODES])
    slot = calendar_themes.next_needed_cover(D(2026, 12, 7))
    check("дальше — дальний сезон", slot and slot["slot"] == "zavtrak_summer", str(slot))

    reset()
    check("праздник за 22 дня не прыгает вперёд",
          calendar_themes.next_needed_cover(D(2027, 1, 29))["slot"] == "zavtrak_winter")
    check("праздник за 21 день уже первый",
          calendar_themes.next_needed_cover(D(2027, 1, 30))["slot"] == "holiday_feb23")

    reset()
    calendar_themes.skip_slot("zavtrak_winter", D(2027, 1, 21))
    check("пропуск скрывает слот на 7 дней",
          calendar_themes.next_needed_cover(D(2027, 1, 21))["slot"] == "obed_winter"
          and calendar_themes.next_needed_cover(D(2027, 1, 28))["slot"] == "zavtrak_winter")

    data = {k: {"ids": [str(i + 1) for i in range(len(h["days"]))]} for k, h in calendar_themes.HOLIDAYS.items()}
    for s in calendar_themes.SEASONS:
        for c in calendar_themes.SECTION_CODES:
            data[f"{c}_{s}"] = {"ids": ["1"]}
    for m in calendar_themes.MONTHS:
        for c in calendar_themes.SECTION_CODES:
            data[f"{c}_{m}"] = {"ids": ["1"]}
    covers(data)
    check("все слоты заполнены — очередь молчит", calendar_themes.next_needed_cover(D(2026, 12, 7)) is None)

    reset()
    covers({**{k: {"ids": [str(i + 1) for i in range(len(h["days"]))]}
               for k, h in calendar_themes.HOLIDAYS.items() if k != "holiday_post_ny"},
            **{f"{c}_{s}": {"ids": ["1"]} for s in calendar_themes.SEASONS for c in calendar_themes.SECTION_CODES},
            **{f"{c}_{m}": {"ids": ["1"]} for m in calendar_themes.MONTHS for c in calendar_themes.SECTION_CODES}})
    slot = calendar_themes.next_needed_cover(D(2026, 12, 24))
    check("очищенный «После Нового года» снова первый в очереди и с вариантом блюда",
          slot and slot["slot"] == "holiday_post_ny" and slot.get("variant") == "лёгкий суп"
          and slot["label"] == "После Нового года: лёгкий суп 1/5", str(slot))

    reset()
    p = calendar_themes.progress(D(2026, 12, 7))
    check("прогресс: 234 цели (229 старых + 5 старорусских праздников)", p["total"] == 234 and p["done"] == 0, str(p))
    calendar_themes.save_cover("zavtrak_winter", "777")
    p = calendar_themes.progress(D(2026, 12, 7))
    check("прогресс растёт", p["done"] == 1, str(p))


# ---------- парсинг ссылок и сохранение ----------
check("vk.com", calendar_themes.parse_photo_link("https://vk.com/photo-242928153_457239031") == (-242928153, "457239031"))
check("vk.ru", calendar_themes.parse_photo_link("https://vk.ru/photo-242928153_457239031") == (-242928153, "457239031"))
check("m.vk.com", calendar_themes.parse_photo_link("https://m.vk.com/photo-242928153_457239031") == (-242928153, "457239031"))
check("без схемы", calendar_themes.parse_photo_link("photo-242928153_457239031") == (-242928153, "457239031"))
check("query не мешает", calendar_themes.parse_photo_link("https://vk.com/photo-242928153_457239031?c=1") == (-242928153, "457239031"))
check("мусор", calendar_themes.parse_photo_link("просто текст") == (None, None))


async def test_link():
    reset()
    calendar_themes.set_pending(880098, 555, {"slot": "obed_winter", "title": "Обед, зима",
                                              "prompt": "p", "scene": "s", "index": 0,
                                              "done": 0, "target": 1, "label": "Обед, зима 0/1"})
    res = calendar_themes.save_cover_link(880098, "https://vk.ru/photo-242928153_457239031", gid=242928153)
    check("ссылка сохранена в ожидающий слот", res["ok"] and calendar_themes.slot_ids("obed_winter") == ["457239031"]
          and "1/1" in res["text"], str(res))

    calendar_themes.set_pending(880098, 556, {"slot": "obed_winter", "title": "Обед, зима",
                                              "prompt": "p", "scene": "s", "index": 0,
                                              "done": 1, "target": 1, "label": "Обед, зима 1/1"})
    res = calendar_themes.save_cover_link(880098, "https://vk.ru/photo-242928153_457239031", gid=242928153)
    check("повторная ссылка не дублирует", res["ok"] and len(calendar_themes.slot_ids("obed_winter")) == 1, str(res))

    calendar_themes.set_pending(880098, 557, {"slot": "obed_winter", "title": "Обед, зима",
                                              "prompt": "p", "scene": "s", "index": 0,
                                              "done": 1, "target": 1, "label": "Обед, зима 1/1"})
    res = calendar_themes.save_cover_link(880098, "https://vk.com/photo-999_123", gid=242928153)
    check("чужое фото отклонено", not res["ok"] and "сообщества" in res["text"], str(res))

    calendar_themes.set_pending(880098, 558, {"slot": "obed_winter", "title": "Обед, зима",
                                              "prompt": "p", "scene": "s", "index": 0,
                                              "done": 1, "target": 1, "label": "Обед, зима 1/1"})
    res = calendar_themes.save_cover_link(880098, "457239032", reply_message_id=558, gid=242928153)
    check("ответ числом на сообщение генератора", res["ok"] and "457239032" in calendar_themes.slot_ids("obed_winter"), str(res))


# ---------- размер обложки и стиль кадра ----------
async def test_cover_size():
    import io

    from PIL import Image

    import images

    captured = {}
    buf = io.BytesIO()
    Image.new("RGB", (1024, 1024), (200, 120, 80)).save(buf, "PNG")
    square = buf.getvalue()

    async def fake_cf(prompt, size=None):
        captured["prompt"], captured["size"] = prompt, size
        return square

    async def fake_scene(title, text):
        return "a bowl of soup on a plate"

    orig = (config.IMAGE_PROVIDER, getattr(config, "CF_ACCOUNT_ID", ""),
            getattr(config, "CF_API_TOKEN", ""), images._cloudflare, images.dish_scene)
    images._cloudflare, images.dish_scene = fake_cf, fake_scene
    config.IMAGE_PROVIDER = "cloudflare"
    config.CF_ACCOUNT_ID, config.CF_API_TOKEN = "acc", "tok"
    try:
        img = await images.make_dish_image("Обложка", "промпт", scene="wide atmospheric still life")
        check("обложке заказан горизонтальный 1024×768", captured.get("size") == (1024, 768), str(captured.get("size")))
        check("в промпте обложки натюрморт без готового блюда",
              "no single finished dish" in captured.get("prompt", "") and "food photography" in captured.get("prompt", ""))
        check("квадрат провайдера обрезан в горизонталь 1024×768",
              bool(img) and Image.open(io.BytesIO(img)).size == (1024, 768),
              str(Image.open(io.BytesIO(img)).size) if img else "none")
        captured.clear()
        await images.make_dish_image("Суп", "рецепт")
        check("у рецепта остаётся квадрат 768×768", captured.get("size") == (768, 768), str(captured.get("size")))
        check("у рецепта прежний стиль готового блюда", "served on a plate" in captured.get("prompt", ""))
    finally:
        (config.IMAGE_PROVIDER, config.CF_ACCOUNT_ID, config.CF_API_TOKEN,
         images._cloudflare, images.dish_scene) = orig


# ---------- разнообразие рецепта дня ----------
_captured = []
RECIPE = "🍽 Тест\n\n*Продукты:*\n- яйцо — 2\n\n1. Приготовить"


async def fake_search(data):
    return "q", []


async def fake_gen(data, q, r):
    _captured.append(dict(data))
    return RECIPE


async def test_variety():
    social.search_recipes, social.generate_recipe = fake_search, fake_gen
    social.extract_shopping_terms = lambda t: (t, [])
    social.extract_dish_title = lambda t: "Тест"
    social.book.add = lambda *a, **k: None
    accounts.sess_set(social.HISTORY_KEY, {"titles": [], "items": []})
    _captured.clear()
    mon = D(2026, 12, 7)
    await social.build_post_full(day=mon)
    d = _captured[-1]
    check("обычный день: время из общего набора 15–90", d["time"] in social.TIMES, d["time"])
    check("обычный день: техника из общего набора, включая сборку без готовки",
          d["appliance"] in [a for a, _ in social.APPLIANCES], str(d["appliance"]))
    check("обычный день: нет темы месяца и цитрусов в подсказке",
          "Тема:" not in d["variety_hint"] and "цитрус" not in d["variety_hint"].lower(), d["variety_hint"])
    check("обычный день: подсказка раздела остаётся", social.section_for(0, mon)[1].rstrip(".") in d["variety_hint"], d["variety_hint"])

    _captured.clear()
    await social.build_post_full(day=D(2026, 12, 12))
    d = _captured[-1]
    check("выходной: техника и время из общего набора, без темы месяца",
          d["appliance"] in [a for a, _ in social.APPLIANCES] and d["time"] in social.TIMES
          and "Тема:" not in d["variety_hint"], f"{d['appliance']} {d['time']} {d['variety_hint']}")

    _captured.clear()
    await social.build_post_full(day=D(2026, 12, 25))
    d = _captured[-1]
    check("праздник: духовка, длинное время и новогодняя тема",
          d["appliance"] == ["oven"] and d["time"] in ("45 мин", "60 мин", "90 мин")
          and "Тема:" in d["variety_hint"] and "новогод" in d["variety_hint"].lower(), f"{d['appliance']} {d['time']} {d['variety_hint']}")
    card25 = calendar_themes.holiday_card(D(2026, 12, 25))["label"]
    check("праздник: тип блюда из карточки дня обязателен для ИИ",
          d.get("required_dish") == card25
          and f"Тип блюда (обязательно): {card25}" in prompts.build_user_prompt(d, "q", "r")
          and "иначе выбери другой тип блюда" not in prompts.build_user_prompt(d, "q", "r"),
          f"{d.get('required_dish')} {card25}")

    _captured.clear()
    await social.build_post_full(day=D(2026, 12, 26))
    d = _captured[-1]
    sec26 = social.section_for(0, D(2026, 12, 26))
    check("праздник: раздел и подсказка — по карточке дня (26.12 — горячее)",
          sec26[0] == "горячее" and sec26[1].rstrip(".") in d["variety_hint"]
          and cards.dish_code(sec26[0]) == cards.dish_code("горячее"),
          f"{sec26} {d['variety_hint']}")

    post_ny_bad = []
    for i in range(5):
        day = D(2027, 1, 1 + i)
        _captured.clear()
        await social.build_post_full(day=day)
        d = _captured[-1]
        sec = social.section_for(0, day)
        prompt = prompts.build_user_prompt(d, "q", "r") if d else ""
        if (sec[1].rstrip(".") not in d["variety_hint"] or "основательнее" in d["variety_hint"]
                or d["appliance"] not in [a for a, _ in social.POST_NY_APPLIANCES]
                or d["time"] not in social.TIMES
                or d.get("required_dish") != sec[0]
                or f"Тип блюда (обязательно): {sec[0]}" not in prompt
                or "иначе выбери другой тип блюда" in prompt):
            post_ny_bad.append((day.isoformat(), sec[0], d["appliance"], d["time"],
                                d["variety_hint"], d.get("required_dish")))
    check("После Нового года: подсказка и техника лёгкие, тип блюда из карточки обязателен",
          not post_ny_bad, str(post_ny_bad))
    _captured.clear()
    await social.build_post_full(day=mon)
    d = _captured[-1]
    prompt = prompts.build_user_prompt(d, "q", "r")
    check("обычный день: мягкая подсказка и без обязательного типа блюда",
          not d.get("required_dish") and "Для разнообразия желательно" in prompt
          and "Тип блюда (обязательно)" not in prompt, str(d.get("required_dish")))

    _captured.clear()
    appliances, times = set(), set()
    no_repeat = True
    prev = None
    for i in range(60):
        day = D(2026, 11, 1) + datetime.timedelta(days=i)
        await social.build_post_full(day=day)
        d = _captured[-1]
        appliances.add(tuple(d["appliance"]))
        times.add(d["time"])
        if not calendar_themes.holiday_at(day) and prev is not None:
            if d["appliance"] == prev["appliance"] or d["time"] == prev["time"]:
                no_repeat = False
        prev = d
    check("за 60 дней встречаются все техники, включая сборку без готовки",
          {tuple(a) for a, _ in social.APPLIANCES} <= appliances, str(appliances))
    check("за 60 дней встречаются все времена, включая 15 и 90 мин", set(social.TIMES) <= times, str(times))
    check("подряд вчерашние техника и время не повторяются (кроме вынужденной духовки в праздник)", no_repeat)

    season = prompts.season_line()
    check("сезонная строка без цитрусов и без «хорошо брать»",
          "цитрус" not in season.lower() and "хорошо брать" not in season.lower(), season)


# ---------- рецепт дня согласован с заготовленной карточкой ----------
check("24.12 — карточка «закуска», 25.12 — «салат», 26.12 — «горячее»",
      calendar_themes.holiday_card(D(2026, 12, 24))["label"] == "закуска"
      and calendar_themes.holiday_card(D(2026, 12, 25))["label"] == "салат"
      and calendar_themes.holiday_card(D(2026, 12, 26))["label"] == "горячее",
      str([calendar_themes.holiday_card(D(2026, 12, 24 + i)) for i in range(3)]))
check("30.12 — седьмая карточка «напиток»",
      calendar_themes.holiday_card(D(2026, 12, 30))["label"] == "напиток"
      and calendar_themes.holiday_card(D(2026, 12, 30))["index"] == 6,
      str(calendar_themes.holiday_card(D(2026, 12, 30))))
check("вне праздника карточки дня нет", calendar_themes.holiday_card(D(2026, 12, 31)) is None
      and calendar_themes.holiday_card(D(2027, 1, 6)) is None)
check("1 января — первая карточка «После Нового года» (лёгкий суп)",
      calendar_themes.holiday_card(D(2027, 1, 1))["label"] == "лёгкий суп"
      and calendar_themes.holiday_card(D(2027, 1, 1))["index"] == 0,
      str(calendar_themes.holiday_card(D(2027, 1, 1))))
check("5 января — последняя карточка «После Нового года» (фруктовое)",
      calendar_themes.holiday_card(D(2027, 1, 5))["label"] == "фруктовое"
      and calendar_themes.holiday_card(D(2027, 1, 5))["index"] == 4,
      str(calendar_themes.holiday_card(D(2027, 1, 5))))
check("у каждого ярлыка карточки есть рецептное описание",
      all(day["label"] in social.HOLIDAY_BRIEFS
          for h in calendar_themes.HOLIDAYS.values() for day in h["days"]),
      str([day["label"] for h in calendar_themes.HOLIDAYS.values() for day in h["days"]
           if day["label"] not in social.HOLIDAY_BRIEFS]))
for key, h in calendar_themes.HOLIDAYS.items():
    start, _ = calendar_themes.holiday_window(key, 2026)
    days = [start + datetime.timedelta(days=i) for i in range(len(h["days"]))]
    bad = []
    active = 0
    for i, day in enumerate(days):
        holiday = calendar_themes.holiday_at(day)
        if not holiday or holiday["key"] != key:
            continue                     # окно пересекается с более приоритетным праздником
        active += 1
        card = calendar_themes.holiday_card(day)
        sec0, sec1 = social.section_for(0, day), social.section_for(1, day)
        want = social.HOLIDAY_BRIEFS[card["label"]]
        if (card["label"] != h["days"][i]["label"] or sec0 != want or sec1 != want
                or cards.dish_code(sec0[0]) != cards.dish_code(card["label"])):
            bad.append((i, card["label"], sec0[0], sec1[0]))
    check(f"{key}: активные дни окна — рецепт по карточке дня, «другой рецепт» не меняет категорию",
          active and not bad, f"{active} {bad}")

# Та же карточка, что выбрана для публикации, означает ту же категорию блюда.
newyear_ids = ["731", "732", "733", "734", "735", "736", "737"]
covers({"holiday_newyear": {"ids": newyear_ids}})
for i, day in enumerate([D(2026, 12, 24) + datetime.timedelta(days=k) for k in range(7)]):
    sec = social.section_for(0, day)[0]
    check(f"Новый год, день {i + 1}: обложка и рецепт — одна категория",
          social.pick_custom_cover(sec, 5, day) == f"photo-5_{newyear_ids[i]}"
          and cards.dish_code(sec) == cards.dish_code(calendar_themes.holiday_card(day)["label"]),
          f"{sec} {calendar_themes.holiday_card(day)}")

# «После Нового года»: с 1 января идут уже подготовленные 5 карточек по порядку ярлыков.
post_ny_ids = ["741", "742", "743", "744", "745"]
covers({"holiday_post_ny": {"ids": post_ny_ids}})
for i, day in enumerate([D(2027, 1, 1) + datetime.timedelta(days=k) for k in range(5)]):
    sec = social.section_for(0, day)[0]
    card = calendar_themes.holiday_card(day)
    check(f"После Нового года, день {i + 1}: подготовленная обложка и раздел — одна категория",
          card["label"] == calendar_themes.HOLIDAYS["holiday_post_ny"]["days"][i]["label"]
          and social.pick_custom_cover(sec, 5, day) == f"photo-5_{post_ny_ids[i]}"
          and cards.dish_code(sec) == cards.dish_code(card["label"]),
          f"{day} {sec} {card}")

covers({"holiday_post_ny": {"ids": ["901", "902"]}})
check("После Нового года: неполный набор — 1 января первая карточка",
      social.pick_custom_cover("лёгкий суп", 5, D(2027, 1, 1)) == "photo-5_901")
check("После Нового года: неполный набор — 3 января без повтора первой карточки",
      social.pick_custom_cover("овощное", 5, D(2027, 1, 3)) is None)

# Сезонные слоты: карточка раздела выбирается по тому же разделу, что и рецепт.
season_codes = {code: str(8100 + i) for i, code in enumerate(calendar_themes.SECTION_CODES)}
covers({f"{code}_winter": {"ids": [pid]} for code, pid in season_codes.items()})
season_bad = []
for day in (D(2026, 12, 7), D(2026, 12, 8), D(2027, 1, 15), D(2027, 2, 10)):
    sec = social.section_for(0, day)[0]
    code = social.SECTION_PHOTO.get(sec, sec)
    want = f"photo-5_{season_codes.get(code, '')}"
    if social.pick_custom_cover(sec, 5, day) != want or cards.dish_code(sec) == "":
        season_bad.append((day.isoformat(), sec, code, social.pick_custom_cover(sec, 5, day), want))
check("зимние слоты: обложка соответствует разделу рецепта",
      not season_bad, str(season_bad))
reset()


async def main():
    await test_pick()
    await test_queue()
    await test_link()
    await test_cover_size()
    await test_variety()
    social.first_section_photo, social.function_photo = _orig_first, _orig_func


asyncio.run(main())
print()
print("ИТОГ:", "ВСЁ ОК" if not fails else f"ОШИБКИ: {fails}")
sys.exit(1 if fails else 0)
