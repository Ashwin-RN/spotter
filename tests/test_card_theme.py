"""Light or dark, for both cards alike (app/cards/theme.js): one piece that stands in both pages, inside each page's one script.
How it shows round a card's corners is in tests/browser/test_card_theme.py."""
import re

from app import cards

THEME = (cards.HERE / cards.THEME).read_text(encoding="utf-8")


def test_both_pages_hold_the_same_piece_after_their_own_script_and_say_they_take_light_or_dark():
    for page, own in ((cards.PAGE, "log.js"), (cards.ANSWER_PAGE, "answer.js")):
        script, end, after = page.partition("<script>\n")[2].partition("</script>")
        assert script == f"{(cards.HERE / 'look.js').read_text(encoding='utf-8')}{(cards.HERE / own).read_text(encoding='utf-8')}\n{THEME}" and "</script" not in after
        assert page.count('<meta name="color-scheme" content="light dark">') == 1


def test_it_takes_only_the_apps_word_and_only_light_or_dark():
    assert "source !== parent" in THEME and "['light', 'dark'].includes(context?.theme)" in THEME
    assert THEME.count("colorScheme") == 1 and "hostContext" in THEME and "ui/notifications/host-context-changed" in THEME


def test_it_loads_nothing_reaches_nothing_and_makes_no_markup():
    assert not re.search(r"https?:|url\(|@import|\bfetch\b|XMLHttpRequest|WebSocket|sendBeacon|\bimport\b|localStorage|document\.cookie|HTML|eval\(|postMessage", THEME)


def test_it_shares_no_name_with_either_script():
    """It stands in a block of its own, so a name of its own can never be one of the script before it."""
    code = "\n".join(line for line in THEME.splitlines() if not line.startswith("//")).strip()
    assert code.startswith("{") and code.endswith("}")
