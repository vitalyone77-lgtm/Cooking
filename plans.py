"""
Тарифы: что доступно бесплатно и что — по подписке.

Настройки тарифов меняются в админке (/admin → «Тарифы и лимиты») и лежат в базе (accounts.settings);
чего там нет — берётся из .env (config.py, раздел «Подписка»). Бот и сайт — разные процессы, поэтому
перечитываем базу не чаще раза в SETTINGS_TTL секунд: изменение из админки доходит до обоих за ~15 с.

Пока PAYWALL_ENABLED выключен, у всех один план «open» — прежние лимиты, ничего не меняется.
После включения:
  anon    — сайт без входа через Telegram (минимум: попробовать);
  free    — аккаунт Telegram без подписки;
  premium — подписка, пробный период или промокод.
"""
import time

import accounts
import config

# что можно менять из админки: имя -> (кто может: owner — только владелец, all — и партнёр, тип)
# Решение владельца 2026-11-02 (02.11.2026 в CHANGELOG): партнёр ВЕЗДЕ только смотрит, менять может только
# владелец — /admin/api/settings уже проверяет это для всех полей сразу (_need_admin(owner=True)). Метки
# "all" ниже раньше были не поправлены и могли сбить с толку при будущей доработке отдельных ручек на
# партнёра: без реального разделения прав это просто неверная документация, поэтому метки исправлены на
# owner везде (2026-11-11).
EDITABLE = {
    "PAYWALL_ENABLED": ("owner", bool),
    "DAILY_GEN_CAP": ("owner", int),
    "DAILY_GEN_CAP_ANON": ("owner", int),
    "WEB_IP_DAILY_GENS": ("owner", int),
    "PARTNER_SHARE_PCT": ("owner", int),
    "LIMITS_FREE": ("owner", str),
    "LIMITS_PREMIUM": ("owner", str),
    "LIMITS_ANON": ("owner", str),
    "PREMIUM_FEATURES": ("owner", list),
    "TRIAL_DAYS": ("owner", int),
    "PREMIUM_PLANS": ("owner", str),
    "PRICE_LADDER": ("owner", bool),
    "STARS_AUTO": ("owner", bool),
    "FEATURE_ROLLOUT": ("owner", dict),
    "TESTER_IDS": ("owner", list),
    "PREMIUM_TEXT_MONTH": ("owner", int),
    "PREMIUM_PHOTO_MONTH": ("owner", int),
    "PREMIUM_TEXT_DAILY": ("owner", int),
    "FREE_TEXT_MONTH": ("owner", int),
    "FREE_PHOTO_MONTH": ("owner", int),
    "FREE_MONTHLY_POOL": ("owner", int),
}
SETTINGS_TTL = 15
_cache: dict = {"ts": 0.0, "data": {}}


def _overrides() -> dict:
    if time.time() - _cache["ts"] > SETTINGS_TTL:
        try:
            _cache["data"] = accounts.settings_all()
        except Exception:  # noqa: BLE001 — база недоступна: живём на .env
            pass
        _cache["ts"] = time.time()
    return _cache["data"]


def cfg(name: str):
    """Значение настройки: из админки (если меняли), иначе из .env."""
    data = _overrides()
    if name in data:
        return data[name]
    return getattr(config, name)


def reload() -> None:
    _cache["ts"] = 0.0


KINDS = ("recipe", "daymenu", "week", "missing", "photo", "label", "voice", "foodai")


def _parse_limits(spec: str) -> dict[str, tuple[int, str]]:
    """Разбирает только месячные лимиты «вид=N/m». Старые «вид=N/дней» пропускаются."""
    out = {}
    for part in (spec or "").split(","):
        if "=" not in part:
            continue
        kind, val = part.split("=", 1)
        n, sep, period = val.strip().partition("/")
        if not sep or period.strip().lower() not in ("m", "month", "мес"):
            continue
        try:
            out[kind.strip()] = (max(0, int(n)), "month")
        except ValueError:
            continue
    return out


def _monthly_defaults(plan: str) -> dict[str, tuple[int, str]]:
    return _parse_limits((getattr(config, "MONTHLY_LIMITS", {}) or {}).get(plan, ""))


def limits_of(plan: str) -> dict[str, tuple[int, str]]:
    spec = {"open": config.LIMITS_OPEN, "free": cfg("LIMITS_FREE"), "premium": cfg("LIMITS_PREMIUM"),
            "anon": cfg("LIMITS_ANON")}.get(plan, "")
    out = _parse_limits(spec)
    defaults = _monthly_defaults(plan)
    return {kind: out.get(kind, defaults.get(kind, (0, "month"))) for kind in KINDS}


PREMIUM_NAME = "Повар"
PLAN_TITLES = {"open": "Полный доступ", "free": "Бесплатный", "premium": PREMIUM_NAME, "anon": "Без входа"}
KIND_TITLES = {"recipe": "Блюда", "daymenu": "Меню на день", "week": "Планы на 3 дня", "missing": "Замены продуктов",
               "photo": "Фото (рецепт или полка)", "label": "Проверки состава", "voice": "Голосовые сообщения",
               "foodai": "Вопросы о калорийности"}

# ---------- автоматическая лестница цен ----------
# Первые участники получают низкую цену без публичного таймера повышения: в интерфейсе только
# подпись текущего этапа. Даты — по Москве. Ручное переопределение: админка → «Цены по расписанию»
# (PRICE_LADDER=false) и поля PREMIUM_PLANS.
MSK = 3 * 3600
PRICE_STAGES = (
    {"start": "2026-12-12", "end": "2027-03-12", "month": (99, 65), "year": (790, 525),
     "label": "Стартовая цена для первых участников"},
    {"start": "2027-03-12", "end": "2027-09-12", "month": (149, 100), "year": (1199, 800),
     "label": "Специальная цена раннего доступа"},
    {"start": "2027-09-12", "end": None, "month": (199, 135), "year": (1499, 1000),
     "label": "Поддержка развития проекта"},
)


def _msk_ts(day: str) -> float:
    """Начало календарного дня по Москве в секундах эпохи."""
    y, m, d = (int(x) for x in day.split("-"))
    import calendar
    return float(calendar.timegm((y, m, d, 0, 0, 0)) - MSK)


def price_stage(now: float | None = None) -> dict:
    """Текущий этап лестницы: {start, end, month, year, label}."""
    ts = time.time() if now is None else now
    for st in PRICE_STAGES:
        if ts >= _msk_ts(st["start"]) and (st["end"] is None or ts < _msk_ts(st["end"])):
            return st
    return PRICE_STAGES[0] if ts < _msk_ts(PRICE_STAGES[0]["start"]) else PRICE_STAGES[-1]


def stage_label(now: float | None = None) -> str:
    return price_stage(now)["label"]


def _ladder_offers(now: float | None = None) -> list[dict]:
    st = price_stage(now)
    out = []
    for key, days, pair in (("month", 30, st["month"]), ("year", 365, st["year"])):
        out.append({"key": key, "days": days, "rub": pair[0], "stars": pair[1],
                    "title": {30: "Месяц", 365: "Год"}.get(days, f"{days} дней")})
    return out

# новые функции: включаются по шагам — сначала тестировщикам, потом подписке или всем
NEW_FEATURES = {"voice": "🎙 Голосовой ввод (продукты, пожелания, полка)",
                "photo_recipe": "📷 Рецепт по фото холодильника",
                "photo_shelf": "📷 Полка по фото",
                "kbju": "📊 КБЖУ-справка по продукту"}
ROLLOUT_LEVELS = {"off": "выключено", "testers": "тестировщики", "premium": "подписка", "all": "все"}
# новые функции, которым мало «off» по умолчанию: КБЖУ сразу продаём подписке
DEFAULT_ROLLOUT = {"kbju": "premium"}
FEATURE_TITLES = {"memory": "Исключение продуктов и полка",
                  "pdf": "PDF для чтения без интернета", "cart": "Корзина ВкусВилла с ценами",
                  "tailor": "«🎯 Под меня»: рецепт из книги под ваши исключения, цель и пожелания",
                  "mylist": "📝 Свой список покупок с галочками — отправить и отмечать вместе",
                  "kbju": "📊 КБЖУ-справка: калории и БЖУ на 100 г, порцию и ваше количество"}


def paywall() -> bool:
    return bool(cfg("PAYWALL_ENABLED"))


def is_anon(uid) -> bool:
    return str(uid).startswith("w")


def testers() -> set[str]:
    """Тестировщики из админки + администраторы из ADMIN_TG_IDS (им тоже нужно проверять новое)."""
    return {str(x).strip() for x in list(cfg("TESTER_IDS") or []) + list(config.ADMIN_TG_IDS) if str(x).strip()}


def is_tester(uid) -> bool:
    return str(uid) in testers()


PREVIEW_KEY = "preview:uids"
_preview_cache: dict = {"ts": 0.0, "uids": set()}


def _preview_uids() -> set:
    if time.time() - _preview_cache["ts"] > SETTINGS_TTL:
        try:
            _preview_cache["uids"] = set((accounts.sess_get(PREVIEW_KEY) or {}).get("uids", []))
        except Exception:  # noqa: BLE001
            pass
        _preview_cache["ts"] = time.time()
    return _preview_cache["uids"]


def is_preview(uid) -> bool:
    """Тестовый аккаунт владельца: для него подписка как будто включена, для всех остальных ничего не меняется."""
    return str(uid) in _preview_uids()


def preview_add(uid) -> None:
    uids = set((accounts.sess_get(PREVIEW_KEY) or {}).get("uids", [])) | {str(uid)}
    accounts.sess_set(PREVIEW_KEY, {"uids": sorted(uids)})
    accounts.sess_mark_forever(PREVIEW_KEY)
    _preview_cache["uids"], _preview_cache["ts"] = uids, time.time()


def paywall_for(uid) -> bool:
    return paywall() or is_preview(uid)


def plan_of(uid) -> str:
    if not paywall_for(uid):
        return "open"
    if is_anon(uid):
        return "anon"
    return "premium" if is_tester(uid) or accounts.is_premium(uid) else "free"


def shelf_on(uid) -> bool:
    """«Полка» работает, только если человек её сам включил в профиле (после согласия) и она входит в его тариф."""
    if is_anon(uid) or not has_feature(uid, "memory"):
        return False
    try:
        return accounts.consent_get(uid) and "shelf" in accounts.goals_get(uid)["feats"]
    except Exception:  # noqa: BLE001
        return False


def diary_on(uid) -> bool:
    """Дневник питания включён галочкой в профиле (после согласия)."""
    if is_anon(uid):
        return False
    try:
        return accounts.consent_get(uid) and "diary" in accounts.goals_get(uid)["feats"]
    except Exception:  # noqa: BLE001
        return False


def rollout() -> dict[str, str]:
    raw = cfg("FEATURE_ROLLOUT") or {}
    if isinstance(raw, str):
        raw = dict(p.split("=", 1) for p in raw.split(",") if "=" in p)
    out = {k: DEFAULT_ROLLOUT.get(k, "off") for k in NEW_FEATURES}
    out.update({k.strip(): str(v).strip() for k, v in raw.items()
                if k.strip() in NEW_FEATURES and str(v).strip() in ROLLOUT_LEVELS})
    return out


def feature_on(uid, name: str) -> bool:
    """Новая функция (NEW_FEATURES) включена для этого человека: off / testers / premium / all."""
    level = rollout().get(name, "off")
    if level == "all":
        return True
    if level == "off" or is_anon(uid):
        return False
    if is_tester(uid):
        return True
    return level == "premium" and plan_of(uid) in ("premium", "open")


def limit(uid, kind: str) -> tuple[int, str] | None:
    """(сколько, "month") для вида подбора или None — без ограничения (например, день плана)."""
    return limits_of(plan_of(uid)).get(kind)


def has_feature(uid, feature: str) -> bool:
    """memory / pdf / cart / noads — при включённой подписке только для неё (если отмечены в PREMIUM_FEATURES)."""
    if not paywall_for(uid) or feature not in (cfg("PREMIUM_FEATURES") or []):
        return True
    return plan_of(uid) == "premium"


def kbju_on(uid) -> bool:
    """КБЖУ-справка: новая функция (шаг включения в админке) и галочка «только в подписке».

    Одного has_feature мало: у mylist/КБЖУ нет отдельного шага в NEW_FEATURES. Одного
    feature_on мало: админка может открыть функцию всем, а галочка «только в подписке»
    останется. Поэтому нужны обе проверки; анонимам справка недоступна.
    """
    if is_anon(uid):
        return False
    return has_feature(uid, "kbju") and feature_on(uid, "kbju")


def can_upsell(uid) -> bool:
    """Есть ли смысл показывать «Поддержать проект» (подписка включена и её ещё нет)."""
    return paywall_for(uid) and plan_of(uid) != "premium"


def offers(now: float | None = None) -> list[dict]:
    """[{key, days, rub, stars, title}] из расписания цен или PREMIUM_PLANS (ручной режим)."""
    if cfg("PRICE_LADDER"):
        return _ladder_offers(now)
    out = []
    for part in (cfg("PREMIUM_PLANS") or "").split(","):
        if "=" not in part:
            continue
        key, val = part.split("=", 1)
        bits = (val.split(":") + ["0", "0", "0"])[:3]
        try:
            days, rub, stars = (int(b) for b in bits)
        except ValueError:
            continue
        title = {30: "Месяц", 365: "Год"}.get(days, f"{days} дней")
        out.append({"key": key.strip(), "days": days, "rub": rub, "stars": stars, "title": title})
    return out


CHECK_KEY = "check"


def check_offer() -> dict | None:
    """Тариф «Проверка оплаты» (на 1 день, копейки): им владелец проверяет платёжку настоящими деньгами; видят и могут купить только тестировщики."""
    rub = int(config.PAYANYWAY_CHECK_RUB or 0)
    return {"key": CHECK_KEY, "days": 1, "rub": rub, "stars": 0, "title": "Проверка оплаты"} if rub > 0 else None


def offer(key: str) -> dict | None:
    if key == CHECK_KEY:
        return check_offer()
    return next((o for o in offers() if o["key"] == key), None)


def pay_offers_for(uid) -> list[dict]:
    """Тарифы для оплаты картой: обычные + «Проверка оплаты» для тестировщиков."""
    out = [o for o in offers() if o["rub"]]
    chk = check_offer()
    if chk and (is_tester(uid) or is_preview(uid)):
        out.append(chk)
    return out


def _promo_expired_row(p: dict, now: float | None = None) -> bool:
    """Истёк ли код. valid_days=0 — бессрочно; created_at=0 (код без даты) истёкшим не считаем."""
    valid = int(p.get("valid_days") or 0)
    created = float(p.get("created_at") or 0)
    if valid <= 0 or created <= 0:
        return False
    return (now if now is not None else time.time()) - created > valid * 86400


def promo_expired(code, now: float | None = None) -> bool:
    """Промокод существует, но истёк. Принимает код или строку из accounts.promo_codes_all()."""
    if isinstance(code, dict):
        return _promo_expired_row(code, now)
    code = (str(code) or "").strip().upper()
    try:
        row = accounts._q("SELECT valid_days, created_at FROM promo_codes WHERE code=?", (code,), one=True)
    except Exception:  # noqa: BLE001 — базы нет: нечего истекать
        return False
    if not row:
        return False
    return _promo_expired_row({"valid_days": row[0], "created_at": row[1]}, now)


def _promo_days_left(p: dict, now: float) -> int | None:
    valid = int(p.get("valid_days") or 0)
    created = float(p.get("created_at") or 0)
    if valid <= 0 or created <= 0:
        return None
    left = valid * 86400 - (now - created)
    return max(0, int((left + 86399) // 86400))     # ceil: «осталось 1 день» пока не истёк


def promo_status(p: dict, now: float | None = None) -> dict:
    """Статус для админки: истёк ли и сколько дней осталось (None — бессрочно)."""
    now = now if now is not None else time.time()
    return {"expired": _promo_expired_row(p, now), "days_left": _promo_days_left(p, now)}


def promo_codes() -> dict:
    """code -> (days, max_uses, valid_days, created_at). Читает accounts.promo_codes_all()."""
    out = {}
    try:
        rows = accounts.promo_codes_all()
    except Exception:  # noqa: BLE001 — база недоступна: промокодов просто нет
        return out
    for p in rows:
        out[p["code"]] = (p["days"], p["max_uses"], p["valid_days"], p["created_at"])
    return out


def promo_info(code: str) -> dict | None:
    """Полная информация о действующем промокоде. None — нет такого или истёк."""
    try:
        return accounts.promo_get(code)
    except Exception:  # noqa: BLE001 — база недоступна: считаем, что кода нет
        return None


def promo_days(code: str, now: float | None = None) -> int:
    """Сколько дней даёт код; 0 — нет такого кода или он истёк."""
    p = promo_info(code)
    if not p or _promo_expired_row(p, now):
        return 0
    return p["days"]


def promo_max(code: str) -> int:
    p = promo_info(code)
    return p["max_uses"] if p else 0


def maybe_start_trial(uid) -> float | None:
    """Первый упор в лимит бесплатного плана — включаем пробный полный доступ (один раз на аккаунт)."""
    days = int(cfg("TRIAL_DAYS") or 0)
    if not paywall_for(uid) or is_anon(uid) or days <= 0:
        return None
    if plan_of(uid) == "premium":
        # уже есть подписка (промокод, друзья, оплата) и упёрлись в её лимит — пробная неделя ничего не добавит,
        # а сгорела бы молча и не досталась потом (аудит 15.11.2026)
        return None
    return accounts.start_trial(uid, days)


def trial_available(uid) -> bool:
    """Можно ли предложить «попробовать тариф»: подписка включена, человек вошёл, пробный ещё не использован."""
    days = int(cfg("TRIAL_DAYS") or 0)
    return bool(paywall_for(uid) and not is_anon(uid) and days > 0 and plan_of(uid) != "premium" and accounts.trial_available(uid))


def next_step(uid) -> dict | None:
    """Мягкая подсказка, что можно сделать дальше: {"text", "action": login | trial | sub}. Пока подписка выключена, лимиты у всех одни, подсказывать нечего."""
    if not paywall_for(uid):
        return None
    if is_anon(uid):
        return {"text": "Войдите в профиль: рецептов в месяц станет больше. Это бесплатно.", "action": "login"}
    if plan_of(uid) == "premium":
        return None
    if trial_available(uid):
        return {"text": f"Можно {int(cfg('TRIAL_DAYS'))} дней бесплатно попробовать удобные функции в благодарность.", "action": "trial"}
    return {"text": "Если проект полезен, его можно поддержать — откроются удобные функции и больше подборов.", "action": "sub"}


def locked_text(what: str, uid) -> str:
    """Текст при нажатии на функцию, которой нет в текущем тарифе."""
    extra = (f" Можно {int(cfg('TRIAL_DAYS'))} дней попробовать бесплатно: Профиль → Настройки → Поддержать проект."
             if trial_available(uid) else " Профиль → Настройки → Поддержать проект.")
    return f"Программа «{PREMIUM_NAME}»: {what} открывается за поддержку проекта.{extra}"


def status_text(uid) -> str:
    plan = plan_of(uid)
    if plan == "open":
        return "💛 Сейчас все функции открыты для всех."
    if plan == "premium":
        until = accounts.premium_until(uid)
        return f"💛 Программа «{PREMIUM_NAME}»: функции открыты до {time.strftime('%d.%m.%Y', time.localtime(until))}. Спасибо за поддержку проекта!"
    lim = limits_of("anon" if plan == "anon" else "free")
    parts = [f"{KIND_TITLES[k]}: {n} в месяц" for k, (n, _) in lim.items() if k in KIND_TITLES]
    return "🆓 Бесплатный план — " + "; ".join(parts) + "."
