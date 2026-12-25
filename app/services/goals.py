"""Goals: something to reach by a date. Four kinds, one shape.

set_goal(user_id, data, by)
    A new goal of one of four kinds (KINDS_NOW). Every kind needs target_value and target_date
    (after today, and at most 5 years on: rules.goal_latest, else date_too_far); text is optional, up to 2,000
    characters. Every range is checked on the value as sent, then kept at its step, halves away from zero.
      lift         exercise (a lift name, of a lift that records reps: a hold, a carry or a sled is refused,
                   contract exercise-list.md R10; a band or an assisted lift too, note (bf)). A plain word, such as
                   bench, takes the lift the person's live sets point to among its candidates that take a lift
                   goal (rules.goal_lift, note (bp)): none logged, the first, the default when it takes one; one,
                   that one; two or more, pick_lift with those, and the person is asked. A name, an alias, a
                   plural and "Name (Equipment)" are exact. target_value: an estimated max in kg, above 0 to
                   LIFT_MAX (the estimated max of the heaviest weight the rules allow at 10 reps).
      bodyweight   target_value: kg, 20 to 400.
      measurement  measurement_kind: waist, hips, chest, arm, thigh or resting_hr. target_value in that
                   kind's unit and range (rules.MEASUREMENTS; resting_hr whole). steps, sleep_hours and
                   water_ml are refused: they are a day's amount, met or missed each day, not a state to
                   reach by a date.
      cardio_best  exercise (a cardio activity) and distance_km (0.1 to 300, 2 dp). target_value: minutes
                   for that distance, 1 to 600, 1 dp, at a speed log_cardio takes (time_limits: 0.1 to
                   60 km/h), start_value too. A session counts when its distance is at or over
                   the goal's; its time for the goal distance is its pace x the goal distance.
    A weekly sessions or cardio minutes target is a setting (update_settings), not a goal, as is a daily calorie,
    protein, carbs or fat target.

    Units (contract units.md R12). weight_unit (kg or lb, case forgiven; left out, the person's own) is the unit
    of target_value and start_value for a lift or body weight goal: a lb value is kept in kg at 2 dp, and its
    refusal is said in lb with the range moved inward. distance_mi beside distance_km, one of the two, kept in km.
    goal.unit stays kg. label, plan_line, said and the warnings are in the person's units (a refusal in the
    call's); goal_quantity is unchanged and formatting.show converts. A measurement goal's cm never converts.

    When a goal is created, Spotter stores where it starts and which way it points:
      start_value  where the person is now (metrics.goal_now), the same measure the goal's "latest" uses:
                   a lift: the best session estimated max in the last 28 days, else the latest
                     (metrics.recent_best).
                   body weight: the 7-day average, else the latest weigh-in (metrics.bodyweight_now).
                   a measurement: the latest live value of that kind, in the one order.
                   a cardio best: the best (lowest) qualifying time in the last 28 days, else the latest.
                   With nothing logged yet, start_value must be given, in the goal's unit.
      start_date   today.
      direction    a lift: up, so the target must be above the start. A cardio best: down, so below it.
                   Body weight and a measurement: down when the target is below the start, up when
                   above; a target equal to the start is refused.
      unit         kg, cm or bpm (the measurement's own), or min.
    The direction is never worked out again. An edit that would point the target the other way is
    refused: drop the goal and set a new one. A second open goal for the same thing (kind, exercise,
    measurement kind, distance) is warned about, not refused. The same goal again (the same thing, target,
    date and text, and the start the first has) within DUPLICATE_MINUTES of the first is not written: the
    first comes back, with a warning that says so, and the call's row notes goal=duplicate and reads
    duplicate.

    With goal_id: one of the person's own goals. status (open, hit, dropped), target_value,
    target_date and text change; kind, exercise, measurement_kind and distance_km cannot. Closing a
    goal sets closed_at; reopening clears it.

    Open goals (security part 2, D37): with GOALS_OPEN open already, a new goal and a reopen are refused with
    too_many_goals, and nothing is set. The same goal again within DUPLICATE_MINUTES is not a new goal.

get_goals(user_id, include_closed=False, today=None, session=None)
    A read. Every open goal's numbers (goal_numbers), by id; with include_closed, the closed goals in
    a short form too.

load_numbers(s, user_id, today, goals, lift_history=None) -> dict
    Reads what the kinds among `goals` need, and nothing else: lift history, weigh-ins, measurements
    of the kinds named, cardio sessions of the activities named. set_goal, get_goals and get_progress
    all read through it, so the three never disagree.

goal_numbers(goals, loaded, today, charts=False, units=None, asked=None, names=None)
    For each open goal with a target and a date: where it stands, in one shape for every kind.
    latest is the measure above, and needed_per_week and "reached" read that same value. When the target may be
    reached is worked out once (_ahead, from app.finish): the pace so far (actual_per_week), the range
    (projected_range, null without a first day; its to null without a last), its middle (projected_date, null without a
    last), the sentence (projected_note), the status, the projection and the chart's dashed line are all of that one
    working. A lift or cardio time goal that is reached has the session that reached it and its day in projected_note.
    Every figure is unrounded: the working precision. asked and names are for a look back (as_they_stood).
    The plan line (metrics.goal_path, once per goal), five fields on every goal:
      should_be_today  the straight line from the start to the target, today
      ahead_by         latest against it, positive ahead, whichever way the goal points
      days_ahead       ahead_by in days of the line's change, whole
      vs_plan          "ahead", "on the line" or "behind"
      plan_line        one sentence, built here from the unrounded figures through formatting.show
    charts=True adds path {plan, actual, breaks}, now_basis and line_ended, for goal_charts only: no MCP result
    carries them. The actual series (metrics.goal_now_series) is built only then. With charts and units in lb, a
    lift goal's actual_per_week is the pace before its 2 dp, converted once. It is the goal's own pace, since the goal
    was set: get_progress' trend is the last 6 weeks. projected_note says the goal's weeks where they are more than 6,
    and what the last 6 weeks did where that is another story (finish.lately).

rounded_numbers(numbers)
    The copy set_goal, get_goals and get_progress return: a body weight or lift goal's start_value,
    latest and projection.latest at 1 dp (formatting.rounded), on a copy, the projection copied too. A cm,
    bpm or cardio time goal keeps the precision it has. goal_dict rounds a goal row's start_value the
    same way, so every result that carries a goal agrees. should_be_today and ahead_by round at the goal
    unit's shown step (1 dp for kg and cm, whole bpm), ahead_by one step finer in close-call rule 2; a
    cardio time goal's two are minutes at 2 dp, never finer.

goal_charts(user_id, units=None)
    The Goals page's read, web only: {today, goals [goal numbers, unrounded, each with path,
    now_basis and line_ended]}. now_basis names the measure latest is:
    average_7d, latest_weigh_in, best_28d or latest; null with nothing logged. line_ended is
    metrics.goal_path's ended: the plan figure is the target, so the page says "the target" as
    plan_line does. units: the person's, for label and plan_line, as get_goals words them; None is kg and km. In lb,
    a lift goal's actual_per_week is the pace before its 2 dp, converted once.

Every write here locks the user row first (common.lock_user), then checks the write limit
(common.check_write_limit: 120 writes in 10 minutes), before any other read or work.

On the switched store (fitness_store.active("plan"), Stage 6, note of 2026-12-19): goals are PlanGoal rows, through
fitness_store.plans(), and the old goal table is never read. A write refuses an account without authority
(common.plan_not_allowed) right after the write limit. set_goal with goal_id takes revision in data: sent and not the
goal's own, stale_revision, and nothing is written. A change keeps the goal as it stood (common.keep_version), which
moves its revision; a save that changes nothing keeps none. A change of target_value, target_date or status writes a
plan_change row on the person's own date (fitness_store.note_changes); the text writes none. goal_dict, goal_numbers
and get_goals' closed goals carry revision. restore_entry with undo_edit undoes a goal's last change, as another
revision; an undo that would reopen a goal past GOALS_OPEN is too_many_goals. On the old store all of this is as before.
"""

import json
from contextlib import nullcontext
from dataclasses import dataclass
from datetime import date, timedelta
from decimal import ROUND_CEILING, ROUND_FLOOR, Decimal
from fractions import Fraction
from types import SimpleNamespace

from sqlalchemy import func, select
from sqlalchemy.orm import selectinload

from app import (calllog, chance, day_rules, db, finish, fitness_store, formatting, import_store, links, measure_store,
                 metrics, rules, users)
from app.models import GOAL_STATUSES, CardioEntry, Exercise, Goal, Measurement, User
from app.services import body, cardio, lifts, measurements
from app.services.common import (
    DUPLICATE_MINUTES, check_by, check_data, check_write_limit, exercises, in_range, keep_version, lock_user,
    no_account, not_found, owned, plan_not_allowed, revision_of, row_dict, sent, truthy, with_units_note,
)

KIND = "goal"
KINDS_NOW = ("lift", "bodyweight", "measurement", "cardio_best")
# Weekly or daily amounts: settings, not goals. protein, carbs and fat: the daily goals in grams (macros-and-asking.md).
SETTINGS_KINDS = ("sessions", "cardio_weekly", "calories", "protein", "carbs", "fat")
GOAL_MEASUREMENTS = ("waist", "hips", "chest", "arm", "thigh", "resting_hr")
DAILY_AMOUNTS = ("steps", "sleep_hours", "water_ml")
# The highest estimated max the rules allow: the heaviest weight at the most reps Epley counts.
LIFT_MAX = metrics.epley(rules.HARD_RULES["weight_kg"][1], metrics.EPLEY_MAX_REPS)
TARGETS = {"lift": (0, LIFT_MAX), "bodyweight": rules.BODYWEIGHT_KG, "cardio_best": (1, 600)}  # a lift: above 0
DISTANCE_KM = (0.1, 300)
UNITS = {"lift": "kg", "bodyweight": "kg", "cardio_best": "min"}  # a measurement: its kind's own unit
UNIT = "kg"
WITH_EXERCISE = ("lift", "cardio_best")
# The kind of goal a thing can have, by the name of its piece: a lift's is of its estimated max, an activity's of a time over
# a distance. A thing that is not here has none.
KIND_OF = {"lift": "lift", "weight": "bodyweight", "activity": "cardio_best",
           **{rules.link_name(kind): "measurement" for kind in GOAL_MEASUREMENTS}}
# The quantity a kg goal's start, now and projection are rounded and shown at (section D of stage 6).
ROUNDED = {"bodyweight": "bodyweight_derived", "lift": "estimated_max"}
TIME_STEP = 0.01  # a cardio time goal's should_be_today and ahead_by: minutes at 2 dp, as its latest

GOALS_HOW = (
    "Where each goal is now (latest), the same measure its start used: a lift, the best session estimated max "
    f"(Epley) in the last {metrics.RECENT_BEST_DAYS} days, else the latest session; body weight, the 7-day "
    "average, else the latest weigh-in; a measurement, its latest value; a cardio best, the best (lowest) time "
    f"in the last {metrics.RECENT_BEST_DAYS} days, else the latest, from sessions at or over the goal's distance, "
    "each one's pace x the goal distance. needed_per_week is the steady change from latest that reaches the "
    "target by its date; actual_per_week is the pace so far, a straight line through the entries since the goal was "
    f"set, or since the last long break, over {finish.LEAST_DAYS // 7} to {finish.MOST_DAYS // 7} weeks "
    f"({metrics.PROJECTION_MIN_POINTS} points needed); both are in the goal's unit, signed. A lift's trend in "
    f"get_progress is the last {finish.LEAST_DAYS // 7} weeks only, so the two can differ: say the weeks with each. "
    "projected_note says when "
    "that pace reaches the target, as a range: say it as written, and never one day alone. projected_range holds its "
    "first and last day, meant to hold the true day 8 times in 10; to is null when no last day can be given. "
    "projected_date is the middle, null without a last day. Both are null when no day can be given, and projected_note then "
    "says why: entries "
    f"on under {finish.ENTRY_DAYS} days or over under {finish.OVER_DAYS // 7} weeks, a long silence, a pace that is flat or "
    "points away, or a day further off than twice the history. So is a first day "
    "alone that comes too near to tell anything. status: reached; on track (the target can still be "
    "reached by the date); behind (even the first possible day is after it; the pace does not lead there; for every "
    "kind but a measurement, the middle day is later than it by over half the time left; or, for a lift or a cardio_best, "
    "the middle day is later than it at all, or too far off to give, and the last "
    f"{finish.LEAST_DAYS // 7} weeks were flat or went away from the target); or not "
    f"enough data, which a goal in its first {finish.YOUNG_DAYS // 7} weeks says in place of behind. Quote these "
    "numbers; do not work out your own.")


# ---------------------------------------------------------------- the kinds, in one place

def unit_for(kind: str, measurement_kind: str | None = None) -> str:
    if kind == "measurement":
        return rules.MEASUREMENTS[measurement_kind][0]
    return UNITS.get(kind, UNIT)


def measurement_name(kind: str) -> str:
    """'Waist', 'Resting heart rate': the kind's word, from measurements.KIND_WORDS."""
    return measurements.kind_word(kind)


def goal_quantity(kind: str, unit: str) -> str:
    """The quantity (app.formatting) a goal's start, now, plan figure and gap are shown in:
    bodyweight_derived, estimated_max, cm, bpm or goal_time. Its gap, for a cardio time, is time_gap."""
    if kind in ROUNDED:
        return ROUNDED[kind]
    if kind == "cardio_best":
        return "goal_time"
    return rules.UNIT_QUANTITIES[unit]


def said(value: float, unit: str, units=None) -> str:
    """A goal value in a message, as Claude sends it back: "79.01 kg", "29.5 min" (formatting.field). A kg value
    in lb units at lb's shown step: "175 lb"."""
    if unit == UNIT:
        return f"{formatting.field(value, 'weight_target', units=units)} {formatting.unit_word('weight', units)}"
    return f"{formatting.field(value, 'goal_target')} {unit}"


def _lb(kind: str, units) -> bool:
    """Whether this goal's values are said in lb: a lift or body weight goal, with weight lb."""
    return kind in ROUNDED and units is not None and units.weight == "lb"


def _weight_unit(value, units) -> tuple[str | None, dict | None]:
    """set_goal's weight_unit: kg or lb, case and outer spaces forgiven; left out, units' weight (set_goal passes
    the person's own on a Claude call, kg on the web's)."""
    if not sent(value):
        return units.weight, None
    key = value.strip().casefold() if isinstance(value, str) else None
    if key in rules.UNITS["weight_unit"]:
        return key, None
    return None, rules.error("invalid_unit", f"weight_unit '{rules.quote(value)}' is not a unit Spotter takes.",
                             rules.UNITS_FIX, field="weight_unit")


def _limits(kind: str, measurement_kind: str | None) -> tuple[float, float, bool, bool, int]:
    """(lowest, highest, lowest left out, whole numbers only, decimals) for a goal value of this kind."""
    if kind == "measurement":
        _, lo, hi, whole = rules.MEASUREMENTS[measurement_kind]
        return lo, hi, False, whole, 0 if whole else 2
    lo, hi = TARGETS[kind]
    return lo, hi, kind == "lift", False, 1 if kind == "cardio_best" else 2


def _what(kind: str, measurement_kind: str | None) -> str:
    """How messages name the kind: 'a lift goal', 'a waist goal'."""
    if kind == "measurement":
        return f"a {measurement_name(measurement_kind).lower()} goal"
    return f"a {kind} goal"


def _at(err: dict, field: str) -> dict:
    """A refusal built outside this module, with `field`: the set_goal input it is about, so the Goals
    page places it by that and never by its words."""
    return {**err, "field": field}


def time_limits(distance_km: float | None) -> tuple[float, float]:
    """The minutes a cardio time goal takes for its distance (inputs.md decision 16): the speeds log_cardio takes,
    0.1 to 60 km/h, inside 1 to 600 minutes. From max(1, d) to min(600, 600 x d), the low bound rounded up and
    the high one down to the minutes' step (0.1). No distance: 1 to 600."""
    lo, hi = TARGETS["cardio_best"]
    if not distance_km:
        return lo, hi
    speed_lo, speed_hi = rules.NUMBERS["speed_kmh"][:2]
    fastest, slowest = Decimal(repr(distance_km)) * 60 / Decimal(repr(speed_hi)), \
        Decimal(repr(distance_km)) * 60 / Decimal(repr(speed_lo))
    step = Decimal("0.1")
    low = (max(Decimal(lo), fastest) / step).to_integral_value(rounding=ROUND_CEILING) * step
    high = (min(Decimal(hi), slowest) / step).to_integral_value(rounding=ROUND_FLOOR) * step
    return float(low) + 0.0, float(high) + 0.0


def _time_words(distance_km: float, units=None) -> tuple[str, str]:
    """(the minutes' range "5 to 600", "for 5 km: a speed from 0.1 to 60 km/h") for a cardio time goal's
    refusal, the distance and the speed in the person's units."""
    lo, hi = time_limits(distance_km)
    distance = formatting.show(distance_km, "km", units=units)
    speeds = rules.NUMBERS["speed_kmh"][:2]
    if units is not None and units.distance == "mi":
        speed = "{} to {} mph".format(*rules.inward(speeds, formatting.MI, "speed"))
    else:
        speed = f"{rules.span(*speeds, 'speed')} km/h"
    return rules.span(lo, hi, "goal_target"), f"for {distance}: a speed from {speed}"


def _value(value, field: str, kind: str, measurement_kind: str | None,
           units=None, distance_km: float | None = None) -> tuple[float | None, dict | None]:
    """target_value or start_value, in the goal's unit and range. A refusal carries `field`. units: the call's;
    a lift or body weight value in lb is kept in kg, and refused in lb with the range moved inward. A cardio
    time takes the minutes time_limits gives for distance_km, the goal's distance; with none (its own refusal
    says what to fix), 1 to 600."""
    lo, hi, low_open, whole, places = _limits(kind, measurement_kind)
    unit = unit_for(kind, measurement_kind)
    shown_lo, shown_hi = (formatting.show(x, "goal_target", unit=False) for x in (lo, hi))
    pounds = _lb(kind, units)
    if pounds:
        unit = "lb"
        shown_lo, shown_hi = rules.inward((lo, hi), formatting.LB, "weight_target")
    span = f"more than {shown_lo} and at most {shown_hi}" if low_open else f"{shown_lo} to {shown_hi}"
    fix = (f"Give {field} in {unit}, {span}{', a whole number' if whole else ''}, for "
           f"{_what(kind, measurement_kind)}.")
    timed = kind == "cardio_best" and bool(distance_km)
    if kind == "cardio_best":
        fix = f"Give {field} as the minutes for the goal's distance, {span}, for a cardio_best goal."
    if timed:
        lo, hi = time_limits(distance_km)
        minutes, tail = _time_words(distance_km, units)
        fix = f"Give {field} as the minutes for the goal's distance, {minutes} {tail}, as a cardio entry takes."
    number, err = in_range(rules.converted(value, formatting.LB) if pounds else value, field, lo, hi, fix,
                           low_open=low_open, places=2 if whole else places)
    if err and pounds:
        err = rules.call_unit(err, field, value, formatting.LB, (lo, hi), "weight_target")
        err = {**err, "fix": fix}
    if err and timed and " is outside " in err["message"]:
        err = {**err, "message": f"{field} {rules.as_sent(value)} is outside {minutes} minutes "
                                 f"{tail.split(':')[0]}."}
    if err:
        return None, _at(err, field)
    if whole and number != int(number):
        return None, rules.error("invalid_field", f"{field} must be a whole number, not {rules.as_sent(value)}.",
                                 fix, field=field)
    return (float(int(number)) if whole else number) + 0.0, None


# ---------------------------------------------------------------- reading what the goals need

NO_LIFTS = {"points": {}, "sessions": []}


@dataclass(frozen=True)
class About:
    """What a goal's figures are of. A goal row says it in the same fields; a thing with no goal is asked for by it."""
    kind: str
    measurement_kind: str | None = None
    exercise: Exercise | None = None
    exercise_id: int | None = None
    distance_km: float | None = None


@dataclass(frozen=True)
class Standing:
    """Where a thing stands. points: its own, in the one order. now: None with none. best: the side of its line a best of 28
    days stands on (finish.BEST), 0 for a thing that has none."""
    points: list[tuple[date, float]]
    now: float | None
    best: int


def standing(s, user_id: int, today: date, name: str, *, names=(), km: float | None = None,
             lift_history: dict | None = None) -> Standing:
    """Where a thing stands, by its link name, as a goal of it would read it: the same points and the same now, with a goal
    or without. names: the exercises it is, more than one for an activity with several kinds, all read as one line. km: the
    distance a time is over."""
    kind = KIND_OF[name.partition(":")[0]]
    if kind in WITH_EXERCISE:
        about = [About(kind, exercise=e, exercise_id=e.id, distance_km=km)
                 for e in exercises(s, None, user_id) if e.name in names]
    else:
        about = [About(kind, next((k for k in GOAL_MEASUREMENTS if rules.link_name(k) == name), None))]
    loaded = load_numbers(s, user_id, today, about, lift_history)
    points = metrics.in_order([p for a in about for p in _points(a, loaded, today)], today)
    return Standing(points, _current(kind, points, loaded, today) if points else None, finish.BEST.get(kind, 0))


def load_numbers(s, user_id: int, today: date, goals: list, lift_history: dict | None = None) -> dict:
    """What the goals' kinds need, read once. goals: Goal rows, unsaved ones (a goal being set), or Abouts.
    lift_history: lifts.history when the caller has it already, so it is not read twice.

    Returns {lifts: lifts.history, weigh_ins: [Bodyweight], measurements: {kind: [Measurement, or a
    measure_store.Day with the new store]},
    cardio: {exercise_id: [CardioEntry with a distance]}}, every list in the one order."""
    CardioEntry = fitness_store.cardio_model()
    kinds = {g.kind for g in goals}
    if lift_history is None:
        lift_history = lifts.history(s, user_id, today) if "lift" in kinds else NO_LIFTS
    out = {"lifts": lift_history, "weigh_ins": [], "measurements": {}, "cardio": {}}
    if "bodyweight" in kinds:
        out["weigh_ins"] = body.weigh_ins(s, user_id, today)
    wanted = {g.measurement_kind for g in goals if g.kind == "measurement" and g.measurement_kind}
    if wanted:
        if measure_store.active():  # one value a kind a day, from the one fold
            rows = measure_store.days(s, user_id, kinds=wanted, today=today if import_store.folded() else None)
        else:
            rows = s.scalars(select(Measurement).where(Measurement.user_id == user_id,
                                                       Measurement.deleted_at.is_(None), Measurement.kind.in_(wanted)))
        for m in sorted(rows, key=lambda m: metrics.order_key(m.date, m.id, today)):
            out["measurements"].setdefault(m.kind, []).append(m)
    activities = {g.exercise_id for g in goals if g.kind == "cardio_best" and g.exercise_id}
    if activities:
        rows = s.scalars(select(CardioEntry).where(
            CardioEntry.user_id == user_id, CardioEntry.deleted_at.is_(None), CardioEntry.exercise_id.in_(activities),
            CardioEntry.distance_km.is_not(None)))
        for c in sorted(rows, key=lambda c: metrics.order_key(c.date, c.id, today)):
            out["cardio"].setdefault(c.exercise_id, []).append(c)
    return out


def _points(g, loaded: dict, today: date) -> list[tuple[date, float]]:
    """The goal's own series, in the one order."""
    if g.kind == "lift":
        return loaded["lifts"]["points"].get(g.exercise.name, [])
    if g.kind == "bodyweight":
        return body.series([(b.date, b.kg) for b in loaded["weigh_ins"]], today)
    if g.kind == "measurement":
        return [(m.date, m.value) for m in loaded["measurements"].get(g.measurement_kind, [])]
    # cardio.cardio_times, the one rule for a time at a distance (bests use it too): date and minutes.
    return [(d, minutes) for d, minutes, _ in cardio.cardio_times(loaded["cardio"].get(g.exercise_id, []),
                                                                   g.distance_km)]


def _current(kind, points, loaded, today):
    if kind == "bodyweight":
        return body.current([(row.date, row.kg) for row in loaded["weigh_ins"]], today)
    return metrics.goal_now(kind, points, today)


def now_basis(kind: str, points: list, today: date) -> str | None:
    """Which measure metrics.goal_now took for latest: "best_28d" (a lift or cardio time with a point in
    the last 28 days), "average_7d" (body weight with a weigh-in in the last 7), "latest_weigh_in", or
    "latest" (the last point in the one order). None with nothing logged. The one rule, read by
    _source's words too."""
    aged = [metrics.on_or_before(d, today) for d, _ in metrics.in_order(points, today)]
    if not aged:
        return None
    if kind in WITH_EXERCISE:
        recent = any(d >= today - timedelta(days=metrics.RECENT_BEST_DAYS - 1) for d in aged)
        return "best_28d" if recent else "latest"
    if kind == "bodyweight":
        recent = any(d >= today - timedelta(days=metrics.BODYWEIGHT_AVG_DAYS - 1) for d in aged)
        return "average_7d" if recent else "latest_weigh_in"
    return "latest"


def _source(g, points: list, today: date) -> str:
    """Which measure metrics.goal_now used, in words, for messages (now_basis). "Latest" is last in the
    one order."""
    basis = now_basis(g.kind, points, today)
    on = metrics.in_order(points, today)[-1][0].isoformat()
    if g.kind == "lift":
        return (f"the best session in the last {metrics.RECENT_BEST_DAYS} days" if basis == "best_28d"
                else f"the latest session, on {on}")
    if g.kind == "cardio_best":
        return (f"the best time in the last {metrics.RECENT_BEST_DAYS} days" if basis == "best_28d"
                else f"the latest time, on {on}")
    if g.kind == "measurement":
        return f"the latest {measurement_name(g.measurement_kind).lower()}, on {on}"
    return "the 7-day average" if basis == "average_7d" else f"the latest weigh-in, on {on}"


# ---------------------------------------------------------------- where a goal stands

def _rounded(value, kind: str):
    """A kg goal's figure at 1 dp for a result; any other kind's as it is. None stays None."""
    return value if value is None or kind not in ROUNDED else formatting.rounded(value, ROUNDED[kind])


def goal_dict(g: Goal) -> dict:
    return {**row_dict(g), "exercise": g.exercise.name if g.exercise else None,
            "start_value": _rounded(g.start_value, g.kind)}


def _rounded_plan(n: dict) -> dict:
    """should_be_today and ahead_by for a result. should_be_today at the unit's shown step, never finer;
    ahead_by at the shown step, one step finer in close-call rule 2 (formatting.widen on the unrounded
    latest and should_be_today). A cardio time goal's two: minutes at 2 dp, never finer."""
    should, ahead = n["should_be_today"], n["ahead_by"]
    quantity = goal_quantity(n["kind"], n["unit"])
    if quantity == "goal_time":
        return {"should_be_today": formatting.rounded(should, quantity, step=TIME_STEP),
                "ahead_by": None if ahead is None else formatting.rounded(ahead, quantity, step=TIME_STEP)}
    wide = ahead is not None and formatting.widen([n["latest"], should], quantity)
    return {"should_be_today": formatting.rounded(should, quantity),
            "ahead_by": None if ahead is None else formatting.rounded(ahead, quantity, widened=wide)}


def rounded_numbers(numbers: list[dict]) -> list[dict]:
    """goal_numbers, rounded for a result (see the module notes). A copy: the numbers given, and
    their projections, are not changed."""
    out = []
    for n in numbers:
        p = n["projection"]
        out.append({**n, "start_value": _rounded(n["start_value"], n["kind"]),
                    "latest": _rounded(n["latest"], n["kind"]),
                    "projection": None if p is None else {**p, "latest": _rounded(p["latest"], n["kind"])},
                    **_rounded_plan(n)})
    return out


def plan_line(now: float | None, should: float, ahead: float | None, vs_plan: str | None, quantity: str,
              ended: bool, units=None, past: bool = False) -> str | None:
    """The plan line in one sentence, from the unrounded figures, through formatting.show with a plain
    space. None when there is no ahead_by. past: of an earlier day, so "then" and "that day" for now and today.
      ahead or behind  '107.9 kg now against 99.8 kg on the plan line today: 8.1 kg ahead.'
      on the line      'On the plan line today, at 80.1 kg.' Only the now figure (rules 1 and 3).
      rule 2           the first form with the three figures one decimal finer (formatting.widen):
                       '79.01 kg now against 78.96 kg on the plan line today: 0.05 kg behind.'
      ended            the line has ended (after the target date) or has no length
                       (metrics.goal_path's ended): '76.4 kg now against the target of 75 kg: 1.4 kg
                       behind.', and on the line '78 kg now, at the target.'
    A cardio time goal's gap is time_gap: '18 seconds'. units: the person's; the three figures, and the close
    call, in the shown unit."""
    if ahead is None or now is None:
        return None
    then, day = ("then", "that day") if past else ("now", "today")
    if vs_plan == "on the line":
        if ended:
            return f"{formatting.show(now, quantity, units=units)} {then}, at the target."
        return f"On the plan line {day}, at {formatting.show(now, quantity, units=units)}."
    wide = formatting.widen([now, should], quantity, units=units)
    gap = "time_gap" if quantity == "goal_time" else quantity
    now_text = formatting.show(now, quantity, widened=wide, units=units)
    plan_text = formatting.show(should, quantity, widened=wide, units=units)
    gap_text = formatting.show(abs(ahead), gap, widened=wide, units=units)
    against = f"the target of {plan_text}" if ended else f"{plan_text} on the plan line {day}"
    return f"{now_text} {then} against {against}: {gap_text} {vs_plan}."


def label(g, units=None, names: dict[int, str] | None = None) -> str:
    """'Back Squat 100 kg', 'Body weight 75 kg', 'Waist 80 cm', 'Outdoor Run 5 km in 28:00'. In the person's
    units: 'Back Squat 315 lb', 'Outdoor Run 3.1 mi in 28:00'. A measurement's own unit never converts. names: names_on's, for
    an earlier day."""
    exercise = g.exercise and (names or {}).get(g.exercise_id, g.exercise.name)
    target = formatting.show(g.target_value, "goal_target")
    weight = formatting.show(g.target_value, "weight_target", units=units)
    pounds = formatting.unit_word("weight", units)
    if g.kind == "lift" and exercise:
        return f"{exercise} {weight} {pounds}"
    if g.kind == "measurement" and g.measurement_kind in rules.MEASUREMENTS:
        return f"{measurement_name(g.measurement_kind)} {target} {g.unit}"
    if g.kind == "cardio_best" and exercise and g.distance_km:
        return (f"{exercise} {formatting.show(g.distance_km, 'km', units=units)} in "
                f"{formatting.show(g.target_value, 'goal_time')}")
    if g.kind == "bodyweight":
        return f"Body weight {weight} {pounds if g.unit == UNIT else g.unit}"
    return f"{g.kind} {target} {g.unit}"


def _text(g: Goal, units=None) -> str:
    text = label(g, units) if g.target_value is not None else g.kind
    text += f" by {g.target_date.isoformat()}" if g.target_date else ""
    return f"{text} ({g.status})"


def _counts(g) -> bool:
    """A goal goal_numbers can work out: open, a kind of now, with a target, a date and what its kind needs."""
    if g.status != "open" or g.kind not in KINDS_NOW or g.target_value is None or g.target_date is None:
        return False
    if g.kind in WITH_EXERCISE and g.exercise is None:
        return False
    if g.kind == "measurement" and g.measurement_kind not in rules.MEASUREMENTS:
        return False
    return g.kind != "cardio_best" or bool(g.distance_km)


def _so_far(g, found, charts: bool, units) -> float | None:
    """actual_per_week: the pace so far at 2 dp, or, for a lift goal drawn on the Goals page in lb, the same pace before
    its 2 dp, converted once. Every MCP result keeps the 2 dp kg figure."""
    if found.per_day is None:
        return None
    if charts and g.kind == "lift" and units is not None and units.weight == "lb":
        return found.per_day * 7
    return round(found.per_day * 7, 2) + 0.0


def small(kind: str, measurement_kind: str | None, at: float) -> float:
    """The least change of what a goal is about that matters (chance.small), for a figure of this size. A time over a
    distance is a best effort, as an estimated max is, so it goes by a lift's. 0: it has none."""
    name = {"bodyweight": "weight", "measurement": rules.link_name(measurement_kind) if measurement_kind else ""}.get(kind, "lift")
    return float(chance.small(name, at) or 0)


def reached(now: float | None, target: float, lower: bool) -> bool:
    """Whether a figure is at a target, both at the 2 dp a target is kept at: a weigh-in in lb is kept to its last figure,
    and 165 lb is at a target of 165 lb."""
    return metrics.reached(None if now is None else rules.keep(now, 2), target, lower)


def _reached_by(g, points: list, now: float, today: date, units, asked: date) -> str | None:
    """The one session that reached a lift or cardio time goal, and its day: the one latest is taken from. None for a
    goal no single session reaches."""
    if g.kind not in WITH_EXERCISE:
        return None
    ordered = metrics.in_order(points, today)
    start = today - timedelta(days=metrics.RECENT_BEST_DAYS - 1)
    on = next((d for d, v in ordered if v == now and metrics.on_or_before(d, today) >= start), ordered[-1][0])
    figure = formatting.show(now, goal_quantity(g.kind, g.unit), units=units)
    return (f"Reached on {formatting.day(on, asked)}, in one session: "
            f"{'an estimated max of' if g.kind == 'lift' else 'a time of'} {figure}.")


def _ahead(g, points: list, now: float | None, should: float, today: date, units, asked: date) -> dict:
    """When a goal may be reached, from one working (finish.ahead), and every figure and word that says so: found (the
    working), status, needed, projected_date, projected_range, projected_note, projection, note and fit. The card's
    sentence, its chart's dashed line, the pace and the status all read this. should: the plan line today. asked: the day it
    is read on. Said of an earlier day, the note begins with that day. projected_date is between two days, so it is given
    where both are."""
    lower = g.direction == "down"
    found = finish.ahead(points, today, g.target_value, lower, best=finish.BEST.get(g.kind, 0), since=g.start_date)
    needed = None if now is None else metrics.needed_per_week(now, g.target_value, g.target_date, today, lower)
    first = middle = last = None
    projected = None if found.per_day is None else found.now + found.per_day * (g.target_date - today).days
    if reached(now, g.target_value, lower):
        status, said = "reached", _reached_by(g, points, now, today, units, asked)
    else:
        short = None if found.now is None else found.now - should if lower else should - found.now
        least = small(g.kind, g.measurement_kind, should)
        lately = finish.lately(points, today, found, lower, least)
        status = finish.status(found, today, g.target_date, g.start_date, short, least, kind=g.kind,
                               arrives=metrics.reached(projected, g.target_value, lower), lately=lately)
        said = " ".join(s for s in (finish.said(found, today, status, asked), lately) if s)
        if asked > today:
            said = f"As of {formatting.day(today, asked)}: {said[0].lower()}{said[1:]}"
        days = (None,) * 3 if finish.tells_nothing(found, today) else (found.first, found.last and found.middle, found.last)
        first, middle, last = (None if d is None else d.isoformat() for d in days)
    projection = None
    if found.per_day is not None:
        projection = {"slope_per_week": round(found.per_day * 7, 2) + 0.0,
                      "projected": round(projected, 2),
                      "projected_date": middle, "status": status, "points_used": found.points, "latest": now,
                      "weeks_left": metrics.weeks_left(g.target_date, today), "needed_per_week": needed}
    return {"found": found, "status": status, "needed": needed, "projected_date": middle, "projected_note": said,
            "projected_range": first and {"from": first, "to": last, "days_of_history": found.history},
            "projection": projection,
            "note": said if status == "not enough data" else None,
            "fit": None if found.per_day is None else {"today": found.now, "per_day": found.per_day}}


def goal_numbers(goals: list, loaded: dict, today: date, charts: bool = False, units=None, *, asked: date | None = None,
                 names: dict[int, str] | None = None) -> list[dict]:
    """Where each open goal stands, one shape for every kind. The stored direction says which way is
    better. loaded: load_numbers for these goals. charts: add the path, now_basis, line_ended and fit.
    units: the person's, for label, plan_line and projected_note; every number stays in kg and km.
    asked: the day it is read on, when today is an earlier one; names: names_on's of that day."""
    out, asked = [], asked or today
    for g in goals:
        if not _counts(g):
            continue
        points = _points(g, loaded, today)
        # One meaning of "where the person is now" for latest, reached, the needed pace and the plan line.
        lower = g.direction == "down"
        now = _current(g.kind, points, loaded, today)
        quantity = goal_quantity(g.kind, g.unit)
        # The series is the chart's actual line alone: built only for goal_charts. now is passed, so the plan
        # line reads nothing else from it.
        series = metrics.goal_now_series(g.kind, points, today, g.start_date) if charts else []
        path = metrics.goal_path(g.start_date, g.start_value, g.target_date, g.target_value, series, today, lower,
                                 quantity, now=now)
        to = _ahead(g, points, now, path["should_be_today"], today, units, asked)
        numbers = {
            "goal_id": g.id, "label": label(g, units, names), "kind": g.kind,
            "exercise": g.exercise.name if g.kind in WITH_EXERCISE else None,
            "measurement_kind": g.measurement_kind if g.kind == "measurement" else None,
            "distance_km": g.distance_km if g.kind == "cardio_best" else None,
            "unit": g.unit,
            "start_value": g.start_value, "start_date": g.start_date.isoformat(), "direction": g.direction,
            "target_value": g.target_value, "target_date": g.target_date.isoformat(),
            "latest": now,
            "status": to["status"],
            "needed_per_week": to["needed"],
            "actual_per_week": _so_far(g, to["found"], charts, units),
            **{key: to[key] for key in ("projected_date", "projected_range", "projected_note", "projection", "note")},
            "should_be_today": path["should_be_today"], "ahead_by": path["ahead_by"],
            "days_ahead": path["days_ahead"], "vs_plan": path["vs_plan"],
            "plan_line": plan_line(now, path["should_be_today"], path["ahead_by"], path["vs_plan"], quantity,
                                   path["ended"], units, asked > today),
        }
        numbers.update(revision_of(g))
        if charts:
            numbers["path"] = {"plan": path["plan"], "actual": path["actual"], "breaks": [
                day.isoformat() for day in day_rules.breaks(metrics.on_or_before(d, today) for d, _ in points)]}
            numbers["now_basis"] = now_basis(g.kind, points, today)
            numbers["line_ended"] = path["ended"]
            numbers["fit"] = to["fit"]
        out.append(numbers)
    return out


# ---------------------------------------------------------------- checks for set_goal

def _future_date(value, today: date) -> tuple[date | None, dict | None]:
    parsed = rules.to_date(value)
    if parsed is None:
        return None, rules.error("invalid_date", f"target_date '{rules.quote(value)}' is not a date.",
                                 "Give the date as YYYY-MM-DD.", field="target_date")
    if parsed <= today:
        return None, rules.error("date_not_in_future", f"target_date {parsed.isoformat()} is not after today "
                                 f"({today.isoformat()}).", f"Give a target date after today. {rules.TODAY_NOTE}",
                                 field="target_date")
    latest = rules.goal_latest(today)
    if parsed > latest:  # inputs.md decision 15: at most 5 calendar years on
        return None, rules.error("date_too_far", f"target_date {parsed.isoformat()} is more than "
                                 f"{rules.GOAL_YEARS} years after today, {today.isoformat()}.",
                                 f"Give a target date after today, at most {rules.GOAL_YEARS} years on: "
                                 f"{latest.isoformat()} at the latest.", field="target_date")
    return parsed, None


def _kind_error(given) -> dict:
    fix = f"Use one of: {', '.join(KINDS_NOW)}."
    if given is None:
        return rules.error("missing_field", "kind is missing.", fix, field="kind")
    if isinstance(given, str) and given in SETTINGS_KINDS:
        return rules.error("invalid_field", f"kind '{given}' is not a goal: a weekly or daily amount is a setting.",
                           f"{fix} A weekly sessions, weekly cardio minutes, daily calorie, protein, carbs or fat "
                           "target is set with update_settings.", field="kind")
    return rules.error("invalid_field", f"kind '{rules.quote(given)}' is not a kind of goal.", fix, field="kind")


def _measurement_kind(value) -> tuple[str | None, dict | None]:
    """A measurement goal's kind: waist, hips, chest, arm, thigh or resting_hr. A day's amount is refused."""
    fix = f"Use one of: {', '.join(GOAL_MEASUREMENTS)}."
    if value in (None, ""):
        return None, rules.error("missing_field", "A measurement goal needs measurement_kind.", fix,
                                 field="measurement_kind")
    hit, _ = rules.match_kind(value)
    if hit in DAILY_AMOUNTS:
        what = measurement_name(hit)
        return None, rules.error("invalid_field", f"{what} cannot be a goal: it is a day's amount, met or missed "
                                 "every day, not a state to reach by a date.", fix, field="measurement_kind")
    if hit is None:
        return None, rules.error("invalid_kind", f"measurement_kind '{rules.quote(value)}' is not a measurement.",
                                 fix, field="measurement_kind")
    return hit, None


def _wrong_kind(s, name, other: str, user_id: int | None = None) -> dict | None:
    """invalid_field when `name` is on the exercise list as the other kind (other: "cardio" or "lift"):
    a cardio activity sent for a lift goal, or a lift for a cardio_best goal. None when it is not."""
    hit, _ = rules.match_exercise(name, [e.name for e in exercises(s, other, user_id)])
    if hit is None:
        return None
    if other == "cardio":
        return rules.error("invalid_field", f"{hit} is a cardio activity; a lift goal needs a lift.",
                           "Use a lift from list_exercises with kind lift. For a time over a distance in "
                           f"{hit}, set kind cardio_best with distance_km.", field="exercise")
    return rules.error("invalid_field", f"{hit} is a lift; a cardio_best goal needs a cardio activity.",
                       "Use an activity from list_exercises with kind cardio. For an estimated max in "
                       f"{hit}, set kind lift.", field="exercise")


def _identity(s, user_id: int, kind: str, data: dict, errors: list, warnings: list):
    """What a new goal is of: (exercise, measurement_kind, distance_km), each checked; the problems go
    into errors and an ignored field into warnings. user_id's live sets pick a lift for a plain word."""
    exercise = measurement_kind = distance = None
    present = lambda k: data.get(k) not in (None, "")  # noqa: E731
    if kind == "lift":
        by_name = {e.name: e for e in exercises(s, "lift", user_id)}
        if not present("exercise"):
            errors.append(rules.error("missing_field", "A lift goal needs an exercise.",
                                      "Give the exercise name as list_exercises gives it.", field="exercise"))
        else:
            # A name, an alias, a plural or "Name (Equipment)" is exact. A plain word takes the lift the person's
            # history points to among the candidates a lift goal takes, as log_lifts does (note (bp)).
            hit, word, candidates = rules.find_exercise(data["exercise"], list(by_name))
            asked = None  # pick_lift: two or more of the word's lifts that take a goal are logged
            if word:
                hit, asked = rules.goal_lift(data["exercise"], candidates,
                                             lifts.last_logged(s, user_id, list(candidates)))
            if asked:
                errors.append(asked)
            elif hit is None:
                errors.append(_wrong_kind(s, data["exercise"], "cardio", user_id)
                              or _at(rules.unknown_exercise(data["exercise"], list(by_name)), "exercise"))
            elif "reps" not in rules.measures_of(hit):  # a hold, a carry or a sled has no estimated max (R10)
                errors.append(rules.error("invalid_field", f"{hit} records {rules.records(hit)}: a lift goal needs a "
                                          "lift of weight and reps.", "Use a lift from list_exercises with kind lift.",
                                          field="exercise"))
            elif "weight" not in rules.measures_of(hit) or rules.takes_help(hit):
                # A band lift stores 0 kg and an assisted lift a minus weight: Epley gives no estimated max at 0 or
                # below, so such a goal would never move (exercise-list.md, note of 2026-11-20).
                how = "is logged with help" if rules.takes_help(hit) else "records reps, not weight"
                errors.append(rules.error("invalid_field", f"{hit} {how}: a lift goal needs a lift of weight and "
                                          "reps.", "Use a lift from list_exercises with kind lift, logged with a "
                                          "weight above 0.", field="exercise"))
            else:
                exercise = by_name[hit]
    elif kind == "cardio_best":
        exercise, err = cardio.match_cardio(s, data.get("exercise"), user_id)
        if err and err["error"] == "missing_field":
            err = {**err, "message": "A cardio_best goal needs an activity: " + err["message"], "field": "exercise"}
        elif err:
            err = _wrong_kind(s, data["exercise"], "lift", user_id) or _at(err, "exercise")
        errors += [err] if err else []
        sent_in, value, err = rules.one_of(data, "distance_km", "distance_mi")
        if err:
            errors.append(_at(err, "distance_km"))
        elif sent_in is None:
            errors.append(rules.error("missing_field", "A cardio_best goal needs distance_km.",
                                      f"Give distance_km, {rules.span(*DISTANCE_KM, 'km')}: the distance the time "
                                      "is for.", field="distance_km"))
        else:
            lo, hi = DISTANCE_KM
            distance, err = in_range(value, "distance_km", lo, hi,
                                     f"Give distance_km, {rules.span(lo, hi, 'km')}: the distance the time is for.",
                                     quantity="km")
            if err and sent_in == "distance_mi":
                errors.append(_at(rules.in_unit(err, "distance_mi", data["distance_mi"], DISTANCE_KM, "km",
                                                fix_tail=": the distance the time is for"), "distance_mi"))
            elif err:
                errors.append(_at(err, "distance_km"))
    elif present("exercise"):
        warnings.append(f"exercise '{rules.quote(data['exercise'])}' was ignored: only a lift or cardio_best goal "
                        "has an exercise.")
    if kind == "measurement":
        measurement_kind, err = _measurement_kind(data.get("measurement_kind"))
        errors += [err] if err else []
    elif present("measurement_kind"):
        warnings.append(f"measurement_kind '{rules.quote(data['measurement_kind'])}' was ignored: only a "
                        "measurement goal has one.")
    for field in ("distance_km", "distance_mi"):
        if kind != "cardio_best" and present(field):
            warnings.append(f"{field} '{rules.quote(data[field])}' was ignored: only a cardio_best goal has one.")
    return exercise, measurement_kind, distance


def _changes_identity(goal: Goal, data: dict) -> str | None:
    """The first of kind, exercise, measurement_kind and distance_km that an edit names differently:
    the field cannot_change_kind carries. None when the edit names none of them differently."""
    if data.get("kind") not in (None, "", goal.kind):
        return "kind"
    if data.get("exercise") and goal.exercise and rules.match_exercise(data["exercise"], [goal.exercise.name])[0] \
            is None:
        return "exercise"
    if data.get("measurement_kind") not in (None, "") and rules.match_kind(data["measurement_kind"])[0] \
            != goal.measurement_kind:
        return "measurement_kind"
    if _another_distance(goal, data.get("distance_km"), "km"):
        return "distance_km"
    if _another_distance(goal, data.get("distance_mi"), "mi"):
        return "distance_mi"
    return None


def _another_distance(goal: Goal, sent, unit: str) -> bool:
    """Whether a distance, turned and kept as set_goal does it (rules.keep, inputs.md D5), is another than the goal's."""
    if sent in (None, ""):
        return False
    km = rules.to_float(rules.converted(sent, rules.UNITS["distance_unit"][unit]))
    return km is None or goal.distance_km is None or rules.keep(km, 2) != goal.distance_km


def _no_start(g, units=None) -> dict:
    """missing_field for a new goal with nothing logged to start from, naming what to log or send. units: the
    call's, the unit start_value is read in."""
    weight = formatting.unit_word("weight", units)
    if g.kind == "lift":
        return rules.error("missing_field", f"There is no logged {g.exercise.name} to start this goal from.",
                           f"Log a session with {g.exercise.name} first, or give start_value: the "
                           f"person's current one-rep max in {weight}.", field="start_value")
    if g.kind == "bodyweight":
        return rules.error("missing_field", "There is no weigh-in to start this goal from.",
                           "Log a weigh-in first, or give start_value: today's body weight in "
                           f"{weight}.", field="start_value")
    if g.kind == "measurement":
        name = measurement_name(g.measurement_kind).lower()
        return rules.error("missing_field", f"There is no {name} measurement to start this goal from.",
                           f"Log one first, or give start_value: the person's {name} now, in "
                           f"{g.unit}.", field="start_value")
    distance = formatting.show(g.distance_km, "km")
    return rules.error("missing_field", f"There is no {g.exercise.name} session of {distance} or more to "
                       "start this goal from.",
                       f"Log one first, with its distance, or give start_value: the person's time for "
                       f"{distance} now, in minutes.", field="start_value")


def _start(g, loaded: dict, given, today: date, warnings: list,
           units=None) -> tuple[float | None, str | None, dict | None]:
    """Where a new goal starts, and where that number came from: the person's own numbers, or
    start_value when nothing is logged yet. units: the call's, the unit start_value is read and said in."""
    points = _points(g, loaded, today)
    current = _current(g.kind, points, loaded, today)
    if current is not None:
        source = _source(g, points, today)
        if given not in (None, ""):
            # A kg goal's start is said as its result field prints it (1 dp); any other kind as stored.
            logged = (formatting.show(current, ROUNDED[g.kind], units=units) if g.kind in ROUNDED
                      else said(current, g.unit))
            warnings.append(f"start_value was ignored: the goal starts from the logged {logged} ({source}).")
        return current, source, None
    if given in (None, ""):
        return None, None, _no_start(g, units)
    value, err = _value(given, "start_value", g.kind, g.measurement_kind, units, g.distance_km)
    return value, "the start_value given", err


def _wrong_way(kind: str, measurement_kind: str | None, direction: str, start: float, target: float,
               units=None, distance_km: float | None = None) -> dict | None:
    """None when the target lies the goal's way from the start. Otherwise an error whose fix names
    only targets the rules accept. units: the call's; in lb the bounds are moved inward (rules.inward). A cardio
    time's bounds are those of its distance (time_limits)."""
    if (direction == "up" and target > start) or (direction == "down" and target < start):
        return None
    lo, hi, *_ = _limits(kind, measurement_kind)
    if kind == "cardio_best" and distance_km:
        lo, hi = time_limits(distance_km)
    unit = unit_for(kind, measurement_kind)
    side = "above" if direction == "up" else "below"

    def bound(value: float) -> str:
        if not _lb(kind, units):
            return said(value, unit)
        inside = rules.inward((lo, hi), formatting.LB, "weight_target")
        return f"{inside[0] if value == lo else inside[1]} lb"

    message = (f"target_value {said(target, unit, units)} is not {side} the start of {said(start, unit, units)}, "
               f"and this goal points {direction}.")
    if (direction == "up" and start >= hi) or (direction == "down" and start <= lo):
        return rules.error("wrong_direction", message,
                           f"No target {side} {said(start, unit, units)} can be set: "
                           f"{bound(hi if direction == 'up' else lo)} "
                           f"is the {'most' if direction == 'up' else 'least'} {_what(kind, measurement_kind)} takes. "
                           "Mark this goal dropped, or set another goal.", field="target_value")
    shown = formatting.field(start, "weight_target" if kind in ROUNDED else "goal_target", units=units)
    span = (f"above {shown} and at most {bound(hi)}" if direction == "up"
            else f"below {shown} and at least {bound(lo)}")
    return rules.error("wrong_direction", message,
                       f"Give a target {span}. To aim the other way, mark this goal dropped and set a new one.",
                       field="target_value")


# ---------------------------------------------------------------- set_goal

# D37: the most open goals an account keeps. Every open goal is worked out on every read of get_goals and the Goals
# page: at 100, get_goals takes 0.06 s and the page 0.44 s. A cap named before any data; revisited from the count of
# too_many_goals in the call log.
GOALS_OPEN = 100


def too_many_goals() -> dict:
    """D37's refusal of a new goal, or a reopen, with GOALS_OPEN open already."""
    return rules.error("too_many_goals", f"{GOALS_OPEN} goals are open, the most an account keeps. Nothing was set.",
                       "Mark a goal hit or dropped (goal_id and status), then set this one.")


def _open_goals(s, user_id: int) -> int:
    Goal, Routine, Program = fitness_store.plans()
    return s.scalar(select(func.count()).select_from(Goal).where(Goal.user_id == user_id, Goal.status == "open"))


def set_goal(user_id: int, data: dict | None, by: str) -> dict:
    """Add a goal, or change one (goal_id). See the module notes.

    Returns {kind, id, goal, progress, warnings, links[, note]} or {error, message, fix}. progress is the
    goal's entry from goal_numbers (status "reached", "on track", "behind" or "not enough data"), or None for a goal
    that is not open. Every validation failure comes back at once.
    A refusal about one input carries field, that input's name (kind, exercise, measurement_kind,
    distance_km, target_value, target_date, start_value, text or status), so the Goals page places it
    by that. A refusal about the whole request (data, by, the account, the write limit, nothing to
    change) carries none, and so does not_found, which is get_entry's own. rules.combine puts the
    first problem's field at the top.
    """
    Goal, Routine, Program = fitness_store.plans()
    data, err = check_data(data)
    err = err or check_by(by)
    if err:
        return err
    with db.session_scope() as s:
        user = lock_user(s, user_id)
        if user is None:
            return no_account()
        limited = check_write_limit(s, user.id) or plan_not_allowed(s, user, by)
        if limited:
            return limited
        today = users.today_for(user)
        units = users.units_for(user)
        errors, warnings = [], []
        # A bare value from the web is kg: the goal form sends no weight_unit and its labels say kg (until U2).
        weight_unit, err = _weight_unit(data.get("weight_unit"), units if by == "claude" else formatting.KG_KM)
        errors += [err] if err else []
        said_in = formatting.Units(weight_unit or units.weight, units.distance)  # the call's: its values, refusals
        status = data.get("status") or None
        status_ok = status is None or (isinstance(status, str) and status in GOAL_STATUSES)
        if not status_ok:
            errors.append(rules.error("invalid_field",
                                      f"status '{rules.quote(status)}' is not one of {', '.join(GOAL_STATUSES)}.",
                                      "Use hit, dropped or open: hit is the person's own mark that a goal is "
                                      "done.", field="status"))
        text = None
        if data.get("text") is not None:  # left out: an edit keeps the text it has
            text, err = rules.text(data["text"], "text")
            errors += [_at(err, "text")] if err else []

        goal = None
        exercise = measurement_kind = distance = None
        renamed = None  # the identity field an edit names differently: kind, exercise, measurement or distance
        if data.get("goal_id") not in (None, ""):
            goal = owned(s, Goal, user.id, data["goal_id"])
            if goal is None:
                return not_found(KIND)  # get_entry's own: an unknown goal and another person's look the same
            stale = fitness_store.stale(goal, data.get("revision"))  # a switched goal's; never on the old store
            if stale:
                return stale
            kind, measurement_kind = goal.kind, goal.measurement_kind
            renamed = _changes_identity(goal, data)
            if renamed:
                errors.append(rules.error("cannot_change_kind",
                                          "A goal's kind, exercise, measurement kind and distance cannot change.",
                                          "Mark this goal dropped (goal_id and status dropped) and set a new one.",
                                          field=renamed))
            if data.get("start_value") not in (None, ""):
                warnings.append("start_value was ignored: a goal keeps the start it was set with.")
        else:
            given = data.get("kind") or None
            kind = given if isinstance(given, str) and given in KINDS_NOW else None
            if kind is None:
                errors.append(_kind_error(given))
            else:
                exercise, measurement_kind, distance = _identity(s, user.id, kind, data, errors, warnings)
            if status_ok and status not in (None, "open"):
                errors.append(rules.error("invalid_field", f"A new goal starts open; status '{status}' needs goal_id.",
                                          "Leave status out to set a goal, or give goal_id to close one.",
                                          field="status"))

        # A value can be checked once its range is known: the kind, and for a measurement, which one.
        ranged = kind in KINDS_NOW and (kind != "measurement" or measurement_kind is not None)
        target = target_date = None
        if data.get("target_value") not in (None, "") and ranged:
            target, err = _value(data["target_value"], "target_value", kind, measurement_kind, said_in,
                                 goal.distance_km if goal is not None else distance)
            errors += [err] if err else []
        if data.get("target_date") not in (None, ""):
            target_date, err = _future_date(data["target_date"], today)
            errors += [err] if err else []
        if goal is None and kind in KINDS_NOW:
            for field, value in (("target_value", target), ("target_date", target_date)):
                if value is None and data.get(field) in (None, ""):
                    how = (" (YYYY-MM-DD, after today)." if field == "target_date"
                           else " in minutes for the distance." if kind == "cardio_best"
                           else " in lb." if _lb(kind, said_in)
                           else f" in {unit_for(kind, measurement_kind)}." if ranged else ".")
                    errors.append(rules.error("missing_field", f"A {kind} goal needs {field}.", f"Give {field}{how}",
                                              field=field))
        # cannot_change_kind already says what to do; "nothing to change" beside it would contradict it.
        # On what was sent, not on what passed: a refused target_value is its own refusal alone.
        if goal is not None and not renamed and status is None and data.get("target_value") in (None, "") \
                and data.get("target_date") in (None, "") and data.get("text") is None:
            errors.append(rules.error("nothing_to_change", "Nothing to change on this goal.",
                                      "Give status (hit, dropped or open), target_value, target_date or text."))
        if errors:
            return rules.combine(errors)

        if goal is None:
            goal = Goal(user_id=user.id, kind=kind, exercise_id=exercise.id if exercise else None,
                        measurement_kind=measurement_kind, distance_km=distance,
                        unit=unit_for(kind, measurement_kind), start_date=today, target_value=target,
                        target_date=target_date, status="open", text=text or "")
            goal.exercise = exercise
            loaded = load_numbers(s, user.id, today, [goal])
            start, source, err = _start(goal, loaded, data.get("start_value"), today, warnings, said_in)
            if err:
                return err
            if kind == "lift":
                direction = "up"
            elif kind == "cardio_best":
                direction = "down"
            elif target == start:
                return rules.error("target_is_start", f"target_value {said(target, goal.unit, said_in)} is the "
                                   f"start itself ({source}).",
                                   f"Give a target above or below {said(start, goal.unit, said_in)}.",
                                   field="target_value")
            else:
                direction = "down" if target < start else "up"
            err = _wrong_way(kind, measurement_kind, direction, start, target, said_in, distance)
            if err:
                return err
            same = select(Goal).where(Goal.user_id == user.id, Goal.status == "open", Goal.kind == kind)
            for column, value in ((Goal.exercise_id, goal.exercise_id), (Goal.measurement_kind, measurement_kind),
                                  (Goal.distance_km, distance)):
                same = same.where(column == value if value is not None else column.is_(None))
            same = list(s.scalars(same.order_by(Goal.id).options(selectinload(Goal.exercise))))
            since = db.utcnow() - timedelta(minutes=DUPLICATE_MINUTES)
            new = (target, target_date, text or "", start)  # with what it is of, what makes it the same goal
            first = next((g for g in same if g.created_at >= since
                          and (g.target_value, g.target_date, g.text, g.start_value) == new), None)
            if first is not None:  # the same goal as one set a moment ago: the guard the logs have
                goal = first
                warnings.append(f"This goal was already set in the last {DUPLICATE_MINUTES} minutes, so it was not "
                                "set twice: this is the first one.")
                calllog.note("goal", "duplicate")  # the result has no duplicate field, so the call's row says it
            else:
                if _open_goals(s, user.id) >= GOALS_OPEN:  # D37: a new goal past the cap
                    return too_many_goals()
                goal.start_value, goal.direction = start, direction
                s.add(goal)
                s.flush()
                for g in same:
                    warnings.append(f"There is already an open goal {_text(g, units)} (id {g.id}). Both are kept; "
                                    f"if the new one replaces it, mark goal {g.id} dropped.")
        else:
            loaded = load_numbers(s, user.id, today, [goal])
            if target is not None:
                err = _wrong_way(goal.kind, goal.measurement_kind, goal.direction, goal.start_value, target, said_in,
                                 goal.distance_km)
                if err:
                    return err
            if status == "open" and goal.status != "open" and _open_goals(s, user.id) >= GOALS_OPEN:
                return too_many_goals()  # D37: a reopen past the cap
            if status == "open" and goal.status != "open" and target_date is None and goal.target_date \
                    and goal.target_date <= today:
                warnings.append(f"Reopened, but its target date {goal.target_date.isoformat()} has passed: "
                                "give a new target_date, or the projection has nothing to aim at.")
            values = {"target_value": target if target is not None else goal.target_value,
                      "target_date": target_date or goal.target_date,
                      "text": text if text is not None else goal.text}
            if status is not None and status != goal.status:
                values.update(closed_at=None if status == "open" else db.utcnow(), status=status)
            before = fitness_store.plan_facts(goal)  # {} on the old store, which keeps no version and no change
            if before and any(getattr(goal, column) != value for column, value in values.items()):
                keep_version(s, goal, by)  # the goal as it stands; a save that changes nothing keeps none
            for column, value in values.items():
                setattr(goal, column, value)
            s.flush()
            fitness_store.note_changes(s, goal, today, before)

        progress = next(iter(rounded_numbers(goal_numbers([goal], loaded, today, units=units))), None)
        out = {"kind": KIND, "id": goal.id, "goal": goal_dict(goal), "progress": progress, "warnings": warnings,
               "links": {"goals": links.page("goals")}}
        if goal.status != "open":
            out["note"] = f"This goal is {goal.status}: it no longer shows in progress."
        lb_sent = goal.kind in ROUNDED and weight_unit == "lb" and sent(data.get("weight_unit"))  # a weight goal's
        return with_units_note(out, user, lb_sent, sent(data.get("distance_mi")))


# ---------------------------------------------------------------- get_goals

def _closed(g: Goal, units=None) -> dict:
    return {"goal_id": g.id, "label": label(g, units) if g.target_value is not None else g.kind, "kind": g.kind,
            "status": g.status, "closed_at": g.closed_at.isoformat() if g.closed_at else None,
            "target_value": g.target_value, "target_date": g.target_date.isoformat() if g.target_date else None,
            **revision_of(g)}


def _summary(numbers: list[dict], closed: list[dict], today: date) -> str:
    """'2 open goals: Body weight 77 kg by Tue 5 Jan 2027, on track. Back Squat 120 kg by Tue 2 Feb 2027,
    behind. 1 closed.' One sentence a goal."""
    if not numbers:
        text = "No open goals."
    else:
        word = "goal" if len(numbers) == 1 else "goals"
        text = f"{formatting.show(len(numbers), 'count')} open {word}: " + " ".join(
            f"{n['label']} by {formatting.day(n['target_date'], today)}, {n['status']}." for n in numbers)
    if closed:
        text += f" {formatting.show(len(closed), 'count')} closed."
    return text


def _share(g: dict) -> Fraction | None:
    """How much of the way from its start to its target a goal has come, unrounded; None without a figure of each, or
    with nothing between them. The way a goal points is in the signs, so one that counts down, or a time, is the same."""
    start, now, target = (None if g[k] is None else Fraction(str(g[k])) for k in ("start_value", "latest", "target_value"))
    if None in (start, now, target) or target == start:
        return None
    return (now - start) / (target - start)


def by_nearness(numbers: list[dict]) -> list[dict]:
    """Open goals, the one nearest to being reached first (K13): the largest share, and on a tie the earlier target
    date, then the lower id; then those with no share; then those reached. numbers: goal_numbers', unrounded. The
    share is for the order alone and is never shown."""
    def place(g):
        share = _share(g)
        return g["status"] == "reached", share is None, -(share or 0), g["target_date"] or "9999", g["goal_id"]
    return sorted(numbers, key=place)


def nearest(numbers: list[dict]) -> dict | None:
    """{goal_id, line} of the open goal nearest to being reached, or None with no goal. line: said_line's."""
    first = next(iter(by_nearness(numbers)), None)
    return None if first is None else {"goal_id": first["goal_id"], "line": said_line(first)}


def said_line(g: dict) -> str:
    """A goal's own line: its plan_line, or with none, its label and status."""
    return g["plan_line"] or f"{g['label']}: {g['status']}."


def open_numbers(s, user, today: date, *, charts: bool = False) -> list[dict]:
    """Every open goal's numbers, unrounded, by id, for an answer that several sources make: goal_numbers', with the
    lift history read once for them all (lifts.once). rounded_numbers of these is get_goals' goals."""
    Goal, _, _ = fitness_store.plans()
    rows = list(s.scalars(select(Goal).where(Goal.user_id == user.id, Goal.status == "open").order_by(Goal.id)
                          .options(selectinload(Goal.exercise))))
    history = lifts.once(s, user.id, today) if any(g.kind == "lift" for g in rows) else None
    return goal_numbers(rows, load_numbers(s, user.id, today, rows, history), today, charts, users.units_for(user))


# ---------------------------------------------------------------- the goals as they stood on an earlier day

def as_they_stood(s, user, day: date, *, today: date, history: dict) -> tuple[list[dict], list[dict]]:
    """(open, closed) at the end of day, a day before today: goal_numbers with charts of the goals open then, unrounded,
    by id, and {goal_id, label, status, closed_on} of those closed by then, closed_on None where no change says the day.

    The rows are cut here, once, and every rule after that is the one of today. A goal set after day is in neither. A
    target, a date and a status changed since are put back from plan_change, the newest change first. An own exercise
    renamed since has the name it had, from the versions kept of it (the newest VERSIONS_KEPT of VERSION_DAYS: an older
    name is not known, and its name now stands). history: lifts.history up to day. Every entry dated after day is left
    out; one that was corrected since is read as it is now. The switched store alone holds the changes."""
    Goal, _, _ = fitness_store.plans()
    rows = list(s.scalars(select(Goal).where(Goal.user_id == user.id, Goal.start_date <= day).order_by(Goal.id)
                          .options(selectinload(Goal.exercise))))
    Change = fitness_store.PlanChange
    since: dict[int, list] = {}
    for change in s.scalars(select(Change).where(Change.user_id == user.id, Change.kind == "goal").order_by(Change.id.desc())):
        since.setdefault(change.entry_id, []).append(change)
    stood, names = [_stood(g, since.get(g.id, []), day, user) for g in rows], names_on(s, user, day)
    open_goals = [g for g in stood if g.status == "open"]
    loaded = load_numbers(s, user.id, today, open_goals, history)
    loaded["weigh_ins"] = [b for b in loaded["weigh_ins"] if b.date <= day]
    for held in (loaded["measurements"], loaded["cardio"]):
        for key in held:
            held[key] = [row for row in held[key] if row.date <= day]
    units = users.units_for(user)
    return (goal_numbers(open_goals, loaded, day, True, units, asked=today, names=names),
            [{"goal_id": g.id, "label": g.kind if g.target_value is None else label(g, units, names), "status": g.status,
              "closed_on": g.closed_on} for g in stood if g.status != "open"])


def ids(s, user) -> set[str]:
    """The id of every goal of the person's, open or closed, as a link writes it."""
    Goal, _, _ = fitness_store.plans()
    return {str(n) for n in s.scalars(select(Goal.id).where(Goal.user_id == user.id))}


def _stood(g, changes: list, day: date, user) -> SimpleNamespace:
    """A goal's row as it was at the end of day. changes: its own, the newest first."""
    held = {column.key: getattr(g, column.key) for column in g.__table__.columns}
    for change in changes:
        if change.on_date <= day:
            continue
        if change.field == "status":
            held["status"] = change.old
        elif change.field == "target_value":
            held["target_value"] = None if change.old is None else float(change.old)
        elif change.field == "target_date":
            held["target_date"] = None if change.old is None else date.fromisoformat(change.old)
    closed = next((c.on_date for c in changes if c.field == "status" and c.on_date <= day), None)
    if closed is None and held["status"] != "open" and g.status == held["status"] and g.closed_at:
        closed = _day_of(g.closed_at, user)
    return SimpleNamespace(**held, exercise=g.exercise, closed_on=closed if held["status"] != "open" else None)


def names_on(s, user, day: date) -> dict[int, str]:
    """{exercise id: its name on day} for the person's own exercises renamed since."""
    Kept = fitness_store.Revision
    return {kept.entry_id: json.loads(kept.before)["name"] for kept in s.scalars(
        select(Kept).where(Kept.user_id == user.id, Kept.kind == "exercise").order_by(Kept.id.desc()))
        if _day_of(kept.created_at, user) > day}


def _day_of(moment, user) -> date:
    """The person's own day of a stored time."""
    return formatting._moment(moment).astimezone(formatting._zone(user.time_zone)).date()



def get_goals(user_id: int, include_closed=False, *, today: date | None = None, session=None) -> dict:
    """Every open goal and where it stands; the closed ones too with include_closed.

    Returns {today, goals [goal numbers, by id], closed [{goal_id, label, kind, status, closed_at,
    target_value, target_date}] (empty unless include_closed), how, summary,
    links {goals}} or {error, message, fix}. A read: no lock, no write limit. today and session: an answer's own one
    day and one open session, when several sources make it."""
    Goal, Routine, Program = fitness_store.plans()
    with (db.new_session() if session is None else nullcontext(session)) as s:
        user = s.get(User, user_id)
        if user is None:
            return no_account()
        today = today or users.today_for(user)
        units = users.units_for(user)
        wanted = truthy(include_closed)
        query = select(Goal).where(Goal.user_id == user.id).order_by(Goal.id).options(selectinload(Goal.exercise))
        rows = list(s.scalars(query if wanted else query.where(Goal.status == "open")))
        open_goals = [g for g in rows if g.status == "open"]
        loaded = load_numbers(s, user.id, today, open_goals)
        numbers = rounded_numbers(goal_numbers(open_goals, loaded, today, units=units))
        closed = [_closed(g, units) for g in rows if g.status != "open"] if wanted else []
        return {"today": today.isoformat(), "goals": numbers, "closed": closed, "how": GOALS_HOW,
                "summary": _summary(numbers, closed, today), "links": {"goals": links.page("goals")}}


# ---------------------------------------------------------------- goal_charts, the Goals page's read

def goal_charts(user_id: int, units=None) -> dict:
    """Every open goal's numbers, unrounded, each with path, now_basis and line_ended: the Goals page's
    chart and plan-line statement. Web only: no MCP function returns it, and the series never reach a
    result. units: the person's, for label and plan_line, as get_goals words them; None is kg and km.

    Returns {today, goals [goal numbers + path {plan [{date, value}], actual [{date, value}], breaks [the last day before
    each break in all its points (day_rules.breaks)]},
    now_basis, line_ended], closed [get_goals' closed goals, as include_closed gives them]} or {error, message, fix}:
    the Goals page's one read (hardening D6), so the page works a lift history out once. Read through
    load_numbers and goal_numbers, as get_goals is, so the two never disagree: rounded_numbers of these
    goals, without path, now_basis and line_ended, is get_goals' goals, but for a lift goal's actual_per_week in
    lb, which is the pace before its 2 dp (goal_numbers). A read: no lock, no write limit."""
    Goal, Routine, Program = fitness_store.plans()
    with db.new_session() as s:
        user = s.get(User, user_id)
        if user is None:
            return no_account()
        today = users.today_for(user)
        rows = list(s.scalars(select(Goal).where(Goal.user_id == user.id).order_by(Goal.id)
                              .options(selectinload(Goal.exercise))))
        open_goals = [g for g in rows if g.status == "open"]
        loaded = load_numbers(s, user.id, today, open_goals)
        return {"today": today.isoformat(), "goals": goal_numbers(open_goals, loaded, today, charts=True,
                                                                   units=units),
                "closed": [_closed(g, units) for g in rows if g.status != "open"]}
