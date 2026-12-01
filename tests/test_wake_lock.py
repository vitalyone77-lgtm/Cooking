"""Wake Lock: кнопка «Не гасить экран» в общем click, видимое состояние, отказ без пустого catch, возврат из фона."""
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
check("wake: блок состояния между маркерами", bool(block) and "var wakeOn" in block and "function wakeToggle" in block)
check("wake: ветка [data-wake] в общем click", 't.closest("[data-wake]")' in idx and "wakeToggle()" in idx)
check("wake: кнопка с aria-pressed", 'data-wake="1"' in idx and "aria-pressed" in idx)
check("wake: пустых catch в ветке нет", ".catch(function(){})" not in block)
check("wake: сообщение о неподдерживаемом браузере", "не умеет держать экран" in block)
check("wake: запрос синхронно в обработчике", 'navigator.wakeLock.request("screen")' in block)

node = shutil.which("node")
if node:
    js = (
        "function Btn(){this.attrs={};this.textContent='';}"
        "Btn.prototype.setAttribute=function(k,v){this.attrs[k]=String(v);};"
        "Btn.prototype.removeAttribute=function(k){delete this.attrs[k];};"
        "function mk(mode){var st={toasts:[],req:0,released:0,btn:new Btn(),sent:null};"
        "var nav={wakeLock:{request:function(){st.req++;"
        "if(mode==='reject'){var e=new Error('no');e.name='NotAllowedError';return Promise.reject(e);}"
        "var s={addEventListener:function(){},release:function(){st.released++;return Promise.resolve();}};"
        "st.sent=s;return Promise.resolve(s);}}};"
        "var doc={hidden:false,querySelectorAll:function(){return [st.btn];}};"
        "var toast=function(m){st.toasts.push(m);};"
        "var api=new Function('navigator','document','toast'," + json.dumps(block + "\nreturn {toggle:wakeToggle,visible:wakeVisible,isOn:function(){return wakeOn;},getWake:function(){return wake;}};") + ")(nav,doc,toast);"
        "st.api=api;st.nav=nav;st.doc=doc;return st;}"
        "var sleep=function(ms){return new Promise(function(r){setTimeout(r,ms);});};"
        "var fails=[];function ck(n,c,x){console.log((c?'PASS ':'FAIL ')+n+(c?'':' ['+(x||'')+']'));if(!c)fails.push(n);}"
        "(async function(){"
        "var A=mk('reject');A.api.toggle();await sleep(30);"
        "ck('wake: отказ — понятное сообщение',A.toasts.join(' ').indexOf('держать экран')>=0,A.toasts.join('|'));"
        "ck('wake: отказ — aria-pressed=false',A.btn.attrs['aria-pressed']==='false'&&A.api.isOn()===false,A.btn.attrs['aria-pressed']);"
        "var B=mk('ok');B.api.toggle();await sleep(30);"
        "ck('wake: включение — sentinel и aria-pressed=true',B.api.isOn()===true&&B.api.getWake()!==null&&B.btn.attrs['aria-pressed']==='true'&&B.btn.textContent.indexOf('Экран не гаснет')>=0,B.btn.textContent);"
        "B.api.toggle();await sleep(10);"
        "ck('wake: повторный клик — release',B.released===1&&B.api.isOn()===false&&B.api.getWake()===null&&B.btn.attrs['aria-pressed']==='false',B.released);"
        "var C=mk('ok');C.api.toggle();await sleep(30);"
        "C.doc.hidden=true;C.api.visible();await sleep(10);"
        "ck('wake: вкладка скрыта — release',C.released===1&&C.api.getWake()===null,C.released);"
        "C.doc.hidden=false;var before=C.req;C.api.visible();await sleep(30);"
        "ck('wake: возврат — повторный запрос',C.req===before+1&&C.api.isOn()===true&&C.api.getWake()!==null,C.req-before);"
        "process.exit(fails.length?1:0);})();"
    )
    with tempfile.NamedTemporaryFile("w", suffix=".js", delete=False, encoding="utf-8") as f:
        f.write(js)
    r = subprocess.run([node, f.name], capture_output=True, text=True)
    os.unlink(f.name)
    okn = sum(1 for ln in r.stdout.splitlines() if ln.startswith("PASS"))
    check("wake: Node — отказ, включение, release, возврат из фона",
          r.returncode == 0 and not any(ln.startswith("FAIL") for ln in r.stdout.splitlines()) and okn == 6,
          f"rc={r.returncode} n={okn} " + (r.stdout + r.stderr)[:500])

print("ИТОГО: упало", len(fails))
sys.exit(1 if fails else 0)
