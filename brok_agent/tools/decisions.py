"""Evaluate declared decision boundaries and match observations by named columns."""

import operator
import re
import unicodedata
from datetime import date

from ..container.brok import amount

OPS = {"<": operator.lt, "<=": operator.le, ">": operator.gt, ">=": operator.ge, "==": operator.eq, "!=": operator.ne}
KINDS = ["vi", "en", "number", "date"]
CHECKS = {
    "type": "array",
    "minItems": 1,
    "description": "Các điều kiện phải đúng cho hành động này. Tiền ghi theo vi/en, ngày YYYY-MM-DD.",
    "items": {
        "type": "object",
        "required": ["kind", "left", "op", "right"],
        "properties": {
            "kind": {"type": "string", "enum": KINDS},
            "op": {"type": "string", "enum": list(OPS)},
            "left": {"type": "string"},
            "right": {"type": "string"},
        },
    },
}


def value(raw, kind):
    if not isinstance(raw, str) or len(raw) > 128:
        raise ValueError
    if kind == "date":
        if not re.fullmatch(r"[0-9]{4}-[0-9]{2}-[0-9]{2}", raw):
            raise ValueError
        return date.fromisoformat(raw)
    return amount(raw, None if kind == "number" else kind)


def guard(checks):
    """Caller supplies the applicable predicates after resolving exceptions."""
    if not isinstance(checks, list) or not checks:
        return "checks cần danh sách điều kiện."
    for n, check in enumerate(checks, 1):
        try:
            kind = check["kind"]
            if kind not in KINDS:
                raise ValueError
            units = set()
            for operand in (check["left"], check["right"]):
                if re.search(r"VND|₫|đ", operand, re.I):
                    units.add("VND")
                if re.search(r"USD|\$", operand, re.I):
                    units.add("USD")
            if len(units) > 1:
                raise ValueError
            if not OPS[check["op"]](value(check["left"], kind), value(check["right"], kind)):
                return f"Điều kiện {n} sai. Kiểm tra lại ngưỡng, ngoại lệ và quyết định."
        except (KeyError, TypeError, ValueError):
            return f"Điều kiện {n} thiếu, mơ hồ hoặc sai định dạng. Đối chiếu nguồn."
    return ""


def clean(text):
    return unicodedata.normalize("NFC", " ".join(str(text).split()))


def label(text):
    return clean(text).casefold()


IDS = {"id", "ref", "reference", "code", "mã", "mã đơn", "mã phiếu", "mã yêu cầu", "mã hồ sơ",
       "mã hóa đơn", "mã hoá đơn", "mã giao dịch", "mã chứng từ", "mã đơn hàng", "ticket", "order id"}
STATES = {"status", "state", "decision", "trạng thái", "tình trạng", "quyết định"}


def column(row, field, aliases):
    names = {label(field)} if field else aliases
    hits = [name for name in row if label(name) in names]
    return hits[0] if len(hits) == 1 else None


def matching_rows(records, entity, id_field=""):
    hits = []
    for row in records:
        id_key = column(row, id_field, IDS)
        if id_key is not None and clean(row[id_key]) == clean(entity):
            hits.append((row, id_key))
    return hits


def evidence(records, entity, expected, field="", id_field=""):
    """Never use a note, substring, or second record to complete a match."""
    if not clean(entity) or not clean(expected) or label(entity) == label(expected):
        return
    hits = matching_rows(records, entity, id_field)
    if len(hits) != 1:
        return
    row, id_key = hits[0]
    status = column(row, field, STATES)
    if label(status) in {"note", "notes", "comment", "comments", "ghi chú", "mô tả"}:
        return
    if status and status != id_key and clean(row[status]) == clean(expected):
        return f"{id_key}={clean(entity)} | {status}={clean(expected)}"


def table_records(transcript):
    """Only read complete, contiguous, labelled OCR tables on each screen."""
    headers = []
    for line in transcript.splitlines():
        if "|" not in line:
            headers = []
            continue
        cells = [clean(cell) for cell in line.strip().strip("|").split("|")]
        if all(re.fullmatch(r":?-+:?", cell) for cell in cells):
            continue
        if not headers:
            if len(cells) == len(set(map(label, cells))) and all(cells):
                headers = cells
        elif len(cells) != len(headers):
            headers = []
        elif cells != headers and not any("[mờ]" in label(cell) for cell in cells):
            yield dict(zip(headers, cells))
