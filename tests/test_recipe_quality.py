"""Качество рецептов: меры в шагах, продукты «в наличии», рейтинг состава, отделы покупок."""
import os
import sys

PROJ = "/tmp/ct"
os.chdir(PROJ)
sys.path.insert(0, PROJ)
os.environ["WEB_DATA_DIR"] = "/tmp/ct/web_data_rq"
os.environ["ACCOUNTS_DB"] = "/tmp/ct/accounts_rq.db"
os.environ["USAGE_DB"] = "/tmp/ct/usage_rq.db"

import bot_extras
import keyboards
import prompts
import shopping
import timers
import vision
import web_api

fails = []


def check(name, cond, extra=""):
    print(("PASS " if cond else "FAIL ") + name + (f"  [{str(extra)[:400]}]" if extra and not cond else ""))
    if not cond:
        fails.append(name)


# ---- 1. бытовые меры в каждом шаге ----
check("меры: правило про каждый шаг", "В КАЖДОМ ШАГЕ" in prompts.COOKING_RULES)
check("меры: одинаковые количества в списке и шагах",
      "ОДИНАКОВЫЕ КОЛИЧЕСТВА" in prompts.COOKING_RULES and "1 шт. (250 г)" in prompts.COOKING_RULES)
check("меры: напоминание в конце запроса о тех же количествах", "ровно то же количество" in prompts.MEASURE_TAIL)
check("меры: примеры стакана/ложки", "полстакана" in prompts.COOKING_RULES and "3 ст. л." in prompts.COOKING_RULES)
check("минуты: только готовка и ожидание, не подготовка",
      "МИНУТЫ ТОЛЬКО ДЛЯ ГОТОВКИ И ОЖИДАНИЯ" in prompts.COOKING_RULES and "нарезка" in prompts.COOKING_RULES)
check("меры: системный промпт напоминает", "каждом шаге" in prompts.SYSTEM_PROMPT.lower())
check("меры: меню на день напоминает", "каждом шаге" in prompts.DAY_MENU_SYSTEM_PROMPT.lower())
check("меры: в списке сначала бытовая мера", "на ПЕРВОМ месте" in prompts.COOKING_RULES and "в скобках" in prompts.COOKING_RULES)
check("меры: старый пример граммы-первыми убран",
      "60 г (≈ 6 ст. л." not in prompts.COOKING_RULES and "200 мл (≈ 1 стакан)" not in prompts.COOKING_RULES)
check("меры: жёсткий запрет только граммов в шагах",
      "ЗАПРЕЩЕНО" in prompts.COOKING_RULES and "только граммы" in prompts.COOKING_RULES)
check("меры: пример списка в системном промпте бытовой-первым",
      "1,5 стакана (300 г)" in prompts.SYSTEM_PROMPT and "300 г (1,5 стакана)" not in prompts.SYSTEM_PROMPT)
_min = {"cuisine": "classic", "preferred": "паста, курица, шпинат", "excluded": "", "time": "30 мин",
        "servings": 2, "appliance_labels": ["Плита"]}
check("меры: финальное напоминание в запросе рецепта",
      "Перед отправкой проверь формат мер" in prompts.build_user_prompt(_min, "паста", ""))
check("меры: финальное напоминание в запросе меню",
      "Перед отправкой проверь формат мер" in prompts.build_day_menu_user_prompt(
          [{"label": "Завтрак", "search_query": "омлет", "search_results_text": ""}], _min))
check("формат: без цели строку 🎯 не добавлять", "строку «🎯 Цель» не добавляй" in prompts.SYSTEM_PROMPT)

# ---- 2. флаги наличия ----
base = {"cuisine": "classic", "preferred": "курица, рис, помидоры, огурец, сыр, яйца",
        "excluded": "", "time": "30 мин", "servings": 2, "appliance_labels": ["Плита"]}
check("флаги: обе сняты — 3–5 продуктов", "3–5" in prompts.availability_block(base))
check("флаги: только из наличия", "ТОЛЬКО ИЗ ТОГО, ЧТО ЕСТЬ" in prompts.availability_block({**base, "only_available": True}))
check("флаги: использовать всё", "ОБЯЗАТЕЛЬНО ИСПОЛЬЗУЙ ВСЁ" in prompts.availability_block({**base, "use_all": True}))
check("флаги: обе вместе запрещают докупку",
      "ничего не добавляй" in prompts.availability_block({**base, "only_available": True, "use_all": True}).lower())
q = prompts.build_user_prompt({**base, "only_available": True}, "q", "r")
check("флаги: попали в одиночный рецепт", "ТОЛЬКО ИЗ ТОГО, ЧТО ЕСТЬ" in q)
dm = prompts.build_day_menu_user_prompt([{"label": "Завтрак", "search_query": "q", "search_results_text": "r"}],
                                        {**base, "use_all": True})
check("флаги: попали в меню на день", "ОБЯЗАТЕЛЬНО ИСПОЛЬЗУЙ ВСЁ" in dm)

kb = keyboards.confirm_kb("normal", True, True)
cb = [b.callback_data for row in kb.inline_keyboard for b in row]
texts = " ".join(b.text for row in kb.inline_keyboard for b in row)
check("флаги: кнопки подтверждения", "confirm:opt:only" in cb and "confirm:opt:all" in cb)
check("флаги: состояние кнопок", "☑" in texts and "Только из того, что есть" in texts and "Использовать всё" in texts)

p = web_api.Params(only_available=True, use_all=True, appliance=["stove"])
d = p.to_data()
check("флаги: API принимает и передаёт", d.get("only_available") is True and d.get("use_all") is True)

# ---- 3. рейтинг состава ----
check("состав: score/frequency/verdict в промпте",
      all(x in vision.LABEL_PROMPT for x in ("score", "frequency", "verdict")))
check("состав: расшифровка A–E", all(x in vision.LABEL_PROMPT for x in ("A —", "B —", "C —", "D —", "E —")))
res = vision._label_result({"products": [{"name": "Кефир", "score": "b", "frequency": "Можно каждый день",
                                          "ingredients": ["молоко"], "additives": [], "attention": []}],
                            "compare": "разница", "verdict": "Кефир предпочтительнее"})
check("состав: нормализация оценки", res["products"][0]["score"] == "B" and res["products"][0]["frequency"])
check("состав: вердикт сохраняется", res["verdict"] == "Кефир предпочтительнее")
txt = bot_extras.label_text(res)
check("состав: итог и оценка в начале", txt.index("Итог") < txt.index("Оценка состава") < txt.index("Как часто"))
check("состав: оценка цветным кружком", "🟢 B" in txt)
check("состав: справка A–E в боте",
      all(x in bot_extras.SCORE_LEGEND for x in ("A —", "B —", "C —", "D —", "E —", "ультрапереработанный")))
help_kb = bot_extras.label_help_kb() if hasattr(bot_extras, "label_help_kb") else None
help_cb = [b.callback_data for row in help_kb.inline_keyboard for b in row] if help_kb else []
check("состав: кнопка справки A–E", "lb:help" in help_cb)
html = open(os.path.join(PROJ, "web", "index.html"), encoding="utf-8").read()
check("сайт: цветные бейджи A–E", all(("score-" + x) in html for x in "ABCDE"))
check("сайт: справка «Что значат буквы A–E»", "Что значат буквы A–E" in html and "scoreLegend" in html)
check("сайт: камера и галерея — нативный label с input поверх кнопки",
      all(('<label class="lbpick" for="lb%d-%s"><input class="lbinput" type="file" id="lb%d-%s"' % (i, k, i, k)) in html
          for i in (0, 1) for k in ("cam", "gal"))
      and html.count("Снять на камеру") == 2 and html.count("Выбрать из галереи") == 2
      and "data-lb-pick" not in html)
check("сайт: камера — capture=environment, галерея — без capture",
      html.count('capture="environment"') == 2
      and 'id="lb0-cam" data-lb="0" accept="image/*" capture="environment"' in html
      and 'id="lb0-gal" data-lb="0" accept="image/*">' in html
      and 'id="lb1-gal" data-lb="1" accept="image/*">' in html)
check("сайт: input прозрачно накрывает кнопку, а не display:none",
      '.lbinput{position:absolute;inset:0;width:100%;height:100%' in html
      and 'opacity:0' in html
      and 'pointer-events:none' not in html.split(".lbinput{")[1].split("}")[0]
      and 'display:none' not in html.split(".lbinput{")[1].split("}")[0])
check("сайт: выбор файла из любого инпута обновляет общий список",
      'LBL.files[i]=f' in html and 'data-lb="0"' in html and 'data-lb="1"' in html)
check("сайт: новый рецепт сбрасывает галочки покупок", 'ls("buy","{}")' in html)
check("сайт: таймеры шагов не создаются для нарезки", "function hasCook" in html and "if(!hasCook(line))return" in html)
check("сайт: JS знает про подсушивание, как и Python", "подсуш" in html and "подсуш" in timers._COOK_RE.pattern)

# ---- 4. отделы магазина ----
check("отдел: овощи", shopping.department_of("морковь") == "🥬 Овощи, фрукты и зелень")
check("отдел: молочное", shopping.department_of("молоко 2,5%") == "🥛 Молочные продукты и сыр")
check("отдел: мясо и яйца", shopping.department_of("куриное филе") == "🥩 Мясо, птица, рыба и яйца")
check("отдел: крупы", shopping.department_of("гречка") == "🌾 Крупы, макароны, мука и хлеб")
check("отдел: чиабата — хлеб, не «Прочее»",
      shopping.department_of("чиабата") == "🌾 Крупы, макароны, мука и хлеб"
      and shopping.department_of("хлеб цельнозерновой") == "🌾 Крупы, макароны, мука и хлеб")
check("отдел: бакалея", shopping.department_of("оливковое масло") == "🫙 Масла, соусы, специи и бакалея")
check("отдел: заморозка", shopping.department_of("замороженные овощи") == "🧊 Заморозка")
check("отдел: незнакомое — прочее", shopping.department_of("паста том ям") == "📦 Прочее")
CEREAL = "🌾 Крупы, макароны, мука и хлеб"
GROCERY = "🫙 Масла, соусы, специи и бакалея"
for term in ("паста", "пенне", "фузилли", "спагетти", "тальятелле", "фарфалле", "орзо", "лазанья"):
    check(f"отдел: паста «{term}» — крупы", shopping.department_of(term) == CEREAL, shopping.department_of(term))
for term in ("томатная паста", "арахисовая паста", "шоколадная паста"):
    check(f"отдел: «{term}» — бакалея, не крупы", shopping.department_of(term) == GROCERY, shopping.department_of(term))
COVER = {
    "🥬 Овощи, фрукты и зелень": ("огурец", "болгарский перец", "зелень", "яблоко"),
    "🥩 Мясо, птица, рыба и яйца": ("куриная грудка", "говядина", "лосось", "яйца"),
    "🥛 Молочные продукты и сыр": ("кефир", "творог", "сливочное масло"),
    CEREAL: ("рис", "гречка", "мука", "хлеб", "макароны", "паста"),
    GROCERY: ("оливковое масло", "соль", "сахар", "специи", "томатная паста"),
    "🧊 Заморозка": ("пельмени", "мороженое"),
}
for dept, terms in COVER.items():
    bad = [t for t in terms if shopping.department_of(t) != dept]
    check(f"отдел: словарь — {dept}", not bad, bad)
groups = shopping.group_terms(["молоко", "морковь", "нечто"])
check("отдел: порядок групп", [g[0] for g in groups] == ["🥬 Овощи, фрукты и зелень", "🥛 Молочные продукты и сыр", "📦 Прочее"],
      [g[0] for g in groups])
msg = shopping.format_shopping_message(["морковь", "молоко"])
check("отдел: список бота с заголовками", "🥬 Овощи, фрукты и зелень" in msg and "🥛 Молочные продукты и сыр" in msg)
store = shopping.format_store_links(["морковь", "молоко"], "fiveka")
check("отдел: ссылки магазина с заголовками", "🥬 Овощи, фрукты и зелень" in store and "🥛 Молочные продукты и сыр" in store)
items = web_api.links_for(["морковь", "молоко"])
check("отдел: API отдаёт department", items[0].get("department") == "🥬 Овощи, фрукты и зелень"
      and items[1].get("department") == "🥛 Молочные продукты и сыр")

print("\nИТОГ:", "ВСЁ ОК" if not fails else "ПРОВАЛЕНО: " + ", ".join(fails))
sys.exit(1 if fails else 0)
