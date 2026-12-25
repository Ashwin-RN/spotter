from alembic import command
from sqlalchemy import create_engine, inspect, text

from tests.conftest import alembic_config
from tests.test_hardening_schema import tables_after_0028


def test_additive_extension_round_trip_preserves_old_data(tmp_path):
    address = "sqlite:///" + (tmp_path / "migration-drill.db").as_posix()
    cfg = alembic_config(address)
    command.upgrade(cfg, "0020")
    engine = create_engine(address)
    try:
        with engine.begin() as s:
            s.execute(text("INSERT INTO user (provider, subject, created_at, updated_at, last_seen_at) "
                           "VALUES ('workos','migration-fixture',CURRENT_TIMESTAMP,CURRENT_TIMESTAMP,CURRENT_TIMESTAMP)"))
            uid = s.scalar(text("SELECT id FROM user WHERE subject='migration-fixture'"))
            s.execute(text("INSERT INTO bodyweight (user_id,date,kg,logged_by,dedupe_key,created_at,updated_at) "
                           "VALUES (:id,'2026-12-17',80,'web','fixture',CURRENT_TIMESTAMP,CURRENT_TIMESTAMP)"), {"id": uid})
        original = set(inspect(engine).get_table_names())
        command.upgrade(cfg, "0037")
        added = set(inspect(engine).get_table_names()) - original
        assert added - tables_after_0028() == {"athlete_context_permission", "athlete_context_record", "athlete_context_version",
                         "athlete_context_receipt", "context_climb", "fitness_writer", "weight_reading",
                         "weight_revision", "fitness_receipt", "weight_proposal",
                         # 0024 to 0026 (2026-12-19): measurements, activities and food
                         "measurement_event", "measurement_revision", "activity_session", "activity_set",
                         "activity_cardio", "activity_climb", "fitness_revision", "food_saved", "food_log",
                         # 0027 (2026-12-19): goals, routines and the program
                         "plan_goal", "plan_routine", "plan_program", "plan_change",
                         # 0028 (2026-12-19): private notes
                         "memory_note", "memory_revision", "memory_choice"}
        command.downgrade(cfg, "0020")
        assert set(inspect(engine).get_table_names()) == original
        command.upgrade(cfg, "0037")
        with engine.connect() as s:
            assert s.scalar(text("SELECT kg FROM bodyweight WHERE user_id=:id"), {"id": uid}) == 80
            assert set(inspect(s).get_table_names()) == original | added
    finally:
        engine.dispose()
