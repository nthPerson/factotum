# What was built, stage by stage

Moved whole from `CLAUDE.md`'s "Phase status" on 2026-11-26. `CLAUDE.md` keeps one line per feature; `SPEC.md` holds the design as built.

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
Task stats, stage 1s, "the Stats tab" (2026-11-26, plan `docs/superpowers/plans/2026-11-26-task-stats-stage-1s.md`, built on the branch
`task-stats-1s` under the lean regime: one review per task, one whole-stage review, the lead's look in a browser; the ledger
`.superpowers/sdd/2026-11-26-task-stats-1s/progress.md`, the briefs and reports `.superpowers/sdd/2026-11-26-task-stats-stage-1s/`): the engine,
the sentences, the surfaces and the page of the tab between Projects and Log, with no schema change (`user_version` 3, `_not_migrated` still
nineteen), no new Settings key and no new run kind. In order: Task 1 (86c98b1, fix round 399037c) the rules in `definitions.py` (`taking_on`
reading the whole batch so a Later is no taking on, `owner_dated`, `due_that_counts`, `outcome`, `finished`, the periods, `STATS_VERSION` 2, four
file-only keys); Task 2 (a9f92f6, fix round 4bab1a3) the engine `factotum/stats.py` (one pass, 22 statements, eleven panels, the two classes
apart) and the made-up world `tests/stats_world.py`; Task 3 (76b5bdb, fix rounds aa766d3 and a4ee480) the sentence builder `factotum/stats_words.py`
(88 `st_` templates in `spoken.TEMPLATES`, digits on the page, number words aloud, a base always said); Task 4 (5f3413c) the two routes and the
Canvas tap, `tasks_stats`, the `stats` command and the box as a chat turn of origin `stats` with its figure check; the lead's one-line widening
(02d20b1) of the follow-up table's reader scan so `stats.py` may SELECT from `followups`; Task 5 (d010d6c, fix round 09bffe6) the page (the tab, twelve
panels, the list "How long did these take?" posting `how: later`, the box, Settings' Canvas tap, one declared net entry); Task 6 (this
paragraph's commit) the documents; Task 7 the lead's (the suite, the free rehearsal, the paid check T4 at $0.1337 of a $0.30 ceiling, the
whole-stage review and one fix pass, the deploy). The whole-stage review (opus) held the deploy for four sentences that could say something
untrue of him and one error, and the fix pass (4fc491d and its follow-up) put them right: Where it went's hours say where they come from
("estimated from task sizes" until a size has five answers, `STATS_VERSION` 3; "Under 10 hours" instead of "0 to 0"), Follow-through names
what is not judged, a firm date never taken on is said to come "from a recording, a sweep or the import", a period before the history says
"Not enough records yet" instead of "nothing came due", and a far-back custom range is clamped to the earliest day the data holds (it had
raised an error the lead's first look missed); 99 `st_` templates after it. The owner paused the build once, after Task 4's dispatch, to restructure `CLAUDE.md` (2,701
lines to 169 with the conventions in `docs/conventions/`, merged as c88c384): Task 5 was built afresh on that head. Each review found things
the builders' tests had not (a Later counted as taking a task on; `same_day` joining the two classes; an Undo that did not re-read the stats;
the Days rows broken at 390 px) and each was fixed in its task's own round. What the owner sees: a Stats tab with figures for this month by
default, a list of finished tasks to answer, a box that costs one chat turn when he asks, a Canvas tap in Settings, `tasks_stats` in Chat and
the Claude app, and the `stats` command; nothing paid runs by itself. Its deploy, window and back-out (the previous commit and a restart; open
the root address, since `/stats` is a 404 on the build before) are SETUP §18 "This release: the Stats tab"; open: "Known open points after
task stats 1s". Still to come: 1v (built, next paragraph), 1b, 1t, 2, 3.
Task stats, stage 1v, "stats by voice" (2026-11-27, plan `docs/superpowers/plans/2026-11-27-task-stats-stage-1v.md`, built on the branch
`task-stats-1v` under the lean regime: one review per task at most, one whole-stage review, the lead's looks and rehearsal; the ledger
`.superpowers/sdd/2026-11-27-task-stats-1v/progress.md`, the briefs and reports `.superpowers/sdd/2026-11-27-task-stats-stage-1v/`): the owner asks
how his work went by voice, anywhere Talk is and in the middle of Review aloud, and hears Factotum's own sentences from the Stats tab's engine.
One additive table (`assistant_stats`, `user_version` 3, `_not_migrated` now twenty), one file-only key (`stats.spans`), no Settings key, no new
run kind. In order: Task 5 (5259fb7) first, since it shares no file: Talk and the stack on the Stats tab, two controller edits declared as two
`EQUIVALENT` entries because no Review aloud script visits the tab; Task 1 (1a7131a, fix round 081c554) the span reader `dates.resolve_period`
(a fourth reader that refuses every follow-up answer word), `stats.spans` and `definitions.named_spans`, the spoken span lead, comparisons of
three figures, a project's row, at most two names for who he waits on, 24 `st_v_` templates, and the Stats box's reply led by `said`; Task 2
(dfbb396) `factotum/stats_voice.py`, the one ask three callers share, its table and its prune; Task 3 (771dc56, fix round 4ce21b2) the fixed
questions and follow-ups (`STATS_ASKS`, `STATS_FOLLOW`) in Talk and, after Review's own table, in Review aloud, the stats flag folded into
`state_of`'s first statement, and the guide's group "How your work went"; Task 4 (52530ae, fix round 7b1034f) the tool `assistant_stats` in a tuple
of its own, the server's sentences after it, the numbers hold, the prompt's four lines and the message's `stats` key. One review per task found
what the builders' tests had not: Task 1's review, a follow-through comparison said "nothing came due" when things had come due but none was
resolved yet, and a twelve-month comparison ran to 63 words (the ruled order of class sentences, and a 65-word case accepted); Task 3's, a clean
pass, with one departure accepted (the flag folded into an existing statement) and the effort answer made to say what the guide promises; Task 4's,
a refusal naming a configured project with a digit ("CS 576 or CS 596") was dropped and the turn went silent (the names and a year are taken out
before the number test, and a statistics turn never ends in silence). The plan's own number pattern was wrong (`\b(?:\d|…)\b` matches one-digit
numbers only, so "That was 14 tasks." would have been said in Factotum's voice) and was caught by the adversarial test the plan required, not by
review. The session ended overnight with two builders mid-work (about 23:57 PST) and was resumed at 06:19 on the committed head after checking that
no builder or Claude run was left. The first whole suite ran on head 7b1034f before the documents and the review: 6134 passed, 2 skipped, the
protected files identical to main. What the owner sees: "how was my week", "how is my follow through" and the like answered at once and free,
follow-ups right after, other wording through Claude with Factotum saying every number, Talk and the Conversation on the Stats tab, and a voice-guide
group (the counts above are of the first build; the fix pass left 30 `st_v_` and 129 `st_` templates). The whole-stage review and the rehearsal held the deploy for answers that could mislead him (a comparison's class sentence that said "nothing came due" or named no class, the history note said for spans inside the history, "which project slipped most" naming a project with nothing past its day because split rows came alphabetically, a span compared with itself and a span before the records both answered as if they meant something, a statistics turn that could stay silent after a model sentence, an engine fault that failed a whole turn) and for a check server that could still start Claude (`serve --no-claude`); one fix pass put them right (513e73d, then 83010f2 for the lead's three rulings: "In all." before the totals, follow-through rows with nothing due left out, a class not kept named in a comparison). His deploy, window and back-out are SETUP §18 "This release: stats by voice"; open: "Known open points after task stats 1v". Still to come: 1b, 1t, 2, 3.
The follow-up card, at the owner's request (2026-11-27, the day after 1f's questions first reached him; branch `followup-card`, commits
42b8f36 and 4d266d0, one builder, the lead's read and look, the whole suite 6182 passed): the card is read with its project and its day and
without the six answers ("A question about finished work from the <project> project: <name>, done yesterday. About how much of your own time
did it take?"), he answers in his own words (a bounded reader of lengths of time at a time follow-up, tried after Review's own table;
anything else to Claude as before; "what are the options" says them), the page's card shows the project and opens the task's details in
place, read-only. He first asked for the day to go and then, minutes later, to keep it: it was never removed. Built apart from task stats
1b, which was mid-build, and deployed by itself.
Task stats, stage 1b, "tags" (2026-11-27, plan `docs/superpowers/plans/2026-11-27-task-stats-stage-1b.md`, built on the branch `task-stats-1b` under
the lean regime: one review per task at most, one whole-stage review, the lead's looks and rehearsal; the ledger
`.superpowers/sdd/2026-11-27-task-stats-1b/progress.md`, the briefs and reports `.superpowers/sdd/2026-11-27-task-stats-stage-1b/`): each task carries
one kind of work, several skills and several signals, keys of three lists in his config, and a small Claude run with no tools tags new tasks about
fifteen minutes after they arrive, on by default by his decision D5. Four additive tables (`user_version` 3, `_not_migrated` now twenty-four), one
Settings key (`claude.tagging.enabled`, on when absent, the fifth in `ON_WHEN_NEW`) and six file-only keys. In order: Task 1 (90459b8, fix
round b3b8212) the lists, the tables, the batch op `tag` with a list-by-list undo and its derived state, and class test 5, which plants tag rows on
Review's recorded worlds and finds every recording unmoved; Task 2 (d053d29, fix round f596e0e) the run, arrival tagging, the split of a failed run,
suggestions, the scheduler job and the paid check T1's command; Task 4 (bd04436, fix round 5c6051b) the panels Kinds and skills and Signals, the splits
by type, skill and signal, the kind cell in the effort estimate (`STATS_VERSION` 4) and the voice's words; Task 5 (ec7abee) tags on every opened task
with pickers, History and Log words and the switch; Task 3 (a95602d, fix round 1aa2f76) the seed, the backfill in two ways, re-tag, accepting a
suggestion, Check tags and the routes; Task 6 (e9b5fa0, and its follow-up a79f217 that reads the full view from `GET /api/stats/tags`) Settings → Stats'
tags section and Check tags, the panels and the counted signals on the opened task; and 5dac7c3, the merge of the owner's follow-up card change, with
two lines that keep tags out of that card's details. One review per task found what the builders' tests had not, and three of them put limits on
unattended spend: Task 1's, that a tag change would have moved People's "touched" and What Claude proposed in the engine, and that a list whose every
key was refused was written empty; Task 2's, that nothing bounded a day's spend but the hourly cap, so a model returning a wrong shape cost about
$21 a day with every arriving task set aside, and that a usage limit set tasks aside for good (the day's failure breaker, the day's $0.50 ceiling on
arrival tagging, no attempt counted where the model never answered, a seven-day horizon, and a suite-wide guard on `runner.run`); Task 4's, that "On
short notice" counted a date he had only heard, that the signals line led with signals nearly every hand-made task carries, and that a result split by
skill passed the tool's 40 KB budget; Task 3's, that a failing request could rest each day for ever, that a reply answering nothing escaped the breaker
and a request had no cost ceiling (a request now ends by itself after three failed runs that day, at twice its estimate or when its list changes, so a
tap costs at most twice the estimate plus $0.15), and that accepting a suggestion during a re-tag widened it. The owner paused the build after Task 3's
review ("the next moment that you find to pause, please do") and resumed it later that morning; his follow-up card change went first. The whole suite's first run (6277 passed, 15 failed) found a real bug no
task's own tests had seen: Task 3's second `_refused` inside `api.create_app` replaced the API's own for every voice, card and walk refusal (renamed
`_tag_refused`, b164b68), and three guards that pinned moved files. The rehearsal, the paid checks T1 ($0.3064) and T2 ($0.0508) and the lead's looks
followed, and the whole-stage review held the deploy for two things: a tagging run in flight overwrote a pick he applied meanwhile, and the measured
costs (the month about $2.60, not the design's $0.9 to $1.5) had to replace the estimates. The one fix pass (a23ceff, and its follow-up 73acfe5 that
takes the month and a run's cents from the server instead of writing them into the page) closed both, measured arrival from when a task reached
Factotum, said one count of tagged tasks per list, refused a tap on a day the breaker had tripped and drew the kinds and bars more truly. What the owner
sees: new tasks tagged by themselves, tags on every opened task he can correct and History undoes, Settings → Stats with the switch, suggestions, the
backfill and Check tags, two new panels and three splits, and kinds, skills and signals by voice; the deploy, its window and its back-out are SETUP §18
"This release: tags"; what is left open is "Known open points after task stats 1b". Still to come: 1t, 2, 3.
Task stats, stage 1t, "the tag question on Review" (2026-11-27, plan `docs/superpowers/plans/2026-11-27-task-stats-stage-1t.md`, built on the branch
`task-stats-1t`, commits 0e9931d to e276e82 and their fix rounds; the ledger and the task reports are under `.superpowers/sdd/2026-11-27-task-stats-stage-1t/`).
A third kind of follow-up row, `tag`, made by the existing follow-up job by a free rule: for a finished task whose kind (or first signal) the model set
and his own answers have not yet proven (under five counted answers) or show weak (under 80 % right in the newest twenty), or whose kind the model
left empty; at most six made in seven owner days and two a day on Review. Task 1 built the record and the rule (0e9931d; its fix round efc3514 made
the job pay for tag questions only when a finished candidate exists), Task 2 Review's own side: the decision rule, the tray, the pass (4ecda9f),
Task 3 what he hears and says (e276e82), Task 4 the page (23e63e9), and Task 5 these documents. What changed from the plan while building: the
tray checks every tag answer BY CONTENT at Apply and not by the rows' `decides` (87be7fd, the lead's ruling after Task 2 asked: a correction is written
only beside the tag it names, Right or None of them only while no row under that key says otherwise, Not sure unchecked), the tray's delete of an
answer's row takes the rule's tag row with it on the server, a correction over a pick replaces it (the newest word wins), a tag row also stops
waiting when its list's version changed, the filed kind is left out of the chips and of "Which kind was it?", the spoken list of kinds is cut at
twenty. Nothing this stage adds runs Claude, but the one paid check T7 ($0.0843, at the lowest ceiling the command takes) ran a sentence through the Review-mode model. The
whole-stage review found no Critical or Important finding and three Minor; one fix pass (3dc75e2) fixed those and what the listening and T7 found:
a tag answer Claude staged is read back in the rule's words ("Staged: it was Research."), "what are the options" at a tag question names the kinds (the
lead's ruling 6, "not built", was replaced after the listening, which found the kinds could never be heard at a "found no kind" question) and the
not-understood help says "the kind it was", a kind's forms hold a filler word or a dashed key, the hint takes a whole row, and the Apply toast says
the first skipped reason as before and adds only a tag answer's. What the owner
sees: at the end of Review, after the time and drop questions, at most two a day "A question about a tag", answered by tap or voice, a kind named
becoming his tag on that task and History undoing it; the deploy, its back-out (its first step is to apply or take back every staged tag answer)
are SETUP §18 "This release: task stats, the tag question on Review"; what is left open is "Known open points after task stats 1t". Still to come: 2, 3.
Task stats, stage 2, "the public page" (2026-11-27, plan `docs/superpowers/plans/2026-11-27-task-stats-stage-2.md`, built on the branch `task-stats-2`, commits
8cf7827 to c280ab4 and their fix rounds; the ledger and the task reports are under `.superpowers/sdd/2026-11-27-task-stats-stage-2/`). A page of his work that
he may put on his own site, by project and only as far as he says: per project in `taxonomy.projects` `public: detail` (named, with a public name),
`public: aggregate` (counted, never named) or nothing (`none`, the default), read from the config file only. Task 1 built the counting core (8cf7827,
fix round d4962d4): `factotum/visibility.py` and a `stats.select` that makes a new record for the public audience, dropping hidden projects and blanking every
text BEFORE anything is computed (the plan found §8's "never text" stale: the engine carried names, ids and counterparts), with the public additions to the
engine only under that audience so every private figure stayed as it was. Task 2 built the bundle (81494d1, fix round 7577a51): `factotum/stats_public.py`
builds a tree of numbers, public keys and allowlisted labels (a project is its slug or `other`, a kind or skill an ordinal by its public name, never a task id or
a list key), renders `index.html`, `card.html`, `stats.json` and a manifest as static deterministic bytes, and walks the finished bytes fail-closed; the review's
findings were that a description is free text and must be searched whole, a hidden project's own public words are forbidden too, the name search must normalise
both sides, and a switched-off panel's names must be in no byte. Task 3 built highlights (ffa918a, fix round 471b0dd): one small no-tool run drafts a sentence,
Python flags what it might have leaked, and only the owner's own approved words, per audience, are public; spend is bounded by code at $0.60 a day with taps
included (the review found a failed run with no cost was counted free, now it counts its budget). Task 4 built Publish (f4416c6, fix round 07b4e2e): the
preview, a single-use confirmation token, the folder writer that works through one directory descriptor and never follows a link, Download, the egress row
committed before the first byte, and the staleness reminder. Task 5 built the page (12096ee, alignment round 294eded). What each task's review found: Task 1, that a task merged into a hidden one had to keep its
uncounted place (its `same_as` kept with the hidden end blank); Task 2, that a project's description is free text and must be searched whole, that a hidden project's
own public name was not forbidden, that the name search was literal (case, spacing and invisible characters hid a name) and that a switched-off panel's names were still
in the data file; Task 3, that the day's bound let failed runs with no cost count nothing and that a reopened goal's highlight stayed in the bundle; Task 4, nothing
serious (the folder writer never left its folder in thirteen probes of links, races and leftovers; a Publish stopped part way was made repairable). The whole-stage review
found ONE Important leak path: the last walk cut every allowlisted label out before searching, so a kind, skill or signal NAME, or a shown project's public name, that
itself held a hidden project's name was never searched; everything else it checked was clean. The fix pass (2fd1df9, nine items) searched every name slot like free text with
the failing labels shown to the owner only, made an approval for the public page answer to the walk, flagged the resume words on it, made the overview build nothing and read
no file of the folder, made the signals' gate count kept tasks only, made `test_the_day_is_bounded` deterministic, put the switch's figures on the server, made "At a
glance" say its label first and gave the wide preview frame its own row; the lead then ruled that a name Factotum itself ships is never refused (7913eb7). The lead's
rehearsal on a copy searched 17 surfaces for 565 real strings held in memory and found no real hit; one paid check (T3) measured a draft at 3.4 cents. What changed from the plan while
building: the preview's and the overview's `highlights` key are counts, not the listing (the listing holds task names and a model's drafts); Confirm and Publish
answer more keys than the brief's (`how`, `expires_at`, `panels` as an object, a `why` code on every refusal); a first Publish writes a marker manifest
first (the review found a Publish stopped part way left a folder the next one refused); the runner pin's base in `tests/test_handoff_surfaces.py` was moved by the
lead (c280ab4) because ffa918a added the highlight run kind's three table lines. What the owner sees: nothing, until he sets a project's visibility, the
title and a folder in his file; then a preview at `/stats/publish`, his own tap to Publish or Download, and a reminder when the page goes stale; the deploy,
its checks and back-out are SETUP §18 "This release: task stats, the public page"; what is left open is "Known open points after task stats 2". Still to come: 3.

Task stats stage 3, the resume export (2026-11-27; plan `docs/superpowers/plans/2026-11-27-task-stats-stage-3.md`, built on the branch `task-stats-3`; the design's §15). One private
Markdown document for a span (two days, or all time) that he pastes into a resume or hands to a Claude conversation: exact counts, no rounding, hours as a range, a section per
project he marks `resume: detail` (named by its resume name only), and one numbers-only "Other work" for work he does not name; nothing is heard and nothing is paid. Task 1
(4a977e3, fix round 6480e20) gave the engine a third audience, `stats.compute(…, audience="resume")` on a record selected for it, with the resume's floors and five additions that
run only under it (so every private and public figure is byte for byte what it was, proved against the base commit's engine loaded from git), gave `stats_public.forbidden` an
audience so each audience's hidden list is stage 2's one rule read from its own settings (a project public by name and aggregate for the resume is hidden from it), gave
`visibility.problems` the resume's own words, and made an approval for the resume answer to the resume's list (the one stage 2 pin that moved). Task 2 (0dae5e6) built
`factotum/stats_resume.py`: the tree is made only of numbers, days, codes and allowlisted labels (no task row, engine name, internal name, list key, task id or project key as
text), his words are escaped to one Markdown line, and the finished text is walked with stage 2's own search (name slots, free texts, the cut-then-search) with no rule of
its own; its three thin callers are `GET /api/stats/resume`, the read-only tool `stats_resume` (the Markdown text only, with `from`, `to` and `cut`; a refusal through it is one
fixed sentence; the connector's and the skill's `tools/list` pin and the planner skill's version moved for exactly that name) and `stats --resume`. Task 3 (b6b4809) added "Resume
context" to the Stats tab (Copy and Download of the server's words) and made the public preview draw its highlights also when nothing is public, so a highlight for a
resume-only project can be approved. The reviews found: Task 1 (sixteen mixes of the two audiences probed), that a slug the public page makes from a public name was missing from the
resume's hidden list, that one answered task with no size turned a label resting on thirty answers to "not yet checked", and that a key made from the resume name was said in the public
slug's words (all three fixed in its fix round). Task 2 (28 line kinds and 10 string sources enumerated; every probe of a hidden name refused), that the tool could exceed its size
limit with a long history and hand a conversation cut-off JSON, and that an unexpected error's text could reach the conversation. The whole-stage review found ONE Important fault: the
effort line printed hours beside "Tasks finished: N" while leaving out every finished task with no size, or counted through its steps, without saying so; everything else it checked
was clean (the two audiences together, what a conversation receives, the totals in six spans, stages 1 and 2 unmoved, the page). The lead's rehearsal on copies (a byte search of 567 strings
in 10 surfaces, 0 found) and looks added a phone section that opened far below its button and a Copy with no sign. One fix pass (5442be8, eleven items) put them right: the effort line says its
base ("for 7 of the 30 tasks finished … the other 23 are not in the hours", or "not estimated"), the number of answers is said once in the method notes, `from` and `to` are the span the
text covers, the tool's answer is always whole JSON under its limit (rows, then multi-step lines, highlights and descriptions left out behind `cut`, else one "too long" sentence with `cut`
-1), any unexpected error is the one refusal sentence, an open multi-step line has no span, a highlighted goal keeps its month and steps, a resume refusal says the resume, a count of one
reads right, and the section scrolls into view once with "Copied." on the Copy button. What changed from the plan while building: the route answers `from: null` and `to` today for all
time (and, since the fix pass, the span covered) and a blank pair is all time; the label is "estimated from your answers" only
when every real size used is checked; large tasks join the hours at ten answers; `Label` is the module's own dataclass; a few fixed sentences gained grammatical variants. What the owner
sees: nothing until he gives a project a `resume:` line (every surface says one fixed sentence), then Stats → Resume context, a command and a tool for a conversation; the deploy,
its checks and back-out are SETUP §18 "This release: task stats, the resume export"; what is left open is "Known open points after task stats 3".

The planned day, stage 1 of three (2026-11-28; design `docs/superpowers/specs/2026-11-28-calendar-and-planned-day-design.md` §5; plan `docs/superpowers/plans/2026-11-28-planned-day-stage-1.md`, built
on the branch `planned-day` from 866f23c). One optional day per task on which he means to work on it, kept in a new table `task_plans` beside the task (no column, no migration, `user_version` 3), written only by the batch op
`plan` and its undo, and drawn on Today, in the brief and on every row's mark; with Soft / Hard beside every date the page sets. Nothing is paid and nothing is heard. Task 1 (f39c80e, fix round 4a4908a) built the table, `plans.py`,
the op with its undo and a merge's carry, the fade rule (a planned task has no fade day) and the reads of Review, the expire and the snapshot through `plans.open_rows` in one statement (so `TYPED_STMTS` and `VOICE_STMTS` did
not move); Stats leaves a plan out (the Apply count is in `stats._rhythm`, not `_lived` as the plan said). Task 2 (68477cd, fix round 8e9a256) added Today's two groups, the overlay's reading of a staged plan, `plans.attach` on the
routes, and the declared differences (PD1 for the two empty groups, named PD1 after the review found S3 already means something else; P1 for the staged plan; the page's own parity test declares PD1 too). Task 3 (147bd76) added the
brief's section and line, the command `plan` and the add line's `@day` (one batch for an add with a plan; the day word of an `@day` is never also a due date). Task 4 (2d6662b, fix round 3244f45 and 87f530f) added the op to Chat,
the connectors and the planner skill (version 2026-11-28), with the `tools/list` pin tightened to compare the whole `stage_changes` / `apply_changes` entry. Task 5 (a9f51ff, fix round d58ad9e) drew it all on the page: the mark, the
picker, the editor's Planned field and Clear plan, Soft / Hard on every date form, the tray's, History's and the Log's words. The reviews found: Task 1, that the nightly snapshot read plan-less rows (a planned fading task was
recorded as fading); Task 2, that the name S3 was taken; Task 4, that the first `tools/list` pin let a third difference pass; Task 5, that the editor dropped or overrode a Soft / Hard choice staged with the date and that
`editRefresh` rebuilt Clear plan so a press could be lost; each fixed in its one round. The whole suite on a9f51ff: 6630 passed, 2 skipped (the baseline on 866f23c: 6553 passed, 2 skipped). The whole-stage review (one Opus reviewer) judged it ready after one fix pass and found two things no task had owned: a plan Chat proposed could not be staged on the page, and the quick due form always sent Soft or Hard, so a stale page could silently soften a hard date; with three smaller findings they are one commit, `f5f00d5`. The rehearsal on two copies found the new build answering as the deployed one with no plans (the brief byte for byte, Review equal) and the back-out trial found the deployed build serving the migrated copy unharmed. The whole suite on f5f00d5: 6643 passed, 2 skipped. Released 2026-11-28 at 21:18 PST with the other two stages in one guarded step pinned to 4d74d9c, at the owner's word. What changed from the plan while building: `dayWords` already existed on the page and is used as it stands; the picker's Set is a button
beside its date box; a day pressed within 400 ms of the picker opening is ignored; emptying the editor's Planned box clears nothing (Clear plan is the one control); the connectors' validator also names any `fields` key other than
`day` as ignored. What the owner sees: a teal `▸ Thu` mark on a planned task's rows, two groups on Today, a line in the brief, "Plan for…" on a row and a Review card, a Planned field in the editor, Soft and Hard beside every date; the
deploy, its checks and back-out are SETUP §18 "This release: the planned day (stage 1)"; what is left open is "Known open points after the planned day, stage 1". Still to come: the Calendar tab (stage 2) and the plan by voice (stage 3).

The Calendar tab, stage 2 of three (2026-11-28; design `docs/superpowers/specs/2026-11-28-calendar-and-planned-day-design.md` §6; plan
`docs/superpowers/plans/2026-11-28-calendar-tab-stage-2.md`, built on the branch `calendar-tab`, stacked on `planned-day`). A tenth tab, after Timeline, that draws what is due, what is planned, what was made, what was finished and the
Google Calendar events on a day, in five zooms, with a pop-up, a "Not on a day yet" panel to drag from and a phone layout; for deciding which days work happens on. Nothing is paid and nothing is heard. Task 1 (ad17b23) kept the events in
the database: the additive table `calendar_events`, `gcal.store` and `prune`, the sweep storing what it fetched, the daily wide fetch (`calendar_keep`, 90 days back and 370 ahead, two file-only keys), and `fetch_events` sending a naive
window as the owner's wall clock; the lead's one live call to Google (keys, types and counts only) found timed starts as 25-character strings with the owner's offset and an all-day end that is the day after, as the code assumed. Task 2
(66c5f8a, fix round a2b9cef) built `calendar_view.py` and `GET /api/calendar` (about 50 statements for a span whatever its length; on a copy of the owner's data a Month 28 to 30 ms and about 64 KB, a Year about 20 ms and 8 KB, so Stats'
read needed no cache); its review found that a firm or soft change staged through the editor was not marked, fixed by `staged_fields` on every task's detail. Task 3 (5571ec5, fix round 3a32ab4) drew the tab, the bar, Month and Year;
Task 4 (6ebfa95, fix round ced6e80) Week, 3 days and Day with the hour grid and the cards; Task 5 (e408d0b, fix round f9badf2) the pop-up, the panel, dragging and the phone. Reviews and looks changed the design's letter in seven places, each
with the lead's reason: the Top rail is not drawn on the tab (a Month cell was about 124 px with it, about 172 without); a due chip in Month does not show its time; Year keeps its own remembered pills (the other zooms' defaults left its past
blank); a timed due date or a reminder outside 07:00 to 21:00 is drawn in the "all day" strip and only an event widens the grid (a 23:59 deadline had grown the grid to 24:00 and put the line out of sight); "+N more" opens that day in the Day view,
and only the foot's counts list in the pop-up; Day draws twelve cards then "+N more"; and the phone bar's hide rule joins the page's bottom rules with plain selectors, with a named allowance in `tests/test_assist_page.py`'s bottom pin. The
reviews also found a pop-up placed under the tray, an answer that destroyed a Day card's date box while it had the focus, a stuck drag flag, and a timing race between an answer and an Apply (now a generation, not a flag), each fixed in the one round.
The whole suite on f9badf2: 6711 passed, 2 skipped, in 10 min 2 s (stage 1's final code: 6643 passed, 2 skipped). The whole-stage review (one Opus reviewer) judged it ready after one fix pass and found no code defect in the must-fix class: the lead completed the looks it asked for, and the fix pass (`f9c20a7`, `eaf8a40`) drew a timed event on every day it covers, corrected the panel's words where nothing drags, left out a phone's empty hour grid and gave the ops skill its section on the daily fetch. The whole suite on the final code: 6716 passed, 2 skipped. Released 2026-11-28 at 21:18 PST with the other two stages in one guarded step pinned to 4d74d9c, at the owner's word. The rehearsal on two copies found the new build answering `GET /api/calendar` for a Month in 28 ms and a Year in 20 ms, the brief byte for byte equal, and `/calendar` a 404 on the deployed build and a 200 on the new one; the back-out
trial found the deployed build serving the migrated copy unharmed. What changed from the design while building: columns `start_at` / `end_at` (END is an SQL keyword); the pop-up's details ride in the calendar's answer so it fetches nothing; a
closed task's due date is not drawn and a dropped task is not drawn as finished; Day is one card per task, whose heading names each kind; a drop back on the server's own plan day unstages. What the owner sees: a Calendar tab (and `/calendar`), the
events from his Google Calendar (when the calendar input is on), the panel of tasks with no day and the pop-up with Done, Move plan… and Open; the deploy, its checks and back-out are SETUP §18 "This release: the Calendar tab (stage 2)"; what is left
open is "Known open points after the Calendar tab, stage 2". Still to come: the plan by voice (stage 3).

The plan by voice, stage 3 of three (2026-11-28; design `docs/superpowers/specs/2026-11-28-calendar-and-planned-day-design.md` §7 and C13; plan
`docs/superpowers/plans/2026-11-28-plan-by-voice-stage-3.md`, built on the branch `plan-voice`, made from `planned-day` beside stage 2 and rebased onto `calendar-tab` before the documents; commits 6fe5df8 (the plan) to 76be6cf (the fix
pass)). A plan is now heard, asked for and set by voice, and a database with no plans, or a session that never says "plan", answers word for word as before. Nothing is paid beyond the existing `aloud-turn` budget and no Claude run
kind is new. Task 1 (7b688b1, fix round 49b30ca) made a task's line and Review's card say "planned for Thursday" (or "it was planned for Tuesday") and added the view `planned` ("what's planned today, tomorrow, this week", Assist mode only,
the views' count pinned 17 to 18); its review found that a task staged done or dropped was still said as planned (fixed where the plan is spoken, not in the overlay) and that a list over several days named no plan day (it now says each).
Task 2 (305ec75, fix round c1a6c3b) gave the edit tool both voice modes use a `plan` field, staged only as `<id>:plan` for the task in focus and read back from the tray; its review found that an empty string cleared a plan (now the
unclear-day refusal), and the proof of a merge exposed a fault, fixed: a task with a merge staged for it takes no plan. Task 3 (64bd252, fix round db3ca26) added the fixed phrases ("plan it for <day>", "plan the second one for <day>",
"clear the plan"), the two-slot reader for the two compounds, their confirmations and the guide's entries; the builder stopped before building because `tests/test_assist_match.py` pinned the confirm table's changes, and the lead
ruled that one pin moves on purpose. Its review found that "I meant <day>" decided plan or due from a record other writers never updated (now the tray's revision rule), that a barred task should be refused in place of the question, and
that a staged plan taken back was not said so. The whole suite on db3ca26 (all three stages together): 6803 passed, 2 skipped, in 10 min 20 s (stage 2's final code: 6716 passed, 2 skipped). The free rehearsal on a copy and the one
paid check (two model turns on Sonnet, $0.0882 at API prices, ceiling $0.45; two tray rows, each `<id>:plan`, origin `assistant`, deciding nothing, no due row, nothing applied) found nothing to fix. The whole-stage review (one Opus
reviewer) judged it ready after one fix pass (76be6cf): "I meant <day>" after a plan Claude staged moved the due date, and three of the edit tool's tests compared against a commit the rebase had dropped (now 866f23c on `main`, each
asserting its literal results first). The whole suite on the final head of all three stages (5c9f076): 6809 passed, 2 skipped. Released 2026-11-28 at 21:18 PST with the other two stages in one guarded step pinned to 4d74d9c, at the owner's word. What changed from the design while building: the read-back says the long day and a line the short one; an empty window is said
in the existing window words; a task barred from a plan is refused in Task 2's sentence; the plan wrongly listed `tests/test_assist_match.py` under pins that must not move. What the owner sees once released: a task's line says "planned for
Friday"; "what's planned this week" lists what he planned; "plan it for Friday" and "clear the plan" stage a plan in Assist mode; at a Review item, with sentences through Claude on, he says it in a sentence. The deploy, its checks and back-out are
SETUP §18 "This release: the plan by voice (stage 3)"; what is left open is "Known open points after the plan by voice, stage 3". The design's three stages are all built; none is released.

The calendar's Edit menu and Talk on the Calendar tab (built 2026-11-29, designed 2026-11-28, released 2026-11-29 at 05:22 PST pinned to 9e93f2b; design `docs/superpowers/specs/2026-11-28-calendar-edit-and-talk-design.md`; plan
`docs/superpowers/plans/2026-11-28-calendar-edit-and-talk.md`; two tracks in two worktrees, the page on the branch `calendar-more` and the voice's server side on `calendar-voice`, joined by the say route's one optional field `screen`; commits
ce4f451 (the plan) to the head of `calendar-more`). Asked for by the owner on 2026-11-28 after using the released Calendar tab: change a due date or add a reminder from a task's pop-up, talk while looking at the days, Month that says
what it hides, the Calendar tab second, and a voice that knows the days on screen and can change several tasks he names in one sentence. Nothing is paid beyond the existing `aloud-turn` line, no Claude run kind, Settings key or table
is new, no data changes, and five additive columns (`aloud_turns.screen_json`, `claude_mode`, `named_json`, `fed_strangers` and `assistant_read.strangers`). Page track: P1 (72381c0) made Calendar the second tab, took the date out of the header, ordered a day's lines due dates, plans, events, finished,
created and typed the overflow ("+N due", "+N planned", "+N events", "+N more"); P2 (68e8a6c) gave the pop-up and Day view's cards an Edit menu with the due and reminder forms in place and clickable Due and Reminder rows; P3 (e1beb72)
added selecting a day, Talk and its stack on the tab, the screen sent with each Assist turn and the fold of "Not on a day yet" while a session talks, with the controller's three edits declared as three `EQUIVALENT` entries. P2's review
found that a Day card's form and the pop-up's form for the same task were both drawn, so `stageReminder` read the wrong one (fixed in fa7c931: `cal.formIn`, a form stays where it was opened) and P3's review found that the tab's own
one-column CSS rule outweighed the stack's column; the lead fixed that, two missing `ui.card` guards and a finished task's pop-up bringing a closed task into focus (417a872) while looking at the page in a headless browser at 1440, 1100
and 390 px. Voice track: V1 (00cc9ac) carried the screen through a turn and taught Assist mode's fixed phrases "this day", "that day", "the day on screen", "on screen", "the days on screen", "these days", and found that a column of
`aloud_sessions` fails both golden walks, so the screen is kept on the Claude turn's own row; the lead ruled after its review that a screen word is a fixed phrase only when the turn carries a screen (off the Calendar tab "plan it for that
day" must still reach Claude). V2 (8318e73) added the view `day` ("what's on this day": a day's stored calendar events, then what is due or planned) and told Claude the screen in the message and four prompt lines; its review found the
events sentence unbounded and an unsayable title uncounted (fixed in 0e34d28: each title cleaned as a mail's subject and cut at twelve words and sixty characters, the sentence held to one clip, five, then three, then one event named
before any task name, an unsayable event counted). V3 (7aab6b8) added `assistant_edit`: up to ten tasks he names (or every task planned for a day) staged all or nothing in one tray write, read back by Factotum, taken back by one "undo", behind
the file-only switch `assistant.edit_named`; its review found that the model's `add_task` in the same turn overwrote the call's record, that a turn that opened in Review mode could reach the tool through `assistant_view`, that a page
row the call replaced was replaced silently, and that the ruling to refuse after a turn that read others' words must look only at fetching tools; its fix round (in the `calendar-voice` worktree, merged before the release) (0e45272) made each
so: the call's record moved to the turn's own row (`aloud_turns.named_json`) and one turn either adds a task or changes named tasks, never both ("A task was added in this turn, so nothing was staged. Say the change again."); the turn's opening
mode is kept (`aloud_turns.claude_mode`) so a turn that opened in Review mode is refused; the tool is refused after a read through any fetching tool (every recorded read but a task's or a view's, a hand-off's report included); "This replaces a change you made on the page." is said once; "undo" takes back every row of the call that still stands unless a hand pressed since; a name from a
mail is quoted in the read-back; and two older prompt lines were reworded to name `focus_edit` and `focus_decide` (and `assistant_edit`). Two automatic security reviews then found the others'-words gate too narrow, and two more rounds of V3's builder (81725f8, 08f7ca6) made it as built: its scope is the whole talk
(one Claude process serves one session and ends with it), it fails closed, and, after the whole-stage review, it says "I can change tasks by name only at the start of a talk, before a task, a list or someone else's words come up. Close what is open, stop, tap Talk again, and say the change." (a talk started with a task open is refused at once); a fetching tool's read, a task or view
read whose result held a stranger's text (`assistant_read.strangers`), a finding card or an answered lookup, and any turn whose message carried `data` (`aloud_turns.fed_strangers`) close it for the rest of the talk, so the tool works only
as the opening of a fresh talk with nothing in focus and no list, and `focus_edit` and `assistant_edit` can no longer share a turn; the strictness is the safe default and whether to loosen it is the owner's decision (OPEN_POINTS). That makes five
additive columns and no version bump, `__main__._not_migrated` names up to thirty-two missing things, and the prompt tells Claude to find a named task with `tasks_search` or `tasks_query`, not `task_get`. The two
tracks were merged (b160700) for the first whole-suite run of both together, which found four pins the work moved (fixed on purpose) and, in a free rehearsal on a copy, that a change staged by the voice was not drawn on the Calendar tab
while Talk's typed box held the page (811eaa0: the tray's redraw asks `calRedraw`). The free rehearsal (a real Assist session on a copy, typed turns from the Calendar tab): "what's on this day" said the day's events and then its tasks,
"what's planned on screen" answered for the span from today, "plan it for this day" staged the plan on the selected day and "undo" took it back, and with no day selected the fixed refusal was said; a full Month cell was found to be selected
by the space beside its number or under its lines. The second whole-suite run (a138f34, both tracks and V3's fix round): 6965 passed, 2 skipped. The paid check (the lead, a migrated backup-API copy, ceiling $1.00): five model turns on Sonnet, $0.2209 in all, nothing applied; a fresh talk moved
a day's plans to the next day through `planned_on` and Factotum read both back by name; the task in focus was planned for the screen's selected day; the view `day` was reached through the model with the screen; two tasks named in one sentence
were staged, read back and taken back whole by "undo"; one sentence that asked for what was already so staged nothing. The whole-stage review (one Opus reviewer, `c9cae66..c32d2fb`) judged it "Ready for release after the fix pass", the protected
paths untouched, the seam holding and the back-out safe, and found four things, all fixed in 9e98159 and 09eeace: the gate's sentence was untrue for most refusals and its remedy failed when a talk opens with a task open (reworded as above);
the model's `focus_undo` took back a stale named act in place of the focus's own decision (now only when the focus has nothing of its own in the tray); a key that moves the calendar's view left a Day card's form set (`calKey` now shuts it, as a click
does); and a `tasks_search` snippet or a `tasks_query` why now of a task not his own was exempt (now closes the gate). The lead's sixth paid turn (the named-tasks sentence, $0.0493, $0.2702 in all) was refused by that gate: the model's two task searches hit tasks made from recordings, each with a snippet, so under the strict gate a task he names could never be changed unless it was his own by hand; a finding, not a pass. The ruling kept the gate and moved the lookup to the server: `assistant_edit` takes `name` (the words he used) beside `task` and Factotum finds the task among the open tasks (a run of whole words, else every word; one fit only; "No open task has that name, so nothing was staged." or "More than one open task has that name, so nothing was staged. Say more of its name."), recording no read and handing the model no candidate (6da3c13). The seventh paid turn (the same sentence against the final code, $0.0901, $0.3603 in all, inside the $1.00 ceiling) passed: the model passed both names and looked nothing up, Factotum found both tasks, read each back by name, and "undo" took the pair back; nothing was applied on the copy. A last automatic security review kept the tool's answer in the record of what the model was shown (69040dc). The Review-only mark was also done (`_fed` only for a session that
can be in Assist mode), the hand-run `assistant` command gained `--screen FROM:TO[:DAY]`, and the whole-stage fix pass's list passed: 2687. The whole suite on the final code (793baaa): 7011 passed, 2 skipped, no failure. What changed from the design while building: the screen is on the turn's row, not the
session's; screen words need a screen on the turn; the multi-task tool is refused for the rest of a talk once others' words reached Claude and after a turn that opened in Review mode; Year selects no day; four sentences were added that
the design did not name. What the owner sees once released: Calendar is the second tab and the header has no date; the pop-up has Done, Edit, Move plan… and Open, and Edit opens Due date…, Reminder…, Pin to Top, Snooze to tomorrow
and Drop; a click on a day selects it; Talk works on the Calendar tab and "plan it for this day", "what's due on screen" and "what's on this day" work in Assist mode; and "move everything I planned for Friday to Saturday" is staged,
read back and waits for Apply. The deploy, its checks and back-out are SETUP §18 "This release: the calendar's Edit menu and Talk on the Calendar tab"; what is left open is "Known open points after the calendar's Edit menu and Talk on
the Calendar tab".

The suggested link's question on Review (built 2026-11-29, designed and approved the same day, branch `link-question`, released 2026-11-29 at 22:27 PST pinned to aa245d5; design `docs/superpowers/specs/2026-11-29-suggested-link-question-design.md`).
A link whose kind is not known (`any`) used to show four bare buttons under the decisions, and only one direction could be said. The card now asks the question above the note box and the decisions: "Is this task linked to
Task-12?" with Link… and Not related, Link… opening five ways (this one is a step of the other, the other is a step of this one, waits on, frees, the same task); the new `has_step` and `frees` stage the row on the other
task, so either card can say which way, and an answer on either card settles both. By voice the card closes "Link it, or not related?", "yes" and "link it" answer "Which way? …", a way is said back with its direction, and
Keep says the link still waits (on a kind-`any` card; the page says it on every kind). Known kinds' options, the recordings and a card with no suggestion are unchanged. No migration, no setting, no paid run. What it left open:
OPEN_POINTS "Known open points after the suggested link's question". The deploy is SETUP §18 "This release: the suggested link's question".

A task the owner named, after reading (built 2026-12-02, asked for and designed the same day, branch `named-after-read`, released 2026-12-02 at 15:41 PST pinned to 5b63cd7; design `docs/superpowers/specs/2026-12-02-named-task-after-reading-design.md`).
In Talk he said, as the first sentence of a fresh talk, that a task (by its number) had changed and asked for it to be updated from his mail; the model read the task and the mail and called `assistant_edit`, which refused
every time, because the others'-words gate closes on the very read the change needs, and "task 12" in `name` was looked for among task names. Now, after others' words, `assistant_edit` still takes a task whose number the same
sentence says ("task <N>", read from his raw words), at most three, with no `planned_on`; any entry by name and any other call is refused whole with a new sentence
that says so and offers the number ("Once a task, a list or someone else's words have come up in a talk, I change only a task whose number you say in the same sentence. Say its number with the change, or stop, tap Talk again, and say it."). The
first builds also took a task named by its name inside his sentence; three automatic security reviews the same day each found a way a stranger's text could still choose a task through that matching (a part of his instruction,
"check my email"; a trailing generic word taken off a task's name, "update the" for "Update the project"; a name read across a full stop, "Read my mail. Update the budget." for "Mail update"), and a fourth fix would have been one more
edge of a parser, so naming by name after others' words was removed before any release, and `review_mcp` went back to the base but for the sentence. The number is read from his raw words, so "the task. 12 more" names nothing. A number he says in the sentence counts as given in any talk, and a `name` that is only a number is that task. A talk without others' words answers as before otherwise. No migration, no setting, no new paid run kind. What it left open: OPEN_POINTS "Known open
points after a task the owner named, after reading". The deploy is SETUP §18 "This release: a task the owner named, after reading".

The December backlog round (built 2026-12-11 at the owner's order of 2026-12-10, six branches merged into `backlog-dec`; not yet released when this was written).
The owner answered the three questions open since the assistant's stage 2A: a spoken Apply stays trusted like a tap (the code was right; the 2026-11-20 convention that
read stricter now says so), Claude's edit of a field he staged replaces his and says so, and a rename Claude staged is read back with its new name. He also said the app,
voice mode included, had been tested on his iPhone and his Windows laptop, in Edge and in the installed app. What was built: **ntfy is removed** (`factotum/notify.py`
and its keys gone; the app's own notifications are the one sender, a reminder is marked sent only when a device took it, and a failed recording's alert goes to the app,
else to the brief's address; what an older install left is ignored); **a Claude run the service's end cut short** now leaves one failed `runs` row at the next start,
counted by the day's bounds at its budget (`claude/marks.py`, the table `runs_open`; open points F5 and HIGHLIGHTS); **the target fixed before reading**
(`assistant_target`, `aloud_turns.target_json`) lets a task he names by its name in the sentence that asks for a reading be changed after the reading, and **the app's
own voice** (`aloud_turns.clear_of_app`) keeps a number heard in the app's own reading from naming a task; **the rename read-back** says "renamed to “…”", marked as
Claude's words, while Review mode's recorded sentences keep "renamed"; **cards**: an accept and its `batch_id` commit with the batch (`batches.apply(before_commit=)`)
and a reopen after History's undo sets the card's reminder again; **the Plaud trigger's keyword fallback** no longer takes a recording another mail or Factotum
already holds; **the hand-off wrapper** keeps a launch whose `systemd-run` passed its bound and exits 1 (W1). The tests: the three Review group-route tests that failed
from about 2026-12-09 fix the owner's day (`reminders.local_now`), and the fixture file holds made-up values in place of the owner's name, addresses, hosts and ids.
The eight recordings the trigger passed over on 2026-12-10 had been synced by hand that evening. Additive only (one table, two columns), no new setting, no new paid run
kind. What it left open: OPEN_POINTS "The December backlog round". The deploy is SETUP §18 "This release: the December backlog round".

The suggested link that kept coming back (fixed 2026-12-11 on branch `link-loop`, the server's part and the page's; deployed 2026-12-11 at 21:04 PST as `dc7157f`). The owner found two tasks
coming back on Review, each card asking to be linked to the other, until he picked an arbitrary link. Four causes, four fixes he approved: **a ripple's note names the
task it is about** (`ripple.apply`: the first changed task of the run that the noted task is one link away from, no longer the run's first changed task, which a
neighbour of the second one was headed with); **the text detector does not read a ripple's own note** (`suggestions.refs_in`, `_RIPPLE_NOTE`: a dated "Ripple
from Task-N" line names no task, so a note no longer makes a suggestion between tasks the owner never related); **a suggested link of no known kind is asked on one
card** (`relations.asks_here`, used by `lifecycle.review_reasons`, `reason_texts` and `review_queue._finish`: the card of the task its row lives on; the badges and
the opened task still show it at both ends); and **Keep leaves such a link unlinked** (`review_decide.plan`, `KEEP_SETTLES`, label `not linked to Task-N`: the
dismissal Not related makes, deciding the item, so Take back and Undo bring it back). The owner reversed the rule of 2026-11-20 that Keep does not answer a suggested
link; it is reversed for kind `any` only, because a Keep on a `part_of` card is in the golden walk's recording (step 67), which is never re-recorded. The voice says
"Kept, and not linked to the other task." No migration, no setting, no new paid run kind. On the page (branch `link-loop-page`), the suggested link's block gained **Open**, which shows the other task's details inside the card, read-only, and
turns into Hide; the Keep line says what Keep does for each kind. What it left open: OPEN_POINTS "The suggested link that kept coming back". The deploy is SETUP §18
"This release: the suggested link that kept coming back". **The same day, at the owner's order, the card's own line**: Review's "A linked task
changed (Task-N)" and the "Since you last looked" block named the ripple run's first changed task on every card; they name the changed tasks
the card's task is one link away from, read from the links when the card is read (`relations.annotate`, `relations.one_link_away`,
`ripple.since`), and the whole run when none is. Nothing stored, no migration.

**Every calendar of every Google account** (built 2026-12-15, branch `calendar-accounts`, at the owner's report). Events on the owner's university
calendar were not on the Calendar tab. The cause was the design, not a fault: `gcal.events` read one calendar with one token, the token was
another of his Google accounts, and nothing anywhere said that a calendar he uses was not being read. Now the file names further sign-ins
(`sources.calendar.more_accounts`, each read-only with a token file of its own, consented with `google-auth --account NAME`) and
`sources.calendar.every_calendar: true` reads every calendar ticked in Google Calendar's list for each of them; the answers are one list, one
event once; a failing sign-in stops the whole fetch so `store` never deletes what it could not answer, and one that has not consented is
named in the Log every day; `calendar-check --calendars` shows what each sign-in reads and leaves out. No migration, no Settings key, nothing
on the page, no paid run. SPEC §6 "More than one Google account, more than one calendar"; `docs/conventions/inputs.md`; SETUP §6 step 9 and
§18. What it left open: OPEN_POINTS "Every calendar of every Google account".

**The task-stats design is built out with this stage** (1a, 1f, 1s, 1v, 1b, 1t, 2 and 3). What the design still leaves open is only what OPEN_POINTS lists under each stage, above
all "Known open points after task stats 3": two figures the design names and does not define (elapsed days for dated deliverables, the catalogue's F5), the reading of the resume's
floors for large tasks, no egress row for the export, and what was not rehearsed.
Retiring the old Notion
pages and plaud-sync is the user's checklist (SETUP §15). Update this paragraph when something lands.
