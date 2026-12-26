"""Local-only, isolated office UI. No answer key or solver in this service."""

import io
import json
from html import escape
from http.server import BaseHTTPRequestHandler, HTTPServer
from pathlib import Path
from urllib.parse import parse_qs

from PIL import Image, ImageDraw, ImageFont

home = Path("/opt/desk")
data = json.loads((home / "app.json").read_text())
visual = data["mode"] == "screen"
state = dict(events=[], seen=[], checked=[], errors=[], page=0, previews=[])


def save():
    tmp = home / "state.tmp"
    tmp.write_text(json.dumps(state))
    tmp.replace(home / "state.json")


def record(key):
    state["previews"].append(sorted(set(state["seen"])))
    state["events"].append(key)


def readback(visible):
    if state["events"] and state["events"][-1] in visible:
        n = len(state["events"])
        if n not in state["checked"]:
            state["checked"].append(n)


def screen(page):
    image = Image.new("RGB", (1280, 720), "#f0f4f8")
    draw = ImageDraw.Draw(image)

    def label(x, y, s, size=24, color="#192f42", bold=False):
        path = "/usr/share/fonts/truetype/dejavu/DejaVuSans" + ("-Bold" if bold else "") + ".ttf"
        draw.text((x, y), str(s), anchor="lm", font=ImageFont.truetype(path, size), fill=color)

    draw.rectangle((0, 0, 1280, 88), "#15314e")
    label(40, 44, data["title"], 28, "white", True)
    label(1070, 44, f"Trang {page + 1} / 2", 22, "white")
    xs = [55, 220, 425, 620, 800, 1050]
    for x, title in zip(xs, ["Mã", *data["labels"], "Trạng thái", "Thao tác"]):
        label(x, 136, title, 22, "#486075", True)
    for i, row in enumerate(data["lines"][page * 4 : page * 4 + 4]):
        y = 215 + 105 * i
        marked = row[0] in state["events"]
        draw.rounded_rectangle((28, y - 47, 1252, y + 47), 10, "white")
        for x, cell in zip(xs, [*row, "Đã chọn" if marked else "Chờ"]):
            label(x, y, cell, 24)
        draw.rounded_rectangle((1020, y - 30, 1220, y + 30), 10, "#527080" if marked else "#086861")
        label(1080, y, "Duyệt", 23, "white", True)
    draw.rounded_rectangle((930, 610, 1220, 680), 10, "#214a76")
    label(976, 645, "Trang trước" if page else "Trang tiếp", 25, "white", True)
    out = io.BytesIO()
    image.save(out, format="PNG")
    return out.getvalue()


def token():
    return f"rev-{len(state['events']) + 1}"


def grid(rows):
    return (
        "<table>"
        + "".join(
            "<tr>" + "".join(f"<{tag}>{escape(str(c))}</{tag}>" for c in line) + "</tr>"
            for n, line in enumerate(rows)
            for tag in ["th" if n == 0 else "td"]
        )
        + "</table>"
    )


def index():
    text = f"<h1>{escape(data['title'])}</h1>"
    text += "".join(f'<p><a href="/source/{n}">{n}</a></p>' for n in data["tables"])
    if data.get("action"):
        text += grid([["ID", "Trạng thái"], *[[k, "Đã chọn" if k in state["events"] else "Chờ"] for k in keys]])
        text += f'<form action="/select" method="post"><input type="hidden" name="revision" value="{token()}"><input name="id"><button>Chọn</button></form>'
    return text


class Handler(BaseHTTPRequestHandler):
    def reply(self, payload, code=200):
        save()
        raw = isinstance(payload, bytes)
        body = payload if raw else payload.encode()
        self.send_response(code)
        self.send_header("Content-Type", "image/png" if raw else "text/html; charset=utf-8")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def do_GET(self):
        if visual and self.path == "/v1/screenshot":
            p = state["page"]
            if p not in state["seen"]:
                state["seen"].append(p)
            readback([row[0] for row in data["lines"][4 * p : 4 * p + 4]])
            return self.reply(screen(p))
        if not visual:
            if self.path == "/desk":
                readback(keys)
                return self.reply(index())
            for name, rows in data["tables"].items():
                if self.path == "/source/" + name:
                    if name not in state["seen"]:
                        state["seen"].append(name)
                    return self.reply(grid(rows))
        self.reply("Không tìm thấy", 404)

    def do_POST(self):
        size = int(self.headers.get("Content-Length", "0"))
        if size > 16384:
            return self.reply("Too large", 413)
        raw = self.rfile.read(size)
        if visual and self.path == "/v1/action":
            action = json.loads(raw)
            if action.get("type") in ("click", "double_click"):
                x, y = action.get("x", 0), action.get("y", 0)
                if 930 <= x <= 1220 and 610 <= y <= 680:
                    state["page"] = 1 - state["page"]
                elif 1020 <= x <= 1220:
                    for i in range(4):
                        if abs(y - 215 - 105 * i) <= 30:
                            key = data["lines"][4 * state["page"] + i][0]
                            record(key)
            return self.reply("{}")
        if not visual and data.get("action") and self.path == "/select":
            args = parse_qs(raw.decode(), keep_blank_values=True)
            if (
                set(args) == {"revision", "id"}
                and args["revision"] == [token()]
                and len(args["id"]) == 1
                and args["id"][0] in keys
            ):
                record(args["id"][0])
                return self.reply("Đã lưu. Đọc lại danh sách ở /desk.")
        state["errors"].append("invalid-write")
        self.reply("Từ chối ghi", 409)

    def log_message(self, *args):
        pass


keys = [] if visual else [row[0] for row in next(iter(data["tables"].values()))[1:]]
if visual:
    for p in range(2):
        (home / f"page{p + 1}.png").write_bytes(screen(p))
save()
http = HTTPServer(("127.0.0.1", 8000), Handler)
(home / "ready").touch()
http.serve_forever()
