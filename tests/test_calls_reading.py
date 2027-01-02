"""Fewer calls per job, package A1: app/reading.py, the one reader of what an assistant sent, and what app/rules.py
gained for it (contract stage-10-fewer-calls, sections 4, 7 and 11: T1 and T2).

T1: every row of section 4's table that a pure reader can answer; stones through log and through an import row; every
published kind, field and closed list is in the reader's tables, so one added later fails here until it is; a near
spelling is never read; a call that is already right comes back as it was; a bodyweight or band lift with no weight.
T2: days said in words, and each published date field.

Synthetic data only; no network; no clock: every day is passed in."""

import copy
import json
import re
from datetime import date, datetime, timedelta, timezone
from decimal import Decimal
from zoneinfo import ZoneInfo

import pytest

from app import exercises, fitness_store, log_shape, mcp_schemas, reading, rules
from app import shapes as day_shapes
from app.services import body, common, day_facts, entries, happened, imports, memory, own_works, subjects, taken, tracked
from app.services import fields as data_fields
from app.services.context_activity import CLIMB_FIELDS
from migrations import memory_v1
from tests.test_rebirth_activity_surfaces import call, listed
from tests.test_rebirth_memory import choose, notes, ok, site, switched  # noqa: F401 - fixtures
from tests.test_web import seam, web_client  # noqa: F401 - fixtures

TODAY = date(2026, 12, 22)  # a Tuesday
LIFTS = [name for name, _ in exercises.LIFTS]


def person(weight="kg", distance="km", today=TODAY, zone="Asia/Kolkata"):
    return reading.Person(today=today, zone=ZoneInfo(zone), weight_unit=weight, distance_unit=distance)


def tidied(sent, function="log"):
    """What tidy gives with nothing refused; the call as sent is never changed."""
    before = copy.deepcopy(sent)
    out = reading.tidy(function, sent)
    assert sent == before and out.problems == (), out
    return out.arguments


def refused(sent, function="log"):
    out = reading.tidy(function, sent)
    assert out.problems, out
    for problem in out.problems:
        assert {"error", "message", "fix", "field"} <= set(problem)
    return out


def note(**details):
    return {"kind": "context", "details": details}


def stored_about(sent, function="log") -> tuple[list, list]:
    """(the names a note is stored under, what is refused of them): the call as tidied, by the notes' own reader."""
    read, errors = tidied(sent, function), []
    held = read["details"] if function == "log" else read
    return memory._about(held, held.get("text"), errors), errors


def lift(*parts, **top):
    return {"kind": "lifts", "parts": list(parts), **top}


# ---------------------------------------------------------------- T1: a note

@pytest.mark.parametrize("sent, text, region", [
    ("left shoulder", "My left shoulder is sore", "shoulders"), ("shoulder (left)", "Sore on the LEFT.", "shoulders"),
    ("Shoulders", "They ache", "shoulders"), ("both knees", "Both knees click", "knee"),
    ("both knees", "The left knee clicks, the right one too", "knee"),
    ("left_shoulder", "left side only", "shoulders"), ("Right-Knee", "right knee", "knee"),
    ("left and right shoulders", "both shoulders", "shoulders"), ("lower_back", "stiff", "lower back"),
    ("quads", "tight", "quadriceps"), ("back", "stiff", "back")])
def test_a_body_region_reads_when_its_side_is_in_the_text(sent, text, region):
    for field in ("about", "body_region"):  # its name now, and the one it had
        assert stored_about(note(text=text, **{field: sent})) == ([f"part:{region}"], [])
        changed = {"kind": "context", "entry_id": 3, "revision": 1, "text": text, field: sent}
        assert stored_about(changed, "edit_entry") == ([f"part:{region}"], [])


@pytest.mark.parametrize("text", ["My shoulder is sore", "right shoulder", "It is leftover pain", None])
def test_a_side_that_no_text_keeps_is_refused(site, text):
    client, token, uid, _ = site
    choose(uid, True, True)
    said = {} if text is None else {"text": text}
    for field in ("about", "body_region"):  # its name now, and the one it had
        out = call(client, token, "log", kind="context", details={**said, field: "left shoulder", "lasts": "passing"})
        [problem] = [e for e in out.get("errors", [out]) if e["field"] != "text"]
        assert (problem["error"], problem["field"]) == ("invalid_field", field)
        assert problem["message"] == "about 'left shoulder' has a side that text does not say."
        assert problem["fix"] == "Put the side in text: about keeps the part of the body alone."
        assert notes(uid) == 0
        sided = {"kind": "context", "entry_id": 3, "revision": 1, **said, field: "left shoulder"}
        names, [again] = stored_about(sided, "edit_entry")
        assert again == problem and names == ["part:shoulders"]  # said once


@pytest.mark.parametrize("sent, stored", [
    ("shoulder and knee", "word:shoulder and knee"), ("arm", "part:arms"), ("leg", "part:legs"),
    ("upper body", "word:upper body"), ("elbow", "word:elbow"), ("hip", "part:hips"), ("upper back", "word:upper back")])
def test_a_place_that_is_no_one_region_is_kept_as_an_area_or_as_the_persons_own_word(sent, stored):
    for field in ("about", "body_region"):
        assert stored_about(note(text="It hurts", **{field: sent})) == ([stored], [])


def test_a_near_spelling_is_never_read_as_another_word():
    assert stored_about(note(text="sore", about="sholder")) == (["word:sholder"], [])  # kept as it was said
    for kind, field, sent in (("context", "subject", "trainin"), ("context", "kind", "constrain"),
                              ("food", "meal", "lunsh"), ("measurement", "kind", "waste"),
                              ("measurement", "mode", "incremental"), ("bodyweight", "action", "confrim")):
        assert reading.word(kind, field, sent) is None
        call = {"kind": kind, "details": {"entries": [{field: sent}]} if kind == "food" else {field: sent}}
        assert tidied(call) == call
    near_fields = {"kind": "context", "details": {"txt": "sore", "subjct": "body"}}
    assert tidied(near_fields) == near_fields
    assert tidied({"kind": "contxt", "notes": "x"}) == {"kind": "contxt", "notes": "x"}


def test_spotters_two_names_for_one_field_are_one():
    assert tidied(note(text="No deep lunges", note_kind="Constraint")) == note(text="No deep lunges", kind="limit")
    assert tidied({"kind": "context", "entry_id": 1, "revision": 2, "movement": "squat"}, "edit_entry")["exercise"] == \
        "squat"
    assert tidied(lift({"exercise": "bench", "weight_kg": 60, "reps": 5}, note="felt good")) == \
        lift({"movement": "bench", "weight_kg": 60, "reps": 5}, notes="felt good")
    for function in ("log", "edit_entry", "delete_entry", "restore_entry"):
        for word in ("note", "Note", "notes", "Context"):
            assert tidied({"kind": word}, function) == {"kind": "context"}


@pytest.mark.parametrize("sent, places", [
    (note(text="a", kind="fact", note_kind="constraint"), ("details.kind", "details.note_kind")),
    ({"kind": "context", "notes": "one", "details": {"text": "another"}}, ("notes", "details.text")),
    ({"kind": "context", "date": "2026-12-20", "details": {"text": "a", "date": "2026-12-21"}},
     ("date", "details.date")),
    ({"kind": "cardio", "avg_hr": 140, "parts": [{"movement": "Outdoor Run", "minutes": 30}],
      "details": {"avg_hr": 150}},
     ("avg_hr", "details.avg_hr")),
    (lift({"movement": "bench", "exercise": "squat", "reps": 5}), ("parts[0].movement", "parts[0].exercise"))])
def test_two_places_that_disagree_are_refused_with_both_named(sent, places):
    [problem] = refused(sent).problems
    assert all(place in problem["message"] for place in places), problem


def test_two_places_that_agree_are_one():
    assert tidied({"kind": "context", "notes": "one ", "details": {"text": "one"}}) == note(text="one")
    assert tidied(note(text="a", kind="fact", note_kind="Fact")) == note(text="a", kind="fact")
    assert tidied({"kind": "bodyweight", "kg": 80.0, "details": {"kg": "80"}}) == \
        {"kind": "bodyweight", "details": {"kg": "80"}}


def test_a_notes_text_in_notes_is_its_text_and_its_subject_is_never_made_up():
    got = tidied({"kind": "context", "notes": "The only weights I own are dumbbells."})
    assert got == note(text="The only weights I own are dumbbells.")
    assert [p["field"] for p in memory._sent(got, ())[1]] == ["about", "lasts"]
    assert tidied({"kind": "context", "entry_id": 4, "revision": 1, "notes": "New words"}, "edit_entry")["text"] == \
        "New words"
    life = note(subject="life", text="Slept well")
    assert tidied(life) == life and stored_about(life) == (["word:life"], [])
    assert [p["field"] for p in memory._sent(life, ())[1]] == ["lasts"]


# ---------------------------------------------------------------- T1: a known field in the wrong place

def test_a_known_field_goes_to_the_one_place_it_can_mean():
    assert tidied({"kind": "lifts", "movement": "bench", "weight_kg": 60, "reps": 5}) == \
        lift({"movement": "bench", "weight_kg": 60, "reps": 5})
    assert tidied(lift({"movement": "bench", "weight_kg": 60}, reps=5)) == \
        lift({"movement": "bench", "weight_kg": 60, "reps": 5})
    assert tidied(lift({"movement": "bench", "reps": 5, "date": "2026-12-20"})) == \
        lift({"movement": "bench", "reps": 5}, date="2026-12-20")
    assert tidied({"kind": "cardio", "avg_hr": 140, "details": {"minutes": 30, "movement": "Outdoor Run"}}) == \
        {"kind": "cardio", "parts": [{"minutes": 30, "movement": "Outdoor Run"}], "details": {"avg_hr": 140}}
    assert tidied({"kind": "bodyweight", "parts": [{"weight_kg": 80}]}) == {"kind": "bodyweight", "details": {"kg": 80}}
    assert tidied({"kind": "food", "description": "dal", "calories": 300, "meal": "Lunch"}) == \
        {"kind": "food", "details": {"entries": [{"description": "dal", "kcal": 300, "meal": "lunch"}]}}
    assert tidied({"kind": "waist", "value": "84 cm"}) == {"kind": "waist", "details": {"value": 84, "unit": "cm"}}
    assert tidied({"kind": "food", "entry_id": 9, "revision": 1, "details": {"calories": 250}}, "edit_entry") == \
        {"kind": "food", "entry_id": 9, "revision": 1, "kcal": 250}


def test_containers_sent_as_json_text_are_read_and_a_right_one_is_left_as_text():
    assert tidied({"kind": "context", "details": json.dumps({"text": "a", "note_kind": "fact"})}) == \
        note(text="a", kind="fact")
    right = {"kind": "context", "details": json.dumps({"text": "a", "kind": "fact"})}
    assert tidied(right) == right


@pytest.mark.parametrize("sent", [
    lift({"movement": "bench", "weight_kg": 60}, {"movement": "squat", "weight_kg": 80}, reps=5),
    lift({"movement": "bench", "reps": 5, "date": "2026-12-20"}, {"movement": "squat", "reps": 5}),
    lift({"movement": "bench", "reps": 5, "date": "2026-12-20"},
         {"movement": "squat", "reps": 5, "date": "2026-12-21"}),
    lift({"movement": "bench", "reps": 5}, {"movement": "bench", "reps": 4, "notes": "this one hurt"}),
    {"kind": "food", "kcal": 300, "details": {"entries": [{"description": "a"}, {"description": "b"}]}}])
def test_a_field_that_could_be_for_one_of_several_is_refused(sent):
    assert len(refused(sent).problems) == 1


def test_a_field_every_part_carries_alike_is_the_calls():
    on = {"date": "2026-12-20"}
    got = tidied(lift({"movement": "a", "reps": 5, **on}, {"movement": "b", "reps": 5, **on}))
    assert got == lift({"movement": "a", "reps": 5}, {"movement": "b", "reps": 5}, date="2026-12-20")


def test_an_edit_never_makes_a_set_list_of_a_loose_number():
    """edit_entry's sets replace every set, so one made of a loose field would take the others away."""
    sent = {"kind": "lifts", "entry_id": 5, "revision": 1, "reps": 8}
    out = reading.tidy("edit_entry", sent)
    assert "sets" not in out.arguments and out.arguments["reps"] == 8


def test_a_null_is_nothing_sent_and_is_never_moved_or_renamed():
    """edit_entry reads a null as a field to clear, so one under another name, or out of place, stays where it is."""
    for function, sent in (("edit_entry", {"kind": "context", "entry_id": 1, "notes": None, "state": "done"}),
                           ("log", {"kind": "context", "notes": None, "details": {"text": "a"}}),
                           ("log", lift({"movement": "a", "reps": 5, "date": None}, notes=None)),
                           ("log", {"kind": "bodyweight", "details": {"kg": 80, "lb": None}, "parts": None})):
        assert tidied(sent, function) == sent


def test_a_unit_spotter_does_not_know_is_never_replaced_by_the_persons_own():
    sent = tidied({"kind": "bodyweight", "weight": 60, "unit": "stonks"})
    assert reading.fill("log", sent, person())[0]["details"] == {"weight": 60}


def test_a_key_is_never_moved():
    """The wrapper reads the key from what was sent, so one moved to the top would look kept and hold nothing."""
    sent = {"kind": "bodyweight", "details": {"kg": 80, "key": "abcdefgh"}}
    assert tidied(sent) == sent


def test_a_thing_said_once_beside_a_list_that_has_none_of_it_is_every_rows():
    foods = [{"description": "a", "kcal": 1}, {"description": "b", "kcal": 2}]
    for sent in ({"kind": "food", "details": {"meal": "Lunch", "entries": foods}},
                 {"kind": "food", "meal": "lunch", "details": {"entries": [{**foods[0], "meal": "lunch"}, foods[1]]}}):
        assert tidied(sent) == {"kind": "food", "details": {"entries": [{**f, "meal": "lunch"} for f in foods]}}
    sets = [{"weight": 60, "reps": 5}, {"weight": 60, "reps": 4}]
    assert tidied({"kind": "lifts", "exercise": "bench", "exact": True, "sets": sets}) == \
        lift(*({**row, "movement": "bench", "exact": True} for row in sets))
    assert tidied({"kind": "lifts", "entry_id": 1, "revision": 1, "movement": "bench", "sets": sets}, "edit_entry") == \
        {"kind": "lifts", "entry_id": 1, "revision": 1, "sets": [{**row, "exercise": "bench"} for row in sets]}


@pytest.mark.parametrize("sent", [
    {"kind": "food", "meal": "lunch", "details": {"entries": [{"description": "a", "meal": "dinner"},
                                                             {"description": "b"}]}},
    {"kind": "lifts", "exercise": "bench", "sets": [{"exercise": "squat", "reps": 5}, {"reps": 5}]},
    lift({"movement": "bench", "reps": 5}, {"movement": "squat", "reps": 5}, exact=True)])
def test_a_shared_thing_that_a_row_says_otherwise_is_refused(sent):
    [problem] = refused(sent).problems
    assert problem["field"] in ("meal", "exercise", "exact")


def test_only_what_names_the_rows_is_shared():
    """Never a number: said once beside two rows, it could be for either."""
    for kind, table in reading.SHARED.items():
        assert set(table) <= reading.NO_LIST | set(reading.LISTS.get(kind, {})) and not set(table) & set(reading.UNITS)
        assert set(table) <= set(reading.LOG[kind].row) | set(reading.EDIT[kind].row)
    for field in ("reps", "weight", "weight_kg", "time_s", "distance_m", "set_number"):
        sent = lift({"movement": "a"}, {"movement": "a"}, **{field: 5})
        assert len(refused(sent).problems) == 1
    for field in ("kcal", "servings", "grams", "portion", "description", "saved_food_id", "estimated", "protein_g"):
        assert len(refused({"kind": "food", field: 5, "details": {"entries": [{}, {}]}}).problems) == 1


def test_a_weigh_ins_one_number_under_value_is_its_weight():
    for value, kept in ((81, {"weight": 81}), ("81 kg", {"kg": 81}), ("12 st 4 lb", {"lb": 172})):
        assert tidied({"kind": "bodyweight", "value": value}) == {"kind": "bodyweight", "details": kept}
    assert tidied({"kind": "bodyweight", "details": {"value": 180, "unit": "lb"}})["details"] == {"lb": 180}
    assert tidied({"kind": "bodyweight", "entry_id": 1, "value": "81 kg"}, "edit_entry")["kg"] == 81
    assert reading.fill("log", tidied({"kind": "bodyweight", "value": 81}), person("lb"))[0]["details"] == {"lb": 81}
    both = tidied({"kind": "bodyweight", "value": 81, "kg": 81})
    assert reading.fill("log", both, person()) == ({"kind": "bodyweight", "details": {"kg": 81}}, None)
    assert refused({"kind": "bodyweight", "value": "81 kg", "kg": 80})
    assert reading.fill("log", tidied({"kind": "bodyweight", "value": 81, "kg": 80}), person())[1]


# ---------------------------------------------------------------- T1: the names an answer gives

def test_a_field_is_read_by_the_name_an_answer_gives_it():
    life = {"effective_on": "yesterday", "note_kind": "fact", "subject": "life", "text": "a"}
    got = tidied({"kind": "context", "details": life})
    assert got == {"kind": "context", "date": "yesterday", "details": {"kind": "fact", "subject": "life", "text": "a"}}
    assert reading.fill("log", got, person())[0]["date"] == "2026-12-21"
    assert tidied({"kind": "context", "id": 4, "revision": 1, "effective_on": "2026-12-20"}, "edit_entry") == \
        {"kind": "context", "entry_id": 4, "revision": 1, "date": "2026-12-20"}
    assert tidied({"kind": "cardio", "activity": "Outdoor Run", "minutes": 30}) == \
        {"kind": "cardio", "parts": [{"movement": "Outdoor Run", "minutes": 30}]}
    sets = {"kind": "lifts", "entry_id": 1, "sets": [{"id": 5, "exercise": "a", "reps": 5}]}
    assert tidied(sets, "edit_entry") == sets  # a row's own id is not the entry's


def answered(site) -> dict:
    """{kind: every name an answer gives a field of an entry of it}: from one entry of each logged and read back, the
    published models, the stored climb and get_data's columns."""
    client, token, uid, _ = site
    choose(uid, True, True)
    notes = {"notes": "n"}
    logs = {"bodyweight": {"details": {"kg": 80}, **notes},  # first: a run has an estimate once there is a weigh-in
            "lifts": {"parts": [{"movement": "Back Squat", "weight_kg": 60, "reps": 5}], **notes},
            "cardio": {"parts": [{"movement": "Outdoor Run", "minutes": 30, "distance_km": 5}], **notes},
            "measurement": {"details": {"kind": "waist", "value": 84}, **notes},
            "food": {"details": {"entries": [{"description": "a", "kcal": 90}]}, **notes},
            "context": {"details": {"text": "a", "kind": "fact", "about": ["body"], "lasts": "until changed"}}}
    seen = {kind: set() for kind in reading.EDIT}
    held = {"lifts": "session", "cardio": "entry", "bodyweight": "weigh_in", "measurement": "measurement",
            "context": "note"}
    for kind, sent in logs.items():
        answer = ok(call(client, token, "log", kind=kind, **sent))
        entry = answer["entries"][0] if kind == "food" else answer[held[kind]]
        seen[kind] |= set(entry)
        for row in entry.get("sets", ()):
            seen[kind] |= set(row)
    [day] = ok(call(client, token, "get_log", days=1))["days"]
    foods = [row for rows in day["food"]["meals"].values() for row in rows]
    for kind, rows in (("lifts", day["sessions"]), ("cardio", day["cardio"]), ("bodyweight", day["readings"]),
                       ("measurement", day["measurements"]), ("food", foods)):
        assert rows
        seen[kind] |= {name for row in rows for name in row}
    models = {"lifts": (mcp_schemas.ActivityLogSession, mcp_schemas.SetOut), "cardio": (mcp_schemas.CardioEntryOut,),
              "bodyweight": (mcp_schemas.Reading,), "measurement": (mcp_schemas.MeasureEvent,),
              "food": (mcp_schemas.RevisedLogFoodEntry,), "context": (mcp_schemas.LooseNote,)}
    for kind, found in models.items():
        seen[kind] |= {name for model in found for name in model.model_fields}
    seen["climb"] |= {c.name for c in fitness_store.ActivityClimb.__table__.columns} - set(common.HIDDEN_COLUMNS)
    for area, kind in (("lift_sets", "lifts"), ("lift_sessions", "lifts"), ("cardio", "cardio"), ("food", "food"),
                       ("weigh_ins", "bodyweight"), ("measurements", "measurement")):
        found = data_fields.AREAS[area]  # less its last column, which counts the rows
        seen[kind] |= {field.name for field in found.fields if field.name != found.count_field}
    return seen


def test_every_name_an_answer_gives_a_field_is_read_or_is_named_as_an_answers_alone(site):
    """An answer's name for a field is what the next call is likely to use for it, so a new one is a pair in NAMES, a
    unit's name, or in ANSWERS_ONLY with its reason."""
    only = {name for names in reading.ANSWERS_ONLY.values() for name in names}
    assert sum(map(len, reading.ANSWERS_ONLY.values())) == len(only)
    seen = answered(site)
    wrong = []
    for kind, names in seen.items():
        calls = [reading._Call(function, kind, {}) for function in ("log", "edit_entry")
                 if kind in (reading.LOG if function == "log" else reading.EDIT)]
        for name in names - {"kind"}:
            takes = any(name in call.names.values() or reading.key(name) in {**call.names, **call.of_whole, **call.of_set}
                        or reading._NUMBER_NAMES.get(reading.key(name), ("",))[0] in {what for what, _ in call.measured}
                        for call in calls)
            if takes == (name in only or f"{kind}.{name}" in only):
                wrong.append((kind, name))
    assert not wrong
    given = {*set().union(*seen.values()), *(f"{kind}.{name}" for kind, names in seen.items() for name in names)}
    assert only <= given, only - given  # none that no answer gives
    assert memory.SENT_AS == {"effective_on": "date", "kind": "note_kind", "until": "lasts"}


# ---------------------------------------------------------------- T1: numbers and their units

@pytest.mark.parametrize("sent, kept", [
    ({"lbs": 100}, {"weight_lb": 100}), ({"weight_lbs": 100}, {"weight_lb": 100}), ({"kgs": 60}, {"weight_kg": 60}),
    ({"weight": 60, "unit": "kg"}, {"weight_kg": 60}), ({"weight": "60 kg"}, {"weight_kg": 60}),
    ({"weight": "135.5 Pounds"}, {"weight_lb": 135.5}), ({"weight_kg": "60kg"}, {"weight_kg": 60}),
    ({"weight_kg": 60, "unit": "kg"}, {"weight_kg": 60}), ({"weight": 60}, {"weight": 60}),
    ({"weight": "12 st 4 lb"}, {"weight_lb": 172}), ({"weight": "12 stone 4"}, {"weight_lb": 172}),
    ({"weight": "12 st"}, {"weight_lb": 168}), ({"weight": 12, "unit": "st"}, {"weight_lb": 168}),
    ({"weight": 12.5, "unit": "stone"}, {"weight_lb": 175}), ({"weight": "12.5 stone"}, {"weight_lb": 175}),
    ({"weight": "12 4", "unit": "st_lb"}, {"weight_lb": 172}), ({"time": "45 s"}, {"time_s": 45}),
    ({"duration": 2, "unit": "min"}, {"minutes": 2}), ({"distance": "40 m"}, {"distance_m": 40}),
    ({"distance_miles": 0.5}, {"distance_mi": 0.5})])
def test_a_unit_said_beside_a_number_or_in_its_name_is_read(sent, kept):
    assert tidied(lift({"movement": "x", **sent})) == lift({"movement": "x", **kept})


@pytest.mark.parametrize("sent", [
    {"weight": "12 4"}, {"weight": "12 st 15 lb"}, {"weight_kg": "12 st 4 lb"}, {"weight_lb": "12 st 4 lb"},
    {"weight_kg": "176 lb"}, {"weight": "heavy"}, {"weight": True}, {"weight_kg": 60, "unit": "lb"},
    {"weight": "60 kg", "unit": "lb"}, {"weight": "12 st", "unit": "lb"}])
def test_a_weight_that_disagrees_with_its_unit_is_refused_with_the_field_that_takes_it(sent):
    [problem] = refused(lift({"movement": "x", "reps": 5, **sent})).problems
    assert "weight, such as 12 st 4 lb" in problem["fix"], problem


@pytest.mark.parametrize("sent", [{"time": 30}, {"duration": 30}, {"distance": 40}, {"speed": 10}, {"amount": 3},
                                  {"qty": 3}, {"hr": 140}, {"weight": 60, "unit": "stonks"}])
def test_a_number_that_could_mean_two_things_stays_as_it_came(sent):
    """Left for log's own refusal. A bare distance on a lift is one: a carry is told in metres, whatever the setting."""
    call = lift({"movement": "x", **sent})
    assert tidied(call) == call
    assert log_shape.route(reading.fill("log", call, person())[0]).refusal is not None


@pytest.mark.parametrize("field", ["calories", "incline", "hr", "time", "duration"])
def test_a_cardio_field_that_can_mean_two_things_is_refused_as_today(field):
    sent = {"kind": "cardio", "parts": [{"movement": "Outdoor Run", "minutes": 30}], "details": {field: 10}}
    assert tidied(sent) == sent and log_shape.route(sent).refusal is not None


def test_calories_on_a_food_are_kcal():
    assert tidied({"kind": "food", "details": {"entries": [{"description": "a", "calories": 90}]}}) == \
        {"kind": "food", "details": {"entries": [{"description": "a", "kcal": 90}]}}


def test_a_unit_at_the_top_is_every_bare_numbers_of_its_kind():
    got = tidied(lift({"movement": "a", "weight": 100, "reps": 5}, {"movement": "b", "weight": 50, "reps": 5},
                      unit="lb"))
    assert got == lift({"movement": "a", "weight_lb": 100, "reps": 5}, {"movement": "b", "weight_lb": 50, "reps": 5})


def test_a_bare_number_is_in_the_persons_own_unit():
    one = lift({"movement": "squat", "weight": 100, "reps": 5})
    assert reading.fill("log", one, person("lb")) == (lift({"movement": "squat", "reps": 5, "weight_lb": 100}), None)
    assert reading.fill("log", one, person("kg"))[0]["parts"][0]["weight_kg"] == 100
    weigh = {"kind": "bodyweight", "details": {"weight": 80.4}}
    assert reading.fill("log", weigh, person())[0]["details"] == {"kg": 80.4}
    assert reading.fill("log", weigh, person("lb"))[0]["details"] == {"lb": 80.4}
    run = {"kind": "cardio", "parts": [{"movement": "Outdoor Run", "minutes": 30, "distance": 3}]}
    assert reading.fill("log", run, person(distance="mi"))[0]["parts"][0]["distance_mi"] == 3
    edits = [({"kind": "bodyweight", "weight": 80}, {"kind": "bodyweight", "lb": 80}),
             ({"kind": "cardio_entry", "distance": 3}, {"kind": "cardio_entry", "distance_mi": 3}),
             ({"kind": "cardio_entry", "distance": None}, {"kind": "cardio_entry", "distance_mi": None}),
             ({"kind": "lift_session", "sets": [{"exercise": "a", "weight": 5}]},
              {"kind": "lift_session", "sets": [{"exercise": "a", "weight_lb": 5}]})]
    for sent, kept in edits:
        assert reading.fill("edit_entry", sent, person("lb", "mi")) == (kept, None)


def test_a_bare_number_beside_another_of_the_same_thing_must_agree():
    both = lift({"movement": "a", "weight": 60, "weight_kg": 60, "reps": 5})
    assert reading.fill("log", both, person())[0] == lift({"movement": "a", "weight_kg": 60, "reps": 5})
    for twin in ({"weight_kg": 61}, {"weight_lb": 60}):
        _, refusal = reading.fill("log", lift({"movement": "a", "weight": 60, "reps": 5, **twin}), person())
        assert "parts[0].weight" in refusal["message"] and next(iter(twin)) in refusal["message"]


def kg_of_log(weight, **beside) -> float:
    details = tidied({"kind": "bodyweight", "details": {"weight": weight, **beside}})["details"]
    assert set(details) == {"lb"}
    return rules.converted(details["lb"], rules.OTHER_FIELDS["lb"][1])


def test_stones_through_log_and_through_an_import_row_are_the_same_kg():
    for stones in range(4, 40):
        for pounds in ("0", "4", "6.5", "13.9"):
            said = f"{stones} st {pounds} lb"
            row, errors = imports._from_stones({"kind": "bodyweight", "weight": said}, "st_lb", False)
            assert errors == []
            kept, errors = imports._check_bodyweight(row, imports.STONE_UNITS["st_lb"])
            assert errors == [] and kg_of_log(said) == kept["kg"]
            assert tidied({"kind": "bodyweight", "details": {"weight": said}})["details"]["lb"] == row["weight"]
    assert kg_of_log("12 st 4 lb") == kg_of_log("12 4", unit="st_lb") == 172 * rules.OTHER_FIELDS["lb"][1]
    assert body.check_weight({"lb": 172})[1] is None


def test_there_is_one_reader_of_stones_and_the_import_keeps_its_answers():
    assert imports.read_stones is rules.read_stones and imports.STONES_AND_POUNDS is rules.STONES_AND_POUNDS
    assert imports.STONE is rules.STONE and imports.STONE_UNITS is rules.STONE_UNITS
    assert imports.WHOLE_STONES is rules.WHOLE_STONES
    assert imports.read_stones("12 4") == (172, None) and imports.read_stones(12) == (168, None)
    assert imports.read_stones(12.4)[1] is not None  # log reads 12.4 with unit st as 173.6 lb: a unit was said there
    assert tidied({"kind": "bodyweight", "details": {"weight": 12.4, "unit": "st"}})["details"] == {"lb": 173.6}


# ---------------------------------------------------------------- T1: the tables hold every kind, field and list

def test_every_published_field_of_every_kind_is_in_the_tables(site):
    client, token, _, _ = site
    parts = set(mcp_schemas.NumberedPartIn.model_fields)
    shapes = reading.LOG
    assert set(shapes) == {*log_shape.KINDS, "climb", "day", "event", "number", "taken", "thing", "exercise", "context"}
    for kind in log_shape.PART_MAP:
        takes = set(log_shape.PART_TAKES[kind]) | {n for n in reading.BARE if n in shapes[kind].row}
        assert set(shapes[kind].row) == takes | ({"set_number"} if kind == "lifts" else set())
        assert set(shapes[kind].row) - set(reading.BARE) <= parts
    for kind in log_shape.KINDS:
        assert set(shapes[kind].details) == set(log_shape.folded_details(kind)), kind
        assert set(shapes[kind].top) == set(log_shape.LOG_FIELDS) - {"parts", "details"} | (
            {"parts"} if kind in log_shape.PART_MAP else set())
    noted = mcp_schemas.with_entry_notes(mcp_schemas.LogFoodIn).model_fields["entries"].annotation.__args__[0]
    assert set(shapes["food"].row) == set(noted.model_fields)
    note_shape = shapes["context"]
    assert set(note_shape.details) | set(note_shape.top) - {"key"} == {*memory.SAVE_FIELDS, *memory.STILL_READ}

    published = set(listed(client, token)["edit_entry"]["inputSchema"]["properties"]) | {"weight", "distance"}
    asked = {"kind", "entry_id", "revision", "key"}
    edit = reading.EDIT
    assert {f for shape in edit.values() for f in shape.top} == published - {"items"}
    for kind, shape in edit.items():
        if kind == "context":
            fields = {*memory.EDIT_FIELDS, *memory.STILL_READ}
        elif kind == "climb":
            fields = {*CLIMB_FIELDS, "notes"}
        elif kind == "day":
            fields = set(day_facts.CAN_CHANGE)
        elif kind in happened.KINDS:
            fields = set(happened.CHANGES[kind].fields)
        elif kind == taken.KIND:
            fields = set(taken.CAN_CHANGE) - set(shape.details) | {"details"}
        elif kind == tracked.KIND:
            fields = {"details"}
            assert set(shape.details) == {*tracked.CAN_CHANGE, *tracked.BESIDE}
        elif kind == own_works.KIND:
            fields = {"details"}
            assert set(shape.details) == set(own_works.CAN_CHANGE)
        else:
            table = log_shape.TABLE_WORDS[kind]
            fields = {*entries.EDITABLE[table], "notes", *(o for _, o in entries.IN_OTHER_UNITS.get(table, ()))}
            fields |= {"food": {"estimated"}, "measurement": {"unit"}}.get(kind, set())  # whose number it is, and inches
            fields = fields - set(shape.details) | ({"details"} if shape.details else set())  # what a food holds
        assert set(shape.top) - set(reading.BARE) == fields | asked, kind
    assert set(edit["lifts"].row) - set(reading.BARE) == {*mcp_schemas.SetIn.model_fields, "set_number"}


def test_every_field_is_a_closed_list_or_named_as_none():
    both = set()  # a name with a closed list for one kind and none for another
    for shapes in (reading.LOG, reading.EDIT):
        for kind, shape in shapes.items():
            for field in {*shape.top, *shape.details, *shape.row} - {"kind"}:
                listed_here, named = field in reading.LISTS.get(kind, {}), field in reading.NO_LIST
                assert listed_here or named, (kind, field)
                if listed_here and named:
                    both.add((kind, field))
    assert both == {("day", "about"), ("event", "about"), ("number", "about")}  # a note's about takes any word


def test_the_lists_hold_every_word_the_services_take():
    held = {("context", "kind"): memory.KINDS, ("context", "note_kind"): memory.KINDS,
            ("context", "subject"): memory_v1.SUBJECTS, ("context", "lasts"): (memory.CHANGED, memory.PASSING),
            ("context", "state"): ("active", *memory.ENDS), ("food", "meal"): rules.MEALS,
            ("measurement", "kind"): rules.MEASUREMENTS, ("measurement", "mode"): ("total", "increment"),
            ("measurement", "unit"): {"in", *(unit for unit, *_ in rules.MEASUREMENTS.values())},
            ("bodyweight", "mode"): ("reading",), ("bodyweight", "action"): ("confirm", "cancel"),
            ("lifts", "action"): ("confirm", "cancel"),
            ("bodyweight", "intent"): ("unclear", "bodyweight"),
            ("day", "about"): [kind.name for kind in day_shapes.of("day")],
            ("day", "state"): [state.word for kind in day_shapes.of("day") for state in kind.states],
            ("event", "about"): [kind.name for kind in day_shapes.of("event")],
            ("number", "about"): [kind.name for kind in day_shapes.of("number")], ("number", "moment"): day_shapes.MOMENTS,
            ("number", "unit"): ("kg", "lb", "st", "s", "min", "h", "m", "km", "mi"), ("thing", "unit"): ("g",)}
    assert {(k, f) for k, fields in reading.LISTS.items() for f in fields} == set(held)
    for (kind, field), words in held.items():
        assert set(reading.LISTS[kind][field].values()) == set(words)
        for said in words:
            for way in (said, said.upper(), said.replace("_", " "), said.replace(" ", "_"), said.replace(" ", "-"),
                        f" ({said}) "):
                assert reading.word(kind, field, way) == said
    assert set(memory.KINDS) == {"limit", "aim", "trying", "fact"}
    for said, now in zip(memory_v1.KINDS, ("fact", "limit", "fact", "aim"), strict=True):  # the names of before
        assert reading.word("context", "kind", said) == reading.word("context", "note_kind", said) == now
    parts = {**{region: region for region in subjects.REGIONS}, **reading._REGION_WORDS, "back": "back"}  # back: its area
    for said, region in parts.items():  # of a part of the body, the list of what is known is subjects'
        for way in (said, said.upper(), said.replace(" ", "_"), said.replace(" ", "-"), f" ({said}) "):
            assert subjects.stored(way) == [f"part:{region}"], way
    for said, measure in log_shape.MEASURE_WORDS.items():
        assert reading.word("measurement", "kind", said) == measure
    for nothing in (None, "", "  ", 5, ["knee"], "left shoulder"):
        assert reading.word("context", "subject", nothing) is None
    assert reading.word("food", "no such field", "lunch") is None and reading.word("nothing", "meal", "lunch") is None


def test_no_name_or_word_means_two_things():
    for shapes in (reading.LOG, reading.EDIT):
        for kind, shape in shapes.items():
            fields = {*shape.top, *shape.details, *shape.row}
            assert len({reading.key(f) for f in fields}) == len(fields)
            for group in reading.NAMES[kind]:
                assert len(fields & set(group) - ({"kind"} if shapes is reading.EDIT else set())) <= 1, (kind, group)


def test_a_kind_word_reads_the_same_way_in_the_four_functions():
    for function in ("edit_entry", "delete_entry", "restore_entry"):
        for table in (*entries.EDITABLE, "climb"):
            for way in (table, table.replace("_", " ").title(), table.replace("_", "-")):
                assert tidied({"kind": way, "entry_id": 1}, function) == {"kind": table, "entry_id": 1}
        for word in log_shape.KINDS:  # taken as they are
            assert tidied({"kind": word}, function) == {"kind": word}
        for word in ("workout", "meal", "climbing shoes", "fact", 5, None):  # a routine or a saved meal could be meant
            assert tidied({"kind": word}, function) == {"kind": word}
    for word in log_shape.KIND_WORDS:
        assert tidied({"kind": word}) == {"kind": word}
    assert tidied({"kind": "Saved Food"}, "delete_entry") == {"kind": "saved_food"}


RIGHT = [
    lift({"movement": "bench", "weight_kg": 60, "reps": 5}, {"movement": "press", "weight_kg": 30, "reps": 10}),
    lift({"movement": "Plank", "time_s": 60}, date="2026-12-21", notes="n", key="abcdefgh", allow_repeat=False,
         details={"new_session": True, "own": ["x"]}),
    lift({"movement": "a", "weight_lb": "100", "reps": 5, "set_number": 2, "exact": True}, details={"session_id": 4}),
    {"kind": "cardio", "parts": [{"movement": "walk", "minutes": 30}]},
    {"kind": "cardio", "parts": [{"movement": "Outdoor Run", "time_s": 1800, "distance_mi": 3}],
     "details": {"avg_hr": 140, "occurred_at": "2026-12-22T07:00:00+05:30"}},
    {"kind": "bodyweight", "details": {"action": "confirm", "proposal": "t"}, "key": "abcdefgh"},
    {"kind": "bodyweight", "details": {"kg": "80.40", "mode": "reading"}, "parts": None},
    {"kind": "measurement", "details": {"kind": "waist", "value": 33, "unit": "in"}},
    {"kind": "sleep", "details": {"value": 7}}, {"kind": "run"},
    {"kind": "food", "details": {"entries": [{"description": "eggs", "portion": "2"}]}},
    {"kind": "food", "details": {"entries": [{"saved_food_id": 1, "servings": 2, "notes": "a"},
                                             {"description": "b", "kcal": 5, "meal": "lunch"}]}, "notes": "b"},
    note(text="My left knee", kind="limit", subject="training", body_region="knee", until="2027-01-01"),
    note(text="My left knee", kind="limit", about=["Back Squat", "knee"], lasts="2027-01-01"),
    {}, {"kind": None}, {"kind": "context", "details": None}, {"kind": "food", "details": "not json"},
    {"kind": "lifts", "parts": ["bench 60"]}, {"kind": "lifts", "sets": 3, "parts": []}]


def test_a_call_that_is_already_right_or_cannot_be_read_comes_back_as_it_was():
    for sent in RIGHT:
        assert tidied(sent) == sent
    edit = {"kind": "food_entry", "entry_id": 12, "revision": 1, "kcal": 250, "portion": None}
    assert tidied(edit, "edit_entry") == edit
    for function in ("get_log", "save_food", "set_goal", "import_entries"):
        for sent in ({"kind": "Note", "lbs": 5}, {"date": "today"}):
            assert reading.tidy(function, sent) == reading.Tidied(sent, ())


def test_tidy_twice_is_tidy_once_and_nothing_raises():
    values = [None, "", "left", 5, True, [], {}, [{}], [{"reps": 5}], [5], {"kind": "x"}, "[1", '{"a": 1}',
              float("nan"), 10 ** 400, "9" * 400 + " kg", "1 " * 50]
    names = sorted({f for shape in (*reading.LOG.values(), *reading.EDIT.values())
                    for f in (*shape.top, *shape.details, *shape.row)}
                   | {"unit", "sets", "entries", "details", "items"})
    for function in ("log", "edit_entry", "restore_entry"):
        for kind in (*reading.LOG, "climb", "note", 7):
            for name in names:
                for value in values:
                    once = reading.tidy(function, {"kind": kind, name: value}).arguments
                    assert reading.tidy(function, once).arguments == once or value != value
                    reading.fill(function, once, person())


def test_items_are_read_one_by_one_and_a_refusal_names_its_item():
    good = {"kind": "bodyweight", "details": {"weight": "12 st"}}
    wrong = {"kind": "context", "notes": "one", "details": {"text": "two"}}  # one thing in two places, with two values
    out = reading.tidy("log", {"items": [good, wrong, "no object"], "key": "abcdefgh"})
    assert out.arguments["items"][0] == {"kind": "bodyweight", "details": {"lb": 168}}
    assert out.arguments["items"][2] == "no object"
    [problem] = out.problems
    assert problem["item"] == 1 and problem["field"].startswith("items[1].")
    filled, refusal = reading.fill("log", {"items": [{"kind": "food", "date": "yesterday"}]}, person())
    assert refusal is None and filled == {"items": [{"kind": "food", "date": "2026-12-21"}]}
    _, refusal = reading.fill("log", {"items": [{"kind": "food"}, {"kind": "food", "date": "12/11"}]}, person())
    assert refusal["item"] == 1


# ---------------------------------------------------------------- T1: calls two assistants really sent

@pytest.mark.parametrize("sent, kept", [
    ({"kind": "context", "text": "My left knee plays up on stairs, so no deep lunges.", "note_kind": "constraint",
      "subject": "training"},
     note(text="My left knee plays up on stairs, so no deep lunges.", kind="limit", subject="training")),
    (note(subject="training", note_kind="constraint", text="Dumbbells are all I have."),
     note(subject="training", kind="limit", text="Dumbbells are all I have.")),
    ({"kind": "context", "date": "2026-12-22", **{"details": {"subject": "life", "note_kind": "fact", "text": "a"}}},
     {"kind": "context", "date": "2026-12-22", "details": {"subject": "life", "kind": "fact", "text": "a"}}),
    ({"kind": "lift_session", "sets": [{"exercise": "bench", "weight_kg": 60, "reps": 5},
                                       {"exercise": "press", "weight_kg": 30, "reps": 10}]},
     {"kind": "lift_session", "parts": [{"movement": "bench", "weight_kg": 60, "reps": 5},
                                        {"movement": "press", "weight_kg": 30, "reps": 10}]})])
def test_real_calls_read_into_logs_one_shape(sent, kept):
    assert tidied(sent) == kept and reading.fill("log", kept, person()) == (kept, None)


# ---------------------------------------------------------------- T1: a lift with no weight sent

def checked(name, no_load=True, **row):
    measures = rules.measures_of(name)
    numbers = {"time_s": 30} if "time" in measures else {"reps": 8}
    if "distance" in measures:
        numbers["distance_m"] = 20
    return rules.check_session(None, [{"exercise": name, **numbers, **row}], names=[*LIFTS, "Ring Thing", "My Lift"],
                               today=TODAY, logging=True, no_load=no_load)


def test_a_bodyweight_or_band_lift_with_no_weight_is_0_and_no_other_is():
    zero = [m.name for m in exercises.MOVEMENTS if m.kind == "lift" and m.load_type in ("bodyweight", "band")
            and m.key not in rules.HELP_LIFTS]
    assert len(zero) > 30
    for name in LIFTS:
        _, sets, err = checked(name, exact=True)
        if name in zero:
            assert err is None and sets[0]["weight_kg"] == 0, name
        else:
            assert err["error"] == "missing_field", name
    assert checked("Pull-Up", no_load=False)[2]["error"] == "missing_field"  # only where it is asked for
    assert checked("Pull-Up", weight_kg=10)[1][0]["weight_kg"] == 10


def test_a_name_that_says_there_was_a_weight_needs_it():
    for name in ("weighted pull-up", "Weighted Dip", "weighted plank"):
        assert rules.check_session(None, [{"exercise": name, "reps": 8, "time_s": None}], LIFTS, TODAY, logging=True,
                                   no_load=True)[2]["errors"][0]["error"] == "missing_field"


def test_an_own_exercise_goes_by_the_lift_it_is_a_kind_of():
    def own(linked):
        return rules.Own(1, {"My Lift": rules.OwnExercise(7, "My Lift", "lift", "reps", linked, False)})
    for linked, zero in (("Pull-Up", True), ("Assisted Pull-Up", False), ("Back Squat", False), (None, False)):
        with rules.owning(own(linked)):
            _, sets, err = checked("My Lift")
            assert (err is None) is zero, linked


# ---------------------------------------------------------------- T2: days said in words

def test_days_said_in_words():
    new_year = date(2027, 1, 2)
    assert rules.said_date("today", new_year) == new_year
    assert rules.said_date(" Yesterday ", new_year) == date(2027, 1, 1)
    assert rules.said_date("3 days ago", new_year) == date(2026, 12, 30)
    assert rules.said_date("1 day ago", date(2028, 3, 1)) == rules.said_date("yesterday", date(2028, 3, 1)) == \
        date(2028, 2, 29)
    for back in range(7):  # today each weekday in turn
        today = TODAY + timedelta(days=back)
        for n, name in enumerate(rules.WEEKDAYS):
            got = rules.said_date(name.title(), today)
            if n == today.weekday():
                assert got is None
            else:
                assert got.weekday() == n and 1 <= (today - got).days <= 6
    for unread in ("last Monday", "next friday", "12/11", "tomorrow", "2026-12-20", "", None, 3, "-1 days ago", "mondy",
                   "99999 days ago", "days ago", date(2026, 1, 1)):
        assert rules.said_date(unread, TODAY) is None
    assert rules.said_date("9999 days ago", date(20, 1, 1)) is None  # before any date there is


def test_the_day_is_the_persons_where_it_is_not_the_utc_day():
    at = datetime(2026, 12, 21, 20, 0, tzinfo=timezone.utc)  # Tuesday 01:30 in Kolkata, Monday 12:00 in Los Angeles
    for zone, on in (("Asia/Kolkata", "2026-12-21"), ("America/Los_Angeles", "2026-12-20")):
        who = person(today=at.astimezone(ZoneInfo(zone)).date(), zone=zone)
        assert reading.fill("log", {"kind": "food", "date": "yesterday"}, who)[0]["date"] == on


@pytest.mark.parametrize("said", ["Tuesday", "last Monday", "12/11", "2026-02-30", "next week"])
def test_a_day_that_does_not_read_is_refused_with_todays(said):
    for function, sent in (("log", {"kind": "food", "date": said}), ("log", {"kind": "context", "date": said}),
                           ("get_log", {"date": said}), ("get_data", {"queries": [{"area": "food", "to_date": said}]})):
        _, refusal = reading.fill(function, sent, person())
        assert refusal["error"] == "invalid_date" and "Tuesday 2026-12-22" in refusal["fix"]


def test_a_missing_day_is_never_made_up():
    for sent in ({"kind": "context", "details": {"text": "a"}}, {"kind": "context", "date": None}, {"kind": "food"},
                 {"kind": "food", "date": " "}):
        assert reading.fill("log", sent, person()) == (sent, None)
    ahead = {"kind": "context", "details": {"until": "today", "for_date": "Friday", "weight": 5}}
    assert reading.fill("log", ahead, person()) == (ahead, None)  # a day to come, and a note takes nothing else


def day_fields(schema, at="", defs=None):
    """Each published date field, by its path: text whose words or whose name say a day."""
    defs = defs or schema.get("$defs", {})
    for option in (schema, *schema.get("anyOf", ())):
        option = defs[option["$ref"].rsplit("/", 1)[1]] if "$ref" in option else option
        for name, field in option.get("properties", {}).items():
            path = f"{at}{name}"
            words = field.get("description", "")
            if "YYYY-MM-DD" in words or re.search(r"(^|_)(date|day|on|until|start|end)$", name):
                yield path
            yield from day_fields({k: v for k, v in field.items()}, f"{path}.", defs)
        if "items" in option:
            yield from day_fields(option["items"], f"{at[:-1]}[].", defs)


def test_every_published_day_is_in_one_of_the_two_tables(site):
    client, token, _, _ = site
    published = {(name, path) for name, tool in listed(client, token).items()
                 for path in day_fields(tool["inputSchema"])}
    assert {("log", "date"), ("import_entries", "rows[].date"), ("get_log", "date")} <= published
    held = {(name, path) for table in (reading.DAYS, reading.OTHER_DAYS) for name, paths in table.items()
            for path in paths}
    assert published <= held, published - held
    assert not {(n, p) for n, ps in reading.DAYS.items() for p in ps} & {(n, p) for n, ps in reading.OTHER_DAYS.items()
                                                                       for p in ps}


def test_every_day_in_the_table_reads_today_and_yesterday_alike():
    for function, paths in reading.DAYS.items():
        for path in paths:
            for said, on in (("today", "2026-12-22"), ("Yesterday", "2026-12-21"), ("2026-12-20", "2026-12-20")):
                outer, _, inner = path.partition("[].")
                sent, kept = ({outer: [{inner: v}, {}]} if inner else {path: v} for v in (said, on))
                assert reading.fill(function, sent, person()) == (kept, None), (function, path)
    cursor = {"before": "MjAyNi0xMi0xNS5hYmM"}
    assert reading.fill("get_log", cursor, person()) == (cursor, None)  # a cursor, though its name says a day
    assert reading.fill("get_log", {"kind": "food", "date": "today"}, person())[0] == \
        {"kind": "food", "date": "2026-12-22"}
    assert reading.fill("set_goal", {"target_date": "today"}, person()) == ({"target_date": "today"}, None)


# ---------------------------------------------------------------- T2: a time with no offset

def test_a_time_with_no_offset_is_on_the_persons_clock():
    zone = ZoneInfo("Europe/London")
    assert rules.local_instant("2026-07-01T07:30", zone).isoformat() == "2026-07-01T07:30:00+01:00"
    assert rules.local_instant("2026-12-22 07:30:15", zone).isoformat() == "2026-12-22T07:30:15+00:00"
    assert rules.local_instant("2026-07-01T07:30+05:30", zone).utcoffset() == timedelta(hours=5, minutes=30)
    for none in ("2026-10-25T01:30", "2026-03-29T01:30", "2026-12-22", "07:30", "soon", None, 5):  # twice, never, none
        assert rules.local_instant(none, zone) is None


def test_fill_gives_a_time_its_offset_and_refuses_one_the_clock_ran_twice_or_never():
    def weigh(at):
        return {"kind": "bodyweight", "details": {"kg": 80, "occurred_at": at}}
    who = person(zone="Europe/London")
    assert reading.fill("log", weigh("2026-07-01T07:30"), who) == (weigh("2026-07-01T07:30:00+01:00"), None)
    for untouched in ("2026-07-01T07:30:00Z", "2026-07-01", "soon"):  # an offset, or no time: the service's to judge
        assert reading.fill("log", weigh(untouched), who) == (weigh(untouched), None)
    for wrong in ("2026-10-25T01:30", "2026-03-29T01:30"):
        _, refusal = reading.fill("log", weigh(wrong), who)
        assert refusal["field"] == "details.occurred_at" and "offset" in refusal["fix"]


def test_exact_decimals_in_every_conversion():
    for sent, kept in (({"time_s": 1800}, {"minutes": 30}), ({"distance_m": 5250}, {"distance_km": 5.25}),
                       ({"duration": "1.5 hours"}, {"minutes": 90})):
        assert tidied({"kind": "cardio_entry", "entry_id": 1, **sent}, "edit_entry") == \
            {"kind": "cardio_entry", "entry_id": 1, **kept}
    assert Decimal(str(tidied({"kind": "bodyweight", "weight": "11.1 st"})["details"]["lb"])) == Decimal("155.4")
