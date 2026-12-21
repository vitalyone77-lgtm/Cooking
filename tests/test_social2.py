"""Рецепт дня: разделы и хештеги, карточка всегда есть, повтор при отказе ВК в превью ссылки."""
import asyncio
import datetime
import os
import sys

PROJ = "/tmp/ct"
os.chdir(PROJ)
sys.path.insert(0, PROJ)
for f in ("usage_s2.db", "accounts_s2.db", "accounts_s2.db-wal", "accounts_s2.db-shm", "user_data.json"):
    if os.path.exists(f):
        os.remove(f)
os.environ["USAGE_DB"] = PROJ + "/usage_s2.db"
os.environ["ACCOUNTS_DB"] = PROJ + "/accounts_s2.db"
os.environ["WEB_DATA_DIR"] = "web_data_s2"

import config
config.VK_GROUP_ID, config.VK_GROUP_TOKEN = 123456, "vk1.a.СЕКРЕТ"
config.VK_PHOTO_TOKEN = ""          # без пользовательского ключа фото на стену не грузим
config.TG_CHANNEL_ID = ""
config.VK_IMAGE_MODE = "link"
import accounts
import social

fails = []


def check(n, c, x=""):
    print(("PASS " if c else "FAIL ") + n + ("" if c else f"  [{x}]"))
    if not c:
        fails.append(n)


RECIPE = ("🍽 Сырники\n\n⏱ Время: 20 мин | 👥 Порций: 2\n\nКалорийность: 300 ккал | Б: 20 г | Ж: 10 г | У: 30 г\n\n*Продукты:*\n- Творог\n\nПРОДУКТЫ_СПИСОК: творог")
hints = []


async def fake_search(data):
    return "q", []


async def fake_gen(data, q, r):
    hints.append(data["variety_hint"])
    return RECIPE


social.search_recipes, social.generate_recipe = fake_search, fake_gen
calls = []
QUEUE = []


class R:
    def __init__(self, d):
        self.d = d

    def json(self):
        return self.d


class FakeClient:
    def __init__(self, *a, **k):
        pass

    async def __aenter__(self):
        return self

    async def __aexit__(self, *a):
        return False

    async def post(self, url, data=None, **k):
        calls.append((url.rsplit("/", 1)[-1], dict(data or {})))
        if url.endswith("utils.checkLink"):
            return R({"response": {"status": "not_banned"}})
        if url.endswith("wall.post"):
            return R(QUEUE.pop(0) if QUEUE else {"response": {"post_id": 5}})
        return R({"response": 1})


social.httpx.AsyncClient = FakeClient
social.LINK_WARM_PAUSE = 0
social.LINK_RETRY_PAUSE = 0
LINK_ERR = {"error": {"error_code": 100, "error_msg": "One of the parameters specified was missing or invalid: Violated: link_photo_sizing_rule. No photo given"}}


async def main():
    n = len(social.SECTIONS)
    start = social.SECTION_EPOCH + datetime.timedelta(days=n * 3)     # граница цикла
    window = [social.section_for(0, start + datetime.timedelta(days=i))[0] for i in range(-2, n + 2)]
    cycle = window[2:2 + n]
    check("разделы: за полный цикл все 11 по разу", n == 11 and len(set(cycle)) == n and set(cycle) == {x[0] for x in social.SECTIONS}, str(cycle))
    check("разделы: соседние дни не повторяются, включая стык циклов", all(a != b for a, b in zip(window, window[1:])), str(window))
    epoch_window = [social.section_for(0, social.SECTION_EPOCH + datetime.timedelta(days=i))[0] for i in range(-2, 3)]
    check("разделы: стык циклов на границе эпохи тоже без повторов", all(a != b for a, b in zip(epoch_window, epoch_window[1:])), str(epoch_window))
    check("разделы: порядок в цикле не жёсткая последовательность", cycle != [x[0] for x in social.SECTIONS], str(cycle))
    check("«Другой рецепт» сдвигает раздел", social.section_for(1, start)[0] != social.section_for(0, start)[0])
    ok = True
    for _, _, tags in social.SECTIONS:
        ok = ok and "#ужин" not in tags if tags != social.SECTIONS[2][2] else ok
    check("хештеги раздела свои: у завтрака нет «#ужин»", "#ужин" not in social.SECTIONS[0][2] and "#завтрак" in social.SECTIONS[0][2] and ok)
    d = await social.build_post_full()
    sec = d["section"]
    check("пост: раздел в заголовке, общие и свои хештеги", f"Рецепт дня ({sec})" in d["text"] and "#рецептдня" in d["text"]
          and social.section_for()[2].split()[0] in d["text"], d["text"][-200:])
    check("в запросе к ИИ подсказка раздела", social.section_for()[1] in hints[-1], hints[-1])

    # без картинки карточка рисуется сама и страница получает og:image
    res = await social.publish(None, d["title"], d["text"], None, d["body"])
    wall = [c for c in calls if c[0] == "wall.post"][-1][1]
    check("публикация без картинки: прикреплена ссылка на страницу рецепта", res["vk"] == 5 and wall.get("attachments", "").startswith("https://menu.ymayaka.ru/r/") and not res["errors"], str(res))
    names0 = [c[0] for c in calls]
    check("свежая ссылка проверяется через utils.checkLink до публикации",
          names0.count("utils.checkLink") == 1 and names0.index("utils.checkLink") < names0.index("wall.post"), str(names0))
    slug = wall["attachments"].rsplit("/", 1)[-1]
    check("у страницы есть картинка-карточка", len(accounts.pub_recipe_image(slug) or b"") > 5000)

    # постоянная картинка раздела из альбома — теперь только запасной путь
    calls.clear()
    config.VK_SECTION_PHOTOS = "zavtrak=111,desert=222"
    res = await social.publish(None, d["title"], d["text"], None, d["body"], "десерт")
    wall = [c for c in calls if c[0] == "wall.post"][-1][1]
    check("страница рецепта важнее шаблона раздела",
          res["vk"] == 5 and wall.get("attachments", "").startswith("https://menu.ymayaka.ru/r/") and not res["errors"], str(wall)[:200])
    _add = accounts.pub_recipe_add
    def _no_page(*a, **k):
        raise RuntimeError("база недоступна")
    accounts.pub_recipe_add = _no_page
    calls.clear()
    res = await social.publish(None, d["title"], d["text"], None, d["body"], "десерт")
    wall = [c for c in calls if c[0] == "wall.post"][-1][1]
    check("страница не создалась — берётся картинка раздела, загрузки нет", wall.get("attachments", "").endswith("_222") and wall["attachments"].startswith("photo-") and not any("photos." in c[0] for c in calls) and "utils.checkLink" not in [c[0] for c in calls] and not res["errors"], str(wall)[:200])
    calls.clear()
    res = await social.publish(None, d["title"], d["text"], None, d["body"], "ужин")
    wall = [c for c in calls if c[0] == "wall.post"][-1][1]
    check("нет ключа раздела — берётся первая доступная обложка",
          res["vk"] == 5 and wall.get("attachments") == "photo-123456_111" and not res["errors"], str(res))
    calls.clear()
    config.VK_SECTION_PHOTOS = ""
    res = await social.publish(None, d["title"], d["text"], None, d["body"], "ужин")
    wall = [c for c in calls if c[0] == "wall.post"][-1][1]
    check("нет страницы и ни одной обложки: запись выходит без вложения, с понятной ошибкой",
          res["vk"] == 5 and not wall.get("attachments") and res["errors"], str(res))
    accounts.pub_recipe_add = _add
    config.VK_SECTION_PHOTOS = ""
    check("все разделы имеют картинку и тип питания известен", all(s[0] in social.SECTION_PHOTO for s in social.SECTIONS))
    config.VK_SECTION_PHOTOS = "obed=11,obed_winter=21|22"
    winter = [social.section_photo("обед", 5, datetime.date(2026, 12, d)) for d in (7, 8)]
    check("сезонный ключ зимой и ротация |", set(winter) == {"photo-5_21", "photo-5_22"}, str(winter))
    check("нет сезонного ключа — обычный ключ раздела",
          social.section_photo("обед", 5, datetime.date(2026, 4, 7)) == "photo-5_11")
    config.VK_SECTION_PHOTOS = ""
    import keyboards as _K
    check("типы питания разделов существуют", all(v in _K.CUISINE_BUTTONS for v in social.SECTION_CUISINE.values()))
    _g = config.VK_GROUP_ID
    config.VK_GROUP_ID = "kbzum"
    check("хештег для поиска внутри сообщества", "#завтрак@kbzum" in social.hashtags(social.SECTIONS[0][2]))
    config.VK_GROUP_ID = _g

    # первый отказ ВК: повторяем с вложением, карточка сохраняется
    calls.clear()
    QUEUE[:] = [LINK_ERR]
    res = await social.publish(None, d["title"], d["text"], None, d["body"])
    names2 = [c[0] for c in calls]
    posts2 = [c[1] for c in calls if c[0] == "wall.post"]
    check("первый отказ ВК (link_photo): повтор с вложением, карточка сохраняется",
          res["vk"] == 5 and names2.count("utils.checkLink") == 1 and len(posts2) == 2
          and posts2[0].get("attachments") == posts2[1].get("attachments")
          and posts2[1].get("attachments", "").startswith("https://menu.ymayaka.ru/r/")
          and "Рецепт с картинкой" not in posts2[1]["message"] and not res["errors"],
          str(names2) + str(posts2) + str(res))
    check("токен не попал в запросы кроме служебных полей и не в ошибки", "СЕКРЕТ" not in str(res))

    # два отказа подряд: только тогда публикуем без вложения
    calls.clear()
    QUEUE[:] = [LINK_ERR, LINK_ERR]
    res = await social.publish(None, d["title"], d["text"], None, d["body"])
    posts2 = [c[1] for c in calls if c[0] == "wall.post"]
    check("два отказа ВК (link_photo): третья попытка без вложения, ссылка в тексте",
          res["vk"] == 5 and len(posts2) == 3
          and "attachments" in posts2[0] and "attachments" in posts2[1]
          and "attachments" not in posts2[2] and "/r/" in posts2[2]["message"] and not res["errors"],
          str(posts2) + str(res))

    # два отказа, но есть обложка раздела: третья попытка с photo-... и ссылкой в тексте
    calls.clear()
    config.VK_SECTION_PHOTOS = "zavtrak=111,desert=222"
    QUEUE[:] = [LINK_ERR, LINK_ERR]
    res = await social.publish(None, d["title"], d["text"], None, d["body"], "десерт")
    posts2 = [c[1] for c in calls if c[0] == "wall.post"]
    check("два отказа + обложка: третья попытка с photo-... и ссылкой в тексте",
          res["vk"] == 5 and len(posts2) == 3
          and posts2[2].get("attachments") == "photo-123456_222"
          and "/r/" in posts2[2]["message"] and not res["errors"],
          str(posts2) + str(res))
    config.VK_SECTION_PHOTOS = ""

    # три отказа подряд: запись не выходит, ошибка понятная
    calls.clear()
    QUEUE[:] = [LINK_ERR, LINK_ERR, LINK_ERR]
    res = await social.publish(None, d["title"], d["text"], None, d["body"])
    check("если и третья попытка с отказом — ошибка понятная, без ключа",
          res["vk"] is None and any("link_photo" in e for e in res["errors"])
          and [c[0] for c in calls].count("wall.post") == 3 and "СЕКРЕТ" not in str(res), str(res))

    calls.clear()
    QUEUE[:] = [{"error": {"error_code": 214, "error_msg": "Access to adding post denied"}}]
    res = await social.publish(None, d["title"], d["text"], None, d["body"])
    check("другие ошибки ВК не повторяются", [c[0] for c in calls].count("wall.post") == 1 and res["vk"] is None)

    # отложенная запись: publish_date доходит до wall.post
    calls.clear()
    QUEUE[:] = []
    await social.post_vk("Тест отложенной записи", "https://menu.ymayaka.ru/r/test-otlozhennoy-123456", publish_date=1234567890)
    wall = [c for c in calls if c[0] == "wall.post"][-1][1]
    check("publish_date уходит в wall.post вместе с вложением",
          wall.get("publish_date") == 1234567890 and wall.get("attachments", "").startswith("https://menu.ymayaka.ru/r/"), str(wall))

asyncio.run(main())
print("\nИТОГ:", "ВСЁ ОК" if not fails else "ПРОВАЛЕНО: " + ", ".join(fails))
