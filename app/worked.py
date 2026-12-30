"""Figures worked out from others. Five of two others each (contract figures-phase-3, 3g): calories for a rate, the weekend
against the week, per kilo of body weight, metres per heartbeat and race time. And what to eat to reach a goal, with the ways
to get there (contract card-says.md, "Calories").

Pure: no database, no clock. Everything is in kg, km and minutes: lb and miles are only how a figure is shown. A caller hands
over the figures of the days, or the runs, it asks about, and gets the figure with what it rests on, or usual.Short: what
there is too little of. No figure here is rounded but the calories, which stand on a number a person can keep to.

for_rate(steady, body_kg, kg_a_week) -> Rate | Short          calories to eat a day, to gain or lose so much a week
to_goal(steady, eaten, ...) -> Calories                       what to eat, and the ways to a goal of body weight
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
from math import ceil, sqrt
from statistics import fmean, linear_regression

from app import formatting, metrics, rules
from app.usual import Count, Short

LEAST_DAYS = 5  # days before an average is given: chance.SHOWN, not read from there as chance loads the database's models

# What a Count is of.
STEADY, WEEKEND, WEEK, FOOD, WEIGHED, RUNS = "steady", "weekend", "week", "food", "weighed", "runs"

# ---------------------------------------------------------------- calories for a rate

FASTEST = 100      # a loss of more than one part in this of the body weight a week gets no figure: 1%
LOWEST = 1200      # nor does anything under this many kcal a day
DOCTORS = 1500     # and every figure under this carries DOCTOR
LOOK_AGAIN = 3     # weeks: the calories that hold a weight are worked out of 21 days, so by then all of them are on the new way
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


# ---------------------------------------------------------------- what to eat to reach a goal, and the ways to it

# The case an answer is of, the first that fits. Each has a figure or says why there is none, so that no way to a goal and
# nothing to change are never the same answer.
NOT_KNOWN = "not known"                # what keeps the weight steady is not known yet
HOLDS = "holds"                        # there is no goal to go by, or no pace to it: what keeps the weight steady
TOO_LITTLE = "too little logged"       # what the goal needs, with too little of the last days to work out a way
UNDER_LOWEST = "eats under the lowest"
NO_CHANGE = "nothing to change"
AT_LIMITS = "at both limits"
WAYS = "ways"

BY_FOOD, BY_MOVEMENT, BY_BOTH = "food", "movement", "both"
AS_NOW = "as now"  # no change: the one way at both limits, where what they eat now does reach the goal
FOOD_STEP, MINUTE_STEP = 50, 10  # kcal a day and minutes a week: a way goes in steps of these
LATE = 0.5           # the part of a movement's calories that the later of its 2 days counts on
MOST_MINUTES = 300   # easy minutes a week of all cardio together, the top of what the World Health Organization advises
HARD = 6.0           # MET: a minute of this or more counts as 2
OVER_SITTING = 1.05  # kcal a kilo of body weight an hour, for each MET over 1
CHANCE = 1.96        # times the scatter: 19 of 20 swings that are chance alone are smaller


@dataclass(frozen=True)
class Way:
    """kcal: to eat a day. minutes: more cardio a week. day: when the goal is reached. late: the same with LATE of the
    movement's calories, None with food alone."""
    way: str
    kcal: int
    minutes: int
    day: date
    late: date | None = None


@dataclass(frozen=True)
class Calories:
    """kcal: the figure of the answer, None where it is not known. steady: what keeps the weight steady. need: what the goal's
    pace needs. eats: a day, over the last 7, None with under 5 that count. swings: how far off steady can be by chance. chance:
    whether what is between need and eats is inside them. Each is None where the case came before it. ways: food first, or AS_NOW
    alone. short: what there is too little of: days of food, weigh-ins. notes: the sentences that go with the figure, as written."""
    case: str
    kcal: int | None = None
    steady: int | None = None
    need: int | None = None
    eats: int | None = None
    swings: float | None = None
    chance: bool | None = None
    ways: tuple[Way, ...] = ()
    short: tuple[Count, ...] = ()

    @property
    def notes(self) -> tuple[str, ...]:
        return (DOCTOR,) if self.kcal is not None and self.kcal < DOCTORS else ()


def _said(kcal: float) -> int:
    """A figure of a day's calories as it is said, so that the sums made of it agree with the words."""
    return int(formatting.rounded(kcal, "maintenance"))


def _up(number: float, step: int) -> int:
    return ceil(round(number, 6) / step) * step


def swings(weigh_ins: Sequence[tuple[date, float]], today: date) -> float:
    """How many kcal a day of metrics.maintenance's figure can be chance: the scatter of the weigh-ins round their straight line,
    over the days its 2 averages come from. A change of weight is no scatter. weigh_ins: 1 a day, in both averages."""
    week = metrics.BODYWEIGHT_AVG_DAYS
    held = [((day - today).days, float(kg)) for day, kg in weigh_ins if 0 <= (today - day).days < metrics.MAINTENANCE_DAYS + week]
    slope, start = linear_regression(*zip(*held))
    scatter = sqrt(sum((kg - start - slope * day) ** 2 for day, kg in held) / (len(held) - 2))
    now, then = sum(-day < week for day, _ in held), sum(-day >= metrics.MAINTENANCE_DAYS for day, _ in held)
    return CHANCE * scatter * sqrt(1 / now + 1 / then) * metrics.KCAL_PER_KG / metrics.MAINTENANCE_DAYS


def to_goal(steady: Mapping | None, eaten: Mapping[date, float], weigh_ins: Sequence[tuple[date, float]], today: date,
            now_kg: float, goal_kg: float | None, kg_a_week: float | None, met: float, easy: float) -> Calories:
    """What to eat to reach a goal, and up to 3 ways there. The gap is between what the goal needs and the food of the last 7
    days: against the 21 days that steady is of, one step would be taken again each week.

    steady: metrics.maintenance's answer, or None. eaten: the days of food that count (day_rules.food_days). weigh_ins: 1 a
    day. now_kg, goal_kg, kg_a_week: the goal, and the pace to go by, under 0 to lose. No pace: no goal, one that is reached,
    or a gain with no day to reach it by. met: of the cardio to do more of. easy: the minutes a week of all the cardio they do,
    one of HARD or more counted as 2."""
    if steady is None:
        return Calories(NOT_KNOWN)
    level = steady["kcal"]
    week = [float(kcal) for day, kcal in eaten.items() if 0 <= (today - day).days < 7]
    eats = _said(fmean(week)) if len(week) >= LEAST_DAYS else None
    if kg_a_week is None:
        return Calories(HOLDS, max(LOWEST, _said(level)), level, eats=eats)
    need = level + float(kg_a_week) * metrics.KCAL_PER_KG / 7
    weighed = [day for day, _ in weigh_ins if 0 <= (today - day).days < metrics.MAINTENANCE_DAYS + metrics.BODYWEIGHT_AVG_DAYS]
    short = tuple(one for one in (Count(FOOD, len(week), LEAST_DAYS), Count(WEIGHED, len(weighed), LEAST_DAYS)) if one.missing)
    if short:
        return Calories(TOO_LITTLE, max(LOWEST, _said(need)), level, _said(need), eats, short=short)
    gap, scatter = need - eats, swings(weigh_ins, today)
    held = {"steady": level, "need": _said(need), "eats": eats, "swings": scatter, "chance": abs(gap) <= scatter}
    if eats < LOWEST:
        return Calories(UNDER_LOWEST, LOWEST, **held)
    if held["chance"]:
        return Calories(NO_CHANGE, eats, **held)

    hour = (met - 1) * OVER_SITTING * float(now_kg)  # kcal an hour, over sitting still
    last = rules.goal_latest(today)

    def there(kcal: int, minutes: int, counts: float = 1) -> date | None:
        """The day the goal is reached, None where it never is, or later than a goal can be set for."""
        a_week = (kcal - level) * 7 - minutes * hour / 60 * counts
        weeks = (float(goal_kg) - float(now_kg)) * metrics.KCAL_PER_KG / a_week if a_week else 0
        return today + timedelta(weeks=weeks) if 0 < weeks <= (last - today).days / 7 else None

    def way(name: str, kcal: int, minutes: int) -> Way | None:
        day, late = there(kcal, minutes), there(kcal, minutes, LATE) if minutes else None
        return Way(name, kcal, minutes, day, late) if day and (late or not minutes) else None

    def food(part: float) -> int:
        """In steps from what they eat, to the side of the need that keeps the goal's day: a loss lands on it or under, a gain on
        it or over. So a step never goes past what keeps the weight steady."""
        step = _up(abs(gap) * part, FOOD_STEP)
        if step > abs(gap) * part and (gap > 0) != (kg_a_week > 0):
            step -= FOOD_STEP
        return max(LOWEST, eats + step if gap > 0 else eats - step)

    ways = [way(BY_FOOD, food(1), 0) if food(1) != eats else None]
    if gap < 0 and kg_a_week < 0:
        room = int(max(0, MOST_MINUTES - easy) // (2 if met >= HARD else 1) // MINUTE_STEP * MINUTE_STEP)

        def more(part: float) -> int:
            return min(room, _up(-gap * part * 7 / hour * 60, MINUTE_STEP))
        half = food(0.5), more(0.5)
        ways += [way(BY_MOVEMENT, eats, more(1)) if room else None, way(BY_BOTH, *half) if half[0] < eats and half[1] else None]
    found = tuple(filter(None, ways))
    kcal = next((one.kcal for one in found if one.way == BY_FOOD), eats)
    if found or abs(gap) < FOOD_STEP:
        return Calories(WAYS if found else NO_CHANGE, kcal, **held, ways=found)
    as_now = way(AS_NOW, eats, 0)
    return Calories(AT_LIMITS, eats, **held, ways=(as_now,) if as_now else ())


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
