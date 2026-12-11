# Conventions: Notifications (the app's push, the badge)

Moved whole from `CLAUDE.md` on 2026-11-26 (nothing reworded). Read this file before touching this area; each bullet names the
code and, where one exists, the test that pins it. The always-loaded rules are in `CLAUDE.md`; the other areas are beside this file.

- **The app's own notifications are the one sender** (2026-12-11, ntfy removed; `factotum/notify.py` is deleted): a reminder, the "free now"
  notice, the evening review nudge and the public page's reminder go only to the devices in `push_subscriptions` (`app_push.send_all`).
  `app_push.delivered(result)` says whether a device took a notice, and a row is marked sent only then: `reminders.fire(conn, cfg, now,
  device_push=None)` and `free_now(conn, cfg, today, device_push=None)` leave a reminder pending when no device took it, and a send that
  raises leaves it pending too (the scheduler says so in the Log once an hour). The scheduler runs reminders and "free now" only while
  `app_push.device_count` is above 0; the review nudge's Log line is "N items", or "nothing delivered: the app has no device that took it
  (N items waiting)" (`app_push.NO_DEVICE`). The Plaud sync's failure alert (`sync_file._alert(conn, cfg, device_push=None)`) goes to the app
  (tag `sync`, opening `/log`) and falls back to the brief's mailbox when no device took it or the push raised. `GET /api/push` no longer
  answers `provider`. **Kept on purpose:** `reminders.SOURCE = "ntfy"`, the batch source a notification's Done, Snooze and outcome write (the
  app's buttons always wrote it), so `definitions.OWNER_BATCHES`, `NOT_TAKING_ON_REMINDER`, Stats and History read old rows and new alike;
  the column `reminders.ntfy_seq`, no longer written; `/r/<token>?a=open` (and the bare `/r/<token>`), which only an old ntfy notification
  carries and which still opens the task; `notify.ntfy.topic` in `config.MASKED`. **Leftovers** of an older install are ignored quietly
  (`core.md`). Tests: `tests/test_no_ntfy.py` (`::test_a_left_provider_never_switches_reminders_off`,
  `::test_with_ntfy_on_in_the_file_and_no_device_a_reminder_waits`, `::test_an_old_notifications_open_link_still_answers`,
  `::test_a_notifications_done_still_writes_the_source_history_reads`, `::test_the_sync_failure_alert_goes_to_the_app_when_a_device_took_it`,
  `::test_the_sync_failure_alert_falls_back_to_the_mail`).
- **A reminder's notification opens its task on a tap and carries Done and Snooze 1 h** (2026-11-10; `reminders.notice`): the buttons
  are the reminder's token links (`/r/<token>?a=done`, `?a=snooze`), and a task that is no longer open gets no buttons. (The rule of
  2026-11-02, no `Click` header on an ntfy push so its buttons could be reached, ended with ntfy on 2026-12-11.)
- **The manifest must be requested with `crossorigin="use-credentials"`** (2026-11-10): otherwise Access
  answers it with its login page. The iPhone fetches the touch icon without the cookie, so it is inlined
  in `index.html` (a file behind Access drew a letter).
- **The service worker has no fetch handler, ever** (2026-11-10): it would let the worker store or
  serve the app and make it stale. `/sw.js` is served from its own route with no-cache and is not in
  `api.STAMPED` (the browser re-checks a worker on each navigation; a worker change must not reload
  open pages).
- **The push key pair is `push-keys.json` beside the database** (2026-11-10): 0600, never in git,
  never in an `/api` answer but its public half. Only `GET /api/push` and subscribe make one, and a
  new pair empties `push_subscriptions` (every device was bound to the old key). The scheduler never
  makes one: missing or unreadable at send time is a `KeyFileError`, nothing sent, the reminder
  waits, the Log says why. An unreadable file is never overwritten; fix or delete it by hand.
- **A notification's look is defined twice** (2026-11-10): Safari shows the declarative payload
  (`app_push.payload`) without running the worker; other browsers run `sw.js` `shape()` on the same
  JSON. Change both together. No `mutable` member: with it Safari would run the worker and wait on it.
- **`app_push.send_all` makes every network call before its first write, then commits the device
  rows itself** (2026-11-10): a 410 removal must survive the caller's rollback. It raises
  `NothingSent` when no device took it.
- **The payload is at most 3993 bytes of plaintext** (2026-11-10, `webpush.MAX_PLAINTEXT`, one
  4096-byte record): `payload()` trims the body, then the title, then drops the buttons last; it never
  cuts `navigate`, the tag or `data`, so a new notice must keep those short (one too large is refused
  by `encrypt` and recorded as a failure).
- **The server posts only to known push services** (2026-11-11, the stage review): `app_push.endpoint_problem`
  checks a subscription's host at subscribe AND before every send (Google, Mozilla, Apple, Microsoft,
  `.invalid`, plus `notify.app.push_hosts`; never an IP, `localhost` or a numeric host). Without it,
  anyone who reaches `/api/push/subscribe` makes the server POST wherever they like. Never repeat a
  push service's response body in a route, a row or the Log: status and host only.
- **The permission is asked first thing in the tap handler** (2026-11-10, `pushOn`): an `await`
  before `Notification.requestPermission()` makes iOS refuse it.
- **Notification buttons use the reminder's token links, which stay behind the sign-in**
  (2026-11-10): never add `/r/*` or `/sw.js` to an Access bypass; a button that gets a redirect, an
  error or no network opens the task page.
- **A device's links are built on its own origin** (2026-11-10, `push_subscriptions.origin`), so the
  dev instance's test notifications open the dev instance.
- **`app_badge` is a top-level integer in the declarative payload, never inside `notification`** (2026-11-11):
  WebKit moved it out in 2025; a nested one crashed an update path. A wrong type makes Safari hand the push to
  the worker, which still shows it.
- **The count only rides on pushes that are sent anyway** (2026-11-11; `app_push.with_badge` in `send_all` and
  `send_test`): never send a push to move the number; every push must show a notification.
- **`notify.app.badge` is on when absent** (2026-11-11): it costs nothing and sends nothing, so it is not a paid
  or mailing switch and not in `PAID_SWITCHES`.
- **iOS ignores manifest `shortcuts`, and Chromium re-reads an installed app's manifest lazily** (2026-11-11): a
  changed shortcut may need a reinstall to show.
- **The public page's reminder is one push per stale episode, tagged `stats`, opening `/stats/publish`** (2026-11-27, task stats 2; `stats_publish.stale_job`,
  `notice`, `brief_line`, `later`, the daily job `stats_stale` at `notify.review_time`): free (Python only), on when absent (`stats.publish.remind`), inert
  without `stats.publish.folder` and a folder Publish. The app's payload is `{"title": "Your public work record", "path": "/stats/publish", "tag": "stats",
  "urgency": "normal", "ttl": 86400}`, sent through `device_push` only (since 2026-12-11; its Log line ends "told by app", or says "nothing
  delivered: the app has no device that took it …"). The episode is told once (`state.stats.stale_told`, written
  also when nothing delivered), the brief carries a line after "Waiting on" only while the page is still stale, and "Remind me later" sets `until` to
  today plus `stale_days`. The tag `stats` has not yet been seen on an iPhone (the tag `ho-12` rule of handoff.md stands: keep tags short). For a
  withdrawn highlight or a project no longer named the sentence still says "its numbers have changed" (OPEN_POINTS). Tests:
  `tests/test_publish_stale.py`, `::test_the_brief_line_ends_when_the_page_is_no_longer_stale`; the path opens the preview through
  `tests/test_public_page.py::test_the_reminders_path_opens_the_preview`.
