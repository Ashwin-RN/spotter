"""A line on a card needs 5 points, after a log and after a question alike (cards.POINTS), and a point has at least 1 entry behind it.
Synthetic data through the MCP endpoint; no network; the clock is frozen."""
import pytest

from app.services import cards, question_card
from tests.test_cards import chat, food, run, weigh  # noqa: F401 - chat is a fixture
from tests.test_question_card import ask
from tests.test_rebirth_memory import site, switched  # noqa: F401 - fixtures
from tests.test_web import seam, web_client  # noqa: F401 - fixtures

BENCH = "Bench Press"
KINDS = {"a weigh-in": lambda chat, n: weigh(80 + n / 10, n=n), "a run": lambda chat, n: run(5, 30 + n, n=n), "a lift": lambda chat, n: chat.lifts(BENCH, 90 - n, n=n)}
SHOW = {"a weigh-in": "weight", "a run": "running", "a lift": "bench press"}


def one(card):
    [part] = card["parts"]
    [line] = part["lines"]
    return line


def test_what_a_point_is_is_told_by_whether_nothing_can_be_0():
    assert [question_card._stands(number, total) for number, total in ((None, True), (None, False), (0, True), (0, False), (-5, False), (2, True))] == [
        False, False, False, True, True, True]
