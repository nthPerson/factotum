"""A small MCP server over HTTP on 127.0.0.1 for the stage-4 source tests (never a real network): `initialize`, the
`notifications/initialized` notification, `tools/list` and `tools/call`, a bearer token checked, the session id required
after `initialize`, and switches for what a hostile or broken server does (an event stream, a redirect, a huge answer, an
error status). Every request is kept in `requests` (path, headers, raw body) so a test can read what was sent."""
from __future__ import annotations

import json
import threading
from contextlib import contextmanager
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

RESULT_MARK = "RESULT-TEXT-MARKER"
SESSION = "sess-7f3a"

TOOLS = [
    {"name": "search", "description": "Search the notes.",
     "inputSchema": {"type": "object", "properties": {"query": {"type": "string"}, "limit": {"type": "integer"}}, "required": ["query"]},
     "annotations": {"readOnlyHint": True}},
    {"name": "recent_activity", "description": "What happened lately.",
     "inputSchema": {"type": "object", "properties": {"days": {"type": "integer"}}}},
    {"name": "read_note", "description": "Read one note.",
     "inputSchema": {"type": "object", "properties": {"id": {"type": "string"}}, "required": ["id"]},
     "annotations": {"readOnlyHint": True, "title": "Read a note"}},
    {"name": "save_memory", "description": "Save a memory.",
     "inputSchema": {"type": "object", "properties": {"text": {"type": "string"}}, "required": ["text"]},
     "annotations": {"readOnlyHint": False, "destructiveHint": False}},
]


class Fake:
    def __init__(self, *, token: str | None = None, tools=None, result=None, sse: bool = False, redirect_to: str | None = None,
                 status: int | None = None, huge: int = 0, error_body: str = ""):
        self.token, self.tools, self.sse = token, TOOLS if tools is None else tools, sse
        self.result = result if result is not None else (lambda name, args: f"{RESULT_MARK} {name}")
        self.redirect_to, self.status, self.huge, self.error_body = redirect_to, status, huge, error_body
        self.requests: list[dict] = []
        self.url = ""

    def answer(self, h: BaseHTTPRequestHandler) -> None:
        n = int(h.headers.get("Content-Length") or 0)
        raw = h.rfile.read(n)
        self.requests.append({"path": h.path, "headers": dict(h.headers), "body": raw.decode("utf-8", "replace")})
        if self.redirect_to:
            h.send_response(302); h.send_header("Location", self.redirect_to); h.send_header("Content-Length", "0"); h.end_headers()
            return
        if self.status:
            body = self.error_body.encode()
            h.send_response(self.status); h.send_header("Content-Length", str(len(body))); h.end_headers(); h.wfile.write(body)
            return
        if self.token is not None and h.headers.get("Authorization") != f"Bearer {self.token}":
            h.send_response(401); h.send_header("Content-Length", "0"); h.end_headers()
            return
        msg = json.loads(raw or b"{}")
        method = msg.get("method")
        if method != "initialize" and h.headers.get("Mcp-Session-Id") != SESSION:
            h.send_response(400); h.send_header("Content-Length", "0"); h.end_headers()
            return
        if "id" not in msg:                                              # a notification
            h.send_response(202); h.send_header("Content-Length", "0"); h.end_headers()
            return
        if method == "initialize":
            out = {"result": {"protocolVersion": "2025-06-18", "capabilities": {"tools": {}}, "serverInfo": {"name": "fake", "version": "1"}}}
        elif method == "tools/list":
            out = {"result": {"tools": self.tools}}
        elif method == "tools/call":
            p = msg.get("params") or {}
            if self.huge:
                out = {"result": {"content": [{"type": "text", "text": "x" * self.huge}]}}
            else:
                r = self.result(p.get("name"), p.get("arguments"))
                out = {"result": r} if isinstance(r, dict) else {"result": {"content": [{"type": "text", "text": r}]}}
        else:
            out = {"error": {"code": -32601, "message": "no such method"}}
        body = json.dumps({"jsonrpc": "2.0", "id": msg["id"], **out}).encode()
        if self.sse:
            body = b"event: message\r\ndata: " + body + b"\r\n\r\n"
        h.send_response(200)
        h.send_header("Content-Type", "text/event-stream" if self.sse else "application/json")
        if method == "initialize":
            h.send_header("Mcp-Session-Id", SESSION)
        h.send_header("Content-Length", str(len(body)))
        h.end_headers()
        h.wfile.write(body)


@contextmanager
def serve(**kw):
    fake = Fake(**kw)

    class H(BaseHTTPRequestHandler):
        def do_POST(self):                                               # noqa: N802
            fake.answer(self)

        def log_message(self, *a):
            pass
    srv = ThreadingHTTPServer(("127.0.0.1", 0), H)
    t = threading.Thread(target=srv.serve_forever, daemon=True)
    t.start()
    fake.url = f"http://127.0.0.1:{srv.server_address[1]}/mcp"
    try:
        yield fake
    finally:
        srv.shutdown()
        srv.server_close()
