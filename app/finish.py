"""The day a goal may be reached: from the paces a person's own record has had, a first day and a last day, or a plain
reason why no day can be given.

Pure: no database, no clock. Readings are (date, value) pairs, today is the caller's.

pace(points, today, since=None) -> Pace | None
    A straight line through the readings held() gives. Since the day a goal was set it is the goal's pace, what its card
    says and what ahead() works from; with no since it is the last 6 weeks, a lift's trend. None with fewer than 4
    readings, or all on 1 day.
ahead(points, today, target, lower, *, best=0, since=None) -> Ahead
    When that pace arrives. first and last are meant to hold 8 in 10, middle is between them. why says what no day rests on:
      nothing   nothing logged
      silent    nothing logged for longer than a break (day_rules.break_after)
      few       entries on fewer than 6 days, or over less than 4 weeks
      bunched   enough entries, but in fewer than 3 stretches of the history
      away      the pace is flat, or goes the other way, however near the target its readings have come
      far       the middle day is further off than twice the history. first may still be given
    best: the measure is the best of 28 days (a lift, a time over a distance), so one good day reaches the target: the side
    of its line a best stands on, as BEST has it for a kind of goal. 0: no best.
status(found, today, by, set_on, short, small, *, kind, arrives, lately) -> str
    on track, behind or not enough data for a target not yet reached: behind when the chance to be there by the person's
    date is under 1 in 4. One rule for every kind of goal.
tells_nothing(found, today) -> bool
    True for a first day alone that comes too near to narrow anything: no day is said.
said(found, today, state=None, asked=None) -> str
    The answer in one sentence. A pace over more than 6 weeks is said with its weeks. asked: the day it is read on, when that
    is later than today: the days are written as they are on that one.
lately(points, today, found, lower, small) -> str | None
    One more sentence, for a goal whose last 6 weeks tell another story than its pace: flat, away or towards the target.

since is the day the goal was set. The readings read are those since the record last broke off
(day_rules.current_run), from that day on, but at least the last 6 weeks and at most the last 26.

How far the days stand apart is a random walk with drift (Hyndman and Athanasopoulos, Forecasting: Principles and Practice, 3rd
edition, table 5.2). The history is cut into stretches of a quarter of it, at most 4 weeks. The drift is the pace, and the
spread is how far each stretch lands from it: n stretches ahead it is that, times the square root of n(1 + n / the stretches
there were). People slow down, so the last day is worked out at a pace 20% slower. Measured on made-up people on 25 December
2026: docs/contracts/figures-phase-1.md, 1g."""
import math
from collections.abc import Sequence
from dataclasses import dataclass, replace
from datetime import date, timedelta
from statistics import mean

from app import day_rules, formatting, metrics

MOST_DAYS = 182                     # the longest history a pace is worked out from
LEAST_DAYS = metrics.PROJECTION_DAYS  # and the shortest, where there is that much
ENTRY_DAYS, OVER_DAYS = 6, 28       # the least a day is given on: entries on 6 days, over 4 weeks
STRETCH, STRETCHES = 28, 4          # a stretch is this share of the history, and never longer than so many days
SLOWER = 0.2                        # the last day's pace is this much slower. At 0.1 the two days hold 78 in 100 weights, at
                                    # 0.2 84, and at 0.3 88, but then 15 in 100 people get a last day in place of 20
TIMES_AHEAD = 2                     # no day is given further off than this many times the history
BEST_LAST_DAYS = 84                 # a last day for the best of 28 days takes this much history
YOUNG_DAYS = 28                     # a goal younger than this is never behind
NEAR = 1 / 3                        # of the way to the middle day: a first day alone nearer than this is not said
TELLS = 0.5                         # of a small change: the least the last 6 weeks must differ by to be said (lately)
FLAT, AWAY, TOWARDS = (f"It has {did} the last {LEAST_DAYS // 7} weeks." for did in (  # what lately() says
    "been flat for", "moved away from the target over", "moved towards the target over"))
HELD = (8, 10)                      # the two days are meant to hold the true one 8 times in 10
BEHIND = (1, 4)                     # a goal is behind when the chance to be there by its date is under 1 in 4
# Student's t, by degrees of freedom: 26 weeks hold 7 stretches, so there are never more than 5.
T_1_IN_10 = (3.078, 1.886, 1.638, 1.533, 1.476)  # the first and the last day: 1 in 10 is left out at each end
T_1_IN_4 = (1.000, 0.816, 0.765, 0.741, 0.727)   # BEHIND
# Why 1 in 4. Of 1,000 made-up people exactly on pace at each of 12 points of goals of 2 months, 3 months, 1 year and 3 years,
# told behind where it was worst (25 December 2026): body weight 10 in 100, a lift 9, a time 21, a waist 8. Of those whose
# readings swing nearly twice as far: 11, 16, 23 and 12. At 3 in 10 body weight is at 14. The most is meant to be 10 for body
# weight and 15 for the rest: a time over a distance misses it.


# The kinds that go by a best of 28 days, and the side of the line it stands on, whichever way the line goes: 1 the highest, -1
# the lowest.
BEST = {"lift": 1, "cardio_best": -1}


@dataclass(frozen=True)
class Pace:
    per_day: float  # signed, unrounded
    now: float      # the line today
    points: int     # the readings it goes through

    @property
    def per_week(self) -> float:
        return self.per_day * 7


@dataclass(frozen=True)
class Walk:
    """The way ahead, up being towards the target: a line, and how far from it the person may come to stand."""
    now: float      # the line today
    per_day: float
    aim: float      # where the line stands when the target is reached
    off: float      # the variance of one stretch: how far from the pace it lands
    whole: int      # the stretches from the first to the last
    since: float    # the stretches from the middle of the last one to today
    size: int       # a stretch in days
    free: int       # degrees of freedom

    def stands(self, h: int, t: tuple[float, ...], side: int, slower: float = 0.0) -> float:
        """The edge of the likely h days ahead. t: how likely. side: 1 the good edge, -1 the poor one."""
        n = self.since + h / self.size
        return (self.now + self.per_day * (1 - slower) * h
                + side * t[self.free - 1] * math.sqrt(self.off * n * (1 + n / self.whole)))


@dataclass(frozen=True)
class Ahead:
    why: str | None = None
    per_day: float | None = None  # pace()'s own
    now: float | None = None      # where the measure stands today: the line, and for a best, how far a best stands past it
    points: int = 0
    entry_days: int = 0           # the days with an entry
    over: int = 0                 # the days from the first entry to the last, both counted
    history: int = 0              # the days from the first entry to today
    first: date | None = None
    middle: date | None = None
    last: date | None = None
    latest: date | None = None    # the last entry there is
    again: date | None = None     # the day logging started again, when the record broke off before it
    back: int | None = None       # the weeks looked back over, when entries of the same run are older than that
    walk: Walk | None = None      # what the days and the status are read from: none where the pace does not lead to the target


def window(today: date, since: date | None = None) -> int:
    """The days a pace looks back over: since that day, at least 6 weeks and at most 26."""
    return LEAST_DAYS if since is None else min(MOST_DAYS, max(LEAST_DAYS, (today - since).days))


def held(points: Sequence[tuple[date, float]], today: date, since: date | None = None) -> list[tuple[date, float]]:
    """The readings a pace is worked out from, in the one order, each on its effective date."""
    aged = [(metrics.on_or_before(d, today), float(v)) for d, v in metrics.in_order(list(points), today)]
    run = set(day_rules.current_run([d for d, _ in aged], today))
    start = today - timedelta(days=window(today, since))
    return [(d, v) for d, v in aged if d in run and d >= start]


def pace(points: Sequence[tuple[date, float]], today: date, since: date | None = None) -> Pace | None:
    return _pace(held(points, today, since), today)


def _pace(readings, today: date) -> Pace | None:
    line = metrics.line(readings)
    if line is None:
        return None
    x0, slope, intercept, ys = line
    return Pace(slope, intercept + slope * (today - x0).days, len(ys))


def ahead(points: Sequence[tuple[date, float]], today: date, target: float, lower: bool, *, best: int = 0,
          since: date | None = None) -> Ahead:
    points = list(points)
    if not points:
        return Ahead("nothing")
    days = sorted({metrics.on_or_before(d, today) for d, _ in points})
    readings = held(points, today, since)
    if not readings:
        return Ahead("silent", latest=days[-1])
    run = day_rules.current_run(days, today)
    entry_days = len({d for d, _ in readings})
    over = (readings[-1][0] - readings[0][0]).days + 1
    line = _pace(readings, today)
    all_of_it = run[0] == readings[0][0]
    found = Ahead(None, line and line.per_day, line and line.now, len(readings), entry_days, over,
                  (today - readings[0][0]).days, latest=days[-1],
                  again=run[0] if all_of_it and run[0] != days[0] else None,
                  back=None if all_of_it else window(today, since) // 7)
    if entry_days < ENTRY_DAYS or over < OVER_DAYS:
        return replace(found, why="few")
    # Worked out as if every goal points up: one that points down is turned over, and turned back at the end.
    up = -1 if lower else 1
    xy = [((d - readings[0][0]).days, up * v) for d, v in readings]
    return _days_ahead(found, xy, up * line.per_day, up * target, up, today, up * best)


def _days_ahead(found: Ahead, xy: list[tuple[int, float]], per_day: float, target: float, up: int, today: date,
                best: int) -> Ahead:
    long, limit = found.history, TIMES_AHEAD * found.history
    size = min(STRETCH, long // STRETCHES)
    held: dict[int, list[float]] = {}
    for x, y in xy:
        held.setdefault((long - x) // size, []).append(y)
    ends = sorted(((n, mean(ys)) for n, ys in held.items()), reverse=True)  # how many stretches ago, the oldest first
    if len(ends) < 3:
        return replace(found, why="bunched")
    # How far each stretch lands from the pace, the line of all the readings. One with nothing before it is held to the last
    # that has something, over the longer way.
    free = len(ends) - 2
    off = sum((b - a - per_day * size * (m - n)) ** 2 / (m - n) for (m, a), (n, b) in zip(ends, ends[1:])) / free
    since = ends[-1][0] + 0.5
    now = ends[-1][1] + per_day * size * since

    # A best of 28 days stands off the line, on its own side. The middle day aims at how far it does as a rule, the first
    # day at the most helpful it has been.
    past = _bests_past(xy, per_day, long, best)
    aim, soonest_aim = (target - best * max(0.0, best * far) for far in (mean(past), max(past)))
    found = replace(found, now=up * (now + target - aim))
    if round(per_day * 7, 2) <= 0:
        return replace(found, why="away")
    walk = Walk(now, per_day, aim, off, ends[0][0] - ends[-1][0], since, size, free)

    def arrives(side: int, at: float, slower: float = 0.0) -> int | None:
        """The first day ahead on which that edge of the likely stands at the aim."""
        return next((h for h in range(limit + 1) if walk.stands(h, T_1_IN_10, side, slower) >= at), None)

    def day(h: int | None) -> date | None:
        return None if h is None else today + timedelta(days=h)

    first, middle = arrives(1, soonest_aim), max(0, math.ceil(round((aim - now) / per_day, 6)))
    if middle > limit:
        return replace(found, why="far", first=day(first), walk=walk)
    last = None if best and long < BEST_LAST_DAYS else arrives(-1, aim, SLOWER)
    return replace(found, first=day(middle if first is None else min(first, middle)), middle=day(middle),
                   last=None if last is None else day(max(last, middle)), walk=walk)


def _bests_past(points: list[tuple[int, float]], per_day: float, long: int, side: int) -> list[float]:
    """How far off the line the best of 28 days has stood, once a week through the history. side: the best's own."""
    mx, my = mean(x for x, _ in points), mean(y for _, y in points)
    out = []
    for n in range(points[0][0] + metrics.RECENT_BEST_DAYS - 1, long + 1, 7):
        near = [y for x, y in points if n - metrics.RECENT_BEST_DAYS < x <= n]
        if near:
            out.append(side * max(side * y for y in near) - (my + per_day * (n - mx)))
    return out or [0.0]


def status(found: Ahead, today: date, by: date, set_on: date, short: float | None, small: float, *,
           kind: str, arrives: bool, lately: str | None) -> str:
    """Where a target not yet reached stands against the person's own date: behind when the chance to be there by then is
    under 1 in 4. There is none once the date is past, nor for a pace that is flat or goes the other way.

    A goal in its first 4 weeks is never behind: the weeks before it are not held against it. Nor is one with too few
    entries for a day: it is on track where the line so far arrives by the date, else there is not enough data.
    arrives: the line stands at the target, or past it, on the date. short, small, kind and lately are not read: they are
    what the rules by kind of goal went by, and services/goals.py still hands them over."""
    if found.per_day is None:
        return "not enough data"
    left, walk = (by - today).days, found.walk
    if found.why in ("few", "bunched"):  # too little to call anyone behind
        return "on track" if arrives and left >= 0 else "not enough data"
    if walk and left >= 0 and walk.stands(left, T_1_IN_4, 1) >= walk.aim:
        return "on track"
    return "not enough data" if (today - set_on).days < YOUNG_DAYS else "behind"


def _n(n: int, one: str, many: str) -> str:
    return f"{formatting.show(n, 'count')} {one if n == 1 else many}"


def tells_nothing(found: Ahead, today: date) -> bool:
    """A first day with no last day, nearer than a third of the way to the middle day (or, with no middle day, to the
    furthest a day is given): it rules out next to nothing, and sounds like a hope. On made-up people the true day came
    by twice as far off as such a first day for 4 in 100 body weights, 3 lifts, 3 waists and 1 run time. Of the first days
    alone that are said it is 48, 21, 30 and 12. It holds one back for 6 in 100 people with a body weight goal, 14 with a
    waist, 42 with a lift and 62 with a time."""
    if found.first is None or found.last is not None:
        return False
    middle = (found.middle - today).days if found.middle else TIMES_AHEAD * found.history + 1
    return (found.first - today).days < NEAR * middle


def said(found: Ahead, today: date, state: str | None = None, asked: date | None = None) -> str:
    """The range in one sentence, or why there is none. state: status()'s word, for a goal. Where that is not enough data
    and there are days enough, the goal is in its first 4 weeks, and a second sentence says so."""
    words = _said(found, today, state, asked or today)
    if state == "not enough data" and found.why in (None, "far"):
        words += f" This goal is under {YOUNG_DAYS // 7} weeks old: too early to call it on track or behind."
    return words


def _said(found: Ahead, today: date, state: str | None, asked: date) -> str:
    day = lambda d: formatting.day(d, asked)  # noqa: E731
    pace = "so far" if found.history <= LEAST_DAYS else f"of the last {_n(round(found.history / 7), 'week', 'weeks')}"
    if found.why == "nothing":
        return "Nothing logged yet, so no day can be given."
    if found.why == "silent":
        return f"Nothing logged since {day(found.latest)}, so no day can be given."
    if found.why == "few":
        weeks = found.over // 7
        have = f"{'is' if found.entry_days == 1 else 'are'} {_n(found.entry_days, 'day', 'days')}"
        have += f" over {_n(weeks, 'week', 'weeks')}" if weeks else ""
        since = f" Counted from {day(found.again)}, when logging started again." if found.again else \
            f" Counted over the last {found.back} weeks." if found.back else ""
        return (f"Too early to give a day. It takes entries on {ENTRY_DAYS} days over {OVER_DAYS // 7} weeks: so far there "
                f"{have}.{since}")
    if found.why == "bunched":
        return "Too early to give a day. The entries stand too close together to show a pace over the weeks."
    if found.why == "away":
        if state == "not enough data":
            return f"Too early to give a day. This goal is under {YOUNG_DAYS // 7} weeks old."
        return f"At the pace {pace} it is not reached: it is not moving towards the target."
    if found.first is None:
        weeks = found.history // 7
        return (f"Too far off to give a day. There are {_n(weeks, 'week', 'weeks')} of entries, and a day is given at "
                f"most {_n(TIMES_AHEAD * weeks, 'week', 'weeks')} ahead.")
    if tells_nothing(found, today):
        return (f"At the pace {pace} no day can be given yet: it could come soon or a long way off. A steady pace over more "
                "weeks would narrow it down.")
    if found.last is None:
        soon = "it may be reached any day now" if found.first == today else \
            f"it is reached on {day(found.first)} at the soonest"
        return f"At the pace {pace} {soon}. How late it can be is not clear yet."
    if found.first == today:
        return f"At the pace {pace} it may be reached any day now, and most likely by {day(found.last)}."
    if found.first == found.last:
        return f"At the pace {pace} it is most likely reached on {day(found.first)}."
    return f"At the pace {pace} it is most likely reached between {day(found.first)} and {day(found.last)}."


def lately(points: Sequence[tuple[date, float]], today: date, found: Ahead, lower: bool, small: float) -> str | None:
    """What the last 6 weeks did, where that and the goal's pace point different ways and stand further apart over those
    weeks than half the thing's small change. From the two paces alone. Half: on made-up lifts still rising it is said of
    4 in 100, and of 8 in 10 that have stood still for 6 weeks. The whole small change would be said of 2 in 10."""
    trend = pace(points, today)
    if trend is None or found.per_day is None:
        return None
    up = -1 if lower else 1
    now, whole = (up * p * LEAST_DAYS for p in (trend.per_day, found.per_day))  # over the 6 weeks, towards the target
    least = TELLS * small
    if abs(now - whole) <= least:
        return None
    if abs(now) <= least:
        return FLAT
    if now < 0 < whole:
        return AWAY
    return TOWARDS if whole <= 0 < now else None
