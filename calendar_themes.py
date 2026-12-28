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
# Крупный тип блюда на карточке-обложке /covers (короче и понятнее названий разделов).
TYPE_LABELS = {
    "zavtrak": "Завтрак", "obed": "Обед", "uzhin": "Ужин", "perekus": "Перекус",
    "desert": "Десерт", "supy": "Суп", "kbzhu": "КБЖУ", "zabeg": "Для забега",
    "massa": "Набор массы", "balans": "Сбалансированное", "ayurveda": "Аюрведа",
    "funkcii": "Возможности",
}
# Период на карточке-обложке /covers: праздник → сезон → месяц.
PERIOD_TITLES = {
    "holiday_maslenitsa": "Масленица", "holiday_easter": "Пасха",
    "holiday_newyear": "Новый год", "holiday_post_ny": "После Нового года",
    "holiday_feb23": "23 февраля", "holiday_mar8": "8 Марта", "holiday_may": "Майские",
    "holiday_rozhestvo": "Рождество", "holiday_kreschenie": "Крещение",
    "holiday_troitsa": "Троица", "holiday_kupala": "Иван Купала",
    "holiday_pokrov": "Покров",
}
COVER_RULE_RU = "без одного конкретного готового блюда крупным планом: атмосферная сервировка, ингредиенты и посуда"
COVER_RULE_EN = ("wide atmospheric culinary still life, no single finished dish in the center, "
                 "no close-up plate, no specific recipe, no text, no people, no hands")

# Универсальные профили обложек по разделам: атмосфера и ингредиенты, а не готовое блюдо.
COVER_PROFILES = {
    "zavtrak": {
        "prompt": "утренний кухонный натюрморт: мягкий свет из окна, чашка кофе или чая, овсяные хлопья, ягоды и льняная салфетка",
        "scene": "morning kitchen still life with soft window light, a cup of coffee or tea, oats, berries and linen",
    },
    "obed": {
        "prompt": "щедрый обеденный натюрморт: свежие овощи, хлеб, зелень, красивые миски и тёплый свет",
        "scene": "generous lunch still life with fresh vegetables, bread, herbs, serving bowls and warm light",
    },
    "uzhin": {
        "prompt": "вечерний кухонный натюрморт: тёплый свет лампы, разделочная доска, овощи, зелень и оливковое масло",
        "scene": "evening kitchen still life with warm lamp light, a cutting board, vegetables, herbs and olive oil",
    },
    "perekus": {
        "prompt": "лёгкий натюрморт для перекуса: орехи, фрукты, сыр, доска, зелень и льняная салфетка",
        "scene": "light snack still life with nuts, fruit, cheese, a board, herbs and linen",
    },
    "desert": {
        "prompt": "кондитерский натюрморт: мука, яйца, ягоды, корица, скалка и керамическая посуда",
        "scene": "baking still life with flour, eggs, berries, cinnamon, a rolling pin and ceramic dishes",
    },
    "supy": {
        "prompt": "натюрморт для супа: глиняный горшочек, деревянная ложка, свежие овощи, зелень и специи",
        "scene": "soup still life with a clay pot, wooden spoon, fresh vegetables, herbs and spices",
    },
    "kbzhu": {
        "prompt": "полезный кухонный натюрморт: свежие овощи, крупы, бобовые, мерные ложки и светлая керамика",
        "scene": "healthy kitchen still life with fresh vegetables, grains, legumes, measuring spoons and light ceramics",
    },
    "zabeg": {
        "prompt": "энергичный натюрморт для тренировки: овсяные хлопья, бананы, орехи, бутылка воды и льняная салфетка",
        "scene": "athlete's kitchen still life with oats, bananas, nuts, a water bottle and linen",
    },
    "massa": {
        "prompt": "сытный белковый натюрморт: яйца, мясо, бобовые, молочные продукты и хлеб на доске",
        "scene": "protein-rich kitchen still life with eggs, meat, legumes, dairy and bread on a board",
    },
    "balans": {
        "prompt": "сбалансированный кухонный натюрморт: овощи, крупы, оливковое масло и простая керамика",
        "scene": "balanced kitchen still life with vegetables, grains, olive oil and simple ceramics",
    },
    "ayurveda": {
        "prompt": "тёплый аюрведический натюрморт: пиалы со специями, куркума, корица, травы, топлёное масло и свеча",
        "scene": "warm Ayurvedic still life with small bowls of spices, turmeric, cinnamon, herbs, ghee and a candle",
    },
    "funkcii": {
        "prompt": "кухонный натюрморт с посудой, баночками специй, деревянными ложками и льняными полотенцами",
        "scene": "kitchen still life with utensils, spice jars, wooden spoons and linen towels",
    },
}
SECTION_PROMPTS = {code: profile["prompt"] for code, profile in COVER_PROFILES.items()}
SECTION_SCENES = {code: profile["scene"] for code, profile in COVER_PROFILES.items()}

MONTHS = {
    "m01": {"title": "Январь", "style": "winter", "hint": "уютные супы, цитрусы и зимние овощи",
            "cover_prompt": "атмосферный зимний натюрморт: цитрусы, корнеплоды, хвоя, тёплая керамика и специи",
            "scene": "atmospheric winter still life with citrus, root vegetables, pine branches, warm ceramics and spices"},
    "m02": {"title": "Февраль", "style": "winter", "hint": "бобовые, печёные корнеплоды и блины",
            "cover_prompt": "февральский кухонный натюрморт: бобовые, печёные корнеплоды, мука, деревянная доска и тёмная керамика",
            "scene": "February kitchen still life with legumes, baked roots, flour, a wooden board and dark ceramics"},
    "m03": {"title": "Март", "style": "spring", "hint": "первая зелень и лёгкие весенние салаты",
            "cover_prompt": "весенний натюрморт: первая зелень, яйца, светлая керамика и весенние цветы",
            "scene": "spring still life with early greens, eggs, light ceramics and spring flowers"},
    "m04": {"title": "Апрель", "style": "spring", "hint": "спаржа, яйца, творог и много зелени",
            "cover_prompt": "апрельский натюрморт: спаржа, зелень, творог, льняная салфетка и светлая посуда",
            "scene": "April still life with asparagus, herbs, cottage cheese, a linen napkin and light tableware"},
    "m05": {"title": "Май", "style": "spring", "hint": "пикник, гриль, молодой картофель и редис",
            "cover_prompt": "майский натюрморт на природе: зелень, редис, молодая картошка, деревянная доска и угли",
            "scene": "May outdoor still life with greens, radishes, new potatoes, a wooden board and glowing coals"},
    "m06": {"title": "Июнь", "style": "summer", "hint": "ягоды, окрошка и лёгкий белок",
            "cover_prompt": "летний натюрморт: ягоды, зелень, холодная вода с цитрусом и льняная скатерть",
            "scene": "summer still life with berries, herbs, cold citrus water and a linen cloth"},
    "m07": {"title": "Июль", "style": "summer", "hint": "томаты, кабачки и холодные супы",
            "cover_prompt": "июльский натюрморт: томаты, кабачки, базилик, керамика и солнечный свет",
            "scene": "July still life with tomatoes, zucchini, basil, ceramics and sunlight"},
    "m08": {"title": "Август", "style": "summer", "hint": "перцы, баклажаны, урожай и заготовки",
            "cover_prompt": "августовский натюрморт: перцы, баклажаны, зелень, корзина урожая и доска",
            "scene": "August harvest still life with peppers, aubergines, herbs, a basket of produce and a board"},
    "m09": {"title": "Сентябрь", "style": "autumn", "hint": "грибы, тыква, яблоки и сытные салаты",
            "cover_prompt": "сентябрьский натюрморт: грибы, тыква, яблоки, специи и тёплая керамика",
            "scene": "September still life with mushrooms, pumpkin, apples, spices and warm ceramics"},
    "m10": {"title": "Октябрь", "style": "autumn", "hint": "тыква, капуста и запекание",
            "cover_prompt": "октябрьский натюрморт: тыква, капуста, запечённые овощи на доске и свечи",
            "scene": "October still life with pumpkin, cabbage, roasted vegetables on a board and candles"},
    "m11": {"title": "Ноябрь", "style": "autumn", "hint": "корнеплоды, горячее и витамин C",
            "cover_prompt": "ноябрьский натюрморт: корнеплоды, цитрусы, специи, тёплый плед и керамика",
            "scene": "November still life with root vegetables, citrus, spices, a warm blanket and ceramics"},
    "m12": {"title": "Декабрь", "style": "winter", "hint": "цитрусы, праздничные блюда и специи",
            "cover_prompt": "декабрьский натюрморт: цитрусы, хвоя, специи, свечи и праздничная посуда",
            "scene": "December still life with citrus, pine branches, spices, candles and festive tableware"},
}

SEASONS = {
    "winter": {"title": "Зима", "style": "winter", "hint": "согревающие блюда, корнеплоды, цитрусы",
               "cover_prompt": "уютный зимний натюрморт: хвоя, цитрусы, корнеплоды, свечи и тёплая керамика",
               "scene": "cozy winter still life with pine branches, citrus, root vegetables, candles and warm ceramics"},
    "spring": {"title": "Весна", "style": "spring", "hint": "свежая зелень, лёгкие блюда, первые овощи",
               "cover_prompt": "светлый весенний натюрморт: первая зелень, весенние цветы, яйца и светлая керамика",
               "scene": "bright spring still life with early greens, spring flowers, eggs and light ceramics"},
    "summer": {"title": "Лето", "style": "summer", "hint": "ягоды, томаты, холодные супы и гриль",
               "cover_prompt": "летний натюрморт: ягоды, томаты, зелень, льняная скатерть и солнечный свет",
               "scene": "summer still life with berries, tomatoes, herbs, a linen cloth and sunlight"},
    "autumn": {"title": "Осень", "style": "autumn", "hint": "грибы, тыква, яблоки и запекание",
               "cover_prompt": "осенний натюрморт: грибы, тыква, яблоки, специи и тёплая керамика",
               "scene": "autumn still life with mushrooms, pumpkin, apples, spices and warm ceramics"},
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
    "holiday_maslenitsa": {
        "title": "Масленица", "short": "Масленица",
        "start_days": -55, "end_days": -49, "style": "maslenitsa",
        "hint": "блины, начинки и всё, что к ним подают",
        "cover_prompt": "масленичная сервировка: стопка блинов, сметана, мёд, варенье и самовар",
        "scene": "Maslenitsa table setting with a stack of pancakes, sour cream, honey, jam and a samovar",
        "days": [
            {"label": "блины", "prompt": "масленичная сервировка с блинами: сметана, мёд, варенье и самовар",
             "scene": "Maslenitsa table setting with pancakes, sour cream, honey, jam and a samovar"},
            {"label": "начинки", "prompt": "масленичная сервировка с начинками для блинов: творог, ягоды, мёд и орехи",
             "scene": "Maslenitsa table setting with pancake fillings, cottage cheese, berries, honey and nuts"},
            {"label": "оладьи", "prompt": "масленичная сервировка с оладьями: сметана, варенье и льняная салфетка",
             "scene": "Maslenitsa table setting with fritters, sour cream, jam and a linen napkin"},
            {"label": "сырники", "prompt": "масленичная сервировка с сырниками: творог, ягоды, сметана и светлая посуда",
             "scene": "Maslenitsa table setting with cheese pancakes, cottage cheese, berries, sour cream and light tableware"},
            {"label": "блинный пирог", "prompt": "масленичная сервировка с блинным пирогом: начинка, зелень и керамика",
             "scene": "Maslenitsa table setting with a pancake pie, filling, herbs and ceramics"},
            {"label": "выпечка", "prompt": "масленичная сервировка с домашней выпечкой: мука, масло, доска и тёплая керамика",
             "scene": "Maslenitsa table setting with homemade pastry, flour, butter, a board and warm ceramics"},
            {"label": "напиток", "prompt": "масленичная сервировка с горячими напитками: самовар, чашки, мёд и цитрусы",
             "scene": "Maslenitsa table setting with hot drinks, a samovar, cups, honey and citrus"},
        ],
    },
    "holiday_easter": {
        "title": "Пасха", "short": "Пасха",
        "start_days": -1, "end_days": 3, "style": "easter",
        "hint": "кулич, творожная пасха, крашенки и светлое праздничное меню",
        "cover_prompt": "пасхальная сервировка: кулич с глазурью, творожная пасха, крашеные яйца, верба и светлая керамика",
        "scene": "Easter table setting with an iced kulich, cottage-cheese paskha, dyed eggs, willow branches and light ceramics",
        "days": [
            {"label": "кулич", "prompt": "пасхальная сервировка с куличом: глазурь, посыпка, изюм и светлая керамика",
             "scene": "Easter table setting with an iced kulich, sprinkles, raisins and light ceramics"},
            {"label": "творожная пасха", "prompt": "пасхальная сервировка с творожной пасхой: цукаты, орехи, изюм и светлая посуда",
             "scene": "Easter table setting with cottage-cheese paskha, candied fruit, nuts, raisins and light tableware"},
            {"label": "крашенки", "prompt": "пасхальная сервировка с крашеными яйцами: верба, льняная салфетка и плетёная корзина",
             "scene": "Easter table setting with dyed eggs, willow branches, a linen napkin and a woven basket"},
            {"label": "закуска", "prompt": "пасхальная сервировка с общими закусками: зелень, яйца, хлеб и светлая керамика",
             "scene": "Easter table setting with shared appetizers, herbs, eggs, bread and light ceramics"},
            {"label": "десерт", "prompt": "пасхальная сервировка со сладким столом: выпечка, ягоды, творог и светлая посуда",
             "scene": "Easter dessert table setting with pastry, berries, cottage cheese and light tableware"},
        ],
    },
    "holiday_newyear": {
        "title": "Новогодний стол", "short": "Новый год",
        "start": (12, 24), "end": (12, 30), "style": "newyear",
        "hint": "эффектные, но доступные блюда для новогоднего стола",
        "cover_prompt": "праздничная новогодняя сервировка: свечи, хвоя, мандарины, ёлочные игрушки, красивая посуда и специи",
        "scene": "festive New Year table setting with candles, pine branches, mandarins, ornaments, elegant plates and spices",
        "days": [
            {"label": "закуска", "prompt": "новогодняя сервировка с общими закусками: свечи, хвоя, мандарины и красивая посуда",
             "scene": "New Year table setting with shared appetizers, candles, pine branches, mandarins and elegant plates"},
            {"label": "салат", "prompt": "праздничная сервировка с общим салатом: свежая зелень, хвоя, свечи и нарядная посуда",
             "scene": "festive table setting with a shared fresh salad, herbs, pine branches, candles and elegant plates"},
            {"label": "горячее", "prompt": "праздничная сервировка с общим горячим блюдом: свечи, хвоя, мандарины и красивая посуда",
             "scene": "festive table setting with a shared hot dish, candles, pine branches, mandarins and elegant plates"},
            {"label": "рыба", "prompt": "новогодняя сервировка с рыбным угощением на общем столе: свечи, хвоя, лимон и посуда",
             "scene": "New Year table setting with shared fish dishes, candles, pine branches, lemon and elegant plates"},
            {"label": "гарнир", "prompt": "праздничная сервировка с общим гарниром: овощи, зелень, свечи и керамика",
             "scene": "festive table setting with shared side dishes, vegetables, herbs, candles and ceramics"},
            {"label": "десерт", "prompt": "новогодняя сервировка со сладким столом: ягоды, шоколад, свечи, хвоя и красивая посуда",
             "scene": "New Year dessert table setting with berries, chocolate, candles, pine branches and elegant plates"},
            {"label": "напиток", "prompt": "новогодняя сервировка с домашними напитками: бокалы, цитрусы, хвоя, свечи и специи",
             "scene": "New Year drinks setting with glasses, citrus, pine branches, candles and spices"},
        ],
    },
    "holiday_post_ny": {
        "title": "После Нового года", "short": "после НГ",
        "start": (1, 2), "end": (1, 6), "style": "winter",
        "hint": "лёгкое меню после праздников: разгрузочные супы и тёплые салаты",
        "cover_prompt": "светлая сервировка после праздников: свежие овощи, зелень, вода с цитрусом и простая керамика",
        "scene": "light post-holiday table setting with fresh vegetables, greens, citrus water and simple ceramics",
        "days": [
            {"label": "лёгкий суп", "prompt": "светлая сервировка с лёгким овощным супом в общей посуде: зелень, керамика и вода с цитрусом",
             "scene": "light table setting with a shared vegetable soup, herbs, ceramics and citrus water"},
            {"label": "тёплый салат", "prompt": "сервировка с общим тёплым салатом: свежие овощи, зелень и простая керамика",
             "scene": "table setting with a shared warm salad, fresh vegetables, greens and simple ceramics"},
            {"label": "овощное", "prompt": "сервировка с общими овощами: зелень, оливковое масло и светлая посуда",
             "scene": "table setting with shared vegetable dishes, herbs, olive oil and light tableware"},
            {"label": "крупяное", "prompt": "сервировка с крупами и кисломолочными продуктами: миски, ложки и льняная салфетка",
             "scene": "table setting with grains and dairy, bowls, spoons and a linen napkin"},
            {"label": "фруктовое", "prompt": "фруктовая сервировка: нарезанные фрукты, ягоды, вода с цитрусом и лёгкая керамика",
             "scene": "fruit table setting with sliced fruit, berries, citrus water and light ceramics"},
        ],
    },
    "holiday_feb23": {
        "title": "23 февраля", "short": "23 февраля",
        "start": (2, 20), "end": (2, 23), "style": "winter",
        "hint": "праздничный ужин: сытные мясные и горячие блюда",
        "cover_prompt": "праздничная февральская сервировка: деревянная доска, хлеб, специи, тёмная керамика и свечи",
        "scene": "festive February table setting with a wooden board, bread, spices, dark ceramics and candles",
        "days": [
            {"label": "мясное горячее", "prompt": "праздничная сервировка с общим мясным горячим: деревянная доска, специи, тёмная керамика и свечи",
             "scene": "festive table setting with a shared meat main course, a wooden board, spices, dark ceramics and candles"},
            {"label": "закуска", "prompt": "праздничная сервировка с общими закусками: хлеб, зелень, доска и тёмная керамика",
             "scene": "festive table setting with shared appetizers, bread, herbs, a board and dark ceramics"},
            {"label": "гарнир", "prompt": "праздничная сервировка с общим гарниром: овощи, зелень и тёмная керамика",
             "scene": "festive table setting with shared side dishes, vegetables, herbs and dark ceramics"},
            {"label": "пирог", "prompt": "праздничная сервировка с домашней выпечкой: доска, мука, специи и тёплая керамика",
             "scene": "festive table setting with homemade pastry, a board, flour, spices and warm ceramics"},
        ],
    },
    "holiday_mar8": {
        "title": "8 Марта", "short": "8 Марта",
        "start": (3, 5), "end": (3, 8), "style": "mar8",
        "hint": "весеннее праздничное меню и лёгкие десерты",
        "cover_prompt": "весенняя праздничная сервировка: тюльпаны, светлая керамика, ягоды и лёгкие ткани",
        "scene": "spring festive table setting with tulips, light ceramics, berries and soft textiles",
        "days": [
            {"label": "весенний салат", "prompt": "весенняя сервировка с общим салатом: зелень, тюльпаны, светлая посуда и лёгкие ткани",
             "scene": "spring table setting with a shared salad, greens, tulips, light tableware and soft textiles"},
            {"label": "лёгкое горячее", "prompt": "весенняя праздничная сервировка с общим горячим: светлая керамика, цветы и зелень",
             "scene": "spring festive table setting with a shared hot dish, light ceramics, flowers and greens"},
            {"label": "десерт", "prompt": "весенняя сервировка со сладким столом: ягоды, цветы, светлая посуда и лёгкие ткани",
             "scene": "spring dessert table setting with berries, flowers, light tableware and soft textiles"},
            {"label": "завтрак", "prompt": "весенняя праздничная сервировка для завтрака: чашки, цветы, выпечка на общей тарелке и светлая керамика",
             "scene": "spring festive breakfast setting with cups, flowers, shared pastry and light ceramics"},
        ],
    },
    "holiday_may": {
        "title": "Майские", "short": "май",
        "start": (5, 1), "end": (5, 5), "style": "may",
        "hint": "блюда для пикника, мангала и весенних выходных",
        "cover_prompt": "майская сервировка на природе: угли, деревянная доска, овощи, зелень и льняная скатерть",
        "scene": "May outdoor table setting with glowing coals, a wooden board, vegetables, herbs and a linen cloth",
        "days": [
            {"label": "гриль", "prompt": "майская сервировка на природе с общим грилем: угли, доска, зелень и льняная скатерть",
             "scene": "May outdoor table setting with a shared grill, glowing coals, a board, greens and a linen cloth"},
            {"label": "овощи на мангале", "prompt": "майская сервировка с овощами на общем мангале: угли, зелень и деревянная доска",
             "scene": "May outdoor table setting with shared grilled vegetables, coals, greens and a wooden board"},
            {"label": "закуска", "prompt": "пикниковая сервировка с общими закусками: доска, зелень, хлеб и льняная скатерть",
             "scene": "picnic table setting with shared appetizers, a board, greens, bread and a linen cloth"},
            {"label": "напиток", "prompt": "пикниковая сервировка с домашними напитками: стаканы, цитрусы, зелень и льняная скатерть",
             "scene": "picnic table setting with homemade drinks, glasses, citrus, greens and a linen cloth"},
            {"label": "десерт", "prompt": "пикниковая сервировка со сладким столом: ягоды, выпечка на общей тарелке и льняная скатерть",
             "scene": "picnic dessert table setting with berries, shared pastry and a linen cloth"},
        ],
    },
    # Старорусские праздники: по одной тематической карточке в день праздника.
    "holiday_rozhestvo": {
        "title": "Рождество", "short": "Рождество",
        "start": (1, 7), "end": (1, 7), "style": "rozhestvo",
        "hint": "рождественское сочиво и тихий праздничный стол",
        "cover_prompt": "рождественская сервировка: сочиво в керамической чаше, свеча, еловые ветви и звёзды",
        "scene": "Christmas table setting with sochivo in a ceramic bowl, a candle, pine branches and stars",
        "days": [
            {"label": "сочиво", "prompt": "рождественская сервировка с сочивом: пшеница, мёд, орехи, изюм и свеча",
             "scene": "Christmas table setting with sochivo, wheat, honey, nuts, raisins and a candle"},
        ],
    },
    "holiday_kreschenie": {
        "title": "Крещение", "short": "Крещение",
        "start": (1, 19), "end": (1, 19), "style": "kreschenie",
        "hint": "крещенская кутья, мёд, орехи и морозная сервировка",
        "cover_prompt": "крещенская сервировка: кутья в миске, мёд, орехи, вода и морозные узоры",
        "scene": "Epiphany table setting with kutya in a bowl, honey, nuts, water and frost patterns",
        "days": [
            {"label": "кутья", "prompt": "крещенская сервировка с кутьёй: крупа, мёд, мак, орехи и изюм",
             "scene": "Epiphany table setting with kutya, grains, honey, poppy seeds, nuts and raisins"},
        ],
    },
    "holiday_troitsa": {
        "title": "Троица", "short": "Троица",
        "start_days": 49, "end_days": 49, "style": "troitsa",
        "hint": "зелёные щи, первая зелень и берёзовые ветви",
        "cover_prompt": "троицкая сервировка: зелёные щи, свежая зелень, берёзовые ветви и светлая керамика",
        "scene": "Trinity table setting with green shchi, fresh herbs, birch branches and light ceramics",
        "days": [
            {"label": "зелёные щи", "prompt": "троицкая сервировка с зелёными щами: щавель, шпинат, яйцо и зелень",
             "scene": "Trinity table setting with green shchi, sorrel, spinach, egg and herbs"},
        ],
    },
    "holiday_kupala": {
        "title": "Иван Купала", "short": "Иван Купала",
        "start": (7, 7), "end": (7, 7), "style": "kupala",
        "hint": "ягодный пирог, летние ягоды, травы и огоньки",
        "cover_prompt": "купальская сервировка: ягодный пирог, земляника, черника, папоротник и огоньки",
        "scene": "Ivan Kupala table setting with a berry pie, strawberries, blueberries, fern and lights",
        "days": [
            {"label": "ягодный пирог", "prompt": "купальская сервировка с ягодным пирогом: земляника, черника, малина и мята",
             "scene": "Ivan Kupala table setting with a berry pie, strawberries, blueberries, raspberries and mint"},
        ],
    },
    "holiday_pokrov": {
        "title": "Покров", "short": "Покров",
        "start": (10, 14), "end": (10, 14), "style": "pokrov",
        "hint": "осенний пирог, яблоки, тыква и тёплый плед",
        "cover_prompt": "покровская сервировка: осенний пирог, яблоки, тыква, специи и тёплая керамика",
        "scene": "Pokrov table setting with an autumn pie, apples, pumpkin, spices and warm ceramics",
        "days": [
            {"label": "осенний пирог", "prompt": "покровская сервировка с осенним пирогом: яблоки, груши, тыква и мёд",
             "scene": "Pokrov table setting with an autumn pie, apples, pears, pumpkin and honey"},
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


def custom_ids(slot: str) -> list[str]:
    """ID, которые владелец явно загрузил через /covers. Старые фото из .env сюда не попадают:
    они не должны перебивать сезонные рисованные карточки."""
    entry = _load().get(slot) or {}
    raw = entry.get("ids") if isinstance(entry, dict) else entry
    return [str(v).strip() for v in (raw or []) if str(v).strip().isdigit()]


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


def _orthodox_easter(year: int) -> date:
    """Православная Пасха: юлианская пасхалия, переведённая в григорианский календарь (+13 дней)."""
    a, b, c = year % 4, year % 7, year % 19
    d = (19 * c + 15) % 30
    e = (2 * a + 4 * b - d + 34) % 7
    month, day = divmod(d + e + 114, 31)
    return date(year, month, day + 1) + timedelta(days=13)


def holiday_window(key: str, year: int) -> tuple[date, date]:
    """Окно праздника. У Масленицы, Пасхи и Троицы даты плавающие — считаем от православной Пасхи."""
    h = HOLIDAYS[key]
    if "start_days" in h:
        easter = _orthodox_easter(year)
        return easter + timedelta(days=h["start_days"]), easter + timedelta(days=h["end_days"])
    return date(year, *h["start"]), date(year, *h["end"])


def holiday_at(day: date) -> dict | None:
    for key, h in HOLIDAYS.items():
        start, end = holiday_window(key, day.year)
        if start <= day <= end:
            return {**h, "key": key, "start_date": start, "end_date": end, "target": len(h["days"])}
    return None


def holiday_card(day: date) -> dict | None:
    """Запланированная карточка праздника на этот день: ярлык, индекс в окне и ключ праздника.
    Порядок карточек — порядок `HOLIDAYS[key]["days"]`; вне праздничного окна — None."""
    holiday = holiday_at(day)
    if not holiday:
        return None
    index = (day - holiday["start_date"]).days
    days = holiday["days"]
    if index < 0 or index >= len(days):
        return None
    return {**days[index], "key": holiday["key"], "index": index, "title": holiday["title"]}


def holiday_candidates(day: date, horizon: int = 21) -> list[dict]:
    """Активные и начинающиеся в пределах horizon дней праздники, ближние первыми."""
    out = []
    for key, h in HOLIDAYS.items():
        start, end = holiday_window(key, day.year)
        if start <= day <= end:
            until = 0
        else:
            if start < day:
                start, end = holiday_window(key, day.year + 1)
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
                "scene": holiday["scene"], "season": season, "month": month_key(day),
                "style": holiday.get("style") or SEASONS[season]["style"]}
    month = MONTHS[month_key(day)]
    return {"level": "month", "key": month_key(day), "title": month["title"],
            "hint": month["hint"], "cover_prompt": month["cover_prompt"],
            "scene": month["scene"], "season": season, "month": month_key(day),
            "style": month.get("style") or SEASONS[season]["style"]}


def style_for(day: date) -> str:
    """Стиль рисованной карточки на день: праздник → месяц → сезон."""
    return theme_for(day)["style"]


def _slot(slot: str, title: str, prompt: str, scene: str, index: int = 0, target: int = 1,
          style: str = "default", variant: str = "") -> dict:
    return {"slot": slot, "index": index, "done": len(slot_ids(slot)), "target": target,
            "title": title, "style": style, "variant": variant,
            "badge": title,
            "prompt": f"{prompt.rstrip(' .')}. {COVER_RULE_RU}.",
            "scene": f"{scene.rstrip(' ,.')}; {COVER_RULE_EN}",
            "label": f"{title} {index + 1}/{target}"}


def cover_badge(slot: dict) -> str:
    """Ярлык на карточке: без технического счётчика вида «1/7» и без пустых подписей."""
    badge = (slot.get("badge") or "").strip()
    if not badge:
        badge = re.sub(r"\s+\d+\s*/\s*\d+$", "", slot.get("label") or "").strip()
    return badge or "Кухонный помощник"


def cover_group(slot: dict) -> dict:
    """Слот /covers → группа «период × тип блюда» для карточки-обложки.

    Возвращает type (крупный тип блюда), period (праздник/сезон/месяц),
    period_code (код орнамента плитки), style (палитра) и variant (ярлык/код раздела).
    """
    slot_id = str(slot.get("slot") or "")
    variant = str(slot.get("variant") or "").strip()
    style = slot.get("style") or "default"
    title = str(slot.get("title") or "")
    if slot_id in HOLIDAYS or slot_id.startswith("holiday_"):
        h = HOLIDAYS.get(slot_id)
        if h:
            style = h.get("style") or style
            period = PERIOD_TITLES.get(slot_id) or h.get("short") or h.get("title") or ""
            period_code = slot_id[len("holiday_"):]
        else:
            period = PERIOD_TITLES.get(slot_id) or title.split(":", 1)[0].strip()
            period_code = slot_id[len("holiday_"):] if slot_id.startswith("holiday_") else ""
        type_label = variant[:1].upper() + variant[1:] if variant else (title or "Рецепт дня")
    elif variant in SECTION_CODES:
        code = slot_id.rsplit("_", 1)[-1] if "_" in slot_id else style
        if code in SEASONS:
            period, period_code = SEASONS[code]["title"], code
        elif code in MONTHS:
            period, period_code = MONTHS[code]["title"], code
        else:
            period, period_code = SEASONS.get(style, {}).get("title", style), code
        type_label = TYPE_LABELS[variant]
    else:
        head, sep, tail = title.partition(",")
        type_label = (head if sep else title).strip() or variant or "Рецепт дня"
        period = (tail.strip() if sep else SEASONS.get(style, {}).get("title", style)).capitalize()
        period_code = style
    return {"type": type_label, "period": period, "period_code": period_code,
            "style": style, "variant": variant}


def _season_slots(season: str) -> list[dict]:
    out = []
    for code in SECTION_CODES:
        out.append({
            "slot": f"{code}_{season}",
            "title": f"{SECTION_LABELS[code]}, {SEASONS[season]['title'].lower()}",
            "prompt": f"{SEASONS[season]['cover_prompt']}. {SECTION_PROMPTS[code]}",
            "scene": f"{SEASONS[season]['scene']}, {SECTION_SCENES[code]}",
            "style": SEASONS[season].get("style") or season,
            "variant": code,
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
            "style": MONTHS[month].get("style") or SEASONS[SEASON_BY_MONTH[int(month[1:])]]["style"],
            "variant": code,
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
                         card["scene"], index=len(ids), target=len(h["days"]),
                         style=h.get("style") or "default", variant=card["label"])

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
