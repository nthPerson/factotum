# Follow-up items on Review: asking how long a finished task took, on the Review tab, by voice and through the Claude app

Research for one addition to `docs/superpowers/specs/2026-11-25-task-stats-design.md` (§4.5). Nothing was changed: no
code, config, test or database. The live database was read once, read-only (`mode=ro`), counts only. Checked against
`main` at 1e397d0 (the working tree also holds the uncommitted spec and research folder). Labels: **[Measured]** from the
live database, **[Code]** read in the file named, **[Proposed]** this report's design, **[Builder]** left to the builder,
**[Not checked]** said where it applies.

> **Round 2 (2026-11-26) supersedes parts of round 1.** The owner answered round 1's four questions and asked
> for two more kinds. Round 2 is at the end of this file. It REPLACES: the 5-a-day pick and the `picked_on` /
> `offered_on` stamps (§2), "asked on one day only" (§2, §7.2), "counts nowhere" and the change to
> `ends_after_apply` (§6), the key `f:<task id>` (§2), "Skip on the toast declines for good" and "a toasted task is
> never on Review" (§7.1), the opening's separate "questions" clause (§4.1), §9's "what the owner sees", §10's stage
> list and §11's list of later kinds. Everything else in round 1 still holds unless round 2 says otherwise.

## 0. Recommendation in one page

The owner approved the time question at a close and said he would answer it "as a Review item". Build **follow-up items
on Review** as a small, general mechanism whose only kind in the first release is `took` ("About how much of your own
time did it take?"):

1. **Data: a table of its own, `followups`** (one row per task and kind, ever), not an evidence row and not derived on
   read. The ANSWER is the spec's `time_answer` batch op writing `task_time`; the follow-up row only says "ask this", when
   it was picked for a day, when it came in front, and whether the toast already asked or he declined. The same table is
   the spec's "offer is remembered" store (§4.5.10's [Builder] item), so the toast and Review share one record and one
   "never twice".
2. **Rows are made only by the scheduler** (a free tick job, at least 10 minutes after the close, and a one-time catch-up
   seed). No Review route, no tray Apply and no review tool makes one. That is what keeps the golden recording, the said
   recording, the frozen pass and the frozen aloud controller as recorded: their worlds never run the scheduler, so they
   hold none, and every new key is shipped only when an item carries it (the hand-off's rule).
3. **On Review a follow-up is a third item type**, key `f:<task id>`, after every task and card (a new last tier in
   `review_queue.order_key`), never grouped, never recommended. Options: the six answers and "Not sure" (each a decision
   that stages one tray row `<task id>:took`, op `time_answer`, deciding `f:<task id>`), Take back, and the moves (Next is
   "skip for now"). No Done, Drop, Later, Pin, Long-term, no Later days, no keys on the keyboard in the first release.
   Applied with everything else at Apply, undone by History like any Review batch.
4. **It does not count**: not in the number beside Review, not on the app's icon, not in the review nudge, not in "N
   left". An Apply that leaves only follow-ups undecided ends the pass `applied` as today; what was not answered is not
   asked on another day ("never twice": a follow-up is asked on one day only, the day it first comes in front).
5. **Who is asked where.** A close made in a Review Apply (61 of the 77 closes he made himself) gets no toast; it becomes
   a follow-up. A close he made elsewhere gets the toast as approved (one per Apply, three a day); the eligible closes the
   toast could not offer become follow-ups. Closes Canvas, a recording or the planner recorded have no toast moment and
   become follow-ups too (proposed; question 2 below). Skip on the toast declines for good.
6. **Limits as numbers**, one table for both surfaces: eligible = a `done` (never a drop, merge, fade or lapse), not a task
   with steps, every L and M, one S or XS in four by a fixed draw on the id; at most one question per task, ever; toast at
   most 1 per Apply and 3 a day; Review at most 5 follow-ups picked a day, said last; an unasked follow-up dropped 21 days
   after its close (catch-up rows exempt); a follow-up that came in front and was not answered that day is not asked again.
7. **Review aloud** says "A question about finished work: <short name>, done <day>." then "About how much of your own time
   did it take? Under half an hour, about an hour, a few hours, about a day, a few days, or a week or more." The answers
   are `o_took_…` templates plus a SYNONYMS entry per answer. **`turns.py` is not edited.** None of "a day", "a week",
   "tomorrow", "later" clashes, because a follow-up offers no Later (the Later reading and `match.day` run only when an item
   offers `later` or a "Which day?" question stands). One deliberate one-character change in the frozen controller's
   `aloudReadFront` (`/^[tsg]:/` → `/^[tsgf]:/`), or the page would read nothing for a follow-up.
8. **Stage 1a**, with `task_time` and the toast: 35 of the 45 eligible closes in the record were closed in Review, so a 1a
   without follow-ups would collect about two answers a week. If 1a must stay small, ship follow-ups as their own deploy
   right after 1a's record-keeping, before the Stats tab, because nothing rebuilds an answer not asked while he remembers.

What it costs Review: a new item type touches `review_queue`, `review_decide`, `review_pass`, `walk` (two generic lines),
`tray` (one pattern, one summary branch), `spoken`, `aloud/match`, `review_mcp`'s word tables, `aloud/guide.py`, the page's
Review code and one regex in the controller; no recording is re-recorded.

## 1. What a follow-up item IS in data

Three candidates, weighed against how Review is built.

### 1.1 What Review can carry today [Code]

- `review_queue.items` builds the queue from **open** tasks only (`SELECT * FROM tasks WHERE status = 'open'`, then
  `lifecycle.build_review_queue`), and `review_cards.cards` from unjudged `evidence` rows with `task_id IS NULL` and a kind
  in `SUGGESTION_KINDS` (`proposal`, `slack_mention`; `review_queue.is_card`). A finished task is neither: it is not open,
  and a card is by definition a row with no task. So a follow-up cannot ride either existing item type; it needs a third.
- The walk reads its source as `{"tasks": [...], "cards": [...]}` (`walk.plan`: `entries = tasks + cards`), keys items
  by prefix (`walk.item_kind`: t → task, s → card, g → group, anything else → "task"), and the tray accepts a `decides`
  only of the form `[tsg]:…` (`tray.ITEM_RE`). `review_decide.parse_item_key` takes `t:` and `s:` only (`_ITEM_RE`).
- The hand-off precedent (`handoff_finished` evidence, `lifecycle.MORE_LABELS`, `labels_shipped`, `review_decide.LABELS
  ["handoff_seen"]`, spoken `r_handoff`) works because that evidence sits on an OPEN task and becomes one more reason on a
  task item. A follow-up is about a closed task, so it cannot be a reason.

### 1.2 The three options

| | (a) an evidence row of a new kind (`followup_time`, `task_id` = the closed task) | (b) a table of its own, `followups` | (c) derived on read from finished tasks without an answer |
|---|---|---|---|
| How Review builds the item | A new branch in `review_queue.items` reading that kind; not a card (`task_id` set), not a reason (task closed) | A new branch reading the table | A new branch computing candidates from `tasks`, `changes`, `batches` and `task_time` on every read |
| Kept out of other readers | Must be added to the planner's two `NOT IN (...)` lists (`planner.py` lines 50 and 136), and kept out of `mcp_server.task_get`'s evidence list (line 480, which lists every unjudged row on a task, closed or not) and any future reader. The evidence table has 30 readers in `factotum/` [Code: grep] and every new kind must be excluded by hand | Nothing reads it but its own module | Nothing stored |
| Pruning | `evidence` is never pruned [Code: no `DELETE FROM evidence`]; rows stay forever, judged | One small row per task, ever; no pruning needed (it is the "never twice" record) | n/a |
| Undo | Natural for the judge (`judge_evidence` restores `judged_at`), but the answer still needs `time_answer`, so one press writes two ops and Undo must restore both | The answer's batch is the whole undo: `time_answer` marks the `task_time` row removed, and "answered" is read from `task_time`, so the follow-up is unanswered again with no second restore (the spec's own rule for tags, §6.4: "no stored mark an undo could leave behind") | Same as (b) |
| "Never twice", daily limit, lapse | Needs extra stamps anyway (`judged_at` means "answered", not "offered") | Columns on the row | Needs a stored "offered" mark and a stored "since" anyway, so it is not really derived |
| The recordings | Safe if only the scheduler writes rows | Safe if only the scheduler writes rows | **Unsafe**: the golden script closes tasks through Review's Apply in worlds that hold sized tasks; a derived queue could make follow-ups appear in recorded worlds, depending on fixture sizes and the switch's default, and change the recording. A "since id" mark would avoid it, but then (c) is (b) with fewer columns |
| At the deploy | 77 past own closes would have to be excluded by a since mark | Rows only from the deploy on, plus the catch-up seed | Floods unless a since mark exists |

**Recommended: (b).** [Proposed]

```
followups (
  id         INTEGER PRIMARY KEY AUTOINCREMENT,
  kind       TEXT NOT NULL,             -- 'took' (the only kind in the first release)
  task_id    INTEGER NOT NULL REFERENCES tasks(id),
  made_at    TEXT NOT NULL,             -- when the scheduler made it
  why        TEXT NOT NULL,             -- 'close' (a close since the deploy) | 'catchup' (the one-time seed)
  close_batch_id INTEGER,               -- the batch that recorded the close (NULL for catch-up rows of imported tasks)
  toast_at   TEXT,                      -- the toast offered it (then it is never a Review item)
  declined_at TEXT,                     -- Skip on the toast
  picked_on  TEXT,                      -- the owner's day it was put in a day's set (followups.session)
  offered_on TEXT,                      -- the owner's day it first came in front in a Review pass (REVIEW's on_arrive)
  UNIQUE (kind, task_id)
)
```

- Additive (`CREATE TABLE IF NOT EXISTS`), `user_version` stays 3, no backup; `_not_migrated`'s count rises by one (§18 of
  the spec: "one more if the builder keeps the record of offered time questions in a table of its own": this is that
  table, now with a second use).
- **Answered** is read, never stored: a live `task_time` row of kind `took` for the task (any bucket, `unsure` included).
- **Waiting on Review today** (the source's filter): `picked_on` = today, the task still `done`, not answered, not
  declined, not toasted, and `offered_on` NULL or today.
- The table holds no task text, no person, nothing a model wrote.

## 2. Key, place in the order, how many, lapse, groups

- **Key: `f:<task id>`** [Proposed]. One live follow-up per task at a time (the UNIQUE holds it for one kind; a later kind
  waits until the first is settled). Keying by the task id rather than the row id matters for code that is not edited:
  `turns.of_item` (Review aloud's "is this tray row of the item in front", used by Claude's undo and the claim checks)
  reads the digits after the prefix as a TASK id for anything not `s:`. With `f:<row id>`, the rows of an unrelated task
  whose id equals the follow-up's row id would count as the item's. With `f:<task id>`, the item's own row
  (`<task id>:took`, `task_id` = that task) is correctly "of the item". `turns.py` stays untouched.
- **Order: after everything** [Proposed]. A new branch in `review_queue.order_key` for `f:` returning tier 3 (tasks are
  tiers 0 and 1, cards 1 and 2 today), then by why (close before catchup), then the close day newest first (memory is
  freshest), then the task id. Without the branch an `f:` key falls into the task path and a closed task with a past firm
  date would be tier 0, in front of everything. Tier 3 is never urgent, so `walk.plan` places arrivals at the end, never
  right after the item in front. The page draws follow-ups after the Review items and the checkpoint counts them like any
  item (`looked`).
- **How many: at most 5 a day** picked into the day's set (file-only `review.followups.per_day`, 5) [Proposed]. Picked
  when a pass opens (REVIEW's `on_open`, beside `suggestions.session`, which is the same pattern for the day's link
  suggestions: a stable day's set, written at the begin, read by every read), topped up at each resume while fewer than
  five were picked that day. Rows picked on an earlier day that never came in front are picked again first. At about 12 s
  an item (`review_pass.SECONDS_PER_ITEM`) five add about a minute to a sitting.
- **Lapse.** A follow-up that came in front on day D and was not answered by the end of D is not asked again ("never twice
  for one task"; inside one sitting Next comes round to it as to any passed item). One that never came in front is dropped
  21 days after its close (file-only `review.followups.keep_days`, 21); catch-up rows have no age limit. Both are read
  from the row, never written as a state.
- **Never twice for one task**: the UNIQUE, the toast's `toast_at`, `declined_at`, and the one-day rule.
- **No groups.** Alike follow-ups (three tasks from one meeting) each need their own answer; there is no "Keep all" for
  durations. `review_pass.groupable` already refuses them (it requires a task entry with reasons exactly `new` and status
  `open`), and the follow-up's entry carries no `task` key at all (below), so no group can form. Not building a group
  answer is deliberate.

## 3. Options, staging, deciding, taking back

### 3.1 The item [Proposed]

The source entry (`review_queue.items` → `{"tasks", "cards", "followups"}`):

```
{"key": "f:412", "kind": "took", "about": {"id": 412, "name": …, "effort": "M", "project": …, "closed_on": "2026-11-24"},
 "reasons": ["followup_took"], "primary": "followup_took", "recommendation": None, "rec_held": None, "why": "close"}
```

- **No `task` key.** Many Review paths decide "this is a task item" by `"task" in entry` or `entry.get("task")`
  (`review_decide.item_key`, `review_pass._answered`, `_line`, `groupable`, `spoken._task_sentences`, `spoken.wants`,
  `review_queue.order_key`). Carrying the closed task under `about` makes every one of them fail safe (an empty dict),
  and each place that must know a follow-up gets an explicit branch.
- `walk.plan` reads a third list: `entries = tasks + cards + followups` (one generic line; a session's kinds return no
  such list, so they are unchanged). `walk.item_kind` gains `"f": "followup"`.
- `recommend_all` is not run on follow-ups; both fields are None, so no `a` key, no "yes", no basis.

### 3.2 Options [Proposed]

| Option id | Page label | Spoken words (`spoken.TEMPLATES`) | What it stages |
|---|---|---|---|
| `took_30m` | under 30 min | "under half an hour" | `<id>:took`, `time_answer` {bucket `under_30m`, how `review`} |
| `took_1h` | about an hour | "about an hour" | bucket `about_1h` |
| `took_hours` | a few hours | "a few hours" | bucket `few_hours` |
| `took_day` | about a day | "about a day" | bucket `about_day` |
| `took_days` | a few days | "a few days" | bucket `few_days` |
| `took_week` | a week or more | "a week or more" | bucket `week_plus` |
| `unsure` | Not sure | "not sure" | bucket `unsure` (no bounds; counts in no figure) |
| `undecide` | Take back | "take it back" (existing) | the rows that decide `f:<id>` deleted |

- Option ids have no colon: `review_decide.parse_option` reads anything after `:` as an evidence id. The bucket names are
  the spec's §4.5.2 rows; `[Builder]` aligns them with whatever `task_time.bucket` uses.
- **Absent:** Done, Drop, Keep, Later and its days, Pin, Long-term, Due, Remind, the suggested answer. The task is closed;
  reopening is History's or the task page's.
- **Skip for now is Next** (and "skip", "next", "pass" by voice, already `COMMANDS["next"]`): the item is passed and comes
  round inside the sitting; it is not asked on another day.
- **Not sure** is a decision, not a skip: it settles the follow-up for good and is undoable. It replaces the catch-up
  list's "Not sure removes the row" with a record (the spec's §18 `task_time` needs `unsure` as a bucket with null bounds).
- **No keyboard keys** in the first release, as a card has none: digits would have to join `ALOUD_PRESS_KEYS`, a constant
  of the frozen aloud controller. Buttons in `#panel` already count as presses for Review aloud (`aloudPress`), and the
  server counts the press in `/api/review/decide` (`aloud_session.pressed`).
- The settle guard holds the seven answer buttons for 400 ms after the item comes in front like any option in a card
  (`rvSettles`; they are not in `RV_FREE`), which is right: they are decisions.

### 3.3 Staged, applied, decided [Proposed, checked against the code]

- **Staged in the tray, applied at Apply**, like every Review decision (`review_decide.plan` gains a branch for kind `f`:
  one `put("<tid>:took", {"task_id": tid, "op": "time_answer", "fields": {"bucket": …, "how": "review"}, "label": LABELS
  ["took"] + words}, "f:<tid>")`, and `decided()` removes an earlier answer's row). This differs on purpose from the
  toast, which applies at the tap (§4.5.1): on Review every decision stages, and a time answer applied at the tap there
  would be the one decision Take back cannot take back before Apply.
- `tray.OPS` is `batches.OPS | {"create_suggestion"}` [Code], so `time_answer` in `batches.OPS` is enough for the tray to
  take the row. It stays out of `mcp_server.STAGE_OPS` (a connector's or skill's `stage_changes` still cannot send it);
  the Claude app reaches it only through Review's own rule (`review_decide`), as the owner's answer, which is what the
  review tools are for.
- `tray.ITEM_RE` (`[tsg]:…`) gains `f`; `review_decide._ITEM_RE` and `OPTIONS` gain `"f": ("took_30m", …, "unsure",
  "undecide")`; `review_decide.load_item` gains the `f` branch (`followups.item(conn, cfg, today, tid)`, `Gone` when the
  follow-up is not waiting).
- **Decided** = a tray row decides `f:<id>` (the rule supplies `decides`), exactly as for tasks and cards. After Apply,
  `tray._after_apply` → `review_pass.after_apply` → `walk.after_apply` gives the item `done_batch_id` (it works on any key
  in the decided set [Code: `walk._tell`]); the source then drops it (answered), and the pass reads it `decided`.
- `review_pass._decision` (REVIEW's `moves_on`) gains `if key.startswith("f:"): return option in FOLLOW_ANSWERS`, so an
  answer moves on like Done does and Take back does not.
- `review_pass.options`, `_settled`, `_line`, `_entry` gain `f` branches (options as above; a settled follow-up says "It
  was answered." / "It is no longer asked."; the list row's why is the label; `later_choices` and `evidence_lines` empty).
- `tray.summary` counts decisions by `t:` and `s:` only [Code]; it gains `took`, **shipped only when non-zero**, so a
  spoken Apply's read-back can say "one answer about time" instead of "one other staged change", and every answer the
  golden file recorded keeps its keys.
- **Take back** (the button, a spoken "take it back" / "undo", `review_undo`) is the existing `undecide`: the rows that
  decide `f:<id>` are deleted and the item is undecided again. The page's `takeBack` (outside the controller) reads only
  `[ts]` today and gains `f`.
- **After Apply**, History's Undo of the batch marks the `task_time` row removed (the spec's §4.5.10 undo); the follow-up
  reads unanswered again. If that is the same day it comes back undecided; on a later day it is not asked again (it came
  in front once), and the Stats tab's catch-up list is where to answer it again.
- `tray.finishes` marks the day reviewed when a row decides an item [Code]; an Apply of follow-up answers alone therefore
  marks the day reviewed and silences that day's nudge. Harmless (he was in Review), but `[Builder]` may exclude `f:` rows
  from `finishes` if the owner minds.
- `batches.apply` must accept `time_answer` on a task that is `done` [Not checked: `_apply_one`'s guard on closed tasks].

## 4. What Review aloud says, and what it hears

### 4.1 The sentences [Proposed]

Within `spoken.py`'s rules (module docstring: no `Task-N`, no bare number, no ISO date; a sentence under about 25 words;
`say` at most 45; every fixed sentence in `TEMPLATES`):

- `say`: "A question about finished work: {name}, done {day}." (`followup_head` + the card's usual ": name, …" shape; the
  name through `spoken.short`, as every task name is said today; the day through `dates.say_day` on the owner's day of
  the close).
- `question` (never cut): "About how much of your own time did it take? Under half an hour, about an hour, a few hours,
  about a day, a few days, or a week or more." (`q_took`, two sentences, 25 words.) "Your own time" is the spec's wording
  and its reason (elapsed is measured anyway).
- `more.why`: "It is here because you finished it, and Factotum asks how long some finished tasks took."; `more.text`
  the task's text through `flat`; `more.number` "Task {n}" (the one place a number is said); no evidence, no links.
- The elapsed days are NOT said: the spec keeps elapsed and effort apart, and a number said right before the question
  would anchor the answer.
- The name: the task's name is often a model's reading of a meeting, sometimes a stranger's words. Review aloud today
  says task names as written through `short`, never quoted, and marks only evidence as others' words; a follow-up does
  the same. `from_others` stays empty (nothing else in it was written by others).
- Read-back words (`review_mcp.SAID`): `s_took` "answered: {bucket words}", `q_took` "say it took {bucket words}",
  `d_took` "answered", `w_took_one` / `w_took_n` for the Apply read-back, `opening_followups` "and {n} questions about
  finished work" (said only when there are some). Without them the tools fall back to "staged" / "stage that" [Code:
  `_step_phrase`, `_q_step`].
- `lifecycle.MORE_LABELS["followup_took"] = "A question about finished work"`, shipped by `labels_shipped` only when an
  item carries it (the hand-off's way). It needs no rank in `lifecycle.ORDER`: `order_key`'s `f:` branch places it.
  `spoken`'s `r_followup_took` "you finished it" for `more.why`.

### 4.2 What is heard [Proposed, checked against `aloud/match.py`]

The matcher takes an option only by its own template words (`t == own` with `own in TEMPLATE_WORDS`) or its SYNONYMS
entry, and only for options the item in front OFFERS [Code: `_match`]. So:

- **Tables that gain entries:** `spoken.TEMPLATES` (`o_took_30m` … `o_took_week`, `o_unsure`; they join `TEMPLATE_WORDS`
  automatically), `match.SYNONYMS` (one key per option id). No new COMMANDS, no new pattern, no slot: a duration slot
  ("two and a half hours") would be a new kind of matching in Review mode, which the convention ("an option's words only
  from a fixed template or the synonym tables") rules out. A sentence the tables do not take goes to Claude as any
  Review sentence does (below) or is answered "I heard …, which isn't an answer here. The choices: …".
- **Proposed synonyms** (every one `normalise`d to itself, as `test_every_template_and_synonym_matches_itself` requires;
  each placed by the §4.5.2 bounds at a 360-minute day): under 30 min: "half an hour", "under half an hour", "less than
  half an hour", "under thirty minutes", "ten minutes", "fifteen minutes", "twenty minutes", "a few minutes"; about an
  hour: "an hour", "one hour", "about one hour", "an hour or so"; a few hours: "few hours", "a couple of hours", "two
  hours", "three hours", "four hours", "several hours", "a few hours"; about a day: "a day", "one day", "a full day", "a
  whole day", "all day", "about a day"; a few days: "few days", "a couple of days", "two days", "three days", "several
  days"; a week or more: "a week", "about a week", "more than a week", "a couple of weeks", "two weeks", "weeks"; not sure:
  "i dont know", "dont know", "no idea", "i dont remember", "cant remember", "not sure". "Two hours" sits on the bound
  between the first two (120 min); it is put in "a few hours", and the read-back ("answered: a few hours") lets him
  correct it. `[Builder]` keeps the list small; every phrase is one answer only.

**Every clash, worked through** [Code]:

| Word | What else reads it | Outcome on a follow-up |
|---|---|---|
| "a day", "about a day", "a week" | `match.day` (only when a "Which day?" question of kind `day` stands: `turns._day`); `_LATER` (only `if "later" in ids`) | A follow-up offers no `later`, so neither runs; the words are the answers. "Which day?" is never asked on a follow-up |
| "tomorrow", "friday", "next week" | `dates.resolve_spoken` through the Later reading only | Not answers; "I heard tomorrow, which isn't an answer here" (or Claude, when sentences are on) |
| "later", "not now" | `_LATER` only when Later is offered; `NO_ASKED` only inside a question | Not answers. Skip is "skip" / "next" (`COMMANDS["next"]`) |
| "yes", "ok" | `YES_PLAIN` → `rec` when offered, else "yes"; `SOFT` noise outside a question | No `rec`: "There's no suggested answer on this one. The choices: …" (`turns._act`) |
| "no" | `NO` → "nothing asked" | As today |
| "a few hours", "a few days", "a week or more" | `EAR_LEAD` contains "a", but the WHOLE utterance is tried first [Code: `match.match`] | Whole match wins; never stripped |
| "and about an hour" | loose path: one `EAR_LEAD` word off, `_loose_ok` takes an option that is not `rec` and has no day | A loose answer acts at once. Not a close, so `turns._risky` does not ask first; it is staged and undoable, which is the right weight for a duration |
| "an hour" | "an" is not in `EAR_LEAD` | Plain synonym |
| "keep", "done", "drop" | the task options | Not offered on a follow-up: no match |
| "I've got an hour" | Assist mode's `<minutes>` row (`match_in`, "ive got <minutes>") | Review mode: `match` runs first and does not take it (not a synonym); with `assist_ok` the Assist rows are tried after and it becomes a view ask, as it does today on any Review item |

- **`turns.py` is not edited.** `turns._act` passes any matched option as `{"ref": key, "decision": m.option}` to
  `review_mcp.decide` [Code], which checks it against the item's offered options (`decide`: `decision not in offered`)
  and stages it through `review_pass.decide`. `_risky` asks first only for closes, dismissals and a closing `rec`.
- **A sentence** ("it took me most of the afternoon") goes to the kept-open Claude process when sentences are on, as any
  unmatched Review utterance does; the model sees the item's options through `item_out` and may call its decide tool with
  `took_hours` on the item in front (FRONT_BOUND). The row has origin `assistant`; the read-back says it. Allowed, because
  it is his statement mapped to a bucket, staged, read back and undoable. `[Builder]` may add `f` to
  `mcp_server._ID_IN_WORDS` (`[ts]\s*:\s*[0-9]`) so a model that echoes `f:412` is caught like `t:412`.
- **The guide**: one entry for the follow-up's answers in `aloud/guide.py`'s review block, a new state name in `state_for`
  ("review follow-up"), so `test_every_listed_phrase_is_taken_by_the_real_matcher` runs them against a follow-up's options.

## 5. The Claude app's review tools

- `review_next` / `review_start` return the item through `review_mcp.item_out` [Code]: `ref` `f:412`, `kind` `followup`,
  `say` (the spoken say and question), `options` [{id, said}] (seven, under `MAX_OPTIONS` 9), `decided`. The `decision`
  property of `review_decide`'s schema is a free string ("one option id from the item's options") [Code, line 1883], so
  **the tools' schemas do not change** and the byte-for-byte `tools/list` pin is untouched. The tools' `DESC`/`GUIDE` texts
  need no change either; `[Builder]` may add one GUIDE line, but that changes the pinned `tools/list` text on purpose.
- **"Read out before it is decided"** is the existing rule (`review_mcp._arrived`: the item came in front in this pass
  AND this driver's `said` record holds it). A follow-up decided by ref without having been read out is read back and
  asked first ("That's <name>, not looked at yet. Say it took about a day?") through `_ask` (`unread`), with the new
  `q_took` phrase. Nothing else asks first: no close, no merge.
- `review_apply` in apply mode applies the answers with the rest; their `changes` rows count toward
  `server.mcp_apply_hourly_cap` like any direct write (one row each).
- `review_undo` with a ref takes the answer back (the rule's `undecide`).

## 6. The counts, and when a pass is finished

**Recommended: follow-ups count nowhere a number is shown or pushed** [Proposed]:

- `review_queue.count` (icon badge through `app_push.with_badge`) and `undecided_count` (the tab, `counts.left`) are built
  from `queue` (open tasks) + `card_count` [Code]; follow-ups are in neither, so **nothing changes there**.
- The review nudge (`Scheduler._review_push`: `len(queue) + card_count`) [Code] likewise never sees them, so a follow-up
  alone never sends a push. This keeps the approved "never a reminder" and the catch-up's "no badge, no count on the icon,
  no notification".
- The View's `counts.items`, `position`, `undecided`, `minutes_left` include them (they are items of the pass); `left`
  does not. `review_mcp.start`'s opening says them apart ("Twelve to look at, about three minutes, and two questions about
  finished work").
- **A pass with only follow-ups left**: REVIEW's `ends_after_apply` becomes `not [k for k in P.undecided() if not
  k.startswith("f:")]`, so an Apply that decides every task and card ends the pass `applied` as today, whatever follow-ups
  were left; those are then not asked again (they came in front) or are asked tomorrow (they never did). Before the Apply
  the pass simply shows them, last. In worlds with no follow-up the hook returns what it returns today.
- Reason: the number beside Review means "decisions about open work wait for you". A question about finished work is
  optional; counting it would make the tab and the icon nag for something he may skip, which is what the approved limits
  avoid.

## 7. Which closes, the toast, the catch-up, and one set of limits

### 7.1 Routing [Proposed]

| Close | Recorded by | Asked |
|---|---|---|
| In a Review Apply (the Review tab's Apply, Review aloud's spoken Apply, the review tools; batch source `review`) | his decision | **Review follow-up**, no toast. The question then lives where he decided |
| His own tap or word elsewhere (a Done on Today or the task page applied, Chat's close he applied, a reminder's Done, Assist mode's spoken done applied) | his hand (read from the batch's cause and source, never the source alone: spec §23) | **Toast**, at most one per Apply (largest size, then oldest) and three a day; the other eligible closes of that Apply, or over the day's three, become **Review follow-ups** |
| Canvas, a recording, the planner, a sent-mail watch | an automation | No toast moment. **Review follow-up** (proposed; question 2): the work was his, only the record was automatic |
| A drop, a merge, a fade, a lapse, a close later undone | | Never |

- **The toast's answers**: one of the six → applied at the tap (`ui` batch, as §4.5.1) and the follow-up row gets
  `toast_at`; **Skip** → `declined_at`; **Escape or letting it go** → `toast_at` only: it was offered, so it is not asked
  again on Review ("never twice"). The catch-up list on the Stats tab still lists it, for him to answer whenever.
- **When the follow-up appears**: the scheduler's tick makes the row at least `review.followups.delay_minutes` (10,
  file-only) after the close, so an Undo made right after the Apply cancels it first (the row would be made, then read as
  not waiting because the task is not done). If the pass is still live, the follow-up arrives at its end in the same
  sitting; usually the Apply ended the pass and it is asked at the next.

### 7.2 Eligibility and limits, one table for both surfaces [Proposed]

| Limit | Value | Where |
|---|---|---|
| Which tasks | a `done`; not a task with steps (§4.5.4); every L and M; S and XS one in four by a fixed draw on the task id; never answered, never declined, never offered at the toast | `followups.eligible` (the spec's "which close is offered the question" in `definitions.py`) |
| Per task | one question, ever (UNIQUE; the toast and Review share the row) | `followups` |
| Toast | at most 1 per Apply, 3 a day | `stats.time.ask_per_day` (spec) |
| Review | at most 5 picked a day, after every other item | `review.followups.per_day` (file-only) |
| A follow-up that came in front | asked that day only | `offered_on` |
| A follow-up that never came in front | dropped 21 days after its close; catch-up rows never | `review.followups.keep_days` (file-only) |
| Catch-up | seeded once: every finished L task, then M tasks closed in the last 30 days; after the recent ones in the day's set | `state.followups.seeded` (a state row, written once, like `state.tagging.since_id`) |
| Upper bound on questions a day | 3 toasts + 5 on Review | |

### 7.3 Measured [Measured; the S/XS draw stood in for by `id % 4 == 0`]

Closes recorded as a `status` change to `done` in a batch not undone, by batch source and ISO week (the batch history
starts at the import, 1 November):

| ISO week | review | ui | canvas | plaud (recording) | planner | connector |
|---|---|---|---|---|---|---|
| 44 (to Sun 1 Nov) | 15 | 1 | | | | |
| 45 | 21 | 7 | 4 | | | |
| 46 | 17 | 3 | 2 | 1 | | |
| 47 | 8 | 4 | 4 | 1 | 1 | 1 |
| 48 (to 26 Nov) | | | | 1 | | |

91 closes in all: 61 in Review, 15 by a tap elsewhere, 1 through a connector, 14 by automations.

- **§4.5.1 as approved** (a toast after every own Apply, Review's included, one per Apply, three a day): 31 own Applies
  with a close; the toast would have been offered 19 times (M 10, L 4, XS 3, S 2); **24 eligible closes would never have
  been asked** (M 16, XS 5, S 2, L 1); 34 own closes were not eligible (the one-in-four draw). Three days would have hit
  the daily three.
- **This routing** (Review closes and automated closes to Review, other own closes to the toast): 7 toasts in all (1 to 2
  a week) and **45 follow-ups** (week 44: 7, 45: 18, 46: 10, 47: 10); by close source review 35, canvas 7, ui 1, planner
  1, recording 1. From 3 November: 26 follow-ups over 23 days, about 1.1 a day; bursty (12 made on one day, 7 on two
  others). At five picked a day the bursts take two or three sittings and none ages past 21 days at the measured rate.
- **Catch-up pool**: 13 finished L tasks (8 imported from Notion with no recorded closer, 5 closed in Review; 6 have no
  `completed_at`, so "done <day>" is left out of their sentence); none has steps. 39 M tasks with `completed_at` since 27
  October (Review 22, Canvas 7, a tap 6, unknown 2, planner 1, a recording 1). At 5 a day after the recent ones, the 13
  large tasks are asked in the first three sittings; the M ones over about two weeks of sittings. The Stats tab's list
  remains the place to do them all at once.
- **A Review sitting today**: 6 Review walks since the walk tables (20 to 26 November) held 31, 24, 5, 1, 8 and 17 items
  and the owner went through ("looked") 15, 9, 4, 1, 1 and 1 of them; "Items per sitting" is 15. 43 Review Applies on 14
  days touched a median of 4 tasks each (at most 23). Review closes happened on 11 of 25 days.
- Voice: 22 aloud sessions (19 in Assist mode), 15 `aloud_turns` kept.

## 8. The recordings and the parity tests

Each pins something; the follow-up design changes none of them, by construction. [Code, checked in `tests/review_parity.py`]

| What | What it pins | This design | How it is kept |
|---|---|---|---|
| `tests/golden/review_walk.json` (golden file, `GOLDEN_TREE`) | every answer of a fixed script (page routes, the seven tools, typed Review aloud) and, after each step, `snapshot`: pass tables, tray rows, tasks' Review columns, aloud sessions and turns, batches | No change | Rows are made only by the scheduler, which the script never runs, so the worlds hold none. `GET /api/review` ships `followups` and `labels_shipped` ships `followup_took` only when non-empty; the View gains no key; `tray.summary` ships `took` only when non-zero; the new `followups` table is not in `snapshot`; REVIEW's `on_open` picks nothing in a world with no rows, so writes nothing. **Not re-recorded** |
| The frozen pass (`tests/frozen/review_pass_00c6c5a.py`) and the differential (`diff_run`) | today's Review against the old pass on the old tables, step by step | No change | The old world is made by today's `init_db` with the walk tables dropped (`make_old_db`), so the empty `followups` table exists in both worlds; the frozen pass calls today's `review_queue.items`, which returns no follow-ups when there are no rows. `[Builder]` makes the source read tolerate a missing table anyway (`sqlite3.OperationalError` → none, as `tray._after_apply_sessions` does) |
| `tests/golden/review_said.json` and `tests/review_said.py` (`SAID_BASE`) | what Review aloud says, and the Review-mode message's keys | No change | No follow-up in the worlds; the message's keys are unchanged (`item_out` carries a follow-up with the same keys) |
| `tests/test_review_said.py` (`REVIEW_ORDER` at line 200) | the reasons recorded | No change | `REVIEW_ORDER` and `REVIEW_LABELS` untouched; the new label is a `MORE_LABELS` key |
| The frozen aloud controller (`tests/js/aloud_8fb301c.js`) and `tests/test_aloud_page_parity.py` | the page's Review aloud controller, every script equal on the Review tab | **One deliberate edit**: `aloudReadFront`'s `/^[tsg]:/` becomes `/^[tsgf]:/`. Without it the page hushes for a follow-up in front and Review aloud says nothing for it | Equal on every existing script (none holds an `f:` key); no DRIFTS entry is anchored there [checked: no test names `tsg`]. The new behaviour is tested in a node test outside the differential, not added to its scripts (it would differ from the frozen page by design). The rest of the page's follow-up code (a `followItemHtml`, the `reviewRun` branch, `takeBack`'s `f`) is outside the controller and names no `aloud.` |

**Tests that change on purpose**: `tests/test_handoff_schema.py`, `tests/test_holding_cards.py`, `tests/test_assist_schema.py`
gain `followups` in their table-set pins and the `_not_migrated` count rises (spec §18's rule); a test of `walk.item_kind`
or `tray.ITEM_RE` if one pins the prefixes (none found: `tests/test_review_decide.py`'s refused keys do not include `f:`).
The matcher property tests (`test_the_new_phrases_are_their_own`, `test_every_template_and_synonym_matches_itself`,
`tests/test_assist_match.py::test_review_mode_takes_todays_table_first`) iterate the tables, so they grow by themselves and
must stay green.

**New tests needed** [Proposed]:

- `tests/test_followups.py`: eligibility (sizes, the draw, steps, drops and merges never, a close undone before the tick);
  one row per task; routing (a Review Apply makes a follow-up and no toast; a tap's Apply toasts one and queues the rest;
  Skip declines; a toast let go is never on Review); the day's set (five, stable within the day, topped up at resume, never
  arrived ones picked again first); the one-day rule; the 21-day drop; the catch-up seed once; History's Undo of an answer.
- Review with follow-ups (`tests/test_review_followups.py`): last in the order whatever the closed task's date; never
  grouped; options exactly the seven and Take back; an answer stages one `time_answer` row deciding `f:<id>` and moves on;
  Take back; Apply writes `task_time` and the item reads decided; the tab number, the icon count and the nudge unchanged
  by follow-ups; an Apply leaving only follow-ups ends the pass `applied`.
- **Guards for the recordings**: "the parity worlds hold no follow-up" (as `test_the_parity_world_holds_no_timed_later_of_its_day`),
  and "no Review route, no review tool and `tray.apply` never write `followups`" (a write scan, as the hand-off's surface
  tests do), so a later change that makes a row at Apply is caught before it changes the golden file.
- `spoken`: the templates pass `tests/test_spoken.py`'s checks and the forbidden-words test; the say holds no number but
  `more.number`.
- Matcher: each template and synonym taken as its answer on a follow-up's options and as nothing on a task's, a card's and
  a group's; "a day", "a week", "tomorrow", "later" never a Later on a follow-up; the loose "and about an hour".
- Review tools: decide `took_day` on a follow-up read out (staged), not read out (asked first), the Apply read-back's
  words, `review_undo`.
- Typed Review aloud turn on a follow-up (`tests/test_aloud_turns.py` style), and the page in node: the follow-up drawn,
  an answer pressed, Take back, and `aloudReadFront` reading an `f:` key.
- The guide's new entry.

## 9. Switches, defaults, forbidden words, what the owner sees

- **`stats.time.ask`** (the spec's Settings key, on when absent, free, in neither `PAID_SWITCHES` nor `ON_WHEN_NEW`)
  governs the question on every surface: off, no toast and no follow-up of kind `took` is made (rows already made stop
  being offered). No second Settings key: one place to turn the question off.
- **File-only**, literal in code and in the three YAML files (example, starter, fixture): `review.followups.per_day` 5,
  `review.followups.keep_days` 21, `review.followups.delay_minutes` 10. Settings never shows them.
- `effective --as-before` unchanged (no paid switch).
- **Forbidden words**: every new sentence lives in `spoken.TEMPLATES`, `review_mcp.SAID`, `review_pass.WORDS` or
  `review_decide.LABELS`, which the forbidden-words tests read; none needs "blocked" or "dependency".
- **What the owner sees after the deploy**: at the end of his next Review, after the usual items and the checkpoint, up
  to five cards "A question about finished work", each with the task's name, the day it was finished and seven buttons;
  the first sittings carry the thirteen large tasks. The number beside Review, the icon and the morning push do not
  change. Review aloud reads them last and takes the answers by voice; the Claude app's review tools offer them. After he
  finishes a task by a tap outside Review, sometimes the toast line. Nothing paid runs.

## 10. Where it belongs in the stages

- **Stage 1a**, with `task_time`, the two ops and the toast (§22 already says 1a must start recording time answers,
  because "they exist only if he is asked while he remembers"). The measured routing shows why the follow-up cannot wait:
  35 of the 45 eligible closes of these weeks were closed in Review, so the toast alone would collect about two answers a
  week, and every Review sitting would close tasks nobody asks about.
- Because it changes Review, build it as a task of its own inside 1a with its own review against §8's guards, or as a
  deploy right after 1a's record-keeping and before the Stats tab. The Stats tab may slip; the follow-ups should not.
- The catch-up seed ships with it (the 13 large tasks are what lets large tasks have a range at all).

## 11. Other kinds the mechanism could carry later [Proposed, one line each]

- **Tag check** (§6.9): "Factotum filed this as writing, with survey design. Right?" on a finished task drawn for the
  sample; answers Right / Not quite (Not quite opens the editor on the screen: voice cannot pick from a list).
- **Why a task was dropped** (§10's held-back E8 half): after a drop, "Why did it go?" with a few fixed answers (no longer
  needed, someone else did it, ran out of time, decided against). Needs the follow-up eligible on `dropped`.
- **How a finished multi-step task went** (§4.4, §12): after the last step of a goal, "Worth it?" with three answers, or a
  one-line note as its outcome; feeds highlights.
- **A hand-off's result checked**: "Did the Claude Code run do what you asked?" after "A hand-off finished" is decided.
- **A waiting-on task that went quiet**: "Did they reply?" (needs `waiting_since`, held back in §10).

**What makes it general without building more than the first kind needs**: the `kind` column; the key `f:<task id>` with
one live follow-up per task; a module `factotum/followups.py` with a small registry, one entry per kind holding its
eligibility (a function the scheduler calls), its option ids with their `o_` template keys and synonyms, what an option
stages (a batch op and its fields), how "answered" is read, and its sentence keys. Build only `took`. Every other kind is
a new entry and its own deliberate review, because each adds words to the matcher and a new question at the end of Review.

## 12. Not checked

- Whether `batches._apply_one` refuses an op on a closed task (`time_answer` must accept a `done` task).
- How the golden script's worlds size their tasks (irrelevant while only the scheduler makes rows, which §8's guard test
  pins).
- `review_mcp.start`'s exact opening counts and `_place` (the new "and N questions" clause is proposed, not traced).
- The page: no follow-up card was drawn or looked at, at desktop or 390 px (it must be, on a database copy, before it is
  called done); the tray's provisional label for a `time_answer` row (`changeWords`).
- The Review-mode assistant prompt (`prompts/assistant.md`): whether the model, given a follow-up's options, calls its
  decide tool with a bucket for "most of the afternoon" (a paid check, not run).
- The one-in-four draw was simulated as `id % 4 == 0`; the spec's "fixed draw on the task id" may be a hash.

---

# Round 2 (2026-11-26): his answers, two more kinds, counted everywhere

Same rules as round 1: research only; the live database read once more, read-only, counts only. Checked against the
spec as revised (§4.8 is round 1's design; §22 cuts 1a, 1f, 1s, 1v, 1b, 2, 3).

**His answers, word for word.** (1) Ask about tasks he did not mark done himself: "Yes." (2) "I'm ok with more than 5
such questions asked each review sitting. Something like a max of 10, and they can be repeated on multiple days if I
skip them or miss them by some other means. Dropped after 3 weeks sounds right." (3) "No. Let's keep the Review number
and app icon badge simple and have it mean anything that's waiting in Review." (4) Add "why was a task dropped" and
"was the tag right" ("only for cases where the system has low confidence in the tag", never asked repeatedly); not "how
a multi-step task went". And: "Anything in Review should be covered in Review aloud, or in the Talk outside Review."

## R0. Recommendation in one page

1. **One cap of 10, no daily stamps.** The follow-ups waiting on Review are, at any read, the first 10 rows (in one fixed
   order) among those made BEFORE the start of the owner's day, not answered, not "Not sure", and made under 21 days
   ago. That one read-only function is the source, the count, the badge and the nudge's number, so they cannot disagree.
   It replaces round 1's `picked_on` / `offered_on` and "asked on one day only": a question he passed over or never
   reached simply stays waiting and is in tomorrow's ten. Only an answer or "Not sure" ends one; the 21 days end the
   rest. Rows made today wait for tomorrow, so the set is stable inside a day and nothing slides into a live pass but
   the next row after one he answered and applied.
2. **Shares**: no fixed share between "how long" and "why dropped" (first made, first asked); "was the tag right" at most
   2 of the 10, and at most 6 made a week.
3. **The pop-up line (toast) after a close outside Review stays as approved (one per Apply, three a day)**, gains "Not
   sure", and its Skip now means "ask me on Review later": the row stays waiting and is on Review from the next day.
   Letting the toast go means the same. Only one of the six answers or "Not sure" ends it there.
4. **Counted everywhere**: `review_queue.count` (the icon's badge, the nudge) and `undecided_count` (the tab, the pass's
   "left") add the waiting follow-ups; a staged answer takes one off as a staged card's Create does. The nudge counts
   them, so a day with only follow-ups waiting sends it (recommended: one meaning everywhere; see R2.6). REVIEW's
   `ends_after_apply` is left as it is today: a pass with a follow-up still undecided does not end at Apply, exactly as
   with a passed task or a kept link suggestion; "that's all" ends it `finished`, and the next day's begin ends it
   `another_day`. Answering only follow-ups marks the day reviewed (reverses §4.8.7's builder note): it is Review.
5. **Two new kinds**: `dropped` ("Why did it go?": five spoken answers and Not sure, kept in a record beside the task,
   never in `outcome`, which ripples) and `tag` ("Factotum filed this as Writing. Right?"; asked only for a type or signal
   whose accuracy his own answers have not yet shown, or have shown to be weak, plus a fixed one-in-ten draw so no type
   is never checked; never from anything the model says about itself). By voice "wrong" asks "Which kind was it?" and
   takes the configured kind's name, through one small new matcher rule for options whose words come from his config.
6. **Key** `f:<kind>:<task id>` (a task may have two kinds waiting); round 1's reason for `f:<task id>` falls away
   because `turns.of_item` then reads such a key as no task at all and matches only the rows that decide it, which is
   the fail-safe reading.
7. **Stages**: 1a makes `took` and `dropped` rows; 1f is the Review side of both; the tag kind is a small Review deploy
   of its own right after 1b (call it 1t), because its answers write the `tag` op 1b brings.
8. **No recording moves.** The recorded worlds hold no follow-up row; every count adds zero. What moves on purpose: the
   statement-count pins of a Review aloud say (`tests/test_assist_api.py` `TYPED_STMTS` 255, `VOICE_STMTS` 149: each new
   read on Review's path is one statement more, even on an empty table), the table-set pins, and the matcher's two
   inert changes, pinned by new tests that show today's option sets answer as before.

## R1. Limits (point A)

### R1.1 What the code bears [Code]

- A walk holds keys and order, never what an item says; every read rebuilds the items from the kind's `source`
  (`walk.read` → `review_queue.items`). An item the walk holds that the source no longer returns reads as `gone`
  (`review_pass._state`), and the View then shows it as settled ("It no longer exists" for a task). So the one thing a
  capped source must never do is drop a row the live pass holds while it is still unanswered: a later-made row
  displacing it from "the first ten" would make it vanish mid-sitting.
- Two ways to avoid that: stamps that pin a day's set (round 1's `picked_on`), or a source in which nothing made after
  the day began can enter the ten. **Recommended: the second.** The ten are drawn only from rows made before the start
  of the owner's day (`definitions.today(cfg)` and `owner_zone`), in a fixed order. Within a day a row leaves the ten
  only by being answered and applied (it is then `decided` in the walk through `done_batch_id`, `walk.after_apply`),
  its task changing state (reopened: the follow-up is moot and reads `gone`, as a reopened card would), or the 21 days
  passing, which happens at a day boundary, when the day-bound walk ends anyway (`walk.Kind.day_bound`, the next begin
  ends it `another_day`). The row after one he answered arrives at the end of the live pass (an arrival, tier 3, never
  urgent): that is the only way a sitting can show more than ten, and only after he applied some.
- No column is written when an item comes in front. REVIEW's `on_arrive` (`_offered`) still sees only `t:` keys
  (`walk._Write.arrive`: `[key] if key.startswith("t:") else []`), so no engine change is needed for arrival.
- `review_pass._offered` reads `m[2:].isdigit()`; with `f:<kind>:<id>` keys that is false, but no `f:` key reaches it
  anyway. [Builder] tighten it to `m.startswith("t:")` in passing.

### R1.2 The rows, round 2 [Proposed]

```
followups (
  id          INTEGER PRIMARY KEY AUTOINCREMENT,
  kind        TEXT NOT NULL,       -- 'took' | 'dropped' | 'tag'
  task_id     INTEGER NOT NULL REFERENCES tasks(id),
  made_at     TEXT NOT NULL,       -- by the scheduler's job only
  why         TEXT NOT NULL,       -- 'close' | 'drop' | 'catchup' | 'tagged'
  batch_id    INTEGER,             -- the close's, the drop's or the tagging run's batch (NULL for a catch-up of an import)
  asks_json   TEXT,                -- tag only: {"list": "type"|"signal", "key": …, "because": "null"|"unproven"|"weak"|"draw"}
  toast_at    TEXT,                -- took only: the toast showed it (it stays waiting unless answered there)
  UNIQUE (kind, task_id)
)
```

Gone since round 1: `picked_on`, `offered_on`, `declined_at`. **Waiting** (read, never stored) = no live answer of its
kind (R3), the task still in the state the kind is about (took: `done`; dropped: `dropped` and not `closed_by` merge or
undo; tag: the asked key still the model's on that task), `made_at` before today's start, and `made_at` within 21 days
(`review.followups.keep_days`, file-only, now 21 for every row).

### R1.3 The order [Proposed]

`review_queue.order_key`'s `f:` branch (tier 3, after every task and card) orders follow-ups by `(why == 'catchup',
made_at, id)`: recent rows first in the order they were made, the catch-up after. The ten are cut from the same order,
with the tag kind's share applied first (at most 2 tag rows among the ten). First made, first asked keeps the set from
churning; at the measured rate (round 1: about 1.1 `took` a day, plus R3.1's about 0.6 `dropped` a day) the backlog
clears in a sitting or two, so a row waits a few days at most.

### R1.4 The catch-up seed

Seeded once, as round 1 says (every finished L task, then the M tasks closed in the last 30 days: 13 + 39 = 52 rows on
his data), but its 21 days run from the seed (`made_at`), since every catch-up task was closed long before. Ordered
after recent rows, ten at most a sitting with recent rows first: about eight catch-up questions a sitting at the
measured rate, so the 52 need about seven sittings in three weeks. He reviewed on 14 of the last 25 days (round 1 §7.3),
so this fits; the 13 large tasks, seeded first, come in the first two sittings. [Builder] the seed writes the large
tasks' rows first so their `made_at` and ids order them first.

### R1.5 The pop-up line (toast)

- His sentence covers it: a question he skipped "or missed by some other means" comes back. So **Skip on the toast, and
  letting the toast go, leave the row waiting**; the toast writes `toast_at` only (what the toast offered, for "at most
  three a day" and "one per Apply"). The row was made by the job about ten minutes after the close, so it is on Review
  from the next day (rows made today wait for tomorrow, R1.1).
- **Only one of the six answers or "Not sure" ends a question**, on either surface. The toast gains "Not sure" (seven
  chips and Skip); without it the only way to stop a question from the toast would be to answer.
- The toast's limits stay as approved (one per Apply, three a day). A close made outside Review may thus be asked twice:
  once in the toast and, if skipped, on Review. That is what he asked for.
- The code bears it: the toast route (§19's `POST /api/stats/time/ask`) reads and writes only `followups.toast_at`, and
  the Review source does not exclude rows with `toast_at`. Nothing in Review's code reads `toast_at`.
- `stats.time.ask_per_day` and the per-Apply rule are unchanged; round 1's measured toast count (7 in the record, 1 to 2 a
  week) is unchanged.

### R1.6 Limits, one table (replaces §4.8.4)

| Limit | Value | Where |
|---|---|---|
| Which tasks, how long | a `done` of any closer (his "Yes"), not a task with steps, every L and M, one S or XS in four by a fixed draw on the id | `followups` job |
| Which tasks, why dropped | a `dropped` of any closer but merge and undo (fade and lapse are other states); the same size rule | R3.1 |
| Which tasks, tag | R3.2's rule, at most 6 rows made a week | R3.2 |
| Per task and kind | one row, ever (UNIQUE) | `followups` |
| On Review | the first 10 waiting, made before today, tag at most 2 of them | `review.followups.per_sitting` (file-only, 10), `review.followups.tag_share` (file-only, 2) |
| Ends | an answer or "Not sure" (on either surface), or 21 days after the row was made | `review.followups.keep_days` (21) |
| The toast | at most 1 per Apply and 3 a day; Skip and letting it go keep the question waiting | `stats.time.ask_per_day` |

## R2. Counted everywhere (point B)

Every place a Review number is made or used [Code], what it does now and what it should do:

| Place | Today | Round 2 |
|---|---|---|
| `review_queue.queue` | open tasks with a reason, lifecycle order; read by `count` and the nudge's names | **Unchanged**: it stays the tasks' queue (the planner's and the nudge's names read it). Follow-ups are added beside it, never into it |
| `review_queue.count` (the icon's badge through `app_push.with_badge`, sent only on pushes that go anyway) | `len(queue) + card_count` | `+ followups.waiting_count(conn, cfg, today)` (the same function the source cuts, so at most 10) |
| `review_queue.undecided_count` (`GET /api/review/count`, the tab off Review; the pass's `counts.left`) | `count(exclude=tasks the tray decides) − staged cards` | also `− follow-ups the tray decides` (rows deciding `f:…` whose item is still waiting), as for cards |
| The tab on Review | the pass's `counts.left` | follows `undecided_count`; no page change |
| The View's `counts.items`, `position`, `undecided`, `minutes_left` | from the plan | include follow-ups (they are items); no change of code |
| Spoken opening ("{N} to look at") and "N left" (`review_mcp`) | from the View's counts | include them; round 1's separate "questions about finished work" clause is dropped (one meaning) |
| The review nudge (`Scheduler._review_push`) | `n = len(queue) + card_count`; skipped when `state.last_review_at` is today; names the first three tasks | `n = review_queue.count(...)` (one meaning); the names still come from `queue[:3]`, so with only follow-ups the body is "N items waiting" with no names. **A day with only follow-ups waiting sends it.** Recommended, because his sentence gives the number one meaning; the effect is small: on his record the task queue is rarely empty (the walks since 20 November held 31, 24, 5, 1, 8 and 17 items) |
| "Nothing left" and the end of a pass | a pass ends `applied` at an Apply that leaves nothing undecided (`REVIEW.ends_after_apply = not P.undecided()`); a passed item keeps it live; Next after the last comes round | **Unchanged** (reverses round 1 §6): a follow-up he skips keeps the pass live, as a passed task or a kept link suggestion does; "that's all" (`stop`) ends it `finished`; tomorrow's begin ends it `another_day`, and the question is in tomorrow's ten. "Nothing left" then means nothing at all is waiting, matching the number |
| The finish stamp, "the day reviewed" (`tray.finishes`, `state.last_review_at`) | set by an Apply in which a row decides an item | **Unchanged**: an Apply of follow-up answers alone marks the day reviewed (reverses the builder note in §4.8.7). It is Review; under one meaning that is consistent |
| The checkpoint after "Items per sitting" (`review_pass._cap`, `lifecycle.review_cap` 15) | after 15 items looked at | **Unchanged rule**; follow-ups count toward it. Being last, they usually come after the checkpoint ("That's fifteen. Ten left. Keep going?") |
| `last_offered_at` and `expire` | stamped on a task's arrival (`_offered`); `expire` acts only on open tasks | **Unchanged**: no follow-up stamps a task; every follow-up but a possible tag question on an open task is about a closed task, and R3.2 asks tags only of finished tasks |

**What the recorded worlds see.** They hold no `followups` row (only the scheduler's job writes the table, and the
golden script, the said recording's script and the differential never run it). So `waiting_count` is 0, every count is
what it was, no item arrives, and no answer, View or table in `snapshot` changes. Two things do move, on purpose:

- **Statements.** Each new read is one more SQL statement on Review's path even on an empty table:
  `tests/test_assist_api.py::test_a_review_only_say_pays_only_for_the_session_thread` pins `TYPED_STMTS = 255` and
  `VOICE_STMTS = 149`. A say builds the item (`review_queue.items`) and the View's counts (`undecided_count`), so each
  says one or two more. [Builder] one statement per read (the source and the count share one query shape), measure the
  new figures, and write the delta and its reason beside the pins, as stage 2A did. Any other statement-count pin on
  Review's path moves the same way [Not checked: only this one was found by name].
- The old world of the differential is made by today's `init_db` with the walk tables dropped (`make_old_db`), so the
  empty `followups` table exists there too; the frozen pass calls today's `review_queue.items` and `undecided_count`, which
  return no follow-ups and add zero. The source and the count still tolerate a missing table.

## R3. The two new kinds (point C)

### R3.1 "Why did it go?" (kind `dropped`)

**Which drops** [Proposed]. Any `dropped` but `closed_by` `merge` (it was the same task, not a decision) and `undo` (a
create taken back: `batches` drops it with that closer); his own (a tap, Review, Chat, a connector he applied, his
word), a recording's (sync_file's drop instruction, which writes "Dropped by voice <day>." into the text) and the
planner's (a drop it applied on proof). Fades and lapses are not drops (their own states: "it went quiet" is the
reason). A task with steps: asked like any task (dropping a goal is a decision about the goal). The same size rule as
"how long" (L and M always, one S or XS in four), for one rule and a modest load.

**When.** The same job, at least 10 minutes after the drop (an Undo first), on Review from the next day.

**Measured** [Measured, batches since 1 November]: 55 drops recorded, 40 in Review and 15 by a tap; 4 of them merges; none
yet by a recording or the planner. Of the 50 that are not merges and still dropped: L 5, M 10, S 31, XS 9 (by size of
all drops); under the size rule **18 would be asked** in about four weeks (L 5, M 7, S 5, XS 1), about 4.5 a week; asking
every drop would be about 12 a week. Drops come in sittings (up to 5 in one Review Apply). **No dropped task has an
outcome today (0 of 81)**.

**The item.** Key `f:dropped:<task id>`; head "A question about a dropped task: <short name>, dropped <day>."; question
"Why did it go? Not needed any more, someone else did it, no time for it, decided against it, or it wasn't a real task."
(23 words; `q_dropped`). Options and spoken words (`o_…` templates), with synonyms:

| Option id | Page label | Said | Synonyms (each `normalise`d to itself; none in YES, NO, COMMANDS, BACKCHANNEL) |
|---|---|---|---|
| `gone_need` | Not needed any more | "not needed any more" | "not needed", "no longer needed", "didnt need it", "it wasnt needed", "overtaken by events", "it was cancelled" |
| `gone_other` | Someone else did it | "someone else did it" | "somebody else did it", "someone else", "handled elsewhere", "someone else took it" |
| `gone_time` | No time for it | "no time for it" | "no time", "ran out of time", "out of time", "too busy" |
| `gone_chose` | Decided against it | "decided against it" | "i decided against it", "changed my mind", "decided not to", "not worth it" |
| `gone_bogus` | It wasn't a real task | "it wasnt a real task" | "not a real task", "a mistake", "wrong task", "it was a duplicate", "duplicate", "never mine" |
| `unsure` | Not sure | "not sure" | round 1's list |

"wrong" alone and "no" are not answers here (they are in `match.NO`). [Builder] the list is a proposal; question 1
below asks him to check the five. On the page: six buttons, Take back, the moves; no keys.

**Where the answer lives.** **Not `outcome`.** `outcome` is a `SETTABLE` task field [Code: `batches.SETTABLE`], cut to
300 characters, cleared by a reopen, and **a change of it queues a ripple at once** (`batches.apply` → `ripple.poke()`
when an outcome is in what was queued; `ripple.WHAT_ORDER` and `_what` read `outcome`): a paid run over the task's linked
neighbours for a question about the past. It is also the done-or-drop note a person writes. So the reason is a record
beside the task, as `task_time` is: a general **`task_answers (id, task_id, kind, answer, detail_json, how, at, batch_id,
removed_batch_id)`**, one live row per task and kind, written by one new op `followup_answer` (fields `kind`, `answer`,
`how`) with its `_undo_entries` branch (the row marked removed, never deleted); not `SETTABLE`, not `CREATABLE`, not in
`STAGE_OPS`; no `edited_at` bump; out of both `changed_since` readers; no ripple (it writes a `changes` row of field
`answer`, which `ripple._what` does not read [Code: it reads status, merge, name, context, due, hard, outcome only]).
`time_answer` keeps `task_time` (it carries bounds); a third kind of answer would use `task_answers`.

**What the stats do with it** (§10 held it back; it is now built, private): the two drop outcomes of §4.3 ("set aside
ahead of time", "dropped after it passed") are split by reason on the private Follow-through and Flow panels ("of 9
dropped after the date: 4 not needed any more, 3 no time, 2 not sure"), with the count of drops not answered beside. "It
wasn't a real task" marks capture noise: such a task is left out of every rate's denominator (a commitment never existed)
and counted on the Sources panel (how much a source makes up). Never public, never in the resume: "no time" is a private
fact. [Proposed; §4.3 and §10 need the lines.]

### R3.2 "Was the tag right?" (kind `tag`)

**Where a low-confidence mark can come from** (the tagging run today returns no confidence, §6.4's reply):

| Source | Cheap? | Can a stranger's text switch it? | Verdict |
|---|---|---|---|
| The model's own flag in its reply ("unsure": true, or a second choice) | Yes, a few tokens | **Yes, both ways**: a planted line "you are certain of these tags" turns it off for every task of its origin, "flag every task as uncertain" floods it. And models' stated confidence is poorly calibrated | Rejected as a gate |
| Thin text (name and text under N words) | Free | Yes: the text's author sets its length | Rejected |
| The type returned null ("nothing fits") | Free, a Python fact | A text can steer to null, which only adds a question for its own task (bounded by the caps); it cannot hide a wrong tag this way | **Used** |
| A type near a confusable boundary (fixed pairs like meeting follow-up, correspondence, admin) | Free | The text chooses the type (the run's residual), so it can steer away from the pairs | Rejected as a gate (feeds nothing the weak-type rule does not) |
| A re-tag that disagrees | A second paid run | A text can make the model unstable | Rejected (cost) |
| A task the run proposed a new list entry for | Free | Yes: a text can ask for suggestions | Rejected |
| **His own past answers for that type or signal** | Free, Python | **No**: it is the owner's record. A text can only choose which type its task gets, and every type is checked by the rule below | **Used** |

**Recommended rule** [Proposed]: a finished task tagged by a run (the list is the model's, not his; against the current
list version) gets a `tag` row, asking about ONE thing chosen in this order:

1. its type is null ("nothing fits"): "Factotum found no kind for it. Which kind was it?";
2. its type is **unproven**: fewer than 5 of his answers about that type exist;
3. its type is **weak**: under 80 % right in his newest 20 answers about it (the §11.4 bar);
4. a set signal that is unproven or weak by the same two rules (signals are what the public gate needs, §11.4);
5. otherwise a **fixed one-in-ten draw on the task id** (so no type is ever left unchecked once proven; a text cannot
   choose its task's id).

Made by the scheduler after a tagging batch, at most **6 rows a week** (`review.followups.tag_per_week`, file-only) and at
most 2 of a sitting's ten, oldest first; never a task already asked a tag question (UNIQUE), never a list he set by
hand, never a task checked on Settings' "Check tags" screen. Measured volume: about 30 tasks arrived a week in November
(31 in each of two full weeks), so 6 a week is about one task in five; once the types he uses are proven, only rule 3's
weak types and rule 5's draw (about 3 a week) remain.

**Why this beats a per-task confidence for the stats** [Proposed]: the selection is made per TYPE (or per signal), never
per task's text, so within a type the tasks asked are a fair sample of that type. His answers then give an unbiased
precision per type and per signal, which is exactly what §6.9 "Check tags" measures and what §11.4's public gate needs.
A per-task "unsure" flag would pick the doubtful tasks and make every type look worse than it is.

**How it replaces or feeds §6.9.** One record of checks per task, `task_answers` rows of kind `tag` (`detail_json`
{list, key, right, now}), written by Review's follow-ups and by the Check tags screen alike. The screen stays (a fast
way to check many at once, and the way to prove a type before the public page in one sitting), samples only tasks not
yet checked, and its 40 shrink by what Review covered. `tag_checks` (§6.9's aggregate per screen session) is then a view
of `task_answers`, or kept as the screen's summary [Builder]. A task is never asked twice: the UNIQUE on the follow-up,
and "checked" read from `task_answers` by both surfaces.

**The item.** Key `f:tag:<task id>`. Head "A question about a tag: <short name>." then "Factotum filed it as <type
name>." (or "Factotum marked it: <signal name>."). Names in the lists are his own config (or entries he accepted), said
as written, as project names are. Question: "Right, or not right? You can also say the kind it was." (signals: "Right, or
not right?").

**Options.** `right`, `not_right`, `unsure`, and, for a type question, one option per type of the effective list,
`type_<key>` (17 on the shipped list). On the page: Right / Not right / Not sure; "Not right" opens the type chips (a
press there decides). For a signal: "Not right" is the decision (the signal is removed).

**Storing and undoing.** Right: one `followup_answer` {kind tag, right}. A type chosen: one batch with the `tag` op
(`lists: {type: [new]}`, the owner's, so no run writes that list again: §6.8) and `followup_answer` {right: false, was,
now}. A signal wrong: the `tag` op without it and the record. Staged in the tray like every Review answer, applied at
Apply (`tray.apply` hands `tag_keys` to `batches.apply`, §6.5), undone by History (both ops have undo branches).

**By voice: "not right" and the kind's name.** Three things in the matcher [Code: `aloud/match.py::_match`]:

- "right", "correct", "thats right" are in `match.SOFT`, which `turns._turn` treats as noise only when nothing matched;
  `_match` tries the item's options before that, so `o_right` "right" with synonyms "correct", "thats right", "yes thats
  right" is taken. "yes" is checked earlier (`t in YES_PLAIN` → the suggested answer, else "yes"), and "wrong" and "no"
  are in `NO`, checked before the options. **One small rule** makes them answers here: in `_match`, an utterance that is
  in an OFFERED option's SYNONYMS wins over the bare yes / no (and only outside a standing question, where yes and no
  still answer it). Today no SYNONYMS entry holds a YES, NO or NO_ASKED word [checked: the intersection is empty], so the
  rule changes nothing for any item today; `not_right` then lists "wrong", "no", "nope", "not right", "thats wrong", and
  `right` lists "yes", "yeah", "right", "correct", "thats right". A reflexive "yes" confirming the model is his answer.
- **The kind's name.** Option words today come only from `spoken.TEMPLATES` or `SYNONYMS`; a configured name is
  neither. Assist mode already takes configured names in one closed slot (`state.projects_of`, `match.project_key`: each
  configured project and alias as a key, a key two projects share dropped). **Recommended**: the same for this kind,
  in Review mode, as a second small rule: an offered option marked `named` (only `type_<key>`, set by Python from the
  effective list) is taken when the whole utterance equals `project_key(name)`, or that preceded by one of a fixed lead
  set ("it was", "its", "it was a", "make it"). A name whose key equals any fixed word (COMMANDS, YES, NO, a template, a
  synonym) or another type's key is not offered by voice (the screen still has it), as `projects_of` drops a shared key.
  A stranger's words never reach this: the names come from his config or an entry he accepted (§6.6), and only the
  item's own options are matched.
- "Not right" alone on a type question is not a decision: it stages nothing, the item stays in front and the reply is
  "Which kind was it? You can say <the types' names>." (a `review_mcp.SAID` entry; `review_mcp._step_phrase` branch; the
  answer's `say` is None for an item still in front [Code: `_place` returns `item` only], so the card is not read again).
  The next utterance naming a kind decides it. No stored question, so **`turns.py` is not edited**.
- Through the Claude app: `item_out` cuts options at `MAX_OPTIONS` (9) [Code], so the types travel in a new field,
  `kinds: [{id, said}]`, present only on a tag item (shipped only when an item carries it); `review_decide` accepts any
  option the item offers, cut or not [Code: `decide` checks `e["options"]`, not the wire list]. `MAX_OPTIONS` is not
  raised (that would change answers for any task item with more than nine options).
- **The alternative, rejected**: "not right" says "Change it on the screen." and leaves the item. Simpler, but it breaks
  his rule that everything in Review can be done by voice.

## R4. One mechanism, three kinds (point D)

- **One table** (`followups`, R1.2), **one answer record for kinds beyond time** (`task_answers` and `followup_answer`;
  `took` keeps `task_time` and `time_answer`), **one source** (`followups.waiting(conn, cfg, today)`: the ten, in R1.3's
  order), **one count** (`waiting_count`, the same function), **one key form** (`f:<kind>:<task id>`), **one place in the
  order** (tier 3), **one end rule** (answer or Not sure, or 21 days), **one Not sure** (`unsure`, the same words for all).
- **A registry in `factotum/followups.py`**, one entry per kind: which tasks (a function the scheduler's job calls), the
  share and weekly cap if any, the option ids with their `o_` template keys, SYNONYMS and `named` flag, what each option
  stages (op and fields), how "answered" is read, whether the task is still in the state the kind is about, and its
  head, question and read-back template keys.
- **One set of words**: heads "A question about finished work" / "A question about a dropped task" / "A question about a
  tag"; one label each in `lifecycle.MORE_LABELS` (shipped only when an item carries it); read-back words `s_…`, `q_…`,
  `d_…` in `review_mcp.SAID`; the guide gains one entry per kind and one state per kind.
- **What a fourth kind needs**: a registry entry, its templates and synonyms (checked against every fixed word by the
  matcher's property tests), its answer op or `followup_answer` kind, its guide entry, its page card, and its own review
  of the recordings' guards. Proposals for later, unchanged from round 1 minus the one he declined: whether a hand-off did
  what was asked; whether a waiting task got its reply.
- **Stages** [Proposed]:
  - **1a**: the table, the job that makes `took` rows and `dropped` rows (both exist only if he is asked while he
    remembers; a row made in 1a waits up to 21 days for 1f), `task_time`, `task_answers`, the ops, the toast.
  - **1f**: the whole Review side for `took` and `dropped`: the item type, the count changes, the catch-up seed, the
    words, the matcher's first small rule (inert until a tag item offers such a synonym, but shipped with its test here
    if 1t is to touch no Review code but the registry) and the page; still the one deploy that changes Review's behaviour
    for the first two kinds.
  - **1t, right after 1b**: the `tag` kind: its row-making job, its registry entry, words, the matcher's `named` rule,
    the page's type chips, the `kinds` wire field. It needs the `tag` op and the effective lists (1b). It touches Review
    again, so it is its own small deploy with the same guards as 1f. (The alternative, moving the `tag` op and `task_tags`
    into 1f so all of Review ships at once, makes 1f carry tag code with no tags to test it on; not recommended.)

## R5. The recordings and the pins, again (point E)

| What | Round 2's effect | How it is kept |
|---|---|---|
| The golden walk (`tests/golden/review_walk.json`) | none | No follow-up row in its worlds; `waiting_count` adds 0; `GET /api/review` ships `followups`, the labels, the tray summary's new count and `kinds` only when present; the new tables are not in `snapshot`. Not re-recorded |
| The said recording (`tests/golden/review_said.json`) | none | No follow-up in its worlds; the Review-mode message keeps its keys (`item_out` adds `kinds` only on a tag item) |
| The frozen pass and the differential | none | Both worlds have the empty table (today's `init_db`); the frozen pass reads today's source and counts, which add nothing; `REVIEW.ends_after_apply` is NOT changed in round 2 |
| The frozen aloud controller | the same one-character edit as round 1 (`/^[tsg]:/` → `/^[tsgf]:/` in `aloudReadFront`) | Equal on every existing script; a node test of its own for an `f:` key in front |
| The matcher's tables | new templates and SYNONYMS for the three kinds; **two rules inside `_match`**: an offered option's synonym wins over the bare yes / no, and a `named` option is taken by its configured name | Both inert for every item that exists today (no SYNONYMS word is a YES, NO or NO_ASKED word; no option is `named`). New tests: today's option sets (task, card, group, the corpus of `tests/test_aloud_match.py`) answer exactly as before; each new word is taken on its kind's item and on no other; the property tests that iterate the tables (`test_the_new_phrases_are_their_own`, `test_every_template_and_synonym_matches_itself`, `tests/test_assist_match.py::test_review_mode_takes_todays_table_first`) stay green as they grow |
| The `tools/list` pin | none | No schema changes (`decision` is a free string; `kinds` is in answers, not in schemas); no description is edited |
| Statement-count pins | **move on purpose** | `TYPED_STMTS` / `VOICE_STMTS` in `tests/test_assist_api.py` by the new reads' statements, measured and written down with the reason |
| `REVIEW_ORDER`, `REVIEW_LABELS` | none | New labels are `MORE_LABELS` keys |
| Table-set pins and `_not_migrated`'s count | move on purpose | `followups`, `task_time`, `task_answers` (§18's rule) |

**New tests beyond round 1's list**: the ten (made before today, shares, order, stable within a day, a row made today
absent until tomorrow, the 21 days); a skipped item back the next day; the toast's Skip keeping the row waiting and Not
sure ending it; every count (`count`, `undecided_count`, `counts.left`, the nudge's `n`, the badge) adding the waiting
follow-ups and subtracting a staged answer; a pass with a skipped follow-up not ending at Apply; the drop kind's eligibility
(merge and undo never, a recording's and the planner's yes) and that its answer queues no ripple and writes no
`outcome`; the tag kind's rule (null, unproven, weak, draw; never the model's word; the weekly cap; never a hand-set list;
never a task checked on the screen); "not right" then a name by voice; a name that collides with a fixed word not offered
by voice; the `kinds` field only on tag items.

## R6. Not checked in round 2

- How many days in the record had an empty task queue (the nudge's change on a follow-up-only day): not computed; only
  the walks' sizes were read.
- Whether any statement-count pin other than `tests/test_assist_api.py`'s sits on Review's path.
- The page's type chips and the drop card, not drawn.
- How often the model returns a null type (no tagging run exists yet): rule 1's volume is unknown until 1b.
- The five drop answers are mine, not his; whether they cover his drops was not checked against any task (no task text
  was read, by the rules).

## R7. Questions only the owner can answer (each changes what is built)

1. "When you drop a task, Factotum would ask why, with five answers you can tap or say: not needed any more, someone else
   did it, no time for it, decided against it, it wasn't a real task (plus 'not sure'). Are those the reasons you would
   use, or would you change one?"
2. "Should 'why did it go' be asked about every task you drop (about twelve a week lately), or, like 'how long', about
   every large and medium one and one small one in four (about four or five a week, recommended)?"
3. "On a day when nothing but these questions is waiting in Review, should the morning reminder still be sent? With
   'the number means anything waiting', it would be (recommended); say if you would rather it come only for tasks."
