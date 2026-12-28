"""Every number Spotter works out. Pure functions on plain values: no database, no clock.

"today" is always passed in by the caller (from users.today_for). Dates are datetime.date values.

Dates after today. A write never accepts one, but a change of time zone can leave an entry dated
after the person's new today. Such an entry is their most recent one, so nothing here drops it:
there is no upper bound on dates, and for any "how long ago" or any window ending today, a date
after today counts as today (on_or_before). See on_or_before for the one ordering rule.

Strength
  epley(weight_kg, reps) -> float | None
      Estimated one-rep max: the weight for 1 rep, or weight x (1 + reps / 30) for 2 to 10 reps.
      Rounded to 2 dp. None for reps outside 1 to 10 or weight <= 0.
  session_best(sets: [(weight_kg, reps)]) -> float | None
      The highest estimated max among one session's sets of one lift.
  prs(prior_sets, session_sets, kind="standard") -> [{"kind", "value", "previous"}]
      New bests for one lift against every earlier set of it. [] when there is no earlier set. standard:
      estimated_max and weight; help: least_help or reps; band: reps; hold: time; carry: carry (other_bests).
  set_volume(weight_kg, reps, pair=False, one_side=False) -> float | None
      weight x reps, x 2 for a pair, x 2 for one side at a time; None with no reps; 0 at 0 kg or below.
  recent_best(points: [(date, value)], today, days=28, lower_is_better=False) -> float | None
      A lift's current estimated max: the best session in the last 28 days, else the latest session.
      lower_is_better: the lowest instead (a cardio time for a distance).
  window_best(points, end, today, days=28) -> float | None
      The best value in the 28 days ending `end`; None with none, no fallback.
  windows(first, last, logged_first) -> ((date, date), (date, date)) | None
      The two stretches a period compares, (earlier, last): never overlapping. first None: the whole record.
  best_held(points, today) -> {"date", "value", "sessions_since", "days_since"} | None
      The session holding the best: the first to reach the highest value; a tie does not take it.
  how_moved(points, today) -> dict | None
      How one measure has moved: best_held, the 28-day best now, 12 weeks and a year ago, the changes, and the
      sessions in the last 12 weeks against the 12 before.

Cardio
  cardio_kcal(met, weight_kg, minutes) -> int      MET x 3.5 x kg / 200 x minutes, whole kcal
  pace(distance_km, minutes) -> str | None         minutes per km as "m:ss"
  speed(distance_km, minutes) -> float | None      km/h, 2 dp

Trends
  projection(points: [(date, value)], today, goal_target=None, goal_date=None, lower_is_better=False,
             current=None)
      -> {"slope_per_week", "projected", "projected_date", "status", "points_used", "latest", "weeks_left",
          "needed_per_week"} | None
      status: "reached", "on track" or "behind". current replaces the last point as "where the person is now".
      projected_date: the day the line reaches the target (ISO), or None.
  line(points) -> (x0, slope per day, intercept, values) | None   the least-squares line; app.finish draws its pace with it
  projected_date(...) -> date | None              the day a fitted line reaches a target
  projection_gap(points, today) -> str | None     why there is no line, in words
  reached(value, target, lower_is_better), weeks_left(goal_date, today),
  needed_per_week(current, target, goal_date, today, lower_is_better)
  bodyweight_average(weigh_ins: [(date, kg)], end, days=7) -> float | None
  bodyweight_now(weigh_ins: [(date, kg)], today) -> float | None
      The 7-day average ending today, else the latest weigh-in.
  bodyweight_trend(weigh_ins: [(date, kg)], today) -> dict | None

Workouts a week
  week_start(d) -> date                           the Monday of d's Monday-to-Sunday week
  workout_weeks(dates: [date], today) -> {"run", "since", "trained", "of"}
      The weeks in a row with a workout, a single empty week forgiven, the open empty current week skipped, the
      Monday of the run's oldest trained week, and the weeks with a workout of the last 12.

Goals and the plan line
  goal_now(way, points, today) -> float | None
      Where the person is now on a goal, by one of the 4 ways of NOWS: the one measure a goal starts from, its
      latest, and its plan line's now.
  goal_now_series(way, points, today, since, on=None) -> [(date, value)]
      goal_now as it stood on each date that has a point, from since on, oldest first; on: of these dates instead.
  goal_path(start_date, start_value, target_date, target_value, actual, today, lower_is_better, quantity,
            *, now=None) -> {plan, actual, should_be_today, ahead_by, days_ahead, ended, vs_plan}
      The straight line from the start to the target, and where now sits against it.

Smoothed weight and what it says
  ewma(points: [(date, kg)], today, alpha=0.1) -> [(date, smoothed)]
      The exponentially weighted moving average over the weigh-ins in the one order, 2 dp.
  trend_rate(smoothed: [(date, smoothed)], today) -> {"per_week", "from", "to", "days"} | None
  trend_rate_gap(smoothed, today) -> str | None   why there is no rate, in words
  maintenance(intake_by_day: [(date, kcal)], weigh_ins: [(date, kg)], today) -> dict | None
      Intake average less the weight change in kcal, over the 21 days ending today.
  maintenance_gap(intake_by_day, weigh_ins, today) -> str | None   why there is no estimate, in words
"""

import math
from collections.abc import Callable, Iterable
from datetime import date, timedelta
from decimal import Context, Decimal, localcontext
from functools import partial

from app import formatting

EPLEY_MAX_REPS = 10
RECENT_BEST_DAYS = 28
# How a lift has moved (contract plateau-read.md, decision 7): its best of the 28 days ending today against the 28
# days ending 12 weeks and a year before. Two reporting horizons, where a person reads a change; they decide nothing.
# 364 days is 52 weeks, so both ends fall on the same weekday.
TWELVE_WEEKS_DAYS = 84
A_YEAR_DAYS = 364
PROJECTION_DAYS = 42
PROJECTION_MIN_POINTS = 4
BODYWEIGHT_AVG_DAYS = 7
BODYWEIGHT_COMPARE_DAYS = 28
EWMA_ALPHA = 0.1
RATE_LATEST_DAYS = 7            # the rate's latest weigh-in: dated in the 7 days ending today
RATE_REFERENCE_DAYS = (14, 42)  # its reference: the last weigh-in dated 14 to 42 days before today
MAINTENANCE_DAYS = 21
MAINTENANCE_MIN_LOGGED = 14
KCAL_PER_KG = 7700
PROJECTED_MAX_DAYS = 2 * 365    # a projected date further out than this is not information
# The workout streak (contract workout-streak.md, S4): a single empty Monday-to-Sunday week inside a run neither counts
# nor ends it, two in a row end it. A cap, set before any real logs from a trial on made-up years (once-a-week people
# reset 8 times a year with no grace, 2 with this one), to be revisited from real logs.
STREAK_GRACE_WEEKS = 1
STREAK_SHARE_WEEKS = 12         # the share beside the run: the weeks with a workout of the last 12 (S5)


def on_or_before(d: date, today: date) -> date:
    """An entry's effective date: its own date, or today when it is later. Windows and ages use it.

    The ordering rule. Entries are ordered by effective date: the entry's own date, or today when
    it is later. Within one effective date, by the order they were logged (id). "Latest",
    "previous", "prior" and "newest first" all mean this order. Real dates are still what is shown.

    The readers (app.services) put rows in this order; the functions here take (date, value)
    points in the caller's order and re-sort them only by effective date, stably (in_order), so
    the caller's order decides ties.

    Known and accepted: the next day, a later-dated entry is back at its real date, so two entries
    logged on the same evening can swap places. No value changes; only which session is credited
    first with a new best.
    """
    return min(d, today)


def order_key(d: date, entry_id: int, today: date) -> tuple[date, int]:
    """The sort key of the one order, for a stored entry: (effective date, id)."""
    return on_or_before(d, today), entry_id


def in_order(points: list[tuple[date, float]], today: date) -> list[tuple[date, float]]:
    """The points in the one order: stably by effective date, so ties keep the caller's order.
    Points with no date or value are left out. Each keeps its real date."""
    return sorted(((d, v) for d, v in points if d is not None and v is not None),
                  key=lambda p: on_or_before(p[0], today))


# ---------------------------------------------------------------- strength

def epley(weight_kg: float, reps: int) -> float | None:
    """Estimated one-rep max: the weight for 1 rep, or weight x (1 + reps / 30) for 2 to 10 reps.

    None for reps outside 1 to 10 (Epley is unreliable above 10) or weight <= 0.
    Rounded so that comparisons between sessions are exact.
    """
    if weight_kg is None or reps is None:
        return None
    if weight_kg <= 0 or reps < 1 or reps > EPLEY_MAX_REPS:
        return None
    if reps == 1:
        return round(weight_kg, 2)
    return round(weight_kg * (1 + reps / 30), 2)


def session_best(sets: list[tuple[float, int]]) -> float | None:
    """Highest Epley estimate among one session's sets for one lift. None if no set qualifies. A set is (weight,
    reps), or (weight, reps, time_s, distance_m): the first two are read."""
    values = [e for e in (epley(x[0], x[1]) for x in sets) if e is not None]
    return max(values) if values else None


def recent_best(points: list[tuple[date, float]], today: date, days: int = RECENT_BEST_DAYS,
                lower_is_better: bool = False) -> float | None:
    """A lift's current estimated max: the best session estimated max in the `days` days ending
    today (today-27 .. today by default). When no session is that recent, the latest session's
    value. None with no points. A point after today counts as today.
    lower_is_better: the best is the lowest (a cardio time for a distance).

    One light session does not pull it down, and a best from months ago does not hold it up."""
    pts = in_order(points, today)
    if not pts:
        return None
    start = today - timedelta(days=days - 1)
    recent = [v for d, v in pts if on_or_before(d, today) >= start]
    if not recent:
        return pts[-1][1]
    return min(recent) if lower_is_better else max(recent)


def window_best(points: list[tuple[date, float]], end: date, today: date,
                days: int = RECENT_BEST_DAYS) -> float | None:
    """The best value among the points whose effective date is in the `days` days ending `end` (end-27 .. end by
    default). None with none: unlike recent_best, no fallback to the latest. A point after today counts as today."""
    start = end - timedelta(days=days - 1)
    held = [v for d, v in in_order(points, today) if start <= on_or_before(d, today) <= end]
    return max(held) if held else None


def windows(first: date | None, last: date,
            logged_first: date) -> tuple[tuple[date, date], tuple[date, date]] | None:
    """The two stretches of days a period from first to last compares, (earlier, last), each its first and last day.
    They never share a day.

    last: the RECENT_BEST_DAYS days up to the period's last day. earlier: as many that end the day before the period
    begins. A shorter period takes windows of its own length. So for TWELVE_WEEKS_DAYS and A_YEAR_DAYS they are the
    windows how_moved reads.

    first None is the whole record, from logged_first: nothing comes before it, so its own first days are compared with
    its last. A record too short for two whole windows is cut in half, the odd day to the later half. None when it is
    one day."""
    if first is None:
        days = (last - logged_first).days + 1
        if days < 2:
            return None
        early = min(RECENT_BEST_DAYS, days // 2)
        late = min(RECENT_BEST_DAYS, days - early)
        return ((logged_first, logged_first + timedelta(days=early - 1)), (last - timedelta(days=late - 1), last))
    days = min(RECENT_BEST_DAYS, (last - first).days + 1)
    if days < 1:
        raise ValueError("A period ends on or after its first day.")
    return ((first - timedelta(days=days), first - timedelta(days=1)), (last - timedelta(days=days - 1), last))


def best_held(points: list[tuple[date, float]], today: date) -> dict | None:
    """The session holding the best, in the one order: the latest whose value is above every earlier one's, so the
    first holds it until beaten and a tie does not take it. {date (its real date, ISO), value, sessions_since (the
    points after it), days_since (today less its effective date)}. None with no points."""
    pts = in_order(points, today)
    if not pts:
        return None
    at = 0
    for i, (_, v) in enumerate(pts):
        if v > pts[at][1]:
            at = i
    d, v = pts[at]
    return {"date": d.isoformat(), "value": v, "sessions_since": len(pts) - 1 - at,
            "days_since": (today - on_or_before(d, today)).days}


def _change(now: float | None, then: float | None) -> tuple[float | None, float | None]:
    """now less then at 2 dp, as bodyweight_trend's and _weight_change's are, and that as a percent of then, divided in
    Decimal from the 2 dp change: no float noise, so an exact half stays a half for formatting's ROUND_HALF_UP
    (+120.25 kg is +120.3, +57.5% is +58%). (None, None) when either is None; no percent of 0."""
    if now is None or then is None:
        return None, None
    change = round(now - then, 2) + 0.0
    if not then:
        return change, None
    with localcontext(Context(prec=28)):
        pct = Decimal(repr(change)) * 100 / Decimal(repr(then))
    return change, float(pct) + 0.0


def how_moved(points: list[tuple[date, float]], today: date) -> dict | None:
    """How one measure of a lift has moved (contract plateau-read.md): a series of one number a session, higher
    better. Unrounded, but each change at 2 dp and its percent from that (_change). None with no points.
      best                      best_held
      now                       window_best ending today
      twelve_weeks_ago          window_best ending TWELVE_WEEKS_DAYS before today
      a_year_ago                window_best ending A_YEAR_DAYS before today
      change_12_weeks(_pct), change_1_year(_pct)   now less each, and as a percent of it; None when either is None
      sessions_last_12_weeks    points in the TWELVE_WEEKS_DAYS days ending today
      sessions_12_weeks_before  points in the TWELVE_WEEKS_DAYS days before those; None when the first point is later
                                than that window's first day, so a short history never reads as 0
    Every window by effective date (on_or_before)."""
    pts = in_order(points, today)
    if not pts:
        return None
    now = window_best(pts, today, today)
    twelve = window_best(pts, today - timedelta(days=TWELVE_WEEKS_DAYS), today)
    year = window_best(pts, today - timedelta(days=A_YEAR_DAYS), today)
    change_12, pct_12 = _change(now, twelve)
    change_1, pct_1 = _change(now, year)
    aged = [on_or_before(d, today) for d, _ in pts]
    recent_start = today - timedelta(days=TWELVE_WEEKS_DAYS - 1)
    before_start = recent_start - timedelta(days=TWELVE_WEEKS_DAYS)
    return {"best": best_held(pts, today), "now": now,
            "twelve_weeks_ago": twelve, "change_12_weeks": change_12, "change_12_weeks_pct": pct_12,
            "a_year_ago": year, "change_1_year": change_1, "change_1_year_pct": pct_1,
            "sessions_last_12_weeks": sum(1 for d in aged if d >= recent_start),
            "sessions_12_weeks_before": (None if aged[0] > before_start
                                         else sum(1 for d in aged if before_start <= d < recent_start))}


# ---------------------------------------------------------------- workouts a week

def week_start(d: date) -> date:
    """The Monday of d's Monday-to-Sunday week."""
    return d - timedelta(days=d.weekday())


def workout_weeks(dates: list[date], today: date) -> dict:
    """The workout streak (contract workout-streak.md, S2 to S5, decision 9), from the dates of the person's workouts.

    Each date counts at its effective date (on_or_before) and a Monday-to-Sunday week is trained when it holds one.
      run      Walking back from the current week: the current week while it holds no workout is skipped, so an open
               week never ends a run and never uses the grace. A trained week adds 1. An empty week is forgiven while
               it is one of at most STREAK_GRACE_WEEKS empty weeks in a row since the last trained one: it neither
               counts nor ends the run. One more empty week in a row ends it, and so does the first workout's week.
      since    The Monday of the run's oldest trained week. None when run is 0.
      trained  The trained weeks of the window: the STREAK_SHARE_WEEKS weeks ending with the current week once it
               holds a workout, else the STREAK_SHARE_WEEKS closed weeks before it, starting no earlier than the
               first workout's week.
      of       The weeks in that window: STREAK_SHARE_WEEKS, or fewer with less history. 0 with no workouts.
    Dates as datetime.date; None is left out."""
    weeks = {week_start(on_or_before(d, today)) for d in dates if d is not None}
    if not weeks:
        return {"run": 0, "since": None, "trained": 0, "of": 0}
    week = timedelta(days=7)
    first, current = min(weeks), week_start(today)
    end = current if current in weeks else current - week
    run, since, empty, at = 0, None, 0, end
    while at >= first:
        if at in weeks:
            run, since, empty = run + 1, at, 0
        else:
            empty += 1
            if empty > STREAK_GRACE_WEEKS:
                break
        at -= week
    start = max(first, end - week * (STREAK_SHARE_WEEKS - 1))
    return {"run": run, "since": since, "trained": sum(1 for w in weeks if start <= w <= end),
            "of": (end - start).days // 7 + 1}


def max_weight(sets: list[tuple[float, int]]) -> float | None:
    """The heaviest weight lifted for at least one rep. None if there is none above 0. A set is (weight, reps), or
    (weight, reps, time_s, distance_m)."""
    weights = [x[0] for x in sets if x[0] is not None and x[0] > 0 and x[1] is not None and x[1] >= 1]
    return max(weights) if weights else None


def set_volume(weight_kg: float | None, reps: int | None, pair: bool = False, one_side: bool = False) -> float | None:
    """One set's volume (contract exercise-list.md, "Load types and sides"): weight x reps, x 2 for a pair of
    weights (one a hand), x 2 for one side at a time. They stack: 20 kg dumbbells for 10 a leg on a Bulgarian split
    squat are 20 x 2 x 10 x 2 = 800 kg. None for a set with no reps (a hold, a carry, a sled). 0 at 0 kg or below:
    bodyweight work, help and a band count 0."""
    if weight_kg is None or reps is None:
        return None
    if weight_kg <= 0:
        return 0
    return weight_kg * reps * (2 if pair else 1) * (2 if one_side else 1)


# The bests a lift takes (contract exercise-list.md, "Bests"): standard is the estimated max and the heaviest weight.
BEST_KINDS = ("standard", "help", "band", "hold", "carry")


def prs(prior_sets: list[tuple], session_sets: list[tuple], kind: str = "standard") -> list[dict]:
    """New bests set by this session for ONE lift, against every earlier set of that lift.

    standard, two kinds, each strictly greater than the earlier best:
      "estimated_max": the session's best Epley (1 to 10 rep sets only) above the best earlier Epley.
      "weight": the heaviest weight this session (any reps) above the heaviest earlier weight.
    The other kinds (help, band, hold, carry) are other_bests', on sets of (weight, reps, time_s, distance_m).
    Each kind needs a baseline, so a lift's first session never reports a new best.
    Returns [{"kind", "value", "previous"}], [] if none.
    """
    if not prior_sets:
        return []
    if kind != "standard":
        return other_bests(kind, prior_sets, session_sets)
    return new_bests(session_best(prior_sets), max_weight(prior_sets), session_best(session_sets),
                     max_weight(session_sets))


def _most(values) -> float | None:
    held = [v for v in values if v is not None]
    return max(held) if held else None


def other_bests(kind: str, prior_sets: list[tuple], session_sets: list[tuple]) -> list[dict]:
    """A session's bests of a lift that takes no estimated max, against every earlier set of it (contract
    exercise-list.md, "Bests"; the notes from the build of C4e). Sets are (weight, reps, time_s, distance_m). Each best
    is strictly above the earlier set it is compared with, so it always has a previous.
      help (Assisted Pull-Up, Assisted Dip): one best a session. "least_help", the weight, when it is above every
            earlier set's: -20 kg beats -30 kg. Else, at the best weight held so far, "reps": more reps than any
            earlier set at it, with weight_kg, that help.
      band: "reps", more reps than any earlier set.
      hold: "time", one best for each weight the session holds: its longest time there, above the longest earlier
            time at the same or a heavier weight, or with none that heavy, above every earlier time. weight_kg is
            the set's weight, previous_weight_kg the earlier set's (the same weight first on a tie, then the
            heaviest).
      carry (a carry or a sled): "carry", one best for each distance: its heaviest weight there, above the heaviest
            earlier weight at the same or a longer distance, or with none that long, above every earlier weight.
            distance_m and previous_distance_m, as for a hold.
    In order of weight or distance. [] for any other kind."""
    if not prior_sets or not session_sets:
        return []
    if kind == "help":
        was, now = _most(x[0] for x in prior_sets), _most(x[0] for x in session_sets)
        if was is None or now is None or now < was:
            return []
        if now > was:
            return [{"kind": "least_help", "value": now, "previous": was}]
        was_reps = _most(x[1] for x in prior_sets if x[0] == was)
        now_reps = _most(x[1] for x in session_sets if x[0] == now)
        if was_reps is not None and now_reps is not None and now_reps > was_reps:
            return [{"kind": "reps", "value": now_reps, "previous": was_reps, "weight_kg": now}]
        return []
    if kind == "band":
        was, now = _most(x[1] for x in prior_sets), _most(x[1] for x in session_sets)
        return [{"kind": "reps", "value": now, "previous": was}] if None not in (was, now) and now > was else []
    if kind == "hold":  # (the figure, its place): the time at a weight
        at, figure, place, value, previous = 0, 2, "weight_kg", "time", "previous_weight_kg"
    elif kind == "carry":  # the weight over a distance
        at, figure, place, value, previous = 3, 0, "distance_m", "carry", "previous_distance_m"
    else:
        return []
    earlier = [(x[figure], x[at]) for x in prior_sets if x[figure] is not None and x[at] is not None]
    out = []
    for where in sorted({x[at] for x in session_sets if x[at] is not None and x[figure] is not None}):
        top = max(x[figure] for x in session_sets if x[at] == where and x[figure] is not None)
        near = [e for e in earlier if e[1] >= where] or earlier  # none that heavy or that long: every earlier set
        if not near:
            continue
        base, base_at = max(near, key=lambda e: (e[0], e[1] == where, e[1]))
        if top > base:
            out.append({"kind": value, "value": top, "previous": base, place: where, previous: base_at})
    return out


def new_bests(prev_e: float | None, prev_w: float | None, now_e: float | None, now_w: float | None) -> list[dict]:
    """The rule prs applies, on the four figures it works out: a session's best Epley and heaviest weight against the
    best and heaviest of every earlier set. Each kind strictly above its baseline, and none without one. lifts.history
    keeps the earlier figures as it goes (hardening D4), so a long history is one pass."""
    out = []
    if now_e is not None and prev_e is not None and now_e > prev_e:
        out.append({"kind": "estimated_max", "value": now_e, "previous": prev_e})
    if now_w is not None and prev_w is not None and now_w > prev_w:
        out.append({"kind": "weight", "value": now_w, "previous": prev_w})
    return out


# ---------------------------------------------------------------- cardio

def cardio_kcal(met: float, weight_kg: float, minutes: float) -> int:
    """Calories for an activity: MET x 3.5 x body weight in kg / 200 x minutes, rounded to a whole
    number. The MET comes from the 2024 Adult Compendium of Physical Activities (app.exercises)."""
    return int(round(met * 3.5 * weight_kg / 200 * minutes))


def pace(distance_km: float | None, minutes: float) -> str | None:
    """Minutes per km as "m:ss" (5.6 minutes a km is "5:36"), through formatting.clock. None without a
    distance."""
    if not distance_km:
        return None
    return formatting.clock(minutes / distance_km)


def speed(distance_km: float | None, minutes: float) -> float | None:
    """km per hour from a distance and a time, 2 dp. None without a distance."""
    if not distance_km or not minutes:
        return None
    return round(distance_km / (minutes / 60), 2)


# ---------------------------------------------------------------- trends

def reached(value: float | None, target: float, lower_is_better: bool = False) -> bool:
    """True when `value` is at or past the target, in the goal's direction."""
    if value is None:
        return False
    return value <= target if lower_is_better else value >= target


def weeks_left(goal_date: date, today: date) -> float:
    """Weeks from today to the goal date, 1 dp; 0 when the date is today or past."""
    days = (goal_date - today).days
    return round(days / 7, 1) if days > 0 else 0.0


def needed_per_week(current: float, target: float, goal_date: date, today: date,
                    lower_is_better: bool = False, places: int = 2) -> float | None:
    """The steady change per week from `current` that reaches the target by goal_date, at `places`, signed
    (a weight-loss goal gives a negative value). 0 when the target is already reached; None when
    the date is today or past. It says nothing about whether that pace is realistic."""
    if reached(current, target, lower_is_better):
        return 0.0
    days = (goal_date - today).days
    if days <= 0:
        return None
    return round((target - current) / (days / 7), places) + 0.0


def projection(points: list[tuple[date, float]], today: date, goal_target: float | None = None,
               goal_date: date | None = None, lower_is_better: bool = False,
               current: float | None = None) -> dict | None:
    """A least-squares straight line through the points of the last 6 weeks.

    Uses points dated from today - 42 days on (one after today sits at today). Needs at least 4 such points on at least 2
    different dates, else None. slope_per_week = the fitted change per 7 days.
    latest = where the person is now: `current` when given (the caller's own measure, such as a
    7-day average), else the last point. It is the one value the status and the pace below read.
    With a goal: projected = the line's value on goal_date. status:
      "reached"   latest is at or past the target (>= when higher is better; <= when lower_is_better)
      "on track"  not yet, but projected meets the target by goal_date
      "behind"    neither
    weeks_left = (goal_date - today) in weeks, 1 dp; 0 when goal_date is today or past.
    needed_per_week = needed_per_week(latest, ...): 0 once reached; None when weeks_left is 0.
    projected_date = projected_date(...) from the same line, as an ISO date or None.
    Without a goal: projected, projected_date, status, weeks_left and needed_per_week are None.
    """
    fit = _fit(points, today)
    if fit is None:
        return None
    x0, slope, intercept, ys = fit
    n = len(ys)
    latest = current if current is not None else ys[-1]
    out = {"slope_per_week": round(slope * 7, 2), "projected": None, "projected_date": None, "status": None,
           "points_used": n, "latest": latest, "weeks_left": None, "needed_per_week": None}
    if goal_target is None or goal_date is None:
        return out
    projected = round(intercept + slope * (goal_date - x0).days, 2)
    out["projected"] = projected
    when = projected_date(slope, intercept, x0, goal_target, today, lower_is_better)
    out["projected_date"] = when.isoformat() if when else None
    if reached(latest, goal_target, lower_is_better):
        out["status"] = "reached"
    else:
        out["status"] = "on track" if reached(projected, goal_target, lower_is_better) else "behind"
    out["weeks_left"] = weeks_left(goal_date, today)
    out["needed_per_week"] = needed_per_week(latest, goal_target, goal_date, today, lower_is_better)
    return out


def _fit(points: list[tuple[date, float]], today: date) -> tuple[date, float, float, list[float]] | None:
    """The least-squares line projection draws: (x0, slope per day, intercept, the values fitted), from the points
    dated from today - 42 days on, or None with fewer than 4 such points or 1 date."""
    start = today - timedelta(days=PROJECTION_DAYS)
    # In the one order (in_order), each placed on the line at its effective date.
    pts = [(on_or_before(d, today), v) for d, v in in_order(points, today) if on_or_before(d, today) >= start]
    return line(pts)


def line(pts: list[tuple[date, float]]) -> tuple[date, float, float, list[float]] | None:
    """The least-squares line through these points, each on its effective date and in order: (x0, slope per day,
    intercept, the values), or None with fewer than 4 points or 1 date."""
    if len(pts) < PROJECTION_MIN_POINTS or len({d for d, _ in pts}) < 2:
        return None
    x0 = pts[0][0]
    xs = [(d - x0).days for d, _ in pts]
    ys = [v for _, v in pts]
    n = len(pts)
    mx, my = sum(xs) / n, sum(ys) / n
    slope = sum((x - mx) * (y - my) for x, y in zip(xs, ys)) / sum((x - mx) ** 2 for x in xs)
    return x0, slope, my - slope * mx, ys


def projected_date(slope_per_day: float, intercept: float, x0: date, target: float, today: date,
                   lower_is_better: bool = False) -> date | None:
    """The day a fitted line (value = intercept + slope_per_day x days since x0) reaches the target.

    None in three cases:
      flat      the slope rounds to 0.00 a week, the figure the person is shown
      away      the line moves the wrong way for the goal (up when lower is better, down otherwise)
      too far   the day is more than 2 years (730 days) after today
    The day is the first whole day on which the line is at or past the target. A line already at or
    past it today gives today, not a day in the past: it is a projection, never a history.
    """
    if round(slope_per_day * 7, 2) == 0:
        return None
    if (slope_per_day > 0) == lower_is_better:
        return None
    now = intercept + slope_per_day * (today - x0).days
    if reached(now, target, lower_is_better):
        return today
    days = math.ceil(round((target - now) / slope_per_day, 6))
    return today + timedelta(days=days) if days <= PROJECTED_MAX_DAYS else None


def projection_gap(points: list[tuple[date, float]], today: date) -> str | None:
    """Why projection() draws no line, in words; None when it draws one."""
    start = today - timedelta(days=PROJECTION_DAYS)
    days = [on_or_before(d, today) for d, _ in in_order(points, today) if on_or_before(d, today) >= start]
    if len(days) < PROJECTION_MIN_POINTS:
        return f"A projection needs {PROJECTION_MIN_POINTS} points in the last {PROJECTION_DAYS // 7} weeks."
    if len(set(days)) < 2:
        return "A projection needs points on at least 2 different days."
    return None


def bodyweight_average(weigh_ins: list[tuple[date, float]], end: date,
                       days: int = BODYWEIGHT_AVG_DAYS) -> float | None:
    """Mean of the weigh-ins dated end-6 .. end (7 calendar days ending on `end`), 2 dp.

    Every weigh-in in the window counts once, however many days are missing. None if the window has none.
    """
    start = end - timedelta(days=days - 1)
    vals = [kg for d, kg in weigh_ins if d is not None and kg is not None and start <= d <= end]
    return round(sum(vals) / len(vals), 2) if vals else None


def _aged(points: list[tuple[date, float]], today: date) -> list[tuple[date, float]]:
    return [(on_or_before(d, today), v) for d, v in points if d is not None and v is not None]


def bodyweight_now(weigh_ins: list[tuple[date, float]], today: date) -> float | None:
    """Body weight now: the 7-day average ending today when that window has a weigh-in, otherwise
    the latest weigh-in. None with none. A weigh-in after today counts as today's."""
    average = bodyweight_average(_aged(weigh_ins, today), today)
    if average is not None:
        return average
    pts = in_order(weigh_ins, today)
    return pts[-1][1] if pts else None


def bodyweight_trend(weigh_ins: list[tuple[date, float]], today: date) -> dict | None:
    """How body weight is moving. None with no weigh-ins. A weigh-in after today counts as today's
    for the averages. first and latest are first and last in the one order (in_order), shown with
    their real dates.

    "7-day average": the 7-day average ending today against the one ending 28 days ago
    (today-34 .. today-28), when both windows have a weigh-in. Daily weight swings a lot; the
    averages are what to read.
    "simple change": otherwise, the latest weigh-in minus the first one (needs 2 weigh-ins).
    "single weigh-in": only one so far; change_kg is None.
    Returns {method, change_kg, now_avg, then_avg, first {date, kg}, latest {date, kg}, weigh_ins}.
    """
    pts = in_order(weigh_ins, today)
    if not pts:
        return None
    aged = _aged(pts, today)
    out = {"method": "single weigh-in", "change_kg": None, "now_avg": None, "then_avg": None,
           "first": {"date": pts[0][0].isoformat(), "kg": pts[0][1]},
           "latest": {"date": pts[-1][0].isoformat(), "kg": pts[-1][1]}, "weigh_ins": len(pts)}
    now = bodyweight_average(aged, today)
    then = bodyweight_average(aged, today - timedelta(days=BODYWEIGHT_COMPARE_DAYS))
    if now is not None and then is not None:
        out.update(method="7-day average", now_avg=now, then_avg=then, change_kg=round(now - then, 2))
    elif len(pts) >= 2:
        out.update(method="simple change", change_kg=round(pts[-1][1] - pts[0][1], 2))
    return out


# ---------------------------------------------------------------- goals and the plan line

def _latest(points: list[tuple[date, float]], today: date) -> float | None:
    ordered = in_order(points, today)
    return ordered[-1][1] if ordered else None


# The ways to say where a person is now, each by the kind of goal that had it first: how it is worked out of the points, the
# days it looks back over, and what it makes of the figures in them. With none in those days, and with no days, it is the
# latest figure.
NOWS: dict[str, tuple[Callable, int, Callable[[list[float]], float] | None]] = {
    "lift": (recent_best, RECENT_BEST_DAYS, max),
    "cardio_best": (partial(recent_best, lower_is_better=True), RECENT_BEST_DAYS, min),
    "bodyweight": (bodyweight_now, BODYWEIGHT_AVG_DAYS, lambda held: round(sum(held) / len(held), 2)),
    "measurement": (_latest, 0, None),
    "smoothed": (_latest, 0, None)}
# The ways that read another line than the points as they were logged: "smoothed" reads the smoothed weight (ewma).
LINES: dict[str, Callable[[list[tuple[date, float]], date], list[tuple[date, float]]]] = {
    "smoothed": lambda points, today: ewma(points, today)}


def _line_of(way: str, points: list[tuple[date, float]], today: date) -> list[tuple[date, float]]:
    return LINES[way](points, today) if way in LINES else points


def goal_now(way: str, points: list[tuple[date, float]], today: date) -> float | None:
    """Where the person is now on a goal, the one measure a goal starts from and is compared with, by one of NOWS. lift:
    the highest of the last 28 days, else the latest (recent_best). cardio_best: the lowest of them, else the latest.
    bodyweight: the 7-day average, else the latest weigh-in (bodyweight_now). measurement: the latest, in the one order.
    smoothed: the smoothed weight at the latest weigh-in (ewma), which is what a goal of body weight goes by. None with no
    points."""
    return NOWS[way][0](_line_of(way, points, today), today)


def goal_now_series(way: str, points: list[tuple[date, float]], today: date, since: date,
                    on: Iterable[date] | None = None) -> list[tuple[date, float]]:
    """goal_now as it stood on each date that has a point, from `since` on, oldest first. on: the dates to say it of in
    their place, in order; one with no point on or before it has none.

    A point's date is its effective date (on_or_before), so one dated after today stands at today. On
    each date the figure reads that date's points and the earlier ones, as goal_now read them that day:
    a 7-day average or a 28-day best ending on that date. One (date, value) per date.

    One pass (hardening D7): the points sorted once, in the one order; each date's window found by two bounds that
    only move forward: a 7-day average summed fresh over its window, a 28-day best or lowest over its window, else the
    latest on or before the date. A point on or before a date has the same effective date seen from that date as from
    today, so goal_now's own re-sort keeps this order."""
    ordered = [(on_or_before(d, today), v) for d, v in in_order(_line_of(way, points, today), today)]
    _, days, made = NOWS[way]
    out = []
    lo = hi = 0  # ordered[lo:hi]: the points of the window ending on the date; ordered[:hi]: those on or before it
    for day in sorted({d for d, _ in ordered if d >= since}) if on is None else on:
        while hi < len(ordered) and ordered[hi][0] <= day:
            hi += 1
        start = day - timedelta(days=days - 1)
        while lo < hi and ordered[lo][0] < start:
            lo += 1
        window = [v for _, v in ordered[lo:hi]] if made else []
        if hi:
            out.append((day, made(window) if window else ordered[hi - 1][1]))
    return out


def goal_path(start_date: date, start_value: float, target_date: date, target_value: float,
              actual: list[tuple[date, float]], today: date, lower_is_better: bool, quantity: str,
              *, now: float | None = None) -> dict:
    """The plan line: the straight line from (start_date, start_value) to (target_date, target_value),
    and where now sits against it today. Pure: no database, no clock.

    actual: goal_now_series from start_date. now: the goal's now (goal_now today); left out, the last
    point of actual. quantity: the goal unit's quantity kind (app.formatting), whose shown step decides
    "on the line": formatting.is_zero(ahead_by, quantity), the page's own rule.

    should_be_today  the line today. The start before the start date; the target after the target date,
                     and the target when the line has no length (target_date on or before start_date)
    ahead_by         up: now - should_be_today; lower_is_better: should_be_today - now. Positive is ahead.
                     Full precision. 0 on the line. None with no now
    days_ahead       ahead_by over the line's change a day, whole days, halves away from zero. 0 on the
                     line. None with no now, once the target date has passed, or when the line has no
                     length (no change a day)
    vs_plan          "ahead", "on the line" or "behind"; None with no now
    ended            True when the plan figure is the target: today is after the target date, or the
                     line has no length. The one place this is worked out
    plan             [{date, value}]: the start, today when strictly between the ends, the target
    actual           [{date, value}] from `actual`
    actual can be [] when now is given: nothing here reads the series but its copy in `actual`.
    Dates are ISO. Every number but days_ahead is full precision."""
    length = (target_date - start_date).days
    ended = today > target_date or length <= 0
    if ended:
        should = target_value
    elif today <= start_date:
        should = start_value
    else:
        should = start_value + (target_value - start_value) * (today - start_date).days / length
    plan = [{"date": start_date.isoformat(), "value": start_value}]
    if start_date < today < target_date:
        plan.append({"date": today.isoformat(), "value": should})
    plan.append({"date": target_date.isoformat(), "value": target_value})
    if now is None and actual:
        now = actual[-1][1]
    ahead = days = vs = None
    per_day = abs(target_value - start_value) / length if length > 0 else 0
    if now is not None:
        ahead = should - now if lower_is_better else now - should
        if formatting.is_zero(ahead, quantity):
            vs, ahead = "on the line", 0.0
            days = None if ended or not per_day else 0
        else:
            vs = "ahead" if ahead > 0 else "behind"
            days = None if ended or not per_day else int(formatting.rounded(ahead / per_day, "count"))
    return {"plan": plan, "actual": [{"date": d.isoformat(), "value": v} for d, v in actual],
            "should_be_today": should, "ahead_by": ahead, "days_ahead": days, "ended": ended, "vs_plan": vs}


# ---------------------------------------------------------------- smoothed weight, rate, maintenance

def ewma(points: list[tuple[date, float]], today: date, alpha: float = EWMA_ALPHA) -> list[tuple[date, float]]:
    """The smoothed weight: an exponentially weighted moving average over the weigh-ins in the one
    order (in_order). s0 = w0; si = s(i-1) + alpha x (wi - s(i-1)).

    Each step carries the unrounded value forward; each value returned is rounded to 2 dp. So 80, 81,
    79 gives 80.0, 80.1 (80 + 0.1 x 1), 79.99 (80.1 + 0.1 x -1.1). One point per weigh-in, each with
    its real date. [] with none."""
    out, smoothed = [], None
    for d, kg in in_order(points, today):
        smoothed = kg if smoothed is None else smoothed + alpha * (kg - smoothed)
        out.append((d, round(smoothed, 2)))
    return out


def _rate_ends(smoothed: list[tuple[date, float]], today: date):
    """(latest, reference) for trend_rate, each (date, smoothed) or None."""
    pts = in_order(smoothed, today)
    latest = pts[-1] if pts and on_or_before(pts[-1][0], today) >= today - timedelta(days=RATE_LATEST_DAYS - 1) \
        else None
    near, far = RATE_REFERENCE_DAYS
    window = [p for p in pts if today - timedelta(days=far) <= on_or_before(p[0], today) <= today - timedelta(days=near)]
    return latest, (window[-1] if window else None)


def trend_rate(smoothed: list[tuple[date, float]], today: date) -> dict | None:
    """How fast the smoothed weight moves, in kg a week, 2 dp, signed.

    Two ends, both read from the smoothed line (ewma's output):
      to    the latest weigh-in (last in the one order), which must be dated in the 7 days ending today
      from  the last weigh-in dated 14 to 42 days before today
    per_week = (smoothed at "to" - smoothed at "from") / days between x 7. A date after today counts as
    today. Returns {per_week, from, to, days} with real ISO dates, or None without both ends."""
    latest, reference = _rate_ends(smoothed, today)
    if latest is None or reference is None:
        return None
    days = (on_or_before(latest[0], today) - on_or_before(reference[0], today)).days
    return {"per_week": round((latest[1] - reference[1]) / days * 7, 2) + 0.0,
            "from": reference[0].isoformat(), "to": latest[0].isoformat(), "days": days}


def trend_rate_gap(smoothed: list[tuple[date, float]], today: date) -> str | None:
    """Why trend_rate gives no rate, in words; None when it gives one."""
    latest, reference = _rate_ends(smoothed, today)
    near, far = RATE_REFERENCE_DAYS
    if latest is None and reference is None:
        return (f"The weekly rate needs a weigh-in in the last {RATE_LATEST_DAYS} days and one from {near} to "
                f"{far} days ago.")
    if latest is None:
        return f"The weekly rate needs a weigh-in in the last {RATE_LATEST_DAYS} days."
    if reference is None:
        return f"The weekly rate needs a weigh-in from {near} to {far} days ago."
    return None


def _days_logged(intake_by_day: list[tuple[date, float]], today: date) -> dict[date, float]:
    """Each logged day in the 21 days ending today, with its total. A day after today counts as today."""
    start = today - timedelta(days=MAINTENANCE_DAYS - 1)
    days: dict[date, float] = {}
    for d, kcal in _aged(intake_by_day, today):
        if d >= start:
            days[d] = days.get(d, 0) + kcal
    return days


def _weight_change(weigh_ins: list[tuple[date, float]], today: date) -> float | None:
    aged = _aged(weigh_ins, today)
    now = bodyweight_average(aged, today)
    then = bodyweight_average(aged, today - timedelta(days=MAINTENANCE_DAYS))
    return None if now is None or then is None else round(now - then, 2) + 0.0


def maintenance(intake_by_day: list[tuple[date, float]], weigh_ins: list[tuple[date, float]],
                today: date) -> dict | None:
    """What the person eats to stay the same weight, estimated from their own logs.

    Over the 21 days ending today (today-20 .. today), with food logged on at least 14 of them:
      kcal = intake average over the logged days - (weight change x 7,700 / 21), whole kcal
    weight change = the 7-day average ending today - the 7-day average ending 21 days ago
    (today-27 .. today-21), both needed. intake_by_day: (date, kcal) for each day with at least one live
    food entry; several on one date are added up. It never sets the calorie target: the person decides.
    Returns {kcal, intake_avg_kcal, weight_change_kg, days_logged, window_days, from, to} or None."""
    days = _days_logged(intake_by_day, today)
    change = _weight_change(weigh_ins, today)
    if len(days) < MAINTENANCE_MIN_LOGGED or change is None:
        return None
    intake = sum(days.values()) / len(days)
    return {"kcal": int(round(intake - change * KCAL_PER_KG / MAINTENANCE_DAYS)),
            "intake_avg_kcal": int(round(intake)), "weight_change_kg": change, "days_logged": len(days),
            "window_days": MAINTENANCE_DAYS,
            "from": (today - timedelta(days=MAINTENANCE_DAYS - 1)).isoformat(), "to": today.isoformat()}


def maintenance_gap(intake_by_day: list[tuple[date, float]], weigh_ins: list[tuple[date, float]],
                    today: date, left_out: str | None = None, growing: bool = False) -> str | None:
    """Why maintenance gives no estimate, in words; None when it gives one. Food first: it is the
    longer wait. left_out: for a person who said how much of a day's food they logged, the sentence of the days that do
    not count, "" for none. How many are short is then said of the days that count, since logging one more day can leave
    another out (day_rules.food_days). growing: whether today has food and is left out, as it is not over."""
    logged = len(_days_logged(intake_by_day, today))
    if logged < MAINTENANCE_MIN_LOGGED and left_out is not None:
        have = "1 does" if logged == 1 else f"{logged} do"
        return (f"Needs {MAINTENANCE_MIN_LOGGED} days of food that count in the last {MAINTENANCE_DAYS}, and {have}: "
                f"{MAINTENANCE_MIN_LOGGED - logged} more. {left_out}").strip()
    if logged < MAINTENANCE_MIN_LOGGED:
        return (f"Needs food logged on {MAINTENANCE_MIN_LOGGED - logged} more of the last {MAINTENANCE_DAYS} days."
                + (" Today counts once it is over." if growing else ""))
    if _weight_change(weigh_ins, today) is None:
        return f"Needs weigh-ins in the last 7 days and around {MAINTENANCE_DAYS} days ago."
    return None
