# Hand-off: folders in Settings, every run approved with a passkey

Design, 2026-11-25. It changes stage 5 of the assistant (`docs/superpowers/specs/2026-11-22-assistant-design.md`,
the hand-off to Claude Code) as deployed at `6cd94ac`. Status: approved by the owner 2026-11-25, the phone check passed; nothing is built.

## 1. Why

Today one more folder for hand-offs costs three chores: an entry in that machine's
`~/.config/factotum-handoff/config.json` (path, remote, default branch, limits), a second entry in
`config/factotum.yaml` under `handoff.machines[].folders`, and a restart of the service. The owner expects that
to keep hand-offs from being used at all.

The folder list on each machine is also the only thing that limits what Factotum may start there. Taking it away
without a replacement would let anyone who gets into Factotum run anything on every machine. The replacement the
owner chose: **every run is approved by him with a passkey (Face ID on his phone), and the target machine checks
that approval itself.** The approval is the grant, so no list is needed.

## 2. Goals, non-goals, anti-goals

**Goals**

- Adding, changing or removing a hand-off folder is done in Settings alone: no file edit on any machine, no
  restart. Any git checkout he owns on a machine can be added, wherever it lives.
- Switching a machine on or off for hand-offs is done in Settings.
- No run starts on any machine without a signature from one of his passkeys over exactly that run (the machine,
  the folder, the limits, the prompt), checked by the wrapper on that machine against a public key in that
  machine's own file.
- The request reaches him as one of Factotum's own notifications. ntfy is not used.
- Each machine is set up once (the wrapper, its file, the public key). After that its file is not opened again
  for folders.

**Non-goals**

- Adding a machine from Settings. A machine still needs the wrapper installed and, over SSH, the restricted key
  line; its name, route and host stay in `config/factotum.yaml`.
- Removing ntfy from reminders. That is a separate cleanup.
- A repository with no `origin` remote. It is refused, as today.
- A helper that writes the public key into a machine's file. He pastes it once per machine and device.
- Sending by voice. "Send it" stays answered "Sending needs a tap on the screen."
- Containing a session in the `act` mode. It can still run any command as him on that machine; the approval
  decides whether it starts and with what, not what it then does.

**Anti-goals** (the build has failed if any of these is true, even if it works)

- Factotum, or anything that holds only Factotum's files and keys, can produce an approval a machine accepts.
- Any path exists by which a run starts without a signature: a "trusted folder", a remembered approval, a
  fallback when the phone is away, a switch that turns the check off.
- A folder still needs an edit on the machine.
- The public key a machine trusts can be added or changed by Factotum.

These hold in full for a machine reached over SSH. On the Factotum host itself the same protocol runs and
Factotum's code has no path that writes the wrapper's file or makes an approval, but a takeover of the Factotum
process there runs as the same user and could rewrite that file (section 8). That is accepted (builder check,
my call): the tests prove what Factotum's code does on both routes, not what the operating system prevents.

## 3. Approaches considered

1. **A ceiling per machine.** Parent folders and limits set once in each machine's file; Settings adds folders
   under them. Declined: he does not want every hand-off folder under one parent.
2. **A factor on the grant only** (an authenticator code when a folder is added). Declined: once a folder is
   granted, anyone inside Factotum can still send any prompt to it.
3. **A push from the target machine through ntfy, per send.** Declined: he no longer uses ntfy and wants it gone.
4. **Factotum's push, Factotum checks the tap, per send.** Declined: a takeover of the Factotum server skips its
   own check, and with no list left it could run anything anywhere.
5. **Factotum's push as the doorbell, a passkey signature as the proof, checked by the target machine, per send.**
   Chosen. Factotum keeps the convenient part (reaching his phone); the part that must not be forged is a
   signature made by his device after Face ID, which Factotum cannot make.

## 4. What the owner sees

**Once per device (his iPhone first).** Settings → Passkeys → "Add this device". Face ID. Settings then
shows a short block to paste into each machine's file (section 6.1).

**Once per machine.** Install the new wrapper, and edit its file: the `approve` block with that public key, the
optional `limits`, and no `folders`.

**Adding a folder.**

```
Hand-off machines
  serverbox   [on]   ready · accepts: iPhone
    my-repo     /home/me/src/my-repo     worktree · act · $5 · 4 h    Edit  Remove
    + Add a folder
        Path on serverbox   [ /home/me/work/another-repo      ]   [Check]
        → example-org/another-repo · default branch main · clean
        May do [plan ▾]  Where [worktree ▾]  Cap [$5]  Hours [4]
        Projects [          ]   Only on this machine [ ]
        [Add]
  desk        [off]
```

Check asks the machine about the path and shows what it read. Add saves at once. Nothing is approved here: a
folder in Settings is only a destination he can pick.

**Sending.** As today up to the sheet's Send. Then:

1. The card says "Waiting for your approval." and every device that gets Factotum's notifications gets one:
   "Approve a hand-off? serverbox · example-org/another-repo · act". Tapping it opens the card.
2. The card shows what the machine says it would run: the machine, the real path, the remote, where, what it may
   do, the cap and the hours, the command allow list when the mode is `act`, the read mark, and the whole prompt.
   Two buttons: **Approve** and **Refuse**.
3. Approve asks for Face ID. The run starts. The card goes on as today (running, Stop, the report, Review).
4. Refuse, or no approval within ten minutes: "Not approved. Nothing ran." and the card is a draft again, to edit
   or send again.

On the device he sent from, the approval block appears on the card at once, so on the phone the whole send is:
Send to… → Send → Approve → Face ID.

## 5. The protocol between Factotum and a machine

The wrapper (`tools/factotum-handoff`) becomes version "2". Version 1 is not kept: no real machine runs it in
earnest yet. Factotum refuses a machine whose `describe` says another version ("This machine's wrapper is older.
Install the new one.").

Six verbs. Every argument token is still matched whole against its pattern; everything that is not a short token
travels on stdin as one JSON object, read whole, bounded, and checked key by key.

| Verb | Stdin | Answers |
|---|---|---|
| `describe` | none | version, `limits`, `max_running`, `detach`, the claude login fields, `approvers` (each key's id and label, never more), `rp_id` |
| `check` | `{path}` | `{ok, why, clean, remote_url, default_branch, warn}` for that path. Starts nothing, writes nothing. |
| `request <hid>` | the request (below) | `{challenge, expires_at, summary}`. Stores a pending request. Starts nothing. |
| `approve <hid>` | the assertion (below) | `{started, worktree, branch}`. The only verb that starts a run. |
| `status <hid>` | none | as today, plus `pending` for a request not yet approved |
| `stop <hid>` | none | as today; on a pending request it drops it |

`start` is gone. `supervise` stays what it is (not a verb, refused under SSH).

**`<hid>` is one request, never reused** (builder check, my call). Factotum numbers every request it makes
(section 6.2), so a card sent a second time is a new number with a new session uuid, and its unit, worktree and
branch names cannot meet an earlier attempt's. The wrapper refuses (`seen`) any number it has ever been given,
pending, lapsed, refused or run: a dropped request leaves a small marker behind.

**The request** is `{hid, path, default_branch, where, may, budget, hours, uuid, allow, model, prompt}`: `budget`
a number or null, `allow` a list of command patterns (used only when `may` is `act`, as today), `model` a model
name or null, `prompt` at most 65,536 bytes of UTF-8 with no NUL. The whole object is at most 200,000 bytes.

On `request` the wrapper does everything `start` does today before it launches, and launches nothing:

- the path is absolute, its real path is a directory he owns and the top of a git checkout; the repository's
  config is not dangerous (`config_danger`); it has an `origin`, whose URL the wrapper reads itself;
  `refs/heads/<default_branch>` exists;
- `where`, `may`, `budget` and `hours` are within this machine's `limits` (section 6.1);
- for a worktree run the worktree folder is ignored; for a branch or main run the checkout is clean and on the
  default branch;
- the file has an `approve` block with at least one key, else `no_approver`;
- the hid has neither run nor is pending (`seen`).

Then it draws 32 random bytes, stores the request under `<state_dir>/pending/h<hid>/` (0700, files 0600) and
answers with:

- `challenge`: SHA-256 of the line `factotum-handoff-approve-2` followed by the canonical JSON (sorted keys, no
  spaces, ASCII) of `{nonce, hid, path (the real path), remote_url, default_branch, where, may, budget, hours,
  uuid, allow, model, prompt_sha256}`. Everything the run will use is under the signature.
- `expires_at`: now plus `approve.wait_s` (600 by default).
- `summary`: those same values as the wrapper read them, without the nonce, plus `remote_was` when this path was
  last approved with a different remote URL (the wrapper remembers the last approved URL per real path under
  `<state_dir>/seen/`). The page draws this summary, never Factotum's own idea of the folder.

At most four requests are pending on a machine; lapsed ones are removed first; a fifth is `busy`.

**The assertion** is what the browser's `navigator.credentials.get` returned: `{id, authenticator_data,
client_data_json, signature}`, each base64url. On `approve` the wrapper:

1. finds the pending request, not lapsed (`lapsed`, `unknown`);
2. finds `id` among its file's keys (`not_approved`);
3. checks `client_data_json`: valid JSON, `type` is `webauthn.get`, `challenge` is exactly the stored challenge
   in base64url, `origin` is one of the file's `origins`, `crossOrigin` is not true;
4. checks `authenticator_data`: at least 37 bytes, its first 32 the SHA-256 of the file's `rp_id`, the
   user-present and user-verified flags both set;
5. verifies the signature (ECDSA, P-256, SHA-256, DER) over `authenticator_data` followed by the SHA-256 of
   `client_data_json`, with that key;
6. on any failure answers `not_approved` and counts it; the fifth failure drops the request;
7. on success takes the lock, deletes the pending request (single use), checks again what can have changed in ten
   minutes (the slots, clean, the branch, the worktree path, and that the remote URL and the default branch's
   existence are still what was signed, else `changed`), and launches exactly as `start` does today. The job
   keeps the signed `remote_url`, which the before-and-after read of the default branch's head uses.

A refusal from `approve` is one of two kinds, and the wrapper's answer says which (builder check, my call):

- **Nothing was touched**: `lapsed`, `unknown`, `not_approved`, and every refusal of step 7's second look
  (`changed`, `busy`, `dirty`, `wrong_branch`, `not_ignored`, `path`). All are decided before the first change to
  the checkout. Nothing ran.
- **The launch had begun**: anything after the first change (`worktree`, `detach`, an error in the launch). A
  session may have started, exactly as with a refused `start` today.

The signature check is written in the wrapper itself, in standard-library Python (the curve arithmetic for
verification only, which handles public values and needs no constant time). Only ES256 is accepted. The sign
counter is not used: synced passkeys report zero.

## 6. Where things live

### 6.1 On each machine: `~/.config/factotum-handoff/config.json`

Kept as today: the programs, `state_dir`, `max_running`, `detach`, `max_hours`, `grace_s`, `env`, and every
permission rule (`trusted_place`, `_trusted_program`, `state_ok`).

Removed: `folders`. A file that still has the key is refused (`config`), so an old file is noticed.

New:

```json
"approve": {
  "rp_id": "factotum.example.com",
  "origins": ["https://factotum.example.com"],
  "keys": [
    {"id": "<credential id, base64url>", "public": "<the 65-byte point, base64url>", "label": "iPhone"}
  ],
  "wait_s": 600
},
"limits": {"most": "act", "where": ["worktree", "branch", "main"], "max_budget_usd": 10.00, "uncapped": false}
```

`approve` is required for any run. `limits` is optional and those are its defaults; `max_hours` stays the
top-level key. A machine he wants kept below `act` says so here, once.

### 6.2 In Factotum

- **Machines** stay in `config/factotum.yaml` (`handoff.machines`: name, aliases, route, host, wrapper, pool,
  context_indexed). Their `folders` key is no longer read; when present, Settings and `handoff-check` say
  "Folders in the file are no longer read. Add them in Settings."
- **`handoff.machines_off`**, a Settings key: the names switched off. An off machine is not offered for a draft,
  is not checked and takes no request; a run already there is still followed and can be stopped.
- **`handoff.folders`**, a Settings key holding the whole list, saved only through its own routes: each entry
  `{machine, key, path, repo, default_branch, projects, only_here, where, may, budget_usd, hours, look_first,
  allow, model}`. `key` is a short name made from the repository's name, unique on its machine; `repo` and
  `default_branch` come from the machine's `check` when the folder is added and can be edited. Because it is a
  Settings value, every reader of the effective config (drafting, the tools, the stdio server) sees a change at
  once.
  - `where`, `may`, `budget_usd` and `hours` are the card's **defaults**, as today. The sheet may change them up
    to the machine's `limits`. There is no ceiling per folder any more (builder check, my call): what a run will
    do is on the approval he signs, and a machine to be kept low says so in its own `limits`.
  - `allow` and `model` are edited in the folder's form in Settings (under the fields the sketch shows) and
    cannot be changed on a card or the sheet. The approval shows the allow list whenever the mode is `act`.
- **Requests**: a new table `handoff_requests` (its id is the `<hid>` a machine is given; the hand-off it
  belongs to, the session uuid drawn for it, when it was made, how it ended). A hand-off row points at its
  newest request. Status, Stop, the `egress` row and the run's row all name the request.
- **Passkeys**: a new table `passkeys` (credential id, public point, label, added at), with its own section in
  Settings and its own page helpers, named for no one feature: the owner has asked for a Face ID lock on the app
  itself, which will be designed separately and will use the same passkeys. It exists so the
  page can name the credentials to ask for and show the block to paste. It is not what a machine trusts.
- **`handoffs`** gains what a request carries and returns: the path, the default branch, the allow list and
  model sent, the machine's summary, the challenge, its expiry, and the label of the key that approved.

All of it is additive (`user_version` stays 3).

## 7. Factotum's side of a send

States: `awaiting` joins `draft`, `starting`, `running`, … between the tap and the approval.

1. **Send to…** (`confirm`) as today: the readiness check, the token bound to what the sheet names. The binding
   gains the path, the default branch, the allow list and the model.
2. **Send** (`send`): `take` as today (the token used, the `egress` row written and committed before anything
   leaves), then the wrapper's `request` with nothing held. The answer is stored and the row is `awaiting`. A
   notification goes to every subscribed device: a fixed title, the machine and the repository's name, the card's
   address. It carries no buttons, because the approval needs the page.
3. **Approve** (`POST /api/handoffs/{id}/approve`, new): the page calls `navigator.credentials.get` with the
   stored challenge, `userVerification: "required"` and the credential ids both Factotum and that machine know,
   first thing in the tap (an `await` before it loses the gesture on iOS). The route passes the assertion to the
   wrapper's `approve` with nothing held. `{started}` → `running` and the card accepted; `not_approved` → still
   `awaiting`; a timeout or an unreadable answer → `starting`, for the poll to settle, as an ambiguous start is
   today.
4. **Refuse** (`POST /api/handoffs/{id}/refuse`, new): `stop` drops the pending request; the row is a `draft`
   again with "Not approved. Nothing ran."
5. **Lapse**: the scheduler's hand-off pass turns an `awaiting` row past its expiry back into a `draft` with the
   same words. No machine call is needed; the wrapper drops its own.

What each answer from a machine does to the card (builder check, my calls):

| Answer | The card |
|---|---|
| `request` refused, or its answer lost or late | a draft again, with the reason; Factotum sends a best-effort `stop` for that number. No challenge was received, so nothing can be approved. |
| `approve`: `not_approved` | still `awaiting` (he can try again until it lapses or the fifth failure) |
| `approve`: a refusal of the kind "nothing was touched" | a draft again, with the reason |
| `approve`: a refusal of the kind "the launch had begun" | `failed`, not started, the card used up, as a refused start today |
| `approve`: its answer lost or late | `starting`, for the poll to settle, as today |

A draft sent again is a new request: a new number, a new uuid, a new `egress` row.

**A change to an earlier ruling.** Today a start the machine refuses uses the card up (stage 5's Ruling 4),
because a start that was refused might still have run. A request starts nothing by construction, so a request
the machine refuses (busy, dirty, limits, the machine silent) and an approval he withholds both leave the card a
draft he can send again. Its `egress` row is closed as not sent on. The old caution stays where a session may
really have started: a launch that had begun, and an `approve` whose answer was lost.

What does not change: one route sends, and only the page's tap reaches it; the sheet's 600 ms rule; no tool on
any surface and no spoken word can request, approve or refuse; the prompt as stored is what travels; nothing is
held across a machine call; the poll, the end, Review's item and "nothing is suggested".

**Settings routes** (new): add a folder (runs `check`, then saves), change one, remove one; switch a machine on
or off; list, add and remove passkeys. Each is classified as a press or not, as every write route is.

**Passkey enrolment**: the page calls `navigator.credentials.create` (ES256 only, user verification required, no
attestation, the site's host as the relying party), reads the public key from the response, and posts the
credential id, the key and a label. The server checks the key is a point on the curve and stores it. Settings
then shows the `approve` block for a machine's file, with a Copy button, and beside each machine which of the
keys it accepts (from `describe`).

**`handoff-check`** now reads the folders from the database, read-only and without migrating (as `view` does);
with no database it lists the machines only.

## 8. What this does and does not protect

Protected: someone inside his browser session, or inside the Factotum server, or holding the hand-off SSH key,
cannot start a run on another machine. They cannot make the signature.

Not protected, and said to the owner:

- **A swapped request.** The page that shows the request is Factotum's. A server already taken over could show
  one run and have him sign another. It works only while he is approving something real.
- **Enrolment.** The key he pastes into a machine's file is the one the page showed. A server taken over at that
  moment could show its own.
- **The Factotum host.** The wrapper there runs as the same user as Factotum.
- **His ordinary SSH access** from the Factotum host to his other machines, which a takeover of that account
  would use whatever hand-off does.
- **A passkey is not bound to one phone.** An iPhone's passkey lives in iCloud Keychain and is on his other
  Apple devices too; each use still needs Face ID or Touch ID there.
- **`check` reads any path.** Whoever holds the hand-off key can learn whether a path is a git checkout and its
  remote's address.
- **A lost phone.** He removes its key from each machine's file. Removing it in Settings alone changes nothing a
  machine checks.

## 9. Constraints the builder inherits

- The wrapper stays one standard-library file, run as `python3 -I`, with its permission rules unchanged; it
  never writes its own config.
- `handoff_machines.call` stays the one function that reaches a machine, and `RUN` the suite's guard; the suite
  reaches no machine and makes no real WebAuthn call. Tests sign with a known test key, and the verifier is also
  held to published ECDSA P-256 test vectors, so it is not only checked against its own arithmetic.
- No machine name, host, path, origin or key of the owner's appears in code, tests or documents: placeholders
  only (the `rp_id` and the origins live in each machine's file).
- Review aloud's controller is frozen and the page is held to it by the differential
  (`tests/test_aloud_page_parity.py`): the new page code lives outside the controller and names nothing of it.
- Everything a machine says is others' text on the page: escaped, never a link, never HTML.
- The words "blocked" and "dependency" appear in nothing he or the agent reads.

## 10. The check on the phone (done 2026-11-25)

A throwaway static page, served by the live site for the test and removed after it, created a passkey and signed a
random value with it. On the owner's iPhone, inside the installed Factotum app (opened from one of Factotum's own
notifications) and behind the sign-in: Face ID was asked both times, the public key could be read from the
browser's answer, the key was ES256, the answer carried the value asked for, named the site in both places, had
the user-present and user-verified flags set, and its signature verified against that public key. The same held
in a browser tab on the phone. So the approval and the enrolment happen in the installed app, as section 7 says.

One thing seen on the way, not explained: Apple's push service answered 400 to a notification whose tag was
`passkey-check` and accepted the same notification with the tag `test`. One failure and one success prove
nothing, but the hand-off notification keeps its tag in the short form the working ones use (`task-389`,
`review`).

## 11. Left to the builder

The names of the new functions and routes; the page's markup and words (through the existing tables); how the
folder `key` is made unique; the pending store's file layout; how lapsed requests are swept; the exact test
vectors; how the documents (SPEC §4, §7, §9; SETUP's "Hand-off machines"; CLAUDE.md) are rewritten; and a new
order for the paid checks P0 to P4, which now run against version 2.
