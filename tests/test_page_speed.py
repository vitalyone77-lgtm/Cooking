"""Скорость страниц: меньше запросов на медленной связи.

Проверяем, что профиль и меню не делают лишних последовательных запросов:
один /api/me на пачку, кнопки ВК и Telegram появляются сразу, ссылка Telegram
не держит карточку и готовится в фоне, меню просит день/план параллельно
с /api/overview. Отдельно — повтор после отказа once() и кнопки на кэше.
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


def js_func(name):
    """Вырезать function name(...) {...} из страницы вместе с телом."""
    m = re.search(r"function\s+" + re.escape(name) + r"\s*\(", idx)
    if not m:
        return ""
    i = idx.find("{", m.end())
    if i < 0:
        return ""
    depth = 0
    for j in range(i, len(idx)):
        c = idx[j]
        if c == "{":
            depth += 1
        elif c == "}":
            depth -= 1
            if depth == 0:
                return idx[m.start():j + 1]
    return ""


def js_listener(name):
    """Вырезать document.addEventListener("name", function(...) {...})."""
    m = re.search(r'document\.addEventListener\("' + re.escape(name) +
                  r'",function\([^)]*\)\s*\{', idx)
    if not m:
        return ""
    i = idx.find("{", m.start())
    if i < 0:
        return ""
    depth = 0
    for j in range(i, len(idx)):
        c = idx[j]
        if c == "{":
            depth += 1
        elif c == "}":
            depth -= 1
            if depth == 0:
                k = idx.find(";", j)
                return idx[m.start():k + 1] if k > 0 else idx[m.start():j + 1]
    return ""


def run_node_json(js):
    """Прогнать сценарий в node и вернуть последний JSON из stdout."""
    node = shutil.which("node")
    if not node:
        return None
    with tempfile.NamedTemporaryFile("w", suffix=".js", delete=False,
                                     encoding="utf-8") as f:
        f.write(js)
        name = f.name
    try:
        r = subprocess.run([node, name], capture_output=True, text=True,
                           encoding="utf-8", timeout=20)
        lines = [x for x in (r.stdout or "").splitlines() if x.strip()]
        return json.loads(lines[-1]) if lines else {"stderr": r.stderr[:300]}
    except Exception as e:
        return {"error": str(e)}
    finally:
        try:
            os.unlink(name)
        except OSError:
            pass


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

# ---------- 5. Кнопка Telegram рисуется до ответа link/start ----------
tg_mark = seg('id="tg-btn"', 'id="link-wait"')
check("5. кнопка Telegram есть в разметке карточки гостя",
      'data-link-go' in tg_mark and 'role="button"' in tg_mark and
      'href="#"' in tg_mark, tg_mark[:160])
check("5. карточка профиля не ждёт link/start",
      "linkCode().then" not in prof)
tgfn = js_func("tgMount")
check("5. tgMount подставляет ссылку в готовый элемент",
      "linkCode().then" in tgfn and "data-link-go" in tgfn, tgfn[:160])
clickjs = js_listener("click")
check("5. есть обработчик клика Telegram",
      "[data-link-go]" in clickjs and "linkCode()" in clickjs)
check("5. у кнопки есть состояние ожидания",
      "Готовлю ссылку…" in clickjs)
check("5. once забывает отказ: ключ удаляется при reject",
      bool(fast_m) and fast_m.group(1).count("delete FLIGHT[key]") >= 2,
      "delete FLIGHT[key] = %d" % (fast_m.group(1).count("delete FLIGHT[key]") if fast_m else -1))
check("5. guard монтирования сбрасывается перед вставкой кэша",
      "function mountReset()" in idx and "mountReset();" in show and
      show.find("mountReset();") < show.find("main.innerHTML=had"),
      "mountReset=%s cache=%d" % ("mountReset();" in show,
                                  show.find("main.innerHTML=had")))

# ---------- 6. Node: клик по Telegram, отказ once(), кнопки на кэше ----------
if clickjs:
    click_pending = (
        "var LINK=null, calls=0, waits=0, prevented=false, errs=[], resolveLink=null;\n"
        "function linkCode(){calls++;return new Promise(function(res){resolveLink=res;});}\n"
        "function linkWait(){waits++;}\n"
        "function tgErr(e){errs.push((e&&e.message)||'');}\n"
        "var location={href:'#'}, listener=null;\n"
        "var document={addEventListener:function(n,f){if(n==='click')listener=f;},"
        "getElementById:function(){return null;}};\n"
        + clickjs + "\n"
        "var el={id:'',textContent:'Войти через Telegram',href:'#',_a:{},"
        "closest:function(s){return s==='[data-link-go]'?el:null;},"
        "getAttribute:function(k){return this._a[k]||null;},"
        "setAttribute:function(k,v){this._a[k]=String(v);},"
        "removeAttribute:function(k){delete this._a[k];}};\n"
        "var ev={target:el,preventDefault:function(){prevented=true;}};\n"
        "listener(ev);\n"
        "var pending=el.textContent;\n"
        "resolveLink({url:'https://t.me/fresh'});\n"
        "setTimeout(function(){console.log(JSON.stringify({pending:pending,"
        "final:el.textContent,href:location.href,waits:waits,calls:calls,"
        "prevented:prevented,errs:errs}));},30);\n"
    )
    res = run_node_json(click_pending)
    if res is None:
        print("PASS нет node: клик по Telegram пропущен")
    else:
        check("6. Node: пока linkCode молчит — на кнопке «Готовлю ссылку…»",
              res.get("pending") == "Готовлю ссылку…", str(res))
        check("6. Node: после ответа linkCode произошёл переход",
              res.get("href") == "https://t.me/fresh" and res.get("calls") == 1,
              str(res))

    click_ready = (
        "var LINK={url:'https://t.me/ready',code:'c'}, calls=0, waits=0, "
        "prevented=false, errs=[];\n"
        "function linkCode(){calls++;return Promise.resolve({url:'https://t.me/x'});}\n"
        "function linkWait(){waits++;}\n"
        "function tgErr(e){errs.push((e&&e.message)||'');}\n"
        "var location={href:'#'}, listener=null;\n"
        "var document={addEventListener:function(n,f){if(n==='click')listener=f;},"
        "getElementById:function(){return null;}};\n"
        + clickjs + "\n"
        "var el={id:'',textContent:'Войти через Telegram',href:'https://t.me/ready',"
        "_a:{},closest:function(s){return s==='[data-link-go]'?el:null;},"
        "getAttribute:function(k){return this._a[k]||null;},"
        "setAttribute:function(k,v){this._a[k]=String(v);},"
        "removeAttribute:function(k){delete this._a[k];}};\n"
        "var ev={target:el,preventDefault:function(){prevented=true;}};\n"
        "listener(ev);\n"
        "if(!prevented)location.href=el.href;\n"
        "console.log(JSON.stringify({href:location.href,waits:waits,calls:calls,"
        "prevented:prevented}));\n"
    )
    res = run_node_json(click_ready)
    if res is None:
        print("PASS нет node: готовая ссылка пропущена")
    else:
        check("6. Node: готовая ссылка — переход без ожидания",
              res.get("href") == "https://t.me/ready" and
              res.get("calls") == 0 and res.get("prevented") is False,
              str(res))

if fast_m:
    once_retry = fast_m.group(1) + r"""
var n=0;
function bad(){n++;return Promise.reject(new Error("boom"));}
function good(){n++;return Promise.resolve("ok");}
once("k",bad).catch(function(){
  return once("k",good).then(function(v){console.log(JSON.stringify({n:n,v:v}));});
});
"""
    res = run_node_json(once_retry)
    if res is None:
        print("PASS нет node: повтор once пропущен")
    else:
        check("6. Node: после отказа once второй вызов делает новый запрос",
              res.get("n") == 2 and res.get("v") == "ok", str(res))

vkfn = js_func("vkMount")
tgfn = js_func("tgMount")
mbfn = js_func("mountButtons")
if vkfn and tgfn and mbfn:
    cached = (
        "var VK_BOX=null,TG_BOX=null,ME={vk_app:1},cur='profile';\n"
        "function esc(s){return String(s);}\n"
        "function vkStart(){return Promise.resolve({url:'https://vk.com/x'});}\n"
        "function linkCode(){return Promise.resolve({url:'https://t.me/x'});}\n"
        "function tgErr(){}\n"
        "function mk(id){var o={id:id,_h:'',_a:{},"
        "getAttribute:function(k){return this._a[k]||null;},"
        "setAttribute:function(k,v){this._a[k]=String(v);},"
        "querySelector:function(s){var key=s.slice(1,-1);"
        "return this._h.indexOf(key)>=0?{setAttribute:function(){}}:null;},"
        "appendChild:function(){}};"
        "Object.defineProperty(o,'innerHTML',{get:function(){return this._h;},"
        "set:function(v){this._h=v;}});return o;}\n"
        "var boxes={'vk-btn':mk('vk-btn'),'tg-btn':mk('tg-btn')};\n"
        "boxes['tg-btn'].innerHTML='<p class=\"sub\">Готовлю ссылку для входа…</p>';\n"
        "var document={getElementById:function(id){return boxes[id]||null;}};\n"
        + vkfn + "\n" + tgfn + "\n" + mbfn + "\n"
        "mountButtons();\n"
        "setTimeout(function(){console.log(JSON.stringify({"
        "vk:boxes['vk-btn'].innerHTML.indexOf('data-vk-go')>=0,"
        "tg:boxes['tg-btn'].innerHTML.indexOf('data-link-go')>=0}));},30);\n"
    )
    res = run_node_json(cached)
    if res is None:
        print("PASS нет node: кэш профиля пропущен")
    else:
        check("6. Node: на кэше гостя обе кнопки на месте",
              res.get("vk") is True and res.get("tg") is True, str(res))

print("ИТОГО: упало", len(fails))
sys.exit(1 if fails else 0)
