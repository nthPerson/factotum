"""Task stats 2, Task 4: the staleness reminder (§14). Stale when the last Publish is old AND its numbers changed; at once when
a highlight on it was withdrawn or a project named on it is no longer detail; one push per episode; never before a Publish,
without a folder or switched off; the brief's line. Every name is made up; nothing is sent (stand-ins)."""
import json
import re
import sqlite3
from datetime import date, datetime, timedelta, timezone

import pytest

import public_world as PW
import stats_world as W
from factotum import config as C, definitions, scheduler, stats_publish as SPub, webpush
from factotum.db import get_settings, set_setting
from test_publish_routes import folder_of, grow_more, make, publish, token

A_HIGHLIGHT = "Raised beds rebuilt with care"


class Push:
    def __init__(self, sent=1, ntfy="m1"):
        self.app, self.ntfy, self.sent, self.ntfy_id = [], [], sent, ntfy

    def device(self, conn, cfg, notice):
        self.app.append(notice)
        return {"sent": self.sent, "devices": 1}

    def push(self, cfg, title, body, **kw):
        self.ntfy.append((title, body, kw))
        return self.ntfy_id


def today_of(c):
    return definitions.today(c)


def published(conn, cfg, tmp_path, *, highlight=False, **kw):
    app, client, c = make(conn, cfg, tmp_path, **kw)
    ids = {r[0]: r[1] for r in conn.execute("SELECT name, id FROM tasks")}
    if highlight:
        tid = ids[PW.MARKERS["name_a_step_a"]]
        conn.execute("INSERT INTO highlights (task_id, state, text, public_at, rev) VALUES (?, 'approved', ?, ?, 1)",
                     (tid, A_HIGHLIGHT, W.at("2026-11-25")))
        conn.commit()
    assert publish(client, token(client)).status_code == 200
    if highlight:
        tree = json.loads(conn.execute("SELECT bundle_json FROM stats_publishes").fetchone()[0])
        assert A_HIGHLIGHT in json.dumps(tree)
    C.set_(c, "notify.provider", "both")
    return app, client, c


def age(conn, days):
    pub = get_settings(conn)[SPub.PUBLISHED_KEY]
    pub["at"] = (datetime.now(timezone.utc) - timedelta(days=days)).replace(microsecond=0).isoformat()
    set_setting(conn, SPub.PUBLISHED_KEY, pub)
    conn.commit()


def test_age_and_change_are_both_needed(conn, cfg, tmp_path):
    app, client, c = published(conn, cfg, tmp_path)
    t = today_of(c)
    assert SPub.stale(conn, c, t) is None
    age(conn, 40)
    assert SPub.stale(conn, c, t) is None                                 # old, the same numbers
    grow_more(conn, c)
    assert SPub.stale(conn, c, t) == {"days": 40, "why": "changed"}
    age(conn, 10)
    assert SPub.stale(conn, c, t) is None                                 # changed, not old enough


def test_stale_at_once_after_a_withdraw_or_an_unnamed_project(conn, cfg, tmp_path):
    app, client, c = published(conn, cfg, tmp_path, highlight=True)
    t = today_of(c)
    assert SPub.stale(conn, c, t) is None
    conn.execute("UPDATE highlights SET public_at = NULL")
    conn.commit()
    assert SPub.stale(conn, c, t)["why"] == "withdrawn"
    conn.execute("UPDATE highlights SET public_at = ?", (W.at("2026-11-25"),))
    conn.commit()
    assert SPub.stale(conn, c, t) is None
    c2 = PW.set_public(c, PW.A, "aggregate")
    assert SPub.stale(conn, c2, t)["why"] == "unnamed"


def test_one_push_per_episode_and_later(conn, cfg, tmp_path):
    app, client, c = published(conn, cfg, tmp_path)
    t = today_of(c)
    age(conn, 40)
    grow_more(conn, c)
    p = Push()
    out = SPub.stale_job(conn, c, t, device_push=p.device, push=p.push)
    assert out == "public work record stale (changed, 40 days): told by app, ntfy" and len(p.app) == 1 and len(p.ntfy) == 1
    assert SPub.stale_job(conn, c, t, device_push=p.device, push=p.push) is None
    assert SPub.stale_job(conn, c, t + timedelta(days=3), device_push=p.device, push=p.push) is None
    grow_more(conn, c, n=20)                                              # moved again, but not another stale_days on
    assert SPub.stale_job(conn, c, t + timedelta(days=3), device_push=p.device, push=p.push) is None
    assert SPub.stale_job(conn, c, t + timedelta(days=31), device_push=p.device, push=p.push) is not None
    assert len(p.app) == 2
    SPub.later(conn, c, t + timedelta(days=31))
    conn.commit()
    assert get_settings(conn)[SPub.TOLD_KEY]["until"] == (t + timedelta(days=61)).isoformat()
    grow_more(conn, c, n=25)
    assert SPub.stale_job(conn, c, t + timedelta(days=40), device_push=p.device, push=p.push) is None   # put off until t + 61
    assert SPub.brief_line(conn, c, t + timedelta(days=40)) is None       # the brief's line too
    assert SPub.stale_job(conn, c, t + timedelta(days=62), device_push=p.device, push=p.push) is not None
    assert len(p.app) == 3
    r = client.post("/api/stats/public/later", json={})
    assert r.status_code == 200 and r.json()["later"] is True
    assert publish(client, token(client)).status_code == 200              # a new Publish ends the episode
    assert SPub.TOLD_KEY not in get_settings(conn)


def test_never_before_a_publish_or_without_a_folder_or_switched_off(conn, cfg, tmp_path):
    app, client, c = make(conn, cfg, tmp_path)
    p = Push()
    t = today_of(c)
    assert SPub.stale(conn, c, t) is None
    assert SPub.stale_job(conn, c, t, device_push=p.device, push=p.push) is None
    assert publish(client, token(client)).status_code == 200
    age(conn, 40)
    grow_more(conn, c)
    off = json.loads(json.dumps(c))
    C.set_(off, "stats.publish.remind", False)
    assert SPub.stale_job(conn, off, t, device_push=p.device, push=p.push) is None
    gone = json.loads(json.dumps(c))
    gone["stats"]["publish"].pop("folder")
    assert SPub.stale_job(conn, gone, t, device_push=p.device, push=p.push) is None
    assert p.app == [] and p.ntfy == []
    assert SPub.TOLD_KEY not in get_settings(conn)
    assert C.DEFAULTS["stats.publish.remind"] is True and C.value({}, "stats.publish.remind") is True
    assert C.DEFAULTS["stats.publish.stale_days"] == 30 and C.MINIMA["stats.publish.stale_days"] == 7
    for k in ("stats.publish.remind", "stats.publish.stale_days"):
        assert k in C.SETTINGS_KEYS and k not in C.PAID_SWITCHES and k not in C.ON_WHEN_NEW


def test_unnamed_work_makes_it_stale(conn, cfg, tmp_path):
    app, client, c = published(conn, cfg, tmp_path)
    age(conn, 40)
    res = W._act(conn, c, [{"op": "create", "fields": {"name": f"Bench work {i}", "project": PW.B, "effort": "S"}} for i in range(15)],
                 "ui", "2026-11-25", hh=9)
    W._act(conn, c, [{"op": "done", "task_id": i} for i in res["created"]], "ui", "2026-11-25", hh=10)
    conn.commit()
    assert SPub.stale(conn, c, today_of(c)) == {"days": 40, "why": "changed"}


def test_the_push_tag_is_stats_and_passes_topic_re(conn, cfg, tmp_path):
    app, client, c = published(conn, cfg, tmp_path)
    age(conn, 40)
    grow_more(conn, c)
    p = Push()
    SPub.stale_job(conn, c, today_of(c), device_push=p.device, push=p.push)
    assert p.app == [{"title": "Your public work record", "body": "It is 40 days old and its numbers have changed. Tap to preview it.",
                      "path": "/stats/publish", "tag": "stats", "actions": [], "urgency": "normal", "ttl": 86400}]
    assert webpush.TOPIC_RE.fullmatch(p.app[0]["tag"])
    assert p.ntfy == [("Your public work record", "It is 40 days old and its numbers have changed. Tap to preview it.", {"click": None})]
    # nothing delivered: said honestly, and the episode still told once
    conn.execute("DELETE FROM settings WHERE key = ?", (SPub.TOLD_KEY,))
    conn.commit()
    quiet = Push(sent=0, ntfy=None)
    out = SPub.stale_job(conn, c, today_of(c), device_push=quiet.device, push=quiet.push)
    assert out == ("nothing delivered: the app has no device that took it; ntfy is off or has no topic "
                   "(public work record stale, changed, 40 days)")
    C.set_(c, "notify.ntfy.tap_opens_app", True)
    conn.execute("DELETE FROM settings WHERE key = ?", (SPub.TOLD_KEY,))
    conn.commit()
    SPub.stale_job(conn, c, today_of(c), device_push=p.device, push=p.push)
    assert p.ntfy[-1][2] == {"click": str(C.get(c, "server.public_url")).rstrip("/") + "/stats/publish"}


def test_the_brief_line_verbatim(conn, cfg, tmp_path):
    from factotum import brief
    app, client, c = published(conn, cfg, tmp_path)
    t = today_of(c)
    assert SPub.brief_line(conn, c, t) is None
    age(conn, 34)
    grow_more(conn, c)
    SPub.stale_job(conn, c, t, device_push=Push().device, push=Push().push)
    link = str(C.get(c, "server.public_url")).rstrip("/") + "/stats/publish"
    want = f"Your public work record is 34 days old and its numbers have changed. Preview it: {link}."
    assert SPub.brief_line(conn, c, t) == want
    b = brief.build(conn, c, t)
    assert want in b["text"] and "Your public work record is 34 days old" in b["html"]
    for v in SPub.WORDS.values():
        assert not re.search(r"worked|logged|spent|weekend|day off|working week|blocked|dependenc|verified|accurate", v, re.I), v


def test_the_job_commits(conn, cfg, tmp_path):
    app, client, c = published(conn, cfg, tmp_path)
    age(conn, 40)
    grow_more(conn, c)
    SPub.stale_job(conn, c, today_of(c), device_push=Push().device, push=Push().push)
    assert not conn.in_transaction
    other = sqlite3.connect(tmp_path / "t.db")
    try:
        told = json.loads(other.execute("SELECT value_json FROM settings WHERE key = ?", (SPub.TOLD_KEY,)).fetchone()[0])
    finally:
        other.close()
    pub = get_settings(conn)[SPub.PUBLISHED_KEY]
    assert told["sha"] == pub["sha"] and set(told) == {"sha", "fp", "at"}
    src = (scheduler.__file__)
    text = open(src, encoding="utf-8").read()
    assert re.search(r'self\._daily\("stats_stale", C\.get\(ecfg, "notify\.review_time", "19:30"\)', text)


def test_the_brief_line_ends_when_the_page_is_no_longer_stale(conn, cfg, tmp_path):
    """Fix round 1: the line shows only while the page stays stale; a withdrawn highlight approved again ends it."""
    app, client, c = published(conn, cfg, tmp_path, highlight=True)
    t = today_of(c)
    conn.execute("UPDATE highlights SET public_at = NULL")
    conn.commit()
    assert SPub.stale_job(conn, c, t, device_push=Push().device, push=Push().push) is not None
    assert SPub.brief_line(conn, c, t) is not None
    conn.execute("UPDATE highlights SET public_at = ?", (W.at("2026-11-25"),))
    conn.commit()
    assert SPub.stale(conn, c, t) is None and SPub.brief_line(conn, c, t) is None


def test_the_overview_builds_nothing_and_reads_no_folder_file(conn, cfg, tmp_path, monkeypatch):
    """The fix pass, item 4: GET /api/settings' `stats_public` (the overview, every app start) with a Publish older than
    stale_days builds no bundle and reads no file of the folder; it says `changed` as the daily job last found it (the told
    row of this published hash), and `withdrawn` at once as before."""
    app, client, c = published(conn, cfg, tmp_path, highlight=True)
    t = today_of(c)
    age(conn, 40)
    grow_more(conn, c)
    monkeypatch.setattr(SPub.SP, "bundle", lambda *a, **k: pytest.fail("built a bundle"))
    monkeypatch.setattr(SPub, "_open_dir", lambda *a, **k: pytest.fail("opened the folder"))
    o = SPub.overview(conn, c, t)
    assert o["stale"] is None and o["folder"] == {"set": True, "label": "my site", "problem": None}
    assert client.get("/api/settings").json()["stats_public"]["stale"] is None
    pub = get_settings(conn)[SPub.PUBLISHED_KEY]
    set_setting(conn, SPub.TOLD_KEY, {"sha": pub["sha"], "fp": "f" * 64, "at": pub["at"]})      # what the daily job found
    conn.commit()
    assert SPub.overview(conn, c, t)["stale"] == {"days": 40, "why": "changed"}
    set_setting(conn, SPub.TOLD_KEY, {"sha": pub["sha"], "fp": pub["fp"], "at": pub["at"]})     # the job found the same numbers
    conn.commit()
    assert SPub.overview(conn, c, t)["stale"] is None
    conn.execute("UPDATE highlights SET public_at = NULL")
    conn.commit()
    assert SPub.overview(conn, c, t)["stale"]["why"] == "withdrawn"
    age(conn, 2)
    set_setting(conn, SPub.TOLD_KEY, {"sha": pub["sha"], "fp": "f" * 64, "at": pub["at"]})
    conn.execute("UPDATE highlights SET public_at = ?", (W.at("2026-11-25"),))
    conn.commit()
    assert SPub.overview(conn, c, t)["stale"] is None                                         # not old enough
