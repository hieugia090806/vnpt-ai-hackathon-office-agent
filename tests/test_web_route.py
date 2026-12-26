import pytest
from brok_agent.container import brok
from brok_agent.tools.web import remember_routes, duplicate_reads
from tests.test_decisions import App, task, use

SOURCE = "http://internal.local/reports/list"
FORM = """<form action="../apply" method="POST">
<input type=hidden name=version value=PRIVATE>
<input name=ref><button>Submit</button></form>"""


@pytest.mark.parametrize(
    "source",
    [
        FORM + FORM,
        FORM.replace("../apply", ""),
        FORM.replace("../apply", "//other.example"),
        FORM.replace("<button>", '<button formaction="/other">'),
    ],
)
def test_ambiguous_form_is_not_a_route(source):
    assert not brok.post_routes(brok.compact(source), SOURCE)


async def test_wrong_post_url_cannot_release_partial_batch():
    state = task("web")
    app = App()
    state.origin = SOURCE
    route = brok.post_routes(brok.compact(FORM), SOURCE)
    assert route == {"fields": ["ref", "version"], "action": "http://internal.local/apply"}
    remember_routes(state, [{"form_page": SOURCE, "form_route": route}])
    data = dict(ref="N7", version="v2")
    bad = dict(url="/reports/list", data=data)
    good = dict(url="/apply", data=data)
    outcome = await use(app, state, requests=[good, bad], reason="apply")
    assert not outcome.ok and "/apply" in outcome.text and not app.posts
    assert not state.writes and not state.held
    assert (await use(app, state, requests=[good], reason="apply")).ok
    assert app.posts == 1
    remember_routes(state, [{"form_page": SOURCE, "form_route": {}}])
    assert not state.form_routes
    assert (await use(app, state, requests=[bad], reason="revised form")).ok


@pytest.mark.parametrize(
    "request_data",
    [
        {"url": "/other"},
        {"method": "POST", "url": "/reports/list"},
        {"method": "GET", "url": "/reports/list", "data": {"id": "B"}},
        {"method": "GET", "url": "/reports/list", "checks": [{}]},
        {"method": "GET", "url": "/reports/list?p=2"},
    ],
)
def test_mixed_readback(request_data):
    assert not duplicate_reads(SOURCE, [request_data], [{"url": SOURCE}])


def test_absorb_only_redundant_get():
    assert duplicate_reads(SOURCE, [{"url": "/reports/list", "method": "GET"}], [{"url": SOURCE}])
