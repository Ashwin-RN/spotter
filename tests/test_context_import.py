from datetime import datetime, timezone

import pytest
from sqlalchemy import func, select

from app import db
from tests.live import Bodyweight, CardioEntry, FoodEntry, LiftSession
from app.services import consent, context_import as upload


NOW = datetime(2026, 12, 17, 12, tzinfo=timezone.utc)
WEIGHT = b"Day,Type,Scale\n2026-12-16,bodyweight,80\n"
COLS = {"date": "Day", "kind": "Type", "weight": "Scale"}


@pytest.fixture(autouse=True)
def isolated_drafts(monkeypatch):
    monkeypatch.setattr(db, "utcnow", lambda: NOW)
    with upload._CACHE_LOCK:
        upload._DRAFTS.clear()
    yield
    with upload._CACHE_LOCK:
        upload._DRAFTS.clear()


def count(model, user_id):
    with db.new_session() as s:
        return s.scalar(select(func.count()).select_from(model).where(model.user_id == user_id))


def test_preview_then_confirm_is_owned_and_idempotent(make_user):
    person = make_user(time_zone="UTC")
    other = make_user(time_zone="UTC")
    draft = upload.preview(person.id, WEIGHT, columns=COLS, weight_unit="kg")
    assert draft["report"]["dry_run"] is True
    assert count(Bodyweight, person.id) == 0
    assert upload.confirm(other.id, draft["token"])["error"] == "invalid_preview"
    assert upload.confirm(person.id, "é")["error"] == "invalid_preview"
    result = upload.confirm(person.id, draft["token"])
    assert result["dry_run"] is False and count(Bodyweight, person.id) == 1
    assert upload.confirm(person.id, draft["token"]) == result
    assert count(Bodyweight, other.id) == 0
    next_draft = upload.preview(person.id, WEIGHT, columns=COLS, weight_unit="kg")
    upload.confirm(person.id, next_draft["token"])
    assert count(Bodyweight, person.id) == 1


def test_cancel_expiry_and_revoked_consent(make_user, monkeypatch):
    person = make_user(time_zone="UTC")
    clock = 100
    monkeypatch.setattr(upload, "monotonic", lambda: clock)
    draft = upload.preview(person.id, WEIGHT, columns=COLS, weight_unit="kg")
    assert upload.cancel(person.id, draft["token"])
    assert upload.confirm(person.id, draft["token"])["error"] == "invalid_preview"
    draft = upload.preview(person.id, WEIGHT, columns=COLS, weight_unit="kg")
    clock += upload.TTL_SECONDS
    assert upload.confirm(person.id, draft["token"])["error"] == "invalid_preview"
    draft = upload.preview(person.id, WEIGHT, columns=COLS, weight_unit="kg")
    consent.take_back(person.id, "health")
    assert upload.confirm(person.id, draft["token"])["error"] == "consent_required"
    assert count(Bodyweight, person.id) == 0


def test_hevy_keeps_set_order_and_never_guesses_makeup_values(make_user):
    payload = (b"title,start_time,exercise_title,weight_kg,reps,set_type\n"
               b"Press,2026-12-16 07:00,Bench Press,60,8,normal\n"
               b"Press,2026-12-16 07:00,Bench Press,65,6,normal\n"
               b"Press,2026-12-16 07:00,Bench Press,20,8,warmup\n"
               b"Another,2026-12-16 08:00,Bench Press,50,7,normal\n"
               b"Another,2026-12-16 08:00,Bench Press,,7,normal\n")
    person = make_user(time_zone="UTC")
    draft = upload.preview(person.id, payload, source="hevy")
    assert len(draft["issues"]) == 2
    assert any("skipped in full" in warning for warning in draft["warnings"])
    assert count(LiftSession, person.id) == 0
    upload.confirm(person.id, draft["token"])
    with db.new_session() as s:
        session = s.scalar(select(LiftSession).where(LiftSession.user_id == person.id))
        assert [(round(item.weight_kg), item.reps) for item in session.sets] == [(60, 8), (65, 6)]


def test_strava_requires_units_and_refuses_ambiguous_columns(make_user):
    person = make_user(time_zone="UTC")
    raw = b"Activity Date,Activity Type,Elapsed Time,Distance\n2026-12-16,Run,1200,4500\n"
    assert upload.preview(person.id, raw, source="strava")["error"] == "invalid_csv"
    draft = upload.preview(person.id, raw, source="strava", distance_unit="m")
    upload.confirm(person.id, draft["token"])
    with db.new_session() as s:
        result = s.scalar(select(CardioEntry).where(CardioEntry.user_id == person.id))
        assert result.distance_km == 4.5 and result.minutes == 20
    ambiguous = raw.replace(b"Distance\n", b"Distance,Distance\n").replace(b",4500\n", b",4500,4.5\n")
    assert upload.preview(person.id, ambiguous, source="strava", distance_unit="m")["error"] == "invalid_csv"


@pytest.mark.parametrize(("source", "raw", "description"), [
    ("myfitnesspal", b"Date,Meal,Calories,Protein (g)\n2026-12-16,Lunch,400,12\n", "MyFitnessPal meal total"),
    ("cronometer", b"Day,Group,Food Name,Energy (kcal)\n2026-12-16,Snacks,A fruit,60\n", "A fruit"),
])
def test_food_formats_import_supported_fields(make_user, source, raw, description):
    person = make_user(time_zone="UTC")
    draft = upload.preview(person.id, raw, source=source)
    assert "Macros" in draft["warnings"][0]
    assert upload.confirm(person.id, draft["token"])["dry_run"] is False
    with db.new_session() as s:
        food = s.scalar(select(FoodEntry).where(FoodEntry.user_id == person.id))
        assert food.description == description


@pytest.mark.parametrize("raw", [
    b"PK\x03\x04archive",
    b"Kind,Date\nabc,123,456\n",
    b"Kind,Date\nabc,\x00\n",
    b"Kind,Date\nabc,\xff\n",
])
def test_rejects_non_csv_or_ambiguous_file(raw):
    with pytest.raises(upload.UploadError):
        upload.parse_csv(raw)


def test_large_payload_is_rejected_before_parse():
    with pytest.raises(upload.UploadError, match="1 MiB"):
        upload.parse_csv(b"x" * (upload.MAX_UPLOAD_BYTES + 1))

