import pytest

from brok_agent.compare import wrong_comparisons

from .conftest import answer
from .test_agent import PASS, PLAN, WRITE, make_run  # noqa: F401


@pytest.mark.parametrize("text", ["ngày đặt 28.11 < hiệu lực 31.10–17.12", "26/11 < ngày bắt đầu 31/10", "26.11.2026 < 31.10.2026", "2026-11-28 <= 2026-10-31",
                                  "1.200.000 > 5.000.000"])
def test_wrong(text):
    assert len(wrong_comparisons(text)) == 1


@pytest.mark.parametrize("text", ["28.11 > 31.10", "15/01/2026 < 03/12/2026", "13.000.000đ ≤ 15", "`2024-09-15` -> `2024-09-26`", "2024-09-26 => 2024-09-15",
                                  "15% x 4.400.000 = 660.000 <= 660.000", "4.500.000 + 1.000.000 > 5.200.000", "v1.2 < 3", ""])
def test_right_or_unclear(text):
    assert wrong_comparisons(text) == []


async def test_a_wrong_comparison_stops_the_finish_once(make_run, environment):  # noqa: F811
    done = ("finish", {"summary": "từ chối vì đặt 28.11 < ngày bắt đầu 31.10"})
    run, client = await make_run(PLAN, answer("", WRITE), answer("", done), answer("", done), PASS)
    await run.go()
    assert run.ended == "xong"
    assert "SO SÁNH SAI" in run.log.path.read_text()
