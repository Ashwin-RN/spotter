"""Stage 11, B4: one function for one job. Whether a stated time falls on the stated day (common.stated_time), whether
a caller's revision is the entry's own (fitness_store.stale), and the insert and the trim of a kept version
(common.add_version). Each answers for every kind that asks it, word for word as each kind's own copy did."""

import json
from datetime import timedelta
from pathlib import Path

import pytest
from sqlalchemy import select

from app import db, fitness_store, services
from app.models import EntryVersion, Exercise, SavedFood, entry_models
from app.services import common, context_activity, exercises_own
from tests.test_rebirth_memory import DAY, ok, person, switched  # noqa: F401 - fixtures: every store switched

ON = DAY.isoformat()  # 2026-12-17; the clock is 12:00 UTC
APP = Path(common.__file__).resolve().parents[1]
WRONG_TIME = {"error": "invalid_date", "message": "The time does not match this local day.",
              "fix": "Give its UTC offset."}
SQUAT = [{"exercise": "Back Squat", "weight_kg": 60, "reps": 5}]
WORDS = {"bodyweight": "reading", "measurement": "measurement", "lift_session": "entry", "cardio_entry": "entry",
         "food_entry": "entry", "climb": "entry"}
CHANGES = {"bodyweight": {"kg": 80.5}, "measurement": {"value": 91}, "lift_session": {"notes": "belt"},
           "cardio_entry": {"minutes": 31}, "food_entry": {"kcal": 210}, "climb": {"attempts": 3}}


def timed(uid, kind, at):
    """One entry of ON logged with a stated time."""
    said = {"date": ON, "occurred_at": at, "allow_repeat": True}
    if kind == "bodyweight":
        return services.log_bodyweight(uid, {"kg": 80, "mode": "reading", **said}, "claude")
    if kind == "measurement":
        return services.log_measurement(uid, {"kind": "water_ml", "value": 250, "mode": "increment", **said}, "claude")
    return services.log_cardio(uid, {"exercise": "Outdoor Run", "minutes": 30, **said}, "claude")


def make(uid, kind) -> int:
    if kind == "bodyweight":
        return ok(services.log_bodyweight(uid, {"kg": 80, "date": ON}, "web"))["id"]
    if kind == "measurement":
        return ok(services.log_measurement(uid, {"kind": "hips", "value": 90, "date": ON}, "web"))["id"]
    if kind == "lift_session":
        return ok(services.log_lifts(uid, {"date": ON, "sets": SQUAT}, "web"))["id"]
    if kind == "cardio_entry":
        return ok(services.log_cardio(uid, {"exercise": "Outdoor Run", "minutes": 30, "date": ON}, "web"))["id"]
    if kind == "food_entry":
        eaten = {"description": "Dal", "kcal": 200}
        return ok(services.log_food(uid, {"date": ON, "entries": [eaten]}, "web"))["entries"][0]["id"]
    return context_activity.record_climb(uid, on=DAY, scale="V", grade="V3", attempts=2, completed=True,
                                         key="one-climb", approved=True)["id"]


def kept(table, uid, kind, entry_id) -> list[dict]:
    """The versions of one row in one table, oldest first."""
    with db.new_session() as s:
        return [json.loads(x) for x in s.scalars(select(table.before).where(
            table.user_id == uid, table.kind == kind, table.entry_id == entry_id).order_by(table.id))]


# ---------------------------------------------------------------- a stated time

@pytest.mark.parametrize("kind", ["bodyweight", "measurement", "cardio_entry"])
def test_a_stated_time_is_judged_the_same_for_a_weigh_in_a_measurement_and_cardio(switched, make_user, kind):
    """The day is the person's own: 20:00 UTC on the 16th is the 17th in Kolkata and the 16th in UTC."""
    kolkata, utc = make_user(time_zone="Asia/Kolkata").id, make_user(time_zone="UTC").id
    for wrong in ("", "not a time", 5, [], ON, f"{ON}T07:10:00", "2026-12-16T07:10:00+05:30",
                  "0001-01-01T00:00:00+14:00", "2026-12-17T20:00:00+00:00"):
        assert timed(kolkata, kind, wrong) == WRONG_TIME, wrong
    assert timed(utc, kind, "2026-12-16T20:00:00+00:00") == WRONG_TIME
    ok(timed(kolkata, kind, "2026-12-16T20:00:00+00:00"))
    ok(timed(utc, kind, f"{ON}T07:10:00+00:00"))
    ok(timed(utc, kind, None))


# ---------------------------------------------------------------- a caller's revision

@pytest.mark.parametrize("kind", WORDS)
def test_a_wrong_revision_is_refused_in_the_kinds_own_word_wherever_it_is_sent(person, kind):
    entry_id = make(person, kind)
    refused = {"error": "stale_revision", "message": f"This {WORDS[kind]} changed.",
               "fix": "Read it again before making a change."}

    def edit(revision):
        return services.edit_entry(person, kind, entry_id, {**CHANGES[kind], "revision": revision}, "web")

    def undo(revision):
        return services.restore_entry(person, kind, entry_id, "web", True, revision)

    def delete(revision):
        return services.delete_entry(person, kind, entry_id, revision=revision)

    def restore(revision):
        return services.restore_entry(person, kind, entry_id, "web", False, revision)

    for right, act in enumerate((edit, undo, delete, restore), start=1):  # each one taken moves the row on by one
        for wrong in (right - 1, right + 1, str(right), float(right), True):
            assert act(wrong) == refused, (act.__name__, wrong)
        ok(act(right))
    ok(delete(None))  # a call with none is not checked


@pytest.mark.old_side
def test_a_row_of_an_old_table_is_never_stale(make_user):
    """Nothing switched: the row has no revision, so one sent with a goal or a delete is not asked about."""
    uid = make_user(time_zone="UTC").id
    plans = [old for _, old, _ in fitness_store.PLAN.values()]
    for model in (*entry_models(), SavedFood, *plans):
        assert fitness_store.stale(model(), 7) is None, model
    by = (db.utcnow().date() + timedelta(days=100)).isoformat()
    goal = ok(services.set_goal(uid, {"kind": "bodyweight", "target_value": 75, "target_date": by,
                                      "start_value": 80}, "web"))["id"]
    ok(services.set_goal(uid, {"goal_id": goal, "target_value": 74, "revision": 7}, "web"))
    weigh_in = ok(services.log_bodyweight(uid, {"kg": 80}, "web"))["id"]
    ok(services.delete_entry(uid, "bodyweight", weigh_in, revision=7))


# ---------------------------------------------------------------- a kept version

def test_an_own_exercise_and_an_entry_keep_their_newest_ten_versions_each_in_its_way(person, make_user):
    """The two callers of the one insert and trim, each over its limit, side by side in the one table. Three older
    versions stand by, each like the entry's own but for one thing, and stay: another entry, kind and person."""
    keep, moves = common.VERSIONS_KEPT, common.VERSIONS_KEPT + 3
    entry = make(person, "cardio_entry")
    beside = [(person, "cardio_entry", entry + 1), (person, "climb", entry), (make_user().id, "cardio_entry", entry)]
    with db.session_scope() as s:
        for uid, kind, entry_id in beside:
            s.add(fitness_store.Revision(user_id=uid, kind=kind, entry_id=entry_id, created_at=db.utcnow(), by="web",
                                         why="edit", before="{}"))
    own = ok(exercises_own.create(person, "Zorbo Sled 0"))["exercise"]["id"]
    for n in range(1, moves + 1):
        ok(services.edit_entry(person, "cardio_entry", entry, {"minutes": 30 + n}, "web"))
        ok(exercises_own.rename(person, own, f"Zorbo Sled {n}"))
    of_entry = kept(fitness_store.Revision, person, "cardio_entry", entry)
    of_own = kept(fitness_store.Revision, person, exercises_own.REVISION_KIND, own)
    assert [v["minutes"] for v in of_entry] == [30 + n for n in range(moves - keep, moves)]
    assert [v["name"] for v in of_own] == [f"Zorbo Sled {n}" for n in range(moves - keep, moves)]
    assert [v["revision"] for v in of_own] == list(range(moves - keep + 1, moves + 1))
    assert all("created_at" in v for v in of_own) and not any("created_at" in v for v in of_entry)
    assert [kept(fitness_store.Revision, *one) for one in beside] == [[{}]] * 3
    with db.new_session() as s:
        assert s.get(Exercise, own).revision == s.get(fitness_store.ActivityCardio, entry).revision == moves + 1
        assert s.scalar(select(EntryVersion.id).limit(1)) is None


@pytest.mark.old_side
def test_an_old_tables_entry_keeps_its_newest_ten_in_the_old_versions(make_user):
    uid = make_user(time_zone="UTC").id
    entry = ok(services.log_cardio(uid, {"exercise": "Outdoor Run", "minutes": 30}, "web"))["id"]
    keep, moves = common.VERSIONS_KEPT, common.VERSIONS_KEPT + 3
    for n in range(1, moves + 1):
        ok(services.edit_entry(uid, "cardio_entry", entry, {"minutes": 30 + n}, "web"))
    assert [v["minutes"] for v in kept(EntryVersion, uid, "cardio_entry", entry)] == [
        30 + n for n in range(moves - keep, moves)]
    assert kept(fitness_store.Revision, uid, "cardio_entry", entry) == []


# ---------------------------------------------------------------- one copy of each

@pytest.mark.parametrize("words", ["The time does not match this local day.", "Read it again before making a change.",
                                   ".offset(VERSIONS_KEPT - 1)"])
def test_each_of_the_three_jobs_is_written_once_in_the_code(words):
    """A second copy is how two kinds come to answer the same question differently."""
    assert sum(path.read_text(encoding="utf-8").count(words) for path in APP.rglob("*.py")) == 1
