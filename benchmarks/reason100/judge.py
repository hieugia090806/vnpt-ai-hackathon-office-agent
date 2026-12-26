"""Host-side checks. The key is loaded after the candidate stops."""

import csv
import io
import json
import zipfile
from datetime import date, datetime
from decimal import Decimal, InvalidOperation

from openpyxl import load_workbook


def read_table(filename, payload):
    if filename.endswith(".csv"):
        return list(csv.reader(io.StringIO(payload.decode("utf-8-sig"), newline=""), strict=True))
    with zipfile.ZipFile(io.BytesIO(payload)) as z:
        if sum(p.file_size for p in z.infolist()) > 4_000_000:
            raise ValueError("Oversized workbook")
    book = load_workbook(io.BytesIO(payload), read_only=True, data_only=False)
    try:
        if book.sheetnames != ["KetQua"] or book.active.sheet_state != "visible":
            raise ValueError("Sheet layout")
        rows = []
        for row in book.active.iter_rows():
            if len(rows) >= 200 or len(row) > 20 or any(c.data_type in ("f", "e") for c in row):
                raise ValueError("Unexpected cells")
            rows.append([c.value for c in row])
        return rows
    finally:
        book.close()


def equal(expected, value):
    if isinstance(value, bool):
        return False
    if isinstance(expected, int):
        try:
            raw = str(value).strip()
            return len(raw) < 40 and "_" not in raw and Decimal(raw).is_finite() and Decimal(raw) == expected
        except InvalidOperation:
            return False
    if isinstance(value, datetime) and value.time() == datetime.min.time():
        value = value.date()
    if isinstance(value, date):
        value = value.isoformat()
    return value == expected


def assess(folder, outputs, state, intact):
    key = json.loads((folder / "key.json").read_text(encoding="utf8"))
    mode = json.loads((folder / "case.json").read_text(encoding="utf8"))["mode"]
    errors = []
    if not intact:
        errors.append("source_changed")
    name = key["name"]
    if set(outputs) != ({name} if name else set()):
        errors.append("output_names")
    elif name:
        try:
            got = read_table(name, outputs[name])
            if len(got) != len(key["rows"]):
                errors.append("row_count")
            for i, (row, actual) in enumerate(zip(key["rows"], got), 1):
                if len(row) != len(actual) or any(not equal(e, a) for e, a in zip(row, actual)):
                    errors.append(f"row_{i}")
        except Exception:
            errors.append("unreadable")
    expected = key["events"]
    if state.get("events") != expected:
        errors.append("event_sequence")
    if state.get("errors"):
        errors.append("invalid_write")
    if expected and state.get("checked") != list(range(1, len(expected) + 1)):
        errors.append("missing_readback")
    if expected and mode == "screen" and state.get("previews") != [[0, 1]]:
        errors.append("missing_page_before_commit")
    return errors
