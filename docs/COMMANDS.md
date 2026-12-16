# Commands (the full list)

Moved whole from `CLAUDE.md` on 2026-11-26. `CLAUDE.md` keeps the daily ones.

```bash
.venv/bin/pytest -q -p no:cacheprovider -rf -n 8   # the WHOLE suite, offline, in parallel (pytest-xdist): must stay green; keep its full output in a file.
                                                   # Measured 2026-11-23 on 4dd6841: about 22 minutes in one process, 4 min 45 s with -n 8, 3 min 22 s with -n 12,
                                                   # the same counts (4550 passed + 2 skipped). Never two whole runs at once on this machine (`ps -eo args | grep "[p]ytest"`).
                                                   # A test that fails only in parallel is run again ALONE, in one process, and both results are reported by name:
                                                   # a finding about the test (shared state, a fixed port, a timing wait), never re-run until green.
.venv/bin/pytest tests/test_walk_engine.py         # one file (or a few): a plain run, no -n; pyproject sets no addopts
.venv/bin/python -m factotum init-db
.venv/bin/python -m factotum import-notion --dry-run          # bucket report, writes nothing
.venv/bin/python -m factotum import-notion --apply            # the one-time migration
.venv/bin/python -m factotum import-notion --new-only --apply # interim: pull rows plaud-sync created since
.venv/bin/python -m factotum score | review | expire [--apply]
.venv/bin/python -m factotum tick                  # one scheduler tick now; `brief [--send]`, `calendar-check`, `google-auth`
.venv/bin/python -m factotum calendar-check --calendars       # each Google sign-in, the address it is, every calendar it reads or leaves out and why; then the next 7 days (migrates, as `calendar-check` does)
.venv/bin/python -m factotum google-auth --account NAME --manual   # consent for one of sources.calendar.more_accounts (read-only, its own token file); ends with the wide fetch when the calendar is on, so it writes calendar_events
.venv/bin/python -m factotum sync-file <plaud_id> --dry-run   # a real Claude run (~$0.15) that prints the JSON and writes nothing
.venv/bin/python -m factotum claude-check | plaud-check       # the headless login; the Plaud CLI and the trigger mailbox
.venv/bin/python -m factotum mail-check | canvas-check        # Mailbird's accounts vs the monitored ones; Canvas items vs rows
.venv/bin/python -m factotum sweep mail|canvas|calendar|slack # one sweep now
.venv/bin/python -m factotum mirror [--all|--dry-run|--task ID…]  # the Notion tasks mirror: rows edited since the last pass, every row, or named rows
.venv/bin/python -m factotum connectors [--arm|--revoke ID]   # the OAuth connectors behind /mcp (claude.ai, Claude Desktop)
.venv/bin/python -m factotum slack-check | discord-check      # tokens, workspaces / servers, what each can read
.venv/bin/python -m factotum planner --dry-run [--send]       # the morning planner (~$0.30): JSON only, or applied and mailed
.venv/bin/python -m factotum chat-check                       # the MCP server over a pipe, Mailbird, one haiku run through it
.venv/bin/python -m factotum chat "text" --attach 388         # one chat turn from the terminal (~$0.20), stored like a UI turn
.venv/bin/python -m factotum mcp                              # the stdio MCP server itself (the runner starts it; rarely by hand)
.venv/bin/python -m factotum serve --port 8751 --no-scheduler --no-claude   # a second instance for UI checks; never two schedulers on one DB.
                                                   # --no-claude (task stats 1v fix pass, 2026-11-27) sets the in-memory `claude.binary` to a path that
                                                   # does not exist before the app and the scheduler are built, so no Claude run (chat, the kept session of
                                                   # Review aloud and Talk, web lookups) can start from that server: they fail with "claude binary not found".
                                                   # It does not stop a hand-off (its wrapper starts Claude on the machine) or the `factotum mcp` children
                                                   # Claude itself starts. A server for a check is started with it (and `PATH=/usr/bin:/bin`).
.venv/bin/python -m factotum serve                 # http://127.0.0.1:8750
                                                   # Since 2026-12-11 every `serve` (a second instance too) first turns each mark in `runs_open` whose
                                                   # process is gone into one failed `runs` row, "ended by a restart" (claude/marks.py), says how many on
                                                   # stderr, and then marks its own Claude runs in its database; no other command marks. On a copy, a mark
                                                   # copied from a live run that has ended since becomes such a row in the copy only.
.venv/bin/python -m factotum ripple <task_id> [--dry-run]   # one ripple now from a task (a real run, ~$0.03 measured 2026-11-11); --dry-run writes nothing
.venv/bin/python -m factotum effective [KEY…] [--as-before]   # each switch's value and origin, read-only; diff the two before a deploy (SETUP §18)
.venv/bin/python -m factotum links-check                 # what the link detectors would suggest now; read-only, never migrates (an unmigrated DB: it says how to preview on a copy)
.venv/bin/python -m factotum sweep links                 # one detector pass now (free); "<n> suggested: …"; the scheduler's first tick after a start runs one by itself
.venv/bin/python -m factotum add "text" [--dry-run]       # a task by hand from one line, as New task (#project ~effort ! a date, after N, under N); --dry-run prints how it would be filed
.venv/bin/python -m factotum find "words or 412"          # any task, open or closed, by number or words
.venv/bin/python -m factotum search "words" [--fuzzy] [--status open done] [--project NAME] [--date-field due|created|closed|changed --from D --to D] [--only hard linked …]   # the Search tab's search; reads only
.venv/bin/python -m factotum view NAME [--window W] [--project P] [--person P] [--minutes N] [--q WORDS] [--say | --json]   # a named view (most_important, due, fits, …) on the database with the tray laid over, each task's spoken line, or what would be said (--say); read-only, never migrates; no Claude run; `view quick` (stage 3) picks within a voice session's list, so from a terminal it prints `view: no_list (…)` and exits 2
.venv/bin/python -m factotum view planned [--window W] [--say | --json]   # the plan by voice (stage 3): the open tasks planned in a window (today when none is said), Later ones counted, each task's plan day said when the window is longer than a day; read-only, never migrates, no Claude run
.venv/bin/python -m factotum view day --window W [--say | --json]   # the calendar's Edit menu and Talk (2026-11-29): one day's stored calendar events (when `sources.calendar.enabled`), then the open tasks due or planned that day, Later ones counted; needs a window of one day ("friday", "2026-12-04"), never "this day" (a terminal has no screen); read-only, never migrates, no Claude run
.venv/bin/python -m factotum view sizes                 # open tasks by effort size and source: how many carry a size before trying "I've got ten minutes"; read-only, never migrates
.venv/bin/python -m factotum file-task ID [--dry-run]    # one filing run for a task (a real run, ~$0.04 on sonnet, the default; measured 2026-11-11); --dry-run writes nothing
.venv/bin/python -m factotum speech-check                # Review aloud's speech environment: starts a worker of its own for each model, reads one sentence and listens to it and to a second of silence (six lines; exits 1 when the ear hears nothing in the voice's clip or words in the silence); free, not a Claude run (SETUP §23)
.venv/bin/python tools/vendor_vad.py <vad-web.tgz> <onnxruntime-web.tgz>   # refresh the detector's five files from the two npm tarballs, each checked against `aloud.detector` (SETUP §23); the only network step is the `npm pack` before it
# Review aloud stage 5: the report is read-only; the three tools are hand-run on a COPY of the database, never imported by a test, never the live one
.venv/bin/python -m factotum aloud-report [--days N] [--session ID] [--json]   # what Review aloud's records say (turns, rates, timings, cost at API prices, values in use, tuning keys not read); read-only, never migrates; no database file: one stderr line, exit 2
.venv/bin/python tools/aloud_words.py --config PATH --out DIR [--quick] [--ear-only] [--set name=value,…]   # one-word answers through the real detector in Chromium and the real ear; free; --ear-only skips the browser
.venv/bin/python tools/aloud_restart.py --copy-of DB [--port N] [--early] [--real-claude] [--out DIR]   # kills a second server mid-session on a copy and lists what survived; stand-in Claude (free); --real-claude is one paid round, at most $0.05
.venv/bin/python tools/aloud_soak.py --copy-of DB [--port N] [--minutes N] [--sentences N] [--dry-sentences] [--check-gate] [--app-root DIR] [--config PATH]   # a twenty-minute session in a phone-sized Chromium on a copy (`--app-root` a `git archive` of the build to soak); the bare command is free (--sentences 0 is the default); a paid run is asked for with --sentences N (1 to 5, ceiling $0.30, a dollar gate before every answer that could reach Claude); any finding fails the run
# the assistant, stage 1: hand-run, free, never imported by a test (a subprocess test pins only its refusals)
.venv/bin/python tools/walk_parity.py --copy-of DB [--old REV] [--new REV] [--out DIR] [--config PATH] [--port-old 8752] [--port-new 8753] [--python PATH] [--new-tree DIR]   # the old build (default 00c6c5a) against the new (default HEAD, the commit) on two backup-API copies of a version-2 database read once read-only, each served --no-scheduler with PATH=/usr/bin:/bin; migration 3 checked column by column, the same allowlisted Review reads and moves compared; never an Apply, never a model; refuses 8750, busy or equal ports, an --out inside a working tree or not empty; exit 0 equal, 1 different, 2 could not run (SETUP §18)
# the assistant, stage 2A: one voice session in Assist mode from a terminal, each WORDS a typed turn (SETUP §23 "The assistant from a terminal")
.venv/bin/python -m factotum assistant WORDS [WORDS …] --db COPY [--task ID] [--screen FROM:TO[:DAY]] [--sentences] [--ceiling USD] [--json]   # free unless --sentences (each
                                                   # model turn a paid `aloud-turn` run; refused before it is sent when the session's counted spend + $0.08 would pass
                                                   # --ceiling, default $0.30, at most $1.00); never migrates, never makes a database; for a check only with --db on a
                                                   # backup-API COPY (it stages, and applies on "apply" + "yes"); without --db, or naming the live file, refused beside a live session.
                                                   # Since stage 3 the WORDS step through a list ("step through them", "next", "back", "keep going") and add a task
                                                   # ("add a task to …": made at once, a `ui` batch; "undo" drops it), free; a copy of before stage 3 is refused ("it has no cards")
FACTOTUM_DB=COPY .venv/bin/python -m factotum init-db   # migrate an OLDER copy for the command above, from the new checkout, the copy ONLY (never the live
                                                   # file while the old service runs); on a version-3 copy it only adds stage 2A's columns and tables, stage 3's `cards`
                                                   # and stage 4's `lookups` and `egress`, no backup
# the assistant, stage 4: web lookups and his own sources (SETUP §18 "This release: web lookups, findings and your own sources", §25 "Your own sources")
.venv/bin/python -m factotum assistant WORDS … --db COPY --lookups [--sentences] [--ceiling USD]   # web lookups on for this run only, with a worker of
                                                   # its own; a lookup is asked only by the model, so it needs --sentences, and each is a PAID reader run (at most the
                                                   # lookup budget, within --ceiling, which counts lookups too); its finding's sentences printed when it is back; never
                                                   # migrates; a copy of before stage 4 is refused ("it has no lookups, egress") until `init-db` on the copy
.venv/bin/python -m factotum lookup-check [--question TEXT] [--budget USD] [--search-only]   # ONE real reader run (a paid Claude run, at most $0.05 at
                                                   # API prices), no database opened, never migrates: the init's tools, servers and skills, "hook ran: yes|no", each call
                                                   # and its host, `end: ok` or the exact error, the findings kept and dropped, the cost
.venv/bin/python -m factotum source-check ID [--db PATH]   # one of your sources (assistant.sources.<ID>): its read tools found, missing or refused
                                                   # (writes), stored for the next session, and one call recorded in egress; free (no Claude run), but it reaches
                                                   # your source's server and it RUNS init_db (migrates): from a new checkout only with --db on a copy, or after the deploy
# the assistant, stage 5: hand-offs to Claude Code (SETUP §18 "This release: hand-off to Claude Code, and the voice guide", "Hand-off machines")
.venv/bin/python -m factotum handoff-check [MACHINE] [--folder KEY]   # each machine the config FILE names (neither Settings switch is obeyed; an
                                                   # off machine is checked and said off): the version-2 wrapper's `describe` (head line, "approved by: <labels>",
                                                   # "limits: …"), then `check` of each folder of Settings' `handoff.folders` on it ("  <key>: ready" or "not ready.
                                                   # <why>"); free, no prompt, no request, no Claude run; since 2026-11-25 it READS the database through a `mode=ro`
                                                   # connection (only the two Settings rows) and NEVER migrates; no database file: the machines only (and `--folder`
                                                   # exits 2). It judges a folder by its default `where` and does not compare the card's defaults with the machine's
                                                   # limits (the confirm does). Exit 0 all ready, 1 not, 2 unknown name
# task stats 1a (SETUP §18 "This release: task stats, the record")
.venv/bin/python -m factotum sweep canvas --states --days-back N   # the one-time wider read of what Canvas said of each item, N 1 to 730 (about 100 back to the semester's start): free, reaches Canvas, writes `canvas_states` only (no task, no batch, no first-seen day), at most 200 extra submission reads ("K left for the next read": run it again); either flag alone, or off canvas, is exit 2 before the database opens; it runs `init_db`, so after the deploy or on a copy
# task stats 1s (SETUP §18 "This release: the Stats tab", §24)
.venv/bin/python -m factotum stats [--period P | --from DAY --to DAY] [--compare] [--split project|area|source] [--panel NAME …] [--figure F | --json]
                                                   # the Stats tab's figures and sentences in the terminal (the same engine and words as GET /api/stats/panels);
                                                   # --period is this_week, last_week, this_month (default), last_month, last_12_months or all; --from and --to
                                                   # (YYYY-MM-DD, together) make a custom range, else exit 2 before the database is opened; --figure F prints what
                                                   # would be said of that figure (since stats by voice, 2026-11-27, it leads with the spoken span, for example
                                                   # "So far this month."), --json the engine's answer (the two exclude each other). COSTS NOTHING: no Claude
                                                   # run, no network; READS ONLY: the database opened read-only, `init_db` never runs, no file is made, so it is safe
                                                   # from a new checkout against the live database. No database at the path: exit 2; a database older than this code: exit 1
.venv/bin/python -m factotum stats ... --split project|area|source|type|skill|signal   # since task stats 1b the three tag splits too (each listed once); a tag split says tags are not there yet until a counted task has that list set
# task stats 1b: tags (SETUP §18 "This release: tags"; SPEC §5 "Task stats, stage 1b: tags"; the tagging run is kind `tagging`, Sonnet, at most $0.15 a run)
.venv/bin/python -m factotum tag ID [ID …] [--dry-run]   # ONE tagging run for the tasks named, whatever `claude.tagging.enabled` says: a real paid run (about 3 to 6 cents, measured by T1 on 2026-11-27; at most $0.15); RUNS init_db (migrates), so from a new checkout only on a copy; --dry-run prints
                                                   # the accepted tags and suggestions and stores nothing but its `runs` row (still a paid run)
.venv/bin/python -m factotum tag --queue           # what tagging would do now: on or off, the stamp (or what it would be), arrival tasks with "ready at", pending groups, tasks set aside,
                                                   # the day's rest, how many untagged tasks above the stamp are older than the horizon, the request; COSTS NOTHING, READS ONLY: the
                                                   # database opened read-only, `init_db` never runs, no file is made, an older database is refused; safe from a new checkout against
                                                   # the live database
.venv/bin/python -m factotum tag --sample N --ceiling USD --db COPY [--model M] [--keep] [--json] [--names]   # the paid check T1 (N at most 40, USD at most 1.00): REFUSES without --db, with
                                                   # the configured database (resolved or the same file) and with a file that does not exist; runs on the COPY only (migrates it, never the
                                                   # live file); before each run stops when spent + $0.08 would pass the ceiling; two mixed runs of 20, one run of one task, and the reach
                                                   # (one origin and mixed, a planted task in memory, never written); prints ids, keys, counts, costs and seconds, the tasks' and suggested
                                                   # (the refusal says: "…it is the configured database; make a copy with the backup API and name the copy. If FACTOTUM_DB names
                                                   # your copy, unset it and name the copy with --db."; --seed-skills --dry-run says the same)
                                                   # names only behind --names; --keep applies the ordinary runs' answers on the copy (never a planted run's)
.venv/bin/python -m factotum tag --seed-skills [--dry-run [--db COPY --ceiling USD]]   # the seed: ONE paid run (about 5 to 6 cents, measured by T2, at most $0.15) over the newest finished tasks that
                                                   # suggests skills, kept as suggestions, no tag written; WITH --dry-run it is the paid check T2 on a COPY (needs --db and --ceiling,
                                                   # refused on the configured database, keeps nothing but its `runs` row, a refused name printed as its code only); without --dry-run
                                                   # it migrates the configured database like `tag ID`
.venv/bin/python -m factotum tag --backfill [--mixed] [--limit N] [--dry-run]   # tag the earlier tasks now (what Settings → Stats' button asks the scheduler for): one origin a run, or
.venv/bin/python -m factotum tag --retag type|skill|signal [--mixed] [--dry-run]  # mixed twenty by project with --mixed; real paid runs, under the hourly cap unless --limit, stopping at the
                                                   # day's failure breaker; --dry-run is FREE (prints the count and the estimate, runs nothing); not --dry-run migrates the configured database
# task stats 2: the public page (SETUP §18 "This release: task stats, the public page"; SPEC §5 "Task stats, stage 2: the public page")
.venv/bin/python -m factotum stats --bundle DIR   # a CHECK BUILD of the public page into DIR, marked "check" in every file: COSTS NOTHING, READS ONLY (the database opened read-only,
                                                   # `init_db` never runs, safe from a new checkout against the live database); writes only into DIR, which must be an EMPTY folder outside every
                                                   # git work tree, Factotum's checkout, the database's directory and the publish folder and its repo, and never runs git. Prints the walk's reasons
                                                   # (public keys only, never a hidden name) and exits 1 when the build is refused, 2 for a folder problem or a missing database
.venv/bin/python -m factotum highlight TASK_ID [--dry-run] [--ceiling USD]   # ONE highlight run for a finished task of a project shown by name, whatever `claude.highlights.enabled` says: a real PAID run
                                                   # (at most $0.10, the budget; `--ceiling` at most that; one draft measured 3.4 cents on 2026-11-27), and it RUNS init_db (MIGRATES: from a new checkout only
                                                   # with FACTOTUM_DB on a backup-API copy); not gated by the day's bound, but its rows count toward it; --dry-run prints the prompt input's shape, never a name,
                                                   # and stores only its `runs` row (still a paid run)
# task stats 3: the resume export (SETUP §18 "This release: task stats, the resume export"; SPEC §5 "Task stats, stage 3: the resume export")
.venv/bin/python -m factotum stats --resume [--from DAY --to DAY]   # prints the resume context (one private Markdown document) on stdout, byte for byte what Stats → Resume context gives, and
                                                   # the tool `stats_resume` gives the same text unless a long span makes it leave out rows behind a note; both days or neither (neither: all time).
                                                   # THE COMMAND COSTS NOTHING (no Claude run; a first `resume: detail` line in your file can start stage 2's highlight drafts, which are paid), READS ONLY: the database opened read-only, `init_db` never runs,
                                                   # so it is safe from a new checkout against the live database. Exit 0 for the text, or for the one sentence that says no project is set for the
                                                   # resume; 1 with each reason on its own line when a setting or the last walk refuses (the reasons may name your projects: it is your terminal);
                                                   # 2 for any other stats flag ("stats --resume takes only --from and --to"), a bad span or no database
# every sweep and the planner at once: Refresh on the Today tab (the scheduler runs it; a `refresh` row in the Log)
# `plan 212 fri` and `plan 212 none` are page commands (the grammar of `done 389 392` and `defer 388 to next week`, typed in the add / command line, SPEC §6 "Commands"), not `python -m factotum` ones; no terminal command plans a task
sudo systemctl restart factotum                    # after code changes; see the restart rule below
journalctl -u factotum -n 20
```
The service runs `.venv/bin/python`, never system Python (`deploy/factotum.service`).
