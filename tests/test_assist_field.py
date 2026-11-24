"""The owner's field checklist for Talk on the phone (`factotum/web/assist-field.html`): static, no script, the same items in the
same order as SETUP §23's "Assist mode on the phone", as tests/test_aloud_field.py holds Review aloud's."""
import html
import re
from pathlib import Path

from fastapi.testclient import TestClient

from factotum import api as API
from factotum.api import create_app

ROOT = Path(__file__).resolve().parent.parent
PAGE = ROOT / "factotum" / "web" / "assist-field.html"
SETUP = ROOT / "docs" / "SETUP.md"
TEXT = PAGE.read_text(encoding="utf-8")
HEAD = "### Assist mode on the phone (the assistant, stage 2B; still part of §23)"
ORDER = [f"A{n}" for n in range(1, 13)]


def _block():
    s = SETUP.read_text(encoding="utf-8")
    assert HEAD in s and s.index(HEAD) < s.index("### On the phone")
    return s.split(HEAD, 1)[1].split("\n### ", 1)[0].split("\n## ", 1)[0]


def test_no_script_and_a_page_of_its_own():
    assert TEXT.lstrip().lower().startswith("<!doctype html>")
    assert 'name="viewport"' in TEXT
    assert "<script" not in TEXT.lower()
    assert "javascript:" not in TEXT.lower() and " onclick" not in TEXT.lower()
    low = TEXT.lower()
    assert "blocked" not in low and "dependency" not in low


def test_the_items_are_the_same_and_in_the_same_order_as_setup():
    assert re.findall(r'<section id="(A\d+)">', TEXT) == ORDER
    block = _block()
    assert re.findall(r"^\*\*(A\d+)\. ", block, re.M) == ORDER
    low = block.lower()
    assert "blocked" not in low and "dependency" not in low


def _flat(text):
    text = re.sub(r"<code>(.*?)</code>", r"`\1`", text)
    text = html.unescape(re.sub(r"<[^>]+>", "", text))
    return re.sub(r"\s+", " ", text).strip()


def _page_items():
    out = {}
    for n, title, body in re.findall(r'<section id="(A\d+)"><h2><span class="n">A\d+</span> (.*?)</h2>(.*?)</section>', TEXT, re.S):
        dds = re.findall(r"<dt>(.*?)</dt><dd>(.*?)</dd>", body, re.S)
        assert [d for d, _ in dds] == ["Do", "Should look and sound like", "If not", "Note"], n
        out[n] = [_flat(title).rstrip(".")] + [_flat(v) for _, v in dds]
    return out


def _setup_items():
    out = {}
    for n, title, do, should, ifnot, note in re.findall(
            r"^\*\*(A\d+)\. (.*?)\*\* \*Do:\* (.*?) \*Should be:\* (.*?) \*If not:\* (.*?) \*Note:\* (.*?)$", _block(), re.M):
        out[n] = [_flat(title).rstrip(".")] + [_flat(x) for x in (do, should, ifnot, note)]
    return out


def test_the_two_copies_say_the_same_per_item():
    page, setup = _page_items(), _setup_items()
    assert list(page) == list(setup) == ORDER
    for n in page:
        assert page[n] == setup[n], n


def test_the_way_back_is_settings():
    assert '<a href="/settings">Back to the app</a>' in TEXT and 'href="/"' not in TEXT


def test_no_one_is_named_in_it():
    assert not re.search(r"@(?!media)|https?://|robert|\.com\b", TEXT, re.I)


def test_it_is_served_as_a_static_file_and_not_stamped(tmp_path, cfg):
    c = TestClient(create_app(cfg, db_path=str(tmp_path / "a.db")))
    r = c.get("/static/assist-field.html")
    assert r.status_code == 200 and "What to try with Talk on the phone" in r.text
    assert not any("assist-field" in str(x) for x in API.STAMPED)


def test_the_aloud_checklist_is_untouched():
    s = SETUP.read_text(encoding="utf-8")
    after = s.split("### On the phone", 1)[1].split("\n## ", 1)[0]
    assert not re.search(r"^\*\*A\d+\. ", after, re.M)
