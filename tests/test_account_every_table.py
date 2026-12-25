"""Deleting an account, or its health data, on a database that has been through the move: a person with rows in every
table there is, those of before the move and the pilot's notes and climbs among them, is left with none, and the person
beside them keeps every row. The old rows go in before the move, as on the live site: after it their tables take no
write. Synthetic data only; SQLite files of the test's own; no network."""

from datetime import datetime, timezone

import pytest
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app import config, db, exercises, fitness_store, services, weight_store, web
from app.models import Base, Exercise, User, user_tables
from app.move import RETIRED
from app.services import account, consent
from tests.conftest import WRITER, new_database, settings

LEAVING, STAYING = 1, 2
OLD_DAY, NEW_DAY = "2026-12-01", "2026-12-15"
NOTE = "0" * 32
# A row of each table of before the move and of the pilot, for one person.
OLD = """
INSERT INTO user (id,provider,subject,time_zone,created_at,updated_at,last_seen_at)
    VALUES ({uid},'workos','person-{uid}','UTC',{now},{now},{now});
INSERT INTO bodyweight (id,user_id,date,kg,logged_by,dedupe_key,created_at,updated_at)
    VALUES ({uid},{uid},'{day}',80,'web','old',{now},{now});
INSERT INTO measurement (id,user_id,date,kind,value,unit,logged_by,dedupe_key,created_at,updated_at)
    VALUES ({uid},{uid},'{day}','waist',84,'cm','web','old',{now},{now});
INSERT INTO lift_session (id,user_id,date,notes,dedupe_key,logged_by,created_at,updated_at)
    VALUES ({uid},{uid},'{day}','old notes','old','web',{now},{now});
INSERT INTO lift_set (session_id,exercise_id,set_number,weight_kg,reps) VALUES ({uid},{lift},1,77.5,5);
INSERT INTO cardio_entry (id,user_id,date,exercise_id,minutes,notes,dedupe_key,logged_by,created_at,updated_at)
    VALUES ({uid},{uid},'{day}',{run},41,'old run','old','web',{now},{now});
INSERT INTO saved_food (id,user_id,name,name_key,serving_label,kcal_per_serving,created_at,updated_at)
    VALUES ({uid},{uid},'Old roti','old roti','1 roti',99,{now},{now});
INSERT INTO food_entry (id,user_id,date,meal,description,kcal,source,estimated,saved_food_id,servings,dedupe_key,
    logged_by,created_at,updated_at)
    VALUES ({uid},{uid},'{day}','lunch','Old dal',181,'saved_food',0,{uid},1,'old','web',{now},{now});
INSERT INTO goal (id,user_id,kind,unit,start_value,start_date,direction,target_value,target_date,status,text,created_at,
    updated_at) VALUES ({uid},{uid},'bodyweight','kg',80,'{day}','down',75,'2027-03-31','open','',{now},{now});
INSERT INTO routine (id,user_id,name,name_key,lifts,saved_on,created_at,updated_at)
    VALUES ({uid},{uid},'Push day','push day','[]','{day}',{now},{now});
INSERT INTO program (id,user_id,name,start_on,blocks,created_at,updated_at)
    VALUES ({uid},{uid},'Old','{day}','[]',{now},{now});
INSERT INTO entry_version (user_id,kind,entry_id,created_at,by,why,before)
    VALUES ({uid},'lift_session',{uid},{now},'web','edit','older');
INSERT INTO write_key (user_id,key,function,fingerprint,answer,created_at)
    VALUES ({uid},'old-key-0001','log','prior','old answer',{now});
INSERT INTO context_climb (user_id,on_date,scale,grade,attempts,completed,request_key)
    VALUES ({uid},'{day}','V','V3',2,1,'old-key');
INSERT INTO athlete_context_permission (user_id,retain,share) VALUES ({uid},1,1);
INSERT INTO athlete_context_record (user_id,id,kind,scope,text,revision)
    VALUES ({uid},'{note}','constraint','Bench Press','Old shoulder note',1);
INSERT INTO athlete_context_version (user_id,record_id,revision,payload) VALUES ({uid},'{note}',1,'null');
INSERT INTO athlete_context_receipt (user_id,operation,key_hash,fingerprint,record_id,revision)
    VALUES ({uid},'create','abc','def','{note}',1)
"""
BEFORE = (*RETIRED, "entry_version")  # the move takes the old write keys into fitness_receipt itself
KEPT_BY_A_PURGE = {"call_log", "consent_event", "question_choice", "memory_choice"}  # the yeses and choices, which are no
# record of the person's health: what stays, and why, is in app/services/account.py


def ok(answer: dict) -> dict:
    assert "error" not in answer, answer
    return answer


def log_everything(uid: int) -> None:
    """What the person logs since the move, one of each kind."""
    by = {"date": NEW_DAY}
    ok(services.log_bodyweight(uid, {"kg": 81, "mode": "reading", **by}, "web"))
    ok(services.log_measurement(uid, {"kind": "waist", "value": 85, **by}, "web"))
    lifted = ok(services.log_lifts(uid, {"sets": [{"exercise": "Deadlift", "weight_kg": 100, "reps": 5}], **by}, "web"))
    ok(services.edit_entry(uid, "lift_session", lifted["id"], {"notes": "heavy", "revision": 1}, "web"))
    ok(services.log_cardio(uid, {"exercise": "Outdoor Run", "minutes": 30, **by}, "web"))
    ok(services.save_food(uid, {"name": "Roti", "serving_label": "1 roti", "kcal_per_serving": 120}, "web"))
    ok(services.log_food(uid, {"entries": [{"description": "Dal", "kcal": 200}], **by}, "web"))
    ok(services.set_goal(uid, {"kind": "bodyweight", "target_value": 75, "target_date": "2027-03-31"}, "web"))
    ok(services.save_routine(uid, {"name": "Pull day", "lifts": [{"exercise": "Deadlift", "sets": 3, "reps": 5}]}, "web"))


@pytest.fixture
def two(tmp_path, monkeypatch):
    """Two people with a row in every old table, moved, who then logged one of everything."""
    monkeypatch.setattr(db, "utcnow", lambda: datetime(2026, 12, 17, 12, tzinfo=timezone.utc))
    previous = config.get_settings()
    url = f"sqlite:///{(tmp_path / 'moved.db').as_posix()}"
    new_database(url)
    try:
        engine = db.make_engine(url)
        with Session(engine) as s, s.begin():
            exercises.sync(s)
            lift, run = (s.scalar(select(Exercise.id).where(Exercise.name == name)) for name in ("Deadlift", "Outdoor Run"))
        areas = fitness_store.areas()
        with engine.begin() as c:
            for uid in (LEAVING, STAYING):
                for statement in OLD.format(uid=uid, day=OLD_DAY, now="'2026-12-17 11:00:00.000000'", lift=lift, run=run,
                                            note=NOTE).split(";"):
                    c.exec_driver_sql(statement)
        with weight_store.exclusive(engine, (weight_store.writer.name, *(t for a in areas for t in a.retired))) as c:
            for area in areas:
                weight_store.switch(c, area, WRITER, dict.fromkeys(area.old, 100))
        engine.dispose()
        config.use_settings(settings(database_url=url))
        for uid in (LEAVING, STAYING):
            ok(consent.agree(uid, consent.BOXES))
            log_everything(uid)
        yield
    finally:
        db.dispose()
        config.use_settings(previous)


def rows(uid: int) -> dict[str, list]:
    """Every row of the person in every table that has a person, and the sets of their old sessions."""
    tables = Base.metadata.tables
    with db.new_session() as s:
        held = {name: s.execute(select(tables[name]).where(tables[name].c.user_id == uid)).all() for name in user_tables()}
        held["lift_set"] = s.execute(select(tables["lift_set"]).where(tables["lift_set"].c.session_id == uid)).all()
    return {name: sorted(map(repr, found)) for name, found in held.items()}


def left(uid: int) -> set[str]:
    return {name for name, found in rows(uid).items() if found}


def test_the_person_has_a_row_in_every_old_table_and_the_old_tables_take_no_write(two):
    assert set(BEFORE) <= left(LEAVING) and set(BEFORE) <= left(STAYING)
    assert {"weight_reading", "measurement_event", "activity_session", "activity_set", "activity_cardio", "food_saved",
            "food_log", "plan_goal", "plan_routine", "fitness_revision"} <= left(LEAVING)
    with pytest.raises(Exception, match="retired"), db.session_scope() as s:
        s.execute(Base.metadata.tables["athlete_context_record"].update().values(text="changed"))


def test_deleting_the_account_leaves_no_row_in_any_table(two):
    theirs = rows(STAYING)
    done = account.delete_account(LEAVING)
    assert done["deleted"] is True
    for name in RETIRED:
        assert name == "lift_set" or done["rows"][name] == 1, name  # a session's sets go with it, and are not counted
    assert left(LEAVING) == set()
    assert rows(STAYING) == theirs
    with db.new_session() as s:
        assert s.scalars(select(User.id)).all() == [STAYING]
        assert s.scalar(select(func.count()).select_from(Base.metadata.tables["lift_set"])) == 1  # the other person's


def test_erasing_the_health_data_leaves_the_choices_alone_and_nothing_else(two):
    theirs = rows(STAYING)
    done = account.purge(LEAVING)
    assert done["purged"] is True
    assert left(LEAVING) - {"fitness_receipt"} <= KEPT_BY_A_PURGE
    assert rows(STAYING) == theirs
    assert web.holds_health_data(LEAVING) is False and web.holds_health_data(STAYING) is True


def test_the_delete_page_counts_the_rows_of_before_the_move_too(two):
    counts = dict(web._delete_counts(LEAVING))
    for name in ("Weigh-ins", "Measurements", "Lift sessions", "Cardio sessions", "Food entries", "Saved foods", "Goals",
                 "Routines"):
        assert counts[name] == 2, (name, counts)
    assert (counts["Programs"], counts["Saved notes"]) == (1, 1)
