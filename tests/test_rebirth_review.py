"""What the independent review of Stages 3 to 5 found (2026-12-19), each held by a test."""
import subprocess
import sys
from datetime import timedelta
from pathlib import Path

import pytest
from alembic import command
from sqlalchemy import func, select

from app import calllog, db, fitness_store, services, weight_store
from tests.conftest import alembic_config, settings
from tests.test_rebirth_activities import DAY, climb, lift
from tests.test_rebirth_food import person, switched  # noqa: F401 - fixtures
from tests.test_rebirth_measures import YESTERDAY, day_value, measure

ROOT = Path(__file__).resolve().parents[1]


@pytest.mark.parametrize("module", ["app.services", "app.measure_store", "app.fitness_store", "app.weight_store"])
def test_each_store_imports_first_in_a_new_process(module):
    done = subprocess.run([sys.executable, "-c", f"import {module}"], cwd=ROOT, capture_output=True, text=True,
                          env={"DATABASE_URL": "sqlite://", "PYTHONUTF8": "1", "SYSTEMROOT": "C:\\Windows"})
    assert done.returncode == 0, done.stderr[-400:]


def test_a_switched_process_starts_only_at_the_last_revision():
    for chosen in (dict(weight_writer="a"), dict(weight_writer="a", measure_writer="a"),
                   dict(weight_writer="a", measure_writer="a", activity_writer="a", food_writer="a")):
        assert weight_store.heads_for(settings(rebuild_enabled=True, **chosen)) == ("0037",)  # 0028: notes; 0029 to 0033, Stage 9; 0034, import parts (2026-12-21); 0035, notes (2026-12-22)


@pytest.mark.parametrize("revision, back", [("0026", "0025"), ("0025", "0024"), ("0024", "0023")])
def test_no_offline_downgrade_of_a_store_that_can_switch(revision, back):
    with pytest.raises(RuntimeError, match="never as offline SQL"):
        command.downgrade(alembic_config("sqlite://"), f"{revision}:{back}", sql=True)


def test_the_sweep_takes_activity_and_food_revisions_past_their_days(person, switched, monkeypatch):
    _, clock = switched
    made = lift(person, ("Deadlift", 100, 5))
    assert "error" not in services.edit_entry(person, "lift_session", made["id"], {"notes": "heavy"}, "web")
    kept = fitness_store.revisions

    def count():
        with db.session_scope() as s:
            return s.scalar(select(func.count()).select_from(kept).where(kept.c.user_id == person))

    assert count() == 1
    clock[0] += timedelta(days=calllog.VERSION_DAYS + 1)
    monkeypatch.setattr(calllog, "_swept_keys", None)
    monkeypatch.setattr(calllog, "_retry_keys", None)
    calllog.sweep()
    assert count() == 0 and calllog._retry_keys is None


def test_a_total_cannot_be_moved_off_a_day_it_holds_in_range(person):
    measure(person, "water_ml", 15_000)
    held = measure(person, "water_ml", 500, allow_repeat=True)["id"]
    measure(person, "water_ml", 15_000, mode="increment")
    assert day_value(person, "water_ml") == 15_500
    moved = services.edit_entry(person, "measurement", held, {"date": YESTERDAY}, "web")
    assert "error" in moved and day_value(person, "water_ml") == 15_500
    assert day_value(person, "water_ml", YESTERDAY) is None


def test_two_drinks_at_two_stated_times_are_two_drinks(person):
    first = measure(person, "water_ml", 250, mode="increment", occurred_at="2026-12-17T08:00:00+05:30")
    measure(person, "water_ml", 900, occurred_at="2026-12-17T10:00:00+05:30")
    later = measure(person, "water_ml", 250, mode="increment", occurred_at="2026-12-17T12:00:00+05:30")
    assert later.get("duplicate") is not True and later["id"] != first["id"]
    assert day_value(person, "water_ml") == 1_150
    again = measure(person, "water_ml", 250, mode="increment", occurred_at="2026-12-17T12:00:00+05:30")
    assert again["duplicate"] is True and day_value(person, "water_ml") == 1_150  # the same drink sent twice


def test_a_cardio_entry_moved_to_another_day_drops_the_old_days_time(person):
    run = services.log_cardio(person, {"exercise": "Outdoor Run", "minutes": 30, "date": DAY,
                                       "occurred_at": "2026-12-17T07:00:00+05:30"}, "claude")
    assert run["entry"]["occurred_at"]
    moved = services.edit_entry(person, "cardio_entry", run["id"], {"date": YESTERDAY}, "web")
    assert "error" not in moved, moved
    with db.session_scope() as s:
        row = s.get(fitness_store.ActivityCardio, run["id"])
        assert (row.date.isoformat(), row.occurred_at, row.original_time) == (YESTERDAY, None, None)


def test_climbs_from_the_page_stop_at_the_write_limit(person):
    from app.services import common
    for n in range(common.WRITE_LIMIT):
        assert climb(person, "V4", key=f"climb-key-{n:04d}")["status"] == "recorded"
    with pytest.raises(ValueError):
        climb(person, "V4", key="climb-key-over")
    with db.session_scope() as s:
        made = fitness_store.climbs
        assert s.scalar(select(func.count()).select_from(made).where(made.c.user_id == person)) == common.WRITE_LIMIT
