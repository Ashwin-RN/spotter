"""The areas of the body and how a lift moved (Stage 10, the page contract, T6 and T14), on made-up records in the switched
stores. Every figure expected here is worked out by hand from the entries above it. No network, no clock but the test's."""
import shutil
from datetime import date, timedelta
from decimal import Decimal
from functools import cache

import pytest
from sqlalchemy import select

from app import config, db, exercises, fitness_store, formatting, measure_store, metrics, rules, weight_store
from app.models import Exercise, User
from app.services import areas, data, exercises_own as own_ex, lifts
from tests.conftest import TEST_DIR
from tests.test_rebirth_memory import DAY, NOW, _migrated, _switch, _switch_memory, _use, ok, person  # noqa: F401 - fixtures


@cache
def switched_file():
    """A migrated database with every store switched and no account, built once a run: each test has a copy of its own."""
    url = _migrated(TEST_DIR, "pieces.db")
    _switch(url)
    _switch_memory(url)
    return TEST_DIR / "pieces.db"


@pytest.fixture
def switched(tmp_path, monkeypatch):
    previous = config.get_settings()
    copy = shutil.copyfile(switched_file(), tmp_path / "pieces.db")
    try:
        yield _use(f"sqlite:///{copy.as_posix()}", monkeypatch)
    finally:
        db.dispose()
        config.use_settings(previous)


def ago(n: int) -> date:
    return DAY - timedelta(days=n)


class Diary:
    """One account's entries, written straight to the switched stores: many in one go, on any day."""

    def __init__(self, uid: int):
        self.uid, self.rows = uid, []
        with db.new_session() as s:
            self.ids = {e.name: e.id for e in s.scalars(select(Exercise).where(Exercise.user_id.is_(None)))}

    def mine(self, name: str, records: str = "reps", linked: str | None = None, kind: str = "lift") -> int:
        out = ok(own_ex.create(self.uid, name, None if kind == "cardio" else records, linked, kind=kind))
        self.ids[name] = out["exercise"]["id"]
        return self.ids[name]

    def lift(self, day: date, *sets, notes: str = ""):
        """One session. A set: (lift, weight_kg, reps) or (lift, weight_kg, None, time_s, distance_m)."""
        session = fitness_store.ActivitySession(user_id=self.uid, date=day, notes=notes, logged_by="claude",
                                                dedupe_key="made up")
        seen: dict[str, int] = {}
        for name, weight, reps, *rest in sets:
            seen[name] = seen.get(name, 0) + 1
            time_s, distance_m = (rest + [None, None])[:2]
            session.sets.append(fitness_store.ActivitySet(
                user_id=self.uid, exercise_id=self.ids[name], set_number=seen[name], weight_kg=weight, reps=reps,
                time_s=time_s, distance_m=distance_m))
        return self._add(session)

    def cardio(self, day: date, activity: str, minutes: float, km: float | None = None):
        return self._add(fitness_store.ActivityCardio(
            user_id=self.uid, date=day, exercise_id=self.ids[activity], minutes=minutes, distance_km=km, notes="",
            logged_by="claude", dedupe_key="made up"))

    def climb(self, day: date, grade: str, scale: str = "V", attempts: int = 1, completed: bool = True):
        return self._add(fitness_store.ActivityClimb(
            user_id=self.uid, date=day, scale=scale, grade=grade, attempts=attempts, completed=completed, notes="",
            logged_by="claude", dedupe_key="made up"))

    def eat(self, day: date, kcal: float, food: str = "Dal", meal: str = "lunch", protein: float | None = None):
        return self._add(fitness_store.FoodLog(
            user_id=self.uid, date=day, meal=meal, description=food, kcal=kcal, source="typed", estimated=False,
            protein_g=protein, notes="", logged_by="claude", dedupe_key="made up"))

    def weigh(self, day: date, kg: float):
        return self._add(weight_store.Weight(
            user_id=self.uid, date=day, kg=kg, zone="UTC", original_value=str(kg), original_unit="kg", notes="",
            logged_by="claude", dedupe_key="made up", revision=1, created_at=NOW, updated_at=NOW))

    def measure(self, day: date, kind: str, value: float):
        unit = rules.MEASUREMENTS[kind][0]
        return self._add(measure_store.Event(
            user_id=self.uid, date=day, kind=kind, mode="total", value=value, unit=unit, original_value=str(value),
            original_unit=unit, zone="UTC", notes="", logged_by="claude", dedupe_key="made up", revision=1,
            created_at=NOW, updated_at=NOW))

    def _add(self, row):
        self.rows.append(row)
        return row

    def save(self):
        with db.session_scope() as s:
            for model, kind in ((weight_store.Weight, "bodyweight"), (measure_store.Event, measure_store.DOMAIN)):
                rows = [r for r in self.rows if isinstance(r, model)]
                if rows:
                    for row, new_id in zip(rows, weight_store.allocate_many(s, kind, len(rows))):
                        row.id = new_id
            s.add_all(self.rows)
        self.rows = []
        return self


@pytest.fixture
def diary(person):
    return Diary(person)


def moved(uid, name, first, last=DAY, today=DAY):
    with db.new_session() as s:
        return lifts.moved(lifts.history(s, uid, today), name, first, last)


def end(value, **terms):
    """One end of a move, without the measure it is in."""
    return value, terms or None


def ends(out):
    """(measure, then, now, change), each end as (value, its terms)."""
    then, now = ((x and (x["value"], x["terms"])) for x in (out["then"], out["now"]))
    return out["measure"], then, now, out["change"]


# ================================================================ two windows that never overlap

def spans(first, last, logged_first=ago(5000)):
    got = metrics.windows(first, last, logged_first)
    return got and [((a - last).days, (b - last).days) for a, b in got]


@pytest.mark.parametrize("days, earlier, recent", [
    (1, (-1, -1), (0, 0)), (7, (-13, -7), (-6, 0)), (27, (-53, -27), (-26, 0)), (28, (-55, -28), (-27, 0)),
    (35, (-62, -35), (-27, 0)), (84, (-111, -84), (-27, 0)), (364, (-391, -364), (-27, 0)),
])
def test_a_periods_windows_are_its_last_days_and_the_days_before_it_began(days, earlier, recent):
    assert spans(DAY - timedelta(days=days - 1), DAY) == [earlier, recent]
    assert spans(ago(500) - timedelta(days=days - 1), ago(500)) == [earlier, recent]  # a period long over


@pytest.mark.parametrize("record, earlier, recent", [
    (2, (-1, -1), (0, 0)), (3, (-2, -2), (-1, 0)), (20, (-19, -10), (-9, 0)), (21, (-20, -11), (-10, 0)),
    (55, (-54, -28), (-27, 0)), (56, (-55, -28), (-27, 0)), (57, (-56, -29), (-27, 0)), (3650, (-3649, -3622), (-27, 0)),
])
def test_all_compares_the_first_days_with_the_last_and_cuts_a_short_record_in_two(record, earlier, recent):
    assert spans(None, DAY, DAY - timedelta(days=record - 1)) == [earlier, recent]


def test_no_two_windows_share_a_day_whatever_the_period():
    for days in range(1, 400):
        for got in (metrics.windows(ago(days - 1), DAY, ago(999)), metrics.windows(None, DAY, ago(days - 1))):
            if got is None:
                assert days == 1
                continue
            (a, b), (c, d) = got
            assert a <= b < c <= d == DAY


def test_a_record_of_one_day_has_nothing_to_compare():
    assert metrics.windows(None, DAY, DAY) is None and metrics.windows(None, DAY, DAY + timedelta(days=1)) is None


# ================================================================ how a lift moved

def test_at_12_weeks_and_a_year_it_is_what_get_progress_says(diary):
    """Each edge of how_moved's own windows holds a session, and a day past each edge a better one."""
    for n, kg in ((0, 90), (27, 95), (28, 140), (83, 130), (84, 80), (111, 85), (112, 150), (363, 160), (364, 70), (391, 75),
                  (392, 170)):
        diary.lift(ago(n), ("Bench Press", kg, 1))
    diary.save()
    with db.new_session() as s:
        history = lifts.history(s, diary.uid, DAY)
    was = metrics.how_moved(history["points"]["Bench Press"], DAY)
    for days, then, change in ((84, "twelve_weeks_ago", "change_12_weeks"), (364, "a_year_ago", "change_1_year")):
        got = lifts.moved(history, "Bench Press", ago(days - 1), DAY)
        assert (got["now"]["value"], got["then"]["value"], got["change"]) == (was["now"], was[then], was[change])
        assert got["estimated"] and got["measure"] == "estimated_max" and got["unit"] == "kg" and got["better"] == "up"
    assert (was["now"], was["twelve_weeks_ago"], was["a_year_ago"]) == (95, 85, 75)


@pytest.mark.parametrize("days", [7, 28, 35, 84, 364, None])
def test_each_kind_of_lift_moves_by_its_own_measure(diary, days):
    first = None if days is None else ago(days - 1)
    then = ago(700) if days is None else ago(days)  # the last day of the earlier window, or the record's first
    before = [("Back Squat", 100, 5), ("Assisted Pull-Up", -25, 8), ("Band Pull-Apart", 0, 12), ("Plank", 0, None, 60),
              ("Farmer's Carry", 32, None, 30, 40)]
    after = [("Back Squat", 110, 5), ("Assisted Pull-Up", -20, 6), ("Band Pull-Apart", 0, 15), ("Plank", 0, None, 75),
             ("Farmer's Carry", 36, None, 30, 40)]
    diary.lift(then, *before)
    diary.lift(DAY, *after)
    diary.save()
    with db.new_session() as s:
        history = lifts.history(s, diary.uid, DAY)
    got = {name: lifts.moved(history, name, first, DAY) for name, *_ in before}
    assert {name: ends(out) for name, out in got.items()} == {
        "Back Squat": ("estimated_max", end(116.67), end(128.33), 11.66),
        "Assisted Pull-Up": ("least_help", end(25), end(20), -5),
        "Band Pull-Apart": ("most_reps", end(12), end(15), 3),
        "Plank": ("longest_hold", end(60), end(75), 15),
        "Farmer's Carry": ("heaviest_load", end(32, distance_m=40), end(36, distance_m=40), 4)}
    assert [out["unit"] for out in got.values()] == ["kg", "kg", "reps", "s", "kg"]
    assert [out["better"] for out in got.values()] == ["up", "down", "up", "up", "up"]
    assert [out["estimated"] for out in got.values()] == [True, False, False, False, False]
    assert all((out["first_logged"], out["last_done"]) == (then, DAY) for out in got.values())


def test_nothing_in_the_last_window_gives_the_last_time_and_no_change(diary):
    diary.lift(ago(100), ("Back Squat", 60, 1))
    diary.lift(ago(40), ("Back Squat", 80, 1), ("Back Squat", 70, 1))
    diary.save()
    got = moved(diary.uid, "Back Squat", ago(83))
    assert (got["now"], got["change"], got["last_done"]) == (None, None, ago(40))
    assert (got["last"]["value"], got["last"]["measure"]) == (80, "estimated_max")
    assert got["then"]["value"] == 60


def test_nothing_in_the_earlier_window_gives_the_first_time_and_no_change(diary):
    diary.lift(ago(38), ("Back Squat", 60, 1))
    diary.lift(ago(2), ("Back Squat", 80, 1))
    diary.save()
    got = moved(diary.uid, "Back Squat", ago(83))
    assert (got["then"], got["change"], got["first_logged"], got["now"]["value"]) == (None, None, ago(38), 80)


def test_a_lift_never_logged_has_no_figure(diary):
    diary.lift(ago(3), ("Back Squat", 60, 5))
    diary.save()
    got = moved(diary.uid, "Bench Press", ago(83))
    assert [got[k] for k in ("now", "then", "last", "change", "last_done", "first_logged")] == [None] * 6
    assert moved(diary.uid, "Back Squat", ago(83), last=ago(4))["first_logged"] is None  # not yet, on that day


@pytest.mark.parametrize("record", [1, 20, 21, 55, 56])
def test_all_over_a_record_of(diary, record):
    """A session a day, each 1 kg heavier: each window's best is its own last day's."""
    for n in range(record):
        diary.lift(ago(record - 1 - n), ("Back Squat", 100 + n, 1))
    diary.save()
    got = moved(diary.uid, "Back Squat", None)
    half = min(record // 2, 28)
    assert got["now"]["value"] == 100 + record - 1
    if record == 1:
        assert got["then"] is None and got["change"] is None
    else:
        assert got["then"]["value"] == 100 + half - 1 and got["change"] == record - half


def test_a_period_that_ended_last_month_reads_nothing_after_it(diary):
    for n, kg in ((130, 60), (60, 80), (35, 90), (20, 200), (0, 210)):
        diary.lift(ago(n), ("Back Squat", kg, 1))
    diary.save()
    got = moved(diary.uid, "Back Squat", ago(115), last=ago(32))
    assert ends(got) == ("estimated_max", end(60), end(90), 30) and got["last_done"] == ago(35)


def test_an_entry_dated_after_today_counts_as_todays(diary):
    """A change of time zone can leave one there: it is the latest, as everywhere else."""
    diary.lift(ago(100), ("Back Squat", 60, 1))
    diary.lift(DAY + timedelta(days=1), ("Back Squat", 80, 1))
    diary.save()
    assert ends(moved(diary.uid, "Back Squat", ago(83))) == ("estimated_max", end(60), end(80), 20)
    assert moved(diary.uid, "Back Squat", ago(84), last=ago(1))["now"] is None


def test_what_a_standard_lift_is_measured_by(diary):
    """Sets of 12 reps have no estimated max: the heaviest weight. With no added weight: the most reps."""
    diary.lift(ago(90), ("Back Squat", 60, 12), ("Back Squat", 55, 15), ("Pull-Up", 0, 8))
    diary.lift(ago(1), ("Back Squat", 70, 12), ("Pull-Up", 0, 10), ("Pull-Up", 0, 9))
    diary.save()
    assert ends(moved(diary.uid, "Back Squat", ago(83))) == ("heaviest_weight", end(60), end(70), 10)
    got = moved(diary.uid, "Pull-Up", ago(83))
    assert ends(got) == ("most_reps", end(8), end(10), 2) and got["unit"] == "reps" and not got["estimated"]


def test_two_measures_are_two_facts_and_no_change(diary):
    """A pull-up with weight now and none before, a squat of 12 reps before: both ends are said, each in its own measure."""
    diary.lift(ago(90), ("Pull-Up", 0, 8), ("Back Squat", 60, 12))
    diary.lift(ago(1), ("Pull-Up", 10, 5), ("Back Squat", 60, 5))
    diary.save()
    for name, was, now in (("Pull-Up", ("most_reps", 8), 11.67), ("Back Squat", ("heaviest_weight", 60), 70)):
        got = moved(diary.uid, name, ago(83))
        assert (got["measure"], got["now"]["value"], got["change"]) == ("estimated_max", now, None)
        assert (got["then"]["measure"], got["then"]["value"]) == was


def test_a_hold_is_compared_at_one_weight_alone(diary):
    diary.lift(ago(90), ("Plank", 20, None, 60))
    diary.lift(ago(1), ("Plank", 0, None, 75), ("Plank", 30, None, 90))
    diary.save()
    assert ends(moved(diary.uid, "Plank", ago(83))) == ("longest_hold", end(60, weight_kg=20), end(75), None)


def test_a_carry_is_compared_over_one_distance_alone(diary):
    diary.lift(ago(90), ("Farmer's Carry", 40, None, 30, 20), ("Sled Push", 80, None, 20, 20))
    diary.lift(ago(1), ("Farmer's Carry", 36, None, 30, 40), ("Sled Push", 100, None, 20, 20))
    diary.save()
    assert ends(moved(diary.uid, "Farmer's Carry", ago(83))) == (
        "heaviest_load", end(40, distance_m=20), end(36, distance_m=40), None)
    assert ends(moved(diary.uid, "Sled Push", ago(83))) == (
        "heaviest_load", end(80, distance_m=20), end(100, distance_m=20), 20)


@pytest.mark.parametrize("linked", [None, "Back Squat"])
def test_a_lift_of_the_persons_own_goes_by_what_it_records_and_is_never_mixed(diary, linked):
    """Linked to a squat or to nothing: a timed one is a hold, and the squat's own sets are not in it."""
    diary.mine("Wall Sit Of Mine", "time", linked)
    diary.mine("Sandbag Walk", "distance and time")
    diary.mine("Odd Squat", "reps", linked)
    diary.lift(ago(90), ("Wall Sit Of Mine", 0, None, 40), ("Sandbag Walk", 0, None, 60, 50), ("Odd Squat", 50, 1),
               ("Back Squat", 200, 1))
    diary.lift(ago(1), ("Wall Sit Of Mine", 0, None, 50), ("Sandbag Walk", 0, None, 60, 80), ("Odd Squat", 55, 1),
               ("Back Squat", 210, 1))
    diary.save()
    assert ends(moved(diary.uid, "Wall Sit Of Mine", ago(83))) == ("longest_hold", end(40), end(50), 10)
    assert ends(moved(diary.uid, "Odd Squat", ago(83))) == ("estimated_max", end(50), end(55), 5)
    # Carried with no load at both ends, "0 kg" says nothing: the distance does.
    assert ends(moved(diary.uid, "Sandbag Walk", ago(83))) == ("longest_distance", end(50), end(80), 30)


# ================================================================ the areas

def body(uid, first=ago(83), last=DAY, area=None):
    with db.new_session() as s:
        return areas.areas(s, s.get(User, uid), first, last, today=DAY, area=area)


def row(out, name):
    return next(a for a in out["areas"] if a["area"] == name)


def test_a_set_counts_once_for_an_area_at_the_most_it_counts_there(diary):
    """A squat works the quadriceps in full and the hamstrings at half: 1 for the thighs, never 1.5. A deadlift works the
    hamstrings and the quadriceps at half: 0.5 for them, once."""
    diary.lift(ago(3), ("Back Squat", 100, 5), ("Back Squat", 100, 5), ("Deadlift", 120, 5), ("Deadlift", 120, 5),
               ("Deadlift", 120, 5))
    diary.save()
    squat, deadlift = exercises.MUSCLES["Back Squat"], exercises.MUSCLES["Deadlift"]
    thighs = exercises.AREAS["thighs"]
    assert sum(squat.get(m, 0) for m in thighs) > max(squat.get(m, 0) for m in thighs) == 1  # the case is there
    assert sum(deadlift.get(m, 0) for m in thighs) > max(deadlift.get(m, 0) for m in thighs) == 0.5
    out = body(diary.uid)
    got = row(out, "thighs")
    assert got["sets"] == 3.5 and got["last_trained"] == ago(3)
    assert [(x["name"], x["sets"], x["sessions"]) for x in got["lifts"]] == [("Back Squat", 2, 1)]
    assert got["half"] == [{"name": "Deadlift", "sets": 3}]
    assert out["muscles"]["quadriceps"] == 2 * squat["quadriceps"] + 3 * deadlift.get("quadriceps", 0)


def test_the_figures_numbers_are_get_datas_own(diary):
    diary.mine("Odd Squat", linked="Back Squat")
    for n, name in enumerate(["Back Squat", "Bench Press", "Deadlift", "Pull-Up", "Plank", "Odd Squat", "Overhead Press"]):
        diary.lift(ago(n * 5), *[(name, 0 if name in ("Pull-Up", "Plank") else 40, *((None, 30) if name == "Plank" else (5,)))]
                   * (n + 1))
    diary.save()
    asked = data.get_data(diary.uid, {"area": "lift_sets", "group_by": ["muscle"], "totals": {"sets": ["sum"]},
                                      "from_date": ago(83).isoformat()})
    out = body(diary.uid)["muscles"]
    assert {m: n for m, n in out.items() if n} == dict(asked["rows"]) and set(out) == set(exercises.MUSCLE_NAMES)


def test_every_area_is_there_in_its_order_and_a_muscle_is_in_one(diary):
    out = body(diary.uid)
    assert [a["area"] for a in out["areas"]] == list(exercises.AREAS)
    assert all((a["sets"], a["last_trained"], a["lifts"], a["half"]) == (0, None, [], []) for a in out["areas"])


def test_the_legs_are_three_areas_together_and_a_set_still_counts_once(diary):
    diary.lift(ago(3), ("Back Squat", 100, 5), ("Deadlift", 120, 5))
    diary.measure(ago(3), "hips", 97)
    diary.measure(ago(3), "thigh", 58)
    diary.save()
    [legs] = body(diary.uid, area="legs")["areas"]
    muscles = [m for a in exercises.WIDER["legs"] for m in exercises.AREAS[a]]
    assert legs["sets"] == sum(max(exercises.MUSCLES[lift].get(m, 0) for m in muscles) for lift in ("Back Squat", "Deadlift"))
    assert [t["kind"] for t in legs["tape"]] == ["hips", "thigh"]


def test_an_exercise_of_their_own_counts_by_its_link_and_with_none_is_named(diary):
    diary.mine("Odd Squat", linked="Back Squat")
    diary.mine("Sandbag Walk", "distance and time")
    diary.lift(ago(3), ("Odd Squat", 40, 5), ("Sandbag Walk", 20, None, 60, 50), ("Sandbag Walk", 20, None, 60, 50))
    diary.save()
    out = body(diary.uid)
    assert row(out, "thighs")["sets"] == 1 and row(out, "thighs")["lifts"][0]["name"] == "Odd Squat"
    assert out["no_muscle"] == [{"name": "Sandbag Walk", "sets": 2}]
    assert sum(a["sets"] for a in out["areas"] if a["area"] not in ("thighs", "hips", "calves", "back")) == 0


def test_only_the_periods_sets_and_only_this_persons(diary, make_user):
    other = Diary(make_user(time_zone="UTC").id)
    for one in (diary, other):
        one.lift(ago(84), ("Bench Press", 60, 5))
        one.lift(ago(83), ("Bench Press", 60, 5))
        one.lift(ago(10), ("Bench Press", 60, 5))
        one.lift(ago(2), ("Bench Press", 60, 5))
        one.lift(DAY + timedelta(days=1), ("Bench Press", 60, 5))
        one.measure(ago(1), "chest", 100)
        one.save()
    assert row(body(diary.uid), "chest")["sets"] == 4  # one dated after today is today's
    assert row(body(diary.uid, last=ago(1)), "chest")["sets"] == 3
    assert row(body(diary.uid, first=None), "chest")["sets"] == 5
    assert len(row(body(diary.uid), "chest")["tape"][0]["points"]) == 1


def tape(uid, kind="waist", first=ago(83), last=DAY):
    with db.new_session() as s:
        return areas.readings(s, uid, kind, first, last, today=DAY)


def test_a_tapes_change_is_worked_out_before_it_is_rounded(diary):
    diary.measure(ago(200), "waist", 90)
    diary.measure(ago(80), "waist", 84.01)
    diary.measure(ago(40), "waist", 85)
    diary.measure(ago(1), "waist", 84.04)
    diary.measure(ago(20), "hips", 97)
    diary.save()
    got = tape(diary.uid)
    assert got["points"] == [(ago(80), 84.01), (ago(40), 85), (ago(1), 84.04)] and got["before"] == (ago(200), 90)
    assert got["change"] == Decimal("0.03") and formatting.is_zero(got["change"], "cm")
    one = tape(diary.uid, "hips")
    assert (one["points"], one["before"], one["change"]) == ([(ago(20), 97)], None, None)
    none = tape(diary.uid, first=ago(30), last=ago(2))
    assert (none["points"], none["before"], none["change"]) == ([], (ago(40), 85), None)
    assert tape(diary.uid, "chest") == {"kind": "chest", "points": [], "before": None, "change": None}
