"""Loopback-only stateful office app in a network-disabled test container."""

import io
import json
from http.server import BaseHTTPRequestHandler, HTTPServer
from pathlib import Path
from urllib.parse import parse_qs, urlsplit

from PIL import Image, ImageDraw, ImageFont

cfg = json.loads(Path("/opt/data.json").read_text())
events = []


def state():
    Path("/tmp/events.json").write_text(json.dumps(events))


state()


def screen():
    pic = Image.new("RGB", (1000, 600), "white")
    draw = ImageDraw.Draw(pic)
    font = ImageFont.truetype("/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf", 20)
    draw.text((30, 40), cfg["title"], font=font, fill="#172c42")
    draw.text((30, 102), cfg["header"] + "         Số tiền       Trạng thái", font=font, fill="#15304f")
    for i, key in enumerate(cfg["keys"]):
        y = 180 + 120 * i
        draw.text((30, y - 12), key, font=font, fill="black")
        draw.text((270, y - 12), str(cfg["amounts"][i]), font=font, fill="black")
        draw.text((437, y - 12), "Đã xử lý" if key in events else "Chờ", font=font, fill="black")
        draw.rectangle((640, y - 28, 960, y + 28), "#175674")
        draw.text((800, y), cfg["button"], anchor="mm", font=font, fill="white")
    buf = io.BytesIO()
    pic.save(buf, format="PNG")
    return buf.getvalue()


class Handler(BaseHTTPRequestHandler):
    def send(self, body, typ="text/html"):
        if not isinstance(body, (str, bytes)):
            body = json.dumps(body, ensure_ascii=False)
            typ = "application/json"
        self.send_response(200)
        self.send_header("Content-Type", typ + "; charset=utf-8")
        self.end_headers()
        self.wfile.write(body if isinstance(body, bytes) else body.encode())

    def do_GET(self):
        if self.path == "/v1/screenshot":
            return self.send(screen(), "image/png")
        if self.path in cfg.get("pages", {}):
            return self.send(cfg["pages"][self.path])
        records = [
            {cfg["header"]: k, "Trạng thái": "Đã xử lý" if k in events else "Chờ", "Ghi chú": "Đã xử lý"}
            for k in cfg["keys"]
        ]
        wrap = cfg.get("wrap")
        if wrap == "data.items":
            records = {"data": {"items": records}}
        elif wrap:
            records = {wrap: records}
        self.send(records)

    def do_POST(self):
        raw = self.rfile.read(int(self.headers["Content-Length"]))
        if self.path == "/v1/action":
            a = json.loads(raw)
            if a["type"] == "click" and 640 <= a["x"] <= 960:
                for i, key in enumerate(cfg["keys"]):
                    if abs(a["y"] - 180 - i * 120) <= 28:
                        events.append(key)
            state()
            return self.send({})
        f = parse_qs(raw.decode())
        key = f["id"][0]
        if cfg.get("confirm") and "ticket" not in f:
            action = cfg["confirm"]
            return self.send(
                f'<form method="POST" action="/complete"><input type="hidden" name="id" value="{key}"><input type="hidden" name="ticket" value="OK">{action}</form>'
            )
        if cfg.get("confirm") and f.get("choice") != ["accept"]:
            return self.send({"success": False})
        if urlsplit(self.path).path not in ("/post", "/complete"):
            return self.send({"success": False})
        events.append(key)
        state()
        if cfg.get("lost") and len(events) == 1:
            self.close_connection = True
            return
        self.send({"success": True})

    def log_message(self, *args):
        pass


server = HTTPServer(("127.0.0.1", 8000), Handler)
if cfg.get("screen"):
    Path("/tmp/before.png").write_bytes(screen())
Path("/tmp/ready").touch()
server.serve_forever()
