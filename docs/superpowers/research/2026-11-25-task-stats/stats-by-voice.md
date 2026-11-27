# Stats by voice, freely queried through Claude, built now (research, 2026-11-26)

Question: the owner answered §9.1 and Open 4 / Open 7 of the stats design
(`docs/superpowers/specs/2026-11-25-task-stats-design.md`): "I'd rather that the stats were capable of being freely queried by
voice, but it would be acceptable to have a few fixed spoken questions" and "Yes, free-form voice questions should go through
Claude, and we should build that in now." So a question in his own words, through the assistant's model, is in, built with the
first releases; the free fixed asks are welcome beside it. This report designs it so a builder can plan it, checked against the
code at `1e397d0`, and says where it sits in the stages.

Method: read the spec (§0 to §4.7, §8, §9, §9.1, §9.2, §19 to §24) and `voice-and-recent-work.md`; read
`factotum/mcp_server.py` (`assistant_view`, `ASSIST_VIEWS`, `VIEW_WORDS`, `ASSISTANT_TOOLS`, `aloud_names`, `ASSIST_ONLY`,
`_offered`, `ALOUD_RECORDS`, `Record`, `_record`, `_landed`, `dispatch`'s aloud `tools/list`), `factotum/aloud/assistant.py`
(`clean_sentence`, `claim_tier`, `MAX_SPOKEN`, `names_task`, `owners_span`, `message`, `_assist_message`, `_model_sentence`,
`_viewed`, `_release`, `_quiet`, `_after_tool`, `_after_handoff`, `_say_view`, `_say`, the budget constants),
`factotum/aloud/assist.py` (`take`, `_turn`'s dispatch table, `review_row`, `LEFT_OVER`, `EXAMPLES`, `_T`),
`factotum/aloud/match.py` (`Ask`, `ASSIST_KINDS`, `SESSION_ASKS`, `VIEW_ASKS`, `REFERENCES`, `_slot`, `_fit`, `_PATTERN`,
`_assist_rows`, `match_in`), `factotum/aloud/state.py` (`MatchState`), `factotum/views.py` (`resolve`, `_pick`, `_projects`,
`_people`, `_back_window`, `BACKWARD`), `factotum/spoken.py` (`view_count`, `minutes_words`, `window_words`, `_pauses`,
`_project_words`, `MAX_LIST_SAY`, `FORBIDDEN`), `factotum/dates.py` (whole file), `factotum/review_mcp.py` (`speakable`),
`prompts/assistant.md`, `factotum/aloud/guide.py`, `factotum/aloud/report.py` (`ASSISTANT_PRUNED`), `factotum/chat.py`
(`ORIGINS`, `BOX_ORIGINS`, `PLACE_TEXT`, `search_place`), `factotum/web/app.js` (`ALOUD_TALK_TABS`, `voiceGuideHtml`), and the
tests that pin each (`tests/review_said.py`, `tests/test_review_said.py`, `tests/test_aloud_assistant.py`,
`tests/test_assist_assistant.py`, `tests/test_mcp_aloud.py`, `tests/test_mcp_assist.py`, `tests/test_assist_schema.py`,
`tests/test_handoff_draft.py`, `tests/test_handoff_surfaces.py`, `tests/test_lookups.py`, `tests/test_sources_session.py`,
`tests/test_voice_guide.py`, `tests/test_catalogue.py`, `tests/test_assist_step.py`, `tests/test_spoken_views.py`,
`tests/test_review_walk_parity.py` with `tests/golden/review_walk.json`). Counts from the live database read once through a
`mode=ro` URI (counts and shapes only). Nothing was changed; no command of the app, no server, no test and no Claude run was
started.

Labels: **[Verified]** read in the code or counted; **[Inferred]** follows from what was read, not run; **[Not checked]** said
where it matters; **[Call]** a choice this report makes that a builder builds unless the owner says otherwise.

---

> **Round 2 (2026-11-26, at the end of this file) follows the owner's three answers and REPLACES parts of round 1:** §0 item 4
> ("Assist mode only"), §1.4 (Review mode refuses), §6's "only when `review` is False", §10.2's prompt line 4, §10.6's
> paragraph on Talk, §11's "what he hears" for 1v, §12's "Left unbuilt" items on Review mode and Talk, and the three questions.
> Everything else in round 1 stands. Read round 2 for those parts.

## 0. The recommendation, in one page

1. **One new aloud tool, `assistant_stats`, shaped like `assistant_view`.** The model picks a figure from a closed list (each
   tied to one engine panel), passes the owner's words for the span, a comparison and a project or person, and a split from a
   closed list. **Python resolves every word, computes with `stats.compute`, and Factotum says the sentences.** The model is
   handed no number, only what was understood; its own words after the call are kept unsaid (as after a view).
2. **One sentence builder, `stats_words.answer`** (a pure module beside `spoken.py`), used by the tool, by the free fixed asks
   on the fast path, and as the lead of the typed box's answer on the Stats tab. Counts only, never a percentage; the two
   follow-through classes always in two sentences; the span said first in Factotum's words; at most sixty words; no colon or
   dash; "More on the Stats tab." when anything was left out.
3. **Free fixed asks beside it** (`match.STATS_ASKS`, a new `Ask` kind `stats`): "how was my week", "how was last month",
   "how is my follow through", "how many did I finish in October" and a few more, plus **free follow-ups** right after a stats
   answer ("and last month", "what about October", "split that by project").
4. **Assist mode only.** A Review-only session keeps its 31 tools and its prompt behaviour; Review mode takes nothing new;
   `turns.py`, the said recording, the golden walk and the frozen page controller are untouched. No new column on
   `aloud_sessions` (the golden walk records that row whole: §10.4), so the last stats ask lives in one small additive table.
5. **A backward span reader, `dates.resolve_period`**, new and separate: `resolve_spoken`, `resolve_window` and
   `views._back_window` are not edited, so Review aloud and the views answer exactly as today.
6. **Stage: its own deploy, "1v", straight after 1a**, built in parallel on its own branch, not waiting for 1a to be "in use
   for a while" nor for Open 1 and Open 3 (the voice says the tab's numbers with the tab's notes; when a definition changes,
   both change). Tag figures (kinds, skills, signals) are in the tool's list from 1v and answer "once your tasks are tagged"
   until 1b. Cost: free for the fixed asks and follow-ups; a question in his own words is one voice turn, **about one cent in a
   warm session, six to ten cents if it is the session's first sentence** (estimate from the 13 measured turns, §9).

---

## 1. The tool the assistant's model calls

### 1.1 What exists to copy [Verified]

`assistant_view` (`mcp_server.py:2019-2110`) is the model: it takes a view's NAME from an enum (`ASSIST_VIEWS`) and `words` as
the owner said them (`VIEW_WORDS`: project, window, person, q; `minutes` an int), refuses any id-like word (`_ID_IN_WORDS`),
resolves them in Python (`views.resolve`), checks it is an Assist-able session (`_assist_row`, `assist_ok`), allows one per
Claude turn (`claude_viewed` read before and again inside the guarded write `_rv._tx(ctx)`), stores what the server will say
(the list walk), sets `claude_viewed = seq`, and answers the model with a status and `say: "Factotum says the list to the
owner now…"`. The API side (`Assistant._after_tool` → `_say_view`) reads back what was stored, builds the words itself and says
them; once `claude_viewed` is the turn's seq, `_viewed` is true and every later model sentence goes to `_quiet` (kept unsaid).

### 1.2 `assistant_stats`

```
@tool("assistant_stats", _STATS_DESC,
  {"figure": {"type": "string", "enum": FIGURES},
   "words":  {"type": "object", "additionalProperties": false, "properties": {
                "period":  {"type": "string", "maxLength": 80},     # the span as he said it ("last month", "October", "since Monday")
                "compare": {"type": "string", "maxLength": 80},     # another span as he said it, or the word "before"
                "project": {"type": "string", "maxLength": 80},     # a project as he said it
                "person":  {"type": "string", "maxLength": 80}}},   # a person as he said it (figure people only)
   "split":  {"type": "string", "enum": SPLITS},
   "top":    {"type": "integer", "minimum": 1, "maximum": 3}},
  ["figure"], skill_only=True, assistant_only=True, annotations=WRITES)
```

`WRITES` because it writes `claude_viewed` and the stored ask, as `assistant_view` does.

**The figures** (`FIGURES`, a closed tuple; each names exactly one engine panel of spec §9 and the rows it reads):

| Figure | Engine panel | What is said | Splits allowed | Exists from |
|---|---|---|---|---|
| `flow` | Flow | came in, finished, dropped, let go; open now and overdue now when the span ends today; open at the start when he asks how the load changed | project, area, source | 1v |
| `finished` | Flow | finished and dropped only | project, area, source, type, skill | 1v |
| `follow_through` | Follow-through | outside deadlines and his own commitments, two sentences; within a day beside on time; the day-unknown count when there is room | project (top 1 per class) | 1v |
| `went_past` | Follow-through | per class, commitments that went past their day (late, dropped after it passed, lapsed, open overdue) | project, area (top 1 per class) | 1v |
| `effort` | Where it went | the order of projects or areas by estimated effort, never hours worked, with the estimate's label | project, area, type | 1v |
| `meetings` | Where it went (recorded meetings) | recordings and their length, "about N hours", said as recorded meeting time | project | 1v (lengths kept from 1a's deploy) |
| `kinds` | Kinds and skills | finished tasks by type, with how many are tagged | none (it is a split) | answers "once tagged" until 1b |
| `skills` | Kinds and skills | skills by finished tasks | none | until 1b, as above |
| `signals` | Signals | signals by finished tasks | none | until 1b, as above |
| `goals` | Multi-step work | multi-step tasks reached, in progress, long-term goals among them; counts, never names | project | 1v |
| `sources` | Sources | tasks by source group and how they ended | none (it is a split) | 1v |
| `turnaround` | Days from asked to finished | the median days, with the recording lag sentence | source, size | 1v |
| `reviews` | Rhythm | Review sittings, items decided, voice sessions | none | 1v |
| `people` | People | open tasks owed and waited on, top one or two names | none (it is a split by person) | 1v |
| `estimates` | Your estimates | per size, the middle half of his answers in the answers' words, with the count | size | 1v (needs answers) |
| `proposed` | What Claude proposed | offered, accepted, dismissed, undone | kind | 1v |

**The splits** (`SPLITS`): `none`, `project`, `area`, `source`, `type`, `skill`, `signal`, `person`, `size`, `kind`. A figure
with a split it does not allow is refused (`not_a_stat`), never silently changed. `top` (1 to 3, default 2) is how many rows of
a split are said.

**Resolution in Python** (one pure function, `stats_words.resolve(conn, cfg, today, args)`, used by the tool and by the API
side, so both read the call the same way):

- `period`: `dates.resolve_period` (§7). Absent: the figure's default span [Call]: `flow` and `finished` this week (the tab's
  "This week": since the week's first day), every other figure this month. The head says the span, so he hears what was
  assumed. A span wholly in the future is refused `future`; a span the reader cannot read is refused `no_period`.
- `compare`: the word `before` is the engine's "period before" (same length, ending the day before); anything else is read by
  `resolve_period` too (two named months compare month with month, which the engine's "period before" does not: November is
  30 days, so its period before is 2 to 31 October). Two explicit ranges mean two `compute` calls on one `read`.
- `project`: `views._pick(words, views._projects(cfg))` (exact name or `heard_as` alias, else the one close candidate, else
  two candidates) [Verified that `_pick` and `_projects` exist and are what `views.resolve` uses]. Two candidates: refused
  `which_project` with the two configured names (config words, safe to hand the model, as views do). A project filter is the
  split-by-project row of that project; no new engine parameter is needed.
- `person`: matched against the engine's People rows (the people the tasks know), exact or one close candidate, never an
  address. Two candidates: refused `which_person` with the two names, the answer marked `data` (others' words), as
  `assistant_view` does with `force=bool(r.candidates)`.
- Every word string is checked as `assistant_view` checks `words`: a string, stripped, at most 80 characters, no id-like text
  (`_ID_IN_WORDS`), else `not_a_stat`.

**Mode and session.** `_assist_row(ctx)` must have `assist_ok` 1 and `mode` `assist` (as `lookup_request` checks), else
refused `stats_review` ("In Review there are no statistics. Nothing was said.", told to the model). One per Claude turn,
sharing `claude_viewed` with `assistant_view` [Call]: a turn makes one list or says one statistics answer, never both (sixty
words each is already a long turn). The check is read before and again inside the guarded write, as `assistant_view` does.

**The write** (inside `_rv._tx(ctx)`: the guard first): set `claude_viewed = seq` (`WHERE claude_seq = seq`), and insert the
resolved ask into the new table `assistant_stats` (§4) with `by = 'model'`. Nothing else is written.

**What it returns to the model** [Call: no numbers]:

```
{"status": "said", "understood": {"figure": "flow", "period": "month", "compare": "month", "split": "none", "project": "<configured name>"|null},
 "say": "Factotum says the numbers to the owner now. Say nothing more this turn."}
{"status": "refused", "problem": "no_period" | "future" | "not_a_stat" | "which_project" | "no_project" | "which_person" | "no_person" | "stats_review",
 "candidates": [...]?}
```

No count, no rate, no person's name in `said`. The model never holds a figure it could misquote in a later turn; a follow-up
that needs a number calls the tool again. `understood` holds keys and configured names only, so it is not marked as data;
a refusal with person candidates is (`_rv._with_data(out, force=True)`).

**Its `Record`** (`ALOUD_RECORDS`; the `assert set(ALOUD_RECORDS) == …` at import must name the new tuple):

```
"assistant_stats": Record(lambda r: [], lambda r: bool(_one(r, "candidates")) or _DATA(r), "view", "statistics",
                          ref=lambda a, r: a.get("figure") if isinstance(a.get("figure"), str) else None)
```

No task id is returned, so nothing is recorded "seen"; `kind` "view" is already in `focus.READ_KINDS` and is written only when
`others` is true (a person candidate). `_landed` gains the status `said` (so a failed record after the write answers
`done_unrecorded`, as for a list).

**Where it is offered.** A new tuple `STATS_TOOLS = ("assistant_stats",)`, NOT in `ASSISTANT_TOOLS` (the Review-only 31 stay
31), added by `aloud_names` for every session with `assist_ok` 1, unconditionally (it costs nothing by itself, sends nothing and
writes no task) [Call: no Settings switch]. `_offered` and `dispatch`'s aloud `tools/list` (`ASSISTANT_TOOLS + OUTSIDE_TOOLS +
HANDOFF_TOOLS`) gain `STATS_TOOLS`; `ASSIST_ONLY` gains the name; `ALOUD_DESC` gains `_STATS_DESC`. Because it is
`skill_only` and `assistant_only`, `_offered` refuses it to the connector and the skill: their `tools/list` (the bb3ab54
byte-for-byte test) is not changed by this tool [Verified: `_offered` line 255-259].

### 1.3 The API side: `_after_stats`

In `Assistant._after_tool`, a branch for `assistant_stats` (read as the result of ITS call, by id, like the others):

- `said`: `t.after_view = True`, `self._release(t, conn)` (what the model held is kept unsaid), then read the row of
  `assistant_stats` for (session, this seq) on the turn's own connection (believed only when it is this turn's, as `_say_view`
  checks `claude_seq` and `claude_viewed`), `stats.read` + `stats.compute` on that connection, `stats_words.answer(...)`, and
  `self._say(t, text, conn, "server")` sentence by sentence into the card, exactly as `_after_handoff` says its server words.
  A person said marks the reply as others' (`t.others`, `t.reply._set(others=True)`).
- `refused`: nothing is said by the server; the model's one sentence comes next and is judged by the rule of §3.
- Any exception: one stderr line naming the type, the turn goes on (as `_say_view`).

### 1.4 What a Review-only session and Review mode have

- **Review-only** (`assist_ok` 0): the 31 tools, no `assistant_stats`, no fast stats rows (`match_in` IS `match` there). Its
  prompt gains one scope line (§10.2): it cannot give statistics, the Stats tab has them.
- **Review mode with `assist_ok`**: the tool is in the process (decided at its start) but refuses `stats_review`; the fast
  rows are not tried (`_assist_rows(review=True)` gets no stats row; `review_row`'s `LEFT_OVER` is unchanged). "How was my
  week" during Review aloud is therefore a paid turn whose model says in one sentence to ask outside Review. Left so on
  purpose (§12, and question 3 for the owner).

---

## 2. Who says the numbers: the grammar

**Rule kept:** Factotum says names and facts; the model does not. Every number the owner hears in a stats answer is made by
Python from `stats.compute`'s answer, through `spoken.TEMPLATES` entries (new keys `st_…`), `spoken.view_count`,
`dates.say_day`, `spoken.minutes_words` and `spoken._project_words`. Nothing the model supplied is said (§5).

### 2.1 The shape

```
answer   := head  facts  [split]  [note]  [tail]
head     := SPAN "."                          e.g. "Since Monday."  "So far this month."  "In October."
          | SPAN " against " SPAN2 "."        e.g. "November against October."  "This month against the month before."
facts    := one to three fact sentences of the figure (§2.3); with a comparison each count is followed by ", against M"
split    := "Most were for {name1}, {n1}." ["Then {name2}, {n2}."] ["Then {name3}, {n3}."]   (top 1 to 3; names from config,
            a type or skill's configured name, a source group's word, a person's cleaned name)
note     := at most one: the imported era, the changeover, day unknown, how many are tagged, the recording lag, an estimate's label
tail     := "More on the Stats tab."          when a split row, a note or a fact was left out, or the panel holds more
```

### 2.2 The rules every answer obeys

1. **Counts, never a bare percentage**: "nine of eleven", never "eighty-two percent" (anti-goal 3 at any base). No template
   holds "percent" or "%"; a test reads them. A median is said as "half … took four days or less", the only fraction word.
2. **The two follow-through classes are two sentences**, each with its own base, never one figure, never added (§4.3 of the
   spec); "within a day" beside "on time" in the same sentence.
3. **The span first**, in Factotum's words built from the resolved dates, never from the model's string (§7.3): "this week"
   by voice already means two other things (forward for `due` in `dates.resolve_window`, the seven days ending today for
   `added` and `freed` in `views._back_window`) [Verified], so the head says which.
4. **Small numbers as they are**: "one of two on time" is honest and is said. Below the engine's floor of 10 the voice still
   says counts (it never says rates anyway); it adds no "more" or "fewer" judgement in a comparison, only "against".
5. **"Not enough records yet."** only when the record does not cover the span for that figure (the panel's `era`/`since`:
   own commitments before the history start; Review sittings before the first `review` walk; recording lengths before 1a's
   deploy; estimates under their floor), followed by one sentence saying from when it is kept ("Your own commitments are
   counted from November first."). A zero is said as a zero sentence ("Nothing you had taken on came due.").
6. **No hours worked, logged or spent** (anti-goal 11): hours are said only for recorded meetings ("time in recorded
   meetings") and for his own answers' ranges in their own words ("a few hours to about a day"). Effort is an ORDER ("most
   went to Project A, then Project B") with its label, never a total.
7. **No colon, semicolon, dash or quotation mark** as structure; names through `spoken._pauses` (a mark said as a comma), as
   the view words do. Full stops and commas only.
8. **At most sixty words** (`spoken.MAX_LIST_SAY`). Shed in this order until it fits: the note, the third split row, the
   second split row, a comparison's secondary facts (let go, open now), the within-a-day clause's ", and N within a day" is
   NEVER shed. The head, the first fact, both follow-through sentences and the tail are never shed; anything shed makes the
   tail "More on the Stats tab." [Call].
9. **Every sentence passes the existing spoken checks**: `review_mcp.speakable(s) == s`, no `spoken.FORBIDDEN` word, no
   digit but a year, no task name, no address (`tests/test_spoken_views.py::test_every_view_word_passes_the_spoken_checks` is
   the model for the new test).
10. **Others' words**: a person's name through the same cleaning the views use (an address-only person is "someone"), at most
    two, marked `from_others: ["people"]`; never a task's name (a multi-step task is counted, not named).
11. **Notes the record demands, at most one**: the imported era when the span reaches before the history start ("Before
    November first the records were imported from Notion."); the changeover ("Sixty-five closed when the list was moved are
    not counted."); day unknown ("Two more were finished with the day unknown, so they are not counted."); tags ("Twenty of
    them are tagged so far."); the lag ("A close is recorded when a sweep or your review sees it."). Which one wins when two
    apply: the one about the era first [Call].

### 2.3 Fact templates per figure (shape; words a builder may tune, rules not)

| Figure | Fact sentences |
|---|---|
| `flow` | "You finished {f}{, and dropped {d}}." "{N} came in." ["{g} were let go."] ["{N} are open now, {o} of them overdue."] ; asked about the load: "Open tasks went from {about }{a} to {b}." ("about" when the start is rebuilt, before snapshots) |
| `finished` | "You finished {f}{, and dropped {d}}." |
| `follow_through` | "Outside deadlines, {a} of {b} on time{, and {c} within a day}." / "No outside deadline came due." ; "Your own commitments, {a} of {b} on time{, and {c} within a day}." / "Nothing you had taken on came due." |
| `went_past` | "Outside deadlines, most that went past their day were for {p}, {a} of {b}." ; "Your own commitments, {p}, {a} of {b}." / "None of your own went past its day." |
| `effort` | "By estimated effort, most went to {p1}, then {p2}." + its label: "That estimate is from task sizes, not yet checked against your answers." or "…checked against {n} of your answers." ; large tasks left out: "Large tasks are not counted in it." |
| `meetings` | "{n} recordings, about {hours} in all. That is time in recorded meetings." |
| `kinds`, `skills`, `signals` | "Of {n} you finished, {a} were {t1}, {b} {t2}{, and {c} {t3}}." / before 1b: "Kinds of work come once your tasks are tagged." |
| `goals` | "{r} multi-step tasks were reached{, {l} of them long-term goals}. {o} are in progress." |
| `sources` | "Most came from {s1}, {a}. Then {s2}, {b}." |
| `turnaround` | "Half of what you finished took {d} days or less from when you heard of it." + the lag note |
| `reviews` | "{n} Review sittings, {m} items decided." ["{v} voice sessions."] |
| `people` | "Of your open tasks, {a} wait on {p1}{ and {b} on {p2}}." / "{p1} expects {a} from you." |
| `estimates` | "{Size} tasks took {low} to {high}, from {n} of your answers." / "Not enough answers yet for large tasks, {n} so far." |
| `proposed` | "Claude proposed {n}. You accepted {a} and dismissed {d}." |

### 2.4 Sample exchanges (counts and names are invented; projects are Project A and B, people Person A and B)

Each shows what is said, its path, and the word count.

1. **"How was my week?"** (fast path, a Thursday; `flow`, this week)
   "Since Monday. You finished eleven, and dropped two. Fourteen came in. Twenty-nine are open now, three of them overdue.
   More on the Stats tab." (22 words) Free.
2. **"How is my follow-through?"** (fast path; `follow_through`, default this month)
   "So far this month. Outside deadlines, nine of eleven on time, and one within a day. Your own commitments, four of five on
   time. Two more were finished with the day unknown, so they are not counted." (40)
3. **"How did November compare with October?"** (model; `flow`, period "November", compare "October")
   "November against October. You finished forty, against thirty-one. Fifty came in, against twenty-two. You dropped twelve,
   against nine. Before November first the records were imported from Notion. More on the Stats tab." (34) The changeover
   note ("Sixty-five closed when the list was moved are not counted.") would also apply; one note only, the era first, so the
   tail promises more. Model's own words: none said.
4. **"Which project slipped most?"** (model; `went_past`, split project, default this month)
   "So far this month. Outside deadlines, most that went past their day were for Project A, three of seven. Your own
   commitments, Project B, two of five. More on the Stats tab." (31) The two classes stay apart even here. "Slipped" is not
   `views`' "soft dates passed": the tool's figure name decides, and the fact sentence says what was counted.
5. **"What kinds of work did I do last month?"** (model; `kinds`, period "last month")
   Before 1b: "In October. Kinds of work come once your tasks are tagged. More on the Stats tab." After 1b: "In October. Of
   thirty-four you finished, twelve were writing, nine were coding, and six were meetings. Twenty-eight of them are tagged so
   far. More on the Stats tab." (33)
6. **"Am I finishing more than I take on?"** (model; `flow` with the load sentence, this month)
   "So far this month. Forty-one came in. You finished thirty, and dropped six. Open tasks went from about sixty-two to
   sixty-seven." (23) No yes or no: the counts answer it, and nothing grades him.
7. **"How much of my week was meetings?"** (model; `meetings`, this week)
   "Since Monday. Six recordings, about four hours in all. That is time in recorded meetings. Factotum keeps no record of the
   rest of your week." (26) No share: there is no denominator. In the first week after 1a: "Since Wednesday, when Factotum
   began keeping their length. Two recordings, about an hour and a half." Before any length is kept: "Not enough records yet.
   Recording lengths are kept from November twenty-seventh."
8. **"Who do I wait on most?"** (model; `people`, split person; the view "who am I waiting on" also exists)
   "Of your open tasks, four wait on Person A and two on Person B. More on the Stats tab." (18) Names cleaned and marked as
   others' words (§5).
9. **"What's my on-time percentage?"** (model; `follow_through`)
   Said exactly as sample 2. The model's own "Your rate is 82 percent" is never said (§3).
10. **"How productive was I this semester?"** (model)
    With a configured span (§7.2) named "this semester": "This semester, since August twenty-fourth. You finished one hundred
    twelve, and dropped thirty. One hundred sixty came in. Before November first the records were imported from Notion. More
    on the Stats tab." Without one: the tool answers `no_period`; the model may say one sentence with no number in it ("I
    can't tell which days this semester covers. Try since September."). No productivity score in either case (anti-goal 2).
11. **"And October?"** (fast follow-up, right after sample 1; `flow`, October)
    "In October. You finished thirty-one, and dropped nine. Twenty-two came in. Those records were imported from Notion." Free.
12. **"Split that by project."** (fast follow-up after sample 11)
    "In October. You finished thirty-one. Most were for Project A, fourteen. Then Project B, nine. More on the Stats tab." Free.
13. **"How many hours did I work this week?"** (model; `effort`)
    "Since Monday. Factotum keeps no record of hours worked. By estimated effort, most went to Project A, then Project B. That
    estimate is from task sizes, not yet checked against your answers." (37)
14. **"How was my week?" during Review aloud** (Review mode): not taken by the fast path; the model's process refuses the
    tool (`stats_review`) and says one sentence: "You can ask that with Talk outside Review, or on the Stats tab." A paid turn
    of about a cent.

---

## 3. The model's own words

**Options weighed.**

- *(a) Released unsaid after the tool, as after a view* [recommended]. The model's sentences after `assistant_stats` answers
  `said` go to `_quiet` (kept on the strip as `not_said`, cleaned, never said); a sentence written BEFORE the call is said only
  if it is the one sentence before (the existing Assist-mode rule: the first is said, the rest held to the turn's end and
  released quiet once a view was made). That is exactly what `_model_sentence`, `_viewed` and `_release` do today once
  `claude_viewed` is the turn's seq [Verified]; reusing `claude_viewed` gets it for free.
- *(b) The model may add one sentence of its own with no figure in it* (an interpretation: "Mostly coursework this month.").
  "Freely queried" is about what he can ASK, which (a) serves fully: any wording reaches any figure, span, comparison and
  split. What (b) adds is commentary, and the existing checks do not hold commentary to the anti-goals: `claim_tier` looks for
  staging claims, `names_task` for task names, `numbers` rewrites dates and phone numbers; nothing looks for "a lot",
  "better", "you're slipping", a merged rate in words ("most of your deadlines were on time"), or a figure the model inferred
  from `tasks_query` rows. A judgement word over counts is the "single score" anti-goal by the back door.

**Recommendation: (a).** The answer is complete without the model. What stands behind it:

1. `claude_viewed = seq` set by the tool inside its write → `_viewed` true → every later model sentence `_quiet` [existing
   mechanism; a test drives a stand-in model that writes "That's 82 percent." after the call and finds it unsaid].
2. **A new check for the refused path and for the one sentence before the call**: in a turn that called `assistant_stats`, a
   model sentence that holds a digit, a number word (one to twenty, the tens, hundred, thousand), "percent", "half", "most of",
   "rate" or "on time" is dropped, not kept (`assistant.STATS_NUMBER_RE`, read in `_model_sentence` before `_sentence`). A
   refusal sentence ("I can't tell which days this semester covers.") passes; "You finished about forty." does not.
3. The prompt lines of §10.2 (say at most one sentence before the call and nothing after; never count, add up or give a share
   of tasks yourself; never a percentage).

**What no check holds** (said plainly): a model that answers a stats question WITHOUT calling the tool (from `tasks_query`
rows, which carry no close date and read only the 400 newest closed rows) is held only by the prompt. A Python classifier of
"stats-like" sentences that silenced numbers in any turn was considered and is not recommended: the assistant says numbers
legitimately in other answers (a day, a time, "two tasks wait on her" from `focus_more`), and a pattern would cost more than it
holds. The paid check (§9.3) looks for exactly this.

---

## 4. Follow-up turns

**What carries the context.**

- *Model to model*: the kept-open Claude process IS the conversation (`runner.KeptOpen`, one process per session); it remembers
  its own last `assistant_stats` call and its `understood`. "And October?" re-calls with the same figure and period "October".
- *Fast path to model, and fast path to fast path*: a new additive table, not a session column:

```sql
CREATE TABLE IF NOT EXISTS assistant_stats (      -- the stats asks of a voice session, newest last (stats by voice)
  id INTEGER PRIMARY KEY, session_id INTEGER NOT NULL, seq INTEGER NOT NULL, by TEXT NOT NULL,   -- fast | model
  ask_json TEXT NOT NULL,                         -- {figure, period:{key,start,end}, compare:{key,start,end}|"before"|null, split, top, project}
  at TEXT NOT NULL);
CREATE INDEX IF NOT EXISTS idx_assistant_stats_session ON assistant_stats(session_id, seq);
```

  Never a number, never a person's name (a person filter is stored as its resolution's hash or not at all [Builder]; the model
  remembers its own). Written by the fast path in its turn's write and by the tool in its guarded write. **Why not a column on
  `aloud_sessions`**: the golden walk (`tests/golden/review_walk.json`) records a session start's answer whose `row` holds every
  column of `aloud_sessions` (`"claude_viewed":null` is in it) [Verified], so a new column there fails
  `test_review_walk_answers_as_recorded_at_00c6c5a` and needs a deliberate re-recording (Ruling 4). A new table is invisible
  to it. It joins `report.ASSISTANT_PRUNED` and its prune (a session's records pruned after `review.aloud.turns_keep_days`;
  CLAUDE.md: "A new table a session writes joins ASSISTANT_PRUNED and the test"), the `_not_migrated` list and the table-set
  pins (spec §18).
- *The model's message*: `_assist_message` gains `stats`: the newest row of `assistant_stats` for the session as its
  `ask_json` (keys and configured names only), or null. `tests/test_assist_assistant.py:223` pins the Assist message's keys
  exactly: changed on purpose. Review mode's message gains nothing (`tests/review_said.py::MESSAGE_NEW` untouched).

**What the fast path does with them** (free): a second table, `match.STATS_FOLLOW`, tried only when
`MatchState.stats` is set (the session's newest answered turn was a stats answer: its seq equals the newest `assistant_stats`
row's seq and no matched or answered turn came after) and then BEFORE references and changes, so "what about this week" means
the stats span, not the list's window:

| Pattern | Does |
|---|---|
| "and <period>", "what about <period>", "how about <period>" | the same figure and split for another span |
| "compared with <period>", "against <period>" | the same with that comparison |
| "split that by <split>", "by <split>" | the same span with a split (`<split>` a closed slot: project, area, source, kind of work, skill, person, size) |

Anything else ("and the one before that one", "why") goes to the model, which sees `stats` in its message.

---

## 5. Privacy and others' words

- **Project names** are his config words (`taxonomy.projects` names and `heard_as`): said through `spoken._project_words`,
  never marked others'. A project he named is resolved to the configured name; what is said is the configured name, never his
  heard string or the model's.
- **People** (`counterpart`, `waiting_on`) are strangers' text and a model's reading of a meeting. The stats about them are
  private-only (spec §9, People). Aloud is a private surface he is present at, and the voice already says people's names
  today: `views` "who am I waiting on" says "{n} wait on {person}" marked `from_others: people` [Verified: `spoken.TEMPLATES`
  `v_h_waiting_who`, the views test]. Recommendation: the `people` figure says at most two names, each through the views'
  person cleaning (an address-only value is "someone"), marked as others' words, only when the figure is `people` (no other
  figure ever names a person) [Call; the owner may prefer counts only: question 1].
- **Nothing a model supplied is said in the server's voice.** Every argument checked:

| Argument | What is said | Source of the said words |
|---|---|---|
| `figure`, `split`, `top` | template words for the figure and split | `spoken.TEMPLATES` |
| `words.period`, `words.compare` | the resolved span: "Since Monday", "In October", "From September first" | `dates.resolve_period` dates → `stats_words.period_words` (`dates.say_day`, `dates.MONTH_NAMES`, a configured span's name) |
| `words.project` | the configured project name | config, via `views._pick` |
| `words.person` | a name from the engine's People rows, cleaned | the database, via the views' cleaning |
| split rows | configured names, type and skill names from the effective lists, source group words, cleaned people | config, `definitions.SOURCE_GROUPS`, database |

  A misreading by the model is heard, not hidden: the head says the span and the fact sentence says what was counted, so
  "last month" taken as "this month" is audible and he can say "no, October".
- Hours, a hand-off's machine or repository, a lookup's question, a card's title: no figure says them (spec §9.2's lines stay
  on the tab).

---

## 6. The fixed asks on the fast path

**Table** `match.STATS_ASKS`, pattern → figure, with one slot at most (`_PATTERN` allows one) and a new slot `<period>` read by
`dates.resolve_period` (a new branch in `_slot`; the existing slots are untouched):

| Pattern | Figure | Span |
|---|---|---|
| "how was my week", "hows my week", "how was this week" | flow | this week |
| "how was my month", "how was this month" | flow | this month |
| "how was <period>", "how did <period> go" | flow | the slot |
| "how many did i finish <period>", "what did i finish <period>" | finished | the slot |
| "how is my follow through", "hows my follow through", "how am i doing on deadlines" | follow_through | this month |
| "how is my follow through <period>", "how did i do on deadlines <period>" | follow_through | the slot |
| "what did i work on <period>" | finished, split project | the slot |

(`normalise` makes "follow-through" two words and "how's" "hows" [Verified: `normalise` turns hyphens into spaces and drops
apostrophes, as `VIEW_ASKS`' "whats" shows].)

**The Ask kind** `stats`: `Ask("stats", figure, window=None, words=t, day=None, …)` with the resolved period carried as new
optional fields (`period` holding the slot's words) [Builder: one new field on `Ask`, default None, so every existing
construction is unchanged]. `ASSIST_KINDS` gains `stats` (`tests/test_assist_step.py:527` pins the tuple: changed on purpose).
Tried in `_assist_rows` **only when `review` is False**, after views and before captures; never loose with a slot, loose
without one like a view (it only reads). `_turn`'s dispatch dict gains `"stats": _stats`.

**`assist._stats(T, m, loose)`**: `stats.read(T.reader, …)` (`T.reader` is the turn's `mcp_server.Context` connection, which
`Context` sets `query_only` [Verified by CLAUDE.md and `mcp_server.Context`]), `stats.compute`, `stats_words.answer`,
`out.set("matched", "stats")`, `out.reply = [sentences]`, `out.others` when a person was said; then one short guarded write
(`T.write(any_focus=True)`: no focus is involved, Review's checks only) inserting the `assistant_stats` row. No walk, focus,
tray or question. The same function answers `STATS_FOLLOW` rows.

**Same sentences as the tool**: both call `stats_words.answer(compute_result, ask, today, cfg)`; class test 4 of the spec gains
"the sentences a fixed ask says equal the sentences the tool's path says for the same ask".

**What a number sounds like**: counts by `spoken.view_count` ("one hundred twelve", "four hundred five"); a capital at a
sentence start by `spoken._ncap`; days by `dates.say_day` ("September first", "Monday", "three days ago"); months by
`dates.MONTH_NAMES`, with the year only when it is not this year (`say_day` writes ", 2025", which `speakable` keeps: only runs
of more digits are removed [Verified: `review_mcp.speakable` → `spoken._LONG_DIGITS`]); hours by `spoken.minutes_words`
rounded to the nearest half hour above two hours, prefixed "about"; an answer range in the six answer words of spec §4.5.2.

**The guide** (`aloud/guide.py`): a group `stats` after `lists` (`GROUPS`, `WORDS["t_stats"] = "How your work went"`,
`WORDS["w_stats"] = "Anywhere with Talk. Factotum says the numbers the Stats tab shows."`), entries read from `STATS_ASKS` and
`STATS_FOLLOW` by key (`_take`), the synonyms in `NOT_LISTED`, and `MODEL_ENTRIES` gains
`ModelEntry("stats", "how did November compare with October", "d_m_stats", "sentences")` and
`ModelEntry("stats", "which project slipped most", "d_m_stats_split", "sentences")`, which the matcher must take none of (the
existing test holds that). `tests/test_voice_guide.py::TABLES` gains both tables and `PATTERN_TABLES` both names, IN THE SAME
CHANGE (a table left out is skipped without a sound). A state for the follow-ups (`state_for("after_stats")`) is new. The page
draws the new group with no change: `voiceGuideHtml` iterates the route's `groups` [Verified, `app.js:371-385`].

`EXAMPLES["start"]` may gain "how was my week" [Builder]; `tests/test_catalogue.py`'s 62 utterances must still route as pinned:
none is a whole stats ask [Verified by reading the list; a test runs them].

---

## 7. Spans

### 7.1 What reads a span today, and what he would naturally say [Verified]

| Reader | Direction | Reads |
|---|---|---|
| `dates.resolve_spoken` (Review's spoken Later, the add line) | one day, today or later mostly | weekdays, "next friday", "in 3 days", "december 1st", "the 3rd", "next month" (its first day) |
| `dates.resolve_window` (views `due`) | forward from today | today, tomorrow, this week (today + 7), the next N days, next week, by/until a day, this month (to its end) |
| `views._back_window` (views `added`, `freed`) | back to today | today, yesterday, this week / the last week (seven days ending today), the last N days (1 to 31) |

He would naturally say, for stats, and none of these reads: "last week", "the week before", "last month", "October", "in
October", "October 2025", "since September", "since Monday", "since the first of October", "this year", "last year", "the last
three months", "the last six weeks", "all time", "ever", "this semester", "this quarter". "This week" and "this month" are read,
but forward (to the week's or month's end) where the tab means "since the first day".

### 7.2 `dates.resolve_period` (new) and named spans

```
class Period(NamedTuple): key: str; start: date; end: date; name: str | None   # end ≤ today; name only for a configured span

resolve_period(text, today, *, week_starts=0, spans=(), history_start=None, first_day=None) -> Period | None
```

Keys and readings (whole phrases, leads "in", "during", "over", "for" taken off; months by `_MONTH_WORDS`, numbers by
`_WINDOW_NUM`, both existing tables, read only):

- `today`, `yesterday`; `this_week` (the week's first day by `stats.week_starts` to today; "my week"); `last_week`;
  `week_before` ("the week before", "the week before last"); `this_month` ("my month") to today; `last_month`; `month`
  ("october", "in october", "october 2025"): the most recent such month that has begun, ending today when it is this one;
  `this_year`, `last_year`; `last_n` ("the last N days / weeks / months", N 1 to 24); `since` ("since <day>" through
  `resolve_spoken`'s day forms read BACKWARD: "since monday" is the latest Monday on or before today, "since september" the
  latest first of September not after today, "since the first of october"); `all` ("all time", "ever", "since the start",
  "since i started"): from the first task's day; `span`: a configured named span (below).
- Future or partly future spans are cut at today; wholly future is None (the tool answers `future` when `resolve_window`
  reads it forward, else `no_period`).
- **Named spans** [Proposed, file-only]: `stats.spans`, a list of `{name, heard_as: [...], start, end}` in his config ("this
  semester", "fall term", "the grant year"), with placeholders in the example; person-specific facts stay out of code (fact 3).
  An empty list is the default. A name is resolved like a project alias.

### 7.3 Can it change what Review aloud or the views answer?

No, if built as a NEW function: `resolve_spoken`, `resolve_window`, `views._back_window` and `match._slot`'s existing
branches are not edited (the `period` slot is a new branch; `_slot` raises on an unknown slot name today, so nothing reads
`period` by accident) [Verified]. The fast stats rows are tried only in Assist mode and after every existing row but captures,
so no utterance that matches something today matches a stats row instead, with one deliberate exception: `STATS_FOLLOW` is
tried before references while `MatchState.stats` is set, so "what about this week" right after a stats answer is the stats
span, not the list's window. A test pins both readings. Tests to hold it: `tests/test_assist_match.py::test_a_review_only_session_takes_nothing_new`
unedited; `tests/test_review_said.py` and the golden walk unedited; a new test that every catalogue utterance and every
`VIEW_ASKS`/`REFERENCES` example in `guide.ENTRIES` routes as before.

Kept deliberately apart: `this week` has three readings (due: ahead; added/freed: seven days back; stats: since Monday). The
head sentence says which, every time.

---

## 8. The typed question box on the Stats tab

**One engine, one sentence builder, two freedoms.** The spec's box (§9) is a chat turn of origin `stats` with the shared tool
`tasks_stats` (raw panels as data). Recommendation:

- `tasks_stats` gains an optional `figure` (the same `FIGURES`) and, when given, returns `said`: the sentences
  `stats_words.answer` makes for that ask, beside the panels. Its period arguments stay structured (`period` key or
  `from`/`to`); `period_words` names a whole month or week as such and any other range "From … to …".
- `PLACE_TEXT["stats"]` (and the chat prompt's stats lines) say: lead with `said` as written; any other figure you give must be
  one `tasks_stats` returned, with its count; never a percentage alone; never add the two follow-through classes; never call
  the hours "worked".
- **Where they differ, and why.** The voice says only Factotum's sentences; the box may add prose (an explanation, a pattern
  across panels, tasks it looked up) because the screen shows the panels beside the answer and he can check any figure by
  eye, and because a typed question is often analytical ("why did October dip?"), which fixed sentences cannot carry. The
  voice has no second channel: a misspoken figure is heard once and trusted. The box's prose is held by the prompt and by the
  panel beside it, not by a check; T4 of spec §21 measures it.
- Not recommended: the box using the aloud tool (it would make every typed answer fixed sentences) or the voice using
  `tasks_stats` (the model would hold raw numbers: spec §9.1's "not proposed" (b1)).

---

## 9. What it costs

### 9.1 Measured [Verified, read-only, 2026-11-26]

`runs` of kind `aloud-turn`: 13 rows, all on `claude-sonnet-5-5`, $0.332 in all at API prices; median $0.0085, min $0.0026, max
$0.0966; median 1.7 s, max 5.8 s. The three most expensive are a process's first turn or a turn with four model calls (cache
writes of 14,600 to 21,400 tokens: $0.059 to $0.097). Turns with two model calls (one tool call and the end), warm: $0.0041 to
$0.0085 (five rows). `chat-turn`: 27 rows, median $0.064, median 11.6 s. (22 voice sessions now: 19 Assist, 3 Review; 15
turns, 13 handed to Claude.)

### 9.2 Estimates (labelled so)

| Ask | Cost at API prices |
|---|---|
| A fixed ask or a fast follow-up | free (no Claude run) |
| A question in his own words, warm session | about $0.005 to $0.01 (a two-call turn; one more tool description, about 300 tokens, in the cached prefix) |
| The same, as the session's first sentence | about $0.06 to $0.10 (the cache write) [`Assistant.warm` at the session's start moves most of that to the start] |
| A question in the typed box | a chat turn, about $0.06 (median) |
| The engine's read inside a voice turn | not measured; the spec estimates tens of milliseconds for a year of change rows |

On a subscription none of this is a bill. The session's budget (`claude.budgets_usd.aloud_turn`, $1.00 a session, summed in
Python, `Assistant._spent`) covers about a hundred warm stats questions; nothing new is needed. `TURN_WORST_USD` ($0.08, the
terminal command's per-turn allowance) still covers a first turn.

### 9.3 The paid check (the lead's; on a backup-API copy migrated with `FACTOTUM_DB=COPY init-db`; ceiling $0.30)

```
.venv/bin/python -m factotum assistant "how did november compare with october" "and last month" "which project slipped most" \
  "whats my on time percentage" "how productive was i this semester" "split that by project" "how much of my week was meetings" \
  --db COPY --sentences --ceiling 0.30 --json
```

It shows: the model calls `assistant_stats` for each model-path question with a figure and words a person would accept; the
fixed follow-ups ("and last month", "split that by project") take no model turn; nothing the model writes after the call is
said; the refused path ("this semester" with no span configured) says one sentence with no number; no said sentence holds a
digit, "percent" or a task's name; the sentences equal `stats_words.answer` on the same copy for the same ask (class test 4);
each turn's cost against §9.2. About seven turns, one cold: $0.10 to $0.15 expected. The fast asks are rehearsed free by the
same command without `--sentences`.

---

## 10. What must change on purpose

### 10.1 The aloud tool lists [Verified line by line]

`ASSISTANT_TOOLS` stays 31; pins of it alone (`tests/test_mcp_aloud.py:117`, `:660` for a Review-mode stdio session,
`tests/test_mcp_assist.py:661` for a bare `Context`, `tests/test_lookups.py:348` and `tests/test_handoff_draft.py:356` for
Review-only sessions) do not change if their sessions are Review-only or have no `assist_ok` [Inferred per line; each must be
read]. The pins of an `assist_ok` session's `aloud_names` or listing change by `+ M.STATS_TOOLS`:
`tests/test_sources_session.py:68, 133`; `tests/test_handoff_draft.py:278, 281` ("37" → "38"), `:288`;
`tests/test_lookups.py:365`; `tests/test_handoff_surfaces.py:69` ("37" → "38"), `:249`; `tests/test_mcp_aloud.py:794` (the
`ALOUD_RECORDS` set equality); `tests/test_assist_schema.py:395` if its `live_db` session is `assist_ok` [Not checked]. The
assert at import (`set(ALOUD_RECORDS) == ASSISTANT_TOOLS | OUTSIDE_TOOLS | HANDOFF_TOOLS`) gains `| STATS_TOOLS`.

### 10.2 The prompt and its pins

New lines in `prompts/assistant.md`:

1. "In assist mode, for a question about how his work went over a span of days (what came in, what was finished,
   follow-through, where the time went, kinds of work, who he waits on), call `assistant_stats` with the figure, the split
   and his own words for the span: say at most one sentence before it and nothing after."
2. "After `assistant_stats` answers said, end your turn without writing any text: Factotum says the numbers. When it answers
   refused, say in one sentence, with no number in it, what it could not read, or ask him which of its `candidates` he meant."
3. "Never count, add up or give a share of his tasks yourself, and never give a percentage: Factotum says every number."
4. "In review and review_only mode you cannot give statistics: say that he can ask with Talk outside Review, or look at the
   Stats tab."

Pins that move on purpose: `tests/test_assist_assistant.py::test_the_prompt_ends_a_turn_with_no_text_after_a_view` lists
every line added since 3a8b7c2 by its start and counts them (`len(lines) == len(old) + 9`): the four lines join that list and
the count becomes `+ 13`. **This corrects the spec's §9.1**, which says "a line is added and nothing recorded changes": this
test fails for any added line. `_new_lines_only_say_what_they_may` (no digit, no `@`, a backticked tool must be in
`ASSISTANT_TOOLS` or the `keys` passed) needs `keys=("assistant_stats", "candidates")` for lines 1 and 2. Unchanged and
holding: every `REQUIRED` line of `tests/test_aloud_assistant.py` and `NEW_RULES` of `tests/test_assist_assistant.py` (line 48,
"You cannot send or draft mail, … search the web", stays word for word; line 4 is a scope line beside it, as lines 49 and 51
are for pin and web search).

### 10.3 The message

`_assist_message` gains `stats` (`tests/test_assist_assistant.py:223`, the exact key set, changed on purpose). Review mode's
message is unchanged (`tests/review_said.py::MESSAGE_NEW`, `tests/test_review_said.py`).

### 10.4 The schema

The `assistant_stats` table (additive, `user_version` 3, no backup); `_not_migrated`'s list and its pins (spec §18 lists them;
one more table); `ASSISTANT_PRUNED` and `tests/test_assist_prune.py`. NOT a column on `aloud_sessions`: the golden walk records
the session row whole [Verified: `"claude_viewed":null` inside a recorded `answer.row`], so a column there would need a
deliberate re-recording of `tests/golden/review_walk.json` (Ruling 4).

### 10.5 The matcher, the guide, the catalogue

`ASSIST_KINDS` (+ `stats`, pinned at `tests/test_assist_step.py:527`); `STATS_ASKS` and `STATS_FOLLOW` into
`tests/test_voice_guide.py::TABLES` and `PATTERN_TABLES`; `guide.GROUPS` (+ `stats`, its order is read from the module by the
test); `MODEL_ENTRIES` (+ two); `tests/test_catalogue.py` unedited and passing; a new `MatchState.stats` field with a default
(so `_empty` and every test that builds a `MatchState` by keyword is unchanged) [Inferred: `MatchState` is a frozen dataclass
whose last field already has a default].

### 10.6 The said recording, the golden walk, the frozen controller

- `tests/review_said.py::TOOL` (the six focus tools) is unchanged: no Review-mode tool is renamed or added to Review's path.
- `tests/golden/review_walk.json`: unchanged (no `aloud_sessions` column; no Review answer changes).
- The frozen controller (`tests/js/aloud_8fb301c.js`, `tests/aloud_frozen.py`): **untouched**. No page change is needed: the
  stats sentences are server sentences in the reply the page already plays (`_say(..., part="server")` with no tag), the
  guide's new group is drawn by `voiceGuideHtml` as data, and nothing new is drawn in the bar or the stack [Verified by
  reading `_say`, `voiceGuideHtml`].
- **Talk on the Stats tab**: `ALOUD_TALK_TABS` (`app.js:119`, `['today', 'timeline', 'projects', 'search', 'review']`) is a
  one-line constant inside the frozen controller's cut [Verified]. Today an Assist session started on another tab stays live
  when he opens the Stats tab: the bar is shown (Listening, Pause, the typed line), Talk and the stack are not; he can ask a
  stats question there by voice or in the bar's typed box, and it is answered. Nothing is needed for stats by voice. Adding
  Talk there is a deliberate edit of the frozen controller (a `TOKEN_OFF_REVIEW_CHANGES`/drift declaration and the two tab
  loops of `tests/test_assist_page.py`), and the stack's 340 px column beside the charts at widths never looked at; not
  recommended now (question 2).

### 10.7 The spec's own lines to change

§2 non-goals (Talk off the tab stays; "stats by voice" is a goal); §9.1 rewritten as this design; §10's 1v row; §19's "The voice
has no stats tool in stage 1a or 1v" and the Tools list (`assistant_stats`, aloud-only, and `tasks_stats`'s `figure`/`said`);
§20's "Stats by voice" tests (§11 below); §21's cost rows and a paid check T5 ($0.30); §22's 1v row and its rehearsal; §23's
voice conventions (the tool's `Record`, `STATS_TOOLS` out of `ASSISTANT_TOOLS`, no `aloud_sessions` column, the prompt pin
test); §24 Open 4 and Open 7 answered (D17, D18), and the three questions below if he has not answered them.

---

## 11. Stages

**Recommended: 1v as its own deploy, straight after 1a** (days, not weeks). Built in parallel on a branch from 1a's branch once
the engine's `compute` and `normalise` are stable; merged after 1a's deploy has been checked live.

| | Ride in 1a | Its own deploy right after (recommended) |
|---|---|---|
| Risk | 1a is already the largest stage (engine, snapshot, Canvas states, time question, recording lengths, tab, box). The voice adds about 15 pinned-test edits in the aloud stack, a prompt change, a matcher table and a tool, in code the frozen recordings guard. One rollback would take both back. | Each rollback is small and separate; the voice's rehearsal runs on a copy where 1a's engine and tables already exist; a fault in either does not hold the other. |
| Window | none | between the two deploys the assistant can still answer a stats question from `tasks_query` its own way; days only. If 1v slips, 1a carries the one scope line (line 4 of §10.2, "cannot give statistics") so the voice never contradicts the tab. |
| Waits on Open 1 / Open 3 | no | no: the voice says the tab's numbers with the tab's notes; a later answer changes both at once. |

**What he sees and hears.**

- *After 1a*: the Stats tab and its typed box. Asked by voice, the assistant (with the one line, if 1v is not right behind)
  says the Stats tab has the numbers.
- *After 1v*: with Talk on, on any tab (and on the Stats tab once Talk was started elsewhere): "how was my week", "how is my
  follow-through", "how many did I finish in October" answered at once in two to four short sentences, free; any other
  question about how his work went ("how did November compare with October", "which project slipped most", "who do I wait
  on most") answered in the same kind of sentences after a moment, about a cent each; "and last month?", "split that by
  project" right after, free. Kinds of work, skills and signals answer "once your tasks are tagged". The voice guide has a
  "How your work went" group. Review aloud is unchanged.
- *After 1b*: kinds, skills and signals answer with counts, with no change to the voice code (the figures were in the tool's
  list from 1v; `compute` simply has the panels).

---

## 12. Risks, and what is left unbuilt

**Risks.**

1. *The model answers without the tool* (from `tasks_query`, counting its own way). Held by the prompt only (§3). The paid
   check looks for it; the strip keeps what the model wrote, so it can be seen afterwards.
2. *The model picks the wrong figure or span.* Audible: the head says the span, the fact sentence says what was counted. Not
   prevented.
3. *Three meanings of "this week"* in one assistant. Said every time; a test pins each reader.
4. *Names of people aloud*, overheard in a room (question 1).
5. *The engine's read inside a voice turn* is unmeasured; a slow read delays the spoken answer (not its correctness).
   Measure on the copy in the rehearsal; if it is over half a second, cache `stats.read` per turn.
6. *Sixty words* cut off a note the record demands (the changeover beside the era). The tail promises more and the tab has
   it; the shedding order is a test.
7. *A follow-up row steals a list's words* ("what about this week" after a stats answer). Deliberate, pinned.
8. *Pin churn*: about fifteen exact pins move on purpose (§10); each named in the plan so none is loosened.
9. *Imported-era sentences* under Open 1 unanswered: the voice says "imported from Notion" and nothing more; if he answers
   that Notion's dates were cleanup dates, a sentence for months before November is added in both surfaces.

**Left unbuilt.**

- Stats in Review mode (question 3), and Talk on the Stats tab (question 2).
- The model reading or speaking the numbers itself (spec §9.1 (b1)); any commentary sentence by the model after an answer.
- A comparison of two different figures in one answer ("did I finish more than came in last month AND in October"); two
  turns do it.
- Naming multi-step tasks, tasks or recordings in a stats answer (counts only).
- The time question by voice (spec §4.5.1 keeps it for later).
- Anything public, the bundle or highlights by voice.
- A "quarter" or school term without `stats.spans` configured.

**Not checked.** Whether each tool-list pin's session is `assist_ok` (read line by line in the plan); the engine's speed;
whether a real model calls the tool for oblique questions ("am I keeping up?") rather than refusing; that `T.reader` is
`query_only` in the fast path (inferred from `mcp_server.Context`'s documented rule); that nothing else in the golden script
dumps `aloud_sessions` columns besides the start row (one dump found; a new column would fail it either way).

---

# Round 2 (2026-11-26): the owner's three answers

His answers, word for word: (1) people's names aloud for "who do I wait on most": "Yes." (2) Stats during Review aloud: "No,
Review aloud should also cover the stats questions. Anything in Review should be covered in Review aloud, or in the Talk
outside Review." (3) Talk from the Stats tab: "The Talk button should be visible on the Stats tab as well, which would answer
this question." Answers 2 and 3 reverse round 1's recommendations. The spec now holds round 1 as §9.1 and cuts the stages as
1a, 1f (the one deploy that touches Review), 1s (the Stats tab), 1v (stats by voice), 1b, 2, 3 (§22).

Additional reading for this round: `factotum/aloud/core.py` (whole), `assist.review_row` and `LEFT_OVER`, `turns.take`'s
question handling on a miss (`turns.py:395-460`), `session.start` and `close_turn`, `api.aloud_start` (`api.py:1660-1700`),
`Assistant._server_sentences` (`assistant.py:2131-2180`), `runner.kept_init_ok`, `tests/aloud_fakes.py`,
`tests/review_said.py` (`said_script`, its start body), `tests/test_aloud_page_parity.py` (the tables, `TAB_READERS`,
`_tab_problems`, `test_the_server_says_the_said_script_with_mode_review_as_recorded`), `tests/aloud_frozen.py` (the cut rule),
`tests/test_assist_turn.py::test_review_mode_with_assist_ok_answers_the_said_scripts_words_as_today`,
`tests/test_assist_match.py` (the Review-mode tests), `tests/review_parity.py` (the golden script's turns),
`tests/test_assist_page.py` (the two tab loops), `web/app.js` (`aloudTalk`, `aloudTalkHtml`, `aloudStack`, `aloudStackDraw`,
`voiceGuideShown`, `ui.open`, `go`), `web/app.css` (the `.assist` and `body.assist-on` rules), `__main__._assistant_cmd`.
The live database read once more, `mode=ro`: session counts by mode only.

## R2.1 Which real sessions are Review-only today [Verified]

- `session.start` gives `assist_ok` 1 to every session started with a mode and 0 to one started with none
  (`session.py:165-194`).
- The start route (`api.py:1671-1682`) keeps a named mode only while `assistant.enabled` is true; with the switch off a
  page's `mode: 'review'` becomes no mode, so the session is Review-only. The page sends a mode on every start (`app.js:3132`:
  `{ device, mode: o.mode }`, `'review'` by default).
- His config has `assistant.enabled: true`, and no Settings row overrides it.
- The terminal command starts `mode="assist"` (`__main__.py`, `_assistant_cmd`).
- Live sessions, by mode: 25 Assist (`assist_ok` 1), 1 Review with `assist_ok` 1 (26 November), 2 Review-only (22 and 23
  November, from before stage 2B's page).

So **every Review aloud session he starts today may leave Review** (`assist_ok` 1). A Review-only session arises only with the
assistant switched off in Settings, from a page loaded before stage 2B (the build stamp reloads it), or in the tests (the said
recording's default start is `{"device": "Desk"}`, no mode). What the owner asked for ("anything in Review should be covered
in Review aloud") is therefore met in full by covering `assist_ok` Review-mode sessions. A Review-only session stays exactly
as it is (31 tools, `match_in` IS `match`, its answers recorded).

## R2.2 A. Stats questions during Review aloud

### What exists [Verified]

`core.turn` in Review mode calls `turns.take` untouched; only when the session has `assist_ok`, no tapped answer was given and
Review answered "not understood" with no word of its own (`_left_over`: `how == "not_understood"` and `what is None`, a
sentence or not; never a faint clip, never Claude's own yes / no) does it try `assist.review_row`. That matches the words in the
session's state through `match.match_in`, whose Review-mode branch tries Review's table again with "actually" off, then
`_assist_rows(review=True)`: session asks, mode asks, views and captures only. `review_row` acts on kinds in
`LEFT_OVER = ("session", "mode", "view", "capture")` (and of session asks only where, help, staged, pause). A view leaves Review
for Assist mode (`focus.begin_list`), "back to review" (`MODE_ASKS`) returns through `focus.to_review` to the same pass and
cursor. Only when `review_row` takes nothing does a sentence go to the model (`_review_sentence`). In the model's Review-mode
turn, `assistant_view` may switch the session to Assist mode too (Ruling 20), and at a Review-mode turn's end the server
appends the item's own question (`_server_sentences`: "B2: what the microphone waits for", `assistant.py:2170-2180`).

What a miss does to a standing question: `turns.take` clears a stored question the page's bar does not show before matching,
and on "not understood" sets `out.question = None`, which its record writes (`turns.py:398-399`, `441-442`). So today any
sentence Review does not understand, a view or "what can I say", ends a standing Review question; `review_row` does not bring
it back (its `close_turn` keeps whatever `turns.take` left, and its answer carries `question: None`). The item stays in front:
the walk's cursor is not moved by `review_row` unless a view leaves Review.

### The three options

| | (i) Fixed asks after Review's table, answered in Review mode | (ii) Fixed asks leave Review, as a view does | (iii) Free-form through the model in Review mode |
|---|---|---|---|
| Where | `review_row`: `LEFT_OVER` gains `stats`; `_assist_rows(review=True)` tries `STATS_ASKS` after the views (and `STATS_FOLLOW` while `MatchState.stats`) | the same rows, then `focus` to Assist mode with nothing in focus | `assistant_stats` answers in Review mode instead of refusing (it is already in every `assist_ok` process, decided at its start) |
| `turns.py` | not edited | not edited | not edited |
| Said recording (`review_said.py`, `golden/review_said.json`) | unchanged: no line of its script is a stats ask or follow-up (checked below); the run with `mode: "review"` (`test_the_server_says_the_said_script_with_mode_review_as_recorded`) still equals the recording | unchanged, same reason | unchanged: its stand-in model never calls the tool; its init lists `ASSISTANT_TOOLS` (`aloud_fakes.TOOLS`) and `kept_init_ok` does not require every allowed tool to be listed [Verified]; the Review-mode message gains no key |
| Golden walk, frozen pass | unchanged (its seven typed turns, "apply", "back", "keep", "later friday", "next", "undo", "yes", are Review's own) | unchanged | unchanged |
| Standing question | ended by the miss, as today for any sentence Review does not take | ended, and the session leaves Review | ended by the miss (the hand-off is a miss first); the model's turn ends with the item's question |
| The item in front | stays in front; cursor not moved | left (the pass waits; "back to review" returns to it) | stays in front |
| He hears | the stats sentences, then the item's own question | the stats sentences; the bar turns to Assist mode; he must say "back to review" | after a moment, the stats sentences, then the item's question (already the Review-mode turn's end) |
| Cost | free | free, one extra spoken step back | one voice turn, about a cent warm |

**Collision check** [Verified by reading the lists]: the said script’s 83 distinct lines (`say(text=…)`, `say(voice=…)`) and
the golden script's seven turns hold no stats ask. The nearest are "how many left" (Review's own status words, taken by
`turns.take` before any stats row), "and the date", "and when is it due", "and what is it for", "and done": none is "and
<span>", since `resolve_period` reads none of "the date", "when is it due", "what is it for", "done". The follow-ups are tried
only while the newest answered turn was a stats answer, which never happens in either script. A test should still run both
scripts' lines through `match_in` in a Review-mode `assist_ok` state with `stats` set and unset and find no stats Ask.

**Recommendation: (i) and (iii) together; not (ii).** (ii) gains nothing: a stats answer makes no list and no focus, so leaving
Review only adds a "back to review". (i) answers the fixed asks free and in place; (iii) answers the rest through the model,
which already ends a Review-mode turn with the item's question. The two then end alike once (i) appends the item's own question
after its stats sentences, built as `Assistant._item_question` builds it (made a pure helper both call) [Builder]. What he
hears, Review aloud reading an item:

> "How was my week?" → "Since Monday. You finished eleven, and dropped two. Fourteen came in. Twenty-nine are open now, three of
> them overdue. More on the Stats tab. Keep it, mark it done, or later?"

A standing question ("Drop it? Yes or no.") is gone after the stats answer, as it is today after any other sentence; he
answers the item again ("drop") and is asked again. Saying "repeat" or "where were we" reads the item again, as today.

**What it touches, exactly:**

- `match._assist_rows`: in the `review=True` branch, after `_view_ask`, `_stats_ask` (and `_stats_follow` while `st.stats`);
  never before Review's table (that is `match_in`'s order and stays). `MatchState` gains `stats` with a default.
- `assist.LEFT_OVER` gains `stats`; `review_row` gains a branch: the engine on `T.reader`, `stats_words.answer`, the item's
  question appended, `out.set("matched", "stats")`, the `assistant_stats` row written in the turn's guarded write (Review's
  guard, no front, as the existing branches use). No mode change, no walk, no focus, no tray.
- `assistant_stats` (round 1, §1.2) drops its `stats_review` refusal: it needs `assist_ok` 1 and works in either mode. In
  Review mode `_after_stats` says the sentences exactly as in Assist mode; `_server_sentences` then appends the item's question
  as it does for every Review-mode turn [Verified: the item question is added when `end_mode` is not `assist` and the turn
  ended `ok`].
- The prompt (R2.5).
- Tests changed on purpose: `tests/test_assist_match.py::test_review_mode_with_assist_ok_takes_session_mode_and_view_asks_only`
  (its name and docstring say "only"; it gains the stats asks and keeps its negatives); a new test that the said and golden
  scripts' lines take no stats row; `test_review_mode_with_assist_ok_answers_the_said_scripts_words_as_today` passes unedited.

**A Review-only session** (`assist_ok` 0) gets nothing new: adding the tool to the 31 would move the 31-tool pins and the
Review-only process the said recording runs, and fast rows there would break "`match_in` IS `match`" (Planner's call 2,
`test_a_review_only_session_takes_nothing_new`). Its prompt line says the Stats tab has the numbers. With his settings no such
session is started (R2.1).

**Nothing here needs a re-recording.** Had Review mode's message needed the last stats ask (a `stats` key), that would have
meant widening `review_said.MESSAGE_NEW`, which the harness reserves for stage 2's keys: a deliberate change of the said
harness. It is not needed: the model remembers its own calls (one kept-open process per session), and a fast-path stats answer
reaches the model's next message as `since: [{by, what: "stats"}]` (the fixed-answer keys since its last turn,
`_asked_and_since`). The Assist-mode message still gains `stats` (round 1, §4).

**Stage.** 1v. It changes what Review mode answers to words it does not take today, but none of Review's recorded answers
moves. §22's rule 2 ("Review's recorded behaviour is touched in one deploy only, 1f") should be read, and worded, as "no
recorded answer of Review moves outside 1f"; class test 5 (the recordings unedited) is its guard in 1v. It cannot ride in 1f,
which deploys before the engine (1s). If the lead wants rule 2 literal, Review-mode stats is a small deploy of its own right
after 1v, the same code behind one more branch.

**If (i) is later to be widened to a Review-only session**, the procedure is the repository's deliberate re-recording: the
change made with the harness's base pins set to pending, a work-in-progress commit, `FACTOTUM_RECORD_SAID=1` on the said
recording's base (`record_said` refuses unless `factotum/` equals the base it names) or `FACTOTUM_RECORD_GOLDEN=1 pytest
tests/test_review_walk_parity.py -k answers_as_recorded` with `GOLDEN_TREE` set to `git rev-parse HEAD:factotum`, then the
commit amended with only `tests/` changed, and a test that pins the new recording's difference from the old to exactly the
added answers (as `tests/test_golden_rerecording.py` did with `tests/golden_diff.py`). Not recommended: nothing he uses needs it.

## R2.3 B. Talk on the Stats tab

### What changes [Verified against `app.js`]

1. **The constant.** `const ALOUD_TALK_TABS = ['today', 'timeline', 'projects', 'search', 'review'];` (`app.js:119`) gains
   `'stats'`. It gates three things: Talk's markup (`aloudTalkHtml`), the stack (`aloudStack`) and through it `body.assist-on`
   (`aloudStackDraw`). One edit draws all three on the Stats tab.
2. **Talk's start on a tab with no task rows.** `aloudTalk` brings into focus the task page, else the one row opened in place
   (`ui.open.size === 1`). `ui.open` is not cleared by `go(tab)` (`app.js:328`, it survives a tab change): a row opened on
   Today and still open would come into focus when Talk is pressed on Stats, a task he cannot see there. The fix is one
   condition in `aloudTalk`: take `ui.open` only where the tab draws task rows (not on `stats`), reading the tab through
   `aloudWhere()` as it does now (so `_tab_problems` and `TAB_READERS` are untouched). Then Talk on Stats starts Assist mode,
   listening and silent, nothing in focus: exactly "nothing open" today. The start body's `tab: 'stats'` is validated against
   `api.PAGE_TABS` (`api.py:1676`; only validated, not used), so 1s must add `stats` there first, or Talk answers 400.
3. **What the Stats tab shows beside the charts while a session is live** [Call: the stack as on every task tab, no special
   case]. `aloudStack` draws, each only when it has something: the numbered list (only after a view was asked: "what's overdue"
   on the Stats tab makes one, and a row's tap opens the task as from Search), the Conversation (`stackStripHtml`: the
   exchanges, the stats answers among them, so he can read the numbers he just heard), and the Waiting block (cards, lookups).
   With nothing said yet the stack is empty, `#assist` hidden and `body.assist-on` off: no third column until the first
   exchange. Hiding the list on Stats would need a second constant and a branch inside `aloudStack`; it buys little, since the
   list appears only when he asks for one.
4. **The focus line** (`aloudFocusHtml`) and its tap work as on any tab (the tap opens the task, which leaves the Stats tab).
5. **"What can I say?"** (`#voice-help`) is in the header on every tab, shown by Settings alone (`voiceGuideShown`: Review
   aloud or the assistant on), so it is on the Stats tab already. Nothing to add; the guide gains its "How your work went"
   group (round 1, §6), whose `w_stats` line should read "Anywhere with Talk, and while Review aloud reads." after R2.2.

### The parity tables [Verified by reading; to be confirmed by running `tests/test_aloud_page_parity.py` alone in the plan]

`ALOUD_TALK_TABS`, `aloudTalk`, `aloudTalkHtml` and `aloudStack` are all newer than 8fb301c (stage 2B), so none is in the
frozen controller. The differential runs Review aloud scripts, in two shapes, on the Review tab and on leaving it for Today; no
script presses Talk or visits a tab where the change shows (a Review-mode session, token or not, draws neither Talk nor the
stack). No `DRIFTS` entry is anchored on any of the four (none names them). So:

- `GLUE_CHANGES`, `GLUE_EDITS`: no entry (the constant and `aloudTalk` are controller, not glue; nothing outside the controller
  changes for Talk). 1s's own glue changes for a ninth tab (`render`'s table) are 1s's to declare.
- `OUTSIDE_SINCE`, `LISTENERS_SINCE`: no entry (no new top-level function outside the controller, no new listener).
- `TOKEN_OFF_REVIEW_CHANGES`: no entry (no script reaches the Stats tab).
- `TAB_READERS` / `_tab_problems`: unchanged, as long as `aloudTalk` reads the tab only from `aloudWhere()`'s return.
- "aloudEnd forgets …": not concerned (no new field on `aloud`).
- `DRIFTS`: one new drift is worth adding so the net sees the new behaviour [Builder]: "Talk drawn on the Stats tab for a
  Review-mode session" must be seen; and a plain test, not the differential, holds the rest.
- **Review aloud on the Review tab stays equal step by step**: the constant changes nothing there (Talk is hidden whenever the
  bar is live, and the stack needs Assist mode).

Changed on purpose: `tests/test_assist_page.py`'s two tab loops (`test_talk_is_drawn_only_where_the_design_puts_it`, line
134; `test_review_mode_draws_no_stack_and_chat_log_settings_draw_none`, line 934), which in 1s list `stats` among the tabs
without Talk and in 1v move it to the tabs with Talk and the stack; a new test that Talk on Stats with a row left open on
Today brings nothing into focus.

### Layout: what the CSS says and what must be looked at [reasoned from `app.css:1292-1365`; nothing rendered]

- **1280 px and wider**: the stack is a third column of 340 px (`body.assist-on main`: `320px minmax(0, 1fr) 340px`, at most
  1600 px), sticky, with its own scroll. At 1280 the Stats panel is about 560 to 600 px wide; the bar lists and column charts
  must fit it. The 1280 to 1599 px rule narrows Today's task rows (`.row .main`) and nothing of the Stats panels.
- **861 to 1279 px**: the stack sits above the panel in the same column (`.assist { grid-column: 2; grid-row: 1 }`), with no
  height cap in that range: a long Conversation pushes the charts down. The fold is the remedy; look at it.
- **700 px and below**: the rail (Top list) gives way while the stack is drawn; list rows and the fold are 44 px targets; the
  list scrolls in a box of 40 % of the screen; the Conversation is folded by default on a phone (`folded('assist:talk', phone)`).
  On the Stats tab the stack is above the panels, one folded line when only the Conversation exists.
- **The header at 390 px**: nine tabs (1s) and Talk in the header; Talk's tap area was found reaching into the tab row before
  (CLAUDE.md, stage 2B's fix pass) and is about 33 px tall. Look at it with nine tabs.
- **To look at before it ships**, on a copy, with a session live: 1280, 1440 and 1600 px with the rail open and folded; 1000
  and 800 px; 390 px; the Stats tab's question box typed into while the voice speaks (off Review, in Assist mode, a key press
  reaches `aloudPress` through the second capture listener, as on Search's box today [Not checked what it does to a typed
  key]); dark mode; the bar over the Stats tab's picker row.

### Stage

**1v** [Call]. Talk on Stats is useful only once stats by voice answers there, and it rolls back with the voice. 1s lists
`stats` among the tabs without Talk (as the spec has it); 1v moves it. The `aloudTalk` condition and the drift go with it.

## R2.4 C. The follow-up answers on Review against the stats rows

The follow-up questions (how long a finished task took, why it was dropped, whether a low-confidence tag is right) are answered
with words like "a few days", "about a week", "not sure", "right", "wrong", "no longer needed".

- **Review mode**: those words are Review's own table's (1f adds them to what `turns.take` matches). The stats rows are tried
  only after `turns.take` answered "not understood", so they can never take an answer Review takes. No collision is possible
  by construction.
- **Assist mode** (if a follow-up is ever asked there, or a time question by voice after a spoken "done": spec §4.5.1's
  "later"): an answer to a stored question is matched by `_question_ask` before any other row, and the stats follow-ups are
  placed after the question and card rows (round 1, §4), so a question's answer wins.
- **The rows themselves**: every `STATS_ASKS` pattern begins with "how" or "what" and every `STATS_FOLLOW` pattern with "and",
  "what about", "how about", "compared with", "against", "split that by" or "by"; none is a bare span. And
  `dates.resolve_period` must refuse every answer word: "a few days", "about a week", "a week or more", "about a day", "under
  30 min", "a few hours" (it reads "the last N days", "last week" and the like, never a bare duration, and takes no "about"
  lead, unlike `resolve_spoken`'s `_LEAD`).
- **Soft words**: "right" is in `match.SOFT`; no stats row holds it.
- **A test to hold it**: every answer word of 1f's table through `match_in` in Review mode and Assist mode, with
  `MatchState.stats` set and unset, gives no `stats` Ask; `resolve_period` gives None for each.

Not checked: 1f's final word list (another agent's design); the test reads it from 1f's table by key, so it follows it.

## R2.5 D. What these answers change in the round-1 design

| Part | Round 1 | Round 2 |
|---|---|---|
| `assistant_stats` | Assist mode only; Review mode refused `stats_review` | every `assist_ok` session in either mode; no `stats_review` (that `ASSISTANT_SAID` key is not added); in Review mode the item's question follows the answer |
| Fixed asks and follow-ups | Assist mode only | also in Review mode with `assist_ok`, after Review's table, in `review_row`, with the item's question appended |
| Review-only sessions | nothing new | nothing new (unchanged) |
| People's names | Open | decided: at most two, figure `people` only, cleaned, marked as others' words |
| Talk on the Stats tab | not built | built in 1v: the constant, `aloudTalk`'s condition, the stack as on other task tabs |
| Prompt lines | 4, line 4 "In review and review_only mode you cannot give statistics" | 4: line 1 opens "Unless the message's `mode` is review_only, for a question about how his work went …", as the `assistant_view` line does; line 4 becomes "When the message's `mode` is review_only, you cannot give statistics: say that the Stats tab has them." Lines 2 and 3 unchanged. The Review-mode item question needs no line (line 44 says it already). Still `+4` in `test_the_prompt_ends_a_turn_with_no_text_after_a_view` |
| Guide | entries in state "start" | the same entries; its test also runs each in a Review-mode `assist_ok` state; `w_stats` mentions Review aloud |
| Pins that move | round 1's list | the same, plus `test_review_mode_with_assist_ok_takes_session_mode_and_view_asks_only`, the two tab loops of `test_assist_page.py` (1v), a new drift; minus nothing |
| Pins that do not move | said recording, golden walk, frozen controller, Review-only 31 | the same: re-checked for Review-mode stats (R2.2) and Talk (R2.3) |
| Paid check (T5, ceiling $0.30) | Assist-mode questions | add, in the same run: "back to review", then "how was my week" (free, `review_row`) and "how did november compare with october" (the model in Review mode), checking that the item's question follows each and that the session stays in Review mode. `_assistant_cmd` reads the front as Review's after a switch (`turns.front_seen`) [Verified], so the terminal command can drive it. Two more turns, one paid: still within $0.30 |
| Stage cut | 1v after 1s | 1v holds the voice in both modes and Talk on Stats; §22's rule 2 reworded to "no recorded answer of Review moves outside 1f" (or Review-mode stats as a small deploy right after 1v, if the rule stays literal) |

**One effect to know** [Inferred]: a Review-mode Claude turn is recorded on the Review card's own conversation as well as the
session's (core.py's docstring, Planner's call 15), so a stats question answered through the model during Review aloud appears
on the conversation of whichever card was in front. The fast path records in the session's thread only.

**Not verified in round 2**: the parity test's outcome after the constant change (reasoned, not run); the layout (not
rendered); what a key typed into the Stats tab's question box does to a live Assist session; 1f's final answer words; that no
other test pins the tab list of `ALOUD_TALK_TABS` by value (a search of `tests/` found only the two loops).

## R2.6 Questions only the owner can answer

1. **The Claude app.** "When you review in the Claude app, it can read your stats too, but there Claude words the numbers
   itself; Factotum can only ask it to read out Factotum's own sentences. Should the Claude app have your stats (with that
   risk), or should stats be left to Factotum's own voice and the Stats tab?" (Recommended: keep them, with the tool's
   description telling it to read Factotum's sentences as written; the alternative is one line that keeps the stats tool off
   the connector and the skill.) This changes what is built: the shared tool `tasks_stats` is served to the Claude app from 1s.
