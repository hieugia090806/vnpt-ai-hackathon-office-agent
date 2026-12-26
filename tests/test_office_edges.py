"""Boundary controls for the six workflow families, independent of their fixture values."""

from datetime import date
from xml.etree import ElementTree

import openpyxl
import pytest

from brok_agent.checker import single_sheets
from brok_agent.container import brok
from brok_agent.tools.screen import COMMITTING
from brok_agent.tools.web import signature


def test_row_groups_and_combined_spans():
    source = """<table><tbody><tr><td>A</td><td rowspan="0">B</td><td colspan="2">C</td></tr>
    <tr><td>D</td><td>E</td><td>F</td></tr></tbody>
    <tbody><tr><td>G</td><td>H</td></tr></tbody></table>"""
    table = brok.compact(source).tables[0]
    assert table == [["A", "B", "C", ""], ["D", "B", "E", "F"], ["G", "H"]]


def test_duplicate_from_span_cannot_pass_readback():
    from brok_agent.tools.decisions import evidence

    view = brok.compact("""<table><tr><th>ID</th><th>Status</th></tr>
    <tr><td rowspan=2>A</td><td>Paid</td></tr><tr><td>Pending</td></tr></table>""")
    records = brok.read_records(view, "text/html", "")["records"]
    assert not evidence(records, "A", "Paid")


def test_excessive_expansion():
    with pytest.raises(ValueError):
        brok.compact("<table><tr><td colspan=999999>Q</td></tr></table>")


@pytest.mark.parametrize(
    "value,mask,expected",
    [
        (8, "0000", "0008"),
        (0, "0000", "0000"),
        (8, "00.00", "8"),
        (8, "0%", "8"),
        (-8, "0000", "-8"),
        (8.75, "0000", "8.75"),
        (12345, "000", "12345"),
        ("08", "0000", '"08"'),
    ],
)
def test_visible_ids(value, mask, expected):
    c = openpyxl.Workbook().active["A1"]
    c.value = value
    c.number_format = mask
    assert brok.cell_text(c).split()[0] == expected
    assert c.value == value


def test_single_sheet_scope():
    a, b = "/app/output/a.xlsx", "/app/output/b.xlsx"
    assert single_sheets(f"Tạo {a} chỉ gồm sheet “Kho mới”. Giữ nguyên {b}.", [a, b]) == {a: "Kho mới"}
    assert single_sheets(f'Write {b} with a single sheet named "Orders".', [a, b]) == {b: "Orders"}
    assert single_sheets(f"Đổi nội dung sheet “Kho mới” của {a}.", [a]) == {}
    assert single_sheets(f"{a} chỉ có sheet “A”. {a} chỉ có sheet “B”.", [a]) == {}


def test_single_sheet_required_and_default(tmp_path, monkeypatch):
    home = tmp_path / "home"
    home.mkdir()
    app = tmp_path / "app"
    app.mkdir()
    out = app / "output"
    out.mkdir()
    for name, path in (("HOME", home), ("APP", app), ("OUTPUT", out)):
        monkeypatch.setattr(brok, name, path)
    b = openpyxl.Workbook()
    b.active.title = "Source"
    b.active.append(["A"])
    b.save(app / "report.xlsx")
    import json

    (home / "goc.json").write_text(json.dumps(brok.snapshot()))
    target = str(out / "report.xlsx")
    b.active.title = "Orders"
    b.save(target)

    def check(title):
        return brok.cmd_check({"outputs": [target], "single_sheets": {target: title} if title else {}})[
            "problems"
        ]

    assert check(None)
    assert not check("Orders")
    assert check("Wrong")
    b.create_sheet("extra")
    b.save(target)
    assert check("Orders")


@pytest.mark.parametrize("value", ["03.04.2026", "03-04-2026", "03/04/2026"])
def test_ambiguous_days(value):
    with pytest.raises(ValueError):
        brok.office_date(value)
    assert brok.office_date(value, "dmy") == date(2026, 4, 3)
    assert brok.office_date(value, "mdy") == date(2026, 3, 4)


@pytest.mark.parametrize("value", ["31.04.2026", "29-02-2025", "01-03/2026", None, 44913])
def test_invalid_days(value):
    with pytest.raises(ValueError):
        brok.office_date(value, "dmy")


def test_docx_retains_revisions_without_merging_limits():
    node = ElementTree.fromstring("""<w:p xmlns:w="http://schemas.openxmlformats.org/wordprocessingml/2006/main">
    <w:del><w:r><w:t>25</w:t></w:r></w:del><w:ins><w:r><w:t>50</w:t></w:r></w:ins>
    <w:moveFrom><w:r><w:t>OLD</w:t></w:r></w:moveFrom><w:moveTo><w:r><w:t>NEW</w:t></w:r></w:moveTo></w:p>""")
    assert brok.docx_paragraph(node) == "~~25~~50~~OLD~~NEW"


@pytest.mark.parametrize("caption", ["Hoàn tiền", "Thanh toán ngay", "Pay now", "Refund order", "Chuyển tiền"])
def test_implicit_write(caption):
    assert COMMITTING.search(caption)


@pytest.mark.parametrize("caption", ["Xem thanh toán", "Payment history", "Refunds", "Transferable", "Ghi chú"])
def test_navigation(caption):
    assert not COMMITTING.search(caption)


def test_wire_equivalence_does_not_merge_distinct_writes():
    def key(data, kind="data", path="/orders"):
        return signature({"url": path, kind: data})

    assert key({"id": 12, "v": 1}) == key({"v": "1", "id": ["12"]})
    assert key({"id": 12}) != key({"id": "012"})
    assert key({"id": 12}, "json") != key({"id": "12"}, "json")
    assert key({"id": "12"}) != key({"id": "12"}, "json")
    assert key({"id": [1, 2]}) != key({"id": [2, 1]})
    assert key({"id": 1}) != key({"id": 1}, path="/other")
    assert key({"v": ""}) != key({})
