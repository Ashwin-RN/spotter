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
      bunched   enough entries, but no two stretches of them that each show a pace
      away      the pace is flat, or goes the other way, however near the target its readings have come
      far       the middle day is further off than twice the history. first may still be given
    best: the measure is the best of 28 days (a lift, a time over a distance), so one good day reaches the target: the side
    of its line a best stands on, as BEST has it for a kind of goal. 0: no best.
status(found, today, by, set_on, short, small, *, kind, arrives, lately) -> str
    on track, behind or not enough data for a target not yet reached. LATE holds which rules a kind of goal goes by.
tells_nothing(found, today) -> bool
    True for a first day alone that comes too near to narrow anything: no day is said. The status still reads it.
said(found, today, state=None, asked=None) -> str
    The answer in one sentence. A pace over more than 6 weeks is said with its weeks. asked: the day it is read on, when that
    is later than today: the days are written as they are on that one.
lately(points, today, found, lower, small) -> str | None
    One more sentence, for a goal whose last 6 weeks tell another story than its pace: flat, away or towards the target.

since is the day the goal was set. The readings read are those since the record last broke off
(day_rules.current_run), from that day on, but at least the last 6 weeks and at most the last 26.

How far the days stand apart is how much the pace of one stretch of 4 weeks differs from the next (a third of a history
under 12 weeks), less what the wobble of single readings makes of it. People slow down, so the last day is worked out
at a pace 40% slower. Both days also hold the day that the last stretch's own pace gives. Measured on made-up people on
24 December 2026: docs/contracts/figures-phase-1.md, 1g."""
import math
from collections.abc import Sequence
from dataclasses import dataclass, replace
from datetime import date, timedelta
from statistics import mean, variance

from app import day_rules, formatting, metrics

MOST_DAYS = 182                     # the longest history a pace is worked out from
LEAST_DAYS = metrics.PROJECTION_DAYS  # and the shortest, where there is that much
ENTRY_DAYS, OVER_DAYS = 6, 28       # the least a day is given on: entries on 6 days, over 4 weeks
STRETCH, STRETCH_FROM = 28, 84      # a stretch in days, and the history from which it is that long
EDGE = 3                            # the oldest stretch takes in up to this many days, less 1, left over before it
SLOWER = 0.4                        # the last day's pace is this much slower
TIMES_AHEAD = 2                     # no day is given further off than this many times the history
BEST_LAST_DAYS = 84                 # a last day for the best of 28 days takes this much history
YOUNG_DAYS = 28                     # a goal younger than this is never behind
NEAR = 1 / 3                        # of the way to the middle day: a first day alone nearer than this is not said
TELLS = 0.5                         # of a small change: the least the last 6 weeks must differ by to be said (lately)
FLAT, AWAY, TOWARDS = (f"It has {did} the last {LEAST_DAYS // 7} weeks." for did in (  # what lately() says
    "been flat for", "moved away from the target over", "moved towards the target over"))
HELD = (8, 10)                      # the two days are meant to hold the true one 8 times in 10
T90 = (3.078, 1.886, 1.638, 1.533, 1.476, 1.440, 1.415, 1.397, 1.383, 1.372, 1.363, 1.356)  # 8 in 10, by degrees of freedom


@dataclass(frozen=True)
class Late:
    """Which late middle days make a kind of goal behind. A first day after the date, and a pace that is flat or goes the
    other way, make every kind behind."""
    far: bool    # later than the date by over half the time left
    still: bool  # later than the date at all, or too far off to give, and the last 6 weeks were flat or went the other way


# Beside each row: of people exactly on pace, how many were told behind where it was worst (24 and 25 December 2026, made-up
# people at 5 points of goals of 2 months, 3 months and 1 year). The most is 10 in 100 for body weight, 15 for the rest.
LATE = {
    "lift": Late(far=True, still=True),           # 11.0% of 2,873. A smaller run, 290 people, gave 16.2% at the same point
    "cardio_best": Late(far=True, still=True),    # 11.1% of 2,969
    "bodyweight": Late(far=True, still=False),    # 7.3% of 3,000. With still: 12.2%
    "measurement": Late(far=False, still=False),  # 7.5% of 3,000, a waist once a week. With far: 23.0%. With both: 27.9%
}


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
    size, parts = _stretches(xy, long)
    if not parts:
        return replace(found, why="bunched")

    fits, left_over, free = [], 0.0, 0
    for part in parts:
        b, mx, my, sxx = _fit(part)
        fits.append((b, sxx))
        left_over += sum((y - my - b * (x - mx)) ** 2 for x, y in part)
        free += len(part) - 2
    wobble = left_over / free  # what single readings do around their own stretch's line
    varies = max(0.0, variance([b for b, _ in fits]) - mean([wobble / sxx for _, sxx in fits]))
    z = T90[min(len(T90), max(2, len(parts) - 1)) - 1]

    # Where the line stands today: from the last stretch, at its own pace as far as that pace is known.
    last = parts[0] if parts[0][-1][0] > long - size else xy[-3:]
    b, mx, my, sxx = _fit(last)
    own = 1 / (1 + (wobble / sxx) / (varies + 1e-12)) if len(last) >= 4 and sxx else 0.0
    now = my + (per_day * (1 - own) + b * own) * (long - mx)
    unsure_now = wobble / len(last)
    unsure_pace = wobble / _fit(xy)[3] + varies * min(1, 2 * size / long)

    def arrives(side: int, at: float, aim: float) -> int | None:
        """The first day ahead on which the edge of the likely stands at the aim. side: 1 the good edge, -1 the poor one."""
        for h in range(1, limit + 1):
            away = z * math.sqrt(unsure_now + unsure_pace * h * h + varies * min(h * h, 2 * size * h))
            if now + at * h + side * away >= aim:
                return h
        return None

    # A best of 28 days stands off the line, on its own side. The middle day aims at how far it does as a rule, the first
    # day at the most helpful it has been.
    past = _bests_past(xy, long, best)
    aim, soonest_aim = (target - best * max(0.0, best * off) for off in (mean(past), max(past)))
    found = replace(found, now=up * (now + target - aim))
    if round(per_day * 7, 2) <= 0:
        return replace(found, why="away")
    first = 0 if now >= soonest_aim else arrives(1, per_day, soonest_aim)
    middle = max(0, math.ceil(round((aim - now) / per_day, 6)))
    if middle > limit:
        return replace(found, why="far", first=None if first is None else today + timedelta(days=first))
    late = arrives(-1, per_day * (1 - SLOWER), aim)
    lately = _fit(parts[0])[0]
    alone = (target - now) / lately if lately > 1e-9 else math.inf  # the day the last stretch's own pace gives
    first = middle if first is None else min(first, middle)
    if alone < math.inf:
        first = min(first, max(0, math.ceil(alone)))
    if late is None or alone > limit or (best and long < BEST_LAST_DAYS):
        late = None
    else:
        late = max(late, middle, math.ceil(alone))
    return replace(found, first=today + timedelta(days=first), middle=today + timedelta(days=middle),
                   last=None if late is None else today + timedelta(days=late))


def _fit(points: list[tuple[int, float]]) -> tuple[float, float, float, float]:
    """(the slope, the mean day, the mean value, the spread of the days) of a least-squares line."""
    mx, my = mean(x for x, _ in points), mean(y for _, y in points)
    sxx = sum((x - mx) ** 2 for x, _ in points)
    return (sum((x - mx) * (y - my) for x, y in points) / sxx if sxx else 0.0), mx, my, sxx


def _stretches(points: list[tuple[int, float]], long: int) -> tuple[int, list]:
    """(a stretch's length in days, the stretches that show a pace of their own, the newest first), counted back from
    today: 4 weeks from a history of 12 weeks on, else a third of it. A thing logged too seldom for those takes longer
    ones: thirds, then halves, then halves of the days from its first entry to its last. None when fewer than 2 show a
    pace, with 3 entries over at least half their length."""
    final = points[-1][0]
    for size, end in [(STRETCH, long)] * (long >= STRETCH_FROM) + [(long // 3, long), (long // 2, long), (final // 2, final)]:
        count, out = end // size, []
        for n in range(count):
            lo, hi = end - (n + 1) * size, end - n * size
            if n == count - 1 and lo < EDGE:
                lo = -1  # the first reading, and a day or two that whole numbers leave over
            part = [(x, y) for x, y in points if lo < x <= hi]
            if len(part) >= 3 and part[-1][0] - part[0][0] >= size / 2:
                out.append(part)
        if len(out) >= 2:
            return size, out
    return 0, []


def _bests_past(points: list[tuple[int, float]], long: int, side: int) -> list[float]:
    """How far off the line the best of 28 days has stood, once a week through the history. side: the best's own."""
    b, mx, my, _ = _fit(points)
    out = []
    for n in range(points[0][0] + metrics.RECENT_BEST_DAYS - 1, long + 1, 7):
        near = [y for x, y in points if n - metrics.RECENT_BEST_DAYS < x <= n]
        if near:
            out.append(side * max(side * y for y in near) - (my + b * (n - mx)))
    return out or [0.0]


def status(found: Ahead, today: date, by: date, set_on: date, short: float | None, small: float, *,
           kind: str, arrives: bool, lately: str | None) -> str:
    """Where a target not yet reached stands against the person's own date. behind when any of these holds:

    - even the first day is after the date
    - the pace is flat or goes the other way
    - the middle day is late, by the rules LATE holds for the kind of goal
    - no day at all can be given, the date is further off than one can be, and the line is short of the plan line by more
      than a small change

    A goal in its first 4 weeks is never behind: the weeks before it are not held against it. Nor is one with too few
    entries for a day: it is on track where the line so far arrives by the date, else there is not enough data.
    short: how far found.now is from the plan line today, positive when it is short of it. small: the thing's small change.
    arrives: the line stands at the target, or past it, on the date. lately: what lately() says, so that the status and
    the sentence tell one story of the last 6 weeks."""
    if found.per_day is None:
        return "not enough data"
    if found.why in ("few", "bunched"):  # too little to call anyone behind
        return "on track" if arrives and by >= today else "not enough data"
    limit = today + timedelta(days=TIMES_AHEAD * found.history)
    past = limit + timedelta(days=1)  # a day that can not be given is at least this far off
    first, middle = found.first or past, found.middle or past
    late, still = LATE[kind], lately in (FLAT, AWAY)
    if found.why == "away" or late.still and still and (found.middle is None or middle > by):
        behind = True
    elif found.first is None and by > limit:
        behind = short is not None and short > small
    else:
        behind = first > by or late.far and (middle - by).days > (by - today).days / 2
    if not behind:
        return "on track"
    return "not enough data" if (today - set_on).days < YOUNG_DAYS else "behind"


def _n(n: int, one: str, many: str) -> str:
    return f"{formatting.show(n, 'count')} {one if n == 1 else many}"


def tells_nothing(found: Ahead, today: date) -> bool:
    """A first day with no last day, nearer than a third of the way to the middle day (or, with no middle day, to the
    furthest a day is given): it rules out next to nothing, and sounds like a hope. On made-up people the true day came
    by twice as far off as such a first day for 5 in 100 body weights, 2 waists, 7 run times and 11 lifts. Of the first
    days alone that are said it is 38 to 47 in 100."""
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
