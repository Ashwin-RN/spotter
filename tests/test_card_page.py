"""The logging card's page (app/cards): one page with all it needs in it, its address, its letters and its switch. How it draws is in
tests/browser/test_card_page.py; the figures it is handed are in tests/test_cards.py."""
import json
import re

from app import cards, config

SCRIPT = (cards.HERE / "log.js").read_text(encoding="utf-8")
SHEET = (cards.HERE / "log.css").read_text(encoding="utf-8")


def test_the_page_loads_nothing_and_reaches_nothing():
    own = SCRIPT + SHEET
    assert not re.search(r"https?:|url\((?!#)|@import|\bfetch\b|XMLHttpRequest|WebSocket|sendBeacon|\bimport\b|localStorage|document\.cookie", own)
    assert not re.search(r"\b(src|href)=[\"'](?!#)", cards.PAGE)  # the one href is of a shape in the same drawing


def test_a_changed_page_has_another_address():
    assert cards.ADDRESS == cards.address(cards.PAGE) and re.fullmatch(r"ui://spotter/logged-[0-9a-f]{10}\.html", cards.ADDRESS)
    assert cards.address(cards.PAGE + " ") != cards.ADDRESS


def test_the_script_reads_the_figures_where_the_answer_puts_them():
    assert f"const KEY = '{cards.KEY}';" in SCRIPT


def test_both_cards_hold_one_font_and_it_has_its_licence():
    held = lambda page: [f["name"] for f in json.loads(re.search(r'id="fonts">(.*?)</script>', page).group(1))]
    assert held(cards.PAGE) == held(cards.ANSWER_PAGE) == ["Bebas Neue"] == [cards.FONT]
    assert cards.page() == cards.PAGE and cards.page("answer") == cards.ANSWER_PAGE
    assert [x.name for x in (cards.HERE / "fonts").glob("*.woff2")] == [cards.FILE]
    licence = cards.HERE / "fonts" / f"OFL-{cards.FILE.removesuffix('.woff2')}.txt"
    assert "SIL OPEN FONT LICENSE" in licence.read_text(encoding="utf-8").upper()


def test_one_switch_turns_cards_off():
    assert config.load_settings({}).cards is True and config.load_settings({"CARDS": "0"}).cards is False
    assert config.Settings(authkit_domain=None, mcp_resource_url=None).cards is False
