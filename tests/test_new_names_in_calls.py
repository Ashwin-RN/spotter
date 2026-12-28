"""A lift or an activity named for the first time in a call of the connector (docs/exercises.md): kept from a log, a routine
and a goal alike, with nothing said of a list, and with nothing kept by a refused call. Synthetic data only; no network."""
import pytest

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
