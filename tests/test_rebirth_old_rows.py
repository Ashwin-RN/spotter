"""An account that holds rows from before the switch can still be deleted whole.

The old tables are retired at activation: a trigger refuses any insert or update on them. Deleting the account must
not need either, the saved food an old food entry points to included. On SQLite; PostgreSQL is not run here.
"""
from datetime import datetime, timedelta, timezone

import pytest
from sqlalchemy import select

from app import config, db, exercises
from app.models import Exercise, User
from app.services import account
from tests.conftest import new_database, settings
from tests.test_rebirth_activity_readers import count
from tests.test_rebirth_food import WRITERS, _switch

OLD = ("lift_session", "lift_set", "cardio_entry", "food_entry", "saved_food", "context_climb", "measurement",
       "bodyweight", "entry_version")

pytestmark = pytest.mark.old_side  # it starts before the switch


def test_deleting_an_account_with_rows_from_before_the_switch_leaves_none(tmp_path):
    previous = config.get_settings()
    old = (datetime.now(timezone.utc).date() - timedelta(days=3)).isoformat()
    url = "sqlite:///" + (tmp_path / "old-rows.db").as_posix()
    new_database(url)
    try:
        config.use_settings(settings(database_url=url))
        with db.session_scope() as s:
            exercises.sync(s)
            run = s.scalar(select(Exercise.id).where(Exercise.name == "Outdoor Run"))
            deadlift = s.scalar(select(Exercise.id).where(Exercise.name == "Deadlift"))
        db.dispose()
        engine = db.make_engine(url)
        stamp = "CURRENT_TIMESTAMP,CURRENT_TIMESTAMP"
        with engine.begin() as c:
            for uid, subject in ((1, "leaving"), (2, "staying")):
                c.exec_driver_sql(f"""INSERT INTO user (id,provider,subject,time_zone,created_at,updated_at,
                    last_seen_at) VALUES ({uid},'workos','{subject}','UTC',{stamp},CURRENT_TIMESTAMP)""")
                c.exec_driver_sql(f"""INSERT INTO lift_session(id,user_id,date,notes,dedupe_key,logged_by,created_at,
                    updated_at) VALUES ({uid}0,{uid},'{old}','old notes','old','web',{stamp})""")
                c.exec_driver_sql(f"""INSERT INTO lift_set(session_id,exercise_id,set_number,weight_kg,reps)
                    VALUES ({uid}0,{deadlift},1,77.5,5)""")
                c.exec_driver_sql(f"""INSERT INTO cardio_entry(user_id,date,exercise_id,minutes,notes,dedupe_key,
                    logged_by,created_at,updated_at) VALUES ({uid},'{old}',{run},41,'old run','old','web',{stamp})""")
                c.exec_driver_sql(f"""INSERT INTO saved_food(id,user_id,name,name_key,serving_label,kcal_per_serving,
                    created_at,updated_at) VALUES ({uid}0,{uid},'Old roti','old roti','1 roti',99,{stamp})""")
                c.exec_driver_sql(f"""INSERT INTO food_entry(user_id,date,meal,description,kcal,source,estimated,
                    saved_food_id,servings,dedupe_key,logged_by,created_at,updated_at) VALUES ({uid},'{old}','lunch',
                    'Old dal',181,'saved_food',0,{uid}0,1,'old','web',{stamp})""")
                c.exec_driver_sql(f"""INSERT INTO context_climb(user_id,on_date,scale,grade,attempts,completed,
                    request_key) VALUES ({uid},'{old}','V','Old V3',2,1,'old-key')""")
                c.exec_driver_sql(f"""INSERT INTO measurement(user_id,date,kind,value,unit,logged_by,dedupe_key,
                    created_at,updated_at) VALUES ({uid},'{old}','waist',84,'cm','web','old',{stamp})""")
                c.exec_driver_sql(f"""INSERT INTO bodyweight(user_id,date,kg,logged_by,dedupe_key,created_at,
                    updated_at) VALUES ({uid},'{old}',80,'web','old',{stamp})""")
                c.exec_driver_sql(f"""INSERT INTO entry_version(user_id,kind,entry_id,created_at,by,why,before)
                    VALUES ({uid},'lift_session',{uid}0,CURRENT_TIMESTAMP,'web','edit','{{"notes": "older"}}')""")
        engine.dispose()
        _switch(url)
        config.use_settings(settings(database_url=url, rebuild_enabled=True, **WRITERS))
        before = {t: count(t, 2) for t in OLD if t != "lift_set"}
        assert all(before.values()), before
        assert all(count(t, 1) for t in OLD if t != "lift_set")
        done = account.delete_account(1)
        assert done["deleted"], done
        assert {t: count(t, 1) for t in OLD if t != "lift_set"} == dict.fromkeys([t for t in OLD if t != "lift_set"], 0)
        with db.session_scope() as s:
            assert s.get(User, 1) is None and s.get(User, 2) is not None
        assert {t: count(t, 2) for t in OLD if t != "lift_set"} == before  # the other account keeps every old row
    finally:
        db.dispose()
        config.use_settings(previous)
