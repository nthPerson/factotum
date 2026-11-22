# The critic's reading of the feature set (2026-11-22)

An Opus critic read `00-feature-set.md` as first written and all seven track reports, and spot-checked eight code claims. Its findings below were folded into `00-feature-set.md` afterwards; this file is kept as the record.

## Verdict

The catalogue is broad, well sourced and mostly faithful to the seven reports. I spot-checked eight code claims at db5dfbc and all of them held: the 400-row read (mcp_server.py:326), Today's overdue group counting firm dates only (app.js:2218) against Timeline's counting any date (app.js:2246), the four press hooks (api.py:918/959/1031/1045) and /api/tray/ops counting no press (api.py:868-882), date.today() in /api/tasks (api.py:548), a session starting with no pass (aloud/session.py:128-131), _thread needing an item key (aloud/assistant.py:1319-1330), the $1.00 aloud budget (runner.py:38-39), and stage_changes in DISALLOWED_KEPT (runner.py:312). Calendar_events is in ASSISTANT_TOOLS, so ask 7's calendar claim stands.

It is not yet safe to write a spec from. Seven things are wrong or unsafe:
1. Two rules would land a spoken change on a task the owner did not just hear: W8 rebuilds the list before resolving "the second one", and O6/I7 send "add that to the task" to an earlier focus.
2. Rule I3 and the "one honest note" contradict each other about the assistant's own run.
3. Claude Context transcripts would reach the assistant raw, which breaks the owner's "never sees raw web pages" rule.
4. Lookup queries leave the machine without a yes, against his accepted rule, and §1 says otherwise.
5. His long sentences cannot be answered by the fast path under the whole-utterance rule, and the model path has no view tool that the server holds and speaks.
6. The send confirmation proposes reusing a token that the codebase itself documents as unable to stop a model from confirming its own question.
7. The whitelist, as constrained by I1 and the unchanged init check, cannot tune the process he talks to, and the document does not tell him so.

Several further points are should-fix: the connector's surface is misstated, focus by tap was decided for him, H8 does not catch paraphrased injection, prompts lack a "may run on" property, unattended SSH keys need a restriction, and some terms are undefined.

## Asks and decisions not served end to end

- Ask 4 ('I've got 10 minutes, find me the most important task that I could finish right now') is traced through the fast path pulling 'ten minutes' out of a longer sentence, which the whole-utterance rule forbids. No feature gives the model path a view tool that the server holds as the working list and speaks.
- Asks 1, 3 and 6 in his verbatim phrasing depend on that same missing model-path view tool, unless a fixed whole-sentence phrase table is specified, and it is not.
- Brainstorm decision 2 ('everything must work by ear alone'): in the first build, hand-off send is tap-only, and accepting or discarding a card has no spoken path. Neither is stated as an exception.
- Brainstorm decision 3(a) and the owner's request: a Settings whitelist of sources, skills and plugins 'for tuning the assistant'. Under I1 and the unchanged kept-open init check, it cannot change what the process he talks to can do. Skills and plugins are out of the first build, and page fetching ('anything else related to that') is excluded.
- Brainstorm decision 5 ('the assistant he talks to never sees raw web pages'): Claude Context transcripts, which contain web pages from other sessions, would reach the assistant raw through O7's proxy tools.
- Brainstorm decision 5 ('anything that leaves his machine needs his confirmation'): in the recommended default, search queries leave without a yes, and the conflict is not stated.
- Owner's hand-off detail ('some prompts must run on a specific machine, others anywhere'): there is no per-prompt 'may run on' property, and 'anywhere' is not resolved to a named machine before the confirmation.

## Findings

### 1. [must-fix] W8 says that after an Apply or a change from another device the list is rebuilt from its view before the next reference is resolved. A rebuild re-ranks the list, so 'the second one' would then mean a task other than the one he heard second. That is a wrong-task path, created by the rule meant to prevent staleness. Review's pass does not re-rank either: it keeps keys and order and lets a gone item drop out (CLAUDE.md, 'A pass holds keys and order').

Where: 00-feature-set.md §6.2 W8 (line 389), against §5.3 'Lists hold task ids, never names' (line 351), F3/L4; sources 01 §5 risk 'a stale list', 07 table 'Ordinals drifting when the list changes under him', 03 §3 B

Fix: Replace W8. The list keeps the ids in the order they were read. A reference resolves against that stored order. A task that has closed or changed since is named as such ('the second one, X, was closed since') and never silently replaced. Only an explicit new ask ('read them again', 'what about next week') re-runs the view, and the new list is read out before any ordinal resolves against it. S2 must draw the old numbering until then.

### 2. [must-fix] A lookup runs in the background and its answer is said 'at the next pause', by which time the focus may be another task. 'Add that to the task' then stages a note on the task that was in focus when the lookup was asked (I7). That task is not the current focus and was not just read out. This contradicts W1 ('a write that names any other task is refused'). By ear, the owner, who now has task B in focus, would get a note on task A without hearing A named.

Where: 00-feature-set.md O6 (line 126), I7 (line 369), O4 (line 124) vs W1 (line 382) and W2; source 04 §2.5 item 2, §2.6, §2.8

Fix: State one rule. When a finding is said, the server names its task ('Your lookup about <task A> is back: …'). 'Add that to the task' brings task A back into focus, which reads it out under W2, before the note stages, and the read-back names A. If the owner meant the current focus, he must say so and hear it named. Add a test-shaped line to §6.2.

### 3. [must-fix] I3 says no run holds private data, others' text and a way out together, and that Python refuses to start one. In the first build, though, the kept-open assistant holds tasks, mail, Slack, recordings and the calendar (private data and strangers' text, ASSISTANT_TOOLS at mcp_server.py:1561-1564). Slice 3 gives it the lookup request (O1), and slice 4 gives it the hand-off drafter. The note admits these are 'two narrow ways' out. A builder implementing I3 literally would refuse the assistant's own run, and one who ignores it leaves the central rule untested.

Where: 00-feature-set.md §6.1 I3 (line 365) and the 'One honest note' (lines 374-376); C3; slice 1 and slice 3; source 04 §2.1, 02 F9

Fix: Rewrite I3 so it can be tested. A run may hold all three only when every way out is a Python-gated request, not a tool the model executes: the lookup query passes I4 and is shown and said, and a hand-off starts only on the owner's tap (N1). Name those two gates as the only exemptions. List exactly which runs hold which legs: assistant, reader, Claude Context reader. Keep the note, but point it at the rewritten I3.

### 4. [must-fix] O7 puts Claude Context read tools in Factotum's own MCP server. That is the route by which Slack reaches the assistant, so the assistant would read transcripts that contain raw web pages fetched in other sessions. The owner accepted 'the assistant he talks to ... never sees raw web pages'. H6 reads coding-session transcripts the same way. No I-rule covers this, and decision 7 (mail and Slack read directly) does not mention Claude Context.

Where: 00-feature-set.md O7 (line 127), I8 (line 370), H6 (line 138); brainstorm decision 5; source 04 §2.7 ('Transcripts also hold tool output: web pages and mail ... both private and untrusted')

Fix: Choose one approach and state it as a rule. Either Claude Context is read by a reader run that hands back findings with fixed fields (as for the web), or the owner is told plainly that transcripts reach the assistant raw, as mail does, and accepts that. To do the second, extend decision 7 to 'mail, Slack, recordings and Claude Context transcripts'. Apply the same choice to H6's reading of a hand-off's transcript.

### 5. [must-fix] In the default the synthesis recommends, a search query, built partly from his sentence and the focus task's name, is sent without a yes. That conflicts with a rule he accepted in the brainstorm, and the conflict is not said. §1 tells him nothing leaves without his say, which is untrue for lookups, for the Claude Context call, and for the turn text sent to Claude today (as §6.4 itself lists). T7 F2's 'a web lookup needs none' is general guidance, not his rule. Option (b) in decision 6 is put to him, but the conflict is not.

Where: 00-feature-set.md §1 'Nothing leaves his machine ... without his say' (line 53); §6.3 'A lookup: No yes needed' (line 400); §7 decision 6 recommendation (line 432); brainstorm decision 5 'anything that leaves his machine needs his confirmation'

Fix: Correct §1 to list what leaves without a yes. In decision 6, state that option (a) relaxes his accepted rule and say why one might accept that. Default to his rule (a yes, by voice or tap, after the query is said and shown) unless he relaxes it. Note that a model steered by a mail chooses the query's other words, which is why I4 alone is not his confirmation.

### 6. [must-fix] Ask 4 is traced as 'The fast path reads "ten minutes" (C2)' from inside 'I've got 10 minutes, find me the most important task that I could finish right now'. Pulling a slot out of a long sentence is a partial match, which the matcher's rule forbids, and C2 says that rule must stay. The same applies to his verbatim asks 1, 3 and 6 with their free phrasing and slots (a project, a window). Those sentences will go to the model path. The catalogue has no feature by which the model calls a named Python view and the server keeps the result as the working list (L4), puts the first task in focus (F1) and speaks it (L5). L8 only improves tasks_query, whose output the model reads, which is the 'model's impression' that T1 rejects. W3 and W4 then have no list to check against.

Where: 00-feature-set.md §3 asks 1, 3, 4, 6 (lines 192, 215, 227, 250), C2 (line 67), L8, L6; source 01 option 1 ('(a) for the closed set, (b) the model calls a Python view tool for the rest'), CLAUDE.md 'The matcher takes whole utterances only ... a part of a sentence is not an answer'

Fix: Add a feature: a view tool for the model (for example run_view(name, params)). Python runs the named view, stores the result as the session's working list, sets the focus, and returns ids and server-built words. The model may only say 'here is what I found' and must not reword the list. Re-trace asks 1, 3, 4 and 6 through either the fast path (a fixed phrase table of whole sentences) or this tool, and say which. Keep the closed fast-path set small and explicit.

### 7. [must-fix] 'Nothing ever starts unconfirmed' rests on N1's single-use token, and the synthesis proposes reusing the review_mcp ask/confirm pattern. In this codebase that token is documented as not stopping a model that holds the tool, because the model can ask and then confirm. No rule says which surfaces may mint or redeem a send token. The connector (/mcp), the stdio skill server and the aloud process are all model-driven callers.

Where: 00-feature-set.md N1 (line 408), §5.3 'The confirmation token is general ... reuse it' (line 344), H4, H10; CLAUDE.md 'A token cannot stop a model that calls twice without asking; it guarantees the question reached it'

Fix: Add a rule to §6.4. Only the page can confirm a send, through a page-only API route the owner's tap triggers; that route mints and takes the token. No MCP tool on any surface (aloud, connector, skill, chat) can confirm or send, which should be pinned by a test like the DISALLOWED_KEPT ones. When H10 arrives later, the spoken yes must come through Python's fast path as the owner's word (origin said), never through a model tool.

### 8. [must-fix] I1 forbids any outside server or web tool in the process he talks to, and §4 keeps kept_init_ok unchanged, which ends the process if any tool outside mcp__factotum__ is listed (runner.py:336-349). So a whitelisted MCP server can only reach a reader run or a Factotum proxy tool, never the assistant itself. G1's per-source 'read or write' field has no run that could use a write tool. A whitelisted skill loads only after dropping --disable-slash-commands, and invoking it needs the built-in Skill tool, which the unchanged init check rejects (INFERRED). Neither the whitelist nor skills can therefore change what the assistant he talks to can do, which is why he asked for them. The document does not tell him this.

Where: 00-feature-set.md G1 (line 162), G2 (line 163), I1 (line 363), §4 'kept-open process's start check stays exactly as strict' (lines 304-305), §7 decision 14; source 04 §2.7; the owner's request ('beneficial for tuning the assistant to what I find I want it to be capable of')

Fix: State plainly in G1, G2 and decision 14 what the whitelist can tune under the safety split. It can add reader-run sources and proxied read tools. It cannot add write tools anywhere or skills to the talking assistant unless the init check changes. Offer the real choice: an allowlisted change to kept_init_ok for no-script skills, with its trade-off. Move the cheap probe of --plugin-dir under --setting-sources "" ahead of the spec, so he decides with the result in hand.

### 9. [should-fix] A3 and A1 say the connector offers only the Review tools and read tools. In fact it also offers stage_changes (skill_only means served to the HTTP route) and, in apply mode, apply_changes, both on any task id with no focus. The Claude app's own model may also hold web search and other connectors, so on that route the I-rules and the focus rules cannot be enforced by Factotum.

Where: 00-feature-set.md A1 (line 148), A3 (line 150); source 06 §2.3 ('stage_changes (mcp_server.py:299-476, 1170)'); code mcp_server.py:1170-1173, 1201

Fix: Correct A1 and A3. Add to §5.3 that the Claude app route sits outside the injection boundary. Say whether the new focus guard replaces or sits beside stage_changes and apply_changes on the connector.

### 10. [should-fix] The synthesis decides on the owner's behalf that a tap or an opened task sets the focus, and decision 18 does not ask him. With one live session across devices, a tap at the desk would move the focus for the phone on the counter without a word. 'Done' would then land on a task the listener never heard.

Where: 00-feature-set.md F3 (line 80), W2 (line 383); source 03 §9 question 6 ('Does a task opened on the screen become "this one" for the voice?') and §8 'two devices disagreeing'

Fix: Put T3 question 6 in §7. Add a rule: a focus set by a tap or an opened task is said aloud by name (W2's read-out) before a spoken change can act on it, and a tap on a device other than the one listening is said too.

### 11. [should-fix] H8 flags only lines copied verbatim from others. A mail-steered assistant can write the injected steps in its own words in the goal or steps section, which H8 does not catch. The protection then rests wholly on the owner reading the prompt.

Where: 00-feature-set.md H8 (line 140), I9 (line 371); source 05 §4 C (no voice send when the prompt quotes outside text), 04 §2.5 item 5

Fix: Add a taint mark. If the turn or session that drafted the card read mail, Slack, a finding or a transcript, the card says so ('drafted after reading a mail from X') and the confirmation shows it. A later spoken send (H10) is refused for any tainted card.

### 12. [should-fix] The catalogue models machines and an 'anywhere' pool, but not whether a given prompt is bound to one machine. Nothing stops 'anywhere' being chosen for a prompt that needs local files or unpushed commits. And if 'anywhere' resolves after the confirmation, the token is not bound to the machine that actually runs it.

Where: 00-feature-set.md H1 (line 133), H4, §3 hand-off trace step 3 (line 272), N1; the owner's words 'some prompts I would want run on a specific machine, and there are others that can be run anywhere'; source 05 F5

Fix: Add a per-hand-off 'may run on' property, set by the drafter from the repository and folder and editable on the card. The picker offers only matching machines. 'Anywhere' resolves to a named machine before the confirmation, and N1's token binds that machine.

### 13. [should-fix] Several first-build paths are not usable by ear, and the document does not list them as exceptions to his rule. A hand-off sends by tap only. Accepting or discarding a card (a finding, a drafted prompt, a task the model composed) has no spoken path specified. A slow answer or a hand-off may wait as a card.

Where: 00-feature-set.md §2.2 S-rows and §5.2 vs brainstorm decision 2 ('EVERYTHING MUST WORK BY EAR ALONE'); G3 (line 164), decision 8 (c)

Fix: Add a short 'what needs the screen in the first build' list to §1 or §5.2, each item with its reason. Specify the spoken accept and discard for G3 cards, or state that they need a glance.

### 14. [should-fix] Three owner questions were decided without being put to him. A finding may be staged as a note by voice (O6), where T4 Q4 asks whether web notes need a fresh look on the screen. A finding's words may go into a hand-off prompt if marked (I9/H8), where T4 Q8 asks. The assistant never speaks first (§5.2 'advised against'), where T7 Q8 asks.

Where: 00-feature-set.md §7; sources 04 §5 Q4 and Q8, 07 §5 Q8

Fix: Add these three to §7 with the recommendation marked as such.

### 15. [note] An SSH key on the Factotum host that can run claude in auto mode on his machines is, unless restricted, a shell on every machine for anyone who controls the Factotum process or its config. No report raised this. INFERRED.

Where: 00-feature-set.md H1 (line 133), H5, H9; source 05 §4 A (SSH from the Factotum host)

Fix: In H1 or H9, require a key restricted to a fixed wrapper command (authorized_keys command=) that accepts only a prompt file, a folder from the machine's list and a mode at or below the machine's maximum.

### 16. [note] A reader who was not in the brainstorm meets undefined terms: Top list, firm, Later, Keep, the ear and the voice (the local recogniser and the reading voice), the brief, the connector, half-duplex, `claude -p` / `--bg`, worktree, Review's pass, 'checklist items 8, 8b, 9, 10, 10b'.

Where: 00-feature-set.md 'Words used throughout' (lines 26-40) and throughout

Fix: Add one line each to the definitions list.

### 17. [note] Two small loose ends. Slice 1 contains a part that depends on slice 3. Ask 6's open point, whether overdue tasks count in 'due in the next week', is not in §7.

Where: 00-feature-set.md §5.1 slice 1 includes C6, whose 'what can you do' Needs G1 (slice 3); ask 6's missing item (line 256)

Fix: In slice 1, build 'what can you do' from fixed text and extend it in slice 3. Add the overdue-in-window question to decision 3.

