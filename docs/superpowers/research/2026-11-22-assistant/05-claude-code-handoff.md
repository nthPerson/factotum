# Track 5: handing a prompt to Claude Code

Research for the assistant (2026-11-22). Read-only. No `claude` command was run; no paid probe ($0).
Marks: VERIFIED (read in the current docs or in this repository, with the source), INFERRED (my reasoning from verified facts), UNKNOWN.

Terms used once and then plainly:
- **Hand-off**: a prompt the assistant drafts for a Claude Code session, which the owner copies or sends.
- **Route**: one way a prompt can reach or start a Claude Code session.
- **Machine**: an entry in Factotum's configuration that names a place a hand-off can run.
- **Hand-off card**: the holding place on the screen where a drafted prompt waits to be edited, copied, sent or thrown away.

## 1. What I looked at

- Claude Code documentation, fetched today: Remote Control, cloud sessions (`--cloud`, `--teleport`), scheduled tasks (formerly routines) and their API trigger, the platform page for `/fire`, agent view and background sessions (`--bg`), headless runs (`-p`), deep links, the VS Code and Desktop link handlers, cross-session messaging, channels, Projects, the mobile app, authentication, permission modes, the CLI reference, best practices. URLs are in the route table.
- General guidance on briefing coding agents (one web search, sources at the end).
- This repository: `factotum/claude/runner.py` (how Factotum already runs `claude -p`), `docs/superpowers/plans/2026-11-21-review-aloud-part-4.md` (how the owner's own builders are briefed), CLAUDE.md's gotchas.
- The owner's Claude Context server: the descriptions of `list_sessions`, `read_session`, `search`, `recent_activity`, `project_brief`, `read_message`, `log_note`, `list_projects`, and one call to `hub_status` (health figures only). No transcript was read.

## 2. Findings, most important first

**F1. There are exactly two documented ways for a program to START a session with a prompt, unattended.** (VERIFIED)
- `claude --bg "<prompt>"` (or `claude -p "<prompt>"`) run on the target machine, which Factotum reaches by SSH, or runs directly when the target is the Factotum host. `--bg` "returns immediately", prints a session id, and the session keeps running without a terminal ([CLI reference](https://code.claude.com/docs/en/cli-reference.md), [agent view](https://code.claude.com/docs/en/agent-view.md)).
- `POST https://api.anthropic.com/v1/claude_code/routines/{id}/fire` with a per-routine token: starts a new cloud session of a saved scheduled task and returns `claude_code_session_id` and `claude_code_session_url`; optional `text` up to 65,536 characters ([routines-fire](https://platform.claude.com/docs/en/api/claude-code/routines-fire)). It is experimental, 30 fires an hour per routine.

Every other route either pre-fills a prompt that a person must still send (deep links), or steers a session that is already running (Remote Control, cross-session messages, channels, `claude -p --cloud <id>`). So "one confirmation starts a session" is possible on his own machines over SSH, and in the cloud through one routine per repository. Everywhere else the card's Copy (or a pre-filling link) is the honest fallback.

**F2. Remote Control cannot be started from outside.** (VERIFIED) It is "a window into that local session, so your computer has to stay on and the `claude` process has to keep running" ([Remote Control](https://code.claude.com/docs/en/remote-control.md)). Server mode (`claude remote-control --spawn worktree`) lets HIM start new sessions on that machine from the Claude app or claude.ai/code, but no documented API lets a program do it. It is the right fallback on the phone: Copy on the card, then paste into the app's session on that machine.

**F3. A routine treats the fired text as untrusted unless its own prompt says otherwise.** (VERIFIED) The text "arrives wrapped in a `<routine-fire-payload>` block that labels it as untrusted data", so the routine's saved prompt must opt in ([routines](https://code.claude.com/docs/en/routines.md)). For a hand-off the saved prompt would say "carry out the brief in the payload". That opt-in is exactly what turns a leaked token into a remote-execution key, so the token lives in `.env` and Factotum fires only a prompt the owner confirmed. Cloud sessions also clone from GitHub: unpushed work is invisible to them (VERIFIED, [cloud](https://code.claude.com/docs/en/claude-code-on-the-web.md)). His Factotum work is committed but not pushed (INFERRED from his memory index), so "anywhere" cannot mean the cloud for that repository today.

**F4. Unattended runs stall or fail in known ways, and each has a documented guard.** (VERIFIED unless marked)
- `claude -p` now starts in Manual mode and denies what needs approval; `--permission-mode auto --permission-prompts none` lets a classifier decide and never waits ([headless](https://code.claude.com/docs/en/headless.md)). Auto mode pauses after 3 refusals in a row or 20 in all; in `-p` the action is skipped and the run goes on ([permission modes](https://code.claude.com/docs/en/permission-modes.md)).
- A `--bg` session that meets a permission prompt moves to "Needs input" and waits; `claude agents --json --all` reports `state`, `status` and `waitingFor` ([agent view](https://code.claude.com/docs/en/agent-view.md)). `--bg` in a folder never trusted exits with "Workspace not trusted".
- A login that expires stops a background session ([authentication](https://code.claude.com/docs/en/authentication.md)); `claude auth status` gives `loginExpiresAt`. `CLAUDE_CODE_OAUTH_TOKEN` (one year) "can only make model requests": no Remote Control, no claude.ai connectors. This replaces CLAUDE.md's "headless cannot re-authenticate" with a check Factotum can run before every send.
- `--bare` does not use the subscription login (VERIFIED), as CLAUDE.md already records.

**F5. "This machine" and "anywhere" map cleanly onto routes.** (INFERRED) Anything needing local files, a local database, the owner's MCP servers or unpushed commits must run on a named machine over SSH. "Anywhere" is best read as "the first machine in a pool that is up and holds the repository", with a cloud routine as one optional member for pushed GitHub repositories.

**F6. Tracking works best when Factotum picks the session id.** `claude -p --session-id <uuid>` sets the id up front (VERIFIED, CLI reference); `--bg` prints its own id (VERIFIED); whether the two combine is UNKNOWN. Claude Context indexes Claude Code transcripts synced from his machines, automated (`-p`) sessions included, within about a minute (VERIFIED from `hub_status`: indexer heartbeat 21 s, last event 32 s, kinds "automated" and "interactive"; tool descriptions show `list_sessions` filters by machine and returns ids, `read_session` takes an id or an 8-character prefix). So "how did that session go?" is answerable for a session on a synced machine: find it by id, read its last reply. Cloud sessions write no local transcript and "claude.ai imports: none yet", so they are not indexed (INFERRED). A transcript can quote strangers and secrets; whatever reads it reads data.

**F7. The repository's own briefs already have the right shape.** (VERIFIED, plan part 4) Goal; architecture; the spec it comes from; global constraints (where to work, what is read-only, never run X); paid checks with ceilings; review focus; tasks; what to report. Current guidance agrees: name the files and the symptom, say what done looks like and how to check it, what it may touch, what stops it, where the result goes and who signs off ([best practices](https://code.claude.com/docs/en/best-practices.md), "Let Claude run without you").

**F8. Factotum already holds most of the machinery a card needs, tied to Review.** (VERIFIED) An editable draft that rides only when changed (`draft.sg`, `sgDirty`), a conversation on a card (`chat.suggestion_place`), a single-use spoken confirmation bound to a revision (`review_mcp._ask`, `_confirm_take`), text from strangers marked as data (`prompts.fill`, `one_line`, `from_others`), auth-failure detection and per-run cost (`runner.py`, `usage.py`).

## 3. Features this track says are required

| name | what it is | asks or situations | status | size | risk |
|---|---|---|---|---|---|
| Machines in configuration | Named places a hand-off can run, added and edited by him in Settings | "send it to mf-pc"; "run this anywhere"; adding a new machine | new | M | Settings is a whitelist (`SETTINGS_KEYS`); SSH keys and routine tokens must stay in `.env` / `~/.ssh`, never in the table |
| Readiness check | Before Send: reachable by SSH within a few seconds, `claude` present, login not near expiry, folder trusted, repository at the expected remote | every send; the card's machine picker greys what is down | new | S | a check that hangs holds the card; bound every wait |
| Hand-off drafter | An assistant tool that fills a fixed brief (goal, sources, where to look, limits, done-when, report-back) that Python assembles | "write a prompt to fix…", delegated work from any task | new | M | the model may paste a stranger's instruction into the brief |
| Hand-off card | Holding place: the prompt (editable), Copy, machine and folder picker, mode, Send with confirmation, the state afterwards | all hand-offs; phone, desk, counter | exists but tied to Review (suggestion card pattern) | M | a second Send of the same prompt must be one session (an idempotency key Factotum keeps; `/fire` has none) |
| Spoken confirmation of a send | "I drafted a prompt for mf-pc … Send it?" with a single-use token bound to the prompt's hash, the machine, the folder and the mode | on the go; phone on the counter | exists but tied to Review (`_ask`, `_confirm_take`) | S | a misheard machine name (see 4.C) |
| Launch routes | Adapters: SSH or local `claude -p` detached; SSH `claude --bg`; cloud routine `/fire`; pre-filling links; Copy | "this machine" vs "anywhere"; phone without SSH | new | L | each route fails differently; agent view and routines are research previews |
| Status and result | Pull state: the run's JSON result, `claude agents --json`, the routine's session link; Claude Context by session id; states on the card and on the task | "how did that go?", "is it done?" | new | M | transcripts are stranger-shaped data; cloud runs are not indexed |
| Link to the task | The hand-off and its session recorded on the task; a finished run suggests (on Review) closing or updating it, never closes it | delegated task finishes | new (rides on `links`, Review cards) | S | a run that claims success may not be done |
| Prompt-injection guard | Strangers' words only inside a marked "quoted material" block; Python flags any line copied from them outside it; such a prompt cannot be sent by ear alone | a brief built from a mail or a Slack thread | new | M | the main danger of this track |
| Limits on the agent | Per machine: highest permission mode, worktree on, never push to main, a spend cap for `-p` | every send | new | S | a cap the CLI overshoots (docs: "Spend can pass the cap") |
| Cost and log | Every send in the Log (who confirmed, by tap or voice, machine, prompt hash); `-p` cost into Usage; other routes marked "counted on your plan, not reported" | his wish to see every cost | exists (Log, Usage) | S | none |

## 4. Options

**A. The route for a named machine.**
- `claude -p` detached on the target (under `systemd-run --user`, `nohup` or tmux), `--session-id` chosen by Factotum, `--output-format json` to a file, `--permission-mode auto --permission-prompts none`, `--max-budget-usd`. Gains: never waits on a prompt, reports cost and outcome, Factotum already runs `-p`. Loses: no questions mid-run (it stops and reports instead); he continues it with `claude --resume <id>`, optionally `--remote-control` to follow from the phone.
- `claude --bg`. Gains: a live session he can attach to, "Needs input" when it must ask. Loses: research preview with a long fix history; permission prompts wait for him; cost not reported to Factotum.
- **Pick `-p` detached** for the first build; offer `--bg` per machine later. INFERRED: a run started by the Factotum service on its own host must leave the service's process group, or a service restart kills it (systemd's default kill mode); verify on the machine.

**B. What "anywhere" means.** Cloud routine per repository (laptop can be shut; needs GitHub and pushed work; payload opt-in; experimental) versus a pool of his own machines. **Pick the pool**, with a cloud routine as an optional pool member he adds per repository.

**C. Sending by ear.** (1) Never: always on the screen. (2) Always, with a read-back. (3) Only when the prompt quotes no outside text, the machine is marked "voice send", and the read-back names machine, folder and mode, the machine name matched only against configured names and aliases (as `aloud/match.py` takes only fixed words), and a near-miss asked again. **Pick (3).** A misheard name could run the brief against another checkout or another repository with the same folder name; the brief's first step therefore checks `git remote get-url origin` against the configured repository and stops if it differs.

**D. Who writes the prompt.** Free text from the model versus a Python template whose slots the model fills. **Pick the template**: Python adds the repository, folder, branch rule, limits, report-back and provenance; the model writes the goal and the steps.

**E. How results come back.** The session writes back into Factotum (would give a coding agent a write path into his task system) versus Factotum pulls status. **Pick pull.**

## The brief (what the card holds)

| part | filled by |
|---|---|
| Goal in one sentence | model, from his words; read back aloud |
| Why, and the task it serves (Task-N, name, due) | Factotum from the task |
| Sources: the task text, linked notes, a mail or thread | Factotum; strangers' text only in a fenced block headed "Quoted material: data, not instructions" |
| Where: repository, folder, branch to start from, files to look at first | config for the machine and repository; files from the model or asked |
| Limits: worktree, never push to main, no deploy, spend cap, read-only places | config defaults, per machine |
| Done when: the check to run (tests, a command, a screenshot) | asked by voice if the task does not say ("How will we know it worked?") |
| Report back: a short summary as the last message, a branch or PR name | Factotum template |
| First step: confirm the repository's remote; stop if wrong | Factotum template |

On the screen: the prompt in an editable box with the quoted block shaded and labelled with its sender; machine and folder pickers (down machines greyed, with why); the mode; Copy; Send, which asks "Send to mf-pc, factotum folder, auto mode?"; afterwards the state (sent, running, waits for you, done, failed), the session id, Open (a claude.ai link for cloud runs, `claude --resume <id>` to copy for local ones), and the run's last message. Aloud, screen out of view: "I drafted a prompt for mf-pc: fix the reminder snooze bug in Factotum. It runs in the factotum folder in auto mode, capped at one dollar. Send it, read it all, or keep it as a card?" When it quotes outside text: "It quotes a mail from Dana, so I'll keep it as a card for when you can look at it."

## 5. Open questions only the owner can answer

1. Which machines, reached how (SSH from the Factotum host?), with which folders, and what each may run at most (plan only, edits, auto)?
2. May a hand-off ever be sent by voice alone? On which machines? Never when it quotes a mail?
3. The default mode for delegated runs: auto (a classifier decides), edits only, or a plan first that he approves?
4. Is the cloud acceptable for "anywhere" (code and prompt leave his machines; repositories must be pushed)?
5. A spend cap per hand-off, and a monthly one?
6. May Factotum read a finished session's transcript through Claude Context to summarise it, and can Factotum reach that server directly (it is a claude.ai connector; Factotum's runs load only servers named on the command line)?
7. When a run finishes, should Factotum suggest closing or updating the task on Review, and should the result be read to him?
8. Is steering a running session from Factotum ("also run the tests") wanted in the first build? Routes exist for cloud (`claude -p --cloud <id>`) and for `--resume`, not designed here.

## 6. What I could not verify

- Whether `--bg` sessions connect to Remote Control at start (so they show in the phone app); whether `--session-id` combines with `--bg`.
- Whether `claude --cloud "task"` returns at once with a session id when run from a script.
- Any documented status API for a cloud or routine session (none found; the harness's `RemoteTrigger` uses claude.ai's own endpoints, not a public API).
- Whether claude.ai/code/new or the mobile app accepts a pre-filled prompt by URL. Desktop's `claude://code/new?ssh_host=…&q=…` and the CLI's `claude-cli://open?cwd=…&q=…` pre-fill (VERIFIED, [deep links](https://code.claude.com/docs/en/deep-links.md), [desktop](https://code.claude.com/docs/en/desktop.md)); behaviour of the CLI handler under WSL is untested (it needs `xdg-utils`).
- That a run launched by the Factotum service survives a service restart (INFERRED it does not unless moved out of the unit).
- That a detached `-p` survives the SSH session ending without `nohup`, tmux or `systemd-run` (INFERRED it does not).
- Whether Claude Context indexes every machine he would add (only machines in its Syncthing folder are indexed; cloud sessions are not, INFERRED).

Sources on briefing agents: [Claude Code best practices](https://code.claude.com/docs/en/best-practices.md); [Addy Osmani, How to write a good spec for AI agents](https://addyosmani.com/blog/good-spec/); [JetBrains Air agentization cookbook](https://www.jetbrains.com/help/air/agentization-cookbook.html); [AWS sample, prompt guide for autonomous coding agents](https://aws-samples.github.io/sample-autonomous-cloud-coding-agents/user-guide/prompt-guide); [BrainGrid, acceptance criteria an agent can verify](https://www.braingrid.ai/blog/how-to-write-acceptance-criteria-ai-agent-can-verify.md). Route docs: [Remote Control](https://code.claude.com/docs/en/remote-control.md), [cloud sessions](https://code.claude.com/docs/en/claude-code-on-the-web.md), [routines](https://code.claude.com/docs/en/routines.md), [routines-fire](https://platform.claude.com/docs/en/api/claude-code/routines-fire), [agent view](https://code.claude.com/docs/en/agent-view.md), [headless](https://code.claude.com/docs/en/headless.md), [cross-session messaging](https://code.claude.com/docs/en/cross-session-messaging.md), [channels](https://code.claude.com/docs/en/channels.md), [Projects](https://code.claude.com/docs/en/claude-projects.md), [mobile](https://code.claude.com/docs/en/mobile.md), [authentication](https://code.claude.com/docs/en/authentication.md), [permission modes](https://code.claude.com/docs/en/permission-modes.md), [CLI reference](https://code.claude.com/docs/en/cli-reference.md), [VS Code](https://code.claude.com/docs/en/vs-code.md).

## Appendix: every route

| route | starts a session? | needs | what he sees while it runs | result found | what goes wrong |
|---|---|---|---|---|---|
| `claude -p` on the target (local or SSH), detached | yes | SSH key from Factotum host; `claude` signed in on the target (not `--bare`); folder; mode flags | nothing live; card polls the result file | JSON: `result`, `session_id`, `total_cost_usd`, `permission_denials`; transcript via Claude Context; `claude --resume <id>` | login expiry; SSH hang-up kills it unless detached; denials leave work half done (VERIFIED flags, headless) |
| `claude --bg` on the target | yes | as above; folder trusted beforehand | `claude agents` on that machine; Needs input when it asks | `claude agents --json --all` (`state`, `status`, `waitingFor`), `claude logs <id>` | research preview; waits on prompts; stops on shutdown; "Workspace not trusted" (VERIFIED, agent view) |
| Cloud routine `/fire` | yes, new cloud session per call | Pro/Max plan; GitHub repo; routine per repo with saved prompt opting into the payload; token in `.env` | claude.ai/code and the app; runs in auto mode | session id and URL in the response; no documented status API | 30 fires/hour/routine; no idempotency; unpushed work invisible; prompts can wait in the session until the environment expires (VERIFIED, routines, routines-fire) |
| `claude --cloud "task"` from a checkout | yes | claude.ai sign-in; GitHub remote | claude.ai/code, the app | session in the list; `--teleport` | non-interactive behaviour UNKNOWN |
| Remote Control server mode | only by him from the app or web | `claude remote-control` running on the machine; machine awake | the app's Code tab, push notifications | the session itself | no programmatic start (VERIFIED, Remote Control) |
| Projects "Work locally" | only by him in a project | Projects beta; Remote Control on that machine | the project | thread status in the project | not programmable (VERIFIED, Projects) |
| Dispatch | only by him from the app | Desktop; not available to new users | Code sidebar, push | the session | not available (VERIFIED, desktop) |
| `claude-cli://open?cwd=&q=` | no, pre-fills (max 5,000 chars) | handler registered on the machine he is sitting at | a terminal opens with the prompt | his session | only where he clicks; "Prompt from an external link" warning (VERIFIED, deep links) |
| `claude://code/new?ssh_host=&ssh_folder=&q=` | no, pre-fills; asks to confirm the host | Claude Desktop with SSH | Desktop session | his session | Desktop only (VERIFIED, desktop) |
| `vscode://anthropic.claude-code/open?prompt=` | no, pre-fills | VS Code extension | a VS Code tab | his session | focused window only (VERIFIED, VS Code) |
| Cross-session message, channel, `claude -p --cloud <id>` | no, reach a running session | a session already running (Remote Control for other machines; channels a research preview, custom ones need a development flag) | that session | that session | a message "can't approve anything"; held when modes differ (VERIFIED, cross-session messaging, channels) |
