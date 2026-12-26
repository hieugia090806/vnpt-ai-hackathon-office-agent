"""The host supplies an instruction only for a single output. Unknown orders stay undecided."""

import json
import openpyxl
import pytest
from brok_agent.container import brok


@pytest.mark.parametrize(
    "hint",
    [
        "Sắp theo số đơn giảm dần rồi mã tăng.",
        "Sort by so_don DESC, id ASC.",
        "Xuất bảng, số đơn hợp lệ giảm rồi mã tăng.",
    ],
)
def test_numeric_inversion(hint):
    rows = [["ma", "so_don"], ["T1", "2"], ["T2", "10"]]
    assert "Dòng 2 và 3" in brok.table_order(hint, rows)
    assert not brok.table_order(hint, [rows[0], rows[2], rows[1]])


@pytest.mark.parametrize(
    "hint",
    [
        "Không sắp theo số đơn giảm dần.",
        "Sắp theo chi nhánh tăng rồi số đơn giảm.",
        "Sắp theo số đơn giảm trong từng nhóm.",
        "Số đơn giảm 10% so với kỳ trước.",
        "Sort by another field descending.",
        "Sắp theo số đơn giảm. Sắp theo mã tăng.",
    ],
)
def test_no_global_order_assumed(hint):
    assert not brok.table_order(hint, [["ma", "so_don"], ["T1", 2], ["T2", 10]])


@pytest.mark.parametrize("v", ["1,200", "0009", "=SUM(C1:C3)", None, "unknown"])
def test_skip_columns_with_unclear_types(v):
    assert not brok.table_order("Sort by net descending", [["net"], [5], [9], [v]])


@pytest.mark.parametrize("suffix", ["csv", "xlsx"])
def test_checker_reports_order_without_modifying_files(tmp_path, monkeypatch, suffix):
    monkeypatch.setattr(brok, "HOME", tmp_path)
    monkeypatch.setattr(brok, "OUTPUT", tmp_path / "out")
    monkeypatch.setattr(brok, "snapshot", lambda: {})
    (tmp_path / "goc.json").write_text(json.dumps({}))
    target = tmp_path / f"report.{suffix}"
    if suffix == "csv":
        target.write_text("code,cost\nX1,27\nX2,40\n")
    else:
        book = openpyxl.Workbook()
        for row in [["code", "cost"], ["X1", 27], ["X2", 40]]:
            book.active.append(row)
        book.save(target)
    before = target.read_bytes()
    result = brok.cmd_check({"outputs": [str(target)], "order_hint": "Sort by cost descending."})
    assert not result["ok"] and "Dòng 2 và 3" in result["problems"][0]
    assert target.read_bytes() == before
