"""SQLite schema and helpers. The schema is SPEC.md §4, verbatim where it matters."""
from __future__ import annotations

import json
import sqlite3
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Callable, NamedTuple

SCHEMA = """
CREATE TABLE IF NOT EXISTS tasks (
  id INTEGER PRIMARY KEY,
  name TEXT NOT NULL,
  project TEXT, area TEXT,
  status TEXT NOT NULL DEFAULT 'open',          -- open|done|dropped|faded|lapsed
  legacy_status TEXT,                            -- Inbox/Next/In progress/Waiting from the Notion import
  top_rank INTEGER, longterm INTEGER NOT NULL DEFAULT 0,
  due TEXT, due_is_datetime INTEGER NOT NULL DEFAULT 0, hard INTEGER NOT NULL DEFAULT 0,
  effort TEXT,
  source TEXT, source_key TEXT UNIQUE, source_link TEXT, account TEXT,
  counterpart TEXT, waiting_on TEXT, waiting_since TEXT,
  context TEXT, why_now TEXT, score REAL, priority TEXT, manual_priority TEXT,
  mentions INTEGER NOT NULL DEFAULT 1, last_mention_at TEXT,
  created_at TEXT NOT NULL, edited_at TEXT NOT NULL,
  completed_at TEXT, closed_by TEXT,
  snoozed_until TEXT, last_reviewed_at TEXT,
  last_offered_at TEXT,                          -- last day a Review page showed this row (the automations only expire what was shown)
  calendar_event TEXT, notion_page_id TEXT, canvas_id TEXT,
  mirrored_at TEXT,                              -- when the Notion mirror last pushed this row (not an edit)
  close_on_sent_since TEXT,                      -- a watch: close when mail to close_on_sent_to is sent after this time
  close_on_sent_to TEXT,                         -- the watched address(es); its own column so a watch never makes anyone a contact
  outcome TEXT,                                  -- how a closed task ended, at most 300 characters
  neighbours_seen_at TEXT                        -- when the owner last looked at this task's neighbours (not an edit, not in TASK_FIELDS)
);
CREATE INDEX IF NOT EXISTS idx_tasks_status ON tasks(status);
CREATE INDEX IF NOT EXISTS idx_tasks_project ON tasks(project);

CREATE TABLE IF NOT EXISTS reminders (
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  task_id INTEGER NOT NULL REFERENCES tasks(id),
  fire_at TEXT NOT NULL, label TEXT,
  repeat TEXT,                                   -- NULL|daily|weekdays|weekly|monthly
  status TEXT NOT NULL DEFAULT 'pending',        -- pending|sent|snoozed|done|done_said (its outcome saved)|cancelled
  ntfy_seq TEXT, token TEXT, created_by TEXT, created_at TEXT NOT NULL,
  sent_at TEXT                                   -- when it was pushed; the action token is valid 24 h from here
);
CREATE TABLE IF NOT EXISTS links (
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  task_id INTEGER NOT NULL REFERENCES tasks(id),
  kind TEXT NOT NULL,                            -- plaud_note|notion_page|canvas|mail_thread|mail_message|calendar (the old `task` kind: migration 1)
  ref TEXT NOT NULL, label TEXT, account TEXT,
  created_at TEXT NOT NULL, last_seen_at TEXT,
  UNIQUE(task_id, kind, ref)
);
CREATE TABLE IF NOT EXISTS mentions (
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  task_id INTEGER NOT NULL REFERENCES tasks(id),
  source_kind TEXT NOT NULL, source_ref TEXT, at TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS batches (
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  created_at TEXT NOT NULL, applied_at TEXT, undone_at TEXT,
  source TEXT NOT NULL,                          -- ui|command|chat|review|automation|import
  undo_json TEXT,
  cause_json TEXT                                -- what set the batch off (a ripple from another task), or NULL
);
CREATE TABLE IF NOT EXISTS changes (
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  batch_id INTEGER NOT NULL REFERENCES batches(id),
  task_id INTEGER NOT NULL, field TEXT NOT NULL, old TEXT, new TEXT, note TEXT
);
CREATE TABLE IF NOT EXISTS relations (             -- links between tasks (design §5.1); soft-deleted so History and undo keep the row
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  src INTEGER NOT NULL REFERENCES tasks(id),
  dst INTEGER NOT NULL REFERENCES tasks(id),
  kind TEXT NOT NULL,                               -- part_of | waits_on | same_as
  why TEXT,
  source TEXT NOT NULL,
  batch_id INTEGER,
  created_at TEXT NOT NULL,
  removed_at TEXT,
  removed_batch_id INTEGER,
  CHECK (src <> dst)
);
CREATE UNIQUE INDEX IF NOT EXISTS idx_relations_active ON relations(src, dst, kind) WHERE removed_at IS NULL;
CREATE INDEX IF NOT EXISTS idx_relations_src ON relations(src);
CREATE INDEX IF NOT EXISTS idx_relations_dst ON relations(dst);
CREATE TABLE IF NOT EXISTS ripple_queue (          -- linked tasks a batch changed, waiting for a ripple run (factotum/ripple.py)
  task_id INTEGER PRIMARY KEY REFERENCES tasks(id),
  queued_at TEXT NOT NULL,                          -- the latest batch that queued it; the quiet period counts from here
  batches_json TEXT NOT NULL,                       -- every batch id that queued it since its last run, oldest first
  last_batch_id INTEGER NOT NULL,                   -- a run deletes the row only while this is still what it ran
  what_json TEXT NOT NULL,                          -- what changed: closed, merge, name, text, due, hard, outcome
  now INTEGER NOT NULL DEFAULT 0,                   -- 1 once an outcome arrived: run without waiting
  attempts INTEGER NOT NULL DEFAULT 0
);
CREATE TABLE IF NOT EXISTS chat_threads (
  id INTEGER PRIMARY KEY AUTOINCREMENT, title TEXT, claude_session_id TEXT, created_at TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS chat_messages (
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  thread_id INTEGER NOT NULL REFERENCES chat_threads(id),
  role TEXT NOT NULL, text TEXT, attached_json TEXT, proposals_json TEXT, cost_usd REAL, created_at TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS evidence (              -- what the sweeps found and the planner proposes (SPEC §6, §8.2)
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  task_id INTEGER REFERENCES tasks(id),             -- NULL for a candidate not yet matched to a task
  kind TEXT NOT NULL,                               -- reply_from_waiting|sent_to_counterpart|thread_updated|ics|confirmation|proposal
  ref TEXT, account TEXT, label TEXT, excerpt TEXT, at TEXT NOT NULL,
  judged_at TEXT, verdict TEXT                      -- set by the planner (or Review) once acted on
);
CREATE TABLE IF NOT EXISTS trigger_seen (          -- mail uids the Plaud trigger has handled (never reprocessed)
  account TEXT NOT NULL, uid INTEGER NOT NULL, subject TEXT, at TEXT NOT NULL, ok INTEGER,
  PRIMARY KEY (account, uid)
);
CREATE TABLE IF NOT EXISTS runs (
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  kind TEXT NOT NULL, started_at TEXT NOT NULL, duration_ms INTEGER, cost_usd REAL,
  ok INTEGER, summary TEXT, error TEXT
);
CREATE TABLE IF NOT EXISTS accounts (
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  address TEXT NOT NULL UNIQUE, display TEXT, enabled INTEGER NOT NULL DEFAULT 1, roles_json TEXT NOT NULL DEFAULT '[]'
);
CREATE TABLE IF NOT EXISTS proposals (             -- batches staged by a skill (SPEC §15): the tray applies or dismisses them
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  source TEXT NOT NULL, label TEXT, changes_json TEXT NOT NULL, created_at TEXT NOT NULL,
  applied_at TEXT, batch_id INTEGER, dismissed_at TEXT
);
CREATE TABLE IF NOT EXISTS oauth_clients (         -- connectors registered through /oauth/register (SPEC §15); tokens are hashes
  client_id TEXT PRIMARY KEY, name TEXT, secret_hash TEXT, redirect_uris_json TEXT NOT NULL, auth_method TEXT NOT NULL,
  created_at TEXT NOT NULL, revoked_at TEXT, last_used_at TEXT
);
CREATE TABLE IF NOT EXISTS oauth_codes (
  code_hash TEXT PRIMARY KEY, client_id TEXT NOT NULL, redirect_uri TEXT NOT NULL, code_challenge TEXT NOT NULL, scope TEXT, resource TEXT,
  expires_at TEXT NOT NULL, used_at TEXT
);
CREATE TABLE IF NOT EXISTS oauth_tokens (
  id INTEGER PRIMARY KEY AUTOINCREMENT, token_hash TEXT NOT NULL UNIQUE, kind TEXT NOT NULL, client_id TEXT NOT NULL, scope TEXT,
  expires_at TEXT NOT NULL, created_at TEXT NOT NULL, revoked_at TEXT, last_used_at TEXT
);
CREATE TABLE IF NOT EXISTS settings (
  key TEXT PRIMARY KEY, value_json TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS push_subscriptions (    -- one row per device that turned app notifications on (stage 2)
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  endpoint TEXT NOT NULL UNIQUE,                  -- the push service's address for this device
  p256dh TEXT NOT NULL, auth TEXT NOT NULL,       -- the device's public key and secret, base64url as the browser gives them
  label TEXT NOT NULL,                            -- "iPhone", "Chrome on Windows"
  origin TEXT NOT NULL,                           -- the app's origin on that device; a notification's links are built on it
  created_at TEXT NOT NULL,
  last_success_at TEXT, last_failure_at TEXT, last_error TEXT
);
CREATE TABLE IF NOT EXISTS tray (                  -- what is staged, one tray for every device (spoken Review stage 1, factotum/tray.py)
  key TEXT PRIMARY KEY,                            -- the page's stageKey as text
  pos INTEGER NOT NULL,                            -- the order shown and applied; a key staged again keeps its place
  entry_json TEXT NOT NULL,                        -- {task_id, op, fields, label, expect?, note?, from_chat?, ev?, fsug?, prop?}
  decides TEXT,                                    -- the item key this row's decision settles (t:412, s:186), or NULL
  origin TEXT NOT NULL,                            -- page | carry | connector | skill
  device TEXT,                                     -- the page's deviceLabel(), NULL for a connector
  rev INTEGER NOT NULL,                            -- the tray revision of this row's last write
  staged_at TEXT NOT NULL, updated_at TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_tray_decides ON tray(decides) WHERE decides IS NOT NULL;
CREATE TABLE IF NOT EXISTS tray_rev (id INTEGER PRIMARY KEY CHECK (id = 1), rev INTEGER NOT NULL);
CREATE TABLE IF NOT EXISTS tray_carried (          -- what a browser's old tray handed over, so nothing is carried twice
  fp TEXT PRIMARY KEY,                             -- sha256 of key + canonical entry JSON
  carry_id TEXT NOT NULL, at TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS walks (                 -- an ordered list of item keys with a cursor (factotum/walk.py); Review's pass is kind 'review'
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  kind TEXT NOT NULL,                              -- review (stage 1); list, one (stage 2)
  session_id INTEGER,                              -- NULL: shared by every device (Review); else the aloud session owning it (stage 2)
  parent_id INTEGER,                               -- the walk it was copied from (stage 2)
  view_json TEXT,                                  -- the view that made a list (stage 2)
  stepping INTEGER NOT NULL DEFAULT 0,             -- a list steps as Review does once asked (stage 3)
  cursor_rev INTEGER NOT NULL DEFAULT 0,           -- +1 whenever the item in front or the state changes (stage 2's focus token)
  day TEXT NOT NULL, started_at TEXT NOT NULL, started_by TEXT, cursor_key TEXT,
  state TEXT NOT NULL DEFAULT 'item', lap INTEGER NOT NULL DEFAULT 1, looked INTEGER NOT NULL DEFAULT 0,
  rev INTEGER NOT NULL DEFAULT 1, moved_at TEXT, moved_by TEXT, drivers_json TEXT, ended_at TEXT, end_why TEXT,
  own_json TEXT                                    -- a session walk's record of its own doing (stage 2; also in MIGRATIONS)
);                                                 -- the thirteen before own_json: review_passes' columns, same names, same meanings
CREATE UNIQUE INDEX IF NOT EXISTS idx_walk_live ON walks(kind, IFNULL(session_id, 0)) WHERE ended_at IS NULL;
CREATE TABLE IF NOT EXISTS walk_items (
  walk_id INTEGER NOT NULL REFERENCES walks(id), key TEXT NOT NULL, pos REAL NOT NULL, kind TEXT NOT NULL,
  members_json TEXT, added_at TEXT NOT NULL, arrived_at TEXT, passed_at TEXT, passes INTEGER NOT NULL DEFAULT 0,
  done_batch_id INTEGER, read_at TEXT,             -- read_at: a list row read out (stage 2)
  PRIMARY KEY (walk_id, key)
);
CREATE TABLE IF NOT EXISTS aloud_sessions (        -- one Review aloud session (factotum/aloud/session.py)
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  started_at TEXT NOT NULL, device TEXT, pass_id INTEGER,
  last_at TEXT NOT NULL,                           -- its last start, speak or said: a session quiet for STALE_S is over
  items_read INTEGER NOT NULL DEFAULT 0,           -- items whose own sentence was heard to the end
  ended_at TEXT, end_why TEXT                      -- stopped | left | closed | idle | taken_over | restart
);
CREATE UNIQUE INDEX IF NOT EXISTS idx_aloud_live ON aloud_sessions((ended_at IS NULL)) WHERE ended_at IS NULL;
CREATE TABLE IF NOT EXISTS aloud_read (            -- the items a Review aloud session read out, so items_read counts each once per session
  session_id INTEGER NOT NULL, key TEXT NOT NULL, at TEXT NOT NULL,
  PRIMARY KEY (session_id, key)
);
CREATE TABLE IF NOT EXISTS aloud_turns (           -- one thing the owner said, typed or tapped in a Review aloud session (aloud/turns.py); never audio
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  session_id INTEGER NOT NULL, seq INTEGER NOT NULL, at TEXT NOT NULL,
  front TEXT,                                      -- the item drawn in front when it began (rp.drawn)
  by TEXT NOT NULL,                                -- voice | typed | tap
  heard TEXT,                                      -- what the ear wrote, or what was typed: at most 300 characters
  how TEXT NOT NULL,                               -- hearing | matched | asked | answered | not_understood | noise | dropped | failed | claude
  what TEXT,                                       -- the match (keep, later, next, apply, yes, …) or why it was dropped (old, newer, pressed, moved, ended, lapsed)
  logprob REAL, speech_ms INTEGER, audio_ms INTEGER, hear_ms INTEGER, act_ms INTEGER,
  UNIQUE (session_id, seq)
);
CREATE TABLE IF NOT EXISTS assistant_seen (        -- every task id the server handed an aloud session's model, and how (the assistant, stage 2)
  session_id INTEGER NOT NULL, task_id INTEGER NOT NULL, how TEXT NOT NULL, at TEXT NOT NULL,
  PRIMARY KEY (session_id, task_id)
);
CREATE TABLE IF NOT EXISTS assistant_read (        -- others' text an aloud session's tools returned to its model (the assistant, stage 2)
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  session_id INTEGER NOT NULL, seq INTEGER,
  kind TEXT NOT NULL, label TEXT NOT NULL, ref TEXT, at TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_assistant_read_session ON assistant_read(session_id);
CREATE TABLE IF NOT EXISTS cards (                 -- the holding place (the assistant, stage 3; cards.py): what the assistant made that is not a task change; never `evidence`
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  kind TEXT NOT NULL,                              -- task (stage 3); finding and prompt are stages 4 and 5
  state TEXT NOT NULL DEFAULT 'waiting',           -- waiting | accepted | discarded (an accepted card whose batch was undone reads waiting)
  made_at TEXT NOT NULL,
  made_by TEXT NOT NULL,                           -- assistant | said | reader
  session_id INTEGER, turn_seq INTEGER,            -- the voice session and turn that made it
  task_id INTEGER,                                 -- the task it is about, if any
  lookup_id INTEGER,                               -- stage 4
  title TEXT NOT NULL,                             -- at most 80 characters; others' words when `others` is 1
  body_json TEXT,                                  -- a task card: its draft, as the allowlist cards.allowed keeps it
  others INTEGER NOT NULL DEFAULT 1,               -- 1: the title and body are a model's or a stranger's words (data, never said as Factotum's)
  said_at TEXT, heard_at TEXT,
  decided_at TEXT, decided_by TEXT, decided_how TEXT,   -- decided_how: tap | said | expired
  batch_id INTEGER,                                -- the accept's batch
  rev INTEGER NOT NULL DEFAULT 1                   -- compare-and-set for accept, discard and their undo
);
CREATE INDEX IF NOT EXISTS idx_cards_state ON cards(state, kind);
CREATE TABLE IF NOT EXISTS lookups (               -- a web lookup the owner asked for (the assistant, stage 4; outside.py): the question, on whose say, the reader's run
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  session_id INTEGER, turn_seq INTEGER,            -- the voice session and turn that asked
  asked_at TEXT NOT NULL,
  question TEXT NOT NULL,                          -- at most 200 characters
  qnorm TEXT NOT NULL,                             -- the question normalised, for reuse within 30 minutes
  task_id INTEGER,                                 -- the task in focus when it was about the focus
  own_words INTEGER NOT NULL,                      -- 1: every word was the owner's own from that turn
  state TEXT NOT NULL,                             -- asking | queued | running | done | failed | declined | lapsed | lost
  confirmed_by TEXT, confirmed_at TEXT,            -- own_words | said | tap
  fetch INTEGER NOT NULL,                          -- 1: whole pages (WebFetch) allowed
  run_id INTEGER, searches INTEGER, fetches INTEGER, cost_usd REAL,
  started_at TEXT, ended_at TEXT,
  error TEXT,                                      -- a fixed reason key (outside.ERRORS)
  card_id INTEGER, card_token_hash TEXT            -- the finding card; the hash of the row's own token for a question edited on the card
);
CREATE INDEX IF NOT EXISTS idx_lookups_state ON lookups(state);
CREATE INDEX IF NOT EXISTS idx_lookups_session ON lookups(session_id);
CREATE TABLE IF NOT EXISTS egress (                -- what left the machine, written BEFORE it is sent (the assistant, stage 4; egress.py); never a secret
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  at TEXT NOT NULL,
  kind TEXT NOT NULL,                              -- lookup | source_call | handoff (stage 5)
  dest TEXT NOT NULL,                              -- "web search", "web search and pages", or a source's label and host
  what TEXT NOT NULL,                              -- at most 300 characters: the question, or a call's arguments as JSON
  confirmed_by TEXT NOT NULL,                      -- own_words | said | tap | own_source | page_tap
  session_id INTEGER,
  ref TEXT,                                        -- l:<lookup id> or the tool's name
  ok INTEGER                                       -- NULL until known, then 1 or 0
);
CREATE INDEX IF NOT EXISTS idx_egress_at ON egress(at);
CREATE TABLE IF NOT EXISTS handoffs (              -- a prompt for Claude Code on one of the owner's machines (the assistant, stage 5; handoff.py)
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  card_id INTEGER, task_id INTEGER, aloud_session INTEGER,   -- its prompt card, the task it is for, the voice session that drafted it
  created_at TEXT NOT NULL, updated_at TEXT NOT NULL,
  fields_json TEXT NOT NULL,                       -- the model's goal, steps, done_when, look_first, quote (checked)
  prompt TEXT NOT NULL, prompt_sha256 TEXT NOT NULL, prompt_edited INTEGER NOT NULL DEFAULT 0,
  read_json TEXT, copied_lines_json TEXT,          -- the read mark and the copied-line flag, Python's
  repo TEXT, folder_key TEXT, may_run_on_json TEXT,
  machine TEXT, where_ TEXT, may TEXT, budget_usd REAL, hours REAL,   -- budget_usd NULL: no dollar cap (the time limit stays)
  state TEXT NOT NULL DEFAULT 'draft',             -- handoff.STATES
  sent_at TEXT, sent_from TEXT, copied_at TEXT,
  claude_session_id TEXT, worktree TEXT, branch TEXT,
  last_event_at TEXT, checked_at TEXT, check_failures INTEGER NOT NULL DEFAULT 0,
  result_subtype TEXT, result_text TEXT,           -- result_text: the session's report, a stranger's words (at most 4,000 characters)
  cost_usd REAL, denials INTEGER, remote_main_moved INTEGER,
  run_id INTEGER, evidence_id INTEGER,
  error TEXT                                       -- a fixed reason key (handoff.ERRORS), never a machine's own words
);
CREATE INDEX IF NOT EXISTS idx_handoffs_state ON handoffs(state);
CREATE INDEX IF NOT EXISTS idx_handoffs_task ON handoffs(task_id);
CREATE TABLE IF NOT EXISTS handoff_tokens (        -- the confirmation a send takes once (stage 5): only the token's hash is kept
  token_hash TEXT PRIMARY KEY, handoff_id INTEGER NOT NULL, binding TEXT NOT NULL, by TEXT NOT NULL,
  made_at TEXT NOT NULL, used_at TEXT
);
CREATE TABLE IF NOT EXISTS passkeys (              -- the owner's passkeys, for the page to ask for and to show (hand-off approval; passkeys.py).
  id INTEGER PRIMARY KEY,                          -- NOT what a machine trusts: a machine checks the keys in its own file
  credential_id TEXT UNIQUE NOT NULL,              -- base64url, as the browser gives it
  public TEXT NOT NULL,                            -- the 65-byte P-256 point, base64url (the form a machine's file takes)
  label TEXT NOT NULL,
  added_at TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS handoff_requests (      -- one request to a machine (hand-off approval): its id is the <hid> the machine is given,
  id INTEGER PRIMARY KEY AUTOINCREMENT,            -- never reused (AUTOINCREMENT), so a card sent again is a new number
  handoff_id INTEGER NOT NULL,
  uuid TEXT NOT NULL,                              -- the session uuid drawn for this request
  made_at TEXT NOT NULL,
  outcome TEXT                                     -- how it ended, a fixed key; NULL while it waits
);
CREATE INDEX IF NOT EXISTS idx_handoff_requests_handoff ON handoff_requests(handoff_id);
CREATE TABLE IF NOT EXISTS stats_days (            -- one row a day: when the nightly snapshot was taken and the definitions it used (task stats 1a: stats_record.py)
  day TEXT PRIMARY KEY, taken_at TEXT NOT NULL, build TEXT, defs_version INTEGER NOT NULL,
  zone TEXT NOT NULL, config_fp TEXT NOT NULL, config_json TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS stats_day_counts (      -- a day's counts by scope (the whole list, a project, a source): numbers only, never task text (stats_record.py)
  day TEXT NOT NULL, scope_kind TEXT NOT NULL, scope TEXT NOT NULL, counts_json TEXT NOT NULL,
  PRIMARY KEY (day, scope_kind, scope)
);
CREATE TABLE IF NOT EXISTS stats_day_tasks (       -- what the app knew of each open task that day: score, class, reasons; no text (stats_record.py)
  day TEXT NOT NULL, task_id INTEGER NOT NULL, score INTEGER, priority TEXT, due_class TEXT, why TEXT,
  in_review INTEGER NOT NULL DEFAULT 0, reasons_json TEXT, top_place INTEGER, later INTEGER NOT NULL DEFAULT 0,
  PRIMARY KEY (day, task_id)
);
CREATE TABLE IF NOT EXISTS canvas_states (         -- a Canvas item's states as last read, flags only; never a grade or a score (canvas.py)
  task_id INTEGER PRIMARY KEY, state TEXT NOT NULL,
  excused INTEGER NOT NULL DEFAULT 0, graded INTEGER NOT NULL DEFAULT 0, submitted INTEGER NOT NULL DEFAULT 0,
  marked_complete INTEGER NOT NULL DEFAULT 0, late INTEGER NOT NULL DEFAULT 0, missing INTEGER NOT NULL DEFAULT 0,
  submitted_seen TEXT, graded_seen TEXT, zero_unsubmitted INTEGER, seen_at TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS task_time (             -- an answer to how long a task took, or a start mark: a record beside the task, written with a batch (stats_time.py)
  id INTEGER PRIMARY KEY AUTOINCREMENT, task_id INTEGER NOT NULL, kind TEXT NOT NULL,
  bucket TEXT, lo_min INTEGER, hi_min INTEGER, at TEXT NOT NULL, how TEXT, batch_id INTEGER NOT NULL, removed_batch_id INTEGER
);
CREATE UNIQUE INDEX IF NOT EXISTS idx_task_time_live ON task_time(task_id, kind) WHERE removed_batch_id IS NULL;
CREATE TABLE IF NOT EXISTS followups (             -- a question owed about a closed task (how long, why dropped); holds no task text (stats_followups.py)
  id INTEGER PRIMARY KEY AUTOINCREMENT, kind TEXT NOT NULL, task_id INTEGER NOT NULL,
  made_at TEXT NOT NULL, why TEXT NOT NULL, batch_id INTEGER, asks_json TEXT, toast_at TEXT, UNIQUE (kind, task_id)
);
CREATE TABLE IF NOT EXISTS task_answers (          -- an owner's answer to a follow-up question (why dropped), written with a batch (stats_followups.py)
  id INTEGER PRIMARY KEY AUTOINCREMENT, task_id INTEGER NOT NULL, kind TEXT NOT NULL,
  answer TEXT NOT NULL, detail_json TEXT, how TEXT NOT NULL, at TEXT NOT NULL, batch_id INTEGER NOT NULL, removed_batch_id INTEGER
);
CREATE UNIQUE INDEX IF NOT EXISTS idx_task_answers_live ON task_answers(task_id, kind) WHERE removed_batch_id IS NULL;
CREATE TABLE IF NOT EXISTS recordings (            -- a Plaud recording's start and length, kept when it is synced (sync_file.py)
  ref TEXT PRIMARY KEY, start_utc TEXT, duration_s INTEGER, seen_at TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS assistant_stats (       -- a stats ask a voice session answered (task stats 1v; stats_voice.py): ids, period ids, ISO days
  id INTEGER PRIMARY KEY, session_id INTEGER NOT NULL, seq INTEGER NOT NULL,
  by TEXT NOT NULL, ask_json TEXT NOT NULL, at TEXT NOT NULL    -- by: fast | model; never a number, never a person's name
);
CREATE INDEX IF NOT EXISTS assistant_stats_session ON assistant_stats (session_id, seq);
CREATE TABLE IF NOT EXISTS task_tags (             -- a task's tags, one row per key (task stats 1b; written only by batches' tag op)
  task_id INTEGER NOT NULL, list TEXT NOT NULL, key TEXT NOT NULL, by TEXT NOT NULL, batch_id INTEGER NOT NULL, at TEXT NOT NULL,
  PRIMARY KEY (task_id, list, key)                 -- list: type | skill | signal; by: model | owner
);
CREATE INDEX IF NOT EXISTS idx_task_tags_key ON task_tags(list, key);
CREATE TABLE IF NOT EXISTS tag_attempts (          -- failed tagging runs of a task alone (tagging.py); failures only, no task text
  task_id INTEGER PRIMARY KEY, attempts INTEGER NOT NULL, set_aside_at TEXT, last_error TEXT
);
CREATE TABLE IF NOT EXISTS tag_suggestions (       -- a list entry a run suggested; only the owner's accept adds one (tagging.py)
  id INTEGER PRIMARY KEY AUTOINCREMENT, list TEXT NOT NULL, key TEXT, name TEXT NOT NULL, refs_json TEXT NOT NULL,
  origins_json TEXT NOT NULL, count INTEGER NOT NULL, first_at TEXT NOT NULL, last_at TEXT NOT NULL,
  state TEXT NOT NULL, decided_at TEXT              -- list: task_types | skills | signals; state: waiting | offered | accepted | dismissed
);
CREATE TABLE IF NOT EXISTS tag_checks (            -- one sitting of Check tags: its summary, no task text (tagging.py)
  id INTEGER PRIMARY KEY AUTOINCREMENT, at TEXT NOT NULL, n INTEGER NOT NULL, versions_json TEXT NOT NULL,
  type_right INTEGER NOT NULL, skills_json TEXT NOT NULL, signals_json TEXT NOT NULL,
  type_asked INTEGER NOT NULL,                     -- the tasks whose kind was asked: the base of type_right
  batch_id INTEGER                                 -- the sitting's batch; a reader skips the row once that batch is undone
);
CREATE TABLE IF NOT EXISTS highlights (            -- one sentence about finished work; text only from the owner's approval (task stats 2; highlights.py)
  id INTEGER PRIMARY KEY AUTOINCREMENT, task_id INTEGER NOT NULL, state TEXT NOT NULL,   -- queued | draft | approved | withdrawn | discarded
  draft TEXT, flags_json TEXT, text TEXT, drafted_at TEXT, run_id INTEGER,
  public_at TEXT, resume_at TEXT, withdrawn_at TEXT, rev INTEGER NOT NULL DEFAULT 0
);
CREATE INDEX IF NOT EXISTS idx_highlights_task ON highlights(task_id);
CREATE TABLE IF NOT EXISTS stats_publishes (       -- what was public when (task stats 2; stats_publish.py); egress_id may name a pruned row
  id INTEGER PRIMARY KEY AUTOINCREMENT, at TEXT NOT NULL, how TEXT NOT NULL, sha TEXT NOT NULL, fp TEXT NOT NULL, format INTEGER NOT NULL,
  label TEXT, files_json TEXT NOT NULL, bundle_json TEXT NOT NULL, visibility_json TEXT NOT NULL, egress_id INTEGER
);
CREATE TABLE IF NOT EXISTS task_plans (            -- a task's planned day, one row per task that has one (the planned day, stage 1; written only by batches' plan op)
  task_id INTEGER PRIMARY KEY REFERENCES tasks(id), day TEXT NOT NULL, set_at TEXT NOT NULL, batch_id INTEGER
);
CREATE TABLE IF NOT EXISTS calendar_events (       -- Google Calendar events kept for the Calendar tab (stage 2; written only by gcal.store and gcal.prune)
  id TEXT PRIMARY KEY, summary TEXT, start_at TEXT NOT NULL, end_at TEXT NOT NULL, all_day INTEGER NOT NULL DEFAULT 0,
  self_status TEXT, link TEXT, seen_at TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_calendar_events_start ON calendar_events(start_at);
CREATE TABLE IF NOT EXISTS runs_open (             -- a Claude run in flight, written before its process starts (claude/marks.py); deleted with
  id INTEGER PRIMARY KEY AUTOINCREMENT,            -- its `runs` row, or made one failed row at the service's next start once its process is gone
  kind TEXT NOT NULL, started_at TEXT NOT NULL, budget_usd REAL, model TEXT, session TEXT,
  pid INTEGER NOT NULL, boot_id TEXT, proc_start TEXT
);
"""

TASK_FIELDS = [
    "id", "name", "project", "area", "status", "legacy_status", "top_rank", "longterm",
    "due", "due_is_datetime", "hard", "effort", "source", "source_key", "source_link", "account",
    "counterpart", "waiting_on", "waiting_since", "context", "why_now", "score", "priority",
    "manual_priority", "mentions", "last_mention_at", "created_at", "edited_at", "completed_at",
    "closed_by", "snoozed_until", "last_reviewed_at", "last_offered_at", "calendar_event", "notion_page_id", "canvas_id", "mirrored_at", "close_on_sent_since", "close_on_sent_to", "outcome",
]


def now_iso() -> str:
    return datetime.now(timezone.utc).replace(microsecond=0).isoformat()


def connect(path: str | Path, shared: bool = False) -> sqlite3.Connection:
    """`shared`: the connection will be used by several threads at once (the API's: every sync route
    runs on a thread pool). Python caches prepared statements per connection, and two threads that
    run the same SQL are handed the same statement, so one resets it under the other and a read
    comes back short. A shared connection keeps no cache; SQLite serialises each call. The threads
    still share ONE transaction: a commit in one request commits whatever another has written so far,
    so every writer on the API's connection takes `commit_lock` (api.create_app) for its whole unit of work."""
    Path(path).parent.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(str(path), check_same_thread=False, **({"cached_statements": 0} if shared else {}))
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA foreign_keys = ON")
    conn.execute("PRAGMA journal_mode = WAL")
    conn.execute("PRAGMA busy_timeout = 5000")   # the API and the scheduler each hold a connection
    return conn


def begin_write(conn: sqlite3.Connection) -> None:
    """Take SQLite's write lock before reading what a write depends on (spoken Review, design §4.4): `BEGIN
    IMMEDIATE`, so two writers on two connections (the API's, the connector's writer, the stdio skill server)
    take turns and the second reads what the first committed. A transaction already open is left alone (on the
    API's shared connection under `commit_lock` that means a writer before forgot to commit; it is not repaired
    here). Python's sqlite3 here uses legacy transaction control: the caller commits or rolls back."""
    if not conn.in_transaction:
        conn.execute("BEGIN IMMEDIATE")


# Columns added after a table first shipped. CREATE TABLE IF NOT EXISTS leaves an existing table
# alone, so init_db adds these to databases created before them.
MIGRATIONS = {"reminders": {"repeat": "TEXT", "sent_at": "TEXT"}, "tasks": {"last_offered_at": "TEXT", "mirrored_at": "TEXT", "close_on_sent_since": "TEXT", "close_on_sent_to": "TEXT", "outcome": "TEXT", "neighbours_seen_at": "TEXT"},
              "runs": {"model": "TEXT", "input_tokens": "INTEGER", "output_tokens": "INTEGER", "cache_read_tokens": "INTEGER", "cache_write_tokens": "INTEGER",
                       "turns": "INTEGER", "api_ms": "INTEGER", "session": "TEXT", "claude": "INTEGER"},   # claude: 1 when a Claude process really ran (usage reported or cost > 0)
              "batches": {"cause_json": "TEXT"}, "changes": {"note": "TEXT"},
              "chat_threads": {"origin": "TEXT", "task_id": "INTEGER", "card_id": "INTEGER"},      # card_id: the suggestion card (evidence id) a `suggestion` thread is about
              "chat_messages": {"drafts_json": "TEXT", "rejected_json": "TEXT", "error": "TEXT", "duration_ms": "INTEGER", "read_json": "TEXT",
                               "via": "TEXT",        # via: "aloud" for an exchange of Review aloud
                               "about": "TEXT"},     # the assistant, stage 2: what a turn of the session thread was about
              # Review aloud, stage 3 (listening): the newest turn's number, the presses counted by the decision and move routes,
              # and the one pending yes / no question (aloud/session.py); stage 2 shipped aloud_sessions without them
              "aloud_sessions": {"turn_seq": "INTEGER NOT NULL DEFAULT 0", "presses": "INTEGER NOT NULL DEFAULT 0", "question_json": "TEXT",
                    # stage 4 (sentences): the open Claude turn, so a tool the kept-open process calls can check at every write that the
                    # owner has not tapped past it; claude_asked is {"front", "at"} as JSON, the item Claude's last reply asked about and when
                    "claude_seq": "INTEGER", "claude_presses": "INTEGER", "claude_front": "TEXT", "claude_asked": "TEXT",
                    "claude_nonce": "TEXT",      # the newest kept-open process's nonce: only its MCP child passes assistant_guard (Ruling 28)
                    # the assistant, stage 2 (additions only: every one has a default or may be NULL, so a release before it writes its
                    # own columns beside them and runs on this schema). mode: review | assist, the current walk's kind; assist_ok: 1 when
                    # the start named a mode (0: a page before stage 2, Review only for the session's life)
                    "mode": "TEXT NOT NULL DEFAULT 'review'", "assist_ok": "INTEGER NOT NULL DEFAULT 0",
                    "walk_id": "INTEGER", "list_walk_id": "INTEGER", "list_prev_walk_id": "INTEGER", "pending_walk_id": "INTEGER",
                    "focus_heard": "TEXT", "focus_how": "TEXT", "misses": "INTEGER NOT NULL DEFAULT 0", "thread_id": "INTEGER",
                    "last_act_json": "TEXT", "card_said_json": "TEXT",     # card_said_json stays NULL until stage 3
                    "page_token_hash": "TEXT", "walks_open": "INTEGER NOT NULL DEFAULT 0",
                    "claude_focus": "TEXT",      # the open Claude turn's focus token (Assist mode); claude_front keeps the key
                    "claude_viewed": "INTEGER"},  # the Claude turn seq that called assistant_view
              "walks": {"own_json": "TEXT"},      # the assistant, stage 2: a session walk's record of its own doing (nullable)
              "assistant_read": {"runs_json": "TEXT",   # stage 5: the hashed 8-word runs of what a tool returned (the copied-line flag)
                                 # calendar edit and Talk, V3's security round: 1 when the result held a stranger's verbatim text
                                 # (evidence, a link's text, a sender or subject, a card's triage text), whatever its kind
                                 "strangers": "INTEGER"},
              # hand-off approval (additive, nullable): what a request carries and what came back; request_id the newest request
              "handoffs": {"path": "TEXT", "default_branch": "TEXT", "allow_json": "TEXT", "model": "TEXT", "request_id": "INTEGER",
                           "approve_json": "TEXT",      # the machine's answer to `request`: {challenge, expires_at, summary}
                           "approved_by": "TEXT"},      # the label of the key that approved
              "aloud_turns": {"claude_ms": "INTEGER", "first_ms": "INTEGER", "run_id": "INTEGER", "cost_usd": "REAL", "said": "TEXT",
                              "said_others": "INTEGER",
                              "presses": "INTEGER",      # presses: the session's presses when a Claude turn opened
                              # calendar edit and Talk (2026-11-28): the calendar's {from, to, day} a sentence handed to Claude
                              # in Assist mode was said from (assist.hand_off), read by that turn's tools (assist.screen_of);
                              # NULL for every other turn. On the turn's row, not the session's: a column of aloud_sessions
                              # would change the session row a start returns (the golden walk's step "aloud start")
                              "screen_json": "TEXT",
                              # calendar edit and Talk, V3's fix round (2026-11-29): the session's mode when assist.hand_off
                              # opened this Claude turn ('assist'; NULL for a turn Review mode handed to Claude, turns.hand_off),
                              # and the record of the turn's one call of assistant_edit (its act: tasks, keys, rev), read by
                              # its read-back and its one-call check; NULL for every other turn
                              "claude_mode": "TEXT", "named_json": "TEXT",
                              # V3's security round: 1 when the message this Claude turn handed the model carried a stranger's
                              # verbatim text (a Review item's sender or subject, its evidence, a finding card)
                              "fed_strangers": "INTEGER",
                              # the target fixed before reading (2026-12-11): the tasks `assistant_target` fixed for THIS Claude
                              # turn while nothing others wrote was in the talk ({"session", "seq", "tasks"}); written by that tool
                              # alone, read by assistant_edit's check for the same session and seq only; NULL for every other turn
                              "target_json": "TEXT",
                              # the app's own voice (2026-12-11): 1 when this turn's sentence is beyond doubt the owner's (typed,
                              # or heard clear of the app's last clip: session.clear_of_app), 0 when not; NULL for a Review-only
                              # session's turn and every older row (read as not clear)
                              "clear_of_app": "INTEGER"}}


def init_db(conn: sqlite3.Connection) -> None:
    conn.executescript(SCHEMA)
    for table, cols in MIGRATIONS.items():
        have = {r[1] for r in conn.execute(f"PRAGMA table_info({table})")}
        for col, decl in cols.items():
            if col not in have:
                conn.execute(f"ALTER TABLE {table} ADD COLUMN {col} {decl}")
    conn.commit()
    migrate(conn)


class Migration(NamedTuple):
    version: int
    name: str
    fn: Callable[[sqlite3.Connection], None]
    needs_backup: Callable[[sqlite3.Connection], bool] | None = None   # True when fn will change data (not just add a column)


def _migration_1(conn: sqlite3.Connection) -> None:
    from . import relations                    # relations imports db
    relations.migration_1(conn)


def _migration_1_needs_backup(conn: sqlite3.Connection) -> bool:
    from . import relations
    return relations.migration_1_needs_backup(conn)


def _migration_2(conn: sqlite3.Connection) -> None:
    """Rows from before `claude` existed: paid ones were Claude runs, the rest are not known to be. The day is when usage totals became complete."""
    conn.execute("UPDATE runs SET claude = CASE WHEN cost_usd > 0 THEN 1 ELSE 0 END WHERE claude IS NULL")
    if "state.usage.complete_since" not in get_settings(conn):
        set_setting(conn, "state.usage.complete_since", datetime.now().astimezone().date().isoformat())   # a migration has no config: the machine's zone


def _migration_2_needs_backup(conn: sqlite3.Connection) -> bool:
    return conn.execute("SELECT 1 FROM runs WHERE cost_usd > 0 AND claude IS NULL LIMIT 1").fetchone() is not None


def _has_table(conn: sqlite3.Connection, name: str) -> bool:
    return conn.execute("SELECT 1 FROM sqlite_master WHERE type = 'table' AND name = ?", (name,)).fetchone() is not None


def _columns(conn: sqlite3.Connection, table: str) -> list[str]:
    return [r[1] for r in conn.execute(f'PRAGMA table_info("{table}")')]


WALK_ONLY = ("kind", "session_id", "parent_id", "view_json", "stepping", "cursor_rev")   # walks' columns review_passes never had
WALK_ITEM_ONLY = ("walk_id", "read_at")                                                   # walk_items' (pass_id becomes walk_id)


def _migration_3(conn: sqlite3.Connection) -> None:
    """Review's passes become walks of kind 'review' (the assistant, stage 1): every review_passes row and every review_pass_items
    row copied, by column name, with its id, revision, cursor and drivers' record kept, into walks / walk_items (which SCHEMA has
    just made, empty); the id sequence continues the old numbering; then the old index and tables go. Runs inside migrate's
    transaction, so any failure leaves the old tables and user_version 2 as they were."""
    if not _has_table(conn, "review_passes"):
        return                                                    # a fresh database: nothing to carry
    if conn.execute("SELECT 1 FROM walks LIMIT 1").fetchone() is not None:
        raise RuntimeError("walks already holds rows; migration 3 copies into empty tables only")
    if conn.execute("SELECT 1 FROM walk_items LIMIT 1").fetchone() is not None:
        raise RuntimeError("walk_items already holds rows; migration 3 copies into empty tables only")
    old_p = _columns(conn, "review_passes")
    if "id" not in old_p:
        raise RuntimeError("review_passes has no id column; migration 3 cannot keep the passes' ids")
    have_w = set(_columns(conn, "walks"))
    cols = [c for c in old_p if c in have_w and c not in WALK_ONLY]          # by name, only those in both; the rest take their defaults
    names = ", ".join(f'"{c}"' for c in cols)
    conn.execute(f"INSERT INTO walks (kind, session_id, parent_id, view_json, stepping, cursor_rev, {names}) "
                 f"SELECT 'review', NULL, NULL, NULL, 0, 0, {names} FROM review_passes ORDER BY id")
    if _has_table(conn, "review_pass_items"):
        old_i = _columns(conn, "review_pass_items")
        if "pass_id" not in old_i:
            raise RuntimeError("review_pass_items has no pass_id column; migration 3 cannot place its items")
        have_i = set(_columns(conn, "walk_items"))
        icols = [c for c in old_i if c in have_i and c not in WALK_ITEM_ONLY]
        inames = ", ".join(f'"{c}"' for c in icols)
        conn.execute(f"INSERT INTO walk_items (walk_id, {inames}) SELECT pass_id, {inames} FROM review_pass_items ORDER BY pass_id, rowid")
    seq = conn.execute("SELECT seq FROM sqlite_sequence WHERE name = 'review_passes'").fetchone()
    top = max(int(seq[0] or 0) if seq else 0, int(conn.execute("SELECT IFNULL(MAX(id), 0) FROM walks").fetchone()[0]))
    if top > 0:                                                   # set it, not trusting the raise the explicit ids made
        if conn.execute("UPDATE sqlite_sequence SET seq = ? WHERE name = 'walks'", (top,)).rowcount == 0:
            conn.execute("INSERT INTO sqlite_sequence (name, seq) VALUES ('walks', ?)", (top,))
    else:                                                         # nothing was numbered: walks starts as on a fresh database
        conn.execute("DELETE FROM sqlite_sequence WHERE name = 'walks'")   # (an INSERT … SELECT of no rows leaves a 0 there)
    conn.execute("DROP INDEX IF EXISTS idx_review_pass_live")
    conn.execute("DROP TABLE IF EXISTS review_pass_items")       # the items first: foreign_keys is on and they reference the passes
    conn.execute("DROP TABLE review_passes")


def _migration_3_needs_backup(conn: sqlite3.Connection) -> bool:
    """A backup only when there is a pass to carry."""
    return _has_table(conn, "review_passes") and conn.execute("SELECT 1 FROM review_passes LIMIT 1").fetchone() is not None


VERSIONED: list[Migration] = [   # data migrations, run once each in version order, tracked by PRAGMA user_version
    Migration(1, "import task links become same_as links or merge suggestions", _migration_1, _migration_1_needs_backup),
    Migration(2, "runs know which rows were Claude runs", _migration_2, _migration_2_needs_backup),
    Migration(3, "Review's passes become walks", _migration_3, _migration_3_needs_backup),
]


def schema_version(conn: sqlite3.Connection) -> int:
    return conn.execute("PRAGMA user_version").fetchone()[0]


def backup_copy(conn: sqlite3.Connection, tag: str) -> Path | None:
    """A consistent copy of the open database through the backup API (a file copy of a WAL database is stale). None for an in-memory one."""
    file = next((r[2] for r in conn.execute("PRAGMA database_list") if r[1] == "main"), "")
    if not file:
        return None
    src = Path(file)
    dest = src.parent / "backups" / f"{src.stem}-{datetime.now(timezone.utc).strftime('%Y%m%dT%H%M%SZ')}-{tag}.db"
    dest.parent.mkdir(parents=True, exist_ok=True)
    out = sqlite3.connect(str(dest))
    try:
        conn.backup(out)
    finally:
        out.close()
    return dest


def migrate(conn: sqlite3.Connection, migrations: list[Migration] | None = None) -> list[str]:
    """Run every migration newer than the database's user_version, each in its own transaction; a failure rolls back and raises, so the app never starts half-migrated."""
    ran: list[str] = []
    for m in sorted(VERSIONED if migrations is None else migrations, key=lambda m: m.version):
        if m.version <= schema_version(conn):
            continue
        if conn.in_transaction:
            conn.commit()
        if m.needs_backup and m.needs_backup(conn):
            backup_copy(conn, f"before-v{m.version}")
        conn.execute("BEGIN IMMEDIATE")
        try:
            if m.version <= schema_version(conn):   # another process ran it meanwhile
                conn.rollback()
                continue
            m.fn(conn)
            conn.execute(f"PRAGMA user_version = {int(m.version)}")
            conn.commit()
        except BaseException:
            conn.rollback()
            raise
        ran.append(m.name)
    return ran


def rows(conn: sqlite3.Connection, sql: str, params: tuple = ()) -> list[dict]:
    return [dict(r) for r in conn.execute(sql, params).fetchall()]


def one(conn: sqlite3.Connection, sql: str, params: tuple = ()) -> dict | None:
    r = conn.execute(sql, params).fetchone()
    return dict(r) if r else None


def get_task(conn: sqlite3.Connection, task_id: int) -> dict | None:
    return one(conn, "SELECT * FROM tasks WHERE id = ?", (task_id,))


def upsert_task(conn: sqlite3.Connection, task: dict) -> int:
    """Insert or replace by id (when given) or by source_key. Returns the id."""
    t = {k: task.get(k) for k in TASK_FIELDS}
    t["edited_at"] = t.get("edited_at") or now_iso()
    t["created_at"] = t.get("created_at") or t["edited_at"]
    existing = None
    if t.get("id"):
        existing = get_task(conn, t["id"])
    elif t.get("source_key"):
        existing = one(conn, "SELECT * FROM tasks WHERE source_key = ?", (t["source_key"],))
    if existing:
        t["id"] = existing["id"]
        sets = ", ".join(f"{k} = ?" for k in TASK_FIELDS if k != "id")
        conn.execute(f"UPDATE tasks SET {sets} WHERE id = ?", tuple(t[k] for k in TASK_FIELDS if k != "id") + (t["id"],))
    else:
        cols = [k for k in TASK_FIELDS if t.get(k) is not None]
        conn.execute(f"INSERT INTO tasks ({', '.join(cols)}) VALUES ({', '.join('?' for _ in cols)})", tuple(t[k] for k in cols))
        t["id"] = conn.execute("SELECT last_insert_rowid()").fetchone()[0]
    return int(t["id"])


def add_link(conn: sqlite3.Connection, task_id: int, kind: str, ref: str, label: str | None = None, account: str | None = None) -> None:
    conn.execute(
        "INSERT OR IGNORE INTO links (task_id, kind, ref, label, account, created_at) VALUES (?, ?, ?, ?, ?, ?)",
        (task_id, kind, ref, label, account, now_iso()),
    )


def add_mention(conn: sqlite3.Connection, task_id: int, source_kind: str, source_ref: str | None, at: str | None = None) -> None:
    at = at or now_iso()
    conn.execute("INSERT INTO mentions (task_id, source_kind, source_ref, at) VALUES (?, ?, ?, ?)", (task_id, source_kind, source_ref, at))
    conn.execute("UPDATE tasks SET mentions = mentions + 1, last_mention_at = MAX(COALESCE(last_mention_at, ''), ?) WHERE id = ?", (at, task_id))


def log_run(conn: sqlite3.Connection, kind: str, duration_ms: int, *, ok: bool, summary: str | None = None,
            error: str | None = None, cost_usd: float = 0.0, started_at: str | None = None, usage: Any = None,
            session: str | None = None, claude: bool | None = None) -> int:
    """One row in `runs`: Claude runs with their cost and what Claude reported (`usage`, a runner.Usage read
    by attribute so db imports nothing from the runner), and the automations (cost 0) so the Log tab shows
    what ran. `claude` says a Claude process really ran; left None it is true when usage came or cost > 0.
    A usage with `known` False (the run ended without reporting any) stores its model and NULL counts, never 0.
    A usage that carries the run's mark (`claude/marks.py`) has it deleted here, in the same transaction as the row.
    The caller commits."""
    if claude is None:
        claude = usage is not None or cost_usd > 0
    u = [getattr(usage, a, None) for a in ("model", "input_tokens", "output_tokens", "cache_read_tokens", "cache_write_tokens", "turns", "api_ms")] if usage is not None else [None] * 7
    if usage is not None and not getattr(usage, "known", True):
        u = [u[0]] + [None] * 6
    cur = conn.execute("INSERT INTO runs (kind, started_at, duration_ms, cost_usd, ok, summary, error, model, input_tokens, output_tokens, cache_read_tokens, cache_write_tokens, turns, api_ms, session, claude)"
                       " VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
                       (kind, started_at or now_iso(), duration_ms, cost_usd, 1 if ok else 0, summary, error, *u, session, 1 if claude else 0))
    if getattr(usage, "mark", None) is not None:
        from .claude import marks
        marks.close(conn, usage.mark)
    return int(cur.lastrowid)


def get_settings(conn: sqlite3.Connection) -> dict[str, Any]:
    return {r["key"]: json.loads(r["value_json"]) for r in conn.execute("SELECT key, value_json FROM settings")}


def set_setting(conn: sqlite3.Connection, key: str, value: Any) -> None:
    conn.execute("INSERT INTO settings (key, value_json) VALUES (?, ?) ON CONFLICT(key) DO UPDATE SET value_json = excluded.value_json", (key, json.dumps(value)))


def seed_accounts(conn: sqlite3.Connection, seed: list[dict]) -> int:
    """Insert the user's file's accounts once per database (`state.accounts_seeded`), so a table
    emptied on purpose stays empty. A table that already has rows is marked and left alone; an
    empty seed list does not use the seeding up. Returns the rows inserted."""
    if get_settings(conn).get("state.accounts_seeded"):
        return 0
    mark = lambda: set_setting(conn, "state.accounts_seeded", datetime.now(timezone.utc).isoformat(timespec="seconds"))
    if conn.execute("SELECT COUNT(*) FROM accounts").fetchone()[0]:
        mark(); conn.commit()
        return 0
    n = 0
    for a in seed or []:
        n += conn.execute("INSERT OR IGNORE INTO accounts (address, display, enabled, roles_json) VALUES (?, ?, 1, ?)",
                          (a["address"], a.get("display"), json.dumps(a.get("roles", [])))).rowcount
    if n:
        mark()
    conn.commit()
    return n
