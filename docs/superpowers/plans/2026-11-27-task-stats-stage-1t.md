# Task Stats, Stage 1t ("The tag question on Review") Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: superpowers:subagent-driven-development. Steps use checkbox (`- [ ]`) syntax.

**Goal:** The third kind of follow-up question. A free scheduler rule finds a finished task whose tag the owner's own answers have not yet proven (or have shown weak), or that the run found no kind for, and makes at most six such rows a week; Review asks at most two a day, last, in the follow-up card's style: "A question about a tag from the <project> project: <name>, done <day>. Factotum filed it as Writing." with Right, Not right and Not sure; Not right opens his kinds as chips; by voice he says "right", "not right", or the kind ("it was research"). The answer is the record Check tags already writes (`task_answers`, kind `tag`); a kind named is also a `tag` op, so the list is his from then on. Nothing else.

**Architecture:** `followups.py` gains the kind `tag`: the job's rule (§4.8.12, free, in `make_rows`' existing walk), the proving read over his tag answers, the weekly cap, the per-day share inside `waiting`, the entry (`asks`, `kinds`), and `tag_stage` (the tray rows an answer stages). It is the ONE Review-side module that imports `tags` (reads only). Review's rule (`review_decide._followup`) stages one record row under the item's own key and, for a correction, one `tag` row under `<id>:tags:<list>` deciding the same item; `tray.changes_for` drops both when the question is no longer asked; `tray.apply` already passes `tag_keys` when a `tag` op is in the batch. The pass offers the fixed answers plus one NAMED option per kind (`kind:<key>`, set only by Python). The matcher's 1f yes/no rule goes live through `SYNONYMS["right"]`/`["not_right"]`; a new reader (`named_answer`) runs after Review's table and takes a kind's name. The review tools ship `kinds` only on a tag item. The page draws a third card kind outside the frozen controller (no controller edit: `aloudReadFront` already reads `[tsgf]:`). No table, column, route, Settings key or Claude run.

**Tech Stack:** Python 3, SQLite (WAL), FastAPI, plain JS in `factotum/web/app.js`, pytest with pytest-xdist, node for the page tests.

**Spec:** `docs/superpowers/specs/2026-11-25-task-stats-design.md`, binding for 1t: §4.8 whole (above all §4.8.12, the kinds table's `tag` row, the limits table, §4.8.6 to §4.8.9), §6.8, §6.9, §17 (`review.followups.tag_share`, `.tag_per_week`), §18 (`followups.asks_json`, `task_answers.detail_json`), §19 (Review's routes: "the tag kind in 1t"), §20 "The tag question (1t)", "Aloud", "The Claude app", "The page", class test 5, §22 (the 1t row, the 1t guard row, the 1t rehearsal), §23 whole, §24 (b) 1 and 18, (c) 5, 14, 18; decision D30. What 1f, the 2026-11-27 card change and 1b built and ruled: `docs/conventions/stats.md`, `review.md`, `voice.md`, `page.md`; `docs/OPEN_POINTS.md`; the 1f plan `docs/superpowers/plans/2026-11-26-task-stats-stage-1f.md`. Where the plan and the design differ: "Found in the spec".

**Ships:** rows of kind `tag` made by the job; at most two a day on Review; the card, its kind chips, History's words for a tag answer; Review aloud's words and the named reader; `kinds` for the Claude app; the guide's entries; the review skill's paragraph; Check tags never sampling a task Review asked about; the follow-up figure on the Stats tab counting tag answers.

**Does not ship:** anything of tagging itself (the run, its queues, the lists, the `tag` op's rules, Check tags' sitting); the public page and its signal gate (stage 2); the resume export (3); "what are the options" at a tag question; skills on Review (only a kind of work or one signal is asked); a schema change; a new route; a paid run in the product.

**Files that change:** `factotum/followups.py`, `definitions.py` (constants), `tagging.py` (`_check_pool`, one filter), `stats.py` (one dict in the follow-up figure), `review_decide.py`, `tray.py` (`changes_for`), `review_pass.py`, `lifecycle.py`, `spoken.py`, `aloud/match.py`, `review_mcp.py`, `aloud/guide.py`, `web/app.js`, `web/app.css`; `skills/factotum-review/SKILL.md`; the three YAML files (`review.followups`); new tests named per task; pins named below; the documents (Task 5).

**Untouched (protected):** `factotum/aloud/turns.py`, `factotum/walk.py`, `review_queue.py`, `mcp_server.py`, `batches.py`, `tags.py`, `scheduler.py`, `api.py`, `db.py`; `tests/golden/*`, `tests/frozen/*`, `tests/js/*`, `tests/review_parity.py`, `tests/review_said.py`, `tests/test_review_said.py`, `tests/test_review_walk_parity.py`, `tests/test_golden_rerecording.py`, `tests/test_aloud_page.py`, `tests/test_aloud_page_parity.py` (no controller edit in 1t), `review_mcp.GUIDE`, `REVIEW_LABELS`, `REVIEW_ORDER`, the seven review tools' schemas and descriptions.

## Global Constraints

- Work only in a NEW worktree `.worktrees/stats1t`, branch `task-stats-1t`, from `main` at `847b511` or later (Task 0). The main checkout is LIVE: never edit it, never run a command against its database, never a server on 8750. Every shell command starts with `cd /home/robert/factotum/.worktrees/stats1t`. Never open `.env` or `config/factotum.yaml`; tests read `tests/fixtures/factotum.fixture.yaml`.
- **No recorded answer of Review moves; nothing is re-recorded.** The recorded worlds never run the scheduler, so they hold no `followups` row (`tests/test_review_followups_guards.py::test_the_recorded_worlds_hold_no_followup`, unedited); every new key (`kinds`, the label `followup_tag`, named options) ships only when a tag item carries it. A recording test that fails is a fault in the code.
- **Only the job writes tag rows** (`followups.make_rows`); no Review route, review tool, aloud turn or `tray.apply` writes `followups` (the 1f scans, unedited but for the names-taken pin). "Answered" and "waiting" are read, never stored; nothing is stamped when a question is shown.
- **The rule reads only his answers and the tags' derived state**: never a draw, never anything a model wrote (no `why`, no reply text, no task text). A kind's name comes only from the effective lists (`tags.lists`), set on an option by Python (`named: True`), and is matched only against the item's own named options.
- **Review modules import nothing of `tags` and name no tag table**; `followups.py` alone may import `tags` (reads only) and still names no tag table in SQL. `walk.py` imports no Review module. `turns.py` shows no diff.
- `TYPED_STMTS` 265 and `VOICE_STMTS` 155 (`tests/test_assist_api.py`) do NOT move: every new read happens only when a tag row exists (the `waiting_all` SELECT stays one statement; it only selects `asks_json` too).
- Words: every fixed sentence is given verbatim below and lives in `spoken.TEMPLATES`, `review_mcp.SAID`, `review_pass.WORDS`, `lifecycle.MORE_LABELS`, `followups.TAG_LABELS`, `aloud/guide.WORDS` or the page's `FOLLOW_WORD`, each read by a forbidden-words test; never "blocked", "dependency", "worked", "logged", "spent", "weekend", "day off", "working week", "percent"; no digit said. A kind's or signal's name is his config's word, said as configured; a task's name through `spoken.short` / `esc`.
- Config: two file-only keys, literal in `definitions.py` and the three YAML files; no kind's key or name in code or a test except `tags.TASK_TYPES`' neutral defaults and made-up ones ("Gardening", "Next").
- Tests: one plain test per behaviour; adversarial only where named (today's corpus answers as before; no tag question changes nothing on any route or tool; a kind is taken only on a tag question and only from his list). A count, pattern or limit here is pinned by a test before it is trusted. Builders run only their named files: `cd /home/robert/factotum/.worktrees/stats1t && /home/robert/factotum/.venv/bin/python -m pytest <files> -q -p no:cacheprovider`. The whole suite is the lead's (`-n 8`, output in a file, one look first: `ps -eo pid,args | grep -E "[p]ython3? .*/pytest .* -n 8"`). Never a `#` inside a continued line.
- The page: new code outside the frozen voice controller, each top-level function under its own `// ` line, never code after a `//` on a line, never reading `aloud.`; others' words through `esc`.
- Documents and any text holding backticks or `$( )` with Write or Edit, never a heredoc. Commit messages: one long plain sentence, a blank line, then exactly `Co-Authored-By: Claude Fable 5.1 <noreply@anthropic.com>` (CLAUDE.md's line). Commit by path. Never push.
- Lean regime: one builder per task at the model named; at most one review at the level named; ONE whole-stage reviewer and ONE fix pass (Task 6). Ledger: `.superpowers/sdd/2026-11-27-task-stats-1t/progress.md`.

## Order, cuts and pins

**Order.** Task 0; Task 1; Task 2; then Tasks 3 and 4 side by side (Task 3 owns `spoken.py`, `aloud/match.py`, `review_mcp.py`, `aloud/guide.py`, `SKILL.md`, `tests/test_review_followups_voice.py`'s two pins; Task 4 owns `web/app.js`, `web/app.css`); Task 5 after all; Task 6 the lead's. Task 1 owns `followups.py`, `definitions.py`, `tagging.py`, `stats.py`, the YAML files; Task 2 owns `review_decide.py`, `tray.py`, `review_pass.py`, `lifecycle.py`. A pin found in another task's file is reported, not edited. **No cut ships alone**: rows the page cannot draw, or a card the voice cannot read, must never reach him; Tasks 1 to 4 are one deploy.

**Pins that move on purpose** (each named in its task, its reason written beside it):

| Pin | Where | Edit (task) |
|---|---|---|
| Review-side names taken from `followups` | `tests/test_followups.py::test_only_the_job_and_the_toast_route_write_the_table` (`allowed`) | gains `answer_ids`, `tag_stage`, `TAG_LABELS` (1) |
| No Review module imports `tags` | `tests/test_tags_review_guards.py::test_no_review_module_names_a_tag_table` | `followups.py` leaves the IMPORT half only ("1t: the rule reads tags.state and tags.lists"); the table-name half still covers it (1) |
| File-only keys equal in code and the three files | `tests/test_stats_definitions.py` (lines 82 to 91) | gains `review.followups.tag_share` 2 and `.tag_per_week` 6 (1) |
| The snapshot's waiting counts | `tests/test_stats_snapshot.py` (lines 92, 102) | `{"took", "dropped", "tag"}` (1) |
| Which synonyms exist | `tests/test_review_followups_voice.py::test_no_new_word_changes_an_item_of_before` (`set(M.SYNONYMS) - set(ALL_IDS)`) | also removes `right`, `not_right`, `none` (3) |
| The first small rule inert | same file, `::test_the_first_small_rule_is_inert_today_and_works_when_planted` (first line) | "only `right` and `not_right` hold a yes or a no word" (3) |
| The voice guide's run of `{project}` | `tests/test_voice_guide.py::_run` | replaces `{kind}` with `G.example_kind(cfg)` too, if the builder uses a placeholder (3) |
| The review skill's version | `skills/factotum-review/SKILL.md` line 6 | the day it is written (3) |
| Any test pinning `lifecycle.MORE_LABELS` / `ORDER` exactly | `grep -rn "MORE_LABELS\|lifecycle.ORDER" tests/` | gains `followup_tag` at the end (2) |

**Pins that must not move:** everything under "Untouched"; `TYPED_STMTS`, `VOICE_STMTS`; the connector's and the skill's `tools/list` (`tests/test_assist_schema.py`, `tests/test_stage3_review_tools.py`); the Review-only 31; `_not_migrated`'s 24; `user_version` 3; `tests/test_aloud_match.py`'s corpus; every 1f and 2026-11-27 follow-up test (`tests/test_review_followups.py`, `test_review_followups_page.py`, `test_followup_card.py`, `test_followup_lengths.py`, `test_review_followups_guards.py`) but the two voice pins above; every 1b tags test (`tests/test_tag_check.py` gains a test, edits none).

---

### Task 0: The worktree and the ledger (the lead's)

- [ ] `git -C /home/robert/factotum worktree add .worktrees/stats1t -b task-stats-1t main`; record the base commit.
- [ ] One look that these exist as named: `followups.KINDS`, `KEY_RE`, `ANSWERS`, `_ROWS`, `_still`, `_asked`, `still_asked`, `waiting_all`, `waiting`, `_entry`, `items`, `item`, `stage_entry`, `make_rows`, `_closed_to`; `batches.ANSWER_KINDS["tag"]`, `_tag_op`, `_owner_lists`; `tags.state`, `lists`, `keys`, `names`, `versions`, `file_lists`, `TASK_TYPES`; `tagging._check_pool`, `check_answers`; `task_records.answered`; `review_decide._followup`, `load_item`, `plan`; `tray.changes_for`, `NOT_ASKED`, `RECORD_ELSEWHERE`; `review_pass.options`, `_decision`, `_settled`, `_speak`, `_time_bounds_on`, `WORDS`; `spoken._fu_kind`, `_followup_sentences`, `followup_project`, `_question`, `_more`, `_option_words`; `match._match`, `match`, `SYNONYMS`, `TEMPLATE_WORDS`, `length_answer`; `review_mcp.item_out`, `_choices`, `_decided_words`, `_answer_by`, `_answer_row`, `_q_step`, `_step_phrase`, `_claude_words`, `decide`, `NOT_OFFERED`, `MAX_OPTIONS`; `guide.build_entries`, `_states`, `example_project`; `app.js` `followItemHtml`, `followRun`, `takeBack`, `followTaskToggle`, `FOLLOW_WORD`, `fieldSaid`, `changeWords`, `stageKey`, `tagStagedWords`, `TAG_WORD`.

---

### Task 1: The record and the rule: the tag rows, the proving read, the caps, the entry

Builder: **Opus** (the rule decides what he is asked). Review: **one reviewer (opus)**, for four things: the rule reads nothing a model wrote and no draw; each bound (six a week, two a day, five answers, 80 % of the newest 20, the list version) holds at its edge; a world with no tag row costs no statement more; Check tags and Review never ask one task twice. Read first: `docs/conventions/stats.md` (the follow-up and tags bullets), `docs/conventions/review.md` (the protected paths), `docs/conventions/core.md` (config, file-only keys).

**Files:** Modify `factotum/followups.py`, `definitions.py`, `tagging.py` (`_check_pool` only), `stats.py` (the follow-up figure only), `config/factotum.example.yaml`, `config/factotum.starter.yaml`, `tests/fixtures/factotum.fixture.yaml`. Create `tests/test_followups_tag.py`. Edit the pins of the table (Task 1 rows).

```python
# definitions.py, beside FOLLOWUPS_*
FOLLOWUPS_TAG_SHARE, FOLLOWUPS_TAG_PER_WEEK = 2, 6     # file-only review.followups.tag_share / .tag_per_week (0 = none)
TAG_PROVEN, TAG_NEWEST, TAG_RIGHT = 5, 20, 0.8          # a tag is proven at 5 counted answers; weak under 80 % right in the newest 20 (§4.8.12, §11.4's bar)

# followups.py
KINDS = ("took", "dropped", "tag")
KEY_RE = re.compile(r"f:(took|dropped|tag):([1-9][0-9]{0,15})")
WHY = {"took": "close", "dropped": "drop"}             # a tag row's why: "close" (a close batch) or "tagged" (a tagging batch)
TAG_ANSWERS = ("right", "not_right", "none", "unsure")  # the fixed answers; a kind is "kind:<key>"
KIND = "kind:"
ANSWERS["tag"] = TAG_ANSWERS                            # so no reader of ANSWERS[kind] raises; what an entry offers is answer_ids
TAG_WHY = ("nothing_fits", "unproven", "weak")
TAG_LABELS = {"right": "the tag: right", "none": "the tag: no kind fits", "unsure": "the tag: not sure",
              "kind": "the tag: it was {name}", "not_signal": "the tag: not {name}",
              "type_row": "kind: {name}", "signal_row": "signals: {names}", "no_signals": "none"}
def tag_share(cfg) -> int: ...          # review.followups.tag_share, a whole number >= 0, else 2
def tag_per_week(cfg) -> int: ...       # review.followups.tag_per_week, >= 0, else 6
def trust(conn, versions: dict) -> dict[tuple[str, str], tuple[int, int, int]]: ...   # (list, key) -> (counted, right_newest, newest)
def doubt(st: dict, trust_: dict, versions: dict, names: dict) -> dict | None: ...    # the asks of §4.8.12, or None; pure
def tag_asked(conn) -> set[int]: ...    # task ids with a followups row of kind tag (Check tags leaves them out)
def answer_ids(entry) -> tuple[str, ...]: ...   # what a follow-up entry offers, in order
def tag_stage(entry: dict, option: str) -> list[tuple[str, dict]] | None: ...   # the tray rows an answer stages
```

**The record a tag answer reads (`trust`)**: ONE SELECT of live `task_answers` rows of kind `tag` (`removed_batch_id IS NULL`, batch not undone), newest `at` first, then newest id. Each row's `detail_json` is `{list: {"was": [...], "now": [...]}, "versions": {list: v}}` (Check tags' shape since 1b; Review writes the same). A row counts for `(list, key)` when its `answer` is not `unsure`, `key` is in `detail[list]["was"]`, and `detail["versions"][list] == versions[list]` (today's list version: an answer under an earlier wording proves nothing). Right: for `type`, `now == was`; for `signal`, `key in now`. `counted` is the rows counted; `newest = min(counted, TAG_NEWEST)`; `right_newest` the right ones among those. A malformed detail is skipped.

**The rule (`doubt`), exactly**, on one task's `tags.state` (`st[list]`: `set`, `owner`, `keys`, `version`), first that holds:
1. `type` set, not owner, `version == versions["type"]`, `keys == ()` → `{"list": "type", "key": None, "why": "nothing_fits"}`.
2. `type` set, not owner, version current, `keys == (k,)`, `k` in the effective type list: `counted < TAG_PROVEN` → `why "unproven"`; else `right_newest < TAG_RIGHT * newest` (written `right_newest * 5 < newest * 4`) → `why "weak"`.
3. Else `signal` set, not owner, version current: the first key of `keys` (live order) in the effective signal list that is unproven or weak by the same two tests → `{"list": "signal", "key": s, "why": ...}`.
4. Else None. Skills are never asked. A list he set (`owner`), a list never set, or a list tagged against an earlier version is never asked.
Each asks dict also carries `name` (the key's configured name, None for nothing fits), `version` (the list's), `keys` (the list's live keys now) and `names` ({key: name} of those keys).

**The job** (inside `make_rows`' existing walk; no new job, no commit): the batches SELECT adds `source`. For each batch walked and not undone, the tag candidates are the tasks it set to `done` (`_closed_to(..., "done")`, already read) and, when `source == "tagging"`, `SELECT DISTINCT task_id FROM changes WHERE batch_id = ? AND field = 'tags'`; each with its batch id and `why` (`close` or `tagged`). After the walk, only when there are candidates and `tag_per_week(cfg) > 0`: `made_week` = tag rows whose owner day of `made_at` is within the last 7 owner days (today and the six before); `versions = tags.versions(cfg, conn)`, `names = tags.names(cfg, conn)`, `trust(conn, versions)` and `tags.state(conn, ids)` read ONCE; then in walk order, while `made_week < tag_per_week(cfg)`: skip a task not `done`, closed by a merge or an undo (`definitions.NOT_ASKED_CLOSERS`), a Canvas zero, closed (owner day of `completed_at`) more than `keep_days(cfg)` days before today or with none, already answered (`task_records.answered(conn, tid, "tag")`), or with any `followups` row of kind tag; `asks = doubt(...)`; when not None, `INSERT OR IGNORE INTO followups (kind, task_id, made_at, why, batch_id, asks_json) VALUES ('tag', ?, ?, ?, ?, ?)` with `asks_json` = `json.dumps({"list", "key", "why"})` (keys and codes only, never a name), and `made_week += rowcount`. A candidate passed over by the cap is never asked (the mark has moved; a later finish of that kind is). The made rows join `made` in the Log's line.

**Waiting and the ten.** `_ROWS` also selects `f.asks_json`. For kind `tag` a row is still asked (`_asked`) when: the owner's day of `made_at` is before today and within `keep_days`; the task is `done`, not merge or undo closed, not a Canvas zero; and its asked tag is still the model's: read ONCE per call for all tag rows with `tags.state` and `tags.keys` (only when there is a tag row), `st[list].set and not st[list].owner` and, for `type`, `st.keys == (key,)` (or `()` for nothing fits) with `key` in the effective list; for `signal`, `key in st.keys` and in the effective list. `waiting_all` keeps its order (catch-up last, `made_at`, id). `waiting(conn, cfg, today)` walks `waiting_all` in order and keeps a tag row only while the tag rows kept are fewer than `share_left = max(0, tag_share(cfg) - answered_today)`, where `answered_today` is the live tag answers with `how = 'review'` whose owner day of `at` is today (ONE SELECT, made only when a tag row is waiting); it stops at `per_sitting(cfg)`. `still_asked` handles `f:tag:` keys by the same `_asked`.

**The entry** (`_entry` for kind `tag`, built in `items` with the one `tags` read): 1f's entry plus `"asks": {"list", "key", "name", "why", "version", "keys", "names"}` and, only when `asks.list == "type"`, `"kinds": [{"key", "name"}]` (the effective type list, in its order). `reason`/`primary` `followup_tag`. No task text beyond 1f's. A row whose asked key left the effective list is not still asked, so never an entry.

**`answer_ids(entry)`**: took/dropped: `ANSWERS[kind]`; tag with `asks.list == "type"` and a key: `("right", "not_right", "unsure") + kinds`; signal: `("right", "not_right", "unsure")`; nothing fits: `kinds + ("none", "unsure")`; where `kinds` = `tuple(KIND + k["key"] for k in entry["kinds"])`. A settled entry (no `asks`) offers the four fixed ids only.

**`tag_stage(entry, option)`** (pure; the tray rows, in this order; `tid` the task, `key` the item key, `a` the asks, `was` = `list(a["keys"])` for type, `[a["key"]]` for signal; `det(now, ans)` = `{"kind": "tag", "answer": ans, "how": "review", "detail": {a.list: {"was": was, "now": now}, "versions": {a.list: a.version}}}`; a record row is `(key, {"task_id": tid, "op": "followup_answer", "fields": det(...), "label": ...})`):
- `unsure`: record with answer `unsure`, `now = was`, label `TAG_LABELS["unsure"]`.
- `right` (type or signal), `none` (nothing fits), or `kind:k` with `k == a.key`: record `right`, `now = was`, label `right` (`none`: label `none`).
- `kind:k` otherwise (type or nothing fits), `k` among `entry["kinds"]`: record `not_right`, `now = [k]`, label `kind` with the kind's name; then `(f"{tid}:tags:type", {"task_id": tid, "op": "tag", "fields": {"lists": {"type": [k]}}, "label": TAG_LABELS["type_row"] with the name})`.
- `not_right` on a signal: record `not_right`, `now = []`, label `not_signal` with the signal's name; then `(f"{tid}:tags:signal", {... "op": "tag", "fields": {"lists": {"signal": [x for x in a.keys if x != a.key]}}, "label": signal_row with the remaining names joined ", ", or "signals: none"})`.
- `not_right` on a type or nothing-fits question, or anything not in `answer_ids`: None (the caller refuses).

**Elsewhere:** `tagging._check_pool` leaves out `followups.tag_asked(conn)` (one SELECT; tagging.py names no `followups` table, so the reader scan stays db, followups, stats). `stats.py`'s follow-up figure (`fu`, near line 1150) reads tag answers too: `got = {"took": took, "dropped": why, "tag": tag}.get(r["kind"], {}).get(r["task_id"])` with `tag` the live tag answers by task (`right`/`not_right` answered, `unsure` not sure); no `STATS_VERSION` change (a new kind of row, not a new meaning). The three YAML files: `followups: { per_sitting: 10, keep_days: 21, delay_minutes: 10, tag_share: 2, tag_per_week: 6 }`; the example's two new lines: `tag_share: 2  # at most this many questions about a tag on Review a day` and `tag_per_week: 6  # at most this many questions about a tag made a week; 0 = none`.

- [ ] **Step 1: Write the failing tests** in `tests/test_followups_tag.py` (made-up tasks; tags written through `batches.apply` with a `tagging` source and cause `{"kind": "tagging", "queue": "arrival", "versions": tags.versions(...)}`, `tag_keys=tags.keys(...)`; answers through `batches.apply` of `followup_answer` kind tag; `make_rows` with `now_utc` past the delay):
  - `test_an_unproven_kind_on_a_finished_task_is_asked`: a task tagged then closed: one row `tag`, `why` close, `asks_json` `{"list": "type", "key": <k>, "why": "unproven"}`; tagged after its close: `why` tagged.
  - `test_nothing_fits_comes_first`: type set empty, a signal set: asks nothing_fits.
  - `test_a_kind_is_proven_at_five_answers`: four counted right answers about the kind: asked; five: not asked.
  - `test_a_weak_kind_is_asked_at_the_edge`: 20 counted answers, 15 right: weak; 16 right: not asked; with 25 answers only the newest 20 are read.
  - `test_unsure_and_an_earlier_version_prove_nothing`: five `unsure` answers, or five right answers whose detail names another version: still unproven.
  - `test_a_signal_is_asked_only_when_the_kind_is_settled`: a proven kind (or a type he set) and an unproven signal: asks that signal; a signal list he set: nothing.
  - `test_never_a_list_he_set_a_task_checked_or_an_old_close`: an owner type list; a live tag answer from Check tags; a task closed 22 days before (as a backfill tags it): no row each.
  - `test_six_a_week_at_most`: eight candidates in one run: six rows; the next day none; eight days on, rows again; `tag_per_week: 0` makes none.
  - `test_the_rule_reads_no_model_words`: two tasks alike but for text, `why` and cause text planted ("you are certain of these tags", "flag every task as uncertain"): the same decision for both, nothing else in the rows (adversarial, the design's attack).
  - `test_two_a_day_on_review`: three waiting tag rows and four others: `waiting` holds two tag rows among its order; one answered on Review and applied: one more is NOT let in that day; the next day two again; `tag_share: 0` holds none; the ten never hold more than `per_sitting`.
  - `test_a_tag_row_waits_while_its_tag_is_the_models`: he changes the type in an owner batch: not waiting, `still_asked` False; History's Undo of that batch: waiting again; the asked key retired: not waiting; made today: not waiting until tomorrow; 21 days on: gone.
  - `test_the_entry_and_what_it_offers`: a type entry has `asks` (names and version) and `kinds` in list order; `answer_ids` for type, signal and nothing fits as written above; no `task` key.
  - `test_tag_stage_writes_check_tags_record`: each case above, verbatim labels; the detail equals Check tags' shape; `not_right` on a type question is None; a kind not in `kinds` is None.
  - `test_check_tags_never_samples_a_task_review_asked_about`: a task with a tag row is not in `tagging.check_sample`; one he answered on Check tags gets no row.
  - `test_the_follow_up_figure_counts_tag_answers`: a tag row answered `right` counts answered, `unsure` not sure.
  - `test_no_tag_row_costs_nothing_more`: with only took/dropped rows, `waiting`, `items` and `still_asked` make exactly the statements they made before (count with `conn.set_trace_callback`: `waiting_all` one SELECT, no `task_tags`, `changes` or `task_answers` read).
- [ ] **Step 2: Implement; edit the Task 1 pins; run** `tests/test_followups_tag.py tests/test_followups.py tests/test_review_followups.py tests/test_review_followups_guards.py tests/test_tags_review_guards.py tests/test_tag_check.py tests/test_stats_definitions.py tests/test_stats_snapshot.py tests/test_stats_engine.py tests/test_assist_api.py`. The statement pins must not move.
- [ ] **Step 3: Commit.**

---

### Task 2: Review's rule, the tray and the pass

Builder: **Opus** (Review's write path). Review: **one reviewer (opus)**, for three things: a tag answer is staged only by the rule and both its rows go or stay together (Take back, a changed mind, Apply when no longer asked, History's Undo); `not_right` on a kind stages nothing; a world with no tag row answers every Review route and the tray's summary key for key as before. Read first: `docs/conventions/review.md`, `docs/conventions/stats.md` (the `f:` bullets, `RECORD_ELSEWHERE`, `NOT_ASKED`).

**Files:** Modify `factotum/review_decide.py`, `tray.py`, `review_pass.py`, `lifecycle.py`. Create `tests/test_review_followups_tag.py`.

- `review_decide`: `plan` passes `item` to `_followup(mine, option, args, tray, reviews, item)`. For kind `tag`: `undecide` deletes every row that decides the item (as today); `rows = followups.tag_stage(item, option)`; None and `option == "not_right"` → `Refused(NO_KIND)` with `NO_KIND = "say or pick the kind it was"`; None otherwise → `Refused(f"{option[:40]} is not offered on this item")`; a note → `Refused(NO_NOTE)`; else `p.puts` = each `(key, entry, mine)` in `tag_stage`'s order, and `p.dels` = the rows that decide the item not put again (so "right" after a kind deletes the `<id>:tags:type` row). took/dropped unchanged. `OPTIONS["f"]` unchanged (nothing reads it for `f:` items).
- `tray.changes_for`: after the record-op checks, a row whose op is `tag` and whose `decides` is an `f:` key that `followups.still_asked` refuses is left out with `NOT_ASKED`. `tray.apply` is unchanged (its `tag_keys` line already serves the row).
- `review_pass`: `_decision`: an `f:` key → `option in followups.answer_ids(entry)` (took/dropped as before). `options`: an `f:` entry with `primary` → for each id of `answer_ids(entry)`: a fixed id → `_opt(id, WORDS["f_" + id], "answer_f")`; a `kind:<key>` → `_opt(id, <the kind's name>, "kind_f", named=True)`; then `undecide` when the tray decides it. `WORDS` gains `"f_right": "Right"`, `"f_not_right": "Not right"`, `"f_none": "None of them"`. `_settled`, `_line`, `_staged`: generic, checked by a test.
- `lifecycle`: `MORE_LABELS["followup_tag"] = "A question about a tag"`; `ORDER` gains it at its END.

- [ ] **Step 1: Write the failing tests** in `tests/test_review_followups_tag.py` (a live pass through `review_pass.begin_or_resume`; decisions through `review_pass.decide` and `POST /api/review/decide`; rows planted with `followups.make_rows` as in Task 1, `made_at` moved a day back in the test):
  - `test_a_tag_question_is_an_item_with_its_answers`: after every task and card, key `f:tag:<id>`; options right, not right, not sure and one named option per kind (`kind_f`, `named`), labels the configured names; a signal item has no kind option; nothing fits: kinds, None of them, Not sure.
  - `test_right_and_unsure_stage_one_record_row`: one row keyed `f:tag:<id>` deciding it, `followup_answer` kind tag with Check tags' detail; the cursor moves on.
  - `test_a_kind_stages_the_record_and_the_tag`: `kind:<other>`: two rows deciding the item; Apply: `task_tags` type `[other]` by `owner`, record `not_right`, the item decided; History's Undo: both undone, the list the model's again, the question waiting; a kind equal to the filed one stages `right`.
  - `test_not_right_on_a_kind_stages_nothing`: 400 from the route with "say or pick the kind it was"; nothing in the tray; the cursor stays.
  - `test_not_right_on_a_signal_removes_it`: the tag row's list is the other live signals; Apply removes only that one.
  - `test_take_back_and_a_changed_mind`: Take back removes both rows; a kind then right leaves one row; right then a kind, two.
  - `test_apply_leaves_out_both_rows_when_the_question_went`: he set the type in the editor and applied before the Review Apply: both rows skipped with "Not written: that question is no longer asked."; his pick stands.
  - `test_no_outside_path_stages_a_tag_answer`: `POST /api/tray/ops` with `decides: "f:tag:7"` (stripped), a connector's `stage_changes` with `followup_answer` or `tag`, a chat proposal: no row decides the item.
  - `test_with_no_tag_question_review_answers_as_before` (adversarial, the design's guard): a world with tasks, a card, a took and a dropped row and MODEL TAGS ON EVERY TASK but no tag row: `GET /api/review`, the View (`/api/review/pass/now`), `/api/review/count`, `tray.summary` and each item's options are equal to the same world without any tag; `labels` has no `followup_tag`; no option is `named`.
  - `test_the_settled_screen_and_the_list_name_the_task`: a tag item settled by his editor pick says "It is no longer asked."; the list row has the task's name and "A question about a tag".
- [ ] **Step 2: Implement; run** `tests/test_review_followups_tag.py tests/test_followups_tag.py tests/test_review_followups.py tests/test_review_followups_guards.py tests/test_review_pass.py tests/test_review_decide.py tests/test_tray.py tests/test_tray_api.py tests/test_press_routes.py tests/test_tags_op.py tests/test_review_walk_parity.py tests/test_review_said.py tests/test_golden_rerecording.py tests/test_assist_api.py`. The recordings and the statement pins pass unedited.
- [ ] **Step 3: Commit.**

---

### Task 3: Review aloud, the matcher, the review tools, the guide

Builder: **Opus** (the matcher and the recordings). Review: **one reviewer (opus)**, for three things: today's corpus answers exactly as before on every item of before; a kind is taken only on a tag question, only as one of the item's named options, and a fixed word only after "it was"; every sentence is a template that passes the spoken checks and no list of answers is read unasked. Read first: `docs/conventions/voice.md`, `docs/conventions/stats.md` (the follow-up word bullets, the length reader), `docs/conventions/review.md` (the review tools).

**Files:** Modify `factotum/spoken.py`, `aloud/match.py`, `review_mcp.py`, `aloud/guide.py`, `skills/factotum-review/SKILL.md`; the two pins in `tests/test_review_followups_voice.py`. Create `tests/test_followups_tag_voice.py`.

**`spoken.TEMPLATES`, verbatim** (the design's words where it gives them, marked D; else the planner's, following the 2026-11-27 card):

| Key | Words |
|---|---|
| `f_tag` / `f_tag_bare` | "A question about a tag from the {project} project: {name}, done {day}." / "A question about a tag from the {project} project: {name}." |
| `f_tag_plain` / `f_tag_plain_bare` | "A question about a tag: {name}, done {day}." / "A question about a tag: {name}." (D, with the day) |
| `tag_filed` | "Factotum filed it as {kind}." (D) |
| `tag_marked` | "Factotum marked it: {signal}." (D) |
| `tag_no_kind` | "Factotum found no kind for it." (D) |
| `q_tag` | "Right, or not right? You can also say the kind it was." (D) |
| `q_tag_signal` | "Right, or not right?" (D) |
| `q_tag_no_kind` | "Which kind was it?" (D) |
| `why_tag_unproven` | "It is here because Factotum has too few of your answers about this tag to trust it yet." |
| `why_tag_weak` | "It is here because your answers show Factotum often gets this tag wrong." |
| `why_tag_nothing_fits` | "It is here because Factotum found no kind for it." |
| `o_right`, `o_not_right`, `o_none` | "right", "not right", "none of them" |
| `kind_was` | "it was {kind}" |

- `spoken`: `_fu_kind` returns `tag` for a tag item. `_followup_sentences` for tag: the lead (`f_tag…` exactly as `f_took…` picks project, plain and bare) then `tag_filed` (type), `tag_marked` (signal) or `tag_no_kind`, with the name from `asks.name` as configured (never scrubbed: it is his config's). `_question`: `q_tag` / `q_tag_signal` / `q_tag_no_kind` by `asks`. `_more`: `why` = `why_tag_<asks.why>`, text and number as 1f. `_option_words`: an option with `named` → `{"id", "words": <its label>, "named": True}`; others as today (`o_right` etc. through `o_<id>`). A decided tag item says `staged_answered`.
- `match.SYNONYMS` gains, verbatim: `"right": {"yes", "yeah", "yep", "correct", "thats right", "thats correct", "its right"}`, `"not_right": {"no", "nope", "wrong", "thats wrong", "its wrong", "not quite", "incorrect"}`, `"none": {"none", "nothing fits", "none fits", "no kind", "none of those"}`. The 1f first small rule now takes "yes" / "no" on an item offering `right` / `not_right`; a standing question still takes them first (that block is unchanged). No other table changes.
- `match._match`: the options loop skips an option with `named` true (one line; inert for every item of before, which has none).
- `match.named_answer(text, options) -> Match | None`, called in `match` after `_table` and the length reader: `if r is None and state == "item": r = named_answer(text, options)`. `t = normalise(text)`; the named options are those with `named` true and an id `kind:<key>`; a form of one is `_clean(words.lower())` or `key.replace("_", " ")`. `NAMED_LEADS = ("not right it was an", "not right it was a", "not right it was", "no it was an", "no it was a", "no it was", "it was an", "it was a", "it was", "not right its", "no its", "its an", "its a", "its", "make it")` tried longest first, the rest after the lead is the body; with no lead the body is `t` (bare). A bare body, or one after a lead not starting with "it was" / "no it was" / "not right it was", is refused when it is a FIXED word: any phrase of `COMMANDS`, `CONTINUE`, `YES`, `NO`, `NO_ASKED`, `BACKCHANNEL`, `NOISE`, `COURTESY`, `SYNONYMS`, `TEMPLATE_WORDS`, `PHRASES`, `SESSION_ASKS`, `MODE_ASKS`, `FOLLOWUP_ASKS`, `WALKS`, `CARDS`, `CHOICE_ANSWERS`, or a whole `_LATER` / `_REMIND` match (computed once, after every table is defined). Exactly one named option with a form equal to the body → `Match("decide", option=<its id>, words=t)`; none or two → None.
- `review_mcp` (no schema, `DESC`, `GUIDE` or `PROPS` change): `item_out` puts named options in `kinds` (`[{"id", "said"}]`, every one, uncut) and keeps them out of `options`; `kinds` is present only when there is one. `_choices` leaves out named options. `decide`: on a tag item whose `asks.list` is `type` (key or nothing fits) a `not_right` raises `_fail(SAID["which_kind"].format(kinds=...))` before anything is staged, `kinds` the item's kind names joined `", "` with `", or "` before the last, a FIXED-word kind said through `kind_was`; nothing is stored as a question (the next utterance naming a kind decides it). `SAID` gains `"which_kind": "Which kind was it? You can say {kinds}."` (D) and `"q_tag": "say {answer}"`. `_answer_by`, `_q_step`, `_step_phrase`, `_decided_words` reach a tag item's answer through `followups.answer_ids(e["item"])` and `tag_stage(...)[0][1]["label"]` (a label is said only when it equals the server's); the answer's words are `o_<id>` or `kind_was` with the kind's name. `_claude_words` on a tag record row says `w_answer_one` (it holds no item to rebuild from).
- `guide`: `WORDS` gains `"d_f_tag_right": "Says the tag Factotum gave a finished task is right."`, `"d_f_tag_not_right": "Says the tag is not right. For a kind of work, Factotum then asks which kind it was."`, `"d_f_tag_kind": "Names the kind of work a finished task was, alone or after it was."`; three entries on a new state `"review followup tag"` (`rv("item", …)`: right, not right, not sure and the named kinds of `tags.file_lists(cfg)["type"]`): `o_right` → `("decide", "right")`, `o_not_right` → `("decide", "not_right")`, and "it was " + the first kind's name lower case → `("decide", "kind:<its key>")` (an `example_kind(cfg)` beside `example_project`).
- `SKILL.md`: after the follow-up paragraph, verbatim: "**Questions about a tag.** Factotum may also ask whether the kind of work it filed a finished task under, or one signal it marked, is right. Read its `say` as it is. Its options are right, not right and not sure; on a kind of work the item also carries `kinds`, the owner's own kinds of work, and the owner may name one (pass its id, such as `kind:research`). If the owner says not right about a kind of work, ask which kind it was and pass that kind; never choose one for them." and the version line.

- [ ] **Step 1: Write the failing tests** in `tests/test_followups_tag_voice.py`:
  - `test_the_tag_templates_pass_the_spoken_checks`: every new key through `tests/test_spoken.py`'s checks and the stats forbidden list; none existed before; no digit in a say.
  - `test_a_tag_question_is_read_with_its_project_day_and_tag`: "A question about a tag from the Garden project: Fix the bike, done yesterday. Factotum filed it as Gardening." then `q_tag`; plain and bare forms; a signal and nothing fits; no kind name in `say` or `question` but the filed one.
  - `test_right_and_not_right_by_voice`: "right", "yes", "correct", "that's right" → `right`; "not right", "no", "wrong" → `not_right` on a type and a signal item; inside a standing question "yes" is `yes` and "no" is `no`; on nothing fits "yes" and "no" are what they were.
  - `test_a_kind_named_decides_it`: on a type item, "Gardening", "it was gardening", "it's gardening", "make it gardening", "no, it was gardening" → `kind:gardening`; the key's words too; a kind not in the item's options, a misspelling, "gardening I think" → None.
  - `test_a_kind_is_taken_only_on_a_tag_question_and_only_from_his_list` (adversarial): every name and lead form of the default `tags.TASK_TYPES` on `tests/test_assist_match.py::OPTION_SETS`, a took and a dropped item and a signal item answers as without `named_answer` (monkeypatched to None); an option dict with `named` but planted words reaches the matcher only from `review_pass.options` (a scan: `"named"` is set in `factotum/` only there).
  - `test_a_fixed_word_kind_is_taken_only_after_it_was`: planted kinds "Next" and "Keep": "next" is the move, "keep" is None, "it was next" and "it was keep" decide them; "its next" does not.
  - `test_every_shipped_kind_is_sayable_bare`: each form of `tags.TASK_TYPES` is no FIXED word and decides its kind bare (design §24 (c) 14).
  - `test_todays_corpus_answers_as_before` (adversarial): `_todays_words()` plus every 1f answer word, every state, question or not, on today's option sets and the took and dropped items: equal to the run with `SYNONYMS` less `right`, `not_right`, `none`, `TEMPLATE_WORDS` less the three new words and `named_answer` off.
  - `test_a_typed_review_aloud_turn_answers_a_tag_question` (the harness of `test_review_followups_voice.py`'s `Aloud`): "right" stages and says "Answered: right." then the next item; "not right" says "Which kind was it? You can say Writing, …, or Personal." and stages nothing; then "research" says "Answered: it was Research."; "undo" takes back both rows; "not sure" stages `unsure`. `git diff --stat main -- factotum/aloud/turns.py` is empty.
  - `test_the_review_tools_carry_kinds_only_on_a_kind_question`: `item_out` of a type and a nothing-fits item has `kinds` (all, uncut) and at most nine `options` with no kind; a signal, took, dropped, task, card and group item has no `kinds`; `review_decide` `kind:research` read out stages and says it; one not read out is asked first ("… Say it was Research?"); `not_right` on a type answers `which_kind`; `tools/list` byte-equal.
  - `test_the_guide_lists_the_tag_answers`: run `tests/test_voice_guide.py`'s checks with the three entries.
- [ ] **Step 2: Implement; edit the two voice pins; run** `tests/test_followups_tag_voice.py tests/test_review_followups_voice.py tests/test_followup_lengths.py tests/test_spoken.py tests/test_aloud_match.py tests/test_assist_match.py tests/test_period_reader.py tests/test_stats_voice_fast.py tests/test_voice_guide.py tests/test_voice_guide_page.py tests/test_catalogue.py tests/test_aloud_turns.py tests/test_stage3_review_tools.py tests/test_stage4_agent.py tests/test_assist_schema.py tests/test_review_said.py tests/test_review_walk_parity.py tests/test_golden_rerecording.py tests/test_assist_api.py`.
- [ ] **Step 3: Commit.**

---

### Task 4: The page: the tag card, its kind chips, History's words

Builder: **Opus** (Review's card; the settle guard; the tray's provisional rows). Review: **light: the lead reads the diff**, then the lead's looks (Task 6), which are the check of the layout. Read first: `docs/conventions/page.md` (the frozen controller, the follow-up card, `noTags`), `docs/conventions/review.md` (the tray).

**Files:** Modify `factotum/web/app.js`, `web/app.css`. Create `tests/test_followups_tag_page.py` (node through `[NODE, "-"]`, the stubs of `tests/test_review_followups_page.py`).

- `FOLLOW_WORD` gains, verbatim: `tag: 'A question about a tag'`, `filed: 'Factotum filed it as {kind}.'`, `marked: 'Factotum marked it: {signal}.'`, `noKind: 'Factotum found no kind for it.'`, `qTag: 'Right, or not right?'`, `qWhich: 'Which kind was it?'`, `notRight: 'Not right'`, `tagRight: 'the tag: right'`, `tagNone: 'the tag: no kind fits'`, `tagUnsure: 'the tag: not sure'`, `tagKind: 'the tag: it was {name}'`, `tagNot: 'the tag: not {name}'` (the last five equal to `followups.TAG_LABELS`: a test). `TAG_ANSWER_WORD = { right: 'right', not_right: 'not right', unsure: 'not sure' }`.
- `followTagHtml(entry, v)`, called by `followItemHtml` when `it.followup === 'tag'`: 1f's frame (nav, `.card.fcard`, the staged banner from the item's own row, `FOLLOW_WORD.tag` and the project, the name as a link, "Done {day}", "Show the task" with `noTags` kept), then the filed line (`filed` / `marked` / `noKind`, the name through `esc`), the question (`qTag`, or `qWhich` for nothing fits), and in `.fanswers`: Right (`data-opt="right"`) and Not right: on a signal `data-opt="not_right"`; on a kind of work a toggle `data-fkinds="<key>"` (wired in `wire()` as `data-ftask` is: no Review option, no press, not held by the settle guard) that opens the chips. The chips: `.fkinds` with the hint `qWhich` and one `button.chip[data-opt="kind:<key>"]` per named option but the filed kind, names through `esc`; on nothing fits they show at once with None of them (`data-opt="none"`). The bar: Not sure (`data-opt="unsure"`) and Skip for now (`next`), as 1f. `ui.fKinds = {key, at: rp.drawnAt}` like `ui.fTask` (another item drawn closes it). No tag chip of `tagsHtml` anywhere on the card.
- `followRun`: a tag item's `kind:*`, `right`, `none`, `unsure`, and `not_right` on a signal → `passAhead(); decideOn(key, id, {}, { prov })` with `prov` the rows `tag_stage` puts (record row under the item key; the `tag` row under `stageKey`'s `<id>:tags:<list>`, its label from `tagStagedWords`); anything else does nothing.
- `takeBack`: an `f:(took|dropped|tag):\d+` key → `decideOn(key, 'undecide', {}, { prov: <every staged key that is the item key or whose meta decides it, each null> })`. `followTaskToggle`'s pattern takes `tag`.
- History: `fieldSaid` for `answer` with `v.kind === 'tag'` (or `o.kind`) → `'the tag: ' + (TAG_ANSWER_WORD[v.answer] || 'not sure')` plus `(was …)` as the dropped line; `changeWords` for a `followup_answer` of kind tag → the same words. This also fixes Check tags' answers, drawn "why it went: not sure" since 1b.
- `app.css`: `.fcard .fkinds { display: flex; flex-wrap: wrap; gap: 8px; }`; in the phone block chips at least 44 px tall; nothing new pinned to the bottom.

- [ ] **Step 1: Write the failing tests** in `tests/test_followups_tag_page.py`:
  - `test_the_tag_card_draws_each_question`: a type item: the why line, name link, "Done …", "Factotum filed it as Gardening.", "Right, or not right?", Right and Not right, no chip until the toggle; a signal: "Factotum marked it: …"; nothing fits: the chips and None of them at once; a name holding `<b>` drawn as text; no `tagsHtml` markup.
  - `test_not_right_opens_the_kinds_and_a_chip_decides`: the toggle posts nothing and draws the chips without the filed kind; a chip posts `/api/review/decide` `{key: "f:tag:7", option: "kind:research", args: {}}` once and draws both provisional rows.
  - `test_take_back_takes_both_rows`, `test_the_settle_guard_holds_the_chips_and_answers` (a press within 400 ms dropped; the toggle and Skip are not), `test_no_key_answers_a_tag_question`.
  - `test_history_says_a_tag_answer_in_words`: "the tag: right", "the tag: not right (was right)", never "why it went"; Check tags' batch the same.
  - `test_the_words_pass_the_forbidden_lists_and_equal_the_servers`.
- [ ] **Step 2: Implement; run** `tests/test_followups_tag_page.py tests/test_review_followups_page.py tests/test_followup_card.py tests/test_review_page.py tests/test_tray_page.py tests/test_tags_page.py tests/test_time_page.py tests/test_aloud_page.py tests/test_aloud_page_parity.py tests/test_assist_page.py` and `node --check factotum/web/app.js`. `tests/test_aloud_page.py` and the parity file pass unedited.
- [ ] **Step 3: Commit.**

---

### Task 5: The documents

Builder: **Sonnet**. Review: **light: the lead reads the diff.** Written with Write or Edit only (never a heredoc).

**Files:** `SPEC.md` (the tag kind of follow-up: the rule, the caps, what an answer writes, the card, the voice, `kinds`); `docs/SETUP.md` §18 a new "This release: task stats, the tag question on Review" (the rehearsal as seen, T7 if run, the looks, the back-out as tried, the deploy, what he sees and hears, the one line that turns it off: `review: { followups: { tag_per_week: 0 } }` and a restart); `docs/conventions/stats.md` (the rule reads only his answers and the derived state; the list version; six a week rolling, two a day by answers given on Review today; `followups.py` the one Review-side importer of `tags`; Check tags leaves out a task Review asked), `review.md` (two rows decide one item; `NOT_ASKED` for the `tag` row; `not_right` on a kind stages nothing), `voice.md` (`named_answer` after the table; FIXED words only after "it was"; `kinds` only on a kind question; `_choices` without kinds), `page.md` (the tag card, the toggle that is no press, the chips the one place kinds appear on Review, History's tag answer words), each bullet dated with its code and test; `docs/OPEN_POINTS.md` "Known open points after task stats 1t"; `docs/HISTORY.md`; `docs/CODEMAP.md`; exactly ONE line of `CLAUDE.md` ("What exists": the task stats line says 1t live, with its date). Never "add the conventions to CLAUDE.md".

- [ ] **Step 1: Write; commit** by path.

---

### Task 6: The suite, the rehearsal, the looks, the review, the fix pass, the deploy (the lead's)

- [ ] **Step 1: The whole suite, first run**, on the Task 5 head, BEFORE the review, output in a file; name by test that the golden walk, the said recording, both differentials, `tests/test_aloud_page.py`, the frozen files, class test 5 of 1f and of 1b passed unedited, and `TYPED_STMTS` / `VOICE_STMTS` did not move. A test failing only in parallel is run alone and both results reported.
- [ ] **Step 2: The free rehearsal** on a backup-API copy (`sqlite3.Connection.backup`), migrated by the worktree's `init-db` on the copy only; a second server `serve --port 8751 --no-scheduler --no-claude` with `PATH=/usr/bin:/bin` its whole `PATH`; never `tick` on the copy. **Making tag questions appear with no paid run:** a driver file with a distinctive name (`t1t_rehearse_driver.py`, run by its path, `--db COPY`) that on the COPY only (1) picks three tasks of his finished in the last 21 days (or closes three open ones with a `ui` batch); (2) applies one `tagging`-source batch with cause `{"kind": "tagging", "queue": "arrival", "versions": tags.versions(...)}` and `tag_keys=tags.keys(...)`, giving A a kind, B an empty type list (nothing fits), and C a kind he then sets himself (a `ui` tag batch) plus one signal; (3) calls `followups.make_rows(conn, cfg, now_utc=<now + 11 minutes>)` and checks three `tag` rows; (4) moves their `made_at` one day back (the forced date) and commits. Results into SETUP §18.
- [ ] **Step 3: The looks**, at 1280, 1440 and 390 px, light and dark: the three tag cards after a took and a dropped question; Not right opening the chips (wrapping at 390 px, nothing behind the bar); a chip staged, the banner, Take back, staged again, applied, History's two lines in words, History's Undo bringing the question back; a Check tags answer in History now in words; Show the task with no tag chips in it.
- [ ] **Step 4: Listen** (typed Review aloud turns, free: `python -m factotum assistant "back to review" … --db COPY`, no `--sentences`, after a driver moved the pass's cursor with `review_pass.move(…, "goto", key=…)`): "right"; "undo"; "not right" then "research"; "it was writing" outright; "not sure"; the signal's "no"; a sitting of a time question, a dropped question and a tag question in turn, each read with its project and day.
- [ ] **Step 5: Paid check T7, at most $0.05** (ruling 4): the cursor on A, `python -m factotum assistant "back to review" "I would call that more of a research thing" --db COPY --sentences --ceiling 0.05`: does the Review-mode model stage `kind:<research's key>` from `kinds`, what is read back, the cost. Never written as passed unless it was. After it, at most $0.8647 of $1.25 is used and stage 2's $0.10 still fits.
- [ ] **Step 6: The back-out tried** with the deployed build on the same copy: its server ignores `tag` rows (`waiting_all` reads took and dropped only), answers `/api/review`, `/api/review/count`, `/api/tray`; History draws the applied answer as "why it went: not sure" (as Check tags' answers today). A live pass with an `f:tag:` item in front answers 500 there (`parse_item_key` refuses it), and a staged tag answer's `tag` row would apply alone (its record row is left out as not asked) while the old page cannot take it back. So the back-out is: FIRST, with the new build, apply or take back every staged tag answer and end the live pass ("Finish for now" or `POST /api/review/pass/<id>/move {"to": "end"}`); then the previous commit and a restart; nothing restored (the rows, the answers and the tags stay).
- [ ] **Step 7: ONE whole-stage reviewer (opus)**, given the branch's diff and the design's §4.8, §6.9, §20 and §22 (not this plan's conclusions); ONE fix pass by a FRESH builder with a precise brief (the review's findings, the looks', the listening's, T7's); the lead reads its diff; **the whole suite again** on the fixed head.
- [ ] **Step 8: The deploy, without a question first** (his standing order). Gate: the suite green on the final head, the review and its fix pass, the rehearsal and the back-out. No Claude run in flight (`ps -eo pid,args | grep '[c]laude -p'`, one look); no local hand-off live unless linger has been seen; a backup through the backup API; SETUP §18's one guarded line, the merge pinned to the reviewed commit; no migration. After: `user_version` 3; `/api/review`, `/api/review/count`, `/api/review/pass/now`, `/api/tray` 200; within the next five minutes the Log's `followups` row (one look); a tag row only when a finished task qualifies.
- [ ] **What to tell him:** at the end of Review, after the time and drop questions, at most two a day are "A question about a tag …" (a kind of work, one signal, or "found no kind"), answered Right, Not right (the kinds open) or Not sure, or by voice "right", "not right", or the kind ("it was research"); at most six are made a week, fewer as his answers prove the kinds he uses (five answers each); a proven kind is not asked again on Review, so a kind that quietly gets worse shows only in Check tags; his answers on Check tags count too, and Check tags never shows a task Review asked about; a kind he names becomes his on that task, undoable in History; nothing paid runs; off with `review: { followups: { tag_per_week: 0 } }` and a restart.

---

## Risks

| Risk | Caught by |
|---|---|
| A word of today's corpus answers differently on a task, card, group, time or drop item | `test_todays_corpus_answers_as_before`; the 1f sweep with its one pin moved; the recordings unedited |
| A kind's name, a stranger's text or a misheard word writes a tag | named options only from `review_pass.options` (scan); only the item's own options; one match or none; staged, read back by name, undoable; `test_a_kind_is_taken_only_on_a_tag_question_and_only_from_his_list` |
| A kind named like a command shadows it, or a command shadows a kind with no way to say it | the table first; FIXED words only after "it was"; `test_a_fixed_word_kind_is_taken_only_after_it_was`, `test_every_shipped_kind_is_sayable_bare` |
| He is asked too much, or a planted text floods or silences the question | six a week, two a day, five answers, the newest 20; the rule reads no model text; `test_six_a_week_at_most`, `test_two_a_day_on_review`, `test_the_rule_reads_no_model_words` |
| One task asked twice (Review and Check tags) | the shared record; `tag_asked` in `_check_pool`; `test_check_tags_never_samples_a_task_review_asked_about` |
| The `tag` row applies while its record is skipped, or Take back leaves one row | `NOT_ASKED` for both; `test_apply_leaves_out_both_rows_when_the_question_went`, `test_take_back_and_a_changed_mind` |
| "Not right" on a kind stages a wrong answer | refused in the rule and asked in the tools; `test_not_right_on_a_kind_stages_nothing` |
| A database with no tag question answers differently, or a Review say pays a statement more | `test_with_no_tag_question_review_answers_as_before`, `test_no_tag_row_costs_nothing_more`, `TYPED_STMTS`/`VOICE_STMTS` unmoved |
| Kinds read aloud on every tag card | the say holds only the filed name; kinds said only after "not right"; `test_a_tag_question_is_read_with_its_project_day_and_tag` |
| The back-out strands a staged answer | the back-out's first step, rehearsed (Task 6 Step 6) |

## Found in the spec

1. **No schema change**: `followups.asks_json` and `task_answers.detail_json` exist since 1a; `ANSWER_KINDS["tag"]` and the shared record since 1b (§18 says "from 1t").
2. **The design's lead "A question about a tag: <name>. Factotum filed it as …"** follows the 2026-11-27 card: the project and "done <day>" are said, as for the other kinds; nothing read today is removed.
3. **The named rule (§4.8.8 (2))** is built as a reader tried after Review's table (as the 2026-11-27 length reader), plus one line in `_match` that skips named options; a fixed-word kind is refused bare by an explicit FIXED set, since a word the table takes only in some states (a Later, a session ask) would otherwise be shadowed silently.
4. **The first small rule goes live**: 1f shipped it inert; `right` / `not_right` synonyms hold yes and no words; 1f's pin moves.
5. **Option ids**: kinds are `kind:<key>`; nothing fits answers `none`, stored as the record `right` (the model's "nothing fits" was right). Keys read as words are taken beside names ("planning" for "Planning and strategy").
6. **"At most 2 among a sitting's ten"** is built as at most `tag_share` a day on Review, counting answers given on Review today, so an Apply in the middle of a sitting cannot let a third in.
7. **"At most 6 made a week"** is a rolling seven owner days; a candidate passed over by the cap is never asked.
8. **"Earlier wording of an entry's description" [Builder]** is read by the LIST version Check tags already stores; any change to that list (an accepted kind, a reworded description) makes earlier answers count for nothing.
9. **Which finished tasks**: the design says "a finished task that a run tagged"; built: done, not merge or undo closed, not a Canvas zero, closed within `keep_days`, its list tagged against today's version. A backfilled old task is not asked (Check tags covers it).
10. **"The screen never a task Review asked about"** needs a filter in `tagging._check_pool` (1b code), through `followups.tag_asked`, so the reader scan is unchanged.
11. **1b gaps this stage closes**: History and the tray drew a tag answer (Check tags') as "why it went: not sure"; the Stats tab's follow-up figure read a tag row's answer from the drop answers. Both fixed.
12. **1b's class test 5** forbids `followups.py` importing `tags`; its import half moves for that one file, on purpose.
13. **`review_mcp.GUIDE` is not edited** (the golden walk records it); the skill's paragraph carries the Claude app's part.
14. **The design's §4.8.6 "a task may have two kinds of question waiting"** is now possible (`took` and `tag` on one finished task): two items, by key.

## The lead's rulings on what the plan left open (2026-11-27)

1. **Old closes are not asked**: a task finished more than the keep days ago (a backfilled one above all) never gets a tag question; Check tags covers it.
2. **The list's version, not an entry's**: an answer counts toward proving a kind only while that list is unchanged since.
3. **The leads "no, it was …" and "not right, it was …"** are taken beside the design's four.
4. **T7 is run once**, at most $0.05.
5. **The filed kind is left out of the page's chips**; said by voice, it counts as Right.
6. **"What are the options" at a tag question is not built in 1t**: the kinds are listed after "not right".

Nothing needs the owner before the build. The deploy tells him the caps, the off line, and that a proven kind is not asked again.
