"""The weigh-ins and measurements of a seeded account (evals/four_weeks.py, evals/sixteen_weeks.py), made whole as the
functions that write them make them. The store gives every other kind of entry its number, revision and zone."""
from app import db, weight_store
from app.measure_store import Event
from app.services import body, measurements, weight


def weigh_ins(s, user, rows, by) -> list[weight_store.Weight]:
    """One weigh-in for each (day, kg), numbered in the order given."""
    ids = weight_store.allocate_many(s, "bodyweight", len(rows))
    return [weight_store.Weight(**weight.values(user, on, kg, by, body.weigh_in_key(on, kg), new_id))
            for new_id, (on, kg) in zip(ids, rows)]


def measured(s, user, rows, by) -> list[Event]:
    """One total for each (day, kind, value, unit), numbered in the order given."""
    now = db.utcnow()
    ids = weight_store.allocate_many(s, "measurement", len(rows))
    return [Event(id=new_id, user_id=user.id, date=on, kind=kind, mode="total", value=value, unit=unit,
                  original_value=str(value), original_unit=unit, zone=user.time_zone, logged_by=by,
                  dedupe_key=measurements.measurement_key(on, kind, value), notes="", revision=1, created_at=now,
                  updated_at=now)
            for new_id, (on, kind, value, unit) in zip(ids, rows)]
