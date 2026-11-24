# The assistant, stage 2B (the page: the bar, the focus line and the stack on every task tab, Settings, Chat's session threads, the field checklist): Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task by task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Make Assist mode, which stage 2A built and deployed on the server only, reachable from the page. Talk starts a voice session from any task tab. A bar with a focus line follows the session onto every tab, and a stack holds the numbered list the owner heard and the last four exchanges. Opening a task or tapping a numbered row brings that task into focus, and the listening device says its name before a spoken change can act on it. A second device shows the remote bar. Settings gains the assistant's switch, and Chat lists each spoken session's thread, read-only. Review aloud on the Review tab draws exactly the bar it draws today. This plan revises the 2B plan written before 2A was built: every interface here is the one at `8fb301c` (deployed; `main` = the branch `assistant`), and the items 2A's reviews carried to 2B are placed (Planner's calls). This is the deploy the owner notices.

**What this deploy changes for the owner** (the whole list; each line is checked against the code at the deploy's commit in Task 10):
1. **Talk.** A Talk button sits in the header on Today, Timeline, Projects, Search and Review. On a phone's task page, where the header is hidden, it sits in the page's own top row. It shows only when no voice session is live on this device, the assistant is on (`assistant.enabled`, on when absent), and Review aloud is ready (`review.aloud.enabled` and the speech extra installed). It never shows on Chat, Log or Settings.
   - With nothing open, Talk asks for the microphone (with listening on), says nothing, and listens (design D16).
   - With a task open (the phone's task page, or exactly one row opened in place on a desktop), it says that task's line first.
2. **The bar on every tab.** While a session is live on this device, the bar is drawn on every tab, the phone's task page included.
   - In Assist mode it gains one line, the focus line, "▸ 2 · Renew the parking permit". The line is dimmed and says "(not said yet)" until the task's line has been heard on this device. A tap on it goes to the task.
   - The typed box's hint changes to Assist mode's words ("Ask or answer: what's overdue, the second one, done…").
3. **The stack** is drawn on the task tabs (Today, Timeline, Projects, Search, Review, an opened task); Chat, Log and Settings get the bar only. It holds:
   - the numbered list the owner heard: the server's rows, with numbers that never move, a closed row struck through in its place, and a row's state read, closed since, changed since or gone;
   - the last four exchanges: what he said, what was said back, a model's sentence that was written but not said marked "written, not said", and the tasks named as links.
   At 1280 px and wider the stack is a right-hand column; narrower, it sits above the tab's list. On a phone the conversation block starts folded. Tapping a numbered row brings that task into focus, and its name is said.
4. **Opening a task brings it into focus** (design call 38). On a phone a tap on a row does this; on a desktop, the chevron, a double-tap, `e`, a Top tile's double-tap, a link in the stack. A single selection tap on a desktop does NOT (Planner's call 6), nor do `j` / `k`.
   - Opening a task during Review aloud brings it into focus and says its name instead of pausing; "back to review" (said, or the "Review aloud" button on Review) returns and brings the page back to the Review tab (Planner's call 5).
   - Leaving the Review tab no longer ends a session that started with the assistant on: the bar follows to the other tab.
5. **A second device** (or a second tab) shows the remote bar, "Talking on iPhone · ▸ <task>", with Take over and Close. Opening a task on the desk while the phone is in Assist mode moves the phone's focus, and the phone says the name. A phone in Review mode is not moved by the desk (Planner's call 7).
6. **Review aloud on the Review tab, for someone who never taps Talk:**
   - **What stays.** The same "Review aloud" button, the same bar markup, the same words, the same answers to every Review word (keep, done, later friday, next, back, undo, apply, yes, no, the checkpoint, stop, pause).
   - **What is new: the start names a mode** (`mode: "review"`, Planner's call 3), so with the assistant on the session may leave Review:
     - "what's overdue", "anything overdue", "what's most important", "what should I work on", "what's pinned", "who am I waiting on", "<project> tasks", "go through the <project> ones", "I've got ten minutes", "what's due this week", "how many open tasks" and "where were we" are now answered by the server with a list or a pick, and the session switches to Assist mode (the focus line and the stack appear, on the Review tab too);
     - "actually, keep it" is now Keep without a model turn;
     - Claude, answering a sentence, may answer a ranked or listed question with a list (Ruling 20), which also switches.
     A bare "for <project>" at a Review item still goes to Claude as today (Ruling 15).
   - **With `assistant.enabled` off**, Review aloud behaves exactly as at `8fb301c`: leaving Review ends the session, a task page pauses it, and the media keys act on Review only.
7. **Earbuds on every tab.** In earbud mode the media keys now act on every tab where the bar is drawn, in a session started with the assistant on.
   - Play, pause and stop act as on Review.
   - In Assist mode, Previous says the focus's line again, and Next does nothing until stage 3 (stepping through a list).
8. **Settings.** Settings → Review gains:
   - the switch "Talk on every tab (the assistant)" (`assistant.enabled`), with its costs;
   - a link "What to try with Talk on the phone" (`/static/assist-field.html`).
   Answer sentences' hint gives the measured costs.
9. **Chat** lists the voice sessions in a group of their own, "Spoken sessions" (the newest ten). Each opens read-only: what he said, what was said back, and a model's unsaid sentences marked "written, not said". There is no Send box and no Delete. His own threads keep their list of 30.
10. **What costs money.** Talk itself, the fast path (every short ask above) and the voice are free. A sentence the fast path does not take goes to Claude while "Answer sentences with Claude" (`review.aloud.sentences`, on when absent) is on.
    - About 1 cent a model turn once warm, 1.4 to 3.8 s to the first word.
    - About 6.5 cents for a session's first model turn on a cold prompt cache, 2.2 to 2.4 cents warm.
    - At most $1.00 a session, summed in Python.
    - All at API prices, measured 2026-11-24; on a subscription not a bill.
    - The prompt now tells the model to write nothing after a list (it wrote "Nothing to add.", never spoken: a few tokens a turn saved).
11. **What is stored, now bounded.** Each session's thread keeps, two messages a turn: what he said (at most 300 characters), what was said back (at most 600) and a model's unsaid sentences (at most 2,000 characters). The thread, the records of what the model was handed (`assistant_seen`, `assistant_read`) and the ended session lists (walks of kind `list` and `one`) are now deleted at night 90 days after their session ended. This is `review.aloud.turns_keep_days`, the same file-only number that already prunes `aloud_turns`: at least 31, 0 never. The live session's records are never touched. Review's own pass is never pruned.
12. **Smaller changes.**
    - A reminder's Done or Snooze from a notification now counts as a press: it drops a voice turn still in flight, as any tap does.
    - A task whose goal's date has passed is said "It was needed by October sixth, for …" instead of "It's needed by …".
13. **At the deploy.** The page reloads (app.js, app.css and index.html change the build stamp: an open page shows "Update ready", or reloads on return), and a live session ends at the restart, as at every restart.

**Architecture:**
- **The server** (Tasks 3, 4) gains only what the page needs and what 2A carried:
  - `mode` beside the say answer's extras, and a model turn's final read with them;
  - the strip's thread id, and the walk rows' `changed`;
  - the session threads listed apart on the Chat route, and a thread's origin;
  - the nightly pruning; the reminder's press; the eager drop of an open Claude turn when a typed turn moves the focus;
  - one wording, two prompt lines;
  - the command's carried fixes and the survivors' tests.
- **The page** (Tasks 5 to 9) is built so that Review mode is provably unmoved:
  - **Task 5** freezes the aloud controller of `8fb301c` (`tests/js/aloud_8fb301c.js`) and adds the four helpers the controller asks of the page. Every start names a mode, and the page token is kept in memory. A node differential holds a whole Review aloud session on the Review tab to the frozen controller's calls and bar words, except the start's `mode`.
  - **Task 6** adds Assist mode to the bar: Talk, the focus line, heard reports, following, the remote bar, the switch both ways, opening a task, the keys off Review.
  - **Task 7** adds the stack.
  - **Task 8** adds the phone.
  - **Task 9** adds Settings, Chat and the field checklist.
- **A session holds a page token or it does not.** A session without a page token is Review-only for its life: the assistant was off at its start, or it was started by `8fb301c`'s page. For it the page keeps every behaviour of `8fb301c` (Planner's call 2). So `tests/test_aloud_page.py`, whose stubbed start answers carry no page token, stays wholly unedited.
- **No migration**: no schema change and no new config key.

**Tech Stack:** plain JS in `factotum/web/app.js` (one script, no build step), `app.css`, `index.html`, a static `assist-field.html`; Python 3.12, FastAPI, SQLite; node 20 for the page tests (the controller cut out of `app.js` and run with stubs, as `tests/test_aloud_page.py` does); Chromium through playwright for the soak and the look.

**Spec:** `docs/superpowers/specs/2026-11-22-assistant-design.md`:
- §5.3 (the focus, heard, who may report), §5.4 (presses), §5.10 (the page) and §5.16 (the routes);
- §9.3 (the page's four commits; "In the browser at 390 px");
- §12.1 rows 8, 11, 12, 13, 20, 32 and 38.
The owner's decisions (`docs/superpowers/research/2026-11-22-assistant/10-decisions.md`) win over all of it; decisions 1, 6, 16, 17 and 18 bind this plan. The kept record of 2A: `/home/robert/factotum/.superpowers/kept/assistant/stage2a/` (`carried-to-2b.md`, `progress.md`, `final-review-safety.md`, `final-review-deploy.md`). Where this plan departs from the design, the old 2B plan or the carried list, "Planner's calls" says so.

## Design item → task

| Design item / carried item | Task |
|---|---|
| Ruling 29: leaked `aloud-keeper` threads; the ear-touch test; the statement-count test's `aloud-job` blind spot | 1 |
| The soak tool's three faults (sentence timing, the listener check, `--dry-sentences`) | 2 |
| Server: say / reply `mode` and extras; the strip's `thread_id`; walk rows' `changed`; Chat's `sessions` and a thread's `origin`; pruning; `/r/{token}` press; eager drop; "needed by" past; the prompt's two lines | 3 |
| The command: `--db` by `samefile`, "closed" after the stop, a signal-killed turn's `runs` row, the DELETE-journal file; survivors F1, F5, F15, F16; the class test's four undriven paths | 4 |
| (a) `aloudSurface`, `aloudFrontKey`, `aloudMode` (+ `aloudAssistOk`); a mode on every start; the page token in memory; the frozen controller and Review's parity | 5 |
| (b) Assist mode beside Review mode in the bar: Talk, the focus line, heard, following, remote bar, `POST /api/assistant/review`, choice questions, opening sets the focus | 6 |
| (c) `render` no longer ends or pauses a session that holds a page token; keys and media keys off Review (without rewriting the two pinned tests: Planner's call 2) | 6, 8 |
| (b) the stack (`#assist`): the numbered list, the pending list, the strip, row taps, `.infocus`, plain text | 7 |
| (d) the phone's CSS, Talk in the header and the task page's top row, `body.page-on .aloud` for token sessions | 8 |
| `assistant.enabled` control; Chat's read-only session threads; the owner's field checklist | 9 |
| SPEC, SETUP §18 / §23, CLAUDE.md | 10 |
| The look at 1280×900 and 390×844, the soak on both builds, a terminal session, timings, the one paid check | 11 |

## Global Constraints

- **Where.**
  - Work in `/home/robert/factotum/.worktrees/spoken-review`, branch `assistant`, from `8fb301c` (= `main`, deployed 2026-11-24 02:17 PST).
  - `/home/robert/factotum` outside `.worktrees` is the owner's LIVE system. A builder never writes there, never reads its `.env` or `config/factotum.yaml`, and never touches port 8750. Task 11's servers point at that config by `FACTOTUM_CONFIG`; the process reads it, and the builder never opens it.
  - The service serves `factotum/web/` from the main checkout's disk, so nothing of this plan is committed to `main` before the deploy. The lead merges and deploys.
- **A database to try things on** is a backup-API copy, never `cp`, each copy in a folder of its own:
  `/home/robert/factotum/.venv/bin/python -c "import sqlite3,sys; s=sqlite3.connect('file:/home/robert/factotum/data/factotum.db?mode=ro', uri=True); d=sqlite3.connect(sys.argv[1]); s.backup(d); d.close(); s.close()" "$DIR/copy.db"`.
  A copy has no push key file, so `GET /api/push` there empties `push_subscriptions`. That is harmless on a copy and never reachable on the live file; nobody opens Settings → Notifications on a copy to "fix" it.
- **A dev server.**
  - Start it on its own line, from its tree as the working directory. Never after `cd … &&`, never under `env`, never piped through `tail` or `head`.
  - Its WHOLE `PATH` is `/usr/bin:/bin`, so no `claude` can be found. It always runs with `--no-scheduler`, on port 8751 or above. Read its PID from `ss -ltnp 'sport = :8751'` and stop it with `kill <PID>`, never `pkill -f`.
  - Before any voice session on a dev copy that is not Task 11's paid step, switch sentences off on that copy with `PUT /api/settings` and the body `{"values": {"review.aloud.sentences": false}}`. Confirm it through `GET /api/aloud`, which must say `"sentences": false`.
  - A browser script types into the command box or any panel box only lines `factotum.commands.parse` reads (checked first); never into Chat or a conversation box. Into the voice's typed box (`#aloud-type`) it types only with sentences confirmed off: those lines go to `POST /api/aloud/say` and nowhere else.
- **Tests and process** (the owner's decision of 2026-11-23; the stage-2A ledger's TEST EFFICIENCY lines):
  - The whole suite is `/home/robert/factotum/.venv/bin/pytest -q -p no:cacheprovider -rf -n 8`, run from the worktree, offline, ONCE per landed head, never two whole runs at once (`ps -eo args | grep "[p]ytest"`), its full output kept in a file. The lead records its count at `8fb301c` before Task 1; it only grows. Nothing is removed, skipped or marked xfail.
  - An implementer or fixer runs the files covering its change (named in each task's Step 4), plain, without `-n`.
  - A test that fails in a parallel run is run again ALONE and both results are reported by name: a finding about the test, never re-run until green.
  - The suite never needs a network, a GPU, a speech package or `claude`.
- **Tests that stay unedited and green at every commit** (a builder who believes one must change stops and reports to the lead):
  - `tests/test_aloud_page.py` (its 151 test functions and every `aloudBarHtml()` output it pins), `tests/test_review_page.py`, `tests/test_tray_page.py`, `tests/test_screen_page.py`, `tests/test_aloud_field.py`;
  - `tests/test_review_said.py`, `tests/review_said.py` and `tests/golden/review_said.json` (Planner's call 1);
  - `tests/frozen/*`, `tests/golden/review_walk.json`, `tests/review_parity.py`, `tests/test_review_walk_parity.py`, `tests/js/screen_db5dfbc.js`.
  `git diff 8fb301c -- <those paths>` is empty at every commit.
- **The only edits allowed to existing tests:**
  - Task 1's in `tests/test_aloud_say.py::test_the_aloud_routes_touch_the_ear` and `tests/test_assist_api.py`'s counting helper, plus `tests/conftest.py`;
  - Task 3's: one key, `mode`, added to an exact key set of an `assist_ok` say answer, and the four keys of a final reply, wherever a 2A test pins one; each such edit is named in the commit;
  - Task 4's in `tests/test_assist_cli.py` (F1) and the tests appended to `tests/test_assist_speech_overlay.py`;
  - test files appended to are named in their task.
- **The page's rules** (CLAUDE.md, binding every page task):
  - **The harness cuts the controller by pattern** (`tests/test_aloud_page.py::_controller`).
    - All new state goes on the ONE `const aloud = { … };` line.
    - Every new constant is one line, `const ALOUD_<NAME> = …;`.
    - Every new function is a top-level `function aloud…(` / `async function aloud…(`, preceded by its `// ` comment lines.
    - No other top-level statement may follow an `aloud…` function before the next comment or function; it would be cut into that function's text.
    - Nothing is renamed: `aloudOpened()` exists already, so the function that brings an opened task into focus is `aloudFocusOpen(id)`.
  - **Functions the unedited page tests cut and run get no call to a name their harness does not stub:** `jumpTo`, `listsGroups`, `trayAnswer`, `groupsOf`, `findRow` and the others in `tests/test_screen_page.py`'s `UNIT` / `REAL`, and the cut lists of `test_tray_page.py` and `test_review_page.py`. An `aloud…` function reached in a Review-mode session on the Review tab calls only what `tests/test_aloud_page.py`'s `STUBS` defines, or other `aloud…` functions. A DOM lookup of a new element (`#assist`, `#aloud-talk`) tolerates `null`, as `aloudBar` does today.
  - **What is typed lives in `draft`.** A new text box joins `isDraftBox`, `DRAFT_BOXES` and `typingNow`. The session never makes `typingNow()` true. This plan adds no text box.
  - **Never put code after a `//` comment on a line.** `pickers.<slot> = …` goes after `const pickers`. Timers use `setTimeout` and `performance.now()`, never differences of `Date.now()`.
  - **The bar, `<audio>`, the new `#assist` and `#aloud-talk` live outside `#panel`.** A new item in front reaches the controller only through `aloudFront` in `wire()`, a press only through `aloudPress` in the capture listeners.
  - **Every stack redraw goes through `afterPress`.**
  - **On a phone one thing at the bottom.** The bar and the stack are never at the bottom. `body.kb-open`, `body.fab-on` and `.rvbar`'s rules, and `bottomRule()`, are unchanged.
  - **The permission is asked first thing in the tap handler:** Talk, Take over and Resume call `aloudUnlock()` and `aloudMicAsk()` before any `await`. The device switches stay browser storage.
  - **A session's clip that stops without ending** pauses the session as today (`aloudWatch`); a stalled or failed clip is never "heard".
  - **On the page a say's answer counts only while it is still `aloud.sayReq`.** Every new request is known by itself the same way, and its late answer touches nothing once superseded or once its session ended: `aloud.focusReq`, `aloud.nowReq`, `aloud.walkReq`, `aloud.stripReq`, `aloud.heardSeq`.
  - **The page's words come only from fixed tables:** `ALOUD_ASSIST`, `ALOUD_ROW`, `ALOUD_STRIP`, each read by a forbidden-words test ("blocked", "dependency"). Text from the server (task names, what was heard, what was said, a model's unsaid sentences, a person, a device label) is drawn only through `esc()`, the page's escaping helper (`app.js:174`: `& < > "`), inside text or a DOUBLE-quoted attribute, never single-quoted, never through `md()`.
  - **The page never sends a sentence of its own** to be spoken or to a model. It ranks, sorts, filters and counts nothing of a list.
  - **Badges are `<a class="lb" href="/t/N">`. Tab and task addresses are real paths:** a link to the Chat thread is `/chat`, never `/#…`.
  - **`/api` must never answer 401.** Every state-changing `/api` call goes through `api()` (`Content-Type: application/json`).
  - **The build stamp covers `api.STAMPED` only:** `assist-field.html` is not in it, as `aloud-field.html` is not.
- **What the page must not do with the page token:** keep it anywhere but `aloud.pageToken` (never `localStorage`, `sessionStorage`, the URL, a `data-` attribute, the DOM, `console`, a toast), or send it to any route but `POST /api/assistant/focus` and `POST /api/assistant/heard`.
- **The page tolerates `8fb301c`'s server** for the seconds between the merge and the restart, and in a server-only rollback. Every key Task 3 adds is optional to the page (`sessions` missing is `[]`, `mode` missing keeps the mode it has, `thread_id` missing draws no link).
- **`claude` runs only in Task 11's one paid step**, on a copy, through `python -m factotum assistant --sentences --ceiling 0.30`, with `claude` on that command's `PATH` alone. Everything else uses the stand-in Claude. No builder runs `chat`, `planner`, `sync-file`, `ripple`, `file-task`, `--real-claude` or `--sentences`.
- **Words.**
  - Every fixed sentence is in a table (`spoken.TEMPLATES`, `ALOUD_*`); the forbidden-words tests read them.
  - Text written by others is data on the page as on the server.
  - No person-specific fact in code or a committed file. Reports that hold task text say so on their first line and stay in a scratchpad.
- **Mutation sweep.** Before committing, each implementer mutates its own new code (a dropped `esc`, a heard report on a timer, a token check skipped, a stale-answer check removed, a `WHERE` dropped from a prune) and names any mutant that survives. A reviewer mutates in a `git archive` scratch copy, never in the worktree.
- **Commits:** one per task (two where a task says so). The message is one long plain sentence, a blank line, then exactly `Co-Authored-By: Claude Fable 5.1 <noreply@anthropic.com>` (CLAUDE.md "Rules").
- **The deploy** is one guarded line, the merge pinned to the reviewed full SHA, never a branch name (SETUP §18): `pid=$(systemctl show -p MainPID --value factotum); [ "${pid:-0}" -gt 1 ] && git -C /home/robert/factotum merge --ff-only <REV> && kill "$pid"`. No migration: the schema and the config keys are unchanged.

## Review Focus

These are the ways this plan could hurt the owner that no single task's tests would catch. Each is pinned by a named test in the task that owns the code.

1. **Review aloud drifts on the page.** A Review-mode session on the Review tab must make the calls, play the clips and draw the bar words it does at `8fb301c`. The one exception is the start's `mode`. With `assistant.enabled` off it must make them exactly. Pinned by:
   - Task 5: `test_a_review_aloud_session_is_8fb301cs_but_for_the_starts_mode` (both server shapes, seven scripts);
   - Task 5: `test_the_server_says_the_said_script_with_mode_review_as_recorded`;
   - `tests/test_aloud_page.py` unedited.
2. **A "heard" that was not heard.** A heard report goes only from the page holding the page token, with the token its clip was tagged with, and only after that tag's last clip ended or a press the server counts cut it once it had begun playing. Never on a timer, never for a clip that failed or stalled, never from the remote bar, never after a takeover. Pinned by Task 6's `test_heard_only_after_the_tags_clip_ended_or_a_counted_press_cut_it` and `test_a_page_without_the_token_never_reports_heard`.
3. **A stranger's or the model's words reach `innerHTML`.** Task names (which may be a mail's subject), what was heard, what was said, unsaid sentences, a device label, a choice's names. Pinned by Task 7's `test_hostile_text_is_drawn_as_text_everywhere_in_the_stack`, Task 6's `test_the_focus_line_the_remote_bar_and_a_choice_draw_hostile_text_as_text`, and Task 9's `test_a_session_thread_draws_its_messages_as_plain_text`.
4. **A stale read overwrites a newer state.** A `now` poll answered after a say answer, or a walk or strip fetch answered after a newer one, must never redraw an older focus, list or strip, nor make the page say a line again. Pinned by Task 6's `test_a_stale_now_never_overwrites_a_newer_answer` and Task 7's `test_an_older_walk_or_strip_answer_is_dropped`.
5. **The page token leaks or outlives its session.** Pinned by Task 5's `test_the_page_token_lives_only_in_memory` (a source scan) and Task 6's `test_a_takeover_ends_the_old_page_cleanly`.
6. **Typed words reach Chat.** A typed turn goes to `POST /api/aloud/say` only, and no `aloud…` function names a `/api/chat/` route. Pinned by Task 6's `test_nothing_typed_in_the_voice_reaches_chat`.
7. **The phone's bottom is covered.** At 390×844, a task page with a session, a list and a question must leave the page's Done / Later / More bar, the tray, the short selection bar and Review's `.rvbar` reachable. Pinned by Task 8's `test_nothing_of_the_voice_sits_at_the_bottom_of_a_phone` (CSS source) and Task 11's screenshots.
8. **Pruning deletes what is still needed.** It must never touch a live session, a session ended within the cut, Review's walks (`kind = 'review'`) or a chat thread of any other origin. Pinned by Task 3's `test_pruning_touches_only_ended_sessions_older_than_the_cut`.

---

## Pre-flight map (line numbers read at `8fb301c`; re-read before each task)

| File | What is there | Task |
|---|---|---|
| `tests/conftest.py` (autouse fixtures `:23`, `:33`, `:42`); `tests/test_aloud_say.py` `on` `:92`, `test_the_aloud_routes_touch_the_ear` `:494`; `tests/test_assist_api.py` `client` `:48`, `FOREIGN` / `_counting` `:734-760`; `factotum/aloud/keep.py` `Keeper.begin` / `stop` | the keepers | 1 |
| `tools/aloud_soak.mjs` (the sentences `:464-508`, `quarterMaybe` `:435`, the after-Stop sample `:610`, exported checks `:70-90`), `tools/aloud_soak.py` (`report` `:440-480`, `LISTENERS_PCT`) | the soak | 2 |
| `factotum/api.py`: `_with` `:1769`, `_assist_extras` `:1776`, `aloud_say` `:1823`, `aloud_reply` `:1925`, `_drop_claude` `:1987`, `assistant_strip` `:2162`, `_walk_rows` `:2186`, `chat_threads` `:2440`, `chat_thread` `:2444`, `reminder_action` `:2882`; `factotum/chat.py` `threads` `:73`; `factotum/aloud/report.py` `prune` `:188`; `factotum/scheduler.py` `_expire` `:184`; `factotum/walk.py` `snapshot` `:1184`; `factotum/spoken.py` `_why` `:1193`, `TEMPLATES` `:118`; `prompts/assistant.md` `:25`, `:41-42` | the server | 3 |
| `factotum/__main__.py` `_assistant_cmd` `:252-330`, `_not_migrated`; `tests/test_assist_cli.py` `:269`; `tests/test_assist_speech_overlay.py` | the command | 4 |
| `app.js`: `const aloud` `:75`; `aloudRedraw` `:2893`; `aloudOpen` `:2899`; `aloudOpened` `:2914`; `aloudStart` `:2925`; `aloudEnd` `:2938`; `aloudFront` `:2988`; `aloudSend` `:3753` (`front` `:3764`); `aloudSpeechStart` `:3693`; `aloudThink` `:3878`; `aloudBar` `:4147` (the gate `:4150`); `aloudMediaAction` `:3610` | the helpers | 5 |
| `app.js`: `render` `:1846` (end / pause `:1857-1858`); `aloudPress` `:3009`; `aloudCounts` `:3041`; `aloudPlayNext` `:3183`; `aloudAnswer` `:3801`; `aloudPassOf` `:3838`; `aloudClaudeEnd` `:3965`; `aloudFinal` `:3954`; `aloudLost` `:3371`; `aloudAnswerTap` `:4042`; `aloudBarHtml` `:4109`; `aloudStartHtml` `:2871`; `openPage` `:2149`; `wire` `:6523` (row taps `:6533-6542`); the `keydown` hooks `:6305`, `:6880`; the `#aloud` click listener `:6914`; `index.html` (`header.bar`, the `#aloud` line) | Assist mode in the bar | 6 |
| `index.html` `<main>`; `app.css` `main` `:53-56`; `app.js` `afterPress` `:6302`, `wireBadges` | the stack | 7 |
| `app.css` the aloud block `:1206-1284` (`body.page-on .aloud` `:1283`), the task page `:353-372`; `app.js` `taskPageHtml` `:2117` | the phone | 8 |
| `app.js` `renderSettings` `:5436` (Review aloud `:5462-5467`), `aloudFieldHtml` `:3528`, `renderChat` `:4728`, `messageHtml` `:4717`, `composer` `:1989`, `loadChatThreads` `:4651`, `threadTag`; `factotum/web/aloud-field.html`; `docs/SETUP.md` §23 (`### The assistant from a terminal` `:1436`, `### On the phone` `:1492`) | Settings, Chat, field list | 9 |

---

### Task 1: Ruling 29: every app the tests make stops its keeper (tests only)

**Model tier:** Sonnet. About 200 changed lines.

**Files:**
- Modify: `tests/conftest.py` (one autouse fixture), `tests/test_aloud_say.py` (`test_the_aloud_routes_touch_the_ear` only), `tests/test_assist_api.py` (the counting helper only).
- Create: `tests/test_keepers.py`.
- Unedited: `tests/review_said.py`, `tests/golden/review_said.json` (Planner's call 1).

**Interfaces:**
- Consumes: `factotum.aloud.keep.Keeper` (`begin()` starts the daemon thread named `aloud-keeper`; `stop()` ends it for good, joining at most `min(tick_s, 2.0)` s); `create_app` makes one per app (`app.state.keeper`, `api.py:2970`), and every `POST /api/aloud/start` calls `begin()` (`:1512`).
- Produces:
```python
# tests/conftest.py
@pytest.fixture(autouse=True)
def _stop_keepers(monkeypatch):
    """Every Keeper begun during the test, whoever made its app (a fixture, a helper, a harness such as
    tests/review_said.py's _Run), is stopped at the test's end and its thread joined (bounded); a keeper thread
    still alive after that fails the test by name."""
```
  It wraps `Keeper.begin` through `monkeypatch` to record `self` in a list, calls the real `begin`, and at teardown calls `stop()` on each recorded keeper. It then joins each recorded keeper's thread for at most 3 s and asserts none is alive. Nothing in `factotum/` changes.

- [ ] **Step 1: Find every maker of an app** that starts a session. The list to confirm by grep of `create_app(` and `/api/aloud/start` under `tests/`, at least:
  - `tests/test_aloud_say.py::_app` / `on`;
  - `tests/test_aloud_sentences.py::sent` (through `on`);
  - `tests/test_press_routes.py::_app`;
  - `tests/test_aloud_public.py` (its `client` comes from `test_assist_api`);
  - `tests/review_said.py::_Run`;
  - `tests/test_assist_turn.py`, `tests/test_aloud_api.py`, `tests/test_assist_api.py`.
  Write the list into the commit's report. The conftest fixture covers all of them, found or not; no fixture needs its own teardown.
- [ ] **Step 2: Write the failing tests** in `tests/test_keepers.py`:
```python
def test_a_test_that_starts_a_session_leaves_no_keeper_running(cfg, tmp_path, monkeypatch, request)
    # starts a session through a TestClient (speech.ready monkeypatched), never stops it; a finalizer registered BEFORE
    # the autouse fixture's teardown is not possible, so the check is the next test:
def test_no_keeper_thread_is_alive_at_the_start_of_a_test()
    # [t for t in threading.enumerate() if t.name == "aloud-keeper" and t.is_alive()] == [] (run after the one above in the
    # same file; under -n 8 the file runs on one worker in order: pytest-xdist's default distribution keeps a file's tests in
    # one process only with --dist loadfile, so the test also checks inside itself: it starts a session, calls the fixture's
    # stop list by hand (exposed as conftest.KEEPERS for this test alone) and asserts the thread is gone within 3 s)
def test_review_said_is_not_edited()
    # `git diff --quiet 8fb301c -- tests/review_said.py tests/golden/review_said.json` exits 0 (skipped when git or the commit
    # is missing, as tests/test_as_applied_parity.py::test_the_frozen_copy_is_db5dfbc does)
```
- [ ] **Step 3: Change the ear-touch test** (`tests/test_aloud_say.py::test_the_aloud_routes_touch_the_ear`).
  - The app's keeper is stopped first (`client.app.state.keeper.stop()`).
  - `touch` records `threading.current_thread().name` and counts only touches whose thread is not `aloud-keeper`.
  - The assertion stays `== 3` for the request's own touches: speak, said, say.
- [ ] **Step 4: Close the blind spot of the statement-count test** (`tests/test_assist_api.py`'s `_counting` / `FOREIGN`). It still leaves out the threads in `FOREIGN`, and now also records the names of the `aloud-job` threads that opened a connection while the counted says ran. `test_a_review_only_say_pays_only_for_the_session_thread` then asserts that none did: a Review-only typed say starts no job. So database work moved into an `aloud-job` thread fails the test instead of escaping it. `TYPED_STMTS` / `VOICE_STMTS` and the connection count stay as pinned.
- [ ] **Step 5: Run**
  - `tests/test_keepers.py tests/test_aloud_say.py tests/test_aloud_sentences.py tests/test_press_routes.py tests/test_aloud_public.py tests/test_assist_api.py tests/test_review_said.py tests/test_assist_turn.py`, plain.
  - **The proof:** the same files 20 times under `-n 8`, `for i in $(seq 20); do /home/robert/factotum/.venv/bin/pytest -q -p no:cacheprovider -rf -n 8 <files> || echo "RUN $i FAILED"; done > "$SCRATCH/t1-20.log" 2>&1`. Expected: 20 green runs. Any failure is named, run alone, and both results reported.
  - Then the whole suite once.
- [ ] **Step 6: Commit** with a message like: "Stop every voice keeper a test begins, whatever made its app, from one fixture in conftest so the harness that records Review aloud's sayings stays untouched, count only the request's own touches of the ear, and fail the statement-count test when a Review-only say does its work on a job thread, proved by twenty parallel runs of the affected files".

### Task 2: The soak tool, fixed first (sentence timing, the listener check, `--dry-sentences`)

**Model tier:** Opus. About 500 changed lines.

**Files:**
- Modify: `tools/aloud_soak.mjs`, `tools/aloud_soak.py`.
- Create: `tests/test_aloud_soak_tool.py`.

**Interfaces:**
- Consumes: the page contract the soak drives, unchanged by this plan:
  - `#aloud`, `#aloud-row`, `.aword`, `#aloud-q`, `#aloud-type`, the bar's state classes `st-*`;
  - the `data-aloud` keys `start`, `resume`, `type`, `pause`, `stop`;
  - the checkpoint's controls on Review.
- Produces (exported pure checks in `tools/aloud_soak.mjs`, tried alone in node):
```js
export function itemInFront(look)          // true when the screen the driver sees has an item in front (not the checkpoint, not the end)
export function sentenceOk(turn, dry)      // the sentence check: with dry false, it went to Claude (resp.claude), Answering came and the bar came
                                           // back to listening; with dry true, it reached the server as a turn (typed or voice), was NOT handed to
                                           // Claude (resp.claude null), and the bar came back: never requires Answering
export function outsidePanel(total, inPanel)   // Chromium's JSEventListeners less the listeners on #panel's subtree; null when either is missing
```
```python
# tools/aloud_soak.py
def listener_checks(met: dict) -> list[dict]
    # the two listener checks from the metrics (pure): "Chromium's JSEventListeners outside #panel after Stop ≤ the quarter-run figure
    # outside #panel + LISTENERS_PCT %" (ok / detail), and the old whole-page figure kept as INFORMATION (ok always True, its detail
    # the old comparison and the words "information: the count follows which Review card is drawn")
```

- [ ] **Step 1: Write the failing tests** (`tests/test_aloud_soak_tool.py`). Each runs node as a subprocess that imports `tools/aloud_soak.mjs` (its `main()` runs only when it is the entry point, so the import starts nothing). The Python report's `listener_checks` is read from the file with `ast` and executed alone: neither tool is imported into the suite's process (Planner's call 23).
```python
def test_a_sentence_waits_for_an_item_in_front()          # itemInFront({check: true}) false; ({q: 'Keep it?'}) and an item true; ({end: true}) false
def test_dry_sentences_can_pass()                         # sentenceOk({claude: false, back: true, answering: false}, true) true; the same with dry false
                                                          # false; ({claude: true, ...}, true) false (a dry sentence must never reach Claude)
def test_the_listener_check_compares_what_lies_outside_the_panel()
    # listener_checks({"quarter": {"listeners": 129, "panel_listeners": 74}, "after_stop": {"listeners": 212, "panel_listeners": 157}}):
    # the outside check ok (55 → 55), the old one present as information and ok; 55 → 70 outside fails
def test_the_soak_still_reads_only_the_pages_contract()   # source: the selectors above, and no new selector of #assist or #aloud-talk
                                                          # in the Review-mode timeline (the soak is Review mode's check)
def test_a_spoken_nothing_to_add_is_a_finding()           # source: the driver records a finding when a said reply text contains
                                                          # "Nothing to add" (final-review-safety D: never spoken in Review mode)
```
- [ ] **Step 2: Run.** Expected: FAIL.
- [ ] **Step 3: Implement.**
  - **Sentence timing.** Before each sentence, the driver reads the screen. At the checkpoint it answers it as the owner would (the "Keep going" control, or the spoken "keep going" clip it already has), and it waits up to 60 s for an item in front. A sentence sent with no item in front is a failed check, "sentence i: an item in front", never sent.
  - **`--dry-sentences`.** The check uses `sentenceOk(turn, dry)`; the five checks can then pass free.
  - **The listener check.** At each of Chromium's samples (`heap(label)`), take `JSEventListeners` as before. Also count the listeners on `#panel`'s subtree through the DevTools protocol (`DOMDebugger.getEventListeners` on `#panel` with `depth: -1`, `pierce: true`, summed over its nodes), and keep `panel_listeners` beside `listeners` in `R.metrics`. The pass rule becomes `listener_checks`' first check. The panel is rebuilt by every `render()`, so nothing accumulates there unseen, and what can leak (window, document, `#aloud`, `<audio>`, the tray) is compared on equal terms. The init script's own count ("listeners after Stop ≤ baseline") stays as it is.
  - The module docstring and `aloud_soak.mjs`'s header say all three, with the date.
- [ ] **Step 4: Run** `tests/test_aloud_soak_tool.py tests/test_assist_cli.py` (the latter reads `TURN_WORST_USD` from the tool). Then the tool itself, free, on `8fb301c`'s page:
  - a backup-API copy in a scratch folder;
  - `tools/aloud_soak.py --copy-of "$DIR/copy.db" --minutes 8 --sentences 5 --dry-sentences --out "$DIR/soak"` from the worktree. Free: sentences off, the matcher answers.
  Expected: exit 0. The five sentence checks pass, each sent with an item in front. The outside-panel listener check passes. The report's first line is the warning. The scratch folder is never committed.
  Then the whole suite.
- [ ] **Step 5: Commit** with a message like: "Fix the soak tool before the page changes: send its sentences only with an item in front, let --dry-sentences pass when the matcher answers them without Claude, and compare Chromium's event listeners outside the panel so the check no longer follows which Review card is drawn, with the old figure kept as information and the pure checks tried alone in node".

### Task 3: The server's part: what the page reads, pruning, the reminder's press, the eager drop, one wording, two prompt lines

**Model tier:** Opus. About 1,400 changed lines (two commits: code and tests, then the prompt).

**Files:**
- Modify: `factotum/api.py`, `factotum/chat.py`, `factotum/aloud/report.py`, `factotum/walk.py`, `factotum/scheduler.py`, `factotum/spoken.py`, `prompts/assistant.md`, `config/factotum.example.yaml` (the comment on `review.aloud.turns_keep_days`).
- Create: `tests/test_assist_page_api.py`, `tests/test_assist_prune.py`.
- Append to: `tests/test_press_routes.py`, `tests/test_assist_assistant.py`, `tests/test_spoken_views.py`.

**Interfaces:**
- Consumes:
  - `api._assist_extras(session_id, ecfg, today, to) -> {walk, focus, revs, row, question} | None`;
  - `api._with(answer, extra)`; `api._drop_claude(session_id)`; `api._open_claude(session_id) -> (seq | None, pressed)`; `api._press_first()`;
  - `focus.current(...) -> {walk_id, kind, key, task_id, token, how, heard, n, pending} | None`;
  - `convo.strip(conn, sid, 4)`; `chat.threads(conn, limit=30, *, sessions=False)`; `chat.SESSION_ORIGIN`;
  - `report.keep_days(cfg)` (90, `KEEP_MIN` 31, 0 never); `report.prune(conn, days, now=None)`;
  - `walk.snapshot(...)['items'][i]['changed']`.
- Produces:
```python
# factotum/api.py
# POST /api/aloud/say: for a session with assist_ok 1, the answer's extras gain `mode` ("review" | "assist", the row's mode after
#   the turn) beside walk, focus, revs; a Review-only session's answer keeps tests/test_aloud_say.py's KEYS exactly
# GET /api/aloud/reply: for an assist_ok session, an answer with done true also carries mode, focus, walk, revs (read after the turn
#   ended, on a connection of the route's own, as _assist_extras reads them); a Review-only session's answer keeps its keys
# GET /api/assistant/strip: gains thread_id (the live session's chat thread, or null)
# GET /api/assistant/walk: each row of working / pending gains `changed` (walk.snapshot's, unchanged in meaning)
# GET /api/chat/threads: {threads: chat.threads(conn) (as today, no session thread), sessions: chat.session_threads(conn)}
# GET /api/chat/threads/{id}: thread gains `origin`
# GET /r/{token} with a=done | snooze: _press_first() before reminders.act (a hand's press, as /api/add counts first); a=open counts none
# POST /api/aloud/say: after core.turn, in Assist mode, when the turn did not go to Claude, the focus token after it differs from
#   s["front"] and an open Claude turn of a smaller seq exists (_open_claude), _drop_claude(sid) (the eager drop: today its writes are
#   refused and it runs to its 60 s deadline)
# factotum/chat.py
SESSION_THREADS_SHOWN = 10
def session_threads(conn, limit: int = SESSION_THREADS_SHOWN) -> list[dict]
    # threads of origin `assistant`, newest first: threads()'s columns plus `device` and `started_at` of the session that owns the
    # thread (aloud_sessions.thread_id), joined, never another column of the session row
# factotum/walk.py
def prune_ended(conn, kinds: tuple[str, ...], before: str) -> int
    # deletes walks of `kinds` whose ended_at < before, AND whose session (walks.session_id) has ended, with their walk_items first
    # (foreign_keys is on); ValueError for any kind with shared=True (Review's "review"); inside the caller's write; returns walks deleted
# factotum/aloud/report.py
def prune_assistant(conn, days: int, now=None) -> dict
    # {"threads", "messages", "seen", "read", "walks"}: for sessions whose ended_at is before now - days: their session thread's
    # messages then the thread (origin `assistant` only; aloud_sessions.thread_id set NULL), their assistant_seen and assistant_read
    # rows, and walk.prune_ended(conn, ("list", "one"), cut); the live session and sessions ended after the cut untouched; the caller commits
# factotum/scheduler.py  _expire: after report.prune, with the same keep, report.prune_assistant; one commit; the Log part
#   "assistant records pruned N" (N the sum) when N > 0
# factotum/spoken.py
TEMPLATES["v_w_needed_past"] = "It was needed by {day}, for {name}."   # `_why` "needed" with why_day before today
```
- **The prompt** (`prompts/assistant.md`, second commit). One line after line 25: "After `assistant_view` answers, end your turn without writing any text: not even "Nothing to add."". Line 42 becomes "In assist mode the line above does not hold for pin: you can pin or unpin the focus with `focus_decide`.". Line 41 is kept verbatim, because `tests/test_aloud_assistant.py`'s REQUIRED pins it (Planner's call 12).

- [ ] **Step 1: Write the failing tests** (`tests/test_assist_page_api.py` unless named):
```python
def test_a_say_in_a_session_that_may_leave_review_names_its_mode()     # mode review start: "keep" → mode "review"; "what's overdue" →
                                                                       # mode "assist" and focus with a token; a no-mode start: KEYS exactly
def test_a_finished_reply_carries_the_mode_and_the_focus_for_assist_ok_only()   # FakeClaude turn calling assistant_view: the done
                                                                       # poll has mode "assist", focus.token, walk, revs; a Review-only
                                                                       # session's done poll has exactly today's keys
def test_the_strip_names_its_thread()                                  # thread_id == the session row's thread_id
def test_walk_rows_say_changed_since()                                 # a task changed by a batch after the list began: changed True
def test_chat_lists_session_threads_apart_and_a_thread_says_its_origin()   # threads has none of origin assistant; sessions has the
                                                                       # newest 10 with device; /threads/{id} thread.origin == "assistant";
                                                                       # 35 own threads + 3 sessions: threads still 30 own
def test_a_reminders_done_or_snooze_counts_a_press()                   # (in tests/test_press_routes.py) a live session's presses +1 and a
                                                                       # typed turn opened before it answers dropped / pressed; a=open: +0
def test_a_typed_turn_that_moves_the_focus_drops_the_open_claude_turn()  # an open Claude turn (FakeClaude hanging), then typed "the second
                                                                       # one": Assistant.drop called for that seq at once; a typed turn that
                                                                       # moves nothing leaves it
# tests/test_assist_prune.py
def test_pruning_touches_only_ended_sessions_older_than_the_cut()      # sessions: live; ended 10 days ago; ended 100 days ago; each with a
                                                                       # thread, seen, read and a list walk; a Review walk 100 days ended; a
                                                                       # Chat thread of origin today 100 days old: only the 100-day session's
                                                                       # thread, messages, seen, read, list / one walks and their items go
def test_prune_ended_refuses_reviews_walks()                           # ValueError for ("review",); nothing deleted
def test_the_nightly_job_prunes_and_says_so()                          # Scheduler._expire with keep 90: the counts in its Log text; keep 0:
                                                                       # nothing pruned
def test_pruning_never_breaks_a_later_session()                        # after a prune, a new session's start, a say, convo.thread_of and
                                                                       # end_live's sweep work; aloud_sessions.thread_id NULL on pruned rows
# tests/test_spoken_views.py (appended)
def test_a_goal_date_long_past_is_said_in_the_past()                   # why_day 49 days before today: "It was needed by …"; tomorrow: today's
# tests/test_assist_assistant.py (appended; second commit)
def test_the_prompt_ends_a_turn_with_no_text_after_a_view()
def test_the_pin_refusal_holds_for_review_only()                       # line 41 verbatim; line 42 as above; tests/test_stage4_agent.py green
```
- [ ] **Step 2: Run.** Expected: FAIL.
- [ ] **Step 3: Implement.**
  - The new route answers read on connections of their own (`_read_conn`), take no lock and never send a token beyond what `_assist_extras` already sends to a say.
  - The prune's DELETEs run in one write inside `_expire`'s existing transaction, before `lifecycle.expire` reads the open tasks (commit first, as `report.prune` does, M2).
  - The press on `/r/{token}` is classified in `tests/test_press_routes.py` by a sentence in the test file; it is not an `/api` route, so `PRESS_ROUTES` does not list it. `PRESS_ROUTES` itself is unchanged.
- [ ] **Step 4: Run**
  - `tests/test_assist_page_api.py tests/test_assist_prune.py tests/test_press_routes.py tests/test_assist_api.py tests/test_aloud_say.py tests/test_aloud_sentences.py tests/test_aloud_report.py tests/test_spoken_views.py tests/test_assist_assistant.py tests/test_aloud_assistant.py tests/test_stage4_agent.py tests/test_review_said.py tests/test_review_fixes.py`;
  - `git diff 8fb301c -- tests/golden tests/review_said.py tests/frozen` empty;
  - then the suite.
- [ ] **Step 5: Commit twice.**
  - First, with a message like: "Give the page what it reads from the server: the session's mode beside a say's and a finished reply's focus, the strip's thread, a list row changed since, the spoken sessions listed apart from the owner's own Chat threads; prune a session's thread, what its model was handed and its ended lists ninety days after it ended with the number that already prunes its turns; count a reminder's Done or Snooze as a press; drop an open Claude turn when a typed turn moves the focus; and say a goal's passed date in the past".
  - Second: "Tell the assistant's model to write nothing after a list Factotum has said and that the pin refusal holds in Review only".

### Task 4: The command's carried fixes and the survivors' tests

**Model tier:** Sonnet. About 700 changed lines.

**Files:**
- Modify: `factotum/__main__.py` (`_assistant_cmd` and its helpers).
- Modify tests: `tests/test_assist_cli.py` (F1, and new tests).
- Append to: `tests/test_assist_speech_overlay.py`, `tests/test_assist_api.py` (F15, F16).

**Interfaces:**
- Consumes: `_assistant_cmd` as built (`__main__.py:252-330`): `_not_migrated(conn)`, `_on_terminate`, `_Terminated`, `_capped_assistant`; `db.connect` (which sets `journal_mode = WAL`).
- Produces (behaviour, no new public name):
  - `--db` naming the configured file through any path (a symlink, a hard link, `..`) is the configured file: `os.path.samefile(a.db, C.db_path())` when both exist (today `Path.resolve` equality, which a hard link escapes).
  - The migration check runs on a READ-ONLY connection (`file:…?mode=ro`) BEFORE `db.connect`, so an older DELETE-journal file is refused without being switched to WAL.
  - "the session was closed" is printed only after `session.stop` returned True and committed; the handlers are restored at the END of `finally`. With the database locked past 5 s, only "could not be stopped" is printed.
  - A model turn ended by SIGTERM or SIGHUP writes its `runs` row: `Assistant.end("terminated")` runs before the process exits, and a killed turn's row carries the floor and its streamed tokens, as the API's kills do.

- [ ] **Step 1: Write the failing tests** (`tests/test_assist_cli.py` unless named):
```python
def test_a_hard_link_to_the_live_file_is_the_live_file(tmp_path, monkeypatch)    # os.link: refused beside a live session as without --db
def test_an_older_delete_journal_file_is_refused_untouched(tmp_path)    # journal_mode delete, a version-3 schema without 2A's columns:
                                                                       # refused; PRAGMA journal_mode still "delete" after; no -wal file
def test_closed_is_printed_only_after_the_stop(inproc, monkeypatch, capsys)    # session.stop raising OperationalError("locked"):
                                                                       # "could not be stopped" alone; the stop succeeding: "closed" last
def test_a_signal_mid_turn_still_writes_its_runs_row(inproc, monkeypatch)    # FakeClaude hanging; _Terminated raised: one runs row of
                                                                       # kind aloud-turn for the session, claude = 1, cost NULL
def test_the_handlers_are_restored_after_every_main(...)               # F1: after M.main: signal.getsignal(SIGTERM) is not M._on_terminate,
                                                                       # nor SIGHUP's; also after a main that raised
def test_a_signal_inside_a_write_rolls_it_back(...)                    # F5: _Terminated raised from inside session.open_turn after its BEGIN:
                                                                       # the session ended closed, no `hearing` turn left, no open transaction
# tests/test_assist_api.py (appended)
def test_the_walk_marks_task_names_as_others_text(...)                 # F15: a list walk with rows: from_others == ["names"]; none: []
def test_the_said_record_keeps_at_most_max_items_keys_a_token(...)     # F16: a list page whose keys_said holds more than walk.MAX_ITEMS keys
                                                                       # under one token: a heard report naming all of them marks at most
                                                                       # walk.MAX_ITEMS (through the routes)
# tests/test_assist_speech_overlay.py (appended; the class test's four undriven paths)
def test_the_line_after_the_models_focus_says_the_stored_name(...)     # assistant_focus after a staged rename by origin assistant
def test_the_speak_routes_focus_and_page_say_the_stored_name(...)      # POST /api/aloud/speak say focus / say page
def test_view_say_on_the_command_line_says_the_stored_name(...)        # python -m factotum view overdue --say, subprocess
def test_a_carry_row_is_the_owners_inside_a_turn(...)                  # origin carry: laid over and said, through a typed turn
```
- [ ] **Step 2: Run.** Expected: FAIL.
- [ ] **Step 3: Implement.**
- [ ] **Step 4: Run** `tests/test_assist_cli.py tests/test_assist_api.py tests/test_assist_speech_overlay.py tests/test_view_cli.py`, then the suite.
- [ ] **Step 5: Commit** with a message like: "Close the terminal command's carried faults, a hard link to the live file now counting as the live file, an older journal file refused before anything switches it, the session called closed only once it is and a signal mid-turn still writing that turn's runs row, and pin the four survivors and the four speaking paths the speech-overlay class test did not drive".

### Task 5: (a) Four helpers, a mode on every start, the page token in memory, and Review's parity frozen

**Model tier:** Opus. About 900 changed lines, plus the frozen copy (a cut of about 1,500 lines of `8fb301c`'s `app.js`, never edited after).

**Files:**
- Create:
  - `tests/js/aloud_8fb301c.js`: the controller cut from `git show 8fb301c:factotum/web/app.js` by `_controller`'s rule, header lines `// … 8fb301c … never edit`;
  - `tests/aloud_frozen.py`: `FROZEN_ALOUD`, `FROZEN_COMMIT = "8fb301c"`, `cut_controller(src: str) -> str` (the same rule as `tests/test_aloud_page.py::_controller`, on a given source), `frozen_controller() -> str`, `trace(controller_js: str, body: str) -> dict`;
  - `tests/test_aloud_page_parity.py`.
- Modify: `factotum/web/app.js`.
- Unedited: `tests/test_aloud_page.py` and the other page tests.

**Interfaces:**
- Consumes:
  - `POST /api/aloud/start` body `{device, mode?, task_id?, tab?}`. With `mode` it answers `page_token`: a string when `assistant.enabled` is on, null when it is off (Review-only). `mode` absent is today's start. `task_id` goes only with `mode: "assist"` (400 `START_TASK`); `tab` must be one of `api.PAGE_TABS`.
  - `GET /api/aloud`'s `assist` and `assist_why`.
- Produces:
```js
// on the one const aloud line, appended: pageToken: null, mode: 'review', startOpts: null
function aloudAssistOk()     // aloud.pageToken !== null: the session started with the assistant on (it may leave Review)
function aloudMode()         // aloud.mode: 'review' | 'assist' (the session's, as the server last said it)
function aloudSurface()      // whether the bar is drawn here: for no session or a Review-only one, exactly today's
                             // `ui.tab === 'review' && ui.page === null`; this task returns that for every session
function aloudFrontKey()     // what a say names as `front`: rp.drawn in Review mode (today's); this task returns rp.drawn always
// aloudStart(opts)          // opts undefined: Review aloud, {mode: 'review'}; kept in aloud.startOpts for aloudResume's re-open
// aloudOpen(tok)            // POST start {device, mode, tab?, task_id?} from aloud.startOpts; keeps r.page_token (a string, else null)
                             // in aloud.pageToken and nowhere else; aloud.mode = 'review'
// aloudEnd()                // also clears pageToken, mode ('review'), startOpts
```
  Every place that tests `ui.tab === 'review' && ui.page === null` inside an `aloud…` function calls `aloudSurface()`: `aloudBar` `:4150`, `aloudMediaAction` `:3611`, `aloudRedraw` `:2894`, `aloudPassOf`, `aloudTurnFailed`, `aloudReread`. Every place that sends `rp.drawn` as a say's front calls `aloudFrontKey()`: `aloudSend` `:3764`, `aloudSpeechStart` `:3695`, `aloudThink` `:3883`. `render`, `wire` and both `keydown` lines are not touched in this task.

- [ ] **Step 1: Freeze.** Make `tests/js/aloud_8fb301c.js` from `git show 8fb301c:factotum/web/app.js` with `cut_controller`, before `app.js` is touched. Check it with a parser and by eye (CLAUDE.md: the cutter is fragile; a bracket in a string fools it).
- [ ] **Step 2: Write the failing tests** (`tests/test_aloud_page_parity.py`):
```python
def test_the_frozen_controller_is_8fb301cs()            # as test_the_frozen_copy_is_db5dfbc: cut_controller(git show 8fb301c:…) equals the
                                                        # file's body; header lines all comments, naming 8fb301c and "never edit"; skips
                                                        # without git or the commit
@pytest.mark.parametrize("shape", ["switch_off", "token"])
@pytest.mark.parametrize("script", ["whole_session", "question_and_tap", "typed_line", "claude_reply", "idle_pause",
                                    "takeover_409", "earbud_media_keys"])
def test_a_review_aloud_session_is_8fb301cs_but_for_the_starts_mode(script, shape)
    # STUBS (+ LISTEN, DRAWS, REAL_START, REVIEW_KEYS from tests/test_aloud_page.py, imported, never edited) + the frozen controller,
    # and the same + the current one, run the same script against the same stubbed server. shape switch_off: the start answers
    # {session, took_over: null, voice, page_token: null}; token: {…, page_token: "pt-1"}, every say answer gains
    # {mode: "review", walk: null, focus: null, revs: {strip: "a", walk: "b", focus: "c", cards: 0}} and the done reply its four keys.
    # Equal between the two: every api call (path and body, the start body with `mode` removed), every fetch, audio.plays, the
    # sequence of aloudBarHtml(), bar.className and bar.hidden after every step, aloud.state after every step, msCalls, msState,
    # asWrites, toasts. The current start body is exactly {device, mode: "review"}. No call to /api/assistant/* in either.
def test_the_page_token_lives_only_in_memory()           # source: `pageToken` appears only in aloudOpen, aloudEnd, aloudAssistOk and (from
                                                         # Task 6) aloudHeard / aloudFocusPost; never beside localStorage, sessionStorage,
                                                         # setAddress, history, console, toast, dataset, `data-`, innerHTML
def test_the_four_helpers_answer_todays_tests()          # node: for tab review / today × page null / 5: aloudSurface() equals the old literal;
                                                         # aloudFrontKey() === rp.drawn; aloudMode() === 'review'; aloudAssistOk() false
def test_no_aloud_function_tests_the_tab_by_itself()     # source: "ui.tab === 'review' && ui.page === null" in no aloud… function but
                                                         # aloudSurface; "rp.drawn" as a front only in aloudFrontKey
def test_the_server_says_the_said_script_with_mode_review_as_recorded(tmp_path, cfg, monkeypatch)
    # review_said.said_script(start={"device": "Desk", "mode": "review"}) against load_said(): same_said(steps, lines) == [] once the
    # message's `mode` value ("review" against the recording's "review_only") is set aside, and no other difference (the server half
    # of Review's parity: what a Review aloud session started by the new page says)
```
- [ ] **Step 3: Run.** Expected: FAIL (the frozen file aside).
- [ ] **Step 4: Implement** the helpers and the start body, nothing else.
- [ ] **Step 5: Run** `tests/test_aloud_page_parity.py tests/test_aloud_page.py tests/test_review_page.py tests/test_tray_page.py tests/test_screen_page.py tests/test_aloud_field.py tests/test_review_said.py`; `git diff 8fb301c -- tests/test_aloud_page.py tests/test_review_page.py tests/test_tray_page.py tests/test_screen_page.py tests/test_aloud_field.py` empty. Then the suite.
- [ ] **Step 6: Commit** with a message like: "Freeze Review aloud's page controller as deployed at 8fb301c and hold a whole Review aloud session on the Review tab to it, call for call and bar for bar, with the start now naming its mode and the page token kept only in memory, behind four helpers that answer exactly today's tests".

### Task 6: (b) Assist mode in the bar: Talk, the focus line, heard, following, the remote bar, the switch both ways, opening a task, the keys

**Model tier:** Opus. About 2,000 changed lines; the largest task. It ends with the bar complete and Talk visible; the stack follows in Task 7.

**Files:**
- Modify: `factotum/web/app.js`, `factotum/web/index.html` (`<span id="aloud-talk"></span>` in `header.bar` before `.spacer`), `factotum/web/app.css` (the focus line, `.unsaid`, `.infocus`, the remote bar, Talk).
- Create: `tests/test_assist_page.py`. It imports `tests/test_aloud_page.py`'s `STUBS`, `LISTEN`, `DRAWS`, `_fn` and `_controller`, never edits them, and adds `ASSIST_STUBS`:
  - `document.getElementById` extended to `#assist`, `#aloud-talk` and `#panel` rows;
  - `ui.open`, `go`, `openTask`, `byId`, `PHONE`, `FOLLOW_MS`, `jumpTo` recorded;
  - a scripted `GET /api/assistant/now`.

**Interfaces:**
- Consumes (2A's routes, as built):
  - `POST /api/aloud/start` with `{mode: "assist", tab, task_id?}` → `{session, took_over, voice, page_token, status?, into?, focus?, clips?}`; the clips are tagged `{focus: token}`.
  - `POST /api/aloud/say` → today's keys plus `walk`, `focus`, `revs`, `mode` (Task 3). In Assist mode, `pass` is null and the clips are tagged `{focus: token}` or `{row, list: {walk_id, keys_said, next_start, token}}`. A choice question is `{seq, ask, kind: "choice", from_others}`.
  - `POST /api/aloud/speak` `{say: "focus"}` → `{say, focus, clips}`; `{say: "page", start}` → `{say, list, clips}`; 400 `SPEAK_REVIEW` in Review mode.
  - `GET /api/aloud/reply`: sentences carry `focus` / `list` tags; a done answer carries `mode`, `focus`, `walk`, `revs` for an `assist_ok` session (Task 3).
  - `POST /api/assistant/focus` `{session_id, task_id, by: "open" | "list", n?, page_token}` → to the holder `{status: "ok", focus, clips}`; to another page `{status: "ok", remote: true, focus: {id, name, n, said_here}}`; `{status: "none" | "closed" | "merged", into?}` (nothing written). 409 `{detail, why, live}` with `why` `moved`, `review_only` or a not-live reason (`taken_over`, `idle`, `restart`, `stopped`, `closed`, `left`, `unknown`).
  - `POST /api/assistant/heard` `{session_id, page_token, token, keys?}` (at most 50 keys) → `{heard, focus, keys, why: null | "moved" | "not_said"}`; 409 `not_holder` or not live.
  - `POST /api/assistant/review` `{session_id}` → `{mode: "review", key, clips}`; 409 `review_only` or not live.
  - `GET /api/assistant/now` → `{live: {id, device, mode} | null, revs, claude, focus: {id, name, n, said_here} | null}`.
- Produces:
```js
// on the one const aloud line, appended: focus: null, revs: null, remote: null, followT: null, nowReq: null, nowGen: 0, focusReq: null,
//   tags: null, heardSeq: 0, saidFocusRev: null
const ALOUD_ASSIST = {...}    // every word this task adds: talk 'Talk', unsaid '(not said yet)', remote 'Talking on {device}', takeOver,
                              // close, review 'Review aloud', typed (the box's hint in Assist mode), choice 'Say or type: the first, or
                              // the second.', status {none, closed, merged 'That task was merged into Task-{into}.'}, why {moved,
                              // review_only, not_holder, none}, moved 'The assistant moved to {device}', stopped, media 'Factotum'
const ALOUD_FOLLOW = { liveMs: 3000, idleMs: 15000 }
function aloudTalk()          // the Talk tap: aloudStart({mode: 'assist', tab: ui.tab, task_id}) where task_id is ui.page, else the one
                              // row in ui.open when exactly one is open, else none; unlock and the microphone first, inside the tap
function aloudOpenedAssist(r) // after an Assist start: aloud.mode = 'assist', aloud.focus = r.focus || null; the start's clips (tagged)
                              // played as a reply, else listening (says nothing: D16)
function aloudFocusHtml()     // '' unless aloudAssistOk() && aloudMode() === 'assist' && aloud.focus; else
                              // <button class="afocus{ unsaid}" data-aloud="focus">▸ {n} · {name}</button> with ALOUD_ASSIST.unsaid
                              // while !aloud.focus.heard; {name} the page's own row (byId) through esc, else nothing but the number
// aloudBarHtml()             // today's markup + aloudFocusHtml(); off with no lost sentence and aloud.remote: aloudRemoteHtml()
function aloudRemoteHtml()    // "Talking on {device} · ▸ {n} · {name}" (esc), Take over (data-aloud="start"), Close (data-aloud="dismiss")
function aloudTagBegan(c)     // a clip tagged focus or list has begun playing (its play() promise resolved): recorded in aloud.tags
function aloudTagEnded(c)     // its tag's LAST queued clip ended: aloudHeard(tag)
function aloudTagCut(counted) // a press the server counts (aloudCounts true) cut a begun tag: aloudHeard(tag); any other cut: nothing
function aloudHeard(tag)      // POST heard {session_id, page_token, token: tag.token, keys: tag.keys}; never without aloud.pageToken;
                              // once per token; a 409 is aloudLost; {focus: true} marks aloud.focus.heard
function aloudFocusOpen(id)   // an opened task: when aloudAssistOk() and (the session is held here, or a remote session's mode is
                              // assist) and id is not the focus already: POST focus {by: 'open'}; the holder plays the clips; a remote
                              // page draws {remote}'s focus; status words from ALOUD_ASSIST.status; 409 words from ALOUD_ASSIST.why
function aloudFocusPost(body) // the one sender of POST /api/assistant/focus (page_token added when held), known by aloud.focusReq
function aloudToReview()      // "Review aloud" tapped in an Assist session: POST /api/assistant/review; aloud.mode = 'review',
                              // aloud.focus = null; go('review') when not there; the answer's clips played as the item's reading
                              // (aloud.key = key, so said is reported as today)
function aloudModeFrom(r)     // a say / reply / focus / review answer's mode and focus taken in (r.mode absent: unchanged); a switch to
                              // review off the Review tab: go('review') (Planner's call 5)
function aloudFollowEnsure()  // from render() and aloudOpenedAssist: one timer (setTimeout) while the page is visible, signed in and
                              // aloud.info.assist: liveMs with a session live (here, token, and not Review mode on the Review tab; or
                              // elsewhere), idleMs with none; never for a Review-only session or a Review-mode session on Review
function aloudFollow()        // GET /api/assistant/now, known by aloud.nowReq and aloud.nowGen (a say, focus or review answer
                              // bumps nowGen: an older poll is dropped); held here and live.id !== mine: aloudLost(live);
                              // elsewhere: aloud.remote = {id, device, mode, focus}; held here, revs.focus moved, focus.said_here false
                              // and the voice idle (listening or waiting): speak {say: 'focus'} once per revs.focus (saidFocusRev)
// aloudPress / aloudCounts   // unchanged for a Review-only session and for Review mode on the Review tab; elsewhere a press counts
                              // on any control outside #aloud but the fixed non-press list (#tabs, [data-fold], .chev, a, #tray-toggle,
                              // [data-aloud], #aloud-talk) and [data-press] (Planner's call 8)
// aloudAnswerTap             // no Yes / No for kind 'day' and 'choice'
// aloudMediaAction           // the gate: a Review-only session keeps today's; a token session acts where aloudSurface(); in Assist
                              // mode previoustrack → speak {say: 'focus'} when idle, nexttrack → nothing (Planner's call 19)
// aloudSurface()             // now: a token session's bar is drawn on every tab and under a task page; Review-only as today
// aloudFrontKey()            // now: Assist mode → aloud.focus && aloud.focus.token || 'none'
```
- **Page hooks** (non-`aloud` code):
  - `render()` keeps both of today's lines for a session without a page token: `if (ui.tab !== 'review') { if (aloudOn() && !aloudAssistOk()) aloudStop('left'); … } else if (ui.page !== null && !aloudAssistOk()) aloudPause('page');`. It calls `aloudFollowEnsure()` after `aloudBar()` and marks `.infocus` on the focus's rows (`aloudMarkFocus(p)`).
  - The capture `keydown` line `:6305` stays byte for byte. A second capture listener on its own line follows it: `document.addEventListener('keydown', e => { if (ui.tab !== 'review' && aloudAssistOk()) aloudPress(e); }, true);`.
  - `openPage`, the chevron and the double-tap in `wire()`, the `e` key and a Top tile's double-tap call `aloudFocusOpen(id)` after their own action. `jumpTo` and `openTask` are not edited.
  - `#aloud`'s click listener gains `focus` (goes to the task: `openTask(aloud.focus.task_id)`), `talk` and `review`.
  - `#aloud-talk` gets its own click listener.
  - `aloudStartHtml()` returns today's markup but in Assist mode, where the slot is a visible `<button … data-aloud="review">Review aloud</button>`, wired in `wire()`.

- [ ] **Step 1: Write the failing tests** (`tests/test_assist_page.py`):
```python
def test_talk_starts_assist_mode_with_the_tab_and_the_open_task()     # body {device, mode: 'assist', tab: 'today'} and with ui.page 5
                                                                      # task_id 5; aloudUnlock and gum before the first await (source)
def test_talk_with_nothing_open_says_nothing_and_listens()
def test_talk_is_drawn_only_where_the_design_puts_it()                # today, timeline, projects, search, review: drawn with info.assist and
                                                                      # no session here; chat / log / settings, a session here, assist false: not
def test_the_focus_line_is_dimmed_until_heard_here()                  # focus.heard false: ' unsaid' and '(not said yet)'; after the heard
                                                                      # answer {focus: true}: neither
def test_heard_only_after_the_tags_clip_ended_or_a_counted_press_cut_it()
    # focus-tagged clips: ended → one POST heard {session_id, page_token, token}; a list page: heard with its keys_said; cut by a
    # counted press after play → one; cut by Listen, Yes / No, a typed send or an uncounted press → none; a failed clip (clipFails),
    # a stall (aloudStalled), a pause → none; no heard on any timer (fake clock advanced 60 s: none); never twice for one token
def test_a_page_without_the_token_never_reports_heard()               # Review-only session, remote page, after aloudEnd, after a takeover
def test_the_front_of_an_assist_say_is_the_focus_token()              # aloudSend body.front === focus.token; 'none' with no focus;
                                                                      # rp.drawn in Review mode
def test_an_assist_answer_takes_its_mode_and_never_draws_reviews_pass()   # mode 'assist' answer with pass null: passAnswer not called;
                                                                      # aloudFront ignores Review's new item in Assist mode
def test_back_to_review_reads_the_item_on_the_review_tab()            # a say answering mode 'review', reread: go('review') then speak by key;
                                                                      # the Review aloud button in Assist mode → POST /api/assistant/review,
                                                                      # its clips played, aloud.key the answer's key, said reported at their end
def test_opening_a_task_sets_the_focus_once_and_j_k_never_do()       # openPage(5) → one POST focus {by: 'open', task_id: 5, page_token};
                                                                      # again for 5 while focused: none; source: openPage, the chevron, the double-
                                                                      # tap and `e` call aloudFocusOpen; the j / k branch does not; jumpTo unedited
def test_opening_a_task_during_review_aloud_focuses_it_without_a_pause()   # token session in Review mode, openPage(5): no aloudPause,
                                                                      # POST focus, the answer's clips played, mode 'assist', the focus line
                                                                      # unsaid until heard
def test_a_review_only_session_keeps_8fb301cs_page_behaviour()        # no token: leaving Review stops 'left', a task page pauses 'page',
                                                                      # no focus POST, media keys only on Review, no follow timer
def test_focus_statuses_and_409s_are_said_in_the_pages_words()        # none / closed / merged (into 412) → ALOUD_ASSIST.status; 409 moved /
                                                                      # review_only → ALOUD_ASSIST.why on the bar's note; 409 taken_over → aloudLost
def test_a_choice_question_has_no_yes_or_no_and_marks_its_names_as_data()   # kind choice: no data-aloud="yes"; the ask in .aq with
                                                                      # data-others="names"; a tap sends nothing
def test_a_remote_tap_is_never_claimed_here()                         # focus answer {remote: true}: no clip played, no heard, aloud.remote.focus set
def test_the_remote_bar_offers_take_over_on_every_tab()               # no session here, now.live elsewhere: aloudRemoteHtml() on today, chat,
                                                                      # settings; Take over starts with the remote's mode; a remote in Review mode
                                                                      # is not moved by openPage here (Planner's call 7)
def test_a_tap_elsewhere_is_said_here_once()                          # held here, now revs.focus moved with said_here false and the voice
                                                                      # listening: one speak {say: 'focus'}; the same revs again: none; while
                                                                      # speaking: deferred to the next idle poll
def test_a_stale_now_never_overwrites_a_newer_answer()                # a now poll sent, a say answer with a newer focus lands, then the poll:
                                                                      # aloud.focus is the say's; a poll answered after aloudEnd: nothing
def test_a_takeover_ends_the_old_page_cleanly()                       # now.live.id differs (or any 409): state off, pageToken null, focus null,
                                                                      # remote set, followT idle, microphone closed, words ALOUD_ASSIST.moved
def test_keys_off_review_stop_the_voice_and_count_as_the_server_does()   # on today: `d` with a row focused → hush, counted, question dropped;
                                                                      # `j` → nothing; the keydown line :6305 byte for byte; the second line
def test_media_keys_in_assist_mode()                                  # earbud: pause / play on today act; previoustrack → speak say focus;
                                                                      # nexttrack → no key dispatched; a Review-only session: today's gate
def test_nothing_typed_in_the_voice_reaches_chat()                    # source: no aloud… function names '/api/chat/'; a typed send's only call
                                                                      # is POST /api/aloud/say
def test_the_focus_line_the_remote_bar_and_a_choice_draw_hostile_text_as_text()   # names, devices, asks holding <img src=x onerror=…>,
                                                                      # "&quot;", a single quote: escaped, no raw tag in any markup
def test_the_assist_words_pass_the_forbidden_words_check()            # ALOUD_ASSIST: no "blocked", no "dependency"
```
- [ ] **Step 2: Run.** Expected: FAIL.
- [ ] **Step 3: Implement.**
- [ ] **Step 4: Run** `tests/test_assist_page.py tests/test_aloud_page_parity.py tests/test_aloud_page.py tests/test_review_page.py tests/test_tray_page.py tests/test_screen_page.py tests/test_aloud_field.py`; the protected diff is empty. Then the suite.
- [ ] **Step 5: Commit** with a message like: "Add Assist mode to the voice's bar: Talk starts a session from any task tab, a focus line shows what a spoken change would act on and stays dimmed until its name was heard here, only the page holding the session reports what was heard and only after the line played or a counted press cut it, opening a task brings it into focus, a second device draws the remote bar, Review aloud and back to review switch the modes, keys and earbuds act off Review, and a session started with the assistant off keeps every behaviour of 8fb301c".

### Task 7: (b) The stack: the numbered list, the pending list, the strip, row taps

**Model tier:** Opus. About 1,500 changed lines.

**Files:**
- Modify: `factotum/web/index.html` (`<section class="assist" id="assist" aria-label="Assistant" hidden></section>` as a child of `main`, BEFORE `#panel`, outside it), `factotum/web/app.js`, `factotum/web/app.css`.
  - At 1280 px and wider, `body.assist-on` gives `main` a third column of 340 px and a `max-width` of 1600 px, and `#assist` is sticky in it under the bar.
  - Between 861 and 1279 px it sits in the panel's column, above the panel.
  - At 860 px and below it sits in flow above the panel.
- Append to: `tests/test_assist_page.py`.

**Interfaces:**
- Consumes:
  - `GET /api/assistant/walk` → `{session_id, id, rev, kind, title, cursor_n, working, pending, front_options, from_others}`, where `working` / `pending` are `{id, kind, rev, title, rows: [{n, task_id, key, name, fact: {due, class}, state, read, staged, changed}]}` or null.
  - `GET /api/assistant/strip` → `{session_id, thread_id, strip: [{seq, by, heard, said, not_said, how, about, chips: [{id, name}], staged, others}], from_others}`.
  - `revs.walk` / `revs.strip` from `now` and from a say answer; 409 `why: "none"` with nothing live.
- Produces:
```js
// on the one const aloud line, appended: walk: null, strip: null, walkReq: null, stripReq: null, walkRev: null, stripRev: null,
//   listAt: 0, playing: null
const ALOUD_ROW = { closed: 'closed since', changed: 'changed since', gone: 'gone', read: 'read', decided: 'staged' }
const ALOUD_STRIP = { title: 'Conversation', notSaid: 'written, not said', staged: 'staged · see the tray', heard: 'You', said: 'Factotum',
                      thread: 'The whole session in Chat', list: 'List' }
function aloudStack()         // '' unless aloudAssistOk() && aloudMode() === 'assist' && ui.tab is a task tab (today, timeline, projects,
                              // search, review); else the list block (pending in working's place while its first page plays, the working
                              // list again when that reading failed; a walk of kind `one` draws no list block) and the strip block; folds
                              // 'assist:list', 'assist:talk' (the conversation folded by default on a phone)
function aloudListHtml(w)     // <ol> of the server's rows in the server's order with the server's n: each <button class="arow{ infocus}
                              // { struck}" data-press data-aloud-row="{n}" data-task="{task_id}">{n} · {name} · {fact} · {ALOUD_ROW state}
                              // </button>; closed rows struck, never renumbered; every text through esc
function aloudStripHtml(s)    // the last four exchanges: heard (esc), said (esc), not_said under ALOUD_STRIP.notSaid (muted, esc), chips as
                              // <a class="lb" href="/t/{id}">Task-{id}</a> {esc(name)}, a fast-path turn's staged chip; the heading a link
                              // to /chat (data-thread="{thread_id}"); no Take back of its own (Planner's call 9)
function aloudStackDraw()     // into #assist through afterPress('assist', …), only when the markup changed; body.assist-on toggled
function aloudWalkGet()       // GET walk, known by aloud.walkReq; an answer older than the newest (rev, or a request superseded) dropped
function aloudStripGet()      // GET strip, the same
function aloudRowTap(n, taskId)   // POST focus {by: 'list', n, task_id} through aloudFocusPost; held for RV_SETTLE_MS after a new list was
                              // drawn (performance.now() against aloud.listAt); 409 moved: ALOUD_ASSIST.why.moved and the walk read again
function aloudMarkFocus(root) // .infocus on the tab's rows of the focus's task (never .focus, the keyboard's row; never renumbered)
```
  A say answer, a reply's final, a focus or review answer, or a `now` poll whose `revs.walk` / `revs.strip` differ from the page's last asks again. `#assist` gets one delegated click listener, registered once at boot as `#aloud`'s is: `data-aloud-row` goes to `aloudRowTap`; `a.lb` → `openTask(id)` with `preventDefault`; the thread link → `go('chat')` with `chat.current` set; folds. A task named in the strip and opened from it is an opened task, so it sets the focus (`aloudFocusOpen`).

- [ ] **Step 1: Write the failing tests:**
```python
def test_the_list_is_the_servers_and_numbers_never_move()             # rows in the answer's order with its n; a closed row struck with its n;
                                                                      # the page sorts, filters and counts nothing (source: no .sort( / .filter(
                                                                      # over rows in aloudListHtml)
def test_a_pending_list_is_drawn_while_it_plays_and_the_working_one_comes_back_on_failure()
def test_a_row_tap_sets_the_focus_and_is_held_by_the_settle_guard()   # within RV_SETTLE_MS of a new list: no POST; after: one {by: 'list', n,
                                                                      # task_id, page_token}; 409 moved: words and a walk read
def test_the_strip_keeps_four_and_marks_what_was_not_said()           # not_said under 'written, not said'; no Take back in the markup
def test_hostile_text_is_drawn_as_text_everywhere_in_the_stack()      # names, heard, said, not_said, chip names, a title with <img src=x
                                                                      # onerror=…>, "&quot;", '\'': only &lt;img; every interpolation of server
                                                                      # text in aloudListHtml / aloudStripHtml passes through esc (source scan)
def test_an_older_walk_or_strip_answer_is_dropped()                   # two GET walk answers out of order: the newer drawn; after aloudEnd: none
def test_every_stack_redraw_waits_for_the_press()                     # source: every assignment to #assist's innerHTML inside an afterPress
def test_the_stack_is_outside_the_panel()                             # index.html: #assist a child of main, not of #panel; before #panel
def test_review_mode_draws_no_stack_and_chat_log_settings_draw_none() # aloudStack() === '' in Review mode, a Review-only session, on chat /
                                                                      # log / settings
def test_the_strip_and_row_words_pass_the_forbidden_words_check()
```
- [ ] **Step 2: Run.** Expected: FAIL.
- [ ] **Step 3: Implement.**
- [ ] **Step 4: Run** as Task 6's Step 4, then the suite.
- [ ] **Step 5: Commit** with a message like: "Draw the assistant's stack outside the panel, the server's numbered list with numbers that never move, a pending list while it is read and the working one again when that reading fails, the last four exchanges with what was written but not said marked so, every word of others or of the model as plain text, a tap on a row bringing it into focus behind the settle guard, and every redraw held until the press ends".

### Task 8: (d) The phone: its CSS, Talk on the task page, the bar under an opened task

**Model tier:** Opus (the phone's interactions are the subtle part); about 700 changed lines.

**Files:**
- Modify: `factotum/web/app.css`.
  - `body.page-on .aloud { display: none }` (`:1283`) stays for a Review-only session. A rule `body.page-on.aloud-aok .aloud:not([hidden]) { display: block }` shows the bar under a task page for a token session.
  - The bar is sticky at the top there: `--bar-h` is 0 with the header hidden.
  - The stack's list box is at most 40 % of the screen's height with its own scroll.
  - Every target is at least 44 px (the list rows, the focus line, the fold toggles, Talk, Take over).
- Modify: `factotum/web/app.js`:
  - `taskPageHtml`'s `.pbar` gains `aloudTalkHtml()` when no session is held here;
  - `aloudBar` toggles `body.aloud-aok` (a body class, so `#aloud`'s `className` stays today's);
  - Talk carries the microphone line.
- Append to: `tests/test_assist_page.py`.

**Interfaces:**
```js
function aloudTalkHtml()      // <button class="btn small aloud-talk" data-aloud="talk" title="{ALOUD_PERM line}">Talk</button>, and when this
                              // device refused the microphone with listening on, <span class="hint warn aloud-denied">{ALOUD_PERM.denied}
                              // </span> beside it (an iPhone shows no title); '' where Talk is not drawn
function aloudTalkDraw()      // #aloud-talk in the header from aloudBar (outside #panel; the task page's top row is drawn by render)
```
- [ ] **Step 1: Write the failing tests:**
```python
def test_the_task_page_shows_the_bar_and_talk_sits_in_its_top_row()   # PHONE true, ui.page 5, no session: .pbar holds data-aloud="talk";
                                                                      # a token session: body.aloud-aok on, #aloud shown; Review-only: off
def test_nothing_of_the_voice_sits_at_the_bottom_of_a_phone()         # app.css: no rule for .aloud, .assist, #assist, .aloud-talk, .afocus,
                                                                      # .arow sets position: fixed or bottom:; body.kb-open / body.kb-note /
                                                                      # body.fab-on / .rvbar / .pagebar / .bulk / .tray rules byte-equal to
                                                                      # 8fb301c's (read from git show, skipped without it); bottomRule() unchanged
def test_every_target_is_44px_on_a_phone()                            # the phone block: .arow, .afocus, .assist .fold, .aloud-talk min-height 44px
def test_the_page_hides_the_bar_for_a_review_only_session_as_before() # `body.page-on .aloud { display: none; }` still in the phone block
def test_talk_asks_for_the_microphone_inside_its_tap()                # source: aloudTalk → aloudStart: aloudUnlock() and aloudMicAsk() before
                                                                      # the first await; a refused microphone: ALOUD_MIC.refused on the bar
def test_the_wake_lock_is_taken_on_any_tab()                          # a Talk start on today: navigator.wakeLock.request called; released on pause
```
- [ ] **Step 2: Run.** Expected: FAIL.
- [ ] **Step 3: Implement.**
- [ ] **Step 4: Run** as Task 6, and render the page at 390×844 on a copy with a session to see that the bar, the stack, the page's bottom bar and the tray do not overlap (screenshots in the scratchpad, not committed). Then the suite.
- [ ] **Step 5: Commit** with a message like: "Show the voice's bar and the stack on a phone's task page for a session started with the assistant on, put Talk in that page's top row with the microphone's line beside it, keep both at the top so the one thing at the bottom stays the page's own bar, the tray or the short bar, and keep a Review-only session hidden under a task page as before".

### Task 9: Settings' switch, Chat's read-only session threads, the owner's field checklist

**Model tier:** Sonnet. About 900 changed lines.

**Files:**
- Modify: `factotum/web/app.js`:
  - `renderSettings`: `f('assistant.enabled', 'Talk on every tab (the assistant)', …, bool('assistant.enabled'))` right after `review.aloud.sentences`, and `${aloudAssistFieldHtml()}` right after `${aloudFieldHtml()}`; the sentences hint's costs updated to the measured ones.
  - `renderChat`, `loadChatThreads`, `threadTag`, `messageHtml` (a session thread's messages as plain text).
- Modify: `docs/SETUP.md`: a subsection `### Assist mode on the phone (the assistant, stage 2B; still part of §23)` placed BEFORE `### On the phone`, its items numbered `A1.` to `A12.` in the same `**A1. Title.** *Do:* … *Should be:* … *If not:* … *Note:* …` form (Planner's call 18).
- Create: `factotum/web/assist-field.html` (static, no script, the same items in the same order, back link `/settings`), `tests/test_assist_field.py`, `tests/test_assist_settings_chat.py`.

**Interfaces:**
- Consumes:
  - `GET /api/chat/threads` → `{threads, sessions}` (`sessions` missing → `[]`);
  - `GET /api/chat/threads/{id}` → `{thread: {id, title, created_at, origin}, messages: [{role, text, via, not_said?, …}]}`;
  - `POST /api/chat/turn` and `DELETE /api/chat/threads/{id}` refuse a session thread with 409 (2A);
  - `settingsDirty` saves only the control that changed;
  - `config.SETTINGS_KEYS` already holds `assistant.enabled` (`DEFAULTS` True, `ON_WHEN_NEW`).
- Produces:
```js
function aloudAssistFieldHtml()   // '<div class="field"><label>What to try with Talk on the phone<span class="sub">…</span></label><div><a
                                  // id="assist-field-link" href="/static/assist-field.html">What to try with Talk on the phone</a></div></div>'
// chat.sessions                  // the list from the route; drawn under the threads as a folded group "Spoken sessions" (fold
                                  // 'chat:sessions'), each button data-thread="{id}" tagged with its device and day (esc)
// renderChat with a session thread current: no composer(), no Delete thread; a line "A spoken session, read only. + New starts a chat."
//   messages: user role → what he said (esc); assistant role → what was said back (esc, never md()), its not_said under "written, not said"
```
- **The field checklist** (A1 to A12; what no builder can check; the owner's phone, voice and earbuds decide):
  - A1. Talk on Today with nothing open: it listens and says nothing.
  - A2. "What's most important" and "read me the top overdue item" by voice; the list numbered on screen.
  - A3. "The second one", then "done": asked first, since a place said loosely and a close always ask.
  - A4. Tap another row at the desk while the phone listens in Assist mode: the phone says its name. "Done" said before the name ends is asked, not staged.
  - A5. Open a task from Review during Review aloud: its name is said, nothing pauses; "back to review" reads the item on the Review tab.
  - A6. The task page at 390 px with a session: the bar sticky at the top, the page's own bar and the tray reachable.
  - A7. The earbuds' keys on Today: pause and play; Previous says the focus again; Next does nothing.
  - A8. Apply by voice on Today, "yes": the Log says it was applied by speech; it does not mark the day reviewed.
  - A9. A glance while cooking: whose turn, what is in focus, what was just said.
  - A10. Chat → Spoken sessions: the session there, read only.
  - A11. The iPhone's microphone permission across a reload, with Take over needed.
  - A12. Say "mm" between answers: today it is answered "I heard …"; write down how often (Ruling 11; a candidate told change for stage 3).
- [ ] **Step 1: Write the failing tests:**
```python
# tests/test_assist_settings_chat.py
def test_the_switch_is_drawn_and_saved_alone()           # renderSettings source: f('assistant.enabled' …) after review.aloud.sentences; its
                                                         # data-key; settingsDirty saves only it (node, as Settings' other switches are tried)
def test_the_sentences_hint_states_the_measured_costs()  # "about a cent", "seven cents" (6.5 rounded up), "$1.00", "API prices"
def test_session_threads_are_listed_apart_and_read_only()   # node: chat.sessions drawn under "Spoken sessions"; a session thread current:
                                                         # no #cmd, no #chat-delete; the read-only line; a Chat thread: both as today
def test_a_session_thread_draws_its_messages_as_plain_text()   # text with <img src=x onerror=…> and "**bold**": escaped, md() not applied
def test_the_page_lists_sessions_from_an_older_server()  # an answer without `sessions`: no group, no error
# tests/test_assist_field.py (as tests/test_aloud_field.py does for its page)
def test_no_script_and_a_page_of_its_own()
def test_the_items_are_the_same_and_in_the_same_order_as_setup()   # A1..A12 in both
def test_the_two_copies_say_the_same_per_item()
def test_the_way_back_is_settings()
def test_no_one_is_named_in_it()
def test_it_is_served_as_a_static_file_and_not_stamped() # GET /static/assist-field.html 200; "assist-field.html" not in api.STAMPED
def test_the_aloud_checklist_is_untouched()              # tests/test_aloud_field.py's slice after "### On the phone" holds no "**A" item
```
- [ ] **Step 2: Run.** Expected: FAIL.
- [ ] **Step 3: Implement.**
- [ ] **Step 4: Run** `tests/test_assist_settings_chat.py tests/test_assist_field.py tests/test_aloud_field.py tests/test_aloud_page.py tests/test_stage3.py tests/test_polish.py tests/test_phase10.py`, then the suite.
- [ ] **Step 5: Commit** with a message like: "Add the assistant's switch to Settings with its measured costs, list each spoken session apart in Chat and open it read-only with no send box and no delete, and give the owner a checklist for Talk on his phone in SETUP and on a page of its own, linked from Settings".

### Task 10: The documents

**Model tier:** Sonnet. About 400 changed lines.

**Files:** Modify `SPEC.md`, `docs/SETUP.md`, `CLAUDE.md`, `README.md` only where it names the suite command.

- [ ] **Step 1: SPEC.md.**
  - §9 gains a paragraph "Assist mode on the page (the assistant, stage 2B)": the bar's two modes; Talk and where it is drawn; the focus line; heard; the remote bar; the stack; the page token in memory; Review-only sessions keeping `8fb301c`'s behaviour; the keys and media keys; Chat's spoken sessions; what the page must not do. Its "Presses" paragraph adds `/r/{token}`, and its routes table adds the Task 3 keys.
  - §4 / §13: the pruning of session threads, `assistant_seen`, `assistant_read` and ended session walks by `review.aloud.turns_keep_days`.
  - §8.8: the prompt's two lines.
  - Every "plan 2B" sentence at `:261`, `:743`, `:889`, `:2236`, `:2552` is brought true.
- [ ] **Step 2: SETUP.md.**
  - §18 gains "This release: the assistant, stage 2B": "What this deploy changes for the owner" above, word for word, checked against the code; the deploy step by step as 2A's, with `REV`, `8fb301c` as the deployed commit; no migration, no new key; the page reloads; a positive check that the new code serves (`curl -s http://127.0.0.1:8750/api/assistant/strip -o /dev/null -w '%{http_code}'` is not enough, since 2A has it: `curl -s http://127.0.0.1:8750/api/chat/threads | grep -c '"sessions"'` prints `1`; `8fb301c` prints `0`); the paid check's results (Task 11); the rehearsal's results; the rollback (the previous commit and a restart; pruned rows do not come back; `8fb301c`'s Chat hides the session threads again).
  - §23: the soak's fixed checks and `--dry-sentences`; the command's fixes.
- [ ] **Step 3: CLAUDE.md.**
  - The phase paragraph's sentence on 2B.
  - Where-things-live rows: "Assist mode on the page: the bar, Talk, the focus line, heard, following, the remote bar" (the Task 6 names); "the stack" (Task 7's); "the phone's Assist bar" (Task 8's); "Chat's spoken sessions, the assistant's switch, the Talk field checklist" (Task 9's); "the frozen aloud controller and Review's page parity" (`tests/js/aloud_8fb301c.js`, `tests/aloud_frozen.py`, `tests/test_aloud_page_parity.py`); "pruning a session's records" (`report.prune_assistant`, `walk.prune_ended`).
  - Dated conventions (2026-11-2x):
    - a session without a page token keeps `8fb301c`'s page behaviour;
    - the page token lives only in `aloud.pageToken`;
    - heard only after a tag's last clip ended or a counted press cut it, with its own token;
    - the stack draws the server's text through `esc` only, never `md()`;
    - `tests/js/aloud_8fb301c.js` is never edited;
    - functions the unedited page tests run gain no unstubbed call;
    - a new top-level line after an `aloud…` function is cut into it;
    - pruning never touches a live session or Review's walks;
    - the field checklists' item forms (`N.` for Review aloud, `AN.` for Talk).
  - "Known open points": the 2B list replaced by what this stage left (below), and the owner's three questions kept.
- [ ] **Step 4: Run** the document-reading files (`tests/test_stage4_agent.py tests/test_aloud_field.py tests/test_assist_field.py tests/test_definitions.py`), then the suite.
- [ ] **Step 5: Commit** with a message like: "Write stage 2B into the documents: Assist mode on the page in SPEC, the release, its deploy and its rollback in SETUP with the soak's fixed checks, and in CLAUDE.md the phase, where the page's new parts live and the rules that keep Review aloud as it was".

### Task 11: The look, the rehearsal and the one paid check (for the lead; nothing committed)

**Model tier:** an Opus builder for Steps 1 to 6; the lead for Step 7.

- [ ] **Step 1: Copies and trees.**
  - One backup-API copy of the live database, then copies of it, each in its own folder.
  - BEFORE is `git archive 8fb301c`; AFTER is `git archive <this plan's head>`.
  - Each server runs `--no-scheduler`, `PATH=/usr/bin:/bin`, `FACTOTUM_CONFIG=/home/robert/factotum/config/factotum.yaml` (never opened), ports 8751 to 8755. Sentences are off on each copy, confirmed through `GET /api/aloud`.
- [ ] **Step 2: Screenshots** at 1280×900 and 390×844 (touch and mobile emulation), each named `<what>-<before|after>-<1280|390>.png`:
  - Talk and a live Assist session on Today, Timeline, Projects, Search, Review, Chat, Log and Settings;
  - a list read with the second row in focus;
  - the strip with a typed turn;
  - the remote bar (two browser contexts);
  - the phone's task page with a session live;
  - a task opened from Review during Review aloud;
  - a choice question;
  - Settings → Review;
  - Chat → Spoken sessions with a thread open;
  - the five Review aloud states (Reading, Listening, a question, Paused, ended) on both builds.
  Typed lines go only into `#aloud-type` (sentences off) or are lines `commands.parse` reads.
- [ ] **Step 3: Review unchanged.**
  - The five Review aloud states' bar markup is equal on both builds.
  - Then `tools/aloud_soak.py --copy-of <copy> --sentences 5 --dry-sentences` (the FIXED tool, free) on BEFORE's and AFTER's page, each to the end. Expected: both pass every check. A difference between the builds is a finding.
  - `tools/aloud_restart.py --copy-of <copy>` on AFTER.
- [ ] **Step 4: A terminal session, free:** `python -m factotum assistant --db <copy>` with "what's overdue", "the second one", "done", "yes", "apply", "yes", "undo". Report the words, the batch (source `review`, `cause.kind` `assistant`, `applied_by` `said`) and its undo through History.
- [ ] **Step 5: Timing** (medians, ms, BEFORE against AFTER, workers warm):
  - 20 `GET /api/assistant/now`;
  - 40 typed Review aloud turns from a start the page makes. BEFORE: no mode, Review-only. AFTER: `mode: "review"`, `assist_ok` 1. AFTER within BEFORE × 1.25 + 5 ms, else a finding with the figure.
  - A stack redraw (`aloudStackDraw` timed in the browser);
  - `GET /api/chat/threads`.
  Scroll stability when the stack grows, by eye on the 390 px screenshots.
- [ ] **Step 6: Pruning on his data**, on a copy only. `report.prune_assistant(conn, 90)` and `report.prune_assistant(conn, 31)` on a copy (a script in the scratchpad), reporting the counts and that `user_version`, Review's walks and every other table are unchanged.
- [ ] **Step 7: The one paid check** (the lead; ceiling $0.30, enforced by the command before every model turn; `claude` on this command's `PATH` only):
  - `python -m factotum assistant --db "$DIR/paid.db" --sentences --ceiling 0.30 --json` with "what's the most important thing I could be working on right now", "what tasks do I need to have done in the next week", "the second one", "please put this one at the top of my list", "what should I be working on for <a project the copy holds, typed by the lead>".
  - Then, on a copy with a Review pass begun, one Review-mode session through the command started with `mode` review and an item in front: "could you pin this one to the top", and "what is this task about".
  - Report per turn: path, tool calls, cost from `runs`, `claude_ms`, `first_ms`; that the model wrote no text after each view (the thread's `not_said` empty, no "Nothing to add."); that in Assist mode the pin was staged through `focus_decide` and read back by the server; that in Review mode the pin was refused in one sentence; the total spend. Expected spend about $0.10 to $0.15.
- [ ] **Step 8: Report** to the lead: paths, results, timings, the paid spend, what could not be shown without the owner (his voice through the ear, his iPhone's audio session and microphone permission across launches, the wake lock, his earbuds' keys, real audio output, the Access sign-in, an open page through the real restart), and the field checklist to send him.

---

## What stage 3 needs from this stage

- **From 2A, unchanged:**
  - the kinds' `moves` hook (stepping adds next, back, first and continue);
  - `walk.step` to write;
  - `match_in`'s stage-3 rows left out and pinned as not understood;
  - `card_said_json` and the message's `card`, empty;
  - `assistant_view`'s `step`, refused;
  - `last_act_json` carrying the tray kind only;
  - `revs.cards` at 0.
- **From 2B:**
  - the stack's third block (Waiting) is not drawn; `/c/<id>` does not exist;
  - in Assist mode, Next on the earbuds and "next" / "back" by voice do nothing;
  - `aloudStack()` has the slot for the waiting block.

## Carried to stage 3 (deliberately left, with the reason)

1. **The identical re-stage keeps origin `assistant`.** A row the owner re-stages on the page with exactly the value the model staged keeps origin `assistant`, so the voice keeps the stored name until Apply. Fixing it changes `tray.write`'s idea of a change (Review's path, the golden file); the screen already shows the value and the owner applies it.
2. **The matcher's tuning list**, to be decided with what A12 and the owner's use show:
   - "note that one is wrong", "note it down";
   - "remind me at nine" with no day, "I've got an hour", "5 mins";
   - "for the the grant" accepted;
   - "Mm" (Ruling 11);
   - "I meant Friday week" (Ruling 10).
   Each changes what the fast path takes, and several change Review aloud (a said re-recording).
3. **Review aloud's two faults as deployed:** a long "tell me more" losing "And more on the screen."; the ending's reply against its clip. Each changes Review's sayings; the said recording keeps them until a stage that re-records it on purpose.
4. **F9** (only source `Manual` counts as the owner's own text, for the mark) and the stranger's display name exempting a one-word task name from `names_task` (Task 9 of 2A, minor): stage 5's mark.
5. **A tool that compares two builds on a version-3 copy** (`tools/walk_parity.py` refuses anything but version 2): the rehearsals of 2A and 2B use their own scripts; a stage that changes Review's routes should build it.
6. `walks` of kind `review` are not pruned (nor were they before).

## Open with the owner (his three questions; nothing in this plan depends on an answer)

1. **A spoken Apply is trusted like a tap**, even when the tray holds a row a connector or skill staged with a stranger's address: `applied_by` `said` is in `mcp_server.HAND_APPLIED`, so `_spoken_applies` counts the address as known. The words for him are in CLAUDE.md "Known open points" (1).
   - **Keep** (today): nothing to build.
   - **Limit a spoken Apply for such rows** as an Apply nobody tapped is: `_spoken_applies` distrusts a `said` Apply whose `staged_by` names connector or skill; the rows count toward `server.mcp_apply_hourly_cap`. About 40 lines and four tests in `mcp_server.py` and `tests/test_aloud_origins.py`. Review aloud's said recording does not apply such a tray, so no re-recording. Told at that deploy.
   - **Name the new address in the read-back:** a new sentence in `review_mcp.SAID`. It changes what Review aloud says before an Apply, so it is a deliberate re-recording of `tests/golden/review_said.json` in that stage. About half a day.
2. **The model's edit replaces his own staged row** for the same field (said "That replaces what you had staged …").
   - **Keep** (today): nothing to build.
   - **Refuse the model** when a row of origin page, said or carry is staged under that editor key: `review_mcp.edit` answers a refusal and the turn says so. About 30 lines and tests in both modes. Review mode's tool answers change, so `tests/test_mcp_aloud.py`'s Review-mode edit pins and possibly the said recording move: a planned re-recording.
3. **The Apply read-back says "renamed" but not the new name**, and the voice keeps the old name until Apply (Ruling 27).
   - **Keep:** nothing.
   - **"renamed to “…”"**, quoted and marked as Claude's words (`from_others`): about 20 lines in the read-back. It changes Review aloud's read-back words: a planned re-recording of the said recording. Half a day.

## Planner's calls

1. **Ruling 29 is fixed from `tests/conftest.py`, not in each fixture, and `tests/review_said.py` stays untouched.**
   - **Why:** an autouse fixture records every `Keeper` begun during a test and stops and joins it at the test's end. That covers every maker of an app, the harness `review_said._Run` (whose file is "never edited" but for its `TOOL` table) and any not yet found.
   - **The proof:** the affected files 20 times under `-n 8`, and `tests/test_keepers.py`'s check that `review_said.py` and its recording are byte-identical to `8fb301c`.
   - **Trade:** a keeper a test means to keep alive past its end cannot exist; none does.
2. **`tests/test_aloud_page.py` stays wholly unedited**, a departure from design §9.3 commit (c) and the old plan's Task 4, which rewrote `test_the_hooks_sit_in_the_one_path` and `test_media_keys`.
   - **How:** a session without a page token keeps every behaviour of `8fb301c`: leaving Review ends it, a task page pauses it, the media keys act on Review only, no follow. Only a session holding a token gets the new ones. The keydown line `:6305` is kept byte for byte and a second listener is added. The harness's stubbed start answers carry no page token, which is exactly a Review-only session.
   - **Trade:** two code paths for one bar. In return, with `assistant.enabled` off the page is provably `8fb301c`'s.
3. **The Review tab's "Review aloud" starts with `mode: "review"`, so its sessions may leave Review (`assist_ok` 1): a told change.**
   - **Why:** decision 1 ("Review aloud is one mode of the assistant: one session, one bar"), design §5.3, §12.1 row 38 (opening a task during Review aloud brings it into focus, which the focus route refuses for a Review-only session) and Ruling 20 all need it.
   - **What he can newly hear on the Review tab:** the view asks listed in "What this deploy changes" item 6, answered with a list and switching to Assist mode; "actually <answer>" taken without a model turn; the model answering a listed question with a list (Ruling 20).
   - **What stays:** every Review word answers as today (Rulings 13 and 15: Review's table first, references and changes never tried in Review mode, a bare "for <project>" left to the model), proved by Task 5's said-script test with `mode` review.
   - **The cost:** about one more connection and three small reads per say (`_assist_extras`), measured in Task 11.
   - **The way back:** with the switch off, the start is Review-only and nothing of this applies.
4. **The frozen controller, `tests/js/aloud_8fb301c.js`,** is stage 0's method (`tests/js/screen_db5dfbc.js`) applied to the aloud controller. It is cut by the harness's own rule from `git show 8fb301c` and checked against git. The differential compares calls with bodies, plays and the bar after every step, not only `ops` paths, and runs under both server shapes.
5. **"Back to review", said or tapped, brings the page to the Review tab** when the session is held here (design §5.3 says what the server does, not what the screen does). By ear alone the owner hears the item either way; at a glance the screen must show what is read.
   - **Trade:** one tab change he did not tap. He asked for it by word.
6. **A single selection tap on a desktop row does not move the voice's focus.** Opening does (the chevron, a double-tap, `e`, a Top tile's double-tap, the task page, a link in the stack). The design's "a tap on a row" (D6) is honoured on a phone, where a tap opens the task page, and by the stack's numbered rows.
   - **Why:** a desktop selects rows for bulk actions by single taps, and five of them would be five counted presses and five spoken names.
   - **Trade:** `by: "row"` stays on the server, unused by this page.
7. **A device that does not hold the session moves its focus only while that session is in Assist mode.** A desk click never pulls the phone out of Review aloud.
   - **Trade:** a task opened at the desk during Review aloud on the phone is not said there; "the remote bar" still shows.
8. **Off Review (and in Assist mode), the page's guess at "counted" is generous.** Any press on a control outside `#aloud` counts, but a fixed list of controls that never reach a counted route (tabs, folds, the chevron, links, the tray's toggle, the voice's own buttons, Talk). `data-press` marks only the stack's rows.
   - **Why:** the old plan marked every control that reaches a route in `PRESS_ROUTES`, a sweep of hundreds of controls that the tray's queue makes impossible to read statically. The guess only decides whether the page drops its question and a reply locally. Too generous, and the server's next say clears a question the page stopped showing (safe). Too stingy, and a yes meets "That question has lapsed." (safe but confusing).
9. **The strip has no Take back of its own.** The tray already lists the model's rows, marked "from Claude", with their own Take back; "Take back keys off the TRAY" is met by keeping it there. The strip shows a staged chip only for a fast-path turn (`strip.staged`), pointing to the tray.
10. **Chat lists the spoken sessions apart** (`sessions`, the newest ten), so the owner's own 30 threads are never pushed off the list by voice sessions (the rollback note of 2A). There is no Send box and no Delete, and the server already refuses both (409). This departs from the old plan's `chat.threads(sessions=True)`, which would have mixed them into one list of 30.
11. **Pruning reuses `review.aloud.turns_keep_days`** (90 days after the session ended; at least 31; 0 never). It applies to the session thread, `assistant_seen`, `assistant_read` and the ended walks of kind `list` / `one`, in the nightly job beside `aloud_turns`'.
    - **Why:** they are one record of one session, kept for the same time. One file-only key already exists, so there is no new key, no migration and no YAML change but a comment.
    - The design puts the pruning of ended session walks in stage 3 (§9.4); it comes now because the owner was told at 2A's deploy that 2B bounds these tables.
12. **The prompt gets its two lines in this stage, with this stage's one paid check** (ceiling $0.30, Task 11 Step 7), and is not carried.
    - **Why:** 2B is where Assist mode's model first reaches the owner, and the two contradictory pin lines bear on Assist mode.
    - Line 41 stays verbatim because `tests/test_aloud_assistant.py`'s REQUIRED pins it; the scoping is done in line 42, so no existing test is edited.
13. **Marking a tray replay is ruled out.** Since 2A's fix pass an identical replay counts no press. A replay that still changes the tray is the owner's earlier tap landing now: a turn opened before it landed did not see it, so counting it is right.
14. **`/api/add` and `/api/chat/create` counting a press on a 400, and a proposal's Apply on a 409, are ruled out.** Each is a hand's tap; counting first is 2A's Planner's call 17, and the only cost is a dropped turn.
15. **A reminder's Done or Snooze from a notification counts a press** (taken). It is a hand's change of a task, and `/r/{token}` sits outside `/api`, so `PRESS_ROUTES` does not list it and a test pins it.
16. **"Mm" (Ruling 11) stays as it is;** the field checklist's A12 asks the owner how often it happens. Changing `match.BACKCHANNEL` changes Review aloud's answers.
17. **The identical re-stage is carried to stage 3** (Carried 1).
18. **The new checklist sits in SETUP §23 before "### On the phone", numbered `A1.` to `A12.`**
    - **Why:** `tests/test_aloud_field.py` reads every `**N. ` line from "### On the phone" to the end of the file and pins 17 items. Placed after it, or numbered alike, the new list would break that unedited test.
    - The page is `factotum/web/assist-field.html`, served like `aloud-field.html` and not in `api.STAMPED`.
19. **In Assist mode the earbuds' Next does nothing and Previous says the focus again.** Stepping (next / back) is stage 3's (2A's Planner's calls 20 and 21); a Next that silently did nothing at Review's `]` would mislead.
20. **The page needs four small server changes, made first (Task 3), never invented in the page:**
    - `mode` in the say answer's extras (Assist mode with nothing in focus is otherwise indistinguishable from Review mode after an Apply);
    - the extras on a model turn's final (after `assistant_view` the page needs the new focus token for its next `front`);
    - the strip's `thread_id`;
    - the walk rows' `changed` (the design's "changed since", dropped by `_walk_rows`).
21. **Following.** `GET /api/assistant/now` every 3 s while a session is live (here with a token, or elsewhere), every 15 s with none, on visible signed-in pages with the assistant on; never for a Review-only session, nor for a Review-mode session held here on the Review tab, where Review's own `followPass` already watches the takeover.
    - **Trade:** one 2.5 ms read every 15 s on an idle open page.
22. **The soak's listener check compares what lies outside `#panel`.** The panel is rebuilt on every render, and Chromium's whole-page count follows which Review card is drawn (2A's rehearsal: 129 against 76 listeners on two cards, identical on both builds). The old figure stays in the report as information.
23. **The soak tool gets a test file** that imports only the `.mjs`'s exported pure checks in a node subprocess and reads one pure function of the `.py` by `ast`. This departs from "never imported by a test": the `.mjs` already exports those functions "so they can be tried alone", and nothing starts a browser or a server.
24. **Eleven tasks instead of the old plan's eight.** The soak and the server items come first, so the page is built on what it reads, and each page task leaves a coherent page. Talk appears only once the bar can follow a session (Task 6); the stack (Task 7) and the phone (Task 8) complete it. The old Task 1's three helpers are Task 5, with a fourth, `aloudAssistOk()`.
25. **`aloudOpened(id)` of the old plan is `aloudFocusOpen(id)`.** `aloudOpened()` exists (the start's "read the front", `app.js:2914`), and renaming it is forbidden by the harness rule.
26. **The bar under a phone's task page uses a body class** (`body.aloud-aok`) and keeps the old `body.page-on .aloud { display: none }` for Review-only sessions. `#aloud`'s `className` is pinned by `tests/test_aloud_page.py` and must not gain a class.
27. **A heard report is stricter than Review's "read out".** Review counts an item read when its reading is cut by any press of its own (Listen, Yes / No, a typed send). In Assist mode only a natural end or a press the server counts marks the focus heard. After a Listen cut, a spoken change is asked first, and the server reads the line again: the safe direction, as the brief asks.

## Where the design and the code disagree

- **Line numbers since `db5dfbc` / `bb3ab54`:**
  - `render`'s end and pause are at `app.js:1857-1858`; the `keydown` hook at `:6305`; `aloudBarHtml` at `:4109` and the bar's gate at `:4150`; `aloudMediaAction`'s gate at `:3611`; `body.page-on .aloud` at `app.css:1283`.
  - `test_the_hooks_sit_in_the_one_path` is at `tests/test_aloud_page.py:286`, `test_media_keys` at `:2880`.
  - `tests/test_aloud_page.py` has 151 test functions and 80 `aloudBarHtml()` call sites at `8fb301c` (N4 and the old plan counted 85 references).
- **The focus's name:** `focus.current` carries no name (`{walk_id, kind, key, task_id, token, how, heard, n, pending}`); only `GET /api/assistant/now`'s public focus does. The holder's focus line takes the name from the page's own row (`byId`), the remote bar from `now`.
- **A list page's clips** are tagged `{row, list: {walk_id, keys_said, next_start, token}}`, not `{row: n}` alone (2A's plan); a reply's sentences carry `list` and `focus`.
- **A start with `mode` and the switch off** answers `page_token: null` (the key present), not no key.
- **`GET /api/chat/threads/{id}`** answered `{id, title, created_at}` with no `origin`, so the page could not tell a session thread from its own. Task 3 adds it.
- **`chat.threads(sessions=True)`** mixes the two kinds in one list of 30; the page uses the new `chat.session_threads` (Planner's call 10).
- **`tests/test_aloud_field.py`** reads `**N. ` items from "### On the phone" to the END of SETUP, not to the next `##` (Planner's call 18).
- **Design §5.4's `guard(..., focus, seen_focus=)`** names are 2A's `guard(..., front, seen_front, token=, need_heard=)` (2A's Planner's call 22); unchanged here.

## For the lead

1. **Tell the owner at the deploy:**
   - Review aloud's sessions can now leave Review when he asks a list question, and "back to review" returns (Planner's call 3);
   - opening a task during Review aloud brings it into focus instead of pausing;
   - with the switch off everything is as before;
   - the measured costs;
   - the pruning at 90 days;
   - Ruling 27's sentence: "a task Claude marked as waiting stays in the voice's lists until Apply while the screen already shows it waiting; the voice says the stored truth";
   - Ruling 18's sentence: "a model steered by a stranger's text can move the focus, audibly, to a task the stranger named; nothing changes without your yes".
2. **Send him the field checklist** (A1 to A12) with the deploy note, and the three open questions with their costs.
3. **Record the suite's count at `8fb301c`** before Task 1, and keep the paid check of Task 11 Step 7 inside $0.30.
