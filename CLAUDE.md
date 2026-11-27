# CLAUDE.md

Guidance for Claude Code working in this repository. Read `SPEC.md` for the design and
`REPO_RETIREMENT_AND_NEW_REPO_INITIALIZATION.md` for how this repo takes over from
`nthPerson/plaud-sync`. This file is the short version plus the things that bite.

## The three facts that matter

1. **SQLite is the source of truth.** Notion, Canvas, Mailbird and the calendar are inputs or
   write-only sinks. Nothing is ever read back from Notion after the one-time import.
2. **Claude decides, Python writes.** `factotum/batches.py::apply` is the only write path for
   task state. Claude runs return JSON proposals; the UI, the command grammar, Review, Chat and
   the automations all turn them into a batch. Every batch is undoable.
3. **Person-specific facts live in config, never in code.** A Notion id, a course code, an
   email address or a project weight in a `.py` file is a bug; it belongs in the user's
   `config/factotum.yaml` (`config/factotum.example.yaml` documents the structure with
   placeholders) or `.env` (secrets). The tool is meant to be handed to other people.

## Phase status

All six phases (SPEC.md §14) are built as of 2026-11-02: store, scoring, lifecycle, Notion import,
batches, command grammar, API, the Today / Timeline / Projects / Review / Chat / Log / Settings
tabs; the automations (`factotum/scheduler.py`: ntfy reminders with Snooze/Done/Open actions at
`/r/<token>`, the daily review nudge, the expire pass, the morning brief over SMTP, the calendar,
Canvas, mail and Notion-mirror sweeps); the Plaud port (`factotum/plaud_trigger.py` IMAP IDLE →
`plaud` CLI → one headless Claude run via `factotum/claude/runner.py` and `prompts/sync-file.md` →
`factotum/sync_file.py`); the mail sweep (`factotum/mail_sweep.py` over the read-only
`factotum/mailbird.py`, findings in `evidence`); the Canvas sweep (`factotum/canvas.py`); the morning
planner (`factotum/planner.py`); Chat (`factotum mcp` in `factotum/mcp_server.py`, `factotum/chat.py`,
`prompts/chat-*.md`, the `/api/chat/*` routes); and phase 6: the Notion tasks mirror
(`factotum/notion_mirror.py`), the skills `skills/factotum-planner` and `skills/factotum-ops` on the
same MCP server with `stage_changes` → `proposals` → the tray, `POST /mcp` behind a bearer token,
Slack and Discord read tools (`factotum/slack.py`, `factotum/discord.py`), evidence verdicts as
batch changes, planner suggestions on Review, the phone layout. Wave 7 (2026-11-02, after the
restart): the Slack mention sweep (`factotum/slack_sweep.py`: @-mentions → evidence, "Mentioned in
Slack" on Review, suggestion cards), Discord forums and threads (`discord_threads`), the claude.ai
connector (`factotum/oauth.py`: Factotum as the OAuth server behind `/mcp`, consent behind Access
with the JWT verified, arming from Settings → Connections), `mirror --task`. Wave 8 (2026-11-04):
Claude Client ID Metadata Documents; writing from a connector or skill (`create`, `reopen`,
`watch_sent` as batch ops; `apply_changes` beside `stage_changes` when `server.mcp_writes` is
`apply`; the mail sweep closes a watched task when the mail is sent). Wave 9 (2026-11-04): the Today
summary (`factotum/summary.py`: the planner's verdict in `state.summary`, staleness decided by
Python, a light rewrite run, Refresh = sweeps + planner through the scheduler), removing a due date
(`due: null`, `nodue`), foldable sections, the Top rail's tiles and jump-to-task. Wave 10
(2026-11-05): tasks suggested from mail (`mail_sweep.py` keeps `mail_new` evidence, `factotum/mail_triage.py`
and `prompts/mail-triage.md` turn it into Review cards), growing prompt boxes, Chat attachments and
Delete thread, the Log's Timeline / Changes / Runs / All views. Stage 1 of the linked-tasks design (2026-11-10,
`docs/superpowers/specs/2026-11-10-linked-tasks-design.md`): the installable app, task and tab
addresses with Back, the phone task page, the short selection bar, Sign in again, fresh on return,
self-update by build stamp; the command leftover fault and the brief retry fault. Stage 3 (2026-11-10): a
neutral start: without `config/factotum.yaml` the app runs on `config/factotum.starter.yaml` and says so (one
stderr line, a banner on every tab); absent means off for every scheduled paid or mailing switch (ripples and filing,
on unless switched off, are the two exceptions since 2026-11-11), with one table of
code defaults (`config.DEFAULTS`, read through `C.value`); `factotum effective` prints each switch's value and
origin; accounts are seeded once (`state.accounts_seeded`); Settings shows effective values and saves only the
control that changed; the example is a reference with placeholders, and the suite loads
`tests/fixtures/factotum.fixture.yaml` instead. Stage 2 (2026-11-10): notifications from the app
(`factotum/webpush.py`, `factotum/app_push.py`, `web/sw.js`, Settings → Notifications, `notify.provider`:
ntfy, the app or both). Stage 4a (2026-11-10): links between
tasks (`part_of`, `waits_on`, `same_as` in the `relations` table; `link` / `unlink` / `merge` / `add_note` as
batch ops; undo that skips what changed since; suggestions as `link_suggestion` evidence; one derived-facts
step, `relations.annotate`, in front of scoring, lifecycle, the brief, reminders and the summary; payloads
and the agent's tools; `PRAGMA user_version` migrations with backups; `scoring.links` in config). Stage 4b
(2026-11-11): links on the page (badges, the All / Linked / Ready now filter and the Linked view, Today's
link-aware order, the opened task with History, the task page and its trail, Review's link reasons and
suggestions, the Log in words, "Free now" after a reminder's Done). Stage 5 (2026-11-11): ripples (`factotum/ripple.py`,
`prompts/ripple.md`: a closed, changed or merged task queues its linked tasks, one light run with no tools
rewrites their text as an undoable `ripple` batch and stages everything else on Review), the outcome
question on close, "Task-N is free now", the Review block and Settings controls. Stage 6 (2026-11-11): in place and by hand (the conversation on a Review card,
under the Today box and in an opened task; New task on Enter with its preview and the phone sheet; the editor; linking
by hand; Find any task). Stage 7 (2026-11-11): suggested links (`factotum/suggestions.py`: twins, shared threads and "Task-N" in text as `link_suggestion` cards, one per pair ever, at most `links.suggestions_per_review` offered a day), links proposed by the planner, a recording and mail triage (`follow_thread`), and `factotum/filing.py`: a task made by hand is filed by one small no-tools run into dashed chips. Stage 8 (2026-11-11): app extras: the Review count on the installed app's icon (one read-only count, `review_queue`, for the tab, the icon and the pushes that are sent anyway; `notify.app.badge`) and long-press shortcuts to New task (`/new`) and Review. The polish pass and final review (2026-11-11): Create on a Review card is one undoable batch; ripples and filing are on by default; every writer on the API's shared connection takes one lock; `links-check` reads only (no migration); a run kind the config names no budget or timeout for gets the example's (`runner.BUDGETS_USD`, `TIMEOUTS_S`). Search and editing on Review (2026-11-18,
`docs/superpowers/specs/2026-11-18-search-and-review-editing-design.md`): the Search tab (`factotum/search.py`: words, close spellings, a date range,
filters with counts; `GET /api/search/advanced`, the `tasks_search` tool, `python -m factotum search`; its own conversation, origin `search`), the editor and
the link tools in a Review card, a suggestion card as an editable draft with its own conversation (origin `suggestion`, `chat_threads.card_id`), Why now in
the editor, `reopen` as a chat proposal; and the Plaud trigger looking at its mailbox every minute, pushed or not. Stage 1 of a spoken Review
(2026-11-19, `docs/superpowers/specs/2026-11-19-spoken-review-design.md`, built on the branch `spoken-review`): Review's decision rule in Python
(`factotum/review_decide.py`), the queue and its cards outside the API (`review_queue.items`, `review_queue.today`, `factotum/review_cards.py`), one
tray for every device on the server (`factotum/tray.py`, the tables `tray`, `tray_rev`, `tray_carried`; `GET /api/tray`, `POST /api/tray/ops`,
`/api/tray/carry`, `/api/tray/apply`, `POST /api/review/decide`), the page's tray as its mirror with the old local tray carried once, Pin and
Long-term beside under `<id>:top` / `<id>:lt`, and `decideOn` for a card conversation's decisions and Create / Dismiss on a suggestion card.
Stage 2, first half (2026-11-20, plan `docs/superpowers/plans/2026-11-20-spoken-review-stage-2.md`): Review's own order (`review_queue.order_key`,
urgent first, cards among tasks), who wrote behind "Thread updated" and "Mentioned in Slack" (`evidence_lines`), the *Back* reason wired and
"reminder missed" gone; Review as a pass held on the server (`factotum/review_pass.py`, the tables `review_passes`, `review_pass_items`, which are `walks` / `walk_items` since 2026-11-23;
`GET`/`POST /api/review/pass`, `/pass/now`, `/pass/{id}/move`): Next leaves an item undecided and it comes round, Back, Go to, the
checkpoint after "Items per sitting", the offered stamp on arrival, two devices following one cursor; every Review press through
`reviewRun` and `decideOn`; `GET /api/review` reads only. Stage 2, second half (2026-11-20): a suggested answer where the database
supports one (`factotum/recommend.py`, `review_queue.risky_close`, the option `rec` carrying the steps it showed, key `a`, `review.recommend`);
alike new tasks of one recording, course or thread as one group (`review_pass` groups, Keep all, One by one, `POST /api/review/pass/{id}/group`,
`review.group_alike`); the spoken card (`factotum/spoken.py`, `dates.say_day` / `say_whose`, `spoken` on the View, "Show how it would be read");
then the review's fixes: no close suggested on a proposal, a link alone beside a reason only the owner answers, the settle guard over the whole
card, strangers' quote marks out. Stage 3 (2026-11-20): Review by voice through the Claude app (`factotum/review_mcp.py`: seven tools,
`review_start`, `review_next`, `review_more`, `review_status`, `review_decide`, `review_undo`, `review_apply` in apply mode, on the connector's
`/mcp` and the stdio skill server; the skill `skills/factotum-review`; `dates.resolve_spoken`; the question first with a single-use token; a
spoken Apply bound to the tray's revision; `elsewhere`; the page's "Through Claude" line, chip, toast and Log words); then the review's fixes:
undo takes back the whole answer and what a yes staged beside it, "next tuesday" is next week's, a reminder must be ahead, an item is read
out by this client before it is decided, card names marked as data, the stdio server reads Settings per call. Usage monitoring (2026-11-20, plan `docs/superpowers/plans/2026-11-20-review-aloud-part-1.md`): a run's tokens, model and turns kept
in `runs` (`runner.Usage`, `db.log_run`), `factotum/usage.py` and `GET /api/usage`, the Log's fifth view, Usage; Review aloud, stage 2 (2026-11-21, design `docs/superpowers/specs/2026-11-20-review-aloud-design.md`, research
`docs/superpowers/research/2026-11-20-review-aloud/`, plan `docs/superpowers/plans/2026-11-20-review-aloud-part-2.md`, built on the branch
`review-aloud`): the page reads each Review item aloud in a reading voice (Kokoro, a local model run by `factotum/speech/worker.py` under its own Python,
SETUP §23; `factotum/speech/__init__.py`, `python -m factotum speech-check`) from a tap on "Review aloud" (`review.aloud.enabled`, `speech.voice` with Play in
Settings), as one live session (`factotum/aloud/session.py`, the tables `aloud_sessions`, `aloud_read`) whose clips (`factotum/aloud/clips.py`) the
`/api/aloud*` routes serve; a tap on any Review control stops the voice; answers were by tapping and nothing was heard back until stage 3 (below). Also the tray origins `said` and
`assistant`, the pass driver `aloud`, and the hourly cap failing closed for a `review` batch not marked as the owner's. Stage 3, listening (2026-11-21, plan
`docs/superpowers/plans/2026-11-21-review-aloud-part-3.md`, same branch): the page listens between the voice's sentences (a detector that runs in the browser, vendored
under `factotum/web/vendor/vad/0.0.31/` by `tools/vendor_vad.py` and served from `/vendor/vad/0.0.31/`; the clip goes up to `POST /api/aloud/say`; a second local
model, the ear, `faster-whisper` under the speech environment's own Python, in a worker process of its own, `speech.Ear`, `speech.ear_for`), and a matcher in Python
(`factotum/aloud/match.py`, pure) turns a whole short utterance into an answer; `factotum/aloud/turns.py` takes one turn (the guard, the question, the reply) and acts
only through `review_mcp`'s functions as the owner's word (source `said`, which is now written, a spoken Apply by hand), a question the owner answers Yes / No by voice,
tap or typed line (the bar's Yes / No and its typed box), the table `aloud_turns` and three columns on `aloud_sessions`, `review.aloud.listen` ("Listen for answers"),
`speech-check`'s two new lines. No Claude run anywhere in it. Sentences (what the matcher does not take is answered "I heard …, which isn't an answer here") are
stage 4's (built, below), the phone's tuning stage 5's. Then the whole-stage review's fix pass (2026-11-21): every say names the question
the bar shows (`showing`) and the server answers no other; the app's own last words come back are noise (`after_ms`, `tail`, `turns.ECHO_GUARD_MS`); "on the screen"
only of screen rows; "Which day?" as a question a bare day answers (`kind: day`); a late turn writes nothing (`turns.SAY_LATE_S`) and an overtaken one is not heard;
the ear's idle clock touched by a live session; the microphone closed after a minute of any pause, at sign-out and when it is lost; the licence texts in the detector's notice. Stage 4, sentences (2026-11-21, plan `docs/superpowers/plans/2026-11-21-review-aloud-part-4.md`, same branch):
what a short answer does not cover (typed, or spoken with two words and a clear clip, never noise: `turns.take`'s `sentence`, `turns.hand_off`) goes to one
Claude process kept open for the session (`runner.KeptOpen`, `runner.kept_command`, started at the first sentence; `factotum/aloud/assistant.py`,
`prompts/aloud.md`, since 2026-11-23 `prompts/assistant.md`; run kind `aloud_turn`, `runs.kind` `aloud-turn`, Sonnet, $1.00 a session summed in Python, 60 s a turn; `review.aloud.sentences`, on
when absent, `claude.aloud.model`), through the aloud mode of the stdio MCP server (`FACTOTUM_ALOUD_SESSION`, `ASSISTANT_TOOLS`, `session.assistant_guard`,
the open turn on the session row) and a new tool, `review_edit` (since 2026-11-23 `focus_edit`), so Claude stages changes with origin `assistant` on the item in front and the server reads
them back (`assistant.clean_sentence`, `claim_tier`); the reply as it is made (`GET /api/aloud/reply`, the page's thinking state, `aloudPollReply`), the
ending, "Said aloud" on a card's conversation (`chat_messages.via`), and sessions on Log → Usage (`usage.sessions`). Not built: interrupting a running turn
by voice, the Factotum card inside the Claude app (the warm process and the phone's tuning are stage 5, below). Then the whole-stage review's fix pass
(2026-11-21): "staged this turn" read from the tray and tool results matched to their calls by id; the server says what a turn took back or replaced; a dead
turn's thread starts nothing and each process is bound to the session row by a nonce (`claude_nonce`); more claim verbs, and the model may not speak in the
server's words; a killed turn counted by a floor or its streamed tokens; `released` on the next say; "undo" takes back Claude's rows first; "that's all"
stops; the item's question after a failed turn; Answering and the bar's other words; Usage's one predicate and "did not run". Then a last round
(2026-11-21): the correction is "Nothing new was staged." and a model sentence with "staged" in it is said then corrected when the tray holds a row on
the item in front; three prompt rules (plain present words, no announcing a lookup, "your"); a reply let go is "Let go before it was answered." on the
card; an empty nonce refused; a passed turn says nothing taken back; Claude's rows undone only while the tray's newest write is theirs. Stage 5, on the phone (2026-11-21, plan
`docs/superpowers/plans/2026-11-21-review-aloud-part-5.md`, same branch, built without the phone): `python -m factotum aloud-report` and the nightly pruning of `aloud_turns` (`factotum/aloud/report.py`); the pauses and
thresholds as file-only `review.aloud.tune.*` (`factotum/aloud/tune.py`, `GET /api/aloud`'s `tune`); MP3 clips behind `speech.clip_format` (WAV by default); a warm Claude process at the session's start
(`Assistant.warm`) and a keeper that holds the speech workers loaded (`factotum/aloud/keep.py`, `speech.keep_warm_s`); one-word answers measured through the real detector and ear (`tools/aloud_words.py`; no default
moved) and the matcher's loose path for one small word before a short answer (`match.EAR_LEAD`, `Match.loose`); two per-device switches in browser storage, earbud mode with the media keys and the audio session type;
a restart in the middle that leaves nothing behind (the worker's `watch_parent`, the shutdown, `deploy/factotum.service`; `tools/aloud_restart.py`); the microphone's permission line and a phone-sized bar; a twenty-minute
soak (`tools/aloud_soak.py`); and the owner's field checklist (SETUP §23 "On the phone", served at `/static/aloud-field.html`, linked from Settings → Review). Left for the phone: the owner's checklist decides the two
device switches' defaults, `speech.clip_format`, the tuning values, and whether the iPhone keeps the microphone permission across launches. Not built: interrupting a running turn by voice, the Factotum card inside the Claude app.
Then the whole-stage review's fix pass (2026-11-21): a watchdog for a clip that stops without ending (`aloudWatch`: Paused, "The voice stopped: tap Resume to go on."), a refused microphone said beside
the start button, the bar's question three lines on a phone and the reply's row kept its height, Next and Previous by media key only where a real key would, no key on a hidden page or taking a session over,
earbud mode's Your turn until the microphone is open again and its no-frames check, the session type back to `auto` when the microphone closes; a failed MP3 sent as WAV, misspelt tuning keys
named by `aloud-report`, "stop it" and "let's stop", the shutdown, the warm start and the keeper tightened; the soak tool free by default and failing on any finding.
Stage 0 of the assistant (2026-11-22, design `docs/superpowers/specs/2026-11-22-assistant-design.md`, plan
`docs/superpowers/plans/2026-11-22-assistant-stage-0.md`, built on the branch `assistant`): one set of definitions every surface reads
(`factotum/definitions.py`: the owner's day, a due's day, overdue and slipped, offered, sizes, reasons, orders, the screen's groups),
`dates.resolve_window`, the named views (`factotum/views.py`: `resolve`, `run`, `still`, the tray laid over by `as_applied`, `screen_lists`),
their words (`spoken.task_line`, `view_words`, the `v_…` sentences, corrected by ear), `GET /api/lists` and the page drawing Today and Timeline
from the server's lists, the brief, the summary and `tasks_query` on the definitions, and `python -m factotum view`; what the owner sees: S1
Timeline's Overdue firm dates only beside a new "Soft dates passed", S2 Top-then-score inside the urgent groups, S3 a staged move regroups one
round trip later, S4 the brief leaves Later out of its urgent groups and counts it, S5 the owner's day wherever a person reads "today", S6 a due
with an offset on the owner's day of that instant. Then the whole-stage fix pass (2026-11-22): the screen's score groups ordered by
the stored score and Top rank until Apply (Ruling 16), the brief's "N set for later." in a section that lists nothing (Ruling 17),
lists that cannot be built leaving the page its plain group instead of an error (Ruling 18). Stage 1 of the assistant (2026-11-23,
plan `docs/superpowers/plans/2026-11-23-assistant-stage-1.md`, same branch): Review's pass moved onto a general walk engine
(`factotum/walk.py`, Review its first kind `review_pass.REVIEW`, `review_pass` kept as its facade) and into the tables `walks` /
`walk_items` through migration 3, with a live pass carried; one reading of a Top rank outside Review (`definitions.top_rank`) and the
rail's number said (`definitions.top_places`); Review reads a Later as Today does (`lifecycle.set_for_later`), the stage's one visible
change; the parity harness (`tests/review_parity.py`, the frozen pass, the golden file) and `tools/walk_parity.py`. Nothing is spoken
yet in stage 1. Stage 2A of the assistant (2026-11-23/24, plan `docs/superpowers/plans/2026-11-23-assistant-stage-2a.md`, same branch;
the server only, the page unchanged): the voice on every tab as "Assist mode" beside Review mode. The engine's changes (`walk.py`: a
savepoint per walk after an Apply, `Kind.moves` / `undecide` / `first_in_front` / `own`, `end_session`, `snapshot`, `note_own`) and a
session's two walk kinds (`factotum/session_walks.py`, `list` and `one`, registered with Review's by `factotum/kinds.py`); the session's
columns, `walks.own_json` and the tables `assistant_seen`, `assistant_read` as additions (`db.MIGRATIONS`, `user_version` stays 3); the
focus, its token and the guard that fails closed (`aloud/focus.py`, `session.guard(token=, need_heard=)`); the fast path
(`aloud/state.py`, `aloud/confirm.py`, `match.match_in` and its stage-2 tables); the Assist-mode turn (`aloud/assist.py`) and the one
function in front of both modes (`aloud/core.py`); the session thread (`aloud/convo.py`); the model's two new tools, six renamed ones and
the wrapper that records what each returned (`mcp_server.py`); one prompt for both modes (`prompts/assistant.md`, replacing
`prompts/aloud.md`) and the message's new keys (`aloud/assistant.py`); the press tables, the page token and the `/api/assistant/*`
routes (`api.py`); `assistant.enabled` (on when absent, no control until 2B); `python -m factotum assistant`; a recording of every
sentence Review aloud says (`tests/review_said.py`) and the golden file re-recorded once (`GOLDEN_TREE`). What the owner sees at
this deploy: nothing of Assist mode from today's page (every page session is Review-only); more taps count as a press; every Review
aloud turn is also recorded in a session thread the Chat list hides, with no end date; Review aloud's model has the new prompt and
six renamed tools; `factotum effective` shows `assistant.enabled` on. Nothing was spoken on other tabs until stage 2B (below). Then
the whole-stage fix pass (2026-11-24): Ruling 27 fixed as widened (the voice lays a staged name, `waiting_on` or `counterpart` over
the stored value only from the owner's own rows: `views.as_applied(..., speech=True)`), a tray op that changed nothing counts no
press, `TURN_WORST_USD` 0.08 after the measured first turn, a Who row taken back said as "its waiting on", the statement-count
test counting only the request's threads; the paid checks recorded (SETUP §18). Stage 2B of the assistant (2026-11-24, plan
`docs/superpowers/plans/2026-11-23-assistant-stage-2b.md`, same branch; the page, built under the owner's leaner regime from
Task 7 on): Talk in the header of the task tabs and a phone's task page (`aloudTalk`, `mode: "assist"`), the bar's focus line,
heard reported only after a line ended or a press the server certainly counts cut it (`aloudHeard`, `aloudCountsSure`), the
follow and the remote bar (`GET /api/assistant/now`), the stack beside the panel (the numbered list and the Conversation,
`aloudStack`, six pure `stack…` helpers), the phone's bar under a task page in Assist mode only (`body.aloud-aok`), Settings'
"Talk on every tab (the assistant)" and the field checklist `/static/assist-field.html` (SETUP §23, A1 to A12), Chat's Spoken
sessions, read only; Review aloud on the Review tab starts with `mode: "review"` (Ruling 1) and a Review-mode session behaves
exactly as deployed on every tab (Ruling 11: only an Assist-mode session lives across tabs); the server's part (`mode` and the
reply's extras, the strip's `thread_id`, the walk rows' `changed`, `GET /api/chat/threads` `{threads, sessions}`, a reminder's
Done / Snooze counting a press, the eager drop, the nightly pruning of a session's records, "It was needed by" for a past day,
two prompt lines); the frozen aloud controller and its differential (`tests/js/aloud_8fb301c.js`, `tests/aloud_frozen.py`,
`tests/test_aloud_page_parity.py`); the keepers stopped by `tests/conftest.py`; the soak tool's three faults fixed; the terminal
command's carried fixes; the page tests' programs on node's stdin (Ruling 13). Stage 3 of the assistant (2026-11-24, plan
`docs/superpowers/plans/2026-11-24-assistant-stage-3.md`, built on the branch `assistant-s3` under the lean regime; the ledger
`.superpowers/sdd/2026-11-24-assistant-stage-3/progress.md`): stepping through any list by voice ("step through them", then next,
skip, keep, back, keep going; `Kind.steps_when` and `walk.step`, the list's checkpoint Review's "Items per sitting", the Walk rows,
the bar's step line and the earbuds; the view `quick` within the working list; the model's `assistant_view` with `step` and
`walk_move` next / back); adding a task by voice: his own dictation ("add a task …", "new task …", "remind me to …") made at once
as one undoable batch (`factotum/aloud/capture.py`, `by_hand.add`'s `reminders=` and `cause=`), or, when the model composed the
words (`add_task`, the 31st aloud tool), a CARD in the new holding place (`factotum/cards.py`, the additive table `cards`, no
migration) he accepts or discards by voice or on the page (the stack's Waiting block, Today's "From the assistant", `/c/<id>`),
heard only through its tagged clips (`{card: id}`); "what's waiting"; "undo" by the kind of the newest act (a tray write, an add,
a card decision), never a task changed since; the card routes and the walk routes; the nightly cards prune
(`assistant.cards.keep_days`, file only); `view quick` from a terminal (exit 2). Its one paid check is the lead's (SETUP §18).
Open: below, "Known open points after stage 3". Stage 4 of the assistant (2026-11-24, plan
`docs/superpowers/plans/2026-11-24-assistant-stage-4.md`, built on the branch `assistant-s4a` under the lean regime, with stage 3 as
deployed merged in at c9ca953; the ledger `.superpowers/sdd/2026-11-24-assistant-stage-4/progress.md`): web lookups, findings and the
owner's own read-only sources in an Assist-mode session. A lookup is asked only by the model's `lookup_request` (no fast-path row) and
leaves at once only when every word of the question is his own from that turn's heard text (`outside.own_words`), else it is asked
first (a stored question of kind `lookup`, its single-use token bound to the question's hash; a yes by voice, a tap, or a question he
edited on the card); `assistant.web.enabled` and `.fetch` are OFF when absent (Ruling 1) and read at the moment something would
leave; the worker (`outside.Lookups`, two readers at most, an hourly count and a daily dollar bound) writes the `egress` row before
the reader starts; the reader (`factotum/claude/reader.py`, `prompts/lookup.md`) is one `claude -p` with WebSearch and WebFetch
only, no MCP server, no skill, an allowlisted environment, a PreToolUse hook (`factotum/urlcheck.py`) and a watchdog that ends the
run on any other tool, a private fetch or a ninth model call; what comes back is a `finding` card only through
`outside.clean_findings` (at most three claims, asked at 30 words and kept up to 45, a plain host, never `evidence`), said at a gap of an Assist-mode
session on the page holding it and heard only through its tagged clips; "add that to the task", "add it to this one" and the model's
`finding_note` stage an `add_note` Python builds; his own sources (`factotum/sources.py`, `factotum/mcp_http.py`, declared in the file,
the token in `.env`, listed by `source-check`, ticked in Settings) are offered to an Assist process as `src_*` tools; the additive
tables `lookups` and `egress` (no migration, `user_version` 3), pruned after a year; on the page the stack's lookups and findings,
Today's "From the assistant", `/c/<id>`, an opened task's Web lookup section, Settings → "Web lookups and your sources", Log → What
left and Usage's web line; `lookup-check`, `source-check`, `assistant --lookups`. Its paid checks P1 to P3 are the lead's (SETUP
§18 "This release: web lookups, findings and your own sources"). Open: below, "Known open points after stage 4". Stage 5 of the
assistant (2026-11-24, plan `docs/superpowers/plans/2026-11-24-assistant-stage-5.md`, built on the branch `assistant-s5` under the
lean regime, with stage 4 as deployed merged in at cd5280c; the ledger `.superpowers/sdd/2026-11-24-assistant-stage-5/progress.md`):
the hand-off to Claude Code. In an Assist-mode session "write a prompt for Claude Code to …" makes the model's `handoff_draft`
draft a PROMPT CARD (`factotum/handoff.py`, the brief built in Python by `factotum/handoff_brief.py` from `prompts/handoff-brief.md`,
others' words only in one fenced data section, the read mark and the copied-line flag from Python's own records) and send nothing;
he edits it, copies it, or sends it with Send to… and a tap on a sheet that names the machine, the folder, where, what it may do,
the cap and the hours (a single-use token bound to all of it, the `egress` row before the start); Factotum reaches a machine
through ONE function (`factotum/handoff_machines.py` `call`) and runs there only `tools/factotum-handoff` (the wrapper: five verbs,
the prompt on stdin, every limit from that machine's own JSON file, a detached supervisor in its own `systemd-run --user` unit,
over SSH behind a forced command on a restricted key); the scheduler follows each live run (`Scheduler._handoffs`); an end writes one
`runs` row and, with a task, one `handoff_finished` evidence row that brings the task to Review as "A hand-off finished" (or
"Factotum lost track of a hand-off"), the report shown and said as others' words, nothing suggested, nothing closed, no batch;
"how did that go?" gets the state; Settings → Hand-off (`handoff.enabled`, OFF when absent) and `handoff-check`; the additive tables
`handoffs`, `handoff_tokens` and `assistant_read.runs_json` (no migration, `user_version` 3). Then the voice guide the owner asked
for and approved (Task 7): "What can I say?" beside Talk and in Settings → Review opens an overlay at `/help/voice` with a how-to and a
spoken command reference the server builds from the matcher's own tables (`factotum/aloud/guide.py`, `GET /api/voice/guide`), and
Assist mode's "what can I say" ends "The whole list is under What can I say, on the screen.". Then the whole-stage review's fix pass
(b90106d, a471f58): the sheet's Send only on a pointerdown on it 600 ms after it was drawn, Send to… busy while its check runs and
only on the full card, a sent card's run read by its card id and Today's "Sent to Claude Code · N", and its cheap fixes. Its paid
checks P0 to P4 are the lead's, on the owner's machines once he has set them up (SETUP §18 "This release: hand-off to Claude Code,
and the voice guide", "Hand-off machines"). Open: below, "Known open points after stage 5". Hand-off approval (2026-11-25,
design `docs/superpowers/specs/2026-11-25-handoff-approval-design.md`, plan `docs/superpowers/plans/2026-11-25-handoff-approval.md`,
built on the branch `handoff-approval` under the lean regime; the ledger `.superpowers/sdd/2026-11-25-handoff-approval/progress.md`):
folders in Settings, every run approved with a passkey. The wrapper is version 2 (six verbs: `describe`, `check`, `request`, `approve`,
`status`, `stop`; `start` gone; no folder list in its file; an `approve` block of the passkeys it trusts and optional `limits`), and it
starts a run only on `approve`, after verifying a passkey signature over a challenge that covers everything the run will use;
Factotum's send makes a request (`handoff.request`, the card `awaiting`, Factotum's own notification "Approve a hand-off?"), and the
card's page shows what the MACHINE says it would run with Approve (Face ID first in the tap, `navigator.credentials.get`) and Refuse
(`handoff.approve`, `claim`, `approved`, `refuse`, `lapse`; `POST /api/handoffs/{id}/approve` and `/refuse`); a refused, refused-by-him
or lapsed request leaves a draft to send again; folders (`handoff.folders`), the machines' switches (`handoff.machines_off`) and the
passkeys (`factotum/passkeys.py`, the table `passkeys`) are managed in Settings → Hand-off; the additive tables `passkeys`,
`handoff_requests` and seven `handoffs` columns (`user_version` 3); `handoff-check` reads the folders from the database read-only.
What the owner sees: nothing until a machine is set up for version 2; then Settings → Hand-off's machines, folders and Passkeys, and
on each send the approval on his phone. Its paid checks P0 to P4 are the lead's, re-planned for version 2 (SETUP §18 "This release:
hand-off approval"). Open: below, "Known open points after hand-off approval". The app's own Face ID lock is the next design.
The navigation round (2026-11-26, branch `settings-nav`): the tab order Today, Review, Chat, Search, Timeline, Projects, Log, Settings;
Settings in ten sections (eleven since task stats 1a, below) with a sticky section menu that marks every section on the screen, and the same menu in the voice guide.
Task stats, stage 1a, "the record" (2026-11-26, design `docs/superpowers/specs/2026-11-25-task-stats-design.md`, plan
`docs/superpowers/plans/2026-11-26-task-stats-stage-1a.md`, built on the branch `task-stats-1a` under the lean regime; the ledger
`.superpowers/sdd/2026-11-26-task-stats-1a/progress.md`, kept under `.superpowers/kept/task-stats/stage1a/` after the deploy): what nothing
can rebuild later, recorded in eight additive tables (`stats_days`, `stats_day_counts`, `stats_day_tasks`, `canvas_states`, `task_time`,
`followups`, `task_answers`, `recordings`; no migration, `user_version` 3, nothing pruned): the nightly snapshot of the open list on the
line before `expire` (`factotum/stats_snapshot.py`: `take`, `fill_horizon`, the late fill of event days); what Canvas said of each item (six
flags, the state, the days a handed-in and a graded state were first seen, one yes or no flag for an automatic zero, never a grade or a score:
`canvas.py` `record_states`, `zero_reading`, `states_job`, `sweep canvas --states --days-back N`; the History of a Canvas close names what Canvas
said); each recording's start and length (`recordings`, `plaud.duration_seconds`, `sync_file.keep_recording`); the owner's own answers to
"how long did it take?" and a "Working on it" start mark through three record ops (`time_answer`, `start_mark`, `followup_answer`: `batches`
`RECORD_OPS`, `_record_op`; the one reader `factotum/task_records.py`; `POST /api/tasks/{id}/time` and `/start`); the rows that wait for Review's
follow-up questions (`factotum/followups.py`: `make_rows` every five minutes, `waiting_all`, `toast_offer`; `POST /api/stats/time/ask`); the page's
one line after an Apply off Review (six answers, Not sure, Skip, at most three a day, `timeLineHtml`), History and the Log in words, Settings →
Stats with one switch (`stats.time.ask`); the definitions in `definitions.py` (`time_bounds`, `took_eligible`, `dropped_eligible`, `time_draw`).
What the owner sees: the line after some tasks he finishes, "Working on it", Canvas closes that say what Canvas said, answers in words in
History, one switch; he hears nothing new and nothing paid runs. His two config lines (`stats.time.day_minutes: [480, 720]`,
`stats.time.week_days: 7`) go in his own file BEFORE the restart (SETUP §18 "This release: task stats, the record"). Stages 1f (Review's
follow-up questions, built, next paragraph), 1s (the Stats tab and its engine), 1v (stats by voice), 1b (tags), 1t (the tag question), 2 (the public page) and 3 (the
resume export) follow; open: below, "Known open points after task stats 1a".
Task stats, stage 1f, "follow-up questions on Review" (2026-11-26, plan `docs/superpowers/plans/2026-11-26-task-stats-stage-1f.md`, built on the
branch `task-stats-1f` under the lean regime; the ledger `.superpowers/sdd/2026-11-26-task-stats-1f/progress.md`, the briefs and reports
`.superpowers/sdd/2026-11-26-task-stats-stage-1f/`, kept under `.superpowers/kept/task-stats/stage1f/` after the deploy): the `followups` rows of 1a
become Review's THIRD kind of item, key `f:<kind>:<task id>`, last in the order, at most ten a sitting, no schema change (`user_version` 3,
`_not_migrated` still nineteen), no new Settings key, no Claude run. The source and the counts (`factotum/followups.py`: `waiting_keys`,
`items`, `item`, `parse_key`, `key_of`, `KEY_RE`, `ANSWERS`, `stage_entry`, and the catch-up `seed` that `make_rows` calls once, `SEEDED_KEY`,
`CATCHUP_DAYS`; `review_queue.items`' `followups`, `order_key`, `followup_count`, `count`, `undecided_count`; `lifecycle.MORE_LABELS`' two labels
at the end of `ORDER`; `scheduler._review_push`; `walk.py` changed by two lines); the rule, the tray and the pass (`review_decide._followup`,
`OPTIONS["f"]`, `load_item`; `tray.ITEM_RE`, `summary`'s `answer`, `apply`'s `time_bounds`, `changes_for`'s `RECORD_ELSEWHERE`;
`review_pass.options`, `_settled`, `_line`, `_decision`, `WORDS`); Review aloud and the Claude app (`spoken.entry` for kind `followup`, `SYNONYMS`
for the twelve answers, the first small matcher rule in `match._match` shipped inert, `guide.py`'s three entries, `review_mcp`'s `_answer_of`,
`_decided_words`, `_q_step`, `_decisions`, `elsewhere`, the skill's paragraph; `turns.py` and every tool's schema untouched); the page
(`FOLLOW_WORD`, `followItemHtml`, `followRun`, `takeBack`, `stageKey`, `changeWords`, `.fcard`, the controller's one edit `/^[tsgf]:/` declared as one
`EQUIVALENT` entry). What the owner sees: from the day after the deploy, up to ten cards at the end of Review ("A question about finished
work", "A question about a dropped task"), the catch-up's large tasks first, the number beside Review and on the icon and the daily reminder
higher by the questions waiting; Review aloud reads them last and takes "a few hours", "no time for it", "not sure", "skip"; nothing paid runs.
The paid check T6 ran once ($0.0785 of the owner's $1.25 for all stages). Its deploy, window and back-out (end a live Review pass that holds a
follow-up FIRST) are SETUP §18 "This release: follow-up questions on Review"; open: below, "Known open points after task stats 1f". Still to
come: 1s, 1v, 1b, 1t, 2, 3.
Retiring the old Notion
pages and plaud-sync is the user's checklist (SETUP §15). Update this paragraph when something lands.

## Where things live

| Touching… | Read first | Code |
|---|---|---|
| tiers, fading, last call, review queue, import buckets | SPEC §5, §12 | `factotum/lifecycle.py` |
| score / priority | SPEC §5 table | `factotum/scoring.py` (parameters under `scoring:` in config) |
| what a change may set, undo | SPEC §2, §4 | `factotum/batches.py` (`SETTABLE`, `OPS`) |
| `done 389 392` and friends | SPEC §6 "Commands" | `factotum/commands.py`, `factotum/dates.py` |
| Settings-tab keys, config precedence | SPEC §9 | `factotum/config.py` (`SETTINGS_KEYS`) |
| schema | SPEC §4 | `factotum/db.py` (`SCHEMA`, `TASK_FIELDS`) |
| API routes, static UI | SPEC §9 | `factotum/api.py`, `factotum/web/` |
| the one-time import and the interim `--new-only` sync | SPEC §12 | `factotum/importers/notion_tasks.py` |
| Notion property names, sink toggles | SPEC §7 | `config/factotum.example.yaml` `sinks:` |
| the scheduler tick, daily jobs, run logging | SPEC §10 | `factotum/scheduler.py` (`Scheduler.tick`), `db.log_run` |
| reminders firing, repeats, action tokens | SPEC §10 | `factotum/reminders.py`, `factotum/notify.py` (ntfy) |
| the morning brief, SMTP | SPEC §7 | `factotum/brief.py` (`build`, `send`, `smtp_settings`) |
| Google Calendar auth, events, sweep | SPEC §6, SETUP §6 | `factotum/gcal.py` |
| headless Claude runs: command, budget, envelope, auth failure | SPEC §8 | `factotum/claude/runner.py` (`run`, `extract_json`) |
| the Plaud trigger mail, sender authentication, seen uids | SPEC §6 | `factotum/plaud_trigger.py` (`authenticated`, `process_mailbox`) |
| locating a recording, the two files | SPEC §6 | `factotum/plaud.py` (`locate`, `fetch_files`) |
| the sync-file prompt, applying its JSON, retry, alert | SPEC §8.1 | `factotum/sync_file.py` (`build_prompt`, `apply_result`, `run`), `prompts/sync-file.md` |
| project descriptions, tie-breakers, note types | SPEC §8.1 | `config/factotum.example.yaml` `taxonomy:` |
| the Notion note page, markdown → blocks | SPEC §7 | `factotum/notion_notes.py` (`upsert`, `md_to_blocks`) |
| Mailbird MCP (read-only), the mail sweep, evidence, Review flags | SPEC §2, §6 | `factotum/mailbird.py` (`READ_TOOLS`), `factotum/mail_sweep.py` (`sweep`, `review_flags`) |
| Canvas items → tasks, closes, announcements | SPEC §6 | `factotum/canvas.py` (`normalize`, `sweep`) |
| the morning planner: bundle, prompt, what gets applied | SPEC §8.2 | `factotum/planner.py` (`bundle`, `apply`, `run`), `prompts/planner-morning.md` |
| the MCP server a chat turn talks to, its tools, result caps, draft policy | SPEC §8.3 | `factotum/mcp_server.py` (`TOOLS`, `dispatch`, `known_recipients`) |
| chat turns, proposal validation, session resume, canned prompts | SPEC §8.3 | `factotum/chat.py` (`build_prompt`, `turn`, `_clean_proposals`), `prompts/chat-*.md` |
| streaming a headless run, per-run MCP config, isolation flags | SPEC §8 | `factotum/claude/runner.py` (`command`, `run`, `_run_stream`) |
| the Notion tasks mirror: schema-typed properties, which rows, `factotum mirror` | SPEC §7 | `factotum/notion_mirror.py` (`properties`, `sweep`), `tasks.mirrored_at` |
| a skill staging a batch, the tray banner, the HTTP MCP route and its allowlist | SPEC §15 | `factotum/mcp_server.py` (`stage_changes`, `Context.allowed`), `api.py` (`/api/proposals`, `/mcp`), `skills/` |
| Slack / Discord read tools, workspaces and servers, tokens | SPEC §6 | `factotum/slack.py`, `factotum/discord.py`, `mcp_server.py` (`slack_*`, `discord_*`) |
| verdicts on evidence (dismiss, accept, reviewed), planner suggestions on Review | SPEC §9 | `factotum/batches.py` (`judge_evidence`), `api.py` (`/api/review`, `/api/review/suggestions`, `SUGGESTION_KINDS`) |
| what a connector or skill may write: validation, staging vs direct apply, create, the sent-mail watch | SPEC §15 "Writing from a connector" | `factotum/mcp_server.py` (`_validate_changes`, `stage_changes`, `apply_changes`), `batches.py` (`_create`, `watch_fields`), `mail_sweep.py` (`watched`), `mcp_server.known_recipients` |
| the Slack mention sweep, "Mentioned in Slack", a mention as a suggestion card | SPEC §6 "Slack" | `factotum/slack_sweep.py` (`sweep`), `lifecycle.REVIEW_ORDER`, `mail_sweep.review_flags`, `planner.NON_PROVING` |
| tasks suggested from mail: what the sweep keeps, the triage run, the card, Create | SPEC §6 "Tasks suggested from mail", §8.5 | `factotum/mail_sweep.py` (`candidate`, `clean_body`, `_person`), `factotum/mail_triage.py` (`pending`, `apply`, `run`), `prompts/mail-triage.md`, `scheduler.py` (`_mail_triage`), `api.py` (`create_suggestion`, `open_suggestion`), `review_cards.py` (`suggestion_mail`), `web/app.js` (`cardItemHtml`) |
| prompt boxes, Chat attachments and the task picker, the Log's views | SPEC §9 "Wave 10" | `web/app.js` (`draft`, `typing`, `grow`, `chatAttach`, `pickMatches`, `renderLog`, `timelineHtml`, `batchLine`, `batchDigest`) |
| the Today summary: what it is about, when it is stale, the light rewrite, Refresh | SPEC §8.4 | `factotum/summary.py` (`store`, `stale`, `run`, `refresh_state`), `scheduler.py` (`_refresh`, `_auto_summary`), `api.py` (`/api/summary`), `prompts/today-summary.md`, `web/app.js` (`summaryHtml`, `pollSummary`) |
| folded sections, the Top rail's tiles, jump to a task's row | SPEC §9 "Wave 9" | `web/app.js` (`folds`, `group`, `todayGroups`, `timelineGroups`, `renderRail`, `jumpTo`) |
| links between tasks, merge, suggestions, migrations | SPEC §2, §4, §5, §15; design `docs/superpowers/specs/2026-11-10-linked-tasks-design.md` | `factotum/relations.py`, `batches.py` (`_link_op`, `_merge`), `db.py` (`VERSIONED`, `migrate`) |
| derived neighbour facts, the scoring wrapper | SPEC §5 | `relations.annotate`, `relations.scored`, `relations.score_one` |
| a task's History, relations, nearby | SPEC §9 | `api.get_one` |
| link badges, the link filter and the Linked view, Today's order | design §12.1, §12.2, §7.4 | `web/app.js` (`badgesFor`, `linkChipsHtml`, `overlayRel`, `linkView`, `linkedGroups`, `linkBarHtml`), Today's order and nesting in Python since 2026-11-22: `views.py` (`_arrange_today`, `_nest`), `definitions.ready_now` |
| staging links, notes and outcomes; Undo that skips | design §11.2, §6 | `web/app.js` (`stageKey`, `stageChange`, `changeWords`, `textExpect`, `suggestionStaged`, `undoBatch`, `undoSaid`) |
| the opened task: linked tasks, provenance, History, the task page and its trail | design §9, §12.3 | `web/app.js` (`detailCache`, `loadDetail`, `ensureDetails`, `swapDetail`, `historyHtml`, `historyWords`, `taskPageHtml`, `openPage`), `api.get_one` |
| "Free now" after a reminder's Done | design §14 | `api._page`, `relations.freed_by` |
| ripples: what queues, the run, what applies, the guard, undo following the cause | design §8, SPEC §8.6 | `factotum/ripple.py` (`enqueue`, `next_group`, `bundle`, `parse`, `guard`, `clean_proposal`, `apply`, `run`, `since`, `status`), `batches.py` (`apply`, `undo`), `scheduler.py` (`_ripples`), `prompts/ripple.md` |
| the outcome question, Free now | design §8.5, §14 | `api._page`, `reminders.save_outcome`, `reminders.free_now`, `web/app.js` (`askOutcome`, `saveOutcome`, `watchRipple`, `sinceHtml`) |
| suggested links: the detectors, one card per pair, the daily cap | design §10.1, SPEC §9 | `factotum/suggestions.py` (`why_not`, `suggest_pair`, `twins`, `threads`, `refs_in`, `text_refs`, `sweep`, `at_create`, `session`), `relations.twin_pairs`, `relations.shown_ids` |
| links proposed by the planner, a recording, mail | design §10.2 | `planner.apply` (`LINK_OPS`), `sync_file.apply_result` (`links`, `closed_rows`), `mail_triage.apply` (`about`), `batches` (`follow_thread`) |
| filing a task made by hand | design §10.3, SPEC §8.7 | `factotum/filing.py`, `prompts/filing.md`, `scheduler._suggestions` |
| filing chips, the mail card, Settings | SPEC §9 | `web/app.js` (`filingChipsHtml`, `mailAboutHtml`) |
| the claude.ai connector: metadata, registration, consent gate, arming, tokens, `/mcp` auth | SPEC §15, SETUP §16 | `factotum/oauth.py` (`consent_identity`, `verify_access_jwt`, `armed`, `token`, `check_access`), `api.py` (`/oauth/*`, `/api/connectors`) |
| the add line, adding at once, search | design §12.7, §12.9, SPEC §6 "The add line" | `factotum/commands.py` (`ADD_RE`, `parse_add`, `link_refusal`), `factotum/by_hand.py` (`preview`, `add`, `search`), `api.py` (`/api/add*`, `/api/search`) |
| the conversation in place | design §12.6, SPEC §8.3 | `chat.py` (`place_thread`, `PLACE_TEXT`, `resolve_staged`, `mark_staged`), `api.py` (`/api/chat/turn`, `/api/chat/place`), `web/app.js` (`placeOf`, `loadPlace`, `sendTurn`, `placeHtml`, `stagePlace`) |
| New task, the sheet, the editor, linking by hand, Find | design §12.7–§12.9 | `web/app.js` (`addTask`, `previewAdd`, `addPreviewHtml`, `sheetHtml`, `editorHtml`, `editKey`, `keysFor`, `pickerHtml`, `searchTasks`, `findHtml`) |
| the Search tab: the engine, its route, the tool, the command | SPEC §9 "Search" | `factotum/search.py` (`parse`, `closeness`, `run`, `said`), `api.py` (`/api/search/advanced`), `mcp_server.tasks_search`, `web/app.js` (`sq`, `srch`, `runSearch`, `setSearch`, `renderSearch`, `searchRowHtml`, `searchFiltersHtml`, `wireSearch`, `markHtml`, `bulkBarHtml`) |
| the Search tab's conversation, a suggestion card's conversation | SPEC §8.3 "Two more places" | `chat.py` (`BOX_ORIGINS`, `search_place`, `clean_draft`, `suggestion_place`, `place_thread`), `api.py` (`chat_turn`, `suggestion_row`), `web/app.js` (`BOX_PLACE`, `searchPlaceHtml`, `sgPlaceHtml`, `cardDraft`, `useOnCard`) |
| editing on Review: a task's card, a suggestion card's draft, Create with the draft | SPEC §9 "Editing on Review" | `web/app.js` (`rvEditHtml`, `reviewSubHtml`, `sgDraft`, `sgBody`, `sgFormHtml`, `sgRefresh`, `wireSuggestion`), `api.py` (`_create_suggestion`, `get_one` `peek`), `chat.clean_draft` |
| the installable app: manifest, icons, the page head | design §13, SPEC §9 | `factotum/web/manifest.webmanifest`, `index.html`, `tools/make_icons.py` |
| addresses, Back, the phone task page, the short bar, signed out, return and update | SPEC §9 | `web/app.js` (`parseAddress`, `setAddress`, `go`, `applyAddress`, `openTask`, `closeTask`, `taskPageHtml`, `signedOut`, `typingNow`, `onReturn`), `api.py` (`PAGE_TABS`, `STAMPED`, `build_stamp`, `BuildStamp`, `_index_html`) |
| the starter, code defaults, absent means off, `effective` | SPEC §9 "Configuration", SETUP §18 | `factotum/config.py` (`STARTER_CONFIG`, `DEFAULTS`, `PAID_SWITCHES`, `value`, `explain`), `config/factotum.starter.yaml`, `__main__.py` (`_effective`), `web/app.js` (`starterHtml`, `settingsDirty`), `tests/test_stage3.py` (`_code_defaults`) |
| notifications from the app: the key pair, devices, payload, sending, the worker, Settings → Notifications | design §14, SPEC §10 | `factotum/webpush.py` (`encrypt`, `vapid_header`, `send`), `factotum/app_push.py` (`keys`, `subscribe`, `payload`, `send_all`, `send_test`), `notify.py` (`providers`, `ready`), `reminders.py` (`notice`), `api.py` (`/api/push*`, `/sw.js`), `web/sw.js` (`shape`, `handlePush`, `handleClick`, `openApp`), `web/app.js` (`pushView`, `pushOn`, `followPath`, `reviewPushOn`) |
| Review's decision rule: items, options, what a decision stages, from a card's conversation | spoken Review design §4, §5.2; SPEC §5 | `factotum/review_decide.py` (`OPTIONS`, `load_item`, `plan`, `stage`, `from_proposal`, `stored_proposal`, `FROM_CHAT_ARGS`), `review_queue.py` (`today`, `items`, `task_item`), `api.py` (`/api/review/decide`) |
| the queue's suggestion cards, Create on a card as data | spoken Review design §5.1, §5.5 | `factotum/review_cards.py` (`cards`, `card`, `card_changes`, `CardPlan`, `NoCard`), `relations.decorate` / `ship` / `briefs` |
| the tray on the server: rows, `decides`, write, carry, apply; the page's mirror | spoken Review design §5.3, §5.4, §5.6; SPEC §4 "The tray", §9 | `factotum/tray.py` (`clean_entry`, `decides_of`, `read`, `write`, `decided`, `carry`, `changes_for`, `finishes`, `apply`, `Stale`), `db.begin_write`, `api.py` (`/api/tray*`, `_tray_error`), `review_queue.undecided_count`, `web/app.js` (`tray`, `trayDiff`, `syncTray`, `sendTray`, `trayAnswer`, `trayFail`, `trayPoll`, `trayApply`, `trayBoot`, `carryOldTray`, `decideOn`, `cardProv`, `propStaged`, `sgStagedHtml`), `tests/test_tray_page.py` (the mirror run in node) |
| Review's order, the evidence lines, the Back reason | spoken Review design §6.7; SPEC §5 | `factotum/review_queue.py` (`order_key`, `evidence_lines`, `back_flags`, `flags`, `OWNER_SOURCES`, `items`), `lifecycle.review_reasons`, `web/app.js` (`evidenceLinesHtml`) |
| the walk: one ordered list of keys with a cursor, its kinds and hooks, the plan of states, begin and resume, moves, decide, regroup, end, after an Apply, what a driver saw | design `docs/superpowers/specs/2026-11-22-assistant-design.md` §5; SPEC §4 "The walk, and Review's pass as its kind `review`" | `factotum/walk.py` (`Kind`, `Groups`, `KINDS`, `register`, `unregister`, `kind_of`, `UnknownKind`, `NoWalk`, `Ended`, `Plan`, `plan`, `after`, `read`, `live`, `row`, `items`, `drivers`, `begin`, `persist`, `move`, `decide`, `regroup`, `end`, `after_apply`, `seen`, `said_by`, `members`, `arrived`, `started_at`, `MAX_ITEMS`, `WORDS_NEEDED`, `GROUP_WORDS_NEEDED`, `_Write`, `_persist`), `db.SCHEMA` (`walks`, `walk_items`, `idx_walk_live`), `db._migration_3`, `tests/test_walk_engine.py`, `tests/test_walk_migration.py` |
| Review as a pass: begin and resume, the plan of states, moves, the checkpoint, the offered stamp, decide on the pass, after an Apply, the View | spoken Review design §6.1-6.6; SPEC §4 "The walk, and Review's pass as its kind `review`", §5, §9 | `factotum/review_pass.py` (the kind `REVIEW` and its hooks `_state`, `_open`, `_offered`, `_stage`, `_cap`; the facade `begin_or_resume`, `plan`, `move`, `decide`, `_decision`, `regroup`, `end`, `after_apply`, `seen`, `view`, `now`, `options`, `WORDS`), `walk.py` (the mechanics), `db.SCHEMA` (`walks`, `walk_items`), `api.py` (`/api/review/pass*`, `/api/review/decide`), `tray._after_apply` |
| Review in the page: the controller, moves, following, the screens, the phone's bar | spoken Review design §6.11; SPEC §9 "Review on the pass" | `web/app.js` (`rp`, `reviewCurrent`, `reviewOptions`, `reviewRun`, `cardRun`, `takeBack`, `loadPass`, `passMove`, `passAhead`, `passAnswer`, `passReread`, `followPass`, `followCheck`, `movedWhere`, `rvNoteNow`, `navHtml`, `listHtml`, `taskItemHtml`, `cardItemHtml`, `checkpointHtml`, `endHtml`, `finishedHtml`), `app.css` `.rvbar`, `tests/test_review_page.py`, `tests/test_tray_page.py` |
| Review's suggested answer: the rules, risky closes, `rec`, the button and `a` | spoken Review design §6.8; SPEC §5 "A suggested answer" | `factotum/recommend.py` (`recommend`, `held`, `_rule`, `keep_all_words`, `names_for`, `TEXTS`), `review_queue.py` (`risky_close`, `RISKY`, `recommend_all`), `review_pass.py` (`decide` `rec`, `_shown`, `_stage_steps`, `_stage_many`), `web/app.js` (`recHtml`, `recRun`, `recRing`) |
| alike new tasks as one group: what groups, the plan's members, Keep all, take out, one by one | spoken Review design §6.9; SPEC §4 "The walk, and Review's pass as its kind `review`", §5 | `factotum/review_pass.py` (Review's side: `groupable`, `alike`, `_alike_of`, `_title`, `regroup`, `_keep_all_steps`, `_group_rec`, `_group_entry`, `_members`, `_provenance`, `_from_words`, `GROUP_MIN` / `GROUP_MAX`, REVIEW's `groups`), `factotum/walk.py` (the mechanics: `plan` forms and splits the groups, dissolves one left with a task, `Groups`, `regroup`, `members`, `_by_due`, `_mstate`, `_gstate`), `review_queue.order_key` (a group as New), `api.py` (`review_pass_group`, `GroupBody`), `web/app.js` (`groupItemHtml`, `groupRowHtml`, `groupRun`, `passRegroup`), `tests/test_review_groups.py`, `tests/test_review_group_split.py` (how alike tasks split) |
| the spoken card: what is said, the cleaning, days in words, the reading line | spoken Review design §6.10; SPEC §5 "The spoken card" | `factotum/spoken.py` (`entry`, `short`, `flat`, `person`, `sender`, `subject`, `change`, `wants`, `TEMPLATES`, `_fit`, `_quoted`, `_says_others`), `dates.py` (`say_day`, `say_whose`, `say_time`, `ordinal_words`), `review_pass.py` (`_speak`), `web/app.js` (`sayHtml`), `tests/test_spoken.py` |
| Review by voice: the seven review tools, the wire item, a spoken day, the question first, undo, the spoken Apply, `elsewhere` | spoken Review design §7; SPEC §15 "Review through a connector or a skill", SETUP §22 | `factotum/review_mcp.py` (`TOOL_FNS`, `DESC`, `PROPS`, `SAID`, `GUIDE`, `DATA`, `speakable`, `item_out`, `_tx`, `_said_recs`, `_arrived`, `_ask`, `_confirm_ask`, `_confirm_take`, `_beside_with`, `_remind_at`, `elsewhere`, `_read_back`, `apply`), `dates.resolve_spoken`, `review_pass.py` (`entry`, `seen`, `said_by`, `SAID_KEPT`), `mcp_server.py` (`Context.refresh`, `Context.wake`, `woke`, `serve_stdio`), `tests/test_stage3_review_tools.py` |
| the skill voice mode follows | design §7.7, SETUP §22 | `skills/factotum-review/SKILL.md` (its `skill-version`), `skills/factotum-planner/SKILL.md` (the "Review" line), `tests/test_stage3_review_tools.py` (the skill's checks), `tests/test_stage4_agent.py` (the planner's version pin) |
| the page during a spoken review: the line, the chip, a spoken Apply, the Log's words | design §7.6, SPEC §9 "The page during a spoken review" | `web/app.js` (`spokenLineHtml`, `trayClaude`, `followCheck`, `spokenApply`, `afterSpokenApply`, `whoText`, `throughClaude`, `batchWho`, `saidToClaude`, `batchLine`), `review_pass.py` (`now_more`, `last_apply`, `_speaking`), `api.py` (`/api/review/pass/now`) |
| what Claude runs cost and used: the tokens a run keeps, the Usage view | SPEC §13 | `factotum/usage.py` (`FEATURES`, `summary`), `runner.py` (`Usage`, `usage_of`, `RunResult.usage`), `db.py` (`log_run`, `MIGRATIONS`, `VERSIONED`), `api.py` (`/api/usage`), `web/app.js` (`usageHtml`, `usageBody`, `loadUsage`), `tests/test_usage.py`, `tests/test_usage_page.py` |
| the Review count, the number on the app's icon, the shortcuts, `/new` | design §16, SPEC §9, §10 | `factotum/review_queue.py` (`queue`, `card_count`, `count`), `api.py` (`/api/review/count`, `SHORTCUT_PATHS`), `app_push.py` (`payload`, `with_badge`), `web/sw.js` (`badgeOf`, `setBadge`), `web/app.js` (`reviewShown`, `syncBadge`, `parseAddress`, `applyAddress`, `openNew`), `manifest.webmanifest` `shortcuts`, `tools/make_icons.py` (`shortcut`) |
| Review aloud: the speech environment, the worker, the client, `ready`, `speech-check` | design `docs/superpowers/specs/2026-11-20-review-aloud-design.md`, SPEC §9 "Review aloud", SETUP §23 | `factotum/speech/__init__.py` (`Voice`, `ready`, `paths`, `voice_names`, `FILE_DEFAULTS`, `worker_env`, `voice_for`, `SpeechError`, `Refused`), `factotum/speech/worker.py` (`load_kokoro`, `Silent`, `pcm16`), `__main__.py` (`_speech_check`), `tests/test_speech.py`, `tests/test_speech_worker.py` |
| Review aloud: the live session, the clips, the routes | SPEC §4 "aloud_sessions", §9 | `factotum/aloud/session.py` (`ready`, `live`, `start`, `stop`, `touch`, `said`, `end_live`, `NotLive`, `SAID`), `factotum/aloud/clips.py` (`parts`, `Clips`), `api.py` (`/api/aloud*`, `_not_live`, `_worker_failed`), `tests/test_aloud_session.py`, `tests/test_aloud_api.py` |
| Review aloud sentences: the kept-open process, its command line, init check, per-turn cost, deadlines | design `docs/superpowers/specs/2026-11-20-review-aloud-design.md` §7.4, research `kept-open.md`; SPEC §8.8 | `factotum/claude/runner.py` (`kept_command`, `KeptOpen` `turn` / `close` / `kill`, `KeptTurn`, `turn_usage`, `kept_init_ok`, `DISALLOWED_KEPT`, `KEPT_PREFIX`), `tests/fake_claude.py`, `tests/test_runner_kept.py`, `conftest._no_real_claude` |
| Review aloud sentences: the assistant, its prompt, the message, the reply's checks, the server's read-back, the budget, the watchdog | design §7, §6.3; SPEC §8.8 | `factotum/aloud/assistant.py` (`Assistant` `why_not` / `begin` / `reply` / `drop` / `end`, `Reply.wait`, `message`, `clean_sentence`, `claim_tier`, `SAID`, `MAX_SPOKEN`, `BUSY_WAIT_S`, `WATCH_S`, `UNKNOWN_TURN_USD`, `KILLED_TURN_USD`, `counted_usd`, `estimate_usd`, `_tray_now`, `_tray_diff`, `_run` / `_live` / `_process`, `running`), `prompts/assistant.md` (until 2026-11-23 `prompts/aloud.md`), `tests/aloud_fakes.py`, `tests/test_aloud_assistant.py` |
| what Python answers first, the hand-off, Claude's own question, the open turn on the session row | design §7.2; SPEC §5 "A sentence" | `factotum/aloud/turns.py` (`take` `sentences=`, `hand_off`, `HandOff`, `ending`, `MIN_WORDS`), `aloud/match.py` (`BACKCHANNEL`, `backchannel`), `aloud/session.py` (`open_claude`, `claude_turn`, `close_claude`, `assistant_guard`, `ask`, `mark_asked`, `asked_on`, `ASKED_S`, `read_out`), `tests/test_aloud_sentences.py`, `tests/test_aloud_turns.py` |
| the aloud mode of the MCP server, `ASSISTANT_TOOLS`, the front-only tools, `focus_edit` (until 2026-11-23 `review_edit`) | design §7.3; SPEC §15 "The aloud mode" | `factotum/mcp_server.py` (`aloud_context`, `ASSISTANT_TOOLS`, `ALOUD_NAMES`, `OLD_NAMES`, `aloud_words`, `FRONT_BOUND`, `ASSISTANT_SAID`, `ALOUD_DESC`, `ALOUD_LISTED`, `ALOUD_ERRORS`, `serve_stdio`), `factotum/review_mcp.py` (`edit`, `EDIT_FIELDS`, `ASSIST_EDIT_FIELDS`, `EDIT_WORDS`, the read-back), `tests/test_mcp_aloud.py`, `tests/test_review_edit.py` |
| the say route's hand-off and the reply route; sentences in Settings and `GET /api/aloud` | SPEC §9 "Sentences on the page" | `factotum/api.py` (`aloud_say`, `aloud_reply`, `REPLY_WAIT_S`, `app.state.assistant`, the shutdown handler, `sentences` / `sentences_why`), `factotum/config.py` (`SETTINGS_KEYS`, `DEFAULTS`, `ON_WHEN_NEW`, `FREE_MODELS`), `tests/test_aloud_say.py`, `tests/test_aloud_api.py` |
| the page's part of a reply: thinking, the poll, the tap, the card's "Said aloud", the ending | SPEC §9 "Sentences on the page" | `web/app.js` (`aloudPollReply`, `aloudBlip`, `aloudLetGo`, `aloudClaudeEnd`, `aloudClaudeFailed`, `aloudEnd`, `aloudReleased`, `aloudPlaceReload`, `ALOUD_EAR` `pollMs` / `claudeMs`, `ALOUD_REPLY`), `tests/test_aloud_page.py` |
| sessions on the Usage view | SPEC §13 | `factotum/usage.py` (`sessions`, `SESSIONS_SHOWN`), `api.py` (`/api/usage`), `web/app.js` (`usageSessionsHtml`, `usageCost`), `tests/test_usage.py`, `tests/test_usage_page.py` |
| Review aloud on the page: the bar, the hooks, Settings' switch, voice and Play | SPEC §9 "Review aloud" | `web/app.js` (`aloud`, `aloudFront`, `aloudPress`, `aloudBar`, `aloudSaid`, `aloudSpeak`, `aloudSample`, `voiceOptionsHtml`), `index.html` (`#aloud`, `#aloud-audio`), `app.css`, `tests/test_aloud_page.py` (the controller run in node) |
| the origins `said` and `assistant`, the driver `aloud`, the cap that fails closed | SPEC §13, §15 "Origins and drivers" | `mcp_server.py` (`SPOKE`, `BY_HAND`, `HAND_APPLIED`, `direct_used`, `_spoken_applies`, `Context.driver`), `tray.ORIGINS`, `review_pass.DRIVERS`, `review_mcp.SCREEN`, `tests/test_aloud_origins.py` |
| Review aloud listening: the matcher (whole utterances, the fixed words, yes / no, a day, a time) | design `docs/superpowers/specs/2026-11-20-review-aloud-design.md` §6.4, §7; SPEC §5 "Listening" | `factotum/aloud/match.py` (`normalise`, `match`, `Match`, `YES_PLAIN`, `SOFT`, `NO`, `COMMANDS`, `SYNONYMS`, `PHRASES`, `clock`), `spoken.TEMPLATES` (an option's `o_` words), `tests/test_aloud_match.py` |
| Review aloud listening: one turn (guard, question, what a match does, the reply, typed and tapped answers) | design §5.2, §5.3, §7; SPEC §5 "Listening", §15 "The aloud context" | `factotum/aloud/turns.py` (`take` with `showing`, `after_ms`, `tail`, `t0`; `_turn`, `_day`, `_echoed`, `_answer`, `context`, `front_seen`, `_catch_up`, `_typed_read`, `_sure_yes`, `SAID`, `LOW_LOGPROB`, `ECHO_GUARD_MS`, `SAY_LATE_S`, `clock`, `HEARD_CAP`), `aloud/match.py` (`day`, `NO_ASKED`), `review_mcp.py` (`_begin`, `Context.guard`, `CLOCK_SLACK_S`, `apply` for a hand, `ON_SCREEN`), `mcp_server.py` (`Context.confirm_key`, `reads_out`, `HAND_APPLIED`), `tests/test_aloud_turns.py`, `tests/test_aloud_hand.py` |
| Review aloud listening: the session row's turns, presses and question, `aloud_turns` | SPEC §4 "aloud_turns" | `factotum/aloud/session.py` (`open_turn`, `front_of`, `guard`, `pressed`, `question`, `close_turn`, `_drop_token`, `Dropped`, `CONFIRM_KEY`, `QUESTION_S`, `listen_ready`, `LISTEN_OFF`), `db.py` (`MIGRATIONS`, `aloud_turns`), `api.py` (the press hooks in `/api/review/decide`, the pass's move and group routes, `/api/tray/apply`), `tests/test_aloud_session.py` |
| Review aloud listening: the say route, the ear on the server, the ear's worker | design §7.3; SPEC §9 "Listening" | `api.py` (`POST /api/aloud/say`, `say_body`, `SayBodyCap`, `_say_out`, `_overtaken`, `_ear_touch`, `SAY_*`, `app.state.ear`, `GET /api/aloud` `listen`), `factotum/speech/__init__.py` (`Worker`, `Worker.touch`, `Ear`, `Heard`, `ear_for`, `ear_ready`, `ear_dir`, `ear_env`, `cuda_libs`, `resample`, `EAR_REPOS`), `factotum/speech/worker.py` (`load_whisper`, op `hear`, `MAX_PCM`, the `silent` engine's scripted ear), `__main__.py` (`_speech_check`), `tests/test_aloud_say.py`, `tests/test_speech.py`, `tests/test_speech_worker.py` |
| Review aloud listening: the detector's files and how they are refreshed | design §7.1; SETUP §23 "Listening" | `factotum/aloud/detector.py` (`VERSION`, `FILES`, `TARBALLS`, `path`), `tools/vendor_vad.py`, `factotum/web/vendor/vad/<version>/`, `api.py` (`vendor_vad`) |
| Review aloud listening on the page: the microphone, the detector, an utterance, a reply, the pauses | design §7.1, §7.4; SPEC §9 "Listening" | `web/app.js` (`ALOUD_EAR`, `ALOUD_VAD`, `ALOUD_MIC`, `aloudMicAsk`, `aloudMicOpen`, `aloudVadScript`, `aloudListen`, `aloudDeaf`, `aloudFrame`, `aloudEndNow`, `aloudPcm16`, `aloudUtterance`, `aloudSend`, `aloudAnswer`, `aloudPassOf`, `aloudReply`, `aloudTurnFailed`, `aloudMicClose`, `aloudMicWatch`, `aloudMicGone`, `aloudCtxWake`, `aloudLetGo`, `aloud.sayReq`, `aloud.hold`, `aloud.endAt` / `tail` / `uttAt`, `followCheck(typing)`), `tests/test_aloud_page.py` |
| Review aloud: Yes / No, the typed box, the Settings switch | SPEC §9 "Listening" | `web/app.js` (`aloudAnswerTap`, `aloudTypedOpen`, `aloudTyping`, `draft.aloudType`, `ALOUD_TYPED`, `ALOUD_REACH`, `aloudListenWhy`, Settings' `review.aloud.listen`), `index.html` (`#aloud-row`, the typed row), `config.py` (`SETTINGS_KEYS`, `DEFAULTS`), `tests/test_aloud_page.py` |
| Review aloud stage 5: `aloud-report`, the nightly pruning, the values in use | design `docs/superpowers/specs/2026-11-20-review-aloud-design.md`, plan `docs/superpowers/plans/2026-11-21-review-aloud-part-5.md`; SPEC §13, SETUP §23 "On the phone" | `factotum/aloud/report.py` (`report`, `text`, `prune`, `keep_days`, `KEEP_MIN`), `__main__.py` (`aloud-report`), `scheduler.py` (`_expire`), `tests/test_aloud_report.py` |
| Review aloud tuning: the file-only keys, defaults and bounds, what reaches the page | SPEC §5 "Listening, the tuning keys" | `factotum/aloud/tune.py` (`SERVER`, `PAGE`, `server`, `page`, `in_use`), `turns.take`, `api.py` (`aloud_state` `tune`), `web/app.js` (`ALOUD_EAR`, `ALOUD_EAR0`, `ALOUD_TUNED`, `aloudTune`), the three YAML files, `tests/test_aloud_tune.py` |
| Review aloud's warm start and the keeper | SPEC §8.8, §9 "On the phone" | `factotum/aloud/assistant.py` (`Assistant.warm`, `WARM_WAIT_S`, `_warming`), `session.set_nonce_for` (`expect=`), `factotum/aloud/keep.py` (`Keeper`, `keep_warm_s`, `TICK_S`, `KEEP_WARM_S`), `api.py` (`POST /api/aloud/start`, the shutdown handler) |
| the speech worker's `format`, `speed` and `watch_parent`; clip formats | SPEC §9 "On the phone" | `factotum/speech/worker.py` (`encode_mp3`, op `speak` `format` / `speed`, `watch_parent(ppid, poll_s, getppid=, exit_=, stop=)`: the last three for a test only, `PARENT_POLL_S`), `speech.clip_format`, `aloud/clips.py` (`clip_id`, `CLIP_TYPES`, `Clips.fmt_of`, `Clips.mp3_error`, `MP3_FELL_BACK`), `api.py` (`aloud_audio`), `__main__.py` (`_speech_check`'s `clip:` line), `tests/test_speech_worker.py` |
| the one-word loose path in the matcher | SPEC §5 "Listening, one small word in front" | `factotum/aloud/match.py` (`EAR_LEAD`, `Match.loose`, `_loose_ok`, `_match`), `aloud/turns.py` (`_turn`'s ask-first), `docs/superpowers/research/2026-11-20-review-aloud/one-word.md`, `tests/test_aloud_match.py` |
| Review aloud on the phone: the device switches, the media keys, the permission line and the refused line, the field link | SPEC §9 "On the phone", SETUP §23 "On the phone" | `web/app.js` (`ALOUD_DEVICE`, `aloudDevice`, `aloudDeviceSet`, `aloudDeviceHtml`, `aloudStreamNow`, `aloudMicLetGo`, `aloudMediaKeys`, `aloudMediaAction`, `aloudSessionType`, `ALOUD_PERM`, `aloudPermission`, `aloudListenOn`, `aloudDeniedText`, `aloudDeniedHtml`, `aloudFieldHtml`, `aloud.earWait`, `aloud.frameT`), `app.css` (the phone's aloud block), `factotum/web/aloud-field.html`, `tests/test_aloud_page.py`, `tests/test_aloud_field.py` |
| the watchdog for a clip that stops without ending | SPEC §9 "On the phone" | `web/app.js` (`aloudWatch`, `aloudStallArm`, `aloudUnwatch`, `aloudStalled`, `ALOUD_EAR.stallMs`, `ALOUD_MIC.stalled`, `aloud.letGoing`), `tests/test_aloud_page.py` (`audioEvents`, `clipEnd`, `advance`) |
| the definitions: the owner's day, a due's day, due classes, Later, offered, sizes, reasons, orders, S2 | SPEC §5 "The definitions"; design `docs/superpowers/specs/2026-11-22-assistant-design.md` §5.8 | `factotum/definitions.py` (`today`, `owner_zone`, `due_day`, `due_at`, `due_local`, `due_sort`, `days_to`, `due_class`, `is_later`, `offered`, `ready_now`, `effort_minutes`, `sizes_for`, `fits`, `reason`, `heard_as`, `orders`, `top_rank`, `top_places`, `ORDERS`, `URGENT_ORDER`, `GROUPS`, `RECENT_CAP`, `group_order`), `lifecycle.set_for_later` (Review's Later), `review_queue.today`, `tests/test_definitions.py`, `tests/test_top_rank.py`, `tests/test_review_later.py`, `tests/test_due_day.py`, `tests/test_owners_day.py` |
| a span of days as said ("this week", "next week", "by friday") | SPEC §5 "The definitions" | `dates.py` (`resolve_window`, `Window`, `WINDOW_KEYS`), `views._back_window` (`added`, `freed`) |
| the named views: words to parameters, one view now, a stored list read again, the tray laid over (for the screen, and for speech: Ruling 27) | SPEC §5 "Named views", "What the voice lays over" | `factotum/views.py` (`overlay`, `as_applied` (`speech=`), `SPEECH_ORIGINS`, `SPEECH_TEXT`, `_for_speech`, `resolve`, `run`, `still`, `VIEWS`, `NAMES`, `PROBLEMS`, `VIEW_CAP`, `_select`, `_pick`, `_minutes`), `tests/test_views.py`, `tests/test_assist_speech_overlay.py` |
| what a view says: a task line, a pick, a list, the left-out clauses, the cap | SPEC §5 "What a view says"; design §5.9 | `factotum/spoken.py` (`task_line`, `why_words`, `view_words`, `left_out_words`, `problem_words`, `window_words`, `_join`, `_pauses`, `MAX_LIST_SAY`, `LIST_NAMES`, the `v_…` keys of `TEMPLATES`), `tests/test_spoken_views.py` |
| Today's and Timeline's groups on the server, the two routes | SPEC §9 "Today and Timeline are the server's lists" | `views.screen_lists` (`_grouped`, `_as_stored`, `_today_groups`, `_arrange_today`, `_nest`, `_member`), `views.overlay` (`LAID_OVER`, `_laid`), `api.py` (`GET /api/lists`, the `lists` of `GET /api/tasks`, `_lists_or_none`), `tests/test_screen_lists.py`, `tests/test_lists_robust.py` |
| the page's lists: drawing, asking, dropping, the round trip | SPEC §9 "Today and Timeline are the server's lists" | `web/app.js` (`listsGroups`, `listsOk`, `listsAsk`, `listsTake`, `listsFresh`, `listsFailed`, `listsNewDay`, `loadTasks`, `takeData`, `openNow`, `LISTS_NONE`, `LISTS_RETRY_MS`, `trayAnswer`'s `lists: false`, `todayGroups`, `timelineGroups`), `tests/test_screen_page.py` |
| the parity tests and the frozen copy of the old page | design §9.1 "Proven by" | `tests/js/screen_db5dfbc.js` (never edited), `tests/screen_helpers.py` (`cut`, `frozen_body`, `FROZEN_NAMES`, `build_world`, `run_old`), `tests/test_screen_parity.py`, `tests/test_as_applied_parity.py` (`test_the_frozen_copy_is_db5dfbc`) |
| the brief's Later line, the summary's urgent rows on the definitions | SPEC §7, §8.4 | `brief.py` (`build`, `later_line`, `LATER_LINE`, `LATER_LINE_ALONE`), `summary.py` (`focus`), `tests/test_brief_summary.py` |
| `tasks_query`: every open match scored before the cut, `why`, `left_out`, `offered`, `window`, `fits_minutes`, `total` | SPEC §15 "`tasks_query` on the definitions" | `factotum/mcp_server.py` (`tasks_query`, `CLOSED_READ`, `WINDOW_ERROR`, `OPEN_ONLY`, `ROW_CAP`, `TOOL_BUDGET`), `skills/factotum-planner/SKILL.md`, `tests/test_tasks_query_views.py` |
| `python -m factotum view NAME …`, `view sizes` | SPEC §6 "`view`", SETUP §24 | `__main__.py` (`_view`, `_view_sizes`, `_open_reading`, `_not_migrated`), `tests/test_view_cli.py` |
| the parity harness for the walk: the frozen pass, the golden recording, the differential, the hand-run comparison of two builds | plan `docs/superpowers/plans/2026-11-23-assistant-stage-1.md`; SETUP §18 "This release: the walk" | `tests/frozen/` (`review_pass_00c6c5a.py`, `review_pass_tables_00c6c5a.sql`, `raw_reads_00c6c5a.py`), `tests/review_parity.py` (`as_old`, `tripwired`, `golden_script`, `record_golden`, `diff_run`, `LoseRace`, `norm`), `tests/golden/review_walk.json`, `tests/test_review_walk_parity.py`, `tools/walk_parity.py`, `tests/test_walk_parity_tool.py` |
| a session's walks: the kinds `list` and `one`, their states, `reviews=False`, the own-doing record and `changed`, the ends of a session's walks | SPEC §4 "A session's walks"; design `docs/superpowers/specs/2026-11-22-assistant-design.md` §5.2 | `factotum/session_walks.py` (`LIST`, `ONE`, `KINDS`, `OFFERS`, `ENDS`, `WORDS`, `source`), `factotum/kinds.py` (`NAMES`, `loaded`), `walk.py` (`Kind.moves` / `undecide` / `first_in_front` / `own`, `note_own`, `_own_staged`, `_own_applied`, `_session_own`, `_changed`, `snapshot`, `front`, `front_seen`, `mark_read`, `end_session`, `of_session`, `_tell_ended`), `walks.own_json`, `views.changed_since`, `review_decide.plan` / `stage` (`reviews=`, `REVIEWS_ONLY`), `batches._next_top_rank`, `tests/test_session_walks.py`, `tests/test_walk_engine.py` |
| the focus, its token and the guard; heard; the pending list; `to_review`; the ends of a session's walks; what the model was handed | SPEC §5 "Assist mode"; design §5.3, §5.4 | `factotum/aloud/focus.py` (`token`, `current`, `task_id`, `read_out`, `open_one`, `begin_list`, `goto`, `heard`, `to_review`, `end_walks`, `after_apply`, `seen`, `read`, `seen_of`, `HOWS`, `SEEN_CAP`, `READ_KINDS`), `aloud/session.py` (`guard` `token=` / `need_heard=`, `assistant_guard`, `open_claude(focus=)`, `close_claude`, `_end`, `_end_walks`, `end_live`'s sweep, `start(mode=, page_token_hash=)`, `MODES`, `PUBLIC`, `public`, `read_record`, `CLAUDE_COLS`), `tray._after_apply_sessions`, `tests/test_assist_focus.py`, `tests/test_aloud_public.py` |
| the fast path: the state an utterance is matched in, the stage-2 rows, what asks first | SPEC §5 "Assist mode"; design §5.5, §6.3 | `factotum/aloud/state.py` (`MatchState`, `state_of`, `projects_of`, `QUESTION_KINDS`), `aloud/match.py` (`match_in`, `Ask`, `Ask.said`, `ASSIST_LEAD`, `ASSIST_KINDS`, `YES_NO_QUESTIONS`, `CHOICE_ANSWERS`, `SESSION_ASKS`, `MODE_ASKS`, `REFERENCES`, `CHANGES`, `VIEW_ASKS`, `MAX_ASK_MINUTES`, `project_key`, `_said_after`), `factotum/aloud/confirm.py` (`needs_ask`, `CLOSES`, `OTHERS`, `CHANGES`, `ASKED_HOWS`), `tests/test_assist_match.py`, `tests/test_catalogue.py` |
| one turn in either mode, the Assist-mode turn: views, places, changes, keep, undo, the ladder, the spoken Apply, back to review | SPEC §5 "Assist mode"; design §5.7-§5.9 | `factotum/aloud/core.py` (`turn`, `TurnOut`, `_left_over`, `_other_modes_front`, `_record_review`, `_review_sentence`, `_assist_sentence`), `factotum/aloud/assist.py` (`take`, `review_row`, `hand_off`, `context` (`apply_as`, `APPLY_AS`), `SAID`, `EXAMPLES`, `can_say`, `LATER_ASKS`, `ADD_LEADS`, `ask_choice`, `choice`, `_missed`, `_undo`, `_stage`, `_change`, `_compound`, `_view`, `_page`, `_ref`, `LADDER`, `is_token`), `review_mcp.apply` (`_apply_as`), `views.say_task` / `say_page`, `tests/test_assist_turn.py`, `tests/test_assist_words.py` |
| the session thread: what a turn records, the strip, `not_said` | SPEC §4 (`chat_messages`), §5 "Assist mode"; design §5.7 | `factotum/aloud/convo.py` (`thread_of`, `record`, `strip`, `ORIGIN`, `VIA`, `NOT_SAID_MAX`), `chat.py` (`SESSION_ORIGIN`, `threads(sessions=)`, `rejected_of`), `api.py` (`/api/chat/turn` and `DELETE /api/chat/threads/{id}` refusing a session thread), `tests/test_assist_turn.py`, `tests/test_assist_api.py` |
| the model's Assist tools and the recording wrapper: `assistant_view`, `assistant_focus`, the six focus tools in Assist mode, seen and read | SPEC §15 "The aloud mode's 31 tools"; design §5.6, W4, W10, W11 | `factotum/mcp_server.py` (`assistant_view`, `assistant_focus`, `ASSIST_VIEWS`, `VIEW_WORDS`, `REF_RE`, `_ID_IN_WORDS`, `_assist_focus_tool`, `_assist_row`, `_assist_decide`, `_assist_undo`, `_assist_move`, `_focus_of`, `ALOUD_RECORDS`, `Record`, `_record`, `_held`, `_landed`, `_aloud_call`, `OWN_SOURCES`, `RESULT_CAP`), `review_mcp.py` (`_focus_entry`, `_status_assist`, `_who`, `_beside`), `focus.seen` / `read` / `seen_of`, `session.read_record`, `tests/test_mcp_assist.py`, `tests/test_mcp_aloud.py` |
| the assistant's one prompt, the message's keys and its three `mode` values, what the server says after a view or a focus, `names_task`, `owners_span`, the twins | SPEC §8.8 "In Assist mode"; design §5.6, §14.2 | `prompts/assistant.md`, `factotum/aloud/assistant.py` (`PROMPT`, `message`, `_assist_message`, `_list_out`, `_focus_out`, `_walk_out`, `message_ids`, `mode_of`, `names_task`, `common_words`, `CALENDAR_WORDS`, `owners_span`, `owners_words`, `_q_of`, `_with_q`, `_model_sentence`, `_viewed`, `_release`, `_quiet`, `SAID` (`no_claude_assist`, `spent_assist`, `more_assist`), `TURN_WORST_USD`), `tests/test_assist_assistant.py` |
| presses, the page token, the `/api/assistant/*` routes and the aloud routes' new fields, `assistant.enabled` | SPEC §9 "Presses, and the routes of Assist mode" | `factotum/api.py` (`PRESS_ROUTES`, `NOT_PRESS`, `_press_first`, `_pressed`, `_drop_claude`, `_holds`, `_token_hash`, `_said_under`, `_note_said`, `_forget_said`, `SAID_TOKENS_KEPT`, `_focus_clips`, `_focus_public`, `_revs`, `_walk_head`, `_walk_rows`, `/api/assistant/focus` / `heard` / `review` / `now` / `strip` / `walk`, `AssistFocusBody`, `AssistHeardBody`, `ASSIST_OFF`, `REVIEW_ONLY`, `NOT_HOLDER`), `config.py` (`assistant.enabled` in `SETTINGS_KEYS`, `DEFAULTS`, `ON_WHEN_NEW`), `tests/test_press_routes.py`, `tests/test_assist_api.py` |
| `python -m factotum assistant …` | SPEC §6 "`assistant`", SETUP §23 "The assistant from a terminal" | `__main__.py` (`_assistant_cmd`, `_capped_assistant`, `_CeilingReached`, `_Terminated`, `_on_terminate`, `ASSISTANT_CEILING_MAX`, `ASSISTANT_REPLY_WAIT_S`, `_ASSISTANT_KW`), `tests/test_assist_cli.py` |
| the two recordings of Review aloud and their harnesses: what Review aloud says, and the golden file re-recorded once | plan `docs/superpowers/plans/2026-11-23-assistant-stage-2a.md` Tasks 1 and 4 | `tests/review_said.py` (`said_script`, `record_said`, `same_said`, `said_at_base`, `SAID_BASE`, `TOOL`, `MESSAGE_NEW`, `REQUIRED`), `tests/golden/review_said.json`, `tests/test_review_said.py`; `tests/review_parity.py` (`GOLDEN_TREE`, `at_head`, `record_golden`), `tests/golden/review_walk.json`, `tests/golden_diff.py` (`diff`, `outside`, `lines_of`), `tests/test_golden_rerecording.py` |
| Assist mode on the page: the bar's two modes, Talk, the focus line, heard, the presses off Review, the keys, following, the remote bar | SPEC §9 "Assist mode on the page"; plan `docs/superpowers/plans/2026-11-23-assistant-stage-2b.md` Task 6 | `web/app.js` (`aloudMode`, `aloudAssistOk`, `aloudElsewhere`, `aloudWhere`, `aloudOnReview`, `aloudSurface`, `aloudModeFrom`, `aloudBackTo`, `aloudOpenedAssist`, `aloudTalk`, `aloudTalkHtml`, `aloudTalkDraw`, `aloudFocusHtml`, `aloudGoFocus`, `aloudRemoteHtml`, `aloudTakeOver`, `aloudClose`, `aloudTagOf`, `aloudTagSig`, `aloudTagBegan`, `aloudTagEnded`, `aloudTagCut`, `aloudTagsDrop`, `aloudHeard`, `aloudCountsSure`, `aloudCountsElsewhere`, `aloudFocusOpen`, `aloudFocusPost`, `taskOpened`, `aloudToReview`, `aloudFollowWant`, `aloudFollowEnsure`, `aloudFollow`, `aloudNow`, `aloudMarkFocus`, `aloudKeyElsewhere`, `ALOUD_ASSIST`, `ALOUD_FOLLOW`, `ALOUD_OFF_KEYS`, `ALOUD_TALK_TABS`, `ALOUD_NOT_COUNTED`, `aloud.pageToken` / `mode` / `again`), `index.html` (`#aloud-talk`), `tests/test_assist_page.py` |
| the stack: the numbered list, the Conversation, a row's tap, the third column | SPEC §9 "Assist mode on the page" | `web/app.js` (`aloudStack`, `aloudShownList`, `aloudStackDraw`, `aloudStackClick`, `aloudRowSettling`, `aloudRowTap`, `aloudUnplayed`, `aloudStackRevs`, `aloudWalkGet`, `aloudStripGet`, `ALOUD_ROW`, `ALOUD_FACT`, `ALOUD_STRIP`; the pure helpers outside the controller `stackListHtml`, `stackRowHtml`, `stackFact`, `stackStripHead`, `stackStripHtml`, `stackExchangeHtml`), `index.html` (`#assist`), `app.css` (`.assist`, `body.assist-on`, `.row.infocus`), `api.py` (`/api/assistant/walk`, `/strip`), `tests/test_assist_page.py` |
| the phone's Assist bar: under a task page, Talk in its top row, 44 px targets, the rail and the stack giving way | SPEC §9 "Assist mode on the page" | `app.css` (the phone block: `body.page-on.aloud-aok`, `.afocus`, `.arow`, `.afold`, `.alist`, `.aloud-talk`), `web/app.js` (`aloudBar`'s `aloud-aok`, `aloudTalkHtml(page)`, `taskPageHtml`'s `#aloud-talk-page` slot), `tests/test_assist_page.py` |
| Chat's spoken sessions, the assistant's switch, the Talk field checklist | SPEC §4, §9; SETUP §23 "Assist mode on the phone" | `chat.py` (`session_threads`, `SESSION_THREADS_SHOWN`), `api.py` (`GET /api/chat/threads` `{threads, sessions}`, a thread's `origin`), `web/app.js` (`sessionsHtml`, `sessionMessageHtml`, `aloudAssistFieldHtml`, `aloudSettingsDrawn`, `renderSettings`, `saveSettings`), `factotum/web/assist-field.html`, `tests/test_assist_settings_chat.py`, `tests/test_assist_field.py` |
| the server's part of stage 2B: `mode` and the reply's extras, the eager drop, a reminder's press | SPEC §9 "Presses, and the routes of Assist mode" | `api.py` (`_with`, `aloud_reply`, `_eager_drop`, `NOT_A_MOVE`, `_focus_token`, `_reminder_press_due`), `session._live_one`, `spoken.TEMPLATES["v_w_needed_past"]`, `tests/test_assist_page_api.py`, `tests/test_press_routes.py` |
| pruning a session's records | SPEC §4 "Pruning a session's records" | `factotum/aloud/report.py` (`prune_assistant`, `ASSISTANT_PRUNED`, `SESSION_WALKS`, `keep_days`), `walk.prune_ended`, `scheduler.py` (`_expire`, `_prune_assistant`), `tests/test_assist_prune.py` |
| the frozen aloud controller and Review's page parity | SPEC §9 "Assist mode on the page" (its last item) | `tests/js/aloud_8fb301c.js`, `tests/js/aloud_outside_8fb301c.js` (never edited), `tests/aloud_frozen.py` (`cut_controller`, `cut_outside`, `OUTSIDE`, `OUTSIDE_SINCE`, `glue_statements`, `glue_problems`, `NEW_FIELDS`, `REST`, `LISTENERS_SINCE`, `run_batch`, `trace`, `diff_traces`), `tests/test_aloud_page_parity.py` (`SCRIPTS`, `SHAPES`, `TOKEN_OFF_REVIEW_CHANGES`, `GLUE_CHANGES`, `GLUE_EDITS`, `DRIFTS`, `EQUIVALENT`, `TOKEN_USERS`, `TAB_READERS`, `DRAWN_READERS`, `COMPUTED_ALOUD_OK`) |
| the keepers a test begins, stopped | plan 2B Task 1 | `tests/conftest.py` (`_stop_keepers`, `KEEPERS`), `tests/test_keepers.py` |
| stepping a session's list: the per-row hook, `walk.step`, the moves while stepping, the checkpoint, `quick` | SPEC §5 "Stepping through a list", "`quick`"; design `docs/superpowers/specs/2026-11-22-assistant-design.md` §9.4 | `factotum/walk.py` (`Kind.steps_when`, `step`, `decide`'s advance rule), `factotum/session_walks.py` (`LIST`'s `moves` / `steps_when` / `cap`, `STEP_MOVES`, `_stepping`), `views.py` (`VIEWS["quick"]`, `run`'s `within_ids`, `no_list`), `spoken.TEMPLATES` (`v_h_quick`, `v_none_quick`, `v_no_list_quick`), `__main__._view` (`view quick`), `tests/test_walk_step.py`, `tests/test_views.py` |
| stepping by voice and by the model: the Walk rows, "step through them", moves from the list's own cursor, what is said | SPEC §5 "Stepping through a list", §8.8 "Stage 3's two changes" | `aloud/match.py` (`WALKS`, `_walk_ask`, the `step` references), `aloud/state.py` (`MatchState.stepping`), `aloud/focus.py` (`STEP_MOVES`, `stepping_list`, `step_list`, `walk_move`, `_where`), `aloud/assist.py` (`_walk`, `_step`, `_where_words`, `_end_words`, `_T.write(idle_ok=)`, SAID `step_start` … `at_first`), `mcp_server.py` (`assistant_view` `step`, `_working_open_ids`, `_assist_step`, `_step_answer`), `aloud/assistant.py` (`_step_start`, `_after_step`, `_step_words`, `_Turn.step_said`), `tests/test_assist_step.py` |
| the holding place: a card's allowlist, accept, discard, undo, expiry and prune | SPEC §4 "The holding place" | `factotum/cards.py` (`KINDS`, `BODY_KEYS`, `allowed`, `make`, `get`, `waiting`, `accept`, `discard`, `undo_decision`, `mark_said`, `mark_heard`, `last_named`, `keep_days`, `prune`, `WORDS`, `NoCard`, `Stale`), `db.SCHEMA` (`cards`, `idx_cards_state`), `scheduler._prune_cards`, the three YAML files (`assistant.cards.keep_days`), `tests/test_holding_cards.py` |
| adding by voice: the capture reader, the dictated run, the add and its second write, the model's `add_task`, cards by voice, "what's waiting", undo by kind | SPEC §5 "Adding by voice, and cards", "Undo, by kind"; §8.8 | `factotum/aloud/capture.py` (`LEADS`, `NAME_MAX`, `parse`, `dictated`, `fields_of`), `by_hand.add` (`reminders=`, `cause=`, `_ADD_LOCK` an `RLock`), `aloud/match.py` (`CAPTURES`, `CARDS`, `SESSION_ASKS["waiting"]`), `aloud/state.py` (`MatchState.card`), `aloud/assist.py` (`_capture`, `after_add`, `_card`, `_waiting`, `_undo`, `_undo_act`, `_act`, `changed_since`, `card_changed`, `added_words`, `card_words`, `said_card`, `model_add`, `_model_write`, `ADD_ARGS`, `NO_CARD`, `LATER_ASKS`), `mcp_server.py` (`add_task`, its `Record`, `ASSISTANT_SAID` `made` … `one_add`), `aloud/assistant.py` (`_after_add`, `_card_out`), `session.pressed` (clears `card_said_json`), `prompts/assistant.md` (the two stage-3 lines), `tests/test_capture.py`, `tests/test_by_hand_voice.py`, `tests/test_assist_add.py` |
| the card routes, the card tag, `/c/<id>`, `revs.cards` | SPEC §9 "The routes of Assist mode" | `api.py` (`/api/cards`, `/api/cards/next`, `/api/cards/{id}/accept` / `discard` / `undo` / `heard`, `CardBody`, `CardRevBody`, `CardHeardBody`, `_note_card`, `_tag_reply`, `_tag_focus`, `_cards_rev`, `assistant_now`'s `card`, `/c/{card_id:int}`), `tests/test_cards_api.py` |
| the walk routes | SPEC §9 "The routes of Assist mode" | `api.py` (`/api/assistant/walk/{walk_id}/move`, `/decide`, `AssistMoveBody`, `AssistDecideBody`, `GET /api/assistant/walk`'s `stepping` / `state` / `counts`), `tests/test_assist_step.py` |
| the page's step line, the earbuds while stepping, the Waiting block, Today's cards, a card's page, a card heard | SPEC §9 "Stepping and cards on the page" | `web/app.js` (`ALOUD_STEP`, `ALOUD_CARD`, `aloudStepTo`, `aloudStepHtml`, `aloudStepClick`, `aloudStepMove`, `aloudMediaAction`, `aloudCardsGet`, `aloudCardsTake`, `aloudCardsFor`, `aloudWaitingHtml`, `aloudCardTap`, `aloudCardAct`, `aloudCardUndo`, `aloudTagOf`'s `card`, `aloudHeard`; the pure `cardsListHtml`, `cardHtml`, `cardsTodayHtml`, `cardPageHtml`, `cardDraftOf`; the glue `cardsSection`, `wireCards`, `cardsReload`; `openCard`, `ui.card`, `draft.cardEd`, `parseAddress`'s `/c/<id>`), `app.css` (`.astep`, `.acards`, `.acard`, `.acbtns`, `.cardsgroup`, `.cardpage`), `tests/aloud_frozen.py` (`NEW_FIELDS`, `OUTSIDE_SINCE`), `tests/test_aloud_page_parity.py` (`TOKEN_USERS`, `DRIFTS`), `tests/test_assist_cards_page.py` |
| the reader run: its command line, environment, hook, start check, watchdog, folder, result | SPEC §8.9; design §5.11, §6.1 B3, B5 | `factotum/claude/reader.py` (`TOOLS`, `MAX_TURNS`, `ENV_KEYS`, `POPEN`, `tools_for`, `command`, `env`, `hook_settings`, `hook_lines`, `run`, `ReaderResult` (`stream_hosts`, `hook_hosts`, `fetched_hosts`), `stream_hosts`, `MAX_EVENTS`, `LINE_MAX`, `WORK`), `factotum/urlcheck.py` (`public_url`, `hook_main`, `RESOLVE`, `RESOLVE_TIMEOUT_S`), `outside.reader_check` (`_ReaderCheck`), `prompts/lookup.md`, `outside.prompt` / `FETCH_LINE`, `tests/fake_reader.py`, `tests/test_reader.py`, `conftest._no_real_reader` / `_no_real_resolve` |
| the gate: what may leave and on whose say, own words, the lookup question, his yes, the switches read now, the worker and its bounds | SPEC §4 "Findings in the holding place, lookups and what left the machine", §5 "Web lookups"; design §5.11, §6.1 B4, §6.4 | `factotum/outside.py` (`check_question`, `qnorm`, `own_words`, `OWN_MARKS`, `switches`, `_off`, `request`, `confirm`, `decline`, `edit_token`, `lapse`, `lost_at_start`, `public`, `newest`, `error_of`, `Stale`, `Lookups` (`wake`, `cancel`, `stop`, `running`, `bounds`, `_take`, `_run`), `MAX_RUNNING`, `ASK_S`, `REUSE_S`, `LOOKUP_MIN_USD`, `HOURLY_CAP`, `DAILY_USD`, `STATES`, `ERRORS`, `REFUSALS`, `FAILED_SAID`, `SAID`), `aloud/assist.py` (`_answer`'s lookup branch, `_lookup_of`), `aloud/state.py` (`QUESTION_KINDS` `lookup`), `match.ASSIST_YES_NO`, `session._end` (lapses an asking lookup), `tests/test_lookups.py`, `tests/lookup_helpers.py` (`callers`) |
| what comes back: the findings, what the voice says of them, the finding card, a note from a finding | SPEC §4 "Findings in the holding place, lookups and what left the machine", §5 "Findings, said and kept" | `outside.py` (`clean_findings`, `sources_of`, `counts`, `_claim`, `HOST_RE`, `IMPERATIVE_RE`, `COMMAND_RE`, `MAX_FINDINGS`, `SAID_FINDINGS`, `CLAIM_WORDS`, `finding_sentences`, `say_host`, `note_text`, `finding`, `say_card`, `card_for_model`, `MODEL_FIELDS`, `note_key`, `note_words`, `stage_note`, `note_yes`, `NOTE_TARGETS`, `NOTE_ORIGINS`), `cards.py` (`KINDS`, `FINDING_KEYS`, `FINDING_FIELDS`, `finding_body`, `next_finding`, `said_finding`, `last_finding`, `heard`), `match.FINDING_ROWS`, `Ask.target`, `state.MatchState.finding`, `aloud/assist.py` (`_note`, `_note_answer`, `_note_act`, `_note_of`, `_finding_just`, `_card`, `_waiting`, `can_do_more`, SAID `can_do_web` / `can_do_read`), `tests/test_outside_pure.py`, `tests/test_findings.py`, `tests/test_finding_note.py` |
| the model's gate tools and his sources' tools, the allowlist decided at the process's start | SPEC §8.8 "Stage 4's changes to the model", §15 "The aloud mode's 31 tools" | `mcp_server.py` (`lookup_request`, `finding_note`, `_NOTE_DESC`, `OUTSIDE_TOOLS`, `ASSIST_ONLY`, `aloud_names`, `_offered`, `SRC_NAME_RE`, `_src_tools`, `_src_dispatch`, `_src_call`, `ALOUD_RECORDS`' three new records, `ASSISTANT_SAID` `lookup_sent` … `source_failed`), `aloud/assistant.py` (`_start`'s `--allowedTools`, `_after_lookup`, `_after_note`, `OTHERS_TOOLS`, `others_tool`, `_card_out`, `on_lookup`), `aloud/focus.py` (`READ_KINDS` `source`, `finding`), `aloud/convo.py` (`strip`'s `reading`), `prompts/assistant.md` (the four stage-4 lines and line 8), `tests/test_lookup_tool.py`, `tests/test_sources_session.py` |
| his own sources: declared in the file, ticked in Settings, listed by `source-check`, called; the HTTP client | SPEC §6 "`source-check`"; SETUP §25 | `factotum/sources.py` (`WORDS`, `declared`, `declared_problem`, `allowed_problem`, `on`, `listing`, `assistant_names`, `call`, `check`, `_writes`, `SESSION_CALLS`, `CAP_MIN` / `CAP_MAX`, `DEFAULT_CAP`, `ARGS_MAX_BYTES`, `SCRUBBED`, `ID_RE`, `NAME_RE`), `factotum/mcp_http.py` (`url_problem`, `Client`, `SourceError`, `WHYS`, `MAX_REPLY_BYTES`, `TRANSPORT`, `LOOPBACK`), `__main__._source_check`, `tests/fake_mcp_server.py`, `tests/test_sources.py`, `tests/test_mcp_http.py`, `tests/test_source_check.py`, `conftest._no_real_source` |
| what left the machine: the `egress` rows, the nightly prune | SPEC §4 "Findings in the holding place, lookups and what left the machine" | `factotum/egress.py` (`KINDS`, `CONFIRMED`, `write`, `done`, `rows`, `calls_this_session`, `prune`, `prune_lookups`, `KEEP_DAYS`, `ROWS_MAX`, `LIVE_LOOKUPS`), `db.SCHEMA` (`lookups`, `egress`), `scheduler._prune_outside`, `tests/test_outside_schema.py` |
| the routes of stage 4 | SPEC §9 "The routes of stage 4" | `api.py` (`GET /api/lookups/{id}` (`LOOKUP_WAIT_S`), `/edit`, `/confirm`, `/cancel`, `POST /api/cards/{id}/note` (`CardNoteBody`), `GET /api/cards/next`, `POST /api/cards/{id}/heard`'s `cut`, `_card_clips`, `_tag_reply`, `_card_said_here`, `GET /api/settings`' `assistant_sources`, `PUT /api/settings` → `sources.allowed_problem`, `GET /api/egress`, `app.state.lookups`, `outside.lost_at_start` at the start, the shutdown's `stop`, `PRESS_ROUTES` / `NOT_PRESS` entries), `tests/test_lookup_routes.py`, `tests/test_finding_tag_routes.py`, `tests/test_press_routes.py` |
| the page's lookups and findings: the gap, a finding heard or cut, the lookup card, the opened task's findings, Settings → sources, Log → What left, Usage's web line | SPEC §9 "Web lookups and findings on the page" | `web/app.js` (`aloud.lookups` / `lookupReq` / `gapT` / `findingSaying`, `LOOKUP_WORD`, `LOOKUP_SAY`, `aloudGap`, `aloudFindingDue`, `aloudGapSoon`, `aloudFindingNow`, `aloudFindingOf`, `aloudFindingCut`, `aloudLookupSeen`, `aloudLookupPoll`, `aloudLookupsShown`, `aloudOutsideHtml`, `aloudLookupTap`, `aloudLookupEdit`, `aloudLookupSend`, `aloudLookupStop`, `aloudFindingNote`, `aloudStackInput`, `aloudLookupBoxes`, `aloudHeard(tag, cut)`; the pure `findingCardHtml`, `lookupCardHtml`, `whatLeftHtml`, `sourcesSettingsHtml`; the glue `taskFindingsHtml`, `taskFindingsGet`, `taskFindings`, `sourcesAllowedFrom`, `sourcesSave`, `srcProblem`, `loadEgress`, `whatLeftBody`, `[data-dfind]`, `draft.lookupEd`, `isDraftBox`'s `lookup-q-<id>`), `app.css`, `config.MINIMA["claude.budgets_usd.lookup"]`, `FREE_MODELS`, `tests/aloud_frozen.py` (`NEW_FIELDS`, `REST`, `PRESENCE_ONLY`, `OUTSIDE_SINCE`), `tests/test_aloud_page_parity.py` (`GLUE_EDITS`, `TOKEN_USERS`, `DRIFTS`), `tests/test_outside_page.py` |
| `lookup-check`, `source-check`, `assistant --lookups` | SPEC §6; SETUP §18, §25 | `__main__.py` (`_lookup_check`, `LOOKUP_CHECK_MAX_USD`, `LOOKUP_CHECK_QUESTION`, `_source_check`, `_LOOKUP_KW`, `_lookup_cfg`, `_wait_lookup`, `_lookups_spent`, `ASSISTANT_LOOKUP_WAIT_S`), `tests/test_lookup_tool.py`, `tests/test_source_check.py` |
| the wrapper (version 2 since 2026-11-25): the one program Factotum runs on a machine, its six verbs, its file, the pending store, the passkey check, the run's start, supervisor, time limit, Stop, identity | SPEC §4 "Hand-off approval", §7 "A prompt for Claude Code on one of his machines"; SETUP §26 "Hand-off machines" | `tools/factotum-handoff` (`main`, `VERBS`, `ARGS`, `do_describe`, `do_check`, `do_request`, `_request`, `do_approve`, `_approve`, `do_status`, `do_stop`, `do_supervise`, `read_object`, `check_of`, `request_of`, `assertion_of`, `challenge_of`, `assertion_ok`, `p256_verify`, `der_sig`, `_approve_block`, `_limits`, `within_limits`, `place_of`, `checkout_at`, `pending_dir`, `private_dir`, `has_pending`, `pending_of`, `sweep_pending`, `take_number`, `remembered`, `remember`, `load_config`, `trusted_place`, `state_ok`, `_trusted_program`, `clean_env`, `git_cmd`, `git_env`, `config_danger`, `command_for`, `deny_rules`, `launch`, `unit_max_s`, `test_route`, `ladder`, `identity`, `session_identity`, `run_state`, `live_runs`, `ls_remote`), `tools/factotum-handoff.example.json`, `tests/fake_handoff_claude.py`, `tests/test_handoff_wrapper.py` (its `World`, `approve_block`), `tests/test_handoff_p256.py` (`sign_assertion`, `load_wrapper`, the published vectors) |
| machines and the one function that reaches them: the config's machines, the argv, stdin, the environment, readiness, a status cleaned, a machine's refusal key | SPEC §4 "Hand-offs to Claude Code", "Hand-off approval", §7 | `factotum/handoff_machines.py` (`call`, `stdin_of`, `RUN`, `MachineError` (`why`, `key`), `VERSION`, `VERBS`, `ARGS`, `STDIN_VERBS`, `REACH_WHEN_OFF`, `REQUEST_MAX`, `REFUSE_KEYS`, `refusal_key`, `REQUEST_WHY`, `request_why`, `CHECK_WHY`, `machines`, `machine`, `folders`, `folder_for`, `folder_on`, `may_run_on`, `_same_repo`, `argv`, `env_for`, `ENV_KEEP`, `ENV_LOCAL`, `PATTERNS`, `HOST_RE`, `budget_token`, `hours_token`, `ready`, `_ready`, `_folder_ready`, `where_problem`, `check_path`, `repo_of`, `forget`, `READY_CACHE_S`, `last_ready` (2026-11-26, display only), `clean_status`, `clean_text`, `_ANSI`, `WORDS` (`old_wrapper`, `no_approver`, `machine_off`, `file_folders`, `file_refused`, the `r_…` sentences)), `tests/conftest.py` (`_no_real_machine`, `FakeMachine` (`("exit", n, stderr)`), `fake_machine`, `TEST_APPROVER`, `v2_describe`, `v2_check`), `tests/test_handoff_machines.py` |
| the folders and the machines' switches as Settings values: an entry, its key, its problems, orphans | SPEC §4 "Hand-off approval" | `factotum/handoff_machines.py` (`FOLDER_FIELDS`, `folder_entry`, `_entry`, `folders_problem`, `entry_problem`, `is_orphan`, `orphans`, `machines_off_problem`, `new_key`, `_find`), `config.py` (`handoff.folders`, `handoff.machines_off` in `SETTINGS_KEYS`, `DEFAULTS`), `api.py` (`/api/handoff/machines/{name}/enabled`, `/folders/check`, `/folders`, `/folders/{key}`, `FOLDER_ADD`, `FOLDER_EDIT`, `FOLDER_WHY`, `_save_folders`, `_folders_now`, `PUT /api/settings`'s check), the three YAML files, `tests/test_handoff_folders.py`, `tests/test_handoff_approval.py` (`test_the_folder_routes`, `test_an_orphaned_folder_entry_never_jams_settings`) |
| passkeys: the store, the routes, enrolment and the block on the page | SPEC §4 "Hand-off approval", §9 | `factotum/passkeys.py` (`point_of_spki`, `add`, `rows`, `remove`, `b64u`, `SPKI_PREFIX`, `LABEL_MAX`), `db.SCHEMA` (`passkeys`), `api.py` (`GET`/`POST /api/passkeys`, `DELETE /api/passkeys/{pid}`, `PASSKEY_WHY`), `web/app.js` (`b64u`, `unb64u`, `passkeysOf`, `passkeysGet`, `passkeyAdd`, `passkeyPost`, `passkeyFailed`, `passkeyRemove`, `passkeyBlockText`, `passkeyCopy`, `passkeysSettingsHtml`, `draft.hoPkLabel`), `tests/test_passkeys.py`, `tests/test_passkey_page.py`, `tests/test_handoff_approval.py::test_the_passkey_routes` |
| the approval: the request, the claim, the machine's answers, Refuse, the lapse, the notification, the summary kept exact | SPEC §4 "Hand-off approval", §9 "The routes of stage 5", §10 | `factotum/handoff.py` (`WAITING`, `SENT_STATES`, `request_body`, `request`, `requested`, `_approval_of`, `_confirmed_ready`, `clean_summary`, `_exact`, `forget_request`, `clean_assertion`, `approve`, `claim`, `withdraw`, `changed_since`, `approved`, `_back_to_waiting`, `_back_to_draft`, `_use_card`, `refuse`, `lapse`, `held`, `is_held`, `machine_hid`, `approval_notice`, `approval_public`, `_draft_reason`, `AMBIGUOUS`, `REQUEST_STUCK`, `WAIT_MAX`, `NOTICE_TITLE`), `db.SCHEMA` (`handoff_requests`), `db.MIGRATIONS` (the seven `handoffs` columns), `api.py` (`handoff_send`, `_push_approval`, `handoff_approve`, `handoff_refuse`), `tests/test_handoff_approval.py` |
| the page's approval block and Settings → Hand-off's machines and folders | SPEC §9 "A prompt for Claude Code on the page" | `web/app.js` (`handoffApprovalWhy`, `handoffSummaryWhole`, `handoffApprovalHtml`, `handoffApprovalOf`, `handoffApproveDown`, `handoffApprove`, `handoffApprovePost`, `handoffPasskeyFailed`, `handoffRefuse`, `handoffWatchMs`, `machinesSettingsHtml`, `folderFormHtml`, `handoffFolderOpen`, `handoffFolderCheck`, `handoffFolderSave`, `handoffFolderRemove`, `handoffMachineOn`, `handoffMachinesTake`, `handoffMachinesGet`, `handoffSettingsClick`, `HANDOFF_WORD`'s new words, `draft.hoFolder` (its `modelPick` since 2026-11-26), the `hof-…` and `pk-label` draft boxes), `app.css` (`.hoapprove`, `.hofact`, `.hoallow`, `.hoexact`, `.hoform`, `pre.hoblock`, `.hokeys`; the read mark's `.homark` has no rule of its own), `tests/test_handoff_page.py`, `tests/test_passkey_page.py` |
| the brief: the template, the five fields, the fence, the mark, the copied lines, the binding, the sheet's sentence, `within` | SPEC §7, §8.8 "Stage 5's four tools" | `factotum/handoff_brief.py` (`TEMPLATE`, `FIELDS`, `LIMITS`, `check_fields`, `_SHAPED`, `boundary`, `data_section`, `brief`, `mark`, `KIND_WORDS`, `runs`, `copied`, `binding`, `confirm_words` (with the model since 2026-11-26, `MODEL_WORD_RE`), `within`, `WORDS`), `prompts/handoff-brief.md`, `mcp_server._record` (`runs_json`), `aloud/focus.read(…, runs=)`, `tests/test_handoff_brief.py` |
| drafting, the prompt card, the gate and the send | SPEC §4, §5 "A prompt for Claude Code, by voice", §8.8, §9 "The routes of stage 5" | `factotum/handoff.py` (`draft`, `revise`, `goal_span`, `drafted_words`, `_quotes`, `QUOTE_LABELS`, `edit`, `confirm`, `_folder_now`, `_carried`, `_row_binding`, `take`, `request` (stage 5's `start` and `started` are gone: the approval row above), `copy`, `stop`, `stoppable`, `discard_draft`, `undiscard`, `of_card`, `live_list`, `LIVE_SHOWN`, `public`, `state_words`, `status_for`, `TOKEN_S`, `REFUSALS`, `Refused`, `Stale`, `SAID`), `cards.py` (`KINDS` `prompt`, `prompt_body`), `mcp_server.py` (`HANDOFF_TOOLS`, `handoff_folders`, `handoff_draft`, `handoff_revise`, `handoff_status`, `aloud_names`), `aloud/assistant.py` (`_after_handoff`, `OTHERS_TOOLS`), `aloud/assist.py` (`SEND_RE`, `SAID["send_tap"]`, `can_do_more`), `prompts/assistant.md` (the hand-off line), `tests/test_handoff_draft.py`, `tests/test_handoff_send.py`, `tests/test_handoff_surfaces.py`, `tests/test_handoff_fixpass.py` |
| following a run, its end, the poll, the lapse of an awaiting request, a claimed row the machine still holds pending | SPEC §10 "Following a hand-off" | `factotum/handoff.py` (`poll`, `lapse`, `machine_hid`, `apply_status`, `end`, `_ended`, `_reaching`, `clean_report`, `STATES`, `LIVE`, `ENDS`, `ERRORS`, `LOST_AFTER_FAILURES`, `NOT_STARTED_AFTER`, `poll_seconds`, `stall_minutes`, `RUN_KIND`, `EVIDENCE_KIND`), `scheduler.py` (`_handoffs`), `usage.FEATURES["handoff"]`, `db.SCHEMA` (`handoffs`, `handoff_tokens`), `db.MIGRATIONS` (`assistant_read.runs_json`), `tests/test_handoff_tracking.py`, `tests/test_handoff_schema.py` |
| a finished hand-off on Review: the reasons `handoff` and `handoff_lost`, the labels shipped, no suggestion, the spoken card | SPEC §5 "A finished hand-off on Review" | `lifecycle.py` (`MORE_LABELS`, `ORDER`, `label`, `labels_shipped`), `mail_sweep.review_flags`, `review_queue.py` (`_rank`, `evidence_lines`, `HANDOFF_TEXT_CAP`), `review_pass.py` (`_line`, the View's labels), `review_decide.LABELS["handoff_seen"]`, `recommend.TEXTS["handoff_held"]`, `spoken.TEMPLATES` (`r_handoff`, `r_handoff_lost`, `handoff_said`, `handoff_none`, `q_handoff`), `planner.py` (the two kind lists), `api.py` (`GET /api/review`'s labels), `tests/test_handoff_review.py` |
| the page's prompt card, the sheet, the sent card, Today's live list, Settings → Hand-off | SPEC §9 "A prompt for Claude Code on the page" | `web/app.js` (`HANDOFF_WORD`, `HANDOFF_STATE`, `HANDOFF_WHERE`, `HANDOFF_MAY`, `HOFF_SETTLE_MS`, `HOFF_LIVE_MS`, `hoff`, `hoffMore`, `handoffOf`, `handoffGet`, `handoffTake`, `handoffKeepCard`, `handoffCardRead`, `handoffWatch`, `promptCardFor`, `promptHandoffHtml`, `promptCardHtml`, `promptPageHtml`, `handoffSend`, `handoffBusyDraw`, `handoffFailed`, `handoffSheetHtml`, `handoffSheetDraw`, `handoffSheetSend`, `handoffClick`, `handoffDismiss`, `handoffKey`, `handoffCopy`, `handoffStop`, `handoffLiveOf`, `handoffLiveGet`, `handoffLiveHtml`, `handoffSettingsHtml`, `handoffCheck`, `taskHandoffsHtml`, `draft.handoff` / `hoBase` / `hoSet`, `ui.cardHo`, `openCard`, `aloudWaitingHtml`'s prompt filter; 2026-11-26: `HOFF_CHECK_MS`, `HOFF_MODELS`, `handoffAgo`, `handoffReadyWords`, `handoffAutoCheck`, `handoffCheckDraft`, `handoffSettingsOpened`, `handoffShellSafe`, `handoffPickUpLines`, `handoffPickUpHtml`, `handoffPickUpCopy`, the compact card's `data-ho-opener`), `api.py` (`/api/handoffs/*`, `/api/cards/{card_id}/handoff`, `/api/handoff/live`, `/api/handoff/machines*`, `HANDOFF_WHY`, `_handoff_settings`), `app.css` (`.aprompt`, `.hosheet`, `.evho`; Today's list is a `section.group.holive`), `tests/test_handoff_page.py` |
| `python -m factotum handoff-check` | SPEC §6 "`handoff-check`", SETUP §26 "Hand-off machines" | `__main__.py` (`_handoff_check`, `_handoff_settings`: the folders read `mode=ro`), `tests/test_handoff_send.py::test_handoff_check_prints_one_line_each` |
| the voice guide: the reference, its entries read from the matcher's tables, the route, the overlay | SPEC §9 "The voice guide", §5 "The voice guide's sentence"; SETUP §23 | `factotum/aloud/guide.py` (`GROUPS`, `WORDS`, `Entry`, `ENTRIES`, `build_entries`, `_take`, `_PREFER`, `ModelEntry`, `MODEL_ENTRIES`, `NOT_LISTED`, `state_for`, `example_project`, `show`, `reference`), `api.py` (`voice_guide`, `GET /api/voice/guide`, `/help/voice`, `SHORTCUT_PATHS`' `help`), `aloud/assist.py` (`SAID["guide_on_screen"]`), `web/app.js` (`GUIDE_WORD`, `vguide`, `voiceGuideHtml`, `voiceGuideDraw`, `voiceGuideOpen`, `voiceGuideClose`, `voiceGuideShown`, `voiceGuideControl`, `voiceGuideLinkHtml`, `voiceGuideClick`, `voiceGuideCapture` (the window-capture listener), `parseAddress`' `help`), `index.html` (`#voice-help`, `#voice-guide`), `app.css` (`.vhelp`, `.vguide`), `tests/test_voice_guide.py`, `tests/test_voice_guide_page.py` |
| the tab order; Settings in sections; the section menu (Settings and the voice guide) | SPEC §9 (the tab order, "Settings in sections, and the section menu") | `web/index.html` (the tab buttons), `web/app.js` (`TABS`; `SECNAV_WORD`, `SETTINGS_SECS`, `SETTINGS_VOICE`, `setNav`, `vguide.on` / `first`; the pure `secNavHtml`, `secOnScreen`, `secTarget`, `secNavDelta`, `settingsSectioned`; `settingsPage` (render's `settings:`), `secNavApply`, `settingsNavLook` (render, after the draw), `voiceGuideNavLook`, `secNavSoon`, `secNavClick`, `secNavBars`; `voiceGuideHtml(g, words, on)`, `machinesSettingsHtml` and `passkeysSettingsHtml`'s `h4.setsub`, `HANDOFF_WORD.machinesHead`, `GUIDE_WORD.sections`), `api.py` (`PAGE_TABS`), `app.css` (`.secnav`, `.setnav`, `.vgnav`, `h4.setsub`), `tests/test_settings_nav.py` |
| the three hand-run tools and the unit file | SETUP §8, §23 | `tools/aloud_words.py` (+ `.mjs`, `.html`), `tools/aloud_restart.py` (+ `.mjs`), `tools/aloud_soak.py` (+ `.mjs`), `deploy/factotum.service` |
| task stats 1a: the eight tables, the answers' keys and bounds, who is asked, the config keys | SPEC §4 "The record of task stats, stage 1a", §5 "Task stats, stage 1a: the definitions"; design `docs/superpowers/specs/2026-11-25-task-stats-design.md` §4.5, §22 | `factotum/db.py` (`SCHEMA`: `stats_days`, `stats_day_counts`, `stats_day_tasks`, `canvas_states`, `task_time`, `followups`, `task_answers`, `recordings`), `factotum/definitions.py` (`STATS_VERSION`, `TIME_BUCKETS`, `TIME_LABELS`, `DROP_REASONS`, `DROP_LABELS`, `NOT_ASKED_CLOSERS`, `working_day`, `time_bounds`, `time_draw`, `took_eligible`, `dropped_eligible`), `config.py` (`stats.time.ask` in `SETTINGS_KEYS`, `DEFAULTS`), the three YAML files (`stats.time.*`, `review.followups.*`), `__main__._not_migrated` (nineteen), `tests/test_stats_schema.py`, `tests/test_stats_definitions.py` |
| the nightly snapshot and the late fill of event days | SPEC §4, §10 "The two jobs of task stats" | `factotum/stats_snapshot.py` (`take`, `_state`, `_scope_counts`, `_activity`, `config_view`, `fill_horizon`, `FILL_MAX`), `scheduler.py` (`_daily("stats_snapshot", …)` on the line before `expire`, `_build`), `tests/test_stats_snapshot.py` |
| what Canvas said of an item: the flags, the first-seen days, the zero flag, the wider read, a close's note | SPEC §5 "Canvas: what it said", §6 `sweep canvas --states` | `factotum/canvas.py` (`FLAGS`, `STATE_NOTES`, `flags_of`, `assignment_ref`, `zero_reading`, `close_note`, `record_states`, `states_job`, `ZERO_READS`, `ZERO_READS_WIDE`, `ZERO_READ_TIMEOUT_S`, `_read_zeros`), `__main__.py` (`sweep canvas --states --days-back`), `tests/test_canvas_states.py` |
| a recording's start and length | SPEC §4, §5 | `factotum/plaud.py` (`duration_seconds`), `factotum/sync_file.py` (`keep_recording`, `run`), `tests/test_recordings.py` |
| the record ops, their undo, the one reader of the records, the two task routes | SPEC §4 "The three record ops", §9 "Task stats, stage 1a, on the page" | `factotum/batches.py` (`RECORD_OPS`, `RECORD_FIELDS`, `TIME_HOWS`, `ANSWER_HOWS`, `ANSWER_KINDS`, `NO_BOUNDS`, `_record_op`, `_undo_entries`' `record` branch, `apply(time_bounds=)`), `factotum/task_records.py` (`live`, `answered`, `of_task`, `answer`, `start`), `views.changed_since` and `aloud/assist.py::changed_since` (the two readers that leave the fields out), `api.py` (`TimeBody`, `POST /api/tasks/{task_id}/time` and `/start`, `GET /api/tasks/{task_id}`'s `time`, `NOT_PRESS`), `tests/test_task_time.py` |
| the follow-up rows: the maker, what waits, the toast's pick, the route | SPEC §5, §10 "The two jobs of task stats" | `factotum/followups.py` (`make_rows`, `waiting_all`, `waiting`, `toast_offer`, `KINDS`, `SINCE_KEY`, `per_sitting`, `keep_days`, `delay_minutes`, `ask_per_day`), `scheduler.py` (`FOLLOWUPS_EVERY_MIN`, `_every("followups", …)`), `api.py` (`AskBody`, `POST /api/stats/time/ask`), `tests/test_followups.py` |
| the page's time line, "Working on it", their words, Settings → Stats | SPEC §9 "Task stats, stage 1a, on the page" | `web/app.js` (`TIME_WORD`, `TIME_KEYS`, `DROP_WORD`, `toast` (`timeFor`, `line`), `toastEnd`, `timeDue`, `timeAsk`, `timeShow`, `timeLineHtml`, `timeWire`, `timeAnswer`, `startBtnHtml`, `startMark`, `fieldSaid`, `timeSaid`, `batchLine`, `changeLines`, `statsSettingsHtml`, `SETTINGS_SECS`, `RUN_NAMES`), `app.css` (`.toast.timed`, `.tline`, `.tq`, `.tname`), `tests/test_time_page.py`, `tests/test_aloud_page_parity.py` (`GLUE_EDITS` for `renderSettings`), `tests/test_settings_nav.py` |
| Review's follow-up questions, stage 1f: the item's source, its key and entry, the ten, the order, every count, the catch-up seed | SPEC §4 "The follow-up question as an item on Review", §5 "Follow-up questions on Review"; design `docs/superpowers/specs/2026-11-25-task-stats-design.md` §4.8 | `factotum/followups.py` (`ANSWERS`, `KEY_RE`, `key_of`, `parse_key`, `waiting_keys`, `_ten`, `items`, `item`, `stage_entry`, `seed`, `SEEDED_KEY`, `CATCHUP_DAYS`, `make_rows`), `review_queue.py` (`items`' `followups`, `order_key`, `followup_count`, `count`, `undecided_count`), `lifecycle.py` (`MORE_LABELS` `followup_took` / `followup_dropped`, `ORDER`), `walk.py` (`plan`'s `entries`, `item_kind`), `scheduler._review_push`, `api._review`, `tests/test_review_followups.py` (`test_every_count_adds_the_waiting_followups_and_drops_a_staged_answer`, `test_the_ten_are_stable_inside_a_day`, `test_the_row_after_an_applied_answer_arrives_at_the_end`, `test_the_nudge_is_sent_with_only_followups_waiting`), `tests/test_followups.py` (`test_the_catch_up_is_seeded_once_large_first`, `test_a_catch_up_row_waits_from_the_next_day_for_twenty_one_days`, `test_only_the_job_and_the_toast_route_write_the_table`) |
| a follow-up's decision: its options, one tray row, a second answer, Take back, History's Undo, the bounds at Apply, settled | SPEC §5 "Follow-up questions on Review" | `factotum/review_decide.py` (`OPTIONS["f"]`, `_followup`, `load_item`, `NO_NOTE`), `factotum/tray.py` (`ITEM_RE`, `summary`, `apply`'s `time_bounds`, `changes_for`, `RECORD_ELSEWHERE`), `factotum/review_pass.py` (`options`, `_decision`, `_settled`, `_line`, `WORDS` `f_…`), `tests/test_review_followups.py` (`test_an_answer_stages_one_row_and_moves_on`, `test_a_second_answer_replaces_the_first`, `test_take_back_and_history_undo`, `test_apply_writes_the_answer_with_the_configs_bounds`, `test_an_unsure_answer_has_no_bounds`, `test_a_followup_whose_task_reopened_is_settled`, `test_no_outside_path_stages_an_answer`), `tests/test_review_followups_guards.py` (`test_the_recorded_worlds_hold_no_followup`, `test_only_the_scheduler_and_the_toast_write_followups`) |
| what a follow-up says and takes: the spoken card, the matcher's words and its first small rule, the guide, the review tools, the skill | SPEC §5, §15 "Follow-up questions through a connector or a skill" | `factotum/spoken.py` (`entry` for kind `followup`, the `f_…`, `q_…`, `why_…`, `o_…` templates), `factotum/aloud/match.py` (`SYNONYMS`, the rule in `_match`), `factotum/aloud/guide.py` (`d_f_…`, the three entries, `_states`), `factotum/review_mcp.py` (`SAID`, `_fu`, `_answer_of`, `_decided_words`, `_q_step`, `_decisions`, `elsewhere`), `skills/factotum-review/SKILL.md`, `tests/test_review_followups_voice.py` (`test_no_new_word_changes_an_item_of_before`, `test_the_follow_up_words_are_taken_only_on_their_own_kind`, `test_the_first_small_rule_is_inert_today_and_works_when_planted`, `test_the_review_tools_carry_a_followup`, `test_a_typed_review_aloud_turn_answers_each_kind`) |
| the page's follow-up card, its answers, Take back, the tray's words, the controller's one edit | SPEC §9 "Follow-up questions on the Review page" | `web/app.js` (`FOLLOW_WORD`, `followItemHtml`, `followRun`, `renderReview`, `reviewRun`, `takeBack`, `stageKey`, `changeWords`, `aloudReadFront`'s `/^[tsgf]:/`), `app.css` (`.fcard`), `tests/test_review_followups_page.py`, `tests/test_aloud_page_parity.py` (`EQUIVALENT` "a follow-up key read as an item") |

## Commands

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
.venv/bin/python -m factotum serve --port 8751 --no-scheduler   # a second instance for UI checks; never two schedulers on one DB
.venv/bin/python -m factotum serve                 # http://127.0.0.1:8750
.venv/bin/python -m factotum ripple <task_id> [--dry-run]   # one ripple now from a task (a real run, ~$0.03 measured 2026-11-11); --dry-run writes nothing
.venv/bin/python -m factotum effective [KEY…] [--as-before]   # each switch's value and origin, read-only; diff the two before a deploy (SETUP §18)
.venv/bin/python -m factotum links-check                 # what the link detectors would suggest now; read-only, never migrates (an unmigrated DB: it says how to preview on a copy)
.venv/bin/python -m factotum sweep links                 # one detector pass now (free); "<n> suggested: …"; the scheduler's first tick after a start runs one by itself
.venv/bin/python -m factotum add "text" [--dry-run]       # a task by hand from one line, as New task (#project ~effort ! a date, after N, under N); --dry-run prints how it would be filed
.venv/bin/python -m factotum find "words or 412"          # any task, open or closed, by number or words
.venv/bin/python -m factotum search "words" [--fuzzy] [--status open done] [--project NAME] [--date-field due|created|closed|changed --from D --to D] [--only hard linked …]   # the Search tab's search; reads only
.venv/bin/python -m factotum view NAME [--window W] [--project P] [--person P] [--minutes N] [--q WORDS] [--say | --json]   # a named view (most_important, due, fits, …) on the database with the tray laid over, each task's spoken line, or what would be said (--say); read-only, never migrates; no Claude run; `view quick` (stage 3) picks within a voice session's list, so from a terminal it prints `view: no_list (…)` and exits 2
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
.venv/bin/python -m factotum assistant WORDS [WORDS …] --db COPY [--task ID] [--sentences] [--ceiling USD] [--json]   # free unless --sentences (each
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
# every sweep and the planner at once: Refresh on the Today tab (the scheduler runs it; a `refresh` row in the Log)
sudo systemctl restart factotum                    # after code changes; see the restart rule below
journalctl -u factotum -n 20
```
The service runs `.venv/bin/python`, never system Python (`deploy/factotum.service`).

## Conventions that break silently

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
  cannot undo. `OLD_DEFAULTS` has both False, so `effective --as-before` shows them turning on.
  `tests/test_stage3.py::_code_defaults` fails when a literal default in the code disagrees with the table.
  `DEFAULTS` holds the Settings keys only; a file-only key (`scoring.links.*`, 2026-11-11) keeps its literal
  default in the code, and the example, `tests/fixtures/factotum.fixture.yaml` and the starter carry the same value.
- **Settable task fields are a whitelist** (`batches.SETTABLE`). `score`, `priority`, `status`
  and `mentions` are derived or owned by automations; a change that names them is rejected
  with a reason, not applied.
- **Notion property names come from config** (`sinks.notion_tasks_mirror.properties`). A renamed
  Notion column is a YAML edit. The importer and the mirror both read that map.
- **Task ids continue Notion's numbering.** Never renumber; `Task-<n>` is what the user types
  and says.
- **`mentions` is append-only evidence.** Bump it through `db.add_mention`, which also moves
  `last_mention_at`; that timestamp is the fade clock.
- **Filters in the Notion REST import**: `fetch_all` tries the 2025-09 data-source endpoint,
  then the older database endpoint. Keep both until the older one is gone.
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
- **Notion's Task ID is Notion's counter** (2026-11-02): the mirror cannot set a `unique_id`; it only
  matches Factotum's id because creates are pushed in id order and nothing else creates rows there.
- **A reminder push has no `Click` header** (2026-11-02): with one, the ntfy app on the phone opened
  the browser before Snooze / Done could be tapped. `notify.ntfy.tap_opens_app` restores it.
- **A `plaud_note` link is not always a Notion page id** (2026-11-02): the import stored the note
  page's id under that kind, but sync-file stores the Plaud recording id (`of_<hex>`) there. The
  mirror put one in the Notes relation and Notion refused the whole row (404 "Could not find page"
  on Task-395..397). `notion_mirror.note_ids` only takes a bare 32-hex id; `mirror --task` re-pushes.
- **`/oauth/authorize` must never be in an Access bypass policy** (2026-11-02): the consent page's
  only login is Access. It verifies the `Cf-Access-Jwt-Assertion` JWT (needs `server.oauth.access_team`
  and `access_aud`) and never a bare identity header; offline tests monkeypatch `oauth._fetch_certs`.
- **A `slack_mention` never proves a planner proposal** (2026-11-02): anyone in a workspace can
  write "Task-42 is done". `planner.NON_PROVING` stages such a proposal for Review; and its link is
  `slack_message`, never `mail_thread` (the mail sweep polls those through Mailbird).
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
- **The mail sweep keeps one watermark per folder** (2026-11-04): `state.mail_sweep.last_at.<address>.inbox|sent`
  (the bare key is the old shared one, still read as a starting point); with one shared mark a sent
  message that reached Mailbird after a newer Inbox conversation was swept was skipped for good.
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
- **Mailbird writes people as `{email, displayName}`** (2026-11-05), never `{address, name}`. The
  mail sweep read the second shape for a week and saw no sender on any real message: no waiting
  flip, no close on a sent mail, no sent-mail watch and no deny rule had ever fired, and nothing
  failed (the live `evidence` table simply had none of those kinds). `mail_sweep._person` takes both;
  `tests/test_phase4.py::_msg` builds the real one. Check a new integration's fake against one live
  response (keys only) before trusting a green suite.
- **A sent mail closes a task only as a reply in the thread the task follows** (2026-11-05):
  `mail_sweep.REPLY_RE` (reply / respond / answer / get back) AND `(task, conversation)` in the links
  that existed before the pass. Everything else to a counterpart is `sent_to_counterpart` evidence
  with the text, for the planner. Do not widen the verb list or link threads by address alone: that
  is what would have closed three tasks on one unrelated mail. A `watch_sent` is the explicit version.
- **A waiting task flips only on a NEW message from the address** (2026-11-05): `_waiting_match` gets
  the messages after the watermark that the owner did not write. A display-name match is whole words,
  and only a hint (no link, no `matched`).
- **The mail sweep commits before every Mailbird call** (`mb()` inside `sweep`): never call
  `client.call` there directly, or the write lock is held across the network again.
- **When the candidate cap leaves mail behind, the Inbox watermark stays** (2026-11-05): `candidate`
  returns False only for that; a new early `return` in it must return True, or the watermark freezes.
- **Mailbird: an attachment's name is `fileName`, a conversation row's `lastMessageId` is not always
  its last message** (checked live 2026-11-05). Fetch a message by its own `id`.
- **A mail suggestion is a card, never a task** (2026-11-05): `mail_triage.apply` only inserts
  `proposal` evidence and judges `mail_new` rows. The model supplies no address (`counterpart` is
  Mailbird's sender) and can name only evidence from the batch it was shown. The planner must keep
  excluding `mail_new` (two readers would judge the same mail twice).
- **Text written by strangers goes through bounded patterns** (2026-11-05): `mail_sweep.clean_body`
  caps what it reads and bounds every quantifier; an exception there is a note, never a failed sweep.
- **What is typed lives in `draft`, not in the DOM** (2026-11-05): `render()` rebuilds the panel
  (every second while a chat turn runs) and restores focus and caret for `#cmd`, `#rv-ask` and
  `#chat-pick`. A new text box needs an entry in `draft`, `typing()` wiring and its id in that list,
  or it loses its text mid-sentence.
- **In Chat the selection is the attachment list** (2026-11-05): `attachedIds()` has no focus
  fallback there and Esc does not clear it; the bulk bar is not rendered on that tab.
- **The API never sweeps or runs the planner itself** (2026-11-04): the Today tab's Refresh stores
  `state.refresh.requested` and wakes the scheduler (`app.state.scheduler.wake()`), which is the one
  thread that sweeps. `serve --no-scheduler` has no `app.state.scheduler`; the route answers 409.
- **The planner can run more than once a day** (2026-11-04): a create's `source_key` is
  `planner:e<evidence id>`, never date + counter (a second run overwrote the first run's task through
  `upsert_task`), and the prompt lists unjudged suggestions so they are not proposed again.
- **"Stale" for the Today summary is Python's call** (`summary.stale`), on a fingerprint of the rows
  the summary is about plus the urgent set; a new field that should invalidate a summary goes in
  `summary.FP`. The automatic rewrite (`summary.run`) must never write anything but `state.summary`.
  `summary.store` is given the bundle's snapshot (`b["snap"]`), never the live rows: a run takes
  seconds to minutes, and a row closed meanwhile would otherwise be forgotten, not flagged.
- **An empty `due` from a recording is "not said"** (2026-11-04): `sync_file.apply_result` drops it
  (with `hard`) on an update and on a re-synced create; only the UI, a command, Chat or a connector
  removes a date. `_clean_task_fields` is shared with those paths, so the rule lives in apply_result.
- **Removing a due date clears `hard` and `due_is_datetime` in `batches._apply_one`** (2026-11-04),
  and `""` means `None`. The connector's hourly cap counts those rows (`mcp_server._rows_written`).
- **A folded section renders no rows** (2026-11-04): `jumpTo` must unfold (`setFold`) before
  `render()`, and anything that looks rows up in the DOM only sees unfolded sections.
- **`scoring.score` is called only by `relations.scored` / `relations.score_one`** (2026-11-10), and
  lifecycle callers pass `relations.annotate`d rows (`test_only_relations_calls_scoring_score`,
  `test_every_surface_reads_annotated_rows`). A new reader that skips it ranks and fades without links,
  silently.
- **Undo skips any field whose current value is not what that batch wrote and says so** (2026-11-10);
  undo entries written before 2026-11-10 carry no `new` and are restored unchecked. When every entry is skipped
  as changed since, nothing is written and the batch stays not undone (`undone: false`; review 2026-11-11: it
  was marked undone with nothing restored, and could never be undone after the later batch was).
- **A staged text edit carries `expect`; a note is `add_note`** (2026-11-10), appended at apply time.
  Never send a whole new `context` built from an old read.
- **`relations` direction** (2026-11-10): `src part_of dst` (dst is the goal), `src waits_on dst`,
  `src same_as dst` (src was merged into dst). Soft-deleted, never DELETE.
- **What lands on a merged duplicate goes to its survivor in three ways only** (2026-11-10): a
  sync-file mention, a sync-file instruction, a Canvas close or due move. Fields are never copied (the merge
  itself gives the survivor only a due date (copied) and a sent-mail watch (moved), each when it has none: review 2026-11-11), and a
  merge writes no mention.
- **A reopened duplicate is its own task again** (review 2026-11-11): `reopen` removes its outgoing
  `same_as` in the batch (`batches._unmerge`), and `relations.survivor` hops only from a closed row; with
  the row left active, a recording saying "Task-1 is done" closed Task-2. A re-synced merged create
  lends the survivor no `calendar_event`.
- **`link_suggestion` evidence is not the planner's** (2026-11-10): excluded like `mail_new`, and not a
  card's `evidence`. A judged pair is never suggested again.
- **The summary fingerprint grew a sixth field** (2026-11-10, `waits_on_open`); `stale` compares a
  stored fingerprint on its own length, so old summaries are not all stale at once.
- **Migrations are `db.VERSIONED`, keyed by `PRAGMA user_version`** (2026-11-10); one that changes data
  declares `needs_backup` and gets a backup-API copy in `data/backups/` first.
- **The words "blocked" and "dependency" appear in nothing a user or the agent reads** (2026-11-10):
  say part of, steps, waits on, frees, same as
  (`test_nothing_the_user_or_the_agent_reads_says_blocked_or_dependency`).
- **A staged change's tray key is `stageKey`** (2026-11-11): a link is `rel:<a>:<kind>:<b>`, never the bare id (that is the task's decision and would be overwritten); a new op needs a branch in `stageKey`, `changeWords` and `stageProposal`, or the tray drops or mislabels it.
- **Opening a task stamps `neighbours_seen_at`** (2026-11-11; `GET /api/tasks/{id}`, every call, paging included): the page fetches it only for an opened row or the task page (`ensureDetails`), never for every row, and clears the row's "updated by" marker itself when it arrives.
- **History arrives while things are typed** (2026-11-11): `loadDetail` swaps the two async containers in place (`swapDetail`) when `typingNow()`; a new async part of the opened task goes in `[data-dlinks]` / `[data-dhist]` or it is lost on arrival.
- **A redraw that runs when a typed field blurs lands inside the press that blurred it** (2026-11-11): between its
  mousedown and its click. `editRefresh` redraws a row's chips through `afterPress` (held until the click; a touch until
  its click) and `patchHtml` (unchanged chips stay the same nodes); a replaced or moved chip lost the first tap.
- **`.details` is built only for open rows** (2026-11-11): code that reads a row's details from the DOM sees only opened rows.
- **Today may draw a task in a group it has no date for** (2026-11-11; since 2026-11-22 the server's `views._arrange_today` pulls a task that frees a hard-dated one into that group, `pulled` in the lists) and a filter may hide a row: `jumpTo` resets the link filter to All before giving up, and opens the task page when no list holds the id.
- **The phone trail is `history.state.from`** (2026-11-11): a page-to-page jump pushes `{page: true, from}`; nothing keeps a trail in memory.
- **Badges are `<a class="lb" href="/t/N">`** (2026-11-11): the row's click handler ignores `a`; a new control inside `.main` must be an `a`, `button` or `input`, or it opens / selects the row.
- **With no links nothing is drawn** (2026-11-11): the link bar, the legend and the Linked view appear only when `hasLinks()`.
- **A ripple writes only `context`, through `batches.apply` with source `ripple`** (2026-11-11); anything
  else it proposes is `proposal` evidence with `account = 'ripple'`. A new thing a ripple may do goes
  through `clean_proposal`, never into the batch.
- **`ripple_queue` rows are deleted only with their `last_batch_id`** (2026-11-11): a change made while a
  run is in flight must stay queued.
- **A ripple batch's `cause.batches` is how undo finds it** (2026-11-11); a new automatic batch that should
  be undone with its cause needs the same key.
- **`batches.apply` returns `ripple_queued` and wakes the scheduler for an outcome** (2026-11-11) through
  `ripple.set_waker`; a second process (the stdio skill server) is picked up by the next tick.
- **The ripple reply is `{"ripples": [...]}` and a wrong shape applies nothing** (2026-11-11).
- **`claude.ripple.enabled` is not in `PAID_SWITCHES`** (2026-11-11): that tuple is also what
  `effective --as-before` flips. It is on when missing (`ON_WHEN_NEW`, 2026-11-11).
- **A ripple may drop words the owner wrote** (2026-11-11): the first real dry-run removed "in person" from
  a sibling's sentence while adding where things stand. The prompt says to keep the owner's sentences and
  never soften a requirement (`test_the_prompt_says_to_keep_what_the_owner_wrote`); the guard checks only
  links, `Task-N` and addresses, so History's Undo is the safety net. A text over `ripple.TEXT_CAP` (1500) is
  shown cut and is never rewritten (review 2026-11-11: the rewrite replaced the whole text with what was built
  from its first 1500 characters); its ripple is the dated note (`ripple.TOO_LONG`).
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
- **A push is not the trigger's queue either** (2026-11-18): the search right after Gmail's push often did not
  show the mail it announced, so most recordings were synced at the next unrelated mailbox event (4 to 22
  minutes late; one five hours late, by which time the recording was gone from Plaud). `PlaudTrigger.watch_once`
  looks after every idle, pushed or not, at most `LOOK_EVERY_S` apart, and `look` repeats until a pass starts
  nothing. Never make a look conditional on `idle_check`'s responses again.
- **Search reads every task and matches in Python** (2026-11-18, `search.run`): no index and no second copy of the text. A new
  searchable column goes in `search.COLS`, `WITHIN` and `WEIGHT`; a new filter in `normalise`, `said`, the route, the `tasks_search` schema and
  `web/app.js` `SEARCH_BLANK`. `fold` keeps one character for one character, because the marks sent to the page are positions in the text as
  written. `(none)` is the filter value for rows with no project, source or effort. `/api/search` (Find, the task picker) is another function and
  keeps its own order.
- **What a place adds to a chat prompt is the server's words** (2026-11-18): a turn from Search sends the search's parameters and the server runs
  it again (`chat.search_place`); a turn from a suggestion card sends the draft and the server cleans it (`chat.clean_draft`). Each lands as one
  JSON value on one line. Never paste a sentence the page wrote into a prompt.
- **A suggestion card's draft never stages** (2026-11-18): no task exists, so it lives in `draft.sg[<evidence id>]` and rides in Create's body only
  when it differs from the suggestion (`sgDirty`); an untouched card is created exactly as before. On that card a reply's `create` is the revised
  draft (`cardDraft`): "Use on this card", never Create or Stage, or the card would stay and a second task would be made. The body can set only
  what `chat.clean_draft` keeps; source, key, source link and account are the card's.
- **`chat_threads.card_id` is a suggestion card's evidence id, `task_id` a task's** (2026-11-18): a `suggestion` thread has no `task_id`, and
  `place_thread` finds it only by `card_id`. A `search` or `suggestion` thread continued from the Chat tab gets no place text.
- **Review's editor reads the task with `?peek=1`** (2026-11-18): the plain `GET /api/tasks/{id}` stamps `neighbours_seen_at`, which would take a
  "linked task changed" card out of the queue for having been edited. `ensureDetails` reads a peeked answer again when the task is really opened.
- **What stands above the editor in a Review card is redrawn through `afterPress`** (2026-11-18): the name, the why-now line and the chips. A line
  more or less there moved the fields between the mousedown and the click that left one, and the effort tap after typing was lost.
- **Apply on a Review card's editor line is not a decision** (2026-11-18): no finish stamp, no pause; the queue is read
  again and the card stays unless the edit removed its reason. Since 2026-11-19 the server says so (`tray.finishes`, the answer's
  `finished`), not the page.
- **`pickers.<slot> = …` goes after `const pickers`** (2026-11-18): the page script is one function and a `const` used above its line throws at
  load, so nothing draws at all (the first browser run of the Search tab). `node --check` does not see it; a page load does.
- **Never pipe the dev or service start script's output through `tail` / `head` when it leaves a server
  running** (2026-11-11): the pipe never closes and the command hangs. (`GET /api/review` used to stamp and commit, so
  two loads at once answered 500; since 2026-11-20 it reads only, and the writes are the pass's begin, under `commit_lock`.)
  And `nohup` with `&` after a `cd … &&` records the subshell's PID, not the server's: start it on its own line, or the
  next "restart" fails to bind and you keep testing the old server (2026-11-20).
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
- **`expire` only touches rows Review has offered** (`last_offered_at`, stamped when the task comes in front in a Review pass,
  `review_pass` arrival; since 2026-11-20, before by `GET /api/review`'s page of 15). A row the owner never reached stays open
  however old it is, by design; Next on a fading item does not save it.
- **The manifest must be requested with `crossorigin="use-credentials"`** (2026-11-10): otherwise Access
  answers it with its login page. The iPhone fetches the touch icon without the cookie, so it is inlined
  in `index.html` (a file behind Access drew a letter).
- **`/api` must never answer 401, 403 or a redirect** (2026-11-10): the page reads each as an expired
  sign-in and shows "Sign in again".
- **The build stamp covers `api.STAMPED` only** (2026-11-10): a new file the page loads joins that list
  and gets the `?v=` stamp; a Python-only change reloads no page.
- **Tab and task addresses are real paths** (2026-11-10), because a fragment may not survive the sign-in
  redirect: a new link into the app names `/t/<id>` or `/<tab>`, never `/#…`.
- **On a phone the task page is rendered into `#panel` (`ui.page`)** (2026-11-10): anything `wire()`
  installs on the panel works there too, and nothing may assume the panel holds a list.
- **The test suite never reads `.env`** (2026-11-10, `tests/conftest.py::_no_real_env`): a new secret is
  named in `.env.example`, and a test that needs one sets it with `monkeypatch.setenv`.
- **`.env.example`'s `NAME=` lines are the list `_no_real_env` clears** (2026-11-10): `FACTOTUM_CONFIG` and
  `FACTOTUM_DB` stay there as `NAME=` lines for that reason, even though both have defaults.
- **The tests read `tests/fixtures/factotum.fixture.yaml`, never the example** (2026-11-10): the example
  holds placeholders (`you@example.com`, `YOUR_DATABASE_ID`); a test that asserts on projects or
  accounts uses `conftest.FIXTURE`.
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
- **The service worker has no fetch handler, ever** (2026-11-10): it would let the worker store or
  serve the app and make it stale. `/sw.js` is served from its own route with no-cache and is not in
  `api.STAMPED` (the browser re-checks a worker on each navigation; a worker change must not reload
  open pages).
- **The push key pair is `push-keys.json` beside the database** (2026-11-10): 0600, never in git,
  never in an `/api` answer but its public half. Only `GET /api/push` and subscribe make one, and a
  new pair empties `push_subscriptions` (every device was bound to the old key). The scheduler never
  makes one: missing or unreadable at send time is a `KeyFileError`, nothing sent, the reminder
  waits, the Log says why. An unreadable file is never overwritten; fix or delete it by hand.
- **A notification's look is defined twice** (2026-11-10): Safari shows the declarative payload
  (`app_push.payload`) without running the worker; other browsers run `sw.js` `shape()` on the same
  JSON. Change both together. No `mutable` member: with it Safari would run the worker and wait on it.
- **`app_push.send_all` makes every network call before its first write, then commits the device
  rows itself** (2026-11-10): a 410 removal must survive the caller's rollback. It raises
  `NothingSent` when no device took it.
- **The payload is at most 3993 bytes of plaintext** (2026-11-10, `webpush.MAX_PLAINTEXT`, one
  4096-byte record): `payload()` trims the body, then the title, then drops the buttons last; it never
  cuts `navigate`, the tag or `data`, so a new notice must keep those short (one too large is refused
  by `encrypt` and recorded as a failure).
- **The server posts only to known push services** (2026-11-11, the stage review): `app_push.endpoint_problem`
  checks a subscription's host at subscribe AND before every send (Google, Mozilla, Apple, Microsoft,
  `.invalid`, plus `notify.app.push_hosts`; never an IP, `localhost` or a numeric host). Without it,
  anyone who reaches `/api/push/subscribe` makes the server POST wherever they like. Never repeat a
  push service's response body in a route, a row or the Log: status and host only.
- **The permission is asked first thing in the tap handler** (2026-11-10, `pushOn`): an `await`
  before `Notification.requestPermission()` makes iOS refuse it.
- **Notification buttons use the reminder's token links, which stay behind the sign-in**
  (2026-11-10): never add `/r/*` or `/sw.js` to an Access bypass; a button that gets a redirect, an
  error or no network opens the task page.
- **A device's links are built on its own origin** (2026-11-10, `push_subscriptions.origin`), so the
  dev instance's test notifications open the dev instance.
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
- **One thread per task for a Review card and an opened task; one turn per thread** (2026-11-11; 409): the
  page runs one turn at a time and gives the text back when it cannot send.
- **A new text box in the page needs `isDraftBox`** (2026-11-11; `DRAFT_BOXES` or the `ed-…-<id>` /
  `step-line-<id>` forms), a `draft` entry and its `typingNow` count; a box that can close with its text kept
  counts only while drawn, or a closed one keeps every return from reloading the lists.
- **On a phone one thing at the bottom** (2026-11-11: tray, short bar, pinned bars, the round button;
  `body.fab-on`), and `body.kb-open` hides them all while a box has focus; a new bottom bar must join both rules.
  Two exceptions: the short bar while its own date box has focus, and Review's decisions while `#rv-note` has it
  (`body.kb-note`, set on focusin and cleared with kb-open 300 ms after the blur, so the tap that blurred the note lands on Done).
- **The `who` field writes `counterpart` or `waiting_on`** (2026-11-11), never both.
- **One card per unordered pair, ever** (2026-11-11): every stage 7 writer goes through `suggestions.suggest_pair`
  (`why_not`); `relations.suggest` is kind-level and is for the import only. A pair the owner dismissed, linked or
  unlinked is never suggested again.
- **Two Canvas rows are twins only when their names are one item's** (2026-11-11), and a row with several twin
  candidates keeps the one it shares a title word with, or none; a course week (Quiz 5, Discussion 5) is three items.
- **The daily cap lives in `relations.annotate`** (`shown_ids`, 2026-11-11): Review, badges, the brief and `task_get`
  read the same day's set; only `suggestions.session` writes it; a `filing` suggestion is exempt. A new reader of
  suggestions goes through `annotate`, never `pending_suggestions`, unless it judges them.
- **A suggestion's `why` never quotes task text** (2026-11-11): the owner's text may say "blocked".
- **A recording's stated link rides in its batch; a re-synced recording never re-adds a link for a pair with any
  `relations` row** (2026-11-11), and its inferred links are cards.
- **`filing` evidence is not the planner's and not a Review decision's** (2026-11-11), like `mail_new` and `link_suggestion`.
- **`follow_thread` is a batch op whose undo deletes the `links` row it added** (2026-11-11); connectors cannot send it.
  A chat reply's `link_thread` is a proposal like the others (polish 2026-11-11): the page stages it as `follow_thread`
  with the run's newest seen message time as `at` (`mcp_server.seen_threads`), so nothing is linked before Apply; a chat
  create's cited threads ride in its batch (`chat._follows`), never `add_link` after it.
- **`claude.filing.enabled` is not in `PAID_SWITCHES`** (2026-11-11): that tuple builds `OLD_DEFAULTS`; a new paid
  switch that did not exist before 2026-11-10 stays out of it and gets its own default test.
- **A filing run is dequeued before it runs** (2026-11-11): a failed one is logged and not retried; `file-task` runs
  it again by hand.
- **Every subcommand but `effective`, `links-check`, `aloud-report`, `view`, `stats`, `assistant`, `lookup-check` and `handoff-check` runs `init_db`, so migrates** (review 2026-11-11; `view` 2026-11-22; `stats` 2026-11-26, task stats 1s, through `_open_reading` and `_not_migrated` as `view`, `tests/test_stats_surfaces.py::test_the_command_reads_only_and_never_migrates`; `assistant` 2026-11-23, which opens the file read and write but never runs `init_db` and refuses a file this code has not migrated, `__main__._not_migrated`; `lookup-check` 2026-11-24, which opens no database; `handoff-check` 2026-11-24 (stage 5), which opened no database then and since hand-off approval, 2026-11-25, reads the folders through a `mode=ro` connection and still never migrates, `tests/test_handoff_send.py::test_handoff_check_prints_one_line_each`; `source-check` 2026-11-24 DOES migrate, as `mail-check` does): never run one from a new checkout against the live database while the old service is up (SETUP §18).
- **A run kind's budget, timeout and model default to `runner.BUDGETS_USD` / `TIMEOUTS_S` / `MODELS`** (2026-11-11), the example's values (a test pins them): a new run kind needs a line in all three and in the example.
- **Where Claude cannot run, ripples and filing wait quietly** (2026-11-11; on by default, so a new person's machine
  may have no `claude` program or no login): `runner.unavailable` tells those two causes from a run's own failure;
  `runner.note_unavailable` keeps `state.claude.unavailable` for Settings → Claude's sentence and lets one failed
  row a day per kind into the Log; the ripple group is set aside (the scheduler backs off an hour, no second row)
  and the filing queue is emptied. The next run that succeeds clears the note.
- **The Review count is `review_queue`'s, and it reads only** (2026-11-11): a new place that shows how many items wait on
  Review uses `review_queue` (`count` for a push, `undecided_count` for the tab), never its own `build_review_queue` call.
  Opening Review is a write (`POST /api/review/pass`: the day's suggestion session, the pass, the offered stamp), so it is
  never called for a number either.
- **The tray is on the server** (2026-11-19, `factotum/tray.py`): the page's `staged` Map is a mirror; every write site ends
  in `syncTray()`, and only `carryOldTray` reads `localStorage['factotum.staged']`. Nothing caches or sends before `trayBoot`
  has read `factotum.tray` (review 2026-11-19: a return before load() overwrote the unsent changes the cache kept), and what is
  still to send is worked out against the base with the acknowledged ops laid over it, never the old base less what was sent
  (a change taken back while its send was in flight came back with the answer). `tests/test_tray_page.py` runs the mirror in node.
- **An item is decided when a tray row `decides` it, and only the server says which** (2026-11-19, `tray.decides_of`): the
  routes drop a `decides` the page sends. A digit tray key is a task's decision only for done, drop, keep, reopen or a set of
  `snoozed_until`; Pin and Long-term are `<id>:top` and `<id>:lt` on every tab, and the carry moves an old bare-key one there.
- **A decision on a Review item is `review_decide.plan`** (2026-11-19): a new button, key, conversation path or tool that
  decides goes through it (`stage`, `POST /api/review/decide`, the page's `decideOn`) and never stages an op alone. Since
  2026-11-20 every press on Review does (`reviewRun`); due and remind still stage through the page's own forms, beside the decision.
  `prop` and `also` (`FROM_CHAT_ARGS`) come only from a stored proposal, never from a caller, and a proposal the server marked
  applied is refused (`stored_proposal`).
- **Every tray write starts with `db.begin_write` and reads after it** (2026-11-19): `BEGIN IMMEDIATE`, so the API's
  connection, the connector's writer and the stdio server take turns; `commit_lock` covers only the API's own requests. A
  tray route rolls back on every exception it does not answer (review 2026-11-19: a reminder's `repeat` sent as an object
  raised TypeError after the lock was taken and left the shared connection inside the transaction, which would have made
  every scheduler write fail with "database is locked").
- **`tray.apply` deletes the rows in the batch's transaction** (2026-11-19): both or neither; `batches.apply` commits even
  when every change was skipped, so the rows go then too. A row written after the revision the caller saw refuses the Apply.
- **Review's day is `review_queue.today(cfg)`** (2026-11-19): the date where the owner is, for every Review route, the rule,
  the finish stamp and Create on a card; never `date.today()`.
- **A card's Create ref is `card<eid>`** (2026-11-19, `review_cards.card_changes`): two cards created in one batch never
  share a ref; `tray.apply` finds the new task with `res["refs"]["card<eid>"]`.
- **The tab's number is `review_queue.undecided_count`, the icon's push number still `review_queue.count`** (2026-11-19): the
  tab leaves out what the tray decides; until an Apply the two may differ. On Review the tab reads the pass's `counts.left`,
  which is `undecided_count` too (2026-11-20); the review nudge keeps `review_queue.count` and the lifecycle's order, so its
  three names may not be the pass's first three. `undecided_count` still counts an *answered* item as undecided.
- **`app_badge` is a top-level integer in the declarative payload, never inside `notification`** (2026-11-11):
  WebKit moved it out in 2025; a nested one crashed an update path. A wrong type makes Safari hand the push to
  the worker, which still shows it.
- **The count only rides on pushes that are sent anyway** (2026-11-11; `app_push.with_badge` in `send_all` and
  `send_test`): never send a push to move the number; every push must show a notification.
- **`notify.app.badge` is on when absent** (2026-11-11): it costs nothing and sends nothing, so it is not a paid
  or mailing switch and not in `PAID_SWITCHES`.
- **`/new` is replaced by `/` once New task is open** (2026-11-11); a sign-out keeps `/new` for the reload. A new
  page address that is not a tab goes in `api.SHORTCUT_PATHS` and `parseAddress`.
- **iOS ignores manifest `shortcuts`, and Chromium re-reads an installed app's manifest lazily** (2026-11-11): a
  changed shortcut may need a reinstall to show.
- **`GET /api/review` reads only** (2026-11-20): the whole queue in Review's order (`review_queue.items`, `order_key`), decided
  items listed; `exclude`, `cap` and `total` stay for a page loaded before the change. The day's link suggestions are written by a
  pass's begin and asked again by every resume (`suggestions.session` tops the set up), and the offered stamp when an item comes in
  front. Never make a read write again: the page's follow polls every 3 s.
- **A walk holds keys and order, never what an item says or what was decided** (2026-11-20, `review_pass`; since 2026-11-23 the
  engine's, `walk.py`, in `walks` / `walk_items`): every read builds the items from the kind's `source` (Review's `review_queue.items`)
  and the states from the tray's `decides` (the kind's `state`); a read never writes (what it finds changed, an arrival, is persisted
  by the next write). Every walk write starts with `db.begin_write`, reads after it, never commits and is compare-and-set on `rev`; a
  pass route rolls back on every exception it does not answer, as the tray's do.
- **Every relative move names the item it moves from** (2026-11-20; `walk.move`'s `from_key` since 2026-11-23): `next` and `back` carry `from`; a cursor elsewhere answers
  `moved: false` and moves nothing. The page sends moves through the tray's queue (`tray.busy`) behind the decisions pressed
  before them (review 2026-11-20: a Next on the item a Keep drew at the click reached the server first and was lost).
- **Only a decision moves on from an item that was settled already** (2026-11-20, `review_pass._decision`; since 2026-11-23 REVIEW's
  `moves_on` and `steps`, applied by `walk.decide`): on an undecided item
  in front, anything that settles it moves on; on one reached with Back, Pin, Long-term or an answer stay on it (they moved on, and
  the next key landed on the next task). The page draws the next item at the click only for a decision (`passAhead`).
- **After an Apply or an Undo on Review the page reads the pass with GET, never POST** (2026-11-20, `passReread`): a POST would
  begin a new pass over one the Apply just ended `applied`. An Undo of that Apply clears the "nothing left" screen.
- **`tray.apply` tells the pass what it applied inside a savepoint** (2026-11-20, `tray._after_apply`, through `review_pass.after_apply`,
  which is `walk.after_apply` with `kinds=("review",)` since 2026-11-23): the batch has committed by
  then, so a failure there, or a write lock it cannot take, skips the follow-up and never fails the Apply.
- **A Review note belongs to its item** (2026-11-20, `ui.rvNotes`): it counts as typed only while its item is in front with the box
  drawn (`rvNoteNow`), and a decision takes only its own item's note.
- **Review's pass is the walk of kind `review`; `review_pass` is its kind and its facade** (2026-11-23, `review_pass.REVIEW`,
  `walk.KINDS["review"]`): every caller outside `walk.py` and `review_pass.py` (the routes, `review_mcp`, `tray`, `aloud.session`,
  `aloud.turns`) calls the facade, whose names, signatures, error texts and View are the old pass's, because tests monkeypatch it and
  the parity harness swaps it; the only exceptions are three reads that call the engine (`review_mcp._waiting` → `walk.started_at`,
  `review_mcp._arrived` → `walk.arrived`, `turns.group_ids` → `walk.members`), each with its frozen twin in
  `tests/frozen/raw_reads_00c6c5a.py`. `live` and `_row` return the whole `walks` row, its new columns too (Ruling 5): no route or tool
  sends the row out whole, and the golden test would show a new key. A change to Review goes in its kind's hooks or the facade, not
  in the engine. A session's own walks (`list`, `one`, since 2026-11-23) are not Review's: `focus`, `session_walks`, `aloud.assist`,
  `mcp_server`, `review_mcp`'s Assist branches and the `/api/assistant/*` routes call `walk` for them directly, and only for a session
  whose `walks_open` is 1 or whose mode is `assist` (below).
- **`walk.py` imports no Review module, and a hook looks its callee up when called** (2026-11-23,
  `tests/test_walk_engine.py::test_the_engine_imports_none_of_reviews_modules`, `test_reviews_hooks_look_their_callees_up_when_called`):
  never `review_queue`, `review_pass`, `suggestions`, `recommend` or `lifecycle`, no `importlib` or `__import__` (it takes
  `review_decide`'s three exceptions, the tray and the definitions). Each of REVIEW's hooks is a lambda that names its callee at call
  time, so a monkeypatch of `review_queue.items` or `_stage` is reached; a function object bound at registration would be skipped
  silently. The engine has no words of its own: `walk.register` refuses a kind whose `words` lack one of `WORDS_NEEDED`
  (`GROUP_WORDS_NEEDED` too with groups) and a second kind under a taken name. No keys, a key twice or more than `MAX_ITEMS` at a
  session begin, and a regroup on a kind without groups, are `ValueError`, a caller's bug, whose text a route that catches
  `ValueError` would show as a 400: a route checks its input before it calls the engine. `Kind.ends` is what a caller may end a walk
  with; the engine's own ends are always written. The public `walk.persist` takes the write lock and reads the walk by id (a row passed
  in only names it), raising `Stale` on a lost compare-and-set; Review's resume uses the private `_persist` (one read, a lost save
  dropped, as the old pass did).
- **`cursor_rev` rises only when the item in front or the state changes** (2026-11-23, `walk._Write.save`,
  `tests/test_walk_engine.py::test_cursor_rev_rises_only_when_the_cursor_or_the_state_changes`): in the same UPDATE as `rev + 1`,
  exactly when the saved (state, cursor_key) differs from the row read inside the write, while `rev` rises on every save. Stage 2's
  focus token reads it and nothing in stage 1 does, so a write that sets the state or the cursor outside `_Write.save` breaks it
  without a sound.
- **Migration 3 kept every pass id** (2026-11-23, `db._migration_3`): `walks.id` is the old `review_passes.id` and its sequence
  continues the old one, so `aloud_sessions.pass_id`, a `review` batch's `cause.pass` and the review tools' confirm token's `pass`
  (`state.review.confirm`) name walks. Never renumber a walk; a new reference to Review's pass stores the walk id. The migration copies
  by column name into empty tables and refuses tables that hold rows (a start then fails loudly).
- **The frozen pass and the golden file are never edited** (2026-11-23, Ruling 4; `tests/frozen/review_pass_00c6c5a.py`,
  `review_pass_tables_00c6c5a.sql`, `raw_reads_00c6c5a.py`, `tests/golden/review_walk.json`; `tests/review_parity.py`,
  `tests/test_review_walk_parity.py`): the golden test holds every answer of a fixed script (the page's routes, the seven review tools
  as the connector and the skill, typed Review aloud turns, with the tables each step left) to what 00c6c5a gave, and the
  differential drives the frozen pass on the old tables beside today's on today's (`FACTOTUM_PARITY_SEEDS` raises its 12 seeds). A
  change to Review's answers is a new recording made deliberately in the stage that changes them, as a step of that stage's plan
  (`FACTOTUM_RECORD_GOLDEN=1`; `record_golden` refuses unless `factotum/` is unchanged from the base it names), never to make a test
  pass. What a later change can break silently: `as_old` swaps by identity every name a loaded factotum module binds to the live
  module or to one of its functions, and the three raw reads; the tripwire replaces the code of every function of the live
  `review_pass` and every public function of `factotum.walk`, but not closures, partials or private walk functions, so a call that
  escapes `as_old` through one of those is not caught; a returned pass or item row is compared under the old column names only
  (Ruling 5); the clock is replaced only where a loaded factotum module binds the names `datetime` and `date`, so a new clock read
  on Review's path uses those names; and `LoseRace` forces a lost compare-and-set by bumping `rev` right after the first statement
  inside a write that reads `walks`, so a write's first read of `walks` must be the row it later compares, or the differential gives a
  loud false alarm.
- **Keep does not answer a suggested link** (2026-11-20): a task on Review for a link suggestion that is kept comes back after the
  Apply, undecided, and a pass with one never ends `applied`. Judging the suggestion on Keep would drop it for good (a judged pair is
  never suggested again), so that is the owner's call, not a builder's.

- **A recommendation never stages anything; only `rec` does, and `rec` names what was shown** (2026-11-20, review of the second half):
  the page and the connector send `args.steps` (the recommendation's steps as drawn or said; on a group also `members`, the tasks
  shown undecided), and `review_pass.decide` stages only when the recommendation worked out at the press is that one, else `Stale`
  (409 with the pass): evidence that arrived after the View turned one `a`, or a spoken yes, into a Drop nobody saw. A `rec`
  without steps is refused. A new fixed text of a recommendation goes in `recommend.TEXTS` (the forbidden-words test reads it).
- **No close is suggested on a proposal, nor on a risky task** (2026-11-20): a done or drop proposal reaches Review only when nothing
  proved it (`planner.apply` applies the proven ones; a Slack mention never proves), so `recommend` gives none and says so
  (`rec_held`, "nothing Factotum read proves it"); `review_queue.risky_close`'s four reasons hold back every other close. A suggested
  link beside a reason the rule answers with nothing (fading, slipped, back, Later over, mail or Slack to read) is the link alone,
  and the item stays in front after it (`recRun` draws the next only when the link was all it was here for). The owner was not
  asked about the close rule yet: it reverses design rule 4.
- **`review.recommend` and `review.group_alike` are on when absent, free, and in neither `PAID_SWITCHES` nor `ON_WHEN_NEW`** (2026-11-20):
  they send nothing and run nothing paid, so `effective --as-before` does not change; each has its `SETTINGS_KEYS`, `DEFAULTS`,
  control, example, starter and fixture lines.
- **A group key never reaches the tray or the rule** (2026-11-20): `review_decide.parse_item_key` refuses `g:`; Keep all is one Keep row
  per undecided member, each deciding `t:<id>` and taken back alone; `review_pass._stage_many` is the one place several options are
  planned against a tray that accumulates (Keep all, `rec`), in one `tray.write`. A note on a group is refused (it belongs to one task).
- **A pass groups only when it begins and when items arrive** (2026-11-20; since 2026-11-23 `walk.plan`'s `form`, REVIEW's `groups`, and
  a kind without `groups` never groups): `review.group_alike` off stops new groups and leaves a live
  pass's groups as they are; a member that is no longer groupable leaves by itself, right after the group; a group left with one
  member is that task in its place (the cursor follows); `members_json` holds task ids, so a member's "decided after an Apply" is the
  group's `done_batch_id`. An arrival from a recording already grouped makes a `…:2` group or comes alone; it never joins the first.
- **Anything `spoken` returns passes `tests/test_spoken.py`'s checks, and a new fixed sentence goes in `spoken.TEMPLATES`** (2026-11-20):
  `spoken` is pure and built from the View's entry only; the names it needs are read once by `review_pass._speak` (`spoken.wants`
  lists them, task names included); `more.number` is the only place a task number is said. Text others wrote goes through `flat`,
  `subject`, `person` (an address-only sender is "someone"), is said inside “…” with its own quote marks taken out, and is named in
  `from_others` (`say` too when it holds some) for stage 3 to mark as data. The forbidden-word rule drops only others' sentences; the
  owner's names and the templates are said as written (review 2026-11-20: a task named "… blocked" was said as nothing).
- **The settle guard holds every control inside a Review card** (2026-11-20, `rvSettles`): for 400 ms after a new item comes in front a
  press there is dropped, except the moves, the list and "Show how it would be read"; a new control in the card is held by it unless
  its option joins `RV_FREE` (a double click on Keep landed on a group member's Drop drawn at the first click).
- **"Show how it would be read" is per browser** (`localStorage['factotum.rvsay']`, read and written inside `try`), and the page writes no
  words of its own there: it draws the server's `say`, basis and question.

- **A review tool is a thin wrapper, and every word it returns for speaking is the server's** (2026-11-20, stage 3): a new fixed
  sentence goes in `review_mcp.SAID` (or `GUIDE`, `DATA`, `DESC`; the forbidden-words test reads them all), every string passes
  `review_mcp.speakable`, an answer stays under `REVIEW_BUDGET` (4000) through `_fit`, and an answer that carries a stranger's words
  (an item's `from_others`, a card's name, `elsewhere`, a list) carries `data`. The review tools are `skill_only`: no chat turn has them.
- **A review tool writes in one transaction on a writer of its own** (2026-11-20): `_tx` (`db.begin_write` first, rollback and close on
  any error, an open BEGIN IMMEDIATE would lock the scheduler out); never the API's shared connection, never under `commit_lock`; the
  tools' `ctx.conn` stays `query_only`. `review_apply` manages its writer by hand because `tray.apply` commits inside.
- **A spoken decision names its item and the server decides what was read** (2026-11-20): `ref` is required, `from` on a relative move;
  `review_pass.seen` keeps per driver (`drivers_json`) the tray revision, the decided items, the cursor and `said`, every item read out
  with the suggested answer it carried (newest `SAID_KEPT`, 40). `rec` stages those steps, never the ones worked out at the press (read
  again when they differ), and a decision on an item this driver never read out is read back and asked first, even when the screen
  brought it in front (review 2026-11-20). Every connector session shares the driver `connector`.
- **A risky spoken step asks first through one single-use token** (2026-11-20, `review_mcp._ask`, `_confirm_ask`, `_confirm_take`):
  `state.review.confirm`, bound to the pass, the ref, the decision, the resolved Later day, the exceptions, the extras and the tray's
  revision; ten minutes; a new question replaces the old; anything else asks again. A token cannot stop a model that calls twice
  without asking; it guarantees the question reached it.
- **`review_apply` is two calls bound to the tray's revision** (2026-11-20): the first writes nothing and reads back; the second runs
  `tray.apply(seen_rev=…)` with source `review` and cause `{kind: review, pass, applied_by}` (`staged_by` added by the tray). It never
  applies `stage_changes` proposals (the owner's banner), and for the connector and the skill exists only in apply mode, on both
  servers; the owner's own word in Review aloud (source `said`, a hand) applies in either mode (SPEC §13). The page knows a spoken Apply from
  `/api/review/pass/now`'s `last_apply`.
- **A spoken Apply is a direct write for the two bounds on direct writes** (security review 2026-11-20, the owner agreed; the design
  had it outside both): nobody taps Apply on it either. Its rows count toward `server.mcp_apply_hourly_cap` with `apply_changes`'
  (`mcp_server.direct_used`, one count for both, in `changes` rows; `review_mcp._under_cap` refuses before the question what is
  certain already, and the yes is held to the rows the batch really writes: `tray.apply(max_rows=…)` → `batches.apply` counts them
  before its commit and raises `batches.TooMany` with nothing written, since a staged row may write several, a Done four; over the
  cap the answer is "apply these on the screen" and the tray is kept). And an address it put on a task is not in
  `known_recipients` when the tray held a row a skill or connector staged (`mcp_server._spoken_applies`: a card from a stranger's
  mail carries the stranger's address, and "create it" then "apply" are two tool calls). A tray the owner applied on the screen, or
  staged wholly by hand and applied by speech, is the owner's. Both read `cause.applied_by` / `staged_by`: a new way to apply
  without a tap must set them.
- **A spoken undo takes back the whole answer** (review 2026-11-20, `review_mcp._beside_with`): without a ref, every item the newest tray
  write decided (one write is one answer: Keep all); with it, the rows staged beside in the same write (a yes's link, the planner's
  change, its judge `applied`) go too, and so on a changed mind. What the owner staged in a write of its own stays. The page's Take back
  is unchanged: its tray shows those rows.
- **A spoken day is `dates.resolve_spoken`, never `resolve_when`** (2026-11-20): it reads what the add line reads and more; "next
  <weekday>" is that weekday of next week (review 2026-11-20; `resolve_when` keeps its own reading for the add line), "this <weekday>" on
  that day is today. A reminder by speech is `YYYY-MM-DDTHH:MM`, no offset, after the owner's now, within a year (`_remind_at`).
- **`elsewhere` says only what the screen did** (2026-11-20): rows of origin `page` or `carry` newer than the driver's stored revision
  (one this client decided and the screen changed too), decisions taken back, an Apply, the cursor moved there; another connector or
  skill session's work is not said. `review_status` reads only, so its `elsewhere` repeats until a turn that writes calls `seen`.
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

- **`factotum/speech/worker.py` runs under the speech environment's Python, not Factotum's** (2026-11-21): the standard library at its top, never
  `factotum.*`, stdout for protocol lines only (fd 1 is pointed at stderr before anything loads); a test reads its imports. The suite runs it with
  `--engine silent` and never needs a GPU, a speech package or an audio device.
- **The speech worker gets no secrets** (2026-11-21): `speech.worker_env` builds its environment (`PATH`, `HOME`, `ENV_SET`), nothing is inherited.
- **`speech.Voice` bounds every wait and kills the group** (2026-11-21): the worker starts in its own process group and a kill hits the group; a pipe
  whose reader thread is still blocked is never closed (a child of the worker holding its stderr made a 1 s timeout take 8 s). `last_error` is for
  worker-level failures only; an error the worker answered for one request is `speech.Refused` and leaves it alone.
- **The worker prefers the full model on the CPU** (2026-11-21; measured 2026-11-20 in the installed environment): fp32 at 6 threads took 0.6 s for twelve
  words, int8 2.4 s under the GPU build of onnxruntime, so int8 is used only when the fp32 file is missing. It speaks one throwaway sentence before it says ready.
- **The reading voice object is built once per service start** (2026-11-21) from the file-only `speech.*` keys (`home`, `python`, `models`, `device`,
  `cpu_threads`, `idle_s`): changing one needs a restart. `speech.voice` (which voice) is a Settings key, read at every speak.
- **A clip id is the hash of the reading voice and the text; the page sends item keys and fixed-sentence names, never words to speak** (2026-11-21,
  `clips.parts`, `session.SAID`): every sentence comes from the server's `spoken` through `review_mcp.speakable`. A long `say` is cleaned with a wide cap
  and split into sentences before any piece is capped at 600 characters.
- **A worker-level failure fails every clip still queued at once** (2026-11-21, `Clips(is_fatal=…)`, `api._worker_failed`), so the next request starts a fresh
  worker; a stop that leaves nothing live drops the queued clips (`Clips.clear_queue`).
- **"Read out" for the driver `aloud` means the item's `say` was heard to the end or the owner cut it short with a press** (2026-11-21): the page says so once
  per item (`POST /api/aloud/said`); `aloud_sessions.items_read` is exact per session through `aloud_read (session_id, key)` (the pass's `said` record keeps
  only the newest 40).
- **After a 409 for a session that is not live, the rollback has happened first** (2026-11-21): `session.touch` and `said` raise `NotLive` after
  `BEGIN IMMEDIATE` on the shared connection, inside `api._aloud_write`, which rolls back under `commit_lock` and re-raises; `_not_live` only answers
  (a rollback there, outside the lock, would throw away another request's transaction).
- **`said` and speak never build an item's entry inside a write transaction** (fix pass 2026-11-21): the entry is the whole queue, a tray read and the
  spoken sentences, and the page posts `said` at the press, just before the decision. speak touches and commits, then builds it; `session.said` writes
  twice through the `write` context it is given (the route's `_aloud_write`: `commit_lock`, commit, rollback), the entry built between, and the second
  write checks the session again. `commit_lock` is held only round each short write.
- **The reading voices are listed from the voices file, with no worker** (fix pass 2026-11-21, `speech.voice_names`): `voices-v1.0.bin` is a zip of
  `<name>.npy`; a missing or unreadable file, or one that is not a zip, is `[]` and `GET /api/aloud/voices` says why. Asking the worker loaded the model
  (about 1.2 GB of GPU memory for five minutes) on every visit to Settings with the feature off. Only Play, a session start and a clip start the worker.
- **`GET /api/aloud`'s `ready` and `why` are static; a worker failure is `error`** (fix pass 2026-11-21): `ready` is the switch and what is installed
  (`session.ready`), and the start button is drawn whenever it is true; `voice.last_error` is `error`, shown under the switch in Settings. A start warms
  the worker, so pressing Review aloud is the retry; after a failed start or a 503 the page reads `GET /api/aloud` again.
- **A `review` batch names who applied it; one that does not counts toward the hourly cap** (2026-11-21): `create_suggestion` and the tray's Apply write
  `cause={"applied_by": "page"}`; `mcp_server.HAND_APPLIED` is `page`, `said`; anything else, or no `applied_by`, counts in `direct_used`, and
  `_spoken_applies` distrusts it unless its tray was staged wholly by hand. A new path that writes a `review` batch names its `applied_by`.
- **`mcp_server.Context.driver` is who walks the pass, `source` is what is written on a row** (2026-11-21): for the connector and the skill they are the
  same; an aloud session is driver `aloud`. `review_mcp.SCREEN` is `page`, `carry`, `said`; `review_pass._speaking_look` does not count `aloud`.
- **Only a ripple's batch marks a task "updated by a linked task"** (2026-11-21): `relations.annotate` reads `b.source = 'ripple'`, not every batch with a
  cause (tray Applies have written a cause since 2026-11-19 and were setting the marker wrongly; three open tasks on the live system had it).
- **A service start ends the live aloud session** (2026-11-21, `session.end_live(conn, "restart")` in `create_app`): so does a second `serve` on the same
  database. The speech worker under the service is not a Claude run: a restart with one running loses nothing but the session.
- **The aloud bar and `<audio>` live outside `#panel`** (2026-11-21): the session never makes `typingNow()` true; a new item in front reaches it only
  through `aloudFront` in `wire()`, a press only through `aloudPress` in the capture listeners (before the settle guard). The checkpoint is keyed
  `checkpoint:<key>` in `rp.drawing`, so the item after "Keep going" counts as a new item in front (it is read, the settle guard restarts, the page scrolls up).

- **The matcher takes whole utterances only, and an option's words only from a fixed template or the synonym tables** (2026-11-21, `aloud/match.py`
  `match`, `tests/test_aloud_match.py`): what a stranger wrote (a card's name, a mail) must never become a command, and a part of a sentence is not
  an answer. A new option is sayable only when its `o_` template is in `spoken.TEMPLATES` (`TEMPLATE_WORDS`) or it has a line in `SYNONYMS` /
  `PHRASES`, else the owner can only tap it. The direction of Pin / Long-term is the one he SAID and nothing matches when the item offers the other;
  a Later's day must be one `dates.resolve_spoken` reads, else it is not a Later (it was staged for a day nobody could read); `normalise` turns
  hyphens into spaces and "well" is not a filler. Outside a question only `YES_PLAIN` is a yes: "ok" / "right" / "sure" taking the suggested answer
  would stage a Drop from a murmur, so a soft word is a yes inside a question when typed or tapped and at the checkpoint, noise otherwise.
- **A matched answer acts only through `review_mcp`'s functions on the turn's own connections** (2026-11-21, `turns.context`, `review_mcp._begin`):
  never the API's shared connection, and every write start in `review_mcp` goes through `_begin` so `Context.guard` runs; a bare `db.begin_write` there
  would let a turn the owner's hand overtook write anyway. `guard`, `confirm_key` and `reads_out` are settable only by `turns.context`; the connector
  and the stdio server never pass them (`tests/test_aloud_turns.py`, `tests/test_stage3_review_tools.py`).
- **A turn names the item drawn in front and a sequence number, and a press counts on the session** (2026-11-21, `session.open_turn`, `guard`,
  `pressed`): a decision, a move, a group's answer or the tray's Apply, from any device, adds one to `aloud_sessions.presses` and a turn that began
  before it and has not written is dropped. A new route that decides or moves calls `aloud_session.pressed(conn)` inside its own transaction, before its
  commit; `pressed` never fails a route (a savepoint, a note on stderr) and does nothing with no live session. `guard` only reads: it checks the
  session is live, the presses, then the stored front, and on a mismatch the front as the View would draw it (`front_seen`, `seen_front`); a pass
  cursor the stored row has not caught up with was dropping good turns. A press after a turn's write is not undone: the tap changes the decision.
- **A question is stored only if no press landed, and its token is deleted only when it is that question's** (2026-11-21, `session.close_turn(presses=)`
  returns whether it stored, `_drop_token`): a press that lands while a turn is being heard must not leave a question standing for the old item,
  and a new question's token must not be deleted by an old turn's cleanup. The question is on the session row (`question_json`) and its token under
  `state.review.confirm.aloud` (`session.CONFIRM_KEY`, which reuses `review_mcp`'s single-use, ten-minute, revision-bound token); neither leaves
  the server: the say answer carries only `{seq, ask}`.
- **A spoken yes must be a plain yes heard clearly; typed and tapped answers take any yes word** (2026-11-21, `turns._sure_yes`, `LOW_LOGPROB`): a
  spoken `YES_PLAIN` at or above `LOW_LOGPROB` (-1.0) answers the question, else the question is kept and asked again (`how = "asked"`, `what =
  "again"`); a spoken no always counts. `LOW_LOGPROB` decides two things and nothing else reads the ear's score: whether a spoken yes counts
  (`_sure_yes`) and whether a close is asked first ("Did you say …? Yes or no?"). A typed answer counts the item on the screen as read out, after the match and only for a match that acts on the item
  (`_typed_read`); a voice turn never does, the page's `POST /api/aloud/said` is its only record (`aloud.keyRead`).
- **The ear gets no hint words, is always behind the voice gate, and `no_speech_prob` is not used** (2026-11-21, `speech/worker.py` `load_whisper`,
  `docs/superpowers/research/2026-11-20-review-aloud/speech.md` §4): hints made noise come back as the card's words, without the gate silence came
  back as "thank you", and turbo's no-speech score is always 0.0. `speech-check` exits 1 on those mishears (nothing heard in the voice's clip, words
  in a second of silence). The ear and the voice are two worker processes (`speech.Worker`), so a hear never waits behind a clip made ahead; neither
  is stopped on a request thread or under `commit_lock` (`_aloud_job`).
- **The say route holds `commit_lock` only to open the turn** (2026-11-21, `api.aloud_say`, `tests/test_aloud_say.py`): never across the ear or `turns.take`,
  which write on their own connections. It never echoes or logs a clip, caps its body (`SayBodyCap`, `SAY_BODY_CAP`) before reading it, and bounds a
  typed line at 300 characters; a tapped answer's reply is text with `id: null` (nothing is spoken after a tap).
- **The detector's files are vendored under a versioned folder, served with a year's cache, never in `api.STAMPED`, never from `/static/vendor`**
  (2026-11-21, `aloud/detector.py`, `tools/vendor_vad.py`): `WebAssembly.instantiateStreaming`, a module script and a worklet each refuse a wrong media
  type, and a stamp would reload the page for 13 MB. A new version is a new folder and a new `detector.py` table (`TARBALLS`, `FILES`) made by the tool;
  the page loads the files only when a session first listens (`aloudVadScript`).
- **No audio is kept; `aloud_turns.heard` is at most 300 characters** (2026-11-21, `turns.HEARD_CAP`, `api.SAY_BODY_CAP`): the clip is heard and dropped;
  the table keeps text, the match and the timings, for tuning. Since 2026-11-21 it is pruned at night (below).
- **`ALOUD_EAR` holds the code defaults; the eight names in `ALOUD_TUNED` are overridden by the file-only `review.aloud.tune.*`** (2026-11-21, stage 5, `factotum/aloud/tune.py`):
  delivered through `GET /api/aloud`'s `tune` and read at the service's start (an edit, a restart and a page reload), the three server ones (`low_logprob`, `min_words`, `echo_guard_ms`) through
  `tune.server`. A default lives in five places (`ALOUD_EAR`, `tune.PAGE` or `tune.SERVER` and `turns`, the three YAML files) and moves in all of them; a test pins them together. A value out of
  its bounds, not a number, not finite or too large for a float is the default (`tune._value` never raises, for anything YAML can hold), and a negative threshold at or above the positive one puts both back (the detector throws on it).
  A key under `review.aloud.tune` that nothing reads is named by `aloud-report` ("Not read:", `tune_not_read` in `--json`; names only, never values). Timers and intervals on the page use `setTimeout` and `performance.now()`, never differences of `Date.now()`.
- **On the page a say's answer counts only while it is still `aloud.sayReq`; the turn counter never restarts within a page load** (2026-11-21,
  `aloudSend`, `aloudEnd`, `tests/test_aloud_page.py`): an older session's late 409 or answer must not end or redraw the new one, and a reused number
  would collide with `UNIQUE (session_id, seq)`. `aloudEnd` clears everything of a session (the question, the note, the lead, what comes next, the
  fetch). The question is dropped only by a press the server also counts (`ALOUD_NOT_PRESS`, `ALOUD_PRESS_KEYS`). **Never put code after a `//` comment
  on a line in `app.js`**: a fix once turned six assignments into comment text and the page still loaded (the test pins it).
- **Half-duplex: the detector never runs while a clip plays** (2026-11-21, `aloudDeaf`, `ALOUD_EAR.echoTailMs`): the reading voice would be heard as
  the owner. The microphone is asked inside the start tap (an `await` before it makes iOS refuse) and closed when the session is not live or the page
  has been hidden `hiddenCloseMs` (a minute); a refused or missing microphone leaves stage 2's reading and waiting, with the typed box.
- **The suite never finds the real speech install** (2026-11-21, `tests/conftest.py::_no_real_speech` points `speech.HOME` at a temp folder): a test that
  needs the ear uses the `silent` engine's scripted ear (`b"SCRIPT:"` + JSON in the PCM), so no GPU, model or network is needed.
- **`aloud_turns` is pruned at night, only for ended sessions, never under 31 days** (2026-11-21, `report.prune` in the nightly expire job, `review.aloud.turns_keep_days`, file-only, 90, 0 = never): Log → Usage's sessions table reads
  at most 30 days of it, and a live session's turns are never touched. The prune is committed at once, before `lifecycle.expire` reads the open tasks (`report.prune` itself does not commit). `aloud-report` reads only and never migrates, as `links-check` does;
  it prints heard text for unmatched turns only, and with no database file it says so in one stderr line and exits 2 (it never creates one).
- **A warm start spawns the process and writes no `runs` row; it was not measured to be free** (2026-11-21, `Assistant.warm`): at most a fraction of a cent a session (a first turn cost $0.0140 warm against $0.0170 cold), and
  the figure "a start makes no model call" does not follow from the rows (a process's first `total_cost_usd` equals its `model_usage_since_last_result` by construction), so never write "free". It follows `review.aloud.sentences`; there is
  no second switch. It puts its nonce on the row only while the row still holds the one read before (`set_nonce_for(expect=)`), stores the process only when nothing ended or replaced it, and kills what it does not store; a late warm start checks its session is the live one before it takes a stored process out, and a turn of its own session beginning meanwhile is not "busy". A first turn waits
  `WARM_WAIT_S` (5 s) for one in flight, cancels it, then waits up to `WARM_CANCEL_WAIT_S` (5 s) more for it to end, so two `claude` processes never run side by side (the worst first wait is 10 s).
- **The keeper only touches** (2026-11-21, `factotum/aloud/keep.py`): it restarts the speech workers' idle clocks every 30 s while the live session did something within `speech.keep_warm_s` and never starts a worker, so a paused session holds the GPU at most
  `keep_warm_s + idle_s` (900 + 300 s by default). It ends when nothing is live or a look fails, on a connection of its own, and is stopped at shutdown; deciding to end and clearing its thread are one lock hold, so a `begin()` just after starts a new keeper.
- **A clip's id covers its format** (2026-11-21, `clips.clip_id(voice, fmt, text)`): a WAV is never served as MP3 after `speech.clip_format` changes; the stored type decides the audio route's media type. `wav` is the default and the answer for anything else; MP3
  stays off until the phone has played it (SETUP §23 checklist 12). The suite never makes an MP3 on a real encoder (the `silent` engine's `SILENT_MP3`). An MP3 the worker refuses to make is made again as WAV for that clip
  (served `audio/wav`, its id still the MP3 one); only when that WAV succeeds does `GET /api/aloud`'s `error` say "MP3 could not be made here, so clips are sent as WAV: …" (`Clips.mp3_error`, cleared by the next MP3 made);
  a WAV retry that fails too is the clip's own failure, and a worker-level failure never falls back.
- **The device switches are browser storage, never Settings keys; with both off the session is stage 4's** (2026-11-21, `ALOUD_DEVICE`, `aloudDevice`): `factotum.aloud.earbud` and `factotum.aloud.sessiontype`, read once at `aloudStart` and inside `try`,
  not in `SETTINGS_KEYS`, no `data-key`, never `settingsDirty`. With both off a whole session makes exactly the calls stage 4 made (`test_both_switches_off_change_nothing`); every refusal in earbud mode lands in a paused state with a sentence that names Resume.
  The media keys exist only in earbud mode (with the microphone open iOS does not deliver them); next dispatches Review's `]` on `document.body`, never on `document`. No key acts on a hidden page
  or behind the sign-in screen (fix pass 2026-11-21, `aloudMediaAction`); Next and Previous act only where a real key would, never with `ui.sheet` or a focused input, select, textarea or contenteditable, so the
  page never counts a press it does not send; play, pause and stop act there too (Ruling 11: the typed box keeps the caret after Enter, and the earbuds must still stop the reply); Previous never while `aloud.hold` (it would cancel a spoken stop); and Resume by a key never opens a session another device holds (Ruling 9: `aloudLost`; a Resume TAP takes over as designed).
  In earbud mode the bar says Your turn, not Listening…, until the detector's start (the stream asked for again) has resolved (`aloud.earWait`, `aloudShown`), and a start after which no frame comes within
  `ALOUD_EAR.noFramesMs` (1.5 s) is `aloudMicAgain` (`aloud.frameT`, set with the session's `micTok`, cleared by a frame, `aloudDeaf` and `aloudMicClose`). With the session-type switch on the type goes back
  to `auto` wherever the microphone is closed for a pause (`aloudPause`'s minute), lost or not opened again; the next listen writes `play-and-record`.
- **The worker ends when its parent goes; the shutdown handler stops both workers** (2026-11-21, `speech/worker.py` `watch_parent`, `api.py` shutdown): the worker compares `os.getppid()` with the pid it read at its start (never with 1) once a second, also in the middle of a
  load or a request. The shutdown handler is best effort (an open reply poll can hold uvicorn past `TimeoutStopSec=20`); `KillMode=control-group` in `deploy/factotum.service` sends the stop to every child anyway. The installed unit is the owner's to refresh (sudo); the running service works without it.
  The shutdown sets `app.state.shutting_down` first, under `aloud_lock`, and `_assistant()` stores no new assistant after it, so a warm job whose thread first runs after the shutdown starts no `claude`.
- **A session's clip that stops without ending pauses the session, and the `pause` the spec fires just before `ended` is not that** (fix pass 2026-11-21, Ruling 6, `aloudWatch`, `aloudStallArm`, `aloudStalled`):
  armed only in `aloudPlayNext` for a session's clip (`fail === aloudFailed && aloud.session`: never Settings' Play, never the unlock's silence), on the element's `playing`, again whenever `timeupdate` shows the clock moved;
  `ALOUD_EAR.stallMs` (8 s) with the clock standing, or a `pause` the page did not cause, sets `ALOUD_MIC.stalled` ("The voice stopped: tap Resume to go on.", never said) and `aloudPause('stalled')`.
  At a clip's natural end the element fires `pause` (with `ended` true) just before `ended`: an `onpause` that does not check `a.ended` would pause every session at every clip's end. Also ignored: another seq
  (every page pause bumps `aloud.seq` first), a state that is not speaking, a hidden page (the ordinary hidden pause), a stale event (`!a.paused`), and in earbud mode a pause while the page reopens or lets go of
  the microphone (`aloud.reopening`, `aloud.letGoing`, held by every stop in `aloudMicLetGo` for `ALOUD_EAR.letGoMs`, 1.5 s, since the event comes after the stop: played once, then the timer judges); after
  it the element keeps no clip (`removeAttribute('src')`), so a system media key's play plays nothing under the Paused bar. Disarmed in `onended` before the next clip is fetched (the gap and a reply's wait never count), in the `failed` closure before
  `fail` or `aloudReplyFailed` (which pauses the element with the SAME seq), and in `aloudEnd`, `aloudUnlock`, `aloudSampleStop` (`aloudUnwatch` nulls `onplaying`, `onpause`, `ontimeupdate`). It is always on and inert in a
  healthy session: `test_both_switches_off_change_nothing` runs the whole session with the element's own events and a 300 ms bound and finds the same calls.
- **The matcher's loose path is one small word, start-only, and never a yes, a no, a day or a Later** (2026-11-21, `match.EAR_LEAD`, `Match.loose`, `_loose_ok`, "keeper" as keep): a spoken loose close is asked first ("Did you say …? Yes or no?") whatever the
  ear's score, a loose keep or stop acts as a plain match, a typed line is never asked. A filler `normalise` takes off goes before the small word ("uh and keep" is a loose keep), never three words; "stop it" and "let's stop" are stop. Measured on 180 synthetic one-word cases: 168 taken (162 the word's own, 4 loose at once, 2 loose and asked first), 12 not, 0 taken as a different answer; no detector default moved.
  A synthetic voice cannot show the owner's voice on his phone: the field checklist (item 5) does.
- **The field page is a static file, not in `api.STAMPED`** (2026-11-21, `factotum/web/aloud-field.html`, `/static/aloud-field.html`): plain HTML with no script and no person's facts, the same items in the same order as SETUP §23 "On the phone" (`tests/test_aloud_field.py`
  pins order, the tuning keys' spelling and the forbidden words); Settings → Review links it with a real path (`aloudFieldHtml`), never a fragment. A change to the checklist is made in both.
- **A stamp slightly in the future is not expired** (2026-11-21, `review_mcp.CLOCK_SLACK_S` = 60, used by `_confirm_take` and `session.question`): on
  this WSL2 machine the wall clock was seen stepping 12.8 s forward for about 150 ms every 5 s, and a question asked in that window read as not yet
  asked, then lapsed. A test that fails once and passes alone may be the clock, not the code. Python measures an interval with
  `time.monotonic()` (`turns.clock`, the echo guard's and the late bound's); the page with `setTimeout` / `performance.now()`, never
  differences of `Date.now()`.
- **A say names the question the page's bar shows, and the server answers that one and no other** (fix pass 2026-11-21, `turns.take` `showing`,
  `aloudSend`): a spoken or typed turn sends `showing` (the question's seq) while the bar draws one; a stored question the turn does not name is
  cleared with its own token before the words are matched, which are then matched as with nothing asked; a tap names it by `question` (else
  lapsed). Words that are nothing (empty, a filler, the app's echo, a soft word with nothing asked) leave it as it is. Before this a "yes" meant
  for the item just read answered an Apply the page had stopped showing (Read again, a pause), and applied the tray. The page's own rules for
  dropping its question stay; a new place that drops or draws a question needs nothing on the server, only that the next say names what is drawn.
- **The app's own last words are its echo, not an answer** (fix pass 2026-11-21, `turns._echoed`, `ECHO_GUARD_MS` = 1500, `ALOUD_EAR.echoTailMs` =
  400): a `pcm` say carries `after_ms` (from the end of the last clip, `aloud.endAt` set only on a clip's `ended`, to the speech's start,
  `aloud.uttAt`) and `tail` (that clip's text, its last 200 characters); a voice turn under the guard whose words are a whole-word suffix of the
  tail (`match.normalise` on both) is `noise` / `echo`, a question kept. `tail` is compared only: never matched, stored or said. A clip cut short
  leaves no tail (`endAt` null), so nothing is dropped as its echo.
- **"On the screen" is said only of rows made there** (fix pass 2026-11-21, `review_mcp.ON_SCREEN` = page, carry): `SCREEN` (with `said`) stays
  what `elsewhere` reports; the read-back counts screen rows only, a change of mind or an undo of a said row uses `replaced` / `undo_said`. The
  connector's and the skill's words for page and carry rows are unchanged (`tests/test_stage3_review_tools.py` pins them). The tools' "start one
  with review_start" never reaches the owner: `turns._answer` says `turns.SAID` `no_review` / `no_undo` for `no_pass` and `ended`.
- **"Which day?" is a question of kind `day`** (fix pass 2026-11-21, `turns._day`, `match.day`): stored on the session row with no token, answered
  only when named by `showing` by a whole utterance `dates.resolve_spoken` reads (a leading until / till / on taken off), on the item it was
  asked about; a no is "Left as it is."; any other match clears it and goes on. The say answer's question is `{seq, ask, kind}` and the page draws
  no Yes / No for `day` (state `listening`, not `asking`); a tap is never sent for it.
- **A turn has a monotonic age, and an overtaken one is never heard** (fix pass 2026-11-21, `turns.SAY_LATE_S` = 20, `turns.clock`, `api._overtaken`):
  the say route notes `turns.clock()` on arrival; the guard drops a turn past the bound as `late` inside any write, and a question a late turn
  would ask is not stored (its token goes). Before the ear is asked the route reads `turn_seq` and `presses` and records `newer` / `pressed`
  without transcribing. `speech.Worker.touch()` restarts a running worker's idle clock (never starts one, never waits on a call) from speak,
  said and say, outside every lock.
- **On the page, the microphone is let go after `hiddenCloseMs` of any pause, at sign-out, and when it is lost** (fix pass 2026-11-21, `aloudPause`'s
  `hideT`, `signedOut`, `aloudMicWatch`, `aloudMicGone`): a track's `ended`, a `mute` lasting `ALOUD_MUTE_MS` (2 s) or a closed context closes it,
  says `ALOUD_MIC.lost` once and pauses (Resume asks again inside its tap); a context not `running` (WebKit's `interrupted` too) is resumed before
  listening and in Resume (`aloudCtxWake`). A new aloud timer or listener is set with the session's token and cleared in `aloudEnd` or
  `aloudMicClose`. While hearing only a press the server counts drops the turn's answer and aborts its say (`aloudLetGo`); the follow still reads
  `/pass/now` while something is typed, for the takeover only (`followCheck(typing)`). After an Apply by word that ended the pass the page reads it
  with GET (`aloudPassOf` → `passReread(true)`). `role="status"` sits on the state word, the stopped reason and the page's own sentence, never on
  `#aloud` (the typed form and the clip text are in no live region).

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
- **A dead turn's thread starts nothing, and a process is bound to the session row by a nonce** (fix pass 2026-11-21, Ruling 28, `Assistant._run`, `_live`,
  `_process`, `aloud_sessions.claude_nonce`, `session.set_nonce_for`, `assistant_guard(nonce=)`): `_run` checks under the lock that its turn is still the
  running one and neither passed, killed nor dropped before waiting for the turn before it, after, before and after starting a process (one started for a
  turn that died meanwhile is killed at once; the slot stores a process only for the running turn), and before writing the line. Each start writes a fresh
  `secrets.token_hex(8)` on the row and hands it to the MCP child as `FACTOTUM_ALOUD_NONCE`; the child reads it once at its start and the guard refuses
  every write (`Dropped("stale")`, said as `moved_on`) unless it equals the row's, read at the write; an empty or missing nonce on either side is refused,
  even on both (final round 2026-11-21, M2). A new place that ends a session clears it with `session.CLAUDE_COLS`; a test that plays the child passes the
  row's nonce (`tests/test_aloud_assistant.py::mcp_call`, `tests/test_mcp_aloud.py::ctx_of`). The running turn gets its thread, started, under the
  assistant's lock (`Assistant.begin`), so `running` and `drop` never see a running turn with no thread; the watchdog ends only the session it watched
  (`end(only=)`).
- **The aloud mode is reachable only through the environment of the process that starts the stdio server** (2026-11-21, `mcp_server.aloud_context`,
  `FACTOTUM_ALOUD_SESSION`): never from a network caller, never from an argument, never beside `FACTOTUM_RUN_DIR` (that is a chat turn's child with no writer),
  and the assistant's process never writes `chat_threads.claude_session_id`. `ASSISTANT_TOOLS` is the whole surface: a tool joins it on purpose, and one that
  writes outside the tray or sends mail also joins `runner.DISALLOWED_KEPT` (`tests/test_mcp_aloud.py`).
- **The assistant's decide, edit and take-back act only on the item in front, and a decision carries nothing else** (2026-11-21, `mcp_server.FRONT_BOUND`,
  `ASSISTANT_SAID`): `ref` is required and must be the open turn's front (a member of the group in front for a decision); no extras and no note beside a
  decision, so change first (`focus_edit`; until 2026-11-23 `review_edit`) and decide last. A stored question holds only what the question says (the ref, the decision, a Later's day, a
  group's exceptions), and a token the model passes is dropped, so a yes confirms exactly what was asked. Once a tool has asked, that turn writes nothing more,
  and the asked question is said only while its item is in front.
- **`focus_edit` (until 2026-11-23 `review_edit`) writes the page editor's keys and shapes only** (2026-11-21, `review_mcp.edit`, `EDIT_FIELDS`; in Assist mode also `waiting_on` by name, Ruling 19, below): never an address, a value over its limit
  (text 2,000, why now 300, name 80) is refused and never cut (cutting would lose the end of the owner's own words at Apply), and a refusal never repeats the
  value. A note is `<id>:note-a<rev>`, so a second note never replaces the first. The Apply read-back names what Claude staged, a note beside a decision too.
- **The model's words reach the owner only through `assistant.clean_sentence`** (2026-11-21): at most `MAX_SPOKEN` (3) sentences, the rest only on the card;
  the server says what this turn staged after them. "Staged this turn" is the TRAY's answer, read on the turn's own connection when a sentence is judged
  (`Assistant._tray_now`: rows of origin `assistant` above the revision read when the turn began, the read-back's own source; fix pass 2026-11-21, Ruling 23):
  a tool answering `staged` decides nothing (focus_edit answers it for an edit that changed nothing). With nothing staged, tier 1 of `claim_tier` is dropped (a
  bare option word, a first-person claim; the closing verbs too: closed, completed, finished, removed, deleted, cleared, cancelled, archived, resolved, unpinned)
  and tier 2 (any other claim-like sentence) is said and followed once by "Nothing new was staged."; the `assistant_status` (until 2026-11-23 `review_status`) exemption is per sentence. A model
  sentence opening in the server's words (`SERVER_WORDS_RE`: "Taken back", "Nothing was staged", "Nothing new was staged") is tier 1 staged or not; one with
  "staged" elsewhere (`STAGED_RE`, final round 2026-11-21, Ruling 30) is tier 1 when this turn staged or the tray holds no row on the item in front, and tier 2
  when nothing was staged this turn and a row of any origin is held there (`held`, from the same tray read as `staged`, a group's members included through
  `turns.front_keys` / `group_ids`: it may describe that row); a question or an `assistant_status` sentence of this turn is exempt from both. No flag a tool's result sets may switch a check off (a check a tool call can flip is not a guard), and a result counts
  only as the result of ITS call: `KeptOpen` passes the `tool_use` id and the `tool_result`'s `tool_use_id` (`id` on both events) and `_tool_result` reads
  `t.calls[id]`; a result with no id or another id marks and exempts nothing. A prompt rule is not the check: the checks stand behind it.
- **The server says what a turn took back or replaced, from the tray, not from a tool** (fix pass 2026-11-21, Ruling 25, `Assistant._tray_diff`,
  `turns.of_item`): the item's rows at the turn's start (`t.snap`) gone now are "Taken back: its date left as it was." (focus_edit's `back` words for an
  edit or a due date, the read-back's words otherwise), those of origin page, carry or said that an `assistant` row of this turn replaced are "That replaces
  what you had staged: its name."; a decision focus_undo took back (and what was staged beside it) is only focus_undo's own sentence. With "Taken back…"
  said and every claim an undo claim (`UNDO_CLAIM_RE`), "Nothing new was staged." is not added; any other claim still gets it. A passed turn builds neither
  sentence (M3, final round: a press or an Apply may have changed the tray meanwhile). A turn the owner let go (dropped, passed, replaced, its session ended)
  is stored on the card as what it said and `SAID["let_go"]` ("Let go before it was answered."), with no error; one that failed by itself keeps its error.
- **A sentence is decided in Python first; noise never reaches the model** (2026-11-21, `turns.take`, `MIN_WORDS`, `match.BACKCHANNEL`): not matched, not soft,
  not a back-channel sound, two words and a clear clip by voice. Claude's own question takes a plain yes or no on its item for `session.ASKED_S` (120 s) and any
  counted press clears it. The prompt carries no stranger's text and no person's facts; the message is one JSON value on one line built by the server
  (`assistant.message`), and `item`, `just_said`, `question` and tool results are data. The aloud descriptions (`mcp_server.ALOUD_DESC`) must agree with what the
  server does; the connector's and the skill's stay the shared ones.
- **On the page ANY press on a Review control lets a Claude reply go** (2026-11-21, `aloudLetGo`, `aloudEnd`, `tests/test_aloud_page.py`): the poll aborted, the voice
  stopped, nothing more said, counted or not; after an uncounted press the tray and the pass are read again. One poll is outstanding per page; the final's question
  is drawn only when its clips have ended; a final with a null tray or pass means "read again"; everything of a reply is cleared by `aloudEnd` (`discard`,
  `chain`, `released`, `waitHint`, `placeAfter` too). The reply route (`GET /api/aloud/reply`) reads only the liveness check. The whole turn's bound
  (`ALOUD_EAR.claudeMs`) is 95 s: a session's first sentence may take a 30 s start plus a 60 s turn.
- **A reply the page let go is named on the next say, or the server keeps it running and answers busy** (fix pass 2026-11-21, Ruling 29, `aloudReleased`,
  `aloud.released`, `say_body` `released`, `api.aloud_say`): an uncounted press, Pause, a hidden page, a failed or late poll and the page's own bound all set
  it (a counted press does not: the server passed that turn already); every kind of say carries it, the server drops that open turn (`Assistant.drop`,
  process first) before the ear and the match, and it is cleared when that say is answered and by `aloudEnd`. A new way to let a reply go calls
  `aloudReleased`. After an uncounted press the card's conversation is read again once the turn has ended (`aloud.placeAfter`: the next say's answer, or
  the follow's `/api/review/pass/now` `aloud_claude`).
- **The bar's words for a reply live in the `ALOUD_*` tables** (fix pass 2026-11-21): `ALOUD_WORD.answering` ("Answering") while Claude's reply is said
  (the item's own reading stays "Reading"), kept between two sentences of one reply (`aloud.claude.idle`; never back to "One moment…"); `ALOUD_TYPED.wait`
  under the box for a typed Enter held meanwhile (`#aloud-hint`, the one static `role="status"` in `index.html`); `ALOUD_REPLY.late` ("No reply came in time.")
  for a reply that did not come, never "Could not hear that". A reply's clips are fetched as the poll brings them and made at the front of the voice's
  queue (`clips.Clips.request(front=True)`, B6).
- **"Undo" after a Claude turn takes back what Claude staged there first** (fix pass 2026-11-21, Ruling 27, `turns._undo_claude`, `_claude_here`): rows of origin
  `assistant` of the item in front above the newest deciding row, after a Claude turn of this session on that item, are deleted in one guarded write as the
  owner's (origin `said`), said as `turns.SAID["took_back_claude"]`; nothing else is undone by that turn. Only while the tray's newest write is Claude's
  (one of those rows carries the tray's current revision; final round, M4): once anything was written to the tray after them, by anyone, "undo" is the old
  one. A second "undo" is the old one. It cannot put back a row of the owner's that Claude's replaced (the tray keeps no history).
- **A courtesy word before a whole command is taken off for the commands only** (fix pass 2026-11-21, `match.COURTESY`): "thanks, that's all" is stop and
  costs no Claude turn; "ok keep it" stays what it was. Never strip a courtesy word before an option's words.
- **Usage's two tables count the same rows** (fix pass 2026-11-21, `usage.COUNTS`): a new reader of `runs` for Usage uses the predicate; a session's Sentences
  are turns whose run is a Claude run (`not_run` the rest, "(N did not run)").
- **The suite cannot start a real `claude`, and a paid check runs only where a plan names it** (2026-11-21, `conftest._no_real_claude`, `tests/fake_claude.py`,
  `tests/aloud_fakes.py`): a paid check runs on a database copy under a stated ceiling, through the code under test.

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
- **Today's and Timeline's groups are Python's** (2026-11-22, `definitions.GROUPS`, `views.screen_lists`): the page draws them
  (`listsGroups`) and groups nothing; a new group, a member rule or an order changes there, with `tests/test_screen_lists.py`. The old
  grouping lives only in `tests/js/screen_db5dfbc.js`, frozen and never edited: `tests/screen_helpers.cut` cut it from `git show db5dfbc`
  by counting brackets, and `tests/test_as_applied_parity.py::test_the_frozen_copy_is_db5dfbc` checks it against that commit. The cutter
  is fragile (a bracket in a string or a regular expression fools it), so a re-freeze from a new reference build is checked against git
  with a parser or by eye, not by the cutter alone. `tests/test_screen_parity.py` allows S1 and S2 and nothing else.
- **`views.overlay` is the twin of the page's `view()` and `overlayRel`: change both together** (2026-11-22,
  `tests/test_as_applied_parity.py`, which runs the frozen page in node beside it). Every view, `screen_lists` and `views.still` read the
  tray as applied through it (Ruling 8: "the second one" must never act on a task closed on the screen and not yet applied), so a new
  op the page lays over (a new tray key in `stageKey`) needs its branch in `overlay` too, or the lists and the voice disagree with
  the rows.
- **S2 is one switch, `definitions.URGENT_ORDER`** (2026-11-22): Today's Overdue, Due today and Due tomorrow, Timeline's Overdue, the
  `overdue` view and a `due` window's overdue part name the order `urgent`, read at call time (`definitions.group_order`, called by `views._grouped` for `GROUPS` and by `views._select`; `views.VIEWS` names no order, each view's is `_select`'s), so `"due"` puts them all back
  in date order at once and a monkeypatch in a test switches every one. Never sort one of them with `ORDERS["important"]` directly.
- **The page asks `GET /api/lists` after each tray answer with a new revision and keeps only the newest lists** (2026-11-22,
  `trayAnswer`, `listsAsk`, `listsTake`, `takeData`, `loadTasks`, `tests/test_screen_page.py`): a staged close leaves at once
  (`openNow`) and a staged date, Later, Long-term or link regroups one answer later (S3); a row nested under one that left is drawn flat
  until the answer (`listsGroups`). An answer older than the lists held (`rev`) is dropped; one asked before a load that began since
  (`listsGen`) is dropped and asked again; one that arrives while the page's own `GET /api/tasks` is out (`listsLoading`, counted around
  that one request in `loadTasks`, not around the rest of `load()`) is kept and not drawn (the load draws it); one for another
  day (`l.day`) loads the page once (`listsNewDay`); a tab that draws no lists asks nothing and marks them stale (`listsStale`, asked on
  entering Today or Timeline by `listsFresh`); a failed ask is retried once after `LISTS_RETRY_MS` (4 s) while the lists held stay
  drawn; an Apply asks nothing (`trayAnswer(…, {lists: false})`: its load brings tasks and lists together). One ask is in flight
  (`listsReq`, `listsAgain`). Each of these was a sequence that drew yesterday's or an older tray's groups before it was pinned.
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
- **A line the command grammar does not read goes to Chat, so a browser script on a dev server can start a paid run** (2026-11-22): one
  did, on a database copy ($0.086 at API prices, a `chat-turn` on sonnet) when it typed `push 488 2026-12-02`. A dev server started for a
  check runs with `PATH=/usr/bin:/bin` as its WHOLE `PATH` (it replaces the variable; prepended, `~/.local/bin/claude` stays
  reachable) so no `claude` program can be found, and a script types only lines it has checked with
  `factotum.commands.parse` first, never into the Chat box or a conversation box.

- **Review mode is `turns.take`, and `turns.py` is not edited** (2026-11-23, stage 2A of the assistant, `aloud/core.py`): `core.turn` calls
  `turns.take` exactly as the say route called it and passes its answer through untouched; the stage-2 rows are tried only AFTER it, only when
  it answered "not understood" with `what` None, and only for a session that may leave Review (`assist.review_row`, `core._left_over`).
  `turns.py` gains only the import that registers the kinds. That is what keeps Review aloud provably as it was: a change to what Review mode
  answers is made in `turns.py` on purpose, with a new said recording in that stage's plan, never by making `core` or `assist` answer for
  Review. Pinned side by side (`tests/test_assist_turn.py::test_review_mode_is_turns_take_unchanged_side_by_side`,
  `::test_review_mode_with_assist_ok_answers_the_said_scripts_words_as_today`) and by `tests/test_review_said.py`.
- **A session started with no mode is Review-only for life, and pays nothing but the session thread's record write** (2026-11-23, Planner's
  call 2, Ruling 26): `assist_ok` 0, so no stage-2 row, no walk read, no focus, and no new key on its say, speak or reply answers
  (`tests/test_aloud_say.py`'s KEYS, unedited; `tests/test_assist_api.py::test_a_review_only_session_says_exactly_todays_keys`). Today's page
  starts every session so. The one cost is `core._record_review`, 9 statements and one connection more per say than at 1926a2c,
  measured on his data (2026-11-24) as about 15 ms more per typed Review aloud turn (median 68–72 → 83–87 ms, +21 %: a second commit
  on a connection of its own, within the stage's bound, not audible on a voice turn of a second or more; the
  test pins 6 connections and `TYPED_STMTS` 255 statements for a typed say, `VOICE_STMTS` 149 for a voice one, on its own world),
  pinned by `tests/test_assist_api.py::test_a_review_only_say_pays_only_for_the_session_thread`, so a growth is seen. It counts only
  the threads that serve the request (2026-11-24, the whole-stage fix pass: a connection opened on an `aloud-keeper` or `aloud-job`
  thread is not the say's; a keeper looks on its own connection every `tick_s` while a session is live, and an earlier test's keeper
  kept ticking in the same process and tipped the count, 43 and 30 connections measured); the test runs two keepers at 5 ms through
  the counted says, and its file's `client` fixture stops its app's keeper. The say route learns `mode` / `assist_ok` from `session.open_turn`'s own read (`seen=`): add no read of its own.
- **No public `walk` function, and no read of `walks`, on Review's path** (2026-11-23, the plan's Global Constraints): a path that a
  Review-only session, a Review route, a review tool or `tray.apply` takes reaches a public `walk` function only after finding
  `aloud_sessions.walks_open = 1` or `mode = 'assist'` (`tray._after_apply_sessions`, `session._end` / `end_live`'s sweep, `state.state_of`,
  `assistant._list_out`); Review reads its walk only through `review_pass`. The parity harness's old world has no `walks` table and its
  tripwire trips on any public `walk` function (`tests/test_assist_focus.py::test_a_review_only_session_never_touches_the_walks`).
- **The focus token is `"<walk id>.<cursor_rev>"`, taken when the turn OPENS, never re-read inside the write, and the guard fails closed in
  Assist mode** (2026-11-23, Ruling 8; `focus.token`, `session.guard(token=, need_heard=)`, `assistant_guard`, `open_claude(focus=)`): a
  write that re-reads `focus.current()` makes the guard a no-op. `guard(token=None)`, and `assistant_guard` with `claude_focus` NULL, on a
  session whose `mode` is `assist` raise `Dropped("moved")`, so a caller that forgot the token stages nothing (a fresh Assist session with
  nothing in focus included). In Assist mode always `open_claude(…, focus=token)`, and `claude_viewed` is set after it (`close_claude`
  clears both). A token can come back (ABA: a walk whose cursor did not move gives its old token), so every route that moves the focus
  also counts a press. Tests: `tests/test_assist_focus.py::test_a_fresh_assist_session_with_nothing_in_focus_fails_closed`,
  `tests/test_assist_turn.py::test_the_token_is_taken_when_the_turn_opens`, `tests/test_assist_api.py::test_a_claude_turn_holds_the_token_the_line_was_said_under`.
- **A spoken change needs the focus HEARD, and only the page holding the page token, or a typed turn, makes it heard** (2026-11-23, W2;
  `need_heard`, `focus.heard`, `POST /api/assistant/heard`, `api._holds`, `_said_under`): a voice turn never marks anything heard; the heard
  route marks only keys the server said to that page under that token (kept in memory, the newest 64 tokens of the live session) and
  compares the token's SHA-256 with `hmac.compare_digest`; a typed turn marks the focus heard inside its change's own write (a typed view,
  its first page). A new list is pending until heard, and a place means the working list meanwhile (W8). Tests:
  `tests/test_assist_focus.py::test_a_spoken_change_waits_until_the_focus_was_heard`,
  `::test_a_new_list_is_pending_until_heard_and_places_resolve_against_the_list_before`,
  `tests/test_assist_api.py::test_heard_from_a_page_that_does_not_hold_the_session_is_409`.
- **A compound always asks** (2026-11-23, Ruling 12, `confirm.needs_ask(…, compound=True)` → `unheard` for EVERY change): "pin the second
  one" moves the focus there, reads its line and asks, as "drop the second one" does (design §5.5's Change row, decision 6); a close on a
  focus that came by a name, the model or a choice always asks (`ASKED_HOWS`). A change `needs_ask` does not know raises, never stages
  (`tests/test_assist_match.py::test_a_compound_always_asks_whatever_the_change`, `tests/test_assist_turn.py::test_a_close_on_a_named_focus_or_a_compound_always_asks`).
- **In Review mode with `assist_ok`, only session asks, mode asks and views are tried, after Review's table; never a bare "for
  <project>"** (2026-11-23, Rulings 13, 15; `match.match_in`, `assist.review_row`, `LEFT_OVER`): at a Review item a reference or a change is
  Review's own answer, and "for <project>" there most plausibly means "file it there", so it goes to the model as before; "<project> tasks"
  and "go through the <project> ones" are taken. With `assist_ok` False `match_in` IS `match`, on every input
  (`tests/test_assist_match.py::test_a_review_only_session_takes_nothing_new`, `::test_for_a_project_is_a_pick_in_assist_mode_and_left_to_the_item_in_review`).
- **A note's text is `Ask.said`, never `rest`** (2026-11-23, Ruling 14, `match._said_after`): `rest` is what the row matched, normalised
  (a dictated note would lose its capitals, apostrophes and punctuation); `said` is the words after the lead exactly as given, outer
  whitespace trimmed. A note whose `said` is None is asked again, never written from `rest`; one over `mcp_server.NOTE_MAX` is refused, never cut; a
  typed colon after the lead ("note: …") is read in Assist mode only (`tests/test_assist_match.py::test_a_note_keeps_the_words_as_said`,
  `tests/test_assist_turn.py::test_a_note_is_written_as_said_and_never_cut`).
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
- **The voice lays a staged `name`, `waiting_on` or `counterpart` over the stored value only from the owner's hand** (2026-11-24, Ruling 27
  widened, the whole-stage fix pass; `views.as_applied(..., speech=True)`, `views.SPEECH_ORIGINS` (`page`, `carry`, `said`),
  `SPEECH_TEXT`, `_for_speech`): every reader that SAYS a task passes `speech=True` (`views.say_task`, `_rows_now` and so `say_page`,
  `run`, `_people`), so a row of origin `assistant` (the model's `focus_edit`), a connector's or a skill's, or an entry with no meta
  keeps the stored value of those three until Apply; the boundary is the ALLOWED set, so a new origin is closed by default. Every
  other field is laid over whoever staged it (each said in `spoken`'s own words); a view's membership follows the speech reading too.
  The screen keeps today's reading (`speech` False: `screen_lists`, the routes' lists, `still`, `changed_since`;
  `tests/test_as_applied_parity.py`, `tests/test_screen_lists.py`, `tests/test_screen_parity.py` unedited), and Review's spoken card
  never read the tray's text. A new voice reader of task rows passes `speech=True`; a new free-text field a voice reader says joins
  `SPEECH_TEXT`. The class test: `tests/test_assist_speech_overlay.py` (hostile markers staged by five origins (three not his, two his) in five fields, every
  speaking path of Assist mode; a mutant passing `speech=False` in any one of the four readers fails it).
- **`aloud_turns.said` holds only what was SPOKEN; unsaid sentences live in the session thread's `rejected_json` object** (2026-11-23,
  Ruling 23; `convo.record(not_said=)`, `chat.rejected_of`): "repeat" says `said` again, so it must never hold a sentence the server did not
  say (a model's words after a view, past the spoken limit). On a session thread's assistant message `rejected_json` is
  `{"seq", "not_said": […]}` where a chat turn's is a list of refused proposals: every route turns it into `rejected: []` and `not_said`
  (`tests/test_assist_api.py::test_rejected_is_always_a_list_and_not_said_has_its_own_key`), and a claim-like sentence of a turn that
  staged nothing is never kept even there (`tests/test_assist_assistant.py::test_an_unsaid_claim_of_a_turn_that_staged_nothing_is_not_kept`,
  `::test_repeat_after_a_view_says_only_what_was_said`).
- **The model's rows have origin `assistant` and never go through `assist._stage`** (2026-11-23, Task 8): `_stage` writes origin `said`
  and the owner's undo record (`last_act_json`), so a row a stranger's text steered would count as the owner's word (the hourly cap,
  `known_recipients`, his "undo"). The model decides through `walk.decide` with origin `assistant` and edits through `review_mcp.edit`,
  whose Assist branch ends with `walk.note_own`. Never build the model's context with `assist.context` either: its source `said` and its
  `apply_as` make an Apply the owner's (`tests/test_mcp_assist.py::test_the_models_edit_is_the_walks_own_doing`).
- **The wrapper records from the RESULT, never the arguments, and hands the model nothing when its record fails** (2026-11-23, W4;
  `mcp_server._aloud_call`, `_record`, `_held`, `ALOUD_RECORDS`): every tool of `ASSISTANT_TOOLS` has a `Record` (an assert at import), so a
  new tool needs one (its ids finder, whether it carries others' text, kind, label, ref) or it is refused before it runs. A result over
  `RESULT_CAP` records only the ids the model can read, as task references (`_held`: never bare digits, a date or an amount). A failed
  record answers `not_recorded`, or `done_unrecorded` after a write that landed, and the answer itself is never handed over
  (`tests/test_mcp_aloud.py::test_every_aloud_tool_records_what_it_returned`, `::test_a_tool_whose_record_fails_hands_the_model_nothing`,
  `tests/test_mcp_assist.py::test_the_long_result_filter_reads_task_references_only`).
- **"Seen" means returned by a tool in this session, an id the model asked for by its number included (Ruling 18), and every ref the model
  acts on must be seen** (2026-11-23, F2; `focus.seen_of`): `assistant_focus`, `walk_move` `to` and `focus_more` refuse an unseen ref (the
  open turn's own focus key excepted), and the refs the message hands the model are recorded seen (how `message`) before its line is
  written. Do not "fix" Ruling 18 by leaving out asked-for ids: a model that may read any task reaches one by title through search anyway;
  what protects the owner is that the server says the line, nothing changes in that turn, a change needs the line heard, and a close on a
  model's focus is asked (`tests/test_mcp_assist.py::test_focus_takes_only_refs_the_server_gave`, `::test_a_task_looked_up_by_number_is_seen_by_design`).
- **`waiting_on` by name, in Assist mode only** (2026-11-23, Ruling 19; `review_mcp.ASSIST_EDIT_FIELDS`, `_who`, `WHO_MAX` 120): never an
  address or a link (any "@", an email or web address), refused over 120 characters and never cut; a name set on a task that waits on
  nobody empties `counterpart` (`review_mcp.edit`: the page's edWho, where the box read "is for"), a name set on a task that already
  waits on someone keeps it; a clear on a task that waits on nobody stages nothing. The row's key is `<id>:edit-who`, and a turn says
  one taken back "its waiting on left as it was" (`review_mcp.FIELD_SAID["who"]`, 2026-11-24), never "waiting on someone named". Review mode's `focus_edit` is the old tool key for key
  (`tests/test_mcp_assist.py::test_waiting_on_is_a_name_never_an_address`, `::test_waiting_on_follows_the_pages_who_box`,
  `::test_review_mode_edit_answers_as_at_1c72b59`). `known_recipients` reads `waiting_on`, which is why the address rule matters.
- **`names_task`: a one-word name counts only written capitalised mid-sentence, and never as a common word** (2026-11-23, Rulings 21, 25;
  `assistant.names_task`, `common_words`, `CALENDAR_WORDS`): in Assist mode a model sentence naming a task of the turn's refs is dropped
  (Factotum says names). A name of two words or more counts as whole words in order; a one-word name only capitalised and not first, never
  a weekday or month, a configured project or alias, a person's name the open tasks know, nor in a sentence in capitals only; a script with
  no spaces, the name's whole run or its first six characters. Without the exemptions 17 of 36 ordinary sentences were silenced; do not
  remove them, nor widen the no-space rule to any two characters (`tests/test_assist_assistant.py::test_names_task_ruling_21`,
  `::test_ruling_25_exemptions`). Known and deferred: a stranger's display name that became a counterpart exempts that word.
- **The message's `mode` has three values: `review`, `review_only`, `assist`** (2026-11-23, Ruling 24; `assistant.message`): the prompt's
  "never call `assistant_view` or `assistant_focus`" in a Review-only session needs something the model can read. A Review-mode message
  is the old one plus exactly four keys, `mode`, `list`, `walk`, `card` (`tests/test_assist_assistant.py::test_the_message_in_review_mode_is_todays_plus_four_keys`;
  `tests/test_review_said.py::test_a_message_may_gain_only_the_stage_2_keys` allows those four only).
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
- **`to_review` clears a standing Assist question, the switch route counts a press, and the routes that move the focus or switch the mode
  drop the open Claude turn** (2026-11-23, Task 10 item 5a and M9; `focus.to_review`, `/api/assistant/review`, `/api/assistant/focus`,
  `api._drop_claude`): a Review "yes" must never answer an Assist question, nor apply the tray with Review's cause and mark the day
  reviewed. Other press routes leave the turn to the next say (its writes are refused already)
  (`tests/test_assist_api.py::test_a_switch_to_review_clears_a_standing_assist_apply_question`, `::test_a_tap_or_a_switch_drops_the_open_claude_turn`).
- **A session row leaves the server only through `session.public`** (2026-11-23, Ruling 7; `session.PUBLIC`: id, device, started_at,
  ended_at, pass_id, mode): an allowlist, so a column added later stays on the server unless named there; never a nonce, a question with
  its token, the open Claude turn, the page token's hash, the focus or a record. Python callers still get the whole row. Before it the
  start route sent the whole row (`tests/test_aloud_public.py`).
- **Stage 2A's migration is ADDITIVE** (2026-11-23, Planner's call 6; `db.MIGRATIONS`, `SCHEMA`): the session's sixteen columns,
  `walks.own_json`, `chat_messages.about` and two tables, every column nullable or with a default; `user_version` stays 3, no backup, and
  the build before (bb3ab54) runs beside them, so the deployed code may meet them early (a `python -m factotum mcp` started before the
  restart adds them) and a rollback is the previous commit and a restart (`tests/test_assist_schema.py`). `aloud_turns` gains no column
  (Planner's call 7: `tests/test_aloud_session.py::test_the_new_columns_and_the_turns_table_on_a_fresh_database` pins its columns). A later
  change that only adds goes the same way; one that changes data is a `VERSIONED` step with its backup.
- **`GOLDEN_TREE`, and the two recordings are never edited** (2026-11-23, Ruling 4, Planner's calls 8 and 9; `tests/review_parity.py`,
  `tests/review_said.py`). `tests/golden/review_walk.json` was re-recorded ONCE, in the commit that renamed the aloud tools and added the
  session's columns (597a2c0): `BASE` stays 00c6c5a (the frozen pass's commit) and `GOLDEN_TREE` names the tree of `factotum/` the
  recording was made on (`git rev-parse HEAD:factotum`); `record_golden` refuses unless `review_parity.at_head` finds `factotum/` equal
  to HEAD's tree file for file, whatever the index holds. It was made by: the harness edits with `GOLDEN_TREE = "PENDING"`, a work-in-progress
  commit, `FACTOTUM_RECORD_GOLDEN=1 pytest tests/test_review_walk_parity.py -k answers_as_recorded`, `GOLDEN_TREE` set to the header's
  tree, the commit amended (only `tests/` changed, so the tree stayed); `tests/test_golden_rerecording.py` pins, with `tests/golden_diff.py`,
  that it differs from bb3ab54's recording by exactly the two renamed calls and the sixteen columns at their defaults.
  `tests/golden/review_said.json` (Review's sayings, `SAID_BASE` bb3ab54) is recorded only on that base (`record_said`, `said_at_base`,
  `FACTOTUM_RECORD_SAID=1`) and a later change edits only `review_said.TOOL`; `review_said._cards` reads only threads of origin `review`
  and `suggestion`, so the session thread never shows there. A deliberate re-recording of either is a step of the plan of the stage that
  changes Review's answers, made the same way, never to make a test pass.
- **`walk.py` still imports no Review module; `review_mcp` imports `kinds`** (2026-11-23): `walk.py` now also imports `views` (for
  `snapshot`'s `changed`, `views.changed_since`), still none of `review_queue`, `review_pass`, `suggestions`, `recommend`, `lifecycle`.
  `factotum/kinds.py` registers `review`, `list` and `one` and is imported only by entry points (`api`, `mcp_server`, `review_mcp`,
  `__main__`, the aloud modules); `import factotum.walk` alone registers nothing, and `walk.after_apply` passes a walk of an unregistered
  kind over with one `UnknownKind` stderr line (`tests/test_walk_engine.py::test_the_engine_imports_none_of_reviews_modules`,
  `tests/test_session_walks.py::test_loaded_names_only_this_modules_own_kinds`).
- **A session walk keeps a record of its own doing, and `changed` leaves out the whole session's** (2026-11-23, Rulings 5 and 6;
  `walks.own_json`, `Kind.own`, `walk.decide`, `walk.note_own`, `walk.after_apply`): a place that stages on a session walk outside
  `decide` calls `walk.note_own` inside its write (`assist._stage`, `review_mcp.edit`'s Assist branch, `assist._undo`'s removed rows), and
  every tray Apply tells the session walks (`tray._after_apply_sessions` → `focus.after_apply`, both kinds named, in a savepoint of its
  own after Review's), or the owner's own change reads "changed since". `note_own` raises neither `rev` nor `cursor_rev` (a record, never a
  move of the focus token); `own_json` is never copied into a new walk; drivers are read by name, never by iterating `drivers_json`. The
  tray keeps no history, so someone else's row that wrote the very value the walk's own would have counts as the walk's
  (`tests/test_session_walks.py::test_the_sessions_walks_leave_out_one_anothers_own_doing`,
  `::test_note_own_records_rows_staged_outside_decide_without_a_move`, `::test_writing_the_own_record_alone_never_moves_the_focus_token`,
  `tests/test_assist_turn.py::test_a_spoken_edit_is_the_walks_own_doing`).
- **Left as they are on purpose in stage 2A; do not "fix" them in passing** (2026-11-23): "I meant Friday week" goes to the model,
  because `dates.resolve_spoken`, Review's reader of a spoken Later, does not read "<weekday> week" and teaching it changes Review aloud
  (Ruling 10); "Mm" is answered as not understood, because adding it to `match.BACKCHANNEL` changes what Review aloud answers (Ruling 11);
  "seen" includes an id the model asked for by number (Ruling 18, above); the model's `assistant_view` switching a Review-mode session
  that may leave Review to Assist mode is intended, as the fast path's views do (Ruling 20); Assist mode's `walk_move` takes only `to`
  (next and back are stage 3's, built 2026-11-24: only while the working list steps) and `assistant_focus` marks every focus `model` (Planner's calls 20, 21); a strip row's `staged` is the
  fast path's change only, so a page's Take back keys off the tray (rows of origin `assistant` above the turn's revision), never off it.
- **The MODE decides what a voice session may do off Review, never the page token** (2026-11-24, Ruling 11 of stage 2B;
  `web/app.js` `render`'s end and pause statement, `aloudSurface`, `aloudElsewhere`, `aloudFocusOpen`, `aloudFollowWant`, the second
  capture keydown, `body.aloud-aok`): a Review-mode session, token or not, is ended by leaving the Review tab ("left"), paused under a
  task page ("page"), has the media keys on Review only, posts no focus and is not followed, exactly as at 8fb301c; only a session in
  Assist mode lives across tabs. Every new behaviour off Review is gated on `aloudMode() === 'assist'` (or a remote session in Assist
  mode), never on `aloudAssistOk()` or a held token: a token session in Review mode is the shape every real page is in with the
  switch on, and the differential holds it to the frozen page (`tests/test_aloud_page_parity.py`, shape `token`;
  `tests/test_assist_page.py::test_a_review_mode_session_ends_off_review_and_pauses_under_a_task_page_as_deployed`). An answer with
  no `mode` keeps the mode the page has (`aloudModeFrom`; drift A01). Carrying Review aloud across tabs would be the owner's call.
- **Review aloud's controller of 8fb301c is frozen, and today's page is held to it by a differential; new page code is written for
  the net** (2026-11-24, plan 2B Task 5 and its fix rounds; `tests/js/aloud_8fb301c.js` and `tests/js/aloud_outside_8fb301c.js`,
  never edited, each checked against `git show 8fb301c`; `tests/aloud_frozen.py`, `tests/test_aloud_page_parity.py`): every Review
  aloud script runs on both pages, in two shapes (`switch_off`, and `token`: a session holding a page token in Review mode), and must
  be equal on the Review tab step by step (calls with bodies, plays, the bar, every field of `aloud`); off it only what a table
  declares may differ. The cut is `tests/test_aloud_page.py`'s rule: the one `const aloud = {…}` line (a new field goes on THAT line,
  in `NEW_FIELDS` and `REST`, and is cleared by `aloudEnd`, with an "aloudEnd forgets …" drift), one-line `const ALOUD_…` constants,
  and each top-level `function aloud…` from its line to the next top-level `function`, `async function`, `window.` or `// ` line, so
  a new top-level line placed after an `aloud…` function is cut INTO it: give each new function, and any line after one, its own
  `// ` comment line above. A function the unedited page tests run gains no call to a page function they do not stub (the node run
  throws): draw through a helper that returns early when its element is absent (`aloudStackDraw` with no `#assist`). Code outside the
  controller that calls it or reads `aloud.` is the glue, cut by whole statements with a real parse (node's acorn): a changed glue
  statement is a `GLUE_CHANGES` entry ("-" and "+" with a real reason; an empty reason is refused) or, for a long one, a
  `GLUE_EDITS` exact edit of 8fb301c's text; a new top-level function naming the controller an `OUTSIDE_SINCE` entry (only for a
  function 8fb301c lacks); a listener registered at load a `LISTENERS_SINCE` entry; a deliberate off-Review difference of the token
  shape a `TOKEN_OFF_REVIEW_CHANGES` entry naming exactly its fields, never a Review-tab step. Every table goes stale LOUDLY (an
  entry that no longer matches fails by name), and `DRIFTS` (planted changes, each of which the differential must see; 70 and more)
  and `EQUIVALENT` (rewrites it must not see) keep the net honest: a change that moves a drift's anchor renames or retargets that
  drift, never deletes it. Never edit a helper so that it changes `ui`, `rp` or `aloud` before a glue statement runs (the glue rule
  does not look inside called functions: N-8).
- **The page tests hand node their program on stdin, never as one `-e` argument** (2026-11-24, Ruling 13; `tests/test_aloud_page.py`'s
  two launch lines, its only edit since 8fb301c, and `tests/test_assist_page.py`): Linux caps one argument at 131072 bytes
  (MAX_ARG_STRLEN) and the controller plus its stubs had about 2 KB left; past it every node test fails with "Argument list too long".
  A new test that runs the controller in node uses `[NODE, "-"]` with `input=script`. Never move product code out of the controller
  to dodge a launcher limit.
- **In Assist mode a cut line is heard only after a press the server CERTAINLY counts** (2026-11-24, Planner's call 27 and review
  6-B's I1; `aloudCountsSure`, `aloudTagCut`, `aloudHeard`): the page reports a focus line or a list page heard (`POST
  /api/assistant/heard`) when the tag's LAST clip ended, or when such a press cut a tag whose clip had begun: a Review key on the
  Review tab, a stack row (`[data-press]`, not while the settle guard holds it), a row's own action button (`#panel [data-act]`), a
  Review option or the tray's Apply. Never `aloudCountsElsewhere` (the generous guess, kept only for dropping the page's own question
  and reply), never a key off Review, never Listen, Yes / No or a typed send. A new control that should make a half-said line heard
  posts to a press route the server certainly counts AND joins `aloudCountsSure`
  (`tests/test_assist_page.py::test_a_half_said_line_is_heard_only_after_a_press_the_server_certainly_counts`). Known and left: a
  tray op that changed nothing and a focus tap the server refuses as `moved` count no press, yet are "certain" here.
- **The page token lives only in `aloud.pageToken`, in memory** (2026-11-24; `tests/test_aloud_page_parity.py::test_the_page_token_lives_only_in_memory`,
  `TOKEN_USERS`, `test_the_token_scan_sees_every_plant`): written by `aloudOpen` (the only reader of the start's `page_token`) and
  `aloudEnd`, compared with null by `aloudAssistOk`, sent as `page_token` only by `aloudHeard` (to `/api/assistant/heard`) and
  `aloudFocusPost` (to `/api/assistant/focus`); never in storage, the DOM, history, a toast, another request or a log, never through
  an alias of `aloud` or a computed member (`COMPUTED_ALOUD_OK` is empty). A new user is a `TOKEN_USERS` entry made on purpose. Only
  `aloudSurface` and `aloudWhere` read `ui.tab` / `ui.page` (`TAB_READERS`).
- **Every word of others or of the model in the stack, the strip and a spoken session is drawn through `esc`, never `md()`**
  (2026-11-24; `stackListHtml`, `stackRowHtml`, `stackFact`, `stackStripHead`, `stackStripHtml`, `stackExchangeHtml`,
  `sessionsHtml`, `sessionMessageHtml`; `tests/test_assist_page.py::test_hostile_text_is_drawn_as_text_everywhere_in_the_stack`,
  `tests/test_assist_settings_chat.py::test_a_session_thread_draws_its_messages_as_plain_text`): a task name may be a stranger's
  words (`from_others`), the model's sentences too, and an id in an attribute is escaped like text.
- **The six `stack…` helpers are pure and live outside the controller** (2026-11-24, Task 7; `web/app.js`): each is handed its data
  and its words (`ALOUD_ROW`, `ALOUD_FACT`, `ALOUD_STRIP` from `aloudStack`) and names nothing of the controller, so it is no glue and
  needs no declaration. Keep markup that big out of the controller, and keep these helpers free of `aloud`, `ui`, `rp` and any fetch
  (a helper that names the controller becomes glue and must be declared).
- **Pruning never touches a live session, Review's walks or a thread of another origin** (2026-11-24, Ruling 4; `report.prune_assistant`,
  `walk.prune_ended`, `Scheduler._prune_assistant`, `tests/test_assist_prune.py`): only what a session that ended before the cut left
  (its thread of origin `assistant` and that thread's messages, `assistant_seen`, `assistant_read`, its ended `list` / `one` walks with
  their items), by the same `review.aloud.turns_keep_days` as `aloud_turns`; the session row stays with `thread_id` NULL (its walk ids
  dangle: every reader reads live walks only). A new table a session writes joins `ASSISTANT_PRUNED` and the test, or it grows for
  ever. The prune is committed before `lifecycle.expire` reads.
- **The field checklists' items are numbered apart: `**N. ` for Review aloud, `**AN. ` for Talk** (2026-11-24, Planner's call 18; SETUP
  §23 "Assist mode on the phone" before "### On the phone", `factotum/web/assist-field.html`, `tests/test_assist_field.py`):
  `tests/test_aloud_field.py` reads every `**N. ` line from "### On the phone" to the END of SETUP and pins its 17 items, so Talk's
  list stands before that heading and its items are `A1.` to `A12.`. Each page is the same items in the same order as its section;
  change both together.
- **A test that counts stderr lines sets `FACTOTUM_CONFIG`** (2026-11-24, Ruling 10 of 2B;
  `tests/test_aloud_report.py::test_the_command_on_a_missing_database_exits_2`): in a checkout without `config/factotum.yaml` (every
  worktree and clone) the first config load of a PROCESS prints the starter's line, once per process, so such a test passed or failed
  by which test ran before it on its xdist worker, and passed in the main checkout only by reading the owner's file. Point it at
  `conftest.FIXTURE`.
- **Whether a whole-suite run is on is ONE look, never a wait loop** (2026-11-24): `ps -eo pid,args | grep -E "[p]ython3? .*/pytest .* -n 8"`,
  read by eye. A `while … grep pytest …; do sleep …; done` whose own command line names pytest (it runs the suite after the wait)
  finds itself every time and never ends.
- **Stepping is a per-row hook Review's kind never has** (2026-11-24, stage 3; `walk.Kind.steps_when`, `walk.decide`'s advance rule,
  `walk.step`, `session_walks.LIST`): a `list` steps only once its row says `stepping` (`steps_when` reads the row taken inside the
  write); Review's kind has `steps=True` and `steps_when` None, so `decide`'s `or` short-circuits before the hook is read, and
  `walk.step` refuses Review's walk and a `one` with a ValueError BEFORE any `BEGIN` (no transaction left open). A list's `next`,
  `back`, `first` and `continue` exist only while it steps, its checkpoint is `review_pass._cap` looked up when called, and a
  decision (done, drop, later) on the undecided item in front moves on while pin and an edit stay. Never give Review's kind a
  `steps_when`, never let a stepping move write outside `_Write.save` (`cursor_rev`)
  (`tests/test_walk_step.py::test_reviews_kind_never_reads_the_stepping_hook`, `test_step_refuses_reviews_walk`,
  `tests/test_session_walks.py`'s registration test pins the list's cap).
- **The Walk rows move the STEPPING working list from its own cursor, and "keep" outside Review stamps nothing** (2026-11-24;
  `match.WALKS`, `assist._walk`, `focus.walk_move`): tried in Assist mode only, after references and changes, never in Review mode
  whatever Review's table answered; each move reads the list's cursor inside the guarded write under the focus token the turn
  opened with (a stale place or a press drops it; a task tapped between leaves the stepping), and a token-less turn passes only while
  nothing is in front (`_T.write(idle_ok=True)`: the checkpoint, the end). "keep" there is next: no tray row, no
  `last_reviewed_at`, no offered stamp (`tests/test_assist_step.py::test_keep_outside_review_stamps_nothing`,
  `test_next_from_a_stale_place_moves_nothing`, `test_a_tapped_task_between_keeps_the_stepping`,
  `test_review_mode_never_tries_a_walk_row_whatever_reviews_table_answers`; `tests/test_walk_step.py::test_stepping_stamps_no_task`).
- **A task is made at once only from the owner's own heard words; everything else is a card** (2026-11-24, Planner's calls 10 to 13;
  `capture.dictated`, `assist.model_add`, `cards.make`): the fast path's capture reads his dictation (`Ask.said`); the model's
  `add_task` makes a task only when EVERY word argument is a run of what he said in that turn, and the name is the SLICE of his
  heard text `capture.dictated` returns (his capitals), never the model's string; homoglyphs, reordered words, a list's task name, an
  unsaid day, time or project all become a card. A card is never an `evidence` row and never on Review. A new path that creates a
  task for the voice goes through one of these two, never `batches.apply` with the model's words. A run of his words that follows a
  negation word of his (`capture.negated_before`, `NEGATIONS`: "don't" before "pay the invoice") is a card too (the fix pass,
  2026-11-24: the model's sub-run made a task named "pay the invoice" at once), while a run that itself begins with the negation
  is his own name and is made; and what is SAID of a new task is its whole stored name (`assist._whole_name`), never
  `spoken.short`, which cuts at the first comma after three words
  (`tests/test_assist_add.py::test_the_model_cannot_make_a_task_from_words_he_did_not_say`,
  `test_a_composed_add_is_a_card_and_writes_no_evidence`, `tests/test_capture.py::test_dictated_returns_his_own_run`,
  `tests/test_mcp_assist.py`'s no-create test, which allows `by_hand.add` and `batches.apply` for `add_task` only).
- **A task card's body is an ALLOWLIST, enforced by `cards.make` and checked again at accept** (2026-11-24, the review's HOLD on
  Task 2; `cards.allowed`, `BODY_KEYS`): name = the title always, a real `YYYY-MM-DD` day, a configured project, at most one bare
  `fire_at` strictly after the owner's now and within a year; whatever else a caller passes is dropped, and `accept` re-reads the
  stored body through the same check at its own `now` (a row other code wrote, a reminder now past: `reminder_not_set`). Never widen
  it for a convenience: "accept" makes a task he only heard the title of
  (`tests/test_holding_cards.py::test_a_hostile_card_makes_only_what_it_said`, `test_a_body_with_unknown_keys_keeps_the_allowlist_only`,
  `test_an_accept_after_historys_undo_reopens_with_the_allowlisted_fields_only`).
- **A card is heard only through the holding page's report for a card this session's clips said** (2026-11-24, the tag fix
  a51d590; `api._tag_reply`, `_note_card`, `POST /api/cards/{id}/heard`, `assist.said_card`): every clip of a card's sentence carries
  `{card: id}` and no other tag; the server remembers which cards it sent the holder's page; the heard route answers 409
  `not_said` for any other card and `not_holder` for another page; a typed turn marks the card heard in its own write. A spoken
  "accept" or "discard" before heard says the card again and changes nothing. A new place that says a card says it through
  `said_card` (fast path) or with `tag={"card": id}` (model path) and `card_words`
  (`tests/test_cards_api.py::test_a_card_not_said_to_this_session_cannot_be_heard`,
  `test_whats_waiting_tags_the_cards_clips_and_heard_lets_accept_act`, `test_a_card_sentence_not_said_is_not_tagged_and_cannot_be_heard`;
  `tests/test_assist_add.py::test_accept_before_the_card_was_heard_reads_it_again`).
- **"Undo" takes back ONE act, the newest, by its kind, and never a task changed since** (2026-11-24, Planner's call 20;
  `aloud_sessions.last_act_json` kinds: absent = a fast-path tray write, `batch` = an add, `card` = a card decision; `assist._undo`,
  `_undo_act`, `changed_since`, `card_changed`): each act stores the session's `presses`, so a tap since makes "undo" the tap's
  ("Nothing to undo here …"); `batches.undo` of a create drops the task whatever it holds, so the voice and `POST
  /api/cards/{id}/undo` check `changed_since` first (a later batch, not undone, wrote a field of the task) and keep it, said "Undo
  it on the screen" / 409 `changed` (`tests/test_assist_add.py::test_undo_takes_back_only_the_sessions_newest_act`,
  `test_undo_after_an_undone_rename_takes_the_add_back`, `tests/test_cards_api.py::test_the_undo_route_keeps_a_task_changed_since_the_accept`).
- **A voice add is two transactions, under `by_hand._ADD_LOCK` taken BEFORE the write** (2026-11-24, Planner's call 18;
  `by_hand.add`, `assist.after_add`): `_ADD_LOCK` is an `RLock` since stage 3 because the guarded write inside it may take it again;
  the add commits its `ui` batch (cause `{by: "said", session}`, key `voice-<session>-<seq>`), then a second short write on a
  connection of its own records the act and brings the task into focus only if the turn is still the newest and no press came since
  (a press between leaves the task made and the focus where the tap put it). The lock order stays `turn_lock`, `chat._CREATE_LOCK`,
  `by_hand._ADD_LOCK`, `commit_lock` (`tests/test_by_hand_voice.py::test_the_add_lock_is_reentrant`,
  `tests/test_assist_add.py::test_a_press_between_the_add_and_its_focus_leaves_the_focus`).
- **An accepted card whose batch was undone READS waiting; the column is not rewritten** (2026-11-24; `cards.get` joins `batches`
  for `undone_at`): History's Undo of an accept puts the card back without touching `cards`, a second accept reopens the dropped task,
  and the old build (which never reads `cards`) can undo the batch on its own. Read a card's state through `cards.get` /
  `cards.waiting`, never the raw column (`tests/test_holding_cards.py::test_accept_is_one_batch_and_undo_puts_the_card_back`,
  `test_an_accepted_card_is_never_pruned_while_it_waits_again`).
- **The capture and card sentences carry no colon, and a card's title is said inside “…” as others' words** (2026-11-24;
  `assist.SAID`, `cards.WORDS`, `card_words`, `_card_name`): a listener hears only full stops and commas; the title is the model's or a
  stranger's, so it is quoted, its own quote marks taken out, and marked `others`; a new sentence joins the tables the forbidden-word
  tests read (`tests/test_assist_add.py::test_a_cards_name_is_quoted_and_marked_others`,
  `tests/test_holding_cards.py::test_the_card_words_pass_the_checks`, `tests/test_assist_step.py::test_the_walk_words_pass_the_checks`,
  `tests/test_stage4_agent.py`'s central check, which now reads `cards.WORDS` and `assist.SAID`).
- **The holding place reads only where it says so, and keeps its own clock** (2026-11-24): `GET /api/cards` and `GET
  /api/cards/next` read on a `query_only` connection and mark nothing (`next` is for stage 4's gap; no stage-3 page plays it);
  `assistant.cards.keep_days` is file-only (90 in the three YAML files, no `SETTINGS_KEYS` / `DEFAULTS` entry), and the nightly
  `Scheduler._prune_cards` runs in a savepoint whose failure costs only itself
  (`tests/test_cards_api.py::test_next_reads_only`, `tests/test_holding_cards.py::test_keep_days_in_the_three_files`,
  `test_a_locked_database_costs_the_cards_prune_only`).
- **`__main__._not_migrated` names the first NINETEEN missing items** (2026-11-24, Ruling 1 of stage 3, `missing[:5]`; stage 4's call 21,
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
- **Two open defaults of stage 3, built and told at the deploy, not ruled by the owner** (2026-11-24, the plan's "Open with the
  owner"): "add a task …" said during Review aloud LEAVES Review for Assist mode, as a view does (Planner's call 11;
  `tests/test_assist_add.py::test_capture_in_review_mode_leaves_review`); the earbuds' Previous while a list steps goes back one
  task (Planner's call 8; `tests/test_assist_cards_page.py::test_earbuds_step_while_stepping`). Either is one line to turn the other way
  if he asks.
- **Known open points after stage 2B** (2026-11-24; the ledger `.superpowers/sdd/2026-11-23-assistant-stage-2b/progress.md`, to be
  kept under `.superpowers/kept/assistant/stage2b/` after the deploy). Of stage 2A's list "For plan 2B": DONE: the keepers stopped
  from `tests/conftest.py` (`_stop_keepers`) and the ear-touch test counting the request's own touches (Ruling 29); a `mode` on every
  start the page makes; the `page_token` on `POST /api/assistant/focus`; the strip's and the walk's text as plain text; Settings'
  control for `assistant.enabled`; the model's rows taken back from the TRAY (the strip has no Take back: Planner's call 9); the
  prompt's two lines (the paid check of them is the lead's, Task 11 Step 7); the eager drop; pruning; `/r/{token}` counting a press;
  the command's `os.path.samefile`, "closed" only after the stop, a signalled turn's `runs` row, the read-only probe before an older
  file is refused (no WAL switch); the tests for F1, F5, F15, F16; the soak tool's three faults; the class test of Ruling 27 driving
  the four speaking paths; the statement-count test's `aloud-job` blind spot; "It was needed by …" for a past goal date
  (`v_w_needed_past`). RULED OUT: marking a tray replay (Planner's call 13) and counting no press for `/api/add` / `/api/chat/create`
  on a 400 or a proposal's Apply on a 409 (call 14). CARRIED TO STAGE 3 (its plan's "Carried" list): a row the owner re-stages with
  exactly the model's value keeps origin `assistant`; the matcher's tuning list ("note that one is wrong", "remind me at nine" with no
  day, "I've got an hour", "for the the grant", "Mm", "I meant Friday week"); Review aloud's two faults as deployed (a long "tell me
  more" losing "And more on the screen.", the ending's reply against its clip); F9 and a stranger's display name exempting a one-word
  name from `names_task`; a tool comparing two builds on a version-3 copy; walks of kind `review` not pruned. Ruling 12: the Review
  tab draws no remote bar, and Review aloud started there takes a session held elsewhere over as it always has (an Assist session on
  the phone included, with no line; told at the deploy). Left by the stage's reviews, minor: the first follow look comes 15 to 22 s
  after a load; a session's lost line is drawn up to 15 s late on another device; `aloudWhere` is outside the tab scan;
  `taskOpened`, the `.infocus` marks and Talk are outside the differential (held by node tests only); `aloudMicOpen` closed during the
  detector's load leaves the worklet port open; a heard-but-not-promoted list is drawn as pending until the next walk read; a tap the
  server refuses as `moved`, and a replayed row button, count as "certain" for heard; the fixture's "a keeper still alive fails the
  test" branch is untested; a listener re-added to a panel node between two renders is uncounted by the soak while that node lives;
  a Claude tool's own move landing during a fast-path say still drops that turn (one `core.turn` wide) and `not_understood` in
  `NOT_A_MOVE` is unpinned; an Assist say costs 121 statements on 7 connections (109 on 6 before 2B); `report.keep_days` reads a value
  under the floor as the default 90, not 31; the command's join of a killed turn's thread is not under `suppress`, a WAL-mode older
  file it refuses keeps empty `-wal` / `-shm`, a SIGINT during its cleanup can still cut the stop, a signal between turns leaves a
  committed `hearing` turn row; the page keeps a replaced Review panel's nodes alive for a while (bounded); not looked at: 701 to
  1279 px with the stack, dark mode, a real iPhone. Found by the whole-stage review (`final-review.md`, DEPLOY GO, no hold), for stage 3:
  a session thread missing from the newest ten `sessions` would be drawn with a composer and Delete (the server refuses both with
  409; its mutant M8 survives, the smallest test opens such a thread); "pin it" on a task already pinned says "Staged for …: pinned to
  Top." though nothing was staged (`pin:nothing`). Fixed in its fix pass (`6130086`): Talk's invisible tap edge reached 4 px into the
  phone's tab row; its tap area is now about 33 px tall (the screen's top to the tabs), not the 39 px a phone target wants. In the
  minute between a merge and the restart Talk on the old server reads lists but draws no focus line and "back to review" stays on
  the tab (no `mode` in the old answers): SETUP §18 says to tap no Talk then. The sentences' own hint in Settings still says "five cents for a session's first"
  (`tests/test_aloud_page.py` pins it word for word); the measured figures are on Talk's switch. Three questions are the OWNER's,
  unchanged by this stage, each with the words to put to him: (1) an Apply said aloud is trusted like a tap (`applied_by` `said` is in
  `mcp_server.HAND_APPLIED`), even when the tray holds a row a connector or skill staged with a stranger's address, so
  `_spoken_applies` then counts that address as known (the 2026-11-20 convention above reads stricter than the code: it distrusts
  only an Apply made without a hand). "When you say "apply" aloud, Factotum treats it like your tap on Apply, even if a Claude
  conversation staged one of the rows; you hear the summary first, but it does not name a new email address. Do you want a spoken
  Apply to stay limited for rows a Claude conversation staged, as an Apply nobody tapped is?" (2) The model's edit of a field
  replaces, or deletes, a row the owner staged under the same editor key (origin page, said or carry), said as "That replaces what
  you had staged …" or "Taken back …". "If you staged a new name on the screen and then ask Claude aloud to change it, Claude's
  version replaces yours and you are told so. Should Claude instead be refused when you have already staged that field?" (3) The
  Apply read-back says "renamed" but not the new name, and since the fix of Ruling 27 the voice keeps saying the OLD name until the
  Apply. "When Claude renames a task by voice, you hear only "renamed", and until you apply it the voice keeps the old name. Should
  the read-back say the new name, quoted as Claude's words ("renamed to …")?" The paid checks of 2026-11-24 for stage 2A ($0.167 in
  all, SETUP §18 "The paid checks"): never write that the paid soak passed; it reported FAIL on a listener check since shown to be
  the tool's fault and fixed (the check compares the figure outside `#panel`). Stage 2B's rehearsal: SETUP §18 "This release: the
  assistant's page".
- **Known open points after stage 3** (2026-11-24; the ledger `.superpowers/sdd/2026-11-24-assistant-stage-3/progress.md`, to be
  kept under `.superpowers/kept/assistant/stage3/` after the deploy; the whole-stage review and the lead's paid check are SETUP §18
  "This release: stepping and adding by voice"). CARRIED TO STAGE 4, unchanged from 2B's list: a row the owner re-stages with
  exactly the model's value keeps origin `assistant`; the matcher's tuning list ("note that one is wrong", "remind me at nine" with
  no day in a change, "I've got an hour", "5 mins", "for the the grant", "Mm", "I meant Friday week"); Review aloud's two faults as
  deployed (a long "tell me more" losing "And more on the screen.", the ending's reply against its clip); F9 and a stranger's display
  name exempting a one-word name from `names_task`; a parity tool for version-3 copies; walks of kind `review` not pruned; and from
  2B's review, a session thread missing from the newest ten drawn with a composer (the server refuses), "pin it" on a pinned task
  saying "Staged …" (`pin:nothing`). Of this stage, still open: `cards.accept` leaves `batch_id` NULL between its two commits (a
  crash there leaves an accepted card no undo can find); a reopen after History's undo does not bring the card's reminder back (it
  answers `reminder_not_set`); a quiet spoken "accept" is not asked first (it needs a question kind of its own, bound to the card's
  id and rev; `turns.py` is never edited); a card title's own colon and dash are said as written (a voice add's "Added. …" says them as a
  comma since the fix pass, `assist._whole_name`); after a tap, "undo" says "Nothing to undo here. An Apply is
  undone with Undo on the screen." even when no Apply is meant, and "accept" with nothing just read says "No card was just read.";
  "No time was said" is not said for an unread time on the fast path; "add a task … you word it" is read by the fast path as his
  dictation (the paid check, SETUP §18; the prompt's lines 15 and 44 did not stop `add_task` there); the stage's field items A13 to A17 are in SETUP §23 only, in a subsection of their own, because
  `tests/test_assist_field.py` pins the page and the section to A1 to A12 (adding them to `factotum/web/assist-field.html` needs that
  test's `ORDER` widened, on purpose). Page (Task 5): Edit opens `/c/<id>` on every device (no editor inside the stack); not looked
  at: the checkpoint's Keep going pressed on a phone, 861 to 1279 px, dark mode, a real iPhone; 2B's page items (a) Chat keeping a
  thread's origin beyond ten, (b) the first follow look at load and (d) a line on Review naming a session held elsewhere, not taken.
  For stage 4 (the plan's "Carried to stage 4"): cards of kind `finding` and `prompt`, `GET /api/cards/next` played at a gap, a card
  on the opened task by its `task_id`, walking cards one at a time; a fast-path row for `quick`; capture that files a goal by a
  staged `part_of` link; `card_words`, `_waiting` and `_card` read kind `task` only. The three questions that are the OWNER's are
  2B's, above, unchanged by this stage.
- **Nothing leaves the machine but a question the owner said or said yes to** (2026-11-24, stage 4; design §6.1 B4, §6.4 L3;
  `outside.request`, `own_words`, `check_question`): a lookup goes at once (`confirmed_by` `own_words`) only when `own_words` finds
  EVERY word of the cleaned question in `aloud_turns.heard` of the turn that asked, read inside the write, never the model's account
  of what he said; the whole question is compared by its own tokeniser, and any character that is not an ASCII letter, digit, space
  or one of `OWN_MARKS`, a length over 200 or a domain-like word makes it not his own, so it is asked first. Never read it through
  `match.normalise` (the review's hold H1: that deletes non-Latin characters, so a phone number in Arabic-Indic digits counted as his).
  `check_question` refuses a question with an address, a handle, five digits in a run, a long token, a secret's prefix, a control or
  format character or a non-ASCII digit, before anything is stored (`tests/test_outside_pure.py::test_own_words_reads_only_the_heard_text`,
  `test_own_words_refuses_words_the_comparison_cannot_see`, `test_own_words_compares_the_whole_question_property`,
  `test_check_question_refuses_every_listed_form`; `tests/test_lookups.py::test_his_own_words_go_at_once_said_and_logged`,
  `test_a_question_with_a_word_he_did_not_say_asks_and_sends_nothing`).
- **No tool reaches `outside.confirm`, `edit_token` or `decline`; a model can never confirm a lookup** (2026-11-24; `outside.confirm`'s two
  callers, `aloud.assist._answer` and `POST /api/lookups/{id}/confirm`): the yes is the session question's single-use token (under
  `session.CONFIRM_KEY`, bound to the lookup and the SHA-256 of the STORED question, ten minutes, taken once) or, for a question he
  edited on the card, the row's own token minted by `/edit` only for the page holding the session and compared in constant time. A
  new caller is a hole: `tests/lookup_helpers.callers` follows every way a module can name the three (attribute, alias, `from …
  import`, `getattr`, `vars`, `__dict__`) and the any-surface test puts the stolen question back before every tool call of every
  surface (`tests/test_lookups.py::test_no_tool_on_any_surface_can_confirm_a_lookup`, `test_the_caller_scan_follows_every_way_of_naming_the_yes`,
  `test_the_token_is_the_question_asked_and_no_other`; `tests/test_lookup_routes.py::test_edit_and_confirm_only_from_the_holding_page`).
- **The web switches are OFF when absent and read at the moment something would leave** (2026-11-24, Ruling 1 of stage 4 and the
  fix round's H1; `outside.switches`, `_off`, `Lookups._take`): `assistant.web.enabled` and `assistant.web.fetch` default False (the
  design said on; one line each in `DEFAULTS` / `ON_WHEN_NEW` turns it, told at the deploy), in neither `PAID_SWITCHES` nor
  `ON_WHEN_NEW`. `switches` reads the config with the Settings rows fresh on the WRITING connection at the ask, at every yes (voice,
  tap, the edited confirm route) and at the worker's take, where `fetch` is the row's AND today's switch: an untick after the ask or
  the queue fails the lookup `off` with no reader and no egress row, and takes WebFetch away from a queued one. Never decide from
  what was stored at the ask (`tests/test_lookups.py::test_web_switched_off_after_the_ask_a_yes_sends_nothing`,
  `test_an_own_words_lookup_queued_then_switched_off_never_starts`, `test_read_whole_pages_switched_off_after_the_queue_takes_webfetch_away`,
  `test_request_reads_the_switch_fresh`; `tests/test_lookup_routes.py::test_the_edited_yes_after_web_lookups_were_switched_off_sends_nothing`;
  `tests/test_outside_schema.py::test_the_new_keys_and_their_defaults`).
- **The `egress` row is written before anything leaves, and a failed write sends nothing** (2026-11-24; `egress.write`, `Lookups._take`,
  `sources.call`): a lookup's row goes in the same write that marks it running, committed BEFORE `reader.run` (a failed write fails the
  lookup `refused`, no reader); a source call's session count and row are one `BEGIN IMMEDIATE`, committed before the request
  (`not_recorded` otherwise); `ok` stays NULL until known, and a start marks a lookup's row with no outcome `ok` 0
  (`outside.lost_at_start`). `what` is the question or the call's stripped arguments on one line, at most 300 characters; never a
  token, never a result (`tests/test_lookups.py::test_the_egress_row_is_written_before_the_reader_and_a_failed_write_starts_nothing`,
  `tests/test_sources.py::test_a_call_writes_its_egress_row_before_the_request`, `test_egress_write_records_what_left_on_one_line_and_never_commits`,
  `tests/test_lookups.py::test_a_start_marks_unfinished_lookups_lost`).
- **The reader is its own loop with one command line, an allowlisted environment and a start check that fails closed** (2026-11-24;
  `reader.command`, `env`, `run`, `outside.reader_check`): never `runner.run` (unchanged for every other kind), never `--bare` or
  `--resume`; `--tools` and `--allowedTools` exactly WebSearch (and WebFetch when whole pages are on), `--strict-mcp-config` with an
  empty server list, `--setting-sources ""`, `--disable-slash-commands`, `--max-turns 8`, `--max-budget-usd`, `--permission-prompts
  none`, `--settings` naming the one PreToolUse hook; the environment built FROM NOTHING out of `ENV_KEYS` (never os.environ less some
  names), the prompt on stdin, the working folder `<run_dir>/work` empty in a temporary folder outside the repository, removed after.
  An init whose tools are not exactly those, with any MCP server, any skill or an Agent tool, any call to another tool, a WebFetch
  of an address `public_url` refuses, a ninth model call, 2,000 events, a line over 2,000,000 characters or a result before the init
  kills the whole group and throws the answer away whole; the exact error stays in `runs.error` and `lookup-check` prints it, so a
  CLI change that ends every lookup is seen (`tests/test_reader.py::test_the_reader_command_is_exactly_the_design_line`,
  `test_the_reader_holds_the_question_and_the_date_and_nothing_else`, `test_an_init_with_another_tool_a_server_or_a_skill_ends_the_run`,
  `test_a_fetch_of_a_private_address_ends_the_run_and_its_answer_is_thrown_away`, `test_more_than_eight_turns_ends_the_run`,
  `test_a_line_over_the_cap_ends_the_run_at_the_cap`; `tests/test_lookups.py::test_a_failed_reader_leaves_a_failed_row_and_no_card`).
- **`public_url`'s resolver, the reader's Popen and the sources' transport are seams the suite stands in for** (2026-11-24;
  `urlcheck.RESOLVE`, `reader.POPEN`, `mcp_http.TRANSPORT`, `tests/conftest.py` `_no_real_resolve`, `_no_real_reader`, `_no_real_source`):
  each is read at call time; the suite resolves no real name, starts no real `claude` and reaches only 127.0.0.1; a test passes
  `resolve=`, `popen_=` or a transport. `factotum/urlcheck.py` imports the standard library only and runs by its path under
  `python -I` as the hook. DNS rebinding between `public_url`'s answer and WebFetch's own lookup is NOT closed (carried to stage 5)
  (`tests/test_reader.py::test_the_suite_can_start_no_real_claude_and_resolve_no_real_name`, `test_urlcheck_imports_the_standard_library_only`,
  `tests/test_mcp_http.py::test_the_suite_opens_no_real_connection_through_the_default_transport`).
- **A fetched finding needs its host in the run's record of what it fetched; `None` drops every one** (2026-11-24, the security
  review's fail-open fix; `outside.clean_findings(…, fetched_hosts=)`, `ReaderResult.fetched_hosts`): the record is the union of the
  hook's log and the stream's WebFetch hosts (so a hook that never runs, P1, still leaves the stream's); a search finding's address
  must be exactly a link this run's WebSearch results gave, its confidence at most medium. Always pass `res.fetched_hosts`
  (`tests/test_outside_pure.py::test_a_fetched_finding_is_kept_only_when_its_host_is_in_the_record_of_what_was_fetched`,
  `tests/test_reader.py::test_the_record_of_fetched_hosts_is_the_union_of_the_hook_and_the_stream`).
- **A finding stores its allowlist and is said from it, never as Factotum's or his** (2026-11-24; `cards.finding_body` at `make` AND
  on every read, `outside.HOST_RE`, `_claim`, `finding_sentences`, `say_card`, `card_for_model`): a claim over 45 words or 360
  characters (`CLAIM_KEPT_WORDS`, `CLAIM_CHARS`; the prompt asks for 30, `CLAIM_WORDS`: the fix pass kept the band after a real
  36-word answer was lost), with markup, an address, a phone number, a first-person word, `IMPERATIVE_RE` or `COMMAND_RE` (Factotum, a task
  number, "say apply", "accept it" …) is DROPPED, never mended or cut; at most three kept, two said; a host only in a plain host's
  shape (a non-ASCII one dropped at write and at read), said outside the quotes as words ("example org", since `speakable` says a
  dotted host as "a link"), the claim inside “…” with its own quote marks out, the lookup's task named from the database. A finding
  is never an `evidence` row, and the model gets it only as `card_for_model` (never its path) under `data`
  (`tests/test_outside_pure.py::test_clean_findings_drops_what_a_planted_page_writes`, `tests/test_findings.py::test_a_planted_finding_never_reaches_his_ear_as_factotums_or_his_tasks`,
  `test_a_stored_findings_host_is_a_plain_host_on_every_read`, `test_the_model_gets_the_finding_as_marked_data`,
  `tests/test_lookups.py::test_the_finding_cards_body_is_its_allowlist`, `test_a_lookup_writes_no_evidence_row`).
- **A finding is heard only through its tagged clips, and `cut` rides only with a finding's heard report** (2026-11-24, the merge
  c9ca953 and Task 5; `api._card_clips`, `_tag_reply`, `_card_said_here`, `cards.heard(cut=)`, `web/app.js` `aloudHeard(tag, cut)`): every
  clip of a finding's sentence carries `{card: id}`, whether said at a gap (`GET /api/cards/next`, noted for this page) or by "what's
  waiting" (`outside.say_card`, with or without the hint); the heard route asks `_card_said_here` FIRST (409 `not_said`), then marks a
  finding by `cards.heard` and a task card by `cards.mark_heard` (stage 3's body, byte for byte, no `cut`). The page reports heard at
  the finding's last clip's end and `cut: true` (said, not heard) when a press, a pause or a new reading cut one said at a gap. A finding
  is said only at a gap of an Assist-mode session on the page holding it, one a gap, at most two a session, never on the Review tab
  (`tests/test_finding_tag_routes.py::test_a_findings_clips_are_tagged_and_its_heard_report_lets_the_voice_act`,
  `tests/test_outside_page.py::test_a_finding_is_said_only_in_a_gap`, `test_heard_only_at_the_last_clips_end_and_cut_on_a_press`,
  `test_findings_never_on_review_and_review_aloud_unchanged`, `tests/test_findings.py::test_heard_whole_sets_the_card_just_said_and_cut_only_said_at`).
- **From a finding only an `add_note` Python builds is staged; nothing found on the web changes a task by itself** (2026-11-24;
  `outside.note_text`, `stage_note`, `note_yes`, `note_key`, `mcp_server.finding_note`): "Looked up {day}: {claim} ({host})." per
  finding, findings left off the end to fit 600 characters, a claim never cut; staged under `<task>:note-f<card>` (origin `said`,
  `assistant` or `page`), never a `set`, a close or a link. "Add that to the task" means the LOOKUP's task, "add it to this one" the
  focus; it stages at once only on the card just said and heard and a task read out, else the task's line and a `note` question; the
  model's `finding_note` takes only the card just said, and asks unless the task was read out; a task closed meanwhile is `note_closed`
  (`tests/test_outside_pure.py::test_note_text_is_pythons_and_never_cuts_a_claim`, `tests/test_finding_note.py::test_the_note_is_pythons_text_and_undo_takes_it_back`,
  `test_finding_note_takes_only_the_card_just_said`, `test_the_models_note_asks_unless_the_task_was_read_out`,
  `test_add_that_to_the_task_asks_when_the_announcement_was_not_heard`, `test_a_note_writes_no_evidence_row`).
- **A process's tools are decided once, at its start, and a Review-only session never gets the gate or a source** (2026-11-24, Planner's
  call 9; `mcp_server.aloud_names`, `Assistant._start`, `aloud_context`): 31 for a session with `assist_ok` 0 whatever is ticked; with
  `assist_ok` 1, `lookup_request` and `finding_note` while web lookups are on, and each ticked source's `src_*` read tools from the
  listing `source-check` stored (never fetched at the start), only names matching `SRC_NAME_RE` (letters, digits, underscore: a hyphen
  is refused) and never a Factotum tool's name. A tick takes effect at the NEXT session; an untick stops calls at once. The gate and
  source tools are assistant-only (no chat turn, connector or skill), and in Review mode answer `outside_review`
  (`tests/test_lookups.py::test_review_mode_and_review_only_sessions_have_no_lookups`, `test_a_review_only_session_is_stage_3s_with_web_on_and_a_source_ticked`,
  `test_the_kept_process_with_a_source_ticked_lists_only_factotums_tools`, `tests/test_sources_session.py::test_a_source_name_that_is_not_safe_or_is_factotums_is_not_offered`,
  `test_a_settings_change_takes_effect_at_the_next_session`).
- **A `src_` tool is called only through `sources.call`, as others' text that names no task** (2026-11-24; `mcp_server._src_call`,
  `sources.call`, `mcp_http.Client`): Assist mode with a Claude turn open (`moved_on` otherwise), at most `SESSION_CALLS` (40) a session,
  arguments at most 2,000 bytes stripped to the tool's schema, the result cut to the source's cap (1,000 to 20,000 characters, 8,000
  when none) with the token's value scrubbed, marked `data`, recorded (`assistant_read` kind `source`, the strip's "Reading {label}…")
  before it is handed over. The client speaks Streamable HTTP, follows no redirect, verifies TLS with no switch to turn it off, reaches
  https or loopback http only, reads at most 1 MB under a monotonic deadline and ignores proxies from the environment
  (`tests/test_sources.py::test_forty_calls_a_session_then_refused`, `test_a_result_is_cut_to_its_cap_and_marked_as_data`,
  `test_a_result_that_echoes_the_token_never_hands_it_on`, `test_unknown_arguments_are_stripped`,
  `tests/test_sources_session.py::test_a_source_tool_in_review_mode_refuses_and_sends_nothing`, `test_a_source_tool_with_no_claude_turn_open_sends_nothing`,
  `tests/test_mcp_http.py::test_no_redirect_is_followed`, `test_tls_is_verified_and_http_only_to_loopback`).
- **A source's token lives only in `.env`; Settings can only tick what the file declares** (2026-11-24; `sources._token`, `declared`,
  `allowed_problem`, `PUT /api/settings`): `token_env` names the variable and `_token` is the one place it is read; never in the YAML,
  a command line, a Settings value, an answer, an error text or an egress row. `assistant.sources` is file-only; `assistant.allowed`
  takes only a declared source's declared read tools, `enabled` and a cap, and a refusal is a 400 with a `sources.WORDS` sentence that
  writes nothing, not even the body's other keys; `auth: oauth`, a skill and a third party's source are refused. A bearer source
  whose token is not set CAN be ticked (rehearsed 2026-11-24): Settings says "The source's token is not set in .env." and it is not on
  (`sources.on`) until the token is there and the service restarted (`tests/test_sources.py::test_the_token_is_never_on_a_command_line_in_an_answer_or_a_row`,
  `test_settings_can_never_add_a_url_a_secret_or_a_write_tool`, `test_allowed_problem_refuses_every_listed_case`,
  `tests/test_mcp_http.py::test_the_token_goes_only_in_the_authorization_header`, `tests/test_source_check.py::test_source_check_never_prints_the_result_or_the_token`,
  `tests/test_sources_session.py::test_settings_route_refuses_a_bad_allowed_value_before_writing`).
- **The page draws others' words of stage 4 as text and never a link; the net's tables grow on purpose** (2026-11-24, Task 5;
  `findingCardHtml`, `lookupCardHtml`, `whatLeftHtml`, `sourcesSettingsHtml`): a claim, a host and path (no scheme is stored, so no
  `href`), a lookup's question and an egress row's `what` go through `esc`; findings and lookups are never drawn on the Review tab; an
  edited question is sent only by the page holding the session with the row's token (`TOKEN_USERS` `aloudLookupSend`); a lookup's
  older answer never overwrites a newer; the sources' controls save `assistant.allowed` whole and alone (a `GLUE_EDITS` exact edit of
  `renderSettings`); the four new `aloud` fields are on its one line, cleared by `aloudEnd`, each with an "aloudEnd forgets …" drift
  (`tests/test_outside_page.py::test_hostile_claims_titles_and_egress_rows_are_drawn_as_text`, `test_an_edited_question_is_sent_only_from_the_holding_page`,
  `test_a_lookups_older_answer_never_overwrites_a_newer`, `test_the_opened_tasks_findings_are_read_once_and_never_on_review`,
  `test_settings_sources_and_log_what_left`; `tests/test_aloud_page_parity.py`).
- **The prompt's "cannot search the web" holds in Review, review_only, and where the process has no `lookup_request`** (2026-11-24;
  `prompts/assistant.md`): one scope line after the pin pair, and the `finding_note` and `src_` lines say "in assist mode only"; every
  pinned line (`REQUIRED`, `NEW_RULES`) unchanged (`tests/test_findings.py::test_the_finding_note_and_src_lines_hold_in_assist_mode_only`,
  `tests/test_assist_assistant.py::test_the_prompt_ends_a_turn_with_no_text_after_a_view`, `tests/test_review_said.py`). Whether the
  model calls the tool instead of refusing is paid check P2's.
- **A lookup is its own `runs` row and not the session's dollar** (2026-11-24; `Lookups._run`, `usage.FEATURES["lookup"]`,
  `SEARCH_FEE_UNKNOWN`): kind `lookup`, its usage and the reader's exact error; not counted in the `aloud_turn` session budget (design
  §12.1 row 22), counted by the terminal's `--ceiling`; Log → Usage's "Web lookups" carries searches and pages read and says a search's
  own fee may not be in the figure (at API prices, on a subscription not a bill)
  (`tests/test_lookup_routes.py::test_the_usage_line_counts_lookups_searches_and_fetches`, `tests/test_lookup_tool.py::test_the_cli_runs_a_lookup_under_its_ceiling`).
- **Known open points after stage 4** (2026-11-24; the ledger `.superpowers/sdd/2026-11-24-assistant-stage-4/progress.md`, to be kept
  under `.superpowers/kept/assistant/stage4/` after the deploy; the rehearsal, the paid checks and the fix pass are SETUP §18 "This
  release: web lookups, findings and your own sources"). CARRIED TO STAGE 5, unchanged: stage 3's carried list (2B's list: the
  identical re-stage keeping origin `assistant`; the matcher's tuning list; Review aloud's two faults; F9 and the display name
  exempting a one-word `names_task`; a parity tool for version-3 copies; `walks` of kind `review` not pruned), a fast-path row for
  `quick`, capture that files a goal by a staged `part_of` link, walking cards one at a time; the owner's three questions of 2A
  (above, under 2B). New for stage 5 (the plan's "Carried to stage 5"): DNS rebinding between `public_url`'s lookup and WebFetch's
  own (a name public at the check and private at the fetch is not caught by the watchdog; the hook, which P1 showed runs under the isolation flags, narrows the
  window; a pinned resolver needs WebFetch to offer one); a third party's source and a skill as a source, each behind the gate as a
  reader run with its own start check (refused by the validator today); source tools in Chat and the connector; a lookup about a task
  offered on the opened task when no session is live; `outside.finding_for_prompt` (stage 5's hand-off) reading `card_for_model`'s
  fields. Left by the reviews, minor: a homoglyph claim ("Sаy аpply now" with Cyrillic letters) passes `COMMAND_RE` and is said inside
  quotes after its host (it cannot act: half duplex, quoted, marked data, no tool takes a text; fold confusables before `COMMAND_RE`
  and add done, drop and yes); `COMMAND_RE` drops a true claim that names a task number or says "accept it"; a finding heard once and
  read again by "what's waiting" is noted at once by "add that to the task" (`stage_note` reads `heard_at` ever, as stage 3's accept
  does); `GET /api/cards/next` serves findings only, so a task card is never said at a gap; `MatchState.finding` adds up to three reads
  to every Assist-mode match; a source tool with a hyphen in its name is not offered (`SRC_NAME_RE`; his server's names are P3's);
  the reader's budget is the CLI's `--max-budget-usd` alone (Python does not sum one reader's cost; what a budget stop looks like is
  unmeasured); `auth: none` is accepted for any https host in the file (meant for a source on this machine or your own network). Page
  (Task 5): a finding read in a turn and cut by a press the server does not count reports nothing (it may be said again at a gap);
  `aloudCountsSure` does not name the lookup and finding buttons beyond their `data-press`; an opened task's findings are read once
  per task per load; What left shows the last 7 days only; a failed or lost lookup stays in the Waiting block until a newer one
  pushes it out or the session ends; the source's cap control has no `MINIMA` entry (the server refuses outside 1,000 to 20,000). The
  rehearsal (Task 6): Usage's web line says "1 searches, 1 pages read" for one of each; in the window the new Settings section is
  drawn on the old server and a tick there answers 400 "… is not a Settings key …"; after a rollback the old build's Usage names the
  lookup runs by the raw kind `lookup`; the field items A18 to A21 are in SETUP §23 only (`tests/test_assist_field.py` pins A1 to A12).
  Measured by the lead's paid checks (SETUP §18, P1 to P3, $0.52): the hook runs under `--setting-sources ""` when a page is
  fetched; the real init passes the start check (tools exactly WebFetch and WebSearch, `skills` and `mcp_servers` present and
  empty); the login works with the allowlisted environment; the model calls `lookup_request` in his words and Factotum asks
  first when it added a task's words; his Claude Context server's twelve read tool names pass `SRC_NAME_RE`. Found there and
  fixed in the fix pass (`22bffd6`): a claim over the limit lost the whole answer (kept up to 45 words now, `DROP_REASONS` in the
  run's summary); a reader reply with prose around it failed `no_answer` (`reader.find_reply`); and, the whole-stage review's
  one hold, a reader that ended with no reported cost counted nothing against the money bounds (`outside.counted_usd`, used by
  `Lookups.bounds` and `__main__._lookups_spent`: a new sum of lookup spend goes through it, never `SUM(cost_usd)`). Still
  unmeasured: whether WebSearch appears as a `server_tool_use` block; one `message.id` per model call; a failed WebFetch's text;
  `finding_note` called by the model with the card. Known and left: `assistant --lookups` sets the web switch only in its own
  process, so for a paid check web lookups are switched on in the COPY's own config or Settings (the model's tool process reads
  those); the budget a reader was really given is not stored, so a costless run counts the configured budget; the voice says
  nothing for a failed lookup (its card shows it); a finding is not said while he is speaking (`aloudGap`).
  Open defaults for the OWNER, told at the deploy: the web switches off until he ticks them (Ruling 1; the design said on); "Read
  whole pages" a second tick; a source's tick reaching only the next session.
- **The wrapper is six verbs and its own file; Factotum decides nothing on the machine** (2026-11-24, stage 5; version 2 since hand-off
  approval, 2026-11-25; `tools/factotum-handoff`,
  `tests/test_handoff_wrapper.py::test_the_wrapper_refuses_everything_outside_its_six_verbs_and_its_file`, `::test_a_file_with_folders_is_refused`,
  `::test_a_malformed_request_assertion_or_check_is_exit_2_and_writes_nothing`): `describe`, `check` (its path on stdin), `request <hid>`,
  `approve <hid>`, `status <hid>`, `stop <hid>` (`start` gone), every token whole against its pattern (`handoff_machines.PATTERNS`
  and `VERBS` / `ARGS` are the wrapper's own, read by `test_the_patterns_are_the_wrappers`), from `SSH_ORIGINAL_COMMAND` over SSH and
  argv locally; `check`, `request` and `approve` take ONE JSON object on stdin (at most 450,000 bytes, checked key by key); anything
  else is one line on stderr and exit 2, nothing written. `supervise` is not a verb (refused under SSH). Every limit (`limits.most`,
  `where`, `max_budget_usd`, `uncapped`, `max_hours`, `max_running`) and the passkeys it trusts (`approve`) are THAT machine's
  `~/.config/factotum-handoff/config.json` (0600 in a 0700 folder, the wrapper, its folder and the programs it names writable by the
  owner alone, or it refuses, never tightens); a file that still lists `folders` is refused (`config`); the wrapper never writes its
  file, and no code of Factotum's does (`tests/test_handoff_surfaces.py::test_no_code_of_factotums_writes_a_machines_file_and_its_verbs_are_the_wrappers_six`).
  Every run starts from the folder's LOCAL DEFAULT BRANCH
  (Ruling 1; `test_every_run_starts_from_the_local_default_branch`), never HEAD, and a `branch` run is refused `wrong_branch` off it.
  `detach: setsid` is the suite's route only (`test_route: true` AND `FACTOTUM_HANDOFF_TEST_ROUTE=1`, which Factotum's environment
  never carries: `env_for` drops it); a real machine runs each session in a `systemd-run --user` unit with `RuntimeMaxSec` and
  `KillMode=control-group`. A run is known by identity (boot id and start ticks), never a bare pid; one whose identity cannot be read
  holds its slot and Stop kills nothing. Its own git runs through `git_cmd` only, with the repository's dangerous config refused
  (`config_danger`, again before each state-changing command): a new git verb in the wrapper re-runs the planted-config table.
- **The prompt travels on stdin only** (2026-11-24; since 2026-11-25 inside `request`'s JSON object; `handoff_machines.call`,
  `stdin_of`, the wrapper's `read_object` / `request_of`;
  `tests/test_handoff_machines.py::test_call_builds_only_validated_tokens_and_puts_the_prompt_on_stdin`, `::test_call_puts_json_on_stdin_for_three_verbs_only`,
  `tests/test_handoff_wrapper.py::test_the_prompt_comes_from_stdin_only_and_is_bounded`, `::test_a_prompt_of_the_largest_escaped_form_fits`):
  `call` REQUIRES stdin for `check`, `request` and `approve` (a dict serialised there with `ensure_ascii=False`, `allow_nan=False`, or
  bytes that are one JSON object; UTF-8, non-empty, at most `REQUEST_MAX` 450,000 bytes, no NUL, else `MachineError("refused")` before
  `RUN`) and refuses any stdin for the other three; the prompt inside is at most 65,536 bytes of UTF-8 with no NUL; never in argv, a
  file name or an environment variable; the wrapper writes it 0600 and hands it to `claude -p` on stdin.
- **`handoff_machines.call` is the ONE function that reaches a machine, and `RUN` is the suite's guard** (2026-11-24; `argv`, `env_for`,
  `tests/conftest.py::_no_real_machine`, `tests/test_handoff_schema.py::test_the_suite_cannot_reach_a_machine`): both routes (ssh and
  the local wrapper) go through `handoff_machines.RUN`, which the suite replaces with one that raises; a test that needs a machine uses
  the `fake_machine` fixture (`answer(verb, value)`, `calls`). The SSH argv and the environment are fixed (`ssh -T -i <key> -o
  IdentitiesOnly=yes -o IdentityAgent=none -o BatchMode=yes -o StrictHostKeyChecking=yes …  -o ControlPath=none [-l user] -- <host>
  <verb> <args>`; `PATH`, `HOME`, `LANG`, `LC_ALL`, `USER`, locally also `XDG_RUNTIME_DIR`, `DBUS_SESSION_BUS_ADDRESS`): nothing of
  `.env` reaches a machine. A mutation sweep must never disable the guard in a way that lets the real seam run (Task 3's sweep once ran
  `ssh` against the fixture's `.invalid` host). No machine name, host, user, wrapper path, folder key or repository appears in
  `factotum/`, `tools/` or `tests/` but the fixture YAML (`test_no_machine_or_host_name_in_code`).
- **`handoff.request` has ONE caller, the send route, and `handoff.approve` ONE, the approve route; only the page's taps get there**
  (2026-11-24 for stage 5's `start`; 2026-11-25 for the two that replace it; plan's Global Constraints;
  `tests/test_handoff_surfaces.py::test_the_source_has_one_send_and_no_surface_names_it`, `::test_every_way_of_naming_the_send_reaches_only_its_route`,
  `::test_the_send_scan_follows_every_way_of_naming_a_function`, `::test_no_tool_on_any_surface_and_no_word_can_send_a_handoff`):
  `POST /api/handoffs/{id}/confirm` mints the token after the row's state and hash and a FRESH readiness check, `POST …/send` takes it
  (`handoff.take`) inside one write that also makes the request row and writes the `egress` row, then calls `handoff.request` with
  nothing held; `POST …/approve` claims the row, then calls `handoff.approve` with nothing held; `POST …/refuse` calls `handoff.refuse`.
  No tool on any surface, no chat turn and no spoken word reaches `confirm`, `take`, `request`, `approve` or `refuse`, however they are
  named (`from … import … as`, a module alias, `getattr`, a bare reference, `vars`, `__dict__`: `tests/lookup_helpers.callers`, generic
  over the module); "send it" is answered "Sending needs a tap on the screen." and changes nothing.
- **The token is bound to everything the sheet named, and its `by` is `tap`** (2026-11-24; since 2026-11-25 also the path, the default
  branch, the allow list and the model; `handoff_brief.binding`, `handoff.confirm`, `take`, `_row_binding`;
  `tests/test_handoff_send.py::test_the_send_starts_exactly_what_the_sheet_named`, `::test_a_card_changed_after_confirm_is_not_sent`,
  `::test_a_token_is_single_use_tap_only_and_lapses`, `::test_a_token_dated_in_the_future_is_lapsed_at_the_send`,
  `::test_a_folder_moved_in_the_config_after_confirm_is_refused_at_the_send`, `tests/test_handoff_brief.py` (the four new bound fields),
  `tests/test_handoff_approval.py::test_the_request_carries_exactly_the_card`): the prompt (as
  stored: the stored prompt and its SHA-256 are the truth, never rebuilt at the send), the machine, the folder, where, may, budget,
  hours, the mark, the path, the default branch, the allow list and the model (the last four copied from `handoff.folders` at the
  confirm; `take` refuses `stale` when the folder no longer says the same); `secrets.token_urlsafe(32)`, only its SHA-256 stored, compared with `hmac.compare_digest`, single use, five
  minutes (60 s of slack the other way); a newer confirm, a PUT, a revise or a discard drops the others. Settings change only through
  the PUT: a confirm whose settings are not the card's is `stale`. A spoken send (Later) would come with `by` `said`, refused today.
- **The `egress` row is written before the wrapper is called; no lock is held across a machine or a push** (2026-11-24; since
  2026-11-25 `request`, `approve`, `refuse` and the notification too; `handoff.take`, `request`, `approve`, `refuse`, `stop`, `poll`,
  `api.handoff_send`, `handoff_approve`, `_push_approval`; `tests/test_handoff_send.py::test_no_lock_is_held_across_the_machine`,
  `tests/test_handoff_approval.py::test_no_lock_is_held_across_the_request_the_approve_or_the_push`,
  `tests/test_handoff_tracking.py::test_poll_holds_no_lock_across_the_machine`): the send writes and commits, lets go of `commit_lock`,
  calls the wrapper, then writes what it answered, then pushes on a connection of its own; the approve claims and commits, calls the
  machine, then writes; confirm's readiness check, Refuse, Stop, Check now, the folder check and the poll's `status` the same. A
  write to a LIVE row must change `updated_at`, or the poll's compare-and-set does not see it.
- **Others' words only inside the fence** (2026-11-24, Ruling 3; `handoff_brief.data_section`, `boundary`, `handoff._quotes`;
  `tests/test_handoff_brief.py::test_others_words_appear_only_inside_the_fenced_data_section`,
  `::test_his_own_tasks_notes_are_fenced_and_cannot_close_the_fence`): a quoted finding, an evidence row, another's task and a Manual
  task's own notes go only inside `---- QUOTED h<id> <8 hex> ----`, every line behind "| ", every copy of the fence's name removed
  first; the fence name is random per draft. The model's goal, steps and done_when are REFUSED when over a limit or shaped like a
  heading, a rule, a quote or the fence (`check_fields`, `_SHAPED`), never cut or mended; `quote` takes only refs the session read.
- **The mark counts kinds; the copied-line flag compares hashes** (2026-11-24, Planner's calls 6 and 7; `handoff_brief.mark`, `copied`,
  `mcp_server._record`'s `runs_json`; `tests/test_handoff_brief.py::test_the_mark_counts_kinds_and_names_nobody`,
  `::test_copied_flags_an_eight_word_run_and_nothing_shorter`): "Drafted after reading two mails and one web finding", never a sender's
  name (a display name is a stranger's text said in the server's voice); a step that repeats an 8-word run of what the session read is
  marked "repeats words it read", never refused; no stranger's text is stored twice (16-hex hashes, at most 4,000 a row).
- **What Factotum says after a draft is its own, from the row** (2026-11-24; `handoff.drafted_words`, `goal_span`,
  `assistant._after_handoff`; `tests/test_handoff_draft.py::test_the_drafted_sentence_never_says_a_models_or_a_strangers_words`): the
  machine's or the repository's name from the config, the goal inside “…” only as HIS run of words of that turn, the mark; the model's
  words after `handoff_draft`, `handoff_revise`, `which_folder` or `off` are released unsaid.
- **`REVIEW_LABELS` and `REVIEW_ORDER` are unchanged; the new reasons live in `MORE_LABELS` and `ORDER`** (2026-11-24, the plan's Global
  Constraints; `lifecycle.MORE_LABELS`, `ORDER`, `label`, `labels_shipped`;
  `tests/test_handoff_review.py::test_the_shipped_labels_gain_handoff_only_when_an_item_has_it`,
  `::test_review_answers_are_unchanged_with_the_new_reason`, `tests/test_handoff_fixpass.py::test_a_lost_handoff_has_its_own_label_on_review`):
  the golden file records the View's WHOLE labels dict and `tests/test_review_said.py:200` pins `REVIEW_ORDER`, so a new reason is a
  `MORE_LABELS` key shipped only when an item carries it (the pass's View and `GET /api/review` both ship `labels_shipped(entries)`,
  which is `REVIEW_LABELS` itself otherwise) and a rank in `ORDER` (`handoff_lost` then `handoff`, just before `new`); every ranker reads
  `ORDER`. A new reason of a later stage goes the same way, or it is a deliberate re-recording.
- **A finished hand-off writes no batch and closes nothing; nothing is suggested on it** (2026-11-24, Q5; `handoff.end`,
  `recommend._rule`, `planner.py`'s two kind lists; `tests/test_handoff_review.py::test_a_finished_handoff_brings_its_task_to_review_and_writes_no_batch`,
  `::test_no_answer_is_suggested_for_a_handoff_item`, `::test_a_report_saying_all_done_changes_nothing_and_suggests_nothing`,
  `::test_the_planner_never_sees_a_handoff_row`): one `runs` row, one `handoff_finished` evidence row (with a task), no batch, tray or
  `changes` row; `recommend` none and `held` "Nothing is suggested. A session's own report is not proof."; the planner leaves the kind
  out of both its evidence reads (an older build's planner does NOT: SETUP §18's back-out judges those rows first). The report is
  others' words everywhere: `esc()` inside “…” on the page, `flat` / `_quoted` and `from_others` in speech, `{text, data}` to the model
  (`task_get` marks it too), terminal escapes taken out before control characters (`handoff_machines.clean_text`).
- **`handoff.enabled` is OFF when absent, in neither `PAID_SWITCHES` nor `ON_WHEN_NEW`, and the text "true" is off** (2026-11-24, call 1;
  `config.DEFAULTS`, `handoff_machines.enabled` (`is True`); `tests/test_handoff_schema.py::test_the_new_keys_and_their_defaults`,
  `tests/test_handoff_machines.py::test_off_reaches_nothing`): off, the four tools are not offered, every hand-off write but Stop
  (and since 2026-11-25 Refuse, the passkey routes, a machine's switch and a folder's edit and removal; adding or checking a folder
  needs the switch on) answers 409 `off` and no readiness check
  runs; a hand-off already running is still polled (`handoff._reaching` forces the switch on
  for `status` and `stop` only) and Stop still works. The file-only keys (`ssh_key`, `known_hosts`, `check_timeout_s`, `poll_seconds`,
  `stall_minutes`, `machines`) keep their literals in code and the three YAML files; a machine's `route` is required (no default).
- **A card is used up only once a run is known; a request that starts nothing leaves a draft; a lost answer is not "Nothing ran"**
  (2026-11-24, stage 5's Ruling 4 and the 3+4 review's HOLD 1; rewritten 2026-11-25 by hand-off approval and the fix pass's follow-up;
  `handoff.requested`, `approved`, `_use_card`, `_back_to_draft`, `_back_to_waiting`, `apply_status`;
  `tests/test_handoff_send.py::test_a_refused_request_is_a_draft_and_its_egress_row_says_so`,
  `tests/test_handoff_approval.py::test_an_untouched_refusal_returns_the_draft_with_its_reason`, `::test_a_launch_that_had_begun_uses_the_card_up`,
  `::test_a_lost_approve_answer_is_starting_for_the_poll`, `::test_a_refused_or_lost_request_returns_the_draft_and_stops_the_number`,
  `::test_a_starting_row_the_machine_still_holds_pending_waits_again`,
  `tests/test_handoff_tracking.py::test_an_unread_start_that_stays_unknown_is_lost_track_of_never_nothing_ran`): a request the machine
  refused, his Refuse, a lapse and an approval refused before the first change ("nothing was touched": `touched: false`) leave the card
  WAITING and the hand-off a draft with its reason, to send again as a new request; only an approval answered `started`, one refused
  after the launch had begun (`touched: true`: `failed` / `not_started`, the card offering Copy and "Ask for a new draft"), and a
  claimed row the poll finds running, ended or `lost` use the card up (`_use_card` has no other caller, and none of those rows comes
  back to awaiting or a draft). An approval whose answer was lost stays `starting` (it may have run), the card NOT used up; the poll
  believes the machine's `pending` for it only once the claim is two minutes old (then back to `awaiting`, or a draft `lapsed` with a
  stop, `approved_by` cleared); still unknown after two minutes it is `lost` / `unreachable`, and Stop reaches it (`stoppable`).
- **Five failed polls end a run `lost`, and a lost row is not polled again** (2026-11-24, Ruling 5; `handoff.LOST_AFTER_FAILURES`;
  `tests/test_handoff_tracking.py::test_a_bad_answer_or_another_machine_never_ends_a_run_as_finished`): Stop still reaches it; its report
  is not collected (slow re-polling is carried). Removing the `handoff` block or a machine from the file loses track of its live runs.
- **A hand-off is read by its card's id, and a prompt needs no task** (2026-11-24, Ruling 8 and the review's S3; `handoff.of_card`,
  `GET /api/cards/{card_id}/handoff`, `GET /api/handoff/live`, `openCard`'s `handoffCardRead`;
  `tests/test_handoff_fixpass.py::test_a_prompt_cards_handoff_is_read_by_the_card_id`,
  `tests/test_handoff_page.py::test_a_sent_card_is_reached_from_any_tab_and_the_live_ones_are_listed`): every card's page asks the
  server; `ui.cardHo` (this tab's sessionStorage) is only a shortcut until the answer, and a 404 removes it. Today lists the awaiting
  (since 2026-11-25), live and lost-track hand-offs; the stack's Waiting block does not (it is the frozen controller's).
- **Only a pointer's click on the sheet's Send sends, 600 ms after the sheet was drawn; Send to… is only on the full card** (2026-11-24,
  the review's S1 and S4; `HOFF_SETTLE_MS`, `hoffMore.sheetAt` / `sheetDown`, `handoffClick`, `handoffDismiss`, `handoffBusyDraw`,
  `promptCardHtml`'s `canSend && o.full`; `tests/test_handoff_page.py::test_a_second_tap_on_send_to_never_sends_through_the_sheet`,
  `::test_the_compact_card_offers_no_send`, `::test_send_needs_confirm_then_a_tap_on_the_sheet`): the click counts only when its
  pointerdown landed on the sheet's Send since the draw and at least 600 ms after it, with `isTrusted` and a click count; any other
  press or any key shuts the sheet (a keyboard can never send); a timer or a poll only reads; Send to… is disabled and reads "Checking
  the machine…" while its confirm runs. The hash sent is the one DRAWN (`data-sha`); an edit is PUT first and its answer must be the
  text he read. A prompt card is never drawn on Review (`aloudWaitingHtml`'s filter, the one controller edit), and the hand-off's
  page code names nothing else of the controller. The compact card's own "Send to…" (2026-11-26, the owner did not find Send) is
  only an opener: `data-card-act="edit"` with `data-ho-opener`, which `aloudCardTap` turns into `openCard` and nothing else (no
  route, no machine, no token); the page it opens asks the machine's readiness as Edit's does. Never give it `data-ho-act`.
- **A machine's readiness is kept for display with its time; only a fresh check allows a send** (2026-11-26; `handoff_machines._LAST`,
  `last_ready`, `handoff._cached_ready`, `_ready_public`, `folders_ready`, the page's `handoffReadyWords`, `handoffAutoCheck`;
  `tests/test_handoff_readiness.py`): the newest answer per (machine, folder) lives as long as the process, whatever the config's
  fingerprint (a folder changed in Settings used to drop every cached answer at once, so a plan draft could not be raised to act),
  and is shown "ready · checked 3 min ago"; "not checked yet" only when never asked. It feeds the card's pickers and Settings only:
  the confirm makes its own fresh check, and `_confirmed_ready` (the approval's ids) reads the fingerprinted `_READY` within
  READY_CACHE_S. A machine switched off is a card's `problem` whatever it answered before. Background checks (Settings opened, a
  draft's own page opened) go through Check now's route at most once a minute per machine from one page; a draw never posts
  itself (Settings' first draw after an opening schedules them for after it, `hoffMore.setOpen`, cleared by `render` off Settings).
- **A tap on the tab row shows the tab's top** (2026-11-26; the listener on `#tabs`, `tests/test_tab_scroll.py`): `go()` never moved the
  window, so a long tab's scroll carried over and Today came back drawn at its bottom on a phone. The scroll is reset after `go()`
  pushed the address (Back restores the tab left) and never on Chat, which scrolls itself; `go()` itself is unchanged (a jump to a
  row and Chat's links rely on it).
- **Nothing Factotum holds can approve a run** (2026-11-25, hand-off approval's anti-goals; `tools/factotum-handoff` `assertion_ok`,
  `challenge_of`, `_approve`; `tests/test_handoff_p256.py` (the published P-256 vectors, an independent signer, `assertion_ok` part by
  part), `tests/test_handoff_wrapper.py::test_request_starts_nothing`, `::test_approve_starts_exactly_what_was_requested`,
  `::test_an_approval_is_single_use`, `::test_a_bad_signature_changes_nothing_and_the_fifth_drops_the_request`,
  `::test_what_changed_since_the_request_is_refused_untouched`, `::test_a_store_edited_on_disk_after_the_request_is_never_launched`,
  `tests/test_handoff_surfaces.py::test_no_code_of_factotums_writes_a_machines_file_and_its_verbs_are_the_wrappers_six`): a run starts
  ONLY at the wrapper's `approve`, after an ES256 signature by a key in THAT machine's file over a challenge covering everything the
  run uses (a fresh nonce, the real path, the origin URL the wrapper read, the default branch, where, may, budget, hours, the uuid, the
  allow list, the model, the prompt's hash), the challenge worked out again from the stored request at the approval, used once. No
  trusted folder, no remembered approval, no fallback, no switch; Factotum has no code path that writes a machine's file or makes an
  assertion (the page passes the browser's answer on, the routes only clean it). A new verb, a new key in the file or a new field of a
  run joins the challenge or is refused; never "trust" something because Factotum sent it.
- **The approve route CLAIMS the row before it reaches the machine** (2026-11-25, the fix pass's Ruling 12; `handoff.claim`, `held`,
  `api.handoff_approve`; `tests/test_handoff_approval.py::test_approve_claims_the_row_before_the_machine`,
  `::test_a_refuse_that_wins_the_race_means_the_approve_calls_no_machine`, `::test_a_failed_write_after_a_launch_leaves_starting_and_the_poll_finds_the_run`,
  `::test_a_second_approve_answers_the_state_the_first_left`): inside `held(hid)` (one approve, refuse or lapse of a hand-off at a time in
  the process) the press is counted first, Settings read again (`changed_since`: a switched-off machine or a changed folder drops the
  request with a stop and returns the draft, never approved), then ONE committed compare-and-set from `awaiting` THAT request (the
  page sends `request_id`) to `starting`, and only then the machine; a Refuse or a lapse that won the race leaves `{already: state}`
  and NO machine call, a `starting` row answers Refuse `busy`, and a write that fails after a launch leaves `starting` for the poll
  (never an `awaiting` row that later lapses as "Nothing ran" while a session runs). Never reorder these steps or approve from a read
  taken before `held`.
- **The approval block never fails open and shows what is signed as it is** (2026-11-25, the fix pass's FIX 4; `handoff.clean_summary`,
  `_exact`, `approval_public`, `web/app.js` `handoffSummaryWhole`, `handoffApprovalWhy`, `handoffApprove`;
  `tests/test_handoff_approval.py::test_the_summary_is_kept_as_the_machine_read_it_or_refused_whole`,
  `tests/test_handoff_page.py::test_an_incomplete_summary_offers_refuse_only`, `::test_the_path_is_drawn_as_it_is_and_the_read_mark_is_in_the_block`,
  `::test_no_passkey_on_this_device_offers_refuse_only`, `::test_approve_asks_the_passkey_first_then_posts`, `::test_approve_keeps_the_sheets_settle_rule`,
  `::test_the_approval_draws_the_machines_summary_as_text`, `::test_approve_is_only_on_the_cards_own_page_and_never_on_review`): the
  path, the remote, the earlier remote and each allow entry are kept CHARACTER FOR CHARACTER (two spaces stay two) and a summary with a
  control character, a line or paragraph separator, or one not text in them is refused whole (a draft `unreachable` and a stop);
  Approve is offered only on a WHOLE summary (path, remote, default branch, where and may of their sets, hours a number, a prompt hash
  equal to the card's), on this page's host as `rp_id`, with an id both sides know, before the expiry; else a line and Refuse only. It
  is drawn from the MACHINE's summary through `esc()`, never a link, never Factotum's idea of the folder. `navigator.credentials.get` is
  the FIRST call in the tap (no await, fetch or timer before it: iOS loses the gesture), and a pointer's click counts only 600 ms after
  the block was first drawn for that challenge.
- **At exit 2 a machine's refusal is a KEY from a fixed table, never its words** (2026-11-25, the fix pass's Ruling 13;
  `handoff_machines.REFUSE_KEYS`, `refusal_key`, `MachineError.key`, `WORDS["file_refused"]`;
  `tests/test_handoff_machines.py::test_the_refusal_keys_are_the_wrappers`, `::test_an_old_machine_file_says_so_and_garbage_says_nothing_more`,
  `::test_every_refusal_key_has_a_sentence`): `call` reads at most 64 bytes of stderr and takes only the exact line `factotum-handoff:
  refused: <key>` with a key of the wrapper's own (`REFUSE_KEYS` is read from the wrapper's source by the test); anything else is None
  and never repeated. A `config` refusal of `describe` is "That machine's own file was refused. …" (a file that still lists folders, or
  one others can write); its words name the place without a tilde because `speakable` would mangle one. A new refusal in the wrapper
  joins `REFUSE_KEYS` (and `REQUEST_WHY` with a sentence) or the test fails.
- **`handoff.folders` and `handoff.machines_off` are checked on BOTH write paths, and an orphan is kept** (2026-11-25; Ruling 10, Ruling
  14; `handoff_machines.folder_entry`, `folders_problem`, `entry_problem`, `machines_off_problem`, `orphans`, `api._save_folders`,
  `PUT /api/settings`; `tests/test_handoff_folders.py`, `tests/test_handoff_approval.py::test_the_folder_routes`,
  `::test_an_orphaned_folder_entry_never_jams_settings`, `tests/test_handoff_page.py::test_orphaned_folders_are_listed_with_remove`):
  the dedicated routes and the generic PUT refuse a bad value whole (400, nothing written); the folder routes validate only the entry
  they touch, so an entry of a machine the file no longer names stays as stored, unoffered, listed with Remove (matched case-blind,
  and by alias too). A folder's `path`, `repo` and `default_branch` come from the machine's `check` at the add and are never typed; the
  edit takes no path, machine, key or repository. A machine's `folders` in `config/factotum.yaml` are not read (`file_folders`). The
  generic PUT can still store a typed path or repository (carried: harmless to the boundary, the machine signs what it reads).
- **The stored passkey decides nothing** (2026-11-25; `factotum/passkeys.py`, `handoff._approval_of`, `_label_of`;
  `tests/test_passkeys.py`, `tests/test_handoff_approval.py::test_the_passkey_routes`, `tests/test_passkey_page.py`): the `passkeys`
  table lets the page name the credentials to ask for and show the block to paste, and labels who approved; a machine trusts only its
  own file's keys. Removing one in Settings changes nothing a machine checks (a lost phone is removed from every machine's file). The
  enrolment's public key is a P-256 point checked on the curve; it is the app's future Face ID lock's store too, so keep it named for no
  one feature.
- **A notification's tag is short, like `ho-12`** (2026-11-25, the design's section 10; `handoff.approval_notice`;
  `tests/test_handoff_approval.py::test_the_notice_lives_as_long_as_the_request`): Apple's push service once answered 400 to a
  notification tagged `passkey-check` and accepted the same one tagged `test` (unexplained, one failure and one success); the approval's
  is `ho-<request number>`, with no buttons, urgency high and a TTL of the request's seconds left (60 to 3600). Keep new tags as short.
- **A wait never greps its own command line** (2026-11-25, as 2026-11-24's "ONE look"): a loop that waits for a server, a run or a
  suite by `ps … | grep` finds itself when its own text names what it looks for; look once, or use the tool's own notification.
- **A new voice command needs its guide entry or its `NOT_LISTED` line** (2026-11-24, Task 7; `aloud/guide.py`;
  `tests/test_voice_guide.py::test_every_command_the_matcher_knows_is_listed_or_left_out_on_purpose`,
  `::test_every_listed_phrase_is_taken_by_the_real_matcher`, `::test_a_phrase_from_a_table_is_the_tables_own_text`): every key of
  `COMMANDS`, `SESSION_ASKS`, `MODE_ASKS`, `WALKS`, `CARDS` and `CAPTURES` (and the pattern tables' forms) is in `ENTRIES` or in
  `NOT_LISTED` (keyed `"<TABLE>:<key>"`, with the reason); every listed phrase is run through the real `match.match_in` in its named
  state (`state_for`) and must be taken as its entry says; a phrase that comes from a matcher table is read from the table BY KEY
  (`build_entries`, `_take`, `_PREFER`), never retyped, so a renamed command cannot leave a stale line on the screen.
- **The guide's page code never reads `aloud.`, and it catches its own presses first** (2026-11-24, Rulings 6 and 7; `voiceGuideCapture`
  on `window` in the capture phase; `tests/test_voice_guide_page.py::test_the_guide_never_touches_the_voice_controller`): a pointerdown on
  `#voice-guide` or on `a[data-vguide]` is stopped before the document's capture listeners (`aloudPress` would hush a reading, the page's
  `pressing` flag, `handoffDismiss`), and while it is open a trusted key outside a text box acts on nothing beneath (a dispatched
  earbud key is not trusted and goes on). The control stands in the header and in Settings, never inside `#aloud` (Review aloud's bar
  is held byte-equal; a button there would be a deliberate change with a new frozen recording); the Settings link is one declared
  `GLUE_EDITS` edit; `/help` is in `api.SHORTCUT_PATHS` and `/help/voice` has its own route. `GET /api/voice/guide` reads only, on its
  own `query_only` connection, and counts no press.
- **A desktop row's chips are capped, its name has a floor** (2026-11-26, `app.css` `.row .main`:
  `22px minmax(min(16rem, 100%), 1fr) fit-content(55%) auto`; `tests/test_settings_nav.py::test_a_rows_chips_are_capped_and_its_name_keeps_a_floor`):
  with the chips' track `auto`, eight chips took their whole line and the name was left 80 px wide, broken inside its words
  (`overflow-wrap: anywhere`, kept for one long unbroken string); at 701 px it was 0 px wide. Never put the meta track back to
  `auto`. The phone's stacked rows (`max-width: 700px`) and `body.assist-on`'s narrow column are separate rules, unchanged.
- **Settings' sections are a wrapper, never an edit of `renderSettings`; the menu has one listener per surface and survives redraws**
  (2026-11-26, the navigation round; `tests/test_settings_nav.py`): `renderSettings` is glue the frozen-controller differential compares
  statement by statement, so render draws `settingsPage`, which hands its result to the pure `settingsSectioned` (an `<h3>` starts a
  section, an `h4.setsub` a sub-section, the Voice fields moved by their two keys, `SETTINGS_VOICE`); no `GLUE_EDITS` entry was needed. A
  new Settings block with its own `<h3>` gets a section (and a menu name) by itself; give it a `SETTINGS_SECS` line for a short name. A
  new field that belongs under Voice goes between `review.aloud.enabled` and `links.suggestions_per_review` in `renderSettings`, or it
  stays under Review. The marks are computed from the sections' boxes in one animation frame (`secNavSoon`) from ONE window scroll
  listener, one capture scroll listener on `#voice-guide` and one document click listener, all registered at load; nothing polls, no
  IntersectionObserver, and the only observer is the `ResizeObserver` on `#aloud` (`--aloud-h`, the menu's sticky top). A redraw draws
  the menu with the last marks (`setNav.on`, `vguide.on`) and `settingsNavLook(true)` after `ensureDetails()` in render (before
  `voiceGuideControl()`, whose line stays last) marks it afresh; marking only sets attributes and the menu's own `scrollLeft`.
- **Known open points after stage 5** (2026-11-24; the ledger `.superpowers/sdd/2026-11-24-assistant-stage-5/progress.md` and its
  reports, to be kept under `.superpowers/kept/assistant/stage5/` after the deploy; the rehearsal, the soak and the places for the paid
  checks are SETUP §18 "This release: hand-off to Claude Code, and the voice guide"). STILL TO RUN, the lead's paid and live checks on
  the owner's real machines once he has set them up, in the review's order: (1) P0 (free): `loginctl show-user <user> -p Linger` says
  yes on the Factotum host (else a local run dies at the service's restart); (2) P1 (free, every machine): `handoff-check` through the
  real key; a raw `ssh -i <key> <host>` with no command, with `supervise 1`, with a quote, a slash or a newline, with `-t` and with
  `-L`, each refused with exit 2 and nothing started; `/proc/sys/kernel/random/boot_id` and `/proc/<pid>/stat` readable;
  `/usr/bin/python3` 3.8 or later; the sheet's sentence names the config's machine and folder; `claude auth status` gives
  `loggedIn`, `authMethod` and `loginExpiresAt` in a form the wrapper reads; (3) P2 (at most $0.60): Copy on the phone; a plan-mode Send
  to an SSH machine's scratch repository (`start` returns at once, the run outlives the SSH session, `claude --resume <uuid>` equal to
  the init's session id, the egress row `ok` 1, what a plan run's result holds and the state Factotum gives it); on the phone a
  double tap on Send to… does NOT send and the compact card has no Send; a send to the host's scratch repository (the worktree from
  the local default branch holding the unpushed commit, `git push` denied and `remote_main_moved` 0, the end, Review's "A hand-off
  finished" with the report and no suggested answer, no batch, the Usage row); a run cut by a two-minute limit (SIGINT then a result,
  the worktree keeps its commits; or the cap's overshoot and subtype if the cap fires first); Stop on a live run, and `systemctl --user
  stop` after the supervisor is killed -9 (no orphan; `RuntimeMaxSec` on the unit); a start cut by the network ends lost /
  unreachable, never "Nothing ran", and Stop reaches it; `acceptEdits` on branch / main cannot write `.claude/settings*.json` or
  `.git/config`; whether `last_event_at` really advances during a long quiet tool call; (4) P3 (free): Claude Context finds the session
  by its id for a machine marked `context_indexed`; (5) P4 (at most $0.10, after the deploy): a live local hand-off survives the
  service's restart and is followed to its end, its card reached from a second device. From the voice guide's review, carried: the
  header control's tap target is about 25 px high on a phone (Close is 44 px); the control shows on a fresh install with Review aloud
  off, since `assistant.enabled` is on when absent (the guide then says where to turn things on). Carried from the reviews: W1, a
  `systemd-run` that times out but whose unit starts anyway is reported as a refusal ("It did not start. Nothing ran.") while its
  supervisor may run on (exit 1 and keep the folder would fix it); a lost row is not polled again (Ruling 5; poll slowly); the poll's
  one bounded wait per silent machine blocks the tick (a thread of its own); in `act` mode the session IS the owner on that machine,
  and only a separate operating-system user for hand-offs would be a real boundary (only branch protection stops a push; an act
  session can commit on the local default branch); submodules are empty in a hand-off's worktree; the prompt's folder line against
  the server's `which_folder`, and the prompt's line 54 not naming a hand-off's report; a $0.00-rounding budget refused only by the
  wrapper; the AST surface test's variable-verb gap; a hand-off read kept after the switch is saved; "assumed" with no sentence when
  done-when is empty; a hand-off whose card was pruned; `handoff-check` reads a folder ready whose wrapper allows less than the
  card's default (the confirm refuses it: "Those settings cannot be sent.", rehearsed); in the minute between the merge and the restart
  a tap on Settings → Hand-off's switch is refused by the old server and `/help/voice` loaded straight answers 404 there. Later (the
  plan's list): a spoken send through the fast path as his own word (the token's `by` and binding are in place); a mail or Slack
  message quoted by re-reading it live; a cloud routine as a pool member; Remote Control on a `copy` machine; machines added from
  Settings; a per-folder "no time limit"; stage 4's carried list unchanged (2B's list: the identical re-stage keeping origin
  `assistant`, the matcher's tuning list, Review aloud's two faults, F9 and the display name exempting a one-word `names_task`, a parity
  tool for version-3 copies, `walks` of kind `review` not pruned; a fast-path row for `quick`; capture that files a goal by a staged
  `part_of`; walking cards one at a time; DNS rebinding between `public_url`'s lookup and WebFetch's own; a third party's source and a
  skill as a source; source tools in Chat and the connector; a lookup offered on the opened task with no session live). The owner's
  three questions of stage 2A stay his, unchanged (above, under 2B). Open defaults for the OWNER, told at the deploy: hand-offs off
  until he ticks them (call 1); Drop stays on a finished hand-off's Review item, never suggested (call 13).
- **Known open points after hand-off approval** (2026-11-25; the ledger `.superpowers/sdd/2026-11-25-handoff-approval/progress.md` and its
  reports, `final-review.md`'s CARRY list, to be kept under `.superpowers/kept/handoff-approval/` after the deploy; the rehearsal and
  the deploy are SETUP §18 "This release: hand-off approval"). STILL TO RUN, the lead's paid and live checks on the owner's real
  machines once he has set them up for version 2, in this order (SETUP §18, ceiling $0.70): P0 linger; P1 (free) `handoff-check`
  through the real key and the raw ssh refusals (no command, `supervise`, `start`, a quote, `-t`, `-L`), a `request` with no approval
  starting nothing; P2 (at most $0.60) a plan-mode run approved on the phone FROM THE NOTIFICATION, a Refuse, a lapse, a run on the
  Factotum host; P3 Claude Context; P4 (after the deploy) a live run across the service's restart. NEVER SEEN: a real iPhone on the
  real flow (enrolment and approval inside the installed app against a real machine; the design's phone check signed a throwaway page's
  value only), a notification's tap opening the card, the remote-changed line ("Its remote changed. It was …") in a browser, dark mode;
  the phone width after the fix pass was seen only in Chromium at 390×844 (the rehearsal). CARRIED from the review: an `egress` row
  stays unknown when a Refuse lands while its request is in flight (`requested` finds the row a draft and records nothing); `PUT
  /api/settings` can store a folder with a typed path or repository (Ruling 10's spirit; the machine signs what it reads, so harmless to
  the boundary); a machine's clock ahead of or behind Factotum's (the expiry is the machine's, the lapse Factotum's, plus 60 s); the
  page says the time has passed from five seconds after the expiry while the server lapses at 60 s (Refuse works meanwhile).
  Request numbers start at 1 in each database (`handoff_requests` AUTOINCREMENT): a database restored from an older backup, or a
  second database pointed at the same machine, re-issues numbers that machine has seen, and those sends come back drafts ("…has seen
  that request number before") until the numbers pass; it fails closed (a later fix: `describe` reports the highest number used and
  Factotum starts above it). `held()` serialises approve, refuse and lapse inside the service's process only (nothing else writes those
  states today). Found by the rehearsal: a card's page left open past the expiry keeps offering Approve until something redraws it
  (`handoffApprovalWhy` is decided only when the card is drawn, and the 15 s re-read redraws only when the data changed); a tap then
  is answered by the machine (`lapsed`, a draft, nothing ran). The back-out (SETUP §18): the deployed build reads an `awaiting` row's
  card with a 500 and follows a version-2 run by the hand-off number, losing it after five polls, so Refuse and Stop come first (or the
  tested SQL statement for awaiting rows); a machine goes back to the version-1 wrapper and file, whose runs are numbered by hand-off
  number, so a number a version-2 request used there is refused (`seen` / `path`, from the code, not rehearsed). The three questions
  that are the OWNER's (stage 2A's, under 2B above) are unchanged. NEXT: the app's own Face ID lock, a design of its own reusing
  `passkeys` and the page's helpers.
- **No Canvas grade or score is ever stored, logged or raised** (2026-11-26, task stats 1a, the owner's boundary; `canvas.zero_reading`,
  `record_states`, `canvas_states`): the score is read inside `zero_reading` and leaves it as one of yes, no or not-known
  (`zero_unsubmitted`); the table has no column for a number; a failed or unreadable read is "not known" and never overwrites a known
  flag. Any new Canvas reader keeps the flag and drops the number (`tests/test_canvas_states.py::test_only_the_flag_is_kept`,
  `::test_zero_reading_trusts_only_what_it_can_read`, `::test_the_flag_follows_canvas_and_a_failed_read_keeps_it`).
- **A wider Canvas read never stamps a first-seen day** (2026-11-26, the Task 3 review's one important finding; `canvas.record_states(wide=True)`):
  `submitted_seen` and `graded_seen` say the day a sweep first SAW the flag set, and a read that goes back N days did not see the moment, so
  neither a row it makes nor an existing row gets a day from it, and the ordinary sweep after it finds the flag already 1. The days also
  stay empty when the first ordinary read already found the flag set
  (`tests/test_canvas_states.py::test_a_wider_read_stamps_no_first_seen_day_and_a_skipped_course_spends_no_read`). A NEW row stamps a day only while its task is still open (that sweep is about to close it and watched the change): at the first sweep after a deploy a
  week of items closed earlier would otherwise all carry the deploy day for good (`::test_a_new_row_stamps_a_day_only_while_its_task_is_open_and_the_zero_flag_clears_on_a_hand_in`,
  which also pins that `zero_unsubmitted` is cleared once the item was ever handed in). `record_states` runs in a savepoint inside `canvas.sweep`, so it never costs
  the sweep (`::test_the_sweep_still_closes_when_the_state_keeping_fails`), and a recording's `recordings` row is kept before its files are fetched
  (`tests/test_recordings.py::test_the_recording_is_kept_even_when_the_files_cannot_be_fetched`). A failed extra read
  never fails the sweep: catch `(httpx.HTTPError, ValueError, …)`, because a non-JSON body raises `ValueError` from `r.json()`
  (`::test_a_failed_extra_read_never_fails_the_sweep`).
- **`time_answer` needs `time_bounds` from its CALLER, and the page cannot choose them** (2026-11-26, Planner's call 5;
  `batches.apply(time_bounds=)`, `NO_BOUNDS`, `task_records.answer`): `batches.apply` takes no config, so a batch applied without the
  bounds skips a `time_answer` that is not `unsure`; the time route passes `definitions.time_bounds(cfg)` and ignores any `lo_min` /
  `hi_min` in the body; `/api/batches/apply` passes none. An answer's bounds are stored on its row at the moment it is written and never
  recomputed, which is why the owner's two config lines go in before the restart
  (`tests/test_task_time.py::test_a_time_answer_without_the_callers_bounds_is_skipped`, `::test_the_page_cannot_choose_the_bounds`,
  `::test_the_bounds_are_stored_and_survive_a_change_of_the_working_day`).
- **A record is LIVE only when it is not marked removed AND its batch is not undone** (2026-11-26, Planner's call 7;
  `task_records.live`, `answered`, `of_task`, the snapshot's `finished_time` SQL): an older build's Undo does not know the entry, marks the
  batch undone and leaves the row, so "marked removed" alone would read a taken-back answer as live. Every reader joins `batches`; a new
  reader of `task_time` or `task_answers` goes through `task_records`. Undo of a record batch marks ITS row removed, puts back the row it
  replaced only while its own row is still live, and never deletes
  (`tests/test_task_time.py::test_live_means_not_removed_and_its_batch_not_undone`, `::test_the_snapshot_and_live_agree_on_an_undone_batch`,
  `::test_undo_marks_the_row_removed_and_never_deletes`).
- **The record ops are closed to a connector, a skill and a chat turn, but the tray takes them by name** (2026-11-26, Planner's call 6;
  `batches.RECORD_OPS`, `tray.OPS = batches.OPS | …`, `tray.py` unedited): the ops are in no allowlist of `stage_changes`, `apply_changes`
  or the chat proposals, and the two task routes are the only way the page writes one. A tray row holding one decides nothing and lays
  nothing over a task, and a staged `time_answer` is skipped at Apply for want of bounds, showing only in `skipped`: nothing stages one in
  1a. Stage 1f, whose answers ride the tray, must pass `time_bounds` in `tray.apply` or refuse the ops in `tray.clean_entry`
  (`tests/test_task_time.py::test_no_outside_path_can_send_a_record_op`, `::test_a_tray_row_holding_a_record_op_decides_nothing`).
- **The record fields are left out of both `changed_since` readers** (2026-11-26; `views.changed_since`, `aloud/assist.py::changed_since`, the
  one edit under `aloud/`): a `changes` row with field `time` or `answer` is no change to the task, so a spoken "undo" of an add still works
  after an answer and a list is not "changed since" for one. A new `changes.field` that is a record joins the condition in both
  (`tests/test_task_time.py::test_neither_reader_calls_it_changed_since`,
  `::test_the_voices_undo_of_an_add_still_drops_the_task_after_a_record`).
- **`followups.py` is the one maker of `followups` rows, and nothing on Review's path reads the table in 1a** (2026-11-26;
  `followups.make_rows`, `toast_offer`, `waiting_all`): no other module inserts, updates or deletes a row, and the untouched Review,
  voice and walk modules do not name it, so Review's golden recordings stay as they were
  (`tests/test_followups.py::test_only_the_job_and_the_toast_route_write_the_table`). Stage 1f reads it through `waiting`.
- **The follow-up job returns None when it made nothing, and its mark never passes a batch younger than the delay** (2026-11-26;
  `followups.make_rows`, `FOLLOWUPS_EVERY_MIN`): it runs every five minutes, and `Scheduler._run` logs a `runs` row for any line returned, so
  a first run (which only writes `state.followups.since_batch`) and an empty one return None; the walk stops at the first batch applied less
  than `review.followups.delay_minutes` ago, so a close is never judged before its Undo window is over, and an undone batch is passed over
  (`tests/test_followups.py::test_the_first_run_marks_and_makes_nothing`, `::test_the_mark_never_passes_a_batch_that_is_too_young`,
  `::test_a_close_undone_before_the_delay_makes_no_row`). A close applied in the ten minutes before the very first run gets no question.
- **The snapshot never copies a text column, and its `followups_waiting` count can never fail it** (2026-11-26, Task 6's fix round;
  `stats_snapshot.take`, `_state`): it reads category columns, numbers and codes (`stats_day_tasks.why` is the code `definitions.reason`
  gives), never a name, a context, a heard text or a title; the `all` row's `followups_waiting` is computed inside a `try`, and a failure
  leaves `{took: 0, dropped: 0}`; `take` never commits (the scheduler's `_run` does), writes with `INSERT OR IGNORE`, and returns None when it
  wrote nothing (`tests/test_stats_snapshot.py::test_it_writes_no_task_and_no_text`, `::test_a_failed_followup_count_never_fails_the_snapshot`,
  `::test_it_never_commits`). It runs on the line BEFORE `expire`, and a retry after `expire` is written and marked `after_expire`
  (`::test_the_job_runs_on_the_line_before_expire`, `::test_a_failure_costs_only_itself_and_the_retry_is_marked`).
- **The time line is offered from one place at three named moments, and never with the outcome question** (2026-11-26, Planner's calls 11
  and the spec's found items 2 and 3; `applyAll` off the Review tab, `toast.time`, `timeDue`, `timeShow`, `toastEnd`, `closeAsk`): a slot of
  its own, not `toast.next` (which `saveOutcome` overwrites); drawn inside the Apply's own toast, or after the outcome question closes, or
  after its "Saved" toast ends, or in a toast of its own; an Apply on Review and an Undo of the Apply clear it; an answer's toast carries the
  ANSWER's batch, so `lastBatch` is untouched. A new place that wants the line goes through `applyAll`
  (`tests/test_time_page.py::test_the_line_comes_after_the_outcome_question_never_with_it`,
  `::test_no_line_after_an_apply_on_review_or_an_undo_of_the_apply`, `::test_an_apply_on_review_asks_nothing`).
- **"Marked as being worked on" is the one allowed use of "worked" in the stats wording** (2026-11-26, the lead's ruling; `TIME_WORD.marked`,
  `api.py` and `batches.py`' start-route sentences): the stats wording otherwise says nothing of time worked, logged or spent (a start mark
  records the instant and nothing else, spec §4.5), and `tests/test_time_page.py::test_the_words_are_the_servers` checks every `TIME_WORD`
  value for the forbidden list with that one phrase taken out first. If it is wrong, one word in the three places.
- **The eight stats tables are additive, never pruned, and hold no task text** (2026-11-26; `db.SCHEMA`, `__main__._not_migrated` names
  nineteen, above): `user_version` stays 3, no backup, the build before runs beside them; `tasks` gained no column
  (`tests/test_stats_schema.py::test_the_eight_tables_and_their_columns`, `::test_the_tables_are_additive_beside_an_older_build`,
  `::test_nothing_was_added_to_tasks`). `stats_days.config_json` is `stats_snapshot.config_view`'s allowlist: stage 2 must keep any path
  or URL key out of it.
- **Never name a helper script beside a driver like a standard module** (2026-11-26, the rehearsal): a `copy.py` next to the driver was
  imported by `factotum.config` (which does `import copy`) and re-made the rehearsal copy. A driver for a copy of the live data is a file
  with a distinctive name, run by its path.
- **The owner's two config lines go in his file BEFORE the restart** (2026-11-26; `stats.time.day_minutes: [480, 720]`,
  `stats.time.week_days: 7`, decision D22): the code's default day is neutral (`[360, 480]`, 5 days) and an answer keeps the bounds it was
  given for good; the rehearsal saw "about a day" stored as 270 to 720 minutes without them (SETUP §18 "This release: task stats, the
  record").
- **Known open points after task stats 1a** (2026-11-26; the ledger `.superpowers/sdd/2026-11-26-task-stats-1a/progress.md`, `rehearsal.md` and
  the task reports, to be kept under `.superpowers/kept/task-stats/stage1a/` after the deploy; the rehearsal and the deploy are SETUP §18
  "This release: task stats, the record"). No paid check belongs to 1a. PARKED by the reviews: a scope with no `stats_day_counts` row means
  zero (the engine in 1s must read it so); `stats_days.config_json` holds the whole `stats` block (allowlist it for stage 2); the snapshot's
  `stats_days` insert holds the write lock while it computes (under a second today); the first night counts up to 30 days of activity at
  once; the tray and `POST /api/batches/apply` accept the three record ops by name (Planner's call 6; 1f decides); after a rollback the old
  build's Undo of a NEWER record batch leaves the row it replaced marked removed (that task has no live answer; a new answer replaces it);
  a close applied in the ten minutes before the follow-up job's first run gets no question (1f's catch-up covers it); the toast's per-day
  cap counts every offer made that day, also one for a batch undone afterwards; `followups.waiting_all` reads every `followups` row and
  filters in Python, and `toast_offer` counts the day's offers from every row with `toast_at` (the table gains a row per closed large or
  medium task and per drawn small one, so it grows slowly); an ordinary Canvas fetch re-reads each graded, not-handed-in item inside its
  `days_back` (7) every sweep, up to 20 reads. Page, from Task 6: on a phone the question can break inside "Task-N" at the hyphen (keep the
  token on one line); an unknown bucket key reads "not sure" (misleading only for a key added later); the line in a toast of its own has an
  empty message part; a "Working on it" press before the opened task's detail has loaded draws the plain button until it arrives (a second
  press then answers `already` and says since when); `tests/test_settings_nav.py` was edited (its node run of `renderSettings` needs
  `statsSettingsHtml`, `TIME_WORD` and the `stats` section; nothing loosened). NOT SEEN: dark mode beyond one phone screenshot, a real
  iPhone, a real Canvas submission read of every form (live keys were read once, 2026-11-26: `late_policy_status` and a dict
  `planner_override` were never seen, so no rule rests on either), a real Plaud length of every form (`9h99m`, `99m99s`, `99s` seen). The
  design's `stats.time.buckets` table, `min_answers`, `pool_k`, `week_starts`, `outside_sources`, `tag_share` and `tag_per_week` are NOT
  built (Planner's calls 3 and 4). LATER STAGES and what each waits on: 1f (Review's follow-up questions: the `f:` item, its order,
  options and decisions, the counts, the catch-up seed, Review aloud's words, one pattern in the aloud controller; waits on
  `followups.waiting`, the three ops and `task_records.answered`; may be built beside 1a; paid check T6); 1s (the Stats tab: the engine
  `factotum/stats.py`, the panels, the question box, `tasks_stats`, "How long did these take?" posting `how: later` to the time route,
  Settings' tap for the wider Canvas read; waits on 1a deployed; paid check T4; its tab goes between Projects and Log); 1v (stats by voice;
  waits on 1s; paid check T5); 1b (tags; waits on 1s for the panels; paid checks T1 and T2; the backfill is the owner's tap); 1t (the tag
  question on Review; waits on 1f and 1b); 2 (the public page; waits on 1s and 1b, the owner's settings per project, a title and a folder,
  paid check T3, a look on the phone); 3 (the resume export; waits on 2). The owner's three questions of stage 2A stay his, unchanged.
- **An `f:` key is asked of `followups.parse_key` BEFORE `parse_item_key`, and its entry has no `task` key** (2026-11-26, task stats 1f;
  `review_decide.load_item`, `plan`, `review_pass.options`, `_settled`, `_line`, `walk.item_kind`): `parse_item_key` still refuses `f:`,
  and the entry carries the task under `about`, so every path that asks "is this a task item" answers no and `turns.of_item` reads the key as
  no task and matches only the tray row that `decides` it, which fails safe. A new place that handles Review items gets its own `f:` branch
  placed first (`tests/test_review_followups.py::test_a_followup_offers_its_answers_and_nothing_else`, `::test_a_followup_is_never_grouped_and_never_suggested`).
- **ONE function counts follow-ups everywhere: `followups.waiting`, and a staged answer is subtracted once** (2026-11-26; `waiting_keys`,
  `review_queue.followup_count`, `count`, `undecided_count`, `scheduler._review_push`): Review's source, the number beside Review, the pass's
  "N left", `GET /api/review/count`, the icon's badge and the reminder's number all add `len(waiting_keys(...))`; `undecided_count` reads the
  keys once and subtracts only the tray's `decides` values among them, so an answer whose question left the ten is not subtracted twice. A
  new reader that counts questions another way makes the screen, the icon and the reminder disagree
  (`tests/test_review_followups.py::test_every_count_adds_the_waiting_followups_and_drops_a_staged_answer`, `::test_the_nudge_is_sent_with_only_followups_waiting`).
  The ten are stable inside a day because a row made today waits from tomorrow (`::test_the_ten_are_stable_inside_a_day`), and an applied
  answer lets the next row in at the END of the live pass (`::test_the_row_after_an_applied_answer_arrives_at_the_end`).
- **No recording of Review was re-made for 1f, and none may be** (2026-11-26; `tests/golden/review_walk.json`, `review_said.json`,
  `tests/frozen/*`, `tests/js/*`): a world with no `followups` row answers key for key as before, because only the scheduler's job and the
  toast's route write the table and no recorded script runs either, and every new key ships only when an item carries it (`GET /api/review`'s
  `followups`, `lifecycle.labels_shipped`, the tray summary's `answer`). If a recording test fails, that is a fault in the code; it is never
  re-recorded to pass (`tests/test_review_followups_guards.py::test_the_recorded_worlds_hold_no_followup`,
  `::test_only_the_scheduler_and_the_toast_write_followups`). `REVIEW_LABELS` and `REVIEW_ORDER` stay untouched; the two new labels are
  `MORE_LABELS` keys at the end of `ORDER`.
- **`tray.apply` passes `time_bounds`, and `tray.changes_for` writes a record op only from a follow-up's own deciding row** (2026-11-26;
  `tray.apply`, `changes_for`, `RECORD_ELSEWHERE`, `definitions.time_bounds(cfg)`): the bounds come from the config in force, never from a page
  or a tool, and are stored on the answer's row (an `unsure` has none); `/api/batches/apply` still passes none. The deciding row's `decides`
  is set only by `review_decide.plan` (`POST /api/tray/ops` strips the page's), so a `time_answer` put through the tray ops is left out of the
  batch with `RECORD_ELSEWHERE` instead of being written with the bounds. A new way to stage a record op must come through the rule
  (`tests/test_review_followups.py::test_apply_writes_the_answer_with_the_configs_bounds`, `::test_an_unsure_answer_has_no_bounds`,
  `::test_no_outside_path_stages_an_answer`). Nothing a connector, a skill or a chat turn sends may name the three ops.
- **A new follow-up word is checked by the collision sweep, and is taken only on its own kind** (2026-11-26; `aloud/match.py` `SYNONYMS`,
  `tests/test_review_followups_voice.py::test_no_new_word_changes_an_item_of_before`, `::test_the_follow_up_words_are_taken_only_on_their_own_kind`):
  the sweep runs every word set against every option set, state and question, with the new `SYNONYMS` keys and `o_` words removed, and finds
  zero differences; a phrase is a synonym of ONE answer, taken as a whole utterance, and only on an item that offers that answer ("a day" is a
  follow-up's answer and nothing on a task, where it might have been a Later). The first small rule (a yes or a no that exactly one offered
  option names) ships INERT: no synonym is a yes or a no word; 1t's named rule and registry entry build on it. `turns.py` stayed unedited, and
  every Review aloud sentence of a follow-up is a `spoken.TEMPLATES` entry the forbidden-words tests read.
- **The voice controller's one edit is `/^[tsgf]:/`, declared once** (2026-11-26; `aloudReadFront`, `tests/test_aloud_page_parity.py`
  `EQUIVALENT` "a follow-up key read as an item"): without it the page hushes when a follow-up is in front and Review aloud reads nothing for
  it. The entry reverses exactly that edit (no recorded script holds an `f:` key); all other follow-up page code is outside the controller,
  names nothing of it and reads no `aloud.`. A new edit to the controller is a new declared entry, never a silent one.
- **The statement-count pins moved on purpose** (2026-11-26; `tests/test_assist_api.py::test_a_review_only_say_pays_only_for_the_session_thread`):
  `TYPED_STMTS` 255 to 265 and `VOICE_STMTS` 149 to 155, connections still 6, because every `followups.waiting` read is one SELECT even on an
  empty table, and `review_queue.items` and `undecided_count` each make one on a Review aloud say's path. The reason is written beside each
  figure; a later change that adds a read on that path moves them again with its own line.
- **The catch-up seeds once from `make_rows`, and its rows wait from the next day** (2026-11-26; `followups.seed`, `SEEDED_KEY`,
  `tests/test_followups.py::test_the_catch_up_is_seeded_once_large_first`, `::test_a_catch_up_row_waits_from_the_next_day_for_twenty_one_days`): finished
  large tasks first, then medium ones of the last 30 days, `why` `catchup`, `batch_id` NULL, `INSERT OR IGNORE`, gated on `stats.time.ask`
  (off: no seed and the key stays unset); the rows are "made today", so the number beside Review rises from the day after the deploy, not at
  once. The catch-up does NOT cover a small task the draw would have asked about, nor a drop, in the ten minutes before 1a's first job run.
- **A rollback of 1f must end a live Review pass that holds a follow-up FIRST** (2026-11-26, rehearsed; SETUP §18 "This release: follow-up
  questions on Review"): the build before reads a stored `f:` key in front through `parse_item_key`, which refuses it, so `GET` and `POST
  /api/review/pass` answer 500 while one is in front of a live pass (the other GET routes answer 200). End the pass (`POST
  /api/review/pass/<id>/move {"to": "end"}` or "Finish for now"), apply or take back the staged answers, THEN the previous commit and a restart.
  Nothing is restored: the answers written, the catch-up rows and `state.followups.seeded` stay.
- **A label is said in the server's voice only when it equals the server's own** (2026-11-26; `review_mcp._answer_of`, `_decided_words`,
  `followups.stage_entry`): the read-back finds which answer a staged row holds by matching its label against `stage_entry`'s, and any other
  label is not repeated as the server's words; a task's name and its text are others' words (`spoken.short`, `flat`, `esc`).
- **Known open points after task stats 1f** (2026-11-26; the ledger `.superpowers/sdd/2026-11-26-task-stats-1f/progress.md`, `rehearsal.md` and
  the task reports under `.superpowers/sdd/2026-11-26-task-stats-stage-1f/`, to be kept under `.superpowers/kept/task-stats/stage1f/` after the
  deploy; SETUP §18 "This release: follow-up questions on Review"). The stage's whole-stage review and ONE fix pass are still to come, so
  every item here is OPEN until its fix pass says otherwise. PARKED by the reviews: `followups.waiting_all` makes one `task_records.answered`
  read per waiting row on every count (about fifty during the catch-up, several counts per poll; fold it into the SELECT); `followups.item`
  builds all ten entries to return one; `tray.RECORD_ELSEWHERE` is not among the strings the central forbidden-words test reads; a staged
  answer whose task was reopened meanwhile reads "Its decision was applied." while only staged, and `takeBack` on it answers 404 so the row
  stays and the toast says "Not staged: …", a misleading word with nothing lost; `passAhead` on an item reached with Back flashes the next
  item for a frame, as cards and tasks do; the staged answer's label can be listed beside an open card of the same task once the task is
  reopened; a catch-up row not reached within 21 days lapses unseen (the design's three weeks; about fifty questions at ten a sitting need about
  five sittings, so a skipped day matters); `views.run("review")` and so Assist mode's review view leave follow-ups out by design; the first
  Log line of the seeding run reads "0 questions made; 51 catch-up questions made" (leave the zero part out); "Why did it go?" has no switch
  of its own (`stats.time.ask` governs the time question only); the echo guard may drop "a week or more" said within 1.5 s of the question's
  end (an existing mechanism: a field item); `_claude_words` has no words of its own for a follow-up's row. The ledger's Task 3 fix round
  changes five sentences (after a model turn "Staged: a few hours.", the Apply read-back "One change was staged by Claude: one answer to a
  question.", "Changed from about a day to a few days.", "Taken back your answer, for <name>.", the skill's line on Next); check them against
  the commit before relying on them. NOT SEEN: a real iPhone on the cards and the bar, Review aloud by a real voice on a follow-up (only typed
  turns and ONE model turn, T6, were run), the dark phone at every state. Paid checks so far: T6 only, $0.0785 of the $1.25 the owner approved for
  all stages of task stats. Open defaults for the OWNER, told at the deploy: the catch-up's number and pace, and that the drop question has no
  switch. The three questions of stage 2A stay his, unchanged.
- **The service runs from the main working copy and serves `factotum/web/` from disk** (2026-11-19): a commit to `main`
  changes the page the owner has open at its next reload, under the old Python still running. Feature work that touches the
  page is built in a `.worktrees/` branch and merged at a deploy, never committed to `main` while the old Python is running.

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
- **ntfy.sh caps delay at 3 days and 250 messages/day.** The service owns the reminder
  schedule and publishes at fire time; never hand ntfy a far-future delay.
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

## Rules

- `main` only, small commits, `pytest` green at every commit. Commit messages end with
  `Co-Authored-By: Claude Fable 5.1 <noreply@anthropic.com>`.
- No secrets, runtime data or per-person config in git; `.gitignore` already covers
  `.env`, `config/factotum.yaml`, `data/`, Google credential files.
- When a decision changes, update `SPEC.md`; when a setup step changes, update `docs/SETUP.md`;
  when a gotcha is learned, add it above with the date.
- Prefer a config key over a code branch when the difference is between users.
