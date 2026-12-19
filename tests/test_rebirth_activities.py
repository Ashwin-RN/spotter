"""The switched activity contract (Stage 4): lift sessions with their ordered sets, cardio and climbs on the new
store, on a fresh independently migrated database. What the old tables did for a person still holds: the day's session
takes more sets, a numbered set lands once, a session is edited and undone whole. New here: every entry has a revision,
ids start above the old tables', and a climb is edited, deleted and restored like any other entry."""

from concurrent.futures import ThreadPoolExecutor
from datetime import date, datetime, timezone

from alembic import command
import pytest
from sqlalchemy import func, select

from app import config, db, exercises, fitness_store, measure_store, services, weight_store
from app.services import account, consent, context_activity, export
from tests.conftest import alembic_config, settings

NOW = datetime(2026, 12, 17, 12, tzinfo=timezone.utc)
DAY = "2026-12-17"
YESTERDAY = "2026-12-16"
FLOORS = {"lift_session": 900, "cardio_entry": 800, "climb": 700}
WRITERS = dict(weight_writer="candidate", measure_writer="candidate", activity_writer="candidate")


def _migrated(tmp_path, name="activities.db"):
    url = "sqlite:///" + (tmp_path / name).as_posix()
    command.upgrade(alembic_config(url), "head")
    return url


def _switch(url, *, activity=True):
    engine = db.make_engine(url)
    try:
        weight_store.activate(engine, writer="candidate", historical_max=500)
        measure_store.activate(engine, writer="candidate", historical_max=600)
        if activity:
            fitness_store.activate(engine, "activity", writer="candidate", historical_max=FLOORS)
    finally:
        engine.dispose()


@pytest.fixture
def switched(tmp_path, monkeypatch):
    previous = config.get_settings()
    url = _migrated(tmp_path)
    _switch(url)
    options = dict(database_url=url, rebuild_enabled=True, **WRITERS)
    config.use_settings(settings(**options))
    clock = [NOW]
    monkeypatch.setattr(db, "utcnow", lambda: clock[0])
    with db.session_scope() as s:
        exercises.sync(s)
    try:
        yield options, clock
    finally:
        db.dispose()
        config.use_settings(previous)


@pytest.fixture
def person(switched, make_user):
    return make_user(time_zone="Asia/Kolkata").id


def lift(uid, *sets, by="claude", **extra):
    rows = [{"exercise": name, "weight_kg": kg, "reps": reps} for name, kg, reps in sets]
    return services.log_lifts(uid, {"sets": rows, "date": DAY, **extra}, by)


def stored_sets(uid):
    sessions, parts = fitness_store.ActivitySession, fitness_store.ActivitySet
    with db.session_scope() as s:
        rows = s.execute(select(parts.session_id, parts.exercise_id, parts.set_number, parts.weight_kg, parts.reps)
                         .join(sessions, sessions.id == parts.session_id)
                         .where(parts.user_id == uid, sessions.deleted_at.is_(None)).order_by(parts.id)).all()
        return [tuple(r) for r in rows]


# ---------------------------------------------------------------- sessions and their ordered sets

def test_a_session_is_stored_above_the_old_ids_and_takes_more_sets(person):
    first = lift(person, ("Deadlift", 100, 5), ("Deadlift", 110, 3))
    assert first["id"] > FLOORS["lift_session"] and first["session"]["revision"] == 1
    assert first["session"]["zone"] == "Asia/Kolkata"
    more = lift(person, ("Bench Press", 60, 8))
    assert more["id"] == first["id"] and more["session"]["revision"] == 2  # the day's session, one revision on
    assert [(x["exercise"], x["set_number"]) for x in more["session"]["sets"]] == [
        ("Deadlift", 1), ("Deadlift", 2), ("Bench Press", 1)]
    log = services.get_log(person, date=DAY)
    assert log["totals"]["sessions"] == 1 and len(log["days"][0]["sessions"][0]["sets"]) == 3
    with db.session_scope() as s:
        assert s.scalar(select(func.count()).select_from(fitness_store.sessions)) == 1
        assert s.scalar(select(func.count()).select_from(db_table("lift_session"))) == 0


def db_table(name):
    from app.models import Base
    return Base.metadata.tables[name]


def test_a_second_client_continues_the_session_and_a_resent_set_lands_once(person):
    session = lift(person, ("Deadlift", 100, 5))["id"]
    numbered = {"session_id": session, "date": DAY,
                "sets": [{"exercise": "Deadlift", "weight_kg": 105, "reps": 5, "set_number": 2}]}
    second = services.log_lifts(person, numbered, "claude")
    assert second["id"] == session and not second["duplicate"]
    again = services.log_lifts(person, numbered, "claude")  # the reply was lost: the same set, sent again
    assert again["duplicate"] and len(stored_sets(person)) == 2
    changed = {**numbered, "sets": [{**numbered["sets"][0], "weight_kg": 120}]}
    assert services.log_lifts(person, changed, "claude")["error"] == "set_reference_conflict"
    skipped = {**numbered, "sets": [{**numbered["sets"][0], "set_number": 5}]}
    assert services.log_lifts(person, skipped, "claude")["error"] == "invalid_set_reference"
    assert [(n, kg) for _, _, n, kg, _ in stored_sets(person)] == [(1, 100), (2, 105)]


def test_two_clients_adding_sets_at_once_get_distinct_places(person):
    session = lift(person, ("Deadlift", 100, 5))["id"]

    def add(row):
        name, kg = row
        return lift(person, (name, kg, 5))

    with ThreadPoolExecutor(max_workers=2) as pool:
        results = list(pool.map(add, [("Deadlift", 110), ("Deadlift", 120)]))
    assert all(r.get("id") == session for r in results), results
    numbers = sorted(n for _, _, n, _, _ in stored_sets(person))
    assert numbers == [1, 2, 3]  # no set lost, no number given twice


def test_a_session_is_edited_and_undone_whole(person):
    made = lift(person, ("Deadlift", 100, 5), ("Deadlift", 110, 3), ("Bench Press", 60, 8))
    session, before = made["id"], made["session"]["sets"]
    new_sets = [{"exercise": "Deadlift", "weight_kg": 140, "reps": 1}]
    edit = services.edit_entry(person, "lift_session", session, {"sets": new_sets, "revision": 1}, "web")
    assert "error" not in edit and edit["after"]["revision"] == 2 and len(edit["after"]["sets"]) == 1
    stale = services.edit_entry(person, "lift_session", session, {"notes": "late", "revision": 1}, "web")
    assert stale["error"] == "stale_revision"
    undone = services.restore_entry(person, "lift_session", session, "web", undo_edit=True, revision=2)
    assert undone["undone"] and undone["entry"]["sets"] == before and undone["entry"]["revision"] == 3
    assert services.delete_entry(person, "lift_session", session, "web", revision=3)["deleted"]
    assert services.get_log(person, date=DAY)["totals"]["sessions"] == 0
    back = services.restore_entry(person, "lift_session", session, "web", revision=4)
    assert back["restored"] and back["entry"]["revision"] == 5 and back["entry"]["sets"] == before


def test_mixed_movements_keep_to_their_own_records(person):
    lift(person, ("Deadlift", 100, 5), date=YESTERDAY)
    held = services.log_lifts(person, {"date": DAY, "sets": [
        {"exercise": "Plank", "weight_kg": 0, "time_s": 90},
        {"exercise": "Deadlift", "weight_kg": 105, "reps": 5}]}, "claude")
    assert "error" not in held, held
    run = services.log_cardio(person, {"exercise": "Outdoor Run", "minutes": 30, "distance_km": 5, "date": DAY},
                              "claude")
    assert run["id"] > FLOORS["cardio_entry"] and run["entry"]["revision"] == 1
    bests = {(b["exercise"], b["kind"]) for b in held["new_bests"]}
    assert all(name == "Deadlift" for name, _ in bests) and bests  # the hold is first of its kind, not a lifting best
    progress = services.get_progress(person, "Deadlift")
    assert "error" not in progress
    trend = services.get_trends(person)
    assert "error" not in trend
    day = services.get_log(person, date=DAY)["days"][0]
    assert len(day["sessions"]) == 1 and len(day["cardio"]) == 1
    rows = services.get_data(person, {"area": "lift_sets"})
    assert "error" not in rows and len(rows["rows"]) == 3


def test_cardio_is_edited_undone_deleted_and_restored(person):
    run = services.log_cardio(person, {"exercise": "Outdoor Run", "minutes": 30, "distance_km": 5, "date": DAY,
                                       "occurred_at": "2026-12-17T07:10:00+05:30"}, "claude")
    assert run["entry"]["occurred_at"] is not None and run["entry"]["zone"] == "Asia/Kolkata"
    item = run["id"]
    edit = services.edit_entry(person, "cardio_entry", item, {"minutes": 32, "revision": 1}, "web")
    assert edit["after"]["minutes"] == 32 and edit["after"]["revision"] == 2
    assert services.edit_entry(person, "cardio_entry", item, {"minutes": 33, "revision": 1}, "web")[
        "error"] == "stale_revision"
    undone = services.restore_entry(person, "cardio_entry", item, "web", undo_edit=True, revision=2)
    assert undone["entry"]["minutes"] == 30 and undone["entry"]["occurred_at"] == run["entry"]["occurred_at"]
    assert services.delete_entry(person, "cardio_entry", item, "web", revision=3)["deleted"]
    assert services.restore_entry(person, "cardio_entry", item, "web", revision=4)["restored"]
    wrong = services.log_cardio(person, {"exercise": "Outdoor Run", "minutes": 20, "date": DAY,
                                         "occurred_at": "2026-12-16T07:10:00+05:30"}, "claude")
    assert wrong["error"] == "invalid_date"


# ---------------------------------------------------------------- climbs

def climb(uid, grade, *, scale="V", attempts=3, completed=True, key, on=date(2026, 12, 17)):
    return context_activity.record_climb(uid, on=on, scale=scale, grade=grade, attempts=attempts,
                                         completed=completed, key=key, approved=True)


def test_a_climb_lives_like_any_other_entry(person):
    first = climb(person, "V4", key="climb-key-01")
    assert first["status"] == "recorded" and first["id"] > FLOORS["climb"]
    assert climb(person, "V4", key="climb-key-01") == first  # the same key: the same climb, written once
    assert climb(person, "V5", key="climb-key-01")["status"] == "key_conflict"
    item = first["id"]
    edit = services.edit_entry(person, "climb", item, {"attempts": 4, "revision": 1}, "web")
    assert edit["changed"] == ["attempts"] and edit["after"]["revision"] == 2
    assert services.edit_entry(person, "climb", item, {"attempts": 0}, "web")["error"] == "invalid_field"
    assert services.restore_entry(person, "climb", item, "web", undo_edit=True)["entry"]["attempts"] == 3
    assert services.delete_entry(person, "climb", item, "web")["deleted"]
    history = context_activity.climb_history(person, start=date(2026, 12, 1), end=date(2026, 12, 31),
                                             for_assistant=False)
    assert "V4" not in str(history)
    assert services.restore_entry(person, "climb", item, "web")["restored"]
    with db.session_scope() as s:
        assert s.scalar(select(func.count()).select_from(db_table("context_climb"))) == 0
        assert s.scalar(select(func.count()).select_from(db_table("athlete_context_receipt"))) == 0  # one receipt store


def test_grade_systems_are_never_compared(person):
    climb(person, "V4", key="climb-key-01")
    climb(person, "6b", scale="French", key="climb-key-02")
    both = context_activity.climb_history(person, start=date(2026, 12, 1), end=date(2026, 12, 31),
                                          for_assistant=False)
    one = context_activity.climb_history(person, start=date(2026, 12, 1), end=date(2026, 12, 31), scale="V",
                                         for_assistant=False)
    assert "6b" in str(both) and "6b" not in str(one) and "V4" in str(one)


# ---------------------------------------------------------------- the shared transaction, permissions, erasure

def test_a_keyed_retry_writes_one_session(person):
    from app.services.weight import atomic
    sent = {"kind": "lift", "sets": [{"exercise": "Deadlift", "weight_kg": 100, "reps": 5}]}
    work = lambda: lift(person, ("Deadlift", 100, 5), new_session=True)  # noqa: E731
    first = atomic(person, "log", "lift-key-0001", sent, work)
    assert atomic(person, "log", "lift-key-0001", sent, work) == first
    assert services.get_log(person, date=DAY)["totals"]["sessions"] == 1


def test_withdrawn_consent_refuses_and_purge_erases(person, make_user):
    other = make_user(time_zone="UTC").id
    lift(other, ("Deadlift", 50, 5))
    session = lift(person, ("Deadlift", 100, 5))["id"]
    services.edit_entry(person, "lift_session", session, {"notes": "heavy", "revision": 1}, "web")
    services.log_cardio(person, {"exercise": "Outdoor Run", "minutes": 30, "date": DAY}, "claude")
    climb(person, "V4", key="climb-key-01")
    consent.take_back(person, "assistant")
    assert "error" in lift(person, ("Deadlift", 100, 5))
    consent.agree(person, consent.BOXES)
    assert account.purge(person)["purged"]
    with db.session_scope() as s:
        for table in (fitness_store.sessions, fitness_store.parts, fitness_store.cardio, fitness_store.climbs,
                      fitness_store.revisions):
            assert s.scalar(select(func.count()).select_from(table).where(table.c.user_id == person)) == 0, table.name
    assert services.get_log(other, date=DAY)["totals"]["sessions"] == 1
    for model in (fitness_store.ActivitySession, fitness_store.ActivityCardio, fitness_store.ActivityClimb,
                  fitness_store.Revision):
        assert model in account.ERASED or model in account.OWNED, model


def test_another_account_cannot_reach_an_activity(person, make_user):
    other = make_user(time_zone="UTC").id
    session = lift(person, ("Deadlift", 100, 5))["id"]
    run = services.log_cardio(person, {"exercise": "Outdoor Run", "minutes": 30, "date": DAY}, "claude")["id"]
    wall = climb(person, "V4", key="climb-key-01")["id"]
    for kind, item in (("lift_session", session), ("cardio_entry", run), ("climb", wall)):
        assert services.delete_entry(other, kind, item, "web")["error"] == "not_found"
        assert services.restore_entry(other, kind, item, "web")["error"] == "not_found"
    assert services.edit_entry(other, "lift_session", session, {"notes": "mine"}, "web")["error"] == "not_found"
    numbered = {"session_id": session, "date": "2026-12-17",
                "sets": [{"exercise": "Deadlift", "weight_kg": 105, "reps": 5, "set_number": 2}]}
    assert services.log_lifts(other, numbered, "claude")["error"] == "invalid_session_reference"
    assert len(stored_sets(person)) == 1


def test_the_export_carries_the_new_store_and_the_legacy_one_the_old(person):
    lift(person, ("Deadlift", 100, 5))
    services.log_cardio(person, {"exercise": "Outdoor Run", "minutes": 30, "date": DAY}, "claude")
    climb(person, "V4", key="climb-key-01")
    files = export.export_data(person)["files"]
    assert "Deadlift" in files["lift_sets.csv"] and len(files["lift_sessions.csv"].strip().splitlines()) == 2
    assert "Outdoor Run" in files["cardio_entries.csv"]
    assert any("V4" in text for name, text in files.items() if "climb" in name)
    old = export.export_data(person, legacy=True)["files"]
    assert "Deadlift" not in old["lift_sets.csv"]


# ---------------------------------------------------------------- the switch itself

def test_without_the_activity_switch_sessions_stay_on_the_old_tables(tmp_path, make_user):
    previous = config.get_settings()
    url = _migrated(tmp_path, "no-activity.db")
    _switch(url, activity=False)
    try:
        config.use_settings(settings(database_url=url, rebuild_enabled=True, weight_writer="candidate",
                                     measure_writer="candidate"))
        with db.session_scope() as s:
            exercises.sync(s)
        uid = make_user(time_zone="UTC").id
        out = services.log_lifts(uid, {"sets": [{"exercise": "Deadlift", "weight_kg": 100, "reps": 5}]}, "claude")
        assert "id" in out and "revision" not in out["session"]
        with db.session_scope() as s:
            assert s.scalar(select(func.count()).select_from(fitness_store.sessions)) == 0
    finally:
        db.dispose()
        config.use_settings(previous)


def test_activation_needs_every_floor_and_retires_the_old_tables(tmp_path):
    url = _migrated(tmp_path, "floors.db")
    engine = db.make_engine(url)
    try:
        with pytest.raises(weight_store.WrongWriter):
            fitness_store.activate(engine, "activity", writer="candidate", historical_max=FLOORS)  # weight first
        weight_store.activate(engine, writer="candidate", historical_max=500)
        with engine.begin() as c:
            c.exec_driver_sql("""INSERT INTO user (provider,subject,time_zone,created_at,updated_at,last_seen_at)
                VALUES ('workos','before','UTC',CURRENT_TIMESTAMP,CURRENT_TIMESTAMP,CURRENT_TIMESTAMP)""")
            c.exec_driver_sql("""INSERT INTO lift_session(id,user_id,date,notes,dedupe_key,logged_by,created_at,
                updated_at) VALUES (40,1,'2026-12-12','','old','web',CURRENT_TIMESTAMP,CURRENT_TIMESTAMP)""")
        with pytest.raises(weight_store.WrongWriter):
            fitness_store.activate(engine, "activity", writer="candidate", historical_max={"lift_session": 900})
        with pytest.raises(weight_store.WrongWriter):
            fitness_store.activate(engine, "activity", writer="candidate",
                                   historical_max={**FLOORS, "lift_session": 39})  # misses an allocated id
        with pytest.raises(weight_store.WrongWriter):
            fitness_store.activate(engine, "activity", writer="other", historical_max=FLOORS)
        fitness_store.activate(engine, "activity", writer="candidate", historical_max=FLOORS)
        with pytest.raises(weight_store.WrongWriter):
            fitness_store.activate(engine, "activity", writer="candidate", historical_max=FLOORS)
        with pytest.raises(Exception, match="retired"):
            with engine.begin() as c:
                c.exec_driver_sql("UPDATE lift_session SET notes = 'late' WHERE id = 40")
    finally:
        engine.dispose()


def test_an_old_session_id_reaches_nothing(tmp_path):
    previous = config.get_settings()
    url = "sqlite:///" + (tmp_path / "populated.db").as_posix()
    cfg = alembic_config(url)
    command.upgrade(cfg, "0024")
    engine = db.make_engine(url)
    with engine.begin() as c:
        c.exec_driver_sql("""INSERT INTO user (provider,subject,time_zone,created_at,updated_at,last_seen_at)
            VALUES ('workos','before','UTC',CURRENT_TIMESTAMP,CURRENT_TIMESTAMP,CURRENT_TIMESTAMP)""")
        c.exec_driver_sql("""INSERT INTO lift_session(id,user_id,date,notes,dedupe_key,logged_by,created_at,
            updated_at) VALUES (7,1,'2026-12-12','old notes','old','web',CURRENT_TIMESTAMP,CURRENT_TIMESTAMP)""")
    command.upgrade(cfg, "head")
    engine.dispose()
    _switch(url)
    try:
        config.use_settings(settings(database_url=url, rebuild_enabled=True, **WRITERS))
        consent.agree(1, consent.BOXES)
        assert services.get_log(1, date="2026-12-12", any_date=True)["totals"]["sessions"] == 0
        assert services.edit_entry(1, "lift_session", 7, {"notes": "new"}, "web")["error"] == "not_found"
        assert services.delete_entry(1, "lift_session", 7, "web")["error"] == "not_found"
        assert "old notes" in export.export_data(1, legacy=True)["files"]["lift_sessions.csv"]
        assert "old notes" not in export.export_data(1)["files"]["lift_sessions.csv"]
    finally:
        db.dispose()
        config.use_settings(previous)
