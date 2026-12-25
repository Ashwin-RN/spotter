from datetime import date

from app import db
from app.models import Exercise
from tests.live import Bodyweight, CardioEntry, FoodEntry, LiftSession, LiftSet, Measurement
from app.services import consent
from app.services.context_timeline import read_timeline
from sqlalchemy import select

DAY = date(2026, 3, 4)


def _entry(model, user, key, **kwargs):
    return model(user_id=user.id, date=DAY, logged_by="web", dedupe_key=key, **kwargs)


def test_timeline_preserves_five_kind_ids_values_and_same_day_order(make_user):
    user, other = make_user(), make_user()
    with db.session_scope() as s:
        lift_id = s.scalar(select(Exercise.id).where(Exercise.kind == "lift"))
        cardio_id = s.scalar(select(Exercise.id).where(Exercise.kind == "cardio"))
        session = _entry(LiftSession, user, "lift")
        s.add(session)
        s.flush()
        s.add(LiftSet(session_id=session.id, exercise_id=lift_id, set_number=1,
                     weight_kg=42.5, reps=7))
        entries = {
            "bodyweight": _entry(Bodyweight, user, "bw", kg=81.37),
            "measurement": _entry(Measurement, user, "steps", kind="steps", value=7234, unit="steps"),
            "food": _entry(FoodEntry, user, "food", description="Oats", meal="breakfast",
                           kcal=324.5, source="manual", estimated=True, protein_g=12.25),
            "cardio": _entry(CardioEntry, user, "cardio", exercise_id=cardio_id, minutes=26.5,
                             distance_km=4.3, machine_kcal=173),
            "lift": session,
        }
        s.add_all(entries.values())
        s.add(_entry(Bodyweight, other, "other", kg=100))
        s.flush()
        ids = {kind: record.id for kind, record in entries.items()}
    first = read_timeline(user.id, start=DAY, end=DAY, limit=2)
    assert [r["kind"] for r in first["entries"]] == ["bodyweight", "cardio"]
    assert first["entries"][0]["data"] == {"weight_kg": 81.37}
    assert first["entries"][1]["data"]["minutes"] == 26.5
    assert first["has_more"]
    rest = read_timeline(user.id, start=DAY, end=DAY, before=first["next_before"])
    assert not rest["has_more"]
    assert {r["kind"]: r["id"] for r in first["entries"] + rest["entries"]} == ids
    assert rest["entries"][0]["data"]["kcal"] == 324.5
    assert rest["entries"][0]["data"]["protein_g"] == 12.25
    assert rest["entries"][1]["data"]["sets"][0]["reps"] == 7
    assert rest["entries"][1]["data"]["sets"][0]["weight_kg"] == 42.5
    assert rest["entries"][2]["data"] == {"measure": "steps", "unit": "steps", "value": 7234}
    assert len(read_timeline(other.id, start=DAY, end=DAY)["entries"]) == 1


def test_timeline_respects_soft_deletes_and_sharing_revocation(make_user):
    user = make_user()
    with db.session_scope() as s:
        s.add(_entry(Bodyweight, user, "deleted", kg=80, deleted_at=db.utcnow()))
    assert read_timeline(user.id, start=DAY, end=DAY, kinds=("bodyweight",))["entries"] == []
    consent.take_back(user.id, "assistant")
    assert read_timeline(user.id, start=DAY, end=DAY)["error"] == "not_allowed"
    assert read_timeline(user.id, start=DAY, end=DAY, for_assistant=False)["entries"] == []


def test_reject_invalid_range_scope_cursor_and_limit(make_user):
    user = make_user()
    assert read_timeline(user.id, start=date(2024, 1, 1), end=DAY)["error"] == "invalid_range"
    assert read_timeline(user.id, start=DAY, end=DAY, kinds=("unknown",))["error"] == "invalid_kinds"
    assert read_timeline(user.id, start=DAY, end=DAY, limit=101)["error"] == "invalid_limit"
    assert read_timeline(user.id, start=DAY, end=DAY, before="2026-03-04:private:1")["error"] == "invalid_cursor"
