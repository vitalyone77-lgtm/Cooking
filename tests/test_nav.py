"""Навигация сайта: ряд кнопок рецепта и восстановление вкладки по hash.

Статика проверяет разметку и обработчики в web/index.html, Node-заглушки —
что boot открывает вкладку из hash, а переключение пишет hash без новой записи истории.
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

# ---------- 1. Ряд кнопок на странице рецепта ----------
m = re.search(r"function actions\(title,text,noSave\)\{(.*?)\n  \}", idx, re.S)
act = m.group(1) if m else ""
check("1. блок действий рецепта найден", bool(act))

row_m = re.search(r'<div class="arow">(.*?)</div>', act, re.S)
row = row_m.group(1) if row_m else ""
check("1. «Поделиться» и «В список» в одном ряду .arow",
      "data-share-r" in row and "data-combo-add" in row)
check("1. короткие подписи, полный текст в title/aria-label",
      ">📤 Поделиться</button>" in row and 'title="Поделиться рецептом"' in row
      and 'aria-label="Поделиться рецептом"' in row
      and ">🛒 В список</button>" in row and 'title="Добавить в общий список покупок"' in row
      and 'aria-label="Добавить в общий список покупок"' in row)
check("1. PDF, избранное, дневник и «не гасить экран» не перенесены",
      act.count("data-pdf") == 1 and act.count("data-save") == 1
      and "data-dy-eat" in act and "k-wake" in act)

css = re.search(r"\.arow\{[^}]*\}", idx)
check("1. CSS .arow — flex-ряд",
      bool(css) and "display:flex" in css.group(0))
btn = re.search(r"\.arow \.btn\{[^}]*\}", idx)
check("1. кнопки ряда: flex:1 1 0, min-width:0, width:auto",
      bool(btn) and "flex:1 1 0" in btn.group(0)
      and "min-width:0" in btn.group(0) and "width:auto" in btn.group(0))

check("1. оба обработчика — в существующем делегированном клике",
      'closest("[data-share-r]")' in idx and 'closest("[data-combo-add]")' in idx)

# ---------- 2. Восстановление вкладки по hash ----------
check("2. белый список вкладок есть",
      "HASH_TABS" in idx and all(k in idx for k in
                                 ('"new":1', '"menus":1', '"profile":1', '"help":1',
                                  '"kbju":1', '"mylist":1')))
check("2. show() пишет hash при переключении",
      bool(re.search(r"function show\(tab\)\{[^}]*setHash\(tab\)", idx, re.S)))
check("2. boot читает hash в обоих путях",
      idx.count("show(hashTab())") >= 2, str(idx.count("show(hashTab())")))
check("2. replaceState, pushState не добавлен",
      "history.replaceState" in idx and "history.pushState" not in idx)
check("2. глубокие ссылки не тронуты",
      all(s in idx for s in ('get("login")', 'get("ref")', 'get("vk")',
                             'get("test")', 'get("rc")', "location.search")))
check("2. hash сохраняет query (?source=pwa и др.)",
      "location.pathname+location.search" in idx)
check("2. «Готовые меню» — в белом списке HASH_TABS",
      bool(re.search(r"var HASH_TABS=\{[^}]*\"menus\":1", idx)))
sw = open(os.path.join(PROJ, "web", "sw.js"), encoding="utf-8").read()
swv = re.search(r"kitchen-shell-v(\d+)", sw)
check("2. версия кэша SW поднята (>= v35)",
      bool(swv) and int(swv.group(1)) >= 35, swv.group(0) if swv else "нет версии")
check("2. очистка query не теряет hash",
      "function dropQuery()" in idx and "location.pathname+(location.hash" in idx)
check("2. нет очистки адреса без hash",
      'replaceState(null,"",location.pathname);' not in idx)

# ---------- 3. Дефолт PREMIUM_FEATURES ----------
cfg = open(os.path.join(PROJ, "config.py"), encoding="utf-8").read()
c = re.search(r'os\.getenv\("PREMIUM_FEATURES",\s*"([^"]+)"\)', cfg)
default = set((c.group(1) if c else "").split(","))
want = {"memory", "pdf", "cart", "noads", "tailor", "mylist", "kbju"}
check("3. дефолт PREMIUM_FEATURES совпадает с продом", default == want,
      f"{sorted(default)} / {sorted(want)}")

# ---------- 4. Node-заглушки: boot и переключение ----------
nav_m = re.search(r"/\*NAV\*/(.*?)/\*NAV\*/", idx, re.S)
check("4. блок навигации размечен для проверки", bool(nav_m))
if nav_m:
    js = nav_m.group(1) + r"""
var calls=[], opened=null;
var location={pathname:"/",search:"?source=pwa",hash:""};
var history={replaceState:function(a,b,u){calls.push(u);},pushState:function(){throw new Error("pushState");}};
function show(t){opened=t;}
var res={};
location.hash="#profile"; show(hashTab()); res.bootProfile=opened;
location.hash="#menus"; show(hashTab()); res.bootMenus=opened;
location.hash=""; show(hashTab()); res.bootEmpty=opened;
location.hash="#__no__"; show(hashTab()); res.bootJunk=opened;
location.hash="#mylist"; res.whitelist=hashTab();
setHash("kbju"); res.afterTab=calls[calls.length-1];
setHash("new"); res.afterNew=calls[calls.length-1];
location.hash="#menus"; dropQuery(); res.afterDrop=calls[calls.length-1];
res.calls=calls.length;
console.log(JSON.stringify(res));
"""
    with tempfile.NamedTemporaryFile("w", suffix=".js", delete=False,
                                     encoding="utf-8") as f:
        f.write(js)
    node = shutil.which("node")
    if not node:
        print("PASS нет node: node-проверки пропущены")
    else:
        r = subprocess.run([node, f.name], capture_output=True, text=True, encoding="utf-8")
        os.unlink(f.name)
        try:
            res = json.loads(r.stdout)
        except Exception:
            res = {}
        check("4. Node: boot по #profile открывает профиль",
              res.get("bootProfile") == "profile", str(res) + r.stderr[:200])
        check("4. Node: boot по #menus открывает «Готовые меню»",
              res.get("bootMenus") == "menus", str(res) + r.stderr[:200])
        check("4. Node: пустой hash открывает «Создать»",
              res.get("bootEmpty") == "new", str(res))
        check("4. Node: мусорный hash открывает «Создать»",
              res.get("bootJunk") == "new", str(res))
        check("4. Node: белый список открывает #mylist",
              res.get("whitelist") == "mylist", str(res))
        check("4. Node: вкладка пишет hash, query сохранён",
              res.get("afterTab") == "/?source=pwa#kbju", str(res))
        check("4. Node: «Создать» убирает hash, query сохранён",
              res.get("afterNew") == "/?source=pwa", str(res))
        check("4. Node: очистка query сохраняет #menus",
              res.get("afterDrop") == "/#menus", str(res))
        check("4. Node: только replaceState, три записи",
              res.get("calls") == 3, str(res))

print("ИТОГО: упало", len(fails))
sys.exit(1 if fails else 0)
