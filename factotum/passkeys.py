"""The owner's passkeys: the credentials the page may ask for and the public points it shows for a machine's file (hand-off
approval, design §6.2). Named for no one feature: a lock on the app itself will use the same keys.

This table is NOT what a machine trusts. A machine verifies an approval against the keys in its own file
(`approve.keys` of ~/.config/factotum-handoff/config.json); nothing here can produce an approval, and removing a key here
changes nothing a machine checks. It exists so the page can name the credentials to ask for and show the block to paste.

    point_of_spki(spki) -> bytes | None      the 65-byte P-256 point of a SubjectPublicKeyInfo, or None
    add(w, *, credential_id, spki, label)     one row; ValueError for a bad id, key or label, or an id already stored
    rows(conn) -> [dict]                      {id, credential_id, public, label, added_at}, oldest first
    remove(w, pid) -> bool                    whether a row went

`add` and `remove` take the write lock (`db.begin_write`) and never commit: the caller does."""
from __future__ import annotations

import base64
import re

from . import db as DB

# The DER prefix every P-256 SubjectPublicKeyInfo with an uncompressed point starts with: SEQUENCE (89), SEQUENCE (19),
# the OID id-ecPublicKey, the OID prime256v1, BIT STRING (66) with no unused bits. Then 0x04, X and Y (65 bytes).
SPKI_PREFIX = bytes.fromhex("3059301306072a8648ce3d020106082a8648ce3d030107034200")
POINT_LEN = 65
# The curve P-256 (FIPS 186-4, D.1.2.3): y^2 = x^3 - 3x + b over GF(p). Its cofactor is 1, so a point on it is in the group.
P = 0xffffffff00000001000000000000000000000000ffffffffffffffffffffffff
B = 0x5ac635d8aa3a93e7b3ebbd55769886bc651d06b0cc53b0f63bce3c3e27d2604b
B64U_RE = re.compile(r"[A-Za-z0-9_-]{16,1400}")      # a credential id as the browser gives it: base64url, no padding (the wrapper's bound)
LABEL_MAX = 40


def b64u(b: bytes) -> str:
    return base64.urlsafe_b64encode(b).rstrip(b"=").decode("ascii")


def point_of_spki(spki) -> bytes | None:
    """The 65-byte uncompressed point of a P-256 SubjectPublicKeyInfo when the SPKI is exactly the fixed prefix and a point
    on the curve (x and y below p, the equation holds); None for anything else (another curve, Ed25519, a compressed or
    truncated key, a point off the curve)."""
    if not isinstance(spki, (bytes, bytearray)) or len(spki) != len(SPKI_PREFIX) + POINT_LEN:
        return None
    spki = bytes(spki)
    if not spki.startswith(SPKI_PREFIX):
        return None
    pt = spki[len(SPKI_PREFIX):]
    if pt[0] != 4:
        return None
    x, y = int.from_bytes(pt[1:33], "big"), int.from_bytes(pt[33:], "big")
    if not (0 <= x < P and 0 <= y < P):
        return None
    if (y * y - (x * x * x - 3 * x + B)) % P != 0:
        return None
    return pt


def _label(v) -> str:
    if not isinstance(v, str):
        raise ValueError("label")
    s = " ".join(v.split())
    if not s or len(s) > LABEL_MAX or any(ord(c) < 32 or 127 <= ord(c) < 160 or c in "  " for c in s):
        raise ValueError("label")
    return s


def add(w, *, credential_id: str, spki: bytes, label: str) -> dict:
    """Store one passkey: its credential id (base64url as the browser gives it), its public point (from `spki`, stored as
    base64url of the 65 bytes, the form a machine's file takes) and a label of at most LABEL_MAX characters. ValueError
    ("credential_id", "key", "label", "taken") and nothing written otherwise. Inside the caller's write; no commit."""
    if not isinstance(credential_id, str) or not B64U_RE.fullmatch(credential_id):
        raise ValueError("credential_id")
    pt = point_of_spki(spki)
    if pt is None:
        raise ValueError("key")
    lab = _label(label)
    DB.begin_write(w)
    if w.execute("SELECT 1 FROM passkeys WHERE credential_id = ?", (credential_id,)).fetchone():
        raise ValueError("taken")
    at = DB.now_iso()
    pid = w.execute("INSERT INTO passkeys (credential_id, public, label, added_at) VALUES (?, ?, ?, ?)",
                    (credential_id, b64u(pt), lab, at)).lastrowid
    return {"id": pid, "credential_id": credential_id, "public": b64u(pt), "label": lab, "added_at": at}


def rows(conn) -> list[dict]:
    return [{"id": r[0], "credential_id": r[1], "public": r[2], "label": r[3], "added_at": r[4]}
            for r in conn.execute("SELECT id, credential_id, public, label, added_at FROM passkeys ORDER BY id")]


def remove(w, pid: int) -> bool:
    """Delete one row by its id; whether one went. Inside the caller's write; no commit."""
    if type(pid) is not int:
        return False
    DB.begin_write(w)
    return w.execute("DELETE FROM passkeys WHERE id = ?", (pid,)).rowcount == 1
