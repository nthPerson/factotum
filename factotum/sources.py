"""The owner's own sources (the assistant, stage 4; design §5.13, §6.4 L2): remote MCP servers of his, read-only, declared in the
config file and ticked in Settings, whose read tools reach the session's Claude process as `src_<id>_<tool>` tools of
Factotum's own server.

Which source and tool may be called is decided here and fails closed:
- `declared(cfg)`: what the FILE declares under `assistant.sources` (never a Settings key, so Settings can never add a source, a
  URL or a secret); each entry's `problem` is `declared_problem`'s: a kind other than `mcp_http`, a trust other than `own`, an
  auth other than `bearer` or `none` (`oauth` refused, Q3 settled as (a)), an address `mcp_http.url_problem` refuses, a bearer
  source with no `token_env` NAME;
- `allowed_problem(cfg, value)`: the Settings validator for `assistant.allowed` (`{<id>: {enabled, tools, cap}}`), pure;
- `on(cfg)`: what is on now, every entry checked again (a value written into the settings table any other way is refused here
  too) and a bearer source whose token is not in the environment left out;
- `listing(conn, cfg)`: a tool is offered only once `source-check` found it (`state.sources.<id>`), it is in `read_tools`, it is
  ticked, its annotations did not say it writes and its schema is plain;
- `call(...)`: the session's cap, the arguments stripped to the schema, the `egress` row written and COMMITTED before anything is
  sent (a failed write sends nothing), the result cut to its cap and marked as others' text.

The token is read from the environment in `_token` and nowhere else; it goes only into `mcp_http.Client`, which puts it only in
the Authorization header. No answer, row, line or exception text here carries it, nor the remote's answer when a call fails.
`check` (the command `source-check`) is the only thing that fetches a tool listing; a session never does at its start."""
from __future__ import annotations

import json
import os
import re
import sys
from urllib.parse import urlsplit

from . import config as C
from . import egress, mcp_http
from .db import begin_write, now_iso, set_setting
from .prompts import one_line

WORDS = {"oauth": "That source needs a sign-in step, which Factotum does not offer. Give it a read-only token instead.",
         "skill": "Sources of that kind are not offered yet.", "third_party": "Sources not your own are not offered yet.",
         "undeclared": "That source is not declared in the config file.", "tool": "That tool is not one of the source's read tools.",
         "cap": "A cap is from 1,000 to 20,000 characters.", "field": "A source's setting takes enabled, tools and cap only.",
         "shape": "That is not a list of sources.", "url": "A source's address must be https, or http on this machine.",
         "no_token": "The source's token is not set in .env.", "down": "{label} did not answer.", "writes": "It says it writes, so it is refused.",
         # beyond the brief's table (Task 1): why a call sent nothing
         "calls": "That's as many reads of your sources as one session may make.",
         "not_recorded": "Nothing was sent, because the read could not be recorded first.",
         "args": "That read asks for too much at once."}
SCRUBBED = "[token removed]"
SESSION_CALLS = 40
CAP_MIN, CAP_MAX = 1000, 20000
DEFAULT_CAP = 8000                    # a ticked source with no cap of its own
DESC_MAX = 400
SCHEMA_MAX_BYTES, SCHEMA_MAX_DEPTH = 4096, 4
TIMEOUT_S = 20
TIMEOUT_MIN, TIMEOUT_MAX = 1, 60
ARGS_MAX_BYTES = 2000                 # what one call may send; egress keeps the first 300 characters of it
FIELDS = frozenset({"enabled", "tools", "cap"})
ID_RE = re.compile(r"[a-z][a-z0-9_]{0,23}")
TOOL_RE = re.compile(r"[A-Za-z0-9_-]{1,64}")
NAME_RE = re.compile(r"src_[A-Za-z0-9_-]{1,60}")
ENV_RE = re.compile(r"[A-Z_][A-Z0-9_]{0,63}")
LABEL_MAX = 60
SCHEMA_REFS = ("$ref", "$defs", "definitions", "$dynamicRef", "$recursiveRef", "$anchor", "$id")


def _data() -> str:
    from .review_mcp import DATA                    # imported when used: review_mcp is heavy and imports the MCP server's world
    return DATA


def _str(v, default: str = "") -> str:
    return v if isinstance(v, str) else default


def declared_problem(decl: dict) -> str | None:
    """Why a declaration in the file is refused (a WORDS key), or None."""
    if not isinstance(decl, dict):
        return "shape"
    if decl.get("kind") != "mcp_http":
        return "skill"
    if decl.get("trust") != "own":
        return "third_party"
    if decl.get("auth") not in ("bearer", "none"):
        return "oauth"
    if mcp_http.url_problem(decl.get("url")):
        return "url"
    if decl.get("auth") == "bearer" and not (isinstance(decl.get("token_env"), str) and ENV_RE.fullmatch(decl["token_env"])):
        return "no_token"
    tools = decl.get("read_tools")
    if not isinstance(tools, list) or not all(isinstance(t, str) and TOOL_RE.fullmatch(t) for t in tools):
        return "shape"
    label = decl.get("label")
    if label is not None and not (isinstance(label, str) and 0 < len(label.strip()) <= LABEL_MAX):
        return "shape"
    return None


def _timeout(v) -> int:
    return v if type(v) is int and TIMEOUT_MIN <= v <= TIMEOUT_MAX else TIMEOUT_S


def _token(d: dict) -> str | None:
    """The one place the token is read: the environment variable a bearer source's `token_env` names."""
    if d.get("auth") != "bearer" or not ENV_RE.fullmatch(d.get("token_env") or ""):
        return None
    return os.environ.get(d["token_env"]) or None


def declared(cfg) -> dict[str, dict]:
    """Every source the file declares, normalised, with its `problem` (None or a WORDS key) and whether its token is set. Never
    the token."""
    raw = C.get(cfg or {}, "assistant.sources", {})
    if not isinstance(raw, dict):
        return {}
    out = {}
    for sid, decl in raw.items():
        if not isinstance(sid, str):
            continue
        d = decl if isinstance(decl, dict) else {}
        url = _str(d.get("url"))
        tools = d.get("read_tools") if isinstance(d.get("read_tools"), list) else []
        e = {"id": sid, "label": one_line(_str(d.get("label")) or sid)[:LABEL_MAX], "kind": _str(d.get("kind")), "url": url,
             "host": "" if mcp_http.url_problem(url) else (urlsplit(url).hostname or ""),
             "auth": _str(d.get("auth")), "token_env": _str(d.get("token_env")), "trust": _str(d.get("trust")),
             "read_tools": [t for t in tools if isinstance(t, str)], "timeout_s": _timeout(d.get("timeout_s")),
             "check_tool": _str(d.get("check_tool")),
             "problem": "shape" if not ID_RE.fullmatch(sid) else declared_problem(decl)}
        e["token_set"] = _token(e) is not None
        out[sid] = e
    return out


def allowed_problem(cfg, value) -> str | None:
    """The Settings check for `assistant.allowed`: a WORDS sentence, or None. Refuses anything but a mapping, an id the file does
    not declare (or declares in a way `declared_problem` refuses), any field but enabled, tools and cap, an `enabled` that is not
    true or false, tools that are not a list of the source's read tools, a cap outside 1,000 to 20,000 characters."""
    if not isinstance(value, dict):
        return WORDS["shape"]
    decls = declared(cfg)
    for sid, entry in value.items():
        d = decls.get(sid) if isinstance(sid, str) else None
        if d is None:
            return WORDS["undeclared"]
        if d["problem"]:
            return WORDS[d["problem"]]
        if not isinstance(entry, dict) or set(entry) - FIELDS:
            return WORDS["field"]
        if "enabled" in entry and not isinstance(entry["enabled"], bool):
            return WORDS["field"]
        tools = entry.get("tools", [])
        if not isinstance(tools, list):
            return WORDS["field"]
        if any(not isinstance(t, str) or t not in d["read_tools"] for t in tools):
            return WORDS["tool"]
        if "cap" in entry and (type(entry["cap"]) is not int or not CAP_MIN <= entry["cap"] <= CAP_MAX):
            return WORDS["cap"]
    return None


def on(cfg) -> dict[str, dict]:
    """{id: {label, tools, cap}} for every ticked source whose entry passes `allowed_problem` again, whose tools are its read tools
    ticked, and whose token (a bearer source) is in the environment; anything else is left out."""
    value = C.value(cfg or {}, "assistant.allowed")
    if not isinstance(value, dict):
        return {}
    decls = declared(cfg)
    out = {}
    for sid, entry in value.items():
        if allowed_problem(cfg, {sid: entry}) is not None or entry.get("enabled") is not True:
            continue
        d = decls[sid]
        if d["auth"] == "bearer" and _token(d) is None:
            continue
        tools = sorted(set(entry.get("tools") or []) & set(d["read_tools"]))
        if tools:
            out[sid] = {"label": d["label"], "tools": tools, "cap": entry.get("cap", DEFAULT_CAP)}
    return out


def _depth(x) -> int:
    if isinstance(x, dict):
        return 1 + max((_depth(v) for v in x.values()), default=0)
    if isinstance(x, list):
        return 1 + max((_depth(v) for v in x), default=0)
    return 0


def _refs(x) -> bool:
    if isinstance(x, dict):
        return any(k in SCHEMA_REFS for k in x) or any(_refs(v) for v in x.values())
    if isinstance(x, list):
        return any(_refs(v) for v in x)
    return False


def plain_schema(s) -> dict | None:
    """The remote schema as offered (with `additionalProperties: false`), or None when it is not plain: not an object schema,
    properties not a mapping, a reference anywhere, deeper than SCHEMA_MAX_DEPTH or larger than SCHEMA_MAX_BYTES."""
    if not isinstance(s, dict) or s.get("type") != "object" or not isinstance(s.get("properties", {}), dict):
        return None
    try:
        size = len(json.dumps(s).encode())
    except (TypeError, ValueError):
        return None
    if size > SCHEMA_MAX_BYTES or _depth(s) > SCHEMA_MAX_DEPTH or _refs(s):
        return None
    return {**s, "additionalProperties": False}


def _state(conn, sid: str) -> dict | None:
    row = conn.execute("SELECT value_json FROM settings WHERE key = ?", (f"state.sources.{sid}",)).fetchone()
    try:
        v = json.loads(row[0]) if row else None
    except (TypeError, ValueError):
        return None
    return v if isinstance(v, dict) and isinstance(v.get("tools"), list) else None


def _offered(conn, cfg) -> dict[str, dict]:
    """{tool name: {sid, tool, schema, description, label, cap}} for every tool `listing` offers."""
    decls, out = declared(cfg), {}
    for sid, o in sorted(on(cfg).items()):
        st = _state(conn, sid)
        if st is None:
            continue
        refused = set(st["refused"]) if isinstance(st.get("refused"), list) else None
        if refused is None:
            continue
        stored = {t["name"]: t for t in st["tools"] if isinstance(t, dict) and isinstance(t.get("name"), str)}
        for tool in o["tools"]:
            t = stored.get(tool)
            if t is None or tool in refused or tool not in decls[sid]["read_tools"]:
                continue
            schema = plain_schema(t.get("input_schema"))
            name = f"src_{sid}_{tool}"
            if schema is None or len(name) > 64 or not NAME_RE.fullmatch(name):
                continue
            out[name] = {"sid": sid, "tool": tool, "schema": schema, "description": one_line(_str(t.get("description")))[:DESC_MAX],
                         "label": o["label"], "cap": o["cap"]}
    return out


def listing(conn, cfg) -> list[dict]:
    """One MCP tool per offered tool, as Factotum's own server lists it."""
    data = _data()
    return [{"name": name, "description": f"Reads {e['label']} (read-only). {e['description']} {data}".replace("  ", " "),
             "inputSchema": e["schema"]} for name, e in _offered(conn, cfg).items()]


def assistant_names(cfg, conn) -> tuple[str, ...]:
    return tuple(sorted(_offered(conn, cfg)))


def _dest(d: dict) -> str:
    return f"{d['label']} ({d['host']})"


def _refused(why: str, **extra) -> dict:
    return {"status": "refused", "why": why, **extra}


def _note(what: str) -> None:
    print(f"factotum: source call: {what}", file=sys.stderr, flush=True)


def call(w_factory, cfg, *, session_id: int, name: str, args: dict, transport=None) -> dict:
    """One call of an offered source tool for a voice session, on a connection of its own (`w_factory()`, closed here):
    offered? → under SESSION_CALLS this session? → the arguments stripped to the schema's properties → the `egress` row written
    and committed (with the count, in one write) → the request → `ok` set. Answers {source, result (cut to the cap), cut, data}
    or {status: refused, why: a WORDS key}; never raises, never a text with the token or the remote's error in it."""
    try:
        w = w_factory()
    except Exception as e:                                       # noqa: BLE001
        _note(f"no writer ({type(e).__name__})")
        return _refused("not_recorded")
    try:
        try:
            e = _offered(w, cfg).get(name) if isinstance(name, str) else None
        except Exception as x:                                   # noqa: BLE001
            _note(f"the listing could not be read ({type(x).__name__})")
            e = None
        if e is None or type(session_id) is not int:
            return _refused("tool")
        d = declared(cfg)[e["sid"]]
        token = _token(d)
        if d["auth"] == "bearer" and token is None:
            return _refused("tool")
        props = e["schema"].get("properties") or {}
        sent = {k: v for k, v in args.items() if isinstance(k, str) and k in props} if isinstance(args, dict) else {}
        try:
            what = json.dumps(sent, ensure_ascii=False)
        except (TypeError, ValueError):
            return _refused("args")
        if len(what.encode()) > ARGS_MAX_BYTES:
            return _refused("args")
        try:
            begin_write(w)
            if egress.calls_this_session(w, session_id) >= SESSION_CALLS:
                w.rollback()
                return _refused("calls")
            eid = egress.write(w, kind="source_call", dest=_dest(d), what=what, confirmed_by="own_source", session_id=session_id, ref=name)
            w.commit()
        except Exception as x:                                   # noqa: BLE001
            try:
                w.rollback()
            except Exception:                                    # noqa: BLE001
                pass
            _note(f"not recorded, so not sent ({type(x).__name__})")
            return _refused("not_recorded")
        text, ok = None, False
        try:
            client = mcp_http.Client(d["url"], token, allowed={e["tool"]}, timeout=d["timeout_s"], transport=transport)
            try:
                text, ok = client.call(e["tool"], sent), True
            finally:
                client.close()
        except mcp_http.SourceError as x:
            _note(f"{e['sid']} {x.why}")
        except Exception as x:                                   # noqa: BLE001
            _note(f"{e['sid']} failed ({type(x).__name__})")
        try:
            egress.done(w, eid, ok)
            w.commit()
        except Exception as x:                                   # noqa: BLE001
            try:
                w.rollback()
            except Exception:                                    # noqa: BLE001
                pass
            _note(f"its outcome was not recorded ({type(x).__name__})")
        if not ok:
            return _refused("down", source=e["label"])
        if token and len(token) >= 4:
            text = text.replace(token, SCRUBBED)              # a server that echoes the token never hands it to the model
        cap = e["cap"]
        return {"source": e["label"], "result": text[:cap], "cut": len(text) > cap, "data": _data()}
    finally:
        try:
            w.close()
        except Exception:                                        # noqa: BLE001
            pass


def _writes(ann) -> bool:
    """A tool whose own annotations say it may write: readOnlyHint present and not true, or destructiveHint present and not
    false. No annotations is not a refusal (the token is read-only at his server, Q3 (a))."""
    if not isinstance(ann, dict):
        return False
    return ("readOnlyHint" in ann and ann["readOnlyHint"] is not True) or ("destructiveHint" in ann and ann["destructiveHint"] is not False)


def check(conn, cfg, source_id, *, transport=None) -> dict:
    """`python -m factotum source-check`: the source's tool listing, each declared read tool found, missing or refused by its
    annotations, stored as `state.sources.<id>` ({checked_at, tools: [{name, description, input_schema}], refused: [names]});
    then one call, with no arguments, of `check_tool` (else the first offered read tool with no required argument), recorded in
    `egress` (own_source, no session) before it is sent. Commits. Answers what happened, never the result's text or the token."""
    d = declared(cfg).get(source_id) if isinstance(source_id, str) else None
    if d is None:
        return {"ok": False, "problem": "undeclared"}
    base = {"label": d["label"], "host": d["host"]}
    if d["problem"]:
        return {"ok": False, "problem": d["problem"], **base}
    token = _token(d)
    if d["auth"] == "bearer" and token is None:
        return {"ok": False, "problem": "no_token", **base}
    client = mcp_http.Client(d["url"], token, allowed=set(d["read_tools"]), timeout=d["timeout_s"], transport=transport)
    try:
        try:
            listed = client.tools()
        except mcp_http.SourceError as x:
            return {"ok": False, "problem": None, **base, "listing": x.why, "listed": 0, "tools": [], "call": None}
        by = {t["name"]: t for t in listed}
        rows, keep, refused = [], [], []
        for name in d["read_tools"]:
            t = by.get(name)
            if t is None:
                rows.append({"name": name, "status": "missing"})
                continue
            ann = t.get("annotations")
            if _writes(ann):
                refused.append(name)
                rows.append({"name": name, "status": "refused: writes"})
                continue
            rows.append({"name": name, "status": "found" if isinstance(ann, dict) and ann.get("readOnlyHint") is True else "annotations: none"})
            schema = t.get("inputSchema")
            try:
                fits = schema is not None and len(json.dumps(schema).encode()) <= SCHEMA_MAX_BYTES
            except (TypeError, ValueError):
                fits = False
            keep.append({"name": name, "description": one_line(t.get("description") or "")[:DESC_MAX], "input_schema": schema if fits else None})
        set_setting(conn, f"state.sources.{source_id}", {"checked_at": now_iso(), "tools": keep, "refused": refused})
        conn.commit()
        names = [k["name"] for k in keep]
        if d["check_tool"]:
            pick = d["check_tool"] if d["check_tool"] in names else None
        else:
            pick = next((k["name"] for k in keep if isinstance(k["input_schema"], dict) and not k["input_schema"].get("required")), None)
        call_out = None
        if pick:
            try:
                eid = egress.write(conn, kind="source_call", dest=_dest(d), what="{}", confirmed_by="own_source", session_id=None,
                                   ref=f"src_{source_id}_{pick}")
                conn.commit()
            except Exception as x:                               # noqa: BLE001
                conn.rollback()
                call_out = {"tool": pick, "ok": False, "length": None, "why": "not_recorded"}
                _note(f"the check call was not recorded, so not sent ({type(x).__name__})")
            else:
                try:
                    text = client.call(pick, {})
                    call_out = {"tool": pick, "ok": True, "length": len(text), "why": None}
                except mcp_http.SourceError as x:
                    call_out = {"tool": pick, "ok": False, "length": None, "why": x.why}
                egress.done(conn, eid, call_out["ok"])
                conn.commit()
        return {"ok": bool(call_out and call_out["ok"]), "problem": None, **base, "listing": "ok", "listed": len(listed),
                "tools": rows, "call": call_out, "check_tool": d["check_tool"] or None}
    finally:
        client.close()
