"""The names people use for their lifts, each tried as a log by a new person sends it (tests/said_names.py): the lift meant
is reached, an unclear name is asked about, and no name ever reaches another lift. No database but for the person's own
exercises, whose names the list may take later."""
from datetime import timedelta

import pytest
from sqlalchemy import func, select

from app import db, exercises, fitness_store, rules
from app.models import Exercise
from app.services import exercises_own as own_ex

from . import said_names
from .test_rebirth_memory import DAY, ok, person, switched  # noqa: F401 - fixtures
from .test_rebirth_own_exercises import lift_log
from .test_web import seam, web_client  # noqa: F401 - fixtures

LIFTS = [name for name, _ in exercises.LIFTS]
NAMES = [(name.strip(), lift) for lift, names in said_names.SAID.items() for name in names.split(";")]


def reached(name: str) -> str | None:
    """The lift a new person's set is kept under, None when it is none of Spotter's."""
    hit, _, candidates = rules.find_exercise(name, LIFTS, logging=True)
    return hit or (candidates[0] if candidates else None)


def test_each_name_reaches_the_lift_it_means():
    assert len(NAMES) > 1_800 and set(said_names.SAID) <= set(LIFTS)
    assert [(name, lift, got) for name, lift in NAMES if (got := reached(name)) != lift] == []


def test_a_listed_name_reaches_its_lift_in_any_order_of_its_words():
    look = rules._lookup(tuple(LIFTS))
    held = {}
    for row in exercises.MOVEMENTS:
        for text in (row.name, *row.aliases) if row.kind == "lift" else ():
            held.setdefault(look.form(rules._split(text)), set()).add(row.name)
    assert [lifts for lifts in held.values() if len(lifts) > 1] == []  # no two lifts are told apart by the order alone


def test_a_name_that_says_less_than_one_lift_is_asked_about():
    assert [name for name in said_names.ASKED if reached(name) or rules.new_name(name, LIFTS)] == []


def test_a_stretch_stays_the_person_s_own():
    assert [name for name in said_names.OWN if reached(name) or rules.new_name(name, LIFTS) != name] == []


def test_a_lift_the_list_lacks_never_reaches_one_it_has():
    assert [(name, got) for name in said_names.UNLISTED if (got := reached(name))] == []


# ---------------------------------------------------------------- an exercise of the person's own that the list takes later

def made_before(uid: int, name: str, records: str = "reps") -> int:
    """An own exercise as it stands when it was made before Spotter listed a lift of that name."""
    made = ok(own_ex.create(uid, "Zorbo Drive", records=records))["exercise"]["id"]
    with db.session_scope() as s:
        row = s.get(Exercise, made)
        row.name, row.key = name, exercises.key_of(name)
    return made


def sets_of(name: str) -> int:
    with db.new_session() as s:
        return s.scalar(select(func.count()).select_from(fitness_store.ActivitySet).join(
            Exercise, Exercise.id == fitness_store.ActivitySet.exercise_id).where(Exercise.name == name))


@pytest.mark.parametrize("own, listed, said", [
    ("Clap Push Up", "Plyometric Push-Up", ("clap push ups", "plyometric push ups", "plyo push up")),
    ("Atlas Stones", "Atlas Stone Lift", ("atlas stones", "Atlas Stone Lift", "atlas stone load"))])
def test_a_lift_kept_as_the_person_s_own_stays_one_when_the_list_takes_its_name(person, own, listed, said):
    made = made_before(person, own)
    for n, name in enumerate(said):
        ok(lift_log(person, name, 40 + n))
    assert (sets_of(own), sets_of(listed)) == (len(said), 0)
    assert own_ex.mergeable(person) == {"exercises": [{"name": own, "id": made, "shared": listed}]}
    out = ok(own_ex.merge_into(person, made, listed))
    assert len(out["moved"]["sets"]) == len(said) and (sets_of(own), sets_of(listed)) == (0, len(said))
    for name in (own, listed):
        ok(lift_log(person, name, 50, on=(DAY - timedelta(days=1)).isoformat(), reps=len(name)))
    assert (sets_of(own), sets_of(listed)) == (0, len(said) + 2) and own_ex.mergeable(person) == {"exercises": []}


def test_an_own_name_that_only_reads_like_a_listed_one_takes_nothing_from_it(person):
    made = made_before(person, "Lap Pull Down")
    ok(lift_log(person, "lap pull down", 40))
    ok(lift_log(person, "lat pulldown", 50))
    assert (sets_of("Lap Pull Down"), sets_of("Lat Pulldown")) == (1, 1)
    assert own_ex.mergeable(person)["exercises"] == [{"name": "Lap Pull Down", "id": made, "shared": "Lat Pulldown"}]


def test_a_plain_word_kept_as_the_person_s_own_is_offered_the_lift_it_means_first(person):
    made = made_before(person, "Leg Raise")
    ok(lift_log(person, "leg raises", 0))
    assert sets_of("Leg Raise") == 1
    assert own_ex.mergeable(person)["exercises"] == [{"name": "Leg Raise", "id": made, "shared": "Lying Leg Raise"}]


def test_an_own_lift_with_weights_is_never_offered_a_band_lift_that_keeps_none(person):
    made = made_before(person, "Banded Squat")
    ok(lift_log(person, "banded squats", 100))
    assert sets_of("Banded Squat") == 1 and own_ex.mergeable(person) == {"exercises": []}
    refused = own_ex.merge_into(person, made, "Band Squat")
    assert refused["message"].startswith("Banded Squat keeps a weight and Spotter's Band Squat keeps none.")
    assert sets_of("Banded Squat") == 1


def test_a_weight_said_with_a_band_is_not_dropped_for_the_band_lift(person):
    err = lift_log(person, "banded squat", 100)
    assert err["error"] == "invalid_field" and "log Back Squat with that weight" in err["fix"], err
    assert sets_of("Band Squat") == sets_of("Back Squat") == 0


def test_no_name_of_a_cardio_activity_reaches_a_lift_and_no_lift_s_reaches_an_activity():
    kinds = {kind: [m.name for m in exercises.MOVEMENTS if m.kind == kind] for kind in ("lift", "cardio")}
    crossed = [(text, hit or word) for m in exercises.MOVEMENTS for text in (m.name, *m.aliases)
               for hit, word, _ in [rules.find_exercise(text, kinds["cardio" if m.kind == "lift" else "lift"], logging=True)]
               if hit or word]
    assert crossed == []  # Rowing Machine and Machine Row are the same words


@pytest.mark.parametrize("name", ["bike", "biking", "row", "the rows", "overhead"])
def test_a_word_that_could_be_two_things_picks_none(name):
    activities = [m.name for m in exercises.MOVEMENTS if m.kind == "cardio"]
    assert rules.find_exercise(name, activities, logging=True)[0] is None  # a bike in a gym, or one on a road?
    assert rules.find_exercise(name, LIFTS, logging=True)[0] is None


@pytest.mark.parametrize("name", ["Ring Thing", "Zorb Flip", "stone toss"])
def test_a_name_of_the_person_s_own_making_is_kept_with_no_question(name):
    assert reached(name) is None and rules.new_name(name, LIFTS) == name
