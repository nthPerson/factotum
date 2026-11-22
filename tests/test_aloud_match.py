"""The matcher for Review aloud's listening (pure): whole utterances only, fixed words only."""
import time
from datetime import date, datetime

import pytest

from factotum import spoken
from factotum.aloud import match as M

TODAY = date(2026, 11, 18)
NOW = datetime(2026, 11, 18, 10, 0)




def task_opts():
    return [{"id": "done", "words": "done"}, {"id": "keep", "words": "keep"}, {"id": "later", "words": "later, with a day"},
            {"id": "drop", "words": "drop"}, {"id": "pin", "words": "pin it to Top"},
            {"id": "longterm", "words": "long-term"}]


def m(text, options=None, state="item", question=False):
    return M.match(text, options=options, state=state, question=question, today=TODAY, now=NOW)


@pytest.mark.parametrize("text,want", [("Keep.", "keep"), ("Um, keep it, please.", "keep it"), ("It's done!", "its done"),
                                       ("Later, Friday.", "later friday"), ("Thank you.", ""), ("you", ""),
                                       ("Link the 2nd.", "link the second"), ("okay", "okay"), ("please do", "please do"),
                                       ("Okay, so keep it", "keep it"), ("Long-term.", "long term"),
                                       ("long\u2014term", "long term"), ("well done", "well done")])
def test_normalise(text, want):
    assert M.normalise(text) == want


def test_task_options():
    o = task_opts()
    assert (m("Done.", o).kind, m("Done.", o).option) == ("decide", "done")
    assert m("keep it", o).option == "keep"
    assert m("Drop this one", o).option == "drop"
    r = m("later friday", o)
    assert (r.kind, r.option, r.day) == ("decide", "later", "friday")
    assert m("later", o).day is None
    r = m("pin it to top", o)
    assert (r.kind, r.option, r.on) == ("beside", "pin", True)
    assert m("take it off top", [{"id": "pin", "words": "take it off Top"}]).on is False
    r = m("remind me tomorrow at 9", o)
    assert (r.kind, r.at) == ("remind", "2026-11-19T09:00")
    assert m("remind me at half past four", o).at == "2026-11-18T16:30"
    assert m("remind me friday", o).kind == "remind_unclear"
    assert m("remind me at 9", o).kind == "remind_unclear"
    assert m("remind me", o).kind == "remind_unclear"


@pytest.mark.parametrize("text", ["keep it but remind me friday", "done with the slides for Sahar",
                                  "I think we should keep it", "drop the other one"])
def test_whole_utterances_only(text):
    assert m(text, task_opts()) is None


def test_commands():
    rows = {"stop": ["stop", "that's all", "end review"], "pause": ["hold on"], "repeat": ["say that again", "pardon"],
            "more": ["tell me more", "why"], "undo": ["scratch that"], "apply": ["apply everything"],
            "status": ["how many are left"]}
    for kind, ws in rows.items():
        for w in ws:
            assert m(w).kind == kind, w
    assert (m("skip it").kind, m("skip it").move) == ("move", "next")
    assert m("go back").move == "back"
    assert m("one by one", [{"id": "keep_all", "words": "keep them all"}]).move == "one_by_one"
    assert m("one by one", task_opts()) is None
    assert m("keep going", task_opts()) is None
    assert m("keep going", None, state="checkpoint").kind == "continue"
    assert m("yes", None, state="checkpoint").kind == "continue"
    assert m("no", None, state="checkpoint").kind == "stop"
    assert m("keep it", task_opts(), state="checkpoint") is None


def test_yes_and_no():
    rec = task_opts() + [{"id": "rec", "words": "yes"}]
    assert m("Yeah.", None, question=True).kind == "yes"
    assert m("no thanks", None, question=True).kind == "no"
    r = m("keep", rec, question=True)
    assert (r.kind, r.option) == ("decide", "keep")
    assert m("okay", None, question=True).kind == "yes"
    r = m("yes", rec)
    assert (r.kind, r.option) == ("decide", "rec")
    assert m("yes", task_opts()).kind == "yes"
    assert m("no", task_opts()).kind == "no"
    assert m("yeah", rec).option == "rec"
    for w in ("okay", "sure", "right", "correct", "that's right"):
        assert m(w, rec) is None, w
    assert "okay" in M.SOFT and "yeah" not in M.SOFT


def test_ordinals_come_from_the_templates():
    o = [{"id": "link:14", "words": "link the second"}, {"id": "not_related:14", "words": "the second is not related"}]
    assert m("link the second", o).option == "link:14"
    assert m("the second is not related", o).option == "not_related:14"
    assert m("the second", o) is None
    assert m("link the 2nd", o).option == "link:14"


def test_a_strangers_words_are_never_a_command():
    assert m("pay mallory now", [{"id": "accept:9", "words": "pay mallory now"}]) is None
    card = [{"id": "create", "words": "create it"}, {"id": "dismiss", "words": "dismiss it"}]
    assert m("done", card) is None
    assert m("create it", card).option == "create"
    assert m("dismiss", card).option == "dismiss"
    # two options with the same words are ambiguous
    assert m("keep", [{"id": "keep", "words": "keep"}, {"id": "keep_all", "words": "keep them all"}]) is None


def test_undecide_is_undo():
    assert m("take it back", [{"id": "undecide", "words": "take it back"}]).kind == "undo"


@pytest.mark.parametrize("text,want", [("9", (9, 0)), ("3 pm", (15, 0)), ("nine thirty", (9, 30)), ("quarter to 5", (16, 45)),
                                       ("noon", (12, 0)), ("half nine", None), ("9:15 in the evening", (21, 15)),
                                       ("12 am", (0, 0)), ("four", (16, 0)), ("seven", (7, 0)), ("banana", None),
                                       ("9 30", (9, 30))])
def test_clock(text, want):
    assert M.clock(text) == want


def test_long_input_is_cut_and_fast():
    t = time.time()
    assert m("a " * 2500, task_opts()) is None
    assert m("remind me " + "x" * 5000, task_opts()) is None
    assert m("later " + "y " * 2500, task_opts()) is None
    assert time.time() - t < 0.5
    assert len(M.normalise("a" * 5000)) <= 300


@pytest.mark.parametrize("text,day", [("later friday", "friday"), ("snooze it", None), ("later", None),
                                      ("put it off until friday", "friday"), ("put it off till friday", "friday"),
                                      ("not now until next week", "next week"), ("snooze friday", "friday"),
                                      ("later with a day", None)])
def test_later_days(text, day):
    r = m(text, task_opts())
    assert (r.kind, r.option, r.day) == ("decide", "later", day)


def test_later_with_a_sentence_is_not_a_later():
    assert m("later i think we should drop it", task_opts()) is None
    assert m("not now until i hear back", task_opts()) is None


PIN_ON = {"id": "pin", "words": "pin it to Top"}
PIN_OFF = {"id": "pin", "words": "take it off Top"}
LT_ON = {"id": "longterm", "words": "long-term"}
LT_OFF = {"id": "longterm", "words": "not long-term"}


@pytest.mark.parametrize("offer,text,want", [(PIN_ON, "pin it", True), (PIN_ON, "pin it to top", True),
                                             (PIN_ON, "unpin it", None), (PIN_ON, "take it off top", None),
                                             (PIN_OFF, "pin it", None), (PIN_OFF, "take it off top", False),
                                             (PIN_OFF, "unpin", False), (PIN_OFF, "pin to top", None)])
def test_pin_direction_is_what_was_said(offer, text, want):
    r = m(text, [offer])
    if want is None:
        assert r is None
    else:
        assert (r.kind, r.option, r.on) == ("beside", "pin", want)


@pytest.mark.parametrize("offer,text,want", [(LT_ON, "Long-term.", True), (LT_ON, "long term", True),
                                             (LT_ON, "make it long term", True), (LT_ON, "not long-term", None),
                                             (LT_OFF, "not long-term", False), (LT_OFF, "long term", None)])
def test_longterm_direction(offer, text, want):
    r = m(text, [offer])
    if want is None:
        assert r is None
    else:
        assert (r.kind, r.option, r.on) == ("beside", "longterm", want)


def test_well_is_not_a_filler():
    assert m("well done", task_opts()) is None
    assert m("Um, keep it, please.", task_opts()).option == "keep"


MORE_SAID = ["what else can you tell me", "what else can you tell me about it", "what else can you tell me about this",
             "what else can you tell me about this one", "what else can you tell me about this task", "tell me more about it",
             "tell me more about this", "tell me more about this task", "what else do you know", "what else do you know about it",
             "what else do you know about this task", "what else do you know about this", "tell me more about this one"]
REPEAT_SAID = ["what was the question", "repeat the question", "say it again", "what was the question again"]


def test_more_and_repeat_phrasings():
    for w in MORE_SAID:
        assert m(w, task_opts()).kind == "more", w
    for w in REPEAT_SAID:
        assert m(w, task_opts()).kind == "repeat", w
    assert m("What else can you tell me about it?", task_opts()).kind == "more"
    assert m("Um, say it again, please.", task_opts()).kind == "repeat"
    for s in ("what else can you tell me about the budget meeting", "tell me more about the budget", "say it again to sahar",
              "what was the question about the venue", "what else do you know about mallory", "can you tell me more about it later"):
        assert m(s, task_opts()) is None, s


def test_leave_them_at_the_end():
    for st in ("end", "empty"):
        for w in ("leave them", "Leave it.", "not now", "leave them for the screen", "no", "nope", "never mind"):
            assert m(w, None, state=st).kind == "stop", (st, w)
        assert m("leave them", None, state=st, question=True).kind == "no"          # a question asked: it is its no
    assert m("leave them", task_opts()) is None                                    # on an item: nothing
    assert m("no", task_opts()).kind == "no"
    assert m("not now", task_opts()).option == "later"
    assert m("leave them", None, state="checkpoint") is None


def test_a_plain_yes_at_the_end_is_apply():
    """Ruling 10: the ending says "Say apply to apply them, or stop to leave them for the screen."; a plain yes there is
    apply (which reads back and asks its own question), a soft word is not."""
    for st in ("end", "empty"):
        for w in ("yes", "Yeah.", "do it", "go ahead"):
            assert m(w, None, state=st).kind == "apply", (st, w)
        assert m("yes", None, state=st, question=True).kind == "yes"
        assert m("okay", None, state=st) is None
    assert m("yes", task_opts()).kind == "yes"


@pytest.mark.parametrize("text", ["Mm-hmm.", "mm hmm", "Uh huh.", "you know", "I see.", "Thank you so much.", "thank you very much",
                                  "Thanks for watching!", "Okay then.", "All right.", "alright"])
def test_backchannel(text):
    assert M.backchannel(text) is True
    assert m(text, task_opts()) is None


@pytest.mark.parametrize("text", ["I see the problem", "all right let us drop it", "you know what keep it", "see", "thank you"])
def test_backchannel_is_whole_utterances_only(text):
    assert M.backchannel(text) is False


def test_the_new_phrases_are_their_own():
    """Each phrase added for stage 4 is a command of one kind only, never an option's words, a yes, a no or a synonym."""
    others = set(M.TEMPLATE_WORDS) | M.YES | M.NO | M.NO_ASKED | M.CONTINUE
    for ws in M.SYNONYMS.values():
        others |= ws
    for d in M.PHRASES.values():
        for ws in d.values():
            others |= ws
    for w in MORE_SAID + REPEAT_SAID + sorted(M.BACKCHANNEL):
        assert w not in others, w
    for w in M.BACKCHANNEL:
        assert not any(w in ws for ws in M.COMMANDS.values()), w
    for w in MORE_SAID + REPEAT_SAID:
        assert [k for k, ws in M.COMMANDS.items() if w in ws] in (["more"], ["repeat"]), w


def test_every_template_and_synonym_matches_itself():
    for kind, ws in M.COMMANDS.items():
        for w in ws:
            assert M.normalise(w) == w, (kind, w)
    for w in M.TEMPLATE_WORDS:
        assert M.normalise(w) == w or M.normalise(w) == "", w
    for i, ws in M.SYNONYMS.items():
        for w in ws:
            assert M.normalise(w) == w, (i, w)
    for i, d in M.PHRASES.items():
        for ws in d.values():
            for w in ws:
                assert M.normalise(w) == w, (i, w)


@pytest.mark.parametrize("text", ["Thanks, that's all", "ok that's all", "thank you that's it", "that's all", "that's it", "I'm done",
                                  "we're done", "Okay, that's all.", "Alright, that's it.", "All right, that's everything"])
def test_thats_all_stops_with_a_courtesy_word_in_front(text):
    """B1: "that's all" and its courtesy forms are the matcher's stop; no Claude turn."""
    assert m(text, task_opts()).kind == "stop"
    assert m(text, task_opts(), question=True).kind == "stop"


@pytest.mark.parametrize("text", ["ok keep it", "thanks done", "okay drop it", "thank you later friday"])
def test_a_courtesy_word_is_never_taken_off_before_an_option(text):
    assert m(text, task_opts()) is None


# --- the ear's one extra word before a short answer (stage 5, task 5b) --------------------------------------------

def _loose(text, **kw):
    r = m(text, task_opts(), **kw)
    return r


@pytest.mark.parametrize("text,kind,what", [("and keep", "decide", "keep"), ("is stop", "stop", None),
                                            ("and apply", "apply", None), ("the drop", "decide", "drop"),
                                            ("and keeper", "decide", "keep"), ("a done", "decide", "done")])
def test_one_ear_word_before_a_whole_answer_is_loose(text, kind, what):
    r = _loose(text)
    assert r is not None and r.loose is True and r.kind == kind and (what is None or r.option == what)
    assert r.words == text.split(" ", 1)[1]                      # what the owner is asked about: the rest


def test_keeper_is_keep_and_not_loose():
    r = _loose("keeper")
    assert (r.kind, r.option, r.loose) == ("decide", "keep", False)


@pytest.mark.parametrize("question", [False, True])
@pytest.mark.parametrize("text", ["and yes", "so ok", "and yeah", "the yes", "and no", "is no", "and ok", "and okay", "and sure",
                                  "and leave it", "and do it", "and yes please"])
def test_a_yes_or_a_no_is_never_loose(text, question):
    r = _loose(text, question=question)
    assert r is None or (r.kind in ("yes", "no") and r.loose is False and r.words == M.normalise(text))


@pytest.mark.parametrize("text", ["and later friday", "the friday", "and and keep", "keep and", "and", "and what about the budget",
                                  "and remind me tomorrow at 9", "and remind me", "and 9", "and tomorrow", "and later tomorrow",
                                  "is yes", "the yes please", "and unknown"])
def test_nothing_else_is_loose(text):
    r = _loose(text)
    assert r is None


def test_a_loose_match_needs_the_item_to_offer_it():
    assert _loose("and keep") is not None
    assert m("and keep", [{"id": "done", "words": "done"}]) is None
    assert m("and keeper", [{"id": "done", "words": "done"}]) is None


def test_the_end_and_the_checkpoint_never_take_a_loose_yes_or_no():
    for state in ("end", "empty"):
        for text in ("and yes", "and no", "and not now", "and leave it"):
            r = m(text, [], state=state)
            assert r is None
        assert m("and apply", [], state=state).loose is True
        assert m("is stop", [], state=state).loose is True
    for text in ("and yes", "and ok", "and no"):
        r = m(text, [], state="checkpoint")
        assert r is None
    r = m("and continue", [], state="checkpoint")
    assert r.kind == "continue" and r.loose is True


def test_a_suggested_answer_is_never_loose():
    o = task_opts() + [{"id": "rec", "words": "keep"}]
    for text in ("and yes", "and do it", "and go ahead"):
        r = m(text, o)
        assert r is None


def test_loose_commands():
    for text, kind in (("and next", "move"), ("the repeat", "repeat"), ("and undo", "undo"), ("is pause", "pause")):
        r = m(text, task_opts())
        assert r is not None and r.loose and r.kind == kind


def test_only_one_word_is_taken_off():
    assert _loose("and the keep") is None
    assert _loose("and so keep") is None


def test_every_existing_row_still_matches_as_before():
    for text in ("Done.", "keep it", "Drop this one", "later friday", "pin it to top", "remind me tomorrow at 9", "its done",
                 "next", "stop", "apply", "undo", "yes", "no", "what else can you tell me"):
        r = m(text, task_opts())
        assert r is not None and r.loose is False, text
    assert m("keep going", task_opts()) is None                  # "keep going" is the checkpoint's word only


def test_a_bare_later_is_loose_outside_a_question_and_a_no_inside_one_is_refused():
    r = m("and not now", task_opts())
    assert (r.kind, r.option, r.day, r.loose) == ("decide", "later", None, True)    # an option of the item that closes nothing
    r = m("and not now", task_opts(), question=True)
    assert r is None                                                                  # inside a question "not now" is a no: refused


# --- fix pass (S7): the filler-plus-lead double strip, the stop phrases, nothing loose yields an answer -------------

@pytest.mark.parametrize("question", [False, True])
@pytest.mark.parametrize("text,option", [("oh and keep", "keep"), ("uh and keep", "keep"), ("Um, and drop.", "drop"),
                                         ("uh and done", "done"), ("oh the keep", "keep")])
def test_a_filler_then_an_ear_word_is_two_words_off_and_loose(text, option, question):
    """The filler goes in `normalise`, the ear's word in `match`'s loose step: two words off in all, and `loose` says so (a
    close said so is asked first by voice: tests/test_aloud_turns.py)."""
    r = m(text, task_opts(), question=question)
    assert (r.kind, r.option, r.loose) == ("decide", option, True) and len(r.words.split()) == len(M.normalise(text).split()) - 1
    assert m("uh and the keep", task_opts(), question=question) is None             # never three


@pytest.mark.parametrize("question", [False, True])
@pytest.mark.parametrize("state", ["item", "checkpoint", "end", "empty", "none"])
@pytest.mark.parametrize("text", ["stop it", "Stop it.", "lets stop", "let's stop", "Let’s stop.", "um, let's stop", "stop it please"])
def test_stop_it_and_lets_stop_are_stop(text, state, question):
    r = m(text, task_opts() if state == "item" else [], state=state, question=question)
    assert (r.kind, r.loose) == ("stop", False)
    assert M.normalise("let's stop") == "lets stop" and "lets stop" in M.COMMANDS["stop"] and "stop it" in M.COMMANDS["stop"]


@pytest.mark.parametrize("question", [False, True])
@pytest.mark.parametrize("text", ["and stop it", "and lets stop", "is let's stop", "the stop it"])
def test_a_loose_stop_phrase_is_only_ever_stop(text, question):
    r = m(text, task_opts(), question=question)
    assert (r.kind, r.loose) == ("stop", True)


LOOSE_PROBES = ["and yes", "and no", "so yes", "the yeah", "a no", "is ok", "and okay", "and sure", "and right", "and leave it",
                "and leave them", "and not now", "and do it", "and go ahead", "and yes please", "and please do", "and friday",
                "and tomorrow", "the 5th", "and next tuesday", "and later friday", "and later tomorrow", "and remind me tomorrow at 9",
                "and 9", "and 9 am", "and apply", "is apply them", "and stop it", "and lets stop", "oh and keep", "uh and done",
                "and continue", "and keep going", "and keep all", "and create it", "and dismiss", "the pin it", "and long term",
                "and next", "and undo", "and repeat", "and more", "and pause"]


@pytest.mark.parametrize("question", [False, True])
@pytest.mark.parametrize("state", ["item", "checkpoint", "end", "empty"])
def test_no_loose_or_new_phrase_is_a_yes_a_no_a_day_the_suggested_answer_or_an_apply_it_was_not(state, question):
    """Safe by construction: whatever a loose step or a new stop phrase yields, it is never a yes, a no, a day (a Later with
    one, a reminder, a time) or the suggested answer; and an apply only when the words after the ear's word ARE apply's own."""
    opts = task_opts() + [{"id": "rec", "words": "keep"}, {"id": "keep_all", "words": "keep all"}, {"id": "create", "words": "create"},
                          {"id": "dismiss", "words": "dismiss"}]
    for text in LOOSE_PROBES + ["stop it", "lets stop", "let's stop"]:
        r = m(text, opts if state == "item" else [], state=state, question=question)
        if r is None or not (r.loose or text in ("stop it", "lets stop", "let's stop")):
            continue
        assert r.kind not in ("yes", "no", "remind", "remind_unclear"), (text, r)
        assert r.day is None and r.at is None and r.option != "rec", (text, r)
        if r.kind == "apply":
            assert r.words in M.COMMANDS["apply"], (text, r)
        if text in ("stop it", "lets stop", "let's stop"):
            assert r.kind == "stop", (text, r)
