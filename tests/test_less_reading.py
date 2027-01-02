"""The number beside "What you track" on Progress is counted with no figure worked out. Every name and figure is made up. No network; in-process clients only."""
import pytest

from app import tracked_web
from app.services import set_goal
from tests.test_a_pill_on_a_card import one
from tests.test_cards import ago, chat, food, weigh  # noqa: F401 - chat is a fixture
from tests.test_places import aim
from tests.test_reads_grow import statements
from tests.test_rebirth_memory import ok, site, switched  # noqa: F401 - fixtures
from tests.test_web import seam, web_client  # noqa: F401 - fixtures
from tests.test_what_is_tracked import of, track


@pytest.fixture
def fortnight(chat):  # noqa: F811
    """14 days of food, some of it with an amount of a thing they track, steps and a weight, with 3 targets."""
    track(chat, "Zorbium", True)
    ok(set_goal(chat.uid, {"amount_of": "Zorbium", "low": "400 mg"}, "claude"))
    aim(chat, "food", 2100), aim(chat, "steps", 9000)
    for n in range(13, -1, -1):
        chat.send(**food(("Stew", 300 + n, {"protein_g": 20, "holds": [one("Zorbium", 10)]}), n=n))
        chat.send(kind="measurement", date=ago(n), details={"kind": "steps", "value": 7000 + n})
        chat.send(**weigh(80 + n / 10, n=n))
    ok(chat.said)
    return chat


def test_the_number_on_progress_is_counted_with_no_figure_worked_out(fortnight):
    for more in range(3):
        with statements() as seen:
            many = tracked_web.count(fortnight.uid)
        assert many == len(of(fortnight.uid).shown) == 5 + more
        assert len(seen) <= 6, seen  # the account, their things, their food, their weight, their measurements, their numbers
        track(fortnight, f"Quell {'abc'[more]}")
