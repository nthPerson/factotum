# Unnamed work in kinds, skills and signals: an adversary's review (2026-11-26)

Scope: `docs/superpowers/specs/2026-11-25-task-stats-design.md` §11 (11.1 to 11.5), and what it leans on: §13, §14,
§15, §16, §6, §10, §20 (class tests 1, 7, 8, 9), §24's calls. D13 is taken as fixed: unnamed (`aggregate`) work does
reach the public kinds, skills and signals. The question is whether §11.5's rules carry it out without disclosing
an aggregate project's existence, subject, size, timing or client beyond what D13 accepts ("work he does not name
included at least 5 tasks of that kind or skill").

The reader assumed: keeps every published version, reads `stats.json`, knows the named projects and their public
descriptions, and may know roughly when the owner worked for a confidential client.

Checked: the spec and `spectator-and-publishing.md`. Nothing of the feature is in the code (`factotum/` has no stats
or tag module; no `stats_public`, `other_entries` or `other_json` anywhere in `factotum/` or `tests/`), so every
claim below is about the spec. One read-only count of the live database (finished tasks per project, no names): 14
projects, finished counts 37, 34, 33, 21, 21, 9, 8, 7, 4, 3, 3, 1, 1, 0. Not checked: anything about a real tagging
run (none exists), how many projects he will set to `aggregate`, the effort panel's repricing of blocks.

## Findings, worst first

### 1. HOLD. A block's per-entry count is one project's activity, dated by the version it lands in
Where: §11.3 table, rows "Other work is one project" (line 1434: "The per-entry figures a block adds … are not held
to the 'no project above half' shares") and "Comparing two published versions" (1437); §11.5 rule 4 (1489-1499);
§11.5 hold table, row "Two published versions compared" (1509).

The hold table says the version-comparison hold stays closed because "each block passed the Other conditions by
itself". The Other conditions were tested on the block's totals. Its per-entry counts are explicitly exempt from
them, and rule 4 tests dominance once, on the all-time figure, at the moment he allows.

Steps:
1. The reader keeps versions v1 … vn. In version vk the skill "S" (allowed by him, its unnamed part "nearly all of
   it from one project") moves from band 5-9 to 10-19, or first appears, while no named project's top-5 skills
   list gained S and the named months show nothing unusual.
2. He concludes: between the last block before vk and vk, an unnamed project did at least 5 tasks of S. On this
   record a block that meets "3 projects × 5 finished, 20 in all" holds about 5 to 10 tasks per project, so an entry
   that reaches 5 in a block is in practice one project's.
3. He knows the owner worked for client C from February to April, and S is C's domain. A block landing in May with
   S growing confirms that C's work is inside Other, what it was about (S), and when (the block's window). The
   staleness reminder (§14) makes a Publish likely soon after a block becomes ready, which narrows the window.
4. Every later block that adds to S, or does not, extends the series: a time line of one confidential project, per
   entry, at block resolution. That is the time axis §11.3 forbids, rebuilt per entry.

What D13 accepted is "at least 5 tasks of that kind". It did not accept "and when". The Allow screen tells him one
project holds most of it, not that each block will date that project's work.

Fix (least cost; keeps every skill he asked for):
- Rule 4b: at each block, for each allowed entry, when one project holds more than half of what this block adds to
  that entry, the preview lists the entry again with the block's addition and the sentence "A reader comparing
  versions learns that work of this kind, mostly from one project you do not name, happened since <month of the
  previous block>." Buttons: **Add now** and **Hold**. Hold keeps this block's count for that entry out (stored
  with the block, still private) until a later Publish where he adds it. Default Hold. The timing is then his
  choice, entry by entry, and held counts released together blur the window.
- Correct the hold table's row: the "whole block" argument holds for totals, not for entries.
- Class test 7 gains this case (finding 8).

### 2. SHOULD-FIX (near hold). An entry flips out of unnamed work by itself, retracting published blocks
Where: §11.5 rule 4 ("At each build, an entry is 'mostly unnamed' when …", 1489) and rule 5 (1500); rule 2's "kept as
published" (1479).

Rule 5 feeds an entry that is mostly named work without a tick. Rule 4 is re-evaluated at every build. Named counts
are live (a retag, a correction, a named project set to `none` or `aggregate` lowers them); block counts are frozen
and only grow.

Steps:
1. Skill S: named 6, one block 5. Not mostly unnamed (5 of 11), fed without a tick, published in band 10-19.
2. A new block adds 5 to S (named 6, unnamed 10), or he corrects two named tasks (named 4, unnamed 5). S is now
   mostly unnamed, so absent his word it takes nothing from unnamed work: S drops to 5-9 (or vanishes).
3. A published all-time figure that falls is rare and loud. The reader learns that unnamed work in S now equals or
   exceeds named work in S, at the date of that version, and (from step 1) roughly by how much. Nothing in the spec
   tells the owner before this Publish that a previously fed entry will be pulled; the preview only lists it among
   entries "mostly unnamed" with nothing said.

It also breaks rule 2's promise that a published block's figures are kept: the flip removes every block's count for
S at once.

Fix: decide an entry's status once, when unnamed work first feeds it in a Publish, and store it beside his Allow /
Leave out (`fed_without_tick`). Later crossings never change it by themselves; they put the entry in the preview as
"now mostly from projects you do not name" with Keep and Leave out, default Keep, and the preview says a Leave out
will be visible. Rule 4's re-evaluation then applies only to entries never yet fed.

### 3. SHOULD-FIX. Counted signals are unspecified for unnamed work; "Step toward a goal" breaks rule 6, and live signals break the freeze
Where: §4.6 table (619-628), §11.4 ("the signals panel shows the counted signals", 1455), §11.5 rule 2 (1479:
counts "taken from the tags its tasks carry"), rule 6 (1502).

The public signals panel holds signals counted from the record (Outside deadline, His own commitment, Step toward a
goal, On short notice, Delivered). Rule 2 freezes only tag counts; counted signals are "computed on read, never
stored". The spec does not say whether a block feeds them.
- If computed live on block tasks: an effort-size edit, a `part_of` link added or removed, or a reopened task on a
  confidential project moves a public figure between versions with no new block, by one task. Rule 3's floor and the
  "whole block" property both fail.
- "Step toward a goal" from unnamed work says that an unnamed project has multi-step work, which rule 6 says unnamed
  work never feeds.
- "On short notice" counts unnamed work against firm due days; harmless only if frozen.

Fix: say it. Counted signals from unnamed work are computed once, at the block's Publish, stored in `other_json`
with the tag counts, and fed under rules 3 and 4 like any entry; "Step toward a goal" never takes unnamed work
(rule 6 names it). Test 7's "no public byte changes" part also edits a block task's size and links, not only its
tags.

### 4. SHOULD-FIX. A project that was `detail` and becomes `aggregate` names itself as part of Other, and its public profile tracks it
Where: §11.3 row "A project leaves Other" (1439), which covers aggregate to `none` and to `detail` only; §11.1.

Steps:
1. Project P is `detail`: the old versions show its name, finished tasks and top 5 skills.
2. He sets P to `aggregate`. P's line vanishes. Its tasks were never in a block, so they are "aggregate work no
   earlier Publish has counted" and go into the next block. In that version (or the first that passes) Other grows
   by about P's published size and the entries in P's published top 5 grow with it.
3. The reader now knows P is inside Other. Every later block that adds to P's known skills is P's activity (finding
   1, with the subject already given away by P's old detail page).

Fix: tasks already published under a detail name never join a block; they count as `none`. Only work P does after
the change is aggregate. The preview says, at the change: "A reader with the old versions knows this project's
skills and can watch them in Other work. To keep its later work unseen, set it to none." Name detail to aggregate as
a fourth case in the row.

### 5. SHOULD-FIX. The kinds panel's denominator is not defined, and the natural reading publishes what Leave out hides
Where: §13.2 `kinds` (1667: "Share of finished tasks per type; types under 5 % folded into 'Other kinds'"), §16.6
("every rate has its base"), §11.5 rules 3 and 4.

Kinds are shares. A block task whose kind is Left out, not yet allowed, or under the block's per-kind floor of 5 is
in the block's totals. If the builder keeps it in the kinds base (the base is "tagged finished tasks", which it is),
the shown shares no longer sum to 100 %, or the remainder is folded into "Other kinds". Either way the size of the
hidden unnamed kinds is published (as the gap, or as "Other kinds" growing in the version a block lands), which is
exactly what Leave out means to keep back. A single-kind confidential block (all "research") under Leave out would
show "Other kinds" jumping by about that block.

Fix: the kinds base counts named tagged tasks plus block tasks whose kind entry the block feeds (allowed or fed
without a tick, and at or above the per-block floor), and "Other kinds" folds only entries that are in that base.
Say what a kind's "own floor" is for rule 4 (it is undefined: the panel has a floor of 50; a kind has only the 5 %
fold); proposed: a kind is mostly unnamed when blocks supply half or more of its count, nothing else.

### 6. SHOULD-FIX. Allow and Leave out do not follow `retired_tags`; a Left-out entry's unnamed counts can reappear under another name
Where: §11.5 rule 2 ("mapped through the effective lists at each build, so a retired key follows its replacement",
1481), rule 4 (`state.stats.other_entries`, keying unstated, 1497), §6.2 (`retired_tags`).

Steps: skill A came mostly from a confidential project; he chose Leave out. Later he retires A into the broader B
(`skills.A: B`). The blocks' stored A counts now follow B. If B is mostly named it is fed without a tick (rule 5),
and A's unnamed counts reach the page under B, defeating his Leave out, with no question asked; the version shows B
jump by about A's unnamed count. The reverse (A allowed, B left out) is undefined. Blocks store counts per key, not
task sets, so a block task tagged both A and B is counted twice in B after the merge, and two sub-floor counts can
together cross the floor afterwards.

Fix: `other_entries` is keyed by list key and follows `retired_tags` too; unnamed counts move from a retired key to
its replacement only when both were fed (allowed or fed without a tick), else they drop. Blocks keep, privately, the
task ids per key (§13.4 already keeps which tasks a block counted) and a merged entry counts distinct tasks, with
the per-block floor applied to the distinct count.

### 7. SHOULD-FIX. A list entry born from a confidential project is accepted blind, and can reach the page with no tick
Where: §6.6 (919-942), §11.5 rule 5, §11.3 row "A tag name that names a client or product" (1442).

The model suggests a skill from a confidential client's recordings. Several recordings are several origins, so the
"3 tasks, 2 origins" bar is met by one client over two meetings. The name rules refuse project names, aliases and
counterpart words, not a client's product, tool or method name. The suggestion card shows the name and nothing
about which projects called for it. He accepts. Later runs tag a few named-project tasks with it (loose fits); once
named counts reach half, rule 5 feeds it without a tick and the name is public. The confirmation lists it as a name
appearing for the first time, but nothing says it came from confidential work; he judges a word he may not recognise
as the client's.

Fix: the suggestion card shows (privately) the projects of the tasks that called for it and marks "suggested from
work you do not show" when most are not `detail`; such an entry carries that mark into the preview and the first
appearance in the confirmation, and is held to rule 4's Allow whatever its share.

### 8. SHOULD-FIX. Class tests 7 and 9 would pass mutants that break the rules
Where: §20, tests 7 (2157-2165), 8 (2166-2169), 9 (2170-2178).

- Test 7's world tags the busy aggregate project "with a kind and a skill no named project has". Rule 4 keeps such
  entries closed unless allowed, and the test stores no Allow, so "each … by that block's count or not at all" is met
  by "not at all" every time. A mutant that feeds an allowed entry from aggregate tasks outside a published block
  survives. Store Allow for those entries in test 7, and add one entry that is mostly named (fed without a tick).
- No test checks per-entry dominance per block (finding 1): add "a block whose addition to an allowed entry is one
  project's is listed again and held by default".
- Missed mutants for test 9: the threshold flip of finding 2 (an entry fed without a tick that later crosses half);
  "≥ half" written as "> half" (no case sits exactly at half); `other_entries` keyed by public name or ordinal (a
  rename re-closes it or hands it to another entry); Allow / Leave out not following `retired_tags` (finding 6);
  the kinds base including Left-out tasks (finding 5).
- Missed by test 7's "retag … no public byte changes": a counted signal computed live on block tasks (finding 3);
  edit a block task's size and a `part_of` link too.
- Test 8 holds what it says. It cannot catch the block's landing as a clock (finding 1); that needs test 7's new
  case.

### 9. SHOULD-FIX. The resume export has no per-entry floor and takes any period
Where: §11.5 "The resume export" (1532-1536), §15 (1866-1873).

When the Other conditions pass for a period, `resume: aggregate` work counts with exact counts in kinds, skills and
signals, with no per-entry floor, no dominance rule and no Allow. A skill carried by one task of a confidential
project appears as "1"; the note at the top lists it, and the note is the first thing he trims before pasting into
another tool. The `stats_resume` tool takes any period, so a model helping him (or he himself) can ask month by
month and get one project's per-skill series at month precision, exact.

Fix: in the export, unnamed work feeds an entry only at 5 or more tasks in the period, and an entry whose unnamed
part is mostly one project is shown as named-only with the note "and more in work not named here" unless his public
Allow covers it; the unnamed part is given for periods of at least six months, else the note "not enough records
for Other work in this period".

### 10. SHOULD-FIX. A stranger's text in a confidential meeting can plant a public signal that no correction removes
Where: §6.4 "A hostile task text" (847-865), §11.4 (1454), §11.5 rule 2 ("a tag corrected after the block was
published moves no public figure"), §6.9.

A participant in the client's meetings says "I'll let him run it" in each; the run (one origin, all those tasks)
sets `led_others` on all of them. The gate is the latest check, measured over all projects (at most 15 positives per
signal sampled), so a cluster of planted positives in one confidential project can pass under a global 80 %. Once
the block is published the planted counts are frozen; correcting the tags afterwards changes nothing public; the
remedy, "Start Other work again", has its own disclosure cost. A check made after the block measures later tags, not
the frozen ones.

Fix: before a block is published, every model-read signal it would add must have been looked at: the preview lists,
per such signal, the block's tasks carrying it (privately) with Right / Wrong, or the block's signal counts wait for
the next check that sampled at least one of its tasks. Cheaper alternative: model-read signals take unnamed work only
after a check made after the block's newest task closed.

### 11. MINOR. Honesty to an employer: a skill can rest wholly on work nobody can ask about
Where: §11.5 rule 4, §16.7's third line (1921), §13.2 `skills`.

An allowed entry with no named support shows as "S: 20 or more", indistinguishable from a skill evidenced in named
projects. The fold's generic line ("where the author allowed it") does not tell a reader which entries he cannot
check; an employer who asks "where can I see S?" finds it in no project.

Fix: an entry whose shown figure rests wholly on unnamed work carries a fixed mark, "in work not named here" (from
`stats_public.WORDS`). It discloses only what rule 4's Allow already accepts (that unnamed work holds at least 5
tasks of S) plus that no named project holds it, which the projects panel already lets a careful reader suspect. Do
not mark "mostly" (that would publish the ratio).

### 12. MINOR. Ordinal keys over the whole list would mark hidden entries
Where: §11.2 step 3 (1410: "an ordinal in the order of its allowlisted public name").

If ordinals are assigned over every effective-list entry (allowlisted names), an entry not shown (Left out with no
named support, under its floor, or gated) leaves a gap: `s3` missing between `s2` and `s4` tells the reader an entry
exists there alphabetically, and its first appearance later fills the gap. Fix: ordinals are dense over the entries
present in that bundle and that period.

### 13. MINOR. Rule 4's "nearly all of it from one project" reads tasks' current projects
Where: §11.5 rule 4 (1493), §13.4 `other_json`.

The dominance said in the preview is worked out from the tasks a block counted. A task moved to another project
after the block changes the warning without changing the published figure, and a task moved into a `none` project
is still counted. Fix: store each block's per-entry counts per project at publish (privately) and read dominance
from that.

### 14. MINOR. Aggregate to detail must refuse Publish until "Start Other work again"
Where: §11.3 row "A project leaves Other" (1439: "the preview then asks for 'Start Other work again'").

"Asks" leaves a builder free to publish without it, which counts the project's block counts twice, in totals and in
every entry. Fix: Publish is refused (a reason in the preview) while a project counted in a block is `detail`, until
the reset is done.

### 15. MINOR. The 12-month line and the fold line must print on every build, Other or not
Where: §11.3 row "Differencing the two periods" (1438: the 12-month period "says 'Named projects only …'"), §16.7.

§16.7 makes the three fold lines unconditional. The 12-month panel's own "Named projects only. Other work is counted
in the all-time figures." is not said to be unconditional; printed only when aggregate work exists, its coming and
going tells the reader whether Other exists. Fix: print it whenever the 12-month view is drawn, and let test 9's
"fixed line on every build" cover it.

## Rules attacked and found sound

- Rule 1 (all time only; the 12-month figures read named projects only): sound against differencing the two
  periods; all time less 12 months mixes older named work with every block, with no month to split them.
- Rule 2's freeze, for tags: a retag or a correction of a block task moves nothing public. Sound for tags; not for
  counted signals (finding 3) or retirement (finding 6).
- Rule 3 (5 per entry per block) with the rounding: no public figure moves by one or two unnamed tasks; band and
  rounding steps combine without a finer reading I could find.
- Allow / Leave out as his own acts: a change is visible, as the spec says, and the preview tells him so before he
  publishes; the storing route has one caller. Sound as written (the automatic flip of finding 2 is the gap).
- The preview's private figures ("14 of 17", "nearly all of it from one project") and the confirmation's words: the
  allowlist of §11.2 keeps them out of the bundle; class test 1 reads the confirmation and the preview's answers.
- The method fold's fixed line: printed on every page whatever the configuration, so neither its presence nor its
  wording says anything about an install.
- Rule 6 for highlights, the months panel, coverage, "Since", the 12-month switch and multi-step work: the panel
  table (§13.2) reads detail only for each. Sound, except "Step toward a goal" (finding 3).
- Named projects' lists subtracted from the all-time lists: yields the unnamed mix at block precision, as §11.5
  says, for one version. Across versions it yields more (finding 1).
- "Start Other work again", aggregate to `none`, and `none` to aggregate: the costs the spec states are the costs I
  found; a `none` project newly aggregate joins with its whole history, which blurs rather than dates it.

## Verdict

D13 can be carried out as §11.5 intends, and most of its rules hold: all-time only, frozen blocks, the per-block
floor and his word by name close the period, retag and small-count attacks. But the spec's central claim, that two
versions differ only by blocks each publishable alone, is true of totals and false of entries: per-entry counts are
exempt from the dominance test, so an allowed entry's block-by-block growth dates one confidential project's work
by subject, and an entry can drop out by itself, retracting published figures. Stage 2 should not be built until
finding 1 (a per-block Add now / Hold for dominated entries) and findings 2 to 6 are written in, with tests 7 and 9
widened as finding 8 says; none of these removes a skill he asked to see.
