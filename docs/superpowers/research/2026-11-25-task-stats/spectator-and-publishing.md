# Task stats: the spectator view, the scrub, publishing, staleness and the resume export

Research for the task-stats design (2026-11-25). Scope: D1 to D4, D7, P8 to P10, P12, P13. Read-only: the live database was
read through `file:data/factotum.db?mode=ro`, the owner's portfolio through its public site and its public repository. No
code, config or data was changed. Project names below are Project A, B, …; no task text, person or address appears.

## 0. The findings that change the design most

1. **Build the public page as static HTML with no script at all.** Python renders the page, its charts as inline SVG and its
   numbers as text; the page makes no request outside its own folder. That removes the whole client-side injection surface,
   works on any static host (and from `file://`), reads on a phone without hover, and lets the preview be served sandboxed.
   A `stats.json` beside it carries the same numbers for anyone who wants the data; it is part of what is public.
2. **The owner's host runs Jekyll.** The portfolio's GitHub Pages source is the `main` branch at `/` with the legacy build
   and no `.nojekyll`; `/.gitignore` answers 404 on the live site, so dotfiles are dropped. A bundle folder or file whose
   name starts with `_` or `.` would vanish from the published site; plain `.html` and `.json` without front matter pass
   through untouched. The bundle must use plain names (`stats/index.html`, `stats/card.html`, `stats/stats.json`), and its
   manifest may be a dotfile precisely because it then stays off the live site.
3. **The import era distorts every public number unless it is handled.** All 154 faded and all 12 lapsed tasks were
   classified by the one-time import on the same day (`closed_by = 'import'`, `completed_at` 2026-11-01); 38 done tasks
   have no close date; 236 closes carry 2026-11-01 or 2026-11-02 (the import plus a two-day clean-up through Review and
   the UI). A month-by-month chart or a "lapsed" share drawn naively shows a cut-over artefact as behaviour. Rules in §8.
4. **Follow-through restricted to records since batches began (2026-11-02) is too thin to publish today**: 28 firm-dated
   commitments resolved since then (25 done, 3 dropped; 19 still open). Over the whole record, with the import's lapse
   classification left out, about 107 are resolved. Publish follow-through over the whole record with the import era
   declared, or withhold it; never mix silently.
5. **"Time spent" with `effort_minutes.L: null` silently leaves out the largest work**: 13 of 182 finished tasks are L and
   would add nothing to the hour estimate, so the public page would undersell exactly the projects an employer cares
   about. The estimate needs its own minutes for L, or the page must say "not counting N large tasks".
6. **An "Other work" bucket leaks unless it is guarded, and the guard must also remove its projects from the totals.**
   If Other is withheld but the totals still include its projects, total minus the named projects gives Other back.
7. **P12's line overclaims** if every tag is said to be "reviewed by him": D5 makes tags editable, not reviewed. Say
   "tagged by a language model; he can correct any tag", or count the tags he confirmed and state that share.
8. **Highlights need their own table, not the holding place**: `cards.py` expires waiting cards after `EXPIRE_DAYS` (30)
   and prunes decided ones after `assistant.cards.keep_days` (90), so an approved highlight kept there would vanish.
9. No local checkout of the portfolio repository was found under the home directory (a search four levels deep for
   portfolio-named folders found none), so Publish into a folder needs one cloned on the Factotum machine. For any user
   whose site is not on that machine, a "Download the bundle" path is needed beside Publish (§5).

## 1. The owner's portfolio as a host (and what generalises)

What a builder needs, from the public site and its repository (read with `gh api` and `curl`; nothing cloned):

- **Plain static files, hand-made.** One `index.html`, one `css/styles.css` (about 16 KB), one `js/main.js` (about 3 KB:
  a mobile menu toggle, a scroll reveal through `IntersectionObserver`, a scroll-spy for a side section nav). No generator,
  no build step, no framework, no chart library, no analytics script. The repository's own design note calls it a
  "hand-built static site": semantic HTML5, one CSS file, minimal vanilla JavaScript.
- **Hosting:** GitHub Pages, `build_type: legacy`, source `main` at `/`. Jekyll therefore processes the tree (see finding
  2). Response headers: `content-type: text/html; charset=utf-8`, `cache-control: max-age=600`, no
  `Content-Security-Policy`, no `X-Frame-Options`, so a same-site iframe works and a republished file may take up to ten
  minutes to show.
- **Page structure:** one long page with a fixed top nav (anchor links), a left "section nav" with scroll-spy, a hero
  (photo, name, role line, two buttons, contact links), then sections About, Credentials, Featured Work, Publications,
  Experience, Skills, More Projects, Contact, and a footer. Each section is `section.section > div.wrap` with a
  `section-head` holding a monospace `.label` and an `h2`. Featured projects are `article.feature-row` blocks, each linking
  to a case-study page at `projects/<slug>.html` with a relative link; case-study pages link back with `../index.html#…`
  and to their neighbours, and carry their own section nav (Problem, What I Built, Architecture, Highlights, Tech Stack,
  Gallery). Skills are `ul.skill-tags` lists grouped by `skill-group`. The CV is a PDF under `assets/docs/`.
- **Look:** light only (no `prefers-color-scheme` rule), a warm "parchment" palette as custom properties on `:root`
  (`--paper` a light warm grey-beige background, `--ink` a dark slate blue text, `--accent` / `--accent-dark` a muted blue,
  `--muted`, `--card`, `--border`), 17 px body text, 1080 px max width, `clamp()` paddings, breakpoints at 860, 720 and
  480 px. Fonts from Google Fonts: a serif for headings (Newsreader), a sans for text (Inter), a mono for labels
  (JetBrains Mono), each with a system fallback in the stack.
- The repository is about 100 MB of photos, video and PDFs over 30 commits; a stats bundle of tens of kilobytes is
  negligible beside it.

What generalises for "any user's static site": relative links only; one folder the generator owns; no server feature, no
query string, no fetch; no name starting with `_` or `.` for anything that must be served; theming by a handful of colour
and font tokens the user sets in config (§2.5); a one-time snippet the user pastes into their own page.

## 2. The bundle

### 2.1 Files

One folder (`stats.publish.folder`, §5.5), owned wholly by Factotum:

| File | What it is | Public |
|---|---|---|
| `index.html` | The full page: every switched-on panel for both periods, static HTML, inline CSS, inline SVG, no script, no external request (no web fonts unless the user's own stylesheet is named, §2.5). | yes |
| `card.html` | A small page of four tiles for embedding in an iframe, linking to `index.html` with `target="_top"`. Same rules. | yes |
| `stats.json` | The same numbers and allowlisted words as data, `format` versioned. Everything in it is public even where the page draws nothing. | yes |
| `.factotum-publish.json` | The manifest: `format`, the generator's format version, the built date, and each file Factotum wrote with its SHA-256. No machine path, no project's internal name. Jekyll drops it from the live site; it stays visible in the repository. | in the repo only |

Why both a page and a data file, and not a fragment: a static host has no include. A "fragment" would have to be pasted by
hand at every Publish, which defeats D3. The iframe card is the stable include: the user pastes its snippet once and every
later Publish updates what it shows. Jekyll's `{% include %}` would only work for files with front matter under
`_includes/`, which is exactly what Jekyll hides, and it ties the design to one generator.

The snippet the app shows after the first Publish (folder name filled in):

```html
<iframe src="stats/card.html" title="Work record at a glance" loading="lazy"
        style="width:100%;height:260px;border:0"></iframe>
<p><a href="stats/">The full work record</a></p>
```

`card.html` is laid out to fit 260 px at 320 px wide (four tiles two by two) and at desktop width (four in a row), so no
height messaging and no script is needed. A case-study page links to its project's block with `stats/#p-<slug>`, where the
slug is `public_slug` from config, else the slugified public name; it is stable across Publishes as long as the config is.

### 2.2 Staying valid on any static host

- `<meta charset="utf-8">`, `<meta name="viewport" …>`, `<html lang>` from config (default `en`).
- Only relative links; the page works from a sub-folder, a custom domain, `file://` and any static host.
- `<meta name="robots" content="noindex">` unless `stats.public.indexable: true` (absent means off for anything that widens
  who sees it; an employer reaches the page through the link).
- Deterministic output: sorted JSON keys, stable ordering of every list, the built date as a date only (no time). A
  Publish with nothing changed writes byte-identical files, so the user's repository shows no change and gets no commit.
- No `<script>`. If a later version wants interaction, it must stay inside the page with no external request and the CSP
  in §5.3 must still hold.
- Size budget: at most 200 KB for `index.html` (fixed panels, bounded lists: top 12 skills, at most 12 project blocks).

### 2.3 Format version

`stats.json` starts `{"format": 1, "generator": "factotum", "built": "YYYY-MM-DD", "coverage": {...}, "periods": {...}}`.
`format` rises on any change to the meaning of a field (not on a new optional field). The page needs no version check
since it is rendered with its data. The manifest repeats `format`; Publish refuses to overwrite a folder whose manifest
names a newer format than this build knows (a downgrade from an older checkout).

### 2.4 On a phone

Single column below 720 px; tiles two by two; every chart a horizontal bar list (label above the bar, value as text at the
end of the bar) rather than a tall vertical chart; no number available only on hover; each SVG has a `viewBox`, `width:
100%` and a `<title>`, and each chart is followed by the same figures as a small table (`<details>` on a phone) for screen
readers and copy-paste. 16 px minimum text, 44 px minimum for the two in-page links (the period switch, see below). The
period switch is two anchors to two sections (`#all`, `#last12`) with `:target` styling, so it works without script.

### 2.5 Theming

Config `stats.publish.theme` holds tokens with neutral defaults: `paper`, `ink`, `accent`, `muted`, `line`, `card`,
`font_text`, `font_head`, `font_mono` (font stacks, system fonts by default), and an optional `dark:` set (when absent, the
page is light only, as the owner's site is). Every colour value is checked against `#rgb` / `#rrggbb`; every font stack
against a strict pattern (letters, digits, spaces, quotes, commas, hyphens). An optional `stylesheet:` names a RELATIVE
path on the same site (checked: no scheme, no `//`, no `..` beyond the site root it cannot know, so: a path matching
`^(\.\./)*[A-Za-z0-9_./-]+\.css$`) so a user can inherit their own fonts and colours; that is a same-site request, still
none to a third party. For this owner the tokens can copy his `:root` values, and `stylesheet: ../css/styles.css` would
bring his fonts; nothing about him goes into code.

### 2.6 The public panels

Periods (D7): "All time" and "Last 12 months". Until the record covers twelve months the second is not drawn and the page
says "Since <Month YYYY>" (today both would be identical, September 2026 onward, and two identical panels look like an
error). Each panel can be switched off in config (`stats.public.panels.<name>: false`); a switched-off panel is absent
from the page AND from `stats.json`. No panel can be trimmed (no per-item hiding inside a panel except through the
visibility settings and the tag-name rules of §3, which apply to every panel alike).

All words below are fixed templates in one Python table (`stats_public.WORDS`, checked by the forbidden-words tests like
`spoken.TEMPLATES`), filled only with allowlisted strings and numbers. Rounding: counts to the nearest 5 ("about 180"),
"under 5" below 5; percentages to the nearest 5; hours to the nearest 10 below 100 and 50 above; days late as a whole
median.

| Panel | Numbers | Words (examples of the templates) |
|---|---|---|
| Header (always) | coverage start and end month, built date | his `title` and `intro` (config, his words); "Covers September 2026 to November 2026. Updated 25 November 2026."; the method line (§8) |
| `glance` | tasks finished; commitments kept on time (%); goals reached; estimated hours on finished work; months with finished work | "About 180 tasks finished", "85% of commitments kept on time (of about 100)", "2 long-term goals reached", "About 350 hours of finished work, estimated from task sizes, not counting 13 large tasks", "Active in 3 months" |
| `effort` (where the effort went) | share of estimated effort on finished tasks per `detail` project and one "Other work" line | public project names; "Other work" |
| `kinds` (kinds of work) | share of finished tasks per type; types under 5% folded into "Other kinds" | the configured type names |
| `skills` | top 12 skills by finished tasks, each in a band: 20 or more, 10 to 19, 5 to 9 | the configured skill names; "used in 10 to 19 finished tasks" |
| `follow_through` | of commitments that came due in the period and were resolved: on time %, late % with median days late, set aside on purpose %, let lapse %; the base count | "On time", "Late (typically 2 days)", "Set aside on purpose", "Let lapse"; "Based on about 105 commitments with a firm date or taken on by hand. Tasks that simply faded from the list are not counted." |
| `goals` | goals reached; goals in progress; per reached goal in a `detail` project: its month, its finished steps | public project name; the approved highlight (§4); "Reached in October 2026 after 5 steps" |
| `signals` | per read signal (led others, mentored, …) a band as for skills, only from 5; per counted signal a % of finished tasks (started it himself, an outside deadline, someone was waiting, a step toward a long-term goal, size mix XS to L) | the configured signal names |
| `months` | finished tasks per month, all visible work together, never split by project | month names; the import-era mark (§8) |
| `projects` | per `detail` project: month span, finished tasks, share of effort, top 3 kinds, top 5 skills, goals reached | public name, public description, approved highlights |

Private-only, never in the bundle (P4, P6): sources (recordings, Canvas, mail, by hand), rhythm by weekday or hour, people,
acceptance of Claude's proposals, nightly snapshots (open, overdue, Review size). Sources and rhythm would tell an employer
little and expose habits (how much is captured from recorded meetings; weekend work).

## 3. The scrub

### 3.1 The allowlist, by construction

The only strings that can reach the bundle:

| String | Where it comes from | Written or approved by |
|---|---|---|
| page title, intro, language | `stats.public.title`, `.intro`, `.lang` in config | the user |
| a project's public name, description, slug | `taxonomy.projects[].public_name`, `public_description`, `public_slug`, only where `public: detail` | the user |
| "Other work", "Other kinds", every heading, label and sentence of the page | `stats_public.WORDS`, a fixed table in code | the tool (generic, no person facts) |
| type, skill and signal names | the configured tag lists, filtered by §3.3 | the user (written in, or accepted from a suggestion) |
| highlights | the `highlights` table, `state = 'approved'`, its `text` column | the user (approved, possibly edited) |
| numbers, months, dates | computed | Python |

Enforcement in Python (P15: the private engine with the visibility applied, not a second implementation):

1. The stats engine returns numbers keyed by internal ids (project name, tag id, goal task id), never text.
2. `stats_public.build(engine, cfg, highlights)` maps each internal key through `Visibility` (the config's settings) to a
   public key (a `detail` project's slug, the constant `other`, or dropped) and applies the thresholds of §3.2. Its output
   is a frozen tree of numbers, dates, enum values and `Label(i)` references into an `Allowlist` built ONLY from the
   sources in the table above. No function of the builder takes a task row or a string from the database except the
   highlight's approved `text`.
3. The renderer resolves `Label` references and escapes every string for its context (HTML text, attribute, JSON); it has
   no other source of words.
4. A last walk over the finished bytes fails closed (no preview, no Publish) when any string value in `stats.json` is not
   in the allowlist, a fixed template, a number or a date; and when any internal name of a project that is not `detail`, any
   alias in `heard_as`, any `counterpart` or `waiting_on` value, or any owner address appears anywhere in the bytes. This
   is a belt over the braces, never the primary rule: the rule is that nothing else was ever in the tree.
5. The class test: hostile markers planted in every text column of `tasks`, `evidence`, `links`, `chat_messages`, `cards`,
   in a `none` project's internal name and in a highlight draft that was never approved; build the bundle; assert none
   appears in any byte of any file (the same shape as `tests/test_assist_speech_overlay.py`).

What "aggregate" and "none" mean (P9, kept): `detail` = the project's public name, description and approved highlights may
appear and it is a line of its own; `aggregate` = counted only inside "Other work", its name never appears; `none` = not
counted anywhere. A project with no setting is `none`; a task whose project is empty or not in the config (5 live tasks
carry a project name the config no longer lists) is `none`. A step of a goal counts by the STEP's own project, the goal by
the GOAL's (one live step sits in another project than its goal).

### 3.2 Attacks and the rule for each

| Attack | Rule |
|---|---|
| A confidential project's existence or timing shows through an aggregate (a burst of its tasks in one month) | Per-project numbers exist only for `detail` projects and only as period totals; the `months` panel shows all visible work together. Other work appears only as a period share, never by month. A residual remains: a large burst still moves a month's total. The remedy for a project whose timing itself is secret is `none`; the preview says so beside every `aggregate` project. |
| "Other work" holds a single project, or one project dominates it | Other work is drawn only when, in that period, it holds at least 3 projects with finished tasks, at least 20 finished tasks, and its largest project is at most half of its finished tasks. Otherwise every `aggregate` project is treated as `none` for that period: left out of Other AND of every total (else total minus the named projects gives it back). The page then says "Some work is not shown." and the preview names the projects and why. The number of projects inside Other is never published. |
| Small counts | Counts are rounded to the nearest 5 and "under 5" below 5; a percentage needs a base of at least 30 (follow-through) or 50 (kinds) else the panel says "Not enough records yet."; per-project blocks round the same way, so subtracting named projects from a rounded total gives only a rough figure. Goals reached is exact (a count the owner wants seen, and each named one is his choice). |
| A skill, type or signal that exists only in a confidential project | A tag is counted publicly only from `detail` and `aggregate` tasks, and is SHOWN only when at least 3 of its finished tasks are in `detail` projects (so an `aggregate` project can add to a tag's band but can never make a tag appear). A tag listed in `stats.public.hide_tags` never appears. |
| A tag name that names a client or a product (the suggested-addition flow) | Only names in the config lists can appear. A name accepted from Claude's suggestion is the user's approval of the name for tagging, not for the public page: the preview lists every tag name about to appear publicly for the first time ("New on your public page: …") and the confirmation sentence repeats them; hiding one is a `hide_tags` line. The suggestion card itself should say that an accepted name may appear on the public page. |
| A highlight drafted from a stranger's words, or naming a person or a client | Only approved text is ever public (§4). Before a draft is shown it is checked in Python and flagged (never silently fixed): an `@`, an email or web address, a run of 5 or more digits, a word that is a `counterpart` / `waiting_on` value or a word of one, any project's internal name or `heard_as` alias that is not the goal's own public name, a capitalised word inside the sentence that is not in the allowlist (shown highlighted: "Check these words"). A flagged draft cannot be approved unchanged; the owner edits it or approves with each flag ticked. Over 30 words or more than one sentence is refused. |
| Dates that line up with something identifiable | Months only on the public page (coverage, a goal's month reached, a project's span, the month series); the built date as a day. No weekday, hour or day-level series. Coverage start is the first visible task's month. |
| The Git history of a public repository keeps every snapshot | Cannot be prevented by Factotum. Told at every Publish (§3.4); deterministic output so unchanged numbers make no commit; the first Publish needs an explicit tick on that sentence. Withdrawing a highlight removes it from the next bundle, not from history; the preview says how to remove history is the user's own (rewrite and force-push), and that archives may already hold it. |
| The data file says more than the page | A switched-off panel is absent from `stats.json`; the JSON is built from the same tree as the page, and the last walk (§3.1 step 4) reads the JSON too. |
| The preview route | Served only by the app behind its sign-in; the bundle files are served sandboxed (§5.3), never from `/static`, never in an Access bypass, `Cache-Control: no-store`. The preview shows exactly the bytes Publish would write (same SHA-256). |
| Totals that would expose `none` projects | `none` is absent from every computation, including the coverage dates and the months with work. |
| The page's own coverage start revealing when the tool was adopted | Acceptable and true; stated on purpose. |
| Thresholds lowered by a user's config | The thresholds are code constants that config may raise and never lower (a tool handed to others must not let one YAML edit turn the scrub off). |

### 3.3 Tag names, summarised

A type, skill or signal name appears publicly only when: it is in the config list at build time; it is not in
`hide_tags`; its count clears the band floor (5) in the period; and at least 3 of its finished tasks are in `detail`
projects. A name that clears these for the first time is called out at the preview and in the confirmation.

### 3.4 What the owner is told at Publish

The confirmation sheet, in fixed words with the values filled in:

1. Where it writes: the folder (its configured label and path) and the file names; that it writes nothing else and deletes
   only files it wrote before and no longer produces.
2. That Factotum does not commit or push, and that everything in the folder becomes public when he pushes, including
   `stats.json`.
3. That his repository keeps every version he publishes, even after a later Publish removes something.
4. Which projects appear by name, which are counted only in "Other work", which are left out, and what was withheld this
   time and why (Other too small, a base under its threshold).
5. What is new since the last Publish: projects named for the first time, tag names appearing for the first time, new or
   withdrawn highlights, panels switched on or off.
6. That kinds, skills and signals were tagged by a language model, with the share he confirmed or corrected if that is
   recorded.

## 4. Highlights

- **Where a draft comes from:** a goal (a task other tasks are `part_of`; `relations.check` allows one level, a goal and
  its steps) that is `done` and whose project is `public: detail` or `resume: detail`. Live: 8 goals, 2 reached, steps per
  goal 1 to 8, 24 steps (5 done). P13 (reached goals only) is right for the public page: a highlight is a claim of
  achievement, and a reached goal is the one thing the record can stand behind.
- **The run:** a new run kind `highlight`, one small no-tools run per goal (like filing and ripples: `runner.BUDGETS_USD`,
  `TIMEOUTS_S`, `MODELS` lines and the example's, per the convention in CLAUDE.md). Its input is one JSON value built by
  Python: the project's public name and description, the goal's name, its steps' names and statuses, their types and
  skills, the month reached, the goal's `outcome` when present. Never `context`, `counterpart`, `waiting_on`, evidence,
  mail or a recording's text. Names go in through `prompts.fill` and the JSON escapes CLAUDE.md requires. Reply shape
  `{"highlight": "<one sentence>"}`; a wrong shape writes nothing. Queued when a qualifying goal becomes `done` (through
  the batch that closed it, as ripples are queued) and by a backfill button on the preview ("Draft highlights for reached
  goals"); the scheduler runs the queue, the API never runs it. Cost not measured; it is the size of a filing run (about 4
  cents on sonnet, measured 2026-11-11), so the live backfill is two runs. On by default per the owner's standing
  preference, but it only ever runs for a project he has set to `detail`, which is off by default, so a fresh install
  spends nothing.
- **Storage:** its own additive table (no migration step, as stage 2A's additions):
  `highlights (id, goal_id, state, draft, draft_flags_json, text, drafted_at, run_id, approved_at, approved_by, withdrawn_at,
  rev)`, `state` one of `queued`, `draft`, `approved`, `withdrawn`, `discarded`. `draft` is the model's words (data, never
  public, never in the bundle). `text` is set only by the approval route, from what the owner's page sent, and is the only
  column the builder reads. Not the holding place: cards expire and are pruned (finding 8) and are tied to voice sessions'
  heard/said rules. Not a Review item: Review's labels, order and golden recording would have to change for something that
  is not a task decision.
- **Approval:** its own list on the Publish preview, "Highlights waiting for you" (with a count on the Stats tab).
  Approve, Edit then Approve, Discard. Approval is a tap only: one route, compare-and-set on `rev`, no tool on any surface,
  no chat or voice turn reaches it (the hand-off's one-caller rule, with the same kind of AST test). An edited draft is
  re-checked by §3.2's flags; the owner's own edit may keep a flagged word only by ticking it.
- **Withdrawing:** an approved highlight can be withdrawn at any time; it leaves the next bundle. If it is in the published
  bundle (the manifest's `stats.json` hash at the last Publish is known), the staleness reminder fires at the next daily
  slot regardless of age (§6) and the preview says "Publish to remove it from your page; it stays in your repository's
  history."
- **A goal that is reopened, or moves to a project that is not `detail`,** drops its highlight from the bundle (the row
  stays approved and comes back if the goal is reached again in a `detail` project).
- **Why only approved text is stored as public:** the builder reads exactly one text column from the database, `text`
  under `state = 'approved'`, and nothing else writes it. A model's draft, however good, is the model's words drawn from
  task names that may be a stranger's; D1 says nothing is public unless he wrote or approved it, and the cheapest way to
  keep that true is that there is no code path from `draft` to the bundle.

## 5. Preview and Publish

### 5.1 Routes

All new POST routes go in `api.NOT_PRESS` with a reason (they decide nothing on Review; `tests/test_press_routes.py` walks
every write route). Every write takes `commit_lock` as CLAUDE.md requires; file IO is done with no lock held.

| Route | What it does |
|---|---|
| `GET /api/stats/public` | Reads only: the settings as the builder reads them (per project: its visibility and public name), the last Publish (`at`, bundle SHA-256, folder label), whether it is stale and why, waiting highlights. |
| `GET /api/stats/public/preview` | Builds the bundle in memory (deterministic; about 500 rows, cheap) and answers its SHA-256, the withheld items with reasons, what is new since the last Publish, the flags, and the files' sizes. Reads only. |
| `GET /stats/preview/{sha}/{file}` | Outside `/api`: rebuilds, answers 404 unless the build's SHA-256 is `sha`, serves `index.html` / `card.html` / `stats.json` with `Content-Security-Policy: sandbox; default-src 'none'; style-src 'unsafe-inline'; img-src data:`, `X-Content-Type-Options: nosniff`, `Cache-Control: no-store`. The app shows it in `<iframe sandbox>` at full width and in a 390 px frame. |
| `POST /api/stats/public/confirm` `{sha}` | Rebuilds; refuses `stale` when the SHA differs ("the numbers changed since your preview"); refuses `not_ready` when the folder check fails (§5.4); mints a single-use token (`secrets.token_urlsafe(32)`, only its SHA-256 stored, five minutes, `hmac.compare_digest`) bound to the bundle hash and the folder (the pattern of `handoff.confirm` / `handoff_brief.binding`); answers the confirmation sentence of §3.4. |
| `POST /api/stats/public/publish` `{token}` | Takes the token, rebuilds and checks the hash again, writes the `egress` row and commits, writes the files (§5.4), marks the row, stores `state.stats.published`, answers what was written, removed and unchanged and the next steps. |
| `POST /api/stats/public/download` `{token}` | The same gate; answers a zip of the same bytes instead of writing a folder (egress row with `dest` "download"). For a user whose site is not on this machine. |
| `GET /api/stats/highlights`, `POST /api/stats/highlights/{id}/approve` `{text, rev}`, `/discard`, `/withdraw`, `POST /api/stats/highlights/draft` `{goal_id}` | The list; the tap-only decisions; asking for a draft (queues and wakes the scheduler, 409 under `serve --no-scheduler`, as Refresh does). |

A page address `/stats/publish` for the preview (a `PAGE_TABS` / own-route entry, as `/help/voice`).

### 5.2 The egress row first

`egress.KINDS` gains `publish`; `confirmed_by` `tap` (already in `egress.CONFIRMED`); `dest` the folder's label (or
"download"); `what` "stats bundle <sha12>, <n> files, panels: …" (one line, under `WHAT_MAX` 300; never a number or a
name from the bundle beyond that); `ref` the bundle SHA. Written and committed before the first file is touched; a failed
write writes no file; `egress.done(…, ok)` after. Strictly the folder is on this machine, but it is the step that makes
the data public, so Log → What left is the right record (P10 asked for this and it fits `egress.py`'s purpose).

### 5.3 Why the preview is sandboxed

The bundle has no script, but the preview is served from Factotum's own origin, which holds the session cookie and the
whole `/api`. `CSP: sandbox` gives it an opaque origin, so even a renderer bug that let markup through could not call the
API or read the app's storage.

### 5.4 Writing into the folder safely

- `stats.publish.folder` is an absolute path (after `~` expansion) to an existing directory that is not a symlink
  (`os.lstat`), whose real path is inside `stats.publish.repo` when that is set, and is not the home directory, `/`, or
  anything inside Factotum's own checkout or data directory.
- The folder is Factotum's alone: the first Publish requires it to be empty (or to hold only a manifest of this format);
  afterwards the manifest must be present. A folder holding other files and no manifest is refused ("This folder holds
  files Factotum did not write.").
- Open the folder once with `os.open(path, O_RDONLY | O_DIRECTORY | O_NOFOLLOW)` and do every operation relative to that
  descriptor (`dir_fd=`), so swapping a path component for a link mid-write cannot redirect a write.
- Each file: write `.<name>.<pid>.tmp` with `O_WRONLY | O_CREAT | O_EXCL | O_NOFOLLOW`, mode 0644, `fsync`, then
  `os.replace(tmp, name, src_dir_fd=fd, dst_dir_fd=fd)` (the pattern of `app_push.keys`, made relative to the folder). An
  existing target that is a symlink or not a regular file refuses the Publish before anything is written. Fixed file names
  only; no name from data.
- Write the data file first, the pages next, the manifest last; a crash between leaves a folder the next Publish repairs.
- Delete only a file that the previous manifest lists, whose current SHA-256 matches what that manifest recorded, and that
  this build no longer produces. Anything else is left and named in the answer.
- No `git` command is run in the user's repository (a repository's own config can make git run programs, which is why the
  hand-off wrapper refuses dangerous config; Factotum need not take that on).

### 5.5 What "any user's portfolio" needs in config

```yaml
stats:
  public:
    title: "…"                 # the user's words; Publish is refused without it
    intro: "…"                 # optional, the user's words
    lang: en
    indexable: false           # absent: noindex
    panels: { glance: true, effort: true, kinds: true, skills: true, follow_through: true, goals: true, signals: true, months: true, projects: true }
    hide_tags: []              # type, skill or signal names never shown publicly
  publish:
    folder: /abs/path/to/site-repo/stats    # absent: Publish and the reminder are off
    repo: /abs/path/to/site-repo            # optional; the folder must be inside it
    site_url: ""               # optional, https only: the live page, for "Open the live page" and the reminder
    stale_days: 30
    remind: true               # the staleness reminder (§6)
    theme: { paper: "#…", ink: "#…", accent: "#…", muted: "#…", line: "#…", card: "#…", font_text: "…", font_head: "…", font_mono: "…", stylesheet: "../css/site.css" }
taxonomy:
  projects:
    - name: Project A
      public: detail           # detail | aggregate | none; absent: none
      public_name: "…"
      public_description: "…"  # one line
      public_slug: "…"         # optional
      resume: detail           # detail | aggregate | none; absent: none
      resume_name: "…"         # optional; else public_name; else the project's own name
      resume_description: "…"  # optional; else public_description
```

All of these are file-only (no Settings override: a Settings value would hide a YAML edit, the gotcha in CLAUDE.md, and
visibility is exactly what must not be hidden). Settings may SHOW the effective values read-only. `remind` and
`stale_days` could be Settings keys (they change nothing public), with `DEFAULTS` entries, a control, a `MINIMA` floor of
7 days and the example's lines.

### 5.6 After Publish, and P10

P10 is right: committing and pushing stay with the user. Factotum never holds GitHub credentials, the user sees the diff
before it is public (the last human check on what goes out), and Factotum runs nothing inside a repository it does not
own. The answer page says, with the paths filled in:

1. What changed since the last Publish, panel by panel (old and new rounded figures), highlights added and removed, files
   written, removed and unchanged ("Nothing changed: there is nothing to commit." when the bytes are identical).
2. Next: `git -C <repo> diff -- <folder>` to look, then `git -C <repo> add <folder>`, `git -C <repo> commit -m "Update work
   record"`, `git -C <repo> push`, and that the host may take up to ten minutes to show it.
3. On the first Publish: the iframe snippet and the link line of §2.1, to paste once into their own page.

## 6. Staleness (D4)

- **Rule:** stale when the last Publish is at least `stale_days` old (30, P10) AND the bundle built now differs from the
  published one in its numbers. The comparison is a fingerprint of the rounded numbers and the allowlisted words, leaving
  out the built date and the coverage end (which move every day). Rounding makes small drift invisible on purpose.
  Immediately stale, whatever the age: a highlight in the published bundle was withdrawn, or a project in it is no longer
  `detail` / was moved to `none` (the published page then shows something he has taken back).
- **Stored:** `state.stats.published` `{at, sha, fp, folder}` (set by Publish) and `state.stats.stale_told` `{fp, at}`.
- **Checked:** a daily job in `Scheduler.tick` through `_daily("stats_stale", <the review time>, …)`: Python only, no
  Claude run. It commits as every scheduler branch must (CLAUDE.md's `log_run` gotcha).
- **Delivered:** one notification through `notify.providers` / `notify.send_each` exactly as `_review_push` does (ntfy
  and / or `app_push.send_all`, path `/stats/publish`, its own tag), and a line in the morning brief (`brief.build`, one
  fixed sentence: "Your public work record is 34 days old and its numbers have changed. Preview it: <link>."). The brief
  line appears on every brief while stale; the push once per stale episode.
- **Not nagging:** one push per `(published sha, current fp)`; again only after another `stale_days` and only if the
  fingerprint moved again; never before a first Publish; never when `stats.publish.folder` is absent; "Remind me later"
  on the preview sets `stale_told.at` forward by `stale_days`. The withdrawn-highlight case pushes once too.
- **Switch:** `stats.publish.remind`, on when absent. It runs nothing paid and sends no mail of its own (the brief is
  already gated by `notify.morning_brief.enabled`); it is a push like the review nudge, which is on by default. It is
  inert until the user configures a folder and publishes, which is itself opt-in.

## 7. The resume export (P8)

- **Form:** a Markdown file for a chosen period, from the Stats tab (preview on screen, then Download), and the same
  content as a read-only MCP tool (`stats_resume`, `period` argument) so Claude can help with a resume in Chat, a skill or
  the connector. One builder for both. Never written to the publish folder; the public builder cannot import it (a test
  reads the imports).
- **Gate:** `resume: detail` projects are named and described; `aggregate` ones are summed into one "Other work" block
  (numbers only); `none` is absent. Absent means `none`. The public setting does not imply the resume setting.
- **Per `detail` project:** its resume name and description; months active; tasks finished and the hour estimate (with the
  large-task caveat); commitments (on time, late with median days, set aside, let lapse) with exact counts; kinds of work
  with shares; skills with exact counts; signals with exact counts; goals reached with their names, months and step
  counts; approved highlights. Draft highlights never.
- **How it differs from the public bundle:** exact counts (no rounding, no thresholds beyond "not enough records" notes);
  goal names (task names, so possibly others' words: each goal name is run through §3.2's person / address / internal-name
  flags and flagged words are marked for the user to check); per-period choice (any range, not D7's fixed two). It holds
  no task's context, no counterpart, no person's name, no address, no mail or recording text, because it is likely to be
  pasted into other tools. Its first lines: "Private. Built by Factotum from your own task records on <date>. Check before
  pasting into another tool." and the same method notes as the public page (§8).
- **Names:** `resume_name`, else `public_name`, else the project's own config name (the user chose `detail` for this
  audience; the export states which names it uses).

## 8. Honesty

- **Coverage:** "Covers <month> to <month>." Every period starts no earlier than the first visible task.
- **The import era:** the era before the first batch (`MIN(batches.created_at)`, live 2026-11-02; derived, so a user who
  started fresh has none) is marked on the month series and in a note: "Records before <month> came from an earlier list:
  finish dates are known for most, and tasks it simply let go are not counted." Rules: rows `closed_by = 'import'` with
  `faded` or `lapsed` are excluded from follow-through (they are the import's bucket, all stamped one day); `done` /
  `dropped` rows from the earlier list with a `completed_at` count; a done row with no `completed_at` (38 live) is left out
  of on-time and late and counted in a footnote ("7 finished with no recorded date": 7 of them are firm-dated); the
  cut-over clean-up days are shown as they are in the month series with the mark, not smoothed.
- **Follow-through excludes:** fading (P1); recording-made tasks he never touched (P1's commitment rule); open commitments
  (not yet resolved). Lateness compares the owner's day of the close with the due's day through
  `definitions.due_day` / `definitions.today`'s zone, never text slices (checked live: the text compare and the owner's-day
  compare agree today, 22 late of 80 dated firm closes, but a different time zone would not).
- **Fixed periods** (D7) and rounding with "about"; the base counts stated ("of about 100").
- **The estimate is labelled** wherever hours appear, with the large tasks it leaves out counted, until the estimate has a
  value for L.
- **The method line (P12, revised):** "These figures come from his own task records. Kinds of work, skills and signals were
  tagged by a language model, and he can correct any tag. Highlights are his own approved words." If tags record whether
  he confirmed or changed them, add "He has checked N% of the tags." Never "reviewed by him" for unchecked tags.
- **How the numbers are made:** a `<details>` fold with the definitions in plain words (a commitment, on time, late, set
  aside, let lapse, a long-term goal, the estimate, Other work), from `stats_public.WORDS`.
- **Withheld until there is enough:** follow-through below a base of 30 resolved commitments in the period; kinds below
  50 tagged finished tasks; a skill or signal below 5; Other work per §3.2; the "Last 12 months" period until 12 months
  are covered; the whole page until the first visible project has at least one finished, tagged month (else "Not enough
  records yet"). Each withheld panel says so in one line rather than disappearing, so a reader sees nothing was hidden by
  hand.
- **No comparison with others, no ranking words, no "productivity score".** Every figure is a count, a share or an
  estimate with its basis.

## 9. Challenges to the proposals

- **P9:** kept, with two precisions: a project whose internal name is absent from the config, or empty, is `none`; and an
  `aggregate` project falls back to `none` for a period whose Other work fails §3.2 (the totals must drop it too).
- **P10:** kept; add the download path for a site that is not on the Factotum machine, and the folder-ownership rule
  (empty or carrying the manifest).
- **P12:** reword (§8): editable is not reviewed.
- **P13:** kept for the public page. The resume export may later want project-level highlights; not needed now since the
  user's own description serves.
- **D7 "Last 12 months":** drawn only once a year is covered; until then it duplicates "All time".
- **P3 (another part's, but it decides the public number):** with `L: null` the largest finished work counts for nothing
  in hours. Either a stats-only minutes value for L, or the caveat on every hour figure.
- **Areas on the public page:** not proposed. Area names are config names (Personal, Academics, Work, Research in the
  example) and an area split would show the share of personal life. If wanted later, only from `detail` and `aggregate`
  projects, never `none`.

## 10. What I did not check

- I did not render any page, did not push anything to a test GitHub Pages site and did not measure how the iframe card
  looks inside the owner's layout; the 260 px height is a design target, not a measurement.
- I read the portfolio's `index.html`, `styles.css` (its tokens and breakpoints), `main.js`, one case-study page's head
  and navigation, its design note's headings, and the Pages settings through the API; not every case-study page.
- I did not read the other research parts of this feature (tags, the engine, the Stats tab), SPEC.md, or the tag config
  format, which is being designed elsewhere.
- The highlight run's cost is an estimate by analogy with filing, not a measurement.
- I did not verify that the import marks every imported row (`closed_by = 'import'` covers 166 rows; 119 closed rows have
  `closed_by` NULL and were treated as the earlier list's own closes).

## 11. Code references

`factotum/egress.py` (`KINDS`, `CONFIRMED`, `write`, `done`); `factotum/cards.py` (`EXPIRE_DAYS`, `KEEP_DAYS`, `KINDS`);
`factotum/relations.py` (`check`: one level of goals); `factotum/mcp_server.py` (`goal_tree`); `factotum/scheduler.py`
(`tick`, `_daily`, `_run`, `_review_push`, `_brief`); `factotum/notify.py` (`providers`, `send_each`);
`factotum/app_push.py` (`keys`' temp-and-replace write, `send_all`); `factotum/brief.py` (`build`, `send`);
`factotum/config.py` (`DEFAULTS`, `PAID_SWITCHES`, `ON_WHEN_NEW`, `MINIMA`); `factotum/claude/runner.py`
(`BUDGETS_USD`, `TIMEOUTS_S`, `MODELS`); `factotum/handoff.py` (`confirm`, `take`, `TOKEN_S`) and
`factotum/handoff_brief.py` (`binding`) for the token pattern; `factotum/api.py` (`PAGE_TABS`, `SHORTCUT_PATHS`,
`STAMPED`, the page routes, `/static`); `factotum/importers/notion_tasks.py` (the import's `completed_at`);
`factotum/db.py` (`tasks`, `cards`, `egress` schema).
