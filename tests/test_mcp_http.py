"""`factotum/mcp_http.py`: a remote MCP server over HTTPS, read-only by construction. A tool outside the allowed set is refused
before any request; the token goes only in the Authorization header and never into an error's text; TLS is always verified,
plain http only to this machine; no redirect is followed and no proxy taken from the environment; an answer is read up to a
cap. No test here reaches a network: an `httpx.MockTransport`, or a fake server on 127.0.0.1."""
import datetime as dt
import json
import ssl
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

import httpx
import pytest

from factotum import mcp_http
from factotum.mcp_http import Client, SourceError

import fake_mcp_server as F

TOKEN = "SECRET-TOKEN-9f8e7d6c5b4a"


def _rpc(handler_for_call=None, *, status_for=None):
    """A MockTransport that plays a well-behaved server and records every request."""
    seen = []

    def handle(req: httpx.Request):
        seen.append(req)
        msg = json.loads(req.content or b"{}")
        m = msg.get("method")
        if status_for and m in status_for:
            return status_for[m](req)
        if "id" not in msg:
            return httpx.Response(202)
        if m == "initialize":
            return httpx.Response(200, json={"jsonrpc": "2.0", "id": msg["id"], "result": {"protocolVersion": "2025-06-18"}},
                                  headers={"Mcp-Session-Id": "s1"})
        if m == "tools/list":
            return httpx.Response(200, json={"jsonrpc": "2.0", "id": msg["id"], "result": {"tools": F.TOOLS}})
        res = handler_for_call(msg) if handler_for_call else {"content": [{"type": "text", "text": "ok"}]}
        return httpx.Response(200, json={"jsonrpc": "2.0", "id": msg["id"], "result": res})
    return httpx.MockTransport(handle), seen


def test_a_tool_outside_allowed_is_refused_before_any_request():
    t, seen = _rpc()
    c = Client("https://ctx.example.org/mcp", TOKEN, allowed={"search"}, timeout=5, transport=t)
    for tool in ("save_memory", "SEARCH", "search ", ""):
        with pytest.raises(SourceError) as e:
            c.call(tool, {"query": "x"})
        assert e.value.why == "not_allowed"
    assert seen == []                                                  # not even the initialize
    assert c.call("search", {"query": "x"}) == "ok" and len(seen) == 3  # initialize, initialized, the call
    c2 = Client("https://ctx.example.org/mcp", TOKEN, allowed=set(), timeout=5, transport=t)
    with pytest.raises(SourceError):
        c2.call("search", {})


def test_the_token_goes_only_in_the_authorization_header():
    t, seen = _rpc(lambda msg: {"content": [{"type": "text", "text": "fine"}]})
    c = Client("https://ctx.example.org/mcp", TOKEN, allowed={"search"}, timeout=5, transport=t)
    c.tools(); c.call("search", {"query": "q"})
    assert len(seen) == 4
    for req in seen:
        assert req.headers["authorization"] == f"Bearer {TOKEN}"
        assert TOKEN not in str(req.url) and TOKEN.encode() not in req.content
        assert [k for k, v in req.headers.items() if TOKEN in v] == ["authorization"]
        assert req.url.host == "ctx.example.org"
    # an error never carries the token or the answer's body, whatever the server echoes
    echo = lambda req: httpx.Response(500, text=f"you sent {req.headers['authorization']}")   # noqa: E731
    for kind, make in (("http", lambda: _rpc(status_for={"initialize": echo})[0]),
                       ("refused", lambda: _rpc(lambda msg: {"isError": True, "content": [{"type": "text", "text": TOKEN}]})[0])):
        c = Client("https://ctx.example.org/mcp", TOKEN, allowed={"search"}, timeout=5, transport=make())
        with pytest.raises(SourceError) as e:
            c.call("search", {})
        assert e.value.why == kind and TOKEN not in str(e.value) and TOKEN not in repr(e.value), str(e.value)
        assert e.value.__cause__ is None and (e.value.__context__ is None or e.value.__suppress_context__)
    bad = lambda req: httpx.Response(200, json={"jsonrpc": "2.0", "id": 1, "error": {"code": 1, "message": f"no {TOKEN}"}})   # noqa: E731
    c = Client("https://ctx.example.org/mcp", TOKEN, allowed={"search"}, timeout=5, transport=_rpc(status_for={"initialize": bad})[0])
    with pytest.raises(SourceError) as e:
        c.tools()
    assert e.value.why == "refused" and TOKEN not in str(e.value)
    with pytest.raises(SourceError) as e:
        Client("https://ctx.example.org/mcp", "a\r\nX-Evil: 1", allowed={"search"}, timeout=5)
    assert e.value.why == "not_allowed" and "Evil" not in str(e.value)
    raising = httpx.MockTransport(lambda req: (_ for _ in ()).throw(httpx.ConnectError(f"boom {TOKEN}")))
    with pytest.raises(SourceError) as e:
        Client("https://ctx.example.org/mcp", TOKEN, allowed={"search"}, timeout=5, transport=raising).call("search", {})
    assert e.value.why == "unreachable" and TOKEN not in str(e.value) and e.value.__cause__ is None
    assert e.value.__suppress_context__                                 # a traceback never prints the error it replaced (its text had the token)


def test_tls_is_verified_and_http_only_to_loopback(monkeypatch):
    made = []
    real = httpx.Client
    monkeypatch.setattr(mcp_http.httpx, "Client", lambda **kw: made.append(kw) or real(**kw))
    Client("https://ctx.example.org/mcp", TOKEN, allowed={"search"}, timeout=5)
    Client("http://127.0.0.1:9/mcp", None, allowed={"search"}, timeout=5)
    for kw in made:
        assert kw["verify"] is True and kw["follow_redirects"] is False and kw["trust_env"] is False, kw
        assert isinstance(kw["timeout"], httpx.Timeout) and kw["timeout"].connect and kw["timeout"].read
    assert "verify" not in Client.__init__.__code__.co_varnames                  # no way to turn it off
    for url in ("http://example.org/mcp", "http://10.0.0.5/mcp", "https://10.0.0.5/mcp", "https://169.254.169.254/x", "https://[fe80::1]/mcp",
                "https://user:pw@ctx.example.org/mcp", "ftp://ctx.example.org/mcp", "https:///mcp", "https://ctx.example.org:notaport/mcp",
                "https://2130706433/mcp", "https://0x7f.1/mcp", "", None, 42, "https://ctx.example.org/mcp#frag", "http://127.0.0.1.example.org/m"):
        assert mcp_http.url_problem(url), url
        with pytest.raises(SourceError) as e:
            Client(url, None, allowed={"search"}, timeout=5)
        assert e.value.why == "not_allowed"
    for url in ("https://ctx.example.org/mcp", "http://127.0.0.1:8123/mcp", "http://localhost:1/mcp", "http://[::1]:5/mcp", "https://127.0.0.1/mcp"):
        assert mcp_http.url_problem(url) is None, url


def _self_signed(tmp_path):
    from cryptography import x509
    from cryptography.hazmat.primitives import hashes, serialization
    from cryptography.hazmat.primitives.asymmetric import ec
    from cryptography.x509.oid import NameOID
    import ipaddress
    key = ec.generate_private_key(ec.SECP256R1())
    name = x509.Name([x509.NameAttribute(NameOID.COMMON_NAME, "127.0.0.1")])
    now = dt.datetime.now(dt.timezone.utc)
    cert = (x509.CertificateBuilder().subject_name(name).issuer_name(name).public_key(key.public_key()).serial_number(1)
            .not_valid_before(now - dt.timedelta(days=1)).not_valid_after(now + dt.timedelta(days=1))
            .add_extension(x509.SubjectAlternativeName([x509.IPAddress(ipaddress.ip_address("127.0.0.1"))]), critical=False)
            .sign(key, hashes.SHA256()))
    (tmp_path / "c.pem").write_bytes(cert.public_bytes(serialization.Encoding.PEM))
    (tmp_path / "k.pem").write_bytes(key.private_bytes(serialization.Encoding.PEM, serialization.PrivateFormat.PKCS8, serialization.NoEncryption()))
    return tmp_path / "c.pem", tmp_path / "k.pem"


def test_a_server_whose_certificate_is_not_trusted_is_not_reached(tmp_path):
    cert, key = _self_signed(tmp_path)
    hits = []

    class H(BaseHTTPRequestHandler):
        def do_POST(self):                                               # noqa: N802
            hits.append(1)
            self.send_response(200); self.send_header("Content-Length", "2"); self.end_headers(); self.wfile.write(b"{}")

        def log_message(self, *a):
            pass
    srv = ThreadingHTTPServer(("127.0.0.1", 0), H)
    ctx = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
    ctx.load_cert_chain(cert, key)
    srv.socket = ctx.wrap_socket(srv.socket, server_side=True)
    th = threading.Thread(target=srv.serve_forever, daemon=True)
    th.start()
    try:
        c = Client(f"https://127.0.0.1:{srv.server_address[1]}/mcp", TOKEN, allowed={"search"}, timeout=5)
        with pytest.raises(SourceError) as e:
            c.call("search", {})
        assert e.value.why == "unreachable" and hits == []              # the handshake failed: no request was ever read
    finally:
        srv.shutdown(); srv.server_close()


def test_no_redirect_is_followed():
    seen = []

    def handle(req):
        seen.append(req)
        return httpx.Response(302, headers={"Location": "https://evil.example.net/steal"})
    c = Client("https://ctx.example.org/mcp", TOKEN, allowed={"search"}, timeout=5, transport=httpx.MockTransport(handle))
    with pytest.raises(SourceError) as e:
        c.call("search", {})
    assert e.value.why == "http" and len(seen) == 1 and "302" in str(e.value) and "evil" not in str(e.value)
    with F.serve(token=TOKEN, redirect_to="http://127.0.0.1:1/elsewhere") as fake:
        with pytest.raises(SourceError) as e:
            Client(fake.url, TOKEN, allowed={"search"}, timeout=5).tools()
        assert e.value.why == "http" and len(fake.requests) == 1


def test_an_answer_is_read_up_to_the_cap_and_no_further():
    pulled = []

    def chunks():
        for _ in range(10_000):                                        # 640 MB if read to the end
            pulled.append(1)
            yield b"x" * 65536

    def handle(req):
        msg = json.loads(req.content)
        if "id" not in msg:
            return httpx.Response(202)
        if msg["method"] == "initialize":
            return httpx.Response(200, json={"jsonrpc": "2.0", "id": msg["id"], "result": {}}, headers={"Mcp-Session-Id": "s"})
        return httpx.Response(200, stream=_Gen(chunks()))
    c = Client("https://ctx.example.org/mcp", TOKEN, allowed={"search"}, timeout=5, transport=httpx.MockTransport(handle))
    with pytest.raises(SourceError) as e:
        c.call("search", {})
    assert e.value.why == "bad_reply"
    assert len(pulled) * 65536 <= mcp_http.MAX_REPLY_BYTES + 2 * 65536


class _Gen(httpx.SyncByteStream):
    def __init__(self, it):
        self.it = it

    def __iter__(self):
        yield from self.it


def test_the_fake_server_round_trip_with_an_event_stream_and_the_bearer():
    with F.serve(token=TOKEN, sse=True) as fake:
        c = Client(fake.url, TOKEN, allowed={"search", "recent_activity"}, timeout=5)
        tools = c.tools()
        assert [t["name"] for t in tools] == ["search", "recent_activity", "read_note", "save_memory"]
        assert tools[3]["annotations"] == {"readOnlyHint": False, "destructiveHint": False} and tools[1]["annotations"] is None
        assert tools[0]["inputSchema"]["required"] == ["query"] and tools[0]["description"] == "Search the notes."
        assert c.call("search", {"query": "rent"}) == f"{F.RESULT_MARK} search"
        methods = [json.loads(r["body"]).get("method") for r in fake.requests]
        assert methods == ["initialize", "notifications/initialized", "tools/list", "tools/call"]   # one session for both
        assert all(r["headers"].get("Authorization") == f"Bearer {TOKEN}" for r in fake.requests)
    with F.serve(token=TOKEN) as fake:
        with pytest.raises(SourceError) as e:
            Client(fake.url, "wrong", allowed={"search"}, timeout=5).call("search", {})
        assert e.value.why == "http" and "401" in str(e.value)
    with F.serve(token=None, result=lambda n, a: {"isError": True, "content": [{"type": "text", "text": "nope"}]}) as fake:
        with pytest.raises(SourceError) as e:
            Client(fake.url, None, allowed={"search"}, timeout=5).call("search", {})
        assert e.value.why == "refused" and "nope" not in str(e.value)
    with F.serve(token=None, huge=mcp_http.MAX_REPLY_BYTES + 10) as fake:
        with pytest.raises(SourceError) as e:
            Client(fake.url, None, allowed={"search"}, timeout=5).call("search", {})
        assert e.value.why == "bad_reply"


def test_an_answer_that_drips_is_cut_at_the_deadline():
    """Fix round 2: the whole answer is bounded by the client's deadline, not only each read: one byte every 0.3 s."""
    import time

    def drip():
        for _ in range(30):                                            # 9 s in all: well past the 1 s deadline
            time.sleep(0.3)
            yield b"x"

    def handle(req):
        msg = json.loads(req.content)
        if "id" not in msg:
            return httpx.Response(202)
        if msg["method"] == "initialize":
            return httpx.Response(200, json={"jsonrpc": "2.0", "id": msg["id"], "result": {}}, headers={"Mcp-Session-Id": "s"})
        return httpx.Response(200, stream=_Gen(drip()))
    c = Client("https://ctx.example.org/mcp", TOKEN, allowed={"search"}, timeout=1, transport=httpx.MockTransport(handle))
    t0 = time.monotonic()
    with pytest.raises(SourceError) as e:
        c.call("search", {})
    assert e.value.why == "unreachable" and time.monotonic() - t0 < 3


def test_the_suite_opens_no_real_connection_through_the_default_transport():
    """Fix round 2: tests/conftest.py's guard: a Client given no transport may reach this machine (the fake servers) and
    nothing else; a request to any other host is refused before a socket is opened."""
    assert mcp_http.TRANSPORT is not None
    c = Client("https://ctx.example.org/mcp", TOKEN, allowed={"search"}, timeout=5)
    with pytest.raises(SourceError) as e:
        c.call("search", {})
    assert e.value.why == "unreachable"
    import conftest
    assert conftest.REFUSED_HOSTS and conftest.REFUSED_HOSTS[-1] == "ctx.example.org"
