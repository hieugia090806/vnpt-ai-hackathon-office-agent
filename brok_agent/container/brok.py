#!/usr/bin/env python3
"""Helper that the harness uploads to /tmp/brok/brok.py inside the task container.

Two uses:
  * the harness runs `python3 /tmp/brok/brok.py <command> <base64 JSON>` and reads one JSON object back;
  * scripts written by the model may `import brok` for read-only helpers: brok.page, brok.rows, brok.tables, brok.get, brok.read.

Only the standard library is required. openpyxl comes from container/libs; without it spreadsheets are read as CSV and cannot be checked.
"""
import base64
import csv
import hashlib
import html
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
import tempfile
from decimal import Decimal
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
    """A new file name; the process number keeps helpers that run at the same time apart."""
    folder = HOME / folder
    folder.mkdir(parents=True, exist_ok=True)
    return folder / f"{time.time_ns()}_{os.getpid()}_{re.sub(r'[^A-Za-z0-9._-]+', '_', name)[-60:]}"


# ---------------------------------------------------------------- documents

def amount(value, locale=None):
    """Parse a monetary field only with compatible grouping and explicit ambiguity handling."""
    if isinstance(value, bool):
        raise ValueError("boolean")
    if isinstance(value, (int, float, Decimal)):
        number = Decimal(str(value))
        if not number.is_finite():
            raise ValueError("non-finite")
        return number
    raw = str(value).strip().replace("\u00a0", " ").replace("\u202f", " ").replace("−", "-")
    unit = r"(?:[$₫]|VN[ĐD]|USD|đồng|đ)"
    # Accept one currency marker and one sign, in either nesting order.
    sign = ""
    currency = False
    for _ in range(2):
        if not currency and (m := re.search(rf"^{unit}|{unit}$", raw, re.I)):
            raw = (raw[:m.start()] + raw[m.end():]).strip()
            currency = True
        elif not sign and raw.startswith("(") and raw.endswith(")"):
            raw, sign = raw[1:-1].strip(), "-"
        elif not sign and raw.endswith("-"):
            raw, sign = raw[:-1].strip(), "-"
        elif not sign and raw.startswith(("+", "-")):
            raw, sign = raw[1:].strip(), raw[0]
    if raw.startswith(("+", "-")):
        raise ValueError("Multiple signs")
    raw = sign + raw
    values = []
    for language, group, decimal in (("vi", ".", ","), ("en", ",", ".")):
        if locale and language != locale:
            continue
        g, d = re.escape(group), re.escape(decimal)
        if re.fullmatch(rf"[+-]?(?:\d+|\d{{1,3}}(?:{g}\d{{3}})+|\d{{1,3}}(?: \d{{3}})+)(?:{d}\d+)?", raw):
            values.append(Decimal(raw.replace(" ", "").replace(group,"").replace(decimal,".")))
    if not values or len(set(values)) > 1 or (not locale and re.fullmatch(r"[+-]?\d{1,3}[,.]\d{3}", raw)):
        raise ValueError(f"Ambiguous or invalid amount: {value!r}. Check language and column.")
    return values[0]


def column_amounts(values, locale=None):
    """Use neighboring entries only if the entire column supports one interpretation."""
    values = list(values)
    if locale:
        return [amount(v, locale) for v in values]
    choices = []
    for lang in ("vi", "en"):
        try:
            choices.append([amount(v, lang) for v in values])
        except ValueError:
            pass
    if not choices or choices[0] != choices[-1]:
        raise ValueError("Mixed or ambiguous monetary column")
    return choices[0]


def office_date(value, order=None):
    from datetime import date, datetime
    if isinstance(value, datetime):
        return value.date()
    if isinstance(value, date):
        return value
    if not isinstance(value, str) or order not in (None, "dmy", "mdy"):
        raise ValueError("Expected a date and an optional dmy or mdy order")
    value = value.strip()
    if stamp := re.fullmatch(r"(.+?)[T ](\d{2}:\d{2}(?::\d{2})?)", value):
        from datetime import time as local_time
        local_time.fromisoformat(stamp[2])
        value = stamp[1].strip()
    if written := re.fullmatch(r"ngày\s+(\d{1,2})\s+tháng\s+(\d{1,2})\s+năm\s+(\d{4})", value, re.I):
        return date(int(written[3]), int(written[2]), int(written[1]))
    value = re.sub(r"(?<=\d)\s*([./-])\s*(?=\d)", r"\1", value)
    if year_first := re.fullmatch(r"(\d{4})([./-])(\d{1,2})\2(\d{1,2})", value):
        return date(int(year_first[1]), int(year_first[3]), int(year_first[4]))
    try:
        return date.fromisoformat(value)
    except ValueError:
        pass
    # A local date has one separator throughout. Preserve day/month ambiguity.
    local = re.fullmatch(r"(\d{1,2})([./-])(\d{1,2})\2(\d{4})", value)
    if not local:
        raise ValueError("Expected ISO or a local date with a four-digit year")
    value = "/".join(local.group(1, 3, 4))
    choices = set()
    for style, fmt in (("dmy", "%d/%m/%Y"), ("mdy", "%m/%d/%Y")):
        if not order or order == style:
            try:
                choices.add(datetime.strptime(value, fmt).date())
            except ValueError:
                pass
    if len(choices) != 1:
        raise ValueError("Ambiguous date, set dmy or mdy from evidence")
    return choices.pop()


def index_rows(records, columns):
    """NFC composite keys, no silent overwrite of duplicates, original rows unchanged."""
    result = {}
    for row in records:
        key = tuple(" ".join(unicodedata.normalize("NFC", str(row[c]).replace("\u200b", "")).split()) if row[c] is not None else "" for c in columns)
        if not all(key) or key in result:
            raise ValueError(f"Missing or duplicate key {key}")
        result[key] = row
    return result


def validate_sheet(path, title, headers, count, unique=(), totals=None, formulas=()):
    import openpyxl
    book = openpyxl.load_workbook(path, read_only=True)
    try:
        sheet = book[title]
        rows = sheet.values
        if tuple(next(rows, ())) != tuple(headers) or len(set(headers)) != len(headers):
            raise ValueError("Unexpected headers")
        data = [dict(zip(headers, row)) for row in rows if any(v is not None for v in row)]
        if len(data) != count:
            raise ValueError("Unexpected record count")
        if unique:
            index_rows(data, unique)
        for col, expected in (totals or {}).items():
            if (any(type(r[col]) not in (int, float) for r in data)
                    or sum(amount(r[col]) for r in data) != amount(expected)):
                raise ValueError(f"Expected numeric total {col}={expected}")
        for cell in formulas:
            if sheet[cell].data_type != "f":
                raise ValueError(f"Formula missing in {cell}")
        return len(data)
    finally:
        book.close()


def decode(data):
    """Text and the encoding used; legacy Vietnamese encodings cannot be guessed safely, so they are only flagged."""
    if data.startswith((b"\xff\xfe\x00\x00", b"\x00\x00\xfe\xff")):
        return data.decode("utf-32", "replace"), "utf-32"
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
    # Only zero placeholders, quoted literals and separators. Never infer dates or decimals.
    mask = getattr(cell, "number_format", "") or ""
    if type(value) in (int, float) and 0 <= value < 10**15 and int(value) == value and len(mask) <= 128:
        tokens = re.findall(r'0|[- ]|"[^"\r\n]*"', mask)
        width = tokens.count("0")
        digits = str(int(value))
        if "".join(tokens) == mask and 2 <= width <= 64 and len(digits) <= width:
            padded = iter(digits.zfill(width))
            shown = "".join(next(padded) if t == "0" else t.strip('"') for t in tokens)
            if shown != digits:
                text = f"{shown} [số gốc: {value}]"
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
    removed = {run for change in node.iter() if change.tag in (f"{W}del", f"{W}moveFrom")
               for run in change.iter(f"{W}r")}
    controls = {f"{W}tab": "\t", f"{W}br": "\n", f"{W}cr": "\n"}
    for run in node.iter(f"{W}r"):
        text = "".join((t.text or "") if t.tag in (f"{W}t", f"{W}delText") else controls.get(t.tag, "") for t in run)
        style = run.find(f"{W}rPr")
        strike = style is not None and any(
            style.find(f"{W}{n}") is not None and style.find(f"{W}{n}").get(f"{W}val", "1") not in ("0", "false") for n in ("strike", "dstrike"))
        if text:
            inactive = strike or run in removed or run.find(f"{W}delText") is not None
            parts.append(f"~~{text}~~" if inactive else text)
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
        import posixpath
        manifest = "ppt/presentation.xml"
        rels = "ppt/_rels/presentation.xml.rels"
        if manifest in z.namelist() and rels in z.namelist():
            targets = {r.get("Id"): posixpath.normpath(posixpath.join("ppt", r.attrib["Target"])).lstrip("/")
                       for r in ElementTree.fromstring(z.read(rels))
                       if r.get("Type", "").endswith("/slide") and r.get("TargetMode") != "External"}
            ids = ElementTree.fromstring(z.read(manifest)).findall("{*}sldIdLst/{*}sldId")
            slides = [targets[next(v for k, v in item.items() if k.endswith("}id"))] for item in ids]
        else:
            slides = sorted((n for n in z.namelist() if re.fullmatch(r"ppt/slides/slide\d+\.xml", n)),
                            key=lambda n: int(re.findall(r"\d+", n)[-1]))
        notes = sorted(n for n in z.namelist() if re.fullmatch(r"ppt/notesSlides/notesSlide\d+\.xml", n))
        for name in slides + notes:
            root = ElementTree.fromstring(z.read(name))
            prefix = "[Ghi chú] " if name.startswith("ppt/notesSlides/") else ""
            if root.get("show", "1").lower() in ("0", "false", "off"):
                prefix = "[Slide ẩn] "
            lines = ["".join(t.text or "" for t in p.iter(f"{ns}t")) for p in root.iter(f"{ns}p")]
            out.append(f"--- {name} ---\n" + "\n".join(prefix + line for p in lines for line in p.splitlines() if line.strip()))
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
    if b"\0" in data[:2000] and not data.startswith((b"\xff\xfe", b"\xfe\xff", b"\x00\x00\xfe\xff")):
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

def few(fields):
    """An editable grid has one field per row: two of a kind are enough to show how the others are named."""
    kinds, out = {}, []
    for field in fields:
        kind = re.sub(r"\d+", "0", field.partition("=")[0])
        kinds[kind] = kinds.get(kind, 0) + 1
        if kinds[kind] <= 2:
            out.append(field)
    return out + [f"và {n - 2} trường nữa kiểu {k[:40]}" for k, n in kinds.items() if n > 2]


class Compact(html.parser.HTMLParser):
    """HTML to short text that keeps what an agent needs: tables, links, struck text, form fields."""

    def __init__(self):
        super().__init__()
        self.out, self.skip, self.forms = [], 0, []
        self.form = self.select = self.cell_open = self.href = None
        self.tables, self.table, self.row = [], None, None
        self.spans = {}
        self.height = self.width = 1
        self.expanded = 0
        self.header_rows = 0
        self.header_only = False
        self.submit = None

    @staticmethod
    def span(value, limit):
        raw = value.strip()
        if not raw.isascii() or not raw.isdecimal():
            return 1
        if len(raw) > 6 or int(raw) > limit:
            raise ValueError("HTML table span is too large")
        return int(raw)

    def carry(self):
        """Fill occupied columns before placing the next HTML cell."""
        while len(self.row) in self.spans:
            col = len(self.row)
            left, text = self.spans[col]
            self.expanded += len(text) + 1
            if self.expanded > 2_000_000:
                raise ValueError("Expanded HTML table is too large")
            self.row.append(text)
            self.out.append(text + " | ")
            if left == 1:
                del self.spans[col]
            elif left > 1:
                self.spans[col] = left - 1, text
            # rowspan=0 extends through the current row group.

    def put(self, text):
        self.out.append(text)
        if self.row is not None and self.cell_open is not None:
            self.cell_open.append(text)

    def field(self, name, note):
        if self.form is not None and name:
            self.form["fields"].append(f"{name}{note}")
            self.form.setdefault("names", []).append(name)

    def handle_starttag(self, tag, attrs):
        a = {k: v or "" for k, v in attrs}
        # HTML allows omitted end tags for cells and rows.
        if tag in ("tr", "tbody", "tfoot", "thead") and self.row is not None:
            self.handle_endtag("tr")
        if tag in ("td", "th") and self.cell_open is not None:
            self.handle_endtag("td")
        if tag in ("style", "script"):
            self.skip += 1
        elif tag in ("h1", "h2", "h3", "h4"):
            self.put("\n# ")
        elif tag in ("p", "div", "li", "br", "blockquote", "pre", "section", "dt", "dl"):
            self.put("\n")
        elif tag == "dd":
            self.put(": ")
        elif tag == "table":
            self.spans.clear()
            self.table = []
            self.header_rows = 0
            self.put("\n")
        elif tag == "tr":
            self.row = []
            self.header_only = True
            self.put("\n")
        elif tag in ("td", "th"):
            if self.row is not None:
                self.carry()
            self.header_only &= tag == "th"
            self.height = self.span(a.get("rowspan", "1"), 65534)
            self.width = max(1, self.span(a.get("colspan", "1"), 1000))
            self.cell_open = []
        elif tag == "a":
            self.href = a.get("href")
            self.put("[")
        elif tag in ("del", "s", "strike"):
            self.put("~~")
        elif tag == "img":
            self.put(f"[ảnh {a.get('src', '')} {a.get('alt', '')}]")
        elif tag == "form":
            self.form = {"method": a.get("method", "get").upper(), "action": a.get("action", ""), "fields": [], "hidden": {}, "asks": False}
            self.forms.append(self.form)
            self.put("\n<form>")
        elif tag == "input":
            kind = a.get("type", "text").lower()
            if kind == "submit" and self.form is not None:
                self.form.setdefault("buttons", []).append((a, []))
            if self.form is not None and a.get("name"):
                if kind == "hidden":
                    self.form["hidden"][a["name"]] = a.get("value", "")
                elif kind != "submit":
                    self.form["asks"] = True
            if kind in ("checkbox", "radio"):
                self.field(a.get("name"), f"={a.get('value', 'on')} ({kind}{', đang chọn' if 'checked' in a else ''})")
            elif kind == "submit":
                self.field(a.get("name"), f"={a.get('value', '')} (nút)")
            else:
                self.field(a.get("name"), f"={a.get('value', '')!r} ({kind})")
                if kind != "hidden" and a.get("value"):     # an editable grid shows its values in boxes
                    self.put(f"‹{a['value']}›")
        elif tag == "textarea":
            if self.form is not None:
                self.form["asks"] = True
            self.field(a.get("name"), " (textarea)")
        elif tag == "select":
            if self.form is not None:
                self.form["asks"] = True
            self.select = {"name": a.get("name"), "options": []}
        elif tag == "option" and self.select is not None:
            self.select["options"].append([a.get("value"), "", "selected" in a])
        elif tag == "button":
            if self.form is not None and a.get("type", "submit").lower() == "submit":
                self.submit = []
                self.form.setdefault("buttons", []).append((a, self.submit))
            if not a.get("name"):
                return
            self.field(a["name"], f"={a.get('value', '')} (nút)")

    def handle_endtag(self, tag):
        if tag in ("table", "thead", "tbody", "tfoot") and self.row is not None:
            self.handle_endtag("tr")
        if tag == "tr" and self.cell_open is not None:
            self.handle_endtag("td")
        if tag in ("button", "form"):
            self.submit = None
        if tag in ("style", "script"):
            self.skip = max(0, self.skip - 1)
        elif tag in ("td", "th") and self.row is not None and self.cell_open is not None:
            text = " ".join("".join(self.cell_open).split())
            self.cell_open = None
            if len(self.row) + self.width > 4096:
                raise ValueError("HTML table is too wide")
            for offset in range(self.width):
                col = len(self.row)
                if col in self.spans:
                    raise ValueError("Overlapping HTML cells")
                # Keep alignment without repeating an amount across numeric columns.
                value = "" if offset else text
                if self.height != 1:
                    self.spans[col] = max(0, self.height - 1), value
                self.row.append(value)
            self.out.append(" | " * self.width)
        elif tag in ("thead", "tbody", "tfoot"):
            self.spans.clear()
        elif tag == "tr" and self.row is not None:
            self.carry()
            if self.table is not None:
                if self.header_only and self.row and self.header_rows == len(self.table):
                    self.header_rows += 1
                self.table.append(self.row)
            self.row = None
        elif tag == "table" and self.table is not None:
            # Prefer unique leaf headers only for grouped, equally wide header rows.
            n = self.header_rows
            if 1 < n < len(self.table) and "" in self.table[0]:
                leaf = self.table[n - 1]
                if (all(leaf) and len({h.casefold() for h in leaf}) == len(leaf)
                        and all(len(row) == len(leaf) for row in self.table[:n])):
                    self.table[:n] = [leaf]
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
            chosen = next((f"{v or ''}{' ' if v and t.strip() and v != t.strip() else ''}{t.strip() if t.strip() != v else ''}" for v, t, on in self.select["options"] if on), "")
            if chosen:
                self.put(f"‹{chosen}›")
            self.select = None
        elif tag == "form" and self.form is not None:
            self.put(f"\n<FORM {self.form['method']} {self.form['action']} | {'; '.join(few(self.form['fields'])) or 'không có trường'}>\n")
            self.form = None

    def handle_data(self, data):
        if self.skip:
            return
        if self.submit is not None:
            self.submit.append(data)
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


class LocalRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        if url_origin(newurl) != url_origin(req.full_url):
            raise ValueError("Chặn chuyển hướng ra ngoài ứng dụng")
        return super().redirect_request(req, fp, code, msg, headers, newurl)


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
    target = absolute(url)
    permitted = (HOME / "origins.txt")
    if (not permitted.exists() or url_origin(target) not in permitted.read_text().splitlines()
            or urllib.parse.urlsplit(target).username is not None or GUI_TOKEN.exists()):
        raise ValueError("Chỉ được dùng trang phần mềm trong đề.")
    request = urllib.request.Request(target, data=body, headers=headers, method=method)
    try:
        with urllib.request.build_opener(LocalRedirect()).open(request, timeout=timeout) as r:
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


def rows(url, fresh=False):
    """For scripts of the model: the table lines of a page as dicts {column title: cell text}, links as their text only.
    Pages read at the start come from the saved copy; fresh=True asks the site again."""
    path = urllib.parse.urlsplit(url)
    path = path.path + ("?" + path.query if path.query else "")
    saved = json.loads((SITE / "tables.json").read_text("utf-8")) if not fresh and (SITE / "tables.json").exists() else {}
    out = []
    for table in saved[path] if path in saved else tables(url):
        lines = [[re.sub(r"\[([^\]]*)\]\([^)]*\)", r"\1", cell) for cell in line] for line in table if line]
        if len(lines) > 1:
            titles = [title or f"cột {n}" for n, title in enumerate(lines[0], 1)]
            if len(set(titles)) != len(titles):
                raise ValueError("Trùng tên cột, dùng brok.tables để giữ vị trí")
            for line in lines[1:]:
                if len(line) > len(titles):
                    raise ValueError("Dòng có nhiều ô hơn tiêu đề, xem brok.tables")
                out.append(dict(zip(titles, line + [""]*(len(titles)-len(line)))))
    return out


# ---------------------------------------------------------------- web overview

SITE = HOME / "site"
RISKY = re.compile(r"logout|dang-xuat|signout|delete|remove|/xoa|cancel|/huy|approve|reject|/duyet$|tu-choi", re.I)
STATIC = re.compile(r"\.(css|js|ico|svg|woff2?|map)$", re.I)
FILE_NAME = re.compile(r"[^\s/\\]+\.(pdf|png|jpe?g|webp|xlsx|csv|xml|docx|txt|json|zip)", re.I)


OPEN_ROW = re.compile(r"\b(chờ|chưa|mới|mở|nháp|đang|pending|open|new|draft|waiting)\b", re.I)     # a record someone still has to handle
PAGER = re.compile(r"(?:\s*\[\d+\]\([^)]*\)){3,}")       # the row of links to pages 2, 3, 4...


def url_origin(url):
    return "{0.scheme}://{0.netloc}".format(urllib.parse.urlsplit(url))


def post_routes(parsed, final):
    """Cache only routes and input names, never field contents. Skip ambiguous forms."""
    forms = [f for f in parsed.forms if f["method"] == "POST"]
    if len(forms) != 1:
        return {}
    form = forms[0]
    names = sorted(set(form.get("names", [])))
    if not names or len(names) > 64 or any(len(name) > 128 for name in names):
        return {}
    if any("formaction" in attrs or "formmethod" in attrs for attrs, _ in form.get("buttons", [])):
        return {}
    action = urllib.parse.urljoin(final, form["action"])
    if url_origin(action) != url_origin(final) or action == final or len(action) > 2048:
        return {}
    return {"action": action, "fields": names}


class Overview:
    """Reads a business web app once (GET only) so that the model does not have to discover it page by page."""

    def __init__(self, start, seconds=30, max_pages=600):
        self.start, self.end, self.left = absolute(start), time.monotonic() + seconds, max_pages
        self.origin = url_origin(self.start)
        self.form_routes = {}
        self.pages, self.tables, self.data, self.files, self.posts, self.missed, self.scripts = {}, {}, {}, {}, {}, {}, []
        (SITE / "files").mkdir(parents=True, exist_ok=True)

    def many(self, urls):
        """Fetch in parallel; answers in the order of the urls, None when out of time or failed."""
        from concurrent.futures import ThreadPoolExecutor

        def one(url):
            if url_origin(urllib.parse.urljoin(self.origin, url)) != self.origin:
                return None
            if time.monotonic() > self.end or self.left <= 0:
                return None
            self.left -= 1
            try:
                answer = fetch(urllib.parse.urljoin(self.origin, url), timeout=10)
                return answer if answer[0] < 400 else None
            except Exception:
                return None
        with ThreadPoolExecutor(8) as pool:
            return list(pool.map(one, urls))

    def keep_file(self, url, body):
        parts = urllib.parse.urlsplit(url)
        named = [v for _, v in urllib.parse.parse_qsl(parts.query) if FILE_NAME.fullmatch(v)]
        name = named[0] if named else Path(urllib.parse.unquote(parts.path)).name or "tep"
        target = SITE / "files" / name
        target.write_bytes(body)
        self.files[name] = str(target)

    def crawl(self):
        queue, seen, variants, later = [self.start], {self.start}, {}, []
        while (queue or later) and time.monotonic() < self.end and self.left > 0:
            if not queue:       # everything else is read: now the rest of the long lists, open records first, then the last ones listed
                later.sort(key=lambda x: (x[0], x[1]))
                queue, later = [link for *_, link in later[:40]], later[40:]
            batch, queue = queue[:40], queue[40:]
            for url, answer in zip(batch, self.many(batch)):
                if not answer:
                    if time.monotonic() > self.end or self.left <= 0:
                        later.append((0, 0, url))
                    continue
                _, final, kind, body = answer
                if "html" not in kind:
                    if "json" not in kind and "javascript" not in kind and "css" not in kind:
                        self.keep_file(final, body)
                    continue
                source = body.decode("utf-8", "replace")
                view = compact(source)
                if len(self.form_routes) < 128 and (route := post_routes(view, final)):
                    self.form_routes[final] = route
                path = url[len(self.origin):] or "/"
                self.pages[path], self.tables[path] = PAGER.sub(" …", view.text()), view.tables
                for form in view.forms:
                    if form["method"] == "POST":
                        shape = re.sub(r"(?<=/)[^/]*\d[^/]*", "{mã}", form["action"] or urllib.parse.urlsplit(url).path)
                        self.posts.setdefault(shape, "; ".join(re.sub(r"='[^']*' \((?=hidden)", "=... (", f)[:300] for f in few(form["fields"])) or "không có trường")
                self.scripts += [urllib.parse.urljoin(final, x) for x in re.findall(r"<script[^>]+src=[\"']([^\"']+)", source)]
                rows = {}
                for row in (row for table in view.tables for row in table):
                    for link in re.findall(r"\]\(([^)\s]+)\)", " ".join(row)):
                        rows.setdefault(urllib.parse.urljoin(final, link), " ".join(row))
                for link in re.findall(r"<(?:a|img|iframe|frame)\b[^>]*?\b(?:href|src)=[\"']([^\"'#]+)", source):
                    link = urllib.parse.urljoin(final, html.unescape(link))
                    parts = urllib.parse.urlsplit(link)
                    if not link.startswith(self.origin + "/") or link in seen or STATIC.search(parts.path) or RISKY.search(link):
                        continue
                    shape = re.sub(r"(?<=[/=])[^/=&]*\d[^/=&]*", "{mã}", link[len(self.origin):])
                    variants[shape] = variants.get(shape, 0) + 1
                    seen.add(link)
                    if variants[shape] > 120:       # one long list must not use up the room of all others
                        later.append((0 if OPEN_ROW.search(rows.get(link, "")) else 1, -len(seen), link))
                    else:
                        queue.append(link)
        for link in queue + [link for *_, link in later]:
            shape = re.sub(r"(?<=[/=])[^/=&]*\d[^/=&]*", "{mã}", link[len(self.origin):])
            self.missed[shape] = self.missed.get(shape, 0) + 1

    def read_api(self):
        """A one-page app: its script names the JSON paths."""
        script = "\n".join(a[3].decode("utf-8", "replace") for a in self.many(list(dict.fromkeys(self.scripts))[:5]) if a)
        paths = sorted(set(re.findall(r"[\"'`](/api/[\w/.-]*[\w-])[\"'`?]", script)))
        for path, answer in zip(paths, self.many(paths)):
            if not answer or "json" not in answer[2]:
                continue
            page = json.loads(answer[3])
            self.data[path] = page
            if not (isinstance(page, dict) and isinstance(page.get("items"), list)):
                continue
            items, following = page["items"], page.get("nextOffset")
            visited = set()
            while following and time.monotonic() < self.end and str(following) not in visited:
                visited.add(str(following))
                more = self.many([f"{path}?offset={following}"])[0]
                if not more:
                    break
                page = json.loads(more[3])
                items += page.get("items") or []
                following = page.get("nextOffset")
            if following:
                self.missed[path + "?offset=" + str(following)] = 1
            self.data[path] = items
        for path, items in list(self.data.items()):
            keys = [i.get("id") or i.get("code") for i in items if isinstance(i, dict)] if isinstance(items, list) else []
            if not keys or path + "/${" not in script:
                continue
            details = self.many([f"{path}/{urllib.parse.quote(str(k), safe='')}" for k in keys])
            self.data[path] = [json.loads(d[3]) if d and "json" in d[2] else i for d, i in zip(details, items)]
        folder = re.search(r"/api/[\w/.-]*(?:attachments|files)/(?=\$\{)", script)
        if folder:
            names = sorted(set(n for n in strings(self.data) if FILE_NAME.fullmatch(n)))
            for name, answer in zip(names, self.many([folder.group(0) + urllib.parse.quote(n) for n in names])):
                if answer:
                    self.keep_file("/" + urllib.parse.quote(name), answer[3])
        known = [p for p in self.data]
        for hit in re.finditer(r"api\([\"'`](/api/[^\"'`]+)[\"'`],\s*([^)]{0,80})\)", script):
            path = re.sub(r"\$\{[^}]*(?:\([^)]*\))?\}", "{mã}", hit.group(1))
            if any(path == k or path.startswith(k + "/") for k in known) or path.rsplit("/", 1)[0] in known:
                before = script[max(0, hit.start() - 700):hit.start()]
                names = re.findall(r"name: \"(\w+)\", label: \"([^\"]*)\"", before[before.rfind("dialog("):] if "dialog(" in before else "")
                fixed = hit.group(2).lstrip().startswith("{")      # a literal body, not the values of a dialog
                self.posts.setdefault(path, "json: " + (hit.group(2) if fixed else "; ".join(f"{n} ({label})" for n, label in names) or "xem trong script"))

    def report(self, budget):
        SITE.mkdir(parents=True, exist_ok=True)
        (SITE / "pages.json").write_text(json.dumps(self.pages, ensure_ascii=False, indent=0), "utf-8")
        (SITE / "tables.json").write_text(json.dumps(self.tables, ensure_ascii=False), "utf-8")
        (SITE / "api.json").write_text(json.dumps(self.data, ensure_ascii=False, indent=0), "utf-8")
        out = [f"### Toàn cảnh phần mềm {self.origin} (đã tải sẵn bằng GET{'; CHƯA HẾT, còn trang chưa tải' if time.monotonic() > self.end or self.left <= 0 else ''})"]
        if self.data:
            out.append(f"Dữ liệu JSON đã tải được: {SITE}/api.json = {{đường dẫn: danh sách}}.")
        else:
            out.append(f"Toàn văn {len(self.pages)} trang: {SITE}/pages.json = {{đường dẫn: văn bản}}; trong script dùng brok.site() để lấy dict này, brok.rows(đường dẫn) để lấy bảng của một trang dưới dạng danh sách dict {{tên cột: ô}}.")
        if self.missed:
            out.append("CHƯA tải hết, cần thì tự mở tiếp: " + "; ".join(f"{k} còn ít nhất {n} trang" for k, n in self.missed.items()))
        if self.files:
            out.append(f"Tệp đính kèm đã tải về {SITE}/files: {', '.join(sorted(self.files))}")
        if self.posts:
            out.append("Thao tác ghi thấy trên phần mềm (POST đường dẫn | trường):\n" + "\n".join(f"- {k} | {v}" for k, v in sorted(self.posts.items())))
        sections = self.page_groups() if not self.data else [
            (f"{k} ({len(v)} bản ghi)" if isinstance(v, list) else k, [json.dumps(i, ensure_ascii=False) for i in (v if isinstance(v, list) else [v])])
            for k, v in self.data.items() if v]
        room = budget - sum(map(len, out))
        # Small groups are shown whole; what they leave is shared by the large ones.
        texts = sorted(((title, "\n".join(parts), parts) for title, parts in sections), key=lambda x: len(x[1]))
        shown = {}
        for n, (title, text, parts) in enumerate(texts):
            share = max(300, room // (len(texts) - n))
            shown[title] = text if len(text) <= share else head(parts, share)
            room -= len(shown[title])
        for title, _ in sections:
            out.append(f"--- {title}\n{shown[title]}")
        return "\n".join(out)

    def page_groups(self):
        """Pages of one kind together, their common lines once, pages that can still be acted on first."""
        groups, bodies = {}, {}
        for path, text in self.pages.items():
            body = "\n".join(line for line in text.splitlines()[1:] if not line.startswith("<FORM"))
            if bodies.setdefault(body, path) == path:       # the same page under a second address is left out
                groups.setdefault(re.sub(r"(?<=[/=])[^/=&]*\d[^/=&]*", "{mã}", path), []).append((path, text.splitlines()))
        out = []
        for kind, pages in groups.items():
            if len(pages) < 3:
                out += [(path, [f"[{path}] " + "\n".join(lines)]) for path, lines in pages]
                continue
            common = set(pages[0][1]).intersection(*(lines for _, lines in pages[1:]))
            active = [p for p in pages if any(line.startswith("<FORM POST") for line in p[1])]
            title = f"{kind} ({len(pages)} trang)"
            if active and len(active) < len(pages):
                title = f"{kind} ({len(pages)} trang; {len(active)} trang còn thao tác được xếp trước: {', '.join(p.rsplit('/', 1)[-1].rsplit('=', 1)[-1] for p, _ in active[:40])})"
                pages = active + [p for p in pages if p not in active]
            parts = ["Dòng có ở mọi trang loại này: " + " ⏎ ".join(line for line in pages[0][1] if line in common)] if common else []
            out.append((title, parts + [f"[{path}]\n" + "\n".join(line for line in lines if line not in common) for path, lines in pages]))
        return out


def head(parts, limit):
    """Whole records from the start, then how many are missing."""
    kept, used = [], 0
    for part in parts:
        if used + len(part) > limit:
            break
        kept.append(part)
        used += len(part) + 1
    if not kept:
        return clip(parts[0], limit, "; đọc đủ trong tệp JSON nêu trên")
    return "\n".join(kept) + f"\n...[còn {len(parts) - len(kept)}/{len(parts)} mục, xem trong tệp JSON nêu trên]"


def strings(value):
    if isinstance(value, dict):
        value = list(value.values())
    if isinstance(value, list):
        for item in value:
            yield from strings(item)
    elif isinstance(value, str):
        yield value


def site():
    """For scripts of the model: {path: text} of every page read at the start, or {path: records} for a JSON app."""
    data = json.loads((SITE / "api.json").read_text("utf-8"))
    return data or json.loads((SITE / "pages.json").read_text("utf-8"))


def overview(url, budget=16000, seconds=20, routes=None):
    site_view = Overview(url, seconds)
    site_view.crawl()
    if routes is not None:
        routes.update(site_view.form_routes)
    if len(site_view.pages) <= 2 and site_view.scripts:
        site_view.read_api()
    papers = []
    for name, path in sorted(site_view.files.items())[:8]:
        if Path(path).suffix.lower() in IMAGE_EXT:
            continue
        try:
            papers.append(f"--- tệp đính kèm {path}\n{clip(read_any(Path(path)), 1800)}")
        except Exception as e:
            papers.append(f"--- tệp đính kèm {path}: không đọc được: {type(e).__name__}")
    papers = clip("\n".join(papers), budget // 2)
    return site_view.report(budget - len(papers)) + ("\n" + papers if papers else "")


def confirmation(parsed, request, final):
    """The request that finishes a write when the software only answered with an "are you sure" page: a form with nothing to
    fill in that repeats every field just sent and adds at least one. None when the answer is an ordinary page."""
    plain = lambda value: " ".join(str(value).split())
    sent = {k: v for k, v in (request.get("data") or {}).items() if not isinstance(v, (list, dict))}
    matches = []
    if not sent or len(sent) != len(request["data"]):
        return None
    for form in parsed.forms:
        hidden = form["hidden"]
        action = urllib.parse.urljoin(final, form["action"])
        if (form["method"] != "POST" or form["asks"] or not set(hidden) > set(sent)
                or any(plain(hidden[k]) != plain(v) for k, v in sent.items())
                or urllib.parse.urlsplit(action)[:2] != urllib.parse.urlsplit(final)[:2]):
            continue
        data = {**hidden, **sent}
        if buttons := form.get("buttons"):
            choices = []
            for attrs, chunks in buttons:
                if any(k in attrs for k in ("disabled", "formaction", "formmethod", "form", "onclick")):
                    continue
                value = plain(attrs.get("value", "")).casefold()
                name = plain("".join(chunks) or attrs.get("aria-label") or attrs.get("title") or value).casefold()
                if name in {"xác nhận", "confirm", "đồng ý", "ok"} and value in {
                    "", "confirm", "accept", "yes", "ok", "1", "true", "xác nhận", "đồng ý"
                }:
                    choices.append(attrs)
            if len(choices) != 1:
                continue
            if key := choices[0].get("name"):
                if key in data:
                    continue
                data[key] = choices[0].get("value", "")
        matches.append({"url": action, "method": "POST", "data": data})
    return matches[0] if len(matches) == 1 else None


def read_records(parsed, kind, raw):
    """Keep column boundaries intact, including literal pipes inside notes."""
    records = []
    if parsed:
        for table in parsed.tables:
            if len(table) < 2:
                continue
            headers = [cell.strip() for cell in table[0]]
            if len(set(h.casefold() for h in headers)) != len(headers):
                return {"truncated": True}
            for cells in table[1:]:
                if len(records) >= 3000 or len(cells) != len(headers):
                    return {"truncated": True}
                records.append({h: re.sub(r"\[([^\]]*)\]\([^)]*\)", r"\1", cell)
                                for h, cell in zip(headers, cells)})
    elif "json" in kind:
        try:
            rows = json.loads(raw)
        except ValueError:
            return {"truncated": True}
        for _ in range(4):
            if not isinstance(rows, dict):
                break
            if any(rows.get(k) for k in ("next", "nextOffset", "hasMore", "has_more", "next_cursor", "nextCursor")):
                return {"truncated": True}
            children = [rows[k] for k in ("items", "results", "records", "data")
                        if isinstance(rows.get(k), (dict, list))]
            if not children:
                rows = [rows]
                break
            if len(children) != 1:
                return {"truncated": True}
            rows = children[0]
        if not isinstance(rows, list) or len(rows) > 3000 or not all(isinstance(row, dict) for row in rows):
            return {"truncated": True}
        records = [{k: str(v) for k, v in row.items() if isinstance(v, (str, int, float))} for row in rows]
    return {"records": records}


def cmd_http(a):
    limit = int(a.get("max_chars") or 7000)
    requests = a["requests"]
    share = max(700, limit // max(1, len(requests)))
    out, results = [], []
    for r in requests:
        method = r.get("method", "GET").upper()
        try:
            if method != "GET":
                (SITE / "tables.json").unlink(missing_ok=True)
            status, final, kind, body = fetch(r["url"], method, r.get("data"), r.get("json"))
        except Exception as e:
            unsure = " KHÔNG RÕ thao tác ghi đã thành công chưa: đọc lại trạng thái trước khi gửi lại." if method != "GET" else ""
            out.append(f"## {method} {r['url']} -> LỖI {type(e).__name__}: {e}.{unsure}")
            results.append({"status": 0})
            continue
        results.append({"status": status})
        if "html" in kind or "json" in kind or kind.startswith("text/plain"):
            raw = body.decode("utf-8", "replace")
            parsed = compact(raw) if "html" in kind else None
            text = parsed.text() if parsed else raw
            if parsed and method == "GET" and status == 200:
                results[-1]["form_page"] = final
                results[-1]["form_route"] = post_routes(parsed, final)
            if parsed and method != "GET" and status < 400 and (again := confirmation(parsed, r, final)):
                results[-1]["confirm"] = again
            if method == "GET" and a.get("read_back"):
                results[-1].update(read_records(parsed, kind, raw))
            if method == "POST" and not results[-1].get("confirm"):
                if "json" in kind:
                    try:
                        fields = json.loads(raw)
                    except ValueError:
                        fields = {}
                    if isinstance(fields, dict) and (fields.get("success") is False or fields.get("ok") is False or fields.get("error")):
                        results[-1]["rejected"] = True
                elif parsed and re.search(r'role=["\x27]alert|class=["\x27][^"\x27]*(?:error|invalid-feedback)', raw, re.I):
                    results[-1]["rejected"] = True
            if a.get("grep"):
                lines = [line for line in text.splitlines() if re.search(a["grep"], line, re.I)]
                text = f"[{len(lines)} dòng khớp {a['grep']!r}]\n" + "\n".join(lines)
        else:
            name = Path(urllib.parse.unquote(urllib.parse.urlsplit(final).path)).name or "tep"
            saved = HOME / "dl" / name
            saved.parent.mkdir(parents=True, exist_ok=True)
            saved.write_bytes(body)
            text = f"[đã lưu tệp đính kèm vào {saved}, {len(body)} byte, {kind}]\n{read_any(saved)}"
        cap = share if method == "GET" else 260 if a.get("brief_writes") else min(share, 1500)
        if len(text) > cap:
            full = unique("web", "trang.txt")
            full.write_text(text, "utf-8")
            text = clip(text, cap, f"; toàn văn ở {full}, lọc bằng grep")
        where = "" if final.rstrip("/") == absolute(r["url"]).rstrip("/") else f" (chuyển tới {final})"
        waiting = " CHƯA LƯU, phần mềm hỏi xác nhận" if results[-1].get("confirm") else ""
        out.append(f"## {method} {r['url']} -> {status}{where}{waiting}\n{text}")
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
            elif max(width, height) < 1200:     # small handwriting is read more surely when the picture is larger
                args += ["-resize", "160%"]
            args += ["-resize", f"{side}x{side}>", "-background", "white", "-flatten", "-quality", "90"]
            target = unique("img", "xem.jpg")
            sh([*args, str(target)])
            images.append(str(target))
            notes.append(f"{spec}: ảnh gốc {width}x{height}")
            upright.unlink(missing_ok=True)
        except Exception as e:
            notes.append(f"{spec}: không xử lý được ảnh ({type(e).__name__}: {e})")
    return {"ok": bool(images), "text": "\n".join(notes), "images": images}


def scanned():
    """Pictures and PDF pages whose text only a model can read, the documents nearest to the statement first."""
    found, seen = [], {}
    roots = [p for p in APP.rglob("*") if p.is_file() and OUTPUT not in p.parents]
    roots += [p for p in (SITE / "files").glob("*") if p.is_file()]
    for path in sorted(roots, key=lambda p: (p.parent != APP / "files", str(p))):
        kind = path.suffix.lower()
        if kind != ".pdf" and kind not in IMAGE_EXT:
            continue
        digest = hashlib.md5(path.read_bytes()).hexdigest()
        if digest in seen:
            found.append({"path": str(path), "same": seen[digest]})
            continue
        seen[digest] = str(path)
        if kind != ".pdf":
            frames = len(sh_text(["identify", "-format", "x\n", str(path)]).split())
            found += [{"path": str(path) + (f"#{n}" if frames > 1 else "")} for n in range(1, frames + 1)]
            continue
        pictures = set(pdf_images(path))
        texts = sh_text(["pdftotext", str(path), "-"]).split("\f")
        for n in range(1, pdf_pages(path) + 1):
            if n in pictures or not (texts[n - 1] if n <= len(texts) else "").strip():
                found.append({"path": f"{path}#{n}"})
    return found


def number_picture(path, n):
    """The number is written on the picture itself: among many pages the model loses count, and a whole run of pages would then
    carry the text of its neighbours."""
    numbered = sh(["convert", str(path), "-background", "yellow", "-gravity", "north", "-splice", "0x56", "-fill", "black", "-pointsize", "40",
        "-annotate", "+0+4", f"TRANG SO {n:02d}", "-quality", "88", str(path)])
    if numbered.returncode:
        raise ValueError("Không đánh số được ảnh. Kiểm tra ImageMagick và font.")


def cmd_pack(a):
    """Many small pictures of pages in one file, because every download costs time."""
    done = cmd_image({"paths": a["paths"], "max_side": 1300})
    if len(done["images"]) != len(a["paths"]):
        return {"ok": False, "text": done["text"]}
    target = unique("img", "trang.zip")
    with zipfile.ZipFile(target, "w") as z:
        for n, path in enumerate(done["images"]):
            number_picture(path, n + 1)
            z.write(path, f"{n:03d}.jpg")
            Path(path).unlink()
    return {"ok": True, "text": "", "pack": str(target)}


# ---------------------------------------------------------------- screen

X_KEYS = {"enter": "Return", "return": "Return", "esc": "Escape", "escape": "Escape", "tab": "Tab", "space": "space",
          "backspace": "BackSpace", "delete": "Delete", "up": "Up", "down": "Down", "left": "Left", "right": "Right", "home": "Home",
          "end": "End", "pageup": "Prior", "pagedown": "Next", "insert": "Insert", "-": "minus", "+": "plus", "=": "equal",
          ".": "period", ",": "comma", "/": "slash"}
ALIASES = {"return": "enter", "escape": "esc", "page_down": "pagedown", "page_up": "pageup", "next": "pagedown", "prior": "pageup",
           "minus": "-", "plus": "+", "equal": "=", "control": "ctrl", "del": "delete"}


READ_PICTURES = 15      # of one call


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
            # xdotool turns À, É, Ô... (capitals of Latin-1) into small letters unless Shift is pressed by name.
            for part in re.split("([À-ÖØ-Þ])", action["text"]):
                if re.fullmatch("[À-ÖØ-Þ]", part):
                    self.run("key", "--clearmodifiers", f"shift+U{ord(part.lower()):04X}")
                elif part:
                    self.run("type", "--clearmodifiers", "--delay", 25, "--", part)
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


HISTORY = {"back": ["alt", "left"], "forward": ["alt", "right"], "reload": ["f5"], "refresh": ["f5"]}


def same_picture(a, b):
    """Equal but for a blinking cursor or a clock."""
    changed = re.match(rb"[\d.e+]+", sh(["compare", "-metric", "AE", str(a), str(b), "null:"]).stderr)
    return bool(changed) and float(changed[0]) < 600


def normalise(action, size, scale):
    """Accept small variations in what models write; coordinates may be on a 0-1000 scale."""
    a = dict(action)
    kind = str(a.pop("type", a.pop("action", ""))).lower()
    kind = {"left_click": "click", "press": "key", "hotkey": "key", "input": "type", "navigate": "goto", "sleep": "wait", "zoom": "screenshot"}.get(kind, kind)
    if kind in HISTORY:
        kind, a = "key", {"keys": HISTORY[kind]}
    if kind not in ("click", "double_click", "drag", "type", "key", "scroll", "wait", "goto", "screenshot", "triple_click", "read_page"):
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
    if kind in ("scroll", "read_page"):
        a = {"x": a.get("x", size[0] // 2), "y": a.get("y", size[1] // 2), "dy": int(a.get("dy", 5)) or 5}
    allowed = {"click": ("x", "y", "button"), "double_click": ("x", "y", "button"), "triple_click": ("x", "y", "button"), "drag": ("x", "y", "to_x", "to_y", "button")}
    if kind in allowed:
        a = {k: v for k, v in a.items() if k in allowed[kind]}
    return {"type": kind, **a}


def cmd_aim(a):
    """What lies under the points about to be clicked: small enlarged cut-outs with a ring, and a digest to recognise them again."""
    screen = HttpScreen() if screen_kind() == "http" else LocalScreen()
    full = unique("img", "ngam.png")
    screen.shot(full)
    images, digests = [], []
    size = image_size(full)
    if re.fullmatch(r"\d+x\d+", size):
        screen.size = tuple(map(int, size.split("x")))
    for x, y in a["points"][:6]:
        px, py = round(x / 1000 * screen.size[0]), round(y / 1000 * screen.size[1])
        cut = unique("img", "ngam_nho.png")
        width = screen.size[0] if a.get("row") else 260
        left, top = (0 if a.get("row") else max(0, px - 130)), max(0, py - 45)
        sh(["convert", str(full), "-crop", f"{width}x90+{left}+{top}", "+repage", str(cut)])
        digests.append(hashlib.sha256(sh(["convert", str(cut), "rgb:-"]).stdout + f"{px - left},{py - top}".encode()).hexdigest())
        mark(cut, [(px - left, py - top)])
        sh(["convert", str(cut), "-resize", "1600x" if a.get("row") else "300%", str(cut)])
        images.append(str(cut))
    return {"ok": True, "text": "", "images": images, "digests": digests}


def cmd_gui(a):
    kind = screen_kind()
    if not kind:
        return {"ok": False, "text": "Bài này không có màn hình."}
    screen = HttpScreen() if kind == "http" else LocalScreen()
    shots, notes, ok, points = [], [], True, []
    previous = HOME / "last-frame.png"
    signature = ""
    actions = a.get("actions") or []
    if any("x" in item for item in actions) or a.get("commits"):
        now = unique("img", "before.png")
        screen.shot(now)
        size = image_size(now)
        if re.fullmatch(r"\d+x\d+", size):
            screen.size = tuple(map(int, size.split("x")))
        if not previous.exists() or not same_picture(previous, now):
            actions, ok = [], False
            notes.append("Màn hình đã đổi, CHƯA chạy. Xem lại ảnh và nhắm lại.")

    def capture():
        target = unique("img", "man_hinh.png")
        screen.shot(target)
        nonlocal signature
        signature = hashlib.sha256(sh(["convert", str(target), "-resize", "200x", "-depth", "8", "rgb:-"]).stdout or target.read_bytes()).hexdigest()
        shutil.copyfile(target, previous)
        mark(target, points)
        points.clear()
        shots.append(str(target))
        return target

    pages = []      # pictures of whole pages, which another model writes out as text

    def read_page(step, opened):
        """From the top to the end, a picture for each stretch; ends when scrolling changes nothing any more. A step of 5 moves the
        browser by 500 of the 605 pixels it shows (measured on 26/12/2026); 7 skipped two rows of a table."""
        place = {"type": "scroll", "x": step["x"], "y": step["y"]}
        time.sleep(0.5)
        for _ in range(0 if opened else 6):      # a page that has just been opened stands at its top
            before, after = unique("img", "truoc.png"), unique("img", "sau.png")
            screen.shot(before)
            screen.act({**place, "dy": -10})
            time.sleep(0.3)
            screen.shot(after)
            if same_picture(before, after):
                break
        seen = None
        while len(pages) < READ_PICTURES:
            target = unique("img", "trang.png")
            screen.shot(target)
            if seen and same_picture(seen, target):
                time.sleep(0.45)
                screen.shot(target)
                if same_picture(seen, target):
                    return
            seen = target
            pages.append(str(target))
            screen.act({**place, "dy": 4 if kind == "http" else 3})
            time.sleep(0.4)
        notes.append(f"read_page chỉ chép {READ_PICTURES} màn hình một lần gọi, phần sau CHƯA đọc.")

    last, opened = None, False
    for n, raw in enumerate(actions, 1):
        try:
            steps = [normalise(step, screen.size, a.get("scale")) for step in expand(raw)]
            opened = last == "goto" or last == "wait" and opened
            last = steps[-1]["type"]
            if last == "screenshot":
                time.sleep(0.5)
                if len(shots) < 4:
                    capture()
                else:
                    notes.append("quá 4 ảnh trong một lần gọi, bỏ bớt ảnh")
            elif last == "read_page":
                read_page(steps[-1], opened)
            else:
                for step in steps:
                    screen.act(step)
                    if "click" in step["type"]:
                        points.append((step["x"], step["y"]))
        except Exception as e:
            ok, last = False, None
            notes.append(f"thao tác {n} {json.dumps(raw, ensure_ascii=False)} lỗi: {e}. Các thao tác sau nó CHƯA chạy.")
            break
    if last != "screenshot" or len(shots) >= 4:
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
    for n, path in enumerate(pages, 1):
        number_picture(path, n)
    if screens:     # only the newest is used for pointing; the others are only read, and big pictures slow the model down
        shots[len(screens) - 1] = enlarge(screens[-1])
    return {"ok": ok, "text": "\n".join(notes) or "Đã chạy các thao tác.", "images": shots, "pages": pages, "signature": signature, "stale": bool(a.get("actions") and not actions)}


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
    routes = {}
    if kind == "web":
        seen_urls = []
        for url in list(dict.fromkeys(re.findall(r"https?://[\w.-]+(?::\d+)?[^\s`\"')<>,]*", instruction)))[:3]:
            url = url.rstrip(".,;")
            if "gui.local" in url:
                continue
            origin = HOME / "origin"
            if not origin.exists():
                origin.write_text(url)
            if any(url_origin(seen_url) == url_origin(url) for seen_url in seen_urls):
                continue
            seen_urls.append(url)
            (HOME / "origins.txt").write_text("\n".join(url_origin(u) for u in seen_urls))
            try:
                out.append("\n" + overview(url, budget=max(12_000, budget), routes=routes))
            except Exception as e:
                out.append(f"\n### Trang {url} -> lỗi {type(e).__name__}: {e}")
    result = {"ok": True, "text": "\n".join(out), "kind": kind, "screen": screen, "images": [], "scans": scanned()}
    if kind == "web" and seen_urls:
        result["origin"] = seen_urls[0]
        result["form_routes"] = routes
    if screen:
        result["size"] = list((HttpScreen if screen == "http" else LocalScreen).size)
        try:
            initial = cmd_gui({})
            result["images"] = initial["images"]
            result["signature"] = initial.get("signature", "")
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
    folder = Path(tempfile.mkdtemp(dir=HOME, prefix="recalc-"))
    sh(["soffice", "--headless", f"-env:UserInstallation=file://{HOME}/lo", "--convert-to", "xlsx", "--outdir", str(folder), str(path)], 60)
    converted = folder / Path(path).with_suffix(".xlsx").name
    if not converted.exists():
        raise RuntimeError("Không có tệp tính lại")
    done = openpyxl.load_workbook(converted, data_only=True)
    values = [(c, done[c.parent.title][c.coordinate].value) for c in formulas if c.parent.title in done.sheetnames]
    bad = [f"{c.parent.title}!{c.coordinate} = {v}" for c, v in values if isinstance(v, str) and v.startswith("#")]
    return bad, [f"{c.coordinate}={v}" for c, v in values[:40]]


def table_order(instruction, rows):
    """Report a first inversion, without reordering output or guessing a missing primary key."""
    if not instruction or len(instruction) > 50_000:
        return
    def fold(s):
        text = unicodedata.normalize("NFD", str(s).casefold()).replace("đ", "d")
        return " ".join(re.sub(r"[\W_]+", " ", "".join(c for c in text if not unicodedata.combining(c))).split())

    direction = r"\b(giảm(?: dần)?|tăng(?: dần)?|descending|ascending|desc|asc)\b"
    phrases = []
    for clause in re.split(r"[.;\n]", instruction.casefold()):
        first = re.search(direction, clause)
        if not first:
            continue
        prefix = clause[:first.start()]
        if re.search(r"\b(từng nhóm|mỗi nhóm|per group|within|mỗi đơn vị|từng đơn vị|each group)\b", clause):
            continue
        if re.search(r"\b(không|đừng|not|never|từng nhóm|mỗi nhóm|per group|within|nếu|nội bộ nhóm)\b", prefix.rsplit(",", 1)[-1]):
            continue
        order = re.search(r"\b(?:sắp(?: xếp)?|xếp theo|sort(?:ed)?|order(?:ed)?)\b", prefix)
        rest = clause[first.end():]
        if not order and not (re.match(r"\s*(?:rồi|sau đó|then)\b", rest) and re.search(direction, rest)):
            continue
        prefix = prefix[order.end():] if order else prefix.rsplit(",", 1)[-1]
        if re.search(r"\b(?:rồi|sau đó|then|hòa|hoà|tie|ties)\b|,", prefix):
            continue
        field = fold(re.sub(r"^\s*(?:(?:theo|by)\s+)?(?:cột\s+)?", "", prefix))
        if field:
            phrases.append((field, first[1]))
    if len(set(phrases)) != 1:
        return
    field, how = phrases[0]
    it = iter(rows)
    header = list(next(it, ()))
    names = [fold(c) if c is not None else "" for c in header]
    # A multiword numeric column can be followed by a qualifier in prose.
    hits = [i for i, name in enumerate(names) if name == field]
    if not hits:
        hits = [i for i,name in enumerate(names) if " " in name and field.startswith(name + " ")]
    if len(hits) != 1:
        return
    i = hits[0]
    down = how.startswith(("giảm", "desc"))
    previous = None
    problem = None
    for line,row in enumerate(it, 2):
        if line > 20000 or len(row) != len(header):
            return
        raw = str(row[i]).strip()
        if re.fullmatch(r"[+-]?(?:0|[1-9][0-9]{0,24})(?:\.\d{1,2})?", raw):
            value = Decimal(raw)
        elif re.fullmatch(r"\d{4}-\d{2}-\d{2}|[A-Z]+[-_]?\d+",raw) and names[i] == field:
            value = raw
        else:
            return
        if previous is not None:
            if type(previous) != type(value) or (isinstance(value,str) and len(previous)!=len(value)):
                return
            if problem is None and (previous < value if down else previous > value):
                problem = (f"Kiểm tra thứ tự cột {header[i]!r} theo yêu cầu '{field} {how}'. "
                           f"Dòng {line-1} và {line} có {previous} rồi {value}. "
                           "Đối chiếu khóa chính và khóa phụ với đề, chỉ sắp lại khi đúng là sai thứ tự.")
        previous = value
    return problem


def cmd_check(a):
    problems, notes, unchecked = [], [], []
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
                book = openpyxl.load_workbook(path, read_only=True)
                for ws in book:
                    notes.append(f"{ws.title}: {ws.max_row} dòng, {ws.max_column} cột")
                titles = book.sheetnames
                if len(titles) == 1 and a.get("order_hint"):
                    if issue := table_order(a["order_hint"], book.worksheets[0].values):
                        problems.append(f"{name}: {issue}")
                book.close()
                required = a.get("single_sheets", {}).get(name)
                if required and titles != [required]:
                    problems.append(f"{name} cần đúng một sheet {required!r}, đang có {titles!r}.")
                origin = next((p for p in before if Path(p).name == path.name), None)
                if not required and origin and Path(origin).exists():
                    found = diff_xlsx(path, origin)
                    notes += [f"{name}: {n}" for n in found]
                    problems += [f"{name}: {n}. Nếu đề không yêu cầu đổi sheet thì mở bản gốc bằng openpyxl, sửa đúng ô rồi lưu lại."
                                 for n in found if n.startswith(CHANGED_SHEETS)]
                else:
                    notes.append(f"{name}:\n{clip(read_xlsx(path), 4000)}")
                try:
                    bad, computed = formula_errors(path)
                except (OSError, RuntimeError, subprocess.TimeoutExpired):
                    unchecked.append(name)
                    notes.append(f"{name}: chưa tính lại được công thức")
                    continue
                if bad:
                    problems.append(f"{name} có công thức lỗi: {bad[:10]}")
                if computed:
                    notes.append(f"{name}: giá trị công thức sau khi LibreOffice tính lại: {'; '.join(computed)}")
            elif ext in (".docx", ".pptx", ".zip", ".odt"):
                with zipfile.ZipFile(path) as z:
                    if z.testzip():
                        raise ValueError("CRC")
                    notes.append(f"{name}: {len(z.namelist())} mục")
            elif ext == ".pdf" or ext in IMAGE_EXT:
                if ext == ".pdf" and not pdf_pages(path):
                    raise ValueError("PDF")
                label = image_size(path) if ext != ".pdf" else "PDF"
                if label == "không đọc được":
                    raise ValueError("Invalid image")
                notes.append(f"{name}: {label}")
            else:
                text = path.read_bytes().decode("utf-8-sig")
                if ext == ".csv":
                    try:
                        dialect = csv.Sniffer().sniff(text[:8192], delimiters=",;\t|")
                    except csv.Error:
                        dialect = csv.excel
                    widths = {len(r) for r in csv.reader(io.StringIO(text), dialect, strict=True) if r}
                    if len(widths) > 1:
                        problems.append(f"{name}: các dòng có số cột khác nhau {sorted(widths)}; giá trị chứa dấu phẩy phải nằm trong ngoặc kép.")
                    elif issue := table_order(a.get("order_hint"), csv.reader(io.StringIO(text), dialect)):
                        problems.append(f"{name}: {issue}")
                notes.append(f"{name}:\n{clip(text, 4000)}")
        except (ImportError, FileNotFoundError):
            unchecked.append(name)
            notes.append(f"{name}: chưa kiểm được nội dung vì thiếu openpyxl")
        except Exception as e:
            problems.append(f"{name} không mở được đúng định dạng: {type(e).__name__}: {e}")
    if OUTPUT.exists():
        notes.append("Toàn bộ /app/output: " + ", ".join(tree_all(OUTPUT)[:60]))
    return {"ok": not problems, "problems": problems, "text": "\n".join(notes), "odd": odd_things(a), "unchecked": unchecked}


def odd_things(a):
    """What the statement does not show: codes of another kind than in its sample, files that it does not name. Worth a question, not an error."""
    odd, samples = [], a.get("samples") or {}

    def codes(value):
        """Strings, items of a list, keys of a table."""
        if isinstance(value, str):
            return [value]
        return [v for v in value if isinstance(v, str)] if isinstance(value, (list, dict)) else []

    def walk(value, name):
        if isinstance(value, dict):
            for key, inner in value.items():
                if key in samples:
                    other = [c for c in codes(inner) if re.fullmatch(r"[A-Z]{2,}-[\w-]*\d[\w-]*", c) and not c.startswith(samples[key])]
                    if other:
                        odd.append(f"{name}: mẫu trong đề ghi mã \"{samples[key]}...\" cho \"{key}\", nhưng kết quả có {', '.join(other[:5])}. "
                                   f"Mẫu của đề là chuẩn: bỏ các mã này khỏi \"{key}\", các thay đổi đã làm vẫn giữ. "
                                   f"Chỉ để lại khi chính ĐỀ BÀI (không phải tài liệu kèm) có câu bảo ghi loại mã này vào báo cáo.")
                walk(inner, name)
        elif isinstance(value, list):
            for inner in value:
                walk(inner, name)

    outputs = [Path(n) for n in a.get("outputs", [])]
    for path in outputs:
        if samples and path.suffix.lower() == ".json" and path.is_file():
            try:
                walk(json.loads(path.read_text("utf-8")), str(path))
            except ValueError:
                pass
    if outputs and OUTPUT.exists():
        extra = [str(p) for p in OUTPUT.rglob("*") if p.is_file() and not any(p == o or o in p.parents for o in outputs)]
        if extra:
            odd.append(f"Tệp đề không nêu trong thư mục kết quả: {', '.join(extra[:8])}. Không được yêu cầu thì xóa.")
    return list(dict.fromkeys(odd))


def tree_all(root):
    return [f"{p.relative_to(root)} ({p.stat().st_size} B)" for p in sorted(Path(root).rglob("*")) if p.is_file()]


def checkpoint(a):
    folder = Path(tempfile.mkdtemp(dir=HOME, prefix="checkpoint-"))
    for name in a["outputs"]:
        path = Path(name)
        if not path.is_file() or not path.resolve().is_relative_to(OUTPUT.resolve()):
            return {"ok": False}
        target = folder / path.relative_to(OUTPUT)
        target.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(path, target)
    return {"ok": True, "folder": str(folder)}


def restore(a):
    folder = Path(a["folder"])
    if folder.parent != HOME or not folder.name.startswith("checkpoint-"):
        raise ValueError("checkpoint")
    for saved in folder.rglob("*"):
        if saved.is_file():
            dest = OUTPUT / saved.relative_to(folder)
            if not dest.resolve().is_relative_to(OUTPUT.resolve()):
                raise ValueError("output")
            dest.parent.mkdir(parents=True, exist_ok=True)
            with tempfile.NamedTemporaryFile(dir=dest.parent, delete=False) as tmp:
                path = Path(tmp.name)
            shutil.copy2(saved, path)
            os.replace(path, dest)
    return {"ok": True}


COMMANDS = {"checkpoint": checkpoint, "restore": restore, "look": cmd_look, "read": cmd_read, "http": cmd_http, "image": cmd_image, "pack": cmd_pack, "gui": cmd_gui, "aim": cmd_aim, "check": cmd_check}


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
