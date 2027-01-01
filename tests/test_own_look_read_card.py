"""The card of a read of the log wears the person's look in their own words, as every other card does. Synthetic data, no network."""
from app.services import log, looks, read_cards
from tests.test_cards import chat  # noqa: F401 - a fixture
from tests.test_own_look_kept import PAPER
from tests.test_read_cards import eat
from tests.test_rebirth_memory import ok, site, switched  # noqa: F401 - fixtures
from tests.test_web import seam, web_client  # noqa: F401 - fixtures


def read(chat, **asked):  # noqa: F811
    return read_cards.of(chat.uid, "get_log", ok(log.get_log_page(chat.uid, climbs=True, **asked)), None, True)["card"]


def test_a_read_of_1_day_and_of_several_wears_their_own_look(chat):  # noqa: F811
    for n in range(4):
        eat(chat, n, 1800)
    assert all("look" not in read(chat, **asked) for asked in ({}, {"days": 4}))
    ok(looks.set_look(chat.uid, {"own": PAPER, "keep": True}, "claude"))
    plain = chat.send(**{"kind": "bodyweight", "details": {"kg": 80}})["card"]["look"]  # the card after a log
    assert [read(chat, **asked)["look"] for asked in ({}, {"days": 4})] == [plain, plain]
