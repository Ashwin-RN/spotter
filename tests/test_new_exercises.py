"""An exercise that Spotter did not know, from the words to the figures (docs/exercises.md): kept in the same call, found
again however it is said, counted for the muscles its name gives away, and joined to a listed lift with no set lost.
Synthetic data only; no network; the clock is frozen."""
import pytest

from app import db, exercises, rules, services
from app.services import exercises_own as own_ex, routines
from app.services.common import own
from tests.test_first_chat_gaps import call, lifts, ok, owned, site, switched  # noqa: F401 - fixtures

from .test_web import seam, web_client  # noqa: F401 - fixtures

LISTED = [m.name for m in exercises.MOVEMENTS]
LIFTS = [m.name for m in exercises.MOVEMENTS if m.kind == "lift"]
AXLE = "Axle Deadlift"


def linked(uid) -> dict:
    with db.new_session() as s:
        return {r.name: r.linked for r in own(s, uid).rows.values()}


def sets_of(client, token, name) -> int:
    return str(call(client, token, "get_log")["days"]).count(f"'exercise': '{name}'")


@pytest.mark.parametrize("said", ["axle deadlift", "deadlift axle", "axle deadlifts", "Axle DL", "deadlift with an axle"])
def test_it_is_found_again_however_it_is_said(site, said):
    client, token, uid, _ = site
    ok(call(client, token, "log", items=[lifts(AXLE)]))
    ok(call(client, token, "log", items=[lifts(said, 42)]))
    assert owned(uid) == [AXLE]


def test_misspelt_it_is_asked_about_by_its_own_name_and_no_second_one_is_made(site):
    client, token, uid, _ = site
    ok(call(client, token, "log", items=[lifts(AXLE)]))
    out = call(client, token, "log", items=[lifts("axle deadlfit", 42)])
    assert out["error"] == "unknown_exercise" and AXLE in str(out) and owned(uid) == [AXLE]


def test_another_person_never_reaches_it(site):
    client, token, uid, _ = site
    ok(call(client, token, "log", items=[lifts(AXLE)]))
    with rules.owning(rules.NO_ONE):
        assert rules.find_exercise("deadlift axle", LISTED) == (None, None, ())
        assert AXLE not in rules.match_exercise("axle deadlfit", LISTED)[1]


@pytest.mark.parametrize(("said", "lift"), [
    ("axle deadlift", "Deadlift"), ("banded barbell squat", "Back Squat"), ("hindu push up", "Push-Up"),
    ("landmine lunge", "Walking Lunge"), ("cable leg curl", "Leg Curl"), ("towel pull up", "Pull-Up"),
    ("couch stretch", None), ("Lu raise", None),  # no listed lift in it
    ("deadlift hold on a leg press sled", None), ("deadlift to bench press", None),  # two
    # a lift that does not end the name is not what the name is of
    ("curl-up", None), ("chin tuck", None), ("bench hop", None), ("standing calf stretch", None), ("lateral bound", None),
    ("finger curl", None), ("seated tib curl", None),  # a word that lifts of other muscles end in
    ("leg swing", None),  # a word of one kind of equipment
    ("calf curl", None), ("tricep row", None),  # a muscle that lift does not work
    ("sots press with dumbbells", None)])  # a plain word of the chest or the shoulders
def test_its_muscles_are_those_of_the_one_listed_lift_its_name_holds(said, lift):
    assert rules.kind_of(said, LIFTS) == lift


def test_a_log_links_it_for_its_muscles_and_its_bests_stay_its_own(site):
    client, token, uid, _ = site
    ok(call(client, token, "log", items=[lifts("Deadlift", 100), lifts(AXLE, 140), lifts("Couch Stretch", 0)]))
    assert linked(uid) == {AXLE: "Deadlift", "Couch Stretch": None}
    every = {x["exercise"]: x for x in ok(services.get_progress(uid))["lifts"]}
    assert (every["Deadlift"]["best_estimated_max_kg"], every[AXLE]["best_estimated_max_kg"]) == (126.7, 177.3)  # Epley


def test_it_has_a_goal_a_page_of_figures_and_its_muscles_as_a_listed_lift_does(site):
    client, token, uid, _ = site
    ok(call(client, token, "log", items=[lifts(AXLE, 140), lifts("Couch Stretch", 0)]))
    goal = ok(call(client, token, "set_goal", kind="lift", exercise="deadlift axle", target_value=200, target_date="2027-03-08"))
    assert goal["goal"]["exercise"] == AXLE
    [own_page, muscles] = ok(call(client, token, "get_figures", show=["deadlift axle", "sets by muscle"]))["results"]
    assert "Best set ever: 8 reps at 140 kg on 17 Dec." in own_page["says"]
    assert "It counts for back, and at half for thighs, hips, arms and calves." in own_page["says"]
    assert any(line.startswith("1 set of Couch Stretch") and "no muscle listed" in line for line in muscles["says"])
    assert AXLE in call(client, token, "get_figures", show=["axle deadlfit"])["fix"]


@pytest.mark.parametrize("said", ["sleep", "waist", "water", "protein", "body weight"])
def test_a_word_for_another_thing_spotter_keeps_is_no_exercise(site, said):
    client, token, uid, _ = site
    assert own_ex.new_names(uid, [said]) == []
    assert "error" in call(client, token, "log", items=[lifts(said)]) and owned(uid) == []


@pytest.mark.parametrize("name", ["bech press", "Zorbinator Row", "squat"])
def test_no_refusal_says_that_spotter_lacks_it(name):
    for logging in (True, False):
        with rules.offering("details.own '{name}'"):
            out = rules.unknown_exercise(name, LISTED, logging=logging)
        assert "not on" not in out["message"] and "lack" not in out["message"] + out["fix"]


def test_a_wrong_one_is_joined_to_the_right_one_with_every_set(site):
    client, token, uid, _ = site
    for kg in (100, 105, 110):
        ok(call(client, token, "log", items=[lifts(AXLE, kg)]))
    before = sets_of(client, token, AXLE)
    ok(call(client, token, "log", items=[lifts(AXLE, 115, details={"own": {"name": AXLE, "is": "Deadlift"}})]))
    assert owned(uid) == [] and sets_of(client, token, AXLE) == 0 and sets_of(client, token, "Deadlift") > before
    ok(call(client, token, "log", items=[lifts("axle deadlift", 120)]))  # the name goes on reaching the lift it was joined to
    assert owned(uid) == []


@pytest.mark.parametrize("said", ["reverse curl on an easy bar", "reverse curls using the easy bar", "reverse curls w/ ez bar",
                                  "did some reverse curls on my ez bar"])
def test_the_small_words_of_a_sentence_make_no_new_lift(said):
    assert rules.find_exercise(said, LISTED, logging=True)[0] == "EZ Bar Reverse Curl"


def test_a_stretch_or_a_walk_of_their_own_with_no_weight_said_has_none(site):
    client, token, uid, _ = site
    ok(call(client, token, "log", items=[{"kind": "lifts", "parts": [
        {"movement": "couch stretch", "time_s": 120, "side": "left"}, {"movement": "dragon walk", "distance_m": 20}]}]))
    assert owned(uid) == ["couch stretch", "dragon walk"]
    out = call(client, token, "log", items=[{"kind": "lifts", "parts": [{"movement": "zorbo heave", "reps": 8}]}])
    assert "weight" in out["message"] and "zorbo heave" not in owned(uid)  # reps with no weight: it may have been left out


# ---------------------------------------------------------------- named first in a routine, a goal or as an activity

def saved(work) -> dict:
    out = work()
    assert "error" not in out, out
    return out


def test_a_routine_keeps_the_new_names_it_holds_and_a_refused_one_keeps_none(site):
    _, _, uid, _ = site
    lift = {"exercise": "couch stretch", "sets": 2, "time_s": 60}
    sent = {"name": "Legs", "lifts": [{"exercise": AXLE, "sets": 3, "reps": 5}, lift, {"exercise": "padel", "minutes": 60}]}
    bad = {**sent, "lifts": [*sent["lifts"], {"exercise": "bech presss", "sets": 3, "reps": 5}]}
    keep = lambda data: own_ex.keeping(uid, routines.named(data), lambda: services.save_routine(uid, data, "claude"))  # noqa: E731
    assert keep(bad)["error"] == "unknown_exercise" and owned(uid) == []
    out = saved(lambda: keep(sent))
    assert [x["exercise"] for x in out["routine"]["lifts"]] == [AXLE, "couch stretch", "padel"]
    with db.new_session() as s:
        held = {r.name: (r.kind, r.records, r.linked) for r in own(s, uid).rows.values()}
    assert held == {AXLE: ("lift", "reps", "Deadlift"), "couch stretch": ("lift", "time", None), "padel": ("cardio", None, None)}
    assert len(saved(lambda: keep(sent))["routine"]["lifts"]) == 3 and len(owned(uid)) == 3  # sent again: none twice


def test_one_name_said_two_ways_in_one_call_is_kept_once(site):
    client, token, uid, _ = site
    ok(call(client, token, "log", items=[lifts(AXLE), lifts("axle DL", 42)]))
    assert owned(uid) == [AXLE]


@pytest.mark.parametrize(("said", "new"), [
    ("padel", True), ("Zumba", True), ("wheelchair basketball", True), ("water polo", True),
    ("swiming", False), ("badmintn", False),  # misspelt
    ("morning run", False), ("dog walk", False), ("swim", False), ("easy spin class", False),  # which one decides its calories
    ("sleep", False), ("waist", False), ("water", False), ("steps", False), ("plank", False)])  # no activity
def test_a_new_activity_is_told_from_a_misspelt_a_listed_and_no_activity(site, said, new):
    _, _, uid, _ = site
    assert own_ex.new_names(uid, [said], "cardio") == ([said] if new else [])


def test_an_activity_of_their_own_has_its_minutes_and_nothing_is_said_of_calories(site):
    _, _, uid, _ = site
    log = lambda: services.log_cardio(uid, {"exercise": "padel", "minutes": 60}, "claude")  # noqa: E731
    out = saved(lambda: own_ex.keeping(uid, [("padel", "cardio", None)], log))
    assert out["estimate"] is None and out["entry"]["minutes"] == 60 and "alorie" not in out["summary"]
    assert out["note"].startswith("Say nothing of calories unless they ask.")
