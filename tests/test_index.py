"""The index of the person in the first call (contract figures-phase-2, 2k): under 2 KB always, one read for every area,
from the days alone, and nothing in it that a person wrote of themselves but the names of their plans. Every store
switched, synthetic data, no network."""
import dataclasses
import json
import time
from datetime import datetime, timedelta, timezone

import pytest
from sqlalchemy import event, insert

from app import db, details, fitness_store, measure_store, rules, shapes, users
from app.mcp_schemas import WhoamiResult
from app.models import User
from app.services import data, fields, index
from app import services
from tests.conftest import whoami
from tests.test_day_people import PEOPLE, crosses_zones, nothing, say
from tests.test_pieces_areas import Diary, ago, diary, switched  # noqa: F401 - fixtures
from tests.test_rebirth_memory import DAY, NOW, SHOULDER, choose, ok, person, save, site  # noqa: F401 - fixtures
from tests.test_spells import happened
from tests.test_web import seam, web_client  # noqa: F401 - fixtures

LONGEST = "\N{FLEXED BICEPS}" * rules.ROUTINE_NAME_MAX  # 4 bytes a character, the most there are
QUOTES = '"' * rules.ROUTINE_NAME_MAX


def of(uid) -> dict | None:
    return ok(services.whoami(uid)).get("index")


def size(held) -> int:
    return len(json.dumps(held, separators=(",", ":"), ensure_ascii=False).encode())


def plans(uid, *, goals=(), routines=(), program=None):
    """Goals (dicts of their fields), routines and a program by name, written straight to the store."""
    with db.session_scope() as s:
        for given in goals:
            s.add(fitness_store.PlanGoal(**{
                "user_id": uid, "kind": "lift", "unit": "kg", "start_value": 71.3, "start_date": ago(30), "direction": "up",
                "target_value": 73.9, "target_date": ago(-60), "status": "open", "text": "for my wedding", **given}))
        for name in routines:
            s.add(fitness_store.PlanRoutine(user_id=uid, name=name, name_key=name.casefold(), lifts="[]", saved_on=DAY))
        if program:
            s.add(fitness_store.PlanProgram(user_id=uid, name=program, start_on=DAY, blocks="[]"))


def ten_years(uid, ids):
    """4 foods a day, a weigh-in and 3 measurements every day, 4 workouts a week of 20 sets with 4 details each, in
    2,169 ways, and 2 cardio entries a week, for 10 years."""
    days = [ago(n) for n in range(3_652)]
    entry = {"user_id": uid, "logged_by": "claude", "dedupe_key": "made up", "revision": 1, "zone": "UTC",
             "created_at": NOW, "updated_at": NOW}
    said = [details.dump({"reps_left": n % 9 / 2, "warm_up": n % 5 == 0, "rest_s": 60 + n % 241, "technique": ["paused"]})
            for n in range(9 * 241)]
    trained = [d for d in days if d.weekday() in (0, 1, 3, 5)]
    rows = {
        fitness_store.FoodLog: [{**entry, "date": d, "meal": "lunch", "description": "Dal", "kcal": 500,
                                 "source": "typed", "estimated": False, "notes": ""} for d in days for _ in range(4)],
        index.weight_store.Weight: [{**entry, "date": d, "kg": 80, "original_value": "80", "original_unit": "kg",
                                     "notes": ""} for d in days],
        measure_store.Event: [{**entry, "date": d, "kind": kind, "mode": "total", "value": 8, "unit": unit, "notes": "",
                               "original_value": "8", "original_unit": unit} for d in days
                              for kind, (unit, *_) in rules.MEASUREMENTS.items() if kind in fields.DAILY],
        fitness_store.ActivitySession: [{**entry, "date": d, "notes": ""} for d in trained],
        fitness_store.ActivityCardio: [{**entry, "date": d, "notes": "", "minutes": 30, "exercise_id": ids["Outdoor Run"]}
                                       for d in days if d.weekday() in (2, 6)]}
    with db.session_scope() as s:
        for model, held in rows.items():
            s.execute(insert(model.__table__), [{**row, "id": n} for n, row in enumerate(held, 1)])
        s.execute(insert(fitness_store.ActivitySet.__table__), [
            {"user_id": uid, "session_id": n, "exercise_id": ids[lift], "set_number": k, "weight_kg": 100, "reps": 5,
             "details": said[(20 * n + k) % len(said)]}
            for n in range(1, len(trained) + 1) for lift in ("Back Squat", "Bench Press", "Deadlift", "Overhead Press")
            for k in range(1, 6)])
    return len(trained)


@pytest.fixture
def statements():
    seen, engine = [], db.get_engine()
    count = lambda conn, cursor, statement, *_: seen.append(statement)  # noqa: E731
    event.listen(engine, "before_cursor_execute", count)
    yield seen
    event.remove(engine, "before_cursor_execute", count)


def alone(uid, seen=None) -> dict:
    """The index by itself, on a session that has read the person already."""
    with db.new_session() as s:
        user = s.get(User, uid)
        today = users.today_for(user)
        if seen is not None:
            seen.clear()
        return index.of(s, user, today)


# ---------------------------------------------------------------- what is in it

def test_each_area_has_its_first_and_last_day_and_the_days_of_the_last_28(diary):
    for n in (400, 28, 27, 27, 3):  # 28 days ago is a day too far, and two sessions of one day are one day
        diary.lift(ago(n), ("Back Squat", 100, 5), ("Back Squat", 100, 5))
    diary.lift(ago(1))  # a session with no set is a session, and no day of sets
    diary.eat(ago(50), 500), diary.weigh(ago(0), 81.37), diary.measure(ago(2), "waist", 91.6)
    diary.measure(ago(9), "steps", 9_123)
    diary.save()
    say(diary.uid, "rest", 2)
    assert of(diary.uid) == {
        "areas": {"lift_sets": [ago(400).isoformat(), ago(3).isoformat(), 2],
                  "lift_sessions": [ago(400).isoformat(), ago(1).isoformat(), 3],
                  "weigh_ins": [ago(0).isoformat(), ago(0).isoformat(), 1],
                  "measurements": [ago(9).isoformat(), ago(2).isoformat(), 2],
                  "food": [ago(50).isoformat(), ago(50).isoformat(), 0],
                  "days_said": [ago(2).isoformat(), ago(2).isoformat(), 1]},
        "measurements": ["waist", "steps"]}


def test_what_is_kept_in_one_table_is_told_apart_and_an_event_to_come_has_the_day_it_has(diary):
    diary.save()
    say(diary.uid, "rest", 2)
    happened(diary.uid, "ill", "flu", ago(9), ago(7)), happened(diary.uid, "race", "10K", ago(-30))
    assert of(diary.uid) == {"areas": {"days_said": [ago(2).isoformat(), ago(2).isoformat(), 1],
                                       "events": [ago(9).isoformat(), ago(-30).isoformat(), 1]}}


def test_an_entry_dated_after_today_is_todays_and_one_taken_out_is_not_there(diary):
    diary.eat(ago(-1), 500), diary.eat(ago(0), 500)
    diary.weigh(ago(4), 80).deleted_at = NOW
    diary.lift(ago(4), ("Back Squat", 100, 5)).deleted_at = NOW
    diary.save()
    assert of(diary.uid) == {"areas": {"food": [DAY.isoformat(), DAY.isoformat(), 1]}}


def test_the_names_of_the_details_they_give_and_never_a_value(diary):
    lift, gone, run = (diary.lift(ago(1), ("Back Squat", 100, 5)), diary.lift(ago(2), ("Back Squat", 100, 5)),
                       diary.cardio(ago(1), "Outdoor Run", 30))
    # words that look like a detail's name, and like the text that holds one
    lift.sets[0].details = details.dump({"warm_up": False, "technique": ['side', 'rest_s":1,"side":']})
    run.details = details.dump({"climbed_m": 123.45, "route": ["river loop"]})
    gone.sets[0].details, gone.deleted_at = details.dump({"reps_left": 2}), NOW
    diary.save()
    held = of(diary.uid)
    assert held["details"] == ["warm_up", "climbed_m", "technique", "route"]
    assert not any(word in json.dumps(held) for word in ("river", "123", "false", "side"))


def test_every_detail_there_is_is_found(diary):
    for row in shapes.DETAILS:
        diary.cardio(ago(1), "Outdoor Run", 30).details = json.dumps({row.name: 1}, separators=(",", ":"))
    diary.save()
    assert of(diary.uid)["details"] == [row.name for row in shapes.DETAILS]


def test_five_goals_and_routines_by_name_then_how_many_more(diary):
    squat, run = diary.ids["Back Squat"], diary.ids["Outdoor Run"]
    goals = [{"exercise_id": squat}, {"kind": "bodyweight"}, {"kind": "measurement", "measurement_kind": "waist"},
             {"kind": "cardio_best", "exercise_id": run, "distance_km": 5}, {"exercise_id": squat, "status": "hit"},
             *[{"exercise_id": squat}] * 4]
    plans(diary.uid, goals=goals, routines=[f"Day {n}" for n in range(5)], program="Winter block")
    assert of(diary.uid) == {
        "goals": ["Back Squat", "bodyweight", "Waist", "Outdoor Run 5 km", "Back Squat", "and 3 more"],
        "routines": [f"Day {n}" for n in range(5)], "program": "Winter block"}


def test_an_area_added_later_comes_in_by_itself(diary, monkeypatch):
    diary.climb(ago(3), "V4").details = details.dump({"style": ["slab"]})
    diary.save()
    day = dataclasses.replace(fields.CARDIO.fields[0], columns=("activity_climb.date",))
    assert day.name == "date"
    monkeypatch.setitem(data.AREAS, "boulders", dataclasses.replace(
        fields.CARDIO, name="boulders", tables=("activity_climb",), fields=(day,)))
    held = of(diary.uid)
    assert held["areas"]["boulders"] == [ago(3).isoformat(), ago(3).isoformat(), 1] and held["details"] == ["style"]


def test_an_area_is_left_out_only_when_it_keeps_no_day_of_its_own():
    assert [area.name for area in data.AREAS.values() if index._tables(area) is None] == ["saved_foods", "days", "amounts", "things", "looks"]


# ---------------------------------------------------------------- what is not

def test_no_note_no_word_of_a_label_and_no_figure_of_the_body(diary):
    choose(diary.uid, True, True)
    ok(save(diary.uid, SHOULDER))
    diary.weigh(ago(1), 81.37).notes = "after the flu"
    diary.measure(ago(1), "waist", 91.6)
    diary.lift(ago(1), ("Back Squat", 142.5, 5), notes="knee hurt").details = details.dump({"gear": ["blue belt"]})
    diary.save()
    plans(diary.uid, goals=[{"kind": "bodyweight"}, {"kind": "measurement", "measurement_kind": "waist", "unit": "cm"}])
    text = json.dumps(of(diary.uid))
    assert "gear" in text and "waist" in text
    assert not [word for word in ("houlder", "flu", "knee", "blue", "belt", "wedding", "81", "91.6", "142", "73.9", "71.3", "74")
                if word in text.replace(ago(1).isoformat(), "")]


def test_an_account_with_nothing_in_it_has_no_index(person):
    assert "index" not in ok(services.whoami(person))


def test_one_persons_index_holds_nothing_of_anothers(diary, make_user):
    diary.lift(ago(1), ("Back Squat", 100, 5)).sets[0].details = details.dump({"reps_left": 2})
    diary.measure(ago(1), "waist", 90), diary.save()
    plans(diary.uid, goals=[{"kind": "bodyweight"}], routines=["Mine"], program="Mine")
    other = make_user(time_zone="UTC").id
    assert "index" not in ok(services.whoami(other))


# ---------------------------------------------------------------- its limits

@pytest.mark.parametrize("name", (LONGEST, QUOTES, "W" * rules.ROUTINE_NAME_MAX), ids=("emoji", "quotes", "letters"))
def test_under_2_kb_with_everything_in_it_and_every_name_whole(diary, name):
    own = diary.mine("W" * rules.OWN_NAME_MAX)
    for n in (3_650, 0):
        diary.lift(ago(n), ("Back Squat", 100, 5)), diary.weigh(ago(n), 80), diary.eat(ago(n), 500)
        diary.climb(ago(n), "V4")
        for kind in rules.MEASUREMENTS:
            diary.measure(ago(n), kind, rules.MEASUREMENTS[kind][2])
        for row in shapes.DETAILS:
            diary.cardio(ago(n), "Outdoor Run", 30).details = json.dumps({row.name: 1}, separators=(",", ":"))
    diary.save()
    say(diary.uid, "rest", 0)
    routines = [f"{n}{name[1:]}" for n in range(9)]
    plans(diary.uid, goals=[{"exercise_id": own}] * 100, routines=routines, program=name)
    held = of(diary.uid)
    assert size(held) < 2_000 and held["program"] == name
    assert len(held["details"]) == len(shapes.DETAILS) and len(held["measurements"]) == len(rules.MEASUREMENTS)
    for part, there in (("goals", ["W" * rules.OWN_NAME_MAX] * 100), ("routines", routines)):
        *shown, more = held[part]
        assert 1 <= len(shown) <= index.SHOWN and shown == there[:len(shown)]
        assert more == f"and {len(there) - len(shown)} more"


@pytest.mark.parametrize("who", PEOPLE, ids=lambda who: who.__name__)
def test_for_every_person_it_says_what_the_areas_themselves_say(diary, switched, statements, who):
    who(diary)
    if who is not nothing:
        diary.weigh(ago(0), 80.0), diary.save()
    if who is crosses_zones:  # the hour their day is not DAY yet: the entries of DAY are of a day to come
        switched[1][0] = datetime(DAY.year, DAY.month, DAY.day, 5, tzinfo=timezone.utc)
    held = alone(diary.uid, statements).get("index", {})
    assert len(statements) == 4 and sum("UNION ALL" in text for text in statements) == 1
    assert size(held) < 2_000
    with db.new_session() as s:
        user = s.get(User, diary.uid)
        today = users.today_for(user)
        want = {}
        for area in data.AREAS.values():
            days = {min(row["date"], today) for row in area.load(s, user, None, None)}
            if days and index._tables(area):
                want[area.name] = [min(days).isoformat(), max(days).isoformat(),
                                   len([d for d in days if d > today - timedelta(days=28)])]
    assert held.get("areas", {}) == want


def test_ten_years_of_everything_take_4_statements_and_under_100_ms(diary, statements):
    workouts = ten_years(diary.uid, diary.ids)
    took = []
    for _ in range(5):  # the best of five: what it costs, whatever else the machine does
        start = time.perf_counter()
        held = alone(diary.uid, statements)["index"]
        took.append(time.perf_counter() - start)
        assert len(statements) == 4
    assert workouts > 2_000 and held["areas"]["food"] == [ago(3_651).isoformat(), DAY.isoformat(), 28]
    assert held["details"] == ["reps_left", "warm_up", "rest_s", "technique"]
    assert min(took) < 0.1, took


# ---------------------------------------------------------------- over the wire

def test_an_assistant_gets_it_in_its_first_call_and_nothing_more_when_there_is_none(site):
    client, token, uid, _ = site
    assert "index" not in whoami(client, token)
    book = Diary(uid)
    book.eat(ago(0), 500), book.save()
    assert whoami(client, token)["index"] == {"areas": {"food": [DAY.isoformat(), DAY.isoformat(), 1]}}
    assert WhoamiResult.model_fields["index"].default is None
