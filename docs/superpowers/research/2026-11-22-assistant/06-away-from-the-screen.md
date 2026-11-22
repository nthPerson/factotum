# Track 6: away from the screen

Research for the general assistant, 2026-11-22. Read-only; no code changed, no paid run, no `claude` started.
Marks: **[V]** verified (read or run, with a source), **[I]** inferred, **[U]** unknown.
Terms used once and then plainly: the *page* is Factotum's web app; the *installed app* is that page added to the
iPhone's Home Screen (it runs as a "standalone" web app); the *connector* is Factotum's MCP server that the Claude
app reaches over the internet; a *shortcut* is an Apple Shortcuts recipe that Siri can run; a *native shell* is a
small iPhone app of our own that shows the page inside Apple's web view (WKWebView) and adds what a web page lacks.

## 1. What I looked at

- Project research: `docs/superpowers/research/2026-11-19-voice-review/04-browser-voice.md` (§0, §3.1, §4, §5);
  `docs/superpowers/research/2026-11-19-voice-review-findings.md` §7 way C and §12 (the owner's phone test,
  iPhone 12 Pro, iOS 27.2.1); `docs/superpowers/specs/2026-11-20-review-aloud-design.md` §1-§3 and appendix A (the
  card probe); `docs/superpowers/specs/2026-11-19-spoken-review-design.md` §3 and §7.8; `docs/SETUP.md` §23 "On the
  phone" and its checklist (the same items as `factotum/web/aloud-field.html`).
- Code: `factotum/web/app.js` (`ALOUD_MEDIA` line 95, `aloudWake` 2837, `aloudHidden` 3320, `aloudMicLetGo` 3511,
  `aloudMediaKeys` 3537, `aloudMediaAction` 3563, `aloudSessionType` 3579); `factotum/mcp_server.py` (the connector's
  tools: `tasks_query` 299, `tasks_search` 347, `task_get` 395, `stage_changes` 1170, the `review_*` tools 1517-1552);
  `skills/` (factotum-planner, factotum-review).
- The web, generic queries only (URLs in §6 and inline).

## 2. Findings, most important first

**2.1 The installed app cannot be used with the phone locked or in a pocket with the screen off. It is a
foreground-only tool.** [V] The page itself pauses the session the moment it is hidden (`app.js:3320`,
`aloudHidden` → `aloudPause('hidden')`), and every media key is ignored on a hidden page (`app.js:3564`). Below
the page, the platform agrees: WebKit's bug tracker has users reporting that installed web apps lose the microphone
when backgrounded or when the screen locks, while Safari itself keeps it (bug 239602, comment 3, 2023; bug 226620,
comment 4, 2024), with no engineer reply on either [V, user reports]. The project's research found no background
microphone for web pages on iOS [D in 04-browser-voice §5.2]. The owner's own test showed a *short* lock (14 s) or app
switch (8 s) did not kill the microphone track in a browser tab [V, findings §12]; longer absences were never tried.
So for "on the go" the page route means: screen on, phone out (a mount, a hand, a shirt pocket at best).

**2.2 A native shell is the only route found that can keep Factotum's own ear and voice running with the screen
off on an iPhone.** [V, with one caveat] In a WKWebView inside an app that declares the `audio` background mode, the
microphone keeps working in the background and with the screen off: reported on iOS 17.5.1 (WebKit bug 233419,
comment 4, 2024-08-13), and WebKit's engineer closed both 233419 and 226620 on that basis ("UIMode is now supported",
2024-10-04; muting happens when the background modes lack "audio") [V]. A 2023 forum report on iOS 15/16 says the
opposite even with the mode set (Apple forum thread 727009) [V]. Nothing found for iOS 26 or 27 [U]. A native shell
can also offer Siri an "Ask Factotum" phrase through App Intents [I], which a web page cannot. Cost: an Apple developer
account (about $99 a year [I]; a free account's builds expire after 7 days, 3 apps per device [V, Apple's membership
page]) and a Mac with Xcode or a cloud build service [I].

**2.3 The Claude app's voice mode already reaches Factotum and is the cheapest route to "phone in pocket" — but its
lock-screen behaviour is undocumented and it is a model in the middle.** [V] The owner tested it: a read tool and
`stage_changes` were called in voice mode with no tap (findings §12), and Review by voice was built on it (stage 3,
`review_mcp.py`, `skills/factotum-review`). Today the connector already offers `tasks_query` (rows with `score` and
`why_now`), `tasks_search`, `task_get`, `waiting_tasks`, mail, calendar and Slack reads, and `stage_changes`
(`mcp_server.py:299-476, 1170`) [V], so "what's due this week" and "what should I do for project X" may already work
there through the factotum-planner skill [I, not tried]. Limits: Anthropic's help page does not say whether voice mode
continues with the phone locked [V, support.claude.com/en/articles/11101966, fetched 2026-11-22]; voice counts against
the plan's usage limits [V, same page]; the model rephrases, so the rule "Python builds every sentence" holds only as
far as a prompt holds it (spoken-review design §3 C) [V]; and the owner's verdict was that it "speaks well", but a tap
on Factotum's screen is not heard until Claude's next turn (review-aloud design §1) [V]. Claude also runs on CarPlay
since September 2026, opened from the CarPlay screen, no wake word (MacRumors, 2026-09-04) [V]; whether connectors work
there is [U].

**2.4 A card inside the Claude app exists and acts without a model turn, but cannot make Claude speak.** [V, the
card probe of 2026-11-20, review-aloud design appendix A] The app drew Factotum's card inline during voice mode; a button
reached Factotum in 527 ms; but asking Claude to speak needs an Allow each time. Useful for showing a prompt hand-off
or a focused task while talking; no help with the phone in a pocket.

**2.5 Siri and Shortcuts are a real one-question-at-a-time way in, with an unanswered lock question.** [V/U] Siri runs
shortcuts on the iPhone, HomePod and Apple Watch and "tells you the result"; "when your device is locked and you run a
shortcut that opens an app, Siri asks to unlock your device" [V, support.apple.com/guide/shortcuts/apd07c25bb38].
Whether a shortcut that only dictates, posts to a web address and speaks the answer runs while locked: forum reports
conflict [U]. To reach Factotum a shortcut needs a credential in a header, because it cannot do the Cloudflare Access
sign-in; Access offers service tokens sent as `CF-Access-Client-Id` / `CF-Access-Client-Secret` [V,
developers.cloudflare.com/cloudflare-one/access-controls/service-credentials/service-tokens/]. That is a new door into
the server and needs its own allowlist. Claude's own "Ask Claude" App Intent works from Siri and Shortcuts without
opening the app (iOS 18+) [V, support.claude.com/en/articles/10263469, dated 2026-07-09]; whether it can use connectors
is not said [U]. Each shortcut run is one exchange; a conversation ("let's step through them") does not fit [I].

**2.6 Earbud presses reach the page only while the microphone is closed.** [V] With the microphone open iOS showed
"Cannot Control Mic with AirPods Pro" and no press arrived; with it closed, one, two and three presses arrived as
play/pause, next, previous (findings §12). Review aloud's "Earbud press interrupts" switch is built on that: it stops
the microphone before each clip (`aloudMicLetGo`), answers `play`, `pause`, `stop`, `nexttrack`, `previoustrack`
(`ALOUD_MEDIA`), maps them to stop-and-listen, Next (Review's `]` key), and read again (`aloudMediaAction`), and only
on the Review tab with the page shown (`app.js:3564`) [V]. It is off by default and unproven on the owner's phone
(checklist items 8, 8b) [V]. Each release and reopen of the microphone costs a Bluetooth profile switch, about a second
[R in 04-browser-voice §5.4].

**2.7 Android is easier for media keys but not for background listening.** [I/U] No source found that a Chrome-installed
web app keeps the microphone with the screen off; a native Android app needs a foreground service [I]. The owner uses
an iPhone; this matters for "handed to other people".

**2.8 A call-in number works anywhere but sends his voice through a phone company.** [V prices] Twilio: inbound
$0.0085/min, a number $1.15/month, speech recognition $0.02 per use or a relay at $0.07/min
(twilio.com/en-us/voice/pricing/us, fetched 2026-11-22). It needs a public webhook outside Access [I]. Not recommended
for this owner (privacy), listed for completeness.

### Routes compared

| Route | By ear alone | Phone in pocket / locked | Effort | Limits | Cost per use | Privacy |
|---|---|---|---|---|---|---|
| 1. The page, screen on (mount, counter) | Yes, once the assistant speaks its own state [I] | No: pauses when hidden [V] | Already built for Review; extend | Wake lock; a tap to resume after any lock [V]; pocket touches with screen on [I] | Local ear and voice free; sentences cents [V Usage] | Audio stays on his machine [V] |
| 2. Claude app voice + connector | Yes [V] | Not documented [U]; CarPlay yes [V] | Low: tools exist; a general skill and tools [I] | Model rephrases; taps not heard until next turn [V]; plan limits [V] | Plan usage [V] | Audio to Anthropic [I] |
| 2b. Card in the Claude app | No (visual) | No | Medium (probe code in `6135d50`) | Cannot make Claude speak [V] | Free per press [V] | — |
| 3. Native shell (WKWebView + background audio) | Yes | Likely yes [V iOS 17; U iOS 26/27] | Large: an iOS project, signing, a Mac | $99/yr [I]; App Store review if published [I] | As route 1 | As route 1 |
| 4. Siri / Shortcuts ("ask Factotum …") | Yes, one exchange per call [V] | Maybe [U] | Small-medium: an endpoint, a token door, a shared shortcut | No conversation; Siri's dictation [I] | One Claude run per ask [I] | Speech to Apple's dictation [I] |
| 5a. Apple Watch | Via Siri shortcuts [V] | Yes, the phone can stay locked [I] | Same as 4 | Same as 4 | Same as 4 | Same as 4 |
| 5b. Car | Claude app on CarPlay [V]; Siri shortcut [I] | Yes for CarPlay [V] | None / as 4 | Connectors in CarPlay [U] | Plan usage | Anthropic |
| 5c. Call-in number | Yes | Yes | Medium | Public webhook | ~$0.01-0.08/min [V] | Third party hears everything |

## 3. Features this track says are required

| Name | What it is | Asks / situations | Status | Size | Risk |
|---|---|---|---|---|---|
| Ear-first state words | Every state change the screen shows (listening, thinking, what is in focus, what was staged) is also said, short | All three settings; "read me the top overdue item" | exists but tied to Review (`ALOUD_WORD`, `turns.SAID`) | M | Chatty if overdone |
| Glance view | One line that shows what is being said now and the item in focus, on phone and desktop | Counter and desk settings | exists but tied to Review (the aloud bar) | M | Bar crowding on a phone |
| Screen kept on + pause on hide + one-tap resume that re-reads the focus | The page route's survival rules, outside Review | Counter, mount | exists but tied to Review (`aloudWake`, `aloudHidden`) | S | None new |
| "Where were we" | After any pause, the server says the focus and the last thing staged | Every interruption (call, lock, Siri) | new (Review has re-read only) | S | Needs server-held focus (another track) |
| Earbud controls for the assistant | Press = stop and listen; next / previous walk a spoken list; works on any tab | On the go with earbuds | exists but tied to Review (`ALOUD_MEDIA`, `aloudMediaAction` returns off Review) | S | Unproven on his phone (checklist 8) |
| An assistant core callable without the page | One server entry: text in, speakable sentences and staged rows out, with the focus held on the server | Lets routes 2, 4, 3 reuse it | new | M | Must keep "Claude decides, Python writes" |
| General assistant tools on the connector | The same focus-and-stage tools for the Claude app, with server-built sentences | Pocket use via Claude app; CarPlay | new (Review-only today: `review_*`) | M | Model rephrases; prompt-level only |
| Spoken confirmation for things that leave the machine | For a prompt hand-off: a short spoken summary, the machine's name, a yes; full text on a card | "send it to the desk machine" while walking | new | M | Sending what he has not read |
| A token door for shortcuts | A narrow, separately allowed endpoint behind an Access service token | Route 4, Watch, Siri in the car | new | M | New way into the server |
| Native shell | iPhone app wrapping the page with background audio and a Siri phrase | Phone in pocket, locked | new | L | iOS behaviour unverified on 26/27; upkeep |

## 4. Options with a real choice

**A. What "on the go" means in the first build.**
(1) Page only, screen on; (2) page plus the Claude app route; (3) page plus a native shell.
(1) is cheap and proven but never works in a pocket. (2) adds pocket use (if the Claude app keeps talking when
locked) at the price of a rephrasing model and plan usage. (3) gives Factotum's own voice in a pocket at the price of
an iOS project. **I would pick (1) plus the "assistant core callable without the page" in the first build, and add the
Claude app's general tools only after the lock test below.** The core keeps (2), (3) and (4) open without building
them.

**B. Earbud mode default.** Releasing the microphone while speaking makes presses work and costs a ~1 s gap per turn
and the profile switch. Keep it a per-device switch until checklist 8 is run; I would not make it default.

**C. Shortcut door.** A service-token endpoint is useful (Watch, Siri, car) but is a second way in that a stolen
phone or leaked token opens. Pick: design the core so it can be exposed, build the door later, with read-only first.

## 5. Open questions only the owner can answer

1. On the go, where is the phone: in hand, in a pocket, on a mount? Is "screen on, phone out" acceptable for the first build?
2. May a spoken "yes" send a drafted prompt to a machine when he has not seen it, or must sending wait for a glance at the card?
3. Would he accept the Claude app as the pocket route, knowing it rephrases and a tap is not heard until its next turn?
4. Does he have a Mac (or want a paid Apple developer account) for a native shell, ever?
5. Earbuds: which (AirPods Pro?), and would a one-second gap per turn be tolerable for presses to work?
6. Is the car a setting he wants (CarPlay through the Claude app)?
7. Has he run the Review aloud checklist yet; the results decide much of the page route.

Device tests on his phone before deciding (each a few minutes): (a) Claude app voice mode, lock the phone mid-answer:
does it keep talking and listening? (b) the same in CarPlay, with a Factotum question; (c) Safari *tab* (not the installed
app) with a test page, lock for two minutes: does the microphone stay live and audio play? (bug 239602 says Safari keeps
it); (d) a shortcut "Dictate → post → speak" run by Siri with the phone locked; (e) checklist items 8, 8b, 9, 10, 10b.

## 6. What I could not verify

- Any iOS 26 or 27 behaviour of a WKWebView microphone in the background (last report iOS 17.5.1).
- Whether Claude voice mode continues with the iPhone locked; whether connectors work in CarPlay; what an AirPods press does in Claude voice mode.
- Whether "Ask Claude" uses connectors; whether a URL-posting shortcut runs while locked.
- Android installed-app background microphone in 2026; the Apple developer fee (from memory).
- Whether the owner has run the Review aloud field checklist since it went live.

Sources: bugs.webkit.org/show_bug.cgi?id=239602, =226620, =233419; developer.apple.com/forums/thread/727009;
developer.apple.com/support/compare-memberships/; support.apple.com/guide/shortcuts/apd07c25bb38/ios;
support.claude.com/en/articles/11101966-use-voice-mode; support.claude.com/en/articles/10263469-use-claude-app-intents-shortcuts-and-widgets-on-ios;
macrumors.com/2026/09/04/anthropics-claude-is-coming-to-carplay/;
developers.cloudflare.com/cloudflare-one/access-controls/service-credentials/service-tokens/; twilio.com/en-us/voice/pricing/us
(all fetched 2026-11-22).
