"""A name in the person's own words: "my" or "the" before it loses nothing, and a note about a name says it as they did, never as
a link writes it. Made-up records (evals/sixteen_weeks.py and the Person of test_pieces_list). No network, and a fixed day."""
from datetime import date

import pytest

from app import mcp_server, pieces
from tests.test_pieces_list import OWNER, Person, ask, names
from tests.test_sixteen_weeks import clock, seeded  # noqa: F401 - clock is a fixture

NOVEMBER = "against 2026-11-01 to 2026-11-30"


@pytest.fixture
def figures(make_user, clock):  # noqa: F811
    clock(date(2026, 12, 17))
    account = seeded(make_user)
    return lambda show, over=None: mcp_server.figures_work(show, over, account)


@pytest.mark.parametrize("whose", ["my", "the", "My"])
def test_every_name_of_spotters_reads_the_same_with_whose_it_is(whose):
    words = [p.name for p in pieces.PIECES if p.name not in pieces.NAMED]
    words += [*pieces.READY, *pieces.PLACES, *pieces.SEVERAL, *pieces.AS_WRITTEN, *(w for said in pieces.ALSO.values() for w in said)]
    for word in words:
        assert names(f"{whose} {word}") == names(word), word


@pytest.mark.parametrize("said, plain", [
    ("my legs", "legs"), ("lower body", "legs"), ("my lower body", "legs"), ("the lower body area", "legs area"), ("food by my sleep", "food by sleep"),
    ("my food by the weekend", "food by weekend"), ("bench, my legs and the food", "bench, legs and food"), ("my legs training", "legs training"),
    ("my leg progress", "leg progress"), ("my weight goal", "weight goal"), ("goal for my bench", "goal for bench"),
    ("squat the day after my run", "squat the day after run"), ("my bench max", "bench max")])
def test_it_is_so_wherever_a_name_stands(said, plain):
    assert names(said) == names(plain)


def test_a_score_that_is_not_kept_is_still_known():
    assert ask("my hrv")[0].less == ask("hrv")[0].less != ()


def test_a_name_that_begins_with_the_word_stays_itself():
    own = Person(own={"The Waist": (41, "lift"), "My Food": (42, "lift")})
    assert names("the waist", "my food", "my the waist", find=own) == ["lift:own:41", "lift:own:42"]
    assert names("the waist", "my food") == ["waist", "food"]


@pytest.mark.parametrize("text", ["my", "the", "my zzgleb", "my data", "the slep", "my lift:bench-press"])
def test_what_names_nothing_is_still_refused(text):
    got, [miss] = ask(text)
    assert got.wants == () and miss["name"] == text


def test_the_figures_come_for_the_persons_own_words(figures):
    legs = figures("legs")
    assert legs["results"][0]["says"]
    for said in ("my legs", "lower body", "my lower body"):
        assert figures(said) == legs


@pytest.mark.parametrize("show, said", [
    ("bests", ["bests"]), ("My personal records", ["My personal records"]), (["food", "squat plateau"], ["squat plateau"]),
    ("my bests and sleep by food", ["my bests", "sleep by food"]), (["food usual range", "bests", "sleep"], ["food usual range", "bests"])])
def test_a_note_names_what_was_not_set_against_the_other_time_as_it_was_said(figures, show, said):
    note = figures(show, "this month vs last month")["note"]
    assert {*said} == {part.partition(f" {NOVEMBER}")[0] for part in note.split("Not read: ")[1:]}
    assert note.count("Not read") == len(said) and "~" not in note


def test_several_things_of_one_word_are_told_of_once():
    both = Person(logged=("Barbell Row", "Bent-Over Dumbbell Row"))
    got, missed = pieces.named("row plateau", "4w", None, both, today=date(2026, 12, 22), against=pieces.BEFORE)
    assert missed == [] and [miss["name"] for miss in got.unset] == ["row plateau against the time before"]


def test_a_goal_of_the_persons_is_found_by_their_words():
    assert names("the bench goal", find=OWNER) == ["goal:7"]
