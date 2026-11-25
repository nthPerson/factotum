"""Hand-off approval (2026-11-25), Task 4: the passkeys on the page. Settings → Passkeys adds this device with
navigator.credentials.create asked FIRST in the tap (ES256 only, user verification required, no attestation, this page's
host as the relying party, the stored ids excluded), posts the credential id, the public key read from the browser's answer
and a label, and shows the `approve` block to paste into each machine's file (this host, this origin, every stored key)
with a Copy button. A browser that cannot hand the public key over says so and posts nothing. The page never makes an
approval: the machines trust only their own files.

Run in node on its stdin with `tests/test_handoff_page.py`'s harness (imported, never edited here)."""
import json
import re

from test_handoff_page import BAD, _run

PRE = r"""
settings = { effective: { 'handoff.enabled': true }, handoff: { enabled_problem: null, machines: [] } }; draft.hoPkLabel = '';
const shown = () => handoffSettingsHtml(settings, hoff.checks, HANDOFF_WORD);
const pkBtn = { closest: s => s === '[data-ho-pkadd]' ? { dataset: {} } : null };
const MADE = { rawId: buf([9, 9]), response: { getPublicKey: () => buf([48, 1, 2]) } };
"""


def test_add_calls_create_first_with_es256_and_user_verification():
    r = _run(PRE + r"""
out.loading = shown(); await settle(); out.ready = shown();
draft.hoPkLabel = '  Phone ';
credCreate = o => Promise.resolve(MADE);
const o0 = ops.length, c0 = calls.length;
handoffClick({ target: pkBtn, detail: 1, isTrusted: true });
out.sync = ops.slice(o0); out.fetchedBefore = calls.length - c0;
await settle();
const p = credCalls[0][1].publicKey;
out.opts = { rp: p.rp, alg: p.pubKeyCredParams, sel: p.authenticatorSelection, att: p.attestation, userLen: new Uint8Array(p.user.id).length, userName: p.user.name,
  exclude: p.excludeCredentials.map(c => [c.type, Array.from(new Uint8Array(c.id))]), challengeLen: new Uint8Array(p.challenge).length };
out.posts = calls.filter(c => c.path === '/api/passkeys' && c.body).map(c => c.body); out.after = shown(); out.label = draft.hoPkLabel;
// no name: nothing asked
const n0 = credCalls.length; draft.hoPkLabel = ''; handoffClick({ target: pkBtn, detail: 1, isTrusted: true }); await settle();
out.unnamed = { asked: credCalls.length - n0, html: shown() };
// Face ID cancelled, and a key this device holds already: a line, nothing posted
draft.hoPkLabel = 'Phone'; credCreate = () => Promise.reject(domErr('NotAllowedError')); handoffClick({ target: pkBtn, detail: 1, isTrusted: true }); await settle(); out.cancelled = shown();
credCreate = () => Promise.reject(domErr('InvalidStateError')); handoffClick({ target: pkBtn, detail: 1, isTrusted: true }); await settle(); out.stored = shown();
out.postsAfter = calls.filter(c => c.path === '/api/passkeys' && c.body).length;
""")
    assert "Reading the passkeys…" in r["loading"] and re.search(r'<button[^>]*data-ho-pkadd[^>]*disabled', r["loading"])
    assert not re.search(r'<button[^>]*data-ho-pkadd[^>]*disabled', r["ready"]) and "Laptop" in r["ready"]
    assert r["sync"] == ["credentials.create"] and r["fetchedBefore"] == 0
    o = r["opts"]
    assert o["rp"] == {"id": "factotum.invalid", "name": "Factotum"} and o["alg"] == [{"type": "public-key", "alg": -7}]
    assert o["sel"] == {"userVerification": "required", "residentKey": "preferred"} and o["att"] == "none"
    assert o["userLen"] == 16 and o["userName"] == "Phone" and o["exclude"] == [["public-key", [1, 2, 3]]] and o["challengeLen"] == 32
    assert r["posts"] == [{"credential_id": "CQk", "spki": "MAEC", "label": "Phone"}]
    assert "Phone" in r["after"] and "Passkey added." in r["after"] and r["label"] == ""
    assert r["unnamed"]["asked"] == 0 and "Name this device first" in r["unnamed"]["html"]
    assert "Face ID was cancelled." in r["cancelled"] and "stored already" in r["stored"] and r["postsAfter"] == 1


def test_the_block_names_this_host_and_origin_and_every_key():
    r = _run(PRE + r"""
const B = %s;
pkList = () => ({ passkeys: [{ id: 1, credential_id: 'AQID', public: 'BAUG', label: 'Laptop', added_at: 'x' }, { id: 2, credential_id: 'CQk', public: 'BwgJ', label: B, added_at: 'y' }], rp_id: null });
shown(); await settle();
out.text = passkeyBlockText(hoffMore.pk); out.html = shown();
const c0 = clips.length; handoffClick({ target: { closest: s => s === '[data-ho-pkcopy]' ? { dataset: {} } : null }, detail: 1, isTrusted: true });
out.copied = clips.slice(c0); out.order = ops.slice(-1);
// Remove: asked first, then DELETE, the list read from the answer
confirmAnswer = true; handoffClick({ target: { closest: s => s === '[data-ho-pkdel]' ? { dataset: { hoPkdel: '2' } } : null }, detail: 1, isTrusted: true }); await settle();
out.dels = calls.filter(c => c.path === '/api/passkeys/2').length; out.afterDel = shown(); out.asked = asked.slice(-1)[0];
""" % json.dumps(BAD))
    t = r["text"]
    assert t.startswith('"approve": {')
    block = json.loads("{" + t + "}")["approve"]
    assert block == {"rp_id": "factotum.invalid", "origins": ["https://factotum.invalid"],
                     "keys": [{"id": "AQID", "public": "BAUG", "label": "Laptop"}, {"id": "CQk", "public": "BwgJ", "label": json.loads(json.dumps(BAD))}],
                     "wait_s": 600}
    h = r["html"]
    assert '<pre class="hoblock"' in h and "<img" not in h and "&lt;img src=x onerror=alert(1)&gt;" in h and 'data-ho-pkcopy' in h
    assert r["copied"] == [t] and r["order"] == ["clipboard"]
    assert r["dels"] == 1 and "CQk" not in r["afterDel"] and "still trusts it" in r["asked"]


def test_a_browser_that_cannot_read_the_key_says_so():
    r = _run(PRE + r"""
shown(); await settle(); draft.hoPkLabel = 'Phone';
credCreate = () => Promise.resolve({ rawId: buf([9, 9]), response: {} });
handoffClick({ target: pkBtn, detail: 1, isTrusted: true }); await settle();
out.noKey = { html: shown(), posts: calls.filter(c => c.path === '/api/passkeys' && c.body).length };
credCreate = () => Promise.resolve({ rawId: buf([9, 9]), response: { getPublicKey: () => null } });
handoffClick({ target: pkBtn, detail: 1, isTrusted: true }); await settle(); out.nullKey = calls.filter(c => c.path === '/api/passkeys' && c.body).length;
const n0 = credCalls.length; delete window.PublicKeyCredential;
out.noApi = shown(); handoffClick({ target: pkBtn, detail: 1, isTrusted: true }); await settle(); out.asked = credCalls.length - n0;
""")
    assert "This browser cannot add a passkey here." in r["noKey"]["html"] and r["noKey"]["posts"] == 0 and r["nullKey"] == 0
    assert "This browser cannot add a passkey here." in r["noApi"] and re.search(r'<button[^>]*data-ho-pkadd[^>]*disabled', r["noApi"]) and r["asked"] == 0


def test_b64u_round_trips_and_has_no_padding():
    r = _run(r"""
const cases = [[], [0], [251, 255], [1, 2, 3, 4, 5, 6, 7], Array.from({ length: 300 }, (_, i) => i % 256)];
out.enc = cases.map(c => b64u(Uint8Array.from(c)));
out.round = cases.map(c => Array.from(unb64u(b64u(Uint8Array.from(c)))).join(',') === c.join(','));
out.buffer = b64u(buf([251, 255]));
""")
    assert r["enc"][:4] == ["", "AA", "-_8", "AQIDBAUGBw"] and all(r["round"]) and r["buffer"] == "-_8"
    assert all(re.fullmatch(r"[A-Za-z0-9_-]*", x) for x in r["enc"])
