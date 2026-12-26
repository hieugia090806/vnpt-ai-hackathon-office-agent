"""Boundary tests independent of the synthetic task generator."""

from datetime import date
from types import SimpleNamespace

import pytest

from brok_agent.container import brok
from brok_agent.tools.decisions import evidence
from brok_agent.tools.web import signature
from tests.test_decisions import App, click, task, use


@pytest.mark.parametrize("raw", ["(−20)", "20--", "USD 1 VND", "−(20)", "+-20", "20 32", "1,00.9"])
def test_conflicting_amount(raw):
    with pytest.raises(ValueError):
        brok.amount(raw, "vi")


def test_bookkeeping_formats():
    assert brok.amount("₫ (1\u202f234)", "vi") == brok.amount("1.234- đ", "vi") == -1234
    assert brok.amount("(USD 1,234.50)", "en") == -1234.5
    assert brok.office_date("Ngày 29 tháng 2 năm 2028") == date(2028, 2, 29)
    assert brok.office_date("2028/02/29 00:15") == date(2028, 2, 29)
    with pytest.raises(ValueError):
        brok.office_date("01 - 05 - 2028")
    with pytest.raises(ValueError):
        brok.office_date("2028/02/29 25:01:00")


def test_key_collapse_never_overwrites():
    with pytest.raises(ValueError):
        brok.index_rows([dict(city="Huế A"), dict(city="Huế\xa0 A\u200b")], ["city"])


@pytest.mark.parametrize("mask", ["0.000", "00%", "000;[Red]-000", "00/00", "0.00E+00"])
def test_skip_non_id_formats(mask):
    assert brok.cell_text(SimpleNamespace(value=2, number_format=mask, font=None, comment=None)) == "2"


def test_query_canonicalization():
    def sig(q):
        return signature({"url": "/send?" + q, "data": {"x": 0}})

    assert sig("x=1&a=2&x=3") == sig("%61=2&x=1&x=3#fragment")
    assert sig("x=1&a=2&x=3") != sig("a=2&x=3&x=1")
    assert sig("a=1") != sig("a=1&b=")
    assert sig("a=%FF") != sig("a=%FE")


def confirm(buttons):
    src = (
        "<form method=post action=/ok><input type=hidden name=id value=23>"
        "<input type=hidden name=token value=t>" + buttons + "</form>"
    )
    return brok.confirmation(brok.compact(src), {"data": {"id": "23"}}, "http://foo.local/select")


@pytest.mark.parametrize(
    "buttons",
    [
        "<button name=op value=cancel>Confirm</button>",
        "<button disabled>OK</button>",
        "<button>Confirm</button><button>OK</button>",
        '<button formaction="//external.test">OK</button>',
        "<button name=id value=yes>Đồng ý</button>",
        "<button>Confirm deletion</button>",
    ],
)
def test_unsafe_confirmations(buttons):
    assert confirm(buttons) is None


def test_named_submission():
    result = confirm(
        "<button name=op value=yes><b>Confirm</b></button><button name=op value=no>Cancel</button>"
    )
    assert result["data"] == {"id": "23", "token": "t", "op": "yes"}


def test_unclosed_grouped_table():
    p = brok.compact(
        "<table><thead><tr><th rowspan=2>ID<th colspan=2>Details<tr><th>State<th>Age</thead>"
        "<tbody><tr><td>092<td>Open<td>1<tr><td>892<td>Paid<td>2</table>"
    )
    assert p.tables == [[["ID", "State", "Age"], ["092", "Open", "1"], ["892", "Paid", "2"]]]


def test_readback_refuses_incomplete_results():
    for raw in ['{"data":{"items":[],"next":"page2"}}', '{"data":[],"items":[]}']:
        assert brok.read_records(None, "application/json", raw) == {"truncated": True}
    assert not evidence([{"Mã hóa đơn": "A2", "Mã giao dịch": "A1", "Trạng thái": "OK"}], "A2", "OK")


async def test_frame_change_does_not_erase_write():
    app, state = App(), task("screen")
    await use(app, state, **click())
    state.frame = "refreshed"
    await use(app, state, **click())
    assert app.clicks == 1
