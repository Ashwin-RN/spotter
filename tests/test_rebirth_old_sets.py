"""An account's old sets go with it, and another account's old sets stay, after the switch.

tests/test_rebirth_old_rows.py counts every old table but lift_set, which has no user_id: this counts the sets
through their sessions, by value, for both accounts.
"""
import pytest
from sqlalchemy import select, text

from app import config, db, exercises
from app.models import Exercise
from app.services import account
from tests.conftest import new_database, settings
from tests.test_rebirth_food import WRITERS, _switch

STAMP = "CURRENT_TIMESTAMP,CURRENT_TIMESTAMP"

pytestmark = pytest.mark.old_side  # it starts before the switch


def _sets(uid):
    with db.session_scope() as s:
        return s.execute(text("SELECT st.set_number, st.weight_kg, st.reps FROM lift_set st JOIN lift_session se "
                              "ON se.id = st.session_id WHERE se.user_id = :u ORDER BY st.set_number"),
                         {"u": uid}).all()


def _orphans():
    with db.session_scope() as s:
        return s.scalar(text("SELECT count(*) FROM lift_set WHERE session_id NOT IN (SELECT id FROM lift_session)"))


def _database(tmp_path, name):
    url = "sqlite:///" + (tmp_path / name).as_posix()
    new_database(url)
    config.use_settings(settings(database_url=url))
    with db.session_scope() as s:
        exercises.sync(s)
        deadlift = s.scalar(select(Exercise.id).where(Exercise.name == "Deadlift"))
    db.dispose()
    engine = db.make_engine(url)
    with engine.begin() as c:
        for uid, kg in ((1, 77.5), (2, 60)):
            c.exec_driver_sql(f"""INSERT INTO user (id,provider,subject,time_zone,created_at,updated_at,last_seen_at)
                VALUES ({uid},'workos','sets-{uid}','UTC',{STAMP},CURRENT_TIMESTAMP)""")
            c.exec_driver_sql(f"""INSERT INTO lift_session(id,user_id,date,notes,dedupe_key,logged_by,created_at,
                updated_at) VALUES ({uid}0,{uid},'2026-12-10','old','old','web',{STAMP})""")
            for number, reps in ((1, 5), (2, 4)):
                c.exec_driver_sql(f"""INSERT INTO lift_set(session_id,exercise_id,set_number,weight_kg,reps)
                    VALUES ({uid}0,{deadlift},{number},{kg},{reps})""")
    engine.dispose()
    _switch(url)
    config.use_settings(settings(database_url=url, rebuild_enabled=True, **WRITERS))


def test_deleting_the_account_takes_its_old_sets_and_leaves_the_other_accounts(tmp_path):
    previous = config.get_settings()
    try:
        _database(tmp_path, "sets-delete.db")
        assert _sets(1) == [(1, 77.5, 5), (2, 77.5, 4)] and _sets(2) == [(1, 60.0, 5), (2, 60.0, 4)]
        done = account.delete_account(1)
        assert done["deleted"] and done["rows"]["lift_set"] == 2
        assert _sets(1) == [] and _sets(2) == [(1, 60.0, 5), (2, 60.0, 4)] and _orphans() == 0
    finally:
        db.dispose()
        config.use_settings(previous)


def test_a_purge_takes_its_old_sets_and_leaves_the_other_accounts(tmp_path):
    previous = config.get_settings()
    try:
        _database(tmp_path, "sets-purge.db")
        done = account.purge(1)
        assert done["purged"], done
        assert _sets(1) == [] and _sets(2) == [(1, 60.0, 5), (2, 60.0, 4)] and _orphans() == 0
    finally:
        db.dispose()
        config.use_settings(previous)
