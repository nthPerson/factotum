"""The owner's field checklist page (`factotum/web/aloud-field.html`): static, no script, the tuning keys spelt as the code spells them."""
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


def test_every_tuning_key_it_names_is_one_tune_spells():
    keys = set(tune.SERVER) | set(tune.PAGE)
    named = {c for c in re.findall(r"<code>([a-z_]+)</code>", TEXT) if c.endswith(("_ms", "_logprob", "_words", "_threshold"))}
    assert named, "the checklist names tuning keys"
    assert named <= keys, named - keys
    for needed in ("min_speech_ms", "short_end_ms", "redemption_ms", "echo_tail_ms", "echo_guard_ms", "low_logprob", "min_words"):
        assert needed in named


def test_the_items_are_the_same_and_in_the_same_order_as_setup():
    order = ["1", "2", "3", "4", "5", "6", "7", "8", "8b", "9", "10", "10b", "11", "11b", "12", "13", "14"]
    assert re.findall(r'<section id="i(\w+)">', TEXT) == order
    setup = SETUP.read_text(encoding="utf-8")
    block = setup.split("### On the phone", 1)[1]
    assert re.findall(r"^\*\*(\d+b?)\. ", block, re.M) == order
    low = block.lower()
    assert "blocked" not in low and "dependency" not in low


def test_no_one_is_named_in_it():
    assert not re.search(r"@(?!media)|https?://|robert|\.com\b", TEXT, re.I)


def test_it_is_served_as_a_static_file(tmp_path, cfg):
    c = TestClient(create_app(cfg, db_path=str(tmp_path / "a.db")))
    r = c.get("/static/aloud-field.html")
    assert r.status_code == 200 and "What to try on the phone" in r.text
