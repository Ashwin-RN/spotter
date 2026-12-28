"""What 0021, 0022 and 0023 add, named once, and what each of their rules refuses.

The tests of older migrations leave these objects out by name (tests/test_hardening_schema.py, before_0021 to
before_0023). Here they are pinned the other way: at 0020 the models differ from the database by exactly these, at each
later revision by exactly the rest, and at the head by nothing.
"""

from datetime import datetime, timezone

import pytest
from alembic import command
from alembic.autogenerate import compare_metadata
from alembic.migration import MigrationContext
from sqlalchemy import inspect, text
from sqlalchemy.exc import IntegrityError

from app import db
from app.models import Base

from .conftest import alembic_config
from .test_hardening_schema import _entry, after_0028

ADDS = {
    "0021": set(), "0022": set(),  # the pilot's notes and climbs, which 0038 dropped: the models have none
    "0023": {("add_table", "fitness_writer"), ("add_table", "weight_reading"), ("add_table", "weight_revision"),
             ("add_table", "fitness_receipt"), ("add_table", "weight_proposal"), ("add_index", "ix_weight_day"),
             ("add_index", "ix_weight_import"), ("add_index", "ix_weight_key"),
             ("add_index", "ix_weight_history_expiry"), ("add_index", "ix_fitness_receipt_expires_at"),
             ("add_index", "ix_weight_proposal_expires_at")},
    "0024": {("add_table", "measurement_event"), ("add_table", "measurement_revision"),
             ("add_index", "ix_measure_day"), ("add_index", "ix_measure_import"), ("add_index", "ix_measure_key"),
             ("add_index", "ix_measure_history_expiry")},
    "0025": {("add_table", "activity_session"), ("add_table", "activity_set"), ("add_table", "activity_cardio"),
             ("add_table", "activity_climb"), ("add_table", "fitness_revision"),
             ("add_index", "ix_activity_session_created"), ("add_index", "ix_activity_session_day"),
             ("add_index", "ix_activity_session_key"), ("add_index", "ix_activity_set_exercise"),
             ("add_index", "ix_activity_set_session"), ("add_index", "ix_activity_cardio_created"),
             ("add_index", "ix_activity_cardio_day"), ("add_index", "ix_activity_cardio_exercise"),
             ("add_index", "ix_activity_climb_created"), ("add_index", "ix_activity_climb_day"),
             ("add_index", "ix_fitness_revision_entry"), ("add_index", "ix_fitness_revision_expiry")},
    "0026": {("add_table", "food_saved"), ("add_table", "food_log"), ("add_index", "ix_food_log_created"),
             ("add_index", "ix_food_log_day"), ("add_index", "ix_food_log_saved")},
    "0027": {("add_table", "plan_goal"), ("add_table", "plan_routine"), ("add_table", "plan_program"),
             ("add_table", "plan_change"), ("add_index", "ix_plan_goal_status"), ("add_index", "ix_plan_change_entry")},
    "0028": {("add_table", "memory_note"), ("add_table", "memory_revision"), ("add_table", "memory_choice"),
             ("add_index", "ix_memory_revision_note"), ("add_index", "ix_memory_revision_at")},
}
# 0028's other three indexes, on the columns a note's about took the place of: 0040 dropped them with the columns, so the models
# have none and no difference shows them (notebook.md, C). They are looked for by name.
GONE_SINCE = {"ix_memory_note_subject", "ix_memory_note_exercise", "ix_memory_note_family"}
RULES = {"fitness_writer": {"ck_fitness_writer_id_range"},
         "weight_reading": {"ck_weight_reading_identity", "ck_weight_reading_weight", "ck_weight_reading_source"}}
NOW = datetime(2026, 12, 17, 12, tzinfo=timezone.utc).isoformat()


def _differences(address: str) -> set:
    engine = db.make_engine(address)
    try:
        with engine.connect() as c:
            found = [d for d in compare_metadata(MigrationContext.configure(c), Base.metadata)
                     if _entry(d) not in after_0028()]  # what 0029 on adds: not these migrations'
    finally:
        engine.dispose()
    assert not any(isinstance(d, list) for d in found), found  # no column of an older table changed
    return {(d[0], d[1].name) for d in found}


def _indexes_of_notes(address: str) -> set:
    engine = db.make_engine(address)
    try:
        with engine.connect() as c:
            found = inspect(c)
            return {i["name"] for i in found.get_indexes("memory_note")} if found.has_table("memory_note") else set()
    finally:
        engine.dispose()


def test_each_of_the_six_migrations_adds_exactly_its_own_tables_and_indexes(tmp_path):
    address = "sqlite:///" + (tmp_path / "steps.db").as_posix()
    cfg = alembic_config(address)
    command.upgrade(cfg, "0020")
    left = set().union(*ADDS.values())
    assert len(left) == 50 and _differences(address) == left
    for revision in ("0021", "0022", "0023", "0024", "0025", "0026", "0027", "0028"):
        command.upgrade(cfg, revision)
        left -= ADDS[revision]
        assert _differences(address) == left, revision
        assert _indexes_of_notes(address) == (GONE_SINCE if revision == "0028" else set()), revision
    assert left == set()
    for revision, back in (("0028", "0027"), ("0027", "0026"), ("0026", "0025"), ("0025", "0024"), ("0024", "0023"), ("0023", "0022"),
                           ("0022", "0021"), ("0021", "0020")):  # and each comes down alone
        command.downgrade(cfg, back)
        left |= ADDS[revision]
        assert _differences(address) == left, back
        assert _indexes_of_notes(address) == set(), back


def test_the_rules_of_the_new_tables_are_these_four_and_no_other():
    # The tables of 0021 to 0023. The 41 rules of 0024 to 0026 are named in tests/test_hardening_schema.py
    # (CHECKS_IN_0024 to CHECKS_IN_0026), which checks each is in the built database.
    new = {name for revision in ("0021", "0022", "0023") for _, name in ADDS[revision]}
    with db.get_engine().connect() as c:
        found = inspect(c)
        rules = {t: {k["name"] for k in found.get_check_constraints(t)} for t in found.get_table_names() if t in new}
    assert {t: names for t, names in rules.items() if names} == RULES


def _person(c) -> int:
    c.execute(text('INSERT INTO "user" (provider, subject, claude_can, add_back_exercise_kcal, delete_in_chat, status, '
                   "created_at, updated_at, last_seen_at) VALUES ('workos', 'rules', 'log', 0, 0, 'active', :t, :t, :t)"),
              {"t": NOW})
    return c.execute(text('SELECT id FROM "user" WHERE subject = \'rules\'')).scalar()


READING = dict(id=501, date="2026-12-17", zone="UTC", kg=80.0, original_value="80", original_unit="kg",
               logged_by="claude", dedupe_key="k", revision=1)
WAIST = dict(id=503, date="2026-12-17", kind="waist", mode="total", value=80.0, unit="cm", original_value="80",
             original_unit="cm", zone="UTC", logged_by="claude", dedupe_key="k", revision=1)
CLIMB = dict(id=502, date="2026-12-17", scale="V", grade="4", attempts=2, completed=1, logged_by="web",
             dedupe_key="k", revision=1)


def _insert(c, table: str, values: dict) -> None:
    names = ", ".join(values)
    c.execute(text(f"INSERT INTO {table} ({names}) VALUES ({', '.join(':' + n for n in values)})"), values)


@pytest.mark.parametrize("table, change", [
    ("weight_reading", {"id": 0}), ("weight_reading", {"revision": 0}),  # identity
    ("weight_reading", {"kg": 19.99}), ("weight_reading", {"kg": 400.01}), ("weight_reading", {"original_unit": "st"}),
    ("weight_reading", {"logged_by": "robot"}),  # source
    ("activity_climb", {"attempts": 0}), ("activity_climb", {"attempts": 1001}),  # the climbs in use, of 0025
    ("measurement_event", {"value": 29.99}), ("measurement_event", {"value": 300.01}),  # a waist, in cm
    ("measurement_event", {"unit": "kg"}), ("measurement_event", {"mode": "increment"}),
    ("measurement_event", {"logged_by": "robot"}),
    ("fitness_writer", {"last_id": -1}), ("fitness_writer", {"last_id": 2_147_483_648}),
], ids=lambda v: v if isinstance(v, str) else "-".join(f"{k}={x}" for k, x in v.items()))
def test_each_rule_refuses_what_it_names_and_takes_the_row_without_it(table, change):
    with db.get_engine().connect() as c:
        columns = {col["name"] for col in inspect(c).get_columns(table)}
        uid = _person(c)
        base = {"weight_reading": {**READING, "user_id": uid, "created_at": NOW, "updated_at": NOW},
                "measurement_event": {**WAIST, "user_id": uid, "created_at": NOW, "updated_at": NOW},
                "activity_climb": {**CLIMB, "user_id": uid, "created_at": NOW, "updated_at": NOW},
                "fitness_writer": dict(kind="rules-test", generation=1, writer="w", last_id=0)}[table]
        base = {k: v for k, v in base.items() if k in columns} | {
            k: NOW for k in ("created_at",) if k in columns and k not in base}
        with pytest.raises(IntegrityError):
            with c.begin_nested():
                _insert(c, table, {**base, **change})
        with c.begin_nested():
            _insert(c, table, base)  # the same row without the change goes in: the rule alone refused it
        c.rollback()
