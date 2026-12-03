"""Поделиться рецептом: ссылка из бота и сайта, страница с продуктами, магазинами, шагами и таймерами, пересчёт порций, картинка превью."""
import asyncio
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
import time
from datetime import datetime as dt

PROJ = "/tmp/ct"
os.chdir(PROJ)
sys.path.insert(0, PROJ)
for f in ("usage_sh.db", "accounts_sh.db", "accounts_sh.db-wal", "accounts_sh.db-shm", "user_data.json"):
    if os.path.exists(f):
        os.remove(f)
os.environ["USAGE_DB"] = PROJ + "/usage_sh.db"
os.environ["ACCOUNTS_DB"] = PROJ + "/accounts_sh.db"
os.environ["WEB_DATA_DIR"] = "web_data_sh"

from aiogram.client.bot import Bot
from aiogram.client.session.base import BaseSession
from aiogram.types import CallbackQuery, Chat, Message, Update, User
from fastapi.testclient import TestClient

import tg_safety
tg_safety.FloodGuard.__init__.__defaults__ = (100000, 10)
import accounts
import bot as botmod
import recipe_share as rs
import web_api
import web_db

fails = []


def check(n, c, x=""):
    print(("PASS " if c else "FAIL ") + n + ("" if c else f"  [{x}]"))
    if not c:
        fails.append(n)


R = ("🍽 Куриный суп\n\n⏱ Время: 40 мин | 👥 Порций: 2 | 🔥 Способ: Плита\n\n*Пищевая ценность (на 1 порцию):*\nКалорийность: 350 ккал | Б: 30 г | Ж: 9 г | У: 30 г\n\n"
     "*Продукты:*\n- Курица (филе) — 300 г\n- Рис — 100 г\n- Соль, перец — по вкусу\n\n*Инструкция:*\n1. Сварите курицу 25–30 минут.\n2. Добавьте рис, варите 15 мин.\n3. Посолите.\n\n💡 Совет: зелень добавьте в конце.")
d = rs.parse(R)
check("разбор: название, сведения, продукты, шаги, совет, порции", d["title"] == "Куриный суп" and len(d["products"]) == 3 and len(d["steps"]) == 3 and d["tips"] and d["servings"] == 2
      and any("Калорийность" in i for i in d["info"]), json.dumps(d, ensure_ascii=False)[:400])
check("продукт: название и количество отдельно", d["products"][0]["name"] == "Курица (филе)" and d["products"][0]["amount"] == "300 г")
check("поиск в магазине по чистому названию", all("Курица" in u or "%D0%9A%D1%83%D1%80%D0%B8%D1%86%D0%B0" in u for u in d["products"][0]["links"].values()) and "%28" not in list(d["products"][0]["links"].values())[0])
check("«Соль, перец» — одна строка, поиск по первому", d["products"][2]["name"] == "Соль, перец" and "%2C" not in list(d["products"][2]["links"].values())[0])
check("таймеры у шагов", d["steps"][0]["timers"] == [[25, 30]] or d["steps"][0]["timers"] == [(25, 30)], str(d["steps"][0]))
check("шаг без времени без таймера", not d["steps"][2]["timers"])
try:
    rs.create(1, "", "просто текст без рецепта, тут нет ни продуктов, ни шагов")
    bad = True
except ValueError:
    bad = False
check("не рецепт: понятный отказ", not bad)
rid = rs.create(1, "", R)
check("тот же рецепт — та же ссылка", rs.create(1, "", R) == rid)

_uid_ttl = 999001
_old = rs.create(_uid_ttl, "", R)
accounts._q("UPDATE shared_recipes SET ts=? WHERE id=?", (time.time() - 31 * 86400, _old))
rs.create(_uid_ttl, "", R + "\n\n💡 Совет: подавайте горячим.")
_gone = accounts._q("SELECT COUNT(*) FROM shared_recipes WHERE id=?", (_old,), one=True)[0]
check("TTL: просроченная ссылка удаляется при создании", _gone == 0, str(_gone))

C = 798001
user, chat = User(id=C, is_bot=False, first_name="T"), Chat(id=C, type="private")


class FakeSession(BaseSession):
    def __init__(self):
        super().__init__()
        self.calls = []

    async def close(self):
        pass

    async def make_request(self, bot, method, timeout=None):
        name = type(method).__name__
        self.calls.append((name, method.model_dump(exclude_none=True)))
        if name in ("SendMessage",):
            return Message(message_id=9900, date=dt.now(), chat=chat, text="x").as_(bot)
        return True

    async def stream_content(self, *a, **k):
        raise NotImplementedError


async def main():
    s = FakeSession()
    b = Bot(token="42:TEST", session=s)
    kb = botmod.recipe_kb(R, C)
    check("бот: «Поделиться» под рецептом в ряд с PDF", any([x.callback_data for x in row] == ["fav:save", "pdf:r", "rs:mk"] or ("pdf:r" in [x.callback_data for x in row] and "rs:mk" in [x.callback_data for x in row]) for row in kb.inline_keyboard), str([[x.callback_data for x in r] for r in kb.inline_keyboard]))
    plain = R.replace("*", "")
    m = Message(message_id=700, date=dt.now(), chat=chat, text=plain, reply_markup=kb)
    await botmod.dp.feed_update(b, Update(update_id=1, callback_query=CallbackQuery(id="1", from_user=user, chat_instance="x", message=m, data="rs:mk")))
    p = next((d for n, d in reversed(s.calls) if n == "SendMessage"), {})
    check("бот: ссылка на рецепт и кнопки открыть/переслать", "/rc/" in p.get("text", "") and "t.me/share" in str(p.get("reply_markup")), str(p)[:300])
    rid2 = p.get("text", "").split("/rc/")[1].split()[0] if "/rc/" in p.get("text", "") else ""
    check("бот: страница рецепта создана", rs.get(rid2) and rs.get(rid2)["title"] == "Куриный суп")


asyncio.run(main())

cl = TestClient(web_api.app)
dev = cl.post("/api/device").json()["device"]
r = cl.post("/api/share-recipe", json={"title": "Куриный суп", "text": R}, headers={"X-Device": dev})
check("сайт: ссылка на рецепт", r.status_code == 200 and "/rc/" in r.json()["url"], r.text)
rid3 = r.json()["url"].split("/rc/")[1]
pg = cl.get(f"/rc/{rid3}")
check("страница открывается без входа, не индексируется", pg.status_code == 200 and "noindex" in pg.text and "Куриный суп" in pg.text and pg.headers.get("x-robots-tag") == "noindex")
check("страница: превью-картинка и ссылка на помощника", f"/rc/{rid3}.png" in pg.text and "utm_source=recipe" in pg.text and "Открыть помощника" in pg.text)
img = cl.get(f"/rc/{rid3}.png")
check("картинка превью рисуется", img.status_code == 200 and img.content[:4] == b"\x89PNG")
dj = cl.get(f"/rc/{rid3}/data?to=4").json()
check("пересчёт порций на странице", dj["servings"] == 4 and dj["products"][0]["amount"] == "600 г", str(dj)[:300])
check("чужой номер: не найдено", cl.get("/rc/zzzzzzzzzzzz").status_code == 404 and cl.get("/rc/zzzzzzzzzzzz/data").status_code == 404)
idx = open("web/index.html", encoding="utf-8").read()
check("сайт: кнопка «Поделиться рецептом»", "data-share-r" in idx and "/api/share-recipe" in idx)
node = shutil.which("node")
if node:
    js = re.search(r"<script>(.*)</script>", pg.text, re.S).group(1)
    with tempfile.NamedTemporaryFile("w", suffix=".js", delete=False, encoding="utf-8") as f:
        f.write(js)
    r = subprocess.run([node, "--check", f.name], capture_output=True, text=True)
    os.unlink(f.name)
    check("скрипт страницы без синтаксических ошибок", r.returncode == 0, r.stderr[:300])

# ---------- фолбэк шаринга и валидация текста ----------
r = cl.post("/api/share-recipe", json={"title": "x", "text": "аб"}, headers={"X-Device": dev})
check("сайт: короткий текст — 400 с человеческим текстом", r.status_code == 400 and isinstance(r.json().get("detail"), str)
      and "рецепт" in r.json()["detail"].lower(), r.text[:200])

LONG = R + "\n" + ("а" * 13000)
r = cl.post("/api/share-recipe", json={"title": "Длинный", "text": LONG}, headers={"X-Device": dev})
rid_long = r.json()["url"].split("/rc/")[1] if r.status_code == 200 else ""
check("сайт: текст 12001+ принимается и обрезан до 12000", r.status_code == 200 and rid_long and len(rs.get(rid_long)["text"]) == 12000, r.text[:200])

dev_acc = cl.post("/api/device").json()["device"]
accounts.link_device_vk(web_db.device_id(dev_acc), 777002)
r = cl.post("/api/share-recipe", json={"title": "Куриный суп", "text": R}, headers={"X-Device": dev_acc})
rid_acc = r.json()["url"].split("/rc/")[1] if r.status_code == 200 else ""
check("сайт: вошедшее устройство — 200, страница и картинка", r.status_code == 200 and rid_acc
      and cl.get(f"/rc/{rid_acc}").status_code == 200 and cl.get(f"/rc/{rid_acc}.png").status_code == 200, r.text[:200])
check("сайт: гость — страница и картинка", cl.get(f"/rc/{rid3}").status_code == 200 and cl.get(f"/rc/{rid3}.png").status_code == 200)

idx = open("web/index.html", encoding="utf-8").read()
mt = re.search(r"/\*SHARE-HELPERS-START\*/(.*?)/\*SHARE-HELPERS-END\*/", idx, re.S)
block = mt.group(1) if mt else ""
check("фолбэк: помощник между маркерами", bool(block) and "function shareLink" in block and "function copyLink" in block)
check("фолбэк: canShare, inline-строка и копирование", "canShare" in block and "data-copy-url" in block and "input readonly" in block.lower())
check("фолбэк: пустых catch в помощнике нет", ".catch(function(){})" not in block)
check("фолбэк: три копии заменены на shareLink", idx.count("shareLink(") >= 3
      and "navigator.share({title:sr.title" not in idx and "navigator.share({title:title,url:j.url})" not in idx)
check("фолбэк: обработчик data-copy-url в общем click", 't.closest("[data-copy-url]")' in idx and "execCommand" in idx)

i_cache = idx.find("SHARE_URLS[")
i_call = idx.find('call("POST","/api/share-recipe"')
check("лист: кэш в data-share-r проверяется до запроса", "var SHARE_URLS={}" in block and i_cache >= 0 and i_call > i_cache, f"{i_cache}/{i_call}")
check("лист: ветка data-share-send в общем click", 't.closest("[data-share-send]")' in idx and "function shareSend" in block)
check("лист: offerSend создаёт кнопку «Отправить»", "function offerSend" in block and "data-share-send" in block
      and "data-share-title" in block and "Отправить в мессенджер" in block)
check("лист: друзьям возвращён share_text", "shareLink(c.url,c.title,btn,c.text)" in idx and "d.share_text" in idx)

# ---------- прогрев ссылки: первый клик сразу открывает лист ----------
check("прогрев: shareKey и warmShare в помощниках",
      "function shareKey(" in block and "function warmShare(" in block)
check("прогрев: ключ кэша считается одной функцией",
      "function shareKey(title,text)" in block and "shareKey(" in block)
m_act = re.search(r"function actions\(title,text,noSave\)\{(.*?)\n  \}", idx, re.S)
act = m_act.group(1) if m_act else ""
check("прогрев: кнопка шаринга использует shareKey",
      "shareKey(title,text)" in act and 'data-share-r="' in act,
      act[:200])
check("прогрев: Set защищает от повторного POST",
      "SHARE_WARM=new Set()" in block and "SHARE_WARM.has(key)" in block
      and "SHARE_WARM.add(key)" in block)
def _seg(a, b):
    i = idx.find(a)
    j = idx.find(b, i + 1) if i >= 0 else -1
    return idx[i:j] if i >= 0 and j > i else ""


check("прогрев: одиночный рецепт и меню дня прогреваются",
      "warmShare(" in _seg("function showRecipe(res)", "function scaleBar")
      and "warmShare(" in _seg("function dayHTML(d)", "function weekHTML"))
check("прогрев: список карточек сам ссылки не создаёт",
      "warmShare(" not in _seg("function viewFavs()", "function viewBook")
      and "warmShare(" not in _seg("function viewBook()", "var VIEWS=")
      and "shareKey(f.title,f.text)" in _seg("function viewFavs()", "function viewBook")
      and "shareKey(r.title,r.text)" in _seg("function viewBook()", "var VIEWS="))
check("прогрев: ссылка готовится при раскрытии карточки",
      "data-warm" in idx and "warmShare(wk,wr.title,wr.text)" in idx)
check("прогрев: стоп-флаг после 429/400 про лимит",
      "SHARE_WARM_OFF" in block and "SHARE_WARM_OFF=true" in block
      and "e.status===429" in block and "e.status===400" in block)
check("прогрев: лимит новых ссылок поднят до 100", rs.MAX_NEW_PER_HOUR == 100,
      str(rs.MAX_NEW_PER_HOUR))
_rs_src = open("recipe_share.py", encoding="utf-8").read()
check("прогрев: просроченные ссылки чистятся при создании",
      "DELETE FROM shared_recipes WHERE ts<?" in _rs_src)

if node:
    js = ("var __copied=[];"
          "var nav={share:function(){var e=new Error('no');e.name='NotAllowedError';return Promise.reject(e);},"
          "canShare:function(){return true;},clipboard:{writeText:function(u){__copied.push(u);return Promise.resolve();}}};"
          "var __html='';var anchor={insertAdjacentHTML:function(p,h){__html+=h;}};"
          "var esc=function(s){return String(s).replace(/[&<>\"]/g,function(c){return {'&':'&amp;','<':'&lt;','>':'&gt;','\"':'&quot;'}[c];});};"
          "var toast=function(){};"
          "var shareLink=new Function('navigator','esc','toast'," + json.dumps(block + "\nreturn shareLink;") + ")(nav,esc,toast);"
          "shareLink('https://menu.ymayaka.ru/rc/test123','Тест',anchor);"
          "setTimeout(function(){var ok=__copied.length===1&&__copied[0].indexOf('/rc/test123')>0&&__html.indexOf('data-copy-url')>0;"
          "console.log((ok?'PASS':'FAIL')+' фолбэк: при отказе share ссылка скопирована и видна');process.exit(ok?0:1);},30);")
    with tempfile.NamedTemporaryFile("w", suffix=".js", delete=False, encoding="utf-8") as f:
        f.write(js)
    r = subprocess.run([node, f.name], capture_output=True, text=True)
    os.unlink(f.name)
    check("фолбэк: Node — отказ share ведёт к копированию", r.returncode == 0 and "PASS" in r.stdout, (r.stdout + r.stderr)[:300])

if node:
    js2 = ("function El(h){this.className='share-line';this.innerHTML=h||'';this.parentNode=null;}"
           "El.prototype.insertAdjacentHTML=function(p,h){this.innerHTML+=h;};"
           "El.prototype.querySelector=function(sel){var k=String(sel).replace(/^\\[|\\]$/g,'');return this.innerHTML.indexOf(k)>=0?{found:true}:null;};"
           "function mk(mode){var st={copied:[],sent:0,last:null};"
           "var nav={canShare:function(){return true;},clipboard:{writeText:function(u){st.copied.push(u);return Promise.resolve();}},"
           "share:function(p){st.sent++;st.last=p;"
           "if(mode==='reject'){var e=new Error('no');e.name='NotAllowedError';return Promise.reject(e);}"
           "if(mode==='abort'){var a=new Error('abort');a.name='AbortError';return Promise.reject(a);}"
           "return Promise.resolve();}};"
           "var anchor={nextElementSibling:null,insertAdjacentHTML:function(pos,h){var el=new El(h);el.parentNode=anchor;anchor.nextElementSibling=el;}};"
           "var esc=function(s){return String(s);};var toast=function(){};"
           "var api=new Function('navigator','esc','toast'," + json.dumps(block + "\nreturn {shareLink:shareLink,shareSend:shareSend,shareFromCache:shareFromCache,SHARE_URLS:SHARE_URLS};") + ")(nav,esc,toast);"
           "st.anchor=anchor;st.api=api;st.nav=nav;return st;}"
           "var sleep=function(ms){return new Promise(function(r){setTimeout(r,ms);});};"
           "var fails=[];function ck(n,c,x){console.log((c?'PASS ':'FAIL ')+n+(c?'':' ['+x+']'));if(!c)fails.push(n);}"
           "(async function(){"
           "var A=mk('reject');A.api.shareLink('https://menu.ymayaka.ru/rc/test123','Тест',A.anchor);await sleep(30);"
           "var lineA=A.anchor.nextElementSibling;"
           "ck('лист: отказ share показывает строку и кнопку «Отправить»',!!lineA&&lineA.innerHTML.indexOf('input readonly')>0&&lineA.innerHTML.indexOf('data-share-send')>0&&lineA.innerHTML.indexOf('Отправить в мессенджер')>0,lineA?lineA.innerHTML:'no line');"
           "ck('лист: отказ share копирует ссылку',A.copied.length===1&&A.copied[0].indexOf('/rc/test123')>0,JSON.stringify(A.copied));"
           "var B=mk('ok');"
           "var btn={getAttribute:function(k){return {'data-share-send':'https://menu.ymayaka.ru/rc/test123','data-share-title':'Тест','data-share-text':'Текст'}[k]||'';}};"
           "B.api.shareSend(btn);"
           "ck('лист: клик «Отправить» — share синхронно',B.sent===1&&B.last&&B.last.url.indexOf('/rc/test123')>0&&B.last.text==='Текст',JSON.stringify(B.last));"
           "var C=mk('ok');var fetched=0;global.fetch=function(){fetched++;return Promise.reject(new Error('no'));};"
           "C.api.SHARE_URLS['r1']={url:'https://menu.ymayaka.ru/rc/cached',title:'Из кэша'};"
           "var hit=C.api.shareFromCache('r1',C.anchor);var miss=C.api.shareFromCache('nope',C.anchor);"
           "ck('лист: кэш — повтор без запроса',hit===true&&miss===false&&C.sent===1&&fetched===0,'hit='+hit+' miss='+miss+' sent='+C.sent+' fetch='+fetched);"
           "var D=mk('abort');D.api.shareLink('https://menu.ymayaka.ru/rc/abort','Тест',D.anchor);await sleep(30);"
           "var lineD=D.anchor.nextElementSibling;"
           "ck('лист: AbortError — без копирования и кнопки',D.copied.length===0&&!!lineD&&lineD.innerHTML.indexOf('data-share-send')<0,'copied='+D.copied.length);"
           "process.exit(fails.length?1:0);})();")
    with tempfile.NamedTemporaryFile("w", suffix=".js", delete=False, encoding="utf-8") as f:
        f.write(js2)
    r = subprocess.run([node, f.name], capture_output=True, text=True)
    os.unlink(f.name)
    ok2 = sum(1 for ln in r.stdout.splitlines() if ln.startswith("PASS"))
    check("лист: Node — кнопка «Отправить», синхронный клик, кэш, AbortError",
          r.returncode == 0 and not any(ln.startswith("FAIL") for ln in r.stdout.splitlines()) and ok2 == 5,
          f"rc={r.returncode} n={ok2} " + (r.stdout + r.stderr)[:500])

# ---------- Node: прогрев ссылки и клик без ожидания ----------
_h0 = idx.find('if(b=t.closest("[data-share-r]")){')
_end = 'alert(e.message);});return;}'
_h1 = idx.find(_end, _h0)
handler = idx[_h0:_h1 + len(_end)] if _h0 >= 0 and _h1 > _h0 else ""
check("прогрев: обработчик data-share-r найден", bool(handler), str(_h0))

if node and handler:
    js3 = ("function El(h){this.className='share-line';this.innerHTML=h||'';this.parentNode=null;}"
           "El.prototype.insertAdjacentHTML=function(p,h){this.innerHTML+=h;};"
           "El.prototype.querySelector=function(sel){var k=String(sel).replace(/^\\[|\\]$/g,'');return this.innerHTML.indexOf(k)>=0?{found:true}:null;};"
           "function mkBtn(key){var b={disabled:false,textContent:'📤 Поделиться',nextElementSibling:null,"
           "getAttribute:function(k){return k==='data-share-r'?key:null;},"
           "closest:function(){return b;},"
           "insertAdjacentHTML:function(p,h){var el=new El(h);el.parentNode=b;b.nextElementSibling=el;}};return b;}"
           "var esc=function(s){return String(s).replace(/[&<>\"]/g,function(c){return {'&':'&amp;','<':'&lt;','>':'&gt;','\"':'&quot;'}[c];});};"
           "var toast=function(){};var __post=0,__shared=[];"
           "function navOk(){return {canShare:function(){return true;},share:function(p){__shared.push(p);return Promise.resolve();},clipboard:{writeText:function(){return Promise.resolve();}}};}"
           "function navReject(){return {canShare:function(){return true;},share:function(p){__shared.push(p);var e=new Error('no');e.name='NotAllowedError';return Promise.reject(e);},clipboard:{writeText:function(){return Promise.resolve();}}};}"
           "function helpers(nav,callFn){return new Function('navigator','esc','toast','call',"
           + json.dumps(block + "\nreturn {shareKey:shareKey,warmShare:warmShare,shareFromCache:shareFromCache,shareLink:shareLink,SHARE_URLS:SHARE_URLS,SHARE_WARM:SHARE_WARM,isOff:function(){return SHARE_WARM_OFF;}};")
           + ")(nav,esc,toast,callFn);}"
           "function click(btn,H,callFn){var fn=new Function('t','b','window','shareFromCache','shareLink','call','SHARE_URLS','alert',"
           + json.dumps(handler)
           + ");fn(btn,btn,{__r:__r},H.shareFromCache,H.shareLink,callFn,H.SHARE_URLS,function(){});}"
           "var __r={};var sleep=function(ms){return new Promise(function(r){setTimeout(r,ms);});};"
           "var fails=[];function ck(n,c,x){console.log((c?'PASS ':'FAIL ')+n+(c?'':' ['+x+']'));if(!c)fails.push(n);}"
           "(async function(){"
           "var pending=[];function callP(){__post++;return new Promise(function(r){pending.push(r);});}"
           "var H=helpers(navOk(),callP);var k=H.shareKey('Тест','полный текст рецепта');"
           "H.warmShare(k,'Тест','полный текст рецепта');H.warmShare(k,'Тест','полный текст рецепта');"
           "await sleep(5);ck('прогрев: два вызова — один POST',__post===1,__post);"
           "pending[0]({url:'https://menu.ymayaka.ru/rc/warm'});await sleep(5);"
           "ck('прогрев: ссылка попала в кэш',!!H.SHARE_URLS[k]&&H.SHARE_URLS[k].url.indexOf('/rc/warm')>0,JSON.stringify(H.SHARE_URLS));"
           "__post=0;__shared=[];"
           "var H2=helpers(navOk(),function(){__post++;return Promise.reject(new Error('no'));});"
           "var k2=H2.shareKey('Т','текст');H2.SHARE_URLS[k2]={url:'https://menu.ymayaka.ru/rc/cached',title:'Т'};"
           "var b2=mkBtn(k2);__r[k2]={title:'Т',text:'текст'};"
           "click(b2,H2,function(){__post++;return Promise.reject(new Error('no'));});await sleep(10);"
           "ck('прогрев: готовый кэш — клик открывает лист без POST',__post===0&&__shared.length===1&&__shared[0].url.indexOf('/rc/cached')>0,'post='+__post+' shared='+JSON.stringify(__shared));"
           "__post=0;__shared=[];"
           "var H3=helpers(navReject(),function(){__post++;return Promise.resolve({url:'https://menu.ymayaka.ru/rc/fresh'});});"
           "var k3=H3.shareKey('Т2','текст2');var b3=mkBtn(k3);__r[k3]={title:'Т2',text:'текст2'};"
           "click(b3,H3,function(){__post++;return Promise.resolve({url:'https://menu.ymayaka.ru/rc/fresh'});});await sleep(30);"
           "var line=b3.nextElementSibling;"
           "ck('прогрев: без кэша — клик делает POST и показывает строку+кнопку',__post===1&&__shared.length===1&&!!line&&line.innerHTML.indexOf('input readonly')>0&&line.innerHTML.indexOf('data-share-send')>0&&line.innerHTML.indexOf('Отправить в мессенджер')>0,'post='+__post+' line='+(line?line.innerHTML:'no'));"
           "__post=0;__shared=[];"
           "var H4=helpers(navOk(),function(){__post++;var e=new Error('Слишком много ссылок за час');e.status=400;return Promise.reject(e);});"
           "var k4=H4.shareKey('Лимит','текст лимита');H4.warmShare(k4,'Лимит','текст лимита');await sleep(10);"
           "ck('прогрев: 400 про лимит включает стоп-флаг',H4.isOff()===true,'off='+H4.isOff());"
           "var k4b=H4.shareKey('Другой','другой текст');H4.warmShare(k4b,'Другой','другой текст');await sleep(10);"
           "ck('прогрев: после лимита повторно не шлёт POST',__post===1,'post='+__post);"
           "__post=0;__shared=[];"
           "var H5=helpers(navOk(),function(){__post++;return Promise.resolve({url:'https://menu.ymayaka.ru/rc/warm2'});});"
           "var t5='Куриный суп',x5='полный текст';var k5=H5.shareKey(t5,x5);"
           "H5.warmShare(k5,t5,x5);await sleep(10);"
           "var b5=mkBtn(k5);__r[k5]={title:t5,text:x5};var postBefore=__post;"
           "click(b5,H5,function(){__post++;return Promise.reject(new Error('no'));});await sleep(10);"
           "ck('прогрев: ключ совпал — клик открыл лист без fetch',__post===postBefore&&__shared.length===1&&__shared[0].url.indexOf('/rc/warm2')>0,'post='+__post+' shared='+JSON.stringify(__shared));"
           "process.exit(fails.length?1:0);})();")
    with tempfile.NamedTemporaryFile("w", suffix=".js", delete=False, encoding="utf-8") as f:
        f.write(js3)
    r = subprocess.run([node, f.name], capture_output=True, text=True, encoding="utf-8")
    os.unlink(f.name)
    ok3 = sum(1 for ln in r.stdout.splitlines() if ln.startswith("PASS"))
    check("прогрев: Node — один POST, кэш без запроса, POST+строка, стоп-флаг, совпадение ключей",
          r.returncode == 0 and ok3 == 7
          and not any(ln.startswith("FAIL") for ln in r.stdout.splitlines()),
          f"rc={r.returncode} n={ok3} " + (r.stdout + r.stderr)[:600])


check("ссылка живёт 30 дней", rs.TTL == 30 * 86400)
pg2 = cl.get(f"/rc/{rid3}").text
check("страница: сохранить в избранное на сайте и в боте", f"/?rc={rid3}" in pg2 and f"start=rc_{rid3}" in pg2 and "30 дней" in pg2)
dev2 = cl.post("/api/device").json()["device"]
r = cl.post("/api/favorites/from-share", json={"id": rid3}, headers={"X-Device": dev2})
favs = cl.get("/api/favorites", headers={"X-Device": dev2}).json()["items"]
check("сайт: рецепт по ссылке в «Любимых»", r.status_code == 200 and any(f["title"] == "Куриный суп" for f in favs), r.text)
cl.post("/api/favorites/from-share", json={"id": rid3}, headers={"X-Device": dev2})
check("повторное сохранение не дублирует", len(cl.get("/api/favorites", headers={"X-Device": dev2}).json()["items"]) == len(favs))
check("устаревшая ссылка: понятный текст", cl.post("/api/favorites/from-share", json={"id": "zzzzzzzzzzzz"}, headers={"X-Device": dev2}).status_code == 404)
accounts._q("UPDATE shared_recipes SET ts=? WHERE id=?", (time.time() - 31 * 86400, rid3))
check("через 30 дней страница не открывается", cl.get(f"/rc/{rid3}").status_code == 404)
idx2 = open("web/index.html", encoding="utf-8").read()
check("сайт: открытие с ?rc= сохраняет и показывает «Любимые»", "/api/favorites/from-share" in idx2 and "|rc)=" in idx2)


async def bot_start():
    s = FakeSession()
    b = Bot(token="42:TEST", session=s)
    rid4 = rs.create(5, "", R)
    await botmod.dp.feed_update(b, Update(update_id=50, message=Message(message_id=60, date=dt.now(), chat=chat, from_user=user, text=f"/start rc_{rid4}")))
    texts = [d.get("text", "") for n, d in s.calls if n == "SendMessage"]
    import favorites
    check("бот: /start rc_ сохраняет в избранное и присылает рецепт", any("сохранён в избранное" in t for t in texts) and any("Куриный суп" in t and "Продукты" in t for t in texts)
          and any(f["title"] == "Куриный суп" for f in favorites.get_favorites(C)), str(texts)[:300])
    await botmod.dp.feed_update(b, Update(update_id=51, message=Message(message_id=61, date=dt.now(), chat=chat, from_user=user, text="/start rc_zzzzzzzzzzzz")))
    check("бот: устаревшая ссылка", "устарела" in [d.get("text", "") for n, d in s.calls if n == "SendMessage"][-1])


asyncio.run(bot_start())

print("ИТОГО: упало", len(fails))
sys.exit(1 if fails else 0)
