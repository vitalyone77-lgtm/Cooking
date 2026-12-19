"""
Конфигурация бота. Все секреты читаются из .env (см. .env.example).
"""
import datetime
import os
import re
from zoneinfo import ZoneInfo

from dotenv import load_dotenv

load_dotenv()

BOT_TOKEN = os.getenv("BOT_TOKEN", "")

# Основной режим LLM. По умолчанию DeepSeek — он даёт самый чистый русский и точные меры;
# Groq и бесплатные модели OpenRouter (OPENROUTER_FREE_MODELS) остаются резервом, если
# DeepSeek не ответил (см. ai.provider_chain). Явное значение deepseek | groq | openrouter
# ставит этого провайдера первым (отладка/ручной выбор).
LLM_PROVIDER = os.getenv("LLM_PROVIDER", "deepseek").lower()

DEEPSEEK_API_KEY = os.getenv("DEEPSEEK_API_KEY", "")
# "deepseek-chat"/"deepseek-reasoner" — старые имена, отключаются 24.07.2026, не используем.
# Текущее поколение (V4.1) — модель "deepseek-flash" с параметром thinking (enabled/disabled)
# в теле запроса; thinking по умолчанию ВКЛЮЧЁН, поэтому ai.py явно шлёт thinking:disabled,
# чтобы не тратить токены и время на скрытые рассуждения там, где они не нужны.
DEEPSEEK_MODEL = os.getenv("DEEPSEEK_MODEL", "deepseek-flash")
DEEPSEEK_URL = "https://api.deepseek.com/chat/completions"

GROQ_API_KEY = os.getenv("GROQ_API_KEY", "")
# llama-3.3-70b-versatile отключена в Groq (09.12.2026 отвечала 404 model_not_found).
# openai/gpt-oss-120b проверена живым запросом; gpt-oss-20b не годится — reasoning съедает ответ.
GROQ_MODEL = os.getenv("GROQ_MODEL", "openai/gpt-oss-120b")
GROQ_URL = "https://api.groq.com/openai/v1/chat/completions"

OPENROUTER_API_KEY = os.getenv("OPENROUTER_API_KEY", "")
# Бесплатные модели OpenRouter для режима auto: пробуются по порядку и стоят первыми в каскаде.
# Список проверен по GET https://openrouter.ai/api/v1/models и живыми запросами (09.12.2026):
# обе модели отвечают по-русски при reasoning: disabled. Меняется через .env без правки кода.
OPENROUTER_FREE_MODELS = [m.strip() for m in os.getenv(
    "OPENROUTER_FREE_MODELS",
    "nvidia/nemotron-3.5-lightning:free,nvidia/nemotron-3-ultra-550b-a55b:free",
).split(",") if m.strip()]
# Платная модель OpenRouter — только для явного LLM_PROVIDER=openrouter (в auto не используется).
OPENROUTER_MODEL = os.getenv("OPENROUTER_MODEL", "deepseek/deepseek-chat")
OPENROUTER_URL = "https://openrouter.ai/api/v1/chat/completions"

# Сколько результатов веб-поиска брать для анализа
SEARCH_RESULTS_COUNT = 5

# "Меню на несколько дней" — пилот на 3 дня (см. week_menu.py), чтобы проверить, как
# работает идея с продуктовой корзиной + генерацией по дням, прежде чем расширять до недели.
WEEK_MENU_DAYS = 3

# Tavily (tavily.com) — основной поиск в интернете, платный API без скрейпинга и без
# рейтлимитов, в отличие от DuckDuckGo (который используется как резерв, если ключ
# не задан или Tavily недоступен).
TAVILY_API_KEY = os.getenv("TAVILY_API_KEY", "")
# Платный резервный поиск DeepSeek (тот же ключ DEEPSEEK_API_KEY) — только когда Tavily и DuckDuckGo пусты
DEEPSEEK_SEARCH_ENABLED = os.getenv("DEEPSEEK_SEARCH_ENABLED", "true").lower() == "true"

# Напоминание "что приготовить завтра"
REMINDER_ENABLED = os.getenv("REMINDER_ENABLED", "true").lower() == "true"

def _env_num(name: str, default, kind=int):
    """Число из .env, не роняя запуск из-за опечатки: пусто, «40s», «14  # комментарий» — берём число или значение по умолчанию
    и пишем предупреждение (аудит 15.11.2026: ошибка в одной строке .env не давала запуститься боту и сайту)."""
    raw = (os.getenv(name) or "").split("#", 1)[0].strip()
    if not raw:
        return kind(default)
    try:
        return kind(raw)
    except ValueError:
        m = re.match(r"-?\d+(?:[.,]\d+)?", raw)
        val = kind(float(m.group(0).replace(",", "."))) if m else kind(default)
        import logging
        logging.getLogger(__name__).warning("В .env %s=%r — не число, беру %s", name, raw, val)
        return val

REMINDER_HOUR = _env_num("REMINDER_HOUR", 14, int)
REMINDER_MINUTE = _env_num("REMINDER_MINUTE", 0, int)
REMINDER_TIMEZONE = os.getenv("REMINDER_TIMEZONE", "Europe/Moscow")


def now_local() -> datetime.datetime:
    """Текущее время в часовом поясе проекта (MSK), а не сервера.

    Раньше границы дня брались из локального времени процесса: на сервере это совпадало,
    но при смене TZ поехали бы дневник, лимиты ИИ и недельные задания (аудит 14.12.2026).
    """
    return datetime.datetime.now(ZoneInfo(REMINDER_TIMEZONE))


def today_local() -> datetime.date:
    """Сегодняшняя дата в часовом поясе проекта."""
    return now_local().date()

# ---------------------------------------------------------------------------
# Магазины (пакет stores/)
# ---------------------------------------------------------------------------
# Шаблоны ссылок на поиск товара в магазине. {q} — url-кодированный запрос.
# Ссылки на Лавку и Купер НЕ проверены (сайты закрыты от автоматических запросов) —
# если ссылка не открывает поиск, поправь шаблон здесь или через .env, код менять не нужно.
STORE_URL_FIVEKA = os.getenv("STORE_URL_FIVEKA", "https://5ka.ru/search/?text={q}")
STORE_URL_VKUSVILL = os.getenv("STORE_URL_VKUSVILL", "https://vkusvill.ru/search/?q={q}")
STORE_URL_LAVKA = os.getenv("STORE_URL_LAVKA", "https://lavka.yandex.ru/search?text={q}")
STORE_URL_PEREKRESTOK = os.getenv("STORE_URL_PEREKRESTOK", "https://www.perekrestok.ru/cat/search?search={q}")
STORE_URL_KUPER = os.getenv("STORE_URL_KUPER", "https://web.kuper.ru/multisearch?q={q}")

# ВкусВилл: официальный (экспериментальный) MCP-сервер — единственный магазин, у которого
# бот получает реальные цены и собирает ссылку-корзину. Без ключей.
VKUSVILL_PRICES_ENABLED = os.getenv("VKUSVILL_PRICES_ENABLED", "true").lower() == "true"
VKUSVILL_MCP_URLS = [
    u.strip() for u in os.getenv(
        "VKUSVILL_MCP_URL", "https://mcp.vkusvill.ru/mcp,https://mcp001.vkusvill.ru/mcp"
    ).split(",") if u.strip()
]
VKUSVILL_MCP_API_KEY = os.getenv("VKUSVILL_MCP_API_KEY", "")
# Общий лимит времени на подсчёт цен корзины (секунды) — дальше показываем только ссылки
STORE_PRICES_TIMEOUT = _env_num("STORE_PRICES_TIMEOUT", 40, float)

# ---------------------------------------------------------------------------
# Веб-версия (web_api.py + web/index.html) — работает на своём поддомене, см. DEPLOY_WEB.md
# ---------------------------------------------------------------------------
WEB_SECRET = os.getenv("WEB_SECRET", "")               # подпись cookie админки (/admin)
YANDEX_VERIFICATION = os.getenv("YANDEX_VERIFICATION", "")              # код из Яндекс Вебмастера
GOOGLE_SITE_VERIFICATION = os.getenv("GOOGLE_SITE_VERIFICATION", "")    # код из Google Search Console
WEB_APP_URL = os.getenv("WEB_APP_URL", "")             # например https://menu.ymayaka.ru
# Локальный адрес сайта для сторожа в боте (alerts._check_web): если сайт завис или у него
# не открывается база, бот предупредит владельца. Порт тот же, что у cooking-web.
WEB_HEALTH_URL = os.getenv("WEB_HEALTH_URL", "http://127.0.0.1:8101/api/health")
# УСТАРЕЛО (схема «страница на Тильде + API») — нигде не используется, можно удалить из .env
WEB_ALLOWED_ORIGINS = [
    o.strip() for o in os.getenv("WEB_ALLOWED_ORIGINS", WEB_APP_URL).split(",") if o.strip()
]

# Автономная веб-версия (web_api.py отдаёт и страницу, и API)
ADMIN_PASSWORD = os.getenv("ADMIN_PASSWORD", "")            # пароль входа в /admin
WEB_LIMIT_RECIPE = _env_num("WEB_LIMIT_RECIPE", 3, int)     # блюд в сутки на устройство (веб)
WEB_LIMIT_DAYMENU = _env_num("WEB_LIMIT_DAYMENU", 1, int)   # меню на день в сутки
WEB_LIMIT_MISSING = _env_num("WEB_LIMIT_MISSING", 5, int)   # замен «нет таких-то продуктов» в сутки
WEB_LIMIT_WEEK = _env_num("WEB_LIMIT_WEEK", 1, int)         # планов на 3 дня за 3 календарных дня
# Общий потолок генераций ИИ в сутки (МСК) на весь проект — бот + сайт + напоминания. 0 — без потолка.
DAILY_GEN_CAP = _env_num("DAILY_GEN_CAP", 500, int)
# Напоминания — только тем, кто пропал: через сколько дней тишины каждое следующее («4,6» — первое через 4 дня
# без визитов, второе ещё через 6; дальше молчим, пока человек не зайдёт снова)
REMINDER_GAPS = [int(x) for x in os.getenv("REMINDER_GAPS", "4,6").split(",") if x.strip()]
# Отдельный дневной запас для сайта БЕЗ входа через Telegram (внутри общего потолка): накрутка через новые
# устройства не может съесть запас пользователей Telegram и подписчиков
DAILY_GEN_CAP_ANON = _env_num("DAILY_GEN_CAP_ANON", 150, int)
# Генераций в сутки с одного IP для сайта без входа (сколько бы устройств с него ни создали)
WEB_IP_DAILY_GENS = _env_num("WEB_IP_DAILY_GENS", 40, int)   # у мобильных операторов за одним IP много людей

# ---------------------------------------------------------------------------
# Подписка (plans.py). Пока PAYWALL_ENABLED=false — у всех лимиты LIMITS_OPEN, как раньше.
# Месячные лимиты: «вид=сколько/m» (m — календарный месяц по Москве, сброс 1-го числа 00:00 МСК).
# Старые строки «вид=сколько/дней» планы больше не понимают: для недостающих видов берутся
# значения из MONTHLY_LIMITS.
# ---------------------------------------------------------------------------
PAYWALL_ENABLED = os.getenv("PAYWALL_ENABLED", "false").lower() == "true"
# Утверждено владельцем 19.12.2026: «Повар» укладывается в ≤100 ₽/мес себестоимости (худший случай
# по GEN_COST_RUB: ~93 ₽ с напоминаниями), у бесплатного функции 1–2 раза в неделю, рецепты — 20/мес.
MONTHLY_LIMITS = {
    "open": "recipe=90/m,daymenu=30/m,week=10/m,missing=150/m,photo=150/m,label=90/m,voice=120/m,foodai=300/m",
    "free": "recipe=20/m,daymenu=8/m,week=4/m,missing=8/m,photo=8/m,label=8/m,voice=8/m,foodai=8/m",
    "premium": "recipe=100/m,daymenu=12/m,week=10/m,missing=30/m,photo=30/m,label=20/m,voice=50/m,foodai=200/m",
    "anon": "recipe=1/m,daymenu=0/m,week=0/m,missing=1/m,photo=1/m,label=0/m,voice=0/m,foodai=0/m",
}
LIMITS_OPEN = os.getenv("LIMITS_OPEN", MONTHLY_LIMITS["open"])
LIMITS_FREE = os.getenv("LIMITS_FREE", MONTHLY_LIMITS["free"])
LIMITS_PREMIUM = os.getenv("LIMITS_PREMIUM", MONTHLY_LIMITS["premium"])
LIMITS_ANON = os.getenv("LIMITS_ANON", MONTHLY_LIMITS["anon"])   # сайт без входа
# Функции только для подписки (при PAYWALL_ENABLED): memory (полка - продукты, которые уже есть дома), pdf, cart (корзина ВкусВилла с ценами), tailor («Под меня»), mylist (свой список покупок), kbju (КБЖУ-справка)
PREMIUM_FEATURES = [x.strip() for x in os.getenv("PREMIUM_FEATURES", "memory,pdf,cart,tailor,mylist,kbju").split(",") if x.strip()]
# Новые функции — кому включены: off (никому), testers (только тестировщикам), premium (подписке), all (всем).
# voice — голосовой ввод, photo_recipe — рецепт по фото холодильника, photo_shelf — полка по фото.
# Фото-функции открыты всем: бесплатный лимит 1/день и бонус за поддержку до 5/день должны работать у всех.
FEATURE_ROLLOUT = os.getenv("FEATURE_ROLLOUT", "voice=testers,photo_recipe=all,photo_shelf=all")
# Тестировщики: Telegram id через запятую — им видны функции в режиме testers и полный доступ при подписке
TESTER_IDS = [x.strip() for x in os.getenv("TESTER_IDS", "").split(",") if x.strip().lstrip("-").isdigit()]
VISION_MODEL = os.getenv("VISION_MODEL", "deepseek-v4-flash-vision-exp")   # DeepSeek с картинками
STT_MODEL = os.getenv("STT_MODEL", "whisper-large-v3-turbo")              # распознавание голоса (Groq)
VOICE_DAILY = _env_num("VOICE_DAILY", 30, int)                          # устарело: голос теперь в месячном лимите voice
TRIAL_DAYS = _env_num("TRIAL_DAYS", 7, int)     # пробный полный доступ — включается сам при первом упоре в лимит
# Тарифы: имя=дни:цена_в_рублях:цена_в_звёздах. При PRICE_LADDER=true цены берутся из расписания
# plans.PRICE_STAGES, а эти значения — ручной запасной вариант (админка может выключить расписание).
PREMIUM_PLANS = os.getenv("PREMIUM_PLANS", "month=30:99:65,year=365:790:525")
PRICE_LADDER = os.getenv("PRICE_LADDER", "true").lower() == "true"
# Скрытая защита себестоимости (fair-use). С переходом на месячные лимиты личные потолки
# FREE_TEXT_MONTH/FREE_PHOTO_MONTH/PREMIUM_TEXT_DAILY/PREMIUM_PHOTO_MONTH не используются;
# остаются PREMIUM_TEXT_MONTH (дешёвый каскад после 100 текстовых) и FREE_MONTHLY_POOL.
PREMIUM_TEXT_MONTH = _env_num("PREMIUM_TEXT_MONTH", 100, int)      # текстовых подборов в месяц на основном приоритете
PREMIUM_PHOTO_MONTH = _env_num("PREMIUM_PHOTO_MONTH", 20, int)     # устарело (не используется)
PREMIUM_TEXT_DAILY = _env_num("PREMIUM_TEXT_DAILY", 3, int)        # устарело (не используется)
FREE_TEXT_MONTH = _env_num("FREE_TEXT_MONTH", 25, int)             # устарело (не используется)
FREE_PHOTO_MONTH = _env_num("FREE_PHOTO_MONTH", 5, int)            # устарело (не используется)
FREE_MONTHLY_POOL = _env_num("FREE_MONTHLY_POOL", 1500, int)       # общий месячный запас бесплатных генераций проекта
# Оплата: Telegram Stars работают без договора; рубли — через платёжный сервис (данные пришлют позже):
# PAYMENT_PROVIDER_TOKEN — токен из @BotFather → Payments (ЮKassa и др.) для счёта прямо в боте;
PAYMENT_STARS_ENABLED = os.getenv("PAYMENT_STARS_ENABLED", "true").lower() == "true"
PAYMENT_PROVIDER_TOKEN = os.getenv("PAYMENT_PROVIDER_TOKEN", "")
# PayAnyWay (Монета): номер бизнес-счёта и «код проверки целостности данных» из кабинета (код только в .env, в git и в чат не попадает)
PAYANYWAY_MNT_ID = os.getenv("PAYANYWAY_MNT_ID", "").strip()
PAYANYWAY_CODE = os.getenv("PAYANYWAY_CODE", "").strip()
PAYANYWAY_URL = os.getenv("PAYANYWAY_URL", "https://www.payanyway.ru/assistant.htm")
# Реквизиты продавца для страницы /oplata (требование платёжного сервиса): только в .env на сервере
SELLER_NAME = os.getenv("SELLER_NAME", "").strip()
SELLER_INN = os.getenv("SELLER_INN", "").strip()
SELLER_PHONE = os.getenv("SELLER_PHONE", "").strip()
SELLER_EMAIL = os.getenv("SELLER_EMAIL", "").strip()
STARS_AUTO = os.getenv("STARS_AUTO", "false").lower() == "true"    # цену в звёздах считать от рублей по курсу ЦБ (stars_rate.py); по умолчанию выключено: звёзды фиксированы в расписании
STAR_USD = _env_num("STAR_USD", 0.013, float)                    # сколько долларов получаем за звезду при выводе
PAYANYWAY_CHECK_RUB = _env_num("PAYANYWAY_CHECK_RUB", 0, int)   # служебный тариф для проверки новой платёжки настоящими деньгами: 0 — нет его ни у кого
PAYANYWAY_SIGN_FORM = os.getenv("PAYANYWAY_SIGN_FORM", "1")   # 0 — не подписывать форму оплаты (на счёте самозанятого подпись формы не включена, с подписью Монета отвечает «Неправильная подпись»)
PAYANYWAY_TEST = os.getenv("PAYANYWAY_TEST", "1")          # 1 — тестовый режим (по умолчанию), 0 — боевой: включить, когда проверено
# Кому из Telegram приходят тревоги (потолок, баланс DeepSeek) и кто может /grant: id через запятую
ADMIN_TG_IDS = [int(x) for x in os.getenv("ADMIN_TG_IDS", "").replace(" ", "").split(",") if x.strip().lstrip("-").isdigit()]
BOT_USERNAME = os.getenv("BOT_USERNAME", "Cookingvkusno_bot")
# Вход партнёра (блогера) в админку: статистика, деньги, цены, лимиты, функции подписки, промокоды
# «Рецепт дня» в сообщество ВКонтакте и Telegram-канал (social.py). Ключи только в .env на сервере.
VK_GROUP_ID = (os.getenv("VK_GROUP_ID", "") or "").strip()       # число-ID или короткий адрес сообщества (kbzum), можно ссылкой
VK_GROUP_TOKEN = os.getenv("VK_GROUP_TOKEN", "")                 # ключ доступа сообщества с правом на стену
VK_API_VERSION = os.getenv("VK_API_VERSION", "5.199")
VK_API_URL = os.getenv("VK_API_URL", "https://api.vk.com")
# Вход на сайте через VK ID (для тех, у кого Telegram не открывается без VPN). ID приложения не секретный; защищённый ключ не нужен:
# виджет обменивает код в браузере, а сервер проверяет токен запросом к VK.
BOOK_REPEAT_DAYS = _env_num("BOOK_REPEAT_DAYS", 14, int)     # один и тот же рецепт из книги одному человеку не чаще, чем раз в столько дней
VK_CLIENT_ID = os.getenv("VK_CLIENT_ID", "54875605")
VK_ID_API_URL = os.getenv("VK_ID_API_URL", "https://id.vk.ru")      # вход ВК живёт на vk.ru: с id.vk.com телефон не видит сессию и ходит по кругу
VK_LOGIN = os.getenv("VK_LOGIN", "true").strip().lower() not in ("0", "false", "no", "off")
TG_CHANNEL_ID = os.getenv("TG_CHANNEL_ID", "")                   # @имя_канала или число; бот должен быть админом канала
SOCIAL_AUTOPOST = os.getenv("SOCIAL_AUTOPOST", "false").lower() == "true"   # false: только вручную через /postvk
SOCIAL_POST_HOUR = _env_num("SOCIAL_POST_HOUR", 9, int)
SOCIAL_POST_MINUTE = _env_num("SOCIAL_POST_MINUTE", 30, int)
SOCIAL_FEATURE_DAY = os.getenv("SOCIAL_FEATURE_DAY", "wed")       # пост о функции раз в неделю, между рецептами дня
SOCIAL_FEATURE_HOUR = _env_num("SOCIAL_FEATURE_HOUR", 18, int)
# Картинки блюд для книги рецептов и Telegram (images.py). Для ВК всегда рисуется фирменная карточка (cards.py).
# Чем делать картинку: card (фирменная карточка рецепта, бесплатно, по умолчанию), free (pollinations.ai, как в autobot),
# leonardo (платный) или off. Если free или leonardo не справились, берётся карточка
IMAGE_PROVIDER = os.getenv("IMAGE_PROVIDER", "card").strip().lower()
# Картинка для Telegram-КАНАЛА отдельно: free (сгенерированная pollinations.ai, при сбое карточка), leonardo или card. Бот и ВК это не меняет
TG_IMAGE_PROVIDER = os.getenv("TG_IMAGE_PROVIDER", "free").strip().lower()
FREE_IMAGE_MODEL = os.getenv("FREE_IMAGE_MODEL", "flux")
CF_ACCOUNT_ID = os.getenv("CF_ACCOUNT_ID", "").strip()          # Cloudflare Workers AI (бесплатный дневной лимит): TG_IMAGE_PROVIDER=cloudflare
CF_API_TOKEN = os.getenv("CF_API_TOKEN", "").strip()
POLLINATIONS_KEY = os.getenv("POLLINATIONS_KEY", "")           # необязательно: ключ аккаунта pollinations снимает лимиты
LEONARDO_API_KEY = os.getenv("LEONARDO_API_KEY", "")
LEONARDO_MODEL_ID = os.getenv("LEONARDO_MODEL_ID", "7b592283-e8a7-4c5a-9ba6-d18c31f258b9")
RECIPE_IMAGE_SIZE = _env_num("RECIPE_IMAGE_SIZE", 768, int)
_si = os.getenv("SOCIAL_IMAGES", "").strip().lower()      # пусто: карточка сразу вместе с черновиком /postvk
SOCIAL_IMAGES = (_si == "true") if _si else IMAGE_PROVIDER in ("card", "free")
# Как картинка попадает в запись ВК: link (ссылка на страницу рецепта, ВК показывает превью-карточку; работает с ключом сообщества)
# или upload (загрузка фото в ВК, нужен ПОЛЬЗОВАТЕЛЬСКИЙ ключ: ключ сообщества получает отказ, код 27)
VK_IMAGE_MODE = os.getenv("VK_IMAGE_MODE", "link").strip().lower()
# Постоянные картинки направлений из альбома сообщества: zavtrak=457239028,obed=457239029 (см. design/vk/sections)
VK_SECTION_PHOTOS = os.getenv("VK_SECTION_PHOTOS", "").strip()
VK_PHOTO_TOKEN = os.getenv("VK_PHOTO_TOKEN", "").strip()      # ключ пользователя с правом photos: только для загрузки фото на стену (ключу сообщества ВК это запрещает)
PROMO_CARDS_DIR = os.getenv("PROMO_CARDS_DIR", "promo_cards").strip()   # папка для набора /promocards и scripts/make_promo_cards.py
PARTNER_PASSWORD = os.getenv("PARTNER_PASSWORD", "")
PARTNER_SHARE_PCT = _env_num("PARTNER_SHARE_PCT", 50, int)     # доля партнёра от выручки, %
DEEPSEEK_BALANCE_ALERT_USD = _env_num("DEEPSEEK_BALANCE_ALERT_USD", 3, float)
WEB_DAILY_LIMIT = _env_num("WEB_DAILY_LIMIT", 12, int)   # генераций в сутки на одно устройство
WEB_DATA_DIR = os.getenv("WEB_DATA_DIR", "web_data")        # база и данные веба (отдельно от бота)
