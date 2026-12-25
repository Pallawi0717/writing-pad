"""
Writing Pad: use your phone as a writing pad that mirrors live on your laptop.

Run:   python writing_pad.py
Needs: Python 3.8 or newer. No pip installs.
"""
import json
import os
import time
import queue
import secrets
import socket
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import parse_qs, urlparse

PORT = 8000
KEY = secrets.token_hex(3)  # keeps others on the same Wi-Fi out

lock = threading.Lock()
pages = [[]]        # each page is a list of strokes
current = 0         # page being shown
paper = "plain"     # plain, grid or lines
theme = ""          # background colours, shared by every screen
clients = []        # one queue per connected screen
VIEW = secrets.token_hex(3)   # read-only key for students
SAVE = os.path.join(os.path.dirname(os.path.abspath(__file__)), "board.json")
dirty = False
if os.path.exists(SAVE):
    with open(SAVE, encoding="utf-8") as f:
        saved = json.load(f)
    pages, current = saved["pages"], saved["page"]
    theme = saved.get("theme", "")


def autosave():
    global dirty
    while True:
        time.sleep(3)
        with lock:
            if not dirty:
                continue
            data = json.dumps({"pages": pages, "page": current, "paper": paper, "theme": theme})
            dirty = False
        with open(SAVE + ".tmp", "w", encoding="utf-8") as f:
            f.write(data)
        os.replace(SAVE + ".tmp", SAVE)


def snapshot():
    return {"type": "init", "page": current, "total": len(pages), "paper": paper, "theme": theme,
            "strokes": pages[current]}


def broadcast(msg):
    data = json.dumps(msg)
    for q in clients:
        q.put(data)


def apply(op):
    """Update the board and tell every screen. Call with the lock held."""
    global current, paper, theme, dirty
    if op.get("type") == "laser":
        broadcast(op)
        return
    dirty = True
    kind = op.get("type")
    strokes = pages[current]

    if kind in ("start", "add", "set"):
        found = next((x for pg in pages for x in pg if x["id"] == op["id"]), None)
        if kind == "start" and not found:
            strokes.append({k: v for k, v in op.items() if k != "type"})
        elif kind == "add" and found:
            found["p"].extend(op["p"])
        elif kind == "set" and found:
            found["p"] = op["p"]
            found["s"] = op.get("s", found["s"])
        broadcast(op)
        return
    if kind == "remove":
        strokes[:] = [x for x in strokes if x["id"] != op["id"]]
    elif kind == "slide":
        current += 1
        pages.insert(current, [op["item"]])
    if kind == "reset":
        pages[:] = [[]]
        current = 0
    if kind == "theme":
        theme = op["value"]
    if kind == "paper":
        paper = op["value"]

    if kind == "undo" and strokes:
        strokes.pop()
    elif kind == "clear":
        strokes.clear()
    elif kind == "next":
        current += 1
        if current == len(pages):
            pages.append([])
    elif kind == "prev" and current > 0:
        current -= 1
    elif kind == "delete":
        if len(pages) > 1:
            pages.pop(current)
            current = min(current, len(pages) - 1)
        else:
            strokes.clear()  # the only page can't be removed
    broadcast(snapshot())


HTML = r"""<!DOCTYPE html>
<html lang="en"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1,maximum-scale=1,user-scalable=no">
<title>Writing Pad</title>
<style>
*{box-sizing:border-box;margin:0}
body{height:100vh;height:100dvh;display:flex;overflow:hidden;color:#fff;font:13px "Trebuchet MS",system-ui,sans-serif;
 background:radial-gradient(circle at 85% 10%,#ff5fa2 0,transparent 40%),radial-gradient(circle at 10% 95%,#00c2a8 0,transparent 45%),#2b1b5e}
body.right{flex-direction:row-reverse}
#rail{flex:none;display:grid;grid-template-columns:60px;gap:6px;align-content:safe center;margin:8px;padding:8px;overflow-y:auto;
 border-radius:24px;background:#ffffff1f;border:1px solid #ffffff40;backdrop-filter:blur(12px)}
@media (max-height:820px){#rail{grid-template-columns:repeat(2,54px)}}
.tile{display:flex;flex-direction:column;align-items:center;gap:2px;border:0;border-radius:16px;padding:6px 0;color:#fff;
 font:11px inherit;cursor:pointer;background:linear-gradient(145deg,var(--a),var(--b));box-shadow:0 4px 10px #0005}
.tile b{font-size:21px;line-height:1.2}
.tile.on{outline:3px solid #fff;transform:scale(1.06)}
.pop{display:none;position:fixed;z-index:5;left:84px;top:50%;transform:translateY(-50%);width:230px;max-height:94%;overflow-y:auto;
 padding:14px;border-radius:22px;background:#fff;color:#241f4d;box-shadow:0 16px 40px #0007;grid-template-columns:1fr 1fr;gap:8px}
@media (max-height:820px){.pop{left:138px}}
.right .pop{left:auto;right:84px}
@media (max-height:820px){.right .pop{right:138px}}
.pop.open{display:grid}
.pop h3{grid-column:1/-1;font-size:15px}
.pop button,.pop select,.pop label.btn{border:0;border-radius:12px;padding:10px 6px;font:inherit;background:#efeaff;color:#241f4d;cursor:pointer;text-align:center}
.pop button.on{background:#ffc93c}
.wide{grid-column:1/-1}
#inks{grid-column:1/-1;display:grid;grid-template-columns:repeat(4,1fr);gap:10px;justify-items:center}
#inks .ink,#inks input{width:40px;height:40px;border:3px solid #fff;border-radius:50%;padding:0;box-shadow:0 2px 6px #0004}
#inks .ink.on{box-shadow:0 0 0 4px #241f4d}
#bColour b{width:24px;height:24px;border-radius:50%;background:var(--c,#111);border:3px solid #fff}
#rec.on{background:#ff4d6d;color:#fff}
body:has(#rec.on) #bLecture{animation:pulse 1s infinite alternate}
@keyframes pulse{to{box-shadow:0 0 0 6px #ff4d6d}}
#stage{position:relative;flex:1;min-width:0;display:flex;align-items:center;justify-content:center;padding:8px 8px 34px}
#info{position:absolute;bottom:6px;left:50%;transform:translateX(-50%);display:flex;gap:10px;padding:3px 12px;border-radius:20px;
 background:#1c1240cc;white-space:nowrap;pointer-events:none}
canvas{background:#fff;border-radius:16px;touch-action:none;box-shadow:0 16px 40px #0008}
body{background:#0b1622;background-image:linear-gradient(#5ec8d80d 1px,transparent 1px),linear-gradient(90deg,#5ec8d80d 1px,transparent 1px);background-size:32px 32px;color:#cfe8ee}
#rail{background:#101f2ee6;border:1px solid #2b5266;border-radius:14px}
.tile{background:#162a3b;border:1px solid #2b5266;border-radius:10px;box-shadow:none;color:#cfe8ee;transform:none!important}
.tile.on{outline:0;border-color:#5ec8d8;background:#1d4256;box-shadow:0 0 12px #5ec8d866}
.pop{background:#101f2e;color:#cfe8ee;border:1px solid #2b5266}
.pop button,.pop select,.pop label.btn{background:#1b3447;color:#cfe8ee}
.pop button.on{background:#5ec8d8;color:#06222b}
#inks .ink.on{box-shadow:0 0 0 4px #5ec8d8}
canvas{border-radius:6px;transform-origin:center}
#stage{overflow:hidden;touch-action:none}
#dot{grid-column:1/-1;justify-self:center;border-radius:50%;background:#fff;border:2px solid #5ec8d8;width:40px;height:40px}
.view #rail{display:none}
#video{display:none;position:fixed;inset:0;z-index:9;background:#000e;padding:20px;flex-direction:column;gap:10px}
#video video{flex:1;min-height:0}
#full{position:absolute;top:10px;right:10px;z-index:4;width:40px;height:40px;border-radius:10px;border:1px solid #2b5266;background:#101f2ecc;color:#cfe8ee;font-size:22px;cursor:pointer}
.right #full{right:auto;left:10px}
#selbar{display:none;position:absolute;top:10px;left:50%;transform:translateX(-50%);z-index:4;gap:8px}
#selbar button{border:1px solid #5ec8d8;border-radius:10px;padding:9px 14px;background:#101f2e;color:#cfe8ee;font:inherit;cursor:pointer}
body{--bg:#dfe8da;--card:#f6f8f1;--btn:#e6eddc;--line:#a9bb9c;--text:#2f3d2c;--accent:#6f8f5f;--pick:#cfdfc0;
 --pat:linear-gradient(#6f8f5f1f 1px,transparent 1px),linear-gradient(90deg,#6f8f5f1f 1px,transparent 1px);--size:32px 32px;
 background:var(--bg);background-image:var(--pat);background-size:var(--size);color:var(--text)}
body.cream{--bg:#f1e9d8;--card:#fbf7ec;--btn:#eee4cc;--line:#c9b98f;--text:#453a22;--accent:#8a7433;--pick:#e4d5a8;--pat:repeating-linear-gradient(transparent 0 27px,#8a743324 27px 28px);--size:100% 28px}
body.lilac{--bg:#e8e0ef;--card:#f8f5fb;--btn:#ebe3f2;--line:#bba9cc;--text:#3d2f4d;--accent:#80619c;--pick:#d8c8e8;--pat:radial-gradient(#80619c40 2px,transparent 2.5px);--size:24px 24px}
body.peach{--bg:#f5e1d3;--card:#fdf6f0;--btn:#f6e5d8;--line:#d5ac90;--text:#4d3224;--accent:#a8643f;--pick:#f0ccb1;--pat:repeating-linear-gradient(45deg,transparent 0 16px,#a8643f14 16px 32px);--size:auto}
body.mint{--bg:#d8ece2;--card:#f2faf6;--btn:#e0f0e8;--line:#96c1ac;--text:#22443a;--accent:#3d8266;--pick:#bfe0cf;--pat:url("data:image/svg+xml,%3Csvg xmlns='http://www.w3.org/2000/svg' width='56' height='97'%3E%3Cpath d='M28 0V16L0 32V64L28 80L56 64V32L28 16M28 80V97' fill='none' stroke='%235f9e80' stroke-opacity='.3' stroke-width='1.5'/%3E%3C/svg%3E");--size:56px 97px}
body.rose{--bg:#f1dee0;--card:#fcf5f6;--btn:#f4e4e6;--line:#d0a5ab;--text:#4b2b31;--accent:#a0545f;--pick:#ecc7cc;--pat:none}
#rail,.pop,#info,#full,#selbar button{background:var(--card);color:var(--text);border-color:var(--line)}
.tile,.pop button,.pop select,.pop label.btn{background:var(--btn);color:var(--text);border-color:var(--line)}
.tile.on{background:var(--pick);border-color:var(--accent);box-shadow:0 0 0 2px var(--accent)}
.pop button.on{background:var(--pick);color:var(--text);box-shadow:0 0 0 2px var(--accent)}
#inks .ink.on{box-shadow:0 0 0 4px var(--accent)}
.pop textarea,.pop input:not([type=range]):not([type=color]){background:#fff;color:var(--text);border:1px solid var(--line);border-radius:8px;padding:8px;font:inherit}
input[type=range]{accent-color:var(--accent)}
#dot{border-color:var(--accent)}
canvas{box-shadow:0 8px 24px #0002}
body.lemon{--bg:#f6f0c9;--card:#fdfbee;--btn:#f2ebbd;--line:#c9bb65;--text:#47400f;--accent:#8a7d1f;--pick:#e8dc8c;--pat:linear-gradient(45deg,#8a7d1f14 25%,transparent 25% 75%,#8a7d1f14 75%),linear-gradient(45deg,#8a7d1f14 25%,transparent 25% 75%,#8a7d1f14 75%);--size:40px 40px}
body.sand{--bg:#eadcc4;--card:#f9f3e8;--btn:#ecdfc7;--line:#c4a97c;--text:#46361c;--accent:#927038;--pick:#ddc699;--pat:radial-gradient(ellipse at 50% 100%,#92703833 40%,transparent 42%);--size:120px 50px}
body.pearl{--bg:#e4e3df;--card:#f7f7f5;--btn:#e9e8e4;--line:#b5b2a9;--text:#33322e;--accent:#6e6a5e;--pick:#d3d0c6;--pat:linear-gradient(#6e6a5e26 1px,transparent 1px),linear-gradient(90deg,#6e6a5e26 1px,transparent 1px);--size:20px 20px}
body.olive{--bg:#e3e6c3;--card:#f7f8ea;--btn:#e9ecce;--line:#b0b670;--text:#383c14;--accent:#737a2b;--pick:#d3d89c;--pat:radial-gradient(#737a2b33 6px,transparent 7px);--size:44px 44px}
body.coral{--bg:#f6d9cf;--card:#fdf4f1;--btn:#f7e0d8;--line:#dba08e;--text:#4f2a20;--accent:#ad5940;--pick:#f0bfb0;--pat:repeating-conic-gradient(from 0deg at 0 100%,#ad594012 0 5deg,transparent 5deg 10deg);--size:auto}
body.berry{--bg:#eedbe7;--card:#fbf4f9;--btn:#f1e0ec;--line:#c79ab8;--text:#482339;--accent:#94477a;--pick:#e3c0d8;--pat:radial-gradient(circle at 20% 30%,#94477a55 3px,transparent 4px),radial-gradient(circle at 70% 60%,#c9863b55 4px,transparent 5px),radial-gradient(circle at 40% 85%,#3d826655 3px,transparent 4px);--size:70px 70px}
#swatches{grid-column:1/-1;display:grid;grid-template-columns:1fr 1fr;gap:8px}
.pop #swatches button{height:40px;font-size:12px;border:1px solid #0002;color:#2b2b2b}
#page{top:8px;bottom:auto;transform:none;max-height:calc(100% - 16px);overflow-y:scroll;grid-auto-rows:max-content;align-content:start;overscroll-behavior:contain;touch-action:pan-y;scrollbar-width:thin;scrollbar-color:var(--accent) transparent}
#page h3.more{border-top:1px solid var(--line);padding-top:10px}
#calcBtn,#calc{position:fixed;right:18px;background:var(--card);color:var(--text);border:1px solid var(--line);z-index:6}
#calcBtn{top:62px;width:40px;height:40px;border-radius:10px;font-size:21px;cursor:pointer}
#calc{display:none;top:108px;width:250px;max-height:calc(100% - 118px);overflow-y:auto;padding:10px;border-radius:16px;grid-template-columns:repeat(4,1fr);grid-auto-rows:max-content;gap:6px;box-shadow:0 12px 30px #0004}
#calc.open{display:grid}
#calc output{grid-column:1/-1;background:#fff;color:#222;border-radius:8px;padding:8px;text-align:right;font-size:20px;min-height:42px;overflow-wrap:anywhere}
#calc button{border:0;border-radius:8px;padding:8px 0;background:var(--btn);color:var(--text);font:inherit;font-size:15px;cursor:pointer}
.right #calcBtn,.right #calc{right:auto;left:18px}
body{touch-action:pan-x pan-y}
</style></head><body>
<nav id="rail">
 <button class="tile on" style="--a:#7b5cff;--b:#4a2fd0" data-t="pen"><b>✏️</b>Pen</button>
 <button class="tile" style="--a:#ff7ac3;--b:#d6338a" data-t="erase"><b>🧽</b>Eraser</button>
 <button class="tile" data-t="laser"><b>🔴</b>Laser</button>
 <button class="tile" data-t="hand"><b>✋</b>Move</button>
 <button class="tile" style="--a:#ffb020;--b:#f4730b" id="bColour" data-open="colour"><b></b>Colours</button>
 <button class="tile" style="--a:#22c3e6;--b:#1668d6" id="bShapes" data-open="shapes"><b>🔷</b>Shapes</button>
 <button class="tile" data-open="graphs"><b>📊</b>Chart</button>
 <button class="tile" style="--a:#35c46a;--b:#0f8a62" data-open="picture"><b>🖼️</b>Picture</button>
 <button class="tile" style="--a:#8b93b8;--b:#565d85" id="undo"><b>↩️</b>Undo</button>
 <button class="tile" style="--a:#f26d6d;--b:#c23a5b" data-open="page"><b>📚</b>Pages</button>
 <button class="tile" style="--a:#b45cf0;--b:#7a22b8" id="bLecture" data-open="lecture"><b>🎙️</b>Lecture</button>
</nav>
<div class="pop" id="pens"><h3>Pen type</h3><button data-k="pen" class="on">Ballpoint</button><button data-k="marker">Marker</button>
 <button data-k="high">Highlighter</button><button data-k="calli">Calligraphy</button><button data-k="dash">Dashed</button><button data-k="glow">Glow</button></div>
<div class="pop" id="rubber"><h3>Eraser size: <span id="esize">60</span></h3><input type="range" class="wide" id="erasesize" min="20" max="200" value="60" aria-label="Eraser size"><div id="dot"></div></div>
<div class="pop" id="colour"><h3>Colours</h3><div id="inks"><input type="color" id="custom" value="#111111" aria-label="Any colour"></div>
 <h3>Pen size</h3><input type="range" class="wide" id="size" min="2" max="24" value="5" aria-label="Pen size"></div>
<div class="pop" id="shapes"><h3>Shapes</h3><button data-t="line">╱ Line</button><button data-t="arrow">➜ Arrow</button>
 <button data-t="rect">▭ Box</button><button data-t="circle">◯ Circle</button><button class="wide" data-t="triangle">△ Triangle</button><button class="wide" id="auto">Auto shape: off</button></div>
<div class="pop" id="graphs"><h3>Make a chart</h3><select class="wide" id="ctype"><option value="bar">Bar</option><option value="line">Line</option><option value="area">Area</option><option value="scatter">Points</option><option value="pie">Pie</option><option value="donut">Donut</option></select>
 <textarea class="wide" id="cdata" rows="3" aria-label="Chart data">Mon 5, Tue 8, Wed 3, Thu 10</textarea><input class="wide" id="xname" placeholder="X-axis name"><input class="wide" id="yname" placeholder="Y-axis name"><button class="wide" id="make">Add chart</button></div>
<div class="pop" id="picture"><h3>Picture</h3><label class="btn wide">Add picture<input type="file" id="file" accept="image/*" hidden></label>
 <label class="btn wide">Import PDF<input type="file" id="pdf" accept="application/pdf" hidden></label><button class="wide" data-t="move">Move or resize</button></div>
<div class="pop" id="page"><h3>Pages</h3><button id="prev">Previous</button><button id="next">Next / new</button>
 <button id="clear">Clear</button><button id="delete">Delete page</button><button class="wide" id="reset">Delete all pages</button>
 <h3>Page type</h3><select class="wide" id="paper" aria-label="Page style"><option value="plain">Plain page</option><option value="grid">Grid page</option><option value="lines">Ruled page</option><option value="graph">Graph sheet (fine)</option><option value="axes">X-Y axes</option><option value="polar">Polar graph</option><option value="dots">Dot grid</option><option value="iso">Isometric</option><option value="semilog">Semi-log</option><option value="loglog">Log-log</option><option value="cornell">Cornell notes</option><option value="table">Blank table</option><option value="music">Music staff</option></select><h3>Background</h3><select class="wide" id="theme" aria-label="Background"></select>
 <button id="pen">Stylus only</button><button class="wide" id="side">Switch toolbar side</button><button class="wide" id="unzoom">Reset zoom</button></div>
<div class="pop" id="lecture"><h3>Lecture</h3><button class="wide" id="rec">Record lecture</button><button class="wide" id="play">Replay last</button><button class="wide" id="notes">Save class notes</button></div>
<div id="video"><video controls></video><button id="shut">Close</button></div>
<div id="stage"><canvas id="board" width="1600" height="900"></canvas><button id="full" title="Full screen" aria-label="Full screen">⛶</button><div id="selbar"><button id="edit">Edit chart</button><button id="del">Delete</button></div><div id="info"><span id="num">1 / 1</span><span id="status">Connecting</span></div></div>
<button id="calcBtn" title="Calculator" aria-label="Calculator">🧮</button>
<div id="calc"><output id="out">0</output><button>sin</button><button>cos</button><button>tan</button><button>√</button><button>log</button><button>ln</button><button>^</button><button>π</button><button>C</button><button>(</button><button>)</button><button>⌫</button><button>7</button><button>8</button><button>9</button><button>÷</button><button>4</button><button>5</button><button>6</button><button>×</button><button>1</button><button>2</button><button>3</button><button>−</button><button>0</button><button>.</button><button>=</button><button>+</button></div>
<script>
const key=new URLSearchParams(location.search).get('k'), $=id=>document.getElementById(id);
const canvas=$('board'), ctx=canvas.getContext('2d');
const ink=document.createElement('canvas'); ink.width=1600; ink.height=900;
const ic=ink.getContext('2d'), images={}, myId=Math.random().toString(36).slice(2,8);
let items=[], paper='plain', outbox=[], sending=false, color='#111111', tool='pen';
let sel=null, editing=null, dots=[], ring=null, penKind='pen', autoShape=false, zoom={z:1,x:0,y:0}, penOnly=false, live=null, pointer=null, log=null, audio=null, recorder=null, replaying=false;

function fit(){const r=$('stage').getBoundingClientRect(), k=Math.min((r.width-16)/1600,(r.height-48)/900);
 canvas.style.width=1600*k+'px'; canvas.style.height=900*k+'px';}
addEventListener('resize',fit);

function picture(src){
 if(!images[src]){images[src]=new Image(); images[src].onload=()=>render(); images[src].src=src;}
 return images[src];
}
function drawInk(c,s){
 const p=s.p, [x,y]=p[0], [u,v]=p[p.length-1];
 c.globalCompositeOperation=s.s==='erase'?'destination-out':'source-over';
 const k=s.k||'pen';
 c.save(); c.strokeStyle=s.c; c.lineWidth=s.w*(k==='high'?5:k==='marker'?2.5:1); c.lineCap=c.lineJoin='round';
 if(k==='high') c.globalAlpha=.35;
 if(k==='dash') c.setLineDash([s.w*3,s.w*3]);
 if(k==='glow'){c.shadowColor=s.c; c.shadowBlur=s.w*3;}
 c.beginPath();
 if(s.s==='rect') c.rect(x,y,u-x,v-y);
 else if(s.s==='circle') c.ellipse((x+u)/2,(y+v)/2,Math.abs(u-x)/2,Math.abs(v-y)/2,0,0,7);
 else if(s.s==='triangle'){c.moveTo((x+u)/2,y); c.lineTo(u,v); c.lineTo(x,v); c.closePath();}
 else if(s.s==='line'||s.s==='arrow'){c.moveTo(x,y); c.lineTo(u,v);
  if(s.s==='arrow'){const a=Math.atan2(v-y,u-x), h=14+s.w*2;
   for(const d of [-.5,.5]){c.moveTo(u,v); c.lineTo(u-h*Math.cos(a+d),v-h*Math.sin(a+d));}}}
 else {c.moveTo(x,y); p.forEach(q=>c.lineTo(q[0],q[1]));}
 if(k==='calli') for(let d=-s.w;d<=s.w;d+=1.5){c.save(); c.translate(d,-d); c.lineWidth=2; c.stroke(); c.restore();}
 else c.stroke();
 c.restore();
}
function sheet(c,t){
 const L=(x,y,u,v,col='#d5dcf0',w=2)=>{c.strokeStyle=col; c.lineWidth=w; c.beginPath(); c.moveTo(x,y); c.lineTo(u,v); c.stroke();};
 const H=(y,col,w)=>L(0,y,1600,y,col,w), V=(x,col,w)=>L(x,0,x,900,col,w);
 if(t==='graph'||t==='axes'){const step=t==='graph'?20:50;
  for(let x=0;x<=1600;x+=step) V(x,(x-800)%100?'#d9efe3':'#8fc9aa',(x-800)%100?1:2);
  for(let y=0;y<=900;y+=step) H(y+(t==='axes'?0:0),(y-450)%100?'#d9efe3':'#8fc9aa',(y-450)%100?1:2);}
 if(t==='axes'){H(450,'#333',3); V(800,'#333',3); c.fillStyle='#333'; c.font='18px sans-serif';
  for(let i=-7;i<=7;i++) if(i) c.fillText(i,792+i*100,472);
  for(let i=-4;i<=4;i++) if(i) c.fillText(i,810,456-i*100);
  c.fillText('x',1575,440); c.fillText('y',812,20);}
 if(t==='polar'){c.strokeStyle='#bcd'; c.lineWidth=1.5;
  for(let r=50;r<=440;r+=65){c.beginPath(); c.arc(800,450,r,0,7); c.stroke();}
  for(let a=0;a<360;a+=15){const q=a*Math.PI/180; L(800,450,800+440*Math.cos(q),450+440*Math.sin(q),'#bcd',1.5);}}
 if(t==='dots'){c.fillStyle='#9aa8c7'; for(let x=40;x<1600;x+=40) for(let y=40;y<900;y+=40) c.fillRect(x-2,y-2,4,4);}
 if(t==='iso'){for(let x=0;x<=1600;x+=69.28) V(x,'#d5dcf0',1);
  for(let y=-960;y<1860;y+=40){L(0,y,1600,y+924,'#d5dcf0',1); L(0,y,1600,y-924,'#d5dcf0',1);}}
 if(t==='semilog'||t==='loglog'){
  if(t==='loglog') for(let d=0;d<4;d++) for(let n=1;n<10;n++) V(d*400+400*Math.log10(n),n>1?'#dbe3f5':'#8796bd');
  else for(let x=0;x<=1600;x+=80) V(x);
  for(let d=0;d<3;d++) for(let n=1;n<10;n++) H(900-d*300-300*Math.log10(n),n>1?'#dbe3f5':'#8796bd');}
 if(t==='cornell'){for(let y=160;y<700;y+=60) L(420,y,1600,y); H(100,'#c55'); H(700,'#c55'); L(420,100,420,700,'#c55');
  c.fillStyle='#889'; c.font='26px sans-serif'; c.fillText('Cues',30,140); c.fillText('Notes',450,140); c.fillText('Summary',30,740);}
 if(t==='table'){for(let y=90;y<900;y+=90) H(y,'#99a'); for(let x=320;x<1600;x+=320) V(x,'#99a');}
 if(t==='music') for(let y=100;y<850;y+=160) for(let i=0;i<5;i++) L(60,y+i*18,1540,y+i*18,'#666',2);
}
// Draws a chart from text such as "Mon 5, Tue 8, Wed 3" and returns it as a picture
function chart(type,text,xname,yname){
 const data=text.split(',').map(p=>{const m=p.trim().match(/^(.*?)[\s:=]*(-?\d*\.?\d+)$/); return m&&{n:m[1],v:+m[2]};}).filter(Boolean);
 if(!data.length||data.some(d=>d.v<0))return null;
 const c=document.createElement('canvas'); c.width=900; c.height=600;
 const x=c.getContext('2d'), col=['#4f8a6b','#e07b39','#3a9d6e','#b0508f','#c9a227','#6a5acd','#c8494f','#3aa6a6'];
 x.fillStyle='#fff'; x.fillRect(0,0,900,600); x.font='22px sans-serif'; x.textAlign='center';
 const max=Math.max(...data.map(d=>d.v))||1, total=data.reduce((a,d)=>a+d.v,0)||1, gap=780/data.length;
 if(type==='pie'||type==='donut'){
  let a=-Math.PI/2; x.textAlign='left';
  data.forEach((d,i)=>{const b=a+d.v/total*Math.PI*2; x.fillStyle=col[i%8]; x.beginPath(); x.moveTo(300,300); x.arc(300,300,260,a,b); x.fill(); a=b;
   x.fillRect(600,60+i*40,22,22); x.fillStyle='#222'; x.fillText((d.n||i+1)+' '+Math.round(d.v/total*100)+'%',632,79+i*40);});
  if(type==='donut'){x.fillStyle='#fff'; x.beginPath(); x.arc(300,300,130,0,7); x.fill();}
 }else{
  const raw=max/5, mag=Math.pow(10,Math.floor(Math.log10(raw))), step=[1,2,2.5,5,10].find(n=>n*mag>=raw)*mag, top=Math.ceil(max/step-1e-9)*step;
  x.textAlign='right';
  for(let i=0;i*step<=top+step/2;i++){const v=+(i*step).toPrecision(10), y=530-v/top*470;
   x.strokeStyle='#dde3ee'; x.lineWidth=1; x.beginPath(); x.moveTo(80,y); x.lineTo(860,y); x.stroke(); x.fillStyle='#222'; x.fillText(v,70,y+7);}
  x.textAlign='center';
  if(xname) x.fillText(xname,470,592);
  if(yname){x.save(); x.translate(18,295); x.rotate(-Math.PI/2); x.fillText(yname,0,0); x.restore();}
  const P=data.map((d,i)=>[80+gap*(i+.5),530-d.v/top*470]);
  if(type==='area'){x.fillStyle='#4f8a6b55'; x.beginPath(); x.moveTo(P[0][0],530); P.forEach(p=>x.lineTo(...p)); x.lineTo(P[P.length-1][0],530); x.fill();}
  if(type==='line'||type==='area'){x.strokeStyle='#4f8a6b'; x.lineWidth=4; x.beginPath(); P.forEach((p,i)=>i?x.lineTo(...p):x.moveTo(...p)); x.stroke();}
  data.forEach((d,i)=>{const [px,py]=P[i];
   if(type==='bar'){x.fillStyle=col[i%8]; x.fillRect(px-gap*.3,py,gap*.6,530-py);}
   else {x.fillStyle=col[0]; x.beginPath(); x.arc(px,py,8,0,7); x.fill();}
   x.fillStyle='#222'; x.fillText(d.v,px,py-14); x.fillText(d.n||i+1,px,565);});
  x.strokeStyle='#222'; x.lineWidth=2; x.beginPath(); x.moveTo(80,30); x.lineTo(80,530); x.lineTo(860,530); x.stroke();
 }
 return c.toDataURL('image/png');
}
// Page style and pictures sit underneath, ink on top, so erasing never damages a picture
function paint(c,list,style){
 c.fillStyle='#fff'; c.fillRect(0,0,1600,900);
 c.strokeStyle='#d5dcf0'; c.lineWidth=2; c.beginPath();
 if(style!=='plain') for(let y=60;y<900;y+=60){c.moveTo(0,y); c.lineTo(1600,y);}
 if(style==='grid') for(let x=60;x<1600;x+=60){c.moveTo(x,0); c.lineTo(x,900);}
 c.stroke(); sheet(c,style);
 list.filter(s=>s.s==='img').forEach(s=>{const i=picture(s.src), [a,b]=s.p;
  if(i.complete&&i.naturalWidth) c.drawImage(i,a[0],a[1],b[0]-a[0],b[1]-a[1]);});
 ic.clearRect(0,0,1600,900);
 list.filter(s=>s.s!=='img').forEach(s=>drawInk(ic,s));
 c.drawImage(ink,0,0);
}
let queued=false;
function render(){if(queued)return; queued=true; requestAnimationFrame(()=>{queued=false; paint(ctx,items,paper);
 const now=performance.now(); dots=dots.filter(d=>now-d.t<700);
 for(const d of dots){ctx.fillStyle='rgba(255,40,60,'+(1-(now-d.t)/700)+')'; ctx.beginPath(); ctx.arc(d.p[0],d.p[1],12,0,7); ctx.fill();}
 if(ring){ctx.strokeStyle='#7a5c99'; ctx.lineWidth=3; ctx.beginPath(); ctx.arc(ring[0],ring[1],ring[2]/2,0,7); ctx.stroke();}
 const it=items.find(x=>x.id===sel&&x.s==='img');
 $('selbar').style.display=it&&tool==='move'&&!viewer?'flex':'none'; $('edit').style.display=it&&it.chart?'':'none';
 if(it&&tool==='move'){const [a,b]=it.p; ctx.save(); ctx.strokeStyle='#7a5c99'; ctx.lineWidth=4; ctx.setLineDash([14,10]);
  ctx.strokeRect(a[0],a[1],b[0]-a[0],b[1]-a[1]); ctx.setLineDash([]); ctx.fillStyle='#7a5c99'; ctx.fillRect(b[0]-14,b[1]-14,28,28); ctx.restore();}
 if(dots.length) render();});}

function applyOp(m){
 let s=items.find(x=>x.id===m.id);
 if(m.type==='start'&&!s){const {type,...rest}=m; items.push(JSON.parse(JSON.stringify(rest)));}
 else if(m.type==='add'&&s) s.p.push(...m.p);
 else if(m.type==='set'&&s){s.p=m.p; if(m.s) s.s=m.s;}
 else if(m.type==='remove') items=items.filter(x=>x.id!==m.id);
 else if(m.type==='laser') dots.push({p:m.p,t:performance.now()});
 render();
}
function show(m){
 if(m.type==='init'){setTheme(m.theme||''); items=m.strokes; paper=m.paper; $('paper').value=paper;
  $('num').textContent=(m.page+1)+' / '+m.total; render();}
 else applyOp(m);
}
function send(op){op.from=myId; outbox.push(op); pump();}
async function pump(){
 if(sending)return; sending=true;
 while(outbox.length){
  try{const r=await fetch('/op?k='+key,{method:'POST',body:JSON.stringify(outbox[0])});
   if(!r.ok&&r.status!==400) throw 0; outbox.shift();}
  catch(e){await new Promise(d=>setTimeout(d,800));}
 }
 sending=false;
}
const note=m=>{if(log) log.events.push([performance.now()-log.start,JSON.stringify(m)]);};
const act=m=>{note(m); applyOp(m); send(m);};
const events=new EventSource('/events?k='+key);
events.onopen=()=>$('status').textContent='Connected';
events.onerror=()=>$('status').textContent='Reconnecting';
events.onmessage=e=>{
 const m=JSON.parse(e.data);
 if(replaying||m.from===myId)return;
 note(m); show(m);
 if(m.type==='init') outbox.filter(o=>o.id).forEach(applyOp);
};

function point(e){const r=canvas.getBoundingClientRect();
 return [Math.round((e.clientX-r.left)*1600/r.width), Math.round((e.clientY-r.top)*900/r.height)];}
const viewer=new URLSearchParams(location.search).has('view');
if(viewer) document.body.classList.add('view');
canvas.onpointerdown=e=>{
 if(live)return;
 const finger=e.pointerType==='touch';
 if(viewer||tool==='hand'||(penOnly&&finger)){pointer=e.pointerId; canvas.setPointerCapture(pointer); live={pan:[e.clientX-zoom.x,e.clientY-zoom.y]}; return;}
 const q=point(e); pointer=e.pointerId; canvas.setPointerCapture(pointer);
 if(tool==='move'){
  const s=[...items].reverse().find(s=>s.s==='img'&&q[0]>=s.p[0][0]&&q[1]>=s.p[0][1]&&q[0]<=s.p[1][0]+30&&q[1]<=s.p[1][1]+30);
  sel=s?s.id:null; render();
  if(s) live={id:s.id,from:q,p:s.p,resize:Math.hypot(q[0]-s.p[1][0],q[1]-s.p[1][1])<90,sent:0};
  return;
 }
 if(tool==='laser'){live={laser:true}; laser(q); return;}
 const erase=tool==='erase', w=erase?+$('erasesize').value:+$('size').value;
 if(erase) ring=[...q,w];
 live={id:myId+Date.now(),sent:0,shape:!['pen','erase'].includes(tool),first:q,pts:[q]};
 act({type:'start',id:live.id,s:tool,k:erase?'pen':penKind,c:color,w,p:[q]});
};
function laser(p){const m={type:'laser',id:myId,p}; applyOp(m); send(m);}
canvas.onpointermove=e=>{
 if(!live||e.pointerId!==pointer)return;
 if(live.pan){zoom.x=e.clientX-live.pan[0]; zoom.y=e.clientY-live.pan[1]; place(); return;}
 const q=point(e), now=performance.now();
 if(live.laser){laser(q); return;}
 if(!live.from&&!live.shape){live.pts.push(q); if(ring) ring=[...q,ring[2]]; act({type:'add',id:live.id,p:[q]}); return;}
 let p=[live.first,q];
 if(live.from){const [a,b]=live.p, dx=q[0]-live.from[0], dy=q[1]-live.from[1], k=Math.max(.1,(b[0]-a[0]+dx)/(b[0]-a[0]));
  p=live.resize?[a,[a[0]+(b[0]-a[0])*k,a[1]+(b[1]-a[1])*k]]:[[a[0]+dx,a[1]+dy],[b[0]+dx,b[1]+dy]];}
 live.last={type:'set',id:live.id,p}; applyOp(live.last);
 if(now-live.sent>60){live.sent=now; send(live.last);}
};
// Turns a rough freehand drawing into a neat line, box, circle or triangle
function tidy(P){
 const xs=P.map(p=>p[0]), ys=P.map(p=>p[1]), a=P[0], b=P[P.length-1];
 const x=Math.min(...xs), y=Math.min(...ys), X=Math.max(...xs), Y=Math.max(...ys), size=Math.hypot(X-x,Y-y), gap=Math.hypot(b[0]-a[0],b[1]-a[1]);
 if(size<80||P.length<6)return;
 if(gap<size*.2){
  let area=0; P.forEach((p,i)=>{const q=P[(i+1)%P.length]; area+=p[0]*q[1]-q[0]*p[1];});
  const fill=Math.abs(area/2)/((X-x)*(Y-y));
  return {s:fill>.85?'rect':fill>.65?'circle':'triangle',p:[[x,y],[X,Y]]};
 }
 if(P.every(p=>Math.abs((b[0]-a[0])*(a[1]-p[1])-(a[0]-p[0])*(b[1]-a[1]))/gap<gap*.05)) return {s:'line',p:[a,b]};
}
canvas.onpointerup=canvas.onpointercancel=e=>{
 if(e.pointerId!==pointer||!live)return;
 if(live.last) act(live.last);
 else if(autoShape&&tool==='pen'&&penKind!=='high'){const t=tidy(live.pts||[]); if(t) act({type:'set',id:live.id,...t});}
 live=null; ring=null; render();
};
// Two fingers zoom and move the view on this screen only
const fingers=new Map(); let pinch=null;
function place(){
 const st=$('stage'), mx=Math.max(0,(canvas.offsetWidth*zoom.z-st.clientWidth+16)/2), my=Math.max(0,(canvas.offsetHeight*zoom.z-st.clientHeight+42)/2);
 zoom.x=Math.min(mx,Math.max(-mx,zoom.x)); zoom.y=Math.min(my,Math.max(-my,zoom.y));
 canvas.style.transform='translate('+zoom.x+'px,'+zoom.y+'px) scale('+zoom.z+')';
}
function two(){const [a,b]=[...fingers.values()], r=$('stage').getBoundingClientRect();
 return {d:Math.hypot(a[0]-b[0],a[1]-b[1])||1, x:(a[0]+b[0])/2-r.left-r.width/2, y:(a[1]+b[1])/2-r.top-r.height/2};}
const stage=$('stage');
stage.addEventListener('pointerdown',e=>{
 if(e.pointerType!=='touch')return; fingers.set(e.pointerId,[e.clientX,e.clientY]);
 if(fingers.size!==2)return;
 e.stopPropagation();
 if(live&&live.id&&!live.from) act({type:'remove',id:live.id});
 live=null; ring=null; const m=two();
 pinch={d:m.d,z:zoom.z,qx:(m.x-zoom.x)/zoom.z,qy:(m.y-zoom.y)/zoom.z}; shut();
},true);
stage.addEventListener('pointermove',e=>{
 if(!fingers.has(e.pointerId))return; fingers.set(e.pointerId,[e.clientX,e.clientY]);
 if(!pinch||fingers.size!==2)return;
 e.stopPropagation(); const m=two(), z=Math.min(5,Math.max(1,pinch.z*m.d/pinch.d));
 zoom=z===1?{z:1,x:0,y:0}:{z,x:m.x-z*pinch.qx,y:m.y-z*pinch.qy}; place();
},true);
['pointerup','pointercancel'].forEach(n=>addEventListener(n,e=>{fingers.delete(e.pointerId); if(fingers.size<2) pinch=null;}));
const THEMES=[['', 'Sage grid', '#dfe8da'], ['cream', 'Cream paper', '#f1e9d8'], ['lilac', 'Lilac dots', '#e8e0ef'], ['peach', 'Peach stripes', '#f5e1d3'], ['mint', 'Mint hexagons', '#d8ece2'], ['rose', 'Rose plain', '#f1dee0'], ['lemon', 'Lemon checks', '#f6f0c9'], ['sand', 'Sand dunes', '#eadcc4'], ['pearl', 'Pearl grey graph', '#e4e3df'], ['olive', 'Olive polka', '#e3e6c3'], ['coral', 'Coral rays', '#f6d9cf'], ['berry', 'Berry confetti', '#eedbe7']];
function setTheme(t){if(!THEMES.some(x=>x[0]===t)) t=''; THEMES.forEach(x=>x[0]&&document.body.classList.toggle(x[0],x[0]===t)); $('theme').value=t;}
THEMES.forEach(([k,name])=>$('theme').add(new Option(name,k)));
$('theme').onchange=e=>{setTheme(e.target.value); send({type:'theme',value:e.target.value}); shut();};
$('unzoom').onclick=()=>{zoom={z:1,x:0,y:0}; place(); shut();};
document.querySelectorAll('[data-k]').forEach(b=>b.onclick=()=>{penKind=b.dataset.k; shut();
 document.querySelectorAll('[data-k]').forEach(x=>x.classList.toggle('on',x===b));});
$('erasesize').oninput=e=>{const v=+e.target.value; $('esize').textContent=v;
 const px=v*canvas.getBoundingClientRect().width/1600; $('dot').style.width=$('dot').style.height=px+'px';};
$('auto').onclick=()=>{autoShape=!autoShape; $('auto').textContent='Auto shape: '+(autoShape?'on':'off'); $('auto').classList.toggle('on',autoShape);
 document.querySelector('[data-t=pen]').click(); shut();};
$('make').onclick=()=>{
 const type=$('ctype').value, text=$('cdata').value, xn=$('xname').value, yn=$('yname').value, src=chart(type,text,xn,yn);
 if(!src){alert('Type values like: Mon 5, Tue 8 (no negatives)'); return;}
 const old=items.find(x=>x.id===editing), p=old?old.p:[[350,150],[1250,750]], id=myId+Date.now();
 if(old) act({type:'remove',id:old.id});
 act({type:'start',id,s:'img',src,p,chart:{type,text,xn,yn}});
 editing=null; $('make').textContent='Add chart';
 document.querySelector('[data-t=move]').click(); sel=id; render();
};
$('edit').onclick=()=>{
 const it=items.find(x=>x.id===sel); if(!it||!it.chart)return;
 editing=it.id; $('ctype').value=it.chart.type; $('cdata').value=it.chart.text; $('xname').value=it.chart.xn||''; $('yname').value=it.chart.yn||''; $('make').textContent='Update chart';
 shut(); $('graphs').classList.add('open');
};
$('del').onclick=()=>{act({type:'remove',id:sel}); sel=null; render();};
document.querySelector('[data-open=graphs]').addEventListener('click',()=>{editing=null; $('make').textContent='Add chart';});
$('pdf').onchange=async e=>{
 const f=e.target.files[0]; if(!f)return; shut(); const base='https://cdnjs.cloudflare.com/ajax/libs/pdf.js/3.11.174/';
 try{
  if(!window.pdfjsLib) await new Promise((ok,no)=>{const t=document.createElement('script'); t.src=base+'pdf.min.js'; t.onload=ok; t.onerror=no; document.head.appendChild(t);});
  pdfjsLib.GlobalWorkerOptions.workerSrc=base+'pdf.worker.min.js';
  const doc=await pdfjsLib.getDocument({data:await f.arrayBuffer(),isEvalSupported:false}).promise;
  for(let n=1;n<=Math.min(doc.numPages,40);n++){
   $('status').textContent='Importing page '+n;
   const pg=await doc.getPage(n), b=pg.getViewport({scale:1}), view=pg.getViewport({scale:1400/Math.max(b.width,b.height)});
   const c=document.createElement('canvas'); c.width=view.width; c.height=view.height;
   await pg.render({canvasContext:c.getContext('2d'),viewport:view}).promise;
   const k=Math.min(1600/c.width,900/c.height), w=c.width*k, h=c.height*k;
   send({type:'slide',item:{id:myId+'p'+Date.now(),s:'img',src:c.toDataURL('image/jpeg',.75),p:[[(1600-w)/2,(900-h)/2],[(1600+w)/2,(900+h)/2]]}});
  }
  $('status').textContent='PDF added';
 }catch(err){alert('Could not import. The laptop needs internet and an unlocked PDF.');}
 e.target.value='';
};

function choose(c,b){color=c; $('bColour').style.setProperty('--c',c); shut(); document.querySelectorAll('.ink').forEach(x=>x.classList.toggle('on',x===b));}
['#111111','#6b7280','#1557d6','#06a5c9','#148a45','#7cb518','#f2b705','#f4730b','#d42a2a','#e0398c','#7b3fe4','#8a5a2b'].forEach((c,i)=>{
 const b=document.createElement('button'); b.className='ink'+(i?'':' on'); b.style.background=c;
 b.setAttribute('aria-label','Colour '+c); b.onclick=()=>choose(c,b); $('inks').insertBefore(b,$('custom'));
});
$('custom').oninput=e=>choose(e.target.value);
function shut(){document.querySelectorAll('.pop').forEach(p=>p.classList.remove('open'));}
document.querySelectorAll('[data-open]').forEach(b=>b.onclick=()=>{
 const p=$(b.dataset.open), was=p.classList.contains('open'); shut(); p.classList.toggle('open',!was);});
document.querySelectorAll('[data-t]').forEach(b=>b.onclick=()=>{
 tool=b.dataset.t; shut(); render();
 document.querySelectorAll('[data-t],#bShapes').forEach(x=>x.classList.toggle('on',x===b));
 if(tool==='pen') $('pens').classList.add('open');
 if(tool==='erase'){$('rubber').classList.add('open'); $('erasesize').oninput({target:$('erasesize')});}
 if(['line','arrow','rect','circle','triangle'].includes(tool)) $('bShapes').classList.add('on');
});
$('stage').addEventListener('pointerdown',e=>{if(!e.target.closest('button'))shut();});
// Menus close after a choice, or after 6 seconds without being touched
let popTimer=null;
const arm=e=>{clearTimeout(popTimer); if(e&&e.target.tagName==='SELECT'&&e.type!=='change')return; popTimer=setTimeout(shut,6000);};
['click','input','keydown','pointerdown','wheel','touchmove','scroll'].forEach(n=>document.addEventListener(n,arm,true));
$('page').addEventListener('click',e=>{const b=e.target.closest('button');
 if(b&&b.textContent!=='Tap again to confirm') shut();});
$('paper').addEventListener('change',shut);
$('notes').addEventListener('click',shut);
$('side').onclick=()=>{document.body.classList.toggle('right'); shut();};
$('file').onchange=e=>{
 const f=e.target.files[0]; if(!f)return;
 const i=new Image();
 i.onload=()=>{
  const k=Math.min(1,1200/Math.max(i.width,i.height)), c=document.createElement('canvas');
  c.width=i.width*k; c.height=i.height*k;
  const x=c.getContext('2d'); x.fillStyle='#fff'; x.fillRect(0,0,c.width,c.height); x.drawImage(i,0,0,c.width,c.height);
  const z=Math.min(1000/c.width,700/c.height);
  act({type:'start',id:myId+Date.now(),s:'img',src:c.toDataURL('image/jpeg',.8),p:[[100,80],[100+c.width*z,80+c.height*z]]});
  document.querySelector('[data-t=move]').click(); URL.revokeObjectURL(i.src); e.target.value='';
 };
 i.src=URL.createObjectURL(f);
};
['undo','next','prev'].forEach(t=>$(t).onclick=()=>send({type:t}));
['clear','delete','reset'].forEach(t=>{
 const b=$(t), label=b.textContent; let timer=null;
 const reset=()=>{clearTimeout(timer); timer=null; b.textContent=label;};
 b.onclick=()=>{if(timer){send({type:t}); reset(); return;}
  b.textContent='Tap again to confirm'; timer=setTimeout(reset,2500);};
});
$('paper').onchange=e=>send({type:'paper',value:e.target.value});
$('pen').onclick=()=>{penOnly=!penOnly; $('pen').classList.toggle('on',penOnly);};
// Phones without full-screen support (such as iPhone) just hide the toolbar
const root=document.documentElement;
function fullIcon(on){$('full').textContent=on?'✕':'⛶'; $('full').title=on?'Exit full screen':'Full screen'; fit();}
$('full').onclick=()=>{shut();
 if(root.requestFullscreen){document.fullscreenElement?document.exitFullscreen():root.requestFullscreen(); return;}
 const off=$('rail').style.display!=='none'; $('rail').style.display=off?'none':''; fullIcon(off);};
document.addEventListener('fullscreenchange',()=>fullIcon(!!document.fullscreenElement));
addEventListener('keydown',e=>{if(e.key.toLowerCase()==='h'){const r=$('rail'); shut();
 r.style.display=r.style.display==='none'?'':'none'; fit();}});
function store(value){return new Promise((ok,no)=>{
 const o=indexedDB.open('pad',1); o.onupgradeneeded=()=>o.result.createObjectStore('v');
 o.onerror=no; o.onsuccess=()=>{const t=o.result.transaction('v','readwrite'), v=t.objectStore('v');
  const r=value?v.put(value,'last'):v.get('last'); t.oncomplete=()=>ok(r.result); t.onerror=no;};});}
$('rec').onclick=async()=>{
 if(recorder){recorder.stop(); return;}
 try{
  const mic=await navigator.mediaDevices.getUserMedia({audio:true}), parts=[];
  const video=canvas.captureStream(25), tick=setInterval(render,100);
  recorder=new MediaRecorder(new MediaStream([...video.getTracks(),...mic.getTracks()]));
  recorder.ondataavailable=e=>parts.push(e.data);
  recorder.onstop=()=>{clearInterval(tick); [...mic.getTracks(),...video.getTracks()].forEach(t=>t.stop());
   const blob=new Blob(parts,{type:recorder.mimeType}), a=document.createElement('a');
   a.href=URL.createObjectURL(blob); a.download='lecture-'+Date.now()+(blob.type.includes('mp4')?'.mp4':'.webm'); a.click();
   store(blob).catch(()=>{}); recorder=null; $('rec').textContent='Record lecture'; $('rec').classList.remove('on');};
  recorder.start(1000); $('rec').textContent='Stop recording'; $('rec').classList.add('on'); shut();
 }catch(e){recorder=null; alert('Record on the laptop (localhost link) and allow the microphone.');}
};
$('play').onclick=async()=>{
 const blob=await store().catch(()=>null); if(!blob){alert('No saved lecture yet.'); return;}
 shut(); $('video').style.display='flex'; const v=$('video').querySelector('video'); v.src=URL.createObjectURL(blob); v.play();
};
$('shut').onclick=()=>{$('video').querySelector('video').pause(); $('video').style.display='none';};
$('notes').onclick=async()=>{
 const d=await (await fetch('/pages?k='+key)).json();
 await Promise.all(d.pages.flat().filter(s=>s.s==='img').map(s=>picture(s.src).decode().catch(()=>{})));
 const title=prompt('Lecture title','Class notes'); if(title===null)return;
 const safe=title.replace(/[<>&]/g,''), c=document.createElement('canvas'); c.width=1600; c.height=900;
 const body=d.pages.map((list,n)=>{paint(c.getContext('2d'),list,d.paper);
  return '<h2>Page '+(n+1)+'</h2><img src="'+c.toDataURL('image/jpeg',.85)+'">';}).join('');
 const html='<meta charset="utf-8"><title>'+safe+'</title><style>body{font-family:sans-serif;max-width:900px;margin:auto;padding:16px}img{width:100%;border:1px solid #ccc}h2{break-after:avoid}</style><h1>'+safe+'</h1><p>'+new Date().toLocaleDateString()+'</p>'+body;
 const a=document.createElement('a'); a.href=URL.createObjectURL(new Blob([html],{type:'text/html'}));
 a.download='class-notes.html'; a.click(); render();
};
render(); fit();
// Calculator: angles are in degrees. It closes after 6 seconds without use.
let expr='', done=false, calcTimer=null;
function solve(text){
 const t=text.match(/\d*\.?\d+|sin|cos|tan|log|ln|[√π^()÷×−+]/g)||[]; let i=0;
 const rad=Math.PI/180, fn={sin:v=>Math.sin(v*rad),cos:v=>Math.cos(v*rad),tan:v=>Math.tan(v*rad),log:Math.log10,ln:Math.log,'√':Math.sqrt};
 const sum=()=>{let v=term(); while(t[i]==='+'||t[i]==='−') v=t[i++]==='+'?v+term():v-term(); return v;};
 const term=()=>{let v=unary(); while(i<t.length&&t[i]!=='+'&&t[i]!=='−'&&t[i]!==')'){const op=t[i]; if(op==='×'||op==='÷') i++; v=op==='÷'?v/unary():v*unary();} return v;};
 const unary=()=>t[i]==='−'?(i++,-unary()):power();
 const power=()=>{const v=atom(); return t[i]==='^'?(i++,Math.pow(v,unary())):v;};
 const atom=()=>{const x=t[i++]; if(fn[x]) return fn[x](atom()); if(x==='π') return Math.PI;
  if(x==='('){const v=sum(); if(t[i]===')') i++; return v;} return x===undefined?NaN:Number(x);};
 const v=sum(); return i===t.length&&Number.isFinite(v)?String(+v.toPrecision(10)):'Error';
}
function calcArm(){clearTimeout(calcTimer); calcTimer=setTimeout(()=>$('calc').classList.remove('open'),6000);}
function press(k){
 if(k==='C') expr=''; else if(k==='⌫') expr=expr.slice(0,-1);
 else if(k==='='){const r=solve(expr); $('out').textContent=r; expr=r==='Error'||r.includes('e')?'':r.replace('-','−'); done=true; return;}
 else {if(done&&/^[\d.π(√]|^[scl]/.test(k)) expr=''; expr+=['sin','cos','tan','log','ln','√'].includes(k)?k+'(':k;}
 done=false; $('out').textContent=expr||'0';
}
$('calcBtn').onclick=()=>{$('calc').classList.toggle('open'); calcArm();};
$('calc').onclick=e=>{const b=e.target.closest('button'); if(b) press(b.textContent);};
['pointerdown','pointermove','wheel','scroll'].forEach(n=>$('calc').addEventListener(n,calcArm,true));
addEventListener('keydown',e=>{
 if(!$('calc').classList.contains('open')||/INPUT|TEXTAREA|SELECT/.test(e.target.tagName))return;
 const k={'*':'×','/':'÷','-':'−',Enter:'=',Backspace:'⌫',Escape:'C'}[e.key]||e.key;
 if(/^[\d.+^()×÷−=⌫C]$/.test(k)){e.preventDefault(); press(k); calcArm();}
});
addEventListener('wheel',e=>{if(e.ctrlKey||!e.target.closest('#stage'))return; e.preventDefault();
 zoom.x-=e.shiftKey?e.deltaY:e.deltaX; zoom.y-=e.shiftKey?0:e.deltaY; place();},{passive:false});
addEventListener('resize',()=>place());
// Stop the browser zooming the whole screen; zoom only the board instead
function zoomBoard(factor,cx,cy){
 const r=$('stage').getBoundingClientRect(), mx=cx-r.left-r.width/2, my=cy-r.top-r.height/2;
 const z=Math.min(5,Math.max(1,zoom.z*factor)), k=z/zoom.z;
 zoom=z===1?{z:1,x:0,y:0}:{z,x:mx-(mx-zoom.x)*k,y:my-(my-zoom.y)*k}; place();
}
const middle=()=>{const r=$('stage').getBoundingClientRect(); return [r.left+r.width/2,r.top+r.height/2];};
addEventListener('wheel',e=>{if(!e.ctrlKey)return; e.preventDefault(); zoomBoard(Math.exp(-e.deltaY*.01),e.clientX,e.clientY);},{passive:false});
addEventListener('keydown',e=>{if(!(e.ctrlKey||e.metaKey)||!['+','=','-','0'].includes(e.key))return;
 e.preventDefault(); zoomBoard(e.key==='0'?0:e.key==='-'?.8:1.25,...middle());});
document.addEventListener('touchmove',e=>{if(e.touches.length>1) e.preventDefault();},{passive:false});
['gesturestart','gesturechange','dblclick'].forEach(n=>document.addEventListener(n,e=>e.preventDefault(),{passive:false}));
</script></body></html>
"""


class Handler(BaseHTTPRequestHandler):
    def log_message(self, *args):
        pass  # keep the terminal clean

    def allowed(self):
        given = parse_qs(urlparse(self.path).query).get("k", [""])[0]
        if given == KEY or (self.command == "GET" and given == VIEW):
            return True
        self.send_error(403, "Use the full link shown in the terminal")
        return False

    def do_GET(self):
        path = urlparse(self.path).path
        if path not in ("/", "/events", "/pages"):
            self.send_error(404)
            return
        if not self.allowed():
            return
        self.send_response(200)
        if path == "/pages":
            self.send_header("Content-Type", "application/json")
            self.end_headers()
            with lock:
                body = json.dumps({"page": current, "pages": pages, "paper": paper})
            self.wfile.write(body.encode("utf-8"))
            return
        if path == "/":
            self.send_header("Content-Type", "text/html; charset=utf-8")
            self.end_headers()
            self.wfile.write(HTML.encode("utf-8"))
            return

        # Live stream of board updates
        self.send_header("Content-Type", "text/event-stream")
        self.send_header("Cache-Control", "no-cache")
        self.end_headers()
        q = queue.Queue()
        with lock:
            q.put(json.dumps(snapshot()))
            clients.append(q)
        try:
            while True:
                try:
                    msg = "data: " + q.get(timeout=15) + "\n\n"
                except queue.Empty:
                    msg = ": ping\n\n"
                self.wfile.write(msg.encode("utf-8"))
                self.wfile.flush()
        except OSError:
            pass  # that screen disconnected
        finally:
            with lock:
                clients.remove(q)

    def do_POST(self):
        if urlparse(self.path).path != "/op":
            self.send_error(404)
            return
        if not self.allowed():
            return
        try:
            length = int(self.headers.get("Content-Length", 0))
            if not 0 < length <= 4_000_000:
                raise ValueError
            op = json.loads(self.rfile.read(length))
            with lock:
                apply(op)
        except (ValueError, KeyError, TypeError, AttributeError):
            self.send_error(400)
            return
        self.send_response(204)
        self.end_headers()


def lan_ip():
    s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
    try:
        s.connect(("10.255.255.255", 1))  # sends nothing, only picks an interface
        return s.getsockname()[0]
    except OSError:
        return "127.0.0.1"
    finally:
        s.close()


if __name__ == "__main__":
    server = ThreadingHTTPServer(("0.0.0.0", PORT), Handler)
    server.daemon_threads = True
    threading.Thread(target=autosave, daemon=True).start()
    print("\n  Writing Pad is running\n")
    print(f"  Laptop:       http://localhost:{PORT}/?k={KEY}")
    print(f"  Phone, Wi-Fi: http://{lan_ip()}:{PORT}/?k={KEY}")
    print(f"  Phone, USB:   run 'adb reverse tcp:{PORT} tcp:{PORT}', then open the Laptop link")
    print(f"  Students:     http://{lan_ip()}:{PORT}/?k={VIEW}&view=1")
    print("\n  Press Ctrl+C to stop.\n")
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        print("Stopped.")
