"""The sign of a new best (docs/contracts/card-says.md, "a new best"): it is on a card wherever its words are, once, and nowhere else.
Synthetic data through the MCP endpoint, with no network. The clock is frozen and moved a minute a call."""
import pytest

from app.services import places, subjects
from tests.test_cards import chat, food  # noqa: F401 - chat is a fixture
from tests.test_places import only, part, sent
from tests.test_places_log import limit
from tests.test_rebirth_memory import site, switched  # noqa: F401 - fixtures
from tests.test_web import seam, web_client  # noqa: F401 - fixtures

DINNER = food(("Salmon", 312, {}))


@pytest.fixture
def lifted(chat):  # noqa: F811
    """A person whose last sets of 2 lifts are a week old."""
    chat.send(items=[chat.lifts("Bench Press", 80, n=7), chat.lifts("Back Squat", 90, n=7)])
    return chat


def line(card):
    one, = card["lines"]
    return one


def test_1_lift_logged_with_a_best_has_the_sign_and_without_one_has_none(lifted):
    best = part(lifted, **lifted.lifts("Bench Press", 90))
    assert best["best"] is True and best["note"].startswith("New best: ")
    assert "best" not in part(lifted, **lifted.lifts("Back Squat", 80))


def test_a_question_on_a_lift_has_the_sign_when_its_last_session_set_one(chat):  # noqa: F811
    for n, kg in ((28, 80), (21, 82.5), (14, 85), (7, 87.5), (0, 90)):
        chat.send(items=[chat.lifts("Bench Press", kg, n=n), chat.lifts("Back Squat", kg if n else 60, n=n)])
    bench, squat = only(chat, "bench press"), only(chat, "squat")
    assert bench["best"] is True and bench["note"] == "Estimated max, a new best"
    assert "best" not in squat and "new best" not in squat["note"]


def test_a_best_beside_a_dinner_has_its_sign_and_its_words_first(lifted):
    one = line(sent(lifted, items=[DINNER, lifted.lifts("Bench Press", 90)]))
    assert (one["name"], one["words"], one["best"]) == ("Bench Press", "New best. 3 × 5 at 90 kg", True)
    one = line(sent(lifted, items=[DINNER, lifted.lifts("Back Squat", 80, n=1)]))
    assert "best" not in one and "best" not in one["words"]


def test_2_lifts_beside_a_dinner_say_which_was_a_best(lifted):
    one = line(sent(lifted, items=[DINNER, lifted.lifts("Bench Press", 90), lifted.lifts("Back Squat", 80)]))
    assert one["best"] is True and one["words"].startswith("New best: Bench Press. ") and "80 kg" in one["words"]


def test_a_best_beside_what_was_lifted_earlier_that_day_is_of_the_lift_it_names(lifted):
    lifted.send(**lifted.lifts("Bench Press", 60))
    one = line(sent(lifted, items=[DINNER, lifted.lifts("Back Squat", 100)]))
    assert one["name"] == "2 lifts" and one["words"].startswith("New best: Back Squat. ")


def test_what_was_logged_never_gives_way_to_the_bests(chat):  # noqa: F811
    """Where the names have no room, how many there were is said. Where that has none either, it is said alone."""
    some = ("Bulgarian Split Squat", "Close-Grip Bench Press", "Romanian Deadlift", "Overhead Press", "Barbell Row")
    chat.send(items=[chat.lifts(name, 40, n=7) for name in some])
    one = line(sent(chat, items=[DINNER, *(chat.lifts(name, 50) for name in some)]))
    assert one["best"] is True and one["words"].startswith("5 new bests") and len(one["words"]) <= places.WORDS


def test_a_lift_with_a_best_on_each_of_2_days_is_named_once(lifted):
    card = sent(lifted, items=[DINNER, lifted.lifts("Bench Press", 90, n=1), lifted.lifts("Back Squat", 100, n=1), lifted.lifts("Bench Press", 95)])
    assert all(one["words"].count("Bench Press") <= 1 for one in card["lines"]) and any("best" in one for one in card["lines"])


def test_where_a_limit_keeps_the_words_back_there_is_no_sign(lifted, monkeypatch):
    """No figure that a limit can name today is in the words of a best. The rule is held for the day that one is."""
    figures = subjects._figures_in
    monkeypatch.setattr(subjects, "_figures_in", lambda text: figures(text) + ([("best", "weight")] if "new best" in text.casefold() else []))
    limit(lifted, "weight")
    alone = part(lifted, **lifted.lifts("Bench Press", 90))
    assert not {"best", "note"} & set(alone) and alone["answer"]["words"] == "90 kg"  # and not "It was 93.3 kg" by itself
    one = line(sent(lifted, items=[DINNER, lifted.lifts("Back Squat", 100, n=1)]))
    assert "best" not in one and one["words"] == "3 × 5 at 100 kg"
