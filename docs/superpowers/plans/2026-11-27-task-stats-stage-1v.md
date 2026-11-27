# Task Stats, Stage 1v ("Stats by voice") Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** The owner can ask how his work went by voice, anywhere Talk is and in the middle of Review aloud, and hear Factotum's own sentences from the Stats tab's engine: a few fixed questions and their follow-ups answered at once and free ("how was my week", "how is my follow-through", "and last month", "split that by project"), any other wording answered through the assistant's model, which only chooses what is asked (`assistant_stats`) and never says a number; Talk and the stack on the Stats tab; a "How your work went" group in the voice guide.

**Architecture:** One new pure span reader, `dates.resolve_period`, beside Review's readers (which are not edited). One new module, `factotum/stats_voice.py`: an ask resolved in Python (figure, span, comparison span, split, project), stored in a new table `assistant_stats`, answered by `stats.read` once and `stats.compute` once or twice, worded by 1s's `stats_words.answer` (which gains a spoken span lead, a comparison, a project's row and, for `people`, at most two names). Three callers share it: the matcher's fast path (`match.STATS_ASKS`, `STATS_FOLLOW`, Ask kind `stats`) in Assist mode and in Review mode after Review's own table; the aloud-only tool `assistant_stats` (a tuple of its own, `STATS_TOOLS`), after whose answer the SERVER says the sentences and the model's later words stay unsaid; and nothing else. The page changes by the Talk tab list and one condition in Talk's start.

**Tech Stack:** Python 3, SQLite (WAL), FastAPI, plain JS in `factotum/web/app.js`, pytest with pytest-xdist, node for the page tests.

**Spec:** `docs/superpowers/specs/2026-11-25-task-stats-design.md` (binding for 1v: §9.1 whole, §4.7, §19's 1v entries, §20 "Stats by voice", §21 T5, §22's 1v rows, its rehearsal and "Required looks before 1v ships", §23 whole, §24 (b) 15, 16, 23 to 25, 30 and (c) 6, 13, 15, 19; decisions D20, D26, D28, D29). Research: `docs/superpowers/research/2026-11-25-task-stats/stats-by-voice.md` (round 1 §1 to §7 and §10; round 2 R2.2, R2.3, R2.4, which replace round 1 where they differ). What 1s built: `docs/conventions/stats.md` (rulings R5 to R8, the box's figure check) and `docs/OPEN_POINTS.md` "Known open points after task stats 1s". Where this plan and the spec differ: "Found in the spec".

**Ships:** the span reader and the file-only `stats.spans`; the spoken words for spans, comparisons, a project and two names; `stats_voice` and the table; the fixed questions and follow-ups in Talk and in Review aloud; `assistant_stats` in every session that may leave Review, in both modes; four prompt lines; the message's `stats` key; the guide's group; Talk and the stack on the Stats tab; the box's reply led by `said` (a 1s gap).

**Does not ship:** tags and their figures (1b: kinds, skills and signals keep answering "once your tasks are tagged"), the tag question (1t), the public page (2), the resume export (3); a person named in a question (`words.person`), splits by person, size or kind of proposal (see "Found in the spec" 5, 6); any Settings key; any new Claude run kind.

**Files that change:** `factotum/dates.py`, `definitions.py`, `stats.py` (one panel key), `stats_words.py`, `spoken.py` (new `st_v_…` keys only), `chat.py` (the box's lead), new `factotum/stats_voice.py`, `db.py` (one table), `__main__.py` (`_not_migrated`'s count), `aloud/report.py`, `aloud/match.py`, `aloud/state.py`, `aloud/assist.py`, `aloud/guide.py`, `aloud/assistant.py`, `mcp_server.py`, `prompts/assistant.md`, `web/app.js`, the three YAML files; tests named per task; the documents (Task 6).

**Untouched (protected):** `factotum/aloud/turns.py`, `factotum/walk.py` (imports no Review module), `review_pass.py`, `review_queue.py`, `review_decide.py`, `review_mcp.py`, `tray.py`, `followups.py`, `batches.py`; `tests/golden/*`, `tests/frozen/*`, `tests/js/*`, `tests/review_parity.py`, `tests/review_said.py`, `tests/test_review_said.py`, `tests/test_review_walk_parity.py`, `tests/test_golden_rerecording.py`, `tests/test_aloud_page.py`, `tests/test_catalogue.py`, `tests/test_aloud_assistant.py` (its `REQUIRED` lines), and `tests/test_assist_turn.py::test_review_mode_with_assist_ok_answers_the_said_scripts_words_as_today` and `tests/test_assist_match.py::test_a_review_only_session_takes_nothing_new` (both pass unedited).

## Global Constraints

- Work only in a NEW worktree `.worktrees/stats1v` on the branch `task-stats-1v`, made from `main` at `bba9b48` or later (Task 0). The main checkout is the LIVE system: never edit it, never run a command against its database, never start a server on port 8750. Every shell command starts with an explicit `cd` into the worktree. Never open, print or copy `.env` or `config/factotum.yaml`; tests read `tests/fixtures/factotum.fixture.yaml`.
- **No recorded answer of Review moves.** The protected files above are never edited and never re-recorded; a failing recording test is a fault in the code, fixed in the code. A session started for Review only (`assist_ok` 0) gets nothing new: its 31 tools (`ASSISTANT_TOOLS`), no stats row (`match_in` IS `match` there), its message unchanged. Review mode's message gains no key. In Review mode the stats rows are tried only after Review's own table answered "not understood", after the views and before the captures.
- **Nothing is read on the Review-only say's path.** `TYPED_STMTS` 265 and `VOICE_STMTS` 155 in `tests/test_assist_api.py` do not move; a builder who sees them move has put a read there and takes it out. `state_of` reads the stats flag only for a session with `assist_ok` 1.
- **Factotum says every number.** The model passes a figure and the owner's words and gets back keys and configured names only (never a count, a date, a rate or a person's name). Spans are said from the resolved dates, projects by their configured names, people from the database through `spoken.person` (an address alone is "someone") and marked as others' words. A model sentence in a turn that called `assistant_stats` that holds a number word, a digit, "percent", "half", "most of", "rate" or "on time" is never said.
- **The words (rule R8):** every figure and total a sentence says is a key the engine gave; the words never add. Counts, never a bare percentage; the two follow-through classes are two sentences, never added, "within a day" beside "on time" and never shed; full stops and commas only; at most sixty words aloud; no digit aloud but a year; no task's name aloud. No fixed word says "worked", "logged", "spent", "weekend", "day off", "working week", "blocked", "dependency" or "percent". Every new fixed sentence is given verbatim in this plan and lives in `spoken.TEMPLATES` (`st_v_…`) or `stats_words.SPAN_WORDS`, which the forbidden-words tests read.
- **The page:** new code outside the frozen controller names nothing of it and reads no `aloud.`; each new top-level function has its own `// ` line above it; never code after a `//` comment on a line. The two controller edits of Task 5 are declared in the net (`EQUIVALENT`), never silent.
- **Schema:** one additive table, `assistant_stats`, in `db.SCHEMA`; no column on any table (never on `aloud_sessions`, whose row the golden walk records whole); `PRAGMA user_version` stays 3; no backup step.
- **Config:** one file-only key, `stats.spans`, literal default `[]` in code and in the three YAML files (`config/factotum.example.yaml` with commented placeholders, `config/factotum.starter.yaml`, `tests/fixtures/factotum.fixture.yaml`). No Settings key.
- **Paid:** nothing paid runs by itself; no new run kind (the tool runs inside the `aloud_turn` run). Only the lead's T5 spends, at most $0.30, inside the owner's $1.25 for all stages ($0.2122 used: T6 $0.0785, T4 $0.1337).
- **Tests:** one plain test per behaviour; adversarial tests only where named (the Review path key for key, a model's number never said in Factotum's voice, a figure never invented). A builder runs only the files its task names, plainly: `cd /home/robert/factotum/.worktrees/stats1v && /home/robert/factotum/.venv/bin/python -m pytest <files> -q -p no:cacheprovider`. The whole suite is the lead's (Task 7), `-n 8`, output kept in a file, one look before it (`ps -eo pid,args | grep -E "[p]ython3? .*/pytest .* -n 8"`), never two at once. Never a `#` comment inside a continued line.
- Documents and any text holding backticks or `$( )` are written with Write or Edit, never a heredoc. Commit messages: one long plain sentence, a blank line, then exactly `Co-Authored-By: Claude Fable 5.1 <noreply@anthropic.com>` (CLAUDE.md's line). Commit by path. Never push.
- Lean regime: one builder per task, at the model the task names; one review at most, at the level named; ONE whole-stage reviewer and ONE fix pass (Task 7). Ledger: `.superpowers/sdd/2026-11-27-task-stats-1v/progress.md`.

## Order, cuts and pins

**Order.** Task 0; Task 1; Task 2; then Tasks 3 and 4 side by side (no shared file: Task 3 owns `match.py`, `state.py`, `assist.py`, `guide.py` and its tests; Task 4 owns `mcp_server.py`, `assistant.py`, `prompts/assistant.md` and its tests; a pin either finds in the other's files is reported, not edited); Task 5 any time after Task 0 (it shares no file with 1 to 4); Task 6 after all; Task 7 the lead's.

**The deploy cut.** Two safe parts. **Part A** = Tasks 1, 2, 3, 5 (+ Task 6's part-A sections): the fixed questions and follow-ups, free, in Talk and in Review aloud, Talk on the Stats tab, the box led by `said`. The owner hears "how was my week" answered at once; a question in his own words still goes to the model WITHOUT the stats tool, as today (it may count from `tasks_query` until Part B). **Part B** = Task 4 (+ T5): the tool, the server's sentences after it, the prompt's four lines, the message's `stats` key. Part A never registers `assistant_stats` (a tool with no `_after_tool` branch would tell the model "Factotum is saying the numbers" and nothing would be said). The lead decides at Task 7 step 1; recommended: one deploy if T5 passes, else Part A alone.

**Pins that move on purpose** (each named again in its task, the reason written beside it in the test):

| Pin | Where | Edit |
|---|---|---|
| The spoken span of `answer` | `tests/test_stats_words.py` line 101 (`"November first to November twenty-sixth."`) | `"So far this month."` (Task 1) |
| `_not_migrated`'s count | `factotum/__main__.py` `missing[:19]` and any test that pins the nineteen (`grep -rn "nineteen\|\[:19\]" tests/ factotum/__main__.py`) | 20, the comment naming 1v's table (Task 2) |
| `report.ASSISTANT_PRUNED` | `tests/test_assist_prune.py` and any exact pin of the keys | gains `"stats"` (Task 2) |
| `match.ASSIST_KINDS` | `tests/test_assist_step.py:527` | gains `"stats"` at the end (Task 3) |
| The one Review-mode matcher test | `tests/test_assist_match.py::test_review_mode_with_assist_ok_takes_session_mode_and_view_asks_only` | renamed `…_takes_session_mode_view_and_stats_asks_only`; gains three stats asks; keeps every negative (Task 3) |
| The guide's tables | `tests/test_voice_guide.py` `TABLES`, `PATTERN_TABLES` | gain `STATS_ASKS`, `STATS_FOLLOW` in the SAME commit as the tables (Task 3) |
| The longer aloud tool lists | `tests/test_handoff_surfaces.py:69`, `tests/test_handoff_draft.py:281`, and the exact pins in `tests/test_sources_session.py`, `tests/test_lookups.py`, `tests/test_mcp_aloud.py` (`grep -n "37\|ASSISTANT_TOOLS + " …`) | `ASSISTANT_TOOLS + STATS_TOOLS + OUTSIDE_TOOLS + HANDOFF_TOOLS`, 37 → 38; read each pin's session first: a Review-only pin of 31 never moves (Task 4) |
| The prompt's added lines | `tests/test_assist_assistant.py::test_the_prompt_ends_a_turn_with_no_text_after_a_view` | the four lines join its list; `len(old) + 9` → `+ 13` (Task 4) |
| The Assist message's keys | `tests/test_assist_assistant.py:223` | gains `"stats"` (Task 4) |
| Talk's tabs | `tests/test_settings_nav.py:55`; `tests/test_assist_page.py` lines 140 to 142 and 938 | `stats` among the tabs WITH Talk and the stack (Task 5) |
| The net | `tests/test_aloud_page_parity.py` `EQUIVALENT` | two entries (Task 5) |

**Pins that must not move:** everything under "Untouched"; the Review-only 31; `TYPED_STMTS`, `VOICE_STMTS`; the connector's and the skill's `tools/list` (`tests/test_assist_schema.py`, byte for byte as 1s left it); `REVIEW_LABELS`, `REVIEW_ORDER`; every `REQUIRED` and `NEW_RULES` prompt line; `user_version` 3.

---

### Task 0: The worktree and the ledger (the lead's)

- [ ] `git -C /home/robert/factotum worktree add .worktrees/stats1v -b task-stats-1v main`; record the base commit in the ledger.
- [ ] One look that these exist as named: `stats.run`, `read`, `compute`, `FIGURES`, `SPLITS`, `TAG_SPLITS`, `_people`, `_name_of`; `stats_words.answer`, `_span`, `_split_rows`, `_fit`, `FIGURE_PANELS`, `SPLIT_FIGURES`, `fill`, `day`; `definitions.period_range`, `before_range`, `week_start`, `_key_of`, `PERIODS`; `mcp_server.aloud_names`, `_offered`, `ALOUD_RECORDS`, `ASSIST_ONLY`, `assistant_view`, `_landed`; `assistant.Assistant._after_tool`, `_model_sentence`, `_release`, `_record`, `_server_sentences`, `_item_question`; `assist.review_row`, `LEFT_OVER`, `_view`; `match._assist_rows`, `_slot`, `ASSIST_KINDS`; `state.MatchState`, `state_of`; `guide.GROUPS`, `build_entries`, `_states`, `MODEL_ENTRIES`; `report.prune_assistant`; `app.js` `ALOUD_TALK_TABS` (line 119), `aloudTalk`.

---

### Task 1: The span reader and the spoken words

Builder: **Opus** (what is said aloud about him; dates at the edges). Review: **one reviewer (opus)**, for three things: the reader refuses every follow-up answer word and every span ahead; no sentence adds (R8) and no digit is said but a year; the 1s page, box and command words are unchanged but for the one span pin. Read first: `docs/conventions/stats.md`, `docs/conventions/voice.md` (the matcher bullets).

**Files:** Modify `factotum/dates.py`, `definitions.py`, `stats.py` (`_people` only), `stats_words.py`, `spoken.py` (`TEMPLATES` gains the keys below and nothing else), `chat.py` (the box's lead), the three YAML files. Create `tests/test_period_reader.py`, `tests/test_stats_voice_words.py`. Edit `tests/test_stats_words.py` (line 101 only), `tests/test_stats_definitions.py` (`FILE_ONLY` gains `stats.spans`).

**Interfaces:**

```python
# dates.py (pure; imports nothing of Factotum's)
@dataclass(frozen=True)
class Span:
    period: str            # an id of definitions.PERIODS: this_week, last_week, this_month, last_month, last_12_months, all, custom
    frm: date | None       # None only for all time
    to: date               # never after today
NamedSpan = tuple[frozenset[str], date, date]          # (the heard keys, start, end), from definitions.named_spans
def resolve_period(text, today: date, *, week_start: int = 0, spans: tuple[NamedSpan, ...] = ()) -> Span | str | None
    # a Span; the string "future" for a span wholly after today; None for anything it cannot read. Never raises.

# definitions.py
SPANS: list = []                                         # the file-only stats.spans, literal default
def named_spans(cfg) -> tuple[NamedSpan, ...]            # {name, heard_as: [..], start, end} entries; a bad entry is skipped
```

- `resolve_period` reads ONE whole utterance (lower case, punctuation off, spaces collapsed, one lead word off: `in`, `during`, `for`, `over`), and only these forms: `today`, `yesterday` (custom, one day); `this week` (this_week), `last week` (last_week), `the week before` / `the week before last` (custom: the seven days before last week); `this month` (this_month), `last month` (last_month); a month name or its three-letter form alone (the most recent such month whose first day is on or before today: whole, or to today when it is this month) or with a year (`october 2025`); `this year` (custom, 1 January to today), `last year` (custom, the whole year); `the last N days | weeks | months` and `the past N …` (N in digits or `dates._NUM_WORDS` words, at least 1; at most 366 days, 52 weeks, 24 months; `the last twelve months` and `the last 12 months` are `last_12_months`; weeks are 7N days to today; months start the day after the same day N months back, clamped to the month's end); `since <weekday>` (the most recent such day on or before today, today on that day) and `since <month>` (its 1st, the most recent on or before today); `all time` and `ever` (all); a named span's name or `heard_as` (normalised the same way, `the` optional). Weeks begin on `week_start`; nothing knows a working week. A span running past today is cut at today; one wholly after today is `"future"`. `resolve_spoken`, `resolve_window` and `views._back_window` are NOT edited.
- `named_spans`: `stats.spans` entries `{name: str, heard_as: [str], start: YYYY-MM-DD, end: YYYY-MM-DD}`; start after end, a bad day or a name of no letters skips the entry; a key two entries share is dropped.

```python
# stats.py, `_people`: one more key, nothing else changes
wait_rows=[{"name": _name_of(p), "tasks": n, "open": m}, ...]   # the four people with most counted touched tasks waiting on them
                                                                 # (`waiting_on`, stripped), most first, then by name

# stats_words.py
SPAN_WORDS = {"this_week": "this week", "last_week": "last week", "today": "today", "yesterday": "yesterday", "this_year": "this year"}
COMPARE_FIGURES = ("flow", "finished", "follow_through")          # the figures a comparison is said for (R8: totals the engine gives)
PROJECT_FIGURES = ("flow", "finished", "follow_through", "went_past", "turnaround")
def said_span(result: dict, today: date) -> str          # the spoken lead, from the resolved dates (below)
def span_name(frm: date | None, to: date, today: date) -> str     # a span as a noun, for "{a}, against {b}."
def answer(result, figure, today, *, split="none", top=3, against: dict | None = None, project: str | None = None) -> dict
    # as 1s's, plus: the lead is said_span (aloud only; `page` and `request` keep `_span`); "others": bool in the answer;
    # refused also "compare" (a figure not in COMPARE_FIGURES) and "project" (a figure not in PROJECT_FIGURES)
```

- `said_span`, first that applies: all time → `st_span_all` (1s); one day: today `st_v_today`, yesterday `st_v_yesterday`, else `st_span_one`; to today from the 1st of this month → `st_v_month_so_far`; to today from 1 January → `st_v_year_so_far`; a whole calendar month → `st_v_month` (`{month}` the month's name, with the year in digits when it is not today's year); a whole year → `st_v_year`; to today from a day under seven days back → `st_v_since` (`{weekday}` that day's name); to today otherwise → `st_v_since_day`; `params.period == "last_week"` → `st_v_last_week`; else `st_span` (1s).
- `span_name`: a whole month or this month so far → the month's name (year when not today's); this week → `SPAN_WORDS["this_week"]`; last week, today, yesterday, this year likewise; a whole year → the year; else `"{from} to {to}"` in `day()`'s spoken words.
- `against` (a second engine result for the comparison span, same params otherwise): the lead is `st_v_against` with `a = span_name(A)`, `b = span_name(B)`, first letter capitalised. `flow`: core `[lead, st_v_finished_vs]`, extra `[st_v_came_vs, st_v_dropped_vs]`; `finished`: core `[lead, st_v_finished_vs]`, extra `[st_v_dropped_vs]`; `follow_through`: core `[lead, out, own]` where `out` is `st_v_out_vs` (`a` on_time, `b` resolved, `c` within_day of A; `d`, `e`, `f` of B) or `st_v_out_vs_none` when either `resolved` is 0, and `own` likewise. The era note and `_fit`'s shedding as in 1s; shedding never takes the lead, the first fact or either class.
- `project` (result computed with `split: "project"`): core `[said_span, the row of that key]`, the row built as `_split_rows` builds a row (a helper `_split_row(figure, p, key, …)` that `_split_rows` also uses, so the two never differ); no row for the key → `st_v_project_none`.
- `people`: after 1s's `st_people`, the names sentence from `wait_rows`: `st_v_wait_two` (`a`, `b` the first two) or `st_v_wait_one`; each name through `spoken.person(name) or T["someone"]`; `others: True` whenever a name is said. At most two names, in this figure only (D26).
- `spoken.TEMPLATES` additions, verbatim (the planner's wording; a test first asserts none existed before):

| Key | Words |
|---|---|
| `st_v_today` | "Today." |
| `st_v_yesterday` | "Yesterday." |
| `st_v_since` | "Since {weekday}." |
| `st_v_since_day` | "Since {day}." |
| `st_v_month_so_far` | "So far this month." |
| `st_v_month` | "In {month}." |
| `st_v_year_so_far` | "So far this year." |
| `st_v_year` | "In {year}." |
| `st_v_last_week` | "Last week, {from} to {to}." |
| `st_v_against` | "{a}, against {b}." |
| `st_v_finished_vs` | "You finished {a}, against {b}." |
| `st_v_came_vs` | "{a} came in, against {b}." |
| `st_v_dropped_vs` | "You dropped {a}, against {b}." |
| `st_v_out_vs` | "Outside deadlines, {a} of {b} on time and {c} within a day, against {d} of {e} and {f}." |
| `st_v_own_vs` | "Your own commitments, {a} of {b} on time and {c} within a day, against {d} of {e} and {f}." |
| `st_v_out_vs_none` | "Outside deadlines, nothing came due in one of the two." |
| `st_v_own_vs_none` | "Your own commitments, nothing came due in one of the two." |
| `st_v_project_none` | "Nothing for {project} in this period." |
| `st_v_wait_one` | "You wait most on {a}." |
| `st_v_wait_two` | "You wait most on {a} and {b}." |
| `st_v_no_split` | "That one has no split by project. More on the Stats tab." |
| `st_v_no_compare` | "Only finished work and follow-through are compared by voice. More on the Stats tab." |

- **The box led by `said`** (the 1s open point): in `chat.turn` for a thread of origin `stats` whose reply passed the figure check, when the run's last `tasks_stats` call with a `figure` returned a `said` text and the stored reply does not already begin with it, the stored reply is that text, a blank line, then the reply. A withheld reply is as 1s made it.

- [ ] **Step 1: Write the failing tests.** `tests/test_period_reader.py` (today Thursday 2026-11-26, `week_start` 0): `test_each_form_of_the_reader` (a table, one row per form above, with N in digits and words, `october 2025`, `december` → 2025-12-01 to 2025-12-31, `since monday` on a Monday is that day, `the last twelve months` → `last_12_months`, a named span `this semester` with `heard_as: [the term]`); `test_a_span_is_cut_at_today_and_one_ahead_is_future` (`this year` to today; `december 2026`, a named span starting next week → `"future"`); `test_the_three_meanings_of_this_week_stay_apart` (`resolve_period("this week")` is 11-23 to 11-26; `resolve_window("this week", today)` and `views._back_window`'s answer are what they were, asserted against literal values taken from the code at `bba9b48`); `test_the_reader_reads_no_follow_up_answer` (every phrase of `match.SYNONYMS`, every `o_` template of `followups.ANSWERS`' options, "a few days", "about a week", "right", "not needed any more", "skip", "not sure", and every option word of `tests/test_aloud_match.py`'s corpus → None); `test_week_start_sunday`; `test_named_spans_skip_bad_entries`. `tests/test_stats_voice_words.py` on `tests/stats_world.py`: `test_the_spoken_lead_says_the_resolved_dates` (each `said_span` branch); `test_a_comparison_says_both_with_against` (flow, finished, follow_through on two custom months; "against" in each fact; no "more", "fewer", "better"; `went_past` refused `compare`); `test_a_projects_row_equals_its_split_row`; `test_people_says_at_most_two_names_marked_as_others` (an address alone is "someone"; no name in any other figure's answer); `test_the_new_words_pass_the_checks` (spoken checks, forbidden words, no "percent", sixty words at most for every figure with and without a comparison); `test_the_box_is_led_by_said` (a stand-in run: the stored reply begins with the call's `said`; a withheld reply unchanged).
- [ ] **Step 2: Implement; run** `tests/test_period_reader.py tests/test_stats_voice_words.py tests/test_stats_words.py tests/test_stats_engine.py tests/test_stats_surfaces.py tests/test_stats_definitions.py tests/test_spoken.py tests/test_spoken_views.py tests/test_stage3.py tests/test_search.py tests/test_search_edit_chat.py`.
- [ ] **Step 3: Commit.**

---

### Task 2: The ask, its table and its prune

Builder: **Opus** (the one function three callers share; what the model is handed). Review: **light: the lead reads the diff** (pure functions and one table, covered by Task 3's and Task 4's reviews). Read first: `docs/conventions/stats.md`, `docs/conventions/core.md` (schema, `log_run`), `docs/conventions/assistant.md` (pruning).

**Files:** Create `factotum/stats_voice.py`, `tests/test_stats_voice.py`. Modify `factotum/db.py` (`SCHEMA`), `__main__.py` (`_not_migrated`: `missing[:20]`, the comment "a bb3ab54 file's nine tables, stage 1a's eight, stage 1v's assistant_stats, then chat_messages.about and aloud_sessions.mode"), `aloud/report.py`.

```sql
CREATE TABLE IF NOT EXISTS assistant_stats (id INTEGER PRIMARY KEY, session_id INTEGER NOT NULL, seq INTEGER NOT NULL,
    by TEXT NOT NULL, ask_json TEXT NOT NULL, at TEXT NOT NULL);       -- by: fast | model; never a number, never a person's name
CREATE INDEX IF NOT EXISTS assistant_stats_session ON assistant_stats (session_id, seq);
```

```python
# stats_voice.py
DEFAULT_SPAN = {"flow": "this_week", "finished": "this_week"}    # every other figure: this_month (spec §9.1.2)
WORD_MAX = 80
PROBLEMS = ("no_period", "future", "not_a_stat", "which_project", "no_project", "split", "compare", "project")
FOLLOWS = ("span", "compare", "split_project")
@dataclass(frozen=True)
class StatsAsk:
    figure: str; period: str; frm: str | None; to: str | None            # the span, as engine params (ISO days for custom)
    against: tuple[str | None, str] | None                               # the comparison span (from, to), or None
    split: str; project: str | None; top: int
def resolve(cfg, today, figure, words: dict | None = None, split: str = "none", top: int = 3) -> tuple[StatsAsk | None, dict | None]
def follow(cfg, today, last: StatsAsk, what: str, span_words: str | None = None) -> tuple[StatsAsk | None, dict | None]
def understood(a: StatsAsk) -> dict        # {figure, period, compare: bool, split, project}: ids and configured names only
def to_json(a) -> str; def from_json(s) -> StatsAsk | None
def store(w, session_id: int, seq: int, by: str, a: StatsAsk) -> None   # one INSERT, no commit
def last(conn, session_id: int) -> StatsAsk | None                      # the session's newest row's ask
def just_answered(conn, session_id: int) -> bool    # the session's newest answered turn (how not in hearing, noise, dropped,
                                                    # not_understood) is the seq of its newest assistant_stats row; ONE statement
def answer(cfg, today, a: StatsAsk, db_path) -> dict   # opens a query_only connection of its own, stats.read once, compute for the
                                                      # span (and the comparison), stats_words.answer; closes it; never writes
```

- `resolve`: `figure` must be in `stats.FIGURES` (else `not_a_stat`). `words` keys `period`, `compare`, `project` only; each a stripped string of 1 to 80 characters with no id-like text (`mcp_server._ID_IN_WORDS`' pattern, copied as a module constant so this module imports no server code), else `not_a_stat`. `period` through `dates.resolve_period(…, week_start=definitions.week_start(cfg), spans=definitions.named_spans(cfg))`: `"future"` → `future`, None → `no_period`; absent → `DEFAULT_SPAN` or this month. `compare`: the word `before` is `definitions.before_range` of the span; anything else read as `period` is; a comparison for a figure not in `stats_words.COMPARE_FIGURES` → `compare`. `project`: `views._pick(words, views._projects(cfg))`: one name taken; two → `which_project` with `candidates` (the configured names, at most two); none → `no_project`; a project for a figure not in `PROJECT_FIGURES` → `project` (the ask then has `split: "project"`). `split` must be in `stats.SPLITS + stats.TAG_SPLITS`; a split the figure does not take (`stats_words.SPLIT_FIGURES`, and `effort` only with project) → `split`. A tag figure or a tag split resolves (it is SAID as `st_tags_later`). `top` 1 to 3, else 3.
- `follow`: `span` → the last ask with the new span; `compare` → the last ask with that span as `against` (refused `compare` as above); `split_project` → the last ask with `split: "project"` (refused `split` as above).
- `answer`: params `{period, from, to, split, figure}` for A (custom from/to only for custom); with `against`, the same params with `period: "custom"` and B's days. Returns `stats_words.answer`'s dict; a refused one is never stored by a caller.
- `report.ASSISTANT_PRUNED` gains `"stats"`: `prune_assistant` deletes `assistant_stats` rows of the sessions that ended before the cut (`_OLD`), in its one write.

- [ ] **Step 1: Write the failing tests** in `tests/test_stats_voice.py`: `test_resolve_reads_every_word_in_python` (a span, a comparison by month and by `before`, a project by name and alias, the defaults per figure); `test_resolve_refuses_and_names_the_problem` (each `PROBLEMS` code; two projects give both names; an id-like word; 81 characters); `test_follow_builds_on_the_last_ask`; `test_the_stored_ask_holds_no_number_and_no_name` (`ask_json` of every figure's ask: keys and ISO days only, no count, no person); `test_just_answered_is_one_statement` (a stats turn newest: True; a matched view after it: False; a noise turn between: still True); `test_answer_writes_nothing_and_equals_the_words` (the database's `total_changes` unchanged; the text equals `stats_words.answer` on `stats.run` of the same params); `test_the_table_is_pruned_with_the_session` (an ended session's rows go; a live one's stay); `test_not_migrated_names_the_new_table`.
- [ ] **Step 2: Implement; run** `tests/test_stats_voice.py tests/test_assist_prune.py tests/test_stats_schema.py tests/test_outside_schema.py tests/test_handoff_schema.py tests/test_holding_cards.py tests/test_stage3_review_tools.py`.
- [ ] **Step 3: Commit.**

---

### Task 3: The fixed questions and follow-ups, in Talk and in Review aloud, and the guide's group

Builder: **Opus** (the matcher and Review's path). Review: **one reviewer (opus)**, for three things: no word Review's table takes today is taken by a stats row (the said and golden scripts, the follow-up answers); a Review-only session takes nothing new; in Review mode the item, the cursor and the mode do not move and the item's question follows the numbers. Read first: `docs/conventions/voice.md`, `assistant.md`, `review.md`.

**Files:** Modify `factotum/aloud/match.py`, `state.py`, `assist.py`, `guide.py`. Create `tests/test_stats_voice_fast.py`. Edit `tests/test_assist_match.py` (the one rename), `tests/test_assist_step.py` (`ASSIST_KINDS`), `tests/test_voice_guide.py` (`TABLES`, `PATTERN_TABLES`, and the Review-mode run below).

```python
# match.py
ASSIST_KINDS = (..., "capture", "stats")
# whole utterances, normalised; value (figure, the span words when the question names none, else None)
STATS_ASKS = {
    "how was my week": ("flow", "this week"), "how was my month": ("flow", "this month"), "how was <span>": ("flow", None),
    "how many did i finish": ("finished", None), "how many did i finish <span>": ("finished", None),
    "what did i work on": ("effort", None), "what did i work on <span>": ("effort", None),
    "how is my follow through": ("follow_through", None), "hows my follow through": ("follow_through", None),
    "how am i doing on deadlines": ("follow_through", None), "how did i do on deadlines <span>": ("follow_through", None),
}
# tried only while state.stats (a stats answer was the session's newest answered turn)
STATS_FOLLOW = {"and <span>": "span", "what about <span>": "span", "compared with <span>": "compare",
                "split that by project": "split_project"}
# Ask gains: span: str | None = None   (the span words as said, normalised; read again by the caller)
# _slot("span", s, st, …): {"span": s} when dates.resolve_period(s, today, week_start=st.week_start, spans=st.spans) is a Span
#   (never "future", never None)

# state.py: MatchState gains, after `finding`, with defaults
stats: bool = False                     # stats_voice.just_answered, read ONLY when assist_ok (both modes)
week_start: int = 0                     # definitions.week_start(cfg); no SQL
spans: tuple = ()                       # definitions.named_spans(cfg); no SQL
```

- **Order in `_assist_rows`.** Assist mode: question and card, session asks, then `_stats_follow` (only while `st.stats`), then references, changes, walks, views, then `_stats_ask`, then captures. Review mode (`review=True`, reached only after Review's own table answered nothing): session asks, views, `_stats_ask`, `_stats_follow` (while `st.stats`), captures. So "what about this week" right after a stats answer is the stats span in Assist mode, and the list's window otherwise. `_loose_assist_ok` takes kind `stats` (it only reads).
- **Assist mode, `assist._stats(T, m, loose)`** (in the kind table beside `_view_ask`): `stats_voice.resolve` (a STATS_ASKS row: its figure, `{"period": m.span or the row's span words}` or none) or `stats_voice.follow` on `stats_voice.last(T.reader, T.sid)`; a refusal: `split` → `st_v_no_split`, `compare` → `st_v_no_compare` (a fixed row can give no other); else `stats_voice.answer(…)`, then one guarded write `with T.write(front=None) as w: stats_voice.store(w, T.sid, T.seq, "fast", a)` (a drop as `_view` handles one), then `out.reply = answer["say"]`, `out.others = answer["others"]`, `out.set("matched", "stats")`. No list, no focus moved, no tray row.
- **Review mode, `assist.review_row`:** `LEFT_OVER` gains `"stats"`; the branch does the same with Review's guard (no front), then appends the item's own question: when the front is an undecided item, `review_mcp.speakable(entry["spoken"]["question"], clips.MAX_CHARS, today)` from `review_pass.entry(T.reader, cfg, today, key)` (nothing at a checkpoint or the end). The session stays in Review mode; no pass call, no walk, no focus.
- **The guide.** `GROUPS` gains `"stats"` after `"lists"`. `WORDS` gains, verbatim (the planner's wording): `t_stats` "How your work went"; `w_stats` "Anywhere with Talk, and while Review aloud reads."; `d_st_week` "This week so far: what came in, finished and dropped."; `d_st_month` "The same for this month."; `d_st_span` "The same for any span, like last month or October."; `d_st_finished` "What you finished."; `d_st_effort` "Where estimated effort went, by project."; `d_st_follow` "Outside deadlines and your own commitments, on time."; `d_st_follow_span` "The same for a span."; `d_st_and` "Right after an answer, the same for another span."; `d_st_compare` "Right after an answer, set against another span."; `d_st_split` "Right after an answer, by project."; `m_st_compare` "Two months side by side, through Claude."; `m_st_slipped` "Which project slipped most, through Claude.". Entries read every phrase from the tables by key (`_take`, `_fill` with span `last month`); `MODEL_ENTRIES` gain "how did November compare with October" and "which project slipped most". `_states` gains `"review item assist"` (Review mode, `assist_ok` True, the item's options), `"stats just said"` (Assist, `stats=True`) and `"review stats just said"`.

- [ ] **Step 1: Write the failing tests** in `tests/test_stats_voice_fast.py` (a world from `tests/stats_world.py` with a session; typed turns through `core.turn`):
  - `test_each_fixed_question_is_answered_in_talk` (each STATS_ASKS row: how `matched`, what `stats`, the reply equals `stats_voice.answer` of the resolved ask, one `assistant_stats` row `by` fast; no list, no focus, no tray row).
  - `test_in_review_aloud_the_numbers_then_the_items_question` (Review mode, `assist_ok` 1, an item in front: "how was my week" → the sentences, then the item's question; mode `review`, the pass cursor and the item in front unchanged; a standing "Drop it? Yes or no." is gone after it, as today).
  - `test_a_review_only_session_takes_nothing_new_for_stats` (every STATS_ASKS and follow phrase in an `assist_ok` 0 session answers as `turns.take` does).
  - `test_review_takes_its_own_words_first` (ADVERSARIAL, the Review path key for key: every line of the said recording's script (`test_assist_turn._said_script_words`' reading of `tests/review_said.py`) and every typed or spoken line of the golden walk's script (read from `tests/review_parity.py`'s source the same way), through `match.match_in` in a Review-mode state with `assist_ok` True, with `stats` True and False, and in an Assist state with `stats` True: no Ask of kind `stats`; and every follow-up answer word of 1f in both modes: no stats row).
  - `test_what_about_this_week_has_two_readings` (Assist, a list heard: with `stats` True → a stats follow; with False → the reference `what_about`).
  - `test_follow_ups_build_on_the_last_ask` ("and last month", "compared with October", "split that by project" after "how was my week"; "split that by project" after "what did I work on" says `st_v_no_split`; "and after that" with a list heard is still the reference, because "after that" is no span).
  - `test_the_stats_flag_costs_a_review_only_say_nothing` (`state_of` for an `assist_ok` 0 session makes no statement it made at `bba9b48`; one more for an `assist_ok` 1 session; `tests/test_assist_match.py::test_state_of_reads_only`'s bound still holds).
  - The pins: the rename in `tests/test_assist_match.py` (gains `how was my week`, `how is my follow through`, `how many did i finish in october` as stats asks; keeps every negative); `ASSIST_KINDS`; `tests/test_voice_guide.py`'s `TABLES` and `PATTERN_TABLES` gain the two tables, and `test_every_listed_phrase_is_taken_by_the_real_matcher` also runs each `stats` group entry in `"review item assist"` (fixed asks) or `"review stats just said"` (follows) with the same expectation.
- [ ] **Step 2: Implement; run** `tests/test_stats_voice_fast.py tests/test_assist_match.py tests/test_assist_step.py tests/test_voice_guide.py tests/test_voice_guide_page.py tests/test_assist_turn.py tests/test_assist_api.py tests/test_assist_add.py tests/test_aloud_match.py tests/test_catalogue.py tests/test_review_followups_voice.py tests/test_review_said.py tests/test_review_walk_parity.py`.
- [ ] **Step 3: Commit** (the tables and the guide's tables in this one commit).

---

### Task 4: The tool, the server's sentences after it, and the prompt

Builder: **Opus** (the model's path and what is said in the server's voice). Review: **one reviewer (opus)**, for three things: the model is handed no number and nothing it writes after the call, nor a number sentence before it, is said; the Review-only 31 and the connector's and the skill's lists do not move; a stats turn in Review mode is recorded in the session's thread only and ends with the item's question. Read first: `docs/conventions/assistant.md`, `voice.md`.

**Files:** Modify `factotum/mcp_server.py`, `aloud/assistant.py`, `prompts/assistant.md`. Create `tests/test_stats_voice_model.py`. Edit the pins of the table (tool lists, prompt count, message keys).

```python
# mcp_server.py
STATS_TOOLS = ("assistant_stats",)                       # NOT in ASSISTANT_TOOLS: a Review-only session keeps its 31
@tool("assistant_stats", _STATS_DESC,
      {"figure": {"type": "string", "enum": list(_stats.FIGURES)},
       "words": {"type": "object", "additionalProperties": False,
                 "properties": {"period": {"type": "string", "maxLength": 80}, "compare": {"type": "string", "maxLength": 80},
                                "project": {"type": "string", "maxLength": 80}}},
       "split": {"type": "string", "enum": ["none", "project", "area", "source", "type", "skill", "signal"]},
       "top": {"type": "integer", "minimum": 1, "maximum": 3}}, ["figure"],
      skill_only=True, assistant_only=True, annotations=WRITES)
def assistant_stats(ctx, args) -> dict
# {"status": "said", "understood": stats_voice.understood(a), "say": ASSISTANT_SAID["stats_said"]}
# {"status": "refused", "problem": code, "candidates": [..]?}            (candidates: configured project names)
```

- **The tool:** arguments checked whole as `assistant_view` checks its own (anything else is `ToolError(ASSISTANT_SAID["not_a_stat"])`); `_assist_row(ctx)` must have `assist_ok` 1 (else `review_only`), in EITHER mode; one per Claude turn with `assistant_view` (`claude_viewed == seq` → `one_view`), read before and again inside the write; `stats_voice.resolve`; a refusal returns at once; else in `_rv._tx(ctx)`: the guard, `UPDATE aloud_sessions SET claude_viewed = seq WHERE id = ? AND claude_seq = seq`, `stats_voice.store(w, sid, seq, "model", a)`. Nothing else is written; the engine is not read here.
- `ASSISTANT_SAID` gains (planner's wording): `stats_said` "Factotum is saying the numbers to the owner now. Write nothing more this turn."; `not_a_stat` "That is not a statistics question Factotum can read. Nothing was said." `_STATS_DESC`, verbatim: "Say how the owner's work went, in Factotum's own sentences. `figure` is what he asked about: flow (came in, finished, dropped, open now), finished, follow_through (outside deadlines and his own commitments, on time), went_past, effort (where estimated effort went), meetings, kinds, skills, signals, goals (multi-step work), sources, turnaround (days from asked to finished), reviews, people, estimates (his time answers), proposed (what Claude proposed). `words` only as the owner said them: period (\"last month\", \"October\", \"since Monday\"), compare (another span, or before), project; each at most 80 characters. `split` by project, area or source; `top` 1 to 3 rows of a split. Never a number, a count, a task or an id: Factotum works everything out and says it. One list or one statistics answer per turn. The answer's `status` is said (write nothing more this turn) or refused with its `problem` and, for a project heard two ways, `candidates` to ask the owner about. Not in a session started for Review only. " + `_rv.DATA`.
- Registration: `ASSIST_ONLY` gains the name; `ALOUD_DESC` gains `_STATS_DESC`; `ALOUD_RECORDS["assistant_stats"] = Record(lambda r: [], False, "view", "statistics", ref=lambda a, r: a.get("figure") if isinstance(a.get("figure"), str) else None)`; the import-time assert names `STATS_TOOLS`; `_landed` takes status `said`; `_offered`'s gate tuple and `dispatch`'s aloud `tools/list` become `ASSISTANT_TOOLS + STATS_TOOLS + OUTSIDE_TOOLS + HANDOFF_TOOLS`; `aloud_names` adds `STATS_TOOLS` first for every `assist_ok` session, with no switch.
- **The server's side, `Assistant._after_tool`:** a branch for `assistant_stats` read as the result of ITS call: any status sets `t.stats_called = True`; `said` → `t.after_view = True`, `self._release(t, conn)`, then `_say_stats`: the row of `assistant_stats` for (session, `t.seq`, by `model`), believed only while `claude_seq` and `claude_viewed` are `t.seq`; `stats_voice.answer(cfg, t.today, ask, self.db)`; each sentence `self._say(t, s, conn, "server")` and onto the card; `others` marks `t.others` and the reply; any exception one stderr line with its type, the turn goes on (as `_say_view`).
- **The model's numbers (§9.1.4):** `STATS_NUMBER_RE = re.compile(r"(?i)\b(?:\d|zero|two|three|four|five|six|seven|eight|nine|ten|eleven|twelve|thirteen|fourteen|fifteen|sixteen|seventeen|eighteen|nineteen|twenty|thirty|forty|fifty|sixty|seventy|eighty|ninety|hundred|thousand|dozen|percent|per cent|half|most of|rate|on time)\b")` ("one" is left out: "which one", "this one"). In a session with `assist_ok`, in either mode, `_model_sentence` HOLDS (`t.held`) a sentence that matches, and every later sentence of that turn (order kept); `_release` drops a held matching sentence when `t.stats_called` (never said, never on the card), and otherwise treats it as today. A turn that never calls the tool says the same words in the same order, at its end.
- **Recorded in the session's thread only:** in `_record`, `thread = self._thread(w, t) if ran and t.mode != "assist" and not t.stats_called else None`. The Review-mode item's question after the numbers is `_server_sentences`' existing tail (unchanged).
- **The Assist message** gains `stats`: `stats_voice.understood(last)` of the session's newest row, or null. Review mode's message gains nothing.
- **The prompt**, four lines, verbatim (the planner's wording), placed right after the line "After `assistant_view` answers listed or none, …" (the pinned pair stays adjacent):
  1. "Unless the message's `mode` is review_only, for a question about how the owner's work went (what came in, what he finished or dropped, follow-through, what went past its day, effort, meetings, sources, days to finish, reviews, people, his estimates, what Claude proposed) call `assistant_stats` with the `figure` and his own words for the span, a comparison and a project: say at most one sentence before it and nothing after."
  2. "After `assistant_stats` answers said, end your turn without writing any text: Factotum says the numbers. When it answers refused, say in one sentence with no number in it what it could not tell, or ask him which of its `candidates` he meant."
  3. "For a question about how his work went never count, add up, or give a share or a percentage yourself, from any tool's answer: only `assistant_stats` answers it."
  4. "When the message's `mode` is review_only, never call `assistant_stats`: say in one sentence that the Stats tab has his statistics."

- [ ] **Step 1: Write the failing tests** in `tests/test_stats_voice_model.py` (stand-in model events, as `tests/test_assist_assistant.py` plays them):
  - `test_the_tool_hands_the_model_no_number` (said: `understood` holds ids and configured names only, no digit in the whole answer; a refusal per problem; two projects give both names; an id-like word refused; a second call in the turn, or after a view, `one_view`; writes only `claude_viewed` and one row; its `Record` exists and a failed record hands the model nothing).
  - `test_who_has_the_tool` (Review-only: exactly the 31 and `assistant_stats` refused `review_only`; `assist_ok` 1 in Review mode and in Assist mode: 38 with web lookups and hand-offs on, `ASSISTANT_TOOLS + STATS_TOOLS + …` order; the connector's and the skill's `tools/list` unchanged: `tests/test_assist_schema.py` runs green unedited).
  - `test_factotum_says_the_numbers_and_the_model_nothing_after` (ADVERSARIAL: a stand-in that writes "Let me look.", calls the tool, then "That's 82 percent." and "Mostly coursework this month.": said = the first, then exactly `stats_voice.answer`'s sentences; the two after are not said and not on the card as said).
  - `test_a_number_before_the_call_or_after_a_refusal_is_never_said` (ADVERSARIAL: "You finished about forty." before the call → not said; after a refusal "I can't tell which days this semester covers." is said and "That was 14 tasks." is not; a turn with no stats call saying "Two tasks wait on her." still says it, at the turn's end).
  - `test_in_review_mode_the_items_question_follows_and_the_card_gets_nothing` (Review mode, `assist_ok` 1: the sentences, then the item's question; mode `review`; no message on the card's conversation; the exchange in the session's thread).
  - The pins of the table: the tool lists (each pin's session read first), the prompt's list and count (`+ 13`), the message's keys; `tests/test_aloud_assistant.py`'s `REQUIRED` and `NEW_RULES` unchanged.
- [ ] **Step 2: Implement; run** `tests/test_stats_voice_model.py tests/test_assist_assistant.py tests/test_aloud_assistant.py tests/test_mcp_aloud.py tests/test_mcp_assist.py tests/test_assist_schema.py tests/test_sources_session.py tests/test_handoff_draft.py tests/test_handoff_surfaces.py tests/test_lookups.py tests/test_findings.py tests/test_assist_turn.py tests/test_review_said.py tests/test_stage4_agent.py`.
- [ ] **Step 3: Commit.**

---

### Task 5: Talk and the stack on the Stats tab

Builder: **Opus** (the frozen controller's net). Review: **light: the lead reads the diff**, then the lead's looks (Task 7). Read first: `docs/conventions/page.md` (the frozen controller, `GLUE_EDITS`, the parity net), `assistant.md` (the MODE rule).

**Files:** Modify `factotum/web/app.js` (two controller lines). Create `tests/test_stats_talk_page.py` (node, programs on stdin through `[NODE, "-"]`). Edit `tests/test_assist_page.py` (the two loops), `tests/test_settings_nav.py` (Talk's set), `tests/test_aloud_page_parity.py` (two `EQUIVALENT` entries).

- `const ALOUD_TALK_TABS = ['today', 'timeline', 'projects', 'search', 'review', 'stats'];` (one line, as it is).
- In `aloudTalk`: `if (task === null && w.tab !== 'stats' && ui.open && ui.open.size === 1) { … }` (the tab read through `aloudWhere()`'s return only, so `TAB_READERS` is untouched): a row left open on Today brings nothing into focus on the Stats tab; Talk there starts listening with nothing in focus.
- **The net.** Run `tests/test_aloud_page_parity.py` alone FIRST: no Review aloud script presses Talk or visits the Stats tab, so the design's planted drift ("Talk drawn on the Stats tab for a Review-mode session") has nothing that can see it. Declare the two edits as `EQUIVALENT` entries, as 1f declared its `[tsgf]` edit: ("Talk's tabs without stats", "controller", "'search', 'review', 'stats'];", "'search', 'review'];", "no Review aloud script visits the Stats tab; tests/test_stats_talk_page.py::test_talk_and_the_stack_are_drawn_on_stats runs it", "whole_session/switch_off") and ("Talk's start takes a row left open on Stats", "controller", "task === null && w.tab !== 'stats' && ui.open", "task === null && ui.open", "no Review aloud script presses Talk; tests/test_stats_talk_page.py::test_talk_on_stats_brings_no_row_into_focus runs it", "whole_session/switch_off"). If a drift CAN be seen by an existing script, add it to `DRIFTS` instead and say so in the report.
- No CSS in this task; what the looks find goes to the fix pass.

- [ ] **Step 1: Write the failing tests:** `test_talk_and_the_stack_are_drawn_on_stats` (Assist-mode session with an exchange: Talk markup before the session and the stack after, on `stats`; a Review-mode session draws neither); `test_talk_on_stats_brings_no_row_into_focus` (`ui.open = {7}`: on Today the start body carries `task_id: 7`; on Stats none, and `tab: 'stats'`); `test_the_server_takes_a_start_on_stats` (`POST /api/aloud/start {mode: assist, tab: stats}` is not refused for its tab: the pattern of the existing start tests in `tests/test_assist_api.py`). The pins of the table.
- [ ] **Step 2: Implement; run** `tests/test_stats_talk_page.py tests/test_assist_page.py tests/test_settings_nav.py tests/test_aloud_page_parity.py tests/test_aloud_page.py tests/test_stats_page.py tests/test_voice_guide_page.py` and `node --check factotum/web/app.js`.
- [ ] **Step 3: Commit.**

---

### Task 6: The documents

Builder: **Sonnet**. Review: **light: the lead reads the diff.** Written with Write or Edit only (never a heredoc: one ran a draft's commands once).

**Files:** `SPEC.md` (§4 the table; §5 the span reader and the spoken words; §9 Talk on the Stats tab; §13 the voice's cost; §15 `assistant_stats`); `docs/SETUP.md` §18 a new "This release: stats by voice" (the rehearsal as seen, T5's result, the deploy, the window, the back-out, what he sees and hears, `stats.spans` in his file if he wants "this semester"); `docs/conventions/voice.md` (the stats rows after Review's table; the reader's refusal of follow-up answers), `assistant.md` (`STATS_TOOLS`; the numbers hold; thread only), `stats.md` (`stats_voice` the one ask; comparisons only of three figures; names only in `people`; the reader), `page.md` (Talk on Stats and its two `EQUIVALENT` entries), each bullet dated with its code and the test that pins it; `docs/OPEN_POINTS.md` "Known open points after task stats 1v"; `docs/HISTORY.md`; `docs/CODEMAP.md` (stats by voice: what to read first, the functions, the table, the tests); `docs/COMMANDS.md` only if a command changed (none planned); exactly ONE line of `CLAUDE.md` ("What exists": 1v live, with its date). Never "add the conventions to CLAUDE.md".

- [ ] **Step 1: Write; commit** by path.

---

### Task 7: The suite, the rehearsal, T5, the review, the fix pass, the deploy (the lead's)

- [ ] **Step 1: The whole suite, first run**, on the Task 6 head (BEFORE the review: in 1s a guard outside the stage's files failed unseen from Task 2 to the end), output kept in a file; name by test that the golden walk, the said recording, both differentials, `tests/test_aloud_page.py`, the frozen files and `test_review_mode_with_assist_ok_answers_the_said_scripts_words_as_today` passed unedited. A test that fails only in parallel is run alone and both results reported. Decide the deploy cut here.
- [ ] **Step 2: The free rehearsal** on a backup-API copy (`sqlite3.Connection.backup`), migrated with `FACTOTUM_DB=COPY .venv/bin/python -m factotum init-db` from the worktree (the copy only). Each result in SETUP §18:
  1. Each fixed question and follow-up typed through `python -m factotum assistant WORDS … --db COPY` (no `--sentences`: free); the engine's time inside a turn measured (if over half a second: ruling 4).
  2. The same in Review mode: if the command cannot reach Review mode on the copy, through the second server's typed say (below) on a live Review aloud session; say plainly which was done.
  3. A second server on the copy: `--no-scheduler`, port 8751, `PATH=/usr/bin:/bin` as its whole `PATH` (no `claude` can start). **What cannot be rehearsed here, said honestly:** listening and the phone's microphone (no phone; typed lines in the bar's box stand in), and the reading voice wherever the speech workers do not start under that `PATH`; the node tests of Task 5 and `tests/test_aloud_page_parity.py` cover the controller's behaviour the looks cannot.
  4. **The required looks** (spec §22, each looked at and noted, not optional), with a session live: 1280, 1440 and 1600 px with the Top rail open and folded (the stack as a third column; do the bar lists and column charts fit); 1000 and 800 px, the stack above the panels, folded and unfolded; 390 px (the stack one folded line; nine tabs and Talk in the header, Talk's tap area clear of the tab row; the bar over the picker row); dark mode at desktop and 390 px; **a key typed into the Stats tab's question box while the session is live and while the voice is speaking** (does the voice stop, is the text kept, is the turn dropped: ruling 5); Talk pressed on Stats with a row left open on Today (nothing in focus); the same looks again with a stats answer in the Conversation.
  5. The back-out tried on the same copy with the deployed build.
- [ ] **Step 3: Paid check T5, at most $0.30** (spec §21), on the migrated copy: `python -m factotum assistant "how did november compare with october" "and last month" "which project slipped most" "whats my on time percentage" "how productive was i this semester" "split that by project" "how much of my week was meetings" "back to review" "how was my week" "how did november compare with october" --db COPY --sentences --ceiling 0.30 --json`. Look for: the model calls `assistant_stats` with a figure and words a person would accept; the two follow-ups take no model turn; nothing the model writes after the call is said; the refused span ("this semester", none configured on the copy) is one sentence with no number; no said sentence holds a digit, "percent" or a task's name; the sentences equal `stats_voice.answer` for the same ask; **whether the model ever answers a stats question without the tool**; each turn's cost against the estimate (a cent warm, six to ten cents first); in Review mode the item's question follows each answer and the mode stays `review`. Recorded in SETUP §18 and the ledger, never written as passed unless it was.
- [ ] **Step 4: ONE whole-stage reviewer (opus)**, given the branch's diff and the spec (not this plan's conclusions); ONE fix pass (its diff read by the lead); **the whole suite again** on the fixed head.
- [ ] **Step 5: The deploy, without a question first** (the owner's standing order of 2026-11-26: "For future phases of this spec/plan, please go ahead and deploy without asking"; what he would have been asked is written into SETUP §18 and the lead's closing message: what ships, T5's cost and result, the window, the back-out). The gate is unchanged: the suite green on the final head, the whole-stage review and its fix pass, the rehearsal and the back-out on a copy. Then: no Claude run in flight (`ps -eo pid,args | grep '[c]laude -p'`, one look); no local hand-off live (`GET /api/handoff/live`) unless linger has been seen; a backup through the backup API; SETUP §18's one guarded line, the merge pinned to the reviewed commit. The table is additive: the service's own start makes it. After: `user_version` 3; the table exists; `/api/stats`, `/stats` 200; Talk on the Stats tab after a reload.
- [ ] **The back-out:** the previous commit and a restart; no restore. What stays: the `assistant_stats` table and its rows (the build before never reads them, and never prunes them: a few rows a day), any `stats.spans` lines in his file (read by nothing), the box's stored replies led by `said` (plain text). A live session ends at the restart; after a reload the Stats tab draws no Talk.
- [ ] **What to tell him** (spec §22's 1v cell): with Talk on, on any tab and in the middle of Review aloud (where the item's question follows), "how was my week", "how is my follow-through", "how many did I finish in October" answered at once, free; "and last month", "compared with October", "split that by project" right after, free; any other question about how his work went through Claude at about a cent (T5's measured figure); kinds, skills and signals "once your tasks are tagged"; for "who do I wait on most", at most two names; the Talk button and the Conversation beside the panels on the Stats tab; "How your work went" in the voice guide; a span by its own name ("this semester") once he adds it to `stats.spans`. What Review aloud says to its own words is unchanged; after a stats answer in Review a question that was standing is asked again by the item's question.

---

## Risks to what Review aloud says or does today

| Risk | Caught by |
|---|---|
| A stats row takes a word Review's table takes (a follow-up answer, "a few days", "skip") | Review's table runs first, untouched; `test_review_takes_its_own_words_first`; `test_the_reader_reads_no_follow_up_answer`; `tests/test_review_followups_voice.py` |
| A said or golden line now answered differently | the two recordings unedited; `test_review_mode_with_assist_ok_answers_the_said_scripts_words_as_today` unedited |
| A Review-only session gains a tool, a row or a statement | `test_a_review_only_session_takes_nothing_new` unedited; `test_who_has_the_tool`; `TYPED_STMTS` / `VOICE_STMTS` unmoved |
| The numbers hold delays or drops a model sentence in a Review-mode turn that never asked for stats | `test_a_number_before_the_call_or_after_a_refusal_is_never_said` (the no-call case); the said guard above (its stand-in never calls the tool) |
| A stats turn in Review mode writes to the card in front, moves the cursor or leaves Review | `test_in_review_mode_the_items_question_follows_and_the_card_gets_nothing`; `test_in_review_aloud_the_numbers_then_the_items_question` |
| A prompt line edits or shifts a pinned line | `REQUIRED`, `NEW_RULES` unchanged; the prompt test's list and count |
| Talk on Stats breaks Review aloud's page behaviour | `tests/test_aloud_page_parity.py` (every script, both shapes) and `tests/test_aloud_page.py` unedited |
| A model's number heard in Factotum's voice | `test_factotum_says_the_numbers_and_the_model_nothing_after`; the tool's answer has no digit; T5 |

## Found in the spec

1. **§9.1.3's example sentences** ("You finished eleven, and dropped two. Fourteen came in.") are not 1s's built `st_flow` lines ("{came} came in, {finished} finished, …"). 1v keeps 1s's (one builder, live in the box and the command) and adds only the spoken span lead, the comparison, a project's row and the names.
2. **The span first "in Factotum's words"**: 1s's `answer` says "November first to November twenty-sixth."; 1v's `said_span` says "So far this month." from the same resolved dates. `request()` and the page keep 1s's words; one pin moves.
3. **Comparisons**: the engine compares only with the period before (same length), so "November against October" is two computes on one read (`stats_voice.answer`). Said only for flow, finished and follow-through: `went_past` and the rest have no engine total to set side by side, and the words never add (ruling R8).
4. **The tool's home**: the research put `resolve` in `stats_words`; it reads the config, so it lives in a new `stats_voice` and `stats_words` stays pure.
5. **Splits** by person, size or kind of proposal (§9.1.2) do not exist in the engine; the tool offers the engine's seven (`none`, `project`, `area`, `source` and the three tag splits, answered "once tagged").
6. **A person in the question** (`words.person`, §9.1.2) is not built: the engine keeps per-person rows only for the top four. D26's two names come from a new `people.wait_rows` (the people he waits on most); who he owes most stays on the tab.
7. **`dates.resolve_period(text, today, cfg)`**: `dates` imports nothing of Factotum's, so it takes `week_start` and `spans`; `definitions.named_spans(cfg)` builds them and `MatchState` carries them.
8. **The planted drift** (§9.1.8, §22): no Review aloud script presses Talk or visits the Stats tab, so no drift there can be seen; the two controller edits are `EQUIVALENT` entries (1f's precedent), the behaviour held by node tests. The builder runs the parity test alone first (§24 (c) 13).
9. **The research's Review-mode refusal** (`stats_review`, round 1) is replaced by D28: the tool works in Review mode and the fast rows follow Review's table.
10. **`_not_migrated`** (§23 "eleven today") is nineteen since 1a and becomes twenty.
11. **The rehearsal's `python -m factotum assistant`** never migrates, so the copy is migrated with `init-db` first.
12. **The box's lead** (§9.1.7) was 1s's and is not met (OPEN_POINTS, T4); fixed here (Task 1).

## The lead's rulings on what the plan left open (2026-11-26)

1. **The numbers hold in Review mode: built.** A number sentence a model writes, and the sentences after it in that turn, are held to the turn's end in every session that may leave Review, in both modes; the words and their order are the same. Cost if wrong: such an answer is heard a second or two later.
2. **Thread only on ANY call** of `assistant_stats` in Review mode, refused or said.
3. **Comparisons of three figures only** (flow, finished, follow-through); the rest answer `st_v_no_compare`.
4. **The engine's time inside a turn** is measured in the rehearsal; over half a second: read once per turn and keep it in the turn.
5. **A key typed into the Stats box while the voice is live:** accepted if the text is kept; a lost text is a fix pass item outside the controller.
6. **The box led by `said`: built** (Task 1), as the design's §9.1.7 asked of 1s.
7. **One deploy** if T5 passes; else Part A alone, and Part B after its own fix.

**Nothing needs the owner before the build.** At the deploy he is told the defaults he can change in a line: "my week" means since Monday and the other questions this month; at most two names, for who he waits on; spans by name only once he writes them in `stats.spans`.
