"""Свободный секундомер на странице рецепта.

Статика: маркеры, ключ cook_sw, отсутствие кнопки звука и cook_mute, дефолт
alarm:0, SVG-иконка запуска, дефолт 5 минут на шестерёнке (touched),
прогресс-шкала --p, красный овал сигнала, прямой navigator.vibrate, степпер,
состояния, контракт таймеров шагов, версия кэша. Функции: переходы
idle/run/pause/ring, границы сигнала, повторный тик, возврат из свёрнутой
вкладки и остановка общего интервала.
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


def check(name, cond, extra=""):
    print(("PASS " if cond else "FAIL ") + name + ("" if cond else "  [" + str(extra) + "]"))
    if not cond:
        fails.append(name)


html = open(os.path.join(PROJ, "web", "index.html"), encoding="utf-8").read()
swjs = open(os.path.join(PROJ, "web", "sw.js"), encoding="utf-8").read()

blocks = re.findall(r"/\*COOKSW-START\*/(.*?)/\*COOKSW-END\*/", html, re.S)
sw_js = next((b for b in blocks if "var SW=" in b), "")
sw_css = next((b for b in blocks if "#sw{" in b), "")
idle = sw_js[sw_js.find('if(SW.s==="idle")return'):sw_js.find('if(SW.s==="pause")')] if sw_js else ""

# ---------- 1. Статика ----------
check("1. маркеры COOKSW-START/END есть", bool(blocks), "blocks=%d" % len(blocks))
check("1. отдельный ключ cook_sw", '"cook_sw"' in sw_js)
check("1. кнопки звука и ключа cook_mute нет",
      '"cook_mute"' not in html and 'data-sw="mute"' not in html and "swMuted" not in html)
check("1. секундомер не пишет в timers", 'ls("timers"' not in sw_js and "ls('timers'" not in sw_js)
check("1. сигнал по умолчанию выключен (alarm:0)",
      "alarm:0" in sw_js.replace(" ", "") and "):0" in sw_js)
check("1. кнопка запуска — SVG-иконка секундомера",
      "<svg" in idle and "▶" not in idle and "aria-hidden=\"true\"" in idle and
      "viewBox=\"0 0 24 24\"" in idle and "circle cx=\"12\" cy=\"13.5\"" in idle)
check("1. шестерёнка по умолчанию даёт 5 минут",
      "SW.touched" in sw_js and "SW.alarm=5" in sw_js.replace(" ", "") and "touched:SW.touched" in sw_js)
check("1. reset сбрасывает touched",
      'a==="reset"' in sw_js and "SW.touched=false" in sw_js[sw_js.find('a==="reset"'):sw_js.find('a==="gear"')])
check("1. степпер: dec/inc без пресетов",
      'data-sw="dec"' in sw_js and 'data-sw="inc"' in sw_js and "preset" not in sw_js.lower())
check("1. состояния idle/run/pause/ring размечены",
      all(x in sw_js for x in ["sw-round", "sw-pill", "ring", "pause"]))
check("1. у кнопок есть aria-label", sw_js.count("aria-label") >= 5)
check("1. контейнер #sw скрыт и позиционирован",
      'id="sw"' in html and "hidden" in html[html.find('id="sw"'):html.find('id="sw"') + 80] and
      "position:fixed" in sw_css.replace(" ", "") and "z-index:66" in sw_css.replace(" ", ""))
check("1. у заголовка рецепта зарезервировано место",
      "has-sw" in html and "h1.has-sw" in sw_css and "SW.mount()" in html[html.find("function showRecipe"):html.find("function scaleBar")])
check("1. show() снимает секундомер без открытого рецепта", "SW.unmount()" in html[html.find("function show(tab)"):html.find("function warm()")])
check("1. аккордеон монтирует/снимает секундомер",
      "SW.mount()" in html[html.find('if(b=t.closest(".acc-head"))'):html.find('if(b=t.closest(".acc-head"))') + 500] and
      "SW.unmount()" in html[html.find('if(b=t.closest(".acc-head"))'):html.find('if(b=t.closest(".acc-head"))') + 500])
check("1. data-sw обрабатывается общим делегированным кликом",
      'closest("[data-sw]")' in html and "swClick(" in html)
check("1. прогресс-шкала: ::before с width:var(--p)",
      ".sw-pill::before" in sw_css and "width:var(--p" in sw_css.replace(" ", "") and
      "height:3px" in sw_css.replace(" ", "") and "linear-gradient" in sw_css)
check("1. ширину --p выставляет JS",
      "--p" in sw_js and "setProperty" in sw_js)
check("1. сработавший овал красный", ".sw-pill.ring{background:var(--danger)" in sw_css.replace(" ", ""))
check("1. сигнал вибрирует напрямую", "navigator.vibrate([250,120,250,120,350])" in sw_js.replace(" ", "") and
      "userActivation" not in sw_js)
check("1. beep звонит всегда",
      "function beep" in html and "swMuted()" not in html[html.find("function beep"):html.find("function toast")])
check("1. контракт таймеров шагов не сломан",
      all(x in html for x in ["data-tm-start", "data-tm-stop", "tm run", "tm ok", "tm end",
                              "можно снимать", "Время вышло", "сигнал на"]))
check("1. версия кэша SW поднята до v39", 'kitchen-shell-v39' in swjs and 'kitchen-shell-v38' not in swjs)
check("1. test_cook_sw подключён к run_all.sh",
      "test_cook_sw" in open(os.path.join(PROJ, "tests", "run_all.sh"), encoding="utf-8").read())

# ---------- 2. Node: поведение секундомера ----------
NODE = r'''
var store={};
function ls(k,v){if(v===undefined)return Object.prototype.hasOwnProperty.call(store,k)?store[k]:null;store[k]=String(v);return null;}
var toasts=[],beeps=[],vibrations=[];
function toast(m){toasts.push(String(m));}
function beep(n,p){beeps.push({n:n,p:p||null});}
var NOW=1000000;Date.now=function(){return NOW;};
var tick=null,TM={};
function tmTick(){}

function parseAttrs(s){
  var a={},re=/([a-zA-Z0-9_:-]+)(?:="([^"]*)")?/g,m;
  while((m=re.exec(s))){if(m[1])a[m[1]]=m[2]!==undefined?m[2]:"";}
  return a;
}
function makeNode(tag,attrs,parent){
  var n={tag:(tag||"div").toLowerCase(),attrs:attrs||{},children:[],_text:"",parent:parent||null,_html:""};
  n.className=n.attrs["class"]||"";n.id=n.attrs.id||"";
  Object.defineProperty(n,"hidden",{get:function(){return Object.prototype.hasOwnProperty.call(this.attrs,"hidden");},set:function(v){if(v)this.attrs.hidden="";else delete this.attrs.hidden;}});
  Object.defineProperty(n,"textContent",{get:function(){var s=this._text||"";for(var i=0;i<this.children.length;i++)s+=this.children[i].textContent;return s;},set:function(v){this._text=String(v);this.children=[];}});
  n.getAttribute=function(k){return Object.prototype.hasOwnProperty.call(this.attrs,k)?this.attrs[k]:null;};
  n.setAttribute=function(k,v){this.attrs[k]=String(v);if(k==="class")this.className=String(v);if(k==="id")this.id=String(v);};
  n.removeAttribute=function(k){delete this.attrs[k];if(k==="class")this.className="";if(k==="id")this.id="";};
  n._style={};
  n.style={setProperty:function(k,v){n._style[k]=String(v);},getPropertyValue:function(k){return Object.prototype.hasOwnProperty.call(n._style,k)?n._style[k]:"";}};
  if(n.attrs.style){String(n.attrs.style).split(";").forEach(function(d){var i=d.indexOf(":");if(i>0)n._style[d.slice(0,i).trim()]=d.slice(i+1).trim();});}
  n.matches=function(sel){
    sel=String(sel||"");
    if(sel.charAt(0)==="."){var ps=sel.slice(1).split(".");for(var pi=0;pi<ps.length;pi++){if((" "+this.className+" ").indexOf(" "+ps[pi]+" ")<0)return false;}return true;}
    if(sel.charAt(0)==="#")return this.id===sel.slice(1);
    var am=/^\[([a-zA-Z0-9_:-]+)(?:="([^"]*)")?\]$/.exec(sel);
    if(am){var v=this.attrs[am[1]];if(v===undefined)return false;return am[2]===undefined||String(v)===am[2];}
    return this.tag===sel.toLowerCase();
  };
  n.querySelector=function(sel){for(var i=0;i<this.children.length;i++){var c=this.children[i];if(c.matches(sel))return c;var d=c.querySelector(sel);if(d)return d;}return null;};
  n.querySelectorAll=function(sel){var out=[];for(var i=0;i<this.children.length;i++){var c=this.children[i];if(c.matches(sel))out.push(c);out=out.concat(c.querySelectorAll(sel));}return out;};
  n.closest=function(sel){var x=this;while(x){if(x.matches&&x.matches(sel))return x;x=x.parent;}return null;};
  Object.defineProperty(n,"innerHTML",{get:function(){return this._html||"";},set:function(v){this._html=String(v);this.children=[];this._text="";var p=parseHTML(v,this);this.children=p.children;}});
  return n;
}
function parseHTML(str,parent){
  var root=makeNode("div","",parent),stack=[root];
  var re=/<(\/?)([a-zA-Z0-9]+)((?:"[^"]*"|'[^']*'|[^>"'])*?)(\/?)>|([^<]+)/g,m;
  while((m=re.exec(str))){
    if(m[5]!==undefined){if(m[5])stack[stack.length-1]._text+=m[5];}
    else if(m[1]==="/"){if(stack.length>1)stack.pop();}
    else{var node=makeNode(m[2],parseAttrs(m[3]),stack[stack.length-1]);stack[stack.length-1].children.push(node);if(!m[4]&&node.tag!=="input"&&node.tag!=="br")stack.push(node);}
  }
  return root;
}
var swRoot=makeNode("div",{id:"sw",hidden:""},null);
var docL={};
var document={
  hidden:false,
  addEventListener:function(n,f){(docL[n]=docL[n]||[]).push(f);},
  getElementById:function(id){return id==="sw"?swRoot:null;},
  querySelector:function(sel){if(sel.indexOf("#sw ")==0)return swRoot.querySelector(sel.slice(4));return swRoot.querySelector(sel);},
  querySelectorAll:function(){return [];},
  createElement:function(t){return makeNode(t,"",null);}
};
var winL={};
var window={addEventListener:function(n,f){(winL[n]=winL[n]||[]).push(f);}};
var navigator={vibrate:function(p){vibrations.push(p);}};
var intervals={},nextI=1,activeI=0;
function setInterval(fn,ms){var id=nextI++;intervals[id]={fn:fn,ms:ms};activeI++;return id;}
function clearInterval(id){if(intervals[id]){delete intervals[id];activeI--;}}
var timeouts={},nextT=1;
function setTimeout(fn,ms){var id=nextT++;timeouts[id]={fn:fn,ms:ms};return id;}
function clearTimeout(id){delete timeouts[id];}

__SWJS__

function btn(sw){return makeNode("button",{"data-sw":sw},null);}
function q(sel){return swRoot.querySelector(sel);}
function pct(){var p=q(".sw-pill");return p?p.style.getPropertyValue("--p"):"";}
function pnum(){var v=pct();return v?parseFloat(v):NaN;}
function vibLast(){return vibrations.length?vibrations[vibrations.length-1]:null;}
function same(a,b){return !!a&&a.length===b.length&&a.every(function(x,i){return x===b[i];});}
var out={};

SW.mount();
out.idle=SW.s==="idle"&&q(".sw-start")!==null&&q(".sw-mute")===null&&SW.alarm===0&&q(".sw-badge")===null;
out.noMuteKey=!Object.prototype.hasOwnProperty.call(store,"cook_mute");
out.icon=q(".sw-start").querySelector("svg")!==null&&q(".sw-start").textContent.indexOf("▶")<0;
swClick(btn("start"));
out.run=SW.s==="run"&&q(".sw-pill.run")!==null&&q(".sw-time").textContent==="00:00"&&q(".sw-badge")===null;
NOW+=5000;SW.tick();
out.t5=q(".sw-time").textContent==="00:05";
out.p0=!(pnum()>0);

swClick(btn("gear"));
out.gearDefault=SW.alarm===5&&q(".sw-set")!==null&&!q(".sw-set").hidden&&
  q(".sw-set-v").textContent==="5 мин"&&q(".sw-badge")!==null&&q(".sw-badge").textContent==="5";
NOW+=6000;SW.tick();
var gp=pnum();
out.gearProgress=gp>1&&gp<6;

for(var i=0;i<5;i++)swClick(btn("dec"));
var aZero=SW.alarm===0&&q(".sw-set-v").textContent==="выкл"&&q(".sw-badge")===null;
out.zero=aZero;
swClick(btn("gear"));swClick(btn("gear"));
out.manualOff=SW.alarm===0&&q(".sw-set-v").textContent==="выкл"&&q(".sw-badge")===null;
for(var i=0;i<200;i++)swClick(btn("inc"));
var aMax=SW.alarm===180;
for(var i=0;i<200;i++)swClick(btn("dec"));
var aMin=SW.alarm===0;
out.bounds=aMax&&aMin;

swClick(btn("reset"));
out.resetTouched=SW.touched===false&&SW.s==="idle";
swClick(btn("start"));
swClick(btn("gear"));
out.regain=SW.alarm===5&&q(".sw-badge")!==null&&q(".sw-badge").textContent==="5";
for(var i=0;i<4;i++)swClick(btn("dec"));

NOW+=7000;SW.tick();
swClick(btn("pause"));
out.pause=SW.s==="pause"&&q(".sw-pill.pause")!==null&&q(".sw-time").textContent==="00:07"&&
  pnum()>10&&pnum()<13;
NOW+=10000;SW.tick();
var frozen=q(".sw-time").textContent;
swClick(btn("resume"));NOW+=3000;SW.tick();
out.resume=frozen==="00:07"&&q(".sw-time").textContent==="00:10";

swClick(btn("reset"));
out.reset=SW.s==="idle"&&q(".sw-pill")===null&&activeI===0;

swClick(btn("start"));
swClick(btn("gear"));
for(var i=0;i<4;i++)swClick(btn("dec"));
NOW+=60000;SW.tick();
var ringBeeps=beeps.length,ringToasts=toasts.length,ringVib=vibrations.length;
out.ring=SW.s==="run"&&SW.ring===true&&q(".sw-pill.ring")!==null&&ringBeeps===1&&ringToasts===1;
out.vibrate=ringVib===1&&same(vibLast(),[250,120,250,120,350]);
SW.tick();
out.ringOnce=beeps.length===ringBeeps&&toasts.length===ringToasts&&vibrations.length===ringVib;

swClick(btn("reset"));
swClick(btn("start"));
swClick(btn("gear"));
for(var i=0;i<4;i++)swClick(btn("dec"));
NOW+=70000;document.hidden=false;
var vis=docL["visibilitychange"]||[];
for(var i=0;i<vis.length;i++)vis[i]();
out.visibility=SW.ring===true&&q(".sw-pill.ring")!==null;

// возврат на вкладку при неподтверждённом сигнале повторяет вибрацию
var vibBefore=vibrations.length;document.hidden=true;
for(var i=0;i<vis.length;i++)vis[i]();
document.hidden=false;var vibHidden=vibrations.length;
for(var i=0;i<vis.length;i++)vis[i]();
out.revibrate=vibrations.length>Math.max(vibBefore,vibHidden)&&same(vibLast(),[250,120,250,120,350]);

swClick(btn("reset"));
out.noIntervals=activeI===0;

var saved={};try{saved=JSON.parse(store["cook_sw"]||"{}");}catch(e){}
out.saved=saved.s==="idle"&&typeof saved.alarm==="number"&&saved.alarm===0&&typeof saved.touched==="boolean";
out.savedTouched=saved.touched===false;

console.log(JSON.stringify(out));
'''

# Отдельный прогон: в localStorage уже лежит старый alarm; новый запуск должен быть чистым.
NODE_PRELOAD = NODE.split("__SWJS__")[0] + r'''
store["cook_sw"]=JSON.stringify({s:"idle",t0:0,acc:0,alarm:1,ring:false,touched:true});
__SWJS__

function btn(sw){return makeNode("button",{"data-sw":sw},null);}
function q(sel){return swRoot.querySelector(sel);}
function pct(){var p=q(".sw-pill");return p?p.style.getPropertyValue("--p"):"";}
function pnum(){var v=pct();return v?parseFloat(v):NaN;}
var out={};

SW.mount();
out.loadedAlarm=SW.alarm===1&&SW.touched===true;
swClick(btn("start"));
out.cleanAlarm=SW.alarm===0&&SW.touched===false;
out.noBadge=q(".sw-badge")===null;
out.savedClean=(function(){var s={};try{s=JSON.parse(store["cook_sw"]||"{}");}catch(e){}return s.alarm===0&&s.touched===false;})();
NOW+=30000;SW.tick();
out.noProgress=!(pnum()>0);
swClick(btn("gear"));
out.gearFive=SW.alarm===5&&q(".sw-badge")!==null&&q(".sw-badge").textContent==="5";
NOW+=120000;SW.tick();
var gp=pnum();
out.gearScale=gp>0&&gp<=100;

console.log(JSON.stringify(out));
'''

if sw_js:
    def run_node(template):
        js = template.replace("__SWJS__", sw_js)
        with tempfile.NamedTemporaryFile("w", suffix=".js", delete=False, encoding="utf-8") as f:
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

    node = shutil.which("node")
    if not node:
        print("PASS нет node: поведенческие проверки пропущены")
    else:
        res = run_node(NODE)
        check("2. Node: старт из покоя без кнопки звука, alarm 0",
              res.get("idle") and res.get("noMuteKey") and res.get("run") and res.get("t5"), res)
        check("2. Node: на кнопке запуска SVG, а не треугольник", res.get("icon"), res)
        check("2. Node: без сигнала прогресс не растёт", res.get("p0"), res)
        check("2. Node: шестерёнка даёт 5 мин, бейдж и шкалу",
              res.get("gearDefault") and res.get("gearProgress"), res)
        check("2. Node: ручной 0 остаётся «выкл» при повторном открытии", res.get("zero") and res.get("manualOff"), res)
        check("2. Node: границы 0..180", res.get("bounds"), res)
        check("2. Node: reset сбрасывает touched и возвращает 5 мин", res.get("resetTouched") and res.get("regain"), res)
        check("2. Node: пауза, продолжение и сброс", res.get("pause") and res.get("resume") and res.get("reset"), res)
        check("2. Node: сигнал один раз и висит до сброса", res.get("ring") and res.get("ringOnce"), res)
        check("2. Node: при сигнале вызывается navigator.vibrate", res.get("vibrate"), res)
        check("2. Node: возврат из свёрнутой вкладки даёт сигнал", res.get("visibility"), res)
        check("2. Node: возврат при сигнале повторяет вибрацию", res.get("revibrate"), res)
        check("2. Node: после сброса активных интервалов нет, touched сохранён",
              res.get("noIntervals") and res.get("saved") and res.get("savedTouched"), res)

        pre = run_node(NODE_PRELOAD)
        check("2. Node: старый alarm в cook_sw не протекает в новый запуск",
              pre.get("loadedAlarm") and pre.get("cleanAlarm") and pre.get("noBadge") and
              pre.get("savedClean") and pre.get("noProgress"), pre)
        check("2. Node: после чистого старта шестерёнка даёт 5 мин",
              pre.get("gearFive") and pre.get("gearScale"), pre)
else:
    check("2. Node: блок COOKSW найден", False, "нет блока с var SW=")

print("ИТОГО: упало", len(fails))
sys.exit(1 if fails else 0)
