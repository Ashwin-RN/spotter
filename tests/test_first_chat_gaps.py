"""What the first real chat asked for and could not have (docs/contracts/first-chat.md, the note of 2026-12-28): a goal of reps
at a weight not lifted yet, a food's estimate that stays one when the assistant corrects it, and an exercise Spotter does not
have, which holds up nothing else that was said. Synthetic data only; no network; the clock is frozen."""
import pytest
from sqlalchemy import select

from app import agent_text, db, exercises, rules
from app.models import Exercise
from tests.test_rebirth_activity_surfaces import call
from tests.test_rebirth_memory import ok, site, switched  # noqa: F401 - fixtures
from tests.test_web import seam, web_client  # noqa: F401 - fixtures

NEW = "Zorbo Overhead Heave"


def owned(uid):
    with db.new_session() as s:
        return list(s.scalars(select(Exercise.name).where(
            Exercise.user_id == uid, Exercise.retired.is_(False)).order_by(Exercise.id)))


def lifts(name, kg=40, reps=8, **more):
    return {"kind": "lifts", "parts": [{"movement": name, "weight_kg": kg, "reps": reps}], **more}


def goal(client, token, **more):
    return call(client, token, "set_goal", **{"kind": "reps", "exercise": "Bench Press", "target_value": 2,
                                              "target_date": "2027-03-08", **more})


# ---------------------------------------------------------------- a goal as it is said

def test_a_goal_of_reps_at_a_weight_not_lifted_yet_starts_at_0(site):
    client, token, _, _ = site
    out = ok(goal(client, token, at_weight=95, weight_unit="kg"))
    assert (out["goal"]["start_value"], out["goal"]["target_value"], out["goal"]["at_weight_kg"]) == (0, 2, 95)
    assert out["progress"]["label"] == "Bench Press 2 reps at 95 kg" and out["progress"]["status"] != "reached"


def test_sets_under_the_goal_s_weight_leave_it_at_0_and_one_at_it_moves_it(site):
    client, token, _, _ = site
    ok(call(client, token, "log", items=[lifts("Bench Press", 80, 5)]))
    assert ok(goal(client, token, at_weight=95, weight_unit="kg"))["goal"]["start_value"] == 0
    ok(call(client, token, "log", items=[lifts("Bench Press", 95, 1)]))
    [held] = call(client, token, "get_goals")["goals"]
    assert held["latest"] == 1


def test_a_goal_of_reps_with_no_weight_waits_for_the_first_set_and_takes_0(site):
    client, token, _, _ = site
    waits = ok(goal(client, token, exercise="Pull-Up", target_value=5))           # a goal needs no first entry
    assert waits["goal"]["start_value"] is None
    assert waits["saved"].endswith("No start yet: it counts from the first set of Pull-Up.")
    assert ok(goal(client, token, exercise="Pull-Up", target_value=5, start_value=0))["goal"]["start_value"] == 0


def test_a_start_the_person_gives_is_used_and_no_other_kind_takes_0(site):
    client, token, _, _ = site
    assert ok(goal(client, token, at_weight=95, weight_unit="kg", start_value=1))["goal"]["start_value"] == 1
    assert "error" in goal(client, token, kind="lift", target_value=100, start_value=0)


# ---------------------------------------------------------------- an estimate stays one

BUTTER = {"kind": "food", "description": "butter", "details": {"kcal": 430, "estimated": True, "portion": "60 g"}}


def butter(client, token):
    ok(call(client, token, "log", items=[BUTTER]))
    [day] = call(client, token, "get_log")["days"]
    [entry] = [e for rows in day["food"]["meals"].values() for e in rows]
    return entry


def test_an_estimate_the_assistant_corrects_is_still_an_estimate(site):
    client, token, _, _ = site
    entry = butter(client, token)
    sent = {"kind": "food_entry", "entry_id": entry["id"], "kcal": 70, "portion": "10 g"}
    out = ok(call(client, token, "edit_entry", **sent, revision=entry["revision"], estimated=True))
    assert (out["after"]["kcal"], out["after"]["source"], out["after"]["estimated"]) == (70, "claude_estimate", True)
    assert "you_said" not in out["note"]


def test_a_number_the_person_states_becomes_their_own(site):
    client, token, _, _ = site
    entry = butter(client, token)
    out = ok(call(client, token, "edit_entry", kind="food_entry", entry_id=entry["id"], kcal=70, revision=entry["revision"]))
    assert (out["after"]["source"], out["after"]["estimated"]) == ("you_said", False)


def test_a_number_taken_as_theirs_goes_back_to_an_estimate(site):
    client, token, _, _ = site
    entry = butter(client, token)
    sent = {"kind": "food_entry", "entry_id": entry["id"], "kcal": 70, "protein_g": 0, "carbs_g": 0, "fat_g": 8}
    theirs = ok(call(client, token, "edit_entry", **sent, revision=entry["revision"]))["after"]
    assert (theirs["source"], theirs["macros_estimated"]) == ("you_said", False)
    out = ok(call(client, token, "edit_entry", **sent, revision=theirs["revision"], estimated=True))["after"]
    assert (out["kcal"], out["source"], out["estimated"], out["macros_estimated"]) == (70, "claude_estimate", True, True)


def test_a_correction_sent_in_details_is_read(site):
    client, token, _, _ = site
    entry = butter(client, token)
    out = ok(call(client, token, "edit_entry", kind="food_entry", entry_id=entry["id"], revision=entry["revision"],
                  details={"portion": "10 g", "kcal": 70, "estimated": True}))
    assert (out["after"]["kcal"], out["after"]["portion"], out["after"]["source"]) == (70, "10 g", "claude_estimate")


def test_estimated_goes_with_a_kcal(site):
    client, token, _, _ = site
    entry = butter(client, token)
    out = call(client, token, "edit_entry", kind="food_entry", entry_id=entry["id"], portion="10 g", estimated=True,
               revision=entry["revision"])
    assert out["error"] == "invalid_field" and "estimated was sent with no kcal" in out["message"]


# ---------------------------------------------------------------- a name Spotter does not have

def test_a_new_lift_holds_up_nothing_else_that_was_said(site):
    client, token, uid, _ = site
    out = ok(call(client, token, "log", items=[lifts("Bench Press"), lifts(NEW), BUTTER]))
    assert owned(uid) == [NEW]
    said = out["results"][1]["summary"]
    assert NEW in said and "Made" not in said and "own lift" not in said
    [day] = call(client, token, "get_log")["days"]
    assert {NEW, "Bench Press"} <= set(str(day).replace("'", '"').split('"'))
    again = ok(call(client, token, "log", items=[lifts(NEW.lower(), 42)]))
    assert owned(uid) == [NEW] and "Made" not in again["results"][0]["summary"]


def test_a_new_activity_is_kept_as_theirs(site):
    client, token, uid, _ = site
    out = call(client, token, "log", kind="cardio", parts=[{"movement": "Zorbo Glide", "minutes": 20}])
    assert "error" not in out and owned(uid) == ["Zorbo Glide"]


def test_a_refused_log_keeps_no_name(site):
    client, token, uid, _ = site
    out = call(client, token, "log", items=[lifts(NEW), lifts("paused bench")])
    assert "error" in out and owned(uid) == []


def test_a_kept_lift_joins_the_listed_one_the_person_says_it_is(site):
    client, token, uid, _ = site
    ok(call(client, token, "log", items=[lifts(NEW, 40)]))
    out = ok(call(client, token, "log", items=[lifts(NEW, 45, details={"own": {"name": NEW, "is": "Overhead Press"}})]))
    assert owned(uid) == [] and f"{NEW} is merged into Overhead Press" in out["results"][0]["summary"]
    assert NEW not in {name for name in str(call(client, token, "get_log")["days"]).split("'")}


LISTED = [e.name for e in exercises.MOVEMENTS]


@pytest.mark.parametrize("said", ["paused bench", "slow eccentric squat", "one-arm rows",  # how it was done
                                  "romainan deadlift", "bech press",  # a listed name misspelled
                                  "bike", "treadmill", "cable raise",  # less than a listed name says
                                  "squat", "Bench Press", "walk", "jogged", "", "x" * 80, None])
def test_a_name_that_is_or_may_be_a_listed_one_is_never_new(said):
    assert rules.new_name(said, LISTED) is None


@pytest.mark.parametrize("said", [NEW, "Lu raise", "kelso shrug on a bench"])
def test_a_name_of_no_listed_lift_is_new(said):
    assert rules.new_name(said, LISTED) == said


@pytest.mark.parametrize(("said", "lift"), [
    ("reverse barbell curl", "Barbell Reverse Curl"), ("ez bar reverse curl", "EZ Bar Reverse Curl"), ("jm press", "Barbell JM Press"),
    ("pistol squats", "Pistol Squat"), ("tib raises", "Tibialis Raise"), ("toes to bar", "Toes-to-Bar"),
    ("neutral grip pulldown", "Close-Grip Lat Pulldown"), ("zercher squat", "Barbell Zercher Squat")])
def test_the_lifts_the_list_lacked_are_found_as_people_say_them(said, lift):
    assert rules.find_exercise(said, LISTED, logging=True)[0] == lift


def test_a_reverse_curl_with_no_bar_named_is_logged(site):
    client, token, uid, _ = site
    out = ok(call(client, token, "log", items=[lifts("reverse curls", 20, 12)]))
    assert "Barbell Reverse Curl" in out["results"][0]["summary"] and owned(uid) == []


@pytest.mark.parametrize("said, name", (("easy bar reverse curls", "EZ Bar Reverse Curl"), ("easy bar curl", "EZ Bar Curl"),
                                        ("ez bar curl", "EZ Bar Curl"), ("easy curl", "EZ Bar Curl")))
def test_a_name_is_found_as_it_is_heard(said, name):
    assert rules.find_exercise(said, [m.name for m in exercises.MOVEMENTS])[0] == name
