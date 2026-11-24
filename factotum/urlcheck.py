"""Whether a web address is a public page a reader run may fetch (stage 4 of the assistant, design §5.11, §6.1 B5).

    public_url(u, *, resolve=None) -> bool      True only for an http(s) address whose host is a plain public DNS name and
                                                every one of whose addresses is a global one; False for anything else and on
                                                any error (fail closed)
    hook_main(argv, stdin, resolve=None) -> int the reader run's PreToolUse hook on WebFetch: 0 lets the fetch go, 2 refuses
                                                it; one line "<allow|refuse> <host>" appended to argv[1] per judgement

This file is run by its path under `python -I` (Planner's call 3): it imports the standard library only, loads no config and
no .env, and neither the package nor PYTHONPATH is on `sys.path` there. A hook that fails any other way than exit 2 lets the
fetch through, so every error of its own, and a resolver that does not answer in time, is a 2.

The address is read by Python's `urlsplit`; WebFetch reads it with a WHATWG parser, which percent-decodes and IDNA-maps a host,
drops tabs and newlines anywhere, treats a backslash as a slash and reads a number in any base as an IPv4 address. So every
form on which the two could disagree is refused before any name is looked up: anything outside printable ASCII, a backslash, a
percent sign, user info, brackets, a port other than the scheme's own, a host that is not dotted lower-case labels whose last
label starts with a letter (never `2130706433`, `0x7f.1`, `127.1`), and an IDNA (`xn--`) label. Not closed: a name that
resolves to a public address here and to a private one at WebFetch's own lookup (DNS rebinding; carried to stage 5).
"""
from __future__ import annotations

import ipaddress
import json
import re
import socket
import sys
import threading
from urllib.parse import urlsplit

RESOLVE = socket.getaddrinfo          # read at call time; tests/conftest.py replaces it with one that raises
RESOLVE_TIMEOUT_S = 5.0               # a resolver that has not answered by then is a refusal
URL_MAX = 2048
STDIN_MAX = 1_000_000
SCHEMES = {"http": ("", "80"), "https": ("", "443")}      # the port may be absent or the scheme's own
LOCAL_SUFFIXES = (".local", ".lan", ".internal", ".home.arpa", ".localhost")
_LABEL = r"[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?"
HOST_RE = re.compile(r"(?:" + _LABEL + r"\.){1,30}[a-z](?:[a-z0-9-]{0,61}[a-z0-9])?")
_SAFE = re.compile(r"[\x21-\x7e]{1,%d}" % URL_MAX)       # printable ASCII, no space
_NAT64 = (ipaddress.ip_network("64:ff9b::/96"), ipaddress.ip_network("64:ff9b:1::/48"))
_CGNAT = ipaddress.ip_network("100.64.0.0/10")
_LOG_HOST = re.compile(r"[a-z0-9.:\[\]-]{1,255}")
REFUSED = "Factotum refused this address: it is not a public web page."


def _host_of(u: str) -> str | None:
    """The lower-case host of a syntactically acceptable http(s) address, without one trailing dot; None for anything else."""
    if not isinstance(u, str) or not _SAFE.fullmatch(u) or "\\" in u:
        return None
    p = urlsplit(u)
    if p.scheme not in SCHEMES or not u[: len(p.scheme) + 3].lower() == p.scheme + "://":
        return None
    net = p.netloc
    if not net or any(c in net for c in "@%[]"):
        return None
    host, _, port = net.partition(":")
    if ":" in port or port not in SCHEMES[p.scheme]:
        return None
    host = host.lower()
    if host.endswith("."):
        host = host[:-1]
    if len(host) > 253 or not HOST_RE.fullmatch(host):
        return None
    if any(lab[2:4] == "--" for lab in host.split(".")):      # xn-- and every other reserved ACE form
        return None
    if host == "localhost" or ("." + host).endswith(LOCAL_SUFFIXES) or host in {s[1:] for s in LOCAL_SUFFIXES}:
        return None
    return host


def _global(ip) -> bool:
    """A global unicast address; an IPv6 form that carries an IPv4 one is judged by that one, and 6to4 and Teredo never pass."""
    if ip.version == 6:
        if ip.ipv4_mapped is not None:
            ip = ip.ipv4_mapped
        elif ip.sixtofour is not None or ip.teredo is not None or any(ip in n for n in _NAT64):
            return False
    if ip.version == 4 and ip in _CGNAT:
        return False
    return bool(ip.is_global and not (ip.is_private or ip.is_loopback or ip.is_link_local or ip.is_multicast
                                      or ip.is_reserved or ip.is_unspecified))


def _resolve_bounded(resolve, host: str):
    """The resolver's answer within RESOLVE_TIMEOUT_S, else None (it runs on a daemon thread left behind)."""
    box: list = []

    def go():
        try:
            box.append(("ok", resolve(host, None)))
        except BaseException as e:  # noqa: BLE001 - any failure of the resolver is a refusal
            box.append(("err", e))
    t = threading.Thread(target=go, daemon=True, name="urlcheck-resolve")
    t.start()
    t.join(RESOLVE_TIMEOUT_S)
    if not box or box[0][0] != "ok":
        return None
    return box[0][1]


def _addresses_public(infos) -> bool:
    if not isinstance(infos, (list, tuple)) or not infos:
        return False
    for info in infos:
        sa = info[4] if isinstance(info, (list, tuple)) and len(info) > 4 else None
        if not isinstance(sa, (list, tuple)) or not sa or not isinstance(sa[0], str):
            return False
        try:
            ip = ipaddress.ip_address(sa[0].split("%", 1)[0])
        except ValueError:
            return False
        if not _global(ip):
            return False
    return True


def public_url(u, *, resolve=None) -> bool:
    """True only when `u` is an http(s) address of a public DNS name whose every address (every record) is global.
    `resolve` is getaddrinfo's shape (host, port) -> [(family, type, proto, canonname, sockaddr), ...]; None reads `RESOLVE`
    now. A name that cannot be resolved, or not in time, is refused."""
    try:
        host = _host_of(u)
        if host is None:
            return False
        infos = _resolve_bounded(RESOLVE if resolve is None else resolve, host)
        return _addresses_public(infos)
    except Exception:  # noqa: BLE001 - fail closed
        return False


def _log_host(u) -> str:
    try:
        h = (urlsplit(u).hostname or "") if isinstance(u, str) else ""
    except Exception:  # noqa: BLE001
        h = ""
    return h if _LOG_HOST.fullmatch(h) else "?"


def hook_main(argv, stdin, resolve=None) -> int:
    """The PreToolUse hook: the JSON on `stdin` (`tool_input.url`), judged by `public_url`; 0 to let it go, 2 to refuse it
    and on bad JSON, no url, a log that cannot be written or any other error. Never prints the address."""
    try:
        log = argv[1]
        raw = stdin.read(STDIN_MAX + 1)
        if len(raw) > STDIN_MAX:
            raise ValueError("too long")
        data = json.loads(raw)
        ti = data.get("tool_input") if isinstance(data, dict) else None
        url = ti.get("url") if isinstance(ti, dict) else None
        if not isinstance(url, str):
            raise ValueError("no url")
        ok = public_url(url, resolve=resolve)
        with open(log, "a", encoding="ascii") as f:
            f.write(f"{'allow' if ok else 'refuse'} {_log_host(url)}\n")
        if ok:
            return 0
    except Exception:  # noqa: BLE001 - fail closed
        pass
    try:
        sys.stderr.write(REFUSED + "\n")
        sys.stderr.flush()
    except Exception:  # noqa: BLE001
        pass
    return 2


if __name__ == "__main__":
    code = 2
    try:
        code = hook_main(sys.argv, sys.stdin)
    except BaseException:  # noqa: BLE001 - nothing but 0 or 2 ever leaves this script
        code = 2
    sys.exit(code if code in (0, 2) else 2)
