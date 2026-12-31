"""What a person's own lift works (docs/exercises.md): the one rule that says it, where it is kept, and how a change of it is taken
back. Synthetic data only; no network; the clock is frozen."""
import json

import pytest
from sqlalchemy import select

from app import db, exercises, fitness_store, rules
from app.models import Exercise
from app.services import common, exercises_own as own_ex
from tests.test_rebirth_memory import ok, person, switched  # noqa: F401 - fixtures

FLY, PADEL = "zorbo fly", "padel"
MUSCLES = ("primary_muscles", "secondary_muscles", "muscle_source")


def make(uid, name=FLY, **said) -> int:
    return ok(own_ex.create(uid, name, **said))["exercise"]["id"]


def works(uid, name=FLY):
    with db.new_session() as s:
        common.own(s, uid)
    return rules.works(name)


def region(uid, name=FLY) -> str | None:
    works(uid, name)
    return rules.region(name)


def stored(exercise_id) -> tuple:
    with db.new_session() as s:
        row = s.get(Exercise, exercise_id)
        return (*(getattr(row, name) for name in MUSCLES), row.revision)


def versions(uid, exercise_id) -> list[tuple]:
    """(why, the muscles as they stood) of each version kept, the oldest first."""
    kept = fitness_store.Revision
    with db.new_session() as s:
        rows = s.scalars(select(kept).where(kept.user_id == uid, kept.kind == own_ex.REVISION_KIND, kept.entry_id == exercise_id)
                         .order_by(kept.id))
        return [(row.why, tuple(json.loads(row.before).get(name) for name in MUSCLES)) for row in rows]


def shown(uid) -> dict:
    return {row["name"]: row["works"] for row in own_ex.listing(uid)["exercises"]}


def undo(uid, exercise_id) -> tuple:
    with db.session_scope() as s:
        row, err = own_ex.undo_muscles(s, s.get(Exercise, exercise_id), "claude")
        return row is not None, err


# ---------------------------------------------------------------- the rule

def test_what_they_said_beats_the_listed_lift_and_that_beats_the_estimate(person):
    fly = make(person)
    assert works(person) == ({}, False, None) and region(person) is None
    assert shown(person) == {FLY: "Muscles not known."}

    ok(own_ex.set_muscles(person, fly, ["triceps"], ["Chest", "triceps"]))
    assert works(person) == ({"triceps": 1, "chest": 0.5}, True, None) and region(person) == "upper"
    assert shown(person) == {FLY: "Works triceps, and chest at half. Estimated by your AI."}

    ok(own_ex.link(person, fly, "Back Squat"))
    assert works(person) == (exercises.MUSCLES["Back Squat"], False, "Back Squat") and region(person) == "lower"
    assert shown(person) == {FLY: "Works what Back Squat works."}

    ok(own_ex.set_muscles(person, fly, ["shoulders", "chest"], given="said", over=True))
    assert works(person) == ({"shoulders": 1, "chest": 1}, False, None) and region(person) == "upper"
    assert shown(person) == {FLY: "Works shoulders and chest."}


def test_a_listed_lift_works_what_the_list_says_and_a_kind_of_carry_is_the_whole_body(person):
    for name, muscles in exercises.MUSCLES.items():
        assert works(person, name) == (muscles, False, None) and rules.region(name) == exercises.REGIONS[name], name
    for name in ("Outdoor Run", "no such lift", None):
        assert works(person, name) == ({}, False, None) and rules.region(name) is None
    walk = make(person, "zorbo walk", linked_to="Suitcase Carry")
    ok(own_ex.set_muscles(person, walk, "forearms", given="said"))
    assert works(person, "zorbo walk").muscles == {"forearms": 1} and region(person, "zorbo walk") == "full_body"


# ---------------------------------------------------------------- where it is kept

@pytest.mark.parametrize("word", ["front delts", "pecs", "", 7, ["chest"]])
def test_a_muscle_that_is_none_of_the_17_is_refused_with_all_17(person, word):
    fly = make(person)
    for sent in ({"main": [word]}, {"main": ["chest"], "also": ["lats", word]}):
        out = own_ex.set_muscles(person, fly, **sent)
        assert out["error"] == "invalid_field"
        assert out["message"] == f"'{rules.quote(word)}' is not a muscle Spotter counts."
        assert out["fix"] == f"Nothing was saved. Use one of: {', '.join(exercises.MUSCLE_NAMES)}."
    assert stored(fly) == (None, None, None, 1)


def test_every_wrong_part_is_said_at_once(person):
    fly = make(person)
    out = own_ex.set_muscles(person, fly, ["pecs"], ["front delts"], given="guess")
    assert [err["field"] for err in out["errors"]] == ["main", "also", "from"]
    assert out["message"].endswith("from 'guess' is not said or estimate.") and out["fix"].count("abdominals") == 1
    for main, also, over in ((None, None, False), ([], ["chest"], True)):
        out = own_ex.set_muscles(person, fly, main, also, over=over)
        assert (out["error"], out["message"]) == ("missing_field", "main is missing: the muscles it works most.")
        assert out["fix"] == "Nothing was saved. Send main with 1 or more."
    assert stored(fly) == (None, None, None, 1)


def test_an_estimate_never_takes_the_place_of_what_is_there(person):
    fly = make(person)
    first = ok(own_ex.set_muscles(person, fly, ["chest"], ["shoulders"], given="said"))
    assert first["summary"] == "zorbo fly: Works chest, and shoulders at half."
    held = ('["chest"]', '["shoulders"]', "said", 2)
    assert stored(fly) == held

    out = own_ex.set_muscles(person, fly, ["triceps"])
    assert out["error"] == "already_known"
    assert out["message"] == f"zorbo fly (id {fly}) has its muscles already. Works chest, and shoulders at half."
    assert out["fix"] == (f"Nothing was saved. To change them: edit_entry, kind exercise, entry_id {fly}, revision 2, "
                          "details with main, also and from.")
    ok(own_ex.set_muscles(person, fly, ["chest"], ["shoulders"], given="said"))  # the same again is no change
    assert stored(fly) == held and versions(person, fly) == [("edit", (None, None, None))]

    ok(own_ex.set_muscles(person, fly, None, over=True))  # not known again
    assert stored(fly) == (None, None, None, 3) and works(person) == ({}, False, None)


def test_the_muscles_of_an_activity_are_refused(person):
    padel = make(person, PADEL, kind="cardio")
    out = own_ex.set_muscles(person, padel, ["calves"], given="said", over=True)
    assert out["message"] == "padel is an activity: Spotter keeps no muscles of one."
    assert out["fix"] == "Nothing was saved. Leave main and also out."
    assert stored(padel) == (None, None, None, 1) and shown(person) == {PADEL: None}


def test_nothing_of_another_person_is_changed(person, make_user):
    other = make_user(time_zone="UTC").id
    theirs = make(other)
    ok(own_ex.set_muscles(other, theirs, ["chest"]))
    held = stored(theirs)
    for name in (theirs, FLY):
        assert own_ex.set_muscles(person, name, ["calves"], given="said", over=True)["error"] == "not_found"
    mine = make(person)
    ok(own_ex.set_muscles(person, FLY, ["calves"]))
    assert stored(theirs) == held and works(person).muscles == {"calves": 1} and works(other).muscles == {"chest": 1}
    assert undo(person, mine) == (True, None) and stored(theirs) == held


# ---------------------------------------------------------------- taking a change back

def test_a_change_of_muscles_can_be_taken_back_once(person):
    fly = make(person)
    ok(own_ex.set_muscles(person, fly, ["chest"], ["shoulders"]))
    ok(own_ex.set_muscles(person, fly, ["triceps"], given="said", over=True))
    estimate = ('["chest"]', '["shoulders"]', "estimate")
    assert versions(person, fly) == [("edit", (None, None, None)), ("edit", estimate)]

    assert undo(person, fly) == (True, None)
    assert stored(fly) == (*estimate, 4) and works(person) == ({"chest": 1, "shoulders": 0.5}, True, None)
    assert undo(person, fly) == (True, None) and stored(fly) == (*estimate, 4)  # once: the second changes nothing
    assert versions(person, fly)[-1] == ("undo", ('["triceps"]', None, "said"))


def test_a_change_of_something_else_is_not_taken_back(person):
    fly = make(person)
    refused = {"error": "nothing_to_undo", "message": "The last change of zorbo fly was not to its muscles.",
               "fix": "Nothing was changed. Send edit_entry with main and also as they are to be."}
    assert undo(person, fly) == (False, refused)
    ok(own_ex.set_muscles(person, fly, ["chest"]))
    ok(own_ex.link(person, fly, "Back Squat"))
    held = stored(fly)
    assert undo(person, fly) == (False, refused) and stored(fly) == held
