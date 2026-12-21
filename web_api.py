"""
Автономная веб-версия кухонного помощника (не зависит от Telegram-бота как процесса).
Запуск:  uvicorn web_api:app --host 127.0.0.1 --port 8081
Отдаёт и страницу (/), и API (/api/*), и админку (/admin). Использует то же ядро, что бот:
ai.py, search.py, prompts.py, day_menu.py, week_menu.py, favorites.py, shopping.py, stores/.

Пользователь = устройство: при первом визите браузер получает случайный код и хранит его у себя
(без регистрации). Меню и планы веба лежат отдельно от бота (папка web_data/). После «Войти через Telegram»
устройство привязано к аккаунту (accounts.py): лимиты, подписка, полка и избранное — общие с ботом.
"""
import asyncio
import base64
import contextvars
import functools
import httpx
import logging
from collections import deque
from html import escape
import hashlib
import hmac
import json
import random
import re
import secrets
import shutil
import sqlite3
import time
import uuid
from pathlib import Path
from urllib.parse import quote, urlencode

from fastapi import FastAPI, Header, HTTPException, Request, Response, UploadFile, File, Form as FForm
from fastapi.middleware.gzip import GZipMiddleware
from fastapi.responses import FileResponse, HTMLResponse, RedirectResponse, JSONResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field

import config
import web_db
import web_pdf
import seo_pages
import missing as missing_mod
import day_menu
import week_menu
import favorites as fav_mod
import recipe_math
import referrals
import recipe_share
import stars_rate

# Данные веба — в отдельные файлы (до первого использования модулей)
day_menu.DAY_MENU_FILE = web_db.DATA_DIR / "day_menu.json"
week_menu.WEEK_MENU_FILE = web_db.DATA_DIR / "week_menu.json"
fav_mod.FAVORITES_FILE = web_db.DATA_DIR / "favorites.json"

from ai import generate_recipe
import usage
import accounts
import analytics
import book
import cards
import charts
import food_ai
import foods
import menu_score
import partners
import payanyway
import payinfo
import plans
import profile_ctx
import shoplists
import vision
from cuisines import CUISINE_LABELS, PORTION_LABELS, PORTION_ORDER
from keyboards import MEAL_LABELS, sort_meals, CUISINE_BUTTONS
from search import search_recipes, format_results_for_prompt
from shopping import department_of, terms_from_recipe_text, extract_shopping_terms, extract_dish_title, amounts_from_recipe_text, item_amounts, _fmt_amount, _find_amount
from storage import get_all_users
from stores import prefs as store_prefs
from stores.links import STORES, DEFAULT_STORES, search_url, short_name
from stores.basket import build_priced_basket

BASE = Path(__file__).parent
logging.getLogger("httpx").setLevel(logging.WARNING)      # адреса запросов (в т.ч. с токеном бота) не пишем в журнал
app = FastAPI(title="Kitchen", docs_url=None, redoc_url=None, openapi_url=None)
app.add_middleware(GZipMiddleware, minimum_size=1000)   # HTML/JS сайта в 3-4 раза меньше по сети
app.mount("/uploads", StaticFiles(directory=web_db.DATA_DIR / "uploads"), name="uploads")

APPLIANCES = {"airfryer": "Аэрогриль", "multicooker": "Мультиварка", "oven": "Духовка", "stove": "Плита"}


# ---------------- вспомогательное ----------------

def _dev(x_device: str | None) -> int:
    dev_id = web_db.device_id((x_device or "").strip())
    if dev_id is None:
        raise HTTPException(401, "device")
    tg = accounts.tg_of_device(dev_id)
    if tg and tg < accounts.VK_OFFSET:
        usage.touch(tg)          # заходит на сайт — напоминания в Telegram не нужны (аккаунтам ВК напоминать в Telegram нечем)
    return dev_id


def _uid(dev_id: int) -> str:
    return accounts.web_uid(dev_id)


def _mark_home(dev_id: int, items: list[dict]) -> list[dict]:
    """Продукты, которые уже на полке аккаунта, помечаем home=True (на сайте они идут отдельным списком)."""
    uid = _uid(dev_id)
    if items and not plans.is_anon(uid) and plans.shelf_on(uid):
        for i in accounts.shelf_match(uid, [it.get("name", "") for it in items]):
            items[i]["home"] = True
    return items


def _cid(dev_id: int) -> int:
    """Чьи готовые меню: у вошедшего это его аккаунт (то же, что в боте), у гостя устройство.
    Меню, составленное на этом устройстве до входа, переносим в аккаунт, если там своего ещё нет."""
    dev_cid = web_db.chat_id_of(dev_id)
    acc = accounts.tg_of_device(dev_id)
    if not acc:
        return dev_cid
    for load, save in ((day_menu._load_menu, day_menu._save_menu), (week_menu._load, week_menu._save)):
        if load(acc) is None:
            mine = load(dev_cid)
            if mine is not None:
                save(acc, mine)
    return int(acc)


def parse_shopping(md: str) -> list[dict]:
    """Из Markdown-сообщения со ссылками (как в боте) делает структуру для веба."""
    items = []
    for line in (md or "").splitlines():
        if line.startswith("• ") and " — " in line:
            name, _, rest = line[2:].partition(" — ")
            links = [{"store": s, "url": u} for s, u in re.findall(r"\[([^\]]+)\]\(([^)]+)\)", rest)]
            items.append({"name": name.strip(), "links": links})
    return items


def with_amounts(items: list[dict], amounts: dict[str, int], text: str = "") -> list[dict]:
    """Дописывает к продуктам, сколько их нужно купить (из рецепта/меню). text — рецепт: для «2 ст. л.» и «по вкусу»."""
    for it, am in zip(items, item_amounts([i["name"] for i in items], amounts, text)):
        if am:
            it["amount"] = am
    return items


def links_for(terms: list[str]) -> list[dict]:
    return [{"name": t, "department": department_of(t),
             "links": [{"store": short_name(s), "url": search_url(s, t)} for s in DEFAULT_STORES]}
            for t in terms]


class Params(BaseModel):
    cuisine: str = "classic"
    macro_goal: str = Field("", max_length=200)
    preferred: str = Field("", max_length=300)
    excluded: str = Field("", max_length=300)
    only_available: bool = False
    use_all: bool = False
    time: str = Field("Не важно", max_length=20)
    servings: int = Field(2, ge=1, le=6)
    portion: str = Field("normal", pattern="^(small|normal|large)$")
    appliance: list[str] = []
    meals: list[str] = []

    def to_data(self) -> dict:
        if self.cuisine not in CUISINE_LABELS:
            raise HTTPException(400, "Неизвестный тип питания")
        keys = [a for a in self.appliance if a in APPLIANCES]
        if not keys:
            raise HTTPException(400, "Выберите, в чём готовить")
        return {"cuisine": self.cuisine, "macro_goal": self.macro_goal.strip(), "preferred": self.preferred.strip(),
                "excluded": self.excluded.strip(), "only_available": self.only_available, "use_all": self.use_all,
                "time": self.time, "servings": self.servings, "portion": self.portion,
                "appliance": keys, "appliance_labels": [APPLIANCES[k] for k in keys]}

    def meal_keys(self) -> list[str]:
        keys = sort_meals(self.meals)
        if not keys:
            raise HTTPException(400, "Выберите хотя бы один приём пищи")
        return keys


# ---------------- фоновые задачи (генерация долгая) ----------------

JOBS: dict[str, dict] = {}
JOB_TIMEOUT = 300       # секунд на одну генерацию (аудит 15.11.2026)
_RUN_KEY = "running_jobs"      # незаконченные платные задачи: если процесс перезапустят посреди работы — попытку вернём
_run_lock = __import__("threading").Lock()


def _run_mark(job_id: str, dev_id: int, spend: dict | None, on: bool) -> None:
    if not spend:
        return
    with _run_lock:
        try:
            cur = json.loads(web_db.kv_get(_RUN_KEY) or "{}")
        except ValueError:
            cur = {}
        if on:
            cur[job_id] = {"dev": dev_id, "spend": spend, "ts": time.time()}
        else:
            cur.pop(job_id, None)
        web_db.kv_set(_RUN_KEY, json.dumps(cur))


def refund_interrupted() -> int:
    """При запуске сайта: задачи, которые оборвал перезапуск (выкладка обновления), — попытки обратно."""
    with _run_lock:
        try:
            cur = json.loads(web_db.kv_get(_RUN_KEY) or "{}")
        except ValueError:
            cur = {}
        web_db.kv_set(_RUN_KEY, "{}")
    n = 0
    for v in cur.values():
        try:
            _refund(v["dev"], v["spend"])
            n += 1
        except Exception:  # noqa: BLE001
            logging.getLogger(__name__).exception("Не вернул попытку оборванной задачи")
    if n:
        logging.getLogger(__name__).warning("Вернул попыток за задачи, оборванные перезапуском: %s", n)
    return n


@app.on_event("startup")
async def _on_start():
    refund_interrupted()


MSK = 3 * 3600   # Москва = UTC+3 без перехода на летнее время


def _msk_midnight(days_back: int = 0) -> float:
    now = time.time() + MSK
    return now - (now % 86400) - days_back * 86400 - MSK


def _spend(dev_id: int, kind: str) -> dict:
    """Списать подбор с аккаунта (usage.try_spend: тариф, дневные потолки, лимит на IP). Отказ — 429 с понятным текстом."""
    # повторный запрос, пока первый ещё готовится, отклоняем ДО списания — иначе дубль съест попытку
    if any(j["dev"] == dev_id and j["status"] == "running" for j in JOBS.values()):
        raise HTTPException(429, "Предыдущий запрос ещё выполняется — подождите минутку.")
    uid = _uid(dev_id)
    spent, why = usage.try_spend(uid, kind, "web", ip=_ip_var.get())
    if not spent:
        raise HTTPException(429, why)
    profile_ctx.set_user(uid)     # список «никогда не использовать» из профиля (задача копирует контекст)
    web_db.log_event(dev_id, "gen")
    web_db.log_event(dev_id, kind)
    return {"id": spent, "kind": kind, "notice": why}


def _refund(dev_id: int, spend: dict):
    """Подбор не получился (сбой ИИ) — возвращаем попытку."""
    web_db.drop_last_event(dev_id, spend["kind"])
    web_db.drop_last_event(dev_id, "gen")
    usage.unlog(spend["id"])


def _human_error(e: Exception) -> str:
    """Свои понятные ошибки показываем как есть, технические (сеть, ответ провайдера ИИ) — общей фразой."""
    msg = str(e).strip()
    tech = (not isinstance(e, (RuntimeError, ValueError)) or not msg or re.search(r"https?:|провайдер|[a-z]{4,}error|\d{3} ", msg, re.I)
            or not re.match(r"[А-ЯЁа-яё«]", msg))
    if tech:
        logging.getLogger(__name__).warning("Задача сайта: %r", e)
        return "Не получилось: ИИ сейчас не ответил. Попробуйте ещё раз через минуту — попытка не списана."
    return msg[:300]


def _start_job(dev_id: int, coro_fn, spend: dict | None = None) -> dict:
    # чистим старые задачи
    for k in [k for k, v in JOBS.items() if time.time() - v["ts"] > 3600]:
        JOBS.pop(k, None)
    if any(j["dev"] == dev_id and j["status"] == "running" for j in JOBS.values()):
        raise HTTPException(429, "Предыдущий запрос ещё выполняется — подождите минутку.")
    job_id = uuid.uuid4().hex
    JOBS[job_id] = {"dev": dev_id, "status": "running", "ts": time.time()}

    _run_mark(job_id, dev_id, spend, True)

    async def runner():
        try:
            # зависший ответ ИИ не держит человека («предыдущий запрос ещё выполняется») до часа: 5 минут — и попытка возвращается
            JOBS[job_id]["result"] = await asyncio.wait_for(coro_fn(), JOB_TIMEOUT)
            JOBS[job_id]["status"] = "done"
        except Exception as e:  # noqa: BLE001
            JOBS[job_id]["status"] = "error"
            JOBS[job_id]["error"] = _human_error(e)
            if spend:
                _refund(dev_id, spend)
        finally:
            _run_mark(job_id, dev_id, spend, False)

    asyncio.create_task(runner())
    return {"job": job_id, "notice": (spend or {}).get("notice", "")}


@app.get("/api/job/{job_id}")
def job(job_id: str, x_device: str | None = Header(default=None)):
    dev_id = _dev(x_device)
    j = JOBS.get(job_id)
    if not j or j["dev"] != dev_id:
        raise HTTPException(404, "Запрос потерялся: сайт обновлялся. Попытка возвращена — попробуйте ещё раз.")
    return {k: v for k, v in j.items() if k in ("status", "result", "error")}


# ---------------- устройства и статистика ----------------

_new_dev_log: dict[str, list[float]] = {}


def _prune(log: dict[str, list[float]], window: float) -> None:
    """Счётчики попыток по IP: удаляем устаревшие, чтобы словарь не рос бесконечно."""
    if len(log) > 1000:
        now = time.time()
        for k in [k for k, v in log.items() if not v or now - v[-1] > window]:
            log.pop(k, None)


_ip_var: contextvars.ContextVar = contextvars.ContextVar("client_ip", default=None)
_rate: dict[str, deque] = {}
API_RATE_PER_MIN = 600     # запросов к /api в минуту с одного IP (за одним IP мобильного оператора — много людей)


def _client_ip(request: Request) -> str:
    return request.headers.get("x-real-ip") or (request.client.host if request.client else "?")


@app.middleware("http")
async def _ip_and_rate(request: Request, call_next):
    ip = _client_ip(request)
    _ip_var.set(ip)
    if request.url.path.startswith("/api/") and not request.url.path.startswith("/api/job/"):   # опрос задачи — не в счёт
        now = time.time()
        q = _rate.setdefault(ip, deque())
        while q and now - q[0] > 60:
            q.popleft()
        if len(q) >= API_RATE_PER_MIN:
            return JSONResponse({"detail": "Слишком много запросов — подождите минутку."}, status_code=429)
        q.append(now)
        if len(_rate) > 5000:
            for key in [k for k, v in _rate.items() if not v or now - v[-1] > 60]:
                _rate.pop(key, None)
    return await call_next(request)


@app.post("/api/device")
def new_device(request: Request):
    ip = _client_ip(request)
    hist = [t for t in _new_dev_log.get(ip, []) if time.time() - t < 3600]
    if len(hist) >= 20:
        raise HTTPException(429, "Слишком много новых устройств с одного адреса")
    hist.append(time.time())
    _new_dev_log[ip] = hist
    _prune(_new_dev_log, 3600)
    token = web_db.create_device()
    try:
        prof = me(x_device=token)      # профиль нового гостя сразу: сайту не нужен ещё один запрос на медленной связи
    except Exception:  # noqa: BLE001
        prof = None
    return {"device": token, "me": prof}


_stat_log: dict[str, deque] = {}
STAT_PER_HOUR = 60     # счётчики статистики (визит, «нажал на закрытое») с одного IP в час: чтобы нельзя было раздуть базу


def _stat_ok(ip: str) -> bool:
    now = time.time()
    q = _stat_log.setdefault(ip, deque())
    while q and now - q[0] > 3600:
        q.popleft()
    if len(q) >= STAT_PER_HOUR:
        return False
    q.append(now)
    if len(_stat_log) > 5000:
        for k in [k for k, v in _stat_log.items() if not v or now - v[-1] > 3600]:
            _stat_log.pop(k, None)
    return True


@app.post("/api/visit")
def visit(request: Request, x_device: str | None = Header(default=None)):
    dev = _dev(x_device)
    if _stat_ok(_client_ip(request)):
        web_db.log_event(dev, "visit")
    return {"ok": True}


@app.get("/api/meta")
def meta():
    return {
        "cuisines": [{"key": k, "label": v} for k, v in CUISINE_BUTTONS.items()],   # порядок и подписи как в боте
        "appliances": [{"key": k, "label": v} for k, v in APPLIANCES.items()],
        "meals": [{"key": k, "label": v} for k, v in MEAL_LABELS.items()],
        "portions": [{"key": k, "label": PORTION_LABELS[k]} for k in PORTION_ORDER],
        "week_days": config.WEEK_MENU_DAYS,
        "limit": config.WEB_DAILY_LIMIT,
        "limits": {"recipe": config.WEB_LIMIT_RECIPE, "daymenu": config.WEB_LIMIT_DAYMENU, "week": config.WEB_LIMIT_WEEK},
        "paywall": plans.paywall(),
        "bot": config.BOT_USERNAME,
        "ad_slots": _ad_slots(),     # где есть баннеры: без них сайт не делает лишний запрос на каждом экране
    }


def _ad_slots() -> list[str]:
    try:
        with web_db.db() as c:
            return [r[0] for r in c.execute("SELECT DISTINCT slot FROM ads WHERE active=1").fetchall()]
    except Exception:  # noqa: BLE001
        return []


# ---------------- генерация ----------------

@app.post("/api/recipe")
async def api_recipe(p: Params, x_device: str | None = Header(default=None)):
    dev_id = _dev(x_device)
    data = p.to_data()
    sp = _spend(dev_id, "recipe")

    async def work():
        hit = book.find(_uid(dev_id), data)
        bid = None
        if hit:
            text, terms, bid = hit["text"], hit["terms"], hit["id"]
        else:
            gdata = {**data, "avoid_titles": book.recent_titles(_uid(dev_id))}
            query, results = await search_recipes(gdata)
            text = await generate_recipe(gdata, query, format_results_for_prompt(results))
            if text.startswith("😔"):
                raise RuntimeError("ИИ сейчас недоступен, попробуйте позже")
            text, terms = extract_shopping_terms(text)
            if not text.strip():
                raise RuntimeError("Не получилось составить рецепт под эти параметры")
            bid = book.add(data, extract_dish_title(text) or "Рецепт", text, terms)       # новый рецепт пополняет книгу
            if bid:
                book.mark_seen(_uid(dev_id), bid)
        return {"title": extract_dish_title(text) or "Рецепт", "text": text, "card": f"/api/bookimg/{bid}.png" if bid else None,
                "shopping": _mark_home(dev_id, with_amounts(links_for(terms), amounts_from_recipe_text(text), text))}

    return _start_job(dev_id, work, sp)


# ---------------- книга рецептов ----------------

BOOK_PAGE = 8


@app.get("/api/book")
def api_book(meal: str = "", tag: str = "", q: str = "", max_min: int = 0, max_kcal: int = 0, appliance: str = "", servings: int = 0,
             main: str = "", page: int = 0, x_device: str | None = Header(default=None)):
    """Листать общую книгу рецептов: разделы, хештеги, слово, время, калории, техника, порции, основной ингредиент. Без лимитов (ИИ не вызывается)."""
    dev_id = _dev(x_device)
    page = max(0, min(page, 500))
    if q and not page:
        usage.note_words("book", q[:40])
    rows, total = book.search(meal=meal or None, tag=tag[:30] or None, q=q[:40] or None, max_min=max_min if 0 < max_min <= 600 else None,
                              max_kcal=max_kcal if 0 < max_kcal <= 5000 else None, appliance=appliance or None,
                              servings=servings if 1 <= servings <= 6 else None, main=main or None, limit=BOOK_PAGE, offset=page * BOOK_PAGE)
    counts = book.counts_by_meal()
    rating = book.votes([r["id"] for r in rows], _uid(dev_id))
    return {"items": [{"id": r["id"], "title": r["title"], "text": r["text"], "tags": r["tags"], "kcal": r["kcal"], "minutes": r["minutes"],
                       "meal": r["meal"], "servings": r["servings"], "card": f"/api/bookimg/{r['id']}.png", "rating": rating[r["id"]]} for r in rows],
            "total": total, "pages": max(1, -(-total // BOOK_PAGE)), "page": page,
            "meta": {"total": book.total(), "today": book.added_today(), "meals": [{"key": m, "title": book.MEAL_TITLES[m], "count": counts.get(m, 0)} for m in book.MEALS],
                     "tags": [[t, n] for t, n in book.top_tags(12)], "mains": list(book.MAINS)}}


class VoteIn(BaseModel):
    v: int


@app.post("/api/book/{book_id}/vote")
def api_book_vote(book_id: int, body: VoteIn, x_device: str | None = Header(default=None)):
    """Оценка рецепта. Только после входа: иначе рейтинг легко накрутить новыми устройствами."""
    uid = _need_account(_dev(x_device))
    if not book.get(book_id):
        raise HTTPException(404, "Рецепт не найден")
    try:
        return book.vote(book_id, uid, body.v)
    except ValueError as e:
        raise HTTPException(400, str(e))


@functools.lru_cache(maxsize=300)
def _book_card(book_id: int) -> bytes | None:
    import cards
    r = book.get(book_id)
    return cards.make_card(r["title"], r["text"]) if r else None


@app.get("/api/bookimg/{book_id}.png")
def api_bookimg(book_id: int):
    """Карточка рецепта из книги (рисуется на лету, кэшируется)."""
    png = _book_card(book_id) if 0 < book_id < 10**9 else None
    if not png:
        raise HTTPException(404, "Рецепта нет")
    return Response(content=png, media_type="image/png", headers={"Cache-Control": "public, max-age=86400"})


@app.post("/api/daymenu")
async def api_daymenu(p: Params, x_device: str | None = Header(default=None)):
    dev_id = _dev(x_device)
    data, meals = p.to_data(), p.meal_keys()
    sp = _spend(dev_id, "daymenu")
    cid = _cid(dev_id)

    async def work():
        summary = await day_menu.generate_day_menu(cid, meals, data)
        shopping = with_amounts(parse_shopping(summary.get("shopping_message", "")), day_menu.get_shopping_amounts(cid))
        web_db.kv_set(f"dayshop:{cid}", json.dumps(shopping, ensure_ascii=False))
        return {"ok": True}

    return _start_job(dev_id, work, sp)


@app.post("/api/week")
async def api_week(p: Params, x_device: str | None = Header(default=None)):
    dev_id = _dev(x_device)
    data, meals = p.to_data(), p.meal_keys()
    sp = _spend(dev_id, "week")
    cid = _cid(dev_id)

    async def work():
        _, shopping_md = await week_menu.start_week_plan(cid, meals, config.WEEK_MENU_DAYS, data)
        return {"ok": True}

    return _start_job(dev_id, work, sp)


@app.post("/api/week/cart")
async def api_week_cart(x_device: str | None = Header(default=None)):
    """Корзина плана с ценами во ВкусВилле — только по запросу, после выбора магазина (бывает до ~40 с)."""
    dev_id = _dev(x_device)
    cid = _cid(dev_id)
    info = week_menu.get_basket_info(cid)
    if not info:
        raise HTTPException(404, "Плана нет")
    if not plans.has_feature(_uid(dev_id), "cart"):
        raise HTTPException(402, "Корзина с ценами открывается за поддержку проекта 💛")
    if web_db.count_today(dev_id, "cart") >= 30:
        raise HTTPException(429, "Слишком много запросов корзины — попробуйте завтра.")
    web_db.log_event(dev_id, "cart")
    priced = await build_priced_basket(info["inventory_initial"])
    if not priced:
        return {"text": "", "link": ""}
    m = re.search(r"\]\((https?://[^)]+)\)", priced)
    text = re.sub(r"\[([^\]]+)\]\([^)]+\)", "", priced)
    text = re.sub(r"[*_`]", "", text)
    text = "\n".join(ln for ln in text.splitlines() if "Открыть корзину" not in ln)
    return {"text": text.strip(), "link": m.group(1) if m else ""}


@app.post("/api/week/cook")
async def api_week_cook(x_device: str | None = Header(default=None)):
    dev_id = _dev(x_device)
    cid = _cid(dev_id)
    index = week_menu.current_day_first_index(cid)
    if index is None:
        raise HTTPException(400, "План завершён или не найден")
    sp = _spend(dev_id, "weekday")

    async def work():
        slot = await week_menu.ensure_slot(cid, index)
        if not slot.get("just_generated"):
            _refund(dev_id, sp)     # день уже был готов (собран в боте или вторым нажатием) — попытку не берём
        if slot.get("just_generated"):
            day = slot["day_number"]
            web_db.kv_set(f"weekshop:{cid}:{day}",
                          json.dumps(parse_shopping(slot.get("shopping_message", "")), ensure_ascii=False))
        return {"ok": True}

    return _start_job(dev_id, work, sp)


# ---------------- чтение меню ----------------

def _meal_out(key: str, meal: dict) -> dict:
    return {"key": key, "label": MEAL_LABELS.get(key, key), "title": meal.get("title", ""), "text": meal.get("text", "")}


@app.get("/api/overview")
def overview(x_device: str | None = Header(default=None)):
    dev_id = _dev(x_device)
    cid = _cid(dev_id)
    return {"has_day": day_menu.has_menu(cid), "has_week": week_menu.has_plan(cid),
            "favorites": len(fav_mod.get_favorites(_uid(dev_id)))}


@app.get("/api/day")
def day(x_device: str | None = Header(default=None)):
    cid = _cid(_dev(x_device))
    entry = day_menu._load_menu(cid)
    if not entry:
        raise HTTPException(404, "Меню на день ещё не собрано.")
    shop = web_db.kv_get(f"dayshop:{cid}")
    return {"meals": [_meal_out(k, entry["meals"][k]) for k in entry["order"]],
            "shopping": _mark_home(_dev(x_device), json.loads(shop) if shop else [])}


@app.get("/api/week")
def week(x_device: str | None = Header(default=None)):
    dev_id = _dev(x_device)
    cid = _cid(dev_id)
    state = week_menu._load(cid)
    if not state:
        raise HTTPException(404, "План питания ещё не собран.")
    n = len(state["meal_keys"])
    days = []
    for d in range(1, state["days_total"] + 1):
        entry = state["days"].get(str(d))
        first = (d - 1) * n
        meals = []
        if entry:
            for j, key in enumerate(state["meal_keys"]):
                m = _meal_out(key, entry["meals"][key])
                m["index"], m["done"] = first + j, first + j < state["progress_index"]
                meals.append(m)
        extra = web_db.kv_get(f"weekshop:{cid}:{d}")
        days.append({"day": d, "generated": bool(entry), "is_next": d == state["current_day"], "meals": meals,
                     "done_count": max(0, min(n, state["progress_index"] - first)), "total": n,
                     "extra_shopping": _mark_home(dev_id, json.loads(extra) if extra else [])})
    info = week_menu.get_basket_info(cid)
    items = [{"name": k, "amount": _fmt_amount(k, v),
              "links": [{"store": short_name(s), "url": search_url(s, k)} for s in DEFAULT_STORES]}
             for k, v in info["inventory_initial"].items()]
    _mark_home(dev_id, items)
    priced = re.sub(r"[*_`]|\[([^\]]+)\]\(([^)]+)\)", lambda m: m.group(1) or "", info["priced"] or "")
    return {"days": days, "basket": {"items": items, "priced_text": priced, "advice": info["basket_text"]},
            "remaining": {k: v for k, v in state["inventory"].items() if v > 0}}


@app.post("/api/week/done/{index}")
def week_done(index: int, x_device: str | None = Header(default=None)):
    week_menu.mark_done(_cid(_dev(x_device)), index)
    return {"ok": True}


# ---------------- избранное (сохранение страниц на устройство/сервер без регистрации) ----------------

class FavIn(BaseModel):
    title: str = Field(max_length=200)
    text: str = Field(max_length=20000)
    cuisine: str = ""


@app.get("/api/favorites")
def favorites(x_device: str | None = Header(default=None)):
    cid = _uid(_dev(x_device))
    return {"items": fav_mod.get_favorites(cid)}


@app.post("/api/favorites")
def favorites_add(f: FavIn, x_device: str | None = Header(default=None)):
    cid = _uid(_dev(x_device))
    if len(fav_mod.get_favorites(cid)) >= 200:
        raise HTTPException(400, "Слишком много сохранённых рецептов (лимит 200)")
    usage.event("fav_save", cid)
    return {"id": fav_mod.add_favorite(cid, f.title, f.text, f.cuisine)}


@app.get("/api/shelf/cook")
def api_shelf_cook(x_device: str | None = Header(default=None)):
    """«Что приготовить из полки»: рецепты книги по продуктам с полки (без ИИ), в том же виде, что книга."""
    dev_id = _dev(x_device)
    uid = _uid(dev_id)
    if not plans.shelf_on(uid):
        raise HTTPException(403, "Полка открывается за поддержку проекта")
    rows = book.from_shelf([s["item"] for s in accounts.shelf_list(uid)])
    rating = book.votes([r["id"] for r in rows], uid)
    usage.event("shelf_cook", uid)
    return {"items": [{"id": r["id"], "title": r["title"], "text": r["text"], "tags": r["tags"], "kcal": r["kcal"], "minutes": r["minutes"],
                       "meal": r["meal"], "servings": r["servings"], "card": f"/api/bookimg/{r['id']}.png", "rating": rating[r["id"]],
                       "have": r["have"], "need": r["need"], "total": r["total"]} for r in rows]}


class MyListIn(BaseModel):
    text: str = Field(min_length=1, max_length=3000)
    title: str = Field("", max_length=80)


class MyListUpdate(BaseModel):
    title: str = Field("", max_length=100)
    text: str = Field(min_length=1, max_length=5000)


def _with_owner(rec: dict) -> dict:
    """Добавляет ссылку с подписью владельца: на /l/<id> тогда есть кнопка «В избранное»."""
    rec = dict(rec)
    rec["url_owner"] = shoplists.owner_url(rec.get("id", ""))
    return rec


@app.post("/api/mylist")
def api_mylist(body: MyListIn, x_device: str | None = Header(default=None)):
    """Свой список покупок (не из рецепта) с галочками и ссылкой. Подписка."""
    uid = _uid(_dev(x_device))
    if not plans.has_feature(uid, "mylist"):
        raise HTTPException(403, "Свой список покупок открывается за поддержку проекта")
    try:
        res = shoplists.from_text(uid, body.text, body.title)
    except ValueError as e:
        raise HTTPException(400, str(e))
    usage.event("mylist", uid)
    return _with_owner(res)


@app.get("/api/mylist/last")
def api_mylist_last(x_device: str | None = Header(default=None)):
    """Последний список аккаунта — кнопка «📋 Последний список» над «Создать список»."""
    uid = _uid(_dev(x_device))
    if not plans.has_feature(uid, "mylist"):
        raise HTTPException(403, "Свой список покупок открывается за поддержку проекта")
    rec = shoplists.last(uid)
    return _with_owner(rec) if rec else {}


@app.get("/api/mylist/saved")
def api_mylist_saved(x_device: str | None = Header(default=None)):
    """Избранные списки (с названием) — кнопка «⭐ Избранное» над «Создать список»."""
    uid = _uid(_dev(x_device))
    if not plans.has_feature(uid, "mylist"):
        raise HTTPException(403, "Свой список покупок открывается за поддержку проекта")
    return [_with_owner(x) for x in shoplists.saved(uid)]


@app.get("/api/mylist/{list_id}")
def api_mylist_get(list_id: str, x_device: str | None = Header(default=None)):
    """Один список для правки. Отдаём только владельцу."""
    uid = _uid(_dev(x_device))
    if not plans.has_feature(uid, "mylist"):
        raise HTTPException(403, "Свой список покупок открывается за поддержку проекта")
    rec = shoplists.get_one(list_id, uid)
    if not rec:
        raise HTTPException(404, "Список не найден")
    return rec


@app.put("/api/mylist/{list_id}")
def api_mylist_update(list_id: str, data: MyListUpdate, x_device: str | None = Header(default=None)):
    """Название и продукты. Галочки сбрасываются."""
    uid = _uid(_dev(x_device))
    if not plans.has_feature(uid, "mylist"):
        raise HTTPException(403, "Свой список покупок открывается за поддержку проекта")
    try:
        ok = shoplists.update(list_id, uid, data.title, shoplists.parse_manual(data.text))
    except ValueError as e:
        raise HTTPException(400, str(e))
    if not ok:
        raise HTTPException(403, "Только владелец может изменять список")
    return shoplists.get_one(list_id, uid) or {"id": list_id}


@app.delete("/api/mylist/{list_id}")
def api_mylist_delete(list_id: str, x_device: str | None = Header(default=None)):
    """Удалить список. Только владелец."""
    uid = _uid(_dev(x_device))
    if not plans.has_feature(uid, "mylist"):
        raise HTTPException(403, "Свой список покупок открывается за поддержку проекта")
    if not shoplists.delete(list_id, uid):
        raise HTTPException(403, "Только владелец может удалять список")
    return {"ok": True}


@app.post("/api/mylist/{list_id}/save")
def api_mylist_toggle_save(list_id: str, k: str = "", x_device: str | None = Header(default=None)):
    """Переключить «избранное». Из приложения — по устройству, со страницы /l/<id> — по подписи:
    при обычном переходе по ссылке заголовок X-Device не отправляется."""
    if shoplists.is_owner_token(list_id, k):
        result = shoplists.toggle_saved(list_id)
    else:
        uid = _uid(_dev(x_device))
        if not plans.has_feature(uid, "mylist"):
            raise HTTPException(403, "Свой список покупок открывается за поддержку проекта")
        result = shoplists.toggle_saved(list_id, uid)
    if result is None:
        raise HTTPException(403, "Только владелец")
    return {"saved": result}


class TailorIn(BaseModel):
    book_id: int
    wishes: str = Field("", max_length=300)


@app.post("/api/tailor")
async def api_tailor(body: TailorIn, x_device: str | None = Header(default=None)):
    """«🎯 Под меня»: рецепт из книги под исключения, цель и пожелания. Подписка; попытка — как замена продуктов."""
    import tailor
    dev_id = _dev(x_device)
    uid = _uid(dev_id)
    if not plans.has_feature(uid, tailor.FEATURE):
        raise HTTPException(403, "«Под меня» открывается за поддержку проекта")
    r = book.get(body.book_id)
    if not r:
        raise HTTPException(404, "Рецепт не найден")
    if not tailor.summary(uid) and not body.wishes.strip():
        raise HTTPException(400, "Напишите, что изменить: например «без лука, поменьше калорий»")
    sp = _spend(dev_id, "missing")

    async def work():
        text, terms = await tailor.tailor_recipe(uid, r["text"], body.wishes)
        usage.event("tailor", uid)
        return {"title": extract_dish_title(text) or r["title"], "text": text,
                "shopping": _mark_home(dev_id, with_amounts(links_for(terms), amounts_from_recipe_text(text), text))}

    return _start_job(dev_id, work, sp)


@app.get("/api/tailor/info")
def api_tailor_info(x_device: str | None = Header(default=None)):
    import tailor
    uid = _uid(_dev(x_device))
    return {"on": plans.has_feature(uid, tailor.FEATURE), "known": tailor.summary(uid)}


class RecipeCartIn(BaseModel):
    title: str = Field("", max_length=200)
    text: str = Field("", max_length=20000)
    ids: list[str] | None = Field(None, max_length=60)


@app.get("/api/combo")
def combo_get(x_device: str | None = Header(default=None)):
    """Общий список покупок, который копится по ходу (один на бота и сайт): какие рецепты отмечены."""
    return {"ids": shoplists.combo_get(_uid(_dev(x_device)))["ids"]}


@app.post("/api/combo")
def combo_post(body: RecipeCartIn, x_device: str | None = Header(default=None)):
    """С текстом — рецепт в «Любимые» и в список; с ids — отмеченные галочки (пустой список — очистить)."""
    uid = _uid(_dev(x_device))
    if body.ids is not None:
        s = shoplists.combo_get(uid)
        s["ids"] = [i for i in body.ids if isinstance(i, str)]
        shoplists.combo_save(uid, s)
        return {"ids": shoplists.combo_get(uid)["ids"]}
    if len(body.text) < 20:
        raise HTTPException(400, "Нет рецепта")
    try:
        _, n = shoplists.combo_add(uid, body.title or extract_dish_title(body.text) or "Рецепт", body.text)
    except ValueError as e:
        raise HTTPException(400, str(e))
    usage.event("combo_add", uid)
    return {"n": n}


@app.delete("/api/favorites/{fav_id}")
def favorites_delete(fav_id: str, x_device: str | None = Header(default=None)):
    return {"ok": fav_mod.remove_favorite(_uid(_dev(x_device)), fav_id)}


# ---------------- личный кабинет: вход через Telegram, полка ----------------

_link_log: dict[int, list[float]] = {}


@app.get("/api/me")
def me(x_device: str | None = Header(default=None)):
    dev_id = _dev(x_device)
    tg = accounts.tg_of_device(dev_id)
    uid = _uid(dev_id)
    memory = bool(tg) and plans.has_feature(uid, "memory")
    shelf_on = bool(tg) and plans.shelf_on(uid)
    left = {k: list(v) for k in plans.KINDS if (v := usage.left(uid, k))}
    feat = {f: plans.has_feature(uid, f) for f in ("memory", "pdf", "cart", "noads", "tailor", "mylist")}
    feat["kbju"] = plans.kbju_on(uid)
    out = {"linked": bool(tg), "plan": plans.plan_of(uid), "status": plans.status_text(uid), "left": left,
           "voice_on": bool(plans.feature_on(uid, "voice") and not plans.is_anon(uid)),
           "paywall": plans.paywall_for(uid), "memory": memory, "shelf_on": shelf_on, "bot": config.BOT_USERNAME, "feat": feat, "via": ("vk" if tg and tg >= accounts.VK_OFFSET else "tg" if tg else ""),
           "hint": plans.next_step(uid), "preview": plans.is_preview(uid), "stores": _stores_json(uid), "both_linked": bool(tg) and accounts.has_vk_merged(tg), "diary_on": plans.diary_on(uid), "shelf_photo": plans.feature_on(uid, "photo_shelf") and plans.shelf_on(uid), "seller": payinfo.seller(), "photo_on": plans.feature_on(uid, "photo_recipe"),
           "vk_app": (config.VK_CLIENT_ID if config.VK_LOGIN else ""),
           "pay_rub": bool(tg) and payanyway.allowed_for(uid),
           "pay_offers": ([{"key": o["key"], "title": o["title"], "rub": o["rub"], "days": o["days"]} for o in plans.pay_offers_for(uid)]
                          if bool(tg) and payanyway.allowed_for(uid) else []),
           "vk_redirect": (config.WEB_APP_URL or "https://menu.ymayaka.ru").rstrip("/") + "/api/vk/callback", "name": plans.PREMIUM_NAME,
           "trial": plans.trial_available(uid), "trial_days": int(plans.cfg("TRIAL_DAYS") or 0),
           "offers": [{"key": o["key"], "days": o["days"], "rub": o["rub"]} for o in plans.offers()],
           "stage_note": plans.stage_label(),
           "favorites": len(fav_mod.get_favorites(uid))}
    if tg:
        out["consent"] = accounts.consent_get(uid)
        if out["consent"]:
            g = accounts.goals_get(uid)
            out["feats"] = g["feats"]
            out["goal_text"] = accounts.goal_text(uid) if "macro" in g["feats"] else ""
            out["never"] = g["never"] if "never" in g["feats"] and plans.has_feature(uid, "memory") else ""
    if shelf_on:
        out["shelf"] = [x["item"] for x in accounts.shelf_list(uid)]
    return out


@app.post("/api/link/start")
def link_start(x_device: str | None = Header(default=None)):
    """«Войти через Telegram»: одноразовый код → ссылка t.me/бот?start=link_<код>; сайт ждёт подтверждения."""
    dev_id = _dev(x_device)
    hist = [t for t in _link_log.get(dev_id, []) if time.time() - t < 3600]
    if len(hist) >= 10:
        raise HTTPException(429, "Слишком много попыток входа — попробуйте через час.")
    _link_log[dev_id] = hist + [time.time()]
    _prune(_link_log, 3600)
    code = accounts.new_link_code(dev_id)
    return {"code": code, "url": f"https://t.me/{config.BOT_USERNAME}?start=link_{code}"}


@app.get("/api/link/status")
def link_status(code: str = "", x_device: str | None = Header(default=None)):
    return {"linked": accounts.link_code_status(code[:64], _dev(x_device))}


class CodeIn(BaseModel):
    code: str = Field(max_length=64)


@app.post("/api/link/claim")
def link_claim(body: CodeIn, x_device: str | None = Header(default=None)):
    """Сайт открыт по одноразовой ссылке из бота (?login=<код>)."""
    try:
        tg = accounts.claim_login_code(body.code, _dev(x_device))
    except accounts.OtherAccount:
        raise HTTPException(409, "На этом устройстве уже выполнен вход в другой аккаунт. Если хотите сменить аккаунт, "
                                 "выйдите в Настройках и откройте ссылку из бота ещё раз.")
    if tg:
        usage.event("site_link", tg)
    if not tg:
        raise HTTPException(400, "Ссылка для входа устарела или уже использована — возьмите новую в боте (Настройки → Без VPN).")
    return {"ok": True}


def _stores_json(uid) -> list[dict]:
    on = store_prefs.get_enabled(uid)
    return [{"key": k, "name": short_name(k), "on": k in on} for k in DEFAULT_STORES]


class StoreIn(BaseModel):
    key: str = Field(min_length=1, max_length=20)


@app.post("/api/stores")
def stores_toggle(body: StoreIn, x_device: str | None = Header(default=None)):
    """Какие магазины показывать в списках покупок. Хотя бы один всегда остаётся."""
    uid = _need_account(_dev(x_device))
    if body.key not in DEFAULT_STORES:
        raise HTTPException(400, "Такого магазина нет")
    store_prefs.toggle(uid, body.key)
    return {"stores": _stores_json(uid)}


class VkIn(BaseModel):
    access_token: str = Field(min_length=10, max_length=4096)


VK_START_TTL = 600


def _vk_redirect() -> str:
    return (config.WEB_APP_URL or "https://menu.ymayaka.ru").rstrip("/") + "/api/vk/callback"


def _vk_link(dev_id: int, access_token: str) -> None:
    """Сервер спрашивает у ВК, чей это токен, и привязывает устройство. Номер из браузера не принимаем: верим только ответу ВК."""
    hist = [t for t in _link_log.get(dev_id, []) if time.time() - t < 3600]
    if len(hist) >= 10:
        raise HTTPException(429, "Слишком много попыток входа — попробуйте через час.")
    _link_log[dev_id] = hist + [time.time()]
    _prune(_link_log, 3600)
    try:
        resp = httpx.post(config.VK_ID_API_URL.rstrip("/") + "/oauth2/user_info",
                          data={"client_id": config.VK_CLIENT_ID, "access_token": access_token}, timeout=10)
        data = resp.json()
    except (httpx.HTTPError, ValueError):
        raise HTTPException(502, "ВКонтакте не ответил — попробуйте ещё раз")
    user = data.get("user") if isinstance(data, dict) else None
    vk_id = str((user or {}).get("user_id") or "")
    if not vk_id.isdigit() or not 0 < int(vk_id) < 10**11:
        raise HTTPException(400, "ВКонтакте не подтвердил вход — попробуйте ещё раз")
    try:
        accounts.link_device_vk(dev_id, int(vk_id))
    except ValueError as e:
        raise HTTPException(409, str(e))
    usage.event("site_link_vk", accounts.VK_OFFSET + int(vk_id))


@app.post("/api/vk/login")
def vk_login(body: VkIn, x_device: str | None = Header(default=None)):
    """Вход токеном из браузера: нужен только старым вкладкам, новые идут через /api/vk/start."""
    if not config.VK_LOGIN:
        raise HTTPException(404, "Вход через ВКонтакте выключен")
    _vk_link(_dev(x_device), body.access_token)
    return {"ok": True}


@app.post("/api/vk/start")
def vk_start(x_device: str | None = Header(default=None)):
    """Начало входа: ссылка на страницу ВК. Всё хранится на сервере, поэтому вход работает и через приложение ВК на телефоне."""
    if not config.VK_LOGIN:
        raise HTTPException(404, "Вход через ВКонтакте выключен")
    dev_id = _dev(x_device)
    if not _stat_ok(f"vk{dev_id}"):
        raise HTTPException(429, "Слишком много попыток входа — попробуйте через час.")
    state, verifier = secrets.token_urlsafe(32), secrets.token_urlsafe(48)
    challenge = base64.urlsafe_b64encode(hashlib.sha256(verifier.encode()).digest()).rstrip(b"=").decode()
    url = config.VK_ID_API_URL.rstrip("/") + "/authorize?" + urlencode({
        "response_type": "code", "client_id": config.VK_CLIENT_ID, "scope": "vkid.personal_info", "redirect_uri": _vk_redirect(),
        "state": state, "code_challenge": challenge, "code_challenge_method": "s256", "prompt": "login"})
    accounts.sess_set(f"vkst:{state}", {"dev": dev_id, "v": verifier, "ts": time.time(), "url": url})
    resp = JSONResponse({"url": url, "go": "/api/vk/go?" + urlencode({"state": state}), "state": state})
    resp.set_cookie("vk_st", state, max_age=VK_START_TTL, httponly=True, secure=True, samesite="lax", path="/api/vk")
    return resp


def _vk_page(title: str, text: str, form: str = "") -> HTMLResponse:
    return HTMLResponse(f"<!doctype html><meta charset=utf-8><meta name=viewport content='width=device-width,initial-scale=1'><meta name=robots content=noindex>"
                        f"<title>{escape(title)}</title><body style='font-family:system-ui,sans-serif;max-width:480px;margin:40px auto;padding:0 16px'>"
                        f"<h1 style='font-size:22px'>{escape(title)}</h1><p>{escape(text)}</p>{form}<p><a href='/'>На главную</a></p></body>",
                        headers={"Cache-Control": "no-store"})


def _vk_pending(state: str) -> dict | None:
    p = accounts.sess_get(f"vkst:{state}") if state else None
    return p if p and not p.get("done") and time.time() - p.get("ts", 0) <= VK_START_TTL else None


@app.get("/api/vk/go")
def vk_go(request: Request, state: str = ""):
    """Переход на страницу ВК через свой домен.

    Кнопка на сайте — обычная same-origin ссылка `/api/vk/go?state=…`: Android/Opera
    не перехватывают её как внешнюю ссылку и не уводят в маркет. Сам переход на ВК
    делает сервер после проверки state и cookie vk_st, которую поставил этот же браузер.
    """
    if not config.VK_LOGIN:
        raise HTTPException(404, "Вход через ВКонтакте выключен")
    p = _vk_pending(state)
    if not p or not p.get("url"):
        raise HTTPException(400, "Ссылка устарела — начните вход ещё раз")
    if not hmac.compare_digest(request.cookies.get("vk_st", "").encode(), state.encode()):
        raise HTTPException(400, "Ссылка устарела — начните вход ещё раз")
    resp = RedirectResponse(p["url"], status_code=302)
    resp.headers["Cache-Control"] = "no-store"
    return resp


def _vk_finish(state: str, p: dict, code: str, device_id: str) -> None:
    """Код один раз меняем на токен (с проверочным значением, которое знает только сервер) и привязываем устройство."""
    accounts.sess_set(f"vkst:{state}", {"dev": p["dev"], "done": True, "linked": False, "ts": p["ts"]})      # повтор этого кода невозможен
    try:
        resp = httpx.post(config.VK_ID_API_URL.rstrip("/") + "/oauth2/auth", data={
            "grant_type": "authorization_code", "code": code, "code_verifier": p["v"], "client_id": config.VK_CLIENT_ID,
            "device_id": device_id, "redirect_uri": _vk_redirect(), "state": state}, timeout=10)
        data = resp.json()
    except (httpx.HTTPError, ValueError):
        raise HTTPException(502, "ВКонтакте не ответил — попробуйте ещё раз")
    token = data.get("access_token") if isinstance(data, dict) else None
    if not token or data.get("state") not in (None, state):
        raise HTTPException(400, "ВКонтакте не подтвердил вход — попробуйте ещё раз")
    _vk_link(p["dev"], str(token))
    accounts.sess_set(f"vkst:{state}", {"dev": p["dev"], "done": True, "linked": True, "ts": p["ts"]})


@app.get("/api/vk/callback", response_class=HTMLResponse)
def vk_callback(request: Request, code: str = "", state: str = "", device_id: str = "", payload: str = "", error: str = ""):
    """Адрес возврата из VK ID. Тот же браузер: сразу вход. Другой (приложение ВК открыло своё окно): только после подтверждения человеком,
    иначе чужая присланная ссылка могла бы привязать ваш ВК к чужому устройству."""
    if payload:
        try:
            pl = json.loads(payload)
            code, state, device_id = str(pl.get("code") or code), str(pl.get("state") or state), str(pl.get("device_id") or device_id)
        except (ValueError, AttributeError):
            pass
    if error:
        return _vk_page("Вход не выполнен", "ВКонтакте не разрешил вход. Попробуйте ещё раз с сайта.")
    if not code and not state:
        return _vk_page("Вход", "Можно закрыть это окно и вернуться на сайт.")
    p = _vk_pending(state)
    if not p or not code or not device_id:
        return _vk_page("Ссылка устарела", "Начните вход ещё раз на сайте.")
    if not hmac.compare_digest(request.cookies.get("vk_st", "").encode(), state.encode()):
        # подтвердить может только этот браузер: одноразовый токен в форме и в cookie (state знает и тот, кто начал вход, — аудит 15.11.2026)
        ct = secrets.token_urlsafe(24)
        accounts.sess_set(f"vkst:{state}", {**p, "code": code, "device": device_id, "ct": ct})
        page = _vk_page("Подтвердите вход", "Нажимайте, только если вы сами сейчас начали вход на сайте Кухонного помощника. Если ссылку прислал кто-то другой, закройте эту страницу.",
                        f"<form method=post action='/api/vk/confirm'><input type=hidden name=state value='{escape(state, quote=True)}'>"
                        f"<input type=hidden name=ct value='{escape(ct, quote=True)}'>"
                        "<button style='font-size:18px;padding:12px 24px;border-radius:12px;border:0;background:#2f6b4f;color:#fff'>Да, это я, войти</button></form>")
        page.set_cookie("vk_ct", ct, max_age=VK_START_TTL, httponly=True, secure=True, samesite="lax", path="/api/vk")
        return page
    try:
        _vk_finish(state, p, code, device_id)
    except HTTPException as e:
        return _vk_page("Вход не выполнен", str(e.detail))
    return RedirectResponse("/?vk=ok", status_code=303)


@app.post("/api/vk/confirm", response_class=HTMLResponse)
def vk_confirm(request: Request, state: str = FForm(""), ct: str = FForm("")):
    p = _vk_pending(state)
    if not p or not p.get("code"):
        return _vk_page("Ссылка устарела", "Начните вход ещё раз на сайте.")
    want = str(p.get("ct") or "")
    if not want or not hmac.compare_digest(ct.encode(), want.encode()) or not hmac.compare_digest(request.cookies.get("vk_ct", "").encode(), want.encode()):
        return _vk_page("Вход не выполнен", "Подтвердить вход можно только на той странице, которая открылась после «Разрешить» во ВКонтакте. Начните вход ещё раз на сайте.")
    try:
        _vk_finish(state, p, p["code"], p["device"])
    except HTTPException as e:
        return _vk_page("Вход не выполнен", str(e.detail))
    return _vk_page("Вход выполнен", "Вернитесь в браузер, где вы открывали сайт: профиль откроется сам. Эту страницу можно закрыть.")


@app.get("/api/vk/status")
def vk_status(state: str = "", x_device: str | None = Header(default=None)):
    """Вкладка ждёт, пока вход завершится в другом окне. Узнать статус может только устройство, начавшее вход."""
    p = accounts.sess_get(f"vkst:{state}") if state else None
    return {"linked": bool(p and p.get("dev") == _dev(x_device) and p.get("linked"))}


class PayIn(BaseModel):
    plan: str = Field(min_length=1, max_length=30)


@app.post("/api/pay/create")
def pay_create(body: PayIn, x_device: str | None = Header(default=None)):
    """«Оплатить картой или СБП»: создаём заказ, возвращаем адрес страницы, которая отправит подписанную форму в PayAnyWay."""
    dev_id = _dev(x_device)
    if not accounts.tg_of_device(dev_id):
        raise HTTPException(403, "Сначала войдите в профиль (через ВКонтакте или Telegram)")
    uid = _uid(dev_id)
    if not payanyway.allowed_for(uid):
        raise HTTPException(403, "Оплата пока недоступна")
    try:
        order = payanyway.create_order(uid, body.plan)
    except ValueError as e:
        raise HTTPException(400, str(e))
    usage.event("pay_start", uid)
    return {"url": (config.WEB_APP_URL or "https://menu.ymayaka.ru").rstrip("/") + "/pay/" + order["id"]}


@app.get("/pay/{oid}", response_class=HTMLResponse)
def pay_page(oid: str):
    order = payanyway.get_order(oid) if payanyway.enabled() else None
    if not order or order["status"] != "new" or time.time() - order["ts"] > payanyway.ORDER_TTL:
        raise HTTPException(404, "Заказ не найден или уже оплачен")
    return HTMLResponse(payanyway.pay_page(order), headers={"Cache-Control": "no-store"})


@app.api_route("/api/pay/payanyway", methods=["GET", "POST"])
async def pay_notify(request: Request):
    """Pay URL: уведомление PayAnyWay об оплате. Ответ SUCCESS (текстом) только после проверки подписи, суммы и заказа."""
    params = dict(request.query_params)
    if request.method == "POST":
        try:
            params.update({k: str(v) for k, v in (await request.form()).items()})
        except Exception:  # noqa: BLE001
            return Response("FAIL", media_type="text/plain; charset=utf-8")
    text, info = payanyway.handle_notification(params)
    if info and info["new"]:
        usage.event("payment_pw", info["uid"])
        await asyncio.to_thread(payanyway.notify_paid, info)
    if text == "SUCCESS":
        return Response(payanyway.success_response(params, info), media_type="application/xml; charset=utf-8")
    return Response(text, media_type="text/plain; charset=utf-8")


@app.post("/api/unlink")
def unlink(x_device: str | None = Header(default=None)):
    accounts.unlink_device(_dev(x_device))
    return {"ok": True}


def _need_memory(dev_id: int) -> str:
    uid = _uid(dev_id)
    if plans.is_anon(uid):
        raise HTTPException(403, "Сначала войдите в профиль")
    if not plans.has_feature(uid, "memory"):
        raise HTTPException(402, "Эта функция открывается за поддержку проекта 💛")
    return uid


class ProfileIn(BaseModel):
    feats: list[str] | None = None
    never: str | None = Field(None, max_length=300)
    kcal: int | float | str | None = None
    protein: int | float | str | None = None
    fat: int | float | str | None = None
    carb: int | float | str | None = None
    weight_goal: int | float | str | None = None


class WeightIn(BaseModel):
    kg: int | float | str
    day: str | None = Field(None, max_length=10)


def _need_account(dev_id: int) -> str:
    uid = _uid(dev_id)
    if plans.is_anon(uid):
        raise HTTPException(403, "Сначала войдите в профиль")
    return uid


def _need_consent(dev_id: int) -> str:
    uid = _need_account(dev_id)
    if not accounts.consent_get(uid):
        raise HTTPException(403, "Сначала нужно согласие на хранение данных профиля")
    return uid


def _profile_json(uid: str) -> dict:
    g = accounts.goals_get(uid)
    return {**g, "consent": True, "goal_text": accounts.goal_text(uid), "weights": accounts.weights_list(uid),
            "never_allowed": plans.has_feature(uid, "memory"), "my_ref": accounts.macro_ref_get(uid)}


@app.get("/api/profile")
def profile_get(x_device: str | None = Header(default=None)):
    uid = _need_account(_dev(x_device))
    if not accounts.consent_get(uid):
        return {"consent": False, "text": accounts.CONSENT_TEXT}
    return _profile_json(uid)


@app.post("/api/profile/consent")
def profile_consent(x_device: str | None = Header(default=None)):
    uid = _need_account(_dev(x_device))
    accounts.consent_set(uid)
    usage.event("profile_consent", uid)
    return _profile_json(uid)


@app.put("/api/profile")
def profile_put(body: ProfileIn, x_device: str | None = Header(default=None)):
    uid = _need_consent(_dev(x_device))
    fields = body.model_dump(exclude_unset=True)
    if "never" in fields and not plans.has_feature(uid, "memory"):
        raise HTTPException(402, "Исключение продуктов открывается за поддержку проекта 💛")
    if "feats" in fields and not plans.has_feature(uid, "memory"):      # «не использовать» и «полка» входят в тариф
        fields["feats"] = [f for f in (fields["feats"] or []) if f not in ("never", "shelf")]
    try:
        accounts.goals_set(uid, **fields)
    except ValueError as e:
        raise HTTPException(400, str(e))
    usage.event("profile_edit", uid)
    return _profile_json(uid)


@app.post("/api/weight")
def weight_add(body: WeightIn, x_device: str | None = Header(default=None)):
    uid = _need_consent(_dev(x_device))
    try:
        accounts.weight_set(uid, body.kg, body.day)
    except ValueError as e:
        raise HTTPException(400, str(e))
    usage.event("weight_add", uid)
    return _profile_json(uid)


@app.delete("/api/weight")
def weight_del(day: str = "", x_device: str | None = Header(default=None)):
    uid = _need_consent(_dev(x_device))
    accounts.weight_delete(uid, day[:10])
    return _profile_json(uid)


# ---------- дневник питания на сайте (те же данные, что в боте) ----------

class DiaryIn(BaseModel):
    food: str | None = Field(None, max_length=20)
    grams: float | None = None
    days: int = 30                                            # за какой период вернуть дневник в ответе
    qty: str | None = Field(None, max_length=40)              # «2 шт», «3 ложки», «180 г»: сервер переводит в граммы
    title: str | None = Field(None, max_length=80)
    kcal: int | float | str | None = None
    protein: float | None = None
    fat: float | None = None
    carb: float | None = None


class DiaryRecipeIn(BaseModel):
    title: str = Field(min_length=1, max_length=200)
    text: str = Field(min_length=1, max_length=20000)


class EnergyIn(BaseModel):
    sex: str = Field(max_length=1)
    age: int | float | str
    height: int | float | str
    weight: int | float | str
    activity: str = Field(max_length=20)


def _need_diary(dev_id: int) -> str:
    uid = _need_consent(dev_id)
    if not plans.diary_on(uid):
        raise HTTPException(403, "Включите «Дневник питания» в настройках профиля")
    return uid


def _need_kbju(dev_id: int) -> str:
    """КБЖУ-справке не нужны согласие и дневник: только вход и доступ к функции."""
    uid = _need_account(dev_id)
    if not plans.kbju_on(uid):
        raise HTTPException(403, "КБЖУ-справка открывается за поддержку проекта")
    return uid


def _food_json(f: dict, qty: str = "") -> dict:
    out = {"id": f["id"], "name": f["name"], "label": f["label"], "grams": f["grams"], "kcal100": f["kcal100"],
           "p100": f["p100"], "f100": f["f100"], "c100": f["c100"], "portion_kcal": foods.portion_kcal(f),
           "ai": bool(f.get("ai")), "source": f.get("source") or ("ai" if f.get("ai") else "list"),
           "verified": int(f.get("verified") or 0), "suspect": int(f.get("suspect") or 0), "units": foods.units(f)}
    ask = foods.parse_qty(qty, f) if qty else None
    if ask and 1 <= ask["grams"] <= 2000:
        out["ask"] = {"qty": qty, "title": ask["desc"] or f"{int(round(ask['grams']))} г", "grams": ask["grams"]}
    return out


@app.get("/api/diary")
def diary_get(days: int = 30, x_device: str | None = Header(default=None)):
    return _diary_payload(_need_diary(_dev(x_device)), days)


def _diary_payload(uid: str, days: int = 30) -> dict:
    """Всё для экрана дневника. Отдаём и в ответ на запись: на медленной связи каждый лишний запрос это секунды."""
    days = days if days in (7, 30, 90) else 30
    series = accounts.diary_series(uid, days)
    en, g = accounts.energy_get(uid), accounts.goals_get(uid)
    target = {"kcal": g["kcal"], "title": "цель"} if g["kcal"] else {"kcal": en["tdee"], "title": "расход"} if en else None
    by_name = {f["name"]: f for f in foods.FOODS}
    today = accounts.diary_day(uid)
    score = menu_score.score_texts([it["title"] for it in today["items"]])
    return {"days": days, "today": today, "score": score, "target": target, "energy": en, "series": series, "stats": accounts.diary_stats(series),
            "shares": charts.macro_shares(series), "reference": charts.reference_text(accounts.macro_ref_get(uid)), "athlete_note": charts.ATHLETE_NOTE, "note": accounts.DIARY_NOTE,
            "weights": [w for w in accounts.weights_list(uid, days + 5) if w["day"] >= series[0]["day"]], "yesterday": accounts.diary_yesterday(uid)[:12], "weight_goal": g["weight_goal"], "goal_grams": {k: g[k] for k in ("protein", "fat", "carb")},
            "frequent": [_food_json(by_name[n]) for n in accounts.diary_frequent(uid) if n in by_name],
            "activities": [{"key": k, "title": v[1]} for k, v in accounts.ACTIVITY.items()]}


@app.get("/api/foods/all")
def foods_all():
    """Весь справочник продуктов: телефон хранит его у себя и ищет без сети. Меняется только с новой версией сайта.

    source/verified/suspect не отдаём: это признаки оценки ИИ, у записей справочника они не нужны.
    """
    items = []
    for f in foods.FOODS:
        it = _food_json(f)
        for k in ("source", "verified", "suspect"):
            it.pop(k, None)
        items.append({**it, "t": f["tokens"]})
    return JSONResponse({"v": foods.CATALOG_VERSION, "stop": sorted(foods._STOP), "items": items},
                        headers={"Cache-Control": "public, max-age=3600"})


@app.get("/api/foods")
async def foods_find(q: str = "", ai: int = 0, x_device: str | None = Header(default=None)):
    """Поиск продукта: сначала справочник; если там пусто или попросили (ai=2), оценка ИИ. ai=0: только справочник."""
    uid = await asyncio.to_thread(lambda: _need_diary(_dev(x_device)))
    q, qty = foods.split_qty(q.strip()[:60])          # «2 яйца»: ищем «яйца», количество предлагаем сразу
    found = foods.search(q) if ai != 2 else []
    if found or not ai:
        return {"items": [_food_json(f, qty) for f in found], "why": ""}
    food, why = await food_ai.estimate(uid, q)
    return {"items": [_food_json(food, qty)] if food else [], "why": why}


@app.get("/api/kbju")
async def kbju(q: str = "", x_device: str | None = Header(default=None)):
    """КБЖУ-справка: карточка продукта на 100 г, порцию и введённое количество. Только для подписки."""
    uid = await asyncio.to_thread(lambda: _need_kbju(_dev(x_device)))
    q, qty = foods.split_qty((q or "").strip()[:60])
    if not q:
        return {"items": [], "why": "Напишите продукт или блюдо, например «гречка» или «2 яйца»."}
    found = foods.search(q)
    why = ""
    food = found[0] if found else None
    if not food:
        food, why = await food_ai.estimate(uid, q)
    return {"items": [_food_json(food, qty)] if food else [], "why": why, "note": accounts.DIARY_NOTE}


@app.post("/api/diary")
def diary_add(body: DiaryIn, x_device: str | None = Header(default=None)):
    uid = _need_diary(_dev(x_device))
    try:
        if body.food:
            food = food_ai.lookup(body.food)
            if not food:
                raise ValueError("Продукт не найден, найдите его ещё раз")
            if body.qty:
                q = foods.parse_qty(body.qty, food)
                if not q:
                    raise ValueError("Не понял количество. Напишите, например, «2 шт», «3 ложки» или «180 г»")
                grams, desc = q["grams"], q["desc"]
            else:
                grams, desc = body.grams, ""
            if grams is None or not 1 <= grams <= 2000:
                raise ValueError("Нужно от 1 г до 2 кг")
            n = foods.nutrition(food, grams)
            title = foods.entry_title(food, grams, desc)
            accounts.diary_add(uid, title, n["kcal"], n["protein"], n["fat"], n["carb"], "ai" if food.get("ai") else "list")
            kcal = n["kcal"]
        else:
            def _mac(v) -> float:
                try:
                    return max(0.0, float(v or 0))
                except (TypeError, ValueError):
                    return 0.0
            accounts.diary_add(uid, body.title or "", body.kcal, _mac(body.protein), _mac(body.fat), _mac(body.carb), "manual")
            kcal, title = int(float(str(body.kcal).replace(",", "."))), body.title or ""
    except ValueError as e:
        raise HTTPException(400, str(e))
    usage.event("diary_add", uid)
    return {"ok": True, "kcal": kcal, "title": title, "diary": _diary_payload(uid, body.days)}


@app.post("/api/diary/recipe")
def diary_recipe(body: DiaryRecipeIn, x_device: str | None = Header(default=None)):
    """«Съел порцию» под рецептом: КБЖУ берётся из самого рецепта."""
    uid = _need_diary(_dev(x_device))
    d = cards.parse(body.title, body.text)
    num = lambda v: float(str(v or 0).replace(",", "."))
    try:
        if not d["kcal"]:
            raise ValueError("В рецепте нет калорийности")
        kcal = int(num(d["kcal"]))
        accounts.diary_add(uid, d["title"], kcal, num(d["protein"]), num(d["fat"]), num(d["carb"]), "recipe")
    except ValueError as e:
        raise HTTPException(400, str(e))
    usage.event("diary_add", uid)
    return {"ok": True, "kcal": kcal}


@app.post("/api/diary/{entry_id}/copy")
def diary_copy(entry_id: int, days: int = 30, x_device: str | None = Header(default=None)):
    """Записать на сегодня то же, что вчера. Только свою запись."""
    uid = _need_diary(_dev(x_device))
    try:
        res = accounts.diary_copy(uid, entry_id)
    except ValueError as e:
        raise HTTPException(400, str(e))
    if not res:
        raise HTTPException(404, "Запись не найдена")
    usage.event("diary_copy", uid)
    return {"ok": True, "kcal": res["kcal"], "diary": _diary_payload(uid, days)}


@app.delete("/api/diary/{entry_id}")
def diary_del(entry_id: int, days: int = 30, x_device: str | None = Header(default=None)):
    uid = _need_diary(_dev(x_device))
    return {"ok": accounts.diary_delete(uid, entry_id), "diary": _diary_payload(uid, days)}


class MacroRefIn(BaseModel):
    protein: int | float | str | None = None
    fat: int | float | str | None = None
    carb: int | float | str | None = None


@app.post("/api/macro-ref")
def macro_ref(body: MacroRefIn, x_device: str | None = Header(default=None)):
    """Свой ориентир БЖУ в процентах: человек вписывает его сам, мы только показываем. Все поля пустые: убрать."""
    uid = _need_diary(_dev(x_device))
    try:
        return {"my_ref": accounts.macro_ref_set(uid, body.protein, body.fat, body.carb)}
    except ValueError as e:
        raise HTTPException(400, str(e))


@app.post("/api/energy")
def energy_calc(body: EnergyIn, x_device: str | None = Header(default=None)):
    """Примерный расход. Пол, возраст, рост и вес не сохраняем: только итог и уровень активности."""
    uid = _need_diary(_dev(x_device))
    try:
        tdee = accounts.calc_tdee(body.sex, body.age, body.height, body.weight, body.activity)
    except ValueError as e:
        raise HTTPException(400, str(e))
    accounts.energy_set(uid, body.activity, tdee)
    usage.event("diary_calc", uid)
    return {"tdee": tdee}


# ---------- рецепт по фото продуктов ----------

PHOTO_TYPES = {"image/jpeg", "image/png", "image/webp"}
PHOTO_MAX_BYTES = 10_000_000


@app.post("/api/photo")
async def photo_items(image: UploadFile = File(...), x_device: str | None = Header(default=None)):
    """Продукты на фото: список подставляется в поле «Что использовать», человек его правит. Новая функция, включается в админке."""
    dev_id = _dev(x_device)
    if not plans.feature_on(_uid(dev_id), "photo_recipe"):
        raise HTTPException(403, "Рецепт по фото пока недоступен")
    if (image.content_type or "") not in PHOTO_TYPES:
        raise HTTPException(400, "Нужна фотография: jpg, png или webp")
    blob = await image.read(PHOTO_MAX_BYTES + 1)
    if not blob or len(blob) > PHOTO_MAX_BYTES:
        raise HTTPException(400, "Фото больше 10 МБ, снимите ещё раз")
    sp = _spend(dev_id, "photo")
    try:
        items = await vision.photo_items([(blob, image.content_type)])
    except vision.VisionError:
        _refund(dev_id, sp)
        raise HTTPException(502, "Не получилось разобрать фото, попробуйте ещё раз поближе и при хорошем свете")
    if not items:          # запрос к модели уже сделан: попытка засчитана
        raise HTTPException(422, "Не вижу на фото продуктов, попробуйте снять поближе")
    usage.event("photo_recipe", _uid(dev_id))
    return {"items": items}


@app.post("/api/shelf/photo")
async def shelf_photo(image: UploadFile = File(...), x_device: str | None = Header(default=None)):
    """Продукты на фото для полки: человек отмечает нужные, на полку они попадают обычным добавлением."""
    dev_id = _dev(x_device)
    uid = _uid(dev_id)
    if not plans.feature_on(uid, "photo_shelf") or not plans.shelf_on(uid):
        raise HTTPException(403, "Полка по фото недоступна")
    if (image.content_type or "") not in PHOTO_TYPES:
        raise HTTPException(400, "Нужна фотография: jpg, png или webp")
    blob = await image.read(PHOTO_MAX_BYTES + 1)
    if not blob or len(blob) > PHOTO_MAX_BYTES:
        raise HTTPException(400, "Фото больше 10 МБ, снимите ещё раз")
    sp = _spend(dev_id, "photo")
    try:
        items = await vision.photo_items([(blob, image.content_type)])
    except vision.VisionError:
        _refund(dev_id, sp)
        raise HTTPException(502, "Не получилось разобрать фото, попробуйте ещё раз поближе и при хорошем свете")
    if not items:          # запрос к модели уже сделан: попытка засчитана
        raise HTTPException(422, "Не вижу на фото продуктов, попробуйте снять поближе")
    usage.event("photo_shelf", uid)
    return {"items": items}


@app.get("/api/friends")
def friends(x_device: str | None = Header(default=None)):
    """«Получить бесплатно»: личная ссылка, правила и итоги. Кого именно привёл человек, не показываем."""
    uid = _need_account(_dev(x_device))
    usage.event("friend_view", uid)
    return {"links": referrals.links(uid), "stats": referrals.stats(uid), "rules": referrals.rules(), "share_text": referrals.SHARE_TEXT, "name": plans.PREMIUM_NAME}


AUDIO_MAX_BYTES = 10_000_000


@app.post("/api/voice")
async def voice_transcribe(audio: UploadFile = File(...), x_device: str | None = Header(default=None)):
    """Голосовой ввод на сайте: запись/файл → текст (распознавание), месячный лимит voice и rollout как в боте."""
    dev_id = _dev(x_device)
    uid = _uid(dev_id)
    if not plans.feature_on(uid, "voice"):
        raise HTTPException(403, "Голосовой ввод пока недоступен")
    ctype = (audio.content_type or "").lower()
    if ctype and not ctype.startswith("audio/") and ctype not in ("application/octet-stream", "video/webm"):
        raise HTTPException(400, "Нужна аудиозапись голоса")
    blob = await audio.read(AUDIO_MAX_BYTES + 1)
    if not blob or len(blob) > AUDIO_MAX_BYTES:
        raise HTTPException(400, "Запись больше 10 МБ — скажите короче")
    name = (audio.filename or "voice.webm").strip()[:60] or "voice.webm"
    if "." not in name:
        name = "voice.webm"
    _spend(dev_id, "voice")
    try:
        text = await vision.transcribe(blob, name)
    except vision.VisionError:
        raise HTTPException(502, "Не получилось распознать голос — попробуйте ещё раз или напишите текстом")
    if not text:
        raise HTTPException(422, "Ничего не расслышал — попробуйте ещё раз или напишите текстом")
    usage.event("voice", uid)
    return {"text": text}


@app.post("/api/label")
async def label_check(images: list[UploadFile] = File(...), x_device: str | None = Header(default=None)):
    """Проверка состава: одно фото или сравнение двух. Лимит в месяц, ответ только описывает состав, советов о здоровье не даёт."""
    dev_id = _dev(x_device)
    files = []
    for im in images[:2]:
        if (im.content_type or "") not in PHOTO_TYPES:
            raise HTTPException(400, "Нужна фотография: jpg, png или webp")
        blob = await im.read(PHOTO_MAX_BYTES + 1)
        if not blob or len(blob) > PHOTO_MAX_BYTES:
            raise HTTPException(400, "Фото больше 10 МБ, снимите ещё раз")
        files.append((blob, im.content_type))
    sp = _spend(dev_id, "label")
    uid = _uid(dev_id)
    goal = accounts.goal_text(uid) if "macro" in accounts.goals_get(uid).get("feats", []) else ""
    try:
        res = await vision.check_label(files, goal)
    except vision.VisionError:
        _refund(dev_id, sp)
        raise HTTPException(502, "Не получилось прочитать состав, попробуйте ещё раз")
    if not res["products"]:      # запрос к модели уже сделан: попытка засчитана
        raise HTTPException(422, "Не вижу состав на фото: снимите ближе, чтобы текст был резким")
    usage.event("label_check", _uid(dev_id))
    return res


# ---------- тестовый аккаунт владельца и партнёры ----------

class PreviewIn(BaseModel):
    code: str = Field(min_length=8, max_length=64)


@app.post("/api/preview/claim")
def preview_claim(body: PreviewIn, x_device: str | None = Header(default=None)):
    """Одноразовая ссылка владельца из /testacc: чистый гость или чистый аккаунт, для которого подписка как будто включена."""
    dev_id = _dev(x_device)
    key = f"prev:{body.code}"
    rec = accounts.sess_get(key)
    if not rec or not rec.get("mode") or time.time() - rec.get("ts", 0) > 3600:
        raise HTTPException(400, "Ссылка устарела, возьмите новую в боте: /testacc")
    if accounts.tg_of_device(dev_id):
        raise HTTPException(409, "Откройте ссылку в режиме инкогнито: этот браузер уже вошёл в ваш профиль")
    accounts.sess_set(key, {})
    if rec["mode"] == "account":
        accounts.claim_login_code(accounts.new_login_code(rec["uid"]), dev_id)
        plans.preview_add(rec["uid"])
    else:
        plans.preview_add(_uid(dev_id))
    return {"ok": True, "mode": rec["mode"]}


class RefIn(BaseModel):
    ref: str = Field(min_length=1, max_length=40)


@app.post("/api/ref")
def set_ref(body: RefIn, x_device: str | None = Header(default=None)):
    """Откуда пришёл человек на сайт. Запоминается только первый источник, при входе переходит на аккаунт."""
    accounts.set_ref(_uid(_dev(x_device)), body.ref)
    return {"ok": True}


@app.get("/p/{code}")
def partner_link(code: str):
    """Именная ссылка партнёра."""
    if partners.CODE_RE.match(code) and partners.click(code):
        return RedirectResponse(f"/?ref={code}", status_code=302)
    return RedirectResponse("/", status_code=302)


_cab_fail: dict[str, list[float]] = {}


def _cab_key() -> bytes:
    """Ключ подписи: WEB_SECRET, а если он не задан — запасной, пароль всё равно входит в подпись."""
    return (config.WEB_SECRET or "partner-cabinet").encode()


def _cab_cookie(token: str) -> str:
    """Подпись cookie кабинета: зависит от токена и пароля — смена пароля гасит все входы, чужой токен не подходит."""
    sig = hmac.new(_cab_key(), f"cab:{token}:{config.PARTNER_PASSWORD}".encode(), hashlib.sha256).hexdigest()
    return f"{token}.{sig}"


def _cab_open(request: Request, token: str) -> bool:
    """Кабинет открыт: пароль не задан (как раньше) или cookie подписана этим токеном и текущим паролем."""
    if not config.PARTNER_PASSWORD:
        return True
    got = request.cookies.get("cab", "")
    return bool(got) and hmac.compare_digest(got.encode(), _cab_cookie(token).encode())


@app.get("/partner/{token}", response_class=HTMLResponse)
def partner_cabinet(token: str, request: Request):
    p = partners.by_token(token)
    if not p:
        raise HTTPException(404, "Страница не найдена")
    headers = {"Cache-Control": "no-store", "X-Robots-Tag": "noindex"}
    if not _cab_open(request, token):
        return HTMLResponse(partners.login_page(token), headers=headers)
    return HTMLResponse(partners.page(p), headers=headers)


@app.post("/partner/{token}/login")
async def partner_cabinet_login(token: str, request: Request):
    """Вход в кабинет по паролю (config.PARTNER_PASSWORD). 5 неудач за 10 минут с одного IP — пауза."""
    if not partners.by_token(token):
        raise HTTPException(404, "Страница не найдена")
    if not config.PARTNER_PASSWORD:
        return RedirectResponse(f"/partner/{token}", status_code=303)
    ip = _client_ip(request)
    fails = [t for t in _cab_fail.get(ip, []) if time.time() - t < 600]
    if len(fails) >= 5:
        raise HTTPException(429, "Слишком много попыток, подождите 10 минут")
    form = await request.form()
    pw = str(form.get("password", ""))
    if not hmac.compare_digest(pw.encode(), config.PARTNER_PASSWORD.encode()):
        fails.append(time.time())
        _cab_fail[ip] = fails
        _prune(_cab_fail, 600)
        raise HTTPException(401, "Неверный пароль")
    resp = RedirectResponse(f"/partner/{token}", status_code=303)
    resp.set_cookie("cab", _cab_cookie(token), httponly=True, samesite="lax",
                    secure=request.headers.get("x-forwarded-proto") == "https", max_age=30 * 86400)
    return resp


# ---------- список покупок по ссылке ----------

class ListIn(BaseModel):
    title: str = Field("", max_length=120)
    items: list[dict] = Field(max_length=100)
    done: list[int] = Field(default_factory=list, max_length=100)


class ListToggle(BaseModel):
    i: int
    on: bool


_list_log: dict[str, deque] = {}
LIST_TOGGLES_PER_HOUR = 1000          # отметок в одном списке в час: хватит семье, но база не раздуется


class ComboIn(BaseModel):
    ids: list[str] = Field(max_length=50)


@app.post("/api/favorites/list")
def favorites_list(body: ComboIn, x_device: str | None = Header(default=None)):
    """Общий список покупок из нескольких рецептов избранного."""
    uid = _uid(_dev(x_device))
    try:
        res = shoplists.from_favorites(uid, body.ids)
    except ValueError as e:
        raise HTTPException(400, str(e))
    usage.event("list_combo", uid)
    return res


class ShareRecipeIn(BaseModel):
    title: str = Field("", max_length=120)
    text: str = Field(min_length=1, max_length=20000)


class RcSaveIn(BaseModel):
    id: str = Field(min_length=8, max_length=24)


@app.post("/api/favorites/from-share")
def favorites_from_share(body: RcSaveIn, x_device: str | None = Header(default=None)):
    """Рецепт, присланный ссылкой, в «Любимые» этого человека."""
    uid = _uid(_dev(x_device))
    rec = recipe_share.get(body.id)
    if not rec:
        raise HTTPException(404, "Ссылка на рецепт устарела. Попросите прислать её ещё раз")
    if len(fav_mod.get_favorites(uid)) >= 200:
        raise HTTPException(400, "Слишком много сохранённых рецептов (лимит 200)")
    fav_mod.add_favorite(uid, rec["title"], rec["text"], "")
    usage.event("rc_save", uid)
    return {"ok": True, "title": rec["title"]}


@app.post("/api/share-recipe")
def share_recipe(body: ShareRecipeIn, x_device: str | None = Header(default=None)):
    """«Поделиться рецептом»: постоянная ссылка на страницу с продуктами, галочками и таймерами."""
    uid = _uid(_dev(x_device))
    try:
        rid = recipe_share.create(uid, body.title, body.text)
    except ValueError as e:
        raise HTTPException(400, str(e))
    usage.event("recipe_share", uid)
    return {"url": recipe_share.url(rid)}


_rc_cards: dict[str, bytes] = {}


@app.api_route("/rc/{rid}.png", methods=["GET", "HEAD"])
def shared_recipe_card(rid: str):
    rec = recipe_share.get(rid)
    if not rec:
        raise HTTPException(404, "Рецепт не найден")
    if rid not in _rc_cards:
        import cards
        if len(_rc_cards) > 300:
            _rc_cards.clear()
        _rc_cards[rid] = cards.make_card(rec["title"], rec["text"])
    return Response(content=_rc_cards[rid], media_type="image/png", headers={"Cache-Control": "public, max-age=86400"})


@app.get("/rc/{rid}/data")
def shared_recipe_data(rid: str, to: int = 0):
    """Пересчёт порций на странице рецепта: только этот рецепт, без входа."""
    rec = recipe_share.get(rid)
    if not rec:
        raise HTTPException(404, "Рецепт не найден")
    return recipe_share.data(rec, to if 1 <= to <= recipe_math.MAX_SERVINGS else None)


@app.api_route("/rc/{rid}", methods=["GET", "HEAD"], response_class=HTMLResponse)
def shared_recipe_page(rid: str):
    rec = recipe_share.get(rid)
    if not rec:
        raise HTTPException(404, "Рецепт не найден или ссылка устарела")
    usage.event("recipe_open", "web")
    return HTMLResponse(recipe_share.page(rid, rec), headers={"Cache-Control": "no-cache", "X-Robots-Tag": "noindex"})


class ShopIn(BaseModel):
    text: str = Field(max_length=12000)


@app.post("/api/shopping")
def recipe_shopping(body: ShopIn, x_device: str | None = Header(default=None)):
    """«Продукты и магазины» для готового текста рецепта (книга, любимые): ссылки на магазины и количества. Без ИИ и без лимитов."""
    dev_id = _dev(x_device)
    terms = terms_from_recipe_text(body.text)
    usage.event("book_shop", _uid(dev_id))
    return {"items": _mark_home(dev_id, with_amounts(links_for(terms), amounts_from_recipe_text(body.text), body.text))}


class ScaleIn(BaseModel):
    text: str = Field(max_length=12000)
    to: int = Field(ge=1, le=recipe_math.MAX_SERVINGS)
    names: list[str] = Field(default_factory=list, max_length=100)


@app.post("/api/scale")
def scale_recipe(body: ScaleIn, x_device: str | None = Header(default=None)):
    """Пересчёт рецепта на другое число порций: без ИИ и без лимитов. amounts: сколько купить, по порядку names."""
    dev_id = _dev(x_device)
    text = recipe_math.scale_text(body.text, body.to)
    usage.event("portions", _uid(dev_id))
    return {"text": text, "servings": recipe_math.base_servings(text), "amounts": item_amounts(body.names, amounts_from_recipe_text(text), text)}


@app.post("/api/list")
def list_create(body: ListIn, x_device: str | None = Header(default=None)):
    uid = _uid(_dev(x_device))
    try:
        lid = shoplists.create(uid, body.title, body.items, body.done)
    except ValueError as e:
        raise HTTPException(400, str(e))
    usage.event("list_share", uid)
    return {"id": lid, "url": shoplists.url(lid)}


@app.get("/api/list/{lid}")
def list_get(lid: str):
    rec = shoplists.get(lid)
    if not rec:
        raise HTTPException(404, "Список не найден")
    return Response(json.dumps(rec, ensure_ascii=False), media_type="application/json", headers={"Cache-Control": "no-store"})


@app.post("/api/list/{lid}/toggle")
def list_toggle(lid: str, body: ListToggle):
    q = _list_log.setdefault(lid, deque())
    now = time.time()
    while q and now - q[0] > 3600:
        q.popleft()
    if len(q) >= LIST_TOGGLES_PER_HOUR:
        raise HTTPException(429, "Слишком много отметок, подождите немного")
    q.append(now)
    if len(_list_log) > 5000:
        for k in [k for k, v in _list_log.items() if not v or now - v[-1] > 3600]:
            _list_log.pop(k, None)
    done = shoplists.toggle(lid, body.i, body.on)
    if done is None:
        raise HTTPException(404, "Список не найден")
    return {"done": done}


@app.api_route("/oplata", methods=["GET", "HEAD"], response_class=HTMLResponse)
def pay_terms():
    """Открытая страница: цены, порядок оплаты и возврата, реквизиты продавца."""
    return HTMLResponse(payinfo.page())


@app.api_route("/l/{lid}", methods=["GET", "HEAD"], response_class=HTMLResponse)
def list_page(lid: str, k: str = ""):
    rec = shoplists.get(lid)
    if not rec:
        raise HTTPException(404, "Список не найден или устарел")
    # кнопку «Сохранить в избранное» показываем только владельцу: он открывает ссылку с подписью k
    can_save = shoplists.is_owner_token(lid, k)
    return HTMLResponse(shoplists.page(lid, rec, can_save=can_save,
                                       saved=shoplists.saved_flag(lid) if can_save else False),
                        headers={"Cache-Control": "no-store", "X-Robots-Tag": "noindex"})


@app.delete("/api/profile/data")
def profile_delete(x_device: str | None = Header(default=None)):
    uid = _need_account(_dev(x_device))
    accounts.delete_my_data(uid)
    usage.event("profile_delete", uid)
    return {"ok": True}


@app.post("/api/trial")
def trial_start(x_device: str | None = Header(default=None)):
    """«Попробовать тариф»: пробная неделя по кнопке на замке (один раз на аккаунт)."""
    uid = _need_account(_dev(x_device))
    if not plans.paywall():
        raise HTTPException(409, "Сейчас все функции и так открыты")
    until = plans.maybe_start_trial(uid)
    if not until:
        raise HTTPException(409, "Пробный период уже использован")
    usage.event("trial_start", uid)
    return {"ok": True, "until": until, "days": int(plans.cfg("TRIAL_DAYS") or 0)}


class FeedbackIn(BaseModel):
    kind: str = Field("idea", max_length=10)
    text: str = Field(min_length=3, max_length=1500)
    contact: str = Field("", max_length=100)


@app.api_route("/r/{slug}", methods=["GET", "HEAD"], response_class=HTMLResponse)
def recipe_page(slug: str):
    """Публичная страница рецепта дня: превью для ВК и мессенджеров (og:image) и текст для поисковиков."""
    import recipe_pages
    rec = accounts.pub_recipe_get(slug) if recipe_pages.SLUG_RE.match(slug) else None
    if not rec:
        raise HTTPException(404, "Рецепт не найден")
    base = (config.WEB_APP_URL or "https://menu.ymayaka.ru").rstrip("/")
    return HTMLResponse(recipe_pages.render(rec, slug, base, config.BOT_USERNAME, accounts.pub_recipe_image(slug)))


@app.api_route("/recepty", methods=["GET", "HEAD"], response_class=HTMLResponse)
def recipes_index():
    """Список рецептов книги для поисковиков и людей."""
    import seo_book
    return HTMLResponse(seo_book.render_index(seo_book.visible_rows(), _site()))


@app.api_route("/recept/{ref}", methods=["GET", "HEAD"], response_class=HTMLResponse)
def recipe_book_page(ref: str):
    """Страница рецепта из книги: /recept/<номер>-<название>. Важен только номер, название для красоты адреса."""
    import seo_book
    m = re.match(r"^(\d{1,9})(?:-[a-z0-9-]*)?$", ref)
    row = seo_book.get_visible(int(m.group(1))) if m else None
    if not row:
        raise HTTPException(404, "Рецепт не найден")
    return HTMLResponse(seo_book.render(row, _site(), config.BOT_USERNAME))


@app.api_route("/recept-img/{book_id}.png", methods=["GET", "HEAD"])
def recipe_book_image(book_id: int):
    import seo_book
    png = _book_card(book_id) if 0 < book_id < 10**9 and seo_book.get_visible(book_id) else None
    if not png:
        raise HTTPException(404, "Картинки нет")
    return Response(content=png, media_type="image/png", headers={"Cache-Control": "public, max-age=86400"})


@app.api_route("/rimg/{slug}.png", methods=["GET", "HEAD"])
def recipe_image(slug: str):
    import recipe_pages
    img = accounts.pub_recipe_image(slug) if recipe_pages.SLUG_RE.match(slug) else None
    if not img:
        raise HTTPException(404, "Картинки нет")
    return Response(content=img, media_type=recipe_pages.image_mime(img), headers={"Cache-Control": "public, max-age=86400"})


@app.get("/api/help")
def help_get():
    import helpdata
    return {"sections": [{"key": k, "title": t, "text": x} for k, t, x in helpdata.SECTIONS]}


@app.post("/api/feedback")
def feedback_send(body: FeedbackIn, x_device: str | None = Header(default=None)):
    """«Написать разработчику»: идея, ошибка, вопрос. Не больше 5 в сутки с устройства или аккаунта."""
    import feedback
    uid = _uid(_dev(x_device))
    try:
        fid = accounts.feedback_add(uid, body.kind, body.text, body.contact, "web")
    except ValueError as e:
        raise HTTPException(429 if "много" in str(e) else 400, str(e))
    usage.event("feedback", uid)
    feedback.notify_sync(feedback.admin_text(fid, body.kind, "web", uid, body.text, body.contact))
    return {"ok": True}


GATE_NAMES = {"pdf", "cart", "memory", "daymenu", "week", "photo", "voice", "tailor", "mylist", "kbju"}


@app.post("/api/gate")
def gate_seen(request: Request, body: dict, x_device: str | None = Header(default=None)):
    """Человек нажал на закрытую функцию — считаем, чтобы видеть, что его привлекает."""
    dev = _dev(x_device)
    name = str(body.get("feature", ""))[:20]
    if name in GATE_NAMES and _stat_ok(_client_ip(request)):
        usage.event("gate_" + name, _uid(dev))
    return {"ok": True}


def _need_shelf(dev_id: int) -> str:
    uid = _need_memory(dev_id)
    if not plans.shelf_on(uid):
        raise HTTPException(403, "Включите «Полку» в профиле, раздел «Мои функции»")
    return uid


class ShelfIn(BaseModel):
    item: str = Field(min_length=1, max_length=60)


@app.post("/api/shelf")
def shelf_add(body: ShelfIn, x_device: str | None = Header(default=None)):
    uid = _need_shelf(_dev(x_device))
    if len(accounts.shelf_list(uid)) >= 100:
        raise HTTPException(400, "На полке уже 100 продуктов")
    accounts.shelf_add(uid, body.item)
    return {"shelf": [x["item"] for x in accounts.shelf_list(uid)]}


@app.delete("/api/shelf")
def shelf_del(item: str = "", x_device: str | None = Header(default=None)):
    uid = _need_shelf(_dev(x_device))
    accounts.shelf_remove(uid, item[:60])
    return {"shelf": [x["item"] for x in accounts.shelf_list(uid)]}


# ---------------- PDF (скачать рецепт/меню одним файлом, чтобы не потерять) ----------------

class PdfItem(BaseModel):
    title: str = Field("", max_length=200)
    text: str = Field("", max_length=20000)


class PdfIn(BaseModel):
    items: list[PdfItem] = Field(min_length=1, max_length=200)
    name: str = Field("", max_length=120)   # имя файла и заголовок документа


def _pdf_filename(name: str) -> str:
    safe = re.sub(r'[\\/:*?"<>|\x00-\x1f]+', " ", name).strip(" .")[:80]
    return (safe or "recipe") + ".pdf"


@app.post("/api/pdf")
def api_pdf(body: PdfIn, x_device: str | None = Header(default=None)):
    dev_id = _dev(x_device)
    if not plans.has_feature(_uid(dev_id), "pdf"):
        raise HTTPException(402, "PDF открывается за поддержку проекта 💛")
    if web_db.count_today(dev_id, "pdf") >= 200:
        raise HTTPException(429, "Слишком много PDF за сутки — попробуйте завтра")
    if sum(len(i.text) for i in body.items) > 600_000:
        raise HTTPException(413, "Слишком большой документ")
    try:
        pdf = web_pdf.build_pdf([i.model_dump() for i in body.items], site=config.WEB_APP_URL, doc_title=body.name)
    except web_pdf.PdfUnavailable as e:
        raise HTTPException(501, f"PDF на сервере недоступен: {e}")
    web_db.log_event(dev_id, "pdf")
    usage.event("pdf", _uid(dev_id))
    filename = _pdf_filename(body.name or body.items[0].title)
    return Response(
        pdf, media_type="application/pdf",
        headers={"Content-Disposition": f"attachment; filename=\"recipe.pdf\"; filename*=UTF-8''{quote(filename)}",
                 "Cache-Control": "no-store"},
    )


# ---------------- реклама ----------------

@app.get("/api/ad")
def get_ad(request: Request, slot: str = "top", x_device: str | None = Header(default=None)):
    if plans.paywall() and "noads" in (plans.cfg("PREMIUM_FEATURES") or []):
        dev_id = web_db.device_id((x_device or "").strip())
        if dev_id and plans.plan_of(_uid(dev_id)) == "premium":
            return {"ad": None}
    with web_db.db() as c:
        rows = c.execute("SELECT * FROM ads WHERE slot=? AND active=1", (slot,)).fetchall()
        if not rows:
            return {"ad": None}
        a = random.choice(rows)
        if _ad_count_ok("view", a["id"], _client_ip(request)):
            c.execute("INSERT INTO ad_events(ad_id,kind,ts) VALUES(?,?,?)", (a["id"], "view", time.time()))
    return {"ad": {"id": a["id"], "title": a["title"], "image": f"/uploads/{a['image']}", "go": f"/go/{a['id']}"}}


_ad_once: dict[tuple, float] = {}


def _ad_count_ok(kind: str, ad_id: int, ip: str) -> bool:
    """Один показ и один клик объявления с одного адреса в час: иначе статистику для рекламодателя накручивали
    простым циклом запросов (аудит 15.11.2026). Переход по ссылке работает всегда, не считается только повтор."""
    now = time.time()
    key = (kind, ad_id, ip)
    if now - _ad_once.get(key, 0) < 3600:
        return False
    _ad_once[key] = now
    if len(_ad_once) > 50000:
        for k in [k for k, t in _ad_once.items() if now - t > 3600]:
            _ad_once.pop(k, None)
    return True


@app.get("/go/{ad_id}")
def go(ad_id: int, request: Request):
    with web_db.db() as c:
        a = c.execute("SELECT url FROM ads WHERE id=?", (ad_id,)).fetchone()
        if not a:
            raise HTTPException(404)
        if _ad_count_ok("click", ad_id, _client_ip(request)):
            c.execute("INSERT INTO ad_events(ad_id,kind,ts) VALUES(?,?,?)", (ad_id, "click", time.time()))
    return RedirectResponse(a["url"], status_code=302)


# ---------------- админка ----------------

_login_fail: dict[str, list[float]] = {}
ROLE_TITLES = {"owner": "владелец", "partner": "партнёр"}


def _role_password(role: str) -> str:
    return {"owner": config.ADMIN_PASSWORD, "partner": config.PARTNER_PASSWORD}.get(role, "")


ADMIN_SESSION_DAYS = 3        # вход в админку живёт 3 дня с продлением, пока ей пользуются


def _admin_cookie(role: str, sid: str) -> str:
    """«роль.сессия.подпись»: у каждого входа своя сессия на сервере — «Выйти» её отменяет, утёкший код не живёт месяц
    (аудит 15.11.2026: раньше код был один на все входы и жил 30 дней). Подпись зависит и от пароля роли:
    сменили пароль — все входы недействительны."""
    sig = hmac.new(config.WEB_SECRET.encode(), f"admin:{role}:{sid}:{_role_password(role)}".encode(), hashlib.sha256).hexdigest()
    return f"{role}.{sid}.{sig}"


def _admin_session(raw: str) -> tuple[str, str] | None:
    parts = (raw or "").split(".")
    if len(parts) != 3:
        return None
    role, sid, _ = parts
    if not (config.WEB_SECRET and role in ROLE_TITLES and _role_password(role) and sid):
        return None
    if not hmac.compare_digest(raw.encode(), _admin_cookie(role, sid).encode()):
        return None
    s = accounts.sess_get(f"adm:{sid}")
    if not s or s.get("role") != role or time.time() - s.get("seen", 0) > ADMIN_SESSION_DAYS * 86400:
        return None
    if time.time() - s.get("seen", 0) > 600:                 # продлеваем не чаще раза в 10 минут
        accounts.sess_set(f"adm:{sid}", {"role": role, "seen": time.time()})
    return role, sid


def _need_admin(request: Request, owner: bool = False) -> str:
    """Роль вошедшего: owner (владелец — смотрит и меняет всё) или partner (партнёр — только смотрит).
    owner=True — действие меняет данные, партнёру недоступно."""
    got = _admin_session(request.cookies.get("adm", ""))
    if got:
        role = got[0]
        if owner and role != "owner":
            raise HTTPException(403, "Партнёр может только смотреть. Менять настройки может владелец.")
        return role
    raise HTTPException(401, "admin")


@app.post("/admin/login")
async def admin_login(request: Request, response: Response):
    ip = _client_ip(request)
    fails = [t for t in _login_fail.get(ip, []) if time.time() - t < 600]
    if len(fails) >= 5:
        raise HTTPException(429, "Слишком много попыток, подождите 10 минут")
    try:
        body = await request.json()
    except ValueError:
        raise HTTPException(400, "Неверный запрос")
    if not isinstance(body, dict):
        raise HTTPException(400, "Неверный запрос")
    pw = str(body.get("password", "")).encode()
    role = next((r for r in ("owner", "partner") if _role_password(r) and config.WEB_SECRET
                 and hmac.compare_digest(pw, _role_password(r).encode())), None)
    if not role:
        fails.append(time.time())
        _login_fail[ip] = fails
        _prune(_login_fail, 600)
        raise HTTPException(401, "Неверный пароль")
    accounts.admin_log(role, "вход", ip)
    sid = secrets.token_urlsafe(18)
    accounts.sess_set(f"adm:{sid}", {"role": role, "seen": time.time()})
    resp = JSONResponse({"ok": True, "role": role})
    resp.set_cookie("adm", _admin_cookie(role, sid), httponly=True, samesite="strict",
                    secure=request.headers.get("x-forwarded-proto") == "https", max_age=ADMIN_SESSION_DAYS * 86400)
    return resp


@app.post("/admin/logout")
def admin_logout(request: Request):
    got = _admin_session(request.cookies.get("adm", ""))
    if got:
        accounts._q("DELETE FROM sess WHERE key=?", (f"adm:{got[1]}",))     # выход отменяет вход на сервере, а не только в браузере
    resp = JSONResponse({"ok": True})
    resp.delete_cookie("adm")
    return resp


def _promo_view() -> list[dict]:
    """Промокоды для формы: настройки (дни, лимит, срок, статус) + аналитика «пришло / оплатили / выручка»."""
    stats = {s["code"]: s for s in accounts.promo_stats_detailed()}
    out = []
    for p in accounts.promo_codes_all():
        row = dict(p)
        s = stats.get(p["code"]) or {}
        row["used"] = s.get("used", 0)
        row["paid_users"] = s.get("paid_users", 0)
        row["revenue_rub"] = s.get("revenue_rub", 0)
        row["revenue_stars"] = s.get("revenue_stars", 0)
        row.update(plans.promo_status(p))
        out.append(row)
    return out


def _promo_stats_view() -> list[dict]:
    """Аналитика по кодам + настройки кода, если он ещё существует (удалённые остаются в истории)."""
    cfg = {p["code"]: p for p in accounts.promo_codes_all()}
    out = []
    for s in accounts.promo_stats_detailed():
        row = dict(s)
        p = cfg.get(s["code"])
        if p:
            row.update({"days": p["days"], "max_uses": p["max_uses"], "valid_days": p["valid_days"],
                        "created_at": p["created_at"], "created_by": p["created_by"]})
            row.update(plans.promo_status(p))
        else:
            row.update({"days": None, "max_uses": None, "valid_days": None, "created_at": None,
                        "created_by": "", "expired": False, "days_left": None})
        out.append(row)
    return out


def _settings_view(role: str = "owner") -> dict:
    """Текущие настройки тарифов в удобном для формы виде (что можно менять — и кем).

    Партнёр у этой ручки и так только смотрит (менять нельзя — _need_admin(owner=True) в
    admin_settings), но до 2026-11-11 он всё равно ВИДЕЛ настоящие промокоды и id тестировщиков —
    это секреты бизнеса, не только права на запись. Партнёру они не нужны и теперь скрыты."""
    plans.reload()
    owner = role == "owner"
    return {
        "paywall": plans.paywall(),
        "stars_auto": stars_rate.auto_on(),
        "price_ladder": bool(plans.cfg("PRICE_LADDER")),
        "stage_note": plans.stage_label(),
        "stars_usd": (stars_rate.last_rate() or {}).get("usd"),
        "limits": {p: {k: list(v) for k, v in plans.limits_of(p).items()} for p in ("free", "premium", "anon")},
        "features": list(plans.cfg("PREMIUM_FEATURES") or []),
        "feature_titles": plans.FEATURE_TITLES,
        "kind_titles": plans.KIND_TITLES,
        "rollout": plans.rollout(),
        "new_features": plans.NEW_FEATURES,
        "rollout_levels": plans.ROLLOUT_LEVELS,
        "testers": sorted(plans.testers()) if owner else [],
        "trial_days": int(plans.cfg("TRIAL_DAYS") or 0),
        "offers": plans.offers(),
        "promo": _promo_view() if owner else [],
        "daily_cap": int(plans.cfg("DAILY_GEN_CAP")),
        "anon_cap": int(plans.cfg("DAILY_GEN_CAP_ANON")),
        "ip_cap": int(plans.cfg("WEB_IP_DAILY_GENS")),
        "partner_share": int(plans.cfg("PARTNER_SHARE_PCT")),
        "editable": {k: v[0] for k, v in plans.EDITABLE.items()},
    }


@app.get("/admin/api/insights")
def admin_insights(request: Request, days: int = 30):
    _need_admin(request)
    return analytics.report(days if days in (7, 30, 90) else 30)


@app.get("/admin/api/stats")
async def admin_stats(request: Request):
    role = _need_admin(request)
    out = web_db.stats(tg_users=len(get_all_users()))
    out["role"] = role
    out["usage"] = usage.admin_stats()
    out["money"] = accounts.money_stats()
    out["accounts"] = accounts.account_stats()
    out["refs"] = accounts.ref_stats()
    out["promos"] = _promo_stats_view() if role == "owner" else []
    out["settings"] = _settings_view(role)
    out["bot"] = config.BOT_USERNAME
    import alerts
    out["deepseek_balance_usd"] = await alerts.deepseek_balance()
    return out


@app.get("/admin/api/promo-stats")
def admin_promo_stats(request: Request):
    """Детальная аналитика по промокодам: пришло / оплатили / выручка (только владелец)."""
    _need_admin(request, owner=True)
    return {"items": accounts.promo_stats_detailed()}


class KbjuEditIn(BaseModel):
    name: str | None = Field(None, max_length=60)
    grams: float | None = None
    kcal100: float | None = None
    p100: float | None = None
    f100: float | None = None
    c100: float | None = None
    label: str | None = Field(None, max_length=40)
    source: str | None = Field(None, max_length=20)


def _kbju_admin_row(r) -> dict:
    return {"id": r[0], "key": r[1], "name": r[2], "grams": r[3], "kcal100": r[4], "p100": r[5],
            "f100": r[6], "c100": r[7], "label": r[8], "source": r[9] or "ai",
            "verified": int(r[10] or 0), "suspect": int(r[11] or 0), "ts": r[12]}


_KBJU_COLS = "id, key, name, grams, kcal100, p100, f100, c100, label, source, verified, suspect, ts"


@app.get("/admin/api/kbju")
def admin_kbju(request: Request, q: str = "", suspect: int = -1):
    """Оценки ИИ для КБЖУ: поиск и фильтр «подозрительные». Только владелец.

    Признак «подозрительно» считаем на лету по Атуотеру, а не только из колонки: старые
    записи её не заполняли, и такие невязки иначе не попали бы в фильтр. Проверенные
    вручную записи не подозреваем.
    """
    _need_admin(request, owner=True)
    where, args = [], []
    if q.strip():
        where.append("(name LIKE ? OR key LIKE ?)")
        args += [f"%{q.strip()[:60]}%"] * 2
    sql = f"SELECT {_KBJU_COLS} FROM ai_foods" + (" WHERE " + " AND ".join(where) if where else "") + " ORDER BY id DESC"
    items = []
    for r in accounts._q(sql, tuple(args), all_=True):
        row = _kbju_admin_row(r)
        row["suspect"] = 0 if row["verified"] else food_ai.suspect_flag(
            row["kcal100"], row["p100"], row["f100"], row["c100"], f"{row['name']} {row['key']}")
        if suspect in (0, 1) and row["suspect"] != suspect:
            continue
        items.append(row)
        if len(items) >= 200:
            break
    return {"items": items}


@app.post("/admin/api/kbju/{fid}")
def admin_kbju_edit(fid: int, body: KbjuEditIn, request: Request):
    """Правка оценки вручную: после неё считаем её проверенной и снимаем подозрение."""
    role = _need_admin(request, owner=True)
    if not accounts._q("SELECT id FROM ai_foods WHERE id=?", (fid,), one=True):
        raise HTTPException(404, "Оценка не найдена")
    data = body.model_dump(exclude_none=True)
    if "name" in data:
        data["name"] = re.sub(r"\s+", " ", str(data["name"])).strip()[:60]
        if not data["name"]:
            raise HTTPException(400, "Название не может быть пустым")
    if "grams" in data and not 5 <= float(data["grams"]) <= 1500:
        raise HTTPException(400, "Вес порции: от 5 до 1500 г")
    if "kcal100" in data and not 1 <= float(data["kcal100"]) <= 950:
        raise HTTPException(400, "Калории: от 1 до 950 на 100 г")
    p = float(data.get("p100", 0) or 0)
    f = float(data.get("f100", 0) or 0)
    c = float(data.get("c100", 0) or 0)
    if min(p, f, c) < 0 or p + f + c > 105:
        raise HTTPException(400, "БЖУ на 100 г: не больше 105 г вместе")
    sets, args = [], []
    for key in ("name", "grams", "kcal100", "p100", "f100", "c100", "label", "source"):
        if key in data:
            sets.append(f"{key}=?")
            args.append(data[key])
    if not sets:
        raise HTTPException(400, "Нет полей для правки")
    sets += ["verified=1", "suspect=0"]
    accounts._q(f"UPDATE ai_foods SET {', '.join(sets)} WHERE id=?", tuple(args + [fid]))
    accounts.admin_log(role, "kbju: правка", f"id={fid}, поля={', '.join(k for k in data if k != 'source')}")
    row = accounts._q(f"SELECT {_KBJU_COLS} FROM ai_foods WHERE id=?", (fid,), one=True)
    return {"ok": True, "item": _kbju_admin_row(row)}


@app.delete("/admin/api/kbju/{fid}")
def admin_kbju_del(fid: int, request: Request):
    role = _need_admin(request, owner=True)
    n = accounts._q("DELETE FROM ai_foods WHERE id=?", (fid,))
    if not n:
        raise HTTPException(404, "Оценка не найдена")
    accounts.admin_log(role, "kbju: удаление", f"id={fid}")
    return {"ok": True, "deleted": n}


@app.get("/admin/api/links")
def admin_links(request: Request, sort: str = "revenue", dir: str = "desc"):
    """Единая read-only таблица: метки, партнёры, промокоды. Партнёр видит только метки."""
    role = _need_admin(request)
    items = []
    for r in accounts.ref_stats():
        items.append({"type": "ref", "code": r["ref"], "percent": 0, "clicks": None,
                      "users": r["users"], "paid": r["paid_users"], "revenue": r["amount"],
                      "aggregate": bool(r.get("aggregate"))})
    if role == "owner":
        for p in partners.all_partners():
            s = partners.stats(p)
            items.append({"type": "partner", "code": p["code"], "percent": p["share"],
                          "clicks": s["clicks"], "users": s["users"], "paid": s["buyers"],
                          "revenue": s["gross"], "due": s["due"]})
        for s in accounts.promo_stats_detailed():
            items.append({"type": "promo", "code": s["code"], "percent": 0, "clicks": None,
                          "users": s["used"], "paid": s["paid_users"],
                          "revenue": s["revenue_rub"], "stars": s["revenue_stars"]})
    key = sort if sort in ("percent", "revenue", "paid", "users") else "revenue"
    reverse = dir != "asc"
    items.sort(key=lambda x: x.get(key) or 0, reverse=reverse)
    return {"items": items, "sort": key, "dir": "desc" if reverse else "asc"}


@app.get("/admin/api/partners")
def admin_partners(request: Request):
    """Партнёры с индивидуальным процентом. Только владелец: ссылки кабинетов и пароль — секрет."""
    _need_admin(request, owner=True)
    out = []
    for p in partners.all_partners():
        s = partners.stats(p)
        out.append({"code": p["code"], "share": p["share"], "owner_tg": p["owner_tg"],
                    "clicks": s["clicks"], "users": s["users"], "buyers": s["buyers"],
                    "gross": s["gross"], "due": s["due"], "stars_due": s["stars_due"],
                    "links": partners.links(p)})
    return {"items": out, "cabinet_password": config.PARTNER_PASSWORD}


@app.post("/admin/api/partner/{code}/share")
async def admin_partner_share(code: str, request: Request):
    """Сменить процент партнёра (только владелец). Новый процент считается по невыплаченному остатку."""
    role = _need_admin(request, owner=True)
    p = partners.get(code)
    if not p:
        raise HTTPException(404, "Партнёр не найден")
    try:
        body = await request.json()
        share = int(body["share"])
    except (ValueError, TypeError, KeyError, AttributeError):
        raise HTTPException(400, "Процент от 0 до 100")
    if not 0 <= share <= 100:
        raise HTTPException(400, "Процент от 0 до 100")
    partners.set_share(code, share)
    accounts.admin_log(role, "процент партнёра", f"{code}: {p['share']:g} → {share}")
    return {"ok": True, "share": share}


def _limits_spec(d: dict) -> str:
    parts = []
    for kind in plans.KINDS:
        if kind not in d:
            continue              # вида нет в форме: не затираем его значением по умолчанию
        raw = d.get(kind)
        n = raw[0] if isinstance(raw, (list, tuple)) else raw
        try:
            n = int(n)
        except (TypeError, ValueError):
            continue
        parts.append(f"{kind}={max(0, min(n, 1000))}/m")
    return ",".join(parts)


@app.post("/admin/api/settings")
async def admin_settings(request: Request):
    """Сохранить тарифы/лимиты/функции/промокоды — только владелец (партнёр видит, но не меняет)."""
    role = _need_admin(request, owner=True)
    try:
        body = await request.json()
        assert isinstance(body, dict)
    except (ValueError, AssertionError):
        raise HTTPException(400, "Неверный запрос")
    new: dict = {}
    promo_changed = False
    promo_rows: list = []
    try:
        if "stars_auto" in body:
            new["STARS_AUTO"] = bool(body["stars_auto"])
        if "price_ladder" in body:
            new["PRICE_LADDER"] = bool(body["price_ladder"])
        if "paywall" in body:
            new["PAYWALL_ENABLED"] = bool(body["paywall"])
        for key, name in (("daily_cap", "DAILY_GEN_CAP"), ("anon_cap", "DAILY_GEN_CAP_ANON"),
                          ("ip_cap", "WEB_IP_DAILY_GENS"), ("trial_days", "TRIAL_DAYS")):
            if key in body:
                new[name] = max(0, min(int(body[key]), 100000))
        if "partner_share" in body:
            new["PARTNER_SHARE_PCT"] = max(0, min(int(body["partner_share"]), 100))
        for plan, name in (("free", "LIMITS_FREE"), ("premium", "LIMITS_PREMIUM"), ("anon", "LIMITS_ANON")):
            if plan in (body.get("limits") or {}):
                new[name] = _limits_spec(body["limits"][plan])
        if "features" in body:
            new["PREMIUM_FEATURES"] = [f for f in body["features"] if f in plans.FEATURE_TITLES]
        if "rollout" in body:
            new["FEATURE_ROLLOUT"] = {k: v for k, v in (body["rollout"] or {}).items()
                                      if k in plans.NEW_FEATURES and v in plans.ROLLOUT_LEVELS}
        if "testers" in body:
            raw = body["testers"]
            ids = re.findall(r"-?\d{3,15}", raw if isinstance(raw, str) else " ".join(map(str, raw or [])))
            new["TESTER_IDS"] = sorted(set(ids))[:200]
        if "offers" in body:
            rows = []
            for o in body["offers"][:6]:
                key = re.sub(r"[^a-z0-9_]", "", str(o.get("key", "")).lower())[:16]
                days, rub, stars = int(o.get("days", 0)), int(o.get("rub", 0)), int(o.get("stars", 0))
                if key and 1 <= days <= 3650 and rub >= 0 and stars >= 0:
                    rows.append(f"{key}={days}:{rub}:{stars}")
            new["PREMIUM_PLANS"] = stars_rate.on_admin_save(",".join(rows))
            # Старая форма без price_ladder означает ручной ввод цен: расписание выключаем, иначе оно перекроет ввод.
            new["PRICE_LADDER"] = bool(body.get("price_ladder", False))
        if "promo" in body:
            promo_rows = []
            seen = set()
            existing = {p["code"]: p for p in accounts.promo_codes_all()}
            for code, v in (body["promo"] or {}).items():
                code = re.sub(r"[^A-Za-z0-9_-]", "", str(code)).upper()[:32]
                if not code or code in seen:
                    continue
                seen.add(code)
                prev = existing.get(code) or {}
                keep_max = prev.get("max_uses", 1)
                keep_valid = prev.get("valid_days", 0)
                if isinstance(v, dict):
                    days = v.get("days", 0)
                    max_uses = v.get("max_uses", keep_max)
                    valid_days = v.get("valid_days", keep_valid)
                elif isinstance(v, (list, tuple)):
                    vals = list(v)
                    days = vals[0] if vals else 0
                    if len(vals) >= 3:      # новая форма: дни, лимит, срок
                        max_uses, valid_days = vals[1], vals[2]
                    else:                   # старый формат (1–2 поля): меняем только дни
                        max_uses, valid_days = keep_max, keep_valid
                else:                       # старый формат: CODE=ДНИ
                    days = v
                    max_uses, valid_days = keep_max, keep_valid
                try:
                    days, max_uses, valid_days = int(days), int(max_uses), int(valid_days)
                except (TypeError, ValueError):
                    continue
                if 0 < days <= 365:
                    promo_rows.append({"code": code, "days": days,
                                       "max_uses": max(0, min(max_uses, 100000)),
                                       "valid_days": max(0, min(valid_days, 3650))})
            before_promo = {c: (p["days"], p["max_uses"], p["valid_days"]) for c, p in existing.items()}
            after_promo = {c["code"]: (c["days"], c["max_uses"], c["valid_days"]) for c in promo_rows}
            if before_promo != after_promo:
                accounts.promo_save(promo_rows, role)
                promo_changed = True
    except (TypeError, ValueError, AttributeError):
        raise HTTPException(400, "Проверьте значения — где-то не число")
    before = {k: plans.cfg(k) for k in new}
    diff = {k: v for k, v in new.items() if v != before[k]}
    if diff:
        accounts.settings_set(diff, role)
        accounts.admin_log(role, "настройки", "; ".join(f"{k}: {before[k]} → {v}" for k, v in diff.items()))
    plans.reload()
    changed = list(diff)
    if promo_changed:
        accounts.admin_log(role, "промокоды", f"кодов: {len(promo_rows)}")
        changed.append("PROMO")
    return {"ok": True, "changed": changed, "settings": _settings_view()}


class GrantIn(BaseModel):
    uid: int
    days: int = Field(ge=1, le=365)


@app.post("/admin/api/grant")
def admin_grant(body: GrantIn, request: Request):
    """Выдать подписку вручную (например, блогеру или в подарок) — по id в Telegram."""
    role = _need_admin(request, owner=True)
    until = accounts.grant_days(body.uid, body.days, f"admin:{role}")
    accounts.admin_log(role, "подписка вручную", f"{body.uid}: +{body.days} дн.")
    return {"until": until}


@app.get("/admin/api/feedback")
async def admin_feedback(request: Request):
    _need_admin(request, owner=True)      # сообщения людей видит только владелец
    return {"items": accounts.feedback_list(), "kinds": accounts.FEEDBACK_KINDS}


@app.post("/admin/api/feedback/{fid}/done")
async def admin_feedback_done(fid: int, request: Request):
    _need_admin(request, owner=True)
    accounts.feedback_done(fid)
    return {"ok": True}


@app.get("/admin/api/log")
def admin_log_view(request: Request):
    _need_admin(request)
    return {"items": accounts.admin_log_list(200)}


@app.post("/admin/api/ads")
async def admin_ad_add(request: Request, slot: str = FForm(...), title: str = FForm(""), url: str = FForm(...),
                       image: UploadFile = File(...)):
    role = _need_admin(request, owner=True)
    accounts.admin_log(role, "реклама: новый баннер", url[:200])
    if slot not in ("top", "inline"):
        raise HTTPException(400, "slot")
    if not re.match(r"^https?://", url):
        raise HTTPException(400, "Ссылка должна начинаться с http:// или https://")
    ext = {"image/png": "png", "image/jpeg": "jpg", "image/webp": "webp", "image/gif": "gif"}.get(image.content_type or "")
    if not ext:
        raise HTTPException(400, "Только png, jpg, webp или gif")
    blob = await image.read()
    if len(blob) > 1_500_000:
        raise HTTPException(400, "Файл больше 1,5 МБ")
    name = f"{secrets.token_hex(8)}.{ext}"
    (web_db.DATA_DIR / "uploads" / name).write_bytes(blob)
    with web_db.db() as c:
        c.execute("INSERT INTO ads(slot,title,image,url,active,created) VALUES(?,?,?,?,1,?)",
                  (slot, title[:120], name, url, time.time()))
    return {"ok": True}


@app.post("/admin/api/ads/{ad_id}/toggle")
def admin_ad_toggle(ad_id: int, request: Request):
    _need_admin(request, owner=True)
    with web_db.db() as c:
        c.execute("UPDATE ads SET active=1-active WHERE id=?", (ad_id,))
    return {"ok": True}


@app.delete("/admin/api/ads/{ad_id}")
def admin_ad_delete(ad_id: int, request: Request):
    _need_admin(request, owner=True)
    with web_db.db() as c:
        row = c.execute("SELECT image FROM ads WHERE id=?", (ad_id,)).fetchone()
        c.execute("DELETE FROM ads WHERE id=?", (ad_id,))
    if row:
        (web_db.DATA_DIR / "uploads" / row["image"]).unlink(missing_ok=True)
    return {"ok": True}


# ---------------- страницы ----------------

def _verify_meta() -> str:
    """Метатеги подтверждения прав на сайт для Яндекс Вебмастера и Google Search Console (коды — в .env)."""
    tags = []
    if config.YANDEX_VERIFICATION:
        tags.append(f'<meta name="yandex-verification" content="{escape(config.YANDEX_VERIFICATION)}">')
    if config.GOOGLE_SITE_VERIFICATION:
        tags.append(f'<meta name="google-site-verification" content="{escape(config.GOOGLE_SITE_VERIFICATION)}">')
    return "".join(tags)


@app.get("/")
def index():
    html = (BASE / "web" / "index.html").read_text(encoding="utf-8").replace("<!--VERIFY-->", _verify_meta(), 1)
    return HTMLResponse(html, headers={"Cache-Control": "no-cache"})


@app.head("/")
def index_head():
    """HEAD для аптайм-мониторов: без тела, заголовки как у GET (аудит 14.12.2026: было 405)."""
    return Response(headers={"Cache-Control": "no-cache"})


@app.get("/pitanie")
def seo_index():
    return HTMLResponse(seo_pages.render_index(_site()))


@app.get("/pitanie/{slug}")
def seo_page(slug: str):
    html = seo_pages.render_page(slug, _site())
    if html is None:
        raise HTTPException(404, "Страница не найдена")
    return HTMLResponse(html)


@app.get("/admin")
def admin_page():
    return FileResponse(BASE / "web" / "admin.html", media_type="text/html; charset=utf-8")


# PWA: «Добавить на главный экран» — манифест, service worker (должен лежать в корне, чтобы
# управлять всем сайтом) и иконки.
@app.get("/manifest.webmanifest")
def manifest():
    return FileResponse(BASE / "web" / "manifest.webmanifest", media_type="application/manifest+json")


@app.get("/sw.js")
def service_worker():
    return FileResponse(BASE / "web" / "sw.js", media_type="application/javascript",
                        headers={"Cache-Control": "no-cache", "Service-Worker-Allowed": "/"})


app.mount("/icons", StaticFiles(directory=BASE / "web" / "icons"), name="icons")


HEALTH_MIN_FREE_MB = 200       # меньше свободного места — сайт считается нездоровым (503)


def _health_problems() -> list[str]:
    """Быстрые проверки живого сайта: обе базы открываются на чтение, на диске есть место.

    Отвечает за секунды и ничего не пишет — только открывает базы в режиме «только чтение».
    """
    problems = []
    for name, path in (("база аккаунтов", accounts.DB_PATH), ("база сайта", web_db.DB_PATH)):
        if not Path(path).exists():
            problems.append(f"{name}: файла нет")
            continue
        try:
            conn = sqlite3.connect(path, timeout=2)
            try:
                conn.execute("SELECT 1").fetchone()
            finally:
                conn.close()
        except Exception as e:          # noqa: BLE001 — health не должен падать сам
            problems.append(f"{name}: {type(e).__name__}")
    try:
        free = shutil.disk_usage(BASE).free // (1024 * 1024)
        if free < HEALTH_MIN_FREE_MB:
            problems.append(f"мало места на диске: {free} МБ")
    except Exception as e:              # noqa: BLE001
        problems.append(f"диск: {type(e).__name__}")
    return problems


@app.get("/api/health")
def health():
    problems = _health_problems()
    if problems:
        return JSONResponse({"ok": False, "problems": problems}, status_code=503)
    return {"ok": True}


@app.head("/api/health")
def health_head():
    return Response(status_code=503 if _health_problems() else 200)


# ---------------- SEO / GEO: robots, sitemap, llms.txt ----------------

def _site() -> str:
    return (config.WEB_APP_URL or "https://menu.ymayaka.ru").rstrip("/")


@app.middleware("http")
async def _noindex_private(request: Request, call_next):
    resp = await call_next(request)
    if request.url.path.startswith(("/api", "/admin", "/go", "/uploads")):
        resp.headers["X-Robots-Tag"] = "noindex, nofollow"
    if request.url.path.startswith(("/api/", "/admin")) and "cache-control" not in resp.headers:
        resp.headers["Cache-Control"] = "no-store"          # личные ответы не оседают в кэше браузера и прокси (аудит 15.11.2026)
    resp.headers.setdefault("X-Content-Type-Options", "nosniff")
    resp.headers.setdefault("Referrer-Policy", "strict-origin-when-cross-origin")     # адрес страницы со ссылкой-ключом не уходит на чужие сайты
    return resp


@app.get("/robots.txt")
def robots():
    body = ("User-agent: *\nAllow: /\nDisallow: /api/\nDisallow: /admin\nDisallow: /go/\nDisallow: /uploads/\n\n"
            f"Sitemap: {_site()}/sitemap.xml\n")
    return Response(body, media_type="text/plain; charset=utf-8")


@app.get("/sitemap.xml")
def sitemap():
    lastmod = time.strftime("%Y-%m-%d", time.gmtime(max(
        (BASE / "web" / "index.html").stat().st_mtime, (BASE / "seo_pages.py").stat().st_mtime)))
    urls = [("/", "1.0")] + [(p, "0.8" if p != "/pitanie" else "0.6") for p in seo_pages.all_paths()]
    import seo_book
    try:
        urls += [("/recepty", "0.7")] + [(seo_book.path(r), "0.6") for r in seo_book.visible_rows()]
    except Exception:  # noqa: BLE001 — карта сайта не должна падать из-за книги
        logging.getLogger(__name__).exception("Рецепты книги не попали в карту сайта")
    rows = "".join(f"  <url><loc>{_site()}{p}</loc><lastmod>{lastmod}</lastmod><priority>{pr}</priority></url>\n"
                   for p, pr in urls)
    body = ('<?xml version="1.0" encoding="UTF-8"?>\n<urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9">\n'
            + rows + "</urlset>\n")
    return Response(body, media_type="application/xml")


@app.get("/llms.txt")
def llms():
    body = (
        "# Кухонный помощник\n\n"
        "> Русскоязычный веб-помощник по питанию: рецепты по кухне и продуктам, начать можно бесплатно и без регистрации; "
        "меню на день и план питания на 3 дня после бесплатного входа, калории и КБЖУ, список покупок; больше подборов и PDF — за поддержку проекта.\n\n"
        "## Возможности\n"
        "- Рецепт с калорийностью и КБЖУ на порцию, учитывает кухню (классическая, аюрведа, спорт и др.) и технику\n"
        "- Меню на день по приёмам пищи с общим списком покупок\n"
        "- План питания на 3 дня с единой корзиной продуктов и учётом остатков\n"
        "- Ссылки на поиск продуктов в Пятёрочке, ВкусВилле, Перекрёстке, Яндекс Лавке, Купере; "
        "корзина с ценами во ВкусВилле\n"
        "- Скачивание в PDF, добавление на главный экран телефона (PWA)\n"
        "- Есть Telegram-бот с теми же функциями\n\n"
        f"## Ссылки\n- [Приложение]({_site()}/)\n"
        + "".join(f"- [{p['h1']}]({_site()}/pitanie/{s}): {p['description']}\n" for s, p in seo_pages.PAGES.items())
    )
    return Response(body, media_type="text/plain; charset=utf-8")


class CartItem(BaseModel):
    name: str = Field(max_length=120)
    amount: str | int | float | None = ""


class CartIn(BaseModel):
    items: list[CartItem] = Field(max_length=60)


@app.post("/api/cart")
async def api_cart(body: CartIn, x_device: str | None = Header(default=None)):
    """Корзина ВкусВилла с ценами для списка продуктов (рецепт, день или план) — после выбора магазина."""
    dev_id = _dev(x_device)
    if not plans.has_feature(_uid(dev_id), "cart"):
        raise HTTPException(402, "Корзина с ценами открывается за поддержку проекта 💛")
    if web_db.count_today(dev_id, "cart") >= 30:
        raise HTTPException(429, "Слишком много запросов корзины — попробуйте завтра.")
    web_db.log_event(dev_id, "cart")
    amounts: dict[str, int] = {}
    for it in body.items:
        if isinstance(it.amount, (int, float)):
            grams = int(it.amount)
        else:
            parsed = amounts_from_recipe_text(f"Продукты:\n- {it.name} — {it.amount}")
            grams = next(iter(parsed.values()), 0)
        if grams > 0:
            key = it.name.strip().lower()
            amounts[key] = amounts.get(key, 0) + grams
    if not amounts:
        return {"text": "", "link": ""}
    priced = await build_priced_basket(amounts, "выбранные продукты")
    if not priced:
        return {"text": "", "link": ""}
    m = re.search(r"\]\((https?://[^)]+)\)", priced)
    text = re.sub(r"\[([^\]]+)\]\([^)]+\)", "", priced)
    text = re.sub(r"[*_`]", "", text)
    text = "\n".join(ln for ln in text.splitlines() if "Открыть корзину" not in ln)
    return {"text": text.strip(), "link": m.group(1) if m else ""}


class MissingIn(BaseModel):
    ctx: str = Field(pattern="^(recipe|day|week)$")
    items: list[str] = Field(min_length=1, max_length=20)
    text: str = Field("", max_length=20000)     # для рецепта — его текст
    excluded: str = Field("", max_length=500)    # что исключено в запросе (с устройства — на сервере не хранится)


@app.post("/api/missing")
async def api_missing(body: MissingIn, x_device: str | None = Header(default=None)):
    """«Нет каких-то продуктов в магазине»: ИИ заменяет их аналогами или переделывает рецепт / меню на день / план."""
    dev_id = _dev(x_device)
    cid = _cid(dev_id)
    names = missing_mod.clean_missing([i[:80] for i in body.items])
    if not names:
        raise HTTPException(400, "Укажите, каких продуктов нет")
    if body.ctx == "recipe" and not body.text.strip():
        raise HTTPException(400, "Нет текста рецепта")
    if body.ctx == "day" and not day_menu.has_menu(cid):
        raise HTTPException(404, "Меню на день не найдено")
    if body.ctx == "week" and not week_menu.has_plan(cid):
        raise HTTPException(404, "План не найден")
    sp = _spend(dev_id, "missing")

    async def work():
        if body.ctx == "recipe":
            text, terms = await missing_mod.adapt_recipe(body.text, names, body.excluded)
            return {"title": extract_dish_title(text) or "Рецепт", "text": text,
                    "shopping": _mark_home(dev_id, with_amounts(links_for(terms), amounts_from_recipe_text(text), text))}
        if body.ctx == "day":
            await missing_mod.rebuild_day(cid, names)
            terms = day_menu.get_shopping_terms(cid)
            shopping = with_amounts(links_for(terms), day_menu.get_shopping_amounts(cid))
            web_db.kv_set(f"dayshop:{cid}", json.dumps(shopping, ensure_ascii=False))
            return {"ok": True}
        mode = await missing_mod.adjust_plan(cid, names)
        return {"ok": True, "mode": mode}

    return _start_job(dev_id, work, sp)
