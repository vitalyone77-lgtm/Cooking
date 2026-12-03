"""Скорость страниц: меньше запросов на медленной связи.

Проверяем, что профиль и меню не делают лишних последовательных запросов:
один /api/me на пачку, кнопка ВК появляется сразу, ссылка Telegram не держит
карточку, меню просит день/план параллельно с /api/overview.
"""
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile

HERE = os.path.dirname(os.path.abspath(__file__))
PROJ = os.environ.get("PROJ") or os.path.dirname(HERE)
if not os.path.exists(os.path.join(PROJ, "foods.py")):
    PROJ = "/tmp/ct"

fails = []


def check(n, c, x=""):
    print(("PASS " if c else "FAIL ") + n + ("" if c else f"  [{x}]"))
    if not c:
        fails.append(n)


idx = open(os.path.join(PROJ, "web", "index.html"), encoding="utf-8").read()


def seg(start, end):
    i = idx.find(start)
    if i < 0:
        return ""
    j = idx.find(end, i + len(start))
    return idx[i:j if j > 0 else i + 1200]


# ---------- 1. Один запрос вместо пачки одинаковых ----------
fast_m = re.search(r"/\*FAST\*/(.*?)/\*FAST\*/", idx, re.S)
check("1. блок дедупликации запросов размечен", bool(fast_m))
check("1. loadMe идёт через общий in-flight промис",
      'once("me"' in seg("function loadMe()", "function ") or
      "once('me'" in seg("function loadMe()", "function "))
check("1. vkStart не шлёт второй POST, пока первый в полёте",
      'once("vk"' in seg("function vkStart()", "function ") or
      "once('vk'" in seg("function vkStart()", "function "))
check("1. linkCode не шлёт второй POST, пока первый в полёте",
      'once("link"' in seg("function linkCode()", "function ") or
      "once('link'" in seg("function linkCode()", "function "))

# ---------- 2. Профиль не ждёт сеть перед отрисовкой ----------
prof = seg("function viewProfile(mem){", "function viewSettings(){")
check("2. карточка профиля не ждёт link/start", "linkCode().then" not in prof)
check("2. ссылка Telegram вставляется отдельно", 'id="tg-btn"' in prof and "function tgMount" in idx)
vk = seg("function vkMount()", "function vkWait")
check("2. кнопка ВК появляется сразу, без ожидания POST",
      'href="#"' in vk and 'data-mounted' in vk and "vkStart().then" in vk)

show = seg("function show(tab){", "// книгу (и профиль")
mount = seg("function mountButtons(){", "function show")
check("2. кнопки профиля монтируются одним помощником",
      show.count("mountButtons()") >= 1 and mount.count("vkMount()") == 1,
      f"show={show.count('mountButtons()')} mount={mount.count('vkMount()')}")
check("2. помощник монтирует и Telegram", "tgMount()" in mount)

# ---------- 3. Меню: день/план параллельно с overview ----------
menus = seg("function viewMenus(){", "function bulkButton(")
i_day, i_week, i_ov = (menus.find('call("GET","/api/day")'),
                       menus.find('call("GET","/api/week")'),
                       menus.find('call("GET","/api/overview")'))
check("3. overview и меню запрашиваются параллельно",
      i_day >= 0 and i_week >= 0 and i_ov >= 0 and i_day < i_ov and i_week < i_ov,
      f"day={i_day} week={i_week} overview={i_ov}")
check("3. выбранный вариант не запрашивается повторно",
      "d||call" in menus or "w||call" in menus or "Promise.resolve(dP)" in menus)
check("3. меню прогревается для следующего открытия",
      '"menus"' in seg("function warm(){", "window.addEventListener(\"load\""))

# ---------- 4. Node: once() склеивает одновременные вызовы ----------
if fast_m:
    js = fast_m.group(1) + r"""
var calls=0;
function work(){calls++;return Promise.resolve(calls);}
Promise.all([once("a",work),once("a",work)]).then(function(v){
  return once("a",work).then(function(w){
    console.log(JSON.stringify({calls:calls,same:v[0]===v[1],first:v[0],third:w}));
  });
});
"""
    with tempfile.NamedTemporaryFile("w", suffix=".js", delete=False,
                                     encoding="utf-8") as f:
        f.write(js)
    node = shutil.which("node")
    if not node:
        print("PASS нет node: node-проверки пропущены")
    else:
        r = subprocess.run([node, f.name], capture_output=True, text=True,
                           encoding="utf-8", timeout=20)
        os.unlink(f.name)
        try:
            res = json.loads(r.stdout)
        except Exception:
            res = {}
        check("4. Node: два одновременных вызова — один запрос",
              res.get("calls") == 2 and res.get("same") is True, str(res) + r.stderr[:200])
        check("4. Node: после ответа новый вызов снова идёт в сеть",
              res.get("third") == 2, str(res))

print("ИТОГО: упало", len(fails))
sys.exit(1 if fails else 0)
