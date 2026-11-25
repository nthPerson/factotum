"""factotum/passkeys.py (hand-off approval, Task 2): the owner's passkeys as the page asks for them and shows them. A P-256
public key read from its SubjectPublicKeyInfo only when it is exactly that shape and a point on the curve; a credential
stored once; a row removed. Every key here is made by `cryptography` for the test: no one's."""
import base64

import pytest
from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric import ec, ed25519

from factotum import passkeys as PK

DER, SPKI = serialization.Encoding.DER, serialization.PublicFormat.SubjectPublicKeyInfo


def p256():
    k = ec.generate_private_key(ec.SECP256R1()).public_key()
    return k.public_bytes(DER, SPKI), k.public_bytes(serialization.Encoding.X962, serialization.PublicFormat.UncompressedPoint)


def b64u(b: bytes) -> str:
    return base64.urlsafe_b64encode(b).rstrip(b"=").decode()


CRED = b64u(b"a credential id made for the test")


def test_a_p256_key_round_trips():
    for _ in range(5):
        spki, point = p256()
        assert len(spki) == 91 and PK.point_of_spki(spki) == point and len(point) == 65
        assert PK.point_of_spki(bytearray(spki)) == point


def test_anything_but_a_p256_point_on_the_curve_is_none():
    spki, point = p256()
    ed = ed25519.Ed25519PrivateKey.generate().public_key().public_bytes(DER, SPKI)
    p384 = ec.generate_private_key(ec.SECP384R1()).public_key().public_bytes(DER, SPKI)
    k1 = ec.generate_private_key(ec.SECP256K1()).public_key().public_bytes(DER, SPKI)
    assert PK.point_of_spki(ed) is None and PK.point_of_spki(p384) is None and PK.point_of_spki(k1) is None
    for bad in (spki[:-1], spki + b"\0", spki[:26], b"", None, "text", point, spki.hex().encode()):
        assert PK.point_of_spki(bad) is None, bad
    y = int.from_bytes(point[33:], "big")
    off = PK.SPKI_PREFIX + b"\x04" + point[1:33] + ((y + 1) % PK.P).to_bytes(32, "big")
    assert PK.point_of_spki(off) is None                                         # a point off the curve
    big = PK.SPKI_PREFIX + b"\x04" + PK.P.to_bytes(32, "big") + point[33:]
    assert PK.point_of_spki(big) is None                                         # x not below p
    assert PK.point_of_spki(PK.SPKI_PREFIX + b"\x03" + point[1:]) is None        # not the uncompressed form
    assert PK.point_of_spki(PK.SPKI_PREFIX + b"\x04" + b"\0" * 64) is None       # the point at zero is not on the curve


def test_add_stores_once_and_remove_removes(conn):
    spki, point = p256()
    row = PK.add(conn, credential_id=CRED, spki=spki, label="  Test   phone ")
    conn.commit()
    assert row == {"id": row["id"], "credential_id": CRED, "public": b64u(point), "label": "Test phone", "added_at": row["added_at"]}
    assert PK.rows(conn) == [row]
    with pytest.raises(ValueError) as e:
        PK.add(conn, credential_id=CRED, spki=p256()[0], label="Another")
    assert str(e.value) == "taken"
    conn.rollback()
    for kw, why in (({"credential_id": "has space and !"}, "credential_id"), ({"credential_id": "short"}, "credential_id"),
                    ({"credential_id": 7}, "credential_id"), ({"spki": b"junk"}, "key"), ({"label": ""}, "label"),
                    ({"label": "x" * 41}, "label"), ({"label": "a\x07b"}, "label"), ({"label": None}, "label"),
                    ({"label": "a\u009bb"}, "label")):
        args = dict(credential_id=b64u(b"another credential id"), spki=p256()[0], label="Laptop")
        args.update(kw)
        with pytest.raises(ValueError) as e:
            PK.add(conn, **args)
        assert str(e.value) == why, kw
        conn.rollback()
    assert PK.rows(conn) == [row]
    assert PK.add(conn, credential_id=b64u(b"another credential id"), spki=p256()[0], label="x" * 40)["label"] == "x" * 40
    conn.commit()
    assert len(PK.rows(conn)) == 2
    assert PK.remove(conn, row["id"]) is True
    conn.commit()
    assert [r["credential_id"] for r in PK.rows(conn)] == [b64u(b"another credential id")]
    assert PK.remove(conn, row["id"]) is False and PK.remove(conn, "1") is False and PK.remove(conn, True) is False
    conn.rollback()
