"""tools/factotum-handoff, version 2: the passkey check it makes before a run starts (design
docs/superpowers/specs/2026-11-25-handoff-approval-design.md, section 5). The wrapper is loaded here as a module only for its
pure functions: `p256_verify` (ECDSA P-256 over a SHA-256 digest, written in the standard library), `der_sig` (a strict DER
reader), `challenge_of` and `assertion_ok` (the WebAuthn assertion, steps 2 to 5). The verifier is held to the published
RFC 6979 vectors and to an independent signer (`cryptography`), so it is not only checked against its own arithmetic. No
real WebAuthn call is made: `sign_assertion` builds what a browser's `navigator.credentials.get` would return, signed with a
test key."""
import base64
import hashlib
import importlib.machinery
import importlib.util
import json
import os
import random
from pathlib import Path

from cryptography.hazmat.primitives import hashes
from cryptography.hazmat.primitives.asymmetric import ec
from cryptography.hazmat.primitives.asymmetric.utils import decode_dss_signature, encode_dss_signature
from cryptography.hazmat.primitives.serialization import Encoding, PublicFormat

ROOT = Path(__file__).resolve().parent.parent
WRAPPER = ROOT / "tools" / "factotum-handoff"


def load_wrapper():
    loader = importlib.machinery.SourceFileLoader("factotum_handoff_wrapper", str(WRAPPER))
    spec = importlib.util.spec_from_loader(loader.name, loader)
    mod = importlib.util.module_from_spec(spec)
    loader.exec_module(mod)
    return mod


W = load_wrapper()
N = W.P256_N

RFC6979_X = "60FED4BA255A9D31C961EB74C6356D68C049B8923B61FA6CE669622E60F29FB6"
RFC6979_Y = "7903FE1008B8BC99A41AE9E95628BC64F2F1B20C2D7E9F5177A3C294D4462299"
VECTORS = [(b"sample", "EFD48B2AACB6A8FD1140DD9CD45E81D69D2C877B56AAF991C34D0EA84EAF3716",
            "F7CB1C942D657C41D436C7A1B6E29F65F3E900DBB9AFF4064DC4AB2F843ACDA8"),
           (b"test", "F1ABB023518351CD71D881567B1EA663ED3EFCF6C5132B354F28D3B0B7D38367",
            "019F4113742A2B14BD25926B49C649155F267E60D3814B4C0CC84250E46F0083")]


def b64u(b: bytes) -> str:
    return base64.urlsafe_b64encode(b).rstrip(b"=").decode()


def public_of(key) -> bytes:
    return key.public_key().public_bytes(Encoding.X962, PublicFormat.UncompressedPoint)


def new_key():
    return ec.generate_private_key(ec.SECP256R1())


def approve_cfg(key, key_id: bytes, *, rp_id="factotum.invalid", origin="https://factotum.invalid", label="Test phone") -> dict:
    return {"rp_id": rp_id, "origins": [origin], "keys": [{"id": b64u(key_id), "public": b64u(public_of(key)), "label": label}],
            "wait_s": 600}


def sign_assertion(key, challenge: bytes, *, origin, rp_id, flags=0x05, typ="webauthn.get", key_id: bytes = b"test-key",
                   client: dict | None = None, client_raw: bytes | None = None, auth_data: bytes | None = None) -> dict:
    """What a browser's navigator.credentials.get returns, each part base64url with no padding: client data naming the
    challenge and the origin, authenticator data for `rp_id` with `flags` and a zero sign count, and an ES256 signature
    over the authenticator data followed by the SHA-256 of the client data."""
    cd = {"type": typ, "challenge": b64u(challenge), "origin": origin, "crossOrigin": False}
    cd.update(client or {})
    cdj = client_raw if client_raw is not None else json.dumps(cd).encode()
    ad = auth_data if auth_data is not None else hashlib.sha256(rp_id.encode()).digest() + bytes([flags]) + b"\0\0\0\0"
    sig = key.sign(ad + hashlib.sha256(cdj).digest(), ec.ECDSA(hashes.SHA256()))
    return {"id": b64u(key_id), "authenticator_data": b64u(ad), "client_data_json": b64u(cdj), "signature": b64u(sig)}


def test_the_published_vectors_verify():          # RFC 6979 A.2.5, checked against `cryptography` on 2026-11-25
    pub = b"\x04" + bytes.fromhex(RFC6979_X) + bytes.fromhex(RFC6979_Y)
    for msg, r, s in VECTORS:
        assert W.p256_verify(pub, hashlib.sha256(msg).digest(), int(r, 16), int(s, 16)) is True
        assert W.p256_verify(pub, hashlib.sha256(msg + b"x").digest(), int(r, 16), int(s, 16)) is False


def test_it_agrees_with_an_independent_signer():
    rnd = random.Random(20261125)
    for i in range(200):
        key = new_key()
        pub = public_of(key)
        msg = rnd.randbytes(rnd.randrange(0, 200))
        der = key.sign(msg, ec.ECDSA(hashes.SHA256()))
        r, s = decode_dss_signature(der)
        assert W.der_sig(der) == (r, s)
        digest = hashlib.sha256(msg).digest()
        assert W.p256_verify(pub, digest, r, s) is True, i
        bit = rnd.randrange(256)
        flipped = (int.from_bytes(digest, "big") ^ (1 << bit)).to_bytes(32, "big")
        assert W.p256_verify(pub, flipped, r, s) is False, i
        assert W.p256_verify(pub, digest, r ^ (1 << rnd.randrange(256)), s) is False, i
        assert W.p256_verify(pub, digest, r, s ^ (1 << rnd.randrange(256))) is False, i
        k = bytearray(pub)
        k[1 + rnd.randrange(64)] ^= 1 << rnd.randrange(8)
        assert W.p256_verify(bytes(k), digest, r, s) is False, i
        assert W.p256_verify(public_of(new_key()), digest, r, s) is False, i


def test_what_is_not_a_signature_is_refused():
    pub = b"\x04" + bytes.fromhex(RFC6979_X) + bytes.fromhex(RFC6979_Y)
    msg, r, s = VECTORS[0]
    r, s = int(r, 16), int(s, 16)
    d = hashlib.sha256(msg).digest()
    for rr, ss in ((0, s), (r, 0), (N, s), (r, N), (N + 1, s), (r, N + r), (-r, s), (r, -s), (r + N, s)):
        assert W.p256_verify(pub, d, rr, ss) is False, (rr, ss)
    off = bytearray(pub)
    off[-1] ^= 1                                       # x kept, y moved: not on the curve
    for key in (bytes(off), b"\x00", b"\x04" + b"\0" * 64, pub[:64], pub + b"\0", b"\x02" + pub[1:], b"\x03" + pub[1:33],
                b"\x05" + pub[1:], b"", b"\x04" + (W.P256_P).to_bytes(32, "big") + pub[33:]):
        assert W.p256_verify(key, d, r, s) is False, key
    assert W.p256_verify(pub, d, True, s) is False and W.p256_verify("not bytes", d, r, s) is False
    good = encode_dss_signature(r, s)
    assert W.der_sig(good) == (r, s)
    bad = [good + b"\0",                                              # trailing bytes
           b"\x30\x06\x02\x01\x81\x02\x01\x01",                       # a negative r
           b"\x30\x06\x02\x01\x01\x02\x01\xff",                       # a negative s
           b"\x30\x07\x02\x02\x00\x01\x02\x01\x01",                   # r with a needless leading zero
           b"\x30\x81\x06\x02\x01\x01\x02\x01\x01",                   # a long-form length where a short one fits
           b"\x30\x05\x02\x00\x02\x01\x01",                           # an empty integer
           b"\x30\x06\x02\x01\x01\x02\x01",                           # cut short
           b"\x31\x06\x02\x01\x01\x02\x01\x01",                       # not a SEQUENCE
           b"\x30\x06\x03\x01\x01\x02\x01\x01",                       # not an INTEGER
           b"\x30\x07\x02\x01\x01\x02\x01\x01",                       # the sequence's length is wrong
           b"\x30\x46\x02\x21\x00" + b"\x80" * 32 + b"\x02\x21\x00" + b"\x80" * 32 + b"\x00",   # 73 bytes
           b"", b"\x30", b"\x30\x00"]
    for b in bad:
        assert W.der_sig(b) is None, b.hex()
    assert W.der_sig(b"\x30\x06\x02\x01\x01\x02\x01\x01") == (1, 1)


def test_challenge_of_is_the_canonical_json_of_everything_signed():
    signed = {"hid": "7", "path": "/x/app", "remote_url": "/x/origin.git", "default_branch": "main", "where": "worktree",
              "may": "act", "budget": 0.5, "hours": 1.0, "uuid": "00000000-0000-4000-8000-000000000001", "allow": ["Read"],
              "model": None, "prompt_sha256": "ab" * 32}
    nonce = bytes(range(32))
    want = hashlib.sha256(b"factotum-handoff-approve-2\n" + json.dumps(dict(signed, nonce=b64u(nonce)), sort_keys=True,
                                                                         separators=(",", ":"), ensure_ascii=True).encode()).digest()
    assert W.challenge_of(nonce, signed) == want
    assert W.challenge_of(nonce, dict(signed, remote_was="/old")) == want      # what is not signed is left out
    for k in signed:
        assert W.challenge_of(nonce, dict(signed, **{k: "other"})) != want, k
    assert W.challenge_of(bytes(32), signed) != want


def test_assertion_ok_checks_every_part():
    key, other = new_key(), new_key()
    cfg = approve_cfg(key, b"test-key")
    ch = os.urandom(32)
    kw = {"origin": "https://factotum.invalid", "rp_id": "factotum.invalid"}
    good = sign_assertion(key, ch, **kw)
    assert W.assertion_ok(cfg, ch, good) == "Test phone"
    two = dict(cfg, keys=cfg["keys"] + [{"id": b64u(b"second"), "public": b64u(public_of(other)), "label": "Laptop"}])
    assert W.assertion_ok(two, ch, sign_assertion(other, ch, key_id=b"second", **kw)) == "Laptop"
    assert W.assertion_ok(two, ch, good) == "Test phone"
    cases = {
        "another challenge": (cfg, os.urandom(32), good),
        "an origin not in the file": (cfg, ch, sign_assertion(key, ch, origin="https://evil.invalid", rp_id="factotum.invalid")),
        "the origin with a slash": (cfg, ch, sign_assertion(key, ch, origin="https://factotum.invalid/", rp_id="factotum.invalid")),
        "crossOrigin true": (cfg, ch, sign_assertion(key, ch, client={"crossOrigin": True}, **kw)),
        "crossOrigin not a bool": (cfg, ch, sign_assertion(key, ch, client={"crossOrigin": "true"}, **kw)),
        "webauthn.create": (cfg, ch, sign_assertion(key, ch, typ="webauthn.create", **kw)),
        "a wrong rp id hash": (cfg, ch, sign_assertion(key, ch, origin="https://factotum.invalid", rp_id="evil.invalid")),
        "user verified clear": (cfg, ch, sign_assertion(key, ch, flags=0x01, **kw)),
        "user present clear": (cfg, ch, sign_assertion(key, ch, flags=0x04, **kw)),
        "36 bytes of authenticator data": (cfg, ch, sign_assertion(
            key, ch, auth_data=hashlib.sha256(b"factotum.invalid").digest() + b"\x05\0\0\0", **kw)),
        "an unknown credential id": (cfg, ch, sign_assertion(key, ch, key_id=b"nobody", **kw)),
        "the right id, another key's signature": (cfg, ch, sign_assertion(other, ch, **kw)),
        "client data not JSON": (cfg, ch, sign_assertion(key, ch, client_raw=b"{not json", **kw)),
        "client data a list": (cfg, ch, sign_assertion(key, ch, client_raw=b"[1]", **kw)),
        "client data over 4096 bytes": (cfg, ch, sign_assertion(key, ch, client={"pad": "x" * 4100}, **kw)),
        "the challenge as standard base64": (cfg, ch, sign_assertion(
            key, ch, client={"challenge": base64.b64encode(ch).decode()}, **kw)),
    }
    for name, (c, chal, a) in cases.items():
        assert W.assertion_ok(c, chal, a) is None, name
    sig = dict(good, signature=b64u(b"\x30\x06\x02\x01\x01\x02\x01\x01"))
    assert W.assertion_ok(cfg, ch, sig) is None
    for k in good:
        assert W.assertion_ok(cfg, ch, dict(good, **{k: "!!"})) is None, k
        assert W.assertion_ok(cfg, ch, dict(good, **{k: 5})) is None, k
        assert W.assertion_ok(cfg, ch, {x: v for x, v in good.items() if x != k}) is None, k
    assert W.assertion_ok(cfg, ch, "not a dict") is None
