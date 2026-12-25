"""Measurements: waist, hips, chest, arm, thigh, steps, sleep, resting heart rate, water.

log_measurement(user_id, data, by)
    data: kind (one of rules.MEASUREMENTS; case, spaces and underscores forgiven), value (in the
    kind's unit and range; whole numbers for steps, resting_hr and water_ml; 2 dp otherwise), date
    (YYYY-MM-DD; blank = the person's today; never after today; at most two years back),
    allow_repeat (optional).

    A write: lock_user first, then common.check_write_limit, then measure.record, which has the rules: what is a
    repeat, a kind with one value a day, and water and steps, which add up.

measurements_for(s, user_id, today, kind=None)
    The live values, one a kind a day (measure_store.days), of one kind or all, in the one order (metrics.order_key).

KIND_WORDS, kind_word(kind)
    The words a person reads for each kind: "Water", "Resting heart rate". The table is
    rules.KIND_WORDS, defined once beside the units; these are its public names here. A kind's word
    never repeats its unit, which stands beside the figure: "Water 2,501 ml", not "Water ml 2,501 ml".
    Every summary and note here, goals.measurement_name and rules.measurement_value's fix read it. The
    web's pages read it too: the day page and its fold-out, the edit page and the Goals form.
"""

from datetime import date

from sqlalchemy.orm import Session

from app import db, formatting, measure_store, metrics, rules
from app.services.common import (
    check_by, check_data, check_write_limit, dedupe_key, lock_user, no_account, pair,
)

RECENT = 10
KIND_WORDS = rules.KIND_WORDS  # the word for each kind, defined once in app.rules


def kind_word(kind: str) -> str:
    """'Water', 'Resting heart rate': the kind's word from KIND_WORDS, capitalised. In a sentence after
    other words, lower it: 'the waist', 'a resting heart rate measurement'."""
    return KIND_WORDS.get(kind) or kind.replace("_", " ").capitalize()


def measurement_key(on: date, kind: str, value: float) -> str:
    """What makes two measurements the same: the date, the kind and the value."""
    return dedupe_key(on, kind, float(value))


def measurements_for(s: Session, user_id: int, today: date, kind: str | None = None) -> list[measure_store.Day]:
    found = measure_store.days(s, user_id, kinds=None if kind is None else (kind,), today=today)
    return sorted(found, key=lambda m: metrics.order_key(m.date, m.id, today))


def shown(kind: str, value: float) -> str:
    """A measurement's value through the formatter: '84 cm', '7.5 h', '12,345' for steps (the kind says
    the unit)."""
    unit = rules.MEASUREMENTS[kind][0]
    return formatting.show(value, rules.UNIT_QUANTITIES[unit], unit=unit != kind)


def shown_pair(kind: str, old: float, new: float) -> tuple[str, str]:
    """A replaced or edited value and its successor, widened together when they print the same."""
    unit = rules.MEASUREMENTS[kind][0]
    return pair(old, new, rules.UNIT_QUANTITIES[unit], unit=unit != kind)


def log_measurement(user_id: int, data: dict | None, by: str) -> dict:
    """Record one measurement.

    Returns {kind: "measurement", id, duplicate, measurement, replaced, recent [{date, value}] (this
    kind, newest first, up to 10), day, summary, links {day}[, note]} or {error, message, fix}.
    """
    from app.services import measure  # here: it reads this module
    data, err = check_data(data)
    err = err or check_by(by)
    if err:
        return err
    with db.session_scope() as s:
        user = lock_user(s, user_id)
        if user is None:
            return no_account()
        return check_write_limit(s, user.id) or measure.record(s, user, data, by)
