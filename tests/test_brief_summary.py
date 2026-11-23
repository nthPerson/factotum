"""The morning brief and the Today summary on the definitions (the assistant's stage 0, Task 8)."""
import re
from datetime import date, datetime
from pathlib import Path

import pytest

from factotum import brief, config as C, definitions as D, relations, summary
from factotum.db import connect, init_db, rows, upsert_task

TODAY = date(2026, 11, 1)


@pytest.fixture
def cfg():
    return C.load(Path(__file__).parent / "fixtures" / "factotum.fixture.yaml")


@pytest.fixture
def conn(tmp_path):
    c = connect(tmp_path / "t.db")
    init_db(c)
    return c


def task(**kw):
    base = dict(id=1, name="x", project="COMPE 510", status="open", hard=0, mentions=1,
                created_at="2026-10-01T00:00:00+00:00", edited_at="2026-10-01T00:00:00+00:00", last_mention_at="2026-10-01")
    base.update(kw)
    return base


LATER = "2026-11-05"          # a Later after today


def section(text: str, title: str) -> list[str]:
    """The lines under a heading, up to the blank line."""
    body = text.split(f"\n{title}\n{'-' * len(title)}\n")[1]
    return [x for x in body.split("\n\n")[0].split("\n")]


def _world(conn):
    upsert_task(conn, task(id=1, name="Overdue later", due="2026-10-28", hard=1, snoozed_until=LATER))
    upsert_task(conn, task(id=2, name="Overdue open", due="2026-10-29", hard=1))
    upsert_task(conn, task(id=3, name="Today later", due="2026-11-01", snoozed_until=LATER))
    upsert_task(conn, task(id=4, name="Today open", due="2026-11-01"))
    upsert_task(conn, task(id=5, name="Tomorrow later", due="2026-11-02", snoozed_until=LATER))
    upsert_task(conn, task(id=6, name="Week later", due="2026-11-04", hard=1, snoozed_until=LATER))
    conn.commit()


def test_the_brief_leaves_later_out_of_the_urgent_groups_and_counts_them(conn, cfg):
    _world(conn)
    b = brief.build(conn, cfg, TODAY)
    t = b["text"]
    assert section(t, "Overdue · hard deadlines")[0].startswith("  Task-2 Overdue open")
    assert section(t, "Overdue · hard deadlines")[1:] == ["  One more set for later."]
    assert section(t, "Due today")[1:] == ["  One more set for later."] and "Task-4 Today open" in section(t, "Due today")[0]
    assert section(t, "Due tomorrow") == ["  One set for later."]            # only the line: printed, no meta, no "more" (Ruling 17)
    assert "Task-1 " not in t.split("Hard deadlines this week")[0] and "Task-3 " not in t and "Task-5 " not in t
    assert "Task-6 Week later" in section(t, "Hard deadlines this week")[0]      # the firm Later row of D+3 stays as it was
    assert b["subject"].endswith("· 1 due today · 1 overdue")
    h = b["html"]
    assert h.count("One more set for later.") == 2 and h.count("One set for later.") == 1
    assert re.search(r"<li style=\"margin:2px 0\">One more set for later\.</li>", h)      # no meta span, no link
    assert "Task-1" not in h.split("Hard deadlines this week")[0]


def test_a_group_of_only_later_rows_counts_zero_and_not_its_empty_sentence(conn, cfg):
    upsert_task(conn, task(id=1, name="a", due="2026-11-01", snoozed_until=LATER))
    upsert_task(conn, task(id=2, name="b", due="2026-11-01", snoozed_until=LATER))
    conn.commit()
    b = brief.build(conn, cfg, TODAY)
    assert section(b["text"], "Due today") == ["  Two set for later."]
    assert "Nothing due today." not in b["text"] and "0 due today" in b["subject"]


def test_a_group_with_no_rows_says_its_empty_sentence_as_before(conn, cfg):
    upsert_task(conn, task(id=1, name="a", due="2026-11-09")); conn.commit()
    t = brief.build(conn, cfg, TODAY)["text"]
    assert section(t, "Due today") == ["  Nothing due today."]
    assert "Overdue" not in t and "Due tomorrow" not in t and "set for later" not in t


def test_the_later_line_in_words(conn, cfg):
    assert [brief.later_line(n) for n in (1, 2, 12, 100)] == ["One more set for later.", "Two more set for later.",
                                                              "Twelve more set for later.", "100 more set for later."]
    assert [brief.later_line(n, listed=False) for n in (1, 2, 12, 100)] == ["One set for later.", "Two set for later.",
                                                                          "Twelve set for later.", "100 set for later."]


def test_a_section_with_only_the_later_line_in_html(conn, cfg):
    """Task 8 minor 2 and Ruling 17: a section that lists nothing has its heading and one plain item, no "more"."""
    upsert_task(conn, task(id=1, name="a", due="2026-11-02", snoozed_until=LATER))
    upsert_task(conn, task(id=2, name="b", due="2026-11-02", snoozed_until=LATER))
    conn.commit()
    h = brief.build(conn, cfg, TODAY)["html"]
    part = h.split(">Due tomorrow</h3>")[1]
    assert part.startswith('<ul style="margin:0;padding-left:18px"><li style="margin:2px 0">Two set for later.</li></ul>')
    assert "more set for later" not in h


def test_a_task_name_is_escaped_in_the_briefs_html(conn, cfg):
    """Task 8 minor 1: a name with < and & reaches the html escaped (and the text as written)."""
    upsert_task(conn, task(id=1, name="Q&A <prep> for lab", due="2026-11-01", hard=1))
    conn.commit()
    b = brief.build(conn, cfg, TODAY)
    assert "Q&amp;A &lt;prep&gt; for lab" in b["html"] and "<prep>" not in b["html"] and "Q&A <prep> for lab" in b["text"]


def test_a_soft_date_passed_is_not_in_overdue(conn, cfg):
    upsert_task(conn, task(id=1, name="soft", due="2026-10-20"))
    upsert_task(conn, task(id=2, name="soft later", due="2026-10-20", snoozed_until=LATER)); conn.commit()
    t = brief.build(conn, cfg, TODAY)["text"]
    assert "Overdue" not in t and "soft" not in t and "set for later" not in t


def test_a_later_with_a_time_follows_is_later(conn, cfg):
    upsert_task(conn, task(id=1, name="timed later today", due="2026-11-01", snoozed_until="2026-11-01T15:00"))
    upsert_task(conn, task(id=2, name="timed later yesterday", due="2026-11-01", snoozed_until="2026-10-31T15:00")); conn.commit()
    s = section(brief.build(conn, cfg, TODAY)["text"], "Due today")
    assert len(s) == 2 and "Task-2 " in s[0] and s[1] == "  One more set for later."


def test_the_owners_day_decides_the_group(conn, cfg):
    la = {"owner": {"timezone": "America/Los_Angeles"}}
    # 2026-11-02T03:00Z is the owner's Nov 1, 19:00; 2026-11-01T03:00Z is his Oct 31 (overdue, firm); 2026-11-03T03:00Z his Nov 2
    upsert_task(conn, task(id=1, name="today there", due="2026-11-02T03:00:00Z", hard=1, due_is_datetime=1))
    upsert_task(conn, task(id=2, name="yesterday there", due="2026-11-01T03:00:00Z", hard=1, due_is_datetime=1))
    upsert_task(conn, task(id=3, name="tomorrow there", due="2026-11-03T03:00:00Z", due_is_datetime=1)); conn.commit()
    t = brief.build(conn, la, TODAY)["text"]
    assert "Task-1 " in section(t, "Due today")[0] and "Task-2 " in section(t, "Overdue · hard deadlines")[0] and "Task-3 " in section(t, "Due tomorrow")[0]


def test_the_brief_with_nothing_set_for_later_is_unchanged(conn, cfg):
    upsert_task(conn, task(id=1, name="Finish the Caltrans memo", top_rank=1))
    upsert_task(conn, task(id=2, name="Submit GEOG lab", due="2026-11-01", hard=1))
    upsert_task(conn, task(id=3, name="Call Reza", due="2026-11-02"))
    upsert_task(conn, task(id=4, name="COMPE project proposal", due="2026-11-05", hard=1))
    upsert_task(conn, task(id=6, name="Letter from Prof. Lee", legacy_status="Waiting", waiting_on="Prof. Lee"))
    upsert_task(conn, task(id=7, name="Old thing", due="2026-10-20", hard=1)); conn.commit()
    b = brief.build(conn, cfg, TODAY)
    assert "set for later" not in b["text"] and "set for later" not in b["html"]
    assert [section(b["text"], t) for t in ("Overdue · hard deadlines", "Due today", "Due tomorrow")] == [
        ["  Task-7 Old thing  (COMPE 510 · Tue Oct 20 · hard)"], ["  Task-2 Submit GEOG lab  (COMPE 510 · today · hard)"],
        ["  Task-3 Call Reza  (COMPE 510 · tomorrow)"]]
    assert b["subject"] == "Factotum · Sun Nov 1 · 1 due today · 1 overdue"


def _old_focus(tasks, today, cfg=None):
    """Today's summary.focus, as it was before the definitions (a Later is its first ten characters)."""
    out = {}
    for t in tasks:
        if t.get("status") != "open" or (t.get("snoozed_until") and str(t["snoozed_until"])[:10] > today.isoformat()):
            continue
        days = D.days_to(t, today, cfg)
        if days is not None and days < 0 and t.get("hard"):
            out[t["id"]] = "overdue"
        elif days == 0:
            out[t["id"]] = "due today"
        elif days == 1:
            out[t["id"]] = "due tomorrow"
        elif t.get("top_rank"):
            out[t["id"]] = "pinned to Top"
    return out


def _focus_world(conn):
    k = 0
    for due in (None, "2026-10-20", "2026-11-01", "2026-11-02", "2026-11-05"):
        for hard in (0, 1):
            for top in (None, 3):
                for later in (None, "2026-11-05", "2026-11-01", "2026-10-31"):
                    k += 1
                    upsert_task(conn, task(id=k, due=due, hard=hard, top_rank=top, snoozed_until=later))
    upsert_task(conn, task(id=k + 1, due="2026-11-01", status="done"))
    conn.commit()


def test_summary_focus_agrees_with_the_definitions(conn, cfg):
    _focus_world(conn)
    open_ = relations.annotate(conn, rows(conn, "SELECT * FROM tasks"), cfg)

    def by_def(t):
        if t["status"] != "open" or D.is_later(t, TODAY):
            return None
        c = D.due_class(t, TODAY, cfg)
        return {"overdue": "overdue", "today": "due today", "tomorrow": "due tomorrow"}.get(c) or ("pinned to Top" if t.get("top_rank") else None)
    assert summary.focus(open_, TODAY, cfg) == {t["id"]: w for t in open_ if (w := by_def(t))}
    no_timed = [t for t in open_ if not (t.get("snoozed_until") and len(str(t["snoozed_until"])) > 10)]
    assert summary.focus(no_timed, TODAY, cfg) == _old_focus(no_timed, TODAY, cfg)
    assert summary.FP == ("status", "due", "hard", "waiting_on", "snoozed_until", "waits_on_open")


def test_a_later_with_a_time_is_out_of_focus_all_that_day_and_back_the_day_after(conn, cfg):
    upsert_task(conn, task(id=1, due="2026-11-01", snoozed_until="2026-11-01T15:00"))
    upsert_task(conn, task(id=2, due="2026-11-01", snoozed_until="2026-10-31T15:00")); conn.commit()
    open_ = relations.annotate(conn, rows(conn, "SELECT * FROM tasks"), cfg)
    assert summary.focus(open_, TODAY, cfg) == {2: "due today"}
    assert _old_focus(open_, TODAY, cfg) == {1: "due today", 2: "due today"}          # the one row where Ruling 14 differs from before


def test_the_summary_snapshot_and_staleness_are_unchanged(conn, cfg):
    _world(conn)
    open_ = relations.annotate(conn, rows(conn, "SELECT * FROM tasks"), cfg)
    snap = summary.snapshot(open_, TODAY, cfg)
    assert snap["focus"] == [2, 4] and sorted(snap["fp"]) == [1, 2, 3, 4, 5, 6]
    assert snap["fp"][4] == ["open", "2026-11-01", 0, None, None, []]
    s = summary.store(conn, "Task-4 is due today.", [4], TODAY, "test", cfg=cfg)
    conn.commit()
    assert summary.stale(conn, s, TODAY, cfg) == []
    conn.execute("UPDATE tasks SET snoozed_until = ? WHERE id = 4", (LATER,)); conn.commit()
    assert summary.stale(conn, s, TODAY, cfg) == ["Task-4 Today open: put off until 2026-11-05"]
