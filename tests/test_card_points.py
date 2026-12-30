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


@pytest.mark.parametrize("kind", KINDS)
def test_a_log_has_a_line_from_the_5th_point_on(chat, kind):  # noqa: F811
    drawn = ["trail" in chat.tile(**KINDS[kind](chat, n)) for n in range(6, 0, -1)]
    assert cards.POINTS == 5 and drawn == [False] * 4 + [True] * 2


@pytest.mark.parametrize("kind", ["a weigh-in", "a lift"])
def test_a_question_has_a_line_from_the_5th_point_on_and_its_words_before(chat, kind):  # noqa: F811
    for n in range(6, 2, -1):
        chat.send(**KINDS[kind](chat, n))
    few = one(ask(chat, SHOW[kind]))
    assert few["points"] == few["breaks"] == few["plans"] == [] and few["note"] and all(few["latest"])
    chat.send(**KINDS[kind](chat, 1))
    line = one(ask(chat, SHOW[kind]))
    assert len(line["points"]) == 5 and few["note"].partition(" since ")[2] == line["note"].partition(" since ")[2]


def test_a_week_with_nothing_in_it_is_no_point(chat):  # noqa: F811
    """Runs in 4 weeks of 12, then in a 5th: the weeks between are 0 and are no entries."""
    for n in (80, 60, 40, 20):
        chat.send(**run(5, 30, n=n))
    assert one(ask(chat, "running"))["points"] == []
    chat.send(**run(5, 30, n=1))
    points = one(ask(chat, "running"))["points"]
    assert len(points) > 5 and sum(bool(number) for _, number, *_ in points) == 5


def test_a_true_0_is_a_point(chat):  # noqa: F811
    """A day somebody says they ate nothing on, and a lift done with no help, are figures."""
    for n in range(5, 0, -1):
        chat.send(**food(("Water fast", 0, {}) if n == 3 else ("Rice", 1800, {}), n=n))
    line = one(ask(chat, "calories", over="4w"))
    assert [number for _, number, *_ in line["points"]].count(0) == 1 and len(line["points"]) == 5


def test_what_a_point_is_is_told_by_whether_nothing_can_be_0():
    assert [question_card._stands(number, total) for number, total in ((None, True), (None, False), (0, True), (0, False), (-5, False), (2, True))] == [
        False, False, False, True, True, True]
