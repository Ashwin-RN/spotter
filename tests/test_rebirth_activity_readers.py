"""The readers of activities and food on the switched stores (Stages 4 and 5): the log, get_data, trends, progress,
goals, the timeline, the batched reads, the owner's counts, the export and the import, and erasure. Each reads the
new tables when its domain is active, never the old ones, and nothing here reaches another account's rows.

Cardio and food rows are put in through the switched models, so these readers are tested whatever their own writers
do; lift sessions go through log_lifts. All data is synthetic."""

import csv
import io
from datetime import date, datetime, timedelta, timezone

import pytest
from sqlalchemy import func, select

from app import close_account, config, db, exercises, fitness_store, services
from app.models import Base, Exercise, User
from app.services import account, context_queries, context_timeline, export, imports, owner
from app.services.context_activity import record_climb
from tests.conftest import new_database, settings
from tests.live import brought_in
from tests.test_rebirth_food import DAY, WRITERS, YESTERDAY, _switch, person, switched  # noqa: F401 - fixtures

ON, BEFORE = date.fromisoformat(DAY), date.fromisoformat(YESTERDAY)
NEW_TABLES = ("activity_session", "activity_set", "activity_cardio", "activity_climb", "fitness_revision",
              "food_saved", "food_log", "measurement_event", "measurement_revision")
OLD_TABLES = ("lift_session", "lift_set", "cardio_entry", "food_entry", "saved_food", "context_climb")
ENTRY_FILES = ("lift_sessions.csv", "lift_sets.csv", "cardio_entries.csv", "food_entries.csv", "saved_foods.csv")


def lift(uid, *sets, on=DAY):
    rows = [{"exercise": name, "weight_kg": kg, "reps": reps} for name, kg, reps in sets]
    out = services.log_lifts(uid, {"sets": rows, "date": on}, "claude")
    assert "error" not in out, out
    return out


def seed(uid):
    """A run of 30 minutes and 5 km today; Roti saved, 2 servings (240 kcal) today; 180 kcal of Dal yesterday."""
    with db.session_scope() as s:
        run = s.scalar(select(Exercise.id).where(Exercise.name == "Outdoor Run"))
        roti = fitness_store.FoodSaved(user_id=uid, name="Roti", name_key="roti", serving_label="1 roti",
                                       kcal_per_serving=120)
        s.add(roti)
        s.flush()
        s.add_all([
            fitness_store.ActivityCardio(user_id=uid, date=ON, exercise_id=run, minutes=30, distance_km=5,
                                         logged_by="claude", dedupe_key=f"run-{uid}", notes=""),
            fitness_store.FoodLog(user_id=uid, date=ON, meal="dinner", description="Roti", kcal=240,
                                  source="saved_food", estimated=False, saved_food_id=roti.id, servings=2,
                                  logged_by="claude", dedupe_key=f"roti-{uid}"),
            fitness_store.FoodLog(user_id=uid, date=BEFORE, meal="lunch", description="Dal", kcal=180,
                                  source="you_said", estimated=False, logged_by="claude", dedupe_key=f"dal-{uid}")])
        return roti.id


def rows_of(answer):
    assert "error" not in answer, answer
    return [dict(zip(answer["columns"], row)) for row in answer["rows"]]


def table(text):
    return list(csv.reader(io.StringIO(text.lstrip("\ufeff"))))


def records(text):
    header, *rows = table(text)
    return [dict(zip(header, row)) for row in rows]


def count(name, uid):
    t = Base.metadata.tables[name]
    with db.session_scope() as s:
        if "user_id" in t.c:
            return s.scalar(select(func.count()).select_from(t).where(t.c.user_id == uid))
        sessions = Base.metadata.tables["lift_session"]
        return s.scalar(select(func.count()).select_from(t).join(sessions).where(sessions.c.user_id == uid))


def fill(uid):
    """Rows in each of the nine new tables, through the services where they are routed."""
    session = lift(uid, ("Deadlift", 100, 5))["id"]
    assert "error" not in services.edit_entry(uid, "lift_session", session, {"notes": "heavy", "revision": 1}, "web")
    seed(uid)
    climb = record_climb(uid, on=ON, scale="V", grade="V4", attempts=2, completed=True, key=f"climb-{uid}-key",
                         approved=True)
    assert climb.get("status") == "recorded", climb
    waist = services.log_measurement(uid, {"kind": "waist", "value": 84, "date": DAY}, "claude")
    assert "error" not in services.edit_entry(uid, "measurement", waist["id"], {"value": 83}, "web")


# ---------------------------------------------------------------- 1. one value on every surface

def test_one_session_reads_the_same_on_the_log_data_trends_progress_and_export(person):
    made = lift(person, ("Deadlift", 100, 5), ("Deadlift", 110, 3))
    (session,) = services.get_log(person, date=DAY)["days"][0]["sessions"]
    assert session["id"] == made["id"] > 900 and session["revision"] == 1 and len(session["sets"]) == 2
    sets = rows_of(services.get_data(person, {"area": "lift_sets"}))
    assert sorted((r["session_id"], r["weight_kg"], r["reps"]) for r in sets) == [(made["id"], 100, 5),
                                                                                  (made["id"], 110, 3)]
    (whole,) = rows_of(services.get_data(person, {"area": "lift_sessions"}))
    assert whole["id"] == made["id"] and whole["sets"] == 2
    (today,) = [r for r in rows_of(services.get_data(person, {"area": "days"})) if r["date"] == DAY]
    assert today["lift_sessions"] == 1 and today["lift_sets"] == 2
    assert services.get_trends(person)["sessions"]["this_week"] == 1
    progress = services.get_progress(person, "Deadlift")
    assert "error" not in progress and "110" in str(progress)
    files = export.export_data(person)["files"]
    assert [(r["session_id"], r["exercise"], r["weight_kg"]) for r in records(files["lift_sets.csv"])] == [
        (str(made["id"]), "Deadlift", "100"), (str(made["id"]), "Deadlift", "110")]
    (row,) = records(files["lift_sessions.csv"])
    assert row["id"] == str(made["id"]) and list(row) == old_header(person, "lift_sessions.csv")
    (meta,) = records(files["lift_session_metadata.csv"])
    assert (meta["id"], meta["revision"], meta["zone"]) == (str(made["id"]), "1", "Asia/Kolkata")


def old_header(uid, name):
    """The header the file has from the old table: the legacy export's."""
    return table(export.export_data(uid, legacy=True)["files"][name])[0]


def test_one_days_food_reads_the_same_on_the_log_data_trends_and_export(person):
    roti = seed(person)
    food = services.get_log(person, date=DAY)["days"][0]["food"]
    (entry,) = food["meals"]["dinner"]
    assert food["total_kcal"] == 240 and entry["revision"] == 1 and entry["saved_food_name"] == "Roti"
    assert entry["saved_food_id"] == roti > 400
    summed = services.get_data(person, {"area": "food", "totals": {"kcal": ["sum", "count"]}})
    assert "error" not in summed and summed["totals"]["values"] == [420, 2]
    days = {r["date"]: r["kcal"] for r in rows_of(services.get_data(person, {"area": "days"}))}
    assert days[DAY] == 240 and days[YESTERDAY] == 180
    (saved,) = rows_of(services.get_data(person, {"area": "saved_foods"}))
    assert saved["id"] == roti and saved["times_logged"] == 1
    trend = services.get_trends(person)
    assert "error" not in trend and trend["calories"]["days_logged_28d"] == 1  # today counts once it is over
    files = export.export_data(person)["files"]
    eaten = records(files["food_entries.csv"])
    assert [(r["description"], r["kcal"], r["saved_food"]) for r in eaten] == [("Roti", "240", "Roti"),
                                                                                ("Dal", "180", "")]
    assert list(eaten[0]) == old_header(person, "food_entries.csv")
    assert [r["name"] for r in records(files["saved_foods.csv"])] == ["Roti"]
    assert [r["revision"] for r in records(files["food_entry_metadata.csv"])] == ["1", "1"]
    assert [(r["id"], r["revision"]) for r in records(files["saved_food_metadata.csv"])] == [(str(roti), "1")]


def test_cardio_reads_the_same_on_the_log_data_trends_goals_and_export(person):
    seed(person)
    (run,) = services.get_log(person, date=DAY)["days"][0]["cardio"]
    assert run["exercise"] == "Outdoor Run" and run["revision"] == 1 and run["id"] > 800
    (row,) = rows_of(services.get_data(person, {"area": "cardio"}))
    assert (row["id"], row["activity"], row["minutes"]) == (run["id"], "Outdoor Run", 30)
    (today,) = [r for r in rows_of(services.get_data(person, {"area": "days"})) if r["date"] == DAY]
    assert today["cardio_entries"] == 1 and today["cardio_minutes"] == 30
    assert services.get_trends(person)["cardio"]["minutes_this_week"] == 30
    goal = services.set_goal(person, {"kind": "cardio_best", "exercise": "Outdoor Run", "distance_km": 5,
                                      "target_value": 27, "target_date": "2027-02-01"}, "claude")
    assert "error" not in goal, goal
    (held,) = services.get_goals(person)["goals"]
    assert held["latest"] is not None and "30" in str(held["latest"])
    files = export.export_data(person)["files"]
    (exported,) = records(files["cardio_entries.csv"])
    assert (exported["id"], exported["exercise"]) == (str(run["id"]), "Outdoor Run")
    (meta,) = records(files["cardio_metadata.csv"])
    assert (meta["id"], meta["revision"], meta["zone"]) == (str(run["id"]), "1", "Asia/Kolkata")


def test_a_lift_goal_and_the_list_of_logged_lifts_read_the_new_sessions(person):
    lift(person, ("Deadlift", 120, 5))
    goal = services.set_goal(person, {"kind": "lift", "exercise": "Deadlift", "target_value": 160,
                                      "target_date": "2027-03-01"}, "claude")
    assert "error" not in goal, goal
    (held,) = services.get_goals(person)["goals"]
    assert held["latest"] is not None
    with db.session_scope() as s:
        deadlift = s.scalar(select(Exercise.id).where(Exercise.name == "Deadlift"))
        assert deadlift in account._logged(s, person)
    assert services.whoami(person).get("setup", {}).get("missing", []).count("lift_session") == 0


def test_the_28_day_grid_and_the_12_week_read_take_the_new_rows(person):
    lift(person, ("Deadlift", 100, 5), on=(ON - timedelta(days=100)).isoformat())
    lift(person, ("Deadlift", 110, 5))
    seed(person)
    grid = {d["date"]: d for d in services.get_days(person)["days"]}
    assert (grid[DAY]["lift_sessions"], grid[DAY]["cardio_minutes"], grid[DAY]["kcal"]) == (1, 30, 240)
    assert grid[YESTERDAY]["kcal"] == 180
    weeks = services.get_progress(person, "Deadlift")["lift"]["same_weeks"]
    assert (weeks["kcal_average"], weeks["kcal_days_logged"]) == (180, 1)  # the day before: today counts once it is over


def test_the_timeline_and_the_batched_reads_take_the_new_rows(person, make_user):
    other = make_user(time_zone="UTC").id
    made = lift(person, ("Deadlift", 100, 5))
    seed(person)
    page = context_timeline.read_timeline(person, start=BEFORE, end=ON, for_assistant=False)
    found = {(e["kind"], e["id"]) for e in page["entries"]}
    assert ("lift", made["id"]) in found and len([k for k, _ in found if k == "food"]) == 2
    assert [k for k, _ in found].count("cardio") == 1
    (session,) = [e for e in page["entries"] if e["kind"] == "lift"]
    assert [s["weight_kg"] for s in session["data"]["sets"]] == [100]
    batch = context_queries.get_data_batch(person, [{"area": "food", "totals": {"kcal": ["sum"]}},
                                                    {"area": "lift_sets"}])
    assert batch["results"][0]["result"]["totals"]["values"] == [420]
    assert len(batch["results"][1]["result"]["rows"]) == 1
    assert context_timeline.read_timeline(other, start=BEFORE, end=ON, for_assistant=False)["entries"] == []


def test_the_owner_counts_and_the_close_command_count_the_new_entries(person, make_user):
    other = make_user(time_zone="UTC").id
    lift(person, ("Deadlift", 100, 5))
    seed(person)
    services.log_measurement(person, {"kind": "waist", "value": 84, "date": DAY}, "claude")
    entries = {line["account_id"]: line["entries"] for line in owner.owner_accounts()["accounts"]}
    assert entries[person] == 5 and entries[other] == 0  # a session, a run, two foods, a measurement
    with db.session_scope() as s:
        user = s.get(User, person)
        s.expunge(user)
    assert " 5 entries" in close_account._look(user)


# ---------------------------------------------------------------- 2. another account sees nothing

def test_a_second_account_sees_nothing_of_the_first(person, make_user):
    other = make_user(time_zone="Asia/Kolkata").id
    lift(person, ("Deadlift", 100, 5))
    seed(person)
    assert set(services.get_log(other, date=DAY)["totals"].values()) == {0}
    for area in ("lift_sets", "lift_sessions", "cardio", "food", "saved_foods"):
        assert rows_of(services.get_data(other, {"area": area})) == [], area
    trend = services.get_trends(other)
    assert trend["sessions"]["this_week"] == 0 and trend["cardio"]["minutes_this_week"] == 0
    assert all(r["lift_sessions"] == r["cardio_entries"] == r["food_entries"] == 0
               for r in rows_of(services.get_data(other, {"area": "days", "from_date": YESTERDAY})))
    assert all(d["lift_sessions"] == d["cardio_entries"] == d["food_entries"] == 0
               for d in services.get_days(other)["days"])
    assert services.get_progress(other, "Deadlift")["lift"]["sessions"] == 0
    assert services.get_goals(other)["goals"] == []
    files = export.export_data(other)["files"]
    for name in (*ENTRY_FILES, "lift_session_metadata.csv", "cardio_metadata.csv", "food_entry_metadata.csv",
                 "saved_food_metadata.csv", "fitness_revisions.csv"):
        assert records(files[name]) == [], name
    assert context_queries.get_data_batch(other, [{"area": "food"}])["results"][0]["result"]["rows"] == []


# ---------------------------------------------------------------- 3. the import

def imp(uid, *rows, dry):
    sent = {"rows": list(rows), "dry_run": True, "weight_unit": "kg", "distance_unit": "km"}
    return services.import_entries(uid, sent, "claude") if dry else brought_in(uid, sent)


def stored(model, uid):
    with db.session_scope() as s:
        return [(r.logged_by, bool(r.dedupe_key)) for r in s.scalars(select(model).where(model.user_id == uid))]


def test_each_kind_imports_to_the_new_store_once(person, make_user):
    other = make_user(time_zone="UTC").id
    cases = (({"kind": "lift_session", "date": YESTERDAY, "sets": [{"exercise": "Deadlift", "weight": 100,
                                                                    "reps": 5}]}, fitness_store.ActivitySession),
             ({"kind": "cardio_entry", "date": YESTERDAY, "exercise": "Outdoor Run", "minutes": 30, "distance": 5},
              fitness_store.ActivityCardio),
             ({"kind": "food_entry", "date": YESTERDAY, "entries": [{"description": "Dal", "kcal": 180,
                                                                     "meal": "lunch"}]}, fitness_store.FoodLog))
    for row, model in cases:
        preview = imp(person, row, dry=True)
        assert preview["row_outcomes"]["written"] == 1 and stored(model, person) == [], (row["kind"], preview)
        done = imp(person, row, dry=False)
        assert done["row_outcomes"]["written"] == 1, (row["kind"], done)
        assert stored(model, person) == [("import", True)], row["kind"]
        again = imp(person, row, dry=False)
        assert again["row_outcomes"]["already_there"] == 1 and len(stored(model, person)) == 1, row["kind"]
        assert stored(model, other) == []
    for name in ("lift_session", "cardio_entry", "food_entry"):
        assert count(name, person) == 0, name
    with db.session_scope() as s:
        assert len(imports._imported_since(s, person, db.utcnow() - timedelta(hours=1))) == 3
    assert services.get_log(person, date=YESTERDAY)["totals"] == {
        "sessions": 1, "weigh_ins": 0, "measurements": 0, "food_entries": 1, "cardio_entries": 1}


# ---------------------------------------------------------------- 4. erasure

def test_a_purge_empties_the_nine_new_tables_and_leaves_another_account(person, make_user):
    other = make_user(time_zone="UTC").id
    fill(person)
    fill(other)
    before, theirs = {t: count(t, person) for t in NEW_TABLES}, {t: count(t, other) for t in NEW_TABLES}
    assert all(before.values()) and all(theirs.values()), (before, theirs)
    done = account.purge(person)
    assert done["purged"] and {t: done["rows"][t] for t in NEW_TABLES} == before
    assert {t: count(t, person) for t in NEW_TABLES} == dict.fromkeys(NEW_TABLES, 0)
    assert {t: count(t, other) for t in NEW_TABLES} == theirs
    from app import web
    assert web.holds_health_data(person) is False and web.holds_health_data(other) is True


def test_deleting_the_account_empties_the_nine_new_tables_and_leaves_another_account(person, make_user):
    other = make_user(time_zone="UTC").id
    fill(person)
    fill(other)
    before, theirs = {t: count(t, person) for t in NEW_TABLES}, {t: count(t, other) for t in NEW_TABLES}
    with db.session_scope() as s:
        shown = account._extra_counts(s, person, closure=True)
    assert {t: shown[t] for t in NEW_TABLES} == before  # the delete page counts them
    done = account.delete_account(person)
    assert done["deleted"] and {t: done["rows"][t] for t in NEW_TABLES} == before
    assert {t: count(t, person) for t in NEW_TABLES} == dict.fromkeys(NEW_TABLES, 0)
    assert {t: count(t, other) for t in NEW_TABLES} == theirs


def test_the_registry_names_each_new_table_children_first():
    erased = [m.__table__.name for m in account.ERASED]
    added = {m.__table__.name for m in account.ADDED}
    assert set(NEW_TABLES) <= set(erased) and set(NEW_TABLES) <= added
    assert erased.index("activity_set") < erased.index("activity_session")
    assert erased.index("food_log") < erased.index("food_saved")
    assert not {*NEW_TABLES} & {m.__tablename__ for m in account.NOT_HEALTH}


def test_a_saved_food_alone_is_health_data(person):
    from app import web
    assert web.holds_health_data(person) is False
    services_free = fitness_store.FoodSaved(user_id=person, name="Roti", name_key="roti", serving_label="1 roti",
                                            kcal_per_serving=120)
    with db.session_scope() as s:
        s.add(services_free)
    assert web.holds_health_data(person) is True


# ---------------------------------------------------------------- 5. rows from before the switch

@pytest.mark.old_side
def test_rows_from_before_the_switch_stay_in_the_legacy_export_alone_and_go_with_a_purge(tmp_path):
    """On the real clock: the old rows are dated 3 days before today in UTC, so the reads below always reach them."""
    previous = config.get_settings()
    old = (datetime.now(timezone.utc).date() - timedelta(days=3)).isoformat()
    url = "sqlite:///" + (tmp_path / "before.db").as_posix()
    new_database(url)
    try:
        config.use_settings(settings(database_url=url))
        with db.session_scope() as s:
            exercises.sync(s)
            run = s.scalar(select(Exercise.id).where(Exercise.name == "Outdoor Run"))
            deadlift = s.scalar(select(Exercise.id).where(Exercise.name == "Deadlift"))
        db.dispose()
        engine = db.make_engine(url)
        with engine.begin() as c:
            stamp = "CURRENT_TIMESTAMP,CURRENT_TIMESTAMP"
            c.exec_driver_sql(f"""INSERT INTO user (provider,subject,time_zone,created_at,updated_at,last_seen_at)
                VALUES ('workos','before','UTC',{stamp},CURRENT_TIMESTAMP)""")
            c.exec_driver_sql(f"""INSERT INTO lift_session(id,user_id,date,notes,dedupe_key,logged_by,created_at,
                updated_at) VALUES (7,1,'{old}','old notes','old','import',{stamp})""")
            c.exec_driver_sql(f"""INSERT INTO lift_set(session_id,exercise_id,set_number,weight_kg,reps)
                VALUES (7,{deadlift},1,77.5,5)""")
            c.exec_driver_sql(f"""INSERT INTO cardio_entry(id,user_id,date,exercise_id,minutes,notes,dedupe_key,
                logged_by,created_at,updated_at) VALUES (8,1,'{old}',{run},41,'old run','old','web',{stamp})""")
            c.exec_driver_sql(f"""INSERT INTO saved_food(id,user_id,name,name_key,serving_label,kcal_per_serving,
                created_at,updated_at) VALUES (5,1,'Old roti','old roti','1 roti',99,{stamp})""")
            c.exec_driver_sql(f"""INSERT INTO food_entry(id,user_id,date,meal,description,kcal,source,estimated,
                saved_food_id,servings,dedupe_key,logged_by,created_at,updated_at) VALUES (9,1,'{old}','lunch',
                'Old dal',181,'saved_food',0,5,1,'old','web',{stamp})""")
            c.exec_driver_sql(f"""INSERT INTO context_climb(user_id,on_date,scale,grade,attempts,completed,request_key)
                VALUES (1,'{old}','V','Old V3',2,1,'old-key')""")
            c.exec_driver_sql("""INSERT INTO entry_version(user_id,kind,entry_id,created_at,by,why,before)
                VALUES (1,'lift_session',7,CURRENT_TIMESTAMP,'web','edit','{"notes": "older notes"}')""")
        engine.dispose()
        _switch(url)
        config.use_settings(settings(database_url=url, rebuild_enabled=True, **WRITERS))
        kept = export.export_data(1, legacy=True)["files"]
        new = export.export_data(1)["files"]
        for name, text in (("lift_sessions.csv", "old notes"), ("lift_sets.csv", "77.5"),
                           ("cardio_entries.csv", "old run"), ("food_entries.csv", "Old dal"),
                           ("saved_foods.csv", "Old roti"), ("context_climbs.csv", "Old V3"),
                           ("entry_versions.csv", "older notes")):
            assert text in kept[name] and text not in new.get(name, ""), name
        assert "lift_session_metadata.csv" not in kept and "fitness_revisions.csv" not in kept
        found = services.get_log(1, date=old, any_date=True)
        assert set(found["totals"].values()) == {0}, found
        for area in ("lift_sets", "cardio", "food", "saved_foods"):
            assert rows_of(services.get_data(1, {"area": area, "from_date": old})) == [], area
        assert {line["account_id"]: line["entries"] for line in owner.owner_accounts()["accounts"]}[1] == 0
        with db.session_scope() as s:  # the import limit counts the imported session from before the switch
            assert len(imports._imported_since(s, 1, db.utcnow() - timedelta(hours=1))) == 1
        assert account.purge(1)["purged"]
        assert {t: count(t, 1) for t in OLD_TABLES} == dict.fromkeys(OLD_TABLES, 0)
    finally:
        db.dispose()
        config.use_settings(previous)


def test_the_new_store_keeps_its_own_versions_in_the_export(person):
    made = lift(person, ("Deadlift", 100, 5))
    assert "error" not in services.edit_entry(person, "lift_session", made["id"], {"notes": "heavy", "revision": 1},
                                              "web")
    files = export.export_data(person)["files"]
    (kept,) = records(files["fitness_revisions.csv"])
    assert (kept["kind"], kept["entry_id"], kept["why"]) == ("lift_session", str(made["id"]), "edit")
    assert "Deadlift" in kept["before"] and records(files["entry_versions.csv"]) == []
    assert "fitness_revisions.csv" in files["README.txt"] and "lift_session_metadata.csv" in files["README.txt"]
    assert "fitness_revisions.csv" not in export.export_data(person, legacy=True)["files"]["README.txt"]
