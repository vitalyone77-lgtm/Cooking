"""Wake Lock: компактный чекбокс в меню готовки, синхронный запрос, тихая деградация.

Статика: прежняя строка label.toggle + input.k-wake, большой кнопки нет.
Node: resolve -> sentinel; NotAllowedError -> один повтор в том же жесте -> inline-подпись;
нет API -> disabled + подпись; hidden -> release; visible -> перезапрос; тихий отказ молчит.
"""
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile

PROJ = "/tmp/ct"
os.chdir(PROJ)
sys.path.insert(0, PROJ)

fails = []


def check(n, c, x=""):
    print(("PASS " if c else "FAIL ") + n + ("" if c else f"  [{x}]"))
    if not c:
        fails.append(n)


idx = open("web/index.html", encoding="utf-8").read()
mt = re.search(r"/\*WAKE-START\*/(.*?)/\*WAKE-END\*/", idx, re.S)
block = mt.group(1) if mt else ""

check("wake: блок состояния между маркерами", bool(block) and "wakeOn=false" in block and "function wakeChange" in block)
check("wake: компактный чекбокс в меню готовки", 'class="toggle"' in idx and 'class="k-wake"' in idx)
check("wake: большой кнопки нет", "data-wake" not in idx and "wakeToggle" not in idx)
wake_line = next((l for l in idx.splitlines() if 'class="k-wake"' in l), "")
check("wake: без своего ряда и кнопок", bool(wake_line) and "<button" not in wake_line and 'class="row"' not in wake_line, wake_line[:120])
check("wake: запрос синхронно, без setTimeout/await", 'navigator.wakeLock.request("screen").then(' in block
      and "setTimeout" not in block and "await " not in block)
check("wake: change вызывает запрос без ожидания", "function wakeChange" in block and "wakeAsk(false)" in block)
check("wake: обработчик change на .k-wake", 'addEventListener("change"' in idx and 'classList.contains("k-wake")' in idx)
check("wake: inline-подпись рядом со строкой", 'class="k-wake-note"' in idx and "не даёт держать экран" in block)
check("wake: alert в ветке нет", "alert(" not in block)
check("wake: нет API — disabled и подпись", "(wakeBlocked?' disabled':'')" in idx and "wakeBlocked=!(" in block)
check("wake: пустых catch нет", ".catch(function(){})" not in block)
check("wake: visibilitychange подключён", 'visibilitychange' in idx and "wakeVisible()" in idx)

node = shutil.which("node")
if node:
    js = (
        "function mk(mode){var st={toasts:[],req:0,released:0,alerts:0,note:{hidden:true,textContent:''},cb:{checked:false,disabled:false}};"
        "var nav={};"
        "if(mode!=='none'){nav.wakeLock={request:function(){st.req++;var fail=false;"
        "if(mode==='reject')fail=true;else if(mode==='once')fail=(st.req===1);else if(mode==='quietfail')fail=(st.req>1);"
        "if(fail){var e=new Error('no');e.name='NotAllowedError';return Promise.reject(e);}"
        "var s={addEventListener:function(){},release:function(){st.released++;return Promise.resolve();}};"
        "st.sent=s;return Promise.resolve(s);}};}"
        "var doc={hidden:false,querySelectorAll:function(sel){return sel==='.k-wake'?[st.cb]:sel==='.k-wake-note'?[st.note]:[];}};"
        "var toast=function(m){st.toasts.push(m);};var alert=function(){st.alerts++;};"
        "var api=new Function('navigator','document','toast','alert'," + json.dumps(block + "\nreturn {change:wakeChange,visible:wakeVisible,isOn:function(){return wakeOn;},getWake:function(){return wake;}};") + ")(nav,doc,toast,alert);"
        "st.api=api;st.nav=nav;st.doc=doc;return st;}"
        "var sleep=function(ms){return new Promise(function(r){setTimeout(r,ms);});};"
        "var fails=[];function ck(n,c,x){console.log((c?'PASS ':'FAIL ')+n+(c?'':' ['+(x||'')+']'));if(!c)fails.push(n);}"
        "(async function(){"
        "var A=mk('ok');A.api.change(true);"
        "ck('wake: запрос ушёл синхронно из жеста',A.req===1,A.req);"
        "await sleep(20);"
        "ck('wake: успех — sentinel, чекбокс, один тост',A.api.isOn()===true&&A.api.getWake()!==null&&A.cb.checked===true&&A.toasts.length===1,A.toasts.join('|'));"
        "var B=mk('reject');B.api.change(true);await sleep(40);"
        "ck('wake: отказ — один повтор в том же жесте',B.req===2,B.req);"
        "ck('wake: отказ — чекбокс снят и inline-подпись, без alert',B.cb.checked===false&&B.note.hidden===false&&B.note.textContent.indexOf('не даёт держать экран')>=0&&B.alerts===0,B.note.textContent);"
        "var C=mk('once');C.api.change(true);await sleep(40);"
        "ck('wake: повтор после отказа сработал',C.req===2&&C.cb.checked===true&&C.note.hidden===true&&C.api.getWake()!==null,C.req);"
        "var D=mk('none');D.api.change(true);await sleep(10);"
        "ck('wake: нет API — disabled и подпись, без запроса',D.cb.disabled===true&&D.note.hidden===false&&D.note.textContent.indexOf('не даёт держать экран')>=0&&D.req===0,D.req);"
        "var E=mk('ok');E.api.change(true);await sleep(20);E.doc.hidden=true;E.api.visible();await sleep(10);"
        "ck('wake: вкладка скрыта — release',E.released===1&&E.api.getWake()===null,E.released);"
        "E.doc.hidden=false;var before=E.req;E.api.visible();await sleep(20);"
        "ck('wake: возврат — перезапрос',E.req===before+1&&E.api.getWake()!==null,E.req-before);"
        "var F=mk('quietfail');F.api.change(true);await sleep(20);F.doc.hidden=true;F.api.visible();await sleep(10);"
        "var t0=F.toasts.length;F.doc.hidden=false;F.api.visible();await sleep(50);"
        "ck('wake: тихий отказ при возврате — без сообщений',F.toasts.length===t0&&F.note.hidden===true&&F.alerts===0,F.note.textContent);"
        "process.exit(fails.length?1:0);})();"
    )
    with tempfile.NamedTemporaryFile("w", suffix=".js", delete=False, encoding="utf-8") as f:
        f.write(js)
    r = subprocess.run([node, f.name], capture_output=True, text=True)
    os.unlink(f.name)
    okn = sum(1 for ln in r.stdout.splitlines() if ln.startswith("PASS"))
    check("wake: Node — успех, отказ, повтор, нет API, фон", r.returncode == 0
          and not any(ln.startswith("FAIL") for ln in r.stdout.splitlines()) and okn == 9,
          f"rc={r.returncode} n={okn} " + (r.stdout + r.stderr)[:600])

print("ИТОГО: упало", len(fails))
sys.exit(1 if fails else 0)
