# Hand-off Approval Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Hand-off folders are managed in Settings alone, and no run starts on any machine without a passkey signature that machine checks itself.

**Architecture:** The wrapper becomes version 2: `start` is replaced by `request` (validates, stores a pending request, answers a challenge, starts nothing) and `approve` (verifies a WebAuthn assertion against a public key in the machine's own file, then launches as `start` did). Factotum keeps folders and machine switches as Settings values, numbers every request, holds a hand-off in a new `awaiting` state between the sheet's tap and the approval, and rings his devices with one of its own notifications. The page enrols a passkey once and signs each machine's challenge after Face ID.

**Tech Stack:** Python 3 standard library only in the wrapper (its own P-256 verification); FastAPI, SQLite and `cryptography` (tests only, as the independent signer) in Factotum; plain JS and `navigator.credentials` in the page; pytest, node for the page tests.

**Spec:** `docs/superpowers/specs/2026-11-25-handoff-approval-design.md` (binding). Background: `docs/superpowers/specs/2026-11-22-assistant-design.md` (the hand-off), `CLAUDE.md` (the conventions of stage 5, each naming its tests), `SPEC.md` §4, §7, §9.

## Global Constraints

- Work only in the worktree `.worktrees/ho2` on the branch `handoff-approval`, made from `main` at `6cd94ac` or later. `/home/robert/factotum` outside `.worktrees` is the LIVE system: never edit it, never run a command against its database, never start a server on port 8750. Every shell command starts with an explicit `cd` into the worktree.
- Never open, print or copy `.env` or `config/factotum.yaml`. Tests read `tests/fixtures/factotum.fixture.yaml`.
- Never a real `ssh`, `scp`, `git push` or `claude`. The suite reaches no machine (`handoff_machines.RUN` stays the guard, `fake_machine` the stand-in) and makes no real WebAuthn call.
- No machine name, host, path, origin, key or person's fact of the owner's in code, tests or documents: placeholders only.
- The wrapper stays ONE standard-library file run as `python3 -I`; it never writes its own config; every permission rule it has stays (`trusted_place`, `_trusted_program`, `state_ok`).
- Anti-goals, each pinned by a test: nothing Factotum holds can produce an approval; no path starts a run without a verified signature (no trusted folder, no remembered approval, no switch); no folder needs an edit on a machine; no code path of Factotum's writes a machine's file.
- `handoff_machines.call` stays the one function that reaches a machine. `handoff.request` (which replaces `handoff.start` as the one call that sends a prompt) has ONE caller, the send route; `handoff.approve` has one caller, the approve route. No tool on any surface and no spoken word reaches `confirm`, `take`, `request`, `approve` or `refuse`.
- The `egress` row is written and committed before the prompt leaves; no lock and no transaction is held across a machine call or a push.
- Everything a machine says is others' text: `esc()` on the page, never a link, never `md()`; a refusal reason is a key matched against a fixed table, never a machine's own words.
- The schema change is additive (`db.MIGRATIONS`, `SCHEMA`); `PRAGMA user_version` stays 3.
- Review aloud's controller is frozen: new page code lives outside it, names nothing of it and reads no `aloud.`; `tests/test_aloud_page_parity.py` passes unedited unless an edit is declared in its tables with a reason.
- A new write route is in `api.PRESS_ROUTES` or `api.NOT_PRESS` (`tests/test_press_routes.py`); a new Settings key has its `SETTINGS_KEYS`, `DEFAULTS`, example, starter and fixture lines; `/api` never answers 401, 403 or a redirect; a new text box needs `isDraftBox` and a `draft` entry.
- The words "blocked" and "dependency" appear in nothing he or the agent reads.
- Tests: one file with `.venv/bin/pytest <file>`; the whole suite `.venv/bin/pytest -q -p no:cacheprovider -rf -n 8`, output kept in a file, once per landed head, never two at once (one look: `ps -eo pid,args | grep -E "[p]ython3? .*/pytest .* -n 8"`). Page tests hand node the program on stdin.
- Never a `#` comment inside a continued line; never code after a `//` comment on a line of `app.js`; text holding backticks or `$( )` is written with Write or Edit, never an unquoted heredoc.
- Commit messages: one long plain sentence, a blank line, then exactly `Co-Authored-By: Claude Fable 5.1 <noreply@anthropic.com>`. Never push.
- Lean regime: each task's builder runs its own test files and one whole-suite run; one whole-stage reviewer at the end.

## Review Focus

1. **A path that is not what it looks like** (a symlink, a trailing slash, spaces, a non-ASCII name, a subfolder of a checkout): the wrapper works on the real path, the approval shows the real path, and a subfolder is refused `not_a_checkout`. Test in Task 1 (`test_request_resolves_the_real_path_and_signs_it`).
2. **Approve pressed twice, or after the ten minutes**: the second answer is "already running" or "Not approved in time. Nothing ran.", never an error screen, and never a second run. Tests in Task 1 (`test_an_approval_is_single_use`) and Task 3 (`test_a_second_approve_answers_the_state_the_first_left`).
3. **Face ID cancelled** (`NotAllowedError`): the card stays `awaiting` with Approve offered again and nothing is posted. Test in Task 4 (`test_a_cancelled_face_id_leaves_the_card_waiting`).
4. **A machine switched off, or its folder removed, while a request waits**: Approve is refused with the machine's sentence, the pending request is dropped by a `stop`, and the card is a draft again. Test in Task 3 (`test_a_machine_switched_off_while_awaiting`).
5. **An old wrapper or an old file**: a `describe` saying version 1, or a file that still has `folders`, reads "This machine's wrapper is older. Install the new one." (or the file's sentence), never "unreadable answer". Tests in Task 1 (`test_a_file_with_folders_is_refused`) and Task 2 (`test_a_version_1_wrapper_is_named`).

---

### Task 1: The wrapper, version 2

**Files:**
- Modify: `tools/factotum-handoff` (module notes, `VERSION`, `VERBS`, `ARGS`, `parse`, `load_config`, `do_describe`, `do_check`, `do_start` → `do_request` and `do_approve`, `do_status`, `do_stop`, `main`)
- Modify: `tools/factotum-handoff.example.json`
- Test: `tests/test_handoff_wrapper.py` (its `World`: `config()` writes a version-2 file; a helper that signs), new `tests/test_handoff_p256.py`

**Interfaces:**
- Consumes: nothing from other tasks.
- Produces (what Task 2 and 3 call through `handoff_machines.call`):
  - `describe` → `{version: "2", limits: {most, where, max_budget_usd, uncapped, max_hours}, max_running, detach, claude: {…as today}, approvers: [{id, label}], rp_id, wait_s, warnings: []}`
  - `check`, stdin `{"path": str}` → `{ok: bool, why: key|null, clean: bool|null, path: real path|null, remote_url: str|null, default_branch: str|null, warn: null}`. `default_branch` is `origin/HEAD`'s branch when the checkout knows it, else the branch checked out.
  - `request <hid>`, stdin the request `{hid, path, default_branch, where, may, budget, hours, uuid, allow, model, prompt}` → `{ok: true, challenge, expires_at, summary}` or `{ok: false, why}`; `summary` is `{path, remote_url, remote_was, default_branch, where, may, budget, hours, allow, model, prompt_sha256}`.
  - `approve <hid>`, stdin `{id, authenticator_data, client_data_json, signature}` (base64url, no padding) → `{ok: true, started: true, worktree, branch}` or `{ok: false, why, touched: bool}`.
  - `status <hid>` → as today, plus `{state: "pending", expires_at}` for a request not yet approved; `stop <hid>` on a pending request → `{stopped: true}` and it is dropped.
  - Exit 2 with one stderr line stays for a malformed command, a bad file, or stdin that is not the expected object (unknown or missing key, wrong type, over a size). Every refusal decided after that is exit 0 with `ok: false`.
  - `why` keys with `touched: false`: `lapsed`, `unknown`, `not_approved`, `changed`, `busy`, `dirty`, `wrong_branch`, `not_ignored`, `path`, `limits`, `missing`, `not_a_checkout`, `not_yours`, `git_config`, `remote`, `no_default_branch`, `no_approver`, `seen`. With `touched: true`: `worktree`, `detach`, `launch`.
  - Sizes: stdin at most `REQUEST_MAX = 200_000` bytes; `path` at most 1,024 bytes, absolute, no control character; `prompt` at most `PROMPT_MAX` bytes of UTF-8, no NUL; at most 4 pending requests; `FAILS_MAX = 5`.
  - The machine's file: `folders` present → `config`. `approve: {rp_id, origins: [1..4 exact https origins], keys: [1..8 of {id, public, label}], wait_s: 60..3600 (600)}`; `public` is the 65-byte uncompressed point, base64url, and must be on the curve. `limits: {most: "act", where: all three, max_budget_usd: 10.00, uncapped: false}` when absent. A file with no `approve` loads (describe and check work) and every `request` answers `no_approver`.
  - Module functions the tests import by loading the file: `p256_verify(public: bytes, digest: bytes, r: int, s: int) -> bool`, `der_sig(sig: bytes) -> tuple[int, int] | None`, `challenge_of(nonce: bytes, signed: dict) -> bytes`, `assertion_ok(approve_cfg: dict, challenge: bytes, assertion: dict) -> str | None` (the key's label, or None).

- [ ] **Step 1: Write the failing verification tests** in `tests/test_handoff_p256.py`. Load the wrapper as a module (`importlib.machinery.SourceFileLoader`). Tests:

```python
RFC6979_X = "60FED4BA255A9D31C961EB74C6356D68C049B8923B61FA6CE669622E60F29FB6"
RFC6979_Y = "7903FE1008B8BC99A41AE9E95628BC64F2F1B20C2D7E9F5177A3C294D4462299"
VECTORS = [(b"sample", "EFD48B2AACB6A8FD1140DD9CD45E81D69D2C877B56AAF991C34D0EA84EAF3716",
            "F7CB1C942D657C41D436C7A1B6E29F65F3E900DBB9AFF4064DC4AB2F843ACDA8"),
           (b"test", "F1ABB023518351CD71D881567B1EA663ED3EFCF6C5132B354F28D3B0B7D38367",
            "019F4113742A2B14BD25926B49C649155F267E60D3814B4C0CC84250E46F0083")]

def test_the_published_vectors_verify():          # RFC 6979 A.2.5, checked against `cryptography` on 2026-11-25
    pub = b"\x04" + bytes.fromhex(RFC6979_X) + bytes.fromhex(RFC6979_Y)
    for msg, r, s in VECTORS:
        assert W.p256_verify(pub, hashlib.sha256(msg).digest(), int(r, 16), int(s, 16)) is True
        assert W.p256_verify(pub, hashlib.sha256(msg + b"x").digest(), int(r, 16), int(s, 16)) is False

def test_it_agrees_with_an_independent_signer():  # 200 random keys and messages signed by `cryptography`
    ...                                           # every one verifies; each with one bit of the digest, r, s or the key flipped does not

def test_what_is_not_a_signature_is_refused():
    # r or s of 0, of n, above n; a point not on the curve; the point at infinity; a 64- or 66-byte key; a key not starting 0x04
    # der_sig: trailing bytes, a negative integer, a non-minimal length, an empty integer, over 72 bytes -> None
```

  `test_assertion_ok_checks_every_part`: build a good assertion with a test key (helper `sign_assertion(key, challenge, *, origin, rp_id, flags=0x05, typ="webauthn.get")` in the test file, signing with `cryptography`); it returns the label; then one change at a time returns None: another challenge, an origin not in the file, `crossOrigin: true`, `type` `webauthn.create`, a wrong rp id hash, the user-verified flag clear, the user-present flag clear, authenticator data of 36 bytes, an unknown credential id, the right id with another key's signature, client data that is not JSON or over 4,096 bytes.

- [ ] **Step 2: Run them, expect failure** (`.venv/bin/pytest tests/test_handoff_p256.py`): the functions do not exist.

- [ ] **Step 3: Implement the verification** in the wrapper: affine or Jacobian P-256 arithmetic for verification only, `pow(x, -1, p)` for inverses; `p256_verify` checks the key's form and that it is on the curve, r and s in 1..n-1, then the usual u1·G + u2·Q; `der_sig` is a strict DER reader; `assertion_ok` as the spec's section 5 steps 2 to 5, comparing the challenge with `hmac.compare_digest`. No sign counter. Run the file: PASS.

- [ ] **Step 4: Write the failing verb tests** in `tests/test_handoff_wrapper.py`. First change `World.config()` to write a version-2 file (no `folders`; an `approve` block with one test key `World.key`, `rp_id` `factotum.invalid`, origin `https://factotum.invalid`; `limits`), and add `World.request(hid, **over)` (posts the request for `self.repo`), `World.approve(hid, challenge, *, key=None, **over)` (signs and posts). Keep every existing test whose subject survives (the permission rules, the environment, git's dangerous config, the supervisor, identity, Stop, the time limit, the status reader) by starting its run through `request` then `approve`; delete only tests of the folder list itself. New tests:

  - `test_the_wrapper_refuses_everything_outside_its_six_verbs_and_its_file`: `start` is exit 2 (`verb`); `request 1 extra` exit 2; `supervise` under SSH exit 2.
  - `test_a_file_with_folders_is_refused`: exit 2, `config`.
  - `test_request_starts_nothing`: after an ok request no process, no worktree, no branch, no unit; `status` says `pending`.
  - `test_request_resolves_the_real_path_and_signs_it`: a symlink to the repo, a trailing slash and a name with a space and a non-ASCII letter each give `summary.path == os.path.realpath(...)`; a subfolder of the checkout is `not_a_checkout`; a folder owned by another uid (monkeypatched `os.stat`) is `not_yours`; a relative path is exit 2.
  - `test_request_is_held_to_the_machines_limits`: `may` above `limits.most`, a `where` not listed, a budget over the cap, `null` budget with `uncapped` false, hours over `max_hours` → `limits`.
  - `test_no_approver_no_request`: a file without `approve` → `{ok: false, why: "no_approver"}`; describe still answers.
  - `test_the_challenge_covers_everything_the_run_uses`: two requests that differ in exactly one of path, where, may, budget, hours, uuid, allow, model, prompt, default_branch give different challenges; `challenge_of` recomputed from the stored nonce and the summary equals the answer.
  - `test_approve_starts_exactly_what_was_requested`: the fake claude's log shows the cwd, the permission mode, the cap, the allow list (act only) and the prompt of the request; the job's `remote_url` is the signed one.
  - `test_an_approval_is_single_use`: the same assertion a second time → `unknown`; one run only.
  - `test_a_bad_signature_changes_nothing_and_the_fifth_drops_the_request`: four `not_approved` then a good one starts; five `not_approved` then a good one → `unknown`.
  - `test_a_lapsed_request_cannot_be_approved`: with `wait_s` 1 and a sleep past it → `lapsed`, nothing started. (`wait_s` below 60 is taken only with `test_route: true` in the file AND the suite's variable set, exactly as `detach: setsid` is; without both it is `config`, and a test pins that.)
  - `test_what_changed_since_the_request_is_refused_untouched`: the checkout made dirty (branch run), the origin URL rewritten, the slots filled, the worktree path taken → `dirty`, `changed`, `busy`, `path`, each with `touched: false` and the checkout as it was.
  - `test_a_number_is_never_reused`: an hid that was requested then stopped, lapsed, refused or run → a new request with it is `seen`.
  - `test_the_fifth_pending_request_is_busy_and_lapsed_ones_make_room`.
  - `test_a_changed_remote_is_said`: after one approved run, the origin rewritten → the next request's `summary.remote_was` is the first URL.
  - `test_stop_drops_a_pending_request`.
  - `test_check_reads_any_checkout_and_writes_nothing`: ok for the repo with its remote and default branch; `missing`, `not_a_checkout`, `git_config` for the others; the state folder unchanged.

- [ ] **Step 5: Run them, expect failure**; then implement: `parse` with the six verbs (`ARGS`: `describe ()`, `check ()`, `request ("hid",)`, `approve ("hid",)`, `status ("hid",)`, `stop ("hid",)`); a bounded stdin JSON reader beside `read_prompt`; `load_config` for `approve` and `limits`; `do_request` from the checks of today's `do_start` up to (not including) its `Locked` block, with the folder record built from the request and the origin read from the checkout; `do_approve` as today's `Locked` block after `assertion_ok`, the second look first; the pending store, the used-number markers and the per-path remote memory under the state folder (0700 / 0600). Update the module notes at the top of the file and the example JSON (placeholders: `factotum.example.com`).

- [ ] **Step 6: Run** `.venv/bin/pytest tests/test_handoff_p256.py tests/test_handoff_wrapper.py`: PASS.

- [ ] **Step 7: Commit** ("Make the hand-off wrapper version 2: …").

---

### Task 2: Factotum's stores and its machine layer

**Files:**
- Modify: `factotum/db.py` (`SCHEMA`, `MIGRATIONS`), `factotum/config.py` (`SETTINGS_KEYS`, `DEFAULTS`), `factotum/handoff_machines.py`, `factotum/__main__.py` (`_handoff_check`, `_not_migrated`), `config/factotum.example.yaml`, `config/factotum.starter.yaml`, `tests/fixtures/factotum.fixture.yaml`, `tests/conftest.py` (`FakeMachine` reads the six verbs)
- Create: `factotum/passkeys.py`
- Test: `tests/test_handoff_machines.py`, `tests/test_handoff_schema.py`, new `tests/test_passkeys.py`, new `tests/test_handoff_folders.py`

**Interfaces:**
- Consumes: Task 1's answers.
- Produces:
  - Schema: table `passkeys (id INTEGER PRIMARY KEY, credential_id TEXT UNIQUE NOT NULL, public TEXT NOT NULL, label TEXT NOT NULL, added_at TEXT NOT NULL)`; table `handoff_requests (id INTEGER PRIMARY KEY AUTOINCREMENT, handoff_id INTEGER NOT NULL, uuid TEXT NOT NULL, made_at TEXT NOT NULL, outcome TEXT)`; `handoffs` gains `path TEXT, default_branch TEXT, allow_json TEXT, model TEXT, request_id INTEGER, approve_json TEXT, approved_by TEXT`.
  - Settings keys `handoff.folders` (list, default `[]`) and `handoff.machines_off` (list of names, default `[]`), in neither `PAID_SWITCHES` nor `ON_WHEN_NEW`.
  - `handoff_machines`: `VERBS` the six; `call(cfg, machine, verb, args=(), *, stdin: bytes | None = None, timeout=None)`: `stdin` required for `check`, `request`, `approve` (JSON, at most `REQUEST_MAX`), refused for the others; `machines(cfg)` entries gain `off: bool` and their `folders` come from `handoff.folders`; `folder_entry(raw, cfg) -> dict | None` (the cleaned entry `{machine, key, path, repo, default_branch, projects, only_here, where, may, budget_usd, hours, look_first, allow, model}`); `folders_problem(cfg, value) -> str | None` and `machines_off_problem(cfg, value) -> str | None` (a `WORDS` key, for the Settings route); `new_key(cfg, machine, repo) -> str`; `check_path(cfg, machine, path) -> dict` (the wrapper's `check`, cleaned: `{ok, why, clean, path, remote_url, default_branch, repo}` with `repo` the `owner/name` read from the remote, else its last part); `ready(...)` as today with `limits` the machine's own, `approvers: [{id, label}]`, and `why` `old_wrapper` or `no_approver`; `REQUEST_WHY` (every `why` key of Task 1 → a sentence in `WORDS`; an unknown key reads as `bad_reply`).
  - An off machine: `_usable` refuses every verb but `status` and `stop`.
  - `passkeys`: `point_of_spki(spki: bytes) -> bytes | None` (the fixed 26-byte P-256 prefix, then a 65-byte point on the curve), `add(w, *, credential_id: str, spki: bytes, label: str) -> dict` (ValueError on a bad id, key or label; label at most 40 characters), `rows(conn) -> list[dict]` (`{id, credential_id, public, label, added_at}`), `remove(w, pid: int) -> bool`.

- [ ] **Step 1: Write the failing tests.**
  - `tests/test_handoff_schema.py`: the new tables and columns on a fresh database and added to a copy of the old shape with `user_version` still 3; `_not_migrated` names `passkeys` and `handoff_requests` first and still reaches `aloud_sessions.mode` (raise its count by two and update the two pins of the exact message, removing nothing); the two keys and their defaults in `SETTINGS_KEYS`, `DEFAULTS` and the three YAML files.
  - `tests/test_passkeys.py`: a key made by `cryptography` round-trips (`point_of_spki` returns the 65 bytes); an Ed25519 or P-384 SPKI, a truncated one and a point off the curve are None; `add` twice with one credential id is refused; `remove` removes.
  - `tests/test_handoff_folders.py`: `folder_entry` keeps exactly the listed fields; refuses a relative path, a path over 1,024 bytes or with a control character, an unknown machine, a `where` or `may` outside its set, an `allow` entry over 200 characters or more than 32, a model not matching the wrapper's `MODEL_RE`; `folders_problem` refuses two entries with one key on one machine and a value that is not a list; `machines(cfg)` no longer reads a machine's own `folders` from the file and reports `file_folders: true` when the file has some; `new_key` gives `app`, then `app-2`; `folder_for`, `folder_on` and `may_run_on` read the Settings value; a machine in `handoff.machines_off` is `off`, offers no folder to `folder_for`, and `call(..., "describe")` on it is refused while `status` and `stop` pass.
  - `tests/test_handoff_machines.py`: `test_call_puts_json_on_stdin_for_three_verbs_only`; `test_a_version_1_wrapper_is_named` (`describe` answers version "1" → `ready` not ok with `WORDS["old_wrapper"]`); `test_ready_reads_the_machines_own_limits_and_its_approvers`; `test_a_machine_with_no_approver_is_not_ready`; `test_every_refusal_key_has_a_sentence` (each `why` of Task 1 is in `REQUEST_WHY`, each sentence passes the forbidden-words check and names no path); `test_the_patterns_are_the_wrappers` updated for the six verbs.

- [ ] **Step 2: Run them, expect failure; implement; run again: PASS.** `handoff-check` prints for each machine the file names: version, approvers by label, limits; then each folder of `handoff.folders` (read from the database opened read-only with `mode=ro`, never migrating; with no database file, the machines only and one line saying so). Update its test in `tests/test_handoff_send.py`.

- [ ] **Step 3: Commit.**

---

### Task 3: The send, the approval and the routes

**Files:**
- Modify: `factotum/handoff.py`, `factotum/handoff_brief.py` (`binding`, `confirm_words`, `within`), `factotum/api.py` (the hand-off routes, `PRESS_ROUTES`, `NOT_PRESS`, `PUT /api/settings`), `factotum/scheduler.py` (`_handoffs`), `factotum/mcp_server.py` only if a hand-off tool reads a folder's fields that moved
- Test: `tests/test_handoff_send.py`, `tests/test_handoff_tracking.py`, `tests/test_handoff_surfaces.py`, `tests/test_handoff_draft.py`, new `tests/test_handoff_approval.py`, `tests/test_press_routes.py`

**Interfaces:**
- Consumes: Task 2's `call`, `ready`, `check_path`, `folder_entry`, `folders_problem`, `REQUEST_WHY`, `passkeys`.
- Produces (what the page calls):
  - States: `STATES` gains `awaiting`; `WAITING = ("awaiting",)`; `SENT_STATES` gains it (a second send answers `{already: "awaiting"}`).
  - `handoff.take(...)`: as today, but the row becomes `awaiting`, a `handoff_requests` row is made (its id is the hid the machine gets, its uuid the session's), `handoffs.request_id` and `claude_session_id` set, the card NOT yet accepted.
  - `handoff.request(cfg, row) -> dict`: the one call that sends a prompt (`call(..., "request", [request id], stdin=…)`), with nothing held.
  - `handoff.requested(w, hid, res, *, now=None) -> dict`: ok → `approve_json` `{challenge, expires_at, summary, ids}` (the summary cleaned through `handoff_machines.clean_text`, `ids` the credential ids both `passkeys` and the machine's `approvers` hold), egress ok; `{ok: false}` → `draft`, `error` the why, egress not ok; a `MachineError` → `draft`, error `unreachable`, egress left unknown, and the caller sends a best-effort `stop`.
  - `handoff.approve(cfg, row, assertion: dict) -> dict` (the machine call) and `handoff.approved(w, hid, res, *, now=None) -> dict`: started → `running`, `approved_by` the label, the card accepted, `last_event_at` now; `not_approved` → still `awaiting`; another `touched: false` why → `draft` with that why; `touched: true` → `failed`, `not_started`; a `MachineError` of `AMBIGUOUS` → `starting`.
  - `handoff.refuse(cfg, db_path, hid, *, now=None) -> dict`: `awaiting` only; `stop` outside every lock; then `draft`, error `not_approved`.
  - `handoff.lapse(w, row, *, now) -> bool`, called by `poll` for each `awaiting` row past `expires_at` plus `CLOCK_SLACK_S`.
  - `handoff.approval_notice(row) -> dict`: `{title: "Approve a hand-off?", body: "<machine> · <repo> · <may>", path: "/c/<card id>", tag: "ho-<request id>", actions: [], urgency: "high", ttl: 600}`.
  - `handoff.public(...)` gains `approval: {challenge, expires_at, summary, ids, rp_id} | null` and the state's words for `awaiting` ("Waiting for your approval.").
  - Routes: `POST /api/handoffs/{hid}/send` (take, commit, `request`, `requested`, then the push through `app_push.send_all` outside every lock, its failure recorded and never the send's); `POST /api/handoffs/{hid}/approve` body `{id, authenticator_data, client_data_json, signature}` (each base64url, at most 2,048 characters); `POST /api/handoffs/{hid}/refuse`; `GET /api/handoff/machines` (each machine: `name, route, off, ready, limits, approvers, folders, file_folders`); `POST /api/handoff/machines/{name}/enabled` `{on: bool}`; `POST /api/handoff/machines/{name}/folders/check` `{path}`; `POST /api/handoff/machines/{name}/folders` (runs the check, fills `repo`, `default_branch`, `key`, saves); `PUT` and `DELETE /api/handoff/machines/{name}/folders/{key}`; `GET /api/passkeys` (`{passkeys, rp_id: null}`; the page knows its own host), `POST /api/passkeys` `{credential_id, spki, label}`, `DELETE /api/passkeys/{pid}`. `PUT /api/settings` checks the two keys with `folders_problem` and `machines_off_problem` and writes nothing on a refusal. 409 `{why}` for a state that does not fit; 400 for a bad body; never 401 or 403.
  - `handoff_brief.binding(...)` gains `path`, `default_branch`, `allow`, `model`; `confirm_words` names the repository and the machine as today (the path is on the approval, from the machine).

- [ ] **Step 1: Write the failing tests** in `tests/test_handoff_approval.py` (the `fake_machine` answers `request` and `approve`; a test passkey signs nothing here, the machine is the verifier):
  - `test_send_asks_the_machine_and_starts_nothing`: after the send the row is `awaiting`, `fake_machine.calls` has `request` with the JSON on `input` and no `approve`, the egress row was written before the call (a `request` answer that reads the database sees it), a notice was pushed with the fixed title and no button, and the card is still `waiting`.
  - `test_the_request_carries_exactly_the_card`: path, default branch, where, may, budget, hours, allow, model, the uuid of the request row and the stored prompt.
  - `test_approve_passes_the_assertion_on_and_runs`: `running`, `approved_by`, the card accepted, the stall clock set.
  - `test_not_approved_leaves_it_waiting`; `test_an_untouched_refusal_returns_the_draft_with_its_reason`; `test_a_launch_that_had_begun_uses_the_card_up`; `test_a_lost_approve_answer_is_starting_for_the_poll`.
  - `test_refuse_drops_the_request_and_returns_the_draft`; `test_a_request_not_approved_in_time_lapses_to_a_draft` (through `handoff.poll` with `now` moved; no machine call made).
  - `test_a_refused_or_lost_request_returns_the_draft_and_stops_the_number`.
  - `test_a_draft_sent_again_is_a_new_number_and_uuid`: two `handoff_requests` rows, two egress rows, different uuids.
  - `test_a_second_approve_answers_the_state_the_first_left`: `{already: "running"}`, one `approve` call.
  - `test_a_machine_switched_off_while_awaiting`: Approve answers 409 with the machine's sentence, a `stop` was sent, the row is a draft.
  - `test_no_lock_is_held_across_the_request_the_approve_or_the_push` (the pattern of `test_no_lock_is_held_across_the_machine`).
  - `test_confirm_holds_the_sheet_to_the_machines_limits`: a folder whose defaults are `plan` can be raised on the sheet to the machine's `most` and no further (400 `may`), a budget over the machine's cap is 400 `budget`, and a folder's `allow` and `model` cannot be set through the card's PUT.
  - `test_the_push_failing_never_fails_the_send`.
  - `test_the_summary_is_cleaned_as_others_text`: terminal escapes and control characters in the machine's summary are gone from `public()`.
  - `test_the_folder_routes`: check then add fills repo, default branch and key from the machine's answer; a path the machine refuses is 400 with its sentence and nothing saved; edit; remove; a machine switched off and on.
  - `test_the_passkey_routes`: add, list, remove; a bad key is 400.
  - In `tests/test_handoff_surfaces.py`: `handoff.request` and `handoff.approve` each have one caller; no tool on any surface and no spoken word reaches `confirm`, `take`, `request`, `approve` or `refuse`; no code under `factotum/` opens a path under `.config/factotum-handoff` for writing (anti-goal 4, an AST scan of `open`, `os.open`, `write_text`, `write_bytes` arguments and of `handoff_machines.call` verbs, which stay the six).
  - Update `tests/test_handoff_send.py` and `tests/test_handoff_tracking.py` where they drove `start`: a run now begins `take` → `requested` → `approved`. Keep every assertion about the token, the binding, the egress row, the poll, the end and Review.

- [ ] **Step 2: Run them, expect failure; implement; run the hand-off test files and `tests/test_press_routes.py`: PASS.** Classify the new routes: `approve` and `refuse` in `PRESS_ROUTES` (counted in their write); the machine, folder and passkey routes in `NOT_PRESS`, each with its sentence.

- [ ] **Step 3: Commit.**

---

### Task 4: The page

**Files:**
- Modify: `factotum/web/app.js` (the hand-off page code: `promptCardHtml`, `promptHandoffHtml`, `handoffClick`, `handoffTake`, `handoffWatch`, `handoffSettingsHtml`, `handoffLiveHtml`, the word tables; new functions below), `factotum/web/app.css`
- Test: `tests/test_handoff_page.py`, new `tests/test_passkey_page.py`; `tests/test_aloud_page_parity.py` and `tests/aloud_frozen.py` only for a declared entry

**Interfaces:**
- Consumes: Task 3's routes and `public()`'s `approval`.
- Produces (all outside the voice controller, none reading `aloud.`):
  - `b64u(bytes) -> string`, `unb64u(string) -> Uint8Array`.
  - `passkeyAdd(label)`: `navigator.credentials.create` FIRST in the tap, with `rp {id: location.hostname, name: "Factotum"}`, a random 16-byte user id, `pubKeyCredParams [{type: "public-key", alg: -7}]`, `authenticatorSelection {userVerification: "required", residentKey: "preferred"}`, `attestation: "none"`, `excludeCredentials` the known ids; then posts `{credential_id, spki: b64u(response.getPublicKey()), label}`. A browser without `getPublicKey` gets the sentence "This browser cannot add a passkey here."
  - `passkeyBlockText(keys)`: the `approve` block for a machine's file, built from `location.hostname`, `location.origin` and the stored keys, drawn in a `<pre>` through `esc` with a Copy button.
  - `handoffApprove(hid)`: `navigator.credentials.get` FIRST in the tap, from the `approval` already in memory (`challenge`, `rpId: location.hostname`, `allowCredentials` from `ids`, `userVerification: "required"`), then `POST …/approve`.
  - `handoffRefuse(hid)`.
  - `handoffApprovalHtml(ho)` (pure): the machine's summary (machine, real path, remote and, when there is one, "Its remote changed. It was …", where, may, cap, hours, the allow list when may is `act`, the read mark), the whole prompt in a scrolling box, Approve and Refuse; with no usable id on this device, "Approve on a device with your passkey." and Refuse only.
  - `machinesSettingsHtml(data)` and `passkeysSettingsHtml(data)` (pure), with the add-folder form (`draft.hoFolder`, its boxes in `isDraftBox`), each machine's switch, its limits, the keys it accepts, and the old-file line.
  - Words in the existing tables (`HANDOFF_WORD`, `HANDOFF_STATE`, …): `awaiting` "Waiting for your approval", "Not approved. Nothing ran.", "Approve", "Refuse", "Checking the path…".

- [ ] **Step 1: Write the failing page tests** (node on stdin, `navigator.credentials` stubbed):
  - `test_approve_asks_the_passkey_first_then_posts`: the first call the tap makes is `credentials.get` with the stored challenge decoded, the host as rp id, the ids, `userVerification` required; the post carries the four fields in base64url; nothing is fetched before `get`.
  - `test_a_cancelled_face_id_leaves_the_card_waiting`: `get` rejects `NotAllowedError`; no post; Approve is offered again; no toast that reads as a failure of the hand-off.
  - `test_the_approval_draws_the_machines_summary_as_text`: hostile path, remote, allow entry and prompt (`<img onerror>`, `javascript:`, a quote in an attribute) appear escaped; no `href` holds any of them; `remote_was` draws its line.
  - `test_approve_is_only_on_the_cards_own_page_and_never_on_review`.
  - `test_no_passkey_on_this_device_offers_refuse_only`.
  - `test_send_then_the_approval_block_then_running`: the sheet's Send still needs its pointerdown 600 ms after the draw; after it the card shows the block; after Approve it shows the running state with Stop.
  - `test_not_approved_returns_the_draft_with_send_to_again`.
  - `tests/test_passkey_page.py`: `test_add_calls_create_first_with_es256_and_user_verification`; `test_the_block_names_this_host_and_origin_and_every_key`; `test_a_browser_that_cannot_read_the_key_says_so`.
  - Settings: `test_adding_a_folder_checks_then_saves`; `test_a_machine_switch_posts_its_route_and_nothing_else`; `test_the_old_file_line_is_drawn_when_the_file_still_lists_folders`; the forbidden-words test reads the new words.

- [ ] **Step 2: Run them, expect failure; implement; run** `tests/test_handoff_page.py tests/test_passkey_page.py tests/test_aloud_page_parity.py tests/test_aloud_page.py tests/test_assist_page.py`: PASS.

- [ ] **Step 3: Look at it.** On a backup-API copy of a database (never the live file), a second server on a free port with `--no-scheduler`, `PATH=/usr/bin:/bin`, the fixture config with one local machine pointed at the wrapper under a test home with a version-2 file, and Chromium's virtual authenticator (CDP `WebAuthn.enable`, `addVirtualAuthenticator` with `ctap2`, `internal`, user verification on) as the passkey: at 1280×900 and 390×844, enrol, paste the block's key into the test home's file, add a folder, send a card through the sheet, approve, see it run with the fake claude and end; refuse one; let one lapse. Fix what is wrong at either size. Keep the screenshots in the task's report folder, not in git.

- [ ] **Step 4: Commit.**

---

### Task 5: The documents, the rehearsal and the hand-over

**Files:**
- Modify: `SPEC.md` (§4 the tables, §5 the voice's words for `awaiting`, §6 `handoff-check`, §7 the hand-off's life, §9 the routes and the page, §10 the notice and the lapse), `docs/SETUP.md` (§18 a new "This release: hand-off approval" with the deploy and the back-out; "Hand-off machines" rewritten for the version-2 file, the passkey block and the removal of `folders`; the field items), `CLAUDE.md` (the phase paragraph, the table rows, the conventions each naming its tests, `_not_migrated`'s count, the known open points: the paid checks P0 to P4 re-ordered for version 2)
- No code.

**Interfaces:** consumes everything; produces the deploy steps the lead follows.

- [ ] **Step 1: The whole suite once** on the task-4 head, output kept; any failure is fixed in the task that owns it and the run repeated.
- [ ] **Step 2: The free rehearsal on copies of the live data** (backup API from `file:…?mode=ro`, the copy only): the new code starts on the copy with `effective` byte-equal to the deployed build's plus the two new keys; `init-db` adds only the new tables and columns; a full send, approval, run and end against a fake machine with the virtual authenticator; a refusal; a lapse; a version-1 wrapper named; the deployed build started again on the same copy afterwards (the back-out) reads its tables and draws its pages. Write what was seen into SETUP §18.
- [ ] **Step 3: Write the documents** with Write or Edit (never an unquoted heredoc). The back-out in SETUP is prose plus commands inside fenced blocks, and says that a machine on the version-2 wrapper cannot be reached by the old build (reinstall the old wrapper and file to go back).
- [ ] **Step 4: Commit.** The lead then runs the whole-stage review, one fix pass, the owner's machine steps (the new wrapper and file on each machine, the passkey enrolled on his phone and pasted) and the paid checks.

## Not in this plan

The Face ID lock on the app itself (a second design, after this is deployed; it will reuse `passkeys` and the page helpers); removing ntfy; a spoken send; adding a machine from Settings; a helper that writes a key into a machine's file.
