"""The automations' clock (SPEC.md §10, §14 phase 2). One thread, one tick every 30 s, no job
library: each tick re-reads the effective config (Settings-tab overrides included), so changing
the review time or turning the brief off takes effect at the next tick.

    reminders       every tick: fire due rows (reminders.fire) when a chosen provider can deliver (notify.ready)
    review_push     once a day at notify.review_time; quiet when reviewed today or the queue is empty
    morning_brief   once a day at notify.morning_brief.time when switched on (off when the key is absent) (brief.send)
    expire          once a day at lifecycle.expire_time (03:30): fade / lapse what Review has shown
    calendar_sweep  every sources.calendar.sweep_minutes when the calendar is on
    calendar_keep   once a day when the calendar is on: the wide fetch that keeps the Calendar tab's events (gcal.keep_job)
    slack_sweep     every sources.slack.sweep_minutes when Slack is on: @-mentions of the user into evidence
    mail_triage     when the mail sweep left new mail to read (mail_triage.pending) and sources.mail.suggest.enabled:
                    one light run that turns it into Review suggestions, no more often than sources.mail.suggest.minutes
    link_suggestions every suggestions.SWEEP_MINUTES (free): the link detectors (stage 7, design §10)
    filing          when claude.filing.enabled (on when the key is absent) and a task waits in the filing queue: its runs
    notion_mirror   every sinks.notion_tasks_mirror.sweep_minutes when the mirror is on: rows edited since the last pass
    refresh         when the Today tab asked (`state.refresh.requested`): every enabled sweep now, then the planner
    today_summary   when the Today summary is stale (summary.get) and claude.summary.auto is switched on (off when the key is absent): one light run,
                    no more often than claude.summary.auto_minutes
    handoffs        every handoff.poll_seconds (in memory, from the first tick), whatever handoff.enabled says: each live hand-off's
                    status from its machine (handoff.poll, on a connection of its own, nothing held across the call)
    ripples         every tick when claude.ripple.enabled (on when the key is absent): one connected group of queued tasks
                    (ripple.next_group: after claude.ripple.delay_seconds of quiet, at once for an outcome, within the hourly
                    cap); off empties the queue
    tags            every tick when claude.tagging.enabled (on when the key is absent) and tagging.due: one group of tasks
                    (tagging.job: a split or unanswered group first, then one origin of newly arrived tasks once every task of
                    it is claude.tagging.delay_minutes old, within claude.tagging.hourly_cap runs an hour); nothing older than
                    the stamp (state.tagging.since_id, written at the first tick with the switch on) without a request;
                    the owner's request (state.tagging.request: the backfill, re-tag, the seed) after those, whatever the
                    switch says, one group a tick, ending by itself with one `tags` row
    highlights      every tick when claude.highlights.enabled (on when the key is absent) and highlights.due: one draft run
                    (highlights.job: the oldest queued row, a tap's, then a goal reached past the stamp state.highlights.since
                    and 15 minutes old, in a project detail for some audience), within 6 runs an hour, resting for his day
                    after 3 failed runs or $0.50 of runs (taps included): at most $0.60 a day
    stats_stale     once a day at notify.review_time (free, Python only): when the published public page is stale
                    (stats_publish.stale_job), one push opening /stats/publish; nothing without stats.publish.folder, before a
                    Publish, with stats.publish.remind off, or twice for one episode

Daily jobs are "at or after HH:MM, once per day", so a service that was down at 06:30 still sends
the brief when it comes back. A failed job retries after an hour, not the next day. Everything
that did something, or failed, lands in `runs` (cost 0) so the Log tab shows it.
"""
from __future__ import annotations

import sqlite3
import sys
import threading
import time
import traceback
from datetime import date, datetime, timedelta

from . import app_push, batches, config as C, filing, followups, handoff, highlights, lifecycle, notify, plans, relations, reminders, review_queue, stats_snapshot, suggestions, tagging
from . import stats_publish     # task stats 2: the public page's staleness reminder (stats_stale)
from .db import begin_write, get_settings, log_run, set_setting

RETRY_AFTER = timedelta(hours=1)
FOLLOWUPS_EVERY_MIN = 5                        # task stats 1a: the follow-up rows (followups.make_rows), free


def _build() -> str:
    """The page's build stamp, or "" when it cannot be read (the snapshot records it; nothing depends on it)."""
    try:
        from .api import build_stamp
        return str(build_stamp())
    except Exception:          # noqa: BLE001
        return ""


class Scheduler:
    def __init__(self, cfg: dict, conn: sqlite3.Connection, push=notify.publish, mailer=None, calendar=None, canvas=None, mail=None, planner=None, mirror=None, slack=None, summary=None, triage=None, device_push=None, ripple=None):
        self.cfg, self.conn, self.push, self.mailer, self.calendar, self.canvas, self.mail, self.planner = cfg, conn, push, mailer, calendar, canvas, mail, planner
        self.mirror = mirror
        self.slack = slack
        self.summary = summary
        self.triage = triage
        self.device_push = device_push or app_push.send_all
        self.ripple = ripple
        self._stop = threading.Event()
        self._wake = threading.Event()
        self._thread: threading.Thread | None = None
        self._rem_error_at: datetime | None = None
        self._handoff_at: float | None = None          # time.monotonic() of the last hand-off poll; None: poll at the first tick

    # ---- the tick -------------------------------------------------------------------------

    def tick(self, now_local: datetime | None = None) -> list[str]:
        now = now_local or reminders.local_now(self.cfg)
        today = now.date()
        st = get_settings(self.conn)
        ecfg = C.effective(self.cfg, st)
        did: list[str] = []
        self._reminders(ecfg, now, did)
        self._free_now(ecfg, now, did)
        self._daily("stats_snapshot", C.get(ecfg, "lifecycle.expire_time", "03:30"), now, st, did, lambda: stats_snapshot.take(self.conn, ecfg, today, after_expire=st.get("state.last_run.expire") == today.isoformat(), build=_build()))
        self._daily("expire", C.get(ecfg, "lifecycle.expire_time", "03:30"), now, st, did, lambda: self._expire(ecfg, today))
        if C.value(ecfg, "notify.morning_brief.enabled") and self.mailer:
            self._daily("morning_brief", C.get(ecfg, "notify.morning_brief.time", "06:30"), now, st, did, lambda: self._brief(ecfg, today))
        self._daily("review_push", C.get(ecfg, "notify.review_time", "19:30"), now, st, did, lambda: self._review_push(ecfg, today, st))
        self._daily("stats_stale", C.get(ecfg, "notify.review_time", "19:30"), now, st, did,
                    lambda: stats_publish.stale_job(self.conn, ecfg, today, device_push=self.device_push, push=self.push))
        if C.get(ecfg, "sources.calendar.enabled") and self.calendar:
            self._daily("calendar_keep", "00:00", now, st, did, lambda: self.calendar.keep_job(self.conn, ecfg, now))
            self._every("calendar_sweep", int(C.get(ecfg, "sources.calendar.sweep_minutes", 30)), now, st, did, lambda: self.calendar.sweep_job(self.conn, ecfg, now))
        if C.get(ecfg, "sources.canvas.enabled") and self.canvas:
            self._every("canvas_sweep", int(C.get(ecfg, "sources.canvas.sweep_minutes", 60)), now, st, did, lambda: self.canvas.sweep_job(self.conn, ecfg, now))
        self._canvas_read(ecfg, now, st, did)
        if C.get(ecfg, "sources.mail.enabled") and self.mail:
            self._every("mail_sweep", int(C.get(ecfg, "sources.mail.sweep_minutes", 20)), now, st, did, lambda: self.mail.sweep_job(self.conn, ecfg, now))
        if self._triage_on(ecfg):
            self._mail_triage(ecfg, now, st, did)
        if C.get(ecfg, "sources.slack.enabled") and self.slack:
            self._every("slack_sweep", int(C.get(ecfg, "sources.slack.sweep_minutes", 20)), now, st, did, lambda: self.slack.sweep_job(self.conn, ecfg, now))
        self._suggestions(ecfg, now, st, did)
        if C.get(ecfg, "sinks.notion_tasks_mirror.enabled") and self.mirror:
            self._every("notion_mirror", int(C.get(ecfg, "sinks.notion_tasks_mirror.sweep_minutes", 10)), now, st, did, lambda: self.mirror.sweep_job(self.conn, ecfg, now))
        self._every("followups", FOLLOWUPS_EVERY_MIN, now, st, did, lambda: followups.make_rows(self.conn, ecfg))
        asked = st.get("state.refresh.requested")
        if asked and self._recent(asked, now):
            self._refresh(ecfg, now, did)
        else:
            if asked:                                        # asked while the service was down: the moment has passed
                set_setting(self.conn, "state.refresh.requested", None)
                self.conn.commit()
            self._auto_summary(ecfg, now, st, did)
        self._ripples(ecfg, now, st, did)
        self._tags(ecfg, now, st, did)
        self._highlights(ecfg, now, st, did)
        self._handoffs(ecfg, did)
        return did

    def _handoffs(self, ecfg: dict, did: list[str]) -> None:
        """Every handoff.poll_seconds, whatever handoff.enabled says (a hand-off already running is still followed): the
        live hand-offs' status, through handoff.poll on its own connection. This thread's connection is committed first, so
        nothing of it is held while a machine is asked. A failure is one Log row and the tick goes on."""
        t = time.monotonic()
        if self._handoff_at is not None and t - self._handoff_at < handoff.poll_seconds(ecfg):
            return
        self._handoff_at = t
        self.conn.commit()
        started = time.monotonic()
        try:
            path = next((r[2] for r in self.conn.execute("PRAGMA database_list").fetchall() if r[1] == "main"), "")
            if not path:
                return
            n = handoff.poll(path, ecfg)
        except Exception as e:
            self.conn.rollback()
            log_run(self.conn, "handoff-poll", int((time.monotonic() - started) * 1000), ok=False, error=f"{type(e).__name__}: {e}"[:500])
            self.conn.commit()
            did.append(f"handoffs: failed ({type(e).__name__})")
            return
        if n:
            did.append(f"handoffs: {n} changed")

    def _reminders(self, ecfg: dict, now: datetime, did: list[str]) -> None:
        if not notify.ready(self.conn, ecfg):
            return
        started = time.monotonic()
        try:
            fired = reminders.fire(self.conn, ecfg, now, self.push, device_push=self.device_push)
        except Exception as e:   # every chosen provider failed: leave the rows pending, say so once an hour
            self.conn.rollback()
            if not self._rem_error_at or now - self._rem_error_at > RETRY_AFTER:
                self._rem_error_at = now
                log_run(self.conn, "reminder", int((time.monotonic() - started) * 1000), ok=False, error=f"{type(e).__name__}: {e}"[:500])
                self.conn.commit()
            return
        if fired:
            summary = ", ".join(f"Task-{f['task_id']} {f['task_name']}"[:60] for f in fired)
            errors = [e for f in fired for e in f.get("errors", [])]
            if errors:
                summary += " · " + "; ".join(errors)
            log_run(self.conn, "reminder", int((time.monotonic() - started) * 1000), ok=True, summary=summary)
            self.conn.commit()   # the Log tab reads through another connection; a row left in this transaction is invisible
            did.append(f"reminders: {summary}")

    def _suggestions(self, ecfg: dict, now: datetime, st: dict, did: list[str]) -> None:
        """stage 7: the link detectors after the sweeps (free, every SWEEP_MINUTES), then the filing queue
        (paid, only when claude.filing.enabled is on and a task is waiting)."""
        self._every("link_suggestions", suggestions.SWEEP_MINUTES, now, st, did, lambda: suggestions.sweep_job(self.conn, ecfg, now))
        if C.value(ecfg, "claude.filing.enabled") and filing.queued(self.conn, now.date()):
            def job() -> None:
                line = filing.run_queue(self.conn, ecfg, now)      # each run logged itself, with its cost
                if line:
                    did.append(f"filing: {line}")
            self._run("filing", now, st, did, job, mark=now.strftime("%Y-%m-%dT%H:%M"))

    def _free_now(self, ecfg: dict, now: datetime, did: list[str]) -> None:
        if not notify.ready(self.conn, ecfg):
            return
        started = time.monotonic()
        try:
            sent = reminders.free_now(self.conn, ecfg, now.date(), self.push, device_push=self.device_push)
        except Exception as e:
            self.conn.rollback()
            if not self._rem_error_at or now - self._rem_error_at > RETRY_AFTER:
                self._rem_error_at = now
                log_run(self.conn, "reminder", int((time.monotonic() - started) * 1000), ok=False, error=f"{type(e).__name__}: {e}"[:500])
                self.conn.commit()
            return
        if sent:
            summary = "free now: " + ", ".join(f"Task-{s['task_id']} {s['task_name']}"[:60] for s in sent)
            log_run(self.conn, "reminder", int((time.monotonic() - started) * 1000), ok=True, summary=summary)
            self.conn.commit()
            did.append(summary)

    def _daily(self, name: str, hhmm: str | None, now: datetime, st: dict, did: list[str], fn) -> None:
        if not hhmm or now.strftime("%H:%M") < str(hhmm):
            return
        if st.get(f"state.last_run.{name}") == now.date().isoformat():
            return
        self._run(name, now, st, did, fn, mark=now.date().isoformat())

    def _every(self, name: str, minutes: int, now: datetime, st: dict, did: list[str], fn) -> None:
        last = st.get(f"state.last_run.{name}")
        if last and now - datetime.fromisoformat(last) < timedelta(minutes=minutes):
            return
        self._run(name, now, st, did, fn, mark=now.strftime("%Y-%m-%dT%H:%M"))

    def _run(self, name: str, now: datetime, st: dict, did: list[str], fn, mark: str) -> None:
        failed = st.get(f"state.last_fail.{name}")
        if failed and now - datetime.fromisoformat(failed) < RETRY_AFTER:
            return
        started = time.monotonic()
        try:
            summary = fn()
        except Exception as e:
            self.conn.rollback()
            set_setting(self.conn, f"state.last_fail.{name}", now.strftime("%Y-%m-%dT%H:%M"))
            log_run(self.conn, name, int((time.monotonic() - started) * 1000), ok=False, error=f"{type(e).__name__}: {e}\n{traceback.format_exc()[-800:]}")
            self.conn.commit()
            did.append(f"{name}: failed ({e})")
            return
        set_setting(self.conn, f"state.last_run.{name}", mark)
        if summary:   # None means "nothing to do today" and is not worth a log line
            log_run(self.conn, name, int((time.monotonic() - started) * 1000), ok=True, summary=summary)
            did.append(f"{name}: {summary}")
        self.conn.commit()

    # ---- the jobs --------------------------------------------------------------------------

    def _open(self, ecfg: dict | None = None) -> list[dict]:
        """Annotated: the nightly expire and the review push read the link facts (design §7.1); read through `plans.open_rows`,
        so a planned task carries its plan and is not faded while it stands (the planned day, C6)."""
        return relations.annotate(self.conn, plans.open_rows(self.conn), ecfg)

    def _expire(self, ecfg: dict, today: date) -> str | None:
        from .aloud import report
        keep = report.keep_days(ecfg)
        pruned = report.prune(self.conn, keep) if keep else 0
        records = self._prune_assistant(report, keep) if keep else 0
        held = self._prune_cards(ecfg)               # its own keep (assistant.cards.keep_days), never off
        outside = self._prune_outside()              # egress and lookups, a year (egress.KEEP_DAYS), never off
        self.conn.commit()                           # M2: the DELETE's write lock is let go before expire reads every open task
        parts0 = ([f"aloud turns pruned {pruned}"] if pruned > 0 else []) + ([f"assistant records pruned {records}"] if records > 0 else [])
        if held["expired"] > 0 or held["pruned"] > 0:
            parts0.append(f"assistant cards expired {held['expired']}, pruned {held['pruned']}")
        if outside > 0:
            parts0.append(f"what left the machine pruned {outside}")
        pruned_part = "; ".join(parts0) or None
        due = lifecycle.expire(self._open(ecfg), today, ecfg)
        if not due:
            return pruned_part
        batches.apply(self.conn, [{"task_id": tid, "op": "fade" if st == "faded" else "lapse"} for tid, st, _ in due], "automation", today)
        faded = [tid for tid, st, _ in due if st == "faded"]
        lapsed = [tid for tid, st, _ in due if st == "lapsed"]
        parts = [f"faded {len(faded)}: " + " ".join(f"Task-{t}" for t in faded)] if faded else []
        parts += [f"lapsed {len(lapsed)}: " + " ".join(f"Task-{t}" for t in lapsed)] if lapsed else []
        return "; ".join(parts + ([pruned_part] if pruned_part else []))

    def _prune_assistant(self, report, keep: int) -> int:
        """What ended voice sessions left beside their turns (`report.prune_assistant`, the same `keep`), in a savepoint inside
        the turns' prune's transaction, committed with it: a failure here is one stderr line and 0, never the night's fading
        and lapsing."""
        begin_write(self.conn)                       # inside the turns' prune's transaction (it is open already)
        self.conn.execute("SAVEPOINT prune_assistant")
        try:
            gone = report.prune_assistant(self.conn, keep)
        except Exception as e:                       # noqa: BLE001
            self.conn.execute("ROLLBACK TO prune_assistant")
            self.conn.execute("RELEASE prune_assistant")
            print(f"factotum: the assistant's records were not pruned: {type(e).__name__}", file=sys.stderr)
            return 0
        self.conn.execute("RELEASE prune_assistant")
        return sum(gone.values())

    def _prune_cards(self, ecfg: dict) -> dict:
        """The holding place's nightly pass (`cards.prune`: waiting cards expire, decided ones are deleted after
        `assistant.cards.keep_days`), in a savepoint inside the turns' prune's transaction (begun here when that prune is off),
        committed with it: a failure here, the write lock it could not take included, is one stderr line and nothing done,
        never the night's fading and lapsing."""
        from . import cards
        try:
            begin_write(self.conn)                   # inside the guard: a lock held elsewhere past the busy timeout costs this prune only
            self.conn.execute("SAVEPOINT prune_cards")
        except Exception as e:                       # noqa: BLE001
            print(f"factotum: the assistant's cards were not pruned: {type(e).__name__}", file=sys.stderr)
            return {"expired": 0, "pruned": 0}
        try:
            got = cards.prune(self.conn, keep=cards.keep_days(ecfg))
        except Exception as e:                       # noqa: BLE001
            self.conn.execute("ROLLBACK TO prune_cards")
            self.conn.execute("RELEASE prune_cards")
            print(f"factotum: the assistant's cards were not pruned: {type(e).__name__}", file=sys.stderr)
            return {"expired": 0, "pruned": 0}
        self.conn.execute("RELEASE prune_cards")
        return got

    def _prune_outside(self) -> int:
        """What left the machine (`egress`) and the lookups, after `egress.KEEP_DAYS` (365), in a savepoint inside the turns'
        prune's transaction (begun here when that prune is off), committed with it: a failure here, the write lock it could not
        take included, is one stderr line and 0, never the night's fading and lapsing."""
        from . import egress
        try:
            begin_write(self.conn)                   # inside the guard, as the cards' prune
            self.conn.execute("SAVEPOINT prune_outside")
        except Exception as e:                       # noqa: BLE001
            print(f"factotum: what left the machine was not pruned: {type(e).__name__}", file=sys.stderr)
            return 0
        try:
            n = egress.prune(self.conn) + egress.prune_lookups(self.conn)
        except Exception as e:                       # noqa: BLE001
            self.conn.execute("ROLLBACK TO prune_outside")
            self.conn.execute("RELEASE prune_outside")
            print(f"factotum: what left the machine was not pruned: {type(e).__name__}", file=sys.stderr)
            return 0
        self.conn.execute("RELEASE prune_outside")
        return n

    def _review_push(self, ecfg: dict, today: date, st: dict) -> str | None:
        if st.get("state.last_review_at") == today.isoformat():
            return None
        queue = review_queue.queue(self.conn, ecfg, today)
        n = len(queue) + review_queue.card_count(self.conn) + review_queue.followup_count(self.conn, ecfg, today)   # names from tasks only
        if not n:
            return None
        base = str(C.get(ecfg, "server.public_url", "")).rstrip("/")
        first = "; ".join(i["task"]["name"][:40] for i in queue[:3])
        title = f"Review: {n} item{'' if n == 1 else 's'}"
        body = f"{n} item{'' if n == 1 else 's'} waiting" + (f": {first}" if first else "") + (" …" if first and n > len(queue[:3]) else "")
        chosen = notify.providers(ecfg)
        sends = []
        if "ntfy" in chosen:
            sends.append(("ntfy", lambda: self.push(ecfg, title, body, click=f"{base}/review", tags=["clipboard"])))
        if "app" in chosen:
            sends.append(("app", lambda: self.device_push(self.conn, ecfg, {"title": title, "body": body, "path": "/review", "tag": "review",
                                                                           "actions": [], "urgency": "normal", "ttl": 14400})))
        delivered, _, errors = notify.send_each(sends)    # none delivered and one raised: it raises, and the job retries in an hour
        failed = [p for p, _ in sends if p not in delivered and not any(e.startswith(f"{p}: ") for e in errors)]
        why = errors + [{"ntfy": "ntfy is off or has no topic", "app": "the app has no device that took it"}[p] for p in failed]
        if not delivered:                          # the Log says so, never "N items" as if it went out
            return f"nothing delivered: {'; '.join(why) or 'no provider chosen'} ({n} item{'' if n == 1 else 's'} waiting)"
        return f"{n} item{'' if n == 1 else 's'}" + (" · " + "; ".join(why) if why else "")

    def _brief(self, ecfg: dict, today: date) -> str | None:
        """The planner is a paid run and a failed send retries hourly, so its result is kept for the day."""
        from . import brief
        pres = None
        if self.planner is not None and C.value(ecfg, "claude.planner.enabled"):
            kept = get_settings(self.conn).get("state.brief.planner")
            if isinstance(kept, dict) and kept.get("day") == today.isoformat() and isinstance(kept.get("result"), dict):
                pres = kept["result"]
            else:
                try:
                    pres = self.planner.run(self.conn, ecfg, today, calendar=self.calendar)
                except Exception as e:   # the brief still goes out, plain, saying why
                    self.conn.rollback()
                    pres = {"ok": False, "error": f"{type(e).__name__}: {e}"[:300]}
                keep = {k: pres.get(k) for k in ("ok", "verdict", "applied", "staged", "error", "line")}
                keep["ok"] = bool(keep["ok"])
                keep["applied"] = list(keep["applied"] or [])
                keep["staged"] = list(keep["staged"] or [])
                set_setting(self.conn, "state.brief.planner", {"day": today.isoformat(), "result": keep})
                self.conn.commit()   # before the send: _run rolls back on a failed send
        out = brief.send(self.conn, ecfg, today, self.mailer, self.calendar, planner=pres)
        if pres and pres.get("ok"):
            out += f" · planner: {pres.get('line') or pres.get('verdict')}"
        elif pres:
            out += f" · planner failed: {pres.get('error')}"
        return out

    def _canvas_read(self, ecfg: dict, now: datetime, st: dict, did: list[str]) -> None:
        """Task stats 1s: "Read what Canvas still knows", asked from the page (POST /api/stats/canvas/states). The request is cleared
        and committed FIRST, so a read that crashes is never asked again by itself; then canvas.states_job (which reads Canvas before
        it writes) runs as a job of its own, `canvas_states`, logged with its summary line. A request older than STUCK_AFTER, or one
        no Canvas module here can serve, is cleared with nothing run. Free, no switch: it runs only on his tap."""
        req = st.get("state.stats.canvas_read")
        if not isinstance(req, dict) or not req.get("requested"):
            return
        stamp = str(req["requested"])
        days = req.get("days_back")
        set_setting(self.conn, "state.stats.canvas_read", {"last_asked": stamp})
        self.conn.commit()
        if not (self.canvas and self._recent(stamp, now) and type(days) is int and 1 <= days <= 730):
            return
        mine = {k: v for k, v in st.items() if k != "state.last_fail.canvas_states"}    # his tap, not a retry: an hour's wait never holds it
        self._run("canvas_states", now, mine, did, lambda: self.canvas.states_job(self.conn, ecfg, now, days), mark=stamp)

    @staticmethod
    def _recent(stamp, now: datetime) -> bool:
        from .summary import STUCK_AFTER
        try:
            return now - datetime.fromisoformat(str(stamp)[:16]) < STUCK_AFTER
        except ValueError:
            return False

    def _refresh(self, ecfg: dict, now: datetime, did: list[str]) -> None:
        """What the Today tab's Refresh asks for: every enabled sweep now (one that fails does not stop
        the rest), then the planner, which judges what they found and writes the summary; the light
        summary run when the planner is off. No brief is mailed. The request is cleared first, so a
        crash here cannot loop; `state.refresh.last` is what the UI reports when it is over."""
        stamp = now.strftime("%Y-%m-%dT%H:%M")
        set_setting(self.conn, "state.refresh.requested", None)
        set_setting(self.conn, "state.refresh.running", stamp)
        self.conn.commit()
        started = time.monotonic()
        parts: list[str] = []
        ok = True
        try:
            for name, mod, key in (("mail", self.mail, "sources.mail.enabled"), ("canvas", self.canvas, "sources.canvas.enabled"),
                                   ("calendar", self.calendar, "sources.calendar.enabled"), ("slack", self.slack, "sources.slack.enabled")):
                if not (mod and C.get(ecfg, key)):
                    continue
                try:
                    out = mod.sweep_job(self.conn, ecfg, now)
                    set_setting(self.conn, f"state.last_run.{name}_sweep", stamp)       # the interval restarts from here
                    self.conn.commit()
                    parts.append(f"{name}: {out or 'nothing new'}")
                except Exception as e:
                    self.conn.rollback()
                    parts.append(f"{name} failed ({type(e).__name__}: {str(e)[:80]})")
            if self._triage_on(ecfg) and self.triage.pending(self.conn, 1, now.date()):
                try:                                         # the mail the sweep just found, read before the planner writes its verdict
                    tri = self.triage.run(self.conn, ecfg, now.date(), at=stamp)
                    set_setting(self.conn, "state.last_run.mail_triage", stamp)
                    self.conn.commit()
                    parts.append(f"mail triage: {tri.get('line')}" if tri.get("ok") else f"mail triage failed ({tri.get('error')})")
                except Exception as e:
                    self.conn.rollback()
                    parts.append(f"mail triage failed ({type(e).__name__}: {str(e)[:80]})")
            res = None
            try:
                if self.planner is not None and C.value(ecfg, "claude.planner.enabled"):
                    res = self.planner.run(self.conn, ecfg, now.date(), calendar=self.calendar)
                    if res.get("ok"):
                        parts.append(f"planner: {res.get('line') or res.get('verdict') or 'ran'}")
                elif self.summary is not None:
                    res = self.summary.run(self.conn, ecfg, now.date(), calendar=self.calendar, at=stamp)
                    if res.get("ok"):
                        parts.append("summary rewritten")
            except Exception as e:
                self.conn.rollback()
                res = {"ok": False, "error": f"{type(e).__name__}: {e}"[:300]}
            if res is not None and not res.get("ok"):
                ok = False
                parts.append(f"Claude run failed ({res.get('error') or 'unknown error'})")
        finally:
            line = (" · ".join(parts) or "nothing is switched on to sweep")[:1000]
            set_setting(self.conn, "state.refresh.running", None)
            set_setting(self.conn, "state.refresh.last", {"at": stamp, "ok": ok, "line": line})
            log_run(self.conn, "refresh", int((time.monotonic() - started) * 1000), ok=ok, summary=line if ok else None, error=None if ok else line)
            self.conn.commit()
        did.append(f"refresh: {line}")

    def _triage_on(self, ecfg: dict) -> bool:
        return bool(self.triage is not None and C.get(ecfg, "sources.mail.enabled") and C.get(ecfg, "sources.mail.suggest.enabled"))

    def _mail_triage(self, ecfg: dict, now: datetime, st: dict, did: list[str]) -> None:
        """Read the new mail the sweep kept (SPEC §8.5): only when there is some, and no more often
        than sources.mail.suggest.minutes, so an empty inbox costs nothing and a busy one one run
        per interval. A failed run backs off an hour like every job; the mail waits."""
        try:
            floor = max(1, int(C.get(ecfg, "sources.mail.suggest.minutes", 30)))
        except (TypeError, ValueError):
            floor = 30
        last = st.get("state.last_run.mail_triage")
        try:
            if last and now - datetime.fromisoformat(str(last)[:16]) < timedelta(minutes=floor):
                return
        except ValueError:
            pass
        if not self.triage.pending(self.conn, 1, now.date()):
            return

        def job() -> None:
            res = self.triage.run(self.conn, ecfg, now.date(), at=now.strftime("%Y-%m-%dT%H:%M"))
            if not res.get("ok"):
                raise RuntimeError(res.get("error") or "no result")
            did.append(f"mail_triage: {res.get('line')}")      # the run logged itself (kind mail-triage, with its cost)
        self._run("mail_triage", now, st, did, job, mark=now.strftime("%Y-%m-%dT%H:%M"))

    def _auto_summary(self, ecfg: dict, now: datetime, st: dict, did: list[str]) -> None:
        """Rewrite the Today summary when Python says it is stale (summary.stale): at once when the
        last one is older than claude.summary.auto_minutes, otherwise when it is. Yesterday's summary,
        or none at all, waits for the morning: the brief's planner writes it, and this covers a
        deployment with no brief or a planner that failed."""
        if self.summary is None or not C.value(ecfg, "claude.summary.auto"):
            return
        today = now.date()
        s = self.summary.get(self.conn, today, ecfg)
        if s is None or s.get("day") != today.isoformat():
            if now.strftime("%H:%M") < str(C.get(ecfg, "notify.morning_brief.time", "06:30") or "06:30"):
                return
            if s is None and not self._open(ecfg):
                return
        elif not s.get("stale"):
            return
        else:
            try:
                age = now - datetime.fromisoformat(str(s.get("at"))[:16])
            except ValueError:
                age = timedelta(days=1)
            try:
                floor = max(1, int(C.get(ecfg, "claude.summary.auto_minutes", 10)))
            except (TypeError, ValueError):
                floor = 10
            if age < timedelta(minutes=floor):
                return

        def job() -> None:
            res = self.summary.run(self.conn, ecfg, today, calendar=self.calendar, at=now.strftime("%Y-%m-%dT%H:%M"))
            if not res.get("ok"):
                raise RuntimeError(res.get("error") or "no summary")
            did.append("today_summary: rewritten")      # the run logged itself (kind today-summary, with its cost)
        self._run("today_summary", now, st, did, job, mark=now.strftime("%Y-%m-%dT%H:%M"))

    def _ripples(self, ecfg: dict, now: datetime, st: dict, did: list[str]) -> None:
        """Run one connected group of queued tasks (design §8.1). Off empties the queue, so switching
        ripples on later starts clean. The queue's stamps are the wall clock's (`now_iso`), so the
        stale rows and the due group are judged on it, never on the tick's local `now`. A failed run
        backs off an hour like every job; its rows stay queued (a group that fails twice is set aside)."""
        if self.ripple is None:
            return
        try:
            if not C.value(ecfg, "claude.ripple.enabled"):
                self.ripple.clear(self.conn)
                self.conn.commit()
                return
            aside = self.ripple.drop_stale(self.conn)
            if aside:
                log_run(self.conn, "ripples", 0, ok=True, summary="set aside unrun: " + ", ".join(f"Task-{t}" for t in aside))
            self.conn.commit()
            ids = self.ripple.next_group(self.conn, ecfg)
        except Exception:
            self.conn.rollback()        # never leave this thread holding the write lock (every UI Apply would wait on it)
            raise
        if not ids:
            return

        def job() -> None:
            res = self.ripple.run(self.conn, ecfg, ids, now.date(), at=now.strftime("%Y-%m-%dT%H:%M"))
            if res.get("unavailable"):          # Claude cannot run here: the run logged it once today; back off an hour, no second row
                set_setting(self.conn, "state.last_fail.ripples", now.strftime("%Y-%m-%dT%H:%M"))
                self.conn.commit()
                did.append("ripples: waiting, Claude cannot run on this machine")
                return
            if not res.get("ok"):
                raise RuntimeError(res.get("error") or "no result")
            did.append(f"ripples: {res.get('line')}")       # the run logged itself (kind ripple, with its cost)
        self._run("ripples", now, st, did, job, mark=now.strftime("%Y-%m-%dT%H:%M"))

    def _tags(self, ecfg: dict, now: datetime, st: dict, did: list[str]) -> None:
        """Task stats 1b: one tagging run a tick at most (tagging.job), asked first whether there is a group to run, so an
        idle tick writes nothing (but the stamp, once). A failure of that question is the job's own: it runs, fails, is
        logged and backs off an hour. Every branch of the job commits; the run logs itself (kind tagging, with its cost).
        With claude.tagging.enabled off it runs only the owner's request (Settings → Stats, a tap: the backfill, re-tag, the
        seed), which tagging.due answers with one read; no request, nothing runs and nothing is written."""
        try:
            go = tagging.due(self.conn, ecfg, now)
        except Exception:
            self.conn.rollback()        # never leave this thread holding the write lock (every UI Apply would wait on it)
            go = bool(C.value(ecfg, "claude.tagging.enabled")) or tagging.current_request(self.conn) is not None

        def job() -> None:
            line = tagging.job(self.conn, ecfg, now)
            if line:
                did.append(f"{tagging.JOB}: {line}")
        if go:
            self._run(tagging.JOB, now, st, did, job, mark=now.strftime("%Y-%m-%dT%H:%M"))

    def _highlights(self, ecfg: dict, now: datetime, st: dict, did: list[str]) -> None:
        """Task stats 2: one highlight draft a tick at most (highlights.job), asked first whether there is one to run, so an
        idle tick writes nothing (but the stamp, once). Off, with no detail project, Claude unavailable today, at the hourly
        cap or when the day rests (its failures or its dollars, taps included): nothing runs. Every branch of the job commits;
        the run logs itself (kind highlight, with its cost). A failure of the question backs off an hour like the job's."""
        try:
            go = highlights.due(self.conn, ecfg, now)
        except Exception:
            self.conn.rollback()        # never leave this thread holding the write lock (every UI Apply would wait on it)
            go = bool(C.value(ecfg, "claude.highlights.enabled"))

        def job() -> None:
            line = highlights.job(self.conn, ecfg, now)
            if line:
                did.append(f"{highlights.JOB}: {line}")
        if go:
            self._run(highlights.JOB, now, st, did, job, mark=now.strftime("%Y-%m-%dT%H:%M"))

    # ---- the thread --------------------------------------------------------------------------

    def start(self, interval_s: int = 30) -> None:
        if get_settings(self.conn).get("state.refresh.running"):       # a refresh the last process died in
            set_setting(self.conn, "state.refresh.running", None)
            self.conn.commit()
        if self.ripple is not None:
            self.ripple.set_waker(self.wake)     # an Apply that queued an outcome ticks at once

        def loop():
            while not self._stop.is_set():
                self._wake.clear()
                try:
                    self.tick()
                except Exception:
                    traceback.print_exc()
                self._wake.wait(interval_s)
        self._thread = threading.Thread(target=loop, name="factotum-scheduler", daemon=True)
        self._thread.start()

    def wake(self) -> None:
        """Tick now instead of at the next interval (the API calls this after storing a refresh request)."""
        self._wake.set()

    def stop(self) -> None:
        if self.ripple is not None:
            self.ripple.set_waker(None)
        self._stop.set()
        self._wake.set()
