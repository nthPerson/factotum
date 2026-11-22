"""The owner's field checklist page (`factotum/web/aloud-field.html`): static, no script, the tuning keys spelt as the code spells them."""
import html
import re
from pathlib import Path

from fastapi.testclient import TestClient

from factotum.aloud import tune
from factotum.api import create_app

PAGE = Path(__file__).resolve().parent.parent / "factotum" / "web" / "aloud-field.html"
SETUP = Path(__file__).resolve().parent.parent / "docs" / "SETUP.md"
TEXT = PAGE.read_text(encoding="utf-8")


def test_no_script_and_a_page_of_its_own():
    assert TEXT.lstrip().lower().startswith("<!doctype html>")
    assert 'name="viewport"' in TEXT
    assert "<script" not in TEXT.lower()
    assert "javascript:" not in TEXT.lower() and " onclick" not in TEXT.lower()


def test_the_words_a_user_reads_do_not_include_the_forbidden_two():
    low = TEXT.lower()
    assert "blocked" not in low and "dependency" not in low


def _setup_checklist():
    """SETUP §23 "On the phone", from "**The checklist.**" to the end of the section."""
    block = SETUP.read_text(encoding="utf-8").split("### On the phone", 1)[1]
    block = block.split("\n## ", 1)[0]
    return block[block.index("**The checklist.**"):]


def test_every_tuning_key_it_names_is_one_tune_spells():
    keys = set(tune.SERVER) | set(tune.PAGE)
    tuning = ("_ms", "_logprob", "_words", "_threshold")
    for where, named in (("page", {c for c in re.findall(r"<code>([a-z_]+)</code>", TEXT) if c.endswith(tuning)}),
                         ("SETUP", {c for c in re.findall(r"`([a-z_]+)`", _setup_checklist()) if c.endswith(tuning)})):
        assert named, where + " names tuning keys"
        assert named <= keys, (where, named - keys)
        for needed in ("min_speech_ms", "short_end_ms", "redemption_ms", "echo_tail_ms", "echo_guard_ms", "low_logprob", "min_words"):
            assert needed in named, (where, needed)


def test_the_items_are_the_same_and_in_the_same_order_as_setup():
    order = ["1", "2", "3", "4", "5", "6", "7", "8", "8b", "9", "10", "10b", "11", "11b", "12", "13", "14"]
    assert re.findall(r'<section id="i(\w+)">', TEXT) == order
    setup = SETUP.read_text(encoding="utf-8")
    block = setup.split("### On the phone", 1)[1]
    assert re.findall(r"^\*\*(\d+b?)\. ", block, re.M) == order
    low = block.lower()
    assert "blocked" not in low and "dependency" not in low


def _flat(text):
    """One copy's words as plain text: code as `code`, tags gone, entities read, spaces collapsed."""
    text = re.sub(r"<code>(.*?)</code>", r"`\1`", text)
    text = html.unescape(re.sub(r"<[^>]+>", "", text))
    return re.sub(r"\s+", " ", text).strip()


def _page_items():
    out = {}
    for n, title, body in re.findall(r'<section id="i(\w+)"><h2><span class="n">\w+</span> (.*?)</h2>(.*?)</section>', TEXT, re.S):
        dds = re.findall(r"<dt>(.*?)</dt><dd>(.*?)</dd>", body, re.S)
        assert [d for d, _ in dds] == ["Do", "Should look and sound like", "If not", "Note"], n
        out[n] = [_flat(title).rstrip(".")] + [_flat(v) for _, v in dds]
    return out


def _setup_items():
    out = {}
    for n, title, do, should, ifnot, note in re.findall(
            r"^\*\*(\d+b?)\. (.*?)\*\* \*Do:\* (.*?) \*Should be:\* (.*?) \*If not:\* (.*?) \*Note:\* (.*?)$", _setup_checklist(), re.M):
        out[n] = [_flat(title).rstrip(".")] + [_flat(x) for x in (do, should, ifnot, note)]
    return out


def test_the_two_copies_say_the_same_per_item():
    """D1: the checklist exists twice (SETUP §23 and this page); each item's title, Do, Should, If not and Note are word for
    word the same (numbers and key names included) once code marks, tags and spacing are set aside."""
    page, setup = _page_items(), _setup_items()
    assert list(page) == list(setup) and len(page) == 17
    for n in page:
        assert page[n] == setup[n], n


def test_the_way_back_is_settings_and_the_new_checks_are_there():
    """M7: in the installed app the page's link is the only way out, so it goes back to Settings; item 3 says the second
    checkbox may not be there; 8 and 10b say what the page now does (Your turn, then Listening…; the stalled voice)."""
    assert '<a href="/settings">Back to the app</a>' in TEXT and 'href="/"' not in TEXT
    items = _page_items()
    assert "if it is not there, this phone’s browser does not offer it" in items["3"][3]
    assert "Your turn" in items["8"][2] and "Listening…" in items["8"][2] and "no sound at all arrives from the microphone" in items["8"][3] and "a silent room does not count" in items["8"][3]
    assert "The voice stopped: tap Resume to go on." in items["10b"][2] and "8 seconds" in items["10b"][2]


def test_no_one_is_named_in_it():
    assert not re.search(r"@(?!media)|https?://|robert|\.com\b", TEXT, re.I)


def test_it_is_served_as_a_static_file(tmp_path, cfg):
    c = TestClient(create_app(cfg, db_path=str(tmp_path / "a.db")))
    r = c.get("/static/aloud-field.html")
    assert r.status_code == 200 and "What to try on the phone" in r.text
