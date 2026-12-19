"""A reversible typed read across the existing Spotter entry tables."""

from datetime import date, datetime
import json

from sqlalchemy import and_, literal, or_, select, union_all

from app import fitness_store, measure_store
from app import weight_store as store
from app import db
from app.models import Bodyweight, CardioEntry, Exercise, FoodEntry, LiftSession, LiftSet, Measurement, User
from app.services import consent

_TABLES = {"lift": LiftSession, "bodyweight": Bodyweight, "measurement": Measurement,
           "food": FoodEntry, "cardio": CardioEntry}
_MAX_DAYS = 366
_MAX_ROWS = 100
_MAX_BYTES = 30_000
_CANONICAL = "canonical"


def _error(code, message, fix):
    return {"error": code, "message": message, "fix": fix}


def _read_allowed(session, user_id, for_assistant):
    user = session.get(User, user_id)
    return (user is not None and user.status == "active" and user.delete_started_at is None
            and (consent.can_share if for_assistant else consent.can_log)(user, session))


def _parse_cursor(cursor, start, end, kinds):
    if cursor is None:
        return None
    if not isinstance(cursor, str) or len(cursor) > 80:
        raise ValueError
    identity_key, separator, time = cursor.partition("@")
    day, kind, value = identity_key.split(":")
    occurred = None
    if separator:
        occurred = datetime.fromisoformat(time)
        if kind != "bodyweight" or not store.active() or occurred.utcoffset() is None:
            raise ValueError
    on, identity = date.fromisoformat(day), int(value)
    if not start <= on <= end or kind not in kinds or not 0 < identity < 2**63:
        raise ValueError
    return on, kind, identity, occurred


def _cursor(entry):
    stamp = entry["data"].get("occurred_at")
    return f"{entry['date']}:{entry['kind']}:{entry['id']}" + ("@" + stamp if stamp else "")


def _statement(user_id, start, end, kinds, limit, cursor, days=None):
    """days: with the new measurement store, {id: Day} of the range. A measurement is then one entry a kind and day,
    under the id of the event that decided it. Sessions, food and cardio are read from the new stores once they are
    active (fitness_store), never from the old tables."""
    LiftSession, LiftSet = fitness_store.lifts()
    CardioEntry = fitness_store.cardio_model()
    _, FoodEntry = fitness_store.foods()
    weight = store.model()
    measure = measure_store.Event if days is not None else Measurement
    arms = [
        select(literal(kind).label("entry_kind"), model.id.label("entry_id"), model.date.label("on_date"),
               (model.occurred_at if model is store.Weight else literal(None, type_=store.Weight.occurred_at.type))
               .label("occurred_at"))
        .where(model.user_id == user_id, model.date.between(start, end), model.deleted_at.is_(None),
               *((model.id.in_(tuple(days)),) if model is measure_store.Event else ()))
        for kind, model in {**_TABLES, "lift": LiftSession, "food": FoodEntry, "cardio": CardioEntry,
                            "bodyweight": weight, "measurement": measure}.items() if kind in kinds
    ]
    available = (arms[0] if len(arms) == 1 else union_all(*arms)).subquery()
    a = available.c
    page = select(a.entry_kind, a.entry_id, a.on_date, a.occurred_at)
    if cursor is not None:
        on, kind, entry_id, instant = cursor
        if instant is None:
            earlier = or_(a.occurred_at.is_not(None), a.entry_id < entry_id)
        else:
            earlier = or_(a.occurred_at < instant, and_(a.occurred_at == instant, a.entry_id < entry_id))
        page = page.where(or_(a.on_date < on, and_(a.on_date == on, a.entry_kind > kind),
                              and_(a.on_date == on, a.entry_kind == kind, earlier)))
    page = page.order_by(a.on_date.desc(), a.entry_kind, a.occurred_at.desc().nulls_first(),
                         a.entry_id.desc()).limit(limit + 1).cte("entry_page")
    p = page.c
    lift_exercise = Exercise.__table__.alias("lift_exercise")
    cardio_exercise = Exercise.__table__.alias("cardio_exercise")

    def owned(kind, model):
        return and_(p.entry_kind == kind, p.entry_id == model.id, model.user_id == user_id)

    return (
        select(p.entry_kind, p.entry_id, p.on_date,
               p.occurred_at, weight.kg, measure.kind.label("measure"), measure.value, measure.unit,
               FoodEntry.description, FoodEntry.meal, FoodEntry.kcal.label("food_kcal"), FoodEntry.estimated,
               FoodEntry.source, FoodEntry.saved_food_id, FoodEntry.servings, FoodEntry.protein_g,
               FoodEntry.carbs_g, FoodEntry.fat_g, FoodEntry.macros_estimated,
               cardio_exercise.c.name.label("cardio_exercise"), CardioEntry.minutes, CardioEntry.distance_km,
               CardioEntry.avg_hr, CardioEntry.machine_kcal, CardioEntry.estimated_kcal,
               LiftSet.id.label("set_id"), LiftSet.set_number, LiftSet.weight_kg, LiftSet.reps, LiftSet.time_s,
               LiftSet.distance_m, lift_exercise.c.name.label("lift_exercise"))
        .select_from(page)
        .outerjoin(weight, owned("bodyweight", weight))
        .outerjoin(measure, owned("measurement", measure))
        .outerjoin(FoodEntry, owned("food", FoodEntry))
        .outerjoin(CardioEntry, owned("cardio", CardioEntry))
        .outerjoin(cardio_exercise, cardio_exercise.c.id == CardioEntry.exercise_id)
        .outerjoin(LiftSet, and_(p.entry_kind == "lift", LiftSet.session_id == p.entry_id))
        .outerjoin(lift_exercise, lift_exercise.c.id == LiftSet.exercise_id)
        .order_by(p.on_date.desc(), p.entry_kind, p.occurred_at.desc().nulls_first(), p.entry_id.desc(),
                  LiftSet.set_number, LiftSet.id)
    )


def _payload(row):
    if row.entry_kind == "bodyweight":
        if row.occurred_at is not None:
            return {"weight_kg": row.kg, "occurred_at": row.occurred_at.isoformat()}
        return {"weight_kg": row.kg}
    if row.entry_kind == "measurement":
        return {"measure": row.measure, "value": row.value, "unit": row.unit}
    if row.entry_kind == "food":
        return {"description": row.description, "meal": row.meal, "kcal": row.food_kcal,
                "estimated": row.estimated, "source": row.source, "saved_food_id": row.saved_food_id,
                "servings": row.servings, "protein_g": row.protein_g, "carbs_g": row.carbs_g,
                "fat_g": row.fat_g, "macros_estimated": row.macros_estimated}
    if row.entry_kind == "cardio":
        return {"exercise": row.cardio_exercise, "minutes": row.minutes, "distance_km": row.distance_km,
                "average_hr_bpm": row.avg_hr, "machine_kcal": row.machine_kcal,
                "estimated_kcal": row.estimated_kcal}
    return {"sets": []}


def _entries(rows, days=None):
    chunks = {}
    for row in rows:
        key = row.entry_kind, row.entry_id
        if key not in chunks:
            chunks[key] = {"kind": row.entry_kind, "id": row.entry_id, "date": row.on_date.isoformat(),
                           "data": _payload(row)}
            if days is not None and row.entry_kind == "measurement":  # the day's value, never the one event's
                chunks[key]["data"]["value"] = days[row.entry_id].value
        if row.entry_kind == "lift" and row.set_id is not None:
            chunks[key]["data"]["sets"].append(
                {"id": row.set_id, "number": row.set_number, "exercise": row.lift_exercise,
                 "weight_kg": row.weight_kg, "reps": row.reps, "time_s": row.time_s, "distance_m": row.distance_m})
    return list(chunks.values())


def read_timeline(user_id: int, *, start: date, end: date, kinds: tuple[str, ...] = (),
                  limit: int = _MAX_ROWS, before: str | None = None, for_assistant: bool = True) -> dict:
    """Retrieve original entry IDs and numbers, with one SQL page and stable keyset ordering."""
    if type(start) is not date or type(end) is not date or not 0 <= (end - start).days < _MAX_DAYS:
        return _error("invalid_range", "The timeline covers at most 366 days.", "Choose a valid date range.")
    if not isinstance(kinds, (tuple, list)) or len(kinds) > len(_TABLES) or any(
        not isinstance(kind, str) or kind not in _TABLES for kind in kinds
    ):
        return _error("invalid_kinds", "The timeline includes only supported entry kinds.",
                      "Choose lift, cardio, food, bodyweight, or measurement.")
    if type(limit) is not int or not 1 <= limit <= _MAX_ROWS:
        return _error("invalid_limit", "A page contains 1 to 100 entries.", "Choose a limit from 1 to 100.")
    selected = tuple(dict.fromkeys(kinds)) or tuple(_TABLES)
    try:
        cursor = _parse_cursor(before, start, end, selected)
    except ValueError:
        return _error("invalid_cursor", "That cursor does not apply to the timeline.",
                      "Use the cursor from the previous page with the same range and kinds.")
    with db.new_session() as session:
        if not _read_allowed(session, user_id, for_assistant):
            return _error("not_allowed", "This timeline cannot be shared.", "Check your privacy choices.")
        days = None
        if "measurement" in selected and measure_store.active():
            days = {d.id: d for d in measure_store.days(session, user_id, start=start, end=end)}
        records = _entries(session.execute(_statement(user_id, start, end, selected, limit, cursor, days)), days)
    with db.new_session() as session:
        if not _read_allowed(session, user_id, for_assistant):
            return _error("not_allowed", "This timeline cannot be shared.", "Check your privacy choices.")
    emit = records[:limit]
    result = {"start": start.isoformat(), "end": end.isoformat(), "units": _CANONICAL,
              "entries": emit, "has_more": len(records) > len(emit), "next_before": None}
    while emit:
        result["has_more"] = len(emit) < len(records)
        result["next_before"] = _cursor(emit[-1]) if result["has_more"] else None
        if len(json.dumps(result, ensure_ascii=True, separators=(",", ":"))) <= _MAX_BYTES:
            return result
        emit.pop()
    if records:
        return _error("entry_too_large", "One complete entry exceeds the timeline response limit.",
                      "Retrieve that entry with its dedicated tool.")
    return result
