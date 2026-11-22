# The owner's decisions (2026-11-22), the record the design is written from

Written by the lead from the conversation with the owner. Where his own words matter they are quoted. `00-feature-set.md`
§7 numbers the decisions; this file says how each was settled. Where this file and `00-feature-set.md` disagree, THIS
FILE WINS: the feature set was written before he decided, and its rules and traces follow its own recommendations.

## 1. What he asked for

After his first live session of Review aloud ("It was awesome. Everything worked flawlessly"), he asked for the same
interactivity "on the Today page and anywhere else we are capable of interacting with tasks", so that Factotum "acts as
a generalized personal assistant that I can call on to help us manage our busy lives", "more of a flexible personal
assistant than just a task tracker". His example asks, verbatim:

1. "what's the most important thing I could be working on right now"
2. "read me the top overdue item"
3. "what should I be working on for the DiCE Lab"
4. "I've got 10 minutes, find me the most important task that I could finish right now"
5. "I want to clean up my tasks, let's step through them and discuss changes and update"
6. "what tasks do I need to have done in the next week"
7. "or any question that will enable this app to operate as more of a flexible personal assistant"

## 2. Set in the brainstorm

His own words or explicit agreement:

- **Three settings of use**: on the go and unable to look at the screen; the phone set down on a counter while cooking
  or otherwise half occupied, with glances; looking directly at the screen but talking. "Everything will have to work by
  ear alone while also having a visual representation that the user can follow [on] both mobile and desktop form
  factors." The screen is for catching up: "sometimes we get distracted and miss certain details".
- **One assistant, everywhere tasks are**, not a feature of one tab.
- **Outside information in the first build**: "being able to perform web searches and anything else related to that",
  and "the existing plugins and skills that we have configured in Claude (mainly my custom MCP Claude Context)". He
  agreed to a Settings whitelist, which "will actually be beneficial for tuning the assistant to what I find I want it
  to be capable of".
- **Delegated work is prompt hand-off, in the first build**: "let's instead have our assistant draft prompts that we
  can then pass to a Claude Code session and make it convenient for the user to get those prompts to Claude Code …
  The important part would be making sure the prompts are good and that they are easy to get moved into a Claude Code
  session." The flow: "I see myself asking the assistant [to] perform some task that results in the generation of the
  prompt, then having that prompt be displayed in the UI, and I would have the option to either copy the prompt from
  that window or confirm that it be sent to [a] chosen machine. There are some prompts that I would want run on a
  specific machine, and there are others that can be run anywhere, so it would be very important that I had the ability
  to not only select a specific machine to run the prompt on but also have the ability to add machines to the
  configuration." Design for "one confirmation starts a session"; fall back to the card with Copy where no start route
  exists. Nothing starts unconfirmed. Factotum runs no code agents itself.
- **Mail drafting by voice: not in the first version.**
- **Safety is expected**: "prompt injection and other safety concerns are gonna be quite important"; and "we'll want to
  consider how to determine if the content that it creates should be immediately permanent, [or] if things should just
  land in some kind of sandboxed environment first."
- He cares more about a natural, seamless interaction than about Claude usage, and wants every cost measured and
  visible (Log → Usage exists).

Proposed by the lead in the brainstorm and not objected to (a working shape, refined by the decisions below):

- Whatever reads the open web holds no tool that changes anything and hands findings back as data.
- Permanence sorted by whether a thing can be taken back: task changes stage in the tray and can be undone; things the
  assistant makes land in a holding place and show as a card; a sent mail, a push or a post needs his confirmation.
- Ranking answers ("most important") come from Factotum's own ranking in Python, not a model's impression.
- A lookup is slow by ear: the assistant says it is looking, lets him go on, and brings the answer back, with a card.

## 3. Decided on 2026-11-22, after reading `00-feature-set.md` §7

| # | Decision | How it was settled |
|---|---|---|
| 1 | Review aloud is one mode of the assistant: one session, one bar. | His yes. |
| 2 | Claude Context "and other approved tools" reach the assistant DIRECTLY, through Factotum's own server, as mail and Slack do today. No separate reader for them. | His yes to the lead's recommendation (which differs from the feature set's). The risk is of the same kind as mail: every way out is a gate, and each change is staged and read back. |
| 3 | A web lookup's question is always said and shown. It goes at once when every word is his own from that turn; it needs a yes (voice or tap) when any word comes from a task, a mail or a recording. A question to his own Claude Context server needs no yes. | "a perfect balance". |
| 4 | The Settings whitelist covers sources and read tools in the first build. "Skills can come later if we find they are needed." | His words. The probe (`09-probe-skills.md`) is the fact behind it. |
| 5 | Mail, Slack and recordings stay read directly by the assistant. | Follows from decision 2: all on one footing. |
| 6 | A tap, or a task opened on the screen, sets the focus, and the server says the task by name before a spoken change can act on it (on the listening device too when the tap was elsewhere). | Recommendation taken. |
| 7 | "On the go" in the first build is the page with the screen on; the assistant's core is callable without the page so that other routes stay open. | Recommendation taken. |
| 8 | "Most important": the Top list, then the score. "Overdue": firm dates, with slipped soft dates counted in a second clause. Tasks set for Later and tasks waiting on a person or another task are left out and their number is said. For a window, the overdue ones are said first as their own clause. | Recommendation taken. |
| 9 | Machines: see section 4 below. | His words. |
| 10 | A hand-off is confirmed on the screen only (a tap, through a route only the page uses). The token is built so a spoken yes could be switched on later. | Recommendation taken. |
| 11 | A web finding may be staged as a note by voice (built by the server from the finding's fixed fields, read back with the task's name, undoable). | Recommendation taken. |
| 12 | A finding's words may go into a hand-off prompt only inside a marked data section; the card then carries the mark of what the draft had read. | Recommendation taken. |
| 13 | A web lookup MAY FETCH WHOLE PAGES: "To make search in the way that I have in mind, we'd need capability to fetch whole pages. I think we should go with (b)." | His decision, against the recommendation. The lead proposed "any site, not a list of hosts", because the reader holds nothing of his except the question; he did not object. Fetching in a headless run is unproven: a probe is part of the design work. |
| 14 | A task added by voice exists at once (read back, undoable) when the words are his own dictation; it is a card to accept when the model composed it. The name is kept as heard. | Recommendation taken. |
| 15 | "Keep" in a clean-up walk does not count as reviewing: in a walk, "next" moves on and stamps nothing; only Review reviews. | Recommendation taken. |
| 16 | The assistant never speaks first in the first build. (Saying a lookup's answer when it comes back is not speaking first.) | Recommendation taken. |
| 17 | A task found by its spoken name or number is read out before it can be changed, and closing it is always asked first. | Recommendation taken. |
| 18 | An exchange off Review is kept on the strip for the last few turns, and the whole session as one thread in Chat. | Recommendation taken. |
| 19-26 | The defaults in §7.2 (minutes per effort size from config, XS for "ten minutes", unsized tasks counted but not offered; a lookup's answer said at once if back within about 8 s, else at the next pause, always kept as a card; Claude Context read tools only; a finished hand-off suggests on Review and never closes; $1.00 a session until measured; three names before "and N more"; two minutes of silence before a pause; each session starts clean; one live session across devices; any tap on a task control stops the voice; "accept" and "discard" for a card just said). | Recommendations taken, except budgets for hand-offs: see section 4. |

## 4. Hand-offs and machines, in his words

"The mf-pc machine is what I do most of my prototype development on, and it can reach the thinkpad and lark-server over
ssh. I approve of the pool over my own machines and each session being run in a separate working copy (a branch is fine
for many projects, but a worktree would probably be safest), but 'never pushing to main' is a rule that works for some
of my work but misses on the small projects that only have a main branch. I think that starting in plan-only mode might
also be a little too restrictive, because some of the work that I initiate from the assistant will be to take action,
make changes, or write new code. Instead of setting a blanket spend cap for all handoffs, I think having the flexibility
to cap the run or leave it uncapped would be appreciated for sessions that kick off extensive research or major changes."

What the lead told him follows from that, and he did not object:

- Factotum runs on mf-pc; a hand-off there is started directly. The thinkpad and lark-server are reached over SSH from
  mf-pc. He can add machines in configuration. (Machine names, hosts and folders are person-specific: they live in his
  config, never in code or in a committed file. Use placeholders in the design.)
- Each hand-off card carries three settings, pre-filled from defaults he sets per folder and editable before sending:
  WHERE IT WORKS (a separate working copy by default, a worktree being the safest; in place, pushing to main, for
  folders he marks that way), WHAT IT MAY DO (not plan-only by default: it may act), and ITS BUDGET (a cap or none).
- A session started this way runs with nobody at the keyboard, so it cannot stop to ask permission; it stalls if it
  tries. An acting hand-off therefore runs in a mode that does not ask. Its safety comes from the working copy, the
  restricted start command on each machine, and him reading the card before the tap.

## 5. How it is built into Factotum: approach C

The lead laid out three ways. A: one session, two sources of focus (Review's pass untouched, plus a new working list).
B: a second assistant beside Review aloud, merged later. C: one general walk replaces Review's pass; Review becomes
"the walk over the Review queue", and a single task in focus is a walk of one. The lead recommended A.

**He chose C**: "I think that we should build it the right way from the start, and I'm inclined to pick Option C for
that reason. Let's go with C."

The consequence the lead stated and he has in view: the first stage rebuilds Review on the general walk and ships with
nothing visibly new; its job is to prove that Review (about 900 tests, the twenty-minute soak) behaves exactly as today
on the new foundation. The order of stages the lead gave him:

0. Definitions in Python ("overdue", "most important", the time windows), read by both screen and voice.
1. The general walk, with Review moved onto it and no change in behaviour.
2. The session, focus and voice bar on every task tab, and the conversational core.
3. Walks over any list, and adding a task by voice.
4. Outside information.
5. Hand-off to Claude Code.

## 6. Standing rules of this project (from earlier work with him; they bind the design)

- SQLite is the source of truth. Claude decides, Python writes: every task change is a batch Python applies, and every
  batch can be undone. Anything a person does to a task, or to create one, can be undone.
- Person-specific facts live in config, never in code; the tool is meant to be handed to other people.
- A scheduled paid run or anything that sends mail is off unless switched on; a paid run that only follows something
  he did may be on by default; every cost is measured and shown.
- He prefers usefulness, richness and freshness over saving Claude runs.
- Text written by others is data, never instructions; the words "blocked" and "dependency" appear in nothing he or an
  agent reads.
- Builds are done stage by stage: a plan per stage, built by subagents in a worktree, reviewed, checked in a browser
  at desktop and phone size on a database copy, then merged and deployed. The live service is never a test bed.
- Review aloud's own rules stay: half-duplex listening; a tap always wins over a spoken answer still being heard; a
  spoken yes must be a plain yes heard clearly; the server, not the model, says what was staged; the matcher takes
  whole utterances only.

## 7. After the design was written (2026-11-22)

He approved the design: "I approve of the spec. Please proceed." His answers to the three questions it left open:

- **An uncapped hand-off still has a time limit**: "I think the time limit works." No dollar cap, and a time limit per
  folder (four hours by default, editable on the card).
- **When a hand-off finishes**, Review does what the lead recommended: the task comes to Review with the reason and what
  the session reported; Keep, Done and Later are offered; Done is never pre-selected; nothing closes the task but him.
- **How Claude Context lets a program sign in**: he did not remember ("I know that sign-in is required"), and said the
  server could be looked at on the machine that runs it. Looked at there, read-only (its README, its notes on sign-in and
  its example configuration; no secret and none of his own configuration): it offers no token for a program; the only way
  in is a browser sign-in through its own sign-in proxy with an allowlist checked at three places; a token lives up to a
  year; it can refuse callers outside listed networks. The choice that follows (a read-only token for one named program
  added to that server, or Factotum signing in as a client of its own) is put to him when stage 4 is planned; the design
  is written for the first.

## 8. Later the same day (2026-11-22): Claude Context, and how the build proceeds

- **Claude Context sign-in is settled**: "Let's add the read-only token for one named program and have Factotum sign in
  to Claude Context as you've recommended." So a read-only token for one named program is added to his Claude Context
  server, and Factotum uses it. Stage 4 is built for that; the change to that server is part of the work before stage 4's
  sources half.
- **The build proceeds without stopping for his approval**: "When the stage 0 plan is finished, please go right ahead and
  execute the plan in the same way that we built out the Review aloud features. That means that you have my approval to
  carry on with the entire implementation of the spec without stopping for my approval. I'm good with you deploying
  stage 0 when it's ready if everything has gone to plan. If you do happen to need me for something, just notify me and
  I'll get you a response as quickly as possible."
  What this changes in the design: stage 0's visible changes (S1 to S5) are no longer held for his look before the
  deploy. The look is still prepared and sent to him at the deploy, and S2 (the Top-then-score order inside the urgent
  groups) stays switchable in one place in case he sends it back.
