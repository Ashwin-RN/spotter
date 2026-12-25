"""Five figures worked out from two others (contract figures-phase-3, 3g): calories for a rate, the weekend against the
week, per kilo of body weight, metres per heartbeat and race time.

Pure: no database, no clock. Everything is in kg, km and minutes: lb and miles are only how a figure is shown. A caller hands
over the figures of the days, or the runs, it asks about, and gets the figure with what it rests on, or usual.Short: what
there is too little of. No figure here is rounded but calories for a rate, which stand on a whole number.

for_rate(steady, body_kg, kg_a_week) -> Rate | Short          calories to eat a day, to gain or lose so much a week
weekend(eaten, steady) -> Weekend | Short                     Saturdays and Sundays against the other days
by_weight(figure, weigh_ins, day) -> ByWeight                 one figure by the body weight of its day: a lift, a meal
per_kilo(figures, weigh_ins, today) -> PerKilo | Short        the same over days of food
per_beat(runs, stretches) -> tuple[Beats, ...] | Short        metres per heartbeat, for each stretch of time
race_time(runs, km, today) -> RaceTime | Short                a time over a distance, from a run over another
"""
from bisect import bisect_left, bisect_right
from collections.abc import Iterable, Mapping, Sequence
from dataclasses import dataclass
from datetime import date, timedelta
from statistics import fmean

from app import formatting, metrics
from app.usual import Count, Short

LEAST_DAYS = 5  # days before an average is given: chance.SHOWN, not read from there as chance loads the database's models

# What a Count is of.
STEADY, WEEKEND, WEEK, FOOD, WEIGHED, RUNS = "steady", "weekend", "week", "food", "weighed", "runs"

# ---------------------------------------------------------------- calories for a rate

FASTEST = 100      # a loss of more than one part in this of the body weight a week gets no figure: 1%
LOWEST = 1200      # nor does anything under this many kcal a day
DOCTORS = 1500     # and every figure under this carries DOCTOR
LOOK_AGAIN = 4     # weeks: a weight often falls faster than this rule in the first month, then slower
TOO_FAST, TOO_LOW = "too fast", "too low"  # why there is no figure
DOCTOR = "Under 1,500 a day for a man, or 1,200 for a woman, is for a doctor to say."


@dataclass(frozen=True)
class Rate:
    """kcal: a place to start, to be looked at again after LOOK_AGAIN weeks, or None. steady: the calories it is worked out
    from. refused: each reason there is no figure. fastest: the most kg a week a figure is given for, for this body weight.
    notes: the sentences that go with the figure, as written."""
    kcal: int | None
    steady: int
    refused: tuple[str, ...]
    fastest: float
    notes: tuple[str, ...]


def for_rate(steady: Mapping | None, body_kg: float, kg_a_week: float) -> Rate | Short:
    """The calories that keep weight steady, and the kg a week x 7,700 / 7. steady: metrics.maintenance's answer. With none,
    metrics.maintenance_gap says what is missing and how much. body_kg: the weight now (metrics.bodyweight_now).
    kg_a_week: under 0 to lose."""
    if steady is None:
        return Short((Count(STEADY, 0, 1),))
    kcal = int(formatting.rounded(steady["kcal"] + float(kg_a_week) * metrics.KCAL_PER_KG / 7, "kcal"))
    # Judged to the 0.01 kg a week that a rate is kept at, so that exactly 1% is 1% in lb too.
    fast = formatting.rounded(-kg_a_week, "weigh_in") > formatting.rounded(body_kg / FASTEST, "weigh_in")
    refused = tuple(why for why, so in ((TOO_FAST, fast), (TOO_LOW, kcal < LOWEST)) if so)
    return Rate(None if refused else kcal, steady["kcal"], refused, float(body_kg) / FASTEST,
                (DOCTOR,) if not refused and kcal < DOCTORS else ())


# ---------------------------------------------------------------- the weekend against the week

@dataclass(frozen=True)
class Side:
    """average: kcal a day over days days. over: how much more that is than the calories that keep weight steady, under 0
    for less, None where those are not known."""
    average: float
    days: int
    over: float | None


@dataclass(frozen=True)
class Weekend:
    weekend: Side
    week: Side
    steady: int | None


def weekend(eaten: Mapping[date, float], steady: Mapping | None) -> Weekend | Short:
    """What was eaten a day on Saturdays and Sundays, and on the other days. eaten: the days asked about whose food counts
    (day_rules.food_days). steady: metrics.maintenance's answer, or None. It takes 5 days a side."""
    held = [float(v) for d, v in eaten.items() if d.weekday() >= 5], [float(v) for d, v in eaten.items() if d.weekday() < 5]
    if min(map(len, held)) < LEAST_DAYS:
        return Short(tuple(Count(what, len(side), LEAST_DAYS) for what, side in zip((WEEKEND, WEEK), held)))
    kcal = None if steady is None else steady["kcal"]
    return Weekend(*(Side(fmean(side), len(side), None if kcal is None else fmean(side) - kcal) for side in held), kcal)


# ---------------------------------------------------------------- per kilo of body weight

@dataclass(frozen=True)
class ByWeight:
    """per_kg: the figure by kg, the 7-day average weight of its day. Both None where no weigh-in is recent enough. good_to:
    the last day the latest weigh-in up to that day counts for, None with none: from the day after it, it is too old."""
    per_kg: float | None
    kg: float | None
    good_to: date | None


def by_weight(figure: float, weigh_ins: Sequence[tuple[date, float]], day: date) -> ByWeight:
    """One figure of a day by the body weight of that day: the mean of the weigh-ins of the 7 days that end on it."""
    kg = metrics.bodyweight_average(weigh_ins, day)
    latest = max((d for d, _ in weigh_ins if d <= day), default=None)
    return ByWeight(None if kg is None else float(figure) / float(kg), None if kg is None else float(kg),
                    None if latest is None else latest + timedelta(days=metrics.BODYWEIGHT_AVG_DAYS - 1))


@dataclass(frozen=True)
class PerKilo:
    """average: of each day's figure by the weight of that day, over days days. each: {day: its own}. no_weight: the days in
    none of it, for want of a weigh-in."""
    average: float
    days: int
    each: dict[date, float]
    no_weight: tuple[date, ...]


def per_kilo(figures: Mapping[date, float], weigh_ins: Sequence[tuple[date, float]], today: date) -> PerKilo | Short:
    """figures: of the days asked about whose food counts (day_rules.food_days), a day's grams or a meal's. It takes 5 such
    days, with a weight on 5. today: the day whose weight is asked for where there is no such day. In Short a weight is
    needed on as many days as there are, up to 5, so that each Count says only what is missing of its own."""
    held = sorted(weigh_ins)
    dates = [day for day, _ in held]
    week = timedelta(days=metrics.BODYWEIGHT_AVG_DAYS - 1)
    asked = sorted(figures) or [today]
    kg = {day: metrics.bodyweight_average(held[bisect_left(dates, day - week):bisect_right(dates, day)], day)
          for day in asked}
    none = tuple(day for day in asked if kg[day] is None)
    food, weighed = len(figures), len(asked) - len(none)
    if min(food, weighed) < LEAST_DAYS:
        return Short((Count(FOOD, food, LEAST_DAYS), Count(WEIGHED, weighed, min(LEAST_DAYS, len(asked)))))
    each = {day: float(figures[day]) / float(kg[day]) for day in asked if kg[day] is not None}
    return PerKilo(fmean(each.values()), len(each), each, none)


# ---------------------------------------------------------------- runs

@dataclass(frozen=True)
class Run:
    """km and bpm, the average heart rate, are None where the entry has none."""
    day: date
    minutes: float
    km: float | None = None
    bpm: float | None = None


BEAT_MINUTES = 20  # a shorter run is not read
BEAT_RUNS = 3      # runs in each stretch before there is an average
NOT_COUNTED = ("heat", "hills", "wind")  # what moves a heart rate and is in no figure of it: the answer names them


@dataclass(frozen=True)
class Beats:
    """One stretch of time: its first and last day, its average, and each run's own, in order of the days."""
    first: date
    last: date
    average: float
    runs: tuple[tuple[date, float], ...]


def per_beat(runs: Iterable[Run], stretches: Sequence[tuple[date, date]]) -> tuple[Beats, ...] | Short:
    """Metres a minute by the average heart rate, for the runs of 20 minutes or more that have both. stretches: the first
    and last day of each. Short has a Count for each of them, in their order."""
    each = sorted((run.day, float(run.km) * 1000 / float(run.minutes) / float(run.bpm))
                  for run in runs if run.km and run.bpm and run.minutes >= BEAT_MINUTES)
    held = [tuple(point for point in each if first <= point[0] <= last) for first, last in stretches]
    if any(len(points) < BEAT_RUNS for points in held):
        return Short(tuple(Count(RUNS, len(points), BEAT_RUNS) for points in held))
    return tuple(Beats(first, last, fmean(value for _, value in points), points)
                 for (first, last), points in zip(stretches, held))


RACE_FROM, RACE_TO = 5, 21.1  # km: the runs a time is worked out from
RACE_STEP = 0.1               # km a distance is judged to, as finely as one is said: 3.1 miles is a run of 5 km
RACE_DAYS = 84                # the last 12 weeks, Spotter's own limit
RACE_POWER = 1.07             # the middle of the published values, 1.05 to 1.08 (Vickers 2016)
MARATHON = "Half of marathon runners take 10 minutes or more longer than this rule says."


@dataclass(frozen=True)
class RaceTime:
    """minutes: over km. run: the one it is worked out from. notes: the sentences that go with it, as written."""
    minutes: float
    km: float
    run: Run
    notes: tuple[str, ...]


def race_time(runs: Iterable[Run], km: float, today: date) -> RaceTime | Short:
    """The time of the best run of 5 km to 21.1 km in the last 12 weeks x (km / its own) to the power 1.07. The best is the
    one that gives the shortest time, the same one for every distance, and of two alike the first. Running alone: the rule
    is not shown to hold for a ride."""
    def over(run: Run, km: float) -> float:
        return float(run.minutes) * (float(km) / float(run.km)) ** RACE_POWER

    def judged(km: float) -> float:
        return formatting.rounded(km, "km", step=RACE_STEP)

    since = today - timedelta(days=RACE_DAYS - 1)
    held = [run for run in runs if since <= run.day <= today and run.minutes > 0 and run.km
            and RACE_FROM <= judged(run.km) <= RACE_TO]
    if not held:
        return Short((Count(RUNS, 0, 1),))
    best = min(held, key=lambda run: (over(run, RACE_FROM), run.day))
    return RaceTime(over(best, km), float(km), best, (MARATHON,) if judged(km) > RACE_TO else ())
