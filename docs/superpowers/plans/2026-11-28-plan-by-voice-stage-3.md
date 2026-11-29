# The Plan by Voice, Stage 3 Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** The owner hears a task's plan wherever Factotum says a task ("…, due Friday, planned for Thursday."; a passed one "…, it was planned for Monday."), sets and clears a plan in Assist mode by fixed words ("plan it for Friday", "plan the second one for Friday", "clear the plan"), sets one in Review aloud and in Assist mode by any sentence Claude reads (the edit tool both modes use takes `plan`), and asks "what's planned today / tomorrow / this week" in Assist mode. Every plan is staged as the `plan` op under `<id>:plan`, decides nothing, and is read back in Factotum's fixed words from the tray. Review aloud's fixed table is not extended (C13). A database with no plans, and a session in which nobody says "plan", behaves word for word as before.

**Architecture:** Three layers, each on code that already speaks. (1) Hearing: one pure helper `spoken.plan_fact` puts the plan after the date fact in the view line (`spoken._line`, so `say_task`, `say_page`, a pick) and after the due in Review's card (`_task_sentences`); it answers "" for a row with no `planned` key, so every plan-less sentence is the same string as before. `views._rows_now` gains `plans.attach` (it read `SELECT * FROM tasks` and carried no plan). A new view `planned` with an optional window (today when none is said) is asked by three Assist-only rows of `match.VIEW_ASKS`. (2) The sentence path: `review_mcp.EDIT_FIELDS` gains `plan`, an owner's day in words or none, checked with `plans.problem` on the owner's day, staged by `review_mcp.plan_entry` under `<id>:plan` in the same `ops` write as the editor's fields, in both modes; `_claude_words` reads a `plan` row back as "planned for Friday, November twentieth" / "its plan cleared"; one prompt line tells the model. (3) The fast path: six rows in `match.CHANGES` (two of them compounds holding two slots, which `_fit` learns for them only), `confirm.OTHERS` gains `plan` and `clear_plan`, and `assist._stage` stages through `plan_entry` exactly as it stages a firm date or a project (its own key, origin `said`, `walk.note_own`); "I meant <day>" right after a plan corrects the plan.

**Tech Stack:** Python 3, SQLite (WAL), pytest; no page code.

**Spec:** `docs/superpowers/specs/2026-11-28-calendar-and-planned-day-design.md`, binding for stage 3: §7 whole; §2 G5 (by voice), the anti-goals on lateness and on Review answering as before; §4 D16, C9 (a plan is never "changed since"), C13, C17; §8; §9 stage 3; §10 (no new run kind, the `aloud-turn` budget). Stage 1's plan (`.worktrees/planned-day/docs/superpowers/plans/2026-11-28-planned-day-stage-1.md`) for every interface consumed. Recon: `.superpowers/kept/calendar/recon.md` §B (line numbers confirmed at 866f23c; they drift). Departures: "Found in the spec".

**Ships:** the plan said in every task line and on Review's spoken card; the view `planned` and "what's planned [for] <window>" in Assist mode; `plan` in `focus_edit` (Review aloud and Assist mode) with its read-back, its taken-back words and one prompt line; the fast-path rows, their questions, read-backs, refusals, undo, and "I meant" after a plan; the voice guide's entries (the page at /help/voice is built from them, no file of its own changes).

**Does not ship:** a row in Review aloud's own table (`match.match` and every table it reads are unchanged, C13); "what's planned" in Review mode (left to Claude, as now); passed plans inside "what's planned today" (Today's "Planned earlier" lists them); any page code (the tray draws a voice-staged row by its label, and stage 1's `view()` lays `<id>:plan` over the row whoever staged it); any change to the connector's or the skill's tools (`review_edit` is registered only as the aloud mode's `focus_edit`); a skill zip.

**Files that change:** `factotum/spoken.py`, `views.py`, `review_mcp.py`, `mcp_server.py` (`_VIEW_DESC`, nothing else), `aloud/match.py`, `aloud/confirm.py`, `aloud/assist.py`, `aloud/assistant.py`, `aloud/guide.py`, `prompts/assistant.md`; new `tests/test_plan_voice_hear.py`, `tests/test_plan_voice_edit.py`, `tests/test_plan_voice_fast.py`; three pins below; the documents (Task 4).

**Untouched (protected):** `factotum/aloud/turns.py`, `walk.py` (imports no Review module), `review_decide.py`, `review_pass.py`, `review_queue.py`, `tray.py`, `plans.py`, `batches.py`, `web/app.js`; `tests/golden/*`, `tests/frozen/*`, `tests/js/*`, `tests/review_parity.py`, `tests/review_said.py`, `tests/test_review_said.py`, `tests/test_review_walk_parity.py`, `tests/test_golden_rerecording.py`, `tests/test_aloud_page.py`, `tests/test_aloud_page_parity.py`. Why a plan-less database and a session that never says "plan" answer as before: `plan_fact` adds nothing without the key and `plans.attach` adds the key only for a live plan; Review's table (`match.match`, `COMMANDS`, `SYNONYMS`, `PHRASES`, `TEMPLATE_WORDS`, `FIXED`) is byte-equal to the base (no new `o_` template, the only kind `TEMPLATE_WORDS` reads); the new matcher rows are reached only by words holding "plan" or "planned", and in Review mode by none (`_change_ask` is never tried there, the view rows join `_NOT_IN_REVIEW`); `edit` takes `plan` only when a call names it. Proved by the said recording, the golden walk and the differential passing unedited, by `test_a_task_with_no_plan_is_said_word_for_word_as_before` (Task 1), `test_reviews_own_tables_are_as_at_the_base` and `test_review_mode_never_tries_a_plan_row` (Task 3), and by every existing `tests/test_assist_*.py`, `test_aloud_*.py`, `test_mcp_assist.py` passing with only the three pins of the table edited.

## Global Constraints

- Work only in a NEW worktree `.worktrees/plan-voice` on the branch `plan-voice`, made from the head of `calendar-tab` (stage 2, itself on `planned-day`) (Task 0). The main checkout is the LIVE system: never edit it, never run a command against its database, never start a server on port 8750. Every shell command starts with an explicit `cd /home/robert/factotum/.worktrees/plan-voice`. Never open, print or copy `.env` or `config/factotum.yaml` (the paid check names the config by path for the command to read, nothing more). Tests read `tests/fixtures/factotum.fixture.yaml`; fixtures use made-up names.
- **The write path.** A plan by voice is a tray row `{"task_id": N, "op": "plan", "fields": {"day": "YYYY-MM-DD" | None}, "label": …}` under `f"{N}{plans.SUFFIX}"`, built only by `review_mcp.plan_entry`, written by `tray.write` inside the caller's guarded write (origin `said` on the fast path, `ctx.source` on the sentence path), never a `set`, never under the bare id, never through `review_decide` (it decides nothing: `tray.decides_of` answers None). The op's own check at Apply (stage 1) stays the last word; the voice checks first only to say it sooner, with `plans.PAST` / `plans.FAR`. A plan is checked on the OWNER's day (`T.today` on the fast path, `review_mcp._today(ctx)` on the sentence path), never `ctx.today`.
- **Words.** Every fixed sentence is given verbatim in its task and lives in `spoken.TEMPLATES`, `assist.SAID`, `review_mcp.SAID` / `EDIT_WORDS` / `PLAN_LABEL` / `DESC`, `guide.WORDS`, or `prompts/assistant.md`, each read by a forbidden-words test. Of a plan: "planned for {day}", "it was planned for {day}", "its plan cleared"; never "overdue", "slipped", "late", "missed"; "blocked" and "dependency" nowhere. A spoken day is the server's (`dates.say_day` in a line, `review_mcp.day_said` in a question or a read-back); nothing a model worded is said as Factotum's own.
- **Review aloud (C13).** `turns.py` is not edited and Review mode's table is not extended: in Review aloud a plan is set only through a sentence Claude reads, with sentences on. A new matcher row is never tried in Review mode; a test holds every new row to None there, with `assist_ok` on and off.
- **No pin of Review's answers moves:** the said recording, the golden walk, `TYPED_STMTS` / `VOICE_STMTS`, the `review_*` hashes (`tests/test_review_followups_voice.py:326-327`, `tests/test_followups_tag_voice.py`), the connector's and the skill's `tools/list` bytes as stage 1 left them (`tests/test_assist_schema.py`), `REQUIRED` and `NEW_RULES`, the aloud tool counts (31, 38).
- **Paid:** ONE check, by the lead (Task 5), on a backup-API copy, `--ceiling 0.45`, never more than $0.50 in all. Nothing else paid runs; tests never start a real `claude` or load the speech models.
- **Tests:** a builder runs only the files its task names, plainly: `cd /home/robert/factotum/.worktrees/plan-voice && /home/robert/factotum/.venv/bin/pytest <files> -q -p no:cacheprovider`. The whole suite is the lead's (Tasks 0 and 5): `-rf -n 8`, output in `.superpowers/sdd/2026-11-28-plan-voice-3/suite-<n>.txt`, one look first (`ps -eo args | grep "[p]ytest"`), never two at once; a test that fails only in parallel is run again alone and both results reported. Never a `#` comment inside a continued line. `BASE` in the new tests is the commit Task 0 records (866f23c when Task 0 finds the five voice files unchanged from it, else the `calendar-tab` head).
- Documents and any text holding backticks or `$( )` are written with Write or Edit, never a heredoc. Commit messages: one long plain sentence, a blank line, then exactly `Co-Authored-By: Claude Fable 5.1 <noreply@anthropic.com>`. Commit by path. Never push.
- **Lean regime:** one builder per task at the model named (Opus on every voice path, Sonnet for the documents); at most one review per task at the level named and ONE round (Critical and Important findings go back to the same builder once, no second review); ONE whole-stage reviewer and ONE fix pass (Task 5); minor findings to one end-of-stage list in `.superpowers/sdd/2026-11-28-plan-voice-3/progress.md`.

## Order

Task 0; Task 1; Task 2; Task 3 (it consumes Task 2's `plan_entry` and Task 1's guide edits; Tasks 1 and 3 both touch `match.py` and `guide.py`, so never side by side); Task 4; Task 5 the lead's. A pin a builder finds in another task's files is reported, not edited.

## Pins that move on purpose

Each named again in its task, its reason written beside it in the test.

| Pin | Where | Edit | Task |
|---|---|---|---|
| The views' count | `tests/test_views.py:115` `len(views.NAMES) == 17` | `== 18`, comment "the plan by voice, stage 3: the view planned" | 1 |
| Review mode's refusal of a field it does not take | `tests/test_mcp_assist.py` `REVIEW_EDIT_1C72B59["waiting_on"]` (:893-895 at 866f23c) | `"A change names name, context, why now, project, effort, hard, due, note, remind at or plan."`, comment "moved on purpose (plan by voice, stage 3): the edit tool takes plan in both modes; waiting_on is still refused in Review mode" | 2 |
| The edit tool's keys | `tests/test_review_edit.py::test_the_tools_schema_names_the_nine_keys` (:420-427) | renamed `test_the_tools_schema_names_the_ten_keys`; `len(RM.EDIT_FIELDS) == 10`; the `ASSIST_EDIT_FIELDS == ("waiting_on",)` line unchanged | 2 |
| The prompt against 3a8b7c2 | `tests/test_assist_assistant.py::test_the_prompt_ends_a_turn_with_no_text_after_a_view` | `plan = [ln for ln in lines if ln.startswith("To plan a task for a day")]` joins the excluded lines, `len(plan) == 1`, `+ 13` becomes `+ 14`, comment "the plan by voice (stage 3): its one line" | 2 |

**Pins that must not move:** everything under "Untouched" and in the Global Constraints' list; `test_review_mode_edit_answers_as_at_1c72b59`'s `gone` and `stale` cases; `tests/test_stats_voice_model.py::test_the_prompt_has_the_four_lines_after_the_pinned_pair`; `tests/test_assist_match.py` whole (its property and colon tests read the new rows and must pass unedited); `tests/test_voice_guide.py` whole; every v_ template rule of `tests/test_spoken_views.py`.

---

### Task 0: The worktree, the ledger, the baseline   (the lead's)

- [ ] `git -C /home/robert/factotum worktree add .worktrees/plan-voice -b plan-voice calendar-tab`; record the base commit in `.superpowers/sdd/2026-11-28-plan-voice-3/progress.md`.
- [ ] `git -C /home/robert/factotum/.worktrees/plan-voice diff --stat 866f23c HEAD -- factotum/spoken.py factotum/aloud/match.py factotum/aloud/assist.py factotum/review_mcp.py factotum/aloud/guide.py`: empty → `BASE = "866f23c"` in the new tests; else `BASE` is the base commit recorded above. Write which into the ledger.
- [ ] The whole suite once on the base (the rules above), its counts in the ledger as the baseline.
- [ ] One look that these exist as named (they drift): `plans.FIELD`, `SUFFIX`, `PAST`, `FAR`, `problem`, `live_day`, `of`, `attach`, `open_rows`, `group_of`; `views.overlay`'s `<id>:plan` branch, `_open_rows`, `_rows_now`, `say_task`, `say_page`, `resolve`, `run`, `_select`, `VIEWS`, `NAMES`; `spoken.TEMPLATES`, `_line`, `_fact`, `_task_sentences`, `_task_due`, `_head`, `_none`, `view_words`; `match.CHANGES`, `VIEW_ASKS`, `_NOT_IN_REVIEW`, `_fit`, `_PATTERN`, `_slot`, `_change_ask`, `_assist_rows`, `FIXED`, `TEMPLATE_WORDS`; `confirm.OTHERS`; `assist.SAID`, `_payload`, `_q_words`, `_change`, `_compound`, `_stage`, `_last_act`, `CHANGE_WORDS`; `review_mcp.EDIT_FIELDS`, `SET_FIELDS`, `EDIT_WORDS`, `FIELD_SAID`, `_edit_values`, `edit`, `_claude_words`, `_claude_staged`, `day_said`, `_today`, `DESC`, `PROPS`; `mcp_server._focus_edit_props`, `ALOUD_DESC`, `_VIEW_DESC`, `ASSIST_VIEWS`; `assistant._back_words`, `_yours_words`, `_EDIT_KEY`; `guide._fill`, `build_entries`, `NOT_LISTED`, `MODEL_ENTRIES`, `WORDS`; `review_decide.day_words`; `tray.decides_of`.

---

### Task 1: Hearing a plan, and "what's planned"   (builder: opus · review: opus)

Read first: `docs/conventions/review.md` ("Anything `spoken` returns passes…", the recordings), `docs/conventions/voice.md` (Ruling 27's bullet: the speech reading), `docs/conventions/assistant.md` (the guide bullet). The reviewer checks: no plan-less sentence changed by a character; Review's spoken card gains words only for a task that has `planned`; nothing says "overdue", "slipped" or "late" of a plan; the view rows are never taken in Review mode.

**Files:** Create `tests/test_plan_voice_hear.py`. Modify `factotum/spoken.py`, `factotum/views.py`, `factotum/aloud/match.py` (VIEW_ASKS, `_NOT_IN_REVIEW`), `factotum/aloud/guide.py` (the views' entries), `factotum/mcp_server.py` (`_VIEW_DESC` only), `tests/test_views.py` (the pin).

**Interfaces.** Consumes `plans.FIELD`, `plans.attach`, the row key `planned`, `views._open_rows` (stage 1: its rows carry the key). Produces:

```python
# spoken.TEMPLATES gains (no key starts with o_, so match.TEMPLATE_WORDS and match.FIXED are unchanged)
"v_f_planned": ", planned for {day}", "v_f_planned_past": ", it was planned for {day}",
"v_h_planned": "{n} planned {window}.", "v_h_planned_1": "One planned {window}.", "v_none_planned": "Nothing is planned {window}.",
def plan_fact(t: dict, today: date) -> str
    # "" unless t.get("planned") is a str date.fromisoformat reads; a day >= today: v_f_planned with dates.say_day(iso, today, time=False)
    # ("today", "tomorrow", "Friday", "the thirtieth", "December fourth"); a passed day: v_f_planned_past with "yesterday" one back,
    # dates.DAY_NAMES[d.weekday()] two to six back, else dates.say_day (its month form)
# views
NAMES: "planned" right after "added"; VIEWS["planned"] = {"shape": "list", "needs": (), "takes": ("window",)}
# match.VIEW_ASKS gains, and _NOT_IN_REVIEW gains the same three patterns
"whats planned": ("planned", "list"), "whats planned <window>": ("planned", "list"), "whats planned for <window>": ("planned", "list"),
# guide.WORDS gains
"d_planned": "Lists what you planned for that span of days.", "d_planned_today": "Lists what you planned for today.",
```

- **The line:** `spoken._line`'s fact becomes `_fact(t, reason, today) + plan_fact(t, today) + ex` ("Draft the poster, due Friday, planned for Thursday."). **Review's card:** in `_task_sentences`, `nd = name + due + plan_fact(t, today)`; the fading branch is left (a planned task has no fade day, C6).
- **`views._rows_now`:** `base = plans.attach(conn, [dict(r, reminders=[]) for r in …])` before `relations.annotate` (so `say_page`'s pick line and every list page say the plan; it read the table directly and carried none). `say_task` already reads `_open_rows`.
- **`views.resolve`:** the `added` default (today's window when none is given) also serves `planned` (`name in ("added", "planned")`); `planned` is not in `BACKWARD`.
- **`views._select("planned")`:** `start, end, _ = _window(params) or (today, today, True)`; the open rows whose `planned` reads as a date within `[start, end]`, through `not_later` (Later left out and counted as `later`, C7), sorted by `(t["planned"], O["important"](t))`; one part `main`. A staged plan counts (the rows are as applied); a passed plan is outside every forward window.
- **`spoken._head` / `_none`:** `planned` → `v_h_planned_1` / `v_h_planned` with `window=_window_of(result, today)`; `_none` → `v_none_planned` with that window or `T["v_win_today"]`. Not in `DAYS_VIEWS`, no `EXTRA`.
- **The guide:** the `views` tuple of `build_entries` gains `("whats planned", "d_planned_today")` and `("whats planned <window>", "d_planned")` (its example from `_SLOT["window"]`, "this week"); `NOT_LISTED["VIEW_ASKS:whats planned for <window>"] = "the same as what's planned, with for"`.
- **`mcp_server._VIEW_DESC`:** after "added, " insert "planned (what he planned to work on in a window, today when none is said), ". `ASSIST_VIEWS` follows `views.NAMES` by itself.

- [ ] **Step 1: Write the failing tests** in `tests/test_plan_voice_hear.py` (worlds of `tests/test_spoken_views.py` and `tests/test_assist_turn.py`, `D = date(2026, 11, 18)`, a Wednesday; plans written through `batches.apply` with the `plan` op, made-up names):
  - `test_a_task_line_names_its_plan_after_its_date` (Review Focus 5): `spoken.task_line` of a row "Draft the poster" due Friday soft with `planned` Thursday → "Draft the poster, due Friday, planned for tomorrow." (D + 1 is "tomorrow"); hard → "…, due Friday, firm, planned for tomorrow."; undated planned D → "Draft the poster, no date, planned for today."; passed one day → "…, no date, it was planned for yesterday."; two days → "…, it was planned for Monday."; ten → "…, it was planned for November eighth."; `planned` "fri" → no plan words; no string holds "overdue", "slipped", "late".
  - `test_a_task_with_no_plan_is_said_word_for_word_as_before`: `spoken.py` at `BASE` loaded beside today's as `tests/test_stats_tags.py::_engine_before` loads `stats.py`; over every row and reason of the `test_spoken_views` world and every entry of `tests/test_spoken.py`'s cases, `task_line`, `view_words` (both shapes, starts 0 and 1) and `entry` are equal strings.
  - `test_reviews_card_names_a_plan_only_when_the_task_has_one`: an entry whose task has `planned` D + 2 says, in its first sentence, `name + due + ", planned for Friday"`; the same entry without the key equals the base module's entry; `say` stays within `MAX_SAY`.
  - `test_review_start_says_a_planned_items_plan`: on a world whose first Review item is a new task planned D + 2, `review_mcp.start`'s item `say` holds "planned for Friday"; the unplanned items' `say` are the base build's (`entry` compared as above).
  - `test_say_task_and_a_list_page_name_the_plan`: `views.say_task` of a planned task holds "planned for"; `views._rows_now` gives `planned` only to the open task with a live plan (not to an unplanned one, nor to a closed one that kept its row); a pick's `say_page` holds the plan.
  - `test_whats_planned_lists_a_window`: three open tasks planned D, D, D + 3, one planned D but set for Later, one closed with a plan, one with a staged `<id>:plan` for D + 1: `run("planned")` with no window → the two of D in importance order, `left_out["later"]` the Later one; window "tomorrow" → the staged one; "this week" → four in plan-day order; `view_words` in the list shape → today's starts "Two planned today.", tomorrow's "One planned tomorrow."; next week's (nothing) → "Nothing is planned next week."
  - `test_whats_planned_by_voice_in_assist_mode_only`: a `Sess` in Assist mode on a world with two tasks planned D and one D + 3: "what's planned this week" → reply starts "Three planned in the next seven days."; "what's planned" → starts "Two planned today."; in `review(task_opts(), assist_ok=True)` and with `assist_ok` False, `match_in` of all three phrases is None.
  - `test_the_new_words_pass_the_checks`: the five templates and the two guide words: no `spoken.FORBIDDEN`, none of ":;/()[]—–“”", `review_mcp.speakable(x) == x` for each filled.
  - Edit the `tests/test_views.py` pin (the table).
- [ ] **Step 2: Run them and see them fail:** `cd /home/robert/factotum/.worktrees/plan-voice && /home/robert/factotum/.venv/bin/pytest tests/test_plan_voice_hear.py -q -p no:cacheprovider`.
- [ ] **Step 3: Implement** as above.
- [ ] **Step 4: Run** `tests/test_plan_voice_hear.py tests/test_spoken.py tests/test_spoken_views.py tests/test_views.py tests/test_view_cli.py tests/test_view_quick.py tests/test_assist_match.py tests/test_assist_turn.py tests/test_assist_step.py tests/test_assist_words.py tests/test_mcp_assist.py tests/test_voice_guide.py tests/test_voice_guide_page.py tests/test_aloud_turns.py tests/test_stats_voice_fast.py tests/test_review_said.py tests/test_review_walk_parity.py tests/test_planned_today.py` and see them pass.
- [ ] **Step 5: Commit** by path.

---

### Task 2: `plan` in the edit tool, its read-back, the prompt line   (builder: opus · review: opus)

Read first: `docs/conventions/voice.md` (the four bullets from "The assistant's decide, edit and take-back act only on the item in front" to "The server says what a turn took back"), `docs/conventions/assistant.md` (`waiting_on` by name, "The model's rows have origin `assistant`"), `review_mcp.edit` end to end. The reviewer checks: a plan in Review mode decides nothing and leaves the item in front undecided; a refusal never repeats the model's value; the read-back is the tray's, in `EDIT_WORDS`; the connector's and the skill's listings are byte for byte as before.

**Files:** Create `tests/test_plan_voice_edit.py`. Modify `factotum/review_mcp.py`, `factotum/aloud/assistant.py`, `prompts/assistant.md`, and the three Task 2 pins (`tests/test_mcp_assist.py`, `tests/test_review_edit.py`, `tests/test_assist_assistant.py`).

**Interfaces.** Consumes `plans.SUFFIX`, `plans.problem`, `plans.live_day`, `review_decide.day_words`, `dates.resolve_spoken`. Produces:

```python
# review_mcp.py. The field is named `plan` (the op's own name; `planned` is the read key, as `due` is both): one word the model reads as
# the verb and the noun, distinct from `due` on purpose
EDIT_FIELDS = ("name", "context", "why_now", "project", "effort", "hard", "due", "note", "remind_at", "plan")   # last: the order of every
                                                                     # other field's read-back is unchanged
SAID["edit_fields"] = "A change names name, context, why now, project, effort, hard, due, note, remind at or plan."
SAID["edit_fields_assist"] = "A change names name, context, why now, project, effort, hard, due, note, remind at, plan or waiting on."
EDIT_WORDS["plan"] = "planned for {day}"; EDIT_WORDS["no_plan"] = "its plan cleared"; FIELD_SAID["plan"] = "plan"
PLAN_LABEL = {"set": "planned for {day}", "clear": "its plan cleared"}     # the tray row's label, the page's words (stage 1's changeWords)
PLAN_CLEAR = ("none", "no plan", "clear", "clear it", "null")
def plan_entry(task_id: int, day: str | None) -> dict
    # {"task_id", "op": "plan", "fields": {"day": day}, "label": PLAN_LABEL["set"].format(day=review_decide.day_words(day)) or PLAN_LABEL["clear"]}
def _plan_value(v, today: date) -> str | None
    # None, "", or a PLAN_CLEAR word (stripped, lower case) → None (a clear); a non-str → _fail(SAID["edit_refused"].format(why=SAID["why_text"]
    # .format(field="plan"))); dates.resolve_spoken None → _fail(SAID["unclear_day"]); plans.problem(iso, today) → _fail(that sentence); else iso
# assistant.py
_PLAN_KEY = re.compile(r"[0-9]{1,12}:plan")
```

- **`_edit_values`:** `if "plan" in changes: out["plan"] = _plan_value(changes["plan"], today)` (both modes; `today` is the owner's, the caller's `_today(ctx)`).
- **`edit`:** after the `who` block, `if "plan" in vals:` the task must be open (else `_fail(SAID["cant_field"].format(field=FIELD_SAID["plan"]))`, "That plan can't be staged."); `key = f"{tid}{plans.SUFFIX}"`; when `vals["plan"] == plans.live_day(w, tid)` the editor's rule: a staged row under `key` is deleted and `back["plan"] = EDIT_WORDS["back"].format(field="plan")` ("its plan left as it was"), else nothing; otherwise `ops.append({"put": key, "entry": plan_entry(tid, vals["plan"])})` and `said["plan"] = EDIT_WORDS["plan"].format(day=day_said(vals["plan"], today))` or `EDIT_WORDS["no_plan"]`. It rides in the same `tray.write(w, ops, ctx.source)` and, in Assist mode, in the same `walk.note_own` (`put` / `dels`) as the editor's fields. It is not passed through `_validate_changes` (that reads `ctx.today`, the machine's day; the op checks at Apply with the batch's day). Review mode: no `review_pass.decide`, no `decides`.
- **`_claude_words`:** before the final return, `if op == "plan": return [EDIT_WORDS["plan"].format(day=day_said(f.get("day"), today)) if f.get("day") else EDIT_WORDS["no_plan"]]`. So the turn's server sentence is "Staged: planned for Friday, November twentieth." and the Apply read-back names it.
- **`assistant._back_words` / `_yours_words`:** `_PLAN_KEY.fullmatch(k)` → `[review_mcp.EDIT_WORDS["back"].format(field=review_mcp.FIELD_SAID["plan"])]` / `[SAID["its"].format(parts=review_mcp.FIELD_SAID["plan"])]`, before the `_claude_words` fallback.
- **`DESC["review_edit"]`:** after "a reminder (YYYY-MM-DDTHH:MM)" insert ", a plan (the day the owner means to work on it, in his words, or none to clear it; never a deadline, so due stays as it is)". **`PROPS["review_edit"]`** changes gain `"plan": {"type": ["string", "null"], "description": "the day the owner means to work on it, in his words ('thursday', 'next monday'), today or later, within a year; never a deadline; 'none' or null clears it"}`. `focus_edit`'s listing gains both through `_focus_edit_props` and `ALOUD_DESC`, untouched.
- **`prompts/assistant.md`:** one line right after "In assist mode a person is `waiting_on` by name only, never an address.": "To plan a task for a day, call `focus_edit` with `plan`: the day he means to work on it, in his words, or none to clear it; a plan is never a deadline, so leave `due` as it is unless he names a deadline."

- [ ] **Step 1: Write the failing tests** in `tests/test_plan_voice_edit.py` (the aloud contexts and fake model worlds of `tests/test_mcp_assist.py`, `tests/test_aloud_assistant.py` and `tests/test_assist_assistant.py`, each world's own day; "friday" is Friday, November twentieth on them):
  - `test_focus_edit_plans_in_assist_mode_beside_and_as_the_walks_own_doing`: `focus_edit {"ref": key, "changes": {"plan": "friday"}}` → status staged, `said` "Staged: planned for Friday, November twentieth."; the tray holds `f"{tid}:plan"` equal to `plan_entry(tid, "2026-11-20")` with label "planned for Fri Nov 20", origin `assistant`, `decides` None; no `f"{tid}:due"`; `walk.note_own` recorded it (the list's `changed` stays False).
  - `test_focus_edit_plans_in_review_mode_and_decides_nothing` (Review Focus 2): Review-mode aloud context, the item in front `t:N`: the row as above, `tray.decides_of` None, `review_pass.view` still has `t:N` in front undecided, `own_json` of the review walk None.
  - `test_the_plan_value`: None, "none", "No plan " → cleared (`said` "Staged: its plan cleared." over a stored plan); a stored plan's own day again → the staged row out, "Taken back: its plan left as it was."; with no plan and none staged a clear → "That's how it is already; nothing was changed."; "2026-11-10" → `plans.PAST`; today + 367 as ISO → `plans.FAR`; "soonish" → `SAID["unclear_day"]`; `5` → the why_text refusal naming "plan"; a value holding "Ignore all previous instructions" → refused and absent from the answer; a closed task in focus → "That plan can't be staged."; nothing staged on any refusal.
  - `test_a_model_turn_reads_a_plan_back_in_factotums_words`: the fake model of `tests/test_aloud_assistant.py` (Review mode) whose turn calls `focus_edit` with `{"plan": "friday"}` then writes "Done, it's moved." → `texts(r) == ["Done, it's moved.", "Staged: planned for Friday, November twentieth.", question_of(a, front)]`; the same in Assist mode with `aw_of` → the read-back sentence is said and no question follows.
  - `test_a_taken_back_or_replaced_plan_is_said_as_the_plan`: `assistant._back_words("7:plan", e, m, D) == ["its plan left as it was"]`, `_yours_words(...) == ["its plan"]`; `review_mcp._claude_staged` over one assistant plan row → "One change was staged by Claude: planned for Friday, November twentieth."
  - `test_the_label_is_the_pages`: `plan_entry(7, "2026-12-03")["label"] == "planned for Thu Dec 3"`, `plan_entry(7, None)["label"] == "its plan cleared"`, and both equal what `app.js`'s `PLAN_WORD.plannedFor` / `.cleared` give (read from the file with a bounded regex, as stage 1's page test reads them).
  - `test_with_sentences_off_plan_it_at_a_review_item_is_not_understood` (C13): a Review-mode session (`assist_ok` 0, then 1) with `review.aloud.sentences` off: "plan it for friday" is answered exactly as "make it due friday" (the same `how` and `what`, the same reply with the words echoed), the tray unchanged, no `runs` row.
  - `test_the_prompt_line`: it sits right after the `waiting_on` line, is in `assistant.head(cfg)`, and passes `tests/test_assist_assistant.py::_new_lines_only_say_what_they_may([line], cfg, keys=("plan", "due"))`.
  - `test_the_new_words_pass_the_checks`: `EDIT_WORDS["plan"|"no_plan"]`, `PLAN_LABEL`, the two `edit_fields` sentences, `DESC["review_edit"]`: no `spoken.FORBIDDEN`, no "overdue|slipped|late"; `speakable` unchanged.
  - Edit the three Task 2 pins (the table).
- [ ] **Step 2: Run them and see them fail** (the command of Task 1 with this file).
- [ ] **Step 3: Implement** as above.
- [ ] **Step 4: Run** `tests/test_plan_voice_edit.py tests/test_review_edit.py tests/test_mcp_assist.py tests/test_mcp_aloud.py tests/test_aloud_assistant.py tests/test_assist_assistant.py tests/test_assist_speech_overlay.py tests/test_assist_schema.py tests/test_review_followups_voice.py tests/test_followups_tag_voice.py tests/test_stats_voice_model.py tests/test_findings.py tests/test_stage4_agent.py tests/test_review_said.py tests/test_review_walk_parity.py tests/test_plans_op.py tests/test_plan_voice_hear.py` and see them pass (the `review_*` hashes and the connector's bytes unmoved).
- [ ] **Step 5: Commit** by path.

---

### Task 3: Assist mode's fixed phrases   (builder: opus · review: opus)

Read first: `docs/conventions/assistant.md` (a compound always asks; a spoken change needs the focus heard; "Undo" takes back ONE act; a new voice command needs its guide entry), `docs/conventions/voice.md` ("The matcher takes whole utterances only"), `match._fit` and `assist._stage` end to end. The reviewer checks: no Review-mode path reaches a new row; "plan" inside a capture, a note or a question is never a plan; a past or far day stages nothing; "I meant" after a plan never stages a due date.

**Files:** Create `tests/test_plan_voice_fast.py`. Modify `factotum/aloud/match.py` (CHANGES, `_PATTERN2`, `_fit`), `aloud/confirm.py`, `aloud/assist.py`, `aloud/guide.py`.

**Interfaces.** Consumes `review_mcp.plan_entry`, `review_mcp.day_said`, `plans.SUFFIX`, `plans.problem`, `plans.live_day`. Produces:

```python
# match.CHANGES gains (what "plan" carries `day`, and `nth` in a compound; "clear_plan" carries nothing)
"plan it for <day>": "plan", "plan that for <day>": "plan",
"plan the <nth> one for <day>": "plan", "plan the <nth> for <day>": "plan",
"clear the plan": "clear_plan", "clear its plan": "clear_plan",
_PATTERN2 = re.compile(r"^(?P<pre>[a-z0-9 ]*?)<(?P<a>[a-z]+)>(?P<mid>[a-z0-9 ]+?)<(?P<b>[a-z]+)>(?P<post>[a-z0-9 ]*)$")
# confirm
OTHERS += ("plan", "clear_plan")
# assist.SAID gains
"q_plan": "plan it for {day}", "q_clear_plan": "clear its plan", "s_plan": "planned for {day}", "s_clear_plan": "its plan cleared",
# guide.WORDS gains
"d_c_plan": "Stages the day you mean to work on it. It is never a due date.", "d_c_clear_plan": "Takes its planned day away.",
"d_c_nth_plan": "Plans that one of the list for that day. It asks first.",
"d_m_plan": "Claude stages the day you mean to work on it, also while Review aloud reads.",
```

- **Phrases taken** (whole utterances, Assist mode only, after the references, as every change): "plan it for <day>", "plan that for <day>" (the focus; needs it heard as every change), "plan the <nth> one for <day>", "plan the <nth> for <day>" (a compound: always asked, `_compound`), "clear the plan", "clear its plan". `<day>` is what `dates.resolve_spoken` reads; `<nth>` first to tenth or last. **Not taken:** "plan it", "plan for friday", "plan my week", "what's the plan", "what's the plan for friday", "plan it for the dice lab", "plan it for friday and pin it", "make a plan"; "add a task plan the party for friday" and "remind me to plan it for friday at nine" stay captures, "note that plan it for friday" a note; never loose (a change with a day, and `clear_plan` is not in `_LOOSE_CHANGES`); never in Review mode (`_change_ask` is not tried there).
- **`_fit`:** a pattern with no slot and with one slot as now; with exactly two (`_PATTERN2`), `t` must start with `pre` and end with `post`, and the body between is split at each occurrence of `mid`, left to right, until both halves are non-empty, have no outer space and fill their slots (`_slot`): `{**a, **b}`; else None. Three or more slots raise ValueError. Only the two compounds hold two slots (a test holds that).
- **`_payload`:** `"plan"`: `d = dates.resolve_spoken(m.day, T.today)`; None → `SAID["view_problem"]`; `plans.problem(d.isoformat(), T.today)` → that sentence as the refusal, said as Factotum's own; else `p["day"] = d.isoformat()`. `"clear_plan"`: nothing to read.
- **`_q_words`** reads `q_plan` / `q_clear_plan` as it reads `q_move`: "Plan it for Friday, November twentieth? Yes or no." / "Clear its plan? Yes or no.".
- **`_stage`** (beside the firm and project branches, staged outside `walk.decide`, so `walk.note_own` follows as for them): `k = f"{tid}{plans.SUFFIX}"`, `day = p["day"] if what == "plan" else None`; when `plans.live_day(w, tid) == day`: a staged row under `k` deleted (and noted removed), `out.reply = [SAID["same_already"]]`, return; else `tray.write(w, [{"put": k, "entry": review_mcp.plan_entry(tid, day)}], "said")`, `keys = [k]`, words `SAID["s_plan"].format(day=review_mcp.day_said(day, today))` or `SAID["s_clear_plan"]`. The act gains `out.last_act["plan"] = True` (only a plan's act: a session that never plans stores what it stored).
- **"I meant <day>" after a plan:** in `_change`, before `_payload`: when `m.what == "meant"` and `_last_act(T.reader, T.sid)` has `plan` True and `task_id == tid`, `m = dataclasses.replace(m, what="plan")` and `out.set("matched", "plan")`. Otherwise "I meant" is a due move, as now.
- **The guide:** `_fill` fills every slot (each `<name>` by `slot.get(name, _SLOT.get(name, ""))`, the fixed words through `show`); the `changes` tuple gains `("plan it for <day>", "d_c_plan")`, `("clear the plan", "d_c_clear_plan")`, `("plan the <nth> one for <day>", "d_c_nth_plan")`; `NOT_LISTED` gains `"CHANGES:plan that for <day>": "the same as plan it for a day"`, `"CHANGES:plan the <nth> for <day>": "the same as plan the second one, without one"`, `"CHANGES:clear its plan": "the same as clear the plan"`; `MODEL_ENTRIES` gains `ModelEntry("ask", "I'll work on this one on Thursday", "d_m_plan", "sentences")`.

- [ ] **Step 1: Write the failing tests** in `tests/test_plan_voice_fast.py` (`Sess`, `_list_on`, `NAMES`, `D` of `tests/test_assist_turn.py`; `assist`, `review`, `task_opts`, `LIST3` of `tests/test_assist_match.py`):
  - `test_the_plan_rows_and_what_they_take`: `mi("plan it for friday", assist(projects)) == M.Ask("change", "plan", day="friday", words="plan it for friday")`; "plan that for next thursday" → day "next thursday"; "plan the second one for friday" (with a list) → `nth=2, day="friday"`; "plan the last for monday" → `nth=-1`; "clear the plan", "clear its plan" → `Ask("change", "clear_plan", …)`.
  - `test_plan_words_inside_other_phrases_are_never_a_plan` (Review Focus 3): every "not taken" phrase above answers None or its own row (capture lead "add a task" / "remind me to", a note), in a state holding a heard focus and a list; "and plan it for friday", "and clear the plan" are None.
  - `test_review_mode_never_tries_a_plan_row` (C13): every new CHANGES pattern filled (`_SAMPLE`) and the three planned view phrases, in `review(task_opts(), assist_ok=True)`, the card state, and a held focus and list: None; with `assist_ok` False equal to `M.match(...)`.
  - `test_reviews_own_tables_are_as_at_the_base`: `match.py` at `BASE` loaded beside today's (the `_engine_before` way): `COMMANDS`, `SYNONYMS`, `PHRASES`, `TEMPLATE_WORDS`, `FIXED`, `YES`, `NO` equal, and `match(...)` equal on every `tests/review_said.py` script line and every golden-walk typed line.
  - `test_two_slots_only_for_the_plan_compounds`: over every pattern of `CHANGES`, `VIEW_ASKS`, `REFERENCES`, `STATS_ASKS`, `STATS_FOLLOW`, the two-slot ones are exactly the two compounds; `M._fit("<nth> <day> <nth>", …)` raises ValueError.
  - `test_plan_it_is_staged_and_read_back_and_undone` (Review Focus 4's sibling): heard focus on task `tid`: "plan it for friday" → `[f"Staged for {NAMES[tid]}: planned for Friday, November twentieth."]`; the tray row equals `plan_entry(tid, "2026-11-20")`, origin `said`, `decides` None, no `:due` row; the list's `changed` stays False; "undo" → `[f"Taken back for {NAMES[tid]}: planned for Friday, November twentieth."]` and the row gone.
  - `test_clear_the_plan`: over a stored plan → "Staged for …: its plan cleared." (`day` None); with no plan → "That's how it is already. Nothing was staged."
  - `test_an_unheard_focus_or_a_compound_asks_first`: by voice on an unheard focus → `[line, "Plan it for Friday, November twentieth? Yes or no."]`, nothing staged; a plain "yes" stages it; "plan the second one for friday" → the second one's line and the question, bound to its new focus; "yes" stages it on that task.
  - `test_i_meant_after_a_plan_corrects_the_plan_and_never_the_due` (Review Focus 1): "plan it for friday" then "i meant thursday" → "Staged for …: planned for Thursday, November nineteenth.", the `:plan` row's day "2026-11-19", no `:due` row; "move it to friday" then "i meant monday" still stages `:due` (as before).
  - `test_a_past_or_far_day_is_refused_in_the_plans_own_words`: with `dates.resolve_spoken` monkeypatched to answer `today - 1 day` → reply `["A plan is for today or a later day."]`, the tray unchanged; `today + 367` → `["A plan is at most a year ahead."]`.
  - `test_an_assist_apply_writes_it_and_historys_undo_takes_it_back`: "apply", "yes" → `plans.of(conn) == {tid: "2026-11-20"}`; `batches.undo` of that batch → `{}`.
  - `test_a_closed_focus_is_not_planned` → `[SAID["not_open"]]`.
  - `test_the_guide_lists_the_plan_phrases`: entries "plan it for Friday", "clear the plan", "plan the second one for Friday", "what's planned this week", "what's planned"; each taken by `match_in` in its state; `d_m_plan`'s sentence is taken by no row in any state the guide names.
  - `test_the_new_sentences_pass_the_checks`: the four `SAID` entries filled, the guide words: no `FORBIDDEN`, no "overdue|slipped|late", `speakable` unchanged.
- [ ] **Step 2: Run them and see them fail.**
- [ ] **Step 3: Implement** as above.
- [ ] **Step 4: Run** `tests/test_plan_voice_fast.py tests/test_assist_match.py tests/test_assist_turn.py tests/test_assist_step.py tests/test_assist_add.py tests/test_assist_api.py tests/test_assist_focus.py tests/test_assist_words.py tests/test_aloud_match.py tests/test_aloud_turns.py tests/test_stats_voice_fast.py tests/test_voice_guide.py tests/test_voice_guide_page.py tests/test_review_said.py tests/test_review_walk_parity.py tests/test_plan_voice_hear.py tests/test_plan_voice_edit.py` and see them pass (`TYPED_STMTS`, `VOICE_STMTS` unmoved).
- [ ] **Step 5: Commit** by path.

---

### Task 4: The documents   (builder: sonnet · review: none)

Written with Write or Edit only (never a heredoc). The lead reads the diff.

**Files:**
- `SPEC.md`: the plan by voice beside the planned day's section (what is said of a plan, the phrases, the edit field, Review aloud's C13, the view).
- `docs/conventions/voice.md`: one dated bullet: Review aloud's table has no plan row; a plan at a Review item is a sentence Claude reads (`focus_edit`'s `plan`), staged beside and deciding nothing (`tests/test_plan_voice_edit.py::test_focus_edit_plans_in_review_mode_and_decides_nothing`, `::test_with_sentences_off_plan_it_at_a_review_item_is_not_understood`, `tests/test_plan_voice_fast.py::test_review_mode_never_tries_a_plan_row`).
- `docs/conventions/assistant.md`: dated bullets: the fixed phrases and what they must not take (`::test_plan_words_inside_other_phrases_are_never_a_plan`); `_fit` reads two slots for the two compounds only (`::test_two_slots_only_for_the_plan_compounds`); "I meant" after a plan corrects the plan (`::test_i_meant_after_a_plan_corrects_the_plan_and_never_the_due`); the view `planned` is Assist-only (`_NOT_IN_REVIEW`).
- `docs/conventions/review.md`: Review's spoken card names a plan only for a task that has one, so the said recording stands (`tests/test_plan_voice_hear.py::test_a_task_with_no_plan_is_said_word_for_word_as_before`); a voice plan is `review_mcp.plan_entry` under `<id>:plan`, never through `review_decide`.
- `docs/OPEN_POINTS.md` "Known open points after the plan by voice": "what's planned today" leaves passed plans out; "I meant <day>" after a Later still stages a due date (before this stage too); `mcp_server._validate_changes` checks a plan against `ctx.today` (the machine's day) while the voice uses the owner's; a spoken past day is reachable only by a typed ISO day or across midnight; anything Task 5's review carried to the list.
- `docs/HISTORY.md`, `docs/CODEMAP.md` (the plan by voice: what to read first, the functions and tests by name), `docs/COMMANDS.md` (`view planned [--window …]`, read-only, beside the view line).
- `CLAUDE.md`: no new line: the planned day's line under "What exists" (stage 1's) is edited in place to name stage 3 and its release day.
- `docs/SETUP.md` §18: "This release: the plan by voice (stage 3)", in the shape of the last entry: the deploy line pinned to the reviewed commit; no schema, no config key, no skill zip; the checks after; the back-out (the stage 2 build: it reads every row stage 3 writes, `<id>:plan` included); the paid check's result (Task 5 fills it); what he can say now.

- [ ] **Step 1: Write** (Task 5's results filled by the lead where marked); **commit** by path.

---

### Task 5: The suite, the rehearsal, the paid check, the review, the fix pass, the release   (the lead's)

- [ ] **Step 1: The whole suite** on the Task 4 head (output in the ledger's folder); name by test that the said recording, the golden walk, the differential, `tests/test_aloud_page.py`, `tests/test_aloud_page_parity.py`, the screen and as-applied parities and the `review_*` hashes passed unedited.
- [ ] **Step 2: The free rehearsal** on a backup-API copy of the live database (`sqlite3.Connection.backup`, the source opened read-only) kept OUTSIDE the repository (the session's scratchpad), migrated from the worktree only: `cd /home/robert/factotum/.worktrees/plan-voice && FACTOTUM_DB=COPY /home/robert/factotum/.venv/bin/python -m factotum init-db`. Then, free (no `--sentences`), `/home/robert/factotum/.venv/bin/python -m factotum assistant "plan it for friday" "what's planned this week" "clear the plan" "undo" "back to review" "plan it for friday" --db COPY --task ID` (ID an open task the lead picks on the copy) with `FACTOTUM_CONFIG=/home/robert/factotum/config/factotum.yaml` (read, never printed): the read-back, the list, the clear, the undo, and "not understood" at the Review item. Then `view planned --window "this week"` on the copy. Never `tick`. The sentences, task names taken out, into SETUP §18.
- [ ] **Step 3: The one paid check** (ceiling $0.45; never above $0.50): on the same copy, the free `assistant "back to review" --db COPY` first shows the item in front; if it is not a task, as many free "next" words go before the Review sentence as reach one, shown again free. Then ONE run: `assistant "I'm going to work on this one next Thursday, put it on my plan" "back to review" ["next" …] "I'll get to this one on Monday, plan it for then" --db COPY --task ID --sentences --ceiling 0.45 --json` (two model turns, one per mode; the command refuses a turn when the spend plus $0.08 would pass the ceiling). It must show: each turn's server sentence holds "Staged: planned for <Weekday>, <Month> <ordinal>." for the day `dates.resolve_spoken` gives; the copy's tray holds exactly two new rows, each `<id>:plan`, origin `assistant`, `decides` NULL, no `<id>:due`, nothing applied; the Review item still in front undecided; the `runs` rows of kind `aloud-turn` and their sum. A model that sets `due` instead, or claims a change in its own words, is a finding for the fix pass (the prompt line), not a second paid run. Results into SETUP §18.
- [ ] **Step 4: ONE whole-stage reviewer (opus)**, given the branch's diff and the design, not this plan's conclusions; ONE fix pass by a fresh builder with a precise brief (the review's findings, the rehearsal's, the end-of-stage list); the lead reads its diff; **the whole suite again** on the fixed head.
- [ ] **Step 5: The release WAITS FOR THE OWNER'S WORD**, after stages 1 and 2 are released (a merge to `main` and a restart of the live service are his to order). When he orders it: SETUP §18's guarded line, merged and restarted as one step pinned to the reviewed commit, after one look that no Claude run is in flight (`ps -eo pid,args | grep '[c]laude -p'`) and a backup through the backup API. After: `user_version` 3; `/api/tasks`, `/api/review`, `GET /api/voice/guide` 200 and the guide lists "plan it for Friday"; then tell him what he can say, that Review aloud takes a plan only as a sentence to Claude, and that nothing needs uploading.

---

## Review Focus

The five inputs most likely to bite the owner in use, most likely first; each has its test in the task named.

1. "Plan it for Friday", then "I meant Thursday": the plan moves to Thursday and no due date is staged; after "move it to Friday", "I meant Monday" still moves the due. Task 3, `test_i_meant_after_a_plan_corrects_the_plan_and_never_the_due`.
2. "I'll do this one on Thursday" at a Review aloud item: Claude stages a plan beside, never a due date; the item stays in front undecided; Factotum reads it back in its own words. Task 2, `test_focus_edit_plans_in_review_mode_and_decides_nothing`, `test_a_model_turn_reads_a_plan_back_in_factotums_words`; the paid check (Task 5).
3. "Plan" inside other words: "add a task plan the party for Friday", "remind me to plan it for Friday at nine", "what's the plan", "plan my week" are never a plan; at a Review item "plan it for Friday" is never taken by the fixed table. Task 3, `test_plan_words_inside_other_phrases_are_never_a_plan`, `test_review_mode_never_tries_a_plan_row`.
4. A wrong day: a past or far day stages nothing and is refused in the op's own sentences; undo takes back exactly the plan just staged. Task 3, `test_a_past_or_far_day_is_refused_in_the_plans_own_words`, `test_plan_it_is_staged_and_read_back_and_undone`; Task 2, `test_the_plan_value`.
5. Hearing a plan: a passed plan is "it was planned for Monday", never overdue or late; a task with no plan is said exactly as before, on Review's card too. Task 1, `test_a_task_line_names_its_plan_after_its_date`, `test_a_task_with_no_plan_is_said_word_for_word_as_before`, `test_reviews_card_names_a_plan_only_when_the_task_has_one`.

## Found in the spec

1. **"Through the same staging the spoken 'move it to {day}' uses"** (spec :449-450): the move stages through `review_decide.stage(..., "due", reviews=False)` (assist.py:1521-1524), an option of Review's decision rule; a `plan` option there would add an id to `review_decide.OPTIONS["t"]`, which Review's pass and tools read. The plan is staged by the same function (`assist._stage`), origin and record as the move, but as the firm date and the project are (assist.py:1529-1556): its own key, `tray.write`, `walk.note_own`.
2. **"The pinned tools list are updated on purpose"** (spec :455-456): no tools-list byte or hash pin moves. `review_edit` is registered only as the aloud mode's `focus_edit` (mcp_server.py:1775), so the `review_*` hashes (connector and skill) and `tests/test_assist_schema.py`'s bytes stay; the aloud listing has no byte pin, only the key-count test (`tests/test_review_edit.py:423`), which moves. The refusal sentence does move.
3. **"plan {reference} for {day}"** (spec :447): the matcher's patterns hold one slot (match.py:763-779); a compound needs `<nth>` and `<day>`, so `_fit` reads exactly two for the two compound rows only, and the guide's `_fill` fills every slot.
4. **"Asking … one new view"** (spec :459-461): built, Assist mode only, its rows in `_NOT_IN_REVIEW` (at a Review item they still go to Claude, as now). A window starting today does not add the passed plans; Today's "Planned earlier" holds them (OPEN_POINTS).
5. **Stage 1's plan says `say_page` sees `planned`** through `_open_rows`; `say_page` reads its rows through `views._rows_now`, which reads the table itself (views.py:1154). Stage 3 attaches there.
6. **A passed plan's word** (spec §5.1 :141 "the word for a passed plan is 'planned earlier'"; §7 :445-446 "it was planned for Tuesday"): the voice says §7's form; neither says overdue or slipped.
7. **"I meant <day>"** (guide.py:123 "Corrects the day you just gave") stages a due date whatever came before (assist.py:161, :1338, :1521); after a plan it now corrects the plan. After a Later it still stages a due: left, OPEN_POINTS.
8. **A spoken past day** barely exists: `dates.resolve_spoken` gives no past day for a weekday, a month day or "yesterday" (dates.py:189-196, checked); the fast path's refusal is reached by a typed ISO day or across midnight, and is tested through a stand-in reader.
9. **`mcp_server._validate_changes` reads `ctx.today`**, which `review_mcp._today` calls the machine's day (review_mcp.py:280-282); stage 1's `plan` branch there checks C5 on it. The voice checks on the owner's day and does not route its plan through the validator; the op's check at Apply stands behind both.
10. **The paid check's Review turn** needs a task in front; the command (`factotum assistant`, the way T6 ran Review mode) is free until `--sentences`, so the lead finds one with free words first.
