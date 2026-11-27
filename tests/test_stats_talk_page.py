"""Task stats stage 1v, Task 5: Talk and the stack on the Stats tab (design §9.1.8).

`stats` joins `ALOUD_TALK_TABS`, so Talk is drawn there and a session in Assist mode keeps its stack beside the tab; a session
in Review mode draws neither (the MODE rule). Talk started on Stats brings no row into focus: a row left open on Today
(`ui.open`) is not the owner's subject there, so the start names the tab and no task, and the session listens with nothing in
focus. Both are edits of the frozen controller, declared in `tests/test_aloud_page_parity.py`'s `EQUIVALENT` (no Review aloud
script presses Talk or visits the Stats tab) and run here, on the controller cut by `tests/test_aloud_page.py`'s rule with
`tests/test_assist_page.py`'s stubs. The server already takes a start from `stats` (`api.PAGE_TABS`); the last test holds it."""
from test_assist_api import _days, _row, _start, client      # noqa: F401  (the fixtures, used by name below)
from test_assist_page import _run7


def test_talk_and_the_stack_are_drawn_on_stats():
    r = _run7(r"""
aloud.info = Object.assign({}, INFO_A); ui.tab = 'stats'; out.talk = aloudTalkHtml();
await talk({ tab: 'stats' }); aloudBar(); out.start = post('/api/aloud/start').slice(-1)[0]; out.mode = aloudMode();
out.stack = aloudStack() !== ''; out.html = assistEl.innerHTML; out.hidden = assistEl.hidden; out.on = bodyCls.has('assist-on');
out.liveTalk = aloudTalkHtml(); await aloudStop('stopped');
await reviewAloud(); ui.tab = 'stats'; aloudBar(); out.review = { talk: aloudTalkHtml(), stack: aloudStack(), mode: aloudMode() };
await aloudStop('stopped'); aloud.info = Object.assign({}, INFO_A); out.offTalk = aloudTalkHtml();
""")
    assert 'data-aloud="talk"' in r["talk"] and ">Talk<" in r["talk"]
    assert r["start"] == {"device": "Chrome on Linux", "mode": "assist", "tab": "stats"} and r["mode"] == "assist"
    assert r["stack"] is True and r["hidden"] is False and r["on"] is True
    assert "List · overdue" in r["html"] and "heard 1" in r["html"] and "said 1" in r["html"]      # the list and the exchange
    assert r["liveTalk"] == ""                                                                     # nothing offers Talk while it talks
    assert r["review"] == {"talk": "", "stack": "", "mode": "review"}
    assert 'data-aloud="talk"' in r["offTalk"]                                                     # back once the session ended


def test_talk_on_stats_brings_no_row_into_focus():
    r = _run7(r"""
await talk({ open: [7] }); out.today = post('/api/aloud/start').slice(-1)[0]; await aloudStop('stopped');
const s0 = speaks().length, b0 = blobs().length;
await talk({ open: [7], tab: 'stats' }); out.stats = post('/api/aloud/start').slice(-1)[0];
out.state = aloud.state; out.focus = aloud.focus; out.speaks = speaks().length - s0; out.blobs = blobs().length - b0;
await aloudStop('stopped');
await talk({ page: 5, tab: 'stats' }); out.page = post('/api/aloud/start').slice(-1)[0]; await aloudStop('stopped');
""")
    assert r["today"] == {"device": "Chrome on Linux", "mode": "assist", "tab": "today", "task_id": 7}
    assert r["stats"] == {"device": "Chrome on Linux", "mode": "assist", "tab": "stats"}
    assert r["state"] == "listening" and r["focus"] is None and r["speaks"] == 0 and r["blobs"] == 0
    assert r["page"] == {"device": "Chrome on Linux", "mode": "assist", "tab": "stats", "task_id": 5}      # a task page still is


def test_the_server_takes_a_start_on_stats(client):      # noqa: F811
    r = _start(client, mode="assist", tab="stats")
    a = r.json()
    assert r.status_code == 200 and isinstance(a.get("page_token"), str)
    row = _row(client, a["session"]["id"])
    assert row["assist_ok"] == 1 and row["mode"] == "assist"
    bad = client.post("/api/aloud/start", json={"device": "Desk", "mode": "assist", "tab": "nowhere"})
    assert bad.status_code == 400                                                                  # the tab is checked, and stats passes it
