"""The switched plan contract (Stage 6): goals, routines and the program on the new store, on a fresh independently
migrated database. What the old tables did still holds: a goal is set, closed and reopened, a routine and the program
are saved, replaced, deleted and restored, under the same caps. New here: every goal, routine and program has a
revision, ids start above the old tables', each change keeps the row as it stood so the last change can be undone, and
a goal's or the program's meaningful changes are kept as dated plan_change rows."""

from datetime import date, datetime, timezone

from alembic import command
import pytest
from sqlalchemy import func, select

from app import config, db, exercises, fitness_store, measure_store, rules, services, users, weight_store
from app.models import Base, User
from app.services import consent, goals
from tests.conftest import alembic_config, settings

NOW = datetime(2026, 12, 17, 12, tzinfo=timezone.utc)
DAY = "2026-12-17"
ACTIVITY = {"lift_session": 900, "cardio_entry": 800, "climb": 700}
FOOD = {"saved_food": 400, "food_entry": 300}
PLAN = {"goal": 40, "routine": 30, "program": 20}
WRITERS = dict(weight_writer="candidate", measure_writer="candidate", activity_writer="candidate",
               food_writer="candidate", plan_writer="candidate")
PUSH = [{"exercise": "Bench Press", "sets": 3, "reps": 8, "weight_kg": 60},
        {"exercise": "Overhead Press", "sets": 3, "reps": 8, "weight_kg": 40}]
PULL = [{"exercise": "Barbell Row", "sets": 3, "reps": 8, "weight_kg": 60}]
DAYS = [{"weekday": "monday", "routine": "Push day"}, {"weekday": "thursday", "routine": "Pull day"}]
PROGRAM = {"name": "Upper", "start_on": "2026-12-14", "blocks": [{"weeks": 8, "days": DAYS}]}


def _migrated(tmp_path, name="plans.db"):
    url = "sqlite:///" + (tmp_path / name).as_posix()
    command.upgrade(alembic_config(url), "head")
    return url


def _switch(url, *, plan=True):
    engine = db.make_engine(url)
    try:
        weight_store.activate(engine, writer="candidate", historical_max=500)
        measure_store.activate(engine, writer="candidate", historical_max=600)
        fitness_store.activate(engine, "activity", writer="candidate", historical_max=ACTIVITY)
        fitness_store.activate(engine, "food", writer="candidate", historical_max=FOOD)
        if plan:
            fitness_store.activate(engine, "plan", writer="candidate", historical_max=PLAN)
    finally:
        engine.dispose()


def _use(url, monkeypatch, *, plan=True):
    writers = WRITERS if plan else {k: v for k, v in WRITERS.items() if k != "plan_writer"}
    config.use_settings(settings(database_url=url, rebuild_enabled=True, **writers))
    monkeypatch.setattr(db, "utcnow", lambda: NOW)
    with db.session_scope() as s:
        exercises.sync(s)


@pytest.fixture
def switched(tmp_path, monkeypatch):
    previous = config.get_settings()
    url = _migrated(tmp_path)
    _switch(url)
    _use(url, monkeypatch)
    try:
        yield url
    finally:
        db.dispose()
        config.use_settings(previous)


@pytest.fixture
def person(switched, make_user):
    return make_user(time_zone="Asia/Kolkata").id


def ok(out: dict) -> dict:
    assert "error" not in out and "errors" not in out, out
    return out


def weight_goal(uid, target=75, by="claude", **more):
    return services.set_goal(uid, {"kind": "bodyweight", "target_value": target, "target_date": "2027-03-31",
                                   "start_value": 80, **more}, by)


def change_goal(uid, goal_id, by="claude", **changes):
    return services.set_goal(uid, {"goal_id": goal_id, **changes}, by)


def routine(uid, name="Push day", items=PUSH, by="claude", **more):
    return services.save_routine(uid, {"name": name, "lifts": items, **more}, by)


def program(uid, data=None, by="claude", **more):
    return services.save_program(uid, {**(data or PROGRAM), **more}, by)


def plan_routines(uid):
    ok(routine(uid))
    ok(routine(uid, "Pull day", PULL))


def versions(kind, entry_id):
    table = fitness_store.revisions
    with db.session_scope() as s:
        return list(s.execute(select(table.c.why).where(table.c.kind == kind, table.c.entry_id == entry_id)
                              .order_by(table.c.id)).scalars())


def changes(kind, entry_id):
    table = fitness_store.changes
    with db.session_scope() as s:
        return [tuple(r) for r in s.execute(select(table.c.on_date, table.c.field, table.c.old, table.c.new)
                                            .where(table.c.kind == kind, table.c.entry_id == entry_id)
                                            .order_by(table.c.id))]


def count(table, uid=None):
    with db.session_scope() as s:
        query = select(func.count()).select_from(table)
        return s.scalar(query if uid is None else query.where(table.c.user_id == uid))


def old(name):
    return Base.metadata.tables[name]


def goal_row(uid, goal_id):
    return next(g for g in services.get_goals(uid, include_closed=True)["closed"] if g["goal_id"] == goal_id) \
        if goal_id not in [g["goal_id"] for g in services.get_goals(uid)["goals"]] \
        else next(g for g in services.get_goals(uid)["goals"] if g["goal_id"] == goal_id)


def undo(uid, kind, entry_id, by="web", **more):
    return services.restore_entry(uid, kind, entry_id, by, undo_edit=True, **more)


# ---------------------------------------------------------------- ids and revisions

def test_new_plans_start_above_the_floors_at_revision_one(person):
    goal = ok(weight_goal(person))
    push = ok(routine(person))
    ok(routine(person, "Pull day", PULL))
    plan = ok(program(person))
    assert goal["id"] > PLAN["goal"] and goal["goal"]["revision"] == 1
    assert push["id"] > PLAN["routine"] and push["routine"]["revision"] == 1
    assert plan["id"] > PLAN["program"] and plan["program"]["revision"] == 1
    read = services.get_goals(person)["goals"]
    assert [(g["goal_id"], g["revision"]) for g in read] == [(goal["id"], 1)]
    routines = services.get_routines(person)
    assert {r["name"]: r["revision"] for r in routines["routines"]} == {"Push day": 1, "Pull day": 1}
    assert routines["program"]["revision"] == 1
    for table in (fitness_store.goals, fitness_store.routines, fitness_store.programs):
        assert count(table, person) >= 1, table.name
    for name in ("goal", "routine", "program"):
        assert count(old(name)) == 0, name


# ---------------------------------------------------------------- stale revisions

def test_a_stale_revision_writes_nothing_and_a_current_one_or_none_goes_on(person):
    goal_id = ok(weight_goal(person))["id"]
    assert ok(change_goal(person, goal_id, target_value=74, revision=1))["goal"]["revision"] == 2
    stale = change_goal(person, goal_id, target_value=73, revision=1)
    assert stale["error"] == "stale_revision"
    assert goal_row(person, goal_id)["target_value"] == 74
    assert ok(change_goal(person, goal_id, target_value=73))["goal"]["revision"] == 3  # none sent: not checked

    plan_routines(person)
    pull = next(r for r in services.get_routines(person)["routines"] if r["name"] == "Pull day")
    moved = [{**PULL[0], "sets": 4}]
    assert ok(routine(person, "Pull day", moved, revision=1))["routine"]["revision"] == 2
    assert routine(person, "Pull day", PULL, revision=1)["error"] == "stale_revision"
    assert services.get_routines(person)["routines"][0]["lifts"][0]["sets"] == 4  # Pull day, then Push day
    assert services.delete_entry(person, "routine", pull["id"], "web", revision=1)["error"] == "stale_revision"
    assert ok(services.delete_entry(person, "routine", pull["id"], "web", revision=2))["deleted"]
    assert services.restore_entry(person, "routine", pull["id"], "web", revision=2)["error"] == "stale_revision"
    assert ok(services.restore_entry(person, "routine", pull["id"], "web", revision=3))["restored"]

    plan = ok(program(person))
    assert program(person, name="Upper body", revision=2)["error"] == "stale_revision"
    assert ok(program(person, name="Upper body", revision=1))["program"]["revision"] == 2
    assert services.delete_entry(person, "program", plan["id"], "web", revision=1)["error"] == "stale_revision"
    assert ok(services.delete_entry(person, "program", plan["id"], "web", revision=2))["deleted"]
    assert services.restore_entry(person, "program", plan["id"], "web", revision=2)["error"] == "stale_revision"
    assert ok(services.restore_entry(person, "program", plan["id"], "web", revision=3))["restored"]
    assert services.get_routines(person)["program"]["name"] == "Upper body"


# ---------------------------------------------------------------- versions

def test_each_change_keeps_a_version_and_a_save_that_changes_nothing_writes_nothing(person):
    goal_id = ok(weight_goal(person))["id"]
    assert versions("goal", goal_id) == []  # a first save keeps none
    ok(change_goal(person, goal_id, target_value=74))
    same = ok(change_goal(person, goal_id, target_value=74))
    assert same["goal"]["revision"] == 2 and versions("goal", goal_id) == ["edit"]

    push = ok(routine(person))
    assert versions("routine", push["id"]) == []
    again = ok(routine(person))
    assert again["routine"]["revision"] == 1 and "nothing changed" in again["summary"]
    assert again["routine"]["updated_at"] == push["routine"]["updated_at"] and versions("routine", push["id"]) == []
    assert ok(routine(person, items=PUSH[:1]))["routine"]["revision"] == 2
    assert versions("routine", push["id"]) == ["edit"]

    ok(routine(person, "Pull day", PULL))
    plan = ok(program(person))
    assert ok(program(person))["program"]["revision"] == 1 and versions("program", plan["id"]) == []
    assert ok(program(person, name="Upper body"))["program"]["revision"] == 2
    assert versions("program", plan["id"]) == ["edit"]


def test_a_delete_and_a_restore_keep_no_version_but_move_the_revision(person):
    push = ok(routine(person))["id"]
    assert services.delete_entry(person, "routine", push, "web")["entry"]["revision"] == 2
    assert services.restore_entry(person, "routine", push, "web")["entry"]["revision"] == 3
    assert versions("routine", push) == []


# ---------------------------------------------------------------- undo, one model

def test_a_routines_reorder_is_undone(person):
    push = ok(routine(person))["id"]
    ok(routine(person, items=list(reversed(PUSH))))
    names = lambda: [x["exercise"] for x in services.get_routines(person)["routines"][0]["lifts"]]  # noqa: E731
    assert names() == ["Overhead Press", "Bench Press"]
    out = ok(undo(person, "routine", push, revision=2))
    assert out["undone"] and out["entry"]["revision"] == 3 and out["summary"] == "Routine: the edit was undone."
    assert names() == ["Bench Press", "Overhead Press"]
    again = ok(undo(person, "routine", push))
    assert again["duplicate"] and not again["undone"] and names() == ["Bench Press", "Overhead Press"]
    assert versions("routine", push) == ["edit", "undo"]


def test_the_programs_replace_is_undone(person):
    plan_routines(person)
    plan = ok(program(person))["id"]
    ok(program(person, blocks=[{"weeks": 4, "days": DAYS[:1]}], name="Short"))
    assert services.get_routines(person)["program"]["weeks"] == 4
    out = ok(undo(person, "program", plan))
    assert out["undone"] and out["entry"]["revision"] == 3
    read = services.get_routines(person)["program"]
    assert (read["name"], read["weeks"], read["blocks"]) == ("Upper", 8, PROGRAM["blocks"])
    assert ok(undo(person, "program", plan))["duplicate"]


def test_a_goals_change_is_undone_and_a_drop_undone_is_open_again(person):
    goal_id = ok(weight_goal(person))["id"]
    assert undo(person, "goal", goal_id)["error"] == "nothing_to_undo"  # a first save keeps none
    ok(change_goal(person, goal_id, target_value=74, target_date="2027-04-30"))
    out = ok(undo(person, "goal", goal_id, revision=2))
    assert out["undone"] and out["entry"]["revision"] == 3
    assert (out["entry"]["target_value"], out["entry"]["target_date"]) == (75, "2027-03-31")
    assert ok(undo(person, "goal", goal_id))["duplicate"]

    ok(change_goal(person, goal_id, status="dropped"))
    assert services.get_goals(person)["goals"] == []
    back = ok(undo(person, "goal", goal_id))
    assert back["entry"]["status"] == "open" and back["entry"]["closed_at"] is None
    assert [g["goal_id"] for g in services.get_goals(person)["goals"]] == [goal_id]


def test_a_reopen_undone_closes_the_goal_again_with_its_time(person, monkeypatch):
    goal_id = ok(weight_goal(person))["id"]
    dropped = ok(change_goal(person, goal_id, status="dropped"))["goal"]
    monkeypatch.setattr(db, "utcnow", lambda: datetime(2026, 12, 17, 13, tzinfo=timezone.utc))
    ok(change_goal(person, goal_id, status="open"))
    back = ok(undo(person, "goal", goal_id))["entry"]
    assert back["status"] == "dropped" and back["closed_at"] == dropped["closed_at"]
    assert services.get_goals(person)["goals"] == []


def test_a_goal_is_still_never_deleted_or_restored(person):
    goal_id = ok(weight_goal(person))["id"]
    assert services.delete_entry(person, "goal", goal_id, "web")["error"] == "unknown_kind"
    assert services.restore_entry(person, "goal", goal_id, "web")["error"] == "unknown_kind"


def test_revisions_keep_rising_through_drop_reopen_delete_restore_and_save_again(person):
    goal_id = ok(weight_goal(person))["id"]
    assert ok(change_goal(person, goal_id, status="dropped"))["goal"]["revision"] == 2
    assert ok(change_goal(person, goal_id, status="open"))["goal"]["revision"] == 3

    push = ok(routine(person))["id"]
    ok(services.delete_entry(person, "routine", push, "web"))
    assert ok(services.restore_entry(person, "routine", push, "web"))["entry"]["revision"] == 3
    assert services.get_routines(person)["routines"][0]["lifts"][0]["exercise"] == "Bench Press"

    ok(routine(person, "Pull day", PULL))
    plan = ok(program(person))["id"]
    ok(services.delete_entry(person, "program", plan, "web"))
    assert "program" not in services.get_routines(person)
    back = ok(program(person, name="Upper again"))
    assert back["id"] == plan and back["program"]["revision"] == 3  # deleted (2), saved back changed and kept (3)
    assert services.get_routines(person)["program"]["name"] == "Upper again"
    assert ok(undo(person, "program", plan))["entry"]["name"] == "Upper"


# ---------------------------------------------------------------- plan_change

def test_plan_change_keeps_the_dated_meaningful_changes(person):
    goal_id = ok(weight_goal(person))["id"]
    assert changes("goal", goal_id) == []  # a first save writes none
    ok(change_goal(person, goal_id, target_value=74, target_date="2027-04-30", text="For the wedding"))
    ok(change_goal(person, goal_id, text="For the trip"))  # a goal's text is not a plan change
    ok(change_goal(person, goal_id, status="dropped"))
    on = date(2026, 12, 17)  # the person's own date, in Asia/Kolkata
    assert changes("goal", goal_id) == [(on, "target_value", "75", "74"),
                                        (on, "target_date", "2027-03-31", "2027-04-30"),
                                        (on, "status", "open", "dropped")]
    ok(undo(person, "goal", goal_id))
    assert changes("goal", goal_id)[-1] == (on, "status", "dropped", "open")  # an undo is a change

    plan_routines(person)
    plan = ok(program(person))["id"]
    assert changes("program", plan) == []
    ok(program(person, name="Upper body", start_on="2026-12-21", blocks=[{"weeks": 6, "days": DAYS}]))
    assert changes("program", plan) == [(on, "name", "Upper", "Upper body"), (on, "start_on", "2026-12-14",
                                                                              "2026-12-21"), (on, "weeks", "8", "6")]
    ok(program(person, name="Upper body", start_on="2026-12-21", blocks=[{"weeks": 6, "days": DAYS[:1]}]))
    assert len(changes("program", plan)) == 3  # the days changed, nothing it records

    push = services.get_routines(person)["routines"][1]["id"]
    ok(routine(person, items=list(reversed(PUSH))))
    assert changes("routine", push) == [] and count(fitness_store.changes, person) == 7


# ---------------------------------------------------------------- authority

def test_a_switched_plan_write_refuses_an_account_without_authority(person):
    goal_id = ok(weight_goal(person))["id"]
    plan_routines(person)
    plan = ok(program(person))["id"]
    push = services.get_routines(person)["routines"][1]["id"]
    ok(routine(person, items=PUSH[:1]))
    consent.take_back(person, "assistant")
    refused = "consent_required"
    assert weight_goal(person, target=70)["error"] == refused
    assert change_goal(person, goal_id, target_value=70)["error"] == refused
    assert routine(person, "Legs day", PULL)["error"] == refused
    assert program(person, name="Other")["error"] == refused
    assert undo(person, "routine", push, by="claude")["error"] == refused
    assert services.restore_entry(person, "program", plan, "claude")["error"] == refused
    assert ok(undo(person, "routine", push, by="web"))["undone"]  # the person's own page still may
    consent.take_back(person, "health")
    assert routine(person, "Legs day", PULL, by="web")["error"] == refused
    assert services.delete_entry(person, "program", plan, "web")["error"] == refused
    assert undo(person, "goal", goal_id, by="web")["error"] == refused
    assert count(fitness_store.goals, person) == 1 and len(services.get_routines(person)["routines"]) == 2


# ---------------------------------------------------------------- sessions stand

def test_historical_sessions_survive_plan_edits(person):
    plan_routines(person)
    plan = ok(program(person))["id"]
    ok(services.log_lifts(person, {"date": DAY, "sets": [{"exercise": "Bench Press", "weight_kg": 60, "reps": 8},
                                                           {"exercise": "Bench Press", "weight_kg": 60, "reps": 7}]},
                          "claude"))
    before = services.get_log(person, date=DAY)
    ok(routine(person, items=[{"exercise": "Bench Press", "sets": 5, "reps": 5, "weight_kg": 70}]))
    ok(program(person, name="Other", blocks=[{"weeks": 2, "days": DAYS[1:]}]))
    for row in services.get_routines(person)["routines"]:
        ok(services.delete_entry(person, "routine", row["id"], "web"))
    ok(services.delete_entry(person, "program", plan, "web"))
    assert services.get_log(person, date=DAY) == before


# ---------------------------------------------------------------- goal maths on every surface

CHART_ONLY = ("path", "now_basis", "line_ended", "fit")


def test_goal_maths_agree_across_surfaces(person):
    for day, kg in (("2026-12-01", 100), ("2026-12-08", 105), ("2026-12-15", 110)):
        ok(services.log_lifts(person, {"date": day, "sets": [{"exercise": "Back Squat", "weight_kg": kg, "reps": 5}]},
                              "claude"))
    for day, kg in (("2026-12-10", 81.4), ("2026-12-13", 80.9), ("2026-12-16", 80.3)):
        ok(services.log_bodyweight(person, {"kg": kg, "date": day}, "claude"))
    for day, cm in (("2026-12-02", 92), ("2026-12-16", 90.5)):
        ok(services.log_measurement(person, {"kind": "waist", "value": cm, "date": day}, "claude"))
    ok(services.set_goal(person, {"kind": "lift", "exercise": "Back Squat", "target_value": 150,
                                  "target_date": "2027-03-31"}, "claude"))
    ok(services.set_goal(person, {"kind": "bodyweight", "target_value": 75, "target_date": "2027-03-31"}, "claude"))
    ok(services.set_goal(person, {"kind": "measurement", "measurement_kind": "waist", "target_value": 85,
                                  "target_date": "2027-03-31"}, "claude"))
    read = services.get_goals(person)["goals"]
    assert [g["kind"] for g in read] == ["lift", "bodyweight", "measurement"]
    assert all(g["latest"] is not None and g["plan_line"] for g in read)
    with db.session_scope() as s:
        units = users.units_for(s.get(User, person))
    charts = goals.goal_charts(person, units)["goals"]
    assert goals.rounded_numbers([{k: v for k, v in g.items() if k not in CHART_ONLY} for g in charts]) == read
    assert services.get_progress(person)["goals"] == read
    riding = services.get_data(person, {"area": "days"})
    assert "error" not in riding, riding
    assert riding["goals"] == [{k: g[k] for k in ("goal_id", "label", "status", "target_date", "plan_line")}
                               for g in read]


# ---------------------------------------------------------------- isolation

def test_another_accounts_plans_are_not_found(person, make_user):
    other = make_user(time_zone="UTC").id
    goal_id = ok(weight_goal(person))["id"]
    ok(change_goal(person, goal_id, target_value=74))
    plan_routines(person)
    plan = ok(program(person))["id"]
    push = services.get_routines(person)["routines"][1]["id"]
    ok(routine(person, items=PUSH[:1]))
    assert change_goal(other, goal_id, target_value=70)["error"] == "not_found"
    assert undo(other, "goal", goal_id)["error"] == "not_found"
    for kind, entry_id in (("routine", push), ("program", plan)):
        assert services.delete_entry(other, kind, entry_id, "web")["error"] == "not_found"
        assert services.restore_entry(other, kind, entry_id, "web")["error"] == "not_found"
        assert undo(other, kind, entry_id)["error"] == "not_found"
    assert services.get_routines(other)["routines"] == [] and services.get_goals(other)["goals"] == []
    assert len(services.get_routines(person)["routines"]) == 2 and goal_row(person, goal_id)["target_value"] == 74


# ---------------------------------------------------------------- caps

def test_the_caps_count_the_new_tables(person, monkeypatch):
    monkeypatch.setattr(goals, "GOALS_OPEN", 1)
    first = ok(weight_goal(person))["id"]
    assert weight_goal(person, target=70)["error"] == "too_many_goals"
    ok(change_goal(person, first, status="dropped"))
    ok(weight_goal(person, target=70))
    assert change_goal(person, first, status="open")["error"] == "too_many_goals"
    assert undo(person, "goal", first)["error"] == "too_many_goals"  # an undo that would reopen it counts too

    monkeypatch.setattr(rules, "ROUTINES_MAX", 1)
    push = ok(routine(person))["id"]
    assert routine(person, "Pull day", PULL)["error"] == "too_many_routines"
    ok(services.delete_entry(person, "routine", push, "web"))
    ok(routine(person, "Pull day", PULL))
    assert services.restore_entry(person, "routine", push, "web")["error"] == "too_many_routines"


# ---------------------------------------------------------------- the switch itself

def test_old_plan_rows_are_not_read_after_the_switch(tmp_path, monkeypatch):
    previous = config.get_settings()
    url = _migrated(tmp_path, "populated.db")
    engine = db.make_engine(url)
    with engine.begin() as c:
        c.exec_driver_sql("""INSERT INTO user (provider,subject,time_zone,created_at,updated_at,last_seen_at)
            VALUES ('workos','before','UTC',CURRENT_TIMESTAMP,CURRENT_TIMESTAMP,CURRENT_TIMESTAMP)""")
        c.exec_driver_sql("""INSERT INTO goal (id,user_id,kind,unit,start_value,start_date,direction,target_value,
            target_date,status,text,created_at,updated_at) VALUES (5,1,'bodyweight','kg',80,'2026-12-01','down',75,
            '2027-03-31','open','',CURRENT_TIMESTAMP,CURRENT_TIMESTAMP)""")
        c.exec_driver_sql("""INSERT INTO routine (id,user_id,name,name_key,lifts,saved_on,created_at,updated_at)
            VALUES (6,1,'Push day','push day','[]','2026-12-01',CURRENT_TIMESTAMP,CURRENT_TIMESTAMP)""")
        c.exec_driver_sql("""INSERT INTO program (id,user_id,name,start_on,blocks,created_at,updated_at)
            VALUES (7,1,'Old','2026-12-01','[]',CURRENT_TIMESTAMP,CURRENT_TIMESTAMP)""")
    engine.dispose()
    _switch(url)
    try:
        _use(url, monkeypatch)
        consent.agree(1, consent.BOXES)
        read = services.get_goals(1, include_closed=True)
        assert (read["goals"], read["closed"]) == ([], [])
        assert services.get_routines(1)["routines"] == [] and "program" not in services.get_routines(1)
        assert services.what_is_logged(1)["goals"] == []
        assert services.get_data(1, {"area": "days"})["goals"] == []
        assert change_goal(1, 5, target_value=74)["error"] == "not_found"
        assert services.delete_entry(1, "routine", 6, "web")["error"] == "not_found"
        assert services.delete_entry(1, "program", 7, "web")["error"] == "not_found"
        push = ok(routine(1))
        assert push["created"] and push["id"] > PLAN["routine"]
        assert ok(program(1, {"name": "New", "blocks": [{"weeks": 1, "days": DAYS[:1]}]}))["id"] > PLAN["program"]
        with pytest.raises(Exception, match="retired"):
            with db.session_scope() as s:
                s.execute(old("routine").update().where(old("routine").c.id == 6).values(name="x"))
    finally:
        db.dispose()
        config.use_settings(previous)


def test_without_the_plan_switch_plans_stay_on_the_old_tables_as_today(tmp_path, monkeypatch, make_user):
    previous = config.get_settings()
    url = _migrated(tmp_path, "no-plan.db")
    _switch(url, plan=False)
    try:
        _use(url, monkeypatch, plan=False)
        uid = make_user(time_zone="UTC").id
        goal = ok(weight_goal(uid))
        assert "revision" not in goal["goal"] and "revision" not in services.get_goals(uid)["goals"][0]
        push = ok(routine(uid))
        assert "revision" not in push["routine"]
        assert routine(uid, revision=1)["error"] == "invalid_field"  # as today: not a field of a routine
        ok(routine(uid, items=list(reversed(PUSH))))
        assert undo(uid, "routine", push["id"])["error"] == "nothing_to_undo"
        assert undo(uid, "goal", goal["id"])["error"] == "unknown_kind"
        ok(routine(uid, "Pull day", PULL))
        plan = ok(program(uid))
        assert "revision" not in plan["program"] and "revision" not in services.get_routines(uid)["program"]
        assert program(uid, revision=1)["error"] == "invalid_field"
        assert undo(uid, "program", plan["id"])["error"] == "nothing_to_undo"
        ok(change_goal(uid, goal["id"], target_value=74))
        for table in (fitness_store.goals, fitness_store.routines, fitness_store.programs, fitness_store.changes,
                      fitness_store.revisions):
            assert count(table) == 0, table.name
        assert (count(old("goal")), count(old("routine")), count(old("program"))) == (1, 2, 1)
    finally:
        db.dispose()
        config.use_settings(previous)
