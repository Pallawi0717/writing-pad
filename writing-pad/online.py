"""
Online version: every teacher gets a separate classroom.
Keep this file beside writing_pad.py. Run:  python online.py
"""
import json
import os
import queue
import secrets
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import parse_qs, urlparse

import writing_pad as wp  # reuses the page and the drawing logic

MAX_ROOMS = 100
MAX_ROOM_BYTES = 15_000_000     # limits how much one class can upload
MAX_LISTENERS = 100             # screens per classroom
IDLE_SECONDS = 12 * 3600
rooms = {}                      # teacher key -> room
views = {}                      # student key -> teacher key
FIELDS = ("pages", "current", "paper", "theme", "clients")

HOME = """<!DOCTYPE html><meta charset="utf-8"><title>Writing Pad</title>
<meta name="viewport" content="width=device-width,initial-scale=1">
<body style="font-family:sans-serif;text-align:center;padding:40px;background:#dfe8da">
<h1>Writing Pad</h1><p>Teach from your phone. Students follow on theirs.</p>
<form method="post" action="/new"><button style="font-size:20px;padding:14px 24px">Create a classroom</button></form>
<p>Bookmark your classroom page. Its link is your key, so don't share it with students.</p>"""

SHARE = """<button style="position:fixed;right:10px;bottom:10px;z-index:8;padding:8px"
onclick="navigator.clipboard.writeText(location.origin+'/?k=%s&view=1').then(()=>this.textContent='Copied')">Copy student link</button></body>"""


def new_room():
    now = time.time()
    for k, r in list(rooms.items()):
        if not r["clients"] and now - r["used"] > IDLE_SECONDS:
            views.pop(r["view"], None)
            del rooms[k]
    if len(rooms) >= MAX_ROOMS:
        return None
    key, view = secrets.token_urlsafe(12), secrets.token_urlsafe(9)
    rooms[key] = {"pages": [[]], "current": 0, "paper": "plain", "theme": "",
                  "clients": [], "view": view, "bytes": 0, "used": now}
    views[view] = key
    return key


def use(room, action):
    """Run the single-board code on one room's data. Call with wp.lock held."""
    for name in FIELDS:
        setattr(wp, name, room[name])
    result = action()
    for name in FIELDS:
        room[name] = getattr(wp, name)
    room["used"] = time.time()
    return result


class Handler(BaseHTTPRequestHandler):
    def log_message(self, *args):
        pass  # never log links, because they contain keys

    def find(self):
        """Return (path, room, is_teacher) for the key in the link."""
        url = urlparse(self.path)
        k = parse_qs(url.query).get("k", [""])[0]
        return url.path, rooms.get(k) or rooms.get(views.get(k)), k in rooms

    def reply(self, body, kind="text/html; charset=utf-8", status=200):
        data = body.encode("utf-8")
        self.send_response(status)
        self.send_header("Content-Type", kind)
        self.send_header("Content-Length", str(len(data)))
        self.send_header("Referrer-Policy", "no-referrer")
        self.end_headers()
        self.wfile.write(data)

    def do_GET(self):
        path, room, teacher = self.find()
        if path == "/" and "k=" not in self.path:
            return self.reply(HOME)
        if not room:
            return self.reply("This classroom link has expired. Create a new one.", status=403)
        if path == "/":
            html = wp.HTML
            if teacher:
                html = html.replace("</body>", SHARE % room["view"])
            return self.reply(html)
        if path == "/pages":
            with wp.lock:
                body = json.dumps({"page": room["current"], "pages": room["pages"],
                                   "paper": room["paper"]})
            return self.reply(body, "application/json")
        if path != "/events":
            return self.send_error(404)

        q = queue.Queue()
        with wp.lock:
            if len(room["clients"]) >= MAX_LISTENERS:
                return self.send_error(503, "Classroom is full")
            q.put(use(room, lambda: json.dumps(wp.snapshot())))
            room["clients"].append(q)
        try:
            self.send_response(200)
            self.send_header("Content-Type", "text/event-stream")
            self.send_header("Cache-Control", "no-cache")
            self.send_header("X-Accel-Buffering", "no")
            self.end_headers()
            while True:
                try:
                    msg = "data: " + q.get(timeout=15) + "\n\n"
                except queue.Empty:
                    msg = ": ping\n\n"
                self.wfile.write(msg.encode("utf-8"))
                self.wfile.flush()
        except OSError:
            pass
        finally:
            with wp.lock:
                room["clients"].remove(q)

    def do_POST(self):
        path, room, teacher = self.find()
        if path == "/new":
            with wp.lock:
                key = new_room()
            if not key:
                return self.reply("All classrooms are busy. Try later.", status=503)
            self.send_response(303)
            self.send_header("Location", "/?k=" + key)
            self.end_headers()
            return
        if path != "/op" or not teacher:
            return self.send_error(403)
        try:
            length = int(self.headers.get("Content-Length", 0))
            if not 0 < length <= 4_000_000 or room["bytes"] + length > MAX_ROOM_BYTES:
                raise ValueError
            op = json.loads(self.rfile.read(length))
            with wp.lock:
                use(room, lambda: wp.apply(op))
                # starting fresh frees the upload allowance again
                room["bytes"] = 0 if op.get("type") == "reset" else room["bytes"] + length
        except (ValueError, KeyError, TypeError, AttributeError):
            return self.send_error(400)
        self.send_response(204)
        self.end_headers()


if __name__ == "__main__":
    port = int(os.environ.get("PORT", 8000))
    server = ThreadingHTTPServer(("0.0.0.0", port), Handler)
    server.daemon_threads = True
    print(f"Open http://localhost:{port}")
    server.serve_forever()
