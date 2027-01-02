"""What a person said of a set, a workout, a cardio entry or a climb, read back by get_data and what_is_logged and carried
by the export; the climbs as an area; a number field asked for by its figure; and what_is_logged counted by the database
(contract figures-phase-2, 2f, the first row of 2h, the export, and "reads that grow no more").

Rows are written straight through the models, and every date is worked from a fixed today."""
import csv
import io
import json
import random
import zipfile
from dataclasses import replace
from datetime import date, datetime, timedelta, timezone

import pytest
from sqlalchemy import event, select

from app import db, details, grades, metrics, rules, services, shapes
from app.models import Exercise
from app.services import context_queries, day_facts, export, fields, lifts
from tests import live, text_rules as tr

NOW = datetime(2026, 11, 16, 9, tzinfo=timezone.utc)
TODAY = NOW.date()
ALL = "2025-01-01"


@pytest.fixture(autouse=True)
def _clock(monkeypatch):
    monkeypatch.setattr(db, "utcnow", lambda: NOW)


@pytest.fixture
def person(make_user):
    return make_user(time_zone="UTC", created_at=NOW).id


def ago(n: int) -> date:
    return TODAY - timedelta(days=n)


def _put(*rows) -> list[int]:
    with db.session_scope() as s:
        s.add_all(rows)
        s.flush()
        return [row.id for row in rows]


def _ids() -> dict[str, int]:
    with db.new_session() as s:
        return {e.name: e.id for e in s.scalars(select(Exercise))}


def workout(uid: int, on: date, *sets, said: dict | None = None, **more) -> int:
    """A set: (lift, kg, reps, what was said of it)."""
    ids, numbers = _ids(), {}
    row = live.LiftSession(user_id=uid, date=on, notes="", dedupe_key="k", logged_by="web", details=details.dump(said), **more)
    for name, kg, reps, *of in sets:
        numbers[name] = numbers.get(name, 0) + 1
        row.sets.append(live.LiftSet(user_id=uid, exercise_id=ids[name], set_number=numbers[name], weight_kg=kg, reps=reps,
                                     details=details.dump(of[0]) if of else None))
    return _put(row)[0]


def ride(uid: int, on: date, minutes: float, km: float | None = None, said: dict | None = None, activity="Outdoor Run", **more) -> int:
    return _put(live.CardioEntry(user_id=uid, date=on, exercise_id=_ids()[activity], minutes=minutes, distance_km=km, notes="",
                                 dedupe_key="k", logged_by="web", details=details.dump(said), **more))[0]


def climb(uid: int, on: date, scale: str, grade: str, attempts: int = 1, completed: bool = True, said: dict | None = None, **more) -> int:
    return _put(live.Climb(user_id=uid, date=on, scale=scale, grade=grade, attempts=attempts, completed=completed, notes="",
                           dedupe_key="k", logged_by="web", details=details.dump(said), **more))[0]


def data(uid: int, area: str, **query) -> dict:
    answer = services.get_data(uid, {"area": area, "from_date": ALL, **query})
    assert "error" not in answer, answer
    assert tr.check(answer.get("note") or "", tr.SUMMARY) == [], answer["note"]
    return answer


def table(answer: dict) -> list[dict]:
    return [dict(zip(answer["columns"], row)) for row in answer["rows"]]


def refusal(uid: int, area: str, **query) -> str:
    answer = services.get_data(uid, {"area": area, **query})
    assert answer["error"] == "invalid_field", answer
    assert tr.check(answer["message"], tr.MESSAGE) == [] and tr.check(answer["fix"], tr.MESSAGE) == [], answer
    return answer["message"]


def area_of(uid: int, name: str) -> dict:
    return next(a for a in services.what_is_logged(uid)["areas"] if a["area"] == name)


def listed(area: dict) -> dict[str, list]:
    return {row[0]: row for row in area["fields"]}


# ---------------------------------------------------------------- sets by their numbers

def test_every_number_field_there_is_takes_a_figure_or_a_range(person):
    for area in fields.AREAS.values():
        for f in area.fields:
            if fields.is_number(f):
                one, ends = ("5:00", {"from": "4:00", "to": "6:00"}) if fields.is_pace(f) else (5, {"from": 4, "to": 6})
                for name in fields.names_of(f):
                    for sent in (one, ends, {"from": ends["from"]}, {"to": ends["to"], "from": None}):
                        data(person, area.name, filters={name: sent})


def test_the_best_set_of_five_ever_and_a_paused_single_with_two_or_more_left(person):
    workout(person, ago(40), ("Bench Press", 90, 5), ("Bench Press", 100, 3))
    workout(person, ago(200), ("Bench Press", 95, 5), ("Bench Press", 110, 1, {"reps_left": 2, "technique": ["Paused"]}))
    workout(person, ago(3), ("Bench Press", 120, 1, {"reps_left": 1, "technique": ["paused"]}),
            ("Bench Press", 125, 1, {"reps_left": 3}), ("Bench Press", 130, 1))
    five = data(person, "lift_sets", filters={"exercise": "Bench Press", "reps": 5}, order="-weight_kg", limit=1)
    assert table(five)[0]["weight_kg"] == 95 and "2 sets" in five["summary"]
    single = data(person, "lift_sets", filters={"reps": 1, "technique": "paused", "reps_left": {"from": 2}}, order="-weight_kg",
                  fields=["date", "weight_kg", "reps_left", "technique"])
    assert table(single) == [{"date": ago(200).isoformat(), "weight_kg": 110, "reps_left": 2, "technique": "Paused"}]


def test_none_with_the_number_says_the_nearest_there_is(person):
    workout(person, ago(40), ("Bench Press", 90, 8), ("Bench Press", 100, 4))
    workout(person, ago(3), ("Back Squat", 90, 5), ("Bench Press", 92.5, 4))
    none = data(person, "lift_sets", filters={"exercise": "Bench Press", "reps": 5})
    assert none["rows"] == [] and ("The nearest reps with the others is 4, on Fri 13 Nov.") in none["note"]
    alone = data(person, "lift_sets", filters={"weight_kg": {"from": 101}})
    assert "matches these filters yet. The nearest weight_kg is 100, on Wed 7 Oct." in alone["note"]
    assert "nearest" not in data(person, "cardio", filters={"minutes": 5})["note"]


def test_a_figure_is_held_to_the_number_as_it_is_shown_in_the_unit_of_its_name(make_user):
    uid = make_user(time_zone="UTC", created_at=NOW, weight_unit="lb", distance_unit="mi").id
    workout(uid, ago(3), ("Bench Press", 100, 5), ("Bench Press", 220 * 0.45359237, 5))
    ride(uid, ago(3), 30, 5)
    shown = [r["weight_lb"] for r in table(data(uid, "lift_sets"))]
    assert sorted(shown) == [220, 220.45]
    for name, sent, found in (("weight_lb", 220, 1), ("weight_lb", 220.45, 1), ("weight_kg", 100, 1), ("weight_kg", 220, 0),
                              ("weight_lb", {"from": 220, "to": 220.45}, 2), ("weight_kg", {"to": 99.8}, 1),
                              ("weight_lb", {"from": 220.46}, 0)):
        assert len(data(uid, "lift_sets", filters={name: sent})["rows"]) == found, (name, sent)
    pace = table(data(uid, "cardio"))[0]["pace_per_mi"]
    assert pace == "9:39"
    for name, sent, found in (("pace_per_mi", pace, 1), ("pace_per_km", "6:00", 1), ("pace_per_km", pace, 0),
                              ("pace_per_mi", {"from": "9:00", "to": "9:39"}, 1), ("pace_per_mi", {"to": "9:38"}, 0)):
        assert len(data(uid, "cardio", filters={name: sent})["rows"]) == found, (name, sent)


def test_a_wrong_figure_is_refused_with_what_to_send(person):
    assert refusal(person, "lift_sets", filters={"reps": "five"}) == "filters.reps takes a number, or from and to, not 'five'."
    assert "not true" in refusal(person, "lift_sets", filters={"reps": True})
    assert refusal(person, "lift_sets", filters={"reps": {"over": 5}}) == "filters.reps takes from and to, not 'over'."
    assert refusal(person, "lift_sets", filters={"reps": {}}) == "filters.reps holds neither from nor to."
    assert refusal(person, "lift_sets", filters={"reps": {"from": 8, "to": 5}}) == "filters.reps has from 8 above to 5."
    assert "takes a time as m:ss" in refusal(person, "cardio", filters={"pace_per_km": 5})
    assert "result 'maybe' is not one of its words" in refusal(person, "cardio", filters={"result": "maybe"})


def test_a_cursor_goes_on_under_a_number_filter(person):
    workout(person, ago(3), *(("Bench Press", 60 + n, 5) for n in range(5)))
    query = dict(filters={"weight_kg": {"from": 61}}, limit=2, order="weight_kg")
    first = data(person, "lift_sets", **query)
    second = data(person, "lift_sets", **query, cursor=first["more"])
    assert [r["weight_kg"] for r in table(first) + table(second)] == [61, 62, 63, 64]


# ---------------------------------------------------------------- said, not said, and said to be none

def test_nothing_said_stays_apart_from_no_and_from_none_left(person):
    workout(person, ago(3), ("Bench Press", 60, 5, {"warm_up": False}), ("Bench Press", 70, 5, {"warm_up": True, "reps_left": 0}),
            ("Bench Press", 80, 5))
    rows = {r["weight_kg"]: r for r in table(data(person, "lift_sets"))}
    assert [rows[kg]["warm_up"] for kg in (60, 70, 80)] == [False, True, None]
    assert [rows[kg]["reps_left"] for kg in (60, 70, 80)] == [None, 0, None]
    assert [r["weight_kg"] for r in table(data(person, "lift_sets", filters={"warm_up": False}))] == [60]
    assert [r["weight_kg"] for r in table(data(person, "lift_sets", filters={"reps_left": {"to": 1}}))] == [70]
    filled = listed(area_of(person, "lift_sets"))
    assert filled["warm_up"][-1] == 2 and filled["reps_left"][-1] == 1 and "side" not in filled
    grouped = data(person, "lift_sets", group_by=["warm_up"], totals={"reps": ["count"]})
    assert sorted(map(tuple, grouped["rows"]), key=str) == [(False, 1), (None, 1), (True, 1)]


def test_an_answer_on_a_detail_says_for_how_many_it_was_given(person):
    workout(person, ago(3), ("Bench Press", 60, 5, {"reps_left": 2}), ("Bench Press", 70, 5, {"reps_left": 3}),
            ("Bench Press", 80, 5), ("Back Squat", 90, 5, {"reps_left": 1}))
    answer = data(person, "lift_sets", filters={"exercise": "Bench Press"}, totals={"reps_left": ["avg"]}, group_by=["exercise"])
    assert answer["rows"] == [["Bench Press", 2.5]] and answer["note"] == "reps_left was said for 2 of 3 sets."
    # A filter on the detail itself is counted against all it was asked of.
    assert data(person, "lift_sets", filters={"reps_left": 1})["note"] == "reps_left was said for 3 of 4 sets."
    assert "0 of 4 sets" in data(person, "lift_sets", filters={"technique": "paused"})["note"]


def test_an_order_by_a_detail_needs_no_fields_named(person):
    workout(person, ago(3), ("Bench Press", 60, 5, {"reps_left": 2, "side": "left"}), ("Bench Press", 70, 5), ("Bench Press", 80, 5, {"reps_left": 0}))
    answer = data(person, "lift_sets", order="reps_left")
    assert [r["weight_kg"] for r in table(answer)] == [80, 60, 70] and answer["columns"][-2:] == ["reps_left", "side"]
    ride(person, ago(3), 30, 5)
    assert table(data(person, "cardio", order="-effort"))[0]["effort"] is None


def test_several_queries_in_one_call_answer_as_each_alone(person):
    workout(person, ago(3), ("Bench Press", 60, 5, {"reps_left": 2}))
    queries = [{"area": "lift_sets"}, {"area": "lift_sets", "filters": {"reps": 5, "weight_kg": {"to": 60}}}, {"area": "climbs"}]
    together = context_queries.get_data_batch(person, queries)["results"]
    assert [one["result"]["rows"] for one in together] == [services.get_data(person, q)["rows"] for q in queries]


def test_a_sum_a_day_is_over_the_days_it_was_said_of(person):
    ride(person, ago(1), 60, 10, {"climbed_m": 300})
    ride(person, ago(2), 60, 10)
    ride(person, ago(3), 60, 10, {"climbed_m": 100.4})
    answer = data(person, "cardio", totals={"climbed_m": ["sum", "per_day", "max"], "minutes": ["per_day"]})
    assert answer["totals"]["values"] == [400, 200, 300, 60]


def test_climbing_is_read_in_feet_by_who_reads_miles(make_user):
    uid = make_user(time_zone="UTC", created_at=NOW, distance_unit="mi").id
    ride(uid, ago(1), 60, 10, {"climbed_m": 304.8})
    row = table(data(uid, "cardio", filters={"climbed_ft": 1000}))[0]
    assert row["climbed_ft"] == 1000 and "climbed_m" not in row
    assert table(data(uid, "cardio", filters={"climbed_m": 305}))[0]["climbed_ft"] == 1000
    assert listed(area_of(uid, "cardio"))["climbed_ft"][2] == "ft"


# ---------------------------------------------------------------- labels

def test_a_label_is_asked_by_its_word_in_any_spelling_and_named_as_said_last(person):
    ride(person, ago(9), 30, 5, {"gear": ["Blue Pegasus"], "result": ["won"]})
    ride(person, ago(5), 30, 6, {"gear": ["road bike", "blue-pegasus"], "result": ["lost"]})
    ride(person, ago(2), 30, 7)
    assert len(data(person, "cardio", filters={"gear": "BLUE PEGASUS"})["rows"]) == 2
    assert len(data(person, "cardio", filters={"gear": ["road bikes", "x"]})["rows"]) == 1
    assert len(data(person, "cardio", filters={"gear": "Pegasus"})["rows"]) == 0  # near is not the same
    assert len(data(person, "cardio", filters={"result": "win"})["rows"]) == 1
    by = data(person, "cardio", group_by=["gear"], totals={"distance_km": ["sum", "count"]}, order="gear")
    assert by["rows"] == [["blue-pegasus", 11, 2], ["road bike", 6, 1], [None, 7, 1]]
    assert by["note"] == "gear was said for 2 of 3 entries."
    assert by["totals"]["values"] == [18, 3]  # each entry once
    assert area_of(person, "cardio")["names"]["gear"] == ["blue-pegasus", "road bike"]
    assert [r["gear"] for r in table(data(person, "cardio"))] == [None, "road bike, blue-pegasus", "Blue Pegasus"]


def test_a_person_with_no_details_gets_the_answers_they_had(person, make_user):
    """The columns, the note and the list of fields are those of before there were details, whoever else has some."""
    other = make_user(time_zone="UTC", created_at=NOW).id
    for uid in (person, other):
        said = {} if uid == person else {"reps_left": 1}
        workout(uid, ago(3), ("Bench Press", 60, 5, said), said={"effort": 7} if said else None)
        ride(uid, ago(3), 30, 5, {"gear": ["x"]} if said else None)
    for area in ("lift_sets", "lift_sessions", "cardio"):
        answer, names = data(person, area), {f.name for f in fields.AREAS[area].fields if f.missing}
        assert names and not names & set(answer["columns"]) and "note" not in answer
        assert not names & set(listed(area_of(person, area)))
        assert names & set(data(other, area)["columns"]) and names & set(listed(area_of(other, area)))


# ---------------------------------------------------------------- what a set counts for

def test_a_warm_up_is_in_no_count_and_no_volume_and_a_side_is_a_half(person):
    side = [("Bench Press", 10, 10, {"side": s}) for s in ("left", "right") for _ in range(3)]
    workout(person, ago(3), ("Bench Press", 40, 10, {"warm_up": True}), ("Bench Press", 60, 10), *side)
    sets = data(person, "lift_sets", group_by=["exercise"], totals={"sets": ["count", "sum"], "volume_kg": ["sum"], "weight_kg": ["min"]})
    assert sets["rows"] == [["Bench Press", 4, 4, 900, 10]]
    assert sets["note"].startswith("1 warm-up left out of sets, volume_kg.")
    assert data(person, "lift_sets", group_by=["exercise"])["rows"] == [["Bench Press", 4]]
    assert len(data(person, "lift_sets")["rows"]) == 8  # it stays in the list
    [whole] = table(data(person, "lift_sessions"))
    assert (whole["sets"], whole["volume_kg"]) == (4, 900)
    [day] = [r for r in table(data(person, "days")) if r["lift_sessions"]]
    assert (day["lift_sets"], day["volume_kg"]) == (4, 900)
    odd = workout(person, ago(2), ("Bench Press", 10, 10, {"side": "left"}))
    assert next(r for r in table(data(person, "lift_sessions")) if r["id"] == odd)["sets"] == 0.5


# ---------------------------------------------------------------- climbs

def test_climbs_are_an_area_as_each_other_kind_is(person):
    assert area_of(person, "climbs")["entries"] == 0
    climb(person, ago(30), "V", "V4", 3, False, {"climb": ["Big Red"], "style": ["slab"]})
    climb(person, ago(2), "V scale", "v4", 2)
    climb(person, ago(1), "V", "V5+")
    climb(person, ago(1), "V", "V9", deleted_at=NOW)
    area = area_of(person, "climbs")
    assert (area["entries"], area["last_28d"], area["prior_28d"]) == (3, 2, 1)
    assert area["names"] == {"scale": ["V"], "grade": ["V scale v4", "V V5+"], "climb": ["Big Red"], "style": ["slab"]}
    assert services.what_is_logged(person)["summary"].startswith("3 entries in 1 area")
    assert "note" not in services.what_is_logged(person)
    rows = table(data(person, "climbs"))
    assert [(r["grade"], r["attempts"], r["completed"], r["style"]) for r in rows] == [
        ("V5+", 1, True, None), ("v4", 2, True, None), ("V4", 3, False, "slab")]
    for grade, found in (("V4", 2), ("v 4", 2), ("4", 2), ("V scale v4", 1), (["V4", "V5+"], 3), ("V6", 0)):
        assert len(data(person, "climbs", filters={"grade": grade})["rows"]) == found, grade
    done = data(person, "climbs", group_by=["grade", "completed"], order="-grade")
    assert done["rows"][0] == ["V V5+", True, 1]
    assert sorted(done["rows"][1:]) == [["V scale v4", False, 1], ["V scale v4", True, 1]]
    assert data(person, "climbs", filters={"climb": "big red"}, totals={"attempts": ["sum"]})["totals"]["values"] == [3]


def test_grades_are_ordered_inside_one_scale_and_what_is_not_read_is_last(person):
    for n, (scale, grade) in enumerate((("V", "V10"), ("V", "V2"), ("V", "V9"), ("Gym", "purple"), ("French", "7a"), ("V", "hard"),
                                        ("French", "6c+"), ("Gym", "Blue"))):
        climb(person, ago(n), scale, grade)
    only = data(person, "climbs", filters={"scale": "V-Scale"}, order="-grade")
    assert [r["grade"] for r in table(only)] == ["V10", "V9", "V2", "hard"]
    assert only["note"] == "In no order Spotter knows, so last and by name: V hard."
    up = data(person, "climbs", order="grade")
    assert [r["grade"] for r in table(up)] == ["6c+", "7a", "V2", "V9", "V10", "Blue", "purple", "hard"]
    down = data(person, "climbs", order="-grade")
    assert [r["grade"] for r in table(down)][:5] == ["V10", "V9", "V2", "7a", "6c+"]
    assert [r["grade"] for r in table(down)][5:] == ["Blue", "purple", "hard"]
    assert up["note"].startswith("The grades are in order inside each scale alone: French, V.")
    groups = data(person, "climbs", group_by=["grade"], order="-grade")
    assert [r[0] for r in groups["rows"]][:3] == ["V V10", "V V9", "V V2"]


def test_one_grade_word_of_two_scales_is_two_groups(person):
    climb(person, ago(1), "Font", "6A")
    climb(person, ago(2), "French", "6a")
    climb(person, ago(3), "fontainebleau", "6a")
    rows = data(person, "climbs", group_by=["grade"])["rows"]
    assert rows == [["Font 6A", 2], ["French 6a", 1]]
    assert grades.place("Font", "6A") == grades.place("fontainebleau", "6a")


# ---------------------------------------------------------------- what_is_logged, counted by the database

def by_hand(uid: int) -> list[dict]:
    """what_is_logged's areas as they were worked out before: from every row there is, by the same fields."""
    out = []
    with db.new_session() as s:
        user = s.get(live.User, uid)
        for area in fields.AREAS.values():
            rows = area.load(s, user, None, None)
            dates = sorted(area.logged_days(s, user, None, None)) if area.entries_are_days else [r["date"] for r in rows]
            ages = [(TODAY - metrics.on_or_before(d, TODAY)).days for d in dates]
            filled = {f.name: sum(f.value(r) is not None for r in rows) for f in area.fields}
            named = {}
            for f in area.fields:
                if (f.filter or f.group) and not fields.is_number(f):
                    tally, of = {}, {}
                    for r in rows:
                        for key, weight in f.fan(r) if f.fan else [((f.key or f.value)(r), 1)]:
                            if key is not None and not isinstance(key, bool):
                                tally[key] = tally.get(key, 0) + weight
                                of.setdefault(key, []).append(r)
                    cells = [(f.spelled(of[k], k) if f.spelled else f.shown(of[k]) if f.shown else k, n) for k, n in tally.items()]
                    if cells:
                        named[f.name] = [name for name, _ in sorted(cells, key=lambda p: (-p[1], p[0]))[:50]]
            out.append({"area": area.name, "entries": len(dates), "first": min(dates).isoformat() if dates else None,
                        "last": max(dates).isoformat() if dates else None, "last_28d": sum(a < 28 for a in ages),
                        "prior_28d": sum(28 <= a < 56 for a in ages),
                        "filled": {k: n for k, n in filled.items() if n or not next(f for f in area.fields if f.name == k).missing},
                        "names": named})
    return out


def a_record(uid: int, seed: int, days: int) -> None:
    """A made-up record with every kind of thing in it, half of it with details, some deleted, some dated tomorrow."""
    dice, ids, rows = random.Random(seed), _ids(), []
    saved, other = live.SavedFood(user_id=uid, name="Dal", name_key="dal", serving_label="1 bowl", kcal_per_serving=180), []

    def said(level: str) -> str | None:
        found = {}
        for row in shapes.details_of(level):
            if dice.random() < .3:
                found[row.name] = (dice.choice([True, False]) if row.kept == shapes.FLAG else dice.choice(row.states).word if row.kept == shapes.CHOICE
                                   else dice.randint(1, 10) if row.kept == shapes.AMOUNT
                                   else [dice.choice(row.states).word] if row.states
                                   else dice.sample(["Blue one", "blue-ones", "red", "a; b"], dice.randint(1, 2)))
        return details.dump(found) if dice.random() < .5 else None

    def common(on, **more):
        return dict(user_id=uid, date=on, dedupe_key="k", logged_by="web", deleted_at=NOW if dice.random() < .1 else None, **more)
    _put(saved)
    for n in range(-1, days):
        on = ago(n)
        if dice.random() < .5:
            session, number = live.LiftSession(notes="", details=said("lift_session"), **common(on)), 0
            for lift in dice.sample(["Bench Press", "Back Squat", "Plank", "Suitcase Carry", "Pull-Up"], dice.randint(0, 3)):
                for number in range(1, dice.randint(2, 4)):
                    held = lift in ("Plank", "Suitcase Carry")
                    session.sets.append(live.LiftSet(user_id=uid, exercise_id=ids[lift], set_number=number, weight_kg=dice.choice([0, 60.5, 80]),
                                                     reps=None if held else dice.choice([1, 5, 10, 11]), time_s=30 if held else None,
                                                     distance_m=20 if lift == "Suitcase Carry" else None, details=said("set")))
            rows.append(session)
        if dice.random() < .4:
            rows.append(live.CardioEntry(exercise_id=ids[dice.choice(["Outdoor Run", "Rowing Machine"])], minutes=30, distance_km=dice.choice([None, 5]), notes="",
                                         avg_hr=dice.choice([None, 140]), details=said("cardio_entry"), **common(on)))
        if dice.random() < .3:
            rows.append(live.Climb(scale=dice.choice(["V", "V scale", "Gym"]), grade=dice.choice(["V4", "v4", "V5", "red"]), attempts=2,
                                   completed=dice.random() < .5, notes="", details=said("climb"), **common(on)))
        for _ in range(dice.randint(0, 2)):
            mine = dice.random() < .3
            rows.append(live.FoodEntry(meal=dice.choice(["lunch", "dinner"]), description=dice.choice(["Roti", "roti ", "ROTI", "Rice  bowl", "rice bowl"]),
                                       kcal=100, source="saved_food" if mine else "you_said", estimated=False, saved_food_id=saved.id if mine else None,
                                       servings=1 if mine else None, protein_g=dice.choice([None, 5]), **common(on)))
        if dice.random() < .4:
            other.append(live.weigh_in(kg=80, **common(on)))
        for kind in ("water_ml", "waist"):
            for _ in range(dice.choice([0, 0, 1, 2])):
                other.append(live.measured(kind=kind, value=rules.MEASUREMENTS[kind][1], unit=rules.MEASUREMENTS[kind][0], **common(on)))
        if dice.random() < .2 and n >= 0:
            out = day_facts.log_day(uid, {"about": "food", "state": dice.choice(["all", "nothing"]), "date": on.isoformat()}, "web")
            assert "error" not in out, out
    _put(*rows, *other)


@pytest.mark.parametrize("seed, days", [(1, 0), (2, 4), (3, 70), (4, 150)])
def test_the_database_counts_as_a_count_of_every_row_does(person, make_user, seed, days):
    a_record(make_user(time_zone="UTC", created_at=NOW).id, seed + 10, 20)
    a_record(person, seed, days)
    said = [{"area": a["area"], "entries": a["entries"], "first": a["first"], "last": a["last"], "last_28d": a["last_28d"],
             "prior_28d": a["prior_28d"], "filled": {row[0]: row[-1] for row in a["fields"]}, "names": a.get("names", {})}
            for a in services.what_is_logged(person)["areas"]]
    assert said == [{**area, "filled": area["filled"] if area["entries"] else {}} for area in by_hand(person)]


def test_what_is_logged_reads_no_row_and_asks_no_more_of_a_longer_record(person, make_user, monkeypatch):
    other = make_user(time_zone="UTC", created_at=NOW).id
    a_record(person, 5, 10)
    a_record(other, 5, 200)
    for area in fields.AREAS.values():
        if area.name not in ("saved_foods", "things", "looks"):
            monkeypatch.setitem(fields.AREAS, area.name, replace(area, load=lambda *_: pytest.fail("every row was read")))
    asked = []
    for uid in (person, other):
        seen = []

        def count(*args, seen=seen):
            seen.append(args[2])
        event.listen(db.get_engine(), "before_cursor_execute", count)
        try:
            assert services.what_is_logged(uid)["areas"]
        finally:
            event.remove(db.get_engine(), "before_cursor_execute", count)
        asked.append(len(seen))
    assert asked[0] == asked[1]


def test_a_goal_reads_the_sets_of_its_own_lift_alone(person):
    for n in (300, 40, 3):
        workout(person, ago(n), ("Bench Press", 100 - n / 10, 5), ("Bench Press", 60, 5), ("Back Squat", 120, 5))
    made = services.set_goal(person, {"kind": "lift", "exercise": "Bench Press", "target_value": 150, "target_date": "2027-03-01"}, "web")
    assert "error" not in made
    with db.new_session() as s:
        for last in (None, ago(10)):
            points = lifts.history(s, person, TODAY, last, lifts.of_goals(s, person))["points"]
            assert points == {"Bench Press": lifts.history(s, person, TODAY, last)["points"]["Bench Press"]} and len(points["Bench Press"]) > 1
    assert services.what_is_logged(person)["goals"][0]["plan_line"] == services.get_goals(person)["goals"][0]["plan_line"]


# ---------------------------------------------------------------- the export

SAID = {"lift_sets.csv": "set", "lift_session_metadata.csv": "lift_session", "cardio_entries.csv": "cardio_entry",
        "context_climbs.csv": "climb"}


def files_of(uid: int) -> dict[str, str]:
    return services.export_data(uid)["files"]


def read(text: str) -> list[dict]:
    return list(csv.DictReader(io.StringIO(text.removeprefix("\ufeff"))))


def brought_back(row: dict, level: str) -> dict:
    """The details of a file's row, by nothing but the names and kinds of the table: as an import reads them."""
    sent = {}
    for one in shapes.details_of(level):
        cell = row[one.name][1:] if row[one.name][:1] == "'" else row[one.name]
        if cell and one.kept == shapes.LABEL:
            [sent[one.name]] = csv.reader([cell], delimiter=";")
        elif cell:
            sent[one.name] = cell == "true" if one.kept == shapes.FLAG else cell
    found, err = details.check(level, sent, {"minutes": row["minutes"]} if level == "cardio_entry" else None)
    assert err is None, err
    return found


FULL = {"set": {"reps_left": 1.5, "warm_up": False, "side": "left", "rest_s": 90, "technique": ["paused", "close grip"], "setup": ['a; "b"', "=1+1"]},
        "lift_session": {"effort": 7.5, "minutes": 50, "gear": ["belt"]},
        "cardio_entry": {"effort": 0, "moving_min": 28.5, "climbed_m": 300, "gear": ["=x; y"], "route": ["river loop"], "match": ["Sam", "doubles"],
                         "result": ["won"]},
        "climb": {"climb": ["Big Red"], "style": ["slab", "crimps"]}}


def test_each_detail_is_a_column_that_reads_back_as_it_was_said(person):
    workout(person, ago(3), ("Bench Press", 60, 5, FULL["set"]), ("Bench Press", 60, 5), said=FULL["lift_session"], occurred_at=NOW,
            original_time="2026-11-13T09:00:00+00:00")
    workout(person, ago(4), ("Bench Press", 60, 5))
    ride(person, ago(3), 30, 5, FULL["cardio_entry"], occurred_at=NOW)
    ride(person, ago(4), 30, 5)
    climb(person, ago(4), "V", "V4", said=FULL["climb"])
    climb(person, ago(3), "V", "V4")
    files = files_of(person)
    for name, level in SAID.items():
        names, rows = [one.name for one in shapes.details_of(level)], read(files[name])
        assert list(rows[0])[-len(names):] == names, name
        assert sorted(filter(None, (brought_back(row, level) for row in rows)), key=str) == [FULL[level]], name
        assert sum(not any(row[n] for n in names) for row in rows) == len(rows) - 1, name  # with nothing said, blank
        assert f"  {name}" in files["README.txt"].partition("manifest.csv")[2]
    assert not any('{"' in text for name, text in files.items() if name in SAID)
    assert read(files["lift_sets.csv"])[0]["technique"] == "paused;close grip"
    assert read(files["lift_sets.csv"])[0]["warm_up"] == "false"
    # The start of each has a column of its own, there always.
    assert read(files["lift_session_metadata.csv"])[0]["occurred_at"] == read(files["cardio_metadata.csv"])[0]["occurred_at"] == NOW.isoformat()


def test_with_nothing_said_each_file_is_as_it_was(person, make_user):
    other = make_user(time_zone="UTC", created_at=NOW).id
    for uid, said in ((person, {}), (other, FULL)):
        workout(uid, ago(3), ("Bench Press", 60, 5, said.get("set")), said=said.get("lift_session"))
        ride(uid, ago(3), 30, 5, said.get("cardio_entry"))
        climb(uid, ago(3), "V", "V4", said=said.get("climb"))
    files = files_of(person)
    assert files["lift_sets.csv"].splitlines()[0] == "\ufeffsession_id,exercise,set_number,weight_kg,reps,time_s,distance_m"
    assert files["lift_session_metadata.csv"].splitlines()[0] == "\ufeffid,occurred_at,original_time,zone,revision"
    assert files["cardio_entries.csv"].splitlines()[0].endswith(",notes,logged_by,created_at,updated_at,deleted_at")
    assert files["context_climbs.csv"].splitlines()[0] == "\ufeffid,on_date,scale,grade,attempts,completed"
    assert "details" not in "".join(text.splitlines()[0] for name, text in files.items() if name.endswith(".csv"))
    assert files["README.txt"] == export._readme(export.FILE_WORDS, files)


def test_the_export_drops_no_detail_the_table_has_no_row_for_and_none_of_a_deleted_entry(person):
    _put(live.CardioEntry(user_id=person, date=ago(1), exercise_id=_ids()["Outdoor Run"], minutes=30, notes="", dedupe_key="k",
                          logged_by="web", deleted_at=NOW, details=json.dumps({"mood": "good", "effort": 4})))
    [row] = read(files_of(person)["cardio_entries.csv"])
    assert (row["mood"], row["effort"], row["gear"]) == ("good", "4", "")


def test_the_zip_is_the_same_as_the_files(person, tmp_path):
    a_record(person, 7, 30)
    files = files_of(person)
    token = export.SINK.set(tmp_path / "x.zip")
    try:
        services.export_data(person)
    finally:
        export.SINK.reset(token)
    with zipfile.ZipFile(tmp_path / "x.zip") as held:
        for name in (*SAID, "README.txt"):
            assert held.read(name).decode("utf-8") == files[name], name
        for name, level in SAID.items():
            names = ",".join(one.name for one in shapes.details_of(level))
            assert held.read(name).decode("utf-8").splitlines()[0].endswith(names), name


def test_an_earlier_version_gives_its_details_by_name(person):
    lift = _ids()["Bench Press"]
    before = {"notes": "", "details": details.dump({"effort": 6}), "sets": [[lift, 1, 60, 5, None, None, {"reps_left": 2}], [lift, 2, 60, 5, None, None]]}
    version = live.EntryVersion(user_id=person, kind="lift_session", entry_id=1, by="web", why="edit", before=json.dumps(before), created_at=NOW)
    text = export._before(version, {lift: "Bench Press"})
    held = json.loads(text)
    assert held["effort"] == 6 and "details" not in text and [s.get("reps_left") for s in held["sets"]] == [2, None]
    version.before = json.dumps({"notes": "", "details": None})
    assert json.loads(export._before(version, {})) == {"notes": ""}


def test_the_climbs_read_for_a_call_are_one_persons_and_nobody_can_change_them(person, make_user):
    other = make_user(time_zone="UTC", created_at=NOW).id
    climb(person, ago(1), "V", "V4")
    climb(other, ago(1), "V", "V5")
    with db.new_session() as s:
        first, second = (fields.load_climbs(s, s.get(live.User, uid), None, None) for uid in (person, other))
        assert ([r["grade"] for r in first], [r["grade"] for r in second]) == (["V4"], ["V5"])
        with pytest.raises(TypeError):
            first[0]["grade"] = "V9"
        assert not hasattr(first, "clear")
