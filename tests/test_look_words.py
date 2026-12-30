"""The words of Your look on Settings, each beside the choice it is of."""
import re

from tests.test_look_pages import row, site  # noqa: F401 - fixtures
from tests.test_rebirth_memory import switched  # noqa: F401 - fixtures
from tests.test_web import seam, web_client  # noqa: F401 - fixtures


def lines(client, asks):
    plain = lambda s: " ".join(re.sub("<[^>]+>", " ", s).split())  # noqa: E731
    return [plain(one) for one in re.findall(r'<label class="choice">.*?</label>', row(client, asks), re.DOTALL)]


def test_each_choice_says_what_it_does_on_the_cards_and_the_pages(site):  # noqa: F811
    client, _ = site
    assert lines(client, "colour") == ["Standard Cards are gold and blue. On the pages, each area has its own colour.",
                                       "One of your own One colour on the cards and the pages. On a card, what is new is brighter."]
    assert lines(client, "size") == ["Full card What you logged, with its bars, sets or graph.", "Short card What you logged, in words. A lift keeps its sets."]
    assert lines(client, "cards") == ["Always After you log, and when an answer has something to draw.", "With an answer No card comes after you log.",
                                      "Never Your AI answers in words alone."]
    assert set(lines(client, "chart")) == {"Dial Your calories go round a dial.", "Bar Your calories are a bar, like the rest."}
