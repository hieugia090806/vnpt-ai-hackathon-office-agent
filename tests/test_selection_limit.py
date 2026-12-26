"""Selection bounds come from the request, never a candidate list or web page."""

import pytest
from brok_agent.planner import selection_limit
from tests.test_decisions import App, click, task, use


@pytest.mark.parametrize(
    "s,bound",
    [
        ("Chọn một phương án ưu tiên. Gửi từng mã, mỗi mã một lần.", 1),
        ("Chọn đúng hai yêu cầu hợp lệ.", 2),
        ("Phê duyệt tối đa 3 hồ sơ.", 3),
        ("Select exactly two records. Read back the selection.", 2),
        ("Bấm Duyệt đúng một dòng tốt nhất.", 1),
        ("Choose one candidate per group.", None),
        ("Chọn một người cho mỗi phòng.", None),
        ("Không chọn một người hai lần.", None),
        ("Chọn một người. Chọn hai người dự phòng.", None),
        ("Duyệt hồ sơ có điểm từ 3 trở lên.", None),
        ("Mỗi người chọn một mục.", None),
    ],
)
def test_count(s, bound):
    assert selection_limit(s) == bound


def post(entity, rev):
    return dict(url="/vote", data=dict(id=entity, rev=rev))


async def test_batch_overflow_and_revisions():
    a, s = App(), task("web")
    s.selection_limit = 2
    assert not (await use(a, s, reason="test", requests=[post("A", 1), post("B", 2), post("C", 3)])).ok
    assert a.posts == 0 and not s.writes
    assert (await use(a, s, reason="test", requests=[post("A", 1)])).ok
    assert (await use(a, s, reason="test", requests=[post("B", 2)])).ok
    assert not (await use(a, s, reason="test", requests=[post("C", 3)])).ok
    assert a.posts == 2


async def test_unknown_is_not_rejection():
    a, s = App(), task("web")
    s.selection_limit = 1
    s.selections["prior"] = "A"
    s.writes["prior"] = "unknown"
    assert not (await use(a, s, reason="review", requests=[post("B", 2)])).ok
    s.writes["prior"] = "rejected"
    assert (await use(a, s, reason="review", requests=[post("B", 2)])).ok
    assert a.posts == 1


async def test_gui_count_survives_frame_change():
    a, s = App(), task("screen")
    s.selection_limit = 1
    await use(a, s, **click())
    s.frame = "next"
    req = click()
    req["entity"] = "X-11"
    assert not (await use(a, s, **req)).ok
    assert a.clicks == 1
