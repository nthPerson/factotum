"""The voice guide (the assistant, stage 5, Task 7): a how-to and a spoken command reference, built from the matcher's own
tables, for "What can I say?" (`GET /api/voice/guide`, the page's overlay at /help/voice). Pure: no database, no network;
it reads `match`'s tables, `spoken.TEMPLATES`' option words, `assist`'s fixed reply to "send it" and the config.

Every phrase listed is one the matcher takes in the state its entry names (`tests/test_voice_guide.py` runs each through the
real `match.match_in` in `state_for(entry.state)`), so the guide never lists a command that does not work. Where a matcher
table holds literal phrases (COMMANDS, SESSION_ASKS, MODE_ASKS, WALKS, CARDS, CAPTURES, CHOICE_ANSWERS, FINDING_ROWS, an
option's `o_` words) the phrase is read from that table by its key when the guide is built (`_take`, `_tpl`), never typed
again here; for a row that takes a day, a place, a name, a span or minutes the example is written here once. A key of COMMANDS,
SESSION_ASKS, MODE_ASKS, WALKS, CARDS, CAPTURES, VIEW_ASKS, CHANGES, REFERENCES, STATS_ASKS or STATS_FOLLOW with no entry must have its `NOT_LISTED`
line (a test holds that), so a new voice command fails until it is listed or left out on purpose.

What only Claude answers (a sentence in his own words, a lookup on the web, a question to one of his sources, a prompt for
Claude Code) is in `MODEL_ENTRIES`, never claimed as a fixed command (a test holds that the matcher takes none of them).
Every fixed word drawn is in `WORDS` (the forbidden-words test reads it); a project's name and a source's label are the
owner's config text, which the page draws through `esc()`."""
from __future__ import annotations

import re
from dataclasses import dataclass, replace
from datetime import date

from .. import config as C, dates, definitions, followups, spoken, tags
from . import assist as A, match as M, state as S

GROUPS: tuple[str, ...] = ("review", "lists", "stats", "stepping", "changes", "adding", "cards", "lookups", "sources", "handoff", "session", "ask")

WORDS: dict[str, str] = {
    # the groups: a title and when they apply
    "t_review": "On Review, while an item is read",
    "w_review": "Review aloud reads each item and listens. Answer with one of these, or tap.",
    "t_lists": "Asking for a list",
    "w_lists": "Anywhere with Talk. Factotum reads the list, and the first task comes into focus.",
    "t_stats": "How your work went",
    "w_stats": "Anywhere with Talk, and while Review aloud reads.",
    "t_stepping": "Going through a list",
    "w_stepping": "After a list was read. Say step through them, then go one task at a time.",
    "t_changes": "Changing the task in focus",
    "w_changes": "Each change is staged in the tray. Nothing is written until you apply.",
    "t_adding": "Adding a task",
    "w_adding": "Everything after these words is the task, as you said it. It is added at once, and undo takes it back.",
    "t_cards": "Cards that wait",
    "w_cards": "What Claude suggests waits on a card until you accept or discard it.",
    "t_lookups": "Looking things up",
    "w_lookups": "Claude asks before it reads the web, and tells you what it found.",
    "t_sources": "Your sources",
    "w_sources": "Claude reads the sources you named in Settings.",
    "w_sources_on": "Claude reads {labels}, the sources named in Settings.",
    "t_handoff": "A prompt for Claude Code",
    "w_handoff": "Claude drafts the prompt on a card. It is sent only when you tap Send on the screen.",
    "t_session": "The session",
    "w_session": "Anywhere while the voice is on.",
    "t_ask": "In your own words",
    "w_ask": "Anything else goes to Claude, which answers aloud and stages what it would change.",
    # what each phrase does
    "d_rec": "Takes the answer Factotum suggests.",
    "d_done": "Marks it done.",
    "d_keep": "Keeps it as it is.",
    "d_drop": "Drops it.",
    "d_later": "Puts it off until that day.",
    "d_pin": "Pins it to Top.",
    "d_longterm": "Makes it long-term.",
    "d_remind": "Adds a reminder at that time.",
    "d_create": "Makes the suggested task.",
    "d_dismiss": "Dismisses the suggestion.",
    "d_keep_all": "Keeps every task in the group.",
    "d_one_by_one": "Goes through the group one task at a time.",
    "d_next": "Goes on to the next one, leaving this one as it is.",
    "d_back": "Goes back to the one before.",
    "d_more": "Tells you more about it.",
    "d_repeat": "Says it again.",
    "d_pause": "Pauses. Tap Resume to go on.",
    "d_stop": "Stops the voice. What is staged stays in the tray.",
    "d_undo": "Takes back the last thing staged.",
    "d_apply": "Reads back what is staged and asks before it applies.",
    "d_status": "Says how many items are left.",
    "d_continue": "Goes on after a pause point.",
    "d_yes": "Answers the question with yes.",
    "d_no": "Answers the question with no.",
    "d_most_important": "Picks the most important task.",
    "d_overdue_pick": "Picks the most pressing overdue task.",
    "d_overdue_list": "Lists the overdue tasks.",
    "d_top": "Lists the tasks pinned to Top.",
    "d_waiting": "Lists who you are waiting on.",
    "d_owed": "Lists who is waiting on you.",
    "d_all_open": "Counts your open tasks.",
    "d_due": "Lists what is due in that span of days.",
    "d_planned": "Lists what you planned for that span of days.",
    # calendar edit and Talk (2026-11-28): a slot said in the calendar's screen words, on the Calendar tab
    "d_screen_day": "Lists that for the day you selected on the calendar.",
    "d_screen_span": "Lists that for the days the calendar shows.",
    "d_day": "Reads the day you selected on the calendar. Its events first, then what is due or planned.",
    "d_planned_today": "Lists what you planned for today.",
    "d_fits": "Picks a task that fits that much time.",
    "d_project_list": "Lists the tasks of that project.",
    "d_project_pick": "Picks the most important task of that project.",
    "d_nth": "Brings that one into focus and reads it.",
    "d_that": "Reads the task in focus again.",
    "d_which": "Says which task is in focus.",
    "d_number": "Says the task's number.",
    "d_ref_next": "Reads the next one on the list.",
    "d_ref_before": "Reads the one before it on the list.",
    "d_ref_more": "Reads the next few, or more about the task in focus.",
    "d_again": "Reads the list again.",
    "d_what_about": "The same list for another span of days.",
    "d_st_week": "This week so far: what came in, finished and dropped.",
    "d_st_month": "The same for this month.",
    "d_st_span": "The same for any span, like last month or October.",
    "d_st_finished": "What you finished.",
    "d_st_effort": "Where estimated effort went, by project.",
    "d_st_follow": "Outside deadlines and your own commitments, on time.",
    "d_st_follow_span": "The same for a span.",
    "d_st_and": "Right after an answer, the same for another span.",
    "d_st_compare": "Right after an answer, set against another span.",
    "d_st_split": "Right after an answer, by project.",
    "m_st_compare": "Two months side by side, through Claude.",
    "m_st_slipped": "Which project slipped most, through Claude.",
    "d_step": "Starts going through the list one task at a time.",
    "d_walk_next": "Goes on to the next task.",
    "d_walk_skip": "Skips this task for now.",
    "d_walk_keep": "Leaves it as it is and goes on.",
    "d_walk_back": "Goes back one task.",
    "d_walk_continue": "Goes on after a pause point.",
    "d_c_done": "Stages it as done.",
    "d_c_drop": "Stages it as dropped.",
    "d_c_keep": "Takes back a close you staged on it.",
    "d_c_later": "Stages it for later, until that day.",
    "d_c_move": "Stages a new due date.",
    "d_c_meant": "Corrects the day you just gave.",
    "d_c_firm": "Makes its date firm.",
    "d_c_not_firm": "Makes its date soft.",
    "d_c_pin": "Stages it on Top.",
    "d_c_unpin": "Takes it off Top.",
    "d_c_remind": "Stages a reminder at that time.",
    "d_c_project": "Files it under that project.",
    "d_c_note": "Adds your words to it as a note.",
    "d_c_nth_drop": "Drops that one of the list. It asks first.",
    "d_c_nth_pin": "Pins that one of the list. It asks first.",
    "d_c_nth_unpin": "Takes that one of the list off Top. It asks first.",
    "d_c_nth_keep": "Takes back a close staged on that one. It asks first.",
    "d_c_nth_done": "Marks that one of the list done. It asks first.",
    "d_c_plan": "Stages the day you mean to work on it. It is never a due date.",
    "d_c_clear_plan": "Takes its planned day away.",
    "d_c_nth_plan": "Plans that one of the list for that day. It asks first.",
    "d_c_plan_screen": "Plans it for the day you selected on the calendar.",
    "d_m_plan": "Claude stages the day you mean to work on it, also while Review aloud reads.",
    "d_m_edit_many": "Claude stages the change on each task you name. Factotum reads them back and nothing is saved until you say apply.",
    "d_add": "Adds the task you said, at once.",
    "d_add_remind": "Adds the task with a reminder at the time you said.",
    "d_accept": "Accepts the card just read.",
    "d_discard": "Discards the card just read.",
    "d_finding_task": "Adds what was found to the task you asked about, as a note. It asks first.",
    "d_finding_focus": "Adds what was found to the task in focus, as a note. It asks first.",
    "d_waiting_cards": "Reads the cards that wait, one at a time.",
    "d_staged": "Says what is staged.",
    "d_where": "Says where you were.",
    "d_help": "Says what you can say, and points here.",
    "d_review": "Goes back to Review.",
    "d_choice_first": "Answers a question of two with the first.",
    "d_choice_other": "Answers a question of two with the other one.",
    "d_send_tap": "Never sends. It says to tap Send on the screen.",
    "d_m_sentence": "Claude does what you asked and stages any change for your apply.",
    "d_m_question": "Claude answers from your tasks and what they link to.",
    "d_m_web": "Claude looks it up on the web after you say yes.",
    "d_m_source": "Claude asks your sources.",
    "d_m_handoff": "Claude drafts a prompt for Claude Code on a card.",
    "d_m_how": "Says how a prompt you sent is going.",
    "d_f_took": "Answers how much of your own time a finished task took.",
    "d_f_dropped": "Answers why a dropped task went.",
    "d_f_unsure": "Says you are not sure. The question is not asked again.",
    "d_f_options": "On a time question, says its six answers.",
    "d_f_length": "Answers a time question with a length in your own words; the nearest answer is staged.",
    "d_f_tag_right": "Says the tag Factotum gave a finished task is right.",
    "d_f_tag_not_right": "Says the tag is not right. For a kind of work, Factotum then asks which kind it was.",
    "d_f_tag_kind": "Names the kind of work a finished task was, alone or after it was.",
    "d_f_tag_options": "On a question about the kind of work, names the kinds you can say.",
    "d_link": "On a suggested link, links the two tasks. When the kind of link is not known, Factotum asks which way.",
    "d_not_related": "On a suggested link, says the two tasks are not related.",
    "d_link_way": "On a suggested link, says which way the two are linked. This one is the task being read, the other the task the link names.",
    # where a switched-off feature is turned on
    "off_review_aloud": "Turn on Review aloud in Settings, under Review and lifecycle.",
    "off_assist": "Turn on Talk on every tab (the assistant) in Settings, under Review and lifecycle.",
    "off_sentences": "Turn on Answer sentences with Claude in Settings, under Review and lifecycle.",
    "off_web": "Turn on Web lookups in Settings, under Web lookups and your sources.",
    "off_sources": "Name a source and tick its tools in Settings, under Web lookups and your sources.",
    "off_handoff": "Turn on Hand-off to Claude Code in Settings, under Hand-off.",
    # the how-to
    "h_start": "Start",
    "h_start_1": "On Review, tap Review aloud. Factotum reads each item and waits for your answer.",
    "h_start_2": "On any other tab, tap Talk and ask for something, for example what's overdue.",
    "h_answer": "Answer",
    "h_answer_1": "Speak when the voice stops. Or tap Type and type the same words.",
    "h_answer_2": "The words below are answered at once. Say the whole phrase and nothing else.",
    "h_answer_3": "A longer sentence goes to Claude, when Answer sentences with Claude is on.",
    "h_listen_off": "Listening is off, so type your answers, or turn on Listen for answers in Settings, under Review and lifecycle.",
    "h_apply": "Nothing is final until you apply",
    "h_apply_1": "Every change is staged in the tray at the bottom of the screen.",
    "h_apply_2": "Say apply, then yes, or tap Apply all.",
    "h_apply_3": "Say undo to take back the last thing staged.",
    "costs": "Fixed commands are answered at once and are free. A sentence Claude answers is a paid run, priced at API rates, "
             "which on a subscription is not a bill. The figures are in Settings, beside Answer sentences with Claude.",
}

# A normalised table phrase as it is shown: the apostrophes `match.normalise` takes out put back, and "i" as "I".
_SHOW = {"whats": "what's", "thats": "that's", "lets": "let's", "ive": "I've", "im": "I'm", "whos": "who's", "dont": "don't", "i": "I"}
# The phrase of a set the guide shows, when the set holds it (else the shortest of the set).
_PREFER = {("SESSION_ASKS", "help"): "what can i say", ("FOLLOWUP_ASKS", "options"): "what are the options", ("SESSION_ASKS", "staged"): "whats staged",
           ("SESSION_ASKS", "where"): "where were we", ("SESSION_ASKS", "waiting"): "whats waiting",
           ("MODE_ASKS", "review"): "back to review", ("COMMANDS", "status"): "how many left", ("CONTINUE", ""): "keep going",
           ("CHOICE_ANSWERS", "first"): "the first one", ("CHOICE_ANSWERS", "other"): "the other one"}
# Examples for the slots, written here once.
_SLOT = {"window": "this week", "window_b": "tomorrow", "window_c": "next week", "minutes": "ten minutes", "day": "Friday",
         "remind": "tomorrow at nine", "nth": "second", "num": "three", "rest": "the venue changed", "span": "last month"}
_CAPTURE_EXAMPLE = {"add a task to": "call the dentist by Thursday", "remind me to": "take the bins out at seven"}
_CAPTURE_DEFAULT = "buy printer paper"


@dataclass(frozen=True)
class Entry:
    """One fixed phrase: `say` a whole utterance as shown (a project's place `{project}`, filled from the config);
    `does_key` its line in WORDS; `state` the name `state_for` builds the matcher state from; `expect` the (kind, what) the
    matcher gives (a `Match`'s option or move as its what; `("reply", key)` for Assist mode's fixed reply `assist._later_ask`);
    `src` the (table, key or pattern) the phrase was read from or fits."""
    group: str
    say: str
    does_key: str
    state: str
    expect: tuple
    src: tuple | None = None


@dataclass(frozen=True)
class ModelEntry:
    """A sentence only Claude answers: `needs` the switches beyond sentences (sentences | web | source | handoff)."""
    group: str
    say: str
    does_key: str
    needs: str


def show(phrase: str) -> str:
    """A normalised table phrase as the guide shows it."""
    return " ".join(_SHOW.get(w, w) for w in phrase.split(" "))


def _take(table_name: str, key: str, phrases) -> str:
    """The phrase of a table's set for `key`, read from the table: the preferred one when the set holds it, else the key's
    own words when the set holds them, else the shortest (then the first in order)."""
    ws = sorted(phrases, key=lambda p: (len(p), p))
    if not ws:
        raise ValueError(f"{table_name}[{key!r}] holds no phrase")
    pref = _PREFER.get((table_name, key))
    if pref in phrases:
        return pref
    own = key.replace("_", " ")
    return own if own in phrases else ws[0]


def _tpl(key: str) -> str:
    return spoken.TEMPLATES[key]


def _fill(pattern: str, **slot) -> str:
    """A VIEW_ASKS / CHANGES / REFERENCES pattern with every slot filled by an example (two only in the plan's compounds), the
    fixed words as shown."""
    parts = re.split(r"<([a-z]+)>", pattern)
    if len(parts) == 1:
        return show(pattern)
    out = []
    for i, part in enumerate(parts):
        if i % 2:
            out.append(slot.get(part, _SLOT.get(part, "")))
        elif part.strip():
            out.append(show(part.strip()))
    return " ".join(out)


def _keys_of(table: dict, value) -> list[str]:
    return [k for k, v in table.items() if v == value]


def build_entries() -> tuple[Entry, ...]:
    """Every fixed entry, read from the matcher's tables as they are now (a changed table changes the guide)."""
    out: list[Entry] = []
    E = out.append
    # --- review: Review's own table (match.match), the item's option words from spoken.TEMPLATES
    E(Entry("review", "yes", "d_rec", "review item", ("decide", "rec"), ("YES_PLAIN", "yes")))
    for i, d in (("done", "d_done"), ("keep", "d_keep"), ("drop", "d_drop")):
        E(Entry("review", _tpl(f"o_{i}"), d, "review item", ("decide", i), ("TEMPLATES", f"o_{i}")))
    E(Entry("review", "later " + _SLOT["day"], "d_later", "review item", ("decide", "later")))
    E(Entry("review", _tpl("o_pin"), "d_pin", "review item", ("beside", "pin"), ("TEMPLATES", "o_pin")))
    E(Entry("review", _tpl("o_longterm"), "d_longterm", "review item", ("beside", "longterm"), ("TEMPLATES", "o_longterm")))
    E(Entry("review", "remind me " + _SLOT["remind"], "d_remind", "review item", ("remind", None)))
    E(Entry("review", _tpl("o_create"), "d_create", "review card", ("decide", "create"), ("TEMPLATES", "o_create")))
    E(Entry("review", _tpl("o_card_dismiss"), "d_dismiss", "review card", ("decide", "dismiss"), ("TEMPLATES", "o_card_dismiss")))
    E(Entry("review", _tpl("o_keep_all"), "d_keep_all", "review group", ("decide", "keep_all"), ("TEMPLATES", "o_keep_all")))
    # the suggested link's question (2026-11-29): Link, Not related, and one of the ways of a link whose kind is not known
    E(Entry("review", _tpl("o_link_1"), "d_link", "review link", ("decide", "link:1"), ("TEMPLATES", "o_link_1")))
    E(Entry("review", _tpl("o_not_related_1"), "d_not_related", "review link", ("decide", "not_related:1"), ("TEMPLATES", "o_not_related_1")))
    E(Entry("review", _tpl("o_has_step_1"), "d_link_way", "review link", ("decide", "has_step:1"), ("TEMPLATES", "o_has_step_1")))
    # task stats 1f: a follow-up question's answers (an example of each kind, and Not sure)
    E(Entry("review", _tpl("o_few_hours"), "d_f_took", "review followup took", ("decide", "few_hours"), ("TEMPLATES", "o_few_hours")))
    E(Entry("review", _tpl("o_no_time"), "d_f_dropped", "review followup dropped", ("decide", "no_time"), ("TEMPLATES", "o_no_time")))
    E(Entry("review", _tpl("o_unsure"), "d_f_unsure", "review followup took", ("decide", "unsure"), ("TEMPLATES", "o_unsure")))
    # the owner's request (2026-11-27): a time question's answers said when asked, in Review mode (FOLLOWUP_ASKS)
    E(Entry("review", show(_take("FOLLOWUP_ASKS", "options", M.FOLLOWUP_ASKS["options"])), "d_f_options", "review followup took assist",
            ("session", "options"), ("FOLLOWUP_ASKS", "options")))
    E(Entry("review", "about two hours", "d_f_length", "review followup took", ("decide", "few_hours")))     # a length read (match.length_answer)
    # task stats 1t: a question about a tag (right, not right, and a kind of work named; `{kind}` is his first kind, `example_kind`)
    E(Entry("review", _tpl("o_right"), "d_f_tag_right", "review followup tag", ("decide", "right"), ("TEMPLATES", "o_right")))
    E(Entry("review", _tpl("o_not_right"), "d_f_tag_not_right", "review followup tag", ("decide", "not_right"), ("TEMPLATES", "o_not_right")))
    E(Entry("review", _tpl("kind_was"), "d_f_tag_kind", "review followup tag", ("decide", followups.KIND + tags.TASK_TYPES[0]["key"])))
    # 1t's fix pass: the kinds said when asked, in Review mode, as a time question's answers are (FOLLOWUP_ASKS)
    E(Entry("review", show(_take("FOLLOWUP_ASKS", "options", M.FOLLOWUP_ASKS["options"])), "d_f_tag_options", "review followup tag assist",
            ("session", "options"), ("FOLLOWUP_ASKS", "options")))
    moves = {"next": "d_next", "back": "d_back", "one_by_one": "d_one_by_one"}
    for key, ws in M.COMMANDS.items():
        if key in moves:
            st = "review group" if key == "one_by_one" else "review item"
            E(Entry("review", show(_take("COMMANDS", key, ws)), moves[key], st, ("move", key), ("COMMANDS", key)))
        elif f"d_{key}" in WORDS:
            E(Entry("review", show(_take("COMMANDS", key, ws)), f"d_{key}", "review item", (key, None), ("COMMANDS", key)))
    E(Entry("review", show(_take("CONTINUE", "", M.CONTINUE)), "d_continue", "review checkpoint", ("continue", None), ("CONTINUE", "")))
    E(Entry("review", "yes", "d_yes", "review question", ("yes", None), ("YES_PLAIN", "yes")))
    E(Entry("review", "no", "d_no", "review question", ("no", None), ("NO", "no")))
    # --- lists: the views (VIEW_ASKS) and the references to a list (REFERENCES)
    views = (("whats most important", "d_most_important"), ("what should i work on", "d_most_important"),
             ("whats overdue", "d_overdue_list"), ("anything overdue", "d_overdue_list"), ("top overdue", "d_overdue_pick"),
             ("whats pinned", "d_top"), ("who am i waiting on", "d_waiting"), ("whos waiting on me", "d_owed"),
             ("how many open tasks", "d_all_open"), ("whats due <window>", "d_due"), ("whats on <window>", "d_due"),
             ("whats planned", "d_planned_today"), ("whats planned <window>", "d_planned"),
             ("ive got <minutes>", "d_fits"), ("<project> tasks", "d_project_list"), ("for <project>", "d_project_pick"),
             ("go through the <project> ones", "d_project_list"))
    for pattern, d in views:
        if pattern not in M.VIEW_ASKS:
            continue
        view, _shape = M.VIEW_ASKS[pattern]
        slot = {"window": _SLOT["window_b"]} if pattern == "whats on <window>" else {"project": "{project}"}
        E(Entry("lists", _fill(pattern, **slot), d, "assist start", ("view", "view"), ("VIEW_ASKS", pattern)))
    # calendar edit and Talk (2026-11-28): a window said in the calendar's screen words (dates.SCREEN_DAY / SCREEN_SPAN, their
    # first word each), on rows listed above: one more entry each, the row's own pattern with the slot so filled, run in a state
    # that carries a screen (the words are fixed phrases only on a turn from the Calendar tab); "what's on this day" is the view
    # `day` (Task V2)
    for pattern, d, word in (("whats due <window>", "d_screen_day", dates.SCREEN_DAY[0]),
                             ("whats planned <window>", "d_screen_span", dates.SCREEN_SPAN[0]),
                             ("whats on <window>", "d_day", dates.SCREEN_DAY[0])):
        if pattern in M.VIEW_ASKS:
            E(Entry("lists", _fill(pattern, window=word), d, "calendar start", ("view", "view"), ("VIEW_ASKS", pattern)))
    refs = (("the <nth> one", "d_nth", "list heard"), ("number <num>", "d_nth", "list heard"), ("that one", "d_that", "focus heard"),
            ("which one was that", "d_which", "focus heard"), ("whats its number", "d_number", "focus heard"),
            ("whats next", "d_ref_next", "list heard"), ("and after that", "d_ref_next", "list heard"),
            ("the one before", "d_ref_before", "list heard"), ("more", "d_ref_more", "list heard"),
            ("read them again", "d_again", "list heard"), ("what about <window>", "d_what_about", "list heard"))
    for pattern, d, st in refs:
        if pattern in M.REFERENCES:
            slot = {"window": _SLOT["window_c"]}
            E(Entry("lists", _fill(pattern, **slot), d, st, ("ref", M.REFERENCES[pattern]), ("REFERENCES", pattern)))
    # --- stats (task stats 1v): the fixed questions (STATS_ASKS) and the follow-ups after an answer (STATS_FOLLOW), each
    # read from its table by key; a span's example is _SLOT's
    asks = (("how was my week", "d_st_week"), ("how was my month", "d_st_month"), ("how was <span>", "d_st_span"),
            ("how many did i finish", "d_st_finished"), ("what did i work on", "d_st_effort"),
            ("how is my follow through", "d_st_follow"), ("how did i do on deadlines <span>", "d_st_follow_span"))
    for pattern, d in asks:
        if pattern in M.STATS_ASKS:
            E(Entry("stats", _fill(pattern), d, "assist start", ("stats", M.STATS_ASKS[pattern][0]), ("STATS_ASKS", pattern)))
    follows = (("and <span>", "d_st_and"), ("compared with <span>", "d_st_compare"), ("split that by project", "d_st_split"))
    for pattern, d in follows:
        if pattern in M.STATS_FOLLOW:
            E(Entry("stats", _fill(pattern), d, "stats just said", ("stats", M.STATS_FOLLOW[pattern]), ("STATS_FOLLOW", pattern)))
    # --- stepping: "step through them", then the Walk rows (WALKS)
    for pattern in _keys_of(M.REFERENCES, "step")[:1]:
        E(Entry("stepping", show(pattern), "d_step", "list heard", ("ref", "step"), ("REFERENCES", pattern)))
    walk_does = {"next": "d_walk_next", "skip": "d_walk_skip", "keep": "d_walk_keep", "back": "d_walk_back", "keep going": "d_walk_continue"}
    for phrase, what in M.WALKS.items():
        E(Entry("stepping", show(phrase), walk_does.get(phrase, f"d_walk_{what}"), "stepping", ("walk", what), ("WALKS", phrase)))
    # --- changes on the focus (CHANGES), the compound ones on the list
    changes = (("mark it done", "d_c_done"), ("drop it", "d_c_drop"), ("keep it", "d_c_keep"), ("later <day>", "d_c_later"),
               ("move it to <day>", "d_c_move"), ("i meant <day>", "d_c_meant"), ("make it firm", "d_c_firm"),
               ("not firm", "d_c_not_firm"), ("pin it", "d_c_pin"), ("unpin it", "d_c_unpin"), ("remind me <remind>", "d_c_remind"),
               ("put it under <project>", "d_c_project"), ("note that <rest>", "d_c_note"), ("drop the <nth> one", "d_c_nth_drop"),
               ("pin the <nth> one", "d_c_nth_pin"), ("unpin the <nth> one", "d_c_nth_unpin"), ("keep the <nth> one", "d_c_nth_keep"),
               ("mark the <nth> one done", "d_c_nth_done"), ("plan it for <day>", "d_c_plan"), ("clear the plan", "d_c_clear_plan"),
               ("plan the <nth> one for <day>", "d_c_nth_plan"))
    for pattern, d in changes:
        if pattern in M.CHANGES:
            st = "list heard" if "<nth>" in pattern else "focus heard"
            E(Entry("changes", _fill(pattern, project="{project}"), d, st, ("change", M.CHANGES[pattern]), ("CHANGES", pattern)))
    if "plan it for <day>" in M.CHANGES:                    # the plan for the day selected on the calendar (2026-11-28)
        E(Entry("changes", _fill("plan it for <day>", day=dates.SCREEN_DAY[0]), "d_c_plan_screen", "calendar focus heard",
                ("change", M.CHANGES["plan it for <day>"]), ("CHANGES", "plan it for <day>")))
    # --- adding (CAPTURES: the lead from the table, the rest written here once)
    for lead in M.CAPTURES:
        rest = _CAPTURE_EXAMPLE.get(lead, _CAPTURE_DEFAULT)
        sep = " " if lead.endswith(" to") else ", "
        E(Entry("adding", show(lead) + sep + rest, "d_add_remind" if lead.startswith("remind") else "d_add", "assist start",
                ("capture", lead), ("CAPTURES", lead)))
    # --- cards (CARDS, FINDING_ROWS, "what's waiting")
    for phrase, what in M.CARDS.items():
        E(Entry("cards", show(phrase), f"d_{what}", "card just said", ("card", what), ("CARDS", phrase)))
    for target, d in (("asked", "d_finding_task"), ("focus", "d_finding_focus")):
        ks = _keys_of(M.FINDING_ROWS, target)
        if ks:
            E(Entry("cards", show(ks[0]), d, "finding said", ("card", "note"), ("FINDING_ROWS", ks[0])))
    E(Entry("cards", show(_take("SESSION_ASKS", "waiting", M.SESSION_ASKS["waiting"])), "d_waiting_cards", "assist start",
            ("session", "waiting"), ("SESSION_ASKS", "waiting")))
    # --- the hand-off's one fixed reply: "send it" never sends
    E(Entry("handoff", "send it", "d_send_tap", "assist start", ("reply", "send_tap")))
    # --- the session (SESSION_ASKS, MODE_ASKS), and answers to a question
    for key in ("staged", "undo", "apply", "repeat", "pause", "stop", "where", "help"):
        if key in M.SESSION_ASKS:
            d = f"d_{key}"
            E(Entry("session", show(_take("SESSION_ASKS", key, M.SESSION_ASKS[key])), d, "assist start", ("session", key),
                    ("SESSION_ASKS", key)))
    for key, ws in M.MODE_ASKS.items():
        E(Entry("session", show(_take("MODE_ASKS", key, ws)), f"d_{key}", "assist start", ("mode", key), ("MODE_ASKS", key)))
    E(Entry("session", "yes", "d_yes", "assist question", ("answer", "yes"), ("YES_PLAIN", "yes")))
    E(Entry("session", "no", "d_no", "assist question", ("answer", "no"), ("NO", "no")))
    firsts = [k for k, v in M.CHOICE_ANSWERS.items() if v == 1]
    others = [k for k, v in M.CHOICE_ANSWERS.items() if v == "other"]
    if firsts:
        E(Entry("session", show(_take("CHOICE_ANSWERS", "first", firsts)), "d_choice_first", "choice question", ("answer", "choice"),
                ("CHOICE_ANSWERS", "first")))
    if others:
        E(Entry("session", show(_take("CHOICE_ANSWERS", "other", others)), "d_choice_other", "choice question", ("answer", "other"),
                ("CHOICE_ANSWERS", "other")))
    return tuple(out)


ENTRIES: tuple[Entry, ...] = build_entries()

MODEL_ENTRIES: tuple[ModelEntry, ...] = (
    ModelEntry("ask", "move the dentist one to next Tuesday and pin it", "d_m_sentence", "sentences"),
    ModelEntry("ask", "what did her mail say about the deadline", "d_m_question", "sentences"),
    ModelEntry("ask", "I'll work on this one on Thursday", "d_m_plan", "sentences"),
    ModelEntry("ask", "move everything I planned for Friday to Saturday", "d_m_edit_many", "sentences"),
    ModelEntry("stats", "how did November compare with October", "m_st_compare", "sentences"),
    ModelEntry("stats", "which project slipped most", "m_st_slipped", "sentences"),
    ModelEntry("lookups", "look up when the conference registration closes", "d_m_web", "web"),
    ModelEntry("sources", "what did I work out in Claude about the simulator last week", "d_m_source", "source"),
    ModelEntry("handoff", "write a prompt for Claude Code to fix the export bug", "d_m_handoff", "handoff"),
    ModelEntry("handoff", "how did that go", "d_m_how", "handoff"),
)

# A table key or pattern deliberately not listed, as "<TABLE>:<key>", with why (a test holds every key listed or here).
NOT_LISTED: dict[str, str] = {
    "VIEW_ASKS:read me the top overdue item": "a longer way to say top overdue",
    "VIEW_ASKS:how many open tasks do i have": "a longer way to say how many open tasks",
    "VIEW_ASKS:whats on for <window>": "the same as what's on, with for",
    "VIEW_ASKS:whats planned for <window>": "the same as what's planned, with for",
    "VIEW_ASKS:due in <window>": "a shorter way to say what's due",
    "VIEW_ASKS:i have <minutes>": "the same as I've got",
    "REFERENCES:the <nth>": "the same as the second one, without one",
    "REFERENCES:tell me the <nth> one": "the same as the second one, with tell me",
    "REFERENCES:read me the <nth> one": "the same as the second one, with read me",
    "REFERENCES:tell me the <nth>": "the same as the second one, with tell me",
    "REFERENCES:read me the <nth>": "the same as the second one, with read me",
    "REFERENCES:the next one": "the same as what's next",
    "REFERENCES:go through them": "the same as step through them",
    "REFERENCES:lets step through them": "the same as step through them",
    "REFERENCES:lets go through them": "the same as step through them",
    "CHANGES:done": "the short form of mark it done",
    "CHANGES:pin that": "the same as pin it",
    "CHANGES:pin that to the top": "the same as pin it",
    "CHANGES:pin it to the top": "the same as pin it",
    "CHANGES:put that under <project>": "the same as put it under a project",
    "CHANGES:note <rest>": "the same as note that, without that",
    "CHANGES:drop the <nth>": "the same as drop the second one, without one",
    "CHANGES:pin the <nth>": "the same as pin the second one, without one",
    "CHANGES:unpin the <nth>": "the same as unpin the second one, without one",
    "CHANGES:keep the <nth>": "the same as keep the second one, without one",
    "CHANGES:mark the <nth> done": "the same as mark the second one done, without one",
    "CHANGES:plan that for <day>": "the same as plan it for a day",
    "CHANGES:plan the <nth> for <day>": "the same as plan the second one, without one",
    "CHANGES:clear its plan": "the same as clear the plan",
    "STATS_ASKS:how many did i finish <span>": "the same as how many did I finish, for a span",
    "STATS_ASKS:what did i work on <span>": "the same as what did I work on, for a span",
    "STATS_ASKS:hows my follow through": "the same as how is my follow through",
    "STATS_ASKS:how am i doing on deadlines": "the same as how is my follow through",
    "STATS_FOLLOW:what about <span>": "the same as and last month, with what about",
}


def _states(cfg: dict, today: date | None = None) -> dict:
    projects = S.projects_of(cfg)
    day = (today or definitions.today(cfg)).isoformat()
    screen = {"from": day, "to": day, "day": day}                              # a turn from the Calendar tab, its day selected
    heard = {"kind": "task", "open": True, "heard": True}
    lst = {"n": 3, "read": 3, "page_left": True, "view": "due", "takes_window": True}
    opts = lambda *ids: [{"id": i, "words": _tpl("o_card_dismiss" if i == "dismiss" else f"o_{i}")} for i in ids]
    rv = lambda st, options=None, question=None: S.MatchState(mode="review", assist_ok=False, question=question,
                                                             review={"state": st, "options": options}, focus=None, list=None,
                                                             stepping=False, card=None, projects=projects)
    base = S.MatchState(mode="assist", assist_ok=True, question=None, review=None, focus=None, list=None, stepping=False, card=None,
                        projects=projects)
    item = rv("item", opts("rec", "done", "keep", "later", "drop", "pin", "longterm"))
    facts = definitions.time_option_facts(cfg)                                  # a time follow-up's options carry their bounds
    took = [dict(o, **facts.get(o["id"], {})) for o in opts(*followups.ANSWERS["took"])]
    return {
        "review item": item,
        "review item assist": replace(item, assist_ok=True),                  # Review mode in a session that may leave it
        "review stats just said": replace(item, assist_ok=True, stats=True),  # the same, right after a stats answer
        "stats just said": replace(base, stats=True),
        "review card": rv("item", opts("create", "dismiss")),
        "review link": rv("item", opts("done", "keep", "later", "drop") + [{"id": f"{n}:1", "words": _tpl(f"o_{n}_1")} for n in
                                                                       ("link", "not_related", "step", "has_step", "waits", "frees", "same")]
                          + opts("pin", "longterm")),                    # a suggested link whose kind is not known (2026-11-29)
        "review group": rv("item", opts("keep_all", "drop")),
        "review followup took": rv("item", took),
        "review followup dropped": rv("item", opts(*followups.ANSWERS["dropped"])),
        "review followup took assist": replace(rv("item", took), assist_ok=True),
        "review followup tag": rv("item", opts("right", "not_right", "unsure") + _kind_options(cfg)),     # 1t: a question about a kind
        "review followup tag assist": replace(rv("item", opts("right", "not_right", "unsure") + _kind_options(cfg)), assist_ok=True),
        "review checkpoint": rv("checkpoint"),
        "review question": rv("item", opts("done", "keep", "later", "drop"), question="decide"),
        "assist start": base,
        "focus heard": replace(base, focus=heard),
        "calendar start": replace(base, screen=screen),                        # calendar edit and Talk: a turn carrying the screen
        "calendar focus heard": replace(base, focus=heard, screen=screen),
        "list heard": replace(base, focus=heard, list=lst),
        "stepping": replace(base, focus=heard, list=lst, stepping=True),
        "card just said": replace(base, card={"id": 1, "kind": "task", "heard": True}),
        "finding said": replace(base, focus=heard, finding={"id": 1, "just": True, "heard": True}),
        "assist question": replace(base, focus=heard, question="decide"),
        "choice question": replace(base, focus=heard, list=lst, question="choice"),
    }


def _kind_options(cfg: dict) -> list[dict]:
    """A tag question's kinds as `review_pass.options` names them (`named`), from the file's list of kinds of work."""
    return [{"id": followups.KIND + e.key, "words": e.name, "named": True} for e in tags.file_lists(cfg)["type"]]


def state_for(name: str, cfg: dict, today: date | None = None) -> S.MatchState:
    """The matcher state an entry is run in (`MatchState`: Review's options for a Review state). Built here and read only by
    the test that runs every entry through the real matcher."""
    return _states(cfg, today)[name]


def example_project(cfg: dict) -> str | None:
    """The configured project the examples name: the first whose own name the matcher reads back as it (`state.projects_of`)."""
    keys = S.projects_of(cfg)
    for name in C.project_names(cfg):
        if isinstance(name, str) and keys.get(M.project_key(name)) == name:
            return name
    return None


def example_kind(cfg: dict) -> str | None:
    """The kind of work the examples name: the first of the file's list of kinds, in lower case, as he would say it."""
    for e in tags.file_lists(cfg)["type"]:
        if M._clean(e.name.lower()):
            return e.name.lower()
    return None


def _off_fast(e: Entry, on: dict) -> str | None:
    if e.group == "review":
        return None if on.get("review_aloud") else WORDS["off_review_aloud"]
    if not on.get("assist"):
        return WORDS["off_assist"]
    if not on.get("review_aloud"):
        return WORDS["off_review_aloud"]
    if e.group == "handoff" and not on.get("handoff"):
        return WORDS["off_handoff"]
    return None


def _off_model(m: ModelEntry, on: dict) -> str | None:
    if not on.get("assist"):
        return WORDS["off_assist"]
    if not on.get("review_aloud"):
        return WORDS["off_review_aloud"]
    if not on.get("sentences"):
        return WORDS["off_sentences"]
    if m.needs == "web" and not on.get("web"):
        return WORDS["off_web"]
    if m.needs == "source" and not on.get("sources"):
        return WORDS["off_sources"]
    if m.needs == "handoff" and not on.get("handoff"):
        return WORDS["off_handoff"]
    return None


def _labels(xs) -> str:
    xs = [str(x) for x in xs]
    return xs[0] if len(xs) == 1 else ", ".join(xs[:-1]) + " and " + xs[-1]


def reference(cfg: dict, *, mode: str | None, on: dict) -> dict:
    """The guide: {mode, howto: [{title, steps}], groups: [{key, title, when, entries: [{say, does, via, off}]}], costs}.
    `on`: {review_aloud, listen, assist, sentences, web, sources: [labels], handoff}, read by the route from the effective
    config. The current mode's group comes first (review for a Review-mode session, lists for Assist mode), else GROUPS'
    order. An entry whose switch is off is listed with `off`, the sentence naming the switch and where it is."""
    on = dict(on or {})
    project = example_project(cfg)
    kind = example_kind(cfg)
    order = list(GROUPS)
    first = {"review": "review", "assist": "lists"}.get(mode)
    if first:
        order.remove(first)
        order.insert(0, first)
    groups = []
    for g in order:
        entries = []
        for e in ENTRIES:
            if e.group != g:
                continue
            if "{project}" in e.say:
                if project is None:
                    continue
                say = e.say.replace("{project}", project)
            elif "{kind}" in e.say:                                    # 1t: his first kind of work
                if kind is None:
                    continue
                say = e.say.replace("{kind}", kind)
            else:
                say = e.say
            entries.append({"say": say, "does": WORDS[e.does_key], "via": "fast", "off": _off_fast(e, on)})
        for m in MODEL_ENTRIES:
            if m.group == g:
                entries.append({"say": m.say, "does": WORDS[m.does_key], "via": "model", "off": _off_model(m, on)})
        if not entries:
            continue
        when = WORDS[f"w_{g}"]
        if g == "sources" and on.get("sources"):
            when = WORDS["w_sources_on"].format(labels=_labels(on["sources"]))
        groups.append({"key": g, "title": WORDS[f"t_{g}"], "when": when, "entries": entries})
    answer = [WORDS["h_answer_1"], WORDS["h_answer_2"], WORDS["h_answer_3"]]
    if not on.get("listen"):
        answer.append(WORDS["h_listen_off"])
    howto = [{"title": WORDS["h_start"], "steps": [WORDS["h_start_1"], WORDS["h_start_2"]]},
             {"title": WORDS["h_answer"], "steps": answer},
             {"title": WORDS["h_apply"], "steps": [WORDS["h_apply_1"], WORDS["h_apply_2"], WORDS["h_apply_3"]]}]
    return {"mode": mode, "howto": howto, "groups": groups, "costs": WORDS["costs"]}


SEND_REPLY = A.SAID["send_tap"]       # the one fixed reply the handoff group's "send it" gets (assist._later_ask)
