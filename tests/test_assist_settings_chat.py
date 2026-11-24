"""The assistant, stage 2B, Task 9: Settings' switch for the assistant (saved alone, Talk re-read after it) with the sentences'
measured costs, and Chat's read-only list of spoken sessions (each session thread apart, opened as plain text with no send box and
no Delete). The page's own functions are cut out of factotum/web/app.js and run in node with small stubs."""
import json
import re
import subprocess

import pytest

from test_aloud_page import JS, NODE, _fn


def _node(script):
    if NODE is None:
        pytest.skip("node is not installed")
    got = subprocess.run([NODE, "-"], input=script, capture_output=True, text=True, timeout=30)
    assert got.returncode == 0, got.stderr[-3000:]
    return json.loads(got.stdout.strip().splitlines()[-1])


def _whole(name):
    """One top-level function of the page, from its first line to its closing brace (two spaces in)."""
    i = JS.index(f"\n  async function {name}(") if f"\n  async function {name}(" in JS else JS.index(f"\n  function {name}(")
    return JS[i:JS.index("\n  }\n", i) + 4]


def _settings_body():
    s = _fn("renderSettings")
    return s[s.index("return `<div class=\"settings\">"):]


def test_the_switch_is_drawn_and_saved_alone():
    body = _settings_body()
    sentences, switch = body.index("f('review.aloud.sentences'"), body.index("f('assistant.enabled', 'Talk on every tab (the assistant)'")
    voice = body.index("f('speech.voice'")
    assert sentences < switch < voice
    assert "bool('assistant.enabled')" in body[switch:voice]
    assert body.index("${aloudFieldHtml()}") < body.index("${aloudAssistFieldHtml()}") < body.index("f('links.suggestions_per_review'")
    # saveSettings sends what changed and nothing else, and reads GET /api/aloud again for this key (Talk comes or goes).
    r = _node(r"""
const calls = [], toasts = [];
let settings = { accounts: [], effective: {} };
const settingsDirty = new Map([['assistant.enabled', false]]);
let infos = 0, drawn = 0;
const api = async (path, opts) => { calls.push({ path, method: opts && opts.method, body: opts && opts.body ? JSON.parse(opts.body) : null }); return { accounts: [], effective: { 'assistant.enabled': false } }; };
const toast = t => toasts.push(t), render = () => {}, heldSettingsBox = () => null, restoreSettingsBox = () => {};
const aloudInfo = async () => { infos++; }, aloudSettingsDrawn = () => { drawn++; };
""" + _whole("saveSettings") + r"""
(async () => { await saveSettings(); await new Promise(r => setTimeout(r, 0));
  console.log(JSON.stringify({ calls, infos, drawn, left: settingsDirty.size })); })();
""")
    assert r["calls"] == [{"path": "/api/settings", "method": "PUT", "body": {"values": {"assistant.enabled": False}}}]
    assert r["infos"] == 1 and r["drawn"] == 1 and r["left"] == 0


def test_the_switch_is_a_settings_key_with_its_default():
    from factotum import config as C
    assert "assistant.enabled" in C.SETTINGS_KEYS and C.DEFAULTS["assistant.enabled"] is True
    assert re.search(r"<label class=\"sw\"><input type=\"checkbox\" id=\"s-\$\{key\}\" data-key=\"\$\{key\}\"", _fn("renderSettings"))


def test_the_sentences_hint_states_the_measured_costs():
    """The measured costs (SETUP §23, the paid checks of 2026-11-24) are stated on the assistant's switch, whose sessions they
    were measured on; the sentences' own hint stays 8fb301c's word for word (tests/test_aloud_page.py, never edited, pins it)."""
    body = _settings_body()
    sw = next(x for x in body.splitlines() if "f('assistant.enabled'" in x)
    hint = sw.split("', bool(")[0].lower()
    for words in ("about a cent", "seven cents", "$1.00", "api prices"):
        assert words in hint, words
    for word in ("blocked", "dependency"):
        assert word not in hint


SESSION_TEXT = '<img src=x onerror=alert(1)> **bold** & "q"'
CHAT = r"""
const esc = s => String(s == null ? '' : s).replace(/[&<>"]/g, c => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;' }[c]));
const md = s => '<p>MD:' + s + '</p>';
const composer = () => '<div class="composer"><textarea id="cmd"></textarea></div>';
const proposalsHtml = () => '', draftsHtml = () => '', liveHtml = () => '';
let settings = null; const ui = { chatDrawer: false };
const folds = {}; const folded = (k, d) => Object.prototype.hasOwnProperty.call(folds, k) ? folds[k] : !!d;
let chat = { threads: null, current: null, messages: [], live: null, busy: false, place: null };
let renders = 0; const render = () => { renders++; };
const T = "%s";
let threadsAnswer = () => ({ threads: [{ id: 1, title: 'Plan the week', created_at: '2026-11-20T10:00:00', origin: null }],
  sessions: [{ id: 9, title: null, created_at: '2026-11-24T08:00:00', origin: 'assistant', device: 'iPhone <b>', started_at: '2026-11-24T08:00:00' }] });
const threadAnswers = { 1: { thread: { id: 1, title: 'Plan the week', origin: null }, messages: [{ id: 1, role: 'user', text: 'hi' }, { id: 2, role: 'assistant', text: T }] },
  9: { thread: { id: 9, title: null, origin: 'assistant' }, messages: [{ id: 3, role: 'user', text: T, via: 'said' }, { id: 4, role: 'assistant', text: T, via: 'said', not_said: [T] }] } };
const api = async path => { if (path === '/api/chat/threads') return threadsAnswer(); const id = +path.split('/').pop(); if (threadAnswers[id]) return threadAnswers[id]; const e = new Error('404'); e.status = 404; throw e; };
""".replace("%s", SESSION_TEXT.replace('"', '\\"'))


def _chat(body):
    fns = "\n".join(_fn(n) for n in ("loadChatThreads", "loadChatThread", "messageHtml", "sessionMessageHtml", "renderChat", "threadTag", "sessionsHtml"))
    return _node(CHAT + fns + "\n(async () => { const out = {};\n" + body + "\nconsole.log(JSON.stringify(out)); })();\n")


def test_session_threads_are_listed_apart_and_read_only():
    r = _chat(r"""
await loadChatThreads(); out.chatCur = chat.current; out.chat = renderChat();
folds['chat:sessions'] = false; out.list = renderChat();
await loadChatThread(9); out.session = renderChat();
""")
    assert r["chatCur"] == 1
    chat_html = r["chat"]
    assert 'id="cmd"' in chat_html and 'id="chat-delete"' in chat_html and "read only" not in chat_html
    assert "Spoken sessions" in chat_html and 'data-thread="9"' not in chat_html      # folded at first
    lst = r["list"]
    assert lst.index("Spoken sessions") > lst.index('data-thread="1"') and 'data-thread="9"' in lst
    assert "iPhone &lt;b&gt;" in lst and "iPhone <b>" not in lst
    s = r["session"]
    assert 'id="cmd"' not in s and 'id="chat-delete"' not in s
    assert "A spoken session, read only. + New starts a chat." in s
    assert 'data-thread="9"' in s      # its group opens while one of its threads is current


def test_a_session_thread_draws_its_messages_as_plain_text():
    r = _chat(r"""
await loadChatThreads(); await loadChatThread(9); out.html = renderChat();
await loadChatThread(1); out.chat = renderChat();
""")
    h = r["html"]
    assert "<img" not in h and "MD:" not in h and "<b>bold" not in h
    assert h.count("&lt;img src=x onerror=alert(1)&gt; **bold** &amp; &quot;q&quot;") == 3
    assert "written, not said" in h
    assert "MD:" in r["chat"]      # an ordinary Chat thread is drawn as before


def test_the_page_lists_sessions_from_an_older_server():
    r = _chat(r"""
threadsAnswer = () => ({ threads: [{ id: 1, title: 'Plan the week', created_at: '2026-11-20T10:00:00', origin: null }] });
await loadChatThreads(); out.sessions = chat.sessions; out.html = renderChat();
""")
    assert r["sessions"] == [] and "Spoken sessions" not in r["html"] and 'id="cmd"' in r["html"]


def test_a_pruned_session_thread_is_handled():
    r = _chat(r"""
await loadChatThreads(); await loadChatThread(77); out.cur = chat.current; out.html = renderChat();
""")
    assert r["cur"] is None and 'id="cmd"' in r["html"] and "read only" not in r["html"]


def test_the_session_fold_has_its_own_handler():
    w = _fn("wire")
    assert "getElementById('chat-sessions-fold')" in w and "setFold('chat:sessions', !folded('chat:sessions', true))" in w
