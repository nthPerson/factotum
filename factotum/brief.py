"""The morning brief (SPEC.md §7): one email a day, built in Python from the store. Phase 4 adds
the planner run that writes the verdict and `why_now`; until then the brief is the plain list.

Sections: Top · Planned today (the plans for today, and one line counting those planned earlier) · Overdue hard deadlines · Due today · Due tomorrow · Reminders today · Hard
deadlines this week · Calendar (today and tomorrow, when the calendar is on) · Closed since
yesterday (with who closed it) · Free since yesterday (open tasks whose last waited-on task closed) ·
Waiting on · how many items Review holds. A row that waits on an open task says so.

SMTP: SMTP_HOST / SMTP_PORT / SMTP_USER / SMTP_PASSWORD in .env, falling back to the IMAP account
(a Gmail app password works for both). The sender is SMTP_USER; the recipient is
`notify.morning_brief.to`.
"""
from __future__ import annotations

import os
import smtplib
import sqlite3
from datetime import date, datetime, timedelta
from email.message import EmailMessage
from html import escape

from . import config as C, definitions, lifecycle, plans, relations, spoken
from .dates import parse_date
from .db import rows


def smtp_settings() -> dict:
    return {"host": os.environ.get("SMTP_HOST") or "smtp.gmail.com",
            "port": int(os.environ.get("SMTP_PORT") or 465),
            "user": os.environ.get("SMTP_USER") or os.environ.get("IMAP_USER") or "",
            "password": os.environ.get("SMTP_PASSWORD") or os.environ.get("IMAP_PASSWORD") or ""}


def smtp_mailer(cfg: dict, to: str, subject: str, text: str, html: str) -> None:
    s = smtp_settings()
    if not s["user"] or not s["password"]:
        raise RuntimeError("no SMTP credentials: set SMTP_USER/SMTP_PASSWORD or IMAP_USER/IMAP_PASSWORD in .env")
    msg = EmailMessage()
    msg["From"], msg["To"], msg["Subject"] = s["user"], to, subject
    msg.set_content(text)
    msg.add_alternative(html, subtype="html")
    with smtplib.SMTP_SSL(s["host"], s["port"], timeout=30) as smtp:
        smtp.login(s["user"], s["password"])
        smtp.send_message(msg)


LATER_LINE = "{n} more set for later."
LATER_LINE_1 = "One more set for later."
LATER_LINE_ALONE = "{n} set for later."          # a section that lists nothing: no "more" (Ruling 17)
LATER_LINE_ALONE_1 = "One set for later."


def later_line(n: int, listed: bool = True) -> str:
    """The line that says how many rows a group left out because they are set for Later (S4): "N more set for later."
    under listed rows, "N set for later." in a section that lists nothing, where "more" would count nothing (Ruling 17)."""
    one, many = (LATER_LINE_1, LATER_LINE) if listed else (LATER_LINE_ALONE_1, LATER_LINE_ALONE)
    return one if n == 1 else many.format(n=spoken._cap(spoken.count_words(n)))


PLAN_WORDS = {"title": "Planned today", "earlier": "{n} planned earlier and still open.",
              "earlier_1": "One planned earlier and still open."}


def earlier_line(n: int) -> str:
    """The one line about plans whose day has passed (the planned day, C6): counted, never listed, never called late."""
    return PLAN_WORDS["earlier_1"] if n == 1 else PLAN_WORDS["earlier"].format(n=spoken._cap(spoken.count_words(n)))


def public_stale_line(conn: sqlite3.Connection, cfg: dict, today: date) -> str | None:
    """Beside `later_line`: the public page's stale line (stats_publish.brief_line), or None; a failure never stops the
    brief (one stderr line, the error's type only)."""
    from . import stats_publish
    try:
        return stats_publish.brief_line(conn, cfg, today)
    except Exception as e:            # noqa: BLE001
        import sys
        print(f"brief: the public page's line failed: {type(e).__name__}", file=sys.stderr)
        return None


# --- building ---------------------------------------------------------------------------------

def _fmt_due(t: dict, today: date, cfg: dict | None = None) -> str:
    d = definitions.due_day(t.get("due"), cfg)
    if not d:
        return ""
    n = (d - today).days
    when = "today" if n == 0 else "tomorrow" if n == 1 else d.strftime("%a %b ") + str(d.day)
    return f"{when}{' · hard' if t.get('hard') else ''}"


def build(conn: sqlite3.Connection, cfg: dict, today: date, events: list[dict] | None = None, calendar_note: str | None = None, planner: dict | None = None) -> dict:
    open_tasks = relations.scored(conn, plans.open_rows(conn), today, cfg)
    days = lambda t: definitions.days_to(t, today, cfg)  # noqa: E731  (the owner's day of the due, S6)
    by_score = lambda ts: sorted(ts, key=lambda t: (-(t["score"] or 0), t["id"]))  # noqa: E731
    top = sorted((t for t in open_tasks if definitions.top_rank(t) is not None), key=definitions.top_rank)
    cls = lambda t: definitions.due_class(t, today, cfg)  # noqa: E731
    later = lambda t: definitions.is_later(t, today)  # noqa: E731  (S4: Later is the definitions', nothing else)
    group = lambda name, gone: by_score(t for t in open_tasks if cls(t) == name and later(t) == gone)  # noqa: E731
    overdue, overdue_later = group("overdue", False), group("overdue", True)
    due_today, today_later = group("today", False), group("today", True)
    due_tomorrow, tomorrow_later = group("tomorrow", False), group("tomorrow", True)
    planned_today = by_score(t for t in open_tasks if not later(t) and plans.group_of(t, cls(t), today) == "planned_today")
    n_earlier = sum(1 for t in open_tasks if not later(t) and plans.group_of(t, cls(t), today) == "planned_earlier")
    week = sorted((t for t in open_tasks if t.get("hard") and days(t) is not None and 1 < days(t) <= 7), key=lambda t: definitions.due_sort(t, cfg))
    waiting = [t for t in open_tasks if t.get("legacy_status") == "Waiting" or t.get("waiting_on")]
    rem = rows(conn, "SELECT r.fire_at, r.label, t.id, t.name FROM reminders r JOIN tasks t ON t.id = r.task_id "
                     "WHERE r.status = 'pending' AND substr(r.fire_at, 1, 10) = ? ORDER BY r.fire_at", (today.isoformat(),))
    since = (today - timedelta(days=1)).isoformat()
    closed = rows(conn, "SELECT DISTINCT t.id, t.name, t.closed_by, c.new FROM changes c JOIN batches b ON b.id = c.batch_id JOIN tasks t ON t.id = c.task_id "
                        "WHERE c.field = 'status' AND c.new IN ('\"done\"','\"dropped\"','\"faded\"','\"lapsed\"') AND b.applied_at >= ? AND b.undone_at IS NULL ORDER BY t.id", (since,))
    st = {r["key"]: r["value_json"] for r in rows(conn, "SELECT key, value_json FROM settings")}
    last = st.get("state.last_review_at", "null").strip('"')
    review_n = len(lifecycle.build_review_queue(open_tasks, today, cfg, parse_date(last), cap=10**9))

    subject = f"Factotum · {today.strftime('%a %b')} {today.day} · {len(due_today)} due today" + (f" · {len(overdue)} overdue" if overdue else "")
    T, H = [], []   # text lines, html parts

    def section(title: str, lines: list[tuple[str, str]], empty: str | None = None, left_out: int = 0):
        if left_out:      # rows set for Later are counted in one line with no meta; a group with only that line is printed
            lines = lines + [(later_line(left_out, listed=bool(lines)), "")]
        if not lines and not empty:
            return
        T.append(f"\n{title}"); T.append("-" * len(title))
        H.append(f'<h3 style="margin:18px 0 6px;font-size:15px;color:#333">{escape(title)}</h3>')
        if not lines:
            T.append(f"  {empty}"); H.append(f'<p style="margin:0;color:#888">{escape(empty)}</p>'); return
        H.append('<ul style="margin:0;padding-left:18px">')
        for main, meta in lines:
            T.append(f"  {main}" + (f"  ({meta})" if meta else ""))
            H.append(f'<li style="margin:2px 0">{escape(main)}' + (f' <span style="color:#777;font-size:12px">{escape(meta)}</span>' if meta else '') + '</li>')
        H.append('</ul>')

    def row(t: dict, meta: str | None = None) -> tuple[str, str]:
        if meta is None:
            meta = " · ".join(x for x in (t.get("project"), _fmt_due(t, today, cfg), t.get("why_now")) if x)
        wo = (t.get("rel") or {}).get("waits_on_open") or []
        if wo:   # the score reason's wording
            meta = " · ".join(x for x in (meta, "waits on Task-" + ", Task-".join(str(i) for i in wo[:2]) + (f" and {len(wo) - 2} more" if len(wo) > 2 else "")) if x)
        return (f"Task-{t['id']} {t['name']}", meta)

    def freed_line(t: dict) -> tuple[str, str]:
        rel = t["rel"]
        st = next((c["status"] for c in rel["waits_on_closed"] if c["id"] == rel["freed_by"]), "done")
        return (f"Task-{t['id']} {t['name']}", f"Task-{rel['freed_by']} is {st}")
    freed = sorted((t for t in open_tasks if (t.get("rel") or {}).get("freed_at") and str(t["rel"]["freed_at"]) >= since), key=lambda t: t["id"])
    if planner:
        if planner.get("ok") and planner.get("verdict"):
            T.append(planner["verdict"])
            H.append(f'<p style="margin:10px 0 14px;font-size:15px;line-height:1.4"><b>{escape(planner["verdict"])}</b></p>')
        elif not planner.get("ok"):
            note = f"The planner did not run: {planner.get('error') or 'unknown error'}"
            T.append(note); H.append(f'<p style="margin:10px 0;color:#a33;font-size:12px">{escape(note)}</p>')
    section("Top", [row(t) for t in top], "Nothing pinned. Pin up to 7 from the Today tab.")
    section(PLAN_WORDS["title"], [row(t) for t in planned_today] + ([(earlier_line(n_earlier), "")] if n_earlier else []))
    section("Overdue · hard deadlines", [row(t) for t in overdue], left_out=len(overdue_later))
    section("Due today", [row(t) for t in due_today], "Nothing due today.", left_out=len(today_later))
    section("Due tomorrow", [row(t) for t in due_tomorrow], left_out=len(tomorrow_later))
    section("Reminders today", [(f"{r['fire_at'][11:16]}  Task-{r['id']} {r['name']}", r["label"] or "") for r in rem])
    section("Hard deadlines this week", [row(t) for t in week])
    if events is not None or calendar_note:
        ev_lines = []
        for e in events or []:
            day = e["start"][:10]
            when = ("today" if day == today.isoformat() else "tomorrow" if day == (today + timedelta(days=1)).isoformat() else day) + ("" if e.get("all_day") else " " + e["start"][11:16])
            ev_lines.append((f"{when}  {e.get('summary') or '(no title)'}", "accepted" if e.get("self_status") == "accepted" else ""))
        section("Calendar · today and tomorrow", ev_lines, calendar_note or "Nothing on the calendar.")
    section("Closed since yesterday", [(f"Task-{c['id']} {c['name']}", f"{c['new'].strip(chr(34))} · by {c['closed_by'] or '?'}") for c in closed])
    section("Free since yesterday", [freed_line(t) for t in freed])
    if planner and planner.get("ok"):
        section("Done by the planner", [(a, "") for a in planner.get("applied") or []])
        section("For Review · the planner suggests", [(a, "") for a in planner.get("staged") or []])
    section("Waiting on", [row(t, t.get("waiting_on") or "") for t in waiting])
    stale_line = public_stale_line(conn, cfg, today)
    if stale_line:                    # task stats 2: one fixed line while the published public page is stale (§14)
        T.append(f"\n{stale_line}"); H.append(f'<p style="margin:14px 0 0">{escape(stale_line)}</p>')
    foot =f"Review holds {review_n} item{'' if review_n == 1 else 's'}." if review_n else "Review is empty."
    base = str(C.get(cfg, "server.public_url", "")).rstrip("/")
    T.append(f"\n{foot}")
    html = (f'<!doctype html><html><body style="font:14px/1.45 -apple-system,Segoe UI,Roboto,sans-serif;color:#1a1a1a;max-width:640px;margin:0 auto;padding:16px">'
            f'<h2 style="margin:0 0 4px;font-size:18px">{escape(subject)}</h2>'
            f'<p style="margin:0 0 8px;color:#777;font-size:12px">{escape(foot)}' + (f' <a href="{escape(base)}/review" style="color:#2a6">Open Review</a>' if base else '') + '</p>'
            + "".join(H) +
            f'<p style="margin-top:22px;color:#999;font-size:11px">Sent by Factotum. Replies are not read; decisions go through the app' + (f' at <a href="{escape(base)}" style="color:#999">{escape(base)}</a>' if base else '') + '.</p></body></html>')
    return {"subject": subject, "text": "\n".join([subject] + T), "html": html}


def send(conn: sqlite3.Connection, cfg: dict, today: date, mailer, calendar=None, planner: dict | None = None) -> str:
    """Build and send today's brief. `mailer(cfg, to, subject, text, html)`; `calendar` is the gcal
    module or None. Returns a one-line summary for the runs log."""
    to = C.get(cfg, "notify.morning_brief.to")
    if not to:
        raise RuntimeError("notify.morning_brief.to is empty")
    events, note = None, None
    if calendar is not None and C.get(cfg, "sources.calendar.enabled"):
        try:
            events = calendar.events(cfg, datetime.combine(today, datetime.min.time()), datetime.combine(today + timedelta(days=2), datetime.min.time()))
        except Exception as e:   # the brief still goes out without the calendar
            note = f"calendar unavailable: {type(e).__name__}: {str(e)[:120]}"
    b = build(conn, cfg, today, events, note, planner=planner)
    mailer(cfg, to, b["subject"], b["text"], b["html"])
    return f"sent to {to}: {b['subject']}"
