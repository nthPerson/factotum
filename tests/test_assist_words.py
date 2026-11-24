"""The assistant, stage 2A, Task 7: the words Assist mode says. Every fixed sentence of `aloud.assist` (SAID, EXAMPLES, the
ladder's "You can say …") passes the forbidden-words check and comes back unchanged from `review_mcp.speakable`; and four
of stage 0's view-word faults are fixed, in the view words only (carried item 17): a name holding a comma, a colon in a
name, a dash between two times, a count of a hundred or more. Review's card (`spoken.entry`, `short`, `flat`,
`count_words`) says what it said."""
from datetime import date

from factotum import review_mcp, spoken
from factotum.aloud import assist as A

D = date(2026, 11, 19)
SAMPLE = dict(a="Lab one", b="Lab two", nth="second", name="Send the lab report", examples="what's overdue, or help",
              line="Send the lab report, due Friday.", what="due Friday, November twentieth", q="Mark it done",
              staged="One decision staged: one kept.", N="Two", day="Friday, November twentieth", when="Friday at nine",
              project="GEOG 582")


def row(i, name, **kw):
    return {"id": i, "name": name, "status": "open", "due": None, "hard": 0, **kw}


def res(view, ids, *, total=None):
    keys = [f"t:{i}" for i in ids]
    return {"view": view, "params": {}, "said": {}, "today": D.isoformat(), "tray_rev": 1, "keys": keys,
            "parts": [{"part": "main", "keys": keys}], "reasons": {}, "left_out": {},
            "total": len(keys) if total is None else total, "cut": 0, "next_size": None}


def test_assist_words_pass_the_forbidden_words_check_and_speakable():
    texts = []
    for k, v in A.SAID.items():
        x = v.format(**SAMPLE)
        assert review_mcp.speakable(x) == x, k
        texts.append(x)
    for state, exs in A.EXAMPLES.items():
        x = A.can_say(state)
        assert review_mcp.speakable(x) == x, state
        texts += [x, *exs]
    for x in texts:
        assert not spoken.FORBIDDEN.search(x), x
        assert not any(c.isdigit() for c in x.replace("582", "")), x          # no number but the sample project's own


def test_design_sentences_are_word_for_word():
    """Design §5.9's session sentences, as the design writes them."""
    assert A.SAID["which_one"] == "Which one, {a} or {b}?"
    assert A.SAID["left_as_is"] == "Left as it is."
    assert A.SAID["send_tap"] == "Sending needs a tap on the screen."
    assert A.SAID["closed_since"] == "The {nth} one, {name}, was closed since."
    assert A.SAID["merged_into"] == "The {nth} one was merged into {name}."


def test_the_view_words_faults_of_stage_0_are_fixed():
    # a name that holds a comma: the names joined by full stops
    rows = {1: row(1, "Plan Q4, v2"), 2: row(2, "Review, draft"), 3: row(3, "Call Sam")}
    said = spoken.view_words(res("top", [1, 2, 3]), rows, D, {})["say"]
    assert said == "Three on your Top list. Plan Q4, v2. Review, draft. And Call Sam."
    plain = {1: row(1, "Plan Q4"), 2: row(2, "Review draft"), 3: row(3, "Call Sam")}
    assert spoken.view_words(res("top", [1, 2, 3]), plain, D, {})["say"] == "Three on your Top list. Plan Q4, Review draft, and Call Sam."
    # a colon that is not a time's is a comma; a time's stays
    rows = {1: row(1, "Review:2 drafts"), 2: row(2, "Call at 10:30")}
    said = spoken.view_words(res("top", [1, 2]), rows, D, {})["say"]
    assert "Review, 2 drafts" in said and "10:30" in said
    # a spaced dash between two times is "to"; between other things a comma
    rows = {1: row(1, "Book 10:30 - 11:30 room")}
    assert spoken.view_words(res("top", [1]), rows, D, {})["say"] == "One on your Top list. Book 10:30 to 11:30 room."
    assert spoken._pauses("Call 9am–11am") == "Call 9am to 11am" and spoken._pauses("Score 3 - 2") == "Score 3, 2"
    # a count in words at any size
    rows = {i: row(i, f"Item {spoken.count_words(i)}") for i in range(1, 4)}
    assert spoken.view_words(res("top", [1, 2, 3], total=1002), rows, D, {})["say"].endswith("And nine hundred ninety-nine more.")
    assert spoken.view_words(res("top", [1, 2, 3], total=1002), rows, D, {})["say"].startswith("One thousand two on your Top list.")
    assert spoken.view_count(105) == "one hundred five" and spoken.view_count(2300) == "two thousand three hundred"


def test_reviews_card_says_what_it_said():
    """The four fixes are the view words' alone: Review's numbers, names and cleaning are as they were."""
    assert spoken.count_words(999) == "999" and spoken.count_words(49) == "forty-nine"
    assert spoken.short("Book 10:30 - 11:30 room") == "Book 10:30 - 11:30 room"
    assert spoken.short("Review:2 drafts") == "Review:2 drafts"


def test_a_numbers_comma_is_not_a_names_comma():
    rows = {1: row(1, "Pay $1,250 by 5pm"), 2: row(2, "Call Sam"), 3: row(3, "Book it")}
    assert spoken.view_words(res("top", [1, 2, 3]), rows, D, {})["say"] == "Three on your Top list. Pay $1,250 by 5pm, Call Sam, and Book it."
    rows = {1: row(1, "Pay $1,250, then file"), 2: row(2, "Call Sam")}
    assert spoken.view_words(res("top", [1, 2]), rows, D, {})["say"] == "Two on your Top list. Pay $1,250, then file. And Call Sam."


def test_later_stage_sentences_are_one_per_thing():
    """Design §5.9: "cannot do: one per thing": sending (stepping through a list acts since stage 3, Task 3, and adding a
    task, what's waiting and the cards since Task 4: their sentences say how, one per thing)."""
    said = [A.SAID[k] for k in ("no_card", "nothing_waiting", "add_empty", "send_tap", "not_stepping", "no_list_step")]
    assert len(set(said)) == 6 and A.SAID["send_tap"] == "Sending needs a tap on the screen."
    assert not {"cannot_add", "cannot_waiting", "cannot_card"} & set(A.SAID)
