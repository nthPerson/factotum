"""HTTP API + static UI (SPEC.md §9). Phase 1 surface:

  GET  /api/tasks?status=open|all        tasks with computed score/priority/tier/fade/last-call
  GET  /api/tasks/{id}?before=&limit=    one task, any status: links, reminders, its task links, where it came from, a page of History (stamps neighbours_seen_at)
  POST /api/commands  {text}             parse the grammar → changes (nothing applied)
  POST /api/add {text|fields, key, verb?}  make a task now (one ui batch; the same key twice is one task)
  GET  /api/search?q=&limit=12           any task, open or closed, by number or words
  GET  /api/add/preview?text=&verb=   how an add line will be filed, the tasks it names checked (writes nothing)
  POST /api/batches/apply {source, changes}   the one write path
  POST /api/batches/{id}/undo
  GET  /api/review                      the whole review queue in Review's order, read only (exclude= accepted, ignored), each card's pending evidence, planner suggestions
  GET  /api/review/pass · /api/review/pass/now · POST /api/review/pass {fresh, device} · POST /api/review/pass/{id}/move {to, key?, from?, device}   Review as a pass: one order, one cursor
  GET  /api/aloud · POST /api/aloud/start {device} · /stop {session_id, why} · /speak {session_id, key|say} · /said {session_id, key}   Review aloud: the one live session, an item as clips
  GET  /api/aloud/audio/{clip_id} · GET /api/aloud/voices · POST /api/aloud/sample {voice?}   a clip (WAV, or MP3 by speech.clip_format), the reading voices, the sample sentence
  POST /api/aloud/say {session_id, seq, front, pcm|text|answer+question}   one turn of listening: heard, typed or tapped; the reply as clips, the question, the state; a sentence handed to Claude (`claude: {seq}`)
  GET  /api/aloud/reply?session_id=&seq=&after=   a handed-off sentence's reply as it is made (long-poll, at most 10 s a request; reads only)
  GET  /vendor/vad/0.0.31/{name}             the in-browser voice detector's five files (aloud.detector), cached for a year
  POST /api/review/suggestions/{id}/create   the task a suggestion card describes, as one undoable review batch (evidence judged applied)
  GET  /api/settings · PUT /api/settings  Settings-tab overrides (whitelisted keys), accounts
  GET  /api/push · POST /api/push/subscribe|unsubscribe|test   this device's notifications: the public key, the devices, a test (stage 2)
  GET  /api/stats
  GET  /api/calendar?from=&to=&detail=days|counts   the Calendar tab's span laid out by day (calendar_view), read only, at most 400 days
  GET  /api/log                          recent batches with their changes, and the Claude runs with cost
  GET  /api/chat/threads · GET /api/chat/threads/{id}      chat history (phase 5, SPEC.md §8.3)
  POST /api/chat/turn {thread_id|null, text, attached, canned, origin?, task_id?, fresh?}   one turn, streamed as server-sent events; 409 while that thread answers
  GET  /api/chat/place?origin=&task_id=                     the conversation a Review card, an opened task or the Today box continues
  POST /api/chat/create {message_id, index}                 create the task a proposal describes
  POST /api/chat/drafts/open {draft}                        show a draft the run saved in Mailbird's window
  GET  /api/proposals · POST /api/proposals/{id}/apply|dismiss   batches a skill staged (SPEC.md §15); Apply makes a batch
  POST /mcp                                  `factotum mcp` over HTTP for a remote skill (bearer FACTOTUM_MCP_TOKEN or an OAuth access token)
  GET  /.well-known/oauth-protected-resource · /.well-known/oauth-authorization-server   the connector's discovery documents (SPEC.md §15)
  POST /oauth/register · GET|POST /oauth/authorize · POST /oauth/token   registration, the consent page (behind Access), tokens
  GET  /api/connectors · POST /api/connectors/arm · POST /api/connectors/{client_id}/revoke   Settings → Connections
"""
from __future__ import annotations

import base64
import binascii
import collections
import contextlib
import hashlib
import hmac
import os
import json
import re
import queue
import secrets
import sys
import threading
import time
from datetime import date
from pathlib import Path
from typing import Any

from fastapi import Body, FastAPI, HTTPException, Query, Request
from fastapi.exception_handlers import request_validation_exception_handler
from fastapi.exceptions import RequestValidationError
from fastapi.responses import FileResponse, HTMLResponse, JSONResponse, RedirectResponse, Response, StreamingResponse
from html import escape
from urllib.parse import urlparse
from fastapi.staticfiles import StaticFiles
from starlette.concurrency import run_in_threadpool
from pydantic import BaseModel, ConfigDict, Field

from .claude import runner as claude_runner
from . import followups, handoff, handoff_machines, highlights, tagging, tags, task_records
from . import stats as stats_engine, stats_words   # task stats 1s; `stats` would be hidden by the route function of that name below
from . import egress, stats_publish                # task stats 2, Task 4: what leaves the machine (the public bundle)
from . import app_push, batches, by_hand, cards, commands, config as C, dates, definitions, filing, lifecycle, oauth, outside, plans, relations, reminders, review_cards, review_decide, review_pass, review_queue, ripple, search, session_walks, speech, spoken, summary, tray, views, walk
from .aloud import assist as aloud_assist, assistant as aloud_assistant, clips as aloud_clips, convo as aloud_convo, core as aloud_core, detector as aloud_detector, focus as aloud_focus, guide as aloud_guide, keep as aloud_keep, session as aloud_session, tune as aloud_tune, turns as aloud_turns
from . import kinds  # noqa: F401  (registers every walk kind: review, list, one)
from .db import begin_write, connect, get_settings, get_task, init_db, log_run, now_iso, rows, seed_accounts, set_setting

WEB = Path(__file__).resolve().parent / "web"
PAGE_TABS = ("today", "calendar", "review", "chat", "search", "timeline", "projects", "stats", "log", "settings")
# Page addresses that are not tabs: /new opens Today with New task (the app's long-press shortcut, stage 8).
SHORTCUT_PATHS = ("new", "help")        # /help (and /help/voice, its own route) opens the voice guide over Today (stage 5, Task 7)
STAMPED = ("index.html", "app.js", "app.css", "manifest.webmanifest")
VOICES_UNLISTED = "The reading voices could not be listed from the model's voices file."
CLIP_WAIT_S = 30.0                       # GET /api/aloud/audio/{id} waits this long for a clip being made

# POST /api/aloud/say (Review aloud, stage 3): what a turn's body may be, and what the route answers when it cannot take it.
# None of these sentences repeats what was sent: the owner's audio is never echoed, stored or logged.
SAY_PATH = "/api/aloud/say"
SAY_ONE = "Send one of pcm, text or answer."
SAY_LONG = "A clip is at most 30 seconds."
SAY_NOT_AUDIO = "The clip is not 16-bit audio."
SAY_QUESTION = "An answer names the question it answers."
SAY_TYPED_LONG = "A typed line is at most 300 characters."
SAY_TURN = "A turn names its session_id, its seq (1 to 2147483648) and the front it began on (at most 200 characters)."
SAY_FAILED = "Review aloud could not take that; nothing was staged."
SAY_FAILED_CHANGED = "Review aloud could not finish that; something may have been staged or moved, so look at Review before going on."
SAY_TEXT_CAP = 300                       # characters of a typed line (aloud.turns.HEARD_CAP)
SAY_SEQ_MAX = 2 ** 31
SAY_FRONT_CAP = 200
SAY_AFTER_MAX = 600_000                  # `after_ms`: milliseconds from the end of the app's last clip to the start of the speech
SAY_TAIL_CAP = 200                       # `tail`: the text of that clip, cut here (aloud.turns.TAIL_CAP)
SAY_PCM_B64 = 4 * -(-speech.MAX_PCM // 3)    # base64 characters of the longest clip (30 s of PCM16 at 16 kHz): 1,280,000
SAY_BODY_CAP = SAY_PCM_B64 + 16_384          # the whole body: the clip and a few small fields; anything longer is refused unread

# GET /api/aloud/reply (Review aloud, stage 4): the long-poll a handed-off sentence's reply is read from.
REPLY_WAIT_S = 10                        # one poll waits at most this long for a sentence, a status or the end (Reply.wait)
REPLY_AFTER_MAX = 64                     # `after`: the sentences the page has had (a turn says a handful)
REPLY_QUERY = "A poll names its session_id, its seq (1 to 2147483648) and after (0 to 64)."
_DIGITS = re.compile(r"[0-9]{1,19}")

# The assistant, stage 2 (design §5.3, §5.4, §5.16). Every POST / PUT / DELETE route under /api is in exactly one of the two
# tables below (tests/test_press_routes.py walks app.routes). A PRESS route is one a hand uses: with a live voice session its
# `presses` goes up by one and its standing question (with the confirm token) and Claude's last question go
# (`aloud.session.pressed`), so a turn opened before the tap writes nothing (`pressed`). A route whose own write is inside a
# helper that commits itself (by_hand.add, a chat create, batches.apply / undo, a Mailbird call) counts its press FIRST, in a
# short write of its own under commit_lock (`_press_first`, Planner's call 17); the others inside their own write. With no
# live session nothing of a voice session is written (one indexed read).
PRESS_ROUTES: tuple[tuple[str, str], ...] = (
    ("POST", "/api/tray/ops"),                                   # new in stage 2 (only when the write changed the tray)
    ("POST", "/api/tray/apply"),                                 # counted before
    ("POST", "/api/review/decide"),                              # counted before (when it staged or took back something)
    ("POST", "/api/review/pass/{pass_id}/move"),                 # counted before (when it moved)
    ("POST", "/api/review/pass/{pass_id}/group"),                # counted before
    ("POST", "/api/add"),                                        # new
    ("POST", "/api/batches/apply"),                              # new
    ("POST", "/api/batches/{batch_id}/undo"),                    # new
    ("POST", "/api/chat/create"),                                # new
    ("POST", "/api/review/suggestions/{evidence_id}/create"),    # new
    ("POST", "/api/review/suggestions/{evidence_id}/open"),      # new
    ("POST", "/api/proposals/{pid}/apply"),                      # new
    ("POST", "/api/proposals/{pid}/dismiss"),                    # new
    ("POST", "/api/assistant/focus"),                            # new: it moves the focus (a token can come back: focus.py)
    ("POST", "/api/assistant/review"),                           # new: it switches the session's mode (item 5a)
    ("POST", "/api/assistant/walk/{walk_id}/move"),              # stage 3: it moves a session's list (it moves the focus)
    ("POST", "/api/assistant/walk/{walk_id}/decide"),            # stage 3: it decides on a task of a session's walk
    ("POST", "/api/cards/{card_id}/accept"),                     # stage 3: a card accepted by a tap (counted first: accept commits)
    ("POST", "/api/cards/{card_id}/discard"),                    # stage 3: a card discarded by a tap (counted in its own write)
    ("POST", "/api/cards/{card_id}/undo"),                       # stage 3: a card's decision taken back by a tap (counted first)
    ("POST", "/api/lookups/{lookup_id}/confirm"),                # stage 4: his yes to a question he edited on the card (inside its write)
    ("POST", "/api/cards/{card_id}/note"),                       # stage 4: a finding added to a task as a note by a tap (counted first)
    ("PUT", "/api/handoffs/{hid}"),                              # stage 5: his edit of a prompt card (counted inside its write)
    ("POST", "/api/handoffs/{hid}/confirm"),                     # stage 5: his sheet's confirmation (counted inside its write)
    ("POST", "/api/handoffs/{hid}/send"),                        # stage 5: his tap on Send (counted in the take, before the machine)
    ("POST", "/api/handoffs/{hid}/approve"),                     # hand-off approval: his approval (counted first, before the machine)
    ("POST", "/api/handoffs/{hid}/refuse"),                      # hand-off approval: his refusal (counted first, before the machine)
)
NOT_PRESS: dict[tuple[str, str], str] = {
    ("POST", "/api/commands"): "It parses a typed line into changes and writes nothing; what it parsed is staged by /api/tray/ops, which counts.",
    ("POST", "/api/summary/refresh"): "It asks the scheduler for a sweep of the inputs; it stages, decides and moves nothing a turn acts on.",
    ("POST", "/api/review/finish"): "It stamps the day reviewed and stages or moves no item (Planner's call 25).",
    ("POST", "/api/tray/carry"): "A browser's old local tray handed over once at load, by the page itself, not by a hand.",
    ("POST", "/api/review/pass"): "A begin or a resume of Review's pass, which every Review page and the voice make; it moves no item (Planner's call 25).",
    ("POST", "/api/aloud/start"): "The voice's own start: a new session, and a takeover ends the old one, whose turns end with it.",
    ("POST", "/api/aloud/stop"): "The voice's own stop: the session and its turns end with it.",
    ("POST", "/api/aloud/speak"): "The voice asking for clips of what it is about to say; it decides and moves nothing.",
    ("POST", "/api/aloud/said"): "The voice's own report that an item was read out; counting it would drop the turn the reading led to.",
    ("POST", "/api/aloud/say"): "A turn of the voice itself; a newer turn drops an older one by its own seq.",
    ("POST", "/api/aloud/sample"): "Settings' Play: the sample sentence in a voice, with no session.",
    ("POST", "/api/assistant/heard"): "The listening page's report that a line was heard; it is what lets a spoken change act, never a change itself.",
    ("POST", "/api/cards/{card_id}/heard"): "The listening page's report that a card's sentence was heard; it is what lets a spoken accept or discard act, never a decision itself.",
    ("POST", "/api/push/subscribe"): "A device's notifications switched on in Settings; nothing about a task.",
    ("POST", "/api/push/unsubscribe"): "A device's notifications switched off in Settings; nothing about a task.",
    ("POST", "/api/push/test"): "A test notification from Settings; nothing about a task.",
    ("PUT", "/api/settings"): "Settings; nothing about a task or an item in front.",
    ("DELETE", "/api/chat/threads/{thread_id}"): "Chat history removed; nothing a turn applied or staged is touched.",
    ("POST", "/api/chat/turn"): "A chat turn stages nothing; what it proposes is staged by a counted route.",
    ("POST", "/api/chat/drafts/open"): "A mail draft shown in Mailbird's window; nothing in Factotum is staged or moved.",
    ("POST", "/api/connectors/arm"): "Settings → Connections; nothing about a task.",
    ("POST", "/api/connectors/{client_id:path}/revoke"): "Settings → Connections; nothing about a task.",
    ("POST", "/api/lookups/{lookup_id}/edit"): "It hands the holding page the token an edited question is sent with; it sends and changes nothing.",
    ("POST", "/api/lookups/{lookup_id}/cancel"): "It stops a reader he asked for; no task, no item.",
    ("POST", "/api/handoffs/{hid}/copy"): "It records that the prompt was copied; nothing leaves and no task changes.",
    ("POST", "/api/handoffs/{hid}/stop"): "It stops a session he sent; no task or item changes.",
    ("POST", "/api/handoff/machines/{name}/check"): "It reads a machine's readiness; nothing is sent there but the check's fixed words.",
    ("POST", "/api/handoff/machines/{name}/enabled"): "Settings: a machine switched on or off for hand-offs; no task or item changes.",
    ("POST", "/api/handoff/machines/{name}/folders/check"): "Settings: a machine reads a path for a folder; it writes and starts nothing.",
    ("POST", "/api/handoff/machines/{name}/folders"): "Settings: a hand-off folder added; no task or item changes.",
    ("PUT", "/api/handoff/machines/{name}/folders/{key}"): "Settings: a hand-off folder's defaults changed; no task or item changes.",
    ("DELETE", "/api/handoff/machines/{name}/folders/{key}"): "Settings: a hand-off folder removed; no task or item changes.",
    ("POST", "/api/passkeys"): "Settings: a passkey stored for the page to ask for; no task or item changes.",
    ("DELETE", "/api/passkeys/{pid}"): "Settings: a stored passkey removed; no task or item changes.",
    ("POST", "/api/tasks/{task_id}/time"): "A time answer is a record beside the task: no task field, staged row or item in front changes.",
    ("POST", "/api/tasks/{task_id}/start"): "A start mark is a record beside the task: no task field, staged row or item in front changes.",
    ("POST", "/api/stats/time/ask"): "The page asking which finished task to offer the time question for; it notes the offer and changes no task or item.",
    ("POST", "/api/stats/canvas/states"): "It asks the scheduler to read what Canvas says of each item; it changes no task or item.",
    ("POST", "/api/stats/tags/backfill"): "It asks the scheduler to tag tasks; it changes no task or item now.",
    ("POST", "/api/stats/tags/seed"): "It asks the scheduler to tag tasks; it changes no task or item now.",
    ("POST", "/api/stats/tags/retag"): "It asks the scheduler to tag tasks; it changes no task or item now.",
    ("POST", "/api/stats/tags/stop"): "It stops the tagging he asked the scheduler for; it changes no task or item now.",
    ("POST", "/api/stats/tags/suggestions/{sid}/accept"): "Settings: a suggested entry added to your list and its tasks tagged; no staged row or item in front changes.",
    ("POST", "/api/stats/tags/suggestions/{sid}/dismiss"): "Settings: a suggested entry dismissed; no task or item changes.",
    ("POST", "/api/stats/tags/aside/{task_id}/clear"): "Settings: a set aside task offered to tagging again; no task or item changes.",
    ("POST", "/api/stats/tags/check"): "Settings: the answers of Check tags, applied as one change you can undo; no staged row or item in front changes.",
    ("POST", "/api/stats/highlights/draft"): "It asks the scheduler to draft a highlight; it changes no task or item now.",
    ("POST", "/api/stats/highlights/reached"): "It asks the scheduler to draft a highlight; it changes no task or item now.",
    ("POST", "/api/stats/highlights/{hid}/approve"): "Stats: a highlight approved in the owner's own words; no task or item changes.",
    ("POST", "/api/stats/highlights/{hid}/discard"): "Stats: a highlight discarded or withdrawn; no task or item changes.",
    ("POST", "/api/stats/highlights/{hid}/withdraw"): "Stats: a highlight discarded or withdrawn; no task or item changes.",
    ("POST", "/api/stats/public/confirm"): "Stats: a confirmation for a Publish is made; no task or item changes.",
    ("POST", "/api/stats/public/publish"): "Stats: the public bundle written into the owner's folder; no task or item changes.",
    ("POST", "/api/stats/public/download"): "Stats: the public bundle handed to this browser; no task or item changes.",
    ("POST", "/api/stats/public/later"): "Stats: the stale reminder put off; no task or item changes.",
}
LOOKUP_WAIT_S = 10                       # GET /api/lookups/{id}: one poll waits at most this long for the lookup's state to move
LOOKUP_POLL_S = 0.25
ASSIST_OFF = "The assistant is off: switch it on in Settings."
START_MODE = "mode is review or assist."
START_TASK = "task_id goes with mode assist."
START_TAB = "tab is one of Factotum's tabs."
REVIEW_ONLY = "This session reads Review only."
NOT_HOLDER = "This page does not hold the session."
NO_LIVE = "No voice session is live."
SPEAK_REVIEW = "Say focus and say page belong to Assist mode."
FOCUS_BY = "by is row, open or list; list names its n."
HEARD_BODY = "A heard report names its token and at most 50 keys."
SAID_TOKENS_KEPT = 64                    # what the server said under each token, kept for the live session only: its newest 64
                                         # tokens (each with at most walk.MAX_ITEMS keys); cleared at a start and at that session's stop


_ID_RE = re.compile(r"-?[0-9]+")


def exclude_ids(raw: str | None) -> set[int]:
    """`exclude=` of the two Review routes: comma-separated task ids, each ASCII digits with at most one
    leading minus; anything else (`²`, `--5`, `+4`, another script's digits) is ignored, never a 500."""
    return {int(s) for s in (x.strip() for x in (raw or "").split(",")) if _ID_RE.fullmatch(s)}


def _mtime(name: str) -> str:
    try:
        return str((WEB / name).stat().st_mtime_ns)
    except OSError:                  # missing mid-deploy: skipped, never a 500 on every /api call
        return "-"


def build_stamp() -> str:
    """Twelve hex digits over the modification times of the files the page is made of; read per call
    (the web files are served from disk, so a JS-only deploy changes it without a restart). A missing
    file counts as missing, so the stamp changes again when it appears."""
    return hashlib.sha1("|".join(_mtime(f) for f in STAMPED).encode()).hexdigest()[:12]


def _index_html() -> str:
    # The page stamps its assets with their mtime and everything says no-cache: Cloudflare caches
    # .js/.css by default and browsers guess freshness when the origin is silent, which left the
    # phone on an old app.js after a deploy.
    html = (WEB / "index.html").read_text(encoding="utf-8")
    for asset in ("app.js", "app.css"):
        html = html.replace(f"/static/{asset}", f"/static/{asset}?v={int((WEB / asset).stat().st_mtime)}")
    return html.replace('<meta name="factotum-build" content="">', f'<meta name="factotum-build" content="{build_stamp()}">')


class ApplyBody(BaseModel):
    source: str = "ui"
    changes: list[dict[str, Any]]


class TimeBody(BaseModel):              # the page sends only the answer: its bounds are the server's (definitions.time_bounds)
    bucket: str
    how: str


class AskBody(BaseModel):               # the toast asks which task of its Apply to offer the time question for
    batch_id: int = Field(strict=True)


class CanvasReadBody(BaseModel):        # task stats 1s: "Read what Canvas still knows", over this many days back
    days_back: int = Field(strict=True)


class TagBackfillBody(BaseModel):       # task stats 1b: "Tag your N earlier tasks", one origin a run or mixed by project
    mixed: bool = Field(False, strict=True)
    limit: int | None = Field(None, strict=True)


class TagRetagBody(BaseModel):          # task stats 1b: a re-tag of one list (type, skill or signal) after it changed
    list_: str = Field(alias="list", max_length=20)
    mixed: bool = Field(False, strict=True)


class TagAcceptBody(BaseModel):         # task stats 1b: his accept of a suggested entry, in his words, with his description
    name: str = Field(max_length=200)
    description: str = Field(max_length=2000)


class TagCheckBody(BaseModel):          # task stats 1b: Check tags, {task_id: {list: [keys]}}
    answers: dict


class AddBody(BaseModel):
    text: str | None = None
    fields: dict | None = None
    key: str | None = None
    verb: bool = False


class CommandBody(BaseModel):
    text: str


class SettingsBody(BaseModel):
    values: dict[str, Any] = {}
    accounts: list[dict[str, Any]] | None = None


class SubscribeBody(BaseModel):
    endpoint: str
    keys: dict[str, str]
    label: str = ""
    origin: str


class UnsubscribeBody(BaseModel):
    endpoint: str | None = None
    id: int | None = None


class PushTestBody(BaseModel):
    endpoint: str


class TurnBody(BaseModel):
    thread_id: int | None = None
    text: str = ""
    attached: list[int] = []
    canned: str | None = None
    origin: str | None = None            # a conversation in place (chat.ORIGINS); with no thread_id, the place's thread
    task_id: int | None = None
    fresh: bool = False                  # start a new thread in that place instead of continuing one
    card_id: int | None = None           # origin `suggestion`: the Review suggestion card (its evidence id)
    search: dict | None = None           # origin `search`: the Search tab's parameters, run again here for the prompt
    draft: dict | None = None            # origin `suggestion`: the card's draft as it stands on the page
    stats: dict | None = None            # origin `stats`: the Stats tab's parameters (period, from, to, compare, split), run again here


class CreateBody(BaseModel):
    message_id: int
    index: int


class SuggestionCreateBody(BaseModel):
    fields: dict | None = None           # the card's draft as edited on the page: these values over the card's own
    links: list | None = None            # the links to make instead of the card's: [{kind: part_of | waits_on, other: task id}]


class DraftOpenBody(BaseModel):
    draft: dict[str, Any]


class TrayOpsBody(BaseModel):
    ops: list[dict[str, Any]]
    device: str | None = None


class TrayCarryBody(BaseModel):
    carry_id: str
    entries: list
    device: str | None = None


class TrayApplyBody(BaseModel):
    keys: list[str] | None = None        # the rows to apply (the tray's dropdown); None: every one
    seen_rev: int | None = None          # the tray revision the page showed: a row written after it refuses the Apply (409)
    source: str = "review"               # review | ui
    finish: bool = False                 # an Apply on Review: mark the day reviewed (unless only the editor's edits were applied)
    whole_tray: bool = True


class DecideBody(BaseModel):
    key: str                             # the item: t:<task id> | s:<evidence id>
    option: str | None = None            # an option id (design §4.2); none with from_chat
    args: dict[str, Any] | None = None
    note: str | None = None              # laid into args
    from_chat: dict[str, Any] | None = None   # {message_id, index}: a decision proposed in the card's conversation
    device: str | None = None


class PassBody(BaseModel):
    fresh: bool = False                  # end the live pass (`replaced`) and begin a new one
    device: str | None = None


class MoveBody(BaseModel):
    model_config = ConfigDict(populate_by_name=True)
    to: str                              # next | back | goto | first | continue | end
    key: str | None = None               # goto's item
    from_key: str | None = Field(None, alias="from")   # next / back: the item the client believes is in front
    device: str | None = None


class GroupBody(BaseModel):
    key: str                             # the group (g:…), or one of its members (t:<id>)
    op: str                              # take_out | one_by_one
    task_id: int | None = None           # take_out: the member
    device: str | None = None


class AloudStartBody(BaseModel):
    device: str | None = None            # the bare device label ("Chrome on Linux", "iPhone")
    mode: str | None = None              # the assistant, stage 2: review | assist from a stage-2 page; absent: today's start (Review only)
    task_id: int | None = None           # with mode assist: the task the page has open, brought into focus (focus.open_one, how opened)
    tab: str | None = None               # the tab the page was on (one of PAGE_TABS); checked, kept for the page's own use


ALOUD_SID = Field(ge=1, lt=2 ** 63)     # a session's id: SQLite's integer range, else 422 like any bad body


class AloudStopBody(BaseModel):
    session_id: int = ALOUD_SID
    why: str                             # stopped | left | closed (aloud.session.PAGE_WHY)


class AloudSpeakBody(BaseModel):
    session_id: int = ALOUD_SID
    key: str | None = None               # an item of the live pass
    say: str | None = None               # or a fixed sentence's name (aloud.session.SAID); Assist mode also: focus | page
    start: int | None = None             # say page: the place the page starts at (0: the first page)


class AssistFocusBody(BaseModel):
    session_id: int = ALOUD_SID
    task_id: int = Field(ge=1, lt=2 ** 63)
    by: str                              # row (a tap on a task's row) | open (an opened task) | list (a numbered row of the list: n)
    n: int | None = None                 # by list: the row's number in the list the owner heard
    page_token: str | None = None        # the page that holds the session sends its token: the line's clips come back to it


class AssistMoveBody(BaseModel):
    session_id: int = ALOUD_SID
    to: str                              # next | back | continue | first | end
    from_: str | None = Field(default=None, alias="from")     # next and back: the key the page drew in front
    page_token: str | None = None        # the page that holds the session: the line's clips come back to it

    model_config = {"populate_by_name": True}


class AssistDecideBody(BaseModel):
    session_id: int = ALOUD_SID
    key: str = Field(max_length=40)      # "t:<id>": a task of the walk
    option: str = Field(max_length=20)   # one of session_walks.OFFERS
    args: dict | None = None             # later: {"until": "YYYY-MM-DD"}
    page_token: str | None = None


class AssistHeardBody(BaseModel):
    session_id: int = ALOUD_SID
    page_token: str                      # the start's token: only the page that holds the session reports what was heard
    token: str                           # the focus or list token the clip was tagged with
    keys: list[str] | None = None        # a list page's rows that were read out (only keys the server said on that page count)


class CardBody(BaseModel):
    rev: int                             # the card's revision the page drew: a card changed since is refused (409 stale)
    draft: dict | None = None            # accept only: the owner's own edit of a task card, cleaned by chat.clean_draft
    device: str | None = None


class CardRevBody(BaseModel):
    rev: int


class CardHeardBody(BaseModel):
    session_id: int = ALOUD_SID
    page_token: str                      # the start's token: only the page that holds the session reports a card heard
    cut: bool = False                    # stage 4: a finding's clips cut short by a counted press (only said, not heard)


class CardNoteBody(BaseModel):
    rev: int                             # the finding card's revision the page drew (409 stale)
    target: str                          # asked (the lookup's task) or task (`task_id`: the focus or the opened task)
    task_id: int | None = None


class HandoffEditBody(BaseModel):
    expect_sha256: str = Field(max_length=64)            # the prompt's hash as the card showed it
    prompt: str | None = Field(default=None, max_length=70000)
    settings: dict | None = None                          # {where, may, budget_usd (null: no cap), hours}


class HandoffConfirmBody(BaseModel):
    machine: str = Field(max_length=40)
    where: str = Field(max_length=12)
    may: str = Field(max_length=12)
    budget_usd: Any = None                                # null: no cap; checked by the server (a bool is no amount)
    hours: Any = None
    prompt_sha256: str = Field(max_length=64)             # the prompt's hash the sheet showed


class HandoffSendBody(BaseModel):
    token: str = Field(max_length=200)                    # what the confirmation handed this page, once
    device: str | None = Field(default=None, max_length=200)


class LookupEditBody(BaseModel):
    session_id: int = ALOUD_SID
    page_token: str                      # the start's token: only the page that holds the session gets an edited question's token


class LookupConfirmBody(BaseModel):
    token: str = Field(max_length=200)   # the lookup row's own token (POST /api/lookups/{id}/edit), never the session question's
    question: str = Field(max_length=4000)   # the question as he edited it on the card: checked again


class AssistSessionBody(BaseModel):
    session_id: int = ALOUD_SID


class AloudSaidBody(BaseModel):
    session_id: int = ALOUD_SID
    key: str


class AloudSampleBody(BaseModel):
    voice: str | None = None             # else Settings' speech.voice


SUGGESTION_KINDS = review_queue.SUGGESTION_KINDS


def _json_value(s: str | None):
    """A `changes.old` / `new` cell parsed; text that is not JSON comes back as it is."""
    if s is None:
        return None
    try:
        return json.loads(s)
    except ValueError:
        return s


def _json_or_none(s: str | None) -> dict | None:
    """A batch's `cause_json` parsed, or None when absent or unreadable."""
    try:
        v = json.loads(s or "")
    except ValueError:
        return None
    return v if isinstance(v, dict) else None


def _consent_page(req: dict, csrf: str, base: str, who: str, tools: int, again: bool, direct: bool = False) -> str:
    """The one human step of the connector flow: what the client is, when it registered, what it
    will be able to do. The name is whatever the client sent; the registration line is ours."""
    from urllib.parse import urlsplit
    cl = req["client"]
    cimd = cl.get("auth_method") == "cimd"
    name = escape(str(cl.get("name") or "a connector"))
    asks = escape(urlsplit(req["client_id"]).netloc) if cimd else f'"{name}"'      # a document is self-asserted: its host is the requester
    hidden = "".join(f'<input type="hidden" name="{k}" value="{escape(str(v))}">' for k, v in
                     (("response_type", "code"), ("client_id", req["client_id"]), ("redirect_uri", req["redirect_uri"]), ("state", req["state"]),
                      ("code_challenge", req["code_challenge"]), ("code_challenge_method", "S256"), ("scope", req["scope"]), ("resource", req["resource"]), ("csrf", csrf)))
    reg = (f"identified by its published document {escape(req['client_id'])} · says it is {name}" if cimd else
           f"registered {escape(str(cl.get('created_at') or '')[:16].replace('T', ' '))} UTC · id {escape(req['client_id'][:8])}… · says it is {name}")
    prov = ("<p class=\"warn\">This connector was approved before; allowing again issues it fresh access.</p>" if again and not cimd else
            "<p class=\"warn\">Approved only because you armed Settings → Connections just now. "
            "If you did not start this from the connector yourself a moment ago, choose <b>Deny</b>: this link may have been made by someone else.</p>")
    return f"""<!doctype html><html lang="en"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width, initial-scale=1"><title>Factotum · connect</title>
<style>body{{font:16px/1.5 system-ui,sans-serif;margin:0;background:#f6f7f8;color:#111}} main{{max-width:520px;margin:48px auto;padding:24px;background:#fff;border-radius:12px;box-shadow:0 2px 12px rgba(0,0,0,.06)}}
h1{{font-size:20px;margin:0 0 4px}} p{{margin:8px 0}} ul{{margin:8px 0 16px 20px;padding:0}} .who,.reg{{color:#666;font-size:13px}} .warn{{background:#fff7e6;border:1px solid #f0d9a8;border-radius:8px;padding:8px 12px;font-size:14px}}
form{{display:flex;gap:12px;margin-top:20px}} button{{font:inherit;padding:10px 18px;border-radius:8px;border:1px solid #0f766e;background:#0f766e;color:#fff;cursor:pointer}} button.deny{{background:#fff;color:#111;border-color:#bbb}}</style></head>
<body><main><h1>Connect {asks} to Factotum?</h1><p class="reg">{reg}</p>
{prov}
<p>It will be able to, as you:</p>
<ul><li>use {tools} Factotum tools: read your tasks, reminders, mail, calendar, Slack and Discord</li>
<li>{"create and change your tasks directly: each call is one batch you can undo in Factotum's Log. Nobody taps Apply first, so something it read in the same chat (a mail, a Slack message) can steer what it writes; Settings → Connections switches this to staging" if direct else "stage task changes that appear in Factotum's tray for you to Apply or Dismiss — it never changes a task itself"}</li>
<li>nothing is ever sent on your behalf</li></ul>
<p class="who">Signed in as {escape(who)} · revoke any time in Settings → Connections at <a href="{escape(base)}/settings">{escape(base)}</a>.</p>
<form method="post" action="{escape(base)}/oauth/authorize">{hidden}<button type="submit" name="decision" value="deny" class="deny">Deny</button><button type="submit" name="decision" value="allow">Allow</button></form>
</main></body></html>"""


def _form(body: bytes) -> dict:
    """application/x-www-form-urlencoded without the multipart dependency."""
    from urllib.parse import parse_qs
    return {k: v[0] for k, v in parse_qs(body.decode("utf-8", "replace"), keep_blank_values=True).items()}


def _page(title: str, text: str, base: str, undo: bool = False, task_id: int | None = None,
          free: list[dict] | None = None, ask: dict | None = None) -> str:
    """Tiny phone-sized confirmation page for a reminder action. `free` lists the tasks a Done freed
    ("Free now", each a link to its address); `ask` adds the outcome question
    ({"action": url, "hang": k, "ripples": bool}). Both sit between the text and the Open link, Free now first."""
    back = f"{base}/t/{task_id}" if task_id is not None else f"{base}/"
    label = f"Open Task-{task_id}" if task_id is not None else "Open Factotum"
    hint = '<p style="color:#555">Undo is in the Log tab.</p>' if undo else ''      # its own line: the text before it is a task's name
    freed = ""
    if free:
        items = "".join(f'<li><a href="{escape(base)}/t/{f["id"]}" style="color:#2a6">Task-{f["id"]}</a> {escape(f["name"])}</li>' for f in free)
        freed = f'<p style="margin:16px 0 4px;font-weight:600">Free now:</p><ul style="margin:0;padding-left:20px">{items}</ul>'
    form = ""
    if ask:
        k = ask["hang"]
        hangs = "One task hangs on this one." if k == 1 else f"{k} tasks hang on this one."
        tail = (" What you write is what they are told. Leave it empty and they are still brought up to date." if ask.get("ripples")
                else " What you write is kept with this task where they list it.")
        form = (f'<form method="post" action="{escape(ask["action"])}" style="margin:16px 0">'
                '<label for="outcome" style="display:block;font-weight:600;margin-bottom:4px">How did it turn out?</label>'
                f'<p style="color:#555;margin:0 0 8px">{hangs}{tail}</p>'
                '<input id="outcome" name="outcome" maxlength="300" autocomplete="off" style="font:16px system-ui;width:100%;box-sizing:border-box;padding:10px;border:1px solid #ccc;border-radius:6px">'
                '<button style="margin-top:8px;font:16px system-ui;padding:10px 18px;min-height:44px">Save</button></form>')
    return (f'<!doctype html><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1"><title>Factotum</title>'
            f'<body style="font:16px system-ui;margin:0;padding:24px;background:#fafaf7;color:#1a1a1a"><h2 style="margin:0 0 8px">{escape(title)}</h2>'
            f'<p style="color:#555">{escape(text)}</p>{hint}{freed}{form}<p><a href="{escape(back)}" style="color:#2a6">{escape(label)}</a></p></body>')


def _whole(v) -> bool:
    return type(v) is int


def _token_hash(page_token: str) -> str:
    """What a session row keeps of the page token a start handed out (`aloud_sessions.page_token_hash`): its SHA-256."""
    return hashlib.sha256(page_token.encode("utf-8")).hexdigest()


def _say_screen(v) -> dict | None:
    """The say body's optional `screen` (calendar edit and Talk, 2026-11-28, design §5.1): None when absent or null; else an
    object of exactly `from` and `to` (ISO days, `from` <= `to`, at most dates.SCREEN_MAX_DAYS apart) and `day` (null or
    absent, or an ISO day from `from` to `to`), kept as {from, to, day}. Anything else is ValueError(SAY_ONE)."""
    if v is None:
        return None
    if not isinstance(v, dict) or not {"from", "to"} <= set(v) <= {"from", "to", "day"}:
        raise ValueError(SAY_ONE)
    frm, to = dates.iso_day(v["from"]), dates.iso_day(v["to"])
    if frm is None or to is None or frm > to or (to - frm).days > dates.SCREEN_MAX_DAYS:
        raise ValueError(SAY_ONE)
    day = v.get("day")
    if day is not None:
        d = dates.iso_day(day)
        if d is None or not frm <= d <= to:
            raise ValueError(SAY_ONE)
    return {"from": frm.isoformat(), "to": to.isoformat(), "day": day}


def say_body(b: Any) -> dict:
    """POST /api/aloud/say's body, checked: {session_id, seq, front, by, and text | answer, question | pcm (bytes), audio_ms}.
    Optional: `released` (the seq of a Claude reply the page let go, with any kind of say); `showing` (the seq of the
    question the page's bar draws now) with pcm or text; `after_ms` (0 to SAY_AFTER_MAX)
    and `tail` (the text of the app's last clip, cut at SAY_TAIL_CAP) with pcm; `screen` (calendar edit and Talk,
    2026-11-28: the days the Calendar tab shows and the day selected, {from, to, day}, `_say_screen`) with pcm or text. Each
    is checked whenever it is sent (a wrong type or range is SAY_ONE) and kept only where it means something. ValueError
    with one of the SAY_ sentences otherwise (never the value that was sent)."""
    if not isinstance(b, dict):
        raise ValueError(SAY_ONE)
    sid, seq, front = b.get("session_id"), b.get("seq"), b.get("front")
    if not (_whole(sid) and 1 <= sid < 2 ** 63 and _whole(seq) and 1 <= seq <= SAY_SEQ_MAX
            and isinstance(front, str) and len(front) <= SAY_FRONT_CAP):
        raise ValueError(SAY_TURN)
    showing, after, tail, released = b.get("showing"), b.get("after_ms"), b.get("tail"), b.get("released")
    if showing is not None and not (_whole(showing) and 1 <= showing <= SAY_SEQ_MAX):
        raise ValueError(SAY_ONE)
    if released is not None and not (_whole(released) and 1 <= released <= SAY_SEQ_MAX):
        raise ValueError(SAY_ONE)
    if after is not None and not (_whole(after) and 0 <= after <= SAY_AFTER_MAX):
        raise ValueError(SAY_ONE)
    if tail is not None and not isinstance(tail, str):
        raise ValueError(SAY_ONE)
    screen = _say_screen(b.get("screen"))
    out = {"session_id": sid, "seq": seq, "front": front}
    if showing is not None:
        out["showing"] = showing
    if released is not None:
        out["released"] = released                   # A8: the Claude reply this page let go, for any reason but a counted press
    sent = [k for k in ("pcm", "text", "answer") if b.get(k) is not None]
    if len(sent) != 1:
        raise ValueError(SAY_ONE)
    if sent[0] == "text":
        t = b["text"]
        if not isinstance(t, str) or not t.strip():
            raise ValueError(SAY_ONE)
        if len(t) > SAY_TEXT_CAP:
            raise ValueError(SAY_TYPED_LONG)
        if screen is not None:
            out["screen"] = screen
        return dict(out, by="typed", text=t)
    if sent[0] == "answer":
        if not isinstance(b["answer"], str) or b["answer"] not in ("yes", "no"):
            raise ValueError(SAY_ONE)
        q = b.get("question")
        if not (_whole(q) and 1 <= q <= SAY_SEQ_MAX):
            raise ValueError(SAY_QUESTION)
        out.pop("showing", None)                      # a tap names its question by `question`
        return dict(out, by="tap", answer=b["answer"], question=q)
    if after is not None:
        out["after_ms"] = after
    if tail is not None:
        out["tail"] = tail[-SAY_TAIL_CAP:]         # the clip's last words: an echo is its end
    if screen is not None:
        out["screen"] = screen
    pcm = b["pcm"]
    if not isinstance(pcm, str):
        raise ValueError(SAY_NOT_AUDIO)
    if len(pcm) > SAY_PCM_B64:
        raise ValueError(SAY_LONG)
    try:
        raw = base64.b64decode(pcm, validate=True)
    except (binascii.Error, ValueError):
        raise ValueError(SAY_NOT_AUDIO) from None
    if len(raw) > speech.MAX_PCM:
        raise ValueError(SAY_LONG)
    if not raw or len(raw) % 2:
        raise ValueError(SAY_NOT_AUDIO)
    return dict(out, by="voice", pcm=raw, audio_ms=len(raw) // 32)      # 16,000 samples of 2 bytes a second


class SayBodyCap:
    """A body for POST /api/aloud/say longer than SAY_BODY_CAP is refused before it is read whole (a stated length over
    it at once; an unstated one as soon as the bytes pass it), with SAY_LONG and nothing of what was sent. Pure ASGI."""
    def __init__(self, app):
        self.app = app

    async def __call__(self, scope, receive, send):
        if scope["type"] != "http" or scope.get("path") != SAY_PATH or scope.get("method") != "POST":
            await self.app(scope, receive, send)
            return
        refuse = JSONResponse({"detail": SAY_LONG}, status_code=400)
        stated = next((v for k, v in scope.get("headers", []) if k == b"content-length"), None)
        if stated is not None and (not stated.isdigit() or int(stated) > SAY_BODY_CAP):
            await refuse(scope, receive, send)
            return
        chunks, size = [], 0
        while True:
            m = await receive()
            if m["type"] == "http.disconnect":
                return
            part = m.get("body", b"")
            size += len(part)
            if size > SAY_BODY_CAP:
                await refuse(scope, receive, send)
                return
            chunks.append(part)
            if not m.get("more_body"):
                break
        body, given = b"".join(chunks), False

        async def replay():
            nonlocal given
            if not given:
                given = True
                return {"type": "http.request", "body": body, "more_body": False}
            return await receive()
        await self.app(scope, replay, send)


class JsonOnlyMutations:
    """Every state-changing /api call carries application/json (the UI's helper always sets it). A
    cross-site form or a bare fetch cannot, so a body-less POST (undo, apply a proposal, finish
    review) is never a browser "simple request" that rides on the Access cookie. Pure ASGI, not
    BaseHTTPMiddleware, so the chat's streaming response is untouched."""
    def __init__(self, app):
        self.app = app

    async def __call__(self, scope, receive, send):
        if scope["type"] == "http" and scope.get("path", "").startswith("/api/") and scope.get("method") not in ("GET", "HEAD", "OPTIONS"):
            ctype = next((v for k, v in scope.get("headers", []) if k == b"content-type"), b"").decode("latin-1").lower()
            if not ctype.startswith("application/json"):
                await JSONResponse({"detail": "send Content-Type: application/json"}, status_code=415)(scope, receive, send)
                return
        await self.app(scope, receive, send)


class BuildStamp:
    """Adds X-Factotum-Build to every /api/ response so an open page can tell a new deploy. Pure ASGI
    (the chat stream must stay untouched); outermost, so a 415 from JsonOnlyMutations carries it too."""
    def __init__(self, app):
        self.app = app

    async def __call__(self, scope, receive, send):
        if scope["type"] != "http" or not scope.get("path", "").startswith("/api/"):
            await self.app(scope, receive, send)
            return
        stamp = build_stamp().encode()

        async def send_with(message):
            if message["type"] == "http.response.start":
                message = {**message, "headers": [*message.get("headers", []), (b"x-factotum-build", stamp)]}
            await send(message)
        await self.app(scope, receive, send_with)


def create_app(cfg: dict | None = None, db_path: str | None = None, chat_runner=None) -> FastAPI:
    cfg = cfg or C.load()
    db_file = db_path or C.db_path()
    conn = connect(db_file, shared=True)      # one connection for every request thread: no statement cache (db.connect)
    # Every write on that connection takes turns here, from its first write to its commit or rollback: the
    # request threads share ONE transaction, so one thread's commit committed another's half-written batch (a
    # batch row with its changes and no undo data) and a rollback threw another's work away; Applies then
    # answered 500 for writes that had landed. Every route that writes (batches.apply / undo, a commit, a
    # helper that commits) and the chat turn's worker take it; tests/test_review_fixes.py fails a route that
    # does not. Re-entrant, so a helper may take it again. Never held across a Claude run or a network call
    # (a push, Mailbird): such a path commits, lets go, calls, and takes it again to write what came back.
    # Lock order: turn_lock, then chat._CREATE_LOCK, then by_hand._ADD_LOCK, then commit_lock, always last;
    # nothing takes one of the others while holding commit_lock. The scheduler has its own connection
    # (SQLite's own locking serialises the two) and never takes it.
    commit_lock = threading.RLock()
    init_db(conn)
    if not cfg.get("_starter"):
        seed_accounts(conn, C.get(cfg, "sources.mail.seed_accounts", []))
    with commit_lock:                    # a session that was reading before this start is over (design 6.4); never stops the start
        try:
            aloud_session.end_live(conn, "restart")
            conn.commit()
        except Exception as e:
            try:
                conn.rollback()
            except Exception:
                pass
            print(f"factotum: could not end the Review aloud session: {e}", file=sys.stderr)
        try:                             # stage 4: no lookup of an earlier run goes on (asking, queued, running are lost)
            outside.lost_at_start(conn)
            conn.commit()
        except Exception as e:
            try:
                conn.rollback()
            except Exception:
                pass
            print(f"factotum: could not end the unfinished lookups: {type(e).__name__}", file=sys.stderr)
    app = FastAPI(title="Factotum", version="0.1.0")

    def eff_cfg() -> dict:
        return C.effective(cfg, get_settings(conn))

    app.add_middleware(SayBodyCap)                   # innermost: a non-JSON say is still JsonOnlyMutations' 415
    app.add_middleware(JsonOnlyMutations)
    app.add_middleware(BuildStamp)

    @app.exception_handler(RequestValidationError)
    async def _bad_body(request: Request, exc: RequestValidationError):
        """A say body that is not JSON at all is SAY_ONE, never a 422 that repeats what was sent; elsewhere FastAPI's own."""
        if request.url.path == SAY_PATH:
            return JSONResponse({"detail": SAY_ONE}, status_code=400)
        return await request_validation_exception_handler(request, exc)

    @app.get("/api/tasks")
    def list_tasks(status: str = "open", project: str | None = None):
        today = definitions.today(eff_cfg())
        ecfg = eff_cfg()
        where, params = [], ()
        if status != "all":
            where.append("status = ?")
            params += (status,)
        if project:
            where.append("project = ?")
            params += (project,)
        cond = " WHERE " + " AND ".join(where) if where else ""
        out = relations.decorate(conn, plans.attach(conn, rows(conn, "SELECT * FROM tasks" + cond + " ORDER BY COALESCE(due, '9999'), id", params)),
                                 today, ecfg)                    # `planned` only on an open row with a live plan, before its fade day is read
        links = rows(conn, f"SELECT task_id, kind, ref, label, account FROM links WHERE kind != 'task' AND task_id IN (SELECT id FROM tasks{cond})", params)
        rem = rows(conn, "SELECT task_id, id, fire_at, label, repeat, status FROM reminders WHERE status IN ('pending','snoozed')")
        by_l: dict[int, list] = {}
        for l in links:
            by_l.setdefault(l["task_id"], []).append(l)
        by_r: dict[int, list] = {}
        for r in rem:
            by_r.setdefault(r["task_id"], []).append(r)
        named: set[int] = set()
        for t in out:
            relations.ship(t)
            t["links"] = by_l.get(t["id"], [])
            t["reminders"] = by_r.get(t["id"], [])
            rel = t.get("rel") or {}
            named.update(x["other"] for x in rel.get("links") or [])
            named.update(x["other"] for x in rel.get("suggestions") or [])
            if (rel.get("changed") or {}).get("by") is not None:
                named.add(rel["changed"]["by"])
        neighbours = relations.briefs(conn, named - {t["id"] for t in out})
        chips = filing.chips(conn, {t["id"] for t in out})
        for t in out:
            if t["id"] in chips:
                t["filing"] = chips[t["id"]]
        res = {"today": today.isoformat(), "tasks": out, "neighbours": {str(k): v for k, v in neighbours.items()},
               "projects": C.project_names(ecfg), "top_cap": C.get(ecfg, "lifecycle.top_cap", 7)}
        if status == "open" and not project:          # the screen's groups, with the tray laid over (views.screen_lists)
            lists = _lists_or_none("GET /api/tasks", ecfg, today)
            if lists is not None:                      # none: the page draws its plain "Open tasks" group (Ruling 18)
                res["lists"] = lists
        return res

    def _lists_or_none(route: str, ecfg: dict, today):
        """views.screen_lists under commit_lock, or None when it raises (Ruling 18: a tray row or a stored value of the wrong
        type must never take the page's main read down, since that page is how the row is taken back). One stderr line names
        the route and the exception's type only: its message may hold a task's text or a staged value. No rollback is needed:
        the read writes nothing and opens no transaction (sqlite3 begins one only before a write), and every writer on this
        connection commits or rolls back before it lets commit_lock go, so none is open while it is held; the `with` lets the
        lock go on the error path too."""
        try:
            with commit_lock:                          # read alone: never another request's half-written tray (get_lists)
                return views.screen_lists(conn, ecfg, today=today)
        except Exception as e:                         # noqa: BLE001 — any fault in the lists; the rest of the answer stands
            print(f"factotum: {route}: Today's and Timeline's lists could not be built ({type(e).__name__})", file=sys.stderr)
            return None

    @app.get("/api/lists")
    def get_lists():
        """Today's and Timeline's groups over the open rows as the tray will leave them (views.screen_lists). Reads only,
        under commit_lock: on the one shared connection a read during another request's tray write would see its rows and its
        bumped revision before the commit, and if that write rolled back the page would hold lists of a revision the next good
        write reuses, and keep them as "not older". The lock is held for the read alone (it is taken last; nothing holds it
        across a run or a network call)."""
        ecfg = eff_cfg()
        today = definitions.today(ecfg)
        lists = _lists_or_none("GET /api/lists", ecfg, today)
        if lists is None:                              # the page keeps the lists it holds and does not ask again (Ruling 18)
            with commit_lock:
                return {"rev": tray.rev(conn), "lists": None}
        return lists

    def history(task_id: int, before: int | None, limit: int) -> dict:
        """One page of the task's History, newest first (plan "GET /api/tasks/{id}"): each change with
        its batch's source, cause and undone flag, its note, how much the batch wrote (for "Undo all 3
        changes made together") and, for a link change, the other task as it is now."""
        es = rows(conn,
                  "SELECT c.id AS change_id, c.batch_id, b.applied_at AS at, b.source, b.cause_json, b.undone_at, c.field, c.old, c.new, c.note, "
                  "g.n AS batch_changes, g.tasks AS batch_tasks FROM changes c JOIN batches b ON b.id = c.batch_id "
                  "JOIN (SELECT batch_id, COUNT(*) AS n, COUNT(DISTINCT task_id) AS tasks FROM changes "
                  "      WHERE batch_id IN (SELECT batch_id FROM changes WHERE task_id = ?) GROUP BY batch_id) g ON g.batch_id = c.batch_id "
                  f"WHERE c.task_id = ?{' AND c.id < ?' if before is not None else ''} ORDER BY c.id DESC LIMIT ?",
                  (task_id, task_id, *((before,) if before is not None else ()), limit + 1))
        more = len(es) > limit
        es = es[:limit]
        for e in es:
            e["cause"] = _json_or_none(e.pop("cause_json"))
            e["undone"] = e.pop("undone_at") is not None
            e["old"], e["new"] = _json_value(e["old"]), _json_value(e["new"])
        ends = {e["change_id"]: next((v["other"] for v in (e["new"], e["old"]) if isinstance(v, dict) and type(v.get("other")) is int), None)
                for e in es if e["field"] == "link"}
        named = {r["id"]: r for r in rows(conn, "SELECT id, name, status FROM tasks WHERE id IN (SELECT value FROM json_each(?))",
                                          (json.dumps(sorted({x for x in ends.values() if x is not None})),))} if ends else {}
        entries = []
        for e in es:                                             # the plan's key order
            entries.append({k: e[k] for k in ("change_id", "batch_id", "at", "source", "cause", "undone", "field", "old", "new", "note")}
                           | {"other": named.get(ends.get(e["change_id"])), "batch_changes": e["batch_changes"], "batch_tasks": e["batch_tasks"]})
        return {"entries": entries, "more": more, "next_before": entries[-1]["change_id"] if more else None}

    @app.get("/api/tasks/{task_id}")
    def get_one(task_id: int, before: int | None = None, limit: int = 30, peek: bool = False):
        t = get_task(conn, task_id)
        if not t:
            raise HTTPException(404)
        limit = max(1, min(int(limit), 100))
        plans.attach(conn, [t])                                  # the planned day: an open task with a live plan (a closed one gains nothing)
        relations.decorate(conn, [t], definitions.today(eff_cfg()), eff_cfg())
        t["rel"] = relations.compact(t.get("rel") or {}, keep_empty=True)
        t["links"] = rows(conn, "SELECT * FROM links WHERE task_id = ? AND kind != 'task'", (task_id,))
        t["reminders"] = rows(conn, "SELECT * FROM reminders WHERE task_id = ?", (task_id,))
        t["mentions_log"] = rows(conn, "SELECT * FROM mentions WHERE task_id = ? ORDER BY at DESC LIMIT 20", (task_id,))
        t["changes"] = rows(conn, "SELECT c.*, b.source, b.applied_at FROM changes c JOIN batches b ON b.id = c.batch_id WHERE c.task_id = ? ORDER BY c.id DESC LIMIT 30", (task_id,))
        t["relations"] = relations.detail(conn, task_id)
        if (fc := filing.chips(conn, {task_id}).get(task_id)):
            t["filing"] = fc
        t["nearby"] = relations.nearby(conn, task_id)
        t["handoffs"] = handoff.for_task(conn, task_id)          # stage 5: its prompts for Claude Code, newest first
        t["history"] = history(task_id, before, limit)
        if (rec := task_records.of_task(conn, task_id)) is not None:     # task stats 1a: only a task with a live record has the key
            t["time"] = rec
        t["tags"] = tags.of_task(conn, eff_cfg(), task_id)         # task stats 1b: every task, open or closed (GET /api/tasks gains nothing)
        if not peek:                                             # 1b, Task 6: the counted signals; Review's editor draws no tags
            _counted_signals(t, task_id)
            try:                                                 # task stats 2: "Draft a highlight" and its row; absent on a failure
                t["highlight"] = highlights.of_task(conn, eff_cfg(), task_id)
            except Exception:                                    # noqa: BLE001
                pass
        # The value before this request (the page marks what changed since), then the stamp that
        # clears the task's "changed" marker: opening a task is looking at its neighbours.
        if peek:                                                 # Review's editor reads the task without having looked at its neighbours
            return t
        with commit_lock:                                        # the read above stays outside
            conn.execute("UPDATE tasks SET neighbours_seen_at = ? WHERE id = ?", (now_iso(), task_id))
            conn.commit()
        return t

    # Task stats 1a: a time answer and a start mark, records beside the task (task_records.py), each one `ui` batch.
    # Not presses (NOT_PRESS): no task field, staged row or item in front changes.
    @app.post("/api/tasks/{task_id}/time")
    def task_time(task_id: int, body: TimeBody):
        if body.bucket not in definitions.TIME_BUCKETS + (definitions.TIME_UNSURE,) or body.how not in ("close", "later"):
            raise HTTPException(400, "bucket is one of the seven time answers and how is close or later.")
        with commit_lock:
            t = get_task(conn, task_id)
            if not t:
                raise HTTPException(404)
            if t["status"] != "done":
                raise HTTPException(409, "Only a finished task takes a time answer.")
            res = task_records.answer(conn, eff_cfg(), task_id, body.bucket, body.how, definitions.today(eff_cfg()))
        return {"batch_id": res["batch_id"], "applied": res["applied"], "bucket": body.bucket}

    @app.post("/api/tasks/{task_id}/start")
    def task_start(task_id: int):
        with commit_lock:
            t = get_task(conn, task_id)
            if not t:
                raise HTTPException(404)
            if t["status"] != "open":
                raise HTTPException(409, "Only an open task is marked as being worked on.")
            mark = task_records.live(conn, "task_time", task_id, "start")
            if mark:
                return {"batch_id": None, "at": mark["at"], "already": True}
            res = task_records.start(conn, eff_cfg(), task_id, definitions.today(eff_cfg()))
            mark = task_records.live(conn, "task_time", task_id, "start")
        return {"batch_id": res["batch_id"], "at": mark["at"] if mark else None, "already": False}

    # Task stats 1a: the toast's time line. Which finished task of the page's Apply to ask how long it took (followups.toast_offer),
    # noted on its follow-up row. Not a press (NOT_PRESS). A failed write offers nothing.
    @app.post("/api/stats/time/ask")
    def stats_time_ask(body: AskBody):
        with commit_lock:
            try:
                t = followups.toast_offer(conn, eff_cfg(), body.batch_id)
                conn.commit()
            except Exception:                                    # noqa: BLE001: the toast simply offers nothing
                conn.rollback()
                return {"task": None}
        return {"task": {"id": t["task_id"], "name": t["name"]} if t else None}

    @app.post("/api/commands")
    def parse_command(body: CommandBody):
        ch = commands.parse(body.text, definitions.today(eff_cfg()))
        if ch is None:
            return JSONResponse({"is_command": False, "changes": []})
        return {"is_command": True, "changes": ch}

    @app.get("/api/add/preview")
    def add_preview(text: str = "", verb: bool = False):
        return by_hand.preview(conn, eff_cfg(), text, definitions.today(eff_cfg()), verb=verb)

    @app.get("/api/search")
    def search_tasks(q: str = "", limit: int = 12):
        return by_hand.search(conn, q, limit)

    @app.get("/api/search/advanced")
    def search_advanced(q: str = "", mode: str = "match", within: str = "all", status: list[str] = Query(default=[]), project: list[str] = Query(default=[]),
                        source: list[str] = Query(default=[]), effort: list[str] = Query(default=[]), date_field: str = "due",
                        date_from: str | None = None, date_to: str | None = None, flags: list[str] = Query(default=[]), sort: str = "relevance",
                        limit: int = 50, offset: int = 0):
        """The Search tab's search (search.run): words as written or close spellings, a date range, filters, with the
        counts beside each filter. Reads only; `/api/search` above stays the picker's."""
        return search.run(conn, eff_cfg(), definitions.today(eff_cfg()), q=q, mode=mode, within=within, status=status, project=project, source=source, effort=effort,
                          date_field=date_field, date_from=date_from, date_to=date_to, flags=flags, sort=sort, limit=limit, offset=offset)

    @app.post("/api/add")
    def add_task(body: AddBody):
        _press_first()                               # a hand's tap: a voice turn in flight is dropped before the task exists
        try:
            res = by_hand.add(conn, eff_cfg(), text=body.text, fields=body.fields, key=body.key, today=definitions.today(eff_cfg()), verb=body.verb, lock=commit_lock)
        except ValueError as e:
            raise HTTPException(400, str(e))
        sch = getattr(app.state, "scheduler", None)
        if not res["already"] and sch is not None:   # a new task is one filing may place (stage 7)
            sch.wake()
        return res

    @app.post("/api/batches/apply")
    def apply_batch(body: ApplyBody):
        if body.source == ripple.RUN_KIND:          # only ripple.apply writes as a ripple: a client's would never queue one, and History would call it a ripple
            raise HTTPException(400, "source 'ripple' is written only by a ripple run")
        changes = [{k: v for k, v in c.items() if k not in ("source_key", "created_source", "source_link", "account", "reminder_status")} for c in body.changes]   # the page never chooses these
        try:
            with chat._CREATE_LOCK, commit_lock:     # a chat create staged here and its Create button never make two
                _press_first()                       # a hand's Apply: a voice turn in flight is dropped first (batches.apply commits)
                left_out: list[dict] = []
                changes = chat.resolve_staged(conn, eff_cfg(), changes, left_out)
                if not changes:                      # every entry was a create made already: no empty batch row, no Undo for nothing
                    return {"batch_id": None, "applied": 0, "skipped": left_out, "created": [], "refs": {}, "ripple_queued": []}
                res = batches.apply(conn, changes, body.source, definitions.today(eff_cfg()))
                res["skipped"] = left_out + res["skipped"]
                chat.mark_staged(conn, changes, res)
        except ValueError as e:
            raise HTTPException(400, str(e))
        if res.get("created"):                      # a new task is one filing may place (stage 7)
            sch = getattr(app.state, "scheduler", None)
            if sch is not None:
                sch.wake()
        return res

    @app.post("/api/batches/{batch_id}/undo")
    def undo_batch(batch_id: int):
        try:
            with commit_lock:
                _press_first()                       # a hand's Undo: a voice turn in flight is dropped first (batches.undo commits)
                return batches.undo(conn, batch_id)
        except batches.NoSuchBatch:
            raise HTTPException(404, "no such batch")
        except batches.BrokenUndo as e:
            raise HTTPException(400, str(e))

    # The Today summary (SPEC §8.4). Its clock is the owner's, like the scheduler's that writes it.
    # `planner` says the morning planner will write one (it runs only inside the brief); with it, `auto`
    # and `can_refresh` all false nothing will ever write one, and the page shows no Summary box.
    @app.get("/api/summary")
    def today_summary():
        ecfg = eff_cfg()
        now = reminders.local_now(ecfg)
        return {"summary": summary.get(conn, now.date(), ecfg), "refresh": summary.refresh_state(conn, now),
                "auto": bool(C.value(ecfg, "claude.summary.auto")),
                "planner": bool(C.value(ecfg, "notify.morning_brief.enabled") and C.value(ecfg, "claude.planner.enabled")),
                "can_refresh": getattr(app.state, "scheduler", None) is not None}

    @app.post("/api/summary/refresh")
    def refresh_summary():
        """Ask the scheduler thread for a refresh (every enabled sweep, then the planner). The request
        is a settings row it reads on its next tick, and it is woken at once; the API never sweeps
        itself, so there is still one sweeper per database."""
        sch = getattr(app.state, "scheduler", None)
        if sch is None:
            raise HTTPException(409, "this instance runs no scheduler (serve --no-scheduler), so nothing here can sweep")
        now = reminders.local_now(eff_cfg())
        with commit_lock:
            idle = summary.refresh_state(conn, now)["state"] == "idle"
            if idle:
                summary.request_refresh(conn, now)
                conn.commit()
        if idle:
            sch.wake()
        return today_summary()

    @app.get("/api/ripple")
    def ripple_status(after: int | None = None):
        """What ripples wait, whether a scheduler here will run them (with --no-scheduler they wait),
        and the ripple batches that landed after batch `after` (the page polls this after an Apply)."""
        return ripple.status(conn, eff_cfg(), scheduler=getattr(app.state, "scheduler", None) is not None, after=after)

    @app.get("/api/review")
    def review(exclude: str | None = None):
        """The whole review queue in Review's order (review_queue.items: tasks and cards each by order_key), decided
        items included. Reads only (spoken Review 2a-3): the day's link suggestions are written when a pass begins
        and the offered stamp when an item comes in front (review_pass), never here. `exclude` (an old page's list of
        ids it decided) is accepted and ignored; `cap` and `total` (== len(items)) are still answered for a page
        loaded before the pass. `followups` (1f, the waiting follow-up questions) only when there are some. Under
        commit_lock only for one consistent snapshot."""
        with commit_lock:
            return _review()

    @app.get("/api/review/count")
    def review_count(exclude: str | None = None):
        """The number beside Review: the items no tray row decides (review_queue.undecided_count), less an old
        page's `exclude`. Reads only; no lock needed."""
        ecfg = eff_cfg()
        return {"count": review_queue.undecided_count(conn, ecfg, review_queue.today(ecfg), exclude=exclude_ids(exclude))}

    def _review():
        ecfg = eff_cfg()
        today = review_queue.today(ecfg)
        st = get_settings(conn)
        q = review_queue.items(conn, ecfg, today)
        # `suggestions`: planner creates with no task (an announcement, a hunch), Slack mentions naming no
        # task, mail and ripple creates: cards with Create / Dismiss (review_cards).
        out = {"today": today.isoformat(), "last_review_at": st.get("state.last_review_at"),
               "cap": review_pass._cap(ecfg), "total": len(q["tasks"]), "labels": lifecycle.labels_shipped(q["tasks"] + q["cards"] + q["followups"]),
               "items": q["tasks"], "suggestions": q["cards"]}
        if q["followups"]:                       # 1f: the follow-up questions, shipped only when there are some
            out["followups"] = q["followups"]
        return out

    @app.post("/api/review/suggestions/{evidence_id}/create")
    def create_suggestion(evidence_id: int, body: SuggestionCreateBody | None = None):
        """Create the task a suggestion card describes (a planner create, a Slack mention, a task suggested
        from mail, a ripple's create) as ONE `review` batch: the `create` (Source Planner / Slack / Mail /
        Ripple, keyed by the card so a second tap is the same task), the links the card showed (a rule one
        breaks by now is in `skipped`), a mail card's thread followed (`follow_thread`, seen up to the mail)
        and the card's verdict (`judge_evidence`). Its Undo drops the task, removes its links and brings the
        card back; Create after that Undo reopens the same task in one batch (`reopened`). A Slack card's
        message link is provenance, added beside the batch like Chat's cited threads. Two taps at once take
        turns. Answers {task_id, batch_id (None when nothing was written), skipped: [why], reopened, already}.
        The card is a draft the owner may edit first (2026-11-18): `fields` are the edited values, laid over the
        card's own and cleaned by the same cleaner (a name is needed; a null date removes the date and its hard
        flag), and `links`, when given, are made instead of the card's. Source, key, source link and account stay
        the card's: nothing in the body sets them. What is written is built by `review_cards.card_changes`
        (2026-11-19), the same build a staged Create in the tray applies; this route applies it and adds the post."""
        with commit_lock:
            ecfg = eff_cfg()
            today = review_queue.today(ecfg)
            try:
                plan = review_cards.card_changes(conn, ecfg, evidence_id, body.model_dump() if body else None, today)
            except review_cards.NoCard as ex:
                raise HTTPException(404, str(ex))
            except ValueError as ex:
                raise HTTPException(400, str(ex))
            made = plan.summary
            if not plan.changes:                # a second tap: the same task, nothing written
                return {"task_id": made["task_id"], "batch_id": None, "skipped": [], "reopened": False, "already": True}
            _press_first()                      # a hand's Create: a voice turn in flight is dropped first (batches.apply commits)
            res = batches.apply(conn, plan.changes, "review", today, cause={"applied_by": "page"})     # a tap: the owner's (mcp_server.direct_used)
            if made["task_id"] is not None:     # Create after Undo (reopened), or a card whose task was closed since (judged only)
                return {"task_id": made["task_id"], "batch_id": res["batch_id"], "skipped": [s["why"] for s in res["skipped"]],
                        "reopened": made["reopened"], "already": made["already"]}
            tid = res["refs"].get(made["ref"])
            if tid is None:
                key = plan.changes[0]["source_key"]
                again = rows(conn, "SELECT id FROM tasks WHERE source_key = ?", (key,))
                if again:                       # made meanwhile by another process: that task is the answer
                    return {"task_id": again[0]["id"], "batch_id": res["batch_id"], "skipped": [], "reopened": False, "already": True}
                raise HTTPException(400, "; ".join(s["why"] for s in res["skipped"]) or "nothing was created")
            from .db import add_link
            for p in plan.post:                 # a Slack card's message link: provenance, beside the batch like Chat's cited threads
                add_link(conn, tid, p["kind"], p["ref"], label=p["label"], account=p["account"])
            if plan.post:
                conn.commit()
            return {"task_id": tid, "batch_id": res["batch_id"], "skipped": [s["why"] for s in res["skipped"]], "reopened": False, "already": False}

    @app.post("/api/review/suggestions/{evidence_id}/open")
    def open_suggestion(evidence_id: int):
        """Show the mail behind a suggestion in Mailbird's window (it selects the conversation; nothing
        is read back, written or sent). Only a conversation a waiting card names can be asked for."""
        from . import mailbird
        e = rows(conn, "SELECT * FROM evidence WHERE id = ? AND kind = 'proposal' AND task_id IS NULL", (evidence_id,))
        mail = review_cards.suggestion_mail(e[0]) if e else None
        if not mail:
            raise HTTPException(404, "no mail behind this suggestion")
        _press_first()                          # a hand's tap; counted and let go before Mailbird is called
        try:
            client = mailbird.Client(eff_cfg())
            try:
                client.call_write("select_conversation", {"conversationId": str(mail["ref"])})
            finally:
                client.close()
        except mailbird.MailbirdError as ex:
            raise HTTPException(502, str(ex))
        return {"ok": True}

    @app.post("/api/review/finish")
    def finish_review():
        with commit_lock:
            set_setting(conn, "state.last_review_at", review_queue.today(eff_cfg()).isoformat())
            conn.commit()
        return {"ok": True}

    # ---- The tray on the server (spoken Review stage 1, design §5.3-5.4) -------------------------------
    # One tray for every device. Every write goes through tray.write / carry / apply or review_decide.stage,
    # each of which takes SQLite's write lock (db.begin_write) before it reads; on this connection that is
    # inside commit_lock. An error that can follow a staged change answers the tray beside `detail`, so the
    # page lays it over its mirror (never 401 or 403).
    def _device(d) -> str | None:
        return d.strip()[:80] if isinstance(d, str) and d.strip() else None

    def _tray_error(status: int, words: str, with_pass: bool = False, **more) -> JSONResponse:
        conn.rollback()                              # nothing half-written stays in the shared transaction
        out = dict({"detail": words}, **more, tray=tray.read(conn))
        if with_pass:                                # the decide route: what the pass now is, read after the rollback
            ecfg = eff_cfg()
            out["pass"] = review_pass.view(conn, ecfg, review_queue.today(ecfg))
        return JSONResponse(out, status_code=status)

    def _by(device: str | None) -> str:
        """A pass's driver label for this page: "page · <device>", or "page"."""
        return f"page · {device}" if device else "page"

    @app.get("/api/tray")
    def tray_read(since: int | None = None):
        """The tray: {rev, entries: [[key, entry, meta], ...]}, or {rev, same: true} when `since` is the
        revision. Under commit_lock for one consistent snapshot; writes nothing."""
        with commit_lock:
            return tray.read(conn, since)

    @app.post("/api/tray/ops")
    def tray_ops(body: TrayOpsBody):
        """Puts and deletes the page staged, in one revision. What a row decides is the server's call
        (tray.decides_of), never the page's. 400 {detail: "<key>: <why>"} and nothing written."""
        ops = [{k: v for k, v in o.items() if k != "decides"} for o in body.ops]
        with commit_lock:
            try:
                changed = tray.write(conn, ops, "page", _device(body.device))
                if changed:                          # a hand on the tray: in this write, committed with it (stage 2, design §5.4);
                    _pressed()                       # an identical replay (the page's resend after a lost answer) changed nothing: no press
            except ValueError as e:
                return _tray_error(400, str(e))
            except Exception:
                conn.rollback()                      # never leave the write lock held on the shared connection
                raise
            conn.commit()
            return dict(tray.read(conn), changed=changed)

    @app.post("/api/tray/carry")
    def tray_carry(body: TrayCarryBody):
        """A browser's old local tray, handed over once (tray.carry)."""
        with commit_lock:
            try:
                out = tray.carry(conn, body.carry_id, body.entries, _device(body.device))
            except ValueError as e:
                return _tray_error(400, str(e))
            except Exception:
                conn.rollback()
                raise
            conn.commit()
            return dict(tray.read(conn), **out)

    def _pressed() -> None:
        """The owner's hand on Review (Review aloud, stage 3): a live aloud session counts a press and its pending
        question goes (aloud_session.pressed), inside the calling route's own write, under the commit_lock it holds, before
        its commit. Never fails the route: `pressed` undoes its own part and swallows; anything that still escapes is
        said on stderr and the route's work stands."""
        try:
            aloud_session.pressed(conn)
        except Exception as e:                       # noqa: BLE001
            print(f"factotum: Review aloud press not counted: {e}", file=sys.stderr)

    def _press_first() -> None:
        """A press counted FIRST, in a short write of its own under commit_lock (Planner's call 17), for a route whose own
        write is inside a helper that commits itself (by_hand.add, a chat create, batches.apply / undo) or that calls
        Mailbird: a voice turn in flight is dropped before the tap's effect lands. With no live session it is one indexed
        read and nothing else (no transaction is begun, so no write lock is waited for). Never fails the route."""
        with commit_lock:
            try:
                r = rows(conn, aloud_session.PRESS_READ)
                if not r or aloud_session._stale(r[0]):
                    return
                begin_write(conn)
                _pressed()
                conn.commit()
            except Exception as e:                   # noqa: BLE001: a press never fails its route
                with contextlib.suppress(Exception):
                    conn.rollback()
                print(f"factotum: Review aloud press not counted: {type(e).__name__}", file=sys.stderr)

    @app.post("/api/tray/apply")
    def tray_apply(body: TrayApplyBody):
        """Apply the tray, or `keys` of it, as one batch (tray.apply): 409 {detail, changed, tray} when a row
        was written after `seen_rev`; 400 {detail} for a row that cannot be applied (nothing written)."""
        if body.source not in ("review", "ui"):
            return JSONResponse({"detail": "source is review or ui"}, status_code=400)
        ecfg = eff_cfg()
        with chat._CREATE_LOCK, commit_lock:         # a chat create in the tray and its Create button never make two
            try:
                begin_write(conn)                    # the press rides in tray.apply's own transaction (its begin_write leaves
                _pressed()                           # this one open): committed with the batch, rolled back with a refusal
                res = tray.apply(conn, ecfg, review_queue.today(ecfg), keys=body.keys, seen_rev=body.seen_rev, source=body.source,
                                 finish=body.finish, whole_tray=body.whole_tray, cause={"applied_by": "page"})
            except tray.Stale as e:
                return _tray_error(409, str(e), changed=e.changed)
            except ValueError as e:
                return _tray_error(400, str(e))
            except Exception:
                conn.rollback()                      # tray.apply rolls back its own part; a follow-up's write is let go too
                raise
        if res.get("created"):                       # a new task is one filing may place (stage 7)
            sch = getattr(app.state, "scheduler", None)
            if sch is not None:
                sch.wake()
        return res

    @app.post("/api/review/decide")
    def review_decide_route(body: DecideBody):
        """One option on one Review item, staged by the rule: {tray, keys, removed, said, pass}. With a live pass of
        Review's day it goes through the pass (review_pass.decide: a decision on the item in front moves on, `undecide`
        puts the item in front); without one (a pass from another day is ended `another_day` first) through
        review_decide.stage, and `pass` is null. 400 refused, 404 gone, 409 answered since, each with the tray and the
        pass beside `detail`."""
        args = {k: v for k, v in (body.args or {}).items() if k not in review_decide.FROM_CHAT_ARGS}
        if body.note is not None:
            args["note"] = body.note
        ecfg = eff_cfg()
        today = review_queue.today(ecfg)
        dev = _device(body.device)
        with commit_lock:
            try:
                live = review_pass.live(conn)
                if live is not None and live["day"] != today.isoformat():
                    review_pass.end(conn, live["id"], "another_day")
                    live = None
                if live is not None:
                    out = review_pass.decide(conn, ecfg, today, live["id"], body.key, body.option, args=args, from_chat=body.from_chat,
                                             origin="page", device=dev, by=_by(dev))
                else:
                    out = review_decide.stage(conn, ecfg, body.key, body.option, args, today, origin="page", device=dev, from_chat=body.from_chat)
                if out.get("keys") or out.get("removed"):
                    _pressed()                       # something staged: a spoken turn in flight is dropped
            except (review_decide.Gone, review_pass.NoPass) as e:
                return _tray_error(404, str(e), with_pass=True)
            except (review_decide.Stale, review_pass.Ended) as e:
                return _tray_error(409, str(e), with_pass=True)
            except ValueError as e:                  # review_decide.Refused, or a row the tray refuses
                return _tray_error(400, str(e), with_pass=True)
            except Exception:
                conn.rollback()
                raise
            conn.commit()
            return dict(out, tray=tray.read(conn), **{"pass": review_pass.view(conn, ecfg, today)})

    # ---- Review as a pass on the server (spoken Review stage 2a, design §6.1-6.6) ------------------------
    # The order and one cursor every device moves (review_pass). Every write takes SQLite's write lock first
    # (db.begin_write, inside commit_lock here) and the routes roll back on any exception they do not answer.
    @app.get("/api/review/pass")
    def review_pass_read():
        """{pass: the View of the live pass of Review's day, or null}. Reads only (a pass from another day reads
        as null; the next begin ends it). Under commit_lock for one consistent snapshot."""
        ecfg = eff_cfg()
        with commit_lock:
            return {"pass": review_pass.view(conn, ecfg, review_queue.today(ecfg))}

    @app.get("/api/review/pass/now")
    def review_pass_now():
        """{pass_id, rev, state, cursor_key, tray_rev, speaking, speaking_at, last_apply, day, today, aloud, aloud_claude}: what a page following the pass compares
        (`today`, Review's day now: a page that follows across midnight lets yesterday's pass go; review 2026-11-20; `aloud`, the live
        Review aloud session or null: a page reading aloud learns it was taken over; `aloud_claude`, {seq} of its open Claude turn
        or null: a page that let a reply go reads the card's conversation again once it has ended).
        Two small reads; no lock (like /api/review/count)."""
        live = aloud_session.live(conn)
        ct = aloud_session.claude_turn(conn, live["id"]) if live else None
        return dict(review_pass.now(conn), **review_pass.now_more(conn), today=review_queue.today(cfg).isoformat(), aloud=aloud_session.public(live),
                    aloud_claude={"seq": ct["seq"]} if ct else None)

    @app.post("/api/review/pass")
    def review_pass_begin(body: PassBody):
        """Begin a pass, or resume the live one of Review's day: {pass: View}. `fresh` ends the live one first."""
        ecfg = eff_cfg()
        with commit_lock:
            try:
                v = review_pass.begin_or_resume(conn, ecfg, review_queue.today(ecfg), by=_by(_device(body.device)), fresh=body.fresh)
            except Exception:
                conn.rollback()                      # never leave the write lock held on the shared connection
                raise
            conn.commit()
            return {"pass": v}

    @app.post("/api/review/pass/{pass_id}/move")
    def review_pass_move(pass_id: int, body: MoveBody):
        """One move (review_pass.move): {moved, why?, came_round?, left?, by?, pass}. `next` and `back` carry `from`, the
        item the page shows in front; when it is not, {moved: false, why: "moved"} and nothing moves. 404 an unknown
        pass, 409 a pass that has ended or is from another day (with the live pass of today, or null), 400 a bad move."""
        ecfg = eff_cfg()
        today = review_queue.today(ecfg)
        with commit_lock:
            try:
                out = review_pass.move(conn, ecfg, today, pass_id, body.to, key=body.key, from_key=body.from_key, by=_by(_device(body.device)))
            except review_pass.NoPass as e:
                conn.rollback()
                return JSONResponse({"detail": str(e)}, status_code=404)
            except (review_pass.Ended, ValueError) as e:     # ValueError: review_decide.Refused
                conn.rollback()
                return JSONResponse({"detail": str(e), "pass": review_pass.view(conn, ecfg, today)},
                                    status_code=409 if isinstance(e, review_pass.Ended) else 400)
            except Exception:
                conn.rollback()
                raise
            if out.get("moved") is False:
                conn.rollback()                      # a move from a stale item writes nothing
            else:
                _pressed()                           # something moved: a spoken turn in flight is dropped
                conn.commit()
            return dict(out, **{"pass": review_pass.view(conn, ecfg, today)})

    @app.post("/api/review/pass/{pass_id}/group")
    def review_pass_group(pass_id: int, body: GroupBody):
        """Change a group of alike new tasks (review_pass.regroup, 2d): take one member out (it comes right after the
        group) or take the group one by one (its members in its place). {regrouped, key, pass}. 404 an unknown pass,
        409 a pass that has ended or moved meanwhile, 400 not a group of this review or a bad change, each with the pass."""
        ecfg = eff_cfg()
        today = review_queue.today(ecfg)
        with commit_lock:
            try:
                out = review_pass.regroup(conn, ecfg, today, pass_id, body.key, body.op, task_id=body.task_id, by=_by(_device(body.device)))
                _pressed()                           # the pass changed: a spoken turn in flight is dropped
            except review_pass.NoPass as e:
                conn.rollback()
                return JSONResponse({"detail": str(e)}, status_code=404)
            except (review_pass.Ended, review_decide.Stale, ValueError) as e:     # ValueError: review_decide.Refused
                conn.rollback()
                return JSONResponse({"detail": str(e), "pass": review_pass.view(conn, ecfg, today)},
                                    status_code=400 if isinstance(e, ValueError) else 409)
            except Exception:
                conn.rollback()
                raise
            conn.commit()
            return dict(out, **{"pass": review_pass.view(conn, ecfg, today)})

    # ---- Review aloud (design 2026-11-20-review-aloud): the page reads each item; the owner answers by tapping ----
    # One live session (aloud.session), the item in front as sound clips (aloud.clips) in the reading voice (speech).
    # Every write takes commit_lock and SQLite's write lock (db.begin_write, inside session) and rolls back on any
    # exception it does not answer; a NotLive is raised after that lock is taken, so its 409 comes after the rollback
    # (`_aloud_write`). The worker, a clip and an item's entry (the whole queue) are never waited on under commit_lock
    # or inside a transaction: speak touches and commits, then builds the entry and queues clips; said writes twice
    # with the entry built between (2026-11-21).
    aloud_lock = threading.Lock()                    # makes app.state.voice / clips once; never held with commit_lock

    def _voice(read_cfg=None) -> speech.Voice:
        """app.state.voice, made from Settings on first need (a test puts its own there). `read_cfg`: how Settings are read
        when it is made (the clip maker's thread passes `_own_cfg`: never the shared connection off a request, B7)."""
        with aloud_lock:
            v = getattr(app.state, "voice", None)
            if v is None:
                v = app.state.voice = speech.voice_for((read_cfg or eff_cfg)())
            return v

    def _ear() -> speech.Ear:
        """app.state.ear, the listening model's worker, made from Settings on first need (a test puts its own there). Never
        called from a GET; its warm and stop run on a thread (`_aloud_job`), its hear with no lock and no transaction."""
        with aloud_lock:
            e = getattr(app.state, "ear", None)
            if e is None:
                e = app.state.ear = speech.ear_for(eff_cfg())
            return e

    def _own_cfg() -> dict:
        """The effective config read on a connection of its own: what the assistant's thread reads (never the shared one)."""
        c = connect(db_file)
        try:
            return C.effective(cfg, get_settings(c))
        finally:
            c.close()

    def _lookups_wake() -> None:
        """The lookup worker looks now (a lookup was queued); never fails the caller."""
        lk = getattr(app.state, "lookups", None)
        if lk is None or getattr(app.state, "shutting_down", False):
            return
        try:
            lk.wake()
        except Exception as e:                       # noqa: BLE001
            print(f"factotum: the lookup worker was not woken: {type(e).__name__}", file=sys.stderr)

    def _assistant() -> aloud_assistant.Assistant:
        """app.state.assistant, Review aloud's one kept-open Claude process for a session's sentences, made on a start's or a
        sentence's first need (a test puts its own there); never from a GET. Making the object starts nothing: its process
        starts at a session's start (`warm`, with sentences on) or else at its first turn. Once the shutdown has begun
        (`app.state.shutting_down`, set under the same lock) no new one is stored: a warm job whose thread first runs after it
        gets the old one or a stopped one (`end(final=True)`), which starts nothing."""
        with aloud_lock:
            a = getattr(app.state, "assistant", None)
            if a is None:
                a = aloud_assistant.Assistant(db_file, _own_cfg, _clips, lambda: _voice_name(_own_cfg()))
                a.on_lookup = _lookups_wake                          # a turn's lookup_request queued one: the worker looks now
                if getattr(app.state, "shutting_down", False):
                    a.end("restart", final=True)
                else:
                    app.state.assistant = a
            return a

    def _assistant_end(why: str, keep: int | None = None, only: int | None = None) -> None:
        """The assistant's process ends on a thread (`_aloud_job`), never on the request thread; nothing is made. `keep`: a
        start's new session, whose process (should one start before this runs) is left alone; `only`: a stop's session, the
        only one whose process it ends (B7: a newer session's is never taken by a stop that runs late)."""
        a = getattr(app.state, "assistant", None)
        if a is not None:
            _aloud_job(lambda: a.end(why, keep=keep, only=only))

    def _worker_failed(e: Exception) -> bool:
        """The reading voice itself failed (it could not start, hung or died), not one request it refused."""
        return isinstance(e, speech.SpeechError) and not isinstance(e, speech.Refused)

    def _clips() -> aloud_clips.Clips:
        with aloud_lock:
            c = getattr(app.state, "clips", None)
            if c is None:
                c = app.state.clips = aloud_clips.Clips(
                    lambda text, name, fmt: _voice(_own_cfg).speak(text, name, fmt=fmt), is_fatal=_worker_failed,
                    fmt=lambda: speech.clip_format(_own_cfg()))
            return c

    def _aloud_job(fn) -> None:
        """`fn` on a daemon thread after the answer's commit (a warm, a stop); its failure is the voice's last_error."""
        def go():
            try:
                fn()
            except speech.SpeechError:
                pass
        t = threading.Thread(target=go, daemon=True, name="aloud-job")
        app.state.aloud_jobs = [j for j in app.state.aloud_jobs if j.is_alive()] + [t]
        t.start()

    def _voice_name(ecfg: dict) -> str:
        return str(C.value(ecfg, "speech.voice"))

    def _not_live(e: aloud_session.NotLive) -> JSONResponse:
        """409 for a session that is not the live one. `_aloud_write` has rolled back already (touch took the write lock
        before it refused); a rollback here, outside commit_lock, could throw away another request's transaction."""
        return JSONResponse({"detail": str(e), "why": e.why, "live": aloud_session.public(e.live)}, status_code=409)

    @contextlib.contextmanager
    def _aloud_write():
        """One short write of Review aloud's on the shared connection: commit_lock, then commit, or a rollback on any
        exception (re-raised). Never wrapped round an entry build, the worker or a clip (2026-11-21)."""
        with commit_lock:
            try:
                yield
            except BaseException:
                conn.rollback()
                raise
            conn.commit()

    def _clip_list(pairs: list[tuple[str, str]], name: str) -> list[dict]:
        ids = _clips().request([t for _, t in pairs], name)
        return [{"id": i, "part": p, "text": t} for i, (p, t) in zip(ids, pairs)]

    # ---- the assistant, stage 2: what was said under which token, the page token, the reads ------------------------
    # What the server said to the live session's page, by the token a clip was tagged with: the keys of a list page and
    # whether a focus line was said. A heard report counts only keys the server said on a page of that token (keys the page
    # invents are not marked read); the newest session alone is kept, SAID_TOKENS_KEPT tokens of it. Under aloud_lock.
    def _note_said(session_id: int, token, *, keys=(), focus: bool = False) -> None:
        if not aloud_assist.is_token(token):
            return
        with aloud_lock:
            st = app.state.aloud_said
            if st.get("sid") != session_id:
                st = app.state.aloud_said = {"sid": session_id, "tokens": collections.OrderedDict()}
            rec = st["tokens"].setdefault(token, {"keys": set(), "focus": False})
            st["tokens"].move_to_end(token)
            rec["keys"].update(k for k in list(keys or ())[:walk.MAX_ITEMS] if isinstance(k, str))
            rec["focus"] = rec["focus"] or bool(focus)
            while len(st["tokens"]) > SAID_TOKENS_KEPT:
                st["tokens"].popitem(last=False)

    def _forget_said(session_id: int | None = None) -> None:
        """The record goes with its session: at a start (a new session, a takeover) and at a stop (`session_id`: only that
        session's record; None: whatever is kept)."""
        with aloud_lock:
            if session_id is None or app.state.aloud_said.get("sid") == session_id:
                app.state.aloud_said = {}

    def _note_card(session_id: int, card_id) -> None:
        """A card's sentence was said to this session's page in clips tagged {card: id} (stage 3): what `POST /api/cards/{id}/heard`
        is judged by, as `_said_under` judges /api/assistant/heard. The newest SAID_TOKENS_KEPT cards of the live session."""
        if type(card_id) is not int:
            return
        with aloud_lock:
            st = app.state.aloud_said
            if st.get("sid") != session_id:
                st = app.state.aloud_said = {"sid": session_id, "tokens": collections.OrderedDict()}
            cs = st.setdefault("cards", collections.OrderedDict())
            cs[card_id] = True
            cs.move_to_end(card_id)
            while len(cs) > SAID_TOKENS_KEPT:
                cs.popitem(last=False)

    def _card_said_here(session_id: int, card_id: int) -> bool:
        with aloud_lock:
            st = app.state.aloud_said
            return st.get("sid") == session_id and card_id in (st.get("cards") or {})

    def _said_under(session_id: int, token) -> dict | None:
        with aloud_lock:
            st = app.state.aloud_said
            rec = st["tokens"].get(token) if st.get("sid") == session_id else None
            return {"keys": set(rec["keys"]), "focus": rec["focus"]} if rec else None

    def _read_conn():
        """A connection of the route's own on which nothing can be written (`query_only`): committed state only, never
        another request's half-written transaction on the shared one, so a read takes no lock."""
        c = connect(db_file)
        c.execute("PRAGMA query_only = ON")
        return c

    def _counted_signals(t: dict, task_id: int) -> None:
        """Task stats 1b, Task 6: `t["tags"]["counted"]`, the opened task's counted signals (`stats.COUNTED_SIGNALS` keys, in
        that order) from ONE `stats.read` + `stats.facts` on a `query_only` connection of its own (the commitment rules need
        the whole record: 21 SELECTs). Any failure leaves the key out; a task the record does not hold has none."""
        try:
            rc = _read_conn()
            try:
                cfg_now = eff_cfg()
                f = stats_engine.facts(stats_engine.read(rc, cfg_now), cfg_now, definitions.today(cfg_now)).get(int(task_id))
            finally:
                rc.close()
            if f is not None and isinstance(t.get("tags"), dict):
                t["tags"]["counted"] = [k for k in f.get("counted_signals") or () if k in stats_engine.COUNTED_SIGNALS]
        except Exception as e:                                   # noqa: BLE001  (the payload stands without them)
            print(f"counted signals: {type(e).__name__}", file=sys.stderr)

    def _holds(row: dict | None, page_token) -> bool:
        """The page sent the token the start handed it: its hash is the row's (a constant-time compare of the hashes)."""
        stored = (row or {}).get("page_token_hash")
        if not isinstance(page_token, str) or not page_token or len(page_token) > 200 or not isinstance(stored, str) or not stored:
            return False
        return hmac.compare_digest(_token_hash(page_token), stored)

    def _row_of(c, session_id: int) -> dict | None:
        r = rows(c, "SELECT * FROM aloud_sessions WHERE id = ?", (session_id,))
        return r[0] if r else None

    def _walk_of(c, walk_id) -> dict | None:
        r = rows(c, "SELECT * FROM walks WHERE id = ?", (walk_id,)) if walk_id is not None else []
        return r[0] if r else None

    def _focus_line(c, ecfg: dict, today, cur: dict | None) -> list[tuple[str, str]]:
        """The focus task's line as clips' parts (`views.say_task`, the server's words), or []."""
        if not cur or cur.get("task_id") is None:
            return []
        line = views.say_task(c, ecfg, cur["task_id"], today=today)
        return aloud_clips.reply_parts([line["say"]]) if line["say"] else []

    def _focus_clips(session_id: int, c, ecfg: dict, today, cur: dict | None) -> list[dict]:
        """The focus line's clips, each tagged {focus: token}, the token noted as said to this session's page."""
        pairs = _focus_line(c, ecfg, today, cur)
        if not pairs:
            return []
        _note_said(session_id, cur["token"], keys=[cur["key"]], focus=True)
        return [dict(x, focus=cur["token"]) for x in _clip_list(pairs, _voice_name(ecfg))]

    def _focus_public(c, cur: dict | None) -> dict | None:
        """What a remote page or a poll may see of the focus: {id, name, n, said_here}; never a token."""
        if not cur:
            return None
        r = c.execute("SELECT name FROM tasks WHERE id = ?", (cur["task_id"],)).fetchone() if cur.get("task_id") is not None else None
        return {"id": cur["task_id"], "name": r[0] if r else None, "n": cur["n"], "said_here": bool(cur["heard"])}

    def _h(v) -> str:
        return hashlib.sha256(json.dumps(v, default=str).encode()).hexdigest()[:12]

    def _revs(c, row: dict, cur: dict | None) -> dict:
        """One opaque revision each for the strip, the walk and the focus (`cards` 0 until stage 3): a page that polls sees
        what moved without fetching it. Hashes, so no token is ever read from them. Three small reads."""
        sid = row["id"]
        strip = c.execute("SELECT seq, how, what, length(said) FROM aloud_turns WHERE session_id = ? AND how NOT IN ('hearing', 'noise') "
                          "ORDER BY seq DESC LIMIT 4", (sid,)).fetchall()
        ids = [x for x in (row.get("walk_id"), row.get("list_walk_id"), row.get("pending_walk_id")) if x is not None]
        ws = c.execute(f"SELECT id, rev, cursor_rev, ended_at IS NOT NULL FROM walks WHERE id IN ({','.join('?' * len(ids))}) ORDER BY id",
                       ids).fetchall() if ids else []
        out = {"strip": _h([tuple(x) for x in strip]),
               "walk": _h([row.get("mode"), row.get("walk_id"), row.get("list_walk_id"), row.get("pending_walk_id"),
                           [tuple(x) for x in ws], tray.rev(c)]),
               "focus": _h([cur["token"], bool(cur["heard"])] if cur else None), "cards": _cards_rev(c, row)}
        lk = c.execute("SELECT id, state, card_id FROM lookups WHERE session_id = ? ORDER BY id DESC LIMIT 5", (sid,)).fetchall()
        if lk:                                       # stage 4: present once the session has a lookup (a session with none reads as before)
            out["lookups"] = _h([tuple(x) for x in lk])
        return out

    def _cards_rev(c, row: dict | None) -> str | int:
        """The holding place's revision (stage 3): 0 with no card at all, else a hash of (count, newest id, highest rev, how
        many accepted cards' batches were undone: History's undo makes a card wait again without a write to it) and the card
        just said. One statement."""
        r = c.execute("SELECT COUNT(*), MAX(id), MAX(rev), (SELECT COUNT(*) FROM cards k JOIN batches b ON b.id = k.batch_id "
                      "WHERE b.undone_at IS NOT NULL) FROM cards").fetchone()
        if not r or not r[0]:
            return 0
        return _h([tuple(r), (row or {}).get("card_said_json")])

    def _card_said_rec(row: dict | None) -> dict | None:
        """The session's `card_said_json` ({id, seq, say}), or None."""
        try:
            v = json.loads((row or {}).get("card_said_json") or "null")
        except ValueError:
            return None
        return v if isinstance(v, dict) and type(v.get("id")) is int else None

    def _card_just(row: dict | None) -> int | None:
        """The id of the card the session said last (`card_said_json`), or None."""
        v = _card_said_rec(row)
        return v["id"] if v else None

    def _walk_head(row: dict, cur: dict | None) -> dict | None:
        """The say answer's `walk`: the current walk's id and kind, the focus's place, the working and pending lists' ids
        (GET /api/assistant/walk has their rows). None in Review mode with no list kept."""
        if not row.get("walks_open"):
            return None
        return {"id": row.get("walk_id"), "kind": cur["kind"] if cur else None, "cursor_n": cur["n"] if cur else None,
                "working": row.get("list_walk_id"), "pending": row.get("pending_walk_id")}

    def _question_shown(c, session_id: int, q) -> dict | None:
        """`_question_out`, and for a choice ("Which one, A or B?", no Yes / No) the names marked as others' words
        (`from_others`, read from the stored question; ["names"] when it cannot be read)."""
        out = _question_out(q)
        if out is not None and out.get("kind") == "lookup":          # stage 4: a lookup's question may hold others' words
            out["from_others"] = ["question"]
        if out is not None and out.get("kind") == "choice":
            stored = aloud_session.question(c, session_id) if c is not None else None
            fo = stored.get("from_others") if isinstance(stored, dict) and stored.get("seq") == out.get("seq") else None
            out["from_others"] = list(fo) if isinstance(fo, list) else ["names"]
        return out

    @app.get("/api/aloud")
    def aloud_state():
        """{enabled, ready, why, error, voice, live, listen, listen_why, ear_error, sentences, sentences_why, tune}: `ready` and `why` are static (the switch
        and what is installed: `why` is what keeps Review aloud from running, else null); `error` is the reading voice's
        newest worker-level failure, else (S5) the one sentence saying MP3 could not be made and clips go as WAV
        (`clips.MP3_FELL_BACK`, the newest such failure, never one per clip), else null (2026-11-21: it no longer hides the
        start button, and a start, which warms the worker, is the retry). `listen` and `listen_why` are static too (`session.listen_ready`: listening switched on
        and the listening model installed); `ear_error` is the listening model's newest worker-level failure. `sentences` is
        the switch review.aloud.sentences (what a short answer does not cover goes to Claude), `sentences_why` the sentence
        Settings shows when Claude cannot run on this machine today (`runner.unavailable_today`: missing, signed out), else
        null. `tune` is the file-only pauses and thresholds of listening (`aloud.tune.page`). `assist` (the assistant, stage 2):
        whether a start may name mode assist (assistant.enabled on and Review aloud ready), static as `ready` is; `assist_why`
        the sentence why not (the switch off first, then Review aloud's own `why`), else null. Reads only; starts no worker,
        makes none, and starts or makes no assistant."""
        ecfg = eff_cfg()
        v, e = getattr(app.state, "voice", None), getattr(app.state, "ear", None)
        cl = getattr(app.state, "clips", None)
        why, lwhy = aloud_session.ready(ecfg), aloud_session.listen_ready(ecfg)
        assist_on = C.value(ecfg, "assistant.enabled") is True
        return {"enabled": C.value(ecfg, "review.aloud.enabled") is True, "ready": why is None, "why": why,
                "error": (v.last_error if v is not None else None) or getattr(cl, "mp3_error", None), "voice": _voice_name(ecfg), "live": aloud_session.public(aloud_session.live(conn)),
                "listen": lwhy is None, "listen_why": lwhy, "ear_error": e.last_error if e is not None else None,
                "sentences": C.value(ecfg, "review.aloud.sentences") is True, "sentences_why": _sentences_why(),
                "tune": aloud_tune.page(ecfg), "assist": assist_on and why is None, "assist_why": ASSIST_OFF if not assist_on else why}

    @app.get("/api/voice/guide")
    def voice_guide():
        """The voice guide (stage 5, Task 7): `aloud.guide.reference` for the effective config, with the live session's
        mode ("review" for a session in Review mode or started Review-only, "assist" for one in Assist mode, else null)
        and which voice features are switched on. Reads only, on a `query_only` connection of its own, never under
        commit_lock: no press, no stamp, no row; answers with no live session too."""
        ecfg = eff_cfg()
        c = _read_conn()
        try:
            live = aloud_session.live(c)
            mode = None
            if live is not None:
                r = c.execute("SELECT mode, assist_ok FROM aloud_sessions WHERE id = ?", (live["id"],)).fetchone()
                mode = "assist" if r is not None and r[0] == "assist" and r[1] else "review"
            try:
                from . import sources as voice_sources
                labels = sorted({e["label"] for e in voice_sources._offered(c, ecfg).values()})
            except Exception:                            # noqa: BLE001: no sources named is no sources, never no guide
                labels = []
        finally:
            c.close()
        on = {"review_aloud": C.value(ecfg, "review.aloud.enabled") is True, "listen": C.value(ecfg, "review.aloud.listen") is True,
              "assist": C.value(ecfg, "assistant.enabled") is True, "sentences": C.value(ecfg, "review.aloud.sentences") is True,
              "web": C.value(ecfg, "assistant.web.enabled") is True, "sources": labels, "handoff": C.value(ecfg, "handoff.enabled") is True}
        return aloud_guide.reference(ecfg, mode=mode, on=on)

    def _sentences_why() -> str | None:
        cause = claude_runner.unavailable_today(conn, date.today())       # the day Settings reads it for
        name = aloud_assistant.UNAVAILABLE.get(cause) if isinstance(cause, str) else None
        return aloud_assistant.SAID[name] if name else None

    @app.post("/api/aloud/start")
    def aloud_start(body: AloudStartBody):
        """This device reads Review aloud now: {session, took_over, voice}. A live session elsewhere is taken over. 400
        {detail} when Review aloud is off or speech is missing. The worker is warmed on a thread after the commit, and the
        listening model too when listening is ready (made on that thread on first need). With sentences on and Claude not
        found unable to run here today, the assistant's process is started on a thread too (`Assistant.warm`: nothing is
        written to it and it writes no `runs` row; not measured to be free: at most a fraction of a cent a session; the first
        sentence no longer pays the process start). The keeper is begun:
        it keeps the speech workers loaded while the session is live and recently active (`aloud.keep`).

        The assistant, stage 2: a body that names no `mode` (today's page) is today's start exactly, Review only for the
        session's life (`assist_ok` 0), and its answer has today's keys. With `mode` (review | assist, a stage-2 page) and
        assistant.enabled on, the session may leave Review (`assist_ok` 1) and the answer carries `page_token`, a fresh random
        token for this page alone, ONCE (the row keeps only its SHA-256; a takeover makes a new one, so the old page's is
        dead); with the switch off, mode assist is refused (400 ASSIST_OFF) and mode review is a Review-only start whose
        `page_token` is null. `task_id` (mode assist): that task brought into focus (`focus.open_one`, how opened) in the
        start's write, its line answered as `clips` tagged {focus: token} with its `status`."""
        ecfg = eff_cfg()
        why = aloud_session.ready(ecfg)
        if why:
            return JSONResponse({"detail": why}, status_code=400)
        mode = body.mode
        if mode is not None and mode not in aloud_session.MODES:
            return JSONResponse({"detail": START_MODE}, status_code=400)
        if body.task_id is not None and (mode != "assist" or not 1 <= body.task_id < 2 ** 63):
            return JSONResponse({"detail": START_TASK}, status_code=400)
        if body.tab is not None and body.tab not in PAGE_TABS:
            return JSONResponse({"detail": START_TAB}, status_code=400)
        named = mode is not None
        if named and C.value(ecfg, "assistant.enabled") is not True:
            if mode == "assist":
                return JSONResponse({"detail": ASSIST_OFF}, status_code=400)
            mode = None                              # Review aloud from a stage-2 page with the switch off: Review only
        page_token = secrets.token_urlsafe(32) if mode is not None else None
        opened = None
        today = review_queue.today(ecfg)
        with commit_lock:
            try:
                s, took = aloud_session.start(conn, _device(body.device), mode=mode,
                                              page_token_hash=_token_hash(page_token) if page_token else None)
                if body.task_id is not None:
                    opened = aloud_focus.open_one(conn, ecfg, today, s["id"], body.task_id, how="opened", by="page")
            except Exception:
                conn.rollback()
                raise
            conn.commit()
        _assistant_end("taken_over" if took else "new session", keep=s["id"])     # a session's process is its own: never carried into the next
        _forget_said()                               # what was said to an older session's page names nothing of this one
        v = _voice()
        _aloud_job(v.warm)
        if aloud_session.listen_ready(ecfg) is None:
            _aloud_job(lambda: _ear().warm())
        if C.value(ecfg, "review.aloud.sentences") is True and claude_runner.unavailable_today(conn, date.today()) is None:
            sid = s["id"]
            _aloud_job(lambda: _assistant().warm(sid))
        app.state.keeper.begin()
        out = {"session": aloud_session.public(s), "took_over": aloud_session.public(took), "voice": _voice_name(ecfg)}
        if named:
            out["page_token"] = page_token
        if opened is not None:
            c = _read_conn()
            try:
                cur = aloud_focus.current(c, ecfg, today, s["id"]) if opened["status"] == "ok" else None
                out.update(status=opened["status"], into=opened["into"], focus=cur, clips=_focus_clips(s["id"], c, ecfg, today, cur))
            finally:
                c.close()
        return out

    @app.post("/api/aloud/stop")
    def aloud_stop(body: AloudStopBody):
        """The page stops reading: {ended}. `why` is stopped, left or closed (400 otherwise). With nothing live after it,
        the reading voice and the listening model are stopped on a thread (a stop waits behind a call in flight)."""
        if body.why not in aloud_session.PAGE_WHY:
            return JSONResponse({"detail": f"why is one of {', '.join(aloud_session.PAGE_WHY)}"}, status_code=400)
        with commit_lock:
            try:
                ended = aloud_session.stop(conn, body.session_id, body.why)
            except Exception:
                conn.rollback()
                raise
            conn.commit()
            nothing_live = aloud_session.live(conn) is None
        _forget_said(body.session_id)
        v, c = getattr(app.state, "voice", None), getattr(app.state, "clips", None)
        if nothing_live and c is not None:
            c.clear_queue()                          # clips made ahead would start the worker again after the stop
        if nothing_live and v is not None:
            _aloud_job(v.stop)
        e = getattr(app.state, "ear", None)
        if nothing_live and e is not None:
            _aloud_job(e.stop)
        if nothing_live:
            _assistant_end(body.why, only=body.session_id)
        return {"ended": ended}

    @app.post("/api/aloud/speak")
    def aloud_speak(body: AloudSpeakBody):
        """The clips of one item of the live pass (`key`), or of one fixed sentence (`say`, a name in session.SAID, or `end`:
        the ending, `turns.ending`, read on a connection of its own):
        {key, clips: [{id, part, text}]} in the order they are said; each clip is fetched from /api/aloud/audio/{id}.
        409 {detail, why, live} when the session is not the live one (taken over, stopped, idle, a restart); 404 a key the
        pass does not hold; 400 otherwise."""
        if (body.key is None) == (body.say is None):
            return JSONResponse({"detail": "send key or say, one of them"}, status_code=400)
        assist_say = body.say in ("focus", "page")   # the assistant, stage 2: the focus's line, a page of the list
        if body.say is not None and not assist_say and body.say not in aloud_session.SAID and body.say != "end":
            return JSONResponse({"detail": f"say is one of {', '.join(aloud_session.SAID)}, end"}, status_code=400)
        if body.start is not None and (body.say != "page" or not 0 <= body.start <= walk.MAX_ITEMS):
            return JSONResponse({"detail": "start goes with say page, 0 to the list's length"}, status_code=400)
        ecfg = eff_cfg()
        why = aloud_session.ready(ecfg)
        if why:
            return JSONResponse({"detail": why}, status_code=400)
        today = review_queue.today(ecfg)
        try:
            with _aloud_write():
                aloud_session.touch(conn, body.session_id)   # the session did something, the key known or not
        except aloud_session.NotLive as nl:
            return _not_live(nl)
        _ear_touch()
        if assist_say:
            return _speak_assist(body, ecfg, today)
        e = review_pass.entry(conn, ecfg, today, body.key) if body.key is not None else None   # reads; no transaction, no lock
        if body.key is not None and e is None:
            return JSONResponse({"detail": "Review does not hold that item now."}, status_code=404)
        if body.say == "end":                        # the ending (Ruling 10): what is staged and how to apply it; asks nothing, stores nothing
            pairs = [("said", aloud_turns.ending(db_file, ecfg, today))]
        else:
            pairs = aloud_clips.parts(e) if body.say is None else [("said", aloud_session.SAID[body.say])]
        return {"key": body.key, "clips": _clip_list(pairs, _voice_name(ecfg))}

    def _speak_assist(body: AloudSpeakBody, ecfg: dict, today):
        """speak's `say: focus` (the focus task's line, clips tagged {focus: token}) and `say: page` (a page of the list being
        read: the pending list while one is, else the working list; from `start`; clips tagged {row: the first row's number,
        list: {walk_id, keys_said, next_start, token}}), built after the touch's commit on a connection of the route's own.
        400 SPEAK_REVIEW for a session in Review mode (Review's own speak bodies are unchanged); nothing to say: no clips."""
        c = _read_conn()
        try:
            row = _row_of(c, body.session_id)
            if row is None or not row["assist_ok"] or row["mode"] != "assist":
                return JSONResponse({"detail": SPEAK_REVIEW}, status_code=400)
            if body.say == "focus":
                cur = aloud_focus.current(c, ecfg, today, body.session_id)
                return {"say": "focus", "focus": cur, "clips": _focus_clips(body.session_id, c, ecfg, today, cur)}
            wid = row["pending_walk_id"] if row["pending_walk_id"] is not None else row["list_walk_id"]
            w = _walk_of(c, wid)
            if w is None or w["ended_at"] or w["kind"] != "list":
                return {"say": "page", "list": None, "clips": []}
            snap = walk.snapshot(c, ecfg, today, wid)
            page = views.say_page(c, ecfg, snap, start=body.start or 0, today=today)
            lst = {"walk_id": wid, "keys_said": page["keys_said"], "next_start": page["next_start"], "token": aloud_focus.token(w)}
            return {"say": "page", "list": lst, "clips": _list_clips(body.session_id, snap, lst, aloud_clips.reply_parts([page["say"]]), ecfg)}
        finally:
            c.close()

    def _list_clips(session_id: int, snap: dict, lst: dict, pairs, ecfg: dict) -> list[dict]:
        """A list page's clips, each tagged {row, list}: `row` the number of the first row said (its place in the walk's
        stored order, which never moves), `list` the page as said; its keys noted as said under its token."""
        if not pairs:
            return []
        first = lst["keys_said"][0] if lst.get("keys_said") else None
        n = next((it["n"] for it in snap.get("items") or [] if it["key"] == first), None) if first else None
        _note_said(session_id, lst.get("token"), keys=lst.get("keys_said") or ())
        return [dict(x, row=n, list=lst) for x in _clip_list(pairs, _voice_name(ecfg))]

    @app.get("/api/aloud/audio/{clip_id}")
    def aloud_audio(clip_id: str):
        """One clip's audio once it is made (waits up to 30 s; never under a lock of the API's), as the type it was made in
        (`speech.clip_format`: WAV, or MP3; a clip whose MP3 could not be made is WAV, S5). 404 an id the store does not
        hold, 503 {detail} when it could not be made or was not made in time."""
        def no(status: int, words: str) -> JSONResponse:
            return JSONResponse({"detail": words}, status_code=status, headers={"Cache-Control": "no-store"})
        if not re.fullmatch(r"[0-9a-f]{24}", clip_id):
            return no(404, "no such clip")
        try:
            clips = _clips()
            wav = clips.get(clip_id, CLIP_WAIT_S)
            kind = aloud_clips.CLIP_TYPES[clips.fmt_of(clip_id)]
        except KeyError:
            return no(404, "no such clip")
        except aloud_clips.ClipFailed as e:
            return no(503, str(e))
        except TimeoutError:
            return no(503, f"The reading voice did not make this sentence in {CLIP_WAIT_S:g} s.")
        return Response(content=wav, media_type=kind, headers={"Cache-Control": "no-store"})

    @app.post("/api/aloud/said")
    def aloud_said(body: AloudSaidBody):
        """The page read `key` out (heard to the end, or cut short by a press on that card): {said}, false when the pass
        does not hold it. 409 {detail, why, live} as speak."""
        ecfg = eff_cfg()
        try:                                         # two short writes, the entry built between them with no lock held
            said = aloud_session.said(conn, ecfg, review_queue.today(ecfg), body.session_id, body.key, write=_aloud_write)
        except aloud_session.NotLive as nl:
            return _not_live(nl)
        _ear_touch()
        return {"said": said}                        # false has still touched the session

    def _turn_failed(session_id: int, seq: int, what: str) -> None:
        """A turn the route could not hand to `turns.take` (the ear failed or refused), or one `take` left `hearing`,
        recorded as failed on a connection of its own (never the shared one). Best effort."""
        w = None
        try:
            w = connect(db_file)
            r = w.execute("SELECT how FROM aloud_turns WHERE session_id = ? AND seq = ?", (session_id, seq)).fetchone()
            if r is not None and r[0] == "hearing":
                aloud_session.close_turn(w, session_id, seq, how="failed", what=what)
            w.commit()
        except Exception as x:                       # noqa: BLE001
            print(f"factotum: Review aloud turn not recorded: {type(x).__name__}", file=sys.stderr)
            if w is not None:
                with contextlib.suppress(Exception):
                    w.rollback()
        finally:
            if w is not None:
                with contextlib.suppress(Exception):
                    w.close()

    def _overtaken(session_id: int, seq: int, presses: int) -> str | None:
        """Before the ear is asked (a cheap read, no lock, no transaction): `newer` when a later turn was opened, `pressed`
        when a press was counted since this turn opened, else None (the guard checks again inside every write). Read on a
        connection of its own, opened and closed here: committed state only, never a press another request on the shared
        connection has written and may still roll back (a refused Apply; ruling 28, item 5)."""
        r = None
        try:
            c = connect(db_file)
            try:
                r = c.execute("SELECT turn_seq, presses FROM aloud_sessions WHERE id = ?", (session_id,)).fetchone()
            finally:
                c.close()
        except Exception:                            # noqa: BLE001 - the guard decides later
            return None
        if r is None:
            return None
        return "newer" if r[0] != seq else "pressed" if r[1] != presses else None

    def _turn_dropped(session_id: int, seq: int, why: str) -> None:
        """A turn dropped before it was heard, recorded on a connection of its own (never the shared one). Best effort."""
        w = None
        try:
            w = connect(db_file)
            aloud_session.close_turn(w, session_id, seq, how="dropped", what=why)
            w.commit()
        except Exception as x:                       # noqa: BLE001
            print(f"factotum: Review aloud turn not recorded: {type(x).__name__}", file=sys.stderr)
            if w is not None:
                with contextlib.suppress(Exception):
                    w.rollback()
        finally:
            if w is not None:
                with contextlib.suppress(Exception):
                    w.close()

    def _ear_touch() -> None:
        """A live session is in use: the listening model's idle clock starts again (it is not unloaded mid-session). Only an
        ear already made, never under a lock of the API's; nothing is started."""
        e = getattr(app.state, "ear", None)
        if e is not None and hasattr(e, "touch"):
            try:
                e.touch()
            except Exception:                        # noqa: BLE001 - a nicety
                pass

    def _say_mark():
        """What a failed turn may have changed: the tray's revision, the pass and its revision, the newest batch. Reads only;
        None when it cannot be read (then a failure says something may have changed)."""
        try:
            n = review_pass.now(conn)
            return (n["tray_rev"], n["pass_id"], n["rev"], conn.execute("SELECT MAX(id) FROM batches").fetchone()[0])
        except Exception:                            # noqa: BLE001
            return None

    def _question_out(q) -> dict | None:
        """A question as the page may see it: only {seq, ask, kind}; its token and arguments stay on the session row."""
        return {"seq": q.get("seq"), "ask": q.get("ask"), "kind": q.get("kind")} if isinstance(q, dict) else None

    def _say_out(seq: int, out: dict, reply: list, claude: dict | None = None) -> dict:
        """The answer of a turn: every key on every path, so the page never guesses. The question is only {seq, ask, kind}
        (kind `day` is answered by a day, not by Yes / No). `claude` is {seq} when the words went to Claude (the reply then
        comes through GET /api/aloud/reply), else null."""
        return {"turn": {"seq": seq, "how": out.get("how"), "what": out.get("what"), "heard": out.get("heard")},
                "reply": reply, "question": _question_out(out.get("question")),
                "reread": bool(out.get("reread")), "pause": bool(out.get("pause")), "stop": bool(out.get("stop")),
                "applied": out.get("applied"), "tray": out.get("tray"), "pass": out.get("pass"), "claude": claude}

    def _open_claude(session_id: int) -> tuple[int | None, bool]:
        """(the seq of the open Claude turn or None, whether the owner has pressed since it opened: its presses are not the
        session's now). Committed state, read on a connection of its own (Ruling 16)."""
        c = connect(db_file)
        try:
            ct = aloud_session.claude_turn(c, session_id)
            r = c.execute("SELECT presses FROM aloud_sessions WHERE id = ?", (session_id,)).fetchone()
        finally:
            c.close()
        if ct is None:
            return None, False
        return ct["seq"], r is not None and ct["presses"] != r[0]

    def _told(session_id: int) -> bool:
        """core.turn's `told`: whether this session was told why its sentences cannot go to Claude, marking it told; only the
        live session is ever kept (B5), as the route kept it before core.turn."""
        with aloud_lock:
            was = session_id in app.state.aloud_told
            app.state.aloud_told = {session_id}
            return was

    class _LazyAssistant:
        """`app.state.assistant` made only when core.turn first asks it something (a sentence's `why_not`, `begin`, ...), as
        the route made it before: a turn the fast path answers makes no assistant."""
        def __getattr__(self, name):
            return getattr(_assistant(), name)

    def _with(answer: dict, extra: dict | None) -> dict:
        """A say's answer with a stage-2 page's extras (None: a Review-only session, today's answer key for key): `mode` (the
        row's mode after the turn: "review" | "assist"), `walk`, `focus`, `revs`; a choice question's `from_others`."""
        if extra is not None:
            answer.update(mode=extra["row"]["mode"], walk=extra["walk"], focus=extra["focus"], revs=extra["revs"])
            if extra.get("lookup") is not None:              # stage 4: the session's newest lookup, once it has one
                answer["lookup"] = extra["lookup"]
            if answer.get("question") is not None:
                answer["question"] = extra["question"] if extra.get("question") is not None else answer["question"]
        return answer

    def _assist_extras(session_id: int, ecfg: dict, today, to) -> dict | None:
        """What a stage-2 page reads beside a turn's answer (a session that may leave Review, `assist_ok` 1): `walk`
        (`_walk_head`), `focus` (`focus.current` after the turn: the token the page names as its front), `revs`, and a choice
        question with its `from_others`. None for a Review-only session, whose answer stays today's. Reads on a connection
        of the route's own, after the turn."""
        c = _read_conn()
        try:
            row = _row_of(c, session_id)
            if row is None or not row["assist_ok"]:
                return None
            cur = aloud_focus.current(c, ecfg, today, session_id) if row["mode"] == "assist" else None
            return {"walk": _walk_head(row, cur), "focus": cur, "revs": _revs(c, row, cur), "row": row,
                    "question": _question_shown(c, session_id, to.question if to is not None else None),
                    "lookup": outside.newest(c, session_id)}
        finally:
            c.close()

    def _tag_reply(session_id: int, ecfg: dict, today, to, clips: list[dict], extra: dict) -> list[dict]:
        """`_tag_focus` (a list page, a focus line, an added task), then the clips of a card's sentence said THIS turn (the
        session's `card_said_json` names this seq: "what's waiting", a card said again before it was heard) each {card: id} in
        place of any other tag, the card noted as said to this page (`_note_card`); a turn that said no card tags none."""
        clips = _tag_focus(session_id, ecfg, today, to, clips, extra)
        said = _card_said_rec(extra["row"])
        if not said or said.get("seq") != to.turn.get("seq"):
            return clips
        c = _read_conn()
        try:
            card = cards.get(c, said["id"])
            if card is None or card["state"] != "waiting":
                return clips
            if card["kind"] == "finding":          # stage 4: a finding's sentences are outside.say_card's, with the hint or without
                words = outside.say_card(c, ecfg, card, hint=True) + outside.say_card(c, ecfg, card, hint=False)
            else:
                words = [aloud_assist.card_words(card, said.get("say"))]
        finally:
            c.close()
        mine = {t for _, t in aloud_clips.reply_parts(words)}
        out = [{"id": x["id"], "part": x["part"], "text": x["text"], "card": card["id"]} if x["text"] in mine else x for x in clips]
        if any("card" in x for x in out):
            _note_card(session_id, card["id"])
        return out

    def _tag_focus(session_id: int, ecfg: dict, today, to, clips: list[dict], extra: dict) -> list[dict]:
        """An Assist-mode reply's clips tagged for the page's heard report: a list page said this turn (`to.list`: the reply
        IS that page) each {row, list}; else the clips of a reply text that says the focus task's line, {focus: token}. The
        tokens noted as said to this session's page. Nothing in Review mode."""
        if extra["row"]["mode"] != "assist":
            return clips
        c = _read_conn()
        try:
            if to.list and to.list.get("walk_id") is not None:
                lst = dict(to.list)
                if not aloud_assist.is_token(lst.get("token")):
                    w = _walk_of(c, lst["walk_id"])
                    lst["token"] = aloud_focus.token(w) if w is not None else None
                snap = walk.snapshot(c, ecfg, today, lst["walk_id"]) if _walk_of(c, lst["walk_id"]) is not None else {"items": []}
                first = lst["keys_said"][0] if lst.get("keys_said") else None
                n = next((it["n"] for it in snap.get("items") or [] if it["key"] == first), None) if first else None
                _note_said(session_id, lst.get("token"), keys=lst.get("keys_said") or ())
                return [dict(x, row=n, list=lst) for x in clips]
            cur = extra["focus"]
            made = c.execute("SELECT 1 FROM tasks WHERE id = ? AND source_key = ?", (cur["task_id"], f"add:voice-{session_id}-{to.turn.get('seq')}")).fetchone() \
                if cur and cur.get("how") == "added" and to.turn.get("what") == "added" else None
            if made is not None:
                # stage 3: the task THIS turn added by voice is the focus, and its read-back ("Added. …") is its line as said here
                _note_said(session_id, cur["token"], keys=[cur["key"]], focus=True)
                return [dict(x, focus=cur["token"]) for x in clips]
            line = _focus_line(c, ecfg, today, cur)
            if not line:
                return clips
            mine = {t for _, t in line}
            if not any(x["text"] in mine for x in clips):
                return clips
            _note_said(session_id, cur["token"], keys=[cur["key"]], focus=True)
            return [dict(x, focus=cur["token"]) if x["text"] in mine else x for x in clips]
        finally:
            c.close()

    NOT_A_MOVE = ("dropped", "noise", "not_understood")    # a turn that did nothing: it never drops a Claude turn

    def _focus_token(sid: int, ecfg: dict, today) -> str | None:
        """The session's focus token now (`focus.current`), on a `query_only` connection of the route's own, or None (Review
        mode, nothing in focus). Read just before `core.turn` for the eager drop, so "moved" means moved BY THIS TURN."""
        c = _read_conn()
        try:
            cur = aloud_focus.current(c, ecfg, today, sid)
            return cur["token"] if cur and aloud_assist.is_token(cur.get("token")) else None
        finally:
            c.close()

    def _eager_drop(sid: int, seq: int, before, how, extra: dict) -> None:
        """A turn of a session that may leave Review, answered without Claude, that MOVED the focus itself: the token after
        it (`extra["focus"]`) is not the token read just before it (`before`; None and "none" alike: nothing in focus). An
        open Claude turn of an earlier seq is then about what is no longer in focus, so it is dropped now (`Assistant.drop`:
        the process first, then the turn closed on the row), on a job thread outside every lock, as the focus route drops
        one. Never the turn's own hand-off (this turn did not go to Claude), never a turn that did nothing (`NOT_A_MOVE`:
        dropped, noise, not understood), never when the focus is where it was (a fast-path answer, a back-channel, or the
        Claude turn having moved it before this say). Nothing here fails the say."""
        try:
            if how in NOT_A_MOVE:
                return
            after = (extra.get("focus") or {}).get("token")
            after = after if aloud_assist.is_token(after) else None
            if after == before:
                return
            _drop_claude(sid, below=seq)
        except Exception as e:                       # noqa: BLE001: a say never fails for this
            print(f"factotum: the open Claude turn was not dropped: {type(e).__name__}", file=sys.stderr)

    @app.post(SAY_PATH)
    def aloud_say(body: Any = Body(None)):
        """One turn of listening (design 2026-11-20-review-aloud §6.1): {session_id, seq, front} and exactly one of `pcm`
        (base64 PCM16 mono at 16 kHz, at most 30 s), `text` (a typed line, at most 300 characters) or `answer` (a tapped
        yes / no, with the `question` it answers). The turn is opened on the session (one short write under commit_lock);
        a clip is heard by the listening model with no lock held and no transaction open; `turns.take` matches and acts on
        connections of its own. {turn: {seq, how, what, heard}, reply: [{id, part, text}] (for a tap `id` is null: the
        sentences as words for the page's bar, no clip made, the voice untouched), question: {seq, ask, kind} | null (kind
        `day` is answered by a day, not by Yes / No), reread, pause, stop, applied, tray, pass, claude}. With
        review.aloud.sentences on, words the matcher does not take (`take`'s `sentence`) go to Claude (`core.turn`): then
        `turn.how` is `claude`, the reply [] and the question null, and `claude` is {seq}, the reply read from GET
        /api/aloud/reply; the route never waits for Claude. `claude` is null on every other answer. 400 {detail} for a bad body
        or what keeps it from listening; 409 as speak for a session that is not live; 503 when the listening model failed
        (the turn is recorded failed); 500 {detail} when the turn could not be taken (a Claude turn that opened and could not
        begin is closed first). Nothing of the clip, the words or a reply is logged or echoed in an error.

        The assistant, stage 2: the turn is `aloud.core.turn` (Review mode: `turns.take` as before, its answer passed through;
        Assist mode: `aloud.assist`), given `front` exactly as the page sent it: the item key in Review mode, the focus token
        in Assist mode (the token the page saw when the line was said, never read again here; a front of the other mode is
        dropped `moved`). For a session that may leave Review (`assist_ok` 1) the answer gains `walk`, `focus` and `revs`
        (`_assist_extras`), a choice question carries `from_others`, and in Assist mode a clip that says the focus's line
        carries {focus: token} and a list page's clips {row, list}; a Review-only session's answer is today's, key for key.
        Such a session's answer also carries `mode` (the row's mode after the turn), and a turn answered without Claude that
        moved the focus itself (the token read just before it is not the one after it) drops an open Claude turn of an earlier
        seq (`_eager_drop`). Calendar edit and Talk (2026-11-28): the optional `screen` ({from, to, day}, sent only from the
        Calendar tab) is passed to `core.turn` only when sent, which keeps it for an Assist-mode turn alone; a say without it
        calls `core.turn` exactly as before."""
        t0 = aloud_turns.clock()                     # when the say arrived (monotonic): a turn past turns.SAY_LATE_S writes nothing
        try:
            s = say_body(body)
        except ValueError as e:
            return JSONResponse({"detail": str(e)}, status_code=400)
        body = None                                  # the clip lives on only as `s["pcm"]`, until it is heard
        ecfg = eff_cfg()
        why = aloud_session.listen_ready(ecfg) if s["by"] == "voice" else aloud_session.ready(ecfg)
        if why:
            return JSONResponse({"detail": why}, status_code=400)
        today = review_queue.today(ecfg)
        sid, seq = s["session_id"], s["seq"]
        seen: dict = {}                              # the session's mode and assist_ok, from open_turn's own read
        try:
            with _aloud_write():
                t = aloud_session.open_turn(conn, sid, seq, s["front"], s["by"], s.get("audio_ms"), seen=seen,
                                            after_ms=s.get("after_ms"))     # the app's own voice: kept on the row as clear or not
        except aloud_session.NotLive as nl:
            return _not_live(nl)
        staged = bool(seen.get("assist_ok"))         # a session started with a mode: its answers carry the extras

        def dropped(what: str) -> dict:
            """A turn dropped before core: today's answer for a Review-only session; with a mode, the extras and no Review
            View while the session is in Assist mode (item 5d)."""
            extra = _assist_extras(sid, ecfg, today, None) if staged else None
            assist_now = extra is not None and extra["row"]["mode"] == "assist"
            return _with(_say_out(seq, {"how": "dropped", "what": what, "heard": None, "tray": tray.read(conn),
                                        "pass": None if assist_now else review_pass.view(conn, ecfg, today)}, []), extra)
        if t is None:                                # a retry, or a turn overtaken before it got here: nothing is done
            return dropped("old")
        if s.get("released") is not None:            # A8: the page let that reply go; it is dropped as a passed one is
            open_seq, _ = _open_claude(sid)
            if open_seq == s["released"]:
                _assistant().drop(sid, open_seq)     # the process ended first, then the turn closed on the row
        _ear_touch()
        heard = None
        if s["by"] == "voice":
            pcm = s.pop("pcm")
            gone = _overtaken(sid, seq, t["presses"])
            if gone is not None:                     # a newer turn or a press came while it travelled: never transcribed
                pcm = None
                _turn_dropped(sid, seq, gone)
                return dropped(gone)
            try:
                heard = _ear().hear(pcm)             # no lock held, no transaction open: a tap meanwhile lands and wins
            except speech.Refused as e:
                _turn_failed(sid, seq, "refused")
                return JSONResponse({"detail": str(e)}, status_code=400)
            except speech.SpeechError as e:
                _turn_failed(sid, seq, "ear")
                return JSONResponse({"detail": str(e)}, status_code=503)
            finally:
                pcm = None
        mark = _say_mark()
        sch = getattr(app.state, "scheduler", None)
        sentences = C.value(ecfg, "review.aloud.sentences") is True
        watch = staged and getattr(app.state, "assistant", None) is not None   # a Claude turn may be open: note the focus now
        before = _focus_token(sid, ecfg, today) if watch else None
        try:                                         # core.turn: Review mode is turns.take exactly; Assist mode the assistant's
            to = aloud_core.turn(db_file, ecfg, today, session_id=sid, seq=seq, front=s["front"], presses=t["presses"],
                                 by=s["by"], heard=heard, text=s.get("text"), answer=s.get("answer"),
                                 question_seq=s.get("question"), showing=s.get("showing"), after_ms=s.get("after_ms"),
                                 tail=s.get("tail"), t0=t0, wake=sch.wake if sch is not None else None, sentences=sentences,
                                 assistant=_LazyAssistant() if sentences else None, told=_told, review_only=not staged,
                                 with_strip=False, **({"screen": s["screen"]} if s.get("screen") is not None else {}))
        except Exception as x:                       # noqa: BLE001 - the turn is recorded failed where it could be; a Claude
            print(f"factotum: Review aloud turn failed: {type(x).__name__}", file=sys.stderr)   # turn that opened is closed first
            _turn_failed(sid, seq, type(x).__name__[:60])
            changed = mark is None or _say_mark() != mark
            return JSONResponse({"detail": SAY_FAILED_CHANGED if changed else SAY_FAILED}, status_code=500)
        if staged and to.turn.get("what") == "lookup":   # stage 4: his yes queued a lookup (a no changes nothing to look at)
            _lookups_wake()
        out = {"how": to.turn["how"], "what": to.turn["what"], "heard": to.turn["heard"], "question": to.question,
               "reread": to.reread, "pause": to.pause, "stop": to.stop, "applied": to.applied, "tray": to.tray, "pass": to.pass_}
        extra = _assist_extras(sid, ecfg, today, to) if staged else None   # None for a Review-only session: today's answer
        if watch and extra is not None and to.claude is None:
            _eager_drop(sid, seq, before, to.turn["how"], extra)
        if to.claude is not None:                    # the reply comes through GET /api/aloud/reply; nothing is said here
            return _with(_say_out(seq, out, [], to.claude), extra)
        pairs = aloud_clips.reply_parts(to.reply or [])
        if s["by"] == "tap":                         # after a tap nothing is spoken: the sentences as words, no clip made
            return _with(_say_out(seq, out, [{"id": None, "part": p, "text": t} for p, t in pairs]), extra)
        clips = _clip_list(pairs, _voice_name(ecfg)) if pairs else []
        if extra is not None and clips:
            clips = _tag_reply(sid, ecfg, today, to, clips, extra)
        return _with(_say_out(seq, out, clips), extra)

    @app.get("/api/aloud/reply")
    def aloud_reply(session_id: str | None = None, seq: str | None = None, after: str | None = None):
        """A handed-off sentence's reply as it is made (stage 4): {seq, sentences: [{id, part: "reply", text}] (those past
        `after`), status (the newest tool's friendly name, null once text came after it), done, passed, question ({seq, ask,
        kind} | null), tray, pass (both only when done: what the assistant's thread read at the end)}. An unknown seq (none
        handed off here, or an old one let go) answers done and passed with nothing. Waits at most REPLY_WAIT_S on the
        Reply's condition (a sentence, a status, the end, the owner passing it), never on the process. Reads only: the
        liveness check (the session's `assist_ok` from the same row), on a connection of its own; no lock, no transaction, starts and makes
        nothing. For a session that may leave Review (`assist_ok` 1) an answer with `done` true also carries `mode`, `focus`
        (the focus token after the turn, the page's next `front`), `walk` and `revs`, read after the turn ended on a
        `query_only` connection of the route's own (`_assist_extras`: committed state only, so no lock); never the page token,
        the nonce or a question's token. 400 {detail} for a bad query (never repeating it); 409 as speak for a session that is
        not live."""
        def whole(v, lo: int, hi: int) -> int | None:
            if v is None or not _DIGITS.fullmatch(v):
                return None
            n = int(v)
            return n if lo <= n <= hi else None
        sid, sq, af = whole(session_id, 1, 2 ** 63 - 1), whole(seq, 1, SAY_SEQ_MAX), whole("0" if after is None else after, 0, REPLY_AFTER_MAX)
        if sid is None or sq is None or af is None:
            return JSONResponse({"detail": REPLY_QUERY}, status_code=400)
        c = connect(db_file)
        try:
            aok = aloud_session._live_one(c, sid)["assist_ok"]       # the liveness read's own row: no statement more
        except aloud_session.NotLive as nl:
            return _not_live(nl)
        finally:
            c.close()

        def ended(answer: dict) -> dict:
            """A finished reply of a session that may leave Review gains `mode`, `focus`, `walk` and `revs`, read now, after
            the turn ended, on a connection of the route's own (`_assist_extras`, as a say's are): the focus token the
            page's next `front` names. A Review-only session's answer stays today's."""
            extra = _assist_extras(sid, ecfg, review_queue.today(ecfg), None) if aok else None
            if extra is not None:
                answer.update(mode=extra["row"]["mode"], focus=extra["focus"], walk=extra["walk"], revs=extra["revs"])
                if extra.get("lookup") is not None:          # stage 4: the session's newest lookup {id, state}, once it has one
                    answer["lookup"] = extra["lookup"]
            return answer
        ecfg = eff_cfg() if aok else None
        a = getattr(app.state, "assistant", None)
        r = a.reply(sid, sq) if a is not None else None
        if r is None:
            return ended({"seq": sq, "sentences": [], "status": None, "done": True, "passed": True, "question": None, "tray": None, "pass": None})
        w = r.wait(af, REPLY_WAIT_S)
        final = (w.get("final") or {}) if w["done"] else {}
        out = []
        for x in w["sentences"]:                     # the assistant's tags (Assist mode: a list page, a focus line) passed on untouched
            one = {"id": x.get("id"), "part": "reply", "text": x.get("text")}
            for k in ("list", "focus", "card"):
                if k in x:
                    one[k] = x[k]
            if type(x.get("card")) is int:
                _note_card(sid, x["card"])                   # a card's sentence the assistant said (add_task answering card)
            if isinstance(x.get("list"), dict):
                _note_said(sid, x["list"].get("token"), keys=x["list"].get("keys_said") or ())
            if aloud_assist.is_token(x.get("focus")):
                _note_said(sid, x["focus"], focus=True)
            out.append(one)
        q = final.get("question")
        if isinstance(q, dict) and q.get("kind") in ("choice", "lookup"):     # a choice: no Yes / No, its names marked as others'
                                                                             # words; a lookup's question: others' words too
            c = _read_conn()
            try:
                shown = _question_shown(c, sid, q)
            finally:
                c.close()
        else:
            shown = _question_out(q)
        answer = {"seq": sq, "sentences": out, "status": w["status"], "done": bool(w["done"]), "passed": bool(w["passed"]),
                  "question": shown, "tray": final.get("tray"), "pass": final.get("pass")}
        return ended(answer) if answer["done"] else answer

    # ---- the assistant, stage 2 (design §5.3, §5.10, §5.16): the focus, heard, and what a page polls -----------------
    class _Refuse(Exception):
        """A route's refusal raised inside its write, so the write rolls back before it is answered (409)."""
        def __init__(self, detail: str, why: str):
            super().__init__(detail)
            self.detail, self.why = detail, why

    def _refused(e: "_Refuse") -> JSONResponse:
        return JSONResponse({"detail": e.detail, "why": e.why}, status_code=409)

    def _drop_claude(session_id: int, below: int | None = None) -> None:
        """A route that moved the focus or switched the mode (M9): the session's open Claude turn is about what is no longer
        in front, so it is dropped (`Assistant.drop`: the process first, then the turn closed on the row), on a thread after
        the route's commit, outside every lock; nothing is made (no assistant, no process) and nothing here fails the route.
        Other press routes leave a passed turn to the next say's drop (its writes are refused by the guard meanwhile).
        `below`: only an open turn of a smaller seq (the say's eager drop: never its own hand-off)."""
        try:
            a = getattr(app.state, "assistant", None)
            if a is None:
                return
            open_seq, _ = _open_claude(session_id)
            if open_seq is not None and (below is None or open_seq < below):
                _aloud_job(lambda: a.drop(session_id, open_seq))
        except Exception as e:                       # noqa: BLE001: a tap never fails for this
            print(f"factotum: the open Claude turn was not dropped: {type(e).__name__}", file=sys.stderr)

    def _no_live() -> JSONResponse:
        return JSONResponse({"detail": NO_LIVE, "why": "none", "live": None}, status_code=409)

    @app.post("/api/assistant/focus")
    def assistant_focus(body: AssistFocusBody):
        """A hand brings a task into focus (design §5.3, D6): `by` open (an opened task, how `opened`) or row (a tap on its
        row, how `tap`) makes it a walk of one (`focus.open_one`); `by` list taps the n-th row of the list he heard
        (`focus.goto`; 409 `moved` when that row is not `task_id` any more). A counted press, in the same write (a token can
        come back: focus.py). {status, into?, ...}: status ok, or none / closed / merged with nothing written and no press.
        To the page that holds the session (its `page_token`): {status, focus, clips} with the line tagged {focus: token},
        built after the commit; to any other page (a tap on the desk while the phone listens): {status, remote: true,
        focus: {id, name, n, said_here}}, and the listening page learns it from GET /api/assistant/now. 409 for a session
        that is not live, one that reads Review only (`review_only`) or a row that moved; 400 for a bad `by`."""
        if body.by not in ("row", "open", "list") or (body.by == "list") != (body.n is not None) or \
                (body.n is not None and not 1 <= body.n <= walk.MAX_ITEMS):
            return JSONResponse({"detail": FOCUS_BY}, status_code=400)
        ecfg = eff_cfg()
        today = review_queue.today(ecfg)
        sid = body.session_id
        with commit_lock:
            try:
                aloud_session.touch(conn, sid)                   # BEGIN IMMEDIATE; NotLive when it is not the live session
                row = _row_of(conn, sid)
                if not row["assist_ok"]:
                    raise _Refuse(REVIEW_ONLY, "review_only")
                holder = _holds(row, body.page_token)
                if body.by == "list":
                    got = aloud_focus.goto(conn, ecfg, today, sid, body.n, by="page")
                    if got["status"] == "ok" and got["key"] != f"t:{body.task_id}":
                        raise _Refuse(aloud_assist.SAID["moved"], "moved")
                else:
                    got = aloud_focus.open_one(conn, ecfg, today, sid, body.task_id, how="opened" if body.by == "open" else "tap", by="page")
                if got["status"] != "ok":
                    conn.rollback()                              # nothing was written but the touch: no press for nothing done
                    return {"status": got["status"], "into": got.get("into")}
                _pressed()
            except aloud_session.NotLive as nl:
                conn.rollback()
                return _not_live(nl)
            except _Refuse as e:
                conn.rollback()
                return _refused(e)
            except Exception:
                conn.rollback()
                raise
            conn.commit()
        _drop_claude(sid)
        c = _read_conn()
        try:
            cur = aloud_focus.current(c, ecfg, today, sid)
            if not holder:
                return {"status": "ok", "remote": True, "focus": _focus_public(c, cur)}
            return {"status": "ok", "focus": cur, "clips": _focus_clips(sid, c, ecfg, today, cur)}
        finally:
            c.close()

    @app.post("/api/assistant/heard")
    def assistant_heard(body: AssistHeardBody):
        """The page that holds the session heard a clip to its end (or a press cut it short): `token` the tag it carried,
        `keys` a list page's rows. Only keys the server said on a page under that token count (`_said_under`), and the
        focus counts as heard only when its line was said under the token (a focus clip, or a page whose rows hold the
        item in front): then `focus.heard` (which also makes a pending list the working one); a page that said other rows
        only marks those read. {heard, focus, keys, why}: `why` moved for a token that is not current any more (nothing
        marked), not_said for one the server never said here. Not a press (it is what lets a spoken change act). 409 for a
        session that is not live, and for a page that does not hold it (`not_holder`): nothing marked."""
        keys = body.keys or []
        if not aloud_assist.is_token(body.token) or len(keys) > 50 or any(not isinstance(k, str) or len(k) > 40 for k in keys):
            return JSONResponse({"detail": HEARD_BODY}, status_code=400)
        sid = body.session_id
        rec = _said_under(sid, body.token)
        with commit_lock:
            try:
                aloud_session.touch(conn, sid)
                if not _holds(_row_of(conn, sid), body.page_token):
                    raise _Refuse(NOT_HOLDER, "not_holder")
                if rec is None:
                    conn.commit()
                    return {"heard": False, "focus": False, "keys": [], "why": "not_said"}
                wid = int(body.token.split(".", 1)[0])
                w = _walk_of(conn, wid)
                live_here = w is not None and w["session_id"] == sid and not w["ended_at"] and aloud_focus.token(w) == body.token
                front = walk.front(conn, wid) if live_here else None
                ok_keys = [k for k in dict.fromkeys(keys) if k in rec["keys"]]
                if rec["focus"] and front is not None and front not in ok_keys:
                    ok_keys.append(front)                        # the focus line said under this token is the front's
                did, focus_too = False, False
                if live_here and (rec["focus"] or (front is not None and front in ok_keys)):
                    did = focus_too = aloud_focus.heard(conn, sid, body.token, keys=ok_keys)
                elif live_here and ok_keys:
                    walk.mark_read(conn, wid, ok_keys)           # a later page of a list: its rows read, the focus untouched
                    did = True
                conn.commit()
            except aloud_session.NotLive as nl:
                conn.rollback()
                return _not_live(nl)
            except _Refuse as e:
                conn.rollback()
                return _refused(e)
            except Exception:
                conn.rollback()
                raise
        return {"heard": did, "focus": focus_too, "keys": ok_keys if did else [], "why": None if did else "moved"}

    @app.post("/api/assistant/review")
    def assistant_review(body: AssistSessionBody):
        """Back to Review from the page (design §5.16): `focus.to_review` (the working list kept; a standing Assist question
        and its confirm token cleared in the same write: item 5a) and a counted press (a turn in flight on the old focus is
        dropped). Then the clips of Review's item in front, read as speak reads one: {mode: "review", key, clips} (key null
        and no clips when the pass holds no item in front). 409 for a session that is not live or reads Review only."""
        ecfg = eff_cfg()
        today = review_queue.today(ecfg)
        sid = body.session_id
        with commit_lock:
            try:
                aloud_session.touch(conn, sid)
                if not _row_of(conn, sid)["assist_ok"]:
                    raise _Refuse(REVIEW_ONLY, "review_only")
                aloud_focus.to_review(conn, sid)
                _pressed()
            except aloud_session.NotLive as nl:
                conn.rollback()
                return _not_live(nl)
            except _Refuse as e:
                conn.rollback()
                return _refused(e)
            except Exception:
                conn.rollback()
                raise
            conn.commit()
        _drop_claude(sid)
        c = _read_conn()
        try:
            front = aloud_session.front_of(c)
            e = review_pass.entry(c, ecfg, today, front) if front not in ("none", "end", "empty") and not front.startswith("checkpoint:") else None
        finally:
            c.close()
        return {"mode": "review", "key": front if e is not None else None,
                "clips": _clip_list(aloud_clips.parts(e), _voice_name(ecfg)) if e is not None else []}

    @app.get("/api/assistant/now")
    def assistant_now():
        """What a page following the session polls (every few seconds): {live: {id, device, mode}, revs: {strip, walk, focus,
        cards}, claude: {seq} | null, focus: {id, name, n, said_here} | null, card: {id} of the card just said while it waits |
        null}; with no live session every part null (`cards` is 0 while the holding place is empty). Reads
        only, on a connection of its own (`query_only`); never a page token, a focus token, a nonce or a question; builds no
        list page and no Review View."""
        ecfg = eff_cfg()
        c = _read_conn()
        try:
            lv = aloud_session.live(c)
            if lv is None:
                return {"live": None, "revs": None, "claude": None, "focus": None, "card": None}
            row = _row_of(c, lv["id"])
            cur = aloud_focus.current(c, ecfg, review_queue.today(ecfg), lv["id"]) if row["mode"] == "assist" and row["walks_open"] else None
            ct = aloud_session.claude_turn(c, lv["id"])
            cid = _card_just(row)
            card = cards.get(c, cid) if cid is not None else None
            now = {"live": {"id": lv["id"], "device": lv["device"], "mode": row["mode"]}, "revs": _revs(c, row, cur),
                   "claude": {"seq": ct["seq"]} if ct else None, "focus": _focus_public(c, cur),
                   "card": {"id": cid} if card is not None and card["state"] == "waiting" else None}
            lk = outside.newest(c, lv["id"])
            if lk is not None:                       # stage 4: the session's newest lookup {id, state}, once it has one
                now["lookup"] = lk
            return now
        finally:
            c.close()

    # ---- the holding place (the assistant, stage 3, design §5.12, §5.16; Planner's calls 15, 16, 21, 22) -------------------
    # A card's title and body are the model's words (others'): every answer names them in `from_others`, for the page to draw
    # as plain text. Accept, discard and their undo are a hand's (PRESS_ROUTES), compare-and-set on the card's `rev` (409
    # stale; not_waiting for a card decided already; gone, 404, for none); the heard report is not a press and comes only
    # from the page that holds the session (409 as /api/assistant/heard). No tool on any surface reaches these.
    CARD_FROM_OTHERS = ["title", "body"]
    CARD_CHANGED = "That task was changed since it was added, so it was not taken back. Undo it in its History."
    CARD_NOT_SAID = "That card was not said to this page."

    def _card_public(card: dict | None, just: int | None = None) -> dict | None:
        """What of a card leaves the server: {id, kind, state, title, body, made_at, rev, said, just_said}."""
        if card is None:
            return None
        return {"id": card["id"], "kind": card["kind"], "state": card["state"], "title": card["title"], "body": card["body"],
                "made_at": card["made_at"], "rev": card["rev"], "said": card.get("said_at") is not None,
                "just_said": just is not None and card["id"] == just}

    def _live_just(c) -> int | None:
        r = rows(c, aloud_session.PRESS_READ)
        return _card_just(r[0]) if r and not aloud_session._stale(r[0]) else None

    def _card_refused(e) -> JSONResponse:
        if isinstance(e, cards.NoCard):
            return JSONResponse({"detail": str(e), "why": e.why}, status_code=404)
        return JSONResponse({"detail": str(e), "why": e.why}, status_code=409)

    def _cards_said(ws: list[dict]) -> tuple[dict | None, list[str]]:
        """The card "what's waiting" reads (the oldest not yet heard, else the oldest) and its sentences, as the voice says them."""
        if not ws:
            return None, [aloud_assist.SAID["nothing_waiting"]]
        first = next((x for x in ws if x.get("heard_at") is None), ws[0])
        n = len(ws) - 1
        more = [aloud_assist.SAID["waiting_more_1"]] if n == 1 else [aloud_assist.SAID["waiting_more"].format(N=spoken._ncap(n))] if n > 1 else []
        return first, [aloud_assist.card_words(first, "waiting")] + more

    @app.get("/api/cards")
    def cards_list(state: str = "waiting", task_id: int | None = None):
        """The cards that wait (`cards.waiting`, oldest first; about `task_id` when given), each {id, kind, state, title, body,
        made_at, rev, said, just_said} (`just_said`: the live session's card just said); `from_others` names the fields that
        are others' words. Reads only, on a connection of its own."""
        if state != "waiting":
            return JSONResponse({"detail": "state is waiting."}, status_code=400)
        c = _read_conn()
        try:
            just = _live_just(c)
            return {"cards": [_card_public(x, just) for x in cards.waiting(c, kinds=cards.KINDS, task_id=task_id, limit=200)],
                    "from_others": CARD_FROM_OTHERS}
        finally:
            c.close()

    def _card_clips(clips: list[dict], card_id: int, session_id: int | None = None) -> list[dict]:
        """THE one place a finding said at a gap tags its clips: every clip `{card: id}` and no other tag, the shape stage 3's
        card tag gives a card said in a turn (the page reports `POST /api/cards/{card}/heard` when the last tagged clip ended,
        or a counted press cut it). With clips to send, the card is noted as said to this session's page (`_note_card`), which
        is what the heard route is judged by (`_card_said_here`)."""
        if clips and session_id is not None:
            _note_card(session_id, int(card_id))
        return [{"id": x["id"], "part": x["part"], "text": x["text"], "card": int(card_id)} for x in clips]

    @app.get("/api/cards/next")
    def cards_next(session_id: str | None = None):
        """The finding to say at the live session's next gap (Planner's call 11; stage 4): the oldest waiting finding of THAT
        session not yet said (`cards.next_finding`; a task card is never one: the turn that makes it says it), {card: {id,
        title, task: {id, name} | null} | null, say, clips (each tagged {card: id}), from_others}: `say` is `outside.say_card`'s
        sentences (the lookup's task named, each claim inside “…” after its host, the hint once a session), the title and the
        claims others' words. Reads only: it marks nothing (the page's heard report does). 400 for a bad session id; 409 for a
        session that is not live."""
        sid = int(session_id) if session_id is not None and _DIGITS.fullmatch(session_id) and 1 <= int(session_id) < 2 ** 63 else None
        if sid is None:
            return JSONResponse({"detail": "A read names its session_id."}, status_code=400)
        ecfg = eff_cfg()
        c = _read_conn()
        try:
            try:
                aloud_session._live_one(c, sid)
            except aloud_session.NotLive as nl:
                return _not_live(nl)
            first = cards.next_finding(c, sid)
            if first is None:
                return {"card": None, "say": "", "clips": [], "from_others": []}
            say = outside.say_card(c, ecfg, first, hint=not cards.said_finding(c, sid))
            t = c.execute("SELECT id, name FROM tasks WHERE id = ?", (first["task_id"],)).fetchone() if type(first.get("task_id")) is int else None
        finally:
            c.close()
        pairs = aloud_clips.reply_parts(say)
        clips = _card_clips(_clip_list(pairs, _voice_name(ecfg)), first["id"], sid) if pairs else []
        return {"card": {"id": first["id"], "title": first["title"], "task": {"id": t[0], "name": t[1]} if t is not None else None},
                "say": " ".join(say), "clips": clips, "from_others": ["title", "say"]}

    @app.post("/api/cards/{card_id}/note")
    def card_note(card_id: int, body: CardNoteBody):
        """A finding added to a task as a note by a tap (Planner's call 15): `target` asked (the lookup's task) or task
        (`task_id`, the focus or the opened task the page names); `outside.stage_note` with origin `page`, no question (his tap
        is his word): `add_note` under `<task>:note-f<card>` in the tray, applied by his Apply. A press, counted first.
        {status: staged | refused, key, task: {id, name} | null, say, reason?}; 409 {why: stale | not_finding}; 404 {why:
        gone}; 400 for a target that is not one."""
        if body.target not in ("asked", "task") or (body.target == "task" and type(body.task_id) is not int):
            return JSONResponse({"detail": "A note's target is asked, or task with a task_id."}, status_code=400)
        _press_first()
        ecfg = eff_cfg()
        today = definitions.today(ecfg)
        with commit_lock:
            try:
                begin_write(conn)
                card = cards.get(conn, card_id)
                if card is None:
                    conn.rollback()
                    return JSONResponse({"detail": cards.WORDS["gone"], "why": "gone"}, status_code=404)
                if card["kind"] != "finding":
                    conn.rollback()
                    return JSONResponse({"detail": "Only a finding is added as a note.", "why": "not_finding"}, status_code=409)
                if card["rev"] != body.rev:
                    conn.rollback()
                    return JSONResponse({"detail": cards.WORDS["stale"], "why": "stale"}, status_code=409)
                lv = aloud_session.live(conn)
                res = outside.stage_note(conn, ecfg, today, session_id=lv["id"] if lv else 0, card_id=card_id, target=body.target,
                                         origin="page", task_id=body.task_id)
                conn.commit()
            except Exception:
                conn.rollback()
                raise
        c = _read_conn()
        try:
            t = c.execute("SELECT id, name FROM tasks WHERE id = ?", (res["task_id"],)).fetchone() if res.get("task_id") is not None else None
        finally:
            c.close()
        out = {"status": res["status"], "key": res["key"], "task": {"id": t[0], "name": t[1]} if t is not None else None, "say": res["say"]}
        if res["status"] == "refused":
            out["reason"] = res["reason"]
        return out

    @app.post("/api/cards/{card_id}/accept")
    def card_accept(card_id: int, body: CardBody):
        """Accept a waiting card by a tap: ONE batch (`cards.accept`, cause {card, applied_by: tap, session}), the owner's
        `draft` laid over it through `chat.clean_draft`. A press, counted FIRST (accept commits inside). {status, task_id,
        batch_id, card, reminder_not_set}; 409 {why: stale | not_waiting}; 404 {why: gone}; 400 for a draft refused."""
        _press_first()
        ecfg = eff_cfg()
        c = _read_conn()
        try:
            lv = aloud_session.live(c)
        finally:
            c.close()
        try:
            res = cards.accept(conn, ecfg, card_id, how="tap", rev=body.rev, today=definitions.today(ecfg), draft=body.draft,
                               device=_device(body.device), session_id=lv["id"] if lv else None, lock=commit_lock)
        except (cards.Stale, cards.NoCard) as e:
            return _card_refused(e)
        except ValueError as e:
            return JSONResponse({"detail": str(e)}, status_code=400)
        return {"status": res["status"], "task_id": res["task_id"], "batch_id": res["batch_id"], "card": _card_public(res["card"]),
                "reminder_not_set": bool(res.get("reminder_not_set")), "from_others": CARD_FROM_OTHERS}

    @app.post("/api/cards/{card_id}/discard")
    def card_discard(card_id: int, body: CardBody):
        """Discard a waiting card by a tap (`cards.discard`, compare-and-set on `rev`), the press counted inside the same
        write. {card}; 409 {why: stale | not_waiting}; 404 {why: gone}."""
        with commit_lock:
            try:
                begin_write(conn)
                card = cards.discard(conn, card_id, how="tap", rev=body.rev, device=_device(body.device))
                _pressed()
            except (cards.Stale, cards.NoCard) as e:
                conn.rollback()
                return _card_refused(e)
            except Exception:
                conn.rollback()
                raise
            conn.commit()
        return {"card": _card_public(card), "from_others": CARD_FROM_OTHERS}

    @app.post("/api/cards/{card_id}/undo")
    def card_undo(card_id: int, body: CardRevBody):
        """Take back a card's decision by a tap (`cards.undo_decision`, compare-and-set on `rev`): a discarded card waits again,
        an accepted card's batch is undone (its task dropped) and the card waits again. A press, counted FIRST (the undo
        commits inside). {status: undone | kept, card, undone_batch}; 409 {why: stale | nothing_to_undo | changed}; 404 {why:
        gone}. `changed`: the accepted card's task was changed since the accept (`assist.card_changed`, the voice's own check),
        so nothing is dropped; History undoes it on the screen."""
        _press_first()
        with commit_lock:
            try:
                begin_write(conn)
                if aloud_assist.card_changed(conn, cards.get(conn, card_id)):
                    conn.rollback()
                    return JSONResponse({"detail": CARD_CHANGED, "why": "changed"}, status_code=409)
                res = cards.undo_decision(conn, card_id, rev=body.rev)
            except (cards.Stale, cards.NoCard) as e:
                return _card_refused(e)
            except Exception:
                conn.rollback()
                raise
        u = res.get("undo") or {}
        return {"status": res["status"], "card": _card_public(res["card"]),
                "undone_batch": u.get("batch_id") if u.get("undone") else None, "from_others": CARD_FROM_OTHERS}

    # ---- web lookups (the assistant, stage 4, design §5.11, §5.16; Planner's call 6) ------------------------------------
    # A lookup's question is said and shown by the server; his yes is the say route's (a plain yes heard clearly, the bar's
    # Yes) or, for a question he edited on the card, POST /confirm with the row's own token, minted only for the page that
    # holds the session (POST /edit). No tool on any surface reaches either. The question may be others' words
    # (`from_others`): the page draws it as plain text.
    @app.get("/api/lookups/{lookup_id}")
    def lookup_get(lookup_id: int, after: str | None = None):
        """A lookup as `outside.public` shows it ({id, state, question, task, card_id, error, at_once, said, from_others}),
        once its state is not `after`, or after at most LOOKUP_WAIT_S. Reads only, on a connection of its own; 404 {why:
        gone} for none, 400 for an `after` that is no state."""
        if after is not None and after not in outside.STATES:
            return JSONResponse({"detail": "after is a lookup's state."}, status_code=400)
        end = time.monotonic() + LOOKUP_WAIT_S
        while True:
            c = _read_conn()
            try:
                p = outside.public(c, lookup_id)
            finally:
                c.close()
            if p is None:
                return JSONResponse({"detail": "That lookup is gone.", "why": "gone"}, status_code=404)
            if after is None or p["state"] != after or time.monotonic() >= end:
                return p
            time.sleep(LOOKUP_POLL_S)

    @app.post("/api/lookups/{lookup_id}/edit")
    def lookup_edit(lookup_id: int, body: LookupEditBody):
        """A fresh token for a question he edits on the card (`outside.edit_token`), for the page that holds the live session
        the lookup was asked in, while it is asking. {token}. 409 not live, `not_holder`, or `not_asking`. Not a press: it
        sends and changes nothing."""
        sid = body.session_id
        with commit_lock:
            try:
                aloud_session.touch(conn, sid)
                row = _row_of(conn, sid)
                if not _holds(row, body.page_token):
                    raise _Refuse(NOT_HOLDER, "not_holder")
                lk = conn.execute("SELECT session_id FROM lookups WHERE id = ?", (lookup_id,)).fetchone()
                if lk is None or lk[0] != sid:
                    raise _Refuse("That lookup is not waiting for a yes.", "not_asking")
                tok = outside.edit_token(conn, lookup_id=lookup_id)
                conn.commit()
            except aloud_session.NotLive as nl:
                conn.rollback()
                return _not_live(nl)
            except _Refuse as e:
                conn.rollback()
                return _refused(e)
            except outside.Stale as e:
                conn.rollback()
                return JSONResponse({"detail": "That lookup is not waiting for a yes.", "why": e.why}, status_code=409)
            except Exception:
                conn.rollback()
                raise
        return {"token": tok}

    @app.post("/api/lookups/{lookup_id}/confirm")
    def lookup_confirm(lookup_id: int, body: LookupConfirmBody):
        """His yes to a question he edited on the card: `outside.confirm(how tap)` with the row's own token and the edited
        text, which is checked again and counts as his own; a press, counted inside this write. {status: sent, lookup}. 409
        {why: stale | not_asking}; 400 {why: not_sendable | too_short | too_long} (nothing sent, nothing counted)."""
        with commit_lock:
            try:
                begin_write(conn)
                _pressed()
                got = outside.confirm(conn, cfg, lookup_id=lookup_id, how="tap", token=body.token, question=body.question)
                conn.commit()
            except outside.Stale as e:
                conn.rollback()
                return JSONResponse({"detail": "That lookup is not waiting for this yes.", "why": e.why}, status_code=409)
            except ValueError as e:
                conn.rollback()
                why = str(e) if str(e) in outside.REFUSALS else "not_sendable"
                return JSONResponse({"detail": "That question cannot be sent.", "why": why}, status_code=400)
            except Exception:
                conn.rollback()
                raise
        if got["status"] == "refused":                  # Web lookups switched off since the ask: nothing sent, the lookup failed `off`
            return JSONResponse({"detail": got["say"][0], "why": "off"}, status_code=409)
        _lookups_wake()
        c = _read_conn()
        try:
            return {"status": "sent", "lookup": outside.public(c, lookup_id)}
        finally:
            c.close()

    @app.post("/api/lookups/{lookup_id}/cancel")
    def lookup_cancel(lookup_id: int):
        """Stop a lookup he asked for (`Lookups.cancel`: a running reader's group killed, or a queued one failed): {state}.
        404 for none. Not a press: no task, no item."""
        lk = getattr(app.state, "lookups", None)
        if lk is not None:
            lk.cancel(lookup_id)
        c = _read_conn()
        try:
            p = outside.public(c, lookup_id)
        finally:
            c.close()
        if p is None:
            return JSONResponse({"detail": "That lookup is gone.", "why": "gone"}, status_code=404)
        return {"state": p["state"]}

    # ---- a prompt for Claude Code (the assistant, stage 5, design §5.14, §6.1 B11, §6.4 L5; Planner's calls 1, 9 to 11, 14) ----
    # A prompt reaches a machine ONLY through POST /api/handoffs/{id}/send: `handoff.take` in one write under commit_lock
    # (the token, its binding to the card as it is now, a request number, the egress row), committed; then `handoff.request`
    # with no lock held and no transaction open (`handoff.request`'s one caller): the machine stores it and starts NOTHING;
    # then `handoff.requested` in a short write. A run starts only through POST /api/handoffs/{id}/approve, which passes his
    # passkey's assertion to the machine (`handoff.approve`'s one caller); the machine verifies it against its own file.
    # No tool on any surface reaches confirm, send, approve or refuse, and no word does. With hand-offs off every route but
    # the GETs, Refuse and Stop answers 409 `off`. The prompt, the fields, the report and the machine's summary are others'
    # words (`from_others`): the page draws them as plain text.
    HANDOFF_OFF = handoff_machines.WORDS["off"]
    HANDOFF_WHY = {"gone": "That prompt is gone.", "not_draft": "That prompt was sent or discarded already.",
                   "stale": "That prompt changed since it was shown, so nothing was sent.",
                   "token": "That confirmation is not good, so nothing was sent.", "lapsed": "That confirmation lapsed, so nothing was sent.",
                   "not_live": "That session is not running.", "sent": "That prompt was sent, so its card stays.",
                   "not_awaiting": "That prompt is not waiting for an approval.", "busy": "An approval of that prompt is already on its way.",
                   "no_request": "That request has not reached the machine yet.",
                   "folder_changed": "That folder changed in Settings. Nothing ran."}

    def _ho_public(hid: int) -> dict | None:
        c = _read_conn()
        try:
            return handoff.public(c, eff_cfg(), hid)
        finally:
            c.close()

    def _ho_stale(e) -> JSONResponse:
        return JSONResponse({"detail": HANDOFF_WHY.get(e.why, HANDOFF_WHY["stale"]), "why": e.why}, status_code=404 if e.why == "gone" else 409)

    def _ho_refused(e) -> JSONResponse:
        code = 409 if e.why in ("off", "not_ready") else 400
        words = e.words or (HANDOFF_OFF if e.why == "off" else "Those settings cannot be sent.")
        return JSONResponse({"detail": words, "why": e.why}, status_code=code)

    def _ho_off() -> JSONResponse | None:
        if handoff_machines.enabled(eff_cfg()):
            return None
        return JSONResponse({"detail": HANDOFF_OFF, "why": "off"}, status_code=409)

    @app.get("/api/handoffs/{hid}")
    def handoff_get(hid: int):
        """A prompt card's hand-off as `handoff.public` shows it: the prompt EXACTLY as it would be sent and its SHA-256, the
        settings, the machines it may run on with their cached readiness (no check here), the state and its words, the
        report. Reads only; 404 {why: gone}."""
        p = _ho_public(hid)
        if p is None:
            return JSONResponse({"detail": HANDOFF_WHY["gone"], "why": "gone"}, status_code=404)
        return p

    @app.get("/api/cards/{card_id}/handoff")
    def card_handoff(card_id: int):
        """The hand-off a prompt card holds, by the card's id, as GET /api/handoffs/{id} gives it: so a card's page (/c/<id>)
        draws a sent card's hand-off (its state, Stop, the report) on any tab or device. Reads only, on a connection of its
        own; 404 {why: gone} for no such card, a card that is not a prompt or one whose hand-off is gone."""
        p = None
        if 0 < card_id < 2 ** 63:
            c = _read_conn()
            try:
                row = handoff.of_card(c, card_id)
                p = handoff.public(c, eff_cfg(), row["id"]) if row is not None else None
            finally:
                c.close()
        if p is None:
            return JSONResponse({"detail": HANDOFF_WHY["gone"], "why": "gone"}, status_code=404)
        return p

    @app.get("/api/handoff/live")
    def handoff_live():
        """The hand-offs that are live or lost track of, with or without a task (`handoff.live_list`): Today lists them with
        Open (their card's page). {handoffs, from_others: ["title"]}. Reads only, on a connection of its own."""
        c = _read_conn()
        try:
            return {"handoffs": handoff.live_list(c, eff_cfg()), "from_others": ["title"]}
        finally:
            c.close()

    @app.put("/api/handoffs/{hid}")
    def handoff_put(hid: int, body: HandoffEditBody):
        """His edit of a draft (`handoff.edit`): his own text, and / or the settings (the prompt built again when the text is
        not his). Compare-and-set on the prompt's SHA-256; every unused token dropped. A press, counted inside the write.
        {handoff}; 409 {why: stale | not_draft | off}; 404 gone; 400 {why: prompt | settings}."""
        off = _ho_off()
        if off is not None:
            return off
        with commit_lock:
            try:
                begin_write(conn)
                _pressed()
                handoff.edit(conn, eff_cfg(), hid, expect_sha256=body.expect_sha256, prompt=body.prompt, settings=body.settings)
                conn.commit()
            except handoff.Stale as e:
                conn.rollback()
                return _ho_stale(e)
            except ValueError as e:
                conn.rollback()
                why = str(e) if str(e) in ("prompt", "settings") else "settings"
                return JSONResponse({"detail": "That prompt or those settings cannot be kept.", "why": why}, status_code=400)
            except Exception:
                conn.rollback()
                raise
        return {"handoff": _ho_public(hid)}

    @app.post("/api/handoffs/{hid}/confirm")
    def handoff_confirm(hid: int, body: HandoffConfirmBody):
        """The page's sheet (Planner's call 11): a FRESH readiness check of the machine named, made outside every lock, then
        `handoff.confirm` in one write (a press, counted there): {token (this page's, once), words, expires_at, machine,
        folder}. 409 {why: off | not_ready | stale | not_draft}; 404 gone; 400 {why: machine | settings | where | may |
        budget | uncapped | hours | limits}. Nothing is sent."""
        off = _ho_off()
        if off is not None:
            return off
        ecfg = eff_cfg()
        row = None
        c = _read_conn()
        try:
            row = handoff.get(c, hid)
        finally:
            c.close()
        if row is None:
            return JSONResponse({"detail": HANDOFF_WHY["gone"], "why": "gone"}, status_code=404)
        if row["state"] != "draft":                               # the row's own state and the prompt's hash before any machine
            return _ho_stale(handoff.Stale("not_draft"))         # is reached (`handoff.confirm` checks both again in its write)
        if not hmac.compare_digest(body.prompt_sha256.encode("utf-8"), str(row["prompt_sha256"]).encode("utf-8")):
            return _ho_stale(handoff.Stale("stale"))
        m = handoff_machines.machine(ecfg, body.machine)
        fkey = handoff_machines.folder_on(ecfg, m["name"], row["repo"]) if m is not None and row.get("repo") else None
        ready = handoff_machines.ready(ecfg, m["name"], fkey, fresh=True) if fkey is not None else None    # network: no lock held
        with commit_lock:
            try:
                begin_write(conn)
                _pressed()
                out = handoff.confirm(conn, ecfg, hid, machine=body.machine, where=body.where, may=body.may, budget_usd=body.budget_usd,
                                      hours=body.hours, prompt_sha256=body.prompt_sha256, ready=ready or {})
                conn.commit()
            except handoff.Stale as e:
                conn.rollback()
                return _ho_stale(e)
            except handoff.Refused as e:
                conn.rollback()
                return _ho_refused(e)
            except Exception:
                conn.rollback()
                raise
        return out

    @app.post("/api/handoffs/{hid}/send")
    def handoff_send(hid: int, body: HandoffSendBody):
        """THE one route that sends a prompt (design §6.4 L5; hand-off approval §7): `handoff.take` in one write under
        commit_lock (his press counted there, the token single-use and bound to the card as it is now, a new request number,
        the row `awaiting`, the egress row), COMMITTED; then `handoff.request` with nothing held (the machine stores the
        request and starts nothing); then `handoff.requested` in a short write; then, when the machine answered a challenge,
        the approval's notification to every device (`app_push.send_all` on a connection of its own, outside every lock: a
        failure is recorded and never the send's). A request refused or lost leaves the card a draft (a lost one is dropped
        there with a best-effort stop). A second send answers {already: state} and requests nothing. {state, error, words,
        push, handoff}; 409 {why: off | stale | token | lapsed | not_draft}; 404 gone; 400 {why: machine}."""
        ecfg = eff_cfg()
        with commit_lock:
            try:
                begin_write(conn)
                _pressed()
                got = handoff.take(conn, hid, body.token, by="tap", device=_device(body.device), cfg=ecfg)
                conn.commit()
            except handoff.Stale as e:
                conn.rollback()
                return _ho_stale(e)
            except handoff.Refused as e:
                conn.rollback()
                return _ho_refused(e)
            except Exception:
                conn.rollback()
                raise
        if "already" in got:
            return {"already": got["already"], "state": got["already"], "handoff": _ho_public(hid)}
        try:
            res = handoff.request(ecfg, got["row"])               # outside every lock, no transaction open: the machine is reached
        except Exception as e:                                    # noqa: BLE001: what the machine said is recorded, never raised
            res = e
        with commit_lock:
            try:
                out = handoff.requested(conn, hid, res, cfg=ecfg, request_id=got["request"])
                conn.commit()
            except Exception:
                conn.rollback()
                raise
        if out["stop"]:
            handoff.forget_request(ecfg, got["row"])              # it may be stored there: dropped, nothing held
        push = _push_approval(hid) if out["state"] == "awaiting" else None
        p = _ho_public(hid)
        return {"state": out["state"], "error": out["error"], "words": (p or {}).get("said"), "push": push, "handoff": p}

    def _push_approval(hid: int) -> dict:
        """The approval's notification (`handoff.approval_notice`) to every subscribed device, on a connection of its own and
        outside every lock. {sent, devices} or {error: the exception's kind}: a failure is one `handoff-push` Log row, never
        the send's."""
        c = connect(db_file)
        try:
            row = handoff.get(c, hid)
            c.commit()
            if row is None:
                return {"sent": 0, "devices": 0}
            try:
                r = app_push.send_all(c, eff_cfg(), handoff.approval_notice(row), transport=app.state.push_transport)
                return {"sent": r.get("sent", 0), "devices": r.get("devices", 0)}
            except Exception as e:                                # noqa: BLE001: the request stands; the card shows it
                with contextlib.suppress(Exception):
                    c.rollback()
                    begin_write(c)
                    log_run(c, "handoff-push", 0, ok=False, summary=f"h{hid}", error=type(e).__name__)
                    c.commit()
                return {"error": type(e).__name__}
        finally:
            c.close()

    @app.post("/api/handoffs/{hid}/approve")
    def handoff_approve(hid: int, body: dict):
        """His approval (hand-off approval §7): {request_id (the request the page's approval was made for), id,
        authenticator_data, client_data_json, signature (the WebAuthn assertion, each base64url of at most 2,048
        characters)}. One approve or refuse of a hand-off at a time (409 busy). Inside that: his press counted first; Settings
        read again (a machine switched off, or the folder the request was confirmed against gone or changed: the request is
        dropped there with a stop and the card is a draft again, 409 {why: machine_off | folder_changed}); then the row CLAIMED
        in one short write (`handoff.claim`: `awaiting` that very request → `starting`), committed, so a Refuse or a lapse can
        no longer meet it; only then the assertion passed to the machine's `approve` with nothing held (`handoff.approve`'s
        one caller; the MACHINE verifies it against a key in its own file); then `handoff.approved` records what it did. A
        row not awaiting answers {already: state} and reaches no machine. {state, error, words, handoff}: running; awaiting
        again (not_approved: he may try again); a draft again (the reason); failed (the launch had begun); starting (the
        answer was lost, or its write failed: the poll settles it). 409 {why: off | busy | stale | no_request | machine_off |
        folder_changed}; 404 gone; 400 {why: assertion}."""
        off = _ho_off()
        if off is not None:
            return off
        rid = body.get("request_id") if isinstance(body, dict) else None
        assertion = handoff.clean_assertion({k: v for k, v in body.items() if k != "request_id"}) if isinstance(body, dict) else None
        if assertion is None or type(rid) is not int or not 0 < rid < 2 ** 31:
            return JSONResponse({"detail": "That approval is not one the machine can read, so nothing was sent.", "why": "assertion"},
                                status_code=400)
        ecfg = eff_cfg()
        with handoff.held(hid) as mine:
            if not mine:
                return JSONResponse({"detail": HANDOFF_WHY["busy"], "why": "busy"}, status_code=409)
            c = _read_conn()
            try:
                row = handoff.get(c, hid)
            finally:
                c.close()
            if row is None:
                return JSONResponse({"detail": HANDOFF_WHY["gone"], "why": "gone"}, status_code=404)
            if row["state"] != "awaiting":
                return {"already": row["state"], "state": row["state"], "handoff": _ho_public(hid)}
            _press_first()
            why = handoff.changed_since(ecfg, row) if row.get("request_id") == rid else None
            if why is not None:                                   # Settings changed under the request: dropped, never approved
                handoff.forget_request(ecfg, row)
                with commit_lock:
                    try:
                        handoff.withdraw(conn, hid, rid, why)
                        conn.commit()
                    except Exception:
                        conn.rollback()
                        raise
                words = handoff_machines.WORDS["machine_off"].format(machine=row.get("machine") or "That machine") \
                    if why == "machine_off" else handoff.SAID["folder_changed"]
                return JSONResponse({"detail": words, "why": why, "state": "draft", "handoff": _ho_public(hid)}, status_code=409)
            with commit_lock:
                try:
                    got = handoff.claim(conn, hid, rid)
                    conn.commit()
                except handoff.Stale as e:
                    conn.rollback()
                    return _ho_stale(e)
                except Exception:
                    conn.rollback()
                    raise
            if "already" in got:
                return {"already": got["already"], "state": got["already"], "handoff": _ho_public(hid)}
            try:
                res = handoff.approve(ecfg, row, assertion)       # outside every lock: the machine verifies and starts
            except Exception as e:                                # noqa: BLE001: what the machine said is recorded, never raised
                res = e
            with commit_lock:
                try:
                    out = handoff.approved(conn, hid, res, credential_id=assertion["id"], request_id=rid)
                    conn.commit()
                except Exception:
                    conn.rollback()                               # the row stays `starting`: the poll finds the run
                    raise
            if out["stop"]:
                handoff.forget_request(ecfg, row)                 # a machine switched off: its request dropped, nothing held
        p = _ho_public(hid)
        if out["error"] == "machine_off":
            return JSONResponse({"detail": handoff_machines.WORDS["machine_off"].format(machine=row.get("machine") or "That machine"),
                                 "why": "machine_off", "state": out["state"], "handoff": p}, status_code=409)
        return {"state": out["state"], "error": out["error"], "words": (p or {}).get("said"), "handoff": p}

    @app.post("/api/handoffs/{hid}/refuse")
    def handoff_refuse(hid: int):
        """His refusal: `handoff.refuse` (the request's `stop` with nothing held, then the card a draft again with "Not
        approved. Nothing ran."). Works with hand-offs off (as Stop). His press is counted first. {state, error, words,
        handoff}; 409 {why: not_awaiting | busy (an approve in flight, or the row `starting`)}; 404 gone."""
        with handoff.held(hid) as mine:
            if not mine:
                return JSONResponse({"detail": HANDOFF_WHY["busy"], "why": "busy"}, status_code=409)
            c = _read_conn()
            try:
                row = handoff.get(c, hid)
            finally:
                c.close()
            if row is None:
                return JSONResponse({"detail": HANDOFF_WHY["gone"], "why": "gone"}, status_code=404)
            if row["state"] == "starting":                        # an approval of it is on its way to the machine
                return _ho_stale(handoff.Stale("busy"))
            if row["state"] != "awaiting":
                return _ho_stale(handoff.Stale("not_awaiting"))
            _press_first()
            try:
                out = handoff.refuse(eff_cfg(), db_file, hid)
            except handoff.Stale as e:
                return _ho_stale(e)
        p = _ho_public(hid)
        return {"state": out["state"], "error": out["error"], "words": (p or {}).get("said"), "handoff": p}

    @app.post("/api/handoffs/{hid}/copy")
    def handoff_copy(hid: int):
        """He copied the prompt: `copied_at` only (nothing leaves the machine, no task changes). Not a press. {handoff}."""
        off = _ho_off()
        if off is not None:
            return off
        with commit_lock:
            try:
                handoff.copy(conn, hid)
                conn.commit()
            except handoff.Stale as e:
                conn.rollback()
                return _ho_stale(e)
            except Exception:
                conn.rollback()
                raise
        return {"handoff": _ho_public(hid)}

    @app.post("/api/handoffs/{hid}/stop")
    def handoff_stop(hid: int):
        """Stop a session he sent (`handoff.stop`: read, commit, the machine's stop with nothing held, one short write); it
        works with hand-offs off, as the poll does. Not a press. {stopping, why, handoff}; 409 {why: not_live}; 404 gone."""
        try:
            out = handoff.stop(eff_cfg(), db_file, hid)
        except handoff.Stale as e:
            return _ho_stale(e)
        return dict(out, handoff=_ho_public(hid))

    @app.post("/api/handoff/machines/{name}/check")
    def handoff_machine_check(name: str):
        """Check now: a fresh readiness check of one machine (its describe, then a check of each folder), no lock held. Not a
        press. {name, ready}; 404 for a machine the config does not name; 409 off."""
        off = _ho_off()
        if off is not None:
            return off
        ecfg = eff_cfg()
        m = handoff_machines.machine(ecfg, name)
        if m is None:
            return JSONResponse({"detail": handoff_machines.WORDS["no_route"], "why": "gone"}, status_code=404)
        r = handoff_machines.ready(ecfg, m["name"], fresh=True)
        return {"name": m["name"], "ready": handoff._ready_public(r, None), "folders": r.get("folders")}

    # ---- hand-off approval: machines switched on or off, folders and passkeys, each in Settings alone (design §6.2, §7) ----
    # Folders are the Settings value `handoff.folders`, written only here (and checked by `folders_problem` when the generic
    # PUT /api/settings carries it); a machine's `check` reads a path and its repository, writes nothing and starts nothing.
    # The passkeys table is what the page may ask for and show: it is NOT what a machine trusts (its own file is).
    FOLDER_EDIT = ("where", "may", "budget_usd", "hours", "projects", "only_here", "look_first", "allow", "model", "default_branch")
    FOLDER_ADD = ("path", "where", "may", "budget_usd", "hours", "projects", "only_here", "look_first", "allow", "model")
    FOLDER_WHY = {"no_default_branch": "The machine named no default branch for that folder, so nothing was saved.",
                  "no_repo": "The machine read no repository for that folder, so nothing was saved.",
                  "fields": "A folder takes only its own settings; its path, machine and repository come from the machine.",
                  "gone": "Settings has no such folder on that machine."}
    PASSKEY_WHY = {"credential_id": "That passkey's id cannot be read.", "key": "That is not a passkey key Factotum can use.",
                   "label": "A passkey's name must be 1 to 40 plain characters.", "taken": "That passkey is stored already.",
                   "gone": "That passkey is gone."}

    def _machine_or_404(ecfg: dict, name: str):
        m = handoff_machines.machine(ecfg, name)
        if m is None:
            return None, JSONResponse({"detail": handoff_machines.WORDS["no_route"], "why": "gone"}, status_code=404)
        return m, None

    def _folders_now() -> list:
        v = C.value(eff_cfg(), "handoff.folders")
        return [dict(x) for x in v if isinstance(x, dict)] if isinstance(v, list) else []

    def _save_folders(value: list, i: int):
        """The folders value written under commit_lock once the entry the route touched (`value[i]`) is one `folder_entry`
        keeps and no other entry of its machine holds its key (`entry_problem`); the other entries are kept as they are (an
        orphan of a machine the file no longer names stays, unoffered, until removed). A 400 with the sentence, and nothing
        written, when it cannot be kept."""
        why = handoff_machines.entry_problem(eff_cfg(), value, i)
        if why:
            return JSONResponse({"detail": handoff_machines.WORDS[why], "why": why}, status_code=400)
        set_setting(conn, "handoff.folders", value)
        return None

    def _machine_error(e, name: str) -> JSONResponse:
        words = handoff_machines.WORDS.get(e.why, handoff_machines.WORDS["bad_reply"])
        return JSONResponse({"detail": words.format(machine=name, n=handoff_machines.timeout_s(eff_cfg())), "why": e.why},
                            status_code=409)

    @app.get("/api/handoff/machines")
    def handoff_machines_list():
        """Every configured machine with its cached readiness (Settings → Hand-off, the sheet's picker): {machines: [{name,
        route, off, ready, limits, approvers, folders, file_folders, context_indexed, problem}], orphans: [{machine, key,
        path}] (stored folders of a machine the file no longer names: never offered, listed for Remove), enabled}. Reads
        only; no machine is reached."""
        return {"machines": _handoff_machines(eff_cfg()), "orphans": handoff_machines.orphans(eff_cfg()),
                "enabled": handoff_machines.enabled(eff_cfg())}

    @app.post("/api/handoff/machines/{name}/enabled")
    def handoff_machine_enabled(name: str, body: dict):
        """A machine switched on or off for hand-offs (`handoff.machines_off`): {on: bool}. An off machine is offered for no
        draft, is not checked and takes no request; a run already there is still followed and can be stopped. {machines};
        404 for a machine the file does not name; 400 for a bad body."""
        on = body.get("on") if isinstance(body, dict) else None
        if type(on) is not bool or set(body) != {"on"}:
            return JSONResponse({"detail": "Say on as true or false.", "why": "body"}, status_code=400)
        ecfg = eff_cfg()
        m, err = _machine_or_404(ecfg, name)
        if err is not None:
            return err
        with commit_lock:
            try:
                now = C.value(eff_cfg(), "handoff.machines_off")
                names = [x for x in (now if isinstance(now, list) else []) if isinstance(x, str)
                         and (handoff_machines.machine(eff_cfg(), x) or {}).get("name") != m["name"]]
                if not on:
                    names.append(m["name"])
                why = handoff_machines.machines_off_problem(eff_cfg(), names)
                if why:
                    conn.rollback()
                    return JSONResponse({"detail": handoff_machines.WORDS[why], "why": why}, status_code=400)
                set_setting(conn, "handoff.machines_off", names)
                conn.commit()
            except Exception:
                conn.rollback()
                raise
        return {"machines": _handoff_machines(eff_cfg())}

    @app.post("/api/handoff/machines/{name}/folders/check")
    def handoff_folder_check(name: str, body: dict):
        """Check a path for a folder: the machine's `check` (it writes and starts nothing), no lock held. {ok, why, said,
        clean, ignored, path, remote_url (others' text, never a link), default_branch, repo, key (the name it would be
        saved under)}. 400 {why: path} for a path that is not a whole path; 404 for a machine the file does not name; 409
        off or the machine's own failure (its sentence)."""
        off = _ho_off()
        if off is not None:
            return off
        path = body.get("path") if isinstance(body, dict) else None
        if not isinstance(path, str) or not handoff_machines._path_ok(path):
            return JSONResponse({"detail": handoff_machines.WORDS["folder_path"], "why": "path"}, status_code=400)
        ecfg = eff_cfg()
        m, err = _machine_or_404(ecfg, name)
        if err is not None:
            return err
        try:
            ch = handoff_machines.check_path(ecfg, m["name"], path)
        except handoff_machines.MachineError as e:
            return _machine_error(e, m["name"])
        return dict(ch, key=handoff_machines.new_key(ecfg, m["name"], ch["repo"]) if ch["repo"] else None)

    @app.post("/api/handoff/machines/{name}/folders")
    def handoff_folder_add(name: str, body: dict):
        """Add a folder: the machine's `check` of the path first (no lock held), then its repository, default branch and real
        path filled from what the machine read (never typed), a key made from the repository's name (unique on that
        machine), the card's defaults from the body, the whole value checked and saved. A path the machine refuses, one
        with no default branch or no repository, is a 400 with the sentence and nothing saved. {folder, machines}."""
        off = _ho_off()
        if off is not None:
            return off
        if not isinstance(body, dict) or set(body) - set(FOLDER_ADD) or "path" not in body:
            return JSONResponse({"detail": FOLDER_WHY["fields"], "why": "fields"}, status_code=400)
        path = body["path"]
        if not isinstance(path, str) or not handoff_machines._path_ok(path):
            return JSONResponse({"detail": handoff_machines.WORDS["folder_path"], "why": "path"}, status_code=400)
        ecfg = eff_cfg()
        m, err = _machine_or_404(ecfg, name)
        if err is not None:
            return err
        try:
            ch = handoff_machines.check_path(ecfg, m["name"], path)
        except handoff_machines.MachineError as e:
            return _machine_error(e, m["name"])
        if not ch["ok"]:
            return JSONResponse({"detail": ch["said"], "why": ch["why"]}, status_code=400)
        if not ch["default_branch"]:
            return JSONResponse({"detail": FOLDER_WHY["no_default_branch"], "why": "no_default_branch"}, status_code=400)
        if not ch["repo"]:
            return JSONResponse({"detail": FOLDER_WHY["no_repo"], "why": "no_repo"}, status_code=400)
        with commit_lock:
            try:
                ecfg = eff_cfg()
                entry = {k: v for k, v in body.items() if k != "path"}
                entry.update(machine=m["name"], key=handoff_machines.new_key(ecfg, m["name"], ch["repo"]), path=ch["path"] or path,
                             repo=ch["repo"], default_branch=ch["default_branch"])
                value = _folders_now() + [entry]
                bad = _save_folders(value, len(value) - 1)
                if bad is not None:
                    conn.rollback()
                    return bad
                conn.commit()
            except Exception:
                conn.rollback()
                raise
        cleaned = handoff_machines.folder_entry(entry, eff_cfg())
        return {"folder": cleaned, "machines": _handoff_machines(eff_cfg())}

    @app.put("/api/handoff/machines/{name}/folders/{key}")
    def handoff_folder_edit(name: str, key: str, body: dict):
        """Change a folder's defaults (where, may, budget_usd, hours, projects, only_here, look_first, allow, model) or its
        default branch (a branch name the wrapper takes). Its path, machine, key and repository are the machine's and are
        not taken here: a new path is remove and add. {folder, machines}; 400 with the sentence and nothing written; 404 for
        no such folder."""
        if not isinstance(body, dict) or set(body) - set(FOLDER_EDIT):
            return JSONResponse({"detail": FOLDER_WHY["fields"], "why": "fields"}, status_code=400)
        ecfg = eff_cfg()
        m, err = _machine_or_404(ecfg, name)
        if err is not None:
            return err
        with commit_lock:
            try:
                value = _folders_now()
                i = next((n for n, x in enumerate(value) if x.get("key") == key
                          and (handoff_machines.machine(eff_cfg(), x.get("machine")) or {}).get("name") == m["name"]), None)
                if i is None:
                    conn.rollback()
                    return JSONResponse({"detail": FOLDER_WHY["gone"], "why": "gone"}, status_code=404)
                value[i] = dict(value[i], **body)
                bad = _save_folders(value, i)
                if bad is not None:
                    conn.rollback()
                    return bad
                conn.commit()
            except Exception:
                conn.rollback()
                raise
        return {"folder": handoff_machines.folder_entry(value[i], eff_cfg()), "machines": _handoff_machines(eff_cfg())}

    @app.delete("/api/handoff/machines/{name}/folders/{key}")
    def handoff_folder_remove(name: str, key: str):
        """Remove a folder from Settings (nothing on the machine changes), also one of a machine the file no longer names
        (an orphan: matched by its stored machine text, case-blind). {machines, orphans}; 404 for no such folder."""
        def holds(x) -> bool:
            if x.get("key") != key:
                return False
            m = handoff_machines.machine(eff_cfg(), name)
            if m is not None:
                return (handoff_machines.machine(eff_cfg(), x.get("machine")) or {}).get("name") == m["name"]
            return isinstance(x.get("machine"), str) and x["machine"].strip().lower() == name.strip().lower() \
                and handoff_machines.is_orphan(eff_cfg(), x)
        with commit_lock:
            try:
                value = _folders_now()
                keep = [x for x in value if not holds(x)]
                if len(keep) == len(value):
                    conn.rollback()
                    return JSONResponse({"detail": FOLDER_WHY["gone"], "why": "gone"}, status_code=404)
                set_setting(conn, "handoff.folders", keep)
                conn.commit()
            except Exception:
                conn.rollback()
                raise
        return {"machines": _handoff_machines(eff_cfg()), "orphans": handoff_machines.orphans(eff_cfg())}

    @app.get("/api/passkeys")
    def passkeys_list():
        """His stored passkeys, oldest first: {passkeys: [{id, credential_id, public, label, added_at}], rp_id: null} (the
        page knows its own host). The `public` point is what he pastes into a machine's file; this table is not what a
        machine trusts. Reads only."""
        from . import passkeys
        c = _read_conn()
        try:
            return {"passkeys": passkeys.rows(c), "rp_id": None}
        finally:
            c.close()

    @app.post("/api/passkeys")
    def passkey_add(body: dict):
        """Store a passkey the page made: {credential_id (base64url), spki (the public key's SubjectPublicKeyInfo, base64url),
        label}. The key must be a P-256 point on the curve. {passkey}; 400 {why: credential_id | key | label | taken}."""
        from . import passkeys
        ok = isinstance(body, dict) and set(body) == {"credential_id", "spki", "label"} and isinstance(body.get("spki"), str) \
            and 0 < len(body["spki"]) <= 400 and re.fullmatch(r"[A-Za-z0-9_-]+={0,2}", body["spki"]) is not None
        try:
            spki = base64.urlsafe_b64decode(body["spki"] + "=" * (-len(body["spki"].rstrip("=")) % 4)) if ok else None
        except (ValueError, TypeError):
            spki = None
        if spki is None:
            return JSONResponse({"detail": PASSKEY_WHY["key"], "why": "key"}, status_code=400)
        with commit_lock:
            try:
                got = passkeys.add(conn, credential_id=body["credential_id"], spki=spki, label=body["label"])
                conn.commit()
            except ValueError as e:
                conn.rollback()
                why = str(e) if str(e) in PASSKEY_WHY else "key"
                return JSONResponse({"detail": PASSKEY_WHY[why], "why": why}, status_code=400)
            except Exception:
                conn.rollback()
                raise
        return {"passkey": got}

    @app.delete("/api/passkeys/{pid}")
    def passkey_remove(pid: int):
        """Remove a stored passkey (a machine's own file still trusts it until he removes it there). {removed}; 404 for none."""
        from . import passkeys
        with commit_lock:
            try:
                gone = passkeys.remove(conn, pid)
                conn.commit()
            except Exception:
                conn.rollback()
                raise
        if not gone:
            return JSONResponse({"detail": PASSKEY_WHY["gone"], "why": "gone"}, status_code=404)
        return {"removed": True}

    @app.post("/api/cards/{card_id}/heard")
    def card_heard(card_id: int, body: CardHeardBody):
        """The page that holds the session heard a card's sentence to its end (or a press cut it short): the card, said to this
        page in clips tagged {card: id} (`_note_card`), is marked heard (`cards.mark_heard`), so "accept" and "discard" by voice
        may act on it. {heard, why}: heard False for a card that waits no more. Not a press. 409 for a session that is not
        live, for a page that does not hold it (`not_holder`) and for a card no clip of this session said (`not_said`):
        nothing marked."""
        sid = body.session_id
        with commit_lock:
            try:
                aloud_session.touch(conn, sid)
                row = _row_of(conn, sid)
                if not _holds(row, body.page_token):
                    raise _Refuse(NOT_HOLDER, "not_holder")
                if not _card_said_here(sid, card_id):
                    raise _Refuse(CARD_NOT_SAID, "not_said")
                card = cards.get(conn, card_id)
                if card is not None and card["kind"] == "finding":     # stage 4: said at a gap; cut: said, not heard (call 12)
                    did = cards.heard(conn, card_id, session_id=sid, cut=body.cut)
                else:
                    did = cards.mark_heard(conn, card_id)
                conn.commit()
            except aloud_session.NotLive as nl:
                conn.rollback()
                return _not_live(nl)
            except _Refuse as e:
                conn.rollback()
                return _refused(e)
            except Exception:
                conn.rollback()
                raise
        return {"heard": bool(did), "why": None if did else "not_waiting"}

    @app.get("/api/assistant/strip")
    def assistant_strip():
        """The live session's last four exchanges (`convo.strip`): {session_id, strip, from_others} (["said"] when a row's said
        text may quote others' words: draw it as data). A row's `rejected` is always a list; a model turn's sentences that
        were not said come under `not_said`. A row's `staged` is the fast path's change only: a Claude turn shows False even
        when it staged, so the page's Take back keys off the TRAY (rows of origin `assistant` above the turn's revision),
        never off `staged`. `thread_id`: the session's own chat thread (the Chat tab's read-only record), or null before its
        first recorded turn. Reads only, on a connection of its own; 409 with no live session (an ended session's record is
        the Chat tab's, read-only: plan 2B)."""
        c = _read_conn()
        try:
            lv = aloud_session.live(c)
            if lv is None:
                return _no_live()
            rows_ = []
            for r in aloud_convo.strip(c, lv["id"], 4):
                if "rejected" in r:                  # a session row's object {seq, not_said} never reaches a list reader
                    r = dict(r)
                    r["rejected"], ns = chat.rejected_of(r["rejected"])
                    if ns is not None:
                        r["not_said"] = ns
                rows_.append(r)
            th = c.execute("SELECT t.id FROM aloud_sessions s JOIN chat_threads t ON t.id = s.thread_id AND t.origin = ? WHERE s.id = ?",
                           (chat.SESSION_ORIGIN, lv["id"])).fetchone()
            return {"session_id": lv["id"], "strip": rows_, "from_others": ["said"] if any(r.get("others") for r in rows_) else [],
                    "thread_id": th[0] if th else None}
        finally:
            c.close()

    def _walk_rows(c, ecfg: dict, today, w: dict | None, tray_entries) -> dict | None:
        """A live session walk as the stack draws it: {id, kind, rev, title, rows: [{n, task_id, key, name, fact, state, read,
        staged, changed}]} (`walk.snapshot`'s items, the names and dates read now, `staged` when a tray row is about the task,
        `changed` the snapshot's: changed since the walk began by anything not the session's own doing), or
        None for none or an ENDED walk (a later Apply would read there as someone else's change: item 5g)."""
        if w is None or w["ended_at"] or w["kind"] not in ("list", "one"):
            return None
        snap = walk.snapshot(c, ecfg, today, w["id"])
        ids = [it["task_id"] for it in snap["items"] if it["task_id"] is not None]
        ts = {r["id"]: r for r in rows(c, "SELECT * FROM tasks WHERE id IN (SELECT value FROM json_each(?))",
                                          (json.dumps(ids),))} if ids else {}
        staged = {e.get("task_id") for _, e, _ in tray_entries if isinstance(e, dict)}
        out = []
        for it in snap["items"]:
            t = ts.get(it["task_id"]) or {}
            d = definitions.due_day(t.get("due"), ecfg) if t.get("due") else None
            out.append({"n": it["n"], "task_id": it["task_id"], "key": it["key"], "name": t.get("name"),
                        "fact": {"due": d.isoformat() if d else None, "class": definitions.due_class(t, today, ecfg) if t else None},
                        "state": it["state"], "read": it["read"], "staged": it["task_id"] in staged, "changed": bool(it["changed"])})
        title = (snap.get("view") or {}).get("view") if w["kind"] == "list" else "one"
        return {"id": w["id"], "kind": w["kind"], "rev": w["rev"], "title": title, "rows": out, "_snap": snap, "_tasks": ts}

    @app.get("/api/assistant/walk")
    def assistant_walk():
        """The live session's walks as the stack draws them: {session_id, id, rev, kind, title, cursor_n, working, pending,
        front_options}: the current walk's id, revision, kind and title (a list's view name, or "one"), the focus's number,
        the working list and the pending one ({id, kind, rev, title, rows}, or null), and the options a decision on the task
        in focus has (`session_walks.OFFERS` as they apply to it now). Stage 3: `stepping` (the working list steps), `state`
        (its item | checkpoint | end) and `counts` {total, left, looked, cap} (`cap` Review's Items per sitting, the
        checkpoint), null with no live working list. Reads only, on a connection of its own; 409 with no live session; an
        ended walk is never served."""
        ecfg = eff_cfg()
        today = review_queue.today(ecfg)
        c = _read_conn()
        try:
            lv = aloud_session.live(c)
            if lv is None:
                return _no_live()
            row = _row_of(c, lv["id"])
            out = {"session_id": lv["id"], "id": None, "rev": None, "kind": None, "title": None, "cursor_n": None,
                   "working": None, "pending": None, "front_options": [], "from_others": [],
                   "stepping": False, "state": None, "counts": None}
            if not row["walks_open"]:
                return out
            entries = tray.read(c)["entries"]
            cache: dict = {}

            def view(wid):
                if wid not in cache:
                    cache[wid] = _walk_rows(c, ecfg, today, _walk_of(c, wid), entries) if wid is not None else None
                return cache[wid]
            cur = aloud_focus.current(c, ecfg, today, lv["id"]) if row["mode"] == "assist" else None
            now_w = view(row["walk_id"]) if row["mode"] == "assist" else None
            if now_w is not None:
                out.update(id=now_w["id"], rev=now_w["rev"], kind=now_w["kind"], title=now_w["title"])
                out["cursor_n"] = cur["n"] if cur else None
                out["front_options"] = _front_options(now_w, cur, entries)
            for k, wid in (("working", row["list_walk_id"]), ("pending", row["pending_walk_id"])):
                v = view(wid)
                out[k] = {x: v[x] for x in ("id", "kind", "rev", "title", "rows")} if v is not None else None
            wv = view(row["list_walk_id"])                       # stage 3: how the working list stands, stepping or not
            if wv is not None:
                wrow = _walk_of(c, row["list_walk_id"])
                out["stepping"] = bool(wrow["stepping"])
                out["state"] = wv["_snap"]["state"] if wv["_snap"]["state"] in ("item", "checkpoint", "end") else "end"
                out["counts"] = {"total": wv["_snap"]["counts"]["total"], "left": wv["_snap"]["counts"]["left"],
                                 "looked": wrow["looked"], "cap": review_pass._cap(ecfg)}
            if any((out[k] or {}).get("rows") for k in ("working", "pending")):
                out["from_others"] = ["names"]          # task names may come from others' text (a mail, Canvas): draw as data
            return out
        finally:
            c.close()

    WALK_TO = ("next", "back", "continue", "first", "end")
    WALK_BODY = "to is next, back, continue, first or end; next and back name the key they move from."

    def _not_live_walk(e: aloud_session.NotLive) -> JSONResponse:
        return JSONResponse({"detail": str(e), "why": "not_live", "ended": e.why, "live": aloud_session.public(e.live)}, status_code=409)

    def _session_walk(c, sid: int, walk_id: int) -> dict:
        """The live walk `walk_id` when it is one of session `sid`'s own (a `list` or a `one`), inside the route's write;
        else _Refuse not_session_walk (Review's pass, another session's walk, an ended one, none)."""
        w = _walk_of(c, walk_id)
        if w is None or w["session_id"] != sid or w["kind"] not in ("list", "one") or w["ended_at"]:
            raise _Refuse(aloud_assist.SAID["moved"], "not_session_walk")
        return w

    def _walk_said(sid: int, ecfg: dict, today, holder: bool) -> dict:
        """A walk route's answer after its commit, read on a connection of the route's own: {focus, clips} to the page that
        holds the session (the focus line tagged {focus: token}; at a pause or the end their sentences, untagged), {remote:
        true, focus: {id, name, n, said_here}} to any other."""
        c = _read_conn()
        try:
            cur = aloud_focus.current(c, ecfg, today, sid)
            if not holder:
                return {"remote": True, "focus": _focus_public(c, cur)}
            if cur is not None:
                return {"focus": cur, "clips": _focus_clips(sid, c, ecfg, today, cur)}
            texts = []
            lst = aloud_focus.stepping_list(c, sid)
            if lst is not None:                                  # nothing in front: the stepped list's pause, or its end
                at = aloud_focus._where(c, ecfg, today, lst["id"])
                if at["state"] == "checkpoint":
                    texts = [aloud_assist.SAID["checkpoint"].format(N=spoken.view_count(at["looked"]))]
                elif not tray.read(c)["entries"]:
                    texts = [aloud_assist.SAID["step_end"]]
                else:
                    texts = [aloud_assist.SAID["step_end"], aloud_assist._staged_words(c), aloud_assist.SAID["apply_hint"]]
            pairs = aloud_clips.reply_parts(texts)
            return {"focus": None, "clips": _clip_list(pairs, _voice_name(ecfg)) if pairs else []}
        finally:
            c.close()

    @app.post("/api/assistant/walk/{walk_id}/move")
    def assistant_walk_move(walk_id: int, body: AssistMoveBody):
        """A hand moves a session's list (stage 3, design §5.16; Planner's call 23): `to` next / back (from the key the page drew
        in front: `from`), continue (on from the pause), first, or end. While the list steps it moves from its own cursor
        and is current again; `end` ends a list or a walk of one `finished`. A counted press, in the same write. {status,
        focus, clips} to the page that holds the session (the focus line's clips tagged {focus: token}; at the pause or the
        end their sentences), {status, remote: true, focus} to any other; status ok | checkpoint | end. 409 {why}:
        not_live (a session that is not the live one), not_session_walk (Review's pass, another session's walk, an ended
        one), moved (`from` is not what is in front, or back at the first: nothing moved, no press), not_stepping (a list
        that does not step, or a walk of one, for anything but end); 400 for a bad `to`."""
        if body.to not in WALK_TO or (body.to in ("next", "back") and body.from_ is not None and len(body.from_) > 40):
            return JSONResponse({"detail": WALK_BODY}, status_code=400)
        ecfg = eff_cfg()
        today = review_queue.today(ecfg)
        sid = body.session_id
        status = "ok"
        with commit_lock:
            try:
                aloud_session.touch(conn, sid)
                row = _row_of(conn, sid)
                if not row["assist_ok"]:
                    raise _Refuse(REVIEW_ONLY, "review_only")
                holder = _holds(row, body.page_token)
                w = _session_walk(conn, sid, walk_id)
                if body.to == "end":
                    walk.move(conn, ecfg, today, walk_id, "end", by="page", kind=w["kind"])
                    status = "end"
                else:
                    if w["kind"] != "list" or not w["stepping"] or row["list_walk_id"] != walk_id:
                        raise _Refuse(aloud_assist.SAID["not_stepping"], "not_stepping")
                    if body.to in ("next", "back"):
                        _, P = walk.read(conn, ecfg, today, w)
                        if (body.from_ or None) != P.cursor:
                            raise _Refuse(aloud_assist.SAID["moved"], "moved")
                    got = aloud_focus.walk_move(conn, ecfg, today, sid, body.to, by="page")
                    if got["status"] == "not_stepping":
                        raise _Refuse(aloud_assist.SAID["not_stepping"], "not_stepping")
                    if got["status"] in ("first", "moved"):        # back at the first, or a cursor not where it was read
                        raise _Refuse(aloud_assist.SAID["at_first" if got["status"] == "first" else "moved"], got["status"])
                    status = got["status"]
                _pressed()
            except aloud_session.NotLive as nl:
                conn.rollback()
                return _not_live_walk(nl)
            except _Refuse as e:
                conn.rollback()
                return _refused(e)
            except (walk.NoWalk, walk.Ended, walk.Refused):
                conn.rollback()
                return JSONResponse({"detail": aloud_assist.SAID["moved"], "why": "not_session_walk"}, status_code=409)
            except Exception:
                conn.rollback()
                raise
            conn.commit()
        _drop_claude(sid)
        return dict(_walk_said(sid, ecfg, today, holder), status=status)

    @app.post("/api/assistant/walk/{walk_id}/decide")
    def assistant_walk_decide(walk_id: int, body: AssistDecideBody):
        """A hand decides on a task of a session's walk (stage 3, Planner's call 23: the stack's focus row offers its
        `front_options`): `option` one of `session_walks.OFFERS`, `args` a Later's {until}; staged through `walk.decide`
        (origin page), so on a stepping list a decision on the task in front moves on (`advanced`). A counted press, in the
        same write. {keys, removed, advanced, focus, clips | remote, tray}. 409 {why} not_live, not_session_walk, moved (the
        walk moved meanwhile); 400 {detail} for an option it refuses (its words)."""
        if body.option not in session_walks.OFFERS:
            return JSONResponse({"detail": session_walks.WORDS["not_offered"]}, status_code=400)
        ecfg = eff_cfg()
        today = review_queue.today(ecfg)
        sid = body.session_id
        with commit_lock:
            try:
                aloud_session.touch(conn, sid)
                row = _row_of(conn, sid)
                if not row["assist_ok"]:
                    raise _Refuse(REVIEW_ONLY, "review_only")
                holder = _holds(row, body.page_token)
                w = _session_walk(conn, sid, walk_id)
                res = walk.decide(conn, ecfg, today, walk_id, body.key, body.option, args=body.args, origin="page", by="page", kind=w["kind"])
                _pressed()
            except aloud_session.NotLive as nl:
                conn.rollback()
                return _not_live_walk(nl)
            except _Refuse as e:
                conn.rollback()
                return _refused(e)
            except (walk.NoWalk, walk.Ended):
                conn.rollback()
                return JSONResponse({"detail": aloud_assist.SAID["moved"], "why": "not_session_walk"}, status_code=409)
            except walk.Stale:
                conn.rollback()
                return JSONResponse({"detail": aloud_assist.SAID["moved"], "why": "moved"}, status_code=409)
            except (session_walks.Refused, session_walks.Gone) as x:
                conn.rollback()
                return JSONResponse({"detail": str(x) if str(x) in session_walks.WORDS.values() else session_walks.WORDS["not_offered"]},
                                    status_code=400)
            except Exception:
                conn.rollback()
                raise
            conn.commit()
        advanced = bool(res.get("advanced"))
        if advanced:
            _drop_claude(sid)
        said = _walk_said(sid, ecfg, today, holder)
        if holder and not advanced:
            said["clips"] = []                                   # nothing moved: the line in front is not said again
        c = _read_conn()
        try:
            t = tray.read(c)
        finally:
            c.close()
        return dict(said, keys=list(res.get("keys") or []), removed=list(res.get("removed") or []), advanced=advanced, tray=t)

    def _front_options(w: dict, cur: dict | None, entries) -> list[str]:
        """The options of `session_walks.OFFERS` a decision on the task in focus has now: an open task's done, drop, later,
        pin or unpin, longterm or not_longterm; a closed one's reopen; undecide while one is staged on it."""
        if not cur or cur.get("task_id") is None:
            return []
        t = w["_tasks"].get(cur["task_id"])
        if not t:
            return []
        state = next((it["state"] for it in w["_snap"]["items"] if it["key"] == cur["key"]), None)
        if t["status"] != "open":
            opts = ["reopen"]
        else:
            opts = ["done", "drop", "later", "unpin" if definitions.top_rank(t) is not None else "pin",
                    "not_longterm" if t.get("longterm") else "longterm"]
        if state == "decided" and any(m.get("decides") == cur["key"] for _, _, m in entries):
            opts.append("undecide")
        return opts

    @app.get("/api/aloud/voices")
    def aloud_voices():
        """{voices, voice, why}: the voices the installed model offers, listed from its voices file (`speech.voice_names`);
        starts no worker (2026-11-21: asking the worker loaded the model on every visit to Settings). No session needed;
        `voices: []` with `why` when speech is not ready or the file cannot be listed."""
        ecfg = eff_cfg()
        why = speech.ready(ecfg)
        if why:
            return {"voices": [], "voice": _voice_name(ecfg), "why": why}
        names = speech.voice_names(ecfg)
        return {"voices": names, "voice": _voice_name(ecfg), "why": None if names else VOICES_UNLISTED}

    @app.post("/api/aloud/sample")
    def aloud_sample(body: AloudSampleBody):
        """{clips}: the sample sentence in `voice` (else Settings' voice), so a voice can be heard before Review aloud is
        switched on. 400 when speech is not ready or the voice's name is not one."""
        ecfg = eff_cfg()
        why = speech.ready(ecfg)
        if why:
            return JSONResponse({"detail": why}, status_code=400)
        name = body.voice if body.voice is not None else _voice_name(ecfg)
        if not C.VOICE_RE.fullmatch(name):
            return JSONResponse({"detail": "not a voice's name"}, status_code=400)
        return {"clips": _clip_list([("sample", aloud_session.SAID["sample"])], name)}

    @app.get("/api/settings")
    def settings():
        st = get_settings(conn)
        ecfg = C.effective(cfg, st)
        return {
            "config_file": cfg.get("_path"),
            "starter": bool(cfg.get("_starter")),
            "keys": C.SETTINGS_KEYS,
            "overrides": {k: v for k, v in st.items() if k in C.SETTINGS_KEYS},
            "effective": {k: C.value(ecfg, k) for k in C.SETTINGS_KEYS},
            "projects": C.get(ecfg, "taxonomy.projects", []),
            "accounts": [dict(a, roles=json.loads(a["roles_json"])) for a in rows(conn, "SELECT * FROM accounts ORDER BY id")],
            "sources": {k: {"enabled": C.value(ecfg, f"sources.{k}.enabled")} for k in ("plaud", "canvas", "mail", "calendar")},
            "sinks": {k: {"enabled": C.value(ecfg, f"sinks.{k}.enabled")} for k in ("notion_notes", "notion_tasks_mirror")},
            # "missing" / "signed_out" when a ripple or filing run found today that Claude cannot run on this machine
            "claude_unavailable": claude_runner.unavailable_today(conn, date.today()),
            # stage 4: his own sources as the file declares them (Settings → Sources; `sources` above is the inputs' switches)
            "assistant_sources": _assistant_sources(ecfg),
            # stage 5: Settings → Hand-off (read only: machines live in the file); readiness only as cached, never checked here
            "handoff": _handoff_settings(ecfg),
            # task stats 1s: "Read what Canvas still knows" (Settings → Stats)
            "stats_canvas": _stats_canvas(st),
            # task stats 1b: tagging in Settings → Stats, the CHEAP part only (tagging.settings_brief: no pass over the tasks;
            # "full": false); the full view is GET /api/stats/tags. Null when it cannot be read
            "stats_tags": _stats_tags_or_none(brief=True),
            # task stats 2: the public page's overview for Settings → Stats (visibility read-only, the reminder's keys); null on failure
            "stats_public": _stats_public_or_none(),
        }

    def _stats_public_or_none() -> dict | None:
        """stats_publish.overview on a read connection, or None: never takes Settings down (the error's TYPE only)."""
        try:
            return _sp_read(stats_publish.overview)
        except Exception as e:                        # noqa: BLE001
            print(f"stats_public failed: {type(e).__name__}", file=sys.stderr)
            return None

    def _stats_tags(brief: bool = False) -> dict:
        """tagging.settings_view (or, with `brief`, settings_brief) on a `query_only` connection of its own (never the shared
        one), with `scheduler` filled."""
        ecfg = eff_cfg()
        c = _read_conn()
        try:
            out = (tagging.settings_brief if brief else tagging.settings_view)(c, ecfg, definitions.today(ecfg))
        finally:
            c.close()
        out["scheduler"] = getattr(app.state, "scheduler", None) is not None
        return out

    def _stats_tags_or_none(brief: bool = False) -> dict | None:
        """The view, or None when it cannot be read: a write that committed never answers 500 for its view (fix round 1)."""
        try:
            return _stats_tags(brief)
        except Exception as e:                        # never takes Settings down; the TYPE only (a message may hold a task's text)
            print(f"stats_tags failed: {type(e).__name__}", file=sys.stderr)
            return None

    def _stats_canvas(st: dict) -> dict:
        """{scheduler: a scheduler runs here, token: CANVAS_TOKEN is set, requested: the asked read's stamp or null, last: the newest
        `canvas_states` run as {at, ok, line} (line its summary when it went well; never its error) or null}."""
        req = st.get("state.stats.canvas_read")
        last = rows(conn, "SELECT started_at, ok, summary FROM runs WHERE kind = 'canvas_states' ORDER BY id DESC LIMIT 1")
        return {"scheduler": getattr(app.state, "scheduler", None) is not None, "token": bool(os.environ.get("CANVAS_TOKEN")),
                "requested": req.get("requested") if isinstance(req, dict) and isinstance(req.get("requested"), str) else None,
                "last": {"at": last[0]["started_at"], "ok": bool(last[0]["ok"]), "line": last[0]["summary"] if last[0]["ok"] else None} if last else None}

    def _handoff_settings(ecfg: dict) -> dict:
        """{enabled_problem: the sentence why the switch cannot be on, or null; machines: GET /api/handoff/machines' rows}."""
        ms = _handoff_machines(ecfg)
        return {"enabled_problem": None if ms else handoff.SAID["no_folder"], "machines": ms, "orphans": handoff_machines.orphans(ecfg)}

    def _handoff_machines(ecfg: dict) -> list[dict]:
        """Every configured machine: {name, route, off (switched off in Settings), ready (the newest readiness this service
        was given, with its checked_at, kept for display whatever its age, or null when never asked: never a check here),
        limits and approvers (the machine's own, from that readiness: its file's limits, and the passkeys it trusts as {id,
        label}; null and [] when never checked), folders (its entries of handoff.folders, each with its path, repository,
        default branch and the card's defaults), folders_ready ({key: {ok, why, checked_at}} for each folder ever checked;
        2026-11-26), file_folders (the sentence when its entry
        in the file still has folders, which are not read; else null), context_indexed, problem (its sentence or null)}."""
        out = []
        for m in handoff_machines.machines(ecfg):
            r = handoff._cached_ready(ecfg, m["name"], None)
            out.append({"name": m["name"], "route": m["route"], "off": m["off"], "ready": handoff._ready_public(r, None),
                        "limits": (r or {}).get("limits"), "approvers": list((r or {}).get("approvers") or []),
                        "folders": [dict(f) for f in m["folders"]],
                        "folders_ready": handoff.folders_ready(ecfg, m["name"], [f["key"] for f in m["folders"]]),
                        "file_folders": handoff_machines.WORDS["file_folders"] if m["file_folders"] else None,
                        "context_indexed": m["context_indexed"],
                        "problem": handoff_machines.WORDS[m["problem"]] if m["problem"] else None})
        return out

    def _assistant_sources(ecfg: dict) -> list[dict]:
        """Each source the file declares, as Settings → Sources draws it (stage 4): {id, label, kind, trust, auth, host,
        read_tools, found: [the read tools `source-check` found and offers], refused: [names it refused as writing], checked_at,
        problem: the sentence why it cannot be on | null}. Never the url's path, never `token_env`'s value (whether it is set
        is the problem `no_token`). Reads the stored listing only."""
        from . import sources
        out = []
        for sid, d in sorted(sources.declared(ecfg).items()):
            st = sources._state(conn, sid) or {}
            stored = [t.get("name") for t in st.get("tools") or [] if isinstance(t, dict) and isinstance(t.get("name"), str)]
            refused = [x for x in st.get("refused") or [] if isinstance(x, str)] if isinstance(st.get("refused"), list) else []
            problem = d["problem"] or ("no_token" if d["auth"] == "bearer" and not d["token_set"] else None)
            out.append({"id": sid, "label": d["label"], "kind": d["kind"], "trust": d["trust"], "auth": d["auth"], "host": d["host"],
                        "read_tools": list(d["read_tools"]), "found": [n for n in stored if n in d["read_tools"] and n not in refused],
                        "refused": refused, "checked_at": st.get("checked_at") if isinstance(st.get("checked_at"), str) else None,
                        "problem": sources.WORDS[problem] if problem else None})
        return out

    def push_state() -> dict:
        public, error = None, None
        try:
            with commit_lock:                    # the first call makes the key pair and empties the devices
                public = app_push.keys(conn, create=True).public
        except app_push.KeyFileError as e:
            error = str(e)
        hidden = ("p256dh", "auth")
        return {
            "public_key": public,
            "error": error,
            # factotum_refused: Factotum would not post to this address now, so a failure on it was its own refusal
            "devices": [{**{k: v for k, v in d.items() if k not in hidden}, "factotum_refused": app_push.endpoint_problem(d["endpoint"], eff_cfg()) is not None}
                        for d in app_push.devices(conn)],
        }

    @app.get("/api/push")
    def push_get():
        return push_state()

    @app.post("/api/push/subscribe")
    def push_subscribe(body: SubscribeBody):
        try:
            with commit_lock:
                app_push.keys(conn, create=True)
        except app_push.KeyFileError as e:
            return JSONResponse({"detail": str(e)}, status_code=409)
        p256dh, auth = body.keys.get("p256dh"), body.keys.get("auth")
        ecfg = eff_cfg()
        with commit_lock:
            try:
                if p256dh is None:
                    raise ValueError("the device key is not a P-256 public key")
                if auth is None:
                    raise ValueError("the device secret must be 16 bytes")
                app_push.subscribe(conn, body.endpoint, p256dh, auth, body.label, body.origin, cfg=ecfg)
            except ValueError as e:
                conn.rollback()
                # the address is one Factotum does not post to (its own list), not a push service's answer: the page says which
                return JSONResponse({"detail": str(e), "factotum_refused": app_push.endpoint_problem(body.endpoint, ecfg) is not None}, status_code=400)
            conn.commit()
        return push_state()

    @app.post("/api/push/unsubscribe")
    def push_unsubscribe(body: UnsubscribeBody):
        if body.endpoint is None and body.id is None:
            return JSONResponse({"detail": "name a device"}, status_code=400)
        with commit_lock:
            app_push.unsubscribe(conn, endpoint=body.endpoint, device_id=body.id)
            conn.commit()
        return push_state()

    @app.post("/api/push/test")
    def push_test(body: PushTestBody):
        out = app_push.send_test(conn, eff_cfg(), body.endpoint, transport=app.state.push_transport, lock=commit_lock)   # the push goes out unlocked
        if out is None:
            return JSONResponse({"detail": "This device is not subscribed"}, status_code=404)
        return out

    @app.put("/api/settings")
    def put_settings(body: SettingsBody):
        bad = [p for p in (C.setting_problem(k, v) for k, v in body.values.items() if k in C.SETTINGS_KEYS) if p]   # all checked before any is written
        if "assistant.allowed" in body.values and not bad:
            from . import sources                            # stage 4: a mapping its own validator checks (design §5.13)
            why = sources.allowed_problem(eff_cfg(), body.values["assistant.allowed"])
            if why:
                bad.append(why)
        for key, problem in (("handoff.folders", handoff_machines.folders_problem),          # hand-off approval: each checked
                             ("handoff.machines_off", handoff_machines.machines_off_problem)):  # whole, its own sentence
            if key in body.values and not bad:
                why = problem(eff_cfg(), body.values[key])
                if why:
                    bad.append(handoff_machines.WORDS[why])
        if bad:
            raise HTTPException(400, "; ".join(bad))
        for k, v in body.values.items():
            if k not in C.SETTINGS_KEYS:
                if cfg.get("_starter"):
                    raise HTTPException(400, f"{k} is not a Settings key; it belongs in config/factotum.yaml, which does not exist yet: "
                                             "copy config/factotum.example.yaml to config/factotum.yaml, edit it and restart")
                raise HTTPException(400, f"{k} is not a Settings key; edit {cfg.get('_path')} instead")
        with commit_lock:                                    # every key checked above: nothing is written for a refused body
            try:
                for k, v in body.values.items():
                    set_setting(conn, k, v)
                if body.accounts is not None:
                    conn.execute("DELETE FROM accounts")
                    for a in body.accounts:
                        if not a.get("address"):
                            continue
                        conn.execute("INSERT INTO accounts (address, display, enabled, roles_json) VALUES (?, ?, ?, ?)",
                                     (a["address"].strip(), a.get("display"), 1 if a.get("enabled", True) else 0, json.dumps(a.get("roles", []))))
                conn.commit()
            except Exception:
                conn.rollback()
                raise
        return settings()

    @app.get("/api/stats")
    def stats():
        by = {r["status"]: r["n"] for r in rows(conn, "SELECT status, COUNT(*) n FROM tasks GROUP BY status")}
        cost = rows(conn, "SELECT COALESCE(SUM(cost_usd),0) c FROM runs WHERE started_at >= date('now','-7 days')")[0]["c"]
        return {"by_status": by, "cost_7d_usd": cost}

    # Task stats 1s: the Stats tab. Each read is the engine on a `query_only` connection of the route's own (never the shared one,
    # never under commit_lock); a bad parameter is the default and `params` says what was used.
    def _stats_params(period, frm, to, compare, split, panels) -> dict:
        p: dict = {"period": period, "from": frm, "to": to, "split": split}
        if isinstance(compare, str):
            p["compare"] = compare.strip().lower() in ("1", "true", "yes", "on")
        if isinstance(panels, str) and panels.strip():
            p["panels"] = [x.strip() for x in panels.split(",") if x.strip()]
        return {k: v for k, v in p.items() if v is not None}

    @app.get("/api/stats/panels")
    def stats_panels(period: str | None = None, frm: str | None = Query(None, alias="from"), to: str | None = None, compare: str | None = None,
                     split: str | None = None, panels: str | None = None):
        ecfg = eff_cfg()
        today = definitions.today(ecfg)
        c = _read_conn()
        try:
            result = stats_engine.run(c, ecfg, _stats_params(period, frm, to, compare, split, panels), today)
        finally:
            c.close()
        return {**result, "words": stats_words.page(result, today)}

    @app.get("/api/stats/resume")
    def stats_resume_read(frm: str | None = Query(None, alias="from"), to: str | None = None, format: str | None = None):
        """Task stats 3: the resume export (`stats_resume.export`) on a `query_only` connection of the route's own, never the
        shared one, never under commit_lock. JSON for the page: {state: ok, from, to, text, file} | {state: nothing_visible,
        text} | {state: refused, reasons, private: {conflicts}} (the reasons and the conflicts are his: this is his page); a bad
        span 400. `format=md`: the same text as a Markdown download, else 409 with the fixed sentence. Never 401 or 403."""
        from . import stats_resume
        ecfg = eff_cfg()
        today = definitions.today(ecfg)
        try:
            stats_resume.span(frm, to)
        except ValueError:
            return JSONResponse({"detail": stats_resume.WORDS["bad_span"]}, status_code=400)
        c = _read_conn()
        try:
            e = stats_resume.export(c, ecfg, today, frm, to)
        except ValueError:
            return JSONResponse({"detail": stats_resume.WORDS["bad_span"]}, status_code=400)
        finally:
            c.close()
        if format == "md":
            if e.state != "ok":
                why = stats_resume.WORDS["nothing"] if e.state == "nothing_visible" else stats_resume.WORDS["refused_tool"]
                return JSONResponse({"detail": why}, status_code=409)
            return Response(e.text.encode("utf-8"), media_type="text/markdown; charset=utf-8",
                            headers={"Content-Disposition": f'attachment; filename="{stats_resume.file_name(e)}"',
                                     "Cache-Control": "no-store"})
        if e.state == "ok":
            return {"state": "ok", "from": e.frm, "to": e.to, "text": e.text, "file": stats_resume.file_name(e)}
        if e.state == "nothing_visible":
            return {"state": "nothing_visible", "text": e.text}
        return {"state": "refused", "reasons": list(e.reasons), "private": {"conflicts": list(e.conflicts)}}

    @app.get("/api/calendar")
    def calendar_read(frm: str | None = Query(None, alias="from"), to: str | None = None, detail: str | None = None):
        """The Calendar tab (stage 2, design 2026-11-28 §6.8): `calendar_view.read` on a `query_only` connection of the
        route's own, never the shared one, never under commit_lock; it never calls Google and stamps nothing (no
        neighbours_seen_at). A bad span or detail is a 400 with calendar_view.WORDS' sentence; never 401 or 403. A GET, so
        no PRESS_ROUTES / NOT_PRESS entry."""
        from . import calendar_view
        ecfg = eff_cfg()
        today = definitions.today(ecfg)
        got = calendar_view.span(frm, to, detail)
        if isinstance(got, str):
            raise HTTPException(400, got)
        c = _read_conn()
        try:
            return calendar_view.read(c, ecfg, *got, today)
        finally:
            c.close()

    @app.get("/api/stats/time/waiting")
    def stats_time_waiting(period: str | None = None, frm: str | None = Query(None, alias="from"), to: str | None = None):
        ecfg = eff_cfg()
        today = definitions.today(ecfg)
        c = _read_conn()
        try:
            out = stats_engine.time_waiting(c, ecfg, _stats_params(period, frm, to, None, None, None), today)
        finally:
            c.close()
        return {**out, "head": stats_words.list_head(out["total_waiting"])}

    @app.post("/api/stats/canvas/states")
    def stats_canvas_states(body: CanvasReadBody):
        """"Read what Canvas still knows": a request the scheduler reads (state.stats.canvas_read) and a wake, as Refresh is; the API
        never reaches Canvas itself. Not a press (NOT_PRESS)."""
        if not 1 <= body.days_back <= 730:
            return JSONResponse({"detail": "days_back is a whole number of days from 1 to 730."}, status_code=400)
        sch = getattr(app.state, "scheduler", None)
        if sch is None:
            return JSONResponse({"detail": "this instance runs no scheduler (serve --no-scheduler), so nothing here can read Canvas"}, status_code=409)
        if not os.environ.get("CANVAS_TOKEN"):
            return JSONResponse({"detail": "Canvas is not set up here: no Canvas token."}, status_code=409)
        now = reminders.local_now(eff_cfg())
        from .scheduler import Scheduler
        with commit_lock:
            try:
                req = get_settings(conn).get("state.stats.canvas_read")
                if isinstance(req, dict) and req.get("requested") and Scheduler._recent(req["requested"], now):
                    conn.rollback()
                    return JSONResponse({"detail": "A read is already asked for."}, status_code=409)
                set_setting(conn, "state.stats.canvas_read", {"requested": now.strftime("%Y-%m-%dT%H:%M"), "days_back": body.days_back})
                conn.commit()
            except Exception:
                conn.rollback()
                raise
        sch.wake()
        return {"asked": True}

    # Task stats 1b: tagging in Settings → Stats. The API never runs Claude: a tap stores a request (tagging.REQUEST_KEY) under
    # commit_lock, commits and wakes the scheduler, which runs it one group a tick; accept, dismiss, clear and Check tags write
    # under commit_lock (accept and the check through batches.apply, which commits). Refusals are 400 or 409 (tagging.Refused).
    @app.get("/api/stats/tags")
    def stats_tags():
        return _stats_tags()

    def _tag_refused(e: tagging.Refused) -> JSONResponse:
        return JSONResponse({"detail": str(e)}, status_code=e.status)

    def _tag_request(kind: str, *, mixed: bool = False, list_: str | None = None, limit: int | None = None):
        if kind == "retag" and list_ not in tags.LISTS:
            return JSONResponse({"detail": tagging.WORDS["bad_list"]}, status_code=400)
        if limit is not None and not 1 <= limit <= 100000:
            return JSONResponse({"detail": tagging.WORDS["bad_limit"]}, status_code=400)
        sch = getattr(app.state, "scheduler", None)
        if sch is None:
            return JSONResponse({"detail": tagging.WORDS["no_scheduler"]}, status_code=409)
        ecfg = eff_cfg()
        c = _read_conn()                                 # the count is a large read: never on the shared connection, never locked
        try:
            resting = tagging.rest_refusal(c, ecfg, definitions.today(ecfg))      # the day's breaker: 409, nothing stored (F6)
            plan = None if resting else tagging.tap_plan(c, ecfg, kind, mixed=mixed, list_=list_, limit=limit)
        finally:
            c.close()
        if resting:
            return JSONResponse({"detail": resting}, status_code=409)
        if not plan["tasks"]:
            return JSONResponse({"detail": tagging.WORDS[plan["none"]]}, status_code=409)
        with commit_lock:
            try:
                if tagging.current_request(conn) is not None:
                    conn.rollback()
                    return JSONResponse({"detail": tagging.WORDS["busy"]}, status_code=409)
                tagging.request(conn, kind, mixed=mixed, list_=list_, limit=limit, now=reminders.local_now(ecfg),
                                estimate_usd=plan["estimate_usd"], version=plan["version"])
                conn.commit()
            except tagging.Refused as e:
                conn.rollback()
                return _tag_refused(e)
            except Exception:
                conn.rollback()
                raise
        sch.wake()
        return {"asked": True, "stats_tags": _stats_tags_or_none()}

    @app.post("/api/stats/tags/backfill")
    def stats_tags_backfill(body: TagBackfillBody):
        """"Tag your N earlier tasks": one origin a run, or mixed by project only when `mixed` says so. Not a press."""
        return _tag_request("backfill", mixed=body.mixed, limit=body.limit)

    @app.post("/api/stats/tags/seed")
    def stats_tags_seed(body: dict = Body(default={})):
        """"Suggest skills from your finished tasks": one run, suggestions only. Not a press."""
        return _tag_request("seed")

    @app.post("/api/stats/tags/retag")
    def stats_tags_retag(body: TagRetagBody):
        """A re-tag of one list whose tasks were tagged with an earlier version of it. Not a press."""
        return _tag_request("retag", mixed=body.mixed, list_=body.list_)

    @app.post("/api/stats/tags/stop")
    def stats_tags_stop(body: dict = Body(default={})):
        """The request cleared with its pending groups: nothing more of it runs (a run in flight finishes). Not a press."""
        with commit_lock:
            try:
                line = tagging.stop(conn, eff_cfg())
                conn.commit()
            except tagging.Refused as e:
                conn.rollback()
                return _tag_refused(e)
            except Exception:
                conn.rollback()
                raise
        return {"stopped": True, "line": line, "stats_tags": _stats_tags_or_none()}

    @app.post("/api/stats/tags/suggestions/{sid}/accept")
    def stats_tags_accept(sid: int, body: TagAcceptBody):
        """His accept: the entry (his name, his description, Python's key) added and its tasks tagged in one `tagging` batch
        that History undoes; no run. Not a press."""
        ecfg = eff_cfg()
        with commit_lock:
            try:
                out = tagging.accept(conn, ecfg, sid, body.name, body.description, definitions.today(ecfg))
            except tagging.Refused as e:
                conn.rollback()
                return _tag_refused(e)
            except Exception:
                conn.rollback()
                raise
        return {"accepted": out, "stats_tags": _stats_tags_or_none()}

    @app.post("/api/stats/tags/suggestions/{sid}/dismiss")
    def stats_tags_dismiss(sid: int, body: dict = Body(default={})):
        with commit_lock:
            try:
                tagging.dismiss(conn, sid)
                conn.commit()
            except tagging.Refused as e:
                conn.rollback()
                return _tag_refused(e)
            except Exception:
                conn.rollback()
                raise
        return {"dismissed": sid, "stats_tags": _stats_tags_or_none()}

    @app.post("/api/stats/tags/aside/{task_id}/clear")
    def stats_tags_clear_aside(task_id: int, body: dict = Body(default={})):
        with commit_lock:
            try:
                tagging.clear_aside(conn, task_id)
                conn.commit()
            except tagging.Refused as e:
                conn.rollback()
                return _tag_refused(e)
            except Exception:
                conn.rollback()
                raise
        return {"cleared": task_id, "stats_tags": _stats_tags_or_none()}

    @app.get("/api/stats/tags/check")
    def stats_tags_check():
        """Check tags' sitting: at most 40 tasks, the same all day; read on a connection of its own."""
        ecfg = eff_cfg()
        c = _read_conn()
        try:
            return {"tasks": tagging.check_sample(c, ecfg, definitions.today(ecfg))}
        finally:
            c.close()

    @app.post("/api/stats/tags/check")
    def stats_tags_check_answers(body: TagCheckBody):
        """His answers: one `ui` batch History undoes (his corrected lists, one record a task) and one tag_checks row."""
        ecfg = eff_cfg()
        with commit_lock:
            try:
                out = tagging.check_answers(conn, ecfg, body.answers, definitions.today(ecfg))
            except tagging.Refused as e:
                conn.rollback()
                return _tag_refused(e)
            except Exception:
                conn.rollback()
                raise
        return {"checked": out, "stats_tags": _stats_tags_or_none()}

    # Task stats 2: highlights (highlights.py). The API never runs Claude: a draft is a queued row stored under commit_lock,
    # committed, then the scheduler is woken. Approve, discard and withdraw write under commit_lock, compare-and-set on `rev`;
    # `highlights.approve` (the one writer of an approved text) has this one caller. Refusals are 400 or 409 {detail}, with
    # `flags` for flagged words and `why` where the page branches on a code (`hidden`).
    def _hl_refused(e: highlights.Refused) -> JSONResponse:
        body = {"detail": str(e)}
        if e.flags is not None:
            body["flags"] = e.flags
        if e.why is not None:
            body["why"] = e.why
        return JSONResponse(body, status_code=e.status)

    def _hl_listing():
        c = _read_conn()
        try:
            return highlights.listing(c, eff_cfg())
        finally:
            c.close()

    def _hl_write(fn):
        """`fn(conn)` under commit_lock, committed; a refusal rolls back and answers its status."""
        with commit_lock:
            try:
                out = fn(conn)
                conn.commit()
            except highlights.Refused as e:
                conn.rollback()
                return _hl_refused(e)
            except Exception:
                conn.rollback()
                raise
        return out

    def _hl_rev(body) -> int | None:
        rev = body.get("rev") if isinstance(body, dict) else None
        return rev if type(rev) is int else None

    @app.get("/api/stats/highlights")
    def stats_highlights():
        """Drafts with their flags, approved ones per audience, those needing approval for the public page, failed ones."""
        return _hl_listing()

    @app.post("/api/stats/highlights/draft")
    def stats_highlights_draft(body: dict = Body(default={})):
        """"Draft a highlight" on a finished task: a queued row; the scheduler runs it. Not a press."""
        tid = body.get("task_id") if isinstance(body, dict) else None
        if type(tid) is not int or tid <= 0:
            return JSONResponse({"detail": highlights.WORDS["bad_task"]}, status_code=400)
        sch = getattr(app.state, "scheduler", None)
        if sch is None:
            return JSONResponse({"detail": highlights.WORDS["no_scheduler"]}, status_code=409)
        ecfg = eff_cfg()
        out = _hl_write(lambda w: highlights.request(w, ecfg, tid, reminders.local_now(ecfg)))
        if isinstance(out, JSONResponse):
            return out
        sch.wake()
        return {"asked": True, "row": out, "highlights": _hl_listing()}

    @app.post("/api/stats/highlights/reached")
    def stats_highlights_reached(body: dict = Body(default={})):
        """"Draft highlights for reached goals": a queued row for each; the scheduler runs them. Not a press."""
        sch = getattr(app.state, "scheduler", None)
        if sch is None:
            return JSONResponse({"detail": highlights.WORDS["no_scheduler"]}, status_code=409)
        ecfg = eff_cfg()
        out = _hl_write(lambda w: highlights.request_reached(w, ecfg, reminders.local_now(ecfg)))
        if isinstance(out, JSONResponse):
            return out
        sch.wake()
        return {"asked": True, "queued": out, "highlights": _hl_listing()}

    @app.post("/api/stats/highlights/{hid}/approve")
    def stats_highlights_approve(hid: int, body: dict = Body(default={})):
        """His approval of a highlight in his own words for the audiences named. Not a press."""
        b = body if isinstance(body, dict) else {}
        rev = _hl_rev(b)
        if rev is None:
            return JSONResponse({"detail": highlights.WORDS["bad_rev"]}, status_code=400)
        ecfg = eff_cfg()
        out = _hl_write(lambda w: highlights.approve(w, ecfg, hid, text=b.get("text"), rev=rev, ticked=b.get("ticked", []),
                                                     audiences=b.get("audiences")))
        if isinstance(out, JSONResponse):
            return out
        return {"row": out, "highlights": _hl_listing()}

    @app.post("/api/stats/highlights/{hid}/discard")
    def stats_highlights_discard(hid: int, body: dict = Body(default={})):
        rev = _hl_rev(body)
        if rev is None:
            return JSONResponse({"detail": highlights.WORDS["bad_rev"]}, status_code=400)
        out = _hl_write(lambda w: highlights.discard(w, hid, rev=rev))
        if isinstance(out, JSONResponse):
            return out
        return {"row": out, "highlights": _hl_listing()}

    @app.post("/api/stats/highlights/{hid}/withdraw")
    def stats_highlights_withdraw(hid: int, body: dict = Body(default={})):
        b = body if isinstance(body, dict) else {}
        rev = _hl_rev(b)
        if rev is None:
            return JSONResponse({"detail": highlights.WORDS["bad_rev"]}, status_code=400)
        out = _hl_write(lambda w: highlights.withdraw(w, hid, audiences=b.get("audiences"), rev=rev))
        if isinstance(out, JSONResponse):
            return out
        return {"row": out, "highlights": _hl_listing()}

    # Task stats 2, Task 4: what leaves the machine (stats_publish.py, design §13.3, §13.4, §14). Builds run on a `query_only`
    # connection of the route's own, never under commit_lock; every write takes commit_lock from its first write to its commit,
    # never across a build, a file write or a zip. Confirm, take, write_folder and zip_bytes have exactly these routes as callers;
    # nothing a model reaches names them. Publish and Download run inside stats_publish.held() (a second answers 409 busy) and
    # COMMIT the egress row before the first byte is written or handed out. Refusals are 400 or 409 {detail, why}.
    def _sp_refused(e: stats_publish.Refused) -> JSONResponse:
        return JSONResponse({"detail": str(e), "why": e.why}, status_code=e.status)

    def _sp_busy() -> JSONResponse:
        return JSONResponse({"detail": stats_publish.WORDS["busy"], "why": "busy"}, status_code=409)

    def _sp_read(fn):
        """`fn(c, ecfg, today)` on a query_only connection of its own."""
        ecfg = eff_cfg()
        c = _read_conn()
        try:
            return fn(c, ecfg, definitions.today(ecfg))
        finally:
            c.close()

    def _sp_token(body) -> str | None:
        t = body.get("token") if isinstance(body, dict) else None
        return t if isinstance(t, str) and 0 < len(t) <= 200 else None

    @app.get("/api/stats/public")
    def stats_public_overview():
        """Each project's two settings (read-only: they live in the file), the title, the folder's label and problem, the last
        Publish, stale or not and why, the reminder's keys, the highlights' counts."""
        return _sp_read(stats_publish.overview)

    @app.get("/api/stats/public/preview")
    def stats_public_preview():
        """The bundle as Publish would write it now: {state: ok | refused | nothing_visible, …} (stats_publish.preview)."""
        return _sp_read(stats_publish.preview)

    @app.post("/api/stats/public/confirm")
    def stats_public_confirm(body: dict = Body(default={})):
        """His first tap {sha, how}: a build on a read connection, then stats_publish.confirm under commit_lock (the token,
        bound to the hash, the how and the folder; the confirmation's words). Nothing is written to the folder. Not a press."""
        b = body if isinstance(body, dict) else {}
        sha, how = b.get("sha"), b.get("how")
        if not isinstance(sha, str) or not stats_publish.SP.SHA_RE.fullmatch(sha):
            return JSONResponse({"detail": stats_publish.WORDS["bad_sha"], "why": "bad_sha"}, status_code=400)
        if how not in stats_publish.HOWS:
            return JSONResponse({"detail": stats_publish.WORDS["bad_how"], "why": "bad_how"}, status_code=400)
        ecfg = eff_cfg()
        bun = _sp_read(stats_publish.current)
        problem = stats_publish.folder_check(ecfg) if how == "folder" else None    # the folder is read before the lock, never under it
        with commit_lock:
            try:
                out = stats_publish.confirm(conn, ecfg, bun, sha=sha, how=how, problem=problem)
                conn.commit()
            except stats_publish.Refused as e:
                conn.rollback()
                return _sp_refused(e)
            except Exception:
                conn.rollback()
                raise
        return out

    @app.post("/api/stats/public/publish")
    def stats_public_publish(body: dict = Body(default={})):
        """His second tap {token}: inside held() (409 busy), a build; stats_publish.take under commit_lock and COMMITTED (the
        token used, the egress row written); write_folder with no lock held; then under commit_lock the egress row marked,
        the stats_publishes row, PUBLISHED_KEY and the reminder's episode cleared, committed. Not a press."""
        token = _sp_token(body)
        if token is None:
            return JSONResponse({"detail": stats_publish.WORDS["bad_token"], "why": "bad_token"}, status_code=400)
        try:
            with stats_publish.held():
                ecfg = eff_cfg()
                bun = _sp_read(stats_publish.current)
                problem = stats_publish.folder_check(ecfg)             # read before the lock; write_folder checks again
                with commit_lock:
                    try:
                        eid = stats_publish.take(conn, ecfg, bun, token, how="folder", problem=problem)
                        last = stats_publish._last(conn, "folder")
                        conn.commit()
                    except stats_publish.Refused as e:
                        conn.rollback()
                        return _sp_refused(e)
                    except Exception:
                        conn.rollback()
                        raise
                res, err = None, None
                try:
                    res = stats_publish.write_folder(ecfg, bun)       # no lock held: the files leave here, after the commit
                except Exception as e:                                 # noqa: BLE001: recorded below, then answered or raised
                    err = e
                with commit_lock:
                    try:
                        egress.done(conn, eid, err is None)
                        if err is None:
                            stats_publish.record(conn, ecfg, bun, how="folder", egress_id=eid,
                                                 files={"files": {n: hashlib.sha256(bun.files[n]).hexdigest()
                                                                  for n in res["written"] + res["unchanged"]}, **res})
                            stats_publish.published(conn, ecfg, bun)
                        conn.commit()
                    except Exception:
                        conn.rollback()
                        raise
                if isinstance(err, stats_publish.Refused):
                    return _sp_refused(err)
                if err is not None:
                    raise err
                return stats_publish.after(bun, res, last)
        except stats_publish.Busy:
            return _sp_busy()

    @app.post("/api/stats/public/download")
    def stats_public_download(body: dict = Body(default={})):
        """His second tap {token} for a zip: the same gate as Publish (held(), take, the egress row committed with dest
        "download"), then the four files as a zip to this browser and a stats_publishes row (how download). Not a press."""
        token = _sp_token(body)
        if token is None:
            return JSONResponse({"detail": stats_publish.WORDS["bad_token"], "why": "bad_token"}, status_code=400)
        try:
            with stats_publish.held():
                ecfg = eff_cfg()
                bun = _sp_read(stats_publish.current)
                with commit_lock:
                    try:
                        eid = stats_publish.take(conn, ecfg, bun, token, how="download", problem=None)
                        conn.commit()
                    except stats_publish.Refused as e:
                        conn.rollback()
                        return _sp_refused(e)
                    except Exception:
                        conn.rollback()
                        raise
                data, err = None, None
                try:
                    data = stats_publish.zip_bytes(bun)                # no lock held
                except Exception as e:                                 # noqa: BLE001
                    err = e
                with commit_lock:
                    try:
                        egress.done(conn, eid, err is None)
                        if err is None:
                            stats_publish.record(conn, ecfg, bun, how="download", egress_id=eid,
                                                 files={"files": {n: hashlib.sha256(d).hexdigest() for n, d in sorted(bun.files.items())}})
                        conn.commit()
                    except Exception:
                        conn.rollback()
                        raise
                if err is not None:
                    raise err
                return Response(data, media_type="application/zip",
                                headers={"Content-Disposition": 'attachment; filename="work-record.zip"', "Cache-Control": "no-store"})
        except stats_publish.Busy:
            return _sp_busy()

    @app.post("/api/stats/public/later")
    def stats_public_later(body: dict = Body(default={})):
        """"Remind me later" on the preview: the reminder moved on by stats.publish.stale_days. Not a press."""
        ecfg = eff_cfg()
        with commit_lock:
            try:
                stats_publish.later(conn, ecfg, definitions.today(ecfg))
                conn.commit()
            except Exception:
                conn.rollback()
                raise
        return {"later": True, "public": _sp_read(stats_publish.overview)}

    @app.get("/api/egress")
    def egress_rows(days: str | None = "7"):
        """What left the machine (Log → What left; stage 4, design §6.4): the `egress` rows of the last `days` (1 to 365,
        default 7), newest first, at most egress.ROWS_MAX: {rows: [{id, at, kind, dest, what, confirmed_by, ref, ok}],
        from_others: ["what"]} (a question or a call's arguments may hold others' words: drawn as text). Never a session's
        content beyond what was sent, never a token. Reads only, on a connection of its own; 400 for days out of range."""
        from . import egress
        n = int(days) if isinstance(days, str) and _DIGITS.fullmatch(days) and len(days) <= 3 else None
        if n is None or not 1 <= n <= 365:
            return JSONResponse({"detail": "days is a whole number from 1 to 365."}, status_code=400)
        c = _read_conn()
        try:
            rs = egress.rows(c, days=n)
        finally:
            c.close()
        keep = ("id", "at", "kind", "dest", "what", "confirmed_by", "ref", "ok")
        return {"rows": [{k: r.get(k) for k in keep} for r in rs], "from_others": ["what"]}

    @app.get("/api/usage")
    def usage_summary(days: int = 7):
        """What Claude runs cost and used, by feature and by the owner's day (`usage.summary`); reads only."""
        from . import usage
        cfg = eff_cfg()
        out = usage.summary(conn, cfg, days)
        left: list = []
        out["sessions"] = usage.sessions(conn, cfg, days, more=left)
        out["sessions_more"] = left[0] if left else 0
        return out

    @app.get("/api/log")
    def log(limit: int = 40):
        """Recent batches with every field change, task named, plus the Claude runs with their cost."""
        limit = max(1, min(int(limit), 200))
        bs = rows(conn, "SELECT id, created_at, applied_at, undone_at, source, cause_json FROM batches ORDER BY id DESC LIMIT ?", (limit,))
        for b in bs:
            b["cause"] = _json_or_none(b.pop("cause_json"))
        if bs:
            ids = tuple(b["id"] for b in bs)
            ch = rows(conn, f"SELECT c.batch_id, c.task_id, t.name AS task_name, c.field, c.old, c.new, c.note FROM changes c "
                            f"LEFT JOIN tasks t ON t.id = c.task_id WHERE c.batch_id IN ({','.join('?' * len(ids))}) ORDER BY c.id", ids)
            by: dict[int, list] = {}
            for c in ch:
                by.setdefault(c.pop("batch_id"), []).append(dict(c, old=json.loads(c["old"]) if c["old"] else None, new=json.loads(c["new"]) if c["new"] else None))
            for b in bs:
                b["changes"] = by.get(b["id"], [])
        runs = rows(conn, "SELECT id, kind, started_at, duration_ms, cost_usd, ok, summary, error, model, input_tokens, output_tokens, cache_read_tokens, cache_write_tokens, claude FROM runs ORDER BY id DESC LIMIT ?", (limit,))
        # `more`: whether each list was cut at the limit. The Log's timeline merges the two by time and
        # must stop at the older list's last entry, or its tail would show only one kind.
        more = {"batches": conn.execute("SELECT COUNT(*) FROM batches").fetchone()[0] > len(bs), "runs": conn.execute("SELECT COUNT(*) FROM runs").fetchone()[0] > len(runs)}
        return {"batches": bs, "runs": runs, "more": more}

    # ---- Chat (SPEC.md §8.3) -------------------------------------------------------------------
    from . import chat
    turn_lock = app.state.chat_turn_lock = threading.Lock()   # the turn route finds a place's thread and marks it busy under this; a delete checks under it

    @app.get("/api/chat/threads")
    def chat_threads():
        """{threads: the owner's own (the newest 30, no voice session's), sessions: the newest voice sessions' own threads,
        read-only (`chat.session_threads`)}."""
        return {"threads": chat.threads(conn), "sessions": chat.session_threads(conn)}

    @app.get("/api/chat/threads/{thread_id}")
    def chat_thread(thread_id: int):
        th = rows(conn, "SELECT id, title, created_at, origin FROM chat_threads WHERE id = ?", (thread_id,))
        if not th:
            raise HTTPException(404)
        return {"thread": th[0], "messages": chat.messages(conn, thread_id)}

    @app.get("/api/chat/place")
    def chat_place(origin: str, task_id: int | None = None, card_id: int | None = None):
        """The conversation a place continues (a Review card, an opened task, the Today box, the Search tab's box,
        a suggestion card), with every task its messages read, attached or proposed named; `thread` is None when
        the place has none yet."""
        if origin not in chat.ORIGINS:
            raise HTTPException(400, "unknown origin")
        tid = chat.place_thread(conn, origin, task_id if origin in ("review", "task") else None, card_id=card_id if origin == "suggestion" else None)
        found = rows(conn, "SELECT id, title, origin, task_id, card_id, created_at FROM chat_threads WHERE id = ?", (tid,)) if tid is not None else []
        if not found:                                        # none yet, or deleted between the two reads
            return {"thread": None, "messages": [], "named": {}, "busy": False}
        th = found[0]
        msgs = chat.messages(conn, tid)
        ids: set[int] = set()
        for m in msgs:
            ids |= {i for i in m["read"] + m["attached"] if type(i) is int} | chat.proposal_ids(m["proposals"])
        return {"thread": th, "messages": msgs, "named": chat.named(conn, ids), "busy": tid in app.state.chat_busy}

    @app.delete("/api/chat/threads/{thread_id}")
    def chat_thread_delete(thread_id: int):
        """Remove a thread and its messages (chat history only: nothing a turn applied is undone, and
        the run rows with their cost stay in the Log)."""
        with turn_lock:                                      # a turn that has just found this thread marks it busy under the same lock
            found = rows(conn, "SELECT origin FROM chat_threads WHERE id = ?", (thread_id,))
            if not found:
                raise HTTPException(404, "no such thread")
            if found[0]["origin"] == chat.SESSION_ORIGIN:    # a voice session's own record is read-only here (item 5e)
                raise HTTPException(409, "a voice session's conversation is read-only here")
            if thread_id in app.state.chat_busy:             # the turn would end by writing into a thread that is gone
                raise HTTPException(409, "a turn is still running in this thread; delete it when it has answered")
            with commit_lock:
                conn.execute("DELETE FROM chat_messages WHERE thread_id = ?", (thread_id,))
                conn.execute("DELETE FROM chat_threads WHERE id = ?", (thread_id,))
                conn.commit()
        return {"deleted": thread_id}

    @app.post("/api/chat/turn")
    def chat_turn(body: TurnBody):
        """One turn, streamed: `meta`, `status`/`text` events as the run works, then `done` with the
        stored message (or `error`). The run happens on a worker thread; this generator relays."""
        if body.canned is not None and body.canned not in chat.CANNED:
            raise HTTPException(400, f"unknown canned prompt {body.canned!r}")
        with turn_lock:                                      # two quick sends to one place find (or make) one thread, and only one runs
            if body.origin == chat.SESSION_ORIGIN:           # a voice session's own thread is written by the session only
                raise HTTPException(409, "a voice session's conversation is read-only here")
            if body.thread_id:
                thread_id = body.thread_id
                th0 = rows(conn, "SELECT origin FROM chat_threads WHERE id = ?", (thread_id,))
                if not th0:
                    raise HTTPException(404, "no such thread")
                if th0[0]["origin"] == chat.SESSION_ORIGIN:
                    raise HTTPException(409, "a voice session's conversation is read-only here")
            elif body.origin is not None:
                if body.origin not in chat.ORIGINS:
                    raise HTTPException(400, "unknown origin")
                of_task = body.origin in ("review", "task")
                task_id = body.task_id if of_task else None
                card_id = body.card_id if body.origin == "suggestion" else None
                if of_task and (task_id is None or not get_task(conn, task_id)):
                    raise HTTPException(404, "no such task")
                if body.origin == "suggestion" and (card_id is None or not review_cards.row(conn, card_id)):
                    raise HTTPException(404, "no such suggestion")
                found = None if body.fresh else chat.place_thread(conn, body.origin, task_id, card_id=card_id)
                if not found:
                    with commit_lock:
                        found = chat.new_thread(conn, None, body.origin, task_id, card_id)
                thread_id = found
            else:
                with commit_lock:
                    thread_id = chat.new_thread(conn)
            if thread_id in app.state.chat_busy:
                raise HTTPException(409, "Claude is still answering in this conversation")
            # What the place adds to the prompt, read before the run: the search as the server runs it (with the first
            # results when nothing is ticked), or the card's draft (with the tasks it links to).
            attached, place_note = list(body.attached), None
            th = rows(conn, "SELECT origin, card_id FROM chat_threads WHERE id = ?", (thread_id,))[0]
            if body.origin != th["origin"]:
                pass                                         # continued from the Chat tab: no search and no card in view there
            elif th["origin"] == "search":
                attached, place_note = chat.search_place(conn, eff_cfg(), definitions.today(eff_cfg()), body.search, attached)
            elif th["origin"] == "stats":                    # the engine on a connection of the route's own, never the shared one
                rc = _read_conn()
                try:
                    attached, place_note = chat.stats_place(rc, eff_cfg(), definitions.today(eff_cfg()), body.stats, attached)
                finally:
                    rc.close()
            elif th["origin"] == "suggestion":
                e = review_cards.row(conn, th["card_id"]) if th["card_id"] is not None else None
                if e:
                    ecfg = eff_cfg()
                    draft = body.draft if body.draft is not None else dict(review_cards.suggestion_fields(ecfg, e), links=review_cards.suggestion_links(e))
                    linked, place_note = chat.suggestion_place(conn, ecfg, {"why": e["label"], "reason": e["excerpt"], "mail": review_cards.suggestion_mail(e)}, draft)
                    attached = attached + [i for i in linked if i not in attached]
            app.state.chat_busy.add(thread_id)
        q: queue.Queue = queue.Queue()
        runner = app.state.chat_runner

        def work():
            try:
                res = chat.turn(conn, eff_cfg(), thread_id, body.text, attached, today=definitions.today(eff_cfg()), canned=body.canned, runner=runner, on_event=q.put,
                                 asked=(body.origin, body.task_id),      # the prompt says where it was asked (a card and a task share a thread)
                                 lock=commit_lock,                       # taken for each write, never across the run
                                 place_note=place_note)
                q.put({"type": "done", "result": res} if res.get("ok") else {"type": "error", "error": res.get("error") or "run failed", "result": res})
            except Exception as e:   # noqa: BLE001 — the stream must end with a reason, never hang
                try:
                    with commit_lock:
                        conn.rollback()                      # a failed write must not leave this connection holding the write lock
                except Exception:   # noqa: BLE001
                    pass
                q.put({"type": "error", "error": f"{type(e).__name__}: {e}"})
            finally:
                app.state.chat_busy.discard(thread_id)
            q.put(None)

        threading.Thread(target=work, daemon=True).start()

        def gen():
            while True:
                try:
                    ev = q.get(timeout=20)
                except queue.Empty:
                    yield ": keepalive\n\n"                   # Cloudflare closes idle streams; a comment keeps it open
                    continue
                if ev is None:
                    return
                yield "data: " + json.dumps(ev, default=str) + "\n\n"
        return StreamingResponse(gen(), media_type="text/event-stream", headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"})

    @app.post("/api/chat/create")
    def chat_create(body: CreateBody):
        _press_first()                               # a hand's Create: counted before the helper takes its locks and commits
        try:
            tid = chat.create_from_proposal(conn, eff_cfg(), body.message_id, body.index, definitions.today(eff_cfg()), lock=commit_lock)
        except ValueError as e:
            raise HTTPException(400, str(e))
        (m,) = rows(conn, "SELECT proposals_json FROM chat_messages WHERE id = ?", (body.message_id,))
        props = chat._loads(m["proposals_json"], [])
        return {"task_id": tid, "skipped": props[body.index].get("skipped") or []}

    @app.post("/api/chat/drafts/open")
    def chat_draft_open(body: DraftOpenBody):
        """Bring a saved draft to the user's eyes in Mailbird: focus its conversation, or show the
        assistant card listing the draft. Reads nothing back; never sends."""
        from . import mailbird
        d = body.draft
        try:
            client = mailbird.Client(eff_cfg())
            if d.get("conversation_id"):
                client.call_write("select_conversation", {"conversationId": str(d["conversation_id"])})
            else:
                acc = {str(a.get("email") or "").lower(): a.get("id") for a in client.call("list_accounts", {}) or []}
                aid = acc.get(str(d.get("account") or "").lower())
                if aid is None or not d.get("draft_message_id"):
                    raise HTTPException(400, "the draft has no conversation and its account is not in Mailbird")
                client.call_write("show_notification", {"title": "Factotum drafted a message", "body": str(d.get("subject") or "")[:200],
                                                        "drafts": [{"accountId": int(aid), "messageId": int(d["draft_message_id"]), "recipientDisplayName": str((d.get("to") or ["?"])[0])[:80], "subject": str(d.get("subject") or "")[:120]}]})
            return {"ok": True}
        except mailbird.MailbirdError as e:
            raise HTTPException(502, str(e))

    # ---- Skills (SPEC.md §15): staged proposals and the HTTP MCP route -----------------------------
    @app.get("/api/proposals")
    def proposals():
        out = []
        for p in rows(conn, "SELECT * FROM proposals WHERE applied_at IS NULL AND dismissed_at IS NULL ORDER BY id"):
            out.append({"id": p["id"], "source": p["source"], "label": p["label"], "created_at": p["created_at"], "changes": json.loads(p["changes_json"] or "[]")})
        return {"proposals": out}

    def _proposal(pid: int) -> dict:
        p = rows(conn, "SELECT * FROM proposals WHERE id = ?", (pid,))
        if not p:
            raise HTTPException(404, "no such proposal")
        if p[0]["applied_at"] or p[0]["dismissed_at"]:
            raise HTTPException(409, "already " + ("applied" if p[0]["applied_at"] else "dismissed"))
        return p[0]

    @app.post("/api/proposals/{pid}/apply")
    def proposal_apply(pid: int):
        """A batch Claude staged (a skill, or the connector) becomes a real one by the user's tap:
        source `skill` or `connector` as staged, undoable like any other; a `create` in it makes its task now."""
        with commit_lock:
            return _proposal_apply(pid)

    def _proposal_apply(pid: int) -> dict:
        from .db import now_iso
        p = _proposal(pid)
        # Claim it first: two quick taps must not apply it twice (a create would make a twin).
        claimed = conn.execute("UPDATE proposals SET applied_at = ? WHERE id = ? AND applied_at IS NULL AND dismissed_at IS NULL", (now_iso(), pid)).rowcount
        if claimed == 1:
            _pressed()                               # a hand's Apply: in the claim's write, before batches.apply commits its own
        conn.commit()
        if claimed != 1:
            raise HTTPException(409, "already applied")
        try:
            res = batches.apply(conn, json.loads(p["changes_json"] or "[]"), p["source"] if p["source"] in ("skill", "connector") else "skill", definitions.today(eff_cfg()))
        except Exception as e:
            conn.rollback()
            conn.execute("UPDATE proposals SET applied_at = NULL WHERE id = ?", (pid,))
            conn.commit()
            if isinstance(e, ValueError):
                raise HTTPException(400, str(e))
            raise
        conn.execute("UPDATE proposals SET batch_id = ? WHERE id = ?", (res["batch_id"], pid))
        conn.commit()
        return res

    @app.post("/api/proposals/{pid}/dismiss")
    def proposal_dismiss(pid: int):
        from .db import now_iso
        with commit_lock:
            _proposal(pid)
            conn.execute("UPDATE proposals SET dismissed_at = ? WHERE id = ?", (now_iso(), pid))
            _pressed()                               # a hand's Dismiss: in this write
            conn.commit()
        return {"ok": True}

    def _oauth_on() -> bool:
        return oauth.enabled(eff_cfg())

    def _oauth_db():
        return connect(db_path or C.db_path())

    def _oauth_json(e: oauth.OAuthError):
        return JSONResponse(e.body(), status_code=e.status, headers={"Cache-Control": "no-store"})

    @app.get("/.well-known/oauth-protected-resource")
    @app.get("/.well-known/oauth-protected-resource/mcp")
    def oauth_prm():
        """RFC 9728: where /mcp's authorization server is (SPEC.md §15). Only while the connector is on."""
        if not _oauth_on():
            raise HTTPException(404)
        return oauth.resource_metadata(eff_cfg())

    @app.get("/.well-known/oauth-authorization-server")
    def oauth_asm():
        if not _oauth_on():
            raise HTTPException(404)
        return oauth.server_metadata(eff_cfg())

    @app.post("/oauth/register", status_code=201)
    async def oauth_register(request: Request):
        """RFC 7591 dynamic registration, restricted to the claude.ai callbacks (oauth.register)."""
        if not _oauth_on():
            raise HTTPException(404)
        try:
            body = json.loads(await request.body() or b"{}")
        except ValueError:
            return _oauth_json(oauth.OAuthError("invalid_client_metadata", "the body must be JSON"))
        w = _oauth_db()
        try:
            return JSONResponse(oauth.register(w, eff_cfg(), body), status_code=201, headers={"Cache-Control": "no-store"})
        except oauth.OAuthError as e:
            return _oauth_json(e)
        finally:
            w.close()

    def _consent(request: Request, params: dict, decision: str | None):
        """GET renders the consent page, POST (with the page's token) answers it. Identity comes from
        Cloudflare Access (oauth.consent_identity); a bad client or redirect never redirects."""
        ecfg = eff_cfg()
        base = oauth.base_url(ecfg)
        w = _oauth_db()
        try:
            try:
                who = oauth.consent_identity(ecfg, request.headers)
            except oauth.OAuthError as e:
                return HTMLResponse(_page("Factotum", e.description, base), status_code=e.status)
            try:
                req = oauth.authorize_request(w, ecfg, params)
            except oauth.OAuthError as e:
                if e.redirect:
                    return RedirectResponse(oauth.error_url(e.redirect, e), status_code=302, headers={"Cache-Control": "no-store"})
                return HTMLResponse(_page("Factotum", f"This connection request is not valid: {e.description}", base), status_code=e.status)
            # form-action must also allow the callback origins: Chrome applies it to the redirect that follows the POST
            origins = " ".join(sorted({f"{u.scheme}://{u.netloc}" for u in (urlparse(str(x)) for x in (C.get(ecfg, "server.oauth.redirect_uris", None) or oauth.DEFAULT_REDIRECTS)) if u.scheme and u.netloc}))
            heads = {"Cache-Control": "no-store", "X-Frame-Options": "DENY", "Content-Security-Policy": f"default-src 'none'; style-src 'unsafe-inline'; form-action 'self' {base} {origins}".strip(),
                     "Referrer-Policy": "no-referrer"}
            again = oauth.granted_before(w, req["client_id"])
            # A link anyone can mint must not be approvable by reflex: a never-granted client needs the owner
            # to have said "I am adding a connector now" in Settings first — and a CIMD client every time,
            # since its client_id is public.
            if (not again or req["client"].get("auth_method") == "cimd") and not oauth.armed(w):
                return HTMLResponse(_page("Factotum was not expecting a new connector",
                                          f"Open Factotum → Settings → Connections, tap \"Allow a new connector\" ({oauth.ARM_MINUTES} minutes), then try again from the app that asked. "
                                          f"If you did not start this, nothing happened: close this page.", base), status_code=403, headers=heads)
            if decision is None:
                from . import mcp_server
                allowed = _mcp_allowed(ecfg)
                direct = str(C.get(ecfg, "server.mcp_writes", "stage")) == "apply" and "apply_changes" in allowed
                n = len([t for t in mcp_server.TOOLS if t["name"] in allowed and (direct or not t.get("apply_only")) and not t.get("assistant_only")])
                return HTMLResponse(_consent_page(req, oauth.consent_token(req), base, who, n, again, direct), headers=heads)
            if not oauth.consent_ok(req, params.get("csrf")):
                return HTMLResponse(_page("Factotum", "This consent page has expired; go back to the connector and try again.", base), status_code=400, headers=heads)
            if decision != "allow":
                return RedirectResponse(oauth.error_url(req, oauth.OAuthError("access_denied", "the user declined")), status_code=302, headers=heads)
            oauth.remember_client(w, req["client"])            # a CIMD client exists for Factotum from the moment it is allowed
            return RedirectResponse(oauth.issue_code(w, ecfg, req), status_code=302, headers=heads)
        finally:
            w.close()

    @app.get("/oauth/authorize")
    def oauth_authorize_get(request: Request):
        if not _oauth_on():
            raise HTTPException(404)
        return _consent(request, dict(request.query_params), None)

    @app.post("/oauth/authorize")
    async def oauth_authorize_post(request: Request):
        if not _oauth_on():
            raise HTTPException(404)
        form = _form(await request.body())
        return _consent(request, form, str(form.get("decision") or "deny"))

    @app.post("/oauth/token")
    async def oauth_token(request: Request):
        """Code → tokens (PKCE verified), or refresh → rotated tokens (oauth.token). Form-encoded,
        the client either public (client_id in the form) or with its secret (form or Basic)."""
        if not _oauth_on():
            raise HTTPException(404)
        form = _form(await request.body())
        auth = request.headers.get("authorization") or ""
        if auth.lower().startswith("basic ") and "client_id" not in form:
            import base64
            try:
                cid, _, secret = base64.b64decode(auth[6:].strip()).decode("utf-8").partition(":")
                form["client_id"], form["client_secret"] = cid, secret
            except (ValueError, UnicodeDecodeError):
                pass
        w = _oauth_db()
        try:
            return JSONResponse(oauth.token(w, eff_cfg(), form), headers={"Cache-Control": "no-store", "Pragma": "no-cache"})
        except oauth.OAuthError as e:
            return _oauth_json(e)
        finally:
            w.close()

    @app.get("/api/connectors")
    def connectors():
        """Settings → Connections: every connector that registered, when it last spoke, live tokens."""
        ecfg = eff_cfg()
        return {"enabled": oauth.enabled(ecfg), "url": oauth.resource(ecfg), "armed_until": oauth.armed(conn), "connectors": oauth.connectors(conn)}

    @app.post("/api/connectors/arm")
    def connectors_arm():
        """'Allow a new connector': for the next few minutes a never-granted client may reach the consent page."""
        with commit_lock:
            return {"armed_until": oauth.arm(conn)}

    @app.post("/api/connectors/{client_id:path}/revoke")
    def connector_revoke(client_id: str):                   # a CIMD client_id is a URL, slashes and all
        with commit_lock:
            revoked = oauth.revoke_client(conn, client_id)
        if not revoked:
            raise HTTPException(404, "no such connector, or already revoked")
        return {"ok": True}

    def _oauth_ok(bearer: str) -> bool:
        w = _oauth_db()
        try:
            return oauth.check_access(w, bearer) is not None
        finally:
            w.close()

    @app.post("/mcp")
    async def mcp_http(request: Request):
        """`factotum mcp` over streamable HTTP for a skill on another machine or a claude.ai
        connector: one JSON-RPC message (or a batch) per POST, answered as JSON; notifications get
        202. The bearer is either `$FACTOTUM_MCP_TOKEN` or an OAuth access token this server issued
        (SPEC.md §15); with neither configured the route does not exist, and a bad token gets 401 with
        the metadata pointer a connector needs. Each request gets its own read-only connection (the
        Context's query_only pragma must not touch the API's connection) and a writer for stage_changes."""
        import hmac
        import os
        token = os.environ.get("FACTOTUM_MCP_TOKEN") or ""
        oa = _oauth_on()
        if not token and not oa:
            raise HTTPException(404)
        auth = request.headers.get("authorization") or ""
        bearer = auth[7:].strip() if auth.lower().startswith("bearer ") else ""
        try:
            ok = bool(token and bearer and hmac.compare_digest(bearer, token))
        except TypeError:                                    # a non-ASCII header is just a wrong token
            ok = False
        if not ok and oa and bearer:
            ok = await run_in_threadpool(_oauth_ok, bearer)
        if not ok:
            www = 'Bearer realm="factotum"'
            if oa:
                www += f', resource_metadata="{oauth.base_url(eff_cfg())}/.well-known/oauth-protected-resource"'
            if bearer:
                www += ', error="invalid_token"'
            return JSONResponse({"detail": "bad or missing bearer token"}, status_code=401, headers={"WWW-Authenticate": www})
        body = await request.body()
        return await run_in_threadpool(_mcp_handle, body)     # tool calls block (Mailbird, Slack, SQLite): never on the event loop

    def _mcp_allowed(ecfg: dict) -> set:
        """What the HTTP route (a remote skill or a connector) may call. Reads and stage_changes by
        default; a new draft (a leaked token must not fill Mailbird with drafts) and the Plaud
        subprocess only when server.mcp_http_tools opts in (a list, or "all"). A reply draft is never
        offered here: each request is its own run, so no thread was "seen"."""
        from . import mcp_server
        allowed = C.get(ecfg, "server.mcp_http_tools")
        if allowed == "all":
            allowed = {t["name"] for t in mcp_server.TOOLS}
        elif not isinstance(allowed, list):
            allowed = {t["name"] for t in mcp_server.TOOLS} - {"mail_draft_new", "plaud_search", "plaud_summary"}
        return set(allowed) - {"mail_draft_reply"}

    def _mcp_handle(body: bytes):
        from . import mcp_server
        try:
            msg = json.loads(body)
        except ValueError:
            return JSONResponse(mcp_server._err(None, -32700, "parse error"))
        db = db_path or C.db_path()
        reader = connect(db)
        ecfg = eff_cfg()
        allowed = _mcp_allowed(ecfg)
        try:
            sch = getattr(app.state, "scheduler", None)
            ctx = mcp_server.Context(reader, ecfg, run_dir=None, writer=lambda: connect(db), allowed=allowed,
                                     apply_writes=str(C.get(ecfg, "server.mcp_writes", "stage")) == "apply", source="connector",
                                     wake=sch.wake if sch is not None else None)
            if isinstance(msg, list):
                out = [r for r in (mcp_server.dispatch(ctx, m) for m in msg) if r is not None]
                return JSONResponse(out) if out else JSONResponse(None, status_code=202)
            resp = mcp_server.dispatch(ctx, msg)
        finally:
            reader.close()
        return JSONResponse(resp) if resp is not None else JSONResponse(None, status_code=202)

    @app.get("/mcp")
    def mcp_http_get():
        raise HTTPException(405, "POST JSON-RPC messages here; no server-initiated stream")

    def _reminder_press_due(token: str) -> bool:
        """A reminder's Done or Snooze counts a press only for a token `reminders.act` will take (sent, inside its 24 h) and
        only while a voice session is live: read on a connection of the route's own, so with nothing live the shared
        connection sees exactly the statements it saw before. A bad or used token never counts. Never raises."""
        try:
            c = _read_conn()
            try:
                r = c.execute("SELECT status, sent_at FROM reminders WHERE token = ?", (token,)).fetchone()
                if r is None or r[0] != "sent" or not r[1]:
                    return False
                import datetime as dt            # a local name: the parity harness replaces a module's `datetime` / `date`
                sent = dt.datetime.fromisoformat(r[1])
                if sent.tzinfo is None:
                    sent = sent.replace(tzinfo=dt.timezone.utc)
                if dt.datetime.now(dt.timezone.utc) - sent > reminders.TOKEN_TTL:
                    return False
                lv = rows(c, aloud_session.PRESS_READ)
                return bool(lv) and not aloud_session._stale(lv[0])
            finally:
                c.close()
        except Exception:                        # noqa: BLE001: the press is the route's extra, never its failure
            return False

    @app.get("/r/{token}")
    def reminder_action(token: str, a: str = "open"):
        """A reminder notification's buttons (SPEC.md §10): Done and Snooze. Plain links, so the phone's Access
        session authorises them; the token is single use for done/snooze and expires after 24 h. Open (the default)
        only an old ntfy notification still on a phone carries (ntfy was removed 2026-12-11): it still opens the task."""
        base = str(C.get(cfg, "server.public_url", "")).rstrip("/")
        if a in ("done", "snooze") and _reminder_press_due(token):
            _press_first()                       # a hand's change of a task (Planner's call 15): before act's batch commits
        try:
            with commit_lock:                    # a GET that writes: Done and Snooze commit on the shared connection
                res = reminders.act(conn, eff_cfg(), token, a)
        except reminders.TokenError as e:
            return HTMLResponse(_page("Factotum", e.why, base), status_code=e.status)
        if res["action"] == "open":
            return RedirectResponse(f"{base}/t/{res['task_id']}")
        what = {"done": "marked done", "snooze": f"snoozed; it fires again at {res.get('fire_at', '')[11:16]}"}[res["action"]]
        free = ask = None
        if res["action"] == "done":
            free = relations.freed_by(conn, res["task_id"])           # tasks that waited only on this one (stage 4b)
            k = reminders.hanging_on(conn, res["task_id"])            # open tasks that wait on it, its open goal: the outcome question (stage 5)
            if k > 0:
                ask = {"action": f"{base}/r/{token}/outcome", "hang": k, "ripples": bool(C.value(eff_cfg(), "claude.ripple.enabled"))}
        return HTMLResponse(_page(f"Task-{res['task_id']} {what}", res["task_name"], base, undo=bool(res.get("batch_id")), task_id=res["task_id"],
                                  free=free, ask=ask))

    @app.post("/r/{token}/outcome")
    def reminder_outcome(token: str, form: bytes = Body(b"")):
        """The optional outcome line after Done. Urlencoded form post outside /api; only a token whose
        reminder was closed from its link (and is still inside the 24 h) is accepted. A plain def (the raw
        body as bytes), so its batch runs on the thread pool under commit_lock, never on the event loop."""
        base = str(C.get(cfg, "server.public_url", "")).rstrip("/")
        text = _form(form).get("outcome", "")
        try:
            with commit_lock:
                res = reminders.save_outcome(conn, eff_cfg(), token, text)
        except reminders.TokenError as e:
            return HTMLResponse(_page("Factotum", e.why, base), status_code=e.status)
        if res.get("already"):                      # the form is used once: a second POST writes nothing and queues nothing
            return HTMLResponse(_page(f"Task-{res['task_id']}: nothing saved", "The outcome is already saved; change it in the task.", base, task_id=res["task_id"]))
        if not res["saved"]:
            return HTMLResponse(_page(f"Task-{res['task_id']}: nothing saved", res["task_name"], base, task_id=res["task_id"]))
        return HTMLResponse(_page(f"Task-{res['task_id']}: outcome saved", f"How it turned out: \u201c{res['outcome']}\u201d", base, undo=True, task_id=res["task_id"]))

    def index():
        return HTMLResponse(_index_html(), headers={"Cache-Control": "no-cache, must-revalidate"})

    # One explicit path per tab, never a `/{tab}` pattern (it would shadow /mcp).
    app.add_api_route("/", index, methods=["GET"], include_in_schema=False)
    for _tab in PAGE_TABS + SHORTCUT_PATHS:
        app.add_api_route(f"/{_tab}", index, methods=["GET"], include_in_schema=False)
    app.add_api_route("/t/{task_id:int}", lambda task_id: index(), methods=["GET"], include_in_schema=False)
    app.add_api_route("/c/{card_id:int}", lambda card_id: index(), methods=["GET"], include_in_schema=False)    # a card (stage 3)
    app.add_api_route("/help/voice", index, methods=["GET"], include_in_schema=False)    # the voice guide (stage 5, Task 7)
    app.add_api_route("/stats/publish", index, methods=["GET"], include_in_schema=False)  # task stats 2: the preview screen (Stats tab)

    # Task stats 2: the preview's frame. Outside /api (no JSON middleware, no build stamp), never /static, never STAMPED, behind
    # the same gate as the page itself. Rebuilt per request; only the three files of a bundle whose hash is the one in the address,
    # anything else a 404; served sandboxed (an opaque origin: the bundle never sees this origin's session or /api).
    def stats_preview_file(sha: str, file: str):
        data = _sp_read(lambda c, ecfg, today: stats_publish.preview_file(c, ecfg, today, sha, file))
        if data is None:
            return JSONResponse({"detail": "Not Found"}, status_code=404)
        return Response(data, media_type=stats_publish.PREVIEW_FILES[file], headers=dict(stats_publish.PREVIEW_HEADERS))

    app.add_api_route("/stats/preview/{sha}/{file}", stats_preview_file, methods=["GET"], include_in_schema=False)

    # The notifications-only service worker, at the root so its scope is the whole app; read from disk
    # per request and never cached unchecked, so a new version is active at once. Not in STAMPED: a
    # worker change must not reload open pages (the browser re-checks the worker itself).
    def service_worker():
        return Response((WEB / "sw.js").read_bytes(), media_type="text/javascript; charset=utf-8",
                        headers={"Cache-Control": "no-cache, must-revalidate"})

    app.add_api_route("/sw.js", service_worker, methods=["GET"], include_in_schema=False)

    # Review aloud's voice detector (aloud.detector): the five vendored files and nothing else under the versioned folder,
    # each with the type the browser demands and a year's cache (the folder name is the version; not in STAMPED). Outside
    # /api: no JSON middleware, no build stamp. Any other name is a 404, never the page.
    def vendor_vad(name: str):
        f = aloud_detector.path(name)
        if f is None or not f.is_file():
            return JSONResponse({"detail": "Not Found"}, status_code=404)
        return FileResponse(f, media_type=aloud_detector.FILES[name][0], headers={"Cache-Control": aloud_detector.CACHE})

    app.add_api_route(f"/vendor/vad/{aloud_detector.VERSION}/{{name}}", vendor_vad, methods=["GET"], include_in_schema=False)

    class NoCacheStatic(StaticFiles):
        async def get_response(self, path, scope):
            r = await super().get_response(path, scope)
            r.headers["Cache-Control"] = "no-cache, must-revalidate"
            if path.endswith(".webmanifest"):        # the host's mime table decides otherwise
                r.headers["content-type"] = "application/manifest+json"
            return r

    app.mount("/static", NoCacheStatic(directory=str(WEB)), name="static")
    app.state.conn = conn
    app.state.commit_lock = commit_lock        # read by a test that checks no lock is held while a machine is reached (stage 5)
    app.state.voice = None                       # the reading voice (speech.Voice), made on first need; tests put their own
    app.state.clips = None                       # Review aloud's clips (aloud.clips.Clips), made on first need
    app.state.ear = None                         # the listening model (speech.Ear), made on first need; tests put their own
    app.state.aloud_jobs = []                    # the warm / stop threads started after an answer
    app.state.shutting_down = False              # set first by the shutdown handler: no assistant is made after it (M6)
    app.state.assistant = None                   # Review aloud's assistant (aloud.assistant.Assistant), made at a sentence's first need; tests put their own
    app.state.aloud_told = set()                 # the sessions told once why their sentences cannot go to Claude
    app.state.aloud_said = {}                    # the assistant, stage 2: what was said to the live session's page by token (`_note_said`)
    app.state.aloud_note_said = _note_said       # the record's one door (a test drives it directly)

    app.state.keeper = aloud_keep.Keeper(db_file, lambda: [app.state.voice, app.state.ear], _own_cfg)   # the speech workers kept loaded in a live session
    app.state.lookups = outside.Lookups(db_file, _own_cfg)   # stage 4: the lookup worker; its thread starts when a lookup is queued

    def _shutdown() -> None:
        """The service stops: the keeper's thread; the clips queued ahead dropped (one would start the voice again); the
        reading voice and the listening model stopped, each on a thread of its own joined at most speech.STOP_GRACE_S + 1 s
        (a stop waits behind a call in flight; one still going after that is left to its daemon thread, and the worker to
        its stdin's end and its parent watch); the assistant's process ended (stdin closed, then the group; bounded). Never
        raises (part 5, task 7: before, the two workers ran on until systemd killed the unit's group)."""
        def quietly(what: str, fn) -> None:
            try:
                fn()
            except Exception as e:                    # noqa: BLE001: the shutdown goes on whatever one part does
                print(f"factotum: at shutdown, {what}: {type(e).__name__}: {e}", file=sys.stderr)
        with aloud_lock:                              # first: a warm job that runs after this makes no new assistant (`_assistant`)
            app.state.shutting_down = True
            a = app.state.assistant
        quietly("the keeper", app.state.keeper.stop)
        lk = getattr(app.state, "lookups", None)
        if lk is not None:                            # after the flag: no lookup starts, a running reader's group is killed
            quietly("the lookups", lk.stop)
        c = getattr(app.state, "clips", None)
        if c is not None:
            quietly("the clips", c.clear_queue)
        bound = time.monotonic() + speech.STOP_GRACE_S + 1
        stops = []
        for name in ("voice", "ear"):
            w = getattr(app.state, name, None)
            if w is not None:
                t = threading.Thread(target=quietly, args=(f"the {name}", w.stop), daemon=True, name=f"stop-{name}")
                t.start()
                stops.append(t)
        if a is not None:
            quietly("the assistant", lambda: a.end("restart", final=True))    # the watchdog thread stops with it
        for t in stops:
            t.join(max(bound - time.monotonic(), 0.0))
    app.router.on_shutdown.append(_shutdown)
    app.state.push_transport = None              # tests set an httpx.MockTransport for the push services
    app.state.chat_busy = set()                  # threads with a turn in flight (they cannot be deleted meanwhile)
    app.state.cfg = cfg
    app.state.chat_runner = chat_runner          # tests inject a fake; None means the real headless run
    return app
