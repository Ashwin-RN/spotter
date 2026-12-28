"""A lift or an activity named for the first time in a call of the connector (docs/exercises.md): kept from a log, a routine
and a goal alike, with nothing said of a list, and with nothing kept by a refused call. Synthetic data only; no network."""
import pytest

from app import exercises, services
from app.services import exercises_own
from tests.test_first_chat_gaps import call, lifts, ok, owned, site, switched  # noqa: F401 - fixtures

from .test_web import seam, web_client  # noqa: F401 - fixtures

LACKS = ("own lift", "own cardio", "list", "Made", "alorie")
PADEL = {"kind": "cardio", "parts": [{"movement": "padel", "minutes": 60}]}
ROUTINE = {"name": "Legs", "lifts": [{"exercise": "axle deadlift", "sets": 3, "reps": 5}, {"exercise": "padel", "minutes": 60}]}
GOAL = {"kind": "lift", "exercise": "axle deadlift", "target_value": 140, "start_value": 100, "target_date": "2027-06-30"}


def test_a_new_activity_is_kept_with_its_minutes_and_nothing_said_of_what_is_missing(site):
    client, token, uid, _ = site
    out = ok(call(client, token, "log", items=[lifts("Bench Press"), PADEL]))
    said = out["results"][1]["summary"]
    assert owned(uid) == ["padel"] and "padel" in said.lower() and not any(word in said for word in LACKS), said


@pytest.mark.parametrize("said", ["swiming", "morning run", "sleep"])
def test_an_activity_that_may_be_another_is_asked_about(site, said):
    client, token, uid, _ = site
    out = call(client, token, "log", kind="cardio", parts=[{"movement": said, "minutes": 20}])
    assert out["error"] == "unknown_exercise" and owned(uid) == []


@pytest.mark.parametrize(("function", "sent", "names"), [
    ("save_routine", ROUTINE, ["axle deadlift", "padel"]), ("set_goal", GOAL, ["axle deadlift"])])
def test_a_routine_and_a_goal_keep_a_new_name_as_a_log_does(site, function, sent, names):
    client, token, uid, _ = site
    out = ok(call(client, token, function, **sent))
    assert owned(uid) == names and not any(word in out["summary"] for word in LACKS if "summary" in out)


@pytest.mark.parametrize(("function", "sent"), [
    ("save_routine", {**ROUTINE, "lifts": [*ROUTINE["lifts"], {"exercise": "bech presss", "sets": 3, "reps": 5}]}),
    ("set_goal", {**GOAL, "target_date": "2020-01-01"}),
    ("log", {"kind": "cardio", "parts": [{"movement": "padel", "minutes": 9000}]})])
def test_a_refused_call_keeps_no_name(site, function, sent):
    client, token, uid, _ = site
    out = call(client, token, function, **sent)
    assert ("error" in out or "errors" in out) and owned(uid) == []


@pytest.mark.parametrize("said", ["jogg", "walkk", "swimm"])
def test_one_wrong_letter_in_a_short_word_is_a_misspelling_and_no_new_activity(site, said):
    client, token, uid, _ = site
    out = call(client, token, "log", kind="cardio", parts=[{"movement": said, "minutes": 20}])
    assert out["error"] == "unknown_exercise" and owned(uid) == []


@pytest.mark.parametrize("said", ["sqat", "bech"])
def test_one_wrong_letter_in_a_short_word_is_a_misspelling_and_no_new_lift(site, said):
    client, token, uid, _ = site
    out = call(client, token, "log", **lifts(said))
    assert out["error"] == "unknown_exercise" and owned(uid) == []


@pytest.mark.parametrize("said", ["boxing", "rucking", "yoga", "bowling"])
def test_a_short_name_that_is_near_no_listed_one_is_kept(site, said):
    client, token, uid, _ = site
    ok(call(client, token, "log", kind="cardio", parts=[{"movement": said, "minutes": 20}]))
    assert owned(uid) == [said]


@pytest.mark.parametrize(("said", "meant"), exercises.ACTIVITY_WORDS.items())
def test_where_a_plain_word_is_refused_the_first_name_offered_is_the_activity_it_means(site, said, meant):
    """A correction takes a name of the list (log alone reads a plain word), and says which one: a jog is no rowing."""
    client, token, _, _ = site
    held = ok(call(client, token, "log", kind="cardio", parts=[{"movement": "Hiking", "minutes": 20}]))
    out = call(client, token, "edit_entry", kind="cardio", entry_id=held["id"], revision=held["revision"], exercise=said)
    assert out["error"] == "unknown_exercise" and out["closest"][0] == meant, out


def test_what_is_logged_goes_by_the_person_s_own_lifts_whoever_was_read_before(site, make_user):
    """The muscles of a lift of their own are those of the lift it is a kind of, and never another person's of that name."""
    _, _, uid, _ = site
    other = make_user(subject="user_other").id
    for user, linked in ((uid, "Bench Press"), (other, "Back Squat")):
        ok(exercises_own.create(user, "Zorb Lift", linked_to=linked))
        ok(services.log_lifts(user, {"sets": [{"exercise": "Zorb Lift", "weight_kg": 50, "reps": 5}]}, "claude"))
    regions = {user: services.what_is_logged(user)["areas"][0]["names"].get("region") for user in (uid, other, uid)}
    assert regions == {uid: ["upper"], other: ["lower"]}
