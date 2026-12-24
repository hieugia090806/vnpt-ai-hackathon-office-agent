#!/usr/bin/env python3
"""Helper that the harness uploads to /tmp/brok/brok.py inside the task container.

Two uses:
  * the harness runs `python3 /tmp/brok/brok.py <command> <base64 JSON>` and reads one JSON object back;
  * scripts written by the model may `import brok` for read-only helpers: brok.page, brok.tables, brok.get, brok.read.

Only the standard library is required. openpyxl comes from container/libs; without it spreadsheets are read as CSV and cannot be checked.
"""
import base64
import csv
import hashlib
import html.parser
import importlib.util
import io
import json
import os
import re
import shutil
import subprocess
import sys
import time
import unicodedata
import urllib.error
import urllib.parse
import urllib.request
import zipfile
from pathlib import Path
from xml.etree import ElementTree

HOME = Path("/tmp/brok")
APP = Path("/app")
OUTPUT = APP / "output"
SESSION = APP / ".session"
GUI_TOKEN = APP / ".gui_token"
GUI_URL = "http://gui.local:8000"
IMAGE_EXT = {".png", ".jpg", ".jpeg", ".webp", ".bmp", ".gif", ".tif", ".tiff", ".heic"}
WRITER_EXT = {".doc", ".odt", ".rtf"}
SHEET_EXT = {".xlsx", ".xlsm"}
TEXT_LIMIT = 200_000


def sh(args, timeout=60, **kw):
    return subprocess.run(args, capture_output=True, timeout=timeout, **kw)


def sh_text(args, timeout=60):
    done = sh(args, timeout)
    return done.stdout.decode("utf-8", "replace")


def clip(text, limit, hint=""):
    """Keep the head and the tail; say how much was cut and where the rest is."""
    if len(text) <= limit:
        return text
    head = int(limit * 0.7)
    tail = limit - head
    return f"{text[:head]}\n...[đã cắt {len(text) - limit} ký tự{hint}]...\n{text[-tail:]}"


def unique(folder, name):
    folder = HOME / folder
    folder.mkdir(parents=True, exist_ok=True)
    return folder / f"{int(time.time() * 1000) % 10**9:09d}_{re.sub(r'[^A-Za-z0-9._-]+', '_', name)[-60:]}"


# ---------------------------------------------------------------- documents

def decode(data):
    """Text and the encoding used; legacy Vietnamese encodings cannot be guessed safely, so they are only flagged."""
    if data[:2] in (b"\xff\xfe", b"\xfe\xff"):
        return data.decode("utf-16", "replace"), "utf-16"
    try:
        return data.decode("utf-8-sig"), "utf-8"
    except UnicodeDecodeError:
        return data.decode("latin-1"), "KHÔNG phải utf-8 (đang hiện tạm theo latin-1, có thể là bảng mã tiếng Việt cũ)"


def pdf_pages(path):
    found = re.search(r"^Pages:\s+(\d+)", sh_text(["pdfinfo", str(path)]), re.M)
    return int(found.group(1)) if found else 0


def pdf_images(path):
    pages = set()
    for line in sh_text(["pdfimages", "-list", str(path)]).splitlines()[2:]:
        cells = line.split()
        if len(cells) > 4 and cells[0].isdigit() and cells[2] == "image" and int(cells[3]) > 40 and int(cells[4]) > 40:
            pages.add(int(cells[0]))
    return sorted(pages)


def page_range(spec, total):
    first, last = 1, total
    if spec:
        numbers = [int(n) for n in re.findall(r"\d+", str(spec))]
        if numbers:
            first, last = numbers[0], numbers[-1]
    return max(1, first), min(total, max(first, last))


def read_pdf(path, pages=None):
    total = pdf_pages(path)
    if not total:
        return "Không mở được PDF (hỏng hoặc có mật khẩu). Có mật khẩu trong tài liệu thì dùng pdftotext -upw."
    first, last = page_range(pages, total)
    out = [f"[PDF {total} trang, đang đọc trang {first}-{last}]"]
    for n in range(first, last + 1):
        text = sh_text(["pdftotext", "-layout", "-f", str(n), "-l", str(n), str(path), "-"]).replace("\f", "").strip()
        out.append(f"--- trang {n} ---\n{re.sub(r' {4,}', '   ', text) or '(không có lớp chữ)'}")
    seen = [n for n in pdf_images(path) if first <= n <= last]
    if seen:
        out.append(f"[LƯU Ý: trang {seen} có hình ảnh mà lớp chữ không chứa; xem bằng view_image với \"{path}#<số trang>\"]")
    return "\n".join(out)


def cell_text(cell):
    value = cell.value
    if value is None:
        return ""
    if hasattr(value, "isoformat"):
        text = value.isoformat().replace("T00:00:00", "")
    else:
        text = repr(value) if isinstance(value, str) and (value != value.strip() or "\n" in value) else str(value)
        if isinstance(value, str) and re.fullmatch(r"[\d.,\s/-]+", value):
            text = f'"{value}"'
    if cell.font is not None and cell.font.strike:
        text = f"~~{text}~~"
    if cell.comment:
        text += f" [ghi chú ô: {cell.comment.text}]"
    return text


def read_xlsx(path, sheet=None, rows=None, max_rows=120):
    try:
        import openpyxl
    except ImportError:
        return read_xlsx_soffice(path)
    book = openpyxl.load_workbook(path)
    values = openpyxl.load_workbook(path, data_only=True)
    out = [f"[Excel, các sheet: {', '.join(f'{s.title!r} ({s.dimensions}, {s.sheet_state})' for s in book.worksheets)}]"]
    for ws in book.worksheets:
        if sheet and ws.title != sheet:
            continue
        first, last = page_range(rows, ws.max_row or 1)
        shown = min(last, first + max_rows - 1)
        out.append(f"=== sheet {ws.title!r} dòng {first}-{shown}/{ws.max_row} ===")
        merged = [str(r) for r in ws.merged_cells.ranges]
        if merged:
            out.append(f"[ô gộp: {', '.join(merged[:30])}]")
        hidden = [k for k, d in ws.column_dimensions.items() if d.hidden] + [str(k) for k, d in ws.row_dimensions.items() if d.hidden]
        if hidden:
            out.append(f"[cột/dòng ẩn: {', '.join(hidden[:30])}]")
        for row in ws.iter_rows(min_row=first, max_row=shown):
            cells = []
            for cell in row:
                text = cell_text(cell)
                if not text:
                    continue
                if isinstance(cell.value, str) and cell.value.startswith("="):
                    text += f" -> {values[ws.title][cell.coordinate].value}"
                cells.append(f"{cell.column_letter}={text}")
            if cells:
                out.append(f"{row[0].row}| " + " | ".join(cells))
        if shown < last:
            out.append(f"[còn {last - shown} dòng; đọc tiếp bằng rows=\"{shown + 1}-{last}\" hoặc xử lý bằng run_python]")
    return "\n".join(out)


def read_xlsx_soffice(path):
    folder = unique("csv", Path(path).stem)
    folder.mkdir(parents=True, exist_ok=True)
    option = "csv:Text - txt - csv (StarCalc):44,34,76,1,,0,false,true,false,false,false,-1"
    sh(["soffice", "--headless", f"-env:UserInstallation=file://{HOME}/lo", "--convert-to", option, "--outdir", str(folder), str(path)], 90)
    out = ["[openpyxl chưa có; nội dung từng sheet do LibreOffice xuất ra CSV]"]
    for item in sorted(folder.glob("*.csv")):
        out.append(f"=== {item} ===\n" + item.read_text("utf-8", "replace"))
    return "\n".join(out)


W = "{http://schemas.openxmlformats.org/wordprocessingml/2006/main}"


def docx_paragraph(node):
    parts = []
    for run in node.iter(f"{W}r"):
        text = "".join(t.text or ("\t" if t.tag == f"{W}tab" else "") for t in run if t.tag in (f"{W}t", f"{W}tab", f"{W}delText"))
        style = run.find(f"{W}rPr")
        strike = style is not None and any(
            style.find(f"{W}{n}") is not None and style.find(f"{W}{n}").get(f"{W}val", "1") not in ("0", "false") for n in ("strike", "dstrike"))
        if text:
            parts.append(f"~~{text}~~" if strike else text)
    return "".join(parts)


def read_docx(path):
    with zipfile.ZipFile(path) as z:
        names = z.namelist()
        out = []
        for name in sorted(n for n in names if re.fullmatch(r"word/(document|header\d*|footer\d*|comments|footnotes)\.xml", n)):
            body = ElementTree.fromstring(z.read(name))
            if name != "word/document.xml":
                text = " ".join(filter(None, (docx_paragraph(p) for p in body.iter(f"{W}p"))))
                if text.strip():
                    out.append(f"[{name}] {text}")
                continue
            inside = {p for t in body.iter(f"{W}tbl") for p in t.iter(f"{W}p")}
            for node in body.iter():
                if node.tag == f"{W}p" and node not in inside:
                    out.append(docx_paragraph(node))
                elif node.tag == f"{W}tr":
                    out.append(" | ".join(" ".join(docx_paragraph(p) for p in c.iter(f"{W}p")) for c in node.findall(f"{W}tc")))
        media = [n for n in names if n.startswith("word/media/")]
        if media:
            out.append(f"[LƯU Ý: tệp có {len(media)} ảnh nhúng: {media[:8]}; giải nén bằng unzip rồi xem bằng view_image]")
    return "\n".join(line for line in out if line.strip())


def read_writer(path):
    """Old Word, OpenDocument and RTF through LibreOffice to docx, which keeps struck text visible."""
    folder = unique("office", path.stem)
    folder.mkdir(parents=True, exist_ok=True)
    sh(["soffice", "--headless", f"-env:UserInstallation=file://{HOME}/lo", "--convert-to", "docx", "--outdir", str(folder), str(path)], 80)
    made = folder / f"{path.stem}.docx"
    return f"[đã chuyển sang {made}]\n{read_docx(made)}" if made.exists() else "LibreOffice không mở được tệp này."


def read_pptx(path):
    """Text of each slide; the LibreOffice in the container has no slide module."""
    ns, out = "{http://schemas.openxmlformats.org/drawingml/2006/main}", []
    with zipfile.ZipFile(path) as z:
        slides = [n for n in z.namelist() if re.fullmatch(r"ppt/(slides|notesSlides)/\w+?\d+\.xml", n)]
        for name in sorted(slides, key=lambda n: (int(re.findall(r"\d+", n)[-1]), "notes" in n)):
            lines = ["".join(t.text or "" for t in p.iter(f"{ns}t")) for p in ElementTree.fromstring(z.read(name)).iter(f"{ns}p")]
            out.append(f"--- {name} ---\n" + "\n".join(line for line in lines if line.strip()))
        media = [n for n in z.namelist() if n.startswith("ppt/media/")]
    if media:
        out.append(f"[LƯU Ý: tệp có {len(media)} ảnh nhúng: {media[:8]}; giải nén bằng unzip rồi xem bằng view_image]")
    return "\n".join(out)


def read_any(path, pages=None, sheet=None, rows=None):
    path = Path(path)
    if not path.exists():
        return f"Không có tệp {path}"
    if path.is_dir():
        return "\n".join(tree(path))
    ext = path.suffix.lower()
    if ext == ".pdf":
        return read_pdf(path, pages)
    if ext in SHEET_EXT:
        return read_xlsx(path, sheet, rows)
    if ext == ".docx":
        return read_docx(path)
    if ext in WRITER_EXT:
        return read_writer(path)
    if ext == ".pptx":
        return read_pptx(path)
    if ext in IMAGE_EXT:
        return f"[Ảnh {image_note(path)}; xem bằng view_image hoặc read_images]"
    if ext in (".xls", ".ods"):
        return read_xlsx_soffice(path)
    if ext == ".gz" and not path.name.endswith(".tar.gz"):
        import gzip
        with gzip.open(path) as f:
            data = f.read(TEXT_LIMIT)
    elif ext in (".zip", ".tar", ".tgz", ".gz"):
        command = ["unzip", "-l", str(path)] if ext == ".zip" else ["tar", "-tvf", str(path)]
        done = sh(command)
        return (done.stdout + done.stderr).decode("utf-8", "replace")
    else:
        with path.open("rb") as f:
            data = f.read(TEXT_LIMIT)
    if b"\0" in data[:2000] and data[:2] not in (b"\xff\xfe", b"\xfe\xff"):
        return f"[Tệp nhị phân, {path.stat().st_size} byte] {sh_text(['file', '-b', str(path)]) if shutil.which('file') else ''}"
    text, encoding = decode(data)
    if rows:
        lines = text.splitlines()
        first, last = page_range(rows, len(lines))
        text = "\n".join(f"{n}: {lines[n - 1]}" for n in range(first, last + 1))
    return text if encoding == "utf-8" else f"[mã hóa: {encoding}]\n{text}"


def read(path, **kw):
    """For scripts of the model: the whole text of any supported document."""
    return read_any(path, **kw)


def cmd_read(a):
    limit = int(a.get("max_chars") or 9000)
    out = []
    paths = a["paths"]
    for path in paths:
        try:
            text = read_any(path, a.get("pages"), a.get("sheet"), a.get("rows"))
        except Exception as e:
            text = f"Lỗi khi đọc: {type(e).__name__}: {e}"
        if len(text) > limit // len(paths):
            full = unique("txt", Path(path).name + ".txt")
            full.write_text(text, "utf-8")
            text = clip(text, limit // len(paths), f"; toàn văn ở {full}")
        out.append(f"## {path}\n{text}")
    return {"ok": True, "text": "\n\n".join(out)}


# ---------------------------------------------------------------- web

class Compact(html.parser.HTMLParser):
    """HTML to short text that keeps what an agent needs: tables, links, struck text, form fields."""

    def __init__(self):
        super().__init__()
        self.out, self.skip, self.forms = [], 0, []
        self.form = self.select = self.cell_open = self.href = None
        self.tables, self.table, self.row = [], None, None

    def put(self, text):
        self.out.append(text)
        if self.row is not None and self.cell_open is not None:
            self.cell_open.append(text)

    def field(self, name, note):
        if self.form is not None and name:
            self.form["fields"].append(f"{name}{note}")

    def handle_starttag(self, tag, attrs):
        a = {k: v or "" for k, v in attrs}
        if tag in ("style", "script"):
            self.skip += 1
        elif tag in ("h1", "h2", "h3", "h4"):
            self.put("\n# ")
        elif tag in ("p", "div", "li", "br", "blockquote", "pre", "section", "dt", "dl"):
            self.put("\n")
        elif tag == "table":
            self.table = []
            self.put("\n")
        elif tag == "tr":
            self.row = []
            self.put("\n")
        elif tag in ("td", "th"):
            self.cell_open = []
        elif tag == "a":
            self.href = a.get("href")
            self.put("[")
        elif tag in ("del", "s", "strike"):
            self.put("~~")
        elif tag == "img":
            self.put(f"[ảnh {a.get('src', '')} {a.get('alt', '')}]")
        elif tag == "form":
            self.form = {"method": a.get("method", "get").upper(), "action": a.get("action", ""), "fields": [], "buttons": []}
            self.forms.append(self.form)
            self.put("\n<form>")
        elif tag == "input":
            kind = a.get("type", "text")
            if kind in ("checkbox", "radio"):
                self.field(a.get("name"), f"={a.get('value', 'on')} ({kind}{', đang chọn' if 'checked' in a else ''})")
            elif kind == "submit":
                self.field(a.get("name"), f"={a.get('value', '')} (nút)")
            else:
                self.field(a.get("name"), f"={a.get('value', '')!r} ({kind})")
        elif tag == "textarea":
            self.field(a.get("name"), " (textarea)")
        elif tag == "select":
            self.select = {"name": a.get("name"), "options": []}
        elif tag == "option" and self.select is not None:
            self.select["options"].append([a.get("value"), "", "selected" in a])
        elif tag == "button" and a.get("name"):
            self.field(a["name"], f"={a.get('value', '')} (nút)")

    def handle_endtag(self, tag):
        if tag in ("style", "script"):
            self.skip = max(0, self.skip - 1)
        elif tag in ("td", "th") and self.row is not None and self.cell_open is not None:
            self.row.append(" ".join("".join(self.cell_open).split()))
            self.cell_open = None
            self.out.append(" | ")
        elif tag == "tr" and self.row is not None:
            if self.table is not None:
                self.table.append(self.row)
            self.row = None
        elif tag == "table" and self.table is not None:
            self.tables.append(self.table)
            self.table = None
            self.put("\n")
        elif tag == "a":
            self.put(f"]({self.href})" if self.href else "]")
            self.href = None
        elif tag in ("del", "s", "strike"):
            self.put("~~")
        elif tag == "select" and self.select is not None:
            options = [f"{v if v is not None else t.strip()}{'' if v in (None, t.strip()) else ':' + t.strip()}{'*' if s else ''}"
                       for v, t, s in self.select["options"]]
            self.field(self.select["name"], f" (chọn: {' / '.join(options)})")
            self.select = None
        elif tag == "form" and self.form is not None:
            self.put(f"\n<FORM {self.form['method']} {self.form['action']} | {'; '.join(self.form['fields']) or 'không có trường'}>\n")
            self.form = None

    def handle_data(self, data):
        if self.skip:
            return
        if self.select is not None:
            if self.select["options"]:
                self.select["options"][-1][1] += data
            return
        self.put(data)

    def text(self):
        text = re.sub(r"[ \t]+", " ", "".join(self.out))
        text = re.sub(r" ?\| ?\n", "\n", text).replace("<form>", "")
        return re.sub(r"\n\s*\n+", "\n", text).strip()


def compact(source):
    parser = Compact()
    parser.feed(source)
    parser.close()
    return parser


def absolute(url):
    if re.match(r"https?://", url):
        base = url
    else:
        origin = HOME / "origin"
        if not origin.exists():
            raise ValueError("url phải đầy đủ, ví dụ http://shop.local:8080/admin")
        base = urllib.parse.urljoin(origin.read_text(), url)
    parts = urllib.parse.urlsplit(base)
    return urllib.parse.urlunsplit(parts._replace(path=urllib.parse.quote(parts.path, safe="/%:@+,;=~()!$&'*"),
                                                  query=urllib.parse.quote(parts.query, safe="=&%/:@+,;~()!$'*?")))


def fetch(url, method="GET", data=None, as_json=None, timeout=25):
    """(status, final url, content type, body). HTTP errors are answers, not exceptions."""
    body, headers = None, {}
    if SESSION.exists():
        headers["Cookie"] = SESSION.read_text().strip()
    if as_json is not None:
        body, headers["Content-Type"] = json.dumps(as_json, ensure_ascii=False).encode(), "application/json"
    elif method != "GET":
        body = urllib.parse.urlencode(data or {}, doseq=True).encode()
        headers["Content-Type"] = "application/x-www-form-urlencoded"
    elif data:
        url += ("&" if "?" in url else "?") + urllib.parse.urlencode(data, doseq=True)
    request = urllib.request.Request(absolute(url), data=body, headers=headers, method=method)
    try:
        with urllib.request.urlopen(request, timeout=timeout) as r:
            return r.status, r.url, r.headers.get("Content-Type", ""), r.read()
    except urllib.error.HTTPError as e:
        return e.code, e.url, e.headers.get("Content-Type", ""), e.read()


def get(url):
    """For scripts of the model: raw text of a page (GET only)."""
    status, _, _, body = fetch(url)
    if status >= 400:
        raise RuntimeError(f"HTTP {status} {url}")
    return body.decode("utf-8", "replace")


def page(url):
    """For scripts of the model: a page as compact text."""
    return compact(get(url)).text()


def tables(url):
    """For scripts of the model: every table of a page, as lists of rows of cell texts (links look like [text](href))."""
    return compact(get(url)).tables


def cmd_http(a):
    limit = int(a.get("max_chars") or 7000)
    requests = a["requests"]
    share = max(700, limit // max(1, len(requests)))
    out, results = [], []
    for r in requests:
        method = r.get("method", "GET").upper()
        try:
            status, final, kind, body = fetch(r["url"], method, r.get("data"), r.get("json"))
        except Exception as e:
            unsure = " KHÔNG RÕ thao tác ghi đã thành công chưa: đọc lại trạng thái trước khi gửi lại." if method != "GET" else ""
            out.append(f"## {method} {r['url']} -> LỖI {type(e).__name__}: {e}.{unsure}")
            results.append({"status": 0})
            continue
        results.append({"status": status})
        if "html" in kind or "json" in kind or kind.startswith("text/plain"):
            raw = body.decode("utf-8", "replace")
            text = compact(raw).text() if "html" in kind else raw
            if a.get("grep"):
                lines = [line for line in text.splitlines() if re.search(a["grep"], line, re.I)]
                text = f"[{len(lines)} dòng khớp {a['grep']!r}]\n" + "\n".join(lines)
        else:
            name = Path(urllib.parse.unquote(urllib.parse.urlsplit(final).path)).name or "tep"
            saved = HOME / "dl" / name
            saved.parent.mkdir(parents=True, exist_ok=True)
            saved.write_bytes(body)
            text = f"[đã lưu tệp đính kèm vào {saved}, {len(body)} byte, {kind}]\n{read_any(saved)}"
        cap = share if method == "GET" else min(share, 1500)
        if len(text) > cap:
            full = unique("web", "trang.txt")
            full.write_text(text, "utf-8")
            text = clip(text, cap, f"; toàn văn ở {full}, lọc bằng grep")
        where = "" if final.rstrip("/") == absolute(r["url"]).rstrip("/") else f" (chuyển tới {final})"
        out.append(f"## {method} {r['url']} -> {status}{where}\n{text}")
    return {"ok": all(r["status"] and r["status"] < 400 for r in results), "text": "\n\n".join(out), "results": results}


# ---------------------------------------------------------------- images

def image_size(path):
    done = sh(["identify", "-format", "%wx%h\n", f"{path}[0]"])
    return done.stdout.decode().split("\n")[0] or "không đọc được"


def image_note(path):
    frames = len(sh_text(["identify", "-format", "x\n", str(path)]).split()) if Path(path).suffix.lower() in (".tif", ".tiff") else 1
    return image_size(path) + (f", {frames} trang, trang n viết {path}#n" if frames > 1 else "")


def cmd_image(a):
    """Render, turn upright, crop (0-1000 scale) and resize each image; the harness downloads the results."""
    images, notes = [], []
    side = int(a.get("max_side") or 1600)
    for spec in a["paths"]:
        source, number = str(spec), ""
        if not Path(source).exists():
            source, _, number = source.rpartition("#") if "#" in source else (source, "", "")
        if not Path(source).exists():
            notes.append(f"{spec}: không có tệp")
            continue
        try:
            n = max(1, int(re.sub(r"\D", "", number) or 1))
            if source.lower().endswith(".pdf"):
                stem = unique("img", "trang")
                sh(["pdftoppm", "-r", "300" if a.get("crop") else "150", "-f", str(n), "-l", str(n), "-png", "-singlefile", source, str(stem)])
                source, n = f"{stem}.png", 1
            upright = unique("img", "goc.png")
            turn = ["-rotate", str(int(a["rotate"]))] if a.get("rotate") else []
            sh(["convert", f"{source}[{n - 1}]", "-auto-orient", *turn, "+repage", str(upright)])
            width, height = (int(v) for v in image_size(upright).split("x"))
            args = ["convert", str(upright)]
            if a.get("crop"):
                x1, y1, x2, y2 = (min(1000, max(0, float(v))) for v in a["crop"])
                w, h = max(8, int((x2 - x1) / 1000 * width)), max(8, int((y2 - y1) / 1000 * height))
                args += ["-crop", f"{w}x{h}+{int(x1 / 1000 * width)}+{int(y1 / 1000 * height)}", "+repage"]
                if max(w, h) < side:
                    args += ["-resize", f"{min(300, int(side / max(w, h) * 100))}%"]
            args += ["-resize", f"{side}x{side}>", "-background", "white", "-flatten", "-quality", "90"]
            target = unique("img", "xem.jpg")
            sh([*args, str(target)])
            images.append(str(target))
            notes.append(f"{spec}: ảnh gốc {width}x{height}")
            upright.unlink(missing_ok=True)
        except Exception as e:
            notes.append(f"{spec}: không xử lý được ảnh ({type(e).__name__}: {e})")
    return {"ok": bool(images), "text": "\n".join(notes), "images": images}


# ---------------------------------------------------------------- screen

X_KEYS = {"enter": "Return", "return": "Return", "esc": "Escape", "escape": "Escape", "tab": "Tab", "space": "space",
          "backspace": "BackSpace", "delete": "Delete", "up": "Up", "down": "Down", "left": "Left", "right": "Right", "home": "Home",
          "end": "End", "pageup": "Prior", "pagedown": "Next", "insert": "Insert", "-": "minus", "+": "plus", "=": "equal",
          ".": "period", ",": "comma", "/": "slash"}
ALIASES = {"return": "enter", "escape": "esc", "page_down": "pagedown", "page_up": "pageup", "next": "pagedown", "prior": "pageup",
           "minus": "-", "plus": "+", "equal": "=", "control": "ctrl", "del": "delete"}


class HttpScreen:
    size = (1280, 720)

    def call(self, path, payload=None):
        headers = {"Authorization": f"Bearer {GUI_TOKEN.read_text().strip()}", "Content-Type": "application/json"}
        body = json.dumps(payload, ensure_ascii=False).encode() if payload is not None else None
        try:
            with urllib.request.urlopen(urllib.request.Request(GUI_URL + path, data=body, headers=headers), timeout=25) as r:
                return r.read()
        except urllib.error.HTTPError as e:
            raise ValueError(e.read().decode("utf-8", "replace")[:300])

    def shot(self, target):
        target.write_bytes(self.call("/v1/screenshot"))

    def act(self, action):
        if action["type"] == "triple_click":
            self.call("/v1/action", {**action, "type": "double_click"})
            self.call("/v1/action", {**action, "type": "click"})
            return
        if action["type"] == "goto":
            for step in ({"type": "key", "keys": ["ctrl", "l"]}, {"type": "type", "text": action["url"]}, {"type": "key", "keys": ["enter"]}):
                self.call("/v1/action", step)
            time.sleep(1.2)
            return
        if action["type"] == "scroll":
            left = int(action["dy"])
            while left:
                step = max(-10, min(10, left))
                self.call("/v1/action", {**action, "dy": step})
                left -= step
            return
        self.call("/v1/action", action)


class LocalScreen:
    size = (1280, 800)

    def __init__(self):
        os.environ.setdefault("DISPLAY", ":99")

    def shot(self, target):
        done = sh(["import", "-window", "root", str(target)])
        if done.returncode:
            raise ValueError("không chụp được màn hình: " + done.stderr.decode("utf-8", "replace")[:200])

    def run(self, *args):
        done = sh(["xdotool", *map(str, args)])
        if done.returncode:
            raise ValueError(done.stderr.decode("utf-8", "replace")[:200])

    def act(self, action):
        kind, button = action["type"], {"left": 1, "middle": 2, "right": 3}.get(action.get("button", "left"), 1)
        if kind in ("click", "double_click", "triple_click"):
            times = {"click": 1, "double_click": 2, "triple_click": 3}[kind]
            self.run("mousemove", action["x"], action["y"], "click", "--repeat", times, "--delay", 80, button)
        elif kind == "drag":
            self.run("mousemove", action["x"], action["y"], "mousedown", button)
            time.sleep(0.1)
            self.run("mousemove", action["to_x"], action["to_y"], "mouseup", button)
        elif kind == "type":
            self.run("type", "--clearmodifiers", "--delay", 25, "--", action["text"])
        elif kind == "key":
            self.run("key", "--clearmodifiers", "+".join(X_KEYS.get(k, k.upper() if re.fullmatch(r"f\d+", k) else k) for k in action["keys"]))
        elif kind == "scroll":
            dy = int(action["dy"])
            self.run("mousemove", action["x"], action["y"], "click", "--repeat", min(50, abs(dy)), "--delay", 30, 5 if dy > 0 else 4)
        elif kind == "wait":
            time.sleep(min(10, float(action["seconds"])))
        elif kind == "goto":
            raise ValueError("goto chỉ dùng được khi màn hình là trình duyệt")
        time.sleep(0.25)


def screen_kind():
    if GUI_TOKEN.exists():
        return "http"
    if os.environ.get("DISPLAY") and sh(["xdotool", "getdisplaygeometry"]).returncode == 0:
        return "x11"
    return None


def expand(action):
    """`fill` empties a one-line field and types; `times` repeats a key. Shift+Home works in Tk and in browsers, Ctrl+A only in browsers."""
    kind = str(action.get("type", "")).lower()
    if kind == "fill":
        point = {k: action[k] for k in ("x", "y") if k in action}
        return [*([{"type": "click", **point}] if point else []), {"type": "key", "keys": ["end"]}, {"type": "key", "keys": ["shift", "home"]},
                {"type": "key", "keys": ["backspace"]}, {"type": "type", "text": action.get("text", "")}]
    if kind == "key" and int(action.get("times") or 1) > 1:
        return [{**action, "times": 1}] * min(40, int(action["times"]))
    return [action]


def mark(target, points):
    """Red rings where the last clicks landed, so that the model can see a miss."""
    rings = [x for px, py in points for x in ("-draw", f"circle {px},{py} {px + 7},{py}")]
    if rings:
        sh(["convert", str(target), "-fill", "none", "-stroke", "red", "-strokewidth", "2", *rings, str(target)])


def enlarge(target):
    """Twice the size: measured on 24/12/2026, V Pro points within 2 pixels on this and up to 24 pixels off on the original.
    JPEG keeps the request small."""
    bigger = str(target) + ".jpg"
    return bigger if sh(["convert", str(target), "-resize", "200%", "-quality", "88", bigger]).returncode == 0 else str(target)


def normalise(action, size, scale):
    """Accept small variations in what models write; coordinates may be on a 0-1000 scale."""
    a = dict(action)
    kind = str(a.pop("type", a.pop("action", ""))).lower()
    kind = {"left_click": "click", "press": "key", "hotkey": "key", "input": "type", "navigate": "goto", "sleep": "wait"}.get(kind, kind)
    if kind not in ("click", "double_click", "drag", "type", "key", "scroll", "wait", "goto", "screenshot", "triple_click"):
        raise ValueError(f"loại thao tác không hợp lệ: {kind!r}")
    for x, y in (("x", "y"), ("to_x", "to_y")):
        if x in a or y in a:
            a[x], a[y] = float(a[x]), float(a[y])
            if scale == "permille":
                a[x], a[y] = a[x] / 1000 * size[0], a[y] / 1000 * size[1]
            a[x], a[y] = max(0, min(size[0] - 1, round(a[x]))), max(0, min(size[1] - 1, round(a[y])))
    if kind == "key":
        keys = a.get("keys", a.get("key", a.get("text", "")))
        keys = re.split(r"\s*\+\s*(?=.)", keys) if isinstance(keys, str) else keys
        a = {"keys": [ALIASES.get(str(k).lower(), str(k).lower()) for k in keys]}
    if kind == "type":
        a = {"text": unicodedata.normalize("NFC", str(a.get("text", "")))}
    if kind == "wait":
        a = {"seconds": max(0.1, min(10, float(a.get("seconds", 1))))}
    if kind == "scroll":
        a = {"x": a.get("x", size[0] // 2), "y": a.get("y", size[1] // 2), "dy": int(a.get("dy", 5)) or 5}
    allowed = {"click": ("x", "y", "button"), "double_click": ("x", "y", "button"), "triple_click": ("x", "y", "button"), "drag": ("x", "y", "to_x", "to_y", "button")}
    if kind in allowed:
        a = {k: v for k, v in a.items() if k in allowed[kind]}
    return {"type": kind, **a}


def cmd_gui(a):
    kind = screen_kind()
    if not kind:
        return {"ok": False, "text": "Bài này không có màn hình."}
    screen = HttpScreen() if kind == "http" else LocalScreen()
    shots, notes, ok, points = [], [], True, []

    def capture():
        target = unique("img", "man_hinh.png")
        screen.shot(target)
        mark(target, points)
        points.clear()
        shots.append(str(target))
        return target

    last = None
    for n, raw in enumerate(a.get("actions") or [], 1):
        try:
            steps = [normalise(step, screen.size, a.get("scale")) for step in expand(raw)]
            last = steps[-1]["type"]
            if last == "screenshot":
                time.sleep(0.5)
                if len(shots) < 4:
                    capture()
                else:
                    notes.append("quá 4 ảnh trong một lần gọi, bỏ bớt ảnh")
            else:
                for step in steps:
                    screen.act(step)
                    if "click" in step["type"]:
                        points.append((step["x"], step["y"]))
        except Exception as e:
            ok, last = False, None
            notes.append(f"thao tác {n} {json.dumps(raw, ensure_ascii=False)} lỗi: {e}. Các thao tác sau nó CHƯA chạy.")
            break
    if last != "screenshot":
        time.sleep(0.6)
        capture()
    screens = list(shots)
    if a.get("zoom") and shots:
        x1, y1, x2, y2 = (max(0.0, float(v)) for v in a["zoom"])
        if a.get("scale") == "permille":
            x1, x2, y1, y2 = x1 / 1000 * screen.size[0], x2 / 1000 * screen.size[0], y1 / 1000 * screen.size[1], y2 / 1000 * screen.size[1]
        w, h = max(20, int(x2 - x1)), max(20, int(y2 - y1))
        target = unique("img", "phong_to.png")
        sh(["convert", shots[-1], "-crop", f"{w}x{h}+{int(x1)}+{int(y1)}", "+repage", "-resize", f"{min(300, int(1400 / max(w, h) * 100))}%", str(target)])
        shots.append(str(target))
        notes.append("Ảnh cuối là vùng phóng to, chỉ để đọc; KHÔNG lấy tọa độ bấm từ ảnh này.")
    if screens:     # only the newest is used for pointing; the others are only read, and big pictures slow the model down
        shots[len(screens) - 1] = enlarge(screens[-1])
    return {"ok": ok, "text": "\n".join(notes) or "Đã chạy các thao tác.", "images": shots}


# ---------------------------------------------------------------- first look and final check

def tree(root, limit=150):
    lines, count = [], 0
    for folder, folders, files in os.walk(root):
        folders.sort()
        folders[:] = [f for f in folders if Path(folder, f) != OUTPUT]
        for name in sorted(files):
            count += 1
            if count <= limit:
                path = Path(folder, name)
                lines.append(f"{path} ({path.stat().st_size} B)")
    if count > limit:
        lines.append(f"... còn {count - limit} tệp nữa")
    return lines


def snapshot():
    sums = {}
    for folder, folders, files in os.walk(APP):
        folders[:] = [f for f in folders if Path(folder, f) != OUTPUT]
        for name in files:
            path = Path(folder, name)
            digest = hashlib.sha256()
            try:
                with path.open("rb") as f:
                    for chunk in iter(lambda: f.read(1 << 20), b""):
                        digest.update(chunk)
                sums[str(path)] = digest.hexdigest()
            except OSError:
                pass
    return sums


def cmd_look(a):
    HOME.mkdir(parents=True, exist_ok=True)
    OUTPUT.mkdir(parents=True, exist_ok=True)
    (HOME / "work").mkdir(exist_ok=True)
    (HOME / "goc.json").write_text(json.dumps(snapshot()))
    size = sum(p.stat().st_size for p in APP.rglob("*") if p.is_file())
    if size < 200_000_000:
        sh(["cp", "-a", str(APP), str(HOME / "goc")], 60)
    instruction = a["instruction"]
    screen = screen_kind()
    kind = "screen" if screen else "web" if SESSION.exists() else "files"
    out = [python_libraries(), "### Tệp trong /app (trừ /app/output)", *tree(APP)]
    budget = int(a.get("max_chars") or 14000)
    files = [p for p in sorted(APP.rglob("*")) if p.is_file() and OUTPUT not in p.parents and not p.name.startswith(".")]
    # Rules and short notes first: they decide how everything else is read.
    order = {".pdf": 0, ".txt": 1, ".md": 1, ".docx": 2, ".xlsx": 3, ".csv": 4, ".json": 4}
    files.sort(key=lambda p: (p.parent != APP / "files", order.get(p.suffix.lower(), 5), str(p)))
    many = len(files) > 25
    for path in files:
        if budget < 400:
            out.append("[hết chỗ xem trước; tự đọc các tệp còn lại]")
            break
        if path.suffix.lower() in IMAGE_EXT or (many and path.parent != APP / "files"):
            continue
        try:
            text = read_xlsx(path, max_rows=15) if path.suffix.lower() in SHEET_EXT else read_any(path)
        except Exception as e:
            text = f"không đọc được: {type(e).__name__}: {e}"
        cap = min(budget, 7000 if path.suffix.lower() in (".pdf", ".txt", ".md", ".docx") else 2200)
        text = clip(text, cap)
        budget -= len(text)
        out.append(f"\n### {path}\n{text}")
    if kind == "web":
        for url in list(dict.fromkeys(re.findall(r"https?://[\w.-]+(?::\d+)?[^\s`\"')<>,]*", instruction)))[:3]:
            url = url.rstrip(".")
            if "gui.local" in url:
                continue
            origin = HOME / "origin"
            if not origin.exists():
                origin.write_text(url)
            try:
                status, _, _, body = fetch(url)
                out.append(f"\n### Trang {url} -> {status}\n{clip(compact(body.decode('utf-8', 'replace')).text(), 2500)}")
            except Exception as e:
                out.append(f"\n### Trang {url} -> lỗi {e}")
    result = {"ok": True, "text": "\n".join(out), "kind": kind, "screen": screen, "images": []}
    if screen:
        result["size"] = list((HttpScreen if screen == "http" else LocalScreen).size)
        try:
            result["images"] = cmd_gui({})["images"]
        except Exception as e:
            result["text"] += f"\n[chưa chụp được màn hình: {e}]"
    return result


CHANGED_SHEETS = "danh sách sheet khác tệp gốc"


def python_libraries():
    """Told to the model at the start, so that it does not spend steps on imports and installs that cannot work."""
    names = ("openpyxl", "pandas", "docx", "pdfplumber", "PIL", "lxml")
    there = [n for n in names if importlib.util.find_spec(n)]
    text = f"### Thư viện Python có sẵn: {', '.join(there) or 'chỉ thư viện chuẩn'}."
    missing = [n for n in names if n not in there]
    return text + (f" KHÔNG có và không cài được: {', '.join(missing)}; đừng thử pip." if missing else "")


def diff_xlsx(new, old):
    import openpyxl
    a, b = openpyxl.load_workbook(old), openpyxl.load_workbook(new)
    notes = []
    if a.sheetnames != b.sheetnames:
        notes.append(f"{CHANGED_SHEETS}: {a.sheetnames} -> {b.sheetnames}")
    changes = []
    for ws in b.worksheets:
        if ws.title not in a.sheetnames:
            continue
        before = {c.coordinate: c.value for row in a[ws.title].iter_rows() for c in row if c.value is not None}
        after = {c.coordinate: c.value for row in ws.iter_rows() for c in row if c.value is not None}
        for key in sorted(before.keys() | after.keys(), key=lambda k: (int(re.sub(r"\D", "", k)), len(k), k)):
            if before.get(key) != after.get(key):
                changes.append(f"{ws.title}!{key}: {before.get(key)!r} -> {after.get(key)!r}")
    notes.append(f"so với tệp gốc có {len(changes)} ô khác: " + "; ".join(changes[:80]) + (" ..." if len(changes) > 80 else ""))
    return notes


def formula_errors(path):
    import openpyxl
    formulas = [c for ws in openpyxl.load_workbook(path).worksheets for row in ws.iter_rows() for c in row
                if isinstance(c.value, str) and c.value.startswith("=")]
    if not formulas:
        return [], []
    folder = HOME / "recalc"
    folder.mkdir(exist_ok=True)
    sh(["soffice", "--headless", f"-env:UserInstallation=file://{HOME}/lo", "--convert-to", "xlsx", "--outdir", str(folder), str(path)], 60)
    done = openpyxl.load_workbook(folder / Path(path).name, data_only=True)
    values = [(c, done[c.parent.title][c.coordinate].value) for c in formulas if c.parent.title in done.sheetnames]
    bad = [f"{c.parent.title}!{c.coordinate} = {v}" for c, v in values if isinstance(v, str) and v.startswith("#")]
    return bad, [f"{c.coordinate}={v}" for c, v in values[:40]]


def cmd_check(a):
    problems, notes = [], []
    before, after = json.loads((HOME / "goc.json").read_text()), snapshot()
    changed = [p for p in before if p in after and before[p] != after[p]]
    removed, added = [p for p in before if p not in after], [p for p in after if p not in before]
    for label, items in (("bị sửa", changed), ("bị xóa", removed), ("bị thêm", added)):
        if items:
            problems.append(f"Tệp gốc {label}: {items[:10]}. Nếu đề không yêu cầu, hãy trả về như cũ (bản gốc ở {HOME}/goc/...)"
                            + (" bằng cách xóa tệp thêm." if label == "bị thêm" else " bằng cp -a."))
    for name in a.get("outputs", []):
        path = Path(name)
        if not path.exists():
            problems.append(f"Thiếu {name} mà đề yêu cầu.")
            continue
        if path.is_dir():
            listing = tree_all(path)
            notes.append(f"{name}: {len(listing)} tệp\n" + "\n".join(listing[:60]))
            continue
        if path.stat().st_size == 0:
            problems.append(f"{name} rỗng.")
            continue
        try:
            ext = path.suffix.lower()
            if ext == ".json":
                text = path.read_bytes().decode("utf-8")
                json.loads(text)
                notes.append(f"{name}:\n{clip(text, 4000)}")
            elif ext in SHEET_EXT:
                import openpyxl
                openpyxl.load_workbook(path)
                origin = next((p for p in before if Path(p).name == path.name), None)
                if origin and Path(origin).exists():
                    found = diff_xlsx(path, origin)
                    notes += [f"{name}: {n}" for n in found]
                    problems += [f"{name}: {n}. Nếu đề không yêu cầu đổi sheet thì mở bản gốc bằng openpyxl, sửa đúng ô rồi lưu lại."
                                 for n in found if n.startswith(CHANGED_SHEETS)]
                else:
                    notes.append(f"{name}:\n{clip(read_xlsx(path), 4000)}")
                bad, computed = formula_errors(path)
                if bad:
                    problems.append(f"{name} có công thức lỗi: {bad[:10]}")
                if computed:
                    notes.append(f"{name}: giá trị công thức sau khi LibreOffice tính lại: {'; '.join(computed)}")
            else:
                text = path.read_bytes().decode("utf-8")
                if ext == ".csv":
                    widths = {len(r) for r in csv.reader(io.StringIO(text)) if r}
                    if len(widths) > 1:
                        problems.append(f"{name}: các dòng có số cột khác nhau {sorted(widths)}; giá trị chứa dấu phẩy phải nằm trong ngoặc kép.")
                notes.append(f"{name}:\n{clip(text, 4000)}")
        except ImportError:
            notes.append(f"{name}: chưa kiểm được nội dung vì thiếu openpyxl")
        except Exception as e:
            problems.append(f"{name} không mở được đúng định dạng: {type(e).__name__}: {e}")
    if OUTPUT.exists():
        notes.append("Toàn bộ /app/output: " + ", ".join(tree_all(OUTPUT)[:60]))
    return {"ok": not problems, "problems": problems, "text": "\n".join(notes)}


def tree_all(root):
    return [f"{p.relative_to(root)} ({p.stat().st_size} B)" for p in sorted(Path(root).rglob("*")) if p.is_file()]


COMMANDS = {"look": cmd_look, "read": cmd_read, "http": cmd_http, "image": cmd_image, "gui": cmd_gui, "check": cmd_check}


def main():
    name, raw = sys.argv[1], sys.argv[2]
    data = Path(raw[1:]).read_bytes() if raw.startswith("@") else base64.b64decode(raw)
    try:
        result = COMMANDS[name](json.loads(data))
    except Exception as e:
        result = {"ok": False, "text": f"Lỗi công cụ: {type(e).__name__}: {e}"}
    sys.stdout.write(json.dumps(result, ensure_ascii=False))


if __name__ == "__main__":
    main()
