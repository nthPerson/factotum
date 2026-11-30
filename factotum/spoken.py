"""The Review card as sentences a voice can say (spoken Review, stage 2e, design §6.10). Stage 3 hands these to the
Claude app's voice mode as they are, so they are the product: what the item is, why it is in front of the owner and
the one fact that decides it, then the recommendation's basis and its yes-or-no question, each kept short enough to
follow by ear (a sentence of about 25 words at most, `say` at most MAX_SAY words, a list of at most three things).

Built only from the View's entry the pass already built (`review_pass._entry`, `_group_entry`) and `names` ({task id:
name} for a `Task-N` the words would name): never from HTML, never with a query. Pure.

Nothing this module returns, but `more.number`, holds `Task-N` or a bare task number, an id, a URL or anything
host-shaped, an email address, a score, a priority, an ISO date or time, markdown, emoji or a symbol. Text a model or a
stranger wrote (a proposal's reason, a suggestion's why, a mail's subject and sender, Slack text) and the owner's own
text go through `flat` / `subject` / `person`: line breaks removed, markdown removed, `Task-N` replaced by that task's
short name, every web and email address removed with the ripple guard's tested patterns, long hex runs and ids
removed, every pattern bounded, and a sentence holding a word the project never shows a person dropped whole. A
stranger's words are said inside quotes, as what they wrote, never as something to do. Every fixed sentence is in
TEMPLATES (the forbidden-words test reads them)."""
from __future__ import annotations

import re
import unicodedata
from datetime import date, datetime

from . import dates, definitions, plans
from .prompts import one_line
from .ripple import EMAIL_RE, _web_spans

MAX_SAY = 45                    # `say` is at most this many words and aims at about 25
SENTENCE_AIM = 25               # a sentence is built to stay under this many words
NAME_WORDS = 8                  # `short`: a task's name in at most this many words
SUBJECT_WORDS = 8               # a mail's subject
PERSON_WORDS = 6                # a display name
QUOTE_WORDS = 12                # a Slack message quoted
MORE_WORDS = 30                 # more.why, more.links, more.evidence
TEXT_SENTENCES, TEXT_WORDS = 3, 60      # more.text
INPUT_CAP = 4000                # what any one cleaning reads of a value

TEMPLATES = {
    # why it is here, at most five words; then ": <name>, due <day>, firm."
    "new": "New", "new_rec": "New from {whose} {title}", "new_rec_day": "New from {whose} recording", "new_rec_title": "New from the {title}",
    "new_recording": "New from a recording", "new_course": "New in {title}", "new_mail": "New from your mail", "new_canvas": "New from Canvas",
    "new_chat": "New from a chat", "new_hand": "New, added by hand", "new_slack": "New from Slack",
    "link_head": "Suggested link", "free_head": "Free now", "gone_head": "A task it waited on closed", "steps_head": "All steps done",
    "changed_head": "A linked task changed", "snooze_head": "Back from Later", "slipped_head": "Soft date slipped", "fading_head": "Fading",
    "last_call_head": "Last call", "back_head": "Back, mentioned again", "slack_head": "Mentioned in Slack",
    "due": "due {day}", "firm": "firm", "no_date": "no date", "quiet_since": "untouched since {day}",
    "fades": "It fades {on} unless you keep it.", "faded_due": "Its fade date has passed; it fades unless you keep it.", "lapses": "Its firm date has passed; it lapses unless you keep it.",
    "mail_on": "New mail on {name}.", "wrote_about": "{who} wrote about “{subject}”",
    "wrote": "{who} wrote", "replied_about": "{who} replied about “{subject}”", "maybe_from": "a mail that may be from {who}, about “{subject}”",
    "more_mail_1": "One more mail came in.", "more_mail_n": "{n} more mails came in.",
    "slack_wrote": "{who} wrote in {where}: “{text}”.", "slack_label": "A Slack message: “{text}”.",
    "mail_from": "A mail from {who}: “{subject}”.", "mail_from_bare": "A mail from {who}.", "looks_about": "It looks to be about {name}.",
    "suggests": "{by} suggests a change to {name}.", "would_mean": "It would mean {change}.", "suggests_also": "The {by} suggests {change}.",
    "more_suggestions": "And {n} more suggestions.",
    "mail_also": "A mail looks to be about it.",
    "planner": "Planner", "ripple": "Ripple", "planner_low": "planner", "ripple_low": "ripple",
    "links_1": "One link suggested: {a}.", "links_n": "{n} links suggested.", "links_first": "The first: {a}.", "links_second": "The second: {a}.",
    "links_more": "And {n} more.",
    "lp_step_of": "it is a step of {other}", "lp_has_step": "{other} is a step of it", "lp_waits": "it waits on {other}",
    "lp_frees": "{other} waits on it", "lp_same": "it may be the same task as {other}", "lp_related": "it is related to {other}",
    "is_done": "{other} is done.", "did_done": "is done", "did_dropped": "was dropped", "did_changed": "changed", "did_merged": "was merged",
    "did_reopened": "was reopened", "did_faded": "faded", "did_lapsed": "lapsed", "did_other": "changed",
    "text_updated": "Its text was brought up to date.",
    "card_mail": "From your mail: {who}, about “{subject}”.", "card_mail_bare": "From your mail: {who}.",
    "card_slack": "Mentioned in Slack: {who} wrote in {where}.", "card_slack_bare": "Mentioned in Slack.",
    "card_planner": "Planner suggests a task: {name}.", "card_ripple": "Ripple suggests a task: {name}.",
    "suggested_task": "Suggested task: {name}.", "suggested_quote": "Suggested task: “{name}”{due}.",
    "card_step": "It would be a step of {other}.", "card_waits": "It would wait on {other}.",
    "group_rec": "{n} new from {whose} {title}", "group_rec_day": "{n} new from {whose} recording", "group_rec_title": "{n} new from the {title}",
    "group_recording": "{n} new from a recording", "group_course": "{n} new in {title}", "group_thread": "{n} new from one mail thread",
    "group_new": "{n} new tasks", "group_decided": "{n} decided already", "group_all_due": "all due {day}", "group_both_due": "both due {day}",
    "group_other_1": "The other one: ", "group_other_n": "The other {n}: ", "group_then": "Then ", "group_more": "And {n} more.",
    "settled": "{name}: this one is settled.", "staged": "Staged already: {what}.", "answered": "Answered on another card.",
    "staged_keep": "kept", "staged_done": "done", "staged_drop": "dropped", "staged_later": "set for later", "staged_dismiss": "dismissed",
    "staged_create": "to be created", "staged_other": "decided",
    "q_task": "Keep, done, or drop?", "q_fading": "Keep, drop, or long-term?", "q_slipped": "Keep, later, or drop?",
    "q_snooze": "Keep, later again, or drop?", "q_last_call": "Done, keep, or drop?", "q_mail": "Done, keep, or later?",
    "q_gone": "Still needed? Keep, or drop?", "q_steps": "Done, or keep?", "q_merge": "Merge them, or not the same?",
    "q_new": "Keep, or drop?", "q_card": "Create it, or dismiss?", "q_group": "Keep them all, or one by one?", "q_decided": "Leave it as staged?",
    "q_link_any": "Link it, or not related?", "q_link_any_n": "Link the {nth}, or is the {nth} not related?",     # 2026-11-29: a link whose kind is not known
    # more
    "why_head": "It is here because {reasons}.", "why_card": "The suggestion says: {reason}", "why_group": "They are new, and came from one {what}.",
    "why_recording": "recording", "why_course": "course", "why_thread": "mail thread",
    "r_new": "it is new", "r_link_suggested": "a link is suggested", "r_thread_updated": "new mail came on its thread",
    "r_mentioned": "it was mentioned in Slack", "r_planner": "the planner suggests a change", "r_ripple": "a linked task's change suggests one",
    "r_freed": "what it waited on is done", "r_blocker_gone": "a task it waited on closed", "r_steps_done": "all its steps are done",
    "r_linked_changed": "a linked task changed", "r_snooze_over": "its Later day came", "r_slipped": "its soft date passed",
    "r_fading": "it has been quiet and will fade", "r_last_call": "its firm date passed", "r_back": "it was mentioned again after it faded",
    "r_other": "something on it changed", "r_none": "it was asked about",
    # stage 5: a hand-off to Claude Code ended. The head is Python's own label from the evidence row; the report is others' words
    "r_handoff": "a hand-off to Claude Code finished", "r_handoff_lost": "Factotum lost track of a hand-off to Claude Code", "handoff_head": "A hand-off to Claude Code finished",
    "handoff_said": "It reported “{text}”.", "handoff_none": "No report came back.", "q_handoff": "Done, keep, or later?",
    "link_step_of": "It is a step of {other}.", "link_has_step": "{other} is a step of it.", "link_waits": "It waits on {other}.",
    "link_frees": "{other} waits on it.", "no_links": "It has no links.",
    "ev_mail": "{who} wrote about “{subject}”, {day}.", "ev_slack": "{who} wrote in {where}: “{text}”.", "ev_label": "A message: “{text}”.",
    "ev_reason": "The {by} says: {reason}", "no_evidence": "Nothing else came in on it.",
    "number_task": "Task {n}", "number_tasks": "Tasks {list}", "number_card": "It has no number yet: it is a suggestion.",
    "this_task": "this task", "another_task": "another task", "someone": "someone",
    # the options in words
    "o_rec": "yes", "o_done": "done", "o_keep": "keep", "o_later": "later, with a day", "o_drop": "drop", "o_pin": "pin it to Top",
    "o_unpin": "take it off Top", "o_longterm": "long-term", "o_not_longterm": "not long-term", "o_create": "create it",
    "o_card_dismiss": "dismiss it", "o_keep_all": "keep them all", "o_undecide": "take it back",
    "o_link_1": "link it", "o_link_n": "link the {nth}", "o_not_related_1": "not related", "o_not_related_n": "the {nth} is not related",
    "o_merge_1": "merge them", "o_merge_n": "merge the {nth}", "o_same_1": "the same task", "o_same_n": "the {nth} is the same task",
    # the ways of a suggested link whose kind is not known (2026-11-29): "this one" is the card in front, "the other" the task
    # the suggestion names, on both cards; today's "a step of it" and "waits on it" stay sayable (`match.LINK_SYNONYMS`)
    "o_step_1": "this one is a step of the other", "o_has_step_1": "the other is a step of this one",
    "o_waits_1": "this one waits on the other", "o_frees_1": "the other waits on this one",
    "o_step_n": "for the {nth}, this one is a step of the other", "o_has_step_n": "for the {nth}, the other is a step of this one",
    "o_waits_n": "for the {nth}, this one waits on the other", "o_frees_n": "for the {nth}, the other waits on this one",
    "o_accept_1": "accept the change", "o_accept_n": "accept the {nth} change", "o_dismiss_1": "no to the change", "o_dismiss_n": "no to the {nth} change",
    "o_follow_1": "follow the thread", "o_follow_n": "follow the {nth} thread", "o_not_about_1": "not about this", "o_not_about_n": "the {nth} is not about this",
    "member": "the {nth}, {name}",
    # a change in words
    "c_due": "making it due {day}", "c_no_due": "removing its date", "c_snooze": "setting it aside until {day}", "c_project": "moving it to {project}",
    "c_rename": "renaming it", "c_text": "changing its text", "c_effort": "changing its effort", "c_who": "changing who it is with",
    "c_details": "changing its details", "c_done": "marking it done", "c_drop": "dropping it", "c_keep": "keeping it",
    "c_pin_top": "pinning it to Top", "c_unpin": "taking it off Top", "c_longterm": "marking it long-term", "c_reminder": "adding a reminder",
    "c_reminder_at": "adding a reminder for {day}", "c_add_note": "adding a note", "c_step_of": "making it a step of {other}",
    "c_waits_on": "making it wait on {other}", "c_unlink": "unlinking it from {other}", "c_merge": "merging it into {other}",
    "c_has_step": "making {other} a step of it", "c_frees": "making {other} wait on it",      # 2026-11-29: a link row on the other task
    "c_reopen": "reopening it", "c_follow": "following its mail thread", "c_create": "making a new task", "c_other": "changing it",
    # --- a task and a list (the assistant, stage 0, design §5.9; N3 §2.7a as it stands, then the plan's and the builder's words)
    # a task line: "{name}{fact}{extra}." then at most one why
    "v_line": "{name}{fact}.",
    "v_f_overdue": ", was due {day}, firm", "v_f_due": ", due {day}", "v_f_due_firm": ", due {day}, firm",
    "v_f_slipped": ", its soft date was {day}", "v_f_none": ", no date",
    "v_f_planned": ", planned for {day}", "v_f_planned_past": ", it was planned for {day}",
    "v_f_size": ", sized {size}", "v_f_waits": ", waiting on {person}", "v_f_owed": ", {person} expects it", "v_f_later": ", set aside until {day}",
    "v_w_top": "It's {nth} on your Top list.", "v_w_manual": "You marked it high priority.", "v_w_needed": "It's needed by {day}, for {name}.", "v_w_needed_past": "It was needed by {day}, for {name}.",
    "v_w_frees_1": "One task waits on it, {name}.", "v_w_frees_n": "{n} tasks wait on it.", "v_w_owed": "{person} expects it.",
    "v_w_quick": "It's small and due soon.", "v_w_start": "It's large and due within a week.", "v_w_mentions": "It came up {n} times.",
    "v_w_weight": "{project} counts for more.",
    # after a pick; after a list; "more" read past the end
    "v_more_after_1": "One more after this one.", "v_more_after_n": "{n} more after this one.",
    "v_more_after_due_1": "One more due {window} after this one.", "v_more_after_due_n": "{n} more due {window} after this one.",
    "v_only_due": "That is the only one due {window}.", "v_more": "And {n} more.", "v_no_more": "There are no more.",
    # heads
    "v_h_due": "{n} due {window}.", "v_h_due_1": "One due {window}.",
    # no head relies on a colon (a voice does not pause at one): a head ends in a full stop and its names are a sentence of their own
    "v_h_overdue": "{n} overdue.", "v_h_overdue_1": "One overdue.", "v_h_then": "Then {n} due {window}.",
    "v_h_project": "{n} open for {project}.", "v_h_project_loose": "I took that as {project}. {n} open.", "v_took": "I took that as {name}.",
    "v_h_waiting": "{n} wait on someone.", "v_h_waiting_1": "One waits on someone.",
    "v_h_waiting_who": "{n} wait on {person}.", "v_h_waiting_who_1": "One waits on {person}.",
    "v_h_owed": "{n} that someone expects from you.", "v_h_owed_who": "{n} that {person} expects.",
    "v_h_top": "{n} on your Top list.", "v_h_later": "{n} set for later.",
    "v_h_slipped": "{n} soft dates have passed.", "v_h_slipped_1": "One soft date has passed.",
    "v_h_freed": "{n} free now.", "v_h_added": "{n} added {window}.",
    "v_h_planned": "{n} planned {window}.", "v_h_planned_1": "One planned {window}.",
    # the view `day` (calendar edit and Talk, 2026-11-28): its events first, each title quoted (others' words), then its head
    "v_h_day": "{n} due or planned {window}.", "v_h_day_1": "One due or planned {window}.",
    "v_ev_1": "One event, {evs}.", "v_ev": "{n} events, {evs}.", "v_ev_more": "{n} events, {evs}, and {m} more.",
    "v_ev_at": "{title} at {time}", "v_ev_all_day": "{title}, all day",
    "v_ev_bare_1": "One event.", "v_ev_bare": "{n} events.",       # V2's fix round: events none of whose titles can be said
    "v_h_open": "{n} open tasks.", "v_h_open_1": "One open task.",
    "v_h_search": "I searched for {words}. {n} found.", "v_h_search_1": "I searched for {words}. One found.",
    "v_h_search_bare": "{n} match your search.", "v_h_search_bare_1": "One matches your search.",
    "v_h_ready": "{n} ready now.", "v_h_fits": "{n} fit in {minutes}.", "v_h_fits_1": "One fits in {minutes}.",
    # nothing found
    "v_none_most_important": "Nothing open is ready to work on.", "v_none_ready": "Nothing is ready now.",
    "v_none_overdue": "Nothing firm is overdue.", "v_none_due": "Nothing is due {window}.", "v_none_project": "Nothing open for {project}.",
    "v_none_fits": "Nothing sized for {minutes} is open.",
    "v_none_waiting": "No one is listed as waiting.", "v_none_waiting_who": "Nothing waits on {person}.",
    "v_none_owed": "Nobody is waiting on you.", "v_none_owed_who": "Nothing open that {person} expects.",
    "v_none_top": "Nothing is pinned.", "v_none_slipped": "No soft dates have passed.", "v_none_later": "Nothing is set for later.",
    "v_none_freed": "Nothing was freed in the last seven days.", "v_none_freed_in": "Nothing was freed {window}.", "v_none_added": "Nothing was added {window}.", "v_none_all_open": "No open tasks.",
    "v_none_planned": "Nothing is planned {window}.", "v_none_day": "Nothing is due or planned {window}.",
    "v_none_search": "I searched for {words}. Nothing open matches.", "v_none_search_bare": "Nothing open matches your search.",
    "v_none_quick": "None of these has a size yet.", "v_h_quick": "{n} with a size, the quickest first.",
    "v_no_list_quick": "There is no list to pick from yet. Ask for one first.",
    # left out
    "v_l_later": "{n} more set for later.", "v_l_person": "{n} more wait on someone.", "v_l_person_1": "One more waits on {person}.",
    "v_l_task": "{n} more wait on another task.", "v_l_task_1": "One more waits on another task.",
    "v_l_slipped": "And {n} soft dates have passed.", "v_l_slipped_1": "And one soft date has passed.",
    "v_l_unsized": "{n} have no size yet.", "v_l_unsized_1": "One has no size yet.",
    "v_l_next_size": "{n} sized {size} would take longer.", "v_l_next_size_1": "One sized {size} would take longer.",
    "v_l_many": "{n} more are set aside or waiting.",
    # left out, after a "Nothing …" sentence: nothing was listed for them to be more than
    "v_l0_later": "{n} are set for later.", "v_l0_later_1": "One is set for later.", "v_l0_person": "{n} wait on someone.",
    "v_l0_person_1": "One waits on {person}.", "v_l0_task": "{n} wait on another task.", "v_l0_task_1": "One waits on another task.",
    "v_l0_many": "{n} are set aside or waiting.",
    # a day said with its verb in the two views that look back (a bare day after a name is heard as its due day)
    "v_d_added": "{name}, added {day}", "v_d_freed": "{name}, free since {day}", "v_d_planned": "{name}, {day}",
    "v_past_only_added": "I can say what was added today, yesterday, or in the last few days.",
    "v_past_only_freed": "I can say what was freed today, yesterday, or in the last few days.",
    # minutes, windows, sizes
    "v_minutes": "{n} minutes", "v_minute_1": "one minute", "v_hour": "an hour", "v_hours": "{n} hours",
    "v_hour_half": "an hour and a half", "v_hours_half": "{n} and a half hours", "v_hm": "{hours} and {minutes}",
    "v_win_today": "today", "v_win_tomorrow": "tomorrow", "v_win_week": "in the next seven days", "v_win_days": "in the next {n} days",
    "v_win_by": "by {day}", "v_win_on": "on {day}", "v_win_span": "from {start} to {end}", "v_win_month": "by the end of the month",
    "v_win_yesterday": "yesterday", "v_win_back_week": "in the last seven days", "v_win_back": "in the last {n} days",
    "v_sz_XS": "extra small", "v_sz_S": "small", "v_sz_M": "medium", "v_sz_L": "large",
    "v_unnamed": "a task with no name", "v_task_named": "the task {name}",
    # --- task stats 1f: a follow-up question on Review (a finished or dropped task: how long it took, why it went); the
    # elapsed time is never said, and every answer's words are an `o_` template the matcher reads (`match.TEMPLATE_WORDS`)
    # (2026-11-27, the owner's request: the project is said when the task has one, and the time question no longer reads
    # its six answers, which are said when he asks for the options, `q_took_options`)
    "f_took": "A question about finished work from the {project} project: {name}, done {day}.",
    "f_took_bare": "A question about finished work from the {project} project: {name}.",
    "f_dropped": "A question about a dropped task from the {project} project: {name}, dropped {day}.",
    "f_dropped_bare": "A question about a dropped task from the {project} project: {name}.",
    "f_took_plain": "A question about finished work: {name}, done {day}.", "f_took_plain_bare": "A question about finished work: {name}.",
    "f_dropped_plain": "A question about a dropped task: {name}, dropped {day}.", "f_dropped_plain_bare": "A question about a dropped task: {name}.",
    "q_took": "About how much of your own time did it take?",
    "q_took_options": "Under half an hour, about an hour, a few hours, about a day, a few days, or a week or more.",
    "q_dropped": "Why did it go? Not needed any more, someone else did it, no time for it, decided against it, or it wasn't a real task.",
    "why_took": "It is here because you finished it, and Factotum asks how long some finished tasks took.",
    "why_dropped": "It is here because you dropped it, and Factotum asks why some dropped tasks went.",
    "staged_answered": "answered",
    "o_under_30": "under half an hour", "o_hour": "about an hour", "o_few_hours": "a few hours", "o_day": "about a day",
    "o_few_days": "a few days", "o_week_plus": "a week or more",
    "o_not_needed": "not needed any more", "o_someone_else": "someone else did it", "o_no_time": "no time for it",
    "o_decided_against": "decided against it", "o_not_real": "it wasn't a real task",
    "o_unsure": "not sure",
    # --- task stats 1t: a question about a tag (the kind of work Factotum filed a finished task under, or one signal it
    # marked), read in the 2026-11-27 card's style; the kinds are never read on the card (said only after "not right",
    # `review_mcp.SAID["which_kind"]`), and a kind's name is his config's word, said as configured
    "f_tag": "A question about a tag from the {project} project: {name}, done {day}.",
    "f_tag_bare": "A question about a tag from the {project} project: {name}.",
    "f_tag_plain": "A question about a tag: {name}, done {day}.", "f_tag_plain_bare": "A question about a tag: {name}.",
    "tag_filed": "Factotum filed it as {kind}.",
    "tag_marked": "Factotum marked it: {signal}.",
    "tag_no_kind": "Factotum found no kind for it.",
    "q_tag": "Right, or not right? You can also say the kind it was.",
    "q_tag_signal": "Right, or not right?",
    "q_tag_no_kind": "Which kind was it?",
    "why_tag_unproven": "It is here because Factotum has too few of your answers about this tag to trust it yet.",
    "why_tag_weak": "It is here because your answers show Factotum often gets this tag wrong.",
    "why_tag_nothing_fits": "It is here because Factotum found no kind for it.",
    "o_right": "right", "o_not_right": "not right", "o_none": "none of them",
    "kind_was": "it was {kind}",
    # --- task stats 1s, Task 3: the sentences of the Stats tab and of the voice, filled by `stats_words` (digits on the page, number words aloud)
    "st_span": "{from} to {to}.",
    "st_span_one": "{day}.",
    "st_span_all": "All time, since {from}.",
    "st_span_before": "Compared with the {n} days before, {from} to {to}.",
    "st_history": "History since {day}, before that imported from Notion.",
    "st_history_none": "All of it imported from Notion, history is kept since {day}.",
    "st_flow": "{came} came in, {finished} finished, {dropped} dropped and {let_go} let go.",
    "st_flow_open": "{open} open now, {overdue} of them overdue.",
    "st_flow_start": "{n} open on {day}.",
    "st_flow_start_rebuilt": "About {n} open on {day}, rebuilt, because the nightly record began on {since}.",
    "st_flow_marks": "On {day}, {sorted} tasks were sorted by the import and {changeover} were closed when the list was moved. Each is counted once and never drawn as work.",
    "st_flow_apart": "Apart from these, {multi} tasks with steps and {longterm} long-term goals, under Multi-step work.",
    "st_out_head": "Outside deadlines, {came} came due.",
    "st_own_head": "Your own commitments, {came} came due.",
    "st_rate": "{a} of {b} on time, and {c} within a day.",
    "st_rate_counts": "{a} of {b} on time, and {c} within a day. Under ten resolved, so counts only, no rate.",
    "st_rest": "{late} late, {missed} missed, {aside} set aside ahead of time, {after} dropped after the day passed, {lapsed} let lapse.",
    "st_not_in_rate": "Not in the rate, {day_unknown} finished with the day unknown, {how_unknown} finished with how unknown, {drop_unknown} dropped with the day unknown, {open} still open, {not_judged} not judged, the outcome unknown.",
    "st_none_outside": "No outside deadline came due.",
    "st_none_own": "Nothing you had taken on came due.",
    "st_late_days": "The latest was {n} days late.",
    "st_missed_means": "Missed means a Canvas item graded with no credit and nothing handed in.",
    "st_never_added": "The two are never added together. Outside deadlines are mostly coursework, judged by the day a sweep saw them.",
    "st_imported_days": "{n} of these closed in Notion, so their day is the one a tool recorded there.",
    "st_moved": "{ahead} dates moved ahead of time, {after} moved after they passed.",
    "st_heard": "{n} firm dates came from a recording, a sweep or the import and were never taken on, so they are not commitments.",
    "st_heard_one": "{n} firm date came from a recording, a sweep or the import and was never taken on, so it is not a commitment.",
    "st_undated": "Undated commitments, by the day they closed, {done} done, {dropped} dropped, {let_go} let go and {open} open.",
    "st_why": "Why dropped, by your answers, {not_needed} not needed any more, {someone_else} someone else did it, {no_time} no time for it, {decided_against} decided against it, {unsure} not sure, and {unanswered} not answered.",
    "st_where_start": "Estimated from task sizes, not yet checked against your answers. Five answers a size are needed, you have given {n}.",
    "st_where_checked": "Estimated from task sizes, checked against {n} of your answers.",
    "st_where_base": "Among the {n} finished tasks sized below large.",
    "st_where_base_all": "Among the {n} finished tasks with a size.",
    "st_where_hours": "{amount} hours over the tasks below large, plus {large} large tasks, from a few days to several weeks each, not in the hours.",
    "st_where_hours_all": "{amount} hours, large tasks included, from your answers.",
    "st_where_hours_checked": "{amount} hours, from your answers.",
    "st_where_hours_start": "{amount} hours, estimated from task sizes.",
    "st_where_about": "About {lo} to {hi}",
    "st_where_under": "Under {n}",
    "st_where_up_to": "Up to about {hi}",
    "st_where_at_least": "At least {lo} hours, because one answer or more was a week or more.",
    "st_where_order": "Most went to {first}, then {second}.",
    "st_meetings": "Recorded meetings, {h} hours. That is their length, not time on the tasks, and it is never added in.",
    "st_meetings_none": "No recorded meeting with a known length in this period.",
    "st_claude_code": "Claude Code ran {h} hours on your tasks, in {n} hand-offs. That is Claude's time, never yours.",
    "st_claude_code_runs": "Claude Code ran on your tasks in {n} hand-offs.",
    "st_multi": "{n} tasks with steps, {reached} reached in this period, {marked} marked Long-term.",
    "st_multi_steps": "{closed} of {total} steps closed in this period.",
    "st_multi_open": "{closed} of {n} steps, at least {d} days so far, recorded {day}.",
    "st_multi_reached": "Reached {day}, {d} days from the first step, recorded {day2}.",
    "st_multi_same": "Recorded and reached within {d} days.",
    "st_multi_alone": "Long-term goals without steps, {n}, in progress.",
    "st_sources_row": "{n} tasks, {finished} finished, {dropped} dropped, {let_go} let go, {open} open.",
    "st_sources_rec": "{r} recordings made {n} tasks, half of them {m} or fewer. The most from one was {x}, of which {f} are finished.",
    "st_sources_not_real": "Not a real task, by your answers, {n}.",
    "st_days_base": "For the {n} tasks you learned of in this period, open ones kept in as still open. In days only, never hours.",
    "st_days_row": "Half in {m} days, four in five in {p}.",
    "st_days_row_open": "Half in {m} days, four in five not yet.",
    "st_days_open": "Still open after {d} days, {n} of {of}.",
    "st_days_lag": "A close is recorded when a sweep or your next Review sees it.",
    "st_days_left_out": "Left out, {n} closes with no day.",
    "st_closes_caption": "When a close was recorded, by a tap, a sweep or a Review, not when the work was done.",
    "st_closes_hours": "Most between {h1} and {h2}, {n} closes.",
    "st_sittings": "{n} Review sittings a week since {day}, and half looked at {m} items or fewer.",
    "st_voice": "{review} Review aloud sessions and {talk} Talk sessions since {day}.",
    "st_applies": "{v} of {n} Applies by voice, the rest by hand.",
    "st_followups": "Follow-up questions on Review, {made} made, {answered} answered, {unsure} not sure, {passed} ran out and {waiting} waiting.",
    "st_people": "You owe work to {n} people, {new} of them new, and wait on {w}.",
    "st_owed": "{n} tasks owed, {finished} finished, {dropped} dropped and {open} open.",
    "st_people_note": "Names as the records wrote them. Private, never in a public page or a resume.",
    "st_proposed": "{offered} offered, {accepted} accepted.",
    "st_cards": "Cards from the assistant, {made} made, {accepted} accepted, {discarded} discarded and {expired} expired.",
    "st_staged": "Rows the voice model staged that you applied, {n}.",
    "st_lookups": "Web lookups, {asked} asked, {first} asked first and {sent} sent.",
    "st_lookups_none": "Web lookups, none yet.",
    "st_left": "What left the machine, {n}. Log, What left, has the rows.",
    "st_handoffs": "Hand-offs, {drafted} drafted, {copied} copied, {sent} sent, {approved} approved, {refused} refused by you and {finished} finished.",
    "st_too_few": "All counts, too few for any rate.",
    "st_est_intro": "Line by line as your answers arrive. Your answers set these ranges, and nothing else changes.",
    "st_est_size": "{size} tasks, {n} answers, {from} to {to}.",
    "st_est_size_one": "{size} tasks, {n} answers, all {bucket}.",
    "st_est_meant": "The capture prompt means {meant} by {size}.",
    "st_est_large": "Large tasks, {n} answers. Five are needed before large tasks get a range.",
    "st_est_longest": "Your longest answered task, Task {id}, {bucket}, finished {d} days after you learned of it. Two different things.",
    "st_cur_lived": "Longest-lived task finished, Task {id}, {d} days from asked to finished.",
    "st_cur_fast": "Fastest firm turnaround, Task {id}, finished {d} days after it was asked.",
    "st_cur_fast_same": "Fastest firm turnaround, Task {id}, finished the day it was asked.",
    "st_cur_mentioned": "Most mentioned, Task {id}, in {n} recordings.",
    "st_cur_recording": "The recording with the most actions made {n}, of which {f} are finished.",
    "st_cur_same_day_out": "Outside deadlines finished on the very day, {n} of {of}.",
    "st_cur_same_day_own": "Your own commitments finished on the very day, {n} of {of}.",
    "st_cur_answered": "The longest task you answered for, Task {id}, {bucket}.",
    "st_none": "Not enough records yet. Kept since {day}.",
    "st_none_answers": "Not enough records yet. Kept since your first answer.",
    "st_reviews_none": "No Review sitting in this period.",
    "st_tags_later": "Kinds of work, skills and signals come once your tasks are tagged.",
    "st_more": "More on the Stats tab.",
    "st_list": "{n} finished tasks you have not answered for. About how much of your own time each took, one tap saves it, with Undo.",
    "st_list_none": "Every finished task in this period has an answer.",
    # --- task stats 1v, Task 1: stats by voice, the spoken span, comparisons, one project and at most two names (`stats_words`)
    "st_v_today": "Today.",
    "st_v_yesterday": "Yesterday.",
    "st_v_since": "Since {weekday}.",
    "st_v_since_day": "Since {day}.",
    "st_v_month_so_far": "So far this month.",
    "st_v_month": "In {month}.",
    "st_v_year_so_far": "So far this year.",
    "st_v_year": "In {year}.",
    "st_v_last_week": "Last week, {from} to {to}.",
    "st_v_against": "{a}, against {b}.",
    "st_v_finished_vs": "You finished {a}, against {b}.",
    "st_v_came_vs": "{a} came in, against {b}.",
    "st_v_dropped_vs": "You dropped {a}, against {b}.",
    "st_v_out_vs": "Outside deadlines, {a} of {b} on time and {c} within a day, against {d} of {e} and {f}.",
    "st_v_own_vs": "Your own commitments, {a} of {b} on time and {c} within a day, against {d} of {e} and {f}.",
    "st_v_out_vs_none": "Outside deadlines, nothing came due in one of the two.",
    "st_v_own_vs_none": "Your own commitments, nothing came due in one of the two.",
    "st_v_out_vs_open": "Outside deadlines, in one of the two no outcome is known for what came due.",
    "st_v_own_vs_open": "Your own commitments, in one of the two no outcome is known for what came due.",
    "st_v_project_none": "Nothing for {project} in this period.",
    "st_v_wait_one": "You wait most on {a}.",
    "st_v_wait_two": "You wait most on {a} and {b}.",
    "st_v_no_split": "That one has no split by project. More on the Stats tab.",
    "st_v_no_compare": "Only finished work and follow-through are compared by voice. More on the Stats tab.",
    # --- task stats 1v, the fix pass: a split with nothing past its day, a span compared with itself, a span before the records
    "st_v_past_none": "Nothing went past its day in any of them.",
    "st_v_same_span": "That is the same span.",
    "st_v_before_records": "There are no records that far back.",
    "st_v_in_all": "In all.",
    "st_v_out_vs_kept": "Outside deadlines, not enough records yet in one of the two. Kept since {day}.",
    "st_v_own_vs_kept": "Your own commitments, not enough records yet in one of the two. Kept since {day}.",
    # --- task stats 1b, Task 4: kinds, skills and signals, on the page and aloud, once tasks are tagged (`stats_words`)
    "st_tagged_kind": "{n} of {of} tasks closed in this period have a kind.",                # the fix pass, F4: one count, one list
    "st_tagged_skills": "{n} of {of} tasks closed in this period have their skills set.",
    "st_tagged_signals": "{n} of {of} tasks closed in this period have their signals set.",
    "st_kinds": "Of the {n} finished tasks with a kind, most were {first}, then {second}.",
    "st_kinds_one": "Of the {n} finished tasks with a kind, most were {first}.",
    "st_kinds_none": "No finished task in this period has a kind yet.",
    "st_kinds_effort": "Most estimated effort went to {first}, then {second}.",
    "st_skills": "The skills seen most, {first} in {a} finished tasks, then {second} in {b}.",
    "st_skills_one": "The skill seen most, {first} in {a} finished tasks.",
    "st_skills_none": "No finished task in this period has a skill yet.",
    "st_signals": "The signals seen most, {first} in {a} finished tasks, then {second} in {b}.",
    "st_signals_one": "The signal seen most, {first} in {a} finished tasks.",
    "st_signals_none": "No finished task in this period has a signal yet.",
    "st_several_each": "A task with several counts once under each, so the rows do not add up to the total.",
    "st_dropped_by_kind": "Dropped, most often {first}, {a} tasks.",
}
T = TEMPLATES

FORBIDDEN = re.compile(r"\bblocked\b|\bdependenc", re.I)          # the words no person or agent reads (CLAUDE.md, 2026-11-10)
TASK_REF = re.compile(r"\bTask-([0-9]{1,9})\b")
_BREAKS = re.compile(r"[\r\n\x0b\x0c\x1c-\x1e\x85  ]")
_MD_LINE = re.compile(r"^[ \t]{0,8}(?:#{1,6}|[-*+>•]|[0-9]{1,3}[.)])[ \t]{1,8}")
_MD_LINK = re.compile(r"!?\[([^\]\n]{0,200})\]\([^)\n]{0,2000}\)")
_UUID = re.compile(r"\b[0-9A-Fa-f]{8}-[0-9A-Fa-f]{4}-[0-9A-Fa-f]{4}-[0-9A-Fa-f]{4}-[0-9A-Fa-f]{12}\b")
_HEXISH = re.compile(r"\b(?:0[xX])?[A-Za-z]{0,8}_?[0-9A-Fa-f]{12,64}\b")
_LONG_DIGITS = re.compile(r"\b[0-9]{9,40}\b")
_ISO = re.compile(r"\b([0-9]{4}-[0-9]{2}-[0-9]{2})(?:[T ]([0-9]{2}:[0-9]{2})(?::[0-9]{2}(?:\.[0-9]{1,6})?)?(?:Z|[+-][0-9]{2}:?[0-9]{2})?)?\b")
_SLASH_WORDS = re.compile(r"(?<=[A-Za-z])/(?=[A-Za-z])")
_WEEKDAY_ABBR = {"mon": 0, "tue": 1, "tues": 1, "wed": 2, "thu": 3, "thur": 3, "thurs": 3, "fri": 4, "sat": 5, "sun": 6}
_MONTH_ABBR = {m.lower()[:3]: i for i, m in enumerate(dates.MONTH_NAMES)} | {"sept": 8}
_MONTH_DAY = re.compile(r"\b(?:(Mon|Tues?|Wed|Thu(?:rs?)?|Fri|Sat|Sun)\.?,?\s{1,3})?"
                        r"(Jan(?:uary)?|Feb(?:ruary)?|Mar(?:ch)?|Apr(?:il)?|May|June?|July?|Aug(?:ust)?|Sept?(?:ember)?|Oct(?:ober)?|Nov(?:ember)?|Dec(?:ember)?)"
                        r"\.?\s{1,3}([0-9]{1,2})(?:st|nd|rd|th)?\b")
_ARROW = re.compile(r"\s{0,3}(?:->|=>|→|⇒)\s{0,3}")
_DROP_CHARS = re.compile(r"[*`_#~^|<>\[\]{}\\=]")
_EMPTY_BRACKETS = re.compile(r"[(\[{][\s,;:.]{0,20}[)\]}]")
_SPACE_PUNCT = re.compile(r"\s{1,40}([.,;:!?])")
_REPEAT_PUNCT = re.compile(r"([.,;:])(?:\s{0,3}[.,;:]){1,20}")
_SENTENCES = re.compile(r"(?<=[.!?])\s+")
_PARENS = re.compile(r"\([^()]{0,200}\)|\[[^\[\]]{0,200}\]")
_WORD_HYPHEN = re.compile(r"(?<=[A-Za-z])-(?=[A-Za-z])")
_PERSON = re.compile(r'^\s{0,8}"?([^<>"]{0,120}?)"?\s{0,8}<([^<>]{0,320})>\s{0,8}$')
_SUBJECT_PREFIX = re.compile(r"^\s{0,4}(?:re|fwd?|fw|aw|wg|sv)\s{0,2}:\s{0,4}", re.I)
_SUBJECT_CUT = re.compile(r"\s(?:@|\||–|—|-)\s")
# Quote marks in what a stranger wrote: they could close the “…” it is said inside (review 2026-11-20). An apostrophe
# inside a word (O'Brien, don't) stays.
_QUOTES = re.compile("[\"“”„‟«»‹›`´]|(?<![A-Za-z])['‘’‚‛]|['‘’‚‛](?![A-Za-z])")
_DANGLING = re.compile(r"\b(?:on|with|for|to|of|from|about|after|before|by|under|in)\s{1,3}(?=(?:and|or)\b|[,.;:]|$)", re.I)
_MD_DATE = re.compile(r"\b[0-9]{1,2}/[0-9]{1,2}(?:/[0-9]{2,4})?\b")
SHOUTING = {"TOMORROW", "TODAY", "TONIGHT", "URGENT", "REMINDER", "IMPORTANT", "DEADLINE", "NOW", "FREE", "ACTION", "REQUIRED",
            "LAST", "CHANCE", "FINAL", "NEW", "WEEK", "THIS", "NEXT", "DUE", "SOON", "PLEASE", "READ", "OPEN"}
SMALL = {"a", "an", "and", "as", "at", "by", "for", "from", "in", "of", "on", "or", "the", "to", "which", "with", "that", "but",
         "is", "are", "my", "his", "her", "their", "its", "your", "our", "into", "per", "via", "than", "so", "if", "be", "was", "were"}
# A name is cut before one of these when at least four words stand before it ("Send the screenshots for terrain selection").
CLAUSE = {"per", "before", "after", "for", "via", "across", "by", "so", "because", "once", "when", "while", "until", "if", "at",
          "with", "about", "including", "using", "during", "since", "within", "due"}
LONG_CLAUSE = {"for", "with"}     # these two only after five words ("Find a working link for the lab pads" keeps its object)
# Generic words of a recording's title, said in lower case ("yesterday's project meeting").
GENERIC = {"meeting", "project", "research", "lab", "team", "call", "sync", "standup", "weekly", "daily", "monthly", "interview",
           "lecture", "class", "discussion", "review", "workshop", "seminar", "office", "hours", "group", "planning", "update",
           "notes", "session", "chat", "talk", "recording", "conversation", "check-in", "one-on-one"}
_ONES = ["zero", "one", "two", "three", "four", "five", "six", "seven", "eight", "nine", "ten", "eleven", "twelve", "thirteen",
         "fourteen", "fifteen", "sixteen", "seventeen", "eighteen", "nineteen"]
_TENS = ["", "", "twenty", "thirty", "forty", "fifty", "sixty", "seventy", "eighty", "ninety"]


# --- small words -----------------------------------------------------------------------------------------------

def count_words(n: int) -> str:
    """0 to 99 in words ("forty-nine"); larger numbers as digits."""
    if 0 <= n < 20:
        return _ONES[n]
    if 20 <= n < 100:
        return _TENS[n // 10] + ("-" + _ONES[n % 10] if n % 10 else "")
    return str(n)


def number_words(n: int) -> str:
    """A task's number as a person reads it: "forty-nine", "four seventy-seven", "four oh five", "four hundred",
    "twelve thirty-four"."""
    if n < 100:
        return count_words(n)
    if n < 1000:
        h, r = divmod(n, 100)
        return f"{_ONES[h]} hundred" if r == 0 else f"{_ONES[h]} oh {_ONES[r]}" if r < 10 else f"{_ONES[h]} {count_words(r)}"
    if n < 10000:
        h, r = divmod(n, 100)
        return f"{count_words(h)} hundred" if r == 0 else f"{count_words(h)} oh {_ONES[r]}" if r < 10 else f"{count_words(h)} {count_words(r)}"
    return str(n)


def _cap(s: str) -> str:
    return s[:1].upper() + s[1:]


def _lcfirst(s: str) -> str:
    """The first letter in lower case, unless the first word is written in capitals (an acronym: "RSVP for …")."""
    return s if len(s) > 1 and s[:2].isupper() else s[:1].lower() + s[1:]


def _words(s: str) -> int:
    return len(s.split())


def _trim_small(ws: list[str]) -> list[str]:
    ws = [w for w in ws]
    while ws and (ws[-1].lower().strip(".,;:!?") in SMALL or not ws[-1].strip(".,;:!?-–—'")):
        ws.pop()
    if ws:
        ws[-1] = ws[-1].rstrip(".,;:!?-–—")
    return ws


# --- cleaning ---------------------------------------------------------------------------------------------------

def _absolute_day(d: str, hm: str | None) -> str:
    """An ISO date with no Review's day to say it from: "November twenty-fourth" (at 2 PM)."""
    try:
        x = date.fromisoformat(d)
    except ValueError:
        return ""
    out = f"{dates.MONTH_NAMES[x.month - 1]} {dates.ordinal_words(x.day)}"
    if hm:
        h, m = (int(p) for p in hm.split(":"))
        if h < 24 and m < 60:
            out += " at " + dates.say_time(h, m)
    return out


def _month_day(m: re.Match) -> str:
    """"Thu Nov 19" → "Thursday, November nineteenth"; "Nov. 20" → "November twentieth"."""
    mo, day = _MONTH_ABBR.get(m.group(2).lower()[:4] if m.group(2).lower().startswith("sept") else m.group(2).lower()[:3]), int(m.group(3))
    if mo is None or not 1 <= day <= 31:
        return m.group(0)
    wd = _WEEKDAY_ABBR.get((m.group(1) or "").lower())
    return (f"{dates.DAY_NAMES[wd]}, " if wd is not None else "") + f"{dates.MONTH_NAMES[mo]} {dates.ordinal_words(day)}"


def _scrub(text, *, names=None, today: date | None = None, own: int | None = None, refs: str = "name") -> str:
    """One line of text with everything a voice must not say taken out (the rules in the module's docstring); no cut.
    `refs`: "name" says a `Task-N` as that task's short name ("this task" for `own`, "another task" when unknown),
    "drop" removes it."""
    s = str(text if text is not None else "")[:INPUT_CAP]
    lines = [ln.strip() for ln in _BREAKS.split(s.replace("\r\n", "\n"))]
    lines = [_MD_LINE.sub("", ln) for ln in lines if ln]
    s = " ".join(ln if i == len(lines) - 1 or ln[-1:] in ".!?:;," else ln + "." for i, ln in enumerate(lines))
    s = _MD_LINK.sub(r"\1", s)
    cut = sorted([m.span() for m in EMAIL_RE.finditer(s)] + [(a, b) for a, b, _ in _web_spans(s)])
    if cut:
        out, at = [], 0
        for a, b in cut:
            if a >= at:
                out.append(s[at:a])
                at = b
            elif b > at:
                at = b
        s = "".join(out) + s[at:]
    names = names or {}

    def ref(m):
        if refs == "drop":
            return ""
        n = int(m.group(1))
        if n == own:
            return T["this_task"]
        return short(names[n]) if names.get(n) else T["another_task"]
    s = TASK_REF.sub(ref, s)
    s = _ISO.sub(lambda m: (dates.say_day(m.group(0), today) if today else _absolute_day(m.group(1), m.group(2))) or "", s)
    s = _MONTH_DAY.sub(_month_day, s)
    s = _UUID.sub("", s)
    s = _HEXISH.sub(lambda m: "" if any(c.isdigit() for c in m.group(0)) else m.group(0), s)
    s = _LONG_DIGITS.sub("", s)
    s = s.replace("&", " and ").replace("@", " at ").replace("+", " plus ")
    s = _ARROW.sub(" to ", s)
    s = _SLASH_WORDS.sub(" or ", s)
    s = _DROP_CHARS.sub(" ", s)
    s = "".join(c for c in s if unicodedata.category(c) not in ("So", "Sk", "Cs", "Co", "Cn", "Cf", "Cc", "Sm") or c in "%$")
    s = _EMPTY_BRACKETS.sub(" ", s)
    s = one_line(s)
    s = _SPACE_PUNCT.sub(r"\1", s)
    s = _REPEAT_PUNCT.sub(r"\1", s)
    return s.strip(" ,;:")


def _cut(s: str, words: int) -> str:
    ws = s.split()
    if len(ws) <= words:
        return s
    ws = _trim_small(ws[:words])
    return " ".join(ws) + "." if ws else ""


def flat(text, *, sentences: int = 1, words: int = 25, names: dict | None = None, today: date | None = None, own: int | None = None) -> str:
    """Text a model, a stranger or the owner wrote, as words for the ear: one line, no markdown, `Task-N` as that task's
    short name, no web or email address, no id or long hex run, an ISO date said (from `today` when given), the first
    `sentences` sentences that hold no forbidden word, at most `words` words (cut on a word, never on a small one)."""
    s = _scrub(text, names=names, today=today, own=own)
    kept = [x for x in _SENTENCES.split(s) if x and not FORBIDDEN.search(x)][:max(1, sentences)]
    return _cut(" ".join(kept), words)


def short(name, words: int = NAME_WORDS, *, names: dict | None = None, own: int | None = None) -> str:
    """A task's name to say: no `(…)` or `[…]`, no address; a `Task-N` said as that task's short name when `names` has it,
    else left out (and a word left hanging before it, "on and", with it); cut before a trailing clause ("per", "for",
    "at", … with at least four words before it), at most `words` words (an " and " that starts a second action is a
    good place to stop), never ending on a small word."""
    s = _PARENS.sub(" ", str(name if name is not None else "")[:INPUT_CAP])
    if names:
        s = TASK_REF.sub(lambda m: (T["this_task"] if int(m.group(1)) == own else
                                    short(names[int(m.group(1))], words=6) if names.get(int(m.group(1))) else m.group(0)), s)
    s = _scrub(s, refs="drop")
    s = _DANGLING.sub("", s)
    s = _WORD_HYPHEN.sub(" ", s)
    ws = s.split()
    for i, w in enumerate(ws):
        if i >= 3 and w[-1:] in ",;:" or (i >= 3 and w in ("–", "—", "-")):
            ws = ws[:i + 1] if w[-1:] in ",;:" else ws[:i]
            break
        if i >= (5 if w.lower() in LONG_CLAUSE else 4) and w.lower() in CLAUSE and not ws[i - 1].lower().endswith("ing"):
            ws = ws[:i]
            break
    if len(ws) > words:
        j = next((j for j in range(min(words, len(ws) - 1), 2, -1) if ws[j].lower() == "and" and ws[j + 1][:1].islower()), None)
        ws = ws[:j] if j else ws[:words]
    return " ".join(_trim_small(ws))


def person(value) -> str:
    """A person by display name, never an address: {"email", "displayName"} (Mailbird), {"address", "name"},
    "Name <address>", or a plain name; "" when only an address is known."""
    if isinstance(value, dict):
        value = value.get("displayName") or value.get("name") or ""
    s = one_line(str(value or ""))[:400]
    m = _PERSON.match(s)
    if m:
        s = m.group(1)
    s = _PARENS.sub(" ", s)
    s = _QUOTES.sub(" ", _scrub(s, refs="drop")).replace(":", " ").replace(";", " ")
    s = " ".join(s.split()).strip(" ,.")
    if not any(c.isalpha() for c in s) or FORBIDDEN.search(s):
        return ""
    return " ".join(s.split()[:PERSON_WORDS])


def sender(value) -> str:
    """Who wrote a mail: `person`, or "someone"."""
    return person(value) or T["someone"]


def subject(value) -> str:
    """A mail's subject to say inside quotes: no Re: or Fwd:, nothing in brackets, cut at a spaced dash, bar or @, no
    numeric date, a shouted word in lower case, no address, at most SUBJECT_WORDS words."""
    s = one_line(str(value or ""))[:500]
    for _ in range(5):
        s2 = _SUBJECT_PREFIX.sub("", s)
        if s2 == s:
            break
        s = s2
    s = _PARENS.sub(" ", s)
    m = _SUBJECT_CUT.search(s)
    if m and m.start() > 0:
        s = s[:m.start()]
    s = _MD_DATE.sub(" ", s)
    s = " ".join(w.lower() if w.strip("!?.,:;") in SHOUTING else w for w in s.split())
    s = _QUOTES.sub(" ", _scrub(s, refs="drop")).rstrip(" !?.,:;")
    if FORBIDDEN.search(s):                          # a stranger's subject with a word the project never says: not said
        return ""
    return " ".join(_trim_small(s.split()[:SUBJECT_WORDS]))


def _name_of(n, names: dict, own=None) -> str:
    if n is not None and n == own:
        return T["this_task"]
    return short((names or {}).get(n)) if (names or {}).get(n) else T["another_task"]


def change(change: dict, today: date, names: dict | None = None, tz=None, own: int | None = None) -> str:
    """A proposed change in words, after "suggests": "making it due tomorrow at 2 PM", "marking it done". `own` (2026-11-29):
    the task of the card it is said on; a `link` row on another task is then said from the card's side ("making Hand in
    the report a step of it"). Without `own`, as before."""
    c = change if isinstance(change, dict) else {}
    op, f = c.get("op"), c.get("fields") if isinstance(c.get("fields"), dict) else {}
    names = names or {}
    if op == "set":
        parts = []
        if "due" in f:
            v = definitions.due_local(f.get("due"), tz)                  # a due with an offset: said where the owner is (S6)
            parts.append(T["c_due"].format(day=dates.say_day(v, today)) if v and dates.say_day(v, today) else T["c_no_due"])
        if f.get("snoozed_until"):
            parts.append(T["c_snooze"].format(day=dates.say_day(f["snoozed_until"], today, time=False)))
        if f.get("project"):
            p = short(f["project"], 4)
            parts.append(T["c_project"].format(project=p) if p else T["c_details"])
        if "top_rank" in f:
            parts.append(T["c_pin_top"] if f["top_rank"] else T["c_unpin"])
        rest = set(f) - {"due", "due_is_datetime", "hard", "snoozed_until", "project", "top_rank"}
        for k, w in (("name", "c_rename"), ("context", "c_text"), ("effort", "c_effort")):
            if k in rest:
                parts.append(T[w])
                rest.discard(k)
        if rest & {"counterpart", "waiting_on"}:
            parts.append(T["c_who"])
            rest -= {"counterpart", "waiting_on"}
        if rest:
            parts.append(T["c_details"])
        return " and ".join(parts[:2]) if parts else T["c_details"]
    if op == "add_reminder":
        day = dates.say_day(f.get("fire_at"), today)
        return T["c_reminder_at"].format(day=day) if day else T["c_reminder"]
    if op == "link" and own is not None and c.get("task_id") is not None and c.get("task_id") != own:
        o = _name_of(c.get("task_id"), names, own)
        return T["c_has_step" if f.get("kind") == "part_of" else "c_frees"].format(other=o)
    if op in ("link", "unlink"):
        o = _name_of(f.get("other"), names, c.get("task_id"))
        if op == "unlink":
            return T["c_unlink"].format(other=o)
        return T["c_step_of" if f.get("kind") == "part_of" else "c_waits_on"].format(other=o)
    if op == "merge":
        return T["c_merge"].format(other=_name_of(f.get("into"), names, c.get("task_id")))
    simple = {"done": "c_done", "drop": "c_drop", "keep": "c_keep", "pin_top": "c_pin_top", "unpin": "c_unpin", "longterm": "c_longterm",
              "add_note": "c_add_note", "reopen": "c_reopen", "follow_thread": "c_follow", "create": "c_create"}
    return T[simple[op]] if op in simple else T["c_other"]


# --- the entry --------------------------------------------------------------------------------------------------

def _due(due, hard, today: date, *, lead: str = ", ", tz=None) -> str:
    """", due today, firm" (or "" with no date). A due with an offset is said as the owner's day and time (`tz`, S6)."""
    day = dates.say_day(definitions.due_local(due, tz), today) if isinstance(due, str) and due else ""
    if not day:
        return ""
    return lead + T["due"].format(day=day) + (", " + T["firm"] if hard else "")


def _task_due(t: dict, today: date, tz=None) -> str:
    return _due(t.get("due"), t.get("hard"), today, tz=tz)


def _title(title) -> str:
    """A recording's title in words: generic words in lower case, "Meeting: X" as "meeting on X"."""
    s = _WORD_HYPHEN.sub(" ", _scrub(title, refs="drop"))
    head, sep, rest = s.partition(":")
    ws = [w.lower() if w.lower() in GENERIC else w for w in head.split()]
    if sep and rest.strip() and len(ws) == 1:
        s = f"{ws[0]} on {rest.strip()}"
    else:
        s = " ".join(ws)
    return " ".join(_trim_small(s.split()[:NAME_WORDS]))


def _from(prov: dict | None, t: dict, today: date, *, group: int | None = None) -> str:
    """Where a new task (or a group of `group`) came from, in five words or so."""
    p = prov or {}
    k = "group_" if group else "new_"
    fill = {"n": _cap(count_words(group)) if group else ""}
    if p.get("kind") == "recording":
        title, day = _title(p.get("title")) if p.get("title") else "", p.get("day")
        whose = dates.say_whose(day, today) if day else ""
        if title and whose:
            return T[k + "rec"].format(whose=whose, title=title, **fill)
        if whose:
            return T[k + "rec_day"].format(whose=whose, **fill)
        if title:
            return T[k + "rec_title"].format(title=title, **fill)
        return T[k + "recording"].format(**fill)
    if p.get("kind") == "course" and p.get("title"):
        c = short(p["title"], 5)
        if c:
            return T[k + "course"].format(title=c, **fill)
    if p.get("kind") == "thread":
        return T["group_thread"].format(**fill) if group else T["new_mail"]
    if group:
        return T["group_new"].format(**fill)
    src = str(t.get("source") or "")
    return T.get({"Plaud": "new_recording", "Canvas": "new_canvas", "Chat": "new_chat", "Manual": "new_hand", "Slack": "new_slack",
                  "Mail": "new_mail"}.get(src, "new"))


def _link_phrase(s: dict, names: dict) -> str:
    o = short(s.get("other_name")) or _name_of(s.get("other"), names)
    kind, out = s.get("kind"), s.get("dir") != "in"
    if kind == "part_of":
        return T["lp_step_of"].format(other=o) if out else T["lp_has_step"].format(other=o)
    if kind == "waits_on":
        return T["lp_waits"].format(other=o) if out else T["lp_frees"].format(other=o)
    if kind == "same_as":
        return T["lp_same"].format(other=o)
    return T["lp_related"].format(other=o)


def _links_sentences(sugg: list[dict], names: dict) -> list[str]:
    """One link in one sentence; two or more one by one ("The first: …"), in the order of the options."""
    ps = [_link_phrase(s, names) for s in sugg]
    if len(ps) == 1:
        return [T["links_1"].format(a=ps[0])]
    out = [T["links_n"].format(n=_cap(count_words(len(ps)))), T["links_first"].format(a=ps[0]), T["links_second"].format(a=ps[1])]
    return out + ([T["links_more"].format(n=count_words(len(ps) - 2))] if len(ps) > 2 else [])


def _proposals(item: dict) -> list[dict]:
    return [e for e in item.get("evidence") or [] if isinstance(e.get("change"), dict)]


def _mail_of(e: dict) -> dict:
    c = e.get("change") or {}
    m = c.get("mail") if isinstance(c.get("mail"), dict) else e.get("mail") if isinstance(e.get("mail"), dict) else {}
    f = c.get("fields") if isinstance(c.get("fields"), dict) else {}
    return {"sender": m.get("sender"), "subject": m.get("subject") or f.get("subject")}


def _mail_line(l: dict) -> str:
    who, subj = sender(l.get("who")), subject(l.get("subject"))
    if l.get("maybe"):
        return T["maybe_from"].format(who=who, subject=subj) if subj else T["wrote"].format(who=who)
    if l.get("reply"):
        return T["replied_about"].format(who=who, subject=subj) if subj else T["wrote"].format(who=who)
    return T["wrote_about"].format(who=who, subject=subj) if subj else T["wrote"].format(who=who)


def _quoted(s: str) -> str:
    """Text a stranger wrote, to say inside “…”: no quote mark of its own, no forbidden word, no closing full stop."""
    s = " ".join(_QUOTES.sub(" ", s or "").split()).rstrip(".")
    return "" if FORBIDDEN.search(s) else s


def _slack_line(l: dict, today: date, tmpl="slack_wrote") -> str:
    if l.get("label") is not None and not l.get("who"):
        q = _quoted(flat(l.get("label"), words=QUOTE_WORDS, today=today))
        return T["slack_label"].format(text=q) if q else ""
    who = sender(l.get("who"))
    where = _quoted(_cut(_scrub(l.get("where"), refs="drop"), 4)) or "Slack"
    q = _quoted(flat(l.get("text"), words=QUOTE_WORDS, today=today))
    return T[tmpl].format(who=who, where=where, text=q) if q else T["wrote"].format(who=who) + "."


def _says_others(ve: dict) -> bool:
    """Whether `say` holds words a stranger wrote (a sender, a subject, Slack text), so stage 3 marks it as data."""
    it = ve.get("item") or {}
    if ve.get("settled"):
        return False
    if ve.get("kind") == "card":
        return isinstance(it.get("mail"), dict) or it.get("kind") == "slack_mention"
    if ve.get("kind") != "task":
        return False
    reasons = list(it.get("reasons") or [])
    primary = it.get("primary") or (reasons[0] if reasons else None)
    lines = it.get("evidence_lines") or []
    if any(l.get("kind") == "handoff" and l.get("text") for l in lines):     # stage 5: the session's report is said
        return True
    if primary == "thread_updated":
        return any(l.get("kind") == "mail" for l in lines)
    if primary == "mentioned":
        return any(l.get("kind") == "slack" for l in lines)
    if primary in ("planner", "ripple"):
        props = _proposals(it)
        return bool(props) and all(e["change"].get("op") == "follow_thread" for e in props)
    return False


def _task_sentences(ve: dict, today: date, names: dict, tz=None) -> list[str]:
    it = ve.get("item") or {}
    t = it.get("task") or {}
    own = t.get("id")
    reasons = list(it.get("reasons") or [])
    primary = it.get("primary") or (reasons[0] if reasons else None)
    name = short(t.get("name"), names=names, own=own) or T["this_task"]
    due = _task_due(t, today, tz)
    nd = name + due + plan_fact(t, today)          # the plan by voice: only a task that has one says it (a fading one has none, C6)
    sugg = list(it.get("link_suggestions") or [])
    props = _proposals(it)
    follows = [e for e in props if e["change"].get("op") == "follow_thread"]
    others = [e for e in props if e["change"].get("op") != "follow_thread"]
    lines = list(it.get("evidence_lines") or [])
    mails = [l for l in lines if l.get("kind") == "mail"]
    slacks = [l for l in lines if l.get("kind") == "slack"]
    hands = [l for l in lines if l.get("kind") == "handoff"]
    out: list[str] = []
    done_links = done_props = done_fade = False
    done_hand = False

    def by_of(e):
        return "ripple" if e.get("by") == "ripple" else "planner"

    if primary == "new" or (primary == "link_suggested" and "new" in reasons):
        out.append(f"{_from(ve.get('provenance'), t, today)}: {nd}.")
    elif primary == "link_suggested":
        out.append(f"{T['link_head']}: {nd}.")
    elif primary == "thread_updated":
        out.append(T["mail_on"].format(name=nd))
        if mails:
            out.append(_cap(_mail_line(mails[0])) + ".")
        if len(mails) > 1:
            out.append(T["more_mail_1"] if len(mails) == 2 else T["more_mail_n"].format(n=_cap(count_words(len(mails) - 1))))
    elif primary == "mentioned":
        out.append(f"{T['slack_head']}: {nd}.")
        if slacks:
            out.append(_slack_line(slacks[0], today))
    elif primary in ("planner", "ripple") and props:
        if follows and not others:
            m = _mail_of(follows[0])
            subj = subject(m.get("subject"))
            out.append(T["mail_from"].format(who=sender(m.get("sender")), subject=subj) if subj else T["mail_from_bare"].format(who=sender(m.get("sender"))))
            out.append(T["looks_about"].format(name=nd))
        else:
            e = others[0]
            out.append(T["suggests"].format(by=T[by_of(e)], name=nd))
            out.append(T["would_mean"].format(change=change(e["change"], today, names, tz)))
            if len(others) > 1:
                out.append(T["more_suggestions"].format(n=count_words(len(others) - 1)))
        done_props = True
    elif primary == "freed":
        out.append(f"{T['free_head']}: {nd}.")
        m = TASK_REF.search(str((it.get("texts") or {}).get("freed") or ""))
        if m:
            out.append(T["is_done"].format(other=_cap(_name_of(int(m.group(1)), names, own))))
    elif primary == "blocker_gone":
        out.append(f"{T['gone_head']}: {nd}.")
        said = flat((it.get("texts") or {}).get("blocker_gone"), names=names, today=today, own=own)
        if said and not said.endswith("?"):
            out.append(_cap(said))
    elif primary == "steps_done":
        out.append(f"{T['steps_head']}: {nd}.")
    elif primary == "linked_changed":
        out.append(f"{T['changed_head']}: {nd}.")
        since = it.get("since") or {}
        by = [b for b in since.get("by") or [] if isinstance(b, dict)][:2]
        if by:
            did = T.get(f"did_{by[0].get('did')}", T["did_other"])
            who = " and ".join(short(b.get("name")) or T["another_task"] for b in by)
            out.append(f"{_cap(who)} {did if len(by) == 1 else T['did_changed']}.")
        if since.get("text") and not since.get("undone") and not ve.get("recommendation"):      # else the basis says it
            out.append(T["text_updated"])
    elif primary == "snooze_over":
        out.append(f"{T['snooze_head']}: {nd}.")
    elif primary == "slipped":
        out.append(f"{T['slipped_head']}: {nd}.")
    elif primary == "fading":
        anchor = max([str(t.get(k) or "")[:10] for k in ("last_mention_at", "last_reviewed_at")] or [""])
        quiet = dates.say_day(anchor, today, time=False) if anchor else ""
        head = f"{T['fading_head']}: {name}{due or ', ' + T['no_date']}" + (", " + T["quiet_since"].format(day=quiet) if quiet else "") + "."
        out.append(head)
        done_fade = True
        out += _fades(t, today)
    elif primary == "last_call":
        out.append(f"{T['last_call_head']}: {nd}.")
        out.append(T["lapses"])
    elif primary == "back":
        out.append(f"{T['back_head']}: {nd}.")
    elif primary in ("handoff", "handoff_lost"):
        out.append(f"{_handoff_label(hands)}: {nd}.")
        out.append(_handoff_report(hands, today))
        done_hand = True
    else:
        out.append(f"{_cap(nd)}.")

    if sugg and not done_links:                     # the suggested links, in the order of the options
        out += _links_sentences(sugg, names)
    if props and not done_props:
        if others:
            e = others[0]
            out.append(T["suggests_also"].format(by=T[by_of(e) + "_low"], change=change(e["change"], today, names, tz)))
        elif follows:
            out.append(T["mail_also"])
    if "fading" in reasons and not done_fade:
        out += _fades(t, today)
    if hands and not done_hand:                     # a hand-off ended beside another reason: its label and report after
        out += [_handoff_label(hands) + ".", _handoff_report(hands, today)]
    return out


def _handoff_label(hands: list[dict]) -> str:
    """Python's own label of the newest hand-off line (it names the owner's machine from the config), else the template."""
    lab = flat(hands[-1].get("label"), words=16) if hands else ""
    return _cap(lab.rstrip(".")) if lab else T["handoff_head"]


def _handoff_report(hands: list[dict], today: date) -> str:
    """What the session reported, a stranger's words: through `flat`, with no task name put in for a `Task-N`, said inside
    quotes with its own quote marks taken out, a sentence holding a forbidden word dropped."""
    q = _quoted(flat(hands[-1].get("text"), sentences=2, words=QUOTE_WORDS * 2, today=today)) if hands else ""
    return T["handoff_said"].format(text=q) if q else T["handoff_none"]


def _fades(t: dict, today: date) -> list[str]:
    """When a fading task fades: its day, or that the day is behind it (review 2026-11-20: expire touches only rows Review
    has offered, so one the owner never reached waits with its fade date past, and was said as a date to come)."""
    d = dates.parse_date(str(t.get("fade_at") or "")[:10])
    if d is not None and d < today:
        return [T["faded_due"]]
    fa = dates.say_day(t.get("fade_at"), today, time=False)
    return [T["fades"].format(on=fa if fa in ("today", "tomorrow") else "on " + fa)] if fa else []


def _card_sentences(ve: dict, today: date, names: dict, tz=None) -> list[str]:
    it = ve.get("item") or {}
    f = it.get("fields") or {}
    due = _due(f.get("due"), f.get("hard"), today, tz=tz)
    out = []
    if it.get("kind") == "slack_mention":
        from .review_queue import SLACK_LABEL
        m = SLACK_LABEL.match(one_line(str(it.get("label") or ""))[:400])
        if m:
            where = _quoted(_cut(_scrub(m.group(1), refs="drop"), 4)) or "Slack"
            out.append(T["card_slack"].format(who=sender(m.group(2)), where=where))
        else:
            out.append(T["card_slack_bare"])
        q = _quoted(flat(f.get("name"), words=QUOTE_WORDS, today=today))
        out.append(T["suggested_quote"].format(name=q, due=due) if q else T["suggested_task"].format(name=T["another_task"]))
    else:
        mail = it.get("mail") if isinstance(it.get("mail"), dict) else None
        if mail:
            subj = subject(mail.get("subject"))
            out.append(T["card_mail"].format(who=sender(mail.get("sender")), subject=subj) if subj else T["card_mail_bare"].format(who=sender(mail.get("sender"))))
            out.append(T["suggested_task"].format(name=(short(f.get("name"), names=names) or T["another_task"]) + due))
        else:
            out.append(T["card_ripple" if it.get("by") == "ripple" else "card_planner"].format(name=(short(f.get("name"), names=names) or T["another_task"]) + due))
    for l in (it.get("links") or [])[:1]:
        o = short(l.get("other_name")) or _name_of(l.get("other"), names)
        out.append(T["card_step" if l.get("kind") == "part_of" else "card_waits"].format(other=o))
    return out


def _group_sentences(ve: dict, today: date, names: dict, tz=None) -> list[str]:
    it = ve.get("item") or {}
    live = [m for m in it.get("members") or [] if m.get("state") != "gone"]
    und = [m for m in live if m.get("state") in ("waiting", "passed")]
    n_dec = len(live) - len(und)
    prov = ve.get("provenance") or it.get("provenance")
    head = _from(prov, {}, today, group=len(live) or 1)
    ts = [m.get("task") or {} for m in und]
    common = ""
    if len(ts) > 1 and ts[0].get("due") and all((x.get("due"), bool(x.get("hard"))) == (ts[0].get("due"), bool(ts[0].get("hard"))) for x in ts):
        common = _due(ts[0]["due"], ts[0].get("hard"), today, lead="", tz=tz)
        common = common.replace(T["due"].format(day=""), (T["group_both_due"] if len(ts) == 2 else T["group_all_due"]).format(day=""), 1)
    if n_dec:
        head += ", " + T["group_decided"].format(n=count_words(n_dec))
    if common:
        head += ", " + common
    out = [head + "."]
    items = [(short(x.get("name"), names=names, own=x.get("id")) or T["another_task"]) + ("" if common else _task_due(x, today, tz)) for x in ts]
    used = _words(out[0])
    i = 0
    while i < len(items):
        chunk = [items[i]]                          # at most three to a sentence, and about SENTENCE_AIM words
        while len(chunk) < 3 and i + len(chunk) < len(items) and _words("; ".join(chunk + [items[i + len(chunk)]])) + 1 <= SENTENCE_AIM:
            chunk.append(items[i + len(chunk)])
        body = "; ".join(chunk[:-1]) + ("; and " if len(chunk) > 1 else "") + chunk[-1]
        lead = (T["group_other_1"] if len(und) == 1 else T["group_other_n"].format(n=count_words(len(und)))) if (i == 0 and n_dec) else T["group_then"] if i else ""
        s = f"{lead}{_cap(body) if not lead else body}."
        if used + _words(s) > MAX_SAY - 4 and i:
            out.append(T["group_more"].format(n=count_words(len(items) - i)))
            break
        out.append(s)
        used += _words(s)
        i += len(chunk)
    return out


def _fu_kind(ve: dict) -> str:
    """A follow-up's kind (task stats 1f): `dropped`, `tag` (1t), else `took`."""
    k = (ve.get("item") or {}).get("followup")
    return k if k in ("dropped", "tag") else "took"


def _tag_asks(ve: dict) -> dict:
    """A tag question's `asks` (1t: list, key, name, why), {} when it carries none."""
    a = (ve.get("item") or {}).get("asks")
    return a if isinstance(a, dict) else {}


def _tag_name(a: dict) -> str:
    """The filed kind's or the marked signal's name, as his config writes it (never scrubbed: it is his own word); ""."""
    n = a.get("name")
    return n.strip() if isinstance(n, str) else ""


def _followup_sentences(ve: dict, today: date, names: dict) -> list[str]:
    """A follow-up question (task stats 1f): which question, the project it is from when it has one (2026-11-27,
    `followup_project`), the task's short name as every task's name is said, and the day it was closed; never how long ago.
    A tag question (1t) then says what Factotum filed it as (a kind), marked it (a signal), or that it found no kind."""
    it = ve.get("item") or {}
    a = it.get("about") or {}
    k = _fu_kind(ve)
    name = short(a.get("name"), names=names, own=a.get("id")) or T["this_task"]
    day = dates.say_day(a.get("closed_on"), today, time=False) if a.get("closed_on") else ""
    project = followup_project(a.get("project"))
    key = f"f_{k}" if project else f"f_{k}_plain"
    out = [T[key].format(project=project, name=name, day=day) if day else T[f"{key}_bare"].format(project=project, name=name)]
    if k == "tag":
        asks = _tag_asks(ve)
        tag = _tag_name(asks)
        if asks.get("list") == "signal":
            out.append(T["tag_marked"].format(signal=tag) if tag else "")
        elif asks.get("key") is None:
            out.append(T["tag_no_kind"])
        else:
            out.append(T["tag_filed"].format(kind=tag) if tag else "")
    return out


def followup_project(p) -> str:
    """A follow-up's project as said after "from the" and before "project" (2026-11-27): the configured name made speakable
    (`_project_words`, as every project is said), with a last word "project" left off so it is never "project project"; ""
    when the task has no project, or its name is that word alone."""
    w = _project_words(p) if isinstance(p, str) else ""
    words = w.split()
    if words and words[-1].lower().rstrip(".,;:") == "project":
        w = " ".join(words[:-1]).rstrip(" ,")
    return w


def _fit(sentences: list[str], cap: int = MAX_SAY) -> str:
    """The sentences that fit in `cap` words, in order (the first always, cut if it must be). Text others wrote has been
    through `flat`, `subject`, `person` (a forbidden word drops it there); the owner's names and the templates are said
    as they are (review 2026-11-20: a task named "… blocked" was said as nothing)."""
    ss = [s for s in sentences if s]
    out, n = [], 0
    for s in ss:
        w = _words(s)
        if not out and w > cap:
            return _cut(s, cap)
        if n + w > cap:
            break
        out.append(s)
        n += w
    return " ".join(out)


def _option_words(ve: dict) -> list[dict]:
    it = ve.get("item") or {}
    sugg = [s.get("evidence_id") for s in it.get("link_suggestions") or []]
    props = _proposals(it)
    fol = [e["id"] for e in props if e["change"].get("op") == "follow_thread"]
    oth = [e["id"] for e in props if e["change"].get("op") != "follow_thread"]
    out = []
    for o in ve.get("options") or []:
        i = str(o.get("id") or "")
        label = str(o.get("label") or "")
        m = re.fullmatch(r"([a-z_]{1,20}):([0-9]{1,12})", i)
        if m:
            name, e = m.group(1), int(m.group(2))
            fam = fol if name in ("follow", "not_about") else oth if name in ("accept", "dismiss") else sugg
            k = fam.index(e) if e in fam else 0
            key = f"o_{name}_1" if len(fam) <= 1 else f"o_{name}_n"
            w = T.get(key, "").format(nth=dates.ordinal_words(k + 1)) if key in T else _scrub(label, refs="drop").lower()
        elif i == "pin":
            w = T["o_unpin" if label.startswith("★ On Top") else "o_pin"]
        elif i == "longterm":
            w = T["o_not_longterm" if label.lower().startswith("long-term ·") else "o_longterm"]
        elif i == "dismiss" and ve.get("kind") == "card":
            w = T["o_card_dismiss"]
        elif o.get("named") is True:                    # 1t: a kind of work, named as his config names it (review_pass.options)
            out.append({"id": i, "words": label, "named": True})
            continue
        elif f"o_{i}" in T:
            w = T[f"o_{i}"]
        else:
            w = _scrub(label, refs="drop").lower()
        out.append({"id": i, "words": w})
    return out


KNOWN_LINKS = ("part_of", "waits_on", "same_as")         # a suggestion of any other kind names no kind of link (`review_pass.options`)


def _question(ve: dict, today: date, names: dict) -> str:
    rec = ve.get("recommendation")
    if rec and rec.get("said"):
        return _scrub(rec["said"], names=names, today=today)
    kind = ve.get("kind")
    if kind == "followup":
        if _fu_kind(ve) == "tag":                       # 1t: about a kind, a signal, or the kind it was when none fitted
            a = _tag_asks(ve)
            return T["q_tag_signal" if a.get("list") == "signal" else "q_tag_no_kind" if a.get("key") is None else "q_tag"]
        return T[f"q_{_fu_kind(ve)}"]
    if kind == "card":
        return T["q_card"]
    if kind == "group":
        return T["q_group"]
    it = ve.get("item") or {}
    sugg = it.get("link_suggestions") or []
    if any(s.get("kind") == "same_as" for s in sugg):
        return T["q_merge"]
    primary = it.get("primary")
    if primary == "link_suggested":                     # 2026-11-29: on Review for a link whose kind is not known (no suggested answer)
        staged = {o.get("id") for o in ve.get("options") or [] if o.get("staged")}
        k = next((i for i, s in enumerate(sugg) if s.get("kind") not in KNOWN_LINKS and f"not_related:{s.get('evidence_id')}" not in staged), None)
        if k is not None:
            return T["q_link_any"] if len(sugg) == 1 else T["q_link_any_n"].format(nth=dates.ordinal_words(k + 1))
    return T.get({"fading": "q_fading", "slipped": "q_slipped", "snooze_over": "q_snooze", "last_call": "q_last_call",
                  "thread_updated": "q_mail", "mentioned": "q_mail", "planner": "q_mail", "ripple": "q_mail", "blocker_gone": "q_gone",
                  "steps_done": "q_steps", "new": "q_new", "handoff": "q_handoff", "handoff_lost": "q_handoff"}.get(primary, "q_task"))


def _at(value, today: date, tz=None) -> str:
    """When a mail or a message came, said where the owner is (`tz`): "yesterday at 10:57 PM". A value with no offset is
    said as written."""
    if tz is not None and isinstance(value, str) and re.search(r"(?:Z|[+-][0-9]{2}:?[0-9]{2})$", value[:40]):
        try:
            value = datetime.fromisoformat(value.replace("Z", "+00:00")).astimezone(tz).replace(tzinfo=None)
        except ValueError:
            return ""
    return dates.say_day(value, today)


def _more(ve: dict, today: date, names: dict, tz=None) -> tuple[dict, list[str]]:
    kind, it = ve.get("kind"), ve.get("item") or {}
    rec = ve.get("recommendation") or {}
    others: list[str] = []
    if kind == "group":
        live = [m for m in it.get("members") or [] if m.get("state") != "gone"]
        ids = [(m.get("task") or {}).get("id") for m in live]
        what = T.get("why_" + str((ve.get("provenance") or {}).get("kind")), T["why_recording"])
        return {"why": T["why_group"].format(what=what), "text": "", "links": "", "evidence": "",
                "number": T["number_tasks"].format(list=", ".join(number_words(i) for i in ids[:-1] if type(i) is int) + (" and " if len(ids) > 1 else "")
                                                    + (number_words(ids[-1]) if ids and type(ids[-1]) is int else ""))}, others
    if kind == "followup":                                  # task stats 1f: why it is asked, the task's own text and number
        a = it.get("about") or {}
        own = a.get("id")
        fk = _fu_kind(ve)
        why = T.get(f"why_tag_{_tag_asks(ve).get('why')}", "") if fk == "tag" else T[f"why_{fk}"]
        return {"why": why, "text": flat(a.get("context"), sentences=TEXT_SENTENCES, words=TEXT_WORDS, names=names, today=today, own=own),
                "links": "", "evidence": "", "number": T["number_task"].format(n=number_words(own)) if type(own) is int else ""}, others
    if kind == "card":
        f = it.get("fields") or {}
        why = T["why_card"].format(reason=flat(it.get("reason"), words=MORE_WORDS - 4, names=names, today=today)) if it.get("reason") else ""
        ev = ""
        mail = it.get("mail") if isinstance(it.get("mail"), dict) else None
        if mail:
            ev = T["ev_mail"].format(who=sender(mail.get("sender")), subject=subject(mail.get("subject")), day=_at(mail.get("at"), today, tz) or "")
            ev = ev.replace(", .", ".")
        elif it.get("kind") == "slack_mention":
            ev = T["ev_label"].format(text=flat(it.get("label"), words=QUOTE_WORDS, today=today).rstrip("."))
        links = " ".join(T["card_step" if l.get("kind") == "part_of" else "card_waits"].format(other=short(l.get("other_name")) or _name_of(l.get("other"), names))
                         for l in (it.get("links") or [])[:3])
        others += [k for k, v in (("why", why), ("text", f.get("context")), ("evidence", ev)) if v]
        return {"why": _cut(why, MORE_WORDS), "text": flat(f.get("context"), sentences=TEXT_SENTENCES, words=TEXT_WORDS, names=names, today=today),
                "links": _cut(links, MORE_WORDS), "evidence": _cut(ev, MORE_WORDS), "number": T["number_card"]}, others
    t = it.get("task") or {}
    own = t.get("id")
    rs = [T.get(f"r_{r}", T["r_other"]) for r in it.get("reasons") or []] or [T["r_none"]]
    why = T["why_head"].format(reasons=", and ".join(rs[:3]) if len(rs) <= 2 else ", ".join(rs[:2]) + ", and " + rs[2])
    if rec.get("basis"):
        why += " " + flat(rec["basis"], sentences=2, words=MORE_WORDS, names=names, today=today, own=own)
        if str(rec.get("source") or "").startswith("proposal:"):
            others.append("why")
    elif ve.get("rec_held"):
        why += " " + flat(ve["rec_held"], names=names, today=today, own=own)
    phr = []
    for l in ((t.get("rel") or {}).get("links") or [])[:3]:
        o = _name_of(l.get("other"), names, own)
        out = l.get("dir") != "in"
        phr.append(T[("link_step_of" if out else "link_has_step") if l.get("kind") == "part_of" else ("link_waits" if out else "link_frees")].format(other=o if out else _cap(o)))
    ev = []
    for l in it.get("evidence_lines") or []:
        if l.get("kind") == "mail":
            when = _at(l.get("at"), today, tz)
            ev.append(_cap(_mail_line(l)) + (f", {when}." if when else "."))
        elif l.get("kind") == "handoff":
            when = _at(l.get("at"), today, tz)
            ev.append(_handoff_label([l]) + (f", {when}. " if when else ". ") + _handoff_report([l], today))
        else:
            ev.append(_slack_line(l, today, "ev_slack"))
    for e in _proposals(it)[:2]:
        if e.get("reason"):
            ev.append(T["ev_reason"].format(by=T[("ripple" if e.get("by") == "ripple" else "planner") + "_low"],
                                            reason=flat(e.get("reason"), words=20, names=names, today=today, own=own)))
    if ev:
        others.append("evidence")
    return {"why": _fit([why], MORE_WORDS), "text": flat(t.get("context"), sentences=TEXT_SENTENCES, words=TEXT_WORDS, names=names, today=today, own=own),
            "links": _fit(phr, MORE_WORDS) if phr else T["no_links"], "evidence": _fit(ev, MORE_WORDS) if ev else T["no_evidence"],
            "number": T["number_task"].format(n=number_words(own)) if type(own) is int else ""}, others


def _members(ve: dict, names: dict | None = None) -> list[dict]:
    live = [m for m in (ve.get("item") or {}).get("members") or [] if m.get("state") != "gone"]
    return [{"key": m.get("key"), "words": T["member"].format(nth=dates.ordinal_words(i + 1),
                                                               name=_lcfirst(short((m.get("task") or {}).get("name"), names=names, own=(m.get("task") or {}).get("id")) or T["another_task"]))}
            for i, m in enumerate(live)]


def entry(view_entry: dict, today: date, names: dict | None = None, *, tz=None) -> dict:
    """The View's entry (a task item, a suggestion card or a group, as `review_pass` builds it) as words for the ear:
    {say, question, basis, more: {why, text, links, evidence, number}, options: [{id, words}], members: [{key, words}]
    (a group's), from_others: "say" when it holds a sender, a subject or Slack text, and the parts of `more` that hold
    words others wrote}. `say` is at most MAX_SAY words: why it
    is here, its short name and the fact that decides it; `basis` (the recommendation's `basis_said`) and `question`
    (its `said`, else the usual choices) are never cut. Pure."""
    ve = view_entry or {}
    names = names or {}
    kind = ve.get("kind")
    rec = ve.get("recommendation") or None
    it = ve.get("item") or {}
    if ve.get("settled"):
        nm = short((it.get("task") or {}).get("name") or (it.get("fields") or {}).get("name") or it.get("name") or it.get("label")) or T["this_task"]
        more, others = _more(ve, today, names, tz) if kind != "group" else ({"why": "", "text": "", "links": "", "evidence": "", "number": ""}, [])
        return {"say": _fit([T["settled"].format(name=nm), _cap(flat(ve["settled"]))]), "question": "", "basis": "", "more": more,
                "options": _option_words(ve), "members": [], "from_others": others}
    if kind == "group":
        ss = _group_sentences(ve, today, names, tz)
    elif kind == "card":
        ss = _card_sentences(ve, today, names, tz)
    elif kind == "followup":
        ss = _followup_sentences(ve, today, names)
    else:
        ss = _task_sentences(ve, today, names, tz)
    question = _question(ve, today, names)
    st = ve.get("state")
    d = (ve.get("staged") or {}).get("decision")
    if st == "decided" and d:
        op = d.get("op")
        what = T.get({"keep": "staged_keep", "done": "staged_done", "drop": "staged_drop", "set": "staged_later", "judge_evidence": "staged_dismiss",
                      "create_suggestion": "staged_create", "time_answer": "staged_answered",
                      "followup_answer": "staged_answered"}.get(op, "staged_other"))
        ss = ss[:1] + [T["staged"].format(what=what)]
        question = T["q_decided"]
    elif st == "answered":
        ss = ss[:1] + [T["answered"]]
        question = ""
    if rec:
        basis = _scrub(rec.get("basis_said") or "", names=names, today=today, own=(it.get("task") or {}).get("id"))
    else:
        basis = _scrub(ve.get("rec_held") or "", names=names, today=today) if kind == "task" else ""
    more, others = _more(ve, today, names, tz)
    if _says_others(ve):
        others = ["say"] + others
    return {"say": _fit(ss), "question": question, "basis": basis if not FORBIDDEN.search(basis) else "", "more": more,
            "options": _option_words(ve), "members": _members(ve, names) if kind == "group" else [], "from_others": others}


def wants(view_entry: dict) -> set[int]:
    """The task ids whose names the words of this entry may say (a `Task-N` in its texts, its links, its proposals),
    for the caller to read once (`review_pass`). Pure."""
    ve = view_entry or {}
    it = ve.get("item") or {}
    out: set[int] = set()
    blobs = [it.get("reason"), (it.get("fields") or {}).get("context"), ve.get("rec_held")]
    t = it.get("task") or {}
    a = it.get("about") if isinstance(it.get("about"), dict) else {}      # a follow-up's task (task stats 1f)
    blobs += [t.get("name"), t.get("context"), (it.get("fields") or {}).get("name"), *(it.get("texts") or {}).values(), a.get("name"), a.get("context")]
    blobs += [(m.get("task") or {}).get("name") for m in it.get("members") or []]
    for e in it.get("evidence") or []:
        blobs.append(e.get("reason"))
        f = (e.get("change") or {}).get("fields") or {}
        for k in ("other", "into"):
            if type(f.get(k)) is int:
                out.add(f[k])
    for s in it.get("link_suggestions") or []:
        blobs.append(s.get("why"))
        if type(s.get("other")) is int:
            out.add(s["other"])
    for l in (t.get("rel") or {}).get("links") or []:
        if type(l.get("other")) is int:
            out.add(l["other"])
    rec = ve.get("recommendation") or {}
    blobs += [rec.get("basis"), rec.get("basis_said")]
    for b in blobs:
        out.update(int(n) for n in TASK_REF.findall(str(b or "")[:INPUT_CAP]))
    return out


# --- a task and a list (the assistant, stage 0, design §5.9) -------------------------------------------------------
# What is said for one task and for a named view (`views.run`'s result), from the result, its rows and `names` only:
# pure, as `entry` is. A task line is the short name, the date fact, at most one "why" sentence; a pick is the first
# task's line and "N more after it."; a list is a head with the count, at most LIST_NAMES names and "And N more.";
# then what the view left out. Never a task number or a score; at most MAX_LIST_SAY words. Task names are the owner's
# list, said as written, but some came from others' text (a mail, Canvas), so `from_others` names "names" whenever a
# task's name was said, "people" when a person's name was, "words" when a search's words were.

MAX_LIST_SAY = 60
LIST_NAMES = 3
DAYS_VIEWS = ("due", "slipped", "added", "freed")          # a list of these says each name with its day
EXTRA = {"fits": "size", "quick": "size", "waiting": "waits", "owed": "owed", "later": "later"}      # the fact a view's task line adds
_ASIDE = ("later", "waits_person", "waits_task")
_MARKS = ("names", "people", "words")


def view_count(n: int) -> str:
    """A count as the view words say it, in words at any size a list can reach (the assistant, stage 2, carried item 17:
    "Nine hundred ninety-nine more.", never "999 more."): 0 to 99 as `count_words`, then "four hundred five", "nine hundred
    ninety-nine", "one thousand", "two thousand three hundred", up to 999,999; larger as digits. Review's card keeps
    `count_words` (its numbers never reach a hundred)."""
    n = int(n)
    if n < 100:
        return count_words(n)
    if n >= 1_000_000:
        return str(n)
    th, rest = divmod(n, 1000)
    parts = [f"{view_count(th)} thousand"] if th else []
    h, r = divmod(rest, 100)
    if h:
        parts.append(f"{_ONES[h]} hundred")
    if r or not parts:
        parts.append(count_words(r))
    return " ".join(parts)


def _ncap(n: int) -> str:
    return _cap(view_count(n))


def size_words(size) -> str:
    """A size as it is said: XS "extra small", S "small", M "medium", L "large"; any other as written."""
    s = str(size or "").strip()
    return T.get(f"v_sz_{s}", s)


def minutes_words(n: int) -> str:
    """"ten minutes", "an hour", "an hour and a half", "two hours and twenty minutes"."""
    n = int(n)
    h, m = divmod(max(n, 0), 60)
    mins = T["v_minute_1"] if m == 1 else T["v_minutes"].format(n=view_count(m))
    if h == 0:
        return mins
    hours = T["v_hour"] if h == 1 else T["v_hours"].format(n=view_count(h))
    if m == 0:
        return hours
    if m == 30:
        return T["v_hour_half"] if h == 1 else T["v_hours_half"].format(n=view_count(h))
    return T["v_hm"].format(hours=hours, minutes=mins)


def _iso_day(v) -> date | None:
    if isinstance(v, date):
        return v
    try:
        return date.fromisoformat(str(v)[:10])
    except (TypeError, ValueError):
        return None


def window_words(window, today: date) -> str:
    """A window's span as it is said after "due" (a `dates.Window` or its dict, `views.resolve`'s params): "today",
    "tomorrow", "in the next seven days", "in the next ten days", "by Friday", "on Friday", "from the thirtieth to
    December sixth" (next week, so its start is heard), "by the end of the month"."""
    w = window._asdict() if hasattr(window, "_asdict") else dict(window or {})
    key, start, end = w.get("key"), _iso_day(w.get("start")), _iso_day(w.get("end"))
    if key == "today":
        return T["v_win_today"]
    if key == "yesterday":
        return T["v_win_yesterday"]
    if key == "back_week":
        return T["v_win_back_week"]
    if key == "tomorrow":
        return T["v_win_tomorrow"]
    if key == "week":
        return T["v_win_week"]
    if key == "month":
        return T["v_win_month"]
    if start is None or end is None:
        return ""
    if key == "days_n":
        return T["v_win_days"].format(n=view_count((end - start).days))
    if key == "back_days":
        return T["v_win_back"].format(n=view_count((end - start).days + 1))
    if start == end:                                     # one day: "today", "tomorrow", "on Friday"
        day = dates.say_day(end, today, time=False)
        return day if day in (T["v_win_today"], T["v_win_tomorrow"]) else T["v_win_on"].format(day=day)
    if key == "by_day":
        return T["v_win_by"].format(day=dates.say_day(end, today, time=False))
    return T["v_win_span"].format(start=_day_with_weekday(start, today), end=_day_with_weekday(end, today))


def _day_with_weekday(d: date, today: date) -> str:
    """A span's end said with its weekday: "Monday the thirtieth", "Sunday, December sixth" (the month when `say_day`
    names it, i.e. outside this month); a day within the week is its weekday already ("Friday")."""
    s = dates.say_day(d, today, time=False)
    wd = dates.DAY_NAMES[d.weekday()]
    if s.startswith("the "):
        return f"{wd} {s}"
    if s.split(" ")[0] in dates.MONTH_NAMES:
        return f"{wd}, {s}"
    return s


def _project_words(p) -> str:
    """A project's name as written in config, made speakable (one line, no markup)."""
    return " ".join(_pauses(_scrub(p, refs="drop")).split()[:NAME_WORDS]).rstrip(" ,") if p else ""


_NUMBER_ONLY = re.compile(r"[0-9]{1,12}(?:[.,][0-9]{1,6})?")
# Marks a voice does not pause at, said as a comma in what the view words say of a name, a project or searched words: a
# semicolon, a colon that is not a time's (10:30 stays), a hyphen with a space on each side, an en or em dash. A hyphen
# inside a word stays. Only the view words use it: Review's card (`short`, `flat`) says its names as it did.
_NO_PAUSE = re.compile(r"\s{0,3}(?:;|(?<![0-9]):|:(?![0-9])|\s-\s|[–—])\s{0,3}")
# A span of two times joined by a dash ("10:30 - 11:30", "9am–11am", "2 pm — 4 pm") is said with "to" (carried item 17); a
# time is h:mm, or an hour with am or pm, and a bare "9 - 5" is not one (it may be a score, a page range, a count).
_TIME = r"(?:[0-9]{1,2}:[0-5][0-9](?:\s?[ap]\.?m\.?)?|[0-9]{1,2}\s?[ap]\.?m\.?)"
_TIME_SPAN = re.compile(rf"(?<![0-9:])({_TIME})(?:\s{{1,3}}-\s{{1,3}}|\s{{0,3}}[–—]\s{{0,3}})({_TIME})(?![0-9:])", re.I)


def _pauses(s: str) -> str:
    """`s` with each mark a voice does not pause at said as a comma: "Plan Q4 — v2" → "Plan Q4, v2"; a dash between two
    times said "to": "Book 10:30 - 11:30 room" → "Book 10:30 to 11:30 room"."""
    s = _TIME_SPAN.sub(r"\1 to \2", s)
    s = _NO_PAUSE.sub(", ", " " + s + " ")
    s = re.sub(r"(?:,\s*){2,}", ", ", s)
    return " ".join(s.split()).strip(" ,")


def _task_name(t: dict, names: dict) -> str:
    """A task's short name; a name that is only a number is "the task 2" (else it is heard as a count)."""
    n = short((t or {}).get("name"), names=names, own=(t or {}).get("id"))
    if not n:
        return T["v_unnamed"]
    n = _pauses(n)                              # a semicolon, colon or dash is no pause a listener can count on
    if not n:
        return T["v_unnamed"]
    return T["v_task_named"].format(name=n) if _NUMBER_ONLY.fullmatch(n) else n


def _ref_name(ref, names: dict, own) -> tuple[str, bool]:
    """(another task's short name or "another task", whether a name was said)."""
    if type(ref) is int and ref != own and (names or {}).get(ref):
        n = _pauses(short(names[ref]))
        if n:
            return (T["v_task_named"].format(name=n) if _NUMBER_ONLY.fullmatch(n) else n), True
    return _name_of(ref, names, own), False


def _fact(t: dict, reason: dict, today: date) -> str:
    """", due Friday, firm": the date fact, its day the owner's already (`reason`'s `fact_day`, `definitions.reason`)."""
    r = reason or {}
    day = dates.say_day(r.get("fact_day"), today) if r.get("fact_day") else ""
    f = r.get("fact")
    if day and f == "overdue":
        return T["v_f_overdue"].format(day=day)
    if day and f == "slipped":
        return T["v_f_slipped"].format(day=day)
    if day and f == "due":
        return T["v_f_due_firm" if t.get("hard") else "v_f_due"].format(day=day)
    return T["v_f_none"]


_PLAN_DAY = re.compile(r"[0-9]{4}-[0-9]{2}-[0-9]{2}")


def plan_fact(t: dict, today: date) -> str:
    """", planned for Thursday" after the date fact of a row carrying a plan (`plans.FIELD`: an open task's live plan, or a
    staged one laid over it), or ", it was planned for Tuesday" for a day that has passed (a plan is never said to be late);
    "" for a row with none, a value that is not a day written YYYY-MM-DD, or a row whose `status` is there and is not open
    (a done or a drop staged over a planned task: only an open task is read as planned). A day ahead is said as a due's day
    is (`dates.say_day`: "today", "tomorrow", "Friday", "the thirtieth", "December fourth"); one back is "yesterday", its
    weekday two to six days back, else its month and day."""
    t = t or {}
    if "status" in t and t["status"] != "open":
        return ""
    day = t.get(plans.FIELD)
    if not isinstance(day, str) or not _PLAN_DAY.fullmatch(day):
        return ""
    try:
        d = date.fromisoformat(day)
    except ValueError:
        return ""
    n = (d - today).days
    if n >= 0:
        return T["v_f_planned"].format(day=dates.say_day(d, today, time=False))
    said = dates.DAY_NAMES[d.weekday()] if -6 <= n <= -2 else dates.say_day(d, today, time=False)
    return T["v_f_planned_past"].format(day=said)


def _extra(t: dict, today: date, extra: str | None) -> tuple[str, bool]:
    """(the view's extra fact, whether a person's name was said)."""
    if extra == "size":
        return (T["v_f_size"].format(size=size_words(t.get("effort"))), False) if t.get("effort") else ("", False)
    if extra in ("waits", "owed"):
        p = person(t.get("waiting_on" if extra == "waits" else "counterpart"))
        return T["v_f_waits" if extra == "waits" else "v_f_owed"].format(person=p or T["someone"]), bool(p)
    if extra == "later":
        day = dates.say_day(t.get("snoozed_until"), today, time=False) if t.get("snoozed_until") else ""
        return (T["v_f_later"].format(day=day), False) if day else ("", False)
    return "", False


def _why(t: dict, reason: dict, today: date, names: dict) -> tuple[str, set]:
    r = reason or {}
    w, n, own = r.get("why"), r.get("why_n"), (t or {}).get("id")
    if w == "top" and type(n) is int and n >= 1:
        return T["v_w_top"].format(nth=dates.ordinal_words(n)), set()
    if w == "manual":
        return T["v_w_manual"], set()
    if w == "needed":
        day = dates.say_day(r.get("why_day"), today, time=False) if r.get("why_day") else ""
        if day:
            nm, named = _ref_name(r.get("why_ref"), names, own)
            d = dates.parse_date(str(r.get("why_day")))                  # a goal's date that has passed is said in the past
            key = "v_w_needed_past" if d is not None and d < today else "v_w_needed"
            return T[key].format(name=nm, day=day), {"names"} if named else set()
        return "", set()
    if w == "frees" and type(n) is int and n >= 1:
        if n == 1:
            nm, named = _ref_name(r.get("why_ref"), names, own)
            return T["v_w_frees_1"].format(name=nm), {"names"} if named else set()
        return T["v_w_frees_n"].format(n=_ncap(n)), set()
    if w == "owed":
        p = person(t.get("counterpart"))
        return T["v_w_owed"].format(person=_cap(p or T["someone"])), {"people"} if p else set()
    if w == "quick":
        return T["v_w_quick"], set()
    if w == "start":
        return T["v_w_start"], set()
    if w == "mentions" and type(n) is int and n >= 2:
        return T["v_w_mentions"].format(n=view_count(n)), set()
    if w == "weight":
        p = _project_words(t.get("project"))
        return (T["v_w_weight"].format(project=p), set()) if p else ("", set())
    return "", set()


def why_words(row: dict, reason: dict, today: date, names: dict) -> str:
    """The one "why" sentence of a task line ("It's first on your Top list.", "Book the room needs it by Tuesday."), or ""."""
    return _why(row or {}, reason, today, names or {})[0]


def _line(t: dict, reason: dict, today: date, names: dict, extra: str | None, why: bool = True) -> tuple[str, set]:
    t = t or {}
    ex, said_person = _extra(t, today, extra)
    out = _cap(T["v_line"].format(name=_task_name(t, names), fact=_fact(t, reason, today) + plan_fact(t, today) + ex))
    marks = {"names"} | ({"people"} if said_person else set())
    why_of = (reason or {}).get("why")
    if why and not ((extra == "owed" and why_of == "owed") or (extra == "size" and why_of in ("quick", "start"))):     # never twice
        said, m = _why(t, reason, today, names)
        if said:
            out += " " + said
            marks |= m
    return out, marks


def task_line(row: dict, reason: dict, today: date, names: dict, *, extra: str | None = None) -> str:
    """One task as it is said: "Send the lab report, due Friday, firm. It's first on your Top list." `extra` adds the
    view's own fact: "size" (", sized extra small"), "waits" (", waiting on Dana Lee"), "owed" (", Dana Lee expects
    it"), "later" (", set aside until Friday"). Never a task number or a score."""
    return _line(row, reason, today, names or {}, extra)[0]


def _left(result: dict, rows: dict, today: date, nothing: bool = False) -> tuple[list[str], list[str], set]:
    """(the set-aside clauses, the other clauses, marks): later / waiting on a person / waiting on a task each said when
    at most two of the three are non-zero, else one clause with their sum; unsized, the next size and slipped always
    when non-zero. `staged` is never said. After a "Nothing …" sentence (`nothing`) the set-aside clauses do not say
    "more": nothing was listed for them to be more than."""
    lo = (result or {}).get("left_out") or {}
    cnt = {k: len(lo.get(k) or []) for k in ("later", "waits_person", "waits_task", "slipped", "unsized")}
    aside, other, marks = [], [], set()
    pre = "v_l0_" if nothing else "v_l_"
    nz = [k for k in _ASIDE if cnt[k]]
    if len(nz) == 3:
        aside.append(T[pre + "many"].format(n=_ncap(sum(cnt[k] for k in _ASIDE))))
    else:
        if cnt["later"]:
            aside.append(T["v_l0_later_1"] if nothing and cnt["later"] == 1 else T[pre + "later"].format(n=_ncap(cnt["later"])))
        if cnt["waits_person"] == 1:
            t = (rows or {}).get(lo["waits_person"][0]) or {}
            p = person(t.get("waiting_on"))
            aside.append(T[pre + "person_1"].format(person=p or T["someone"]))
            marks |= {"people"} if p else set()
        elif cnt["waits_person"]:
            aside.append(T[pre + "person"].format(n=_ncap(cnt["waits_person"])))
        if cnt["waits_task"]:
            aside.append(T[pre + "task_1"] if cnt["waits_task"] == 1 else T[pre + "task"].format(n=_ncap(cnt["waits_task"])))
    if cnt["unsized"]:
        other.append(T["v_l_unsized_1"] if cnt["unsized"] == 1 else T["v_l_unsized"].format(n=_ncap(cnt["unsized"])))
    ns = (result or {}).get("next_size") or None
    if isinstance(ns, dict) and type(ns.get("count")) is int and ns["count"] > 0 and ns.get("size"):
        k = "v_l_next_size_1" if ns["count"] == 1 else "v_l_next_size"
        other.append(T[k].format(n=_ncap(ns["count"]), size=size_words(ns["size"])))
    if cnt["slipped"]:
        other.append(T["v_l_slipped_1"] if cnt["slipped"] == 1 else T["v_l_slipped"].format(n=view_count(cnt["slipped"])))
    return aside, other, marks


def left_out_words(result: dict, rows: dict, today: date, *, nothing: bool = False) -> str:
    """What a view left out and counts, as sentences: "One more set for later. One more waits on Dana Lee.", "Four more
    are set aside or waiting.", "And two soft dates have passed.", "Three have no size yet.", "Two sized small would
    take longer."; after a "Nothing …" sentence (`nothing`) "One is set for later.", "Four are set aside or waiting.";
    "" when nothing was left out."""
    aside, other, _ = _left(result, rows, today, nothing)
    return " ".join(aside + other)


PROBLEM_WORDS = {("added", "past_only"): "v_past_only_added", ("freed", "past_only"): "v_past_only_freed",
                 ("quick", "no_list"): "v_no_list_quick"}


def problem_words(view: str, problem: str) -> str:
    """What a view can do, when the words asked of it are a problem it can say (`views.resolve`'s `past_only`; `quick`'s
    `no_list`, which the caller finds: no working list); "" else."""
    k = PROBLEM_WORDS.get((view, problem))
    return T[k] if k else ""


_NAME_COMMA = re.compile(r"(?<![0-9]),|,(?![0-9])")       # a comma that is not a number's ("$1,250" is one number)


def _join(items: list[str], days: bool) -> str:
    """"A, and B"; "A, B, and C"; names with a tail (a day, "added yesterday") each a sentence of their own: "A, Monday.
    B, Tuesday. And C, Friday", so a day is never heard as a name (only commas and full stops are pauses a listener can
    count on). A name that holds a comma itself is joined by full stops too (carried item 17): in a comma list "Plan Q4, v2,
    Review, draft, and Call Sam" no listener can count three names."""
    if len(items) <= 1:
        return "".join(items)
    if days or any(_NAME_COMMA.search(x) for x in items):
        return ". ".join(_cap(x) for x in items[:-1]) + ". And " + items[-1]
    return ", ".join(items[:-1]) + ", and " + items[-1]


def _said(result: dict) -> tuple[str, str, bool]:
    """(the project said, the person said, whether it was a loose match)."""
    s = (result or {}).get("said") or {}
    p = (result or {}).get("params") or {}
    project = _project_words(s.get("project") or p.get("project"))
    who = person(s.get("person") or p.get("person"))
    return project, who, bool(s.get("loose")) and bool(project or who)


def _minutes_of(result: dict) -> str:
    m = ((result or {}).get("params") or {}).get("minutes")
    if m is None:
        m = ((result or {}).get("said") or {}).get("minutes")
    return minutes_words(m) if type(m) is int and m > 0 else ""


def _window_of(result: dict, today: date) -> str:
    w = ((result or {}).get("params") or {}).get("window")
    return window_words(w, today) if w else ""


def _search_words(result: dict) -> str:
    """The searched words, cleaned as a stranger's text is (they may be), with no mark a listener cannot hear: no quote
    marks, no semicolon or colon, no closing punctuation (they are said before a full stop)."""
    q = ((result or {}).get("params") or {}).get("q") or ((result or {}).get("said") or {}).get("q")
    w = _quoted(flat(q, words=NAME_WORDS)) if q else ""
    return _pauses(w).rstrip(" .,!?")


EVENTS_SAID = 5                 # the view `day` names at most this many of the day's events, then "and N more"
EVENT_STEPS = (EVENTS_SAID, 3, 1)   # over MAX_LIST_SAY, fewer events are named (the rest in "and N more") before a task name goes
EVENT_CHARS = 60                # an event's title said in at most this many characters (cut on a word; one long word cut hard)
EVENTS_CHARS = 600              # the events sentence never passes one clip (`aloud.clips.MAX_CHARS`, pinned equal by a test)
_TAG = re.compile(r"<[^<>\n]{0,300}>")                  # an HTML tag in a calendar title: taken out whole
_STOPS = re.compile(r"[.!?;:]+(?=\s|$)")                # a mark that ends a sentence or a clause, inside a title


def _event_title(title, today: date) -> str:
    """An event's title (the calendar's text: others' words) as it is said inside “…”: cleaned as a mail's subject is
    (`subject`'s steps: one line, no Re: or Fwd:, nothing in brackets, cut at a spaced dash, bar or @, no numeric date, a
    shouted word in lower case, no HTML tag, address, link or `Task-N`, its own quote marks out), the whole title kept (no
    sentence of it dropped: a stop inside it becomes a space, so "Dr. Lee" is "Dr Lee"), no comma or other pause of its own
    (the events are a comma list), at most QUOTE_WORDS words and EVENT_CHARS characters; "" when nothing is left or it
    holds a forbidden word (the event is then counted but never named)."""
    s = _TAG.sub(" ", one_line(str(title if title is not None else ""))[:INPUT_CAP])
    for _ in range(5):
        s2 = _SUBJECT_PREFIX.sub("", s)
        if s2 == s:
            break
        s = s2
    s = _PARENS.sub(" ", s)
    m = _SUBJECT_CUT.search(s)
    if m and m.start() > 0:
        s = s[:m.start()]
    s = _MD_DATE.sub(" ", s)
    s = " ".join(w.lower() if w.strip("!?.,:;") in SHOUTING else w for w in s.split())
    s = _QUOTES.sub(" ", _scrub(s, today=today, refs="drop"))
    if FORBIDDEN.search(s):
        return ""
    s = _STOPS.sub(" ", _NAME_COMMA.sub(" ", _pauses(s)))
    ws = _trim_small(s.split()[:QUOTE_WORDS])
    out = " ".join(ws)
    if len(out) > EVENT_CHARS:                       # cut on a word where one fits, else the one long word where it stands
        head = out[:EVENT_CHARS]
        if out[EVENT_CHARS] != " " and " " in head:
            head = head[:head.rfind(" ")]
        out = " ".join(_trim_small(head.split()) or head.split())
    return out.strip(" .,!?")


def _event_items(result: dict, today: date) -> tuple[list[str], int]:
    """(the items that can be said, in start order: "“title” at 9 AM", "“title”, all day", "“title”"; how many events the day
    holds, those that cannot be named included). A time as a reminder's is said (`dates.say_time`)."""
    items, n = [], 0
    for e in (result or {}).get("events") or []:
        if not isinstance(e, dict):
            continue
        n += 1
        name = _event_title(e.get("title"), today)
        if not name:
            continue
        title = f"“{name}”"
        hm = e.get("time")
        m = re.fullmatch(r"([01][0-9]|2[0-3]):([0-5][0-9])", hm) if isinstance(hm, str) else None
        if e.get("all_day"):
            items.append(T["v_ev_all_day"].format(title=title))
        elif m:
            items.append(T["v_ev_at"].format(title=title, time=dates.say_time(int(m.group(1)), int(m.group(2)))))
        else:
            items.append(title)
    return items, n


def _events(result: dict, today: date, named: int = EVENTS_SAID) -> tuple[str, set] | None:
    """The view `day`'s events sentence, naming at most `named` events ("One event, “Standup” at 9 AM.", "Three events,
    “Retreat”, all day, “A” at 9 AM, and “B” at 2:30 PM.", "Six events, … five named, and one more."). Every event the day
    holds is counted, one whose title cannot be said only in the total and in "and N more" ("Four events, A, B, C, and one
    more."; with none that can be named, "One event." or "Two events."). Marked "words" (the titles are others'). Never over
    EVENTS_CHARS: fewer are named until it fits. None when the day holds no event."""
    items, n = _event_items(result, today)
    if n == 0:
        return None
    k = min(max(1, named), len(items))
    while True:
        shown, rest = items[:k], n - k
        if not shown:
            say = T["v_ev_bare_1"] if n == 1 else T["v_ev_bare"].format(n=_ncap(n))
        elif rest == 0 and n == 1:
            say = T["v_ev_1"].format(evs=shown[0])
        elif rest == 0:
            say = T["v_ev"].format(n=_ncap(n), evs=", ".join(shown[:-1]) + ", and " + shown[-1])
        else:
            say = T["v_ev_more"].format(n=_ncap(n), evs=", ".join(shown), m=view_count(rest))
        if len(say) <= EVENTS_CHARS or k <= 1:
            return say, {"words"}
        k -= 1


def _none(view: str, result: dict, today: date) -> tuple[str, set]:
    project, who, _ = _said(result)
    if view in ("most_important", "ready", "all_open", "project") and project:
        return T["v_none_project"].format(project=project), set()
    if view == "due":
        return T["v_none_due"].format(window=_window_of(result, today)), set()
    if view == "fits":
        return T["v_none_fits"].format(minutes=_minutes_of(result)), set()
    if view in ("waiting", "owed") and who:
        return T[f"v_none_{view}_who"].format(person=who), {"people"}
    if view == "added":
        return T["v_none_added"].format(window=_window_of(result, today) or T["v_win_today"]), set()
    if view == "planned":
        return T["v_none_planned"].format(window=_window_of(result, today) or T["v_win_today"]), set()
    if view == "day":
        return T["v_none_day"].format(window=_window_of(result, today)), set()
    if view == "freed" and _window_of(result, today):
        return T["v_none_freed_in"].format(window=_window_of(result, today)), set()
    if view == "search":
        q = _search_words(result)
        return (T["v_none_search"].format(words=q), {"words"}) if q else (T["v_none_search_bare"], set())
    return T[f"v_none_{view}"], set()


def _head(view: str, n: int, result: dict, today: date) -> tuple[str, set]:
    """The head of a list (not the overdue form, whose names are inside it)."""
    project, who, _ = _said(result)
    one = n == 1
    if view in ("most_important", "ready", "all_open", "project") and project:
        return T["v_h_project"].format(project=project, n=_ncap(n)), set()
    if view in ("most_important", "ready"):
        return T["v_h_ready"].format(n=_ncap(n)), set()
    if view == "all_open":
        return (T["v_h_open_1"] if one else T["v_h_open"].format(n=_ncap(n))), set()
    if view == "fits":
        m = _minutes_of(result)
        return (T["v_h_fits_1"].format(minutes=m) if one else T["v_h_fits"].format(n=_ncap(n), minutes=m)), set()
    if view == "due":
        w = _window_of(result, today)
        return (T["v_h_due_1"].format(window=w) if one else T["v_h_due"].format(n=_ncap(n), window=w)), set()
    if view == "waiting":
        if who:
            return (T["v_h_waiting_who_1"].format(person=who) if one else T["v_h_waiting_who"].format(n=_ncap(n), person=who)), {"people"}
        return (T["v_h_waiting_1"] if one else T["v_h_waiting"].format(n=_ncap(n))), set()
    if view == "owed":
        if who:
            return T["v_h_owed_who"].format(n=_ncap(n), person=who), {"people"}
        return T["v_h_owed"].format(n=_ncap(n)), set()
    if view == "slipped":
        return (T["v_h_slipped_1"] if one else T["v_h_slipped"].format(n=_ncap(n))), set()
    if view == "added":
        return T["v_h_added"].format(n=_ncap(n), window=_window_of(result, today) or T["v_win_today"]), set()
    if view == "planned":
        w = _window_of(result, today) or T["v_win_today"]
        return (T["v_h_planned_1"].format(window=w) if one else T["v_h_planned"].format(n=_ncap(n), window=w)), set()
    if view == "day":
        w = _window_of(result, today)
        return (T["v_h_day_1"].format(window=w) if one else T["v_h_day"].format(n=_ncap(n), window=w)), set()
    if view == "search":
        q = _search_words(result)
        if q:
            return (T["v_h_search_1"].format(words=q) if one else T["v_h_search"].format(n=_ncap(n), words=q)), {"words"}
        return (T["v_h_search_bare_1"] if one else T["v_h_search_bare"].format(n=_ncap(n))), set()
    return T[f"v_h_{view}"].format(n=_ncap(n)), set()                          # top, later, freed


def _single_day(result: dict) -> bool:
    """Whether the view's window is one day (today, tomorrow, on Friday): its names then carry no day."""
    w = ((result or {}).get("params") or {}).get("window") or {}
    w = w._asdict() if hasattr(w, "_asdict") else w if isinstance(w, dict) else {}
    start = _iso_day(w.get("start"))
    return start is not None and start == _iso_day(w.get("end"))


def _item(key: str, result: dict, rows: dict, today: date, names: dict, days: bool, tz) -> tuple[str, bool]:
    """One name of a list, with its day in a days view: "Send the consent form, Thursday"; in the two views that look
    back, the day with its verb, "Call Sam, added yesterday", "Call Sam, free since yesterday" (a bare day after a name
    is heard as its due day); in `planned` over a window of several days, the plan's day, "Book the hall, on Friday"."""
    from . import definitions
    i = int(key[2:])
    t = (rows or {}).get(i) or {"id": i, "name": (names or {}).get(i)}
    name = _task_name(t, names)
    if not days:
        return name, False
    view = result.get("view")
    if view in ("due", "slipped"):
        v = ((result.get("reasons") or {}).get(key) or {}).get("fact_day")
        day = dates.say_day(v, today) if v else ""
    elif view == "planned":                    # a window of several days: each name with its plan's day ("on Tuesday", "tomorrow")
        v = t.get(plans.FIELD) if t.get("status", "open") == "open" else None
        d = _iso_day(v) if isinstance(v, str) and _PLAN_DAY.fullmatch(v) else None
        day = dates.say_day(d, today, time=False) if d else ""
        if day and (d - today).days >= 2:      # "today" and "tomorrow" as they are, a later day "on Friday" (window_words' one day)
            day = T["v_win_on"].format(day=day)
        return (T["v_d_planned"].format(name=name, day=day), True) if day else (name, False)
    else:
        stamp = t.get("created_at") if view == "added" else (t.get("rel") or {}).get("freed_at")
        d = definitions.due_day(stamp, tz) if stamp else None            # the owner's day of a stamp (`tz`)
        day = dates.say_day(d, today) if d else ""
        return (T["v_d_added" if view == "added" else "v_d_freed"].format(name=name, day=day), True) if day else (name, False)
    return (f"{name}, {day}", True) if day else (name, False)


def _names_said(keys: list[str], result: dict, rows: dict, today: date, names: dict, days: bool, tz) -> str:
    """The names of `keys` as one run of words: full stops between them when any name carries a tail (a day, "added
    yesterday"), else the comma list."""
    items = [_item(k, result, rows, today, names, days, tz) for k in keys]
    return _join([x for x, _ in items], any(tail for _, tail in items))


def _words_in(ss: list[str]) -> int:
    return sum(_words(s) for s in ss)


def view_words(result: dict, rows: dict, today: date, names: dict, *, start: int = 0, shape: str | None = None, tz=None) -> dict:
    """What is said for a named view (`views.run`'s result, with its `rows` and `names`): {"say", "keys_said" (the keys
    whose names were said, in order), "next_start" (where "more" reads on), "from_others" (of "names", "people",
    "words": what in `say` others may have written)}. `shape` "pick" or "list" (default: the view's own); `start` > 0
    reads on after "more": the next LIST_NAMES names and "And N more." `tz` (the owner's zone) says the day of a stamp
    in `added` and `freed`. At most MAX_LIST_SAY words: names drop from the end (the count grows), then the set-aside
    clauses; the head and the first name stay. Raises ValueError for the review view (Review says its own) or a view
    that is not one. Pure."""
    from .views import VIEWS
    r = result or {}
    view = r.get("view")
    spec = VIEWS.get(view)
    if spec is None or spec["shape"] == "review":
        raise ValueError(f"no list words for the view {view!r}")
    shape = shape or spec["shape"]
    if shape not in ("pick", "list"):
        raise ValueError(f"not a shape: {shape!r}")
    rows, names = rows or {}, names or {}
    keys = [k for k in r.get("keys") or [] if isinstance(k, str) and k.startswith("t:")]
    total = r.get("total") if type(r.get("total")) is int else len(keys)
    days = (view in DAYS_VIEWS and not (view in ("due", "added") and _single_day(r))) or (view == "planned" and bool(_window_of(r, today)) and not _single_day(r))
    project, who, loose = _said(r)
    took = (T["v_took"].format(name=project or who), {"people"} if who and not project else set()) if loose else None

    def done(pieces: list[tuple[str, set]], said: list[str], nxt: int) -> dict:
        marks = set().union(*(m for _, m in pieces)) if pieces else set()
        return {"say": " ".join(s for s, _ in pieces if s), "keys_said": said, "next_start": nxt,
                "from_others": [m for m in _MARKS if m in marks]}

    lead: list = []                     # the view `day`'s events sentence, first on the first page (never after "more")

    def events_at(k: int) -> None:
        evs = _events(r, today, k) if view == "day" else None
        lead[:] = [evs] if evs else []

    def capped(build, n_names: list[int]) -> dict:
        """`build(counts, aside)` → (pieces, said keys); for the view `day`, fewer events are named first (EVENT_STEPS, the
        rest said in "and N more"), then names drop from the end of the last part that has more than the first name, then
        the set-aside clauses go."""
        counts, aside = list(n_names), True
        for k in (EVENT_STEPS if lead else ()):
            events_at(k)
            pieces, said, nxt = build(counts, aside)
            if _words_in([s for s, _ in pieces]) <= MAX_LIST_SAY:
                return done(pieces, said, nxt)
        while True:
            pieces, said, nxt = build(counts, aside)
            if _words_in([s for s, _ in pieces]) <= MAX_LIST_SAY:
                return done(pieces, said, nxt)
            j = next((j for j in range(len(counts) - 1, -1, -1) if counts[j] > 0 and sum(counts) > 1), None)
            if j is not None:
                counts[j] -= 1
            elif aside:
                aside = False
            else:
                return done(pieces, said, nxt)

    def left(aside: bool, nothing: bool = False) -> list[tuple[str, set]]:
        aside_l, other_l, left_marks = _left(r, rows, today, nothing)
        out = [(s, set()) for s in (aside_l if aside else [])] + [(s, set()) for s in other_l]
        if aside and left_marks and out:
            out[0] = (out[0][0], set(left_marks))
        return out

    # "more": the next names, then what is left
    if start > 0:
        rest = keys[start:]
        if not rest:                    # past the end (or past a cut list): nothing more can be named
            return done([(T["v_no_more"], set())], [], start)

        def more(counts, aside):
            ks = rest[:counts[0]]
            body = _cap(_names_said(ks, r, rows, today, names, days, tz)) + "."
            left_n = total - start - len(ks)
            pieces = [(body, {"names"})] + ([(T["v_more"].format(n=view_count(left_n)), set())] if left_n > 0 else [])
            return pieces, ks, start + len(ks)
        return capped(more, [min(LIST_NAMES, len(rest))])

    # the view `day`: its events sentence first, on the first page (never after "more")
    events_at(EVENTS_SAID)

    # nothing found
    if total <= 0 or not keys:
        none = _none(view, r, today)
        return capped(lambda counts, aside: (([took] if took else []) + lead + [none] + left(aside, nothing=True), [], 0), [])

    # a pick: the first task's line, how many after it, what was left out
    if shape == "pick":
        first = keys[0]
        i = int(first[2:])
        t = rows.get(i) or {"id": i, "name": names.get(i)}
        reason = (r.get("reasons") or {}).get(first)
        head = []
        if took:
            head = [(T["v_h_project_loose"].format(project=project, n=_ncap(total)), set()) if project else took]
        w = _window_of(r, today) if view == "due" else ""
        over_keys = next((p.get("keys") or [] for p in r.get("parts") or [] if p.get("part") == "overdue"), []) if w else []
        if w and first in over_keys:            # an overdue task first: the overdue count, its line, then the window's count
            n_over = len(over_keys)
            n_main = total - n_over
            head.append((T["v_h_overdue_1"] if n_over == 1 else T["v_h_overdue"].format(n=_ncap(n_over)), set()))
            after = [(T["v_h_then"].format(n=view_count(n_main), window=w) if n_main > 0 else T["v_none_due"].format(window=w), set())]
        elif w:                                 # the window's span qualifies the count of the rest
            after = [(T["v_only_due"].format(window=w) if total <= 1 else T["v_more_after_due_1"].format(window=w) if total == 2
                      else T["v_more_after_due_n"].format(n=_ncap(total - 1), window=w), set())]
        else:
            after = [] if total <= 1 else [(T["v_more_after_1"] if total == 2 else T["v_more_after_n"].format(n=_ncap(total - 1)), set())]
        # over sixty words a pick names fewer events (the view `day`), then sheds its set-aside clauses, then its why; never
        # the lead, the span or the count
        def pick(aside: bool, why: bool) -> list:
            return head[:1 if took else 0] + lead + head[1 if took else 0:] + [_line(t, reason, today, names, EXTRA.get(view), why=why)] \
                + after + left(aside)
        for k in (EVENT_STEPS if lead else (None,)):
            if k is not None:
                events_at(k)
            pieces = pick(True, True)
            if _words_in([s for s, _ in pieces]) <= MAX_LIST_SAY:
                return done(pieces, [first], 1)
        for aside, why in ((False, True), (False, False)):
            pieces = pick(aside, why)
            if _words_in([s for s, _ in pieces]) <= MAX_LIST_SAY:
                break
        return done(pieces, [first], 1)

    # a list: the head, at most LIST_NAMES names, "And N more.", what was left out
    parts = {p.get("part"): [k for k in p.get("keys") or [] if k in keys] for p in r.get("parts") or []}
    over = keys if view == "overdue" else (parts.get("overdue") or []) if view == "due" else []
    main = [k for k in keys if k not in set(over)]
    n_over = total if view == "overdue" else len(over)
    n_main = total - n_over

    def build(counts, aside):
        co, cm = counts
        said = over[:co] + main[:cm]
        pieces = ([took] if took else []) + lead
        if over:                                # "Two overdue. A, and B." then "Then N due …. C, Thursday."
            items = [_item(k, r, rows, today, names, False, tz)[0] for k in over[:co]]
            pieces.append((T["v_h_overdue_1"] if n_over == 1 else T["v_h_overdue"].format(n=_ncap(n_over)), set()))
            pieces.append((_cap(_join(items, False)) + ".", {"names"}))
            if n_over > co:                     # the overdue part's own "And N more.", before the week is named
                pieces.append((T["v_more"].format(n=view_count(n_over - co)), set()))
            if view == "due" and n_main > 0:
                pieces.append((T["v_h_then"].format(n=view_count(n_main), window=_window_of(r, today)), set()))
                if cm:
                    body = _names_said(main[:cm], r, rows, today, names, days, tz)
                    pieces.append((_cap(body) + ".", {"names"}))
                    if n_main > cm:
                        pieces.append((T["v_more"].format(n=view_count(n_main - cm)), set()))
                # with no name for it, its count was just said: no "And N more." after it
        else:
            pieces.append(_head(view, total, r, today))
            pieces.append((_cap(_names_said(main[:cm], r, rows, today, names, days, tz)) + ".", {"names"}))
            if total > cm:
                pieces.append((T["v_more"].format(n=view_count(total - cm)), set()))
        return pieces + left(aside), said, len(said)

    co = min(LIST_NAMES, len(over))
    return capped(build, [co, min(LIST_NAMES - co, len(main))])
