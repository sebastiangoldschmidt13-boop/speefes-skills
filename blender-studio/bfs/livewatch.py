"""livewatch: watch videos the way a person does, and keep what was seen.

  python -m bfs.livewatch serve --a <video> [--b <video or frames dir>] [--markers m.json] [--notes n.json] [--port 8765]
      A localhost-only (127.0.0.1) page with two synced players (A reference, B remake). A frames dir for --b/--a is
      turned into an mp4 with ffmpeg first (cached in the temp folder, rebuilt when the folder changes).
      Shared play/pause, frame step, speed 0.25x-2x, 24-fps frame counter and timecode, a scrub bar with marker ticks
      (markers.json: [{"frame":..,"label":..,"type":..}], e.g. cut / impact / note), a B offset, and a note box.
      Keys: Space play/pause, Left/Right 1 frame, Shift+Left/Right 10 frames, [ and ] speed down/up, M / Shift+M
      next / previous marker, N focus the note box, Home / End first / last frame.
      Notes are POSTed as {"frame":int,"text":str} to /api/note and appended to the notes json
      (default: <markers>.notes.json, or <cache>/notes.json). Stop the server with Ctrl+C.

  python -m bfs.livewatch watch <video> --out dir [--fps 2] [--f0 0 --f1 N] [--sheet-secs 5] [--analysis-fps 12]
      No browser. Walks the video in time order, samples frames at a glance rate (--fps, default 2) into one contact
      sheet per --sheet-secs seconds, and writes timeline.json with one entry per second: cut frames, flash frames,
      motion (mean / max flow), big-motion flag, mean colour and colour change, rough count of salient blobs.
      It also writes markers.json (cuts, flashes, big motion) that `serve --markers` reads, so an agent can skim a
      long video from the sheets and the timeline, then open the browser on the interesting seconds.
      Frame numbers are 24-fps frame numbers for mp4 and frames folders alike.

Limits: the server is a viewer, not an editor; it needs a browser that can play h264 mp4. The event detector works on
160x90 frames, so it finds cuts, flashes and large moves, not small gestures; blob counts are a salience heuristic,
not a face or person detector.
"""
import argparse
import hashlib
import json
import mimetypes
import os
import re
import shutil
import subprocess
import sys
import tempfile
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

import cv2
import numpy as np

try:
    from . import cvtools
except ImportError:  # run as a script from bfs/
    sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
    from bfs import cvtools

FFMPEG_FALLBACK = r"C:\ai_engine\tools\ffmpeg.exe"
MAX_NOTE_BYTES = 64 * 1024
ALLOWED_HOSTS = ("127.0.0.1", "localhost", "[::1]")


def find_ffmpeg():
    return os.environ.get("FFMPEG") or shutil.which("ffmpeg") or (FFMPEG_FALLBACK if Path(FFMPEG_FALLBACK).exists() else None)


# ---------------------------------------------------------------------------------------------------- media prep


def frames_signature(folder):
    files = sorted(Path(folder).glob("frame_*.jpg"))
    if not files:
        raise SystemExit(f"no frame_NNNNN.jpg in {folder}")
    last = files[-1].stat()
    return f"{Path(folder).resolve()}|{len(files)}|{files[-1].name}|{int(last.st_mtime)}"


def frames_to_mp4(folder, cache_dir, ffmpeg=None, log=print):
    """Encode a frames folder (24 fps, frame_NNNNN.jpg, maybe still growing) to a cached mp4."""
    ffmpeg = ffmpeg or find_ffmpeg()
    if not ffmpeg:
        raise SystemExit("ffmpeg not found (set FFMPEG or put it on PATH) - needed to play a frames folder")
    cache = Path(cache_dir)
    cache.mkdir(parents=True, exist_ok=True)
    out = cache / ("frames-" + hashlib.sha1(frames_signature(folder).encode()).hexdigest()[:12] + ".mp4")
    if out.exists() and out.stat().st_size > 0:
        return out
    nums = sorted(int(p.stem.split("_")[-1]) for p in Path(folder).glob("frame_*.jpg"))
    start = nums[0]
    # only the unbroken run from the first frame, so a render in progress does not stop at a gap
    n = 1
    while n < len(nums) and nums[n] == nums[n - 1] + 1:
        n += 1
    pat = str(Path(folder) / "frame_%05d.jpg")
    tmp = out.with_suffix(".part.mp4")
    cmd = [ffmpeg, "-y", "-v", "error", "-framerate", "24", "-start_number", str(start), "-i", pat, "-frames:v", str(n),
           "-vf", "scale=trunc(iw/2)*2:trunc(ih/2)*2", "-c:v", "libx264", "-preset", "veryfast", "-crf", "23",
           "-pix_fmt", "yuv420p", "-movflags", "+faststart", str(tmp)]
    log(f"[livewatch] encoding {n} frames from {folder} -> {out.name}")
    r = subprocess.run(cmd, capture_output=True, text=True)
    if r.returncode != 0 or not tmp.exists():
        raise SystemExit(f"ffmpeg failed: {r.stderr[-400:]}")
    tmp.replace(out)
    return out


def probe(path):
    cap = cv2.VideoCapture(str(path))
    if not cap.isOpened():
        raise SystemExit(f"cannot open video {path}")
    fps = cap.get(cv2.CAP_PROP_FPS) or 24.0
    n = cap.get(cv2.CAP_PROP_FRAME_COUNT)
    w, h = cap.get(cv2.CAP_PROP_FRAME_WIDTH), cap.get(cv2.CAP_PROP_FRAME_HEIGHT)
    cap.release()
    return {"fps": fps, "duration": n / fps, "width": int(w), "height": int(h)}


def prepare(src, cache_dir, ffmpeg=None, log=print):
    p = Path(src)
    if not p.exists():
        raise SystemExit(f"not found: {src}")
    path = frames_to_mp4(p, cache_dir, ffmpeg, log) if p.is_dir() else p
    return {"path": path.resolve(), "source": str(src), **probe(path)}


# ---------------------------------------------------------------------------------------------------- the page

PAGE = r"""<!doctype html>
<html lang="en">
<head>
<meta charset="utf-8">
<title>livewatch</title>
<meta name="viewport" content="width=device-width, initial-scale=1">
<style>
:root{--bg:#14161a;--panel:#1d2026;--ink:#e8eaee;--dim:#98a0ad;--acc:#ffb454;--line:#2c313a;--cut:#ff5d73;--impact:#ffd166;--note:#5ad1ff}
*{box-sizing:border-box}
body{margin:0;background:var(--bg);color:var(--ink);font:14px/1.4 system-ui,Segoe UI,Arial,sans-serif}
header{display:flex;gap:16px;align-items:baseline;padding:8px 14px;border-bottom:1px solid var(--line)}
h1{font-size:15px;margin:0;font-weight:600}
.dim{color:var(--dim)}
main{padding:10px 14px;display:grid;gap:10px}
.players{display:grid;grid-template-columns:1fr 1fr;gap:10px}
.players.single{grid-template-columns:1fr}
figure{margin:0;background:var(--panel);border:1px solid var(--line);border-radius:6px;overflow:hidden}
figcaption{padding:4px 8px;font-size:12px;color:var(--dim);display:flex;justify-content:space-between}
video{display:block;width:100%;background:#000;aspect-ratio:16/9}
.bar{background:var(--panel);border:1px solid var(--line);border-radius:6px;padding:8px 10px;display:grid;gap:8px}
.row{display:flex;flex-wrap:wrap;gap:8px;align-items:center}
button,select,input[type=number],input[type=text]{background:#262b33;color:var(--ink);border:1px solid #3a414c;border-radius:4px;padding:5px 9px;font:inherit}
button{cursor:pointer}button:hover{border-color:var(--acc)}
button:focus-visible,select:focus-visible,input:focus-visible{outline:2px solid var(--acc);outline-offset:1px}
#counter{font:600 18px ui-monospace,Consolas,monospace;min-width:7ch}
#timecode{font:14px ui-monospace,Consolas,monospace;color:var(--dim)}
#scrubwrap{position:relative;padding-top:18px}
#ticks{position:absolute;left:0;right:0;top:0;height:18px}
.tick{position:absolute;top:0;width:9px;height:18px;margin-left:-4px;padding:0;border:0;background:transparent;cursor:pointer}
.tick::after{content:"";position:absolute;left:4px;top:2px;width:2px;height:14px;background:var(--note)}
.tick.cut::after{background:var(--cut)}.tick.impact::after{background:var(--impact)}
.tick:focus-visible{outline:2px solid var(--acc)}
#scrub{width:100%;margin:0}
#note{flex:1;min-width:220px}
ul{margin:0;padding:0;list-style:none;max-height:170px;overflow:auto;font-size:13px}
li{display:flex;gap:8px;padding:2px 0;border-bottom:1px solid var(--line)}
li button{padding:1px 6px}
.legend span{display:inline-block;margin-right:12px}
.sw{display:inline-block;width:10px;height:10px;margin-right:4px;border-radius:2px;vertical-align:-1px}
#status{min-height:1.3em;color:var(--dim)}
.sr{position:absolute;left:-9999px}
</style>
</head>
<body>
<header><h1>livewatch</h1><span class="dim" id="subtitle"></span><span class="dim" style="margin-left:auto">frame numbers are 24 fps</span></header>
<main>
<section class="players" id="players" aria-label="Video players">
  <figure><video id="va" preload="auto" muted playsinline aria-label="Video A, reference"></video><figcaption><span id="la">A</span><span id="ia"></span></figcaption></figure>
  <figure id="figb"><video id="vb" preload="auto" muted playsinline aria-label="Video B, remake"></video><figcaption><span id="lb">B</span><span id="ib"></span></figcaption></figure>
</section>
<section class="bar" aria-label="Transport">
  <div class="row">
    <button id="play" aria-label="Play or pause (Space)" aria-keyshortcuts="Space">Play</button>
    <button id="back10" aria-label="Back 10 frames">-10</button>
    <button id="back1" aria-label="Back 1 frame (Left arrow)">-1</button>
    <button id="fwd1" aria-label="Forward 1 frame (Right arrow)">+1</button>
    <button id="fwd10" aria-label="Forward 10 frames">+10</button>
    <span id="counter" aria-live="off">f0</span><span id="timecode">00:00.000</span>
    <label>Speed <select id="speed" aria-label="Playback speed">
      <option value="0.25">0.25x</option><option value="0.5">0.5x</option><option value="1" selected>1x</option><option value="1.5">1.5x</option><option value="2">2x</option></select></label>
    <label id="offlab">B offset (frames) <input id="offset" type="number" value="0" step="1" style="width:6em" aria-label="B offset in frames"></label>
    <button id="prevm" aria-label="Previous marker (Shift+M)">&lt; marker</button>
    <button id="nextm" aria-label="Next marker (M)">marker &gt;</button>
  </div>
  <div id="scrubwrap"><div id="ticks" role="group" aria-label="Markers"></div>
    <input id="scrub" type="range" min="0" max="1" step="1" value="0" aria-label="Scrub position, frames"></div>
  <div class="row legend"><span><i class="sw" style="background:var(--cut)"></i>cut</span><span><i class="sw" style="background:var(--impact)"></i>impact</span><span><i class="sw" style="background:var(--note)"></i>note / other</span></div>
</section>
<section class="bar" aria-label="Notes">
  <div class="row"><label class="sr" for="note">Note for this frame</label>
    <input id="note" type="text" maxlength="2000" placeholder="What do you see at this frame? (N to focus, Enter to save)">
    <button id="addnote" aria-label="Save note at the current frame">Note</button><span id="status" role="status" aria-live="polite"></span></div>
  <ul id="notes" aria-label="Saved notes"></ul>
</section>
</main>
<script>
"use strict";
const FPS=24, $=id=>document.getElementById(id);
let cfg=null, total=1, frame=0, playing=false, markers=[], offset=0, raf=0;
const va=$("va"), vb=$("vb");
const pad=(n,w)=>String(n).padStart(w,"0");
function tc(f){const s=f/FPS, m=Math.floor(s/60); return pad(m,2)+":"+pad(Math.floor(s%60),2)+"."+pad(Math.round((s%1)*1000),3);}
function tFor(f){return (f+0.5)/FPS;}            // middle of the frame, so seeking lands inside it
function seek(f){
  frame=Math.max(0,Math.min(total-1,Math.round(f)));
  va.currentTime=Math.min(tFor(frame),va.duration||1e9);
  if(cfg.b) vb.currentTime=Math.max(0,tFor(frame+offset));
  paint();
}
function paint(){
  $("counter").textContent="f"+frame; $("timecode").textContent=tc(frame); $("scrub").value=frame;
  $("ia").textContent=cfg?("A "+cfg.a.width+"x"+cfg.a.height+" @"+cfg.a.fps.toFixed(2)):"";
  if(cfg&&cfg.b) $("ib").textContent="B "+cfg.b.width+"x"+cfg.b.height+" @"+cfg.b.fps.toFixed(2);
}
function setPlaying(p){
  playing=p; $("play").textContent=p?"Pause":"Play";
  if(p){ if(frame>=total-1) seek(0); va.play(); if(cfg.b) vb.play(); loop(); }
  else { va.pause(); if(cfg.b) vb.pause(); cancelAnimationFrame(raf); seek(Math.floor(va.currentTime*FPS)); }
}
function loop(){
  frame=Math.min(total-1,Math.floor(va.currentTime*FPS)); paint();
  if(cfg.b){ const want=va.currentTime+offset/FPS; if(Math.abs(vb.currentTime-want)>0.1) vb.currentTime=Math.max(0,want); }
  if(va.ended||frame>=total-1){ setPlaying(false); return; }
  raf=requestAnimationFrame(loop);
}
function step(d){ if(playing) setPlaying(false); seek(frame+d); }
function jumpMarker(dir){
  const ms=markers.map(m=>m.frame).sort((a,b)=>a-b);
  const t=dir>0?ms.find(f=>f>frame):[...ms].reverse().find(f=>f<frame);
  if(t!==undefined){ if(playing) setPlaying(false); seek(t); }
}
function renderMarkers(){
  const box=$("ticks"); box.textContent="";
  markers.forEach(m=>{
    const b=document.createElement("button"); b.className="tick "+(m.type||"note");
    b.style.left=(100*m.frame/Math.max(1,total-1))+"%";
    b.setAttribute("aria-label",(m.type||"marker")+" at frame "+m.frame+(m.label?": "+m.label:""));
    b.title=(m.type||"marker")+" f"+m.frame+(m.label?" - "+m.label:"");
    b.addEventListener("click",()=>{ if(playing) setPlaying(false); seek(m.frame); });
    box.appendChild(b);
  });
}
function renderNotes(list){
  const ul=$("notes"); ul.textContent="";
  list.slice().sort((a,b)=>a.frame-b.frame).forEach(n=>{
    const li=document.createElement("li"), b=document.createElement("button"), s=document.createElement("span");
    b.textContent="f"+n.frame; b.setAttribute("aria-label","Go to frame "+n.frame);
    b.addEventListener("click",()=>{ if(playing) setPlaying(false); seek(n.frame); });
    s.textContent=n.text; li.append(b,s); ul.appendChild(li);
  });
}
async function saveNote(){
  const text=$("note").value.trim(); if(!text) return;
  $("status").textContent="saving...";
  try{
    const r=await fetch("/api/note",{method:"POST",headers:{"Content-Type":"application/json"},body:JSON.stringify({frame,text})});
    const j=await r.json(); if(!r.ok) throw new Error(j.error||r.status);
    $("note").value=""; $("status").textContent="saved note #"+j.count+" at f"+frame;
    markers=markers.filter(m=>!m._n); markers.push({frame,label:text,type:"note",_n:1}); renderMarkers();
    const nr=await fetch("/api/notes"); renderNotes(await nr.json());
  }catch(e){ $("status").textContent="not saved: "+e.message; }
}
async function init(){
  cfg=await (await fetch("/api/config")).json();
  $("subtitle").textContent=cfg.a.source+(cfg.b?"   vs   "+cfg.b.source:"");
  $("la").textContent="A "+(cfg.a.source.split(/[\\/]/).pop()); va.src="/media/a";
  if(cfg.b){ $("lb").textContent="B "+(cfg.b.source.split(/[\\/]/).pop()); vb.src="/media/b"; }
  else { $("figb").hidden=true; $("players").classList.add("single"); $("offlab").hidden=true; }
  total=Math.max(1,Math.floor(Math.max(cfg.a.duration,cfg.b?cfg.b.duration:0)*FPS));
  $("scrub").max=total-1;
  markers=cfg.markers||[]; renderMarkers(); renderNotes(cfg.notes||[]); paint();
}
$("play").onclick=()=>setPlaying(!playing);
$("back1").onclick=()=>step(-1); $("fwd1").onclick=()=>step(1); $("back10").onclick=()=>step(-10); $("fwd10").onclick=()=>step(10);
$("prevm").onclick=()=>jumpMarker(-1); $("nextm").onclick=()=>jumpMarker(1);
$("speed").onchange=e=>{ va.playbackRate=vb.playbackRate=parseFloat(e.target.value); };
$("offset").onchange=e=>{ offset=parseInt(e.target.value||"0",10)||0; seek(frame); };
$("scrub").oninput=e=>{ if(playing) setPlaying(false); seek(parseInt(e.target.value,10)); };
$("addnote").onclick=saveNote;
$("note").addEventListener("keydown",e=>{ if(e.key==="Enter"){ e.preventDefault(); saveNote(); } e.stopPropagation(); });
document.addEventListener("keydown",e=>{
  if(e.target.matches("input[type=text],input[type=number],select")||e.ctrlKey||e.metaKey||e.altKey) return;
  const k=e.key; let used=true;
  if(k===" "&&e.target.tagName!=="BUTTON") setPlaying(!playing);
  else if(k==="ArrowLeft"&&e.target.id!=="scrub") step(e.shiftKey?-10:-1);
  else if(k==="ArrowRight"&&e.target.id!=="scrub") step(e.shiftKey?10:1);
  else if(k==="[") { const s=$("speed"); s.selectedIndex=Math.max(0,s.selectedIndex-1); s.onchange({target:s}); }
  else if(k==="]") { const s=$("speed"); s.selectedIndex=Math.min(s.options.length-1,s.selectedIndex+1); s.onchange({target:s}); }
  else if(k==="m"||k==="M") jumpMarker(e.shiftKey?-1:1);
  else if(k==="n"||k==="N") $("note").focus();
  else if(k==="Home") seek(0); else if(k==="End") seek(total-1);
  else used=false;
  if(used) e.preventDefault();
});
va.addEventListener("loadedmetadata",()=>seek(frame));
init();
</script>
</body>
</html>
"""


# ---------------------------------------------------------------------------------------------------- the server


class State:
    def __init__(self, a, b, markers, notes_path):
        self.a, self.b, self.markers = a, b, markers
        self.notes_path = Path(notes_path)
        self.lock = threading.Lock()
        self.notes = []
        if self.notes_path.exists():
            try:
                self.notes = json.loads(self.notes_path.read_text(encoding="utf-8"))
            except (OSError, ValueError):
                self.notes = []

    def config(self):
        def pub(v):
            return None if v is None else {k: v[k] for k in ("source", "fps", "duration", "width", "height")}
        return {"a": pub(self.a), "b": pub(self.b), "markers": self.markers, "notes": self.notes}

    def add_note(self, frame, text):
        with self.lock:
            self.notes.append({"frame": int(frame), "text": text, "t": time.strftime("%Y-%m-%dT%H:%M:%S")})
            self.notes_path.parent.mkdir(parents=True, exist_ok=True)
            tmp = self.notes_path.with_suffix(self.notes_path.suffix + ".tmp")
            tmp.write_text(json.dumps(self.notes, indent=1), encoding="utf-8")
            tmp.replace(self.notes_path)
            return len(self.notes)


def make_handler(state):
    class Handler(BaseHTTPRequestHandler):
        server_version = "livewatch"

        def log_message(self, fmt, *args):
            if os.environ.get("LIVEWATCH_VERBOSE"):
                sys.stderr.write("[livewatch] " + fmt % args + "\n")

        def _host_ok(self):
            host = self.headers.get("Host") or ""
            name = host.split("]")[0] + "]" if host.startswith("[") else host.split(":")[0]
            return name in ALLOWED_HOSTS

        def _send(self, code, body=b"", ctype="application/json", extra=None):
            self.send_response(code)
            self.send_header("Content-Type", ctype)
            self.send_header("Content-Length", str(len(body)))
            self.send_header("Cache-Control", "no-store")
            self.send_header("X-Content-Type-Options", "nosniff")
            for k, v in (extra or {}).items():
                self.send_header(k, v)
            self.end_headers()
            if self.command != "HEAD":
                self.wfile.write(body)

        def _json(self, code, obj):
            self._send(code, json.dumps(obj).encode("utf-8"))

        def do_HEAD(self):
            self.do_GET()

        def do_GET(self):
            if not self._host_ok():
                return self._json(403, {"error": "bad host"})
            path = self.path.split("?", 1)[0]
            if path in ("/", "/index.html"):
                return self._send(200, PAGE.encode("utf-8"), "text/html; charset=utf-8")
            if path == "/api/config":
                return self._json(200, state.config())
            if path == "/api/notes":
                return self._json(200, state.notes)
            if path in ("/media/a", "/media/b"):
                v = state.a if path.endswith("a") else state.b
                if v is None:
                    return self._json(404, {"error": "no such video"})
                return self._media(v["path"])
            self._json(404, {"error": "not found"})

        def _media(self, p):
            size = p.stat().st_size
            ctype = mimetypes.guess_type(str(p))[0] or "video/mp4"
            rng = self.headers.get("Range")
            start, end, code = 0, size - 1, 200
            if rng:
                m = re.fullmatch(r"bytes=(\d*)-(\d*)", rng.strip())
                if not m or (m.group(1) == "" and m.group(2) == ""):
                    return self._send(416, b"", "text/plain", {"Content-Range": f"bytes */{size}"})
                if m.group(1) == "":
                    start = max(0, size - int(m.group(2)))
                else:
                    start = int(m.group(1))
                    if m.group(2):
                        end = min(size - 1, int(m.group(2)))
                if start >= size or start > end:
                    return self._send(416, b"", "text/plain", {"Content-Range": f"bytes */{size}"})
                code = 206
            length = end - start + 1
            self.send_response(code)
            self.send_header("Content-Type", ctype)
            self.send_header("Accept-Ranges", "bytes")
            self.send_header("Content-Length", str(length))
            self.send_header("Cache-Control", "no-store")
            if code == 206:
                self.send_header("Content-Range", f"bytes {start}-{end}/{size}")
            self.end_headers()
            if self.command == "HEAD":
                return
            try:
                with open(p, "rb") as fh:
                    fh.seek(start)
                    left = length
                    while left > 0:
                        chunk = fh.read(min(1 << 20, left))
                        if not chunk:
                            break
                        self.wfile.write(chunk)
                        left -= len(chunk)
            except (BrokenPipeError, ConnectionResetError, ConnectionAbortedError):
                pass

        def do_POST(self):
            if not self._host_ok():
                return self._json(403, {"error": "bad host"})
            if self.path.split("?", 1)[0] != "/api/note":
                return self._json(404, {"error": "not found"})
            try:
                n = int(self.headers.get("Content-Length") or 0)
            except ValueError:
                n = -1
            if n <= 0 or n > MAX_NOTE_BYTES:
                return self._json(413 if n > 0 else 400, {"error": "bad body size"})
            try:
                obj = json.loads(self.rfile.read(n).decode("utf-8"))
                frame, text = obj["frame"], obj["text"]
            except (ValueError, KeyError, TypeError, UnicodeDecodeError):
                return self._json(400, {"error": "need JSON {frame:int,text:str}"})
            if isinstance(frame, bool) or not isinstance(frame, int) or frame < 0 or not isinstance(text, str) or not text.strip() or len(text) > 2000:
                return self._json(400, {"error": "frame must be a non-negative int, text a non-empty string (max 2000)"})
            count = state.add_note(frame, text.strip())
            self._json(200, {"ok": True, "count": count, "frame": frame})

    return Handler


def load_markers(path):
    if not path:
        return []
    try:
        data = json.loads(Path(path).read_text(encoding="utf-8"))
    except (OSError, ValueError) as e:
        raise SystemExit(f"cannot read markers {path}: {e}")
    if isinstance(data, dict):
        data = data.get("markers", [])
    out = []
    for m in data:
        if isinstance(m, dict) and isinstance(m.get("frame"), (int, float)):
            out.append({"frame": int(m["frame"]), "label": str(m.get("label", "")), "type": str(m.get("type", "note"))})
    return out


def make_server(a, b=None, markers=None, notes=None, port=8765, cache_dir=None, log=print):
    """Build (not start) the server. Port 0 picks a free port. Returns (httpd, state)."""
    cache = Path(cache_dir) if cache_dir else Path(tempfile.gettempdir()) / "livewatch-cache"
    va = prepare(a, cache, log=log)
    vb = prepare(b, cache, log=log) if b else None
    mk = load_markers(markers)
    notes_path = Path(notes) if notes else (Path(str(markers) + ".notes.json") if markers else cache / "notes.json")
    st = State(va, vb, mk, notes_path)
    httpd = ThreadingHTTPServer(("127.0.0.1", int(port)), make_handler(st))
    httpd.daemon_threads = True
    return httpd, st


def cmd_serve(args):
    httpd, st = make_server(args.a, args.b, args.markers, args.notes, args.port, args.cache)
    host, port = httpd.server_address[:2]
    print(f"[livewatch] http://{host}:{port}/   (localhost only; Ctrl+C to stop)")
    print(f"[livewatch] notes -> {st.notes_path}")
    try:
        httpd.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        httpd.server_close()
    return 0


# ---------------------------------------------------------------------------------------------------- watch


def blobs(im, min_frac=0.02):
    """Rough count of separate salient regions (>= min_frac of the frame). Not a person detector."""
    s = cvtools.saliency(im)
    m = (s >= max(0.45, float(np.percentile(s, 85)))).astype(np.uint8)
    m = cv2.morphologyEx(m, cv2.MORPH_OPEN, np.ones((3, 3), np.uint8))
    n, _, st, _ = cv2.connectedComponentsWithStats(m, connectivity=8)
    return int(sum(1 for i in range(1, n) if st[i, cv2.CC_STAT_AREA] >= min_frac * m.size))


def tc(f):
    s = f / 24
    return f"{int(s // 60):02d}:{s % 60:06.3f}"


def iter_small(src, f0, f1, stride, size=(320, 180), use_ffmpeg=True):
    """Yield (frame_number, BGR frame of `size`) every `stride` 24-fps frames. An mp4 is decoded by one ffmpeg process
    (threaded, scaled in the filter), which is several times faster than stepping through it with OpenCV."""
    ff = find_ffmpeg() if use_ffmpeg else None
    p = Path(src)
    if ff and p.is_file():
        w, h = size
        cmd = [ff, "-v", "error", "-ss", f"{f0 / 24:.4f}", "-t", f"{(f1 - f0) / 24:.4f}", "-i", str(p), "-an",
               "-vf", f"fps={24 / stride:.5f},scale={w}:{h}:flags=area", "-f", "rawvideo", "-pix_fmt", "bgr24", "-"]
        proc = subprocess.Popen(cmd, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL)
        n, size_b = 0, w * h * 3
        try:
            while True:
                buf = proc.stdout.read(size_b)
                if len(buf) < size_b:
                    break
                yield f0 + n * stride, np.frombuffer(buf, np.uint8).reshape(h, w, 3).copy()
                n += 1
        finally:
            proc.stdout.close()
            proc.kill()
            proc.wait()
        return
    fs = cvtools.FrameSource(src, size=size)
    try:
        for f in range(f0, f1, stride):
            im = fs.get(f)
            if im is None:
                break
            yield f, im
    finally:
        fs.close()


def analyse(src, f0, f1, analysis_fps=12, glance_fps=2, log=print):
    """One pass over the video. Per analysis step: pixel diff, histogram distance, luma, flow magnitude, mean colour.
    Also keeps a 320x180 tile for every glance-rate frame. Returns (records, stride, glance, tiles)."""
    stride = max(1, round(24 / analysis_fps))
    glance = max(stride, round(24 / glance_fps / stride) * stride)
    recs, tiles, prev, prev_g = [], {}, None, None
    for f, big in iter_small(src, f0, f1, stride):
        im = cv2.resize(big, (160, 90), interpolation=cv2.INTER_AREA)
        g = cv2.cvtColor(im, cv2.COLOR_BGR2GRAY)
        r = {"f": f, "luma": float(g.mean()), "bgr": im.reshape(-1, 3).mean(0), "pix": 0.0, "hist": 0.0, "mag": 0.0, "ncc": 1.0}
        if prev is not None:
            a_, b_ = (cv2.resize(x, (80, 45), interpolation=cv2.INTER_AREA).astype(np.float32).ravel() for x in (g, prev_g))
            a_, b_ = a_ - a_.mean(), b_ - b_.mean()
            den = float(np.sqrt((a_ * a_).sum() * (b_ * b_).sum()))
            r["ncc"] = float((a_ * b_).sum() / den) if den > 1e-6 else 1.0
            r["pix"] = float(np.abs(g.astype(np.float32) - prev_g.astype(np.float32)).mean() / 255)
            r["hist"] = cvtools.hist_distance(im, prev)
            fl = cv2.calcOpticalFlowFarneback(prev_g, g, None, 0.5, 2, 9, 2, 5, 1.1, 0)
            r["mag"] = float(np.hypot(fl[..., 0], fl[..., 1]).mean())
        recs.append(r)
        if (f - f0) % glance == 0:
            tiles[f] = big
        prev, prev_g = im, g
    return recs, stride, glance, tiles


def classify(recs, stride):
    """Mark cuts (a hard change that stays), flashes (a luma spike that comes back within ~0.25 s) and big motion
    (the top of this video's own flow range). A cut is a big pixel + colour change, or a frame whose structure no
    longer correlates with the one before (two shots with similar average colour still differ in structure)."""
    n = len(recs)
    pix = np.array([r["pix"] for r in recs])
    hist = np.array([r["hist"] for r in recs])
    mag = np.array([r["mag"] for r in recs])
    ncc = np.array([r["ncc"] for r in recs])
    # change score: half "structure no longer correlates", half "colour histogram moved". A cut is the strongest
    # change within +-2 analysis steps, so a burst of fast action (many big changes in a row) is not a row of cuts.
    d = 0.5 * (1 - ncc) + 0.5 * hist
    cut_thr = 0.3
    for r in recs:
        r["cut"] = r["flash"] = False
    i = 1
    while i < n:
        r = recs[i]
        dl = r["luma"] - recs[i - 1]["luma"]
        near = np.delete(d[max(1, i - 2):i + 3], i - max(1, i - 2))
        hard = bool(d[i] >= cut_thr and hist[i] >= 0.2 and (len(near) == 0 or d[i] >= near.max()))
        spike = abs(dl) > 25 and pix[i] > 0.08 and (r["luma"] > 185 or r["luma"] < 30 or abs(dl) > 45)
        if hard or spike:
            # does the picture come back to what it was before (within 3 analysis steps)? then it is a flash
            back = next((k for k in range(i + 1, min(n, i + 4)) if abs(recs[k]["luma"] - recs[i - 1]["luma"]) < 0.35 * abs(dl) and spike), None)
            if back is not None:
                for k in range(i, back):
                    recs[k]["flash"] = True
                i = back + 1
                continue
            if hard:
                r["cut"] = True
            elif spike:
                r["flash"] = True
        i += 1
    hi = float(np.percentile(mag[1:], 93)) if n > 6 else float(mag.max() if n else 0)
    for r in recs:
        r["big"] = bool(r["mag"] >= max(hi, 0.8) and not r["cut"] and not r["flash"])
    return {"cut_threshold": round(cut_thr, 4), "big_motion_threshold": round(max(hi, 0.8), 3)}


def seconds_timeline(recs, f0, f1, thresholds):
    out, prev_col = [], None
    secs = range(f0 // 24, (f1 + 23) // 24)
    for s in secs:
        a, b = s * 24, s * 24 + 24
        rs = [r for r in recs if a <= r["f"] < b]
        if not rs:
            continue
        col = np.mean([r["bgr"] for r in rs], axis=0)
        de = 0.0
        if prev_col is not None:
            de = float(np.linalg.norm(cvtools.lab(np.uint8([[col]])).reshape(3) - cvtools.lab(np.uint8([[prev_col]])).reshape(3)))
        mags = [r["mag"] for r in rs]
        out.append({"t": s, "timecode": tc(a), "frames": [a, b], "cuts": [r["f"] for r in rs if r["cut"]],
                    "flashes": [r["f"] for r in rs if r["flash"]], "motion_mean": round(float(np.mean(mags)), 3),
                    "motion_max": round(float(np.max(mags)), 3), "big_motion": sum(1 for r in rs if r["big"]) >= 2,
                    "colour": cvtools.hexof(col), "colour_change": round(de, 1), "colour_jump": bool(de > 18),
                    "luma": round(float(np.mean([r["luma"] for r in rs])), 1)})
        prev_col = col
    return out


def cmd_watch(args):
    src = Path(args.video)
    fs = cvtools.FrameSource(src)
    f0 = args.f0
    f1 = fs.n if args.f1 is None else min(args.f1, fs.n)
    fs.close()
    if f1 <= f0:
        raise SystemExit(f"empty range {f0}..{f1}")
    out = Path(args.out)
    out.mkdir(parents=True, exist_ok=True)
    t0 = time.time()
    recs, stride, glance, tiles = analyse(src, f0, f1, args.analysis_fps, args.fps)
    th = classify(recs, stride)
    secs = seconds_timeline(recs, f0, f1, th)
    # glance-rate frames and contact sheets
    per = int(args.sheet_secs)
    cutset = {r["f"] for r in recs if r["cut"]}
    flashset = {r["f"] for r in recs if r["flash"]}
    sheets, faces_total = [], 0
    for s0 in range(f0 // 24 // per * per, (f1 + 23) // 24, per):
        a, b = max(f0, s0 * 24), min(f1, (s0 + per) * 24)
        row_tiles = []
        for f in range(a, b, glance):
            im = tiles.get(f)
            if im is None:
                continue
            im = im.copy()
            near = [c for c in cutset if f <= c < f + glance]
            nearf = [c for c in flashset if f <= c < f + glance]
            if near or nearf:
                cv2.rectangle(im, (0, 0), (im.shape[1] - 1, im.shape[0] - 1), (0, 0, 255) if near else (0, 200, 255), 4)
            cvtools.label(im, f"f{f} {tc(f)}" + (f" CUT f{near[0]}" if near else f" FLASH f{nearf[0]}" if nearf else ""), (6, 18), 0.5)
            row_tiles.append((f, im))
        if not row_tiles:
            continue
        cols = min(5, len(row_tiles))
        rows = []
        for i in range(0, len(row_tiles), cols):
            row = [t[1] for t in row_tiles[i:i + cols]]
            while len(row) < cols:
                row.append(np.zeros_like(row[0]))
            rows.append(np.hstack(row))
        name = f"sheet_{s0:04d}-{s0 + per:04d}s.jpg"
        cvtools.imwrite(out / name, np.vstack(rows))
        sheets.append({"name": name, "t0": s0, "t1": s0 + per, "n_tiles": len(row_tiles)})
        for sec in secs:
            if s0 <= sec["t"] < s0 + per:
                sec["sheet"] = name
                fm = tiles.get(min(tiles, key=lambda t: abs(t - (sec["frames"][0] + 12))))
                sec["blobs"] = blobs(fm) if fm is not None else 0
    markers = []
    for sec in secs:
        markers += [{"frame": f, "label": "cut", "type": "cut"} for f in sec["cuts"]]
        markers += [{"frame": f, "label": "flash", "type": "flash"} for f in sec["flashes"]]
        if sec["big_motion"]:
            markers.append({"frame": sec["frames"][0], "label": f"big motion {sec['motion_max']}", "type": "impact"})
        if sec["colour_jump"]:
            markers.append({"frame": sec["frames"][0], "label": f"colour change {sec['colour_change']}", "type": "colour"})
    cuts = sorted(cutset)
    summary = {"video": str(src), "range": [f0, f1], "seconds": len(secs), "cuts": len(cuts), "flashes": len(flashset),
               "big_motion_seconds": sum(1 for s in secs if s["big_motion"]), "colour_jumps": sum(1 for s in secs if s["colour_jump"]),
               "avg_shot_seconds": round((f1 - f0) / 24 / (len(cuts) + 1), 2), "thresholds": th,
               "glance_fps": round(24 / glance, 2), "analysis_fps": args.analysis_fps, "sheets": len(sheets),
               "elapsed_s": round(time.time() - t0, 1)}
    (out / "timeline.json").write_text(json.dumps({"summary": summary, "seconds": secs, "sheets": sheets}, indent=1), encoding="utf-8")
    (out / "markers.json").write_text(json.dumps(sorted(markers, key=lambda m: m["frame"]), indent=1), encoding="utf-8")
    for k, v in summary.items():
        print(f"{k}: {v}")
    print(f"out: {out}")
    return 0


def build_parser():
    p = argparse.ArgumentParser(prog="bfs.livewatch", description="Watch videos like a person and record what was seen.")
    sub = p.add_subparsers(dest="cmd", required=True)
    s = sub.add_parser("serve", help="localhost player for A (reference) and B (remake)")
    s.add_argument("--a", required=True)
    s.add_argument("--b")
    s.add_argument("--markers")
    s.add_argument("--notes")
    s.add_argument("--port", type=int, default=8765)
    s.add_argument("--cache", help="folder for the mp4 made from a frames dir (default: temp)")
    s = sub.add_parser("watch", help="contact sheets and a per-second event timeline, no browser")
    s.add_argument("video")
    s.add_argument("--out", required=True)
    s.add_argument("--fps", type=float, default=2.0, help="glance rate for the contact sheets")
    s.add_argument("--f0", type=int, default=0)
    s.add_argument("--f1", type=int, default=None)
    s.add_argument("--sheet-secs", type=int, default=5)
    s.add_argument("--analysis-fps", type=float, default=12.0)
    return p


def main(argv=None):
    a = build_parser().parse_args(argv)
    return cmd_serve(a) if a.cmd == "serve" else cmd_watch(a)


if __name__ == "__main__":
    sys.exit(main())
