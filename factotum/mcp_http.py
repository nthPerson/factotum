"""A remote MCP server over Streamable HTTP, read-only by construction (the assistant, stage 4; design §5.13): the Mailbird
client's shape (`mailbird.Client`) generalised for the owner's own sources.

    Client(url, token, allowed={...}, timeout=20).tools()            -> [{name, description, inputSchema, annotations}]
    Client(url, token, allowed={...}, timeout=20).call(tool, args)   -> the result's text

What it never does, whatever the server answers or the caller passes:
- call a tool outside `allowed`: refused (`not_allowed`) before any request, `initialize` included;
- turn TLS verification off (there is no switch), speak plain http to anything but this machine (a loopback host), or reach an
  IP literal that is not loopback, a URL with user info, or one two parsers read differently (`url_problem`);
- follow a redirect (a 3xx is an `http` error) or take a proxy from the environment (`trust_env=False`);
- send the token anywhere but the `Authorization` header of a request to the configured URL;
- read more than `MAX_REPLY_BYTES` of an answer (read incrementally, so a server sending 50 MB costs at most the cap) or wait past
  `timeout` for one (connect and read bounded by httpx, the whole answer by a monotonic deadline);
- put the token, an answer's body, a server's error message or an underlying exception's text into a `SourceError`: its text is
  a fixed sentence with the host and, for `http`, the status; the exception it replaces is never chained.
"""
from __future__ import annotations

import ipaddress
import json
import re
import time
from urllib.parse import urlsplit

import httpx

LOOPBACK = {"127.0.0.1", "localhost", "::1"}
WHYS = ("unreachable", "http", "refused", "not_allowed", "bad_reply")
MAX_REPLY_BYTES = 1_000_000
MAX_PAGES = 10                       # tools/list pages followed through nextCursor
MAX_TOOLS = 500
TIMEOUT_MIN, TIMEOUT_MAX = 1.0, 60.0
CONNECT_MAX = 10.0
PROTOCOL = "2025-06-18"
HOST_RE = re.compile(r"(?=.{1,253}$)(?!-)[a-z0-9-]{1,63}(?<!-)(\.(?!-)[a-z0-9-]{1,63}(?<!-))*")
HEADER_RE = re.compile(r"[\x21-\x7e]{1,200}")       # a session id or protocol version we echo back: printable, no spaces, short


class SourceError(RuntimeError):
    """`why` is one of WHYS; the text is fixed words, a host and a status, never a body, a message from the server or a secret."""

    def __init__(self, why: str, detail: str = ""):
        self.why = why if why in WHYS else "bad_reply"
        super().__init__(f"{self.why}: {detail}" if detail else self.why)


def url_problem(url) -> str | None:
    """Why this URL may not be a source's address, or None. https to a plain DNS name or a loopback address, or http to a loopback
    host only; never user info, a fragment, a port that is not a number, any other IP literal (any form a resolver may read as a
    number included), or an address two parsers read differently."""
    if not isinstance(url, str) or not url or len(url) > 2000:
        return "not an address"
    try:
        u = urlsplit(url)
        host = (u.hostname or "").rstrip(".").lower()
        u.port                                                     # raises on a port that is not a number
        other = httpx.URL(url).raw_host.decode("ascii").lower().rstrip(".").strip("[]")
    except (ValueError, httpx.InvalidURL, UnicodeError):
        return "not an address"
    if u.scheme not in ("https", "http") or not host or u.username is not None or u.password is not None or u.fragment:
        return "not an address"
    if other != host:
        return "two readings"
    loop = host in LOOPBACK
    if u.scheme == "http" and not loop:
        return "http only to this machine"
    if loop:
        return None
    try:
        ipaddress.ip_address(host)
    except ValueError:
        pass
    else:
        return "an IP address"
    if not HOST_RE.fullmatch(host) or host.rsplit(".", 1)[-1].isdigit() or "." not in host or host.endswith(".localhost"):
        return "not a plain name"
    if re.fullmatch(r"[0-9a-fx.]+", host) and any(c.isdigit() for c in host):
        return "not a plain name"                                  # 0x7f.1 and friends: a resolver may read them as a number
    return None


TRANSPORT = None          # a factory () -> httpx transport used when a Client is given none; tests/conftest.py sets one that
                          # reaches only this machine. None: httpx's own (the service).


class Client:
    def __init__(self, url: str, token: str | None, *, allowed: set[str], timeout: float, transport=None):
        if url_problem(url):
            raise SourceError("not_allowed", "the address is not one a source may have")
        if token is not None and (not isinstance(token, str) or not token or len(token) > 4096
                                  or not all(0x21 <= ord(c) <= 0x7E for c in token)):
            raise SourceError("not_allowed", "the token is not one header value")
        self.url = url
        self.host = urlsplit(url).hostname or ""
        self._token = token
        self.allowed = frozenset(t for t in (allowed or ()) if isinstance(t, str) and t)
        try:
            t = float(timeout)
        except (TypeError, ValueError):
            t = 20.0
        self.timeout = min(max(t, TIMEOUT_MIN), TIMEOUT_MAX)
        if transport is None and TRANSPORT is not None:
            transport = TRANSPORT()
        self._client = httpx.Client(verify=True, follow_redirects=False, trust_env=False, transport=transport,
                                    timeout=httpx.Timeout(self.timeout, connect=min(self.timeout, CONNECT_MAX)))
        self._id = 0
        self._session: str | None = None
        self._protocol: str | None = None
        self._ready = False

    # --- the wire

    def _headers(self) -> dict:
        h = {"Content-Type": "application/json", "Accept": "application/json, text/event-stream"}
        if self._token:
            h["Authorization"] = f"Bearer {self._token}"
        if self._session:
            h["Mcp-Session-Id"] = self._session
        if self._protocol:
            h["MCP-Protocol-Version"] = self._protocol
        return h

    def _post(self, body: dict) -> tuple[int, dict, bytes]:
        deadline = time.monotonic() + self.timeout
        try:
            with self._client.stream("POST", self.url, headers=self._headers(), content=json.dumps(body).encode()) as r:
                status, headers = r.status_code, {k.lower(): v for k, v in r.headers.items()}
                buf = bytearray()
                if status == 200:
                    for chunk in r.iter_bytes():
                        buf += chunk
                        if len(buf) > MAX_REPLY_BYTES:
                            raise SourceError("bad_reply", f"{self.host} answered more than the cap")
                        if time.monotonic() > deadline:
                            raise SourceError("unreachable", f"{self.host} took too long")
        except SourceError:
            raise
        except (httpx.HTTPError, OSError, ValueError):
            raise SourceError("unreachable", f"{self.host} could not be reached") from None
        return status, headers, bytes(buf)

    def _envelope(self, method: str, raw: bytes, ctype: str, want_id: int) -> dict:
        try:
            if "text/event-stream" in ctype:
                msgs = []
                for line in raw.decode("utf-8").splitlines():
                    if line.startswith("data:"):
                        msgs.append(json.loads(line[5:].strip()))
                env = next((m for m in msgs if isinstance(m, dict) and m.get("id") == want_id), None)
            else:
                env = json.loads(raw.decode("utf-8")) if raw else None
        except (ValueError, UnicodeError):
            raise SourceError("bad_reply", f"{self.host} answered {method} with something that is not JSON") from None
        if not isinstance(env, dict) or env.get("id") != want_id:
            raise SourceError("bad_reply", f"{self.host} gave no answer to {method}")
        if env.get("error") is not None:
            raise SourceError("refused", f"{self.host} refused {method}")
        res = env.get("result")
        if not isinstance(res, dict):
            raise SourceError("bad_reply", f"{self.host} answered {method} without a result")
        return res

    def _rpc(self, method: str, params: dict | None) -> dict:
        self._id += 1
        body: dict = {"jsonrpc": "2.0", "id": self._id, "method": method}
        if params is not None:
            body["params"] = params
        status, headers, raw = self._post(body)
        if status != 200:
            raise SourceError("http", f"{self.host} answered HTTP {status} to {method}")
        sid = headers.get("mcp-session-id")
        if sid and HEADER_RE.fullmatch(sid):
            self._session = sid
        return self._envelope(method, raw, headers.get("content-type", ""), self._id)

    def _notify(self, method: str) -> None:
        status, _, _ = self._post({"jsonrpc": "2.0", "method": method})
        if status not in (200, 202, 204):
            raise SourceError("http", f"{self.host} answered HTTP {status} to {method}")

    def _open(self) -> None:
        if self._ready:
            return
        res = self._rpc("initialize", {"protocolVersion": PROTOCOL, "capabilities": {},
                                       "clientInfo": {"name": "factotum", "version": "1"}})
        v = res.get("protocolVersion")
        self._protocol = v if isinstance(v, str) and HEADER_RE.fullmatch(v) else None
        self._notify("notifications/initialized")
        self._ready = True

    # --- what callers use

    def tools(self) -> list[dict]:
        """tools/list, every page (at most MAX_PAGES, MAX_TOOLS): [{name, description, inputSchema, annotations}] with each value
        of the type it should be, else "" or None."""
        self._open()
        out: list[dict] = []
        cursor = None
        for _ in range(MAX_PAGES):
            res = self._rpc("tools/list", {"cursor": cursor} if cursor else {})
            listed = res.get("tools")
            if not isinstance(listed, list):
                raise SourceError("bad_reply", f"{self.host} listed no tools")
            for t in listed:
                if isinstance(t, dict) and isinstance(t.get("name"), str) and t["name"] and len(out) < MAX_TOOLS:
                    out.append({"name": t["name"],
                                "description": t["description"] if isinstance(t.get("description"), str) else "",
                                "inputSchema": t["inputSchema"] if isinstance(t.get("inputSchema"), dict) else None,
                                "annotations": t["annotations"] if isinstance(t.get("annotations"), dict) else None})
            cursor = res.get("nextCursor")
            if not isinstance(cursor, str) or not cursor:
                break
        return out

    def call(self, tool: str, args: dict) -> str:
        """tools/call for one allowed tool; the text of its result (its structured content as JSON when it gave no text)."""
        if not isinstance(tool, str) or tool not in self.allowed:
            raise SourceError("not_allowed", "that tool is not one this client may call")
        self._open()
        res = self._rpc("tools/call", {"name": tool, "arguments": args if isinstance(args, dict) else {}})
        if res.get("isError") is not False and res.get("isError") is not None:
            raise SourceError("refused", f"{self.host} answered {tool} with an error")
        content = res.get("content")
        parts = [c.get("text") for c in content if isinstance(c, dict) and c.get("type") == "text" and isinstance(c.get("text"), str)] \
            if isinstance(content, list) else []
        if parts:
            return "".join(parts)
        if "structuredContent" in res:
            return json.dumps(res["structuredContent"], ensure_ascii=False)
        return ""

    def close(self) -> None:
        self._client.close()
