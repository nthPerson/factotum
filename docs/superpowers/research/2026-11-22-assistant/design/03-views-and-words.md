# Area 3: views, definitions, and what is said for a task and a list

Design note, 2026-11-22, for approach C. Read-only work against `.worktrees/spoken-review` at `db5dfbc`; no database, no
config of the owner's, no server, no `claude` run, $0. Marks: **[V]** verified by reading the code cited, **[I]** inferred,
**[U]** unknown. Words as in the shared list: walk, cursor, focus, working list, view, session, fast path, model path,
press, read out, read-back, card.

This area owns: the definitions ("today", overdue, the windows, what is left out), the named views, the move of Today's
and Timeline's grouping into Python, `tasks_query`'s ranking, the effort-to-minutes rule, and the words for one task
and for a list. It does not own the walk (area 1), the session, focus, matcher or the model's tools (area 2), or any
drawing (area 4).

## 1. What exists today

| What | Where | What it does today | Fate |
|---|---|---|---|
| Score and priority | `scoring.py:13-121` [V] | 0-100 from date, firm, project weight, mentions, owed (+10 for `counterpart` OR `waiting_on`, `:76-78`), quick win / start now by effort (`:80-88`), links (waiting cap `:96-99`). Reasons are terse strings ("hard, 3d overdue", "Thesis high +15") | Stands. Called only through `relations.scored` / `score_one` (`relations.py:430-437`, `472-474`), pinned by `tests/test_stage4_derived.py:87` |
| Annotate, decorate | `relations.py:315-413`, `440-454` [V] | Every link fact under `rel`; `decorate` adds tier, fade and last-call dates, `days_until_due` | Stands; every view reads through it |
| Tiers, slipped, Later | `lifecycle.py:34-39`, `72-132` [V] | `slipped` = soft date past, not on Top (`:122-124`); a Later task is out of Review until its day (`:78-80`) | Stands |
| Today's groups | `web/app.js:2212-2223` [V] | Overdue = **firm only**; Due today; Due tomorrow; Starting soon (a reminder within a day); Rest of the week (2-7 days). Later left out. Rows in `/api/tasks` order (due, then id) | **Moves to Python** |
| Timeline's groups | `web/app.js:2241-2256` [V] | Overdue = **firm and soft**; Today; This week (1-7); Next week (8-14); Later; Undated long-term; Undated backlog (by score); Recently added (30 newest). Later tasks **included** | **Moves to Python** |
| Link order on Today | `arrangeToday` `app.js:1657-1671`, `nestWaiting` `:1633-1652` [V] | Pulls a task that frees a firm-dated one into that task's group; nests waiting rows | **Moves to Python** |
| Ready now | `readyRow` `app.js:1562`, `isWaiting` `:1425` [V] | Hides a task that waits on an open task, never a firm-dated one | Moves to Python as a per-row flag |
| Top rail | `topList` `app.js:228`, `renderRail` `:1939-1952` [V] | Open tasks with `top_rank`, by rank | Order computed in Python too |
| The page's tray overlay | `view()` `app.js:206-226`, `overlayRel` `:1379-1415` [V] | Lists are drawn "as after Apply": a staged done leaves, a staged date regroups at once | Gets a Python twin for grouping |
| `/api/tasks` | `api.py:546-583` [V] | `date.today()` (machine day, `:548`), rows by due then id (`:558`), decorated | Gains `lists`, owner's day |
| The brief | `brief.py:58-75` [V] | Its own buckets: overdue firm **including Later** (`:63`), due today / tomorrow including Later (`:64-65`), firm this week 2-7 (`:66`), waiting = `waiting_on` or legacy Waiting (`:67`); by score | Reads the definitions |
| Summary's urgent set | `summary.focus` `summary.py:48-64` [V] | Firm overdue, today, tomorrow, Top; Later left out | Reads the definitions; same answer |
| `tasks_query` | `mcp_server.py:299-344` [V] | 400 newest rows by id **before** scoring (`:326`), Top then score (`:338`), no reasons, Later not marked; `ctx.today` is `date.today()` (`:102`, `:1832`) | Scores before the cut, carries reasons |
| `waiting_tasks` | `mcp_server.py:470-491` [V] | Tasks waiting on another task | Unchanged |
| Search | `search.py:356-466` [V] | Every row read once, matched in Python; `closeness` (`:107-125`); flags `waiting` (person, `:379`), `later` (`:387`) | Used by two views and by name resolution |
| Spoken words | `spoken.py:37-112` (TEMPLATES), `short` `:298-321`, `flat` `:289-295`, `person` `:324-338`, `_due` `:418-427`, `_fit` `:727-741`, `entry` `:870-913` [V] | A Review entry as words, ≤ 45 words; templates read by the forbidden-word test | Extended, not copied |
| Days in words | `dates.say_day` `:105-127`, `say_whose` `:249-259`, `resolve_spoken` `:187-246` [V] | Single days only: "this week", "the next week", "end of the month" read as nothing (T1 F6) | Gains `resolve_window` |
| "Today" | `review_queue.today` `:75-79` → `reminders.local_now` `:29-31` [V] | The owner's day for Review; the scheduler uses it too (`scheduler.py:58-59`); `/api/tasks`, commands, add, search and `tasks_query` use the machine's | One function |

Effort today [V]: sizes are `taxonomy.efforts` (`config/factotum.example.yaml:60`, configurable per person); their time
meaning lives only in prompts (`prompts/sync-file.md:35`, `prompts/filing.md:13`: XS ≤ 15 min, S ≤ 1 h, M half a day,
L days). The page hardcodes `EFFORTS = ['XS','S','M','L']` (`app.js:6088`).

## 2. The design

### 2.1 Two modules and two extensions

- **`factotum/definitions.py`** (new, pure: no connection, no I/O). The words "today", "overdue", each window, "offered"
  and "left out", the effort minutes, a task's reason, the orders, and the screen groups. Every surface reads it.
- **`factotum/views.py`** (new, reads only; never writes, never stamps; safe on a `query_only` connection). The named
  views over the database with the tray laid over, name resolution, and the screen lists.
- **`dates.resolve_window`** (added to `dates.py`): a spoken range to a window.
- **`spoken.py`**: the task line, the list, the left-out clauses, their templates in `TEMPLATES`.

### 2.2 `definitions.py`

| Name | Takes → returns | Rule |
|---|---|---|
| `today(cfg)` | → `date` | `reminders.local_now(cfg).date()`. `review_queue.today` becomes a call of it. |
| `due_class(t, today)` | → one of `overdue`, `slipped`, `today`, `tomorrow`, `week`, `next_week`, `later_dated`, `undated_longterm`, `undated` | `overdue` = firm (`hard` and `due`) and past; `slipped` = soft and past (any task, Top or not); `week` = 2-7 days; `next_week` = 8-14; by the date part of `due`. |
| `offered(t, today)` | → `None`, or the left-out reason `later` / `waits_person` / `waits_task` | Decision 8. `later`: `snoozed_until` after today. `waits_person`: `waiting_on` not blank, or legacy status Waiting (the brief's rule, `brief.py:67`). `waits_task`: `rel.waits_on_open` not empty. First match wins in that order. |
| `ready_now(t)` | → bool | The screen's Ready-now filter, unchanged: not waiting on an open task, or firm-dated. Not the same as `offered`, on purpose. |
| `effort_minutes(cfg)` | → `{size: minutes or None}` | File-only key `taxonomy.effort_minutes`; code default `{XS: 15, S: 60, M: 240, L: None}`; a configured size missing from the map has no minutes. |
| `sizes_for(minutes, cfg)` | → list of sizes | Every size whose minutes ≤ N; when none, the smallest size (decision 19: ten minutes is XS). |
| `fits(t, minutes, cfg)` | → `True` / `False` / `None` | `None` when the task has no size, or a size with no minutes ("unsized"). |
| `reason(t, today, cfg, top_pos)` | → `Reason(code, fact, why)` codes only, no words | Table 2.2a. |
| `ORDERS` | name → sort key | `important`: Top rank, then score high to low, then due, then id. `due`: due, then `important`. `waiting`: `waiting_since` oldest first. `later`: `snoozed_until`. `added`: `created_at` newest first. |
| `WINDOWS`, `Window` | `Window(key, start, end, starts_today)` | Table 2.3. |
| `GROUPS` | the screens' groups as data | Table 2.5a. |

**2.2a Reason codes** (the one fact, then at most one "why"). `fact` is the date fact, in this order: `overdue`
(firm, was due D), `due` (D, firm or not), `slipped` (soft date was D), `no_date`. `why` is the first that holds:
`top` (n on the Top list), `manual` (P0 or P1 set by hand), `needed` (it frees a firm-dated task: `rel.needed_by`),
`frees` (frees n open tasks), `owed` (`counterpart` expects it), `quick` (quick win), `start` (start now), `mentions`
(came up n times), `weight` (a high-weight project); else none. The codes are read from the row and `rel`, never from
`score_reasons` text. A `fits` view adds `size` to the fact; `waiting` adds `waits_person`.

### 2.3 Windows (`dates.resolve_window(text, today) -> Window | None`)

A closed list, whole phrases only, after `resolve_spoken`'s cleaning; anything else is `None` and the asker (area 2)
says it did not understand the window.

| Key | Phrases | Days (0 = today) | Overdue said first |
|---|---|---|---|
| `today` | today, tonight | 0 | yes |
| `tomorrow` | tomorrow | 1 | no |
| `week` | this week, the next week, the next seven days, in the next week, over the next week | 0-7 | yes |
| `days_n` | the next N days (N 1-31) | 0-N | yes |
| `next_week` | next week, the week after | 8-14 | no |
| `by_day` | by / before / until / till D (D what `resolve_spoken` reads), the end of the week | 0-D | yes |
| `on_day` | on D, a bare D | D | no |
| `month` | this month, by the end of the month | 0-last day | yes |

"This week" and "next week" are rolling seven-day spans, the spans Timeline's "This week" and "Next week" already
count (`app.js:2248-2249`) and the brief's "this week" (`brief.py:66`). The head always says the span in days, so the
listener hears what was counted (2.7).

### 2.4 `views.py`

```
resolve(conn, cfg, name, words: dict) -> Resolved
    Resolved(name, params: dict, said: dict, candidates: list | None, problem: str | None)
run(conn, cfg, name, params, *, today=None, within_ids=None) -> ViewResult
as_applied(conn, rows) -> rows            # the tray laid over (a twin of app.js view() and overlayRel)
still(conn, cfg, ids) -> {id: {"status", "name", "changed": [field…]}}   # for a stored list, read now
screen_lists(conn, cfg, *, today=None) -> {"today": {"all", "ready"}, "timeline": {"all", "ready"}, "top": [ids], "rev"}
NAMES, VIEWS                              # the fixed registry; VIEWS[name] = shape, params, leave-out, order
ViewResult = {view, params, said, today, tray_rev,
              keys: ["t:<id>"…] (Review: also "s:<id>"),          # the order, never more than VIEW_CAP (500)
              parts: [{"part": "overdue"|"main"|"pulled", "keys": [...]}],
              reasons: {key: {"fact": code, "fact_day": iso|None, "why": code|None, "why_n": int|None, "why_ref": id|None}},
              left_out: {"later"|"waits_person"|"waits_task"|"slipped"|"unsized"|"staged": [ids]},
              total, cut, next_size: {"size", "count"} | None}
```

`resolve` turns the asker's words into parameters: a window through `resolve_window`; minutes from digits or number
words (1-480); a project by exact match on a configured name or on its `heard_as` aliases (new file-only key
`taxonomy.projects[].heard_as: [..]`), then by `search.closeness` on each word (≥ 0.8) as candidates; a person by the
same closeness over the people in open tasks' `counterpart` and `waiting_on`, grouped by `spoken.person` (never an
address). One candidate is taken and `said` marks it as a loose match; two or more go back as `candidates` (at most
two, for area 2's "which one?"); none for a project is `problem: "no_project"`, and the asker may run `search` on the
words instead.

`run` reads the open rows once, lays the tray over them (`as_applied`), annotates and scores through
`relations.scored`, then re-scores with `relations.score_one` the rows whose `rel` a staged link changed (the only
calls into scoring, so the guard test holds). A key is in `keys` only if the task is in the database and open after the
overlay: a staged create is never in a view, a staged done or drop goes to `left_out.staged` (counted, never said).
`within_ids` restricts a view to a list Python already holds (the working list); a model never passes ids (W11).

**2.4a The named views**

Shape `pick` says the first task in full and "n more after it"; `list` says the count and three names. Area 2 may ask
for the other shape for a given utterance ("anything overdue?" is a list).

| View | His ask (number in `10-decisions.md` §1) and catalogue lines | Definition | Params | Order | Left out and counted | Shape |
|---|---|---|---|---|---|---|
| `most_important` | 1, 7; "what should I work on", "what next" | open, `offered` | project (opt) | `important` | later, waits_person, waits_task, staged | pick |
| `ready` | "what can I do now" | as `most_important`, head "ready now" | project (opt) | `important` | as above | list |
| `overdue` | 2; "anything overdue?" | firm and past | none | `important` | later, waits_*, slipped (said in its own clause) | pick |
| `due` | 6; "what's due today / tomorrow / this week / by Friday" | due inside the window; when the window starts today, part `overdue` first | window | part overdue `important`, part main `due` | later, waits_*, slipped when the window starts today | list |
| `project` | 3; "for the DiCE Lab" | open, `offered`, project = the one resolved | project | `important` | later, waits_* | pick |
| `fits` | 4; "I've got ten minutes" | open, `offered`, `fits` True | minutes, project (opt) | `important` | later, waits_*, unsized; `next_size` counts the next size up | pick |
| `waiting` | "who am I waiting on", "what am I waiting on from Sam" | `waits_person` | person (opt) | `waiting` | later | list |
| `owed` | "who's waiting on me", "what do I owe Sam" | `counterpart` set, `offered` except owed | person (opt) | `important` | later, waits_task | list |
| `top` | "what's pinned" | `top_rank` set | none | Top rank | later (counted) | list |
| `slipped` | "which soft dates passed" (the follow-up to the clause) | soft and past | none | due newest first | later | list |
| `later` | "what did I put off" (follow-up to a count) | `snoozed_until` after today | none | `later` | none | list |
| `freed` | "what's free now" | `rel.freed_at` within 7 days, nothing open waited on | none | freed newest first | later | list |
| `added` | "what came in today", "anything from yesterday's meeting" | created in the window | window, source (opt: a recording, mail, Canvas, by hand) | `added` | none | list |
| `all_open` | 5; "let's step through my tasks", "how many open tasks" | every open task | project (opt) | `important` | nothing (a clean-up walk sees everything) | list |
| `search` | "the recorder task", "go through the grant ones" | `search.run` fuzzy over open tasks | words | relevance | nothing (he named it) | list |
| `quick` | "which of these is quickest" | `within_ids` only | (the working list, from Python) | size small to large, then `important` | unsized | pick |
| `review` | Review (decision 1) | `review_queue.items`, unchanged | none | `order_key` | nothing | (Review keeps `spoken.entry`) |

`review` is a thin registry entry so the walk (area 1) can name its view; its items, order, cards and groups are
exactly today's, and it has no list words. Every other view is a task view and returns `t:<id>` keys only.

### 2.5 Today and Timeline grouping, in Python

**What moves.** The member rule, the order and the link arrangement of every Today and Timeline group:
`todayGroups`, `timelineGroups`, `arrangeToday`, `nestWaiting`, `readyRow`, `topList`'s order. They become
`definitions.GROUPS` (data) and `views.screen_lists` (the arrangement, a port of `arrangeToday` and `nestWaiting`),
over `as_applied` rows, for both the All and the Ready-now filter.

**2.5a `GROUPS`** (titles are the page's words today, kept, except the one new group)

| Key | Title | Members | Order |
|---|---|---|---|
| `today:overdue` | Overdue · hard deadlines | `overdue`, not Later | `important` |
| `today:today` | Due today | `today`, not Later | `important` |
| `today:tomorrow` | Due tomorrow | `tomorrow`, not Later | `important` |
| `today:starting` | Starting soon · reminders set | a reminder within a day, not in the two above | `due` |
| `today:week` | Rest of the week | `week`, not Later | `due` |
| `timeline:overdue` | Overdue | `overdue` (firm only) | `important` |
| `timeline:slipped` | **Soft dates passed** (new) | `slipped` | due newest first |
| `timeline:today` … `timeline:recent` | as today | as today | as today |

**What stays in the page.** Drawing (sections, folds, rows, chips, badges, the legend), the Linked view
(`linkedGroups`, not a time question and not voiced), the Projects tab, Search, and `view()` for the chips. The page
also drops at once, from the server's groups, any row its own overlay closes (a staged done, drop or merge): that is a
drawing rule, not a definition.

**What the route returns.** `GET /api/tasks` adds `lists` (the `screen_lists` answer) and its `today` becomes
`definitions.today(cfg)`. A new read-only `GET /api/lists` returns `screen_lists` alone, with the tray revision it was
laid over; the page asks it after each tray acknowledgement (area 4). Each group: `{key, title, cls, ids, under: [ids
drawn indented], pulled: {id: the id it is needed for}}`; beside the groups, `ready: [ids]` (the Ready-now count of the
link bar, `app.js:1625`) and `today.later_only` (the tasks Today would show but for Later, which `todayEmptyHtml` counts
today with `todayGroups(null, true)`, `app.js:2235`).

**What would change on his screen** (everything else is pinned equal, §4):

| # | Change | Why | Ship or hold |
|---|---|---|---|
| S1 | Timeline's Overdue holds firm dates only; a new group "Soft dates passed" follows it | Decision 8: one meaning of "overdue" | Ship: decided |
| S2 | Rows inside Today's Overdue, Due today, Due tomorrow and Timeline's Overdue are in Top-then-score order, not date-then-id | "Read me the top overdue item" must be the first row he sees | My call; held behind his look at the stage-0 review. If he keeps the old order, the `order` cell of those four rows becomes `due` and the voice follows it |
| S3 | A row moved by a staged date changes group one round trip after the tap, not at once (its chip changes at once) | The grouping is on the server | Ship |
| S4 | The brief leaves Later tasks out of Overdue, Due today and Due tomorrow and adds "N set for later." under them | Decision 8 | Ship: decided |
| S5 | `/api/tasks`, commands, the add line and Search use the owner's day, not the machine's | One "today" | Ship; invisible where the two zones agree [I: they do on his machine per T1 F2] |

### 2.6 `tasks_query`

It reads **every** matching open row (closed rows: still the 400 newest), scores through `relations.scored`, then sorts
(the same key, `mcp_server.py:338`) and cuts to `limit` and the result budget. Each open row gains `why` (the reason in
words, at most eight, from the same templates) and `left_out` (`later`, `waits_person`, `waits_task` or absent). Later
tasks stay in by default, marked, so a chat turn behaves as before; a new boolean `offered` keeps only offered rows. New
optional filters: `window` (words, `resolve_window`) and `fits_minutes`. `total` now counts every match. `ctx.today`
becomes `definitions.today(cfg)`.

### 2.7 What is said

Functions in `spoken.py`, pure, from a `ViewResult`, the rows and `names` (as `entry` is):

```
task_line(row, reason, today, names) -> str           # "Send the lab report, due Friday, firm. First on your Top list."
view_words(result, rows, today, names, *, start=0, shape=None) -> {"say", "keys_said", "next_start", "from_others"}
left_out_words(result) -> str                          # at most two clauses, else one combined
window_words(window, today) -> str                     # "in the next seven days", "from the thirtieth to December sixth"
size_words(size) -> str                                # XS "extra small" … else the size as written
```

Rules. A task line is the short name (`short`, at most eight words), the date fact, and at most one "why" sentence;
never a task number (that stays `more.number`), a score or a priority. A list says the count in words, at most three
names (decision 24), each with its day when the view is about days, then "And N more."; `start` reads on from where the
last page stopped ("more"). A `pick` says one full line and "N more after it." A list's words are at most `MAX_LIST_SAY`
= 60 words (three names run 4-5 s each, T1 F11); a name is never cut mid-word. Projects are said as written in config.
People go through `person` (an address alone is "someone"). Task names are the owner's list and are said as written,
as Review does (CLAUDE.md, "the owner's names … said as written"); but some were made from strangers' text (Canvas,
mail triage), so `from_others` names `"names"` whenever names were said, and a model receives them as data. No template
holds "blocked" or "dependency".

**2.7a Fixed sentences** (added to `spoken.TEMPLATES`, so the forbidden-word test reads them)

| Key | Words |
|---|---|
| `v_line` | `{name}{fact}.` |
| `v_f_overdue` / `v_f_due` / `v_f_due_firm` / `v_f_slipped` / `v_f_none` | `, was due {day}, firm` / `, due {day}` / `, due {day}, firm` / `, its soft date was {day}` / `, no date` |
| `v_f_size` / `v_f_waits` / `v_f_owed` / `v_f_later` | `, sized {size}` / `, waiting on {person}` / `, {person} expects it` / `, set aside until {day}` |
| `v_w_top` / `v_w_manual` / `v_w_needed` | `It's {nth} on your Top list.` / `You marked it high priority.` / `{name} needs it by {day}.` |
| `v_w_frees_1` / `v_w_frees_n` / `v_w_owed` / `v_w_quick` / `v_w_start` / `v_w_mentions` / `v_w_weight` | `{name} waits on it.` / `{n} tasks wait on it.` / `{person} expects it.` / `It's small and due soon.` / `It's large and due within a week.` / `It came up {n} times.` / `{project} counts for more.` |
| `v_more_after_1` / `v_more_after_n` / `v_more` | `One more after it.` / `{n} more after it.` / `And {n} more.` |
| `v_h_due` / `v_h_due_1` | `{n} due {window}.` / `One due {window}.` |
| `v_h_overdue` / `v_h_overdue_1` / `v_h_then` | `{n} overdue: {names}.` / `One overdue: {name}.` / `Then {n} due {window}:` |
| `v_h_project` / `v_h_project_loose` | `For {project}: {n}.` / `I took that as {project}. {n} open.` |
| `v_h_waiting` / `v_h_waiting_who` / `v_h_owed` / `v_h_owed_who` | `{n} wait on someone.` / `{n} wait on {person}.` / `{n} that someone expects from you.` / `{n} that {person} expects.` |
| `v_h_top` / `v_h_later` / `v_h_slipped` / `v_h_freed` / `v_h_added` / `v_h_open` / `v_h_search` / `v_h_ready` | `{n} on your Top list.` / `{n} set for later.` / `{n} soft dates have passed.` / `{n} free now.` / `{n} added {window}.` / `{n} open tasks.` / `{n} match “{words}”.` / `{n} ready now.` |
| `v_none_*` (one per view) | e.g. `Nothing firm is overdue.` / `Nothing is due {window}.` / `Nothing open for {project}.` / `Nothing sized for {minutes} is open.` / `No one is listed as waiting.` / `Nothing is pinned.` |
| `v_l_later` / `v_l_person` / `v_l_person_1` / `v_l_task` / `v_l_slipped` / `v_l_unsized` / `v_l_next_size` / `v_l_many` | `{n} more set for later.` / `{n} more wait on someone.` / `One more waits on {person}.` / `{n} more wait on another task.` / `And {n} soft dates have passed.` / `{n} have no size yet.` / `{n} sized {size} would take longer.` / `{n} more are set aside or waiting.` |
| `v_minutes` / `v_hour` | `{n} minutes` / `an hour` |
| `v_win_today` / `v_win_tomorrow` / `v_win_week` / `v_win_days` / `v_win_by` / `v_win_on` / `v_win_span` / `v_win_month` | `today` / `tomorrow` / `in the next seven days` / `in the next {n} days` / `by {day}` / `on {day}` / `from {start} to {end}` / `by the end of the month` |
| `v_sz_XS` … `v_sz_L` | `extra small` / `small` / `medium` / `large` |

Trace, ask 6 on a Sunday: "Two overdue: Renew the parking permit, and the lab report. Then seven due in the next seven
days: the consent form, Thursday. And six more. Two more wait on someone." Ask 4: "Reply to the room booking, due
tomorrow, sized extra small. Two more after it. Three have no size yet."

**What the page needs from this area** (area 4 draws): the `ViewResult` (ordered keys = the numbered rows, `parts` for
the clause headings, `reasons` as codes it can turn into chips, `left_out` for dimmed rows), `keys_said` (which rows the
voice reached), and `screen_lists`.

### 2.8 Effort

Who sets a size [V]: Canvas always (by type, default M: `canvas.py:72`, `97`); a recording when the model gives a valid
one (asked for in `prompts/sync-file.md:35`, invalid dropped at `sync_file.py:167-168`); the Notion import from its
Effort column (`importers/notion_tasks.py:131`); the add line only with `~S` (`commands.py:312-321`); Chat "when you can
tell" (`chat.py:64`); mail cards "or null" (`prompts/mail-triage.md:31`); filing never writes one, it only offers a chip
(`filing.py:3-4`, `71-80`). So [I]: Canvas tasks and most recording tasks carry a size, Canvas rarely XS (quizzes are S
in the example, `config/factotum.example.yaml:134`); hand-made tasks mostly carry none. "Ten minutes" therefore rests on
the XS a recording or he himself gave, and may often be empty. The views do not guess: unsized tasks are counted
("Three have no size yet"), never offered (decision 19), and when nothing fits, `next_size` says how many of the next
size are open, without offering them. A read-only `python -m factotum view sizes` prints open tasks by size and source,
so he sees the share before stage 2 (it reads only and never migrates, like `links-check`).

## 3. The owner's decisions

| # | How this area meets it |
|---|---|
| 1 | Review is the view `review` in the same registry, unchanged inside. |
| 6, 17 | A task brought into focus is said with `task_line`, built from the database row; a name or number proposes, `resolve`/`search` find, the line confirms. |
| 7 | `views` and `definitions` need no page: one call in, ids and words out. |
| 8 | `offered` leaves out Later, waiting on a person, waiting on a task; each count is said (`v_l_*`). Overdue = firm (`due_class`); slipped counted in its own clause (`v_l_slipped`). A window that starts today says its overdue part first (`parts`). Most important = Top, then score (`ORDERS.important`). |
| 14 | A task added by voice is read back with `task_line`. |
| 15 | Views read only: no `last_reviewed_at`, no `last_offered_at`. Only Review's walk stamps (area 1). |
| 16 | Views run only when asked. |
| 19 | `taxonomy.effort_minutes` in config; ten minutes is XS; unsized counted. |
| 24 | Three names, then "And N more."; `MAX_LIST_SAY` 60. |

## 4. What must not change, and the proof

- **Review**: `review` wraps `review_queue.items` and `order_key` with no edit; every Review, aloud and stage-3 test stays
  green untouched (area 1's proof covers the walk). `spoken.entry` is untouched; `tests/test_spoken.py` passes as is.
- **Today and Timeline**: a new parity test builds a fixture set (every group, Later, firm and soft overdue, waiting,
  freed, a pull, a nest, staged done/date/link/merge in the tray, a reminder) and compares `screen_lists` with the old
  JavaScript run in node (as `tests/test_tray_page.py` runs the mirror), for both filters; the only allowed differences
  are S1 and S2, listed by key in the test. A second node test compares `as_applied` with `view()`/`overlayRel`.
- **Scoring**: `tests/test_stage4_derived.py:87` (`scoring.score(` only in two files) and `:93` (every surface reads
  annotated rows, extended to `views.run`, `screen_lists`, `GET /api/lists`).
- **Summary**: a test that `summary.focus` and the definitions agree on a fixture; `FP` unchanged.
- **Brief**: `tests/test_core.py:623` stays green; one new test for S4.
- **tasks_query**: `tests/test_stage4_agent.py:34`, `:45`, `tests/test_phase5.py:44-46` green; a new test that an old
  high-score open task beyond 400 newer rows is returned.
- **Words**: a new test runs every view's words over hostile fixtures through `test_spoken.py`'s checks (no id, URL,
  address, score, markdown) and `tests/test_stage4_agent.py:462` (no forbidden word) reads the new templates.
- **`commit_lock`**: the new route reads only; `tests/test_review_fixes.py`'s lock test must see no write in it.

## 5. By stage

| Stage | This area builds | Usable after |
|---|---|---|
| 0 | `definitions.py`, `views.py` (all task views but `quick`), `resolve_window`, the words, `screen_lists` and both routes, the brief, summary, `tasks_query` and "today" switched, `taxonomy.effort_minutes` and `heard_as` in the three YAML files and the fixture, `python -m factotum view NAME [--window --project --person --minutes --say --json]` and `view sizes` (read-only) | The screen with S1-S5 only. He can see in a terminal what any ask would list and say. Chat and the connector rank without the 400 cut. |
| 1 | The `review` registry entry | Nothing new (Review as today). |
| 2 | Nothing new in code; views are called by the fast path and the view tool; `still` for stored lists | Asks 1, 2, 3, 4, 6 by voice. |
| 3 | `quick`, `within_ids`, `search` and `all_open` tuned for walks | Ask 5; walking any list. |
| 4, 5 | `task_line` for naming the task a finding or a hand-off is about | — |

## 6. Hard cases

| Case | What happens |
|---|---|
| A task in a spoken list is closed before "the second one" | The list is not re-run; `still` reports it closed and area 2 says so. |
| He stages "move it to Friday", then asks "what's overdue" | It is not overdue in the overlay; not said; the screen agrees after one round trip. |
| A staged create | Not in any view until Apply. |
| "Lab" matches two projects | Two `candidates`; area 2 asks which. |
| A project the config does not hold | `problem: no_project`; the asker may run `search` on the words and says so. |
| A person known only by an address | Said "someone" in a list; never a match for a spoken name (no address is ever compared with what he said). |
| Midnight inside a session | A result carries `today`; a stored list keeps its ids; a new ask uses the new day. |
| Only soft dates are past | "Nothing firm is overdue. And two soft dates have passed." |
| Every open task waits on someone | Pick views say `v_none_*`, then the counts. |
| The efforts list has no XS | `sizes_for` takes the smallest configured size. |
| A task's name says "blocked" | Said as written (his words); no template does. |
| A name holding `Task-412` | `short(names=…)` says that task's short name, else drops it. |
| 600 open tasks in `all_open` | 500 keys, `cut` 100, said as the count. |
| A task due today at a time | By its date, as the page does today. |

## 7. Calls I made

| Call | Trade-off |
|---|---|
| Rolling seven-day "this week" and "next week", as Timeline counts | No renaming on screen; "next week" said on a Friday starts on Saturday, which the head's span words make audible. |
| Groups computed on the server over the tray | One definition; a staged date regroups one round trip late (S3). |
| Top-then-score inside the urgent groups (S2) | "Top overdue" is the first row he sees; a visible reorder, held for his look. |
| Decision 8 applied literally, also to firm-dated waiting tasks | The page's Ready now keeps showing them; the voice counts them. Saying them would follow Ready now instead. |
| Offered views exclude, walk and search views include everything | A clean-up walk sees the whole list. |
| XS for anything under fifteen minutes, next size counted not offered | Never empty-handed silently; never offers what does not fit. |
| `heard_as` aliases in config | His project names are his; misheard spellings are tuned there, not in code. |
| `tasks_query` keeps Later by default, marked | Chat unchanged; the voice uses views, not this tool. |
| Brief follows decision 8 (S4) | The morning mail and the voice agree; one fewer place a Later task nags. |

## 8. What I assume from the other areas

- **Area 1** stores a walk as `(view, params, keys)` from `views.run(...)` and never re-ranks; it builds Review's walk from
  `views.run(conn, cfg, "review", {})` or `review_queue.items` directly, with identical items; groups (`g:`) stay its own.
- **Area 2** calls `views.resolve(conn, cfg, name, words)` with the words the fast path or the view tool carried and
  never task ids; asks "which one?" from `Resolved.candidates`; stores the `ViewResult` as the working list; speaks
  `spoken.view_words` / `task_line` output only; passes `within_ids` from server state only; marks names as data in the
  model's message when `from_others` holds `"names"`; chooses `shape` per fast-path entry; resolves ordinals against
  `keys`; calls `views.still` before saying a stored row.
- **Area 4** draws Today and Timeline from `lists` (`GET /api/tasks`, `GET /api/lists`), keeps `view()` for chips and
  hides rows its overlay closes, draws the working list numbered from `keys` / `parts` / `reasons` / `left_out`, and
  asks `GET /api/lists` after each tray acknowledgement.
- **Areas 5, 6** name a task with `spoken.task_line(row, definitions.reason(...), today, names)`.

## 9. Question for the owner

1. "This week" and "next week": the next seven days and the seven after (as Timeline counts them now, my default), or
   the calendar week ending Sunday (then Timeline's two groups are renamed or re-cut to match)?

## 10. What I did not verify

- How many open tasks carry each size, and how many open tasks there are [U]: no database read; `view sizes` answers it.
- That the machine's zone and his zone agree [I, from T1 F2].
- The cost of `screen_lists` per tray change (a full `decorate` of open rows, as `/api/tasks` does now) [U].
- How the ear writes his project and people names, so which `heard_as` aliases he needs [U].
- How the reading voice pronounces project names written in mixed case [U].
- `overlayRel` was read in part (`app.js:1379-1415`); the parity test is what proves the Python twin.
- The call sites of the JavaScript groups were found by grep [V]: `groupsOf` (`app.js:1957`, which `findRow` and `jumpTo`
  use), `renderToday` (`:2225`), `todayEmptyHtml` (`:2233`, `:2235`), `renderTimeline` (`:2259`), and `readyRow` in
  `linkBarHtml` (`:1625`). That nothing else depends on a group's row order (j/k moves, the bulk bar) is [I].
- No test pins today's grouping in the page (a grep of `tests/` finds no `todayGroups`, `timelineGroups` or
  `arrangeToday`) [V]: the parity test of §4 is new, and is the only proof of "no change but S1-S2".
