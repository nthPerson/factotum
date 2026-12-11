# Conventions: The core (config and Settings, the database, batches and undo, the definitions and views, the MCP server, connectors, Chat, headless runs)

Moved whole from `CLAUDE.md` on 2026-11-26 (nothing reworded). Read this file before touching this area; each bullet names the
code and, where one exists, the test that pins it. The always-loaded rules are in `CLAUDE.md`; the other areas are beside this file.

- **Settings-tab keys are a whitelist** (`config.SETTINGS_KEYS`). A new toggle needs the key
  there, its code default in `config.DEFAULTS`, a control in `web/app.js` `renderSettings`, and a
  default in the example YAML; a number control's `min` goes in `config.MINIMA` too (PUT /api/settings refuses below it, 2026-11-11), and a
  select's choices in `config.CHOICES` (it refuses anything else; the ripple model takes any one model name, `MODEL_RE`).
- **Absent means off for the scheduled paid runs and anything that sends mail** (2026-11-10): a scheduled
  paid Claude run, a mail, a write to an outside service happens only when its switch is explicitly on. The
  default lives in `config.DEFAULTS` as False and the code reads it with `C.value(cfg, key)`, never
  `C.get(cfg, key, True)`; a new Settings key needs its `DEFAULTS` entry too (with `SETTINGS_KEYS`, the
  control and the example). Ripples and filing are the two exceptions (2026-11-11, the owner's decision;
  `config.ON_WHEN_NEW`): on unless switched off, because each runs only after something the owner did (a
  linked task closed or changed; a task added by hand with only a name), costs cents (about 3 cents a ripple
  run, at most the hourly cap; about 4 cents a filed task; measured 2026-11-11) and writes nothing History
  cannot undo (tagging of new tasks, 2026-11-27, joins them by the owner's decision D5: its bullet is at the end of this file).
  `OLD_DEFAULTS` has them False, so `effective --as-before` shows them turning on.
  `tests/test_stage3.py::_code_defaults` fails when a literal default in the code disagrees with the table.
  `DEFAULTS` holds the Settings keys only; a file-only key (`scoring.links.*`, 2026-11-11) keeps its literal
  default in the code, and the example, `tests/fixtures/factotum.fixture.yaml` and the starter carry the same value.
- **Settable task fields are a whitelist** (`batches.SETTABLE`). `score`, `priority`, `status`
  and `mentions` are derived or owned by automations; a change that names them is rejected
  with a reason, not applied.
- **Task ids continue Notion's numbering.** Never renumber; `Task-<n>` is what the user types
  and says.
- **`mentions` is append-only evidence.** Bump it through `db.add_mention`, which also moves
  `last_mention_at`; that timestamp is the fade clock.
- **Daily jobs are "at or after HH:MM, once per day"**, keyed by `state.last_run.<job>` in the
  settings table. A fresh deploy after the brief time sends the brief immediately; seed the key
  for today if that is not wanted. Never run two schedulers against one database.
- **`db.log_run` and `set_setting` do not commit; the caller does.** A scheduler branch that logs
  and returns without `conn.commit()` leaves the thread's transaction open: the row is invisible to
  the API's connection and, worse, the thread holds SQLite's write lock, so every UI Apply fails
  with "database is locked" after the 5 s busy timeout (bit on 2026-11-01).
- **`set_setting` JSON-encodes what it is given.** Pass the list or dict itself and read it back
  through `get_settings`; passing `json.dumps(...)` stores a string of JSON and the reader gets a
  string (bit the Canvas announcements on 2026-11-02).
- **Headless runs pass `--setting-sources "" --disable-slash-commands`** (2026-11-02): without them
  the user's own SessionStart hooks, plugins and skills load into every `claude -p` run (~5 KB of hook
  output and the user's permission mode showed up in a probe). The runner adds both to every command.
- **A chat run whose MCP server fails to start still "succeeds"** (2026-11-02): `system/init` reports
  `{"name": "factotum", "status": "failed"}` and the model answers from thin air (haiku invented task
  ids). The chat prompt says to report a failed tool; the UI shows the init warning; `chat-check` is
  the test. The server is `python -m factotum mcp` with `PYTHONPATH` set — a missing subcommand or a
  stdout print before the protocol starts breaks it silently.
- **`factotum mcp` must never write to stdout except JSON-RPC lines**; logs go to stderr. Its DB
  connection is `query_only`, so a tool that tries to write raises instead of bypassing batches.
- **Every state-changing `/api` call must carry `Content-Type: application/json`** (2026-11-02): a
  middleware answers 415 otherwise, so a body-less POST (undo, apply a proposal) is never a browser
  "simple request" that rides on the Access cookie. `fetch` with no body still needs the header; the
  UI's `api()` helper sets it, tests pass `json={}`.
- **`mcp_server.Context` sets `PRAGMA query_only` on the connection it is given** (2026-11-02): never
  hand it the API's shared connection; the `/mcp` route opens one per request, and `stage_changes`
  writes through `ctx.writer`, a separate connection.
- **`/oauth/authorize` must never be in an Access bypass policy** (2026-11-02): the consent page's
  only login is Access. It verifies the `Cf-Access-Jwt-Assertion` JWT (needs `server.oauth.access_team`
  and `access_aud`) and never a bare identity header; offline tests monkeypatch `oauth._fetch_certs`.
- **`create` is a batch op and its undo drops the row** (2026-11-04): never a DELETE — task ids are
  forever and the mirror may already have a Notion page. Imports, sync-file and Canvas still create
  outside a batch (upsert by `source_key`); connector / skill creates ride in one, and since 2026-11-10
  so does Chat's Create (`chat.create_from_proposal`, source `Chat`); since 2026-11-11 so does Create on
  a Review suggestion card (`api.create_suggestion`: one `review` batch with the create, its links, a mail
  card's `follow_thread` and the card's `judge_evidence`; Create after its Undo reopens the dropped task).
  A batch create's Source follows the batch source (`batches.created_source`) unless a Python caller sets
  `created_source`; `source_link` and `account` on a create are Python-only too (the API strips all four).
- **`apply_changes` exists only when `server.mcp_writes` is `apply`** (2026-11-04): hidden from
  `tools/list` and refused on call otherwise, on both the HTTP route and the stdio skill server
  (which re-reads the setting on every call). A chat turn never has it (no writer). Whatever the
  mode, the write is `batches.apply`.
- **Nobody taps Apply on a direct write, so the validator is the check** (review 2026-11-04):
  `_validate_changes` rejects a value the cleaner would drop (a bad due, an unknown effort or
  project, a name over 80) instead of losing it; `task_id` must be `type(...) is int` (True is
  Task-1); direct changes are capped per hour; and an address a direct batch put on a task is not
  in `known_recipients`. A new settable field needs a line in that validator, not only in `SETTABLE`.
- **The watch columns are not `SETTABLE`** (2026-11-04): `close_on_sent_since` / `close_on_sent_to`
  are written by `watch_sent` / `unwatch_sent` only, and the watched address never goes into
  `counterpart`. The sweep ends the watch when it fires, so a reopened task is not closed again.
- **A Settings-tab override hides a YAML edit** (2026-11-02): every `SETTINGS_KEYS` control auto-saves,
  so once a box has been seen unticked the database holds `false` and `C.effective` prefers it to the
  file. `server.oauth.enabled: true` in the YAML did nothing until the toggle was ticked in Settings.
  Change such keys in Settings; the YAML is their default for a fresh database. Since 2026-11-10 only
  the control that changed is saved (`settingsDirty`); the overrides saved before that stay until removed
  from the `settings` table, and `factotum effective` shows them with the origin `settings`.
- **The API's connection is opened with `connect(path, shared=True)`** (2026-11-04): sync routes run
  on a thread pool over one connection, and Python's sqlite3 hands two threads running the same SQL
  the same cached statement, so a read came back short or raised (a 500 on about one request in
  twenty when two arrived together; worse, `get_settings` silently returning half the rows).
  `shared=True` is `cached_statements=0`. Any new connection used from more than one thread needs it.
- **In Chat the selection is the attachment list** (2026-11-05): `attachedIds()` has no focus
  fallback there and Esc does not clear it; the bulk bar is not rendered on that tab.
- **The planner can run more than once a day** (2026-11-04): a create's `source_key` is
  `planner:e<evidence id>`, never date + counter (a second run overwrote the first run's task through
  `upsert_task`), and the prompt lists unjudged suggestions so they are not proposed again.
- **An empty `due` from a recording is "not said"** (2026-11-04): `sync_file.apply_result` drops it
  (with `hard`) on an update and on a re-synced create; only the UI, a command, Chat or a connector
  removes a date. `_clean_task_fields` is shared with those paths, so the rule lives in apply_result.
- **Removing a due date clears `hard` and `due_is_datetime` in `batches._apply_one`** (2026-11-04),
  and `""` means `None`. The connector's hourly cap counts those rows (`mcp_server._rows_written`).
- **Undo skips any field whose current value is not what that batch wrote and says so** (2026-11-10);
  undo entries written before 2026-11-10 carry no `new` and are restored unchecked. When every entry is skipped
  as changed since, nothing is written and the batch stays not undone (`undone: false`; review 2026-11-11: it
  was marked undone with nothing restored, and could never be undone after the later batch was).
- **A staged text edit carries `expect`; a note is `add_note`** (2026-11-10), appended at apply time.
  Never send a whole new `context` built from an old read.
- **Migrations are `db.VERSIONED`, keyed by `PRAGMA user_version`** (2026-11-10); one that changes data
  declares `needs_backup` and gets a backup-API copy in `data/backups/` first.
- **The words "blocked" and "dependency" appear in nothing a user or the agent reads** (2026-11-10):
  say part of, steps, waits on, frees, same as
  (`test_nothing_the_user_or_the_agent_reads_says_blocked_or_dependency`).
- **A staged change's tray key is `stageKey`** (2026-11-11): a link is `rel:<a>:<kind>:<b>`, never the bare id (that is the task's decision and would be overwritten); a new op needs a branch in `stageKey`, `changeWords` and `stageProposal`, or the tray drops or mislabels it.
- **Opening a task stamps `neighbours_seen_at`** (2026-11-11; `GET /api/tasks/{id}`, every call, paging included): the page fetches it only for an opened row or the task page (`ensureDetails`), never for every row, and clears the row's "updated by" marker itself when it arrives.
- **A redraw that runs when a typed field blurs lands inside the press that blurred it** (2026-11-11): between its
  mousedown and its click. `editRefresh` redraws a row's chips through `afterPress` (held until the click; a touch until
  its click) and `patchHtml` (unchanged chips stay the same nodes); a replaced or moved chip lost the first tap.
- **Today may draw a task in a group it has no date for** (2026-11-11; since 2026-11-22 the server's `views._arrange_today` pulls a task that frees a hard-dated one into that group, `pulled` in the lists) and a filter may hide a row: `jumpTo` resets the link filter to All before giving up, and opens the task page when no list holds the id.
- **With no links nothing is drawn** (2026-11-11): the link bar, the legend and the Linked view appear only when `hasLinks()`.
- **A ripple batch's `cause.batches` is how undo finds it** (2026-11-11); a new automatic batch that should
  be undone with its cause needs the same key.
- **A value a run may write back is JSON-escaped in its prompt, never HTML-escaped** (review 2026-11-11): the
  ripple prompt `html.escape`d task text, and a rewrite that kept the owner's words wrote "Q&amp;A" into the
  text (and an address with `&` came back changed, so the guard turned the rewrite into a note). `ripple._q` is
  one JSON string with `<`, `>` and the line-break characters as JSON escapes, which a reader turns back.
- **Every prompt builder fills its `{{placeholders}}` with `prompts.fill`, in one pass** (polish 2026-11-11): filling
  them one after another pasted the row list into a task name that held "{{rows}}". A value written on one line of a
  record goes through `prompts.one_line` / `esc_line` (or `sync_file.flat`), which removes every character
  `str.splitlines()` splits on (`\r`, U+2028 and U+0085 started forged evidence lines in the planner's prompt; a
  `.replace("\n", " ")` is not enough); JSON in a prompt gets `prompts.json_breaks`. The planner's, the summary's and
  mail triage's lines stay HTML-escaped (tests pin it), so their replies go through `prompts.unescape_reply` before
  anything is stored ("Q&amp;A" became a card's name).
- **Search reads every task and matches in Python** (2026-11-18, `search.run`): no index and no second copy of the text. A new
  searchable column goes in `search.COLS`, `WITHIN` and `WEIGHT`; a new filter in `normalise`, `said`, the route, the `tasks_search` schema and
  `web/app.js` `SEARCH_BLANK`. `fold` keeps one character for one character, because the marks sent to the page are positions in the text as
  written. `(none)` is the filter value for rows with no project, source or effort. `/api/search` (Find, the task picker) is another function and
  keeps its own order.
- **What a place adds to a chat prompt is the server's words** (2026-11-18): a turn from Search sends the search's parameters and the server runs
  it again (`chat.search_place`); a turn from a suggestion card sends the draft and the server cleans it (`chat.clean_draft`). Each lands as one
  JSON value on one line. Never paste a sentence the page wrote into a prompt.
- **Every write on the API's shared connection takes `commit_lock`** (2026-11-11, `api.create_app`, an `RLock`):
  from its first write to its commit or rollback — `batches.apply` / `undo`, every route that commits (GETs that
  stamp included), a helper that commits (`by_hand.add`, `chat.create_from_proposal`, `chat.turn`, `app_push.send_test`
  take it as `lock=`), and the chat turn's worker. The request threads share ONE transaction: one thread's commit
  committed another's half-written batch (a batch row with no undo data) and a rollback threw another's work away;
  Applies answered 500 for writes that had landed (review 2026-11-11). Never held across a Claude run or a network
  call: commit, let go, call, take it again. Order: `turn_lock`, `chat._CREATE_LOCK`, `by_hand._ADD_LOCK`, then
  `commit_lock` last. No `async def` route writes (it would run on the event loop). The scheduler has its own
  connection and never takes it; `GET /api/review/count` reads only and stays out. `GET /api/lists` and the `lists` part of
  `GET /api/tasks` read only but take it (2026-11-22, Ruling 11): they read the tray, and on the one shared connection a read
  would see another request's half-written tray write, whose bumped revision, if it rolled back, the next good write reuses, so
  the page would keep lists built from rows that never were as "not older". Taken alone and last, around `views.screen_lists` only.
  `tests/test_review_fixes.py::test_every_write_on_the_shared_connection_in_the_api_takes_commit_lock` fails a route that forgets.
- **`/api` must never answer 401, 403 or a redirect** (2026-11-10): the page reads each as an expired
  sign-in and shows "Sign in again".
- **The build stamp covers `api.STAMPED` only** (2026-11-10): a new file the page loads joins that list
  and gets the `?v=` stamp; a Python-only change reloads no page.
- **No `config/factotum.yaml` means the starter** (2026-11-10): `config.load` falls back to
  `config/factotum.starter.yaml`, marks the dict `_starter`, prints one stderr line per process, and the
  page shows "Starter settings in use." on every tab. A `FACTOTUM_CONFIG` naming a missing file falls
  through to `config/factotum.yaml`, then the starter, never to the example.
- **`owner.timezone` empty or not a zone means the machine's zone** (2026-11-10): `config.load` fills it
  from `TZ`, `/etc/timezone`, the `/etc/localtime` link, else `UTC` (a misspelt name prints one stderr
  line); `factotum effective` shows that origin as `machine`.
- **Accounts are seeded once** (2026-11-10): `db.seed_accounts` records `state.accounts_seeded`, so a
  table emptied on purpose stays empty; a table that already has rows is marked without inserting, an
  empty seed list does not use the seeding up, and the starter is never seeded from.
- **A task added by hand exists on Enter** (2026-11-11; `POST /api/add`, one `ui` batch, Source `Manual`);
  everything else a person edits stages. Its `key` makes a retry or a second Enter the same task
  (`source_key` `add:<key>`); a new line needs a new key, and each box has its own (`addKeyOf(box)`, `renewKey`):
  with one shared key a lost response let another box's line come back `already: true` and be erased (review 2026-11-11).
- **An add line is never a tray command** (2026-11-11): `commands.parse` returns None for it; `parse_add`
  reads it, a refused part stays in the name, and the page sends add lines to `/api/add` before `/api/commands`.
- **A chat create in the tray is `from_chat`** (2026-11-11): the server takes its fields from the stored
  proposal and sets `source_key` and `created_source`; the API strips both from what the page sends. A link may
  name a sibling create's `ref` only inside one batch with that create (or once Create made it); in the tray
  that ref is `m<message>-<index>`, never the model's `s1`, which another message may use too.
- **The `who` field writes `counterpart` or `waiting_on`** (2026-11-11), never both.
- **`follow_thread` is a batch op whose undo deletes the `links` row it added** (2026-11-11); connectors cannot send it.
  A chat reply's `link_thread` is a proposal like the others (polish 2026-11-11): the page stages it as `follow_thread`
  with the run's newest seen message time as `at` (`mcp_server.seen_threads`), so nothing is linked before Apply; a chat
  create's cited threads ride in its batch (`chat._follows`), never `add_link` after it.
- **A filing run is dequeued before it runs** (2026-11-11): a failed one is logged and not retried; `file-task` runs
  it again by hand.
- **A run kind's budget, timeout and model default to `runner.BUDGETS_USD` / `TIMEOUTS_S` / `MODELS`** (2026-11-11), the example's values (a test pins them): a new run kind needs a line in all three and in the example.
- **"Show how it would be read" is per browser** (`localStorage['factotum.rvsay']`, read and written inside `try`), and the page writes no
  words of its own there: it draws the server's `say`, basis and question.

- **The stdio skill server reads Settings again before every call** (2026-11-20, `Context.refresh`): a Claude Code session outlives a
  change in Settings; a chat turn's server (no writer) does not refresh.

- **A new Claude run kind passes `usage=res.usage` to `db.log_run` and gets its line in `usage.FEATURES`** (2026-11-20): Usage counts only rows with
  `claude = 1`, so a wrapper row may share a run's name; a row with a NULL flag (one an older build logged after a rollback) counts when its cost is
  above zero, and a flag of 0 never does (`usage.summary`).
- **A recording's retry logs each attempt's own cost, never a running total** (2026-11-20): the final row carries the last attempt's cost, and a chat
  turn's failed first attempt is a row of its own.
- **`total_cost_usd` is what a run would cost at API prices; say so wherever it is shown** (2026-11-20): on a subscription it is not a bill, and Claude
  does not report how much of the plan's limit a run used.
- **In a Claude process that stays open, `total_cost_usd` is cumulative** (measured 2026-11-20, `docs/superpowers/research/2026-11-20-review-aloud/kept-open.md`):
  the figure for one turn is `model_usage_since_last_result`, else the difference of `total_cost_usd` (`runner.turn_usage`). Review aloud's process
  (2026-11-21) is the one such process; it logs one `runs` row per turn.
- **The envelope's `usage` is the run's own tokens; `modelUsage` can include a side call on another model with more output tokens** (2026-11-20):
  `runner.usage_of` picks the model by cost.
- **"Tokens in" on the Usage view is input plus cache read plus cache write** (2026-11-20, `usageHtml`); the day bars draw cost, and `by_day.tokens`
  (all four counts) is not drawn. The Runs table's Tokens is one run's four counts added up, the split in its title (`runTokensHtml`).
- **`Usage.known` is False only for a run that ended with no envelope at all** (2026-11-20: a timeout, a crash, a stream with no result
  event; `runner.usage_of`; corrected 2026-11-21: an envelope without a `usage` object is a known zero), and `db.log_run` stores its model with NULL tokens, turns and API time, never 0: nothing was reported. Usage counts
  such a failed row with no cost as `unknown_cost` and shows + on the cost; a new path that knows a run started but has no envelope passes
  `usage_of(None, model)`, never `Usage(model=…)`.

- **After a 409 for a session that is not live, the rollback has happened first** (2026-11-21): `session.touch` and `said` raise `NotLive` after
  `BEGIN IMMEDIATE` on the shared connection, inside `api._aloud_write`, which rolls back under `commit_lock` and re-raises; `_not_live` only answers
  (a rollback there, outside the lock, would throw away another request's transaction).
- **A matched answer acts only through `review_mcp`'s functions on the turn's own connections** (2026-11-21, `turns.context`, `review_mcp._begin`):
  never the API's shared connection, and every write start in `review_mcp` goes through `_begin` so `Context.guard` runs; a bare `db.begin_write` there
  would let a turn the owner's hand overtook write anyway. `guard`, `confirm_key` and `reads_out` are settable only by `turns.context`; the connector
  and the stdio server never pass them (`tests/test_aloud_turns.py`, `tests/test_stage3_review_tools.py`).
- **A kept-open Claude process has one command line and is checked before every result** (2026-11-21, `runner.kept_command`, `kept_init_ok`, `KeptOpen`,
  `tests/test_runner_kept.py`): never `--bare` (no login), `--resume` (the process is the conversation) or `--max-turns` (not measured whether it counts per
  process); `--tools ""` takes every built-in tool away. The `system/init` must show `factotum` connected, at least one `mcp__factotum__` tool and NO tool
  that is not one (a built-in tool in the list ends the process); a result is refused on a process that never showed an acceptable init. One turn's cost is
  `model_usage_since_last_result` or the difference of `total_cost_usd` (`runner.turn_usage`). Never write a second user line while a turn is open (the CLI
  queues it as a turn of its own). stderr goes to a file, never a pipe; the process has its own group (a kill hits the group); every wait is bounded on the
  monotonic clock; the deadline is checked after every listener call, so a listener hands off and never blocks.
- **The session's budget is summed in Python from `runs`, and a turn with no cost counts as at least a floor** (2026-11-21, `Assistant._spent`,
  `assistant.counted_usd`): `claude.budgets_usd.aloud_turn` is one session's, not a turn's, and the process gets the remainder as `--max-budget-usd`
  (what the CLI does at the cap was never measured). A row with a reported cost counts that cost. A Claude row with none (a killed or timed-out turn: cost
  NULL, or the 0 an earlier build wrote with no tokens) counts max(the floor, its kept tokens priced at `EST_IN_PER_MTOK` 3.0, `EST_CACHE_READ_PER_MTOK` 0.30,
  `EST_CACHE_WRITE_PER_MTOK` 3.75, `EST_OUT_PER_MTOK` 15.0 dollars a million): the floor is `UNKNOWN_TURN_USD` (5 cents) for an error `killed: dropped` under
  `DROP_EARLY_MS` (10 s) and `KILLED_TURN_USD` (25 cents) for any other; a row with `claude = 0` counts nothing (fix pass 2026-11-21, Ruling 26). A killed
  turn's row keeps the tokens its stream showed (`KeptOpen`'s `usage` events, the newest per model call, `assistant._seen_usage`) with turns and API time
  NULL and the cost NULL, never 0: the estimate is for the budget only and is never shown as a cost; Usage shows + for it (`usage._add`'s `unknown_cost`).
- **The open Claude turn lives on the session row, and the MCP child reads it at EVERY write** (2026-11-21, `aloud_sessions.claude_seq` / `claude_presses` /
  `claude_front`, `session.assistant_guard`): nothing of a turn is held in that process or passed to it, so a press, a newer turn or a closed session stops
  its tools at once. The turn is closed on EVERY exit (`session.close_claude` in a `finally`, the watchdog, `Assistant.drop`), because an open one makes every
  later sentence busy. `turns.hand_off` never overwrites an open turn; the say route drops a turn a press has passed, or one no thread here runs any more
  (`Assistant.running`), with `Assistant.drop` and tries once more. `drop` touches the process and the running turn only when the running turn IS that seq
  (or none runs).
- **"Undo" after a Claude turn takes back what Claude staged there first** (fix pass 2026-11-21, Ruling 27, `turns._undo_claude`, `_claude_here`): rows of origin
  `assistant` of the item in front above the newest deciding row, after a Claude turn of this session on that item, are deleted in one guarded write as the
  owner's (origin `said`), said as `turns.SAID["took_back_claude"]`; nothing else is undone by that turn. Only while the tray's newest write is Claude's
  (one of those rows carries the tray's current revision; final round, M4): once anything was written to the tray after them, by anyone, "undo" is the old
  one. A second "undo" is the old one. It cannot put back a row of the owner's that Claude's replaced (the tray keeps no history).
- **Usage's two tables count the same rows** (fix pass 2026-11-21, `usage.COUNTS`): a new reader of `runs` for Usage uses the predicate; a session's Sentences
  are turns whose run is a Claude run (`not_run` the rest, "(N did not run)").
- **Overdue is a firm date that has passed; a soft one is slipped** (2026-11-22, `definitions.due_class`): Today, Timeline (S1: its
  Overdue, then "Soft dates passed"), the brief, the summary, the views, `reason`'s fact and `tasks_query` all ask `due_class`. A new
  place that says "overdue" calls it, never `due < today`, or the screen and the voice disagree on the word the owner asks most.
- **One owner's day: `definitions.today(cfg)`** (2026-11-22): `review_queue.today` forwards to it; never `date.today()` where the
  owner's day is meant (`tests/test_owners_day.py::test_no_machine_day_in_the_routes` reads the routes, the tools' `Context`, the CLI,
  the mirror and reminders). Left on the machine's day on purpose: the runner's per-day key (`runner.unavailable_today`, written and
  read on one clock), run-directory names, a created row's undo stamp in `batches.py` (no config in reach) and the `today or
  date.today()` fallbacks of callers that pass none. Where `owner.timezone` is the machine's zone a slip here is invisible.
- **A due's day is the owner's day of that instant: `definitions.due_day(due, cfg)`** (2026-11-22, S6, Ruling 4), and `due_at`,
  `due_local`, `due_sort` beside it; `days_to` and `due_class` take `cfg`, and a list's order comes from `definitions.orders(cfg)`
  (`ORDERS` is `orders(None)`, for tests of dates without an offset). Never `due[:10]`, `parse_date(due)` or `say_day(due)` on a task's
  due: `tests/test_due_day.py::test_no_reader_turns_a_due_into_a_day_by_itself` scans `factotum/` (but `dates.py`) and fails on such a
  line; its `ALLOWED` lines only check a due's shape, cut a recording's proposed due before it is stored, or word a value the owner or
  the planner wrote, which carries no offset. The page's due editor still shows the written date (Ruling 7).
- **Later is the stored value compared with today's date as text** (2026-11-22, `definitions.is_later`, Ruling 5): a date alone ends
  at the start of its day, a date with a time keeps the task aside all that day, exactly as the page always hid it. The screen's lists,
  the views, the brief, `summary.focus` and `tasks_query` ask `is_later` (through `offered` or directly); `summary.focus` read the
  first ten characters before and kept a timed Later of today urgent all day (Ruling 14). Since 2026-11-23 (stage 1, Ruling 7) Review
  asks it too, through `lifecycle.set_for_later` (`review_reasons`, `review_pass._settled`), and only for a value in the shape the
  product writes and the text compare orders (Ruling 8, `lifecycle._LATER_SHAPE`): `YYYY-MM-DD` alone, or followed by `T` or a space and
  a time, that `dates.parse_date` also reads. Any other form (a compact date `20261124`, a week date `2026-W48-1`, another separator, a
  lower-case `t`, words, a hand edit) stays offered on Review, the net that still shows a task Today hides, often for good; the cost is
  that Review offers such a task while every other surface hides it, and words it "Back from Later" once a date `parse_date` reads in it
  has come (`mcp_server._validate_changes` still accepts some of those forms: stage 2). Do not widen `set_for_later` to whatever
  `parse_date` reads, and do not make it follow `is_later` alone (2026-11-23): either hides such a task from every surface, Review
  included, for ever (`tests/test_review_later.py` pins the forms). A new Review reader that asks whether a task is set aside calls `set_for_later`. The parity worlds hold no timed Later of their
  day (`test_the_parity_world_holds_no_timed_later_of_its_day`), which keeps the golden file exact. Making a Later end at its time is a
  change of behaviour for a later stage, not a fix.
- **`views.overlay` is the twin of the page's `view()` and `overlayRel`: change both together** (2026-11-22,
  `tests/test_as_applied_parity.py`, which runs the frozen page in node beside it). Every view, `screen_lists` and `views.still` read the
  tray as applied through it (Ruling 8: "the second one" must never act on a task closed on the screen and not yet applied), so a new
  op the page lays over (a new tray key in `stageKey`) needs its branch in `overlay` too, or the lists and the voice disagree with
  the rows.
- **S2 is one switch, `definitions.URGENT_ORDER`** (2026-11-22): Today's Overdue, Due today and Due tomorrow, Timeline's Overdue, the
  `overdue` view and a `due` window's overdue part name the order `urgent`, read at call time (`definitions.group_order`, called by `views._grouped` for `GROUPS` and by `views._select`; `views.VIEWS` names no order, each view's is `_select`'s), so `"due"` puts them all back
  in date order at once and a monkeypatch in a test switches every one. Never sort one of them with `ORDERS["important"]` directly.
- **`screen_lists` orders by the stored score and Top rank; `views.run` re-scores as applied; do not make them agree** (2026-11-22,
  Ruling 16, `views._as_stored`, `tests/test_screen_lists.py`): on the screen a staged change moves a row only by its group or its date,
  never inside a group ordered by score or by Top then score (the urgent groups, the backlog), because a row that slid one answer after a
  tap put the next tap on another row. Membership, nesting, the pulls and the date orders follow the tray as applied; the order keys read
  the score and Top rank the row had before the overlay (scored as stored, then the overlay, then scored again). The voice's views order
  by the re-scored values, so while changes are staged the screen and the voice can order a group differently. This amends the plan's
  planner's call 2 for the screen only. The S2 parity tests read the Top rank as stored for the same reason.
- **Lists that cannot be built never take the page down** (2026-11-22, Ruling 18, `api._lists_or_none`, `views.LAID_OVER`,
  `definitions.top_rank`, `listsOk`, `tests/test_lists_robust.py`): `GET /api/tasks` answers without `lists` and `GET /api/lists` with
  `{"rev", "lists": null}` when `views.screen_lists` raises, each with one stderr line naming the route and the exception's TYPE (never
  its message: it may hold a task's text or a staged value); the page draws the plain "Open tasks" group and takes `lists: null` as a
  failed ask with no retry. `views.overlay` lays over only `batches.SETTABLE` fields and a staged `top_rank` only as an int (not a bool)
  or null, and every order reads a Top rank through `definitions.top_rank` (an int other than 0, else none): one tray row naming
  `mentions`, `id` or `rel`, or a rank written as text, made both routes answer 500 and the page boot to an error on every tab. A new
  field an order or a score reads as a number joins that guard.
- **Every reader outside Review reads a Top rank through `definitions.top_rank`** (2026-11-23, Ruling 2,
  `tests/test_top_rank.py::test_no_reader_reads_a_top_rank_by_itself`): an int other than 0, never a bool, else none, so a rank written
  by hand as text is unranked instead of failing the brief or a sort. The test's `ALLOWED` table names, per file, each file that still
  reads the column itself and why: Review's own (`lifecycle`, `review_queue`, `review_pass`, `review_decide`, which move to
  `top_rank` with the walk's kinds in stage 2), the writers and the readers of a staged entry. It allows a whole file, so a raw read
  added to an allowed file passes unseen. `ORDERS` is read only by tests (`test_nothing_but_tests_reads_definitions_ORDERS`).
- **The Top number said is the rail's: `definitions.top_places`** (2026-11-23, Rulings 2 and 6,
  `tests/test_top_rank.py::test_the_top_number_said_is_the_rails`): every open row `top_rank` reads as a rank, Later rows kept in their
  place and number, by `orders(cfg)["top"]` (rank, then due, then id). A Later row gets no `top` why (its caller passes `top_pos`
  None when `is_later`), since "third on your Top list" would recommend a task set aside. `views.run` numbers over the rows as applied;
  `tasks_query` over the open ranked rows as stored, reading no tray, so while a Pin is staged the two differ by that task. A new place
  that says a Top place calls `top_places`, never its own count.
- **`taxonomy.effort_minutes` and `heard_as` are file-only, in the three YAML files** (2026-11-22, `definitions.effort_minutes`,
  `heard_as`, `tests/test_definitions.py::test_effort_minutes_and_heard_as_in_the_three_files`): no Settings key, no `DEFAULTS` entry;
  the code's `EFFORT_MINUTES` and the example, the starter and the fixture carry the same values. A size whose minutes are null never
  fits; a task with no size is counted (`unsized`), never offered for a minutes ask.
- **`tasks_query` reads every matching open task before it scores and cuts** (2026-11-22, `mcp_server.tasks_query`,
  `tests/test_tasks_query_views.py`): the open rows are never limited in SQL, only the closed ones (`CLOSED_READ`, 400 newest), so the
  first rows are the most important of all; `total` counts every match of the whole query (closed matches beyond those read included)
  and `cut` only rows dropped to fit `TOOL_BUDGET`. Putting a `LIMIT` back on the open read would rank only the newest again, silently.
- **A view's words rely on no colon, semicolon, dash or quotation mark, and stay at most sixty words** (2026-11-22, `spoken.view_words`,
  Rulings 10, 13, 15): a listener hears only commas and full stops, so a head ends in a full stop and names are a sentence of their own,
  names with a day are joined by full stops (`_join`), and those marks inside a name or searched words are said as a comma (`_pauses`;
  Review's card, `short` and `flat`, is unchanged). A new `v_…` sentence goes in `spoken.TEMPLATES`, where
  `tests/test_spoken_views.py::test_every_view_word_passes_the_spoken_checks` and the forbidden-words test read it; a pick over
  `MAX_LIST_SAY` sheds its set-aside clauses, then its why, never its "I took that as" lead, its span or its count.
- **Nothing a MODEL supplied is said in the server's voice** (2026-11-23, Ruling 22 and the security review of Task 9's fix): never a tool
  argument. A view's search words are said only as the OWNER's own run of words from this turn's utterance (`assistant.owners_span`: the
  model's `q` must be at most 80 characters, equal to its own normalised form, and found as a run in his words; what is said is his run,
  never anything derived from `q`), else the bare search sentence; the list walk's stored view (`walks.view_json`) holds only that span or
  no search words (`assistant._with_q`, inside `assistant_view`'s write; the search itself ran with the model's words), so "read them
  again" and "more" cannot say a model's string. A choice question's names are read from the database by `assist.choice` /
  `ask_choice` from refs; a caller's `name` is refused. A new sentence built from a tool's input reads its words from the database, the
  config or the owner's utterance. Tests: `tests/test_assist_assistant.py::test_every_said_search_word_is_the_owners_or_the_templates`,
  `::test_a_hostile_q_is_never_stored_with_the_list_so_read_them_again_cannot_say_it`,
  `tests/test_mcp_assist.py::test_a_view_stores_no_search_word_the_owner_did_not_say`. A staged value is the next bullet's.
- **Every write route is in `PRESS_ROUTES` or `NOT_PRESS`, and a press route whose helper commits counts its press FIRST** (2026-11-23,
  Ruling 2, Planner's call 17; `api._press_first`): `tests/test_press_routes.py::test_every_write_route_is_classified` walks `app.routes`, so
  a new POST, PUT or DELETE route needs its entry (in `NOT_PRESS` with the sentence why). A route whose write is inside a helper that commits
  itself (`by_hand.add`, `chat.create_from_proposal`, `batches.apply` / `undo`, a Mailbird call) counts its press in a short write of its
  own under `commit_lock` before calling it: counted after, a turn in flight could write after the tap. With no live session it is one
  indexed read and never a BEGIN, and it never fails the route
  (`tests/test_press_routes.py::test_a_helper_that_commits_sees_the_press_already_counted`). `POST /api/tray/ops` counts a press only when
  its write changed the tray (2026-11-24, the whole-stage fix pass): the page resends its unsent ops after a lost answer (at load, its
  retry, `online`), and an identical replay must not drop a turn in flight or clear a standing question
  (`tests/test_press_routes.py::test_a_tray_op_that_changed_nothing_counts_no_press`). Known and left: `/api/add` and
  `/api/chat/create` count a press on a 400, a proposal's Apply on a 409; `/r/{token}` Done / Snooze counts none.
- **Stage 2A's migration is ADDITIVE** (2026-11-23, Planner's call 6; `db.MIGRATIONS`, `SCHEMA`): the session's sixteen columns,
  `walks.own_json`, `chat_messages.about` and two tables, every column nullable or with a default; `user_version` stays 3, no backup, and
  the build before (bb3ab54) runs beside them, so the deployed code may meet them early (a `python -m factotum mcp` started before the
  restart adds them) and a rollback is the previous commit and a restart (`tests/test_assist_schema.py`). `aloud_turns` gains no column
  (Planner's call 7: `tests/test_aloud_session.py::test_the_new_columns_and_the_turns_table_on_a_fresh_database` pins its columns). A later
  change that only adds goes the same way; one that changes data is a `VERSIONED` step with its backup.
- **A task's tags are written only by the `tag` op, with `tag_keys` from a caller that has the lists** (2026-11-27, task stats 1b;
  `batches._tag_op`, `tags.keys`, `tray.apply`): `batches` takes no config and imports nothing of `tags.py`, so only `tray.apply` passes
  `tag_keys=tags.keys(cfg, conn)` (and only when a row is a `tag` op, which keeps Review's statement counts); without it the op is skipped whole
  (`NO_TAG_KEYS`), so `/api/batches/apply`, the connector, Chat and the planner can write none. The op writes no `tasks` column (`edited_at`
  included), queues no ripple and is no "changed since" (`batches.NOT_CHANGES`, held equal to `aloud/assist.py`'s SQL by a test); a list whose every
  given key was refused is left as it is (an explicitly empty list is written); undo is list by list and skips a list changed since or named by a
  later live batch. **A batch that is not the owner's skips a list whose newest live `tags` change is his** (2026-11-27, the whole-stage review's F1;
  `batches._owner_lists`, `TAG_YOURS`): re-read inside `apply`'s own write transaction (one SELECT per op over `changes`, which has no index: 0.26 ms
  at 20,000 changes), so a run's read at its start is not enough and a run in flight can never overwrite a pick he applied meanwhile. Test:
  `tests/test_tags_op.py::test_a_run_in_flight_leaves_a_list_he_picked_meanwhile`. Tests: `tests/test_tags_op.py::test_without_tag_keys_the_op_is_skipped_whole`, `::test_unknown_keys_are_skipped_and_the_rest_stands`,
  `::test_a_list_whose_every_key_is_refused_is_left_as_it_is`, `::test_undo_list_by_list_and_skip_what_changed_since`,
  `::test_neither_reader_calls_it_changed_since`, `::test_no_outside_path_can_send_a_tag`,
  `tests/test_tags_review_guards.py::test_only_batches_writes_task_tags`.
- **`claude.tagging.enabled` is on when absent, the fifth ON_WHEN_NEW key** (2026-11-27, the owner's decision D5; `config.DEFAULTS`
  True, `ON_WHEN_NEW`, never `PAID_SWITCHES`; `effective` prints `true default`, `--as-before` `false default`; the example and the starter say
  `enabled: true`, the fixture `false`): unlike ripples and filing it runs after a recording, a sweep or an add, so it is bounded without him by the
  stamp, the horizon, the hourly cap, the day's failure breaker and the day's ceiling (inputs.md). A new scheduled paid run that is on when new needs
  the owner's decision, a named bound on its daily spend and a line in SETUP §18. Test: `tests/test_tags_lists.py::test_the_switch_is_on_when_its_key_is_missing`,
  `tests/test_stage3.py::test_effective_as_before_differs_only_in_ripples_and_filing_for_a_config_naming_the_older_switches` (five keys).
- **`__main__._not_migrated` names the first TWENTY-FOUR missing items** (2026-11-27, task stats 1b, `missing[:24]`; see ops.md); the four tags tables
  are additive, `user_version` stays 3 (`tests/test_stats_schema.py::test_not_migrated_names_nineteen`, its name kept, and the table-set pins of `tests/test_holding_cards.py`).
- **`claude.highlights.enabled` is on when absent, the sixth ON_WHEN_NEW key** (2026-11-27, task stats 2, the design and the lead's ruling 2;
  `config.DEFAULTS` True, `ON_WHEN_NEW`, never `PAID_SWITCHES`; the example and the starter say `enabled: true`, the test fixture `false`): a highlight
  is drafted only for a project he shows by name, after he closes a multi-step task there or on his tap, so the switch is inert until he names a
  project `detail` for either audience (`public` or `resume`). Its bound is code, not a file key: at most $0.60 a day for the queue and the taps together,
  the command `highlight` outside that gate (inputs.md); the page's switch sentence takes its cents and day figure from the server (`highlights.run_cents`, `day_bound`). One tick (Settings → Stats) or one line
  (`claude: { highlights: { enabled: false } }`) turns it off. Tests: `tests/test_highlights_surfaces.py::test_the_switch_is_on_when_its_key_is_missing`,
  `tests/test_stage3.py::test_effective_as_before_differs_only_in_ripples_and_filing_for_a_config_naming_the_older_switches` (six keys).
- **`__main__._not_migrated` names the first TWENTY-SIX missing items** (2026-11-27, task stats 2, `missing[:26]`): `highlights` (with `idx_highlights_task`)
  and `stats_publishes` are additive tables made by `db.SCHEMA`, `user_version` stays 3, no backup. The table-set pins of `tests/test_holding_cards.py`
  (`PUBLIC_TABLES`), `test_assist_schema.py` and `test_handoff_schema.py` gained the two on purpose.
- **The two Settings keys of Publish are not switches that spend or leave** (2026-11-27; `config.SETTINGS_KEYS` / `DEFAULTS` `stats.publish.remind` True and
  `stats.publish.stale_days` 30, `MINIMA["stats.publish.stale_days"] = 7`; neither is in `PAID_SWITCHES` or `ON_WHEN_NEW`): the page needs
  `num('stats.publish.stale_days', 7, 365)` in Settings, or `tests/test_review_fixes_c.py::test_the_minimum_settings_holds_is_the_one_the_page_states` fails.
  The folder, repo, label, title, intro and the other `stats.public.*` keys are file-only, never a Settings key.
- **The `highlight` run kind** (2026-11-27; `runner` 0.10 / 120 s / sonnet, `usage.FEATURES["highlight"] = "Highlights"`, the example's `models`,
  `budgets_usd` and `timeouts_s` gain `highlight`): see inputs.md. The runner's pin base in `tests/test_handoff_surfaces.py` moved on purpose to the commit that added
  the run kind's three table lines (the lead's note beside it).
- **`stats_resume` is the second shared read tool of the stats family, and the connector's and the skill's `tools/list` pin moved for exactly that name**
  (2026-11-27, task stats 3, §19; `mcp_server.TOOLS`, `stats_resume_tool`, `RESUME_DESC`, `resume_answer`; `chat.FRIENDLY["stats_resume"]` puts it in `allowed_tools()`):
  `tests/test_assist_schema.py::test_the_connectors_and_the_skills_tools_list_is_bb3ab54s_byte_for_byte` now allows the names `["tasks_stats", "stats_resume"]` and
  nothing else (both cut out by `_without_tool` before the byte compare; never loosened further), and
  `tests/test_stage4_agent.py::test_the_planner_skill_names_the_new_tools_and_phrases` pins `skill-version: 2026-11-27` and the name. It is not in `ASSISTANT_TOOLS`
  (31) or `STATS_TOOLS`, and `_offered` refuses it to an aloud session. Its result is the Markdown text only (`from` / `to` the span it covers), always whole JSON under `TOOL_BUDGET` (whole units left out behind `cut`, else one "too long" sentence with `cut` -1:
  `stats_resume._fit`); a refusal through it, or any unexpected error inside the export, is one fixed sentence (stats.md "Stage 3"). Tests: `tests/test_resume_surfaces.py::test_the_tool_always_answers_whole_json_under_its_budget`, `::test_an_unexpected_error_says_the_one_sentence`. Why and what it reads: stats.md "Stage 3". Tests: `tests/test_resume_surfaces.py::test_the_tool_is_listed_where_the_design_says`, `::test_the_tool_writes_nothing`.
- **`GET /api/stats/resume` is a read route** (2026-11-27, task stats 3; `api.stats_resume_read`): on `_read_conn()` with `eff_cfg()`, never the shared connection or
  `commit_lock`, so no `PRESS_ROUTES` / `NOT_PRESS` entry; no table, column or Settings key was added (`user_version` 3, `_not_migrated` still 26). Test:
  `tests/test_resume_surfaces.py::test_the_route_answers_400_and_409_and_never_401`.
- **`task_plans` is written only by the `plan` op, and `planned` is never a change to the task** (2026-11-28, the planned day, stage 1; `batches._plan_op`, `_plan_write`, `_undo_plan`):
  `_plan_write` (the op and a merge's carry) and `_undo_plan` are the only writers of the table, the op writes no `tasks` column (`edited_at` included), queues no ripple (`ripple._what` gives
  `planned` no tag) and no mirror push, and `planned` is in `batches.NOT_CHANGES` with its SQL twin in `aloud/assist.py::changed_since`, which a test holds equal. C5 (today to 366 days ahead) is
  checked in the op, the one place every caller passes; the page, the add line, the command and the connectors' validator check first only to say it sooner, in the same sentences; undo and a
  merge's carry restore or move what was and skip C5. A new write of the table, or a new reader of "changed since", names itself in these tests. Tests:
  `tests/test_plans_op.py::test_only_batches_writes_task_plans`, `::test_neither_reader_calls_it_changed_since` (and `tests/test_tags_op.py::test_neither_reader_calls_it_changed_since`, whose list gained `planned`),
  `::test_the_op_writes_the_row_and_one_change_and_no_task_column`, `::test_the_day_is_checked_in_the_op`.
- **`planned` is attached only through `plans.open_rows` and `plans.attach`, only for an open task, and never in `relations.annotate`** (2026-11-28; `factotum/plans.py`): a row without a live plan carries
  no `planned` key, so a database with no plans answers every reader key for key and in order as before. The readers (C17) are `/api/tasks`, `/api/lists`, `/api/tasks/{id}`, Review's items, the review tools,
  `task_get`, `tasks_query`, `tasks_search`, Chat's attached tasks (`chat.attached_rows`, fix pass), the brief, the nightly expire and snapshot; they call `plans.<name>(...)` as a module attribute, never `from .plans import`, so one monkeypatch reaches every call
  (`::test_the_readers_call_plans_as_a_module_attribute`). The planner run, the Today summary and the Notion mirror read no plan. A row is live while its batch is not undone; a closed task's row is a record and
  is not read. Tests: `tests/test_planned_today.py::test_with_no_plans_every_reader_answers_as_before`, `::test_a_planned_task_gains_exactly_one_key_everywhere`,
  `::test_a_closed_task_is_not_read_as_planned_and_a_reopen_brings_it_back`, `tests/test_plans_op.py::test_open_rows_is_the_old_read_with_the_key_only_where_a_plan_lives`,
  `tests/test_planned_connectors.py::test_chats_attached_tasks_carry_an_open_tasks_plan_and_are_as_before_without_one`.
- **`__main__._not_migrated` names the first TWENTY-SEVEN missing items** (2026-11-28; `task_plans` is the new one: no column, `user_version` stays 3, no backup): the exact table-set pins of
  `tests/test_holding_cards.py`, `tests/test_assist_schema.py` and `tests/test_handoff_schema.py` gained the table on purpose; `tests/test_stats_schema.py::test_not_migrated_names_nineteen` did not move (it
  drops only stats 1a's eight tables) and `::test_nothing_was_added_to_tasks` is unedited. Tests: `tests/test_holding_cards.py::test_the_cards_table_is_additive`,
  `tests/test_assist_schema.py::test_a_database_made_by_bb3ab54_gains_the_columns_and_keeps_its_rows`.
- **The connectors' `tools/list` pin compares the whole `stage_changes` and `apply_changes` entry** (2026-11-28; `mcp_server.PLAN_HELP`, `STAGE_OPS`): with the description (the one `PLAN_HELP` insertion) and the `op`
  enum (`plan` added) put back, each new entry must equal the old one as a whole and sit at the same place among the names both lists hold, so a third difference cannot pass. The skill's version moved to
  2026-11-28 (SETUP says the zips are uploaded again). Tests: `tests/test_assist_schema.py::test_the_connectors_and_the_skills_tools_list_is_bb3ab54s_byte_for_byte`,
  `tests/test_planned_connectors.py::test_the_validator_takes_a_plan_and_refuses_what_the_op_would`, `::test_one_apply_changes_call_creates_a_task_and_plans_it_by_its_ref`.
- **`GET /api/calendar` is a read route on `_read_conn()`** (2026-11-28, the Calendar tab, stage 2; `api.py`, `calendar_view.read`, `span`, `WORDS`): one read transaction (BEGIN, rollback in a `finally`, only when the
  connection has none open), never `commit_lock`, never Google, no press entry (a GET), and a bad span or `detail` is a 400 with `calendar_view.WORDS`' sentence (never a 401, 403 or redirect). The statement count is
  independent of the span (about 50 for `days`, 29 for `counts`: do not add a per-day or per-task query). Every task's detail carries `staged_fields` (which of `STAGED_FIELDS` the tray lays over, read from the same rows
  `views.overlay` lays from), so the page marks a staged name, project, size, date or flag without a second rule. A task's name, a why-now, a link's name, a reminder's label and an event's title ride only as data in
  fields, never inside a sentence of the module's. Tests: `tests/test_calendar_route.py::test_a_read_writes_nothing`, `::test_the_span_and_the_detail_are_checked`, `::test_the_layout_reads_only`,
  `::test_a_staged_edit_of_a_chips_field_is_marked`, `::test_counts_agree_with_the_days`, `::test_the_words_pass_the_forbidden_list`.
- **The calendar's finished and created come from `stats.facts`** (2026-11-28; `calendar_view.read`): one `stats.read` per answer, the same reading the Stats panels make, so a day's finished figure agrees with the Stats
  flow panel's by construction; a dropped, faded or lapsed task is not drawn as finished (its `finished_day` is null), a closed task's due date is not drawn (C16), and a create taken back by Undo is left out of Created.
  Tests: `tests/test_calendar_route.py::test_finished_agrees_with_stats` (every day of the Stats world compared with Stats' own one-day answer), `::test_due_is_drawn_for_open_tasks_only`,
  `::test_days_around_midnight_and_the_zone_offset`.
- **`__main__._not_migrated` names the first TWENTY-EIGHT missing items** (2026-11-28; `calendar_events` is the new one: one additive table and one index, no column, `user_version` stays 3, no backup): the exact
  table-set pins of `tests/test_holding_cards.py`, `tests/test_assist_schema.py` and `tests/test_handoff_schema.py` gained the table on purpose. Tests: `tests/test_calendar_events.py::test_a_fresh_database_has_the_table_and_index`,
  `tests/test_holding_cards.py::test_the_cards_table_is_additive`.
- **`assistant.edit_named` is a file-only key, on when absent; five additive columns, `aloud_turns.screen_json`, `claude_mode`, `named_json`, `fed_strangers` and `assistant_read.strangers`** (2026-11-29, the calendar's Edit menu and Talk; `mcp_server.edit_named_on`, `db.MIGRATIONS["aloud_turns"]`,
  `__main__._not_migrated`): the key is `true` in the three YAML files (`config/factotum.example.yaml`, `config/factotum.starter.yaml`, `tests/fixtures/factotum.fixture.yaml`), read by `C.get(cfg, "assistant.edit_named", True) is True`
  (only the boolean true is on: `false`, a string, a number or null is off), with its literal default where it is read, as `gcal.KEEP_BACK` does for `sources.calendar.keep_days_back`; there is no registry of file-only keys in
  `config.py`, it is not in `SETTINGS_KEYS`, `DEFAULTS` or `ON_WHEN_NEW`, and a process started with it off is not offered the `assistant_edit` tool; `python -m factotum effective` lists only the time zone and the Settings keys, so a file-only key is not shown there (nor is `sources.calendar.keep_days_back`). The columns are TEXT, in `MIGRATIONS` only (no `SCHEMA` entry,
  no version bump, no backup; `user_version` stays 3): `screen_json` (the calendar's screen a sentence to Claude was said from), `claude_mode` (the session's mode when the turn was handed to Claude, written by `assist.hand_off` only; a Review turn's stays
  NULL) `named_json` (the record of the turn's `assistant_edit` call), `fed_strangers` (1 when the turn's message to Claude carried `data`) and, on `assistant_read`, `strangers` (1 when a task or view read's result held a stranger's text),
  the last two read by `assistant_edit`'s others'-words gate (`assistant.md`); `_not_migrated` now names up to THIRTY-TWO missing things (twenty-eight before) for an old file, and the exact column-list pins of `tests/test_assist_schema.py`, `tests/test_aloud_session.py` and
  `tests/test_holding_cards.py` gained all three on purpose. The turn's are on the turn's row and not on `aloud_sessions` for the reason in `voice.md`. Tests: `tests/test_assistant_edit.py::test_the_switch_is_file_only_and_on_when_absent`,
  `tests/test_screen_voice.py::test_the_screen_is_on_the_turns_row_only_for_a_sentence_to_claude_and_cleared_without_one`, `tests/test_holding_cards.py` (the additive-column pin).
- **`batches.apply(before_commit=)` writes beside a batch in the batch's own transaction** (2026-12-11; `batches.apply`, its only caller `cards.accept`):
  optional; it is called as `before_commit(cursor, batch_id or None, created, skipped)` after the batch row is finished and before apply's commit, so what
  it writes commits with the batch, and an exception it raises rolls the whole batch back and is raised. Every other caller passes nothing and commits as
  before (`tests/test_card_accept_crash.py::test_other_callers_of_apply_commit_as_before`). A second write that must stand or fall with a batch goes
  here, never in a commit of its own after it (that was the accept's crash window: `assistant.md`).
- **A Claude run is marked before its process starts, so a run the service's end cut short still leaves one `runs` row** (2026-12-11; `factotum/claude/marks.py`,
  the additive table `runs_open`: id, kind, started_at, budget_usd, model, session, pid, boot_id, proc_start): `marks.opened(kind, budget, model, session)`
  writes the mark on its own connection (`BUSY_S` 5 s, committed at once) before the child starts; a mark that cannot be written never stops the run (one
  line on stderr). `runner.run`, `reader.run` and each kept-open voice turn are marked; `marks.attach` puts the mark on `Usage.mark` (`compare=False`)
  and `db.log_run` deletes it in the same transaction as the run's row; a run where no process ran drops it (`marks.drop`). Only `serve` marks
  (`marks.mark_into(C.db_path())`); every other command, the hand-run ones included, marks nothing. At `serve`'s start, before the app and the
  scheduler, `marks.settle` turns each mark whose process is gone (its pid, the boot id and the process's start time in `/proc/<pid>/stat`, so a
  pid used again is not taken for it) into ONE failed `runs` row and deletes it, under one `BEGIN IMMEDIATE`; a living process's mark is left. The
  restart row: not ok, `claude` 1, cost 0, tokens NULL, summary "ended by a restart", error "restart: the service was ended while this {kind} run
  was in flight (it started {at}); what it cost is not known (it was allowed {budget})" (`marks.WORDS`, `PREFIX` "restart"); the service's stderr
  at start says "factotum: N Claude run(s) ended by the last restart recorded as failed". The money bounds count such a row at the run's budget
  (tagging's `_row_cost` by the `restart` prefix; highlights' day, `outside.counted_usd` and `assistant.counted_usd` already count a costless failed
  row so); it is NOT one of the day's failures for tagging or highlights (`tagging._rested`, `highlights._day` leave the `restart` prefix out of
  the count that rests them until tomorrow: nothing failed; the whole-round review's F1,
  `tests/test_run_marks.py::test_runs_a_restart_cut_are_no_failures_in_the_days_limits`); Usage shows it as an unknown cost; an hourly cap counts
  it as one run. A new caller that runs Claude logs its usage through
  `db.log_run` with the runner's `usage`, or its mark becomes a false restart row at the next start. Tests: `tests/test_run_marks.py`
  (`::test_a_dead_processs_mark_becomes_one_failed_row_counted_by_the_day_bounds`, `::test_a_run_whose_row_never_committed_is_counted_once`,
  `::test_a_pid_used_again_or_another_boot_is_not_the_marks_process`, `::test_serve_settles_the_dead_marks_then_marks_its_own_runs`); the
  read-only commands refuse a file without `runs_open` until a start has migrated it (`ops.md`, `_not_migrated`).
- **The ntfy keys are gone, and what an older install left is ignored quietly** (2026-12-11, ntfy removed; `config.SETTINGS_KEYS`, `DEFAULTS`, `CHOICES`):
  `notify.provider`, `notify.ntfy.enabled` and `notify.ntfy.topic` are no Settings keys; the file-only `notify.ntfy.server` and
  `notify.ntfy.tap_opens_app` are gone from the three YAML files and `NTFY_TOKEN` from `.env.example`. A `notify.ntfy:` block or a `notify.provider:`
  line in a person's YAML, stored Settings rows for the three keys and `NTFY_TOKEN` in `.env` are never read: `GET /api/settings` and
  `effective` do not list them, and a stored provider of `ntfy` or `both` never switches notifications off. `notify.ntfy.topic` stays in
  `config.MASKED`, so `effective notify.ntfy.topic` never prints a topic an old file still holds. Tests: `tests/test_no_ntfy.py`
  (`::test_the_keys_are_gone_from_every_table_and_file`, `::test_the_settings_routes_ignore_the_leftovers`,
  `::test_effective_ignores_the_leftovers_and_never_prints_a_left_topic`).
