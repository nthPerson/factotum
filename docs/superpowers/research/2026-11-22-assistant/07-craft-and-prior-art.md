# Track 7: craft and prior art for a spoken assistant

Research, 2026-11-22. Read-only. No paid probe ($0). Every claim is marked **VERIFIED** (I read it in the source or the code),
**INFERRED** (my reasoning from what I read) or **UNKNOWN**. Web pages were read through a summarising fetch unless I say I
read the extracted text; quotes from the Horvitz, Amershi and Haas papers are from the PDF text itself.

Terms used once and then freely: **turn** (one person speaking until the other may speak); **in focus** (the one task the
next "done" or "move it" would act on); **read-back** (the app saying what it understood or staged); **barge-in** (the listener
cutting into the app's speech); **earcon** (a short sound that means something, such as "your turn").

## 1. What I looked at

- Review aloud's design (`docs/superpowers/specs/2026-11-20-review-aloud-design.md` §1-§8), the spoken Review design's skill
  rules and sample dialogue (`docs/superpowers/specs/2026-11-19-spoken-review-design.md` §7.7, §8), `prompts/aloud.md`, and the
  bar's code (`factotum/web/app.js:4062-4113`, `ALOUD_WORD` at `app.js:81`). VERIFIED.
- Makers' guidelines: Google's Assistant conversation design pages (confirmations, errors, "learn about conversation",
  "scale your design"; the site says Conversational Actions were deprecated on 2023-06-13, the guidance is still published),
  Amazon's Alexa design guide (lists, be brief / one-breath test, multimodal, APL SpeakList), Apple's Siri caption settings.
- Research: Horvitz 1999 (mixed-initiative principles), Amershi et al. 2019 (18 human-AI guidelines), Clark and Brennan 1991
  (grounding), Stivers et al. 2009 and Levinson and Torreira 2015 (turn timing), Cowan 2001 (short-term memory), Commarford et
  al. 2008 (spoken menus), NN/g 2018 (assistant usability), Luger and Sellen 2016, Myers et al. 2018, Porcheron et al. 2018,
  Ammari et al. 2019, Cho et al. 2019, Long and Chilton 2023 (non-use), Haas et al. 2022 ("Keep it short"), Maslych et al. 2025
  (delays and fillers), Morrison, Iqbal and Horvitz 2024 (AI reminders), Hahn, Iqbal and Teevan 2019 (micro-moments).
- Accessibility: MDN on live regions, WCAG 2.2 SC 4.1.3 (status messages). Glance limits: NHTSA's 2013 guidelines.
- Human assistants: O*NET's task list for executive assistants.

## 2. Findings, most important first

**F1. The lead's "item in front" observation is what the literature calls grounding and shared short-term memory, and it is
the central design problem.** Clark and Brennan define the goal of conversation as mutual belief that each side understood
"well enough for current purposes" (VERIFIED, abstract-level). Horvitz's factor 11 asks systems to keep "a memory of recent
interactions" and allow "efficient and natural references to objects ... included in 'shared' short-term experiences"; factor 8
prefers "'doing less' but doing it correctly under uncertainty" (VERIFIED, PDF text). Amershi G12 says the same ("Remember recent
interactions"), G10 "Scope services when in doubt" (VERIFIED). NN/g saw this fail in practice: a follow-up about "the
second-to-last" of a spoken list failed because the list had no visible order, and users could not get back to a list once they
left it (VERIFIED). So: outside Review, every reference ("it", "that one", "the second") must bind to something both sides can
see or just heard, and the binding must be said back by name (INFERRED).

**F2. Confirm by how hard a thing is to take back, which is exactly the owner's permanence rule.** Google: implicit
confirmation of parameters and of completed actions is common; explicit confirmation is "rare", for actions "hard to undo,
such as deleting user data or completing a transaction" and for parameters where misunderstanding is costly, such as "messages
sent on the user's behalf" (VERIFIED). Giangola's essay adds that explicit questions make a dialog feel slow when numerous
(VERIFIED via search summary). Mapping (INFERRED): a staged tray change gets an implicit read-back that names the task; a prompt
sent to another machine is a message sent on his behalf and needs explicit confirmation; a web lookup needs none.

**F3. Spoken lists must be short; the screen carries the rest.** Alexa: "up to 5 distinctive, one-word list items"; listeners
have "about 8 seconds" to understand, decide and answer; "Paginate long lists ... verbally & visually"; with a screen "you do not
need to read as much of, or even any of, the list" (VERIFIED). Google's own example speaks 6 of 17 items and shows all, saying
"Don't rattle out the full list" and "Encourage the user to look at the list" (VERIFIED). Cowan puts short-term capacity at
about four chunks (VERIFIED, abstract). Task names are not one-word items, so three is the safe spoken page (INFERRED).
Commarford et al. found broad, flat spoken menus beat deep nested ones, more so for people with low working memory (VERIFIED,
abstract): page through one flat list, never make the listener climb a tree (INFERRED).

**F4. Short answers win, and the screen must say what was heard and what was said.** Alexa's one-breath test: if you need a
breath, shorten it (VERIFIED). Haas et al. (CHI 2022, n=72): short keyword-style answers were "perceived similarly useful and
likable while being perceived as more efficient, especially for commands", and they argue assistants "should be customizable"
(VERIFIED, PDF text). NN/g: answers were "too chatty", lists too long to remember, no way to repeat (VERIFIED). Apple ships two
separate switches, "Always Show Speech" (what Siri heard) and "Always Show Siri Captions" (what Siri said) (VERIFIED via Apple's
user guide as summarised). Google: the display prompt is a condensed version of the spoken one, "Avoid redundancy", and "Don't
rely on spoken prompts alone" in case the device is muted (VERIFIED).

**F5. A highlight on the thing being read is an established pattern.** Alexa's APL `SpeakList` scrolls each list item into
view and sets its `karaoke` state while it is spoken, with a minimum dwell time so short items do not flash past (VERIFIED).
Today the aloud bar shows one line: the state word, and either the clip text, "Heard “…”" or Claude's status
(`app.js:4062-4097`, VERIFIED); it is drawn only on Review (`ui.tab === 'review'`, `app.js:4103`, VERIFIED), keeps no history of
the turns, and on a phone shows "a dozen characters" (comment at `app.js:4091`, VERIFIED). Claude's replies are kept on the card's
conversation ("Said aloud"). There is nothing to catch up from at a glance once the voice has moved on (INFERRED).

**F6. Glances are short.** NHTSA's (voluntary, in-car) criterion is single glances averaging 2 s or less, 12 s total per task
(VERIFIED). The counter and on-the-go settings are not driving, but the number is a fair budget for "a glance": the strip must
answer "what is in focus, what did it just say, is it my turn" in one look (INFERRED).

**F7. Timing.** Human turn gaps average around 200 ms (Levinson and Torreira, VERIFIED via summary) and people avoid both overlap
and silence across ten languages (Stivers et al., VERIFIED abstract). For LLM agents, "latency above 4 seconds degrades quality
of experience" and "natural conversational fillers improve perceived response time, especially in high-delay conditions"
(Maslych et al., CUI 2025, VERIFIED abstract); the summary I read says processing icons and sound effects did not help
(INFERRED from the summary, not read in the paper). A filler on every turn "gets unnatural quickly" (arXiv 2404.16053, VERIFIED
via search summary). Review aloud plays a short sound and forbids the model's "Let me check…" (`prompts/aloud.md`, VERIFIED).
Web search and hand-off will be the slowest turns the app has had (INFERRED).

**F8. Recovery from not understanding.** Google: first reprompt is short and "Do not repeat the original prompt verbatim"; the
second adds "options, examples, or visual information"; stop after two; for silence "assume that the user hasn't heard the
question" (VERIFIED). Myers et al.: recognition errors were the most common obstacle, but other obstacles frustrated more, and
people guessed rather than used visual aids (VERIFIED abstract). Long and Chilton list poor discoverability and a misleading
mental model among the causes of non-use (VERIFIED via search summary).

**F9. Turn ends must be unmistakable.** Google: "give clear signals when it's the user's turn", "asking a question", "only a
single question at a time" (VERIFIED). NN/g saw assistants cut users off mid-pause ("Alexa, that's rude!", VERIFIED). Review
aloud already has state words ("Your turn", "Listening…", "Yes or no?") and tuned end-of-speech pauses (VERIFIED, `app.js:81`).

**F10. Why people stop.** Assistants work only for "very limited, simple queries" (NN/g, VERIFIED); expectations outrun
capability (Luger and Sellen, VERIFIED abstract); home use narrows to music, search and devices (Ammari et al., VERIFIED
abstract); use fades as novelty goes (Cho et al., DIS 2019, VERIFIED abstract). Users did not trust a "top" answer with no
reason given (NN/g, VERIFIED). Amershi G11: "Make clear why the system did what it did" (VERIFIED).

**F11. What assistants are actually useful for in tasks.** Human executive assistants manage schedules, sort incoming mail,
"read and analyze incoming memos ... to determine their significance", prepare agendas and research (O*NET, VERIFIED). In the one
field study of AI task reminders I found (Morrison, Iqbal and Horvitz, CSCW 2024) people valued being reminded of what they had
forgotten and of follow-ups; the top complaints were inaccurate reminders and reminders for things already done; people forget
small, low-importance tasks more than urgent ones; they wanted a place to park tasks without deciding when (VERIFIED via
summary). Short spare moments can be used for small pieces of work (Hahn, Iqbal and Teevan, CHI 2019, VERIFIED via summary).

**F12. Live regions can double the voice.** MDN: use `polite` normally, `assertive` only for critical updates; register the region
before content changes (VERIFIED). WCAG 4.1.3 requires status messages to be announced without moving focus (VERIFIED). A screen
reader user would hear the app's voice and the screen reader read the same caption (INFERRED). The bar already keeps the clip
text out of any live region (`aria-hidden`, `app.js:4097`, VERIFIED).

## 3. Features this track says are required

| name | what it is | asks / situations | status | size | risk |
|---|---|---|---|---|---|
| Focus with read-back | One task is in focus at a time; it is named aloud and highlighted on screen; every change says the task's name back | "move it to Friday", "done", step-through cleanup; all three settings | tied to Review (the item in front) | L | A wrong binding closes the wrong task; must be shown and named every time |
| Numbered spoken list | Count, then at most three names, then "and N more"; the same list numbered on screen in the same order; "the second" refers to it | "what do I need done this week", "DiCE Lab" | new | M | Ordinals drifting when the list changes under him |
| Ranked answer with its reason | "Most important" comes from Factotum's scoring, said with one Python-built reason | "most important thing", "top overdue" | ranking exists (`relations.scored`); spoken answer new | M | Two orders exist (score and Today's page order); which one is "the" answer |
| Time-window finder | Python filters open tasks by effort and score for a stated number of minutes | "I've got 10 minutes" | effort sizes exist (`efforts: [XS, S, M, L]`, example YAML line 60); finder new | S | Minutes do not map to effort sizes without his rule |
| Step through any set | Review's pass, decisions and tray over a list he names, not only the Review queue | "clean up my tasks", "step through the DiCE Lab ones" | tied to Review | L | Second copy of the pass if not reused |
| Conversation strip | A small panel on every task tab: what was heard, what was said (short), the task chips it named, the one in focus highlighted, kept after the voice moves on | counter glances, desk, catching up | partial (one line, Review only) | M | Clutter on a 390 px screen; must stay one glance |
| Highlight while reading | The row or card being read is scrolled into view and marked until the next | lists, step-through | new | S | Scrolling under his thumb |
| Turn signal | Every turn ends on one question or on nothing pending; the strip says "Your turn"; optional earcon | all, most of all on the go | exists on Review | S | Earcon fatigue |
| Wait line | For a slow turn (web, hand-off), one short server-built line names what is being fetched; nothing for fast turns | web search, prompt drafting | partial (status on screen) | S | Becomes a filler on every turn |
| Graded recovery | Not understood: short varied reprompt, then examples on screen and aloud, then go quiet | all | partial ("I heard …, which isn't an answer here") | S | Pestering |
| Repeat and where-were-we | "Say that again", "where were we", "what's in focus" | interruptions, on the go | exists on Review (`repeat`) | S | None |
| What I can do | A spoken and shown answer to "what can you do", built from the whitelist in Settings | first weeks; discoverability | new | S | Out of date when the whitelist changes |
| Confirmation by permanence | Implicit read-back for tray changes; explicit yes plus the full text on screen for a hand-off; none for read-only lookups | all writes; hand-off | partial (Review rules) | M | Explicit yes by ear for text he cannot see |
| Sourced outside answers | A web answer names its source aloud in a few words; the link stays on the strip | web search, Claude Context | new | S | Saying a stranger's site name as if trusted |
| Brief by voice | "What's on today" reads the day's due and firm items, then waits | daily brief, on the go | brief and Today summary exist (mail, page) | S | Reading a long brief |
| Waiting-on check | "Who am I waiting on" lists tasks waiting on people, oldest first | chasing | data and tool exist (`waiting_tasks`) | S | None new |
| What's next | The next calendar event and the open tasks linked to it | preparing | calendar tool exists | M | Calendar names said wrongly by the voice |
| Short or full replies | A per-device choice between keyword replies and sentences | all | new | S | Another switch |

Marked for a first build (INFERRED, with why):

| candidate | first build | why |
|---|---|---|
| Focus with read-back | must | Without it "done" can land on the wrong task (F1) |
| Numbered spoken list, highlight | must | Four of his seven asks return lists (F3, F5) |
| Ranked answer with reason | must | His first ask; trust needs the reason (F10) |
| Time-window finder | must | His fourth ask; cheap in Python |
| Step through any set | must | His fifth ask; Review already does it |
| Conversation strip | must | He asked for a visual catch-up (F4-F6) |
| Turn signal, graded recovery, repeat | must | Without them by-ear use fails (F8, F9) |
| Confirmation by permanence, sourced answers | must | His safety shape and web ask (F2) |
| Wait line | should | Web turns will be slow (F7) |
| Brief by voice, waiting-on check | should | What human assistants do (F11); data exists |
| What I can do | should | Discoverability is a known cause of non-use (F8) |
| What's next | could | Useful, but calendar text is strangers' words |
| Short or full replies | could | Evidence favours short (F4); one default may do |
| The assistant speaking first, unprompted | leave out | Inaccurate reminders were the top complaint (F11); Horvitz factor 3 warns on timing |
| Protecting time by writing to the calendar | leave out | Leaves the machine; not asked |

Anti-patterns and the rule that prevents each:

| what maddens | rule | already in Review aloud? |
|---|---|---|
| Talking too much | One breath; at most three sentences; detail on the strip | yes (`MAX_SPOKEN` 3) |
| Reading whole lists | Count, three, "more" (F3) | no |
| Asking too often | Ask only for what cannot be taken back (F2) | yes for Review |
| False triggers | No wake word; half-duplex; whole utterances; echo guard | yes |
| Confident wrong answers | Rankings from Python with a reason; outside facts with a source; the server says what was staged | partly |
| No way to see what was understood | "Heard …" plus the task in focus on the strip | partly (Review only) |
| Same reprompt word for word | Vary, then add examples, then stop (F8) | no |
| Filler on every turn | Only on slow turns (F7) | n/a |
| Cutting him off mid-pause | Tuned end-of-speech pauses | yes |
| Losing the place after an interruption | Focus and list survive; "where were we" | partly |
| A "top" answer with no reason | Say why in one clause (F10) | n/a |
| Screen reader reading the voice's words again | Spoken text never in a live region | yes |

## 4. Options where there is a real choice

1. **How a task comes into focus outside Review.** (a) Only by the app naming it (a list he hears, then "the second"); (b) also by
   his naming it in words ("the slides one"), matched by Python's search; (c) also by tapping a row. Trade-off: (a) is safest and
   slowest; (b) is natural but a search can match two tasks, so it must read the name back and ask when unsure (Horvitz factor 5);
   (c) costs nothing and works at the desk. **I would pick all three, with (b) always said back by name and refused when two
   match closely.**
2. **Saying yes to a hand-off by ear.** (a) A spoken yes after a spoken summary; (b) a tap only, with the full prompt on screen.
   Google puts messages sent on the user's behalf among the rare explicit cases (F2), and on the go he cannot read the prompt.
   **I would pick (b), with (a) only if he decides otherwise (question 3).** Nothing starts unconfirmed either way.
3. **What the strip keeps.** (a) Only the current turn; (b) the last few turns with their task chips; (c) the whole session.
   **I would pick (b)**: enough to catch up in one glance (F6), little enough for 390 px.
4. **Waits.** (a) A sound only (today); (b) a short spoken line from the server for slow turns. The 2025 study favours natural
   words over sounds for long delays (F7). **I would pick (b) for turns that call an outside source, (a) otherwise.**

## 5. Open questions only the owner can answer

1. How many names should be read before "and N more": three, or fewer?
2. For "I've got 10 minutes", which effort sizes fit: XS only, or XS and S? And longer windows?
3. May a prompt hand-off ever be sent on a spoken yes alone, when you cannot see its text?
4. Should a web answer name its source aloud every time, or only on the screen?
5. When an answer arrives after you have moved on, should it be said later, or only shown on the strip?
6. Short keyword replies or full sentences by default?
7. "Most important": Factotum's score order, or the order Today's page shows (which moves tasks that free a firm-dated one)?
8. Should the assistant ever speak first, for example a one-line brief when a session starts?
9. On the counter, is a tap acceptable to stop it mid-sentence, given that it does not hear you while it speaks?

## 6. What I could not verify

- The Alexa guide pages carry no date I saw; Google's guidance is deprecated with its platform (2023) though still published.
- Stivers et al.: only the abstract; the 200 ms figure is from Levinson and Torreira via a summary.
- Maslych et al.: that sound effects and icons did not help is from a summary, not the paper.
- "Speechworthy" (EMNLP 2024): only the abstract; the claim that users dislike long spoken LLM answers came from a snippet.
- Apple's caption settings and the Morrison et al. findings were read through a summarising fetch.
- Caption reading rates (the BBC subtitle guidelines) could not be fetched.
- Whether the half-duplex limit makes stopping by voice impractical on a counter: UNKNOWN without a test on his phone.
- No product's exact way of keeping a spoken focus outside a fixed queue is documented that I found: UNKNOWN.

## Sources

- Google, Confirmations: https://developers.google.com/assistant/conversation-design/confirmations
- Google, Errors: https://developers.google.com/assistant/conversation-design/errors
- Google, Learn about conversation: https://developers.google.com/assistant/conversation-design/learn-about-conversation
- Google, Scale your design: https://developers.google.com/assistant/conversation-design/scale-your-design
- Giangola, You can say that again: https://medium.com/google-design/you-can-say-that-again-the-role-of-repetition-in-conversation-design-55937ef0f0ba
- Alexa, Lists: https://developer.amazon.com/en-US/alexa/alexa-haus/patterns-and-components/patterns-lists
- Alexa, One-breath test: https://developer.amazon.com/blogs/alexa/post/531ffdd7-acf3-43ca-9831-9c375b08afe0/things-every-alexa-skill-should-do-pass-the-one-breath-test
- Alexa, Multimodal: https://developer.amazon.com/en-US/alexa/alexa-haus/multimodal-introduction
- Alexa APL SpeakList: https://developer.amazon.com/en-US/docs/alexa/alexa-presentation-language/apl-speak-list-command.html
- Apple iPhone User Guide, Siri responses: https://support.apple.com/en-asia/guide/iphone/iphc28624b81/15.0/ios
- Horvitz 1999: https://www.erichorvitz.com/chi99horvitz.pdf
- Amershi et al. 2019: https://www.microsoft.com/en-us/research/wp-content/uploads/2019/01/Guidelines-for-Human-AI-Interaction-camera-ready.pdf
- Clark and Brennan 1991: https://web.stanford.edu/~clark/1990s/Clark,%20H.H.%20_%20Brennan,%20S.E.%20_Grounding%20in%20communication_%201991.pdf
- Stivers et al. 2009: https://pubmed.ncbi.nlm.nih.gov/19553212/
- Levinson and Torreira 2015: https://pmc.ncbi.nlm.nih.gov/articles/PMC4464110
- Cowan 2001: https://pubmed.ncbi.nlm.nih.gov/11515286/
- Commarford et al. 2008: https://stars.library.ucf.edu/facultybib2000/233
- NN/g, Intelligent assistant usability: https://www.nngroup.com/articles/intelligent-assistant-usability/
- NN/g, Poor usability, high adoption: https://www.nngroup.com/articles/intelligent-assistants-poor-usability-high-adoption/
- Luger and Sellen 2016: https://www.microsoft.com/en-us/research/?p=285179
- Myers et al. 2018: https://doi.org/10.1145/3173574.3173580
- Porcheron et al. 2018: https://eprints.nottingham.ac.uk/49153
- Ammari et al. 2019: https://www.doi.org/10.1145/3311956
- Cho et al. 2019: https://researchr.org/publication/ChoLL19
- Long and Chilton 2023: https://arxiv.org/abs/2306.05741
- Haas et al. 2022: https://www.uni-ulm.de/fileadmin/website_uni_ulm/iui.inst.100/1-hci/hci-paper/2022/CHI2022_Keep_it_short.pdf
- Maslych et al. 2025: https://arxiv.org/abs/2507.22352
- Human latency turns: https://arxiv.org/abs/2404.16053
- Speechworthy 2024: https://arxiv.org/abs/2409.14672
- Morrison, Iqbal, Horvitz 2024: https://arxiv.org/html/2403.01365v1
- Microproductivity: https://www.microsoft.com/en-us/research/project/microtasks-and-microproductivity/
- MDN live regions: https://developer.mozilla.org/en-US/docs/Web/Accessibility/ARIA/Guides/Live_regions
- WCAG 2.2 SC 4.1.3: https://www.w3.org/WAI/WCAG22/Understanding/status-messages.html
- NHTSA distraction guidelines: https://www.transportation.gov/briefing-room/us-dot-releases-guidelines-minimize-vehicle-distractions
- O*NET 43-6011.00: https://www.onetonline.org/link/summary/43-6011.00
