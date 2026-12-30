"""What a card holds is the answer to what was just said (docs/contracts/one-read.md, the note of 30 December 2026): what is drawn follows
the question's own words. One made-up record on a pinned clock; no network."""
import json

import pytest

from app import cards as page
from app import db
from app.services import bears_on, cards, question_card, subjects
from tests.test_cards import texts
from tests.test_one_read import ask, ok, site  # noqa: F401 - site is a fixture
from tests.test_rebirth_memory import choose, site as signed_in, switched  # noqa: F401 - fixtures
from tests.test_web import seam, web_client  # noqa: F401 - fixtures


def drawn(site, question, **sent) -> list[str]:  # noqa: F811
    return [row["show"] for row in ask(site, question, **sent)["results"]]


# ---------------------------------------------------------------- what is drawn follows the question's own words

@pytest.mark.parametrize("question, names", [
    ("How do I know that I'm on track for my goals from the body weight standpoint?", ["figure:weight"]),
    ("How is my weight without the calories?", ["figure:weight"]), ("I have no energy", []), ("How is my bench?", ["family:bench_press"]),
    ("No squats this week. How is my sleep?", ["figure:sleep"]), ("Feeling good about the cut so far.", []),
    ("Not my sleep, but my protein and my squat", ["figure:protein", "family:back_squat"])])
def test_a_question_is_about_what_it_names_less_what_it_says_to_leave_out(question, names):
    assert subjects.asked_about(question) == names


def test_with_nothing_in_show_the_question_s_own_words_say_what_is_drawn(site):  # noqa: F811
    assert drawn(site, "How is my weight without the calories?") == ["weight"]
    assert drawn(site, "How has my squat gone?") == ["lift:back-squat"]
    assert drawn(site, "I have no energy") == drawn(site, "How am I doing?") == ["trends"]


def test_what_the_assistant_says_it_is_about_comes_first_and_what_it_shows_is_kept(site):  # noqa: F811
    assert drawn(site, "How is my squat given my weight?", about=["sleep", "weight"]) == ["sleep", "weight", "lift:back-squat"]
    assert drawn(site, "How is my squat given my weight?", show=["sleep"]) == ["sleep"]


def test_no_more_than_4_things_are_taken_from_the_words(site):  # noqa: F811
    found = bears_on.asked(site[1], "How are my weight, sleep, steps, water, protein and mood?")
    assert len(found.show) == bears_on.SHOWN_MOST == 4 and found.show[:2] == ("weight", "sleep")


def test_a_figure_they_never_want_to_hear_of_is_drawn_only_when_its_name_is_asked_for(site):  # noqa: F811
    from tests.test_one_read import note
    note(site[1], "Never bring up calories", "limit", ["food"], unsaid=["calories"])
    assert bears_on.asked(site[1], "What should I eat tonight?").show == ("trends",)
    assert bears_on.asked(site[1], "How many calories today?").show == ("food",)


# ---------------------------------------------------------------- a thing carries its own goal

@pytest.fixture
def goals(site):  # noqa: F811
    """The record with a goal on the weight, one on the squat and one on the run, and the ids of them."""
    wanted = ({"kind": "bodyweight", "target_value": 75}, {"kind": "lift", "exercise": "Back Squat", "target_value": 120},
              {"kind": "cardio_best", "exercise": "Outdoor Run", "distance_km": 5, "target_value": 27})
    return site, [ok(site[0]("set_goal", target_date="2027-06-30", **one))["id"] for one in wanted]


def on_the_card(site, *show, over="4w"):  # noqa: F811
    card = question_card.of(site[1], ok(site[0](show=list(show), over=over)), show=list(show))
    return card, " ".join(texts([card["parts"], card["title"], card["lead"]]))


def test_the_words_the_assistant_is_handed_keep_every_goal(goals):
    said = json.dumps(ok(goals[0][0](show=["weight", "goals"], over="4w")))
    assert all(words in said for words in ("Body weight 75 kg", "Back Squat 120 kg", "Outdoor Run"))


# ---------------------------------------------------------------- a try that did not go in
