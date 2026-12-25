"""Reads that grow no more (contract figures-phase-2, S6): an answer reads the lifts it is asked about, as columns; what it
has read it does not read again; and it asks as many queries for 10 years as for half a year. Made-up records in the
switched stores, written straight to them. No network, no clock but the test's: today is Thursday 17 December 2026."""
import random
from contextlib import contextmanager

import pytest
from sqlalchemy import event, select
from sqlalchemy.orm import selectinload

from app import db, mcp_server, metrics, services, shape_store, users
from app.fitness_store import ActivitySession, ActivitySet
from app.models import User
from app.services import compare, lifts
from tests.test_pieces_areas import Diary, ago, diary, switched  # noqa: F401 - fixtures
from tests.test_rebirth_memory import DAY, ok, person, site  # noqa: F401 - fixtures
from tests.test_web import seam, web_client  # noqa: F401 - fixtures

# One lift of each kind of bests, one with no added weight, and one of the person's own.
OF_REPS = ("Back Squat", "Bench Press", "Pull-Up", "Assisted Pull-Up", "Band Pull-Apart", "Tyre Flip")
OWN = "Tyre Flip"


def a_set(dice: random.Random, name: str) -> tuple:
    if name == "Plank":
        return name, dice.choice((0, 0, 10)), None, dice.choice((30, 45, 60, 90))
    if name == "Farmer's Carry":
        return name, dice.choice((24, 32, 36)), None, dice.choice((None, 45)), dice.choice((20, 40))
    kg = {"Pull-Up": (0, 0, 5), "Assisted Pull-Up": (-30, -20, -10, 0), "Band Pull-Apart": (0,)}.get(name, (0, 60, 80, 80, 82.5))
    return name, dice.choice(kg), dice.choice((1, 3, 5, 5, 8, 12, 15))


def filled(diary, n: int, seed: int) -> None:
    """n days with gaps, 2 sessions on some, sets of 2 lifts that take turns, a day after today, a workout with no set and
    a deleted one. The oldest are not logged first."""
    dice = random.Random(seed)
    diary.mine(OWN)
    whole = [*range(-2, n)]
    dice.shuffle(whole)
    for at in whole:
        for _ in range(dice.choice((0, 0, 1, 1, 2))):
            some = dice.sample((*OF_REPS, "Plank", "Farmer's Carry"), dice.choice((1, 2, 3)))
            session = diary.lift(ago(at), *(a_set(dice, dice.choice(some)) for _ in range(dice.choice((1, 4, 6)))),
                                 notes=dice.choice(("", "felt fine")))
            session.deleted_at = db.utcnow() if dice.random() < 0.05 else None
    diary.lift(ago(5))
    diary.save()


def said(diary, about: str, state: str, day) -> None:
    with db.session_scope() as s:
        s.add(shape_store.MODELS["day"](user_id=diary.uid, name=about, on_date=day, word=state, notes="", logged_by="web",
                                        dedupe_key="made up", zone="UTC", created_at=db.utcnow(), updated_at=db.utcnow()))


@contextmanager
def statements():
    """What is asked of the database, without the savepoints."""
    seen, engine = [], db.get_engine()

    def count(conn, cursor, statement, *more):
        if not statement.startswith(("SAVEPOINT", "RELEASE")):
            seen.append(statement)
    event.listen(engine, "before_cursor_execute", count)
    try:
        yield seen
    finally:
        event.remove(engine, "before_cursor_execute", count)


@contextmanager
def objects():
    """The stored sessions and sets that are made into objects."""
    made = []

    def count(target, context):
        made.append(type(target).__name__)
    for model in (ActivitySession, ActivitySet):
        event.listen(model, "load", count)
    try:
        yield made
    finally:
        for model in (ActivitySession, ActivitySet):
            event.remove(model, "load", count)


@pytest.fixture
def read(monkeypatch):
    """What lifts reads of the database: [(the names asked for, None for every lift, and the ids of the sets)]."""
    seen, real = [], lifts._read

    def counted(s, user_id, last_day, names, without=()):
        out = real(s, user_id, last_day, names, without)
        seen.append((None if names is None else set(names) - set(without), [x.id for t in out for x in t.sets]))
        return out
    monkeypatch.setattr(lifts, "_read", counted)
    return seen


def figures(uid: int, *show, **more) -> dict:
    return ok(mcp_server.figures_work([*show], more.pop("over", "all"), uid, **more))


# ================================================================ one home, on rows of columns

FIGURES = ("points", "logged", "last", "best_set", "reps_only", "bests", "rep_points", "time_points")


def part(whole: lifts.History, names: set[str]) -> dict:
    """What a history of these lifts has to be, from the one of every lift: its keys in their order too."""
    out = {key: [(name, held) for name, held in whole[key].items() if name in names] for key in FIGURES}
    out["sets"] = [(name, rows) for name, rows in whole.sets.items() if name in names]
    kept = [(t.id, [x for x in t.sets if x.exercise.name in names]) for t in whole["sessions"]]
    out["sessions"] = [(entry, sets) for entry, sets in kept if sets]
    return out


def as_part(held: lifts.History) -> dict:
    return {**{key: [*held[key].items()] for key in FIGURES}, "sets": [*held.sets.items()],
            "sessions": [(t.id, t.sets) for t in held["sessions"]]}


@pytest.mark.parametrize("seed", [1, 2, 3])
def test_a_history_of_some_lifts_is_their_part_of_the_whole_one(diary, seed):
    filled(diary, 150, seed)
    with db.new_session() as s:
        for today in (DAY, ago(-3), ago(20)):
            whole = lifts.history(s, diary.uid, today)
            assert set(whole["logged"]) == {*OF_REPS, "Plank", "Farmer's Carry"} and len(whole["bests"]) >= 4
            asked = [{name} for name in whole["logged"]] + [{"Back Squat", "Plank"}, {OWN, "Deadlift", "Bench Press"}]
            for names in asked:
                for last_day in (None, ago(60)):
                    whole = lifts.history(s, diary.uid, today, last_day)
                    held = lifts.history(s, diary.uid, today, last_day, names)
                    assert as_part(held) == part(whole, names), (today, names, last_day)
        nothing = lifts.history(s, diary.uid, DAY, names=())
        assert not nothing.sets and not any(nothing.values())


def test_a_row_is_read_as_the_stored_session_is_and_none_is_made_an_object(diary):
    filled(diary, 60, 4)
    with db.new_session() as s, objects() as made:
        held = lifts.history(s, diary.uid, DAY)["sessions"]
        assert not made
        stored = sorted(s.scalars(select(ActivitySession).where(
            ActivitySession.user_id == diary.uid, ActivitySession.deleted_at.is_(None)).options(
            selectinload(ActivitySession.sets).selectinload(ActivitySet.exercise))),
            key=lambda t: metrics.order_key(t.date, t.id, DAY))
        assert [lifts.session_dict(t) for t in held] == [lifts.session_dict(t) for t in stored] and len(held) > 30
        assert lifts.records(held) == lifts.records(stored)
        assert [lifts.set_rows(t) for t in held] == [lifts.set_rows(t) for t in stored]


# ================================================================ nothing twice in one answer

def test_a_lift_asked_for_later_is_joined_to_those_read_before(diary, read):
    filled(diary, 150, 5)
    with db.new_session() as s:
        fresh = {day: lifts.history(s, diary.uid, DAY, day) for day in (None, ago(40))}
        two = lifts.history(s, diary.uid, DAY, names={"Back Squat", "Plank"})
        read.clear()
        lifts.once(s, diary.uid, DAY, {"Back Squat"})
        assert as_part(lifts.once(s, diary.uid, DAY, {"Plank"})) == as_part(two)
        for day, whole in fresh.items():
            assert as_part(lifts.once(s, diary.uid, DAY, None, day)) == as_part(whole)
        lifts.once(s, diary.uid, DAY, {"Bench Press"}, ago(9))
    assert [names for names, _ in read] == [{"Back Squat"}, {"Plank"}, None]
    ids = [n for _, some in read for n in some]
    assert len(ids) == len(set(ids)) == sum(len(t.sets) for t in fresh[None]["sessions"])


SHOWN = (["bench press"], ["bench press", "squat", "tyre flip"], ["bench press", "body"], ["progress", "squat"], ["sleep by bests"],
         ["bench press by sleep"], ["bench press this month against last month"], ["squat to 140 kg"], ["squat", "goals"])


@pytest.mark.parametrize("over", ["all", "last month"])
def test_an_answer_reads_no_set_of_a_lift_twice(diary, read, over):
    filled(diary, 150, 6)
    for n in range(0, 150, 2):
        diary.measure(ago(n), "sleep_hours", 7 + n % 3)
    diary.save()
    ok(services.set_goal(diary.uid, {"kind": "lift", "exercise": "Back Squat", "target_value": 160, "target_date": "2027-06-01"}, "web"))
    for show in SHOWN:
        read.clear()
        figures(diary.uid, *show, over=over)
        ids = [n for _, some in read for n in some]
        assert ids and len(ids) == len(set(ids)), show


def test_an_answer_reads_the_lifts_it_is_asked_about_and_no_other(diary, read):
    filled(diary, 150, 7)
    for n in range(150):
        diary.weigh(ago(n), 82 - n % 5 / 10)
        diary.eat(ago(n), 2200 + n % 9)
    diary.save()
    for show, over, names in ((["bench press"], "all", {"Bench Press"}), (["bench press"], "last month", {"Bench Press"}),
                              (["bench press to 120 kg"], "all", {"Bench Press"}), (["weight"], "all", None),
                              (["weight to 75 kg"], "all", None), (["food this month against last month"], "all", None)):
        read.clear()
        figures(diary.uid, *show, over=over)
        assert set().union(*(asked for asked, _ in read)) == (names or set()), show


def test_the_days_of_a_thing_are_taken_from_its_whole_record_where_that_is_read(diary):
    """The same figures as a read of those days alone, and not one more query."""
    filled(diary, 90, 8)
    for n in range(-1, 90):
        diary.eat(ago(n), 2100 + n, protein=100 + n) if n % 4 else None
        diary.weigh(ago(n), 80 + n % 7 / 10)
        diary.measure(ago(n), "water_ml", 1500 + n)
        diary.cardio(ago(n), "Outdoor Run" if n % 2 else "Outdoor Cycling", 30 + n % 5, 5) if n % 3 == 0 else None
        diary.climb(ago(n), "V3", completed=bool(n % 2)) if n % 5 == 0 else None
    diary.save()
    for about, state, n in (("food", "nothing", 12), ("food", "part", 9), ("training", "trained", 11), ("training", "rest", 13)):
        said(diary, about, state, ago(n))
    spans = ((ago(27), DAY), (ago(40), ago(8)), (None, ago(8)))
    with db.new_session() as s:
        user = s.get(User, diary.uid)
        assert users.today_for(user) == DAY
        for name in ("food", "protein", "weight", "water", "cardio", "activity:run", "workouts", "sets", "volume", "climbs", "bests"):
            alone = []
            for first, last in spans:
                with db.new_session() as other:
                    alone.append([dict(x) for x in compare.amounts(other, other.get(User, diary.uid), name, first, last, today=DAY)])
            whole = compare.amounts(s, user, name, None, DAY, today=DAY)
            assert whole[0], name
            with statements() as asked:
                taken = [[dict(x) for x in compare.amounts(s, user, name, first, last, today=DAY)] for first, last in spans]
            assert [[[*x.items()] for x in both] for both in taken] == [[[*x.items()] for x in both] for both in alone], name
            assert not asked, name


# ================================================================ as many queries for 10 years as for half a year

def lived(diary, first: int, last: int) -> None:
    """The days from first to last days ago, with something of every kind."""
    for n in range(first, last):
        on = ago(n)
        if n % 2 == 0:
            for lift in ("Back Squat", "Bench Press"):
                diary.lift(on, *((lift, 60 + n % 11, 5), (lift, 62.5, 4)))
        diary.eat(on, 2000 + n % 300, protein=120)
        diary.weigh(on, 82 + n % 9 / 10)
        diary.measure(on, "sleep_hours", 7)
        if n % 3 == 0:
            diary.cardio(on, "Outdoor Run", 30, 5)
        if n % 40 == 0:
            diary.climb(on, "V3")
    diary.save()


def test_10_years_ask_no_more_queries_and_make_no_more_objects_than_half_a_year(site):
    client, _, uid, _ = site
    diary = Diary(uid)
    lived(diary, 0, 182)
    for lift, kg in (("Back Squat", 140), ("Bench Press", 120)):
        ok(services.set_goal(uid, {"kind": "lift", "exercise": lift, "target_value": kg, "target_date": "2027-06-30"}, "web"))
    ok(services.set_goal(uid, {"kind": "bodyweight", "target_value": 76, "target_date": "2027-06-30"}, "web"))
    today = DAY.isoformat()

    def page():
        assert client.get(f"/day/{today}").status_code == 200
        return {}
    most_read = {"get_log": lambda: services.get_log(uid, today, 14), "get_trends": lambda: services.get_trends(uid),
                 "Back Squat": lambda: figures(uid, "Back Squat"), "weight": lambda: figures(uid, "weight"),
                 "food": lambda: figures(uid, "food"), "get_goals": lambda: services.get_goals(uid),
                 "get_progress": lambda: services.get_progress(uid, "Back Squat"),
                 "what_is_logged": lambda: services.what_is_logged(uid),
                 "get_data": lambda: services.get_data(uid, {"area": "lift_sets", "limit": 200}), "the day page": page}

    def counted() -> dict[str, tuple[int, int]]:
        """Its queries, and the stored sessions and sets it makes objects of: none but the last 4 weeks' of get_trends."""
        out = {}
        for name, answer in most_read.items():
            answer()  # what a first call alone reads is not of the record
            with statements() as asked, objects() as made:
                ok(answer())
            out[name] = len(asked), len(made)
        return out
    few = counted()
    lived(diary, 182, 3650)
    assert counted() == few
