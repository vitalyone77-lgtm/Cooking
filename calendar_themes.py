"""Годовой контент-календарь: темы рецептов и сеты обложек ВКонтакте.

Уровни идут от частного к общему: праздничное окно → месяц → сезон.
Обложки хранятся в accounts.sess_get("vk:covers") вечно (sess_mark_forever) и
дополняются старыми ключами из config.VK_SECTION_PHOTOS. Модуль не импортирует
social: social сам решает, какую обложку прикрепить.
"""
import logging
import re
from datetime import date, datetime, timedelta
from zoneinfo import ZoneInfo

import accounts
import config

logger = logging.getLogger(__name__)

COVERS_KEY = "vk:covers"
COVER_DAILY_LIMIT = 1
SKIP_DAYS = 7

# Все разделы «Рецепта дня». Для каждого месяца и сезона — свой слот.
SECTION_CODES = [
    "zavtrak", "obed", "uzhin", "perekus", "desert", "supy",
    "kbzhu", "zabeg", "massa", "balans", "ayurveda", "funkcii",
]
SECTION_LABELS = {
    "zavtrak": "Завтрак", "obed": "Обед", "uzhin": "Ужин", "perekus": "Перекус",
    "desert": "Десерт", "supy": "Суп", "kbzhu": "Полезное", "zabeg": "Для забега",
    "massa": "Набор массы", "balans": "Сбалансированное", "ayurveda": "Аюрведа",
    "funkcii": "Возможности",
}
SECTION_PROMPTS = {
    "zavtrak": "быстрый и сытный завтрак: каша, сырники или омлет",
    "obed": "домашний обед: суп или горячее с гарниром",
    "uzhin": "ужин за 30 минут, сытный, но не тяжёлый",
    "perekus": "лёгкий перекус или закуска, которую можно взять с собой",
    "desert": "десерт или выпечка без лишних хлопот",
    "supy": "домашний суп из доступных продуктов",
    "kbzhu": "полезное блюдо с понятным КБЖУ и хорошим белком",
    "zabeg": "еда перед тренировкой: сложные углеводы, легко усваивается",
    "massa": "сытное блюдо для набора мышечной массы: белок и калории",
    "balans": "сбалансированное блюдо из простых продуктов",
    "ayurveda": "тёплое аюрведическое блюдо со специями",
    "funkcii": "карточка возможностей кухонного помощника",
}
SECTION_SCENES = {
    "zavtrak": "a quick hearty breakfast plate",
    "obed": "a homemade lunch with soup or a main course",
    "uzhin": "a light dinner plate",
    "perekus": "a light snack or appetizer",
    "desert": "a dessert or homemade pastry",
    "supy": "a bowl of homemade soup",
    "kbzhu": "a healthy balanced bowl with visible protein and vegetables",
    "zabeg": "an athlete's plate with complex carbohydrates",
    "massa": "a hearty high-protein plate",
    "balans": "a balanced everyday plate",
    "ayurveda": "a warm Ayurvedic dish with spices",
    "funkcii": "a flat-lay of cooking assistant features",
}

MONTHS = {
    "m01": {"title": "Январь", "hint": "уютные супы, цитрусы и зимние овощи",
            "cover_prompt": "уютный зимний стол: суп, цитрусы, корнеплоды",
            "scene": "a cozy winter table with soup, citrus and root vegetables"},
    "m02": {"title": "Февраль", "hint": "бобовые, печёные корнеплоды и блины",
            "cover_prompt": "сытный февральский стол: бобовые, корнеплоды, блины",
            "scene": "a hearty February table with legumes, baked roots and pancakes"},
    "m03": {"title": "Март", "hint": "первая зелень и лёгкие весенние салаты",
            "cover_prompt": "весенний стол: первая зелень, лёгкий салат",
            "scene": "a fresh spring table with early greens and a light salad"},
    "m04": {"title": "Апрель", "hint": "спаржа, яйца, творог и много зелени",
            "cover_prompt": "апрельский стол: спаржа, яйца, зелень",
            "scene": "an April table with asparagus, eggs and fresh herbs"},
    "m05": {"title": "Май", "hint": "пикник, гриль, молодой картофель и редис",
            "cover_prompt": "майский пикник: гриль, молодая картошка, редис",
            "scene": "a May picnic table with grilled food, new potatoes and radishes"},
    "m06": {"title": "Июнь", "hint": "ягоды, окрошка и лёгкий белок",
            "cover_prompt": "летний стол: ягоды, холодный суп, лёгкий белок",
            "scene": "a summer table with berries, cold soup and light protein"},
    "m07": {"title": "Июль", "hint": "томаты, кабачки и холодные супы",
            "cover_prompt": "июльский стол: томаты, кабачки, холодный суп",
            "scene": "a July table with tomatoes, zucchini and cold soup"},
    "m08": {"title": "Август", "hint": "перцы, баклажаны, урожай и заготовки",
            "cover_prompt": "августовский урожай: перцы, баклажаны, зелень",
            "scene": "an August harvest table with peppers, aubergines and herbs"},
    "m09": {"title": "Сентябрь", "hint": "грибы, тыква, яблоки и сытные салаты",
            "cover_prompt": "сентябрьский стол: грибы, тыква, яблоки",
            "scene": "a September table with mushrooms, pumpkin and apples"},
    "m10": {"title": "Октябрь", "hint": "тыква, капуста и запекание",
            "cover_prompt": "октябрьский стол: тыква, капуста, запечённые овощи",
            "scene": "an October table with pumpkin, cabbage and roasted vegetables"},
    "m11": {"title": "Ноябрь", "hint": "корнеплоды, горячее и витамин C",
            "cover_prompt": "ноябрьский стол: корнеплоды, горячее, цитрусы",
            "scene": "a November table with root vegetables, hot food and citrus"},
    "m12": {"title": "Декабрь", "hint": "цитрусы, праздничные блюда и специи",
            "cover_prompt": "декабрьский стол: цитрусы, праздничные блюда, специи",
            "scene": "a December table with citrus, festive dishes and spices"},
}

SEASONS = {
    "winter": {"title": "Зима", "hint": "согревающие блюда, корнеплоды, цитрусы",
               "cover_prompt": "зимний уютный стол, согревающие блюда",
               "scene": "a cozy winter table with warming comfort food"},
    "spring": {"title": "Весна", "hint": "свежая зелень, лёгкие блюда, первые овощи",
               "cover_prompt": "весенний светлый стол, свежая зелень",
               "scene": "a bright spring table with fresh greens and light dishes"},
    "summer": {"title": "Лето", "hint": "ягоды, томаты, холодные супы и гриль",
               "cover_prompt": "летний стол, ягоды, томаты, зелень",
               "scene": "a summer table with berries, tomatoes and herbs"},
    "autumn": {"title": "Осень", "hint": "грибы, тыква, яблоки и запекание",
               "cover_prompt": "осенний стол, грибы, тыква, яблоки",
               "scene": "an autumn table with mushrooms, pumpkin and apples"},
}

SEASON_BY_MONTH = {12: "winter", 1: "winter", 2: "winter", 3: "spring", 4: "spring", 5: "spring",
                   6: "summer", 7: "summer", 8: "summer", 9: "autumn", 10: "autumn", 11: "autumn"}
SEASON_ORDER = ["winter", "spring", "summer", "autumn"]
SEASON_MONTHS = {
    "winter": ["m12", "m01", "m02"],
    "spring": ["m03", "m04", "m05"],
    "summer": ["m06", "m07", "m08"],
    "autumn": ["m09", "m10", "m11"],
}
SEASON_NEXT = {"winter": "spring", "spring": "summer", "summer": "autumn", "autumn": "winter"}

HOLIDAYS = {
    "holiday_newyear": {
        "title": "Новогодний стол", "short": "Новый год",
        "start": (12, 24), "end": (12, 30),
        "hint": "эффектные, но доступные блюда для новогоднего стола",
        "cover_prompt": "праздничный новогодний стол, эффектные доступные блюда",
        "scene": "a festive New Year table with impressive but simple dishes",
        "days": [
            {"label": "закуска", "prompt": "эффектная, но доступная закуска для новогоднего стола",
             "scene": "an elegant but simple New Year appetizer"},
            {"label": "салат", "prompt": "праздничный салат без майонеза, свежий и нарядный",
             "scene": "a fresh festive salad without heavy dressing"},
            {"label": "горячее", "prompt": "горячее блюдо для новогоднего стола из доступных продуктов",
             "scene": "a festive hot main course for a New Year table"},
            {"label": "рыба", "prompt": "рыбное блюдо для праздничного стола",
             "scene": "a festive fish dish for a celebration"},
            {"label": "гарнир", "prompt": "праздничный гарнир к новогоднему горячему",
             "scene": "a festive side dish for a New Year main course"},
            {"label": "десерт", "prompt": "новогодний десерт, лёгкий и эффектный",
             "scene": "a light and impressive New Year dessert"},
            {"label": "напиток", "prompt": "праздничный домашний напиток для новогоднего стола",
             "scene": "a festive homemade drink for a New Year table"},
        ],
    },
    "holiday_post_ny": {
        "title": "После Нового года", "short": "после НГ",
        "start": (1, 2), "end": (1, 6),
        "hint": "лёгкое меню после праздников: разгрузочные супы и тёплые салаты",
        "cover_prompt": "лёгкий стол после праздников, овощи и зелень",
        "scene": "a light post-holiday table with vegetables and greens",
        "days": [
            {"label": "лёгкий суп", "prompt": "лёгкий разгрузочный суп после праздников",
             "scene": "a light detox vegetable soup"},
            {"label": "тёплый салат", "prompt": "тёплый салат без тяжёлых соусов",
             "scene": "a warm salad without heavy dressing"},
            {"label": "овощное", "prompt": "лёгкое овощное блюдо после праздников",
             "scene": "a light vegetable dish"},
            {"label": "крупяное", "prompt": "лёгкое крупяное или кисломолочное блюдо",
             "scene": "a light grain or dairy dish"},
            {"label": "фруктовое", "prompt": "лёгкий фруктовый перекус после праздников",
             "scene": "a light fruit snack"},
        ],
    },
    "holiday_feb23": {
        "title": "23 февраля", "short": "23 февраля",
        "start": (2, 20), "end": (2, 23),
        "hint": "праздничный ужин: сытные мясные и горячие блюда",
        "cover_prompt": "праздничный февральский ужин, сытное горячее",
        "scene": "a hearty festive February dinner",
        "days": [
            {"label": "мясное горячее", "prompt": "сытное мясное горячее для праздничного ужина",
             "scene": "a hearty meat main course"},
            {"label": "закуска", "prompt": "сытная закуска к праздничному столу",
             "scene": "a hearty appetizer for a festive table"},
            {"label": "гарнир", "prompt": "сытный гарнир к мясному горячему",
             "scene": "a hearty side dish for a meat main course"},
            {"label": "пирог", "prompt": "домашний пирог к праздничному ужину",
             "scene": "a homemade savory pie"},
        ],
    },
    "holiday_mar8": {
        "title": "8 Марта", "short": "8 Марта",
        "start": (3, 5), "end": (3, 8),
        "hint": "весеннее праздничное меню и лёгкие десерты",
        "cover_prompt": "весенний праздничный стол, лёгкие десерты",
        "scene": "a spring festive table with light desserts",
        "days": [
            {"label": "весенний салат", "prompt": "весенний праздничный салат",
             "scene": "a fresh spring festive salad"},
            {"label": "лёгкое горячее", "prompt": "лёгкое горячее блюдо для весеннего праздника",
             "scene": "a light spring main course"},
            {"label": "десерт", "prompt": "лёгкий весенний десерт",
             "scene": "a light spring dessert"},
            {"label": "завтрак", "prompt": "праздничный весенний завтрак",
             "scene": "a festive spring breakfast"},
        ],
    },
    "holiday_may": {
        "title": "Майские", "short": "май",
        "start": (5, 1), "end": (5, 5),
        "hint": "блюда для пикника, мангала и весенних выходных",
        "cover_prompt": "майский пикник, мангал, овощи и зелень",
        "scene": "a May picnic table with grill, vegetables and herbs",
        "days": [
            {"label": "гриль", "prompt": "блюдо для мангала или гриля на майских",
             "scene": "a grilled dish for a May picnic"},
            {"label": "овощи на мангале", "prompt": "овощи на мангале к майскому пикнику",
             "scene": "grilled vegetables for a picnic"},
            {"label": "закуска", "prompt": "закуска для пикника на майских",
             "scene": "a picnic appetizer"},
            {"label": "напиток", "prompt": "домашний напиток для весеннего пикника",
             "scene": "a homemade drink for a spring picnic"},
            {"label": "десерт", "prompt": "лёгкий десерт для майского пикника",
             "scene": "a light dessert for a May picnic"},
        ],
    },
}


def _today() -> date:
    return datetime.now(ZoneInfo(config.REMINDER_TIMEZONE)).date()


def _load() -> dict:
    data = accounts.sess_get(COVERS_KEY)
    return data if isinstance(data, dict) else {}


def _write(data: dict) -> None:
    accounts.sess_set(COVERS_KEY, data)
    accounts.sess_mark_forever(COVERS_KEY)


def _config_ids(slot: str) -> list[str]:
    pairs = dict(p.split("=", 1) for p in (config.VK_SECTION_PHOTOS or "").split(",") if "=" in p)
    return [x.strip() for x in pairs.get(slot, "").split("|") if x.strip().isdigit()]


def _ids(data: dict, slot: str) -> list[str]:
    entry = data.get(slot) or {}
    raw = entry.get("ids") if isinstance(entry, dict) else entry
    out = []
    for value in list(raw or []) + _config_ids(slot):
        pid = str(value).strip()
        if pid.isdigit() and pid not in out:
            out.append(pid)
    return out


def slot_ids(slot: str) -> list[str]:
    """ID фото слота: сначала загруженные в vk:covers, затем старые из .env."""
    return _ids(_load(), slot)


def slot_target(slot: str) -> int:
    holiday = HOLIDAYS.get(slot)
    return len(holiday["days"]) if holiday else 1


def save_cover(slot: str, pid) -> int:
    pid = str(pid).strip()
    if not pid.isdigit():
        return len(slot_ids(slot))
    data = _load()
    entry = data.get(slot)
    if not isinstance(entry, dict):
        entry = {"ids": list(entry or [])}
        data[slot] = entry
    ids = [str(x) for x in entry.get("ids", []) if str(x).isdigit()]
    if pid not in ids:
        ids.append(pid)
    entry["ids"] = ids
    (data.get("skipped") or {}).pop(slot, None)
    _write(data)
    return len(_ids(data, slot))


def set_pending(chat_id, message_id, slot: dict) -> None:
    data = _load()
    pending = data.setdefault("pending", {})
    pending[str(chat_id)] = {**slot, "message_id": int(message_id), "created": _today().isoformat()}
    _write(data)


def get_pending(chat_id):
    return (_load().get("pending") or {}).get(str(chat_id))


def get_pending_by_message(chat_id, message_id):
    pending = get_pending(chat_id)
    if pending and int(pending.get("message_id", 0)) == int(message_id):
        return pending
    return None


def clear_pending(chat_id) -> None:
    data = _load()
    pending = data.get("pending") or {}
    if pending.pop(str(chat_id), None) is not None:
        _write(data)


def skip_slot(slot: str, day: date | None = None, days: int = SKIP_DAYS) -> str:
    d = (day or _today()) + timedelta(days=days)
    data = _load()
    data.setdefault("skipped", {})[slot] = d.isoformat()
    _write(data)
    return d.isoformat()


def _is_skipped(data: dict, slot: str, day: date) -> bool:
    raw = (data.get("skipped") or {}).get(slot)
    if not raw:
        return False
    try:
        return day < date.fromisoformat(raw)
    except ValueError:
        return False


def quota_used(day: date | None = None) -> int:
    d = (day or _today()).isoformat()
    quota = _load().get("quota") or {}
    return int(quota.get("n", 0)) if quota.get("day") == d else 0


def bump_quota(day: date | None = None) -> int:
    d = (day or _today()).isoformat()
    data = _load()
    quota = data.get("quota") or {}
    n = int(quota.get("n", 0)) + 1 if quota.get("day") == d else 1
    data["quota"] = {"day": d, "n": n}
    _write(data)
    return n


def holiday_window(key: str, year: int) -> tuple[date, date]:
    h = HOLIDAYS[key]
    return date(year, *h["start"]), date(year, *h["end"])


def holiday_at(day: date) -> dict | None:
    for key, h in HOLIDAYS.items():
        start, end = holiday_window(key, day.year)
        if start <= day <= end:
            return {**h, "key": key, "start_date": start, "end_date": end, "target": len(h["days"])}
    return None


def holiday_candidates(day: date, horizon: int = 21) -> list[dict]:
    """Активные и начинающиеся в пределах horizon дней праздники, ближние первыми."""
    out = []
    for key, h in HOLIDAYS.items():
        start, end = holiday_window(key, day.year)
        if start <= day <= end:
            until = 0
        else:
            if start < day:
                start = date(day.year + 1, *h["start"])
            until = (start - day).days
            if until > horizon:
                continue
        out.append({"key": key, "start_date": start, "days_until": until, "target": len(h["days"])})
    out.sort(key=lambda x: (x["days_until"], x["start_date"]))
    return out


def month_key(day: date) -> str:
    return f"m{day.month:02d}"


def season_key(day: date) -> str:
    return SEASON_BY_MONTH[day.month]


def theme_for(day: date) -> dict:
    season = season_key(day)
    holiday = holiday_at(day)
    if holiday:
        return {"level": "holiday", "key": holiday["key"], "title": holiday["title"],
                "hint": holiday["hint"], "cover_prompt": holiday["cover_prompt"],
                "scene": holiday["scene"], "season": season, "month": month_key(day)}
    month = MONTHS[month_key(day)]
    return {"level": "month", "key": month_key(day), "title": month["title"],
            "hint": month["hint"], "cover_prompt": month["cover_prompt"],
            "scene": month["scene"], "season": season, "month": month_key(day)}


def _slot(slot: str, title: str, prompt: str, scene: str, index: int = 0, target: int = 1) -> dict:
    return {"slot": slot, "index": index, "done": len(slot_ids(slot)), "target": target,
            "title": title, "prompt": prompt, "scene": scene,
            "label": f"{title} {index + 1}/{target}"}


def _season_slots(season: str) -> list[dict]:
    out = []
    for code in SECTION_CODES:
        out.append({
            "slot": f"{code}_{season}",
            "title": f"{SECTION_LABELS[code]}, {SEASONS[season]['title'].lower()}",
            "prompt": f"{SEASONS[season]['cover_prompt']}. {SECTION_PROMPTS[code]}",
            "scene": f"{SEASONS[season]['scene']}, {SECTION_SCENES[code]}",
        })
    return out


def _month_slots(month: str) -> list[dict]:
    out = []
    for code in SECTION_CODES:
        out.append({
            "slot": f"{code}_{month}",
            "title": f"{SECTION_LABELS[code]}, {MONTHS[month]['title'].lower()}",
            "prompt": f"{MONTHS[month]['cover_prompt']}. {SECTION_PROMPTS[code]}",
            "scene": f"{MONTHS[month]['scene']}, {SECTION_SCENES[code]}",
        })
    return out


def next_needed_cover(day: date | None = None) -> dict | None:
    """Одна следующая обложка по приоритету: праздник → текущий сезон → следующий →
    месяцы текущего сезона → месяцы следующего → дальние сезоны → остальные месяцы."""
    d = day or _today()
    data = _load()
    current, following = season_key(d), SEASON_NEXT[season_key(d)]

    for item in holiday_candidates(d):
        if _is_skipped(data, item["key"], d):
            continue
        ids = _ids(data, item["key"])
        h = HOLIDAYS[item["key"]]
        if len(ids) < len(h["days"]):
            card = h["days"][len(ids)]
            return _slot(item["key"], f"{h['title']}: {card['label']}", card["prompt"],
                         card["scene"], index=len(ids), target=len(h["days"]))

    for season in (current, following):
        for item in _season_slots(season):
            if not _is_skipped(data, item["slot"], d) and not _ids(data, item["slot"]):
                return _slot(**item)

    for season in (current, following):
        for month in SEASON_MONTHS[season]:
            for item in _month_slots(month):
                if not _is_skipped(data, item["slot"], d) and not _ids(data, item["slot"]):
                    return _slot(**item)

    far = []
    idx = SEASON_ORDER.index(following)
    for step in range(1, len(SEASON_ORDER)):
        season = SEASON_ORDER[(idx + step) % len(SEASON_ORDER)]
        if season not in (current, following) and season not in far:
            far.append(season)
    for season in far:
        for item in _season_slots(season):
            if not _is_skipped(data, item["slot"], d) and not _ids(data, item["slot"]):
                return _slot(**item)

    used_months = set(SEASON_MONTHS[current]) | set(SEASON_MONTHS[following])
    for month in MONTHS:
        if month in used_months:
            continue
        for item in _month_slots(month):
            if not _is_skipped(data, item["slot"], d) and not _ids(data, item["slot"]):
                return _slot(**item)
    return None


def _next_month(day: date) -> str:
    return f"m{1 if day.month == 12 else day.month + 1:02d}"


def progress(day: date | None = None) -> dict:
    d = day or _today()
    data = _load()
    current, following = season_key(d), SEASON_NEXT[season_key(d)]
    holidays = []
    total = 0
    done = 0
    for key, h in HOLIDAYS.items():
        target = len(h["days"])
        have = min(len(_ids(data, key)), target)
        holidays.append({"key": key, "title": h["title"], "done": have, "target": target})
        total += target
        done += have
    seasons = []
    for season in (current, following):
        have = sum(1 for c in SECTION_CODES if _ids(data, f"{c}_{season}"))
        seasons.append({"key": season, "title": SEASONS[season]["title"], "done": have, "target": 12})
        total += 12
        done += have
    months = []
    for month in (month_key(d), _next_month(d)):
        have = sum(1 for c in SECTION_CODES if _ids(data, f"{c}_{month}"))
        months.append({"key": month, "title": MONTHS[month]["title"], "done": have, "target": 12})
        total += 12
        done += have
    total += (len(SEASONS) - 2) * 12 + (len(MONTHS) - 2) * 12
    done += sum(
        1 for season in SEASONS if season not in (current, following)
        for c in SECTION_CODES if _ids(data, f"{c}_{season}")
    )
    done += sum(
        1 for month in MONTHS if month not in (month_key(d), _next_month(d))
        for c in SECTION_CODES if _ids(data, f"{c}_{month}")
    )
    return {"total": total, "done": done, "holidays": holidays, "seasons": seasons,
            "months": months, "current_season": current, "next_season": following,
            "current_month": month_key(d), "next_month": _next_month(d)}


def progress_text(day: date | None = None) -> str:
    p = progress(day)
    lines = [f"🎨 Обложки ВК — {p['done']}/{p['total']}", "", "Праздники:"]
    for h in p["holidays"]:
        mark = "✅ " if h["done"] >= h["target"] else ""
        lines.append(f"{mark}• {h['title']} — {h['done']}/{h['target']}")
    lines.append("")
    for s in p["seasons"]:
        lines.append(f"• Сезон «{s['title']}» — {s['done']}/{s['target']}")
    lines.append("")
    for m in p["months"]:
        lines.append(f"• Месяц «{m['title']}» — {m['done']}/{m['target']}")
    nxt = next_needed_cover(day)
    lines.append("")
    lines.append(f"Следующее по плану: «{nxt['title']}»." if nxt else "Все слоты заполнены.")
    return "\n".join(lines)


def parse_photo_link(text: str):
    """-> (owner_id, pid) из ссылки vk.com/vk.ru/photo-... или None, None."""
    m = re.search(r"(?:https?://)?(?:m\.)?(?:vk\.(?:com|ru)/)?photo(-?\d+)_(\d+)", text or "", re.I)
    if not m:
        return None, None
    return int(m.group(1)), m.group(2)


def save_cover_link(chat_id, text: str, reply_message_id=None, gid: int | None = None) -> dict:
    pending = get_pending_by_message(chat_id, reply_message_id) if reply_message_id else None
    pending = pending or get_pending(chat_id)
    if not pending:
        return {"ok": False, "text": "Нет ожидающего слота. Откройте /covers и нажмите «Сгенерировать обложку»."}

    owner, pid = parse_photo_link(text)
    if not pid and reply_message_id and (text or "").strip().isdigit():
        pid, owner = text.strip(), None
    if not pid:
        return {"ok": False, "text": "Не вижу ссылку на фото. Пришлите https://vk.ru/photo-<id>_<id>."}
    if owner is not None and gid is not None and abs(owner) != abs(int(gid)):
        return {"ok": False, "text": "Это фото другого сообщества или пользователя. "
                                      f"Нужно фото из альбома сообщества {gid}."}

    slot = pending["slot"]
    target = slot_target(slot)
    done = save_cover(slot, pid)
    clear_pending(chat_id)
    title = pending.get("title") or slot
    tail = ""
    nxt = next_needed_cover(_today())
    if nxt:
        tail = f" Следующее по плану: «{nxt['title']}»."
    else:
        tail = " Все слоты заполнены."
    return {"ok": True, "slot": slot, "done": done, "target": target,
            "text": f"✅ Сохранил обложку для «{title}»: {min(done, target)}/{target}.{tail}"}
