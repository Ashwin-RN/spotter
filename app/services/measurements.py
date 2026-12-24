"""Measurements: waist, hips, chest, arm, thigh, steps, sleep, resting heart rate, water.

log_measurement(user_id, data, by)
    data: kind (one of rules.MEASUREMENTS; case, spaces and underscores forgiven), value (in the
    kind's unit and range; whole numbers for steps, resting_hr and water_ml; 2 dp otherwise), date
    (YYYY-MM-DD; blank = the person's today; never after today; at most two years back),
    allow_repeat (optional).

    The weigh-in rules, per kind:
    - The same kind, date and value as a live entry logged in the last 10 minutes is a duplicate:
      that entry comes back with duplicate true, and nothing is written.
    - Any other value of that kind on a date that already has a live one replaces it. The old row is
      soft-deleted (restore_entry swaps it back) and named under "replaced".
    One live row per person, kind and date is a partial unique index (migration 0002). The old row
    is soft-deleted and flushed on its own before the new one is added.

    A write: lock_user first, then common.check_write_limit, then everything else.

measurements_for(s, user_id, today, kind=None)
    Live measurements, of one kind or all, in the one order (metrics.order_key).

KIND_WORDS, kind_word(kind)
    The words a person reads for each kind: "Water", "Resting heart rate". The table is
    rules.KIND_WORDS, defined once beside the units; these are its public names here. A kind's word
    never repeats its unit, which stands beside the figure: "Water 2,501 ml", not "Water ml 2,501 ml".
    Every summary and note here, goals.measurement_name and rules.measurement_value's fix read it. The
    web's pages read it too: the day page and its fold-out, the edit page and the Goals form.
"""

from datetime import date

from sqlalchemy import select
from sqlalchemy.orm import Session

from app import db, formatting, import_store, links, measure_store, metrics, rules, users
from app.models import Measurement
from app.services.common import (
    check_by, check_data, check_write_limit, dedupe_key, duplicate_note, find_duplicate, lock_user, no_account,
    pair, row_dict, truthy,
)

KIND = "measurement"
RECENT = 10
KIND_WORDS = rules.KIND_WORDS  # the word for each kind, defined once in app.rules


def kind_word(kind: str) -> str:
    """'Water', 'Resting heart rate': the kind's word from KIND_WORDS, capitalised. In a sentence after
    other words, lower it: 'the waist', 'a resting heart rate measurement'."""
    return KIND_WORDS.get(kind) or kind.replace("_", " ").capitalize()


def measurement_key(on: date, kind: str, value: float) -> str:
    """What makes two measurements the same: the date, the kind and the value."""
    return dedupe_key(on, kind, float(value))


def measurements_for(s: Session, user_id: int, today: date, kind: str | None = None) -> list[Measurement]:
    if measure_store.active():  # one value a kind a day, from the one fold
        found = measure_store.days(s, user_id, kinds=None if kind is None else (kind,),
                                   today=today if import_store.folded() else None)
        return sorted(found, key=lambda m: metrics.order_key(m.date, m.id, today))
    query = select(Measurement).where(Measurement.user_id == user_id, Measurement.deleted_at.is_(None))
    if kind is not None:
        query = query.where(Measurement.kind == kind)
    return sorted(s.scalars(query), key=lambda m: metrics.order_key(m.date, m.id, today))


def shown(kind: str, value: float) -> str:
    """A measurement's value through the formatter: '84 cm', '7.5 h', '12,345' for steps (the kind says
    the unit)."""
    unit = rules.MEASUREMENTS[kind][0]
    return formatting.show(value, rules.UNIT_QUANTITIES[unit], unit=unit != kind)


def shown_pair(kind: str, old: float, new: float) -> tuple[str, str]:
    """A replaced or edited value and its successor, widened together when they print the same."""
    unit = rules.MEASUREMENTS[kind][0]
    return pair(old, new, rules.UNIT_QUANTITIES[unit], unit=unit != kind)


def describe(m: Measurement, today: date) -> str:
    """'Waist 84 cm on Tue 10 Nov', 'Water 2,500 ml on Tue 10 Nov', 'Steps 12,345 on Tue 10 Nov'."""
    return f"{kind_word(m.kind)} {shown(m.kind, m.value)} on {formatting.day(m.date, today)}"


def log_measurement(user_id: int, data: dict | None, by: str) -> dict:
    """Record one measurement.

    Returns {kind: "measurement", id, duplicate, measurement, replaced, recent [{date, value}] (this
    kind, newest first, up to 10), summary, links {day}[, note]} or {error, message, fix}.
    """
    data, err = check_data(data)
    err = err or check_by(by)
    if err:
        return err
    with db.session_scope() as s:
        user = lock_user(s, user_id)
        if user is None:
            return no_account()
        limited = check_write_limit(s, user.id)
        if limited:
            return limited
        if measure_store.active():
            from app.services import measure
            return measure.record(s, user, data, by)
        today = users.today_for(user)
        errors = []
        kind, err = rules.match_kind(data.get("kind"))
        if err:
            errors.append(err)
        value = None
        if kind is not None:
            value, err = rules.measurement_value(kind, data.get("value"))
            if err:
                errors.append(err)
        on, err = rules.entry_date(data.get("date"), today, "measurements")
        if err:
            errors.append(err)
        if errors:
            return rules.combine(errors)
        unit = rules.MEASUREMENTS[kind][0]
        key = measurement_key(on, kind, value)

        first = None if truthy(data.get("allow_repeat")) else find_duplicate(s, Measurement, user.id, on, key)
        replaced = note = None
        if first is not None:
            row, note = first, duplicate_note("measurement")
        else:
            live = s.scalar(select(Measurement).where(
                Measurement.user_id == user.id, Measurement.kind == kind, Measurement.date == on,
                Measurement.deleted_at.is_(None)))
            if live is not None:
                live.deleted_at = db.utcnow()
                s.flush()  # out of the one-live-per-day index before the new row exists
                replaced = row_dict(live)
                note = (f"Replaced the {formatting.day(on, today)} {kind_word(kind).lower()} of "
                        f"{shown_pair(kind, live.value, value)[0]}: one a day. restore_entry with the id under replaced swaps them "
                        "back.")
            row = Measurement(user_id=user.id, date=on, kind=kind, value=value, unit=unit, logged_by=by,
                              dedupe_key=key)
            s.add(row)
            s.flush()

        recent = [{"date": m.date.isoformat(), "value": m.value}
                  for m in reversed(measurements_for(s, user.id, today, kind)[-RECENT:])]
        if first is not None:
            summary = f"Already logged: {describe(row, today)}."
        elif replaced:
            was, now = shown_pair(kind, replaced["value"], row.value)
            summary = f"{kind_word(kind)} {now} on {formatting.day(row.date, today)}. Replaced {was}."
        else:
            summary = f"{describe(row, today)}."
        out = {"kind": KIND, "id": row.id, "duplicate": first is not None, "measurement": row_dict(row),
               "replaced": replaced, "recent": recent, "summary": summary,
               "links": {"day": links.page("day", date=row.date)}}
        if note:
            out["note"] = note
        return out
