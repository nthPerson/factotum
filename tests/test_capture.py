"""The assistant, stage 3, Task 2: the capture reader (design §5.7, Planner's calls 12 and 19). `capture.parse` reads a trailing
day or time off what the owner said after an add lead and keeps the rest, as he said it, as the name; `capture.dictated` finds
his own run of words in the heard text that a model's words normalise to, so a name written into a task from the model path is
his text, never the model's string. Pure: no database, no clock of its own."""
from datetime import date, datetime

import pytest

from factotum.aloud import capture as K

D = date(2026, 11, 24)                                   # a Tuesday


def at(h, m=0, day=D):
    return datetime(day.year, day.month, day.day, h, m)


def P(said, lead="add a task to", now=None):
    return K.parse(said, lead=lead, today=D, now=now or at(8))


def test_trailing_days_and_times():
    c = P("call the dentist by Thursday.")
    assert (c.name, c.due, c.fire_at, c.day_said, c.time_said) == ("call the dentist", "2026-11-26", None, True, False)
    c = P("take the bins out at seven", lead="remind me to", now=at(8))
    assert (c.name, c.due, c.fire_at, c.day_said, c.time_said) == ("take the bins out", None, "2026-11-24T19:00", False, True)
    c = P("take the bins out at seven", lead="remind me to", now=at(20))
    assert (c.name, c.fire_at) == ("take the bins out", "2026-11-25T07:00")
    c = P("ring Sam tomorrow at nine")
    assert (c.name, c.due, c.fire_at, c.day_said, c.time_said) == ("ring Sam", "2026-11-25", "2026-11-25T09:00", True, True)
    c = P("pay rent on friday")
    assert (c.name, c.due) == ("pay rent", "2026-11-27")
    c = P("water the plants tomorrow")
    assert (c.name, c.due, c.fire_at) == ("water the plants", "2026-11-25", None)
    c = P("send the form at 7 pm")
    assert (c.name, c.fire_at) == ("send the form", "2026-11-24T19:00")
    c = P("send the form at 7 pm", now=at(20))
    assert c.fire_at == "2026-11-25T19:00"                                   # a time with no day is the next one ahead
    c = P("book the hall the day after tomorrow")
    assert (c.name, c.due) == ("book the hall", "2026-11-26")
    c = P("ring Sam tomorrow at three")
    assert c.fire_at == "2026-11-25T15:00"                                   # with a day said, the clock's own reading
    c = P("meet Jo at the cafe")
    assert (c.name, c.due, c.fire_at, c.time_said) == ("meet Jo at the cafe", None, None, False)
    c = P("call Sam yesterday")
    assert (c.name, c.due, c.day_said) == ("call Sam yesterday", None, False)                # a past day is never a due: it stays in the name
    c = P("pay rent on 2026-11-20")                                                          # a day resolve_spoken reads, before today
    assert (c.name, c.due, c.day_said) == ("pay rent on 2026-11-20", None, False)
    assert P("pay rent on 2026-11-24").due == "2026-11-24"                                   # today is not past
    c = P("remind Sam", lead="remind me to")
    assert (c.name, c.fire_at, c.time_said) == ("remind Sam", None, False)


def test_the_rest_is_his_as_said():
    c = P("under the grant: draft the budget table.")
    assert c.name == "under the grant: draft the budget table" and c.due is None and c.fire_at is None
    assert P("  Call  the DENTIST ,  ").name == "Call  the DENTIST"


def test_an_empty_or_long_name_is_a_problem():
    assert P("tomorrow") == "empty"
    assert P("by friday at nine") == "empty"
    assert P("") == "empty" and P(" .,") == "empty"
    assert P("x" * 201) == "long"
    assert isinstance(P("x" * 200), K.Capture)
    with pytest.raises(ValueError):
        K.parse("call Sam", lead="please do", today=D, now=at(8))


def test_dictated_returns_his_own_run():
    assert K.dictated("call the dentist", "Could you add Call the Dentist please") == "Call the Dentist"
    assert K.dictated("Call the Dentist", "add a task to call the dentist, please") == "call the dentist"
    assert K.dictated("call the plumber", "Could you add Call the Dentist please") is None       # a word not heard
    assert K.dictated("the dentist call", "Could you add Call the Dentist please") is None       # out of order
    assert K.dictated("call the dentist", "call the old dentist") is None                       # across a gap
    assert K.dictated("", "call the dentist") is None and K.dictated("call", "") is None and K.dictated("call", None) is None
    assert K.dictated("thank you", "thank you") is None                                       # nothing left of his words
    assert K.dictated("ring Sam", "ok so ring Sam tomorrow") == "ring Sam"
    assert K.dictated("draft the budget table", "under the grant: draft the budget table.") == "draft the budget table"


def test_negated_before_each_negation_word_right_before_the_run():
    for neg in ("don't", "dont", "Don’t", "DON'T", "not", "Never", "no", "cannot", "can't", "won’t", "shouldn't", "mustn't"):
        assert K.negated_before("pay the invoice", f"{neg} pay the invoice") is True, neg
        assert K.negated_before("pay the invoice", f"please, {neg}, pay the invoice.") is True, neg
    assert K.negated_before("pay the invoice", "do not pay the invoice") is True
    assert K.negated_before("Pay The Invoice", "Do Not pay the invoice") is True


def test_negated_before_his_own_run_or_no_negation_right_before():
    assert K.negated_before("pay the invoice", "pay the invoice") is False
    assert K.negated_before("pay the invoice", "pay the invoice, don't wait") is False
    assert K.negated_before("don't pay the invoice", "don't pay the invoice") is False
    assert K.negated_before("do not pay the invoice", "do not pay the invoice") is False
    assert K.negated_before("pay the invoice", "don't forget to pay the invoice") is False
    assert K.negated_before("pay the invoice", "not today, pay the invoice") is False
    assert K.negated_before("pay the invoice", "never mind that") is False
    assert K.negated_before("", "don't pay") is False and K.negated_before("pay", None) is False
    assert K.negated_before("pay", "nothing to pay") is False


def test_fields_of():
    c = P("ring Sam tomorrow at nine")
    f, rem = K.fields_of(c, project="Personal")
    assert f == {"name": "ring Sam", "due": "2026-11-25", "project": "Personal"} and rem == [{"fire_at": "2026-11-25T09:00"}]
    f, rem = K.fields_of(P("water the plants"))
    assert f == {"name": "water the plants"} and rem == []
