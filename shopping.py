"""
Разбор технических строк из ответов LLM и ссылки на поиск продуктов в магазинах
(Пятёрочка, ВкусВилл, Перекрёсток, Яндекс Лавка, Купер — см. пакет stores/).
"""
import re

from stores.links import search_url, short_name, full_name
from stores.prefs import get_enabled
from stores.units import is_pieces

# запятая-разделитель, но не десятичная («молоко 1,5%»)
_COMMA_RE = re.compile(r",(?![0-9])")

# [*_]* до и после ключевого слова — ИИ иногда оформляет служебную строку жирным ("**БАЗОВЫЕ_ПРОДУКТЫ:**
# курица=500"), без этого вся строка не находилась вообще: остатки плана питания не списывались, а
# "ПРОДУКТЫ_СПИСОК" с жирным не давал ссылок на магазины (баг от 2026-11-12).
SEARCH_TERMS_RE = re.compile(r"[*_]*ПРОДУКТЫ_СПИСОК[*_]*:\s*[*_]*(.+)", re.IGNORECASE)
DISH_TITLE_RE = re.compile(r"^\s*🍽\s*(.+)$", re.MULTILINE)
BASE_PRODUCTS_RE = re.compile(r"[*_]*БАЗОВЫЕ_ПРОДУКТЫ[*_]*:\s*[*_]*(.+)", re.IGNORECASE)
USED_BASE_RE = re.compile(r"[*_]*ИСПОЛЬЗОВАНО_БАЗОВЫЕ[*_]*:\s*[*_]*(.+)", re.IGNORECASE)


def extract_dish_title(recipe_text: str) -> str:
    """Достаёт название блюда из первой строки рецепта (после эмодзи 🍽)."""
    match = DISH_TITLE_RE.search(recipe_text)
    return match.group(1).strip() if match else ""


_PRODUCTS_HEADER_RE = re.compile(r"^\s*[*_]*Продукты[*_]*:?[*_]*\s*$", re.IGNORECASE | re.MULTILINE)
_BULLET_RE = re.compile(r"^[-•–*]\s+")


def _terms_from_products_section(text: str) -> list[str]:
    """
    Запасной разбор: если ИИ пропустил служебную строку «ПРОДУКТЫ_СПИСОК», берём названия
    из раздела «Продукты:» самого рецепта (до тире с количеством, без скобок). Лучше ссылки
    по названиям из рецепта, чем пустой список покупок.
    """
    header = _PRODUCTS_HEADER_RE.search(text)
    if not header:
        return []
    terms: list[str] = []
    seen: set[str] = set()
    for line in text[header.end():].splitlines():
        s = line.strip()
        if not s:
            if terms:
                break
            continue
        if not _BULLET_RE.match(s):
            break  # начался следующий раздел («Инструкция» и т.п.)
        item = _BULLET_RE.sub("", s)
        item = re.sub(r"\([^)]*\)", "", item)
        item = re.split(r"\s[—–-]\s", item, maxsplit=1)[0]
        for part in _COMMA_RE.split(item):
            name = part.strip(" .*_`")
            if name and name.lower() not in seen:
                seen.add(name.lower())
                terms.append(name)
    return terms[:30]


def _same_item(a: str, b: str) -> bool:
    """«масло» и «масло сливочное» — один продукт, «соль» и «фасоль» — нет (целые слова, не часть слова)."""
    w = r"(?<![а-яёa-z])%s(?![а-яёa-z])"
    return a == b or bool(re.search(w % re.escape(a), b)) or bool(re.search(w % re.escape(b), a))


def extract_shopping_terms(recipe_text: str) -> tuple[str, list[str]]:
    clean, terms = _extract_shopping_terms(recipe_text)
    clean, added = add_forgotten_ingredients(clean)
    for t in added:
        tl = t.lower()
        # Раньше сравнивалось только ПЕРВОЕ слово ("масло" у "масло растительное" совпадало с "масло
        # сливочное" и считалось тем же продуктом — второй не попадал в список). Теперь это
        # полноценное вхождение подстроки в любую сторону, а не только по первому слову (2026-11-12).
        if not any(_same_item(tl, x.lower()) for x in terms):
            terms.append(t)
    return clean, terms


def _extract_shopping_terms(recipe_text: str) -> tuple[str, list[str]]:
    """
    Ищет в тексте рецепта техническую строку "ПРОДУКТЫ_СПИСОК: ...", убирает её
    из текста и возвращает (очищенный_текст, список_продуктов). Если строки нет —
    продукты берутся из раздела «Продукты:» рецепта.
    """
    match = SEARCH_TERMS_RE.search(recipe_text)
    if not match:
        return recipe_text.strip(), _terms_from_products_section(recipe_text)

    terms_raw = match.group(1)
    terms = [t.strip(" .") for t in _COMMA_RE.split(terms_raw) if t.strip(" .")]

    clean_text = recipe_text[:match.start()].rstrip()
    if not clean_text:
        # ИИ вывел техническую строку без самого рецепта (редкий сбой формата) —
        # лучше показать пользователю хоть что-то, чем пустое сообщение.
        clean_text = recipe_text.strip()
    return clean_text, terms


_KV_AMOUNT_RE = re.compile(r"(\d+(?:[.,]\d+)?)\s*(кг|г|л|мл|шт)?", re.IGNORECASE)


def _parse_kv_amounts(raw: str) -> dict[str, int]:
    """Разбирает 'продукт1=число, продукт2=число, ...' в {продукт: целое_число в граммах/мл/штуках}.

    Раньше (до 2026-11-12) из значения выбрасывались ВСЕ не-цифры, включая разделитель десятичных —
    «1,5 кг» превращалось в 15 (а должно быть 1500 г): модель иногда пишет дробное число с единицей,
    хотя её просят отдавать целые граммы/мл/штуки. Теперь десятичная часть и кг/л учитываются."""
    result: dict[str, int] = {}
    raw = re.sub(r"(?<=\d)[ \u00a0\u202f](?=\d{3}(?!\d))", "", raw or "")       # «1 200» — это 1200
    for part in re.split(r",(?![0-9])|;", raw):                                  # «;» тоже разделитель (терялись продукты)
        part = part.strip()
        if not part or not re.search(r"[=:]", part):
            continue
        name, _, value = part.partition("=") if "=" in part else part.partition(":")
        name = re.sub(r"[*_]", "", name).strip(" .").lower()   # markdown-обёртка маркера (2026-11-12)
        m = _KV_AMOUNT_RE.search(value)
        if not (name and m):
            continue
        num = float(m.group(1).replace(",", "."))
        if (m.group(2) or "").lower() in ("кг", "л"):
            num *= 1000
        if num > 0:
            result[name] = round(num)
    return result


def extract_base_products(basket_text: str) -> tuple[str, dict[str, int]]:
    """
    Для "Меню на несколько дней": ищет техническую строку "БАЗОВЫЕ_ПРОДУКТЫ: продукт=число, ...",
    убирает её из текста (пользователь её не должен видеть) и возвращает остальное вместе с
    {продукт: количество} для учёта остатков.
    """
    match = BASE_PRODUCTS_RE.search(basket_text)
    if not match:
        return basket_text.strip(), {}

    products = _parse_kv_amounts(match.group(1))
    clean_text = (basket_text[:match.start()] + basket_text[match.end():]).strip()
    clean_text = re.sub(r"\n{3,}", "\n\n", clean_text)
    if not clean_text:
        clean_text = basket_text.strip()
    return clean_text, products


def extract_used_base_products(block_text: str) -> dict[str, int]:
    """Разбирает служебный блок 'ИСПОЛЬЗОВАНО_БАЗОВЫЕ: продукт=число, ...' в словарь расхода."""
    match = USED_BASE_RE.search(block_text)
    if not match:
        return {}
    return _parse_kv_amounts(match.group(1))


def build_five_ka_link(term: str) -> str:
    return search_url("fiveka", term)


# ---------- отделы магазина ----------

DEPARTMENTS = [
    "🥬 Овощи, фрукты и зелень",
    "🥩 Мясо, птица, рыба и яйца",
    "🥛 Молочные продукты и сыр",
    "🌾 Крупы, макароны, мука и хлеб",
    "🫙 Масла, соусы, специи и бакалея",
    "🧊 Заморозка",
    "📦 Прочее",
]
OTHER = DEPARTMENTS[-1]

# Порядок важен: «замороженные овощи» — заморозка, «томатная паста» — бакалея,
# «паста» — крупы/макароны, «паста том ям» — прочее, «болгарский перец» — овощи.
_DEPARTMENT_RULES = [
    ("🧊 Заморозка", r"заморо[зж]\w*|ледян\w*|(?<![а-яё])лёд(?![а-яё])|(?<![а-яё])льд\w*|пельмен\w*|"
                     r"вареник\w*|манты|хинкали|наггетс\w*|блинчик\w*|мороженое|мороженн\w*"),
    # составные пасты — не макароны: тайская/мисо/карри и зубная
    ("📦 Прочее", r"паст\w*\s+том\s+ям|том\s+ям\s+паст\w*|паст\w*\s+мисо|мисо\s+паст\w*|"
                  r"паст\w*\s+карри|карри\s+паст\w*|зубн\w*\s+паст\w*"),
    # сливочное масло — молочное, хотя в слове «масло» есть бакалея
    ("🥛 Молочные продукты и сыр", r"сливочн\w*\s+масл\w*|масл\w*\s+сливочн\w*|"
                                   r"топлён\w*\s+масл\w*|масл\w*\s+топлён\w*"),
    # болгарский/сладкий/чили — свежие овощи, а «перец» без уточнения — специя
    ("🥬 Овощи, фрукты и зелень", r"перец\s+болгар\w*|болгарск\w*\s+перец|перец\s+сладк\w*|"
                                  r"сладк\w*\s+перец|перец\s+чили|чили\s+перец|"
                                  r"баклажан\w*\s+икр\w*|икр\w*\s+баклажан\w*"),
    ("🫙 Масла, соусы, специи и бакалея",
     r"масл\w*|соус\w*|кетчуп\w*|майонез\w*|горчиц\w*|уксус\w*|(?<![а-яё])сол[ьи](?![а-яё])|сахар\w*|"
     r"перец\w*|специ\w*|приправ\w*|корица|паприк\w*|куркум\w*|лавров\w*|дрожж\w*|сода|разрыхл\w*|"
     r"какао|кофе|чай|мёд|(?<![а-яё])мед(?![а-яё])|орех\w*|изюм\w*|кураг\w*|чернослив\w*|ванил\w*|"
     r"консерв\w*|томатн\w*\s+паст\w*|паст\w*\s+томатн\w*|арахисов\w*\s+паст\w*|"
     r"орехов\w*\s+паст\w*|шоколадн\w*\s+паст\w*|сырн\w*\s+паст\w*|паштет\w*|протеин\w*|сироп\w*|"
     r"джем\w*|варень\w*|шоколад\w*|конфет\w*|печень(?:е|я|ю|ем)(?![а-яё])|печенек|вафл\w*|"
     r"пряник\w*|сушк\w*|баранк\w*|семечк\w*|кунжут\w*|(?<![а-яё])мак(?![а-яё])|бульонн\w*|"
     r"кубик\w*|(?<![а-яё])сок(?![а-яё])|соки|газиров\w*|нектар\w*|морс\w*|квас\w*|вино|пиво"),
    ("🥛 Молочные продукты и сыр",
     r"молок\w*|молочн\w*|кефир\w*|йогурт\w*|сметан\w*|творог\w*|сыр\w*|сливк\w*|простокваш\w*|"
     r"ряженк\w*|айран\w*|брынз\w*|моцарелл\w*|пармезан\w*|маскарпоне|рикотт\w*|фет[аыу](?![а-яё])|"
     r"чеддер\w*|гауда|сгущён\w*|сгущен\w*|кумыс\w*|мацони|каймак\w*"),
    ("🥩 Мясо, птица, рыба и яйца",
     r"мяс\w*|куриц\w*|курин\w*|кур[аыу](?![а-яё])|филе|фарш\w*|говядин\w*|свинин\w*|баранин\w*|"
     r"индейк\w*|телятин\w*|кролик\w*|утк[аиу](?![а-яё])|утин\w*|гус[ьия](?![а-яё])|гусин\w*|"
     r"перепел\w*|печень(?![а-яё])|сердц\w*|язык\w*|окорок\w*|грудинк\w*|корейк\w*|сало(?![а-яё])|"
     r"шпик\w*|буженин\w*|хамон\w*|прошутто|фрикадельк\w*|котлет\w*|наггетс\w*|(?<![а-яё])рыб\w*|"
     r"лосос\w*|форел\w*|треск\w*|сельд\w*|минтай|тунец|креветк\w*|кальмар\w*|мидии|мидий|"
     r"устриц\w*|осьминог\w*|краб\w*|икра(?![а-яё])|скумбр\w*|горбуш\w*|камбал\w*|щук[аиу](?![а-яё])|"
     r"судак\w*|окун\w*|карп\w*|анчоус\w*|хек\w*|тилапи\w*|дорадо|сибас\w*|с[её]мг\w*|угор\w*|"
     r"яйц\w*|колбас\w*|сосиск\w*|бекон\w*|ветчин\w*|шашлык\w*"),
    ("🌾 Крупы, макароны, мука и хлеб",
     r"круп\w*|(?<![а-яё])рис(?![а-яё])|рисов\w*|басмати|жасмин|арборио|греч\w*|овсян\w*|булгур\w*|"
     r"перлов\w*|пшен\w*|пшён\w*|манк\w*|манн\w*|кускус\w*|киноа|полб\w*|амарант\w*|ячк\w*|"
     r"ячмен\w*|толокн\w*|горох\w*|фасол\w*|чечевиц\w*|нут(?![а-яё])|соя|соев\w*|маш(?![а-яё])|"
     r"хлопь\w*|мюсли|гранол\w*|полент\w*|крахмал\w*|паниров\w*|сухар\w*|"
     r"(?<![а-яё])мук[аиуе](?![а-яё])|мукой|"
     r"(?<![а-яё])(?:паст(?:а|ы|е|у|ой|ою|ами|ах)|пенне|фузилли|спагетти|тал[ья]\w*|фарфалл\w*|орзо|"
     r"лазань\w*|ригатон\w*|лингвин\w*|канеллон\w*|тортеллин\w*|равиол\w*|макарон\w*|вермишел\w*|"
     r"лапш\w*)(?![а-яё])|"
     r"хлеб\w*|батон\w*|булоч\w*|булк\w*|лаваш\w*|(?<![а-яё])пит[аы](?![а-яё])|багет\w*|чиабатт\w*|"
     r"тортилл\w*|хлебц\w*|крекер\w*|галет\w*"),
    ("🥬 Овощи, фрукты и зелень",
     r"овощ\w*|фрукт\w*|морков\w*|карто\w*|картоф\w*|лук\w*|чеснок\w*|помидор\w*|томат\w*|огурец|"
     r"огурц\w*|капуст\w*|брокколи|шпинат\w*|салат\w*|руккол\w*|мангольд\w*|укроп\w*|петрушк\w*|"
     r"базилик\w*|кинз\w*|зелень|прян\w*\s+трав\w*|яблок\w*|банан\w*|апельсин\w*|лимон\w*|груш\w*|"
     r"ягод\w*|клубник\w*|виноград\w*|авокадо|кабач\w*|цукини|патиссон\w*|баклаж\w*|тыкв\w*|"
     r"свёкл\w*|свекл\w*|редис\w*|редьк\w*|дайкон\w*|реп[аыу](?![а-яё])|брюкв\w*|сельдер\w*|"
     r"имбир\w*|гриб\w*|шампиньон\w*|вешенк\w*|кукуруз\w*|горошек\w*|гранат\w*|персик\w*|"
     r"абрикос\w*|слив[аыу](?![а-яё])|вишн\w*|черешн\w*|малин\w*|смородин\w*|крыжовник\w*|"
     r"голубик\w*|черник\w*|дын[яию](?![а-яё])|арбуз\w*|киви|манго|ананас\w*|хурм\w*|инжир\w*|"
     r"финик\w*|грейпфрут\w*|мандарин\w*|(?<![а-яё])лайм(?![а-яё])|нектарин\w*|айва|помело"),
]
_DEPARTMENT_RES = [(name, re.compile(rule, re.IGNORECASE)) for name, rule in _DEPARTMENT_RULES]


def department_of(term: str) -> str:
    """Отдел магазина для продукта; незнакомое — «📦 Прочее»."""
    low = str(term or "").lower()
    for name, rx in _DEPARTMENT_RES:
        if rx.search(low):
            return name
    return OTHER


def group_terms(terms: list[str]) -> list[tuple[str, list[str]]]:
    """Группирует продукты по отделам в порядке прохода по магазину; пустые отделы не возвращаются."""
    buckets: dict[str, list[str]] = {}
    for term in terms:
        buckets.setdefault(department_of(term), []).append(term)
    return [(name, buckets[name]) for name in DEPARTMENTS if name in buckets]


def format_shopping_message(terms: list[str], chat_id: int | None = None) -> str:
    """
    Список продуктов со ссылками на поиск в выбранных пользователем магазинах
    (по умолчанию во всех: Пятёрочка, ВкусВилл, Перекрёсток, Яндекс Лавка, Купер).
    Продукты сгруппированы по отделам, как полки в магазине.
    """
    if not terms:
        return ""
    stores = get_enabled(chat_id)
    lines = ["🛒 *Найти продукты:*\n"]
    for department, group in group_terms(terms):
        lines.append(f"*{department}*")
        for term in group:
            links = " · ".join(f"[{short_name(s)}]({search_url(s, term)})" for s in stores)
            lines.append(f"• {term} — {links}")
        lines.append("")
    lines.append("_Ссылки открывают поиск по сайту магазина. Магазины можно выбрать в «🏪 Магазины»._")
    return "\n".join(lines)



_AMOUNT_RE = re.compile(r"(\d+(?:[.,]\d+)?)\s*(кг|гр|г|мл|л|шт)(?![а-яёa-z])", re.IGNORECASE)


def amounts_from_recipe_text(text: str) -> dict[str, int]:
    """
    Из раздела «Продукты:» рецепта достаёт количества: {продукт: граммы} (мл считаем за граммы, яйца — штуки).
    Строки без числа («соль — по вкусу», «2 ст.л.») пропускаются: их в магазине обычно не считают.
    Нужно для сборки корзины ВкусВилла под рецепт или меню на день.
    """
    header = _PRODUCTS_HEADER_RE.search(text or "")
    if not header:
        return {}
    result: dict[str, int] = {}
    for line in text[header.end():].splitlines():
        s = line.strip()
        if not s:
            if result:
                break
            continue
        if not _BULLET_RE.match(s):
            break
        item = _BULLET_RE.sub("", s)
        name_part, sep, rest = re.sub(r"\([^)]*\)", "", item).partition(" — ")
        if not sep:
            name_part, sep, rest = item.partition(" — ")
        name = name_part.strip(" .*_`").lower()
        if not name or _COMMA_RE.search(name) or name in ("вода", "кипяток", "лёд", "лед", "вода питьевая"):
            continue  # воду из крана не покупаем
        grams = pieces = 0.0
        # количество — из основной части, а не из пояснения в скобках: «яйца — 2 шт (≈110 г)» это 2 шт (аудит 15.11.2026)
        qty = re.sub(r"(?<=\d)[ \u00a0\u202f](?=\d{3}(?!\d))", "", item.partition(" — ")[2])
        main = re.sub(r"\([^)]*\)", "", qty)
        for m in _AMOUNT_RE.finditer(main if _AMOUNT_RE.search(main) else qty):
            value, unit = float(m.group(1).replace(",", ".")), m.group(2).lower()
            if unit == "шт":
                pieces = pieces or value
            elif not grams:
                grams = value * (1000 if unit in ("кг", "л") else 1)
        if not grams:                                  # «лук — 1 шт (≈100 г)»: лук не штучный, граммы берём из пояснения
            for m in _AMOUNT_RE.finditer(qty):
                if m.group(2).lower() != "шт":
                    grams = float(m.group(1).replace(",", ".")) * (1000 if m.group(2).lower() in ("кг", "л") else 1)
                    break
        amount = pieces if (pieces and is_pieces(name, pieces)) else (grams or (pieces if is_pieces(name, pieces) else 0))
        if amount > 0:
            result[name] = result.get(name, 0) + int(round(amount))
    return result


def amount_labels(text: str) -> dict[str, str]:
    """Количества из раздела «Продукты:» как написаны в рецепте: {продукт: «2 ст. л.»}, включая то, что не посчитать в граммах («по вкусу»)."""
    header = _PRODUCTS_HEADER_RE.search(text or "")
    if not header:
        return {}
    out: dict[str, str] = {}
    for line in text[header.end():].splitlines():
        s = line.strip()
        if not s:
            if out:
                break
            continue
        if not _BULLET_RE.match(s):
            break
        name, sep, rest = re.sub(r"\([^)]*\)", "", _BULLET_RE.sub("", s)).partition(" — ")
        if sep and rest.strip(" .;,*_`"):
            out[name.strip(" .*_`").lower()] = rest.strip(" .;,*_`")[:24]
    return out


def item_amounts(terms: list[str], grams: dict[str, int] | None, text: str = "") -> list[str]:
    """Для каждого продукта строка «сколько»: сначала посчитанные граммы и штуки, иначе как написано в рецепте, иначе пусто."""
    labels = amount_labels(text)
    out = []
    for term in terms:
        found = _find_amount(term, grams) if grams else None
        if found:
            out.append(_fmt_amount(term, found[1]))
            continue
        lab = _find_amount(term, labels) if labels else None
        out.append(lab[1] if lab else "")
    return out


def merge_amounts(parts: list[dict[str, int]]) -> dict[str, int]:
    """Складывает количества одних и тех же продуктов из нескольких блюд."""
    total: dict[str, int] = {}
    for d in parts:
        for k, v in d.items():
            total[k] = total.get(k, 0) + v
    return total


def terms_from_recipe_text(text: str) -> list[str]:
    """Продукты из раздела «Продукты:» готового текста рецепта (для кнопки «Найти продукты в магазине»)."""
    return _terms_from_products_section(text or "")


def _link_label(term: str) -> str:
    """Название продукта как текст Markdown-ссылки: без символов, ломающих разметку."""
    return re.sub(r"[\[\]*_`]", "", term).strip() or term


def _fmt_amount(name: str, value: int) -> str:
    if is_pieces(name, value):
        return f"{value} шт"
    if value >= 1000:
        return f"{value / 1000:.1f}".rstrip("0").rstrip(".").replace(".", ",") + " кг"
    return f"{value} г"


def _find_amount(term: str, amounts: dict[str, int]) -> tuple[str, int] | None:
    """Количество для продукта: точное совпадение названия, иначе по общей основе слова (первые 4 буквы)."""
    t = term.lower().strip()
    if t in amounts:
        return t, amounts[t]
    stems = [w[:4] for w in re.findall(r"[а-яёa-z]{4,}", t)]
    at_start = lambda st, s: re.search(r"(?<![а-яёa-z])" + re.escape(st), s)     # с начала слова: «соль» не находит «фасоль»
    for key, val in amounts.items():
        k = key.lower()
        if stems and all(at_start(st, k) for st in stems):
            return key, val
    for key, val in amounts.items():
        k_stems = [w[:4] for w in re.findall(r"[а-яёa-z]{4,}", key.lower())]
        if k_stems and all(at_start(st, t) for st in k_stems):
            return key, val
    return None


def format_store_links(terms: list[str], store: str, amounts: dict[str, int] | None = None) -> str:
    """Список продуктов со ссылками на поиск ТОЛЬКО в одном магазине; после ссылки — сколько нужно купить."""
    if not terms:
        return ""
    lines = [f"🛒 *Продукты — {full_name(store)}*", ""]
    used: set[str] = set()
    for department, group in group_terms(terms):
        lines.append(f"*{department}*")
        for term in group:
            line = f"• [{_link_label(term)}]({search_url(store, term)})"
            found = _find_amount(term, amounts) if amounts else None
            if found:
                used.add(found[0])
                line += f" — {_fmt_amount(term, found[1])}"
            lines.append(line)
        lines.append("")
    rest = [(k, v) for k, v in (amounts or {}).items() if k not in used and v]
    if rest:
        lines.append("Ещё по рецептам понадобится: " + ", ".join(f"{k} — {_fmt_amount(k, v)}" for k, v in rest))
    lines.append("")
    lines.append("_Нажмите на продукт — откроется поиск в магазине, там можно добавить его в корзину и оформить заказ. "
                 "Для удобства войдите в браузере в свой профиль магазина. "
                 "Справа от названия — сколько нужно купить. Другой магазин — кнопки ниже._")
    return "\n".join(lines)


# Частые продукты, которые ИИ иногда использует в шагах, но забывает вписать в «Продукты»:
# (признак в тексте шагов, признак в списке, что продукт уже указан, строка для добавления, название для поиска в магазине)
_FORGOTTEN = [
    (r"(?<![а-яё])лук(?![а-яё])|(?<![а-яё])лука(?![а-яё])|(?<![а-яё])луком|луковиц|репчат", r"лук|луковиц",
     "лук репчатый — 50 г (≈ 1 небольшая луковица)", "лук репчатый"),
    (r"чеснок|зубчик", r"чеснок", "чеснок — 4 г (≈ 1 зубчик)", "чеснок"),
    (r"морков", r"морков", "морковь — 70 г (≈ 1 небольшая)", "морковь"),
    (r"(?<![а-яё])сол(?:ь|и|ью)(?![а-яё])|посол|подсол|досол|солить", r"сол(?:ь|и)(?![а-яё])", "соль — по вкусу", "соль"),
    (r"перц|перчи", r"перец|перц", "перец чёрный молотый — по вкусу", "перец чёрный молотый"),
    (r"масл", r"масл", "масло растительное — 10 г (≈ 2 ч. л.)", "масло растительное"),
]


def add_forgotten_ingredients(recipe_text: str) -> tuple[str, list[str]]:
    """
    Если в шагах «Инструкции» упомянут частый продукт (лук, чеснок, морковь, соль, перец, масло), а в списке «Продукты:»
    его нет — дописывает строку в список (с типичным количеством). Возвращает (текст, добавленные названия для магазина).
    """
    header = _PRODUCTS_HEADER_RE.search(recipe_text or "")
    instr = re.search(r"^\s*[*_]*Инструкция[*_]*:?[*_]*\s*$", recipe_text or "", re.IGNORECASE | re.MULTILINE)
    if not header or not instr or instr.start() < header.end():
        return recipe_text, []
    products = recipe_text[header.end():instr.start()].lower()
    steps = recipe_text[instr.end():].lower()
    steps = re.split(r"\n\s*(?:💡|совет)", steps, maxsplit=1)[0]           # совет — не шаги
    # «лук не используем», «без чеснока» — это не продукт рецепта (аудит 15.11.2026: так лук возвращался в покупки)
    steps = " ".join(p for p in re.split(r"[.;!\n]|,(?![0-9])", steps)
                     if not re.search(r"(?<![а-яё])(?:без|исключ\w*|не\s+(?:использ|добавл|клад|нуж|бер))", p))
    import profile_ctx
    add_lines, add_terms = [], []
    for steps_re, listed_re, line, term in _FORGOTTEN:
        if profile_ctx.hits(term):                     # исключён человеком — не дописываем и не ищем в магазинах
            continue
        if re.search(steps_re, steps) and not re.search(listed_re, products):
            add_lines.append("- " + line)
            add_terms.append(term)
    if not add_lines:
        return recipe_text, []
    before = recipe_text[:instr.start()].rstrip("\n")
    return before + "\n" + "\n".join(add_lines) + "\n\n" + recipe_text[instr.start():], add_terms
