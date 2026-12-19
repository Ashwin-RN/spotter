"""The switched food contract (Stage 5): saved foods, meals and what was eaten on the new store, on a fresh
independently migrated database. What the old tables did still holds: an entry keeps its own numbers when a saved food
changes, a missing nutrient stays unknown, an estimate stays marked. New here: every entry and saved food has a
revision, and ids start above the old tables'."""

from datetime import datetime, timezone

from alembic import command
import pytest
from sqlalchemy import func, select

from app import config, db, exercises, fitness_store, measure_store, services, weight_store
from app.services import account, consent, export
from tests.conftest import alembic_config, settings

NOW = datetime(2026, 12, 17, 12, tzinfo=timezone.utc)
DAY = "2026-12-17"
YESTERDAY = "2026-12-16"
ACTIVITY = {"lift_session": 900, "cardio_entry": 800, "climb": 700}
FLOORS = {"saved_food": 400, "food_entry": 300}
WRITERS = dict(weight_writer="candidate", measure_writer="candidate", activity_writer="candidate",
               food_writer="candidate")


def _migrated(tmp_path, name="food.db"):
    url = "sqlite:///" + (tmp_path / name).as_posix()
    command.upgrade(alembic_config(url), "head")
    return url


def _switch(url, *, food=True):
    engine = db.make_engine(url)
    try:
        weight_store.activate(engine, writer="candidate", historical_max=500)
        measure_store.activate(engine, writer="candidate", historical_max=600)
        fitness_store.activate(engine, "activity", writer="candidate", historical_max=ACTIVITY)
        if food:
            fitness_store.activate(engine, "food", writer="candidate", historical_max=FLOORS)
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


def eat(uid, *entries, by="claude", **data):
    return services.log_food(uid, {"entries": list(entries), "date": DAY, **data}, by)


def roti(uid, kcal=120, **more):
    return services.save_food(uid, {"name": "Roti", "serving_label": "1 roti", "kcal_per_serving": kcal, **more},
                              "claude")


def day(uid, on=DAY):
    return services.get_log(uid, date=on)["days"][0]["food"]


def entries_of(uid, on=DAY):
    return [e for rows in day(uid, on)["meals"].values() for e in rows]


# ---------------------------------------------------------------- entries

def test_an_entry_is_stored_above_the_old_ids_with_its_source_and_estimate(person):
    out = eat(person, {"description": "Dal", "kcal": 180, "meal": "lunch"},
              {"description": "Rice", "kcal": 200, "estimated": True, "meal": "lunch", "portion": "1 cup"})
    assert "error" not in out, out
    rows = entries_of(person)
    assert len(rows) == 2 and all(r["id"] > FLOORS["food_entry"] and r["revision"] == 1 for r in rows)
    by_name = {r["description"]: r for r in rows}
    assert by_name["Dal"]["estimated"] is False and by_name["Rice"]["estimated"] is True
    assert by_name["Rice"]["portion"] == "1 cup" and by_name["Dal"]["protein_g"] is None  # unknown, never 0
    assert day(person)["total_kcal"] == 380
    with db.session_scope() as s:
        assert s.scalar(select(func.count()).select_from(fitness_store.eaten)) == 2
        assert s.scalar(select(func.count()).select_from(db_table("food_entry"))) == 0


def db_table(name):
    from app.models import Base
    return Base.metadata.tables[name]


def test_a_saved_food_is_logged_by_servings_and_its_later_edit_rewrites_no_history(person):
    saved = roti(person, protein_g_per_serving=3)
    food_id = saved["food"]["id"]
    assert food_id > FLOORS["saved_food"] and saved["food"]["revision"] == 1
    out = eat(person, {"saved_food_id": food_id, "servings": 2, "meal": "dinner"})
    assert "error" not in out, out
    (row,) = entries_of(person)
    assert row["kcal"] == 240 and row["protein_g"] == 6 and row["source"] == "saved_food" and row["servings"] == 2
    again = roti(person, kcal=150)
    assert again["food"]["id"] == food_id and again["food"]["revision"] == 2
    (row,) = entries_of(person)
    assert row["kcal"] == 240  # what was eaten keeps the numbers it was logged with
    assert services.find_food(person, "roti")["saved"][0]["kcal_per_serving"] == 150


def test_same_name_foods_are_one_food_and_a_meal_adds_up(person):
    first = roti(person)
    assert roti(person, kcal=125)["food"]["id"] == first["food"]["id"]
    meal = services.save_food(person, {"name": "Lunch", "items": [{"description": "Dal", "kcal": 180},
                                                                  {"description": "Rice", "kcal": 200}]}, "claude")
    assert "error" not in meal, meal
    assert meal["food"]["kcal_per_serving"] == 380 and meal["food"]["id"] > FLOORS["saved_food"]
    out = eat(person, {"saved_food_id": meal["food"]["id"], "servings": 1, "meal": "lunch"})
    assert "error" not in out and day(person)["total_kcal"] == 380


def test_an_entry_is_edited_undone_deleted_and_restored_with_its_revision(person):
    eat(person, {"description": "Dal", "kcal": 180, "meal": "lunch", "protein_g": 9})
    (row,) = entries_of(person)
    item = row["id"]
    edit = services.edit_entry(person, "food_entry", item, {"kcal": 200, "revision": 1}, "web")
    assert edit["after"]["kcal"] == 200 and edit["after"]["revision"] == 2 and day(person)["total_kcal"] == 200
    assert services.edit_entry(person, "food_entry", item, {"kcal": 210, "revision": 1}, "web")[
        "error"] == "stale_revision"
    note = services.edit_entry(person, "food_entry", item, {"description": "Dal tadka", "revision": 2}, "web")
    assert note["after"]["kcal"] == 200  # a change of words never changes the calories
    undone = services.restore_entry(person, "food_entry", item, "web", undo_edit=True, revision=3)
    assert undone["undone"] and undone["entry"]["description"] == "Dal"
    assert services.delete_entry(person, "food_entry", item, "web", revision=4)["deleted"]
    assert day(person)["total_kcal"] == 0
    assert services.restore_entry(person, "food_entry", item, "web", revision=5)["restored"]
    assert day(person)["total_kcal"] == 200


def test_a_saved_food_is_deleted_and_restored_and_its_entries_stand(person):
    food_id = roti(person)["food"]["id"]
    eat(person, {"saved_food_id": food_id, "servings": 2, "meal": "dinner"})
    assert services.delete_entry(person, "saved_food", food_id, "web")["deleted"]
    assert services.find_food(person, "roti")["saved"] == [] and day(person)["total_kcal"] == 240
    assert services.restore_entry(person, "saved_food", food_id, "web")["restored"]
    assert services.find_food(person, "roti")["saved"][0]["id"] == food_id


def test_a_duplicate_inside_ten_minutes_writes_nothing(person):
    first = eat(person, {"description": "Dal", "kcal": 180, "meal": "lunch"})
    again = eat(person, {"description": "Dal", "kcal": 180, "meal": "lunch"})
    assert again["duplicate"] and len(entries_of(person)) == 1
    assert not eat(person, {"description": "Dal", "kcal": 180, "meal": "lunch"}, allow_repeat=True)["duplicate"]
    assert "error" not in first and day(person)["total_kcal"] == 360


# ---------------------------------------------------------------- one value on every surface

def test_readers_and_the_export_agree(person):
    food_id = roti(person)["food"]["id"]
    eat(person, {"saved_food_id": food_id, "servings": 2, "meal": "dinner"})
    eat(person, {"description": "Dal", "kcal": 180, "meal": "lunch"}, date=YESTERDAY)
    summed = services.get_data(person, {"area": "food", "totals": {"kcal": ["sum", "count"]}})
    assert "error" not in summed and summed["totals"]["values"] == [420, 2]
    trend = services.get_trends(person)
    assert "error" not in trend
    files = export.export_data(person)["files"]
    assert "Roti" in files["saved_foods.csv"] and "Dal" in files["food_entries.csv"]
    assert len(files["food_entries.csv"].strip().splitlines()) == 3
    repeat = services.find_food(person, "dal")
    assert "error" not in repeat


# ---------------------------------------------------------------- the shared transaction, permissions, erasure

def test_a_keyed_retry_writes_once(person):
    from app.services.weight import atomic
    sent = {"kind": "food", "entries": [{"description": "Dal", "kcal": 180}]}
    work = lambda: eat(person, {"description": "Dal", "kcal": 180, "meal": "lunch"}, allow_repeat=True)  # noqa: E731
    first = atomic(person, "log", "food-key-0001", sent, work)
    assert atomic(person, "log", "food-key-0001", sent, work) == first and len(entries_of(person)) == 1


def test_withdrawn_consent_refuses_and_purge_erases(person, make_user):
    other = make_user(time_zone="UTC").id
    eat(other, {"description": "Idli", "kcal": 80, "meal": "breakfast"})
    food_id = roti(person)["food"]["id"]
    eat(person, {"saved_food_id": food_id, "servings": 2, "meal": "dinner"})
    (row,) = entries_of(person)
    services.edit_entry(person, "food_entry", row["id"], {"kcal": 250, "revision": 1}, "web")
    consent.take_back(person, "assistant")
    assert "error" in eat(person, {"description": "Dal", "kcal": 180})
    consent.agree(person, consent.BOXES)
    assert account.purge(person)["purged"]
    with db.session_scope() as s:
        for table in (fitness_store.eaten, fitness_store.saved, fitness_store.revisions):
            assert s.scalar(select(func.count()).select_from(table).where(table.c.user_id == person)) == 0, table.name
    assert day(other)["total_kcal"] == 80
    for model in (fitness_store.FoodLog, fitness_store.FoodSaved):
        assert model in account.ERASED or model in account.OWNED, model


def test_another_account_cannot_reach_a_food(person, make_user):
    other = make_user(time_zone="UTC").id
    food_id = roti(person)["food"]["id"]
    eat(person, {"saved_food_id": food_id, "servings": 2, "meal": "dinner"})
    (row,) = entries_of(person)
    assert services.edit_entry(other, "food_entry", row["id"], {"kcal": 1}, "web")["error"] == "not_found"
    assert services.delete_entry(other, "food_entry", row["id"], "web")["error"] == "not_found"
    assert services.delete_entry(other, "saved_food", food_id, "web")["error"] == "not_found"
    borrowed = eat(other, {"saved_food_id": food_id, "servings": 1, "meal": "dinner"})
    assert "error" in borrowed or "errors" in borrowed  # another person's saved food is no food at all
    assert services.find_food(other, "roti")["saved"] == [] and day(person)["total_kcal"] == 240


# ---------------------------------------------------------------- the switch itself

def test_without_the_food_switch_food_stays_on_the_old_tables(tmp_path, make_user):
    previous = config.get_settings()
    url = _migrated(tmp_path, "no-food.db")
    _switch(url, food=False)
    try:
        config.use_settings(settings(database_url=url, rebuild_enabled=True, weight_writer="candidate",
                                     measure_writer="candidate", activity_writer="candidate"))
        uid = make_user(time_zone="UTC").id
        out = services.log_food(uid, {"entries": [{"description": "Dal", "kcal": 180}]}, "claude")
        assert "error" not in out
        with db.session_scope() as s:
            assert s.scalar(select(func.count()).select_from(fitness_store.eaten)) == 0
            assert s.scalar(select(func.count()).select_from(db_table("food_entry"))) == 1
    finally:
        db.dispose()
        config.use_settings(previous)


def test_an_old_food_id_reaches_nothing_and_the_old_tables_take_no_writes(tmp_path):
    previous = config.get_settings()
    url = "sqlite:///" + (tmp_path / "populated.db").as_posix()
    cfg = alembic_config(url)
    command.upgrade(cfg, "0025")
    engine = db.make_engine(url)
    with engine.begin() as c:
        c.exec_driver_sql("""INSERT INTO user (provider,subject,time_zone,created_at,updated_at,last_seen_at)
            VALUES ('workos','before','UTC',CURRENT_TIMESTAMP,CURRENT_TIMESTAMP,CURRENT_TIMESTAMP)""")
        c.exec_driver_sql("""INSERT INTO food_entry(id,user_id,date,meal,description,kcal,source,estimated,dedupe_key,
            logged_by,created_at,updated_at) VALUES (9,1,'2026-12-12','lunch','Old dal',180,'you_said',0,'old','web',
            CURRENT_TIMESTAMP,CURRENT_TIMESTAMP)""")
    command.upgrade(cfg, "head")
    engine.dispose()
    with pytest.raises(weight_store.WrongWriter):
        bad = db.make_engine(url)
        try:
            weight_store.activate(bad, writer="candidate", historical_max=500)
            measure_store.activate(bad, writer="candidate", historical_max=600)
            fitness_store.activate(bad, "activity", writer="candidate", historical_max=ACTIVITY)
            fitness_store.activate(bad, "food", writer="candidate", historical_max={**FLOORS, "food_entry": 8})
        finally:
            bad.dispose()
    engine = db.make_engine(url)
    fitness_store.activate(engine, "food", writer="candidate", historical_max=FLOORS)
    with pytest.raises(Exception, match="retired"):
        with engine.begin() as c:
            c.exec_driver_sql("UPDATE food_entry SET kcal = 1 WHERE id = 9")
    engine.dispose()
    try:
        config.use_settings(settings(database_url=url, rebuild_enabled=True, **WRITERS))
        consent.agree(1, consent.BOXES)
        assert services.get_log(1, date="2026-12-12", any_date=True)["days"][0]["food"]["total_kcal"] == 0
        assert services.edit_entry(1, "food_entry", 9, {"kcal": 1}, "web")["error"] == "not_found"
        assert "Old dal" in export.export_data(1, legacy=True)["files"]["food_entries.csv"]
        assert "Old dal" not in export.export_data(1)["files"]["food_entries.csv"]
    finally:
        db.dispose()
        config.use_settings(previous)
