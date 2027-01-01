"""What a person says of a set, a workout, a cardio entry or a climb beside its numbers, said in chat (figures-phase-2, 2e,
2l and 2m): read by the names of shapes.DETAILS, handed to the services as one dict of the name details, said back by
get_log and the day page, listed by guide; and a person's own word for a lift. What the services keep is
tests/test_details_kept.py's. Synthetic data only; no network."""

import copy
import json
import os
import re
import subprocess
import sys
from datetime import date
from zoneinfo import ZoneInfo

import pytest
from sqlalchemy import select

from app import agent_text, db, details, log_shape, pieces, reading, rules, services, shapes
from app.config import ROOT
from app.fitness_store import ActivityCardio, ActivityClimb, ActivitySession
from app.models import CallLog
from app.services import exercises_own
from tests import signed_in
from tests.test_day_climbs import climb
from tests.test_rebirth_activity_surfaces import call, listed, page_of
from tests.test_rebirth_memory import DAY, ok, site, switched  # noqa: F401 - fixtures
from tests.test_web import seam, web_client  # noqa: F401 - fixtures

TODAY = DAY.isoformat()
WHO = reading.Person(date(2026, 12, 22), ZoneInfo("Asia/Kolkata"), "kg", "km")
SQUAT = {"movement": "Back Squat", "weight_kg": 100, "reps": 5}
RUN = {"movement": "Outdoor Run", "minutes": 50}
LOGGED = {"lift_session": ("lifts", SQUAT), "cardio_entry": ("cardio", RUN)}  # the levels log takes, each with a part
STOPPED = rules.error("invalid_field", "The test's own stop.", "None.")


def sample(row):
    """A value the row takes, in every one of its ways."""
    if row.kept == shapes.AMOUNT:
        return 2
    return True if row.kept == shapes.FLAG else row.states[0].word if row.states else "blue Pegasus"


def routed(kind, *parts, **top):
    """The arguments a kind's own step is given, for a call of log as sent."""
    sent = {"kind": kind, "parts": [dict(p) for p in parts], **top}
    before = copy.deepcopy(sent)
    tidied = reading.tidy("log", sent)
    assert sent == before and tidied.problems == (), tidied.problems
    filled, wrong = reading.fill("log", tidied.arguments, WHO)
    assert wrong is None, wrong
    out = log_shape.route(filled)
    assert out.refusal is None, out.refusal
    return out.arguments


def refusal(kind, *parts, **top):
    tidied = reading.tidy("log", {"kind": kind, "parts": list(parts), **top})
    filled, wrong = reading.fill("log", tidied.arguments, WHO)
    return rules.combine(list(tidied.problems)) or wrong or log_shape.route(filled).refusal


@pytest.fixture
def handed(site, monkeypatch):
    """handed(function, **arguments): what the service of a published call is given: a log's data, or an edit's changes."""
    client, token, *_ = site
    seen = []

    def keep(_account, *given, **_more):
        seen.append(next(one for one in reversed(given) if isinstance(one, dict)))
        return dict(STOPPED)
    for name in ("log_lifts", "log_cardio", "edit_entry"):
        monkeypatch.setattr(services, name, keep)

    def sent(function, **arguments):
        seen.clear()
        out = call(client, token, function, **arguments)
        assert STOPPED["message"] in out["message"], out
        [given] = seen
        return given
    sent.refused = lambda function, **arguments: call(client, token, function, **arguments)
    return sent


# ---------------------------------------------------------------- said, and handed on

@pytest.mark.parametrize("name", list(shapes.detail_names("set")))
def test_a_part_takes_each_name_of_what_is_said_of_a_set(name):
    row, way = shapes.detail_names("set")[name]
    value = 8 if way else sample(row)
    kept, err = details.check("set", {name: value})
    assert err is None
    told, plain = routed("lifts", {**SQUAT, name: value}, SQUAT)["sets"]
    assert told == {**plain, "details": kept} and kept[row.name] is not None


@pytest.mark.parametrize("level, name", [(level, name) for level in LOGGED for name in shapes.detail_names(level)])
def test_details_takes_each_name_of_what_is_said_of_the_whole(level, name):
    kind, part = LOGGED[level]
    row, _ = shapes.detail_names(level)[name]
    kept, err = details.check(level, {name: sample(row)}, {"minutes": 50})
    assert err is None
    assert routed(kind, part, details={name: sample(row)}) == {**routed(kind, part), "details": kept}


def test_through_the_published_call_every_detail_reaches_the_service_and_none_said_leaves_none(handed):
    of_set = {row.name: sample(row) for row in shapes.details_of("set")}
    whole = {row.name: sample(row) for row in shapes.details_of("lift_session")}
    given = handed("log", kind="lifts", parts=[{**SQUAT, **of_set}, SQUAT], details=whole)
    assert given["details"] == details.check("lift_session", whole)[0]
    assert given["sets"][0]["details"] == details.check("set", of_set)[0] and "details" not in given["sets"][1]
    ran = {row.name: sample(row) for row in shapes.details_of("cardio_entry")}
    assert handed("log", kind="cardio", parts=[RUN], details=ran)["details"] == details.check("cardio_entry", ran)[0]
    for empty in ({}, {"reps_left": None, "warm_up": None, "technique": []}):
        assert handed("log", kind="lifts", parts=[{**SQUAT, **empty}]) == {
            "sets": [{"exercise": "Back Squat", "weight_kg": 100, "reps": 5}]}


def test_two_left_on_the_last_is_the_lasts_alone_and_all_paused_is_each_sets():
    sets = routed("lifts", SQUAT, SQUAT, {**SQUAT, "left in the tank": 2}, details={"technique": "paused"})["sets"]
    assert [x["details"] for x in sets] == [{"technique": ["paused"]}, {"technique": ["paused"]},
                                            {"reps_left": 2, "technique": ["paused"]}]
    out = refusal("lifts", SQUAT, SQUAT, details={"rir": 2})
    assert "any of the 2" in out["message"] and "reps_left" in out["fix"]  # which set is not said, so it is asked
    assert routed("lifts", SQUAT, rir=2)["sets"][0]["details"] == {"reps_left": 2}  # with 1 set it is that one


def test_a_false_is_said_and_both_sides_are_nothing_said(handed):
    [one] = handed("log", kind="lifts", parts=[{**SQUAT, "warm_up": False, "side": "both"}])["sets"]
    assert one["details"] == {"warm_up": False}


@pytest.mark.parametrize("sent, kept", [
    ({"rest": "3 min"}, {"rest_s": 180}), ({"rest": "90 seconds"}, {"rest_s": 90}), ({"left in the tank": "2 reps"}, {"reps_left": 2}),
    ({"rpe": "8.5 of 10"}, {"reps_left": 1.5}), ({"RIR": "1"}, {"reps_left": 1})])
def test_a_sets_amount_is_read_with_the_unit_said_beside_it(sent, kept):
    assert routed("lifts", {**SQUAT, **sent})["sets"][0]["details"] == kept


@pytest.mark.parametrize("kind, sent, kept", [
    ("lifts", {"length": "1 hour"}, {"minutes": 60}), ("lifts", {"effort": "7/10"}, {"effort": 7}),
    ("cardio", {"elevation": "300 m"}, {"climbed_m": 300}), ("cardio", {"elevation": "1000 feet"}, {"climbed_m": 304.8}),
    ("cardio", {"climbed_ft": 1000}, {"climbed_m": 304.8}), ("cardio", {"moving time": "45 min"}, {"moving_min": 45}),
    ("cardio", {"elevation": "1.2 km"}, {"climbed_m": 1200})])
def test_an_amount_of_the_whole_is_too(kind, sent, kept):
    part = {"lifts": SQUAT, "cardio": RUN}[kind]
    assert routed(kind, part, details=sent)["details"] == kept
    assert routed(kind, part, **sent)["details"] == kept  # and beside the kind, where it is no other field


@pytest.mark.parametrize("part, words", [
    ({"reps_left": 11}, ["parts[0]", "reps_left", "0 to 10"]), ({"rpe": 6}, ["rpe", "how many reps were left"]),
    ({"rir": 2, "rpe": 8}, ["one detail"]), ({"rest_s": "3 min"}, ["two units"]), ({"side": "top"}, ["left or right"]),
    ({"warm_up": "maybe"}, ["true or false"]), ({"reps_left": " "}, ["is empty"]), ({"reps_left": 11, "rest": 4000}, ["reps_left", "rest_s"])])
def test_what_does_not_read_is_refused_by_its_place_with_every_fault_at_once(part, words):
    out = refusal("lifts", {**SQUAT, **part})
    assert all(word in f"{out['message']} {out['fix']}" for word in words), out
    assert all(one["field"].startswith("parts[0]") for one in out["errors"])


def test_an_items_fault_names_the_item_and_an_unknown_name_is_refused_as_before(handed):
    out = handed.refused("log", items=[{"kind": "lifts", "parts": [SQUAT]},
                                       {"kind": "lifts", "parts": [{**SQUAT, "reps_left": 11}]}])
    assert "items[1]" in out["message"] and "0 to 10" in json.dumps(out)
    out = handed.refused("log", kind="lifts", parts=[{**SQUAT, "mood": "good"}])
    assert "'mood' is not a field of a part." in out["message"] and "technique" in out["fix"]
    out = handed.refused("log", kind="cardio", parts=[RUN], details={"moving_min": 55})
    assert "more than minutes, 50" in out["message"]


def test_no_word_of_a_label_is_in_the_call_log(handed):
    handed("log", kind="lifts", parts=[{**SQUAT, "technique": "qxsecret"}], details={"gear": ["qxsecret"]})
    handed("edit_entry", kind="cardio", entry_id=1, revision=1, details={"route": "qxsecret"})
    with db.new_session() as s:
        rows = [{c.name: getattr(row, c.name) for c in CallLog.__table__.columns}
                for row in s.scalars(select(CallLog).order_by(CallLog.id))][-2:]
    assert [row["function"] for row in rows] == ["log", "edit_entry"] and "qxsecret" not in json.dumps(rows, default=str)


def test_the_holds_own_minutes_and_a_workouts_length_are_two_things():
    plank = {"movement": "plank", "minutes": 1}
    given = routed("lifts", plank, plank, details={"minutes": 50})
    assert [x["time_s"] for x in given["sets"]] == [60, 60] and given["details"] == {"minutes": 50}
    assert "details" not in routed("lifts", {"movement": "plank"}, minutes=1)  # beside the kind it is the hold's, as before


# ---------------------------------------------------------------- when it was

def test_a_start_and_an_end_give_the_minutes_on_the_persons_own_clock():
    given = routed("lifts", SQUAT, date="yesterday", details={"start": "18:00", "end": "19:10"})
    assert (given["date"], given["occurred_at"], given["details"]) == (
        "2026-12-21", "2026-12-21T18:00:00+05:30", {"minutes": 70})
    past = routed("lifts", SQUAT, details={"start": "23:30", "end": "00:15", "effort": 8})
    assert past["details"] == {"effort": 8, "minutes": 45}  # after midnight is the next day
    earlier = routed("lifts", SQUAT, date="2026-12-20", details={"start": "2026-12-20T23:30", "end": "00:15"})
    assert earlier["details"] == {"minutes": 45}
    whole = routed("lifts", SQUAT, details={"occurred_at": "2026-12-22T06:00:00Z", "end": "2026-12-22T07:00:00Z"})
    assert whole["details"] == {"minutes": 60} and whole["occurred_at"] == "2026-12-22T06:00:00Z"
    assert "details" not in routed("lifts", SQUAT, details={"start": "18:00"})


@pytest.mark.parametrize("sent, words", [
    ({"end": "19:10"}, "needs the time it started"), ({"start": "18:00", "end": "19:10", "minutes": 50}, "do not agree"),
    ({"start": "2026-12-22T18:00", "end": "2026-12-22T17:00"}, "not after the start"), ({"start": "18:00", "end": "late"}, "two times"),
    ({"start": "01:00", "end": "23:00"}, "1 to 600")])
def test_an_end_that_gives_no_length_is_refused(sent, words):
    assert words in refusal("lifts", SQUAT, details=sent)["message"]


def test_the_start_reaches_the_service_as_cardios_does(handed):
    for kind, part in LOGGED.values():
        given = handed("log", kind=kind, parts=[part], details={"start": f"{TODAY}T07:30"})
        assert given["occurred_at"] == f"{TODAY}T07:30:00+00:00"


# ---------------------------------------------------------------- an edit

def test_an_edits_sets_say_which_set_each_is_and_what_is_said_of_it(handed):
    given = handed("edit_entry", kind="lifts", entry_id=1, revision=1, sets=[
        {"exercise": "Back Squat", "weight": 100, "reps": 5, "set_number": 3, "rir": 2},
        {"exercise": "Back Squat", "weight_kg": 90, "reps": 5, "details": {"technique": ["paused"], "reps_left": None}, "time_s": None},
        {"exercise": "Back Squat", "weight_kg": 80, "reps": 5, "warm_up": False}])
    assert given["sets"] == [
        {"exercise": "Back Squat", "weight_kg": 100, "reps": 5, "set_number": 3, "details": {"reps_left": 2}},
        {"exercise": "Back Squat", "weight_kg": 90, "reps": 5, "details": {"reps_left": None, "technique": ["paused"]}},
        {"exercise": "Back Squat", "weight_kg": 80, "reps": 5, "details": {"warm_up": False}}]
    plain = [{"exercise": "Back Squat", "weight_kg": 100.0, "reps": 5}]
    assert handed("edit_entry", kind="lifts", entry_id=1, revision=1, sets=plain) == {"sets": plain, "revision": 1}


def test_set_details_changes_what_was_said_and_sends_no_numbers(handed):
    given = handed("edit_entry", kind="lift_session", entry_id=1, revision=1, set_details=[
        {"movement": "bench", "set_number": 3, "RIR": 2}, {"exercise": "bench", "set_number": 2, "rest": "3 min", "side": None}])
    assert given == {"revision": 1, "set_details": [
        {"exercise": "bench", "set_number": 3, "details": {"reps_left": 2}},
        {"exercise": "bench", "set_number": 2, "details": {"side": None, "rest_s": 180}}]}
    out = handed.refused("edit_entry", kind="lifts", entry_id=1, revision=1, set_details=[
        {"exercise": "bench", "reps_left": 2}, {"exercise": "bench", "set_number": 2},
        {"exercise": "bench", "set_number": 1, "reps_left": 11}])
    assert [one["message"].split(":")[0] for one in out["errors"]] == [f"set_details[{n}]" for n in range(3)]
    out = handed.refused("edit_entry", kind="lifts", entry_id=1, revision=1, set_details=[
        {"set_number": 1, "reps_left": 2}, {"exercise": "bench", "set_number": 1, "mood": "good"}])
    assert "Set_details row 1: exercise is missing" in out["message"] and "'mood' is not a field of a set" in out["message"]


@pytest.mark.parametrize("kind, level", [("lifts", "lift_session"), ("cardio_entry", "cardio_entry"), ("climb", "climb")])
def test_an_edit_takes_what_is_said_of_the_whole_and_a_null_clears_it(handed, kind, level):
    said = {row.name: sample(row) for row in shapes.details_of(level)}
    kept = details.check(level, said)[0]
    assert handed("edit_entry", kind=kind, entry_id=1, revision=1, details=said) == {"revision": 1, "details": kept}
    assert handed("edit_entry", kind=kind, entry_id=1, revision=1, **said)["details"] == kept  # beside the kind too
    cleared = handed("edit_entry", kind=kind, entry_id=1, revision=1, details=dict.fromkeys(said))
    assert cleared["details"] == dict.fromkeys(said)


def test_a_client_that_sends_every_published_field_null_clears_nothing_that_was_said(handed, site):
    client, token, *_ = site
    fields = listed(client, token)["edit_entry"]["inputSchema"]["properties"]
    assert {"details", "set_details"} <= set(fields)
    given = handed("edit_entry", **{**dict.fromkeys(set(fields) - {"items"}), "kind": "lifts", "entry_id": 1, "revision": 1,
                                    "notes": "easy"})
    assert not {"details", "set_details", "sets"} & set(given), given


# ---------------------------------------------------------------- said back

OF_SETS = ({}, {"reps_left": 2, "technique": ["paused"]})


def put(model, entry_id, said, sets=()):
    """Details on a stored row and its sets, in the column, whoever writes them there."""
    with db.session_scope() as s:
        row = s.scalar(select(model).where(model.id == entry_id))
        row.details = details.dump(said)
        for x, of in zip(sorted(row.sets, key=lambda x: x.id) if sets else (), sets):
            x.details = details.dump(of)


def test_get_log_says_them_in_words_and_under_one_key_there_only_when_there_are_any(site):
    client, token, uid, _ = site
    lifted = ok(call(client, token, "log", kind="lifts", parts=[SQUAT, SQUAT]))["id"]
    ran = ok(call(client, token, "log", kind="cardio", parts=[{**RUN, "distance_km": 10}]))["id"]
    climb(uid, TODAY)
    before = ok(call(client, token, "get_log"))["days"][0]
    assert '"details"' not in json.dumps(before)
    climbed = before["climbs"][0]["id"]
    put(ActivitySession, lifted, {"effort": 7, "minutes": 50}, OF_SETS)
    put(ActivityCardio, ran, {"climbed_m": 304.8, "gear": ["blue Pegasus"]})
    put(ActivityClimb, climbed, {"climb": ["Moonlight"]})
    day = ok(call(client, token, "get_log"))["days"][0]
    [session], [run] = day["sessions"], day["cardio"]
    assert [x.get("details") for x in session["sets"]] == [None, {"reps_left": 2, "technique": ["paused"]}]
    assert "details" not in session["sets"][0] and session["details"] == {"effort": 7, "minutes": 50}
    assert run["details"] == {"climbed_m": 304.8, "gear": ["blue Pegasus"]}
    assert [c["details"] for c in day["climbs"]] == [{"climb": ["Moonlight"]}]
    assert day["summary"].startswith("Back Squat 100 kg × 5, 5 (2 reps left, paused). "
                                     "The workout: effort 7 of 10, 50 min. Outdoor Run")
    assert ", 305 m climbed, blue Pegasus." in day["summary"]
    ok(call(client, token, "update_settings", weight_unit="lb", distance_unit="mi"))
    assert "1,000 ft climbed" in ok(call(client, token, "get_log"))["days"][0]["summary"]

    page = page_of(client, f"/day/{TODAY}")
    lifts = signed_in.panel(page, "Lifts")
    assert signed_in.facts(signed_in.row(lifts, "Back Squat")) == {
        "Set 1": "220.45 lb × 5", "Set 2": "220.45 lb × 5, 2 reps left, paused"}
    for row, said in ((signed_in.row(lifts, "The whole workout"), "effort 7 of 10, 50 min"),
                      (signed_in.row(signed_in.panel(page, "Cardio"), "Outdoor Run"), "1,000 ft climbed, blue Pegasus"),
                      (signed_in.row(signed_in.panel(page, "Also logged"), "V scale climb"), "Moonlight")):
        assert [signed_in.text(p) for p in row.find_all("p", "entry-note")] == [said]
    assert not re.search(r'<input[^>]*name="(?:reps_left|effort|details)', page)  # shown, with no form


def test_the_words_of_sets_with_nothing_said_are_the_words_there_were():
    from app.services import lifts
    sets = [("Back Squat", 100, 5, None, None), ("Back Squat", 90, 6, None, None), ("Plank", 0, None, 60, None)]
    assert lifts.sets_text([(*x, {}) for x in sets]) == lifts.sets_text(sets) == (
        "Back Squat 100 kg × 5, 90 × 6 and Plank 60 s")
    warm = [("Bench Press", 60, 8, None, None, {"warm_up": True})] * 2 + [("Bench Press", 80, 8, None, None, {})] * 3
    assert lifts.sets_text([*warm, ("Plank", 0, None, 60, None, {})]) == (
        "Bench Press 60 kg × 8 (warm-up), 8 (warm-up), 80 × 8, 8, 8. Plank 60 s")


def test_several_in_one_call_are_answered_with_what_was_said(site):
    client, token, uid, _ = site
    lifted = ok(call(client, token, "log", kind="lifts", parts=[SQUAT, SQUAT]))
    put(ActivitySession, lifted["id"], {"effort": 7}, OF_SETS)
    gone = ok(services.delete_entry(uid, "lift_session", lifted["id"], "web"))["entry"]
    out = ok(call(client, token, "restore_entry", items=[
        {"kind": "lift_session", "entry_id": lifted["id"], "revision": gone["revision"]}]))
    assert out["results"][0]["summary"].endswith("(2 reps left, paused) on Thu 17 Dec. The workout: effort 7 of 10."), out


# ---------------------------------------------------------------- the person's own word for a lift (2l)

def test_a_persons_own_word_is_said_then_used_in_the_next_chat(site):
    client, token, uid, _ = site
    big = {"movement": "big press", "weight_kg": 100, "reps": 8}
    own = {"name": "big press", "is": "Leg Press"}
    out = ok(call(client, token, "log", kind="lifts", parts=[big], details={"own": own}))
    assert out["summary"].startswith("Big press is now your name for Leg Press.")
    assert [x["exercise"] for x in out["session"]["sets"]] == ["Leg Press"]
    again = ok(call(client, token, "log", kind="lifts", parts=[big]))
    assert [x["exercise"] for x in again["session"]["sets"]] == ["Leg Press"] * 2
    told_again = ok(call(client, token, "log", kind="lifts", parts=[big], details={"own": [own]}))
    assert "is now your name" not in told_again["summary"]
    assert exercises_own.own_lift_names(uid) == []  # a name for one that is there, and no exercise made


def test_a_word_goes_with_a_name_to_keep_and_through_items(site):
    client, token, uid, _ = site
    parts = [{"movement": "big press", "weight_kg": 100, "reps": 8}, {"movement": "Zorbo Sled", "weight_kg": 60, "reps": 5}]
    out = ok(call(client, token, "log", items=[{"kind": "lifts", "parts": parts, "details": {
        "own": [{"name": "big press", "is": "Leg Press"}, "Zorbo Sled"]}}]))
    said = out["results"][0]["summary"]
    assert "Big press is now your name for Leg Press." in said
    assert exercises_own.own_lift_names(uid) == ["Zorbo Sled"]


@pytest.mark.parametrize("own, words", [
    ({"name": "Bench Press", "is": "Leg Press"}, "Bench Press"), ({"name": "big press", "is": "Zorbo Wall"}, "Zorbo Wall"),
    ({"name": "big press"}, "needs name and is"), ({"name": "big press", "is": "Leg Press", "of": 1}, "needs name and is")])
def test_a_word_that_is_another_lifts_or_says_no_lift_is_refused_and_nothing_is_kept(site, own, words):
    client, token, uid, _ = site
    out = call(client, token, "log", kind="lifts", parts=[SQUAT], details={"own": own})
    assert "error" in out and words in out["message"] and out["field"] == "details.own", out
    assert ok(call(client, token, "get_log"))["days"][0]["sessions"] == []


def test_a_log_that_is_refused_keeps_no_word(site):
    client, token, uid, _ = site
    own = {"name": "big press", "is": "Leg Press"}
    out = call(client, token, "log", kind="lifts", details={"own": own},
               parts=[{"movement": "big press", "weight_kg": 100, "reps": 800}])
    assert "reps 800" in out["message"], out  # the word was read, and the set was what was wrong
    out = call(client, token, "log", kind="lifts", parts=[{"movement": "big press", "weight_kg": 100, "reps": 8}])
    assert [s["exercise"] for s in out["session"]["sets"]] == ["big press"]  # kept as their own, never the Leg Press refused


# ---------------------------------------------------------------- what it costs to read, and one place for the names

# In characters, before 2e and 2l: the list of functions as compact JSON, the first instructions, and guide's answer of a
# topic. Phase 3's rows may add 700 more to the first and 700 a topic of its own.
# The first instructions are 4,088 since an AI may estimate what a food or a pill holds, marked as an estimate.
TOOLS_BEFORE, INSTRUCTIONS_BEFORE = 302_501, 4_088
GUIDE_BEFORE = {"lifts": 3_883, "cardio": 3_042, "climb": 0}


def size(value) -> int:
    return len(json.dumps(value, separators=(",", ":"), ensure_ascii=False))


def test_the_functions_grow_by_at_most_14000_characters_and_the_instructions_by_none(site):
    client, token, *_ = site
    tools = [*listed(client, token).values()]  # every function in full: the list an app is given is a short one
    assert sum(map(size, tools)) - TOOLS_BEFORE <= 14_000  # the owner's limit of 2027-01-01
    assert len(agent_text.INSTRUCTIONS) == INSTRUCTIONS_BEFORE
    part = next(schema for name, schema in next(t for t in tools if t["name"] == "log")["inputSchema"]["$defs"].items()
                if "movement" in schema.get("properties", {}))
    assert {"reps_left", "warm_up"} == set(part["properties"]) & {row.name for row in shapes.details_of("set")}


@pytest.mark.parametrize("topic", GUIDE_BEFORE)
def test_guide_lists_every_row_of_a_kind_in_at_most_900_characters(site, topic):
    client, token, *_ = site
    answer = ok(call(client, token, "guide", topic=topic))
    answer.pop("summary", None)  # every answer's own
    assert size(answer) - GUIDE_BEFORE[topic] <= 900
    level = log_shape.level_of(topic)
    for row in shapes.details_of(level):
        words = answer["details"]["properties"][row.name]["description"]
        assert words.casefold().startswith(row.meaning.casefold())
        assert row.kept != shapes.AMOUNT or details.limits(row) in words
    if topic == "lifts":
        assert {row.name for row in shapes.details_of("set")} <= set(answer["parts"]["fields"])
        assert "Or rpe, 7 to 10." in answer["parts"]["fields"]["reps_left"]


def test_one_more_row_is_read_handed_on_and_listed_with_no_other_change():
    """A detail and a kind of label added to shapes.DETAILS before anything reads it: no second list of the names."""
    code = """
import json
from app import shapes
shapes.DETAILS += (
    shapes.Detail("tempo_s", ("set",), shapes.AMOUNT, "Tempo", "the seconds a rep took", "no tempo said", finds=("tempo",),
                  high=60, step=1, shows=(("s", 1),)),
    shapes.Detail("weather", ("lift_session", "cardio_entry"), shapes.LABEL, "Weather", "what the weather was", "none said"))
from app import agent_text, log_shape, mcp_server, reading
sent = {"kind": "lifts", "parts": [{"movement": "squat", "reps": 5, "tempo": "4 s"}], "weather": "rain"}
given = log_shape.route(reading.tidy("log", sent).arguments).arguments
assert given["sets"][0]["details"] == {"tempo_s": 4} and given["details"] == {"weather": ["rain"]}, given
for kind in ("lifts", "cardio"):
    assert "weather" in agent_text.guide_answer({"topic": kind}, None)["details"]["properties"]
assert "tempo_s" in mcp_server.part_said().model_fields and "tempo_s" in mcp_server.set_said().model_fields
"""
    done = subprocess.run([sys.executable, "-B", "-c", code], cwd=ROOT, capture_output=True, text=True,
                          env={**os.environ, "DATABASE_URL": "sqlite://", "PYTHONUTF8": "1"})
    assert done.returncode == 0, done.stderr[-2000:]


# ---------------------------------------------------------------- what Spotter keeps now

@pytest.mark.parametrize("asked", ["effort", "rpe", "rest between sets", "time of day", "elevation", "hold type", "grip type"])
def test_what_can_be_said_now_is_no_longer_named_as_not_kept(site, asked):
    client, token, *_ = site
    assert asked.replace(" ", "-") not in pieces.NOT_KEPT and asked not in pieces.NOT_KEPT_ALSO
    out = call(client, token, "get_figures", show=[asked])
    assert "keeps no" not in json.dumps(out) and "read_log" in out["fix"], out
