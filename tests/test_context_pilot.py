from datetime import date, datetime, timedelta, timezone

import pytest
from sqlalchemy import func, select

from app import db, services
from app.context_pilot import ContextRecord, PlanCoverage, plateau
from tests.live import LiftSet
from app.services import consent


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


def seed(athlete):
    for days in (28, 14, 0):
        assert "error" not in log(athlete, 5, day=TODAY - timedelta(days=days))


def test_plateau_composes_official_progress_and_only_relevant_context(athlete, make_user):
    seed(athlete)
    other = make_user()
    official = services.get_progress(athlete.id, LIFT)["lift"]
    since = TODAY - timedelta(days=28)
    records = (
        ContextRecord(athlete.id, "constraint", LIFT, "Shoulder concern", TODAY),
        ContextRecord(athlete.id, "schedule", "all", "Started evening shifts", TODAY),
        ContextRecord(athlete.id, "constraint", "Deadlift", "Other lift only", TODAY),
        ContextRecord(athlete.id, "intention", LIFT, "Expired video cue", since, since),
        ContextRecord(athlete.id, "constraint", LIFT, "No approval", None),
        ContextRecord(other.id, "schedule", "all", "Another account", TODAY),
    )
    review = plateau(athlete.id, LIFT, records=records, plan=PlanCoverage(athlete.id, LIFT, since, TODAY, 5, 3))
    assert review["evidence"]["estimated_max_kg"] == official["current_estimated_max_kg"]
    assert review["evidence"]["trend"] == official["trend"]
    assert review["evidence"]["plan"] == {"start": since.isoformat(), "end": TODAY.isoformat(), "planned": 5, "done": 3}
    assert {row["text"] for row in review["context"]} == {"Shoulder concern", "Started evening shifts"}
    assert review["follow_up"] is None
    with db.new_session() as s:
        assert s.scalar(select(func.count()).select_from(LiftSet)) == 3


def test_only_names_known_device_when_sleep_is_a_material_gap(athlete):
    seed(athlete)
    watch = ContextRecord(athlete.id, "source", "all", "Oura", TODAY, source_domain="sleep")
    assert "Oura" not in plateau(athlete.id, LIFT, gap="sleep")["follow_up"]
    assert "Oura" in plateau(athlete.id, LIFT, records=(watch,), gap="sleep")["follow_up"]
    assert plateau(athlete.id, LIFT, records=(watch,), gap="sleep", has_sleep_data=True)["follow_up"] is None
    assert plateau(athlete.id, LIFT, records=(watch,))["follow_up"] is None


def test_refuses_stale_playbook_and_revoked_sharing(athlete):
    version = plateau(athlete.id, LIFT)["playbook_version"]
    assert plateau(athlete.id, LIFT, expected_version=version)["playbook_version"] == version
    assert plateau(athlete.id, LIFT, expected_version="old") == {"error": "playbook_changed"}
    consent.take_back(athlete.id, "assistant")
    assert plateau(athlete.id, LIFT) == {"error": "sharing_not_allowed"}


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
