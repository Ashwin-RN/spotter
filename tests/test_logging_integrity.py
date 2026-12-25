from datetime import datetime, timedelta, timezone
from types import SimpleNamespace

from sqlalchemy import func, select

from app import db, log_shape, services, users
from tests.live import Bodyweight, LiftSet
from app.services import body


SQUAT = {"exercise": "Back Squat", "weight_kg": 80, "reps": 5}


def _append(person, session, *positions, weight=80, **options):
    return services.log_lifts(person.id, {"session_id": session, "sets": [
        {**SQUAT, "weight_kg": weight, "set_number": n} for n in positions
    ], **options}, "web")


def _count(model):
    with db.new_session() as s:
        return s.scalar(select(func.count()).select_from(model))


def test_numbered_set_retries_do_not_duplicate_and_identical_real_sets_stay_distinct(make_user):
    person = make_user(time_zone="UTC")
    first = services.log_lifts(person.id, {"sets": [SQUAT]}, "web")
    receipt = _append(person, first["id"], 2, 3)
    repeat = _append(person, first["id"], 2, 3)
    assert receipt["id"] == repeat["id"] == first["id"]
    assert not receipt["duplicate"] and repeat["duplicate"]
    assert sorted(x["set_number"] for x in repeat["session"]["sets"]) == [1, 2, 3]
    assert _count(LiftSet) == 3

    late = services.log_lifts(person.id, {"sets": [SQUAT], "new_session": True}, "web")
    assert late["id"] != first["id"]
    assert _append(person, late["id"], 2)["id"] == late["id"]
    assert _count(LiftSet) == 5


def test_numbered_write_refuses_cross_account_stale_day_conflict_and_unordered_set_atomically(make_user):
    person = make_user(time_zone="UTC")
    other = make_user(time_zone="UTC")
    former = (users.today_for(person) - timedelta(days=1)).isoformat()
    previous = services.log_lifts(person.id, {"date": former, "sets": [SQUAT]}, "web")
    today = services.log_lifts(person.id, {"sets": [SQUAT]}, "web")
    assert _append(other, today["id"], 2)["error"] == "invalid_session_reference"
    assert _append(person, previous["id"], 2)["error"] == "invalid_session_reference"
    assert _append(person, today["id"], 2, 1, weight=81)["error"] == "set_reference_conflict"
    assert _append(person, today["id"], 3)["error"] == "invalid_set_reference"
    assert _append(person, today["id"], False)["error"] == "invalid_set_reference"
    assert _count(LiftSet) == 2


def test_log_shape_carries_the_targeted_set_and_explicitly_unclear_intent():
    lift = log_shape.route({"kind": "lifts", "parts": [
        {"movement": "Back Squat", "set_number": 2, "reps": 5, "weight_kg": 80}
    ], "details": {"session_id": 12}})
    assert lift.refusal is None
    assert lift.arguments["session_id"] == 12
    assert lift.arguments["sets"][0]["set_number"] == 2
    weigh = log_shape.route({"kind": "bodyweight", "details": {"intent": "unclear", "kg": 85}})
    assert weigh.refusal is None and weigh.arguments["intent"] == "unclear"


def test_unclear_weigh_in_never_writes_even_without_a_baseline(make_user):
    person = make_user(time_zone="UTC")
    result = services.log_bodyweight(person.id, {"intent": "unclear", "kg": 85}, "claude")
    assert result["error"] == "ambiguous_log_intent"
    assert _count(Bodyweight) == 0


def test_unusual_weight_requires_first_party_payload_and_live_state_confirmation(make_user, monkeypatch):
    instant = datetime(2026, 12, 18, 12, tzinfo=timezone.utc)
    monkeypatch.setattr(db, "utcnow", lambda: instant)
    monkeypatch.setattr(body, "get_settings", lambda: SimpleNamespace(session_key="test-only-key"))
    person = make_user(time_zone="UTC")
    previous = services.log_bodyweight(person.id, {"kg": 75}, "web")
    assert previous["weigh_in"]["kg"] == 75
    proposed = {"kg": 85, "intent": "bodyweight"}
    response = services.log_bodyweight(person.id, {**proposed, "confirm": True}, "claude")
    assert response["error"] == "ask_first"
    token = response["confirmation"]
    assert services.log_bodyweight(person.id, {**proposed, "confirmation": token}, "claude")["error"] == "ask_first"
    assert body.confirm_bodyweight(person.id, {"kg": 86}, token)["error"] == "invalid_confirmation"
    other = make_user(time_zone="UTC")
    assert body.confirm_bodyweight(other.id, proposed, token)["error"] == "invalid_confirmation"
    instant += timedelta(minutes=6)
    assert body.confirm_bodyweight(person.id, proposed, token)["error"] == "invalid_confirmation"
    assert _count(Bodyweight) == 1

    token = services.log_bodyweight(person.id, proposed, "claude")["confirmation"]
    result = body.confirm_bodyweight(person.id, proposed, token)
    assert result["weigh_in"]["kg"] == 85
    assert body.confirm_bodyweight(person.id, proposed, token)["error"] == "invalid_confirmation"
    assert _count(Bodyweight) == 2
