"""Body weight: the weigh-ins as every reader takes them, the checks of one, and log_bodyweight.

log_bodyweight(user_id, data, by)
    data: kg (20 to 400) or lb (44.1 to 881.84), never both, kept as it was said; date (YYYY-MM-DD; blank = the person's
    today; never after today; at most two years back), mode, occurred_at, notes and allow_repeat (each optional); or
    action and proposal alone, the answer to a weigh-in that waits: an action by itself is refused before anything else is read.
    weight.record writes it and weight.resolve answers.
    The summary says the weigh-in in the person's units (contract units.md R14); a weight sent in lb while the
    person has not chosen carries units_note.

    - The same weight on the same date as a live weigh-in logged in the last 10 minutes is a duplicate: that weigh-in
      comes back with duplicate true, and nothing is written.
    - mode reading stands beside the day's others. With no mode it takes the place of the day's one: that one is
      soft-deleted, so it can be brought back, and the result names it under "replaced".
    - One more than 3% off the average of its 7 days waits for the person's yes (weight.hold).

weigh_ins(s, user_id, today)
    Every live weigh-in, whatever its date, in the one order (effective date, the known time, then id; see
    metrics.on_or_before). today orders; it never drops a row.

What a person's weight is, for every page, card and answer: what the scale said (the owner's word, 28 December 2026).
    latest   the latest weigh-in, as it was logged
    line     the weigh-ins of a period, a point a day, or a point a week over a period longer than LINE_DAYS
    pace     how fast it moves, in kg a week, from the weigh-ins
    near     the weigh-in nearest a day gone by, to set beside the latest
None of them is rounded: whoever shows one does that. current, a 7-day average, is only for a sum such as the calories of a run,
and is never shown as their weight.

The trend's now_avg and then_avg come back at 1 dp (D4), on a copy; change_kg and every weigh-in's own kg as they are.

Every write here locks the user row first (common.lock_user), then checks the write limit
(common.check_write_limit: 120 writes in 10 minutes), before any other read or work.
"""

from collections import Counter
from collections.abc import Sequence
from datetime import date, timedelta
from typing import NamedTuple

from sqlalchemy import Row, select
from sqlalchemy.orm import Session

from app import db, finish, formatting, metrics, rules
from app.log_shape import answers_nothing
from app.services import weight
from app.services.common import check_by, check_data, check_write_limit, dedupe_key, in_range, lock_user, no_account
from app.weight_store import Weight

RECENT_WEIGH_INS = 5
LINE_DAYS = 92  # 3 months at their longest: over a longer period a line of body weight has a point a week


def weigh_ins(s: Session, user_id: int, today: date) -> list[Row]:
    """The live weigh-ins in the order they are read in: (id, date, kg, occurred_at)."""
    rows = s.execute(select(Weight.id, Weight.date, Weight.kg, Weight.occurred_at).where(
        Weight.user_id == user_id, Weight.deleted_at.is_(None)))
    return sorted(rows, key=lambda row: reading_order(row, today))


def reading_order(row, today):
    return metrics.order_key(row.date, 0, today), row.occurred_at is None, row.occurred_at, row.id


def series(points, today):
    """Weigh-ins as one point a day, the mean of the day's. today: a weigh-in dated after it is one of today's here too
    (metrics.on_or_before), as on every other count of a day. It is never left out: two callers that count a day
    differently show two averages."""
    return weight.daily([(metrics.on_or_before(d, today), kg) for d, kg in points])


def counted(points, today) -> dict:
    """{day: how many weigh-ins its point in series stands for}: more than 1 is a day whose figure is their average, so
    no reader calls it a weigh-in or counts it as one."""
    return Counter(metrics.on_or_before(d, today) for d, _ in points)


def sent_kg(kg: float | None) -> float | None:
    """A body weight as an assistant is given it, at the weigh-in's step, 0.01 kg. The store keeps a lb weigh-in's
    exact kg (150.3 lb is 68.17493321100001) and a day's mean may not end: neither is a number to quote."""
    return None if kg is None else formatting.rounded(kg, "weigh_in")


def latest(points: Sequence[tuple[date, float]], today: date) -> tuple[date, float] | None:
    """(day, kg) of the latest weigh-in, whatever its age: a person's weight now. Of two on one day, the later. points: in the one
    order, as weigh_ins gives them. None with none."""
    return (metrics.on_or_before(points[-1][0], today), points[-1][1]) if points else None


def by_day(points: Sequence[tuple[date, float]], today: date) -> list[tuple[date, float]]:
    """(day, kg) of each day with a weigh-in: of two on one day the later, as latest has it. A day's weight wherever one is shown;
    series, a day's average, is for sums alone. points: in the one order."""
    return list({metrics.on_or_before(d, today): kg for d, kg in points}.items())


NEAR_DAYS = 14


def near(points: Sequence[tuple[date, float]], today: date, on: date) -> tuple[date, float] | None:
    """(day, kg) of the day with a weigh-in nearest to a day gone by, of two as near the earlier, for a change since then. None with none
    within NEAR_DAYS of it, or where that would be the latest day itself."""
    held = [(d, kg) for d, kg in by_day(points, today)[:-1] if abs((d - on).days) <= NEAR_DAYS]
    return min(held, key=lambda point: (abs((point[0] - on).days), point[0]), default=None)


class Point(NamedTuple):
    """A point of a line of body weight: the plain average of so many weigh-ins from first to last, 1 for a day's own (by_day)."""
    first: date
    last: date
    kg: float
    weigh_ins: int


class Line(NamedTuple):
    by: str  # "day" or "week", which each point is of
    points: list[Point]


def line(points: Sequence[tuple[date, float]], today: date, first: date | None, last: date) -> Line:
    """The line of body weight from first to last, both in it; first None: from the first weigh-in. A period of up to LINE_DAYS
    days has a point for each day with a weigh-in, the day's own (by_day), and a longer one a point for each week, the average of all
    its weigh-ins, Monday to Sunday, cut at the period's ends. A day or a week with none has no point. It is only drawn: no figure of now, no start of a goal and no pace is of it."""
    aged = [(on, kg) for d, kg in points if (on := metrics.on_or_before(d, today)) <= last and (first is None or on >= first)]
    if not aged:
        return Line("day", [])
    first = first or min(on for on, _ in aged)
    weekly = (last - first).days + 1 > LINE_DAYS
    held: dict[date, list[float]] = {}
    for on, kg in aged if weekly else by_day(aged, today):
        held.setdefault(metrics.week_start(on) if weekly else on, []).append(kg)
    ends = {on: min(on + timedelta(days=6 if weekly else 0), last) for on in held}
    return Line("week" if weekly else "day", [
        Point(max(on, first), ends[on], sum(some) / len(some), len(some)) for on, some in sorted(held.items())])


PACE_DAYS, PACE_WEEKS = metrics.PROJECTION_MIN_POINTS, finish.LEAST_DAYS // 7


def pace(points: Sequence[tuple[date, float]], today: date) -> dict | None:
    """How fast body weight moves, in kg a week, signed: the straight line through the days' weigh-ins of the last PACE_WEEKS weeks,
    each day's averaged, as a lift's trend and a goal's pace are worked out (finish.pace). Days before the record last broke off
    are left out. Returns {per_week, from, to, days, weighed}: the first and the last day it goes through, the days between them,
    and on how many of them there was a weigh-in. None with fewer than PACE_DAYS such days, or when the record has gone silent."""
    daily = series(points, today)
    found = finish.pace(daily, today)
    if found is None:
        return None
    held = [d for d, _ in finish.held(daily, today)]
    return {"per_week": found.per_week, "from": held[0].isoformat(), "to": held[-1].isoformat(),
            "days": (held[-1] - held[0]).days, "weighed": len(held)}


NO_PACE = f"The weekly rate needs weigh-ins on {PACE_DAYS} days of the last {PACE_WEEKS} weeks, with no long break since."


def current(points, today):
    """The 7-day average, else the latest weigh-in: the body weight a sum is worked out by, such as the calories of a run. It is
    never shown as their weight (latest)."""
    avg = metrics.bodyweight_average(series(points, today), today)
    return points[-1][1] if avg is None and points else avg


def check_kg(value) -> tuple[float | None, dict | None]:
    """A body weight in kg, BODYWEIGHT_KG, 2 dp. Logging, editing and the import use it."""
    lo, hi = rules.BODYWEIGHT_KG
    fix = f"Give the body weight in kg, {lo} to {hi}."
    if value in (None, ""):
        return None, rules.error("missing_field", "kg is missing.", fix)
    return in_range(value, "kg", lo, hi, fix)


def stored_kg(value) -> tuple[float | None, dict | None]:
    """check_kg, and the weight as it is kept: as it was said, not at 2 dp."""
    _, err = check_kg(value)
    return (None if err else rules.to_float(value)), err


def lb_range() -> tuple[str, str]:
    """BODYWEIGHT_KG in lb, each bound moved inward: 44.1 and 881.84."""
    return rules.inward(rules.BODYWEIGHT_KG, formatting.LB, "weigh_in")


def check_weight(data: dict, needed: bool = True) -> tuple[float | None, dict | None]:
    """kg or lb (decision 4), checked by stored_kg, a lb one said in lb with the range moved inward. Neither, when
    needed, is "kg or lb is missing."."""
    lo, hi = rules.BODYWEIGHT_KG
    lb_lo, lb_hi = lb_range()
    field, value, err = rules.one_of(data, "kg", "lb", needed=needed,
                                     missing_fix=f"Give the body weight in kg, {lo} to {hi}, or in lb, {lb_lo} to "
                                                 f"{lb_hi}.")
    if err or field is None:
        return None, err
    kg, err = stored_kg(value)
    if err and field == "lb":
        err = rules.in_unit(err, "lb", data["lb"], rules.BODYWEIGHT_KG, "weigh_in")
    return kg, err


def weigh_in_text(kg: float, on: date, today: date, units=None) -> str:
    """'Weigh-in 185 lb on Sun 15 Nov.': log_bodyweight's summary and delete_entry's."""
    return f"Weigh-in {formatting.show(kg, 'weigh_in', units=units)} on {formatting.day(on, today)}."


def weigh_in_key(on: date, kg: float) -> str:
    """What makes two weigh-ins the same: the date and the weight."""
    return dedupe_key(on, kg)


def _trend(points: list, today: date) -> dict | None:
    """metrics.bodyweight_trend, with its two 7-day averages at 1 dp for the result."""
    trend = metrics.bodyweight_trend(series(points, today), today)
    if trend is None:
        return None
    first, latest = (sent_kg(points[n][1]) for n in (0, -1))  # the readings as logged, and a simple change is theirs
    trend.update(weigh_ins=len(points), first={"date": points[0][0].isoformat(), "kg": first},
                 latest={"date": points[-1][0].isoformat(), "kg": latest},
                 now_avg=metrics.bodyweight_average(series(points, today), today))
    if trend["then_avg"] is None and len(points) > 1:
        trend.update(method="simple change", change_kg=round(latest - first, 2) + 0.0)
    return {**trend, **{k: None if trend[k] is None else formatting.rounded(trend[k], "bodyweight_derived")
                        for k in ("now_avg", "then_avg")}}


def _check(data: dict, today: date) -> tuple[date | None, float | None, dict | None]:
    errors = []
    on, err = rules.entry_date(data.get("date"), today, "weigh-ins")
    if err:
        errors.append(err)
    kg, err = check_weight(data)
    if err:
        errors.append(err)
    if errors:
        return None, None, rules.combine(errors)
    return on, kg, None


def log_bodyweight(user_id: int, data: dict | None, by: str) -> dict:
    """Record a weigh-in and return the trend.

    Returns {kind, id, duplicate, weigh_in, replaced, recent [{date, kg}] (newest first), trend, how,
    summary, links[, note][, units_note]} or {error, message, fix}. replaced: the weigh-in this one replaced, or
    None.
    """
    data, err = check_data(data)
    err = err or check_by(by) or answers_nothing(data)
    if err:
        return err
    if data.get("intent") == "unclear":
        return rules.error("ambiguous_log_intent", "This could be a lift or a weigh-in.",
                           "Ask whether the person meant a lift or their body weight before logging.")
    if data.get("action") or data.get("proposal"):
        if any(v is not None and k not in ("action", "proposal", "key") for k, v in data.items()):
            return rules.error("invalid_confirmation", "Confirmation cannot change the proposal.",
                               "Send only its action and proposal.")
        return weight.resolve(user_id, data.get("proposal"), data.get("action"), by)
    with db.session_scope() as s:
        user = lock_user(s, user_id)
        if user is None:
            return no_account()
        return check_write_limit(s, user.id) or weight.record(s, user, data, by)


def _summary(row: Weight, duplicate: bool, today: date, units) -> str:
    """The weigh-in in one line (R14), in the person's units."""
    if duplicate:
        return (f"Already logged: {formatting.show(row.kg, 'weigh_in', units=units)} on "
                f"{formatting.day(row.date, today)}. Nothing new was written.")
    return weigh_in_text(row.kg, row.date, today, units)
