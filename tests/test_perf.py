"""Скорость открытия приложения: Метрика не держит window.load, service worker отдаёт кэш после 1.8 с,
версия кэша поднята, чтобы после выкладки не застрять на старой оболочке."""
import os
import re
import shutil
import subprocess
import sys

PROJ = "/tmp/ct"
os.chdir(PROJ)

fails = []


def check(n, c, x=""):
    print(("PASS " if c else "FAIL ") + n + ("" if c else f"  [{x}]"))
    if not c:
        fails.append(n)


sw = open("web/sw.js", encoding="utf-8").read()
idx = open("web/index.html", encoding="utf-8").read()
sl = open("shoplists.py", encoding="utf-8").read()

check("метрика: tag.js не вставляется при разборе страницы", "document.scripts.length" not in idx)
check("метрика: загрузка отложена до простоя после load",
      "requestIdleCallback(start, {timeout: 2000})" in idx and 'window.addEventListener("load", later' in idx)
check("метрика: очередь ym работает до загрузки tag.js",
      "window.ym = window.ym || function()" in idx and 'tag.js?id=113752594' in idx)
check("service worker регистрируется сразу, а не после load",
      'navigator.serviceWorker.register("/sw.js")' in idx
      and 'window.addEventListener("load",function(){try{navigator.serviceWorker.register' not in idx)

_swv = re.search(r"kitchen-shell-v(\d+)", sw)
check("SW: версия кэша поднята", bool(_swv) and int(_swv.group(1)) >= 35,
      _swv.group(0) if _swv else "нет версии")
check("SW: сеть ждём не дольше 1.8 с", "NET_TIMEOUT = 1800" in sw
      and "setTimeout(() => resolve(null), NET_TIMEOUT)" in sw)
check("SW: при таймауте отдаём кэш, сеть догружается в фоне",
      "return fresh || cached;" in sw and "e.waitUntil(net.then(() => {}).catch(() => {}))" in sw)
check("SW: главная по-прежнему единственная офлайн-страница", 'if (url.pathname !== "/") return;' in sw)
check("SW: /api и служебные разделы не кэшируются",
      r"/^\/(api|admin|go|uploads)(\/|$)/" in sw)

check("страница списка: продукты и отметки сразу в HTML",
      "S=%(state)s" in sl and 'rec.get("items")' in sl)
check("страница списка: JSON в <script> экранирован от выхода из тега",
      "def _js_json" in sl and '.replace("<", "\\\\u003c")' in sl and '"state": _js_json(state)' in sl)
check("страница списка: опрос раз в 10 с, первый запрос не дублирует HTML",
      "draw();setInterval(load,10000)" in sl and "setInterval(load,6000)" not in sl)

check("свой список: последний и избранное лежат в памяти 5 минут",
      "var ML_TTL=5*60*1000" in idx and '"mylist:last"' in idx and '"mylist:saved"' in idx)
check("свой список: свежая память рисуется сразу, сеть обновляет в фоне",
      "return Promise.resolve(mlHtml(a.v,b.v))" in idx and "mlFetch().then(mlPaint)" in idx)
check("свой список: после создания и правки память обновляется",
      'mlWrite("mylist:saved",list)' in idx and "mlFetch().then(mlPaint).catch" in idx)
check("свой список: ошибка сети не затирает память пустым ответом",
      "if(okLast)mlWrite" in idx and "if(okFavs)mlWrite" in idx)
check("свой список: при выходе из профиля память стирается",
      'ls("mecache","");ls("mylist:last","");ls("mylist:saved","")' in idx)

node = shutil.which("node")
if node:
    r = subprocess.run([node, os.path.join(PROJ, "tests", "sw_check.js")],
                       capture_output=True, text=True, cwd=PROJ)
    check("SW: кэш отдаётся через 1.8 с, свежая сеть важнее кэша", r.returncode == 0,
          (r.stdout + r.stderr)[-400:])
else:
    print("SKIP SW: нет node — поведение service worker не проверено")

print("Провалов:", len(fails))
sys.exit(1 if fails else 0)
