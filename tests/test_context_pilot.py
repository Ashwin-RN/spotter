from datetime import date, datetime, timezone

import pytest
from sqlalchemy import func, select

from app import db, services
from tests.live import LiftSet


TODAY = date(2026, 12, 17)
LIFT = "Bench Press"


@pytest.fixture
def athlete(make_user, monkeypatch):
    monkeypatch.setattr(db, "utcnow", lambda: datetime(2026, 12, 17, 12, tzinfo=timezone.utc))
    return make_user(time_zone="UTC")


def log(athlete, reps, *, day=TODAY):
    return services.log_lifts(athlete.id, {"date": day.isoformat(), "sets": [
        {"exercise": LIFT, "reps": reps, "weight_kg": 80},
    ]}, "web")


@pytest.mark.parametrize(("reps", "code"), [
    (-3, "reps_out_of_range"),
    (4.5, "not_a_whole_number"),
    (True, "not_a_number"),
])
def test_rejects_invalid_reps_without_partial_write(athlete, reps, code):
    result = services.log_lifts(athlete.id, {"date": TODAY.isoformat(), "sets": [
        {"exercise": LIFT, "reps": 5, "weight_kg": 80},
        {"exercise": LIFT, "reps": reps, "weight_kg": 80},
    ]}, "web")
    assert {e["error"] for e in result.get("errors", ())} == {code}
    with db.new_session() as s:
        assert s.scalar(select(func.count()).select_from(LiftSet)) == 0
    assert "error" not in log(athlete, 5)
    assert services.get_progress(athlete.id, LIFT)["lift"]["sessions"] == 1
