"""The day a goal may be reached: from how a person's own record has moved, a first day and a last day, or a plain
reason why no day can be given.

Pure: no database, no clock. Readings are (date, value) pairs, today is the caller's.

pace(points, today, since=None) -> Pace | None
    A straight line through the readings held() gives. Since the day a goal was set it is the goal's pace, what its card
    says; with no since it is the last 6 weeks, a lift's trend. None with fewer than 4 readings, or all on 1 day.
ahead(points, today, target, lower, *, best=0, since=None, places=2, every=None) -> Ahead
    When the target may be reached, going by those readings. first and last are meant to hold 8 in 10, middle is between
    them. why says what no day rests on:
      nothing   nothing logged
      silent    nothing logged for longer than a break (day_rules.break_after)
      few       entries on fewer than 6 days, or over less than 4 weeks
      bunched   enough entries, but in fewer than 3 stretches of the history
      away      the measure stands no nearer the target twice the history ahead than it does today, however near its
                readings have come
      far       the middle day is further off than twice the history. first may still be given
      order     its figures are places in an order and no amounts, as grades are: said by who asks, and never by ahead
    best: the measure is the best of 28 days (a lift, a time over a distance), so one good day reaches the target: the side
    of the level a best stands on, as BEST has it for a kind of goal. 0: no best. places: the decimals its pace a week is
    said at. One that is 0 at them is flat. every: each day it was logged, where the points are not all of them: a record is
    silent, or breaks off, by those.
status(found, today, by, set_on, arrives) -> str
    on track, behind or not enough data for a target not yet reached: behind when the person's date is past, or the chance
    to be there by it is under 1 in 4. One rule for every kind of goal.
stands(found, today, day, target, lower) -> float | None
    Where the measure stands on a day to come. None for a day that is past.
line_to(found, today, day, target, lower) -> float | None
    What the line a chart draws to that day moves by a day. It meets the target on the middle day.
tells_nothing(found, today) -> bool
    True for a first day alone that comes too near to narrow anything: no day is said.
going_by(history) -> str
    The opening words of what is said of the days ahead: the entries it goes by.
said(found, today, state=None, asked=None, what="day") -> str
    The answer in one sentence, opened by going_by. A history over more than 6 weeks is said with its weeks. asked: the day
    it is read on, when that is later than today: the days are written as they are on that one. what: what was asked for, a
    day or a figure by one: with too few entries there is neither. Of a first day with no last one the middle day is said
    too, where there is one: the day by which the chance is 1 in 2.
lately(points, today, found, lower, small) -> str | None
    One more sentence, for a goal whose last 6 weeks tell another story than its pace: flat, away or towards the target.

since is the day the goal was set. The readings read are those since the record last broke off
(day_rules.current_run), from that day on, but at least the last 6 weeks and at most the last 26.

The days ahead and the status are one chance, read off a local linear trend (Durbin and Koopman, Time Series Analysis by
State Space Methods, 2nd edition, 2012): where the person stands is a level that wanders, moved on each day by a pace. It is
told as two stories, one in which the pace holds and one in which it moves, and each counts by how well it told every reading
from the ones before it. So a stall that carries on is read as a new pace. A reading far from where it was looked for counts
for less (Huber, Robust Statistics, 1981), so one light day is not. The pace a card says is another figure: the straight line
through the same readings, which is what has been. Measured on made-up people on 25 December 2026:
docs/contracts/figures-phase-1.md, 1g."""
import math
from collections.abc import Sequence
from dataclasses import dataclass, replace
from datetime import date, timedelta
from statistics import NormalDist, fmean, mean

from app import day_rules, formatting, metrics

MOST_DAYS = 182                     # the longest history a pace is worked out from
LEAST_DAYS = metrics.PROJECTION_DAYS  # and the shortest, where there is that much
ENTRY_DAYS, OVER_DAYS = 6, 28       # the least a day is given on: entries on 6 days, over 4 weeks
STRETCH, STRETCHES = 28, 4          # a stretch is this share of the history, and never longer than so many days
# The two stories of a history, by how far the pace itself moves over it: it holds, or it is free to move. In both the level
# wanders. Each is a variance over the whole history, as so many times the variance of one reading.
PACE_MOVES, LEVEL_WANDERS = (0.0, 1000.0), 2.0
FAR = 1.5                           # a reading further than this many swings from where it was looked for counts for less:
                                    # Huber's limit, as huber() in R's MASS package has it
SLOWER = 0.1                        # the last day's pace makes this much less of the way
TIMES_AHEAD = 2                     # no day is given further off than this many times the history
BEST_LAST_DAYS = 84                 # a last day for the best of 28 days takes this much history
YOUNG_DAYS = 28                     # a goal younger than this is never behind
NEAR = 1 / 3                        # of the way to the middle day: a first day alone nearer than this is not said
TELLS = 0.5                         # of a small change: the least the last 6 weeks must differ by to be said (lately)
FLAT, AWAY, TOWARDS = (f"It has {did} the last {LEAST_DAYS // 7} weeks." for did in (  # what lately() says
    "been flat for", "moved away from the target over", "moved towards the target over"))
HELD = (8, 10)                      # the two days are meant to hold the true one 8 times in 10
BEHIND = (1, 4)                     # a goal is behind when the chance to be there by its date is under 1 in 4


# The kinds that go by a best of 28 days, and the side of the level it stands on, whichever way the level goes: 1 the
# highest, -1 the lowest.
BEST = {"lift": 1, "cardio_best": -1}
NO_LATEST = "How late it can be is not clear yet."


@dataclass(frozen=True)
class Pace:
    per_day: float  # signed, unrounded
    now: float      # the line today
    points: int     # the readings it goes through

    @property
    def per_week(self) -> float:
        return self.per_day * 7


@dataclass(frozen=True)
class Story:
    """One way the readings may have come about, as the Kalman filter leaves it on the day of the last one."""
    level: float
    per_day: float
    spread: tuple[float, float, float]  # how unsure the level is, the two together, and the pace
    moves: float                        # what a day adds to the pace's variance, and to the level's
    wanders: float
    swing: float                        # how far one reading stands off the level, as a rule
    told: float                         # how well it told each reading from those before it: a log likelihood
    off: tuple[tuple[int, float], ...]  # each day read, and how far its reading stood from where it was looked for that day


@dataclass(frozen=True)
class Walk:
    """The way ahead, up being towards the target: the stories, each counted by how well it told the readings."""
    stories: tuple[tuple[float, Story], ...]
    since: int      # the days from the last reading to today
    aim: float      # where the level stands when the target is reached

    @property
    def now(self) -> float:
        return sum(share * (told.level + told.per_day * self.since) for share, told in self.stories)

    def chance(self, h: int, aim: float, slower: float = 0.0) -> float:
        """How likely the level is to stand at the aim h days ahead. slower: the share of a day's pace that is taken off
        the way to the target, whichever way the pace goes."""
        n = self.since + h
        out = 0.0
        for share, told in self.stories:
            (a, b, c), line = told.spread, told.level + told.per_day * n - slower * abs(told.per_day) * h
            wide = math.sqrt(a + 2 * n * b + n * n * c + told.moves * n ** 3 / 3 + told.wanders * n)
            out += share * NormalDist(line, wide).cdf(aim)
        return 1 - out

    def at(self, h: int) -> float:
        """Where the level stands h days ahead, as likely above as below."""
        lines = [told.level + told.per_day * (self.since + h) for _, told in self.stories]
        low, high = min(lines), max(lines)
        for _ in range(40):
            mid = (low + high) / 2
            low, high = (mid, high) if self.chance(h, mid) > 0.5 else (low, mid)
        return (low + high) / 2


@dataclass(frozen=True)
class Ahead:
    why: str | None = None
    per_day: float | None = None  # pace()'s own
    now: float | None = None      # where the measure stands today: the level, and for a best, how far a best stands past it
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
    walk: Walk | None = None      # what the days, the status and the line ahead are read from: none with too few entries


def window(today: date, since: date | None = None) -> int:
    """The days a pace looks back over: since that day, at least 6 weeks and at most 26."""
    return LEAST_DAYS if since is None else min(MOST_DAYS, max(LEAST_DAYS, (today - since).days))


def held(points: Sequence[tuple[date, float]], today: date, since: date | None = None,
         every: Sequence[date] | None = None) -> list[tuple[date, float]]:
    """The readings a pace is worked out from, in the one order, each on its effective date. every: as ahead has it."""
    aged = [(metrics.on_or_before(d, today), float(v)) for d, v in metrics.in_order(list(points), today)]
    run = set(day_rules.current_run([d for d, _ in aged] if every is None else every, today))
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
          since: date | None = None, places: int = 2, every: Sequence[date] | None = None) -> Ahead:
    points = list(points)
    if not points:
        return Ahead("nothing")
    days = sorted({metrics.on_or_before(d, today) for d in ((d for d, _ in points) if every is None else every)})
    readings = held(points, today, since, days)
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
    return _days_ahead(found, xy, up * target, up, today, up * best, places)


def _days_ahead(found: Ahead, xy: list[tuple[int, float]], target: float, up: int, today: date, best: int,
                places: int) -> Ahead:
    long, limit = found.history, TIMES_AHEAD * found.history
    size = min(STRETCH, long // STRETCHES)
    if len({(long - x) // size for x, _ in xy}) < 3:
        return replace(found, why="bunched")
    days: dict[int, list[float]] = {}  # one reading a day: a second one on it is no second witness
    for x, y in xy:
        days.setdefault(x, []).append(y)
    readings = sorted((x, fmean(ys)) for x, ys in days.items())
    stories = []
    for moves in PACE_MOVES:  # told twice: how far the readings swing, then with the far ones counting for less
        plain = _story(readings, moves / long ** 3, LEVEL_WANDERS / long)
        stories.append(_story(readings, moves / long ** 3, LEVEL_WANDERS / long, FAR * plain.swing))
    most = max(story.told for story in stories)
    shares = [math.exp(story.told - most) for story in stories]
    shares = [share / sum(shares) for share in shares]

    # A best of 28 days stands off the level, on its own side. The middle day aims at how far it does as a rule, the first
    # day at the most helpful it has been.
    past = _bests_past([(told[0][0], sum(share * off for share, (_, off) in zip(shares, told)))
                        for told in zip(*(story.off for story in stories))], long, best)
    aim, soonest_aim = (target - best * max(0.0, best * far) for far in (mean(past), max(past)))
    walk = Walk(tuple(zip(shares, stories)), long - xy[-1][0], aim)
    found = replace(found, now=up * (walk.now + target - aim), walk=walk)
    if round((walk.at(limit) - walk.at(0)) / limit * 7, places) <= 0:  # by the week, as a pace is said
        return replace(found, why="away")

    def arrives(chance: float, at: float, after: int | None = 0, slower: float = 0.0) -> int | None:
        """The first day ahead, from that one on, on which the chance to stand there is this."""
        ahead_of = () if after is None else range(after, limit + 1)
        return next((h for h in ahead_of if walk.chance(h, at, slower) >= chance), None)

    def day(h: int | None) -> date | None:
        return None if h is None else today + timedelta(days=h)

    # Each day is looked for from the one before it: what is likely by a day was possible by then.
    first = arrives((1 - HELD[0] / HELD[1]) / 2, soonest_aim)
    middle = arrives(0.5, aim, first)
    if middle is None:
        return replace(found, why="far", first=day(first))
    last = None if best and long < BEST_LAST_DAYS else arrives((1 + HELD[0] / HELD[1]) / 2, aim, middle, SLOWER)
    return replace(found, first=day(first), middle=day(middle), last=day(last))


def _story(readings: list[tuple[int, float]], moves: float, wanders: float, most: float = math.inf) -> Story:
    """The readings, one a day in order, gone through: a level and a pace, each put right by how far the next one lands.
    The Kalman filter of a local linear trend, in variances of one reading, which is itself worked out from all the misses.
    moves and wanders: what a day adds to the variance of the pace, and of the level. most: how far a reading may miss, in
    its own unit, and still count in full. One further off is taken as a rougher reading, by just as much as it is further."""
    (was, level), pace = readings[0], 0.0
    a, b, c = 1.0, 0.0, 1e6  # nothing is known of the pace yet
    missed, wide, off = 0.0, 0.0, []
    for x, y in readings[1:]:
        t, was = x - was, x
        level += pace * t
        a, b, c = (a + 2 * t * b + t * t * c + moves * t ** 3 / 3 + wanders * t, b + t * c + moves * t * t / 2, c + moves * t)
        miss = y - level
        off.append((x, miss / math.sqrt(a + 1)))  # where it was looked for is unsure too: made as wide as one reading swings
        whole = max(a + 1, (miss / most) ** 2)
        missed, wide = missed + miss * miss / whole, wide + math.log(whole)
        level, pace = level + miss * a / whole, pace + miss * b / whole
        a, b, c = a - a * a / whole, b - a * b / whole, c - b * b / whole
    free = len(readings) - 2
    one = max(missed / free, 1e-9)  # the variance of one reading
    return Story(level, pace, (a * one, b * one, c * one), moves * one, wanders * one, math.sqrt(one),
                 -(free * math.log(one) + wide) / 2, tuple(off))


def _bests_past(off: list[tuple[int, float]], long: int, side: int) -> list[float]:
    """How far off the level the best of 28 days has stood, once a week through the history, each reading against the level
    of its own day: a climb behind it, or a slide, is no swing. side: the best's own."""
    windows = ([side * y for x, y in off if n - metrics.RECENT_BEST_DAYS < x <= n]
               for n in range(metrics.RECENT_BEST_DAYS - 1, long + 1, 7))
    return [side * max(near) for near in windows if near] or [0.0]


def status(found: Ahead, today: date, by: date, set_on: date, arrives: bool) -> str:
    """Where a target not yet reached stands against the person's own date: behind when the chance to be there by then is
    under 1 in 4. There is none once the date is past, nor for a measure that is flat or goes the other way.

    A goal in its first 4 weeks is never behind: the weeks before it are not held against it. Nor is one with too few
    entries for a day: it is on track where the line so far arrives by the date, else there is not enough data.
    arrives: the line stands at the target, or past it, on the date."""
    left, walk = (by - today).days, found.walk
    if left < 0:  # a fact, and no forecast
        return "behind"
    if walk is None:  # too little to call anyone behind
        return "on track" if arrives and found.per_day is not None else "not enough data"
    if found.why != "away" and walk.chance(left, walk.aim) >= BEHIND[0] / BEHIND[1]:
        return "on track"
    return "not enough data" if (today - set_on).days < YOUNG_DAYS else "behind"


def line_to(found: Ahead, today: date, day: date, target: float, lower: bool) -> float | None:
    """What the line a chart draws ahead moves by a day, on its way to where the measure stands on that day: on the middle
    day that is the target. The straight line's own with no days ahead worked out, or none to go."""
    left = (day - today).days
    if found.walk is None or left < 1:
        return found.per_day
    return (stands(found, today, day, target, lower) - found.now) / left


def stands(found: Ahead, today: date, day: date, target: float, lower: bool) -> float | None:
    """Where the measure stands on a day to come, as likely above as below. By the straight line where no days ahead were
    worked out. None for a day that is past, and with no line."""
    left, walk = (day - today).days, found.walk
    if found.per_day is None or left < 0:
        return None
    if walk is None or left == 0:
        return found.now + found.per_day * left
    return target + (-1 if lower else 1) * (walk.at(left) - walk.aim)


def going_by(history: int) -> str:
    """The opening words of what is said of the days ahead: what it goes by. history: Ahead's own."""
    weeks = "the entries so far" if history <= LEAST_DAYS else f"the last {_n(round(history / 7), 'week', 'weeks')}"
    return f"Going by {weeks}"


def _n(n: int, one: str, many: str) -> str:
    return f"{formatting.show(n, 'count')} {one if n == 1 else many}"


def tells_nothing(found: Ahead, today: date) -> bool:
    """A first day with no last day, nearer than a third of the way to the middle day (or, with no middle day, to the
    furthest a day is given): it rules out next to nothing, and sounds like a hope. On made-up people the true day came
    by twice as far off as such a first day for 8 in 100 body weights, 4 lifts, 5 waists and 1 run time. Of the first days
    alone that are said it is 44, 17, 32 and 1. It holds one back for 12 in 100 people with a body weight goal, 16 with a
    waist, 41 with a lift and 57 with a time."""
    if found.first is None or found.last is not None:
        return False
    middle = (found.middle - today).days if found.middle else TIMES_AHEAD * found.history + 1
    return (found.first - today).days < NEAR * middle


def said(found: Ahead, today: date, state: str | None = None, asked: date | None = None, what: str = "day",
         none: str = "Nothing", entries: str = "entries") -> str:
    """The range in one sentence, or why there is none. state: status()'s word, for a goal. Where that is not enough data
    and there are days enough, the goal is in its first 4 weeks, and a second sentence says so. none: how it is said that
    there is no entry of it, for a thing that not every entry counts for. entries: what those that count are called."""
    words = _said(found, today, state, asked or today, what, none, entries)
    if state == "not enough data" and found.why in (None, "far"):
        words += f" This goal is under {YOUNG_DAYS // 7} weeks old: too early to say whether it comes by its date."
    return words


def _said(found: Ahead, today: date, state: str | None, asked: date, what: str, none: str, entries: str) -> str:
    day = lambda d: formatting.day(d, asked)  # noqa: E731
    begins = going_by(found.history)
    if found.why == "nothing":
        return f"{none} logged yet, so no {what} can be given."
    if found.why == "silent":
        return f"{none} logged since {day(found.latest)}, so no {what} can be given."
    if found.why == "order":
        return "No day is given for a grade: grades have an order, and no distance from one to the next."
    if found.why == "few":
        weeks = found.over // 7
        have = f"{'is' if found.entry_days == 1 else 'are'} {_n(found.entry_days, 'day', 'days')}"
        have += f" over {_n(weeks, 'week', 'weeks')}" if weeks else ""
        since = f" Counted from {day(found.again)}, when logging started again." if found.again else \
            f" Counted over the last {found.back} weeks." if found.back else ""
        return (f"Too early to give a {what}. It takes {entries} on {ENTRY_DAYS} days over {OVER_DAYS // 7} weeks: so far there "
                f"{have}.{since}")
    if found.why == "bunched":
        return f"Too early to give a {what}. The entries stand too close together to show a pace over the weeks."
    if found.why == "away":
        if state == "not enough data":
            return f"Too early to give a day. This goal is under {YOUNG_DAYS // 7} weeks old."
        return f"{begins} no day can be given: it is not moving towards the target."
    if found.first is None:
        weeks = found.history // 7
        return (f"Too far off to give a day. There are {_n(weeks, 'week', 'weeks')} of entries, and a day is given at "
                f"most {_n(TIMES_AHEAD * weeks, 'week', 'weeks')} ahead.")
    if tells_nothing(found, today):
        return (f"{begins} no day can be given yet: it could come soon or a long way off. A steady pace over more "
                "weeks would narrow it down.")
    if found.last is None:
        soon = "it may be reached any day now" if found.first == today else \
            f"it is reached on {day(found.first)} at the soonest"
        likely = f" It is as likely as not by {day(found.middle)}." if found.middle else ""
        return f"{begins} {soon}.{likely} {NO_LATEST}"
    if found.first == today:
        return f"{begins} it may be reached any day now, and most likely by {day(found.last)}."
    if found.first == found.last:
        return f"{begins} it is most likely reached on {day(found.first)}."
    return f"{begins} it is most likely reached between {day(found.first)} and {day(found.last)}."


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
