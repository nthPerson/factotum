# Conventions: Tests, deploys and running things

Moved whole from `CLAUDE.md` on 2026-11-26 (nothing reworded). Read this file before touching this area; each bullet names the
code and, where one exists, the test that pins it. The always-loaded rules are in `CLAUDE.md`; the other areas are beside this file.

- **Never pipe the dev or service start script's output through `tail` / `head` when it leaves a server
  running** (2026-11-11): the pipe never closes and the command hangs. (`GET /api/review` used to stamp and commit, so
  two loads at once answered 500; since 2026-11-20 it reads only, and the writes are the pass's begin, under `commit_lock`.)
  And `nohup` with `&` after a `cd … &&` records the subshell's PID, not the server's: start it on its own line, or the
  next "restart" fails to bind and you keep testing the old server (2026-11-20).
- **The test suite never reads `.env`** (2026-11-10, `tests/conftest.py::_no_real_env`): a new secret is
  named in `.env.example`, and a test that needs one sets it with `monkeypatch.setenv`.
- **`.env.example`'s `NAME=` lines are the list `_no_real_env` clears** (2026-11-10): `FACTOTUM_CONFIG` and
  `FACTOTUM_DB` stay there as `NAME=` lines for that reason, even though both have defaults.
- **The tests read `tests/fixtures/factotum.fixture.yaml`, never the example** (2026-11-10): the example
  holds placeholders (`you@example.com`, `YOUR_DATABASE_ID`); a test that asserts on projects or
  accounts uses `conftest.FIXTURE`.
- **Every subcommand but `effective`, `links-check`, `aloud-report`, `view`, `stats`, `assistant`, `lookup-check` and `handoff-check` runs `init_db`, so migrates** (review 2026-11-11; `view` 2026-11-22; `stats` 2026-11-26, task stats 1s, through `_open_reading` and `_not_migrated` as `view`, `tests/test_stats_surfaces.py::test_the_command_reads_only_and_never_migrates`; `assistant` 2026-11-23, which opens the file read and write but never runs `init_db` and refuses a file this code has not migrated, `__main__._not_migrated`; `lookup-check` 2026-11-24, which opens no database; `handoff-check` 2026-11-24 (stage 5), which opened no database then and since hand-off approval, 2026-11-25, reads the folders through a `mode=ro` connection and still never migrates, `tests/test_handoff_send.py::test_handoff_check_prints_one_line_each`; `source-check` 2026-11-24 DOES migrate, as `mail-check` does): never run one from a new checkout against the live database while the old service is up (SETUP §18).
- **The reading voice object is built once per service start** (2026-11-21) from the file-only `speech.*` keys (`home`, `python`, `models`, `device`,
  `cpu_threads`, `idle_s`): changing one needs a restart. `speech.voice` (which voice) is a Settings key, read at every speak.
- **A service start ends the live aloud session** (2026-11-21, `session.end_live(conn, "restart")` in `create_app`): so does a second `serve` on the same
  database. The speech worker under the service is not a Claude run: a restart with one running loses nothing but the session.
- **The suite never finds the real speech install** (2026-11-21, `tests/conftest.py::_no_real_speech` points `speech.HOME` at a temp folder): a test that
  needs the ear uses the `silent` engine's scripted ear (`b"SCRIPT:"` + JSON in the PCM), so no GPU, model or network is needed.
- **The suite cannot start a real `claude`, and a paid check runs only where a plan names it** (2026-11-21, `conftest._no_real_claude`, `tests/fake_claude.py`,
  `tests/aloud_fakes.py`): a paid check runs on a database copy under a stated ceiling, through the code under test.

- **A line the command grammar does not read goes to Chat, so a browser script on a dev server can start a paid run** (2026-11-22): one
  did, on a database copy ($0.086 at API prices, a `chat-turn` on sonnet) when it typed `push 488 2026-12-02`. A dev server started for a
  check runs with `PATH=/usr/bin:/bin` as its WHOLE `PATH` (it replaces the variable; prepended, `~/.local/bin/claude` stays
  reachable) so no `claude` program can be found, and a script types only lines it has checked with
  `factotum.commands.parse` first, never into the Chat box or a conversation box.

- **`PATH` alone does not keep a dev server from starting Claude: start it with `--no-claude`** (2026-11-27, task stats 1v; `__main__.py`
  `serve --no-claude`, `tests/test_stats_voice_model.py` or the test the fix pass names). The config may name `claude.binary` by its full
  path (the service needs that under systemd's `PATH`), and `runner.py` then starts it whatever `PATH` holds: on a rehearsal copy a typed
  voice turn the old build's matcher did not take went to the model and ran ($0.0939 at API prices, an `aloud-turn`). `--no-claude` sets
  that process's `claude.binary` to a path that cannot exist, so every Claude start fails as "binary not found". A server for a check is
  started with it AND the short `PATH`; a script types into a voice session only words it knows the matcher takes; after a look, one
  glance at the copy's newest `runs` rows says whether anything was paid for.

- **A test that counts stderr lines sets `FACTOTUM_CONFIG`** (2026-11-24, Ruling 10 of 2B;
  `tests/test_aloud_report.py::test_the_command_on_a_missing_database_exits_2`): in a checkout without `config/factotum.yaml` (every
  worktree and clone) the first config load of a PROCESS prints the starter's line, once per process, so such a test passed or failed
  by which test ran before it on its xdist worker, and passed in the main checkout only by reading the owner's file. Point it at
  `conftest.FIXTURE`.
- **Whether a whole-suite run is on is ONE look, never a wait loop** (2026-11-24): `ps -eo pid,args | grep -E "[p]ython3? .*/pytest .* -n 8"`,
  read by eye. A `while … grep pytest …; do sleep …; done` whose own command line names pytest (it runs the suite after the wait)
  finds itself every time and never ends.
- **`__main__._not_migrated` names the first THIRTY-FIVE missing items** (2026-12-11, `missing[:35]`: the table `runs_open` and the two columns
  `aloud_turns.target_json` and `aloud_turns.clear_of_app` are new, and with thirty-two the message for an old file lost the last of them; the
  numbers between were twenty-six, twenty-seven, twenty-eight and thirty-two, each in its bullet in core.md). The exact message is pinned by
  `tests/test_holding_cards.py::test_the_read_only_commands_name_cards_on_a_file_from_before_stage_3` and the table sets of `test_handoff_schema.py`,
  `test_assist_schema.py` and `test_holding_cards.py` gained `runs_open` on purpose; `tests/test_run_marks.py::test_an_older_database_gains_the_table_and_read_only_commands_name_it`.
  Before that, TWENTY-FOUR (task stats 1b, 2026-11-27, `missing[:24]`: a bb3ab54 file's first twenty-four are
  its nine tables, the eight stats tables, `assistant_stats`, the four tags tables, then `chat_messages.about` and `aloud_sessions.mode`; before that
  TWENTY, task stats 1v, `missing[:20]`,
  `tests/test_stats_voice.py::test_not_migrated_names_the_new_table`: a bb3ab54 file's first twenty are its nine tables, the eight stats tables,
  `assistant_stats`, then `chat_messages.about` and `aloud_sessions.mode`; the exact table-set pins of `test_holding_cards.py`,
  `test_handoff_schema.py` and `test_assist_schema.py` gained the table on purpose); before that NINETEEN (2026-11-24, Ruling 1 of stage 3, `missing[:5]`; stage 4's call 21,
  `missing[:7]`; stage 5's call 16, `missing[:9]`, `tests/test_handoff_schema.py::test_not_migrated_names_nine_and_still_reaches_the_mode_column`
  (its name kept); hand-off approval, 2026-11-25, `missing[:11]`; task stats 1a, 2026-11-26, `missing[:19]`,
  `tests/test_stats_schema.py::test_not_migrated_names_nineteen`, a bb3ab54 file's first nineteen missing names are its nine tables, the eight new ones, then `chat_messages.about` and `aloud_sessions.mode`):
  `cards`, `lookups`, `egress`, `handoffs`, `handoff_tokens`, `passkeys`, `handoff_requests` and `assistant_read.runs_json` are now listed first, and with fewer the message for a file of before stage 2A lost
  `aloud_sessions.mode`, which the unedited `tests/test_assist_schema.py::test_the_read_only_commands_say_a_bb3ab54_file_is_older` pins
  (`tests/test_outside_schema.py::test_not_migrated_still_names_the_mode_column`). Change the number for a new table; stage 4 also
  widened the two stage-3 pins of the exact table set and its message in `tests/test_holding_cards.py` by the new tables (the lead
  accepted it as the same kind of edit as `test_assist_schema.py:294`), removing nothing.
- **Never put a comment inside a continued line** (2026-11-24; twice in stage 3): a `#` comment inserted in the middle of a
  backslash-continued `assert` or a parametrize list silently removed test cases with no failure
  (`tests/test_session_walks.py`'s registration test lost two assertions; `tests/test_mcp_assist.py::test_a_view_call_with_ids_changes_nothing`
  lost three of its 26 cases). A comment goes on a line of its own, above; after any edit near one, count what the test collects.
- **A wait never greps its own command line** (2026-11-25, as 2026-11-24's "ONE look"): a loop that waits for a server, a run or a
  suite by `ps … | grep` finds itself when its own text names what it looks for; look once, or use the tool's own notification.
- **Never name a helper script beside a driver like a standard module** (2026-11-26, the rehearsal): a `copy.py` next to the driver was
  imported by `factotum.config` (which does `import copy`) and re-made the rehearsal copy. A driver for a copy of the live data is a file
  with a distinctive name, run by its path.
- **The service runs from the main working copy and serves `factotum/web/` from disk** (2026-11-19): a commit to `main`
  changes the page the owner has open at its next reload, under the old Python still running. Feature work that touches the
  page is built in a `.worktrees/` branch and merged at a deploy, never committed to `main` while the old Python is running.
- **A test that needs an API route's "today" fixes the owner's day with `reminders.local_now`; a fixed literal date fed to a route that reads the
  real clock is a date bomb** (2026-12-11): the three Review group-route tests failed from about 2026-12-09 because their tasks carry fixed
  2026-11-18 dates while the route read the real today. `tests/test_review_groups.py::owners_day(monkeypatch)` sets `reminders.local_now` to that
  day at 09:00, as `tests/screen_helpers.py` does; the helper `new()` was not changed, because the protected `tests/review_parity.py` and
  `tests/review_said.py` share it. Pinned by `tests/test_review_groups.py::test_the_group_route`,
  `::test_keep_all_through_the_decide_route_and_each_member_taken_back_alone` and
  `tests/test_aloud_session.py::test_the_group_route_presses`. Possible later date bombs of the same kind are listed in OPEN_POINTS.
- **No test marks Claude runs unless it asks to** (2026-12-11; `tests/conftest.py::_no_marks`, autouse): `claude/marks.py` keeps the database it
  marks in as one value for the whole process (`marks.mark_into`, set only by `serve`), so the fixture starts it unset in every test and puts it
  back after; a test of the marks sets it itself (`tests/test_run_marks.py`).


## Gotchas carried over from plaud-sync (dates are when they were learned)

- **A tool result over ~40 KB never reaches Claude** (2026-09-15); it spills to a file and the
  run burns minutes rebuilding it. That is why transcripts come through the `plaud` CLI as
  files and why nothing reads whole Notion views. Keep every tool result small by design.
- **MCP write tools in a project `ask` list stall headless runs** (2026-07-22). The run exits 0
  with a prose apology and nothing written. Keep Notion, Calendar and Mailbird write tools out
  of `ask`; headless allowlists are explicit per run kind (SPEC §8).
- **Headless `claude -p` cannot re-authenticate** (2026-09-15). A dead refresh token exits in
  ~50 ms with an empty stderr; the reason is only in the JSON envelope. Port plaud-sync's
  `check_auth()` pre-flight into the runner in phase 3, and always log envelope `result`.
- **`claude -p --bare` reports "Not logged in"** (2026-11-01): bare mode skips the OAuth login, so a
  headless run that passes it dies in 400 ms with exit 1. The runner never passes it; it isolates
  with `--strict-mcp-config` and a run directory instead.
- **The interim `--new-only` cron must be gone once the trigger writes tasks** (2026-11-01): plaud-sync
  still creates Notion task rows for every recording until it is stopped, and the cron would import
  them as twins of what sync-file just wrote. Removed at the phase 3 restart.
- **Restarting mid-run loses that recording** (2026-09-16). Before `systemctl restart factotum`,
  check for a Claude run in flight and wait for it: `systemctl status factotum --no-pager` (a `claude` child under the service) or `ps -eo pid,args | grep '[c]laude -p'` (nothing when idle; not `pgrep -af 'claude -p'`, which from a shell Claude Code started matches that shell's own line: 2026-11-23); the journal shows only the Plaud trigger's runs (2026-11-11).
  A `claude -p --input-format stream-json` child with `FACTOTUM_ALOUD=1` is Review aloud's, not a recording's (2026-11-21): a restart loses only that session's
  turn in flight, so it does not need waiting for.
- **A release with a migration is merged and restarted as one step** (2026-11-23, migration 3): `python -m factotum mcp` runs
  `init_db`, so it migrates, and it is started from the code on disk by every new Claude Code session on the machine, every Chat turn
  and every Review aloud sentence session. Between a merge into the main checkout and the restart, any one of them migrates the live
  database under the old service, whose Review routes then answer 500 until the restart (nothing lost). Stop first (SETUP §18), or
  merge and end the main PID on ONE guarded line, the merge pinned to the reviewed commit, never a branch name (SETUP §18 "The deploy,
  step by step", rehearsed 2026-11-23):
  `pid=$(systemctl show -p MainPID --value factotum); [ "${pid:-0}" -gt 1 ] && git -C <checkout> merge --ff-only <the reviewed commit> && kill "$pid"`
  (an empty or zero PID would make `kill` signal the caller's own process group). If the old PID outlives the kill (an open long poll),
  `kill -INT` it. The migration prints NOTHING, so success is never "a journal line": it is exactly one
  `data/backups/factotum-<UTC stamp>-before-v3.db` (when a pass existed), `PRAGMA user_version` 3, and the GET routes
  (`/api/review/count`, `/pass/now`, `/api/tray`, `/api/review/pass`) answering 200. A first start that fails exits before the port is
  bound with the database at version 2 (`SCHEMA`'s empty `walks` / `walk_items` beside the old tables: harmless), and systemd retries
  every 10 s, each retry writing another backup: put the checkout back on the previous commit at once. A stdio
  server started before the deploy keeps the old code, and its review tools fail ("no such table: review_passes") until its Claude Code
  session restarts. A rollback needs no restore: the old code starts and runs on the version-3 database (rehearsed: it makes empty pass
  tables and begins again at pass 1; Review's cursor and the tools' record of what was read out are lost, never a decision, the tray or
  a task), so it is the previous commit and a restart. Restore the `before-v3` backup only if the database itself is damaged, with the
  service stopped (`sudo systemctl stop factotum`), at the cost of every write after it.
- **In the Notion Tasks DB, `Calendar Event` and `last_edited_time` are automation artefacts**
  (2026-11-01): plaud-sync created an event for every dated task and its planner rewrote `Why now`
  and `Score` on every open row, so neither says anything about the user. The import classifier
  uses mentions, source and creation date instead (SPEC §12).
- **Notion SQL queries are metered; the REST API is not.** Nothing here uses the MCP query
  tool.
- **Mailbird's MCP is on the Windows host** at `https://127.0.0.1:52000/mcp`, self-signed TLS,
  bearer token in `.env`. From WSL it is reachable only with mirrored networking. TLS
  verification is off for that loopback URL only, never globally.
- **A `cp` of `data/factotum.db` is stale** (2026-11-01): the DB runs in WAL mode and the service
  holds the log open, so the main file can lag hours behind `factotum.db-wal`. Copy it with
  `sqlite3.Connection.backup` (or `VACUUM INTO`), never `cp`; a copy made the wrong way shows
  "No open tasks" and sends you chasing a UI bug.
- **`nvidia-smi` lists no compute processes under WSL2** (2026-11-21, measured in stage 5): a "GPU empty" check proves nothing here; check a speech worker, a `claude` child or a leftover by PID (`ps`, `/proc/<pid>`).
- **An iPhone whose Safari is set to deny the microphone refuses it without asking, in the Home Screen app
  too** (2026-11-26): Settings → Apps → Safari → Microphone on Deny made Talk say "The microphone was refused"
  with no prompt in a Safari tab and in the Home Screen app (installed from Safari or from Edge: both run on
  Safari's WebKit under Safari's settings), while Edge's own tab asked and worked. Set to Allow, both worked
  at once (confirmed by the first spoken turns from the phone in `aloud_turns`). The error is `NotAllowedError:
  The request is not allowed by the user agent or the platform …` about a second after the tap. An iPhone's
  Safari answers `permissions.query` with `prompt` WHATEVER that setting is, so `aloud.perm` is never `denied`
  there, `ALOUD_PERM.denied` is never drawn on an iPhone, and "prompt" in a log proves nothing (it sent this
  investigation after a WebKit fault for an hour). Not explained: after a restart of the phone one Talk opened
  the microphone before the refusals came back. First check on an iPhone: that setting; then the throwaway
  `/static/voice-test.html` (on mf-pc only, excluded from git, served from disk), which prints the exact error.
- **The suite can never start `claude` through `runner.run`** (2026-11-27, task stats 1b fix round; `tests/conftest.py::_no_real_runner`, autouse, the
  pattern of `_no_real_claude` and `_no_real_reader`): a call that leaves `exec_` the real `subprocess.run` or `popen_` the real `subprocess.Popen`
  gets a stand-in raising `FileNotFoundError`, so the run answers "claude binary not found". It was added because tagging is on when its key is
  absent, so a ticked scheduler in a test could have reached the real program; a test that passes its own `exec_` or `popen_`, or replaces
  `runner.run`, is untouched. A new scheduled run kind that is on when new needs the same guard to be true of it.
- **A paid check refuses the configured database and stops before its ceiling** (2026-11-27; `__main__._tag_sample`, `_tag_seed_check`,
  `tagging.sample_check`, `WORST_RUN_USD` 0.08, `TAG_CEILING_MAX` 1.00): `tag --sample` needs `--db PATH` and `--ceiling USD`, refuses the configured
  database (resolved, or the same file) and a missing file, and before each run stops when the spent figure plus `WORST_RUN_USD` would pass the
  ceiling, giving the run `min(its budget, ceiling less spent)`; `tag --seed-skills --dry-run --db COPY --ceiling` is the same for the seed; a planted
  task is a dict in memory and never written, also with `--keep`; **a task's name or a suggested name prints only behind `--names`** in the sample check,
  and the seed check prints a refused name as its code only. Both migrate the COPY (`init_db`), never the configured file. Tests:
  `tests/test_tagging_command.py::test_the_sample_check_refuses_the_configured_database_and_keeps_its_ceiling`,
  `tests/test_tag_offers.py` `test_the_seed_check_refuses_the_configured_database_and_keeps_its_ceiling`. The refusal ends "If FACTOTUM_DB names your
  copy, unset it and name the copy with --db." (the check refused when `FACTOTUM_DB` itself named the copy, as built).
- **A function defined twice under one name inside `api.create_app` silently replaces the first for every route** (2026-11-27, found by the whole
  suite's first run, not by any of the stage's own test files): Task 3 defined a second `_refused` for the tags routes, which replaced the API's own
  for every voice, card, lookup and walk route, so a refusal there raised `AttributeError` (a 500 instead of a 409) in eleven tests; renamed
  `_tag_refused` (`factotum/api.py`). Name a route helper by its feature, and run the whole suite once before a review, not only the stage's files.
  Test: the whole suite; the tags routes' refusals in `tests/test_tag_offers.py::test_a_tap_on_a_day_the_breaker_tripped_is_refused_and_stores_nothing`.
- **Task stats 2: nothing leaves the machine except through Publish or Download, and no builder, test or check writes a bundle anywhere but a test's
  `tmp_path`** (2026-11-27; `stats_publish.write_folder`, `zip_bytes`): the folder is opened ONCE with `O_DIRECTORY | O_NOFOLLOW` and written only through
  that descriptor (`_open_dir`, `_platform`); every target and every name to remove is checked with a no-follow `stat` before anything is written;
  files are written as `O_EXCL` temporaries renamed into place; only a file the previous manifest lists, with its recorded SHA-256, is removed; a FIRST
  Publish writes a marker manifest (it lists no file) first and the full manifest last, so a Publish stopped part way leaves a folder the next one repairs;
  the writer's own leftover temporaries (`.factotum-tmp-` and 16 hex) that are regular files are removed and one that is a link refuses all; folder
  reads (`stats_publish.folder_check`) never run under `commit_lock`; no `git`, no subprocess (the source is scanned). Tests: `tests/test_publish_folder.py`
  (adversarial), `::test_a_first_publish_stopped_after_the_marker_and_one_page_is_repaired`, `::test_only_its_own_files_are_deleted`,
  `tests/test_publish_routes.py::test_no_folder_read_runs_under_the_write_lock`.
- **The gate on `/stats/publish` and `/stats/preview/{sha}/{file}` is the page's own, and they are never added to the Access bypass for the MCP path**
  (2026-11-27, the lead's ruling 10; `api.index`, `api.stats_preview_file`): Factotum makes NO sign-in check of its own on any page; the gate is Cloudflare
  Access's application on the bare hostname (SETUP §14, §16). The preview files carry `Content-Security-Policy: sandbox; default-src 'none'`, `nosniff` and
  `no-store`, are not under `/api`, `/static` or `STAMPED`. Test: `tests/test_publish_routes.py::test_the_preview_route_headers_and_404`.
- **A check build for the page is `stats --bundle DIR` into an empty folder outside every git tree** (2026-11-27; `__main__._stats_bundle`): the bundle's
  files are marked (`"check": true`) and a manifest with that mark makes Publish refuse the folder. Never name the owner's site folder.
